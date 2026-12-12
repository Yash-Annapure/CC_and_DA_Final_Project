# One image for both: the service runs the consumer; the Cloud Run job overrides the command to run publisher.py.
FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY flight_schema.py consumer.py publisher.py ./
RUN useradd --no-create-home app
USER app
CMD ["sh", "-c", "exec gunicorn --bind :${PORT:-8080} --workers 1 --threads 16 --timeout 300 consumer:app"]
