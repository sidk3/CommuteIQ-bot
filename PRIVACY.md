# Local data handling

The route path is processed in memory for event filtering and directions. Each alternative button may include up to three intermediate coordinates visible to Telegram and to Google Maps when opened. No geometry is stored in PostgreSQL or sent to an event provider. The public notice files and their overrides must contain no private schedules, addresses or access tokens.

With [free hosting](DEPLOYMENT.md#free-hosting), Neon holds a copy of the PostgreSQL records including precise coordinates, identifiers and usage history. Vercel processes incoming messages and has the production credentials. cron-job.org receives the schedule, callback URL and a dedicated scheduler secret. It needs no bot token, database password or user data. Hosting services may log request metadata. Keep credentials out of URLs, previews, traces and build logs. Restrict the plaintext .local/vercel.env file like .env. Cloud deployment does not copy local address files or backup archives.

The private allowlist contains numeric Telegram IDs. Route attempts are associated with an internal user and price category. /usage shows the owner approved user IDs and counts without trip details. Revocation blocks access but preserves data. Daily PostgreSQL archives contain personal data and are excluded from Git and Docker build contexts. Backups are not encrypted by the app. Restrict access and use encrypted storage.

Enabled workday briefings automatically submit trip endpoints and planned departure to the configured route provider, then deliver the result to the private Telegram chat. Use /pause to stop automatic checks. Notification buttons verify chat identity and ownership before accessing settings or triggering a request. The notification log stores timing and delivery state without message content.

When you request directions, the Telegram button contains a URL with both endpoints. Anyone with access to the message can read them. Opening that URL sends them to Google. With live Google Routes configured, requesting an estimate also submits coordinates, transport mode and any selected departure to Google. Telegram receives the result. The application does not store Google's route responses or log navigation URLs. Before public distribution, publish applicable terms and a privacy notice and review [Google Maps attribution and storage requirements](https://developers.google.com/maps/documentation/routes/policies).

Keep .env and .local private. The latter contains the database files, server log and local cluster administrator secret. Share only source files and placeholder configuration. Never upload a whole working directory. The application connects with the non-superuser commute role. Development and tests use separate databases with the same local role.

The usage ledger stores operation names, timestamps, outcomes and latency only. Readiness returns a generic error. The HTTP launcher disables access logging.

Onboarding stores Telegram user IDs, progress, the latest processed onboarding message ID, preferences and precise locations in local PostgreSQL. A pending pin persists until confirmed or rejected, or until an edit is cancelled. Only private chats matching the sender are accepted. Coordinates appear in the private confirmation prompt and are omitted from the settings summary. Telegram receives live chat content. The simulator stays local.

The local landmark directory is shared. Never add private addresses to it. Profiles and coordinates are not application-encrypted. Keep the machine and backups private. Use test data until retention, deletion, export and production security review are complete.
