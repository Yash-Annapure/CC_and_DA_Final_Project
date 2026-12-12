-- Is the data still right? Eight checks, run every morning after the daily refresh. Results are kept in data_checks.
-- The consumer logs an error for every failed check, and Cloud Monitoring turns that into an email.
-- Run after 01, 02, 03, 07 and 08.

-- How many flights the publisher was about to send, written before it sends them. Also shows a run that broke off halfway.
CREATE TABLE IF NOT EXISTS `group-2-flight-airline-ops.Flight_Data_v1.sent_days` (
  flight_date DATE NOT NULL,
  flights     INT64 NOT NULL,
  sent_at     TIMESTAMP NOT NULL
)
OPTIONS (description = 'One row per run of the publisher: how many flights it sends for that day. Compared with fact_flights every morning.');

CREATE TABLE IF NOT EXISTS `group-2-flight-airline-ops.Flight_Data_v1.data_checks` (
  checked_at TIMESTAMP NOT NULL,
  check_name STRING NOT NULL,
  passed     BOOL NOT NULL,
  found      STRING               -- what the check saw, in words
)
OPTIONS (description = 'Result of every data check, one row per check and run.');

CREATE OR REPLACE PROCEDURE `group-2-flight-airline-ops.Flight_Data_v1.run_data_checks`(start_date DATE)
BEGIN
  DECLARE run_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP();

  CREATE TEMP TABLE stream_rows AS
  SELECT *
  FROM `group-2-flight-airline-ops.Flight_Data_v1.fact_flights`
  WHERE flight_date >= start_date AND ingest_source = 'stream';

  INSERT INTO `group-2-flight-airline-ops.Flight_Data_v1.data_checks` (checked_at, check_name, passed, found)
  WITH per_day AS (
    SELECT flight_date, COUNT(DISTINCT event_id) AS stored FROM stream_rows GROUP BY flight_date
  ),
  sent AS (
    SELECT flight_date, ARRAY_AGG(flights ORDER BY sent_at DESC LIMIT 1)[OFFSET(0)] AS flights
    FROM `group-2-flight-airline-ops.Flight_Data_v1.sent_days` WHERE flight_date >= start_date GROUP BY flight_date
  ),
  newest AS (SELECT MAX(flight_date) AS day FROM per_day),
  normal AS (                    -- the lowest and highest day of the history (2024 to May 2026)
    SELECT MIN(late) AS late_min, MAX(late) AS late_max, MAX(cancelled) AS cancelled_max
    FROM (SELECT 100 * SUM(late_15) / SUM(operated) AS late, 100 * SUM(cancelled) / SUM(flights) AS cancelled
          FROM `group-2-flight-airline-ops.Flight_Data_v1.daily_summary` WHERE flight_date < start_date GROUP BY flight_date)
  ),
  today AS (
    SELECT 100 * SAFE_DIVIDE(SUM(late_15), SUM(operated)) AS late, 100 * SAFE_DIVIDE(SUM(cancelled), SUM(flights)) AS cancelled
    FROM `group-2-flight-airline-ops.Flight_Data_v1.daily_summary` WHERE flight_date = (SELECT day FROM newest)
  ),
  checks AS (
    SELECT 1 AS nr, 'New flights arrived in the last 26 hours' AS check_name,
      IFNULL(MAX(ingested_at) >= TIMESTAMP_SUB(run_at, INTERVAL 26 HOUR), FALSE) AS passed,
      IFNULL(CONCAT('newest flight received ', FORMAT_TIMESTAMP('%d %b %Y %H:%M', MAX(ingested_at), 'Europe/Berlin')), 'no flights at all') AS found
    FROM stream_rows

    UNION ALL
    SELECT 2, 'Every flight that was sent is stored',
      COUNTIF(IFNULL(s.flights, -1) != IFNULL(p.stored, 0)) = 0 AND COUNT(*) > 0,
      CONCAT(IFNULL(SUM(s.flights), 0), ' sent, ', IFNULL(SUM(p.stored), 0), ' stored, ',
             COUNTIF(IFNULL(s.flights, -1) != IFNULL(p.stored, 0)), ' days differ')
    FROM sent s FULL JOIN per_day p USING (flight_date)

    UNION ALL
    SELECT 3, 'No day is missing',
      IFNULL(DATE_DIFF(MAX(flight_date), start_date, DAY) + 1 = COUNT(*), FALSE),
      CONCAT(COUNT(*), ' days, newest ', IFNULL(CAST(MAX(flight_date) AS STRING), 'none'))
    FROM per_day

    UNION ALL                    -- repeats younger than 90 minutes cannot be deleted yet, so they are not an error
    SELECT 4, 'No flight is stored twice',
      COUNT(*) = COUNT(DISTINCT event_id), CONCAT(COUNT(*) - COUNT(DISTINCT event_id), ' repeats')
    FROM stream_rows WHERE ingested_at < TIMESTAMP_SUB(run_at, INTERVAL 90 MINUTE)

    UNION ALL
    SELECT 5, 'No flight contradicts itself',
      COUNT(*) = 0, CONCAT(COUNT(*), ' flights')
    FROM stream_rows
    WHERE (is_cancelled AND arr_delay_min IS NOT NULL)
       OR (NOT is_cancelled AND NOT is_diverted AND arr_delay_min IS NULL)
       OR is_arr_delayed_15 != (arr_delay_min >= 15)
       OR origin = dest

    UNION ALL
    SELECT 6, 'All airlines and airports are known',
      COUNT(*) = 0, CONCAT(COUNT(*), ' unknown', IFNULL(CONCAT(': ', STRING_AGG(code, ', ' LIMIT 5)), ''))
    FROM (
      SELECT DISTINCT carrier AS code FROM stream_rows
      WHERE carrier NOT IN (SELECT carrier FROM `group-2-flight-airline-ops.Flight_Data_v1.dim_airline`)
      UNION DISTINCT
      SELECT DISTINCT code FROM stream_rows, UNNEST([origin, dest]) AS code
      WHERE code NOT IN (SELECT code FROM `group-2-flight-airline-ops.Flight_Data_v1.dim_airport`)
    )

    UNION ALL
    SELECT 7, 'The newest day looks normal',
      IFNULL(late BETWEEN late_min AND late_max AND cancelled <= cancelled_max, FALSE),
      FORMAT('%.1f%% late and %.1f%% cancelled; normal is %.1f to %.1f%% late and up to %.1f%% cancelled', late, cancelled, late_min, late_max, cancelled_max)
    FROM today, normal

    UNION ALL
    SELECT 8, 'Daily summary and dashboard match the flights',
      stored = IFNULL(summary, 0) AND stored = IFNULL(dashboard, 0),
      CONCAT(stored, ' flights, ', IFNULL(summary, 0), ' in the summary, ', IFNULL(dashboard, 0), ' in the dashboard')
    FROM (
      SELECT
        (SELECT COUNT(DISTINCT event_id) FROM stream_rows) AS stored,
        (SELECT SUM(flights) FROM `group-2-flight-airline-ops.Flight_Data_v1.daily_summary` WHERE flight_date >= start_date) AS summary,
        (SELECT SUM(flights) FROM `group-2-flight-airline-ops.Flight_Dashboard_v2.dash_daily` WHERE flight_date >= start_date) AS dashboard
    )
  )
  SELECT run_at, check_name, IFNULL(passed, FALSE), IFNULL(found, 'no data') FROM checks;

  DROP TABLE stream_rows;
  SELECT check_name, passed, found FROM `group-2-flight-airline-ops.Flight_Data_v1.data_checks` WHERE checked_at = run_at ORDER BY check_name;
END;
