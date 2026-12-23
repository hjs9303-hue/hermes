#!/usr/bin/env python3
"""runner_cycle.py -- compatibility wrapper delegating to evolution_loop.py."""
import subprocess, sys
from pathlib import Path

import os
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes")).expanduser().resolve()
EVO = HERMES_HOME / "scripts" / "evolution_loop.py"

if __name__ == "__main__":
    cmd = [sys.executable, str(EVO)] + sys.argv[1:]
    sys.exit(subprocess.run(cmd, timeout=60).returncode)
