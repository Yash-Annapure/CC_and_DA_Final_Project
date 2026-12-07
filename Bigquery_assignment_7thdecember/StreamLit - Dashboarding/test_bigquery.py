from google.cloud import bigquery

project_id = "group-2-flight-airline-ops"

if not project_id:
    raise RuntimeError("Set GOOGLE_CLOUD_PROJECT first.")

client = bigquery.Client(project="group-2-flight-airline-ops")

table_id = "group-2-flight-airline-ops.fitness_dummy.users"

query = f"""
SELECT
    *
FROM `{table_id}`
LIMIT 10
"""

df = client.query(query).to_dataframe()

print(df)
print(f"Rows returned: {len(df)}")
