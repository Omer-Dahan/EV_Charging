# ev-api

A Cloudflare Worker that serves the station data to the Android app. A caller first gets a session, either by
passing a Play Integrity check, with a trial key or with Telegram
Mini App `initData`, and then downloads the stations with it.

## Endpoints

```
POST /v2/challenge      -> 200 {nonce, exp}
POST /v2/attest         {token, nonce, installId} -> 200 {session, exp} | 400 | 401 {error:"nonce"}
                        | 403 {error:"rejected", reason} | 429 | 503 {error:"busy"} with Retry-After
POST /v2/trial-session  {key, installId} -> 200 {session, exp} | 403 {error:"trial"} | 429
POST /v2/tg-session     {initData} -> 200 {session, exp} | 401 {error:"initdata"} | 429
GET  /v2/stations       Authorization: Bearer <session>, optional If-None-Match
                        -> 200 body + ETag | 304 + ETag | 401 {error:"session"} | 429 with Retry-After | 503
Unknown paths get 404, a wrong method 405, an unexpected error 500. A refused caller token is the reason `bad_token`.
Sessions last 7 days (trial and Telegram sessions 1 day). exp is in unix seconds. installId matches ^[A-Za-z0-9_-]{22}$.
```

## Telegram

`initData` is checked against `TG_BOT_TOKEN` as described in https://core.telegram.org/bots/webapps . A match with or
without the `signature` field is accepted. `auth_date` may be at most 1 hour old and 1 minute in the future, and `user`
needs a numeric `id`. The session subject is `tg:<id>`; the Worker does not log or store the id. Without
`TG_BOT_TOKEN` every call is 401.

## CORS

`/v2/tg-session` and `/v2/stations` only, for the origin `https://omer-dahan.github.io`: every answer, errors
included, carries `Access-Control-Allow-Origin`, `Vary: Origin` and `Access-Control-Expose-Headers: ETag`. `OPTIONS`
answers 204 and allows `GET, POST` with `authorization, content-type, if-none-match` for a day. Other origins get no
CORS headers.

## Verdict

The checks run in this order; the first failure is the `reason` in the 403.

| reason | passes when |
|---|---|
| `hash` | `requestDetails.requestHash` equals the hash of this nonce and install id |
| `stale` | `requestDetails.timestampMillis` is at most 5 minutes old and at most 1 minute in the future |
| `package` | `requestDetails.requestPackageName` and `appIntegrity.packageName` both equal `PACKAGE_NAME` |
| `app` | `appIntegrity.appRecognitionVerdict` is `PLAY_RECOGNIZED` |
| `cert` | `appIntegrity.certificateSha256Digest` contains a digest listed in `PLAY_CERT_SHA256` |
| `device` | `deviceIntegrity.deviceRecognitionVerdict` contains `MEETS_DEVICE_INTEGRITY` |

`PLAY_CERT_SHA256` takes the hex form that Play Console shows (colons optional), comma separated for more than one.
While it is empty, everyone is rejected. Strong integrity, SDK version, device activity and licensing are logged and
never block.

## Secrets

Set with `npx wrangler secret put <NAME>`; for local runs use `.dev.vars`, which git ignores.

- `SESSION_HMAC_KEY`
- `SESSION_HMAC_KEY_PREV` (optional)
- `CHALLENGE_HMAC_KEY`
- `GCP_SA_KEY`
- `TRIAL_KEYS`
- `TG_BOT_TOKEN`
- `TG_ADMIN_CHAT_ID`

## Tests

Node runs the TypeScript directly, so there is no build step.

```sh
npm install
npm test
npm run typecheck
```

## Publishing data

`tools/publish_stations.sh` exports the station file, uploads it to `ev-data/stations/current.json`, downloads it
again and compares the two. It reads `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` from
`~/.config/cloudflare/ev-api.env` (override with `EV_API_ENV`) and needs `npm install` to have run in `worker/`.

```sh
tools/publish_stations.sh                          # export, upload, verify
tools/publish_stations.sh --skip-export --dry-run  # check the current file only, no credentials needed
```

## Deployment

Deployed to `https://ev-api.bubbleindex.us.kg` on 2026-12-27. The rate limiter is active: both `[[ratelimits]]`
bindings were accepted. It is approximate; in the live check, 429 arrived after 7 stations calls in a minute against a
limit of 6.

Two weeks after a release, check who gets in and why the rest are refused:

```sh
npx wrangler d1 execute ev-api --remote --command "SELECT name, SUM(n) FROM daily_counter WHERE name LIKE 'ok|%' OR name LIKE 'no|%' GROUP BY name ORDER BY 2 DESC"
```

## v1 freeze

- date: 2026-12-28
- sha256 of `webapp/stations.json`: `74f613afd1b139bb06b540ed40a3da8ea10c8557ccfe0b24f4a9975c3b695651`
- The feed on `maps.bubbleindex.us.kg` is retired 60 days after the production release date, with the owner.
- production release: pending
