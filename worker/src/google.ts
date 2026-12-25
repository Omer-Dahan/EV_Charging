// Decodes a Play Integrity token with Google, signing in with the service account in GCP_SA_KEY.
import { bytes, toB64u } from "./encoding.ts";
import type { TokenPayload } from "./verdict.ts";

const TOKEN_URL = "https://oauth2.googleapis.com/token";
const SCOPE = "https://www.googleapis.com/auth/playintegrity";
const TIMEOUT_MS = 10_000;
const REFRESH_MARGIN_SECONDS = 300;

export type Decoded =
  | { kind: "payload"; payload: TokenPayload }
  | { kind: "bad_token" }
  /** `misconfigured` means Google refused us, not the caller. */
  | { kind: "busy"; retryAfter: number; misconfigured: boolean };

type Busy = Extract<Decoded, { kind: "busy" }>;

interface ServiceAccount {
  client_email: string;
  private_key: string;
}

let cached: { email: string; token: string; until: number } | null = null;

const busy = (retryAfter: number, misconfigured = false): Busy => ({ kind: "busy", retryAfter, misconfigured });

function failure(status: number): Busy {
  if (status === 401 || status === 403) return busy(3600, true);
  return busy(status >= 500 ? 600 : 3600);
}

function post(url: string, headers: Record<string, string>, body: string): Promise<Response> {
  return fetch(url, { method: "POST", headers, body, signal: AbortSignal.timeout(TIMEOUT_MS) });
}

async function assertion(account: ServiceAccount, now: number): Promise<string> {
  const pem = account.private_key.replace(/-----[^-]+-----|\s/g, "");
  const der = Uint8Array.from(atob(pem), (char) => char.charCodeAt(0));
  const algorithm = { name: "RSASSA-PKCS1-v1_5", hash: "SHA-256" };
  const key = await crypto.subtle.importKey("pkcs8", der, algorithm, false, ["sign"]);
  const part = (value: object) => toB64u(bytes(JSON.stringify(value)));
  const claims = { iss: account.client_email, scope: SCOPE, aud: TOKEN_URL, iat: now, exp: now + 3600 };
  const input = `${part({ alg: "RS256", typ: "JWT" })}.${part(claims)}`;
  const signature = await crypto.subtle.sign(algorithm, key, bytes(input));
  return `${input}.${toB64u(new Uint8Array(signature))}`;
}

async function accessToken(secret: string, now: number): Promise<string | Busy> {
  let account: ServiceAccount;
  let jwt: string;
  try {
    account = JSON.parse(secret) as ServiceAccount;
    if (cached && cached.email === account.client_email && now < cached.until) return cached.token;
    jwt = await assertion(account, now);
  } catch {
    return busy(3600, true);
  }
  const form = new URLSearchParams({ grant_type: "urn:ietf:params:oauth:grant-type:jwt-bearer", assertion: jwt });
  const response = await post(TOKEN_URL, { "Content-Type": "application/x-www-form-urlencoded" }, form.toString());
  // A 400 here is about our own assertion (invalid_grant), never about the caller's token.
  if (!response.ok) return response.status === 400 ? busy(3600, true) : failure(response.status);
  const answer = (await response.json()) as { access_token?: string; expires_in?: number };
  if (!answer.access_token) return busy(600);
  const until = now + (Number(answer.expires_in) || 0) - REFRESH_MARGIN_SECONDS;
  cached = { email: account.client_email, token: answer.access_token, until };
  return answer.access_token;
}

/** `now` is in unix seconds. Never throws: every failure is a result that keeps the gate closed. */
export async function decode(secret: string, packageName: string, token: string, now: number): Promise<Decoded> {
  try {
    const access = await accessToken(secret, now);
    if (typeof access !== "string") return access;
    const response = await post(
      `https://playintegrity.googleapis.com/v1/${packageName}:decodeIntegrityToken`,
      { Authorization: `Bearer ${access}`, "Content-Type": "application/json" },
      JSON.stringify({ integrity_token: token }),
    );
    if (response.status === 400) return { kind: "bad_token" };
    if (response.status !== 200) {
      if (response.status === 401) cached = null;
      return failure(response.status);
    }
    const answer = (await response.json()) as { tokenPayloadExternal?: TokenPayload };
    const payload = answer.tokenPayloadExternal;
    return payload ? { kind: "payload", payload } : busy(3600);
  } catch {
    return busy(600);
  }
}
