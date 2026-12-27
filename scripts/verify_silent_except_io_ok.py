import json, sys
p = "/home/fred9303/.hermes/state/scan_meta_alerts.json"
try:
    d = json.load(open(p))
except Exception as e:
    print("READ_FAIL", e); sys.exit(1)
bad = [a for a in d.get("alerts", []) if "silent_except_io" in str(a.get("kind", ""))]
print("OK no silent_except_io alert" if not bad else "ALERT present: %d" % len(bad))
sys.exit(0 if not bad else 1)
