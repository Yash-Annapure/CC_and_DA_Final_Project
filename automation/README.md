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

---

## 2. Dashboard: "Frontier Ops Dashboard" (Looker Studio)

Three pages, one per problem statement. They use the same logic as [`sql/queries/`](../sql/queries/), on the summary views.

### 2a. Connect the data
1. Go to **lookerstudio.google.com** → **Create → Report**.
2. In "Add data to report", choose **BigQuery** → **My projects** → `group-2-flight-airline-ops` → `Flight_Data_v1`
   → **`mv_daily_carrier_airport`** → **Add** → **Add to report**.
3. Add the second view: **Resource → Manage added data sources → Add a data source → BigQuery** → same path →
   **`mv_daily_carrier_hour`**.
4. For **each** data source (Resource → Manage added data sources → **Edit**):
   - Top bar → **Data freshness → Every 1 hour**. The default is 12 hours, and new automated days should show sooner.
   - `mv_daily_carrier_airport` only: set `origin_state` **Type → Geo → Country subdivision (1st level)**.
   - `mv_daily_carrier_hour` only: set `sched_dep_hour` to **Default aggregation: None**, so it acts as an axis, not a number to add up.
   - Click **Add a field** and create these calculated fields (type **Percent** for `_pct`, **Number** for the rest):

     | Field | Formula | Data source |
     |---|---|---|
     | `late_pct` | `SUM(late_15) / SUM(operated)` | both |
     | `cancel_pct` | `SUM(cancelled) / SUM(flights)` | airport view |
     | `own_fault_min_per_flight` | `SUM(carrier_delay_min) / SUM(operated)` | airport view |
     | `knock_on_min_per_flight` | `SUM(late_aircraft_delay_min) / SUM(operated)` | both |
     | `air_traffic_min_per_flight` | `SUM(nas_delay_min) / SUM(operated)` | airport view |
     | `weather_min_per_flight` | `SUM(weather_delay_min) / SUM(operated)` | airport view |
     | `security_min_per_flight` | `SUM(security_delay_min) / SUM(operated)` | airport view |
     | `delay_hours` | `SUM(arr_delay_min_pos) / 60` | airport view |
     | `airline_group` (dimension) | `CASE WHEN carrier = "F9" THEN "Frontier" ELSE "Rest of industry" END` | both |
     | `f9_flights` | `SUM(CASE WHEN carrier = "F9" THEN flights ELSE 0 END)` | airport view |
     | `f9_late_pct` | `SUM(CASE WHEN carrier = "F9" THEN late_15 ELSE 0 END) / SUM(CASE WHEN carrier = "F9" THEN operated ELSE 0 END)` | airport view |
     | `others_late_pct` | `SUM(CASE WHEN carrier != "F9" THEN late_15 ELSE 0 END) / SUM(CASE WHEN carrier != "F9" THEN operated ELSE 0 END)` | airport view |
     | `gap_pts` | `(f9_late_pct - others_late_pct) * 100` | airport view |

     The last five give every chart an **anchor**: Frontier is always shown against the rest of the industry,
     or against the other airlines at the same airport, never on its own.

### 2b. Controls (on every page)
1. **Insert → Date range control**. Place it at the top, then right-click it → **Make report-level**.
2. **Insert → Drop-down list**, control field **`carrier`**. Make it report-level too.
   If charts from the other view don't react to it, add a second drop-down using that view.
3. **Insert → Scorecard**, data source airport view. Metric `flight_date` with aggregation **Max**,
   renamed **"Latest flight date loaded"**. Make it report-level. With the date control on *Auto* it should show
   **2026-05-31** today, and it moves forward as the automation loads June–September.

### 2c. Page 1: "Why is Frontier late?" (Problem 1)
1. **Insert → Stacked column chart**, data source airport view.
2. Dimension **`carrier`**. Metrics: `own_fault_min_per_flight`, `knock_on_min_per_flight`,
   `air_traffic_min_per_flight`, `weather_min_per_flight`, `security_min_per_flight`.
3. **Filter → Add filter → Include `carrier` In `F9, NK, G4, WN, DL`**. Sort by `own_fault_min_per_flight`, descending.
4. Setup → turn on **Optional metrics** and add `late_pct` and `cancel_pct`, so viewers can switch what's shown.
5. Next to it, **Insert → Bar chart**: dimension **`airline_group`**, metrics `own_fault_min_per_flight` and
   `knock_on_min_per_flight`, no filter. Title it **"Frontier vs rest of industry"**. This is the headline:
   Frontier's own-fault delay is close to the industry's, but its knock-on delay is far higher
   (exact figures and rank come from `sql/queries/q1_controllable_delay.sql`).

### 2d. Page 2: "When do delays pile up?" (Problem 2)
1. **Page → New page**. **Insert → Line chart**, data source **hour view**.
2. Dimension **`sched_dep_hour`**, breakdown dimension **`airline_group`**, metric **`late_pct`**. Sort by `sched_dep_hour`, ascending.
   Two lines: Frontier vs rest of industry. Frontier is behind all day (about 5–6 points), and furthest behind late at night.
3. Optional metrics: add `knock_on_min_per_flight`. Switching to it shows the knock-on minutes building up hour by hour.
4. To compare with one airline instead (for example Spirit, NK, which has the same business model), switch the
   breakdown to `carrier` and filter **Include `carrier` In `F9, NK`**.

### 2e. Page 3: "Where are the problem airports?" (Problem 3)
1. **Page → New page**. **Insert → Geo chart**, data source airport view. Geo dimension **`origin_state`**,
   metric **`gap_pts`**, Style → zoom area **United States**. Darker states are where Frontier is late more often
   than the other airlines flying from the same state.
2. **Insert → Table**, airport view. Dimensions **`origin_state`** then **`origin`**, and turn on **Drill down**
   (clicking a state opens its airports). Metrics: `f9_flights` · `f9_late_pct` · `others_late_pct` · `gap_pts`.
   **Filter → Include `f9_flights` ≥ 1000** (Frontier's busy stations only). Sort by `gap_pts`, descending, 15 rows.
   Same airport means the same weather and air traffic, so a big gap points to Frontier's own operation there.
3. Clicking a state on the map filters the table (cross-filtering is on by default).

### 2f. Share
**Share** (top right) → add your teammates → **Viewer**. Keep data credentials as **Owner's credentials**, so
viewers don't each need BigQuery access.

**Done when:** the scorecard reads **2026-05-31**, F9 shows on all three pages, and changing the date range changes every chart.
