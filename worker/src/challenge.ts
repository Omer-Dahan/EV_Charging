import { sha256, toB64u } from "./encoding.ts";
import { seal, unseal } from "./mac.ts";

const TTL_SECONDS = 300;

interface Challenge {
  v: 1;
  r: string;
  exp: number;
}

/** `now` is in unix seconds. */
export async function issue(key: string, now: number): Promise<{ nonce: string; exp: number }> {
  const exp = Math.floor(now) + TTL_SECONDS;
  const payload: Challenge = { v: 1, r: toB64u(crypto.getRandomValues(new Uint8Array(16))), exp };
  return { nonce: await seal(key, "challenge", payload), exp };
}

export async function check(key: string, nonce: string, now: number): Promise<boolean> {
  const payload = (await unseal([key], "challenge", nonce)) as Challenge | null;
  return payload !== null && payload.v === 1 && now < payload.exp;
}

/** What the app passes to Play Integrity, binding the token to this nonce and install. */
export async function requestHash(nonce: string, installId: string): Promise<string> {
  return toB64u(await sha256(`ev-attest-v1|${nonce}|${installId}`));
}
