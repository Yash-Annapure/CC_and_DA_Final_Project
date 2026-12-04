# Automated Incoming-Flights Pipeline Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Held-back Jun–Sep 2026 flights arrive one day per hour via App Engine → Pub/Sub → BigQuery, are cleaned into `Clean_data_v1` by a scheduled query, and appear in a Looker Studio dashboard automatically.

**Architecture:** Built dashboard-first. Materialized views on `Clean_data_v1` feed Looker Studio. Then come the landing table, the App Engine publisher (hourly cron), the Pub/Sub topic with a BigQuery subscription, and the hourly scheduled `MERGE` that closes the loop.

**Tech Stack:** BigQuery (us-central1), Looker Studio, App Engine standard `python312` (Flask, gunicorn, google-cloud-pubsub, google-cloud-storage), Pub/Sub, pytest (local only).

**Spec:** `docs/superpowers/specs/2026-12-04-automation-pipeline-design.md`

## Global Constraints

- Project `group-2-flight-airline-ops`. Region us-central1 (App Engine `us-central`). Dataset `Flight_Data_v1`. Bucket `gs://group-2-flight-airline-ops`.
- **The user runs every cloud command** (console / CLI). Claude only writes files and gives the exact commands.
- Never touch App Engine services `default` or `yash-app`, or topics `orders-stream`, `practiceEvent`, `Studentevent`, `StudentEvent`.
- Held-back window: `2026-06-01` … `2026-09-30`. One operating day per publisher run.
- New names: service `flight-publisher` · topic `flight-events` · DLQ `flight-events-dlq` / `flight-events-dlq-sub` · subscription `flight-events-to-bq` · tables `incoming_flights`, `pipeline_runs` · views `mv_daily_carrier_airport`, `mv_daily_carrier_hour` · scheduled query `incoming_to_clean` · report "Frontier Ops Dashboard".
- Cleaning logic = notebook `explore/explore_and_clean_gcloud.ipynb` §10, unchanged.
- Commits: plain message, no co-author trailer, never push.

## Review Focus

1. **A raw row missing a key field** (BTS has an F9 row with a blank flight number). It must be skipped and counted, never published. → Task 4 `test_missing_required_field_returns_none`.
2. **The cron URL opened from outside** (browser or bot). Expect 403 and nothing published. → Task 4 `test_route_rejects_non_cron_request`.
3. **The publisher repeats a day** after a mid-run failure. `Clean_data_v1` must not gain duplicates. → Task 7 Step 4 (duplicate-key check = 0 after two scheduled-query runs).
4. **Replay finished** (`next_date` > 2026-09-30). The run returns 200 "replay complete" and publishes nothing. → Task 6 Step 5.
5. **The teammate rebuilds `Clean_data_v1`.** The views become invalid and the appended rows are lost. Recovery steps are documented. → Task 7 Step 6 (README recovery section).

## File Structure

```
automation/sql/03_dashboard_views.sql   two materialized views (Task 1)
automation/sql/01_tables.sql            incoming_flights + pipeline_runs DDL (Task 3)
automation/publisher/main.py            Flask app: to_message, publish_day, cron route (Task 4)
automation/publisher/test_main.py       pytest, no cloud access (Task 4)
automation/publisher/requirements.txt   flask, gunicorn, google-cloud-pubsub, google-cloud-storage (Task 4)
automation/publisher/app.yaml           service config (Task 6)
automation/publisher/cron.yaml          hourly schedule (Task 6)
automation/sql/02_incoming_to_clean.sql scheduled MERGE script (Task 7)
automation/README.md                    setup / demo / recovery steps for the user (grows each task)
```

---

### Task 1: Dashboard views on current data

**Files:** Create `automation/sql/03_dashboard_views.sql`, `automation/README.md` (section "1. Dashboard views").

**Interfaces:**
- Consumes: `Flight_Data_v1.Clean_data_v1` (29 columns per notebook §10).
- Produces, for Task 2:
  - `mv_daily_carrier_airport`: `flight_date, carrier, origin, origin_state, flights, operated, late_15, cancelled, cancelled_by_carrier, carrier_delay_min, weather_delay_min, nas_delay_min, security_delay_min, late_aircraft_delay_min, arr_delay_min_pos, taxi_out_min`.
  - `mv_daily_carrier_hour`: `flight_date, carrier, sched_dep_hour, flights, operated, late_15, late_aircraft_delay_min, arr_delay_min_pos`.

- [ ] **Step 1: Write `03_dashboard_views.sql`.** Two `CREATE MATERIALIZED VIEW IF NOT EXISTS` statements on `Clean_data_v1`.
  - Each uses `PARTITION BY DATE_TRUNC(flight_date, MONTH)`, `CLUSTER BY carrier`, and `OPTIONS (enable_refresh = TRUE, refresh_interval_minutes = 60)`.
  - Measures: `flights = COUNT(*)`, `operated = COUNTIF(NOT is_cancelled AND NOT is_diverted)`, `late_15 = COUNTIF(is_arr_delayed_15)`, `cancelled = COUNTIF(is_cancelled)`, `cancelled_by_carrier = COUNTIF(cancellation_reason = 'Carrier')`, the delay causes as `SUM(<col>)`, `arr_delay_min_pos = SUM(GREATEST(arr_delay_min, 0))`, and `taxi_out_min = SUM(taxi_out_min)`.
  - Grain as listed in Interfaces.
- [ ] **Step 2: User runs it** in BigQuery Studio (paste the file and Run). Expected: two views appear under `Flight_Data_v1`.
- [ ] **Step 3: Verify totals.** User runs:
  ```sql
  SELECT (SELECT SUM(flights) FROM `group-2-flight-airline-ops.Flight_Data_v1.mv_daily_carrier_airport`) AS mv_a,
         (SELECT SUM(flights) FROM `group-2-flight-airline-ops.Flight_Data_v1.mv_daily_carrier_hour`)    AS mv_h,
         (SELECT COUNT(*)     FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`)            AS clean
  ```
  Expected: all three = **16961476**.
  If creation fails because an expression isn't allowed in materialized views, use the spec's fallback: the same SELECTs as `CREATE OR REPLACE TABLE`.
- [ ] **Step 4: Commit** `automation/sql/03_dashboard_views.sql automation/README.md`. Message: "Add dashboard materialized views".

### Task 2: Looker Studio "Frontier Ops Dashboard"

**Files:** Modify `automation/README.md` (section "2. Dashboard"). Looker Studio itself is click configuration, not repo code.

**Interfaces:** Consumes both views from Task 1. Produces the shareable report that later tasks verify against.

- [ ] **Step 1: Write the README click steps:**
  - **Connect the data:** add both views as data sources, set data freshness to every 1 hour, and set `origin_state` to Geo → Country subdivision (1st level).
  - **Calculated fields:** `late_pct = SUM(late_15) / SUM(operated)`, `cancel_pct = SUM(cancelled) / SUM(flights)`.
  - **Report-level controls:** a date range on `flight_date`, a carrier drop-down, and a scorecard `MAX(flight_date)` labelled "Latest flight date loaded".
  - **Page 1 "Why late?":** a stacked bar with carrier as the dimension and the five delay-cause sums as metrics, filtered to carriers F9, NK, G4, WN, DL. Turn on Optional metrics.
  - **Page 2 "When late?":** a line chart from `mv_daily_carrier_hour`: `sched_dep_hour` × `late_pct`, broken down by carrier.
  - **Page 3 "Where late?":** for carrier = F9, a top-10 `origin` bar by `arr_delay_min_pos`, plus a geo map of `origin_state` by `late_pct` with drill-down from `origin_state` to `origin`.
  - **Share:** Viewer access for the teammates.
- [ ] **Step 2: User builds it from the README.** Expected: the scorecard shows **2026-05-31**; F9 appears on all three pages; the date control changes every chart.
- [ ] **Step 3: Commit** the README. Message: "Document Looker Studio dashboard setup".

### Task 3: Landing tables and held-back source files

**Files:** Create `automation/sql/01_tables.sql`. Modify the README (section "3. Landing zone").

**Interfaces:**
- Produces `Flight_Data_v1.incoming_flights`: the 28 fields with the spec's types; `REQUIRED` on `FlightDate, Reporting_Airline, Flight_Number_Reporting_Airline, Origin, Dest, CRSDepTime`; plus `subscription_name STRING, message_id STRING, publish_time TIMESTAMP, attributes STRING`; `PARTITION BY DATE(publish_time)`.
- Produces `Flight_Data_v1.pipeline_runs`: `run_time TIMESTAMP, rows_seen INT64, rows_inserted INT64`.
- Produces `gs://group-2-flight-airline-ops/incoming/ontime_2026_06.csv.gz` … `_09.csv.gz`, and `incoming/_state.json` = `{"next_date": "2026-06-01"}`.

- [ ] **Step 1: Write `01_tables.sql`** (`CREATE TABLE IF NOT EXISTS` × 2, columns as in Interfaces).
- [ ] **Step 2: User runs it** in BigQuery Studio. Expected: both tables exist and are empty.
- [ ] **Step 3: User uploads the source files** from the repo root (PowerShell):
  ```powershell
  gcloud storage cp data/bts/ontime_2026_06.csv.gz data/bts/ontime_2026_07.csv.gz data/bts/ontime_2026_08.csv.gz data/bts/ontime_2026_09.csv.gz gs://group-2-flight-airline-ops/incoming/
  '{"next_date": "2026-06-01"}' | Out-File -Encoding ascii -NoNewline state.json
  gcloud storage cp state.json gs://group-2-flight-airline-ops/incoming/_state.json; Remove-Item state.json
  gcloud storage ls gs://group-2-flight-airline-ops/incoming/
  ```
  Expected: 4 `.csv.gz` files plus `_state.json`.
- [ ] **Step 4: Commit** `01_tables.sql` and the README. Message: "Add landing tables and held-back upload steps".

### Task 4: Publisher logic (TDD, local)

**Files:** Create `automation/publisher/main.py`, `automation/publisher/test_main.py`, `automation/publisher/requirements.txt`.

**Interfaces:**
- Consumes the env vars `BUCKET` (`group-2-flight-airline-ops`), `TOPIC` (`projects/group-2-flight-airline-ops/topics/flight-events`) and `LAST_DATE` (`2026-09-30`).
- Produces:
  - `FIELDS: dict[str, type]`: the 28 spec fields mapped to `str`, `int` or `float` (`FlightDate` stays `str`).
  - `REQUIRED: tuple[str, ...]`: the 6 required fields.
  - `to_message(row: dict[str, str]) -> dict | None`
  - `publish_day(day: datetime.date) -> tuple[int, int]` returning `(published, skipped)`.
  - The Flask `app` with `GET /tasks/publish-next-day`.

- [ ] **Step 1: Write the failing tests** in `test_main.py`:
  ```python
  from main import app, to_message

  ROW = {"FlightDate": "2026-06-01", "DayOfWeek": "1", "Reporting_Airline": "F9",
         "Flight_Number_Reporting_Airline": "4801", "Tail_Number": "", "Origin": "DEN",
         "OriginCityName": "Denver, CO", "OriginState": "CO", "Dest": "LAS",
         "DestCityName": "Las Vegas, NV", "DestState": "NV", "CRSDepTime": "0659",
         "CRSArrTime": "0810", "DepDelay": "-5.00", "ArrDelay": "", "ArrDel15": "",
         "TaxiOut": "25.00", "TaxiIn": "", "AirTime": "", "Distance": "628.00",
         "Cancelled": "1.00", "Diverted": "0.00", "CancellationCode": "A",
         "CarrierDelay": "", "WeatherDelay": "", "NASDelay": "", "SecurityDelay": "",
         "LateAircraftDelay": "", "Year": "2026"}   # extra raw columns must be dropped

  def test_to_message_types_and_nulls():
      m = to_message(ROW)
      assert m["FlightDate"] == "2026-06-01" and m["CRSDepTime"] == 659
      assert m["Flight_Number_Reporting_Airline"] == 4801 and m["DepDelay"] == -5.0
      assert m["Tail_Number"] is None and m["ArrDelay"] is None
      assert "Year" not in m and len(m) == 28

  def test_missing_required_field_returns_none():
      assert to_message({**ROW, "Flight_Number_Reporting_Airline": ""}) is None

  def test_route_rejects_non_cron_request():
      assert app.test_client().get("/tasks/publish-next-day").status_code == 403
  ```
- [ ] **Step 2: Run** `cd automation/publisher; pip install -r requirements.txt pytest; pytest -q`. Expected: FAIL (`ModuleNotFoundError: main`).
- [ ] **Step 3: Implement `main.py`.**
  - `to_message`: strip each value, `''` → `None`, cast with `FIELDS`, keep only the `FIELDS` keys, and return `None` if any `REQUIRED` field is `None`.
  - The route checks `request.headers.get("X-Appengine-Cron") == "true"` **first** (403 otherwise). It then reads `incoming/_state.json`; if `next_date > LAST_DATE` it returns 200 "replay complete". Otherwise it calls `publish_day(next_date)`, writes `next_date + 1 day` back to state, and returns 200 with the counts.
  - `publish_day` streams `incoming/ontime_{YYYY}_{MM}.csv.gz` through `blob.open("rb")` → `gzip.open` → `csv.DictReader`. It publishes `json.dumps(to_message(row))` for rows whose `FlightDate` equals the day, waits on every future (`.result()`), and logs the counts. Any exception bubbles up as a 500, so the state is not advanced.
  - Create the GCS and Pub/Sub clients lazily inside the functions, so the tests need no credentials.
- [ ] **Step 4: Run** `pytest -q`. Expected: **3 passed**.
- [ ] **Step 5: Commit** `automation/publisher/main.py test_main.py requirements.txt`. Message: "Add App Engine flight publisher".

### Task 5: Pub/Sub topic, dead-letter topic, BigQuery subscription

**Files:** Modify the README (section "5. Pub/Sub").

**Interfaces:**
- Consumes `incoming_flights` (Task 3).
- Produces topic `flight-events` (publishable by `group-2-flight-airline-ops@appspot.gserviceaccount.com`) and subscription `flight-events-to-bq` writing into `incoming_flights`.

- [ ] **Step 1: Write the README commands** for the user (PowerShell). They need the project number first: `gcloud projects describe group-2-flight-airline-ops --format="value(projectNumber)"`.
  - Create topics `flight-events` and `flight-events-dlq`, and the subscription `flight-events-dlq-sub` on the DLQ.
  - In BigQuery Studio: `` GRANT `roles/bigquery.dataEditor` ON SCHEMA `group-2-flight-airline-ops.Flight_Data_v1` TO "serviceAccount:service-<NUM>@gcp-sa-pubsub.iam.gserviceaccount.com" ``.
  - Create the subscription: `gcloud pubsub subscriptions create flight-events-to-bq --topic=flight-events --bigquery-table=group-2-flight-airline-ops:Flight_Data_v1.incoming_flights --use-table-schema --write-metadata --dead-letter-topic=flight-events-dlq --max-delivery-attempts=5`.
  - Grant the Pub/Sub service agent `roles/pubsub.publisher` on `flight-events-dlq` and `roles/pubsub.subscriber` on `flight-events-to-bq`.
  - Grant the App Engine default SA `roles/pubsub.publisher` on `flight-events`, and `roles/storage.objectUser` on the bucket.
- [ ] **Step 2: Smoke test.** User publishes one message whose JSON is `to_message(ROW)` from Task 4's test (typed values, written out literally in the README) with `gcloud pubsub topics publish flight-events --message='<json>'`, then runs `SELECT * FROM Flight_Data_v1.incoming_flights WHERE publish_time > TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 1 HOUR)`. Expected: 1 row within about a minute.
- [ ] **Step 3: User deletes the smoke-test row:** `DELETE FROM … WHERE publish_time > TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 1 HOUR)`.
- [ ] **Step 4: Commit** the README. Message: "Document Pub/Sub and BigQuery subscription setup".

### Task 6: Deploy the publisher with its hourly cron

**Files:** Create `automation/publisher/app.yaml`, `automation/publisher/cron.yaml`. Modify the README (section "6. Deploy").

**Interfaces:** Consumes Tasks 3–5. Produces an hourly Cloud Scheduler job named after the cron description.

- [ ] **Step 1: Write `app.yaml`:** `service: flight-publisher`, `runtime: python312`, `instance_class: F1`, `entrypoint: gunicorn -b :$PORT main:app --timeout 600`, `automatic_scaling: {max_instances: 1}`, and `env_variables` with `BUCKET`, `TOPIC` and `LAST_DATE` as in the Task 4 Interfaces.
- [ ] **Step 2: Write `cron.yaml`:** one job with `url: /tasks/publish-next-day`, `schedule: every 1 hours`, `target: flight-publisher`.
- [ ] **Step 3: User deploys** (README):
  - Check that no App Engine cron jobs exist yet: `gcloud scheduler jobs list --location=us-central1`. **If any are listed, stop and ask**, because deploying `cron.yaml` replaces them.
  - Create a staging bucket: `gcloud storage buckets create gs://group-2-flight-airline-ops-gae-staging --location=us-central1`.
  - Deploy: `gcloud app deploy automation/publisher/app.yaml --bucket=gs://group-2-flight-airline-ops-gae-staging`, then `gcloud app deploy automation/publisher/cron.yaml`.
- [ ] **Step 4: First run.** User clicks **Force run** on the job in Cloud Scheduler. Expected:
  - the App Engine log shows `published≈18–20k skipped≈0`;
  - `_state.json` = `2026-06-02`;
  - `SELECT COUNT(*) FROM incoming_flights WHERE FlightDate = '2026-06-01'` matches the logged count.
- [ ] **Step 5: Replay-finished check (Review Focus 4).** User temporarily sets `_state.json` to `{"next_date": "2026-10-01"}` and force-runs. Expected: log/response "replay complete", no new rows. Then set it back to the real next date.
- [ ] **Step 6: Commit** `app.yaml cron.yaml` and the README. Message: "Add App Engine deploy config and hourly cron".

### Task 7: Scheduled query that closes the loop

**Files:** Create `automation/sql/02_incoming_to_clean.sql`. Modify the README (sections "7. Scheduled query" and "Recovery").

**Interfaces:** Consumes `incoming_flights`, `Clean_data_v1` and `pipeline_runs`. Produces new `Clean_data_v1` rows for the held-back dates, which the Task 1 views pick up automatically.

- [ ] **Step 1: Write `02_incoming_to_clean.sql`** as a script:
  - `DECLARE inserted INT64;`
  - `MERGE Clean_data_v1 T USING (<notebook §10 SELECT, column order unchanged, FROM incoming_flights WHERE publish_time >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 2 DAY) AND FlightDate IS NOT NULL QUALIFY ROW_NUMBER() OVER (PARTITION BY FlightDate, Reporting_Airline, Flight_Number_Reporting_Airline, Origin, Dest, CRSDepTime ORDER BY publish_time DESC) = 1>) S ON T.flight_date >= '2026-06-01' AND T.flight_date = S.flight_date AND T.carrier = S.carrier AND T.flight_number = S.flight_number AND T.origin = S.origin AND T.dest = S.dest AND T.sched_dep_time = S.sched_dep_time WHEN NOT MATCHED THEN INSERT ROW;`
  - `SET inserted = @@row_count;`
  - `INSERT pipeline_runs` with `CURRENT_TIMESTAMP()`, the window's row count, and `inserted`.
- [ ] **Step 2: User runs it once by hand** in BigQuery Studio. Expected: `pipeline_runs` gets one row with `rows_inserted` = the 2026-06-01 count from Task 6.
- [ ] **Step 3: User schedules it.** In BigQuery Studio, choose Schedule → name `incoming_to_clean`, repeat every 1 hour, start at the next :20, location us-central1.
- [ ] **Step 4: Idempotency check (Review Focus 3).** User runs the script a second time by hand, then:
  ```sql
  SELECT COUNT(*) - COUNT(DISTINCT FORMAT('%t|%t|%t|%t|%t|%t', flight_date, carrier, flight_number, origin, dest, sched_dep_time)) AS dupes
  FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1` WHERE flight_date >= '2026-06-01'
  ```
  Expected: `dupes = 0`, and the second `pipeline_runs` row shows `rows_inserted = 0`.
- [ ] **Step 5: End-to-end.** After the next scheduled hour (or Force run + manual query), the Looker scorecard "Latest flight date loaded" moves past **2026-05-31**. Allow for the views' refresh interval and the report's 1-hour freshness.
- [ ] **Step 6: README "Recovery" section:**
  - If `Clean_data_v1` is rebuilt: drop and re-run `03_dashboard_views.sql`, then run `02_incoming_to_clean.sql` once with the `INTERVAL 2 DAY` line removed.
  - To restart the replay: set `_state.json` back to `2026-06-01`.
  - Demo: Force run in Cloud Scheduler.
- [ ] **Step 7: Commit** `02_incoming_to_clean.sql` and the README. Message: "Add scheduled query: incoming flights to Clean_data_v1".
