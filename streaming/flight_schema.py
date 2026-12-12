"""The contract for one flight event, shared by the publisher and the consumer.

from_bts()  turns a raw BTS row into an event, with the same cleaning rules as Clean_data_v1.
validate()  returns the list of problems with an event (an empty list means it is valid).
"""
from datetime import date, datetime

# Column -> type, in the order of the fact_flights table.
COLUMNS = {
    "flight_date": "DATE", "day_of_week": "INT64", "carrier": "STRING", "flight_number": "INT64",
    "tail_number": "STRING", "origin": "STRING", "origin_city": "STRING", "origin_state": "STRING",
    "dest": "STRING", "dest_city": "STRING", "dest_state": "STRING", "sched_dep_time": "INT64",
    "sched_dep_hour": "INT64", "sched_arr_time": "INT64", "dep_delay_min": "FLOAT64",
    "arr_delay_min": "FLOAT64", "is_arr_delayed_15": "BOOL", "taxi_out_min": "FLOAT64",
    "taxi_in_min": "FLOAT64", "air_time_min": "FLOAT64", "distance_miles": "FLOAT64",
    "is_cancelled": "BOOL", "is_diverted": "BOOL", "cancellation_reason": "STRING",
    "carrier_delay_min": "FLOAT64", "weather_delay_min": "FLOAT64", "nas_delay_min": "FLOAT64",
    "security_delay_min": "FLOAT64", "late_aircraft_delay_min": "FLOAT64",
    "event_id": "STRING", "event_timestamp": "TIMESTAMP",
}
REQUIRED = ("flight_date", "carrier", "flight_number", "origin", "dest", "sched_dep_time",
            "is_cancelled", "is_diverted", "event_id", "event_timestamp")
CANCELLATION_REASONS = {"A": "Carrier", "B": "Weather", "C": "National Air System", "D": "Security"}
MAX_DELAY_MIN = 7 * 24 * 60  # the longest real delay in the history is about 3 days


def event_id(event):
    """The flight's natural key. The same flight always gets the same ID, so repeats can be recognised."""
    return "|".join(str(event[c]) for c in
                    ("flight_date", "carrier", "flight_number", "origin", "dest", "sched_dep_time"))


def _num(text):
    return float(text) if text not in ("", None) else None


def _int(text):
    return int(float(text)) if text not in ("", None) else None


def from_bts(row, published_at):
    """Raw BTS CSV row (dict of strings) -> event. Mirrors the SQL that builds Clean_data_v1."""
    cancelled, diverted = _num(row["Cancelled"]) == 1, _num(row["Diverted"]) == 1
    dep_time, late_15 = _int(row["CRSDepTime"]), _num(row["ArrDel15"])

    def cause(name):  # BTS leaves causes blank unless the flight was 15+ min late
        return None if cancelled or diverted else _num(row[name]) or 0.0

    event = {
        "flight_date": row["FlightDate"],
        "day_of_week": _int(row["DayOfWeek"]),
        "carrier": row["Reporting_Airline"] or None,
        "flight_number": _int(row["Flight_Number_Reporting_Airline"]),
        "tail_number": row["Tail_Number"] or None,
        "origin": row["Origin"] or None,
        "origin_city": row["OriginCityName"] or None,
        "origin_state": row["OriginState"] or None,
        "dest": row["Dest"] or None,
        "dest_city": row["DestCityName"] or None,
        "dest_state": row["DestState"] or None,
        "sched_dep_time": dep_time,
        "sched_dep_hour": None if dep_time is None else dep_time // 100 % 24,  # 2400 -> 0
        "sched_arr_time": _int(row["CRSArrTime"]),
        "dep_delay_min": _num(row["DepDelay"]),
        "arr_delay_min": _num(row["ArrDelay"]),
        "is_arr_delayed_15": None if late_15 is None else late_15 == 1,
        "taxi_out_min": _num(row["TaxiOut"]),
        "taxi_in_min": _num(row["TaxiIn"]),
        "air_time_min": _num(row["AirTime"]),
        "distance_miles": _num(row["Distance"]),
        "is_cancelled": cancelled,
        "is_diverted": diverted,
        "cancellation_reason": CANCELLATION_REASONS.get(row["CancellationCode"]),
        "carrier_delay_min": cause("CarrierDelay"),
        "weather_delay_min": cause("WeatherDelay"),
        "nas_delay_min": cause("NASDelay"),
        "security_delay_min": cause("SecurityDelay"),
        "late_aircraft_delay_min": cause("LateAircraftDelay"),
        "event_timestamp": published_at,
    }
    event["event_id"] = event_id(event)
    return event


def _has_type(value, kind):
    if kind == "BOOL":
        return isinstance(value, bool)
    if kind == "INT64":
        return isinstance(value, int) and not isinstance(value, bool)
    if kind == "FLOAT64":
        return isinstance(value, (int, float)) and not isinstance(value, bool)
    if not isinstance(value, str):
        return False
    try:
        if kind == "DATE":
            return date.fromisoformat(value).isoformat() == value
        if kind == "TIMESTAMP":
            return datetime.fromisoformat(value).tzinfo is not None
    except ValueError:
        return False
    return True


def validate(event):
    if not isinstance(event, dict):
        return ["event is not a JSON object"]
    problems = [f"missing {c}" for c in REQUIRED if event.get(c) in (None, "")]
    problems += [f"unknown field {c}" for c in event if c not in COLUMNS]
    problems += [f"{c} is not {kind}" for c, kind in COLUMNS.items()
                 if event.get(c) is not None and not _has_type(event[c], kind)]
    if problems:
        return problems  # the checks below need correct types

    for c in ("sched_dep_time", "sched_arr_time"):
        t = event.get(c)
        if t is not None and not (0 <= t <= 2400 and t % 100 < 60):
            problems.append(f"{c} {t} is not a clock time")
    for c in ("dep_delay_min", "arr_delay_min"):
        if abs(event.get(c) or 0) > MAX_DELAY_MIN:
            problems.append(f"{c} {event[c]} is not plausible")
    if event["is_cancelled"] and event.get("arr_delay_min") is not None:
        problems.append("a cancelled flight cannot have an arrival delay")
    if event["event_id"] != event_id(event):
        problems.append("event_id does not match the flight")
    return problems
