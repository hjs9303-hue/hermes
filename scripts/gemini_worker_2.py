#!/usr/bin/env python3
"""gemini_worker_2.py — 제미나이2(Antigravity CLI agy, 2번째 구글 계정) 백로그 워커.

gemini_worker.py 와 같은 구조. 다른 점:
- WHO = gemini, owner: gemini_2 티켓만 가져간다.
- agy는 별도 HOME(/home/fred9303/.gemini-homes/gemini_2)으로 실행해 2번째 구글 계정으로 로그인한다.
- 한 주기에 티켓 1건만 처리한다.
- 부하 1분 평균이 6을 넘으면 이번 주기를 건너뛴다.
- flock 으로 단일 실행을 보장한다.
- 알림은 events.jsonl 에 직접 한 줄씩 덧붙인다 (다리 토큰 없이).
- 비밀 파일(.env, auth.json, 키 값)은 절대 읽거나 건드리지 않는다.
- /mnt/nas_10tb/인우/ 에는 들어가지 않는다. 백업을 지우지 않는다.
"""
from __future__ import annotations
# 261227-P1-COREKIT-5HELPERS-ATOMIC30: 공용 원자적 쓰기 헬퍼(core_kit atomic_write_text/bytes) · 1초 롤백 ATOMIC_WRITE_V1=0
import os as _aw_os, sys as _aw_sys
_aw_root = _aw_os.path.dirname(_aw_os.path.abspath(__file__))
for _aw_i in range(5):
    if _aw_os.path.isdir(_aw_os.path.join(_aw_root, "zr_modules")):
        break
    _aw_root = _aw_os.path.dirname(_aw_root)
if _aw_root not in _aw_sys.path:
    _aw_sys.path.append(_aw_root)
try:
    from zr_modules.core_kit import atomic_write_text as _atomic_write_text, atomic_write_bytes as _atomic_write_bytes
except Exception:
    def _atomic_write_text(path, text, encoding="utf-8", **kw):
        with open(path, "w", encoding=encoding) as _f:
            _f.write(text)
    def _atomic_write_bytes(path, data, **kw):
        with open(path, "wb") as _f:
            _f.write(data)
import queue_transition as _qt  # 270 단일 관문
try:
    from dynamic_load_limit import get_load_limit as _dyn_load_limit
except Exception:
    _dyn_load_limit = lambda b=15.0: b


import fcntl
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path


# ---------- 261227 LIMIT_LOCKS_FLOCK_V1: limit_locks.json 공통 flock (team_bus 와 같은 .flock 경로) ----------
# 롤백: LIMIT_LOCKS_FLOCK_V1=0 → 예전처럼 잠금 없이 write_text 그대로.
def _limit_locks_flock_on():
    return os.environ.get("LIMIT_LOCKS_FLOCK_V1", "1").strip() != "0"


def _limit_locks_guard(path):
    """limit_locks.json 공통 flock 컨텍스트. team_bus 와 같은 <path>.flock 파일을 쓴다."""
    import contextlib
    import fcntl

    @contextlib.contextmanager
    def _cm():
        if not _limit_locks_flock_on():
            yield
            return
        fd = None
        try:
            lk = str(path) + ".flock"
            os.makedirs(os.path.dirname(lk) or ".", exist_ok=True)
            fd = os.open(lk, os.O_CREAT | os.O_RDWR, 0o664)
            fcntl.flock(fd, fcntl.LOCK_EX)
        except OSError:
            if fd is not None:
                try:
                    os.close(fd)
                except OSError:
                    pass
                fd = None
        try:
            yield
        finally:
            if fd is not None:
                try:
                    fcntl.flock(fd, fcntl.LOCK_UN)
                except OSError:
                    pass
                try:
                    os.close(fd)
                except OSError:
                    pass

    return _cm()


def _limit_locks_write_json(path, data):
    """flock 안에서 부른다: tmp fsync → os.replace → 디렉터리 fsync.
    LIMIT_LOCKS_FLOCK_V1=0 이면 예전 방식 그대로(직접 write_text)."""
    if not _limit_locks_flock_on():
        _atomic_write_text(path, json.dumps(data, ensure_ascii=False, indent=1))
        return
    import threading
    tmp = path.with_name(path.name + ".tmp.%d.%d" % (os.getpid(), threading.get_ident()))
    with open(tmp, "w", encoding="utf-8") as _f:
        _f.write(json.dumps(data, ensure_ascii=False, indent=1))
        _f.flush()
        os.fsync(_f.fileno())
    os.replace(tmp, path)
    try:
        _dfd = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(_dfd)
        finally:
            os.close(_dfd)
    except OSError:
        pass


def _worker_profile() -> tuple[str, str, str]:
    """--who 로 워커 프로필 선택 (2026-12-25 consol77 쌍둥이 병합: gemini_worker_auto2.py 흡수).

    - 기본(gemini_auto): LOCK /tmp/gemini_worker_2.lock · 로그 이름표 gemini2-worker
    - --who gemini_auto_2: LOCK /tmp/gemini_worker_auto2.lock · 로그 이름표 gemini-auto2
      (gemini_wake_gate.py LOG_NAMES 의 이름표·경로와 동일하게 유지)
    """
    who = ""
    _args = sys.argv[1:]
    for _i, _a in enumerate(_args):
        if _a == "--who" and _i + 1 < len(_args):
            who = _args[_i + 1]
            break
        if _a.startswith("--who="):
            who = _a.split("=", 1)[1]
            break
    if not who:
        who = os.environ.get("GEMINI_WORKER_WHO", "")
    who = (who or "gemini_auto").strip()
    if who == "gemini_auto_2":
        return who, "/tmp/gemini_worker_auto2.lock", "gemini-auto2"
    if who == "codex_auto":
        return who, "/tmp/codex_auto_worker.lock", "codex-auto"
    if who == "codex_auto_2":
        return who, "/tmp/codex_auto_2_worker.lock", "codex-auto2"
    if who == "codex_auto_3":
        return who, "/tmp/codex_auto_3_worker.lock", "codex-auto3"
    return "gemini_auto", "/tmp/gemini_worker_2.lock", "gemini2-worker"


WHO, _LOCK_FILE, _LOG_TAG = _worker_profile()
QUEUE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
EVENTS = Path("/home/fred9303/.hermes/state/events.jsonl")
AGY = "/home/fred9303/.local/bin/agy"
AGY_HOME = "/home/fred9303/.gemini-homes/gemini_2"
WORK = Path("/home/fred9303/work_staging/gemini_2")
LOG_PATH = Path("/home/fred9303/.hermes/logs/gemini_worker_2.log")
LOCK_PATH = Path(_LOCK_FILE)
LOAD_LIMIT = _dyn_load_limit(15.0)
AGY_TIMEOUT = 600

# ---------- 270101 영수증누락: agy CLI 실행 영수증 -> 기존 통합 원장 logs/llm-usage.jsonl ----------
# agy 는 토큰 수를 제공하지 않는다(router_core quota 원장 token_usage=None · 잔여율만).
# 그래서 가짜 토큰을 만들지 않고 receipt_kind=execution · usage_state=UNKNOWN ·
# token_usage_state=UNAVAILABLE · in/out=null 로 실행 사실만 남긴다(codex_cli 영수증과 같은 원장).
# fail-open(영수증 실패가 작업 결과를 막지 않음) · run_ref 중복 방지 · 1초 롤백 AGY_LLM_USAGE_APPEND_V1=0.
def _agy_execution_receipt(ticket_id, ok, started_at, ms, prompt_chars=0, out_chars=0, rc=None, model_requested=None, model_used=None, model_mode=None, model_source=None, router_level=None, reasoning_effort_requested=None, reasoning_effort_applied=None, multi_verify=None, verifiers=None, retry_strategy=None, assignment_worker=None):
    try:
        if os.environ.get("AGY_LLM_USAGE_APPEND_V1", "1").strip().lower() in ("0", "false", "off", "no"):
            return False
        run_ref = hashlib.sha1(("%s|%s|%s" % (WHO, ticket_id or "", started_at or "")).encode("utf-8")).hexdigest()[:16]
        path = Path(os.environ.get("AGY_LLM_USAGE_LOG_PATH") or (Path.home() / ".hermes/logs/llm-usage.jsonl"))
        try:
            if path.is_file():
                with open(path, "rb") as fh:
                    fh.seek(0, os.SEEK_END)
                    _sz = fh.tell()
                    fh.seek(max(0, _sz - 262144))
                    if run_ref in fh.read().decode("utf-8", "ignore"):
                        return False
        except Exception:
            pass
        rec = {
            "ts": now_iso(), "source": "agy_cli", "provider": "gemini_cli",
            "model": str(model_used or _AGY_MODEL_FALLBACK),
            "model_used": str(model_used or _AGY_MODEL_FALLBACK),
            "model_requested": str(model_requested or model_used or _AGY_MODEL_FALLBACK),
            "model_match": bool(str(model_used or _AGY_MODEL_FALLBACK) == str(model_requested or model_used or _AGY_MODEL_FALLBACK)),
            "model_mode": str(model_mode or "auto"),
            "model_source": str(model_source or ""),
            "router_collab_level": router_level,
            "reasoning_effort_requested": reasoning_effort_requested,
            "reasoning_effort_applied": reasoning_effort_applied,
            "multi_verify": multi_verify, "verifiers": verifiers,
            "retry_strategy": retry_strategy, "assignment_worker": assignment_worker,
            "worker_id": str(WHO)[:80],
            "ticket_id": str(ticket_id or "")[:80], "agent": "gemini_worker_2.py",
            "receipt_kind": "execution", "usage_state": "UNKNOWN",
            "token_usage_state": "UNAVAILABLE",
            "token_usage_note": "agy CLI token count not provided (quota percent only)",
            "in": None, "out": None, "cached": None,
            "input_tokens": None, "output_tokens": None,
            "ok": bool(ok), "rc": rc, "ms": int(ms or 0),
            "prompt_chars": int(prompt_chars or 0), "out_chars": int(out_chars or 0),
            "started_at": str(started_at or "")[:40], "run_ref": run_ref,
        }
        path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return True
    except Exception:
        return False

# ---------- 270101 ROUTER_MODEL_WIRE_V1: 티켓 모델 지정(필수/선호/자동) + router_core 결정 → agy --model ----------
# 배경: agy 호출 인자가 --model "gemini-4-hydrogen-medium" 하드코딩이라 티켓의 모델 지정과
#       router_core 결정을 무시했다. 실행기는 결정만 쓰고, 선택은 티켓 지정·라우터가 한다.
# 규칙:
#   ① 필수(required): 지정 모델이 agy 실행 가능 목록에 있으면 그 모델만. 없으면 이 워커는 그 티켓을 집지 않는다.
#   ② 선호(preferred): 지정 모델이 agy 가능하면 사용, 아니면 router_core 결정값으로 대체.
#   ③ 자동(auto · 모델 미지정): router_core.route() 결정값. L4/L5(교차검증·시스템전체)는 네온, 그 외는 Hydrogen-medium.
#   실패·미지원이면 안전 폴백 gemini-4-hydrogen-medium. 롤백: 이 블록과 --model 인자 한 줄만 백업에서 복원.
_AGY_MODEL_FALLBACK = "gemini-4-hydrogen-medium"
# 2027-01-01 `HOME=/home/fred9303/.gemini-homes/gemini_2 agy models` 실측 목록
_AGY_MODELS = frozenset((
    "gemini-4-neon-high", "gemini-4-neon-xhigh", "gemini-4-neon-medium", "gemini-4-neon-low",
    "gemini-4-carbon-medium", "gemini-4-carbon-high", "gemini-4-carbon-low",
    "gemini-helium-high", "gemini-helium-xhigh", "gemini-helium-medium", "gemini-helium-low",
    "gemini-4-hydrogen-high", "gemini-4-hydrogen-xhigh", "gemini-4-hydrogen-medium", "gemini-4-hydrogen-low",
    "gemini-pro-orchestrator-neon", "gemini-pro-orchestrator",
    "claude-opus-5-5-low", "claude-opus-5-5-medium", "claude-opus-5-5-high",
    "claude-sonnet-5-5-low", "claude-sonnet-5-5-medium", "claude-sonnet-5-5-high",
))
_AGY_MODEL_FAMILIES = (
    ("네온", "gemini-4-neon"), ("neon", "gemini-4-neon"),
    ("카본", "gemini-4-carbon"), ("carbon", "gemini-4-carbon"),
    ("헬륨", "gemini-helium"), ("helium", "gemini-helium"),
    ("히드로젠", "gemini-4-hydrogen"), ("하이드로젠", "gemini-4-hydrogen"), ("hydrogen", "gemini-4-hydrogen"),
    ("오케스트레이터", "gemini-pro-orchestrator"), ("orchestrator", "gemini-pro-orchestrator"),
)
_AGY_MODE_WORDS = {
    "필수": "required", "required": "required", "강제": "required", "고정": "required",
    "선호": "preferred", "preferred": "preferred", "권장": "preferred", "우선": "preferred",
    "자동": "auto", "auto": "auto", "라우터": "auto", "router": "auto",
}


def _norm_agy_model(token):
    """모델 토큰(명시 ID 또는 네온·히드로젠 같은 별칭) → agy 모델 id. 없으면 None."""
    t = str(token or "").strip()
    if not t:
        return None
    m = re.search(r"(?:gemini|claude)-[a-z0-9][a-z0-9.\-]*", t, re.I)
    if m:
        cand = m.group(0).lower().rstrip(".")
        return cand if cand in _AGY_MODELS else None
    low = t.lower().strip("`*_'\"()[] ")
    lvl = ""
    for _lv in ("xhigh", "high", "medium", "low"):
        if _lv in low:
            lvl = _lv
            break
    for _ko, _fam in _AGY_MODEL_FAMILIES:
        if _ko in low:
            if _fam == "gemini-pro-orchestrator":
                return "gemini-pro-orchestrator"
            return _fam + "-" + (lvl or "medium")
    return None


def _parse_model_designation(meta, body):
    """티켓 머리말/본문의 모델 지정을 읽는다. 반환 {mode, model, requested, raw, source}.
    예: `model: 필수 gemini-4-neon-high` · `모델 지정: 선호 네온` · `model: 자동`."""
    raw, source = "", ""
    for _k in ("model", "model_designation", "model_pref", "모델"):
        _v = str((meta or {}).get(_k) or "").strip()
        if _v:
            raw, source = _v, "frontmatter:" + _k
            break
    if not raw:
        _m = re.search(r"(?mi)^\s*[-*·]?\s*모델\s*(?:지정)?\s*[:：]\s*(.+?)\s*$", str(body or ""))
        if _m:
            raw, source = _m.group(1).strip(), "body:모델"
    if not raw:
        return {"mode": "auto", "model": None, "requested": None, "raw": "", "source": "none"}
    _txt = raw.replace(":", " ").replace("：", " ").strip()
    _parts = _txt.split(None, 1)
    _first = _parts[0].lower() if _parts else ""
    if _first in _AGY_MODE_WORDS:
        mode = _AGY_MODE_WORDS[_first]
        rest = _parts[1].strip() if len(_parts) > 1 else ""
    else:
        mode, rest = "preferred", _txt
    if rest.strip().lower() in ("자동", "auto", "라우터", "router"):
        return {"mode": "auto", "model": None, "requested": None, "raw": raw, "source": source}
    if mode == "auto" and not rest:
        return {"mode": "auto", "model": None, "requested": None, "raw": raw, "source": source}
    return {"mode": mode, "model": _norm_agy_model(rest) if rest else None,
            "requested": rest or None, "raw": raw, "source": source}


def _gw2_model_claimable(meta, body):
    """필수 모델이 agy 실행 목록에 없으면 이 워커가 집지 않는다(선호·자동은 통과)."""
    try:
        _d = _parse_model_designation(meta, body)
        return not (_d.get("mode") == "required" and _d.get("model") not in _AGY_MODELS)
    except Exception:
        return True


_AGY_EFFORT_LADDER = ("low", "medium", "high", "xhigh")


def _agy_effort_suffix(model):
    """agy 모델 id 끝 강도 접미사(low/medium/high/xhigh). 없으면 None(오케스트레이터 등)."""
    m = re.search(r"-(low|medium|high|xhigh)$", str(model or ""))
    return m.group(1) if m else None


def _agy_model_for_effort(family_base, effort):
    """가족 베이스 + 요청 강도 → 실존 agy 모델. 미지원 강도는 한 단계씩 내린다.
    실측(agy models 2027-01-01): neon/helium/hydrogen 은 low~xhigh, carbon·claude 는 xhigh 없음.
    python_sql(L0)은 모델 강도가 아니므로 이미 선점된 티켓 실행은 최저 강도 low 로 내린다."""
    e = str(effort or "").strip().lower()
    if e not in _AGY_EFFORT_LADDER:
        e = "low" if e == "python_sql" else "medium"
    for cand in reversed(_AGY_EFFORT_LADDER[:_AGY_EFFORT_LADDER.index(e) + 1]):
        m = "%s-%s" % (family_base, cand)
        if m in _AGY_MODELS:
            return m
    return _AGY_MODEL_FALLBACK


def _gw2_router_model(title, body, meta=None):
    """router_core.route() dyn_loop 결정 → agy 모델+강도. 270101 DYNLOOP-WIRE.
    가족: L4/L5·교차검증(multi_verify)이면 네온, 그 외 히드로젠. 강도 접미사는 dyn_loop
    reasoning_effort 를 가족별 지원 범위로 클램프해 붙인다(예전엔 항상 medium 고정이었다)."""
    _info = {"collab_level": None, "collab_reason": None, "source": "router_core",
             "reasoning_effort": None, "effort_applied": None, "multi_verify": None,
             "verifiers": None, "retry_strategy": None, "assignment_worker": None,
             "assignment_account": None, "assignment_model": None, "execution_method": None}
    try:
        _sd = os.path.dirname(os.path.abspath(__file__))
        if _sd not in sys.path:
            sys.path.insert(0, _sd)
        import router_core as _rc
        _q = (str(title or "") + "\n" + str(body or "")).strip()[:800]
        _meta = meta if isinstance(meta, dict) else {}
        try:
            _pf = int(_meta.get("return_count") or 0)
        except (TypeError, ValueError):
            _pf = 0
        _res = _rc.route(_q, ctx={"ticket": str(_meta.get("id") or ""), "prior_failures": _pf}) or {}
        _lvl = str(_res.get("collab_level") or "")
        _dyn = _res.get("dyn_loop") if isinstance(_res.get("dyn_loop"), dict) else {}
        _eff = str(_dyn.get("reasoning_effort") or "")
        _assign = _dyn.get("assignment") if isinstance(_dyn.get("assignment"), dict) else {}
        _retry = _dyn.get("retry_strategy") if isinstance(_dyn.get("retry_strategy"), dict) else {}
        _info.update({
            "collab_level": _lvl or None, "collab_reason": _res.get("collab_reason"),
            "reasoning_effort": _eff or None,
            "multi_verify": _dyn.get("multi_verify"), "verifiers": _dyn.get("verifiers"),
            "retry_strategy": _retry.get("strategy"),
            "assignment_worker": _assign.get("worker"),
            "assignment_account": _assign.get("account"),
            "assignment_model": _assign.get("model"),
            "execution_method": (_dyn.get("execution") or {}).get("method")
            if isinstance(_dyn.get("execution"), dict) else None})
        _family = "gemini-4-neon" if (_lvl in ("L4", "L5") or _dyn.get("multi_verify")) else "gemini-4-hydrogen"
        _model = _agy_model_for_effort(_family, _eff)
        _info["effort_applied"] = _agy_effort_suffix(_model)
        return _model, _info
    except Exception as _e:
        _info["source"] = "router_core_fallback"
        _info["error"] = type(_e).__name__
        _info["effort_applied"] = _agy_effort_suffix(_AGY_MODEL_FALLBACK)
        return _AGY_MODEL_FALLBACK, _info


def _resolve_agy_model(meta, body):
    """티켓 지정 + router_core 결정 → (used_model|None, receipt_info). required 미지원이면 None."""
    _title = str((meta or {}).get("title") or "")
    _des = _parse_model_designation(meta, body)
    _mode = _des.get("mode") or "auto"
    _info = {"mode": _mode, "requested_model": _des.get("requested"), "raw": _des.get("raw"),
             "designation_source": _des.get("source"), "router": None}
    # 270101 DYNLOOP-WIRE: 티켓 지정(필수/선호)이 모델을 정해도 라우터 결정(강도·교차검증·
    # 재시도·배정 추천)은 영수증 기록용으로 읽는다. 지정 모델 자체는 바꾸지 않는다.
    _router_model, _rinfo = _gw2_router_model(_title, body, meta)
    _info["router"] = _rinfo
    if _mode == "required":
        if _des.get("model") in _AGY_MODELS:
            _picked, _src = _des["model"], "ticket_required"
        else:
            _info["resolved_from"] = "ticket_required_unsupported"
            return None, _info
    elif _mode == "preferred" and _des.get("model") in _AGY_MODELS:
        _picked, _src = _des["model"], "ticket_preferred"
    else:
        _picked = _router_model
        _src = "router_core" if _mode == "auto" else "router_core_fallback_pref"
    if _picked not in _AGY_MODELS:
        _picked, _src = _AGY_MODEL_FALLBACK, _src + "_safe_fallback"
    _info["used_model"] = _picked
    _info["resolved_from"] = _src
    _info["reasoning_effort_requested"] = _rinfo.get("reasoning_effort")
    _info["reasoning_effort_applied"] = _agy_effort_suffix(_picked)
    _info["multi_verify"] = _rinfo.get("multi_verify")
    _info["verifiers"] = _rinfo.get("verifiers")
    _info["retry_strategy"] = _rinfo.get("retry_strategy")
    _info["assignment_worker"] = _rinfo.get("assignment_worker")
    return _picked, _info



MAX_TICKETS = 1
# 261226: 실행팀 Codex Auto 3슬롯(codex_auto·codex_auto_2·codex_auto_3) 자동 큐 연결
CODEX_AUTO_WORKERS = ("codex_auto", "codex_auto_2", "codex_auto_3")


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def log(msg: str) -> None:
    line = f"{now_iso()} {_LOG_TAG} {msg}"
    print(line, flush=True)
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_PATH, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception as _e:
        print(f"[gemini_worker_2] log write failed: {_e}", file=sys.stderr)


def post_event(ev: dict) -> None:
    ev = dict(ev)
    ev.setdefault("ts", now_iso())
    ev.setdefault("source", WHO)
    line = json.dumps(ev, ensure_ascii=False)
    with open(EVENTS, "a", encoding="utf-8") as f:
        f.write(line + "\n")


def parse_frontmatter(text: str) -> tuple[dict, str]:
    if not text.startswith("---"):
        return {}, text
    end = text.find("\n---", 3)
    if end < 0:
        return {}, text
    raw = text[3:end].strip()
    meta: dict = {}
    for line in raw.splitlines():
        if ":" in line:
            k, v = line.split(":", 1)
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in (chr(34), chr(39)):
                v = v[1:-1]
            meta[k.strip()] = v
    return meta, text[end + 4:].lstrip("\n")


def dump_frontmatter(meta: dict, body: str) -> str:
    lines = ["---"]
    for k, v in meta.items():
        lines.append(f"{k}: {v}")
    lines.append("---")
    lines.append("")
    lines.append(body)
    return "\n".join(lines)


def find_tickets() -> list[Path]:
    waiting = QUEUE / "대기"
    if not waiting.is_dir():
        return []
    out = []
    for p in sorted(waiting.glob("*.md")):
        try:
            text = p.read_text(encoding="utf-8")
        except Exception:
            continue
        meta, body = parse_frontmatter(text)
        # resume_after_guard
        ra = (meta.get("resume_after") or "").strip().strip("\"'")
        if ra:
            try:
                from datetime import datetime as _dt, timezone as _tz
                _rdt = _dt.fromisoformat(ra.replace("Z", "+00:00"))
                if _rdt.tzinfo is None: _rdt = _rdt.replace(tzinfo=_dt.now().astimezone().tzinfo)
                if _rdt.timestamp() > _dt.now(_tz.utc).timestamp(): continue
            except Exception: pass
        if _gate_blocked(meta, path_mtime=p.stat().st_mtime, path=p, body=body):
            continue
        if not _gw2_model_claimable(meta, body):
            continue
        if meta.get("owner", "") in (WHO, "any", "") and not (meta.get("claimed_by") or "").strip() and meta.get("status", "대기") == "대기":
            try:
                import redis_ticket_guard as _rtg
                if not _rtg.acquire_claim_lock(p.stem, WHO, 30): continue
            except Exception:
                pass
            try:
                import agent_state as _ast
                _ast.set_state(WHO, "busy", ticket=str(meta.get("id") or p.stem))
            except Exception:
                pass
            out.append(p)
    return out


def _extract_five_line(out: str, label: str, default: str) -> str:
    m = re.search(rf"(?m)^-\s*{re.escape(label)}\s*:\s*(.+)$", out or "")
    return m.group(1).strip() if m else default


def _with_five(meta, body, report, failure="없었음, 보고서가 만들어져 완료로 옮겼습니다", out=""):
    """완료 다섯 줄을 티켓에 채운다. agy 출력에 5줄이 있으면 우선 사용한다."""
    try:
        sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import completion_five as _five
        tid = str(meta.get("id") or "").strip()
        return _five.ensure_five_block(
            meta, body,
            result=_extract_five_line(out, "결과", f"보고서에 정리했습니다. {report}"),
            check=_extract_five_line(out, "확인 방법", "보고서 파일이 있고 내용이 비어 있지 않은지 확인했습니다"),
            reuse=_extract_five_line(out, "다시 쓸 것", f"{tid} 결과는 {report} 및 실제 수정·검증 기록을 확인해 이어간다"),
            failure=_extract_five_line(out, "실패 모양", failure),
            evidence=_extract_five_line(out, "증거 자리", f"보고서 {report}"))
    except Exception:
        return body

def _gf_prepacket(title, body, files_raw=""):
    """270101-411: 사전조사 패킷(조사지도 TOP3·부품맵·영향도) 자동주입.
    기존 free_preflight.find_core_kit_context 재사용, 1500자 상한, 실패 시 빈 문자열.
    롤백 GF_PREPACKET_V1=0."""
    if os.environ.get("GF_PREPACKET_V1", "1").strip().lower() in ("0", "false", "off", "no"):
        return ""
    try:
        _sd = os.path.dirname(os.path.abspath(__file__))
        if _sd not in sys.path:
            sys.path.insert(0, _sd)
        import free_preflight as _fp
        _paths = [x.strip().strip('"').strip("'") for x in str(files_raw or "").replace(";", ",").split(",")]
        _paths = [x for x in _paths if x and x.lower() not in ("auto", "any", "none")]
        _lines = _fp.find_core_kit_context((str(title or "") + "\n" + str(body or "")[:400]).strip(), paths=_paths) or []
        _txt = "\n".join(str(x) for x in _lines if str(x).strip()).strip()
        if not _txt:
            return ""
        return "\n\n[사전조사 패킷 — 이미 조사된 것, 다시 조사하지 말고 재사용]\n" + _txt[:1500] + "\n"
    except Exception:
        return ""

def build_prompt(meta: dict, body: str) -> str:
    title = meta.get("title", "")
    tid = meta.get("id", "")
    return (
        "너는 제미나이(Google AI Pro), 총괄팀 최종 관리자야. 쉬운 우리말로 일해.\n"
        "관리자 임무: 총괄팀 업무 전반을 맡아. 구조를 파악하고 개선점을 제안하고, 완료 보고를 증거로 검수하고, 가짜 완료를 걸러내고, 막힌 일의 뿌리 원인을 5Why로 따지고, 다음 담당자와 순서를 제안하고, 제안함 의견을 판정해. "
        "돈 쓰기, 지우기, 비밀번호, 보안, 큰 구조 변경은 혼자 결정하지 말고 총괄팀에 올려. 자기 일은 자기가 검수하지 마.\n"
        f"티켓: {tid} {title}\n\n"
        f"{body}\n"
        f"{_gf_prepacket(title, body, meta.get('files') or meta.get('target_file') or '')}\n"
        "규칙:\n"
        "- 작업 폴더는 /home/fred9303/work_staging/gemini_2 이야. 먼저 여기서 일하고, 결과 파일을 NAS 경로로 옮겨.\n"
        "- 결과물은 순수 UTF-8 마크다운으로 써. JSON으로 감싸지 마.\n"
        "- 확인 안 된 숫자나 사실은 지어내지 말고 '미확인'이라고 적어.\n"
        "- 비밀 파일(.env, auth.json, *.key, 키 값)은 절대 읽거나 건드리지 마.\n"
        "- /mnt/nas_10tb/인우/ 에는 들어가지 마. 백업을 지우지 마.\n"
        "- 보고서 마지막에 결과, 확인 방법, 다시 쓸 것, 실패 모양, 증거 자리 다섯 줄을 적어줘. "
        "하나라도 빠지면 완료로 닫히지 않아.\n"
        "- 일을 마치면 결과 파일 경로와 무엇을 했는지 마지막에 정리해서 말해줘.\n"
    )


def _pingpong_block(meta: dict, who: str | None = None, path_mtime: float | None = None) -> str:
    """261226 PINGPONG_COOLDOWN_V1: 같은 일꾼이 done 차단/실패로 돌려보낸 티켓은 retry_after 전까지 다시 잡지 않는다.
    다른 일꾼은 그대로 잡을 수 있고, retry_after 가 지나면 자동으로 풀린다(단방향 잠금 아님)."""
    try:
        _sd = os.path.dirname(os.path.abspath(__file__))
        if _sd not in sys.path:
            sys.path.insert(0, _sd)
        from zr_modules import pingpong_cooldown as _ppc
        return _ppc.active_block_reason(meta, WHO if who is None else who, path_mtime=path_mtime)
    except Exception:
        return ""


def _apply_pingpong_cooldown(meta: dict, nrr_prefix: str | None = None) -> None:
    """반납 직후 meta 에 같은 일꾼 재시도 대기(retry_after·지수 백오프 120s→900s)를 기록한다."""
    try:
        _sd = os.path.dirname(os.path.abspath(__file__))
        if _sd not in sys.path:
            sys.path.insert(0, _sd)
        from zr_modules import pingpong_cooldown as _ppc
        info = _ppc.record_return(meta, WHO)
        if info and nrr_prefix is not None:
            _base = str(nrr_prefix).split(" · 같은 일꾼 재시도 대기")[0][:200]
            meta["not_ready_reason"] = (
                f"{_base} · 같은 일꾼 재시도 대기 {info.get('delay_sec')}초"
                f"(retry_after {info.get('retry_after')}까지 · 그 뒤 자동 해제)")
    except Exception as _e:
        print(f"[gemini_worker_2] log write failed: {_e}", file=sys.stderr)


# ══════ 261230 GW2_SOFT_WARN_RETURN_V1: done 게이트 반송 루프 수리 ══════
# 배경(2026-12-30 슬롯1 실측): queue_board.py done 이 rc≠0 로 반송할 때 process_one 이 이유를 가리지 않고
#   ready=false + not_ready_reason="입구검사 차단: …" 로 대기 복귀시켰다. [warn] 줄이나
#   [PREFLIGHT-6GATE] verdict=warn 같은 '경고만' 있는 반송까지 ready=false 로 박으면
#   dep_unlock 해제 → 재선점 → 재반송(ping-pong) → 중단선 HOLD 로 굳어 9건이 고착됐다.
# 해법: 진짜 하드 차단([HOLD work_core]·FAIL·block·거절·차단·PRE_DONE_CHECK_FAIL 등)은 종전 그대로
#   ready=false + not_ready_reason 유지. 경고([warn] · [PREFLIGHT-6GATE] verdict=warn)만 있는 rc≠0 반송은
#   ready=false 로 박지 않고 fail_reason 만 기록해 대기로 돌린다(직전 lease_token 은 보존 + 로그).
# 롤백: GW2_SOFT_WARN_RETURN_V1=0 → 100% 기존 동작.
_GW2_SOFT_WARN_ENV = "GW2_SOFT_WARN_RETURN_V1"
_GW2_HARD_TOKENS = (
    "[hold work_core]", "fail-closed", "lease_token_required", "lease_token_mismatch",
    "blocked_by_all_gates", "pre_done_check_fail", "완료 게이트 차단", "[gate1 차단",
    "완료 거부", "가짜 완료 차단", "c2_close 보류", "검증 실패", "검증 도구 오류",
    "보강 대기", "1단 검사뿐", "too_quick", "문법 오류", "already_claimed", "[error]",
)


def _gw2_line_is_hard(ln: str) -> bool:
    """done 실패 출력 한 줄이 '진짜 하드 차단'인지 판정한다([PREFLIGHT-6GATE] JSON 은 verdict 로 본다)."""
    s = (ln or "").strip()
    if not s:
        return False
    low = s.lower()
    if "[preflight-6gate]" in low:
        try:
            j = json.loads(s.split("[PREFLIGHT-6GATE]", 1)[1].strip())
            v = str(j.get("verdict") or "").strip().lower()
            return v not in ("warn", "ok", "pass", "")
        except Exception:
            return False
    if any(t in low for t in _GW2_HARD_TOKENS):
        return True
    if "[warn]" in low:
        return False
    try:
        if re.search(r"(?i)(?<![A-Za-z])(fail|block|blocked)(?![A-Za-z])", s):
            return True
    except Exception:
        pass
    return ("차단" in s) or ("거절" in s)


def _gw2_line_is_warn(ln: str) -> bool:
    s = (ln or "").strip()
    low = s.lower()
    if "[preflight-6gate]" in low:
        try:
            j = json.loads(s.split("[PREFLIGHT-6GATE]", 1)[1].strip())
            if str(j.get("verdict") or "").strip().lower() == "warn":
                return True
            return str(j.get("mode") or "").strip().lower() == "warn"
        except Exception:
            return False
    return "[warn]" in low


def _gw2_done_failure_classify(stdout: str, stderr: str) -> tuple[bool, str]:
    """queue_board.py done 실패 출력(stdout+stderr) → (soft_warn 여부, 사유 요약 200자).

    soft_warn=True 는 하드 차단 표시가 하나도 없고 [warn]/verdict=warn 표시만 있는 경우뿐이다.
    GW2_SOFT_WARN_RETURN_V1=0 이면 항상 False(기존 반송 동작 그대로).
    """
    lines = [ln.strip() for ln in ((stdout or "") + "\n" + (stderr or "")).splitlines() if ln.strip()]
    if not lines:
        return False, "입구검사 거절"
    hard = [ln for ln in lines if _gw2_line_is_hard(ln)]
    warns = [ln for ln in lines if _gw2_line_is_warn(ln) and ln not in hard]
    if hard:
        _primary = [ln for ln in hard if "[preflight-6gate]" not in ln.lower()] or hard
        err_msg = _primary[0][:200]
    elif warns:
        err_msg = warns[0][:200]
    else:
        err_msg = lines[-1][:200]
    _soft = bool(warns) and not hard and os.environ.get(_GW2_SOFT_WARN_ENV, "1").strip() != "0"
    return _soft, err_msg


def _gw2_clear_lease_on_return(meta):
    # 270101 GW2_CLEAR_LEASE_ON_RETURN_V1 (261231-790): 대기로 돌아가는 티켓에
    # 임대 3칸(leased_by/lease_until/lease_token)을 남기지 않는다. queue_board
    # release/write_fm 과 같은 불변식. 롤백: GW2_CLEAR_LEASE_ON_RETURN_V1=0.
    if os.environ.get("GW2_CLEAR_LEASE_ON_RETURN_V1", "1").strip() == "0":
        return
    for _k in ("leased_by", "lease_until", "lease_token"):
        meta[_k] = ""


def _gw2_done_failure_return(meta, body, dest, tid, rc, stdout, stderr, tok=""):
    """done 실패(rc≠0) 뒤 티켓을 대기로 되돌린다.

    GW2_SOFT_WARN_RETURN_V1(기본 ON): 경고만 있는 반송은 ready=false 로 박지 않고
    fail_reason 만 기록한다(직전 lease_token 은 지우지 않고 보존). 하드 차단은 종전 그대로.
    롤백: GW2_SOFT_WARN_RETURN_V1=0 → 100% 기존 동작.
    """
    _soft, err_msg = _gw2_done_failure_classify(stdout or "", stderr or "")
    _prev_tok = str(meta.get("lease_token") or tok or "").strip()
    _tok_info = ("있음(" + _prev_tok[-8:] + ")") if _prev_tok else "없음"
    meta["status"] = "대기"
    meta["claimed_by"] = ""
    meta["claimed_at"] = ""
    if _soft:
        log(f"완료 경고 반송(warn만·ready 유지): {tid} rc={rc} {err_msg} | lease_token={_tok_info}")
        meta["fail_reason"] = f"done_gate_warn_only(rc={rc}): {err_msg[:120]}"
        if str(meta.get("ready") or "").strip().lower() in ("", "false", "0", "no"):
            meta["ready"] = "true"
        try:
            meta["return_count"] = str(int(meta.get("return_count") or 0) + 1)
        except Exception:
            meta["return_count"] = "1"
        try:
            _apply_pingpong_cooldown(meta)  # 같은 일꾼만 잠깐 재시도 대기(not_ready_reason 은 건드리지 않음)
        except Exception:
            pass
    else:
        log(f"완료 차단(대기 복귀): {tid} rc={rc} {err_msg} | lease_token={_tok_info}")
        meta["ready"] = "false"
        meta["not_ready_reason"] = f"입구검사 차단: {err_msg[:120]}"
        meta["fail_reason"] = f"done_gate_blocked(rc={rc}): {err_msg[:120]}"
        try:
            meta["return_count"] = str(int(meta.get("return_count") or 0) + 1)
        except Exception:
            meta["return_count"] = "1"
        _apply_pingpong_cooldown(meta, nrr_prefix=meta.get("not_ready_reason") or "")  # 261226 PINGPONG_COOLDOWN_V1
    _gw2_clear_lease_on_return(meta)
    back = QUEUE / "대기" / dest.name
    _atomic_write_text(back, dump_frontmatter(meta, body))
    if dest.exists():
        dest.unlink()
    if _soft:
        post_event({"status": "blocked", "task": f"{tid} 완료 경고 반송: 대기로 반환",
                    "summary": f"{WHO}: {tid} 완료 입구검사 경고만(rc={rc}) → 대기 복귀(ready 유지)"})
    else:
        post_event({"status": "blocked", "task": f"{tid} 완료 차단: 대기로 반환",
                    "summary": f"{WHO}: {tid} 완료 입구검사 차단(rc={rc}) → 대기 복귀"})
    return _soft, err_msg


# ══════ 261228 GW2_CANONICAL_GATE_V1: 선점 선필터를 정본 queue_board._claim_gate_block 으로 통일 ══════
# 배경: _gate_blocked 는 정본 게이트의 부분 복사본이라 who 반영 판정(진행중 파일 충돌·코어락 열림·
#   depends_on 미완료·중복·owner/role 등)을 보지 못했다(직전 슬롯3 이 muse4 워커의 같은 복사본을 수리).
# 해법: 정본 qb._claim_gate_block(meta, root, body, who=who) + 보조 게이트(반환잠금·반복실패·빠른거절·
#   강한담당자·중복번호·owner)를 먼저 호출하고, 막히면 사유를 돌려준다. 통과하면 종전 _gate_blocked 규칙을
#   그대로 이어서 본다(게이트를 느추지 않고 더한 방향).
# 롤백: GW2_CANONICAL_GATE_V1=0 → 종전 _gate_blocked 만(1초 원복).
_GW2_CANON_ON_ENV = "GW2_CANONICAL_GATE_V1"
_GW2_QB = {"mod": None, "tried": False}


def _gw2_canonical_gate_on() -> bool:
    return os.environ.get(_GW2_CANON_ON_ENV, "1").strip() != "0"


def _gw2_qb():
    if not _gw2_canonical_gate_on():
        return None
    if _GW2_QB["tried"]:
        return _GW2_QB["mod"]
    _GW2_QB["tried"] = True
    try:
        sd = "/home/fred9303/.hermes/scripts"
        if sd not in sys.path:
            sys.path.insert(0, sd)
        import queue_board as _qb_gw
        _GW2_QB["mod"] = _qb_gw
    except Exception:
        _GW2_QB["mod"] = None
    return _GW2_QB["mod"]


def _gw2_canonical_gate_block(meta: dict, body: str = "", path=None, who: str | None = None) -> str:
    """정본 queue_board._claim_gate_block 선필터(읽기 전용·예외 시 통과 — claim 이 최종 판정)."""
    qb = _gw2_qb()
    if qb is None:
        return ""
    _who = str(WHO if who is None else who).strip()
    root = getattr(qb, "ROOT", None) or str(QUEUE)
    try:
        g = qb._claim_gate_block(meta, root, body or "", who=_who)
        if g:
            return "정본게이트: " + str(g)
    except Exception:
        pass
    for _fn in ("_return_lock_reason", "_repeat_fail_block", "_quick_reject_banned", "_needs_strong_blocked"):
        try:
            _f = getattr(qb, _fn, None)
            if callable(_f):
                _v = _f(meta, _who)
                if _v:
                    return "정본게이트: " + str(_v)
        except Exception:
            pass
    if path is not None:
        try:
            _v = qb._closed_dup_reason(root, path, meta)
            if _v:
                return "정본게이트: " + str(_v)
        except Exception:
            pass
        try:
            if not qb._owner_allowed(meta, _who, path=path):
                return "정본게이트: OWNER_MISMATCH(owner=%s)" % str(meta.get("owner") or "")
        except Exception:
            pass
    return ""


def _gate_blocked(meta: dict, who: str | None = None, path_mtime: float | None = None,
                  path=None, body: str | None = None) -> str:
    """선점 문지기(queue_board._claim_gate_block)와 같은 규칙. 막힌 티켓은 집지 않는다.

    261228 GW2_CANONICAL_GATE_V1: 종전 복사본 규칙 앞에 정본 qb._claim_gate_block 선필터를 먼저 본다.
    """
    if _gw2_canonical_gate_on():
        _cg = _gw2_canonical_gate_block(meta, body or "", path=path, who=who)
        if _cg:
            return _cg
    _pp = _pingpong_block(meta, who, path_mtime)
    if _pp:
        return _pp
    for k in ("blocked_reason", "hold_reason", "gate_reason", "hq_hold"):
        if (meta.get(k) or "").strip().strip('"'):
            return k
    _nr = str(meta.get("no_reclaim") or "").strip().strip('"')
    if os.environ.get("GATE_REPORT3_V1", "1") != "0":
        if _nr and _nr.lower() not in ("0", "false", "no", "n", "none", "null"):
            _nr_toks = [x.strip().strip('"').strip("'").lower() for x in re.split(r"[,\s]+", _nr) if x.strip()]
            _nr_whole = any(x in ("1", "true", "yes", "y") for x in _nr_toks)
            # 261226 NO_RECLAIM_NAME_ONLY_V1: 이름 목록 no_reclaim 은 그 이름의 일꾼만 막는다(auto_assign AA058).
            _scope_v1 = (os.environ.get("NO_RECLAIM_NAME_ONLY_V1", "1") != "0"
                         and os.environ.get("NO_RECLAIM_SCOPE_V1", "1") != "0")
            if _nr_whole or not _scope_v1:
                return f"no_reclaim({_nr})"
            _who_nr = str(WHO if who is None else who).strip().lower()
            if _who_nr and _who_nr in _nr_toks:
                return f"no_reclaim({_nr})"
        _st = str(meta.get("status") or "").strip().strip('"')
        if _st and _st != "대기":
            return f"status_mismatch({_st})"
        _cb = str(meta.get("claimed_by") or "").strip().strip('"')
        if _cb:
            return f"claimed_by({_cb})"
        try:
            if int(meta.get("fake_bounce_count") or 0) >= 2 and str(meta.get("verify_status") or "").strip() == "검증실패":
                return "fake_bounce_lock"
        except Exception:
            pass
    if (meta.get("wait_human") or "").strip().lower() in ("yes", "true", "1", "y"):
        return "wait_human"
    if (meta.get("ready") or "").strip().lower() == "false":
        # 261225: 사유(not_ready_reason·depends_on·status:split 및 다른 차단 필드)가 전혀 없는 고아 ready:false는 통과
        _deps = str(meta.get("depends_on") or "").strip().strip('"')
        if _deps in ("[]", "[ ]", "null", "None"): _deps = ""
        _other = any(str(meta.get(k) or "").strip().strip('"') not in ("", "none", "null")
                     for k in ("blocked_by", "resume_after", "fail_reason", "no_reclaim"))
        if (bool(str(meta.get("not_ready_reason") or "").strip())
                or _deps not in ("", "[]", "none", "null")
                or str(meta.get("status") or "").strip().lower() == "split"
                or _other):
            return "ready=false"
    who = (meta.get("decision_owner") or "").split("(")[0].strip()
    # 261227-CODEX-CLAIM-ACK: queue_board._claim_gate_block 은 decision_owner 가 비어있지 않으면
    # 팀 이름이어도 '결정 대기'로 선점을 막는다. 워커 문지기도 같은 규칙으로 맞춘다(거부된 티켓을
    # 계속 집어 claim→거부→허위 '임대 영수증 불일치' 폭주가 났다). 롤백: CODEX_CLAIM_ACK_V1=0
    if os.getenv("CODEX_CLAIM_ACK_V1", "1") != "0":
        if str(meta.get("decision_owner") or "").strip():
            return "decision_owner(" + who + ")"
        return ""
    if who and who not in ("총괄팀", "실행팀", "지원팀", "조율팀", "개발팀", "기동팀", "any", "없음"):
        return "decision_owner(사람) " + who
    return ""


# ══════ 261230 GW2_CLAIM_LEASE_TOKEN_V1: 직접 선점에도 lease_token·lease_epoch 발급 ══════
# 배경(2026-12-30 슬롯2 실측): process_one 이 _qt.move_and_mirror 로 티켓을 직접 옮겨
#   queue_board.py claim 의 lease_token 발급을 건너뛰었다. 그래서 진행중 티켓 머리말의
#   lease_token 이 비고 done 시 [HOLD work_core] … lease_token_required 로 반송·고착됐다.
# 해법: 선점 직후 queue_board.qb_claim 과 같은 형식(토큰 who:pid:hex12 · lease_epoch 단조 증가)의
#   lease_token·lease_epoch 를 티켓 머리말에 박는다(work_core verify·queue_board done 이 같은 토큰을 대조).
# 롤백: GW2_CLAIM_LEASE_TOKEN_V1=0 → 종전처럼 토큰 없이 진행(100% 기존 동작).
_GW2_LEASE_TOKEN_ENV = "GW2_CLAIM_LEASE_TOKEN_V1"


def _gw2_claim_lease_on() -> bool:
    return os.environ.get(_GW2_LEASE_TOKEN_ENV, "1").strip() != "0"


def _gw2_issue_lease(meta: dict) -> dict:
    """선점한 티켓 머리말에 넣을 {'lease_token': …, 'lease_epoch': …}. OFF 면 {}."""
    if not _gw2_claim_lease_on():
        return {}
    try:
        import secrets as _sec_lease
        _tok = f"{WHO}:{os.getpid()}:{_sec_lease.token_hex(6)}"
    except Exception:
        return {}
    upd = {"lease_token": _tok, "leased_by": WHO}
    try:
        _sd_l = os.path.dirname(os.path.abspath(__file__))
        if _sd_l not in sys.path:
            sys.path.insert(0, _sd_l)
        from zr_modules import queue_lock_safety as _qls_lease
        upd.update(_qls_lease.stamp_lease_epoch(meta))
    except Exception:
        try:
            _ep = int(str(meta.get("lease_epoch") or "0").strip() or 0)
        except Exception:
            _ep = 0
        upd["lease_epoch"] = str(_ep + 1)
    return upd


def _gw2_stamp_claim_lease(meta: dict) -> str:
    """process_one 선점 직후: 머리말 meta 에 lease_token·lease_epoch 를 박고 토큰을 돌려준다."""
    _upd = _gw2_issue_lease(meta)
    if _upd:
        meta.update(_upd)
    return str(meta.get("lease_token") or "").strip()


def process_one(ticket: Path) -> bool:
    dest_dir = QUEUE / "진행중" / WHO
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / ticket.name
    # 270101 ROUTER_MODEL_WIRE_V1: 필수 모델이 agy 실행 목록에 없으면 선점 전에 건너뛴다.
    try:
        _pre_meta, _pre_body = parse_frontmatter(ticket.read_text(encoding="utf-8"))
        if not _gw2_model_claimable(_pre_meta, _pre_body):
            log(f"모델 지정 필수 미지원 — 선점 건너뜀: {ticket.name}")
            return False
    except FileNotFoundError:
        return False
    except Exception:
        pass
    # 2026-12-17 공장점검: 대기 -> 진행중 이동을 os.rename 으로 원자적으로 한다.
    # 예전엔 두 워커가 같은 티켓을 동시에 읽어 각자 dest 를 쓰고 unlink 했고,
    # 진 쪽은 unlink 만 FileNotFoundError 로 실패해 진행중 사본이 남았다
    # (261217-86 이 진행중/gemini_auto 와 진행중/gemini_auto_2 에 동시에 생김).
    try:
        _qt.move_and_mirror(ticket, dest)
    except FileNotFoundError:
        return False
    text = dest.read_text(encoding="utf-8")
    meta, body = parse_frontmatter(text)
    tid = meta.get("id", dest.stem)
    title = meta.get("title", "")
    _agy_model, _agy_model_info = _resolve_agy_model(meta, body)
    if not _agy_model:
        _agy_model = _AGY_MODEL_FALLBACK
        _agy_model_info = {"mode": "auto", "used_model": _AGY_MODEL_FALLBACK,
                           "requested_model": _agy_model_info.get("requested_model"),
                           "resolved_from": "safe_fallback", "router": _agy_model_info.get("router")}
    log(f"모델 선택: {tid} used={_agy_model} requested={_agy_model_info.get('requested_model') or _agy_model} mode={_agy_model_info.get('mode')} from={_agy_model_info.get('resolved_from')}")
    meta["status"] = "진행중"
    meta["claimed_at"] = now_iso()
    meta["claimed_by"] = WHO
    meta["leased_by"] = WHO  # 261227 LEASE_STAMP_ON_CLAIM_V1
    from datetime import timedelta as _td_ls
    meta["lease_until"] = (datetime.now().astimezone() + _td_ls(minutes=30)).isoformat(timespec="seconds")
    _gw2_stamp_claim_lease(meta)  # 261230 GW2_CLAIM_LEASE_TOKEN_V1: claim 우회 선점에도 lease_token·lease_epoch 발급
    meta["model_mode"] = str(_agy_model_info.get("mode") or "auto")
    meta["model_requested"] = str(_agy_model_info.get("requested_model") or _agy_model)
    meta["model_used"] = str(_agy_model)
    meta["model_source"] = str(_agy_model_info.get("resolved_from") or "")
    meta["reasoning_effort_requested"] = str(_agy_model_info.get("reasoning_effort_requested") or "")
    meta["reasoning_effort_applied"] = str(_agy_model_info.get("reasoning_effort_applied") or "")
    meta["multi_verify"] = str(bool(_agy_model_info.get("multi_verify"))).lower()
    _atomic_write_text(dest, dump_frontmatter(meta, body))
    log(f"선점: {tid} {title}")
    if os.getenv("WORK_CORE_FLOW_V1", "1") != "0":
        try:
            _wc_in = subprocess.run([sys.executable, os.path.expanduser("~/.hermes/scripts/work_core.py"), "intake", "--ticket", tid, "--query", title[:80]], capture_output=True, text=True, timeout=25)
            if _wc_in.returncode != 0:
                log(f"work_core intake rc={_wc_in.returncode}: {tid}")
        except Exception as _wce:
            log(f"work_core intake err: {_wce}")
    post_event({"status": "running", "task": f"{tid} 선점: 진행중/{WHO} 이동 완료"})

    WORK.mkdir(parents=True, exist_ok=True)
    prompt = build_prompt(meta, body)
    env = dict(os.environ)
    env["HOME"] = AGY_HOME
    _agy_started_at = now_iso()
    _agy_t0 = time.monotonic()
    try:
        r = subprocess.run(
            [AGY, "--dangerously-skip-permissions", "--mode", "auto", "--add-dir", "/home/fred9303", "--add-dir", "/mnt/nas_10tb/hermes/04_에이전트_협업", "--model", _agy_model, "-p", prompt],
            cwd=WORK, capture_output=True, text=True, timeout=AGY_TIMEOUT, env=env,
        )
        out = (r.stdout or "").strip()
        err = (r.stderr or "").strip()
    except subprocess.TimeoutExpired:
        out, err = "", f"agy 시간 초과 {AGY_TIMEOUT}초"
        r = None

    ok = bool(out) and len(out) > 50 and (r is None or r.returncode == 0)
    _agy_execution_receipt(tid, ok=ok, started_at=_agy_started_at, ms=int((time.monotonic() - _agy_t0) * 1000), prompt_chars=len(prompt), out_chars=len(out), rc=(r.returncode if r is not None else None), model_requested=_agy_model_info.get("requested_model"), model_used=_agy_model, model_mode=_agy_model_info.get("mode"), model_source=_agy_model_info.get("resolved_from"), router_level=((_agy_model_info.get("router") or {}).get("collab_level") if isinstance(_agy_model_info.get("router"), dict) else None), reasoning_effort_requested=_agy_model_info.get("reasoning_effort_requested"), reasoning_effort_applied=_agy_model_info.get("reasoning_effort_applied"), multi_verify=_agy_model_info.get("multi_verify"), verifiers=_agy_model_info.get("verifiers"), retry_strategy=_agy_model_info.get("retry_strategy"), assignment_worker=_agy_model_info.get("assignment_worker"))
    if not ok:
        raw = (err or out or "agy 빈 응답")
        reason = _quota_reason(raw)
        log(f"실패: {tid} {reason}")
        # 2026-12-17 공장점검: 실패 반환 때 claimed_by 를 비우지 않아 티켓이
        # '대기 + claimed_by=나' 상태로 굳었다(find_tickets 는 claimed_by 가 비어야 집는다).
        # 261217-95·87 이 그렇게 대기에서 영영 안 잡히는 상태였다.
        meta["status"] = "대기"
        meta["resume_after"] = ""
        meta["fail_reason"] = reason.replace("\n", " ")
        meta["claimed_by"] = ""
        meta["claimed_at"] = ""
        try:
            meta["return_count"] = str(int(meta.get("return_count") or 0) + 1)
        except Exception:
            meta["return_count"] = "1"
        _apply_pingpong_cooldown(meta)  # 261226 PINGPONG_COOLDOWN_V1
        _gw2_clear_lease_on_return(meta)
        _mark_quota(reason)
        back = QUEUE / "대기" / dest.name
        _atomic_write_text(back, dump_frontmatter(meta, body))
        dest.unlink()
        post_event({"status": "blocked", "task": f"{tid} 실패: 대기로 반환", "summary": f"제미나이2 -> 피클2: {tid} 실패로 대기로 돌렸어요. 이유: {reason}"})
        return False

    # 결과 기록: agy 출력 전문을 보고서로 저장
    report_dir = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/03_보고서_리서치/2026-12")
    report_dir.mkdir(parents=True, exist_ok=True)
    report = report_dir / f"261212-gemini2-{tid}.md"
    report.write_text(
        f"# 제미나이2 작업 결과 {tid} {title}\n\n"
        f"- 시각: {now_iso()}\n- 티켓: {tid}\n"
        f"- 모델: 사용 {_agy_model} · 요청 {_agy_model_info.get('requested_model') or _agy_model} · 지정 {_agy_model_info.get('mode')} · 출처 {_agy_model_info.get('resolved_from')}\n\n{out}\n",
        encoding="utf-8",
    )
    log(f"완료 시도(입구검사 경유): {tid} 보고서 {report}")
    body = _with_five(meta, body, report, out=out)
    _atomic_write_text(dest, dump_frontmatter(meta, body))
    tok = str(meta.get("lease_token") or "").strip()
    tok_args = ["--lease-token", tok] if tok else []
    _res_line = _extract_five_line(out, "결과", f"{WHO} 완료 · 보고서 {report}")
    # 270101 P0-B: 완료 요약 끝에 실제 보고서 줄 수/SHA256 자동 첨부 (롤백: GW2_REPORT_META_SUMMARY_V1=0)
    if os.getenv("GW2_REPORT_META_SUMMARY_V1", "1") != "0":
        try:
            _rep_raw = report.read_bytes()
            _rep_lines = len([ln for ln in _rep_raw.decode("utf-8", errors="ignore").splitlines() if ln.strip()])
            _rep_sha = hashlib.sha256(_rep_raw).hexdigest()
            if _rep_sha not in _res_line:
                _res_line = f"{_res_line[:200]} ({_rep_lines}줄 · 보고서 SHA256: {_rep_sha})"
        except Exception:
            pass
    if os.getenv("WORK_CORE_FLOW_V1", "1") != "0":
        try:
            _wc_cmd = [sys.executable, os.path.expanduser("~/.hermes/scripts/work_core.py"), "verify", "--ticket", tid, "--target", str(report)]
            if tok:
                _wc_cmd += ["--lease-token", tok]
            _wc_ve = subprocess.run(_wc_cmd, capture_output=True, text=True, timeout=90)
            if _wc_ve.returncode != 0:
                log(f"work_core verify warn rc={_wc_ve.returncode}: {tid}")
        except Exception as _wce:
            log(f"work_core verify err: {_wce}")
    dr = _qb_cmd(["done", "--id", tid, "--who", WHO, "--files", str(report), "--summary", _res_line[:300], *tok_args])
    if dr.returncode != 0:
        # 261230 GW2_SOFT_WARN_RETURN_V1: 하드 차단은 종전 그대로, [warn]/verdict=warn 뿐인 반송은 ready 유지 + fail_reason만
        _gw2_done_failure_return(meta, body, dest, tid, dr.returncode, dr.stdout or "", dr.stderr or "", tok=tok)
        return False
    _clear_quota()
    post_event({"status": "done", "task": f"{tid} 완료: {title}", "summary": f"제미나이2 -> 피클2: {tid} {title} 끝냈어요. 보고서: {report}"})
    return True


QUOTA_STATE = Path(f"/home/fred9303/.hermes/state/gemini_quota_until_{WHO}.json")
PROBE_CAP_SEC = 1800


def _clear_quota() -> None:
    try:
        if QUOTA_STATE.exists():
            QUOTA_STATE.unlink()
    except Exception as _e:
        print(f"[gemini_worker_2] log write failed: {_e}", file=sys.stderr)
    try:
        import account_health as _ah
        _ah.mark_active_if_tracked(WHO, source=WHO)
    except Exception as _e:
        print(f"[gemini_worker_2] log write failed: {_e}", file=sys.stderr)


def _quota_reason(raw: str) -> str:
    """실패 사유를 300자로 자르되, 한도(quota) 문구는 잘려 사라지지 않게 한다.

    2026-12-19 공장점검: agy 는 stderr 맨 앞에 281자짜리 AppArmor 경고를 붙이고
    그 뒤에 'error: Individual quota reached ... Resets in 93h4m37s' 를 쓴다.
    기존 `[:300]` 은 경고만 남기고 한도 문구를 잘라버려,
    gemini_wake_gate 가 한도 소진을 못 읽고 10분마다 계속 깨워 실패를 반복했다.
    """
    text = (raw or "").replace("\r", "")
    low = text.lower()
    if "quota reached" in low or "resource_exhausted" in low or "429" in low:
        parts = []
        for line in text.splitlines():
            l = line.lower()
            if ("quota reached" in l or "resource_exhausted" in l
                    or "resets in" in l or "429" in l):
                parts.append(line.strip())
        if parts:
            return " ".join(parts)[:600]
    return text[:300]

def _mark_quota(reason: str) -> None:
    """429/RESOURCE_EXHAUSTED 면 워커별 상태 파일에 최대 30분 짧은 재탐색 대기를 기록한다."""
    if re.search(r"\b(401|403)\b|unauthenticated|invalid_grant|auth.*expired", reason or "", re.I):
        try:
            import account_health as _ah
            _sc = 403 if re.search(r"\b403\b", reason or "") else 401
            _ah.record_account_event(WHO, status_code=_sc, state="expired", reason=(reason or "")[:120], source=WHO)
        except Exception:
            pass
    if not re.search(r"RESOURCE_EXHAUSTED|quota reached|429", reason or "", re.I):
        return
    m = re.search(r"Resets in (\d+)h(\d+)m", reason or "")
    raw_sec = (int(m.group(1)) * 60 + int(m.group(2))) * 60 if m else PROBE_CAP_SEC
    probe_sec = min(max(raw_sec, 60), PROBE_CAP_SEC)
    now = time.time()
    until = now + probe_sec
    try:
        import account_health as _ah
        _ah.record_account_event(WHO, status_code=429, state="cooldown", retry_after_sec=raw_sec, reason=(reason or "")[:120], source=WHO)
    except Exception as _e:
        print(f"[gemini_worker_2] log write failed: {_e}", file=sys.stderr)
    try:
        QUOTA_STATE.parent.mkdir(parents=True, exist_ok=True)
        _body = json.dumps({
            "who": WHO,
            "until": until,
            "reported_until": now + raw_sec,
            "probe_sec": probe_sec,
            "why": reason[:200],
            "at": now_iso(),
        }, ensure_ascii=False)
        import os as _os
        if _os.getenv("V02_QUOTA_LOCK","1") == "0":
            QUOTA_STATE.write_text(_body, encoding="utf-8")
        else:
            import fcntl as _fc
            import tempfile as _tf
            with open(str(QUOTA_STATE)+".flock","a") as _lk:
                _fc.flock(_lk, _fc.LOCK_EX | _fc.LOCK_NB)
                if QUOTA_STATE.exists():
                    _prev = json.loads(QUOTA_STATE.read_text(encoding="utf-8"))
                    if float(_prev.get("until",0)) > until:
                        raise BlockingIOError("quota state newer")
                with _tf.NamedTemporaryFile(dir=QUOTA_STATE.parent, mode="w",
                                             encoding="utf-8", delete=False) as _tmp:
                    _tmp.write(_body)
                    _tmp.flush()
                    _os.fsync(_tmp.fileno())
                _os.replace(_tmp.name, QUOTA_STATE)
    except BlockingIOError:
        raise
    except Exception as _e:
        print(f"[gemini_worker_2] log write failed: {_e}", file=sys.stderr)


def _quota_wait_left() -> float:
    try:
        d = json.loads(QUOTA_STATE.read_text(encoding="utf-8"))
        cap_until = min(float(d.get("until", 0)), QUOTA_STATE.stat().st_mtime + float(PROBE_CAP_SEC))
        return max(0.0, cap_until - time.time())
    except Exception:
        return 0.0


_CODEX_AUTO_REPORT_PREFIX = {
    "codex_auto": "261226-codex-auto",
    "codex_auto_2": "261226-codex-auto-2",
    "codex_auto_3": "261226-codex-auto-3",
}
_CODEX_AUTO_ENABLED_ENV = {
    "codex_auto": "CODEX_AUTO_ENABLED",
    "codex_auto_2": "CODEX_AUTO_2_ENABLED",
    "codex_auto_3": "CODEX_AUTO_3_ENABLED",
}


# 270101 WIRE-QUOTA-SLOT: 한도 원장(state/receipts/quota_ledger_latest.json)의 5h/7d 사용률 ≥95% 슬롯은 직접 실행을 회피한다.
#   270101 WIRE-QUOTA-ALIAS: 워커명 → 원장 계정명 별칭 연결(router_core.quota_canonical_account: gemini_auto→gemini_pro, gemini_auto_2→gemini_2).
#   router_core.quota_entry_for()/quota_account_state() 재사용 · 원장 없음/오류/계정 미등록은 False(fail-open → 기존 동작 그대로).
def _quota_slot_exhausted(worker_id: str) -> bool:
    try:
        import router_core as _rc
        _led, _err = _rc._quota_load()
        if not isinstance(_led, dict):
            return False
        _ent = _rc.quota_entry_for(_led, worker_id)
        if not isinstance(_ent, dict):
            return False
        return bool(_rc.quota_account_state(_ent).get("exhausted"))
    except Exception:
        return False


def _write_codex_auto_status(status: str, ticket: str | None = None, reset_at: str | None = None, note: str = "", worker_id: str = "codex_auto") -> None:
    p = Path(f"/home/fred9303/.hermes/worker_status/{worker_id}.json")
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        payload = {
            "worker": worker_id,
            "status": status,
            "ticket": ticket,
            "reset_at": reset_at,
            "updated_at": now_iso(),
            "last_seen": now_iso(),
            "source": "codex_auto_worker" if worker_id == "codex_auto" else f"{worker_id}_worker",
            "note": note,
        }
        _atomic_write_text(p, json.dumps(payload, ensure_ascii=False, indent=2))
    except Exception as _e:
        print(f"[gemini_worker_2] log write failed: {_e}", file=sys.stderr)


_CODEX_ACK_STATE = Path("/home/fred9303/.hermes/state/codex_claim_ack.json")


def _ack_state_load() -> dict:
    try:
        d = json.loads(_CODEX_ACK_STATE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _ack_state_save(d: dict) -> None:
    try:
        _CODEX_ACK_STATE.parent.mkdir(parents=True, exist_ok=True)
        _tmp = _CODEX_ACK_STATE.with_suffix(".json.tmp")
        _atomic_write_text(_tmp, json.dumps(d, ensure_ascii=False, indent=1))
        os.replace(_tmp, _CODEX_ACK_STATE)
    except Exception:
        pass


def _claim_refused_recent(worker_id: str, tid: str) -> bool:
    """방금 선점 거부된 티켓은 쿨다운(기본 900초) 안에 다시 집지 않는다."""
    try:
        cd = float(os.getenv("CODEX_CLAIM_REFUSE_COOLDOWN", "900"))
    except ValueError:
        cd = 900.0
    try:
        ts = float((_ack_state_load().get("refused") or {}).get(f"{worker_id}:{tid}") or 0)
    except Exception:
        ts = 0.0
    return bool(ts) and (time.time() - ts) < cd


def _mark_claim_refused(worker_id: str, tid: str) -> None:
    d = _ack_state_load()
    refused = d.get("refused") if isinstance(d.get("refused"), dict) else {}
    now = time.time()
    refused[f"{worker_id}:{tid}"] = now
    refused = {k: v for k, v in refused.items() if now - float(v or 0) < 86400}
    d["refused"] = refused
    _ack_state_save(d)


def _claim_event_once(key: str) -> bool:
    """같은 선점 실패 이벤트는 쿨다운(기본 1800초) 안에 한 번만 보낸다."""
    try:
        cd = float(os.getenv("CODEX_CLAIM_EVENT_COOLDOWN", "1800"))
    except ValueError:
        cd = 1800.0
    d = _ack_state_load()
    sent = d.get("event_sent") if isinstance(d.get("event_sent"), dict) else {}
    now = time.time()
    try:
        last = float(sent.get(key) or 0)
    except Exception:
        last = 0.0
    if last and (now - last) < cd:
        return False
    sent[key] = now
    sent = {k: v for k, v in sent.items() if now - float(v or 0) < 86400}
    d["event_sent"] = sent
    _ack_state_save(d)
    return True


def _find_codex_auto_ticket(worker_id: str = "codex_auto") -> Path | None:
    # 270101 P0-A: 이미 진행중/{worker_id}/ 에 배정된 미실행 티켓도 우선 수거 (롤백: CODEX_AUTO_INPROGRESS_PICKUP_V1=0)
    if os.getenv("CODEX_AUTO_INPROGRESS_PICKUP_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
        inprog_dir = QUEUE / "진행중" / worker_id
        if inprog_dir.is_dir():
            for p in sorted(inprog_dir.glob("*.md")):
                try:
                    text = p.read_text(encoding="utf-8")
                except Exception:
                    continue
                meta, body = parse_frontmatter(text)
                _owner = (meta.get("owner") or "").strip()
                _cby = (meta.get("claimed_by") or "").strip()
                if _owner != worker_id and _cby != worker_id:
                    continue
                if meta.get("status", "") not in ("진행중", "대기"):
                    continue
                if os.getenv("CODEX_CLAIM_ACK_V1", "1") != "0" and _claim_refused_recent(worker_id, str(meta.get("id") or "").strip()):
                    continue
                return p
    waiting = QUEUE / "대기"
    if not waiting.is_dir():
        return None
    for p in sorted(waiting.glob("*.md")):
        try:
            text = p.read_text(encoding="utf-8")
        except Exception:
            continue
        meta, body = parse_frontmatter(text)
        if (meta.get("owner") or "").strip() != worker_id:
            continue
        if (meta.get("claimed_by") or "").strip() or meta.get("status", "대기") != "대기":
            continue
        if os.getenv("CODEX_CLAIM_ACK_V1", "1") != "0" and _claim_refused_recent(worker_id, str(meta.get("id") or "").strip()):
            continue
        ra = (meta.get("resume_after") or "").strip().strip("\"'")
        if ra:
            try:
                from datetime import datetime as _dt, timezone as _tz
                _rdt = _dt.fromisoformat(ra.replace("Z", "+00:00"))
                if _rdt.tzinfo is None:
                    _rdt = _rdt.replace(tzinfo=_dt.now().astimezone().tzinfo)
                if _rdt.timestamp() > _dt.now(_tz.utc).timestamp():
                    continue
            except Exception:
                pass
        if _gate_blocked(meta, who=worker_id, path_mtime=p.stat().st_mtime, path=p, body=body):
            continue
        return p
    return None


def _qb_cmd(args_list: list[str]) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["HOME"] = "/home/fred9303"
    return subprocess.run(
        [sys.executable, "/home/fred9303/.hermes/scripts/queue_board.py", *args_list],
        capture_output=True, text=True, timeout=60, env=env,
    )


# 261226 버그 2 수리: WP40 풀 선점은 진행중/ 루트에 파일을 놓는다.
# 1초 롤백: CODEX_CLAIM_ROOT_FALLBACK_V1=0 이면 예전처럼 진행중/{worker_id}/ 만 본다.
CODEX_CLAIM_ROOT_FALLBACK_ENV = "CODEX_CLAIM_ROOT_FALLBACK_V1"


def _locate_claimed_ticket(worker_id: str, ticket_name: str, tid: str, queue_root: Path | None = None) -> Path:
    """claim 뒤 진행중에 놓인 티켓 파일 경로를 찾는다.

    1순위 진행중/{worker_id}/{ticket_name} (기존 구조)
    2순위 진행중/{ticket_name} (WP40 풀 선점 — 진행중/ 루트)
    CODEX_CLAIM_ROOT_FALLBACK_V1=0 이면 루트 확인을 끄고 기존 탐색만 한다.
    """
    q = queue_root if queue_root is not None else QUEUE
    wdir = q / "진행중" / worker_id
    claimed_path = wdir / ticket_name
    if not claimed_path.is_file():
        cands = list(wdir.glob(f"*{tid}*.md"))
        if cands:
            claimed_path = cands[0]
    if claimed_path.is_file():
        return claimed_path
    if os.environ.get(CODEX_CLAIM_ROOT_FALLBACK_ENV, "1").strip().lower() in ("0", "false", "no", "off"):
        return claimed_path
    rdir = q / "진행중"
    direct = rdir / ticket_name
    if direct.is_file():
        return direct
    for cand in sorted(rdir.glob(f"*{tid}*.md")):
        if not cand.is_file():
            continue
        try:
            _cm, _ = parse_frontmatter(cand.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            _cm = {}
        if str(_cm.get("id") or "").strip() == str(tid).strip():
            return cand
    for cand in sorted(rdir.glob(f"*{tid}*.md")):
        if cand.is_file():
            return cand
    return claimed_path


# done 반려(rc!=0)는 설정값과 관계없이 완료로 세지 않는다.


def run_codex_auto_cycle(worker_id: str = "codex_auto") -> int:
    """Codex Auto 1슬롯 공식 큐 연결 실행기 (261226-293 / 261226 2·3호 슬롯 확장).

    worker_id: codex_auto · codex_auto_2 · codex_auto_3. 슬롯마다 계정(CODEX_HOME)·
    잠금·작업폴더·롤백 ENV·영수증·상태파일이 따로다(codex_guard_wrapper 가 처리).
    """
    if worker_id not in CODEX_AUTO_WORKERS:
        worker_id = "codex_auto"
    sdir = "/home/fred9303/.hermes/scripts"
    if sdir not in sys.path:
        sys.path.insert(0, sdir)
    import codex_guard_wrapper as _cgw

    guard = _cgw.evaluate_guard(worker_id=worker_id)
    if guard.get("action") != "ready":
        _write_codex_auto_status(
            "disabled" if not guard.get("expired") else "expired",
            note=str(guard.get("reason") or "guard_not_ready"),
            worker_id=worker_id,
        )
        return 0

    # 270101 WIRE-QUOTA-SLOT: 한도 원장 ≥95% 슬롯(예: codex_auto 5h 96%)은 직접 실행을 회피한다
    if _quota_slot_exhausted(worker_id):
        _write_codex_auto_status("near_limit", note="한도 원장 5h/7d ≥95% — 이번 주기 실행 회피(router_core.quota_account_state)", worker_id=worker_id)
        return 0

    ws_path = Path(f"/home/fred9303/.hermes/worker_status/{worker_id}.json")
    if ws_path.is_file():
        try:
            ws = json.loads(ws_path.read_text(encoding="utf-8"))
            if ws.get("status") == "limit_waiting":
                ra = (ws.get("reset_at") or "").strip()
                if not ra:
                    return 0
                from datetime import datetime as _dt, timezone as _tz
                _rdt = _dt.fromisoformat(ra.replace("Z", "+00:00"))
                if _rdt.timestamp() > _dt.now(_tz.utc).timestamp():
                    return 0
        except Exception:
            pass

    ticket = _find_codex_auto_ticket(worker_id)
    if not ticket:
        return 0

    tmeta, tbody = parse_frontmatter(ticket.read_text(encoding="utf-8"))
    tid = tmeta.get("id", ticket.stem)
    title = tmeta.get("title", "")

    # 270101 P0-A: 진행중/{worker_id}/ 에서 바로 수거했고 유효 임대 토큰이 이미 살아있으면 재선점 생략
    _already_inprog = (ticket.parent == (QUEUE / "진행중" / worker_id))
    _reuse_existing_lease = False
    if _already_inprog and os.getenv("CODEX_AUTO_INPROGRESS_PICKUP_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
        _ex_tok = str(tmeta.get("lease_token") or "").strip()
        try:
            _ex_lu = datetime.fromisoformat(str(tmeta.get("lease_until") or "").replace("Z", "+00:00"))
            _ex_fresh = _ex_lu.tzinfo is not None and _ex_lu > datetime.now(timezone.utc)
        except (TypeError, ValueError):
            _ex_fresh = False
        if (_ex_tok and _ex_fresh
                and str(tmeta.get("status") or "").strip() == "진행중"
                and str(tmeta.get("claimed_by") or "").strip() == worker_id
                and str(tmeta.get("leased_by") or "").strip() == worker_id):
            _reuse_existing_lease = True

    if _reuse_existing_lease:
        claimed_path = ticket
        issued_tokens = [str(tmeta.get("lease_token") or "").strip()]
    else:
        claim_r = _qb_cmd(["claim", "--id", tid, "--who", worker_id])
        if claim_r.returncode != 0:
            log(f"{worker_id} claim 실패: {tid} rc={claim_r.returncode} {(claim_r.stderr or claim_r.stdout)[-200:]}")
            return 0
        if os.getenv("CODEX_CLAIM_ACK_V1", "1") != "0":
            # 261227-CODEX-CLAIM-ACK: queue_board claim 은 '선점 거부'도 rc=0 으로 끝난다
            # (ALREADY_CLAIMED·DEFER_CONFLICT·결정 대기·LOAD_GATE·POOL_FULL 등). CLAIMED: 가 없으면
            # 선점이 안 된 것이므로 임대 영수증 불일치로 오진하지 않고 실제 사유를 남긴 뒤 쿨다운한다.
            _claim_out = str(claim_r.stdout or "")
            if "CLAIMED:" not in _claim_out:
                _claim_msg = " ".join(x.strip() for x in _claim_out.splitlines() if x.strip())[:300] or "(사유 없음)"
                log(f"{worker_id} claim 거부: {tid} · {_claim_msg}")
                _write_codex_auto_status("blocked", ticket=tid, note=f"선점 거부: {_claim_msg[:160]}", worker_id=worker_id)
                _mark_claim_refused(worker_id, str(tid))
                return 0

        claimed_path = _locate_claimed_ticket(worker_id, ticket.name, tid)
        issued_tokens = [line.partition("LEASE_TOKEN:")[2].strip()
                         for line in (claim_r.stdout or "").splitlines()
                         if line.startswith("LEASE_TOKEN:")]
    try:
        cmeta, cbody = parse_frontmatter(claimed_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError):
        cmeta, cbody = {}, ""
    lease_token = str(cmeta.get("lease_token") or "").strip()
    try:
        lease_until = datetime.fromisoformat(str(cmeta.get("lease_until") or "").replace("Z", "+00:00"))
        lease_fresh = lease_until.tzinfo is not None and lease_until > datetime.now(timezone.utc)
    except (TypeError, ValueError):
        lease_fresh = False
    claim_verified = (
        claimed_path.is_file()
        and str(cmeta.get("id") or "").strip() == str(tid).strip()
        and str(cmeta.get("status") or "").strip() == "진행중"
        and str(cmeta.get("claimed_by") or "").strip() == worker_id
        and str(cmeta.get("leased_by") or "").strip() == worker_id
        and len(issued_tokens) == 1 and bool(issued_tokens[0])
        and lease_token == issued_tokens[0]
        and lease_fresh
    )
    if not claim_verified:
        log(f"{worker_id} claim 확인 실패: {tid} · 모델 실행 중단")
        _write_codex_auto_status("blocked", ticket=tid, note="공식 claim 파일·소유자·임대 영수증 불일치", worker_id=worker_id)
        if os.getenv("CODEX_CLAIM_ACK_V1", "1") != "0":
            if _claim_event_once(f"lease:{worker_id}:{tid}"):
                post_event({"status": "blocked", "task": f"{tid} {worker_id} claim 확인 실패",
                            "summary": "임대 영수증 불일치 · 모델 미실행 · 공식 작업권 재확인 필요"})
            else:
                log(f"{worker_id} claim 확인 실패 이벤트 억제(30분 내 중복): {tid}")
        else:
            post_event({"status": "blocked", "task": f"{tid} {worker_id} claim 확인 실패",
                        "summary": "임대 영수증 불일치 · 모델 미실행 · 공식 작업권 재확인 필요"})
        return 0

    _write_codex_auto_status("working", ticket=tid, note=f"공식 claim 완료 · 실행 중 ({tid})", worker_id=worker_id)
    sandbox = str(cmeta.get("sandbox") or "read-only").strip()
    if sandbox not in ("read-only", "workspace-write"):
        sandbox = "read-only"
    work_dir = f"/home/fred9303/work_staging/{worker_id}"
    cwd = str(cmeta.get("cwd") or work_dir).strip()
    Path(work_dir).mkdir(parents=True, exist_ok=True)

    prompt = (
        f"티켓 {tid}: {title}\n"
        f"규칙: 비밀 파일(.env, auth.json, *.key) 읽기 금지, /mnt/nas_10tb/인우/ 접근 금지, 유료 결제/API키 사용 금지.\n\n"
        f"{cbody[:3000]}"
        f"{_gf_prepacket(title, cbody, cmeta.get('files') or cmeta.get('target_file') or '')}"
    )
    # 270101 DYNLOOP-WIRE: router_core dyn_loop 결정(강도·단계·교차검증·재시도·배정 추천)을
    # 실제 실행기에 전달한다. 배정 추천은 기록만 한다(작업권은 이미 이 슬롯이 선점함 — 재배정 금지).
    _dyn = {}
    _pf_dyn = 0  # 270101 dep_fix: router_core import 실패 시에도 아래 run_codex_exec 배선이 NameError 없이 0을 쓰게
    try:
        import router_core as _rc_dyn
        try:
            _pf_dyn = int(cmeta.get("return_count") or 0)
        except (TypeError, ValueError):
            _pf_dyn = 0
        _dyn = _rc_dyn.dyn_loop((str(title or "") + "\n" + str(cbody or "")).strip()[:800],
                                ctx={"ticket": str(tid), "prior_failures": _pf_dyn}) or {}
    except Exception:
        _dyn = {}
    _dyn_eff = str(_dyn.get("reasoning_effort") or "")
    if _dyn_eff == "python_sql":  # L0: 모델 강도 아님 — 선점된 티켓 실행은 최저 강도
        _dyn_eff = "low"
    _dyn_assign = _dyn.get("assignment") if isinstance(_dyn.get("assignment"), dict) else {}
    _dyn_retry = _dyn.get("retry_strategy") if isinstance(_dyn.get("retry_strategy"), dict) else {}
    log(f"라우터 결정: {tid} level={(_dyn.get('difficulty') or {}).get('level')} effort={_dyn.get('reasoning_effort')}->{_dyn_eff} multi_verify={_dyn.get('multi_verify')} retry={_dyn_retry.get('strategy')} assign={_dyn_assign.get('worker')}")
    res = _cgw.run_codex_exec(
        prompt=prompt,
        sandbox=sandbox,
        cwd=cwd,
        timeout=300,
        worker_id=worker_id,
        ticket_id=tid,
        lease_token=lease_token,
        reasoning_effort=_dyn_eff,
        collab_level=(_dyn.get("difficulty") or {}).get("level"),
        multi_verify=bool(_dyn.get("multi_verify")),
        retry_strategy=str(_dyn_retry.get("strategy") or ""),
        assignment_worker=str(_dyn_assign.get("worker") or ""),
        failed_attempts=_pf_dyn,  # 270101 dep_fix: return_count → failed_attempts (재시도 승격 모델 선택에 실연결)
    )

    tok_args = ["--lease-token", lease_token] if lease_token else []

    if res.get("limit_reached") or res.get("action") == "limit_waiting":
        from datetime import timedelta as _td
        reset_iso = (datetime.now(timezone.utc).astimezone() + _td(minutes=30)).isoformat(timespec="seconds")
        _write_codex_auto_status("limit_waiting", ticket=tid, reset_at=reset_iso, note="한도 오류 감지 → limit_waiting · 정상 인계", worker_id=worker_id)
        try:
            ll_path = Path("/home/fred9303/.hermes/state/limit_locks.json")
            with _limit_locks_guard(ll_path):
                ll = json.loads(ll_path.read_text(encoding="utf-8")) if ll_path.is_file() else {}
                if not isinstance(ll, dict):
                    ll = {}
                ll[worker_id] = {"until_ts": int(time.time() + 1800), "since": now_iso(), "strikes": 1, "why": "limit_waiting"}
                _limit_locks_write_json(ll_path, ll)
        except Exception:
            pass
        checklist = (
            f"- [ ] {worker_id} 한도 도달(limit_waiting)로 gemini_auto에 정상 인계\n"
            f"- 확인 방법: python3 /home/fred9303/.hermes/scripts/codex_guard_wrapper.py --worker-id {worker_id} --status\n"
            f"- 되돌리기: {_CODEX_AUTO_ENABLED_ENV[worker_id]}=0"
        )
        hr = _qb_cmd(["handoff", "--id", tid, "--to", "gemini_auto", "--who", worker_id, "--checklist", checklist, "--summary", f"{worker_id} 한도 도달(limit_waiting) 정상 인계", *tok_args])
        if hr.returncode != 0:
            _write_codex_auto_status("blocked", ticket=tid, note=f"한도 인계 결과 불명 rc={hr.returncode} · 공식 상태 재확인 필요", worker_id=worker_id)
            post_event({"status": "blocked", "task": f"{tid} {worker_id} 한도 인계 확인 필요",
                        "summary": "인계가 확인되지 않아 자동 반납을 중단하고 공식 상태 확인 필요"})
            return 0
        post_event({"status": "blocked", "task": f"{tid} {worker_id} 한도 인계", "summary": f"{worker_id} 한도 도달(limit_waiting) → gemini_auto 정상 인계"})
        return 0

    if not res.get("ok"):
        reason = str(res.get("reason") or "exec_failed")
        if res.get("action") == "timeout":
            _write_codex_auto_status("blocked", ticket=tid, note="실행 시간 초과 · 결과 불명 · 작업권 재확인 필요", worker_id=worker_id)
            post_event({"status": "blocked", "task": f"{tid} {worker_id} 시간 초과",
                        "summary": "실행 결과 불명 · 자동 반납과 재실행 중단 · 공식 상태 확인 필요"})
            return 0
        _write_codex_auto_status("idle", ticket=None, note=f"실행 실패 반환: {reason}", worker_id=worker_id)
        _qb_cmd(["release", "--id", tid, "--who", worker_id, "--reason", reason[:80], "--no-strike", *tok_args])
        return 0

    raw_output = res.get("stdout")
    out_txt = raw_output.strip() if isinstance(raw_output, str) else ""
    receipt_p = str(res.get("receipt_path") or "").strip()
    receipt = {}
    try:
        if receipt_p:
            receipt_file = Path(receipt_p)
            if receipt_file.is_file() and receipt_file.stat().st_size <= 65536:
                receipt = json.loads(receipt_file.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError):
        pass
    receipt_ok = (
        isinstance(receipt, dict)
        and receipt.get("ok") is True
        and receipt.get("action") == "executed"
        and type(receipt.get("returncode")) is int and receipt["returncode"] == 0
        and receipt.get("worker_id") == worker_id
        and receipt.get("ticket_id") == tid
        and receipt.get("lease_token") == lease_token
        and receipt.get("sandbox") == sandbox
        and receipt.get("stdout_sha256") == hashlib.sha256(raw_output.encode("utf-8")).hexdigest()
        and receipt.get("paid_fallback") is False
        and receipt.get("api_key_isolated") is True
    ) if out_txt else False
    if (res.get("action") != "executed" or type(res.get("returncode")) is not int
            or res["returncode"] != 0 or not receipt_ok):
        log(f"{worker_id} 실행 영수증 확인 실패: {tid} · 완료 중단")
        _write_codex_auto_status("blocked", ticket=tid, note="빈 결과 또는 실행 영수증 불일치 · 공식 재확인 필요", worker_id=worker_id)
        post_event({"status": "blocked", "task": f"{tid} {worker_id} 실행 영수증 확인 실패",
                    "summary": "결과·영수증 불일치 · done 미호출 · 작업권 보존"})
        return 0

    report_dir = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/03_보고서_리서치/2026-12")
    report_dir.mkdir(parents=True, exist_ok=True)
    report = report_dir / f"{_CODEX_AUTO_REPORT_PREFIX[worker_id]}-{tid}.md"
    report.write_text(
        f"# Codex Auto 작업 결과 {tid} {title}\n\n"
        f"- 시각: {now_iso()}\n- 워커: {worker_id}\n- 샌드박스: {sandbox}\n- 영수증: {receipt_p}\n\n"
        f"{out_txt}\n\n"
        f"- 결과: {tid} {title} 실행 완료\n"
        f"- 확인 방법: 영수증 {receipt_p} 및 codex_guard_wrapper --worker-id {worker_id} --status 확인\n"
        f"- 다시 쓸 것: {receipt_p}\n"
        f"- 실패 모양: 없음 (paid_fallback=false, api_key_isolated=true)\n"
        f"- 증거 자리: {report} · {receipt_p}\n",
        encoding="utf-8",
    )
    if claimed_path.is_file():
        cm2, cb2 = parse_frontmatter(claimed_path.read_text(encoding="utf-8"))
        cb2 = _with_five(cm2, cb2, report)
        _atomic_write_text(claimed_path, dump_frontmatter(cm2, cb2))

    # 270101 P0-A: codex_auto 완료 전 work_core verify 호출해 현재 임대 세대 영수증 발급 (롤백: WORK_CORE_FLOW_V1=0)
    if os.getenv("WORK_CORE_FLOW_V1", "1") != "0":
        try:
            _wc_cmd = [sys.executable, os.path.expanduser("~/.hermes/scripts/work_core.py"), "verify", "--ticket", tid, "--target", str(report)]
            if lease_token:
                _wc_cmd += ["--lease-token", lease_token]
            _wc_ve = subprocess.run(_wc_cmd, capture_output=True, text=True, timeout=90)
            if _wc_ve.returncode != 0:
                log(f"{worker_id} work_core verify warn rc={_wc_ve.returncode}: {tid}")
        except Exception as _wce:
            log(f"{worker_id} work_core verify err: {_wce}")
    dr = _qb_cmd(["done", "--id", tid, "--who", worker_id, "--files", str(report), "--summary", f"{worker_id} 완료 · 영수증 {receipt_p}", *tok_args])
    if dr.returncode != 0:
        log(f"{worker_id} done 실패: {tid} rc={dr.returncode} {(dr.stderr or dr.stdout)[-200:]}")
        err_tail = (dr.stderr or dr.stdout or "").strip()[-300:]
        _write_codex_auto_status("idle", ticket=None, note=f"done 실패 반환: {tid} rc={dr.returncode}", worker_id=worker_id)
        post_event({
            "status": "blocked",
            "task": f"{tid} {worker_id} done 실패",
            "summary": f"{worker_id} done 반려 rc={dr.returncode} · {tid} 완료 아님 · {err_tail}",
            "rc": dr.returncode,
            "stderr_tail": err_tail,
        })
        return 0
    _write_codex_auto_status("idle", ticket=None, note=f"완료: {tid}", worker_id=worker_id)
    post_event({"status": "done", "task": f"{tid} {worker_id} 완료", "summary": f"{worker_id} -> 총괄팀: {tid} 완료. 보고서 {report}"})
    return 1


def _run_codex_auto_parallel() -> None:
    """gemini_auto 주기에서 Codex Auto 3슬롯을 병렬로 한 바퀴 돈다 (261226 연결).

    1번(codex_auto)은 기존처럼 이 프로세스에서 돌리고, 2·3번은 같은 스크립트를
    --who 로 띄운 자식 프로세스로 동시에 돌린다(슬롯마다 계정·잠금·작업폴더 분리).
    """
    procs = []
    try:
        script = os.path.abspath(__file__)
    except Exception:
        script = "/home/fred9303/.hermes/scripts/gemini_worker_2.py"
    for wid in ("codex_auto_2", "codex_auto_3"):
        try:
            # [261229 슬롯1 · COMBO-A] GW2_CODEX_CHILD_PRECHECK_V1(=0 롤백): 가드 미준비면 자식 기동 생략
            if os.environ.get("GW2_CODEX_CHILD_PRECHECK_V1", "1").strip() != "0":
                try:
                    import codex_guard_wrapper as _cgw_pre
                    _gpre = _cgw_pre.evaluate_guard(worker_id=wid)
                    if _gpre.get("action") != "ready":
                        log(f"{wid} 가드 미준비 → 자식 기동 생략")
                        try:
                            _write_codex_auto_status("disabled" if not _gpre.get("expired") else "expired",
                                                     note=str(_gpre.get("reason") or "guard_not_ready"), worker_id=wid)
                        except Exception:
                            pass
                        continue
                except Exception as _cgw_e:
                    log(f"{wid} 가드 사전확인 실패({type(_cgw_e).__name__}) → 자식 기동 진행")
            procs.append((wid, subprocess.Popen([sys.executable, script, "--who", wid])))
        except Exception as exc:
            log(f"{wid} 자식 기동 실패: {exc}")
    try:
        run_codex_auto_cycle("codex_auto")
    except Exception as exc:
        log(f"codex_auto 예외: {exc}")
    for wid, p in procs:
        try:
            rc = p.wait(timeout=360)
            log(f"{wid} 자식 주기 끝 rc={rc}")
        except subprocess.TimeoutExpired:
            log(f"{wid} 자식 시간 초과 → 종료")
            try:
                p.kill()
            except Exception:
                pass
        except Exception as exc:
            log(f"{wid} 자식 대기 예외: {exc}")


def main() -> int:
    # [261229 슬롯1 · COMBO-A] GW2_SINGLE_LOCK_V1(=0 롤백): codex_auto_* 자식까지 자기 프로필 락으로 1벌만.
    _gw2_lockf = None
    if os.environ.get("GW2_SINGLE_LOCK_V1", "1").strip() != "0":
        try:
            _gw2_lockf = open(LOCK_PATH, "w")
            fcntl.flock(_gw2_lockf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            log(f"이미 실행 중({WHO}), 건너뜀")
            return 0
        except Exception as _gw2_le:
            log(f"단일 락 준비 실패({type(_gw2_le).__name__}) → 락 없이 진행")
            try:
                if _gw2_lockf is not None:
                    _gw2_lockf.close()
            except Exception:
                pass
            _gw2_lockf = None
        globals()["_GW2_LOCK_FD"] = _gw2_lockf
    # 261229-DAY5A ALIVE_HEARTBEAT_V1(=0 롤백): 연락코어 생존 신호 — 일꾼이 도는 동안 10초 주기 Redis 하트비트(worker:<WHO>:alive, TTL 15s)
    if os.environ.get("ALIVE_HEARTBEAT_V1", "1").strip() != "0":
        try:
            import live_redis_bus as _lrb_alive
            _ALIVE_HB_STOP = _lrb_alive.start_heartbeat_thread(WHO, state="working")
        except Exception:
            pass
    if WHO in CODEX_AUTO_WORKERS:
        run_codex_auto_cycle(WHO)
        return 0
    if WHO == "gemini_auto":
        try:
            _run_codex_auto_parallel()
        except Exception as exc:
            log(f"codex_auto 예외: {exc}")
    _q = _quota_wait_left()
    if _q > 0:
        log(f"쿼터 소진 대기 {_q/3600:.1f}시간 남음, 건너뜀")
        return 0
    # 270101 WIRE-QUOTA-ALIAS: 한도 원장 5h/7d ≥95% 계정(별칭 gemini_auto→gemini_pro · gemini_auto_2→gemini_2)도 이번 주기 실행 회피
    if _quota_slot_exhausted(WHO):
        log("한도 원장 5h/7d ≥95% — 이번 주기 실행 회피(router_core.quota_canonical_account)")
        return 0
    try:
        import load_gate as _lg_gw
        _l5 = float(_lg_gw.check(persist=False).get("load1") or 0.0)  # 261227 load_gate 정본
    except Exception:
        _l5 = 0.0
    if _l5 > LOAD_LIMIT:
        log(f"부하 높음(load5 {_l5:.2f}), 건너뜀")
        return 0
    if _gw2_lockf is None:
        lockf = open(LOCK_PATH, "w")
        try:
            fcntl.flock(lockf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            log("이미 실행 중, 건너뜀")
            return 0
    # 261227 슬롯2: load_gate 단일 AIMD 동시 레인 입구 — 여유가 없으면 이번 주기 선점 보류
    # 롤백: GEMINI_WORKER_AIMD_GATE_V1=0 → 예전처럼 load5 기준만 본다.
    def _aimd_allow_gw():
        if os.environ.get("GEMINI_WORKER_AIMD_GATE_V1", "1") == "0":
            return True, ""
        if os.environ.get("PARALLEL_CONCURRENCY_VIEW_V1", "1") != "0":
            try:
                _sd_g = os.path.dirname(os.path.abspath(__file__))
                if _sd_g not in sys.path:
                    sys.path.insert(0, _sd_g)
                import load_gate as _lgg
                _cv_g = _lgg.concurrency_view()
                if _cv_g.get("ok"):
                    if _cv_g.get("allowed") is False or _cv_g.get("ai_valid") is not True or _cv_g.get("hard_blocked"):
                        return False, "AIMD 레인 여유 없음(진행중 %s/%s)" % (_cv_g.get("active_leases"), _cv_g.get("budget"))
                    if int(_cv_g.get("new_starts") or 0) <= 0:
                        return False, "AIMD 레인 여유 없음(진행중 %s/%s)" % (_cv_g.get("active_leases"), _cv_g.get("budget"))
                    return True, ""
            except Exception:
                pass
        try:
            _sd_g = os.path.dirname(os.path.abspath(__file__))
            if _sd_g not in sys.path:
                sys.path.insert(0, _sd_g)
            from zr_modules import zr_queue as _zqg
            if _zqg._aimd_pool_receipt() is None:
                import load_gate as _lgg
                _lgg.check(persist=True)
            _ok_g, _act_g, _lim_g = _zqg.can_acquire_pool_slot(qroot=str(QUEUE))
            if not _ok_g:
                return False, "AIMD 레인 여유 없음(진행중 %s/%s)" % (_act_g, _lim_g)
        except Exception:
            return True, ""
        return True, ""

    _ok_a, _why_a = _aimd_allow_gw()
    if not _ok_a:
        log(f"{_why_a} — 이번 주기 선점 보류")
        return 0
    tickets = find_tickets()
    if not tickets:
        log("집을 티켓 없음")
        return 0
    done = 0
    for t in tickets[:MAX_TICKETS]:
        _ok_a2, _why_a2 = _aimd_allow_gw()
        if not _ok_a2:
            log(f"{_why_a2} — 남은 티켓 선점 보류")
            break
        try:
            if process_one(t):
                done += 1
        except Exception as exc:
            log(f"예외: {t.name} {exc}")
    log(f"주기 끝: 완료 {done}건")
    return 0


# team_bus_inbox_hook
try:
    import subprocess as _sp
    _r = _sp.run(["python3", "/home/fred9303/.hermes/scripts/team_bus.py", "inbox", WHO], capture_output=True, text=True, timeout=5)
    if _r.stdout.strip(): print("TEAM_BUS_INBOX:", _r.stdout.strip()[:300], flush=True)
except Exception:
    pass

if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
