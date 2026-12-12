"""Cloud Run job group-2-flight-downloader: fetches new US government (BTS) files straight into Cloud Storage.

  python cloud_download.py                      next flight months that BTS has published, and the newest passenger file
  python cloud_download.py --check 2026-09      downloads one stored month again and compares it; changes nothing

Started every Monday by Cloud Scheduler. BTS publishes a month about 7 weeks after it ends, so most runs find nothing new.
A stored flight month is never overwritten.
"""
import argparse
import gzip
import os
import sys
import tempfile
import urllib.error
from datetime import date, timedelta
from pathlib import Path

import download_bts
import download_t100

PROJECT = os.environ.get("PROJECT", "group-2-flight-airline-ops")
BUCKET = os.environ.get("BUCKET", "group-2-flight-airline-ops")
FLIGHTS, PASSENGERS = "incoming/ontime_{y}_{m:02d}.csv.gz", "reference/t100/t100_{y}.csv.gz"


def following(y, m):
    return (y + 1, 1) if m == 12 else (y, m + 1)


def newest_month(bucket):
    """(year, month) of the newest flight file in incoming/."""
    names = [b.name for b in bucket.list_blobs(prefix="incoming/ontime_")]
    if not names:
        sys.exit("no flight file in incoming/, so the next month is unknown")
    y, m = max(names).removeprefix("incoming/ontime_").removesuffix(".csv.gz").split("_")
    return int(y), int(m)


def fetch_flights(y, m):
    """The local file of one month, or None if BTS has not published it yet."""
    try:
        download_bts.fetch(y, m)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise
    return download_bts.OUT / f"ontime_{y}_{m:02d}.csv.gz"


def add_flights(bucket):
    y, m = following(*newest_month(bucket))
    while file := fetch_flights(y, m):
        name = FLIGHTS.format(y=y, m=m)
        bucket.blob(name).upload_from_filename(str(file), if_generation_match=0, checksum="crc32c")   # 0: only create
        print(f"stored {name} ({file.stat().st_size / 1e6:.0f} MB)")
        y, m = following(y, m)
    print(f"flights: {y}-{m:02d} is not published yet")


def refresh_passengers(bucket, today):
    """The file of the current year grows every month. It is replaced only by one that is not smaller."""
    y = (today - timedelta(days=150)).year                          # passenger data is published later than flight data
    download_t100.fetch(y)
    file, name = download_t100.OUT / f"t100_{y}.csv.gz", PASSENGERS.format(y=y)
    old = bucket.get_blob(name)
    size = file.stat().st_size
    if old and size < old.size * .99:
        sys.exit(f"passengers: the new file of {y} is smaller ({size} bytes, stored {old.size}); kept the old one")
    if old and lines(file.read_bytes()) == lines(old.download_as_bytes(raw_download=True)):
        print(f"passengers: {y} has no new rows")
        return
    bucket.blob(name).upload_from_filename(str(file), checksum="crc32c")
    print(f"stored {name} ({size / 1e6:.1f} MB)")


def lines(data):
    return gzip.decompress(data).count(b"\n")


def check(bucket, month):
    y, m = map(int, month.split("-"))
    file = fetch_flights(y, m)
    stored = bucket.blob(FLIGHTS.format(y=y, m=m)).download_as_bytes(raw_download=True)
    same = file is not None and gzip.decompress(file.read_bytes()) == gzip.decompress(stored)
    print(f"{month}: {lines(stored) - 1:,} flights stored; downloaded again from BTS: {'identical' if same else 'DIFFERENT'}")
    if not same:
        sys.exit(1)


def main(bucket=None, today=None, args=None):
    p = argparse.ArgumentParser()
    p.add_argument("--check", metavar="YYYY-MM")
    a = p.parse_args(args)
    if bucket is None:
        from google.cloud import storage
        bucket = storage.Client(project=PROJECT).bucket(BUCKET)
    with tempfile.TemporaryDirectory() as folder:
        download_bts.OUT = download_t100.OUT = Path(folder)
        if a.check:
            return check(bucket, a.check)
        add_flights(bucket)
        refresh_passengers(bucket, today or date.today())


if __name__ == "__main__":
    main()
