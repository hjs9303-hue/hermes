#!/usr/bin/env python3
"""261217-9921 검증 — 전후 실측 체감 통계 + 닫은 프로젝트 패치노트 타임라인이 실제로 살아 있는지.

실제 산출물을 직접 읽고, 화면이 200 으로 뜨고, 갱신 주기가 걸려 있는지까지 본다.
통과하면 0, 하나라도 어긋나면 1.
"""
import json
import os
import subprocess
import sys
import urllib.request

D = "/home/fred9303/.hermes/services/runtime/dashboard"
SCRIPTS = "/home/fred9303/.hermes/scripts"
fails = []
oks = []


def ok(msg):
    oks.append(msg)


def bad(msg):
    fails.append(msg)


# 1) 전후 통계 JSON — 값이 실제로 들어 있는가
p = os.path.join(D, "before_after_data.json")
if not os.path.exists(p):
    bad("before_after_data.json 없음")
else:
    try:
        d = json.load(open(p, encoding="utf-8"))
        if not d.get("ok"):
            bad("before_after_data.json ok=false")
        cards = d.get("cards") or []
        keys = {c.get("key") for c in cards}
        need = {"files", "load"}
        if need <= keys and len(cards) >= 5:
            ok("전후 카드 %d장 (keys=%s)" % (len(cards), ",".join(sorted(k for k in keys if k))))
        else:
            bad("전후 카드 부족: %d장 keys=%s" % (len(cards), sorted(keys)))
        if d.get("graph") and d.get("series"):
            ok("기준vs지금 그래프/시계열 있음")
        else:
            bad("graph/series 비어 있음")
        if d.get("updated_at"):
            ok("갱신시각 %s" % d["updated_at"])
    except Exception as e:
        bad("before_after_data.json 파싱 실패: %s" % e)

# 2) 누적 이력(5분 표본) — 쌓이고 있는가
h = "/home/fred9303/.hermes/state/before_after_history.json"
if os.path.exists(h):
    try:
        hd = json.load(open(h, encoding="utf-8"))
        days = len(hd.get("days") or {})
        recent = len(hd.get("recent") or [])
        hours = len(hd.get("hours") or {})
        if days >= 1 and (recent > 0 or hours > 0):
            ok("누적 이력 일별 %d · 시간별 %d · 최근표본 %d" % (days, hours, recent))
        else:
            bad("누적 이력 부족: days=%d hours=%d recent=%d" % (days, hours, recent))
    except Exception as e:
        bad("이력 파싱 실패: %s" % e)
else:
    bad("before_after_history.json 없음")

# 3) 패치노트 타임라인 JSON
tp = os.path.join(D, "patchnote_timeline.json")
if not os.path.exists(tp):
    bad("patchnote_timeline.json 없음")
else:
    try:
        t = json.load(open(tp, encoding="utf-8"))
        ents = t.get("entries") or []
        if len(ents) >= 3:
            ok("타임라인 %d장" % len(ents))
        else:
            bad("타임라인 항목 부족: %d" % len(ents))
    except Exception as e:
        bad("patchnote_timeline.json 파싱 실패: %s" % e)

# 4) 화면 HTML 에 실제 구역이 박혀 있는가
for name, needles in (
    ("bottleneck.html", ["before_after", "전후"]),
    ("patchnote.html", ["timeline", "타임라인"]),
):
    fp = os.path.join(D, name)
    if not os.path.exists(fp):
        bad("%s 없음" % name)
        continue
    src = open(fp, encoding="utf-8", errors="ignore").read()
    missing = [n for n in needles if n not in src]
    if missing:
        bad("%s 에 %s 없음" % (name, missing))
    else:
        ok("%s 구역 있음" % name)

# 5) 화면이 실제로 200 으로 뜨는가
for path in ("/bottleneck.html", "/patchnote.html"):
    try:
        r = urllib.request.urlopen("http://127.0.0.1:8082" + path, timeout=10)
        if r.status == 200:
            ok("HTTP 200 %s" % path)
        else:
            bad("HTTP %s %s" % (r.status, path))
    except Exception as e:
        bad("HTTP 실패 %s: %s" % (path, e))

# 6) 화면이 실제로 쓰는 경로가 살아 있는가
#    bottleneck.html 은 정적 JSON(before_after_data.json)을 직접 읽고,
#    열 때 /api/bottleneck-board 를 한 번 불러 뒤에서 갱신을 재촉한다(BA_TTL_NUDGE).
for path in ("/before_after_data.json", "/patchnote_timeline.json"):
    try:
        r = urllib.request.urlopen("http://127.0.0.1:8082" + path, timeout=10)
        if r.status == 200:
            body = json.loads(r.read().decode("utf-8"))
            ok("정적 %s 200 (키 %s)" % (path, ",".join(list(body)[:4])))
        else:
            bad("HTTP %s %s" % (r.status, path))
    except Exception as e:
        bad("정적 JSON 실패 %s: %s" % (path, e))

try:
    r = urllib.request.urlopen("http://127.0.0.1:8082/api/bottleneck-board", timeout=15)
    body = json.loads(r.read().decode("utf-8"))
    if r.status == 200 and body.get("ok") and body.get("cards"):
        ok("API /api/bottleneck-board 카드 %d장 (갱신 재촉 경로)" % len(body["cards"]))
    else:
        bad("API /api/bottleneck-board 응답 이상")
except Exception as e:
    bad("API /api/bottleneck-board 실패: %s" % e)

# 7) 갱신 주기가 걸려 있는가 — 타이머를 새로 만들지 않고 hq_check_all CHECKS 에 얹었다
hc = os.path.join(SCRIPTS, "hq_check_all.py")
if os.path.exists(hc):
    src = open(hc, encoding="utf-8", errors="ignore").read()
    if "전후통계" in src or "before_after" in src:
        ok("갱신 주기 등록됨(hq_check_all CHECKS)")
    else:
        bad("갱신 주기 미등록 — 데이터가 다시 멈춘다")
else:
    bad("hq_check_all.py 없음")

print("== OK ==")
for m in oks:
    print("  +", m)
if fails:
    print("== FAIL ==")
    for m in fails:
        print("  -", m)
    print("VERDICT FAIL %d/%d" % (len(fails), len(fails) + len(oks)))
    sys.exit(1)
print("VERDICT OK %d checks" % len(oks))
