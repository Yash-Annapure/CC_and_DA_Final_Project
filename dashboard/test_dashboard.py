"""Run: python test_dashboard.py        offline checks
        python test_dashboard.py dry    also validates every query in BigQuery by dry run (free)"""
import datetime as dt
import sys
from types import SimpleNamespace as NS

import ai
import queries as q

for bad in (lambda: q.explore("carrier; DROP", "Flights", "None"), lambda: q.explore("Hour of day", "Cancelled (%)", "None"), lambda: q.trend("x")):
    try:
        bad()
        raise SystemExit("a value outside the whitelist was accepted")
    except (KeyError, ValueError):
        pass

ok = NS(project=q.P, dataset_id=q.DASH, table_id="dash_daily")
assert ai.verdict("SELECT", [ok], 5e6) == (5e6, None)
assert ai.verdict("DELETE", [ok], 5e6)[1] and ai.verdict("SCRIPT", [ok], 1)[1]
assert ai.verdict("SELECT", [ok], 2e8)[1]
assert ai.verdict("SELECT", [NS(project=q.P, dataset_id="Flight_Data_v1", table_id="fact_flights")], 1)[1]
assert ai.verdict("SELECT", [NS(project="other", dataset_id=q.DASH, table_id="dash_daily")], 1)[1]
assert ai.check("SELECT AI.GENERATE('x')")[1] and ai.clean("```sql\nSELECT 1;\n```") == "SELECT 1"

if "dry" in sys.argv:
    import bq
    from google.cloud import bigquery
    client = bq.client()
    params = [bq._param(k, v) for k, v in dict(start=dt.date(2024, 1, 1), end=dt.date(2026, 5, 31), origin="DEN", dest="LAS", carrier="F9",
                                               peers=["NK"], carriers=["F9", "NK"],
                                               day=dt.date(2026, 6, 1)).items()]
    sqls = {k: v for k, v in vars(q).items() if isinstance(v, str) and v.lstrip().startswith(("SELECT", "WITH"))}
    sqls |= {f"summary {w[:9]}": q.summary("carrier", w) for w in (q.WHERE, q.SEGMENT + " ")} | {f"trend {g}": q.trend(g) for g in q.GRAINS} | {f"ctrl {g}": q.controllable(g) for g in q.GRAINS}
    sqls |= {f"{d}/{m}/{s}": q.explore(d, m, s) for d in q.DIMS for m in (q.HOUR_METRICS if d == "Hour of day" else q.METRICS) for s in q.SPLITS}
    big = []
    for name, sql in sqls.items():
        job = client.query(sql, job_config=bigquery.QueryJobConfig(dry_run=True, use_query_cache=False, query_parameters=params))
        big.append((job.total_bytes_processed, name))
    print(len(sqls), "queries valid. Largest:", [(n, f"{b / 1e6:.0f} MB") for b, n in sorted(big, reverse=True)[:5]])
    for sql, want in (("SELECT carrier, SUM(flights) FROM " + q.dash("dash_daily") + " GROUP BY 1", True), ("SELECT * FROM " + q.FLIGHTS, False),
                      ("SELECT query FROM `region-us-central1`.INFORMATION_SCHEMA.JOBS_BY_PROJECT", False),
                      ("DELETE FROM " + q.dash("dash_daily") + " WHERE TRUE", False), ("SELECT 1; SELECT 2", False)):
        assert (ai.check(sql)[1] is None) == want, (sql, ai.check(sql))
    print("AI guard ok")
print("ok")
