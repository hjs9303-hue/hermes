import os, subprocess, sys
D = os.path.expanduser("~/.hermes/services/runtime/dashboard")
js = open(D + "/invest_src/modules/34-chart-lwc.js", encoding="utf-8").read()
html = open(D + "/invest.html", encoding="utf-8").read()
checks = [
  ("drawSrOverlays", "function drawSrOverlays" in js and "drawSrOverlays" in html),
  ("overlay switch", "INV_OVERLAY_V1" in js and "INV_OVERLAY_V1" in html),
  ("overlays stored", "S.overlays = (d && d.overlays" in js),
  ("node syntax", subprocess.run(["node", "--check", D + "/invest_src/modules/34-chart-lwc.js"]).returncode == 0),
]
bad = [n for n, ok in checks if not ok]
print("VERDICT", "OK" if not bad else "FAIL", "pass=%d fail=%d" % (len(checks) - len(bad), len(bad)))
sys.exit(0 if not bad else 1)
