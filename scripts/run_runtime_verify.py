#!/usr/bin/env python3
"""runtime_verify wrapper: guarantees scripts/ and libs/ are on sys.path/PYTHONPATH before importing runtime_verify."""
import os
import sys
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
ROOT = SCRIPTS.parent
LIBS = ROOT / "libs"

# Always prepend ROOT, scripts/, and libs/ so `scripts.validation.*` imports resolve reliably.
for extra in [ROOT, SCRIPTS, LIBS]:
    _p = str(extra)
    if _p not in sys.path:
        sys.path.insert(0, _p)
    if _p not in os.environ.get("PYTHONPATH", ""):
        os.environ["PYTHONPATH"] = _p + os.pathsep + os.environ.get("PYTHONPATH", "")

os.environ.setdefault("HERMES_HOME", str(ROOT))

if __name__ == "__main__":
    import runtime_verify
    result = runtime_verify.main()
    if isinstance(result, dict):
        sys.exit(0 if result.get("total_errors", 0) == 0 else 1)
    sys.exit(result or 0)
