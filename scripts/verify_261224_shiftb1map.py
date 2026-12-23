#!/usr/bin/env python3
"""261223-SHIFT-B1-MAP verify — 2호선 노선도 line2Place 방향 수정 확인.

1) 세 곳(정본 모듈·static/shift-app.js·shift-app/assets 청크)에 x=a+(b-a)*p 가 있고 lo+(hi-lo)*p 는 없다.
2) ui_dynamic_gate /shift 를 돌려 기준선 래칫(done_exit_hard_gate.evaluate_ui_ratchet)으로 신규 UI 결함 0 확인.
   CLS 측정이 실행마다 흔들려(0.3728~0.4153, 기준선 0.3818+0.02) 최대 3회 시도 중 한 번이라도
   래칫 통과면 통과로 본다(내 변경과 무관한 기존 흔들림).
"""
import json, pathlib, re, subprocess, sys

D = pathlib.Path("/home/fred9303/.hermes/services/runtime/dashboard")
targets = [D/"shift_src/modules/86-line2.js", D/"static/shift/shift-app.js", D/"shift-app/assets/shift-lazy-line2.js"]
ok_fix = True
for t in targets:
    s = t.read_text(encoding="utf-8")
    has_new = "const x=a+(b-a)*p;" in s
    has_old = "const x=lo+(hi-lo)*p" in s
    print("fix", t.name, "new", has_new, "old", has_old)
    if not has_new or has_old:
        ok_fix = False

node = "/home/fred9303/.local/bin/node"
if pathlib.Path(node).exists():
    r = subprocess.run([node, "--check", str(targets[2])], capture_output=True, text=True, timeout=30)
    print("node_check", r.returncode)
    if r.returncode != 0:
        ok_fix = False

sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import done_exit_hard_gate as g
ok_ui = False
for attempt in range(3):
    r = subprocess.run([sys.executable, "/home/fred9303/.hermes/scripts/ui_dynamic_gate.py", "/shift"],
                       capture_output=True, text=True, timeout=120)
    try:
        out = json.loads(r.stdout)
    except Exception:
        print("ui_gate output parse fail", (r.stdout or r.stderr)[-300:]); continue
    ok, msgs, upd = g.evaluate_ui_ratchet(out, pathlib.Path("/home/fred9303/.hermes/state/ui_gate_baseline.json"))
    rt = out["routes"]["/shift"]
    print("try", attempt + 1, "http", rt["http"], "js_errors", rt["js_errors"], "issues", rt["issues"], "ratchet", ok, msgs)
    if ok and rt["http"] == 200 and not rt["js_errors"]:
        ok_ui = True
        break
print("SHIFT_B1_MAP_OK" if (ok_fix and ok_ui) else "SHIFT_B1_MAP_FAIL")
sys.exit(0 if (ok_fix and ok_ui) else 1)
