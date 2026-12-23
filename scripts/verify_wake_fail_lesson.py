#!/usr/bin/env python3
import json, sqlite3, sys
d = json.load(open("/home/fred9303/.hermes/state/wake_fail_to_lesson.json", encoding="utf-8"))
con = sqlite3.connect("/home/fred9303/.hermes/data/kg.db")
row = con.execute("SELECT COUNT(*) FROM hive_lessons WHERE scope='wake_fail_candidate' AND archived=0").fetchone()[0]
con.close()
assert d.get("auto_core_edit") == 0 and d.get("delete") == 0, "보호 정책 위반"
assert d.get("active_candidates", 0) >= 2 and row == d.get("active_candidates"), (d.get("active_candidates"), row)
print("WAKE_LESSON_OK active_candidates=%d promoted_new=%s updated=%s" % (row, d.get("promoted_new"), d.get("updated")))
