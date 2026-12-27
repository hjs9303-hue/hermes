#!/usr/bin/env python3
"""일일 에이전트 성적표 (Q15) — 공유 폴더 일일_성적표_최신.md 생성."""
import os, time, glob, subprocess, json, re
from pathlib import Path
from datetime import datetime
from collections import defaultdict
QB = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
EVENTS = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
OUT = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/일일_성적표_최신.md")
def count_dir(p):
    return len([x for x in Path(p).glob("*")]) if Path(p).exists() else 0
def sh(cmd, timeout=12):
    try:
        r = subprocess.run(["bash","-lc",cmd],capture_output=True,text=True,timeout=timeout,errors="ignore")
        return (r.stdout or "")+(r.stderr or "")
    except subprocess.TimeoutExpired:
        return "TIMEOUT"
today = time.strftime("%Y-%m-%d")
done_today = 0
for f in (QB/"완료").rglob("*.md"):
    try:
        if f.stat().st_mtime >= time.mktime(time.strptime(today,"%Y-%m-%d")): done_today += 1
    except OSError: pass
tg = len(glob.glob("/mnt/nas_10tb/hermes/03_자료/텔레그램/PDF/*.pdf")) if os.path.exists("/mnt/nas_10tb/hermes/03_자료/텔레그램/PDF") else 0
bk = sh("ls -dt /mnt/nas_10tb/hermes/99_시스템_운영_백업/* 2>/dev/null | head -1").strip()
load = sh("cat /proc/loadavg").strip()

def calc_ticket_speed_lines():
    if not EVENTS.exists():
        return ["- 티켓 해결 시간: events.jsonl 없음 (미확인)"]
    starts = {}
    durations = []
    pat = re.compile(r"(26\d{4}-\d+)")
    with EVENTS.open("r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue
            m = pat.search(str(ev.get("task", "")))
            if not m:
                continue
            tid = m.group(1)
            st = ev.get("status", "")
            ts_str = ev.get("ts", "")
            src = ev.get("source", "unknown")
            if not ts_str:
                continue
            try:
                ts = datetime.fromisoformat(ts_str).timestamp()
            except Exception:
                continue
            if st == "running":
                starts[tid] = (ts, src)
            elif st == "done" and tid in starts:
                t0, _ = starts[tid]
                dur = ts - t0
                if 0 <= dur <= 86400:
                    durations.append((tid, src, dur))
    if not durations:
        return ["- 티켓 해결 시간: 측정된 완료 건 없음"]
    by_src = defaultdict(list)
    for _, src, dur in durations:
        by_src[src].append(dur)
    all_avg = sum(d for _, _, d in durations) / len(durations)
    lines = [f"- 전체 티켓 해결 시간(누적 {len(durations)}건): 평균 {all_avg:.1f}초"]
    lines.append("- 종류(담당)별 속도 점수 (100점 만점, 빠를수록 높음):")
    for src, ds in sorted(by_src.items(), key=lambda x: sum(x[1]) / len(x[1])):
        avg = sum(ds) / len(ds)
        score = max(10, round(100 / (1 + avg / 300)))
        lines.append(f"  - {src}: {score}점 (평균 {avg:.1f}초 · {len(ds)}건)")
    return lines

try:
    _dl=json.loads(Path.home().joinpath('.hermes/services/runtime/dashboard/static/data/decision_links.json').read_text(encoding='utf-8'))
    link_line=f"- 결정·티켓 연결 비율: {_dl.get('linked')}/{_dl.get('decision_items')}건 ({_dl.get('attach_ratio')}%) · 미부착 {_dl.get('unlinked')}건"
except Exception:
    link_line="- 결정·티켓 연결 비율: 자료 없음 (미확인)"
try:
    import sys as _sys
    _sdir = str(Path(__file__).resolve().parent)
    if _sdir not in _sys.path:
        _sys.path.insert(0, _sdir)
    import qdb_query as _qdb
    _qc = _qdb.counts_all()
except Exception:
    _qc = {}
_wait_cnt = int(_qc.get("대기", 0)) if _qc else count_dir(QB/'대기')
_doing_cnt = int(_qc.get("진행중", 0)) if _qc else (len(list((QB/'진행중').rglob('*.md'))) if (QB/'진행중').exists() else 0)
speed_block = "\n".join(calc_ticket_speed_lines())
content = f"""# 일일 성적표 — {today} (자동 생성, Q15)

- 작성: keyring 스크립트 · {time.strftime("%Y-%m-%dT%H:%M:%S+09:00")}
- 오늘 완료 티켓(백로그 완료 폴더, 오늘 수정): {done_today}건
- 텔레그램 변환 PDF 누적: {tg}개
- 최신 백업: {bk or "확인 안 됨"}
- N100 로드 평균: {load}
- 대기 큐: {_wait_cnt}건 · 진행중: {_doing_cnt}건
{link_line}\n{speed_block}

공유 규칙: 작성자·날짜·시간 표시 필수. 이 파일은 매일 23:00 자동 갱신됩니다.
"""
# 261227: 앱·일감·백업 3대 체감 지표 + 전날 비교 (새 데몬 없이 기존 성적표에 직결)
def calc_3_core_metrics():
    import urllib.request as _ur
    state_p = Path.home() / ".hermes/state/daily_scorecard_3metrics.json"
    app_ms, app_fail = -1.0, 0
    for _ in range(3):
        t0 = time.perf_counter()
        try:
            with _ur.urlopen("http://127.0.0.1:8082/home3.html", timeout=5) as r:
                if r.status != 200:
                    app_fail += 1
            app_ms = round((time.perf_counter() - t0) * 1000, 1)
        except Exception:
            app_fail += 1
    app_fail_rate = round(app_fail / 3 * 100, 1)

    now_ts = time.time()
    overdue = 0
    for f in (QB / "대기").glob("*.md"):
        try:
            if now_ts - f.stat().st_mtime > 48 * 3600:
                overdue += 1
        except OSError:
            pass
    rework = count_dir(QB / "실패") + count_dir(QB / "보류")

    bk_ts = 0
    try:
        bk_dirs = sorted(Path("/mnt/nas_10tb/hermes/99_시스템_운영_백업").glob("*"), key=lambda x: x.stat().st_mtime, reverse=True)
        if bk_dirs:
            bk_ts = int(bk_dirs[0].stat().st_mtime)
    except Exception:
        pass
    bk_age_h = round((now_ts - bk_ts) / 3600, 1) if bk_ts else -1.0

    cur = {
        "date": today,
        "app_ms": app_ms,
        "app_fail_rate": app_fail_rate,
        "overdue": overdue,
        "rework": rework,
        "bk_age_h": bk_age_h,
    }
    prev = {}
    if state_p.exists():
        try:
            hist = json.loads(state_p.read_text(encoding="utf-8"))
            if isinstance(hist, dict):
                prev = hist.get("prev", {}) if hist.get("cur", {}).get("date") == today else hist.get("cur", {})
        except Exception:
            prev = {}
    state_p.parent.mkdir(parents=True, exist_ok=True)
    state_p.write_text(json.dumps({"cur": cur, "prev": prev}, ensure_ascii=False, indent=2), encoding="utf-8")

    def _diff(k, unit=""):
        if k not in prev or prev[k] in (-1, -1.0, None) or cur[k] in (-1, -1.0, None):
            return "전날 없음"
        d = round(cur[k] - prev[k], 1)
        sign = "+" if d > 0 else ""
        return f"전날 대비 {sign}{d}{unit}"

    # T60 3대 성과 지표 (미확인 시 '미확인' 표기, 0으로 대체 금지)
    wc_durs = []
    wc_dir = Path.home() / ".hermes/state/work_core_runs"
    if wc_dir.is_dir():
        for wf in wc_dir.glob(f"run_{today.replace('-', '')}_*.json"):
            try:
                wd = json.loads(wf.read_text(encoding="utf-8"))
                dur = wd.get("elapsed_ms") or wd.get("duration_ms")
                if isinstance(dur, (int, float)) and dur > 0:
                    wc_durs.append(float(dur) / 1000.0)
            except Exception:
                pass
    p95_sec = f"{round(sorted(wc_durs)[int(len(wc_durs)*0.95)], 2)}s" if wc_durs else "미확인"

    ai_per_done = "미확인"
    llm_st = Path.home() / ".hermes/state/free_llm_usage_summary.json"
    if llm_st.is_file() and done_today > 0:
        try:
            ld = json.loads(llm_st.read_text(encoding="utf-8"))
            calls = ld.get("total_calls")
            if isinstance(calls, (int, float)):
                ai_per_done = f"누적 {int(calls)}호출 (오늘완료 {done_today}건)"
        except Exception:
            pass

    return [
        "## 3대 체감 지표 (전날 비교)",
        f"- 앱 응답·실패율: {app_ms}ms · {app_fail_rate}% ({_diff('app_ms', 'ms')})",
        f"- 일감 기한초과(48h+)·재작업: {overdue}건 · {rework}건 ({_diff('overdue', '건')} / {_diff('rework', '건')})",
        f"- 백업 경과 시간: {bk_age_h}시간 전 ({_diff('bk_age_h', 'h')})",
        "## T60 성과 계기판 (완주시간 · AI호출 · 재반려)",
        f"- 완주시간 p95(work_core): {p95_sec} (표본 {len(wc_durs)}건)",
        f"- 완료당 AI호출·절감: {ai_per_done}",
        f"- 재반려(실패+보류): {rework}건",
    ]


OUT.write_text("\n".join(calc_3_core_metrics()) + "\n\n" + content, encoding="utf-8")
print(f"WROTE {OUT} done_today={done_today} tg={tg}")


