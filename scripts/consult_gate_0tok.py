#!/usr/bin/env python3
import os, sqlite3, pathlib, sys, json

H = pathlib.Path.home() / ".hermes"

def should_consult(topic: str, priority: str = "P2", return_count: int = 0, structural: bool = False) -> dict:
    if os.environ.get("ASTRA_AUTOGATE_V1", "1") == "0":
        return {"allow": False, "reason": "disabled_by_env"}
    if not (priority in ("P0", "P1") or return_count >= 2 or structural):
        return {"allow": False, "reason": "low_complexity_0tok_ok"}
    kg = H / "data/kg.db"
    if kg.exists() and topic:
        con = sqlite3.connect(str(kg), timeout=3)
        try:
            like = f"%{topic[:24]}%"
            hit = con.execute("SELECT id FROM hive_lessons WHERE pinned=1 AND (symptom LIKE ? OR fix LIKE ?) LIMIT 1", (like, like)).fetchone()
            if hit:
                return {"allow": False, "reason": f"kg_lesson_exists:{hit[0]}"}
        finally:
            con.close()
    return {"allow": True, "reason": "passed_0tok_gate"}

if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else ""
    print(json.dumps(should_consult(arg, priority="P1", structural=True), ensure_ascii=False))
