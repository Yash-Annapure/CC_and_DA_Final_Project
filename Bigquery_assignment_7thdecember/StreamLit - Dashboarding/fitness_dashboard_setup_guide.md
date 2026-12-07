# Fitness Analytics Dashboard — Setup and Run Guide

This guide explains how to set up and run the Streamlit dashboard in `app.py` on macOS. The same Python commands work on most Linux systems; Windows commands are included where they differ.

## 1. What you need

Before starting, make sure you have:

- Python 3 installed
- A Google Cloud project: `ccda-2026`
- A BigQuery dataset and table containing the fitness profile data
- The Google Cloud CLI (`gcloud`) installed
- A Google account with permission to query BigQuery and read the table

Check Python:

```bash
python3 --version
```

Check the Google Cloud CLI:

```bash
gcloud --version
```

If `gcloud` is not installed, install the Google Cloud CLI using the official instructions:

https://cloud.google.com/sdk/docs/install

## 2. Important: check the BigQuery table name

The pasted `app.py` currently contains:

```python
table_id = "ccda-2026.orders_dataset.orders"
```

However, the fitness profile columns shown for this exercise are:

- `name`
- `age`
- `date_of_birth`
- `fitness_level`
- `goals`
- `preferences`
- `limitations`

The table name must point to the BigQuery table that actually contains those columns. In the earlier fitness dashboard setup, the table was:

```python
table_id = "ccda-2026.fitness_data.fitness_profiles_cleaned"
```

If that is the correct table in your project, replace the `table_id` line in `app.py` with the value above.

The query in the pasted script does not select `date_of_birth`, which is fine because the current dashboard does not display it. Do not add that column unless it exists in the selected table.

You can verify the table in the BigQuery console:
1. Open https://console.cloud.google.com/bigquery
2. Select project `ccda-2026`.
3. Expand the dataset.
4. Select the table.
5. Check the **Schema** tab and confirm that the selected table has the columns used by the SQL query.

## 3. Create the project folder

Open Terminal and move to the directory where you want the project:

```bash
mkdir fitness-dashboard
cd fitness-dashboard
```

Save the Streamlit code in a file named:

```text
app.py
```

Your project should look like this:

```text
fitness-dashboard/
├── app.py
├── requirements.txt
└── .venv/
```

The `.venv` folder will be created in the next step.

## 4. Create and activate a virtual environment

A virtual environment keeps this project's Python packages separate from other Python projects.

### macOS / Linux

```bash
python3 -m venv .venv
source .venv/bin/activate
```

### Windows PowerShell

```powershell
py -3 -m venv .venv
.venv\Scripts\Activate.ps1
```

After activation, the terminal prompt should begin with `(.venv)`.

Use `python` and `pip` from the activated environment for all remaining steps. Do not run the script using a different absolute Python path.

## 5. Install the Python requirements

Create a file named `requirements.txt` with:

```text
streamlit
pandas
plotly
google-cloud-bigquery
db-dtypes
google-cloud-bigquery-storage
```

Install the packages:

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

What each package does:

| Package | Purpose |
|---|---|
| `streamlit` | Builds and runs the web dashboard |
| `pandas` | Cleans and processes the BigQuery results |
| `plotly` | Creates interactive charts |
| `google-cloud-bigquery` | Connects Python to BigQuery and runs SQL |
| `db-dtypes` | Supports BigQuery data types when converting query results to Pandas |
| `google-cloud-bigquery-storage` | Optional faster data transfer for DataFrame downloads |

The BigQuery Storage package is optional for basic operation. Without it, the BigQuery client can download query results through the REST API, usually with a warning and potentially slower performance for larger results.

## 6. Authenticate with Google Cloud

The dashboard uses Application Default Credentials (ADC). For local development, authenticate using your Google account.

```bash
gcloud auth login
gcloud auth application-default login
```

A browser window opens. Sign in with the Google account that has access to the BigQuery project and table.

Set the active Google Cloud project:

```bash
gcloud config set project ccda-2026
```

Set the quota project for Application Default Credentials:

```bash
gcloud auth application-default set-quota-project ccda-2026
```

The account needs permission to use the quota project. If this command reports a permission error, ask the project administrator to grant the required Service Usage permission.

### Required BigQuery permissions

The account running the dashboard needs permission to:

- Create BigQuery query jobs in project `ccda-2026` (commonly through `roles/bigquery.jobUser`).
- Read the selected dataset/table (commonly through `roles/bigquery.dataViewer` on the dataset).

The exact permissions can be granted through broader roles, but do not grant Owner or Editor just to make this read-only dashboard work.

## 7. Check the connection before starting Streamlit

With `.venv` activated, run:

```bash
python -c "from google.cloud import bigquery; c=bigquery.Client(project='ccda-2026'); print('Project:', c.project); print('BigQuery client created successfully')"
```

This confirms that the Python library and credentials can initialize the client. It does not yet verify that the table query succeeds.

To test the actual table, run this command after confirming the correct table ID:

```bash
bq query --use_legacy_sql=false \
'SELECT name, age, fitness_level, goals, preferences, limitations
 FROM `ccda-2026.fitness_data.users_raw`
 LIMIT 10'
```

If your actual table has a different dataset or table name, update the fully qualified name in this test query too.

## 8. Run the dashboard

Make sure:

- You are in the `fitness-dashboard` directory.
- The virtual environment is activated (`(.venv)` is visible).
- `app.py` contains the correct BigQuery table ID.
- Google Cloud authentication has completed.

Start Streamlit:

```bash
streamlit run app.py
```

Streamlit will print a local URL, normally:

```text
http://localhost:8501
```

Open that address in your browser.

To stop the dashboard, return to Terminal and press:

```text
Ctrl + C
```

## 9. How the dashboard works

The app follows this flow:

```text
Google Cloud authentication
          |
          v
Streamlit app (app.py)
          |
          v
BigQuery SELECT query
          |
          v
Pandas DataFrame
          |
          v
Data cleaning and filters
          |
          v
KPI cards, charts and member table
```

The app uses `st.cache_data(ttl=300)`, so the query result is cached for up to five minutes. The refresh button clears the cache and reruns the app.

All filters and transformations happen in the Streamlit application after the data is read. The app does not insert, update, or delete BigQuery records.

## 10. Common errors and fixes

### `ModuleNotFoundError: No module named 'google'`

The BigQuery library is not installed in the Python environment running the app.

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
```

### `ProjectId must be non-empty`

Make sure the code creates the client with a project:

```python
client = bigquery.Client(project="ccda-2026")
```

You can also set the environment variable:

```bash
export GOOGLE_CLOUD_PROJECT="ccda-2026"
```

### Warning: credentials have no quota project

Set the ADC quota project:

```bash
gcloud auth application-default set-quota-project ccda-2026
```

This warning is separate from the Python package installation.

### Warning: BigQuery Storage module not found

Install the optional Storage package:

```bash
python -m pip install google-cloud-bigquery-storage
```

The query can still work without this package, using the REST endpoint instead.

### `Access Denied` or `Permission bigquery.jobs.create denied`

The signed-in Google account does not have sufficient BigQuery permissions. Check that it can create query jobs in the project and read the dataset/table.

### `Not found: Dataset` or `Not found: Table`

The fully qualified table name is wrong, or the table is in another project, dataset, or location. Verify the table in the BigQuery console and update `table_id` in `app.py`.

### `Unrecognized name: name` or another missing column

The selected BigQuery table does not have the columns expected by the SQL query. Check the table schema and select the correct fitness profiles table.

### Streamlit command not found

Activate `.venv` and reinstall requirements:

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
```

Then run:

```bash
python -m streamlit run app.py
```

## 11. Daily start-up commands

After the initial setup, you normally only need:

```bash
cd fitness-dashboard
source .venv/bin/activate
streamlit run app.py
```

On Windows PowerShell:

```powershell
cd fitness-dashboard
.venv\Scripts\Activate.ps1
streamlit run app.py
```

## 12. Read-only and data handling notes

- The dashboard executes a `SELECT` query only.
- It does not write to BigQuery.
- The app caches query results for five minutes.
- The CSV download exports the currently filtered rows from the dashboard.
- The `age` field is used as stored in BigQuery; the app does not recalculate it from `date_of_birth`.

**Data-quality reminder:** Check that `age` is consistent with `date_of_birth` before using age-based charts to make business decisions.
