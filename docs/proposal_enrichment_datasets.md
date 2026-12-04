# Proposal: Enrich the Flight Data with Fuel-Cost Data

Group 2 · 2026-12-04 · **status: proposal for team discussion. Nothing is built yet.**

## In one paragraph

Our flight data tells us *where, when and why* Frontier is late, but not *what it costs*. Adding the airlines'
real monthly fuel prices, plus the industry's cost per minute of aircraft time, turns our three problem
statements into dollar figures for the client. The recommended addition is one small CSV from BTS, the same
source as our flight data. It joins on airline + month and fits the automation pipeline as a second monthly job.

---

## Candidate datasets: fuel

| # | Dataset | What it gives | Joins on | Effort |
|---|---|---|---|---|
| **1** | **BTS Airline Fuel Cost & Consumption** ([Transtats Fuel](https://transtats.bts.gov/Fuel)) | Gallons used and **actual cost per gallon, per airline, per month**. Available 2000–present; airline-level data through **June 2026**; national figure **$3.86/gal** for Sep 2026 | `carrier` + year-month | **Low.** Small CSV, same source as our flights |
| **2** | **EIA jet fuel spot price, US Gulf Coast**, via FRED ([daily](https://fred.stlouisfed.org/series/DJFUELUSGULF) · [weekly](https://fred.stlouisfed.org/series/WJFUELUSGULF) · [monthly](https://fred.stlouisfed.org/series/MJFUELUSGULF)) | **Market** price per gallon. It swung roughly $2.2 → $4.4 within our period | `flight_date` | **Low.** One free CSV, no sign-up |
| **3** | **Airlines for America (A4A) cost of block time** ([A4A](https://airlines.org/dataset/u-s-passenger-carrier-delay-costs/)) | **$100.76 per minute** of aircraft taxi or flight time (2024): **fuel $33.06/min**, crew $35.23/min. Passenger time valued at $47/hour | Constants (no join) | **None.** Numbers to multiply by |
| **4** | **FAA Aircraft Registry + ICAO engine emissions databank** ([EASA](https://www.easa.europa.eu/domains/environment/icao-aircraft-engine-emissions-databank)) | Tail number → aircraft model → engine → **taxi fuel burn per aircraft type** | `tail_number` | **High.** Three-way matching on model names; the databank warns against comparing engines |

**Why this is an upgrade:** the earlier Assignment 1 attempt already had fuel queries, but on assumptions: a
flat 3.5 gallons per taxi minute and one fixed price of $3.86/gal. Fuel prices moved about 68% over our
period, so dataset 1 (the real price per airline per month) makes every dollar figure defensible.

### Caveats (dataset 1)
- **Regional airlines rarely buy their own fuel.** OO, YX, MQ, OH and 9E fly for the big airlines, which pay
  for the fuel, and BTS only counts fuel the reporting airline paid for. Expect small or missing figures; use
  the partner airline's price or the national average.
- **Alaska (AS) and Hawaiian (HA)** now report fuel combined under AS.
- **Hedging:** airlines lock in prices with contracts, so reported cost lags the market price (dataset 2).

---

## Insights it unlocks for the client (Frontier)

| Problem statement | New question we can answer |
|---|---|
| 1. Controllable delay | What do Frontier's *own-fault* delay minutes cost in fuel each month, at Frontier's actual fuel price? |
| 2. Knock-on chain | How much does the evening delay pile-up cost compared with the morning? |
| 3. Problem airports | Which airports waste the most fuel on the ground (taxi-out above that airport's normal time × burn rate × monthly price)? |
| New | Is Frontier's fuel problem **price** (cost per gallon) or **efficiency** (gallons per flight) compared with NK, G4 and WN? |

---

## Other datasets that could join in later (non-fuel)

| Dataset | Unlocks | Join | Note |
|---|---|---|---|
| **BTS T-100 Segment** (passengers and seats per route per month) | Passengers affected by delays; passenger time lost × $47/hour | carrier + origin + dest + month | Same source as our flights |
| **NOAA daily weather** (BigQuery public dataset) | Does weather explain delays at each airport? | airport + date | Public data is in the `US` location and ours is in `us-central1`, so a subset must be copied over first |
| **FAA Aircraft Registry** alone | Aircraft age and model: do older planes delay more? | `tail_number` | Free monthly download |

---

## Recommendation

**Add dataset 1 + the A4A constants (3) first.** Add dataset 2 only if we want day-level price swings, and dataset 4 only if time allows.

### How it fits our platform
```
BTS Fuel CSV ─► gs://group-2-flight-airline-ops/reference/fuel/ ─► BigQuery Flight_Data_v1.fuel_monthly
                                                                    (carrier, year, month, cost_per_gallon, gallons)
                                                                          │ JOIN on carrier + month
Clean_data_v1 ────────────────────────────────────────────────────────────┘ ─► dashboard "cost" page
```
- One small lookup table that joins to `Clean_data_v1` on `carrier` and the month of `flight_date`.
- **Automation fit:** BTS publishes a new fuel month every month, so it can become a second scheduled job in the automation pipeline.

### Example query (once `fuel_monthly` exists)
Fuel cost of Frontier's arrival delays per month. The A4A fuel minute cost ($33.06, 2024) is scaled by
Frontier's actual price that month relative to its 2024 average:
```sql
WITH fuel AS (
  SELECT carrier, DATE(year, month, 1) AS month, cost_per_gallon,
         AVG(IF(year = 2024, cost_per_gallon, NULL)) OVER (PARTITION BY carrier) AS avg_2024
  FROM `group-2-flight-airline-ops.Flight_Data_v1.fuel_monthly`
)
SELECT f.month,
       SUM(GREATEST(c.arr_delay_min, 0))                                                    AS delay_min,
       ROUND(SUM(GREATEST(c.arr_delay_min, 0)) * 33.06 * ANY_VALUE(f.cost_per_gallon / f.avg_2024) / 1e6, 2)
                                                                                            AS delay_fuel_cost_musd
FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1` c
JOIN fuel f ON f.carrier = c.carrier AND f.month = DATE_TRUNC(c.flight_date, MONTH)
WHERE c.carrier = 'F9' AND NOT c.is_cancelled AND NOT c.is_diverted
GROUP BY f.month
ORDER BY f.month;
```

## Decision needed from the team
1. Do we add fuel data at all? (Recommended: yes, dataset 1 + A4A constants.)
2. If yes, does it go in now, or after the automation pipeline is running?

---

**Sources:**
[BTS Transtats Fuel](https://transtats.bts.gov/Fuel) ·
[BTS Sep 2026 fuel release](https://www.bts.gov/newsroom/us-airlines-september-2026-aviation-fuel-cost-down-43-consumption-down-78-and-fuel-cost) ·
[FRED jet fuel daily](https://fred.stlouisfed.org/series/DJFUELUSGULF) ·
[FRED weekly](https://fred.stlouisfed.org/series/WJFUELUSGULF) ·
[FRED monthly](https://fred.stlouisfed.org/series/MJFUELUSGULF) ·
[A4A delay costs](https://airlines.org/dataset/u-s-passenger-carrier-delay-costs/) ·
[EASA ICAO engine databank](https://www.easa.europa.eu/domains/environment/icao-aircraft-engine-emissions-databank) ·
[ZHAW taxi thrust study](https://blog.zhaw.ch/metenvia/2023/02/16/aircraft-engines-idle-taxi-gaseous-emissions/)
