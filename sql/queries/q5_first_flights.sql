-- Decision 2 (monthly, station managers): where should Frontier protect the first flight of the day?
-- First flight = a plane's first operated flight of the day, scheduled 05:00-09:59. Late = LEFT 15+ min late.
-- Compared with the other 14 airlines' first flights at the same airport, so airport conditions cancel out.
-- rest_of_day columns: how often that plane's LATER flights arrive late, after a late vs an on-time start.
-- They show a link, not proof of cause: a bad-weather morning can also delay the afternoon.
WITH legs AS (
  SELECT
    flight_date, carrier, origin, sched_dep_hour, dep_delay_min,
    ROW_NUMBER() OVER (day ORDER BY sched_dep_time, flight_number)                   AS leg,
    COUNT(*) OVER day - 1                                                            AS later_flights,
    COUNTIF(is_arr_delayed_15) OVER day - IF(is_arr_delayed_15, 1, 0)                AS later_late
  FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`
  WHERE tail_number IS NOT NULL AND NOT is_cancelled AND NOT is_diverted
  WINDOW day AS (PARTITION BY carrier, tail_number, flight_date)
),
first_flights AS (
  SELECT *, dep_delay_min >= 15 AS left_late FROM legs WHERE leg = 1 AND sched_dep_hour BETWEEN 5 AND 9
),
days AS (
  SELECT COUNT(DISTINCT flight_date) AS n FROM first_flights
),
by_airport AS (
  SELECT
    origin,
    COUNTIF(carrier = 'F9')                                                          AS f9_first_flights,
    SAFE_DIVIDE(COUNTIF(carrier = 'F9' AND left_late), COUNTIF(carrier = 'F9'))      AS f9_late,
    SAFE_DIVIDE(COUNTIF(carrier != 'F9' AND left_late), COUNTIF(carrier != 'F9'))    AS others_late,
    SAFE_DIVIDE(SUM(IF(carrier = 'F9' AND left_late, later_late, 0)),
                SUM(IF(carrier = 'F9' AND left_late, later_flights, 0)))             AS f9_rest_late_after_late,
    SAFE_DIVIDE(SUM(IF(carrier = 'F9' AND NOT left_late, later_late, 0)),
                SUM(IF(carrier = 'F9' AND NOT left_late, later_flights, 0)))         AS f9_rest_late_after_on_time
  FROM first_flights
  GROUP BY GROUPING SETS ((origin), ())        -- () = all airports together
)
SELECT
  IFNULL(origin, 'ALL')                                                              AS airport,
  f9_first_flights,
  ROUND(100 * f9_late, 1)                                                            AS f9_pct_left_late,
  ROUND(100 * others_late, 1)                                                        AS others_pct_left_late,
  ROUND((f9_late - others_late) * f9_first_flights * 365 / days.n)                   AS extra_late_starts_per_year,
  ROUND(100 * f9_rest_late_after_late, 1)                                            AS f9_pct_rest_of_day_late_after_late_start,
  ROUND(100 * f9_rest_late_after_on_time, 1)                                         AS f9_pct_rest_of_day_late_after_on_time_start
FROM by_airport CROSS JOIN days
WHERE f9_first_flights >= 500
ORDER BY origin IS NOT NULL, extra_late_starts_per_year DESC
LIMIT 11;
