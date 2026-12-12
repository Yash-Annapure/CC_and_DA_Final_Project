"""All SQL the dashboard runs. Field names come only from the whitelists here; user values go in as query parameters."""
P = "group-2-flight-airline-ops"
CLEAN = f"`{P}.Flight_Data_v1.Clean_data_v1`"
MV_AIRPORT = f"`{P}.Flight_Data_v1.mv_daily_carrier_airport`"
MV_HOUR = f"`{P}.Flight_Data_v1.mv_daily_carrier_hour`"
FUEL = f"`{P}.Flight_Data_v1.ref_jet_fuel_price`"
AIRCRAFT = f"`{P}.Flight_Data_v1.ref_aircraft`"
T100 = f"`{P}.Flight_Data_v1.t100_segment`"
LIVE = f"`{P}.Flight_Data_v1.live_flights`"
LIVE_ERR = f"`{P}.Flight_Data_v1.live_flights_errors`"
def dash(t): return f"`{P}.Flight_Dashboard.{t}`"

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


# every Frontier route at once: one scan, then every click on the map is answered from cache
ROUTES = f"""SELECT origin, dest, COUNT(*) AS flights,
       100 * SAFE_DIVIDE(COUNTIF(is_arr_delayed_15), COUNTIF(NOT is_cancelled AND NOT is_diverted)) AS late
FROM {CLEAN}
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
  FROM {CLEAN}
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
FROM {CLEAN}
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
FROM {CLEAN}
WHERE {DATES} AND carrier = @carrier AND origin = @origin AND dest = @dest
ORDER BY flight_date DESC, sched_dep_time LIMIT 500"""

# ---- deep dives
CHAIN_CONTAGION = f"""SELECT previous_leg_arrived AS grp, 100 * SUM(next_departs_late) / SUM(legs) AS value
FROM {dash('dash_chain_contagion')} WHERE (@carrier = 'All' OR carrier = @carrier) GROUP BY grp ORDER BY grp"""
CHAIN_BUFFER = f"""SELECT scheduled_ground_time AS grp, 100 * SUM(share_passed_on_sum) / SUM(late_inbound_legs) AS value
FROM {dash('dash_chain_buffer')} WHERE (@carrier = 'All' OR carrier = @carrier) GROUP BY grp ORDER BY grp"""
CHAIN_MORNING = f"""SELECT leg_of_day AS grp, morning AS series, 100 * SUM(departs_late) / SUM(legs) AS value
FROM {dash('dash_chain_morning')}
WHERE leg_of_day >= 2 AND (@carrier = 'All' OR carrier = @carrier)  -- leg 1 is what defines the two groups
GROUP BY grp, series ORDER BY grp"""
PROFILE = f"SELECT * FROM {dash('dash_carrier_profile')}"
CAUSES = f"""SELECT SUM(cancelled_weather) AS c_weather, SUM(cancelled_carrier) AS c_carrier, SUM(cancelled_nas) AS c_nas,
       SUM(weather_delay_min) AS d_weather, SUM(carrier_delay_min) AS d_carrier, SUM(nas_delay_min) AS d_nas,
       SUM(late_aircraft_delay_min) AS d_late_aircraft, SUM(security_delay_min) AS d_security
FROM {dash('dash_daily')}
WHERE {DATES} AND (@origin = 'All' OR origin = @origin) AND (@carrier = 'All' OR carrier = @carrier)"""

TAXI = f"""SELECT origin AS grp, SUM(taxi_queue_min) / 60 AS hours
FROM {dash('dash_daily')}
WHERE {DATES} AND (@carrier = 'All' OR carrier = @carrier)
GROUP BY grp ORDER BY hours DESC LIMIT 10"""
FUEL_MONTHLY = f"""SELECT DATE_TRUNC(price_date, MONTH) AS period, AVG(usd_per_gallon) AS value
FROM {FUEL} WHERE price_date BETWEEN @start AND @end GROUP BY period ORDER BY period"""
TAXI_COST = f"""WITH fuel AS (
  SELECT DATE_TRUNC(price_date, MONTH) AS month, AVG(usd_per_gallon) AS usd FROM {FUEL} GROUP BY month)
SELECT origin AS grp, SUM(taxi_queue_min * @gal_per_min * usd) / 1e6 AS value
FROM {dash('dash_daily')} JOIN fuel ON month = DATE_TRUNC(flight_date, MONTH)
WHERE {DATES} AND (@carrier = 'All' OR carrier = @carrier)
GROUP BY grp ORDER BY value DESC LIMIT 10"""

FLEET = f"""WITH tails AS (
  SELECT DISTINCT carrier, tail_number FROM {CLEAN} WHERE {DATES} AND {PEERS} AND tail_number IS NOT NULL)
SELECT t.carrier, a.model, a.year_built, COUNT(*) AS aircraft
FROM tails t JOIN {AIRCRAFT} a USING (tail_number)
WHERE a.seats >= 50 GROUP BY 1, 2, 3"""
AGE_LATE = f"""WITH f AS (
  SELECT IF(carrier = 'F9', 'Frontier', 'Other airlines') AS series, is_arr_delayed_15,
         EXTRACT(YEAR FROM flight_date) - a.year_built AS age
  FROM {CLEAN} JOIN {AIRCRAFT} a USING (tail_number)
  WHERE {DATES} AND {PEERS} AND NOT is_cancelled AND NOT is_diverted AND a.seats >= 50 AND a.year_built IS NOT NULL)
SELECT CASE WHEN age < 5 THEN '1. 0-4 yrs' WHEN age < 10 THEN '2. 5-9 yrs' WHEN age < 20 THEN '3. 10-19 yrs'
            ELSE '4. 20+ yrs' END AS grp, series, 100 * COUNTIF(is_arr_delayed_15) / COUNT(*) AS value
FROM f GROUP BY grp, series ORDER BY grp"""
PASSENGERS = f"""WITH pax AS (
  SELECT month_start AS month, carrier, origin, dest, SUM(passengers) AS passengers, SUM(seats) AS seats,
         SUM(departures_performed) AS deps
  FROM {T100} WHERE carrier = 'F9' GROUP BY 1, 2, 3, 4),
late AS (
  SELECT DATE_TRUNC(flight_date, MONTH) AS month, carrier, origin, dest, COUNTIF(is_arr_delayed_15) AS late_flights
  FROM {CLEAN} WHERE {DATES} AND carrier = 'F9' AND (@origin = 'All' OR origin = @origin) GROUP BY 1, 2, 3, 4)
SELECT origin, dest, SUM(late_flights) AS late_flights, SUM(passengers) AS passengers, SUM(seats) AS seats,
       SUM(deps) AS departures, SUM(late_flights * SAFE_DIVIDE(passengers, deps)) AS passengers_late
FROM late JOIN pax USING (month, carrier, origin, dest) GROUP BY 1, 2 ORDER BY passengers_late DESC"""

LIVE_KPI = f"""SELECT COUNT(*) AS n, MAX(received_at) AS newest,
       100 * SAFE_DIVIDE(COUNTIF(is_arr_delayed_15), COUNT(*)) AS late
FROM {LIVE} WHERE flight_date >= DATE_SUB(CURRENT_DATE(), INTERVAL 1 DAY)
  AND received_at >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 1 HOUR)"""
LIVE_FEED = f"""SELECT received_at, carrier, flight_number, origin, dest, arr_delay_min
FROM {LIVE} WHERE flight_date >= DATE_SUB(CURRENT_DATE(), INTERVAL 1 DAY) ORDER BY received_at DESC LIMIT 15"""
LIVE_REJECTED = f"""SELECT received_at, error FROM {LIVE_ERR}
WHERE received_at >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL 1 DAY) ORDER BY received_at DESC LIMIT 15"""

AIRLINES = f"SELECT carrier, carrier_name FROM {dash('dash_carriers')} ORDER BY carrier_name"
ORIGINS = f"SELECT origin, MIN(flight_date) AS first_day, MAX(flight_date) AS last_day FROM {MV_AIRPORT} WHERE carrier = 'F9' GROUP BY origin"
