# Phase 2: streaming, live data and targets (draft)

Draft notes for `Assignments/assignment-2/assignment-2-streaming-automation.md`. Architecture only; no implementation yet. To be rearranged.

## The big picture

- **History (BTS batch data)** explains *where* and *why* Frontier is late, and is the basis for cost estimates.
- **Live data** shows *what is happening now*: flight tracking, airport delays, ground stops, weather.
- **Together** they set targets: history gives the baseline and the target, live data tracks progress against it every day.

## Streaming source: replay the held-back BTS months

The batch warehouse holds 2024-01 to 2026-05. The monthly files 2026-06 to 2026-09 are still on disk in `download_dataset/data/bts/` and are **not** in the warehouse.

Why replay them instead of streaming from the BTS download endpoint:
- BTS publishes one zip per month, 2–3 months late. It is not a live feed.
- The assignment asks for a publisher that *simulates* real-time events.
- The held-back months match the fact table schema exactly (required) and are not in the warehouse yet, so no duplicates.
- Story: the batch path has history up to May; the stream delivers "today's" flights from June on.

## Architecture: three paths

```
BATCH (exists)
download_bts.py (local) → Cloud Storage gs://group-2-flight-airline-ops/datasets/ (raw CSV.gz)
  → BigQuery Flight_Data_v1.Raw_data_v1 → notebook cleaning → Flight_Data_v1.Clean_data_v1
  → Cloud Storage gs://group-2-flight-airline-ops/processed/ (Parquet) → star schema (fact_flights + dimensions)

STREAMING (new)
Publisher: Cloud Run Job group-2-flight-publisher
  reads gs://group-2-flight-airline-ops/stream_source/ontime_2026_06.csv.gz (held-back months)
  cleans each row to the fact schema, adds event_id + event_ts, publishes one message per flight
→ Pub/Sub topic group-2-flight-events
→ Pub/Sub push subscription group-2-flight-events-push
→ Cloud Run service group-2-flight-consumer, endpoint POST /ingest
→ BigQuery Flight_Data_v1.fact_flights (existing fact table)

AUTOMATION (new)
Cloud Scheduler group-2-flight-daily-summary (cron 0 8 * * *, timezone set)
→ Cloud Run service group-2-flight-consumer, endpoint POST /summary
→ BigQuery Flight_Data_v1.daily_summary (one row per day: flights, late %, cancel %, knock-on min, F9 vs DL)
```

Design points:
- **Clean once, in the publisher.** Same rules as the batch notebook (snake_case, true/false flags, `''` → NULL, delay causes → 0 for operated flights), so streamed rows look exactly like batch rows. The consumer only validates and inserts.
- **`event_id` = the flight's natural key:** date + airline + flight number + origin + destination + scheduled departure. Pub/Sub can deliver a message twice; the consumer uses `event_id` to avoid duplicates, so the end-to-end test ("row count rises by exactly N") holds.
- **Two timestamps:** `flight_date` is the real flight date (June 2026); `event_ts` is when the event was published. The summary groups by `flight_date`.
- **Separate folder for the stream source:** `stream_source/`, apart from `datasets/` (raw batch) and `processed/`.
- **Regions:** Pub/Sub, Cloud Run and Scheduler in `us-central1`. Check `Flight_Data_v1`'s location before naming everything; BigQuery cannot join across locations.
- **8am email** (from the director's story, not a required deliverable): optional fourth box, e.g. a Looker Studio scheduled email on `daily_summary`.

## Diagram spec (for draw.io / Excalidraw)

Follows the course reference diagram (`Assignments/assignment-2/ReferenceArchitectureDiagram.png`): one outer box "Google Cloud Platform — project `group-2-flight-airline-ops`", three numbered lanes on the left, BigQuery on the right, an analytics box at the far right. Every box gets two labels: the GCP service type and the exact resource name.

Naming convention: `group-2-flight-<role>` for new resources; existing batch resources keep their names.

### Lane 1 — Existing batch platform (pre-existing)

| # | Box: service type | Resource name | Note on the box |
|---|---|---|---|
| 1a | Source (outside GCP, left edge) | BTS On-Time Performance (transtats.bts.gov), `download_bts.py` | Monthly zips → one merged CSV.gz, 2024-01..2026-05 |
| 1b | Cloud Storage (raw) | `gs://group-2-flight-airline-ops/datasets/` | `ontime_2024-01_2026-05.csv.gz`, 857 MB, untouched |
| 1c | BigQuery (raw table) | `Flight_Data_v1.Raw_data_v1` | 16,961,476 rows, 110 columns |
| 1d | BigQuery Studio notebook (transform & clean, SQL) | `explore_and_clean_gcloud.ipynb` | 9 observations, 8 transformations; replaces the reference's "Dataflow / Dataproc" box |
| 1e | Cloud Storage (processed, Parquet) | `gs://group-2-flight-airline-ops/processed/` | Optimized columnar output (export still to do) |
| 1f | → arrow into BigQuery fact table | | Label: "Load (batch)" |

### Lane 2 — Real-time streaming pipeline (added)

| # | Box: service type | Resource name | Note on the box |
|---|---|---|---|
| 2a | Cloud Storage (stream source) | `gs://group-2-flight-airline-ops/stream_source/` | Held-back BTS months 2026-06..09 |
| 2b | Publisher script (Python) | `group-2-flight-publisher` | Reads held-back rows, cleans to fact schema, adds `event_id` (flight natural key) + `event_time`, publishes one message per flight |
| 2c | Cloud Pub/Sub topic | `projects/group-2-flight-airline-ops/topics/group-2-flight-events` | Messaging topic |
| 2d | Cloud Pub/Sub push subscription | `group-2-flight-events-push` | Pushes each message to the consumer; at-least-once delivery |
| 2e | Cloud Run service (consumer) | `group-2-flight-consumer`, endpoint `POST /ingest` | Validates event, skips duplicates by `event_id`, inserts into BigQuery |
| 2f | → arrow into BigQuery fact table | | Label: "Insert (streaming)" |

### Lane 3 — Scheduled automation (added)

| # | Box: service type | Resource name | Note on the box |
|---|---|---|---|
| 3a | Cloud Scheduler | `group-2-flight-daily-summary` | Cron `0 8 * * *` (UTC), HTTP POST |
| 3b | Cloud Run service (same consumer) | `group-2-flight-consumer`, endpoint `POST /summary` | Aggregates yesterday's flights from the fact table |
| 3c | → arrow into BigQuery summary table | | Label: "Write (daily summary)" |

### BigQuery box (right) — dataset `Flight_Data_v1`

| Table | Status | Contents |
|---|---|---|
| `fact_flights` | Existing (batch), receives streamed rows | One row per flight; key columns `event_id`, `event_time`, `flight_date`, `carrier`, `origin`, `dest`, `tail_number`, delays, delay causes, `is_cancelled`. Historical + real-time events. |
| `daily_summary` | New | One row per day: flights, late %, cancel %, knock-on min/flight, F9 vs DL late %, estimated delay cost (min × $100.76) |
| Dimension tables (from Step 3) | Existing | date, airline, airport, time of day |

Draw a dashed arrow "Read & aggregate (daily)" from `fact_flights` down to `daily_summary`.

### Analytics box (far right)

Looker Studio dashboard `group-2-flight-ops-dashboard`: live scoreboard F9 vs DL, late % by hour, worst airports, KPI targets vs last month; optional 8am scheduled email of `daily_summary`.

### Optional extension lane (dashed, "future")

- Cloud Scheduler `group-2-flight-faa-poll` (every 15 min) → Cloud Run `group-2-flight-consumer` `POST /airport-status` → BigQuery `airport_status` (FAA Airport Status API, free, live delays and ground stops).
- FlightAware AeroAPI (operator `FFT`, daily pull) as the real live feed that would replace the BTS replay in production.

### Talking points per arrow (for the 3-minute walkthrough)

- **Why Pub/Sub:** decouples publisher from consumer; push subscription calls Cloud Run, so no polling code (lecture: push model, at-least-once, ack deadline, retention up to 31 days).
- **Why Cloud Run:** serverless HTTP endpoint, scales to zero, one service hosts both `/ingest` and `/summary`.
- **Why `event_id`:** at-least-once delivery means duplicates are possible; dedupe on `event_id` keeps the row count exact.
- **Why BigQuery:** analytics at scale with SQL; `fact_flights` partitioned by month and clustered by carrier + origin (lecture: partitions + clusters scan less data).
- **Why Cloud Scheduler:** cron-based trigger with no server; can be run manually for the demo.

## Live data sources

There is no free, official live feed of all American or Frontier flights.

| Source | Live? | All flights of one airline? | Cost | Fit |
|---|---|---|---|---|
| American's own API (developer.aa.com, flight status with gate and delay) | Yes | Unverified: likely American's own flights only, never other airlines (so no Frontier data). Portal blocked automated reading (HTTP 403); a third-party catalog lists only `GET /flights` and `GET /flights/{flightId}/status` | Unknown: sign-up rules and rate limits not documented anywhere readable | Don't build on it until checked in a browser |
| FlightAware AeroAPI | Yes | Yes, any airline (Frontier = operator `FFT`) | Personal tier: pay per query, first $5/month free, no minimum, 10 result sets/min, academic use allowed, no history. $0.005 per page of 15 flights for `/operators/{id}/flights/arrivals` and `/flights/{ident}` | Once-a-day pull of all ~556 daily F9 flights ≈ 37 pages ≈ $0.19/day ≈ $5.6/month (about the free allowance). Polling all F9 flights every 10 min costs far more |
| Aviationstack | Yes (~30–60 s delay) | Yes | Free plan: 100 requests/month | Demo with a few flights only |
| OAG / Cirium (FlightStats) | Yes | Yes | Commercial, free evaluation only | Enterprise-grade, not for a class project |
| FAA Airport Status (ASWS) | Yes | No airline data: delays and ground stops at ~40 major airports | Free, no key | Good add-on: explains why flights are late right now |
| OpenSky (already planned in `docs/superpowers/plans/2026-11-27-live-flight-layer.md`) | Yes | Aircraft positions only, no delays | Free (4,000 credits/day) | Shows where planes are now |

The client is Frontier (`F9`), so any live airline data bought or demoed should be Frontier's; American is only a comparison.

Recommended setup:
1. Main streaming path: BTS replay of 2026-06 to 2026-09 (matches the fact schema; free; no duplicates).
2. Second live feed: FAA Airport Status, polled by Cloud Scheduler every 10–15 min into a small `airport_status` table. Lets the dashboard show "Atlanta has a ground stop right now" next to Frontier's historical Atlanta problem.
3. Optional: AeroAPI for a handful of Frontier flights on its worst routes (e.g. LAX → ATL) to stay inside the free allowance.

Verify all prices and allowances on each vendor's pricing page before committing.

## Live use cases, tied to the Phase 1 stories

| Use case | What it does | Story | Live source |
|---|---|---|---|
| 1. Knock-on early warning | A plane's morning flight lands late: flag its next flights before they leave late. History: a plane's 6th flight is 40% likely to be late. | Knock-on chain | Flight status (AeroAPI) for F9 |
| 2. Problem-airport alert | "Atlanta has a ground stop or 45+ min delays right now." Ops moves spare planes or staff today. | Problem airports | FAA Airport Status |
| 3. Was it our fault? | Delayed for everyone at the airport (FAA says so) or only Frontier? Separates controllable from uncontrollable delay in real time. | Controllable delay | FAA + flight status |
| 4. Live scoreboard vs Delta | Today's F9 on-time % next to Delta's, against the historical gap (~9 points). | Benchmark | Flight status, or the BTS replay |
| 5. Turnaround watch | Live ground time between landing and next take-off; alert when it drops below 45 min, where history shows delays explode. | Knock-on chain | OpenSky positions or flight status |
| 6. Daily 8am summary | Yesterday's late %, cancellations, worst airports, knock-on minutes, automatically. Required by the assignment. | All | Scheduler on the warehouse |
| 7. Did the fix work? | After adding buffer at Atlanta, see within weeks whether Atlanta's late rate drops, instead of waiting for BTS's 2–3 month lag. | All | Flight status + daily summary |

For the assignment demo: use cases 4 and 6 work with the BTS replay (the required streaming path), use case 2 with the free FAA feed. The rest go on the diagram as future extensions.

## Cost analysis (history)

BTS has no money columns, so cost = BTS delay minutes × a published cost per minute.

- Industry figure: Airlines for America puts US airlines' average direct operating cost at **$100.76 per minute** of aircraft block time (2024).
- Example from Phase 1 numbers:
  - Frontier's knock-on delay is 8.0 min/flight more than Delta's (explore notebook, section 10).
  - Frontier operates about 16,700 flights a month (483,302 operated flights over 29 months).
  - 8.0 × 16,700 ≈ 133,000 extra minutes a month × $100.76 ≈ **$13.4M a month** for the knock-on gap alone.
- Present it as an **upper-bound estimate**: some delay is spent at the gate (cheaper than flying), and some extra minutes are absorbed by the schedule.

## Targets: where history and live data meet

History sets the baseline and the target; live (or streamed) data tracks progress; the 8am summary answers "are we doing better than last month?" per KPI.

| KPI | Now (history) | Target (example: close half the gap to Delta) | Tracked by |
|---|---|---|---|
| Flights 15+ min late | 27.3% | ≤ 22.7% | Live or streamed flights, daily summary |
| Knock-on delay | 11.9 min/flight | ≤ 7.9 | Daily summary |
| Turnarounds under 60 min | 46% | ≤ 35% | Schedule plus live ground time |
| Cancellations | 2.04% | ≤ 1.6% | Daily summary |
| Estimated delay cost | ≈ $13.4M/month on the knock-on gap | Lower than last month | Delay minutes × $100.76 |

Limits to state:
- A monthly KPI needs all Frontier flights. Free live APIs can't provide that; in the demo the BTS replay stands in for the live feed. A real system would need a paid feed (e.g. AeroAPI).
- BTS weather-delay minutes give history only; the FAA feed gives live conditions but no per-airline delay breakdown.
- The targets above are illustrations; real targets are Frontier management's call.

## Sources

- [Airlines for America: U.S. passenger carrier delay costs](https://airlines.org/dataset/u-s-passenger-carrier-delay-costs/)
- [View from the Wing: American adding minutes to flights](https://viewfromthewing.com/?p=241114)
- [American Airlines Flights API (apis.io)](https://apis.io/apis/american-airlines/american-airlines-flights-api/)
- [American Airlines provider (apis.io)](https://apis.io/providers/american-airlines/)
- [FlightAware AeroAPI](https://flightaware.com/commercial/aeroapi/)
- [Aviationstack pricing](https://aviationstack.com/pricing)
- [OAG developer portal](https://developers.oag.com/)
- [FlightStats getting started](https://developer.flightstats.com/getting-started/)
- [FAA Airport Status Web Service (apis.io)](https://apis.io/apis/us-dot/faa-airport-status-web-service/)
- [Best Flight Data APIs in 2026 (Geekflare)](https://geekflare.com/dev/flight-data-api/)
