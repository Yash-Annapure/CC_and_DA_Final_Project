"""The pages. Every figure comes from a BigQuery query; the only typed-in numbers are the two stated assumptions."""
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
GAL_PER_MIN = 3.5           # narrowbody taxi fuel burn: planning estimate, not measured
RATE = ai.USD_PER_MIN       # dollars per minute of delay: starting assumption, changed on the Cost page

DEF = {
    "ontime": "Arrived less than 15 minutes after schedule, the US government standard. Cancelled and diverted flights are not counted.",
    "late": "Arrived 15 or more minutes after schedule.",
    "avg": "Every airline in the comparison added together, Frontier included.",
    "ctrl": "Caused by the airline itself, or by its own plane arriving late from an earlier flight. Weather and air traffic control are excluded.",
    "cost": "Controllable minutes times an assumed cost per minute. Change the assumption on the Cost page.",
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


def table(headers, rows, bold=None):
    """Read-only table. rows: lists of already formatted text."""
    cell = lambda i, x: f"<td>{'<b>' if i == bold else ''}{escape(str(x))}{'</b>' if i == bold else ''}</td>"
    html('<table class="t"><thead><tr>' + "".join(f"<th>{escape(h)}</th>" for h in headers) + "</tr></thead><tbody>"
         + "".join("<tr>" + "".join(cell(i, x) for i, x in enumerate(r)) + "</tr>" for r in rows) + "</tbody></table>")


def ordinal(n):
    words = {1: "highest", 2: "second highest", 3: "third highest"}
    return words.get(n, f"number {n}")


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
def home():
    first, last = S.first_day, S.last_day
    by = bq.run(q.summary("carrier"), start=first, end=last, origin="All", peers=[]).sort_values("late", ascending=False).reset_index(drop=True)
    fr = by[by.grp == "F9"].iloc[0]
    routes = bq.run(q.ROUTES, start=first, end=last)
    routes = routes[routes.origin.isin(PLACES) & routes.dest.isin(PLACES) & routes.late.notna()]
    # one arc per airport pair, both directions together
    routes = routes.assign(a=routes[["origin", "dest"]].min(axis=1), b=routes[["origin", "dest"]].max(axis=1),
                           late_n=routes.late * routes.flights / 100).groupby(["a", "b"], as_index=False)[["flights", "late_n"]].sum()
    routes["late"] = 100 * routes.late_n / routes.flights
    days = (last - first).days + 1
    routes = routes[routes.flights >= days * 2 * .9]                # flown about daily, in both directions: keeps the map readable
    for end in "ab":
        routes[[f"{end}_lat", f"{end}_lon"]] = [PLACES[c][1:] for c in routes[end]]
    routes["name"] = [f"{place(a)} and {place(b)}" for a, b in zip(routes.a, routes.b)]
    routes["a_name"], routes["b_name"] = routes.a.map(place), routes.b.map(place)

    st.markdown(":material/flight_takeoff: **FRONTIER AIRLINES FLIGHT OPERATIONS**")
    st.title("Why Frontier runs late, what it costs, and what to change", anchor=False)
    html(f'<div class="lead">Built from US government records of every domestic flight, {first:%B %Y} to {last:%B %Y}. '
         "Every number here is calculated live from that data, and you can check how.</div>")
    with st.container(key="facts"):
        cols = st.columns(4, gap="medium", divider=True)
        for c, (num, text) in zip(cols, [(f"{int(fr.flights):,}", "Frontier flights"), (f"{len(S.origins)}", "airports"),
                                         (f"{len(routes)}", "routes flown daily"), (f"{len(by)}", "airlines to compare with")]):
            c.html(f'<div class="fact"><b>{num}</b>{text}</div>')
    charts.flying_routes(routes)
    html('<div class="mut" style="font-size:.9rem">Frontier\'s 12 busiest routes. Thicker lines carry more flights; hover a line for its numbers.</div>')

    gap()
    head("Where to start")
    rank = int(by.index[by.grp == "F9"][0]) + 1
    passed = bq.run(q.PROFILE).set_index("carrier").loc["F9", "late_inbound_passed_on_pct"]
    cards = [("overview", "Is Frontier late?", f"{100 - fr.late:.1f}% of its flights arrive on time, the {ordinal(rank).replace('highest', 'lowest')} of {len(by)} airlines."
              if rank <= 3 else f"{100 - fr.late:.1f}% of its flights arrive on time."),
             ("why", "Why is it late?", f"A late plane makes its next flight late {passed:.0f}% of the time."),
             ("cost", "What does it cost?", f"About ${fr.ctrl_min * RATE / 1e6:,.0f} million of delay Frontier could have avoided."),
             ("todo", "What should change?", "Three changes, starting with the first flight of the day."),
             ("ask", "Your own question", "Ask in plain English, compare airlines, or drill down to single flights.")]
    for row in (cards[:3], cards[3:]):
        for c, (key, title, text) in zip(st.columns(3, gap="large"), row):
            with c.container(key=f"start_{key}"):
                st.page_link(PAGES[key], label=title, icon=":material/arrow_forward:")
                st.write(text)


# ------------------------------------------------------------------ Overview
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
    with st.container(key="facts"):
        a, b, c = st.columns(3, gap="medium", divider=True)
        with a:
            html(f'<div class="fact"><b>{worse} of {len(tr)} {unit}s</b>Frontier was later than {define("avg", "average")}</div>')
            calc_button("months", f"{unit.capitalize()}s later than average", f"In each {unit} we compare Frontier's share of late flights with {group} together.",
                        f"Later in {worse} of {len(tr)} {unit}s", "", trend)
        ctrl_args = (f"{int(fr.airline_min):,} from the airline + {int(fr.plane_min):,} from late planes", by)
        with b:
            html(f'<div class="fact"><b>{fr.ctrl:.0f} minutes</b>of {define("ctrl", "delay Frontier could control")}, per flight</div>')
            calc_button("ctrl", "Controllable delay per flight", DEF["ctrl"],
                        f"{int(fr.ctrl_min):,} minutes / {int(fr.operated):,} flights = {fr.ctrl:.1f} minutes", *ctrl_args)
        with c:
            html(f'<div class="fact"><b>${fr.ctrl_min * rate() / 1e6:,.0f} million</b>{define("cost", "estimated cost")}, at ${rate()} a minute</div>')
            calc_button("cost", "Estimated cost", DEF["cost"], f"{int(fr.ctrl_min):,} minutes x ${rate()} = ${fr.ctrl_min * rate() / 1e6:,.0f} million", *ctrl_args)

    gap()
    m = bq.run(q.summary("origin", q.MAP_WHERE), **dates()).dropna(subset=["late"])
    avg = 100 * m.late_n.sum() / m.operated.sum()
    worst = m.loc[((m.late - avg) * m.operated).idxmax()].grp
    sel = S.get("map_pick") or (S.origin if S.origin in set(m.grp) else worst)
    if sel not in set(m.grp):
        sel = worst
    head(f"{place(worst)} hurts most", f"Flights from {place(worst)} add the most lateness beyond Frontier's average. Click any airport.")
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
        head("30 minutes late is enough", "How often the next flight also leaves late, by minutes late on arrival")
        charts.columns(cut(bq.run(q.CHAIN_CONTAGION, carrier="F9")), fmt="{:.0f}%")
    with r:
        head("The first flight decides the day", "Later flights that leave late, by the plane's first flight")
        m = bq.run(q.CHAIN_MORNING, carrier="F9")
        name = {"First flight left late": "Started late", "First flight on time": "On time"}
        charts.lines(pd.DataFrame(dict(x=m.grp.map(lambda g: {2: "2nd", 3: "3rd", 7: "7th +"}.get(g, f"{g}th")), series=m.series.map(name), value=m.value)),
                     {"Started late": p["bad"], "On time": p["f9"]}, height=270)
    gap()
    prof = bq.run(q.PROFILE).set_index("carrier")
    l, r = st.columns(2, gap="large")
    with l:
        head("90 minutes on the ground breaks the chain", "Share of a late plane's delay passed on, by minutes on the ground")
        charts.columns(cut(bq.run(q.CHAIN_BUFFER, carrier="F9")), fmt="{:.0f}%")
    with r:
        head("Tight schedules are not the reason", "Hawaiian turns planes fastest and still runs on time")
        three = ["F9", "DL", "HA"]
        row = lambda label, col, unit: [label] + [f"{prof.loc[c, col]:.{0 if unit == ' min' else 1}f}{unit}" for c in three]
        table(["", *map(airline, three)], [row("Typical time on the ground", "median_sched_turn_min", " min"), row("Planes already late", "late_inbound_pct", "%"),
                                          row("Late delay passed on", "late_inbound_passed_on_pct", "%")], bold=1)
        st.write("Frontier's planes simply arrive late more often, and recover less.")
    gap()
    w = bq.run(q.CAUSES, **dates(), origin=S.origin, carrier="F9").iloc[0]
    mins = {"Late plane": w.d_late_aircraft, "Airline": w.d_carrier, "Air traffic": w.d_nas, "Weather": w.d_weather}
    canc, total = (w.c_weather or 0) + (w.c_carrier or 0) + (w.c_nas or 0), sum(mins.values()) + (w.d_security or 0)
    if canc and total > 0:
        l, r = st.columns(2, gap="large")
        with l:
            head("Don't blame the weather")
            html(f'<div class="lead">Weather causes {100 * w.c_weather / canc:.0f}% of Frontier\'s cancellations, but only '
                 f'<b>{100 * w.d_weather / total:.1f}% of its delay minutes</b>.</div>')
        with r:
            html('<div class="mut">What causes Frontier\'s delay minutes</div>')
            charts.bars(pd.DataFrame(dict(grp=list(mins), value=[100 * v / total for v in mins.values()])), colors={"Weather": p["peer"]})
    gap()
    head("When it goes wrong, it goes badly wrong")
    x = prof.loc["F9"]
    rank = lambda col: ordinal(int(prof[col].rank(ascending=False, method="min")["F9"]))
    best = prof.late_departures_recovered_pct.idxmax()
    with st.container(key="facts"):
        a, b, c = st.columns(3, gap="medium", divider=True)
        a.html(f'<div class="fact"><b>{x.delays_3h_per_10k:.0f} in 10,000</b>flights arrive 3+ hours late, {rank("delays_3h_per_10k")} of {len(prof)} airlines</div>')
        b.html(f'<div class="fact"><b>{x.carrier_caused_cancel_pct:.2f}%</b>of flights cancelled by Frontier itself, {rank("carrier_caused_cancel_pct")}</div>')
        c.html(f'<div class="fact"><b>{x.late_departures_recovered_pct:.0f}%</b>of late departures still land on time. {airline(best)} manages '
               f'{prof.late_departures_recovered_pct[best]:.1f}%</div>')
    st.caption("The airport filter applies only to the weather section. Everything except the example plane and weather covers all the data.")


# ------------------------------------------------------------------ Cost
def cost():
    by = bq.run(q.summary("carrier"), **f())
    if "F9" not in set(by.grp):
        st.title("Cost", anchor=False)
        st.warning("Frontier has no flights for these filters.")
        return
    d = by.set_index("grp")
    fr = d.loc["F9"]
    st.title("Avoidable delay has cost Frontier about", anchor=False)
    l, r = st.columns([4, 6], gap="large", vertical_alignment="center")
    with r:
        st.slider("If one minute of delay costs (dollars)", 40, 150, RATE, key="rate", persist_state="session")
        html('<div class="mut">This price is our assumption. Move it and every figure follows.</div>')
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
        rival = st.selectbox("What if Frontier matched", others, index=others.index("NK") if "NK" in others else 0, format_func=airline, width=260)
        save = (fr.ctrl - d.ctrl[rival]) * fr.operated * rate() / 1e6
        html(f'<div class="lead">It would save about <b>${save:,.0f} million</b>. {airline(rival)} averages {d.ctrl[rival]:.1f} minutes of '
             f'{define("ctrl", "controllable delay")} per flight; Frontier averages {fr.ctrl:.1f}.</div>' if save > 0 else
             f'<div class="lead">No saving: {airline(rival)} does no better.</div>')
    gap()
    head("Fuel burned waiting to take off", f"Millions of gallons at Frontier's ten worst airports, estimated at {GAL_PER_MIN} gallons for each minute beyond a normal taxi")
    t = bq.run(q.TAXI, **dates(), carrier="F9")
    charts.bars(pd.DataFrame(dict(grp=t.grp.map(place), value=t.hours * 60 * GAL_PER_MIN / 1e6)), unit="M", fmt=".2f")
    if "ref_jet_fuel_price" in bq.tables():
        head("What that fuel cost", "Millions of dollars, using each month's jet fuel price", st.subheader)
        t = bq.run(q.TAXI_COST, **dates(), carrier="F9", gal_per_min=GAL_PER_MIN)
        charts.bars(pd.DataFrame(dict(grp=t.grp.map(place), value=t.value)), unit="M", fmt=".2f")
        t = bq.run(q.FUEL_MONTHLY, **dates())
        if len(t) > 1:
            head("Jet fuel price, dollars per gallon", level=st.subheader)
            charts.lines(pd.DataFrame(dict(x=t.period, series="Jet fuel", value=t.value)), {"Jet fuel": charts.pal()["f9"]}, unit="", time=True)


# ------------------------------------------------------------------ What to do
def todo():
    st.title("Three things Frontier should do", anchor=False)
    html('<div class="lead">Delay spreads from plane to plane, so stop it early in the day.</div>')
    m = bq.run(q.CHAIN_MORNING, carrier="F9")
    second = m[m.grp == 2].set_index("series").value
    passed = bq.run(q.PROFILE).set_index("carrier").loc["F9", "late_inbound_passed_on_pct"]
    buf = bq.run(q.CHAIN_BUFFER, carrier="F9").set_index("grp").value
    base = bq.run(q.summary("origin", q.MAP_WHERE), **dates()).set_index("grp").flights.idxmax()
    recs = [("Protect the first flight of the day", "Put standby crews and early maintenance checks on first departures. A plane that starts late stays late.",
             f"{second['First flight left late']:.0f}%", f"of second flights leave late after a late start, against {second['First flight on time']:.0f}% after a good one"),
            ("Keep spare planes at the biggest bases", f"Start with {place(base)}, Frontier's busiest airport. Swapping in a spare stops one late plane from delaying the rest of its day.",
             f"{passed:.0f}%", "of the time, a late plane makes its next flight late too"),
            ("Add ground time where it counts", "Schedule 90 minutes before evening flights. Shorter gaps help far less.",
             f"{buf['4. 60-89 min']:.0f}% to {buf['5. 90-149 min']:.0f}%", "drop in delay passed on, from a 60-89 minute gap to 90-149")]
    gap()
    for i, (title, text, num, why_text) in enumerate(recs, 1):
        with st.container(key=f"rec{i}"):
            a, b, c = st.columns([1, 7, 4], gap="medium")
            a.html(f'<div class="rank">{i}</div>')
            with b:
                st.subheader(title, anchor=False)
                st.write(text)
                st.page_link(PAGES["why"], label="See the evidence")
            c.html(f'<div class="fact"><b>{num}</b>{why_text}</div>')
    st.caption("These are our recommendations from the data; we have not tested them.")


# ------------------------------------------------------------------ Ask the data
PRESETS = {
    "Which airline is latest?": ("Airline", "Late arrivals (%)", "None", "Bars"),
    "Where is Frontier late?": ("Airport", "Late arrivals (%)", "Frontier only", "Bars"),
    "What time of day is worst?": ("Hour of day", "Late arrivals (%)", "Frontier vs others", "Line"),
    "Who cancels most?": ("Airline", "Cancelled (%)", "None", "Bars"),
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
            df = df[df.n >= df.n.sum() * .005]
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
    if kind == "Table" or len(series) > 3:
        if kind != "Table":
            st.info("More than three lines are hard to read, so here is the table. Pick one or two airlines at the top.")
        wide = df.pivot_table(index="grp", columns="series", values="value", sort=False).reset_index().rename(columns={"grp": dim})
        st.dataframe(wide, hide_index=True, column_config={c: st.column_config.NumberColumn(format="%.1f" + unit.replace("%", "%%")) for c in wide.columns[1:]})
    elif ordered and (kind == "Line" or len(series) > 1 or dim == "Month"):
        shades = iter([p["ink"], p["peer"], p["third"]])
        colors = {s: p["f9"] if s == "Frontier" else p["peer"] if s in ("Other airlines", "All airlines") else next(shades) for s in series}
        lab = df.grp if dim == "Month" else df.grp.map(lambda h: f"{int(h)}:00") if dim == "Hour of day" else df.grp
        charts.lines(pd.DataFrame(dict(x=lab, series=df.series, value=df.value)), colors, unit=unit, time=dim == "Month", height=320)
    elif len(series) == 1 and ordered:
        charts.columns(df, fmt="{:,.1f}" + unit)
    elif len(series) == 1:
        charts.bars(df, unit=unit, fmt=",.0f" if metric == "Flights" else ".1f", highlight="Frontier" if dim == "Airline" else None)
    else:
        for s in series:
            st.subheader(s, anchor=False)
            charts.bars(df[df.series == s], unit=unit, fmt=",.0f" if metric == "Flights" else ".1f")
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
            a = ai.ask(text)
    except Exception as e:
        S.ai_failed = text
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
                st.caption(f"Estimated cost assumes ${ai.USD_PER_MIN} for each minute of delay Frontier could control. Change the assumption on the Cost page.")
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
            st.error(f"BigQuery could not run it: {str(e)[:200]}")
    cost_text = "answered from cache, no AI cost" if a["at"] < started else f"{a['in']} tokens in, {a['out']} out, {a['seconds']:.1f} s"
    st.caption(f"{ai.MODEL}: {cost_text}. Question {len(used)} of {ai.LIMIT}. AI can misread a question, so check the SQL before relying on the answer.")


def _ask_tab():
    with st.form("ask_form", border=False):
        l, r = st.columns([8, 1], vertical_alignment="bottom")
        l.text_input("Your question", key="ask_text", max_chars=300, label_visibility="collapsed",
                     placeholder="Ask in plain English, for example: Which airports made Frontier latest in July 2025?")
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
    if st.toggle("Customise", help="Build your own chart"):
        c = st.columns(5, vertical_alignment="bottom")
        dim = c[0].selectbox("By", list(q.DIMS))
        metric = c[1].selectbox("Show", q.HOUR_METRICS if dim == "Hour of day" else list(q.METRICS))
        split = "None" if dim == "Airline" else c[2].selectbox("Split by", [s for s in q.SPLITS if s != "None"] + ["None"])
        kind = c[3].selectbox("As", ["Bars", "Line", "Table"])
        top = c[4].number_input("Show top", 5, 100, 10, step=5) if dim in ("Airport", "State") else 10
        df = _view(dim, metric, split, kind, int(top))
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
    tab = st.segmented_control("View", ["Ask", "Compare", "Drill down"], key="ask_tab", required=True, label_visibility="collapsed")
    {"Compare": _compare_tab, "Drill down": _drill_tab}.get(tab, _ask_tab)()


# ------------------------------------------------------------------ Live
@st.fragment(run_every=30)
def _live_body():
    k = bq.run(q.LIVE_KPI, live=True).iloc[0]
    bad = bq.run(q.LIVE_REJECTED, live=True) if "live_flights_errors" in bq.tables() else pd.DataFrame(columns=["received_at", "error"])
    feed = bq.run(q.LIVE_FEED, live=True)
    with st.container(key="facts"):
        a, b, c = st.columns(3, gap="medium", divider=True)
        a.html(f'<div class="fact"><b>{int(k.n):,}</b>flights in the last hour</div>')
        b.html(f'<div class="fact"><b>{"-" if pd.isna(k.late) else f"{k.late:.0f}%"}</b>of them late</div>')
        c.html(f'<div class="fact"><b>{len(bad)}</b>rejected as invalid in the last day</div>')
    gap()
    head("Latest flights")
    st.dataframe(feed, hide_index=True)
    if len(bad):
        head("Rejected messages")
        st.dataframe(bad, hide_index=True)
    st.caption(f"Refreshes every 30 seconds. Last checked {dt.datetime.now():%H:%M:%S}.")


def live():
    if "live_flights" not in bq.tables():
        st.title("Waiting for the first flight", anchor=False)
        html('<div class="lead">New flights will appear here within about a minute of arriving. The live feed is not connected yet: '
             "this page starts working when the streaming pipeline creates the live_flights table.</div>")
        return
    st.title("Live flights", anchor=False)
    _live_body()


# ------------------------------------------------------------------ Fleet and Passengers (shown once their data is loaded)
def fleet():
    st.title("Is it old planes?", anchor=False)
    html('<div class="lead">Aircraft age and type, from the FAA register, against how often flights are late.</div>')
    d = bq.run(q.FLEET, **dates(), peers=S.peers)
    d = d[d.groupby("carrier").aircraft.transform("sum") >= 20]
    med = d.dropna(subset=["year_built"]).groupby("carrier")[["year_built", "aircraft"]].apply(lambda g: g.year_built.repeat(g.aircraft.astype(int)).median())
    fr = d[d.carrier == "F9"]
    if fr.empty:
        st.warning("No Frontier aircraft for these filters.")
        return
    with st.container(key="facts"):
        a, b, c = st.columns(3, gap="medium", divider=True)
        a.html(f'<div class="fact"><b>{fr.aircraft.sum():,.0f}</b>Frontier aircraft matched</div>')
        b.html(f'<div class="fact"><b>{med["F9"]:.0f}</b>median year built, number {int(med.rank(ascending=False, method="min")["F9"])} youngest of {len(med)} airlines</div>')
        c.html(f'<div class="fact"><b>{100 * fr.loc[fr.year_built >= S.end.year - 4, "aircraft"].sum() / fr.aircraft.sum():.0f}%</b>built in the last 5 years</div>')
    gap()
    l, r = st.columns(2, gap="large")
    with l:
        head("Median year built")
        t = med.sort_values(ascending=False)
        table(["Airline", "Year"], [[airline(c), f"{y:.0f}"] for c, y in t.items()])
    with r:
        head("Frontier fleet by model")
        charts.bars(fr.groupby("model").aircraft.sum().nlargest(8).reset_index().set_axis(["grp", "value"], axis=1), unit="", fmt=",.0f")
    gap()
    head("Late arrivals by aircraft age")
    t = bq.run(q.AGE_LATE, **dates(), peers=S.peers)
    p = charts.pal()
    charts.lines(pd.DataFrame(dict(x=t.grp.str[3:], series=t.series, value=t.value)), {"Frontier": p["f9"], "Other airlines": p["peer"]})
    st.caption("The register is a snapshot of today, so a tail number may since have moved to another aircraft. Aircraft with 50 or more seats only.")


def passengers():
    st.title("People, not just flights", anchor=False)
    d = bq.run(q.PASSENGERS, **dates(), origin=S.origin)
    if d.empty:
        st.warning("No passenger data for these filters. It is published about three months late.")
        return
    html(f'<div class="big">{d.passengers_late.sum() / 1e6:.1f}M</div><div class="lead">passengers sat on late Frontier flights. '
         f"Planes were {100 * d.passengers.sum() / d.seats.sum():.0f}% full, with {d.passengers.sum() / d.departures.sum():.0f} people on a typical flight.</div>")
    gap()
    head("Routes with the most passengers on late flights", "Estimate: late flights times average passengers on that route and month")
    t = d.head(15)
    charts.bars(pd.DataFrame(dict(grp=[f"{place(a)} to {place(b)}" for a, b in zip(t.origin, t.dest)], value=t.passengers_late)), unit="", fmt=",.0f")
