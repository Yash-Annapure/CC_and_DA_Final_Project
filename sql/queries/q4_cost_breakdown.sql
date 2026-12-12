-- Problem 1 deep-dive – What does Frontier's extra delay actually cost, cost line by cost line?
-- Frontier's extra delay minutes per year vs the rest of the industry (other 14 airlines), by delay cause,
-- priced with the A4A 2024 cost of one aircraft-minute split into its cost lines:
--   crew $35.23 · fuel $33.06 · maintenance $18.30 · aircraft ownership $10.19 · other $3.98  (= $100.76)
-- Source: Airlines for America, "U.S. Passenger Carrier Delay Costs" (2024, from DOT Form 41).
-- All-airline averages: a low-cost airline like Frontier likely pays less per minute (upper estimate).
-- Negative = Frontier is better than the rest of the industry (saves money).
WITH rates AS (
  SELECT 35.23 AS crew, 33.06 AS fuel, 18.30 AS maintenance, 10.19 AS ownership, 3.98 AS other
),
per_group AS (
  SELECT
    carrier = 'F9'                                AS is_f9,
    COUNTIF(NOT is_cancelled AND NOT is_diverted) AS operated,
    SUM(carrier_delay_min)                        AS own_fault,
    SUM(late_aircraft_delay_min)                  AS knock_on,
    SUM(nas_delay_min)                            AS air_traffic,
    SUM(weather_delay_min)                        AS weather,
    SUM(security_delay_min)                       AS security
  FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`
  GROUP BY is_f9
),
yearly AS (
  SELECT 365 / COUNT(DISTINCT flight_date) AS factor
  FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`
),
extra AS (                       -- Frontier's extra delay minutes per year, by cause
  SELECT c.cause, (c.f9_per_flight - c.rest_per_flight) * f.operated * y.factor AS extra_min
  FROM per_group f, per_group r, yearly y,
  UNNEST([
    STRUCT('1. Own fault (ground ops)' AS cause, f.own_fault / f.operated AS f9_per_flight, r.own_fault / r.operated AS rest_per_flight),
    STRUCT('2. Knock-on (schedule)',             f.knock_on / f.operated,    r.knock_on / r.operated),
    STRUCT('3. Air traffic',                     f.air_traffic / f.operated, r.air_traffic / r.operated),
    STRUCT('4. Weather',                         f.weather / f.operated,     r.weather / r.operated),
    STRUCT('5. Security',                        f.security / f.operated,    r.security / r.operated)
  ]) AS c
  WHERE f.is_f9 AND NOT r.is_f9
),
with_total AS (
  SELECT * FROM extra
  UNION ALL
  SELECT '6. TOTAL', SUM(extra_min) FROM extra
)
SELECT
  cause,
  ROUND(extra_min / 1e6, 2)                    AS extra_million_minutes_per_year,
  ROUND(extra_min * rates.crew        / 1e6, 1) AS crew_musd,
  ROUND(extra_min * rates.fuel        / 1e6, 1) AS fuel_musd,
  ROUND(extra_min * rates.maintenance / 1e6, 1) AS maintenance_musd,
  ROUND(extra_min * rates.ownership   / 1e6, 1) AS aircraft_ownership_musd,
  ROUND(extra_min * rates.other       / 1e6, 1) AS other_musd,
  ROUND(extra_min * (rates.crew + rates.fuel + rates.maintenance + rates.ownership + rates.other) / 1e6, 1)
                                                AS total_musd
FROM with_total, rates
ORDER BY cause;
