-- Problem 2 – WHEN in the day does Frontier lose money to delay, and how much schedule buffer would fix it?
-- Frontier vs the rest of the industry AT THE SAME TIME OF DAY (same congestion, same traffic).
-- Money = Frontier's extra delay minutes per flight × Frontier's flights per year × $100.76 (A4A 2024 cost of
-- one aircraft-minute; all-airline average, so an upper estimate for a low-cost airline).
-- Result 1: one row per departure time band. Result 2: Frontier's whole gap split into "worse at the same hours"
-- vs "extra from flying at busier hours".
DECLARE usd_per_delay_min FLOAT64 DEFAULT 100.76;

CREATE TEMP TABLE band AS
WITH flights AS (
  SELECT
    carrier = 'F9' AS is_f9,
    CASE WHEN sched_dep_hour BETWEEN 5  AND 8  THEN '1. Early (05-08)'
         WHEN sched_dep_hour BETWEEN 9  AND 11 THEN '2. Morning (09-11)'
         WHEN sched_dep_hour BETWEEN 12 AND 14 THEN '3. Midday (12-14)'
         WHEN sched_dep_hour BETWEEN 15 AND 17 THEN '4. Afternoon (15-17)'
         WHEN sched_dep_hour BETWEEN 18 AND 20 THEN '5. Evening (18-20)'
         ELSE '6. Late night (21-04)' END                     AS time_band,
    NOT is_cancelled AND NOT is_diverted                       AS operated,
    is_arr_delayed_15,
    late_aircraft_delay_min                                    AS knock_on_min,
    carrier_delay_min + weather_delay_min + nas_delay_min
      + security_delay_min + late_aircraft_delay_min           AS delay_min   -- NULL for cancelled/diverted
  FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`
)
SELECT time_band, is_f9,
       COUNTIF(operated)          AS operated,
       COUNTIF(is_arr_delayed_15) AS late_15,
       SUM(knock_on_min)          AS knock_on_min,
       SUM(delay_min)             AS delay_min
FROM flights
GROUP BY time_band, is_f9;

CREATE TEMP TABLE yearly AS      -- per year = per day in the data × 365
SELECT 365 / COUNT(DISTINCT flight_date) AS factor
FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`;

-- Result 1: where in the day the money goes
SELECT
  f.time_band,
  ROUND(f.operated * y.factor)                                               AS f9_flights_per_year,
  ROUND(100 * f.late_15 / f.operated, 1)                                     AS f9_pct_late,
  ROUND(100 * r.late_15 / r.operated, 1)                                     AS rest_pct_late,
  ROUND(f.delay_min / f.operated, 1)                                         AS f9_delay_min_per_flight,
  ROUND(r.delay_min / r.operated, 1)                                         AS rest_delay_min_per_flight,
  ROUND((f.delay_min / f.operated - r.delay_min / r.operated)
        * f.operated * y.factor * usd_per_delay_min / 1e6, 1)                AS excess_delay_cost_musd,
  ROUND((f.knock_on_min / f.operated - r.knock_on_min / r.operated)
        * f.operated * y.factor * usd_per_delay_min / 1e6, 1)                AS of_which_knock_on_musd,
  ROUND(f.knock_on_min / f.operated - r.knock_on_min / r.operated, 1)        AS buffer_min_per_flight_to_match_rest
FROM band f
JOIN band r ON r.time_band = f.time_band AND NOT r.is_f9
CROSS JOIN yearly y
WHERE f.is_f9
ORDER BY f.time_band;

-- Result 2: is it WHEN Frontier flies, or HOW it flies? (the two parts add up to Frontier's whole yearly gap)
WITH same_hour AS (
  SELECT SUM((f.delay_min / f.operated - r.delay_min / r.operated) * f.operated) AS excess_min
  FROM band f JOIN band r ON r.time_band = f.time_band AND NOT r.is_f9
  WHERE f.is_f9
),
network AS (
  SELECT (SUM(IF(is_f9, delay_min, 0)) / SUM(IF(is_f9, operated, 0))
          - SUM(IF(is_f9, 0, delay_min)) / SUM(IF(is_f9, 0, operated)))
         * SUM(IF(is_f9, operated, 0))                                       AS excess_min
  FROM band
)
SELECT
  ROUND(n.excess_min * y.factor * usd_per_delay_min / 1e6, 1)                       AS total_excess_delay_cost_musd,
  ROUND(s.excess_min * y.factor * usd_per_delay_min / 1e6, 1)                       AS worse_at_same_hours_musd,
  ROUND((n.excess_min - s.excess_min) * y.factor * usd_per_delay_min / 1e6, 1)      AS from_flying_at_busier_hours_musd
FROM network n, same_hour s, yearly y;
