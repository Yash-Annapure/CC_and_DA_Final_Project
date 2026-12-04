"""Download BTS Reporting Carrier On-Time Performance monthly files into data/bts/ as gzipped CSV.

Usage: python download_bts.py [START YYYY-MM] [END YYYY-MM]    (default START .. END below)
Re-run safe: finished months are skipped. Output reads directly with pandas.read_csv
and loads directly into BigQuery (gzipped CSV).
After all months succeed, they are merged (one header) into data/ontime_START_END.csv.gz.
It sits outside data/bts/ so an ontime_*.csv.gz wildcard there never double-counts rows.
Older unified files in data/ are deleted, so only one unified file exists at a time.
"""
import gzip
import io
import shutil
import sys
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

URL = "https://transtats.bts.gov/PREZIP/On_Time_Reporting_Carrier_On_Time_Performance_1987_present_{y}_{m}.zip"
OUT = Path(__file__).parent / "data" / "bts"

# Period to download and unify (inclusive, YYYY-MM). Command-line args override these.
START = "2024-01"
END = "2026-05"


def months(start, end):
    (sy, sm), (ey, em) = (map(int, s.split("-")) for s in (start, end))
    for i in range(sy * 12 + sm - 1, ey * 12 + em):
        y, m0 = divmod(i, 12)
        yield y, m0 + 1


def fetch(y, m):
    dest = OUT / f"ontime_{y}_{m:02d}.csv.gz"
    if dest.exists():
        return f"skip {dest.name}"
    req = urllib.request.Request(URL.format(y=y, m=m), headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=600) as r:
        archive = zipfile.ZipFile(io.BytesIO(r.read()))
    if not (OUT / "readme.html").exists():  # BTS column dictionary, same in every zip
        (OUT / "readme.html").write_bytes(archive.read("readme.html"))
    csv_name = next(n for n in archive.namelist() if n.endswith(".csv"))
    tmp = dest.with_suffix(".part")  # atomic rename so a killed run never leaves a half file
    with archive.open(csv_name) as src, gzip.open(tmp, "wb", compresslevel=6) as dst:
        shutil.copyfileobj(src, dst)
    tmp.replace(dest)
    return f"ok   {dest.name} ({dest.stat().st_size / 1e6:.0f} MB)"


def unify(start, end):
    dest = OUT.parent / f"ontime_{start}_{end}.csv.gz"
    tmp = dest.with_suffix(".part")
    header = None
    with gzip.open(tmp, "wb", compresslevel=6) as dst:
        for y, m in months(start, end):
            with gzip.open(OUT / f"ontime_{y}_{m:02d}.csv.gz", "rb") as src:
                first = src.readline()
                if header is None:
                    header = first
                    dst.write(header)
                elif first != header:
                    raise ValueError(f"column mismatch in {y}-{m:02d}")
                shutil.copyfileobj(src, dst)
    for old in OUT.parent.glob("ontime_*_*.csv.gz"):
        if old != dest:
            old.unlink()
            print(f"deleted old {old.name}", flush=True)
    tmp.replace(dest)
    return f"ok   {dest.name} ({dest.stat().st_size / 1e6:.0f} MB)"


def safe_fetch(ym):
    try:
        return fetch(*ym)
    except Exception as e:
        return f"FAIL {ym[0]}-{ym[1]:02d}: {e}"


if __name__ == "__main__":
    start = sys.argv[1] if len(sys.argv) > 1 else START
    end = sys.argv[2] if len(sys.argv) > 2 else END
    OUT.mkdir(parents=True, exist_ok=True)
    failed = False
    with ThreadPoolExecutor(4) as pool:
        for line in pool.map(safe_fetch, months(start, end)):
            print(line, flush=True)
            failed |= line.startswith("FAIL")
    if failed:
        sys.exit("some months failed; re-run to retry before unifying")
    print(unify(start, end), flush=True)
