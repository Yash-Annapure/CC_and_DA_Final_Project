-- Cleaned, slimmed copy of flights.ontime_raw (110 cols -> 30) for analysis.
-- Cleaning: snake_case names, 0/1 floats -> BOOL, cancellation codes decoded,
-- delay-cause NULLs -> 0 for flights that operated, duplicates removed.
CREATE OR REPLACE TABLE flights.flights_clean
PARTITION BY DATE_TRUNC(flight_date, MONTH)
CLUSTER BY carrier, origin
AS
SELECT
  FlightDate                       AS flight_date,
  DayOfWeek                        AS day_of_week,        -- 1 = Monday ... 7 = Sunday
  Reporting_Airline                AS carrier,
  Flight_Number_Reporting_Airline  AS flight_number,
  Tail_Number                      AS tail_number,
  Origin                           AS origin,
  OriginCityName                   AS origin_city,
  OriginState                      AS origin_state,
  Dest                             AS dest,
  DestCityName                     AS dest_city,
  DestState                        AS dest_state,
  CRSDepTime                       AS sched_dep_time,     -- hhmm, local time
  MOD(DIV(CRSDepTime, 100), 24)    AS sched_dep_hour,     -- 2400 -> 0
  CRSArrTime                       AS sched_arr_time,
  DepDelay                         AS dep_delay_min,      -- negative = early
  ArrDelay                         AS arr_delay_min,
  ArrDel15 = 1                     AS is_arr_delayed_15,  -- official "late" = 15+ min
  TaxiOut                          AS taxi_out_min,
  TaxiIn                           AS taxi_in_min,
  AirTime                          AS air_time_min,
  Distance                         AS distance_miles,
  Cancelled = 1                    AS is_cancelled,
  Diverted = 1                     AS is_diverted,
  CASE CancellationCode
    WHEN 'A' THEN 'Carrier'  WHEN 'B' THEN 'Weather'
    WHEN 'C' THEN 'National Air System'  WHEN 'D' THEN 'Security'
  END                              AS cancellation_reason,
  -- BTS fills delay causes only for flights 15+ min late; 0 for other operated flights
  IF(Cancelled = 1 OR Diverted = 1, NULL, COALESCE(CarrierDelay, 0))      AS carrier_delay_min,
  IF(Cancelled = 1 OR Diverted = 1, NULL, COALESCE(WeatherDelay, 0))      AS weather_delay_min,
  IF(Cancelled = 1 OR Diverted = 1, NULL, COALESCE(NASDelay, 0))          AS nas_delay_min,
  IF(Cancelled = 1 OR Diverted = 1, NULL, COALESCE(SecurityDelay, 0))     AS security_delay_min,
  IF(Cancelled = 1 OR Diverted = 1, NULL, COALESCE(LateAircraftDelay, 0)) AS late_aircraft_delay_min
FROM flights.ontime_raw
WHERE FlightDate IS NOT NULL
QUALIFY ROW_NUMBER() OVER (
  PARTITION BY FlightDate, Reporting_Airline, Flight_Number_Reporting_Airline, Origin, CRSDepTime
) = 1;
