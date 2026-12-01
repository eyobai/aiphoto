"""Load the starter templates (backend/templates/seed/*.json) into the database.

    uv run python -m cli.seed_templates [DIR]            # add new ones and update existing ones from the files
    uv run python -m cli.seed_templates --only-missing   # add new ones; leave templates already there alone

Production runs `--only-missing` on every start, so templates you changed with the admin API are not
overwritten by the files.
"""

import argparse
from pathlib import Path

from sqlalchemy import select

from app.core.db import get_session_factory
from app.models import Template
from app.services.templates import SEED_DIR, load_seed_files, upsert

ap = argparse.ArgumentParser()
ap.add_argument("dir", type=Path, nargs="?", default=SEED_DIR)
ap.add_argument("--only-missing", action="store_true")
args = ap.parse_args()

templates = load_seed_files(args.dir)
written = 0
with get_session_factory()() as db:
    existing = set(db.scalars(select(Template.slug)))
    for t in templates:
        if args.only_missing and t.slug in existing:
            continue
        upsert(db, t)
        written += 1
    db.commit()
print(f"{written} of {len(templates)} templates written from {args.dir}")
