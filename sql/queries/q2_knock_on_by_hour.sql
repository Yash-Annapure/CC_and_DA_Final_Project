-- Problem 2 – Knock-on chain: when in the day do Frontier's delays pile up?
-- One plane flies several legs a day; a late arrival delays its next departure (LateAircraftDelay).
-- Per scheduled departure hour: Frontier's share of flights 15+ min late vs all airlines,
-- and how much of Frontier's delay that hour is knock-on from earlier flights.
SELECT
  sched_dep_hour,
  COUNTIF(carrier = 'F9' AND NOT is_cancelled AND NOT is_diverted)              AS f9_operated,
  ROUND(100 * COUNTIF(carrier = 'F9' AND is_arr_delayed_15)
            / NULLIF(COUNTIF(carrier = 'F9' AND NOT is_cancelled AND NOT is_diverted), 0), 1)
                                                                                AS f9_pct_late_15,
  ROUND(100 * COUNTIF(is_arr_delayed_15)
            / COUNTIF(NOT is_cancelled AND NOT is_diverted), 1)                 AS all_airlines_pct_late_15,
  ROUND(100 * SUM(IF(carrier = 'F9', late_aircraft_delay_min, 0))
            / NULLIF(SUM(IF(carrier = 'F9', carrier_delay_min + late_aircraft_delay_min + nas_delay_min
                                            + weather_delay_min + security_delay_min, 0)), 0), 1)
                                                                                AS f9_pct_of_delay_knock_on
FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`
GROUP BY sched_dep_hour
ORDER BY sched_dep_hour;
