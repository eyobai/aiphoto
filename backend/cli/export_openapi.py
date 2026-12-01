"""Write the API description for the web app's typed client.

uv run python -m cli.export_openapi ../web/api/openapi.json
"""

import json
import sys
from pathlib import Path

from app.main import create_app

out = Path(sys.argv[1] if len(sys.argv) > 1 else "openapi.json")
out.parent.mkdir(parents=True, exist_ok=True)
out.write_text(json.dumps(create_app().openapi(), indent=2, ensure_ascii=False) + "\n")
print(out)
