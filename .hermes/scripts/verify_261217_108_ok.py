#!/usr/bin/env python3
"""261217-108 검증: 교번앱 하드코딩 역·장소 값 제거 확인."""
import subprocess, sys

D = "/home/fred9303/.hermes/services/runtime/dashboard"
h = open(D + "/shift.html", encoding="utf-8", errors="ignore").read()
checks = []
checks.append(("양산방향 0", h.count("양산방향") == 0))
checks.append(("MEAL_TIMES 0", h.count("MEAL_TIMES") == 0))
checks.append(("WX_LAT 0", h.count("WX_LAT") == 0))
checks.append(("STN_LABEL 있음", "STN_LABEL" in h))
checks.append(("PLACE_CFG 있음", "PLACE_CFG" in h))
checks.append(("placeCfgCard 있음", "placeCfgCard" in h))
r = subprocess.run(["curl", "-s", "-o", "/dev/null", "-w", "%{http_code}",
                    "http://127.0.0.1:8082/shift-app"], capture_output=True, text=True)
checks.append(("shift-app 200", r.stdout.strip() == "200"))
bad = [n for n, ok in checks if not ok]
for n, ok in checks:
    print(("PASS " if ok else "FAIL ") + n)
if bad:
    print("실패:", bad); sys.exit(1)
print("OK 261217-108 교번앱 하드코딩 제거 확인")
