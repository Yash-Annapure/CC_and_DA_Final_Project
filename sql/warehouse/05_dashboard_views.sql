-- The team's two dashboard views (sql/03_dashboard_views.sql), rebuilt on fact_flights so that streamed flights show up.
-- Same columns: a dashboard only has to change the view name, mv_daily_... -> mv_fact_daily_...
-- BigQuery refreshes them by itself. A repeated Pub/Sub message counts here until refresh_daily_summary removes it.

-- Problems 1 + 3: delay causes and cancellations per day, airline and departure airport
CREATE MATERIALIZED VIEW IF NOT EXISTS `group-2-flight-airline-ops.Flight_Data_v1.mv_fact_daily_carrier_airport`
PARTITION BY DATE_TRUNC(flight_date, MONTH)
CLUSTER BY carrier
OPTIONS (enable_refresh = TRUE, refresh_interval_minutes = 60)
AS
SELECT
  flight_date,
  carrier,
  origin,
  origin_state,
  COUNT(*)                                      AS flights,
  COUNTIF(NOT is_cancelled AND NOT is_diverted) AS operated,
  COUNTIF(is_arr_delayed_15)                    AS late_15,
  COUNTIF(is_cancelled)                         AS cancelled,
  COUNTIF(cancellation_reason = 'Carrier')      AS cancelled_by_carrier,
  SUM(carrier_delay_min)                        AS carrier_delay_min,
  SUM(weather_delay_min)                        AS weather_delay_min,
  SUM(nas_delay_min)                            AS nas_delay_min,
  SUM(security_delay_min)                       AS security_delay_min,
  SUM(late_aircraft_delay_min)                  AS late_aircraft_delay_min,
  SUM(GREATEST(arr_delay_min, 0))               AS arr_delay_min_pos,
  SUM(taxi_out_min)                             AS taxi_out_min
FROM `group-2-flight-airline-ops.Flight_Data_v1.fact_flights`
GROUP BY flight_date, carrier, origin, origin_state;

-- Problem 2: delays per day, airline and scheduled departure hour (knock-on chain)
CREATE MATERIALIZED VIEW IF NOT EXISTS `group-2-flight-airline-ops.Flight_Data_v1.mv_fact_daily_carrier_hour`
PARTITION BY DATE_TRUNC(flight_date, MONTH)
CLUSTER BY carrier
OPTIONS (enable_refresh = TRUE, refresh_interval_minutes = 60)
AS
SELECT
  flight_date,
  carrier,
  sched_dep_hour,
  COUNT(*)                                      AS flights,
  COUNTIF(NOT is_cancelled AND NOT is_diverted) AS operated,
  COUNTIF(is_arr_delayed_15)                    AS late_15,
  SUM(late_aircraft_delay_min)                  AS late_aircraft_delay_min,
  SUM(GREATEST(arr_delay_min, 0))               AS arr_delay_min_pos
FROM `group-2-flight-airline-ops.Flight_Data_v1.fact_flights`
GROUP BY flight_date, carrier, sched_dep_hour;
