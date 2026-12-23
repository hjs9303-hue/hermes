#!/usr/bin/env python3
import json, subprocess
js = "/home/fred9303/.hermes/services/runtime/dashboard/static/shared/common_ui_v2.js"
s = open(js, encoding="utf-8").read()
assert s.count("/api/layout/get") == 0, "path alias still referenced"
assert "global.fetch('/api/layout'" in s
codes = {}
for p in ["/api/layout", "/music.html", "/collab.html", "/study-app", "/invest.html"]:
    r = subprocess.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}", "--max-time", "6", "http://127.0.0.1:8082" + p], capture_output=True, text=True)
    codes[p] = r.stdout.strip()
assert all(v == "200" for v in codes.values()), codes
defects = json.load(open("/home/fred9303/.hermes/logs/meta_loop_qa/latest.json", encoding="utf-8")).get("confirmed_defects")
assert defects == 0, defects
print("PROP869_OK get_refs=0 layout_http=200 apps=5/5 meta_defects=%s" % defects)
