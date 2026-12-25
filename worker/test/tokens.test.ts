import assert from "node:assert/strict";
import { test } from "node:test";
import { check, issue, requestHash } from "../src/challenge.ts";
import { sign, verify, type Claims } from "../src/session.ts";

const NOW = 1_800_000_000;
const KEY = "test-key-current";
const OLD_KEY = "test-key-previous";
const claims: Claims = { v: 1, sub: "iid:AAAAAAAAAAAAAAAAAAAAAA", iat: NOW, exp: NOW + 60, vc: 42 };

// Changes one character of the payload, leaving the signature as it was.
const tamper = (token: string) => (token[0] === "e" ? "f" : "e") + token.slice(1);

test("a fresh nonce checks until it expires", async () => {
  const { nonce, exp } = await issue(KEY, NOW);
  assert.equal(exp, NOW + 300);
  assert.equal(await check(KEY, nonce, NOW), true);
  assert.equal(await check(KEY, nonce, exp), false);
});

test("a tampered, foreign or malformed nonce is refused", async () => {
  const { nonce } = await issue(KEY, NOW);
  assert.equal(await check(KEY, tamper(nonce), NOW), false);
  assert.equal(await check(OLD_KEY, nonce, NOW), false);
  for (const junk of ["", "a", "a.b", "a.!", `${nonce}.x`]) assert.equal(await check(KEY, junk, NOW), false);
});

test("requestHash is 43 characters and depends on both inputs", async () => {
  const hash = await requestHash("nonce", "install");
  assert.match(hash, /^[A-Za-z0-9_-]{43}$/);
  assert.notEqual(hash, await requestHash("nonce", "other"));
  assert.notEqual(hash, await requestHash("other", "install"));
});

test("a session verifies until it expires", async () => {
  const token = await sign(KEY, claims);
  assert.deepEqual(await verify([KEY], token, NOW), claims);
  assert.equal(await verify([KEY], token, claims.exp), null);
});

test("a tampered session is refused", async () => {
  assert.equal(await verify([KEY], tamper(await sign(KEY, claims)), NOW), null);
});

test("the previous key still verifies, an unknown one does not", async () => {
  const token = await sign(OLD_KEY, claims);
  assert.deepEqual(await verify([KEY, OLD_KEY], token, NOW), claims);
  assert.equal(await verify([KEY, ""], token, NOW), null);
});

test("a nonce presented as a session is refused", async () => {
  const { nonce } = await issue(KEY, NOW);
  assert.equal(await verify([KEY], nonce, NOW), null);
});
