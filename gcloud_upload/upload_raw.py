"""Create the team's GCS bucket and upload the unified BTS CSV to its datasets/ folder.

Usage: python upload_raw.py
Needs the gcloud CLI, logged in (gcloud auth login) with the project set (gcloud config set project ...).
Re-run safe: an existing bucket is kept and an existing raw object is never overwritten.
"""
import shutil
import subprocess
from pathlib import Path

BUCKET = "group-2-flight-airline-ops"
REGION = "us-central1"
LOCAL = Path(__file__).parent.parent / "download_dataset" / "data" / "ontime_2024-01_2026-09.csv.gz"
DEST = f"gs://{BUCKET}/datasets/{LOCAL.name}"
GCLOUD = shutil.which("gcloud")  # finds gcloud.cmd on Windows


def gcloud(*args, check=True):
    return subprocess.run([GCLOUD, "storage", *args], check=check, capture_output=True, text=True)


if gcloud("buckets", "describe", f"gs://{BUCKET}", check=False).returncode == 0:
    print(f"exists  gs://{BUCKET}")
else:
    gcloud("buckets", "create", f"gs://{BUCKET}", f"--location={REGION}",
           "--uniform-bucket-level-access", "--public-access-prevention")
    print(f"created gs://{BUCKET}")

# --no-clobber keeps raw untouched; gcloud verifies the checksum of every upload.
subprocess.run([GCLOUD, "storage", "cp", "--no-clobber", str(LOCAL), DEST], check=True)

remote_size = int(gcloud("objects", "describe", DEST, "--format=value(size)").stdout)
local_size = LOCAL.stat().st_size
assert remote_size == local_size, f"size mismatch: local {local_size}, remote {remote_size}"
print(f"verified {DEST} ({remote_size / 1e6:.0f} MB)")
