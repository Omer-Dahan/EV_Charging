// Trial keys let a named tester in without Play Integrity. TRIAL_KEYS is {"<id>":"<random key>"}.
import { sha256, toB64u } from "./encoding.ts";

function parse(config: string | undefined): Map<string, string> {
  try {
    const entries = Object.entries(JSON.parse(config ?? "{}") as object);
    return new Map(entries.filter((entry): entry is [string, string] => typeof entry[1] === "string" && entry[1] !== ""));
  } catch {
    return new Map();
  }
}

export function isActive(config: string | undefined, id: string): boolean {
  return parse(config).has(id);
}

/** The id of the key, or null. Digests are compared, so timing says nothing about the key itself. */
export async function findKeyId(config: string | undefined, key: string): Promise<string | null> {
  const wanted = toB64u(await sha256(key));
  for (const [id, candidate] of parse(config)) {
    if (toB64u(await sha256(candidate)) === wanted) return id;
  }
  return null;
}
