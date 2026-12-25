// Daily counters in D1. Names must never carry an install id, an IP or a token.
const UPSERT =
  "INSERT INTO daily_counter(day,name,n) VALUES(?1,?2,1) ON CONFLICT(day,name) DO UPDATE SET n=n+1 RETURNING n";

/** The new value for this UTC day, or null when D1 fails. `now` is in unix seconds. */
export async function count(db: D1Database, name: string, now: number): Promise<number | null> {
  const day = new Date(now * 1000).toISOString().slice(0, 10);
  try {
    const row = await db.prepare(UPSERT).bind(day, name).first<{ n: number }>();
    return row?.n ?? null;
  } catch {
    console.warn("counter unavailable");
    return null;
  }
}
