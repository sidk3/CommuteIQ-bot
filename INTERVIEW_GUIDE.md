# CommuteIQ interview handbook

**Code reference** · [develop at 4904bea](https://github.com/sidk3/CommuteIQ-bot/tree/4904bea) · Milestone 5 and scheduling follow-up · PostgreSQL revision `0009` · 29 December 2026

[Live project](https://commuteiq-bot.vercel.app/) · [Public liveness](https://commuteiq-bot.vercel.app/health/live) · [Private Telegram bot](https://t.me/CommuteIQ_bot) · [Source](https://github.com/sidk3/CommuteIQ-bot/tree/develop)

## How to use this guide

- **Five minutes before an interview** — rehearse the pitch, the request diagram, the limits table and the failure trade-off in the delivery section.
- **For a backend round** — trace one request through the linked source, then work through the SQL, concurrency and debugging exercises without looking at the answers.
- **For a design round** — explain today's constraints before proposing a queue, more workers or a new provider. The last sections distinguish improvements from shipped features.
- **For a portfolio walkthrough** — demonstrate the public page and the offline simulator. Use sample locations. Keep admin screens, personal routes, usage IDs, credentials and private chats out of screen shares.

Answers describe this repository at the revision above. First-person answers are rehearsal material. Adapt them to the work you personally did and credit tools or collaborators accurately. Estimates are calculations with assumptions. No user growth, latency percentile, uptime or commute-time savings are claimed.

## Contents

**200 questions and answers** across 13 sections. Jump to the [quick reference](#quick-reference) or the [mock interview rounds](#mock-interview-rounds).

| # | Interview topic | Questions |
| ---: | --- | ---: |
| 1 | [Project pitch and product decisions](#project-pitch-and-product-decisions) | 1–10 |
| 2 | [Architecture and technology choices](#architecture-and-technology-choices) | 11–22 |
| 3 | [Telegram, HTTP and onboarding](#telegram-http-and-onboarding) | 23–41 |
| 4 | [Google Routes, ranking and map links](#google-routes-ranking-and-map-links) | 42–61 |
| 5 | [Holiday policy and spatial reasoning](#holiday-policy-and-spatial-reasoning) | 62–71 |
| 6 | [Scheduling, concurrency and delivery guarantees](#scheduling-concurrency-and-delivery-guarantees) | 72–89 |
| 7 | [PostgreSQL, ORM, drivers and Alembic](#postgresql-orm-drivers-and-alembic) | 90–110 |
| 8 | [Quotas, billing and cost calculations](#quotas-billing-and-cost-calculations) | 111–133 |
| 9 | [Deployment, privacy and operational security](#deployment-privacy-and-operational-security) | 134–148 |
| 10 | [Testing, incidents and observability](#testing-incidents-and-observability) | 149–163 |
| 11 | [SQL and coding exercises](#sql-and-coding-exercises) | 164–172 |
| 12 | [System design and scaling follow-ups](#system-design-and-scaling-follow-ups) | 173–187 |
| 13 | [Behavioral questions and live demonstration](#behavioral-questions-and-live-demonstration) | 188–200 |

## Quick reference

| What to remember | Current value | What the number means |
| --- | --- | --- |
| Personal Google Routes budget | 3 per rolling minute, 15 per UTC day, 400 per UTC month | Across both travel modes, manual requests and scheduled estimates. Minute limit is configurable. Day and month have hard upper bounds. |
| Shared route budgets | 800 Enterprise and 800 Pro, separately, over the last 31 days | Per database across users. An unclassified historical attempt counts against both. |
| Cooldown | 120 seconds | Per commuter **and destination direction**. Persisted across restarts. |
| Briefing lead | 3 minutes by default, editable from 1 to 180 | Each direction has its own value. |
| Buffer | 10 minutes by default, editable from 0 to 120 | Stored for future arrival planning. It does not shift today's briefing. |
| Eligibility | Due time inclusive to the earlier of departure or due + 5 minutes, exclusive | A three-minute lead gives at most three minutes of eligibility. |
| Reminder | Once per occurrence, 10 minutes from the tap | Only when strictly more than 10 minutes remain. No fresh route lookup. |
| Hosted schedule | Weekdays, 08:26–08:39 and 17:56–17:59 in Asia/Kolkata | 14 + 4 = 18 scheduled HTTP requests per weekday. |
| Local live scheduler | At startup and every 30 seconds | APScheduler, one instance per job, coalescing, 60-second briefing misfire grace. |
| Telegram webhook | 1 configured delivery connection, 48-hour receipt cleanup threshold | Receipts expire opportunistically as later updates arrive. |
| Local Telegram polling | 45-second poll, 55-second outer timeout | Local live mode only. Network backoff doubles from 1 to 60 seconds. |
| Gateway and Google | 10-second default operation timeout, 8-second HTTPX timeout for Routes | No automatic Google retry. Database work lies outside the gateway's send timer. |
| Database | Local connect timeout 3 seconds, hosted 8 seconds | Local readiness wraps its DB probe in 5 seconds. |
| Traffic annotation | At least 120 seconds above static duration | Display rule only. Ranking uses actual durations. |
| Route details | Up to 3 selected cues and 2 alerts per route, up to 3 Maps via points | These limits describe different things. None promises three returned routes. |
| Geometry | More than 40 m from endpoints, at least 15 m separation for anchors | Approximate city-scale distances to route segments. |
| Notice freshness | Restrictions up to 2 days, other events up to 31 days since verification | Ended, future-verified, unverified or low-confidence notices cannot qualify. |
| Closure proximity | At most the smaller of 25 m and the event radius | Also requires a timed, high-confidence authority closure with a restriction. |
| Schema and tests | 7 application tables, 1 Alembic version table, 9 revisions, 65 passing cases in the reference run | These are snapshot counts. A skipped DB test is not a pass. |

The values above come from [configuration](src/commute/config.py), [metering](src/commute/usage.py), [local scheduling](scripts/bot.py), [hosted handlers](src/commute/hosted.py), [briefings](src/commute/briefings.py), [routing](src/commute/routing.py), [geometry](src/commute/geometry.py), [notices](src/commute/notices.py) and the [deployment guide](DEPLOYMENT.md). Provider pricing appears separately below.

## Project pitch and product decisions

### Q001. Give me your 30-second introduction.

CommuteIQ is a private Telegram assistant for repeat commutes. A commuter confirms home, office, workdays and departure times once. The bot compares traffic-aware alternatives on demand and sends scheduled briefings with recognizable turns and Maps links. I used Python, FastAPI and PostgreSQL, with a hosted webhook and tightly scheduled checks so the laptop can be off. The hardest engineering problem was controlling repeated work when updates, schedules and provider failures overlap.

### Q002. How would you expand that into a 90-second answer?

Start with the pain point. Two alternatives can show the same rounded ETA and share a road name, leaving a newcomer unable to choose. Explain the change from a summary to ordered, distinctive cues and separate navigation buttons. Trace the user command through authentication, saved preferences, budget reservation, one Google request and a Telegram reply. Finish with one measurable result and one caveat. Narrowing the scheduler cut configured checks by 85%, but adding a new departure window still requires an operator change.

### Q003. What does the project do beyond opening Google Maps?

It remembers a recurring trip, checks the user's work calendar, applies personalized briefing times, compares returned alternatives and explains where they differ. Maps supplies route estimates and handles navigation. CommuteIQ owns the timing, selection rules, presentation and cost controls.

### Q004. What is the strongest engineering claim you can demonstrate?

Two independent safeguards survive concurrent requests. A unique occurrence and row lock coordinate automatic notifications. A transaction-level operation lock serializes external quota reservations. I can show the database constraints and concurrency tests, then explain where an external send can still be lost.

### Q005. Why Telegram?

A private conversation supports location sharing, slash commands, buttons and proactive delivery without building two native clients. The trade-offs are platform dependence, access to chat content by Telegram and limited control over navigation after a link is opened.

### Q006. Who is it for?

A small, owner-approved group with predictable travel patterns. Current hosted windows suit a pair of weekday schedules in India. Public signup, worldwide event coverage and large-scale fan-out would require more engineering and operating budget.

### Q007. What makes the assistant intelligent?

The decisions are deterministic. Traffic-aware durations come from Google. Local rules evaluate closures, rank alternatives and select distinguishing instructions. There is no trained prediction model, paid LLM or generative text dependency in the runtime.

### Q008. What is implemented and what is still planned?


| Implemented | Planned or outside current scope |
| --- | --- |
| Private onboarding, edits, manual trips, per-user scheduled briefings | Open registration and arbitrary hosted schedules without operator changes |
| Car and motorized two-wheeler traffic estimates | Transit, walking and cycling estimates |
| Selected holidays, curated venue notices, support for sourced restrictions | Continuous incident feeds, Calendar OAuth and weather forecasts |
| Saved desired arrival and buffer | Automatic leave-by optimization and historical travel analytics |
| Local attempt budgets, latency records and owner usage report | Invoice reconciliation, guaranteed zero charges and a complete monitoring platform |

### Q009. How would you measure success after launch?

Measure the proportion of eligible trips with a confirmed message before departure, route fallback rate, provider latency percentiles, denied attempts and cost per completed briefing. Add opt-in feedback on whether the user recognized the route. Record missed opportunities separately because the notification table alone cannot show a tick that never ran.

### Q010. What is one product requirement that changed the architecture?

Closing the laptop ruled out relying on local polling. The hosted path accepts independent HTTP requests, puts durable state in PostgreSQL and lets an external scheduler invoke the same briefing service. The simulator remains useful without cloud credentials.

[Back to contents](#contents)

## Architecture and technology choices

### Whiteboard sketch

```mermaid
flowchart LR
  U[Commuter] --> T[Telegram]
  T -->|POST /telegram| F[FastAPI on Vercel]
  C[cron-job.org] -->|POST /briefings| F
  F --> D[aiogram dispatcher]
  F --> B[Briefings]
  D --> A[Access and onboarding]
  D --> R[RouteCommands]
  B --> R
  R --> N[Local holiday and event files]
  R --> G[GoogleRoutes via Gateway]
  G --> M[Google Routes API]
  A --> P[(Neon PostgreSQL)]
  B --> P
  R --> P
  G --> P
  F --> S[Metered Telegram reply]
  S --> T
  U -->|Tap directions| X[Google Maps client]
```

Arrows show responsibility and call direction. The Python boxes share one codebase and deployment. The Maps client opens from the user's device.

### Q011. Is this a microservices system?

It is a modular monolith with managed dependencies. Dispatch, scheduling, routing and metering are Python modules that can call each other directly. External APIs and a hosted database do not turn those modules into independently deployed microservices.

### Q012. What is the exact stack, and why is each piece there?


| Component | Reference version or service | Responsibility |
| --- | --- | --- |
| Python | 3.12 minimum | Async application, type hints and standard time zone handling |
| FastAPI / Uvicorn | 0.168.5 / 0.58.0 | Hosted ASGI endpoints and local HTTP serving respectively |
| aiogram | 3.34.0 | Telegram update models, dispatch, keyboards and Bot API client |
| Pydantic / pydantic-settings | 2.14.4 / 2.16.4 | Input validation and typed environment settings |
| HTTPX | 0.29.0 | Async Google requests and mockable HTTP transport |
| SQLAlchemy / Psycopg | 2.0.59 / 3.3.11 | ORM, SQL construction, transactions and PostgreSQL communication |
| Alembic | 1.20.1 | Ordered, reviewable database changes |
| PostgreSQL | 18 in the reference setup | Relational persistence, indexes, locking and transactional coordination |
| APScheduler | 3.11.4 | Local live worker scheduling |
| Vercel / Neon / cron-job.org | Hosted services | HTTPS functions, PostgreSQL and timed HTTP invocations |
| pytest / pytest-asyncio | 9.2.0 / 1.5.0 | Unit, async and database integration tests |
| Ruff / mypy | 0.17.8 / 2.5.0 | Formatting, lint and strict static type checks |

These are the repository pins in [requirements.lock](requirements.lock). [pyproject.toml](pyproject.toml) declares compatible ranges. They are not a claim about the newest releases.

### Q013. Why Python and FastAPI?

Most work waits for database or network I/O. Python supports the Telegram and database libraries in one async stack. FastAPI provides small HTTP handlers, dependency-friendly construction and ASGI integration. A CPU-heavy geometry workload would need profiling and potentially separate processing.

### Q014. What are ASGI, a coroutine and an event loop?

ASGI defines how an async Python application exchanges request and response events with a server. Calling an async function creates a coroutine. An event loop schedules it and can run other ready work while it awaits database or HTTP operations. A blocking CPU loop still delays other tasks on that loop.

### Q015. Does async make the scheduled sends parallel?

No. The current tick iterates pending tickets and awaits each delivery. Async allows other tasks to run during I/O. Parallelizing deliveries would need bounded concurrency, connection limits, rate controls and a policy for partial failures.

### Q016. Where do you use dependency injection?

The startup code creates the database engine, gateway, access checker, routing provider and sender. Constructors accept these objects. Tests can inject a clock, sample provider or collecting sender without a global framework container. See [hosted.py](src/commute/hosted.py) and [bot.py](scripts/bot.py).

### Q017. Which design patterns can you point to in the source?

The routing protocol permits interchangeable strategies. The Google adapter translates vendor responses into domain values. The gateway centralizes admission and timing around outbound calls. The saved onboarding step forms a finite-state conversation. Each pattern solves a specific dependency or lifecycle problem.

### Q018. Why use Protocol, frozen dataclasses and Pydantic together?

A Protocol defines required behavior structurally. Frozen dataclasses such as Trip, Route and Reply make it easier to pass and replace computed values without accidental reassignment. Pydantic checks untrusted configuration and external JSON at runtime. Python annotations alone do not validate incoming values.

### Q019. What is stateless about the hosted service?

Different invocations can serve consecutive updates. The authoritative profile, conversation step, budget and delivery state live in Neon. An instance may cache public JSON in memory, but losing that instance does not erase a commute.

### Q020. Why is there JavaScript tooling in a Python project?

The Node-related files support administration and platform setup. The bot entry point is [app.py](app.py), which loads the Python production application. A Node service is not part of the request path.

### Q021. What are the three ways to run it?

The console simulator uses sample routes and the local test database. The local live worker polls Telegram and runs APScheduler. Hosted production uses a Telegram webhook plus external scheduler calls. The local FastAPI health server runs independently of the console worker.

### Q022. Why did you avoid adding Redis, Celery or a separate message broker?

PostgreSQL already provides persistence, uniqueness, locking and a durable pending list for this workload. A separate queue adds operational work. I would reconsider when bursts, request deadlines or independently scaled consumers become a measured problem.

[Back to contents](#contents)

## Telegram, HTTP and onboarding

### Q023. Walk me through /office end to end.


```mermaid
sequenceDiagram
  participant T as Telegram
  participant A as FastAPI and aiogram
  participant P as PostgreSQL
  participant G as Google Routes
  T->>A: Authenticated POST /telegram
  A->>P: Claim update ID and check access
  A->>P: Lock commuter, read trip, save cooldown
  A->>P: Reserve route budget and commit
  A->>G: One computeRoutes request
  G-->>A: Estimates, steps and geometry
  A->>P: Record attempt outcome and latency
  A->>A: Match events, rank, format and build links
  A->>P: Reserve send budget
  A->>T: sendMessage with buttons
  A->>P: Record send outcome
  A-->>T: HTTP 204 for handled update
```

The diagram shows the successful hosted path. A repeated update exits after its claim fails. A denied route reservation avoids Google and can still produce a directions link.

### Q024. What are the production endpoints?


| Method and path | Caller or authentication | Expected response |
| --- | --- | --- |
| GET or HEAD `/` | Public | 200, landing page or headers |
| GET `/health/live` | Public | 200, small JSON response |
| GET `/health/ready` | Scheduler bearer secret | 204 when the revision and receipt table probe pass, otherwise 503 for a failed probe |
| POST `/telegram` | Telegram secret header | 204 for handled or duplicate update, 400 for invalid authenticated input |
| POST `/briefings` | Scheduler bearer secret | 204 for a successful tick including zero due, 503 on a reported failure |

Missing, incorrect or repeated authentication headers on protected routes return 403. See [hosted.py](src/commute/hosted.py).

### Q025. Why did opening the deployed URL once return 404?

There was no route registered at the root. A missing path and an unsupported method on an existing path are different conditions. The project now serves HTML for GET and headers for HEAD on the root. The Telegram callback still expects POST.

### Q026. Does a green public status prove the bot works end to end?

No. Liveness demonstrates the app can respond without waking Neon or calling Google. Readiness also checks the expected revision and reads the receipt table. Neither establishes that Telegram has the right webhook URL, Google has capacity or cron ran on time.

### Q027. What is a webhook, and how does it differ from long polling?

Telegram sends an HTTPS request when an update arrives. With polling the bot repeatedly asks Telegram for new updates and advances an offset after processing. The hosted service uses the first model. The local live worker uses the second. Do not run both against the same token. See [Telegram delivery methods](https://core.telegram.org/bots/api#getting-updates).

### Q028. Which updates are accepted and why configure one webhook connection?

The cutover registers messages and callback queries, requests one simultaneous delivery connection and preserves queued updates. That reduces ordering complexity at small scale. The database still handles conflicts because callbacks, scheduler invocations and retries can overlap.

### Q029. How does the service distinguish a Telegram request from an authorized user?

The endpoint checks the configured webhook header before parsing an update. The dispatcher then checks the sender, private chat and owner or allowlist membership. A valid webhook can contain a legitimate message from a user who has no permission to use the bot.

### Q030. How do you approve and revoke people?

The applicant sends `/id` and privately shares the numeric ID. The owner verifies it and sends `/approve <id>`. The applicant can then run `/start`. The owner can send `/revoke <id>` to suspend access and scheduled checks. The command preserves existing data. Owner access comes from configuration.

### Q031. What if someone changes their username or guesses an ID?

Authorization uses Telegram's numeric sender identity. A username is mutable. Typing someone else's ID in a normal command does not change the authenticated sender. Owner targets must be positive decimal IDs shorter than 17 digits and below 2⁵². Repeated approvals use conflict-safe insertion.

### Q032. What commands should I be ready to demonstrate?


| Command | Meaning |
| --- | --- |
| `/start`, `/help`, `/settings` | Resume the current setup step, list commands, inspect saved preferences |
| `/office`, `/home` | Home to office, office to home |
| `/home 18:00`, `/office 08:30` | Unambiguous future local time today |
| `/today` | Next regular trip on the local day, subject to workdays and holiday policy |
| `/edit morning`, `/edit home`, `/cancel` | Change a setting or abandon an edit |
| `/edit morning_lead`, `/edit evening_lead` | Change the two notice periods independently |
| `/pause`, `/resume` | Disable or re-enable automatic delivery while retaining manual routing |
| `/holidays` | Upcoming dates, sources and policy options |
| `/id`, `/approve <id>`, `/revoke <id>`, `/usage` | Identity and owner administration |

### Q033. How do slash suggestions work on mobile?

The bot compares Telegram's existing command names and descriptions with the expected list. It writes and verifies the menu only if different. There are 12 general commands and 3 additional owner commands in an owner-specific scope. Menu visibility is a convenience. The server separately enforces access.

### Q034. What happens during onboarding?

The persisted sequence is home, office, morning, evening, travel mode, working days, optional arrival and IANA time zone. Pins require confirmation. Inputs are validated before moving forward. On completion the step becomes `done`. The default aiogram conversation state machine is disabled because PostgreSQL stores progress.

### Q035. How can a user restart midway through setup?

The commuter row records the current step, editing flag, pending candidate and last processed message ID. The preference row may temporarily contain null answers. A new `/start` on an existing record resumes the appropriate prompt instead of inserting another commuter.

### Q036. What was the edge case with pasted coordinates?

Copying a location can produce `(17.4000, 78.4000)`. The parser strips one matching pair of parentheses, splits exactly one comma and checks finite latitude in [−90, 90] and longitude in [−180, 180]. A native Telegram pin also works. Invalid input leaves the user at the same step.

### Q037. Do you geocode arbitrary addresses?

No. A name resolves only against a configured, case-insensitive local directory. Duplicate or invalid entries disable that directory, while pins and coordinates still work. The text path is limited to 160 characters. This avoids paying for remote geocoding.

### Q038. What stops a failed edit corrupting the user's trip?

A candidate location stays in pending JSON until confirmed. A negative answer discards the candidate. Cancel clears a pending edit and restores the completed state. Scheduled jobs can use the last confirmed values during editing. Ordinary manual route requests ask the user to finish or cancel first.

### Q039. Which validations are easy to overlook?

Times require a valid two-digit 24-hour HH:MM. Workdays are deduplicated integers from Monday 0 to Sunday 6. IANA names must exist and be at most 100 characters. The router requires distinct home and office coordinates. Setup accepts five mode preferences but the live adapter handles only two.

### Q040. How are callback buttons secured?

The handler requires a matching private sender, checks access and parses a structured `trip:<ticket>:<action>` payload. The database query joins the ticket to that user's commuter record and checks its kind and state. Refresh and reminder also require an eligible future departure. Never trust a ticket number as proof of ownership.

### Q041. Why might a user receive no reply even though the server returned 204?

Duplicate updates and ignored chat types legitimately produce no reply. Some Telegram send errors are logged as unconfirmed and caught in the dispatcher. A 204 acknowledges HTTP processing. It does not prove that the end user received a message.

Evidence · [Telegram handlers](src/commute/telegram.py) · [Access](src/commute/access.py) · [Onboarding](src/commute/onboarding.py) · [Location parsing](src/commute/places.py)

[Back to contents](#contents)

## Google Routes, ranking and map links

### Q042. Which API actually computes the alternatives?

The Google Routes adapter sends POST to `https://routes.googleapis.com/directions/v2:computeRoutes`. The request contains endpoints, DRIVE or TWO_WHEELER, English instructions, TRAFFIC_AWARE, alternative routes enabled and GeoJSON geometry. An explicit future departure is converted to UTC with a Z suffix. Immediate trips omit that field. See the [request implementation](src/commute/google_routes.py).

### Q043. Why Compute Routes instead of a route matrix?

One trip needs detailed alternatives, navigation steps and shape information. A matrix solves many origin–destination comparisons and has a different billing unit. Here one accepted Compute Routes request can return several alternatives. The app does not send a separate request per alternative. See [Google billing units](https://developers.google.com/maps/documentation/routes/usage-and-billing).

### Q044. What does a field mask buy you?

It requests duration, static duration, distance, description, labels, warnings, selected step instructions and lengths, and overview geometry. That limits payload and parsing work. A smaller mask does not by itself guarantee a lower pricing tier. Requested features matter.

### Q045. How do you keep the provider replaceable?

The adapter implements `RoutingProvider.get_routes(trip)`. It converts vendor durations and distances into seconds and meters, extracts cues and returns Route objects. The rest of the application can use SampleRoutes offline. A real replacement would need contract tests for traffic, warnings, storage permissions and link behavior. Maps URLs currently remain Google-specific.

### Q046. What is the exact ranking rule?

Sort ascending on `(has_matching_closure, seconds, meters)`. False sorts before True. Among equally affected routes, choose the shortest travel duration and break exact ties using distance. Python's stable sort preserves input order on a complete tie. The app does not automatically adopt Google's default label.

### Q047. Can you work through a concrete ranking problem?


| Candidate | Duration | Distance | Qualifying closure | Position |
| --- | --- | --- | --- | --- |
| A | 900 s | 4.5 km | Yes | 4 |
| B | 985 s | 5.9 km | No | 3 |
| C | 970 s | 5.6 km | No | 2 |
| D | 970 s | 4.8 km | No | 1 |

D wins the exact tie with C. B, C and D all display 17 minutes after rounding up. A is fastest but demoted by the closure. This is a synthetic sorting exercise, independent of the number of alternatives returned by Google.

### Q048. Why can two 17-minute options have different ranks?

The bot sorts seconds before rounding display minutes upward. A 970-second route beats a 985-second route. The display can mark the latter as less than a minute slower. Exact equality in seconds earns a tie label. Arrival uses the original duration, so the rounded minute count may appear one minute different from clock subtraction.

### Q049. How do you calculate the traffic penalty?

Compare traffic-aware duration with the static baseline. Show extra traffic only when the difference reaches 120 seconds, then round the difference to minutes. At 119 seconds there is no annotation. A negative difference is possible and does not produce a negative penalty. This threshold does not reorder routes.

### Q050. What if every route matches a closure?

The options still appear with warnings, sorted by duration and distance, and the bot withholds the recommendation star. A point near an overview line cannot establish whether the exact lane is open. The design avoids declaring any option safe.

### Q051. How do you choose recognizable route names without another API?

Normalize descriptions and instruction text, identify names shared with alternatives and prefer distinctive roads, bridges, major junctions or landmarks. A named hotel is used only when the instructions actually mention it. Fallbacks include a distinct description and a numbered route. No Places lookup or invented landmark is involved.

### Q052. How are the highlights selected?

The algorithm scores distinctive cues, major roads, the chosen route name and named turns. It rewards the first distinguishing turn and favors cues spread across the instruction list. It then restores travel order. A high-ranked cue can therefore appear last in the displayed sequence.

### Q053. What are the actual heuristic weights?

An instruction absent from the other routes earns 3 points. A label match and major feature each add 5. A unique qualifying maneuver adds 4 and its first eligible early distinction can add 9. Certain turn or landmark terms add 2. A minor pass-by loses 5. Spacing adds up to 6. These are hand-chosen UI heuristics, independent of route ranking. See [highlights](src/commute/routing.py).

### Q054. How do you avoid giving a landmark a misleading distance?

Step lengths accumulate from the origin. Only a suitable instruction at the start of a step gets its offset. Pass-by landmarks can occur anywhere along that step, so their distances are omitted. A missing step length makes subsequent offsets unknown.

### Q055. How do you handle oversized messages?

The main route renderer tries 3, 2, 1 and then 0 highlights per option. It checks an internal ceiling of 8,000 UTF-16 little-endian bytes, equivalent to 4,000 UTF-16 code units. It falls back to a short directions reply if necessary. This check runs before the final briefing prefix. It is a conservative local rule, not a proof that every formatted payload will be accepted.

### Q056. Why does every Maps button not guarantee the displayed path?

The app builds a directions URL locally from endpoints, mode and selected via coordinates. The client can ignore points, show stops or recalculate for current conditions. Identical or missing geometry may result in an endpoint-only auto route. A button guides the client toward an alternative without locking its navigation. See [Maps URL behavior](https://developers.google.com/maps/documentation/urls/get-started#directions-action).

### Q057. What does the anchor algorithm actually do?

Take interior vertices with stride `max(1, len(path) // 80)`. Reject points within 40 meters of either endpoint. For each remaining point, compute its distance to each alternative. Pick the point with the largest minimum gap if that gap reaches 15 meters. Otherwise choose qualifying farthest points per alternative, deduplicate them and retain up to three in travel order. The stride is an approximation, not a strict cap of 80 points.

### Q058. Why convert GeoJSON coordinates?

GeoJSON returns longitude first. Application points are latitude first. The adapter validates bounds and swaps the pair once. Swapping these accidentally can still produce valid numeric values in the wrong city, so tests should use an asymmetric point with a known answer.

### Q059. What is the time complexity?

Sorting R precomputed ranking tuples costs O(R log R). Computing a closure flag can itself scan path segments. With R routes, E events and S segments per route, naive matching can cost O(R × E × S). Comparing K sampled points per route to every other route costs O(R² × K × S). The current small route set makes this reasonable. Large catalogs would need spatial filtering.

### Q060. How does the app respond when Google is unavailable?

Missing provider, local budget denial, authorization rejection, 429, timeout or malformed data produce safe messages with directions where possible. A valid empty route list gets an explicit no-route response. Missing geometry alone leaves usable duration data intact. A malformed required field can invalidate the full response.

### Q061. What would you improve in the routing experience?

Test cue usefulness with newcomers, explain when labels overlap and add route-specific user feedback without storing protected responses. Validate the Maps links on multiple clients. The current English regular expressions can miss unfamiliar names or phrasing.

[Back to contents](#contents)

## Holiday policy and spatial reasoning

### Q062. Where do holiday and event data come from?

The app ships versioned [holidays](src/commute/holidays.json), [overrides](src/commute/holiday_overrides.json) and [events](src/commute/events.json). The reference snapshot includes selected 2026 Telangana dates, a 2027 calendar and three January 2027 HITEX exhibitions. This is curated coverage with sources, not a citywide live incident service.

### Q063. What do the three policies mean?

National skips Republic Day, Independence Day and Gandhi Jayanti. Telangana also skips state general holidays and configured organization closures. Notify keeps the regular schedule. Optional and school holidays provide information only. The Indian holiday rules are gated to Asia/Kolkata and Asia/Calcutta.

### Q064. What happens when a holiday falls on a working day?

The scheduler checks the local departure date before queueing and again before sending. The user's policy determines suppression. The same policy informs `/today`. Explicit `/office` and `/home` requests remain possible. Skipping before the provider call also saves a route attempt.

### Q065. How would you correct a holiday or handle a missing year?

A date override replaces all records for that date. An empty list clears that date, even if it normally has a national rule. The app caches parsed files per instance, so deploy or restart after a change. Without regional data the fixed national rules remain available and the app can warn about incomplete coverage. A year entry alone cannot prove completeness.

### Q066. How do you decide if an event matters?

Require usable geometry, reliable evidence, sufficient confidence, freshness, a time overlap and a distance within its configured radius. Overlap means event start is before estimated arrival and event end is after departure. An event ending exactly at departure fails the test. The app checks the whole trip interval, without estimating when a particular segment is reached.

### Q067. How far from a route can an event be?

The bundled venue examples use 500 m. The schema permits a positive radius up to 3,000 m. A nearby event can trigger information without changing duration or priority. At most two relevant notices per route are retained with blocking notices prioritized.

### Q068. How is distance to a road segment calculated?

Center a local coordinate system on the event. Scale latitude by about 111,195 meters per degree and longitude by that factor times the cosine of latitude. Project the origin onto each segment, clamp the interpolation parameter to [0, 1] and take the minimum distance. A segment can pass next to the event even if both endpoints are far away.

### Q069. When can an event override the fastest ETA?

An explicit timed closure must come from an authority with restriction text. It must be fresh, high confidence, relevant at trip time and within both 25 meters and its configured radius. A venue exhibition is informational. No congestion minutes are added just because the route passes a venue.

### Q070. What are the limitations of this geometry?

Overview geometry can simplify curves, and a nearby flyover or parallel road can create a false match. The local approximation is a poor fit for global paths crossing the antimeridian. A larger deployment could use a spatial index, better geometries and direction-aware road-segment identifiers from an appropriate source.

### Q071. What happens when an event record becomes stale or malformed?

Timed restrictions and other records with restriction text expire after two days since verification. Other events expire after 31 days. Future verification timestamps and ended events are excluded. The events file is validated as a list, so a malformed record can remove coverage for the entire file. A future importer could quarantine bad rows individually.

Evidence · [Policy implementation](src/commute/notices.py) · [Geometry](src/commute/geometry.py) · [Source provenance](API_INTEGRATIONS.md#local-notices) · [Notice tests](tests/test_notices.py)

[Back to contents](#contents)

## Scheduling, concurrency and delivery guarantees

### Q072. How do two users get different briefings from the same cron job?

The job only says “check now.” PostgreSQL supplies each user's time zone, enabled flag, days, departure and lead. The application builds eligible slots independently. Using two sample weekday schedules gives the following results.

| Profile | Leave home | Morning message due | Leave office | Evening message due |
| --- | --- | --- | --- | --- |
| A | 08:40 | 08:37 | 18:00 | 17:57 |
| B | 08:30 | 08:27 | 18:00 | 17:57 |

At 17:57 one HTTP tick can create two distinct tickets and two independently metered estimates. Each user must actually complete setup first.

### Q073. Why schedule more than three exact ticks?

The windows leave a minute for a cold start before the first expected alert and cover later recovery chances until departure. The morning interval also spans the gap between the two due times. A check outside eligibility spends hosting resources but normally makes no Google request.

### Q074. What are the cron expressions?

The equivalent weekday expressions are `26-39 8 * * 1-5` and `56-59 17 * * 1-5`, both in Asia/Kolkata. Minute ranges include both ends. The 18 daily scheduler invocations are independent of how many users are due.

### Q075. If I change my time to 09:00, will the hosted job automatically adapt?

The application calculates 08:57 with the default lead, but the existing hosted morning window ends at 08:39. No invocation means no delivery. An operator must add coverage. The same caveat applies to weekend preferences, time zones, long leads and reminders. A useful improvement is warning users when their due times fall outside hosted coverage.

### Q076. What problem does the five-minute grace period solve?

A brief outage or delayed tick can leave a due briefing unsent. The test is `due <= now < min(departure, due + 5 minutes)`. With departure 08:40 and due 08:37, a check at 08:39:59 qualifies, while 08:40:00 does not. With a 30-minute lead a message 6 minutes late is already stale.

### Q077. What is the distinction between app grace and scheduler misfire grace?

The local scheduler may allow a delayed job to run within its separate 60-second misfire rule. The application still decides whether any individual notification remains useful. Hosted cron does not use the local APScheduler misfire option.

### Q078. Why compute both today and tomorrow?

A 00:05 Monday departure with a ten-minute lead is due at 23:55 Sunday. The departure date decides working day and holiday policy. Checking tomorrow finds the earlier alert. The hosted invocations would also need to cover that time for it to work in production.

### Q079. How are daylight-saving changes handled?

Save recurring local clock values and the IANA zone. Construct a local departure, convert it to UTC, round-trip it back and skip nonexistent wall times. Recurring schedules use the first occurrence of a repeated time. Explicit manual times reject ambiguity. Subtract lead time in UTC to preserve elapsed minutes.

### Q080. How does a notification move through the system?


```mermaid
stateDiagram-v2
    [*] --> pending: Due occurrence inserted
    pending --> skipped: No longer eligible
    pending --> sending: Prepare and commit intent
    sending --> sent: Telegram confirms
    sending --> unconfirmed: Send raises an exception
```

A crash in preparation can roll back and leave the row pending. A crash after committing the intent can leave it in sending. The normal dispatcher only claims pending rows.

### Q081. How do you prevent duplicates if two instances run the same tick?

A unique constraint on user, local departure day, direction and notification kind ensures one occurrence. Concurrent inserts use ON CONFLICT DO NOTHING. A worker then selects the pending row FOR UPDATE SKIP LOCKED. A competing worker skips a row being prepared. After the first worker commits sending, the pending predicate also stops a later worker.

### Q082. Do you hold database locks over network calls?

The commuter lock is released before Google, and the quota reservation commits before its outbound call. There is an important exception. The outer delivery transaction holds the notification row lock during route preparation, which can include Google I/O. It commits sending before contacting Telegram. Slow routing therefore increases database connection occupancy.

### Q083. Is delivery exactly once?

No. A database transaction cannot atomically commit a Telegram message. Sending intent is durable before the call. Uncertain sends are not blindly retried, so an alert can be lost. There is a limited retry for an explicit Telegram rate-limit rejection. Avoid promising exactly-once delivery or guaranteed arrival at a particular second.

### Q084. What if a user pauses, edits a time or loses access during preparation?

Eligibility is checked before preparing the trip and again before committing the send. The check revisits access, schedule, pause state and holiday policy. This reduces stale sends but leaves a small race after the final check. A lookup already made can still consume quota.

### Q085. What is an edge case of the unique occurrence key?

The departure clock is absent from the key. A second same-day morning briefing cannot simply be inserted after a user changes their departure if a row for that day and direction already exists. This limits duplicate alerts but may suppress a rescheduled trip. A redesign should define replacement rules for pending versus already sent occurrences.

### Q086. How do reminder and refresh differ?

Refresh asks for another estimate for the scheduled departure, subject to cooldown and budgets. Reminder schedules one lightweight message ten minutes after the tap and makes no Google call. At precisely ten minutes remaining the reminder would coincide with departure, so the button is unavailable.

### Q087. What happens if a manual check is made one minute before a scheduled one?

Both paths use the same per-direction cooldown. If an office request was just made, the scheduled path can receive a wait message instead of fresh estimates. This is a real trade-off. A possible improvement is to distinguish a recent manual lookup from a completed scheduled notification without retaining restricted response content.

### Q088. What happens if a tick is missed entirely?

When another check runs in the allowed window, it can reconstruct a due occurrence from saved preferences. After the cutoff the system skips stale pending work. An occurrence that was never enqueued may have no row at all. A missing ticket alone cannot identify the cause.

### Q089. What delivery guarantees apply to incoming webhooks?

The hosted app inserts Telegram's update ID into a table with a primary key before dispatch. A repeated ID is acknowledged without reprocessing. Rows older than 48 hours are removed on a later claim. If processing fails after the claim, a retry can be swallowed. A durable inbox with processing states is a potential improvement.

Evidence · [Briefing worker](src/commute/briefings.py) · [Notification constraints](src/commute/database.py) · [Recovery tests](tests/test_briefings.py) · [Hosted claims](src/commute/hosted.py)

[Back to contents](#contents)

## PostgreSQL, ORM, drivers and Alembic

### Q090. Why PostgreSQL?

The workload combines related profiles, unique scheduled jobs, time-window counts and multiple writers. PostgreSQL provides foreign keys, check constraints, atomic inserts, row locks, advisory locks and partial indexes. The same engine is available locally and on Neon. These features are used directly in the application.

### Q091. Could you use SQLite or a document database?

SQLite would work for an isolated prototype after adapting PostgreSQL-specific types and locking. Multiple independent hosted workers need shared durable state. A document store could represent profiles, but atomic cross-user budgets and relational integrity would need a different design.

### Q092. Can you draw the data model?


```mermaid
erDiagram
    COMMUTER ||--o| COMMUTE_PREFERENCE : configures
    COMMUTER ||--o{ LOCATION : confirms
    COMMUTER ||--o{ NOTIFICATION : receives
    COMMUTER o|--o{ API_ATTEMPT : accounts_for
    COMMUTER {
        bigint id PK
        bigint telegram_id UK
        string timezone
        string step
    }
    COMMUTE_PREFERENCE {
        bigint user_id PK,FK
        time morning
        time evening
        int morning_lead
        int evening_lead
    }
    LOCATION {
        bigint user_id PK,FK
        string kind PK
        float latitude
        float longitude
    }
    NOTIFICATION {
        bigint id PK
        bigint user_id FK
        date day
        string direction
        string kind
        string status
    }
    API_ATTEMPT {
        bigint id PK
        bigint user_id FK
        string operation
        string sku
        string outcome
    }
```

The diagram omits some fields. Two independent application tables complete the model. The approved table holds a Telegram ID even before signup. The webhook_receipt table deduplicates global update IDs. The alembic_version table belongs to migration tooling.

### Q093. Why separate internal user ID and Telegram ID?

The internal primary key is compact and stable across relationships. The external numeric ID has a uniqueness constraint and is used to find the commuter. This keeps relational references independent of Telegram identity formatting, although supporting a second identity provider would still require design work.

### Q094. Why one preference row and two location rows?

The preference primary key also references the commuter, so there is at most one preference row. Location has a composite key on user and kind, with only home and office permitted. There can be at most two confirmed locations, and fewer during setup. The router checks completeness and distinct coordinates.

### Q095. How does normalization help here?

Each attempt and notification is stored separately from the profile. Changes to a workday schedule do not rewrite those records. A short array of weekday integers and pending JSON are deliberate simplifications for small bounded values. JSONB is useful for a transient candidate, while validated final coordinates have typed columns.

### Q096. What happens if a commuter row is deleted?

Locations, preferences and notifications cascade. The usage ledger keeps its rows and sets the foreign key to null, retaining shared usage evidence. Approval is keyed separately by Telegram ID. Deleting a profile alone therefore does not revoke membership. There is no complete self-service deletion workflow yet.

### Q097. What does SQLAlchemy do that Psycopg does not?

SQLAlchemy's ORM maps classes and tracks object changes. Its SQL layer builds database-specific statements. Psycopg is the PostgreSQL driver that sends statements and parameters and decodes returned values. PostgreSQL executes the query and enforces constraints. Neon operates the hosted database.

### Q098. Show a transaction that changes one preference.


```python
async with sessions.begin() as session:
    preference = await session.get(Preference, internal_user_id)
    if preference is not None:
        preference.morning_lead = 3
```

Assume an authorized internal user ID. The session looks up the primary key, tracks the assignment and flushes a change on successful exit. An exception leaving the block causes rollback. A Python assignment by itself is not durable storage.

### Q099. What is the difference between engine, connection and session?

The engine creates connections according to the configured dialect and pool. A connection represents a database communication channel. A session manages a unit of work and tracks loaded objects, borrowing a connection when required. Concurrent tasks should use separate async sessions. A factory creates short-lived sessions.

### Q100. Why use NullPool in production?

A serverless process can be short lived, and many warm instances each retaining idle database connections can exhaust limits. NullPool closes returned connections. The cost is more connection setup and TLS overhead. Local development uses a conventional engine with a pre-ping check.

### Q101. Where do you use raw SQL?

The gateway uses a PostgreSQL transaction advisory lock and filtered aggregate counts across quota windows. The owner report also uses aggregate SQL. Parameters are bound separately from values. ORM methods remain convenient for loading profiles and changing individual fields.

### Q102. Explain ACID using the project.

Atomicity keeps related changes together on success or rollback. Consistency includes database constraints such as valid lead times. Isolation, combined with deliberate locking, stops concurrent quota reservations from both taking the final allowance. Durability lets a committed pending ticket survive an application restart. These database properties do not include Google or Telegram side effects.

### Q103. What is a partial index and why replace the old index?

The worker searches for pending rows ordered by scheduled time. A partial index on scheduled_for where status equals pending leaves historical sent rows out. That can reduce index size and maintenance for the active set. No performance multiplier is claimed without comparing query plans and representative data.

### Q104. Which fields did you remove and why?

Migration 0009 dropped commuter.created_at, commuter.updated_at and location.display_name after confirming the current app did not consume them. Location identity comes from the user, kind and coordinates. Timestamps used for cooldowns, receipt expiry, quota windows, latency and delivery still have concrete purposes.

### Q105. What is a database migration, and why use Alembic?

A migration is an ordered change to schema or existing data. Editing a model changes Python code but leaves an existing PostgreSQL table untouched. Alembic reads alembic_version, follows revision dependencies and runs pending upgrade functions. Copying data between environments is a separate operation.

### Q106. Can you summarize all nine revisions?


| Revision | Change |
| --- | --- |
| 0001 | Operation-level attempt ledger and lookup index |
| 0002 | Commuters, locations and preferences |
| 0003 | Direction-specific cooldown timestamps |
| 0004 | Briefing leads and notification ledger |
| 0005 | Approval list, attempt attribution and pricing category |
| 0006 | Hosted update receipts |
| 0007 | Per-user holiday policy |
| 0008 | Three-minute defaults, existing-value update, range constraints and transitional location default |
| 0009 | Drop three unused fields and replace the notification index |

### Q107. Why did the three-minute change require an UPDATE?

A server default is applied when an insert omits that column. Existing 30-minute rows keep their stored values. Migration 0008 changed each lead independently where it equaled 30 and preserved other values. The database could not distinguish an intentional 30-minute preference from an inherited default. That is a migration policy trade-off.

### Q108. How did you deploy a destructive change safely?

Back up and test first. Apply the compatible 0008 change so new code can omit the old required label. Deploy code that no longer depends on obsolete columns. After confirming the new version is serving, apply 0009 and verify readiness and saved data. Strict revision checks can fail temporarily between steps. This rollout is not evidence of zero downtime.

### Q109. How would you create, inspect and roll back a migration?

Use `alembic current`, inspect `alembic history`, create a candidate with `alembic revision --autogenerate -m "describe change"`, review both directions and test on a disposable database. Apply with `alembic upgrade head` and compare with `alembic check`. A tested `alembic downgrade -1` can recreate a structure. It cannot reconstruct removed values without a backup.

### Q110. How does the local-to-Neon data copy avoid inconsistent data?

Stop the old writer. The utility validates the source revision and owner, checks the target, uses a repeatable-read source snapshot and a transaction on the destination, copies rows in batches of 500 in dependency order, compares counts and resets relevant sequences. Equal counts alone do not establish field-by-field equality. See [cutover.py](src/commute/cutover.py).

Evidence · [Models](src/commute/database.py) · [Schema history](DATABASE_SCHEMA.md) · [Database guide](DATABASE_GUIDE.md) · [Migrations](migrations/versions/) · [SQLAlchemy ORM](https://docs.sqlalchemy.org/en/20/orm/quickstart.html) · [Alembic tutorial](https://alembic.sqlalchemy.org/en/latest/tutorial.html)

[Back to contents](#contents)

## Quotas, billing and cost calculations

### Q111. How many requests does each user get?

The default route budget is three attempts in a rolling minute, 15 per UTC day and 400 per UTC calendar month, shared across modes for a given commuter. A separate rolling 31-day ceiling applies to each pricing category across the database. Manual, scheduled and owner sample checks consume the applicable limits.

### Q112. What is a SKU?

A stock keeping unit is a vendor's billing category. The adapter classifies traffic-aware DRIVE requests as Pro and TWO_WHEELER requests as Enterprise. The stored category selects the local shared guard. Google determines the actual billed SKU from the requested features. See [Google's Routes billing guide](https://developers.google.com/maps/documentation/routes/usage-and-billing).

### Q113. Is the free allowance 1,000 per person?

No. Local limits are per user and per category within this database. Provider allowances apply to eligible usage under the billing account and SKU. Other linked projects can spend the allowance without appearing in the local ledger. The app cannot report the remaining Google billing balance.

### Q114. What are the reference Google price thresholds?


| Compute Routes category | Global free monthly events | Global first paid USD per 1,000 | Eligible India free monthly events | India first paid USD per 1,000 |
| --- | ---: | ---: | ---: | ---: |
| Enterprise, two-wheeler | 1,000 | $15.00 | 7,000 | $4.50 |
| Pro, traffic-aware car | 5,000 | $10.00 | 35,000 | $3.00 |

Reference figures from the [global price sheet](https://developers.google.com/maps/billing-and-pricing/pricing) and [India price sheet](https://developers.google.com/maps/billing-and-pricing/pricing-india). Confirm current pricing, account eligibility, taxes and usage before quoting a real bill. A commute in India alone does not establish pricing eligibility. An activation payment or credit is separate from runtime request costs.

### Q115. Can I configure the bot to allow 1,000 route calls per user?

Raising the environment's monthly value alone cannot do that. Settings validate a maximum monthly personal ceiling of 400 and a maximum 800 for each shared ceiling. The effective daily and monthly operation limits are clamped. A change above them would need code, test and budget review. The older 200-attempt shared policy is historical.

### Q116. Which settings control admission?

`COMMUTE_LIMITS` supplies operation budgets. `COMMUTE_ROUTES_MONTHLY_LIMIT` can lower the personal monthly cap. `COMMUTE_ENTERPRISE_LIMIT` and `COMMUTE_PRO_LIMIT` cap the two shared categories. `COMMUTE_ROUTE_COOLDOWN_SECONDS` controls the positive per-direction cooldown. A missing field inside a supplied Limits object defaults to zero. Some operations have explicit fallback defaults when the whole entry is absent.

### Q117. What are the Telegram application budgets?


| Operation | Rolling minute | UTC day | UTC month | Scope |
| --- | ---: | ---: | ---: | --- |
| sendMessage | 40 | 300 | 3,000 | Reference deployment configuration, shared across users |
| answerCallbackQuery | 40 | 300 | 3,000 | Inherits send limit values by default, separate operation counter |
| getUpdates | 60 | 3,000 | 85,000 | Reference local polling settings, unused for hosted webhook delivery |
| getMyCommands and setMyCommands | 6 | 50 | 300 | Defaults for each operation independently |
| getWebhookInfo, setWebhook and deleteWebhook | 4 | 12 | 30 | Defaults for each operation independently |

These are application budgets. They do not describe Telegram's upstream throttling. Outbound sends and callback acknowledgements use separate reservations. Incoming HTTP requests are tracked by hosting infrastructure, outside the outbound attempt ledger.

### Q118. Explain the quota algorithm in one minute.

Reject offline or unsupported operations. For Routes, require a user and a recognized category. Begin a transaction, acquire an advisory lock keyed by operation, count non-denied attempts in the relevant windows, evaluate personal and shared caps, and insert a reserved or denied row. Commit before outbound I/O. After the call, update outcome and elapsed milliseconds.

### Q119. Why not simply count and then call the provider?

Two concurrent workers can both observe 799 of 800 and both call Google. Serializing the count and insert under the same operation lock ensures the second worker sees the first reservation. A process-local lock would not coordinate independent Vercel instances.

### Q120. Why is the lock keyed by operation rather than by user?

A shared category includes multiple users and a personal total includes multiple categories. Two users must coordinate when a category has one request left. One operation lock simplifies both checks. It can become a bottleneck at higher volume, so measure contention before attempting finer locking.

### Q121. Which outcomes consume capacity?

Reserved, success and failed count. A configured budget denial is logged as denied and excluded from future consumption. Offline, missing configuration and some invalid submissions stop before insertion. A crash may leave a reserved row. Counting that row is conservative because the provider may have received the request.

### Q122. What about attempts from before category tracking?

A null SKU is counted in both shared safeguards. That can reduce capacity, but avoids silently understating either category. The owner report indicates how many unclassified entries contributed.

### Q123. What does /usage actually show?

Up to 20 current owner or approved commuter profiles with UTC day and month route attempts, plus shared 31-day totals by category. An approval without an onboarded commuter row may not appear. Revocation can remove a user from the personal list while prior attempts continue to count in the shared totals.

### Q124. Does the 120-second cooldown replace the minute limit?

No. The cooldown protects one user's specific direction and may block a repeated request before any route reservation. Switching directions uses a different timestamp, while the total budget still follows the user. The cooldown is stored before the provider call, so even a failed or denied lookup may leave a wait period.

### Q125. When do budgets reset in India?

The daily UTC boundary occurs at 05:30 IST. The UTC monthly boundary occurs at 05:30 IST on the first day of the new UTC month. The rolling minute and 31-day windows move continuously. The next calendar month does not clear the shared window.

### Q126. Work through a race between a car user and a two-wheeler user.

Assume Enterprise is at 799, Pro at 200 and personal windows permit more. One new two-wheeler attempt reaches 800. A second two-wheeler attempt is denied. A car attempt can reach Pro 201. Switching the first user's mode would leave their existing personal total intact.

### Q127. What is the expected volume for two commuters?

With 22 eligible workdays and two lookups per day, each user generates 44 scheduled route attempts. A car user plus a two-wheeler user therefore make 88 combined, split 44 and 44. Three alternatives in one response do not triple that count. Manual checks add attempts and suppressed days reduce them.

### Q128. How would you estimate charges with no free allowance left?

Assume 400 billable Enterprise and 400 billable Pro events all fall in the first paid band. Globally that is 0.4 × $15 + 0.4 × $10 = $10. Eligible India pricing gives 0.4 × $4.50 + 0.4 × $3 = $3 before taxes. If the applicable free allowances remain unused the same modeled usage would fit inside them.

### Q129. How did you calculate the 85% scheduler reduction?

Two one-hour weekday windows at one-minute intervals meant 120 scheduled checks per day. Now 14 + 4 = 18. The reduction is (120 − 18) / 120 = 85%. For 22 weekdays the count goes from 2,640 to 396. This compares configured checks, not measured infrastructure savings or Google route calls.

### Q130. What is the approximate hosting budget?

The target is zero recurring service fees within eligible free plans. At 0.25 compute units, 18 scheduled minutes plus two assumed five-minute idle periods over 22 days gives 0.25 × 28 × 22 / 60 ≈ 2.57 CU-hours. That model excludes separate manual sessions, variable compute and maintenance. Consult the dashboards for actual consumption.

### Q131. Which hosting ceilings matter?

The reference [Vercel Hobby limits](https://vercel.com/docs/plans/hobby) include one million function invocations, 4 active CPU hours and 360 GB-hours of provisioned memory. [Neon Free](https://neon.com/docs/introduction/plans) lists 100 CU-hours, 1 GB Postgres storage and 5 GB public egress per project, subject to plan terms. [cron-job.org](https://cron-job.org/en/faq/) has a 30-second request timeout. Check eligibility and changing allowances before broader use.

### Q132. Why not cache all route results?

The application caches local public calendars and notices in each process. It processes Google responses in memory and does not persist route content or geometry for future analytics. Cooldowns, suppression and one request for alternatives limit usage. Review [Routes content policies](https://developers.google.com/maps/documentation/routes/policies) before changing retention.

### Q133. Is the application guaranteed to be free?

No. Free local development requires no external provider calls. Hosted consumption, other linked projects, SKU changes, external account settings and taxes can change the bill. The application never upgrades a plan automatically. Use upstream quotas, usage review and billing alerts in addition to local guards.

Evidence · [Settings](src/commute/config.py) · [Reservation query](src/commute/usage.py) · [Budget tests](tests/test_access.py) · [Cost assumptions](COST_ESTIMATE.md)

[Back to contents](#contents)

## Deployment, privacy and operational security

### Q134. How does production keep working with the laptop shut?

Telegram posts updates to the stable Vercel domain. cron-job.org makes timed HTTP requests to the same deployment. The function opens short-lived Neon connections, makes permitted provider calls and returns a response. No runtime task depends on a loop running on the developer's machine.

### Q135. Where is the system deployed and why?

The [Vercel configuration](vercel.json) selects pdx1 to be close to the reference Neon database in Oregon. This minimizes distance for repeated database round trips. It does not guarantee the lowest end-to-end latency for an Indian commuter, and future expansion should revisit data location and network measurements.

### Q136. How does code become live?

The reference workflow reviews changes on develop, runs tests and quality checks, stages compatible migrations, deploys the reviewed checkout with the Vercel CLI, verifies the production alias and finishes any cleanup migration. Git push updates source history. A CLI-linked project does not imply Git-triggered deployment. See [deployment instructions](DEPLOYMENT.md).

### Q137. How do you prevent an accidental preview from talking to the live bot?

The production entry point checks the Vercel environment and presence of a hosted database URI. An unconfigured or preview context returns an empty application. Credentials belong in production-only configuration. The deployment excludes private environment files, local database state, dumps, development scripts and tests. See [.vercelignore](.vercelignore).

### Q138. How do you switch from polling to a webhook?

Stop the old live worker. Back up and migrate consistent data, verify authenticated readiness, then send an authenticated malformed test payload and expect 400. Check the prior webhook, synchronize menus, register the stable HTTPS endpoint with pending updates preserved and read it back. Enable both scheduler windows and monitor the next real delivery.

### Q139. How do you roll back an incompatible release?

Pause new scheduled work as needed and check which schema the prior application expects. Restore compatibility before switching to code that still reads dropped columns. A return to polling requires disabling the webhook and reconciling the latest hosted records, especially quota counters. A stale local database is not a safe substitute.

### Q140. How do you protect the two POST endpoints?

The Telegram endpoint checks X-Telegram-Bot-Api-Secret-Token. The scheduler checks a separate Authorization bearer secret that also protects readiness. The app requires exactly one header and uses compare_digest. It validates distinct 32–256-character configured secrets drawn from a restricted alphabet. See [Telegram setWebhook](https://core.telegram.org/bots/api#setwebhook) and [the app's checks](src/commute/hosted.py).

### Q141. Which service sees which data?


| Boundary | Necessary or potentially visible data |
| --- | --- |
| Telegram | Chat updates, user-shared pins, replies and Maps URLs |
| Vercel | Production configuration and requests being handled |
| Neon | Profiles, precise endpoints, preferences, usage and delivery state |
| Google Routes | Endpoints, mode and requested departure with the server request |
| Google Maps client | Endpoints and possible via points when a user opens a link |
| cron-job.org | Timing, callback URL and dedicated bearer header |

The scheduler does not need the bot token, coordinates, database credentials or Google key. Hosting providers may retain operational metadata. See [privacy notes](PRIVACY.md).

### Q142. Does SecretStr encrypt a value?

No. It reduces accidental display in common representations. A process using the value can retrieve the plaintext. The app also hides SQL parameters and avoids logging full provider bodies and sensitive URLs. Restrict access to configuration, dashboards and backups.

### Q143. How do you secure the hosted PostgreSQL connection?

The application validates the direct connection URI, restricts allowed options, forces verify-full and supplies a trusted CA bundle. Verification checks the server certificate and hostname. This protects the connection. The application does not separately encrypt stored coordinates or its backup files.

### Q144. How do you prevent injection and unintended markup?

SQL statements bind user values. The few dynamic schema identifiers come from controlled metadata or fixed code. Telegram route text is HTML-escaped before formatting. Map query parameters are URL-encoded. Validate at the boundary and use the encoder for the output context.

### Q145. Is the public landing page exposing a private trip?

The page shows a labeled example with an illustration, without reading the commuter table. It returns no-store, no-referrer and a restrictive content security policy. The public status performs no database or paid provider checks. A real route button inside Telegram is different because its URL contains coordinates.

### Q146. What is the backup strategy and its gap?

The local live worker checks hourly for a daily UTC archive, verifies its table of contents with pg_restore and keeps seven daily files. An archive listing is weaker than a restore drill. Hosted deployment does not run that local task. A production recovery plan needs verified hosted retention, protected archives, a restore exercise and agreed recovery objectives.

### Q147. What happens if a token is exposed?

Revoke or rotate the affected credential with its issuer, replace it in the appropriate secret store, redeploy if required and update the relevant integration. Verify service health and review usage and logs for unexpected activity. Removing a secret from a later commit alone does not invalidate it.

### Q148. Would you open this bot to everyone tomorrow?

No. I would review consent, data retention, account deletion and export, provider terms, stronger abuse controls, backup recovery, per-user privacy and the commercial suitability of the hosting plans. A public demo page and a restricted production bot serve different audiences.

[Back to contents](#contents)

## Testing, incidents and observability

### Q149. What kinds of tests do you have?

Pure tests cover time calculations, geometry, parsing and ranking. Adapter tests use simulated HTTP responses. Async integration tests use local PostgreSQL for locks, persistence, migrations and quota races. Hosted tests exercise handlers without a live Telegram or Google call. The reference run passed 65 cases. Test count does not establish coverage percentage.

### Q150. Why bother with real PostgreSQL in tests?

The code depends on PostgreSQL advisory locks, FILTER aggregates, conflict handling, arrays, JSONB, partial indexes and SKIP LOCKED. A mock can verify a method call while missing the actual transaction behavior. A separate test database lets the suite exercise the engine directly.

### Q151. Can developers run the project without a paid account?

Yes. Use the [README setup](README.md#try-onboarding), initialize local PostgreSQL, migrate commute_test and launch the console simulator. It explicitly forces offline mode, uses a synthetic identity and loads sample addresses. It does not send live reminders. The offline behavior prevents an existing key from turning a demo into a paid call.

### Q152. Which checks are part of the release routine?

Run pytest, Ruff lint, Ruff format checking, strict mypy and Alembic consistency checks on a configured development database. Confirm integration tests actually ran. The database fixture can skip tests without local credentials. Keep opt-in live provider checks separate from regression tests.

### Q153. Which test files would you show an interviewer?


| Evidence | What to open |
| --- | --- |
| A race for the last available request and failed-call accounting | [Foundation tests](tests/test_foundation.py) |
| Per-user and shared quota isolation | [Access tests](tests/test_access.py) |
| Two commuters, restarts, midnight, missed sends and reminder deduplication | [Briefing tests](tests/test_briefings.py) |
| Auth, duplicate webhook, staged migration and transfer | [Hosted tests](tests/test_hosted.py) |
| Coordinates, broken address book and profile isolation | [Onboarding tests](tests/test_onboarding.py) |
| Route ranking, instructions, unavailable Google and fallback | [Route tests](tests/test_routes.py) |
| Holiday policy, geometry and closure evidence | [Notice tests](tests/test_notices.py) |

### Q154. How would you test the precise boundary conditions?

Use a controlled clock and fixed fixtures. Test one instant before due, exactly due, just before expiry and exactly at departure. Compare 119 and 120 seconds of extra traffic, a point exactly 25 meters away and just beyond, a reminder with exactly ten minutes left, and the last permitted quota reservation versus the first denial.

### Q155. What would you do if a user says “I got no 08:27 briefing”?

Confirm approval, completed profile, time zone, weekday, enabled flag, morning time, lead and holiday policy. Check cron history and HTTP status. Look up the occurrence by internal user and local date, then inspect its state. A missing row suggests eligibility or invocation trouble. Pending suggests incomplete processing. Sending or unconfirmed requires checking possible delivery before any manual action.

### Q156. The homepage loads but commands fail. How would you isolate the problem?

Check authenticated readiness, actual webhook URL and last delivery error, then application error types and receipt activity. Test a simple settings request before a route. If settings succeeds, investigate route budgets, cooldown, mode and Google configuration. A public 200 alone cannot separate these cases.

### Q157. What does a 403 mean here?

A 403 at the hosted webhook or scheduler usually indicates a missing, wrong or repeated authentication header. A 403 from Google means the provider denied the request. An owner-only command from a non-owner produces a Telegram access reply. Identify the failing boundary before changing settings.

### Q158. What do you do on 429 or a timeout?

Google 429 gives a limit message with directions and no automatic retry. Telegram sendMessage may retry once after an explicit rate-limit delay of at most 30 seconds. Uncertain sends are not repeated automatically. The poller handles network errors with backoff. An admitted failed request still consumes local capacity.

### Q159. What if Neon goes to sleep or becomes unreachable?

A cold start can add latency. The public liveness route may still pass. Readiness can fail and the webhook or tick can report an error. Without a successful reservation, no metered external lookup should proceed. A complete database outage can prevent even a fallback reply because profiles and Telegram send budgets also depend on it.

### Q160. Can a successful HTTP tick overrun the scheduler's timeout?

Several sequential Google calls, database connection setups or a Telegram retry can exceed the scheduler's 30-second wait. A timeout at the caller does not establish that processing stopped. Look at persisted occurrence state before retrying and consider moving lengthy work behind a durable queue.

### Q161. What information is recorded for an external attempt?

The ledger has an operation, start time, outcome, elapsed milliseconds when finalized, and optional internal user and category. The monotonic timer begins after reservation and measures the wrapped operation. It excludes admission latency and final ledger write time. Logging avoids message bodies, endpoints and credentials.

### Q162. How would you monitor reliability in a later release?

Separate tick arrival, eligible profiles, occurrences queued, sends confirmed before departure, stale skips, provider failures, fallback replies and quota denials. Alert on missing expected ticks, long-lived sending rows and rising p95 latency. Use low-cardinality labels and internal correlation IDs. These are proposed metrics, not an existing dashboard.

### Q163. How would you handle retention as the tables grow?

Measure table sizes and query plans. Receipts already have opportunistic cleanup. Protect all active quota windows and notification deduplication requirements. Define separate expiry for finalized attempts, denied rows, notifications and backups. Roll up permitted aggregates before deleting data only after retention and privacy review.

[Back to contents](#contents)

## SQL and coding exercises

These are read-only PostgreSQL examples for a development database with synthetic records. Bind parameters such as `:owner` through SQLAlchemy. Production IDs, coordinates and secrets are unnecessary.

### Q164. Write a query to count Google attempts by outcome for the current UTC month.


```sql
SELECT outcome, count(*) AS attempts
FROM api_attempt
WHERE operation = 'google.computeRoutes'
  AND started >= date_trunc('month', now(), 'UTC')
GROUP BY outcome
ORDER BY outcome;
```

The result includes denials so you can diagnose pressure. Exclude denied rows when calculating consumed quota. Counting only successes underestimates the local budget.

### Q165. How would you show zero usage for approved commuters who made no requests?


```sql
SELECT c.id, count(a.id) AS attempts_today
FROM commuter AS c
LEFT JOIN api_attempt AS a
  ON a.user_id = c.id
 AND a.operation = 'google.computeRoutes'
 AND a.outcome <> 'denied'
 AND a.started >= date_trunc('day', now(), 'UTC')
WHERE c.telegram_id = :owner
   OR EXISTS (
       SELECT 1 FROM approved AS p
       WHERE p.telegram_id = c.telegram_id
   )
GROUP BY c.id
ORDER BY c.id;
```

The attempt conditions belong in the join so commuters without a match survive. COUNT(a.id) ignores nulls. COUNT(*) would count the unmatched left row. An approved person who has never started has no commuter record.

### Q166. How would you calculate category totals including unclassified historical usage?


```sql
SELECT
  count(*) FILTER (WHERE sku = 'pro' OR sku IS NULL) AS pro,
  count(*) FILTER (WHERE sku = 'enterprise' OR sku IS NULL) AS enterprise,
  count(*) FILTER (WHERE sku IS NULL) AS unclassified
FROM api_attempt
WHERE operation = 'google.computeRoutes'
  AND outcome <> 'denied'
  AND started >= now() - interval '31 days';
```

Adding the first two columns double-counts unclassified attempts. This is intentional in the safety check. It would be incorrect for unique total traffic.

### Q167. How do you check whether the pending index might help?


```sql
EXPLAIN (ANALYZE, BUFFERS)
SELECT id
FROM notification
WHERE status = 'pending'
  AND scheduled_for <= now()
ORDER BY scheduled_for;
```

Inspect the scan type, rows read, sorting, buffer accesses and actual time. A sequential scan can be optimal for a small table. EXPLAIN ANALYZE executes the statement, so use representative development data and restrict this example to the SELECT shown.

### Q168. Calculate the p95 latency of successful route attempts.


```sql
SELECT count(*) AS sample_size,
       percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms) AS p95_ms
FROM api_attempt
WHERE operation = 'google.computeRoutes'
  AND outcome = 'success'
  AND latency_ms IS NOT NULL
  AND started >= now() - interval '7 days';
```

This is a success-only provider measurement. Report sample size and separate failure counts. It cannot describe the complete Telegram round trip or the time users waited on failed requests.

### Q169. Write a function that determines whether a briefing is eligible.


```python
from datetime import datetime, timedelta

def within_window(now: datetime, due: datetime, departure: datetime) -> bool:
    cutoff = min(departure, due + timedelta(minutes=5))
    return due <= now < cutoff
```

Assume all inputs are aware UTC instants. This isolates the time condition. Access, holiday rules, profile status and idempotency still belong in the surrounding workflow.

### Q170. How would you implement an atomic claim on a pending delivery?

Within one transaction select the target only if pending, using FOR UPDATE SKIP LOCKED. If no row is returned, exit. Recheck eligibility and record skipped or sending. Commit before the external send and finalize separately. See [the actual delivery transaction](src/commute/briefings.py). Releasing the row lock before recording ownership would reopen the race.

### Q171. Write a minimal route-ranking function and an invariant for testing it.


```python
def ranked(routes):
    return sorted(routes, key=lambda r: (r.closure, r.seconds, r.meters))
```

Every clear route must precede every affected route. Within one closure group, durations cannot decrease, and equal durations must have nondecreasing distances. Test an empty list, exact ties, one closure, all closures and equal rounded minutes with different seconds.

### Q172. Write the event overlap predicate and explain the boundary.


```python
overlaps = event_start < arrival and event_end > departure
```

Use consistent aware timestamps. An event that starts exactly when the trip ends does not overlap. One that ends exactly as the trip begins also does not overlap. This time check still needs freshness, source confidence and geographic relevance.

[Back to contents](#contents)

## System design and scaling follow-ups

The following questions mix current limitations with design proposals. Start each answer by identifying which part exists today.

### Q173. What breaks first if you onboard 100 regular users?

At 44 estimates each, demand is about 4,400 monthly attempts. With an even split, demand is about 2,200 per category, well above the 800 rolling cap for each. The 3,000 monthly send budget is also smaller than the planned briefings alone. The application would deny work under the existing limits. This demand calculation is not a load-test result.

### Q174. How many regular users fit the current route budget?

In a hypothetical 31-day interval with 22 eligible workdays per user and no other activity, one category can cover floor(800 / 44) = 18 such users with eight attempts left. Two categories would separately cover 18 each. Calendar variation, manual traffic and failures reduce practical headroom. This is quota arithmetic, not guaranteed hosting capacity.

### Q175. How would you design for 10,000 users?

First price the workload and confirm provider rights. At 22 days and two trips per day, scheduled demand alone is 440,000 lookups a month. Maintain an indexed next_due_at per trip, claim due work in batches, enqueue durable jobs and use bounded workers with provider-level throttles. Preserve per-user isolation, backpressure, deduplication and explicit billing approval before increasing capacity.

### Q176. How would you support arbitrary schedules without waking Neon every minute?

One proposal is a small set of externally scheduled checks derived from active time clusters, reconciled when preferences change. Another is a durable delayed-job service with a next-due index. Either needs recovery for missed updates, time-zone changes, administrative API limits and a cost model. It should also tell users if their chosen time cannot be served.

### Q177. What is the current N+1 query risk?

The briefing enqueue pass fetches eligible profiles and then may check approval separately for each non-owner. Delivery performs further rechecks. A set-based initial selection using a join or EXISTS could reduce round trips. Keep a final authorization check because approval can change while a job waits.

### Q178. How would you redesign quota enforcement at high volume?

Measure lock wait time and growth of the 31-day scan first. Use indexed time buckets for historical counts and transactional counters or short rolling structures for hot windows. Acquire keys in a consistent order to avoid deadlocks. Preserve a durable attempt audit and carefully reconcile window boundaries. Never let a fast cache bypass shared limits.

### Q179. How would you prevent one user starving everyone else?

The existing personal limits bound consumption but cannot guarantee reserved capacity for a scheduled trip. Consider separate manual and scheduled admission pools, per-user fair scheduling and reserved headroom. Any split must still enforce a single shared category ceiling and explain rejected requests to users.

### Q180. Would a transactional outbox solve exactly-once delivery?

It could atomically persist the business change and an intent to send, then let another process deliver it. The current notification ledger already has some of those properties. Without provider-side idempotency or reconciliation, a crash after Telegram accepts a message but before the final write still leaves uncertainty.

### Q181. How would you make incoming webhook processing more durable?

Replace a claim-only receipt with a minimal inbox record, processing state, bounded attempts and a recovery lease. Commit the record before returning success, allow a worker to reclaim abandoned processing and make downstream operations idempotent. Minimize or protect any stored payload because it can contain personal data.

### Q182. How would you design historical commute analytics?

Collect consented, user-reported actual durations or separately licensed observations. Store source, mode, direction, time bucket and a user-specific route reference. Keep estimates distinct from actual outcomes. Report medians and variability only once the sample count is credible. Set deletion and retention rules before collection. The route API ledger does not contain journey duration.

### Q183. Why use a median and a high percentile?

The median describes a typical trip without allowing one major disruption to dominate. A higher percentile can support a more cautious departure recommendation. Report sample count and age, and avoid treating a sparse or biased sample as calibrated risk. This is proposed analytics work.

### Q184. How would you use the saved arrival time and buffer?

An initial suggestion could subtract a permitted expected journey duration and user buffer from the target. For example, 09:30 minus 35 minutes minus 10 minutes gives 08:45. Since travel time depends on departure, evaluate only a bounded number of candidates when quota allows. Communicate infeasible targets. The current three-minute briefing uses the saved departure directly.

### Q185. How would you add Google Calendar?

Use opt-in OAuth with minimal read access, protect refresh tokens separately, handle revocation and select only events relevant to a commute. Cache permitted metadata briefly, enforce operation budgets and fall back to the saved schedule when authorization fails. This is a future integration requiring quota and consent review.

### Q186. How would you add weather or a new routing provider?

Define the minimum inputs and output contract, build an offline fixture, normalize source, time and availability, and send live requests through the metering gateway. Add timeouts, contract tests, attribution and retention rules. Explain the usage forecast, free alternatives and potential charges and obtain approval before enabling any paid path.

### Q187. What would cause you to introduce PostGIS or another spatial index?

Profile event matching with a large catalog. If scanning events against every path becomes expensive, prefilter by time and indexed geographic bounds, then run precise distance checks on candidates. Preserve the separate confidence and closure rules. With three curated venue entries, that additional infrastructure has little benefit today.

[Back to contents](#contents)

## Behavioral questions and live demonstration

Use these as talking points. Supply your own role, the decision you made and what you personally verified. Do not present a hypothetical improvement as a production result.

### Q188. Tell me about a time user feedback changed your implementation.

Two routes could show similar names and the same number of minutes. A newcomer needed landmarks and turns. The response evolved toward distinctive cues in travel order and numbered Maps links built from existing response geometry. The change addressed a concrete complaint without paying for an extra Places search. The remaining uncertainty is how a particular Maps client treats waypoints.

### Q189. Describe a bug you fixed using a real user input.

A pasted coordinate pair with parentheses failed parsing. The fix accepts a matching outer pair while continuing to validate finite values and ranges. Show the regression test for parenthesized coordinates alongside malformed inputs. The lesson is to test actual formats produced by users' devices.

### Q190. Describe a cost-related engineering decision.

The original two hourly windows created 120 weekday invocations. I mapped the two requested departure patterns to their due times and narrowed coverage to 18 checks. The calculated reduction is 85%. The trade-off is that the operator must cover new schedule windows. I would demonstrate the calculation instead of claiming an 85% bill reduction.

### Q191. Describe a production change that required more than updating the source.

Shortening the briefing period affected code defaults, existing database rows, the reminder button and the external scheduler. The rollout required a data update and a configuration change, followed by a deployment and verification. An isolated Python edit would have left existing profiles and hosted triggers out of sync.

### Q192. What was the hardest reliability decision?

The application favors avoiding repeated unsolicited messages over automatically replaying uncertain sends. Explain the pending-to-sending transition, the ambiguity of external effects and an example crash. A stronger design would expose stuck tickets and support reconciliation with appropriate safeguards.

### Q193. What would you change if you started over?

Model hosted schedule coverage explicitly so an edit can warn when the chosen briefing time is unreachable. Add end-to-end observability for eligible departures, handled updates and uncertain delivery earlier. These solve concrete gaps while preserving the development simulator and cost controls.

### Q194. What did AI contribute to this project?

Separate AI-assisted software development from runtime features. Explain which requirements, design choices, code generation, reviews, debugging and tests involved assistance. Be prepared to trace an actual function and explain a decision independently. The running assistant uses deterministic business logic and provider estimates.

### Q195. How would you explain the project to a nontechnical interviewer?

A commuter tells a private Telegram bot where they travel and when they normally leave. It compares available trips just before departure and gives recognizable directions and map buttons. It can skip selected holidays and keeps working when the developer's laptop is closed.

### Q196. How would you demonstrate it in three minutes?

Use the first 30 seconds for the public page and architecture. Spend a minute on the offline onboarding and route comparison. Spend 45 seconds showing a quota or scheduling test. Finish with the 85% scheduler calculation and the delivery trade-off. Have sample output ready if the local database is offline.

### Q197. What exact offline demo should I practice?

After following [local setup](README.md#try-onboarding), run the console simulator from the repository root with the virtual environment. For a fresh demo profile, enter each line below when prompted.

```text
/start
Sample Home
Yes
Sample Office
Yes
08:30
18:00
Car
Weekdays
09:30
Asia/Kolkata
/settings
/office
/home
/quit
```

The demo profile persists in commute_test. If already configured, begin with settings and a route request. Console replies use labeled sample data. Telegram's interactive keyboard and the hosted scheduler are separate demo topics.

### Q198. What should I say if asked for performance or adoption numbers?

Use only reproducible facts such as the 65 passing reference cases, configured invocation reduction and modeled request volume. Explain what the ledger measures and what an end-to-end latency benchmark would require. Do not equate approving a person with active use, a green endpoint with uptime, or a route estimate with time saved.

### Q199. How would you answer “Why should we consider this more than an API wrapper”?

Show the state and behavior that remain when Google is replaced by a fixture. These include resumable onboarding, access control, schedule reconstruction, duplicate suppression, budget reservation, calendar policy, evidence-based ranking and formatting. Also be clear that the road network, traffic forecasts and turn-by-turn navigation come from the provider.

### Q200. What should I open if an interviewer requests a code walkthrough?

Start at [hosted_app](src/commute/hosted.py), follow [dispatcher](src/commute/telegram.py) into [RouteCommands](src/commute/routing.py), then [GoogleRoutes](src/commute/google_routes.py) and [Gateway](src/commute/usage.py). For a database interviewer, switch to [models](src/commute/database.py), [briefings](src/commute/briefings.py) and [the staged migration test](tests/test_hosted.py). End with a limitation and a test that demonstrates the behavior.

[Back to contents](#contents)

## Mock interview rounds

Pick a round and answer aloud before reviewing the linked sections.

| Round | Time | Prompts to answer in order |
| --- | --- | --- |
| Recruiter | 8 minutes | Explain the project, the intended users, a product change and one measurable result. |
| Backend | 25 minutes | Trace /office, explain session boundaries, solve the last-request race, describe webhook duplication and discuss failure after a send. |
| Database | 20 minutes | Draw the schema, explain foreign keys, write the zero-usage query, defend the partial index and plan a reversible rollout. |
| System design | 30 minutes | Estimate demand at 100 and 10,000 users, find the first bottleneck, redesign scheduling, then explain abuse prevention, provider cost and privacy. |
| Incident response | 15 minutes | Diagnose a missed alert with a healthy homepage, distinguish provider 403 from webhook 403, and decide whether an uncertain send should be retried. |

**Self-assessment** — For each answer award one point each for naming the concrete requirement, showing the mechanism in code, giving an example or boundary, acknowledging a trade-off and explaining how to verify it. Rehearse answers below four out of five.

## Maintenance notes

When the application changes, refresh the code reference, pinned versions, schema revision, verified test result, operator schedule, pricing sources and numerical examples together. Review [implementation milestones](IMPLEMENTATION_PLAN.md), [architecture](ARCHITECTURE.md), [operations](DEPLOYMENT.md), [costs](COST_ESTIMATE.md) and [troubleshooting](TROUBLESHOOTING.md). Preserve the distinction between configuration values, provider limits and measured behavior.

[Back to contents](#contents)
