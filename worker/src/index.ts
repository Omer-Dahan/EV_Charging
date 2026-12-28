// The routes; see README.md for the contract.
import { alert, type AlertEnv } from "./alert.ts";
import { check, issue, requestHash } from "./challenge.ts";
import { count } from "./counter.ts";
import { decode } from "./google.ts";
import { sign, verify } from "./session.ts";
import { verifyInitData } from "./telegram.ts";
import { findKeyId, isActive } from "./trial.ts";
import { accept, signals, type Reason, type TokenPayload } from "./verdict.ts";

export interface Env extends AlertEnv {
  DATA: R2Bucket;
  DB: D1Database;
  RL_ATTEST?: RateLimit;
  RL_STATIONS?: RateLimit;
  PACKAGE_NAME: string;
  PLAY_CERT_SHA256: string;
  SESSION_HMAC_KEY: string;
  SESSION_HMAC_KEY_PREV?: string;
  CHALLENGE_HMAC_KEY: string;
  GCP_SA_KEY: string;
  TRIAL_KEYS?: string;
}

const DAY_SECONDS = 86_400;
const SESSION_SECONDS = 7 * DAY_SECONDS;
const MAX_BODY_BYTES = 32 * 1024;
const DECODE_DAILY_CAP = 9500;
const HOURLY_REJECT_ALERT = 51;
const TRIAL_DAILY_DOWNLOADS = 20;
const STATIONS_KEY = "stations/current.json";
const PAGE_ORIGIN = "https://omer-dahan.github.io";

const unixNow = () => Math.floor(Date.now() / 1000);

function error(status: number, code: string, extra: object = {}, headers?: HeadersInit): Response {
  return Response.json({ error: code, ...extra }, { status, headers });
}

const busy = (retryAfter: number) => error(503, "busy", {}, { "Retry-After": String(retryAfter) });
const tooMany = (retryAfter: number) => error(429, "rate_limited", {}, { "Retry-After": String(retryAfter) });

async function allowed(limiter: RateLimit | undefined, key: string): Promise<boolean> {
  return !limiter?.limit || (await limiter.limit({ key })).success;
}

const clientIp = (request: Request) => request.headers.get("CF-Connecting-IP") ?? "unknown";

/** The body as an object, or null when it is too big or not a JSON object. */
async function readJson(request: Request): Promise<Record<string, unknown> | null> {
  if (!request.body) return null;
  const reader = request.body.getReader();
  const decoder = new TextDecoder();
  let text = "";
  let size = 0;
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    size += value.byteLength;
    if (size > MAX_BODY_BYTES) {
      await reader.cancel();
      return null;
    }
    text += decoder.decode(value, { stream: true });
  }
  try {
    const body: unknown = JSON.parse(text + decoder.decode());
    return typeof body === "object" && body !== null ? (body as Record<string, unknown>) : null;
  } catch {
    return null;
  }
}

const isInstallId = (value: unknown): value is string =>
  typeof value === "string" && /^[A-Za-z0-9_-]{22}$/.test(value);

async function session(env: Env, sub: string, now: number, ttl: number, extra: { vc?: number; tk?: string }) {
  const exp = now + ttl;
  const claims = { v: 1 as const, sub, iat: now, exp, ...extra };
  return Response.json({ session: await sign(env.SESSION_HMAC_KEY, claims), exp });
}

async function reject(env: Env, ctx: ExecutionContext, reason: Reason | "bad_token", now: number): Promise<Response> {
  const hour = new Date(now * 1000).getUTCHours();
  await count(env.DB, `no|${reason}`, now);
  if ((await count(env.DB, `reject|${hour}`, now)) === HOURLY_REJECT_ALERT) {
    alert(env, ctx, `more than ${HOURLY_REJECT_ALERT - 1} refusals in UTC hour ${hour}`);
  }
  return error(403, "rejected", { reason });
}

async function countAccepted(env: Env, payload: TokenPayload, now: number): Promise<void> {
  const { strong, sdk, act, lic } = signals(payload);
  await count(env.DB, `ok|strong=${strong}|sdk=${sdk}|act=${act}|lic=${lic}`, now);
}

async function challenge(_request: Request, env: Env): Promise<Response> {
  return Response.json(await issue(env.CHALLENGE_HMAC_KEY, unixNow()));
}

async function attest(request: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
  if (!(await allowed(env.RL_ATTEST, clientIp(request)))) return tooMany(60);
  const body = await readJson(request);
  const { token, nonce, installId } = body ?? {};
  if (typeof token !== "string" || typeof nonce !== "string" || !isInstallId(installId)) {
    return error(400, "bad_request");
  }
  const now = unixNow();
  if (!(await check(env.CHALLENGE_HMAC_KEY, nonce, now))) return error(401, "nonce");

  const used = await count(env.DB, "decode", now);
  if (used !== null && used > DECODE_DAILY_CAP) {
    if (used === DECODE_DAILY_CAP + 1) alert(env, ctx, "daily decode cap reached");
    return busy(3600);
  }
  const decoded = await decode(env.GCP_SA_KEY, env.PACKAGE_NAME, token, now);
  if (decoded.kind === "bad_token") return reject(env, ctx, "bad_token", now);
  if (decoded.kind === "busy") {
    if (decoded.misconfigured) alert(env, ctx, "Google refused our credentials, check GCP_SA_KEY and API access");
    return busy(decoded.retryAfter);
  }
  const verdict = accept(decoded.payload, {
    requestHash: await requestHash(nonce, installId),
    packageName: env.PACKAGE_NAME,
    certSha256: env.PLAY_CERT_SHA256,
    now,
  });
  if (!verdict.ok) return reject(env, ctx, verdict.reason, now);
  await countAccepted(env, decoded.payload, now);
  return session(env, `iid:${installId}`, now, SESSION_SECONDS, { vc: verdict.vc });
}

async function trialSession(request: Request, env: Env): Promise<Response> {
  if (!(await allowed(env.RL_ATTEST, clientIp(request)))) return tooMany(60);
  const body = await readJson(request);
  const { key, installId } = body ?? {};
  if (typeof key !== "string" || !isInstallId(installId)) return error(400, "bad_request");
  const id = await findKeyId(env.TRIAL_KEYS, key);
  if (id === null) return error(403, "trial");
  return session(env, `iid:${installId}`, unixNow(), DAY_SECONDS, { tk: id });
}

async function tgSession(request: Request, env: Env): Promise<Response> {
  if (!(await allowed(env.RL_ATTEST, clientIp(request)))) return tooMany(60);
  const initData = (await readJson(request))?.initData;
  const now = unixNow();
  const id = typeof initData === "string" ? await verifyInitData(initData, env.TG_BOT_TOKEN ?? "", now) : null;
  if (id === null) return error(401, "initdata");
  return session(env, `tg:${id}`, now, DAY_SECONDS, {});
}

async function stations(request: Request, env: Env): Promise<Response> {
  const now = unixNow();
  const bearer = /^Bearer (\S+)$/.exec(request.headers.get("Authorization") ?? "")?.[1];
  const keys = [env.SESSION_HMAC_KEY, env.SESSION_HMAC_KEY_PREV ?? ""];
  const claims = bearer ? await verify(keys, bearer, now) : null;
  if (!claims || (claims.tk !== undefined && !isActive(env.TRIAL_KEYS, claims.tk))) return error(401, "session");
  if (!(await allowed(env.RL_STATIONS, claims.sub))) return tooMany(60);

  const head = await env.DATA.head(STATIONS_KEY);
  if (!head) return error(503, "busy");
  // Cloudflare may weaken the ETag when it compresses, so W/ and quotes are ignored.
  const known = request.headers.get("If-None-Match")?.replace(/^W\//, "").replaceAll('"', "");
  if (known === head.etag) return new Response(null, { status: 304, headers: { ETag: head.httpEtag } });

  if (claims.tk !== undefined) {
    const downloads = await count(env.DB, `trial|${claims.tk}`, now);
    // Without a count the cap cannot be enforced.
    if (downloads === null) return error(503, "busy");
    if (downloads > TRIAL_DAILY_DOWNLOADS) return tooMany(DAY_SECONDS - (now % DAY_SECONDS));
  }
  const object = await env.DATA.get(STATIONS_KEY);
  if (!object) return error(503, "busy");
  return new Response(object.body, {
    headers: {
      ETag: object.httpEtag,
      "Content-Type": "application/json; charset=utf-8",
      "Cache-Control": "private, no-store",
    },
  });
}

type Handler = (request: Request, env: Env, ctx: ExecutionContext) => Promise<Response>;

interface Route {
  method: string;
  handle: Handler;
  /** The web page may call it from PAGE_ORIGIN. */
  cors?: boolean;
}

const ROUTES = new Map<string, Route>([
  ["/v2/challenge", { method: "POST", handle: challenge }],
  ["/v2/attest", { method: "POST", handle: attest }],
  ["/v2/trial-session", { method: "POST", handle: trialSession }],
  ["/v2/tg-session", { method: "POST", handle: tgSession, cors: true }],
  ["/v2/stations", { method: "GET", handle: stations, cors: true }],
]);

const PREFLIGHT_HEADERS = {
  "Access-Control-Allow-Methods": "GET, POST",
  "Access-Control-Allow-Headers": "authorization, content-type, if-none-match",
  "Access-Control-Max-Age": "86400",
};

async function dispatch(route: Route, request: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
  if (request.method !== route.method) return error(405, "method", {}, { Allow: route.method });
  try {
    return await route.handle(request, env, ctx);
  } catch (thrown) {
    // Only the error class: a message could quote request data.
    console.error(`unexpected ${thrown instanceof Error ? thrown.name : "error"}`);
    return error(500, "internal");
  }
}

export default {
  async fetch(request: Request, env: Env, ctx: ExecutionContext): Promise<Response> {
    const route = ROUTES.get(new URL(request.url).pathname);
    if (!route) return error(404, "not_found");
    const cors = route.cors === true && request.headers.get("Origin") === PAGE_ORIGIN;
    const response =
      cors && request.method === "OPTIONS"
        ? new Response(null, { status: 204, headers: PREFLIGHT_HEADERS })
        : await dispatch(route, request, env, ctx);
    if (cors) {
      response.headers.set("Access-Control-Allow-Origin", PAGE_ORIGIN);
      response.headers.set("Access-Control-Expose-Headers", "ETag");
      response.headers.append("Vary", "Origin");
    }
    return response;
  },
};
