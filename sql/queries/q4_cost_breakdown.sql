-- Q4 – What does Frontier's extra delay cost, line by line, at FRONTIER'S OWN costs?
--
-- Result 1 – Frontier's own cost of one aircraft-minute (gate to gate), US domestic, Jan 2024 – Mar 2026:
--   pilots, maintenance, aircraft leases: what Frontier reports to the US DOT (Form 41, Schedule P-5.2)
--   fuel cost and gallons:                BTS Fuel Cost and Consumption (monthly)
--   divided by Frontier's gate-to-gate minutes in our flight data over the same period.
-- Result 2 – Frontier's extra delay minutes per year vs the rest of the industry, by cause, priced at those costs.
--
-- Not included: flight attendants and overheads (not in Schedule P-5.2), so totals are conservative.
-- Fuel assumes a delayed minute burns like an average gate-to-gate minute (industry convention; time held at
-- the gate burns less, so fuel is an upper bound). Security delay is left out (its gap is negligible).

CREATE TEMP TABLE rate AS
WITH block AS (                  -- Frontier's gate-to-gate minutes, same period as the cost data
  SELECT SUM(ActualElapsedTime) AS minutes
  FROM `group-2-flight-airline-ops.Flight_Data_v1.Raw_data_v1`
  WHERE Reporting_Airline = 'F9' AND Cancelled = 0 AND Diverted = 0
    AND FlightDate BETWEEN '2024-01-01' AND '2026-03-31'
),
p52 AS (                         -- amounts in $ thousands; REGION 'D' = US domestic
  SELECT
    SUM(IFNULL(PILOT_FLY_OPS, 0) + IFNULL(BENEFITS_FLY_OPS, 0) + IFNULL(PAY_TAX_FLY_OPS, 0)) * 1000 AS pilots_usd,
    SUM(IFNULL(TOT_DIR_MAINT, 0) + IFNULL(AP_MT_BURDEN, 0)) * 1000                             AS maintenance_usd,
    SUM(IFNULL(RENTAL_FLY_OPS, 0) + IFNULL(AIRFRAME_DEP, 0) + IFNULL(ENGINE_DEP, 0)) * 1000     AS aircraft_usd
  FROM `group-2-flight-airline-ops.Flight_Data_v1.p52_operating_costs`
  WHERE UNIQUE_CARRIER = 'F9' AND REGION = 'D' AND YEAR * 10 + QUARTER BETWEEN 20241 AND 20261
),
fuel AS (                        -- thousands of gallons and $ thousands, US domestic
  SELECT SUM(dom_gallons_k) * 1000 AS gallons, SUM(dom_cost_k_usd) * 1000 AS fuel_usd
  FROM `group-2-flight-airline-ops.Flight_Data_v1.frontier_fuel_monthly`
  WHERE year * 100 + month BETWEEN 202401 AND 202603
)
SELECT
  fuel.gallons         / block.minutes AS gallons,
  fuel.fuel_usd        / block.minutes AS fuel,
  p52.pilots_usd       / block.minutes AS pilots,
  p52.maintenance_usd  / block.minutes AS maintenance,
  p52.aircraft_usd     / block.minutes AS aircraft
FROM block, p52, fuel;

-- Result 1: Frontier's cost of one aircraft-minute, vs the industry average
SELECT
  ROUND(fuel, 2)                                       AS fuel_usd_per_min,
  ROUND(gallons, 1)                                    AS fuel_gallons_per_min,
  ROUND(pilots, 2)                                     AS pilots_usd_per_min,
  ROUND(maintenance, 2)                                AS maintenance_usd_per_min,
  ROUND(aircraft, 2)                                   AS aircraft_leases_usd_per_min,
  ROUND(fuel + pilots + maintenance + aircraft, 2)     AS frontier_total_usd_per_min,
  100.76                                               AS industry_avg_usd_per_min   -- A4A 2024, incl. flight attendants and overheads
FROM rate;

-- Result 2: what Frontier's extra delay costs per year, by cause and cost line
WITH per_group AS (
  SELECT
    carrier = 'F9'                                AS is_f9,
    COUNTIF(NOT is_cancelled AND NOT is_diverted) AS operated,
    SUM(late_aircraft_delay_min)                  AS knock_on,
    SUM(nas_delay_min)                            AS air_traffic,
    SUM(carrier_delay_min)                        AS own_fault,
    SUM(weather_delay_min)                        AS weather
  FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`
  GROUP BY is_f9
),
yearly AS (
  SELECT 365 / COUNT(DISTINCT flight_date) AS factor
  FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`
),
extra AS (                       -- Frontier's extra delay minutes per year vs the rest of the industry
  SELECT c.cause, (c.f9_per_flight - c.rest_per_flight) * f.operated * y.factor AS extra_min
  FROM per_group f, per_group r, yearly y,
  UNNEST([
    STRUCT('1. Knock-on (schedule)' AS cause, f.knock_on / f.operated AS f9_per_flight, r.knock_on / r.operated AS rest_per_flight),
    STRUCT('2. Air traffic',                  f.air_traffic / f.operated, r.air_traffic / r.operated),
    STRUCT('3. Own fault (ground ops)',       f.own_fault / f.operated,   r.own_fault / r.operated),
    STRUCT('4. Weather',                      f.weather / f.operated,     r.weather / r.operated)
  ]) AS c
  WHERE f.is_f9 AND NOT r.is_f9
),
with_total AS (
  SELECT * FROM extra
  UNION ALL
  SELECT '5. Total', SUM(extra_min) FROM extra
)
SELECT
  cause                                                                          AS delay_cause,
  ROUND(extra_min / 1e6, 2)                                                      AS extra_delay_million_min_per_year,
  ROUND(extra_min * r.gallons / 1e6, 1)                                          AS extra_fuel_million_gallons_per_year,
  ROUND(extra_min * r.fuel / 1e6, 1)                                             AS fuel_usd_m,
  ROUND(extra_min * r.pilots / 1e6, 1)                                           AS pilots_usd_m,
  ROUND(extra_min * r.maintenance / 1e6, 1)                                      AS maintenance_usd_m,
  ROUND(extra_min * r.aircraft / 1e6, 1)                                         AS aircraft_leases_usd_m,
  ROUND(extra_min * (r.fuel + r.pilots + r.maintenance + r.aircraft) / 1e6, 1)   AS total_usd_m
FROM with_total, rate r
ORDER BY delay_cause;
