"""Delete original photos past their retention date (30 days after upload). Run daily from cron.

    uv run python -m cli.cleanup [--dry-run]

The file is removed from storage. The database row goes too, unless a batch job still lists it (then the row is
kept as history, without the file). Exports, templates and brand logos have no expiry and are never touched.
"""

import argparse
from datetime import UTC, datetime

from sqlalchemy import exists, select

from app.core import storage
from app.core.db import get_session_factory
from app.models import Asset, BatchItem


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--limit", type=int, default=5000)
    args = ap.parse_args()
    now = datetime.now(UTC)
    deleted = kept = 0
    with get_session_factory()() as db:
        expired = db.scalars(
            select(Asset).where(Asset.expires_at.is_not(None), Asset.expires_at < now).limit(args.limit)
        ).all()
        for asset in expired:
            if args.dry_run:
                deleted += 1
                continue
            try:
                storage.delete(asset.storage_key)
            except Exception as e:  # noqa: BLE001 - keep going; try again tomorrow
                print(f"could not delete {asset.storage_key}: {e}")
                continue
            if db.scalar(select(exists().where(BatchItem.input_asset_id == asset.id))):
                asset.expires_at = None
                kept += 1
            else:
                db.delete(asset)
                deleted += 1
        db.commit()
    print(
        f"{'would delete' if args.dry_run else 'deleted'} {deleted} expired photos; {kept} kept as batch history"
    )


if __name__ == "__main__":
    main()
