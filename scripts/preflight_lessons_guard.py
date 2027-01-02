#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""preflight_lessons_guard.py

N100 kg.db hive_lessons 339건의 상위 반복 문제 5종을 작업 전 0토큰 점검 규칙으로 옮긴
순수 Python 함수 모음. 파일/네트워크/DB/시계에 접근하지 않는다(모든 입력은 인자 dict,
시간도 인자로 받는다). 표준 라이브러리만 사용한다.

5종 규칙
  1. check_evidence_sufficient   - 증거 부족 차단            (hive_lessons: 283, 284)
  2. check_lock_conflict         - 잠금/충돌 사전 감지       (hive_lessons: 16, 35, 36, 278, 281)
  3. check_duplicate_task        - 중복 작업 감지            (hive_lessons: 17, 337)
  4. check_backup_permission     - 백업 누락/권한 오류 감지  (hive_lessons: 18, 280, 281, 284)
  5. check_cache_token_budget    - 캐시/토큰 미측정·과다 경고 (hive_lessons: 14, 15, 16, 282, 337)

반환 형식(공통)
  {
    "ok": bool,              # block 이 하나도 없으면 True
    "clean": bool,           # block 도 warn 도 없으면 True
    "blocked": bool,
    "violations": [ {"code": str, "severity": "block"|"warn", "message": str, "lesson_ids": [int]} ],
    "codes": [str, ...],
  }
"""

from __future__ import annotations

from datetime import datetime, timedelta
import re

__all__ = [
    "check_evidence_sufficient",
    "check_lock_conflict",
    "check_duplicate_task",
    "check_backup_permission",
    "check_cache_token_budget",
    "run_preflight",
    "GUARDS",
    "DEFAULT_BACKUP_ROOT",
    "DEFAULT_STALE_MINUTES",
]

DEFAULT_BACKUP_ROOT = "/home/fred9303/.hermes/backups/ticket_bak_"
DEFAULT_STALE_MINUTES = 30

# 잠금 444 로 잠그는 코어 파일 예시(운영에서는 설정으로 넘긴다)
DEFAULT_CORE_LOCKED = ()

_EVIDENCE_KINDS_EXEC = {"실행", "로그", "동적"}
_EVIDENCE_KINDS_NON_EXEC = {"pycache", "정적참조", "문서"}

_CLAIM_TYPES_NEED_EVIDENCE = {"완료", "실측", "은퇴", "삭제"}
_CLAIM_TYPES_NEED_EXEC = {"은퇴", "삭제"}

_OPEN_STATES = {"대기", "진행중", "보류", "queued", "in_progress", "hold"}
_CLOSED_STATES = {"완료", "반려", "취소", "done", "rejected", "cancelled"}

_WRITE_MODES = {"write", "쓰기", "수정", "delete", "삭제", "move", "이동", "archive", "보관"}


def _v(code: str, severity: str, message: str, lesson_ids=()):
    return {
        "code": code,
        "severity": severity,
        "message": message,
        "lesson_ids": list(lesson_ids),
    }


def _result(violations):
    blocks = [v for v in violations if v["severity"] == "block"]
    warns = [v for v in violations if v["severity"] == "warn"]
    return {
        "ok": not blocks,
        "clean": not violations,
        "blocked": bool(blocks),
        "violations": violations,
        "codes": [v["code"] for v in violations],
        "block_codes": [v["code"] for v in blocks],
        "warn_codes": [v["code"] for v in warns],
    }


def _parse_ts(value):
    """'2027-01-02T05:18:00+09:00' / '2027-01-02 05:18' 형태를 datetime 으로."""
    if value is None or value == "":
        return None
    if isinstance(value, datetime):
        return value
    s = str(value).strip().replace("Z", "+00:00")
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S",
                "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    try:
        return datetime.fromisoformat(s)
    except ValueError:
        return None


def _same_owner_ts(a, b):
    """tz 유무가 섞여도 비교되게 naive 로 맞춘다(둘 다 LMT 오프셋이 같은 한국 시각)."""
    if a is None or b is None:
        return False
    if a.tzinfo is None and b.tzinfo is not None:
        return a > b.replace(tzinfo=None)
    if a.tzinfo is not None and b.tzinfo is None:
        return a.replace(tzinfo=None) > b
    return a > b


# ---------------------------------------------------------------------------
# 1. 증거 부족 차단
# ---------------------------------------------------------------------------
def check_evidence_sufficient(claim: dict) -> dict:
    """주장/보고에 붙은 증거가 주장 수준을 뒷받침하는지 점검한다.

    claim = {
      "claim_type": "완료"|"실측"|"은퇴"|"삭제"|"조사"|"발주"|"일반",
      "evidence": [ {"kind": "실행"|"시험"|"로그"|"동적"|"문서"|"정적참조"|"pycache"|"파일"|"화면",
                     "locator": "경로/명령/해시/URL", "rc": 0, "observed": True}, ... ],
      "what": "설명(선택)",
    }

    근거 교훈
      - 284: pycache 는 실행증거가 아니다. 정적 참조 0 만으로 은퇴 판정하지 않는다.
      - 283: 크기·미수정기간·정적참조0 만으로 은퇴/분리 금지(미연결 15 중 9 사용중).
      - 티켓 doD: "검사 명령 통과 + 증거(파일/화면) 기록".
    """
    violations = []
    claim = claim or {}
    ctype = (claim.get("claim_type") or "일반").strip()
    evidence = claim.get("evidence") or []

    def is_located(e):
        return bool(e) and isinstance(e, dict) and str(e.get("locator") or "").strip() != ""

    if ctype in _CLAIM_TYPES_NEED_EVIDENCE and not evidence:
        violations.append(_v(
            "EVIDENCE_MISSING", "block",
            f"'{ctype}' 주장에 증거가 0건이다. 실행 명령·결과(rc)·파일/화면 경로를 남겨야 한다.",
            (283, 284)))
        return _result(violations)

    if not evidence:
        return _result(violations)

    unlocated = [e for e in evidence if not is_located(e)]
    if unlocated:
        violations.append(_v(
            "EVIDENCE_UNLOCATED", "block",
            f"증거 {len(unlocated)}건에 경로·명령·해시 같은 위치(locator)가 없다. 위치 없는 증거는 증거가 아니다.",
            (284,)))

    kinds = {str((e or {}).get("kind") or "").strip() for e in evidence if isinstance(e, dict)}
    kinds.discard("")

    # 실행 증거가 아닌 것만 있는 경우
    non_exec_only = bool(evidence) and kinds.issubset(_EVIDENCE_KINDS_NON_EXEC)
    if non_exec_only and ctype in _CLAIM_TYPES_NEED_EXEC:
        violations.append(_v(
            "EVIDENCE_NONEXEC_ONLY", "block",
            f"'{ctype}' 판정 증거가 {sorted(kinds)} 뿐이다. 실행·로그·동적 호출 같은 실제 사용 증거가 필요하다(pycache 는 실행증거 아님).",
            (283, 284)))
    elif non_exec_only and ctype == "완료":
        violations.append(_v(
            "EVIDENCE_NONEXEC_ONLY", "warn",
            f"완료 증거가 {sorted(kinds)} 뿐이다. 실행 결과(rc=0)나 화면·파일 증거를 보태라.",
            (284,)))

    if all(str(e.get("kind") or "") == "pycache" for e in evidence if isinstance(e, dict)):
        if "EVIDENCE_NONEXEC_ONLY" not in [v["code"] for v in violations]:
            violations.append(_v(
                "EVIDENCE_PYCACHE_ONLY", "block",
                "pycache 는 실행증거가 아니다(일괄 컴파일로도 생긴다).",
                (284,)))

    bad_exec = [e for e in evidence
                if isinstance(e, dict) and str(e.get("kind") or "") in _EVIDENCE_KINDS_EXEC
                and isinstance(e.get("rc"), int) and e.get("rc") != 0
                and ctype in _CLAIM_TYPES_NEED_EVIDENCE]
    if bad_exec:
        violations.append(_v(
            "EVIDENCE_EXEC_FAILED", "block",
            f"실행 증거 {len(bad_exec)}건이 rc!=0 이다. 실패한 실행은 '{ctype}' 증거가 될 수 없다.",
            (284,)))

    return _result(violations)


# ---------------------------------------------------------------------------
# 2. 잠금/충돌 사전 감지
# ---------------------------------------------------------------------------
def check_lock_conflict(task: dict, leases: list, now: str,
                        core_locked_files=DEFAULT_CORE_LOCKED,
                        stale_minutes: int = DEFAULT_STALE_MINUTES) -> dict:
    """작업 대상 파일이 다른 리스/444 잠금과 겹치거나 stale lock 이 있는지 본다.

    task = {
      "id": "270102-99", "owner": "keyring_4",
      "mode": "write"|"read"|"delete"|...,
      "target_files": ["/home/.../scripts/x.py"],
      "core_lock_approved": False,          # 444 코어 파일 수정 승인 여부
    }
    leases = [ {"owner","ticket_id","files":[...],"lease_until": iso,
                "heartbeat_at": iso, "status":"active|released"} ]
    now = iso 문자열(datetime 도 허용)

    근거 교훈
      - 285/287: lease_epoch·lease_token·lease_until 이 있는 리스. lease_until 없는 리스는 감시 사각.
      - 16: stale lock 같은 사각지대를 일회성 수리로 넘기면 재발.
      - 35/36: muse/keyring lock_held 로 깨우기 실패.
      - 281: 코어 444 잠금/기준선 보호파일 수정은 사전 확인 필요.
      - 278: ready=false 차단 티켓 빈 깨우기 1,391회.
    """
    violations = []
    task = task or {}
    mode = str(task.get("mode") or "write").strip().lower()
    targets = [str(p) for p in (task.get("target_files") or [])]
    owner = str(task.get("owner") or "")
    ticket_id = str(task.get("id") or "")
    now_dt = _parse_ts(now)

    if mode in ("read", "읽기", "조회"):
        return _result(violations)

    # 444 코어 잠금
    core_hits = [t for t in targets if t in set(core_locked_files or ())]
    if core_hits and not task.get("core_lock_approved"):
        violations.append(_v(
            "LOCK_CORE_444", "block",
            f"444 로 잠근 코어/보호 파일 {len(core_hits)}건을 수정 대상으로 잡았다({core_hits[:3]}). 승인(core_lock_approved) 없이 진행 금지.",
            (281,)))

    stale_cutoff = now_dt - timedelta(minutes=stale_minutes) if now_dt else None
    target_set = set(targets)

    for lease in leases or []:
        if not isinstance(lease, dict):
            continue
        if str(lease.get("status") or "active").lower() in ("released", "done", "해제", "완료"):
            continue
        files = {str(p) for p in (lease.get("files") or [])}
        overlap = sorted(target_set & files)
        l_owner = str(lease.get("owner") or "")
        l_ticket = str(lease.get("ticket_id") or lease.get("id") or "")
        same_owner = (l_owner == owner and owner != "")
        same_ticket = (l_ticket == ticket_id and ticket_id != "")

        until = _parse_ts(lease.get("lease_until"))
        heartbeat = _parse_ts(lease.get("heartbeat_at"))
        expired = bool(until is not None and now_dt is not None and _same_owner_ts(now_dt, until))
        stale_hb = bool(heartbeat is not None and stale_cutoff is not None
                        and _same_owner_ts(stale_cutoff, heartbeat))
        no_expiry = (lease.get("lease_until") in (None, ""))

        if no_expiry and str(lease.get("status") or "active").lower() == "active":
            violations.append(_v(
                "LOCK_NO_EXPIRY", "warn",
                f"리스({l_ticket or l_owner})에 lease_until 이 없다. 만료 없는 잠금은 stale 감시 사각지대다.",
                (16, 287)))

        if not overlap:
            continue

        if same_owner or same_ticket:
            continue  # 자기 티켓 재진입은 정상

        if expired or stale_hb:
            violations.append(_v(
                "LOCK_STALE", "warn",
                f"만료/무응답 리스({l_owner}:{l_ticket})가 {overlap[:3]} 를 쥐고 있다. 회수 절차(reclaim)로 정리한 뒤 잡아라.",
                (16, 289)))
            continue

        violations.append(_v(
            "LOCK_HELD", "block",
            f"{overlap[:3]} 는 {l_owner or '다른 작업자'}(티켓 {l_ticket or '?'})가 리스를 쥐고 있다. 중복 점유 금지.",
            (35, 36, 285)))

    return _result(violations)


# ---------------------------------------------------------------------------
# 3. 중복 작업 감지
# ---------------------------------------------------------------------------
def _norm_tokens(text: str):
    s = str(text or "").lower()
    s = re.sub(r"\[[^\]]*\]", " ", s)          # [270101-379] 같은 태그 제거
    s = re.sub(r"[^0-9a-z가-힣]+", " ", s)
    return {t for t in s.split() if len(t) >= 2 or t.isdigit()}


def _jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def check_duplicate_task(task: dict, existing: list) -> dict:
    """이미 열려 있는 티켓/작업과 같은 일인지 본다.

    task = {"id","title","summary","target_files":[...],"issue_key","sig_hash",
            "kind": "ticket"|"oss_adopt"|..., "pre_checks": {"docker_ps":True,"which_or_import":True,"queue_db":True}}
    existing = [ {"id","title","summary","target_files","issue_key","sig_hash","state"} ]

    근거 교훈
      - 17: 이미 설치·실행 중인 도구(ntfy/immich/caddy/actual-budget)를 GitHub 추천으로 중복 발행.
        OSS 흡수 전 docker ps + which/importlib + queue.db 3중 확인.
      - 큐 규칙: 전 폴더 중복 ID 차단, 1목표 1티켓.
    """
    violations = []
    task = task or {}
    existing = existing or []
    tid = str(task.get("id") or "")
    title = str(task.get("title") or "")
    t_tokens = _norm_tokens(title + " " + str(task.get("summary") or ""))
    t_files = {str(p) for p in (task.get("target_files") or [])}
    t_key = str(task.get("issue_key") or "")
    t_sig = str(task.get("sig_hash") or "")

    for ex in existing:
        if not isinstance(ex, dict):
            continue
        state = str(ex.get("state") or "").strip().lower()
        if state in _CLOSED_STATES:
            continue  # 닫힌 작업은 재시도 허용

        eid = str(ex.get("id") or "")
        e_key = str(ex.get("issue_key") or "")
        e_sig = str(ex.get("sig_hash") or "")
        e_files = {str(p) for p in (ex.get("target_files") or [])}
        e_tokens = _norm_tokens(str(ex.get("title") or "") + " " + str(ex.get("summary") or ""))

        if tid and eid == tid:
            violations.append(_v(
                "DUP_ID", "block",
                f"티켓 ID {tid} 가 이미 열려 있다(상태 {state or '?'}). 새 번호를 받아라.",
                (17,)))
            continue

        if (t_key and t_key == e_key) or (t_sig and t_sig == e_sig):
            violations.append(_v(
                "DUP_SIGNATURE", "block",
                f"같은 지문의 작업이 이미 열려 있다({eid}, 상태 {state or '?'}).",
                (17,)))
            continue

        sim = _jaccard(t_tokens, e_tokens)
        same_file = bool(t_files & e_files)
        if same_file and sim >= 0.5:
            violations.append(_v(
                "DUP_TARGET_TITLE", "block",
                f"같은 대상 파일({sorted(t_files & e_files)[:2]})에 같은 목표의 작업이 열려 있다({eid}, 유사도 {sim:.2f}).",
                (17,)))
        elif sim >= 0.75 and t_files and e_files and not same_file:
            violations.append(_v(
                "DUP_TITLE", "block",
                f"제목·요약이 사실상 같은 작업이 이미 열려 있다({eid}, 유사도 {sim:.2f}).",
                (17,)))
        elif sim >= 0.75 and not t_files and not e_files:
            violations.append(_v(
                "DUP_TITLE", "block",
                f"제목·요약이 사실상 같은 작업이 이미 열려 있다({eid}, 유사도 {sim:.2f}).",
                (17,)))

    # OSS 도입은 3중 확인이 있어야 발주 가능
    if str(task.get("kind") or "") == "oss_adopt":
        pre = task.get("pre_checks") or {}
        missing = [k for k in ("docker_ps", "which_or_import", "queue_db") if not pre.get(k)]
        if missing:
            violations.append(_v(
                "DUP_OSS_PRECHECK_MISSING", "block",
                f"OSS 도입 발주 전 3중 확인 누락: {missing}. docker ps + which/importlib + queue.db 확인 후 발주.",
                (17,)))

    return _result(violations)


# ---------------------------------------------------------------------------
# 4. 백업 누락/권한 오류 감지
# ---------------------------------------------------------------------------
def check_backup_permission(task: dict, backup_root: str = DEFAULT_BACKUP_ROOT) -> dict:
    """수정·삭제·이동 전에 백업이 최신인지, 파일/백업 폴더 권한이 쓰기 가능한지 본다.

    task = {
      "id": "270102-99", "mode": "write"|"read"|"delete"|"move"|"archive",
      "targets": [ {"path","mtime": iso, "exists": True, "readable": True,
                    "owner_writable": False, "perm": "444",
                    "referenced_by": ["systemd:hermes-proxy.service"]} ],
      "backups": [ {"path","for","created_at": iso, "dir_writable": True} ],
      "references_checked": False,
    }

    근거 교훈
      - dc: 티켓 백업은 진행중 폴더가 아니라 ~/.hermes/backups/ticket_bak_<id>/ 에 둔다.
      - 280: 오프사이트 주간 주기 차이로 HOLD 3_2_1_COVERAGE rc=1.
      - 281: 보호파일(444) 수정.
      - 18: 아카이브 정리 때 systemd ExecStartPre 가 참조하는 verify 스크립트까지 옮겨 프록시 기동 실패.
    """
    violations = []
    task = task or {}
    mode = str(task.get("mode") or "write").strip().lower()
    targets = [t for t in (task.get("targets") or []) if isinstance(t, dict)]
    backups = [b for b in (task.get("backups") or []) if isinstance(b, dict)]

    if mode in ("read", "읽기", "조회"):
        return _result(violations)

    is_change = mode in _WRITE_MODES
    if not is_change:
        return _result(violations)

    for t in targets:
        path = str(t.get("path") or "")
        exists = t.get("exists", True)

        # 권한: 읽을 수 없으면 백업 불가
        if exists and t.get("readable") is False:
            violations.append(_v(
                "PERM_UNREADABLE", "block",
                f"{path} 를 읽을 수 없어 백업·검증이 불가능하다. 권한부터 확인하라.",
                (280,)))

        # 권한: 소유자 쓰기 불가(444 잠금)인데 승인 없음
        perm = str(t.get("perm") or "")
        ro_by_perm = (t.get("owner_writable") is False) or perm in ("444", "r--r--r--", "0444")
        if exists and ro_by_perm and not task.get("chmod_approved"):
            violations.append(_v(
                "PERM_READONLY", "block",
                f"{path} 가 읽기 전용(perm {perm or '444'})이다. 잠금 해제 승인(chmod_approved) 없이 수정 금지.",
                (281,)))

        if exists:
            # 백업 존재 여부
            mine = [b for b in backups if str(b.get("for") or "") == path]
            if not mine:
                violations.append(_v(
                    "BACKUP_MISSING", "block",
                    f"{path} 에 대한 백업 기록이 없다. {backup_root}<티켓>/ 아래에 먼저 백업하라.",
                    (280,)))
            else:
                b = mine[0]
                bpath = str(b.get("path") or "")
                if not bpath.startswith(backup_root):
                    violations.append(_v(
                        "BACKUP_WRONG_LOCATION", "block",
                        f"백업 {bpath or '(경로 없음)'} 가 백업 전용 폴더({backup_root}) 밖이다. 진행중 폴더에 두지 마라.",
                        (280,)))
                if b.get("dir_writable") is False:
                    violations.append(_v(
                        "PERM_BACKUP_DIR", "block",
                        f"백업 폴더에 쓸 수 없다({bpath}).",
                        (280,)))
                t_mt = _parse_ts(t.get("mtime"))
                b_ct = _parse_ts(b.get("created_at"))
                if t_mt is not None and b_ct is not None and _same_owner_ts(t_mt, b_ct):
                    violations.append(_v(
                        "BACKUP_STALE", "block",
                        f"백업({b.get('created_at')})이 원본 수정시각({t.get('mtime')})보다 오래됐다. 지금 상태를 다시 백업하라.",
                        (280,)))

        # 서비스/타이머가 참조하는 파일 이동·삭제
        refs = t.get("referenced_by") or []
        if refs and not task.get("references_checked"):
            violations.append(_v(
                "BACKUP_SERVICE_REF_UNCHECKED", "block",
                f"{path} 는 {list(refs)[:2]} 가 참조한다. 참조 경로 갱신 확인(references_checked) 없이 이동·삭제 금지.",
                (18,)))

    return _result(violations)


# ---------------------------------------------------------------------------
# 5. 캐시/토큰 미측정·과다 호출 경고
# ---------------------------------------------------------------------------
def check_cache_token_budget(task: dict, limits: dict | None = None) -> dict:
    """LLM 호출 전 토큰 측정·캐시 유효성·호출 한도를 점검한다(경고 중심).

    task = {
      "id": "270102-99",
      "llm_required": True,                  # 이 작업에 LLM 호출이 필요한가
      "zero_token_capable": False,           # 0토큰 결정적 검사로 대체 가능한가
      "measured": {"tokens_estimate": 1200, "calls": 1, "cache_hit": False,
                   "cache_age_s": 0, "cache_ttl_s": 21600, "repeat_within_ttl": 0},
      "strict": False,
    }
    limits = {"max_tokens": 8000, "max_calls": 20}

    근거 교훈
      - 337: 자동화·병렬 호출 확대 시 연산비 대비 순이익 불투명 → 호출 전 측정.
      - 14: GROQ 100req·8kTPM, FIREWORKS 720k gen 같은 한도 초과.
      - 15: 정상 시 0토큰 자동 실행, 이상일 때만 지원팀 호출.
      - 282: 캐시(관찰·캐시 6h)가 원본보다 오래되면 불일치.
    """
    violations = []
    task = task or {}
    lim = {"max_tokens": 8000, "max_calls": 20}
    if limits:
        lim.update(limits)
    strict = bool(task.get("strict"))
    sev = "block" if strict else "warn"

    llm_required = bool(task.get("llm_required"))
    measured = task.get("measured")
    m = measured if isinstance(measured, dict) else {}

    if not llm_required and not m:
        return _result(violations)  # 0토큰 작업은 그대로 통과

    if llm_required and not measured:
        violations.append(_v(
            "TOKEN_UNMEASURED", sev,
            "LLM 호출 작업인데 측정값(measured)이 없다. 호출 전에 토큰·횟수를 적어라.",
            (337,)))
        return _result(violations)

    tok = m.get("tokens_estimate")
    if llm_required and tok is None:
        violations.append(_v(
            "TOKEN_UNMEASURED", sev,
            "토큰 예상치(tokens_estimate)가 비어 있다. 0토큰 점검으로 먼저 걸러라.",
            (337,)))

    if llm_required and bool(task.get("zero_token_capable")):
        violations.append(_v(
            "ZERO_TOKEN_AVAILABLE", sev,
            "0토큰 결정적 검사로 처리 가능한 작업이다. LLM 호출 전에 0토큰 검사를 먼저 돌려라.",
            (15,)))

    if isinstance(tok, (int, float)) and tok > lim["max_tokens"]:
        violations.append(_v(
            "TOKEN_OVER_BUDGET", sev,
            f"예상 토큰 {tok} 이 한도 {lim['max_tokens']} 을 넘는다. 분할하거나 범위를 줄여라.",
            (14, 337)))

    calls = m.get("calls")
    if isinstance(calls, (int, float)) and calls > lim["max_calls"]:
        violations.append(_v(
            "CALLS_OVER_LIMIT", sev,
            f"호출 {calls}회가 한도 {lim['max_calls']} 회를 넘는다. 묶어서 부르거나 중복 호출을 줄여라.",
            (14, 337)))

    cache_hit = bool(m.get("cache_hit"))
    age = m.get("cache_age_s")
    ttl = m.get("cache_ttl_s")
    if cache_hit and isinstance(age, (int, float)) and isinstance(ttl, (int, float)) and age > ttl:
        violations.append(_v(
            "CACHE_STALE_HIT", sev,
            f"캐시 나이 {age}s 가 TTL {ttl}s 를 넘었다. 오래된 캐시를 그대로 쓰면 원본과 불일치한다.",
            (282,)))

    repeat = m.get("repeat_within_ttl")
    if (not cache_hit) and isinstance(repeat, (int, float)) and repeat >= 2:
        violations.append(_v(
            "CACHE_MISS_REPEAT", sev,
            f"TTL 안에 같은 조회를 {repeat}회 다시 했다. 캐시를 먼저 확인하라(0토큰 재사용).",
            (282, 337)))

    return _result(violations)


# ---------------------------------------------------------------------------
# 통합 진입점
# ---------------------------------------------------------------------------
def run_preflight(context: dict) -> dict:
    """작업 전 5종 점검을 한 번에 돌린다.

    context = {
      "task": {...}, "claim": {...}, "leases": [...], "existing": [...],
      "now": iso, "core_locked_files": [...], "limits": {...},
      "backup_root": "...", "stale_minutes": 30,
    }
    """
    ctx = context or {}
    task = ctx.get("task") or {}
    checks = {}

    # 증거 점검: claim 이 따로 없으면 task 자체를 주장으로 본다
    claim = ctx.get("claim")
    if claim is None and ("claim_type" in task or "evidence" in task):
        claim = task
    if claim is not None:
        checks["evidence"] = check_evidence_sufficient(claim)

    checks["lock"] = check_lock_conflict(
        task, ctx.get("leases") or [], ctx.get("now"),
        core_locked_files=ctx.get("core_locked_files", DEFAULT_CORE_LOCKED),
        stale_minutes=int(ctx.get("stale_minutes", DEFAULT_STALE_MINUTES)))

    checks["duplicate"] = check_duplicate_task(task, ctx.get("existing") or [])

    checks["backup"] = check_backup_permission(
        task, backup_root=ctx.get("backup_root", DEFAULT_BACKUP_ROOT))

    checks["cache_token"] = check_cache_token_budget(task, ctx.get("limits"))

    blocks = [c for r in checks.values() for c in r["block_codes"]]
    warns = [c for r in checks.values() for c in r["warn_codes"]]
    return {
        "ok": not blocks,
        "clean": not blocks and not warns,
        "block_count": len(blocks),
        "warn_count": len(warns),
        "blocks": blocks,
        "warns": warns,
        "checks": checks,
    }


GUARDS = {
    "evidence": check_evidence_sufficient,
    "lock": check_lock_conflict,
    "duplicate": check_duplicate_task,
    "backup": check_backup_permission,
    "cache_token": check_cache_token_budget,
}


if __name__ == "__main__":
    import json
    import sys

    if len(sys.argv) >= 2 and sys.argv[1] == "--selftest":
        # 최소 자기점검: 정상 빈 작업 하나가 통과하는지
        r = run_preflight({"task": {"id": "selftest", "mode": "read"},
                           "now": "2027-01-02T05:18:00+09:00"})
        print(json.dumps(r, ensure_ascii=False))
        sys.exit(0 if r["ok"] else 1)

    if len(sys.argv) >= 2 and sys.argv[1] == "--input":
        ctx = json.load(open(sys.argv[2], encoding="utf-8"))
        r = run_preflight(ctx)
        print(json.dumps(r, ensure_ascii=False, indent=1))
        sys.exit(0 if r["ok"] else 1)

    print(__doc__)
