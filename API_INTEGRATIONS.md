# Provider controls

## Local notices

The [Gazette of India](https://www.mha.gov.in/files/notice_document/video_67.PDF#page=3) identifies three national holidays. Regional data comes from the [2026 Telangana calendar](https://www.telangana.gov.in/downloads/calendar-2026/) (selected dates) and [Telangana G.O.Rt. 1743, 28 November 2026](https://www.simpliance.in/download/file/dXBsb2Fkcy9nb3Z0bm90aWZpY2F0aW9uL05vdGlmaWNhdGlvbl9yZWdhcmRpbmdfTGlzdF9vZl9Ib2xpZGF5c19mb3JfdGhlX3llYXJfMjAyN19pbl9UZWxhbmdhbmEucGRm) (2027 general and optional annexures). Use the numeric dates printed in the order where weekday labels differ. Recheck changes and moon sightings. The annual lists describe state offices. They cannot establish a private employer's policy.

The operator can update src/commute/holidays.json or replace a whole date in holiday_overrides.json. Keys use YYYY-MM-DD. Each value is a list of records with name, kind (national, general, optional, school or organisation), verified (ISO date), source and url. An empty list makes that date a normal workday subject to the user's usual schedule. These files ship with the app, so use only public data. Changes need a restart or redeployment. Without a regional year, national rules still apply and regional coverage is flagged.

The initial [HITEX venue calendar](https://hitex.co.in/events/upcoming.html) covers three January 2027 exhibitions. [ACETECH](https://acetechexpo.com/) also confirms its dates. Venue coordinates are approximate ([OpenStreetMap contributors via Mapcarta](https://mapcarta.com/W1385069790), [ODbL](https://www.openstreetmap.org/copyright)). The 500 m notice radius is a proximity filter. It does not predict traffic. No continuous city incident feed is connected.

Add public, sourced notices to src/commute/events.json using the bundled records as examples. Use offset-aware times with an exclusive end. Date-only entries span the local dates and disclose unknown hours. Include a restriction description for a reported restriction. A closure requires timed authority information. The app drops unverified and low-confidence reports, expires restrictions after two days and other notices after 31 days, and checks time overlap and distance to the route segments. Only high-confidence official closures within 25 m and within the configured radius demote a route. Confirm against the source since parallel roads can be close. Never add delay minutes based on proximity.

Google supplies [overview geometry](https://developers.google.com/maps/documentation/routes/traffic_on_polylines) with the same Compute Routes call. The bot selects up to three ordered points for [Maps URLs](https://developers.google.com/maps/documentation/urls/get-started#directions-action). Maps clients control final directions and waypoint support.

Keep COMMUTE_OFFLINE=true for local development. Offline and unknown operations are rejected before outbound calls. Submit each provider request through Gateway.call with a stable operation name and an async callable. Raise on failure. Disable implicit retries. The gateway allows 10 seconds by default and 55 seconds for Telegram long polling. It rejects work if it cannot reserve quota.

COMMUTE_LIMITS accepts JSON keyed by provider.operation. A synthetic example is `{"mock.read":{"minute":1,"day":5,"month":30}}`. Each omitted limit is zero. Windows are a rolling minute, UTC day and UTC calendar month. Denied configured operations and accepted attempts are recorded. Offline and unconfigured calls never reach the ledger. Budgets are per operation, so future adapters must partition shared provider quotas conservatively.

## Optional live Telegram setup

The [hosted alternative](DEPLOYMENT.md#free-hosting) uses [Telegram webhooks](https://core.telegram.org/bots/api#setwebhook). The gateway meters telegram.getWebhookInfo, telegram.setWebhook and telegram.deleteWebhook separately with configurable defaults of 4/minute, 12/day and 30/month each. Production accepts only authenticated POST requests. Inbound webhook and scheduler invocations are visible in Vercel usage and cron-job.org history. They do not poll Telegram or require an outbound scheduler API. An atomic receipt prevents duplicate processing. A crash after claiming an update can lose that reply, so send a new command if needed.

On live startup, the bot checks [private-chat commands](https://core.telegram.org/bots/api#setmycommands) and updates them only if names or descriptions differ. The getMyCommands and setMyCommands operations each default to limits of 6/minute, 50/day and 300/month. Callback acknowledgements use a separate telegram.answerCallbackQuery budget defaulting to the sendMessage limits. Each can be overridden in COMMUTE_LIMITS. Every attempt passes through the database gateway.

The live worker polls for messages and callback queries. A Telegram rate-limit rejection can trigger one metered send retry after the requested delay, up to 30 seconds. Uncertain sends are never repeated automatically. If polling runs out of budget, the worker checks again after a minute.

1. Create a dedicated bot with /newbot in [BotFather](https://core.telegram.org/bots/faq). Use a bot without an active webhook or another poller.
2. Keep the database settings in the ignored .env. Set COMMUTE_TELEGRAM_TOKEN there using the BotFather token and COMMUTE_ADMIN_ID to the owner's numeric Telegram ID. The worker requires an explicit owner. Keep both values private.
3. For live testing only, set the following example limits and offline flag in .env. Keep the database set to commute_dev.

```dotenv
COMMUTE_OFFLINE=false
COMMUTE_LIMITS={"telegram.getUpdates":{"minute":60,"day":3000,"month":85000},"telegram.sendMessage":{"minute":40,"day":300,"month":3000}}
```

4. In the same PowerShell environment as the README, run `.venv\Scripts\python scripts/bot.py --live`. Send /start in a private chat. Stop with Ctrl+C and restore COMMUTE_OFFLINE=true after testing. No webhook or public endpoint is required.

[aiogram](https://docs.aiogram.dev/en/latest/dispatcher/dispatcher.html) dispatches incoming messages. [Long polling](https://docs.aiogram.dev/en/latest/api/methods/get_updates.html) waits up to 45 seconds. Network failures back off and rate limits respect retry_after. Polls and sends each consume a separate reservation. A depleted budget stops the worker. Restart after the window resets. Uncertain sends are not automatically repeated. Use /start to retrieve the saved step.

## Local geocoding

Live users can send a Telegram location, type latitude, longitude or enter an exact case-insensitive name from COMMUTE_ADDRESS_BOOK. For public landmarks only, create .local/addresses.json in the format of data/demo_addresses.json. All users can query this shared directory. No remote geocoding is enabled. Missing or invalid data leaves pin and coordinate input available. The demo uses only the synthetic file.

## Google Routes

Route highlights use the step distances and instructions in the original response. The bot favors distinctive maneuvers and spreads the remaining cues across the trip. It omits distance markers for pass-by landmarks and after missing step lengths. Only selected highlights appear in Telegram. Maps may recalculate the path when opened.

The same request includes English step instructions. The bot looks for named turns and pass-by landmarks that distinguish the options, then falls back to a road, route description or number. A label identifies a cue in the returned instructions, not proof that every other route avoids that place. No Places lookup, extra API request or storage of instructions is involved.

The approved integration covers Compute Routes only. No subscription, billing plan or Cloud project is changed by this app.

1. In your [billing-enabled project](https://developers.google.com/maps/documentation/routes/get-api-key), enable [Routes API](https://console.cloud.google.com/apis/library/routes.googleapis.com). Create a [server credential](https://console.cloud.google.com/apis/credentials) restricted to Routes API. Restrict the source IP where feasible. Review other account usage and configure upstream quotas and billing alerts.
2. Add COMMUTE_GOOGLE_ROUTES_KEY to the ignored .env with the key value. Keep the Telegram configuration intact. Restart the live worker once. Never commit credentials. Missing keys leave directions links available.
3. From the README PowerShell environment, run `.venv\Scripts\python scripts/routes.py` for local monthly usage. Add `--live-test` only to spend one metered request on sample Hyderabad points. It never reads the saved commute. Ordinary pytest runs use simulated HTTP responses.
4. Use /office or /home. Each eligible command issues one [Compute Routes request](https://developers.google.com/maps/documentation/routes/reference/rest/v2/TopLevel/computeRoutes) with TRAFFIC_AWARE, alternative routes enabled and a narrow field mask. Google can return one route, multiple routes or none. Explicit times are converted to UTC. No automatic retries, polling or Google response cache.

With a key and live mode, each user has 3 attempts per rolling minute, 15 per UTC day and 400 per UTC month by default. Override minute, day and month through google.computeRoutes in COMMUTE_LIMITS. Daily and monthly values are capped at 15 and 400. COMMUTE_ROUTES_MONTHLY_LIMIT can further lower the monthly cap. COMMUTE_ENTERPRISE_LIMIT and COMMUTE_PRO_LIMIT each default to 800 per rolling 31 days across all users of this database. All budgets count failed and reserved requests. The sample CLI uses the owner's allowance. COMMUTE_ROUTE_COOLDOWN_SECONDS defaults to 120 per user and direction.

[Two-wheeler coverage](https://developers.google.com/maps/documentation/routes/coverage-two-wheeled) includes India. The beta warning and returned warnings accompany results. [Directions links](https://developers.google.com/maps/documentation/urls/get-started) use endpoints and travel mode. The link cannot lock Google Maps to a specific returned alternative. See [cost controls](COST_ESTIMATE.md).
