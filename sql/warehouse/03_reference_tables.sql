-- Reference tables around fact_flights: airline names, airports, and passengers (second source: BTS T-100).
-- Upload the T-100 files first (deploy/README.md, stage A). Safe to re-run when new months are published.

-- Staging: exactly as BTS delivers it.
LOAD DATA OVERWRITE `group-2-flight-airline-ops.Flight_Data_v1.t100_raw` (
  departures_performed FLOAT64, seats FLOAT64, passengers FLOAT64, carrier STRING,
  origin_airport_id INT64, origin STRING, origin_city STRING, origin_state STRING,
  dest_airport_id INT64, dest STRING, dest_city STRING, dest_state STRING,
  year INT64, month INT64, class STRING
)
FROM FILES (format = 'CSV', skip_leading_rows = 1, uris = ['gs://group-2-flight-airline-ops/reference/t100/t100_*.csv.gz']);

CREATE OR REPLACE TABLE `group-2-flight-airline-ops.Flight_Data_v1.dim_airline` AS
SELECT * FROM UNNEST([
  STRUCT('9E' AS carrier, 'Endeavor Air' AS airline_name, 'Regional' AS airline_type),
  ('AA', 'American', 'Network'),        ('AS', 'Alaska', 'Network'),           ('B6', 'JetBlue', 'Low-cost'),
  ('DL', 'Delta', 'Network'),           ('F9', 'Frontier', 'Ultra-low-cost'),  ('G4', 'Allegiant', 'Ultra-low-cost'),
  ('HA', 'Hawaiian', 'Network'),        ('MQ', 'Envoy Air', 'Regional'),       ('NK', 'Spirit', 'Ultra-low-cost'),
  ('OH', 'PSA Airlines', 'Regional'),   ('OO', 'SkyWest', 'Regional'),         ('UA', 'United', 'Network'),
  ('WN', 'Southwest', 'Low-cost'),      ('YX', 'Republic Airways', 'Regional')
]);

-- One row per airport CODE. An airport can change its code but keeps its BTS airport ID: West Palm Beach (14027)
-- is PBI in the history and DJT from August 2026. `airport` is the code to group by, the same for both.
CREATE OR REPLACE TABLE `group-2-flight-airline-ops.Flight_Data_v1.dim_airport` AS
WITH codes AS (
  SELECT origin_airport_id AS airport_id, origin AS code, origin_city AS city, origin_state AS state,
         MIN(year * 100 + month) AS first_month, SUM(departures_performed) AS flights
  FROM `group-2-flight-airline-ops.Flight_Data_v1.t100_raw`
  GROUP BY 1, 2, 3, 4
  UNION ALL
  SELECT dest_airport_id, dest, dest_city, dest_state, MIN(year * 100 + month), SUM(departures_performed)
  FROM `group-2-flight-airline-ops.Flight_Data_v1.t100_raw`
  GROUP BY 1, 2, 3, 4
)
SELECT
  code, airport_id, city, state,
  FIRST_VALUE(code) OVER (PARTITION BY airport_id ORDER BY first_month, flights DESC, code) AS airport
FROM codes
WHERE code IS NOT NULL
QUALIFY ROW_NUMBER() OVER (PARTITION BY code ORDER BY flights DESC, airport_id) = 1;

-- Passengers per airline, route and month. Class F = scheduled passenger flights.
CREATE OR REPLACE TABLE `group-2-flight-airline-ops.Flight_Data_v1.route_passengers`
CLUSTER BY carrier, origin AS
SELECT
  DATE(year, month, 1)                                           AS month,
  carrier, origin, dest,
  CAST(SUM(departures_performed) AS INT64)                       AS flights,
  CAST(SUM(passengers) AS INT64)                                 AS passengers,
  CAST(SUM(seats) AS INT64)                                      AS seats,
  ROUND(SUM(passengers) / SUM(departures_performed), 1)          AS avg_passengers_per_flight
FROM `group-2-flight-airline-ops.Flight_Data_v1.t100_raw`
WHERE class = 'F' AND carrier IN (SELECT carrier FROM `group-2-flight-airline-ops.Flight_Data_v1.dim_airline`)
GROUP BY month, carrier, origin, dest
HAVING SUM(departures_performed) > 0;
