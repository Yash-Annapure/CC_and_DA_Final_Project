"""The pages. Every figure comes from a BigQuery query; the only typed-in ones are the cost per minute and the test results on the What if page."""
import datetime as dt
import json
import time
from collections import Counter
from html import escape
from pathlib import Path

import pandas as pd
import streamlit as st

import ai
import bq
import charts
import queries as q

S = st.session_state
PAGES = {}                  # filled by app.py, so one page can open another
RATE = ai.USD_PER_MIN       # dollars per minute of delay: starting value, changed on the Cost page

DEF = {
    "ontime": "Arrived less than 15 minutes after schedule, the US government standard. Cancelled and diverted flights are not counted.",
    "late": "Arrived 15 or more minutes after schedule.",
    "avg": "Every airline in the comparison added together, Frontier included.",
    "ctrl": "Caused by the airline itself, or by its own plane arriving late from an earlier flight. Delays reported as weather or air traffic are excluded, but the earlier flight may itself have been late for those reasons, so read this as an upper limit.",
    "people": "Estimate: late flights times the average number of passengers on that route in that month. Passenger numbers are published a few months late, so the newest months can be missing.",
    "cost": "Controllable minutes times the cost of one minute. Change the cost per minute on the Cost page.",
}


# ------------------------------------------------------------------ helpers
def _places():
    """Airport code -> (name, lat, lon). The state or code is added only where the city alone is ambiguous."""
    raw = json.loads(Path(__file__).with_name("geo").joinpath("airports.json").read_text())
    full, short = Counter(v[0] for v in raw.values()), Counter(v[0].split(",")[0] for v in raw.values())
    def name(code, city):
        city = city.replace("Dallas/Fort Worth", "Dallas Fort Worth")
        return f"{city.split(',')[0]} ({code})" if full[city] > 1 else city if short[city.split(",")[0]] > 1 else city.split(",")[0]
    return {c: (name(c, v[0]), v[1], v[2]) for c, v in raw.items()}


PLACES = _places()


def place(code):
    return PLACES.get(code, (code,))[0]


def airline(code):
    return S.names.get(code, code)


def f():
    """The filters, as query parameters."""
    return dict(start=S.start, end=S.end, origin=S.origin, peers=S.peers)


def dates():
    return dict(start=S.start, end=S.end)


def html(body):
    st.html(body)


def gap():
    html('<div class="gap"></div>')


def head(title, sub=None, level=st.header):
    level(title, anchor=False)
    if sub:
        html(f'<div class="mut">{sub}</div>')


def define(key, text):
    return f'<span class="def" tabindex="0">{text}<span class="tip">{DEF[key]}</span></span>'


def table(headers, rows, bold=None, text=()):
    """Read-only table. rows: lists of already formatted text. Columns in `text` are words, so they are left-aligned."""
    side = lambda i: ' style="text-align:left;padding-left:2rem"' if i in text else ""
    cell = lambda i, x: f"<td{side(i)}>{'<b>' if i == bold else ''}{escape(str(x))}{'</b>' if i == bold else ''}</td>"
    html('<table class="t"><thead><tr>' + "".join(f"<th{side(i)}>{escape(h)}</th>" for i, h in enumerate(headers)) + "</tr></thead><tbody>"
         + "".join("<tr>" + "".join(cell(i, x) for i, x in enumerate(r)) + "</tr>" for r in rows) + "</tbody></table>")


def rate():
    return S.get("rate") or RATE


@st.dialog("How this number is calculated", width="large")
def calc(title, meaning, equation, note, df):
    job = df.attrs["job"]
    st.subheader(title, anchor=False)
    st.write(meaning)
    html(f'<div class="eq">{escape(equation)}</div>')
    if note:
        html(f'<div class="mut">{escape(note)}</div>')
    st.markdown("**The query that produced it**")
    st.code(job["sql"], language="sql")
    if job["params"]:
        st.caption("With " + ", ".join(f"@{k} = {v or 'none'}" for k, v in job["params"]))
    st.caption(f"Run {job['at']}. " + ("BigQuery answered from its own cache. " if job["cache_hit"] else f"{job['mb']:.1f} MB read in {job['sec']:.1f} s. ")
               + f"Job {job['id'][:8]}.")
    st.link_button("Open this exact run in BigQuery", bq.job_url(job["id"]))


def calc_button(key, *args):
    if st.button("Show calculation", type="tertiary", key=f"calc_{key}"):
        calc(*args)


def selected_row(df, key, **kw):
    """Table whose cells can be clicked; returns the clicked row or None."""
    e = st.dataframe(df, hide_index=True, on_select="rerun", selection_mode="single-cell", key=key, **kw)
    return e.selection.cells[0][0] if e.selection.cells else None


def pct(label, d=1):
    return st.column_config.NumberColumn(label, format=f"%.{d}f%%")


# ------------------------------------------------------------------ Home
def _grain():
    days = (S.end - S.start).days
    return "MONTH" if days > 92 else "WEEK" if days > 21 else "DAY"


EVENT_NAMES = {("airline", 2024, 7): "IT outage", ("traffic", 2025, 11): "Government shutdown"}   # from public reporting


def _events():
    """The worst cancellation day for each cause, to mark on the trend."""
    d = bq.run(q.BAD_DAYS, **dates())
    rows = []
    for cause, words in (("airline", "airlines' own problems"), ("traffic", "air traffic control"), ("weather", "weather")):
        r = d.loc[d[cause].idxmax()]
        if not r[cause]:
            continue
        name = EVENT_NAMES.get((cause, r.flight_date.year, r.flight_date.month),
                               {"airline": "Airline problems", "traffic": "Air traffic control"}.get(cause)
                               or ("Winter storm" if r.flight_date.month in (12, 1, 2) else "Storm"))
        rows.append(dict(x=r.flight_date.replace(day=1), name=name,
                         text=f"{r.flight_date:%d %b %Y}: {100 * r.cancelled / r.flights:.1f}% of all flights cancelled, "
                              f"{100 * r[cause] / r.cancelled:.0f}% of them by {words}"))
    e = pd.DataFrame(rows, columns=["x", "name", "text"]).sort_values("x").reset_index(drop=True)
    return e.assign(n=(e.index + 1).astype(str))


def _gap_sentence(tr):
    """Compare the gap in the first and last year over the months both years have."""
    y0, y1 = tr.period.dt.year.min(), tr.period.dt.year.max()
    g = tr.assign(y=tr.period.dt.year, m=tr.period.dt.month, gap=tr.f9_late - tr.all_late)
    both = sorted(set(g[g.y == y0].m) & set(g[g.y == y1].m))
    if y0 == y1 or len(both) < 3:
        return ""
    a, b = (g[(g.y == y) & g.m.isin(both)].gap.mean() for y in (y0, y1))
    if min(a, b) <= 0:
        return ""
    m = [dt.date(2000, x, 1).strftime("%B") for x in (both[0], both[-1])]
    return (f"The gap is {'closing' if b < a else 'growing'}: {a:.1f} points in {m[0]} to {m[1]} {y0}, "
            f"{b:.1f} points in the same months of {y1}.")


def _route_map():
    """Frontier's busiest routes for the chosen dates and airport, with a small plane flying each one."""
    r = bq.run(q.ROUTES, **dates())
    r = r[r.origin.isin(PLACES) & r.dest.isin(PLACES) & r.late.notna()]
    if S.origin != "All":
        r = r[(r.origin == S.origin) | (r.dest == S.origin)]
    # one line per airport pair, both directions together; the share of late flights is weighted by flights
    r = r.assign(a=r[["origin", "dest"]].min(axis=1), b=r[["origin", "dest"]].max(axis=1), late_n=r.late * r.flights / 100)
    r = r.groupby(["a", "b"], as_index=False)[["flights", "late_n"]].sum()
    if r.empty:
        return
    r["late"] = 100 * r.late_n / r.flights
    for end in "ab":
        r[[f"{end}_lat", f"{end}_lon"]] = [PLACES[c][1:] for c in r[end]]
        r[f"{end}_name"] = r[end].map(place)
    r["name"] = r.a_name + " and " + r.b_name
    charts.flying_routes(r)
    html('<div class="mut" style="font-size:.9rem">Frontier\'s busiest routes in this period. Thicker lines carry more flights; hover a line for its numbers. '
         "The planes are an animation, not live positions.</div>")


START = [  # page -> (question, one line)
    ("overview", "Is Frontier late?", "On-time record against other airlines, month by month, and the airports that add the most delay."),
    ("why", "Why is it late?", "How one late plane makes its later flights late."),
    ("fuel", "What does delay burn?", "Frontier's fuel price and the extra fuel its delays burn."),
    ("passengers", "Who is affected?", "Passengers on late flights, by route."),
    ("cost", "What does it cost?", "Delay Frontier could control, priced per minute."),
    ("whatif", "What would help?", "A replay of past flights with one change at a time."),
    ("live", "What needs a decision now?", "Late planes from the live feed, ranked."),
]


def home():
    st.title("Why Frontier runs late, what it costs, and what to change", anchor=False)
    html(f'<div class="lead" style="max-width:none">One late Frontier plane delays the flights it makes after that. This dashboard shows how often that happens, what it costs and what helps, '
         f"using US government records of {int(bq.run(q.TOTAL).n[0]) / 1e6:.0f} million flights by {len(S.names)} airlines since {S.first_day:%B %Y}.</div>")
    _route_map()
    gap()
    head("Where to start")
    for row in (START[:4], START[4:]):
        for c, (key, title, text) in zip(st.columns(4, gap="large"), row):
            with c.container(key=f"start_{key}"):
                st.page_link(PAGES[key], label=title, icon=":material/arrow_forward:")
                st.write(text)
    stopped = [f"{airline(x.carrier)} until {x.last_day:%B %Y}" for x in bq.run(q.STOPPED).itertuples()]
    st.caption("Source: flight records the US government collects from 15 airlines, January 2024 on."
               + (f" Not every airline is in them to the end: {', '.join(stopped)}." if stopped else ""))


# ------------------------------------------------------------------ Overview
def overview():
    by = bq.run(q.summary("carrier"), **f())
    if "F9" not in set(by.grp):
        st.title("Overview", anchor=False)
        st.warning("Frontier has no flights for these filters. Try another airport or period.")
        return
    job = by.attrs["job"]
    by = by.sort_values("late", ascending=False)
    by.attrs["job"] = job
    fr = by[by.grp == "F9"].iloc[0]
    late_n, flown = int(by.late_n.sum()), int(by.operated.sum())
    ours, theirs = 100 - fr.late, 100 - 100 * late_n / flown
    group = "the selected airlines" if S.peers else "all airlines"
    grain = _grain()
    unit = grain.lower()
    trend = bq.run(q.trend(grain), **f())
    tr = trend.dropna()

    where = "" if S.origin == "All" else f" at {place(S.origin)}"
    st.title(f"Frontier is late more often than any other airline{where}" if by.grp.iloc[0] == "F9" and len(by) > 1 else
             f"Frontier is late more often than average{where}" if ours < theirs else f"Frontier is on time more often than average{where}", anchor=False)

    l, r = st.columns([3, 7], gap="large")
    with l:
        html(f'<div class="big">{ours:.1f}%</div><div class="lead">of Frontier flights {define("ontime", "arrive on time")}. '
             f'Across {define("avg", group)} it is <b>{theirs:.1f}%</b>.</div>')
        calc_button("ontime", "On-time arrivals", DEF["ontime"], f"100% - {int(fr.late_n):,} late / {int(fr.operated):,} flown = {ours:.1f}%",
                    f"{group.capitalize()}: 100% - {late_n:,} / {flown:,} = {theirs:.1f}%", by)
    with r:
        st.subheader("Flights arriving late", anchor=False, help=DEF["late"])
        other = "Selected airlines" if S.peers else "All airlines"
        long = tr.rename(columns={"period": "x", "f9_late": "Frontier", "all_late": other}).melt("x", ["Frontier", other], "series")
        p = charts.pal()
        bands, ev = [], None
        if grain == "MONTH":
            span = tr.period
            bands = [(a, b, "Summer") for y in range(S.start.year, S.end.year + 1)
                     for a, b in [(pd.Timestamp(y, 6, 1), pd.Timestamp(y, 8, 1))] if a >= span.min() and b <= span.max()]
            ev = _events()
        charts.lines(long, {"Frontier": p["f9"], other: p["peer"]}, time=True, peak="Frontier", bands=bands, events=ev)
        if ev is not None and len(ev):
            html('<div class="ev">' + "".join(f'<span title="{escape(t)}"><b>{n}</b> {escape(m)}</span>' for n, m, t in zip(ev.n, ev.name, ev.text)) + "</div>")
        if grain == "MONTH" and (s := _gap_sentence(tr)):
            st.write(s)

    worse = int((tr.f9_late > tr.all_late).sum())
    people = bq.run(q.PASSENGERS, **dates(), origin=S.origin).passengers_late.sum()
    with st.container(key="facts"):
        a, b, c = st.columns(3, gap="medium", divider=True)
        with a:
            html(f'<div class="fact"><b>{worse} of {len(tr)} {unit}s</b>Frontier had a higher share of late flights than {define("avg", "average")}</div>')
            calc_button("months", f"{unit.capitalize()}s with a higher share of late flights than average", f"In each {unit} we compare Frontier's share of late flights with {group} together.",
                        f"Higher in {worse} of {len(tr)} {unit}s", "", trend)
        with b:
            html(f'<div class="fact"><b>{f"{people / 1e6:.1f} million" if people else "-"}</b>{define("people", "passenger trips")} on late Frontier flights</div>')
        with c:
            html(f'<div class="fact"><b>${fr.ctrl_min * rate() / 1e6:,.0f} million</b>{define("cost", "estimated cost at most")}, at ${rate()} a minute</div>')
            calc_button("cost", "Estimated cost", DEF["cost"], f"{int(fr.ctrl_min):,} minutes x ${rate()} = ${fr.ctrl_min * rate() / 1e6:,.0f} million",
                        f"{int(fr.airline_min):,} from the airline + {int(fr.plane_min):,} from late planes", by)

    gap()
    m = bq.run(q.summary("origin", q.MAP_WHERE), **dates()).dropna(subset=["late"])
    avg = 100 * m.late_n.sum() / m.operated.sum()
    worst = m.loc[((m.late - avg) * m.operated).idxmax()].grp
    sel = S.get("map_pick") or (S.origin if S.origin in set(m.grp) else worst)
    if sel not in set(m.grp):
        sel = worst
    head(f"{place(worst)} adds the most delay", f"Flights from {place(worst)} add the most delay beyond Frontier's average. Click any airport.")
    l, r = st.columns([7, 3], gap="large")
    with l:
        pts = pd.DataFrame([dict(code=x.grp, name=place(x.grp), lat=PLACES[x.grp][1], lon=PLACES[x.grp][2], flights=float(x.flights), late=float(x.late))
                            for x in m.itertuples() if x.grp in PLACES and PLACES[x.grp][1]])
        hit = charts.airport_map(pts, sel, key="map")
        html('<div class="mut" style="font-size:.9rem">Circle size is flights; stronger orange is more often late.</div>')
        if hit and hit != S.get("map_pick"):
            S.map_pick = hit
            st.rerun()
    with r:
        x = m[m.grp == sel].iloc[0]
        st.subheader(place(sel), anchor=False)
        html(f"{int(x.flights):,} flights, <b>{x.late:.1f}% late</b>")
        routes = bq.run(q.ROUTES, **dates())
        table(["Busiest routes to", "Late"], [[place(t.dest), f"{t.late:.0f}%"] for t in routes[(routes.origin == sel) & routes.late.notna()].head(5).itertuples()])
        if st.button("See individual flights", type="tertiary"):
            S.drill, S.ask_tab = ["F9", sel], "Drill down"
            st.switch_page(PAGES["ask"])


# ------------------------------------------------------------------ Why we're late
def _clock(t):
    return f"{int(t) // 100}:{int(t) % 100:02d}"


def _late_words(m):
    m = int(m)
    return f"{-m} min early" if m < 0 else "on time" if m == 0 else f"{m} min late" if m < 60 else f"{m // 60} h {m % 60} min late"


def why():
    st.title("A late plane stays late", anchor=False)
    html('<div class="lead">Each plane flies several trips a day, so one delay is handed on to the next. This is a real one.</div>')
    tr = bq.run(q.trend("MONTH"), start=S.start, end=S.end, origin="All", peers=[]).dropna()
    worst = tr.loc[tr.f9_late.idxmax()].period                      # an example from around Frontier's worst month in the period
    d = bq.run(q.PLANE_DAY, start=max(S.start, (worst - pd.DateOffset(months=1)).date()), end=min(S.end, (worst + pd.offsets.MonthEnd(2)).date()))
    if len(d):
        html('<div style="height:1.2rem"></div>')
        end = int(d.arr_delay_min.iloc[-1])
        head("One plane, one day", f"Frontier aircraft {d.tail_number[0]}, {d.flight_date[0]:%d %B %Y}. Its first flight landed on time or early; "
                                   f"its last, {_late_words(end)}.")
        charts.plane_day(pd.DataFrame(dict(label=[f"{_clock(t)}   {place(o)} to {place(e)}" for t, o, e in zip(d.sched_dep_time, d.origin, d.dest)],
                                           late=d.arr_delay_min, late_plane=d.late_plane_min, text=[_late_words(x) for x in d.arr_delay_min])))
        p = charts.pal()
        html(f'<div class="ev"><span><span style="color:{p["bad"]}">&#9632;</span> Delay because the plane itself was late</span>'
             f'<span><span style="color:{p["bad2"]}">&#9632;</span> Delay from other causes</span></div>')

    p = charts.pal()
    cut = lambda x: x.assign(grp=x.grp.str[3:].str.replace(" min late", "").str.replace(" min", "").str.replace("under", "Under").str.replace("on time", "On time"))
    gap()
    l, r = st.columns(2, gap="large")
    with l:
        head("How late before the next flight is late too", "How often the next flight also leaves late, by minutes late on arrival")
        charts.columns(cut(bq.run(q.CHAIN_CONTAGION, carrier="F9")), fmt="{:.0f}%")
    with r:
        head("The first flight decides the day", "Later flights that leave late, by the plane's first flight")
        m = bq.run(q.CHAIN_MORNING, carrier="F9")
        name = {"First flight left late": "Started late", "First flight on time": "On time"}
        charts.lines(pd.DataFrame(dict(x=m.grp.map(lambda g: {2: "2nd", 3: "3rd", 7: "7th +"}.get(g, f"{g}th")), series=m.series.map(name), value=m.value)),
                     {"Started late": p["bad"], "On time": p["f9"]}, height=270)
    gap()
    w = bq.run(q.CAUSES, **dates(), origin=S.origin, carrier="F9").iloc[0]
    mins = {"Late plane": w.d_late_aircraft, "Airline": w.d_carrier, "Air traffic": w.d_nas, "Weather": w.d_weather}
    canc, total = (w.c_weather or 0) + (w.c_carrier or 0) + (w.c_nas or 0), sum(mins.values()) + (w.d_security or 0)
    if canc and total > 0:
        l, r = st.columns(2, gap="large")
        with l:
            head("Extreme weather is a small part")
            html(f'<div class="lead">Weather causes {100 * w.c_weather / canc:.0f}% of Frontier\'s cancellations, but only '
                 f'<b>{100 * w.d_weather / total:.1f}% of its delay minutes</b>.</div>'
                 '<div class="mut">Only extreme weather is reported as weather. Milder weather is counted under air traffic, and some hides in late planes.</div>')
        with r:
            html('<div class="mut">What causes Frontier\'s delay minutes</div>')
            charts.bars(pd.DataFrame(dict(grp=list(mins), value=[100 * v / total for v in mins.values()])), colors={"Weather": p["peer"]})
    st.caption("The airport filter applies only to the causes. The two charts in the middle always cover all the data.")


# ------------------------------------------------------------------ Cost
def cost():
    by = bq.run(q.summary("carrier"), **f())
    if "F9" not in set(by.grp):
        st.title("Cost", anchor=False)
        st.warning("Frontier has no flights for these filters.")
        return
    d = by.set_index("grp")
    fr = d.loc["F9"]
    st.title("Delay within Frontier's control has cost up to", anchor=False)
    l, r = st.columns([4, 6], gap="large", vertical_alignment="center")
    with r:
        st.slider("If one minute of delay costs (dollars)", 40, 150, RATE, key="rate", persist_state="session")
        html('<div class="mut">We start at $80: what Frontier reports for fuel, pilots, maintenance and aircraft leases per minute from gate to gate. A delayed minute at the gate burns less fuel, so it can cost less. Move it and every figure follows.</div>')
        calc_button("cost", "Estimated cost", DEF["cost"], f"{int(fr.ctrl_min):,} minutes x ${rate()} = ${fr.ctrl_min * rate() / 1e6:,.0f} million",
                    f"{int(fr.airline_min):,} from the airline + {int(fr.plane_min):,} from late planes", by)
    with l:
        html(f'<div class="big">${fr.ctrl_min * rate() / 1e6:,.0f}M</div>')
    gap()
    grain = _grain()
    head(f"Cost by {grain.lower()}", "Estimated, in millions of dollars")
    t = bq.run(q.controllable(grain), **dates(), origin=S.origin)
    charts.columns(pd.DataFrame(dict(grp=t.period, value=t.minutes * rate() / 1e6)), fmt="${:.1f}M", labels=len(t) <= 8,
                   axis_format="%b %y" if grain == "MONTH" else "%d %b")
    others = [c for c in d.sort_values("ctrl").index if c != "F9"]
    if others:
        gap()
        rival = st.selectbox("Compare with", others, index=others.index("NK") if "NK" in others else 0, format_func=airline, width=260)
        save = (fr.ctrl - d.ctrl[rival]) * fr.operated * rate() / 1e6
        html(f'<div class="lead">Matching {airline(rival)} would save up to <b>${save:,.0f} million</b>. It averages {d.ctrl[rival]:.1f} minutes of '
             f'{define("ctrl", "controllable delay")} per flight; Frontier averages {fr.ctrl:.1f}.</div>' if save > 0 else
             f'<div class="lead">No saving: {airline(rival)} does no better.</div>')


# ------------------------------------------------------------------ Fuel
FUEL_CAUSES = {"knock_on": "Late plane", "airline": "Airline", "traffic": "Air traffic", "weather": "Weather"}


def fuel():
    st.title("Fuel", anchor=False)
    m = bq.run(q.FUEL_MONTHS, **dates())
    both = m.dropna(subset=["minutes"])
    if both.empty:
        st.warning("No fuel data for these dates. The US government publishes it a few months late.")
        return
    gal_min, usd_gal = both.gallons.sum() / both.minutes.sum(), both.cost.sum() / both.gallons.sum()
    newest = m.iloc[-1]
    html(f'<div class="lead">What Frontier spends on fuel for its US flights, as it reports it to the US government every month, '
         f"{m.month.min():%B %Y} to {newest.month:%B %Y}.</div>")
    with st.container(key="facts"):
        a, b, c = st.columns(3, gap="medium", divider=True)
        a.html(f'<div class="fact"><b>${m.cost.sum() / 1e9:,.2f} billion</b>spent on fuel</div>')
        b.html(f'<div class="fact"><b>${usd_gal:.2f}</b>a gallon on average; ${newest.price:.2f} in {newest.month:%B %Y}</div>')
        c.html(f'<div class="fact"><b>{gal_min:.0f} gallons</b>burned a minute from gate to gate, about ${gal_min * usd_gal:.0f} of fuel</div>')
    gap()
    head("Price per gallon", "Frontier's average, by month")
    charts.columns(pd.DataFrame(dict(grp=pd.to_datetime(m.month), value=m.price)), fmt="${:.2f}", labels=len(m) <= 12, axis_format="%b %y")
    gap()
    d = bq.run(q.EXTRA_DELAY, **dates(), origin=S.origin).set_index("f9")
    if True in d.index and False in d.index:
        fr, rest = d.loc[True], d.loc[False]
        extra = {name: (fr[c] / fr.operated - rest[c] / rest.operated) * fr.operated for c, name in FUEL_CAUSES.items()}
        extra = {k: v for k, v in extra.items() if v > 0}
        total = sum(extra.values())
        head("Extra fuel burned by Frontier's extra delay", "Delay minutes per flight above the other airlines, times the fuel Frontier burns a minute. Millions of gallons.")
        l, r = st.columns([4, 6], gap="large", vertical_alignment="center")
        with l:
            html(f'<div class="big">{total * gal_min / 1e6:,.1f}M</div><div class="lead">gallons, about <b>${total * gal_min * usd_gal / 1e6:,.0f} million</b> of fuel, '
                 f"from {total / 1e6:,.1f} million extra delay minutes in this period.</div>")
        with r:
            charts.bars(pd.DataFrame(dict(grp=list(extra), value=[v * gal_min / 1e6 for v in extra.values()])), unit="M", fmt=",.1f")
    st.caption("Source: BTS fuel cost and consumption (domestic, scheduled flights) and our flight records for gate-to-gate minutes. "
               "A plane waiting at the gate burns less than one in the air, so the extra fuel is an upper limit. The airport filter applies only to the extra delay.")


# ------------------------------------------------------------------ Passengers
def passengers():
    st.title("Passengers", anchor=False)
    d = bq.run(q.PASSENGERS, **dates(), origin=S.origin)
    if d.empty:
        st.warning("No passenger data for these filters. It is published a few months late.")
        return
    html(f'<div class="big">{d.passengers_late.sum() / 1e6:.1f}M</div><div class="lead">{define("people", "passenger trips")} on late Frontier flights. '
         f"Planes were {100 * d.passengers.sum() / d.seats.sum():.0f}% full, with {d.passengers.sum() / d.departures.sum():.0f} people on a typical flight.</div>")
    gap()
    head("Routes with the most passengers on late flights", "Estimate: late flights times the average passengers on that route and month")
    t = d.head(15)
    charts.bars(pd.DataFrame(dict(grp=[f"{place(a)} to {place(b)}" for a, b in zip(t.origin, t.dest)], value=t.passengers_late)), unit="", fmt=",.0f")
    st.caption("Source: US government passenger counts per route and month (T-100), joined to our flight records.")


# ------------------------------------------------------------------ What if
CHANGES = {  # code in the what_if table -> (what changes, one action)
    "replace_worst": ("Another plane takes over from each \"Act first\" plane", "plane replaced"),
    "first_flights": ("First flights lose the delay the airline causes itself", "first flight saved"),
    "faster_turns": ("Late planes are ready 10 minutes faster", "faster stop"),
    "ground_time": ("Plan 15 more minutes at every short stop", "longer stop"),
}


def whatif():
    w = bq.run(q.WHAT_IF)
    x = w.iloc[0]
    st.title("A few actions at the right moment beat a slower timetable", anchor=False)
    html(f'<div class="lead">We replayed all {x.flights:,} Frontier flights from {x.first_day:%B %Y} to {x.last_day:%B %Y} and changed one thing at a time. '
         f'In reality, <b>{x.late_pct:.1f}%</b> arrived late.</div>')
    gap()
    works = st.segmented_control("If the action works this often", [25, 50, 75, 100], default=50, format_func=lambda v: f"{v}%", key="works", required=True)
    d = w[w.works_pct == works].set_index("change").loc[list(CHANGES)]
    per_action = d.delay_min_avoided / (d.actions_per_day * ((x.last_day - x.first_day).days + 1))
    l, r = st.columns([4, 8], gap="large")
    with l:
        head("Delay avoided per action", "Minutes, on all later flights of the plane together", st.subheader)
        charts.bars(pd.DataFrame(dict(grp=[CHANGES[c][1].capitalize() for c in d.index], value=per_action.values)), unit=" min", fmt=",.0f")
    with r:
        head("What changes in a year", f"Today {x.late_pct:.1f}% of flights are late", st.subheader)
        table(["", "Actions a day", "Late flights", "Fewer late flights", "Worth up to"],
              [[CHANGES[c][0], f"{v.actions_per_day:,.0f}", f"{v.new_late_pct:.1f}%", f"{v.late_flights_avoided:,.0f}", f"${v.delay_min_avoided * rate() / 1e6:,.0f}M"]
               for c, v in d.iterrows()])
        st.caption(f"Worth: avoided minutes at ${rate()} each, the price from the Cost page, before the cost of the action. A short stop is planned under 90 minutes. The last row is a timetable change, so the percentage does not apply to it.")
    gap()
    swaps = bq.run(q.SWAPS)
    share = (swaps.n * swaps.swap).sum() / swaps.n.sum()
    full = w[w.works_pct == 100].set_index("change")
    head("What we recommend")
    for i, (title, text) in enumerate([
            ("Protect the first flight of the day", f"About {full.actions_per_day['first_flights']:.0f} first flights a day leave late through the airline's own fault. Try standby crews and earlier maintenance checks there first."),
            ("Act on the planes the Live page marks", f"About {full.actions_per_day['replace_worst']:.0f} a day. For planes an hour or more late, another Frontier plane was there in up to {share:.0f}% of cases, if a crew was ready. So 25% above is more realistic than 100%."),
            ("Do not slow down the whole timetable", f"It takes {full.actions_per_day['ground_time']:,.0f} longer stops a day, {full.actions_per_day['ground_time'] * 15 / 60:,.0f} hours of plane time, and each stop avoids only {per_action['ground_time']:.0f} minutes of delay.")], 1):
        with st.container(key=f"rec{i}"):
            a, b = st.columns([1, 11], gap="medium")
            a.html(f'<div class="rank">{i}</div>')
            with b:
                st.subheader(title, anchor=False)
                st.write(text)
    gap()
    with st.expander("How the replay works, and its limits"):
        st.markdown("""
- **Rule:** a plane needs 46 minutes on the ground. Planned time above that absorbs delay; the rest is passed on to the next flight.
- **Test:** the 46 minutes come from January 2024 to May 2025. For the months after that, June 2025 to September 2026, the rule predicts 46.3 minutes passed on per late landing. The airline reported 44.6.
- **Added ground time** counts for 70%, because that is what comparable flights showed.
- **Assumptions matter little:** with 41 or 51 minutes instead of 46, the first two actions still avoid the most delay.
- **Limits:** this shows what happens if an action works, not that it can be done. Crews, gates and the cost of the actions are not in the data. We have not tested these actions at an airline.""")


# ------------------------------------------------------------------ Ask the data
PRESETS = {
    "Which airlines are most delayed?": ("Airline", "Late arrivals (%)", "None", "Bars"),
    "Which airports delay Frontier most?": ("Airport", "Late arrivals (%)", "Frontier only", "Bars"),
    "What time of day has the most delays?": ("Hour of day", "Late arrivals (%)", "Frontier vs others", "Line"),
    "Which airlines cancel most?": ("Airline", "Cancelled (%)", "None", "Bars"),
}


def _view(dim, metric, split, kind, top=10):
    """One chart from the whitelisted query builder."""
    params = {k: v for k, v in f().items() if not (dim == "Hour of day" and k == "origin")}
    df = bq.run(q.explore(dim, metric, split), **params).dropna(subset=["value"])
    unit = q.METRICS[metric][1]
    if df.empty:
        st.warning("No flights match these filters.")
        return
    p = charts.pal()
    if dim == "Airline":
        df["grp"] = df.grp.map(airline)
    if dim in ("Airport", "State"):
        if metric != "Flights":                                     # a tiny airport can top a percentage ranking by luck
            df = df[df.n >= df.groupby("series").n.transform("sum") * .005]
        df = df[df.grp.isin(df.groupby("grp").value.max().nlargest(top).index)]
    if dim == "Airport":
        df["grp"] = df.grp.map(place)
    if dim == "Weekday":
        df["grp"] = df.grp.str[2:]
    if dim == "Hour of day":                                        # the few flights in the small hours only add noise
        df = df[df.n >= df.groupby("series").n.transform("max") * .02]
    if split == "Airline" and dim != "Airline":
        df["series"] = df.series.map(airline)
    series = list(dict.fromkeys(df.series))
    ordered = dim in ("Month", "Weekday", "Hour of day")
    flights = metric == "Flights"
    if kind == "Table" or len(series) > 3:
        if kind != "Table":
            st.info("More than three airlines are hard to read in one chart, so here is the table. Pick one or two airlines at the top.")
        wide = df.pivot_table(index="grp", columns="series", values="value", sort=False).reset_index().rename(columns={"grp": dim})
        number = st.column_config.NumberColumn(format="localized" if flights else "%.1f" + unit.replace("%", "%%"))
        st.dataframe(wide, hide_index=True, column_config={**{c: number for c in wide.columns[1:]},
                                                                    **({dim: st.column_config.DateColumn(format="MMM YYYY")} if dim == "Month" else {})})
        return df
    shades = iter([p["ink"], p["peer"], p["third"]])
    colors = {s: p["f9"] if s == "Frontier" else p["peer"] if s in ("Other airlines", "All airlines") else next(shades) for s in series}
    hours = lambda g: g.map(lambda h: f"{int(h)}:00") if dim == "Hour of day" else g
    if kind == "Line":
        charts.lines(pd.DataFrame(dict(x=hours(df.grp), series=df.series, value=df.value)), colors, unit=unit, time=dim == "Month", height=320)
        return df
    for s in series:
        one = df[df.series == s]
        if len(series) > 1:
            st.subheader(s, anchor=False)
        if ordered:
            fmt = ("{:,.0f}" if flights or len(one) > 12 and unit == "%" else "{:,.1f}") + unit
            room = len(one) * max(len(fmt.format(v)) for v in one.value) * 8 < 1100          # no labels where they would overlap
            charts.columns(one.assign(grp=hours(one.grp)), fmt=fmt, labels=room, axis_format="%b %y" if dim == "Month" else None, color=colors[s], top=df.value.max())
        else:
            charts.bars(one, unit=unit, fmt=",.0f" if flights else ".1f", highlight="Frontier" if dim == "Airline" else None,
                        colors=dict.fromkeys(one.grp, colors[s]) if len(series) > 1 else None, top=df.value.max())
    return df


def _asked():
    S.question, S.ask_new, S.preset = S.ask_text.strip(), True, None


def _answer(text):
    used = S.setdefault("ai_used", set())
    new = S.pop("ask_new", False)
    if text not in used and len(used) >= ai.LIMIT:
        st.warning(f"You have used all {ai.LIMIT} questions for this session.")
        return
    if not new and S.get("ai_failed") == text:          # do not call the model again on every rerun
        st.error("The AI model did not answer. The ready-made questions still work.")
        return
    started = time.time()
    try:
        with st.spinner("Gemini is writing the query..."):
            a = ai.ask(text, S.first_day, S.newest_day)
    except Exception as e:
        S.ai_failed = text
        bq.log_error("Gemini did not answer", e)
        st.error(f"The AI model did not answer ({str(e)[:200]}). The ready-made questions still work.")
        return
    used.add(text)
    size, problem = ai.check(a["sql"])
    st.header(text, anchor=False)
    l, r = st.columns([2, 1], gap="large")
    with l:
        html('<div class="mut">Gemini turned your question into this SQL</div>')
        st.code(a["sql"], language="sql", wrap_lines=True)
    with r:
        html('<div class="mut">Checked before running</div>')
        table(["", ""], [["Passed all checks", "No"]] if problem else
              [["Only reads data", "Passed"], ["Allowed tables only", "Passed"], ["Under 100 MB", f"{size / 1e6:.1f} MB"]])
    if problem:
        st.error(f"The query was not run: {problem}. Try asking in another way.")
    else:
        try:
            df = bq.run(a["sql"], cap=ai.CAP)
            if list(df.columns) == ["cannot_answer"]:
                st.info(f"The data cannot answer this: {df.iloc[0, 0]}")
                df = None
            elif "estimated_cost_usd" in df:
                st.caption(f"Estimated cost assumes ${ai.USD_PER_MIN} for each minute of delay Frontier could control, based on the costs Frontier reports.")
            nums = [] if df is None else [c for c in df.columns[1:] if pd.api.types.is_numeric_dtype(df[c])]
            if nums and 1 < len(df) <= 20 and df[df.columns[0]].is_unique:
                # several numbers: chart the one asked about, which a ranking query sorts by
                show = next((c for c in nums if df[c].is_monotonic_decreasing or df[c].is_monotonic_increasing), nums[0])
                names = df[df.columns[0]].map(lambda v: place(v) if v in PLACES else airline(v) if v in S.names else str(v))
                st.subheader(show.replace("_", " ").capitalize(), anchor=False)
                charts.bars(pd.DataFrame(dict(grp=names.astype(str), value=df[show].astype(float))), unit="", fmt=",.1f")
            if df is not None:
                st.dataframe(df.rename(columns=lambda c: c.replace("_", " ").capitalize()), hide_index=True,
                             column_config={c.replace("_", " ").capitalize(): st.column_config.NumberColumn(format="localized")
                                            for c in df.columns if pd.api.types.is_float_dtype(df[c])})
        except Exception as e:
            bq.log_error("AI query failed", e)
            st.error(f"BigQuery could not run it: {str(e)[:200]}")
    cost_text = "answered from cache, no AI cost" if a["at"] < started else f"{a['in']} tokens in, {a['out']} out, {a['seconds']:.1f} s"
    st.caption(f"{ai.MODEL}: {cost_text}. Question {len(used)} of {ai.LIMIT}. AI can misread a question, so check the SQL before relying on the answer.")


def _ask_tab():
    with st.form("ask_form", border=False):
        l, r = st.columns([8, 1], vertical_alignment="bottom")
        l.text_input("Your question", key="ask_text", max_chars=300, label_visibility="collapsed",
                     placeholder="Ask in plain English, for example: Which airports delayed Frontier most in July 2025?")
        r.form_submit_button("Ask", type="primary", width="stretch", on_click=_asked)
    S.setdefault("preset", None if S.get("question") else next(iter(PRESETS)))
    picked = st.pills("Ready-made questions", list(PRESETS), key="preset", label_visibility="collapsed")
    if picked:
        S.question = None
        st.header(picked, anchor=False)
        _view(*PRESETS[picked])
        st.caption({"Late arrivals (%)": "Share of flights arriving 15 or more minutes late.", "Cancelled (%)": "Share of flights cancelled."}[PRESETS[picked][1]]
                   + (" All airports: the airport filter does not apply by hour." if picked.startswith("What time") and S.origin != "All" else ""))
    elif S.get("question"):
        _answer(S.question)


def _build_tab():
    """The user picks what to measure, by what, for whom, and how to draw it."""
    c = st.columns(5, vertical_alignment="bottom")
    metric = c[0].selectbox("Show", list(q.METRICS))
    dim = c[1].selectbox("By", [d for d in q.DIMS if d != "Hour of day" or metric in q.HOUR_METRICS], index=1)
    split = "None" if dim == "Airline" else c[2].selectbox("For", ["Frontier vs others", "Frontier only", "Airline", "None"],
                                                           format_func=lambda s: {"Airline": "Each airline", "None": "All airlines together"}.get(s, s))
    kind = c[3].selectbox("As", ["Line", "Bars", "Table"] if dim in ("Month", "Weekday", "Hour of day") else ["Bars", "Table"])
    top = c[4].number_input("Show top", 5, 100, 10, step=5) if dim in ("Airport", "State") else 10
    df = _view(dim, metric, split, kind, int(top))
    if dim == "Hour of day" and S.origin != "All":
        st.caption("All airports: the airport filter does not apply by hour.")
    if df is not None:
        st.download_button("Download CSV", df.to_csv(index=False), "flights.csv", "text/csv")


def _compare_tab():
    by = bq.run(q.summary("carrier"), **{**f(), "peers": []}).sort_values("late", ascending=False).reset_index(drop=True)
    hist = bq.run(q.CARRIER_MONTH, **dates()).groupby("carrier").late.apply(list)
    start = [i for i, c in enumerate(by.grp) if c in ("F9", "NK")]
    html('<div class="mut">Tick up to three airlines.</div>')
    e = st.dataframe(pd.DataFrame({"Airline": by.grp.map(airline), "Late by month": by.grp.map(hist), "On time": 100 - by.late, "Cancelled": by.cancelled,
                                   "Controllable delay": by.ctrl, "Flights": by.flights}),
                     hide_index=True, on_select="rerun", selection_mode="multi-row", key="cmp", selection_default={"selection": {"rows": start}},
                     height=35 * len(by) + 40,
                     column_config={"Late by month": st.column_config.LineChartColumn(y_min=0, y_max=45), "On time": pct("On time"), "Cancelled": pct("Cancelled", 2),
                                    "Controllable delay": st.column_config.NumberColumn(format="%.1f min"), "Flights": st.column_config.NumberColumn(format="localized")})
    rows = e.selection.rows
    if not rows:
        st.info("Tick an airline to see its day.")
        return
    if len(rows) > 3:
        st.info("Showing the first three, so the chart stays readable.")
    codes = [by.grp[i] for i in rows[:3]]
    gap()
    head("Late departures through the day", "All airports, by scheduled hour")
    h = bq.run(q.HOURLY_LATE, **dates(), carriers=codes)
    h = h[h.hour >= 5]
    p = charts.pal()
    shades = iter([p["ink"], p["peer"], p["third"]])
    colors = {airline(c): p["f9"] if c == "F9" else next(shades) for c in codes}
    charts.lines(pd.DataFrame(dict(x=h.hour.map(lambda x: f"{x}:00"), series=h.carrier.map(airline), value=h.value)), colors, height=320)


def _drill_tab():
    path = S.setdefault("drill", ["F9"])
    names = ["All airlines"] + ([airline(path[0])] + [place(c) for c in path[1:]] if path else [])
    with st.container(horizontal=True):
        for i, n in enumerate(names):
            if i == len(path):
                st.markdown(f"**{n}**")
            elif st.button(n, key=f"crumb{i}", type="tertiary"):
                S.drill = path[:i]
                st.rerun()
    cfg = {"Late": pct("Late"), "Flights": st.column_config.NumberColumn(format="localized")}
    key = "drill_" + "_".join(path)
    if len(path) == 3:
        start = max(S.start, S.end - dt.timedelta(days=90))
        d = bq.run(q.DRILL_FLIGHTS, start=start, end=S.end, carrier=path[0], origin=path[1], dest=path[2])
        st.caption(f"Flights from {start:%d %b %Y} to {S.end:%d %b %Y}. Kept to 90 days and 500 flights so it stays cheap.")
        st.dataframe(pd.DataFrame({"Date": d.flight_date, "Flight": path[0] + " " + d.flight_number.astype(str), "Aircraft": d.tail_number,
                     "Departure": d.sched_dep_time.map(lambda t: _clock(t)), "Departure delay (min)": d.dep_delay_min, "Arrival delay (min)": d.arr_delay_min,
                     "Main cause": d.outcome}), hide_index=True, column_config={"Date": st.column_config.DateColumn(format="DD MMM YYYY")})
        return
    st.caption("Click a row to go deeper.")
    if not path:
        d = bq.run(q.summary("carrier"), **f()).sort_values("late", ascending=False)
        col, codes, shown = "Airline", d.grp, d.grp.map(airline)
    elif len(path) == 1:
        d = bq.run(q.summary("origin", q.SEGMENT), **dates(), carrier=path[0], origin=S.origin).sort_values("flights", ascending=False)
        col, codes, shown = "Airport", d.grp, d.grp.map(place)
    else:
        d = bq.run(q.DRILL_ROUTES, **dates(), carrier=path[0], origin=path[1])
        col, codes, shown = "Route to", d.dest, d.dest.map(place)
    i = selected_row(pd.DataFrame({col: shown, "Flights": d.flights, "Late": d.late}), key, column_config=cfg)
    if i is not None:
        S.drill = path + [codes.iloc[i]]
        st.rerun()


def ask():
    st.title("Ask the data", anchor=False)
    S.setdefault("ask_tab", "Ask")
    tab = st.segmented_control("View", ["Ask", "Build a chart", "Compare", "Drill down"], key="ask_tab", required=True, label_visibility="collapsed")
    {"Build a chart": _build_tab, "Compare": _compare_tab, "Drill down": _drill_tab}.get(tab, _ask_tab)()


# ------------------------------------------------------------------ Live
def _when(t):
    """BigQuery stores UTC; the team reads local time."""
    return t.tz_convert("Europe/Berlin")


@st.fragment(run_every=30)
def _live_body():
    days = bq.run(q.LIVE_DAYS, live=True)
    if days.empty:
        html('<div class="lead">No flight has arrived through the live pipeline yet.</div>')
        return
    now = days.iloc[0]
    day, newest = now.flight_date, _when(now.newest)
    planes = bq.run(q.LIVE_PRIORITY, live=True, day=day.date())
    count = planes.priority.value_counts()
    quiet = (pd.Timestamp.now(tz="UTC") - now.newest).total_seconds()
    status = ":material/sensors: **Receiving flights now**" if quiet < 120 else f":material/schedule: Last flight received {newest:%d %b %Y, %H:%M}"
    st.markdown(f"{status} (Berlin time). Newest flight day: **{day:%d %B %Y}**")
    late = "" if pd.isna(now.late) else f", {now.late:.0f}% of them late"
    html(f'<div class="mut">{int(now.flights):,} flights received from all airlines{late}. Each took {now.seconds:.1f} seconds from sent to received by the pipeline, typically.</div>')
    with st.container(key="facts"):
        a, b, c, d = st.columns(4, gap="medium", divider=True)
        a.html(f'<div class="fact"><b>{len(planes)}</b>Frontier landings 15+ min late</div>')
        b.html(f'<div class="fact"><b>{count.get("Act first", 0)}</b>to act on first</div>')
        c.html(f'<div class="fact"><b>{count.get("Watch", 0)}</b>to watch</div>')
        d.html(f'<div class="fact"><b>{count.get("No action", 0)}</b>need nothing: the plane stops for the night or a long rest</div>')
    gap()
    head("Which plane to act on first", "Ranked by the delay the same plane will probably still pass on to its flights in the next 12 hours.")
    fly = planes[planes.priority.isin(["Act first", "Watch", "Low"])]
    if fly.empty:
        st.info("No late Frontier plane with another flight to go on this day so far.")
    else:
        st.dataframe(pd.DataFrame({
            "Priority": fly.priority, "Aircraft": fly.tail_number, "Landed at": fly.landed_at.map(place), "Minutes late": fly.minutes_late,
            "Delay still to come": fly.later, "Next flight": [f"{_clock(x.next_dep_time)} to {place(x.next_dest)}" for x in fly.itertuples()],
            "Flights left": fly.flights_left, "People": fly.people, "What to do": fly.advice}),
            hide_index=True, height=min(35 * len(fly) + 38, 460),
            column_config={"Minutes late": st.column_config.NumberColumn(format="%.0f"),
                           "Delay still to come": st.column_config.NumberColumn(format="%.0f min", help="Average minutes of delay that similar late planes passed on to their flights in the next 12 hours, January 2024 to May 2026. Similar means: as late, as long on the ground and as many flights left."),
                           "Next flight": st.column_config.TextColumn(help="Planned departure, local time at that airport."),
                           "Flights left": st.column_config.NumberColumn(format="%.0f", help="Planned flights of this plane in the next 12 hours."),
                           "People": st.column_config.NumberColumn(format="%.0f", help="People on those flights. Estimate: the average Frontier flight on each route."),
                           "What to do": st.column_config.TextColumn(width=470)})
    st.caption("Act first: 180 or more minutes still to come. Watch: 60 to 179. Low: less. "
               + (f"{count['No plan']} late landings have no flight plan and are not ranked. " if count.get("No plan") else "")
               + "The schedule shown is the one each aircraft really flew, because the original plan is not published.")
    c = bq.run(q.LIVE_CHECK).iloc[0]
    if c.days and c.planes:
        html(f'<div class="lead" style="margin-top:1rem">Does the ranking work? Over {c.days:.0f} finished day{"s" if c.days > 1 else ""}, {c.planes:.0f} of {c.landings:.0f} late landings '
             f'were marked "Act first". The flights after them had <b>{c.share:.0f}% of the delay that was passed on</b>. '
             f'Picking the same number of planes by minutes late alone: {c.share_latest:.0f}%.</div>')
        html('<div class="mut">Delay passed on means minutes the airline reported as caused by a late arriving aircraft, on the next flights of all late planes. '
             "It shows where the delay was, not how much an action would have saved.</div>")
    gap()
    l, r = st.columns(2, gap="large")
    with l:
        head("Most recently received flights, all airlines", level=st.subheader)
        feed = bq.run(q.LIVE_FEED, live=True, day=day.date())
        result = ["Cancelled" if x.is_cancelled else "Diverted" if x.is_diverted else "-" if pd.isna(x.arr_delay_min) else _late_words(x.arr_delay_min) for x in feed.itertuples()]
        table(["Flight", "From", "To", "Arrived"], [[f"{x.carrier} {x.flight_number}", x.origin, x.dest, t] for x, t in list(zip(feed.itertuples(), result))[:5]])
    with r:
        head("Daily summary", level=st.subheader)
        s = bq.run(q.LIVE_SUMMARY, live=True)
        num = lambda v, fmt: "-" if pd.isna(v) else format(v, fmt)
        table(["Flight day", "Frontier late", "Others late", "60+ min late"],
              [[f"{x.flight_date:%d %b %Y}", num(x.f9_late, ".1f") + "%", num(x.other_late, ".1f") + "%", num(x.f9_very_late, ".0f")] for x in s.itertuples()])
        if len(s):
            html(f'<div class="mut" style="font-size:.9rem">Written automatically every morning at 08:00. Last changed {_when(s.computed_at.max()):%d %b, %H:%M}.</div>')
        checks = bq.run(q.LIVE_DATA_CHECKS, live=True)
        if len(checks):
            bad = checks[~checks.passed.astype(bool)]
            with st.expander(f"{len(checks)} data checks: " + ("all passed" if bad.empty else f"{len(bad)} failed"), icon=":material/check_circle:" if bad.empty else ":material/error:"):
                table(["Check", "Found"], [[("" if x.passed else "FAILED: ") + x.check_name, x.found] for x in checks.itertuples()], text=(1,))
                st.caption(f"Run every morning after the summary. Last run {_when(checks.checked_at.max()):%d %b, %H:%M}.")
    st.caption(f"Refreshes every 30 seconds. Last checked {pd.Timestamp.now(tz='Europe/Berlin'):%H:%M:%S}.")


def live():
    st.title("Planes that need a decision", anchor=False)
    html('<div class="lead">The most delayed plane is not always the most urgent. One on its last flight of the day delays nobody after it; '
         "one with three flights to go can delay them all.</div>")
    html('<div class="mut">These are real flights, replayed: the US government publishes its records months later, so each past day is sent '
         "through the live pipeline as if it were happening now.</div>")
    gap()
    _live_body()
