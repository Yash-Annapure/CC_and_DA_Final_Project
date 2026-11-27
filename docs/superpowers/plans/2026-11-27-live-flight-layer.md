# Live Flight Layer Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Every 10 minutes, pull live US aircraft positions from OpenSky, validate them, store them in GCS + BigQuery, and show them in a dashboard panel that reads only from BigQuery.

**Architecture:** Cloud Scheduler triggers a Cloud Run **Job** every 10 minutes. The job fetches OpenSky `/states/all` for a contiguous-US bounding box, writes the raw JSON (gzipped) to a GCS landing zone, cleans and validates the rows in a pure Python function, then batch-loads them into a partitioned BigQuery table and records per-run statistics. A Streamlit panel queries those tables, using parameterized SQL, to draw a live map, an activity trend and a freshness indicator.

**Tech Stack:** Python ≥ 3.10 (3.12 locally), `requests`, `google-cloud-storage`, `google-cloud-bigquery`, Cloud Run Jobs, Cloud Scheduler, Secret Manager, GCS, BigQuery, Streamlit + Plotly, pytest (dev only).

**Spec:** There is no separate spec. This plan is the design record, and the decisions it is built on are in the next section. Course requirements addressed: `Final_project_requirements.pdf` reqs 3, 4, 5, 7, 8, 9, 14 (and 11–13 for the live panel).

---

## Design Decisions

| Decision | Choice | Why |
|---|---|---|
| Live source | OpenSky REST `/states/all`, registered account with an OAuth2 API client | Free and global. Basic auth was removed on 2026‑03‑18, so OAuth2 client credentials are required. Registered accounts get 4,000 credits/day, anonymous users only 400. |
| Area | Contiguous-US box `lamin=24.5 lomin=-125.0 lamax=49.5 lomax=-66.5` | Matches the BTS (US domestic) scope. The box is >400 sq° so it costs **4 credits per call**. |
| Cadence | Every 10 min (`*/10 * * * *`, UTC) | 144 calls × 4 credits = **576 credits/day** (14% of 4,000). That is 144 load jobs per table per day, far below BigQuery's 1,500/table/day quota. |
| Compute | Cloud Run **Job**, not a Service or Function | It runs to completion, needs no HTTP server code, and Scheduler can trigger it directly. 4,320 runs/month × ~10 s is well inside the free allowance. |
| Raw landing zone | GCS `gs://<project>-live-raw/raw/opensky/dt=YYYY-MM-DD/HHMMSS.json.gz`, deleted after 30 days by a lifecycle rule | Keeps an audit and replay copy. Gzipped it is about 0.6 GB at steady state, inside GCS's 5 GB always-free tier in `us-central1`. |
| Load method | BigQuery **batch load jobs** (`load_table_from_json`), never streaming inserts | Load jobs are free. Streaming inserts are billed. |
| Table design | Daily partitions on `snapshot_ts`, `partition_expiration_days = 30`, `require_partition_filter = TRUE`, clustered by `airline_icao` | Storage stays bounded automatically (~2 GB). BigQuery itself refuses any query that would scan the whole table. |
| Locations | BigQuery dataset in `US` multi-region. GCS, Run and Scheduler in `us-central1`. | BigQuery cannot join across locations. BTS data and the NOAA public dataset will live in `US`, so this dataset must too. `us-central1` qualifies for the GCS free tier. |
| Join to BTS | Callsign prefix (`AAL123` → `AAL`) → seed table `airline_codes` → IATA code (`AA`) | BTS identifies carriers by IATA code. One 18-row CSV covers every BTS reporting carrier. |
| Failure policy | `--max-retries 0`. HTTP 429 is recorded as `rate_limited` and the job exits 0. | A retry would spend more credits. The next scheduled run 10 minutes later is the retry. |
| Secrets | Secret Manager, injected as env vars with `--set-secrets` | Nothing secret goes in the repo or the image. |

**Expected volume:** roughly a few thousand aircraft per snapshot. Task 4's first run gives the real number. If it is far above 6,000, recheck the storage figures above.

---

## Prerequisites (one-time, by whoever owns the project)

1. A GCP project with billing linked. All four members added as Editors:
   `gcloud projects add-iam-policy-binding PROJECT_ID --member=user:MEMBER_EMAIL --role=roles/editor`
2. Every member who runs commands: `gcloud config set project PROJECT_ID`. For local Python runs, also `gcloud auth application-default login`.
3. Run shell scripts with **bash**. Cloud Shell is recommended because it already has `gcloud`, `bq` and auth set up. Git Bash also works on Windows.
4. Python 3.12 locally: `pip install -r live/requirements.txt -r dashboard/requirements.txt pytest`

This layer creates its own dataset (`flights_live`), so it can be built before, after, or in parallel with the core BTS warehouse.

---

## Global Constraints

- BigQuery location `US`. GCS bucket, Cloud Run job and Cloud Scheduler in `us-central1`.
- Dataset `flights_live`. Bucket `${PROJECT_ID}-live-raw`. Service account `live-ingest@${PROJECT_ID}.iam.gserviceaccount.com`. Job `live-ingest`. Scheduler job `live-ingest-every-10m`.
- Secrets `opensky-client-id` and `opensky-client-secret`. Env vars `OPENSKY_CLIENT_ID`, `OPENSKY_CLIENT_SECRET`, `BUCKET`, `DATASET`.
- Bounding box exactly `{"lamin": 24.5, "lomin": -125.0, "lamax": 49.5, "lomax": -66.5}`.
- OpenSky endpoints: token `https://auth.opensky-network.org/auth/realms/opensky-network/protocol/openid-connect/token`, states `https://opensky-network.org/api/states/all`.
- Schedule `*/10 * * * *`, time zone `UTC`.
- Batch load jobs only. No streaming inserts.
- Every dashboard query against `flights_live.positions` filters on `snapshot_ts` (BigQuery enforces this).
- Dashboard SQL is parameterized only. User input is never formatted into SQL strings.
- No dependencies beyond those listed in Tech Stack.
- Git: commit only, never push. No `Co-Authored-By` trailer in commit messages.

---

## Review Focus

1. **OpenSky returns `"states": null`** (an empty sky, or a box with no traffic). The run should record 0 rows loaded and must not crash. Covered by Task 2 `test_null_states_is_empty_not_error`.
2. **Callsigns that are padded, blank, missing or not airlines** (tail numbers such as `N123AB`). The callsign is stripped or set to NULL, `airline_icao` is NULL, and the row is still kept. Covered by Task 2 `test_callsign_cleaning_and_airline_prefix`.
3. **Daily credits exhausted (HTTP 429).** The job exits cleanly, records `rate_limited`, and does not retry. Covered by Task 4 `test_fetch_returns_none_when_rate_limited`.
4. **The pipeline stops** (credits run out, a billing-account switch, an outage). The panel must say "Stale" and show the last update time, not silently show an empty or old map. Covered by Task 6 `test_freshness_label`.
5. **Aircraft from carriers outside the seed table** (foreign airlines, cargo, military). They appear as carrier `Other` and are not dropped from the map or the counts. Covered by the Task 6 verification query (Step 6).

---

## File Structure

```
.gitignore                    # keeps OpenSky credentials.json and caches out of git
live/
  transform.py                # parse_states(): raw OpenSky payload -> validated rows + reject counts (pure, no I/O)
  ingest.py                   # Cloud Run job entrypoint: token -> fetch -> raw to GCS -> load to BQ -> run log
  test_live.py                # tests for transform.py and ingest.fetch_states
  requirements.txt            # requests, google-cloud-storage, google-cloud-bigquery
  Procfile                    # tells Cloud Run's buildpack how to start the job
  bigquery.sql                # DDL: dataset + positions, ingest_runs, airline_codes
  airline_codes.csv           # ICAO -> IATA seed for the BTS reporting carriers
  setup.sh                    # one-time infra: APIs, bucket, tables, seed, secrets, service account, IAM
  deploy.sh                   # repeatable: build + deploy job, grant invoker, create/update schedule
dashboard/
  live_panel.py               # parameterized queries + Streamlit live tab + freshness_label()
  test_live_panel.py          # freshness_label test
  requirements.txt            # create, or append to it if the core dashboard already made one
  app.py                      # create only if missing: minimal app that renders the live panel
README.md                     # add a "Live flight layer" section (Task 5)
```

---

### Task 1: Go/no-go spike and OpenSky credentials

Answers the one open risk before any code is written: does OpenSky answer requests coming from Cloud Run?

**Files:**
- Create: `.gitignore`

**Interfaces:**
- Consumes: nothing.
- Produces: a confirmed HTTP 200 from Cloud Run to OpenSky, plus an OpenSky `client_id`/`client_secret` held by the team outside the repo (Task 3 stores them in Secret Manager).

- [ ] **Step 1: Run a throwaway curl job from Cloud Run**

```bash
gcloud services enable run.googleapis.com
gcloud run jobs deploy opensky-spike --region us-central1 --image curlimages/curl:8.11.1 \
  --args="-sS,-o,/dev/null,-w,%{http_code},https://opensky-network.org/api/states/all?lamin=40.0&lomin=-75.0&lamax=41.0&lomax=-73.0"
gcloud run jobs execute opensky-spike --region us-central1 --wait
gcloud logging read 'resource.type="cloud_run_job" AND resource.labels.job_name="opensky-spike"' \
  --limit 5 --format 'value(textPayload)'
```

Expected: the logs contain `200`.
**If they contain anything else (403, timeout, 429): stop.** OpenSky is blocking Cloud Run. Revise the plan to use adsb.lol as the source (free, no key, but 250 nm radius per call, so poll around the top BTS hubs) before starting Task 4.

- [ ] **Step 2: Delete the spike job**

Run: `gcloud run jobs delete opensky-spike --region us-central1 --quiet`
Expected: `Deleted job [opensky-spike].`

- [ ] **Step 3: Create OpenSky API credentials**

Register at opensky-network.org. On the account page, create an **API client** and download `credentials.json`. Save it **outside the repo** and share it with the team privately (not in chat logs or the repo).

- [ ] **Step 4: Confirm the credentials mint a token**

```bash
curl -s -X POST "https://auth.opensky-network.org/auth/realms/opensky-network/protocol/openid-connect/token" \
  -d grant_type=client_credentials -d client_id="$CID" -d client_secret="$SECRET"
```

Expected: JSON containing `"access_token"` and `"expires_in"` (about 1800).

- [ ] **Step 5: Add `.gitignore`**

```
credentials.json
__pycache__/
.pytest_cache/
```

- [ ] **Step 6: Commit**

```bash
git add .gitignore
git commit -m "chore: ignore OpenSky credentials and Python caches"
```

---

### Task 2: Payload validation and cleaning (`live/transform.py`)

All of the "validate and clean" logic for requirement 8 lives here, as one pure function that is easy to test.

**Files:**
- Create: `live/transform.py`, `live/test_live.py`, `live/requirements.txt`

**Interfaces:**
- Consumes: the raw OpenSky `/states/all` response, `{"time": int, "states": list[list] | None}`.
- Produces:
  - `BBOX: dict[str, float]`, exactly the Global Constraints box (Task 4 sends it as query params).
  - `parse_states(payload: dict) -> tuple[list[dict], dict[str, int]]`. It returns `(rows, rejects)`:
    - `rows` keys are exactly the `flights_live.positions` columns: `snapshot_ts, icao24, callsign, airline_icao, origin_country, latitude, longitude, baro_altitude_m, velocity_ms, on_ground, position_ts`. Timestamps are ISO-8601 UTC strings (`datetime.fromtimestamp(t, timezone.utc).isoformat()`).
    - `rejects` keys are exactly `no_position, out_of_bbox, stale, duplicate`, all ints, always present.

**OpenSky state vector field positions** (official REST docs, 18 fields):
`0 icao24 · 1 callsign · 2 origin_country · 3 time_position · 4 last_contact · 5 longitude · 6 latitude · 7 baro_altitude · 8 on_ground · 9 velocity · 10 true_track · 11 vertical_rate · 12 sensors · 13 geo_altitude · 14 squawk · 15 spi · 16 position_source · 17 category`

**Rules, applied in this order (`T = payload["time"]`):**

| # | Rule | Outcome |
|---|---|---|
| 1 | `latitude` or `longitude` is None | reject → `no_position` |
| 2 | position outside `BBOX` (inclusive bounds) | reject → `out_of_bbox` |
| 3 | `time_position` is None or `T - time_position > 60` | reject → `stale` |
| 4 | same `icao24` appears more than once among the survivors | keep the one with the largest `last_contact`, each extra → `duplicate` |
| 5 | `callsign` stripped of whitespace; empty → None | cleaning |
| 6 | `airline_icao` = first 3 chars if the callsign matches `^[A-Z]{3}\d`, else None | derivation |
| 7 | `baro_altitude` outside −500…20000 m, or `velocity` outside 0…400 m/s | set that value to None, keep the row |

- [ ] **Step 1: Write the failing tests in `live/test_live.py`**

```python
from transform import BBOX, parse_states

T = 1795780800  # 2026-11-27T12:00:00Z
ZERO = {"no_position": 0, "out_of_bbox": 0, "stale": 0, "duplicate": 0}


def sv(icao24="a1b2c3", callsign="AAL123  ", lon=-87.9, lat=41.97, time_position=T - 5,
       last_contact=T - 1, baro_altitude=10000.0, on_ground=False, velocity=230.0):
    return [icao24, callsign, "United States", time_position, last_contact, lon, lat,
            baro_altitude, on_ground, velocity, 90.0, 0.0, None, 10100.0, "1200", False, 0, 0]


def test_valid_row_maps_to_table_columns():
    rows, rejects = parse_states({"time": T, "states": [sv()]})
    assert rows == [{
        "snapshot_ts": "2026-11-27T12:00:00+00:00",
        "icao24": "a1b2c3", "callsign": "AAL123", "airline_icao": "AAL",
        "origin_country": "United States", "latitude": 41.97, "longitude": -87.9,
        "baro_altitude_m": 10000.0, "velocity_ms": 230.0, "on_ground": False,
        "position_ts": "2026-11-27T11:59:55+00:00",
    }]
    assert rejects == ZERO


def test_callsign_cleaning_and_airline_prefix():
    cases = [("SKW5432 ", "SKW5432", "SKW"), ("N123AB  ", "N123AB", None),
             ("        ", None, None), (None, None, None)]
    for raw, callsign, airline in cases:
        rows, _ = parse_states({"time": T, "states": [sv(callsign=raw)]})
        assert (rows[0]["callsign"], rows[0]["airline_icao"]) == (callsign, airline)


def test_rejects_counted_by_reason_and_latest_duplicate_kept():
    states = [
        sv(icao24="nopos", lat=None, lon=None),
        sv(icao24="mexico", lat=19.4, lon=-99.1),
        sv(icao24="old", time_position=T - 61),
        sv(icao24="edge", time_position=T - 60),
        sv(icao24="dup", lat=40.0, last_contact=T - 9),
        sv(icao24="dup", lat=40.5, last_contact=T - 2),
    ]
    rows, rejects = parse_states({"time": T, "states": states})
    assert sorted(r["icao24"] for r in rows) == ["dup", "edge"]
    assert next(r for r in rows if r["icao24"] == "dup")["latitude"] == 40.5
    assert rejects == {"no_position": 1, "out_of_bbox": 1, "stale": 1, "duplicate": 1}


def test_implausible_values_nulled_not_dropped():
    rows, _ = parse_states({"time": T, "states": [sv(baro_altitude=25000.0, velocity=-3.0)]})
    assert (rows[0]["baro_altitude_m"], rows[0]["velocity_ms"]) == (None, None)


def test_null_states_is_empty_not_error():
    assert parse_states({"time": T, "states": None}) == ([], ZERO)


def test_bbox_is_contiguous_us():
    assert BBOX == {"lamin": 24.5, "lomin": -125.0, "lamax": 49.5, "lomax": -66.5}
```

- [ ] **Step 2: Run the tests to confirm they fail**

Run: `python -m pytest live/test_live.py -v`
Expected: collection error `ModuleNotFoundError: No module named 'transform'`

- [ ] **Step 3: Implement `BBOX` and `parse_states(payload: dict) -> tuple[list[dict], dict[str, int]]` in `live/transform.py`**

Stdlib only (`datetime`, `re`). Apply the rules table in order. For rule 4, keep a dict keyed by `icao24` and replace an entry when a later `last_contact` arrives.

- [ ] **Step 4: Create `live/requirements.txt`**

```
requests
google-cloud-storage
google-cloud-bigquery
```

- [ ] **Step 5: Run the tests to confirm they pass**

Run: `python -m pytest live/test_live.py -v`
Expected: 6 passed

- [ ] **Step 6: Commit**

```bash
git add live/transform.py live/test_live.py live/requirements.txt
git commit -m "feat(live): validate and clean OpenSky state vectors"
```

---

### Task 3: Storage and warehouse objects (`setup.sh`, DDL, carrier seed)

**Files:**
- Create: `live/bigquery.sql`, `live/airline_codes.csv`, `live/setup.sh`

**Interfaces:**
- Consumes: OpenSky `client_id`/`client_secret` from Task 1 (typed at the prompt).
- Produces: bucket `${PROJECT_ID}-live-raw`; tables `flights_live.positions`, `flights_live.ingest_runs`, `flights_live.airline_codes` with the columns below; secrets `opensky-client-id`/`opensky-client-secret`; service account `live-ingest@…` holding object-create on the bucket, dataEditor on `flights_live`, jobUser on the project, and secretAccessor on both secrets.

- [ ] **Step 1: Write `live/bigquery.sql`**

```sql
CREATE SCHEMA IF NOT EXISTS flights_live OPTIONS (location = 'US');

CREATE TABLE IF NOT EXISTS flights_live.positions (
  snapshot_ts     TIMESTAMP NOT NULL,
  icao24          STRING    NOT NULL,
  callsign        STRING,
  airline_icao    STRING,
  origin_country  STRING,
  latitude        FLOAT64   NOT NULL,
  longitude       FLOAT64   NOT NULL,
  baro_altitude_m FLOAT64,
  velocity_ms     FLOAT64,
  on_ground       BOOL,
  position_ts     TIMESTAMP
)
PARTITION BY DATE(snapshot_ts)
CLUSTER BY airline_icao
OPTIONS (partition_expiration_days = 30, require_partition_filter = TRUE);

CREATE TABLE IF NOT EXISTS flights_live.ingest_runs (
  run_ts               TIMESTAMP NOT NULL,
  status               STRING    NOT NULL,  -- 'ok' | 'rate_limited'
  snapshot_ts          TIMESTAMP,
  fetched              INT64,
  loaded               INT64,
  rejected_no_position INT64,
  rejected_out_of_bbox INT64,
  rejected_stale       INT64,
  rejected_duplicate   INT64
);

CREATE TABLE IF NOT EXISTS flights_live.airline_codes (
  icao STRING NOT NULL,
  iata STRING NOT NULL,
  name STRING NOT NULL
);
```

- [ ] **Step 2: Write `live/airline_codes.csv`** (the BTS reporting carriers)

```
icao,iata,name
AAL,AA,American Airlines
ASA,AS,Alaska Airlines
JBU,B6,JetBlue Airways
DAL,DL,Delta Air Lines
FFT,F9,Frontier Airlines
AAY,G4,Allegiant Air
HAL,HA,Hawaiian Airlines
ENY,MQ,Envoy Air
NKS,NK,Spirit Airlines
JIA,OH,PSA Airlines
SKW,OO,SkyWest Airlines
UAL,UA,United Airlines
SWA,WN,Southwest Airlines
RPA,YX,Republic Airways
EDV,9E,Endeavor Air
ASH,YV,Mesa Airlines
QXE,QX,Horizon Air
AWI,ZW,Air Wisconsin
```

When the core BTS data is loaded, check that every distinct BTS carrier code appears in the `iata` column, and add any that are missing.

- [ ] **Step 3: Write `live/setup.sh`**

```bash
#!/usr/bin/env bash
# One-time infrastructure for the live flight layer. Run from the repo root (Cloud Shell or Git Bash).
set -euo pipefail
PROJECT_ID=$(gcloud config get-value project)
REGION=us-central1
BUCKET="${PROJECT_ID}-live-raw"
SA="live-ingest@${PROJECT_ID}.iam.gserviceaccount.com"

gcloud services enable run.googleapis.com cloudscheduler.googleapis.com secretmanager.googleapis.com \
  bigquery.googleapis.com storage.googleapis.com cloudbuild.googleapis.com artifactregistry.googleapis.com

# Raw landing zone; files auto-delete after 30 days
gcloud storage buckets create "gs://${BUCKET}" --location="${REGION}" --uniform-bucket-level-access
LIFECYCLE=$(mktemp)
echo '{"rule": [{"action": {"type": "Delete"}, "condition": {"age": 30}}]}' > "${LIFECYCLE}"
gcloud storage buckets update "gs://${BUCKET}" --lifecycle-file="${LIFECYCLE}"

# Warehouse tables + carrier seed
bq query --location=US --use_legacy_sql=false < live/bigquery.sql
bq load --location=US --replace --source_format=CSV --skip_leading_rows=1 \
  flights_live.airline_codes live/airline_codes.csv

# OpenSky credentials -> Secret Manager (prompted, never written to disk)
read -rp "OpenSky client_id: " CID
read -rsp "OpenSky client_secret: " SECRET; echo
printf '%s' "${CID}"    | gcloud secrets create opensky-client-id     --data-file=-
printf '%s' "${SECRET}" | gcloud secrets create opensky-client-secret --data-file=-

# One service account runs the job and is used by Scheduler to trigger it
# ponytail: single SA for runtime + trigger; split into two if the course demands least privilege per role
gcloud iam service-accounts create live-ingest --display-name="Live flight ingest"
gcloud storage buckets add-iam-policy-binding "gs://${BUCKET}" \
  --member="serviceAccount:${SA}" --role=roles/storage.objectCreator
bq query --location=US --use_legacy_sql=false \
  "GRANT \`roles/bigquery.dataEditor\` ON SCHEMA \`${PROJECT_ID}.flights_live\` TO \"serviceAccount:${SA}\""
gcloud projects add-iam-policy-binding "${PROJECT_ID}" \
  --member="serviceAccount:${SA}" --role=roles/bigquery.jobUser --condition=None
for s in opensky-client-id opensky-client-secret; do
  gcloud secrets add-iam-policy-binding "${s}" --member="serviceAccount:${SA}" --role=roles/secretmanager.secretAccessor
done
```

- [ ] **Step 4: Run it once**

Run: `bash live/setup.sh`
Expected: it finishes without error. This script is one-time: if it stops partway, run only the remaining lines by hand.

- [ ] **Step 5: Verify the table guards and the seed**

```bash
bq show --format=prettyjson flights_live.positions | grep -E 'expirationMs|requirePartitionFilter|"airline_icao"'
bq query --use_legacy_sql=false 'SELECT COUNT(*) AS n FROM flights_live.airline_codes'
bq query --use_legacy_sql=false 'SELECT COUNT(*) FROM flights_live.positions'
```

Expected: `"expirationMs": "2592000000"`, `"requirePartitionFilter": true`, `airline_icao` listed under clustering; `n = 18`. The last query **fails** with `Cannot query over table ... without a filter over column(s) 'snapshot_ts'`, which proves the cost guard is active.

- [ ] **Step 6: Commit**

```bash
git add live/bigquery.sql live/airline_codes.csv live/setup.sh
git commit -m "feat(live): GCS landing zone, BigQuery tables, carrier seed, IAM setup"
```

---

### Task 4: Ingest job (`live/ingest.py`)

**Files:**
- Create: `live/ingest.py`, `live/Procfile`
- Modify: `live/test_live.py` (append two tests)

**Interfaces:**
- Consumes: `BBOX`, `parse_states` from Task 2. The tables and bucket from Task 3. Env vars `BUCKET`, `DATASET` (default `flights_live`), `OPENSKY_CLIENT_ID`, `OPENSKY_CLIENT_SECRET`.
- Produces:
  - `get_token() -> str | None`. If either credential env var is unset it returns None (anonymous). Otherwise it POSTs form fields `grant_type=client_credentials`, `client_id`, `client_secret` to the token URL with `timeout=30` and returns `access_token`. *(ponytail: a new token every run; tokens last ~30 min and runs are 10 min apart, so caching saves nothing.)*
  - `fetch_states(token: str | None, get=requests.get) -> dict | None`. It calls `get(STATES_URL, params=BBOX, headers={"Authorization": f"Bearer {token}"} if token else {}, timeout=30)`. HTTP 429 → return None. Any other non-2xx → `raise_for_status()`. Otherwise return the JSON body.
  - `main() -> None`, the job entrypoint (`if __name__ == "__main__": main()`).

- [ ] **Step 1: Append the failing tests to `live/test_live.py`**

```python
from types import SimpleNamespace

from ingest import fetch_states


def _resp(status, body=None):
    return SimpleNamespace(status_code=status, headers={"X-Rate-Limit-Retry-After-Seconds": "3600"},
                           raise_for_status=lambda: None, json=lambda: body)


def test_fetch_returns_none_when_rate_limited():
    assert fetch_states(None, get=lambda *a, **k: _resp(429)) is None


def test_fetch_sends_bbox_and_bearer_token():
    seen = {}

    def fake_get(url, params, headers, timeout):
        seen.update(url=url, params=params, headers=headers)
        return _resp(200, {"time": T, "states": []})

    assert fetch_states("tok", get=fake_get) == {"time": T, "states": []}
    assert seen == {"url": "https://opensky-network.org/api/states/all",
                    "params": BBOX, "headers": {"Authorization": "Bearer tok"}}
```

- [ ] **Step 2: Run the tests to confirm they fail**

Run: `python -m pytest live/test_live.py -v`
Expected: collection error `ModuleNotFoundError: No module named 'ingest'`

- [ ] **Step 3: Implement `get_token`, `fetch_states` and `main` in `live/ingest.py`**

`main()` does the following, in order:
1. `payload = fetch_states(get_token())`.
2. If `payload is None`: append one `ingest_runs` row (`run_ts`=now, `status='rate_limited'`, everything else NULL), print the log line (step 7) and return. The exit code stays 0.
3. Upload `gzip.compress(json.dumps(payload).encode())` to `gs://$BUCKET/raw/opensky/dt=YYYY-MM-DD/HHMMSS.json.gz`, naming it from `payload["time"]` in UTC.
4. `rows, rejects = parse_states(payload)`.
5. If `rows`: `client.load_table_from_json(rows, f"{DATASET}.positions", job_config=LoadJobConfig(schema=client.get_table(...).schema, write_disposition="WRITE_APPEND")).result()`.
6. Append one `ingest_runs` row the same way: `status='ok'`, `snapshot_ts`, `fetched=len(payload["states"] or [])`, `loaded=len(rows)`, `rejected_*` taken from `rejects`. Load `positions` **before** this row, so a run row with `loaded > 0` always means the positions are already in the table (Task 6 relies on that).
7. `print(json.dumps({...}))` once, with the same fields as the run row. Cloud Logging stores JSON on stdout as structured fields.

- [ ] **Step 4: Run the tests to confirm they pass**

Run: `python -m pytest live/test_live.py -v`
Expected: 8 passed

- [ ] **Step 5: Run the job locally against the real project**

```bash
export GOOGLE_CLOUD_PROJECT=$(gcloud config get-value project)
export BUCKET="${GOOGLE_CLOUD_PROJECT}-live-raw" DATASET=flights_live
export OPENSKY_CLIENT_ID=... OPENSKY_CLIENT_SECRET=...
python live/ingest.py
gcloud storage ls "gs://${BUCKET}/raw/opensky/"
bq query --use_legacy_sql=false 'SELECT COUNT(*) AS n FROM flights_live.positions WHERE DATE(snapshot_ts) = CURRENT_DATE()'
bq query --use_legacy_sql=false 'SELECT * FROM flights_live.ingest_runs ORDER BY run_ts DESC LIMIT 1'
```

Expected: one JSON log line with `"status": "ok"` and `loaded` in the thousands; a `dt=YYYY-MM-DD/` prefix in the bucket; `n` equal to `loaded`; the run row's counts match the log line. Note the real per-snapshot count (see Design Decisions → Expected volume).

- [ ] **Step 6: Create `live/Procfile`**

```
web: python ingest.py
```

- [ ] **Step 7: Commit**

```bash
git add live/ingest.py live/Procfile live/test_live.py
git commit -m "feat(live): ingest job - OpenSky to GCS raw zone and BigQuery"
```

---

### Task 5: Deploy and schedule (`deploy.sh`, README)

**Files:**
- Create: `live/deploy.sh`
- Modify: `README.md` (append a section)

**Interfaces:**
- Consumes: everything from Tasks 3–4.
- Produces: Cloud Run job `live-ingest` running every 10 minutes through Scheduler job `live-ingest-every-10m`. New rows arrive in `flights_live.positions` and `flights_live.ingest_runs` with no manual step (requirement 9).

- [ ] **Step 1: Write `live/deploy.sh`**

```bash
#!/usr/bin/env bash
# Build + deploy the ingest job and (re)create its 10-minute schedule. Safe to re-run after code changes.
set -euo pipefail
PROJECT_ID=$(gcloud config get-value project)
REGION=us-central1
SA="live-ingest@${PROJECT_ID}.iam.gserviceaccount.com"

gcloud run jobs deploy live-ingest --source live --region "${REGION}" \
  --service-account "${SA}" \
  --set-env-vars "BUCKET=${PROJECT_ID}-live-raw,DATASET=flights_live" \
  --set-secrets "OPENSKY_CLIENT_ID=opensky-client-id:latest,OPENSKY_CLIENT_SECRET=opensky-client-secret:latest" \
  --task-timeout 120s --max-retries 0 --memory 512Mi

gcloud run jobs add-iam-policy-binding live-ingest --region "${REGION}" \
  --member "serviceAccount:${SA}" --role roles/run.invoker

URI="https://run.googleapis.com/v2/projects/${PROJECT_ID}/locations/${REGION}/jobs/live-ingest:run"
SCHED=(--location "${REGION}" --schedule "*/10 * * * *" --time-zone UTC --http-method POST
       --uri "${URI}" --oauth-service-account-email "${SA}")
gcloud scheduler jobs create http live-ingest-every-10m "${SCHED[@]}" 2>/dev/null \
  || gcloud scheduler jobs update http live-ingest-every-10m "${SCHED[@]}"
```

- [ ] **Step 2: Deploy**

Run: `bash live/deploy.sh`
Expected: the job deploys and the scheduler job is created.
If the build fails with a permission error naming `PROJECT_NUMBER-compute@developer.gserviceaccount.com`, grant that account `roles/run.builder` (see Cloud Run's deploy-from-source docs) and re-run.

- [ ] **Step 3: Run it once by hand**

Run: `gcloud run jobs execute live-ingest --region us-central1 --wait`
Expected: `Execution [live-ingest-xxxxx] has successfully completed.`

- [ ] **Step 4: Confirm the schedule runs without anyone touching it**

Wait at least 20 minutes, then:
`bq query --use_legacy_sql=false 'SELECT run_ts, status, loaded FROM flights_live.ingest_runs ORDER BY run_ts DESC LIMIT 5'`
Expected: at least 2 new rows with `run_ts` just after :x0 minutes, `status = ok`.

- [ ] **Step 5: Append a "Live flight layer" section to `README.md`**

Keep it under about 25 lines, covering:
- What the layer does, in one paragraph.
- Setup: `bash live/setup.sh` once, then `bash live/deploy.sh` after every code change.
- Pause and resume: `gcloud scheduler jobs pause|resume live-ingest-every-10m --location us-central1`.
- Rotating the OpenSky secret: `printf '%s' NEW | gcloud secrets versions add opensky-client-secret --data-file=-`.
- Budget: 576 of 4,000 OpenSky credits a day; about 2 GB in BigQuery and 0.6 GB in GCS at steady state.

- [ ] **Step 6: Commit**

```bash
git add live/deploy.sh README.md
git commit -m "feat(live): deploy ingest job on a 10-minute Cloud Scheduler trigger"
```

---

### Task 6: Dashboard live panel (`dashboard/live_panel.py`)

**Files:**
- Create: `dashboard/live_panel.py`, `dashboard/test_live_panel.py`
- Create or modify: `dashboard/requirements.txt`
- Create only if missing: `dashboard/app.py`

**Interfaces:**
- Consumes: tables `flights_live.positions`, `flights_live.ingest_runs`, `flights_live.airline_codes` (Task 3). The invariant from Task 4: a run row with `status='ok' AND loaded > 0` means its `snapshot_ts` rows are already in `positions`.
- Produces:
  - `freshness_label(last_snapshot: datetime | None, now: datetime) -> str`. Returns `"No live data yet"` when there is no snapshot. Returns `"Live · updated {m} min ago"` when the age is ≤ 30 min (whole minutes, rounded down). Otherwise returns `"Stale · last update {YYYY-MM-DD HH:MM} UTC"`.
  - `render() -> None`, which draws the whole live tab. The core dashboard calls this from its own tab later.

- [ ] **Step 1: Write the failing test in `dashboard/test_live_panel.py`**

```python
from datetime import datetime, timedelta, timezone

from live_panel import freshness_label

NOW = datetime(2026, 11, 27, 12, 0, tzinfo=timezone.utc)


def test_freshness_label():
    assert freshness_label(None, NOW) == "No live data yet"
    assert freshness_label(NOW - timedelta(minutes=4), NOW) == "Live · updated 4 min ago"
    assert freshness_label(NOW - timedelta(minutes=30), NOW) == "Live · updated 30 min ago"
    assert freshness_label(NOW - timedelta(minutes=31), NOW) == "Stale · last update 2026-11-27 11:29 UTC"
```

- [ ] **Step 2: Run the test to confirm it fails**

Run: `python -m pytest dashboard/test_live_panel.py -v`
Expected: collection error `ModuleNotFoundError: No module named 'live_panel'`

- [ ] **Step 3: Create or extend `dashboard/requirements.txt`**

```
streamlit
plotly
google-cloud-bigquery[pandas]
```

- [ ] **Step 4: Implement `freshness_label` and `render` in `dashboard/live_panel.py`**

SQL constants (copy exactly; every `positions` query carries a `snapshot_ts` filter):

```sql
-- LATEST_SQL  params: @carriers ARRAY<STRING>, @airborne_only BOOL
SELECT p.callsign, p.icao24, COALESCE(a.iata, 'Other') AS carrier, p.latitude, p.longitude,
       p.baro_altitude_m, p.velocity_ms, p.on_ground
FROM flights_live.positions p
LEFT JOIN flights_live.airline_codes a ON a.icao = p.airline_icao
WHERE DATE(p.snapshot_ts) >= DATE_SUB(CURRENT_DATE(), INTERVAL 1 DAY)
  AND p.snapshot_ts = (SELECT MAX(snapshot_ts) FROM flights_live.ingest_runs WHERE status = 'ok' AND loaded > 0)
  AND (ARRAY_LENGTH(@carriers) = 0 OR COALESCE(a.iata, 'Other') IN UNNEST(@carriers))
  AND (NOT @airborne_only OR NOT p.on_ground)

-- ACTIVITY_SQL  params: @hours INT64, @carriers ARRAY<STRING>
SELECT p.snapshot_ts, COALESCE(a.iata, 'Other') AS carrier,
       COUNT(*) AS aircraft, COUNTIF(NOT p.on_ground) AS airborne
FROM flights_live.positions p
LEFT JOIN flights_live.airline_codes a ON a.icao = p.airline_icao
WHERE p.snapshot_ts >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL @hours HOUR)
  AND (ARRAY_LENGTH(@carriers) = 0 OR COALESCE(a.iata, 'Other') IN UNNEST(@carriers))
GROUP BY 1, 2
ORDER BY 1

-- LAST_SNAPSHOT_SQL
SELECT MAX(snapshot_ts) AS last_snapshot FROM flights_live.ingest_runs WHERE status = 'ok' AND loaded > 0

-- RUNS_SQL
SELECT * FROM flights_live.ingest_runs ORDER BY run_ts DESC LIMIT 12

-- CARRIERS_SQL
SELECT iata FROM flights_live.airline_codes ORDER BY iata
```

Query runner: create the `bigquery.Client()` once with `@st.cache_resource`. Run queries through a helper decorated with `@st.cache_data(ttl=300)`, so a burst of viewers costs one query per 5 minutes. The helper declares query parameters only for the keyword arguments it is given: `carriers` → `ArrayQueryParameter(..., "STRING", list)`, `airborne_only` → `ScalarQueryParameter(..., "BOOL", ...)`, `hours` → `ScalarQueryParameter(..., "INT64", ...)`. Pass `carriers` as a tuple so it can be hashed for the cache.

`render()` layout, top to bottom:
1. `st.subheader("Live US airspace")`, then `st.caption(freshness_label(...))` using `LAST_SNAPSHOT_SQL` and `datetime.now(timezone.utc)`.
2. Controls in one row:
   - Carrier multiselect. Options come from `CARRIERS_SQL` plus `"Other"`. Empty means all carriers.
   - "Airborne only" checkbox.
   - Trend window selectbox: `6, 24, 72, 168` hours, default `24`.
   - Trend metric radio: `airborne` / `aircraft`.
3. Three `st.metric` tiles from the latest snapshot: aircraft tracked, airborne, carriers present.
4. Map: `px.scatter_geo(df, lat="latitude", lon="longitude", color="carrier", hover_name="callsign", hover_data=["baro_altitude_m", "velocity_ms"], scope="usa")` → `st.plotly_chart`.
5. Trend: `px.line(activity, x="snapshot_ts", y=<metric>, color="carrier")` → `st.plotly_chart`.
6. `st.expander("Recent ingest runs")` containing `st.dataframe` of `RUNS_SQL`. This puts the validation counts on screen for the requirement 8 demo.

If `dashboard/app.py` does not exist, create it with exactly this content:
```python
import streamlit as st

import live_panel

st.set_page_config(page_title="Flight Ops Analytics", layout="wide")
live_panel.render()
```

- [ ] **Step 5: Run the test to confirm it passes**

Run: `python -m pytest dashboard/test_live_panel.py -v`
Expected: 1 passed

- [ ] **Step 6: Verify against live data (needs the Task 5 schedule running for at least 1 hour)**

```bash
export GOOGLE_CLOUD_PROJECT=$(gcloud config get-value project)
streamlit run dashboard/app.py
```

In the browser, check that:
- the caption says `Live · updated N min ago`;
- the map shows aircraft colored by carrier, and the legend includes `Other`;
- picking `WN` in the multiselect narrows both the map and the trend to Southwest;
- the trend has one point per 10 minutes.

Then confirm the cost guard and the `Other` grouping:

```bash
bq query --use_legacy_sql=false 'SELECT COALESCE(a.iata, "Other") AS carrier, COUNT(*) AS n
  FROM flights_live.positions p LEFT JOIN flights_live.airline_codes a ON a.icao = p.airline_icao
  WHERE DATE(p.snapshot_ts) = CURRENT_DATE() GROUP BY 1 ORDER BY n DESC'
bq query --use_legacy_sql=false 'SELECT LEFT(query, 60) AS q, total_bytes_processed
  FROM `region-us`.INFORMATION_SCHEMA.JOBS_BY_USER
  WHERE creation_time > TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 15 MINUTE)
    AND query LIKE "%flights_live.positions%" ORDER BY creation_time DESC'
```

Expected: the first query shows major carriers (WN, AA, DL, UA, …) and an `Other` row. In the second, every dashboard query processes well under 200 MB (at most about 2 daily partitions for the latest-snapshot query, and the trend window for the activity query).

- [ ] **Step 7: Commit**

```bash
git add dashboard/live_panel.py dashboard/test_live_panel.py dashboard/requirements.txt dashboard/app.py
git commit -m "feat(dashboard): live airspace panel backed by BigQuery"
```

---

## Operations

- **Switching billing accounts** (when one member's credits run low): `gcloud billing projects link PROJECT_ID --billing-account=NEW_ACCOUNT_ID`. No resource changes are needed, and the scheduler keeps running.
- **Saving credits between work sessions:** pause the scheduler (see the README). The panel will show "Stale" with the last update time, which is the intended behavior.
- **Job failures:** see Cloud Run → Jobs → `live-ingest` → Executions, or the `ingest_runs` table. A `rate_limited` row means the day's OpenSky credits are used up, so check whether someone has been running the job by hand in a loop.
- **Dashboard deployment** belongs to the core dashboard work. Its service account needs `roles/bigquery.dataViewer` on `flights_live` and `roles/bigquery.jobUser` on the project.

## Not in this plan (add when needed)

- **adsb.lol fallback.** Only if Task 1's spike fails.
- **Alaska and Hawaii coverage.** Needs extra bounding boxes, which cost extra credits.
- **Departures and arrivals** inferred from `on_ground` transitions near airports.
- **Cross-layer analysis with BTS** (live activity vs historical on-time rate per carrier). Needs the core warehouse first.
- **Alerting on job failures.** Add a log-based alert if the console view isn't enough.

## Requirement Coverage

| Req | Covered by |
|---|---|
| 3 Cloud storage | GCS raw zone with date-partitioned paths and a lifecycle rule (Task 3) |
| 4 Processing pipeline | `parse_states` cleaning, dedup and range checks (Task 2) |
| 5 Warehouse | Partitioned, clustered `positions` table plus a carrier dimension seed (Task 3) |
| 7 Incoming data | A real live feed every 10 min, which goes further than a simulation (Tasks 4–5) |
| 8 Receive, validate, process | Validation rules with per-reason reject counts in `ingest_runs` (Tasks 2, 4) |
| 9 Automation | Cloud Scheduler → Cloud Run job, no manual runs (Task 5) |
| 11–13 Configurable, querying, drill-down | Carrier, airborne, time-window and metric controls on the live panel (Task 6) |
| 14 Dashboard on live data | Every panel number comes from BigQuery, with a freshness indicator (Task 6) |
