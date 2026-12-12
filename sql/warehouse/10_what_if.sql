-- What if? Replays Frontier's last 12 months of history with one thing changed, and counts how many flights would be late.
-- Run after 01, 07 and 08, and again after loading new history. Fills one small table for the "What if" page.
--
-- The rule behind it: a plane needs 46 minutes on the ground. Planned time above that absorbs delay, the rest is passed on:
--     passed on = max(0, minutes late on landing - (planned ground time - 46))
-- 46 was fitted on Jan 2024 - May 2025. On the months after that (Jun 2025 - Sep 2026) the rule predicts 46.3 minutes passed
-- on per late landing; the airline reported 44.6.
-- Everything the rule does not explain (a flight's own new delay, time won or lost in the air) stays exactly as it was.
--
-- Added ground time counts for 70%: among comparable landings, one more planned minute removed 0.5 to 1.0 minutes of delay,
-- about 0.7 on average.
-- Limits: the result of each change if it works, not a promise that it can be done. Crews, gates and cost of the action are
-- not in the data. More ground time does not make a plane fly sooner; the timetable only becomes more honest.
CREATE OR REPLACE TABLE `group-2-flight-airline-ops.Flight_Dashboard_v2.what_if`
OPTIONS (description = 'Simulated effect of four changes on Frontier delays, last 12 months of history')
AS
WITH period AS (
  SELECT DATE_ADD(DATE_SUB(MAX(flight_date), INTERVAL 1 YEAR), INTERVAL 1 DAY) AS first_day, MAX(flight_date) AS last_day
  FROM `group-2-flight-airline-ops.Flight_Data_v1.fact_flights`
  WHERE flight_date >= '2024-01-01' AND ingest_source = 'batch'
),
flown AS (
  SELECT flight_date, tail_number, IFNULL(flight_number, -1) AS flight_number, origin, dest, sched_dep_time,
    dep_delay_min, arr_delay_min, IFNULL(carrier_delay_min, 0) AS own_min,
    NOT is_cancelled AND NOT is_diverted AND arr_delay_min IS NOT NULL AND dep_delay_min IS NOT NULL AS ok
  FROM `group-2-flight-airline-ops.Flight_Data_v1.fact_flights`
  WHERE flight_date >= '2024-01-01' AND carrier = 'F9' AND tail_number IS NOT NULL AND ingest_source = 'batch'
),
legs AS (                        -- every flight, with the landing of the same plane before it
  SELECT
    r.flight_date, r.tail_number, r.dep_at, IFNULL(r.flight_number, -1) AS flight_number, f.ok, f.dep_delay_min, f.arr_delay_min, f.own_min,
    LAG(r.flies_on)      OVER plane AS same_run,       -- FALSE = first flight after a rest of 5+ hours
    LAG(r.ground_min)    OVER plane AS ground_min,
    LAG(f.ok)            OVER plane AS prev_ok,
    LAG(f.arr_delay_min) OVER plane AS landed_late,
    LAG(LEAST(ARRAY_LENGTH(r.later_flights), 4)) OVER plane AS flights_left
  FROM `group-2-flight-airline-ops.Flight_Data_v1.plane_rotation`('2024-01-01', '2026-12-31') r
  JOIN flown f
    ON  f.flight_date = r.flight_date AND f.tail_number = r.tail_number AND f.origin = r.origin AND f.dest = r.dest
    AND f.sched_dep_time = r.sched_dep_time AND f.flight_number = IFNULL(r.flight_number, -1)
  WINDOW plane AS (PARTITION BY r.tail_number ORDER BY r.dep_at, r.flight_number)
),
model AS (
  SELECT
    l.* EXCEPT (same_run, prev_ok),
    NOT IFNULL(same_run, FALSE)                                           AS is_first,
    -- each plane starts fresh on the first day, because the flights before it are not replayed
    IFNULL(same_run AND ok AND prev_ok AND ground_min >= 30, FALSE)
      AND ROW_NUMBER() OVER (PARTITION BY l.tail_number ORDER BY dep_at, l.flight_number) > 1 AS linked,
    GREATEST(0, ground_min - 46)                                          AS spare_min,
    IFNULL(i.expected_later_min, 0) >= 180 AND landed_late >= 15          AS act_first    -- the same rule as on the Live page
  FROM legs l
  CROSS JOIN period
  LEFT JOIN `group-2-flight-airline-ops.Flight_Data_v1.delay_impact` i
    ON  i.late_band = RANGE_BUCKET(l.landed_late, [30.0, 45, 60, 90, 120, 180])
    AND i.ground_band = RANGE_BUCKET(l.ground_min, [45, 60, 75, 90, 120])
    AND i.flights_left = l.flights_left
  WHERE l.flight_date BETWEEN first_day AND last_day
),
options AS (
  SELECT change, works_pct
  FROM UNNEST(['first_flights', 'replace_worst', 'faster_turns', 'ground_time']) AS change, UNNEST([25, 50, 75, 100]) AS works_pct
),
changed AS (
  SELECT
    change, works_pct, m.*,
    IF(linked, GREATEST(0, landed_late - spare_min), 0) AS passed_on,
    -- which flights does the change touch? "Works in 50% of cases" picks a fixed random half, the same one every time.
    CASE change
      WHEN 'first_flights' THEN ok AND is_first AND LEAST(dep_delay_min, own_min) > 0
      WHEN 'replace_worst' THEN linked AND act_first
      WHEN 'faster_turns'  THEN linked AND landed_late > spare_min
      WHEN 'ground_time'   THEN linked AND ground_min < 90
    END
    AND (change = 'ground_time' OR MOD(ABS(FARM_FINGERPRINT(CONCAT(tail_number, CAST(dep_at AS STRING)))), 100) < works_pct) AS acts
  FROM model m CROSS JOIN options
),
parts AS (
  SELECT
    *,
    arr_delay_min - passed_on - IF(acts AND change = 'first_flights', LEAST(dep_delay_min, own_min), 0) AS own_part,
    linked AND NOT (acts AND change = 'replace_worst')                                                  AS inherits,
    CASE WHEN acts AND change = 'faster_turns' THEN spare_min + 10
         WHEN acts AND change = 'ground_time'  THEN GREATEST(0, ground_min - 46 + 15 * 0.7)
         ELSE spare_min END                                                                             AS new_spare
  FROM changed
),
-- New arrival delay = the larger of (own part) and (own part + previous new arrival delay - spare time), flight after flight.
-- Written with running sums instead of a loop.
runs AS (
  SELECT *, COUNTIF(NOT inherits) OVER (PARTITION BY change, works_pct, tail_number ORDER BY dep_at, flight_number) AS run
  FROM parts
),
sums AS (
  SELECT *, SUM(IF(inherits, own_part - new_spare, 0)) OVER (PARTITION BY change, works_pct, tail_number, run ORDER BY dep_at, flight_number) AS total
  FROM runs
),
result AS (
  SELECT *, total + MAX(own_part - total) OVER (PARTITION BY change, works_pct, tail_number, run ORDER BY dep_at, flight_number) AS new_arr_delay
  FROM sums
)
SELECT
  change, works_pct,
  MIN(flight_date)                                                                       AS first_day,
  MAX(flight_date)                                                                       AS last_day,
  COUNTIF(ok)                                                                            AS flights,
  COUNTIF(acts) / COUNT(DISTINCT flight_date)                                            AS actions_per_day,
  100 * COUNTIF(ok AND arr_delay_min >= 15) / COUNTIF(ok)                                AS late_pct,
  100 * COUNTIF(ok AND new_arr_delay >= 15) / COUNTIF(ok)                                AS new_late_pct,
  COUNTIF(ok AND arr_delay_min >= 15) - COUNTIF(ok AND new_arr_delay >= 15)              AS late_flights_avoided,
  SUM(IF(ok, GREATEST(0, arr_delay_min) - GREATEST(0, new_arr_delay), 0))                AS delay_min_avoided,
  SUM(IF(ok, GREATEST(0, arr_delay_min), 0))                                             AS delay_min
FROM result
GROUP BY change, works_pct;
