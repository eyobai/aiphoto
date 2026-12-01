"""Prepare the storage bucket: create it if missing and allow the website's origins (CORS).

    uv run python -m cli.setup_storage

Uses S3_* and CORS_ORIGINS from the environment. Safe to run again (e.g. after adding a domain).
"""

from app.core import storage
from app.core.config import get_settings

s = get_settings()
origins = [o.strip() for o in s.cors_origins.split(",") if o.strip()]
storage.ensure_bucket()
storage.set_browser_cors(origins)
print(f"bucket {s.s3_bucket!r} ready; browser access allowed from: {', '.join(origins)}")
