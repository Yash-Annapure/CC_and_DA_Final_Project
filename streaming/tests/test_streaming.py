"""Runs without any cloud access:  python -m pytest streaming/tests"""
import base64
import gzip
import io
import json

import pytest

import consumer
import publisher
from flight_schema import from_bts, validate

NOW = "2026-12-12T12:00:00+00:00"
RAW = {
    "FlightDate": "2026-06-01", "DayOfWeek": "1", "Reporting_Airline": "F9",
    "Flight_Number_Reporting_Airline": "1234", "Tail_Number": "N301FR",
    "Origin": "DEN", "OriginCityName": "Denver, CO", "OriginState": "CO",
    "Dest": "ATL", "DestCityName": "Atlanta, GA", "DestState": "GA",
    "CRSDepTime": "0659", "CRSArrTime": "1205", "DepDelay": "70.00", "ArrDelay": "75.00", "ArrDel15": "1.00",
    "TaxiOut": "15.00", "TaxiIn": "6.00", "AirTime": "150.00", "Distance": "1199.00",
    "Cancelled": "0.00", "Diverted": "0.00", "CancellationCode": "",
    "CarrierDelay": "75.00", "WeatherDelay": "0.00", "NASDelay": "0.00", "SecurityDelay": "0.00",
    "LateAircraftDelay": "0.00",
}
BLANK = dict.fromkeys(("DepDelay", "ArrDelay", "ArrDel15", "TaxiOut", "TaxiIn", "AirTime", "CarrierDelay",
                       "WeatherDelay", "NASDelay", "SecurityDelay", "LateAircraftDelay"), "")


def event(**raw):
    return from_bts({**RAW, **raw}, NOW)


# ---- cleaning rules

def test_clean_event_is_valid():
    e = event()
    assert validate(e) == []
    assert e["event_id"] == "2026-06-01|F9|1234|DEN|ATL|659"
    assert (e["sched_dep_hour"], e["is_arr_delayed_15"], e["carrier_delay_min"]) == (6, True, 75.0)


def test_on_time_flight_gets_zero_causes():
    e = event(**{**BLANK, "ArrDelay": "-5.00", "ArrDel15": "0.00"})
    assert e["carrier_delay_min"] == e["late_aircraft_delay_min"] == 0.0
    assert e["is_arr_delayed_15"] is False


def test_cancelled_flight_keeps_causes_empty():
    e = event(**{**BLANK, "Cancelled": "1.00", "CancellationCode": "B", "Tail_Number": ""})
    assert validate(e) == []
    assert (e["cancellation_reason"], e["carrier_delay_min"], e["tail_number"]) == ("Weather", None, None)


def test_midnight_2400_is_hour_zero():
    assert event(CRSDepTime="2400")["sched_dep_hour"] == 0


# ---- validation

@pytest.mark.parametrize("change, expected", [
    ({"flight_number": None}, "missing flight_number"),
    ({"arr_delay_min": "75"}, "arr_delay_min is not FLOAT64"),
    ({"is_cancelled": 1}, "is_cancelled is not BOOL"),
    ({"flight_date": "01.06.2026"}, "flight_date is not DATE"),
    ({"surprise": 1}, "unknown field surprise"),
    ({"sched_dep_time": 1275}, "sched_dep_time 1275 is not a clock time"),
    ({"arr_delay_min": 99999.0}, "arr_delay_min 99999.0 is not plausible"),
    ({"is_cancelled": True}, "a cancelled flight cannot have an arrival delay"),
    ({"event_id": "other"}, "event_id does not match the flight"),
])
def test_bad_events_are_named(change, expected):
    assert expected in validate({**event(), **change})


# ---- consumer service

class FakeBigQuery:
    def __init__(self, errors=()):
        self.errors, self.inserted = list(errors), []

    def insert_rows_json(self, table, rows, row_ids):
        self.inserted.append((table, rows[0], row_ids[0]))
        return self.errors


@pytest.fixture
def bq(monkeypatch):
    fake = FakeBigQuery()
    monkeypatch.setattr(consumer, "_client", fake)
    return fake


def push(payload):
    data = base64.b64encode(json.dumps(payload).encode()).decode()
    return consumer.app.test_client().post("/events", json={"message": {"data": data, "messageId": "1"}})


def test_valid_event_is_stored_once(bq):
    assert push(event()).status_code == 204
    (table, row, row_id), = bq.inserted
    assert table.endswith(".fact_flights")
    assert row["ingest_source"] == "stream" and row["ingested_at"]
    assert row_id == row["event_id"]


def test_invalid_event_is_rejected_and_not_stored(bq):
    assert push({**event(), "flight_number": None}).status_code == 400
    assert bq.inserted == []


@pytest.mark.parametrize("body", [None, {}, [], {"message": {}}, {"message": {"data": "%%%"}},
                                  {"message": {"data": base64.b64encode(b"not json").decode()}}])
def test_unreadable_message_is_rejected(bq, body):
    assert consumer.app.test_client().post("/events", json=body).status_code == 400
    assert bq.inserted == []


def test_failed_insert_asks_pubsub_to_retry(bq):
    bq.errors = [{"index": 0, "errors": ["boom"]}]
    assert push(event()).status_code == 500


@pytest.mark.parametrize("raw, alerts", [
    ({}, True), ({"ArrDelay": "59.00"}, False), ({"Reporting_Airline": "DL"}, False)])
def test_alert_only_for_very_late_frontier_planes(bq, capsys, raw, alerts):
    push(event(**raw))
    assert ("late plane alert" in capsys.readouterr().out) is alerts


class FakeCalls:
    """Records the procedures that are called; `broken` fails like BigQuery would."""
    checks = [{"check_name": "No day is missing", "passed": True, "found": "3 days"}]

    def __init__(self, broken=""):
        self.broken, self.called = broken, []

    def query(self, sql, job_config):
        self.called.append(sql)
        self.start = job_config.query_parameters[0].value
        return self

    def result(self):
        if self.broken and self.broken in self.called[-1]:
            raise RuntimeError("BigQuery failed")
        if "run_data_checks" in self.called[-1]:
            return self.checks
        return [{"days_refreshed": 1, "duplicates_removed": 5}]


def test_summary_refreshes_the_dashboard_after_the_summary(monkeypatch):
    fake = FakeCalls()
    monkeypatch.setattr(consumer, "_client", fake)
    answer = consumer.app.test_client().post("/summary")
    assert answer.status_code == 200 and answer.json == {
        "days_refreshed": 1, "duplicates_removed": 5, "checks": 1, "checks_failed": 0}
    assert [s.split(".")[-1].split("`")[0] for s in fake.called] == [
        "refresh_daily_summary", "refresh_dashboard", "run_data_checks"]
    assert str(fake.start) == consumer.STREAM_START


@pytest.mark.parametrize("broken", ["refresh_daily_summary", "refresh_dashboard", "run_data_checks"])
def test_failed_refresh_is_reported_so_the_scheduler_retries(monkeypatch, broken):
    monkeypatch.setattr(consumer, "_client", FakeCalls(broken))
    assert consumer.app.test_client().post("/summary").status_code == 500


def test_failed_data_check_is_logged_for_the_alert_but_not_retried(monkeypatch, capsys):
    fake = FakeCalls()
    fake.checks = [{"check_name": "A", "passed": True, "found": ""}, {"check_name": "B", "passed": False, "found": "5 repeats"}]
    monkeypatch.setattr(consumer, "_client", fake)
    answer = consumer.app.test_client().post("/summary")
    assert answer.status_code == 200 and answer.json["checks_failed"] == 1
    errors = [x for x in map(json.loads, capsys.readouterr().out.splitlines()) if x["severity"] == "ERROR"]
    assert errors == [{"severity": "ERROR", "message": "data check failed", "check": "B", "found": "5 repeats"}]


# ---- publisher

def month_file(*rows):
    lines = [",".join(RAW)] + [",".join(f'"{v}"' for v in {**RAW, **r}.values()) for r in rows]
    return io.BytesIO(gzip.compress("\n".join(lines).encode()))


def test_publisher_picks_one_day_in_departure_order():
    raw = month_file({"CRSDepTime": "1800"}, {"CRSDepTime": "0600"}, {"FlightDate": "2026-06-02"})
    assert [r["CRSDepTime"] for r in publisher.flights_of("2026-06-01", raw)] == ["0600", "1800"]


class FakeState:
    def __init__(self, day):
        self.text = json.dumps({"next_date": day})

    def exists(self):
        return True

    def download_as_text(self):
        return self.text

    def upload_from_string(self, text, content_type):
        self.text = text


@pytest.fixture
def state(monkeypatch):
    blob = FakeState("2026-06-30")
    monkeypatch.setattr(publisher, "bucket", lambda: type("B", (), {"blob": lambda self, name: blob})())
    monkeypatch.setattr(publisher, "open_month", lambda day: month_file({"FlightDate": day}))
    blob.plans, blob.sent = [], []
    monkeypatch.setattr(publisher, "record_sent", lambda day, count: blob.sent.append((day, count)))
    monkeypatch.setattr(publisher, "load_plan", lambda day, rows: blob.plans.append((day, len(rows))))
    return blob


def test_state_moves_to_next_day_after_publishing(state, monkeypatch):
    monkeypatch.setattr(publisher, "publish", lambda rows, rate: len(rows))
    publisher.publish_next_day()
    assert json.loads(state.text) == {"next_date": "2026-07-01"}


def test_plan_for_today_and_tomorrow_is_loaded_before_any_flight(state, monkeypatch):
    seen = []
    monkeypatch.setattr(publisher, "publish", lambda rows, rate: seen.extend(state.plans + state.sent) or len(rows))
    publisher.publish_next_day()
    assert seen == [("2026-06-30", 1), ("2026-07-01", 1), ("2026-06-30", 1)]  # two plans, then the number to be sent


def test_no_plan_is_needed_after_the_last_day(state, monkeypatch):
    state.text = json.dumps({"next_date": publisher.LAST_DAY})
    monkeypatch.setattr(publisher, "publish", lambda rows, rate: len(rows))
    publisher.publish_next_day()
    assert [day for day, _ in state.plans] == [publisher.LAST_DAY]


def test_nothing_is_sent_when_the_plan_fails(state, monkeypatch):
    def fail(day, rows):
        raise RuntimeError("load failed")
    monkeypatch.setattr(publisher, "load_plan", fail)
    monkeypatch.setattr(publisher, "publish", lambda rows, rate: pytest.fail("flights were sent without a plan"))
    with pytest.raises(RuntimeError):
        publisher.publish_next_day()
    assert json.loads(state.text) == {"next_date": "2026-06-30"}


def test_plan_holds_only_what_is_known_in_advance():
    def rows(*changes):
        return publisher.flights_of("2026-06-01", month_file(*changes))
    plan = publisher.plan_rows(rows({}, {"Reporting_Airline": "DL"}, {"Tail_Number": ""}))
    assert len(plan) == 1 and set(plan[0]) == set(publisher.PLAN_FIELDS)
    assert not any("delay" in f or "cancel" in f for f in plan[0])
    late = publisher.plan_rows(rows({"ArrDelay": "300.00", "DepDelay": "290.00"}))
    assert late == plan  # a delay must not change the plan


def test_state_stays_when_publishing_fails(state, monkeypatch):
    def fail(rows, rate):
        raise TimeoutError
    monkeypatch.setattr(publisher, "publish", fail)
    with pytest.raises(TimeoutError):
        publisher.publish_next_day()
    assert json.loads(state.text) == {"next_date": "2026-06-30"}
