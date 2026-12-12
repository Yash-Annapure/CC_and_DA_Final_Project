-- airport_playbook: what history says usually works when a Frontier plane lands 60+ min late at an airport.
-- v_delay_alerts: streamed very-late landings, each with the playbook's advice for that airport.
-- Combines two sources: flights (on-time data) and passengers (T-100).
-- Run 01_fact_flights.sql and 03_reference_tables.sql first. Re-run this file when a new batch of history has been loaded.
--
-- A swap counts as possible when another Frontier plane at the same airport was ready 45 min before the late
-- plane's next flight, AND the late plane could fly that other plane's next flight on time (45 min to get ready).
-- BEST CASE: crew, maintenance and gates are not in the data, and one spare plane can be counted for two alerts.
-- Using each spare plane only once, the overall rate drops from 25.5% to 21.4% (checked separately in Python).
CREATE OR REPLACE TABLE `group-2-flight-airline-ops.Flight_Data_v1.airport_playbook` AS
WITH legs AS (
  SELECT
    flight_date, tail_number, flight_number, origin,
    ROW_NUMBER() OVER day                                                           AS leg,
    DIV(sched_dep_time, 100) * 60 + MOD(sched_dep_time, 100)                        AS sched_dep,   -- minutes after midnight
    LAG(DIV(sched_arr_time, 100) * 60 + MOD(sched_arr_time, 100)) OVER day          AS prev_sched_arr,
    LAG(arr_delay_min) OVER day                                                     AS inbound_delay_min,
    LAG(dest) OVER day                                                              AS prev_dest
  FROM `group-2-flight-airline-ops.Flight_Data_v1.fact_flights`
  WHERE carrier = 'F9' AND tail_number IS NOT NULL AND NOT is_cancelled AND NOT is_diverted
    AND ingest_source = 'batch'  -- advice comes from history only, never from the flights it is applied to
  WINDOW day AS (PARTITION BY flight_date, tail_number ORDER BY sched_dep_time, flight_number)
),
departures AS (                  -- first flights, and flights leaving from where the plane last landed
  SELECT *, prev_sched_arr + inbound_delay_min AS plane_arrived
  FROM legs
  WHERE leg = 1 OR (prev_dest = origin AND prev_sched_arr <= sched_dep)
),
late_planes AS (
  SELECT
    late.flight_date, late.tail_number, late.flight_number, late.origin,
    COUNT(other.tail_number) > 0 AS swap_possible
  FROM departures late
  LEFT JOIN departures other
    ON  other.flight_date = late.flight_date
    AND other.origin = late.origin
    AND other.tail_number != late.tail_number
    AND other.sched_dep > late.sched_dep
    AND other.sched_dep >= late.plane_arrived + 45
    AND (other.leg = 1 OR other.plane_arrived + 45 <= late.sched_dep)
  WHERE late.leg > 1 AND late.inbound_delay_min >= 60
  GROUP BY 1, 2, 3, 4
),
passengers AS (                  -- average people on a Frontier flight leaving this airport, last 12 months of history
  SELECT a.airport, ROUND(SUM(p.passengers) / SUM(p.flights)) AS avg_passengers
  FROM `group-2-flight-airline-ops.Flight_Data_v1.route_passengers` p
  JOIN `group-2-flight-airline-ops.Flight_Data_v1.dim_airport` a ON a.code = p.origin
  WHERE p.carrier = 'F9' AND p.month BETWEEN '2025-06-01' AND '2026-05-01'
  GROUP BY a.airport
)
SELECT
  a.airport,
  ANY_VALUE(pax.avg_passengers)                           AS avg_passengers_next_flight,
  COUNT(*)                                                AS late_planes_in_history,
  ROUND(100 * COUNTIF(swap_possible) / COUNT(*), 1)       AS swap_possible_pct,
  CASE WHEN COUNT(*) < 100 THEN 'Too little history for advice'
       WHEN COUNTIF(swap_possible) / COUNT(*) >= 0.4 THEN 'Check for a plane swap first'
       WHEN COUNTIF(swap_possible) / COUNT(*) >= 0.1 THEN 'Swap sometimes possible; warn the next stations'
       ELSE 'Swap rarely possible; warn the next stations' END
                                                          AS advice
FROM late_planes l
JOIN `group-2-flight-airline-ops.Flight_Data_v1.dim_airport` a ON a.code = l.origin
LEFT JOIN passengers pax ON pax.airport = a.airport
GROUP BY a.airport;

CREATE OR REPLACE VIEW `group-2-flight-airline-ops.Flight_Data_v1.v_delay_alerts` AS
SELECT
  f.event_id, f.event_timestamp, f.flight_date, f.tail_number, f.flight_number,
  f.origin               AS came_from,
  f.dest                 AS landed_at,
  f.dest_city            AS landed_at_city,
  f.arr_delay_min        AS minutes_late,
  p.avg_passengers_next_flight,   -- estimate: the airport's average, not a passenger list
  p.swap_possible_pct,
  IFNULL(p.advice, 'Too little history for advice') AS advice
FROM `group-2-flight-airline-ops.Flight_Data_v1.fact_flights` f
LEFT JOIN `group-2-flight-airline-ops.Flight_Data_v1.dim_airport` a ON a.code = f.dest
LEFT JOIN `group-2-flight-airline-ops.Flight_Data_v1.airport_playbook` p
  ON p.airport = IFNULL(a.airport, f.dest)
WHERE f.flight_date >= '2026-06-01'      -- first streamed day; also keeps the scan small
  AND f.ingest_source = 'stream'
  AND f.carrier = 'F9'
  AND NOT f.is_cancelled AND NOT f.is_diverted
  AND f.arr_delay_min >= 60
QUALIFY ROW_NUMBER() OVER (PARTITION BY f.event_id ORDER BY f.ingested_at) = 1;
