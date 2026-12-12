"""Simulates Frontier's live flight feed: publishes real, held-back BTS flights to Pub/Sub, one message each.

  python publisher.py --file ontime_2026_06.csv.gz --date 2026-06-01 --limit 10 --dry-run
  python publisher.py --next-day            (the Cloud Run job: publishes the next unpublished day)
  python publisher.py --date 2026-06-01 --plan-only     (only loads that day's flight plan)

Before the flights of a day are sent, Frontier's plan for that day and the next goes into the table plane_plan, as an
airline would know it in the morning: which aircraft flies what, and when. It holds no actual times or delays.

--next-day reads the day from gs://BUCKET/incoming/_state.json and moves it forward only after every
message was accepted. If a run fails, the next run repeats the same day; repeats carry the same event_id.
"""
import argparse
import csv
import gzip
import json
import os
import sys
import time
from datetime import date, datetime, timedelta, timezone

from flight_schema import from_bts

PROJECT = os.environ.get("PROJECT", "group-2-flight-airline-ops")
BUCKET = os.environ.get("BUCKET", "group-2-flight-airline-ops")
TOPIC = os.environ.get("TOPIC", "group-2-flight-events")
PLAN_TABLE = os.environ.get("PLAN_TABLE", "group-2-flight-airline-ops.Flight_Data_v1.plane_plan")
LOCATION = os.environ.get("BQ_LOCATION", "us-central1")
SENT_TABLE = os.environ.get("SENT_TABLE", "group-2-flight-airline-ops.Flight_Data_v1.sent_days")
PLAN_CARRIER = "F9"
PLAN_FIELDS = ("flight_date", "carrier", "tail_number", "flight_number", "origin", "dest", "sched_dep_time", "sched_arr_time")
FIRST_DAY, LAST_DAY = "2026-06-01", "2026-09-30"
STATE = "incoming/_state.json"


def bucket():
    from google.cloud import storage
    return storage.Client(project=PROJECT).bucket(BUCKET)


def open_month(day, path=None):
    """The month file that holds this day: a local file, or the copy in the bucket."""
    if path:
        return open(path, "rb")
    return bucket().blob(f"incoming/ontime_{day[:4]}_{day[5:7]}.csv.gz").open("rb")


def flights_of(day, raw, carrier=None, limit=None):
    """That day's raw rows in order of scheduled departure. Streams the file, so memory stays small."""
    with gzip.open(raw, "rt", encoding="utf-8", newline="") as text:
        rows = [r for r in csv.DictReader(text)
                if r["FlightDate"] == day and carrier in (None, r["Reporting_Airline"])]
    rows.sort(key=lambda r: int(r["CRSDepTime"] or 0))
    return rows[:limit]


def plan_rows(rows):
    """The planned part of Frontier's flights. Nothing that is only known afterwards may be in here."""
    events = (from_bts(r, None) for r in rows if r["Reporting_Airline"] == PLAN_CARRIER)
    return [{f: e[f] for f in PLAN_FIELDS} for e in events if e["tail_number"]]


def load_plan(day, rows):
    """Replaces that day's plan (one partition), so a repeated run cannot add it twice."""
    from google.cloud import bigquery
    plan = plan_rows(rows)
    if not plan:
        raise ValueError(f"no plan found for {day}")
    bigquery.Client(project=PROJECT, location=LOCATION).load_table_from_json(
        plan, f"{PLAN_TABLE}${day.replace('-', '')}",
        job_config=bigquery.LoadJobConfig(write_disposition="WRITE_TRUNCATE", create_disposition="CREATE_NEVER", autodetect=False, schema=[
            bigquery.SchemaField("flight_date", "DATE", "REQUIRED")] + [
            bigquery.SchemaField(f, "INT64" if f in ("flight_number", "sched_dep_time", "sched_arr_time") else "STRING")
            for f in PLAN_FIELDS[1:]]),
    ).result()
    print(f"loaded the plan for {day}: {len(plan)} flights")


def record_sent(day, count):
    """Notes how many flights are about to be sent. The morning check compares this with what was stored, so it is written
    first: if sending breaks off halfway, the numbers differ."""
    from google.cloud import bigquery
    bigquery.Client(project=PROJECT, location=LOCATION).load_table_from_json(
        [{"flight_date": day, "flights": count, "sent_at": datetime.now(timezone.utc).isoformat()}], SENT_TABLE,
        job_config=bigquery.LoadJobConfig(write_disposition="WRITE_APPEND", create_disposition="CREATE_NEVER", autodetect=False, schema=[
            bigquery.SchemaField("flight_date", "DATE", "REQUIRED"), bigquery.SchemaField("flights", "INT64", "REQUIRED"),
            bigquery.SchemaField("sent_at", "TIMESTAMP", "REQUIRED")]),
    ).result()


def publish(rows, rate=None):
    from google.cloud import pubsub_v1
    client = pubsub_v1.PublisherClient()
    topic = client.topic_path(PROJECT, TOPIC)
    futures = []
    for row in rows:
        event = from_bts(row, datetime.now(timezone.utc).isoformat())
        futures.append(client.publish(topic, json.dumps(event).encode(), event_id=event["event_id"]))
        if rate:
            time.sleep(1 / rate)
    for f in futures:
        f.result(timeout=120)  # raises if Pub/Sub did not accept the message
    return len(futures)


def publish_next_day(rate=None):
    state = bucket().blob(STATE)
    day = json.loads(state.download_as_text())["next_date"] if state.exists() else FIRST_DAY
    if day > LAST_DAY:
        print(f"replay complete: every day up to {LAST_DAY} is published")
        return
    rows = flights_of(day, open_month(day))
    if not rows:
        sys.exit(f"no flights found for {day}; state not moved")
    following = (date.fromisoformat(day) + timedelta(days=1)).isoformat()
    load_plan(day, rows)
    if following <= LAST_DAY:  # a night flight's next flight is in tomorrow's plan
        load_plan(following, flights_of(following, open_month(following), PLAN_CARRIER))
    record_sent(day, len(rows))
    count = publish(rows, rate)
    state.upload_from_string(json.dumps({"next_date": following}), content_type="application/json")
    print(f"published {count} flights for {day}; next day is {following}")


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--next-day", action="store_true", help="publish the next unpublished day, all airlines")
    p.add_argument("--date", help="publish this day (YYYY-MM-DD) without touching the replay state")
    p.add_argument("--file", help="local month file instead of the bucket")
    p.add_argument("--carrier", help="only this airline, e.g. F9")
    p.add_argument("--limit", type=int, help="at most this many flights")
    p.add_argument("--rate", type=float, help="messages per second (default: as fast as possible)")
    p.add_argument("--plan-only", action="store_true", help="with --date: load Frontier's flight plan, send no flights")
    p.add_argument("--dry-run", action="store_true", help="print the events instead of publishing")
    a = p.parse_args()
    if a.next_day == bool(a.date):
        p.error("choose either --next-day or --date")
    if a.next_day:
        if a.file or a.carrier or a.limit or a.dry_run or a.plan_only:
            p.error("--next-day always publishes a whole day; use --date for a partial run")
        return publish_next_day(a.rate)
    if a.plan_only:
        return load_plan(a.date, flights_of(a.date, open_month(a.date, a.file), PLAN_CARRIER))
    rows = flights_of(a.date, open_month(a.date, a.file), a.carrier, a.limit)
    if a.dry_run:
        for r in rows:
            print(json.dumps(from_bts(r, datetime.now(timezone.utc).isoformat())))
    else:
        print(f"published {publish(rows, a.rate)} flights for {a.date}")


if __name__ == "__main__":
    main()
