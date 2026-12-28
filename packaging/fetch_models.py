"""
Fetch the models Typen ships with into resources/models, each file checked against its
pinned SHA-256 (typen.ai.model_catalog). Already-present, verified files are not downloaded
again, so local rebuilds and cached CI runs stay offline.

    python packaging/fetch_models.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from typen.ai.model_catalog import BUNDLED_MODEL_IDS  # noqa: E402
from typen.ai.model_store import ModelStore  # noqa: E402

ATTEMPTS = 4


def main() -> int:
    store = ModelStore(ROOT / "resources" / "models")
    for model_id in BUNDLED_MODEL_IDS:
        for attempt in range(1, ATTEMPTS + 1):
            state = store.install(model_id, background=False)
            if state.state == "installed":
                print(f"bundled model ready: {model_id}")
                break
            print(f"{model_id}: attempt {attempt} failed ({state.error})", file=sys.stderr)
            time.sleep(5 * attempt)
        else:
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
