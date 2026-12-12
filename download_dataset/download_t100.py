"""Download BTS T-100 Domestic Segment (All Carriers): monthly passengers, seats and flights per airline and route.

Usage: python download_t100.py [YEAR ...]      (default: 2024 2025 2026)
Writes data/t100/t100_YYYY.csv.gz. The current year grows every month, so every run downloads again.
BTS has no direct file link for this table; the script fills in the form on the download page.
"""
import gzip
import html
import http.cookiejar
import io
import re
import sys
import urllib.parse
import urllib.request
import zipfile
from pathlib import Path

PAGE = "https://www.transtats.bts.gov/DL_SelectFields.aspx?gnoyr_VQ=GEE&QO_fu146_anzr=Nv4%20Pn44vr45"
OUT = Path(__file__).parent / "data" / "t100"
FIELDS = ["DEPARTURES_PERFORMED", "SEATS", "PASSENGERS", "CARRIER", "ORIGIN_AIRPORT_ID", "ORIGIN",
          "ORIGIN_CITY_NAME", "ORIGIN_STATE_ABR", "DEST_AIRPORT_ID", "DEST", "DEST_CITY_NAME",
          "DEST_STATE_ABR", "YEAR", "MONTH", "CLASS"]


def fetch(year):
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
    opener.addheaders = [("User-Agent", "Mozilla/5.0")]
    page = opener.open(PAGE, timeout=120).read().decode("utf-8", "replace")
    form = {n: html.unescape(v) for n, v in
            re.findall(r'<input type="hidden" name="([^"]+)"[^>]*value="([^"]*)"', page)}
    form.update(dict.fromkeys(FIELDS, "on"))
    form.update(cboGeography="All", cboYear=str(year), cboPeriod="All", btnDownload="Download")
    body = opener.open(urllib.request.Request(PAGE, urllib.parse.urlencode(form).encode()), timeout=600).read()
    if not body.startswith(b"PK"):
        raise ValueError("BTS did not return a zip file; the download page may have changed")
    archive = zipfile.ZipFile(io.BytesIO(body))
    data = archive.read(next(n for n in archive.namelist() if n.lower().endswith(".csv")))
    header = data.split(b"\n", 1)[0].decode().strip().replace('"', "").split(",")
    if header != FIELDS:  # the BigQuery load relies on this order
        raise ValueError(f"unexpected columns: {header}")
    dest = OUT / f"t100_{year}.csv.gz"
    dest.write_bytes(gzip.compress(data))
    return f"ok   {dest.name} ({dest.stat().st_size / 1e6:.1f} MB)"


if __name__ == "__main__":
    OUT.mkdir(parents=True, exist_ok=True)
    for y in sys.argv[1:] or ("2024", "2025", "2026"):
        print(fetch(y), flush=True)
