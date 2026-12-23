#!/usr/bin/env python3
"""자료 원천 수집 멈춤 감지 (무토큰, 2026-12-21 muse_4 확장).

배경: 이 점검은 reconcile_post_async의 비동기 워커 목록에만 있어
systemd cgroup 정리로 워커가 죽으며 2026-12-20 06:18 이후 한 번도
끝까지 돌지 못했다. 실적 자료가 12-12에서 멈춘 것도 그래서 못 잡았다.
이제 전용 타이머(collector-freshness-check.timer, 30분)가 직접 돌린다.

보는 것: 뉴스(구글/RSS/아이디어/깃밥), 시세·판단·가격DB, 실적,
투자 상태/뉴스/시장, 상태 데이터(영업일), 음악 차트, 건강, 공부/NAS
색인, 핵심 수집 타이머의 마지막 성공. 허용 나이는 각 생산자 주기보다
넉넉히 잡아 주말·야간 게이트·부분 실패(일부 쿼리만 429)를 오탐하지
않는다. 새 문제만 #총괄 wake + 텔레그램, 회복은 #총괄 info.
사용: collector_freshness_check.py [--dry-run|--selftest]
"""
import json, os, re, sqlite3, subprocess, sys, time, urllib.request
from datetime import datetime, date, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

H = Path.home()
KST = ZoneInfo("Asia/Seoul")
NOW = datetime.now(KST)
DATA = H / ".hermes/services/runtime/dashboard/data"
DASH = H / ".hermes/services/runtime/dashboard"
STATE = H / ".hermes/logs/collector_freshness_state.json"
STATUS = H / ".hermes/logs/collector_freshness.json"
issues = []  # (key, dedupe_hours, message)
checks = []  # (key, age_h, limit_h, ok)


def add(key, hours, msg):
    issues.append((key, hours, msg))


def age_hours(ts):
    if ts is None:
        return None
    if isinstance(ts, (int, float)):
        return (time.time() - ts) / 3600
    try:
        d = datetime.fromisoformat(str(ts).replace("Z", "+00:00").replace(" KST", "+09:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=KST)
        return (NOW - d.astimezone(KST)).total_seconds() / 3600
    except Exception:
        try:
            d = date.fromisoformat(str(ts)[:10])
            return (NOW.date() - d).days * 24.0
        except Exception:
            return None


def read_json(p):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except Exception:
        return None


def file_age(p):
    p = Path(p)
    return age_hours(p.stat().st_mtime) if p.exists() else None


def check_age(key, label, age, limit_h, dedupe=12):
    ok = age is not None and age <= limit_h
    checks.append({"key": key, "age_h": None if age is None else round(age, 1),
                   "limit_h": limit_h, "ok": ok})
    if not ok:
        add(key, dedupe, "%s 수집이 멈춘 것 같아요 (%s, 허용 %.0f시간)." % (
            label, "파일 없음" if age is None else "마지막 갱신 %.1f시간 전" % age, limit_h))
    return ok


def business_age_days(as_of):
    """as_of 다음날부터 오늘까지 평일 수 (금 종가→월요일=1)."""
    age, d = 0, as_of
    while d < NOW.date():
        d += timedelta(days=1)
        age += d.weekday() < 5
    return age


def news_runs(lines):
    """구글 뉴스 로그에서 회차별 삽입 건수. 부분 실패는 삽입>0이면 정상."""
    runs = []
    for x in lines:
        m = re.search(r"DONE: (\d+) articles", x)
        if m:
            runs.append(int(m.group(1)))
            continue
        m = re.search(r"FAIL:.*inserted[= ](\d+)", x)
        if m:
            runs.append(int(m.group(1)))
        elif "all queries failed" in x:
            runs.append(0)
    return runs


def _eval_heartbeat_rec(source, label, rec, fallback_age=None):
    """Evaluate a 4-collector heartbeat record (consecutive_zero >= 2 or >26h stale)."""
    consec_zero = int((rec or {}).get("consecutive_zero_count") or 0)
    last_ok = (rec or {}).get("last_ok_ts") or ""
    age = age_hours(last_ok) if last_ok else fallback_age
    ok_zero = consec_zero < 2
    ok_age = age is not None and age <= 26.0
    checks.append({
        "key": f"hb_{source}",
        "age_h": None if age is None else round(age, 1),
        "limit_h": 26,
        "consecutive_zero_count": consec_zero,
        "ok": ok_zero and ok_age,
    })
    if not ok_zero:
        err = str((rec or {}).get("last_error") or "0건").strip()[:100]
        add(f"hb_{source}_zero2", 6,
            f"{label} 수집이 연속 {consec_zero}회 0건이에요 ({err}).")
    if not ok_age:
        desc = "기록 없음" if age is None else f"마지막 정상 수집 {age:.1f}시간 전"
        add(f"hb_{source}_stale26", 12,
            f"{label} 수집이 26시간 넘게 정상 기록이 없어요 ({desc}).")


def check_4_collectors_heartbeat():
    """유튜브·네이버카페·스레드·텔레그램 4대 수집기 0토큰 하트비트 검사."""
    try:
        if str(H / ".hermes/scripts") not in sys.path:
            sys.path.insert(0, str(H / ".hermes/scripts"))
        from kv_state import kv_get
    except Exception:
        kv_get = lambda k, default=None, **kw: default

    fallbacks = {
        "youtube": file_age(H / ".hermes/state/yt_rss_watch.json"),
        "naver_cafe": file_age(H / ".hermes/data/zero_reports/social_compound/naver_crawl_state.json"),
        "threads": file_age(H / ".hermes/data/zero_reports/social_compound/00_복리수집_최신.md"),
        "telegram": file_age(H / ".hermes/data/tg_recent_93ch.json"),
    }
    # 네이버카페 레거시 JSON에 collected=0 이면 정상 기록으로 치지 않는다
    if kv_get("collector:hb:naver_cafe") is None:
        nc = read_json(H / ".hermes/data/zero_reports/social_compound/naver_crawl_state.json") or {}
        if isinstance(nc.get("collected"), list) and len(nc["collected"]) == 0:
            fallbacks["naver_cafe"] = None

    for source, label in [
        ("youtube", "유튜브"),
        ("naver_cafe", "네이버카페"),
        ("threads", "스레드"),
        ("telegram", "텔레그램"),
    ]:
        rec = kv_get(f"collector:hb:{source}", default=None)
        _eval_heartbeat_rec(source, label, rec, fallback_age=fallbacks.get(source))


def collect():
    # --- 뉴스 원천 ---
    log = H / ".hermes/logs/google_news_collector.log"
    check_age("news_google_stale", "구글 뉴스", file_age(log), 2.5, 6)
    if log.exists():
        runs = news_runs(log.read_text(encoding="utf-8", errors="ignore").splitlines()[-40:])
        if len(runs) >= 2 and runs[-1] == 0 and runs[-2] == 0:
            add("news_google_fail", 6, "구글 뉴스 수집이 두 회차 연속 한 건도 못 넣었어요.")
    check_age("rss_harvester_stale", "RSS 지식 수집",
              file_age(H / ".hermes/rss_knowledge_harvester.log"), 2.5, 12)
    check_age("idea_collect_stale", "아이디어 수집",
              file_age(H / ".hermes/logs/idea_collect.log"), 1.5, 12)
    check_age("github_watch_stale", "깃허브 일일 확인",
              file_age(H / ".hermes/logs/github_daily_watch.log"), 30, 24)
    try:
        out = subprocess.run(
            ["journalctl", "--user", "-u", "hermes-news-consumer.service",
             "--since", "-20min", "--no-pager"],
            capture_output=True, text=True, timeout=30).stdout
        failed, saved = out.count("Extraction failed"), out.count("Event Saved")
        if failed >= 5 and failed > saved * 2:
            add("news_consumer_fail", 6,
                "뉴스는 들어오는데 가공이 계속 실패하고 있어요. 최근 20분 실패 %d건, 성공 %d건이에요." % (failed, saved))
    except Exception:
        pass

    # --- 투자 원천 ---
    wl = read_json(DATA / "watchlist_snapshot.json") or {}
    check_age("price_watchlist_stale", "관심종목 시세", age_hours(wl.get("generated_at")), 2.5, 6)
    if wl.get("errors"):
        add("price_watchlist_errors", 12, "관심종목 시세 수집에 오류가 적혀 있어요: %s" % str(wl["errors"])[:120])
    for s in wl.get("symbols", []):
        sym = s.get("symbol")
        dec = read_json(H / (".hermes/charts/%s_investment_decision.json" % sym)) or {}
        a = age_hours(dec.get("generated_at"))
        if a is None or a > 6:
            add("price_decision_stale_%s" % sym, 12,
                "%s 판단 파일이 여섯 시간 넘게 안 새로워졌어요." % sym)
    try:
        conn = sqlite3.connect("file:%s?mode=ro" % (H / ".hermes/data/prices.db"), uri=True, timeout=15)
        for sym, mx in conn.execute("select symbol, max(date) from ohlc group by symbol"):
            try:
                days = business_age_days(date.fromisoformat(str(mx)[:10]))
            except Exception:
                continue
            checks.append({"key": "prices_db_%s" % sym, "age_h": days * 24, "limit_h": 96, "ok": days <= 4})
            if days > 4:
                add("prices_db_stale_%s" % sym, 24,
                    "%s 가격 기록이 영업일 %d일째 안 들어오고 있어요 (마지막 %s)." % (sym, days, mx))
    except Exception as exc:
        add("prices_db_unreadable", 24, "가격 기록 저장소를 읽지 못했어요: %s" % str(exc)[:100])

    earn = read_json(DASH / "earnings_db.json") or {}
    check_age("earnings_stale", "실적 자료", age_hours(earn.get("source_updated")), 72, 24)
    if not earn.get("upcoming_count"):
        add("earnings_empty", 24, "실적 자료에 예정 일정이 한 건도 없어요 (원천 수집 확인 필요).")
    guide = read_json(DATA / "invest_daily_guide.json") or {}
    try:
        bage = business_age_days(date.fromisoformat(str(guide.get("data_as_of"))[:10]))
    except Exception:
        bage = 99
    checks.append({"key": "daily_guide", "age_h": bage * 24, "limit_h": 24, "ok": bage <= 1})
    if bage > 1:
        add("daily_guide_stale", 12,
            "투자 상태 데이터 기준일이 영업일 %d일 전이에요 (%s)." % (bage, guide.get("data_as_of")))
    for key, label, fname in [("invest_state_stale", "투자 상태", "invest_state.json"),
                              ("invest_news_stale", "투자 뉴스", "invest_news.json"),
                              ("invest_market_stale", "투자 시장", "invest_market.json")]:
        j = read_json(DASH / fname) or {}
        check_age(key, label, age_hours(j.get("updated")), 60, 24)  # 주말 간격 허용

    # --- 건강 기록 (사용자 입력 의존이라 3일 허용) ---
    try:
        with urllib.request.urlopen("http://127.0.0.1:8082/api/fitness/dashboard", timeout=10) as r:
            fit = json.load(r)
        latest = (fit.get("health_activity") or {}).get("latest") or {}
        rd = latest.get("recorded_date")
        if rd:
            days = (NOW.date() - date.fromisoformat(str(rd)[:10])).days
            if days > 3:
                add("health_stale", 24, "건강 기록이 %d일째 안 들어오고 있어요 (마지막 %s)." % (days, rd))
        fields = ["step_count", "sleep_minutes", "resting_heart_rate", "weight_kg", "workout_count"]
        if latest and all(latest.get(f) is None for f in fields):
            add("health_only_calories", 72,
                "건강 기록은 소모 열량만 들어오고 걸음·수면·심박·체중·운동은 비어 있어요.")
    except Exception as exc:
        add("health_unreadable", 24, "건강 기록을 읽지 못했어요: %s" % str(exc)[:100])

    # --- 공부/NAS 색인 (생산자 주기 기준) ---
    check_age("study_library_stale", "공부 자료실 색인", file_age(H / "hot_cache/study_library.db"), 14, 24)
    check_age("study_index_stale", "공부 전체 색인", file_age(H / "hot_cache/study_index.db"), 60, 24)
    check_age("nas_index_stale", "NAS 파일 색인", file_age(H / "hot_cache/nas_index.db"), 72, 24)
    check_age("study_audio_stale", "공부 듣기 목록", file_age(DATA / "study_audio_list_cache.json"), 48, 24)

    # --- 음악 차트 ---
    today = NOW.strftime("%Y%m%d")
    if NOW.hour >= 10:
        chart = read_json(DATA / ("music_chart_%s.json" % today)) or {}
        if chart.get("date") != today or int(chart.get("count") or 0) < 100:
            add("music_chart_today", 12, "오늘 음악 차트 100곡이 아직 안 들어왔어요.")
    cf = read_json(DATA / "chart_freshness.json") or {}
    check_age("chart_freshness_stale", "음악 차트 신선도 기록", age_hours(cf.get("checked_at")), 30, 24)
    if cf.get("any_old"):
        srcs = cf.get("sources") or {}
        real_old = [
            k for k, v in srcs.items()
            if isinstance(v, dict) and v.get("old_warning") and (int(v.get("days_old") or 0) > 0 or int(v.get("unchanged_days") or 0) >= 4)
        ]
        if real_old:
            add("chart_old", 24, "음악 차트 원천이 오래됐다는 기록이 있어요: %s" % str({k: srcs[k] for k in real_old})[:160])

    # --- 핵심 수집 타이머 마지막 성공 (ExecCondition 건너뜀 + timer_hub 흡수 영수증 포함) ---
    hub_ts_map = {}
    rcpt_dir = H / ".hermes/state/receipts"
    if rcpt_dir.is_dir():
        for rp in rcpt_dir.glob("hub*.json"):
            rd = read_json(rp) or {}
            rts = rd.get("ts")
            for item in (rd.get("results") or []):
                if isinstance(item, dict) and item.get("name") and item.get("rc") in (0, 2) and rts:
                    prev = hub_ts_map.get(item["name"])
                    if not prev or str(rts) > str(prev):
                        hub_ts_map[item["name"]] = rts

    for unit, label, limit_h in [
            ("invest-earnings-refresh", "실적 갱신 타이머", 26),
            ("invest-dashboard-refresh", "투자 대시보드 갱신 타이머", 60),
            ("music-chart-daily", "음악 차트 타이머", 30),
            ("humetro-watch", "부산교통공사 공지 확인", 26),
            ("inv-watchlist-sync", "관심종목 동기화", 18),
            ("inv-daily-guide", "투자 일일 가이드", 26),
            ("hermes-news-intelligence", "뉴스 인텔리전스", 30),
            ("paperless-sync", "문서 동기화", 26)]:
        try:
            age = age_hours(hub_ts_map.get(unit)) if unit in hub_ts_map else None
            if age is None and unit == "music-chart-daily":
                age = file_age(DATA / ("music_chart_%s.json" % today))
            if age is None and unit == "hermes-news-intelligence":
                age = file_age(H / ".hermes/logs/news_summary_daily.log")
            if age is None:
                r = subprocess.run(["systemctl", "--user", "show", unit + ".service",
                                    "-p", "Result", "-p", "InactiveEnterTimestamp"],
                                   capture_output=True, text=True, timeout=15)
                d = dict(l.split("=", 1) for l in r.stdout.strip().splitlines() if "=" in l)
                ts = d.get("InactiveEnterTimestamp", "")
                if ts:
                    age = age_hours(datetime.strptime(ts, "%a %Y-%m-%d %H:%M:%S %Z").replace(tzinfo=KST))
            check_age("timer_%s" % unit, label, age, limit_h, 12)
        except Exception:
            pass

    # --- 4대 수집기(유튜브·네이버카페·스레드·텔레그램) 0토큰 하트비트 ---
    check_4_collectors_heartbeat()


def selftest():
    assert news_runs(["DONE: 5 articles", "FAIL: partial inserted=8 kept"]) == [5, 8]
    assert news_runs(["all queries failed", "FAIL: x inserted=0"]) == [0, 0]
    assert business_age_days(NOW.date()) == 0
    fri = NOW.date() - timedelta(days=(NOW.weekday() - 4) % 7 or 7)
    assert business_age_days(fri) >= 1
    assert age_hours(None) is None and age_hours("2026-12-21 15:20:18 KST") is not None
    # 4대 수집기 하트비트 계약 테스트
    issues.clear()
    checks.clear()
    _eval_heartbeat_rec("naver_cafe", "네이버카페", {"consecutive_zero_count": 2, "last_ok_ts": "", "last_error": "cookie expired"})
    assert any(k == "hb_naver_cafe_zero2" for k, _, _ in issues)
    assert any(k == "hb_naver_cafe_stale26" for k, _, _ in issues)
    issues.clear()
    checks.clear()
    _eval_heartbeat_rec("youtube", "유튜브", {"consecutive_zero_count": 0, "last_ok_ts": NOW.isoformat()})
    assert not issues
    issues.clear()
    checks.clear()
    print("SELFTEST OK")
    return 0


def main():
    if "--selftest" in sys.argv:
        return selftest()
    collect()
    state = read_json(STATE) or {}
    prev_active = set(state.get("_active", []))
    active = [k for k, _, _ in issues]
    STATUS.write_text(json.dumps(
        {"checked_at": NOW.isoformat(), "issues": [{"key": k, "message": m} for k, _, m in issues],
         "checks": checks}, ensure_ascii=False, indent=2), encoding="utf-8")
    print("checked_at", NOW.isoformat(), "issues", len(issues), "checks", len(checks))
    for k, _, m in issues:
        print("-", k, m)
    if "--dry-run" in sys.argv:
        return 0
    fresh = [(k, m) for k, hours, m in issues
             if time.time() - float(state.get(k) or 0) >= hours * 3600]
    recovered = sorted(prev_active - set(active))
    sent = True
    if fresh:
        msg = "[자료 수집 멈춤 감지] " + " / ".join(m for _, m in fresh)
        r = subprocess.run(["/usr/bin/python3", str(H / ".hermes/scripts/team_bus.py"),
                            "send", "#총괄", msg, "--from", "muse_4", "--kind", "wake"],
                           capture_output=True, text=True, timeout=60)
        print("team_bus_rc", r.returncode)
        r2 = subprocess.run(["/usr/bin/python3", str(H / ".hermes/scripts/send_telegram_alert.py"), msg],
                            capture_output=True, text=True, timeout=60)
        print("telegram_rc", r2.returncode)
        sent = r.returncode == 0
        if sent:
            for k, _ in fresh:
                state[k] = time.time()
    if recovered:
        msg = "[자료 수집 회복] " + ", ".join(recovered)
        subprocess.run(["/usr/bin/python3", str(H / ".hermes/scripts/team_bus.py"),
                        "send", "#총괄", msg, "--from", "muse_4"],
                       capture_output=True, text=True, timeout=60)
        print("recovered", recovered)
    state["_active"] = active
    state["_checked_at"] = NOW.isoformat()
    STATE.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
