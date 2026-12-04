# Automation pipeline: setup steps

Design: [docs/superpowers/specs/2026-12-04-automation-pipeline-design.md](../docs/superpowers/specs/2026-12-04-automation-pipeline-design.md) ·
Plan: [docs/superpowers/plans/2026-12-04-automation-pipeline.md](../docs/superpowers/plans/2026-12-04-automation-pipeline.md)

Everything below runs in GCP project `group-2-flight-airline-ops`, region us-central1. Do the sections in order.

---

## 1. Dashboard views

Two small summary views on `Flight_Data_v1.Clean_data_v1`. The dashboard reads these instead of the 3.4 GB
table, so each chart costs MBs instead of ~1 GB. BigQuery refreshes them automatically when new flights land.

1. Open **BigQuery Studio** and start a new query tab.
2. Paste the contents of [`sql/03_dashboard_views.sql`](../sql/03_dashboard_views.sql) and click **Run**.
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

### 2g. Scorecard page (the headline numbers)
Same numbers as `sql/queries/q1_controllable_delay.sql`, inside the dashboard, following the date range control.
1. **Resource → Manage added data sources → Add a data source → BigQuery → CUSTOM QUERY**, billing project
   `group-2-flight-airline-ops`. Paste [`sql/04_dashboard_scorecard.sql`](sql/04_dashboard_scorecard.sql).
   **Tick "Enable date range parameters"**, then click **Add**.
2. **Page → New page**, name it **"Scorecard"**, and drag it to be the **first** page.
3. **Insert → Table** from the new data source. Dimensions in this order: `metric`, `frontier`, `rest_of_industry`,
   `frontier_vs_rest`, `frontier_rank_1_is_worst`, `yearly_impact_for_frontier`. Sort by `metric`, ascending.
   Turn off "Show summary row". If Looker adds a metric column (Record Count), remove it.
4. With the date control on the full period, the table must read: knock-on **11.9 vs 6.0, 1 of 15, costs $119.0M**.
   Change the date range and every number recalculates for that period.

### 2h. "How we got these numbers" page and chart notes
**Page → New page**, name it **"How we got these numbers"** (last page). Add five **text boxes** (Insert → Text)
and paste one block into each:

> **1 · Where the data comes from**
> US Department of Transportation, Bureau of Transportation Statistics (BTS), "Reporting Carrier On-Time
> Performance". One record per scheduled US domestic flight by the 15 largest US airlines. Period
> 1 Jan 2024 – 31 May 2026: 16.96 million flights. June–September 2026 are added automatically by our pipeline
> (Cloud Storage → BigQuery → summary views → this dashboard, refreshed hourly).

> **2 · How we cleaned it**
> Kept the 29 of 110 columns that matter. Blank text became "no value". Yes/no flags became true/false, and
> cancellation codes became reasons (Carrier, Weather, Air traffic, Security). Delay causes are only reported for
> flights 15+ minutes late, so for other flights that operated, a blank cause means 0 minutes. We checked for
> duplicate flights and found none. Cancelled and diverted flights are left out of all delay measures.

> **3 · What the measures mean**
> **Late** = arrived 15+ minutes after schedule (the official US DOT definition). **Operated flights** = not
> cancelled and not diverted; every delay measure is divided by these. **Delay causes**, as airlines report them
> to BTS: **Own fault** = the airline's own operation (crew, maintenance, cleaning, fuelling, baggage).
> **Knock-on** = the aircraft arrived late from its previous flight. **Air traffic** = the national airspace
> system (air traffic control, airport congestion, non-extreme weather). **Weather** = extreme weather.
> **Minutes per flight** = total minutes of a cause ÷ operated flights. **Rest of industry** = the other 14 airlines
> combined, weighted by their flights (Frontier excluded). **Rank** = Frontier's place among the 15 airlines, 1 = worst.

> **4 · How the yearly impact is calculated**
> **Delay rows:** (Frontier's minutes per flight − rest of industry's) × Frontier's operated flights per year ×
> **$100.76**, the Airlines for America 2024 average direct cost of one minute of aircraft time (crew $35.23,
> fuel $33.06, plus maintenance and aircraft ownership).
> *Example, knock-on:* (11.9 − 6.0) min × ≈ 200,000 Frontier flights a year × $100.76 ≈ **$119M a year**.
> **Late and cancelled rows:** (Frontier's % − rest of industry's %) × Frontier's flights per year = extra late
> flights or cancellations a year. **Flights per year** = flights in the selected period ÷ days × 365.
> This is Frontier's **extra** cost compared with its competitors, not its total delay cost.

> **5 · Limits**
> Delay causes are reported by the airlines themselves. Times are local airport times. $100.76 is an average
> across all US airlines; a low-cost airline like Frontier probably spends less per minute, so dollar figures are
> an upper estimate. The figures show where Frontier differs from its competitors, not proof of why.

Then add a one-line **note** (small text box) under each chart:

| Chart | Note |
|---|---|
| Scorecard table | Yearly impact = Frontier's gap × Frontier's flights per year × $100.76 per minute. See "How we got these numbers". |
| Page 1 stacked bar | Minutes of delay per operated flight, by the cause airlines report. Per flight, so large and small airlines compare fairly. |
| Page 1 "Frontier vs rest of industry" | Rest of industry = the other 14 airlines combined. |
| Page 2 line chart | % of operated flights arriving 15+ min late, by scheduled departure hour (local time). |
| Page 3 map and table | Same airport = same weather and air traffic. Gap = Frontier's % late − other airlines' % late there. Stations with 1,000+ Frontier flights. |

### 2i. Share
**Share** (top right) → add your teammates → **Viewer**. Keep data credentials as **Owner's credentials**, so
viewers don't each need BigQuery access.

**Done when:** the "Latest flight date loaded" box reads **2026-05-31**; the Scorecard page shows knock-on
**costs $119.0M** for the full period; F9 shows on every page; changing the date range changes every chart,
the scorecard included; and the "How we got these numbers" page is the last page.
