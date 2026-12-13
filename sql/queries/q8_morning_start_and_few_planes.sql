-- Where does Frontier's passed-on delay start, and how many planes carry it? (Numbers for section 4 of the report.)
-- Read-only. Period: Jan 2024 - May 2026, flown flights only. "Others" = the other 14 airlines together.
-- passed_on_min = minutes late on landing that the same plane still had at its next departure, the same day.
--   It comes from the flight times, so it does not depend on the delay causes the airlines report themselves.
-- Values per action come from the what_if table (sql/warehouse/10_what_if.sql) at $79.64 per minute (q4).
CREATE TEMP TABLE legs AS
WITH flown AS (
  SELECT
    flight_date, carrier, tail_number, flight_number, origin, dest, sched_dep_time, dep_delay_min, arr_delay_min,
    late_aircraft_delay_min,
    carrier_delay_min + nas_delay_min + weather_delay_min + late_aircraft_delay_min  AS delay_min,
    DIV(sched_dep_time, 100) * 60 + MOD(sched_dep_time, 100)                         AS dep_minute,
    DIV(sched_arr_time, 100) * 60 + MOD(sched_arr_time, 100)                         AS arr_minute
  FROM `group-2-flight-airline-ops.Flight_Data_v1.fact_flights`
  WHERE flight_date BETWEEN '2024-01-01' AND '2026-05-31' AND ingest_source = 'batch' AND tail_number IS NOT NULL
    AND NOT is_cancelled AND NOT is_diverted AND dep_delay_min IS NOT NULL AND arr_delay_min IS NOT NULL
),
ordered AS (
  SELECT
    *,
    ROW_NUMBER() OVER plane                                      AS leg,
    COUNT(*) OVER (PARTITION BY carrier, tail_number, flight_date) AS legs_that_day,
    LAG(dest) OVER plane                                         AS prev_dest,
    dep_minute - LAG(arr_minute) OVER plane                      AS ground_min,
    LAG(arr_delay_min) OVER plane                                AS landed_late
  FROM flown
  WINDOW plane AS (PARTITION BY carrier, tail_number, flight_date ORDER BY sched_dep_time, flight_number)
)
SELECT
  *,
  IF(prev_dest = origin AND ground_min BETWEEN 30 AND 240,
     LEAST(GREATEST(dep_delay_min, 0), GREATEST(landed_late, 0)), 0)                 AS passed_on_min
FROM ordered;

-- Result 1: is the passed-on delay real? Our own measure next to the one the airlines report.
SELECT
  IF(carrier = 'F9', 'Frontier', 'Others')   AS airline,
  ROUND(AVG(passed_on_min), 1)               AS passed_on_min_per_flight,
  ROUND(AVG(late_aircraft_delay_min), 1)     AS reported_min_per_flight
FROM legs GROUP BY airline ORDER BY airline;

-- Result 2: planes with exactly 5 flights a day. How often does each flight leave 15+ minutes late?
SELECT
  leg                                                                                                  AS flight_of_the_day,
  ROUND(100 * COUNTIF(carrier = 'F9' AND dep_delay_min >= 15) / COUNTIF(carrier = 'F9'), 1)            AS frontier_pct_late,
  ROUND(100 * COUNTIF(carrier != 'F9' AND dep_delay_min >= 15) / COUNTIF(carrier != 'F9'), 1)          AS others_pct_late
FROM legs WHERE legs_that_day = 5 GROUP BY leg ORDER BY leg;

-- Result 3: share of Frontier's reported passed-on delay carried by the 13 worst planes of each day.
WITH planes AS (
  SELECT flight_date, tail_number, SUM(late_aircraft_delay_min) AS minutes,
    ROW_NUMBER() OVER (PARTITION BY flight_date ORDER BY SUM(late_aircraft_delay_min) DESC, tail_number) AS place
  FROM legs WHERE carrier = 'F9' GROUP BY flight_date, tail_number
)
SELECT
  ROUND(COUNT(*) / COUNT(DISTINCT flight_date))                     AS planes_per_day,
  ROUND(100 * SUM(IF(place <= 13, minutes, 0)) / SUM(minutes), 1)   AS pct_of_delay_on_13_worst_planes
FROM planes;

-- Result 4: which airports cause Frontier's extra delay (airports with 1,000+ Frontier flights)?
WITH airports AS (
  SELECT origin, COUNTIF(carrier = 'F9') AS flights,
    (AVG(IF(carrier = 'F9', delay_min, NULL)) - AVG(IF(carrier != 'F9', delay_min, NULL))) * COUNTIF(carrier = 'F9') AS extra_min
  FROM legs GROUP BY origin HAVING flights >= 1000
)
SELECT origin,
  ROUND(100 * flights / SUM(flights) OVER (), 1)       AS pct_of_flights,
  ROUND(100 * extra_min / SUM(extra_min) OVER (), 1)   AS pct_of_extra_delay,
  ROUND(extra_min * 365 / 882 * 79.64 / 1e6, 1)        AS million_usd_per_year      -- 882 days in the period
FROM airports ORDER BY extra_min DESC LIMIT 5;

-- Result 5: first flights planned 05:00-09:59 that leave late, against other airlines at the same airport.
WITH airports AS (
  SELECT origin, COUNTIF(carrier = 'F9') AS flights,
    SAFE_DIVIDE(COUNTIF(carrier = 'F9' AND dep_delay_min >= 15), COUNTIF(carrier = 'F9'))     AS frontier,
    SAFE_DIVIDE(COUNTIF(carrier != 'F9' AND dep_delay_min >= 15), COUNTIF(carrier != 'F9'))   AS others
  FROM legs WHERE leg = 1 AND DIV(sched_dep_time, 100) BETWEEN 5 AND 9
  GROUP BY origin HAVING flights > 0 AND others IS NOT NULL
)
SELECT origin,
  ROUND(100 * frontier, 1)                                                                    AS frontier_pct_late,
  ROUND(100 * others, 1)                                                                      AS others_pct_late,
  ROUND(100 * (frontier - others) * flights / SUM((frontier - others) * flights) OVER (), 1)  AS pct_of_extra_late_starts
FROM airports ORDER BY pct_of_extra_late_starts DESC LIMIT 5;

-- Result 6: what is one action worth, if it works every time?
SELECT
  change,
  ROUND(actions_per_day, 1)                                                                          AS actions_per_day,
  ROUND(delay_min_avoided * 79.64 / 1e6, 1)                                                          AS million_usd_per_year,
  ROUND(delay_min_avoided * 79.64 / (actions_per_day * (DATE_DIFF(last_day, first_day, DAY) + 1)))   AS usd_per_action
FROM `group-2-flight-airline-ops.Flight_Dashboard_v2.what_if`
WHERE works_pct = 100 ORDER BY usd_per_action DESC;
