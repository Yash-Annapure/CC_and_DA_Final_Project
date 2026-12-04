# Automation pipeline: setup steps

Design: [docs/superpowers/specs/2026-12-04-automation-pipeline-design.md](../docs/superpowers/specs/2026-12-04-automation-pipeline-design.md) ·
Plan: [docs/superpowers/plans/2026-12-04-automation-pipeline.md](../docs/superpowers/plans/2026-12-04-automation-pipeline.md)

Everything below runs in GCP project `group-2-flight-airline-ops`, region us-central1. Do the sections in order.

---

## 1. Dashboard views

Two small summary views on `Flight_Data_v1.Clean_data_v1`. The dashboard reads these instead of the 3.4 GB
table, so each chart costs MBs instead of ~1 GB. BigQuery refreshes them automatically when new flights land.

1. Open **BigQuery Studio** and start a new query tab.
2. Paste the contents of [`sql/03_dashboard_views.sql`](sql/03_dashboard_views.sql) and click **Run**.
   It scans Clean_data_v1 once (about 1–2 GB) to build the views.
3. Check that **`mv_daily_carrier_airport`** and **`mv_daily_carrier_hour`** now appear under `Flight_Data_v1`.
4. Check the totals:
   ```sql
   SELECT (SELECT SUM(flights) FROM `group-2-flight-airline-ops.Flight_Data_v1.mv_daily_carrier_airport`) AS mv_a,
          (SELECT SUM(flights) FROM `group-2-flight-airline-ops.Flight_Data_v1.mv_daily_carrier_hour`)    AS mv_h,
          (SELECT COUNT(*)     FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`)            AS clean
   ```
   **All three must be 16,961,476.**

If step 2 fails with an error about a function or expression not being supported in materialized views,
replace `CREATE MATERIALIZED VIEW IF NOT EXISTS` with `CREATE OR REPLACE TABLE`, delete the
`OPTIONS (...)` line in both statements, and run it again. The dashboard works the same way, but the
summary tables must then be refreshed by the scheduled query (section 7).
