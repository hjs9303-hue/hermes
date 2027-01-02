#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""astra_consult_v6.py — consult_1turn_astra v6 어댑터 (2027-01-02, 슬롯1).

codex_guard_wrapper.consult_1turn_astra() 의 v6 본체. wrapper 는 이 모듈로 위임만 한다(최소 diff).
 1) 반환 계약 고정: ok, text, total_tokens, elapsed_s, worker_id, empty_guard, error (+부가 키)
 2) 20자 미만 빈 응답은 OK:True 여도 ok=False (empty_guard=True)
 3) 거시→미시 맥락 팩 v6: 기존 v5 4축 + 실시간 시스템 사실
    (docker ps -a 요약 · 주요 마운트 여유 · 정본 존재 여부 · 관련 스크립트 실물 · repomix 압축 스니펫)
 4) 0토큰 해시 캐시: goal + facts_hash, TTL 30분, force=True 우회 — ~/.hermes/state/astra_consult_cache.json
 5) 계정 자동 선택: router_core.quota_pick_account(실측 한도) 재사용 + 슬롯 잠금 여유 우선
    (codex_auto_2 고정 대신 실시간 여유가 큰 계정)
 6) slot_busy · 빈 응답 · 타임아웃 등 실패 시 다른 계정으로 "1회만" 자동 폴백
 7) 자문 결과의 '채택 원리' 1~2줄을 kg.db hive_lessons 에 중복 방지 저장
    (zr_core_ssot_a.hive_brief_record_lesson 재사용 — fingerprint 병합)

1초 롤백(마스터): ASTRA_CONSULT_V6=0 → wrapper 가 v5 원 경로를 그대로 실행.
세부 롤백 스위치(모두 기본 1=켜짐):
  ASTRA_CTXPACK_V6=0 (거시미시 v6 확장 끄기) · ASTRA_CTXPACK_REPOMIX_V1=0 (repomix 끄기)
  ASTRA_CONSULT_CACHE_V1=0 (캐시 끄기) · ASTRA_CONSULT_ACCOUNT_AUTO_V1=0 (계정 자동선택 끄기 → 기존 고정)
  ASTRA_CONSULT_FALLBACK_V1=0 (1회 폴백 끄기) · ASTRA_CONSULT_LESSON_V1=0 (kg 교훈 저장 끄기)
"""
from __future__ import annotations

import datetime as dt
import fcntl
import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import Any

HERMES_ROOT = Path.home() / ".hermes"
CONTRACT_KEYS = ("ok", "text", "total_tokens", "elapsed_s", "worker_id", "empty_guard", "error")
MIN_TEXT_CHARS = 20
CACHE_TTL_SEC = 1800.0
CACHE_MAX_ENTRIES = 40
CACHE_SCHEMA = "astra_consult_cache_v1"
CACHE_PATH = HERMES_ROOT / "state" / "astra_consult_cache.json"
DEFAULT_WORKER_ORDER = ("codex_auto", "codex_auto_2", "codex_auto_3")
CONSULT_MODEL = "gpt-6.3-astra"
DISABLED_VALUES = {"0", "false", "no", "off"}

# ctxpack v6 상한(폭주 방지)
CTXPACK_V6_EXTRA_MAX_CHARS = 6000
REPOMIX_MAX_CHARS = 4000
REPOMIX_MAX_FILES = 3
REPOMIX_MAX_FILE_BYTES = 120_000
REPOMIX_MAX_TOTAL_BYTES = 240_000
REPOMIX_TIMEOUT_SEC = 15.0
DOCKER_TIMEOUT_SEC = 2.5

DEFAULT_FMT = (
    "임의로 1~2개로 줄이지 말고, 관련된 영역·코어마다 가능한 개선안을 최소 5가지 이상씩 "
    "빠짐없이 열어 쉬운 한글로 제시한 뒤 순이익·안전성·구현 난이도 기준 우선순위 순으로 정렬하라. "
    "마지막에 전체 TOP 5와 피해야 할 것(중복 신설·잠금 위반)을 짚으라."
)
PRINCIPLE_REQUEST = (
    "\n\n맨 마지막에 '채택 원리: ' 로 시작하는 줄을 1~2줄로 적어라 "
    "(다음 자문에 재사용할 핵심 원리만, 각 120자 이내)."
)


# ───────────────────────── 공통 유틸 ─────────────────────────
def _flag(name: str, default: str = "1") -> bool:
    return os.environ.get(name, default).strip().lower() not in DISABLED_VALUES


def _script_dir() -> Path:
    return Path(__file__).resolve().parent


def _ensure_scripts_path() -> None:
    sd = str(_script_dir())
    if sd not in sys.path:
        sys.path.insert(0, sd)


def _int_or_none(v: Any) -> int | None:
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return int(v)
    try:
        return int(str(v))
    except Exception:
        return None


def contract_result(*, ok: bool, text: str = "", total_tokens: int | None = None,
                    elapsed_s: float = 0.0, worker_id: str = "", empty_guard: bool = False,
                    error: str = "", **extra: Any) -> dict[str, Any]:
    """v6 고정 반환 계약. 계약 7키가 항상 먼저 오고, 부가 키는 뒤에 붙는다."""
    out: dict[str, Any] = {
        "ok": bool(ok),
        "text": str(text or ""),
        "total_tokens": total_tokens,
        "elapsed_s": round(float(elapsed_s or 0.0), 3),
        "worker_id": str(worker_id or ""),
        "empty_guard": bool(empty_guard),
        "error": str(error or ""),
    }
    out.update(extra)
    return out


def is_empty_guarded(text: Any) -> bool:
    """20자 미만(공백 제거 후 아님 — strip 기준) 빈 응답 가드."""
    return len(str(text or "").strip()) < MIN_TEXT_CHARS


def extract_total_tokens(raw: Any) -> int | None:
    if not isinstance(raw, dict):
        return None
    cands = [
        ((raw.get("telemetry") or {}).get("token_usage") or {}).get("total_tokens")
        if isinstance(raw.get("telemetry"), dict) else None,
        ((raw.get("quota") or {}).get("token_usage") or {}).get("total_tokens")
        if isinstance(raw.get("quota"), dict) else None,
        (raw.get("token_usage") or {}).get("total_tokens") if isinstance(raw.get("token_usage"), dict) else None,
        raw.get("total_tokens"),
    ]
    for c in cands:
        n = _int_or_none(c)
        if n is not None:
            return n
    return None


def normalize_raw_result(raw: Any, worker_id: str, elapsed_s: float) -> dict[str, Any]:
    """run_astra_exec 반환(성공/실패 어느 쪽이든) → v6 계약 dict."""
    r = raw if isinstance(raw, dict) else {}
    raw_ok = bool(r.get("ok"))
    text = ""
    if raw_ok:
        for key in ("stdout", "text"):
            if isinstance(r.get(key), str):
                text = r[key]
                break
    empty = bool(raw_ok and is_empty_guarded(text))
    ok = bool(raw_ok and not empty)
    if ok:
        err = ""
    elif empty:
        err = "empty_response_lt20"
    else:
        err = str(r.get("reason") or r.get("action") or r.get("error") or "unknown_error")[:200]
    total = extract_total_tokens(r)
    action = str(r.get("action") or "")
    extra: dict[str, Any] = {
        "raw_ok": raw_ok,
        "action": action,
        "reason": str(r.get("reason") or "")[:200],
        "model": str(r.get("model_used") or r.get("model") or CONSULT_MODEL),
        "total_tokens_known": total is not None,
    }
    if empty:
        extra["partial_text_chars"] = len(text.strip())
    return contract_result(ok=ok, text=text, total_tokens=total, elapsed_s=elapsed_s,
                           worker_id=worker_id, empty_guard=empty, error=err, **extra)


# ───────────────────────── 0토큰 해시 캐시 ─────────────────────────
def _cache_path() -> Path:
    return Path(os.environ.get("ASTRA_CONSULT_CACHE_PATH") or CACHE_PATH)


def cache_key(goal: str, facts_0tok: str, effort: str, response_format: str) -> str:
    payload = json.dumps({
        "goal": (goal or "").strip(),
        "facts_hash": hashlib.sha256((facts_0tok or "").encode("utf-8")).hexdigest(),
        "effort": (effort or "").strip().lower(),
        "fmt": (response_format or "").strip(),
    }, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:32]


def _cache_load(path: Any) -> dict[str, Any]:
    try:
        d = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("entries"), dict):
            return d
    except Exception:
        pass
    return {"schema": CACHE_SCHEMA, "entries": {}}


def cache_lookup(path: Any, key: str, now: float | None = None, ttl: float | None = None) -> dict[str, Any] | None:
    ttl = CACHE_TTL_SEC if ttl is None else float(ttl)
    now = time.time() if now is None else float(now)
    e = _cache_load(path)["entries"].get(key)
    if not isinstance(e, dict):
        return None
    try:
        ts = float(e.get("ts"))
    except Exception:
        return None
    age = now - ts
    if age < 0 or age > ttl:
        return None
    if not isinstance(e.get("text"), str) or is_empty_guarded(e.get("text")):
        return None
    out = dict(e)
    out["age_s"] = round(age, 1)
    return out


def cache_store(path: Any, key: str, *, goal: str, text: str, worker_id: str, model: str,
                orig_total_tokens: int | None, now: float | None = None, ttl: float | None = None) -> bool:
    now = time.time() if now is None else float(now)
    ttl = CACHE_TTL_SEC if ttl is None else float(ttl)
    p = Path(path)
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        dir_fd = os.open(str(p.parent), os.O_RDONLY)
    except Exception:
        return False
    try:
        fcntl.flock(dir_fd, fcntl.LOCK_EX)
        entries = _cache_load(p)["entries"]
        kept: dict[str, Any] = {}
        for k, e in entries.items():
            if not isinstance(e, dict):
                continue
            try:
                ts = float(e.get("ts"))
            except Exception:
                continue
            if now - ts <= ttl:
                kept[k] = e
        old = kept.get(key) if isinstance(kept.get(key), dict) else {}
        kept[key] = {
            "ts": now,
            "goal": (goal or "")[:200],
            "text": str(text or ""),
            "worker_id": str(worker_id or ""),
            "model": str(model or ""),
            "orig_total_tokens": orig_total_tokens,
            "hits": int(old.get("hits") or 0),
        }
        if len(kept) > CACHE_MAX_ENTRIES:
            drop = len(kept) - CACHE_MAX_ENTRIES
            for k, _ in sorted(kept.items(), key=lambda kv: float(kv[1].get("ts") or 0))[:drop]:
                kept.pop(k, None)
        d = {"schema": CACHE_SCHEMA,
             "updated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
             "ttl_sec": int(ttl), "entries": kept}
        tmp = str(p) + f".tmp.{os.getpid()}"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(d, fh, ensure_ascii=False)
        os.replace(tmp, p)
        return True
    except Exception:
        return False
    finally:
        try:
            fcntl.flock(dir_fd, fcntl.LOCK_UN)
        except Exception:
            pass
        try:
            os.close(dir_fd)
        except Exception:
            pass


# ───────────────────────── 계정 자동 선택 + 슬롯 여유 ─────────────────────────
def _quota_rc() -> Any:
    _ensure_scripts_path()
    import router_core as _rc  # noqa: PLC0415
    return _rc


def slot_free(host: Any, worker_id: str, max_slots: int | None = None) -> bool:
    """run_codex_exec 의 슬롯 잠금과 같은 규칙으로 잠금 여유를 비파괴 probing 한다."""
    cfg = (getattr(host, "CODEX_AUTO_SLOT_CONFIG", None) or {}).get(worker_id) if host is not None else None
    if not isinstance(cfg, dict) or not cfg.get("lock_path"):
        return True
    lock_path = Path(str(cfg.get("lock_path")))
    try:
        ms = int(max_slots) if max_slots is not None else int(os.environ.get("CODEX_SLOTS_PER_ACCOUNT", "1") or "1")
    except Exception:
        ms = 1
    ms = max(1, ms)
    for i in range(ms):
        cand = lock_path if i == 0 else Path(f"{lock_path}.slot{i}")
        try:
            with open(cand, "a", encoding="utf-8") as lf:
                try:
                    fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except BlockingIOError:
                    continue
                try:
                    fcntl.flock(lf, fcntl.LOCK_UN)
                except Exception:
                    pass
                return True
        except Exception:
            return True  # 잠금 파일 접근 불가 → 판단 보류(가능으로 간주)
    return False


def order_candidates(host: Any, preferred: str = "", ledger_path: str | None = None,
                     now: float | None = None, probe_slot: bool = True,
                     ledger: dict[str, Any] | None = None) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """자문 후보 계정 순서.

    ① router_core.quota_pick_account(실측 5h/7d 잔여·30분 신선도·unknown 은 여유로 치지 않음) 재사용
    ② 슬롯 잠금 여유 있는 계정 우선, 한도 초과(exhausted) 계정은 뒤로
    ③ preferred(호출자가 명시한 worker_id)는 맨 앞 고정
    """
    slots_cfg = getattr(host, "CODEX_AUTO_SLOT_CONFIG", None)
    slots = list(slots_cfg.keys()) if isinstance(slots_cfg, dict) and slots_cfg else list(DEFAULT_WORKER_ORDER)
    preferred = str(preferred or "").strip()
    eligible: list[str] = []
    rejected: list[dict[str, Any]] = []
    for w in slots:
        g = host.evaluate_guard(worker_id=w) if host is not None and hasattr(host, "evaluate_guard") else {"action": "ready"}
        if str(g.get("action") or "") == "ready":
            eligible.append(w)
        else:
            rejected.append({"worker_id": w, "why": str(g.get("action") or g.get("reason") or "not_ready")})
    if not eligible:
        return [], rejected

    ordered: list[dict[str, Any]] = []
    quota_reason = "router_core_unavailable"
    try:
        rc = _quota_rc()
        led = ledger if isinstance(ledger, dict) and "accounts" in ledger else None
        pick = rc.quota_pick_account(
            "codex", candidates=tuple(eligible), ledger=led, now=now,
            path=(str(ledger_path) if (led is None and ledger_path) else None),
        )
        quota_reason = str(pick.get("reason") or "")
        states = pick.get("candidates") if isinstance(pick.get("candidates"), list) else []
        by_acct: dict[str, dict[str, Any]] = {}
        order_names: list[str] = []
        for st in states:
            if not isinstance(st, dict):
                continue
            a = str(rc.quota_canonical_account(st.get("account") or "") or "")
            if a in eligible and a not in order_names:
                order_names.append(a)
                by_acct[a] = st
        for w in eligible:
            if w not in order_names:
                order_names.append(w)
        for w in order_names:
            st = by_acct.get(w) or {}
            ordered.append({
                "worker_id": w,
                "slot_free": bool(slot_free(host, w)) if probe_slot else True,
                "state": st.get("state"),
                "score": st.get("score"),
                "exhausted": bool(st.get("exhausted")),
                "remaining_5h": st.get("primary_5h_remaining_percent"),
                "remaining_7d": st.get("secondary_7d_remaining_percent"),
                "quota_reason": quota_reason,
            })

        def _key(it: dict[str, Any]) -> tuple[int, int, int]:
            return (0 if (preferred and it["worker_id"] == preferred) else 1,
                    0 if it["slot_free"] else 1,
                    0 if not it["exhausted"] else 1)

        ordered.sort(key=_key)  # stable: 같은 그룹 안에서는 quota_pick_account 잔여 순서 유지
    except Exception as exc:
        ordered = [{
            "worker_id": w,
            "slot_free": bool(slot_free(host, w)) if probe_slot else True,
            "state": None, "score": None, "exhausted": False,
            "remaining_5h": None, "remaining_7d": None,
            "quota_reason": f"router_core_error:{type(exc).__name__}",
        } for w in eligible]
        ordered.sort(key=lambda it: (0 if (preferred and it["worker_id"] == preferred) else 1,
                                     0 if it["slot_free"] else 1))
    return ordered, rejected


# ───────────────────────── 거시→미시 맥락 팩 v6 ─────────────────────────
DOMAIN_RULES = (
    ("ops", ("실패", "복구", "백업", "에러", "오류", "충돌", "잠금", "데몬", "타이머", "부하", "크래시", "로그", "재시작", "장애", "고장", "지연")),
    ("container", ("도커", "docker", "컨테이너", "compose", "이미지", "기동", "재기동")),
    ("storage", ("마운트", "디스크", "용량", "nas", "저장소", "파티션", "증설", "드라이브", "ssd", "hdd", "스토리지")),
    ("design", ("디자인", "css", "ui", "시안", "앱", "히어로", "폰트", "색상", "스킨", "화면", "레이아웃")),
    ("consult", ("자문", "상담", "코덱스", "아스트라", "모델", "토큰", "프롬프트", "캐시", "턴", "호출")),
    ("structure", ("구조", "코어", "리팩토", "분리", "모듈", "의존", "배선", "아키텍처", "정리")),
    ("data", ("db", "sqlite", "kg", "데이터", "정본", "큐", "티켓", "원장")),
)
_STOP_TOKENS = {"자문", "요청", "방법", "구조", "개선", "확인", "진행", "정리", "검토", "설계", "부품", "문제",
                "현재", "우리", "전체", "바로", "연속", "원인", "분석", "전환", "최종", "감리", "그리고", "위해", "대한"}


def detect_domains(goal: str) -> set[str]:
    g = (goal or "").lower()
    doms = {name for name, kws in DOMAIN_RULES if any(k in g for k in kws)}
    return doms or {"general"}


def _goal_tokens(goal: str) -> list[str]:
    """목표문 토큰 — 밑줄식별자(consult_1turn_astra)도 부분어(consult·1turn·astra)로 쪼개 매칭률을 높인다."""
    raw = re.findall(r"[가-힣]{2,}|[a-zA-Z0-9]{2,}", (goal or "").lower())
    return [t for t in dict.fromkeys(raw) if t not in _STOP_TOKENS][:14]


def _disk_free_line() -> tuple[list[str], int]:
    """주요 마운트(/, /mnt/*) 여유. statvfs 가 매달릴 수 있어 스레드 0.6초 상한."""
    targets: list[tuple[str, str]] = [("루트(/)", "/")]
    try:
        for name in sorted(os.listdir("/mnt"))[:6]:
            p = os.path.join("/mnt", name)
            if os.path.ismount(p):
                targets.append((name, p))
    except Exception:
        pass

    def _probe(p: str) -> tuple[float, float] | None:
        box: list[Any] = [None]

        def _run() -> None:
            try:
                u = shutil.disk_usage(p)
                box[0] = (float(u.total), float(u.free))
            except Exception:
                box[0] = None

        t = threading.Thread(target=_run, daemon=True)
        t.start()
        t.join(0.6)
        return box[0]

    def _fmt(n: float) -> str:
        for unit in ("B", "K", "M", "G", "T"):
            if n < 1024 or unit == "T":
                return f"{n:.0f}{unit}" if unit in ("B", "K", "M") else f"{n:.1f}{unit}"
            n /= 1024.0
        return f"{n:.1f}T"

    items: list[str] = []
    for label, p in targets:
        u = _probe(p)
        if u:
            items.append(f"{label} 여유 {_fmt(u[1])}/{_fmt(u[0])}")
    return items, len(targets)


def _docker_summary(goal: str, doms: set[str]) -> dict[str, Any]:
    """docker ps -a 요약. 실패/미설치 시 조용히 생략(fail-open)."""
    out: dict[str, Any] = {"ok": False, "total": 0, "running": 0, "stopped_names": [], "matched_names": []}
    if not shutil.which("docker"):
        return out
    try:
        pr = subprocess.run(["docker", "ps", "-a", "--format", "{{.Names}}|{{.State}}"],
                            capture_output=True, text=True, timeout=DOCKER_TIMEOUT_SEC)
        if pr.returncode != 0:
            return out
    except Exception:
        return out
    toks = _goal_tokens(goal)
    rows = [ln.strip().split("|", 1) for ln in (pr.stdout or "").splitlines() if "|" in ln]
    running = sum(1 for r in rows if len(r) == 2 and r[1].lower().startswith("running"))
    stopped = [r[0] for r in rows if len(r) == 2 and not r[1].lower().startswith("running")]
    matched = [r[0] for r in rows if len(r) >= 1 and any(t in r[0].lower() for t in toks)]
    out.update({"ok": True, "total": len(rows), "running": running,
                "stopped_names": stopped[:5], "matched_names": matched[:5]})
    return out


def _canon_matrix(goal: str) -> str:
    """정본 존재 여부 + 상태파일 신선도(분)."""
    items: list[str] = []
    for label, rel in (("PLAYBOOK", "docs/PLAYBOOK_CURRENT.md"), ("CORE", "CORE.md"),
                       ("N100_MAP", "N100_MAP.md"), ("AGENTS", "AGENTS.md")):
        items.append(f"{label}{'✓' if (HERMES_ROOT / rel).is_file() else '✗'}")
    now = time.time()
    for label, rel in (("큐SSOT", "state/queue_counts_ssot.json"),
                       ("한도원장", "state/receipts/quota_ledger_latest.json"),
                       ("kg.db", "data/kg.db")):
        p = HERMES_ROOT / rel
        try:
            age_min = int(max(0.0, now - p.stat().st_mtime) // 60)
            items.append(f"{label}✓({age_min}분전)")
        except Exception:
            items.append(f"{label}✗")
    return " · ".join(items)


def _matched_real_scripts(goal: str) -> list[dict[str, Any]]:
    """goal 토큰으로 layer_map + scripts 폴더 실물 파일명을 매칭한다(매칭 많은 순, 최대 6개, 존재·크기 포함)."""
    toks = _goal_tokens(goal)
    if not toks:
        return []
    pool_names: list[str] = []
    try:
        slm = HERMES_ROOT / "state/scripts_layer_map.json"
        if slm.is_file():
            data = json.loads(slm.read_text(encoding="utf-8", errors="ignore"))
            for key in ("core", "adapters"):
                v = data.get(key)
                if isinstance(v, list):
                    for item in v:
                        nm = (item.get("name") or item.get("path") or "") if isinstance(item, dict) else str(item)
                        if nm:
                            pool_names.append(os.path.basename(str(nm)))
                elif isinstance(v, dict):
                    pool_names.extend(os.path.basename(str(k)) for k in v.keys())
    except Exception:
        pass
    try:
        pool_names.extend(n for n in os.listdir(HERMES_ROOT / "scripts") if n.endswith(".py"))
    except Exception:
        pass
    scored: list[tuple[int, str]] = []
    for nm in dict.fromkeys(pool_names):
        low = nm.lower()
        sc = sum(1 for t in toks if t in low)
        if sc > 0:
            scored.append((sc, nm))
    scored.sort(key=lambda x: (-x[0], len(x[1]), x[1]))
    return _scripts_exist_rows([nm for _, nm in scored[:6]])


def _scripts_exist_rows(names: list[str]) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    sdir = HERMES_ROOT / "scripts"
    for nm in names[:6]:
        p = sdir / nm
        try:
            st = p.stat()
            rows.append({"name": nm, "path": str(p), "exists": True, "size": int(st.st_size), "mtime": st.st_mtime})
        except Exception:
            rows.append({"name": nm, "path": str(p), "exists": False, "size": 0, "mtime": 0})
    return rows


def _repomix_select_files(rows: list[dict[str, Any]],
                          max_files: int = REPOMIX_MAX_FILES,
                          max_file_bytes: int = REPOMIX_MAX_FILE_BYTES,
                          max_total_bytes: int = REPOMIX_MAX_TOTAL_BYTES) -> list[str]:
    """repomix 에 넣을 파일을 크기 상한 안에서 작은 것부터 고른다(폭주 방지)."""
    cands = [r for r in (rows or []) if r.get("exists") and 200 <= int(r.get("size") or 0) <= max_file_bytes]
    cands.sort(key=lambda r: int(r.get("size") or 0))
    picked: list[str] = []
    total = 0
    for r in cands:
        sz = int(r.get("size") or 0)
        if len(picked) >= max_files:
            break
        if total + sz > max_total_bytes:
            continue
        picked.append(r["path"])
        total += sz
    return picked


def _repomix_snippet(paths: list[str], max_chars: int | None = None,
                     timeout: float = REPOMIX_TIMEOUT_SEC) -> tuple[str, dict[str, Any]]:
    """repomix --stdin --compress 로 대상 파일만 압축 요약. 실패·미설치 시 빈 문자열(fail-open)."""
    meta: dict[str, Any] = {"files": len(paths or []), "chars": 0, "truncated": False, "ok": False}
    if not paths:
        return "", meta
    cap = int(max_chars if max_chars is not None else int(os.environ.get("ASTRA_REPOMIX_MAX_CHARS", str(REPOMIX_MAX_CHARS)) or REPOMIX_MAX_CHARS))
    binp = shutil.which("repomix") or ("/home/fred9303/.local/bin/repomix" if Path("/home/fred9303/.local/bin/repomix").is_file() else None)
    if not binp:
        meta["skipped"] = "repomix_missing"
        return "", meta
    td = tempfile.mkdtemp(prefix="astra_v6_repomix_")
    try:
        pr = subprocess.run(
            [binp, "--stdin", "--style", "plain", "--compress", "--no-file-summary",
             "--no-directory-structure", "--stdout"],
            input="\n".join(paths) + "\n", cwd=td, capture_output=True, text=True, timeout=timeout,
        )
        out = (pr.stdout or "").strip()
        if not out:
            meta["skipped"] = f"empty_output_rc{pr.returncode}"
            return "", meta
        truncated = False
        if len(out) > cap:
            out = out[:cap].rstrip() + "\n…[repomix 상한 절단]"
            truncated = True
        meta.update({"chars": len(out), "truncated": truncated, "ok": True, "rc": pr.returncode})
        return out, meta
    except Exception as exc:
        meta["skipped"] = f"error:{type(exc).__name__}"
        return "", meta
    finally:
        shutil.rmtree(td, ignore_errors=True)


def _build_v6_extras(goal: str) -> tuple[str, dict[str, Any]]:
    """거시(시스템 실사) → 미시(정본·스크립트·코드 요약) 실측 블록. 0토큰."""
    doms = detect_domains(goal)
    meta: dict[str, Any] = {"domains": sorted(doms), "docker": False, "mounts": 0, "canon": False,
                            "scripts_matched": 0, "repomix_files": 0, "repomix_chars": 0}
    lines: list[str] = ["[거시→미시 v6 실측: 도커·마운트·정본·스크립트·repomix (0토큰)]"]

    # 1) 거시: 도커 요약 + 마운트 여유 + 부하
    dk = _docker_summary(goal, doms)
    mounts, n_mount = _disk_free_line()
    try:
        load = " / ".join(Path("/proc/loadavg").read_text().strip().split()[:3])
    except Exception:
        load = "?"
    macro: list[str] = []
    if dk.get("ok"):
        macro.append(f"도커 {dk['total']}개(실행 {dk['running']}·정지 {dk['total'] - dk['running']})")
        meta["docker"] = True
        if dk.get("stopped_names"):
            macro.append("정지=" + ",".join(dk["stopped_names"]))
        if dk.get("matched_names") and ("container" in doms or "ops" in doms):
            macro.append("질문관련=" + ",".join(dk["matched_names"]))
    if mounts:
        macro.append("마운트 " + " · ".join(mounts[:4]))
        meta["mounts"] = len(mounts)
    macro.append(f"부하 {load}")
    lines.append("- 실시간 거시: " + " · ".join(macro))

    # 2) 미시: 정본 존재 + 상태 신선도
    lines.append("- 정본 존재: " + _canon_matrix(goal))
    meta["canon"] = True

    # 3) 미시: 관련 스크립트 실물(존재·크기)
    rows = _matched_real_scripts(goal)
    if rows:
        meta["scripts_matched"] = sum(1 for r in rows if r.get("exists"))
        rows_txt = ", ".join(f"{r['name']}{'✓' if r['exists'] else '✗'}({max(1, r['size'] // 1024)}KB)" for r in rows)
        lines.append("- 관련 스크립트 실물: " + rows_txt)
        # 4) repomix 압축 스니펫(상한 내)
        if _flag("ASTRA_CTXPACK_REPOMIX_V1", "1"):
            paths = _repomix_select_files(rows)
            if paths:
                snip, rmeta = _repomix_snippet(paths)
                meta["repomix_files"] = rmeta.get("files", 0) if rmeta.get("ok") else 0
                meta["repomix_chars"] = rmeta.get("chars", 0)
                if snip:
                    lines.append(f"- repomix 압축 스니펫(대상 {len(paths)}파일 · {len(snip)}자 · 상한 {REPOMIX_MAX_CHARS}자):")
                    lines.append(snip)

    text = "\n".join(lines)
    if len(text) > CTXPACK_V6_EXTRA_MAX_CHARS:
        text = text[:CTXPACK_V6_EXTRA_MAX_CHARS].rstrip() + "\n…[v6 맥락 상한 절단]"
    return text, meta


def build_ctxpack_v6(host: Any, goal: str, facts_0tok: str = "") -> tuple[str, dict[str, Any]]:
    """v5 4축 ctxpack(재사용) + 거시→미시 v6 실측 확장."""
    meta: dict[str, Any] = {"v5_chars": 0, "v6_extra_chars": 0, "v6_enabled": _flag("ASTRA_CTXPACK_V6", "1")}
    base = ""
    try:
        fn = getattr(host, "_build_astra_4axis_ctxpack_0tok", None) if host is not None else None
        if callable(fn):
            base = str(fn(goal) or "")
    except Exception:
        base = ""
    meta["v5_chars"] = len(base)
    extras = ""
    if meta["v6_enabled"] and (goal or "").strip():
        try:
            extras, emeta = _build_v6_extras(goal)
            meta.update(emeta)
        except Exception as exc:
            meta["v6_error"] = type(exc).__name__
    meta["v6_extra_chars"] = len(extras)
    if base and extras:
        combined = base.rstrip() + "\n" + extras + "\n\n"
    elif extras:
        combined = "[자동 4축 맥락 v6(부분): 거시→미시 실측]\n" + extras + "\n\n"
    else:
        combined = base
    return combined, meta


def build_prompt(goal: str, facts_full: str, fmt: str, save_lesson: bool = True) -> str:
    prompt = (
        "너는 도구 호출 없이 아래 0토큰 실측 사실만 보고 1턴으로 간결히 설계 자문만 하라.\n"
        f"목표: {goal.strip()}\n\n"
        f"[0토큰 실측]\n{facts_full.strip()}\n\n"
        f"{fmt}"
    )
    if save_lesson:
        prompt += PRINCIPLE_REQUEST
    return prompt


# ───────────────────────── 채택 원리 → kg.db hive_lessons ─────────────────────────
_PRINCIPLE_RE = re.compile(r"^\s*(?:[-*·•]\s*)?(?:채택\s*원리|채택원리)\s*[:：]\s*(.+)$", re.M)


def extract_principles(text: str, limit: int = 2) -> list[str]:
    """자문 응답에서 '채택 원리:' 줄 1~2개를 뽑는다. 없으면 빈 목록."""
    out: list[str] = []
    for m in _PRINCIPLE_RE.finditer(str(text or "")):
        s = re.sub(r"\s+", " ", m.group(1)).strip()
        if len(s) >= 8 and s not in out:
            out.append(s[:220])
        if len(out) >= limit:
            break
    return out


def _fallback_record_lesson(db_path: Any, scope: str, symptom: str, fix: str) -> dict[str, Any]:
    """hive_brief 미사용 환경용 최소 upsert(fingerprint = sha256(scope|symptom))."""
    fp = hashlib.sha256(f"{scope}|{symptom.lower()}".encode("utf-8")).hexdigest()[:16]
    ts = dt.datetime.now().astimezone().isoformat(timespec="seconds")
    con = sqlite3.connect(str(db_path), timeout=3.0)
    try:
        con.execute("PRAGMA busy_timeout=3000;")
        row = con.execute("SELECT id, hits FROM hive_lessons WHERE fingerprint = ?", (fp,)).fetchone()
        if row:
            con.execute("UPDATE hive_lessons SET fix = ?, hits = ?, archived = 0, updated_ts = ? WHERE id = ?",
                        (fix[:220], int(row[1] or 0) + 1, ts, int(row[0])))
            action, lid = "merged", int(row[0])
        else:
            cur = con.execute(
                "INSERT INTO hive_lessons(fingerprint, scope, symptom, fix, target_files, hits, archived, updated_ts) "
                "VALUES (?, ?, ?, ?, ?, 1, 0, ?)",
                (fp, scope[:40], symptom[:160], fix[:220], '["astra_consult_v6.py"]', ts),
            )
            action, lid = "inserted", int(cur.lastrowid)
        con.commit()
        return {"ok": True, "action": action, "id": lid, "fingerprint": fp}
    finally:
        con.close()


def record_consult_lesson(goal: str, text: str, kg_db: Any = None,
                          scope: str = "astra_consult") -> dict[str, Any]:
    """자문 결과의 채택 원리 1~2줄을 kg.db hive_lessons 에 중복 방지 저장.

    기존 정본 부품 zr_core_ssot_a.hive_brief_record_lesson 재사용(fingerprint 병합: 같은 scope+증상은
    새 행 대신 hits 증가). 실패 시 최소 upsert 폴백. 반환 saved/action/principles/fix.
    """
    if not _flag("ASTRA_CONSULT_LESSON_V1", "1"):
        return {"saved": False, "action": "disabled_by_env", "principles": []}
    principles = extract_principles(text, limit=2)
    if not principles:
        return {"saved": False, "action": "no_principle_found", "principles": []}
    symptom = re.sub(r"\s+", " ", str(goal or "")).strip()[:160]
    if not symptom:
        return {"saved": False, "action": "empty_goal", "principles": principles}
    if not kg_db:
        kg_db = os.environ.get("ASTRA_CONSULT_LESSON_KG_DB") or None
    fix = " / ".join(principles)[:220]
    try:
        _ensure_scripts_path()
        from zr_modules import zr_core_ssot_a as _zb  # noqa: PLC0415
        r = _zb.hive_brief_record_lesson(scope, symptom, fix, target_files=["astra_consult_v6.py"], kg_db=kg_db)
        act = str((r or {}).get("action") or "")
        if isinstance(r, dict) and r.get("enabled") is False:
            raise RuntimeError("hive_brief_disabled")
        saved = act in ("inserted", "merged")
        return {"saved": saved, "action": act or "unknown", "principles": principles, "fix": fix,
                "result": r, "engine": "hive_brief_record_lesson"}
    except Exception as exc1:
        try:
            db = kg_db or str(HERMES_ROOT / "data" / "kg.db")
            r2 = _fallback_record_lesson(db, scope, symptom, fix)
            return {"saved": bool(r2.get("ok")), "action": "fallback_" + str(r2.get("action")),
                    "principles": principles, "fix": fix, "result": r2,
                    "engine": "fallback_upsert", "fallback_reason": type(exc1).__name__}
        except Exception as exc2:
            return {"saved": False, "action": "error", "principles": principles, "fix": fix,
                    "error": f"{type(exc1).__name__}/{type(exc2).__name__}"}


# ───────────────────────── v6 본체 ─────────────────────────
def consult_1turn_astra_v6(goal: str, facts_0tok: str = "", response_format: str = "",
                           effort: str = "low", worker_id: str = "", ticket_id: str = "",
                           timeout: int = 180, force: bool = False, save_lesson: bool = True,
                           host: Any = None) -> dict[str, Any]:
    """consult_1turn_astra v6. host = codex_guard_wrapper 모듈(함수 주입)."""
    t0 = time.monotonic()
    goal = str(goal or "").strip()
    wid_pref = str(worker_id or "").strip()
    if not goal:
        return contract_result(ok=False, error="empty_goal", worker_id=wid_pref, elapsed_s=time.monotonic() - t0)
    facts_in = str(facts_0tok or "")
    fmt = str(response_format or "").strip() or DEFAULT_FMT
    cpath = _cache_path()
    ckey = cache_key(goal, facts_in, effort, response_format)
    cache_on = _flag("ASTRA_CONSULT_CACHE_V1", "1")

    # 1) 0토큰 캐시(성공 응답만 저장, force=True 우회)
    if cache_on and not force:
        hit = cache_lookup(cpath, ckey)
        if hit:
            return contract_result(
                ok=True, text=hit["text"], total_tokens=0, elapsed_s=time.monotonic() - t0,
                worker_id=str(hit.get("worker_id") or ""), empty_guard=False, error="",
                cached=True, cache_key=ckey, cache_age_s=hit.get("age_s"),
                orig_total_tokens=hit.get("orig_total_tokens"),
                model=hit.get("model") or CONSULT_MODEL, ticket_id=ticket_id or "CONSULT-1TURN",
                fallback_used=False, attempts=[], force=False,
            )

    # 2) 계정 후보 순서(자동 선택 또는 고정)
    rejected: list[dict[str, Any]] = []
    if _flag("ASTRA_CONSULT_ACCOUNT_AUTO_V1", "1") and host is not None and hasattr(host, "evaluate_guard"):
        ledger_path = None
        try:
            lp = host._quota_ledger_path() if hasattr(host, "_quota_ledger_path") else None
            if lp is not None:
                ledger_path = str(lp)
        except Exception:
            ledger_path = None
        ordered, rejected = order_candidates(host, preferred=wid_pref, ledger_path=ledger_path)
        if not ordered:
            ordered = [{"worker_id": wid_pref or "codex_auto_2", "slot_free": True, "state": None,
                        "score": None, "exhausted": False, "quota_reason": "no_ready_candidates"}]
    else:
        ordered = [{"worker_id": wid_pref or "codex_auto_2", "slot_free": True, "state": None,
                    "score": None, "exhausted": False, "quota_reason": "auto_off"}]

    # 3) 맥락 팩 + 프롬프트
    ctx, ctx_meta = build_ctxpack_v6(host, goal, facts_in)
    facts_full = facts_in
    if ctx and "[자동 4축 맥락" not in facts_full:
        facts_full = ctx + facts_full
    lesson_env_on = _flag("ASTRA_CONSULT_LESSON_V1", "1")
    prompt = build_prompt(goal, facts_full, fmt, save_lesson=bool(save_lesson and lesson_env_on))

    # 4) 실행: 최초 1회 + (실패 시) 다른 계정으로 1회만 폴백
    fallback_on = _flag("ASTRA_CONSULT_FALLBACK_V1", "1")
    max_attempts = 2 if fallback_on else 1
    deadline = time.monotonic() + max(5.0, float(timeout) * 2.0 + 10.0)
    attempts: list[dict[str, Any]] = []
    last: dict[str, Any] | None = None
    run_fn = getattr(host, "run_astra_exec", None) if host is not None else None
    for idx, cand in enumerate(ordered[:max_attempts]):
        if idx > 0 and time.monotonic() > deadline:
            attempts.append({"worker_id": cand["worker_id"], "skipped": "deadline"})
            break
        w = str(cand["worker_id"])
        a0 = time.monotonic()
        if not callable(run_fn):
            raw: Any = {"ok": False, "action": "host_missing", "reason": "run_astra_exec_missing"}
        else:
            try:
                raw = run_fn(prompt=prompt, sandbox="read-only", model=CONSULT_MODEL,
                             reasoning_effort=effort, worker_id=w,
                             ticket_id=ticket_id or "CONSULT-1TURN", timeout=timeout)
            except Exception as exc:
                raw = {"ok": False, "action": "exception", "reason": f"run_exception:{type(exc).__name__}"}
        a_el = time.monotonic() - a0
        norm = normalize_raw_result(raw, w, a_el)
        attempts.append({
            "worker_id": w, "ok": norm["ok"], "empty_guard": norm["empty_guard"],
            "error": norm["error"], "action": norm.get("action", ""),
            "elapsed_s": norm["elapsed_s"], "total_tokens": norm["total_tokens"],
            "slot_free": cand.get("slot_free"), "quota_reason": cand.get("quota_reason"),
        })
        last = norm
        if norm["ok"]:
            break
    assert last is not None  # ordered 가 비어있지 않으므로 최소 1회 시도
    executed = [a for a in attempts if "skipped" not in a]
    fallback_used = len(executed) > 1

    out = dict(last)
    out.update({
        "elapsed_s": round(time.monotonic() - t0, 3),
        "cached": False, "cache_key": ckey, "force": bool(force),
        "attempts": attempts, "fallback_used": fallback_used,
        "ctx_meta": ctx_meta, "prompt_chars": len(prompt),
        "ticket_id": ticket_id or "CONSULT-1TURN",
        "candidates": [{"worker_id": c["worker_id"], "slot_free": c.get("slot_free"),
                        "state": c.get("state"), "remaining_5h": c.get("remaining_5h"),
                        "exhausted": c.get("exhausted"), "quota_reason": c.get("quota_reason")} for c in ordered[:max_attempts]],
        "rejected": rejected,
    })
    if out["ok"]:
        if cache_on:
            out["cache_stored"] = cache_store(cpath, ckey, goal=goal, text=out["text"],
                                              worker_id=out["worker_id"], model=CONSULT_MODEL,
                                              orig_total_tokens=out["total_tokens"])
        if save_lesson and lesson_env_on:
            try:
                out["lesson"] = record_consult_lesson(goal, out["text"])
            except Exception as exc:
                out["lesson"] = {"saved": False, "action": "error", "error": type(exc).__name__}
    return out


__all__ = [
    "CONTRACT_KEYS", "MIN_TEXT_CHARS", "CACHE_TTL_SEC", "CACHE_PATH",
    "contract_result", "is_empty_guarded", "normalize_raw_result", "extract_total_tokens",
    "cache_key", "cache_lookup", "cache_store",
    "slot_free", "order_candidates",
    "detect_domains", "build_ctxpack_v6", "build_prompt", "_build_v6_extras",
    "_repomix_select_files", "_repomix_snippet", "_matched_real_scripts",
    "extract_principles", "record_consult_lesson", "consult_1turn_astra_v6",
]
