-- Dashboard layer: two small pre-aggregated views on Clean_data_v1 for Looker Studio.
-- BigQuery refreshes them automatically (incrementally) whenever Clean_data_v1 gets new rows,
-- so the dashboard picks up automated loads, and each chart reads MBs instead of ~1 GB.
-- If Clean_data_v1 is ever rebuilt (CREATE OR REPLACE), drop these two views and run this file again.

-- Problems 1 + 3: delay causes and cancellations per day, airline and departure airport
CREATE MATERIALIZED VIEW IF NOT EXISTS `group-2-flight-airline-ops.Flight_Data_v1.mv_daily_carrier_airport`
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
FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`
GROUP BY flight_date, carrier, origin, origin_state;

-- Problem 2: delays per day, airline and scheduled departure hour (knock-on chain)
CREATE MATERIALIZED VIEW IF NOT EXISTS `group-2-flight-airline-ops.Flight_Data_v1.mv_daily_carrier_hour`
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
FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`
GROUP BY flight_date, carrier, sched_dep_hour;
