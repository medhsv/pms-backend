"""
Exports the backend's OpenAPI schema to openapi.json, without needing a running
server (FastAPI generates it by introspecting routes at import time).

This is the backend half of the cross-repo contract sync: pms-frontend's
`npm run sync-types` fetches this same schema (from a running dev server, or
from this file) and generates matching TypeScript types, so a backend shape
change breaks the frontend's build instead of failing silently at runtime.

Usage: python scripts/export_openapi.py [output_path]
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from app.main import app  # noqa: E402

if __name__ == "__main__":
    output_path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent.parent / "openapi.json"
    output_path.write_text(json.dumps(app.openapi(), indent=2))
    print(f"Wrote {output_path}")
