    # Assignment: Building a Cloud Data Platform — Day One Engagement


## The Situation

Your consulting firm has just been brought in by a client operating in your group's domain. The operations director called last week, frustrated: the team has been collecting data for years — transactional records, operational logs, customer activity — but it all lives in CSV files scattered across local drives and shared folders. Nobody can answer a business question in under three days because getting to the data is half the work.

The director's ask is specific: *get this data off local storage, into the cloud, and make it queryable by analysts before the end of the week.* The board wants numbers at their next meeting. You have one class session to deliver.

You've never seen this dataset before. That's normal for Day One of a consulting engagement. The data may have nulls, inconsistent formats, duplicate rows — you'll find out when you open it. Your job is to move quickly: secure the raw data, understand what you're working with, build a warehouse schema that makes sense for the domain, and hand the client a platform they can actually use.

---

## What You Are Building

By the end of this session, your team will have:

1. The client's raw data uploaded to cloud object storage — untouched, exactly as received
2. A cleaned, transformed version of that data in a format suitable for analytical processing
3. A structured data warehouse loaded into a query engine of your choice
4. Three analytical SQL queries that answer real questions about the client's domain
5. An architecture diagram showing the full data flow from source to warehouse

This is a batch pipeline — data moves in one direction, in one large batch, from raw files to a queryable warehouse. No streaming, no automation — that comes later in the project. Today is about getting the foundation right.

---

## Step 1 — Secure the Raw Data in Cloud Storage

The client's data is currently sitting on a local machine. Move it somewhere safe.

Your team needs to create two storage locations for this engagement. Use a naming convention that includes your team name so locations don't conflict with other groups.

One location holds the original, unmodified files. The other receives the output of your transformation pipeline. Keep them separate.

Upload your group's CSV dataset to the raw location. What matters is that the file lands in the right location and you can verify it's there before moving on.

**How you know this step is done:** Navigate to your raw storage location and confirm the file is there. Take a screenshot — you'll need it for your presentation.

---

## Step 2 — Explore and Clean the Data

Now the data is in the cloud, but you still don't know what you're working with. The client mentioned "a few issues" with the data — which in consulting usually means anything from one duplicate row to a column where 40% of values are null. You need to find out before you build a warehouse schema on top of faulty assumptions.

Open your data processing environment of choice and begin exploring. Document at least **five observations** about the dataset — things about its shape, quality, and content. Write these up as you would for a client's data team, not as a lab write-up.

After exploration, apply at least **three transformations** that improve the quality and usability of the data. Document each transformation decision and your reasoning.

Write the cleaned, transformed dataset out to your processed storage location in a format appropriate for analytical workloads.

**How you know this step is done:** Your processed storage location contains the transformed output. Verify the row count is what you expect given your transformation decisions.

---

## Step 3 — Design a Schema and Load into a Query Engine

The client's analysts need to run SQL queries. Before writing a single line of SQL, your team needs to decide how to structure the data.

You have two options — choose the one that fits your dataset:

- **A normalized relational schema** (tables with primary keys and foreign keys) works well when your data is a single flat table or has a small number of related entities. It enforces data integrity and is straightforward to load.
- **A warehouse schema** (star or snowflake pattern, with a central fact table and surrounding dimension tables) works well when your data has natural analytical dimensions — things like time, geography, product category — that analysts will want to filter and group by independently.

Look at your dataset. Pick the schema design that makes sense for the domain. Be ready to explain *why* you chose it.

Before you write any SQL or code, sketch the schema on paper or in a drawing tool. This sketch becomes part of your architecture diagram.

Create your tables in the query engine of your choice and load the data from your processed files.

**How you know this step is done:** Run a row count query against your main table. Confirm all tables exist and have data.

---

## Step 4 — Write Three Analytical Queries

The operations director wants to walk into the board meeting with three answers about the business. Your job is to write three SQL queries that actually say something interesting about the data.

Your three queries should answer meaningfully different business questions.

For each query, capture a screenshot of the results showing the query text and the first 10+ rows of output — not just a row count.

Prepare a one-sentence interpretation of what each query tells the client.

**How you know this step is done:** Three queries run successfully. Three screenshots saved. You can explain the business question each query answers.

---

## Step 5 — Draw the Architecture Diagram

Before you hand off any data platform, you document it. Any engineer who touches this system six months from now needs to understand what flows where, what format data is in at each stage, and which services are involved.

Draw a diagram that shows the complete batch pipeline your team built today.

Tool: Draw.io, Lucidchart, Excalidraw, or a hand-drawn photo. Any format is accepted as long as it's readable when presented on screen.

---

## What to Prepare for Your 5-Minute Presentation

Your presentation has three parts. Keep it tight — 5 minutes total.

**Part 1 — Show the infrastructure (2 minutes)**
Show your storage locations, your warehouse schema, and run one of your queries live.

**Part 2 — Show one interesting finding (2 minutes)**
Choose one thing you learned about the data during exploration that surprised you or changed how you designed the schema. Explain it in plain language.

**Part 3 — Show the architecture diagram (1 minute)**
Put the diagram on screen and walk through it in one pass.

> **No slides required.** Your presentation is a live walkthrough of what you built — open your tools, run your queries, and show the diagram directly. There is no need to prepare a PowerPoint or any other slide deck.

---
