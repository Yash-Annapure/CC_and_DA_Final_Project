-- Small tables behind the Streamlit dashboard, in their own dataset: Flight_Dashboard_v2.
-- Same logic as Anushka's Flight_Dashboard tables (4 Dec), with two changes: they read fact_flights, so streamed
-- flights are included, and procedures keep them current. The old dataset is left exactly as it is.
-- They store COUNTS and SUMS, so any filter can add them up and then divide. Exception: dash_carrier_profile.
-- Run 01_fact_flights.sql and 03_reference_tables.sql first.
--
--   refresh_dashboard_days(start)     dash_daily, dash_hourly            from `start` on, every day
--   refresh_dashboard_history()       taxi baseline, chains, profile     reads all history: once a month
--   refresh_dashboard(start)          what the daily job calls           runs the second one on the 1st of the month
CREATE SCHEMA IF NOT EXISTS `group-2-flight-airline-ops.Flight_Dashboard_v2`
  OPTIONS (location = 'us-central1', description = 'Small tables for the Streamlit dashboard, refreshed from fact_flights');

CREATE TABLE IF NOT EXISTS `group-2-flight-airline-ops.Flight_Dashboard_v2.dash_daily` (
  flight_date DATE, carrier STRING, airline STRING, carrier_type STRING, origin STRING, origin_state STRING,
  flights INT64, operated INT64, late_15 INT64, delayed_3h INT64,
  cancelled INT64, cancelled_weather INT64, cancelled_carrier INT64, cancelled_nas INT64, diverted INT64,
  carrier_delay_min FLOAT64, late_aircraft_delay_min FLOAT64, nas_delay_min FLOAT64, weather_delay_min FLOAT64,
  security_delay_min FLOAT64, arr_delay_min_pos FLOAT64,
  taxi_departures INT64,
  taxi_queue_min FLOAT64                 -- taxi-out minutes beyond the airport's "empty runway" time
)
PARTITION BY DATE_TRUNC(flight_date, MONTH) CLUSTER BY carrier, origin;

CREATE TABLE IF NOT EXISTS `group-2-flight-airline-ops.Flight_Dashboard_v2.dash_hourly` (
  flight_date DATE, carrier STRING, airline STRING, sched_dep_hour INT64,
  operated INT64, dep_late_15 INT64, late_15 INT64, late_aircraft_delay_min FLOAT64, total_delay_min FLOAT64
)
PARTITION BY DATE_TRUNC(flight_date, MONTH) CLUSTER BY carrier;

-- ------------------------------------------------------------ every day: replace the days from start_date on
CREATE OR REPLACE PROCEDURE `group-2-flight-airline-ops.Flight_Dashboard_v2.refresh_dashboard_days`(start_date DATE)
BEGIN
  -- A repeated Pub/Sub message must not count twice, even before refresh_daily_summary has removed it.
  CREATE TEMP TABLE new_days AS
  SELECT *
  FROM `group-2-flight-airline-ops.Flight_Data_v1.fact_flights`
  WHERE flight_date >= start_date
  QUALIFY ROW_NUMBER() OVER (
    PARTITION BY flight_date, carrier, flight_number, origin, dest, sched_dep_time ORDER BY ingested_at) = 1;

  -- ON FALSE: delete the old rows of these days and insert the new ones, in one step. A reader never sees half of it.
  MERGE `group-2-flight-airline-ops.Flight_Dashboard_v2.dash_daily` T
  USING (
    SELECT
      f.flight_date, f.carrier, CONCAT(f.carrier, ' ', a.airline_name) AS airline, a.airline_type AS carrier_type,
      f.origin, f.origin_state,
      COUNT(*)                                                   AS flights,
      COUNTIF(NOT f.is_cancelled AND NOT f.is_diverted)          AS operated,
      COUNTIF(f.is_arr_delayed_15)                               AS late_15,
      COUNTIF(f.arr_delay_min >= 180)                            AS delayed_3h,
      COUNTIF(f.is_cancelled)                                    AS cancelled,
      COUNTIF(f.cancellation_reason = 'Weather')                 AS cancelled_weather,
      COUNTIF(f.cancellation_reason = 'Carrier')                 AS cancelled_carrier,
      COUNTIF(f.cancellation_reason = 'National Air System')     AS cancelled_nas,
      COUNTIF(f.is_diverted)                                     AS diverted,
      SUM(f.carrier_delay_min)                                   AS carrier_delay_min,
      SUM(f.late_aircraft_delay_min)                             AS late_aircraft_delay_min,
      SUM(f.nas_delay_min)                                       AS nas_delay_min,
      SUM(f.weather_delay_min)                                   AS weather_delay_min,
      SUM(f.security_delay_min)                                  AS security_delay_min,
      SUM(GREATEST(f.arr_delay_min, 0))                          AS arr_delay_min_pos,
      COUNTIF(NOT f.is_cancelled AND f.taxi_out_min IS NOT NULL) AS taxi_departures,
      SUM(IF(f.is_cancelled, NULL, GREATEST(f.taxi_out_min - b.unimpeded_taxi_min, 0))) AS taxi_queue_min
    FROM new_days f
    JOIN `group-2-flight-airline-ops.Flight_Data_v1.dim_airline` a USING (carrier)
    LEFT JOIN `group-2-flight-airline-ops.Flight_Dashboard_v2.taxi_baseline` b USING (origin)
    GROUP BY flight_date, carrier, airline, carrier_type, origin, origin_state
  ) S
  ON FALSE
  WHEN NOT MATCHED BY SOURCE AND T.flight_date >= start_date THEN DELETE
  WHEN NOT MATCHED THEN INSERT ROW;

  MERGE `group-2-flight-airline-ops.Flight_Dashboard_v2.dash_hourly` T
  USING (
    SELECT
      f.flight_date, f.carrier, CONCAT(f.carrier, ' ', a.airline_name) AS airline, f.sched_dep_hour,
      COUNT(*)                                   AS operated,
      COUNTIF(f.dep_delay_min >= 15)             AS dep_late_15,
      COUNTIF(f.is_arr_delayed_15)               AS late_15,
      SUM(f.late_aircraft_delay_min)             AS late_aircraft_delay_min,
      SUM(f.carrier_delay_min + f.late_aircraft_delay_min + f.nas_delay_min
          + f.weather_delay_min + f.security_delay_min) AS total_delay_min
    FROM new_days f
    JOIN `group-2-flight-airline-ops.Flight_Data_v1.dim_airline` a USING (carrier)
    WHERE NOT f.is_cancelled AND NOT f.is_diverted
    GROUP BY flight_date, carrier, airline, sched_dep_hour
  ) S
  ON FALSE
  WHEN NOT MATCHED BY SOURCE AND T.flight_date >= start_date THEN DELETE
  WHEN NOT MATCHED THEN INSERT ROW;

  DROP TABLE new_days;
END;

-- ------------------------------------------------------------ once a month: tables that describe the whole history
CREATE OR REPLACE PROCEDURE `group-2-flight-airline-ops.Flight_Dashboard_v2.refresh_dashboard_history`()
BEGIN
  -- "Empty runway" taxi time per airport = the fastest 10%. Exact (not APPROX_QUANTILES) and from the loaded history only:
  -- times are whole minutes, so one new day could otherwise move an airport by a minute and change two years of results.
  -- An airport that first appears in the stream has no baseline, so its taxi_queue_min stays empty.
  CREATE OR REPLACE TABLE `group-2-flight-airline-ops.Flight_Dashboard_v2.taxi_baseline` AS
  SELECT DISTINCT origin, PERCENTILE_DISC(taxi_out_min, 0.1) OVER (PARTITION BY origin) AS unimpeded_taxi_min
  FROM `group-2-flight-airline-ops.Flight_Data_v1.fact_flights`
  WHERE ingest_source = 'batch' AND NOT is_cancelled AND taxi_out_min IS NOT NULL;

  -- Follow each aircraft through its day
  CREATE TEMP TABLE seq AS
  WITH legs AS (
    SELECT carrier, tail_number, flight_date, flight_number, origin, dest, dep_delay_min, arr_delay_min,
           DIV(sched_dep_time, 100) * 60 + MOD(sched_dep_time, 100) AS dep_min,
           DIV(sched_arr_time, 100) * 60 + MOD(sched_arr_time, 100) AS arr_min
    FROM `group-2-flight-airline-ops.Flight_Data_v1.fact_flights`
    WHERE NOT is_cancelled AND NOT is_diverted AND tail_number IS NOT NULL AND dep_delay_min IS NOT NULL
  )
  SELECT legs.*, CONCAT(carrier, ' ', a.airline_name) AS airline,
         LAG(arr_delay_min)         OVER w AS prev_arr_delay,
         dep_min - LAG(arr_min)     OVER w AS sched_turn_min,
         origin = LAG(dest)         OVER w AS same_airport,
         ROW_NUMBER()               OVER w AS leg_no,
         FIRST_VALUE(dep_delay_min) OVER w AS first_leg_dep_delay
  FROM legs JOIN `group-2-flight-airline-ops.Flight_Data_v1.dim_airline` a USING (carrier)
  WINDOW w AS (PARTITION BY tail_number, flight_date ORDER BY dep_min, flight_number);

  -- A late plane stays late
  CREATE OR REPLACE TABLE `group-2-flight-airline-ops.Flight_Dashboard_v2.dash_chain_contagion` AS
  SELECT
    carrier, airline,
    CASE WHEN prev_arr_delay < 15  THEN '1. on time'
         WHEN prev_arr_delay < 30  THEN '2. 15-29 min late'
         WHEN prev_arr_delay < 60  THEN '3. 30-59 min late'
         WHEN prev_arr_delay < 120 THEN '4. 60-119 min late'
         ELSE                           '5. 120+ min late' END AS previous_leg_arrived,
    COUNT(*)                            AS legs,
    COUNTIF(dep_delay_min >= 15)        AS next_departs_late,
    SUM(GREATEST(prev_arr_delay, 0))    AS inbound_delay_min,
    SUM(GREATEST(dep_delay_min, 0))     AS next_departure_delay_min
  FROM seq
  WHERE same_airport AND sched_turn_min BETWEEN 15 AND 300
  GROUP BY carrier, airline, previous_leg_arrived;

  -- The ground time that breaks the chain
  CREATE OR REPLACE TABLE `group-2-flight-airline-ops.Flight_Dashboard_v2.dash_chain_buffer` AS
  SELECT
    carrier, airline,
    CASE WHEN sched_turn_min < 30  THEN '1. under 30 min'
         WHEN sched_turn_min < 45  THEN '2. 30-44 min'
         WHEN sched_turn_min < 60  THEN '3. 45-59 min'
         WHEN sched_turn_min < 90  THEN '4. 60-89 min'
         WHEN sched_turn_min < 150 THEN '5. 90-149 min'
         ELSE                           '6. 150+ min' END       AS scheduled_ground_time,
    COUNT(*)                                                    AS late_inbound_legs,
    COUNTIF(dep_delay_min >= 15)                                AS next_departs_late,
    SUM(LEAST(GREATEST(dep_delay_min, 0) / prev_arr_delay, 1))  AS share_passed_on_sum
  FROM seq
  WHERE same_airport AND sched_turn_min BETWEEN 15 AND 300 AND prev_arr_delay >= 15
  GROUP BY carrier, airline, scheduled_ground_time;

  -- The first flight decides the day
  CREATE OR REPLACE TABLE `group-2-flight-airline-ops.Flight_Dashboard_v2.dash_chain_morning` AS
  SELECT
    carrier, airline,
    IF(first_leg_dep_delay >= 15, 'First flight left late', 'First flight on time') AS morning,
    LEAST(leg_no, 7)                    AS leg_of_day,     -- 7 = 7th flight or later
    COUNT(*)                            AS legs,
    COUNTIF(dep_delay_min >= 15)        AS departs_late
  FROM seq
  GROUP BY carrier, airline, morning, leg_of_day;

  -- One row per airline
  CREATE OR REPLACE TABLE `group-2-flight-airline-ops.Flight_Dashboard_v2.dash_carrier_profile` AS
  WITH chain AS (
    SELECT carrier,
           ROUND(100 * COUNTIF(prev_arr_delay >= 15) / COUNT(*), 1)                 AS late_inbound_pct,
           ROUND(100 * COUNTIF(prev_arr_delay >= 15 AND dep_delay_min >= 15)
                 / NULLIF(COUNTIF(prev_arr_delay >= 15), 0), 1)                     AS late_inbound_passed_on_pct,
           APPROX_QUANTILES(sched_turn_min, 100)[OFFSET(50)]                        AS median_sched_turn_min,
           ROUND(100 * COUNTIF(sched_turn_min < 45) / COUNT(*), 1)                  AS turns_under_45_min_pct
    FROM seq
    WHERE same_airport AND sched_turn_min BETWEEN 15 AND 300
    GROUP BY carrier
  ),
  util AS (
    SELECT carrier,
           ROUND(COUNT(*) / COUNT(DISTINCT FORMAT('%s|%t', tail_number, flight_date)), 2) AS legs_per_aircraft_day
    FROM seq GROUP BY carrier
  ),
  ops AS (
    SELECT carrier,
           COUNT(*)                                                                  AS scheduled_flights,
           ROUND(100 * COUNTIF(is_arr_delayed_15)
                 / COUNTIF(NOT is_cancelled AND NOT is_diverted), 1)                 AS late_arrival_pct,
           ROUND(AVG(carrier_delay_min + late_aircraft_delay_min), 1)                AS controllable_min_per_flight,
           ROUND(AVG(late_aircraft_delay_min), 1)                                    AS late_aircraft_min_per_flight,
           ROUND(100 * COUNTIF(is_cancelled) / COUNT(*), 2)                          AS cancel_pct,
           ROUND(100 * COUNTIF(cancellation_reason = 'Carrier') / COUNT(*), 2)       AS carrier_caused_cancel_pct,
           ROUND(10000 * COUNTIF(arr_delay_min >= 180) / COUNT(*), 1)                AS delays_3h_per_10k,
           COUNTIF(arr_delay_min >= 1440)                                            AS delays_24h_plus,
           ROUND(100 * COUNTIF(dep_delay_min >= 15 AND arr_delay_min < 15)
                 / NULLIF(COUNTIF(dep_delay_min >= 15 AND arr_delay_min IS NOT NULL), 0), 1) AS late_departures_recovered_pct
    FROM `group-2-flight-airline-ops.Flight_Data_v1.fact_flights`
    GROUP BY carrier
  )
  SELECT *
  FROM (SELECT carrier, CONCAT(carrier, ' ', airline_name) AS airline, airline_type AS carrier_type
        FROM `group-2-flight-airline-ops.Flight_Data_v1.dim_airline`)
  JOIN ops USING (carrier) JOIN chain USING (carrier) JOIN util USING (carrier);

  DROP TABLE seq;
END;

-- ------------------------------------------------------------ what the daily job calls
CREATE OR REPLACE PROCEDURE `group-2-flight-airline-ops.Flight_Dashboard_v2.refresh_dashboard`(start_date DATE)
BEGIN
  IF EXTRACT(DAY FROM CURRENT_DATE('Europe/Berlin')) = 1 THEN
    CALL `group-2-flight-airline-ops.Flight_Dashboard_v2.refresh_dashboard_history`();
  END IF;
  CALL `group-2-flight-airline-ops.Flight_Dashboard_v2.refresh_dashboard_days`(start_date);
END;

-- First fill (the history tables first: dash_daily needs the taxi baseline)
CALL `group-2-flight-airline-ops.Flight_Dashboard_v2.refresh_dashboard_history`();
CALL `group-2-flight-airline-ops.Flight_Dashboard_v2.refresh_dashboard_days`('2024-01-01');
