-- Problem 2 – Knock-on chain: when in the day does Frontier fall behind the industry?
-- One plane flies several legs a day; a late arrival delays its next departure (LateAircraftDelay).
-- Per scheduled departure hour: Frontier vs the industry and vs Spirit (NK, same ultra-low-cost model),
-- the gap in points, the knock-on minutes per flight, and how many extra late flights per year the gap causes.
-- Read it top to bottom: knock-on minutes per flight build up through the day for everyone, but Frontier's
-- build faster (roughly double the industry's every hour), and Frontier's gap is largest on late-night flights.
WITH hourly AS (
  SELECT
    sched_dep_hour,
    COUNTIF(carrier = 'F9' AND NOT is_cancelled AND NOT is_diverted)                     AS f9_operated,
    COUNTIF(carrier = 'F9' AND is_arr_delayed_15)                                        AS f9_late,
    SUM(IF(carrier = 'F9', late_aircraft_delay_min, 0))                                  AS f9_knock_on_min,
    COUNTIF(carrier = 'NK' AND NOT is_cancelled AND NOT is_diverted)                     AS nk_operated,
    COUNTIF(carrier = 'NK' AND is_arr_delayed_15)                                        AS nk_late,
    COUNTIF(NOT is_cancelled AND NOT is_diverted)                                        AS all_operated,
    COUNTIF(is_arr_delayed_15)                                                           AS all_late,
    SUM(late_aircraft_delay_min)                                                         AS all_knock_on_min
  FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`
  GROUP BY sched_dep_hour
),
months AS (
  SELECT COUNT(DISTINCT DATE_TRUNC(flight_date, MONTH)) AS n
  FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`
)
SELECT
  sched_dep_hour,
  f9_operated                                                              AS f9_flights,
  ROUND(100 * f9_late / f9_operated, 1)                                    AS f9_pct_late_15,
  ROUND(100 * all_late / all_operated, 1)                                  AS industry_pct_late_15,
  ROUND(100 * nk_late / NULLIF(nk_operated, 0), 1)                         AS spirit_pct_late_15,
  ROUND(100 * f9_late / f9_operated - 100 * all_late / all_operated, 1)    AS f9_gap_pts,
  ROUND(f9_knock_on_min / f9_operated, 1)                                  AS f9_knock_on_min_per_flight,
  ROUND(all_knock_on_min / all_operated, 1)                                AS industry_knock_on_min_per_flight,
  ROUND((f9_late / f9_operated - all_late / all_operated) * f9_operated * 12 / months.n)
                                                                           AS extra_late_flights_per_year
FROM hourly CROSS JOIN months
WHERE f9_operated >= 1000            -- skip near-empty night hours (noise)
ORDER BY sched_dep_hour;
