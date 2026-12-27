"""نجسني (NAJASNI) launcher.

Run from source with:
    python main.py
    pythonw main.py --minimized
"""

from __future__ import annotations

import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from spidy.app import run  # noqa: E402  (path bootstrap must happen first)


if __name__ == "__main__":
    raise SystemExit(run())
