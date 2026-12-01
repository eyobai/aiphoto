"""Add the default credit packages if missing (prices are placeholders: change them with the admin API).

uv run python -m cli.seed_packages
"""

from app.core.db import get_session_factory
from app.services.payments import seed_packages

with get_session_factory()() as db:
    n = seed_packages(db, only_missing=True)
    db.commit()
print(f"{n} credit packages added")
