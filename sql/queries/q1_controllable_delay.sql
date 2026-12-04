-- Problem 1 – Controllable delay: how much of Frontier's delay is its own fault?
-- Delay minutes per operated flight, split by BTS cause, for every airline (F9 = Frontier).
--   own fault  = CarrierDelay      (crew, maintenance, fuelling, boarding: the airline controls it)
--   knock-on   = LateAircraftDelay (the plane arrived late from its previous flight: see Problem 2)
--   air traffic / weather / security = outside the airline's control
WITH per_airline AS (
  SELECT
    carrier,
    COUNTIF(NOT is_cancelled AND NOT is_diverted) AS operated,
    COUNTIF(is_arr_delayed_15)                    AS late_15,
    SUM(carrier_delay_min)                        AS own_fault_min,
    SUM(late_aircraft_delay_min)                  AS knock_on_min,
    SUM(nas_delay_min)                            AS air_traffic_min,
    SUM(weather_delay_min)                        AS weather_min,
    SUM(security_delay_min)                       AS security_min
  FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`
  GROUP BY carrier
)
SELECT
  carrier,
  operated                                              AS operated_flights,
  ROUND(100 * late_15 / operated, 1)                    AS pct_late_15,
  ROUND(own_fault_min   / operated, 1)                  AS own_fault_min_per_flight,
  ROUND(knock_on_min    / operated, 1)                  AS knock_on_min_per_flight,
  ROUND(air_traffic_min / operated, 1)                  AS air_traffic_min_per_flight,
  ROUND(weather_min     / operated, 1)                  AS weather_min_per_flight,
  ROUND(100 * own_fault_min / (own_fault_min + knock_on_min + air_traffic_min + weather_min + security_min), 1)
                                                        AS pct_of_delay_own_fault,
  ROUND(100 * knock_on_min  / (own_fault_min + knock_on_min + air_traffic_min + weather_min + security_min), 1)
                                                        AS pct_of_delay_knock_on
FROM per_airline
ORDER BY pct_late_15 DESC;
