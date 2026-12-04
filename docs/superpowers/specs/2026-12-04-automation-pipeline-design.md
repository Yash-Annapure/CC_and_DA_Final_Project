# Automated Incoming-Flights Pipeline: Design

Group 2 · Flight & Airline Operations · 2026-12-04 · status: proposed

## Intent and why

The Assignment 1 brief says: *"No streaming, no automation — that comes later in the project."* Today's
Assignment 2 is expected to add that automation to the existing pipeline. It also covers final-project
requirements 7 (simulate incoming data), 8 (receive, validate, process), 9 (automate a recurring operation)
and 14 (dashboard reflects new data).

The aim is to show **new flight data arriving and reaching the dashboard with nobody running anything**,
using the professor's reference architecture (Week 2 slides 71–72: app → Pub/Sub → BigQuery →
scheduled queries / Looker).

## Goals

- The held-back flights (**2026-06-01 → 2026-09-30**, ~2.4M flights) arrive automatically, **one operating day at a time**.
- Each arriving day is validated, cleaned with **exactly the same rules as `Clean_data_v1`** (notebook
  `explore/explore_and_clean_gcloud.ipynb`, section 10), and appended to `Clean_data_v1`.
- The Looker Studio dashboard shows new days without any manual refresh or script.
- After setup, everything runs in GCP. No laptop is involved.
- Cost stays inside the free tiers.

## Non-goals

- Dataflow, Cloud Run, Cloud Workflows, Composer.
- Fetching real new BTS months (October 2026 is due mid/late December). This can be added later as a second cron job.
- The live OpenSky layer.
- Changing `Clean_data_v1`'s schema, or building the star schema (that is the teammate's area).

## Anti-goals (failure even if it "works")

- Any step that only runs while someone's laptop is on.
- Anything that bills while idle (a Dataflow streaming job, a Composer environment).
- Touching classmates' resources: App Engine services `default` and `yash-app`, and topics `orders-stream`,
  `practiceEvent`, `Studentevent`, `StudentEvent`.
- A re-run or retry that creates duplicate flights.

## Constraints (verified 2026-12-04)

| Thing | Fact |
|---|---|
| App Engine | App already exists, region **`us-central`** (permanent). Services `default`, `yash-app`. Default SA `group-2-flight-airline-ops@appspot.gserviceaccount.com` |
| App Engine buckets | The default (`…appspot.com`) and staging buckets were **deleted this morning**, so deploys must pass `--bucket` |
| `cron.yaml` | Applies to the whole App Engine app: deploying it **replaces all** App Engine cron jobs. There are none today; re-check before deploying |
| Bucket | `gs://group-2-flight-airline-ops` (us-central1). Only `datasets/` exists |
| BigQuery | Dataset `Flight_Data_v1` (us-central1). `Clean_data_v1` has 16,961,476 rows, 29 cols, monthly partitions on `flight_date`, clustered `carrier, origin` |
| Team practice | The user runs cloud commands (console/CLI). Claude writes files |
| Free tiers | BigQuery 1 TiB queries/month (shared) · Pub/Sub 10 GiB/month · App Engine F1 28 instance-h/day |

## Approaches considered

| | Approach | Trade-off | Outcome |
|---|---|---|---|
| A | Event chain: Pub/Sub → Cloud Run subscribers per step | Uses Pub/Sub, but the flow is spread over several triggers with no single run view, and needs custom subscriber code | Dropped |
| B | Cloud Workflows orchestrating fetch → transform → load | Clearest run view, but a tool not covered in class | Dropped |
| **C** | **Professor's pattern: publisher → Pub/Sub → BigQuery subscription → scheduled query → Looker** | Maps 1:1 to the lecture slides. Only one small app is code; the rest is console configuration. Nearly free | **Chosen** |

- **Publisher host:** **App Engine** was chosen by the user, because it matches the slides and the app already exists in the right region. The alternative was a Cloud Run job plus Cloud Scheduler.
- **Dashboard data source:** **materialized views** (Claude's call). Looker directly on `Clean_data_v1` would scan about 1 GB per chart refresh and filter change, which would use up the shared 1 TiB. A summary table rebuilt by the scheduled query is the fallback.

## Design

```
gs://…/incoming/ontime_2026_06..09.csv.gz        (held-back BTS months, raw format)
        │  App Engine cron, hourly
        ▼
App Engine service "flight-publisher"  ── one operating day per run ──►  Pub/Sub topic "flight-events"
                                                                               │ BigQuery subscription (no code)
                                                          bad messages ──► "flight-events-dlq"
                                                                               ▼
                                                              Flight_Data_v1.incoming_flights
        BigQuery scheduled query, hourly at :20  (same cleaning as notebook §10, MERGE, idempotent)
                                                                               ▼
                                     Flight_Data_v1.Clean_data_v1  (+ one row per run in pipeline_runs)
                                     BigQuery auto-refreshes ▼
                                     mv_daily_carrier_airport · mv_daily_carrier_hour
                                                                               ▼
                                                           Looker Studio "Frontier Ops Dashboard"
```

### 1. Source files and state
- Upload the four held-back monthly files, unchanged, from the local BTS download (`download_dataset/data/bts/`
  or `data/bts/`) to `gs://group-2-flight-airline-ops/incoming/ontime_2026_MM.csv.gz` (MM = 06…09).
- Replay state is the object `incoming/_state.json` = `{"next_date": "2026-06-01"}`. Reset the replay by rewriting it.

### 2. Publisher: App Engine service `flight-publisher`
- Standard environment, `python312`, instance class F1, `max_instances: 1`. Flask + `google-cloud-pubsub` + `google-cloud-storage`.
- Endpoint `GET /tasks/publish-next-day`. It returns **403 unless the request carries `X-Appengine-Cron: true`**
  (App Engine strips this header from outside requests, so it can't be spoofed).
- Each call:
  1. Read the state.
  2. If `next_date > 2026-09-30`, return 200 "replay complete".
  3. Otherwise stream that month's file (`blob.open` + `gzip` + `csv`, row by row: never load the month into memory),
     keep rows where `FlightDate == next_date`, and publish each as one JSON message.
  4. Wait for every publish to succeed, **then** advance `next_date` by one day.
  5. If any publish fails, return 500 without advancing. The next run repeats the day, and downstream de-duplication absorbs the repeats.
- `cron.yaml`: `every 1 hours`. For the demo, use **Force run** on the job in the Cloud Scheduler console to advance a day immediately.
- Message fields: the 28 raw BTS columns the cleaning SQL reads, under their raw names and with the types Raw_data_v1 got from auto-detection.
  Empty CSV values become JSON `null`.

| Type | Fields |
|---|---|
| DATE (`"YYYY-MM-DD"`) | `FlightDate` |
| INT64 | `DayOfWeek`, `Flight_Number_Reporting_Airline`, `CRSDepTime`, `CRSArrTime` |
| FLOAT64 | `DepDelay`, `ArrDelay`, `ArrDel15`, `TaxiOut`, `TaxiIn`, `AirTime`, `Distance`, `Cancelled`, `Diverted`, `CarrierDelay`, `WeatherDelay`, `NASDelay`, `SecurityDelay`, `LateAircraftDelay` |
| STRING | `Reporting_Airline`, `Tail_Number`, `Origin`, `OriginCityName`, `OriginState`, `Dest`, `DestCityName`, `DestState`, `CancellationCode` |

### 3. Pub/Sub
- Topic `flight-events`, with no topic schema (Claude's call: Avro's JSON encoding makes nullable fields awkward, so the BigQuery table schema enforces types instead).
- Dead-letter topic `flight-events-dlq`, plus a pull subscription `flight-events-dlq-sub` for inspecting rejects.
- BigQuery subscription `flight-events-to-bq` writes to `Flight_Data_v1.incoming_flights`:
  - **Use table schema**: on.
  - **Write metadata**: on.
  - **Drop unknown fields**: off (strict).
  - Dead-letter after 5 attempts.

### 4. Landing table `Flight_Data_v1.incoming_flights`
- Columns: the 28 message fields with the types above, plus `subscription_name STRING`, `message_id STRING`,
  `publish_time TIMESTAMP` and `attributes STRING`.
- **Validation layer 1:** `FlightDate`, `Reporting_Airline`, `Flight_Number_Reporting_Airline`, `Origin`, `Dest`
  and `CRSDepTime` are `REQUIRED`. A message that is missing them, or has a wrong type, goes to the dead-letter topic instead of the table.
- Partitioned by `DATE(publish_time)`, so the hourly query scans only recent arrivals.
- Also `Flight_Data_v1.pipeline_runs`: `run_time TIMESTAMP`, `rows_seen INT64`, `rows_inserted INT64`.

### 5. Scheduled query `incoming_to_clean` (hourly, starting :20 so the :00 publish has landed)
- A script that:
  1. Takes `incoming_flights` rows with `publish_time` in the last 2 days.
  2. Applies the **notebook §10 SELECT unchanged** (same renames, NULLIFs, BOOLs, reason mapping, delay-cause rule).
  3. De-duplicates on the notebook's key (`FlightDate, Reporting_Airline, Flight_Number_Reporting_Airline, Origin, Dest, CRSDepTime`).
  4. `MERGE`s into `Clean_data_v1` `ON` that key `AND T.flight_date >= '2026-06-01'` (pruning the target to the held-back partitions), `WHEN NOT MATCHED THEN INSERT`.
  5. Logs `@@row_count` to `pipeline_runs`.
- **Validation layer 2:** the same de-duplication and cleaning rules as the batch pipeline. Re-running is harmless.
- It runs under the creating user's (Owner) credentials.

### 6. Dashboard layer: materialized views on `Clean_data_v1`
Both are partitioned by `DATE_TRUNC(flight_date, MONTH)` (aligned with the base table) and refreshed automatically and incrementally by BigQuery.

| View | Grain | Measures |
|---|---|---|
| `mv_daily_carrier_airport` | `flight_date, carrier, origin, origin_state` | flights, operated, late_15, cancelled, cancelled_by_carrier, SUM of the 5 delay-cause minutes, SUM arr_delay_min |
| `mv_daily_carrier_hour` | `flight_date, carrier, sched_dep_hour` | flights, operated, late_15, SUM late_aircraft_delay_min |

Fallback: if BigQuery rejects an expression in a materialized view, build the same aggregates as tables, refreshed for the affected months inside the scheduled query.

### 7. Looker Studio report "Frontier Ops Dashboard"
- Data sources: the two views. Data freshness: 1 hour.
- Controls: date range and carrier. A scorecard shows **latest flight date loaded**, which visibly advances as the automation runs.
- Page 1: delay minutes by cause, F9 vs NK, G4, WN, DL (stacked bar). Page 2: % of flights 15+ min late by scheduled hour (line).
  Page 3: F9 top-10 origins by delay minutes and cancellations (bar), plus a map by `origin_state`.

### Permissions
- **App Engine default SA:**
  - `roles/pubsub.publisher` on `flight-events`;
  - `roles/storage.objectUser` on the bucket (read `incoming/`, write `_state.json`).
- **Pub/Sub service agent** (`service-<PROJECT_NUMBER>@gcp-sa-pubsub.iam.gserviceaccount.com`):
  - `roles/bigquery.dataEditor` and `roles/bigquery.metadataViewer` on `Flight_Data_v1`;
  - `roles/pubsub.publisher` on `flight-events-dlq`;
  - `roles/pubsub.subscriber` on `flight-events-to-bq`.

### Cost (whole replay)

| Item | Estimate |
|---|---|
| Publisher | 122 useful runs, F1, inside the free instance-hours |
| Pub/Sub | ~2.4M messages × ~0.6 KB ≈ 1.5 GB, inside the free 10 GiB |
| BigQuery subscription writes | Cents |
| Scheduled query | Scans 2 days of `incoming_flights` plus the key columns of the held-back partitions: MBs per run |
| Views and Looker | Incremental refreshes, and charts read small views: MBs per chart |

### Pace
One operating day per hour means the whole Jun–Sep replay takes about 5 days. The cadence is a single line in `cron.yaml`. For the demo, use Force run.

## Contract with the teammate's pipeline
- The automation appends into **`Flight_Data_v1.Clean_data_v1` and relies on its 29-column schema and name**.
- If the teammate rebuilds `Clean_data_v1` with `CREATE OR REPLACE`, the appended Jun–Sep rows disappear. Afterwards, run the scheduled query's SQL once **without the 2-day window** to re-insert everything that has arrived so far.
- If they rename the dataset or tables, update the three SQL files and the subscription's target table.

## Repo layout

```
automation/publisher/   main.py · requirements.txt · app.yaml · cron.yaml
automation/sql/         01_tables.sql (incoming_flights, pipeline_runs) · 02_incoming_to_clean.sql · 03_dashboard_views.sql
automation/README.md    console/CLI setup steps for the user to run
```

## Left to the builder
- Flask code structure, the exact SQL text, Looker styling and colours.
- Message batching settings and exact log wording.
