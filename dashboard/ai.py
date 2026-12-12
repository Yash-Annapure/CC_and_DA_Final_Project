"""Plain-English question -> SQL with the smallest Gemini model on Vertex AI, then checked before it may run."""
import os
import re
import time

import streamlit as st

import bq
import queries as q

MODEL = os.getenv("GEMINI_MODEL", "gemini-3.1-flash-lite")
LOCATION = os.getenv("GEMINI_LOCATION", "global")
CAP = 100_000_000
LIMIT = 20
USD_PER_MIN = 80      # Frontier's reported cost of one gate-to-gate minute, Jan 2024 to Mar 2026: $79.64 (q4_cost_breakdown.sql); the Cost page slider starts here
ALLOWED = {"dash_daily", "dash_hourly", "dash_chain_contagion", "dash_chain_buffer", "dash_chain_morning",
           "dash_carrier_profile"}


@st.cache_data(ttl=3600, show_spinner=False)
def schema():
    lines = []
    for t in sorted(ALLOWED):
        cols = bq.client().get_table(f"{q.P}.{q.DASH}.{t}").schema
        lines.append(f"{q.dash(t)}: " + ", ".join(f"{c.name} {c.field_type}" for c in cols))
    return "\n".join(lines)


PROMPT = """You write BigQuery SQL for an airline operations dashboard. Return ONE SELECT statement and nothing else.
Use only these tables. Counts and sums are stored, so compute rates as 100 * SAFE_DIVIDE(SUM(x), SUM(y)).
Late arrival rate = late_15 / operated. Cancel rate = cancelled / flights. Frontier is carrier 'F9'.
Put the label column first and the numbers after it. LIMIT 50.
When you rank or compare groups by a rate, also return SUM(operated) AS number_of_flights (SUM(flights) AS number_of_flights for cancel rate), never an alias that is also a column name, and keep only groups with at least 100 of them: a rate from a few flights is luck. Filter flight_date when a period is mentioned.
The data covers {first} to {last}. "Latest", "now" or "last month" means the end of that range, not today.
Money, cost or losses: the only estimate is (SUM(carrier_delay_min) + SUM(late_aircraft_delay_min)) * {usd} from dash_daily, in a column named estimated_cost_usd; it assumes {usd} dollars per minute of delay the airline could control.
If these tables cannot answer the question, return SELECT 'why not, in one short sentence' AS cannot_answer.
{schema}
Question: {question}"""


@st.cache_data(ttl=3600, show_spinner=False)
def ask(question, first, last):
    from google import genai
    from google.genai import types
    t = time.time()
    g = genai.Client(vertexai=True, project=q.P, location=LOCATION)  # keep a name on it: an unnamed client closes mid-request
    r = g.models.generate_content(
        model=MODEL, contents=PROMPT.format(schema=schema(), question=question, usd=USD_PER_MIN, first=first, last=last),
        config=types.GenerateContentConfig(temperature=0, max_output_tokens=1000))
    u = r.usage_metadata
    return {"sql": clean(r.text or ""), "in": u.prompt_token_count or 0,
            "out": (u.candidates_token_count or 0) + (u.thoughts_token_count or 0),
            "seconds": time.time() - t, "at": time.time()}


def clean(text):
    return re.sub(r"^```\w*\s*|\s*```$", "", text.strip()).strip().rstrip(";")


def check(sql):
    """Return (bytes, None) if the SQL may run, else (0, reason). BigQuery itself says what it would touch."""
    if re.search(r"\b(AI|ML)\s*\.|EXTERNAL_QUERY", sql, re.I):
        return 0, "it calls a paid or external function"
    try:
        job = bq.dry_run(sql)
    except Exception as e:
        return 0, f"BigQuery rejected it: {str(e).split('prettyPrint=false: ')[-1][:200]}"
    return verdict(job.statement_type, job.referenced_tables or [], job.total_bytes_processed or 0)


def verdict(kind, refs, size):
    if kind != "SELECT":
        return 0, "it is not a single SELECT"
    bad = [t.table_id for t in refs
           if (t.project, t.dataset_id) != (q.P, q.DASH) or t.table_id not in ALLOWED]
    if bad:
        return 0, f"it reads a table that is not allowed: {', '.join(bad)}"
    if size > CAP:
        return 0, f"it would scan {size / 1e6:.0f} MB, over the 100 MB limit"
    return size, None
