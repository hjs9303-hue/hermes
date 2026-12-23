#!/usr/bin/env python3
"""0-token Master Core Health Summary reading state/zero_core.json and all linked SSOT tables."""
import json, pathlib, sqlite3, sys

H = pathlib.Path.home() / ".hermes"

def main() -> int:
    zc = json.loads((H / "state/zero_core.json").read_text(encoding="utf-8"))
    pillars = zc.get("pillars") or {}
    pillar_ok = {}
    for k, rel in pillars.items():
        p = H / rel
        ok = False
        if p.exists():
            try:
                json.loads(p.read_text(encoding="utf-8"))
                ok = True
            except Exception:
                ok = False
        pillar_ok[k] = ok

    reg = json.loads((H / "state/scan_registry.json").read_text(encoding="utf-8"))
    scanner_cnt = len(reg.get("scanners", []) if isinstance(reg, dict) else reg)

    treg = json.loads((H / "state/tools_registry.json").read_text(encoding="utf-8"))
    tools_cnt = len(treg.get("tools") or {})

    lcfg = json.loads((H / "state/llm_router.json").read_text(encoding="utf-8"))
    llm_enabled = [k for k, v in (lcfg.get("providers") or {}).items() if isinstance(v, dict) and v.get("enabled")]
    llm_disabled = [k for k, v in (lcfg.get("providers") or {}).items() if isinstance(v, dict) and not v.get("enabled")]

    zr_dir = H / (zc.get("zero_routines_dir") or "scripts/zr_modules")
    zr_mods = sorted(p.name for p in zr_dir.glob("*.py")) if zr_dir.exists() else []

    kg_lessons = 0
    kgp = H / (zc.get("hivemind_db") or "data/kg.db")
    if kgp.exists():
        try:
            con = sqlite3.connect(str(kgp), timeout=5)
            kg_lessons = con.execute("SELECT COUNT(*) FROM hive_lessons").fetchone()[0]
            con.close()
        except Exception:
            pass

    out = {
        "core": "zero_core",
        "all_pillars_ok": all(pillar_ok.values()),
        "pillars": pillar_ok,
        "scanners_registered": scanner_cnt,
        "tools_registered": tools_cnt,
        "llm_enabled": llm_enabled,
        "llm_disabled": llm_disabled,
        "zr_modules": zr_mods,
        "hivemind_lessons": kg_lessons,
    }
    print(json.dumps(out, ensure_ascii=False))
    return 0 if all(pillar_ok.values()) else 1

if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_core', 1, True)
    sys.exit(main())
