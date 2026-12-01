"""Operations commands: retention cleanup and bucket CORS."""

import subprocess
import sys
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select

from app.core import storage
from app.models import Asset, AssetKind, AssetStatus, BatchItem, Job, JobType, User

pytestmark = pytest.mark.db


def make_asset(db, user: User, days_ago: int, kind=AssetKind.ORIGINAL) -> Asset:
    key = f"u/{user.id}/{kind.value}/{uuid.uuid4()}.jpg"
    storage.put_bytes(key, b"x", "image/jpeg")
    a = Asset(
        user_id=user.id, kind=kind, status=AssetStatus.READY, storage_key=key, content_type="image/jpeg",
        expires_at=datetime.now(UTC) - timedelta(days=days_ago) if kind == AssetKind.ORIGINAL else None,
    )  # fmt: skip
    db.add(a)
    db.commit()
    return a


def test_cleanup_deletes_expired_originals_only(db) -> None:
    storage.ensure_bucket()
    user = User()
    db.add(user)
    db.commit()
    expired, fresh, export = (
        make_asset(db, user, 1),
        make_asset(db, user, -5),
        make_asset(db, user, 99, AssetKind.EXPORT),
    )
    in_batch = make_asset(db, user, 2)
    job = Job(user_id=user.id, type=JobType.BATCH, input={}, idempotency_key="b")
    db.add(job)
    db.flush()
    db.add(BatchItem(job_id=job.id, position=0, input_asset_id=in_batch.id))
    db.commit()

    ids_before = {name: (a.id, a.storage_key) for name, a in
                  {"expired": expired, "fresh": fresh, "export": export, "in_batch": in_batch}.items()}  # fmt: skip
    out = subprocess.run(
        [sys.executable, "-m", "cli.cleanup"], capture_output=True, text=True, check=True
    ).stdout
    assert "deleted 1 expired photos; 1 kept as batch history" in out
    db.expire_all()
    ids = set(db.scalars(select(Asset.id)))
    (e_id, e_key), (f_id, f_key), (x_id, x_key), (b_id, b_key) = (
        ids_before[k] for k in ("expired", "fresh", "export", "in_batch")
    )
    assert e_id not in ids and {f_id, x_id, b_id} <= ids
    assert storage.head(e_key) is None and storage.head(b_key) is None
    assert storage.head(f_key) is not None and storage.head(x_key) is not None


def test_bucket_cors_allows_the_site() -> None:
    storage.ensure_bucket()
    client = storage.internal_client()
    try:
        storage.set_browser_cors(["https://photo.example.com"])
        rules = client.get_bucket_cors(Bucket="aiphoto")["CORSRules"]
        assert (
            rules[0]["AllowedOrigins"] == ["https://photo.example.com"]
            and "PUT" in rules[0]["AllowedMethods"]
        )
    finally:
        # The test bucket is shared with local development: do not leave it closed to the dev site.
        client.delete_bucket_cors(Bucket="aiphoto")
