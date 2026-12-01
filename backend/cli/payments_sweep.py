"""Check pending payments with the provider and expire old ones. Run every 5 minutes from cron: it confirms
purchases of sellers who paid but closed the page before coming back.

    uv run python -m cli.payments_sweep
"""

from app.core.db import get_session_factory
from app.services.payments import sweep

with get_session_factory()() as db:
    counts = sweep(db)
print("checked:", counts or "nothing pending")
