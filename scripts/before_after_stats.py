#!/usr/bin/env python3
"""before_after_stats.py — '전후 실측 체감 통계' 생성기 (261217-9921, 토큰 0원).

앱 업데이트 기록처럼 "그때보다 지금 얼마나 나아졌나"를 숫자로 남긴다.
LLM 호출이 없으므로 토큰 비용은 0원이다.

무엇을 재나(모두 로컬 파일·/proc·127.0.0.1 만 본다):
  1) 파일 수   : 백로그 큐 대기/진행중/보류/완료 md 수 + 대시보드 화면 파일 수
  2) N100 부하 : /proc/loadavg, /proc/meminfo(MemAvailable·MemTotal) → 메모리 사용률
  3) 대기 시간 : bottleneck_data.json 단계별 중앙값(승인 대기·선점 대기·보류·실행)
  4) 응답 속도 : 127.0.0.1:8082 정적 JSON 3회 요청 중 가장 가운데 값(ms)
  5) 토큰 절감률: ~/.hermes/logs/llm-usage.jsonl 캐시 적중률(오늘/어제)
  6) 실패율·적중률: 완료 티켓 재작업 비율 + 무토큰 3초 자가검문 결과

기존 완료 부품을 새로 만들지 않고 그대로 불러와 직결한다(지우님 승인 #37311):
  - #1185 밤 23:30 '3줄 0원 성표' : nightly_3line_score.py 의 count_dir()·token_stats() 를 import 해서 쓰고
    그 결과 state(nightly_3line_score.json)도 함께 읽어 '어제 대비'를 맞춘다.
  - 261216-50 '무토큰 3초 자가검문' : self_check_snapshot.py 의 self_check() 로 이 화면이 쓰는
    파일들을 직접 검문해 적중률·실패율을 낸다(결과는 regression 기록과 같은 형식).

결과물:
  ~/.hermes/services/runtime/dashboard/before_after_data.json   (화면이 읽는 최신 스냅샷)
  ~/.hermes/state/before_after_history.json                     (일별·시간별 누적)

쓰는 법:
  python3 ~/.hermes/scripts/before_after_stats.py                 # 지금 재고 저장
  python3 ~/.hermes/scripts/before_after_stats.py --if-stale 600  # 10분 지났을 때만
  python3 ~/.hermes/scripts/before_after_stats.py --json          # 저장 없이 결과만
새 타이머를 만들지 않는다. hq-checks(5분 점검 묶음)가 --if-stale 로 부른다.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
HOME = Path.home()
HERMES = HOME / ".hermes"
SCRIPTS = HERMES / "scripts"
DASH = HERMES / "services/runtime/dashboard"
STATE = HERMES / "state"
OUT = DASH / "before_after_data.json"
HISTORY = STATE / "before_after_history.json"
BDATA = DASH / "bottleneck_data.json"
N3_STATE = STATE / "nightly_3line_score.json"
REGRESSION = STATE / "regression_checks.jsonl"
QUEUE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
BASE = "http://127.0.0.1:8082"

# 지우님 지시서(2026-12-16)에 적힌 개선 전 숫자 — bottleneck_data.py 와 같은 값
BASELINE = {"승인 대기": 226.7, "선점 대기": 107.5, "보류": 73.5, "실행": 2.1}
# 개선 전 파일 수 기준: 2026-12-16 대시보드 화면·병목 데이터가 처음 만들어지던 시점의 큐 상태는
# 기록이 없으므로 지어내지 않는다. 대신 '어제 같은 시각'과 '첫 기록'을 전(前)으로 쓴다.

sys.path.insert(0, str(SCRIPTS))


# --------------------------------------------------------------- 기존 부품 직결
def _n3():
    """#1185 3줄 0원 성표 모듈. 없으면 None."""
    try:
        import nightly_3line_score  # type: ignore
        return nightly_3line_score
    except Exception:
        return None


def _scs():
    """261216-50 무토큰 3초 자가검문 모듈. 없으면 None."""
    try:
        import self_check_snapshot  # type: ignore
        return self_check_snapshot
    except Exception:
        return None


# --------------------------------------------------------------- 1) 파일 수
def queue_counts():
    out = {}
    for lane in ("대기", "진행중", "보류", "완료", "취소"):
        d = QUEUE / lane
        n = 0
        if d.is_dir():
            for p in d.rglob("*.md"):
                if p.name.startswith(".") or p.name.endswith(".bak"):
                    continue
                n += 1
        out[lane] = n
    return out


def dash_file_count():
    try:
        return sum(1 for p in DASH.glob("*.html") if p.is_file())
    except Exception:
        return None


# --------------------------------------------------------------- 2) N100 부하
def load_mem():
    load1 = load5 = load15 = None
    mem_used_pct = None
    try:
        load1, load5, load15 = [round(v, 2) for v in os.getloadavg()]
    except Exception:
        pass
    try:
        info = {}
        with open("/proc/meminfo", encoding="utf-8") as f:
            for line in f:
                k, _, v = line.partition(":")
                info[k.strip()] = int(v.split()[0])
        total = info.get("MemTotal")
        avail = info.get("MemAvailable")
        if total and avail:
            mem_used_pct = round((total - avail) * 100.0 / total, 1)
    except Exception as _e:
        print(f"[silent-io] before_after_stats meminfo read failed: {_e}", file=sys.stderr)
    return {"load1": load1, "load5": load5, "load15": load15, "mem_used_pct": mem_used_pct}


# --------------------------------------------------------------- 3) 대기 시간
def stage_waits():
    try:
        d = json.loads(BDATA.read_text(encoding="utf-8"))
    except Exception:
        return []
    rows = []
    for st in d.get("stages") or []:
        name = st.get("stage")
        rows.append({"stage": name,
                     "now": st.get("median"),
                     "avg": st.get("avg"),
                     "n": st.get("n"),
                     "before": BASELINE.get(name)})
    return rows


# --------------------------------------------------------------- 4) 응답 속도
def response_ms(path="/bottleneck_data.json", tries=3):
    vals = []
    for _ in range(tries):
        t0 = time.time()
        try:
            with urllib.request.urlopen(BASE + path, timeout=5) as r:
                r.read(2048)
            vals.append((time.time() - t0) * 1000.0)
        except Exception:
            continue
    if not vals:
        return None
    return round(statistics.median(vals), 1)


# --------------------------------------------------------------- 5) 토큰
def token_rates():
    n3 = _n3()
    now = datetime.now(KST)
    today_s = now.strftime("%Y-%m-%d")
    yest_s = (now - timedelta(days=1)).strftime("%Y-%m-%d")
    if n3 is not None:
        try:
            t_in, t_c, t_rate, y_in, y_c, y_rate = n3.token_stats(today_s, yest_s)
            return {"today_rate": t_rate, "today_cached": t_c, "today_in": t_in,
                    "yest_rate": y_rate, "yest_cached": y_c, "yest_in": y_in,
                    "source": "nightly_3line_score.token_stats (#1185 부품 그대로)"}
        except Exception:
            pass
    # 부품이 없을 때만 직접 읽는다(같은 형식).
    t_in = t_c = y_in = y_c = 0
    usage = HERMES / "logs" / "llm-usage.jsonl"
    if usage.exists():
        try:
            for line in usage.read_text(encoding="utf-8", errors="ignore").splitlines():
                try:
                    d = json.loads(line)
                except Exception:
                    continue
                ts = str(d.get("ts") or "")
                iv = int(d.get("in") or 0)
                cv = int(d.get("cached") or 0)
                if ts.startswith(today_s):
                    t_in += iv
                    t_c += cv
                elif ts.startswith(yest_s):
                    y_in += iv
                    y_c += cv
        except Exception:
            pass
    return {"today_rate": round(t_c * 100.0 / t_in, 1) if t_in else None,
            "today_cached": t_c, "today_in": t_in,
            "yest_rate": round(y_c * 100.0 / y_in, 1) if y_in else None,
            "yest_cached": y_c, "yest_in": y_in,
            "source": "llm-usage.jsonl 직접 집계"}


# --------------------------------------------------------------- 6) 실패율
def fm(path_text, key):
    """티켓 앞머리(frontmatter)에서 한 칸만 읽는다. 전체를 파싱하지 않아 가볍다."""
    import re
    try:
        with open(path_text, encoding="utf-8", errors="ignore") as f:
            head = f.read(4000)
    except Exception:
        return None
    m = re.search(rf'(?m)^{key}:\s*"?([^"\n]+)"?', head)
    return m.group(1).strip() if m else None


def rework_rate(days=7):
    """완료 티켓 중 '다시 돌아온' 티켓 비율. 0원 — 앞머리 칸만 본다."""
    done_dir = QUEUE / "완료"
    if not done_dir.is_dir():
        return {"rate": None, "done": 0, "rework": 0, "source": "완료 폴더 없음"}
    since = (datetime.now(KST) - timedelta(days=days)).date()
    done = rework = 0
    files = 0
    for p in done_dir.rglob("*.md"):
        if p.name.startswith(".") or p.name.endswith(".bak"):
            continue
        files += 1
        if files > 400:      # NAS 부하를 줄이려 최근 400건만 본다
            break
        ca = fm(p, "completed_at") or ""
        try:
            if ca and datetime.fromisoformat(ca).date() < since:
                continue
        except Exception:
            continue
        done += 1
        rc = 0
        for k in ("return_count", "release_count", "block_bounce_count"):
            try:
                rc += int(float(fm(p, k) or 0))
            except Exception:
                pass
        if rc > 0:
            rework += 1
    return {"rate": round(rework * 100.0 / done, 1) if done else None,
            "done": done, "rework": rework, "days": days,
            "source": "큐 완료 티켓 앞머리(return_count·release_count·block_bounce_count > 0)"}


def self_check_hit():
    """261216-50 무토큰 3초 자가검문을 이 화면이 쓰는 파일에 그대로 돌린다."""
    scs = _scs()
    targets = [str(SCRIPTS / "before_after_stats.py"),
               str(SCRIPTS / "structure_patchnote.py"),
               str(DASH / "bottleneck_data.py"),
               str(DASH / "routes/bottleneck_board.py"),
               str(OUT),
               str(DASH / "patchnote_timeline.json")]
    exist = [t for t in targets if os.path.exists(t)]
    missing = [t for t in targets if not os.path.exists(t)]
    if scs is None:
        return {"ok": None, "note": "자가검문 부품(261216-50)을 불러오지 못했습니다", "targets": targets}
    try:
        res = scs.self_check(exist, timeout_sec=3.0)
        if missing:
            res["missing"] = missing
        checks = res.get("checks") or []
        ok_n = sum(1 for c in checks if c.get("ok"))
        res["pass"] = ok_n
        res["total"] = len(checks)
        res["hit_rate"] = round(ok_n * 100.0 / len(checks), 1) if checks else None
        res["source"] = "self_check_snapshot.self_check (#261216-50 부품 그대로 · 3초 한도)"
        return res
    except Exception as exc:  # noqa: BLE001
        return {"ok": None, "note": f"자가검문 실패: {type(exc).__name__}", "targets": targets}


# --------------------------------------------------------------- 누적
def load_history():
    try:
        d = json.loads(HISTORY.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            d.setdefault("days", {})
            d.setdefault("hours", {})
            return d
    except Exception:
        pass
    return {"days": {}, "hours": {}}


def save_history(h, snap):
    now = datetime.now(KST)
    h["days"][now.strftime("%Y-%m-%d")] = snap
    h["hours"][now.strftime("%Y-%m-%dT%H")] = snap
    rec = h.get("recent")
    if not isinstance(rec, list):
        rec = []
    rec.append({"t": snap.get("ts"), "wait": snap.get("claim_wait"), "files": snap.get("files"),
                "load1": snap.get("load1"), "token": snap.get("token_rate"), "ms": snap.get("ms")})
    h["recent"] = rec[-300:]        # 5분 간격이면 약 24시간
    # 30일·48시간만 남긴다
    days = sorted(h["days"])[-30:]
    hours = sorted(h["hours"])[-48:]
    h["days"] = {k: h["days"][k] for k in days}
    h["hours"] = {k: h["hours"][k] for k in hours}
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    tmp = HISTORY.with_suffix(".tmp")
    tmp.write_text(json.dumps(h, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, HISTORY)
    return h


# --------------------------------------------------------------- 카드 만들기
def pct_change(now_v, before_v, lower_is_better=False):
    """개선률(%). 낮을수록 좋은 값이면 (전-지금)/전, 높을수록 좋으면 (지금-전)/전."""
    try:
        if now_v is None or before_v in (None, 0):
            return None
        if lower_is_better:
            return round((float(before_v) - float(now_v)) * 100.0 / float(before_v), 1)
        return round((float(now_v) - float(before_v)) * 100.0 / float(before_v), 1)
    except Exception:
        return None


def build():
    now = datetime.now(KST)
    hist = load_history()
    counts = queue_counts()
    files_total = sum(counts.values())
    dash_html = dash_file_count()
    lm = load_mem()
    stages = stage_waits()
    ms = response_ms()
    tk = token_rates()
    rw = rework_rate()
    sc = self_check_hit()

    n3_state = {}
    try:
        n3_state = json.loads(N3_STATE.read_text(encoding="utf-8"))
    except Exception:
        n3_state = {}

    yday = (now - timedelta(days=1)).strftime("%Y-%m-%d")
    y_snap = (hist.get("days") or {}).get(yday) or {}
    first_day = None
    if hist.get("days"):
        first_day = hist["days"][sorted(hist["days"])[0]]
    # #1185 '밤 23:30 3줄 0원 성적표' 결과를 그대로 '그때' 값으로도 쓴다(중복 개발 없음).
    n3_counts = n3_state.get("counts") or {}
    n3_files = sum(v for v in n3_counts.values() if isinstance(v, int)) or None
    n3_load1 = (n3_state.get("load") or [None])[0]
    n3_rate = n3_state.get("today_cache_rate")
    n3_ts = str(n3_state.get("ts") or "")[11:16]
    # 어제 칸이 비어 있으면 #1185 밤 23:30 성적표 값으로 그 날을 채운다(그때 값의 원천).
    n3_date = str(n3_state.get("ts") or "")[:10]
    if n3_date and n3_date not in (hist.get("days") or {}) and n3_files:
        hist.setdefault("days", {})[n3_date] = {
            "ts": n3_state.get("ts"), "files": n3_files, "load1": n3_load1,
            "token_rate": n3_rate, "claim_wait": None, "rework_rate": None, "ms": None,
            "seeded_from": "nightly_3line_score.json (#1185 밤 23:30 성적표)"}

    def before_of(key, extra=None):
        """전(前) 값 순서: 어제 같은 항목 → 23:30 성적표(#1185) → 이 화면의 첫 기록. 다 없으면 None."""
        if isinstance(y_snap, dict) and y_snap.get(key) is not None:
            return y_snap.get(key)
        if extra is not None:
            return extra
        if isinstance(first_day, dict) and first_day.get(key) is not None:
            return first_day.get(key)
        return None

    claim = next((s for s in stages if s["stage"] == "선점 대기"), {})
    approval = next((s for s in stages if s["stage"] == "승인 대기"), {})

    cards = []

    # 1) 파일 수
    cards.append({
        "key": "files", "label": "파일 수", "unit": "개", "value": files_total,
        "detail": f"대기 {counts['대기']} · 진행중 {counts['진행중']} · 보류 {counts['보류']} · 완료 {counts['완료']} · 화면 {dash_html}장"
                  + (f" · 그때 {n3_files}개(23:30 성적표)" if n3_files else ""),
        "before": before_of("files", n3_files), "better": "none",
        "source": "백로그 큐 폴더 md 세기 + 대시보드 화면 파일 수(#1185 성적표와 같은 정의)",
    })

    # 2) N100 부하
    cards.append({
        "key": "load", "label": "N100 부하(1분)", "unit": "", "value": lm["load1"],
        "detail": f"5분 {lm['load5']} · 15분 {lm['load15']} · 메모리 {lm['mem_used_pct']}%"
                  + (f" · 그때 {n3_load1}(23:30 성적표)" if n3_load1 is not None else ""),
        "before": before_of("load1", n3_load1), "better": "lower",
        "source": "/proc/loadavg · /proc/meminfo(#1185 성적표와 같은 정의)",
    })

    # 3) 대기 시간
    cards.append({
        "key": "wait", "label": "선점까지 대기", "unit": "분", "value": claim.get("now"),
        "detail": f"개선 전 {claim.get('before')}분 → 지금 {claim.get('now')}분 · 표본 {claim.get('n')}건",
        "before": claim.get("before"), "better": "lower",
        "source": "bottleneck_data.json:선점 대기(claimed_at−approved_at)",
    })

    # 4) 응답 속도
    cards.append({
        "key": "speed", "label": "화면 응답", "unit": "ms", "value": ms,
        "detail": "8082 병목 데이터 3회 요청 중 가운데 값(로컬)",
        "before": before_of("ms"), "better": "lower",
        "source": "127.0.0.1:8082/bottleneck_data.json 실제 요청 시간",
    })

    # 5) 토큰 절감률
    cards.append({
        "key": "token", "label": "토큰 절감률(캐시)", "unit": "%", "value": tk["today_rate"],
        "detail": f"오늘 {tk['today_cached']:,}/{tk['today_in']:,} · 어제 {tk['yest_rate']}%"
                  + (f" · 23:30 성적표 {n3_rate}%" if n3_rate is not None else ""),
        "before": tk["yest_rate"] if tk["yest_rate"] is not None else before_of("token_rate", n3_rate),
        "better": "higher",
        "source": tk["source"],
    })

    # 6) 실패율
    cards.append({
        "key": "fail", "label": "다시 돌아온 비율", "unit": "%", "value": rw["rate"],
        "detail": f"최근 {rw['days']}일 완료 {rw['done']}건 중 재작업 {rw['rework']}건",
        "before": before_of("rework_rate"), "better": "lower",
        "source": rw["source"],
    })

    for c in cards:
        c["change_pct"] = pct_change(c["value"], c["before"], lower_is_better=(c["better"] == "lower"))

    # 그래프: 단계별 기준 vs 지금
    graph = [{"stage": s["stage"], "now": s["now"], "before": s["before"]}
             for s in stages if s["now"] is not None]

    # 누적을 먼저 저장한 뒤(아래 save_history) 그 기록으로 추세를 그린다.
    snap = {
        "ts": now.isoformat(timespec="seconds"),
        "files": files_total, "counts": counts, "dash_html": dash_html,
        "load1": lm["load1"], "mem_used_pct": lm["mem_used_pct"],
        "claim_wait": claim.get("now"), "approval_wait": approval.get("now"),
        "ms": ms, "token_rate": tk["today_rate"], "rework_rate": rw["rate"],
        "selfcheck_hit": sc.get("hit_rate"),
    }
    if not _is_dry():
        hist = save_history(hist, snap)

    # 추세: 최근 24시간(시간별) + 최근 14일(일별)
    hours = hist.get("hours") or {}
    hkeys = sorted(hours)[-24:]
    series = {
        "hours": [k[11:13] + "시" for k in hkeys],
        "wait": [(hours[k] or {}).get("claim_wait") for k in hkeys],
        "files": [(hours[k] or {}).get("files") for k in hkeys],
        "token": [(hours[k] or {}).get("token_rate") for k in hkeys],
    }
    days = hist.get("days") or {}
    dkeys = sorted(days)[-14:]
    daily = [{"date": k,
              "files": (days[k] or {}).get("files"),
              "claim_wait": (days[k] or {}).get("claim_wait"),
              "token_rate": (days[k] or {}).get("token_rate"),
              "rework_rate": (days[k] or {}).get("rework_rate")} for k in dkeys]
    # 5분 간격 최근 표본 — 화면 추세선은 이걸 그린다(시간별 칸은 24시간을 기다려야 채워지므로)
    spark = [{"t": (r or {}).get("t"), "v": (r or {}).get("wait")}
             for r in (hist.get("recent") or []) if (r or {}).get("wait") is not None]

    return {
        "ok": True,
        "updated_at": now.isoformat(timespec="seconds"),
        "token_cost": 0,
        "title": "그때와 지금 — 전후 실측 체감",
        "cards": cards,
        "graph": graph,
        "series": series,
        "daily": daily,
        "spark": spark,
        "reuse": {
            "nightly_3line_score": {k: n3_state.get(k) for k in ("ts", "counts", "load", "today_cache_rate")},
            "self_check": {"ok": sc.get("ok"), "pass": sc.get("pass"), "total": sc.get("total"),
                           "hit_rate": sc.get("hit_rate"), "elapsed_ms": sc.get("elapsed_ms"),
                           "failed": [c.get("path") for c in (sc.get("checks") or []) if not c.get("ok")]},
        },
        "method": ("전(前) 값은 ① 지시서에 적힌 개선 전 수치(단계별 대기) ② 어제 같은 항목 ③ 첫 기록 순서로 쓴다. "
                   "셋 다 없으면 null 로 두고 '기록 없음'이라 적는다(지어내지 않음). "
                   "대기·부하·응답·토큰은 값이 작을수록/클수록 좋음이 달라 카드마다 방향을 밝힌다. LLM 호출 0회."),
        "sources": [str(QUEUE), str(BDATA), str(N3_STATE), str(REGRESSION), BASE,
                    "nightly_3line_score.py(#1185)", "self_check_snapshot.py(#261216-50)"],
    }


_DRY = {"v": False}


def _is_dry():
    return _DRY["v"]


def main(argv=None):
    ap = argparse.ArgumentParser(description="전후 실측 체감 통계 생성(토큰 0)")
    ap.add_argument("--out", default=str(OUT))
    ap.add_argument("--if-stale", type=int, default=0, metavar="SEC")
    ap.add_argument("--json", action="store_true", help="저장하지 않고 결과만 출력")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args(argv)

    out = Path(a.out)
    if a.if_stale and not a.json:
        try:
            age = time.time() - out.stat().st_mtime
            if age < a.if_stale:
                if not a.quiet:
                    print(json.dumps({"skipped": f"{int(age)}초 전에 갱신됨", "out": str(out)}, ensure_ascii=False))
                return 0
        except Exception:
            pass

    _DRY["v"] = bool(a.json)
    try:
        data = build()
    finally:
        _DRY["v"] = False

    if a.json:
        print(json.dumps(data, ensure_ascii=False, indent=1))
        return 0

    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, out)
    if not a.quiet:
        print(json.dumps({"ok": True, "out": str(out), "bytes": out.stat().st_size,
                          "updated_at": data["updated_at"],
                          "cards": len(data["cards"])}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
