"""Draws the architecture diagram. Every box is a resource in the project; the one step that is started by hand is dashed.

  python docs/architecture/make_diagram.py      writes architecture.svg next to this file
Then open the SVG in a browser to print it as PDF or save it as PNG.
"""
from html import escape
from pathlib import Path

W, H = 2120, 1186
INK, MUT, LINE = "#14213d", "#4b587c", "#c5cede"
BATCH, STREAM, AUTO, USE, GCP = "#1d5fd1", "#7a3fd0", "#0f8a5f", "#c2570c", "#1a73e8"
out = []


def add(s):
    out.append(s)


def text(x, y, s, size=16, color=INK, weight=400, anchor="start", mono=False, box=None):
    family = "Consolas, monospace" if mono else "'Segoe UI', Arial, sans-serif"
    limit = f' data-max="{box}"' if box else ""
    add(f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" font-weight="{weight}" fill="{color}" text-anchor="{anchor}"{limit}>{escape(s)}</text>')


def icon(kind, x, y, color):
    """Small white symbol in a coloured hexagon; x, y is the centre."""
    add(f'<polygon points="{" ".join(f"{x + a:.1f},{y + b:.1f}" for a, b in [(-19, 0), (-9.5, -16.5), (9.5, -16.5), (19, 0), (9.5, 16.5), (-9.5, 16.5)])}" fill="{color}"/>')
    g = {
        "storage": '<rect x="-8" y="-7" width="16" height="6" rx="1"/><rect x="-8" y="1" width="16" height="6" rx="1"/>',
        "bigquery": '<circle cx="-1" cy="-1" r="7"/><path d="M4,4 L9,9"/><path d="M-4,2 V-1 M-1,2 V-4 M2,2 V0"/>',
        "run": '<path d="M-7,-7 L-2,0 L-7,7 M0,-7 L7,0 L0,7"/>',
        "pubsub": '<circle cx="0" cy="-6" r="2.6"/><circle cx="-6" cy="5" r="2.6"/><circle cx="6" cy="5" r="2.6"/><path d="M0,-3 V1 M0,1 L-4,4 M0,1 L4,4"/>',
        "clock": '<circle cx="0" cy="0" r="8"/><path d="M0,-5 V0 H4"/>',
        "shield": '<path d="M0,-9 L7,-6 V0 C7,5 3,8 0,9 C-3,8 -7,5 -7,0 V-6 Z"/><path d="M-3,0 L-1,3 L4,-3"/>',
        "ai": '<path d="M0,-9 C1,-2 2,-1 9,0 C2,1 1,2 0,9 C-1,2 -2,1 -9,0 C-2,-1 -1,-2 0,-9 Z"/>',
        "code": '<path d="M-4,-6 L-9,0 L-4,6 M4,-6 L9,0 L4,6"/>',
        "web": '<circle cx="0" cy="0" r="8"/><path d="M-8,0 H8 M0,-8 C-5,-3 -5,3 0,8 C5,3 5,-3 0,-8"/>',
        "bell": '<path d="M-7,5 H7 L5,2 V-2 C5,-9 -5,-9 -5,-2 V2 Z M-2,8 H2"/>',
        "user": '<circle cx="0" cy="-4" r="4"/><path d="M-8,8 C-8,0 8,0 8,8"/>',
    }[kind]
    add(f'<g transform="translate({x},{y})" fill="none" stroke="#fff" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{g}</g>')


def box(x, y, w, h, kind, service, name, lines, color, hand=False, fill="#fff", name_size=16, icon_kind=None):
    """service = type of service, name = the real resource name, lines = what it does."""
    dash = ' stroke-dasharray="7 5"' if hand else ""
    add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="10" fill="{fill}" stroke="{color}" stroke-width="2"{dash}/>')
    tx = x + 14
    if icon_kind:
        icon(icon_kind, x + 31, y + 29, color)
        tx = x + 60
    text(tx, y + 35, service, 18, INK, 700, box=x + w - 8)
    yy = y + 62
    for n in ([name] if isinstance(name, str) else name):
        if n:
            text(x + 14, yy, n, name_size, color, 600, mono=True, box=x + w - 6)
            yy += 21
    yy += 2
    for s in lines:
        text(x + 14, yy, s, 15.5, MUT, box=x + w - 6)
        yy += 21


def arrow(points, color, label=None, lx=None, ly=None, anchor="middle", dash=False):
    d = "M" + " L".join(f"{a},{b}" for a, b in points)
    add(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="2.6" stroke-linejoin="round" marker-end="url(#a{color[1:]})"{" stroke-dasharray=" + chr(34) + "7 5" + chr(34) if dash else ""}/>')
    for i, s in enumerate(label or []):
        text(lx, ly + 18 * i, s, 15, color, 600, anchor)


def lane(y, h, n, title, sub, color, tint):
    add(f'<rect x="244" y="{y}" width="862" height="{h}" rx="12" fill="{tint}" stroke="{color}" stroke-opacity=".35"/>')
    add(f'<circle cx="300" cy="{y + 24}" r="15" fill="{color}"/>')
    text(300, y + 30, str(n), 17, "#fff", 700, "middle")
    text(324, y + 30, title, 19, color, 700)
    text(540, y + 30, sub, 15.5, MUT)


add(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}">')
add("<defs>" + "".join(f'<marker id="a{c[1:]}" viewBox="0 0 10 10" refX="8.5" refY="5" markerWidth="6.5" markerHeight="6.5" orient="auto-start-reverse"><path d="M0,0 L10,5 L0,10 Z" fill="{c}"/></marker>'
                       for c in (BATCH, STREAM, AUTO, USE, MUT)) + "</defs>")
add(f'<rect width="{W}" height="{H}" fill="#fff"/>')
text(24, 46, "Frontier Airlines Operations Platform", 32, INK, 700)
text(24, 76, "Group 2, Flight and Airline Operations Analytics. Why do Frontier's flights run late, what does it cost, and which late plane needs action first?", 18, MUT)

# ---------------------------------------------------------------- frames
text(114, 122, "Outside Google Cloud", 16, MUT, 700, "middle")
text(2018, 122, "Outside Google Cloud", 16, MUT, 700, "middle")
add(f'<rect x="224" y="98" width="1696" height="986" rx="16" fill="#f8fafd" stroke="{GCP}" stroke-width="2"/>')
text(244, 126, "Google Cloud", 19, GCP, 700)
text(372, 126, "project group-2-flight-airline-ops, main region us-central1", 16, MUT)
lane(142, 224, 1, "Batch", "all 15 airlines, history from January 2024 to May 2026", BATCH, "#eef4fe")
lane(400, 304, 2, "Streaming", "new flights, one message per flight", STREAM, "#f5effd")
lane(724, 192, 3, "Automation", "no manual step, Berlin time", AUTO, "#ebf7f2")

# ---------------------------------------------------------------- outside, left: only the data source
box(20, 190, 188, 164, None, "Public data", "transtats.bts.gov", ["US government (BTS):", "flight records,", "passenger numbers,", "airline costs"], MUT, icon_kind="web", name_size=15)
arrow([(208, 236), (282, 236)], BATCH)
text(114, 376, "HTTPS", 15, BATCH, 600, "middle")
for i, s in enumerate(["The first 29 months of", "history and the cost files", "were uploaded once", "by hand."]):
    text(22, 424 + 21 * i, s, 15, MUT)

# ---------------------------------------------------------------- 1 batch
box(284, 190, 232, 164, None, "Cloud Run job", "group-2-flight-downloader", ["checks for new months", "of flights and passenger", "data, stores the files"], BATCH, icon_kind="run", name_size=14.5)
box(584, 190, 228, 164, None, "Cloud Storage", "group-2-flight-airline-ops", ["datasets/ flight history", "incoming/ new months", "reference/ passengers", "processed/ Parquet copy"], BATCH, icon_kind="storage", name_size=14)
box(890, 190, 204, 164, None, "BigQuery SQL", ["Raw_data_v1", "Clean_data_v1"], ["staging: no duplicates,", "correct types, missing", "delay causes filled in"], BATCH, hand=True, icon_kind="bigquery")
arrow([(516, 272), (582, 272)], BATCH, ["stores"], 548, 262)
arrow([(812, 244), (888, 244)], BATCH, ["load"], 849, 234)
arrow([(890, 310), (814, 310)], BATCH, ["export"], 852, 300)

# ---------------------------------------------------------------- 2 streaming
box(284, 448, 232, 242, None, "Cloud Run job", "group-2-flight-publisher", ["simulates the airline's live", "feed: replays real flights", "of June to September 2026,", "one day per run.", "First it stores Frontier's", "flight plan of that day", "in BigQuery."], STREAM, icon_kind="run", name_size=15)
box(596, 448, 184, 134, None, "Pub/Sub", "group-2-flight-events", ["push subscription", "…-events-sub"], STREAM, icon_kind="pubsub", name_size=14)
box(596, 616, 184, 76, None, "Failed messages", "…-events-dlq", [], STREAM, name_size=15)
arrow([(640, 354), (640, 383), (470, 383), (470, 446)], STREAM, ["reads incoming/"], 650, 388, "start")
arrow([(516, 500), (594, 500)], STREAM, ["publish"], 554, 490)
arrow([(686, 582), (686, 614)], STREAM, ["after 5 tries"], 676, 604, "end", dash=True)

# consumer: one service across paths 2 and 3
add(f'<rect x="902" y="436" width="192" height="468" rx="10" fill="#fff" stroke="{INK}" stroke-width="2"/>')
icon("run", 931, 465, INK)
text(960, 460, "Cloud Run", 18, INK, 700)
text(960, 480, "service", 18, INK, 700)
text(914, 508, "group-2-flight-", 15, INK, 600, mono=True)
text(914, 527, "consumer", 15, INK, 600, mono=True)
add(f'<rect x="912" y="544" width="172" height="146" rx="8" fill="#f5effd" stroke="{STREAM}" stroke-width="1.6"/>')
text(924, 569, "POST /events", 16, STREAM, 700, mono=True)
for i, s in enumerate(["checks the flight,", "stores it, logs an", "alert if 60+ min late;", "bad data is refused"]):
    text(924, 595 + 21 * i, s, 15.5, MUT, box=1082)
add(f'<rect x="912" y="752" width="172" height="140" rx="8" fill="#ebf7f2" stroke="{AUTO}" stroke-width="1.6"/>')
text(924, 776, "POST /summary", 16, AUTO, 700, mono=True)
for i, s in enumerate(["removes repeats,", "updates summary and", "dashboard tables,", "runs 8 data checks"]):
    text(924, 801 + 21 * i, s, 15.5, MUT, box=1082)
arrow([(780, 500), (846, 500), (846, 616), (910, 616)], STREAM, ["HTTPS push,"], 786, 467, "start")
text(786, 486, "signed (OIDC)", 15, STREAM, 600)

# ---------------------------------------------------------------- 3 automation
box(284, 772, 380, 130, None, "Cloud Scheduler", "", [], AUTO, icon_kind="clock")
for i, (n, w) in enumerate([("group-2-flight-download-job", "Monday 05:00"), ("group-2-flight-publish-job", "daily 06:00"), ("group-2-flight-summary-job", "daily 08:00")]):
    text(298, 834 + 23 * i, n, 15, AUTO, 600, mono=True)
    text(652, 834 + 23 * i, w, 15.5, MUT, anchor="end")
arrow([(284, 840), (262, 840), (262, 290), (282, 290)], AUTO, ["starts the job"], 270, 388, "start")
arrow([(470, 772), (470, 692)], AUTO, ["starts the job"], 480, 719, "start")
arrow([(664, 838), (910, 838)], AUTO, ["HTTPS POST,", "signed (OIDC)"], 780, 810)

# ---------------------------------------------------------------- warehouse
add(f'<rect x="1232" y="142" width="352" height="774" rx="12" fill="#eaf1fd" stroke="{GCP}" stroke-width="2"/>')
icon("bigquery", 1264, 170, GCP)
text(1292, 176, "BigQuery, data warehouse", 19, INK, 700)
text(1248, 210, "dataset Flight_Data_v1", 15.5, GCP, 600, mono=True)


def table(y, h, title, lines, color, x=1246, w=324):
    add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="#fff" stroke="{color}" stroke-width="1.8"/>')
    text(x + 12, y + 25, title, 16.5, color, 700, mono=True, box=x + w - 6)
    for i, s in enumerate(lines):
        text(x + 12, y + 48 + 21 * i, s, 15.5, MUT, box=x + w - 6)


table(222, 80, "dim_airline, dim_airport", ["route_passengers: people per route", ], BATCH)
text(1258, 291, "p52_operating_costs: cost per minute", 15.5, MUT, box=1564)
table(314, 124, "fact_flights", ["1 row = 1 flight, about 17 million", "history and new flights together", "partitioned by month,", "clustered by airline and airport"], BATCH)
table(450, 80, "plane_plan, sent_days", ["flight plan and number of flights sent,", "stored by the publisher"], STREAM)
table(542, 102, "v_priority_planes", ["ranks late planes by the delay they", "will probably still cause", "+ 2 materialized views for fast charts"], STREAM)
table(656, 80, "daily_summary, data_checks", ["Frontier and other airlines per day,", "result of every check"], AUTO)
text(1248, 762, "dataset Flight_Dashboard_v2", 15.5, GCP, 600, mono=True)
table(774, 130, "dash_daily, dash_hourly, …", ["small tables, so a chart reads", "megabytes instead of gigabytes", "what_if: replay of one year with", "one change at a time"], AUTO)

arrow([(1094, 244), (1244, 244)], BATCH, ["builds"], 1163, 234)
arrow([(1094, 300), (1150, 300), (1150, 350), (1244, 350)], BATCH, ["MERGE"], 1198, 340)
text(1198, 369, "new rows", 15, BATCH, 600, "middle")
arrow([(1084, 616), (1124, 616), (1124, 410), (1244, 410)], STREAM, ["streaming", "insert"], 1134, 440, "start")
arrow([(1084, 786), (1150, 786), (1150, 696), (1244, 696)], AUTO, ["SQL", "procedures"], 1164, 806)
arrow([(1084, 850), (1244, 850)], AUTO)

# ---------------------------------------------------------------- dashboard
box(1676, 190, 224, 112, None, "Identity-Aware", "", [], USE, icon_kind="shield")
text(1736, 246, "Proxy", 18, INK, 700)
text(1690, 270, "Google sign-in, only", 15.5, MUT)
text(1690, 290, "people on the list", 15.5, MUT)
box(1676, 384, 224, 256, None, "Cloud Run service", "group-2-flight-dashboard", [], USE, icon_kind="run", name_size=15)
text(1690, 472, "Streamlit dashboard", 16, INK, 600)
for i, s in enumerate(["Home, Why, Cost,", "What if, Live, Ask:", "filters, own charts,", "comparison, drill-down,", "Live page refreshes", "every 30 seconds"]):
    text(1690, 496 + 22 * i, s, 15.5, MUT)
box(1676, 766, 224, 130, None, "Vertex AI", "gemini-3.1-flash-lite", ["turns a question into SQL;", "checked before it runs"], USE, icon_kind="ai", name_size=15)
arrow([(1788, 302), (1788, 382)], USE, ["signed in"], 1798, 347, "start")
arrow([(1584, 512), (1674, 512)], USE, ["query"], 1629, 502)
text(1629, 532, "results", 15, USE, 600, "middle")
arrow([(1750, 640), (1750, 764)], USE, ["question"], 1740, 708, "end")
arrow([(1830, 766), (1830, 642)], USE, ["SQL"], 1840, 708, "start")

# ---------------------------------------------------------------- outside, right
box(1936, 180, 164, 172, None, "Users", "", [], USE, icon_kind="user")
for i, s in enumerate(["Frontier's operations", "management: decide", "what to change;", "duty team: which", "plane first"]):
    text(1948, 242 + 21 * i, s, 15.5, MUT, box=2098)
arrow([(1936, 246), (1902, 246)], USE)
text(2018, 374, "browser, HTTPS", 15, USE, 600, "middle")
box(1936, 944, 164, 122, None, "Our team", "", [], MUT, icon_kind="user")
for i, s in enumerate(["one member gets", "an email when", "something fails"]):
    text(1948, 1006 + 21 * i, s, 15.5, MUT)

# ---------------------------------------------------------------- operations
add(f'<rect x="244" y="936" width="1656" height="134" rx="12" fill="#fff" stroke="{LINE}" stroke-width="1.6"/>')
text(262, 962, "Running it safely", 18, INK, 700)
cols = [(262, "shield", "IAM", ["5 service accounts, each with", "only the rights it needs"]),
        (620, "code", "Cloud Build, Artifact Registry", ["build and keep the container", "images of all Cloud Run parts"]),
        (1000, "storage", "Cost control", ["10 USD monthly budget warning,", "size limit on dashboard queries"]),
        (1370, "bell", "Cloud Logging, Cloud Monitoring", ["5 alerts: day not sent, flights waiting,", "flight rejected, schedule or check failed"])]
for x, k, t, ls in cols:
    icon(k, x + 19, 1002, MUT)
    text(x + 48, 996, t, 16.5, INK, 700)
    for i, s in enumerate(ls):
        text(x + 48, 1018 + 21 * i, s, 15.5, MUT)
arrow([(1900, 1010), (1934, 1010)], MUT)

# ---------------------------------------------------------------- legend
y = 1120
for x, c, s in [(24, BATCH, "Batch data"), (160, STREAM, "New flights"), (306, AUTO, "Scheduled"), (440, USE, "Dashboard and users")]:
    add(f'<path d="M{x},{y} H{x + 34}" stroke="{c}" stroke-width="3" marker-end="url(#a{c[1:]})"/>')
    text(x + 44, y + 5, s, 16, INK)
add(f'<rect x="650" y="{y - 12}" width="34" height="24" rx="5" fill="none" stroke="{INK}" stroke-width="2"/>')
text(694, y + 5, "runs without help", 16, INK)
add(f'<rect x="860" y="{y - 12}" width="34" height="24" rx="5" fill="none" stroke="{INK}" stroke-width="2" stroke-dasharray="7 5"/>')
text(904, y + 5, "SQL started by hand when the history is extended", 16, INK)
text(24, 1162, "Everything in the diagram is built. Planned, not built: running the dashed step automatically for every new month.", 16, MUT)
add("</svg>")
Path(__file__).with_name("architecture.svg").write_text("\n".join(out), encoding="utf-8")
