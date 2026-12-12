"""All SQL the dashboard runs. Field names come only from the whitelists here; user values go in as query parameters."""
P = "group-2-flight-airline-ops"
DASH = "Flight_Dashboard_v2"                              # small tables, refreshed daily from fact_flights
FLIGHTS = f"`{P}.Flight_Data_v1.fact_flights`"            # history (batch) + new flights (stream)
MV_AIRPORT = f"`{P}.Flight_Data_v1.mv_fact_daily_carrier_airport`"
MV_HOUR = f"`{P}.Flight_Data_v1.mv_fact_daily_carrier_hour`"
PAX = f"`{P}.Flight_Data_v1.route_passengers`"
PLAYBOOK = f"`{P}.Flight_Data_v1.airport_playbook`"
PRIORITY = f"`{P}.Flight_Data_v1.v_priority_planes`"
CHECK = f"`{P}.Flight_Data_v1.v_priority_check`"
DATA_CHECKS = f"`{P}.Flight_Data_v1.data_checks`"
DAILY = f"`{P}.Flight_Data_v1.daily_summary`"
FUEL = f"`{P}.Flight_Data_v1.frontier_fuel_monthly`"          # BTS fuel cost and consumption, monthly
STREAM_START = "2026-06-01"                               # first flight day that arrives through Pub/Sub
def dash(t): return f"`{P}.{DASH}.{t}`"

PEERS = "(IFNULL(ARRAY_LENGTH(@peers), 0) = 0 OR carrier = 'F9' OR carrier IN UNNEST(@peers))"  # an empty list reaches BigQuery as NULL
DATES = "flight_date BETWEEN @start AND @end"           # partition filter: only these months are read
WHERE = f"{DATES}\n  AND (@origin = 'All' OR origin = @origin)\n  AND {PEERS}"

METRICS = {  # label -> (SQL, unit)
    "Late arrivals (%)": ("100 * SAFE_DIVIDE(SUM(late_15), SUM(operated))", "%"),
    "On-time arrivals (%)": ("100 - 100 * SAFE_DIVIDE(SUM(late_15), SUM(operated))", "%"),
    "Cancelled (%)": ("100 * SAFE_DIVIDE(SUM(cancelled), SUM(flights))", "%"),
    "Controllable delay per flight (min)":
        ("SAFE_DIVIDE(SUM(carrier_delay_min) + SUM(late_aircraft_delay_min), SUM(operated))", " min"),
    "Weather delay per flight (min)": ("SAFE_DIVIDE(SUM(weather_delay_min), SUM(operated))", " min"),
    "Flights": ("SUM(flights)", ""),
}
HOUR_METRICS = ["Late arrivals (%)", "On-time arrivals (%)", "Flights"]  # the hourly view has no cancellation columns
DIMS = {
    "Airline": "carrier", "Month": "DATE_TRUNC(flight_date, MONTH)", "Weekday": "FORMAT_DATE('%u %a', flight_date)",
    "Hour of day": "sched_dep_hour", "Airport": "origin", "State": "origin_state",
}
SPLITS = {
    "Frontier vs others": "IF(carrier = 'F9', 'Frontier', 'Other airlines')",
    "Frontier only": "'Frontier'", "None": "'All airlines'", "Airline": "carrier",
}
GRAINS = ("MONTH", "WEEK", "DAY")

def explore(dim, metric, split):
    hour = dim == "Hour of day"
    if hour and metric not in HOUR_METRICS:
        raise ValueError(f"{metric} is not available by hour")
    where = (DATES + "\n  AND " + PEERS) if hour else WHERE
    if split == "Frontier only":
        where += "\n  AND carrier = 'F9'"
    return (f"SELECT {DIMS[dim]} AS grp,\n       {SPLITS[split]} AS series,\n       {METRICS[metric][0]} AS value, SUM(flights) AS n\n"
            f"FROM {MV_HOUR if hour else MV_AIRPORT}\nWHERE {where}\nGROUP BY grp, series\nHAVING n >= 100  -- a handful of flights makes a meaningless percentage\nORDER BY grp")

def summary(by, where=WHERE):
    """Headline figures, one row per `by` (a column, or a constant for one total row)."""
    return f"""SELECT {by} AS grp, SUM(flights) AS flights, SUM(operated) AS operated,
       100 * SAFE_DIVIDE(SUM(late_15), SUM(operated)) AS late,
       100 * SAFE_DIVIDE(SUM(cancelled), SUM(flights)) AS cancelled,
       SUM(carrier_delay_min) + SUM(late_aircraft_delay_min) AS ctrl_min,
       SAFE_DIVIDE(SUM(carrier_delay_min) + SUM(late_aircraft_delay_min), SUM(operated)) AS ctrl,
       SUM(late_15) AS late_n, SUM(cancelled) AS cancelled_n,
       SUM(carrier_delay_min) AS airline_min, SUM(late_aircraft_delay_min) AS plane_min
FROM {MV_AIRPORT}
WHERE {where}
GROUP BY grp"""

def trend(grain):
    if grain not in GRAINS:
        raise ValueError(grain)
    return f"""SELECT DATE_TRUNC(flight_date, {grain}) AS period,
       100 * SAFE_DIVIDE(SUM(late_15), SUM(operated)) AS all_late,
       100 * SAFE_DIVIDE(SUM(IF(carrier = 'F9', late_15, 0)), SUM(IF(carrier = 'F9', operated, 0))) AS f9_late
FROM {MV_AIRPORT}
WHERE {WHERE}
GROUP BY period ORDER BY period"""

SEGMENT = f"{DATES} AND carrier = @carrier AND (@origin = 'All' OR origin = @origin)"
HOURLY_LATE = f"""SELECT carrier, sched_dep_hour AS hour, SUM(operated) AS flights,
       100 * SAFE_DIVIDE(SUM(dep_late_15), SUM(operated)) AS value
FROM {dash('dash_hourly')}
WHERE {DATES} AND carrier IN UNNEST(@carriers)
GROUP BY carrier, hour HAVING flights >= 100 ORDER BY hour"""
CARRIER_MONTH = f"""SELECT carrier, DATE_TRUNC(flight_date, MONTH) AS month, 100 * SAFE_DIVIDE(SUM(late_15), SUM(operated)) AS late
FROM {MV_AIRPORT}
WHERE {DATES}
GROUP BY carrier, month ORDER BY month"""
MAP_WHERE = f"{DATES} AND carrier = 'F9'"

def controllable(grain):
    if grain not in GRAINS:
        raise ValueError(grain)
    return f"""SELECT DATE_TRUNC(flight_date, {grain}) AS period,
       SUM(carrier_delay_min) + SUM(late_aircraft_delay_min) AS minutes
FROM {MV_AIRPORT}
WHERE {DATES} AND carrier = 'F9' AND (@origin = 'All' OR origin = @origin)
GROUP BY period ORDER BY period"""

TOTAL = f"SELECT SUM(flights) AS n FROM {dash('dash_daily')}"

# every Frontier route at once: one scan, then every click on the map is answered from cache
ROUTES = f"""SELECT origin, dest, COUNT(*) AS flights,
       100 * SAFE_DIVIDE(COUNTIF(is_arr_delayed_15), COUNTIF(NOT is_cancelled AND NOT is_diverted)) AS late
FROM {FLIGHTS}
WHERE {DATES} AND carrier = 'F9'
GROUP BY origin, dest ORDER BY flights DESC"""

# cancellations per day by cause: the worst day for each cause is marked on the trend
BAD_DAYS = f"""SELECT flight_date, SUM(flights) AS flights, SUM(cancelled) AS cancelled,
       SUM(cancelled_weather) AS weather, SUM(cancelled_carrier) AS airline, SUM(cancelled_nas) AS traffic
FROM {dash('dash_daily')}
WHERE {DATES}
GROUP BY flight_date"""

# one real Frontier aircraft whose day started early and got later on every flight, mostly because the plane itself was late
PLANE_DAY = f"""WITH days AS (
  SELECT tail_number, flight_date,
         ARRAY_AGG(STRUCT(sched_dep_time, origin, dest, dep_delay_min, arr_delay_min,
                          IFNULL(late_aircraft_delay_min, 0) AS late_plane_min) ORDER BY sched_dep_time) AS legs
  FROM {FLIGHTS}
  WHERE {DATES} AND carrier = 'F9' AND NOT is_cancelled AND NOT is_diverted AND tail_number IS NOT NULL
  GROUP BY tail_number, flight_date),
best AS (
  SELECT * FROM days
  WHERE ARRAY_LENGTH(legs) BETWEEN 5 AND 6 AND legs[0].dep_delay_min <= 3 AND legs[0].arr_delay_min <= 0
    AND legs[ARRAY_LENGTH(legs) - 1].arr_delay_min BETWEEN 90 AND 240
    AND NOT EXISTS (SELECT 1 FROM UNNEST(legs) a WITH OFFSET i JOIN UNNEST(legs) b WITH OFFSET k ON k = i - 1
                    WHERE a.origin != b.dest OR a.arr_delay_min <= b.arr_delay_min
                       OR a.late_plane_min > b.arr_delay_min)
  ORDER BY (SELECT SUM(late_plane_min) FROM UNNEST(legs)) DESC LIMIT 1)
SELECT tail_number, flight_date, i, leg.* FROM best, UNNEST(legs) AS leg WITH OFFSET i ORDER BY i"""

# ---- drill-down below airport level: individual flights, always date + airline + airport filtered
DRILL_ROUTES = f"""SELECT dest, COUNT(*) AS flights,
       100 * SAFE_DIVIDE(COUNTIF(is_arr_delayed_15), COUNTIF(NOT is_cancelled AND NOT is_diverted)) AS late
FROM {FLIGHTS}
WHERE {DATES} AND carrier = @carrier AND origin = @origin
GROUP BY dest ORDER BY flights DESC"""
DRILL_FLIGHTS = f"""SELECT flight_date, flight_number, tail_number, sched_dep_time, dep_delay_min, arr_delay_min,
       CASE WHEN is_cancelled THEN CONCAT('Cancelled: ', IFNULL(cancellation_reason, 'unknown'))
            WHEN is_diverted THEN 'Diverted'
            WHEN NOT is_arr_delayed_15 THEN 'On time'
            ELSE (SELECT c.name FROM UNNEST([
              STRUCT('Late aircraft' AS name, late_aircraft_delay_min AS m), ('Airline', carrier_delay_min),
              ('Air traffic', nas_delay_min), ('Weather', weather_delay_min), ('Security', security_delay_min)]) c
              ORDER BY c.m DESC LIMIT 1) END AS outcome
FROM {FLIGHTS}
WHERE {DATES} AND carrier = @carrier AND origin = @origin AND dest = @dest
ORDER BY flight_date DESC, sched_dep_time LIMIT 500"""

# ---- deep dives
CHAIN_CONTAGION = f"""SELECT previous_leg_arrived AS grp, 100 * SUM(next_departs_late) / SUM(legs) AS value
FROM {dash('dash_chain_contagion')} WHERE (@carrier = 'All' OR carrier = @carrier) GROUP BY grp ORDER BY grp"""
CHAIN_MORNING = f"""SELECT leg_of_day AS grp, morning AS series, 100 * SUM(departs_late) / SUM(legs) AS value
FROM {dash('dash_chain_morning')}
WHERE leg_of_day >= 2 AND (@carrier = 'All' OR carrier = @carrier)  -- leg 1 is what defines the two groups
GROUP BY grp, series ORDER BY grp"""
CAUSES = f"""SELECT SUM(cancelled_weather) AS c_weather, SUM(cancelled_carrier) AS c_carrier, SUM(cancelled_nas) AS c_nas,
       SUM(weather_delay_min) AS d_weather, SUM(carrier_delay_min) AS d_carrier, SUM(nas_delay_min) AS d_nas,
       SUM(late_aircraft_delay_min) AS d_late_aircraft, SUM(security_delay_min) AS d_security
FROM {dash('dash_daily')}
WHERE {DATES} AND (@origin = 'All' OR origin = @origin) AND (@carrier = 'All' OR carrier = @carrier)"""

PASSENGERS = f"""WITH pax AS (
  SELECT month, origin, dest, passengers, seats, flights AS deps FROM {PAX} WHERE carrier = 'F9'),
late AS (
  SELECT DATE_TRUNC(flight_date, MONTH) AS month, origin, dest, COUNTIF(is_arr_delayed_15) AS late_flights
  FROM {FLIGHTS} WHERE {DATES} AND carrier = 'F9' AND (@origin = 'All' OR origin = @origin) GROUP BY 1, 2, 3)
SELECT origin, dest, SUM(late_flights) AS late_flights, SUM(passengers) AS passengers, SUM(seats) AS seats,
       SUM(deps) AS departures, SUM(late_flights * SAFE_DIVIDE(passengers, deps)) AS passengers_late
FROM late JOIN pax USING (month, origin, dest) GROUP BY 1, 2 ORDER BY passengers_late DESC"""

# ---- fuel: Frontier's monthly fuel bill (BTS), and its gate-to-gate minutes in the same months
FUEL_MONTHS = f"""WITH block AS (
  SELECT DATE_TRUNC(flight_date, MONTH) AS m, SUM(taxi_out_min + air_time_min + taxi_in_min) AS minutes
  FROM {FLIGHTS}
  WHERE {DATES} AND carrier = 'F9' AND NOT is_cancelled AND NOT is_diverted
  GROUP BY m)
SELECT DATE(f.year, f.month, 1) AS month, f.dom_usd_per_gallon AS price, f.dom_gallons_k * 1000 AS gallons,
       f.dom_cost_k_usd * 1000 AS cost, b.minutes  -- minutes from gate to gate; missing where flight data has not arrived
FROM {FUEL} f LEFT JOIN block b ON b.m = DATE(f.year, f.month, 1)
WHERE DATE(f.year, f.month, 1) BETWEEN DATE_TRUNC(@start, MONTH) AND @end
ORDER BY month"""
# Frontier's delay minutes per flight by cause, against all other airlines together
EXTRA_DELAY = f"""SELECT carrier = 'F9' AS f9, SUM(operated) AS operated,
       SUM(late_aircraft_delay_min) AS knock_on, SUM(nas_delay_min) AS traffic,
       SUM(carrier_delay_min) AS airline, SUM(weather_delay_min) AS weather
FROM {MV_AIRPORT}
WHERE {DATES} AND (@origin = 'All' OR origin = @origin)
GROUP BY f9"""

# ---- what usually works when a plane lands an hour late, per airport (history only)
SWAPS = f"""SELECT airport, late_planes_in_history AS n, swap_possible_pct AS swap, advice
FROM {PLAYBOOK} ORDER BY n DESC"""

# ---- what if: simulated by sql/warehouse/10_what_if.sql
WHAT_IF = f"SELECT * FROM {dash('what_if')}"

# ---- live: flights that arrived through Pub/Sub. A repeated message counts once (event_id).
STREAMED = f"flight_date >= '{STREAM_START}' AND ingest_source = 'stream'"
LIVE_DAYS = f"""SELECT flight_date, COUNT(DISTINCT event_id) AS flights, MAX(ingested_at) AS newest,
       100 * SAFE_DIVIDE(COUNT(DISTINCT IF(is_arr_delayed_15, event_id, NULL)),
                         COUNT(DISTINCT IF(NOT is_cancelled AND NOT is_diverted, event_id, NULL))) AS late,
       APPROX_QUANTILES(TIMESTAMP_DIFF(ingested_at, event_timestamp, MILLISECOND), 100)[OFFSET(50)] / 1000 AS seconds
FROM {FLIGHTS} WHERE {STREAMED}
GROUP BY flight_date ORDER BY flight_date DESC"""
LIVE_PRIORITY = f"""SELECT priority, expected_later_min AS later, tail_number, flight_number, came_from, landed_at, minutes_late,
       next_flight_number, next_dest, next_dep_time, ground_min, flights_left, people_later AS people, past_cases, swap_possible_pct AS swap, advice
FROM {PRIORITY} WHERE flight_date = @day ORDER BY later DESC, minutes_late DESC, event_id"""
LIVE_CHECK = f"""SELECT COUNT(*) AS days, SUM(act_first) AS planes, SUM(late_landings) AS landings,
       100 * SAFE_DIVIDE(SUM(knock_on_after_act_first), SUM(knock_on_after_all)) AS share,
       100 * SAFE_DIVIDE(SUM(knock_on_after_latest), SUM(knock_on_after_all)) AS share_latest
FROM {CHECK}"""
LIVE_FEED = f"""SELECT event_timestamp, carrier, flight_number, origin, dest, arr_delay_min, is_cancelled, is_diverted
FROM {FLIGHTS} WHERE {STREAMED} AND flight_date = @day ORDER BY ingested_at DESC LIMIT 15"""
LIVE_SUMMARY = f"""SELECT flight_date, MAX(IF(airline_group = 'Frontier', late_pct, NULL)) AS f9_late,
       MAX(IF(airline_group != 'Frontier', late_pct, NULL)) AS other_late,
       MAX(IF(airline_group = 'Frontier', knock_on_min / NULLIF(operated, 0), NULL)) AS f9_knock_on,
       MAX(IF(airline_group = 'Frontier', landed_60_late, NULL)) AS f9_very_late, MAX(computed_at) AS computed_at
FROM {DAILY} WHERE flight_date >= '{STREAM_START}' GROUP BY flight_date ORDER BY flight_date DESC LIMIT 7"""
LIVE_DATA_CHECKS = f"""SELECT checked_at, check_name, passed, found FROM {DATA_CHECKS}
WHERE checked_at = (SELECT MAX(checked_at) FROM {DATA_CHECKS}) ORDER BY passed, check_name"""

AIRLINES = f"SELECT carrier, airline_name FROM `{P}.Flight_Data_v1.dim_airline` ORDER BY airline_name"
STOPPED = f"""SELECT carrier, MAX(flight_date) AS last_day FROM {MV_AIRPORT} GROUP BY carrier
HAVING last_day < (SELECT DATE_SUB(MAX(flight_date), INTERVAL 14 DAY) FROM {MV_AIRPORT}) ORDER BY last_day"""
ORIGINS = f"SELECT origin, MIN(flight_date) AS first_day, MAX(flight_date) AS last_day FROM {MV_AIRPORT} WHERE carrier = 'F9' GROUP BY origin"
