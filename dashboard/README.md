# Frontier Operations dashboard

Run it (from this folder, in PowerShell):

    .venv\Scripts\python -m streamlit run app.py

First time on another computer: `python -m venv .venv`, then `.venv\Scripts\python -m pip install -r requirements.txt`,
then `gcloud auth application-default login`.

Check it: `.venv\Scripts\python test_dashboard.py dry` (validates every query in BigQuery for free).

Optional settings (environment variables): `GEMINI_MODEL`, `GEMINI_LOCATION`.
