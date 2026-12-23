#!/usr/bin/env python3
"""0-token Auxiliary Tools Core checker reading state/tools_registry.json."""
import importlib.util, json, pathlib, shutil, sys

H = pathlib.Path.home() / ".hermes"

def main() -> int:
    rp = H / "state/tools_registry.json"
    reg = json.loads(rp.read_text(encoding="utf-8"))
    installed = []
    missing = []
    for name, info in (reg.get("tools") or {}).items():
        bin_ok = bool(shutil.which(info.get("bin") or name))
        mod_ok = bool(importlib.util.find_spec(name.replace("-", "_")))
        if bin_ok or mod_ok:
            installed.append(name)
        else:
            missing.append(name)
    out = {
        "core": "tools_registry",
        "total": len(reg.get("tools") or {}),
        "installed_live": installed,
        "missing_live": missing,
    }
    print(json.dumps(out, ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
