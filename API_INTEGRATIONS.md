# Provider controls

No live adapters are registered. Keep COMMUTE_OFFLINE=true. Offline and unknown operations are rejected before database or network I/O. Future adapters must submit each individual request through app.state.gateway.call, with a stable operation name and an async callable. Raise on failure. Disable implicit retries. The gateway sets a 10-second attempt timeout and rejects work if it cannot reserve quota.

COMMUTE_LIMITS accepts JSON keyed by provider.operation. A synthetic example is `{"mock.read":{"minute":1,"day":5,"month":30}}`. Each omitted limit is zero. Windows are a rolling minute, UTC day and UTC calendar month. Denied configured operations and accepted attempts are recorded. Offline and unconfigured calls never reach the ledger. Budgets are per operation, so future adapters must partition shared provider quotas conservatively.

No response caches, billing reconciliation or automatic retries are active. Add provider-specific caching only when licensing allows. See [cost controls](COST_ESTIMATE.md).

For future live Telegram testing create a bot with /newbot via [BotFather](https://core.telegram.org/bots/faq). Keep the token private. Configuration and polling arrive in Milestone 2. Do not add a token yet. Google billing, OAuth and weather are disabled.
