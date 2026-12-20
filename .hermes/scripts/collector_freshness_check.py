#!/usr/bin/env python3
"""수집 길 신선도 점검 (2026-12-13 muse2).

뉴스·시세·건강·공부·음악 수집이 오래됐는데 최신처럼 보이거나,
실패해도 아무도 모르는 상태를 30분마다 찾아 알린다.
같은 문제는 정해진 시간 안에는 다시 알리지 않는다.
"""
import json, os, sqlite3, subprocess, sys, time, urllib.request
from datetime import datetime, date, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

H = Path.home()
KST = ZoneInfo("Asia/Seoul")
NOW = datetime.now(KST)
DATA = H / ".hermes/services/runtime/dashboard/data"
STATE = H / ".hermes/logs/collector_freshness_state.json"
STATUS = H / ".hermes/logs/collector_freshness.json"
issues = []  # (key, dedupe_hours, message)

def add(key, hours, msg):
    issues.append((key, hours, msg))

def age_hours(ts):
    if isinstance(ts, (int, float)):
        return (time.time() - ts) / 3600
    try:
        d = datetime.fromisoformat(str(ts).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=KST)
        return (NOW - d.astimezone(KST)).total_seconds() / 3600
    except Exception:
        return None

def read_json(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return None

# --- 뉴스: 구글 수집 로그 + 가공 실패 ---
log = H / ".hermes/logs/google_news_collector.log"
if not log.exists() or age_hours(log.stat().st_mtime) > 2.5:
    add("news_google_stale", 6, "뉴스 수집이 두 시간 넘게 안 돌았어요.")
else:
    tail = log.read_text(encoding="utf-8", errors="ignore").splitlines()[-5:]
    if any("FAIL:" in x or "all queries failed" in x for x in tail):
        add("news_google_fail", 6, "뉴스 수집 검색이 전부 실패했어요.")
try:
    out = subprocess.run(
        ["journalctl", "--user", "-u", "hermes-news-consumer.service",
         "--since", "-20min", "--no-pager"],
        capture_output=True, text=True, timeout=30).stdout
    failed = out.count("Extraction failed")
    saved = out.count("Event Saved")
    if failed >= 5 and failed > saved * 2:
        add("news_consumer_fail", 6,
            "뉴스는 들어오는데 가공이 계속 실패하고 있어요. 최근 20분 실패 %d건, 성공 %d건이에요." % (failed, saved))
except Exception:
    pass

# --- 시세: 관심종목·판단 파일·가격 저장소 ---
wl = read_json(DATA / "watchlist_snapshot.json") or {}
if age_hours(wl.get("generated_at")) is None or age_hours(wl.get("generated_at")) > 2:
    add("price_watchlist_stale", 6, "관심종목 시세 파일이 두 시간 넘게 안 새로워졌어요.")
if wl.get("errors"):
    add("price_watchlist_errors", 6, "관심종목 시세 수집에 오류가 적혀 있어요: %s" % str(wl["errors"])[:120])
for s in wl.get("symbols", []):
    sym = s.get("symbol")
    dec = read_json(H / (".hermes/charts/%s_investment_decision.json" % sym)) or {}
    a = age_hours(dec.get("generated_at"))
    if a is None or a > 5:
        add("price_decision_stale_%s" % sym, 6,
            "%s 판단 파일이 다섯 시간 넘게 안 새로워졌어요." % sym)
    elif dec.get("stale"):
        add("price_decision_olddata_%s" % sym, 24,
            "%s 판단 자료 날짜가 오래됐어요 (%s)." % (sym, dec.get("data_as_of")))
try:
    conn = sqlite3.connect("file:%s?mode=ro" % (H / ".hermes/data/prices.db"), uri=True)
    for sym, mx in conn.execute("select symbol, max(date) from ohlc group by symbol"):
        try:
            days = (NOW.date() - date.fromisoformat(str(mx)[:10])).days
        except Exception:
            continue
        if days > 4:
            add("prices_db_stale_%s" % sym, 24,
                "%s 가격 기록이 %d일째 안 들어오고 있어요 (마지막 %s)." % (sym, days, mx))
except Exception as exc:
    add("prices_db_unreadable", 24, "가격 기록 저장소를 읽지 못했어요: %s" % str(exc)[:100])

# --- 건강 기록 ---
try:
    with urllib.request.urlopen("http://127.0.0.1:8082/api/fitness/dashboard", timeout=10) as r:
        fit = json.load(r)
    latest = (fit.get("health_activity") or {}).get("latest") or {}
    rd = latest.get("recorded_date")
    if rd:
        days = (NOW.date() - date.fromisoformat(str(rd)[:10])).days
        if days > 2:
            add("health_stale", 24, "건강 기록이 %d일째 안 들어오고 있어요 (마지막 %s)." % (days, rd))
    else:
        add("health_empty", 24, "건강 기록이 아직 한 건도 없어요.")
    fields = ["step_count", "sleep_minutes", "resting_heart_rate", "weight_kg", "workout_count"]
    if latest and all(latest.get(f) is None for f in fields):
        add("health_only_calories", 24,
            "건강 기록은 소모 열량만 들어오고 걸음·수면·심박·체중·운동은 비어 있어요. 휴대전화 건강 기록 나누기 설정을 종류별로 켜야 해요.")
except Exception as exc:
    add("health_unreadable", 24, "건강 기록을 읽지 못했어요: %s" % str(exc)[:100])

# --- 공부 자료 ---
for key, path, limit_h, label in [
    ("study_library_stale", H / "hot_cache/study_library.db", 0.5, "공부 자료실 색인"),
    ("study_index_stale", H / "hot_cache/study_index.db", 48, "공부 전체 색인"),
    ("study_audio_stale", DATA / "study_audio_list_cache.json", 48, "공부 듣기 목록"),
]:
    if not Path(path).exists() or age_hours(Path(path).stat().st_mtime) > limit_h:
        add(key, 24, "%s이(가) 오래됐어요. 마지막 갱신을 확인해 주세요." % label)

# --- 음악 차트 ---
today = NOW.strftime("%Y%m%d")
yday = datetime.fromtimestamp(time.time() - 86400, KST).strftime("%Y%m%d")
if NOW.hour >= 10:
    chart = read_json(DATA / ("music_chart_%s.json" % today)) or {}
    if chart.get("date") != today or int(chart.get("count") or 0) < 100:
        add("music_chart_today", 12, "오늘 음악 차트 100곡이 아직 안 들어왔어요.")
bugs_t = read_json(DATA / ("music_chart_bugs_%s.json" % today)) or {}
bugs_y = read_json(DATA / ("music_chart_bugs_%s.json" % yday)) or {}
if bugs_t.get("items") and bugs_t.get("items") == bugs_y.get("items"):
    add("music_bugs_same_as_yesterday", 24,
        "벅스 차트 오늘 파일이 어제와 곡 목록이 똑같아요. 오늘 날짜로 보이지만 어제 자료일 수 있어요.")

# --- 상태 기록 + 중복 없는 알림 ---
state = read_json(STATE) or {}
STATUS.write_text(json.dumps(
    {"checked_at": NOW.isoformat(),
     "issues": [{"key": k, "message": m} for k, _, m in issues]},
    ensure_ascii=False, indent=2), encoding="utf-8")
print("checked_at", NOW.isoformat(), "issues", len(issues))
for k, _, m in issues:
    print("-", k, m)
if "--dry-run" in sys.argv:
    sys.exit(0)
fresh = []
for k, hours, m in issues:
    last = state.get(k) or 0
    if time.time() - float(last) >= hours * 3600:
        fresh.append((k, m))
        state[k] = time.time()
if fresh:
    msg = "수집 길 점검에서 문제가 보여요.\n" + "\n".join("- " + m for _, m in fresh)
    r = subprocess.run(
        ["/usr/bin/python3", str(H / ".hermes/scripts/send_telegram_alert.py"), msg],
        capture_output=True, text=True, timeout=60)
    print("alert_rc", r.returncode, (r.stderr or "")[-200:])
    if r.returncode != 0:
        for k, _ in fresh:
            state.pop(k, None)
STATE.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
