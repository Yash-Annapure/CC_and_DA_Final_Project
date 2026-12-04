# Assignment: Adding Real-Time Data Capabilities to a Live Platform

---

## The Situation

Three months ago, a previous engineering team built a solid batch data platform for this client. The raw data is in cloud object storage. A clean, transformed version exists in an optimized format. A structured data warehouse holds working analytical queries. The client is happy — they went from no analytics to meaningful dashboards in a week.
AA
Now they want more. The operations director called again: "The board loved the reports, but everything is historical. We need to know what's happening *now*, not what happened last week. And the daily summary report — can it land in my inbox automatically at 8am without someone running a script?"

This is a different kind of engineering problem. Instead of one large batch that runs once, you need a pipeline that handles individual events as they arrive — in real time — and automation that runs on a schedule without anyone pressing a button.

You've inherited the platform from the previous team. The warehouse is already there, the schema is set, the fact table exists and has data in it. Your job today is to design the solution — and if time permits, build it.

---

## What You Are Building

Your primary deliverable is the **architecture diagram**. Before writing a single line of code or creating any cloud resource, your team must design the full solution on paper.

The diagram must show:

1. The original batch path (what already exists)
2. A new streaming path — events published to a topic, consumed by a service, inserted into the fact table
3. A new automation path — a scheduled trigger that computes a daily summary and writes it to a new summary table

If time permits after the diagram is complete, you will implement the design in GCP.

---

## Step 1 — Design the Architecture Diagram

This is the most important step. Everything else depends on getting this right.

Draw a diagram that shows all three paths through the system:

**The existing batch path** shows how data moved from raw storage through transformation into the warehouse. Even if you weren't the team that built it, understand it and represent it accurately.

**The new streaming path** must show: a publisher that sends individual domain events → a messaging topic → a consumer service with an HTTP endpoint → the existing fact table in the warehouse. Each component needs a real GCP service name and a name that follows your team's naming convention.

**The new automation path** must show: a scheduler that fires on a cron schedule → a summary endpoint on the same consumer service → a new summary table in the warehouse.

Every component in the diagram should be labeled with:
- The GCP service type (e.g., Cloud Pub/Sub, Cloud Run, BigQuery)
- The specific resource name you would create (e.g., `team-alpha-events-topic`)

**How you know this step is done:** The diagram exists. A classmate can follow the streaming path from "event published" to "row in warehouse" and the automation path from "scheduler fires" to "row in summary table" — without any explanation from you. All three paths are visible and all resource names are real and consistent with a team naming convention.

---

## If Time Permits — Build the Implementation

If your team completes the diagram with time to spare, begin implementing it. Work through the steps below in order. Each step builds on the previous one, so do not skip ahead.

### Implementation Step 1 — Set Up the Messaging Topic and Publisher

Set up the messaging topic from your diagram in GCP. Use the exact resource names you drew.

Write a publisher script that simulates real-time events by publishing batches of records to your topic. Each record must match your existing warehouse fact table schema. Every record should include a unique event identifier and a timestamp.

**How you know this step is done:** The topic exists in GCP. The publisher script runs without error.

---

### Implementation Step 2 — Deploy the Consumer Service

Write and deploy the consumer service from your diagram. The service must expose an HTTP endpoint that receives and processes each event. Connect your messaging topic to this endpoint so that messages published to the topic are automatically delivered to your service.

**How you know this step is done:** The service is deployed and running. The connection between your topic and service endpoint is active. You can verify the service is reachable.

---

### Implementation Step 3 — Run the End-to-End Test

Before running the publisher, record the current row count in your warehouse fact table. Run the publisher, then verify that the count has changed by the expected amount.

Take screenshots that document the proof of end-to-end flow.

**How you know this step is done:** The row count in your warehouse increased by exactly the number of messages you published. You have screenshots showing the full chain.

---

### Implementation Step 4 — Automate the Daily Summary

Extend your consumer service with a second endpoint that computes a daily summary from the fact table and writes it to a new summary table. Create the summary table in your warehouse.

Set up a scheduler that calls this endpoint automatically on a daily cron schedule. Test it immediately without waiting for the scheduled time.

**How you know this step is done:** The scheduled job exists. Triggering it manually produces a successful response. The summary table in your warehouse has a new row.

---

## What to Prepare for Your 5-Minute Presentation

Your presentation has two parts. The first is required. The second is a bonus if you reached implementation.

**Part 1 — Walk through the architecture diagram (3 minutes)** *(required for every group)*
Share your diagram and walk through all three paths. Explain what each component does, why you chose each GCP service, and how data flows from one component to the next. A good explanation here is worth more than a half-finished implementation.

**Part 2 — Live demonstration (2 minutes)** *(only if you completed implementation)*
If your group implemented the streaming pipeline, run it live and show events flowing from publisher to warehouse. If you also set up the scheduler, trigger it manually and show the summary table.

> **No slides required.** Your presentation is a walkthrough of your diagram and — if applicable — your running system. Open your diagram tool, run your queries, and show what you built.

---
