#!/usr/bin/env python3
import json, subprocess, time, urllib.request
from hermes_secrets import read as _hs_read  # 2026-12-13 피클4: 비밀 단일 입구

healed = []
# Check gateway
r = subprocess.run(["systemctl", "--user", "is-active", "hermes-gateway.service"], capture_output=True, text=True, timeout=60)
if r.stdout.strip() != "active":
    subprocess.run(["systemctl", "--user", "restart", "hermes-gateway.service"], capture_output=True, timeout=60)
    healed.append("hermes-gateway")

# Check 8082 dashboard (261215-53: 단일 재시작 래퍼 경유)
try:
    urllib.request.urlopen("http://127.0.0.1:8082/", timeout=4)
except Exception:
    import os as _os
    _env = dict(_os.environ)
    _env["RESTART_WHO"] = "self_heal"
    _env["RESTART_REASON"] = "self_heal_8082_down"
    subprocess.run(
        ["/usr/bin/env", "bash", "/home/fred9303/.hermes/scripts/dashboard_restart.sh"],
        capture_output=True, env=_env,
     timeout=60)
    healed.append("hermes-dashboard-web")

if healed:
    try:
        req = urllib.request.Request("http://127.0.0.1:8090/events", data=json.dumps({
            "from": "hermes", "to": "pickle", "type": "notice",
            "title": "N100 자가복구 완료", "body": f"자동 재시작 복구: {', '.join(healed)}"
        }).encode(), headers={"Authorization": "Bearer " + _hs_read("factory_supervisor"), "Content-Type": "application/json"})
        urllib.request.urlopen(req, timeout=5)
    except Exception: pass
print(json.dumps({"ok": True, "healed": healed}))
