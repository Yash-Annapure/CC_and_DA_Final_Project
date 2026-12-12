-- fact_flights: one row = one flight. Batch history and streamed flights both land here.
-- Safe to re-run: the MERGE only adds flights that are missing, so streamed rows are never overwritten.
CREATE TABLE IF NOT EXISTS `group-2-flight-airline-ops.Flight_Data_v1.fact_flights` (
  flight_date              DATE NOT NULL,
  day_of_week              INT64,      -- 1 = Monday ... 7 = Sunday
  carrier                  STRING,
  flight_number            INT64,
  tail_number              STRING,
  origin                   STRING,
  origin_city              STRING,
  origin_state             STRING,
  dest                     STRING,
  dest_city                STRING,
  dest_state               STRING,
  sched_dep_time           INT64,      -- hhmm, local time
  sched_dep_hour           INT64,
  sched_arr_time           INT64,
  dep_delay_min            FLOAT64,
  arr_delay_min            FLOAT64,
  is_arr_delayed_15        BOOL,
  taxi_out_min             FLOAT64,
  taxi_in_min              FLOAT64,
  air_time_min             FLOAT64,
  distance_miles           FLOAT64,
  is_cancelled             BOOL,
  is_diverted              BOOL,
  cancellation_reason      STRING,
  carrier_delay_min        FLOAT64,
  weather_delay_min        FLOAT64,
  nas_delay_min            FLOAT64,
  security_delay_min       FLOAT64,
  late_aircraft_delay_min  FLOAT64,
  event_id                 STRING,     -- streamed flights only
  event_timestamp          TIMESTAMP,  -- streamed flights only: when the event was published
  ingest_source            STRING NOT NULL,  -- 'batch' or 'stream'
  ingested_at              TIMESTAMP NOT NULL
)
PARTITION BY DATE_TRUNC(flight_date, MONTH)
CLUSTER BY carrier, origin;

-- COALESCE on the numbers: one Frontier flight has no flight number, and NULL = NULL is never true,
-- so without it that flight would be added again on every run.
MERGE `group-2-flight-airline-ops.Flight_Data_v1.fact_flights` T
USING `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1` S
ON  T.flight_date = S.flight_date
AND T.carrier = S.carrier
AND T.origin = S.origin
AND T.dest = S.dest
AND COALESCE(T.flight_number, -1) = COALESCE(S.flight_number, -1)
AND COALESCE(T.sched_dep_time, -1) = COALESCE(S.sched_dep_time, -1)
WHEN NOT MATCHED THEN INSERT (
  flight_date, day_of_week, carrier, flight_number, tail_number, origin, origin_city, origin_state,
  dest, dest_city, dest_state, sched_dep_time, sched_dep_hour, sched_arr_time, dep_delay_min,
  arr_delay_min, is_arr_delayed_15, taxi_out_min, taxi_in_min, air_time_min, distance_miles,
  is_cancelled, is_diverted, cancellation_reason, carrier_delay_min, weather_delay_min,
  nas_delay_min, security_delay_min, late_aircraft_delay_min, ingest_source, ingested_at
) VALUES (
  flight_date, day_of_week, carrier, flight_number, tail_number, origin, origin_city, origin_state,
  dest, dest_city, dest_state, sched_dep_time, sched_dep_hour, sched_arr_time, dep_delay_min,
  arr_delay_min, is_arr_delayed_15, taxi_out_min, taxi_in_min, air_time_min, distance_miles,
  is_cancelled, is_diverted, cancellation_reason, carrier_delay_min, weather_delay_min,
  nas_delay_min, security_delay_min, late_aircraft_delay_min, 'batch', CURRENT_TIMESTAMP()
);
