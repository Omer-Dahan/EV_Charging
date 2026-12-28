import assert from "node:assert/strict";
import { createHmac } from "node:crypto";
import { afterEach, beforeEach, mock, test } from "node:test";
import worker, { type Env } from "../src/index.ts";
import { verify } from "../src/session.ts";
import { verifyInitData } from "../src/telegram.ts";

const NOW = 1_800_000_000;
const TOKEN = "123456:fake-token-for-tests";
const ORIGIN = "https://omer-dahan.github.io";
const USER = JSON.stringify({ id: 4242, first_name: "Dana" });

type Fields = Record<string, string>;

const base: Fields = { auth_date: String(NOW), query_id: "AAE", user: USER };

/** initData as Telegram builds it. `unsigned` fields are sent but left out of the signed string. */
function build(fields: Fields = base, token = TOKEN, unsigned: Fields = {}): string {
  const message = Object.keys(fields)
    .sort()
    .map((key) => `${key}=${fields[key]}`)
    .join("\n");
  const secret = createHmac("sha256", "WebAppData").update(token).digest();
  const hash = createHmac("sha256", secret).update(message).digest("hex");
  return new URLSearchParams({ ...fields, ...unsigned, hash }).toString();
}

const check = (initData: string) => verifyInitData(initData, TOKEN, NOW);

test("valid data gives the user id", async () => {
  assert.equal(await check(build()), 4242);
});

test("signature may or may not be part of the signed string", async () => {
  assert.equal(await check(build({ ...base, signature: "abc_-" })), 4242);
  assert.equal(await check(build(base, TOKEN, { signature: "abc_-" })), 4242);
});

test("a changed or added field, a wrong token and an empty token are refused", async () => {
  const changed = new URLSearchParams(build());
  changed.set("user", JSON.stringify({ id: 1 }));
  assert.equal(await check(changed.toString()), null);
  assert.equal(await check(`${build()}&extra=1`), null);
  assert.equal(await check(build(base, "654321:other")), null);
  assert.equal(await verifyInitData(build(base, ""), "", NOW), null);
});

test("a missing or malformed hash is refused", async () => {
  const params = new URLSearchParams(build());
  params.delete("hash");
  assert.equal(await check(params.toString()), null);
  for (const hash of ["", "abc", "z".repeat(64)]) assert.equal(await check(`${params}&hash=${hash}`), null);
});

test("auth_date may be an hour old or a minute ahead, no more", async () => {
  const at = (date: number) => check(build({ ...base, auth_date: String(date) }));
  assert.equal(await at(NOW - 3600), 4242);
  assert.equal(await at(NOW - 3601), null);
  assert.equal(await at(NOW + 60), 4242);
  assert.equal(await at(NOW + 61), null);
  assert.equal(await check(build({ user: USER })), null);
});

test("a missing, unreadable or id-less user is refused", async () => {
  assert.equal(await check(build({ auth_date: String(NOW) })), null);
  for (const user of ["not json", "null", "{}", '{"id":"4242"}', '{"id":1.5}']) {
    assert.equal(await check(build({ ...base, user })), null);
  }
});

test("values with &, %, +, = and Hebrew verify", async () => {
  const user = JSON.stringify({ id: 7, first_name: "עומר & בניו 100% a+b=c %20" });
  assert.equal(await check(build({ ...base, user, start_param: "x&hash=1%" })), 7);
});

let env: Env;

beforeEach(() => {
  mock.timers.enable({ apis: ["Date"], now: NOW * 1000 });
  env = {
    DATA: { head: async () => ({ etag: "e", httpEtag: '"e"' }) } as unknown as R2Bucket,
    SESSION_HMAC_KEY: "session-key",
    TG_BOT_TOKEN: TOKEN,
  } as Env;
});

afterEach(() => mock.timers.reset());

function call(path: string, init: RequestInit = {}, origin?: string): Promise<Response> {
  const headers = new Headers(init.headers);
  if (origin) headers.set("Origin", origin);
  const request = new Request(`https://api.test${path}`, { ...init, headers });
  return worker.fetch(request, env, {} as ExecutionContext);
}

const tgSession = (body: unknown, origin?: string) =>
  call("/v2/tg-session", { method: "POST", body: JSON.stringify(body) }, origin);

function assertCors(response: Response): void {
  assert.equal(response.headers.get("Access-Control-Allow-Origin"), ORIGIN);
  assert.equal(response.headers.get("Access-Control-Expose-Headers"), "ETag");
  assert.equal(response.headers.get("Vary"), "Origin");
}

function assertNoCors(response: Response): void {
  const names = [...response.headers.keys()];
  assert.deepEqual(names.filter((name) => name === "vary" || name.startsWith("access-control-")), []);
}

test("the route gives a one day tg: session that reads the stations", async () => {
  const response = await tgSession({ initData: build() }, ORIGIN);
  assert.equal(response.status, 200);
  assertCors(response);
  const { session, exp } = (await response.json()) as { session: string; exp: number };
  assert.equal(exp, NOW + 86_400);
  assert.equal((await verify(["session-key"], session, NOW))?.sub, "tg:4242");
  const headers = { Authorization: `Bearer ${session}`, "If-None-Match": '"e"' };
  const stations = await call("/v2/stations", { headers }, ORIGIN);
  assert.equal(stations.status, 304);
  assertCors(stations);
});

test("a bad body or bad data is 401 initdata, readable by the page", async () => {
  for (const body of [null, {}, { initData: 5 }, { initData: "user=1&hash=00" }]) {
    const response = await tgSession(body, ORIGIN);
    assert.equal(response.status, 401);
    assertCors(response);
    assert.deepEqual(await response.json(), { error: "initdata" });
  }
  delete env.TG_BOT_TOKEN;
  assert.equal((await tgSession({ initData: build() })).status, 401);
});

test("the route is limited by IP", async () => {
  const keys: string[] = [];
  env.RL_ATTEST = {
    async limit({ key }: { key: string }) {
      keys.push(key);
      return { success: false };
    },
  };
  const response = await call("/v2/tg-session", { method: "POST", headers: { "CF-Connecting-IP": "192.0.2.1" } }, ORIGIN);
  assert.equal(response.status, 429);
  assertCors(response);
  assert.deepEqual(keys, ["192.0.2.1"]);
});

test("a preflight from the page is 204", async () => {
  for (const path of ["/v2/tg-session", "/v2/stations"]) {
    const response = await call(path, { method: "OPTIONS" }, ORIGIN);
    assert.equal(response.status, 204);
    assertCors(response);
    assert.equal(response.headers.get("Access-Control-Allow-Methods"), "GET, POST");
    assert.equal(response.headers.get("Access-Control-Allow-Headers"), "authorization, content-type, if-none-match");
    assert.equal(response.headers.get("Access-Control-Max-Age"), "86400");
  }
});

test("other origins and other routes get no CORS headers", async () => {
  for (const origin of [undefined, "https://example.com", `${ORIGIN}.example.com`, "http://omer-dahan.github.io"]) {
    assertNoCors(await tgSession({}, origin));
    const preflight = await call("/v2/stations", { method: "OPTIONS" }, origin);
    assert.equal(preflight.status, 405);
    assertNoCors(preflight);
  }
  const other = await call("/v2/trial-session", { method: "OPTIONS" }, ORIGIN);
  assert.equal(other.status, 405);
  assertNoCors(other);
});
