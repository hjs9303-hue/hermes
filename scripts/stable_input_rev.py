#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261228 BUNDLE3 #3 — input_rev 안정 지문(휘발 표시·회수 필드 제외, 순수 stdlib).

왜 필요한가
  work_core 의 input_rev 는 티켓 머리말(표시·회수·배정·우선순위 등)을 함께 해시한다.
  그래서 클레임/회수/승인/표시 갱신만으로도 검증 직후 영수증이 stale 이 되어
  같은 티켓이 다시 검증·반납을 반복한다(24h 재선점+반송 1,023건 churn 의 바닥).
  이 모듈은 '티켓 본문(작업 내용)'과 '대상 파일 실제 sha256'만 묶어 안정 지문을 낸다.

원칙
  · 기존 input_rev 의 의미는 바꾸지 않는다(호환). 이 모듈은 stable_input_rev·files_sha256 을 따로 낸다.
  · 롤백: STABLE_INPUT_REV_V1=0 → 옛 방식(json 전체 meta) 그대로.
  · delete 0 · 새 데몬/타이머/DB 0 · 네트워크 0 · 비밀값 0.

CLI
  python3 stable_input_rev.py --selftest
  python3 stable_input_rev.py --rev --ticket <ID> --file <path> [--file <path> ...] [--json]
  python3 stable_input_rev.py --check-receipt <run_*.json>   # 읽기 전용 대조
"""
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict, Iterable, List, Tuple

FLAG = "STABLE_INPUT_REV_V1"
MAX_SHA_BYTES = 50 * 1024 * 1024  # 이보다 큰 파일은 해시하지 않고 'too_large' 로 표시

# ── 휘발 필드(티켓 머리말 한 줄 = '키: 값') ─────────────────────────────────
#  근거: 24h 실측(2026-12-27 09:22 ~ 12-28 09:22, queue.db 1,658 transition)
#  · 클레임/임대: status·claimed_by·claimed_at·lease_*·leased_by…
#  · 회수/반송: reclaim_*, return_count, reaped_from, returned_at, released_*, block_bounce_count
#  · 배정/표시: owner, assigned_*, ready, claimable, prereq, claim_block, blocked_reason, prio/priority
#  · 승인·감시 부기: approved_at, long_wait_boost, lane_promoted, no_reclaim, retry_*, pingpong_*
VOLATILE_KEYS: Tuple[str, ...] = (
    # 코덱스2 코드팩 지정 목록
    "claimed_at", "claimed_by", "assignee", "mtime", "updated_at", "last_touch",
    "display_status", "reclaim_count", "reclaim_count_v1", "reclaim_reason", "wake_count",
    # 워크코어 기존 V2 목록(같은 의미 유지)
    "status", "leased_by", "lease_until", "reclaim_asked_at", "lease_token", "completed_at", "done_at",
    "approved_at", "long_wait_boost",
    # 24h 실측으로 stale 를 만들던 큐 부기 필드(표시값만, 본문 아님)
    "lease_epoch", "assigned_at", "assigned_by", "owner", "ready", "claimable", "prereq", "claim_block",
    "claim_block_owner", "claim_block_unlock",
    "blocked_reason", "return_count", "reaped_from", "returned_at", "released_from", "released_at",
    "reclaim_evidence_kind", "reclaim_elapsed_min", "reclaim_quiet_min", "escalated_to", "escalated_at",
    "escalated_reason", "resume_after", "lane_promoted", "no_reclaim", "retry_after", "retry_after_by",
    "pingpong_strikes", "pingpong_retry_epoch", "pingpong_returned_at", "pingpong_returned_epoch",
    "pingpong_backoff_sec", "block_bounce_count", "quick_rejects", "was_prio", "prio", "priority",
    "priority_raw", "fail_reason", "start_no_record_at", "silent_since", "blocked_at", "done_started_at",
    "started_at", "duration_min", "verified_at", "verify_result", "verify_level", "recheck_after",
    "zero_candidate",
)
# 키 이름을 먼저 뽑아 집합으로 판정한다(60여 개 교대 정규식보다 40%가량 빠름 — 워크코어 핫패스)
_KEY_RE = re.compile(r"^([A-Za-z0-9_\-]+)\s*:")
_VOLATILE_SET = frozenset(k.lower() for k in VOLATILE_KEYS)
_VOL_RE = re.compile(r"^(%s)\s*:" % "|".join(re.escape(k) for k in VOLATILE_KEYS), re.I)
_LOG_LINE_RE = re.compile(r"^\s*[-*]\s*\d{4}-\d{2}-\d{2}[T ]")
_COMMENT_HEAD_RE = re.compile(r"^##\s*(댓글|로그|진행\s*기록|의견|완료)")


def flag_on(name: str = FLAG) -> bool:
    """기본 1(켬). 0/false/off/no/빈값 → 롤백."""
    return str(os.environ.get(name, "1")).strip().lower() not in ("0", "false", "off", "no", "")


def sha256_file(path) -> str:
    """파일 sha256(hex). 없으면 'missing', 읽기 실패는 'error:<형식>'."""
    ep = os.path.expanduser(str(path).strip())
    try:
        if not ep or not os.path.isfile(ep):
            return "missing"
        if os.path.getsize(ep) > MAX_SHA_BYTES:
            return "too_large"
        h = hashlib.sha256()
        with open(ep, "rb") as f:
            for chunk in iter(lambda: f.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception as exc:  # noqa: BLE001
        return "error:" + type(exc).__name__


def _norm_paths(paths: Iterable[Any]) -> List[str]:
    out: List[str] = []
    for p in paths or []:
        s = str(p or "").strip()
        if not s:
            continue
        ep = os.path.expanduser(s)
        try:
            ep = os.path.realpath(ep)
        except Exception:  # noqa: BLE001
            pass
        if ep not in out:
            out.append(ep)
    return sorted(out)


def stable_ticket_fingerprint(ticket_id: str, text: str) -> str:
    """휘발 표시 필드·로그줄·댓글/완료 절을 뺀 티켓 본문 지문(hex). 본문이 없으면 ''."""
    tid = str(ticket_id or "").strip()
    text = (text or "")[:30000]
    if not text:
        return ""
    lines = text.replace("\r\n", "\n").split("\n")
    i, stable = 0, []
    if lines and lines[0].strip() == "---":
        i = 1
        while i < len(lines) and lines[i].strip() != "---":
            ln = lines[i].strip()
            _k = _KEY_RE.match(ln)
            if not (_k and _k.group(1).lower() in _VOLATILE_SET):
                stable.append(ln)
            i += 1
        i += 1
    body = []
    for ln in lines[i:]:
        if _COMMENT_HEAD_RE.match(ln.strip()):
            break
        if _LOG_LINE_RE.match(ln):
            continue
        body.append(ln.rstrip())
    canon = "\n".join(stable) + "\n--\n" + "\n".join(body).strip()
    del tid  # ticket_id 는 input_rev 쪽에서 따로 묶는다(여기서는 본문만)
    return hashlib.sha256(canon.encode("utf-8", "ignore")).hexdigest()


# ── 261228 SLOT4: 재개 지문(옛 input_rev 규칙) 정본 ────────────────────────────────
#   fast_close_exit.py 가 work_core.resume_ticket_fingerprint 계산을 그대로 복제하고 있던 것을
#   이 한 곳(정본 모듈)으로 합쳤다(work_core.py 는 444·금지 파일이라 무수정 — 규칙만 같게 재현).
#   · 휘발 키 범위는 기존 '재개 지문' 규칙 그대로 12종(approved_at·long_wait_boost 포함 V2).
#     VOLATILE_REV_FIX_V1=0 이면 옛 10종(V1) — work_core 와 같은 스위치를 따른다.
#   · 본문 자르기(30000자)·빈 본문 해시(sha256("ticket:"+id))·로그줄/댓글 절 처리 모두 work_core 와 동일.
#   · 이 값은 stable_ticket_fingerprint(휘발 66종 제외)와 다른 '옛 input_rev' 기준이다(값 불변 유지용).
_LEGACY_VOLATILE_RE_V1 = re.compile(
    r"^(status|leased_by|claimed_by|claimed_at|lease_until|reclaim_asked_at|lease_token|updated_at|completed_at|done_at)\s*:",
    re.I,
)
_LEGACY_VOLATILE_RE_V2 = re.compile(
    r"^(status|leased_by|claimed_by|claimed_at|lease_until|reclaim_asked_at|lease_token|updated_at|completed_at|done_at|approved_at|long_wait_boost)\s*:",
    re.I,
)


def legacy_resume_ticket_fingerprint(ticket_id: str, text: str) -> str:
    """work_core.resume_ticket_fingerprint(재개 지문·옛 input_rev 규칙)과 같은 값을 낸다(hex).

    · text: 이미 읽어 온 티켓 원문(앞 30000자만 사용 — work_core _find_ticket_text 와 동일).
    · 빈 본문이면 sha256("ticket:" + ticket_id) (work_core 와 동일).
    """
    tid = str(ticket_id or "").strip()
    text = (text or "")[:30000]
    if not text:
        return hashlib.sha256(("ticket:" + tid).encode("utf-8")).hexdigest()
    vol_v2 = str(os.environ.get("VOLATILE_REV_FIX_V1", "1")).strip().lower() not in ("0", "false", "off", "no")
    vol_re = _LEGACY_VOLATILE_RE_V2 if vol_v2 else _LEGACY_VOLATILE_RE_V1
    lines = text.replace("\r\n", "\n").split("\n")
    i, stable = 0, []
    if lines and lines[0].strip() == "---":
        i = 1
        while i < len(lines) and lines[i].strip() != "---":
            ln = lines[i]
            if not vol_re.match(ln.strip()):
                stable.append(ln.strip())
            i += 1
        i += 1
    body = []
    for ln in lines[i:]:
        s = ln.strip()
        if _COMMENT_HEAD_RE.match(s):
            break
        if _LOG_LINE_RE.match(ln):
            continue
        body.append(ln.rstrip())
    canon = "\n".join(stable) + "\n--\n" + "\n".join(body).strip()
    return hashlib.sha256(canon.encode("utf-8", "ignore")).hexdigest()


def stable_input_rev(ticket_id: str, ticket_text: str, paths: Iterable[Any]) -> Dict[str, Any]:
    """work_core.compute_input_rev 와 같은 모양 + stable_input_rev·files_sha256.

    반환: {"stable_input_rev": "sha256:<hex>"|None, "files_sha256": {경로: sha},
           "input_paths": [...], "mode": "stable_no_volatile"|"legacy_full_meta", "ticket_sha256_stable": hex}
    """
    tid = str(ticket_id or "").strip()
    files = {p: sha256_file(p) for p in _norm_paths(paths)}
    if not flag_on():
        raw = json.dumps({"ticket_id": tid, "files": files, "meta": tid},
                         sort_keys=True, ensure_ascii=False).encode("utf-8")
        return {"stable_input_rev": "sha256:" + hashlib.sha256(raw).hexdigest(),
                "files_sha256": files, "input_paths": sorted(files.keys()),
                "mode": "legacy_full_meta", "ticket_sha256_stable": ""}
    ts = stable_ticket_fingerprint(tid, ticket_text)
    if not ts:
        return {"stable_input_rev": None, "files_sha256": files, "input_paths": sorted(files.keys()),
                "mode": "stable_no_volatile", "ticket_sha256_stable": ""}
    canon = json.dumps({"ticket_id": tid, "ticket_sha256": ts, "files": files},
                       sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return {"stable_input_rev": "sha256:" + hashlib.sha256(canon.encode("utf-8")).hexdigest(),
            "files_sha256": files, "input_paths": sorted(files.keys()),
            "mode": "stable_no_volatile", "ticket_sha256_stable": ts}


def compute_stable_input_rev(meta: Dict[str, Any], target_files: Iterable[Any]) -> Dict[str, Any]:
    """코덱스2 코드팩 ① 호환 API — meta(dict)에서 휘발 키를 빼고 진짜 파일 sha 만 묶는다."""
    if not flag_on():
        raw = json.dumps(meta or {}, sort_keys=True, ensure_ascii=False).encode("utf-8")
        return {"input_rev": hashlib.sha256(raw).hexdigest(), "mode": "legacy_full_meta"}
    filtered = {k: v for k, v in (meta or {}).items() if str(k) not in VOLATILE_KEYS}
    files_sha = {}
    for p in sorted((Path(os.path.expanduser(str(x))) for x in (target_files or [])), key=lambda x: str(x)):
        files_sha[str(p)] = sha256_file(p) if p.is_file() else "MISSING"
    canon = json.dumps({"meta": filtered, "files_sha256": files_sha}, sort_keys=True,
                       ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    return {"input_rev": hashlib.sha256(canon).hexdigest(), "files_sha256": files_sha,
            "mode": "stable_no_volatile"}


def _find_ticket_text(ticket_id: str) -> str:
    """큐의 진행중·대기·보류에서 티켓 본문을 찾는다(CLI 편의용, I/O 만)."""
    root = os.path.expanduser(os.environ.get("QUEUE_ROOT") or "~/.hermes/local_queue/백로그_큐")
    tid = str(ticket_id or "").strip()
    for sub in ("진행중", "대기", "보류", "대기_격리"):
        base = os.path.join(root, sub)
        if not os.path.isdir(base):
            continue
        for dp, dirs, files in os.walk(base):
            dirs[:] = [d for d in dirs if d not in ("backups", ".claim_locks", "__pycache__")]
            for fn in sorted(files):
                if not fn.endswith(".md"):
                    continue
                p = os.path.join(dp, fn)
                try:
                    with open(p, encoding="utf-8", errors="ignore") as fh:
                        text = fh.read(30000)
                except Exception:  # noqa: BLE001
                    continue
                m = re.search(r'^id:\s*"?([^"\n]+)"?', text[:3000], re.M)
                if m and m.group(1).strip() == tid:
                    return text
    return ""


def _selftest() -> int:
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        f = Path(td) / "a.py"
        f.write_text("x = 1\n", encoding="utf-8")
        body = "---\nid: \"T1\"\ntitle: demo\nstatus: \"진행중\"\nclaimed_by: \"a\"\nreclaim_count_v1: 0\npriority: 1\n---\n## 목표\n값을 1 늘린다.\n"
        r1 = stable_input_rev("T1", body, [f])
        body2 = (body.replace('status: "진행중"', 'status: "대기"')
                     .replace('claimed_by: "a"', 'claimed_by: ""')
                     .replace("reclaim_count_v1: 0", "reclaim_count_v1: 3")
                     .replace("priority: 1", "priority: P1\nblock_bounce_count: 2"))
        r2 = stable_input_rev("T1", body2, [f])
        assert r1["stable_input_rev"] and r1["stable_input_rev"] == r2["stable_input_rev"], "휘발 필드 무시 실패"
        assert r2["files_sha256"][str(Path(td).resolve() / "a.py")] == sha256_file(f)
        # 대상 파일 실제 변경 → 지문 변경
        f.write_text("x = 2\n", encoding="utf-8")
        r3 = stable_input_rev("T1", body2, [f])
        assert r3["stable_input_rev"] != r2["stable_input_rev"], "파일 변경 감지 실패"
        # 본문 실제 변경 → 지문 변경
        r4 = stable_input_rev("T1", body2.replace("값을 1 늘린다.", "값을 2 늘린다."), [f])
        assert r4["stable_input_rev"] != r3["stable_input_rev"], "본문 변경 감지 실패"
        # 파일 없음
        r5 = stable_input_rev("T1", body2, [Path(td) / "none.py"])
        assert "missing" in r5["files_sha256"].values()
        # 코드팩 ① 호환 API
        c1 = compute_stable_input_rev({"id": "T1", "claimed_at": "09:00", "reclaim_count": 0}, [f])
        c2 = compute_stable_input_rev({"id": "T1", "claimed_at": "09:15", "reclaim_count": 2}, [f])
        assert c1["input_rev"] == c2["input_rev"] and c1["mode"] == "stable_no_volatile"
    # 롤백
    os.environ[FLAG] = "0"
    try:
        r = compute_stable_input_rev({"id": "T1"}, [])
        assert r["mode"] == "legacy_full_meta"
        r2 = stable_input_rev("T1", "---\nid: T1\n---\n본문", [])
        assert r2["mode"] == "legacy_full_meta"
    finally:
        os.environ.pop(FLAG, None)
    print("SELFTEST_OK stable_input_rev")
    return 0


def _main(argv: List[str]) -> int:
    if "--selftest" in argv:
        return _selftest()
    if "--check-receipt" in argv:
        p = argv[argv.index("--check-receipt") + 1]
        with open(os.path.expanduser(p), encoding="utf-8") as fh:
            rec = json.load(fh)
        tid = str(rec.get("ticket") or "").strip()
        cur = _find_ticket_text(tid)
        got = stable_input_rev(tid, cur, rec.get("input_paths") or [])
        want_stable = rec.get("stable_input_rev")
        want_files = rec.get("files_sha256") or {}
        files_ok = all(got["files_sha256"].get(k) == v for k, v in want_files.items()) if want_files else None
        print(json.dumps({"ticket": tid, "stable_match": (got["stable_input_rev"] == want_stable) if want_stable else None,
                          "files_match": files_ok, "stable_now": got["stable_input_rev"],
                          "stable_receipt": want_stable, "files_now": got["files_sha256"],
                          "mode": got["mode"]}, ensure_ascii=False, indent=1))
        return 0
    if "--rev" in argv:
        tid = argv[argv.index("--ticket") + 1] if "--ticket" in argv else ""
        paths = [argv[i + 1] for i, a in enumerate(argv) if a == "--file"]
        text = _find_ticket_text(tid) if tid else ""
        out = stable_input_rev(tid, text, paths)
        print(json.dumps(out, ensure_ascii=False, indent=1) if "--json" in argv else out["stable_input_rev"])
        return 0
    print("Usage: stable_input_rev.py --selftest | --rev --ticket <ID> --file <path> [--json] | --check-receipt <run_*.json>")
    return 2


if __name__ == "__main__":
    raise SystemExit(_main(sys.argv[1:]))
