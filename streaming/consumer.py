"""Cloud Run service group-2-flight-consumer.

POST /events   receives one flight from the Pub/Sub push subscription and adds it to fact_flights.
POST /summary  called by Cloud Scheduler; refreshes daily_summary for days that received new flights,
               then the small tables behind the dashboard, then checks the data.

The service is private: Cloud Run itself rejects callers without the invoker role.
"""
import base64
import binascii
import json
import os
from datetime import datetime, timezone

from flask import Flask, request
from google.cloud import bigquery

from flight_schema import validate

DATASET = os.environ.get("DATASET", "group-2-flight-airline-ops.Flight_Data_v1")
DASHBOARD = os.environ.get("DASHBOARD_DATASET", "group-2-flight-airline-ops.Flight_Dashboard_v2")
LOCATION = os.environ.get("BQ_LOCATION", "us-central1")
STREAM_START = os.environ.get("STREAM_START", "2026-06-01")  # first flight day that arrives by stream
ALERT_CARRIER = os.environ.get("ALERT_CARRIER", "F9")
ALERT_DELAY_MIN = 60  # same limit as v_delay_alerts

app = Flask(__name__)
_client = None


def bq():
    global _client
    if _client is None:
        _client = bigquery.Client(location=LOCATION)
    return _client


def log(severity, message, **fields):
    print(json.dumps({"severity": severity, "message": message, **fields}), flush=True)  # -> Cloud Logging


def read_event(envelope):
    return json.loads(base64.b64decode(envelope["message"]["data"], validate=True))


@app.get("/")
def health():
    return {"status": "ok"}


@app.post("/events")
def events():
    """2xx = stored, so Pub/Sub forgets the message. Anything else = Pub/Sub retries it, and after
    5 attempts moves it to the dead-letter topic, where it can be inspected."""
    try:
        event = read_event(request.get_json(silent=True))
    except (KeyError, TypeError, ValueError, binascii.Error):
        log("ERROR", "rejected: not a Pub/Sub message with JSON data")
        return {"error": "unreadable message"}, 400

    problems = validate(event)
    if problems:
        log("ERROR", "rejected: invalid flight", problems=problems)
        return {"error": "invalid flight", "problems": problems}, 400

    row = {**event, "ingest_source": "stream", "ingested_at": datetime.now(timezone.utc).isoformat()}
    # row_ids lets BigQuery drop a repeat that arrives within about a minute.
    # Later repeats are removed by refresh_daily_summary.
    errors = bq().insert_rows_json(f"{DATASET}.fact_flights", [row], row_ids=[event["event_id"]])
    if errors:
        log("ERROR", "BigQuery refused the row", event_id=event["event_id"], errors=str(errors))
        return {"error": "insert failed"}, 500

    if event["carrier"] == ALERT_CARRIER and (event.get("arr_delay_min") or 0) >= ALERT_DELAY_MIN:
        log("WARNING", "late plane alert", tail_number=event.get("tail_number"), airport=event["dest"],
            minutes_late=event["arr_delay_min"], event_id=event["event_id"])
    return "", 204


@app.post("/summary")
def summary():
    result = dict(next(iter(call(f"{DATASET}.refresh_daily_summary"))).items())
    log("INFO", "daily summary refreshed", **result)
    call(f"{DASHBOARD}.refresh_dashboard")  # second: the first one has just removed old repeats
    log("INFO", "dashboard tables refreshed")
    checks = [dict(row.items()) for row in call(f"{DATASET}.run_data_checks")]
    failed = [c for c in checks if not c["passed"]]
    for c in failed:  # Cloud Monitoring sends an email for this message. No 500: trying again would not repair the data.
        log("ERROR", "data check failed", check=c["check_name"], found=c["found"])
    log("INFO", "data checks done", checks=len(checks), failed=len(failed))
    return {**result, "checks": len(checks), "checks_failed": len(failed)}


def call(procedure):
    """Runs a stored procedure for the streamed days. An error becomes a 500, so Cloud Scheduler tries again."""
    return bq().query(
        f"CALL `{procedure}`(@start)",
        job_config=bigquery.QueryJobConfig(
            query_parameters=[bigquery.ScalarQueryParameter("start", "DATE", STREAM_START)]),
    ).result()
