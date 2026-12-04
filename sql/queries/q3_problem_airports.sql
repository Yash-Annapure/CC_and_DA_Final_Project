-- Problem 3 – Problem airports: where is Frontier worse than the other airlines at the SAME airport?
-- Comparing with other airlines at the same airport cancels out what Frontier can't control there
-- (weather, air traffic, airport congestion). What's left is Frontier's own performance.
-- Ranked by what Frontier's extra delay at each airport costs per year (A4A $100.76 per delay minute, 2024).
DECLARE usd_per_delay_min FLOAT64 DEFAULT 100.76;

WITH by_airport AS (
  SELECT
    origin,
    carrier = 'F9'                                AS is_frontier,
    ANY_VALUE(origin_city)                        AS city,
    COUNT(*)                                      AS flights,
    COUNTIF(NOT is_cancelled AND NOT is_diverted) AS operated,
    COUNTIF(is_arr_delayed_15)                    AS late_15,
    COUNTIF(is_cancelled)                         AS cancelled,
    SUM(GREATEST(arr_delay_min, 0))               AS delay_min,
    SUM(carrier_delay_min)                        AS own_fault_min
  FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`
  GROUP BY origin, is_frontier
),
months AS (
  SELECT COUNT(DISTINCT DATE_TRUNC(flight_date, MONTH)) AS n
  FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`
)
SELECT
  f.origin,
  f.city,
  f.flights                                                                AS f9_flights,
  ROUND(100 * f.late_15 / f.operated, 1)                                   AS f9_pct_late_15,
  ROUND(100 * o.late_15 / o.operated, 1)                                   AS others_pct_late_15,
  ROUND(100 * f.late_15 / f.operated - 100 * o.late_15 / o.operated, 1)    AS gap_pts,
  ROUND(100 * f.cancelled / f.flights, 2)                                  AS f9_pct_cancelled,
  ROUND(100 * o.cancelled / o.flights, 2)                                  AS others_pct_cancelled,
  ROUND(f.own_fault_min / f.operated, 1)                                   AS f9_own_fault_min_per_flight,
  ROUND(o.own_fault_min / o.operated, 1)                                   AS others_own_fault_min_per_flight,
  ROUND((f.delay_min / f.operated - o.delay_min / o.operated)
        * f.operated * 12 / months.n * usd_per_delay_min / 1e6, 2)         AS yearly_excess_delay_cost_musd
FROM by_airport f
JOIN by_airport o ON o.origin = f.origin AND NOT o.is_frontier
CROSS JOIN months
WHERE f.is_frontier AND f.flights >= 1000      -- Frontier's busy stations only
ORDER BY yearly_excess_delay_cost_musd DESC
LIMIT 15;
