-- Decision 1 (today, operations control): which late planes are worth stepping in for?
-- Groups Frontier's turnarounds by how late the plane arrived, and shows how much of all knock-on delay
-- each group carries. Turnaround = same plane, same day, next flight leaves from where the last one landed.
-- Operated flights with a tail number only. Knock-on = LateAircraftDelay, as reported to BTS.
WITH legs AS (
  SELECT
    flight_date, origin, dep_delay_min, late_aircraft_delay_min, is_arr_delayed_15,
    LAG(dest)          OVER day AS prev_dest,
    LAG(arr_delay_min) OVER day AS inbound_delay_min
  FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`
  WHERE carrier = 'F9' AND tail_number IS NOT NULL AND NOT is_cancelled AND NOT is_diverted
  WINDOW day AS (PARTITION BY tail_number, flight_date ORDER BY sched_dep_time, flight_number)
),
days AS (
  SELECT COUNT(DISTINCT flight_date) AS n FROM legs
)
SELECT
  CASE WHEN inbound_delay_min < 15 THEN '1. on time (<15 min late)'
       WHEN inbound_delay_min < 60 THEN '2. 15-59 min late'
       ELSE                             '3. 60+ min late (alert)' END              AS plane_arrived,
  COUNT(*)                                                                         AS turnarounds,
  ROUND(COUNT(*) / ANY_VALUE(days.n), 1)                                           AS per_day,
  ROUND(100 * COUNT(*) / SUM(COUNT(*)) OVER (), 1)                                 AS pct_of_turnarounds,
  ROUND(100 * SUM(late_aircraft_delay_min) / SUM(SUM(late_aircraft_delay_min)) OVER (), 1)
                                                                                   AS pct_of_knock_on_minutes,
  ROUND(100 * COUNTIF(dep_delay_min >= 15) / COUNT(*), 1)                          AS pct_next_flight_leaves_late
FROM legs CROSS JOIN days
WHERE prev_dest = origin
GROUP BY plane_arrived
ORDER BY plane_arrived;
