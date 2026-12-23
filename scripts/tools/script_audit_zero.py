#!/usr/bin/env python3
"""0-token scripts/ inventory auditor (CORE-027)."""
import json, pathlib, sys
sdir = pathlib.Path.home() / ".hermes/scripts"
all_py = list(sdir.rglob("*.py"))
archived = [p for p in all_py if "_archive" in str(p) or "_deprecated" in str(p)]
active = [p for p in all_py if p not in archived]
root_py = [p for p in sdir.glob("*.py")]
print(json.dumps({"total_py": len(all_py), "active_py": len(active), "archived_py": len(archived), "root_py": len(root_py)}))
sys.exit(0)
