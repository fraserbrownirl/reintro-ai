"""Test setup: the stage scripts import each other by module name.

Running the suite needs no novel text, no API key, no rendered media and no
44GB of `out/` — which is the point. A contributor can propose a rule change and
prove it here.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for path in (ROOT / "scripts", ROOT / "src"):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))
