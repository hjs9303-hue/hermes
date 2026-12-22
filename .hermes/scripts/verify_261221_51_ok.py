#!/usr/bin/env python3
"""verify_261221_51_ok.py — 261221-51 차선 지표 모듈 자가검증 (임시 큐로 실제 계산)."""
import json
import os
import sys
import tempfile

S = os.path.expanduser("~/.hermes/scripts")
sys.path.insert(0, S)
import lane_metrics as lm  # noqa: E402

fails = []

# 1) 모듈·드롭인 존재
for p in (os.path.join(S, "lane_metrics.py"),
          os.path.expanduser("~/.config/systemd/user/hermes-reconcile.service.d/20-lane-metrics.conf")):
    if not os.path.exists(p):
        fails.append("없음: " + p)

# 2) 임시 큐로 계산 — 대기 3(긴급 1, 일반 2) · 완료 2(긴급 1, 일반 1)
with tempfile.TemporaryDirectory() as d:
    os.makedirs(os.path.join(d, "대기"))
    os.makedirs(os.path.join(d, "완료", "x"))
    def w(path, prio, completed=None):
        t = "---\nprio: \"%d\"\ntitle: \"t\"\n" % prio
        if completed:
            t += 'completed_at: "%s"\n' % completed
        t += "---\nbody\n"
        open(path, "w", encoding="utf-8").write(t)
    w(os.path.join(d, "대기", "a.md"), 0)
    w(os.path.join(d, "대기", "b.md"), 2)
    w(os.path.join(d, "대기", "c.md"), 5)
    import time
    now = time.strftime("%Y-%m-%dT%H:%M:%S")
    w(os.path.join(d, "완료", "x", "d.md"), 1, now)
    w(os.path.join(d, "완료", "x", "e.md"), 3, now)
    r = lm.collect(d)
    if r["lanes"]["urgent"]["wait"] != 1 or r["lanes"]["normal"]["wait"] != 2:
        fails.append("대기 집계 틀림: %r" % r["lanes"])
    if r["lanes"]["urgent"]["done_24h"] != 1 or r["lanes"]["normal"]["done_24h"] != 1:
        fails.append("완료 집계 틀림: %r" % r["lanes"])
    if r["wait_total"] != 3 or r["done_24h_total"] != 2:
        fails.append("합계 틀림")

# 3) 실제 상태 파일 존재 + lanes 두 칸
st = os.path.expanduser("~/.hermes/state/lane_metrics.json")
if not os.path.exists(st):
    fails.append("상태 파일 없음: " + st)
else:
    j = json.load(open(st, encoding="utf-8"))
    if "lanes" not in j or "urgent" not in j["lanes"] or "normal" not in j["lanes"]:
        fails.append("상태 파일 형식 틀림")

# 4) 기존 부하 게이트와 겹치지 않음 — lane_metrics 는 파일 이동/배정 코드 없음
src = open(os.path.join(S, "lane_metrics.py"), encoding="utf-8").read()
for bad in ("shutil.move", "os.rename", "queue_board", "systemctl"):
    if bad in src:
        fails.append("읽기전용 위반 의심: " + bad)

if fails:
    print("VERDICT FAIL:", "; ".join(fails))
    raise SystemExit(1)
print("VERDICT OK — 대기(긴급1/일반2) · 완료24h(긴급1/일반1) 계산 일치, 상태파일·드롭인 존재")
