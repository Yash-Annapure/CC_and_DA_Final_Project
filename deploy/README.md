# Deploying the streaming and automation pipeline

Project `group-2-flight-airline-ops`, region `us-central1`. Run the stages in order, from the repo root.
Each command is one line, so it works in PowerShell and Bash.

**Never touched:** `Raw_data_v1`, `Clean_data_v1`, the `mv_daily_*` views, `Flight_Dashboard`, `datasets/` in the bucket,
and the class-exercise topics, services and datasets in the same project.

```
held-back months in Cloud Storage -> publisher (Cloud Run job) -> Pub/Sub -> consumer (Cloud Run) /events -> fact_flights
Cloud Scheduler -> consumer /summary -> daily_summary            fact_flights + airport_playbook -> v_delay_alerts
```

## Stage A: warehouse
First upload the passenger files (about 12 MB):
```
python download_dataset/download_t100.py
gcloud storage cp download_dataset/data/t100/t100_2024.csv.gz download_dataset/data/t100/t100_2025.csv.gz download_dataset/data/t100/t100_2026.csv.gz gs://group-2-flight-airline-ops/reference/t100/
```
Then run the files in `sql/warehouse/` in BigQuery Studio, in this order (paste, then Run):

| File | Creates | Check |
|---|---|---|
| `01_fact_flights.sql` | `fact_flights`, filled with the history | 16,961,476 rows |
| `02_daily_summary.sql` | `daily_summary`, procedure `refresh_daily_summary` | 1,764 rows (882 days x 2 groups) |
| `03_reference_tables.sql` | `t100_raw`, `dim_airline`, `dim_airport`, `route_passengers` | 1,244,195 raw rows; 15 airlines; DJT and PBI both map to PBI |
| `04_airport_playbook.sql` | `airport_playbook`, view `v_delay_alerts` | about 96 airports, 32,867 late planes; 0 alerts |
| `05_dashboard_views.sql` | `mv_fact_daily_carrier_airport`, `mv_fact_daily_carrier_hour` | `SUM(flights)` = 16,961,476 in both |
| `06_export_processed.sql` | Parquet files in `processed/flights_clean/` | files visible in the bucket |

## Stage B: incoming files and identities
Each part gets its own service account with only the rights it needs.
```
python download_dataset/download_bts.py 2026-06 2026-09
gcloud storage cp download_dataset/data/bts/ontime_2026_06.csv.gz download_dataset/data/bts/ontime_2026_07.csv.gz download_dataset/data/bts/ontime_2026_08.csv.gz download_dataset/data/bts/ontime_2026_09.csv.gz gs://group-2-flight-airline-ops/incoming/
gcloud storage cp deploy/initial_state.json gs://group-2-flight-airline-ops/incoming/_state.json
gcloud iam service-accounts create group-2-flight-consumer --display-name="Flight consumer (Cloud Run)"
gcloud iam service-accounts create group-2-flight-publisher --display-name="Flight publisher (Cloud Run job)"
gcloud iam service-accounts create group-2-flight-invoker --display-name="Calls the consumer and the publisher"
gcloud projects add-iam-policy-binding group-2-flight-airline-ops --member="serviceAccount:group-2-flight-consumer@group-2-flight-airline-ops.iam.gserviceaccount.com" --role=roles/bigquery.jobUser --condition=None
gcloud storage buckets add-iam-policy-binding gs://group-2-flight-airline-ops --member="serviceAccount:group-2-flight-publisher@group-2-flight-airline-ops.iam.gserviceaccount.com" --role=roles/storage.objectUser --condition="title=incoming-only,expression=resource.name.startsWith('projects/_/buckets/group-2-flight-airline-ops/objects/incoming/')"
```
Then run `deploy/grants.sql` in BigQuery Studio. It lets the consumer write to `fact_flights` and `daily_summary` only.

## Stage C: container and consumer service
```
gcloud artifacts repositories create group-2-flight --repository-format=docker --location=us-central1
gcloud builds submit streaming --tag=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/streaming:v1
gcloud run deploy group-2-flight-consumer --image=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/streaming:v1 --region=us-central1 --service-account=group-2-flight-consumer@group-2-flight-airline-ops.iam.gserviceaccount.com --no-allow-unauthenticated --concurrency=16 --min-instances=0 --max-instances=5 --memory=512Mi --timeout=300
gcloud run services add-iam-policy-binding group-2-flight-consumer --region=us-central1 --member="serviceAccount:group-2-flight-invoker@group-2-flight-airline-ops.iam.gserviceaccount.com" --role=roles/run.invoker
```
`gcloud run deploy` prints the service URL. Use it as `SERVICE_URL` below.

## Stage D: Pub/Sub and publisher job
The two `gcp-sa-pubsub` lines let Pub/Sub itself move failed messages to the dead-letter topic.
```
gcloud pubsub topics create group-2-flight-events
gcloud pubsub topics create group-2-flight-events-dlq
gcloud pubsub subscriptions create group-2-flight-events-dlq-sub --topic=group-2-flight-events-dlq --expiration-period=never
gcloud pubsub subscriptions create group-2-flight-events-sub --topic=group-2-flight-events --push-endpoint=SERVICE_URL/events --push-auth-service-account=group-2-flight-invoker@group-2-flight-airline-ops.iam.gserviceaccount.com --ack-deadline=60 --min-retry-delay=10s --max-retry-delay=600s --dead-letter-topic=group-2-flight-events-dlq --max-delivery-attempts=5 --expiration-period=never
gcloud pubsub topics add-iam-policy-binding group-2-flight-events-dlq --member="serviceAccount:service-905273091631@gcp-sa-pubsub.iam.gserviceaccount.com" --role=roles/pubsub.publisher
gcloud pubsub subscriptions add-iam-policy-binding group-2-flight-events-sub --member="serviceAccount:service-905273091631@gcp-sa-pubsub.iam.gserviceaccount.com" --role=roles/pubsub.subscriber
gcloud pubsub topics add-iam-policy-binding group-2-flight-events --member="serviceAccount:group-2-flight-publisher@group-2-flight-airline-ops.iam.gserviceaccount.com" --role=roles/pubsub.publisher
gcloud run jobs deploy group-2-flight-publisher --image=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/streaming:v1 --region=us-central1 --service-account=group-2-flight-publisher@group-2-flight-airline-ops.iam.gserviceaccount.com --command=python --args=publisher.py,--next-day,--rate=150 --max-retries=1 --task-timeout=15m --memory=1Gi
gcloud run jobs add-iam-policy-binding group-2-flight-publisher --region=us-central1 --member="serviceAccount:group-2-flight-invoker@group-2-flight-airline-ops.iam.gserviceaccount.com" --role=roles/run.invoker
```

## Stage E: end-to-end test
1. Count before: `SELECT COUNT(*) FROM Flight_Data_v1.fact_flights WHERE flight_date >= '2026-06-01'` -> 0.
2. Publish one day: `gcloud run jobs execute group-2-flight-publisher --region=us-central1 --wait`.
   The log says how many flights were published.
3. Count again: it must have grown by **exactly** that number. Check `v_delay_alerts` for that day's late planes.
4. Bad message: `gcloud pubsub topics publish group-2-flight-events --message="not a flight"`. After 5 attempts it
   must appear in `gcloud pubsub subscriptions pull group-2-flight-events-dlq-sub --limit=1`, and the count must not change.

5. Repeats: `gcloud run jobs execute group-2-flight-publisher --region=us-central1 --args=publisher.py,--date=2026-06-01,--carrier=F9,--limit=5 --wait`
   sends 5 flights again. `fact_flights` shows 5 extra rows, `daily_summary` must not change, and the first summary
   run at least 90 minutes later must report `duplicates_removed: 5`.

`--rate=150` matters: without it, one day was sent in a single burst and Cloud Run refused 4,871 requests (Pub/Sub
retried them all, nothing was lost). At 150 flights a second there were none.

## Stage F: schedules
Two jobs on purpose: 06:00 only simulates the airline's live feed, 08:00 is the real daily report.
```
gcloud scheduler jobs create http group-2-flight-publish-job --location=us-central1 --schedule="0 6 * * *" --time-zone=Europe/Berlin --uri=https://run.googleapis.com/v2/projects/group-2-flight-airline-ops/locations/us-central1/jobs/group-2-flight-publisher:run --http-method=POST --oauth-service-account-email=group-2-flight-invoker@group-2-flight-airline-ops.iam.gserviceaccount.com
gcloud scheduler jobs create http group-2-flight-summary-job --location=us-central1 --schedule="0 8 * * *" --time-zone=Europe/Berlin --uri=SERVICE_URL/summary --http-method=POST --oidc-service-account-email=group-2-flight-invoker@group-2-flight-airline-ops.iam.gserviceaccount.com --oidc-token-audience=SERVICE_URL --attempt-deadline=300s --max-retry-attempts=3
```
Test without waiting: `gcloud scheduler jobs run group-2-flight-summary-job --location=us-central1`.

## Stage G: dashboard tables
1. Run `sql/warehouse/07_dashboard_tables.sql` in BigQuery Studio. It creates the dataset `Flight_Dashboard_v2` and fills it.
   Check: `SELECT SUM(flights) FROM Flight_Dashboard_v2.dash_daily` equals the number of different flights in `fact_flights`.
2. Create the dashboard's identity, then run the last three `GRANT` statements of `deploy/grants.sql`:
```
gcloud iam service-accounts create group-2-flight-dashboard --display-name="Flight dashboard (Cloud Run)"
gcloud projects add-iam-policy-binding group-2-flight-airline-ops --member="serviceAccount:group-2-flight-dashboard@group-2-flight-airline-ops.iam.gserviceaccount.com" --role=roles/bigquery.jobUser --condition=None
gcloud projects add-iam-policy-binding group-2-flight-airline-ops --member="serviceAccount:group-2-flight-dashboard@group-2-flight-airline-ops.iam.gserviceaccount.com" --role=roles/aiplatform.user --condition=None
```
3. New consumer version, so that the 08:00 job also refreshes these tables:
```
gcloud builds submit streaming --tag=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/streaming:v2
gcloud run services update group-2-flight-consumer --region=us-central1 --image=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/streaming:v2
```

## Stage H: dashboard on Cloud Run, with Google sign-in
Identity-Aware Proxy (IAP) asks every visitor to sign in with Google and lets in only the people listed.
`--iap` also gives the sign-in service the right to call the dashboard.
```
gcloud services enable iap.googleapis.com
gcloud builds submit dashboard --tag=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/dashboard:v2
gcloud run deploy group-2-flight-dashboard --image=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/dashboard:v2 --region=us-central1 --service-account=group-2-flight-dashboard@group-2-flight-airline-ops.iam.gserviceaccount.com --no-allow-unauthenticated --iap --session-affinity --concurrency=40 --min-instances=0 --max-instances=2 --memory=1Gi --timeout=3600
```
Then once for each person (four team members and the lecturer), with their SRH address as `EMAIL`:
```
gcloud iap web add-iam-policy-binding --resource-type=cloud-run --service=group-2-flight-dashboard --region=us-central1 --member="user:EMAIL" --role=roles/iap.httpsResourceAccessor
```
Check: a private browser window must show the Google sign-in, never the dashboard.
Address: https://group-2-flight-dashboard-905273091631.us-central1.run.app

## Stage I: priority list (which late plane first?)
1. Run `sql/warehouse/08_priority_planes.sql` in BigQuery Studio. Check: `delay_impact` has 168 rows and no empty
   `expected_later_min`; its `past_cases` are 30 or more in every row.
2. The publisher loads each day's flight plan before it sends the flights, so it may now run load jobs and write to
   `plane_plan` (and no other table). Run the last `GRANT` of `deploy/grants.sql`, then:
```
gcloud projects add-iam-policy-binding group-2-flight-airline-ops --member="serviceAccount:group-2-flight-publisher@group-2-flight-airline-ops.iam.gserviceaccount.com" --role=roles/bigquery.jobUser --condition=None
gcloud builds submit streaming --tag=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/streaming:v3
gcloud run jobs update group-2-flight-publisher --region=us-central1 --image=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/streaming:v3
```
3. Plans for days that were sent before this stage, one run per day:
```
gcloud run jobs execute group-2-flight-publisher --region=us-central1 --args=publisher.py,--date=2026-06-01,--plan-only --wait
```
4. Dashboard with the new Live page:
```
gcloud builds submit dashboard --tag=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/dashboard:v3
gcloud run services update group-2-flight-dashboard --region=us-central1 --image=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/dashboard:v3
```

## Stage J: data checks, alerts and budget
1. Run `sql/warehouse/09_data_checks.sql` in BigQuery Studio, then the last two `GRANT` statements of `deploy/grants.sql`.
2. The days sent before this stage have no entry in `sent_days`. Their numbers come from the publisher's own log:
```
INSERT INTO Flight_Data_v1.sent_days VALUES ('2026-06-01', 20848, '2026-12-12 12:22:26+00'), ('2026-06-02', 18943, '2026-12-12 12:35:08+00'), ('2026-06-03', 19311, '2026-12-12 12:57:36+00');
```
3. New versions: the publisher notes how many flights it sends, the consumer runs the checks at 08:00, the dashboard shows them.
```
gcloud builds submit streaming --tag=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/streaming:v4
gcloud run services update group-2-flight-consumer --region=us-central1 --image=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/streaming:v4
gcloud run jobs update group-2-flight-publisher --region=us-central1 --image=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/streaming:v4
gcloud builds submit dashboard --tag=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/dashboard:v4
gcloud run services update group-2-flight-dashboard --region=us-central1 --image=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/dashboard:v4
```
4. Create an email channel (Monitoring > Alerting > Edit notification channels). Its full name
   (`projects/.../notificationChannels/...`) is `CHANNEL` below. Then one alert per thing that can go wrong:
```
gcloud monitoring policies create --policy-from-file=deploy/monitoring/1_publisher_failed.json --notification-channels=CHANNEL
gcloud monitoring policies create --policy-from-file=deploy/monitoring/2_flights_stuck.json --notification-channels=CHANNEL
gcloud monitoring policies create --policy-from-file=deploy/monitoring/3_flights_rejected.json --notification-channels=CHANNEL
gcloud monitoring policies create --policy-from-file=deploy/monitoring/4_schedule_failed.json --notification-channels=CHANNEL
gcloud monitoring policies create --policy-from-file=deploy/monitoring/5_data_check_failed.json --notification-channels=CHANNEL
```
5. Budget: an email when the project's cost, before any student credit, passes 50, 90 and 100% of 10 US dollars a month (the currency of the billing account). It only warns, it stops nothing.
   If the second command says the service is disabled, wait a minute and repeat it.
```
gcloud services enable billingbudgets.googleapis.com
gcloud billing budgets create --billing-account=BILLING_ACCOUNT --display-name="Group 2 flights" --budget-amount=10 --filter-projects=projects/group-2-flight-airline-ops --credit-types-treatment=exclude-all-credits --threshold-rule=percent=0.5 --threshold-rule=percent=0.9 --threshold-rule=percent=1.0 --notifications-rule-monitoring-notification-channels=CHANNEL
```
Test: `gcloud pubsub topics publish group-2-flight-events --message="not a flight"` must cause an email after a few minutes
(remove the message afterwards: `gcloud pubsub subscriptions pull group-2-flight-events-dlq-sub --limit=10 --auto-ack`).

The last flight day in the bucket is 30 September 2026. After it has been sent, the check "New flights arrived" fails every
day. Pause both schedules then.

## Stage K: what-if page and a shorter dashboard
1. Run `sql/warehouse/10_what_if.sql` in BigQuery Studio (reads about 1 GB). Check: 16 rows, and `late_pct` is the same as
   in `daily_summary` for Frontier and the same 12 months (27.53 for June 2025 to May 2026).
2. The replay showed that more ground time helps little, so one advice text changed in `04_airport_playbook.sql`. In the
   existing table:
```
UPDATE Flight_Data_v1.airport_playbook SET advice = 'Swap rarely possible; warn the next stations' WHERE advice = 'Swap rarely possible; warn the next stations and plan more ground time';
```
3. Dashboard with six pages instead of eight:
```
gcloud builds submit dashboard --tag=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/dashboard:v5
gcloud run services update group-2-flight-dashboard --region=us-central1 --image=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/dashboard:v5
```

## Stage L: Frontier's own cost per minute
The cost per minute now starts at $80 instead of an assumed $100. Frontier reports $79.64 for one gate-to-gate minute (fuel,
pilots, maintenance, aircraft leases; January 2024 to March 2026, `sql/queries/q4_cost_breakdown.sql`).
```
gcloud builds submit dashboard --tag=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/dashboard:v6
gcloud run services update group-2-flight-dashboard --region=us-central1 --image=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/dashboard:v6
```

## Stage M: introduction, route map and chart builder
Home starts with a short introduction and the animated map of Frontier's busiest routes. "Ask the data" has a tab "Build a chart":
choose the measure, the grouping, the airlines and the chart type.
```
gcloud builds submit dashboard --tag=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/dashboard:v7
gcloud run services update group-2-flight-dashboard --region=us-central1 --image=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/dashboard:v7
```

## Stage N: downloads in the cloud
A job looks every Monday for new months at BTS and stores them in the bucket. It never overwrites a flight month.
Turning a new month into history is still done by hand with the SQL files.
```
gcloud iam service-accounts create group-2-flight-downloader --display-name="Flight downloader (Cloud Run job)"
gcloud storage buckets add-iam-policy-binding gs://group-2-flight-airline-ops --member="serviceAccount:group-2-flight-downloader@group-2-flight-airline-ops.iam.gserviceaccount.com" --role=roles/storage.legacyBucketReader --condition=None
gcloud storage buckets add-iam-policy-binding gs://group-2-flight-airline-ops --member="serviceAccount:group-2-flight-downloader@group-2-flight-airline-ops.iam.gserviceaccount.com" --role=roles/storage.objectUser --condition="title=incoming-and-passengers,expression=resource.name.startsWith('projects/_/buckets/group-2-flight-airline-ops/objects/incoming/ontime_') || resource.name.startsWith('projects/_/buckets/group-2-flight-airline-ops/objects/reference/t100/')"
gcloud builds submit download_dataset --tag=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/downloader:v1
gcloud run jobs deploy group-2-flight-downloader --image=us-central1-docker.pkg.dev/group-2-flight-airline-ops/group-2-flight/downloader:v1 --region=us-central1 --service-account=group-2-flight-downloader@group-2-flight-airline-ops.iam.gserviceaccount.com --max-retries=1 --task-timeout=60m --memory=2Gi
gcloud run jobs add-iam-policy-binding group-2-flight-downloader --region=us-central1 --member="serviceAccount:group-2-flight-invoker@group-2-flight-airline-ops.iam.gserviceaccount.com" --role=roles/run.invoker
```
Test: the first command downloads September again and must say `identical`; the second is the normal run.
```
gcloud run jobs execute group-2-flight-downloader --region=us-central1 --args=cloud_download.py,--check,2026-09 --wait
gcloud run jobs execute group-2-flight-downloader --region=us-central1 --wait
```
Then the schedule:
```
gcloud scheduler jobs create http group-2-flight-download-job --location=us-central1 --schedule="0 5 * * 1" --time-zone=Europe/Berlin --uri=https://run.googleapis.com/v2/projects/group-2-flight-airline-ops/locations/us-central1/jobs/group-2-flight-downloader:run --http-method=POST --oauth-service-account-email=group-2-flight-invoker@group-2-flight-airline-ops.iam.gserviceaccount.com
```

## Stop or undo
- Pause: `gcloud scheduler jobs pause group-2-flight-publish-job --location=us-central1` (same for the summary job).
- Replay from the start: delete the streamed rows
  (`DELETE FROM Flight_Data_v1.fact_flights WHERE flight_date >= '2026-06-01' AND ingest_source = 'stream'`, at least
  90 minutes after the last event), delete those days from `daily_summary`, and upload `initial_state.json` again.
