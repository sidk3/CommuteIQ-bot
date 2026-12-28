"""Vercel FastAPI entrypoint. Local polling and dev HTTP use separate entrypoints."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent / "src"))

from commute.hosted import production_app  # noqa: E402

app = production_app()
