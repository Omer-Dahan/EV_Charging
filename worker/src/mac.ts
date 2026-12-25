// The two-part token shared by challenges and sessions: b64u(JSON) "." b64u(HMAC).
// The purpose is part of the MAC input, so one kind of token never passes as the other.
import { bytes, fromB64u, toB64u } from "./encoding.ts";

export type Purpose = "challenge" | "session";

function hmacKey(secret: string, usage: "sign" | "verify"): Promise<CryptoKey> {
  return crypto.subtle.importKey("raw", bytes(secret), { name: "HMAC", hash: "SHA-256" }, false, [usage]);
}

export async function seal(secret: string, purpose: Purpose, payload: object): Promise<string> {
  const body = toB64u(bytes(JSON.stringify(payload)));
  const mac = await crypto.subtle.sign("HMAC", await hmacKey(secret, "sign"), bytes(`${purpose}.${body}`));
  return `${body}.${toB64u(new Uint8Array(mac))}`;
}

/** The payload if any of the secrets signed it, else null. Expiry is the caller's job. */
export async function unseal(secrets: string[], purpose: Purpose, token: string): Promise<unknown> {
  const [body, mac, ...rest] = token.split(".");
  if (!body || !mac || rest.length > 0) return null;
  try {
    const signature = fromB64u(mac);
    // Reject alternative spellings of the same bytes, so a token has exactly one valid form.
    if (toB64u(signature) !== mac) return null;
    for (const secret of secrets) {
      if (!secret) continue;
      const key = await hmacKey(secret, "verify");
      if (await crypto.subtle.verify("HMAC", key, signature, bytes(`${purpose}.${body}`))) {
        return JSON.parse(new TextDecoder().decode(fromB64u(body)));
      }
    }
  } catch {
    return null;
  }
  return null;
}
