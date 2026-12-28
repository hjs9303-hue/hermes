#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""homev2_scenarios_pw.py — 실화면 10시나리오(목 JSON 주입) 자동 검증 (읽기 전용·파일 쓰기 0)."""
import json, os, sys, urllib.request
from datetime import datetime, timedelta, timezone

REAL = "/home/fred9303/.local/lib/python3.14/site-packages"
if os.path.isdir(REAL) and REAL not in sys.path:
    sys.path.append(REAL)
if not os.environ.get("PLAYWRIGHT_BROWSERS_PATH") and os.path.isdir("/home/fred9303/.cache/ms-playwright"):
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = "/home/fred9303/.cache/ms-playwright"
from playwright.sync_api import sync_playwright

KST = timezone(timedelta(hours=9))
URL = "http://127.0.0.1:8082/home-v2/"
OUT = sys.argv[1] if len(sys.argv) > 1 else "/tmp/homev2_scen"
os.makedirs(OUT, exist_ok=True)


def api(path):
    with urllib.request.urlopen("http://127.0.0.1:8082" + path, timeout=5) as r:
        return json.loads(r.read().decode("utf-8"))


BASE_OPS = api("/homev2_ops_summary.json")
BASE_QS = api("/api/queue-stats")
BASE_HEALTH = api("/api/health-summary")
NOW = datetime.now(KST)
nowmin = NOW.hour * 60 + NOW.minute
today = NOW.date().isoformat()
yday = (NOW.date() - timedelta(days=1)).isoformat()
ymd = lambda m: "%02d:%02d" % ((m // 60) % 24, m % 60)


def ent(date, t, badge, start=None, end=None, **kw):
    d = {"date": date, "dow": "화", "type": t, "badge": badge, "type_label": badge,
         "start": start, "end": end, "leave_home": None, "src": "pattern"}
    d.update(kw)
    return d


def snap(days, generated_at=None, source_ok=True, enabled=True):
    return {
        "schema": "homev2.shift_brief.v1", "flag": "HOMEV2_SHIFT_BRIEF_V1", "enabled": enabled,
        "generated_at": generated_at or NOW.isoformat(timespec="seconds"),
        "source_ok": source_ok, "source_error": "" if source_ok else "교번 자료를 읽지 못했어요",
        "stale_after_hours": 24, "days": days, "anchor_date": today,
        "prev": days.get(yday), "today": days.get(today), "next_work": None
    }


def hm(minutes):
    minutes = max(1, min(1439, minutes))
    return "%02d:%02d" % (minutes // 60, minutes % 60)


cases = []

# 01 출근 전
cases.append({"id": "01_before_work", "expect": "before_work",
              "shift": snap({today: ent(today, "day", "주1", hm(nowmin + 120), hm(min(1439, nowmin + 600)), leave_home=hm(nowmin + 60))})})
# 02 근무 중
cases.append({"id": "02_working", "expect": "working",
              "shift": snap({today: ent(today, "day", "주1", hm(max(1, nowmin - 60)), hm(nowmin + 120))})})
# 03 야간 직후 비번
cases.append({"id": "03_post_night", "expect": "post_night_rest",
              "shift": snap({yday: ent(yday, "night", "야간", "19:00", hm(max(1, nowmin - 5))),
                             today: ent(today, "rest", "비번", None, hm(max(1, nowmin - 5)))})})
# 04 퇴근 후
cases.append({"id": "04_after_work", "expect": "after_work",
              "shift": snap({today: ent(today, "day", "주1", "00:00", hm(max(2, nowmin - 5)))})})
# 05 온전한 휴무
cases.append({"id": "05_off", "expect": "off",
              "shift": snap({yday: ent(yday, "rest", "비번"), today: ent(today, "off", "휴1")})})
# 06 미확인 (자료 오류)
cases.append({"id": "06_unknown_source", "expect": "unknown", "shift": snap({}, source_ok=False)})
# 07 교환 발생 (원래 휴무 → user_ov 야간)
cases.append({"id": "07_exchange_night", "expect": "before_work",
              "shift": snap({yday: ent(yday, "rest", "비번"), today: ent(today, "night", "야간", "20:59", "08:28", src="user_ov")})})
# 08 오래된 자료 (30시간 전)
old = (NOW - timedelta(hours=30)).isoformat(timespec="seconds")
cases.append({"id": "08_stale_30h", "expect": "unknown",
              "shift": snap({today: ent(today, "off", "휴1")}, generated_at=old)})
# 09 결정 필요 0건
cases.append({"id": "09_decision_0", "expect": "off", "decision": 0,
              "shift": snap({yday: ent(yday, "rest", "비번"), today: ent(today, "off", "휴1")})})
# 10 결정 필요 3건
cases.append({"id": "10_decision_3", "expect": "off", "decision": 3,
              "shift": snap({yday: ent(yday, "rest", "비번"), today: ent(today, "off", "휴1")})})

results = []

with sync_playwright() as p:
    b = p.chromium.launch()
    for c in cases:
        ctx = b.new_context(viewport={"width": 390, "height": 844})
        page = ctx.new_page()
        errs = []
        page.on("pageerror", lambda e: errs.append(str(e)))
        page.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
        page.route("**/homev2_shift_brief.json", lambda route, req=None, c=c: route.fulfill(status=200, content_type="application/json", body=json.dumps(c["shift"], ensure_ascii=False)))
        if "decision" in c:
            ops = json.loads(json.dumps(BASE_OPS))
            qs = json.loads(json.dumps(BASE_QS))
            dec = c["decision"]
            ops["actual"]["decision"] = dec
            qs["tickets"]["decision"] = dec
            qs["tickets"]["decision_delta"] = (1 if dec == 3 else 0)
            if dec == 0:
                qs["tickets"]["decision_yesterday"] = 0
            else:
                qs["tickets"]["decision_yesterday"] = 2
            page.route("**/homev2_ops_summary.json", lambda route, req=None, ops=ops: route.fulfill(status=200, content_type="application/json", body=json.dumps(ops, ensure_ascii=False)))
            page.route("**/api/queue-stats", lambda route, req=None, qs=qs: route.fulfill(status=200, content_type="application/json", body=json.dumps(qs, ensure_ascii=False)))
        page.goto(URL, wait_until="networkidle", timeout=30000)
        page.wait_for_timeout(900)
        got = page.evaluate("""() => {
            const q=s=>document.querySelector(s); const t=s=>q(s)?q(s).textContent.trim():null;
            return {
              state:q('#hv-hero')?q('#hv-hero').getAttribute('data-state'):null,
              label:t('#hv-state-label'), title:t('#hv-hero-h'), body:t('#hv-hero-body'), win:t('#hv-hero-win'),
              delta:t('#hv-delta'), deltaCls:q('#hv-delta')?q('#hv-delta').className:null,
              cont:Array.from(document.querySelectorAll('#continue-grid a')).map(a=>a.getAttribute('data-app')),
              decision:t('#ops-decision'), decisionZero:q('#ops-decision')?q('#ops-decision').classList.contains('is-zero'):null,
              decisionK:t('#ops-decision-k'), alertHidden:q('#hv2-alert')?q('#hv2-alert').hidden:null,
              chip:q('#hv-hero-h .hv-chip')?q('#hv-hero-h .hv-chip').textContent:null
            };
        }""")
        ok = got["state"] == c["expect"] and not errs
        if c.get("decision") is not None:
            if c["decision"] == 0:
                ok = ok and got["decision"] == "0" and got["decisionZero"] is True and got["decisionK"] == "결정 필요 없음"
            else:
                ok = ok and got["decision"] == "3" and got["decisionZero"] is False
        if c["id"] == "06_unknown_source":
            ok = ok and got["label"] == "미확인" and "휴무" not in (got["title"] or "")
        if c["id"] == "07_exchange_night":
            ok = ok and "20:59 출근" in (got["win"] or "")
        results.append({"id": c["id"], "expect": c["expect"], "pass": bool(ok), "got": got, "errors": errs})
        print(("PASS" if ok else "FAIL"), c["id"], "| state", got["state"], "| label", got["label"], "| cont", ",".join(got["cont"][:2]),
              "| delta:", (got["delta"] or "")[:60], "| decision:", got["decision"], got["decisionK"])
        ctx.close()

    # 11 정상 서버 → 경고 숨김 / 12 이상 서버 → 1줄 경고
    for cid, health, expect_hidden in (
        ("11_health_normal_hidden", {**BASE_HEALTH, "status": "ok", "failed_units": 0, "failed_unit_names": [], "docker_failed": 0, "failed_tickets": 0}, True),
        ("12_health_err_shown", {**BASE_HEALTH, "status": "err", "failed_units": 1, "failed_unit_names": ["timer-hub-core038-1h.service"]}, False),
    ):
        ctx = b.new_context(viewport={"width": 390, "height": 844})
        page = ctx.new_page()
        page.route("**/api/health-summary", lambda route, req=None, health=health: route.fulfill(status=200, content_type="application/json", body=json.dumps(health, ensure_ascii=False)))
        page.goto(URL, wait_until="networkidle", timeout=30000)
        page.wait_for_timeout(800)
        got = page.evaluate("""() => { const a=document.getElementById('hv2-alert'); return {hidden:a.hidden, text:a.textContent.trim()}; }""")
        ok = got["hidden"] is expect_hidden
        results.append({"id": cid, "pass": bool(ok), "got": got})
        print(("PASS" if ok else "FAIL"), cid, "| hidden", got["hidden"], "|", got["text"][:90])
        ctx.close()

    # 13 반복 피로 방지: 첫 로드는 강조, 같은 날 다시 열면 강조 안 함 (localStorage 이력)
    ctx = b.new_context(viewport={"width": 390, "height": 844})
    page = ctx.new_page()
    page.goto(URL, wait_until="networkidle", timeout=30000)
    page.wait_for_timeout(700)
    first = page.evaluate("() => ({chip: document.querySelector('#hv-hero-h .hv-chip').textContent, title: document.querySelector('#hv-hero-h').textContent, cls: document.querySelector('#hv-hero-h .hv-chip').className})")
    page.reload(wait_until="networkidle")
    page.wait_for_timeout(700)
    second = page.evaluate("() => ({chip: document.querySelector('#hv-hero-h .hv-chip').textContent, title: document.querySelector('#hv-hero-h').textContent, cls: document.querySelector('#hv-hero-h .hv-chip').className, hist: localStorage.getItem('hv2_cue_hist_v1'), seen: localStorage.getItem('hv2_cue_seen_v1')})")
    ok = ("오늘의 한 장" in (first.get("chip") or "")) and ("오늘 이미 본 안내" in (second.get("chip") or ""))
    results.append({"id": "13_fatigue_once_per_day", "pass": bool(ok), "first": first, "second": second})
    print(("PASS" if ok else "FAIL"), "13_fatigue_once_per_day", "|", first.get("chip"), "→", second.get("chip"))
    ctx.close()
    b.close()

passed = [r for r in results if r["pass"]]
print("\nUI_SCENARIOS total=%d pass=%d fail=%d" % (len(results), len(passed), len(results) - len(passed)))
json.dump(results, open(f"{OUT}/scenarios_result.json", "w"), ensure_ascii=False, indent=1)
if len(passed) != len(results):
    sys.exit(1)
