# Smart Commute Assistant cost estimate

**Expected recurring service cost in offline development is ₹0 per month.** Assume an existing computer, electricity and internet connection. No hosted database, subscriptions, AI models or automatic upgrades. Live Google Routes is optional and billable above applicable allowances. Native PostgreSQL avoids any dependency on Docker Desktop licensing.

## Monthly scenarios

Offline development makes zero external API calls. Live Telegram is configured locally. Routes checks are on demand. The following forecast assumes one Hyderabad commuter, 22 working days and two briefings per day. Estimates exclude retries, manual refreshes and other users of the same billing account.

| Service | Example monthly usage | Free limits and potential charges |
|---|---|---|
| Local Python, PostgreSQL, scheduler and storage | One machine | ₹0 service fees. The machine must be awake to deliver reminders. |
| [Telegram Bot API](https://core.telegram.org/bots/faq) | 44 scheduled messages plus interactions and polling | Normal messaging is free. Pace below one message per second per chat and about 30 per second overall. Paid broadcasts cost 0.1 Stars per excess message and stay disabled. |
| Google Compute Routes Enterprise, motorized two-wheeler | 44 baseline requests, or 88 with three morning candidates and one evening request per day | Eligible India accounts get 7,000 free monthly, then US$4.50 per 1,000 in the first paid band. Global schedule gives 1,000, then US$15 per 1,000. |
| Google Compute Routes Pro, traffic-aware car | Same volume if using a car instead | Eligible India accounts get 35,000 free monthly, then US$3 per 1,000 in the first paid band. Global schedule gives 5,000, then US$10 per 1,000. |
| Google Geocoding, optional | Two lookups on signup, zero on unchanged months | India 70,000 free monthly then US$1.50 per 1,000. Global 10,000 then US$5 per 1,000 in the first paid band. |
| [Google Calendar REST](https://developers.google.com/workspace/calendar/api/guides/quotas) | 22 morning reads plus OAuth as needed | Standard tier at no charge. Published limits of 10,000 requests/minute/project and 600/minute/user/project. Check actual project quotas. No scaled tier. |
| [Open-Meteo](https://open-meteo.com/en/pricing), optional | Up to 44 simple forecasts | Free non-commercial access up to 600/minute, 5,000/hour and 10,000/day. Review attribution and commercial licensing before wider use. Disable if ineligible. |
| Holidays, events and road restrictions | Local versioned imports, zero remote requests | ₹0 for permitted free datasets and manual overrides. Verify Telangana and national notices each year. No commercial feed assumed. Missing coverage must be disclosed. |

Maps figures use the [India price sheet](https://developers.google.com/maps/billing-and-pricing/pricing-india) and [global price sheet](https://developers.google.com/maps/billing-and-pricing/pricing). Confirm billing eligibility, selected features, account-wide free usage and taxes before activation. Hyderabad alone does not establish India pricing. At 88 Pro calls and two geocodes with unused allowances, estimated charges are US$0. If free caps were already consumed and first paid rates applied, those calls would cost about US$0.27 India or US$0.89 global before taxes. At 100 users × 88 requests, global Pro overage alone would be US$38 per month with the full free allowance available.

## Approval and alternatives

Milestone 4.5 replaces the 200-attempt shared limit with 15 per day and 400 per month per user, and an independent rolling 31-day ceiling of 800 for each category. [Two-wheeler requests use Enterprise pricing](https://developers.google.com/maps/documentation/routes/usage-and-billing). Two users at 44 checks each should incur US$0 with unused allowances. With all free allowances already exhausted, 400 Enterprise and 400 Pro requests would cost approximately US$3 total at India rates or US$10 global before tax in the first paid bands. Google counts billable events across linked projects for each SKU. Local enforcement cannot see other projects, other databases or billing adjustments. The app has no access to the billing account's remaining allowance.

### Selected free hosting path

Estimated hosting spend is ₹0/month for a personal bot on free plans. Verified Vercel Hobby and Neon Free at cutover. No paid fallback. Keep local polling off after activation. Assumptions for one profile and 22 weekdays follow.

| Provider | Expected use | Limits and failure mode |
|---|---|---|
| [Vercel Hobby](https://vercel.com/docs/plans/hobby) | 2,640 scheduled requests plus commands, callbacks and retries | 1 million function invocations, 4 active CPU hours and 360 GB-hours of provisioned memory per month. Use for personal, noncommercial activity. Exceeding a limit can interrupt service. |
| [Neon Free](https://neon.com/docs/introduction/plans) | Two one-hour weekday windows plus five idle minutes each at 0.25 CU give about 11.9 CU-hours/month, plus manual commands and maintenance | 100 CU-hours, 1 GB storage and 5 GB public transfer per project per month (storage is a continuous cap). Exhaustion can suspend compute or block writes. Keep autoscaling low and check actual consumption. |
| [cron-job.org](https://cron-job.org/en/) | One job every minute for two hours per weekday | Free with fair use. [30-second timeout](https://cron-job.org/en/faq/). Setup used three metered admin calls against a [default 100 requests/day](https://docs.cron-job.org/rest-api.html). Recurring triggers need no admin API calls. |

Avoid all-day minute checks. Keeping a 0.25 CU database awake for 730 hours uses 182.5 CU-hours. A tick checks schedules only. The usual 44 Google lookups per person still count against the same billing account. Free hosting cannot guarantee zero Maps charges. Use the provider dashboards for actual infrastructure usage. If necessary, narrow the schedule or return to local operation.

### Other hosting options

An existing always-on Linux device avoids hosting fees, excluding electricity. [Oracle Always Free](https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm) offers eligible capacity but can reclaim idle instances. [Railway Hobby](https://docs.railway.com/pricing/plans) offers managed deployment at a US$5 monthly minimum including US$5 of usage. For a worker plus PostgreSQL running 730 hours monthly, 0.4–0.8 GB combined average RAM and 0.02–0.05 average vCPU imply around US$5–10 monthly including modest storage and network usage, before taxes. This is an estimate. [Usage limits](https://docs.railway.com/pricing/cost-control) can stop workloads. No paid hosting is approved or enabled.

Live traffic estimates are the main reason to consider Google Routes. Local fixtures support development and self-hosted OSRM can provide baseline routes without live congestion. Shared pins or a local address dataset avoid paid geocoding. Manual arrival targets and local weather fixtures keep Calendar and weather optional.

Before integrating a paid service, present the need, free alternatives, forecast volume, expected spend and overage exposure for the actual deployment. Wait for explicit approval. Never enable billing, subscribe, upgrade or fall back to a paid provider automatically. A key alone grants no approval.

## Implementation status

Milestone 5 adds no recurring service or API. Local calendars and venue notices are cached in memory. Route geometry comes from the existing request and Google Maps links are assembled locally. No extra route calculations, Places lookups or paid incident feeds are enabled. Each suppressed briefing saves one planned route check. Validation used one metered sample two-wheeler request.

Milestone 4 schedules up to two route checks per configured workday per user, roughly 44 monthly for 22 workdays. Refreshes share each user's allowance. Scheduler ticks query local PostgreSQL only. Ten-minute reminders, slash suggestions and settings do not call Google.

Milestone 2 meters Telegram polls and sends using per-operation minute/day/month budgets. At 45 seconds per idle poll, a continuously running worker makes roughly 1,920 polls daily or 57,600 per 30 days. Incoming messages can increase this count. Standard polling and replies have no expected service charge. Paid broadcasts remain disabled. The simulator makes zero Telegram requests. Caches for future data providers, billing units and spend reconciliation remain planned. See [provider controls](API_INTEGRATIONS.md).

## Controls across milestones

- Default every external budget to zero. Require explicit live configuration. Set configurable per-minute, daily and monthly ceilings by provider and operation, plus per-user refresh cooldowns. Configure upstream caps where available.
- Reserve quota atomically in PostgreSQL before each outbound attempt, including polling, token refreshes and retries. Count attempts, successes, failures, latency, denied calls, cache hits, billing units and estimated spend separately. Reconcile against provider reporting. Fail closed when counters are unavailable.
- Skip non-working days and paused users. Start with one request per direction and no periodic traffic refresh. Permit up to three morning candidates only when a target and budget justify them. Deduplicate concurrent work and bound retries with timeouts and backoff.
- Cache permitted data by provider, region, time window and user where private. Expire forecasts promptly and invalidate holiday entries on import or correction. Follow [Google Routes storage restrictions](https://developers.google.com/maps/documentation/routes/policies). Default to no Google route response cache or historical snapshot storage. Use user-reported observations or separately licensed data for analytics.
