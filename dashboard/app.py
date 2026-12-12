"""Frontier Operations dashboard. Run: streamlit run app.py"""
import datetime as dt
import json
from pathlib import Path

import streamlit as st

import bq
import charts
import queries as q
import views

st.set_page_config(page_title="Frontier Operations", page_icon=":material/flight:", layout="wide")
S = st.session_state
S.scans = []
dark = st.context.theme.type == "dark"
css = ":root{" + "".join(f"--{k}:{v};" for k, v in charts.pal().items()) + "}" + Path(__file__).with_name("style.css").read_text()
st.html(f"<style>{css}</style>")

# ---- pages
pages = [("home", "Home"), ("overview", "Overview"), ("why", "Why we're late"), ("fuel", "Fuel"), ("passengers", "Passengers"),
         ("cost", "Cost"), ("whatif", "What if"), ("live", "Live"), ("ask", "Ask the data")]
for key, title in pages:
    views.PAGES[key] = st.Page(getattr(views, key), title=title, url_path=key, default=key == "home")
page = st.navigation([views.PAGES[k] for k, _ in pages], position="top")

# ---- sun and moon
with st.container(key="theme"):
    now = "Dark" if dark else "Light"
    icons = {"Light": ":material/light_mode:", "Dark": ":material/dark_mode:"}
    want = st.segmented_control("Light or dark", list(icons), default=now, format_func=icons.get, key=f"theme_{now}",
                                label_visibility="collapsed", required=True)
if want and want != now:
    # Streamlit has no theme API: store the choice where its own settings menu does (one key per page), then reload.
    paths = ["/"] + [f"/{k}" for k, _ in pages]  # Home is "/"
    st.html(f"<script>for (const p of {json.dumps(paths)}) localStorage.setItem('stActiveTheme-' + p + '-v2', "
            f"JSON.stringify('{want}')); location.reload();</script>", unsafe_allow_javascript=True)

# ---- filters (kept in the page address, so they survive a theme change and can be shared as a link)
if "names" not in S:
    S.names = dict(bq.run(q.AIRLINES).itertuples(index=False))
    o = bq.run(q.ORIGINS)
    S.first_day, S.newest_day = o.first_day.min().date(), o.last_day.max().date()
    # The history pages stop at the last complete month: three days of June must not be drawn as "June"
    after = S.newest_day + dt.timedelta(1)
    S.last_day = S.newest_day if after.day == 1 else S.newest_day.replace(day=1) - dt.timedelta(1)
    S.origins = sorted(o.origin, key=views.place)
first, last = S.first_day, S.last_day
everything = f"{first:%b %Y} to {last:%b %Y}"
periods = {everything: (first, last)}
for y in range(first.year, last.year + 1):
    periods[str(y)] = (max(first, dt.date(y, 1, 1)), min(last, dt.date(y, 12, 31)))
if S.newest_day > last:
    periods[f"{S.newest_day:%B %Y} so far"] = (last + dt.timedelta(1), S.newest_day)
periods["Last 12 months"] = (max(first, (last + dt.timedelta(1)).replace(year=last.year - 1)), last)
S.start, S.end, S.origin, S.peers = first, last, "All", []
if page.title not in ("What if", "Live"):
    with st.container(key="filters"):
        a, b, c, _ = st.columns([2, 2, 3, 2])
        chosen = a.selectbox("Period", [*periods, "Custom dates"], key="period", bind="query-params")
        S.origin = b.selectbox("Airport", ["All", *S.origins], key="airport", bind="query-params",
                               format_func=lambda x: f"All {len(S.origins)} airports" if x == "All" else views.place(x))
        if page.title in ("Overview", "Ask the data"):  # the other pages are about Frontier alone
            S.peers = c.multiselect("Compare Frontier with", [x for x in S.names if x != "F9"], key="compare", bind="query-params",
                                    format_func=views.airline, placeholder="All airlines")
        if chosen == "Custom dates":
            d = st.date_input("Dates", (first, last), first, S.newest_day)
            if len(d) < 2:
                st.info("Pick an end date.")
                st.stop()
            S.start, S.end = d
        else:
            S.start, S.end = periods[chosen]

try:
    page.run()
except Exception as e:
    if not type(e).__module__.startswith("google."):
        raise
    bq.log_error(f"Page {page.title} failed", e)
    st.error(f"BigQuery could not answer: {str(e)[:300]}")

st.html('<div class="gap"></div>')
with st.expander("How this was made"):
    views.table(["This page", ""], bq.cost_rows())
    for sql in dict.fromkeys(i["sql"] for i, _ in S.scans):
        st.code(sql, language="sql")
