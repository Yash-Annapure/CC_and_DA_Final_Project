# Flight & Airline Operations Analytics: Dataset and Proposed Structure

Group 2 · Cloud Computing and Data Architecture · status as of 2026-11-27

All figures below come from profiling the full dataset (33 monthly files, 19.4M rows).

---

## 1. The dataset

| | |
|---|---|
| **Source** | US Bureau of Transportation Statistics (BTS), "Reporting Carrier On-Time Performance (1987–present)". Public, free, updated monthly. |
| **One row** | One domestic flight by a US airline: date, carrier, route, scheduled vs. actual times, delays, cancellation/diversion and the reason |
| **What we have** | Jan 2024 – Sep 2026 (33 months): **19,379,678 flights** (2024: 7.08M · 2025: 7.00M · 2026 Jan–Sep: 5.30M) |
| **Scope** | **15 carriers**, **366 airports**, **7,702 routes** |
| **Columns** | 110 raw columns, of which ~30 are relevant for analysis |
| **Stored at** | GCS `gs://group-2-flight-airline-ops-raw/raw/bts/` (933 MiB gzipped CSV) → BigQuery `flights.ontime_raw` (9.6 GB) |

**Carriers:** 9E, AA, AS, B6, DL, F9, G4, HA, MQ, NK, OH, OO, UA, WN, YX

### Key figures

| Metric | Value |
|---|---|
| On-time rate (arrived < 15 min late, operated flights) | **77.9%** |
| Average arrival delay | **8.2 min** |
| Cancelled flights | **1.59%** |
| Diverted flights | **0.28%** |

**Cancellation reasons:** Weather 61% · Carrier 24% · National Air System 14% · Security < 0.1%

**Delay minutes by cause:** Late-arriving aircraft 39.9% · Carrier 33.2% · National Air System 20.6% · Weather 6.2% · Security 0.2%

**First insight:** weather causes most *cancellations* but only ~6% of *delay minutes*. Most delays are knock-on effects from earlier late flights.

---

## 2. Data quality and preparation

| Finding | Preparation step | Status |
|---|---|---|
| ~80 of 110 columns irrelevant (diversion details, duplicate IDs). Columns Div2–Div5 are completely empty. | Keep ~30 columns | Written in [`sql/flights_clean.sql`](../sql/flights_clean.sql) |
| Unclear names and types (`Cancelled` stored as 0.00/1.00, cancellation reasons as letters A–D) | Rename to snake_case, convert to booleans, decode reasons | Written |
| Delay-cause columns empty for **100%** of on-time flights (BTS fills them only for flights 15+ min late) | Fill with 0 for flights that operated | Written |
| Arrival delay missing for 1.87% of rows, exactly the cancelled and diverted flights | Keep as NULL (correct, not an error). Exclude from delay averages. | Written |
| 0 exact duplicate rows. 1 flight recorded twice. | Remove the repeat | Written |
| 2 flights scheduled at "2400" | Map to hour 0 | Written |
| Tail number missing for 0.25% of flights | Keep; only matters for aircraft-level analysis | No action needed |
| Times are local clock times (hhmm) without time zone | Keep local; documented as a limitation | Note in report |

### Remaining preparation

1. **Run the cleaning query** → creates `flights.flights_clean` (scans ~3.5 GB once).
2. **Lookup tables:** carrier code → name (15 rows); airport code → name, city, state, coordinates (BTS lookup files or OurAirports); date table.
3. **Star schema:** `fact_flights` + `dim_carrier`, `dim_airport`, `dim_date`. This keeps dashboard filtering and drill-down by carrier, airport and time simple and cheap.
4. **Hold back Sep 2026** from the historical tables. The simulator replays it as incoming data (requirements 7–8).
5. **Optional enrichment:** NOAA weather (already available as a BigQuery public dataset in the US location).

---

## 3. Proposed architecture

```
BTS files ─► GCS (raw) ─► BigQuery: raw → clean → star schema           (SQL)

Cloud Scheduler ─► Simulator ─► Pub/Sub ─► Subscriber (Cloud Run, validates) ─► BigQuery

BigQuery ─► Streamlit dashboard (Cloud Run)
```

| Component | Choice | Reason |
|---|---|---|
| Storage | GCS bucket, `us-central1` | Cheap, keeps original files untouched, inside the always-free tier |
| Processing | BigQuery SQL (ELT) | 19M rows / 10 GB fits BigQuery's serverless engine. A Spark cluster would add cost and setup work with no gain at this size. |
| Warehouse | BigQuery star schema, partitioned by month, clustered by carrier and airport | Filtered queries are fast and scan only a fraction of the data |
| Incoming data | Simulator → Pub/Sub → Cloud Run subscriber | Covered in the course. Serverless and pay-per-message, whereas Kafka needs an always-running cluster. |
| Automation | Cloud Scheduler | New data arrives and is processed without manual runs |
| Dashboard | Streamlit on Cloud Run | Full control over metric, dimension and chart-type selection plus ad-hoc querying (requirements 11–13). Python, which the team already knows. |
| Region | US for all components | BigQuery can only join datasets in the same location (team datasets and NOAA are in US); GCS free tier applies |

### Open points

- **PySpark** is not in the plan. If the team wants to show it, one Spark job can be added later.
- **Live OpenSky feed** (real-time aircraft positions) remains an optional extra layer; see [`docs/superpowers/plans/2026-11-27-live-flight-layer.md`](superpowers/plans/2026-11-27-live-flight-layer.md).

---

## 4. Requirement mapping

| Req | Covered by |
|---|---|
| 1 Business problem | On-time performance, cancellation and delay-cause analysis per carrier, airport, route and time |
| 2 Dataset exploration | Sections 1–2 of this document |
| 3 Cloud storage | GCS raw bucket |
| 4 Processing pipeline | BigQuery cleaning SQL (`sql/flights_clean.sql`) |
| 5 Data warehouse | BigQuery star schema |
| 6 Analysis | SQL analysis on `flights_clean` / star schema |
| 7–8 Incoming data | Simulator → Pub/Sub → validating Cloud Run subscriber |
| 9 Automation | Cloud Scheduler |
| 10–14 Dashboard | Streamlit on Cloud Run, querying BigQuery live |
| 15 Documentation | Architecture diagram + this document |
