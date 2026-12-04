I'd pick Frontier Airlines (F9). It's the closest US match to Ryanair: an ultra-low-cost airline flying point to point with fast turnarounds. Its data also has the clearest problem to solve.

From your full 2024-01 to 2026-05 data:

┌───────────────────────────────┬───────────┬───────────┬──────────────────────┬───────────────────────────┐
│            Airline            │  Flights  │ Cancelled │ Arrived 15+ min late │ Knock-on delay min/flight │
├───────────────────────────────┼───────────┼───────────┼──────────────────────┼───────────────────────────┤
│ F9 Frontier                   │ 494,209   │ 2.0%      │ 27.3% (worst of 15)  │ 11.6 (worst)              │
├───────────────────────────────┼───────────┼───────────┼──────────────────────┼───────────────────────────┤
│ NK Spirit                     │ 502,820   │ 2.3%      │ 23.4%                │ 4.7                       │
├───────────────────────────────┼───────────┼───────────┼──────────────────────┼───────────────────────────┤
│ G4 Allegiant                  │ 299,569   │ 1.0%      │ 23.4%                │ 7.8                       │
├───────────────────────────────┼───────────┼───────────┼──────────────────────┼───────────────────────────┤
│ WN Southwest                  │ 3,376,847 │ 0.9%      │ 21.0%                │ 5.9                       │
├───────────────────────────────┼───────────┼───────────┼──────────────────────┼───────────────────────────┤
│ DL Delta (best large airline) │ 2,454,864 │ 1.2%      │ 18.2%                │ 3.9                       │
└───────────────────────────────┴───────────┴───────────┴──────────────────────┴───────────────────────────┘

"Knock-on delay" is the LateAircraftDelay column: minutes lost because the incoming plane arrived late.

Why Frontier works for the story:
- Clear problem: it is the least punctual of the 15 airlines, and knock-on delays are its biggest delay cause, at 11.6 minutes per flight versus 3.9 for Delta. Its tight turnarounds let one late plane spread delay through the rest of the day.
- Questions you can actually answer:
  - Which routes, airports and hours start the chains of delay?
  - How much would a turnaround buffer on the worst rotations save?
  - How does Frontier compare with its rivals Spirit and Allegiant?
- Size: about 494k flights is plenty for solid statistics and small enough for fast charts.

If you'd rather tell a success story, use Southwest (WN), the original point-to-point low-cost airline. It is the biggest airline in the data and has the lowest cancellation rate here, 0.9%.