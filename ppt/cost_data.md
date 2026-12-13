# Cost data: group-2-flight-airline-ops

Measured on 13 December 2026 with the team's Google Cloud login, read-only. Prices are Google Cloud list prices for us-central1.
These are estimates (usage × list price), not the invoice; the exact bill is in the Console under Billing → Reports.
Class-exercise resources in the same project (`StudentEvent`, `orders-stream`, `fitness_*`, `publishevents`) are excluded.

## Prices used (official, checked 13 Dec 2026)

| Service | Price | Free | Source |
|---|---|---|---|
| BigQuery queries (on-demand) | $6.25 per TiB; at least 10 MB billed per query and per table | first 1 TiB a month | https://cloud.google.com/bigquery/pricing |
| BigQuery active logical storage | $0.000031507 per GiB-hour (about $0.023 per GiB a month) | first 10 GiB a month | https://cloud.google.com/bigquery/pricing |
| Cloud Run services (request-based, tier 1) | $0.000024 per vCPU-second, $0.0000025 per GiB-second, $0.40 per million requests | 180,000 vCPU-seconds, 360,000 GiB-seconds, 2 million requests a month | https://cloud.google.com/run/pricing |
| Cloud Run jobs (instance-based) | $0.000018 per vCPU-second, $0.000002 per GiB-second | | https://cloud.google.com/run/pricing |
| Pub/Sub | $40 per TiB of throughput | first 10 GiB a month per billing account | https://cloud.google.com/pubsub/pricing |
| Cloud Storage, Standard, us-central1 | $0.000027397 per GiB-hour (about $0.020 per GiB a month) | 5 GB-months, only in us-west1, us-central1, us-east1 | https://cloud.google.com/storage/pricing |
| Cloud Scheduler | $0.10 per job per 31 days | 3 jobs per billing account | https://cloud.google.com/scheduler/pricing |
| Cloud Logging | $0.50 per GiB | first 50 GiB per project a month | https://cloud.google.com/stackdriver/pricing |
| Gemini 3.1 Flash-Lite (Vertex AI) | $0.25 per 1M input tokens, $1.50 per 1M output tokens (global, standard) | | https://cloud.google.com/vertex-ai/generative-ai/pricing |

## 1. Summary

| Service | Used | At list price | After free tiers |
|---|---|---|---|
| BigQuery queries | 322.1 GiB billed, 5,502 queries, 3,460 from cache (63%) | $1.97 | $0 |
| … of which the dashboard | 7.99 GiB, 2,854 queries, 2,610 from cache (91%) | $0.05 | $0 |
| BigQuery storage | 15.17 GiB | $0.35 a month | about $0.12 a month |
| Cloud Run | 58,862 billable seconds, 85,700 requests | $1.58 | $0 |
| Pub/Sub | 80,022 messages, 151 MB | under $0.01 | $0 |
| Cloud Storage | 2.46 GB | $0.05 a month | $0 |
| Gemini, Logging, Scheduler | 17,670 tokens ($0.0065), 208 MB of logs, 4 jobs | $0.11 | about $0.10 a month |
| **Total** | | **about $4** | **about $0.20 a month** |

**Per day** (12–13 Dec 2026): about $0.08 at list price, about $0.01 after free tiers. The dashboard adds about $0.10 for
every hour it is open in a browser (1 vCPU + 1 GiB × 3,600 s); the free tier covers about 50 hours a month.

| Per day | List price |
|---|---|
| BigQuery (about 5 GiB queried + storage) | $0.04 |
| Cloud Run pipeline (consumer + publisher) | $0.02 |
| Pub/Sub, Cloud Storage | under $0.01 |
| Scheduler, logs, Gemini | $0.01 |
| **Total** | **$0.08** |
| Dashboard, per hour open | $0.10 |

## 2. BigQuery

Source: `region-us-central1.INFORMATION_SCHEMA.JOBS_BY_PROJECT`, last 180 days (all jobs are from December 2026).

| Month | Job type | Jobs | From cache | GiB processed | GiB billed |
|---|---|---|---|---|---|
| 2026-12 | LOAD | 15 | 0 | 7.76 | (loads are free) |
| 2026-12 | QUERY | 5,502 | 3,460 | 308.23 | 322.10 |

Queries by who ran them:

| Who | Queries | From cache | GiB billed |
|---|---|---|---|
| Team member 1 (aryadeepak.shinde) | 1,680 | 544 | 200.42 |
| Team member 2 (anushka.sawant) | 725 | 275 | 52.32 |
| Team member 3 (yash.annapure) | 89 | 6 | 29.93 |
| Team member 4 (mirang.bhandari) | 61 | 22 | 23.88 |
| Dashboard service account | 2,854 | 2,610 | 7.99 |
| BigQuery system (adminbot) | 16 | 0 | 5.71 |
| Consumer service account | 78 | 3 | 1.88 |

Queries per day:

| Day | Pipeline queries | Pipeline GiB | People's queries | People's GiB |
|---|---|---|---|---|
| 2026-12-04 | 0 | 0 | 334 | 90.71 |
| 2026-12-09 | 0 | 0 | 10 | 0.34 |
| 2026-12-11 | 0 | 0 | 314 | 4.82 |
| 2026-12-12 | 1,440 | 6.535 | 1,747 | 204.97 |
| 2026-12-13 (until 15:00 UTC) | 1,492 | 3.332 | 152 | 5.72 |

Storage (table metadata): `Flight_Data_v1` 14.73 GiB, `Flight_Dashboard_v2` 0.22 GiB, `Flight_Dashboard` 0.22 GiB.

## 3. Cost of each dashboard query

Source: BigQuery dry run (free) of every query in `dashboard/queries.py`, worst case: Jan 2024 to May 2026, all airports.

| Query | Page | Reads | $ per run |
|---|---|---|---|
| DRILL_FLIGHTS | Overview (airport drill-down) | 898.0 MB | 0.005105 |
| PLANE_DAY | Why we're late | 548.1 MB | 0.003115 |
| FUEL_MONTHS | Fuel | 324.5 MB | 0.001844 |
| PASSENGERS | Overview, Passengers | 215.8 MB | 0.001227 |
| ROUTES | Overview (route map) | 215.5 MB | 0.001225 |
| DRILL_ROUTES | Overview (airport drill-down) | 215.5 MB | 0.001225 |
| CAUSES | Why we're late | 92.0 MB | 0.000523 |
| summary | Overview, Cost | 82.5 MB | 0.000469 |
| EXTRA_DELAY | Fuel | 73.8 MB | 0.000420 |
| BAD_DAYS | Home (trend events) | 58.3 MB | 0.000331 |
| trend (month, week, day) | Home, Overview | 44.9 MB | 0.000255 |
| CARRIER_MONTH | Overview (compare) | 44.9 MB | 0.000255 |
| controllable (month, week, day) | Cost | 33.4 MB | 0.000190 |
| STOPPED | Home | 25.6 MB | 0.000146 |
| ORIGINS | Startup (airport filter) | 25.3 MB | 0.000144 |
| LIVE_PRIORITY | Live | 23.1 MB | 0.000131 |
| TOTAL | Home | 9.8 MB | 0.000060 |
| LIVE_CHECK | Live | 9.2 MB | 0.000060 |
| HOURLY_LATE | Overview (compare) | 8.9 MB | 0.000060 |
| LIVE_DAYS | Live | 5.4 MB | 0.000060 |
| LIVE_FEED | Live | 3.8 MB | 0.000060 |
| LIVE_SUMMARY, CHAIN_MORNING, SWAPS, CHAIN_CONTAGION, WHAT_IF, LIVE_DATA_CHECKS, AIRLINES | various | under 0.1 MB | 0.000060 (10 MB minimum) |
| Ask the data / explore (132 combinations) | Ask the data | 53.9 MB median, 64.2 MB largest | about 0.0003 |

All 32 named queries once, nothing cached: 3,204 MB billed, $0.0182. The free 1 TiB a month covers about 343 such sweeps.

Safety limits: every dashboard query is refused above 1 GB (`dashboard/bq.py`), Ask the data above 100 MB (`dashboard/ai.py`).
The pipeline and people's own queries in BigQuery Studio have no cap.

Caching: BigQuery keeps identical query results for about 24 hours (free, 0 bytes billed) until a table they read changes.
The dashboard also keeps its own copy (`st.cache_data`): 1 hour for history, 25 seconds for live data; those send no query at all.

## 4. Cloud Run

Source: Cloud Run API and Cloud Monitoring (`run.googleapis.com/container/billable_instance_time`, `request_count`).

| Service or job | Size | Billable seconds | Requests or runs |
|---|---|---|---|
| group-2-flight-dashboard (service) | 1 vCPU, 1 GiB, 0–2 instances | 57,159 (12 Dec: 3,520; 13 Dec: 53,940) | 850 requests (12 Dec: 360; 13 Dec: 493) |
| group-2-flight-consumer (service) | 1 vCPU, 512 MiB, 0–5 instances | 1,031 (12 Dec: 746; 13 Dec: 285) | 84,852 requests (12 Dec: 63,996; 13 Dec: 20,856) |
| group-2-flight-publisher (job) | 1 vCPU, 1 GiB | 617 (12 Dec: 316; 13 Dec: 301) | 12 executions |
| group-2-flight-downloader (job) | 1 vCPU, 2 GiB | 60 (13 Dec) | 2 executions |

Monitoring shows data for the dashboard and consumer only from 12–13 Dec, probably because they were redeployed.

## 5. Pub/Sub, Cloud Storage, Gemini, Logging, Scheduler

| Item | Measured |
|---|---|
| Topic `group-2-flight-events` | 80,022 messages (12 Dec: 59,108; 13 Dec: 20,914), 66.3 MB billed (12 Dec: 49.0 MB; 13 Dec: 17.3 MB) |
| Subscription `group-2-flight-events-sub` | 84.9 MB billed |
| Dead-letter topic `group-2-flight-events-dlq` | 2 messages |
| Bucket `group-2-flight-airline-ops` | 856.8 MB |
| Bucket `group-2-flight-airline-ops-raw` | 994.5 MB |
| Bucket `group-2-flight-airline-ops-processed` | 610.3 MB |
| Gemini (`gemini-3.1-flash-lite`) | 16,020 input tokens, 1,650 output tokens |
| Logging | 208.1 MB ingested (12 Dec: 76.3 MB; 13 Dec: 77.8 MB) |
| Scheduler jobs | `group-2-flight-publish-job` 06:00 daily, `group-2-flight-download-job` 05:00 Mondays, `group-2-flight-summary-job` 08:00 daily, `job` (paused) |

## 6. Not checked

- The real invoice (only in Billing → Reports).
- Cloud Monitoring alert charges.
- That the `-raw` and `-processed` buckets are in us-central1, which the 5 GB free tier needs.
