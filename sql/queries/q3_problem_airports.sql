-- Problem 3 – Problem airports: where do Frontier's delays and cancellations happen most?
-- Frontier's departure airports ranked by total arrival-delay hours (busy stations only: 1,000+ flights).
-- Also shows the cancellation rate and how much of the delay there is Frontier's own fault.
SELECT
  origin,
  ANY_VALUE(origin_city)                                                        AS city,
  COUNT(*)                                                                      AS flights,
  ROUND(SUM(GREATEST(arr_delay_min, 0)) / 60)                                   AS delay_hours,
  ROUND(100 * COUNTIF(is_arr_delayed_15)
            / NULLIF(COUNTIF(NOT is_cancelled AND NOT is_diverted), 0), 1)      AS pct_late_15,
  COUNTIF(is_cancelled)                                                         AS cancelled,
  ROUND(100 * COUNTIF(is_cancelled) / COUNT(*), 2)                              AS pct_cancelled,
  ROUND(100 * SUM(carrier_delay_min)
            / NULLIF(SUM(carrier_delay_min + late_aircraft_delay_min + nas_delay_min
                         + weather_delay_min + security_delay_min), 0), 1)      AS pct_of_delay_own_fault
FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`
WHERE carrier = 'F9'
GROUP BY origin
HAVING flights >= 1000
ORDER BY delay_hours DESC
LIMIT 15;
