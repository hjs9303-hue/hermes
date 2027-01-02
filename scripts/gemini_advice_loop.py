#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""gemini_advice_loop.py — 제미나이 자문 요청(ASK_*.md) 자동 접수·실행·회신·검증 폐루프 어댑터.

원칙
  - 신규 데몬/타이머 0: external_ingest_pipeline.py --mode=gemini 주기에 인라인으로 붙는다.
  - 오프 스위치: GEMINI_ADVICE_LOOP_V1=0 이면 즉시 no-op 으로 건너뛴다.
  - 레인 분리: 무료 Gemini API 레인(free_api)과 수동 웹 자문(manual_web)·민감차단(blocked_sensitive)을 분리한다.
  - 중복/한도 안전: 동일 요청 ID 재실행 금지, timeout/429 는 미완 상태 보존, 자동 호출 2회 초과 금지.
"""
from __future__ import annotations

import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import time
from datetime import datetime
from typing import Any, Callable

SCRIPTS = pathlib.Path("/home/fred9303/.hermes/scripts")
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

DEFAULT_GEMINI_BOX = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/제미나이_함")
DEFAULT_STATE_PATH = pathlib.Path("/home/fred9303/.hermes/state/gemini_advice_state.json")
TEAM_BUS_SCRIPT = SCRIPTS / "team_bus.py"

SCHEMA_VERSION = "gemini_advice_loop.v1"
MAX_INPUT_CHARS = 6000
MAX_AUTO_ATTEMPTS = 2
RATE_LIMIT_COOLDOWN_SEC = 600
MIN_REPLY_BYTES = 5

FORBID_WORDS = ("김유경", "아내", "남편", "와이프", "2호선 기관사", "tail.net")
IP_RE = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
SECRET_RE = re.compile(
    r"(?:GEMINI_API_KEY|OPENAI_API_KEY|ANTHROPIC_API_KEY|BOT_TOKEN|PRIVATE KEY|\.env\b|auth\.json|sk-[A-Za-z0-9]{16,}|AIza[A-Za-z0-9_-]{20,})",
    re.IGNORECASE,
)
MANUAL_WEB_MARKERS = (
    "lane: web",
    "lane: manual",
    "수동 웹",
    "웹 자문",
    "이미지생성",
    "이미지 생성",
    "도식10장",
    "도식 생성",
)


def enabled() -> bool:
    """GEMINI_ADVICE_LOOP_V1=0 이면 비활성화한다."""
    return os.environ.get("GEMINI_ADVICE_LOOP_V1", "1") != "0"


# --- 261227 muse_4: 회신 뒤 배정·처분 폐루프 ---
# verified 는 "회신 파일 검증"일 뿐 지시 실행이 아니다. 처분(적용/기각)까지
# 추적해, 반영완료 이동으로 자동 마감하고 6시간 넘게 방치되면 총괄을 1회만 깨운다.
DISPOSITION_OWNER = "pickle_2"
DISPOSITION_ESCALATE_SEC = 6 * 3600
DISPOSITION_BACKFILL_SEC = 24 * 3600


def _parse_ts(s):
    try:
        return datetime.fromisoformat(str(s)).timestamp()
    except Exception:
        return None


def _wake_disposition(rec):
    msg = (
        f"[제미나이 자문 처분 대기] {rec.get('ask_id')} 회신 검증 후 6시간 넘게 처분 기록이 없습니다. "
        f"담당 {DISPOSITION_OWNER}: 실측 대조 후 적용/기각을 결정하고, 결정하면 회신 파일을 "
        f"제미나이_함/반영완료 로 이동해 자동 마감하세요. 회신: {pathlib.Path(str(rec.get('reply_path') or '')).name}"
    )
    try:
        r = subprocess.run(
            ["/usr/bin/python3", str(TEAM_BUS_SCRIPT), "send", "#총괄", msg,
             "--from", "gemini_agent", "--kind", "wake"],
            capture_output=True, text=True, timeout=15)
        return r.returncode == 0
    except Exception:
        return False


def _disposition_sweep(req_map, root_box, dry_run=False, wake_fn=None):
    """verified 회신의 처분 상태를 갱신한다. 새 데몬/타이머 없이 기존 주기에 탄다."""
    if os.environ.get("GEMINI_DISPOSITION_V1", "1") == "0":
        return {"enabled": False}
    done_dir = pathlib.Path(root_box) / "반영완료"
    try:
        done_names = {x.name for x in done_dir.iterdir()} if done_dir.is_dir() else set()
    except OSError:
        done_names = set()
    now = time.time()
    counts = {"pending": 0, "reflected": 0, "escalated": 0, "legacy_unchecked": 0}
    for rec in req_map.values():
        if not isinstance(rec, dict) or rec.get("status") != "verified":
            continue
        if not rec.get("disposition"):
            vt = _parse_ts(rec.get("verified_at") or rec.get("updated_at"))
            if vt is not None and now - vt <= DISPOSITION_BACKFILL_SEC:
                rec["disposition"] = "pending"
                rec["disposition_owner"] = DISPOSITION_OWNER
                rec["disposition_since"] = rec.get("verified_at") or rec.get("updated_at")
            else:
                rec["disposition"] = "legacy_unchecked"
        if rec.get("disposition") == "pending":
            reply_name = pathlib.Path(str(rec.get("reply_path") or "")).name
            if reply_name in done_names or str(rec.get("file") or "") in done_names:
                rec["disposition"] = "reflected"
                rec["disposition_at"] = _now()
            else:
                since = _parse_ts(rec.get("disposition_since"))
                if (since is not None and now - since > DISPOSITION_ESCALATE_SEC
                        and not rec.get("disposition_escalated_at") and not dry_run):
                    if (wake_fn or _wake_disposition)(rec):
                        rec["disposition_escalated_at"] = _now()
                        counts["escalated"] += 1
        key = rec.get("disposition")
        if key in counts:
            counts[key] += 1
    return counts


def _now() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _read_json(path: pathlib.Path, default: Any = None) -> Any:
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return default


def _atomic_json(path: pathlib.Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, path)


def _sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def _extract_field(text: str, patterns: tuple[str, ...]) -> str:
    for pat in patterns:
        m = re.search(pat, text, re.IGNORECASE | re.MULTILINE)
        if m:
            val = m.group(1).strip().strip("`*")
            if val:
                return val[:120]
    return ""


def classify_lane(filename: str, text: str) -> tuple[str, str]:
    """요청 파일과 본문을 검사해 (lane, reason) 을 돌려준다."""
    for w in FORBID_WORDS:
        if w in filename or w in text:
            return "blocked_sensitive", f"forbidden_word:{w}"
    if IP_RE.search(text):
        return "blocked_sensitive", "ip_address_detected"
    if SECRET_RE.search(text):
        return "blocked_sensitive", "secret_pattern_detected"

    low_name = filename.lower()
    low_text = text.lower()
    if low_name.startswith(("ask_template_", "order_")):
        return "manual_web", "template_or_order_file"
    for marker in MANUAL_WEB_MARKERS:
        if marker in low_text:
            return "manual_web", f"manual_marker:{marker}"
    if len(text) > MAX_INPUT_CHARS:
        return "manual_web", f"input_exceeds_{MAX_INPUT_CHARS}_chars"
    return "free_api", "eligible_free_api"


def extract_ask_meta(path: pathlib.Path, raw: bytes) -> dict[str, Any]:
    """ASK 파일에서 요청 ID, 내용 해시, 목표, 입력 경계, 레인을 추출한다."""
    text = raw.decode("utf-8", errors="replace")
    stem = path.stem
    ask_id = _extract_field(
        text,
        (
            r"(?:티켓\s*ID|요청\s*ID|ASK[_\s]*ID)\s*[:：]\s*([A-Za-z0-9._-]+)",
            r"^id\s*[:：]\s*([A-Za-z0-9._-]+)",
        ),
    ) or stem
    ticket = _extract_field(text, (r"(?:티켓\s*ID|티켓)\s*[:：]\s*([0-9]{6}-[A-Za-z0-9_-]+)",))
    qid = _extract_field(text, (r"(?:qid|질문\s*ID)\s*[:：]\s*(q_[A-Za-z0-9_]+)",))
    goal = ""
    for line in text.splitlines():
        s = re.sub(r"^[#>\-*\s]+", "", line).strip()
        if s:
            goal = s[:140]
            break
    lane, lane_reason = classify_lane(path.name, text)
    return {
        "ask_id": ask_id,
        "ticket": ticket,
        "qid": qid,
        "file": path.name,
        "stem": stem,
        "dir": str(path.parent),
        "content_sha256": _sha256_bytes(raw),
        "goal": goal,
        "input_chars": len(text),
        "bounded_text": text[:MAX_INPUT_CHARS],
        "lane": lane,
        "lane_reason": lane_reason,
    }


def _reply_candidates(stem: str) -> list[str]:
    short = stem[4:] if stem.startswith("ASK_") else stem
    return [f"REPLY_{stem}.md", f"REPLY_{short}.md"]


def find_existing_reply(stem: str, search_dirs: list[pathlib.Path]) -> pathlib.Path | None:
    """같은 요청에 대한 비어 있지 않은 REPLY_ 파일이 이미 있으면 반환한다."""
    cands = _reply_candidates(stem)
    for d in search_dirs:
        for name in cands:
            p = d / name
            try:
                if p.is_file() and p.stat().st_size >= MIN_REPLY_BYTES:
                    return p
            except OSError:
                continue
    return None


def call_free_gemini(prompt: str, max_tokens: int = 700, timeout: int = 25, *, l6_packets=None) -> dict[str, Any]:
    """승인된 무료 Gemini API 경로(free_llm_helper)로만 최대 2회까지 호출한다."""
    try:
        import free_llm_helper as flh
    except Exception as e:
        return {"ok": False, "status": None, "error": f"import_error:{e}", "attempts_used": 0}

    messages = [{"role": "user", "content": prompt}]
    tried: list[dict[str, Any]] = []
    for eid in ("gemini", "gemini_2"):
        if len(tried) >= MAX_AUTO_ATTEMPTS:
            break
        allow, reason, _probe = flh.circuit_allow(eid)
        if not allow:
            tried.append({"endpoint": eid, "ok": False, "status": 429, "error": reason})
            continue
        res = flh._call_endpoint(eid, messages, max_tokens=max_tokens, timeout=timeout,
                                 **(flh._l6_keys(l6_packets, eid) if l6_packets is not None else {}))
        tried.append(
            {
                "endpoint": eid,
                "ok": bool(res.get("ok")),
                "status": res.get("status"),
                "ms": res.get("ms"),
                "error": res.get("error"),
            }
        )
        if res.get("ok") and res.get("text"):
            return {
                "ok": True,
                "text": res["text"],
                "endpoint": eid,
                "status": 200,
                "ms": res.get("ms"),
                "attempts_used": len(tried),
                "tried": tried,
            }
    last = tried[-1] if tried else {"status": None, "error": "no_gemini_endpoint"}
    return {
        "ok": False,
        "text": "",
        "status": last.get("status"),
        "error": last.get("error") or "gemini_call_failed",
        "attempts_used": len(tried),
        "tried": tried,
    }


def _classify_failure(res: dict[str, Any]) -> str:
    status = res.get("status")
    err = str(res.get("error") or "").lower()
    if status == 429 or "429" in err or "circuit" in err or "quarantine" in err or "rate" in err:
        return "rate_limited"
    if "timeout" in err or "timed out" in err:
        return "timeout"
    return "error"


def notify_team_bus(
    meta: dict[str, Any], reply_path: pathlib.Path, dry_run: bool = False
) -> dict[str, Any]:
    """team_bus 로 회신 사실을 알린다. 퇴역 이름 대신 정규 이름(gemini_agent)을 쓴다."""
    msg = (
        f"[제미나이 자문 회신] {meta['ask_id']} -> {reply_path.name} "
        f"(sha={meta['content_sha256'][:10]})"
    )
    if dry_run:
        return {"ok": True, "dry_run": True, "mode": "dry_run", "summary": msg}
    if not TEAM_BUS_SCRIPT.exists():
        return {"ok": False, "error": "team_bus_not_found"}

    qid = meta.get("qid") or ""
    if qid:
        cmd = ["/usr/bin/python3", str(TEAM_BUS_SCRIPT), "reply", qid, msg, "--from", "gemini_agent"]
    else:
        cmd = [
            "/usr/bin/python3",
            str(TEAM_BUS_SCRIPT),
            "send",
            "#총괄",
            msg,
            "--from",
            "gemini_agent",
            "--kind",
            "info",
        ]
        if meta.get("ticket"):
            cmd.extend(["--ticket", str(meta["ticket"])])
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        return {
            "ok": p.returncode == 0,
            "rc": p.returncode,
            "stdout": (p.stdout or "")[:200],
            "stderr": (p.stderr or "")[:200],
        }
    except Exception as e:
        return {"ok": False, "error": f"{type(e).__name__}: {str(e)[:120]}"}


def _build_advice_prompt(meta: dict[str, Any]) -> str:
    return (
        "너는 제미나이(총괄팀 자문역)다. 아래 자문 요청에 대해 쉬운 한국어로 핵심 결론, "
        "실행 우선순위, 주의할 점을 간결하게 답하라. 비밀·개인정보를 만들지 마라.\n\n"
        f"[요청 ID] {meta['ask_id']}\n"
        f"[목표] {meta['goal']}\n\n"
        "[요청 본문]\n"
        f"{meta['bounded_text']}"
    )


def _write_reply_file(
    reply_path: pathlib.Path, meta: dict[str, Any], llm_res: dict[str, Any]
) -> str:
    body = (
        f"# REPLY {meta['ask_id']}\n\n"
        f"- ask_id: {meta['ask_id']}\n"
        f"- ask_file: {meta['file']}\n"
        f"- content_sha256: {meta['content_sha256']}\n"
        f"- lane: {meta['lane']}\n"
        f"- endpoint: {llm_res.get('endpoint', 'gemini')}\n"
        f"- replied_at: {_now()}\n\n"
        "## 자문 회신\n\n"
        f"{str(llm_res.get('text') or '').strip()}\n"
    )
    reply_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = reply_path.with_suffix(".md.tmp")
    tmp.write_text(body, encoding="utf-8")
    os.replace(tmp, reply_path)
    return _sha256_bytes(reply_path.read_bytes())


def _verify_reply_file(reply_path: pathlib.Path, ask_id: str) -> tuple[bool, str]:
    try:
        if not reply_path.is_file():
            return False, "reply_missing"
        raw = reply_path.read_bytes()
        if len(raw) < MIN_REPLY_BYTES:
            return False, "reply_too_small"
        txt = raw.decode("utf-8", errors="replace")
        if ask_id and ask_id not in txt:
            return False, "ask_id_mismatch"
        return True, "ok"
    except OSError as e:
        return False, f"os_error:{e}"


def _collect_ask_files(box_dirs: list[pathlib.Path]) -> list[pathlib.Path]:
    found: list[pathlib.Path] = []
    seen_names: set[str] = set()
    for d in box_dirs:
        if not d.exists():
            continue
        try:
            items = sorted(d.glob("ASK_*.md"), key=lambda p: p.stat().st_mtime)
        except OSError:
            continue
        for p in items:
            if not p.is_file() or p.name.endswith(".md.md") or p.name in seen_names:
                continue
            seen_names.add(p.name)
            found.append(p)
    return found


def process_asks(
    box_dirs: list[pathlib.Path] | None = None,
    state_path: pathlib.Path | None = None,
    dry_run: bool = False,
    no_llm: bool = False,
    limit: int = 1,
    force_ask: str | None = None,
    llm_fn: Callable[[str], dict[str, Any]] | None = None,
    bus_fn: Callable[[dict[str, Any], pathlib.Path, bool], dict[str, Any]] | None = None,
    no_bootstrap: bool = False,
    *, l6_by_ask=None,
) -> dict[str, Any]:
    """ASK_*.md 를 접수→실행→회신→검증까지 단일 폐루프로 처리한다."""
    if not enabled():
        return {"ok": True, "enabled": False, "skipped": "GEMINI_ADVICE_LOOP_V1=0"}

    root_box = (box_dirs[0] if box_dirs else DEFAULT_GEMINI_BOX)
    dirs = box_dirs or [DEFAULT_GEMINI_BOX, DEFAULT_GEMINI_BOX / "사내연락망_질문답변"]
    spath = state_path or DEFAULT_STATE_PATH
    state = _read_json(spath, None)
    if not isinstance(state, dict):
        state = {"schema": SCHEMA_VERSION, "requests": {}, "stats": {}}
    req_map: dict[str, dict[str, Any]] = state.setdefault("requests", {})

    asks = _collect_ask_files(dirs)
    out: dict[str, Any] = {
        "ok": True,
        "enabled": True,
        "dry_run": bool(dry_run),
        "asks_found": len(asks),
        "processed": [],
        "skipped": [],
    }

    # 첫 실행 부트스트랩: 기존 적체 ASK 를 한꺼번에 호출하지 않고 기준선으로 기록한다.
    if not req_map and not no_bootstrap and not force_ask and asks:
        for p in asks:
            try:
                raw = p.read_bytes()
            except OSError:
                continue
            meta = extract_ask_meta(p, raw)
            existing_reply = find_existing_reply(meta["stem"], dirs)
            req_map[meta["ask_id"]] = {
                "ask_id": meta["ask_id"],
                "file": meta["file"],
                "dir": meta["dir"],
                "content_sha256": meta["content_sha256"],
                "lane": meta["lane"],
                "goal": meta["goal"],
                "input_chars": meta["input_chars"],
                "status": "verified" if existing_reply else "baseline",
                "attempts": 0,
                "reply_path": str(existing_reply) if existing_reply else "",
                "updated_at": _now(),
            }
        out["bootstrapped"] = len(req_map)
        if not dry_run:
            state["stats"]["last_run_at"] = _now()
            _atomic_json(spath, state)
        return out

    call_llm = llm_fn or call_free_gemini
    call_bus = bus_fn or notify_team_bus
    executed = 0
    now_ts = time.time()

    for p in asks:
        if force_ask and p.name != force_ask and p.stem != force_ask:
            continue
        try:
            raw = p.read_bytes()
        except OSError as e:
            out.setdefault("errors", []).append(f"{p.name}: {type(e).__name__}")
            continue

        meta = extract_ask_meta(p, raw)
        aid = meta["ask_id"]
        rec = dict(req_map.get(aid) or {})

        # 1) 동일 ID / 기존 회신 중복 실행 방지
        existing_reply = find_existing_reply(meta["stem"], dirs)
        if not force_ask and (
            rec.get("status") in ("replied", "verified") or existing_reply is not None
        ):
            if existing_reply is not None and rec.get("status") not in ("replied", "verified"):
                rec.update(
                    {
                        "ask_id": aid,
                        "file": meta["file"],
                        "content_sha256": meta["content_sha256"],
                        "lane": meta["lane"],
                        "status": "verified",
                        "reply_path": str(existing_reply),
                        "updated_at": _now(),
                    }
                )
                req_map[aid] = rec
            out["skipped"].append({"ask_id": aid, "reason": "duplicate_or_already_replied"})
            continue

        if rec.get("status") == "baseline" and rec.get("content_sha256") == meta["content_sha256"] and not force_ask:
            out["skipped"].append({"ask_id": aid, "reason": "baseline"})
            continue

        # 1b) 동일 내용 해시 중복 자문 방지: 파일명만 바꿔 복사된 ASK 는
        # 기존 verified 회신을 연결하고 LLM 을 재호출하지 않는다.
        # 롤백: GEMINI_ADVICE_HASH_DEDUP_V1=0
        if (not force_ask and meta["lane"] == "free_api"
                and os.environ.get("GEMINI_ADVICE_HASH_DEDUP_V1", "1") != "0"):
            dup = next(
                (r for k, r in req_map.items()
                 if k != aid and isinstance(r, dict)
                 and r.get("content_sha256") == meta["content_sha256"]
                 and r.get("status") in ("replied", "verified")
                 and r.get("reply_path")
                 and pathlib.Path(str(r["reply_path"])).exists()),
                None)
            if dup is not None:
                rec.update({
                    "ask_id": aid, "file": meta["file"], "dir": meta["dir"],
                    "content_sha256": meta["content_sha256"],
                    "lane": meta["lane"], "goal": meta["goal"],
                    "input_chars": meta["input_chars"],
                    "status": "verified",
                    "reply_path": str(dup["reply_path"]),
                    "dedup_of": dup.get("ask_id", ""),
                    "attempts": int(rec.get("attempts") or 0),
                    "updated_at": _now(),
                })
                req_map[aid] = rec
                out["skipped"].append({"ask_id": aid, "reason": "duplicate_content_hash",
                                       "dedup_of": dup.get("ask_id", "")})
                continue

        # 2) 수동 웹 / 민감 차단 레인 분리
        if meta["lane"] != "free_api":
            rec.update(
                {
                    "ask_id": aid,
                    "file": meta["file"],
                    "dir": meta["dir"],
                    "content_sha256": meta["content_sha256"],
                    "lane": meta["lane"],
                    "lane_reason": meta["lane_reason"],
                    "goal": meta["goal"],
                    "input_chars": meta["input_chars"],
                    "status": "blocked_sensitive" if meta["lane"] == "blocked_sensitive" else "skipped_manual_web",
                    "updated_at": _now(),
                }
            )
            req_map[aid] = rec
            out["skipped"].append({"ask_id": aid, "reason": rec["status"]})
            continue

        # 3) 한도 대기 / 최대 2회 초과 자동호출 차단
        same_hash = rec.get("content_sha256") == meta["content_sha256"]
        prev_attempts = int(rec.get("attempts") or 0) if same_hash else 0
        if prev_attempts >= MAX_AUTO_ATTEMPTS and not force_ask:
            rec["status"] = "max_attempts_reached"
            rec["updated_at"] = _now()
            req_map[aid] = rec
            out["skipped"].append({"ask_id": aid, "reason": "max_attempts_reached"})
            continue
        if same_hash and float(rec.get("cooldown_until") or 0) > now_ts and not force_ask:
            out["skipped"].append({"ask_id": aid, "reason": "rate_limit_cooldown"})
            continue

        if executed >= max(1, int(limit)):
            break

        # 4) 접수(received) -> 실행(running) 상태 보존
        rec = {
            "ask_id": aid,
            "file": meta["file"],
            "dir": meta["dir"],
            "content_sha256": meta["content_sha256"],
            "lane": meta["lane"],
            "goal": meta["goal"],
            "input_chars": meta["input_chars"],
            "status": "running",
            "attempts": prev_attempts + 1,
            "received_at": rec.get("received_at") or _now(),
            "updated_at": _now(),
        }
        req_map[aid] = rec
        if not dry_run:
            _atomic_json(spath, state)

        executed += 1
        if dry_run or no_llm:
            llm_res = {
                "ok": True,
                "text": f"[DRY/NO_LLM] {meta['goal']} 에 대한 합성 자문 회신.",
                "endpoint": "dry_run" if dry_run else "no_llm",
                "status": 200,
                "attempts_used": 0,
            }
        else:
            llm_res = call_llm(_build_advice_prompt(meta), **(
                {"l6_packets": l6_by_ask.get(meta["ask_id"])}
                if llm_fn is None and type(l6_by_ask) is dict else {}))

        if not llm_res.get("ok"):
            fail_status = _classify_failure(llm_res)
            rec["status"] = fail_status
            rec["last_error"] = str(llm_res.get("error") or "")[:200]
            rec["last_http_status"] = llm_res.get("status")
            if fail_status == "rate_limited":
                rec["cooldown_until"] = int(time.time()) + RATE_LIMIT_COOLDOWN_SEC
            rec["updated_at"] = _now()
            req_map[aid] = rec
            out["processed"].append({"ask_id": aid, "status": fail_status, "error": rec["last_error"]})
            continue

        # 5) 회신(replied) -> 검증(verified) -> team_bus 알림
        reply_path = root_box / f"REPLY_{meta['stem']}.md"
        if dry_run:
            rec["status"] = "verified"
            rec["reply_path"] = str(reply_path)
            rec["bus_notified"] = False
            rec["updated_at"] = _now()
            req_map[aid] = rec
            out["processed"].append({"ask_id": aid, "status": "verified_dry", "reply_path": str(reply_path)})
            continue

        reply_sha = _write_reply_file(reply_path, meta, llm_res)
        rec["status"] = "replied"
        rec["reply_path"] = str(reply_path)
        rec["reply_sha256"] = reply_sha
        rec["replied_at"] = _now()
        rec["endpoint"] = llm_res.get("endpoint")
        req_map[aid] = rec
        _atomic_json(spath, state)

        ok_verify, verify_reason = _verify_reply_file(reply_path, aid)
        if not ok_verify:
            rec["status"] = "error"
            rec["last_error"] = f"verify_failed:{verify_reason}"
            rec["updated_at"] = _now()
            req_map[aid] = rec
            out["processed"].append({"ask_id": aid, "status": "error", "error": rec["last_error"]})
            continue

        bus_res = call_bus(meta, reply_path, dry_run)
        rec["status"] = "verified"
        rec["verified_at"] = _now()
        rec["disposition"] = "pending"
        rec["disposition_owner"] = DISPOSITION_OWNER
        rec["disposition_since"] = rec["verified_at"]
        rec["bus_notified"] = bool(bus_res.get("ok"))
        rec["bus_result"] = bus_res
        rec["updated_at"] = _now()
        req_map[aid] = rec
        out["processed"].append(
            {
                "ask_id": aid,
                "status": "verified",
                "reply_path": str(reply_path),
                "bus_notified": rec["bus_notified"],
            }
        )

    out["disposition"] = _disposition_sweep(req_map, root_box, dry_run=dry_run)

    if not dry_run:
        state["schema"] = SCHEMA_VERSION
        state["stats"]["last_run_at"] = _now()
        state["stats"]["total_requests"] = len(req_map)
        state["stats"]["verified_total"] = sum(
            1 for r in req_map.values() if r.get("status") == "verified"
        )
        _atomic_json(spath, state)

    return out
