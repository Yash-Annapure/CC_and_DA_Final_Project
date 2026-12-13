# Frontier Operations pitch deck: how we made it

The deck for the final presentation: a 3-minute story for Frontier Airlines leadership, ending in a live demo of the dashboard.

- **Online:** https://claude.ai/artifact/XzN2yAjK4nPHg7xJG1K7e8 (downloads as PowerPoint or PDF from the page)
- **Source:** `project/` in this folder
- **Cost figures used on slides 8 and 9:** `cost_data.md`

## 1. The brief

- **Audience:** airline leadership, not engineers. Surface-level, no technical detail unless asked.
- **Length:** 3 minutes at most, so very little text on the slides. We do the explaining; the speaker notes hold the talk track.
- **Goal:** one connected story: why Frontier runs late, what it costs, why our dashboard exists and how it helps.
- **Look:** professional and as close to our dashboard as possible, so the deck and the live demo feel like one product.

## 2. The story

Problem → cause → cost → dashboard. Each slide carries one idea, in the order a listener needs it.

| # | Slide | Its one idea |
|---|---|---|
| 1 | Cover | Why Frontier runs late, what it costs, and what to change |
| 2 | Six answers in one dashboard | Where, when, why, how much, what to do, did it work |
| 3 | Least punctual of 15 US airlines | 27.9% of Frontier flights late vs 21.3% for everyone else |
| 4 | A late plane stays late | Delay snowballs through a plane's day because stops are short |
| 5 | $120M a year | What the extra delay costs, and how the $80-a-minute figure is built |
| 6 | Why we built it | Before the dashboard vs with it |
| 7 | How it works | The architecture diagram |
| 8 | Cost analysis | What running the platform costs on Google Cloud |
| 9 | Why we built it this way | Service choices, cost control, batch vs streaming, business value, cost per day |
| 10 | Dashboard | Green title slide: switch to the live demo |

## 3. Design

Everything is taken from the dashboard's own style (`dashboard/style.css`, `dashboard/charts.py`).

**Colour.** The same palette and the same meaning as in the dashboard charts:

| Colour | Hex | Used for |
|---|---|---|
| Header green | `#00553a` | Header bar, background of the cover, cost and Dashboard slides |
| Frontier green | `#00704a` | Frontier in charts, labels, targets |
| Grey | `#8a949c` | Other airlines in charts |
| Orange | `#c2410c` | Problems: Frontier's bad numbers |
| Ink | `#14201b` | Headings and text |
| Muted | `#5a6761` | Secondary text, sources |
| Off-white / soft grey | `#fbfcfb` / `#f2f5f3` | The two light slide backgrounds, alternating |

**Type.** Barlow Semi Condensed for headings and numbers, Barlow for text, the dashboard's fonts. One scale used on every
slide: 112 px for hero numbers, 64 px titles, 40 px card headings and figures, 28 px body, 24 px small print and sources.

**Header bar.** Every slide starts with the dashboard's green bar and its "Frontier Operations" name. Instead of the
dashboard's page tabs it shows the four chapters of the story (The problem, The cause, The cost, The dashboard), with the
current one underlined, so the audience always knows where they are.

**Layout.** 1920 × 1080 slides with 128 px margins. Title at the same place on every slide. Recurring parts reused from the
dashboard: the big number with a line under it, the row of three facts between two thin lines, numbered points, cards with a
green top edge, and a table with right-aligned numbers.

**Charts.** Drawn by hand as SVG from our numbers, in the dashboard's chart style: no legend box, values written on the
chart, Frontier green against grey. The slope chart on slide 4 only joins the two figures we actually have (1st and 6th trip),
so it shows no invented points.

**Rhythm.** Dark green slides mark the big moments (cover, the $120M cost, the switch to the dashboard); light slides carry the
evidence. Content rises in gently when a slide opens; slides fade into each other.

## 4. How we built it

1. **Content first.** Every number comes from our own analysis; nothing was invented:
   - `docs/business_value.md`: Frontier vs the industry, the $120M a year, the $79.64 cost per minute and its breakdown.
   - `context.md`, benchmark section: the snowball by trip of the day, stops under an hour, Frontier vs Delta.
   - The dashboard pages (`dashboard/views.py`): what the dashboard offers each team.
   - `docs/architecture/architecture_tam.png`: the architecture diagram.
   - Google Cloud usage, read on 13 Dec 2026: the cost slides (details in `cost_data.md`).
2. **Built with Claude** as a Claude Slides artifact: each slide is an HTML file on a fixed 1920 × 1080 canvas, styled by one
   shared stylesheet.
3. **Cut down in rounds.** The first draft had 14 slides with full sentences. For a 3-minute talk we cut it to the slides that
   carry the story, moved the explanations into the speaker notes, and kept only titles, big numbers and short labels.
4. **Added on request:** the "six answers" overview, the cost-per-minute example with its assumption, the architecture
   diagram, the design-choices slide for the course requirements (service choices, BigQuery cost, data flow, business value),
   and the measured cost analysis.
5. **Checked against the code:** claims on the slides were checked against the project, for example that the 1 GB query cap
   applies to dashboard queries only (`dashboard/bq.py`), not to every query.

## 5. Files

```
ppt/
  README.md          this file
  cost_data.md       all measured cost figures and their sources
  project/
    deck.json        slide order, chapters, fonts
    deck.css         the shared look: colours, type scale, header bar, cards, tables, motion
    slides/          one HTML file per slide: cover, offer, problem, snowball, cost, why,
                     architecture, runcost, choices, helps
```

## 6. Changing the deck

Edit the slide files in `project/`, then republish them to the artifact (ask Claude), or open the link and edit directly in
the page. Keep slide ids stable, and add a new slide's id to `order` in `deck.json`. Change shared styling in `deck.css`,
not on single slides. The deck is public: every change is visible to anyone with the link straight away.
