"""BigQuery access: every query is parameterised, size-capped, cached, and counted for the cost line."""
import datetime as dt
import json
import time

import pandas as pd
import streamlit as st
from google.cloud import bigquery

import queries as q

CAP = 1_000_000_000          # a query that would bill more than 1 GB is refused
USD_PER_TIB = 6.25           # BigQuery on-demand list price; the first 1 TiB a month is free


def log_error(where, error):
    """One line for Cloud Logging. The user sees a friendly message, so without this nobody would know it failed."""
    print(json.dumps({"severity": "ERROR", "message": f"{where}: {str(error)[:500]}"}), flush=True)


@st.cache_resource
def client():
    return bigquery.Client(project=q.P, location="us-central1")


def _param(name, v):
    if isinstance(v, (list, tuple)):
        return bigquery.ArrayQueryParameter(name, "STRING", list(v))
    kind = "DATE" if isinstance(v, dt.date) else "FLOAT64" if isinstance(v, (int, float)) else "STRING"
    return bigquery.ScalarQueryParameter(name, kind, v)


def _fetch(sql, params, cap):
    cfg = bigquery.QueryJobConfig(query_parameters=[_param(*p) for p in params], maximum_bytes_billed=cap)
    job = client().query(sql, job_config=cfg)
    df = job.result().to_dataframe(create_bqstorage_client=False)
    for c in df.columns:
        if str(df[c].dtype) == "dbdate":
            df[c] = pd.to_datetime(df[c])
        elif str(df[c].dtype) == "Int64":
            df[c] = df[c].astype("float64" if df[c].isna().any() else "int64")
    info = {"id": job.job_id, "mb": (job.total_bytes_processed or 0) / 1e6, "billed": job.total_bytes_billed or 0,
            "sec": (job.ended - job.started).total_seconds(), "at": f"{job.ended:%d %b %Y, %H:%M} UTC", "cache_hit": bool(job.cache_hit),
            "sql": sql, "params": [(k, ", ".join(v) if isinstance(v, tuple) else str(v)) for k, v in params]}
    return df, info, time.time()


@st.cache_data(ttl=3600, show_spinner="Asking BigQuery...")   # history changes monthly, so an hour-old answer is still right
def _cached(sql, params, cap):
    return _fetch(sql, params, cap)


@st.cache_data(ttl=25, show_spinner=False)
def _live(sql, params, cap):
    return _fetch(sql, params, cap)


def run(sql, cap=CAP, live=False, **params):
    """The result, with the BigQuery job that produced it in df.attrs["job"]."""
    key = tuple(sorted((k, tuple(v) if isinstance(v, list) else v) for k, v in params.items()))
    started = time.time()
    df, info, finished = (_live if live else _cached)(sql, key, cap)
    st.session_state.setdefault("scans", []).append((info, finished < started))
    df = df.copy()
    df.attrs["job"] = info
    return df


def job_url(job_id):
    return f"https://console.cloud.google.com/bigquery?project={q.P}&j=bq:us-central1:{job_id}&page=queryresults"


def dry_run(sql):
    """Free: BigQuery checks the query and reports its size without running it."""
    return client().query(sql, job_config=bigquery.QueryJobConfig(dry_run=True, use_query_cache=False))


@st.cache_data(ttl=60, show_spinner=False)
def tables():
    return {t.table_id for t in client().list_tables("Flight_Data_v1")}


def cost_rows():
    """What this page cost, one fact per row."""
    scans = st.session_state.get("scans", [])
    fresh = [i for i, cached in scans if not cached and not i["cache_hit"]]   # our cache, or BigQuery's own saved results
    billed = sum(i["billed"] for i in fresh)
    n, cached = len(scans), len(scans) - len(fresh)
    return [("Queries", f"{n}"),
            ("Answered from cache (free)", ("Yes" if cached else "No") if n == 1 else f"{cached} of {n}"),
            ("Read", f"{sum(i['mb'] for i in fresh):.1f} MB"),
            ("Billed", f"{billed / 1e6:.0f} MB, about ${billed / 2**40 * USD_PER_TIB:.5f}"),
            ("Free allowance", "First 1 TiB of queries each month"),
            ("Safety limit", "No query may read more than 1 GB")]

