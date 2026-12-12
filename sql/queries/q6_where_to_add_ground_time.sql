-- Decision 3 (each season, schedule planners): where is 15 more minutes on the ground worth it?
-- Simple what-if on Frontier's turnarounds planned at 30-74 min: 15 extra minutes remove up to 15 minutes of
-- the delay the plane brought in. Saved minutes are for the next departure only (later flights would gain too),
-- and assume every added minute is used to catch up.
-- Checked on separate periods: places are ranked on Jan 2024 - May 2025, then tested on everything after.
-- Below 15 = the buffer costs more planned minutes than it saves directly, so add it only where it is highest.
WITH legs AS (
  SELECT
    flight_date, origin, sched_dep_time, sched_dep_hour, dep_delay_min,
    LAG(dest)           OVER day AS prev_dest,
    LAG(sched_arr_time) OVER day AS prev_sched_arr,
    LAG(arr_delay_min)  OVER day AS inbound_delay_min
  FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`
  WHERE carrier = 'F9' AND tail_number IS NOT NULL AND NOT is_cancelled AND NOT is_diverted
  WINDOW day AS (PARTITION BY tail_number, flight_date ORDER BY sched_dep_time, flight_number)
),
turns AS (
  SELECT
    origin,
    CASE WHEN sched_dep_hour < 10 THEN 'before 10:00' WHEN sched_dep_hour < 14 THEN '10:00-13:59'
         WHEN sched_dep_hour < 18 THEN '14:00-17:59'  ELSE '18:00 and later' END     AS departs,
    flight_date < '2025-06-01'                                                       AS is_ranking_period,
    LEAST(15, GREATEST(0, LEAST(dep_delay_min, inbound_delay_min)))                  AS saved_min
  FROM legs
  WHERE prev_dest = origin
    AND (DIV(sched_dep_time, 100) * 60 + MOD(sched_dep_time, 100))
      - (DIV(prev_sched_arr, 100) * 60 + MOD(prev_sched_arr, 100)) BETWEEN 30 AND 74
),
slots AS (
  SELECT
    origin, departs,
    COUNTIF(is_ranking_period)                  AS turns_ranking,
    COUNTIF(NOT is_ranking_period)              AS turns_test,
    AVG(IF(is_ranking_period, saved_min, NULL)) AS saved_ranking,
    AVG(IF(is_ranking_period, NULL, saved_min)) AS saved_test
  FROM turns
  GROUP BY GROUPING SETS ((origin, departs), ())   -- () = every turnaround together
)
SELECT
  IFNULL(origin, 'ALL')      AS airport,
  IFNULL(departs, 'all day') AS departs,
  turns_test                 AS turnarounds_in_test_period,
  ROUND(saved_ranking, 1)    AS min_saved_per_15_added_ranking_period,
  ROUND(saved_test, 1)       AS min_saved_per_15_added_test_period
FROM slots
WHERE turns_ranking >= 500 AND turns_test >= 500
ORDER BY origin IS NOT NULL, saved_ranking DESC
LIMIT 11;
