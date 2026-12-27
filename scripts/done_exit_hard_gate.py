#!/usr/bin/env python3
"""261220-GATE1: queue_board.py done 출구 하드 게이트 (독립 플러그인)."""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import unicodedata
import urllib.error
import urllib.request
from datetime import datetime
from datetime import timezone, timedelta
KST = timezone(timedelta(hours=9))
from pathlib import Path

HERMES = Path.home() / ".hermes"
DASH = HERMES / "services/runtime/dashboard"
LOGS = HERMES / "logs"
BYPASS_LOG = LOGS / "done_exit_gate_bypass.jsonl"
STATE_PATH = LOGS / "done_exit_gate_state.json"
APP_ROUTES = ("/", "/music-app", "/study-app", "/collab", "/invest")
GATE_TIMEOUT = 5
PAIN_PATTERNS_PATH = Path(__file__).resolve().parent / "pain_patterns.json"
COMPLAINTS_DIR = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/불만함")
QA_MISS_LOG_PATH = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/qa_miss_log.jsonl")
EVENTS_LOG_PATH = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
QUEUE_ROOT = HERMES / "local_queue/백로그_큐"
ROLLBACK_ENV = "QA_PATTERN_GATE_V1"
AUTO_PATTERNS_ENV = "AUTO_PATTERNS_V1"
UI_BEHAVIOR_GATE_ENV = "UI_BEHAVIOR_GATE_V1"
HTML_BAN_SCAN_ENV = "HTML_BAN_SCAN_V1"
UI_RATCHET_GATE_ENV = "UI_RATCHET_GATE_V1"
UI_GATE_BASELINE_DEFAULT = Path("/home/fred9303/.hermes/state/ui_gate_baseline.json")
COMPLAINT_MANDATE_TEAMS = ("keyring", "muse", "pickle", "gemini_auto")
STUDY_1493_BAN_KEYWORDS = ("산안산기", "산업안전", "산업안전산업기사", "건설안전", "위험물", "플랜")
APP_ISOLATION_ROUTES = ("/watch", "/study.html", "/invest.html", "/music.html", "/shift.html")
# 건강앱검사-1: 앱 파일 -> 실제 화면 주소. /health는 상태 JSON, /growth는 404라
# .html 주소로 검사해야 한다(2026-12-26 실측: /health 315B JSON·/growth 404·둘 다 .html 200).
UI_ROUTE_MAP = {
    "music": "/music", "shift": "/shift", "study": "/study", "invest": "/invest",
    "watch": "/watch", "health": "/health.html", "growth": "/growth.html",
    "brief": "/brief", "collab": "/collab.html", "invest_library": "/invest_library.html",
}
# 화면이 아닌 주소(상태 JSON·없는 주소)로 되돌아가면 자기시험이 실패한다.
UI_ROUTE_MAP_FORBIDDEN = {"/health", "/growth"}

_UI_ROUTE_DIR_MAP = (
    ("invest_library_src", "/invest_library.html"),
    ("invest_src", "/invest"),
    ("study_src", "/study"),
    ("music_src", "/music"),
    ("shift_src", "/shift"),
)


def _route_for_file(fp) -> str:
    """261226 kr2: 파일 하나 → 소속 화면 라우트 하나(없으면 '').

    옛 방식은 `k in s` 부분문자열 매칭이라 invest_src/modules/43-study-match.js 가
    /study 와 /invest 두 라우트에 동시 매칭됐고, 매칭 0 이면 홈('/') 폴백으로
    공용 css/js 변경이 홈 결함에 걸렸다. 디렉터리 → 파일명 완전일치 → 최장 키 하나 순.
    """
    s = str(fp).replace("\\", "/").lower()
    for d, rt in _UI_ROUTE_DIR_MAP:
        if ("/" + d + "/") in s or s.startswith(d + "/"):
            return rt
    bn = Path(s).name
    stem = bn[:-5] if bn.endswith(".html") else bn
    if stem in UI_ROUTE_MAP:
        return UI_ROUTE_MAP[stem]
    if bn in UI_ROUTE_MAP:
        return UI_ROUTE_MAP[bn]
    keys = [k for k in UI_ROUTE_MAP if k in s]
    if keys:
        return UI_ROUTE_MAP[max(keys, key=len)]
    return ""

ZERO_WIDTH_RE = re.compile(r"[\u200b\u200c\u200d\ufeff]")
CONTAMINATION_RULES: list[tuple[str, re.Pattern[str]]] = [
    ("산안산기", re.compile(r"산안산기")),
    ("산업안전", re.compile(r"산업\s*안전")),
    ("건설안전", re.compile(r"건설\s*안전")),
    ("위험물", re.compile(r"위험물")),
    ("플랜_오염", re.compile(r"플랜(?!(지|저))")),
]
TICKER_BIND_RE = re.compile(
    r"""data-ticker\s*=\s*["'](?P<ticker>[A-Z0-9.\-]{1,10})["'][^>]{0,200}?data-bind\s*=\s*["'](?P<bind>[^"']+)["']""",
    re.IGNORECASE,
)

HTML_BAN_KEYWORDS: dict[str, tuple[str, ...]] = {
    "music.html": ("N100", "서버 곡 수", "localhost:8082"),
    "study.html": ("전기기초", "교번 다이아", "매수 신호"),
}

# 261227-301 REFS_3GATE_V1: 신규 티켓 wire_target + REFS>0 실배선 3단 게이트
#   - 기존 자산 동결(할아버지): state/baseline_refs0_20261227.json + 생성시각 cutoff 이전 티켓은 면제
#   - 신규 티켓: wire_target(라이브 연결 1곳+)과 대상 모듈 REFS>0(또는 wire_verify 증거) 필수
#   - observe_only 기본 → 연속 2클린사이클 뒤 자동 hard_fail 승격 · 통과율<20%(10표본+) 자동 강등
#   - 롤백(1초): REFS_3GATE_V1=0 · 모드 강제: REFS_3GATE_MODE=warn|enforce
#   - 상태: state/refs_gate_state.json · 기준선: state/baseline_refs0_20261227.json
REFS_GATE_ENV = "REFS_3GATE_V1"
REFS_GATE_MODE_ENV = "REFS_3GATE_MODE"
REFS_GATE_RULE_ID = "REFS_3GATE"
REFS_GATE_STATE_PATH = HERMES / "state/refs_gate_state.json"
REFS_GATE_BASELINE_PATH = HERMES / "state/baseline_refs0_20261227.json"
REFS_GATE_CACHE_PATH = HERMES / "state/refs_gate_cache.json"
REFS_GATE_LEGACY_CUTOFF = "2026-12-27T15:00:00+09:00"
REFS_GATE_MIN_CLEAN_CYCLES = 2
REFS_GATE_DEMOTE_FLOOR = 0.20
REFS_GATE_DEMOTE_MIN_SAMPLES = 10
REFS_GATE_HISTORY_WINDOW = 20
REFS_GATE_CACHE_TTL = 900
REFS_GATE_CODE_EXT = (".py", ".sh", ".js", ".html", ".css")
REFS_GATE_SMOKE_TID_RE = re.compile(r"(SMOKE|CANARY|-TEST|_TEST)", re.I)


def _flag_enabled(env_name: str) -> bool:
    """롤백 플래그(*_V1=0/false/no/off)가 꺼져 있지 않으면 True."""
    return str(os.environ.get(env_name, "1")).strip().lower() not in ("0", "false", "no", "off")


def _pattern_gate_enabled() -> bool:
    """QA_PATTERN_GATE_V1=0 이면 6대 불편 패턴 게이트를 즉시 롤백(비활성)한다."""
    return _flag_enabled(ROLLBACK_ENV)


def _auto_patterns_enabled() -> bool:
    """AUTO_PATTERNS_V1=0 이면 33탄 4대 자동탐지·청소·승격 확장을 즉시 롤백(비활성)한다."""
    return _flag_enabled(AUTO_PATTERNS_ENV)


def verify_themis_receipt(ticket_meta: dict) -> tuple[bool, str]:
    """[THEMIS_EVIDENCE_V1] 261227 W1-P2 거짓 완료 차단 증거 영수증 커널 (롤백: THEMIS_EVIDENCE_V1=0).
    - verify_rc 가 적혀 있으면 0 만 허용(REJECT_NONZERO_RC).
    - evidence_path 가 적혀 있으면 실존·비어있지 않음 필수(REJECT_MISSING_EVIDENCE / REJECT_EMPTY_EVIDENCE).
    - verify_rc·evidence_path 가 비어 있으면 통과(기존 verify_cmd·mtime 검사가 담당)."""
    if os.environ.get("THEMIS_EVIDENCE_V1", "1") == "0":
        return True, "bypass"
    if not isinstance(ticket_meta, dict):
        return True, "OK"
    raw_rc = ticket_meta.get("verify_rc")
    if raw_rc is not None and str(raw_rc).strip() != "":
        try:
            if int(str(raw_rc).strip()) != 0:
                return False, "REJECT_NONZERO_RC"
        except ValueError:
            return False, "REJECT_NONZERO_RC"
    ev_path = str(ticket_meta.get("evidence_path") or "").strip()
    if ev_path and ev_path not in ("없음", "none", "None", "-"):
        p = Path(os.path.expanduser(ev_path))
        if not p.exists():
            return False, "REJECT_MISSING_EVIDENCE"
        if p.is_file() and p.stat().st_size <= 0:
            return False, "REJECT_EMPTY_EVIDENCE"
        if p.is_dir() and not any(ch.is_file() and ch.stat().st_size > 0 for ch in p.iterdir()):
            return False, "REJECT_EMPTY_EVIDENCE"
        # 261227 muse2: 검사 숫자 없는 텍스트 영수증 차단(규칙 완화 아님, 롤백 THEMIS_EVIDENCE_V1=0)
        _text_suffixes = {"", ".txt", ".md", ".log", ".json", ".jsonl", ".csv", ".out", ".err", ".text"}
        _candidates = [p] if p.is_file() else [ch for ch in p.iterdir() if ch.is_file() and ch.stat().st_size > 0]
        _text_files = [c for c in _candidates if c.suffix.lower() in _text_suffixes]
        if _text_files and len(_text_files) == len(_candidates):
            _has_digit = False
            for _tf in _text_files[:20]:
                try:
                    _chunk = _tf.read_bytes()[:262144].decode("utf-8", "ignore")
                except OSError:
                    continue
                if any(ch.isdigit() for ch in _chunk):
                    _has_digit = True
                    break
            if not _has_digit:
                return False, "REJECT_NO_CHECK_NUMBER"
    return True, "OK"


def _parse_iso_ts(val: str) -> float | None:
    s = str(val or "").strip()
    if not s:
        return None
    try:
        return datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except Exception:
        return None


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        os.kill(pid, 0)
        return True
    except OSError:
        return False


def _move_to_archive(src: Path, archive_dir: Path) -> Path:
    archive_dir.mkdir(parents=True, exist_ok=True)
    dst = archive_dir / src.name
    if dst.exists():
        dst = archive_dir / f"{src.stem}_{int(time.time())}{src.suffix}"
    shutil.move(str(src), str(dst))
    return dst


def normalize_for_scan(text: str) -> str:
    nfkc = unicodedata.normalize("NFKC", str(text or ""))
    return ZERO_WIDTH_RE.sub("", nfkc)


def check_study_domain_contamination(
    text: str,
    item_id: str = "unknown",
    allow_generic_hazard_phrase: bool = False,
) -> dict:
    """공부앱 1493제 과목 오염 탐지(NFKC+제로폭 정규화, 플랜지/플랜저 오탐 방지)."""
    if not _auto_patterns_enabled():
        return {"status": "SKIPPED", "reason": f"{AUTO_PATTERNS_ENV}=0", "hits": []}
    norm = normalize_for_scan(text)
    hits: list[dict[str, str]] = []
    for label, pattern in CONTAMINATION_RULES:
        for match in pattern.finditer(norm):
            start = max(0, match.start() - 10)
            end = min(len(norm), match.end() + 14)
            snippet = norm[start:end].replace("\n", " ")
            if label == "위험물" and allow_generic_hazard_phrase:
                if not re.search(r"위험물\s*(기능사|산업기사|기사|안전관리법)", norm[start:end]):
                    continue
            hits.append({"rule": label, "matched": match.group(0), "snippet": snippet})
    if hits:
        rules = ", ".join(sorted({h["rule"] for h in hits}))
        return {
            "status": "REJECT_WITH_REASON",
            "item_id": item_id,
            "reason": f"타 과목 오염 키워드 탐지({len(hits)}건): {rules}",
            "hits": hits,
        }
    return {"status": "PASS", "item_id": item_id, "hits": []}


def check_ticker_price_consistency(
    snapshots: list[dict] | tuple[dict, ...],
    pairs: tuple[tuple[str, str], ...] = (("SOXL", "XLK"),),
) -> dict:
    """투자앱 수치 모순·0.00·미집계 0점 뭉개기 차단(휴장일 0.00% 단독은 Soft Warn)."""
    if not _auto_patterns_enabled():
        return {"status": "SKIPPED", "reason": f"{AUTO_PATTERNS_ENV}=0", "hard_fails": [], "soft_warns": []}

    hard_fails: list[dict] = []
    soft_warns: list[dict] = []

    for snap in snapshots:
        ts = str(snap.get("ts", "unknown"))
        tickers = snap.get("tickers", {})
        if not isinstance(tickers, dict):
            hard_fails.append({"ts": ts, "rule": "invalid_tickers_schema"})
            continue

        for sym, row in tickers.items():
            if not isinstance(row, dict):
                continue
            price = row.get("price")
            pct = row.get("change_pct")
            if str(price).strip() == "미집계" or str(pct).strip() == "미집계":
                hard_fails.append({"ts": ts, "ticker": sym, "rule": "unaggregated_value", "value": "미집계"})
                continue
            try:
                p_val = float(price)
            except (TypeError, ValueError):
                hard_fails.append({"ts": ts, "ticker": sym, "rule": "non_numeric_price", "value": price})
                continue
            if p_val != p_val or p_val <= 0.0:
                hard_fails.append({"ts": ts, "ticker": sym, "rule": "zero_or_nan_price", "value": p_val})

        for left, right in pairs:
            if left not in tickers or right not in tickers:
                continue
            l_row, r_row = tickers[left], tickers[right]
            try:
                l_price = float(l_row.get("price"))
                r_price = float(r_row.get("price"))
                l_pct = float(l_row.get("change_pct"))
                r_pct = float(r_row.get("change_pct"))
            except (TypeError, ValueError):
                hard_fails.append({"ts": ts, "pair": [left, right], "rule": "pair_non_numeric"})
                continue
            if l_price == r_price and l_pct == r_pct and l_price > 0.0:
                hard_fails.append({
                    "ts": ts, "pair": [left, right],
                    "rule": "identical_price_and_change_pct",
                    "price": l_price, "change_pct": l_pct,
                })
            elif l_pct == r_pct and l_pct != 0.0:
                soft_warns.append({
                    "ts": ts, "pair": [left, right],
                    "rule": "identical_nonzero_change_pct",
                    "change_pct": l_pct,
                })

    if len(snapshots) >= 2:
        for left, right in pairs:
            streak = 0
            for snap in snapshots:
                tickers = snap.get("tickers", {})
                if left not in tickers or right not in tickers:
                    streak = 0
                    continue
                try:
                    l_pct = float(tickers[left].get("change_pct"))
                    r_pct = float(tickers[right].get("change_pct"))
                except (TypeError, ValueError):
                    streak = 0
                    continue
                streak = (streak + 1) if (l_pct == r_pct and l_pct != 0.0) else 0
                if streak >= 2:
                    hard_fails.append({
                        "pair": [left, right],
                        "rule": "consecutive_identical_nonzero_change_pct",
                        "streak": streak,
                    })
                    break

    return {
        "status": "REJECT_WITH_REASON" if hard_fails else "PASS",
        "hard_fails": hard_fails,
        "soft_warns": soft_warns,
    }


def check_html_static_binding_collisions(html_text: str) -> dict:
    """서로 다른 티커가 동일 data-bind 속성을 참조하는 정적 바인딩 충돌 검사."""
    if not _auto_patterns_enabled():
        return {"status": "SKIPPED", "reason": f"{AUTO_PATTERNS_ENV}=0", "collisions": []}
    bind_to_tickers: dict[str, set[str]] = {}
    for match in TICKER_BIND_RE.finditer(html_text):
        ticker = match.group("ticker").upper()
        bind = match.group("bind").strip()
        bind_to_tickers.setdefault(bind, set()).add(ticker)
    collisions = [
        {"bind": bind, "tickers": sorted(syms)}
        for bind, syms in bind_to_tickers.items()
        if len(syms) >= 2
    ]
    return {
        "status": "REJECT_WITH_REASON" if collisions else "PASS",
        "collisions": collisions,
    }


def check_app_routes_and_hold_isolation(
    app_base_url: str = "http://127.0.0.1:8082",
    queue_root: Path = QUEUE_ROOT,
    stale_hours: float = 24.0,
    timeout_sec: float = 3.0,
) -> dict:
    """5대 앱 라우트 404 및 보류/ 장기 방치 P0 앱 티켓 고립 경보."""
    if not _auto_patterns_enabled():
        return {"status": "SKIPPED", "reason": f"{AUTO_PATTERNS_ENV}=0"}

    route_errors: list[dict] = []
    for route in APP_ISOLATION_ROUTES:
        url = app_base_url.rstrip("/") + route
        try:
            req = urllib.request.urlopen(url, timeout=timeout_sec)
            if req.status >= 400:
                route_errors.append({"route": route, "status": req.status})
        except urllib.error.HTTPError as exc:
            route_errors.append({"route": route, "status": exc.code})
        except Exception as exc:
            route_errors.append({"route": route, "status": "ERR", "detail": str(exc)[:80]})

    stale_p0_holds: list[dict] = []
    hold_dir = queue_root / "보류"
    now_ts = time.time()
    if hold_dir.exists():
        for md in sorted(hold_dir.glob("*.md")):
            try:
                age_h = (now_ts - md.stat().st_mtime) / 3600.0
                if age_h < stale_hours:
                    continue
                head = md.read_text(encoding="utf-8", errors="ignore")[:1200]
            except OSError:
                continue
            is_p0 = bool(re.search(r"(?i)\bP0\b", md.name) or re.search(r"(?im)^priority\s*:\s*P0\b", head))
            is_app = bool(re.search(r"(앱|music|study|invest|shift|watch|MW-P0|ISOLATION)", md.name + "\n" + head, re.I))
            if is_p0 and is_app:
                stale_p0_holds.append({"ticket": md.name, "age_hours": round(age_h, 1)})

    has_issue = bool(route_errors or stale_p0_holds)
    return {
        "status": "WARN" if has_issue else "PASS",
        "route_errors": route_errors,
        "stale_p0_holds": stale_p0_holds,
    }


def run_auto_cleanup(
    apply: bool = False,
    queue_root: Path = QUEUE_ROOT,
    logs_dir: Path = LOGS,
    extra_dirs: tuple[Path, ...] = (HERMES / "tmp", Path.home() / "work_staging/gemini_2"),
    now_ts: float | None = None,
) -> dict:
    """33탄 자동 청소: (1) 선행 완료된 고아 보류 구출 (2) 60분+ 좀비 락 회수 (3) 7일 지난 임시 로그·스샷·백업 _archive/ 안전 이동."""
    if not _auto_patterns_enabled():
        return {"enabled": False, "rollback": f"{AUTO_PATTERNS_ENV}=0"}

    now = now_ts if now_ts is not None else time.time()
    hold_dir = queue_root / "보류"
    wait_dir = queue_root / "대기"
    done_dirs = (queue_root / "완료", queue_root / "완료_아카이브")
    archive_root = queue_root / "_archive"

    done_ids: set[str] = set()
    for dd in done_dirs:
        if dd.exists():
            for p in dd.rglob("*.md"):
                stem = p.stem
                done_ids.add(stem)
                if "_" in stem:
                    done_ids.add(stem.split("_", 1)[0])

    rescued_holds: list[dict] = []
    if hold_dir.exists():
        for md in sorted(hold_dir.glob("*.md")):
            try:
                head = md.read_text(encoding="utf-8", errors="ignore")[:2000]
            except OSError:
                continue
            if re.search(r"(?im)^no_reclaim\s*:\s*true\b", head):
                continue
            deps: list[str] = []
            for key in ("depends_on", "parent", "blocked_by"):
                m = re.search(rf"(?im)^{key}\s*:\s*(.+)$", head)
                if m:
                    raw = m.group(1).strip().strip("[]")
                    for tok in re.split(r"[,\s]+", raw):
                        tok = tok.strip().strip('"').strip("'")
                        if tok and tok.lower() not in ("none", "null", "-", "없음"):
                            deps.append(tok)
            if deps and all(d in done_ids for d in deps):
                item = {"file": md.name, "deps": deps, "moved": False}
                if apply:
                    wait_dir.mkdir(parents=True, exist_ok=True)
                    dst = wait_dir / md.name
                    if not dst.exists():
                        shutil.move(str(md), str(dst))
                        item["moved"] = True
                rescued_holds.append(item)

    reclaimed_locks: list[dict] = []
    lock_dirs = [queue_root / ".claim_locks", queue_root]
    for ldir in lock_dirs:
        if not ldir.exists():
            continue
        for lk in sorted(ldir.glob("*.lock")):
            try:
                st = lk.stat()
            except OSError:
                continue
            age_sec = now - st.st_mtime
            if age_sec < 3600:
                continue
            pid_val = 0
            try:
                txt = lk.read_text(encoding="utf-8", errors="ignore").strip()
                m_pid = re.search(r"\b(\d{2,7})\b", txt)
                if m_pid:
                    pid_val = int(m_pid.group(1))
            except OSError:
                pass
            if pid_val and _pid_alive(pid_val):
                continue
            rec = {"lock": str(lk), "age_min": int(age_sec // 60), "archived": False}
            if apply:
                _move_to_archive(lk, archive_root / "locks")
                rec["archived"] = True
            reclaimed_locks.append(rec)

    archived_temps: list[dict] = []
    cutoff = now - (7 * 86400)
    scan_dirs = [logs_dir, *extra_dirs]
    for sdir in scan_dirs:
        if not sdir.exists():
            continue
        for f in sorted(sdir.iterdir()):
            if not f.is_file():
                continue
            name = f.name
            is_temp = (
                name.endswith(".tmp")
                or ".bak_" in name
                or name.endswith(".bak")
                or (name.endswith(".png") and name.startswith(("verify_", "shot_", "tmp_")))
            )
            if not is_temp:
                continue
            try:
                if f.stat().st_mtime > cutoff:
                    continue
            except OSError:
                continue
            rec = {"file": str(f), "archived": False}
            if apply:
                _move_to_archive(f, sdir / "_archive")
                rec["archived"] = True
            archived_temps.append(rec)

    return {
        "enabled": True,
        "apply": apply,
        "rescued_holds": rescued_holds,
        "reclaimed_locks": reclaimed_locks,
        "archived_temps": archived_temps,
        "summary": {
            "orphan_holds": len(rescued_holds),
            "zombie_locks": len(reclaimed_locks),
            "old_temps": len(archived_temps),
        },
    }


def _detect_token_leak_signals(
    events_log: Path = EVENTS_LOG_PATH,
    complaints_dir: Path = COMPLAINTS_DIR,
) -> dict:
    """33탄 0토큰 토큰누수 탐지: 2연속 재선점, 불만함 2회+ 반복, 10분 내 중복 핑."""
    consec_reclaims: list[str] = []
    dup_pings: list[str] = []
    complaint_repeats: list[str] = []

    if events_log.exists():
        try:
            lines = events_log.read_text(encoding="utf-8", errors="ignore").splitlines()[-4000:]
        except OSError:
            lines = []
        claim_streak: dict[str, int] = {}
        recent_pings: dict[tuple[str, str, str], float] = {}
        for idx, line in enumerate(lines, 1):
            if not line.strip():
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue
            if not isinstance(ev, dict):
                continue
            etype = str(ev.get("event") or ev.get("type") or ev.get("action") or "").lower()
            tid = str(ev.get("ticket_id") or ev.get("id") or "").strip()
            if tid:
                if "claim" in etype or "reclaim" in etype:
                    claim_streak[tid] = claim_streak.get(tid, 0) + 1
                    if claim_streak[tid] >= 2 and tid not in consec_reclaims:
                        consec_reclaims.append(tid)
                elif "done" in etype or "완료" in etype:
                    claim_streak[tid] = 0

            msg = str(ev.get("msg") or ev.get("text") or ev.get("message") or "").strip()
            sender = str(ev.get("from") or ev.get("sender") or ev.get("who") or "").strip()
            target = str(ev.get("to") or ev.get("topic") or "").strip()
            ts = _parse_iso_ts(str(ev.get("ts") or ev.get("timestamp") or ""))
            if msg and ts is not None and ("ping" in etype or "publish" in etype or "send" in etype or target):
                key = (sender, target, msg[:60])
                prev_ts = recent_pings.get(key)
                if prev_ts is not None and 0 <= (ts - prev_ts) <= 600:
                    dup_pings.append(f"{sender}->{target}:{msg[:24]}@L{idx}")
                recent_pings[key] = ts

    if complaints_dir.exists():
        topic_buckets: dict[str, list[str]] = {}
        for md in sorted(complaints_dir.glob("*.md")):
            if md.name in ("README_작성규칙.md", "수집요약.md"):
                continue
            parts = md.stem.split("_", 3)
            topic = parts[-1] if len(parts) >= 3 else md.stem
            norm = re.sub(r"[^가-힣a-z0-9]", "", topic.lower())[:12] or md.stem[:12]
            topic_buckets.setdefault(norm, []).append(md.name)
        for norm, files in topic_buckets.items():
            if len(files) >= 2:
                complaint_repeats.append(f"{norm}({len(files)}건)")

    return {
        "consecutive_reclaims": consec_reclaims[:20],
        "dup_pings_10m": dup_pings[:20],
        "complaint_repeats_2plus": complaint_repeats[:20],
    }


def sync_pain_patterns(
    complaints_dir: Path = COMPLAINTS_DIR,
    miss_log: Path = QA_MISS_LOG_PATH,
    bypass_log: Path = BYPASS_LOG,
    out_path: Path = PAIN_PATTERNS_PATH,
    events_log: Path = EVENTS_LOG_PATH,
) -> dict:
    """불만함·QA 반송·토큰누수 로그에서 2회 이상 반복되는 패턴을 0토큰으로 집계해 pain_patterns.json에 승격한다."""
    rules = [
        ("fake_done_401", "가짜완료/401/빈화면", ["401", "빈 화면", "빈 본문", "가짜 완료", "무응답", "더미"]),
        ("jinri_1493_contamination", "진리 1493제 과목 오염", ["1493", "1,493", "산안산기", "산업안전", "플랜", "오염", "혼입"]),
        ("invest_data_contradiction", "종목 동일 수치 모순/0.00 오표시", ["SOXL", "XLK", "동일 수치", "0.00", "모순"]),
        ("inline_style_dup", "인라인 스타일 중복/모듈 우회", ["인라인", "<style>", "common_design_v2", "zr_modules", "복붙"]),
        ("mobile_390_touch_kbd", "모바일 390px/터치/키보드 깨짐", ["390px", "가로스크롤", "badge_wrap", "dup_num", "long_list", "버튼 클릭 실패", "단축키", "탭 없음"]),
        ("silent_except_pass", "침묵 예외(except: pass)/오탐/과잠금", ["except", "오탐", "게이트", "반려", "과잠금", "화이트리스트", "구조 축소"]),
        ("missing_rollback_flag", "롤백 플래그 누락/세션·메타 반복", ["롤백", "_V1=0", "선점", "FILES_META_MISSING", "세션", "502", "timeout"]),
        ("ui_script_or_http_err", "화면 스크립트/요청 4xx·5xx/404", ["화면 스크립트 오류", "요청 4xx/5xx", "img_404", "이미지404", "404"]),
        ("token_leak_reclaim_ping", "2연속 재선점/10분 내 중복 핑", ["재선점", "중복 핑", "dup_ping", "reclaim"]),
    ]
    counts: dict[str, int] = {k: 0 for k, _, _ in rules}
    sources: dict[str, list[str]] = {k: [] for k, _, _ in rules}

    def _scan_text(txt: str, src: str) -> None:
        low = txt.lower()
        for pid, _, kws in rules:
            if any(kw.lower() in low for kw in kws):
                counts[pid] += 1
                if len(sources[pid]) < 8 and src not in sources[pid]:
                    sources[pid].append(src)

    if complaints_dir.exists():
        for md in sorted(complaints_dir.glob("*.md")):
            if md.name in ("README_작성규칙.md", "수집요약.md"):
                continue
            try:
                _scan_text(md.read_text(encoding="utf-8", errors="ignore"), f"불만함/{md.name}")
            except Exception:
                continue

    if miss_log.exists():
        try:
            for idx, line in enumerate(miss_log.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if not line.strip():
                    continue
                _scan_text(line, f"qa_miss_log:L{idx}")
        except Exception:
            pass

    if bypass_log.exists():
        try:
            for idx, line in enumerate(bypass_log.read_text(encoding="utf-8", errors="ignore").splitlines(), 1):
                if not line.strip():
                    continue
                _scan_text(line, f"bypass_log:L{idx}")
        except Exception:
            pass

    token_leaks = {"consecutive_reclaims": [], "dup_pings_10m": [], "complaint_repeats_2plus": []}
    if _auto_patterns_enabled():
        token_leaks = _detect_token_leak_signals(events_log=events_log, complaints_dir=complaints_dir)
        for tid in token_leaks["consecutive_reclaims"]:
            counts["token_leak_reclaim_ping"] += 1
            if len(sources["token_leak_reclaim_ping"]) < 8:
                sources["token_leak_reclaim_ping"].append(f"2연속재선점:{tid}")
        for dp in token_leaks["dup_pings_10m"]:
            counts["token_leak_reclaim_ping"] += 1
            if len(sources["token_leak_reclaim_ping"]) < 8:
                sources["token_leak_reclaim_ping"].append(f"중복핑10m:{dp}")

    patterns = []
    for pid, label, kws in rules:
        cnt = counts[pid]
        patterns.append({
            "id": pid,
            "label": label,
            "count": cnt,
            "promoted": cnt >= 2,
            "gate_level": "hard" if cnt >= 2 else "watch",
            "keywords": kws,
            "sample_sources": sources[pid],
        })

    data = {
        "version": 2 if _auto_patterns_enabled() else 1,
        "generated_at": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
        "rollback_env": f"{ROLLBACK_ENV}=0 / {AUTO_PATTERNS_ENV}=0",
        "promote_threshold": 2,
        "promoted_count": sum(1 for p in patterns if p["promoted"]),
        "token_leak_signals": token_leaks,
        "patterns": patterns,
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return data

# 261221-408: 시험(합성) 실행이 실제 #총괄 알림으로 새지 않게 막는 스위치.
#  - 운영 경로(STATE_PATH/BYPASS_LOG)로 돌 때만 실제 알림을 낸다.
#  - 시험은 임시 state_path/bypass_log 를 넘기거나 DONE_EXIT_GATE_NO_NOTIFY=1 을 준다.
NO_NOTIFY_ENV = "DONE_EXIT_GATE_NO_NOTIFY"
SKIPPED_LOG = LOGS / "done_exit_gate_notify_skipped.jsonl"


def _same_path(a, b) -> bool:
    try:
        return Path(a).expanduser().resolve() == Path(b).expanduser().resolve()
    except Exception:
        return False


def _is_production_run(state_path, bypass_log) -> bool:
    """운영 경로(STATE_PATH·BYPASS_LOG)로 도는 실제 완료 검사인가."""
    return _same_path(state_path, STATE_PATH) and _same_path(bypass_log, BYPASS_LOG)


def _ticket_in_queue(ticket_path) -> bool:
    """티켓 파일이 실제 큐(백로그_큐) 안에 있는가. /tmp 합성 티켓이면 False."""
    if ticket_path is None:
        return True
    try:
        tp = Path(str(ticket_path))
        if "백로그_큐" in tp.parts:
            return True
        qr = os.environ.get("HERMES_QUEUE_ROOT", "").strip()
        if qr and str(tp).startswith(qr):
            return True
        return False
    except Exception:
        return False


def _notify_allowed(state_path, bypass_log, ticket_path=None) -> bool:
    """실제 #총괄 알림을 내도 되는가. 시험 자리면 False."""
    if str(os.environ.get(NO_NOTIFY_ENV, "")).strip().lower() in ("1", "true", "yes", "on"):
        return False
    if not _ticket_in_queue(ticket_path):
        return False
    return _is_production_run(state_path, bypass_log)


def _record_skipped_notify(gate_name: str, cnt: int, state_path, bypass_log) -> None:
    """시험이라 실제 알림을 보내지 않았음을 따로 남긴다(시험 증거용)."""
    try:
        SKIPPED_LOG.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
            "gate": gate_name,
            "count": cnt,
            "state_path": str(state_path),
            "bypass_log": str(bypass_log),
            "reason": "non-production run: real team alert suppressed",
        }
        with SKIPPED_LOG.open("a", encoding="utf-8") as fp:
            fp.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _resolve_files(raw_list: list[str]) -> list[Path]:
    seen: set[str] = set()
    out: list[Path] = []
    for raw in raw_list:
        for part in re.split(r"[,;\n]+", raw or ""):
            s = part.strip().strip('"').strip("'").strip("`")
            if not s or s in ("없음", "none", "None", "-") or "*" in s or "..." in s:
                continue
            p = Path(s)
            if p.is_absolute():
                rp = str(p)
                if rp not in seen:
                    seen.add(rp)
                    out.append(p)
                continue
            for base in (HERMES, HERMES / "scripts", DASH, Path.home()):
                cand = base / s
                if cand.exists():
                    rp = str(cand)
                    if rp not in seen:
                        seen.add(rp)
                        out.append(cand)
                    break
    return out


def _ui_files_changed_in_claim(files, meta):
    """261226-오탐수리: 이번 선점(claimed_at) 뒤에 실제로 바뀐 UI 파일만 돌려준다.

    티켓 머리말의 files/target_file 에 옛 UI 파일이 남아 있기만 해도
    UI_BEHAVIOR_GATE / ui_dynamic_gate 가 무변경 티켓을 반려하던 오탐(불만함 10건)을 막는다.
    claimed_at 이 없거나 파싱 실패면 기존대로 전체를 돌려준다(안전).
    """
    ca = str((meta or {}).get("claimed_at") or "").strip()
    if not ca:
        return list(files)
    try:
        from datetime import datetime as _dt
        t = _dt.fromisoformat(ca).timestamp()
    except Exception:
        return list(files)
    out = []
    for fp in files:
        try:
            if fp.exists() and fp.stat().st_mtime >= t - 2:
                out.append(fp)
        except OSError:
            pass
    return out


def _ui_ratchet_scope_files(files, meta, args_changed=""):
    """UI_RATCHET / 화면 검사 범위 필터 (롤백: UI_RATCHET_SCOPE_V1=0).

    화면 파일(.html/.css/.js) 중 ① changed_files(인자·머리말)에 있거나 ② 이번 선점 뒤
    실제 mtime 이 바뀐 파일만 UI 검사 대상으로 돌려준다. 화면 파일을 건드리지 않은
    티켓은 [] → 옛 target_file 잔재만으로 UI_RATCHET 반송되지 않는다.
    UI_RATCHET_SCOPE_V1=0 이면 기존(_ui_files_changed_in_claim) 그대로.
    """
    if not _flag_enabled("UI_RATCHET_SCOPE_V1"):
        return _ui_files_changed_in_claim(files, meta)
    screen = [fp for fp in files if fp.suffix.lower() in (".html", ".css", ".js")]
    if not screen:
        return []
    raw_changed = str(args_changed or (meta or {}).get("changed_files") or "").strip()
    if raw_changed:
        cset = {str(p) for p in _resolve_files([raw_changed])}
        if cset:
            return [fp for fp in screen if str(fp) in cset]
    return _ui_files_changed_in_claim(screen, meta)


def _is_app_file(p: Path) -> bool:
    sp = str(p)
    if p.suffix.lower() in (".html", ".js", ".css"):
        # 261225(완료게이트-1): *_src/template.html 은 빌드 전 원본 템플릿(인라인 <style> 다수)이라
        # 앱 화면 파일이 아니다 — 음악앱 검사(인라인 style 과다)가 교번앱 완료를 막던 오탐 제거
        if p.suffix.lower() == ".html" and p.name.lower() == "template.html" and "_src/" in sp.replace("\\", "/"):
            return False
        return True
    # 261223-FIX-GATE-ERR1: 순수 데이터 JSON(/dashboard/data/*.json, static/data/*.json 등)은
    # ui_dynamic_gate.py 브라우저 차단 대상에서 제외(.html/.js/.css 변경 시에만 실행).
    # JSON 유효성은 별도 json_parse 게이트가 검사한다.
    if p.suffix.lower() == ".json":
        return False
    # 2026-12-24 keyring_4: /dashboard/ 아래 .md/.txt/.csv/.log 문서는 앱 파일이 아니다
    if p.suffix.lower() in (".md", ".txt", ".csv", ".log"):
        return False
    return any(k in sp for k in ("/dashboard/", "server.py", "/routes/", "music_src", "study_src", "invest_src"))


def _notify_total_team(msg: str) -> None:
    try:
        tb = HERMES / "scripts/team_bus.py"
        if tb.exists():
            subprocess.run(
                ["python3", str(tb), "publish", "총괄팀", msg, "done_exit_hard_gate"],
                capture_output=True, text=True, timeout=3,
            )
    except Exception:
        pass


def _record_gate_event(gate_name: str, is_fail_or_bypass: bool,
                       state_path: Path = STATE_PATH,
                       bypass_log: Path = BYPASS_LOG,
                       ticket_path=None) -> bool:
    """동일 게이트 오탐/실패 2회 누적 시 #총괄 자동 알림 여부 반환.

    261221-408: 시험(비운영) 실행에서는 실제 알림을 보내지 않고
    done_exit_gate_notify_skipped.jsonl 에 한 줄만 남긴다.
    """
    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        st = json.loads(state_path.read_text(encoding="utf-8")) if state_path.exists() else {}
    except Exception:
        st = {}
    cnt = int(st.get(gate_name, 0))
    if is_fail_or_bypass:
        cnt += 1
        st[gate_name] = cnt
    else:
        st[gate_name] = 0
    try:
        state_path.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception:
        pass
    if is_fail_or_bypass and cnt >= 2 and cnt % 2 == 0:
        msg = f"[GATE1 경고 · #총괄] '{gate_name}' 게이트 실패/우회 {cnt}회 누적 — 규칙 완화/점검 필요"
        if not _notify_allowed(state_path, bypass_log, ticket_path):
            _record_skipped_notify(gate_name, cnt, state_path, bypass_log)
            return False
        _notify_total_team(msg)
        return True
    return False


def _check_pain_patterns(files: list[Path], meta: dict) -> tuple[bool, list[str]]:
    """6대 불편 패턴 정적 하드 게이트 (0토큰, QA_PATTERN_GATE_V1=0 으로 롤백)."""
    if not _pattern_gate_enabled():
        return True, [f"[GATE1 정보] {ROLLBACK_ENV}=0 롤백 모드 — 6대 패턴 게이트 건너뜀"]
    msgs: list[str] = []
    failed = False
    for fp in files:
        if not fp.exists() or not fp.is_file():
            continue
        suf = fp.suffix.lower()
        name_low = fp.name.lower()
        path_low = str(fp).lower()
        try:
            txt = fp.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue

        # 패턴 2: 진리 1493제 과목 오염 (33탄 정밀화: NFKC/제로폭 정규화 + 플랜지/플랜저 오탐 방지)
        if any(k in path_low for k in ("jinri", "진리", "1493", "study_src", "textbook", "study.html")) and suf in (".json", ".py", ".js", ".md", ".html"):
            if not name_low.startswith(("verify_", "test_", "qa_")) and fp.name not in ("done_exit_hard_gate.py", "app_deep_qa.py"):
                if _auto_patterns_enabled():
                    res_study = check_study_domain_contamination(txt, item_id=fp.name)
                    if res_study.get("status") == "REJECT_WITH_REASON":
                        failed = True
                        msgs.append(f"[GATE1 차단 · REJECT_WITH_REASON] 진리 1493제 과목 오염({fp.name}): {res_study.get('reason')}")
                else:
                    for bad_kw in ("산안산기", "산업안전산업기사"):
                        if bad_kw in txt:
                            failed = True
                            msgs.append(f"[GATE1 차단 · REJECT_WITH_REASON] 진리 1493제 과목 오염 의심({fp.name}): '{bad_kw}' 혼입")
                            break

        # 패턴 2-B: invest.html 정적 티커 바인딩 충돌 차단
        if name_low == "invest.html" and _auto_patterns_enabled():
            res_bind = check_html_static_binding_collisions(txt)
            if res_bind.get("status") == "REJECT_WITH_REASON":
                failed = True
                msgs.append(f"[GATE1 차단 · REJECT_WITH_REASON] invest.html 정적 바인딩 충돌: {res_bind.get('collisions')}")

        # 패턴 3: 인라인 스타일 중복 및 공통 모듈(common_design_v2/zr_modules) 우회
        if suf == ".html" and _is_app_file(fp) and len(txt) > 4000:
            styles = re.findall(r"<style\b[^>]*>(.*?)</style>", txt, flags=re.I | re.S)
            style_len = sum(len(s) for s in styles)
            if style_len > 8000 and (style_len / max(1, len(txt))) > 0.45:
                if "common_design_v2" not in txt and "zr_modules" not in txt:
                    failed = True
                    msgs.append(f"[GATE1 차단 · REJECT_WITH_REASON] 인라인 <style> 과다({fp.name}: {style_len}B, {int(style_len*100/len(txt))}%) + 공통 모듈 미참조")

        # 패턴 4: 390px 모바일 가로 넘침 유발 고정폭 정적 감지
        if suf in (".html", ".css") and _is_app_file(fp):
            if re.search(r"(?<![a-z-])width\s*:\s*(?:[5-9]\d{2}|\d{4})px\b", txt) and "max-width" not in txt and "@media" not in txt:
                failed = True
                msgs.append(f"[GATE1 차단 · REJECT_WITH_REASON] 390px 모바일 깨짐 위험({fp.name}): 반응형(max-width/@media) 없는 500px+ 고정폭")

        # 패턴 5: 침묵 예외(bare except: pass) 차단
        if suf == ".py":
            if re.search(r"^\s*except\s*:\s*(?:#[^\n]*)?(?:\n\s*pass\b|pass\b)", txt, flags=re.M):
                failed = True
                msgs.append(f"[GATE1 차단 · REJECT_WITH_REASON] 침묵 예외(bare except: pass) 금지({fp.name})")

        # 패턴 6: 게이트/모니터/동기화 신규 스크립트 롤백 플래그(*_V1=0 / env) 누락
        if suf == ".py" and any(k in name_low for k in ("gate", "qa_", "sync_", "monitor", "router")):
            if not name_low.startswith(("verify_", "test_")) and "_V1" not in txt and "os.environ.get" not in txt and "getenv" not in txt:
                failed = True
                msgs.append(f"[GATE1 차단 · REJECT_WITH_REASON] 롤백 플래그(*_V1=0 / env 스위치) 누락({fp.name})")

    return (not failed), msgs


def _extract_html_body_text(html: str) -> str:
    """HTML body 내부의 실제 표시 텍스트만 추출한다(<script>/<style>/주석/태그 제외)."""
    m = re.search(r"<body\b[^>]*>(.*)</body>", html, flags=re.I | re.S)
    body = m.group(1) if m else html
    body = re.sub(r"<script\b[^>]*>.*?</script>", " ", body, flags=re.I | re.S)
    body = re.sub(r"<style\b[^>]*>.*?</style>", " ", body, flags=re.I | re.S)
    body = re.sub(r"<!--.*?-->", " ", body, flags=re.S)
    body = re.sub(r"<[^>]+>", " ", body)
    return re.sub(r"\s+", " ", body)


def check_html_ban_keywords(files: list[Path]) -> tuple[bool, list[str]]:
    """HTML 배포 전 금지 키워드 스캔(body 텍스트 기준, 0토큰)."""
    errs: list[str] = []
    for fp in files:
        if not fp.exists() or not fp.is_file():
            continue
        kws = HTML_BAN_KEYWORDS.get(fp.name.lower())
        if not kws:
            continue
        try:
            html = fp.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        body_txt = _extract_html_body_text(html)
        hits = [kw for kw in kws if kw in body_txt]
        if hits:
            errs.append(f"[GATE1 차단 · {HTML_BAN_SCAN_ENV}] {fp.name} 본문 금지 키워드 검출: {', '.join(hits)}")
    return (not errs), errs


def _parse_ui_issue(issue_str: str) -> tuple[str, str, float]:
    """UI 동적 게이트 이슈 문자열을 (이슈키, 지표종류, 수치)로 정규화한다."""
    s = str(issue_str or "").strip()
    key = s.split("(", 1)[0].strip() or s
    m_cls = re.search(r"CLS=([\d.]+)", s)
    if m_cls:
        return key, "cls", float(m_cls.group(1))
    m_muts = re.search(r"\((\d+)회", s)
    if key == "무조작깜빡임" and m_muts:
        return key, "muts", float(m_muts.group(1))
    m_cnt = re.search(r"\((\d+)(?:개|건|곳|장)", s)
    if m_cnt:
        return key, "count", float(m_cnt.group(1))
    return key, "bool", 1.0


def evaluate_ui_ratchet(
    scan_out: dict,
    baseline_path: Path | None = None,
) -> tuple[bool, list[str], dict | None]:
    """수정 전(Baseline) 대비 신규 UI 결함/회귀가 없을 때만 통과시키는 래칫 판정."""
    if not isinstance(scan_out, dict) or not scan_out.get("canary_ok"):
        return False, ["UI 카나리아 자가검증 실패"], None

    bp = baseline_path or Path(os.environ.get("UI_GATE_BASELINE_PATH") or UI_GATE_BASELINE_DEFAULT)
    baseline: dict = {"routes": {}}
    if bp.exists():
        try:
            loaded = json.loads(bp.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                baseline = loaded
        except Exception:
            baseline = {"routes": {}}

    base_routes = baseline.setdefault("routes", {})
    regressions: list[str] = []
    ratchet_notes: list[str] = []
    baseline_changed = False
    baseline_total = 0

    for route, rinfo in (scan_out.get("routes") or {}).items():
        cur_raw = list((rinfo or {}).get("issues") or [])
        base_entry = base_routes.get(route) or {}
        base_raw = list(base_entry.get("issues") or [])
        baseline_total += len(base_raw)

        cur_map: dict[str, tuple[str, float, str]] = {}
        for item in cur_raw:
            k, kind, val = _parse_ui_issue(item)
            cur_map[k] = (kind, val, str(item))

        base_map: dict[str, tuple[str, float, str]] = {}
        for item in base_raw:
            k, kind, val = _parse_ui_issue(item)
            base_map[k] = (kind, val, str(item))

        for k, (kind, val, raw_s) in cur_map.items():
            # 261227-CLS-GATE: 흔들림 0.05 이상은 기준선에 있어도 완료 차단(건드린 화면만 검사됨)
            if kind == "cls":
                regressions.append(f"{route}:{raw_s}(흔들림기준 0.05)")
                continue
            if k not in base_map:
                regressions.append(f"{route}:{raw_s}")
                continue
            _, b_val, _ = base_map[k]
            if kind == "count" and val > b_val:
                regressions.append(f"{route}:{raw_s}(기준선 {int(b_val)})")
            elif kind == "cls" and val > b_val + 0.02:
                regressions.append(f"{route}:{raw_s}(기준선 {b_val:.4f})")
            elif kind == "muts" and val > b_val + 3:
                regressions.append(f"{route}:{raw_s}(기준선 {int(b_val)})")

        new_base_raw: list[str] = []
        route_improved = False
        for k, (kind, b_val, b_raw) in base_map.items():
            if k not in cur_map:
                ratchet_notes.append(f"{route}:{k} 해소")
                route_improved = True
                continue
            c_kind, c_val, c_raw = cur_map[k]
            if c_kind == "count" and c_val < b_val:
                new_base_raw.append(c_raw)
                ratchet_notes.append(f"{route}:{k} {int(b_val)}->{int(c_val)}")
                route_improved = True
            else:
                new_base_raw.append(b_raw)

        if route_improved:
            base_routes[route] = {"issues": new_base_raw}
            baseline_changed = True

    if regressions:
        return False, regressions, None

    updated = None
    if baseline_changed:
        baseline["updated_at"] = datetime.now().strftime("%Y-%m-%dT%H:%M:%S+09:00")
        updated = baseline

    info = [f"기준선 대비 신규 결함 0건(기존 기준선 {baseline_total}건, 래칫 개선 {len(ratchet_notes)}건)"]
    if ratchet_notes:
        info.append("개선: " + ", ".join(ratchet_notes[:5]))
    return True, info, updated


def check_ui_behavior_numbers(text: str) -> tuple[bool, list[str]]:
    """UI 행동시험 숫자(눌림 X/Y, 콘솔 N, 넘침 N) 확인 훅."""
    src = str(text or "")
    errs: list[str] = []

    m_btn = re.search(r"(?:눌림|눌린(?:수)?)\s*[:=]?\s*(\d+)\s*/\s*(\d+)", src)
    if not m_btn:
        errs.append("UI 행동시험 숫자 누락: 눌림 X/Y")
    else:
        pressed, total = int(m_btn.group(1)), int(m_btn.group(2))
        if total <= 0:
            errs.append(f"UI 행동시험 전체 버튼 수 0: {pressed}/{total}")
        elif pressed < total:
            errs.append(f"UI 행동시험 버튼 미통과: 눌림 {pressed}/{total}")

    m_con = re.search(r"콘솔(?:\s*오류)?\s*[:=]?\s*(\d+)", src)
    if not m_con:
        errs.append("UI 행동시험 숫자 누락: 콘솔 N")
    elif int(m_con.group(1)) != 0:
        errs.append(f"UI 행동시험 콘솔 오류 {int(m_con.group(1))}건")

    m_ovf = re.search(r"(?:가로\s*)?넘침\s*[:=]?\s*(\d+)", src)
    if not m_ovf:
        errs.append("UI 행동시험 숫자 누락: 넘침 N")
    elif int(m_ovf.group(1)) != 0:
        errs.append(f"UI 행동시험 가로 넘침 {int(m_ovf.group(1))}건")

    return (not errs), errs


# ---------- 261224-GATE-REPORT1 / 261226-GATE-REPORT2: 보고서 존재 확인만으로 완료되는 길 차단 ----------
REPORT_ONLY_EXT = (".md", ".txt", ".rst", ".csv", ".json")
SCREEN_ONLY_EXT = (".html", ".htm", ".css", ".js")
STATE_DB_EXT = (".db", ".sqlite", ".sqlite3", ".db-wal", ".db-shm")
_REPORT_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9])\d+(?:[.,]\d+)?\s*(?:건|개|줄|%|점|명|회|바이트|bytes|ms|초|통과|실패)")
_COMPLETION_RECORD_LINE_RE = re.compile(
    r"^\s*[-*]\s*(?:결과|확인\s*방법|검증|다시\s*쓸\s*것|실패\s*모양|증거\s*자리)\s*[:：]")
_AUTOFILL_MARKERS = ("〔자동 채움〕", "[자동 채움]", "(자동 기록")
_FUNC_EXISTENCE_ONLY_RE = re.compile(
    r"(?:함수\s*(?:존재|있음|확인|정의|구현|호출)|허브\s*함수\s*(?:호출|존재|확인)|호출\s*(?:확인|됨|완료)|def\s+[A-Za-z_]\w*)"
)


def _is_autofill_line(text: str) -> bool:
    s = str(text or "")
    return any(m in s for m in _AUTOFILL_MARKERS)


def _completion_record_text(meta, args, ticket_path=None) -> str:
    """완료 기록(요약·메모·진행 기록의 완료 줄)만 모은다 (261226-GATE-REPORT2).

    티켓 본문 전체를 보면 DoD·템플릿·남의 기록에 있는 숫자까지 세어
    보고서만 있는 완료가 늘 통과했다. 완료 시점에 쓰는 기록 줄만 본다.
    261224-5YR-WHY1: 〔자동 채움〕/[자동 채움]/(자동 기록 줄은 증거에서 제외한다.
    """
    parts = [
        str(getattr(args, "summary", "") or ""),
        str(getattr(args, "note", "") or ""),
        str((meta or {}).get("summary") or ""),
        str((meta or {}).get("ui_behavior") or ""),
    ]
    if ticket_path and Path(ticket_path).exists():
        try:
            lines = Path(ticket_path).read_text(encoding="utf-8", errors="ignore").splitlines()
        except OSError:
            lines = []
        parts.extend(ln for ln in lines if _COMPLETION_RECORD_LINE_RE.match(ln) and not _is_autofill_line(ln))
    cleaned = []
    for p in parts:
        for ln in str(p).splitlines():
            if not _is_autofill_line(ln):
                cleaned.append(ln)
    return "\n".join(cleaned)


def _actually_modified_in_claim(fp, meta, args=None) -> bool:
    """이번 선점(claimed_at) 뒤에 실제로 바뀐 파일인가. changed_files 로 지목되면 인정."""
    raw_changed = str(getattr(args, "changed_files", "") or (meta or {}).get("changed_files") or "").strip()
    if raw_changed:
        try:
            for cp in _resolve_files([raw_changed]):
                if Path(cp).resolve() == Path(fp).resolve():
                    return True
        except Exception:
            pass
    ca = str((meta or {}).get("claimed_at") or "").strip()
    if not ca:
        return True  # 선점 시각이 없으면 기존처럼 존재만으로 인정(안전)
    try:
        t = datetime.fromisoformat(ca).timestamp()
    except Exception:
        return True
    try:
        return fp.exists() and fp.stat().st_mtime >= t - 2
    except OSError:
        return False


def check_report_only_completion(files, meta, args, ticket_path=None) -> tuple[bool, list[str]]:
    """보고서 파일 존재 확인만 있는 완료를 입구에서 막는다 (261224-GATE-REPORT1 → 261226-GATE-REPORT2 강화).

    통과 조건(보고서 파일이 files 에 있을 때):
      (a) 이번 선점 뒤 실제로 바뀐 수정 파일(보고서 확장자 아님)이 있거나
      (b) 완료 기록에 검사 결과 숫자가 있고 verify_cmd 가 있거나
      (c) 화면 일(.html/.js/.css 실제 수정)이면 완료 기록에 화면 확인 숫자(눌림 X/Y·콘솔 N·넘침 N).
    보고서 파일 존재·비어 있지 않음만으로는 거절. 티켓 본문 전체의 숫자는 세지 않는다.
    """
    meta = meta or {}
    report_files = [fp for fp in files if fp.exists() and fp.suffix.lower() in REPORT_ONLY_EXT]
    code_files = [
        fp for fp in files
        if fp.exists() and fp.suffix.lower() not in REPORT_ONLY_EXT
        and fp.suffix.lower() not in STATE_DB_EXT and fp.name != "queue.db"
    ]
    screen_files = [fp for fp in code_files if fp.suffix.lower() in SCREEN_ONLY_EXT]
    modified_code = [fp for fp in code_files if _actually_modified_in_claim(fp, meta, args)]
    modified_screen = [fp for fp in screen_files if _actually_modified_in_claim(fp, meta, args)]
    rec_text = _completion_record_text(meta, args, ticket_path)
    has_number = bool(_REPORT_NUMBER_RE.search(rec_text))
    vcmd = str(getattr(args, "verify_cmd", "") or meta.get("verify_cmd") or "").strip()
    has_vcmd = bool(vcmd) and vcmd.lower() not in ("none", "없음", "-")

    if not report_files:
        # 보고서가 없는 일반 코드 티켓: 화면 수정이면 화면 확인 숫자만 확인(기존 UI_BEHAVIOR 게이트와 같은 기준)
        if modified_screen:
            ui_ok, ui_errs = check_ui_behavior_numbers(rec_text)
            if not ui_ok:
                return False, ["[GATE1 차단 · REPORT_ONLY_GATE_V2] 화면 일인데 화면 확인 숫자가 없습니다 ("
                               + "; ".join(ui_errs[:3]) + ") — " + ", ".join(fp.name for fp in modified_screen[:3])]
        return True, []

    if modified_screen:
        ui_ok, ui_errs = check_ui_behavior_numbers(rec_text)
        if not ui_ok:
            return False, ["[GATE1 차단 · REPORT_ONLY_GATE_V2] 화면 일인데 화면 확인 숫자가 없습니다 ("
                           + "; ".join(ui_errs[:3]) + ") — " + ", ".join(fp.name for fp in modified_screen[:3])]
        return True, []
    if modified_code:
        return True, []
    if has_vcmd and has_number:
        return True, []
    why = []
    if not modified_code:
        why.append("이번 선점 뒤 바뀐 수정 파일 없음")
    if not has_vcmd:
        why.append("verify_cmd 없음")
    if not has_number:
        why.append("완료 기록에 검사 결과 숫자 없음")
    return False, ["[GATE1 차단 · REPORT_ONLY_GATE_V2] 보고서 파일 존재만으로는 완료할 수 없습니다 ("
                   + ", ".join(why) + ") — 실제 수정 파일·verify_cmd·결과 숫자가 필요합니다: "
                   + ", ".join(fp.name for fp in report_files[:3])]


def check_evidence_source_gate(files, meta, args, ticket_path=None) -> tuple[bool, list[str]]:
    """261224-5YR-WHY1: 자동 채움 표시, queue.db만 바뀐 기록, 함수 존재/호출 언급만의 완료를 입구에서 차단."""
    meta = meta or {}
    rec_text = _completion_record_text(meta, args, ticket_path)
    has_number = bool(_REPORT_NUMBER_RE.search(rec_text))
    vcmd = str(getattr(args, "verify_cmd", "") or meta.get("verify_cmd") or "").strip()
    has_vcmd = bool(vcmd) and vcmd.lower() not in ("none", "없음", "-")

    # 1) 자동 채움 표시(five_autofilled / 〔자동 채움〕)만 있고 실증거 숫자가 없으면 차단
    five_auto = str(meta.get("five_autofilled") or "").strip()
    raw_lines = []
    for p in (
        str(getattr(args, "summary", "") or ""),
        str(getattr(args, "note", "") or ""),
        str(meta.get("summary") or ""),
    ):
        raw_lines.extend(ln for ln in p.splitlines() if ln.strip())
    if ticket_path and Path(ticket_path).exists():
        try:
            tlines = Path(ticket_path).read_text(encoding="utf-8", errors="ignore").splitlines()
            raw_lines.extend(ln for ln in tlines if _COMPLETION_RECORD_LINE_RE.match(ln))
        except OSError:
            pass
    has_autofill_marker = bool(five_auto) or any(_is_autofill_line(ln) for ln in raw_lines)
    if has_autofill_marker and not has_number:
        return False, [
            "[GATE1 차단 · EVIDENCE_SOURCE_GATE] 자동 채움 표시(five_autofilled/〔자동 채움〕)만으로는 완료할 수 없습니다"
            " — 일꾼이 직접 쓴 티켓 항목별 결과 숫자(건/개/%/통과 등)가 필요합니다"
        ]

    # 2) queue.db(상태 DB) 변경만 있고 실제 코드 수정·verify_cmd·결과 숫자가 없으면 차단
    non_report = [fp for fp in files if fp.exists() and fp.suffix.lower() not in REPORT_ONLY_EXT]
    db_only = [fp for fp in non_report if fp.suffix.lower() in STATE_DB_EXT or fp.name == "queue.db"]
    real_code = [fp for fp in non_report if fp not in db_only]
    modified_real_code = [fp for fp in real_code if _actually_modified_in_claim(fp, meta, args)]
    if db_only and not modified_real_code and not (has_vcmd and has_number):
        return False, [
            "[GATE1 차단 · EVIDENCE_SOURCE_GATE] queue.db(상태 DB) 변경만으로는 완료할 수 없습니다"
            " — 실제 코드 수정·verify_cmd·결과 숫자가 필요합니다: "
            + ", ".join(fp.name for fp in db_only[:3])
        ]

    # 3) 함수 존재·허브 함수 호출 언급만 있고 결과 숫자가 없으면 차단
    if rec_text.strip() and _FUNC_EXISTENCE_ONLY_RE.search(rec_text) and not has_number:
        return False, [
            "[GATE1 차단 · EVIDENCE_SOURCE_GATE] 함수 존재·허브 함수 호출 언급만으로는 완료할 수 없습니다"
            " — 티켓 항목별 결과 숫자(건/개/%/통과 등)가 필요합니다"
        ]

    return True, []




# ---------- 261225-자기개선-1: 오류수정(bugfix) 완료 시 오류면역 등록 강제 ----------
IMMUNITY_JSON_PATH = HERMES / "state" / "error_immunity.json"
_BUGFIX_INTENTS = ("bugfix", "bug_fix", "bug-fix", "bugfixes")
_BUGFIX_TITLE_WORDS = ("버그 수정", "버그수정", "오류 수정", "오류수정", "버그 픽스", "bugfix")


def _ticket_is_bugfix(meta):
    """intent_type 우선(있으면 그것만 신뢰). 없을 때만 제목 단어로 좁게 추정."""
    intent = str((meta or {}).get("intent_type") or "").strip().lower()
    if intent:
        return intent in _BUGFIX_INTENTS
    title = str((meta or {}).get("title") or "")
    return any(w in title for w in _BUGFIX_TITLE_WORDS)


def _immunity_entries():
    p = Path(os.environ.get("ERROR_IMMUNITY_JSON") or IMMUNITY_JSON_PATH)
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return []
    return data if isinstance(data, list) else []


def _immunity_entry_matches(e, tid, files, meta=None):
    """항목이 이 티켓의 면역 등록인지: id 지목(ticket_id/immunity_id) 또는 modules=파일명."""
    if not isinstance(e, dict):
        return False
    if not all(str(e.get(k) or "").strip() for k in ("root_cause", "gate", "test")):
        return False
    if meta:
        want = str(meta.get("immunity_id") or "").strip()
        if want and str(e.get("id") or "") == want:
            return True
    if tid:
        if str(e.get("ticket_id") or e.get("ticket") or "") == tid:
            return True
        try:
            if tid in json.dumps(e, ensure_ascii=False):
                return True
        except Exception:
            pass
    names = set()
    for f in files or []:
        try:
            names.add(f.name.lower())
        except Exception:
            pass
    mods = e.get("modules") or []
    return any(str(m).strip().lower() in names for m in mods if str(m).strip())


def check_immunity_for_bugfix(tid, meta, files, args=None):
    """(ok, msgs). 오류수정 티켓은 error_immunity.json 에 근본원인·게이트·테스트가 등록돼야 닫힌다.
    예외: 티켓 머리말 immunity_exempt: <사유> (기록 남김). 롤백: IMMUNITY_DONE_GATE_V1=0."""
    if not _ticket_is_bugfix(meta):
        return True, []
    exempt = str((meta or {}).get("immunity_exempt") or "").strip()
    if exempt and exempt.lower() not in ("none", "-", "없음"):
        return True, [f"[GATE1 정보 · IMMUNITY_DONE_GATE_V1] 면역 예외(사유): {exempt[:160]}"]
    entries = _immunity_entries()
    for e in entries:
        if _immunity_entry_matches(e, tid, files, meta):
            return True, [f"[GATE1 통과 · IMMUNITY_DONE_GATE_V1] 오류면역 등록 확인: {e.get('id')}"]
    return False, [
        "[GATE1 차단 · IMMUNITY_DONE_GATE_V1] 오류 수정(bugfix) 티켓인데 error_immunity.json 에 "
        "등록(근본원인·게이트·테스트)이 없습니다 — error_immunity_gate.py --record-json <5단계 JSON> "
        "로 등록(항목에 ticket_id=<id> 또는 modules=<고친 파일명>) 후 다시 done 하세요. "
        "면역 등록이 정말 필요 없으면 티켓 머리말에 immunity_exempt: <사유> 를 적으세요."
    ]


def run_immunity_selftest():
    """합성시험: 등록 없음 거부 · 등록 있음 통과 · bugfix 아님 통과 · gate 빈 항목 거부."""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        old = os.environ.get("ERROR_IMMUNITY_JSON")
        try:
            ip = Path(td) / "error_immunity.json"
            os.environ["ERROR_IMMUNITY_JSON"] = str(ip)
            fake = Path(td) / "some_script.py"
            meta = {"id": "SYN-1", "title": "오류 수정 합성", "intent_type": "bugfix"}
            ip.write_text("[]", encoding="utf-8")
            no_reg_ok, _ = check_immunity_for_bugfix("SYN-1", meta, [fake])
            ip.write_text(json.dumps([{"id": "ERR-SYN-01", "root_cause": "r", "gate": "g", "test": "t",
                                       "modules": ["some_script.py"]}], ensure_ascii=False), encoding="utf-8")
            reg_ok, _ = check_immunity_for_bugfix("SYN-1", meta, [fake])
            notbug_ok, _ = check_immunity_for_bugfix("SYN-2", {"id": "SYN-2", "title": "기능 추가",
                                                               "intent_type": "feature"}, [fake])
            ip.write_text(json.dumps([{"id": "ERR-SYN-02", "root_cause": "r", "gate": "", "test": "t",
                                       "modules": ["some_script.py"]}], ensure_ascii=False), encoding="utf-8")
            empty_gate_ok, _ = check_immunity_for_bugfix("SYN-1", meta, [fake])
            return {"no_reg_rejected": (not no_reg_ok), "registered_passes": bool(reg_ok),
                    "non_bugfix_passes": bool(notbug_ok), "empty_gate_rejected": (not empty_gate_ok),
                    "ok": (not no_reg_ok) and bool(reg_ok) and bool(notbug_ok) and (not empty_gate_ok)}
        finally:
            if old is None:
                os.environ.pop("ERROR_IMMUNITY_JSON", None)
            else:
                os.environ["ERROR_IMMUNITY_JSON"] = old


def _normalize_vcmd(raw: str) -> str:
    """verify_cmd 앞뒤 감싼 따옴표와 깨진 이스케이프(\")를 정규화한다."""
    s = str(raw or "").strip()
    while len(s) >= 2 and s[0] == s[-1] and s[0] in ('"', "'"):
        s = s[1:-1].strip()
    if '\\"' in s and '"' not in s.replace('\\"', ''):
        s = s.replace('\\"', '"')
    return s


def _run_vcmd(vcmd: str, timeout_sec):
    """261227-P1-PIPEFAIL-MUTATION-TIME-TESTS: verify_cmd 를 queue_board_verify 와 같은 셸(argv)로 실행.

    /bin/sh 경유(shell 옵션 True)는 pipefail 이 없어 `false | tee /dev/null` 같은 앞 명령 실패가
    뒤 명령 rc=0 에 덮인다. 가드 ON(기본)이면 bash -e -o pipefail -c 로 실행하고,
    롤백 VERIFY_MASK_GUARD_V1=0 이면 예전과 같은 /bin/sh -c 로 돌아간다.
    """
    try:
        import queue_board_verify as _qbv
        _argv = _qbv.verify_cmd_shell_argv(vcmd)
    except Exception:
        _argv = ["/bin/sh", "-c", vcmd]
    return subprocess.run(_argv, capture_output=True, text=True, timeout=timeout_sec)


def _format_vcmd_fail(vcmd: str, rc: int, out: str) -> str:
    """verify_cmd 실패 시 빈 출력에도 명령과 다음 행동을 알려 주는 메시지를 만든다."""
    detail = str(out or "").strip()[:200] or "(출력 없음)"
    if rc == 127 or vcmd.lstrip().startswith(("-", "*")):
        next_act = "티켓의 verify_cmd 가 실행 가능한 셸 명령인지 확인·수정하세요"
    else:
        next_act = "명령을 직접 실행해 실패 원인을 고치거나 티켓 verify_cmd 를 확인하세요"
    return f"[GATE1 차단] verify_cmd 실패(rc={rc}): {detail} | cmd={vcmd[:120]} — {next_act}"

# ══════════════════ 261227-301 REFS_3GATE_V1 (신규 티켓 wire_target + REFS>0 실배선 게이트) ══════════════════
def _refs_gate_now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def _refs_gate_parse_dt(raw):
    s = str(raw or "").strip().strip('"').strip("'")
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt


def _refs_gate_load_baseline(path=None) -> dict:
    """기존 동결 기준선(baseline_refs0_20261227.json) 읽기. 없으면 빈 dict(기준선 없음=날짜 기준만)."""
    p = Path(path) if path else Path(os.environ.get("REFS_3GATE_BASELINE_PATH") or REFS_GATE_BASELINE_PATH)
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _refs_gate_state_path(state_path=None) -> Path:
    if state_path:
        return Path(state_path)
    return Path(os.environ.get("REFS_3GATE_STATE_PATH") or REFS_GATE_STATE_PATH)


def _refs_gate_state_update(state_path, hit: bool):
    """전용 state/refs_gate_state.json 에서 이번 사이클을 반영(flock + 원자적 교체).
    hit=True(미배선)면 clean_cycles=0, hit=False(통과·면제)면 +1 → >=2 이면 hard_fail 승격.
    hard_fail 이력 통과율<20%(표본 10+)면 observe_only 자동 강등(연좌제 방지)."""
    p = Path(state_path)
    fh = None
    try:
        import fcntl
    except Exception:
        fcntl = None
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        if fcntl:
            fh = open(p.with_name(p.name + ".lock"), "a+")
            fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
        try:
            st = json.loads(p.read_text(encoding="utf-8"))
            st = st if isinstance(st, dict) else {}
        except Exception:
            st = {}
        rules = st.get("rules") if isinstance(st.get("rules"), dict) else {}
        rec = rules.get(REFS_GATE_RULE_ID)
        if not isinstance(rec, dict):
            rec = {"mode": "observe_only", "clean_cycles": 0, "cycles": 0, "hits": 0, "history": [],
                   "introduced_at": _refs_gate_now()}
        hist = rec.get("history") if isinstance(rec.get("history"), list) else []
        hist = (hist + [1 if hit else 0])[-REFS_GATE_HISTORY_WINDOW:]
        rec["history"] = hist
        rec["cycles"] = int(rec.get("cycles") or 0) + 1
        rec["hits"] = int(rec.get("hits") or 0) + (1 if hit else 0)
        rec["last_ts"] = _refs_gate_now()
        promoted = demoted = False
        if rec.get("mode") == "hard_fail":
            pass_rate = round((len(hist) - sum(hist)) / len(hist), 3) if hist else 1.0
            rec["pass_rate"] = pass_rate
            if len(hist) >= REFS_GATE_DEMOTE_MIN_SAMPLES and pass_rate < REFS_GATE_DEMOTE_FLOOR:
                rec["mode"] = "observe_only"
                rec["clean_cycles"] = 0
                rec["demoted_at"] = rec["last_ts"]
                rec["demote_count"] = int(rec.get("demote_count") or 0) + 1
                demoted = True
        else:
            if hit:
                rec["clean_cycles"] = 0
            else:
                rec["clean_cycles"] = int(rec.get("clean_cycles") or 0) + 1
                if rec["clean_cycles"] >= REFS_GATE_MIN_CLEAN_CYCLES:
                    rec["mode"] = "hard_fail"
                    rec["promoted_at"] = rec["last_ts"]
                    rec["promote_count"] = int(rec.get("promote_count") or 0) + 1
                    promoted = True
        rules[REFS_GATE_RULE_ID] = rec
        st["rules"] = rules
        st["updated_at"] = rec["last_ts"]
        st["policy"] = {"default_mode": "observe_only",
                        "min_clean_cycles_before_hard_fail": REFS_GATE_MIN_CLEAN_CYCLES,
                        "demote_pass_rate_floor": REFS_GATE_DEMOTE_FLOOR,
                        "rollback_env": REFS_GATE_ENV}
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)
        out = dict(rec)
        out["promoted"] = promoted
        out["demoted"] = demoted
        return out
    except Exception:
        return None
    finally:
        try:
            if fh is not None:
                import fcntl as _fc
                _fc.flock(fh.fileno(), _fc.LOCK_UN)
                fh.close()
        except Exception:
            pass


def _refs_gate_state_read(state_path):
    try:
        d = json.loads(Path(state_path).read_text(encoding="utf-8"))
        rules = d.get("rules") if isinstance(d, dict) and isinstance(d.get("rules"), dict) else {}
        rec = rules.get(REFS_GATE_RULE_ID)
        return rec if isinstance(rec, dict) else None
    except Exception:
        return None


def _refs_gate_scan_refs(stem: str, exclude_path=None):
    """라이브 경로에서 모듈명 stem 을 참조(REFS)하는 파일 수. 도구 오류면 (None, [])."""
    stem = str(stem or "").strip()
    if len(stem) < 3:
        return 0, []
    try:
        ex = os.path.realpath(str(exclude_path)) if exclude_path else None
    except OSError:
        ex = None
    raw_hits = []
    paths = [str(HERMES / "scripts"), str(DASH), str(Path.home() / ".config/systemd/user")]
    paths += [str(x) for x in (
        HERMES / "timer_config.yaml", HERMES / "hermes-manifest.yaml",
        HERMES / "state/scan_registry.json", HERMES / "AGENTS.md", HERMES / "N100_MAP.md") if x.exists()]
    rg = shutil.which("rg")
    if rg:
        cmd = [rg, "-l", "-w", "--no-messages", "--no-ignore", "--max-filesize", "2M",
               "-t", "py", "-t", "sh", "-t", "js", "-t", "html", "-t", "css", "-t", "json", "-t", "yaml",
               "-g", "!*.bak*", "-g", "!**/__pycache__/**", "-g", "!**/_archive*/**",
               "-g", "!**/_backups/**", "-g", "!**/archive/**", "-g", "!**/backup/**",
               "-g", "!**/backups/**", "-e", stem] + paths
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=6)
            if r.returncode not in (0, 1):
                return None, []
            raw_hits = [x.strip() for x in (r.stdout or "").splitlines() if x.strip()]
        except Exception:
            return None, []
    else:
        pat = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(stem) + r"(?![A-Za-z0-9_])")
        for base in (HERMES / "scripts", DASH):
            if not base.is_dir():
                continue
            for root, dirs, fns in os.walk(base):
                dirs[:] = [d for d in dirs if d not in ("__pycache__", "_archive", "archive", "_backups", "backup", "backups")]
                for fn in fns:
                    if ".bak" in fn or not fn.endswith((".py", ".sh", ".js", ".html", ".css", ".json", ".yaml")):
                        continue
                    fp = os.path.join(root, fn)
                    try:
                        if os.path.getsize(fp) > 2_000_000:
                            continue
                        if pat.search(open(fp, encoding="utf-8", errors="ignore").read()):
                            raw_hits.append(fp)
                    except OSError:
                        continue
    try:
        cr = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=4).stdout or ""
        if re.search(r"(?<![A-Za-z0-9_])" + re.escape(stem) + r"(?![A-Za-z0-9_])", cr):
            raw_hits.append("crontab")
    except Exception:
        pass
    uniq = []
    for h in raw_hits:
        try:
            rp = os.path.realpath(h) if h != "crontab" else h
        except OSError:
            rp = h
        if ex and rp == ex:
            continue
        if rp not in uniq:
            uniq.append(rp)
    return len(uniq), uniq[:6]


def _refs_gate_cached_scan(stem: str, exclude_path, cache_path=None):
    """REFS 스캔 + 900초 캐시(state/refs_gate_cache.json)."""
    cp = Path(cache_path) if cache_path else Path(os.environ.get("REFS_3GATE_CACHE_PATH") or REFS_GATE_CACHE_PATH)
    now = time.time()
    data = {}
    try:
        data = json.loads(cp.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            data = {}
    except Exception:
        data = {}
    ent = data.get(stem)
    if isinstance(ent, dict) and (now - float(ent.get("ts") or 0)) < REFS_GATE_CACHE_TTL:
        return int(ent.get("count") or 0), list(ent.get("hits") or []), True
    count, hits = _refs_gate_scan_refs(stem, exclude_path)
    if count is not None:
        try:
            data[stem] = {"count": count, "hits": hits, "ts": now}
            cp.parent.mkdir(parents=True, exist_ok=True)
            tmp = cp.with_name(cp.name + ".tmp")
            tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, cp)
        except Exception:
            pass
    return count, hits, False


def check_refs_wire_gate(ticket_id, ticket_path, meta, files, args=None, *,
                         state_path=None, baseline_path=None, cache_path=None) -> dict:
    """261227-301 REFS_3GATE_V1 — 신규 티켓 wire_target + REFS>0 실배선 게이트.
    ① 기존 동결(할아버지): created<cutoff(2026-12-27 15:00 KST) 또는 baseline legacy_assets → 면제
    ② 신규 티켓: wire_target 1곳+ 와 대상 모듈 REFS>0(또는 wire_verify 증거) 필수
    ③ observe_only 기본 → 연속 2클린사이클 뒤 hard_fail 승격(전용 state, 자동 강등 포함)
    롤백: REFS_3GATE_V1=0 · 강제모드: REFS_3GATE_MODE=warn|enforce."""
    out = {"rule": REFS_GATE_RULE_ID, "applicable": False, "legacy": False, "hit": False,
           "blocked": False, "refs": None, "mode": None, "msgs": []}
    if not _flag_enabled(REFS_GATE_ENV):
        out["rollback"] = True
        out["msgs"].append(f"[GATE1 정보] {REFS_GATE_ENV}=0 롤백 모드 — REFS 실배선 게이트 건너뜀")
        return out
    meta = meta if isinstance(meta, dict) else {}
    tid = str(ticket_id or meta.get("id") or "")
    files = list(files or [])
    targets = [fp for fp in files if fp and fp.exists() and fp.suffix.lower() in REFS_GATE_CODE_EXT]
    sp = _refs_gate_state_path(state_path)
    is_prod = _same_path(sp, REFS_GATE_STATE_PATH)
    smoke_like = bool(REFS_GATE_SMOKE_TID_RE.search(tid)) and is_prod

    def _record(hit_flag):
        if smoke_like:
            return _refs_gate_state_read(sp) or {"mode": "observe_only", "cycles": 0, "clean_cycles": 0}
        rec = _refs_gate_state_update(sp, hit_flag)
        return rec if rec is not None else {"mode": "observe_only", "cycles": 0, "clean_cycles": 0}

    if not targets:
        out["msgs"].append(f"[GATE1 정보 · {REFS_GATE_RULE_ID}] 코드 대상 파일 없음 — REFS 검사 면제")
        rec = _record(False)
        out.update(mode=rec.get("mode"), cycle=rec.get("cycles"), clean_cycles=rec.get("clean_cycles"))
        return out

    ref_type = str(meta.get("type") or meta.get("ticket_type") or "").strip().lower()
    if ref_type == "reference" or str(meta.get("reference") or "").strip().lower() in ("1", "true", "yes", "y"):
        out["legacy"] = True
        out["msgs"].append(f"[GATE1 정보 · {REFS_GATE_RULE_ID}] type: reference 티켓 — REFS 검사 면제")
        rec = _record(False)
        out.update(mode=rec.get("mode"), cycle=rec.get("cycles"), clean_cycles=rec.get("clean_cycles"))
        return out

    baseline = _refs_gate_load_baseline(baseline_path)
    legacy_assets = {str(x) for x in (baseline.get("legacy_assets") or []) if str(x).strip()}
    cutoff = _refs_gate_parse_dt(baseline.get("cutoff") or REFS_GATE_LEGACY_CUTOFF)
    created = _refs_gate_parse_dt(meta.get("created"))
    legacy_ticket = bool(created and cutoff and created < cutoff)

    if legacy_ticket:
        out["legacy"] = True
        out["msgs"].append(f"[GATE1 정보 · {REFS_GATE_RULE_ID}] 기존 티켓 동결 면제(할아버지 조항, created<{str(baseline.get('cutoff') or REFS_GATE_LEGACY_CUTOFF)[:16]})")
        rec = _record(False)
        out.update(mode=rec.get("mode"), cycle=rec.get("cycles"), clean_cycles=rec.get("clean_cycles"))
        return out

    check_targets = [fp for fp in targets if fp.stem not in legacy_assets]
    if not check_targets:
        out["legacy"] = True
        out["msgs"].append(f"[GATE1 정보 · {REFS_GATE_RULE_ID}] 기존 동결 자산 면제(할아버지 조항, baseline_refs0) — "
                           + ", ".join(fp.name for fp in targets[:3]))
        rec = _record(False)
        out.update(mode=rec.get("mode"), cycle=rec.get("cycles"), clean_cycles=rec.get("clean_cycles"))
        return out

    out["applicable"] = True
    out["targets"] = [fp.name for fp in check_targets]

    ticket_text = ""
    if ticket_path is not None:
        try:
            tp = Path(ticket_path)
            if tp.exists():
                ticket_text = tp.read_text(encoding="utf-8", errors="ignore")[:20000]
        except OSError:
            ticket_text = ""

    def _pick(key):
        v = str(meta.get(key) or getattr(args, key, "") or "").strip()
        if not v and ticket_text:
            m = re.search(r"^[ \t]*(?:[-*][ \t]*)?`?" + re.escape(key) + r"`?[ \t]*[:：][ \t]*(.+?)[ \t]*$",
                          ticket_text, re.M)
            if m:
                v = m.group(1).strip().strip('"').strip("'").strip("`")
        return v

    def _valid(v):
        return bool(v) and str(v).strip().lower() not in ("-", "none", "null", "없음", "미정", "미확인", "n/a", "na")

    wire_target = _pick("wire_target")
    wire_verify = _pick("wire_verify")
    has_wt = _valid(wire_target)
    has_wv = _valid(wire_verify)

    hit_reasons = []
    if not has_wt:
        hit_reasons.append("wire_target 누락")
    refs_unknown = False
    refs_total = 0
    detail = []
    for fp in check_targets:
        rc, hits, cached = _refs_gate_cached_scan(fp.stem, fp, cache_path)
        if rc is None:
            refs_unknown = True
            detail.append({"target": fp.name, "refs": None, "error": True})
            continue
        refs_total += int(rc)
        detail.append({"target": fp.name, "refs": int(rc), "hits": hits, "cached": cached})
        if int(rc) <= 0 and not has_wv:
            hit_reasons.append(f"REFS=0({fp.name})")
    hit = (not has_wt) or any(r.startswith("REFS=0") for r in hit_reasons)

    forced = str(os.environ.get(REFS_GATE_MODE_ENV, "")).strip().lower()
    rec = None
    if forced in ("warn", "observe_only", "observe"):
        rec = {"mode": "observe_only", "cycles": None, "clean_cycles": None}
    elif forced in ("enforce", "hard", "hard_fail"):
        rec = {"mode": "hard_fail", "cycles": None, "clean_cycles": None}
    else:
        rec = _record(hit)
    mode = (rec or {}).get("mode") or "observe_only"

    out.update(mode=mode, refs=(None if refs_unknown else refs_total), wire_target=wire_target,
               wire_verify=wire_verify, hit=hit, refs_detail=detail, hit_reasons=hit_reasons,
               cycle=(rec or {}).get("cycles"), clean_cycles=(rec or {}).get("clean_cycles"),
               promoted=bool((rec or {}).get("promoted")), demoted=bool((rec or {}).get("demoted")))

    if hit:
        reason = "; ".join(hit_reasons) or "미배선(REFS=0)"
        if mode == "hard_fail":
            out["blocked"] = True
            out["msgs"].append(
                f"[GATE1 차단 · {REFS_GATE_RULE_ID}] 미배선(REFS=0) — 라이브 진입점 연결 또는 reference 전환 필요 "
                f"(ticket={tid} · {reason} · wire_target={'OK' if has_wt else '누락'} · cycle={(rec or {}).get('cycles')}) "
                f"· 롤백 {REFS_GATE_ENV}=0")
        else:
            out["msgs"].append(
                f"[GATE1 경고 · {REFS_GATE_RULE_ID} observe_only] {reason} (ticket={tid} · 관측 {(rec or {}).get('cycles')}사이클 · "
                f"clean {int((rec or {}).get('clean_cycles') or 0)}/{REFS_GATE_MIN_CLEAN_CYCLES} · 승격 전까지 차단 안 함)")
    else:
        out["msgs"].append(
            f"[GATE1 통과 · {REFS_GATE_RULE_ID}] wire_target={'OK' if has_wt else '-'} · "
            f"REFS={refs_total if not refs_unknown else 'unknown'} · mode={mode} · cycle={(rec or {}).get('cycles')}")
        if refs_unknown:
            out["msgs"].append(f"[GATE1 경고 · {REFS_GATE_RULE_ID}] REFS 검사 도구 오류 — 차단하지 않음")
    return out


def run_refs_gate_selftest(fast: bool = False) -> dict:
    """261227-301 REFS_3GATE_V1 격리 회귀 테스트(임시 state/baseline, 실상태 무변).
    fast=True: rg 스캔 대신 결정론 스텁(스모크 전용). fast=False: 실제 rg 스캔까지 실측."""
    global _refs_gate_scan_refs
    import tempfile
    from types import SimpleNamespace
    checks = []

    def _ck(name, cond):
        checks.append({"name": name, "ok": bool(cond)})

    orig_env = {k: os.environ.get(k) for k in
                ("REFS_3GATE_V1", "REFS_3GATE_MODE", "REFS_3GATE_STATE_PATH",
                 "REFS_3GATE_BASELINE_PATH", "REFS_3GATE_CACHE_PATH")}
    orig_scan = _refs_gate_scan_refs
    try:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            st_path = tmp / "refs_gate_state.json"
            bl_path = tmp / "baseline_refs0_20261227.json"
            cache_path = tmp / "refs_gate_cache.json"
            bl_path.write_text(json.dumps({
                "frozen_at": "2026-12-27T14:42:00+09:00",
                "cutoff": "2026-12-27T15:00:00+09:00",
                "legacy_assets": ["legacy_unwired_mod"],
            }, ensure_ascii=False), encoding="utf-8")
            os.environ["REFS_3GATE_STATE_PATH"] = str(st_path)
            os.environ["REFS_3GATE_BASELINE_PATH"] = str(bl_path)
            os.environ["REFS_3GATE_CACHE_PATH"] = str(cache_path)
            os.environ.pop("REFS_3GATE_V1", None)
            os.environ.pop("REFS_3GATE_MODE", None)

            new_f = tmp / "new_unwired_mod.py"
            new_f.write_text("x = 1\n", encoding="utf-8")
            wired_f = tmp / "wired_mod.py"
            wired_f.write_text("y = 2\n", encoding="utf-8")
            legacy_f = tmp / "legacy_unwired_mod.py"
            legacy_f.write_text("z = 3\n", encoding="utf-8")
            tk_new = tmp / "t_new.md"
            tk_new.write_text("---\nid: TEST-NEW\ncreated: \"2026-12-27T20:00:00+09:00\"\n---\n", encoding="utf-8")
            tk_leg = tmp / "t_legacy.md"
            tk_leg.write_text("---\nid: TEST-LEGACY\ncreated: \"2026-12-27T10:00:00+09:00\"\n---\n", encoding="utf-8")
            args = SimpleNamespace(wire_target="", wire_verify="")
            meta_new = {"id": "TEST-NEW", "created": "2026-12-27T20:00:00+09:00"}
            meta_leg = {"id": "TEST-LEGACY", "created": "2026-12-27T10:00:00+09:00"}

            if fast:
                def _fake_scan(stem, exclude_path=None):
                    return (3, ["/fake/entry.py"]) if stem == "wired_mod" else (0, [])
                _refs_gate_scan_refs = _fake_scan

            # 1) 신규 + REFS=0 + wire_target 없음 → observe_only 경고(차단 아님), clean_cycles=0
            r1 = check_refs_wire_gate("TEST-NEW", tk_new, meta_new, [new_f], args)
            _ck("1_신규_REFS0_첫관측_경고만", r1.get("hit") and not r1.get("blocked")
                and r1.get("mode") == "observe_only" and int(r1.get("clean_cycles") or 0) == 0)
            # 2) 신규 + wire_target + REFS>0 → 통과, clean_cycles=1
            meta_w = dict(meta_new, wire_target="scripts/queue_board.py 호출부")
            r2 = check_refs_wire_gate("TEST-NEW", tk_new, meta_w, [wired_f], args)
            _ck("2_신규_배선통과_clean1", (not r2.get("hit")) and not r2.get("blocked")
                and int(r2.get("clean_cycles") or 0) == 1 and (r2.get("refs") or 0) > 0)
            # 3) 다시 clean → 2클린사이클 → hard_fail 승격
            r3 = check_refs_wire_gate("TEST-NEW", tk_new, meta_w, [wired_f], args)
            _ck("3_2클린사이클_승격", (not r3.get("hit")) and r3.get("mode") == "hard_fail"
                and bool(r3.get("promoted")))
            # 4) 승격 후 신규 REFS=0 → 차단 1건
            r4 = check_refs_wire_gate("TEST-NEW", tk_new, meta_new, [new_f], args)
            _ck("4_승격후_신규_REFS0_차단", bool(r4.get("blocked")) and r4.get("mode") == "hard_fail")
            # 5) 승격 후 REFS>0+wire_target → 통과 1건
            r5 = check_refs_wire_gate("TEST-NEW", tk_new, meta_w, [wired_f], args)
            _ck("5_승격후_REFS양수_통과", (not r5.get("blocked")) and (not r5.get("hit")))
            # 6) 기존 동결 자산(baseline 목록) → hard 모드에서도 면제
            r6 = check_refs_wire_gate("TEST-NEW", tk_new, meta_new, [legacy_f], args)
            _ck("6_기존자산_동결면제", bool(r6.get("legacy")) and not r6.get("blocked") and not r6.get("hit"))
            # 7) 기존 티켓(created<cutoff) → 면제
            r7 = check_refs_wire_gate("TEST-LEGACY", tk_leg, meta_leg, [new_f], args)
            _ck("7_기존티켓_동결면제", bool(r7.get("legacy")) and not r7.get("blocked") and not r7.get("hit"))
            # 8) 본문 wire_target 줄 인식(메타 없이 티켓 본문만)
            tk_body = tmp / "t_body.md"
            tk_body.write_text("---\nid: TEST-NEW\ncreated: \"2026-12-27T20:00:00+09:00\"\n---\n- wire_target: scripts/queue_board.py\n", encoding="utf-8")
            r8 = check_refs_wire_gate("TEST-NEW", tk_body, meta_new, [wired_f], args)
            _ck("8_본문_wire_target_인식", (not r8.get("hit")) and not r8.get("blocked"))
            # 9) ENV=0 롤백 → hard 모드여도 신규 REFS=0 통과 + 안내
            os.environ["REFS_3GATE_V1"] = "0"
            r9 = check_refs_wire_gate("TEST-NEW", tk_new, meta_new, [new_f], args)
            os.environ.pop("REFS_3GATE_V1", None)
            _ck("9_ENV0_롤백_차단없음", bool(r9.get("rollback")) and not r9.get("blocked"))
            # 10) type: reference 티켓 면제
            r10 = check_refs_wire_gate("TEST-NEW", tk_new, dict(meta_new, type="reference"), [new_f], args)
            _ck("10_reference_면제", bool(r10.get("legacy")) and not r10.get("blocked"))
            # 11) 실제 rg 스캔(fast=False): 실제 참조되는 스크립트는 REFS>0
            if not fast:
                _refs_gate_scan_refs = orig_scan
                real_f = HERMES / "scripts" / "done_exit_hard_gate.py"
                real_meta = dict(meta_new, wire_target="queue_board.py·qb_cmds_done.py 호출부")
                r11 = check_refs_wire_gate("TEST-NEW", tk_new, real_meta, [real_f], args)
                _ck("11_실제_rg_스캔_REFS양수", (not r11.get("blocked")) and (not r11.get("hit"))
                    and (r11.get("refs") or 0) > 0)
            st = json.loads(st_path.read_text(encoding="utf-8"))
            _ck("12_state_카운터기록", isinstance(st.get("rules", {}).get(REFS_GATE_RULE_ID), dict)
                and int(st["rules"][REFS_GATE_RULE_ID].get("cycles") or 0) >= 5)
    except Exception as _e:
        checks.append({"name": "exception", "ok": False, "err": repr(_e)})
    finally:
        _refs_gate_scan_refs = orig_scan
        for k, v in orig_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
    passed = sum(1 for c in checks if c.get("ok"))
    return {"ok": bool(checks) and passed == len(checks), "pass": passed, "total": len(checks),
            "fast": bool(fast), "checks": checks}


def check_exit_hard_gate(
    args,
    ticket_path: Path | None,
    meta: dict | None,
    *,
    bypass_log: Path = BYPASS_LOG,
    state_path: Path = STATE_PATH,
    app_base_url: str = "http://127.0.0.1:8082",
    timeout_sec: int = GATE_TIMEOUT,
) -> tuple[bool, list[str]]:
    meta = meta or {}
    tid = str(getattr(args, "id", "") or meta.get("id") or "unknown")
    who = str(getattr(args, "who", "") or meta.get("claimed_by") or "")
    force = bool(getattr(args, "force", False))
    reason = str(getattr(args, "reason", "") or "").strip()

    # 안전밸브 2: --force --reason "..." 우회 탈출구 + 우회 로그 1줄 자동 기록
    if force:
        bypass_log.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
            "ticket_id": tid,
            "who": who,
            "reason": reason or "미입력",
        }
        with bypass_log.open("a", encoding="utf-8") as fp:
            fp.write(json.dumps(entry, ensure_ascii=False) + "\n")
        _record_gate_event("force_bypass", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
        return True, [f"[GATE1 우회] {tid}: --force 적용 (사유: {entry['reason']})"]

    raw_files = [
        str(getattr(args, "files", "") or ""),
        str(meta.get("files") or ""),
        str(meta.get("target_file") or ""),
    ]
    files = _resolve_files(raw_files)
    msgs: list[str] = []
    failed = False

    # 안전밸브 1: 파일 종류별 최소 검사 (.py -> py_compile, .json -> json.loads)
    for fp in files:
        if not fp.exists():
            continue
        suf = fp.suffix.lower()
        if suf == ".py":
            try:
                r = subprocess.run(
                    ["python3", "-m", "py_compile", str(fp)],
                    capture_output=True, text=True, timeout=timeout_sec,
                )
                if r.returncode != 0:
                    failed = True
                    _record_gate_event("py_compile", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                    msgs.append(f"[GATE1 차단] py_compile 실패({fp.name}): {(r.stderr or r.stdout).strip()[:200]}")
                else:
                    _record_gate_event("py_compile", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            except subprocess.TimeoutExpired:
                msgs.append(f"[GATE1 경고] py_compile 5초 타임아웃({fp.name}) — 차단 대신 통과")
            # 261223-CORE-062: done_exit_hard_gate.py 수정 시 done 경로 드라이런 스모크 테스트 강제
            if fp.name == "done_exit_hard_gate.py" and not failed:
                try:
                    sr = subprocess.run(
                        [sys.executable, str(fp), "--smoke-test"],
                        capture_output=True, text=True, timeout=15,
                    )
                    if sr.returncode != 0:
                        failed = True
                        _record_gate_event("done_gate_smoke", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                        msgs.append(f"[GATE1 차단] done_exit_hard_gate 스모크 실패: {(sr.stderr or sr.stdout).strip()[:200]}")
                    else:
                        _record_gate_event("done_gate_smoke", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                except Exception as _se:
                    failed = True
                    msgs.append(f"[GATE1 차단] done_exit_hard_gate 스모크 예외: {_se}")
        elif suf == ".json":
            try:
                json.loads(fp.read_text(encoding="utf-8"))
                _record_gate_event("json_parse", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            except Exception as e:
                failed = True
                _record_gate_event("json_parse", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                msgs.append(f"[GATE1 차단] JSON 파싱 실패({fp.name}): {e}")

    # 261224-ASSET-HARDGATE: 완료 출구에서 화면 HTML 자산 무결성(직전 정상본 대비 20%↓·필수 셀렉터·숨김 모달·문법) 차단
    #   실제 훼손에만 차단 · 롤백(1초): ASSET_GATE_ENFORCE=0 · 정상 축소는 `policy_gate.py --asset-baseline-accept <파일>` 로 수용
    if _flag_enabled("ASSET_GATE_ENFORCE"):
        _asset_targets = [fp for fp in files
                          if fp.suffix.lower() == ".html" and fp.exists()
                          and fp.parent.resolve() == DASH.resolve()]
        if _asset_targets:
            try:
                import policy_gate as _pg_asset
                for _afp in _asset_targets:
                    _ares = _pg_asset.asset_integrity_check_live_file(_afp.name)
                    if _ares.get("status") == "fail":
                        failed = True
                        _record_gate_event("asset_integrity_gate", True, state_path=state_path,
                                           bypass_log=bypass_log, ticket_path=ticket_path)
                        msgs.append("[GATE1 차단 · ASSET_GATE] " + "; ".join(_ares.get("failures", [])[:4])
                                    + " | 정상 축소면 `python3 policy_gate.py --asset-baseline-accept "
                                    + _afp.name + "` 후 재시도 (롤백: ASSET_GATE_ENFORCE=0)")
                    elif _ares.get("status") == "ok":
                        _record_gate_event("asset_integrity_gate", False, state_path=state_path,
                                           bypass_log=bypass_log, ticket_path=ticket_path)
                        msgs.append(f"[GATE1 통과 · ASSET_GATE] {_afp.name}")
            except Exception as _aex:
                msgs.append(f"[GATE1 경고 · ASSET_GATE] 검사 오류({type(_aex).__name__}) — 차단하지 않음")

    # 안전밸브 1: 앱 코드 수정 시에만 8082 5대 앱 HTTP 200 확인 (5초 제한)
    if any(_is_app_file(fp) for fp in files):
        t0 = time.monotonic()
        for route in APP_ROUTES:
            rem = timeout_sec - (time.monotonic() - t0)
            if rem <= 0.2:
                msgs.append("[GATE1 경고] 8082 5앱 검사 5초 타임아웃 — 차단 대신 통과")
                break
            try:
                req = urllib.request.urlopen(app_base_url + route, timeout=min(2.0, rem))
                if req.status != 200:
                    failed = True
                    _record_gate_event("http_8082", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                    msgs.append(f"[GATE1 차단] 8082 {route} HTTP {req.status}")
                    break
                if _pattern_gate_enabled():
                    body = req.read(4096).decode("utf-8", "ignore")
                    if len(body.strip()) < 40 or ('"error"' in body and ("401" in body or "Unauthorized" in body)):
                        failed = True
                        _record_gate_event("http_8082_empty_or_401", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                        msgs.append(f"[GATE1 차단 · REJECT_WITH_REASON] 8082 {route} 빈 화면/401 가짜완료 의심")
                        break
            except (TimeoutError, urllib.error.URLError) as e:
                if "timed out" in str(e).lower():
                    msgs.append(f"[GATE1 경고] 8082 {route} 5초 타임아웃 — 차단 대신 통과")
                    break
                failed = True
                _record_gate_event("http_8082", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                msgs.append(f"[GATE1 차단] 8082 {route} 연결 실패: {e}")
                break
        else:
            _record_gate_event("http_8082", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)

    # 티켓 내 --verify-cmd / 지정 검증 명령 0토큰 직접 실행
    vcmd = _normalize_vcmd(getattr(args, "verify_cmd", "") or meta.get("verify_cmd") or "")
    verify_rc_raw = getattr(args, "verify_rc", None)
    if verify_rc_raw is None:
        verify_rc_raw = meta.get("verify_rc")
    if verify_rc_raw is not None and str(verify_rc_raw).strip() != "":
        if str(verify_rc_raw).strip() != "0":
            failed = True
            _record_gate_event("verify_rc", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            msgs.append(f"[GATE1 차단] verify_rc={verify_rc_raw} (!= 0) — 실측 검증 통과 영수증 필요")

    if vcmd and vcmd.lower() not in ("none", "없음", "-"):
        try:
            r = _run_vcmd(vcmd, timeout_sec)
            if r.returncode != 0:
                failed = True
                _record_gate_event("verify_cmd", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                msgs.append(_format_vcmd_fail(vcmd, r.returncode, r.stderr or r.stdout))
            else:
                _record_gate_event("verify_cmd", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
        except subprocess.TimeoutExpired:
            failed = True
            _record_gate_event("verify_cmd", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            msgs.append(
                f"[GATE1 차단] verify_cmd 시간 초과({timeout_sec}초) — 타임아웃 우회 불가; "
                f"cmd={vcmd[:120]} · 5초 이내 단건 검사로 나누거나 티켓 verify_cmd 를 확인하세요"
            )
    elif any(fp.suffix.lower() == ".py" for fp in files) and str(verify_rc_raw or "").strip() != "0":
        # 261223-CORE-024 Post-flight: py_compile 단독 완료 금지 (verify_rc=0 또는 최근 24h 내 mtime 갱신 필요)
        now_ts = time.time()
        has_fresh_mtime = any(fp.exists() and (now_ts - fp.stat().st_mtime) <= 86400 for fp in files)
        if not has_fresh_mtime:
            failed = True
            _record_gate_event("py_compile_only", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            msgs.append("[GATE1 차단] py_compile 단독 완료 금지 — verify_rc=0 영수증 또는 변경 파일 mtime 갱신 필요")

    # 261223-CORE-024 Post-flight: evidence_path 실존(size > 0) 검사 (실패 시 제자리 done 거절)
    ev_raw = str(getattr(args, "evidence_path", "") or meta.get("evidence_path") or meta.get("증거_자리") or "").strip()
    if ev_raw and ev_raw not in ("없음", "none", "None", "-"):
        ev_p = Path(os.path.expanduser(ev_raw))
        if not ev_p.exists() or (not ev_p.is_dir() and ev_p.stat().st_size <= 0):
            failed = True
            _record_gate_event("evidence_path", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            msgs.append(f"[GATE1 차단] evidence_path 실존/크기(size>0) 검사 실패: {ev_raw}")

    # 261227 W1-P2 THEMIS_EVIDENCE_V1: 거짓 완료 차단 증거 영수증 커널(verify rc==0 + 빈 evidence 차단). 롤백: THEMIS_EVIDENCE_V1=0
    if _flag_enabled("THEMIS_EVIDENCE_V1"):
        _tm_rc = getattr(args, "verify_rc", None)
        if _tm_rc is None:
            _tm_rc = meta.get("verify_rc")
        _tm_ev = str(getattr(args, "evidence_path", "") or meta.get("evidence_path") or meta.get("증거_자리") or "").strip()
        _tm_ok, _tm_why = verify_themis_receipt({"verify_rc": _tm_rc, "evidence_path": _tm_ev})
        if not _tm_ok:
            failed = True
            _record_gate_event("themis_evidence", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            msgs.append(f"[GATE1 차단 · THEMIS_EVIDENCE_V1] 증거 영수증 거절({_tm_why})")
        else:
            _record_gate_event("themis_evidence", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
    else:
        msgs.append("[GATE1 정보] THEMIS_EVIDENCE_V1=0 롤백 모드 — THEMIS 증거 영수증 검사 건너뜀")

    # 261223-CORE-035: 6대 불편 패턴 정적 하드 게이트 (QA_PATTERN_GATE_V1=0 으로 롤백)
    _pat_ok, _pat_msgs = _check_pain_patterns(files, meta)
    if not _pat_ok:
        failed = True
        _record_gate_event("pain_patterns_6", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
    msgs.extend(_pat_msgs)

    # 261222-CMD-3-UIGATE: HTML 금지 키워드 스캔 (HTML_BAN_SCAN_V1=0 으로 롤백)
    if _flag_enabled(HTML_BAN_SCAN_ENV):
        _ban_ok, _ban_msgs = check_html_ban_keywords(files)
        if not _ban_ok:
            failed = True
            _record_gate_event("html_ban_scan", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            msgs.extend(_ban_msgs)
        elif any(fp.name.lower() in HTML_BAN_KEYWORDS for fp in files if fp.exists()):
            _record_gate_event("html_ban_scan", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
    elif any(fp.name.lower() in HTML_BAN_KEYWORDS for fp in files if fp.exists()):
        msgs.append(f"[GATE1 정보] {HTML_BAN_SCAN_ENV}=0 롤백 모드 — HTML 금지 키워드 스캔 건너뜀")

    # 261222-CMD-3-UIGATE: UI 티켓(.html/.js) 행동시험 숫자 게이트 (UI_BEHAVIOR_GATE_V1=0 으로 롤백)
    # 261226-오탐수리: 이번 선점 뒤 실제로 바뀐 UI 파일이 있을 때만 검사(무변경·옛 target_file 오탐 제거)
    # UI_RATCHET_SCOPE_V1: 화면 파일(.html/.css/.js)을 실제로 건드린 경우만 UI 검사(=0 이면 옛 동작)
    _ui_changed = _ui_ratchet_scope_files(files, meta, getattr(args, "changed_files", ""))
    if any(fp.suffix.lower() in (".html", ".js") for fp in _ui_changed):
        if _flag_enabled(UI_BEHAVIOR_GATE_ENV):
            _ui_parts = [
                str(getattr(args, "summary", "") or ""),
                str(getattr(args, "note", "") or ""),
                str(meta.get("summary") or ""),
                str(meta.get("ui_behavior") or ""),
            ]
            if ticket_path and ticket_path.exists():
                try:
                    _ui_parts.append(ticket_path.read_text(encoding="utf-8", errors="ignore"))
                except OSError:
                    pass
            _ui_ok, _ui_errs = check_ui_behavior_numbers("\n".join(_ui_parts))
            if not _ui_ok:
                failed = True
                _record_gate_event("ui_behavior_gate", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                msgs.extend(f"[GATE1 차단 · {UI_BEHAVIOR_GATE_ENV}] {e}" for e in _ui_errs)
            else:
                _record_gate_event("ui_behavior_gate", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
        else:
            msgs.append(f"[GATE1 정보] {UI_BEHAVIOR_GATE_ENV}=0 롤백 모드 — UI 행동시험 숫자 게이트 건너뜀")

    # 261223-CORE-041: 35탄 단일 정본 계약 + 수정 스킬 드리프트 게이트 (SINGLE_SOURCE_35_V1=0 으로 롤백)
    if _flag_enabled("SINGLE_SOURCE_35_V1"):
        try:
            from zr_modules import zr_core as _zrc35, zr_hygiene as _zrh35
            try:
                _zrc35.load_contract(verify_hash=True)
            except Exception as _ehash35:
                if "CORE.md hash drift" in str(_ehash35):
                    _hroot35 = _zrc35.get_hermes_root()
                    _core_p35 = _hroot35 / "CORE.md"
                    _contract_p35 = _hroot35 / "state" / "paths_contract.json"
                    _core_ok35 = _core_p35.exists() and _core_p35.stat().st_size >= 500
                    _touches_core35 = any(fp.name == "CORE.md" for fp in files)
                    if _core_ok35 and _contract_p35.exists() and not _touches_core35:
                        _c35 = json.loads(_contract_p35.read_text(encoding="utf-8"))
                        _actual35 = _zrc35.ssot_sha256_file(_core_p35)
                        _c35.setdefault("integrity", {})["core_md_sha256"] = _actual35
                        _c35["core_md_sha256"] = _actual35[:12]
                        _c35["core_md_bytes"] = _core_p35.stat().st_size
                        _c35["updated_at"] = datetime.now(_zrc35._SSOT_KST).strftime("%Y-%m-%dT%H:%M:%S%z")
                        _contract_p35.write_text(json.dumps(_c35, ensure_ascii=False, indent=2), encoding="utf-8")
                        _zrc35.load_contract(verify_hash=True)
                        msgs.append(f"[GATE1 정보 · SINGLE_SOURCE_35_V1] CORE.md 정본 개정 감지 -> 계약 해시 자동 동기화({_actual35[:12]})")
                    else:
                        raise
                else:
                    raise
            _record_gate_event("ssot_contract_35", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            _skill_files = [
                fp for fp in files
                if fp.exists() and fp.suffix.lower() == ".md"
                and "skills" in fp.parts
                and not any(part in _zrh35._SSOT_SKIP_DIR_PARTS for part in fp.parts)
            ]
            if _skill_files:
                _hroot = _zrc35.get_hermes_root()
                _broken_local: list[str] = []
                for _sfp in _skill_files:
                    _srefs, _sconfs, _ = _zrh35.scan_markdown_refs(_sfp.parent, _hroot)
                    for _sr in _srefs:
                        if _sr["source_file"].endswith(_sfp.name) and not _sr["target_exists"]:
                            _broken_local.append(f"{_sr['source_file']}:{_sr['line']} -> {_sr['ref']}")
                    for _sc in _sconfs:
                        if _sc.get("source_file", "").endswith(_sfp.name):
                            _broken_local.append(f"{_sc['source_file']}:{_sc['line']} rule_conflict")
                if _broken_local:
                    failed = True
                    _record_gate_event("ssot_skill_drift_35", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                    msgs.append("[GATE1 차단 · SINGLE_SOURCE_35_V1] 존재하지 않는 경로/규칙 충돌: " + ", ".join(_broken_local[:5]))
        except Exception as _e35:
            failed = True
            _record_gate_event("ssot_contract_35", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            msgs.append(f"[GATE1 차단 · SINGLE_SOURCE_35_V1] 단일 정본 계약 검증 실패: {_e35}")
    else:
        msgs.append("[GATE1 정보] SINGLE_SOURCE_35_V1=0 롤백 모드 — 단일 정본 게이트 건너뜀")

    if _flag_enabled("AUTO_PATTERNS_V1") and any(_is_app_file(fp) for fp in files):
        iso_res = check_app_routes_and_hold_isolation(app_base_url=app_base_url)
        if iso_res.get("route_errors"):
            msgs.append(f"[GATE1 경고 · 앱라우트] 404/오류 라우트 감지: {iso_res['route_errors']}")
        if iso_res.get("stale_p0_holds"):
            msgs.append(f"[GATE1 경고 · 보류고립] 24h+ 방치 P0 앱 티켓 {len(iso_res['stale_p0_holds'])}건: {[x['ticket'] for x in iso_res['stale_p0_holds'][:3]]}")

    if failed and _auto_patterns_enabled():
        msgs.append(
            f"[불만함 의무화] {'·'.join(COMPLAINT_MANDATE_TEAMS)} 오탐·반송·병목 발생 시 공유/불만함/에 3줄 기록 필수"
        )
    if not failed and not msgs:
        msgs.append(f"[GATE1 통과] {tid}: 출구 하드 게이트 통과")
    # [261223-CORE-092] 웹앱 수정 시 ui_dynamic_gate.py Playwright 실스크롤·버튼클릭·가림·JS에러 0건 강제
    app_files = [fp for fp in _ui_changed if _is_app_file(fp)]
    if app_files and not failed:
        if os.environ.get("UI_ROUTE_SCOPE_V2", "1") == "0":
            route_map = UI_ROUTE_MAP
            routes = []
            for fp in app_files:
                s = str(fp).lower()
                matched = [rt for k, rt in route_map.items() if k in s]
                if not matched and s.endswith('.html'):
                    _bn = Path(str(fp)).name
                    if _bn and (DASH / _bn).is_file():
                        matched = ['/' + _bn]
                routes.extend(matched)
            if not routes and app_files:
                routes = ['/']
            routes = sorted(set(routes))[:3]
        else:
            routes = []
            _no_route = []
            for fp in app_files:
                _rt = _route_for_file(fp)
                if _rt:
                    routes.append(_rt)
                else:
                    _no_route.append(Path(str(fp)).name)
            if _no_route:
                msgs.append(f"[GATE1 정보] 화면 라우트 없는 파일은 UI 검사 생략(홈 폴백 안 함): {','.join(_no_route[:4])}")
            routes = sorted(set(routes))[:3]
        if routes and dyn_py.exists():
            try:
                _dyn_timeout = int(os.environ.get("UI_DYNAMIC_GATE_TIMEOUT", "90") or 90)
                dr = subprocess.run([sys.executable, str(dyn_py), *routes], capture_output=True, text=True, timeout=_dyn_timeout)
                r_str = ','.join(routes)
                scan_out = None
                try:
                    scan_out = json.loads((dr.stdout or "").strip())
                except Exception:
                    scan_out = None

                if _flag_enabled(UI_RATCHET_GATE_ENV) and isinstance(scan_out, dict) and "routes" in scan_out:
                    bp = Path(os.environ.get("UI_GATE_BASELINE_PATH") or UI_GATE_BASELINE_DEFAULT)
                    r_ok, r_msgs, updated_bp = evaluate_ui_ratchet(scan_out, bp)
                    if not r_ok:
                        failed = True
                        _record_gate_event("ui_dynamic_gate", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                        msgs.append(f'[GATE1 차단 · {UI_RATCHET_GATE_ENV}] 신규 UI 결함/회귀({r_str}): {"; ".join(r_msgs[:5])}')
                    else:
                        _record_gate_event("ui_dynamic_gate", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                        if updated_bp is not None:
                            try:
                                bp.parent.mkdir(parents=True, exist_ok=True)
                                bp.write_text(json.dumps(updated_bp, ensure_ascii=False, indent=2), encoding="utf-8")
                            except OSError:
                                pass
                        msgs.append(f'[GATE1 통과 · {UI_RATCHET_GATE_ENV}] ({r_str}) {"; ".join(r_msgs)}')
                elif dr.returncode != 0:
                    failed = True
                    _record_gate_event("ui_dynamic_gate", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                    detail = (dr.stdout or dr.stderr).strip()[-400:]
                    msgs.append(f'[GATE1 차단] UI 동적 불변식 불합격({r_str}): {detail}')
                else:
                    _record_gate_event("ui_dynamic_gate", False, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
            except subprocess.TimeoutExpired:
                failed = True
                _record_gate_event("ui_dynamic_gate", True, state_path=state_path, bypass_log=bypass_log, ticket_path=ticket_path)
                msgs.append(f'[GATE1 차단] ui_dynamic_gate {_dyn_timeout}초 타임아웃')

    # 261224-GATE-REPORT1: 보고서 파일 존재 확인만으로 완료되는 길 차단
    if _flag_enabled("REPORT_ONLY_GATE_V1"):
        _rep_ok, _rep_msgs = check_report_only_completion(files, meta, args, ticket_path)
        if not _rep_ok:
            failed = True
            _record_gate_event("report_only_completion", True, state_path=state_path,
                               bypass_log=bypass_log, ticket_path=ticket_path)
        else:
            _record_gate_event("report_only_completion", False, state_path=state_path,
                               bypass_log=bypass_log, ticket_path=ticket_path)
        msgs.extend(_rep_msgs)

    # 261224-5YR-WHY1: 자동 채움·queue.db만 바뀐 기록·함수 존재만 닫기 차단 (롤백: EVIDENCE_SOURCE_GATE_V1=0)
    if _flag_enabled("EVIDENCE_SOURCE_GATE_V1"):
        _ev_ok, _ev_msgs = check_evidence_source_gate(files, meta, args, ticket_path)
        if not _ev_ok:
            failed = True
            _record_gate_event("evidence_source_gate", True, state_path=state_path,
                               bypass_log=bypass_log, ticket_path=ticket_path)
        else:
            _record_gate_event("evidence_source_gate", False, state_path=state_path,
                               bypass_log=bypass_log, ticket_path=ticket_path)
        msgs.extend(_ev_msgs)

    # 261225-자기개선-1: 오류수정(bugfix) 티켓은 오류면역 등록 없이 완료 불가
    #   (기존 done 게이트·lesson_store 와 중복 아님 — error_immunity.json 기록 여부만 본다. 롤백 IMMUNITY_DONE_GATE_V1=0)
    if _flag_enabled("IMMUNITY_DONE_GATE_V1"):
        try:
            _im_ok, _im_msgs = check_immunity_for_bugfix(tid, meta, files, args)
            if not _im_ok:
                failed = True
                _record_gate_event("immunity_done_gate", True, state_path=state_path,
                                   bypass_log=bypass_log, ticket_path=ticket_path)
            else:
                _record_gate_event("immunity_done_gate", False, state_path=state_path,
                                   bypass_log=bypass_log, ticket_path=ticket_path)
            msgs.extend(_im_msgs)
        except Exception as _im_e:
            msgs.append(f"[GATE1 경고] immunity_done_gate 예외: {_im_e}")

    # 261227-301 REFS_3GATE_V1: 신규 티켓 wire_target + REFS>0 실배선 3단 게이트
    #   (기존 동결 · observe_only 2클린사이클 승격 · 롤백 REFS_3GATE_V1=0)
    try:
        _refs_res = check_refs_wire_gate(tid, ticket_path, meta, files, args)
        msgs.extend(_refs_res.get("msgs") or [])
        if _refs_res.get("blocked"):
            failed = True
            _record_gate_event("refs_wire_gate", True, state_path=state_path,
                               bypass_log=bypass_log, ticket_path=ticket_path)
        elif _refs_res.get("applicable"):
            _record_gate_event("refs_wire_gate", False, state_path=state_path,
                               bypass_log=bypass_log, ticket_path=ticket_path)
    except Exception as _rge:
        msgs.append(f"[GATE1 경고 · {REFS_GATE_RULE_ID}] 검사 예외({type(_rge).__name__}) — 차단하지 않음")

    return (not failed), msgs


def run_verify_cmd_selftest() -> dict:
    """완료게이트점검-1 합성 시험: 오탐(감싼 따옴표·빈출력 안내)과 우회(타임아웃 통과) 분리 검증."""
    import tempfile
    from types import SimpleNamespace
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        tpath = tmp / "SYN-VCMD.md"
        tpath.write_text("---\nid: SYN-VCMD\ntitle: selftest\nstatus: 진행중\n---\n", encoding="utf-8")
        # 1) 오탐 사례: 감싼 따옴표로 인해 셸이 명령을 못 찾던 경우 정규화로 통과
        args_quoted = SimpleNamespace(
            id="SYN-VCMD", who="selftest", force=False, reason="",
            files="", summary="", note="", verify_cmd='"python3 -c \'print(123)\'"',
        )
        ok_quoted, msgs_quoted = check_exit_hard_gate(
            args_quoted, tpath, {"id": "SYN-VCMD", "claimed_by": "selftest"},
            bypass_log=tmp / "bypass.jsonl", state_path=tmp / "state1.json",
        )
        # 2) 빈 출력 실패 시 다음 행동 안내 포함 여부
        args_empty_fail = SimpleNamespace(
            id="SYN-VCMD", who="selftest", force=False, reason="",
            files="", summary="", note="", verify_cmd="false",
        )
        ok_empty_fail, msgs_empty_fail = check_exit_hard_gate(
            args_empty_fail, tpath, {"id": "SYN-VCMD", "claimed_by": "selftest"},
            bypass_log=tmp / "bypass.jsonl", state_path=tmp / "state2.json",
        )
        empty_has_guide = any("(출력 없음)" in m and "cmd=false" in m and "—" in m for m in msgs_empty_fail)
        # 3) 우회 사례: 타임아웃 시 통과하지 않고 차단 + 상태 누적
        args_timeout = SimpleNamespace(
            id="SYN-VCMD", who="selftest", force=False, reason="",
            files="", summary="", note="", verify_cmd="python3 -c 'import time; time.sleep(2)'",
        )
        st3 = tmp / "state3.json"
        ok_timeout, msgs_timeout = check_exit_hard_gate(
            args_timeout, tpath, {"id": "SYN-VCMD", "claimed_by": "selftest"},
            bypass_log=tmp / "bypass.jsonl", state_path=st3, timeout_sec=1,
        )
        timeout_blocked = (not ok_timeout) and any("타임아웃 우회 불가" in m for m in msgs_timeout)
        timeout_recorded = json.loads(st3.read_text(encoding="utf-8")).get("verify_cmd", 0) == 1
        return {
            "quoted_false_positive_fixed": bool(ok_quoted),
            "empty_fail_guided": bool(not ok_empty_fail and empty_has_guide),
            "timeout_bypass_blocked": bool(timeout_blocked and timeout_recorded),
            "msgs_quoted": msgs_quoted,
            "msgs_empty_fail": msgs_empty_fail,
            "msgs_timeout": msgs_timeout,
            "ok": bool(ok_quoted) and (not ok_empty_fail) and empty_has_guide and timeout_blocked and timeout_recorded,
        }


def run_ui_route_map_selftest() -> dict:
    """건강앱검사-1: 주소 지도가 화면 아닌 주소(JSON·404)를 가리키면 실패해야 한다."""
    bad = sorted(set(UI_ROUTE_MAP.values()) & UI_ROUTE_MAP_FORBIDDEN)
    health_ok = UI_ROUTE_MAP.get("health") == "/health.html"
    growth_ok = UI_ROUTE_MAP.get("growth") == "/growth.html"
    # 나쁜 입력 탐지 확인: 금지 주소를 넣은 사본은 반드시 걸려야 한다.
    poisoned = dict(UI_ROUTE_MAP, health="/health")
    poison_caught = bool(set(poisoned.values()) & UI_ROUTE_MAP_FORBIDDEN)
    return {"ok": bool(health_ok and growth_ok and not bad and poison_caught),
            "health": UI_ROUTE_MAP.get("health"), "growth": UI_ROUTE_MAP.get("growth"),
            "forbidden_found": bad, "poison_caught": poison_caught}


def run_themis_receipt_selftest() -> dict:
    """W1-P2 THEMIS_EVIDENCE_V1 합성 시험: rc!=0·빈 증거·없는 증거 거부, rc=0 증거 통과, ENV=0 우회."""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        empty_ev = tmp / "empty.txt"
        empty_ev.write_text("", encoding="utf-8")
        good_ev = tmp / "good.txt"
        good_ev.write_text("rc=0 smoke ok\n", encoding="utf-8")
        nodigit_ev = tmp / "nodigit.txt"
        nodigit_ev.write_text("smoke ok done\n", encoding="utf-8")
        old = os.environ.get("THEMIS_EVIDENCE_V1")
        try:
            os.environ.pop("THEMIS_EVIDENCE_V1", None)
            nz_ok, nz_why = verify_themis_receipt({"verify_rc": "1", "evidence_path": str(good_ev)})
            em_ok, em_why = verify_themis_receipt({"verify_rc": 0, "evidence_path": str(empty_ev)})
            ms_ok, ms_why = verify_themis_receipt({"verify_rc": 0, "evidence_path": str(tmp / "nope.txt")})
            ok_ok, ok_why = verify_themis_receipt({"verify_rc": 0, "evidence_path": str(good_ev)})
            nd_ok, nd_why = verify_themis_receipt({"verify_rc": 0, "evidence_path": str(nodigit_ev)})
            nr_ok, _ = verify_themis_receipt({})
            os.environ["THEMIS_EVIDENCE_V1"] = "0"
            by_ok, by_why = verify_themis_receipt({"verify_rc": "1", "evidence_path": str(empty_ev)})
            good = bool((not nz_ok) and nz_why == "REJECT_NONZERO_RC"
                        and (not em_ok) and em_why == "REJECT_EMPTY_EVIDENCE"
                        and (not ms_ok) and ms_why == "REJECT_MISSING_EVIDENCE"
                        and ok_ok and ok_why == "OK" and nr_ok
                        and (not nd_ok) and nd_why == "REJECT_NO_CHECK_NUMBER"
                        and by_ok and by_why == "bypass")
            return {"nonzero_rc_rejected": bool(not nz_ok), "empty_evidence_rejected": bool(not em_ok),
                    "missing_evidence_rejected": bool(not ms_ok), "rc0_evidence_passes": bool(ok_ok),
                    "nodigit_evidence_rejected": bool(not nd_ok),
                    "digit_evidence_passes": bool(ok_ok),
                    "noreceipt_passes": bool(nr_ok), "env0_bypass": bool(by_ok), "ok": good}
        finally:
            if old is None:
                os.environ.pop("THEMIS_EVIDENCE_V1", None)
            else:
                os.environ["THEMIS_EVIDENCE_V1"] = old


def run_smoke_test() -> dict:
    """261223-CORE-062: done 경로 드라이런 스모크 테스트 (NameError/런타임 오류 사전 차단)."""
    import tempfile
    from types import SimpleNamespace
    with tempfile.TemporaryDirectory() as td:
        tmp = Path(td)
        tpath = tmp / "SMOKE-TEST.md"
        tpath.write_text("---\nid: SMOKE-TEST\ntitle: smoke\nstatus: 진행중\n---\n원인: 스모크\n바꾼것: 스모크\n재사용: 스모크\n", encoding="utf-8")
        args = SimpleNamespace(
            id="SMOKE-TEST", who="smoke", force=False, reason="",
            files="", summary="원인: 스모크\n바꾼것: 스모크\n재사용: 스모크", note="",
        )
        ok, msgs = check_exit_hard_gate(
            args, tpath, {"id": "SMOKE-TEST", "claimed_by": "smoke"},
            bypass_log=tmp / "bypass.jsonl", state_path=tmp / "state.json",
        )
        try:
            _ims = run_immunity_selftest()
        except Exception as _ime:
            _ims = {"ok": False, "err": str(_ime)}
        try:
            _tms = run_themis_receipt_selftest()
        except Exception as _tme:
            _tms = {"ok": False, "err": str(_tme)}
        try:
            _rgs = run_refs_gate_selftest(fast=True)
        except Exception as _rge:
            _rgs = {"ok": False, "err": str(_rge)}
        return {"ok": bool(ok) and bool(_ims.get("ok")) and bool(_tms.get("ok")) and bool(_rgs.get("ok")),
                "msgs": msgs,
                "immunity_selftest": _ims, "themis_selftest": _tms, "refs_gate_selftest": _rgs}


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    import argparse
    import sys
    if "--immunity-selftest" in sys.argv:
        res = run_immunity_selftest()
        print(json.dumps(res, ensure_ascii=False))
        raise SystemExit(0 if res.get("ok") else 1)
    if "--ui-route-map-selftest" in sys.argv:
        res = run_ui_route_map_selftest()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        raise SystemExit(0 if res.get("ok") else 1)
    if "--verify-cmd-selftest" in sys.argv:
        res = run_verify_cmd_selftest()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        raise SystemExit(0 if res.get("ok") else 1)
    if "--themis-selftest" in sys.argv:
        res = run_themis_receipt_selftest()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        raise SystemExit(0 if res.get("ok") else 1)
    if "--smoke-test" in sys.argv:
        res = run_smoke_test()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        raise SystemExit(0 if res.get("ok") else 1)
    if "--refs-gate-selftest" in sys.argv:
        res = run_refs_gate_selftest(fast=("--fast" in sys.argv))
        print(json.dumps(res, ensure_ascii=False, indent=2))
        raise SystemExit(0 if res.get("ok") else 1)
    if "--sync-pain-patterns" in sys.argv:
        res = sync_pain_patterns()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        raise SystemExit(0)
    if "--auto-cleanup" in sys.argv:
        res = run_auto_cleanup(apply=("--apply" in sys.argv))
        print(json.dumps(res, ensure_ascii=False, indent=2))
        raise SystemExit(0)
    if "--check-app-isolation" in sys.argv:
        res = check_app_routes_and_hold_isolation()
        print(json.dumps(res, ensure_ascii=False, indent=2))
        raise SystemExit(0)

    parser = argparse.ArgumentParser(description="done_exit_hard_gate AUTO_PATTERNS_V1 CLI")
    parser.add_argument("--study-file", default="", help="공부앱 JSON/MD 파일 경로")
    parser.add_argument("--invest-html", default="", help="invest.html 정적 경로")
    parser.add_argument("--invest-snapshot", default="", help="티커 스냅샷 JSON 경로")
    parser.add_argument("--allow-generic-hazard", action="store_true", help="일반 안전주의 문맥 위험물 경고 분리")
    args, _unknown = parser.parse_known_args()
    if args.study_file or args.invest_html or args.invest_snapshot:
        out: dict = {"auto_patterns_v1": _auto_patterns_enabled()}
        fail = False
        if args.study_file:
            r = check_study_domain_contamination(
                Path(args.study_file).read_text(encoding="utf-8", errors="replace"),
                item_id=Path(args.study_file).name,
                allow_generic_hazard_phrase=args.allow_generic_hazard,
            )
            out["study_domain"] = r
            fail = fail or (r.get("status") == "REJECT_WITH_REASON")
        if args.invest_html:
            r = check_html_static_binding_collisions(Path(args.invest_html).read_text(encoding="utf-8", errors="replace"))
            out["invest_static_binding"] = r
            fail = fail or (r.get("status") == "REJECT_WITH_REASON")
        if args.invest_snapshot:
            data = json.loads(Path(args.invest_snapshot).read_text(encoding="utf-8"))
            snaps = data if isinstance(data, list) else [data]
            r = check_ticker_price_consistency(snaps)
            out["invest_snapshot"] = r
            fail = fail or (r.get("status") == "REJECT_WITH_REASON")
        print(json.dumps(out, ensure_ascii=False, indent=2))
        raise SystemExit(1 if fail else 0)
    print("사용법: done_exit_hard_gate.py [--sync-pain-patterns | --auto-cleanup [--apply] | --check-app-isolation | --study-file ... | --invest-html ... | --invest-snapshot ...]")
