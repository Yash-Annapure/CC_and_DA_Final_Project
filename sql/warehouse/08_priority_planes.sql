-- Which late plane should Frontier act on first? Ranks each late landing by the delay it will probably still cause.
-- Run after 01, 03 and 04. Re-run the second part (plane_plan history and delay_impact) after loading new history.
--
-- Idea: look up what happened on average in similar past cases. "Similar" = how late the plane landed, how long it is
-- planned to stay on the ground, and how many flights it still has to fly.
-- Tested on June-September 2026, which the table has never seen. "Act first" (180+ expected minutes) marked 14 of 191 late
-- landings a day. The flights these planes flew next had 47% of the knock-on delay that followed all late landings.
-- With the same number of planes picked by lateness alone it was 22.5%, and the list was better on 98% of the days.
-- Alternative tested: gradient-boosted trees were only about 1 percentage point better, so a model is not worth its work.
-- A table gives the same decision, costs nothing to train and anyone can check it, so there is no ML model here.
--
-- Limits: the plan uses the aircraft that really flew (BTS has no original plan), and flights cancelled before an
-- aircraft was assigned are missing from it.
-- A plane that lands on time also picks up some delay later (about 5-10 min a flight), so not every expected minute is caused by this landing.
-- The numbers say where the delay is, not how much an action would save.

-- ---------------------------------------------------------------- the plan: known before the first take-off
CREATE TABLE IF NOT EXISTS `group-2-flight-airline-ops.Flight_Data_v1.plane_plan` (
  flight_date    DATE NOT NULL,
  carrier        STRING,
  tail_number    STRING,
  flight_number  INT64,
  origin         STRING,
  dest           STRING,
  sched_dep_time INT64,     -- hhmm, local time
  sched_arr_time INT64
)
PARTITION BY flight_date   -- by day: the publisher replaces one day at a time
CLUSTER BY tail_number
OPTIONS (description = 'Frontier flight plan per aircraft. History from fact_flights; new days are loaded by the publisher before it sends flights.');

-- ---------------------------------------------------------------- each plane's next flight and the flights after it
-- Used for the history and for new days, so both follow exactly the same rules.
CREATE OR REPLACE TABLE FUNCTION `group-2-flight-airline-ops.Flight_Data_v1.plane_rotation`(first_day DATE, last_day DATE) AS (
  WITH plan AS (
    SELECT *,
      DATETIME_ADD(DATETIME(flight_date), INTERVAL DIV(sched_dep_time, 100) * 60 + MOD(sched_dep_time, 100) MINUTE) AS dep_at,
      DATETIME_ADD(DATETIME(flight_date), INTERVAL DIV(sched_arr_time, 100) * 60 + MOD(sched_arr_time, 100) MINUTE) AS arr_same_day
    FROM `group-2-flight-airline-ops.Flight_Data_v1.plane_plan`
    WHERE flight_date BETWEEN first_day AND last_day AND tail_number IS NOT NULL
  ),
  timed AS (    -- a night flight lands the next day; up to 2 hours "backwards" is only a time zone
    SELECT * EXCEPT (arr_same_day),
      IF(arr_same_day < DATETIME_SUB(dep_at, INTERVAL 120 MINUTE), DATETIME_ADD(arr_same_day, INTERVAL 1 DAY), arr_same_day) AS arr_at
    FROM plan
  ),
  linked AS (
    SELECT *,
      LEAD(flight_number)  OVER w AS next_flight_number,
      LEAD(origin)         OVER w AS next_origin,
      LEAD(dest)           OVER w AS next_dest,
      LEAD(sched_dep_time) OVER w AS next_dep_time,
      DATETIME_DIFF(LEAD(dep_at) OVER w, arr_at, MINUTE) AS ground_min
    FROM timed
    WINDOW w AS (PARTITION BY tail_number ORDER BY dep_at, flight_number)
  ),
  flagged AS (  -- a run of flights ends when the plane rests more than 5 hours: after that, delay is rarely handed on
    SELECT *,
      IFNULL(next_origin = dest AND ground_min BETWEEN 0 AND 300, FALSE) AS flies_on
    FROM linked
  ),
  runs AS (
    SELECT *, COUNTIF(NOT flies_on) OVER (PARTITION BY tail_number ORDER BY dep_at DESC, flight_number DESC) AS run
    FROM flagged
  )
  SELECT
    * EXCEPT (next_origin, after, run, next_flight_number, next_dest, next_dep_time, ground_min),
    IF(flies_on, next_flight_number, NULL) AS next_flight_number,
    IF(flies_on, next_dest, NULL)          AS next_dest,
    IF(flies_on, next_dep_time, NULL)      AS next_dep_time,
    IF(flies_on, ground_min, NULL)         AS ground_min,
    -- only the next 12 hours: by the fifth flight most of the effect has faded, and tomorrow has its own problems
    ARRAY(SELECT x FROM UNNEST(after) x WHERE x.dep_at <= DATETIME_ADD(arr_at, INTERVAL 12 HOUR)) AS later_flights
  FROM (
    SELECT *, ARRAY_AGG(STRUCT(flight_date, flight_number, origin, dest, sched_dep_time, dep_at))
                OVER (PARTITION BY tail_number, run ORDER BY dep_at, flight_number ROWS BETWEEN 1 FOLLOWING AND 12 FOLLOWING) AS after
    FROM runs
  )
);

-- ================================================================ second part: learn from the history
INSERT INTO `group-2-flight-airline-ops.Flight_Data_v1.plane_plan`
SELECT flight_date, carrier, tail_number, flight_number, origin, dest, sched_dep_time, sched_arr_time
FROM `group-2-flight-airline-ops.Flight_Data_v1.fact_flights`
WHERE carrier = 'F9' AND tail_number IS NOT NULL AND ingest_source = 'batch'
  AND flight_date NOT IN (SELECT DISTINCT flight_date FROM `group-2-flight-airline-ops.Flight_Data_v1.plane_plan`);

CREATE OR REPLACE TABLE `group-2-flight-airline-ops.Flight_Data_v1.delay_impact` AS
WITH flown AS (
  SELECT flight_date, tail_number, IFNULL(flight_number, -1) AS flight_number, origin, dest, sched_dep_time, arr_delay_min,
    is_cancelled OR is_diverted AS not_landed,
    IF(is_cancelled OR is_diverted, 0, IFNULL(late_aircraft_delay_min, 0)) AS knock_on_min
  FROM `group-2-flight-airline-ops.Flight_Data_v1.fact_flights`
  WHERE carrier = 'F9' AND tail_number IS NOT NULL AND ingest_source = 'batch'
),
later AS (                       -- for every late landing: the knock-on delay of the same plane in the next 12 hours
  SELECT f.arr_delay_min, r.ground_min, r.flights_left, r.later_min
  FROM (
    SELECT r.flight_date, r.tail_number, r.flight_number, r.origin, r.dest, r.sched_dep_time,
      ANY_VALUE(r.ground_min) AS ground_min, COUNT(*) AS flights_left, SUM(IFNULL(g.knock_on_min, 0)) AS later_min
    FROM `group-2-flight-airline-ops.Flight_Data_v1.plane_rotation`('2024-01-01', '2026-05-31') r, r.later_flights x
    LEFT JOIN flown g
      ON  g.tail_number = r.tail_number AND g.flight_date = x.flight_date AND g.origin = x.origin AND g.dest = x.dest
      AND g.sched_dep_time = x.sched_dep_time AND g.flight_number = IFNULL(x.flight_number, -1)
    WHERE r.flies_on
    GROUP BY 1, 2, 3, 4, 5, 6
  ) r
  JOIN flown f
    ON  f.tail_number = r.tail_number AND f.flight_date = r.flight_date AND f.origin = r.origin AND f.dest = r.dest
    AND f.sched_dep_time = r.sched_dep_time AND f.flight_number = IFNULL(r.flight_number, -1)
  WHERE NOT f.not_landed AND f.arr_delay_min >= 15
),
cases AS (
  SELECT
    RANGE_BUCKET(arr_delay_min, [30.0, 45, 60, 90, 120, 180]) AS late_band,
    RANGE_BUCKET(ground_min, [45, 60, 75, 90, 120])         AS ground_band,
    LEAST(flights_left, 4)                                  AS flights_left,   -- 4 = 4 or more
    later_min
  FROM later
),
exact AS (
  SELECT late_band, ground_band, flights_left, COUNT(*) AS cases, AVG(later_min) AS avg_min
  FROM cases GROUP BY 1, 2, 3
),
wider AS (                       -- for rare combinations: the same without the ground time
  SELECT late_band, flights_left, COUNT(*) AS cases, AVG(later_min) AS avg_min FROM cases GROUP BY 1, 2
)
SELECT
  late_band, ground_band, flights_left,
  ['15-29', '30-44', '45-59', '60-89', '90-119', '120-179', '180+'][OFFSET(late_band)]         AS minutes_late,
  ['under 45', '45-59', '60-74', '75-89', '90-119', '120-300'][OFFSET(ground_band)]            AS minutes_on_ground,
  IF(e.cases >= 30, e.cases, w.cases)                                                          AS past_cases,   -- how many cases the average is based on
  ROUND(IF(e.cases >= 30, e.avg_min, w.avg_min))                                               AS expected_later_min
FROM UNNEST(GENERATE_ARRAY(0, 6)) AS late_band
CROSS JOIN UNNEST(GENERATE_ARRAY(0, 5)) AS ground_band
CROSS JOIN UNNEST(GENERATE_ARRAY(1, 4)) AS flights_left
LEFT JOIN exact e USING (late_band, ground_band, flights_left)
LEFT JOIN wider w USING (late_band, flights_left);

-- ================================================================ the list the dashboard shows
CREATE OR REPLACE VIEW `group-2-flight-airline-ops.Flight_Data_v1.v_priority_planes` AS
WITH landed AS (
  SELECT *
  FROM `group-2-flight-airline-ops.Flight_Data_v1.fact_flights`
  WHERE flight_date >= '2026-06-01'      -- first streamed day; also keeps the scan small
    AND ingest_source = 'stream' AND carrier = 'F9'
    AND NOT is_cancelled AND NOT is_diverted AND arr_delay_min >= 15
  QUALIFY ROW_NUMBER() OVER (PARTITION BY event_id ORDER BY ingested_at) = 1
),
route AS (                       -- average people on a Frontier flight on this route, last 12 months of history
  SELECT origin, dest, SUM(passengers) / SUM(flights) AS people
  FROM `group-2-flight-airline-ops.Flight_Data_v1.route_passengers`
  WHERE carrier = 'F9' AND month BETWEEN '2025-06-01' AND '2026-05-01'
  GROUP BY origin, dest
),
plan AS (
  SELECT r.*, ARRAY_LENGTH(r.later_flights) AS flights_left,
    (SELECT SUM(route.people) FROM UNNEST(r.later_flights) x JOIN route USING (origin, dest)) AS people_later
  FROM `group-2-flight-airline-ops.Flight_Data_v1.plane_rotation`('2026-06-01', '2026-10-01') r
)
SELECT
  l.event_id, l.event_timestamp, l.flight_date, l.tail_number, l.flight_number,
  l.origin AS came_from, l.dest AS landed_at, l.arr_delay_min AS minutes_late,
  p.next_flight_number, p.next_dest, p.next_dep_time, p.ground_min,
  p.flights_left,                        -- in the next 12 hours. NULL = the plan for this flight is missing
  IF(p.flights_left = 0, 0, i.expected_later_min) AS expected_later_min,
  ROUND(p.people_later)                  AS people_later,
  p.later_flights,
  i.past_cases,
  b.swap_possible_pct,
  CASE WHEN p.flights_left IS NULL      THEN 'No plan'
       WHEN p.flights_left = 0          THEN 'No action'
       WHEN i.expected_later_min >= 180 THEN 'Act first'
       WHEN i.expected_later_min >= 60  THEN 'Watch'
       ELSE 'Low' END                    AS priority,
  IFNULL(b.advice, 'Too little history for advice') AS advice
FROM landed l
LEFT JOIN plan p
  ON  p.flight_date = l.flight_date AND p.tail_number = l.tail_number AND p.origin = l.origin AND p.dest = l.dest
  AND p.sched_dep_time = l.sched_dep_time AND IFNULL(p.flight_number, -1) = IFNULL(l.flight_number, -1)
LEFT JOIN `group-2-flight-airline-ops.Flight_Data_v1.delay_impact` i
  ON  i.late_band = RANGE_BUCKET(l.arr_delay_min, [30.0, 45, 60, 90, 120, 180])
  AND i.ground_band = RANGE_BUCKET(p.ground_min, [45, 60, 75, 90, 120])
  AND i.flights_left = LEAST(p.flights_left, 4)
LEFT JOIN `group-2-flight-airline-ops.Flight_Data_v1.dim_airport` a ON a.code = l.dest
LEFT JOIN `group-2-flight-airline-ops.Flight_Data_v1.airport_playbook` b ON b.airport = IFNULL(a.airport, l.dest);

-- ================================================================ did the ranking work? Checked when the day is over
-- Which later flights did the "Act first" planes fly, and how much knock-on delay did those really have? The same for an
-- equal number of planes picked by lateness alone. A later flight counts once, even if its plane landed late twice before it.
-- A day is checked only when the next day has also arrived, because night flights continue into it.
CREATE OR REPLACE VIEW `group-2-flight-airline-ops.Flight_Data_v1.v_priority_check` AS
WITH flown AS (
  SELECT flight_date, tail_number, flight_number, origin, dest, sched_dep_time,
    IF(is_cancelled OR is_diverted, 0, IFNULL(late_aircraft_delay_min, 0)) AS knock_on_min
  FROM `group-2-flight-airline-ops.Flight_Data_v1.fact_flights`
  WHERE flight_date >= '2026-06-01' AND ingest_source = 'stream' AND carrier = 'F9' AND tail_number IS NOT NULL
  QUALIFY ROW_NUMBER() OVER (PARTITION BY event_id ORDER BY ingested_at) = 1
),
ranked AS (
  SELECT event_id, flight_date, tail_number, later_flights, priority = 'Act first' AS act_first,
    ROW_NUMBER() OVER (PARTITION BY flight_date ORDER BY minutes_late DESC, event_id)
      <= COUNTIF(priority = 'Act first') OVER (PARTITION BY flight_date) AS latest
  FROM `group-2-flight-airline-ops.Flight_Data_v1.v_priority_planes`
),
later AS (                       -- one row per later flight
  SELECT r.flight_date, r.tail_number, x.dep_at, x.flight_number,
    LOGICAL_OR(r.act_first) AS after_act_first, LOGICAL_OR(r.latest) AS after_latest, ANY_VALUE(IFNULL(f.knock_on_min, 0)) AS knock_on_min
  FROM ranked r, r.later_flights x
  LEFT JOIN flown f
    ON  f.tail_number = r.tail_number AND f.flight_date = x.flight_date AND f.origin = x.origin AND f.dest = x.dest
    AND f.sched_dep_time = x.sched_dep_time AND IFNULL(f.flight_number, -1) = IFNULL(x.flight_number, -1)
  GROUP BY 1, 2, 3, 4
),
landings AS (
  SELECT flight_date, COUNT(*) AS late_landings, COUNTIF(act_first) AS act_first FROM ranked GROUP BY flight_date
)
SELECT
  flight_date, ANY_VALUE(late_landings) AS late_landings, ANY_VALUE(act_first) AS act_first,
  SUM(IF(after_act_first, knock_on_min, 0)) AS knock_on_after_act_first,
  SUM(IF(after_latest, knock_on_min, 0))    AS knock_on_after_latest,
  SUM(knock_on_min)                         AS knock_on_after_all
FROM later JOIN landings USING (flight_date)
WHERE flight_date < (SELECT MAX(flight_date) FROM flown)
GROUP BY flight_date;
