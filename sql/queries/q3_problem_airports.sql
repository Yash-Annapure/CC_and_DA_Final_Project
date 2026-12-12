-- Problem 3 – WHERE does Frontier lose money, and WHICH fix does each airport need?
-- Frontier vs the other airlines at the SAME airport (same weather, same air traffic control, same congestion).
-- Frontier's extra delay there is split by cause into the fix it points to:
--   schedule (knock-on: too little slack in aircraft rotations)  → add turn buffer on rotations through this airport
--   ground ops (own fault: crew, maintenance, boarding, fuelling) → review the station's turn process / ground handler
--   airport (air traffic, weather, security)                      → retime flights away from the airport's peaks
-- Money = extra minutes per flight × Frontier's flights per year × $100.76 (A4A 2024 cost of one aircraft-minute).
DECLARE usd_per_delay_min FLOAT64 DEFAULT 100.76;

WITH by_airport AS (
  SELECT
    origin,
    carrier = 'F9'                                                   AS is_f9,
    ANY_VALUE(origin_city)                                           AS city,
    COUNT(*)                                                         AS flights,
    COUNTIF(NOT is_cancelled AND NOT is_diverted)                    AS operated,
    COUNTIF(cancellation_reason = 'Carrier')                         AS carrier_cancels,
    SUM(late_aircraft_delay_min)                                     AS knock_on_min,
    SUM(carrier_delay_min)                                           AS own_fault_min,
    SUM(nas_delay_min + weather_delay_min + security_delay_min)      AS airport_min
  FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`
  GROUP BY origin, is_f9
),
yearly AS (
  SELECT 365 / COUNT(DISTINCT flight_date) AS factor
  FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`
),
gap AS (
  SELECT
    f.origin,
    f.city,
    f.flights * y.factor                                                                 AS f9_flights_yr,
    (f.knock_on_min  / f.operated - o.knock_on_min  / o.operated) * f.operated * y.factor
      * usd_per_delay_min / 1e6                                                          AS schedule_musd,
    (f.own_fault_min / f.operated - o.own_fault_min / o.operated) * f.operated * y.factor
      * usd_per_delay_min / 1e6                                                          AS ground_ops_musd,
    (f.airport_min   / f.operated - o.airport_min   / o.operated) * f.operated * y.factor
      * usd_per_delay_min / 1e6                                                          AS airport_musd,
    (f.carrier_cancels / f.flights - o.carrier_cancels / o.flights) * f.flights * y.factor AS extra_carrier_cancels_yr
  FROM by_airport f
  JOIN by_airport o ON o.origin = f.origin AND NOT o.is_f9
  CROSS JOIN yearly y
  WHERE f.is_f9 AND f.flights >= 1000            -- Frontier's busy stations only
)
SELECT
  origin,
  city,
  ROUND(f9_flights_yr)                                       AS f9_flights_per_year,
  ROUND(schedule_musd + ground_ops_musd + airport_musd, 1)   AS excess_cost_musd,
  ROUND(schedule_musd, 1)                                    AS schedule_knock_on_musd,
  ROUND(ground_ops_musd, 1)                                  AS ground_ops_own_fault_musd,
  ROUND(airport_musd, 1)                                     AS airport_atc_weather_musd,
  ROUND(extra_carrier_cancels_yr)                            AS extra_carrier_cancellations_per_year,
  -- Knock-on (schedule) dominates at every station, so the station-specific decision is where a ground-ops
  -- review pays most: rank among ALL of Frontier's busy stations by extra own-fault cost (1 = review first).
  FORMAT('%d of %d', RANK() OVER (ORDER BY ground_ops_musd DESC), COUNT(*) OVER ())
                                                             AS ground_ops_review_rank
FROM gap
ORDER BY excess_cost_musd DESC
LIMIT 15;
