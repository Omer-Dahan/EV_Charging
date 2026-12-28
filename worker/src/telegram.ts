// Verifies the initData of a Telegram Mini App, https://core.telegram.org/bots/webapps
import { bytes, fromHex } from "./encoding.ts";

const MAX_AGE_SECONDS = 3600;
const MAX_SKEW_SECONDS = 60;

async function hmac(key: Uint8Array<ArrayBuffer>, usage: "sign" | "verify"): Promise<CryptoKey> {
  return crypto.subtle.importKey("raw", key, { name: "HMAC", hash: "SHA-256" }, false, [usage]);
}

/** True when `hash` signs the data. The docs do not say whether `signature` is part of it, so both are tried. */
async function signed(fields: [string, string][], hash: Uint8Array<ArrayBuffer>, botToken: string): Promise<boolean> {
  const secret = await crypto.subtle.sign("HMAC", await hmac(bytes("WebAppData"), "sign"), bytes(botToken));
  const key = await hmac(new Uint8Array(secret), "verify");
  const sorted = [...fields].sort(([a], [b]) => (a < b ? -1 : a > b ? 1 : 0));
  for (const candidate of [sorted, sorted.filter(([name]) => name !== "signature")]) {
    const message = candidate.map(([name, value]) => `${name}=${value}`).join("\n");
    // subtle.verify compares in constant time.
    if (await crypto.subtle.verify("HMAC", key, hash, bytes(message))) return true;
  }
  return false;
}

function userId(user: string | null): number | null {
  try {
    const { id } = JSON.parse(user ?? "") as { id?: unknown };
    return Number.isSafeInteger(id) ? (id as number) : null;
  } catch {
    return null;
  }
}

/** The Telegram user id, or null. `now` is in unix seconds. */
export async function verifyInitData(initData: string, botToken: string, now: number): Promise<number | null> {
  // With an empty token anyone could compute the key.
  if (!botToken) return null;
  const params = new URLSearchParams(initData);
  const hash = params.get("hash") ?? "";
  if (!/^[0-9a-f]{64}$/i.test(hash)) return null;
  params.delete("hash");
  if (!(await signed([...params], fromHex(hash), botToken))) return null;

  const authDate = params.get("auth_date") ?? "";
  if (!/^\d+$/.test(authDate)) return null;
  const age = now - Number(authDate);
  if (age > MAX_AGE_SECONDS || age < -MAX_SKEW_SECONDS) return null;
  return userId(params.get("user"));
}
