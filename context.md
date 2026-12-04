# Session context: Cloud batch pipeline (BTS flight data)

Hand-off notes for the next agent. Last updated 2026-12-04.

## Status

| Step (from `Assignments/assignment-1-batch-pipeline.md`) | Status |
|---|---|
| 1. Raw data in cloud storage | Done |
| 2. Explore and clean | Done, except one open item (see below) |
| 3. Design schema and load into query engine | **Remaining** |
| 4. Three analytical SQL queries + screenshots | **Remaining** |
| 5. Architecture diagram | **Remaining** |

**Open item from Step 2:** the cleaned data exists only as the BigQuery table `Clean_data_v1`. The assignment also wants it written to the processed storage location, and Step 3 says to load "from your processed files". Plan: add one `EXPORT DATA` cell at the end of the notebook writing Parquet (SNAPPY) to `gs://group-2-flight-airline-ops/processed/` (wildcard file name required, e.g. `processed/flights_clean/flights_clean-*.parquet`), then screenshot the folder. Not added yet; ask the user first.

## Working with this user

- **Never delete or reorder notebook cells** without asking. The user was upset when cells were removed; they were restored.
- **Do not run cloud commands** (`gcloud`, `bq`, BigQuery jobs, uploads) yourself. The user runs everything in the GCP Console / BigQuery Studio and pastes results back. Read files only, unless asked.
- Keep things simple. The user wants short, plain explanations and copy-pasteable text for the notebook and presentation.
- The user's own progress notes are in `list.md`.

## GCP resources

| Thing | Name |
|---|---|
| Project | `group-2-flight-airline-ops` |
| Bucket (single bucket, two folders) | `gs://group-2-flight-airline-ops` (us-central1, uniform access, not public) |
| Raw location | `gs://group-2-flight-airline-ops/datasets/ontime_2024-01_2026-05.csv.gz` (857 MB gzipped CSV) |
| Processed location | `gs://group-2-flight-airline-ops/processed/` (empty so far) |
| BigQuery dataset | `Flight_Data_v1` (created in us-central1; verify on the Details tab) |
| Raw table | `Flight_Data_v1.Raw_data_v1` (CSV auto-detect, 16,961,476 rows, 110 columns incl. empty `string_field_109`) |
| Clean table | `Flight_Data_v1.Clean_data_v1` (29 columns, 16,961,476 rows, partitioned by month on `flight_date`, clustered by `carrier`, `origin`) |

Note: `docs/superpowers/plans/2026-11-27-live-flight-layer.md` plans a live dataset in the `US` multi-region. BigQuery cannot join across locations, so check `Flight_Data_v1`'s location before building any live-vs-historical join.

## Data

- Source: US DOT / BTS "Reporting Carrier On-Time Performance". One row = one scheduled US domestic flight (on time, delayed, cancelled or diverted). "On-time" is only the dataset name.
- Period: 2024-01-01 to 2026-05-31 (29 months), 15 airlines, 362 origin airports.
- Missing text in the CSV is `""`, which BigQuery loads as `''`, not NULL. Missing numbers load as NULL.
- Times (`CRSDepTime` etc.) are local `hhmm` with no timezone; auto-detect typed `CRSDepTime` as INT64 (e.g. `659`).

## Repo files

| Path | Purpose |
|---|---|
| `download_dataset/download_bts.py` | Downloads monthly BTS zips to `download_dataset/data/bts/ontime_YYYY_MM.csv.gz` (skips existing), then merges them into `download_dataset/data/ontime_{START}_{END}.csv.gz` (one header, checks columns match, deletes older merged files). Period set by `START` / `END` constants at the top (currently `2024-01` / `2026-05`); CLI args override. |
| `gcloud_upload/upload_raw.py` | Uses `google-cloud-storage`. Creates bucket `group-2-flight-airline-ops` if missing, uploads the merged file to `datasets/` (never overwrites, crc32c-checked, size verified). Imports `START`, `END`, `OUT` from `download_dataset.download_bts` so it uploads exactly that period's file. Needs `gcloud auth application-default login`. |
| `explore/explore_and_clean_gcloud.ipynb` | **The real notebook**, exported from BigQuery Studio with outputs. Sections 1–11: exploration queries, observations 1–9, transformation table, `CREATE TABLE Clean_data_v1`, row-count check. |
| `explore/explore_and_clean.ipynb` | Deeper exploration on `Clean_data_v1` for the Frontier story: 8 queries (controllable delay, late % by hour, snowball by leg of day, planned ground time vs knock-on, worst airports, worst routes, monthly trend, cancellation reasons). Not run yet. |
| `explore/observations.txt` | Plain-text observation drafts for copying. |
| `sql/flights_clean.sql` | Older cleaning query (references dataset `flights`, not `Flight_Data_v1`). Superseded by the notebook. |
| `screenshots/` | Proof screenshots (bucket, dataset, table creation, exploration, cleaning). |
| `pyproject.toml`, `uv.lock`, `.venv` | uv project; `google-cloud-storage` added. Run Python via `.venv`. |
| `docs/project_overview.md` | Older overview (mentions earlier bucket naming). |

## Step 2 results (from the notebook)

Observations (all numbers from real query output):
1. Shape: 16,961,476 rows, 110 columns, 15 airlines, 362 airports, 0 rows without date.
2. Missing values: tail number 0.25%, dep delay 1.51%, arr delay 1.82%, delay causes 78.87% (BTS fills them only for flights 15+ min late, so blank = no delay), cancellation code 98.44%, Div1Airport 99.73%, Div3Airport 100%.
3. Duplicates: 0 true duplicates. Without `Dest` in the key, one pair matched: F9 3237 on 2026-01-04, JFK 06:59, to LAS and to CVG, both cancelled (code A). Likely a Frontier reporting error, kept. **Duplicate key must include `Dest`.**
4. Airport codes: 362 codes = 362 airport IDs = 362 pairs (1:1). `OriginAirportSeqID` has 520 values (versions); don't use it as a key.
5. Logic: 0 cancelled flights with arrival data, 0 zero/negative air time or distance, 768,507 flights (4.5%) land after midnight (use elapsed-time fields, not clock subtraction).
6. 24h+ late: 1,531 flights. AA 1,052 (68.7%), OH 276, OO 98, MQ 51. American group (AA + PSA/OH + Envoy/MQ) = 1,379 (90%): it delays broken flights to the next day instead of cancelling.
7. Flags/codes: 16,652,158 normal (98.2%), 265,254 cancelled (1.56%: B weather 62.5%, A carrier 24.2%, C NAS 13.3%, D security 122), 44,064 diverted (0.26%).
8. Delay spread: ArrDelay min −128, median −6, p99 220, max 4,336 min.
9. Delay causes: all 13,067,868 on-time flights blank; 2 of 3,584,289 late flights blank; 1 operated flight with NULL ArrDel15.

Transformations in `Clean_data_v1`: keep 29 of 110 columns; snake_case; 0/1 floats → BOOL; cancellation code → reason text; delay-cause NULL → 0 for operated flights (NULL for cancelled/diverted); `''` → NULL for text; one row per day + airline + flight number + origin + dest + scheduled time, undated rows dropped (none removed); partition by month, cluster by carrier + origin.

Row-count check: raw 16,961,476 = clean 16,961,476 (expected, since 0 undated rows and 0 duplicates).

## Stakeholder and problem statements

Client: **Frontier Airlines (F9)** operations director (US ultra-low-cost carrier; Ryanair was rejected because BTS has no European flights). From a local count over 2024-01..2026-05 (re-verify in BigQuery before presenting): F9 27.3% of flights 15+ min late (worst of 15; Delta 18.2%), late-aircraft delay 11.6 min/flight (worst; Delta 3.9).

| Problem | Question | SQL on `Clean_data_v1` (Step 4 candidates) | Dashboard chart |
|---|---|---|---|
| 1. Controllable delay | How much of Frontier's delay is its own fault? | Delay minutes by cause per airline, F9 vs NK, G4, WN, DL | Stacked bar |
| 2. Knock-on chain | When in the day do delays pile up? | % flights 15+ min late by `sched_dep_hour` | Line chart |
| 3. Problem airports | Where do delays and cancellations happen most? | Delay minutes and cancellations by origin / route for F9 | Top-10 bar or US map |

Knock-on chain = one plane flies several legs a day; a late arrival delays its next departure (`LateAircraftDelay`). `tail_number` lets you follow one plane through its day.

Live layer (OpenSky positions, see the plan doc) cannot measure delays (no schedules); it can only show where planes are now and compare today's activity with historical norms.

## Next steps

1. Step 2 open item: export `Clean_data_v1` to Parquet in `processed/` (ask user first), screenshot.
2. Step 3: sketch a star schema (fact: flights; dimensions: date, airline, airport, time of day), create tables in BigQuery loaded from the processed Parquet files, run row counts on all tables.
3. Step 4: write the three queries above, screenshot query + 10+ rows each, one-sentence interpretation each.
4. Step 5: architecture diagram: local BTS download → GCS `datasets/` (raw CSV.gz) → BigQuery `Raw_data_v1` → notebook cleaning → `Clean_data_v1` → GCS `processed/` (Parquet) → star schema in BigQuery → queries / dashboard.
