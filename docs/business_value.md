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

---

## 2. Insight → decision → value

| # | Insight (from the data) | Decision it enables | Who decides | KPI to track |
|---|---|---|---|---|
| 1 | Knock-on delay is Frontier's #1 cost: 11.9 vs 6.0 min/flight, ≈ $119M/yr (Q1) | **Add turnaround buffer** to aircraft rotations instead of chasing ground crews | Network planning | Knock-on min/flight → target ≤ 6.0 (industry) |
| 2 | Delay snowballs through the day: knock-on rises from 3.2 min/flight at 6 am to 20.5 at 9 pm (industry 1.2 → 9.7) (Q2) | **Put the buffer where it pays**: afternoon and evening rotations, not the whole day | Network planning | % late by departure hour |
| 3 | Frontier is already 6 points behind at 6 am, and furthest behind late at night (+9.5 to +12.2 points after 10 pm) (Q2) | **Review late-night flights and the first wave**: the schedule never resets overnight, so yesterday's delay starts today's | Network planning, ops control | First-wave on-time %, late-night % late |
| 4 | At the same airport (same weather, same air traffic) Frontier is far behind at **ATL (+14.8 points, ≈ $24M/yr)**, SFO (+16.7), LAX (+13.7), LGA (+13.3); at LAS and PHX it is near its peers (+2 to +3), and its home hub DEN is not in the top 15 (Q3) | **Target station reviews** (turn process, ground handling, gate allocation), starting at ATL; don't spend at LAS/PHX | Station managers | Station gap vs other airlines (points) |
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
- **To align before the presentation:** Q2 still compares against *all* airlines (Frontier included), while Q1 and
  Q3 compare against the *rest* of the industry. The effect is small, but it should be made consistent.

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
