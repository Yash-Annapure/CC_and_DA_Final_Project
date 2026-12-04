-- Problem 1 – Is Frontier's lateness its own fault? A scorecard against the rest of the industry.
-- One row per metric: Frontier (its own flights only) vs the rest of the industry (the other 14 airlines
-- combined, Frontier excluded), Frontier's rank among all 15, the best airline, and what Frontier's gap
-- costs Frontier per year (gap × Frontier's own flights; this is the EXCESS cost, not Frontier's total).
--   own fault = CarrierDelay      (crew, maintenance, fuelling, boarding: the airline controls it)
--   knock-on  = LateAircraftDelay (the plane arrived late from its previous flight: see Problem 2)
-- Cost: A4A 2024 average direct cost of one minute of aircraft block time ($100.76: crew, fuel,
-- maintenance), the standard industry convention for pricing delay minutes. It is an all-airline average:
-- a low-cost airline like Frontier likely spends less per minute, so the $ figures are an upper estimate.
DECLARE usd_per_delay_min FLOAT64 DEFAULT 100.76;

WITH per_airline AS (
  SELECT
    carrier                                       AS airline,
    COUNT(*)                                      AS flights,
    COUNTIF(NOT is_cancelled AND NOT is_diverted) AS operated,
    COUNTIF(is_arr_delayed_15)                    AS late_15,
    COUNTIF(is_cancelled)                         AS cancelled,
    SUM(carrier_delay_min)                        AS own_fault_min,
    SUM(late_aircraft_delay_min)                  AS knock_on_min,
    SUM(nas_delay_min)                            AS air_traffic_min,
    SUM(weather_delay_min)                        AS weather_min
  FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`
  GROUP BY carrier
),
with_rest AS (                   -- benchmark row 'REST' = the other 14 airlines combined (Frontier excluded)
  SELECT * FROM per_airline
  UNION ALL
  SELECT 'REST', SUM(flights), SUM(operated), SUM(late_15), SUM(cancelled),
         SUM(own_fault_min), SUM(knock_on_min), SUM(air_traffic_min), SUM(weather_min)
  FROM per_airline
  WHERE airline != 'F9'
),
metrics AS (
  SELECT airline, operated, m.metric, m.is_minutes, m.value, m.base
  FROM with_rest, UNNEST([       -- base = the flights a % is taken of
    STRUCT('1. Flights 15+ min late (%)'       AS metric, FALSE AS is_minutes, 100 * late_15 / operated AS value, operated AS base),
    STRUCT('2. Flights cancelled (%)',                    FALSE, 100 * cancelled / flights, flights),
    STRUCT('3. Own-fault delay (min/flight)',             TRUE,  own_fault_min / operated,  operated),
    STRUCT('4. Knock-on delay (min/flight)',              TRUE,  knock_on_min / operated,   operated),
    STRUCT('5. Air-traffic delay (min/flight)',           TRUE,  air_traffic_min / operated, operated),
    STRUCT('6. Weather delay (min/flight)',               TRUE,  weather_min / operated,    operated)
  ]) AS m
),
ranked AS (                      -- lower is better for every metric
  SELECT *,
    RANK()      OVER (PARTITION BY metric ORDER BY value DESC) AS rank_worst_first,
    COUNT(*)    OVER (PARTITION BY metric)                     AS airlines,
    FIRST_VALUE(airline) OVER (PARTITION BY metric ORDER BY value) AS best_airline,
    MIN(value)  OVER (PARTITION BY metric)                     AS best_value
  FROM metrics
  WHERE airline != 'REST'
),
months AS (
  SELECT COUNT(DISTINCT DATE_TRUNC(flight_date, MONTH)) AS n
  FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`
),
frontier AS (                    -- Frontier's gap to the rest of the industry, per year, on Frontier's own flights
  SELECT
    f.*,
    r.value                                                                  AS rest_value,
    (f.value - r.value) * f.operated * 12 / months.n * usd_per_delay_min / 1e6 AS gap_cost_musd,
    (f.value - r.value) / 100 * f.base * 12 / months.n                       AS gap_flights
  FROM ranked f
  JOIN metrics r ON r.metric = f.metric AND r.airline = 'REST'
  CROSS JOIN months
  WHERE f.airline = 'F9'
)
SELECT
  metric,
  ROUND(value, 1)                                          AS frontier,
  ROUND(rest_value, 1)                                     AS rest_of_industry,
  ROUND(value - rest_value, 1)                             AS frontier_vs_rest,
  FORMAT('%d of %d', rank_worst_first, airlines)           AS frontier_rank_1_is_worst,
  best_airline,
  ROUND(best_value, 1)                                     AS best_value,
  -- Minute rows: $ cost of the gap. % rows: extra late flights / cancellations per year vs the rest's rate
  -- (no $ there: late-flight cost is already in the minute rows; there is no reliable cost per cancellation).
  IF(is_minutes,
     FORMAT('%s $%.1fM', IF(gap_cost_musd >= 0, 'costs', 'saves'), ABS(gap_cost_musd)),
     FORMAT('%s%\'d %s', IF(gap_flights >= 0, '+', '-'), CAST(ROUND(ABS(gap_flights)) AS INT64),
            IF(STARTS_WITH(metric, '1.'), 'late flights', 'cancellations')))
                                                           AS yearly_impact_for_frontier
FROM frontier
ORDER BY metric;
