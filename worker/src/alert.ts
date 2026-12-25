export interface AlertEnv {
  TG_BOT_TOKEN?: string;
  TG_ADMIN_CHAT_ID?: string;
}

/** Tells the admin on Telegram without delaying or failing the request. */
export function alert(env: AlertEnv, ctx: ExecutionContext, text: string): void {
  if (!env.TG_BOT_TOKEN || !env.TG_ADMIN_CHAT_ID) {
    console.warn(`alert: ${text}`);
    return;
  }
  const sent = fetch(`https://api.telegram.org/bot${env.TG_BOT_TOKEN}/sendMessage`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ chat_id: env.TG_ADMIN_CHAT_ID, text: `ev-api: ${text}` }),
    signal: AbortSignal.timeout(10_000),
  });
  // The error is dropped on purpose: it can quote the URL, which holds the bot token.
  ctx.waitUntil(sent.then(() => {}, () => {}));
}
