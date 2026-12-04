-- Dashboard scorecard: a Looker Studio CUSTOM QUERY data source (see automation/README.md, section 2g).
-- Same logic as sql/queries/q1_controllable_delay.sql, with two differences:
--   * it reads the small summary view (MBs per refresh instead of ~0.8 GB), and
--   * it follows the dashboard's date range control (@DS_START_DATE / @DS_END_DATE, 'YYYYMMDD' strings
--     that Looker fills in when "Enable date range parameters" is ticked).
-- Looker custom queries must be one SELECT (no DECLARE), so the $ per minute is a literal in `params`.
WITH params AS (
  SELECT
    PARSE_DATE('%Y%m%d', @DS_START_DATE) AS start_date,
    PARSE_DATE('%Y%m%d', @DS_END_DATE)   AS end_date,
    100.76                               AS usd_per_delay_min   -- A4A 2024 cost of one aircraft-minute
),
in_range AS (
  SELECT v.*
  FROM `group-2-flight-airline-ops.Flight_Data_v1.mv_daily_carrier_airport` v, params p
  WHERE v.flight_date BETWEEN p.start_date AND p.end_date
),
per_airline AS (
  SELECT
    carrier                       AS airline,
    SUM(flights)                  AS flights,
    SUM(operated)                 AS operated,
    SUM(late_15)                  AS late_15,
    SUM(cancelled)                AS cancelled,
    SUM(carrier_delay_min)        AS own_fault_min,
    SUM(late_aircraft_delay_min)  AS knock_on_min,
    SUM(nas_delay_min)            AS air_traffic_min,
    SUM(weather_delay_min)        AS weather_min
  FROM in_range
  GROUP BY carrier
),
with_rest AS (                   -- 'REST' = the other 14 airlines combined (Frontier excluded)
  SELECT * FROM per_airline
  UNION ALL
  SELECT 'REST', SUM(flights), SUM(operated), SUM(late_15), SUM(cancelled),
         SUM(own_fault_min), SUM(knock_on_min), SUM(air_traffic_min), SUM(weather_min)
  FROM per_airline
  WHERE airline != 'F9'
),
metrics AS (
  SELECT airline, operated, m.metric, m.is_minutes, m.value, m.base
  FROM with_rest, UNNEST([       -- base = the flights a % is taken of; SAFE_DIVIDE: short date ranges can have 0
    STRUCT('1. Flights 15+ min late (%)'       AS metric, FALSE AS is_minutes, 100 * SAFE_DIVIDE(late_15, operated) AS value, operated AS base),
    STRUCT('2. Flights cancelled (%)',                    FALSE, 100 * SAFE_DIVIDE(cancelled, flights), flights),
    STRUCT('3. Own-fault delay (min/flight)',             TRUE,  SAFE_DIVIDE(own_fault_min, operated),   operated),
    STRUCT('4. Knock-on delay (min/flight)',              TRUE,  SAFE_DIVIDE(knock_on_min, operated),    operated),
    STRUCT('5. Air-traffic delay (min/flight)',           TRUE,  SAFE_DIVIDE(air_traffic_min, operated), operated),
    STRUCT('6. Weather delay (min/flight)',               TRUE,  SAFE_DIVIDE(weather_min, operated),     operated)
  ]) AS m
),
ranked AS (                      -- lower is better for every metric
  SELECT *,
    RANK()   OVER (PARTITION BY metric ORDER BY value DESC) AS rank_worst_first,
    COUNT(*) OVER (PARTITION BY metric)                     AS airlines
  FROM metrics
  WHERE airline != 'REST'
),
days AS (                        -- per year = per day in the selected range × 365
  SELECT COUNT(DISTINCT flight_date) AS n FROM in_range
),
frontier AS (
  SELECT
    f.*,
    r.value                                                                    AS rest_value,
    (f.value - r.value) * f.operated * SAFE_DIVIDE(365, days.n) * p.usd_per_delay_min / 1e6 AS gap_cost_musd,
    (f.value - r.value) / 100 * f.base * SAFE_DIVIDE(365, days.n)                          AS gap_flights
  FROM ranked f
  JOIN metrics r ON r.metric = f.metric AND r.airline = 'REST'
  CROSS JOIN days
  CROSS JOIN params p
  WHERE f.airline = 'F9'
)
SELECT
  metric,
  ROUND(value, 1)                                          AS frontier,
  ROUND(rest_value, 1)                                     AS rest_of_industry,
  ROUND(value - rest_value, 1)                             AS frontier_vs_rest,
  FORMAT('%d of %d', rank_worst_first, airlines)           AS frontier_rank_1_is_worst,
  IF(is_minutes,
     FORMAT('%s $%.1fM', IF(gap_cost_musd >= 0, 'costs', 'saves'), ABS(gap_cost_musd)),
     FORMAT('%s%\'d %s', IF(gap_flights >= 0, '+', '-'), CAST(ROUND(ABS(gap_flights)) AS INT64),
            IF(STARTS_WITH(metric, '1.'), 'late flights', 'cancellations')))
                                                           AS yearly_impact_for_frontier
FROM frontier
ORDER BY metric
