"""Write the OpenAPI schema to docs/openapi.json.

Run from the repository root:  python scripts/export_openapi.py
CI can run it with --check to fail when the committed file is out of date.
"""

import json
import os
import sys
from pathlib import Path

os.environ.setdefault("LEDGERLY_ENVIRONMENT", "test")

from ledgerly.main import create_app

TARGET = Path(__file__).resolve().parent.parent / "docs" / "openapi.json"


def main() -> int:
    schema = json.dumps(create_app().openapi(), indent=2, sort_keys=True) + "\n"
    if "--check" in sys.argv:
        if not TARGET.exists() or TARGET.read_text(encoding="utf-8") != schema:
            print(f"{TARGET} is out of date: run python scripts/export_openapi.py")
            return 1
        print("openapi.json is up to date")
        return 0
    TARGET.write_text(schema, encoding="utf-8")
    print(f"wrote {TARGET}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
