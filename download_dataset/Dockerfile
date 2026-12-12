FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1
WORKDIR /app
RUN pip install --no-cache-dir "google-cloud-storage==3.*"
COPY download_bts.py download_t100.py cloud_download.py ./
RUN useradd --no-create-home app
USER app
ENTRYPOINT ["python"]
CMD ["cloud_download.py"]
