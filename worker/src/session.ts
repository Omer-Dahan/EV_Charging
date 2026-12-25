import { seal, unseal } from "./mac.ts";

export interface Claims {
  v: 1;
  /** `iid:<installId>`, later also `tg:<id>`. */
  sub: string;
  iat: number;
  exp: number;
  /** App version code from the integrity verdict. */
  vc?: number;
  /** Trial key id. */
  tk?: string;
}

export function sign(key: string, claims: Claims): Promise<string> {
  return seal(key, "session", claims);
}

/** `keys` is the current key, then the previous one. `now` is in unix seconds. */
export async function verify(keys: string[], token: string, now: number): Promise<Claims | null> {
  const claims = (await unseal(keys, "session", token)) as Claims | null;
  return claims !== null && claims.v === 1 && now < claims.exp ? claims : null;
}
