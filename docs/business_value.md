# Business Value: What Decisions Does the Platform Enable?

Group 2 · Frontier Airlines Operations Platform · for the final presentation ("Tie the pipeline to business value")

**Client:** Frontier Airlines (F9): the operations director, network planning (schedulers) and airport
station managers. **Their problem:** Frontier is the least punctual of the 15 US airlines, and nobody can say
*why* or *where* without days of manual work.

All numbers below come from our queries on 16.96M flights (Jan 2024 – May 2026), comparing Frontier with the
**rest of the industry** (the other 14 airlines combined). Queries: `sql/queries/q1–q3`.

---

## 1. The headline in three lines

1. **Frontier is the least punctual airline in the US**: 27.9% of flights arrive 15+ min late vs 21.3% for the
   rest of the industry (**rank 1 of 15**), which means about **13,100 extra late flights a year**.
2. **It is not mainly Frontier's own ground operations**: own-fault delay is 6.2 vs 5.2 min/flight (6th of 15),
   and weather is *better* than the industry (0.6 vs 1.0).
3. **It is knock-on delay, a schedule problem**: 11.9 vs 6.0 min/flight (**worst of 15**), worth about
   **$119M a year** in excess aircraft cost. Frontier's schedule has too little slack, so one late flight makes
   the next ones late.

> Rule of thumb for the board: every **1 minute** of delay per flight removed is worth about **$20M a year**
> (≈ 200,000 Frontier flights a year × $100.76 per aircraft-minute).

**All causes together, Frontier loses about $151M a year to delay versus its competitors** (Q2). Of that,
**$144M (95%) comes from being worse at the same hours**, and only $7.5M from scheduling into busier hours. So retiming
flights won't fix it; running the schedule with more slack will.

### Where the money goes, at Frontier's own costs (Q4)

**Frontier's cost of one aircraft-minute** (gate to gate, US domestic, Jan 2024 – Mar 2026), built from what Frontier
reports to the US DOT (Form 41, Schedule P-5.2) and BTS fuel data, divided by Frontier's minutes in our flight data:

| Fuel | Pilots | Maintenance | Aircraft leases | **Frontier total** | Industry average (A4A) |
|---|---|---|---|---|---|
| $26.96 (11.6 gallons) | $17.88 | $11.78 | $23.02 | **$79.64** | $100.76 |

**Frontier's extra delay vs the rest of the industry, per year:**

| Cause | Extra minutes | Extra fuel | Fuel | Pilots | Maintenance | Aircraft leases | **Total** |
|---|---|---|---|---|---|---|---|
| Knock-on (schedule) | 1.18M | 13.7M gal | $31.8M | $21.1M | $13.9M | $27.2M | **$94.0M** |
| Air traffic | 0.22M | 2.5M gal | $5.8M | $3.9M | $2.5M | $5.0M | **$17.1M** |
| Own fault (ground ops) | 0.19M | 2.2M gal | $5.2M | $3.4M | $2.3M | $4.4M | **$15.3M** |
| Weather | −0.08M | −1.0M gal | −$2.2M | −$1.5M | −$1.0M | −$1.9M | **−$6.6M** |
| **Total** | **1.51M** | **17.4M gal** | **$40.6M** | **$26.9M** | **$17.7M** | **$34.7M** | **$119.9M** |

At Frontier's own costs, its extra delay costs about **$120M a year**, including **17.4 million extra gallons of fuel
($40.6M)**. The $151M figure in Q1–Q3 uses the industry-average rate, so treat it as the upper bound and $120M as the
Frontier-specific figure. Flight attendants and overheads aren't in P-5.2, so $120M is conservative. Check: Frontier's
reported flying hours (917k) match our flight data (908k) within 1%.

---

## 2. Insight → decision → value

| # | Insight (from the data) | Decision it enables | Who decides | KPI to track |
|---|---|---|---|---|
| 1 | Knock-on delay is Frontier's #1 cost: 11.9 vs 6.0 min/flight, ≈ $119M/yr (Q1) | **Add turnaround buffer** to aircraft rotations instead of chasing ground crews | Network planning | Knock-on min/flight → target ≤ 6.0 (industry) |
| 2 | The extra cost grows through the day: $16.6M/yr for early flights (05–08) up to $30.2M for late night (21–04). The buffer needed to match competitors grows from **2.8 min/flight early to 9.7 min late night** (Q2) | **Size the buffer by time of day**: about 3 min on early rotations, 6–8 in the afternoon and evening, about 10 late at night | Network planning | Knock-on min/flight by time band |
| 3 | Even the first flights of the day carry $12.3M/yr of knock-on: yesterday's delay rolls into today (Q2) | **Protect the overnight reset**: review late-night rotations and spare-aircraft cover for the first wave | Network planning, ops control | First-wave on-time % |
| 4 | **At every one of the 15 costliest stations, knock-on is the biggest cost** (e.g. ATL $24.2M/yr: $18.1M schedule, $4.6M ground ops, $1.5M airport). It's a network-wide slack problem, not a few bad stations (Q3) | **Fix the schedule network-wide first**, not station by station | Network planning | Station knock-on cost |
| 4b | Where Frontier's **own ground operations** add the most extra cost: **ATL $4.6M (rank 1 of 54), PHL $2.4M (2), SJU $1.9M (3)**; SFO and PHX rank low (10th and 26th) (Q3) | **Station turn-process / ground-handler reviews at ATL, PHL, SJU first** | Station managers | Own-fault min/flight vs other airlines at the station |
| 5 | Weather delay is *below* the industry (0.6 vs 1.0 min/flight) (Q1) | **Stop blaming weather** in board reporting; focus on what Frontier controls | Ops director | — |
| 6 | Cancellations 2.0% vs 1.5% (≈ +1,000/yr), rank 5 of 15 (Q1) | Secondary priority after punctuality | Ops control | Cancellation % |

---

## 3. Why each part of the pipeline exists (and why batch vs streaming)

| Pipeline part | Business question it answers | Why this design |
|---|---|---|
| **1 · Batch:** BTS → Cloud Storage → BigQuery (`Raw_data_v1` → `Clean_data_v1` → `fact_flights`) | *"How do we compare with our competitors?"* Rank, gaps and $ impact (insights 1–6) | BTS is the **only source with all 15 airlines' performance**, and it publishes **monthly, about 2 months late**. Streaming monthly files makes no sense, so batch fits. Used for **strategic** decisions (quarterly schedule planning). |
| **2 · Streaming:** publisher → Pub/Sub → Cloud Run consumer → `fact_flights` | *"What is happening to our flights today?"* | Frontier's own flights happen continuously. Waiting 2 months for BTS is too late for **tactical** decisions (today's problem station, tonight's late rotations). In production the publisher is Frontier's own flight-ops system; we simulate it by replaying held-back June–September 2026. |
| **3 · Automation:** Cloud Scheduler → daily summary | *"Did our fix work? Is any station getting worse?"* | KPIs are recalculated every day with **no manual step**, so a schedule change can be checked before and after, and drift is spotted early. |
| **Dashboard** (Looker Studio) | One view per role: scorecard for the director, by-hour for planners, by-airport for station managers | Filters and drill-down let each team explore its own area without writing SQL. |

---

## 4. Closing the loop: how Frontier would use it

```
Benchmark (batch)  →  Decide (add buffer at ATL evening rotations)  →  Monitor daily (streaming + automation)
      ↑                                                                            │
      └──────────────── next BTS month confirms the gap closed vs competitors ─────┘
```

- **Success measures:** % late 15+ toward the industry's 21.3%, knock-on min/flight toward 6.0, and station gaps toward 0.
- **Each step is visible on the dashboard**: the scorecard shows the gap and its yearly cost, and the daily summary shows the trend.

---

## 5. Cost vs value

- **The platform:** serverless services that cost nothing when idle; partitioned and clustered BigQuery tables
  (queries scan < 1 GB); the dashboard reads small pre-aggregated tables (MBs per chart).
  *Put the real monthly figure from the GCP Billing report on the slide.*
- **The problem it surfaces:** about $119M a year of excess knock-on cost. Closing even 1 minute of the gap is worth
  about $20M a year, many orders of magnitude more than the platform costs.

---

## 6. Caveats to say out loud (they make the case stronger)

- **$100.76/min** is the Airlines for America 2024 average across all US airlines. A low-cost airline probably spends
  less per minute, so dollar figures are an **upper estimate**.
- **Delay causes are self-reported** by airlines to BTS.
- **The data shows where Frontier differs, not proof of why.** The decisions above are hypotheses, and the monitoring
  loop (section 4) is how Frontier would test them.
- **Streaming data is simulated** by replaying held-back months.
- **All three queries compare against the rest of the industry** (Frontier excluded), at the same time of day (Q2) or
  the same airport (Q3).

---

## 7. 60-second talk track

> "Frontier is the least punctual of the 15 US airlines: 28% of its flights arrive late, against 21% for everyone
> else. Our platform shows that it isn't mainly Frontier's ground crews and it isn't weather. It's knock-on delay:
> Frontier's schedule has no slack, so one late plane makes the next flights late. That gap alone costs about
> $119 million a year. It builds through the day, is worst late at night, and is concentrated at stations like
> Atlanta, where Frontier is 15 points worse than other airlines at the same airport. So our recommendation is
> targeted turnaround buffer on evening rotations and a station review starting with Atlanta. And because the
> pipeline refreshes automatically, every day through streaming and every month through the BTS batch, Frontier
> can see whether it worked."
>
> *(Add if time allows:)* "In total Frontier loses about $151 million a year to delay versus its competitors, and 95%
> of that comes from being worse at the same hours, not from flying at bad times. The buffer it needs grows from about
> 3 minutes per flight in the morning to about 10 at night."
