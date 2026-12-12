-- The consumer may read the dataset (needed to call the procedure) but change only these two tables.
GRANT `roles/bigquery.dataViewer` ON SCHEMA `group-2-flight-airline-ops.Flight_Data_v1`
  TO "serviceAccount:group-2-flight-consumer@group-2-flight-airline-ops.iam.gserviceaccount.com";
GRANT `roles/bigquery.dataEditor` ON TABLE `group-2-flight-airline-ops.Flight_Data_v1.fact_flights`
  TO "serviceAccount:group-2-flight-consumer@group-2-flight-airline-ops.iam.gserviceaccount.com";
GRANT `roles/bigquery.dataEditor` ON TABLE `group-2-flight-airline-ops.Flight_Data_v1.daily_summary`
  TO "serviceAccount:group-2-flight-consumer@group-2-flight-airline-ops.iam.gserviceaccount.com";

-- The daily job rebuilds the dashboard's small tables, so it may write in that dataset (and only there).
GRANT `roles/bigquery.dataEditor` ON SCHEMA `group-2-flight-airline-ops.Flight_Dashboard_v2`
  TO "serviceAccount:group-2-flight-consumer@group-2-flight-airline-ops.iam.gserviceaccount.com";

-- The dashboard only reads.
GRANT `roles/bigquery.dataViewer` ON SCHEMA `group-2-flight-airline-ops.Flight_Data_v1`
  TO "serviceAccount:group-2-flight-dashboard@group-2-flight-airline-ops.iam.gserviceaccount.com";
GRANT `roles/bigquery.dataViewer` ON SCHEMA `group-2-flight-airline-ops.Flight_Dashboard_v2`
  TO "serviceAccount:group-2-flight-dashboard@group-2-flight-airline-ops.iam.gserviceaccount.com";

-- The publisher loads the flight plan of each day, and may write to this table only.
GRANT `roles/bigquery.dataEditor` ON TABLE `group-2-flight-airline-ops.Flight_Data_v1.plane_plan`
  TO "serviceAccount:group-2-flight-publisher@group-2-flight-airline-ops.iam.gserviceaccount.com";

-- The publisher notes how many flights it sends; the consumer writes the results of the data checks.
GRANT `roles/bigquery.dataEditor` ON TABLE `group-2-flight-airline-ops.Flight_Data_v1.sent_days`
  TO "serviceAccount:group-2-flight-publisher@group-2-flight-airline-ops.iam.gserviceaccount.com";
GRANT `roles/bigquery.dataEditor` ON TABLE `group-2-flight-airline-ops.Flight_Data_v1.data_checks`
  TO "serviceAccount:group-2-flight-consumer@group-2-flight-airline-ops.iam.gserviceaccount.com";
