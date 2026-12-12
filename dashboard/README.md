# Frontier Operations dashboard

Run it (from this folder, in PowerShell):

    .venv\Scripts\python -m streamlit run app.py

First time on another computer: `python -m venv .venv`, then `.venv\Scripts\python -m pip install -r requirements.txt`,
then `gcloud auth application-default login`.

Check it: `.venv\Scripts\python test_dashboard.py dry` (validates every query in BigQuery for free).

Optional settings (environment variables): `GEMINI_MODEL`, `GEMINI_LOCATION`.

Online: https://group-2-flight-dashboard-905273091631.us-central1.run.app (Google sign-in; only the team and the lecturer).
Deploy a new version: `deploy/README.md`, stage H.

Data: `Flight_Data_v1.fact_flights` (history plus streamed flights) and the small tables in `Flight_Dashboard_v2`,
both refreshed by the daily job at 08:00. The history pages stop at the last complete month.
