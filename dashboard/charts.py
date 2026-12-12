"""Charts in one style. Frontier is always green, other airlines grey, trouble orange."""
import json
import math
from html import escape
from pathlib import Path
from urllib.parse import quote

import altair as alt
import pandas as pd
import pydeck as pdk
import streamlit as st

LIGHT = dict(bg="#ffffff", ink="#14201b", mut="#5a6761", line="#dfe5e2", soft="#f2f5f3", f9="#00704a", peer="#8a949c",
             bad="#c2410c", bad2="#eab08f", head="#00553a", land="#e6ece8", third="#7d62b3")
DARK = dict(bg="#0f1513", ink="#e8eeeb", mut="#9aa8a1", line="#28332e", soft="#18211d", f9="#34c38f", peer="#8a949c",
            bad="#f97350", bad2="#7d4030", head="#0b3526", land="#1f2a25", third="#a993dd")
FONT = "Barlow, Bahnschrift, sans-serif"
# a plane pointing right, drawn in Vega's -1..1 square
_UP = [(21, 16), (21, 14), (13, 9), (13, 3.5), (12.4, 2.3), (11.5, 2), (10.6, 2.3), (10, 3.5), (10, 9), (2, 14), (2, 16), (10, 13.5),
       (10, 19), (8, 20.5), (8, 22), (11.5, 21), (15, 22), (15, 20.5), (13, 19), (13, 13.5)]
PLANE_SVG = "M" + "L".join(f"{(y - 12) * -1.1:.1f},{(x - 11.5) * 1.1:.1f}" for x, y in _UP) + "Z"   # same plane, about 22 px, nose along +x
PLANE = "M" + "L".join(f"{(12 - y) / 10:.2f},{(x - 11.5) / 10:.2f}" for x, y in _UP) + "Z"


def pal():
    return DARK if st.context.theme.type == "dark" else LIGHT


def _show(chart, height, right=10, key=None):
    p = pal()
    chart = (chart.configure(font=FONT, background="transparent", padding={"left": 2, "right": right, "top": 22, "bottom": 4})
             .configure_view(stroke=None)
             .configure_axis(labelColor=p["mut"], gridColor=p["line"], domain=False, ticks=False, labelFontSize=13, title=None, labelPadding=8)
             .configure_text(fontSize=14, font=FONT))
    st.altair_chart(chart, theme=None, height=height, key=key)


def lines(df, colors, x="x", unit="%", time=False, height=290, peak=None, bands=(), events=None, axis_end=""):
    """df: x, series, value. Each line is named at its right-hand end instead of in a legend."""
    p = pal()
    top = df.value.max() * 1.12
    xt = "T" if time else "O"
    days = time and (df[x].max() - df[x].min()).days <= 100          # a short period needs the day on the axis, not "Jun 26" eight times
    xenc = alt.X(f"{x}:{xt}", sort=None, scale=alt.Scale(nice=False) if time else alt.Undefined,
                 axis=alt.Axis(grid=False, labelAngle=0, labelOverlap="greedy", labelSeparation=12, **({"format": "%d %b" if days else "%b %y", "tickCount": ({"interval": "day", "step": 1} if df[x].nunique() <= 10 else 8)} if time else {})))
    yenc = alt.Y("value:Q", scale=alt.Scale(domain=[0, top], nice=True), axis=alt.Axis(tickCount=4, labelExpr=f"datum.label + '{unit}'"))
    color = alt.Color("series:N", legend=None, scale=alt.Scale(domain=list(colors), range=list(colors.values())))
    layers = []
    if bands:
        b = pd.DataFrame(bands, columns=["a", "b", "t"])
        layers.append(alt.Chart(b).mark_rect(color=p["soft"]).encode(x="a:T", x2="b:T"))
        layers.append(alt.Chart(b.assign(m=b.a + (b.b - b.a) / 2, value=top * .13)).mark_text(color=p["mut"], fontSize=13).encode(x="m:T", y="value:Q", text="t:N"))
    base = alt.Chart(df)
    layers.append(base.mark_line(strokeWidth=2).encode(x=xenc, y=yenc, color=color))
    ends = df.sort_values(x).groupby("series", sort=False).tail(1).sort_values("value").copy() if time else df.groupby("series", sort=False).tail(1).sort_values("value").copy()
    ys = ends.value.tolist()
    for i in range(1, len(ys)):                       # keep the names from overlapping
        ys[i] = max(ys[i], ys[i - 1] + top * .085)
    layers.append(alt.Chart(ends.assign(value=ys)).mark_text(align="left", dx=10, fontWeight=600, color=p["ink"]).encode(x=xenc, y="value:Q", text="series:N"))
    if peak:
        pt = df[df.series == peak].nlargest(1, "value").assign(t=lambda x: x.value.map(f"{{:.1f}}{unit}".format))
        layers.append(alt.Chart(pt).mark_circle(size=90, stroke=p["bg"], strokeWidth=2, opacity=1).encode(x=xenc, y="value:Q", color=color))
        layers.append(alt.Chart(pt).mark_text(dy=-14, fontWeight=600, color=p["ink"]).encode(x=xenc, y="value:Q", text="t:N"))
    wide = df.pivot_table(index=x, columns="series", values="value", sort=False).reset_index()
    tips = [alt.Tooltip(f"{x}:{xt}", title="When" if time else "At", **({"format": "%d %b %Y"} if time else {}))]
    tips += [alt.Tooltip(f"{s}:Q", format=".1f", title=f"{s} ({unit.strip()})") for s in colors if s in wide]
    hover = alt.selection_point(nearest=True, on="pointerover", encodings=["x"], empty=False)
    layers.append(alt.Chart(wide).mark_rule(color=p["mut"]).encode(x=xenc, tooltip=tips, opacity=alt.condition(hover, alt.value(.6), alt.value(0))).add_params(hover))
    if events is not None and len(events):
        e = alt.Chart(events.assign(value=top * (.045 + .09 * events.groupby("x").cumcount()))).encode(x="x:T", y="value:Q", tooltip=alt.Tooltip("text:N", title=" "))
        layers.append(e.mark_circle(size=330, color=p["ink"], opacity=1))
        layers.append(e.mark_text(color=p["bg"], fontSize=12, fontWeight=600).encode(text="n:N"))
    _show(alt.layer(*layers), height, right=max(len(s) for s in colors) * 8 + 24)


def bars(df, unit="%", fmt=".1f", highlight=None, colors=None, top=None):
    """Ranked horizontal bars. df: grp, value. `highlight` is green and the rest grey; with no highlight all are green."""
    p = pal()
    df = df[["grp", "value"]].copy()
    df["c"] = [colors.get(g, p["f9"]) if colors else p["f9"] if highlight in (None, g) else p["peer"] for g in df.grp]
    df["w"] = ["bold" if g == highlight else "normal" for g in df.grp]
    df["t"] = [f"{v:{fmt}}{unit}" for v in df.value]
    base = alt.Chart(df).encode(y=alt.Y("grp:N", sort=df.sort_values("value", ascending=False).grp.tolist(),
                                        axis=alt.Axis(labelColor=p["ink"], labelFontSize=14, labelLimit=220)),
                                x=alt.X("value:Q", axis=None, scale=alt.Scale(domain=[0, max((top or df.value.max()) * 1.1, 1e-9)])),
                                tooltip=[alt.Tooltip("grp:N", title=" "), alt.Tooltip("t:N", title="Value")])
    _show(base.mark_bar(size=17, cornerRadiusEnd=3).encode(color=alt.Color("c:N", scale=None))
          + base.mark_text(align="left", dx=7, color=p["ink"]).encode(text="t:N"), 31 * len(df) + 30)


def columns(df, fmt="{:.1f}%", labels=True, height=270, axis_format=None, color=None, top=None):
    """Vertical columns in the given order. df: grp, value (grp may be dates). `top`: same scale for charts shown together."""
    p = pal()
    df = df[["grp", "value"]].copy()
    df["t"] = [fmt.format(v) for v in df.value]
    if axis_format:
        df["grp"] = df.grp.dt.strftime(axis_format)
    base = alt.Chart(df).encode(x=alt.X("grp:O", sort=None, axis=alt.Axis(labelAngle=0, labelOverlap=True), scale=alt.Scale(paddingInner=.35)),
                                y=alt.Y("value:Q", axis=None, scale=alt.Scale(domain=[0, (top or df.value.max()) * 1.02 or 1])),
                                tooltip=[alt.Tooltip("grp:O", title=" "), alt.Tooltip("t:N", title="Value")])
    chart = base.mark_bar(cornerRadiusEnd=3, color=color or p["f9"], **({"size": 56} if len(df) < 8 else {}))
    if labels:
        chart += base.mark_text(dy=-9, fontWeight=600, color=p["ink"]).encode(text="t:N")
    _show(chart, height)


def plane_day(df):
    """df: label, late, late_plane, text (one row per flight, in order)."""
    p = pal()
    df = df.assign(a=0, b=df.late_plane.clip(lower=0), c=df.late.clip(lower=0))
    order = df.label.tolist()
    y = alt.Y("label:N", sort=order, axis=alt.Axis(labelColor=p["ink"], labelFontSize=14, labelLimit=330, grid=True, gridColor=p["line"], tickBand="extent"))
    sc = alt.Scale(domain=[0, df.c.max() * 1.02])
    base = alt.Chart(df).encode(y=y)
    late = base.mark_bar(size=22, color=p["bad"]).encode(x=alt.X("a:Q", scale=sc, axis=None), x2="b:Q", tooltip=alt.Tooltip("b:Q", title="Minutes because the plane was late"))
    other = base.mark_bar(size=22, color=p["bad2"]).encode(x=alt.X("b:Q", scale=sc, axis=None), x2="c:Q", tooltip=alt.Tooltip("extra:Q", title="Minutes from other causes")).transform_calculate(extra="datum.c - datum.b")
    icon = base.mark_point(shape=PLANE, filled=True, color=p["ink"], size=300, opacity=1, xOffset=20).encode(x=alt.X("c:Q", scale=sc, axis=None))
    text = base.mark_text(align="left", dx=38, fontWeight=600, color=p["ink"]).encode(x=alt.X("c:Q", scale=sc, axis=None), text="text:N")
    _show(late + other + icon + text, 54 * len(df) + 30, right=150)


@st.cache_data
def _states():
    return json.loads(Path(__file__).with_name("geo").joinpath("states.json").read_text())


def _rgb(h):
    return [int(h[i:i + 2], 16) for i in (1, 3, 5)]


def flying_routes(routes, n=12):
    """The n busiest routes as curves with a plane flying each one. routes: a, b, a_lat, a_lon, b_lat, b_lon, flights, late, name.
    Pure SVG animation: no script, and it stops for people who ask their system for less motion."""
    p = pal()
    W, H, lon0, lat0, k = 1000, 560, -125.5, 49.8, 17.2
    cos = math.cos(math.radians(38))
    xy = lambda lat, lon: ((lon - lon0) * k * cos * 1.28, (lat0 - lat) * k * 1.28)   # flat projection: fine for a picture
    inside = lambda lat, lon: lat > 24 and lon < -66
    land = []
    for f in _states()["features"]:
        g = f["geometry"]
        for poly in g["coordinates"] if g["type"] == "MultiPolygon" else [g["coordinates"]]:
            ring = poly[0]
            if inside(ring[0][1], ring[0][0]):
                land.append("M" + "L".join(f"{x:.0f},{y:.0f}" for x, y in (xy(lat, lon) for lon, lat in ring)) + "Z")
    top = routes[[inside(a, b) and inside(c, d) for a, b, c, d in zip(routes.a_lat, routes.a_lon, routes.b_lat, routes.b_lon)]].nlargest(n, "flights")
    paths, planes, ends = [], [], {}
    for i, r in enumerate(top.itertuples()):
        (x1, y1), (x2, y2) = xy(r.a_lat, r.a_lon), xy(r.b_lat, r.b_lon)
        d = math.hypot(x2 - x1, y2 - y1)
        cx, cy = (x1 + x2) / 2 + (y2 - y1) * .18, (y1 + y2) / 2 - (x2 - x1) * .18 - d * .05
        there = f"M{x1:.0f},{y1:.0f} Q{cx:.0f},{cy:.0f} {x2:.0f},{y2:.0f}"
        back = f"M{x2:.0f},{y2:.0f} Q{cx:.0f},{cy:.0f} {x1:.0f},{y1:.0f}"
        w = 1 + 2.5 * r.flights / top.flights.max()
        tip = escape(f"{r.name}: {r.flights:,.0f} flights, {r.late:.0f}% late")
        paths.append(f'<path id="r{i}" d="{there}" fill="none" stroke="{p["f9"]}" stroke-opacity=".5" stroke-width="{w:.1f}"/>'
                     f'<path id="b{i}" d="{back}" fill="none" stroke="none"/>'
                     f'<path d="{there}" fill="none" stroke="transparent" stroke-width="14"><title>{tip}</title></path>')
        sec = 3 + d / 110
        for leg, delay in ((f"r{i}", -i * .7), (f"b{i}", -i * .7 - sec / 2)):   # one plane each way, staggered
            planes.append(f'<g class="plane"><path d="{PLANE_SVG}" fill="{p["f9"]}" stroke="{p["bg"]}" stroke-width=".6"/>'
                          f'<animateMotion dur="{sec:.1f}s" begin="{delay:.1f}s" repeatCount="indefinite" rotate="auto" '
                          f'calcMode="paced"><mpath href="#{leg}"/></animateMotion></g>')
        for code, la, lo in ((r.a, r.a_lat, r.a_lon), (r.b, r.b_lat, r.b_lon)):
            ends[code] = (ends.get(code, (0,))[0] + r.flights, xy(la, lo))
    hubs = sorted(ends.items(), key=lambda e: -e[1][0])
    dots = "".join(f'<circle cx="{x:.0f}" cy="{y:.0f}" r="{4 if i < 6 else 3}" fill="{p["ink"]}"/>' for i, (c, (_, (x, y))) in enumerate(hubs))
    names = "".join(f'<text x="{x:.0f}" y="{y + 24:.0f}" text-anchor="middle">{escape(top_name(c, top))}</text>' for c, (_, (x, y)) in hubs)
    font = "https://fonts.googleapis.com/css2?family=Barlow:wght@600&display=swap"
    # its own frame: Streamlit's HTML filter removes SVG animation
    st.iframe(f"""<link rel="stylesheet" href="{font}"><style>body{{margin:0;background:transparent;overflow:hidden}}.fly text{{font:600 17px Barlow,Bahnschrift,sans-serif;fill:{p["ink"]};paint-order:stroke;stroke:{p["bg"]};stroke-width:4px}}
@media (prefers-reduced-motion: reduce){{.fly .plane{{display:none}}}}</style>
<svg class="fly" viewBox="0 0 {W} {H}" width="100%" height="540" preserveAspectRatio="xMidYMid meet" role="img" aria-label="Frontier's {len(top)} busiest routes, with planes flying them">
<path d="{''.join(land)}" fill="{p["land"]}" stroke="{p["bg"]}" stroke-width="1.2"/>{''.join(paths)}{dots}{''.join(planes)}{names}</svg>""", height=540)


def top_name(code, top):
    for r in top.itertuples():
        if r.a == code:
            return r.a_name
        if r.b == code:
            return r.b_name
    return code


def airport_map(df, selected, key):
    """df: code, name, lat, lon, flights, late. Returns the code the user clicked, or None."""
    p = pal()
    bg, bad = _rgb(p["bg"]), _rgb(p["bad"])
    lo, hi = df.late.quantile([.1, .9])
    d = df.copy()
    k = ((d.late - lo) / max(hi - lo, 1e-9)).clip(0, 1) * .8 + .2
    d["fill"] = [[round(b + (a - b) * t) for a, b in zip(bad, bg)] for t in k]
    d["edge"] = [_rgb(p["ink"]) if c == selected else bg for c in d.code]
    d["w"] = [3 if c == selected else 1 for c in d.code]
    d["r"] = 3 + 17 * (d.flights / d.flights.max()) ** .5
    d["tip"] = [f"{n}: {l:.1f}% late, {f:,.0f} flights" for n, l, f in zip(d.name, d.late, d.flights)]
    d = d.sort_values("flights", ascending=False)
    labels = d.head(7)
    # an empty background instead of a street map
    blank = {"version": 8, "sources": {}, "layers": [{"id": "bg", "type": "background", "paint": {"background-color": p["bg"]}}]}
    blank = "data:application/json," + quote(json.dumps(blank))
    deck = pdk.Deck(
        map_style=blank, initial_view_state=pdk.ViewState(latitude=36.4, longitude=-95.3, zoom=2.95),
        views=[pdk.View("MapView", controller={"scrollZoom": False})], tooltip={"text": "{tip}"},
        layers=[pdk.Layer("GeoJsonLayer", _states(), id="states", get_fill_color=_rgb(p["land"]), get_line_color=_rgb(p["bg"]), line_width_min_pixels=1),
                pdk.Layer("ScatterplotLayer", d, id="airports", get_position=["lon", "lat"], get_radius="r", radius_units="'pixels'", get_fill_color="fill",
                          get_line_color="edge", get_line_width="w", line_width_units="'pixels'", stroked=True, pickable=True),
                pdk.Layer("TextLayer", labels, id="names", get_position=["lon", "lat"], get_text="name", get_size=13, get_color=_rgb(p["ink"]),
                          get_pixel_offset=[0, -24], font_family="'Barlow, Bahnschrift, sans-serif'")])
    e = st.pydeck_chart(deck, height=430, on_select="rerun", selection_mode="single-object", key=key)
    hit = e.selection.objects.get("airports") if e and e.selection else None
    return hit[0]["code"] if hit else None
