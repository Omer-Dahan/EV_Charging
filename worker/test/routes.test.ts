import assert from "node:assert/strict";
import { generateKeyPairSync, verify as rsaVerify } from "node:crypto";
import { afterEach, beforeEach, mock, test } from "node:test";
import { requestHash } from "../src/challenge.ts";
import worker, { type Env } from "../src/index.ts";
import type { TokenPayload } from "../src/verdict.ts";

const NOW = 1_800_000_000;
const PACKAGE = "com.omerdahan.evcharging";
const INSTALL = "AbCdEfGhIjKlMnOpQrStUv";
const CERT_HEX = "FB".repeat(32);
const CERT_B64U = Buffer.alloc(32, 0xfb).toString("base64url");
const ETAG = "0123456789abcdef";
const DATA = '{"stations":[]}';
const TRIAL_KEY = "trial-key-for-tests";

const rsa = generateKeyPairSync("rsa", {
  modulusLength: 2048,
  publicKeyEncoding: { type: "spki", format: "pem" },
  privateKeyEncoding: { type: "pkcs8", format: "pem" },
});

interface Google {
  tokenStatus: number;
  decodeStatus: number;
  timeout: boolean;
  payload: (hash: string) => TokenPayload;
  hash: string;
  calls: string[];
  telegram: string[];
}

let google: Google;
let counters: Map<string, number>;
let dbDown: boolean;
let pending: Promise<unknown>[];
let accounts = 0;
let env: Env;
const realFetch = globalThis.fetch;

function goodPayload(hash: string, labels = ["MEETS_DEVICE_INTEGRITY"]): TokenPayload {
  return {
    requestDetails: { requestHash: hash, timestampMillis: String(Date.now()), requestPackageName: PACKAGE },
    appIntegrity: {
      appRecognitionVerdict: "PLAY_RECOGNIZED",
      packageName: PACKAGE,
      certificateSha256Digest: [CERT_B64U],
      versionCode: "42",
    },
    deviceIntegrity: { deviceRecognitionVerdict: labels },
    accountDetails: { appLicensingVerdict: "LICENSED" },
  };
}

function checkAssertion(email: string, form: URLSearchParams): void {
  assert.equal(form.get("grant_type"), "urn:ietf:params:oauth:grant-type:jwt-bearer");
  const [header, claims, signature] = form.get("assertion")!.split(".");
  const json = (part: string) => JSON.parse(Buffer.from(part, "base64url").toString());
  assert.deepEqual(json(header), { alg: "RS256", typ: "JWT" });
  assert.deepEqual(json(claims), {
    iss: email,
    scope: "https://www.googleapis.com/auth/playintegrity",
    aud: "https://oauth2.googleapis.com/token",
    iat: NOW,
    exp: NOW + 3600,
  });
  assert.doesNotMatch(signature, /=/);
  const input = Buffer.from(`${header}.${claims}`);
  assert.ok(rsaVerify("RSA-SHA256", input, rsa.publicKey, Buffer.from(signature, "base64url")));
}

function fakeFetch(email: string): typeof fetch {
  return async (input, init) => {
    const url = String(input);
    assert.ok(init?.signal, "every outgoing call has a timeout");
    if (url.startsWith("https://api.telegram.org/")) {
      google.telegram.push(JSON.parse(init.body as string).text);
      return new Response("{}");
    }
    google.calls.push(url);
    if (google.timeout) throw new DOMException("timed out", "TimeoutError");
    if (url === "https://oauth2.googleapis.com/token") {
      checkAssertion(email, new URLSearchParams(init.body as string));
      return Response.json({ access_token: "access", expires_in: 3600 }, { status: google.tokenStatus });
    }
    assert.equal(url, `https://playintegrity.googleapis.com/v1/${PACKAGE}:decodeIntegrityToken`);
    assert.equal(new Headers(init.headers).get("Authorization"), "Bearer access");
    assert.deepEqual(JSON.parse(init.body as string), { integrity_token: "integrity" });
    return Response.json({ tokenPayloadExternal: google.payload(google.hash) }, { status: google.decodeStatus });
  };
}

const db = {
  prepare(sql: string) {
    assert.match(sql, /^INSERT INTO daily_counter.*RETURNING n$/);
    return {
      bind: (day: string, name: string) => ({
        async first() {
          if (dbDown) throw new Error("D1 down");
          const key = `${day} ${name}`;
          counters.set(key, (counters.get(key) ?? 0) + 1);
          return { n: counters.get(key) };
        },
      }),
    };
  },
} as unknown as D1Database;

const meta = { etag: ETAG, httpEtag: `"${ETAG}"` };
const bucket = {
  head: async () => meta,
  get: async () => ({ ...meta, body: new Response(DATA).body }),
} as unknown as R2Bucket;

beforeEach(() => {
  mock.timers.enable({ apis: ["Date"], now: NOW * 1000 });
  google = {
    tokenStatus: 200,
    decodeStatus: 200,
    timeout: false,
    payload: goodPayload,
    hash: "",
    calls: [],
    telegram: [],
  };
  counters = new Map();
  dbDown = false;
  pending = [];
  // A new account per test, so the cached access token of one never serves the next.
  const email = `sa${++accounts}@example.iam.gserviceaccount.com`;
  globalThis.fetch = fakeFetch(email);
  env = {
    DATA: bucket,
    DB: db,
    PACKAGE_NAME: PACKAGE,
    PLAY_CERT_SHA256: CERT_HEX,
    SESSION_HMAC_KEY: "session-key",
    CHALLENGE_HMAC_KEY: "challenge-key",
    GCP_SA_KEY: JSON.stringify({ client_email: email, private_key: rsa.privateKey }),
    TRIAL_KEYS: JSON.stringify({ alice: TRIAL_KEY }),
    TG_BOT_TOKEN: "bot",
    TG_ADMIN_CHAT_ID: "1",
  };
});

afterEach(() => {
  mock.timers.reset();
  globalThis.fetch = realFetch;
});

const ctx = { waitUntil: (p: Promise<unknown>) => pending.push(p) } as unknown as ExecutionContext;

function call(path: string, init?: RequestInit): Promise<Response> {
  return worker.fetch(new Request(`https://api.test${path}`, init), env, ctx);
}

const post = (path: string, body?: unknown) =>
  call(path, { method: "POST", body: typeof body === "string" ? body : JSON.stringify(body) });

async function newNonce(): Promise<string> {
  const { nonce } = (await (await post("/v2/challenge")).json()) as { nonce: string };
  google.hash = await requestHash(nonce, INSTALL);
  return nonce;
}

const attest = async (nonce?: string) =>
  post("/v2/attest", { token: "integrity", nonce: nonce ?? (await newNonce()), installId: INSTALL });

const sessionOf = async (response: Response) => {
  assert.equal(response.status, 200);
  return (await response.json()) as { session: string; exp: number };
};

const stations = (session: string, headers: Record<string, string> = {}) =>
  call("/v2/stations", { headers: { Authorization: `Bearer ${session}`, ...headers } });

const trial = (key = TRIAL_KEY) => post("/v2/trial-session", { key, installId: INSTALL });

const counterNames = () => [...counters.keys()].map((key) => key.slice(key.indexOf(" ") + 1));

async function assertBusy(response: Response, retryAfter: string): Promise<void> {
  assert.equal(response.status, 503);
  assert.equal(response.headers.get("Retry-After"), retryAfter);
  assert.deepEqual(await response.json(), { error: "busy" });
}

test("challenge, attest, stations", async () => {
  const { session, exp } = await sessionOf(await attest());
  assert.equal(exp, NOW + 7 * 86_400);
  const response = await stations(session);
  assert.equal(response.status, 200);
  assert.equal(response.headers.get("ETag"), `"${ETAG}"`);
  assert.equal(response.headers.get("Content-Type"), "application/json; charset=utf-8");
  assert.equal(response.headers.get("Cache-Control"), "private, no-store");
  assert.equal(response.headers.get("Access-Control-Allow-Origin"), null);
  assert.equal(await response.text(), DATA);
});

test("the access token is reused until 5 minutes before it expires", async () => {
  const exchanges = () => google.calls.filter((url) => url.endsWith("/token")).length;
  await sessionOf(await attest());
  mock.timers.setTime((NOW + 3299) * 1000);
  await sessionOf(await attest());
  assert.equal(exchanges(), 1);
});

test("every verdict rejection is a 403 with its reason", async () => {
  const changes: Record<string, (p: Required<TokenPayload>) => void> = {
    hash: (p) => (p.requestDetails.requestHash = "other"),
    stale: (p) => (p.requestDetails.timestampMillis = "0"),
    package: (p) => (p.appIntegrity.packageName = "com.other"),
    app: (p) => (p.appIntegrity.appRecognitionVerdict = "UNEVALUATED"),
    cert: (p) => (p.appIntegrity.certificateSha256Digest = []),
    device: (p) => (p.deviceIntegrity.deviceRecognitionVerdict = []),
  };
  for (const [reason, change] of Object.entries(changes)) {
    google.payload = (hash) => {
      const payload = goodPayload(hash) as Required<TokenPayload>;
      change(payload);
      return payload;
    };
    const response = await attest();
    assert.equal(response.status, 403);
    assert.deepEqual(await response.json(), { error: "rejected", reason });
    assert.ok(counterNames().includes(`no|${reason}`));
  }
});

test("a token Google cannot read is bad_token, and the 51st refusal in an hour alerts once", async () => {
  google.decodeStatus = 400;
  for (let i = 0; i < 52; i++) {
    const response = await attest();
    assert.deepEqual(await response.json(), { error: "rejected", reason: "bad_token" });
  }
  await Promise.all(pending);
  assert.equal(google.telegram.length, 1);
});

test("an expired or foreign nonce is 401 and spends no decode", async () => {
  const nonce = await newNonce();
  mock.timers.setTime((NOW + 300) * 1000);
  for (const bad of [nonce, "junk.junk"]) {
    const response = await attest(bad);
    assert.equal(response.status, 401);
    assert.deepEqual(await response.json(), { error: "nonce" });
  }
  assert.deepEqual(google.calls, []);
  assert.equal(counters.size, 0);
});

test("bad bodies are 400", async () => {
  const nonce = await newNonce();
  const bodies = [
    "not json",
    "null",
    { token: "integrity", nonce, installId: "short" },
    { nonce, installId: INSTALL },
    { token: "x".repeat(33 * 1024), nonce, installId: INSTALL },
  ];
  for (const body of bodies) assert.equal((await post("/v2/attest", body)).status, 400);
  assert.equal((await post("/v2/trial-session", { key: TRIAL_KEY, installId: "short" })).status, 400);
  assert.deepEqual(google.calls, []);
});

test("Google 429, 401, 403, 500, an unknown status and a timeout are all 503", async () => {
  const cases = [
    [429, "3600", 0],
    [401, "3600", 1],
    [403, "3600", 1],
    [500, "600", 0],
    [418, "3600", 0],
  ] as const;
  for (const [status, retryAfter, alerts] of cases) {
    google.decodeStatus = status;
    google.telegram = [];
    await assertBusy(await attest(), retryAfter);
    await Promise.all(pending);
    assert.equal(google.telegram.length, alerts, `alerts for ${status}`);
  }
  google.timeout = true;
  await assertBusy(await attest(), "600");
});

test("a refused sign-in or an unusable key is 503 with an alert, never bad_token", async () => {
  google.tokenStatus = 400;
  await assertBusy(await attest(), "3600");
  env.GCP_SA_KEY = "not json";
  await assertBusy(await attest(), "3600");
  await Promise.all(pending);
  assert.equal(google.telegram.length, 2);
});

test("above the decode cap Google is not called, and the alert goes out once", async () => {
  const day = new Date(NOW * 1000).toISOString().slice(0, 10);
  counters.set(`${day} decode`, 9500);
  await assertBusy(await attest(), "3600");
  await assertBusy(await attest(), "3600");
  await Promise.all(pending);
  assert.deepEqual(google.calls, []);
  assert.equal(google.telegram.length, 1);
});

test("with D1 down attest still works, but a trial download does not", async () => {
  dbDown = true;
  const attested = await sessionOf(await attest());
  assert.equal((await stations(attested.session)).status, 200);
  const tester = await sessionOf(await trial());
  assert.equal((await stations(tester.session)).status, 503);
});

test("no, expired and tampered sessions are 401", async () => {
  const { session, exp } = await sessionOf(await attest());
  const tampered = (session[0] === "e" ? "f" : "e") + session.slice(1);
  for (const response of [await call("/v2/stations"), await stations(tampered)]) {
    assert.equal(response.status, 401);
    assert.deepEqual(await response.json(), { error: "session" });
  }
  mock.timers.setTime(exp * 1000);
  assert.equal((await stations(session)).status, 401);
});

test("a matching ETag, strong or weak, is 304; another is 200", async () => {
  const { session } = await sessionOf(await attest());
  for (const tag of [`"${ETAG}"`, `W/"${ETAG}"`]) {
    const response = await stations(session, { "If-None-Match": tag });
    assert.equal(response.status, 304);
    assert.equal(response.headers.get("ETag"), `"${ETAG}"`);
    assert.equal(await response.text(), "");
  }
  assert.equal((await stations(session, { "If-None-Match": '"other"' })).status, 200);
});

test("a missing station object is 503", async () => {
  const { session } = await sessionOf(await attest());
  env.DATA = { head: async () => null } as unknown as R2Bucket;
  assert.equal((await stations(session)).status, 503);
});

test("a refusing limiter is 429, keyed by IP or by session subject", async () => {
  const { session } = await sessionOf(await attest());
  const keys: string[] = [];
  const refuse = {
    async limit({ key }: { key: string }) {
      keys.push(key);
      return { success: false };
    },
  };
  env.RL_ATTEST = refuse;
  env.RL_STATIONS = refuse;
  const headers = { "CF-Connecting-IP": "192.0.2.1" };
  const responses = [
    await call("/v2/attest", { method: "POST", headers }),
    await call("/v2/trial-session", { method: "POST", headers }),
    await stations(session),
  ];
  for (const response of responses) {
    assert.equal(response.status, 429);
    assert.equal(response.headers.get("Retry-After"), "60");
  }
  assert.deepEqual(keys, ["192.0.2.1", "192.0.2.1", `iid:${INSTALL}`]);
});

test("a trial key gives a one day session; a bad or unconfigured key is 403", async () => {
  const { session, exp } = await sessionOf(await trial());
  assert.equal(exp, NOW + 86_400);
  assert.equal((await stations(session)).status, 200);
  const bad = await trial("wrong");
  assert.equal(bad.status, 403);
  assert.deepEqual(await bad.json(), { error: "trial" });
  delete env.TRIAL_KEYS;
  assert.equal((await trial()).status, 403);
});

test("removing a trial key revokes its sessions", async () => {
  const { session } = await sessionOf(await trial());
  env.TRIAL_KEYS = "{}";
  assert.equal((await stations(session)).status, 401);
});

test("the 21st full trial download of a day is 429; 304 does not count", async () => {
  const { session } = await sessionOf(await trial());
  for (let i = 0; i < 20; i++) assert.equal((await stations(session)).status, 200);
  assert.equal((await stations(session, { "If-None-Match": `"${ETAG}"` })).status, 304);
  const response = await stations(session);
  assert.equal(response.status, 429);
  assert.equal(response.headers.get("Retry-After"), String(86_400 - (NOW % 86_400)));
});

test("STRONG is recorded but never required, and no counter names the install", async () => {
  await sessionOf(await attest());
  google.payload = (hash) => goodPayload(hash, ["MEETS_DEVICE_INTEGRITY", "MEETS_STRONG_INTEGRITY"]);
  await sessionOf(await attest());
  const names = counterNames();
  assert.ok(names.includes("ok|strong=0|sdk=na|act=na|lic=LICENSED"));
  assert.ok(names.includes("ok|strong=1|sdk=na|act=na|lic=LICENSED"));
  assert.ok(names.every((name) => !name.includes(INSTALL)));
});

test("unknown path, wrong method and unexpected error", async () => {
  assert.equal((await call("/v2/other")).status, 404);
  assert.equal((await call("/v2/attest")).status, 405);
  assert.equal((await post("/v2/stations")).status, 405);
  env.CHALLENGE_HMAC_KEY = "";
  const log = mock.method(console, "error", () => {});
  const response = await post("/v2/challenge");
  log.mock.restore();
  assert.equal(response.status, 500);
  assert.deepEqual(await response.json(), { error: "internal" });
});
