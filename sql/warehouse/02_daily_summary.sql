-- daily_summary: two rows per flight day, Frontier and the rest of the industry (the other 14 airlines).
-- refresh_daily_summary(start_date) keeps it current. The same procedure fills the history (last line here)
-- and runs every day through the Cloud Run /summary endpoint, so the logic exists only once.
-- Run 01_fact_flights.sql first.
CREATE TABLE IF NOT EXISTS `group-2-flight-airline-ops.Flight_Data_v1.daily_summary` (
  flight_date            DATE NOT NULL,
  airline_group          STRING NOT NULL,  -- 'Frontier' or 'Rest of industry'
  flights                INT64,
  operated               INT64,            -- not cancelled, not diverted
  late_15                INT64,            -- arrived 15+ min late
  late_pct               FLOAT64,          -- late_15 / operated for this day; for longer periods divide the sums
  cancelled              INT64,
  own_fault_min          FLOAT64,          -- carrier delay
  knock_on_min           FLOAT64,          -- the plane arrived late from its previous flight
  external_min           FLOAT64,          -- weather + air traffic + security
  landed_60_late         INT64,            -- very late planes (the alert limit)
  first_flights          INT64,            -- a plane's first flight of the day, scheduled 05:00-09:59
  first_flights_late     INT64,            -- of those, left 15+ min late
  streamed_flights       INT64,            -- how many of the flights arrived through Pub/Sub
  computed_at            TIMESTAMP NOT NULL
);

-- Refreshes every day from start_date on that received flights since it was last computed.
CREATE OR REPLACE PROCEDURE `group-2-flight-airline-ops.Flight_Data_v1.refresh_daily_summary`(start_date DATE)
BEGIN
  DECLARE days ARRAY<DATE>;
  DECLARE duplicates_removed INT64 DEFAULT 0;

  -- 1. Pub/Sub may deliver a message twice. Keep the first copy of each streamed flight.
  --    Only rows older than 90 minutes: BigQuery cannot delete rows that are still in its streaming buffer.
  --    Newer repeats are ignored in step 3 and removed on the next run.
  IF EXISTS (
    SELECT 1 FROM `group-2-flight-airline-ops.Flight_Data_v1.fact_flights`
    WHERE flight_date >= start_date AND ingest_source = 'stream'
    GROUP BY event_id HAVING COUNT(*) > 1 AND MAX(ingested_at) < TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 90 MINUTE)
  ) THEN
    DELETE FROM `group-2-flight-airline-ops.Flight_Data_v1.fact_flights` f
    WHERE f.flight_date >= start_date
      AND f.ingest_source = 'stream'
      AND f.ingested_at < TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 90 MINUTE)
      AND f.ingested_at > (
        SELECT MIN(g.ingested_at) FROM `group-2-flight-airline-ops.Flight_Data_v1.fact_flights` g
        WHERE g.flight_date >= start_date AND g.ingest_source = 'stream' AND g.event_id = f.event_id);
    SET duplicates_removed = @@row_count;
  END IF;

  -- 2. Which days changed? The 10-minute overlap catches flights that were on their way in during the last run.
  SET days = (
    SELECT ARRAY_AGG(flight_date)
    FROM (
      SELECT f.flight_date
      FROM (SELECT flight_date, MAX(ingested_at) AS last_in
            FROM `group-2-flight-airline-ops.Flight_Data_v1.fact_flights`
            WHERE flight_date >= start_date GROUP BY flight_date) f
      LEFT JOIN (SELECT flight_date, MIN(computed_at) AS computed_at
                 FROM `group-2-flight-airline-ops.Flight_Data_v1.daily_summary` GROUP BY flight_date) s
        USING (flight_date)
      WHERE s.computed_at IS NULL OR f.last_in > TIMESTAMP_SUB(s.computed_at, INTERVAL 10 MINUTE)
    )
  );

  -- 3. Recompute those days.
  IF ARRAY_LENGTH(days) > 0 THEN
    MERGE `group-2-flight-airline-ops.Flight_Data_v1.daily_summary` T
    USING (
      WITH flights AS (
        SELECT *
        FROM `group-2-flight-airline-ops.Flight_Data_v1.fact_flights`
        WHERE flight_date >= start_date AND flight_date IN UNNEST(days)
        QUALIFY ROW_NUMBER() OVER (
          PARTITION BY flight_date, carrier, flight_number, origin, dest, sched_dep_time ORDER BY ingested_at) = 1
      ),
      numbered AS (
        SELECT
          *,
          NOT is_cancelled AND NOT is_diverted AS is_operated,
          -- 1 = the plane's first operated flight of the day
          IF(is_cancelled OR is_diverted OR tail_number IS NULL, NULL,
             ROW_NUMBER() OVER (PARTITION BY flight_date, carrier, tail_number, is_cancelled OR is_diverted
                                ORDER BY sched_dep_time, flight_number)) = 1
            AND sched_dep_hour BETWEEN 5 AND 9 AS is_first_flight
        FROM flights
      )
      SELECT
        flight_date,
        IF(carrier = 'F9', 'Frontier', 'Rest of industry')                     AS airline_group,
        COUNT(*)                                                               AS flights,
        COUNTIF(is_operated)                                                   AS operated,
        COUNTIF(is_arr_delayed_15)                                             AS late_15,
        ROUND(100 * SAFE_DIVIDE(COUNTIF(is_arr_delayed_15), COUNTIF(is_operated)), 2) AS late_pct,
        COUNTIF(is_cancelled)                                                  AS cancelled,
        SUM(carrier_delay_min)                                                 AS own_fault_min,
        SUM(late_aircraft_delay_min)                                           AS knock_on_min,
        SUM(weather_delay_min + nas_delay_min + security_delay_min)            AS external_min,
        COUNTIF(is_operated AND arr_delay_min >= 60)                           AS landed_60_late,
        COUNTIF(is_first_flight)                                               AS first_flights,
        COUNTIF(is_first_flight AND dep_delay_min >= 15)                       AS first_flights_late,
        COUNTIF(ingest_source = 'stream')                                      AS streamed_flights,
        CURRENT_TIMESTAMP()                                                    AS computed_at
      FROM numbered
      GROUP BY flight_date, airline_group
    ) S
    ON T.flight_date = S.flight_date AND T.airline_group = S.airline_group
    WHEN MATCHED THEN UPDATE SET
      flights = S.flights, operated = S.operated, late_15 = S.late_15, late_pct = S.late_pct,
      cancelled = S.cancelled, own_fault_min = S.own_fault_min, knock_on_min = S.knock_on_min,
      external_min = S.external_min, landed_60_late = S.landed_60_late, first_flights = S.first_flights,
      first_flights_late = S.first_flights_late, streamed_flights = S.streamed_flights,
      computed_at = S.computed_at
    WHEN NOT MATCHED THEN INSERT ROW;
  END IF;

  SELECT IFNULL(ARRAY_LENGTH(days), 0) AS days_refreshed, duplicates_removed;
END;

CALL `group-2-flight-airline-ops.Flight_Data_v1.refresh_daily_summary`('2024-01-01');
