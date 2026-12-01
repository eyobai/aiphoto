"""Load the starter templates (backend/templates/seed/*.json) into the database. Safe to run repeatedly:
templates are matched by slug and updated in place.

    uv run python -m cli.seed_templates [DIR]
"""

import sys
from pathlib import Path

from app.core.db import get_session_factory
from app.services.templates import SEED_DIR, load_seed_files, upsert

directory = Path(sys.argv[1]) if len(sys.argv) > 1 else SEED_DIR
templates = load_seed_files(directory)
with get_session_factory()() as db:
    for t in templates:
        upsert(db, t)
    db.commit()
print(f"{len(templates)} templates loaded from {directory}")
