"""Create the team's GCS bucket and upload the unified BTS CSV to its datasets/ folder.

Usage: python upload_raw.py
Setup: pip install google-cloud-storage
       gcloud auth application-default login
       gcloud config set project <PROJECT_ID>
Re-run safe: an existing bucket is kept and an existing raw object is never overwritten.
"""
import sys
from pathlib import Path

from google.api_core.exceptions import PreconditionFailed
from google.cloud import storage

BUCKET = "group-2-flight-airline-ops"
REGION = "us-central1"
# Period comes from download_bts.py, so we upload exactly the file it built for START..END.

sys.path.insert(0, str(Path(__file__).parent.parent / "download_dataset"))
from download_dataset.download_bts import END, OUT, START  # noqa: E402

LOCAL = OUT.parent / f"ontime_{START}_{END}.csv.gz"
if not LOCAL.exists():
    sys.exit(f"{LOCAL} not found: run download_bts.py first for {START}..{END}")

client = storage.Client()
bucket = client.lookup_bucket(BUCKET)
if bucket:
    print(f"exists  gs://{BUCKET}")
else:
    bucket = client.bucket(BUCKET)
    bucket.iam_configuration.uniform_bucket_level_access_enabled = True
    bucket.iam_configuration.public_access_prevention = "enforced"
    bucket = client.create_bucket(bucket, location=REGION)
    print(f"created gs://{BUCKET}")

blob = bucket.blob(f"datasets/{LOCAL.name}")
try:
    # if_generation_match=0: only create, never overwrite raw. crc32c: upload is checksum-verified.
    blob.upload_from_filename(LOCAL, if_generation_match=0, checksum="crc32c")
    print(f"uploaded gs://{BUCKET}/{blob.name}")
except PreconditionFailed:
    print(f"already there, left untouched: gs://{BUCKET}/{blob.name}")

blob.reload()
assert blob.size == LOCAL.stat().st_size, f"size mismatch: local {LOCAL.stat().st_size}, remote {blob.size}"
print(f"verified gs://{BUCKET}/{blob.name} ({blob.size / 1e6:.0f} MB)")
