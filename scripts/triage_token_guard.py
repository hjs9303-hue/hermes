#!/usr/bin/env python3
"""triage_token_guard.py - 외부 유입 REPLY 트리아지 토큰 상한 가드 (pure stdlib).

원칙:
- 빈 응답·중복 SHA-256 응답은 0토큰으로 즉시 차단.
- 짧은 회신(400자 미만 AND 3줄 이하)은 로컬 규칙으로 0토큰 분류.
- 긴 회신은 role-2 호출 상한·토큰 예산 내에만 허용, 초과/실패 시 로컬 폴백(10:33 실측 3콜 9.4k 절감용).
- 롤백 스위치: TRIAGE_TOKEN_GUARD_V1=0
"""

from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import re
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Optional, Set

VERSION = "1.0.0"
ENV_FLAG = "TRIAGE_TOKEN_GUARD_V1"
DEFAULT_MAX_CHARS_LOCAL = 400
DEFAULT_MAX_LINES_LOCAL = 3
DEFAULT_EST_CALL_TOKENS = 3133  # 10:33 실측 3콜 9.4k 기준 참고치

ACK_RE = re.compile(r"(?i)\b(ack|ok|received|noted|roger)\b|수신|확인했|접수|알겠")
PASS_RE = re.compile(r"(?i)\b(pass|approved|lgtm|rc\s*=\s*0)\b|통과|합격|완료|승인")
FAIL_RE = re.compile(r"(?i)\b(fail|error|blocked|hold|rc\s*=\s*1|timeout)\b|실패|오류|막힘|보류|반려")
ASK_RE = re.compile(r"\?|질문|확인\s*부탁|여쭙|어떻게|가능할까")


def _is_enabled() -> bool:
    return os.environ.get(ENV_FLAG, "1") != "0"


def _sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _local_classify(text: str) -> str:
    if FAIL_RE.search(text):
        return "FAIL_BLOCK"
    if ASK_RE.search(text):
        return "ASK_CLARIFY"
    if PASS_RE.search(text):
        return "PASS_SIGNAL"
    if ACK_RE.search(text):
        return "ACK_ONLY"
    return "SHORT_INFO"


def triage_reply(
    text: str,
    seen_hashes: Optional[Set[str]] = None,
    calls_used: int = 0,
    tokens_used: int = 0,
    max_calls: int = 10,
    max_tokens: int = 15000,
    llm_available: bool = True,
    max_chars_local: int = DEFAULT_MAX_CHARS_LOCAL,
    max_lines_local: int = DEFAULT_MAX_LINES_LOCAL,
) -> Dict[str, Any]:
    """외부 유입 REPLY를 0토큰 로컬 규칙 또는 상한 게이트로 분류."""
    if not _is_enabled():
        return {
            "action": "PASS_THROUGH",
            "category": "UNTRIAGED",
            "use_llm": True,
            "reason": "flag_off_rollback",
            "saved_calls": 0,
            "saved_est_tokens": 0,
        }

    normalized = str(text or "").strip()
    if not normalized:
        return {
            "action": "DROP_EMPTY",
            "category": "EMPTY",
            "use_llm": False,
            "reason": "empty_reply_blocked",
            "saved_calls": 1,
            "saved_est_tokens": DEFAULT_EST_CALL_TOKENS,
        }

    digest = _sha256_text(normalized)
    if seen_hashes is not None and digest in seen_hashes:
        return {
            "action": "DROP_DUPLICATE",
            "category": "DUPLICATE",
            "sha256": digest,
            "use_llm": False,
            "reason": "duplicate_reply_sha_blocked",
            "saved_calls": 1,
            "saved_est_tokens": DEFAULT_EST_CALL_TOKENS,
        }

    line_count = len([ln for ln in normalized.splitlines() if ln.strip()])
    if len(normalized) < max_chars_local and line_count <= max_lines_local:
        cat = _local_classify(normalized)
        return {
            "action": "LOCAL_TRIAGED",
            "category": cat,
            "sha256": digest,
            "char_count": len(normalized),
            "line_count": line_count,
            "use_llm": False,
            "reason": "short_reply_0token_rule",
            "saved_calls": 1,
            "saved_est_tokens": DEFAULT_EST_CALL_TOKENS,
        }

    # 긴 회신: role-2 호출 상한 및 가용성 검사
    if calls_used >= max_calls or tokens_used >= max_tokens:
        return {
            "action": "LOCAL_FALLBACK_CAP",
            "category": _local_classify(normalized),
            "sha256": digest,
            "char_count": len(normalized),
            "line_count": line_count,
            "use_llm": False,
            "reason": "role2_cap_reached",
            "saved_calls": 1,
            "saved_est_tokens": DEFAULT_EST_CALL_TOKENS,
        }

    if not llm_available:
        return {
            "action": "LOCAL_FALLBACK_ERROR",
            "category": _local_classify(normalized),
            "sha256": digest,
            "char_count": len(normalized),
            "line_count": line_count,
            "use_llm": False,
            "reason": "role2_unavailable_fallback",
            "saved_calls": 1,
            "saved_est_tokens": DEFAULT_EST_CALL_TOKENS,
        }

    return {
        "action": "ALLOW_ROLE2",
        "category": "NEEDS_LLM_TRIAGE",
        "sha256": digest,
        "char_count": len(normalized),
        "line_count": line_count,
        "use_llm": True,
        "reason": "long_reply_within_cap",
        "saved_calls": 0,
        "saved_est_tokens": 0,
    }


def record_seen_hash(ledger_path: Path, digest: str) -> None:
    ledger_path.parent.mkdir(parents=True, exist_ok=True)
    lock_path = ledger_path.with_suffix(ledger_path.suffix + ".lock")
    with lock_path.open("a+", encoding="utf-8") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            seen: Set[str] = set()
            if ledger_path.exists():
                try:
                    data = json.loads(ledger_path.read_text(encoding="utf-8"))
                    if isinstance(data, list):
                        seen = {str(x) for x in data}
                except Exception:
                    seen = set()
            seen.add(digest)
            fd, tmp = tempfile.mkstemp(dir=str(ledger_path.parent), prefix=ledger_path.name + ".", suffix=".tmp")
            try:
                with os.fdopen(fd, "w", encoding="utf-8") as tf:
                    json.dump(sorted(seen), tf, ensure_ascii=False, indent=2)
                    tf.flush()
                    os.fsync(tf.fileno())
                os.replace(tmp, ledger_path)
            except Exception:
                if os.path.exists(tmp):
                    os.unlink(tmp)
                raise
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def _selftest() -> int:
    passed = 0

    def check(cond: bool, name: str) -> None:
        nonlocal passed
        if not cond:
            raise AssertionError(f"SELFTEST_FAIL: {name}")
        passed += 1

    # 1) 빈 응답 차단
    r1 = triage_reply("   \n  ")
    check(r1["action"] == "DROP_EMPTY" and r1["use_llm"] is False, "empty_blocked")

    # 2) 중복 SHA-256 차단
    sample = "수신 확인했습니다."
    digest = _sha256_text(sample)
    r2 = triage_reply(sample, seen_hashes={digest})
    check(r2["action"] == "DROP_DUPLICATE" and r2["use_llm"] is False, "duplicate_blocked")

    # 3) 짧은 회신 (<400자, <=3줄) 0토큰 분류
    r3a = triage_reply("ACK 수신했습니다.")
    check(r3a["action"] == "LOCAL_TRIAGED" and r3a["category"] == "ACK_ONLY", "short_ack")
    r3b = triage_reply("검증 통과했습니다 rc=0")
    check(r3b["action"] == "LOCAL_TRIAGED" and r3b["category"] == "PASS_SIGNAL", "short_pass")
    r3c = triage_reply("오류로 보류합니다.")
    check(r3c["action"] == "LOCAL_TRIAGED" and r3c["category"] == "FAIL_BLOCK", "short_fail")
    r3d = triage_reply("이 부분 확인 부탁드립니다?")
    check(r3d["action"] == "LOCAL_TRIAGED" and r3d["category"] == "ASK_CLARIFY", "short_ask")

    # 4) 400자 정확 경계 (400자 이상은 긴 회신)
    long_400 = "가" * 400
    r4 = triage_reply(long_400, calls_used=0, max_calls=5)
    check(r4["action"] == "ALLOW_ROLE2" and r4["use_llm"] is True, "boundary_400_allows_llm")

    # 5) 4줄 경계 (3줄 초과 -> 긴 회신)
    four_lines = "첫줄\n둘째줄\n셋째줄\n넷째줄"
    r5 = triage_reply(four_lines, calls_used=0, max_calls=5)
    check(r5["action"] == "ALLOW_ROLE2" and r5["use_llm"] is True, "boundary_4lines_allows_llm")

    # 6) 상한 초과 시 로컬 폴백
    r6 = triage_reply(long_400, calls_used=3, max_calls=3)
    check(r6["action"] == "LOCAL_FALLBACK_CAP" and r6["use_llm"] is False, "cap_triggers_fallback")

    # 7) role-2 장애 시 로컬 폴백
    r7 = triage_reply(long_400, calls_used=0, max_calls=5, llm_available=False)
    check(r7["action"] == "LOCAL_FALLBACK_ERROR" and r7["use_llm"] is False, "llm_error_triggers_fallback")

    # 8) 원자적 seen_hashes 원장 기록
    with tempfile.TemporaryDirectory() as td:
        ledger = Path(td) / "seen.json"
        record_seen_hash(ledger, digest)
        data = json.loads(ledger.read_text(encoding="utf-8"))
        check(digest in data, "ledger_atomic_write")

    # 9) ENV=0 롤백
    prev = os.environ.get(ENV_FLAG)
    try:
        os.environ[ENV_FLAG] = "0"
        r9 = triage_reply("ACK")
        check(r9["action"] == "PASS_THROUGH" and r9["reason"] == "flag_off_rollback", "env_rollback_0")
    finally:
        if prev is None:
            os.environ.pop(ENV_FLAG, None)
        else:
            os.environ[ENV_FLAG] = prev

    print(f"TRIAGE_TOKEN_GUARD_SELFTEST_PASS count={passed} rc=0")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="외부 유입 REPLY 트리아지 토큰 상한 가드")
    ap.add_argument("--input", type=Path, help="REPLY 텍스트 파일 경로")
    ap.add_argument("--ledger", type=Path, default=None, help="중복 해시 JSON 원장 경로")
    ap.add_argument("--calls-used", type=int, default=0, help="현재 사용된 role-2 콜 수")
    ap.add_argument("--tokens-used", type=int, default=0, help="현재 사용된 토큰 수")
    ap.add_argument("--max-calls", type=int, default=10, help="최대 허용 role-2 콜 수")
    ap.add_argument("--max-tokens", type=int, default=15000, help="최대 허용 토큰 수")
    ap.add_argument("--selftest", action="store_true", help="자체 긍정/반례 시험 실행")
    args = ap.parse_args()

    if args.selftest:
        return _selftest()
    if not args.input or not args.input.exists():
        ap.error("--input must point to an existing text file")

    seen: Set[str] = set()
    if args.ledger and args.ledger.exists():
        try:
            loaded = json.loads(args.ledger.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                seen = {str(x) for x in loaded}
        except Exception:
            seen = set()

    text = args.input.read_text(encoding="utf-8")
    res = triage_reply(
        text,
        seen_hashes=seen,
        calls_used=args.calls_used,
        tokens_used=args.tokens_used,
        max_calls=args.max_calls,
        max_tokens=args.max_tokens,
    )
    if args.ledger and res.get("sha256") and res.get("action") not in {"DROP_EMPTY", "DROP_DUPLICATE"}:
        record_seen_hash(args.ledger, res["sha256"])
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
