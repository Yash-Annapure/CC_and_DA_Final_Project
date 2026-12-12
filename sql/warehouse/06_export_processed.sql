-- Processed zone: the cleaned history as compressed Parquet files in Cloud Storage.
-- An open-format copy outside the warehouse, so it can be rebuilt or read by other tools (Spark, pandas).
EXPORT DATA OPTIONS (
  uri = 'gs://group-2-flight-airline-ops/processed/flights_clean/flights_clean-*.parquet',
  format = 'PARQUET', compression = 'SNAPPY', overwrite = TRUE
) AS
SELECT * FROM `group-2-flight-airline-ops.Flight_Data_v1.Clean_data_v1`;
