#!/usr/bin/env python3
"""core_lock.py — 핵심 파일 잠금 해제/재잠금을 한 절차로 (티켓 261215-62)

문제: 잠금(444) 해제는 `chmod 644` 한 줄이라 쉽고, 다시 잠그는 일은 아무도 책임지지
않는다. 그래서 해제한 채로 하루가 지난다.

해법: 해제할 때 반드시 사유와 시간(기본 30분)을 함께 기록하고, 그 시간이 지나면
누군가(5분 점검 묶음)가 자동으로 다시 잠근다. 재잠금은 백업 → 문법검사 → 기준선
해시 갱신 → chmod 444 → 검증까지 한 번에 한다.

사용:
  core_lock.py unlock <파일> --who <이름> --why "<사유>" [--minutes 30] [--force]  # 남이 쥔 파일은 거부
  core_lock.py relock <파일> [--who auto]
  core_lock.py due [--apply]        # 시간 지난 해제를 재잠금(점검 묶음이 부름)
  core_lock.py status [--json]      # 지금 열려 있는 파일과 남은 시간(비차단)
  core_lock.py is-open <파일>       # 유효한 해제 기록이 있으면 0, 없으면 1
  261227 IDEA-2 (CORE_LOCK_RW_SPLIT_V1=0 롤백) — 읽기 준비와 쓰기 점유 분리:
  core_lock.py read-prep <파일> [--who <이름>]   # 읽기 준비: 쓰기·상태 변경 없이 가용성만 본다(비차단)
  core_lock.py reserve <파일> --who <이름> --why "<사유>" [--minutes 30]  # 쓰기 점유(state_reservation)
  core_lock.py release <파일> [--who <이름>]     # 쓰기 점유 해제(점유자 본인·auto)
  core_lock.py reservations [--json]            # 현재 쓰기 점유 목록(비차단)
  core_lock.py wait-or-yield <파일> [--who <이름>] [--tries 2] [--interval 15]  # 잠금 충돌 시 최대 2회(30초) 확인 후 양보(보류/diff)
  261230-181: unlock/reserve 에 --contract-keys "k1,k2" (최대 7종) 를 주면 레코드에 기록하고 겹침 경고(차단 없음).
  core_lock.py contract-keys-selftest   # contract_keys 단위시험(임시 파일만)
  261231 CORE_LOCK_EXPECT_SHA_V1(=0 롤백): unlock/relock 에 --expect-sha <sha256>(8~64자 hex 접두 가능) 를 주면
  상태 전이(chmod) 직전에 파일 내용 SHA-256 을 원자 비교해 다르면 fail-closed 거부한다(안 주면 예전과 100% 동일).
  core_lock.py expect-sha-selftest      # --expect-sha 원자 SHA 가드 단위시험(임시 파일만)
  270101 COLLAB3(새 스위치 0 · 롤백 CORE_LOCK_TOKEN_GUARD_V1=0): 만료된 작업권 fencing 보강 —
  lease 가 만료(stale)된 옛 작업권(토큰/세대 일치 또는 소유자 이름)으로는 unlock 을 LEASE_EXPIRED 로 거부한다.
  epoch 만 있고 토큰 없는 티켓은 --epoch 제시가 필수(EPOCH_MISMATCH). 새 일꾼은 만료 파일을 그대로 가져갈 수 있다.
  core_lock.py lease-fence-selftest     # 만료 작업권 쓰기 차단 단위시험(임시 파일만)
  270101 IMPACT_HINT(롤백 CORE_LOCK_IMPACT_HINT_V1=0): unlock 반환 JSON 에 impact_hint 추가 —
  이 파일을 import/의존하는 다른 파일(kg.db hive_deps 역참조) 최대 5개·총 개수를 읽기 전용·비차단으로 보여준다.

기록: ~/.hermes/state/core_lock_log.jsonl (한 줄 = 한 사건)
기준선: ~/.hermes/protected_core_hashes.json (잠금 대상 목록 겸 해시)
"""
import argparse
import functools
import threading
import contextlib
import fcntl
import re
import shlex
import datetime
import hashlib
import json
import os
import py_compile
import shutil
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home()
LOG = Path(os.environ.get("CORE_LOCK_LOG", HOME / ".hermes/state/core_lock_log.jsonl"))
QUEUE_ROOT = Path(os.environ.get("CORE_LOCK_QUEUE_ROOT", "/home/fred9303/.hermes/local_queue/백로그_큐"))
BASELINE = HOME / ".hermes/protected_core_hashes.json"
BACKUP_DIR = HOME / ".hermes/backups/core_relock"
DEFAULT_MINUTES = 30

# ---- 261226-PREVENTIVE-3GUARDS: RTC-03 인라인 80줄+ 기준선 초과 사전 점검 ----
# policy_gate.py 의 RTC-03 과 같은 기준(policy_baseline.json rule_to_code.RTC-03.files)을
# 무거운 policy_gate import 없이 경량으로 미리 본다. 기본은 경고만(재잠금은 진행),
# 차단은 RTC03_PRECHECK_BLOCK=1 일 때만. 끄기(롤백)는 RTC03_PRECHECK_V1=0.
RTC03_MIN_LINES = 80
RTC03_PRECHECK_BASELINE = Path(os.environ.get("RTC03_PRECHECK_BASELINE", str(HOME / ".hermes/state/policy_baseline.json")))
RTC03_DASHBOARD_DIR = Path(os.environ.get("RTC03_PRECHECK_DASH_DIR", str(HOME / ".hermes/services/runtime/dashboard")))
RTC03_DASH_EXCLUDE = {"backups", "_backups", "backup_evidence", "_staging", "_modular_bak_20261220",
                      "_bak_archive", "_bak_archive_shift", ".ruff_cache", "__pycache__", ".release_locks", ".git"}
# 261230 pickle_4: 최상위 dashboard/staging/ 는 디렉터리명 일괄 제외 대신 rtc03_precheck 에서 rel.startswith("staging/")만 정밀 제외
#  (policy_gate.py POLICY_RTC03_EXCL_STAGING_V1 와 정합 - 라이브 HTML 불변). 롤백: CORE_LOCK_RTC03_EXCL_STAGING_V1=0
RTC03_BLOCK_RE = re.compile(r"<(script|style)([^>]*)>(.*?)</\1>", re.S | re.I)
LOCKED_MODE = 0o444
OPEN_MODE = 0o644

# ══════════════════ 261228 묶음G BASE-SHA-WARN: relock 시점에 unlock 당시 sha256 대조 (롤백: CORE_LOCK_BASE_SHA_WARN_V1=0) ══════════════════
#  free_llm_helper.py 덮어쓰기 사고(15:18 unlock → 15:19 relock 때 다른 사본으로 교체) 재발 방지용 경고 1줄.
#  unlock 기록에 파일 내용 sha256을 남기고, relock 때 내용이 unlock 당시와 다르면 경고만 남긴다(차단 없음).
#  기본 ON(=1): CORE_LOCK_BASE_SHA_WARN_V1=0 일 때만 끔(261228 기본 0→1 전환). 켜져도 chmod/기준선/로그 외 동작 변화 0.
BASE_SHA_WARN_FLAG = "CORE_LOCK_BASE_SHA_WARN_V1"


def base_sha_warn_enabled():
    return os.getenv(BASE_SHA_WARN_FLAG, "1").strip().lower() not in ("0", "false", "off", "no", "")


def _unlock_sha_now(p):
    """unlock 기록에 남길 파일 내용 sha256(읽기 실패는 빈 값)."""
    try:
        return sha(p)
    except Exception:
        return ""


def _unlock_size_now(p):
    """unlock 기록에 남길 파일 크기(바이트, 읽기 실패는 None) — relock 30% 급감 경고 비교용(261230)."""
    try:
        return int(os.stat(p).st_size)
    except Exception:
        return None


# ══════════════════ 261231 CORE_LOCK_EXPECT_SHA_V1: 상태 전이 직전 원자 SHA 검증 가드 (롤백: CORE_LOCK_EXPECT_SHA_V1=0) ══════════════════
#  문제: pickle_3·pickle_4 처럼 여러 작업자가 같은 파일을 거의 동시에 unlock → 수정 → relock 하면
#        늦게 연 쪽이 앞사람의 반영을 모른 채 덮어쓰는 '중복 반영 경쟁'이 생긴다.
#  해결: unlock/relock 에 선택 인자 --expect-sha <sha256>(앞 8자 이상 hex 접두 허용)를 더한다.
#        상태 전이(chmod) 직전에 파일 내용 SHA-256 을 새로 계산해 기대치와 다르면 fail-closed 로 거부한다.
#        기대치를 안 주면 기존 호출 100% 그대로(완전 하위호환 — 검사도 로그 필드도 0).
#  롤백(1초): CORE_LOCK_EXPECT_SHA_V1=0 → --expect-sha 를 줘도 검사·차단 없음(예전 동작 그대로).
EXPECT_SHA_FLAG = "CORE_LOCK_EXPECT_SHA_V1"
EXPECT_SHA_MIN_LEN = 8


def expect_sha_enabled():
    """CORE_LOCK_EXPECT_SHA_V1=0(또는 false/off/no)이면 --expect-sha 가드 비활성(롤백)."""
    return os.getenv(EXPECT_SHA_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def normalize_expect_sha(value):
    """--expect-sha 값을 소문자 hex(8~64자)로 정규화. 형식이 틀리면 빈 문자열."""
    s = str(value or "").strip().strip('"').strip("'").strip()
    if s.lower().startswith("sha256:"):
        s = s.split(":", 1)[1].strip()
    s = s.lower()
    if not (EXPECT_SHA_MIN_LEN <= len(s) <= 64) or re.fullmatch(r"[0-9a-f]+", s) is None:
        return ""
    return s


def _expect_sha_alt(path):
    return ("sha256sum %s  # 지금 SHA 확인 → 최신 값으로 --expect-sha 재시도(다른 일꾼 선반영 여부 확인)"
            % shlex.quote(str(path)))


def _expect_sha_gate(path, expect_sha, action="unlock"):
    """상태 전이 직전 원자 비교 — 파일 내용 sha256을 지금 새로 계산해 기대치와 대조한다.

    반환: None = 통과(또는 --expect-sha 미지정·롤백) · dict = fail-closed 거부 응답(상태 무변경).
    """
    if not expect_sha or not expect_sha_enabled():
        return None
    exp = normalize_expect_sha(expect_sha)
    if not exp:
        return {"ok": False, "code": "EXPECT_SHA_INVALID",
                "error": "EXPECT_SHA_INVALID: --expect-sha 는 sha256 hex 8~64자여야 해요(받은 값: %r) — 상태 변경 없이 거부" % (str(expect_sha)[:80],),
                "expect_sha": str(expect_sha)[:80], "file": _norm(path),
                "state_changed": False, "action": action}
    try:
        cur = sha(path)
    except Exception as e:
        return {"ok": False, "code": "EXPECT_SHA_READ_FAIL",
                "error": "EXPECT_SHA_READ_FAIL: 파일 SHA 를 읽지 못해 %s 를 거부했어요 (%s: %s)" % (
                    action, type(e).__name__, str(e)[:80]),
                "expected": exp, "file": _norm(path), "state_changed": False, "action": action}
    if (cur == exp) if len(exp) == 64 else cur.startswith(exp):
        return None
    return {"ok": False, "code": "EXPECT_SHA_MISMATCH",
            "error": "EXPECT_SHA_MISMATCH: 지금 파일 SHA(%s…)가 기대 SHA(%s…)와 달라 %s 상태 변경을 하지 않았어요 — 다른 일꾼이 먼저 반영했을 수 있으니 최신 내용을 다시 읽고 재기준하세요" % (
                cur[:12], exp[:12], action),
            "expected": exp, "actual": cur, "file": _norm(path),
            "state_changed": False, "action": action}


def expect_sha_selftest():
    """--expect-sha 원자 가드 단위시험 — 임시 파일만 쓰고 실제 로그·점유·기준선은 건드리지 않는다."""
    import tempfile
    global LOG, RESERVATIONS, RESERVATIONS_LOG, BASELINE, BACKUP_DIR
    res = {"ok": False, "checks": []}

    def chk(name, cond):
        res["checks"].append({"name": name, "ok": bool(cond)})
        return bool(cond)

    envs = ("CORE_LOCK_EXPECT_SHA_V1", "CORE_LOCK_WC3_HOOK_V1", "CORE_LOCK_TOKEN_GUARD_V1",
            "CORE_LOCK_NAME_WARN_V1", "CORE_LOCK_RW_SPLIT_V1")
    old_env = {k: os.environ.get(k) for k in envs}
    old = (LOG, RESERVATIONS, RESERVATIONS_LOG, BASELINE, BACKUP_DIR)
    with tempfile.TemporaryDirectory(prefix="clck_es_") as td:
        try:
            os.environ["CORE_LOCK_WC3_HOOK_V1"] = "0"
            os.environ["CORE_LOCK_TOKEN_GUARD_V1"] = "0"
            os.environ["CORE_LOCK_NAME_WARN_V1"] = "0"
            os.environ.pop("CORE_LOCK_EXPECT_SHA_V1", None)
            LOG = Path(td) / "log.jsonl"
            RESERVATIONS = Path(td) / "reservations.json"
            RESERVATIONS_LOG = Path(td) / "reservations_log.jsonl"
            BASELINE = Path(td) / "baseline.json"
            BACKUP_DIR = Path(td) / "backups"
            a = Path(td) / "a.py"
            a.write_text("x = 1\n", encoding="utf-8")
            sha1 = sha(a)

            # 1) 일치 통과 — 기대 SHA 그대로면 unlock/relock 모두 통과
            u1 = unlock(str(a), "tester", "expect-sha match", 5, expect_sha=sha1)
            chk("match_unlock_pass", u1.get("ok") is True and (os.stat(a).st_mode & 0o222) != 0)
            a.write_text("x = 2\n", encoding="utf-8")
            sha2 = sha(a)
            r1 = relock(str(a), "tester", "expect-sha match relock", expect_sha=sha2)
            chk("match_relock_pass", r1.get("ok") is True and (os.stat(a).st_mode & 0o222) == 0)
            chk("match_prefix_pass", _expect_sha_gate(a, sha2[:12], "unlock") is None)

            # 2) 불일치 거부 — fail-closed, 상태 변경(모드·로그·점유) 0
            _u_before = sum(1 for e in _events() if e.get("action") == "unlock")
            u_bad = unlock(str(a), "tester", "expect-sha mismatch", 5, expect_sha="0" * 64)
            _u_after = sum(1 for e in _events() if e.get("action") == "unlock")
            chk("mismatch_unlock_reject",
                u_bad.get("ok") is False and u_bad.get("code") == "EXPECT_SHA_MISMATCH"
                and u_bad.get("state_changed") is False and (os.stat(a).st_mode & 0o222) == 0
                and _u_after == _u_before and not (_load_reservations().get("reservations") or {}))
            u_open = unlock(str(a), "tester", "open for relock mismatch test", 5)
            chk("mismatch_unlock_open_ok", u_open.get("ok") is True)
            a.write_text("x = 3\n", encoding="utf-8")
            r_bad = relock(str(a), "tester", "expect-sha mismatch relock", expect_sha=sha2)
            chk("mismatch_relock_reject",
                r_bad.get("ok") is False and r_bad.get("code") == "EXPECT_SHA_MISMATCH"
                and (os.stat(a).st_mode & 0o222) != 0)
            r_inv = relock(str(a), "tester", "expect-sha invalid", expect_sha="not-a-sha")
            chk("invalid_expect_reject", r_inv.get("ok") is False and r_inv.get("code") == "EXPECT_SHA_INVALID")
            relock(str(a), "tester", "cleanup relock")

            # 3) 미지정 하위호환 — --expect-sha 없이 예전 그대로 동작
            u_old = unlock(str(a), "tester", "no expect sha (backcompat)", 5)
            chk("unspecified_unlock_backcompat", u_old.get("ok") is True and "expect_sha" not in u_old)
            r_old = relock(str(a), "tester", "no expect sha relock (backcompat)")
            chk("unspecified_relock_backcompat", r_old.get("ok") is True and "expect_sha" not in r_old)

            # 4) ENV=0 롤백 — 기대가 틀려도 검사 없이 예전처럼 통과
            os.environ["CORE_LOCK_EXPECT_SHA_V1"] = "0"
            u_rb = unlock(str(a), "tester", "rollback mismatch unlock", 5, expect_sha="f" * 64)
            chk("rollback_unlock_pass", u_rb.get("ok") is True)
            r_rb = relock(str(a), "tester", "rollback mismatch relock", expect_sha="f" * 64)
            chk("rollback_relock_pass", r_rb.get("ok") is True)
        finally:
            for k, v in old_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            LOG, RESERVATIONS, RESERVATIONS_LOG, BASELINE, BACKUP_DIR = old
    res["ok"] = all(c["ok"] for c in res["checks"])
    res["passed"] = sum(1 for c in res["checks"] if c["ok"])
    res["total"] = len(res["checks"])
    return res


def lease_fence_selftest():
    """270101 COLLAB3: 만료된 작업권 fencing 단위시험 — 임시 파일만 쓰고 실제 로그·점유·기준선은 건드리지 않는다."""
    import tempfile
    global QUEUE_ROOT, LOG, RESERVATIONS, RESERVATIONS_LOG, BASELINE, BACKUP_DIR
    res = {"ok": False, "checks": []}

    def chk(name, cond):
        res["checks"].append({"name": name, "ok": bool(cond)})
        return bool(cond)

    envs = ("CORE_LOCK_TOKEN_GUARD_V1", "CORE_LOCK_WC3_HOOK_V1", "CORE_LOCK_NAME_WARN_V1",
            "CORE_LOCK_RW_SPLIT_V1", "CORE_LOCK_STALE_RELEASE_V1", "CORE_LOCK_EXPECT_SHA_V1")
    old_env = {k: os.environ.get(k) for k in envs}
    old = (QUEUE_ROOT, LOG, RESERVATIONS, RESERVATIONS_LOG, BASELINE, BACKUP_DIR)
    with tempfile.TemporaryDirectory(prefix="clck_fence_") as td:
        try:
            for k in envs:
                os.environ.pop(k, None)
            os.environ["CORE_LOCK_WC3_HOOK_V1"] = "0"
            os.environ["CORE_LOCK_NAME_WARN_V1"] = "0"
            QUEUE_ROOT = Path(td) / "queue"
            LOG = Path(td) / "log.jsonl"
            RESERVATIONS = Path(td) / "reservations.json"
            RESERVATIONS_LOG = Path(td) / "reservations_log.jsonl"
            BASELINE = Path(td) / "baseline.json"
            BACKUP_DIR = Path(td) / "backups"
            f = Path(td) / "fence_target.py"
            f.write_text("x = 1\n", encoding="utf-8")
            os.chmod(f, LOCKED_MODE)
            tgt = os.path.realpath(str(f))
            tok = "gemini_auto:100:abcdef123456"
            cur = now()
            old_ts = time.time() - 7200

            def _until(mins):
                return (cur + datetime.timedelta(minutes=mins)).isoformat(timespec="seconds")

            def _write_ticket(who, luntil, token="", epoch="", mtime=None):
                tdir = QUEUE_ROOT / "진행중" / who
                tdir.mkdir(parents=True, exist_ok=True)
                t = tdir / "fence_test_ticket.md"
                lines = ["id: T-FENCE-1", "title: fence selftest", "files: " + tgt,
                         "claimed_by: " + who, "leased_by: " + who, "lease_until: " + luntil]
                if token:
                    lines.append("lease_token: " + token)
                if epoch != "":
                    lines.append("lease_epoch: " + str(epoch))
                t.write_text("\n".join(lines) + "\n", encoding="utf-8")
                if mtime is not None:
                    os.utime(t, (mtime, mtime))
                return t

            # 1) 정상 — 살아 있는 epoch·토큰 일치로 unlock 통과, relock 444 복귀
            _write_ticket("gemini_auto", _until(60), token=tok, epoch=2)
            u_ok = unlock(str(f), "gemini_auto", "fence active ok", 5, lease_token=tok, epoch=2)
            chk("active_unlock_pass", u_ok.get("ok") is True and is_write_open(f))
            r_ok = relock(str(f), "gemini_auto", "fence active ok relock")
            chk("active_relock_pass", r_ok.get("ok") is True and not is_write_open(f))
            # 토큰만 제시(하위호환) — 현재 토큰이면 epoch 미제시도 통과
            u_tok_only = unlock(str(f), "gemini_auto", "fence token only backcompat", 5, lease_token=tok)
            chk("token_only_backcompat_pass", u_tok_only.get("ok") is True)
            r_tok_only = relock(str(f), "gemini_auto", "fence token only relock")
            chk("token_only_relock_pass", r_tok_only.get("ok") is True and not is_write_open(f))

            # 2) CAS(기대 SHA) 불일치 — 상태 무변경 거관
            u_cas = unlock(str(f), "gemini_auto", "fence cas mismatch", 5, lease_token=tok, epoch=2,
                           expect_sha="0" * 64)
            chk("cas_mismatch_reject",
                u_cas.get("ok") is False and u_cas.get("code") == "EXPECT_SHA_MISMATCH"
                and u_cas.get("state_changed") is False and not is_write_open(f))

            # 3) 토큰 불일치 — 상태 무변경 거부
            u_badtok = unlock(str(f), "gemini_auto", "fence bad token", 5,
                              lease_token="gemini_auto:100:000000000000", epoch=2)
            chk("token_mismatch_reject",
                u_badtok.get("ok") is False and u_badtok.get("code") == "TOKEN_MISMATCH"
                and u_badtok.get("state_changed") is False and not is_write_open(f))
            # 4) 세대(epoch) 불일치 — 옛 epoch 제시 거부
            u_badep = unlock(str(f), "gemini_auto", "fence stale epoch", 5, lease_token=tok, epoch=1)
            chk("epoch_mismatch_reject",
                u_badep.get("ok") is False and u_badep.get("code") == "EPOCH_MISMATCH"
                and u_badep.get("state_changed") is False and not is_write_open(f))

            # 5) 만료(stale) 작업권 fencing — 옛 주인의 늦은 쓰기 거부, 새 일꾼은 가져갈 수 있음
            _write_ticket("gemini_auto", (cur - datetime.timedelta(minutes=45)).isoformat(timespec="seconds"),
                          token=tok, epoch=2, mtime=old_ts)
            u_exptok = unlock(str(f), "gemini_auto", "fence expired token", 5, lease_token=tok, epoch=2)
            chk("expired_token_reject",
                u_exptok.get("ok") is False and u_exptok.get("code") == "LEASE_EXPIRED"
                and u_exptok.get("state_changed") is False and not is_write_open(f))
            u_exp_owner = unlock(str(f), "gemini_auto", "fence expired owner no token", 5)
            chk("expired_owner_nontoken_reject",
                u_exp_owner.get("ok") is False and u_exp_owner.get("code") == "LEASE_EXPIRED"
                and not is_write_open(f))
            u_new = unlock(str(f), "pickle_4", "fence expired taken by new worker", 5)
            chk("expired_new_worker_pass", u_new.get("ok") is True and is_write_open(f))
            r_new = relock(str(f), "pickle_4", "fence expired new worker relock")
            chk("expired_new_worker_relock", r_new.get("ok") is True and not is_write_open(f))

            # 6) epoch 만 있고 토큰 없는 티켓 — epoch 제시 필수, 일치하면 통과
            _write_ticket("gemini_auto", _until(60), epoch=5)
            u_ep_miss = unlock(str(f), "gemini_auto", "fence epoch only missing", 5)
            chk("epoch_only_missing_reject",
                u_ep_miss.get("ok") is False and u_ep_miss.get("code") == "EPOCH_MISMATCH"
                and not is_write_open(f))
            u_ep_ok = unlock(str(f), "gemini_auto", "fence epoch only match", 5, epoch=5)
            chk("epoch_only_match_pass", u_ep_ok.get("ok") is True and is_write_open(f))
            r_ep_ok = relock(str(f), "gemini_auto", "fence epoch only relock")
            chk("epoch_only_relock_pass", r_ep_ok.get("ok") is True and not is_write_open(f))

            # 7) 롤백 CORE_LOCK_TOKEN_GUARD_V1=0 — 예전처럼 통과
            os.environ["CORE_LOCK_TOKEN_GUARD_V1"] = "0"
            _write_ticket("gemini_auto", (cur - datetime.timedelta(minutes=45)).isoformat(timespec="seconds"),
                          token=tok, epoch=2, mtime=old_ts)
            u_rb = unlock(str(f), "gemini_auto", "fence rollback expired", 5, lease_token=tok, epoch=2)
            chk("rollback_expired_pass", u_rb.get("ok") is True)
            r_rb = relock(str(f), "gemini_auto", "fence rollback relock")
            chk("rollback_relock_pass", r_rb.get("ok") is True and not is_write_open(f))
        finally:
            for k, v in old_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            QUEUE_ROOT, LOG, RESERVATIONS, RESERVATIONS_LOG, BASELINE, BACKUP_DIR = old
    res["ok"] = all(c["ok"] for c in res["checks"])
    res["passed"] = sum(1 for c in res["checks"] if c["ok"])
    res["total"] = len(res["checks"])
    return res


# ══════════════════ 261228 HOTFILE-LOCK: 실행 스크립트(.sh) +x 보존 (롤백: CORE_LOCK_EXEC_KEEP_V1=0) ══════════════════
#  drive_box_0token_sync.sh 처럼 cron 이 직접 실행(flock … script.sh)하는 보호 파일을 444 로 잠그면
#  실행 비트가 사라져 다음 크론 회차가 Permission denied 로 실패한다. 원래 +x(0o111)가 있던 파일이나
#  .sh/.bash 스크립트는 잠글 때 555, 열 때 755 로 모드를 유지한다. =0 이면 예전처럼 444/644 고정(롤백).
EXEC_KEEP_FLAG = "CORE_LOCK_EXEC_KEEP_V1"


def exec_keep_enabled():
    return os.getenv(EXEC_KEEP_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _mode_keep_exec(path, base_mode):
    """실행 스크립트면 base_mode 에 +x 를 보존한다(롤백 =0 이면 base_mode 그대로 = 예전 444/644)."""
    if not exec_keep_enabled():
        return base_mode
    try:
        if (os.stat(path).st_mode & 0o111) or str(path).lower().endswith((".sh", ".bash")):
            return base_mode | 0o111
    except Exception:
        pass
    if str(path).lower().endswith((".sh", ".bash")):
        return base_mode | 0o111
    return base_mode

# ══════════════════ 261230-181: 레코드 contract_keys(최대 7종 배열) 선택 기록 + 병렬 겹침 경고 ══════════════════
#  기존 JSON 레코드(unlock 로그·쓰기 점유)에 선택 필드 contract_keys 를 더한다. 값을 안 주면 레코드에 아무것도 안 붙는다(기존 호환 100%).
#  이미 열려 있는 다른 파일·다른 점유의 contract_keys 와 겹치면 contract_warn 만 남긴다(차단 없음).
#  롤백(1초): CORE_LOCK_CONTRACT_KEYS_V1=0 → 아래 동작 전부 비활성(기존 동작 그대로).
CONTRACT_KEYS_FLAG = "CORE_LOCK_CONTRACT_KEYS_V1"
CONTRACT_KEYS_MAX = 7


def contract_keys_enabled():
    return os.getenv(CONTRACT_KEYS_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def normalize_contract_keys(value):
    """contract_keys 를 최대 7종의 중복 없는 문자열 배열로. 빈 값·잘못된 값은 []."""
    if not value:
        return []
    if isinstance(value, str):
        raw = value.replace(";", ",").split(",")
    elif isinstance(value, (list, tuple, set)):
        raw = list(value)
    else:
        return []
    out = []
    for item in raw:
        k = str(item or "").strip()
        if not k or k in out:
            continue
        out.append(k)
        if len(out) >= CONTRACT_KEYS_MAX:
            break
    return out


def _contract_key_overlap(path, keys):
    """다른 파일의 살아 있는 해제 기록·쓰기 점유와 겹치는 contract_keys 를 모은다(경고 전용)."""
    mine = set(keys or [])
    if not mine:
        return []
    hits = []
    target = _norm(path)
    try:
        for f, rec in open_records().items():
            if f == target:
                continue
            other = set(normalize_contract_keys(rec.get("contract_keys")))
            if other & mine:
                hits.append({"file": f, "who": rec.get("who"), "keys": sorted(other & mine), "source": "open"})
    except Exception:
        pass
    try:
        for f, rec in (_load_reservations().get("reservations") or {}).items():
            if f == target:
                continue
            other = set(normalize_contract_keys(rec.get("contract_keys")))
            if other & mine:
                hits.append({"file": f, "who": rec.get("who"), "keys": sorted(other & mine), "source": "reservation"})
    except Exception:
        pass
    return hits


def contract_keys_selftest():
    """contract_keys 단위시험 — 임시 디렉터리만 쓰고 실제 로그·점유 상태는 건드리지 않는다."""
    import tempfile
    global LOG, RESERVATIONS, RESERVATIONS_LOG
    res = {"ok": False, "checks": []}

    def chk(name, cond):
        res["checks"].append({"name": name, "ok": bool(cond)})
        return bool(cond)

    envs = ("CORE_LOCK_CONTRACT_KEYS_V1", "CORE_LOCK_WC3_HOOK_V1", "CORE_LOCK_TOKEN_GUARD_V1")
    old_env = {k: os.environ.get(k) for k in envs}
    old = (LOG, RESERVATIONS, RESERVATIONS_LOG)
    with tempfile.TemporaryDirectory(prefix="clck_") as td:
        try:
            os.environ["CORE_LOCK_WC3_HOOK_V1"] = "0"
            os.environ["CORE_LOCK_TOKEN_GUARD_V1"] = "0"
            os.environ.pop("CORE_LOCK_CONTRACT_KEYS_V1", None)
            LOG = Path(td) / "log.jsonl"
            RESERVATIONS = Path(td) / "reservations.json"
            RESERVATIONS_LOG = Path(td) / "reservations_log.jsonl"
            a = Path(td) / "a.py"; a.write_text("x=1\n", encoding="utf-8")
            b = Path(td) / "b.py"; b.write_text("y=2\n", encoding="utf-8")
            c = Path(td) / "c.py"; c.write_text("z=3\n", encoding="utf-8")
            chk("normalize_csv", normalize_contract_keys(" read_set, write_set , read_set ") == ["read_set", "write_set"])
            chk("normalize_cap7", len(normalize_contract_keys(",".join("k%d" % i for i in range(12)))) == 7)
            chk("normalize_empty", normalize_contract_keys(None) == [] and normalize_contract_keys("") == [])
            r0 = reserve_write(str(b), "tester", "no keys")
            chk("backcompat_no_field", r0.get("ok") and "contract_keys" not in (r0.get("reservation") or {}))
            r1 = reserve_write(str(a), "tester", "keys", contract_keys="read_set,write_set")
            chk("reserve_record", r1.get("ok") and r1["reservation"].get("contract_keys") == ["read_set", "write_set"])
            r2 = reserve_write(str(c), "tester2", "overlap", contract_keys="read_set,write_set")
            chk("overlap_warn", r2.get("ok") and bool(r2.get("contract_warn")))
            u = unlock(str(a), "tester", "unlock with keys", 5, force=True, contract_keys=["read_set"])
            chk("unlock_record", u.get("ok") and u.get("contract_keys") == ["read_set"])
            evs = [e for e in _events() if e.get("action") == "unlock"]
            chk("unlock_log_field", bool(evs) and evs[-1].get("contract_keys") == ["read_set"])
            chk("unlock_overlap_warn", "contract_warn" in u)
            os.environ[CONTRACT_KEYS_FLAG] = "0"
            r3 = reserve_write(str(Path(td) / "d.py"), "tester", "rollback", contract_keys="read_set")
            chk("rollback_flag", r3.get("ok") and "contract_keys" not in (r3.get("reservation") or {}))
        finally:
            for k, v in old_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            LOG, RESERVATIONS, RESERVATIONS_LOG = old
    res["ok"] = all(c["ok"] for c in res["checks"])
    res["passed"] = sum(1 for c in res["checks"] if c["ok"])
    res["total"] = len(res["checks"])
    return res


# ══════════════════ 261230 CORE_LOCK_NAME_WARN_V1: 정규 일꾼 ID 외 이름 관측 가드 (롤백: CORE_LOCK_NAME_WARN_V1=0) ══════════════════
#  증상: core_lock_log.jsonl 최근 500건에 mega40_s1 같은 임의 슬롯 이름 49종이 섞여
#        '누가 이 파일을 고쳤나'가 흐려졌다(정규 workers_registry ID 로 추적 불가).
#  해결: unlock/reserve/relock 의 who 가 workers_registry.json 정본 ID·별칭·슬롯·역할패턴으로
#        해석되지 않으면 차단하지 않고 core_lock_log.jsonl 에 observe_only 경고 1줄(name_warn)만 남긴다.
#        시스템 이름(auto/manual/unknown/hq-checks)과 정본을 못 읽은 경우는 경고하지 않는다(오탐 0 · 차단 0).
#  기본 ON(1). 롤백(1초): CORE_LOCK_NAME_WARN_V1=0 → 경고·로그 없음(기존 동작 100% 그대로).
NAME_WARN_FLAG = "CORE_LOCK_NAME_WARN_V1"
NAME_WARN_EXEMPT = ("", "auto", "manual", "unknown", "hq-checks", "hq_checks")


def name_warn_enabled():
    return os.getenv(NAME_WARN_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _name_warn_lookup(who):
    """who 가 정규 workers_registry ID(별칭·슬롯·역할패턴 포함)로 해석되는지 → (ok: bool, resolved: str)."""
    raw = str(who or "").strip()
    try:
        _scripts = str(Path(__file__).resolve().parent)
        if _scripts not in sys.path:
            sys.path.insert(0, _scripts)
        from zr_modules import workers_registry as _wr
        wid = _wr.resolve_worker_id(raw)
        return bool(_wr.is_registered(raw)), wid
    except Exception:
        return True, raw.lower().replace("-", "_")     # 정본을 못 읽으면 경고하지 않는다(관측 전용 · 차단 금지)


def _name_warn(who, action, path="", why=""):
    """비정규 이름이면 차단 없이 observe_only 경고 1줄을 로그·결과에 남긴다. → dict | None."""
    if not name_warn_enabled():
        return None
    raw = str(who or "").strip()
    if raw.lower() in NAME_WARN_EXEMPT:
        return None
    ok, resolved = _name_warn_lookup(raw)
    if ok:
        return None
    rec = {"action": "name_warn", "observe_only": True, "rule": "CORE_LOCK_NAME_WARN_V1",
           "who": raw, "resolved": resolved, "on_action": action,
           "file": _norm(path) if path else "", "why": str(why or "")[:200], "at": ts()}
    try:
        _log(rec)
    except Exception:
        pass
    return {"observe_only": True, "rule": "CORE_LOCK_NAME_WARN_V1", "who": raw, "resolved": resolved,
            "message": "정규 workers_registry ID 가 아닌 이름 '%s' — 차단 안 함(관측 경고)" % raw}


# ══════════════════ 261227 IDEA-2: 읽기 준비(read_prep) ↔ 쓰기 점유(state_reservation) 분리 ══════════════════
#  (Lockable Resources 원리 · 롤백: CORE_LOCK_RW_SPLIT_V1=0 → 아래 가드 전부 비활성, 기존 동작 그대로)
#  - 읽기 준비/상태 조회(read_prep · status · reservations)는 비차단·읽기 전용 — 상태를 바꾸지 않는다.
#  - 쓰기 점유(state_reservation)는 state/core_lock_reservations.json 에 flock + os.replace 로 원자적 기록.
#  - unlock: 점유를 잡은 뒤에만 상태 전이(chmod/로그). 다른 일꾼의 활성 점유·활성 해제와 충돌하면 상태 무변경 거부.
#  - relock: 다른 일꾼의 활성 점유가 남아 있으면 상태 전이 거부(auto·점유자 본인 예외). 성공 시 점유 해제.
RW_SPLIT_FLAG = "CORE_LOCK_RW_SPLIT_V1"
RESERVATIONS = Path(os.environ.get("CORE_LOCK_RESERVATIONS", str(HOME / ".hermes/state/core_lock_reservations.json")))
RESERVATIONS_LOG = Path(os.environ.get("CORE_LOCK_RESERVATIONS_LOG", str(HOME / ".hermes/state/core_lock_reservations_log.jsonl")))
STATE_LOCK_TIMEOUT = 2.0


def rw_split_enabled():
    """롤백: CORE_LOCK_RW_SPLIT_V1=0(또는 false/off/no) → 분리 가드 전부 비활성(기존 동작 그대로)."""
    return os.getenv(RW_SPLIT_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


@contextlib.contextmanager
def _state_guard(timeout=STATE_LOCK_TIMEOUT):
    """예약 상태 파일의 원자적 갱신용 배타 락(flock, 비블로킹 재시도). yield got(bool)."""
    RESERVATIONS.parent.mkdir(parents=True, exist_ok=True)
    fh = open(str(RESERVATIONS) + ".lock", "a+")
    got = False
    t0 = time.monotonic()
    try:
        while True:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                got = True
                break
            except OSError:
                if time.monotonic() - t0 >= timeout:
                    break
                time.sleep(0.02)
        yield got
    finally:
        if got:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            except Exception:
                pass
        fh.close()


def _load_reservations():
    """예약 상태 읽기(비차단·읽기 전용). 쓰기는 os.replace 원자적 치환이라 부분 읽기가 생기지 않는다."""
    if RESERVATIONS.exists():
        try:
            d = json.loads(RESERVATIONS.read_text(encoding="utf-8"))
            if isinstance(d, dict) and isinstance(d.get("reservations"), dict):
                return d
        except Exception:
            pass
    return {"version": 1, "reservations": {}}


def _save_reservations(data, locked=False):
    """원자적 쓰기(tmp + os.replace). locked=False 면 내부에서 배타 락을 잡는다."""
    if not locked:
        with _state_guard() as got:
            if not got:
                return False
            return _save_reservations(data, locked=True)
    RESERVATIONS.parent.mkdir(parents=True, exist_ok=True)
    data = dict(data)
    data["version"] = 1
    data["updated_at"] = ts()
    tmp = RESERVATIONS.with_name("%s.tmp.%d" % (RESERVATIONS.name, os.getpid()))
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    os.replace(tmp, RESERVATIONS)
    return True


def _res_log(entry):
    try:
        RESERVATIONS_LOG.parent.mkdir(parents=True, exist_ok=True)
        e = dict(entry)
        e.setdefault("at", ts())
        with open(RESERVATIONS_LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(e, ensure_ascii=False) + "\n")
    except Exception:
        pass


def _active_reservation(recs, path, now_dt=None):
    rec = (recs or {}).get(path)
    if not rec:
        return None
    try:
        dl = datetime.datetime.fromisoformat(rec.get("deadline") or "")
    except Exception:
        return None
    cur = now_dt or now()
    return rec if cur < dl else None


def _live_open_other(path, who, now_dt=None):
    """같은 파일의 살아 있는 해제 기록 중 다른 일꾼(who)의 것 → 동시 쓰기 충돌."""
    rec = open_records().get(_norm(path))
    if not rec:
        return None
    try:
        dl = datetime.datetime.fromisoformat(rec.get("deadline") or "")
    except Exception:
        return None
    cur = now_dt or now()
    if cur >= dl:
        return None
    holder = str(rec.get("who") or "").strip()
    if holder and holder != str(who or "").strip():
        return rec
    return None


def read_prep(path, who="", why=""):
    """읽기 준비: 쓰기·상태 변경 없이 '지금 쓸 수 있는가'만 본다(비차단 — 항상 ok=True, blocking=False)."""
    p = Path(path)
    out = {"ok": True, "blocking": False, "mode": "read_prep", "path": _norm(p), "exists": p.exists(),
           "write_open": is_write_open(p), "who": str(who or ""), "rw_split": rw_split_enabled(),
           "reservation": None, "open_record": None, "ticket_holders": [], "would_block": False,
           "block_reason": "", "next": "proceed"}
    try:
        if p.exists():
            out["file_mode"] = oct(os.stat(p).st_mode & 0o777)
            _hs_all = file_holders(p, include_stale=True)
            out["ticket_holders"] = [h for h in _hs_all if not h.get("stale")]
            if stale_release_enabled() and os.getenv("V02_READ_PREP_LEASE","1") != "0":
                # Read model only. Write decisions remain with file_holders and unlock.
                _at = now()
                _live, _grace = [], []
                for _row in out["ticket_holders"]:
                    _end = _iso_dt_local(_row.get("lease_until"))
                    if _end is not None and _end <= _at:
                        _grace.append(dict(_row, write_guard=True, state="EXPIRED_GRACE"))
                    else:
                        _live.append(_row)
                out["ticket_holders"] = _live
                out["expired_holders"] = _grace
            _stale_hs = [h for h in _hs_all if h.get("stale")]
            if _stale_hs:
                out["stale_holders"] = _stale_hs
        rec = valid_open(p)
        if rec:
            out["open_record"] = {"who": rec.get("who"), "deadline": rec.get("deadline"), "why": rec.get("why")}
        if not out["rw_split"]:
            return out
        key = out["path"]
        rr = _active_reservation(_load_reservations().get("reservations") or {}, key)
        w = str(who or "").strip()
        other_res = bool(rr and str(rr.get("who") or "").strip() != w)
        if rr:
            out["reservation"] = {"who": rr.get("who"), "deadline": rr.get("deadline"), "why": rr.get("why")}
        other_open = _live_open_other(p, who)
        if other_res:
            out["would_block"] = True
            out["block_reason"] = "WRITE_CONFLICT"
            out["next"] = "wait_or_other_holder"
        elif other_open:
            out["would_block"] = True
            out["block_reason"] = "WRITE_OPEN_BY_OTHER"
            out["next"] = "wait_until_relock"
        elif p.exists() and not out["write_open"]:
            out["next"] = "unlock"
        return out
    except Exception as e:
        out["error"] = "%s: %s" % (type(e).__name__, str(e)[:120])
        return out


# ══════════════════ 261230 문서전용 규칙① 흡수: 잠금 충돌 시 최대 2회(30초) 확인 후 양보 ══════════════════
#  규칙(CORE_RULES_SINGLE_SOURCE §2): 잠금(core_lock) 충돌 시 최대 2회(30초)만 확인 후 즉시 보류/diff 제출하고 다음 일로 이동(반복 폴링 금지).
#  기존 read_prep() 의 would_block/block_reason 을 그대로 감싼다. 새 스위치 0 · 상태 변경/점유 획득 0.
WAIT_OR_YIELD_TRIES = 2
WAIT_OR_YIELD_INTERVAL = 15.0
WAIT_OR_YIELD_MAX_WAIT = 30.0


def wait_or_yield(path, who="", tries=WAIT_OR_YIELD_TRIES, interval=WAIT_OR_YIELD_INTERVAL, sleep_fn=time.sleep):
    """잠금 충돌 시 tries회·최대 30초만 확인하고, 여전히 막히면 양보(보류/diff 제출)한다.

    - read_prep() 결과(would_block/block_reason)를 그대로 사용한다. 상태 변경·점유 획득은 하지 않는다.
    - 기본 tries=2, interval=15 → 처음 확인 + 최대 2회 재확인(총 최대 30초 대기).
    - 반환: read_prep 결과 + attempts · waited_s · proceed(bool) · yield(bool) · action(proceed|yield).
    """
    try:
        _tries = max(0, int(tries))
    except Exception:
        _tries = WAIT_OR_YIELD_TRIES
    try:
        _interval = max(0.0, float(interval))
    except Exception:
        _interval = WAIT_OR_YIELD_INTERVAL
    # 30초 상한: tries * interval 이 30초를 넘지 않게 간격을 줄인다(호출자가 더 길게 줘도 상한 유지).
    if _tries > 0 and _interval * _tries > WAIT_OR_YIELD_MAX_WAIT:
        _interval = WAIT_OR_YIELD_MAX_WAIT / float(_tries)
    t0 = time.monotonic()
    res = read_prep(path, who=who)
    attempts = 1
    for _ in range(_tries):
        if not res.get("would_block"):
            break
        if _interval > 0:
            sleep_fn(_interval)
        res = read_prep(path, who=who)
        attempts += 1
    waited = round(time.monotonic() - t0, 3)
    out = dict(res)
    out.update({"helper": "wait_or_yield", "attempts": attempts, "waited_s": waited,
                "tries": _tries, "interval_s": round(_interval, 3)})
    if out.get("would_block"):
        out.update({"proceed": False, "yield": True, "action": "yield",
                    "next": "yield_hold_or_diff",
                    "next_step": "보류/diff 제출 후 다음 일로 이동(반복 폴링 금지)"})
    else:
        out.update({"proceed": True, "yield": False, "action": "proceed",
                    "next_step": "진행: unlock/reserve → 수정 → relock"})
    return out


_session = threading.local()


def _strict_write(fn):
    @functools.wraps(fn)
    def call(*args, **kwargs):
        if (os.getenv("ASTRA_CROSS_PICKLE") == "1" and os.getenv("ENV") != "0"
                and not getattr(_session, "check", None)):
            return {"ok": False, "error": "use apply_once"}
        return fn(*args, **kwargs)
    return call


def apply_once(path, image, *, req_id, base, who, lease_token, epoch, official_commit):
    """image는 승인된 단일 대상의 최종 bytes. 실패 시 예외 또는 ok=False."""
    import tempfile
    import cloud_envelope_receipt as receipts
    p = Path(path).resolve(strict=True)
    if (not receipts.consensus_on() or not rw_split_enabled() or not expect_sha_enabled()
            or not isinstance(image, bytes) or not re.fullmatch(r"pickle_[1-9][0-9]*", who)
            or not lease_token or not str(epoch).isdigit() or int(epoch) < 1
            or getattr(_session, "check", None)):
        raise ValueError("invalid session")
    if p.suffix == ".py":
        compile(image, str(p), "exec")
    post = hashlib.sha256(image).hexdigest()
    meta = dict(req_id=req_id, base=base, target=str(p), payload_sha=post, who=who,
                generation=str(epoch), official_commit=official_commit)

    def owner():
        proof, = _holder_lease_proofs(p)
        until = _iso_dt_local(proof["lease_until"])
        if (proof["claimed_by"] != who or proof["leased_by"] not in ("", who)
                or proof["lease_token"] != lease_token or proof["lease_epoch"] != str(epoch)
                or not until or until <= now()):
            raise ValueError("lease drift")

    def check(resume):
        owner()
        if (p.stat().st_nlink != 1 or sha(p) not in ((base, post) if resume else (base,))
                or is_write_open(p) or (not resume and _norm(p) in open_records())
                or _relock_conflict(p, who)):
            raise ValueError("target conflict")

    def install():
        _session.check = owner
        try:
            current = sha(p)
            if current not in (base, post):
                raise ValueError("target drift")
            if current == base:
                with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as tmp:
                    tmp.write(image)
                    os.fchmod(tmp.fileno(), _mode_keep_exec(p, LOCKED_MODE))
                    os.fsync(tmp.fileno())
                try:
                    result = unlock(p, who, req_id, DEFAULT_MINUTES, lease_token=lease_token,
                                    epoch=epoch, expect_sha=base)
                    if not result["ok"]:
                        raise ValueError(result)
                    with os.fdopen(os.open(p, os.O_RDONLY | os.O_NOFOLLOW), "rb") as f:
                        if sha(tmp.name) != post:
                            raise ValueError("image drift")
                        owner()
                        rr = _active_reservation(_load_reservations()["reservations"], _norm(p))
                        st = os.fstat(f.fileno())
                        if (hashlib.sha256(f.read()).hexdigest() != base
                                or rr != result["state_reservation"] or st.st_mode & 0o222
                                or st.st_nlink != 1 or not os.path.samestat(st, os.lstat(p))):
                            raise ValueError("reservation or inode drift")
                        os.replace(tmp.name, p)
                finally:
                    Path(tmp.name).unlink(missing_ok=True)
            directory = os.open(p.parent, os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
            owner()
            result = relock(p, who, req_id, expect_sha=post)
            if not result["ok"] or sha(p) != post or is_write_open(p):
                raise ValueError(result)
        finally:
            del _session.check

    return receipts.patch_once(meta, check, install)


@_strict_write
def reserve_write(path, who, why, minutes=DEFAULT_MINUTES, contract_keys=None, warn_name=True):
    """쓰기 점유(state_reservation) 획득. 다른 일꾼의 활성 점유·활성 해제와 충돌하면 상태 무변경으로 거부."""
    if not rw_split_enabled():
        return {"ok": True, "skipped": True, "reason": "CORE_LOCK_RW_SPLIT_V1=0", "reservation": None}
    p = Path(path)
    key = _norm(p)
    w = str(who or "").strip() or "unknown"
    _nw = _name_warn(w, "reserve", p, why) if warn_name else None
    if not str(why or "").strip():
        return {"ok": False, "error": "사유(--why)가 비어 있음 — 점유는 사유 없이 기록되지 않습니다",
                "state_changed": False, "path": key}
    with _state_guard() as got:
        if not got:
            return {"ok": False, "error": "STATE_LOCK_TIMEOUT — 점유 상태 잠금 실패(상태 무변경)",
                    "state_changed": False, "path": key}
        data = _load_reservations()
        recs = data.setdefault("reservations", {})
        cur = now()
        for k in list(recs.keys()):
            if not _active_reservation(recs, k, cur):
                recs.pop(k, None)
        rr = recs.get(key)
        if rr and str(rr.get("who") or "").strip() != w:
            return {"ok": False, "error": "WRITE_CONFLICT: 다른 일꾼이 쓰기 점유 중 — 상태 전이 금지",
                    "conflict": True, "holder": rr.get("who"), "deadline": rr.get("deadline"),
                    "why": rr.get("why"), "state_changed": False, "path": key}
        other_open = _live_open_other(p, w, cur)
        if other_open and str(other_open.get("who") or "").strip() not in ("", w):
            return {"ok": False, "error": "WRITE_CONFLICT: 다른 일꾼이 해제 중(쓰기 연 상태) — 상태 전이 금지",
                    "conflict": True, "holder": other_open.get("who"), "deadline": other_open.get("deadline"),
                    "state_changed": False, "path": key}
        deadline = (cur + datetime.timedelta(minutes=int(minutes))).isoformat(timespec="seconds")
        rec = {"who": w, "why": str(why).strip(), "acquired_at": cur.isoformat(timespec="seconds"),
               "deadline": deadline, "minutes": int(minutes), "kind": "write"}
        _ck = normalize_contract_keys(contract_keys) if contract_keys_enabled() else []
        if _ck:
            rec["contract_keys"] = _ck
        recs[key] = rec
        if not _save_reservations(data, locked=True):
            return {"ok": False, "error": "STATE_SAVE_FAILED — 상태 무변경", "state_changed": False, "path": key}
        _res_log({"action": "reserve", "file": key, "who": w, "why": rec["why"], "deadline": deadline})
        _out = {"ok": True, "path": key, "reservation": rec, "state_changed": True, "conflict": False}
        if _ck:
            _cw = _contract_key_overlap(p, _ck)
            if _cw:
                _out["contract_warn"] = _cw
        if _nw:
            _out["name_warn"] = _nw
        return _out


@_strict_write
def release_reservation(path, who="", why=""):
    """쓰기 점유 해제(점유자 본인 또는 auto). 다른 일꾼의 점유는 풀 수 없다."""
    if not rw_split_enabled():
        return {"ok": True, "skipped": True, "reason": "CORE_LOCK_RW_SPLIT_V1=0"}
    key = _norm(path)
    w = str(who or "").strip()
    with _state_guard() as got:
        if not got:
            return {"ok": False, "error": "STATE_LOCK_TIMEOUT", "state_changed": False, "path": key}
        data = _load_reservations()
        recs = data.setdefault("reservations", {})
        rr = recs.get(key)
        if not rr:
            return {"ok": True, "released": False, "reason": "no_reservation", "path": key, "state_changed": False}
        holder = str(rr.get("who") or "").strip()
        if w not in ("", "auto") and holder != w:
            return {"ok": False, "error": "WRITE_CONFLICT: 다른 일꾼의 점유는 풀 수 없음", "holder": holder,
                    "state_changed": False, "path": key}
        recs.pop(key, None)
        _save_reservations(data, locked=True)
        _res_log({"action": "release", "file": key, "who": w or "auto", "holder": holder, "why": str(why or "")[:120]})
        return {"ok": True, "released": True, "path": key, "holder": holder, "state_changed": True}


def list_reservations():
    recs = (_load_reservations().get("reservations") or {}) if rw_split_enabled() else {}
    cur = now()
    rows = []
    for f, r in recs.items():
        left = None
        try:
            left = round((datetime.datetime.fromisoformat(r["deadline"]) - cur).total_seconds() / 60, 1)
        except Exception:
            pass
        if left is not None and left <= 0:
            continue
        rows.append({"file": f, "who": r.get("who"), "why": r.get("why"), "deadline": r.get("deadline"), "minutes_left": left})
    return {"ok": True, "enabled": rw_split_enabled(), "count": len(rows), "reservations": rows}


def _relock_conflict(path, who):
    """relock 상태 전이 차단 검사 — 다른 일꾼의 활성 쓰기 점유가 남아 있으면 거부(auto 예외)."""
    if not rw_split_enabled():
        return None
    key = _norm(path)
    w = str(who or "").strip()
    rr = _active_reservation(_load_reservations().get("reservations") or {}, key)
    if not rr:
        return None
    holder = str(rr.get("who") or "").strip()
    if w != "auto" and holder and holder != w:
        return {"error": "WRITE_CONFLICT: 다른 일꾼(%s)의 활성 쓰기 점유 — 재잠금(상태 전이) 금지" % holder,
                "holder": holder, "deadline": rr.get("deadline"), "path": key}
    return None


def _safe_hint_enabled():
    """GATE_SAFE_HINT_V1=0(또는 false/off/no)이면 대체 명령 안내를 끈다(기존 출력 그대로 롤백)."""
    return os.getenv("GATE_SAFE_HINT_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _with_safe_alt(res, alt):
    """차단 응답에 안전한 대체 명령 1줄(safe_alt)을 붙인다. 기존 필드·문구는 그대로 둔다."""
    if _safe_hint_enabled() and isinstance(res, dict) and not res.get("ok") and alt:
        res["safe_alt"] = alt
    return res


def now():
    return datetime.datetime.now().astimezone()


def ts():
    return now().isoformat(timespec="seconds")


def _log(entry):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    entry = dict(entry)
    entry.setdefault("at", ts())
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")


def _events():
    if not LOG.exists():
        return []
    out = []
    for line in LOG.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            out.append(json.loads(line))
        except Exception:
            continue
    return out


def baseline():
    if not BASELINE.exists():
        return {}
    try:
        return json.loads(BASELINE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _realpath_v1_enabled():
    """CORE_LOCK_REALPATH_V1=0 이면 예전 경로 비교(별칭 미해석) 그대로(롤백)."""
    return os.getenv("CORE_LOCK_REALPATH_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _realpath(p):
    """261227-04: os.path.realpath 로 심볼릭 링크·상대경로 별칭을 실제 파일 경로 하나로 정규화."""
    raw = str(p).strip().strip('"').strip("'")
    try:
        return os.path.realpath(os.path.expanduser(raw))
    except Exception:
        return raw


def _norm(p):
    """기준선은 절대경로 문자열로 들고 있다. 같은 파일인지 절대경로로 맞춘다."""
    try:
        if _realpath_v1_enabled():
            return _realpath(p)
        return str(Path(p).resolve())
    except Exception:
        return str(p)


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def is_write_open(path):
    try:
        return bool(os.stat(path).st_mode & 0o222)
    except Exception:
        return False


def open_records():
    """파일별로 지금 살아 있는 해제 기록(가장 최근 unlock, 그 뒤 relock 없음)."""
    live = {}
    for ev in _events():
        f = ev.get("file")
        if not f:
            continue
        if ev.get("action") == "unlock":
            live[f] = ev
        elif ev.get("action") == "relock":
            live.pop(f, None)
    return live


def valid_open(path):
    """사유 기록이 있고 아직 시간 안이면 그 기록을 돌려준다. 아니면 None."""
    rec = open_records().get(_norm(path))
    if not rec:
        return None
    try:
        dl = datetime.datetime.fromisoformat(rec["deadline"])
    except Exception:
        return None
    return rec if now() < dl else None



def _same_file(candidate, target):
    """files 표기(맨이름·상대경로·절대경로·~)가 같은 파일인지 본다 (261220-1111).
    261227-04 CORE_LOCK_REALPATH_V1=1: os.path.realpath 로 정규화해 심볼릭 링크·상대경로 별칭도
    같은 물리 파일로 본다(별칭으로 잠금 우회·이중 작업 차단). 0 이면 예전 비교 그대로(롤백)."""
    cand = str(candidate).strip().strip('"').strip("'")
    if not cand:
        return False
    tgt = Path(target)
    if not _realpath_v1_enabled():
        if "/" not in cand:
            return cand == tgt.name
        cp = Path(cand).expanduser()
        if cp.is_absolute():
            return _norm(cp) == _norm(tgt)
        # scripts/x.py 같은 상대 표기는 절대경로 끝부분과 맞으면 같은 파일로 본다.
        return str(tgt).endswith("/" + cand.lstrip("./"))
    tgt_real = _realpath(tgt)
    if "/" not in cand:
        # 맨이름은 실제 파일 이름(심볼릭 링크면 링크가 가리키는 실제 이름)과도 비교한다.
        return cand == os.path.basename(tgt_real) or cand == tgt.name
    cp = os.path.expanduser(cand)
    if os.path.isabs(cp):
        return _realpath(cp) == tgt_real
    # 상대 표기: 현재 폴더·~/.hermes·~/.hermes/scripts 기준 realpath 로 먼저 대조하고,
    # 그래도 없으면 실제 경로 끝부분으로 대조한다(scripts/x.py · zr_modules/x.py 등).
    try:
        _cwd = os.getcwd()
    except Exception:
        _cwd = ""
    bases = (_cwd, str(HOME / ".hermes"), str(HOME / ".hermes" / "scripts"), str(tgt.parent))
    for base in bases:
        try:
            if _realpath(os.path.join(base, cp)) == tgt_real:
                return True
        except Exception:
            continue
    rel = cand[2:] if cand.startswith("./") else cand
    return tgt_real.endswith("/" + rel)

def _flat_scan_v1_enabled():
    """CORE_LOCK_FLAT_V1=0 이면 예전처럼 진행중/*/*.md(하위폴더)만 본다(롤백)."""
    return os.getenv("CORE_LOCK_FLAT_V1", "1").strip().lower() not in ("0", "false", "off", "no")


# ══════════════════ 261228 STRUCT_WASTE_FIX 슬롯3: 검증 게이트 파일의 배타 잠금 분리 ══════════════════
# 현상: 실제 고치는 파일은 invest.html 인데 티켓 files: 에 검증/실행 전용 스크립트
#       (ui_dynamic_gate.py · policy_gate.py · app_deep_qa.py …)가 함께 적혀 있어서,
#       file_holders() 가 그 스크립트를 '배타 수정 잠금'으로 쥐고 다른 슬롯을 FILE_HELD 로 막았다.
# 해결: 티켓에 target_file/target 이 따로 있으면 그 게이트 스크립트는 잠금 목록에서 뺀다.
#       단, 티켓 target 자체가 게이트 파일이면(게이트를 고치는 티켓) 예전처럼 정상 잠금한다.
# 롤백: LOCK_EXCLUDE_VERIFY_GATES_V1=0 (1초, 기존 동작 100% 그대로)
READONLY_VERIFY_GATES = frozenset({
    "ui_dynamic_gate.py", "pre_deploy_ui_gate.py", "policy_gate.py", "run_all_gates.py",
    "app_deep_qa.py", "done_exit_hard_gate.py", "patch_verify_" + "gate.py",
    "ui_smoke_390.py", "compound_bypass_audit.py", "zero_shift_qa.py",
})
VERIFY_GATE_EXCLUDE_FLAG = "LOCK_EXCLUDE_VERIFY_GATES_V1"


def verify_gate_exclude_enabled():
    """롤백: LOCK_EXCLUDE_VERIFY_GATES_V1=0 → 검증 게이트 제외 없음(기존 동작)."""
    return os.getenv(VERIFY_GATE_EXCLUDE_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def is_verify_gate_name(token):
    """이 표기가 읽기/실행 전용 검증 게이트 스크립트인가(맨이름 기준)."""
    s = str(token or "").strip().strip('"').strip("'").replace("\\", "/")
    if not s:
        return False
    return s.rsplit("/", 1)[-1].lower() in READONLY_VERIFY_GATES


def _declared_targets(meta):
    """티켓이 '고칠 대상'으로 선언한 target_file/target 표기 목록."""
    out = []
    for key in ("target_file", "target"):
        raw = str((meta or {}).get(key) or "")
        for x in raw.replace(";", ",").replace("|", ",").split(","):
            x = x.strip().strip('"').strip("'")
            if x:
                out.append(x)
    return out


def strip_verify_gate_locks(names, meta):
    """잠금 목록에서 검증 게이트를 뺀다(티켓 target 이 그 게이트면 유지).

    - target_file/target 이 비어 있으면(대상 미기재) 게이트가 실제 대상일 수 있으므로 그대로 둔다.
    - target 이 게이트 파일이면 그 게이트 하나는 정상 잠금한다(다른 게이트는 여전히 제외).
    """
    names = list(names or [])
    if not verify_gate_exclude_enabled():
        return names
    tgts = _declared_targets(meta)
    if not tgts:
        return names
    keep_gates = {t.replace("\\", "/").rsplit("/", 1)[-1].lower() for t in tgts if is_verify_gate_name(t)}
    out = []
    for n in names:
        if is_verify_gate_name(n):
            base = str(n).strip().strip('"').strip("'").replace("\\", "/").rsplit("/", 1)[-1].lower()
            if base in keep_gates:
                out.append(n)
            continue
        out.append(n)
    return out


# ══════════════════ 261228 체감K STALE-RELEASE: 만료 lease + 무응답( reclaim_asked / 만료 후 N분 무활동 ) 죽은 문고리 자동 해제 ══════════════════
#  배경: lease_until 이 이미 만료됐고 reclaim_asked_at 이 붙은(또는 만료 후 N분 넘게 무활동인) 죽은 티켓이
#        진행중/ 에 남아 file_holders() 가 계속 FILE_HELD 로 막아 급한 수리를 못 하게 했다(261227-460 -> timer_hub_core038.py).
#  규칙: (1) lease_until 이 미래(살아있는 lease)면 절대 해제 금지.
#        (2) lease_until 이 없거나 못 읽으면 해제 금지(보수적).
#        (3) lease 만료 + 티켓 mtime 이 N분(기본 15)보다 오래 무활동 이고,
#            [reclaim_asked_at 이 ask 유예(기본 10분) 지났거나 lease 만료 후 N분 초과] 일 때만 stale.
#        stale 보유자는 file_holders() 기본 반환에서 빠지고(다른 소비자 free_preflight·work_core 도 자동 일관),
#        unlock() 은 stale_holder 경고를 결과·로그에 남긴다.
#  롤백: CORE_LOCK_STALE_RELEASE_V1=0 (기존 동작 100% 그대로)
STALE_RELEASE_FLAG = "CORE_LOCK_STALE_RELEASE_V1"
STALE_GRACE_ENV = "CORE_LOCK_STALE_GRACE_MIN"
STALE_ASK_GRACE_ENV = "CORE_LOCK_STALE_ASK_GRACE_MIN"


def stale_release_enabled():
    return os.getenv(STALE_RELEASE_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _stale_minutes(env_name, default_min):
    try:
        v = float(os.getenv(env_name, str(default_min)))
        return v if v >= 0 else float(default_min)
    except Exception:
        return float(default_min)


def _iso_dt_local(raw):
    try:
        s = str(raw or "").strip().strip('"').strip("'")
        if not s:
            return None
        d = datetime.datetime.fromisoformat(s)
        return d if d.tzinfo else d.replace(tzinfo=now().tzinfo)
    except Exception:
        return None


def _stale_holder_state(meta, fpath, cur=None):
    """진행중 티켓이 죽은 문고리인지 판정 -> (stale: bool, reason: str). 살아있는 lease·최근 활동은 절대 stale 아님."""
    if not stale_release_enabled():
        return False, ""
    cur = cur or now()
    lease = _iso_dt_local(meta.get("lease_until"))
    if lease is None or cur < lease:
        return False, ""        # lease 없음/못 읽음 또는 살아있는 lease -> 절대 해제 금지
    grace = datetime.timedelta(minutes=_stale_minutes(STALE_GRACE_ENV, 15))
    ask_grace = datetime.timedelta(minutes=_stale_minutes(STALE_ASK_GRACE_ENV, 10))
    try:
        mtime = datetime.datetime.fromtimestamp(os.path.getmtime(str(fpath)), tz=cur.tzinfo)
    except Exception:
        return False, ""        # mtime 확인 불가 -> 보수적으로 해제 안 함
    if (cur - mtime) < grace:
        return False, ""        # 최근 활동 있음 -> 절대 해제 금지
    asked = _iso_dt_local(meta.get("reclaim_asked_at"))
    expired_for = cur - lease
    if asked is not None and (cur - asked) >= ask_grace:
        return True, "lease_expired+reclaim_asked(%dm, expired %dm)" % (
            int((cur - asked).total_seconds() // 60), int(expired_for.total_seconds() // 60))
    if expired_for >= grace:
        return True, "lease_expired_%dm_no_activity" % int(expired_for.total_seconds() // 60)
    return False, ""


def file_holders(path, include_stale=False):
    """진행중 티켓 중 이 파일을 files/target_file로 쥔 목록을 돌려준다.

    261228 체감K: lease 만료 + reclaim_asked/무활동으로 죽은 문고리(stale)는 기본 반환에서 빼서
    FILE_HELD 오탐을 막는다(include_stale=True 면 stale 도 함께, stale=True 표시). 롤백 CORE_LOCK_STALE_RELEASE_V1=0.
    """
    holders = []
    if _realpath_v1_enabled():
        # 261227-04: 심볼릭 링크·상대경로로 넘어온 대상도 실제 파일 기준으로 보유자를 찾는다.
        path = _realpath(path)
    root = QUEUE_ROOT / "진행중"
    if not root.exists():
        return holders
    _cands = list(root.glob("*/*.md"))
    if _flat_scan_v1_enabled():
        # 261227 CORE_LOCK_FLAT_V1: 진행중/ 루트에 평평하게 놓인 티켓도 함께 본다.
        _cands += list(root.glob("*.md"))
    for f in _cands:
        try:
            with f.open("rb") as ticket:
                head = ticket.read(4096).decode("utf-8", "ignore")
        except Exception:
            continue
        meta = {}
        for key in ("id", "title", "files", "target_file", "claimed_by", "leased_by",
                    "lease_until", "reclaim_asked_at"):
            m = re.search(r"^" + key + r":\s*(.+)$", head, re.M)
            if m:
                meta[key] = m.group(1).strip().strip('"')
        names = []
        for key in ("files", "target_file"):
            names += [x.strip() for x in meta.get(key, "").split(",") if x.strip()]
        # 261228 슬롯3: 읽기/실행 전용 검증 게이트는 배타 잠금을 쥐지 않는다(롤백 LOCK_EXCLUDE_VERIFY_GATES_V1=0).
        names = strip_verify_gate_locks(names, meta)
        if any(_same_file(n, path) for n in names):
            _owner = (f.parent.name if f.parent != root else
                      (meta.get("claimed_by") or meta.get("leased_by") or root.name))
            _h = {"owner": _owner, "id": meta.get("id", ""),
                  "title": meta.get("title", f.name)[:80],
                  "claimed_by": meta.get("claimed_by", "")}
            if stale_release_enabled():
                _stale, _why = _stale_holder_state(meta, f)
                _h["lease_until"] = meta.get("lease_until", "")
                _h["stale"] = bool(_stale)
                if _stale:
                    _h["stale_reason"] = _why
                if _stale and not include_stale:
                    continue
            holders.append(_h)
    return holders

# ══════════════════ 261229 WC3_PRE_EDIT_HOOK: unlock → 3단계 pre_edit 훅(중간 경보 + 자동 백업 1벌) 직결 ══════════════════
#  모든 일꾼이 core_lock.py unlock 으로 파일을 열 때 자동으로 work_core_3stage_v1.hook("pre_edit", ...) 를 실행한다.
#  경고·백업 전용 · 예외 안전 — 어떤 경우에도 정상 unlock/relock 을 막지 않는다.
#  롤백(1초): CORE_LOCK_WC3_HOOK_V1=0 (또는 WORK_CORE_3STAGE_V1=0)
def _wc3_hook_enabled():
    return os.getenv("CORE_LOCK_WC3_HOOK_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _wc3_pick_ticket(who, holders):
    """pre_edit 훅에 넘길 티켓 ID — env WORK_CORE_TICKET 우선, 없으면 이 파일을 쥔 티켓(보유자 우선)."""
    t = (os.getenv("WORK_CORE_TICKET") or "").strip()
    if t:
        return t
    hs = [h for h in (holders or []) if isinstance(h, dict)]
    mine = [h for h in hs if h.get("claimed_by") == (who or "") or h.get("owner") == (who or "")]
    pick = (mine or hs or [{}])[0]
    return str(pick.get("id") or "").strip()


# 270103 CORE_LOCK_TRACE_V1: 누가 어느 티켓으로 열었나 + 거절된 시도를 기존 잠금 기록에 남긴다(기록만 · 차단 없음).
#  거절 줄은 점유 기록(RESERVATIONS_LOG)에 쓴다. core_lock_log 에 쓰면 impact_valid_gate 가 마지막 줄만 보고
#  '열린 파일'을 닫힌 것으로 읽는다. 롤백(1초): CORE_LOCK_TRACE_V1=0
def _trace_enabled():
    return os.getenv("CORE_LOCK_TRACE_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _trace_ticket(who, holders=None):
    """연 사람의 진행 중 티켓 → {"ticket", "ticket_src"}. src: env | file(이 파일을 쥔 티켓) | active(다른 진행 중) | none."""
    try:
        t = (os.getenv("WORK_CORE_TICKET") or "").strip()
        if t:
            return {"ticket": t, "ticket_src": "env"}
        w = str(who or "").strip()
        mine = [str(h.get("id") or "") for h in (holders or []) if w and w in (h.get("owner"), h.get("claimed_by"))]
        src = "file"
        if not any(mine):
            src, mine = "active", []
            root = QUEUE_ROOT / "진행중"
            for f in (sorted(root.glob("*/*.md")) + sorted(root.glob("*.md"))) if w else []:
                with f.open("rb") as fh:
                    head = fh.read(4096).decode("utf-8", "ignore")
                m = {k: v.strip().strip('"') for k, v in re.findall(r"(?m)^(id|claimed_by):[ \t]*(.*)$", head)}
                if m.get("id") and w == (m.get("claimed_by") or (f.parent.name if f.parent != root else "")):
                    mine.append(m["id"])
        mine = [x for x in dict.fromkeys(mine) if x]
        if mine:
            return {"ticket": ",".join(mine[:3]), "ticket_src": src}
        return {"ticket": "티켓 없음", "ticket_src": "none"}
    except Exception:
        return {"ticket": "확인 실패", "ticket_src": "error"}


def _trace_denied(path, who, why, code, holder="", holders=None):
    """거절된 열기 시도 1줄. 실패해도 원래 거절 결과에는 영향이 없다."""
    if not _trace_enabled():
        return
    try:
        _res_log(dict({"action": "denied", "file": _norm(path), "who": str(who or "unknown"),
                       "why": str(why or "").strip()[:200], "code": code, "holder": str(holder or "")},
                      **_trace_ticket(who, holders)))
    except Exception:
        pass


def _wc3_pre_edit_hook(path, who, why="", holders=None):
    """unlock 직결 — work_core_3stage_v1.hook('pre_edit') 실행 결과 요약(경고·백업 전용, 예외 안전)."""
    if not _wc3_hook_enabled():
        return None
    try:
        _scripts = str(Path(__file__).resolve().parent)
        if _scripts not in sys.path:
            sys.path.insert(0, _scripts)
        from zr_modules import work_core_3stage_v1 as _wc3
        _res = _wc3.hook("pre_edit", target=str(path), ticket=_wc3_pick_ticket(who, holders),
                         worker=str(who or ""), do_backup=True)
        if isinstance(_res, dict):
            _pm = _res.get("path_mutex") or {}
            _lf = _res.get("lease_fence") or {}
            return {"ok": bool(_res.get("ok", True)), "ms": _res.get("ms"),
                    "alerts": list(_res.get("alerts") or [])[:5],
                    "write_blocked": bool(_res.get("write_blocked")),
                    "block_reason": _res.get("block_reason", ""),
                    "lease_fence": {"allowed": _lf.get("allowed"), "reason": _lf.get("reason"), "blocked": _lf.get("blocked")},
                    "path_mutex": {"acquired": _pm.get("acquired"), "queued": _pm.get("queued"), "conflicts": _pm.get("conflicts")},
                    "backup": [{"ok": b.get("ok"), "path": b.get("path"), "skipped_duplicate": bool(b.get("skipped_duplicate"))}
                               for b in (_res.get("backup") or []) if isinstance(b, dict)]}
    except Exception as e:  # noqa: BLE001 — 경고·백업 전용, 정상 unlock 을 막지 않는다
        return {"ok": False, "error": ("%s: %s" % (type(e).__name__, e))[:160]}


# ══════════════════ 270101 IMPACT_HINT(9번 사전 영향 분석): unlock → hive_deps 역참조 힌트 ══════════════════
#  파일을 여는 순간 이 파일을 import/의존하는 다른 파일 목록을 kg.db hive_deps 에서 읽기 전용(mode=ro)으로 조회해
#  반환 JSON 에 impact_hint{module,total,files<=5,more} 로 붙인다 — 연쇄 장애 예방용 정보 · 비차단 · 예외 안전.
#  무영향·실패 {}. 롤백(1초): CORE_LOCK_IMPACT_HINT_V1=0 → 키 자체를 붙이지 않아 이전과 100% 동일.
IMPACT_HINT_LIMIT = 5


def impact_hint_enabled():
    return os.getenv("CORE_LOCK_IMPACT_HINT_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _impact_hint(path, limit=IMPACT_HINT_LIMIT):
    """hive_deps 역참조 힌트 — {module,total,files[:limit],more,src} | 무영향·실패 {} | 꺼짐 None. 읽기 전용·예외 안전."""
    if not impact_hint_enabled():
        return None
    try:
        import sqlite3
        stem = os.path.splitext(os.path.basename(str(path)))[0].strip()
        if not stem or stem == "__init__":
            return {}
        dbp = os.environ.get("CORE_LOCK_KG_DB") or str(HOME / ".hermes/data/kg.db")
        if not os.path.isfile(dbp):
            return {}
        con = sqlite3.connect("file:%s?mode=ro" % dbp, uri=True, timeout=1.0)
        try:
            con.execute("PRAGMA busy_timeout=1000;")
            rows = con.execute("SELECT file_path, imports_json FROM hive_deps").fetchall()
        finally:
            con.close()
        try:
            scripts_root = str(Path(dbp).resolve().parent.parent / "scripts")
            self_rel = os.path.relpath(str(Path(path).resolve()), scripts_root).replace("\\", "/")
        except Exception:
            self_rel = ""
        hits = []
        for fp, ij in rows:
            fp = str(fp or "")
            if not fp or fp == self_rel:
                continue
            try:
                imps = json.loads(ij)
            except Exception:
                continue
            if isinstance(imps, list) and stem in imps:
                hits.append(fp)
        if not hits:
            return {}
        hits = sorted(set(hits))
        return {"module": stem, "total": len(hits), "files": hits[:limit],
                "more": max(0, len(hits) - limit), "src": "kg.db:hive_deps"}
    except Exception:
        return {}


def _format_impact_summary(imp, path=None):
    """impact_hint dict를 사람이 바로 읽는 요약 1줄로 변환한다(비활성/None이면 빈 문자열)."""
    if imp is None:
        return ""
    mod = str(imp.get("module") or "").strip()
    if not mod and path is not None:
        mod = os.path.splitext(os.path.basename(str(path)))[0].strip()
    total = int(imp.get("total") or 0)
    if total <= 0:
        return "[impact_hint] %s 역참조 0건" % (mod or "-")
    files = [str(f) for f in (imp.get("files") or []) if f]
    more = int(imp.get("more") or 0)
    head = ", ".join(files)
    tail = (" (+%d건 더)" % more) if more > 0 else ""
    return "[impact_hint] %s 역참조 %d건: %s%s" % (mod, total, head, tail)


def _wc3_path_mutex_release(who, holders=None):
    """relock 직결 — 파일 경로 순차 잠금 해제(티켓 owner + worker:who 후보). 예외 안전·반환만."""
    if not _wc3_hook_enabled():
        return None
    try:
        _scripts = str(Path(__file__).resolve().parent)
        if _scripts not in sys.path:
            sys.path.insert(0, _scripts)
        from zr_modules import work_core_3stage_v1 as _wc3
        cands = []
        t = _wc3_pick_ticket(who, holders)
        if t:
            cands.append(t)
        if who:
            cands.append("worker:%s" % who)
        _res = _wc3.hook("path_mutex_release", owners=cands)
        if isinstance(_res, dict):
            return {"released": _res.get("released") or [], "promoted": _res.get("promoted") or []}
    except Exception:
        return None
    return None


# ══════════════════ 261230 P0-2: unlock 토큰 가드 (롤백: CORE_LOCK_TOKEN_GUARD_V1=0) ══════════════════
#  구멍: --who 자기신고만으로 누구나 타인 잠금 해제 가능(토큰·세대 검증 0).
#  수정: 파일을 쥐고 있는 진행중 티켓 머리말에 lease_token/lease_epoch 가 있으면
#        --lease-token(과 --epoch)이 일치해야 해제된다. 레거시(토큰·세대 없는) 잠금은 종전처럼 이름 대조만.
#        명시적 관리자는 --force --why(사유 필수)로 통과(기록에 남김).
#  롤백(1초): CORE_LOCK_TOKEN_GUARD_V1=0 → 기존 동작 100% 그대로.
TOKEN_GUARD_FLAG = "CORE_LOCK_TOKEN_GUARD_V1"


def token_guard_enabled():
    return os.getenv(TOKEN_GUARD_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _holder_lease_proofs(path, include_stale=False):
    """진행중 티켓 머리말의 lease_token·lease_epoch (unlock 토큰 가드용 · 읽기 전용 · 기본 stale 제외)."""
    out = []
    if _realpath_v1_enabled():
        path = _realpath(path)
    root = QUEUE_ROOT / "진행중"
    if not root.exists():
        return out
    _cands = list(root.glob("*/*.md"))
    if _flat_scan_v1_enabled():
        _cands += list(root.glob("*.md"))
    for f in _cands:
        try:
            with f.open("rb") as ticket:
                head = ticket.read(4096).decode("utf-8", "ignore")
        except Exception:
            continue
        meta = {}
        for key in ("id", "title", "files", "target_file", "claimed_by", "leased_by",
                    "lease_until", "lease_token", "lease_epoch", "reclaim_asked_at"):
            m = re.search(r"^" + key + r":\s*(.+)$", head, re.M)
            if m:
                meta[key] = m.group(1).strip().strip('"')
        names = []
        for key in ("files", "target_file"):
            names += [x.strip() for x in meta.get(key, "").split(",") if x.strip()]
        names = strip_verify_gate_locks(names, meta)
        if not any(_same_file(n, path) for n in names):
            continue
        _stale = False
        if stale_release_enabled():
            _stale, _ = _stale_holder_state(meta, f)
            if _stale and not include_stale:
                continue
        out.append({"id": meta.get("id", ""), "lease_until": meta.get("lease_until"),
                    "owner": (f.parent.name if f.parent != root else
                              (meta.get("claimed_by") or meta.get("leased_by") or root.name)),
                    "claimed_by": meta.get("claimed_by", ""), "leased_by": meta.get("leased_by", ""),
                    "lease_token": meta.get("lease_token", ""), "lease_epoch": meta.get("lease_epoch", ""),
                    "stale": bool(_stale)})
    return out


def _lease_fence_check_expired(expired_proofs, who, lease_token, epoch):
    """만료(stale)된 옛 작업권으로 하려는 쓰기인지 판정 → 실패 목록(비면 남의 새 작업).
    토큰·세대를 제시하면 그 옛 증표와 일치할 때, 아무것도 제시하지 않으면 소유자 이름이 같을 때 거부한다."""
    p_tok = str(lease_token or "").strip()
    p_ep = None if epoch is None else str(epoch).strip()
    bad = []
    for pr in expired_proofs:
        tok = str(pr.get("lease_token") or "").strip()
        ep = str(pr.get("lease_epoch") or "").strip()
        if not tok and ep in ("", "0"):
            continue  # 레거시(토큰·세대 없는) 티켓은 예전처럼 이름 대조만
        owner_match = bool(who) and str(who) in (str(pr.get("claimed_by") or ""), str(pr.get("leased_by") or ""), str(pr.get("owner") or ""))
        match_tok = bool(p_tok) and bool(tok) and p_tok == tok
        match_ep = p_ep not in (None, "") and ep not in ("", "0") and p_ep == ep
        nothing_presented = (not p_tok) and (p_ep in (None, ""))
        if match_tok or match_ep or (nothing_presented and owner_match):
            bad.append({"id": pr.get("id", ""), "code": "LEASE_EXPIRED", "lease_epoch": ep,
                        "lease_until": pr.get("lease_until"), "token_presented": bool(p_tok),
                        "epoch_presented": p_ep})
    return bad


def _token_guard_check(path, who, why, force, lease_token, epoch):
    """unlock 토큰 가드 판정 → (ok: bool, info: dict). ok=False 면 해제하지 않는다.
    270101 COLLAB3 fencing: 만료(stale)된 옛 작업권으로는 쓰기(unlock) 불가 — 새 일꾼은 그대로 가져갈 수 있다."""
    proofs = _holder_lease_proofs(path)
    info = {"enabled": True, "checked": len(proofs), "mode": ""}
    if not proofs:
        _expired = [pr for pr in _holder_lease_proofs(path, include_stale=True) if pr.get("stale")]
        _bad_exp = _lease_fence_check_expired(_expired, who, lease_token, epoch)
        if _bad_exp:
            info["mode"] = "lease_expired"
            info["failures"] = _bad_exp
            return False, info
        info["mode"] = "no_lease_record"
        return True, info
    if force and str(why or "").strip():
        info["mode"] = "force_bypass"
        return True, info
    p_tok = str(lease_token or "").strip()
    p_ep = None if epoch is None else str(epoch).strip()
    bad = []
    for pr in proofs:
        tok = str(pr.get("lease_token") or "").strip()
        ep = str(pr.get("lease_epoch") or "").strip()
        owner_ok = bool(who) and str(who) in (str(pr.get("claimed_by") or ""), str(pr.get("leased_by") or ""), str(pr.get("owner") or ""))
        legacy = (not tok) and (ep in ("", "0"))
        if tok and p_tok != tok:
            bad.append({"id": pr.get("id", ""), "code": "TOKEN_MISMATCH", "token_presented": bool(p_tok)})
            continue
        if ep not in ("", "0"):
            if not tok:
                # 270101 fencing: epoch 만 있는 티켓은 epoch 제시 필수(옛 세대·무제시 거부)
                if p_ep in (None, "") or p_ep != ep:
                    bad.append({"id": pr.get("id", ""), "code": "EPOCH_MISMATCH", "presented": p_ep, "current": ep})
                    continue
            elif p_ep is not None and p_ep != ep:
                bad.append({"id": pr.get("id", ""), "code": "EPOCH_MISMATCH", "presented": p_ep, "current": ep})
                continue
        if owner_ok or legacy:
            continue
        bad.append({"id": pr.get("id", ""), "code": "OWNER_MISMATCH"})
    if bad:
        info["mode"] = "rejected"
        info["failures"] = bad
        return False, info
    info["mode"] = "token_ok"
    return True, info


@_strict_write
def unlock(path, who, why, minutes, force=False, lease_token="", epoch=None, contract_keys=None, expect_sha=None):
    p = Path(path)
    if not p.exists():
        return _with_safe_alt({"ok": False, "error": "파일 없음: %s" % p},
                              "ls -l %s ~/.hermes/scripts/%s  # 실제 경로 확인 후 다시 unlock" % (
                                  shlex.quote(str(p)), shlex.quote(p.name)))
    if not why or not str(why).strip():
        return _with_safe_alt(
            {"ok": False, "error": "사유(--why)가 비어 있음 — 사유 없는 해제는 기록되지 않습니다"},
            "python3 ~/.hermes/scripts/core_lock.py unlock %s --who %s --why \"<사유>\"" % (
                shlex.quote(str(p)), shlex.quote(str(who or "unknown"))))
    _holders_all = file_holders(p, include_stale=True)
    stale_holders = [h for h in _holders_all if h.get("stale")]
    holders = [h for h in _holders_all if not h.get("stale")]
    others = [h for h in holders if h["owner"] != (who or "") and h.get("claimed_by") != (who or "")]
    if others and not force:
        _owner = str(others[0].get("owner") or "")
        _held_alt = ("python3 ~/.hermes/scripts/core_lock.py status --json  # 보유자 확인%s → "
                     "본인 일이면 --who <보유자>, 아니면 해제 만료 후 재시도") % (
                         (" (지금 보유자: %s)" % _owner) if _owner else "")
        _trace_denied(p, who, why, "FILE_HELD", _owner, holders)
        return _with_safe_alt(
            {"ok": False, "error": "FILE_HELD: 다른 일꾼이 이 파일을 쥐고 있어요. 본인 일이면 --who를 맞추고, 정말 열어야 하면 --force를 붙이세요",
             "file": _norm(p), "holders": others}, _held_alt)
    # 261230 P0-2: unlock 토큰 가드 — 티켓에 lease_token/lease_epoch 가 있으면 일치(또는 --force --why)해야 해제.
    l6 = None
    if (os.getenv("HERMES_L6") == "1" and os.getenv("L6_PHASE") == "1" and os.getenv("ENV") != "0"):
        from zr_modules.control_plane_v1 import bind_l6, _roster, _require
        try:
            l6=bind_l6(who=who,epoch=epoch)
            _require(not force and epoch is not None and token_guard_enabled() and
                     rw_split_enabled() and expect_sha_enabled() and
                     p==Path.home()/".hermes"/l6["target"] and expect_sha==l6["base"] and
                     lease_token and hashlib.sha256(lease_token.encode()).hexdigest()==l6["lease_sha"]
                     and len(_holder_lease_proofs(p))==1 and not is_write_open(p),"LOCK")
            _roster(l6)
        except Exception:
            if l6:
                _log({"action":"l6_denied","file":_norm(p),"l6":l6["payload_sha"]})
            return {"ok":False,"error":"PREFLIGHT_BIND_LOCK"}
    _tg = None
    if token_guard_enabled():
        _tg_ok, _tg = _token_guard_check(p, who, why, force, lease_token, epoch)
        if not _tg_ok:
            _first = (_tg.get("failures") or [{}])[0]
            _code = _first.get("code", "MISMATCH")
            if _code == "LEASE_EXPIRED":
                _err = ("LEASE_FENCE: 만료된 작업권(stale · epoch %s, lease_until %s)으로는 해제하지 않았어요 "
                        "— 재선점(reclaim)으로 새 epoch·토큰을 받은 뒤 다시 시도하세요(관리자는 --force --why)"
                        % (_first.get("lease_epoch") or "", _first.get("lease_until") or ""))
            else:
                _err = ("TOKEN_GUARD: 잠금 보유 티켓의 토큰/세대가 일치하지 않아 해제하지 않았어요 (%s) "
                        "— --lease-token·--epoch 를 맞추거나 관리자는 --force --why" % _code)
            _trace_denied(p, who, why, "TOKEN_GUARD:%s" % _code, "", holders)
            return _with_safe_alt(
                {"ok": False, "error": _err, "code": _code, "token_guard": _tg,
                 "file": _norm(p), "state_changed": False},
                "python3 ~/.hermes/scripts/core_lock.py status --json  # 보유 티켓의 lease_token·lease_epoch 확인 후 재시도")
    # 261231 CORE_LOCK_EXPECT_SHA_V1: 해제 입구에서 기대 SHA 원자 비교 — 다르면 점유·chmod·로그 무엇도 하지 않는다(fail-closed).
    if expect_sha:
        _ex_rej = _expect_sha_gate(p, expect_sha, "unlock")
        if _ex_rej:
            _trace_denied(p, who, why, "EXPECT_SHA", "", holders)
            return _with_safe_alt(_ex_rej, _expect_sha_alt(p))
    _exp_norm = normalize_expect_sha(expect_sha) if (expect_sha and expect_sha_enabled()) else ""
    # 261227 IDEA-2 (CORE_LOCK_RW_SPLIT_V1): 쓰기 점유(state_reservation) 획득이 성공해야만 상태 전이.
    _rsv = None
    if rw_split_enabled():
        _rsv = reserve_write(p, who, why, minutes, contract_keys=contract_keys, warn_name=False)
        if not _rsv.get("ok"):
            _alt = ("python3 ~/.hermes/scripts/core_lock.py reservations --json  # 점유자 확인%s → 만료 후 재시도"
                    % ((" (지금 점유자: %s)" % _rsv.get("holder")) if _rsv.get("holder") else ""))
            _trace_denied(p, who, why, "WRITE_CONFLICT" if _rsv.get("conflict") else "RESERVE_FAILED",
                          _rsv.get("holder"), holders)
            return _with_safe_alt({"ok": False, "error": _rsv.get("error"), "conflict": True,
                                   "holder": _rsv.get("holder"), "deadline": _rsv.get("deadline"),
                                   "file": _norm(p), "state_changed": False}, _alt)
    # 261231 CORE_LOCK_EXPECT_SHA_V1: 점유 획득 직후·chmod 직전 한 번 더 원자 비교 — 그 사이 바뀌었으면 점유를 풀고 거부.
    if expect_sha:
        _ex_rej2 = _expect_sha_gate(p, expect_sha, "unlock")
        if _ex_rej2:
            if rw_split_enabled() and _rsv and _rsv.get("ok"):
                release_reservation(p, who=who, why="expect_sha_mismatch_rollback")
            _trace_denied(p, who, why, "EXPECT_SHA", "", holders)
            return _with_safe_alt(_ex_rej2, _expect_sha_alt(p))
    rec = {
        "action": "unlock",
        "file": _norm(p),
        "who": who or "unknown",
        "why": str(why).strip(),
        "minutes": int(minutes),
        "deadline": (now() + datetime.timedelta(minutes=int(minutes))).isoformat(timespec="seconds"),
        "holders": holders, "forced": bool(force and others),
        "sha256": _unlock_sha_now(p),
        "size": _unlock_size_now(p),
    }
    if _trace_enabled():
        rec.update(_trace_ticket(who, holders))
    _nw = _name_warn(who, "unlock", p, why)
    if _nw:
        rec["name_warn"] = True
    _ck = normalize_contract_keys(contract_keys) if contract_keys_enabled() else []
    if _ck:
        rec["contract_keys"] = _ck
    if _tg is not None:
        rec["token_guard"] = _tg
    if stale_holders:
        rec["stale_holders"] = stale_holders
    if _exp_norm:
        rec["expect_sha"] = _exp_norm
    if l6:
        try:
            _require(bind_l6(who=who,epoch=epoch)==l6,"LEASE_CHANGED")
            _roster(l6)
            rec.update(l6=l6["payload_sha"],l6_ts=time.time())
        except Exception:
            release_reservation(p,who=who,why="L6 drift")
            return {"ok":False,"error":"PREFLIGHT_BIND_LOCK"}
    mode_before = oct(os.stat(p).st_mode & 0o777)
    if getattr(_session, "check", None):
        # 논리적 쓰기 승인만 기록한다. 공개 inode는 계속 읽기 전용이다.
        _session.check()
        rec.update(atomic_replace=True, epoch=str(epoch), req_id=why)
    else:
        os.chmod(p, _mode_keep_exec(p, OPEN_MODE))
    # 270101 IMPACT_HINT(9번 사전 영향 분석): 이 파일을 의존하는 다른 파일 목록 — 읽기 전용·비차단(롤백: CORE_LOCK_IMPACT_HINT_V1=0)
    _imp = _impact_hint(p)
    _imp_summary = _format_impact_summary(_imp, p) if _imp is not None else ""
    if _imp is not None:
        rec["impact_hint"] = _imp
    if _imp_summary:
        rec["impact_summary"] = _imp_summary
    _log(rec)
    _out = {"ok": True, "file": rec["file"], "mode_before": mode_before,
            "mode_after": oct(os.stat(p).st_mode & 0o777),
            "deadline": rec["deadline"], "minutes": int(minutes), "holders": holders, "forced": rec["forced"]}
    if _tg is not None:
        _out["token_guard"] = _tg
    if _exp_norm:
        _out["expect_sha"] = _exp_norm
    if _nw:
        _out["name_warn"] = _nw
    if stale_holders:
        _out["stale_holders"] = stale_holders
        _out["stale_holder"] = "STALE_RELEASED: " + ", ".join(
            "%s(%s:%s)" % (h.get("id", ""), h.get("claimed_by") or h.get("owner", ""), h.get("stale_reason", ""))
            for h in stale_holders[:5])
    if rw_split_enabled() and _rsv and _rsv.get("reservation"):
        _out["state_reservation"] = _rsv["reservation"]
    if _ck:
        _out["contract_keys"] = _ck
        _cw = _contract_key_overlap(p, _ck)
        if _cw:
            _out["contract_warn"] = _cw
    # 261229 WC3_PRE_EDIT_HOOK: 파일을 여는 순간 3단계 pre_edit 훅 — 중간 충돌 경보 + 자동 백업 1벌(경고 전용, 정상 unlock 무영향).
    _wc3_pe = _wc3_pre_edit_hook(p, who, why, holders=holders)
    if _wc3_pe is not None:
        _out["wc3_pre_edit"] = _wc3_pe
    # 270101 IMPACT_HINT(9번 사전 영향 분석): 로그 1줄과 동일 값을 반환 JSON 에도 연결(롤백: CORE_LOCK_IMPACT_HINT_V1=0)
    if _imp is not None:
        _out["impact_hint"] = _imp
    if _imp_summary:
        _out["impact_summary"] = _imp_summary
    return _out


HUB_GUARD_BASELINE = HOME / ".hermes/state/hub_guard_baseline.json"
HUB_GUARD_FILES = {
    str(HOME / ".hermes/services/runtime/dashboard/shared/app-shell.js"): "shared/app-shell.js",
    str(HOME / ".hermes/services/runtime/dashboard/shared/paper-tokens.css"): "shared/paper-tokens.css",
    str(HOME / ".hermes/scripts/queue_board.py"): "scripts/queue_board.py",
}


def _hub_guard_reconcile(key):
    """261226-T4: HUB_GUARD 대상 공용 허브 파일이면 444 재잠금된 지금 해시를 hub_guard_baseline 에 수용."""
    gkey = HUB_GUARD_FILES.get(key)
    if not gkey or not HUB_GUARD_BASELINE.exists():
        return ""
    base = json.loads(HUB_GUARD_BASELINE.read_text(encoding="utf-8"))
    files = base.get("files") if isinstance(base.get("files"), dict) else {}
    cur = sha(key)
    if (files.get(gkey) or {}).get("sha256") == cur:
        return ""
    files[gkey] = {"path": key, "sha256": cur, "locked_at": now().strftime("%Y-%m-%dT%H:%M:%S%z")}
    base["version"] = 1
    base["files"] = files
    base["updated_at"] = now().strftime("%Y-%m-%dT%H:%M:%S%z")
    tmp = HUB_GUARD_BASELINE.with_name(HUB_GUARD_BASELINE.name + ".tmp")
    tmp.write_text(json.dumps(base, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, HUB_GUARD_BASELINE)
    return gkey


def rtc03_precheck_enabled():
    """RTC03_PRECHECK_V1=0 이면 사전 점검 끄기(롤백)."""
    return os.getenv("RTC03_PRECHECK_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def rtc03_precheck_block():
    """RTC03_PRECHECK_BLOCK=1 일 때만 기준선 초과 파일 재잠금을 막는다(기본 경고만)."""
    return os.getenv("RTC03_PRECHECK_BLOCK", "0").strip().lower() in ("1", "true", "on", "yes")


def rtc03_excl_staging_enabled():
    """CORE_LOCK_RTC03_EXCL_STAGING_V1=0 이면 staging/ 제외 끄기(롤백). 기본 1."""
    return os.getenv("CORE_LOCK_RTC03_EXCL_STAGING_V1", "1").strip() != "0"


def rtc03_excl_archive_enabled():
    """261230 pickle_4: CORE_LOCK_RTC03_EXCL_ARCHIVE_V1=0 이면 최상위 _archive* 제외 끄기(롤백). 기본 1.
    policy_gate.py POLICY_RTC_ARCHIVE_EXCLUDE_V1 과 정합 — 대시보드 최상위 _archive* 보관 폴더 HTML 만 제외."""
    return os.getenv("CORE_LOCK_RTC03_EXCL_ARCHIVE_V1", "1").strip() != "0"


def _rtc03_count_inline(path):
    try:
        t = Path(path).read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return 0
    n = 0
    for m in RTC03_BLOCK_RE.finditer(t):
        if "src=" in (m.group(2) or "").lower():
            continue
        if "data-inline=" in (m.group(2) or "").lower():
            continue  # 261227 빌드 인라인 블록(study)은 신규 인라인 중복 아님
        if (m.group(3) or "").count("\n") + 1 >= RTC03_MIN_LINES:
            n += 1
    return n


def _rtc03_baseline_blocks(baseline_path=None):
    p = Path(baseline_path) if baseline_path else RTC03_PRECHECK_BASELINE
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        rtc = ((data.get("rule_to_code") or {}).get("RTC-03") or {})
        files = rtc.get("files") if isinstance(rtc, dict) else {}
        if not isinstance(files, dict):
            return {}, "baseline_missing"
        out = {}
        for rel, v in files.items():
            out[str(rel)] = int((v.get("blocks", 0) if isinstance(v, dict) else v) or 0)
        return out, ""
    except Exception:
        return {}, "baseline_unreadable"


def _rtc03_dash_files(dash_dir=None):
    base = Path(dash_dir) if dash_dir else RTC03_DASHBOARD_DIR
    out = []
    if not base.is_dir():
        return out
    for dp, dn, fn in os.walk(base):
        dn[:] = [d for d in dn if d not in RTC03_DASH_EXCLUDE and not d.startswith(".")]
        for f in fn:
            if not f.lower().endswith(".html") or ".bak" in f or ".tmp" in f or f.startswith("."):
                continue
            p = Path(dp) / f
            try:
                rel = p.relative_to(base).as_posix()
            except ValueError:
                continue
            if rel.startswith("archive/"):
                continue
            bn = rel.rsplit("/", 1)[-1]
            if rel.startswith("static/shared/design_") or rel.startswith("design-studio/") or "preview" in bn:
                continue
            out.append((rel, p))
    return out


def rtc03_precheck(paths=None, dash_dir=None, baseline_path=None):
    """RTC-03 인라인 80줄+ 블록이 policy_baseline 기준선을 넘는지 미리 본다(0토큰·경량).
    paths 없으면 대시보드 전체 HTML 점검. 기본 warn-only, RTC03_PRECHECK_BLOCK=1 이면 status=block.
    RTC03_PRECHECK_V1=0 이면 status=disabled. 상태를 남기지 않아 기준선 아래로 돌아오면 바로 ok."""
    res = {"enabled": rtc03_precheck_enabled(), "block": rtc03_precheck_block(),
           "status": "ok", "checked": 0, "violations": [], "warnings": []}
    if not res["enabled"]:
        res["status"] = "disabled"
        return res
    base_blocks, b_err = _rtc03_baseline_blocks(baseline_path)
    if b_err:
        res["warnings"].append("RTC-03:" + b_err)
    dash_base = Path(dash_dir) if dash_dir else RTC03_DASHBOARD_DIR
    cand = []
    if paths:
        for raw in paths:
            p = Path(raw).expanduser()
            if not p.is_absolute():
                p = p.resolve() if p.is_file() else (dash_base / raw)
            if not p.is_file():
                res["warnings"].append("missing:" + str(raw))
                continue
            if ".bak" in p.name or ".tmp" in p.name or p.suffix.lower() != ".html":
                continue
            try:
                rel = p.resolve().relative_to(dash_base.resolve()).as_posix()
            except Exception:
                rel = p.name
            cand.append((rel, p))
    else:
        cand = _rtc03_dash_files(dash_base)
    for rel, p in cand:
        # 261230 pickle_4: dashboard/staging/ 비라이브 프로토타입 HTML만 제외(policy_gate POLICY_RTC03_EXCL_STAGING_V1 와 정합 - 상위 접두 한정, 라이브 HTML 불변). 롤백: CORE_LOCK_RTC03_EXCL_STAGING_V1=0
        if rel.startswith("staging/") and rtc03_excl_staging_enabled():
            continue
        # 261230 pickle_4: 대시보드 최상위 _archive* 보관 폴더 HTML만 제외(policy_gate POLICY_RTC_ARCHIVE_EXCLUDE_V1 와 정합 —
        # 첫 경로 조각이 _archive* 인 하위 경로 한정, 중첩 static/shared/_archive·라이브 HTML 은 그대로 검사). 롤백: CORE_LOCK_RTC03_EXCL_ARCHIVE_V1=0
        if (rtc03_excl_archive_enabled() and "/" in rel
                and rel.split("/", 1)[0].startswith("_archive")):
            continue
        res["checked"] += 1
        n = _rtc03_count_inline(p)
        allowed = int(base_blocks.get(rel, 0) or 0)
        if n > allowed:
            res["violations"].append({"file": rel, "count": int(n), "baseline": allowed, "path": str(p)})
    if res["violations"]:
        res["status"] = "block" if res["block"] else "warn"
    return res



def _doc_dedup_gate(p):
    """270102 CORE_LOCK_DOC_DEDUP_V1: .md 정본 재잠금 시 절 번호 중복·유사 제목 겹침 차단(0토큰)."""
    if os.environ.get("CORE_LOCK_DOC_DEDUP_V1", "1").strip() == "0" or p.suffix.lower() != ".md":
        return None
    try:
        lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
    except Exception:
        return None
    import re as _re
    nums, titles = {}, []
    for idx, ln in enumerate(lines, 1):
        m = _re.match(r"^##\s+(\d+)\.\s*(.+)$", ln.strip())
        if not m:
            continue
        n, raw_t = int(m.group(1)), m.group(2).strip()
        if n in nums:
            return {"ok": False, "error": "DOC_SECTION_DUP", "message": f"절 번호 중복(§{n}): L{nums[n]} vs L{idx} ({raw_t[:40]})", "file": str(p), "state_changed": False}
        nums[n] = idx
        toks = set(_re.findall(r"[가-힣A-Za-z0-9]{2,}", _re.sub(r"\([^)]*\)", "", raw_t).lower()))
        if len(toks) >= 2:
            for prev_i, prev_n, prev_t, prev_toks in titles:
                inter = len(toks & prev_toks)
                union = len(toks | prev_toks) or 1
                if inter >= 2 and (inter / union) >= 0.70:
                    return {"ok": False, "error": "DOC_TITLE_DUP", "message": f"유사 절 제목 중복(§{prev_n} L{prev_i} vs §{n} L{idx}): {raw_t[:40]}", "file": str(p), "state_changed": False}
            titles.append((idx, n, raw_t, toks))
    return None

@_strict_write
def relock(path, who="auto", why="", expect_sha=None):
    p = Path(path)
    if not p.exists():
        return _with_safe_alt({"ok": False, "error": "파일 없음: %s" % p},
                              "ls -l %s ~/.hermes/scripts/%s  # 실제 경로 확인 후 다시 relock" % (
                                  shlex.quote(str(p)), shlex.quote(p.name)))
    key = _norm(p)
    steps = []
    l6 = None
    if (os.getenv("HERMES_L6") == "1" and os.getenv("L6_PHASE") == "1" and os.getenv("ENV") != "0"):
        from zr_modules.control_plane_v1 import bind_l6,lock_phase,_require
        try:
            l6=bind_l6(who=who)
            _require(p==Path.home()/".hermes"/l6["target"] and expect_sha_enabled()
                     and expect_sha==sha(p),"FINAL_SHA")
            lock_phase(l6,"unlock")
        except Exception:
            return {"ok":False,"error":"PREFLIGHT_BIND_LOCK"}
    _nw = _name_warn(who, "relock", p, why)
    # 261231 CORE_LOCK_EXPECT_SHA_V1: 재잠금 입구에서 기대 SHA 원자 비교 — 다르면 백업·기준선·chmod 무엇도 하지 않는다(fail-closed).
    if expect_sha:
        _ex_rej = _expect_sha_gate(p, expect_sha, "relock")
        if _ex_rej:
            _ex_rej["steps"] = steps
            return _with_safe_alt(_ex_rej, _expect_sha_alt(p))
    _exp_norm = normalize_expect_sha(expect_sha) if (expect_sha and expect_sha_enabled()) else ""

    # 261227 IDEA-2 (CORE_LOCK_RW_SPLIT_V1): 다른 일꾼의 활성 쓰기 점유가 남아 있으면 상태 전이 금지(파일·기준선·로그 무변경).
    if rw_split_enabled():
        _rc = _relock_conflict(p, who)
        if _rc:
            _rc["steps"] = steps
            _rc.update({"ok": False, "conflict": True, "file": key, "state_changed": False})
            return _with_safe_alt(_rc, "python3 ~/.hermes/scripts/core_lock.py reservations --json  # 활성 점유 확인 → 해제/만료 후 relock")

    # 270102 CORE_LOCK_DOC_DEDUP_V1: .md 정본 중복 절 차단(=0 롤백)
    _dd = _doc_dedup_gate(p)
    if _dd:
        _dd["steps"] = steps
        return _with_safe_alt(_dd, "기존 절 수정 또는 번호 정리 후 relock (우회: CORE_LOCK_DOC_DEDUP_V1=0)")

    # 1) 지금 본을 백업한다. 재잠금 직전 상태를 남겨야 나중에 비교할 수 있다.
    try:
        BACKUP_DIR.mkdir(parents=True, exist_ok=True)
        b = BACKUP_DIR / ("%s.%s.bak" % (p.name, now().strftime("%Y%m%d_%H%M%S")))
        shutil.copy2(p, b)
        steps.append("backup:%s" % b.name)
    except Exception as e:
        steps.append("backup_fail:%s" % str(e)[:60])

    # 2) 파이썬 파일이면 문법검사. 깨진 파일을 444 로 굳히면 아무도 못 고친다.
    if p.suffix == ".py":
        try:
            import tempfile
            # cfile=os.devnull 은 py_compile 이 "non-regular file" 로 거부한다(실측 2026-12-15).
            with tempfile.NamedTemporaryFile(suffix=".pyc", delete=True) as tf:
                py_compile.compile(str(p), doraise=True, cfile=tf.name)
            steps.append("syntax:ok")
        except Exception as e:
            steps.append("syntax:fail:%s" % str(e)[:80])
            return _with_safe_alt(
                {"ok": False, "error": "문법검사 실패 — 잠그지 않았습니다", "file": key, "steps": steps},
                "python3 -m py_compile %s  # 문법 오류를 고친 뒤 core_lock.py relock %s" % (
                    shlex.quote(key), shlex.quote(key)))

    # 2.5) RTC-03 인라인 80줄+ 사전 점검 — 기본 경고만(재잠금은 진행), RTC03_PRECHECK_BLOCK=1 이면 막는다.
    rtc03_warn = []
    if p.suffix.lower() == ".html":
        if not rtc03_precheck_enabled():
            steps.append("rtc03_precheck:disabled")
        else:
            try:
                _r3 = rtc03_precheck(paths=[str(p)])
                if _r3.get("violations"):
                    rtc03_warn = _r3["violations"]
                    steps.append("rtc03_precheck:warn:" + ",".join(
                        "%s:%d>%d" % (v["file"], v["count"], v["baseline"]) for v in rtc03_warn[:3]))
                    if _r3.get("block"):
                        steps.append("rtc03_precheck:block")
                        return _with_safe_alt(
                            {"ok": False,
                             "error": "RTC03_PRECHECK_BLOCK: 인라인 80줄+ 블록이 기준선 초과 — 분리 후 재잠금",
                             "file": key, "steps": steps, "rtc03_warnings": rtc03_warn},
                            "python3 ~/.hermes/scripts/core_lock.py rtc03-precheck %s --json  # 초과 블록 확인 → 인라인 분리 후 relock" % shlex.quote(key))
                elif _r3.get("warnings"):
                    steps.append("rtc03_precheck:ok:" + ";".join(_r3["warnings"])[:80])
                else:
                    steps.append("rtc03_precheck:ok")
            except Exception as e:
                steps.append("rtc03_precheck:skip:%s" % str(e)[:40])

    # 261231 CORE_LOCK_EXPECT_SHA_V1: 기준선 갱신·chmod 바로 앞 최종 원자 비교 — 기대와 다르면 잠그지 않는다(fail-closed).
    if expect_sha:
        _ex_rej2 = _expect_sha_gate(p, expect_sha, "relock")
        if _ex_rej2:
            _ex_rej2["steps"] = steps
            return _with_safe_alt(_ex_rej2, _expect_sha_alt(p))

    # 3) 기준선 해시 갱신(대상 파일일 때만). 기준선 자체도 444 라 먼저 열어야 한다.
    base = baseline()
    if key in base:
        new_hash = sha(p)
        if base[key] != new_hash:
            mode = os.stat(BASELINE).st_mode & 0o777
            try:
                os.chmod(BASELINE, OPEN_MODE)
                base[key] = new_hash
                BASELINE.write_text(json.dumps(base, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
                steps.append("hash_updated")
            finally:
                os.chmod(BASELINE, mode)
        else:
            steps.append("hash_same")
    else:
        steps.append("hash_not_tracked")

    # 4) 잠근다.
    _lk_mode = _mode_keep_exec(p, LOCKED_MODE)
    os.chmod(p, _lk_mode)
    locked = not is_write_open(p)
    steps.append(("chmod:%o" % _lk_mode) if locked else "chmod:FAILED")

    # 261228 묶음G BASE-SHA-WARN: unlock 당시 sha256 ↔ relock 대상 sha256 불일치 경고(차단 없음 · 기본 ON(=1): CORE_LOCK_BASE_SHA_WARN_V1=0 일 때만 끔)
    _bsha_warn = None
    if base_sha_warn_enabled():
        try:
            _urec = open_records().get(key) or {}
            _ubase = str(_urec.get("sha256") or "")
            _rsha = sha(p)
            if _ubase and _ubase != _rsha:
                _bsha_warn = {"unlock_sha": _ubase[:12], "relock_sha": _rsha[:12]}
                steps.append("base_sha_warn:changed:%s>%s" % (_ubase[:12], _rsha[:12]))
            elif _ubase:
                steps.append("base_sha_same")
            else:
                steps.append("base_sha_unknown")
        except Exception as _bsha_e:
            steps.append("base_sha_skip:%s" % str(_bsha_e)[:40])

    # 261230 문서전용 규칙③ 흡수: 철칙 7 통째 덮어쓰기 금지 — unlock 당시 크기 대비 30% 이상 급감 경고 1줄(차단 아님 · 새 스위치 0).
    _shrink_warn = None
    try:
        _urec_sz = open_records().get(key) or {}
        _old_sz = _urec_sz.get("size")
        _new_sz = os.stat(p).st_size
        if isinstance(_old_sz, int) and _old_sz > 0 and _new_sz <= _old_sz * 0.7:
            _pct = round((1 - (_new_sz / float(_old_sz))) * 100, 1)
            _shrink_warn = {"before": _old_sz, "after": _new_sz, "shrink_pct": _pct}
            steps.append("shrink_warn:%.1f%%(%d>%d)" % (_pct, _old_sz, _new_sz))
    except Exception as _sz_e:
        steps.append("shrink_skip:%s" % str(_sz_e)[:40])

    _relock_rec = {"action": "relock", "file": key, "who": who, "why": why or "자동 재잠금",
                   "steps": steps, "sha256": sha(p)}
    if _nw:
        _relock_rec["name_warn"] = True
    if _exp_norm:
        _relock_rec["expect_sha"] = _exp_norm
    if l6 and locked and _relock_rec["sha256"]==expect_sha:
        _relock_rec.update(l6=l6["payload_sha"],l6_ts=time.time())
    _log(_relock_rec)
    if rw_split_enabled():
        _rel = release_reservation(p, who=("auto" if str(who or "").strip() == "auto" else who), why=why or "relock")
        if _rel.get("released"):
            steps.append("reservation_released:%s" % (_rel.get("holder") or ""))
    # 261226-T4: 공용 허브 파일(HUB_GUARD 대상)이면 재잠금된 현재 해시를 허브 기준선에도 수용한다.
    #  core_lock 정식 절차로 바뀐 정상 변경이 hub_guard_baseline 미갱신 때문에 policy-gate 를 막던 것 방지.
    if locked:
        try:
            _hg = _hub_guard_reconcile(key)
            if _hg:
                steps.append("hub_guard_accepted:" + _hg)
        except Exception as e:
            steps.append("hub_guard_skip:%s" % str(e)[:40])
    _res = {"ok": locked, "file": key, "steps": steps, "write_open": is_write_open(p),
            "rtc03_warnings": rtc03_warn}
    if _nw:
        _res["name_warn"] = _nw
    if _exp_norm:
        _res["expect_sha"] = _exp_norm
    if _bsha_warn:
        _res["base_sha_warn"] = _bsha_warn
    if _shrink_warn:
        _res["shrink_warn"] = _shrink_warn
        _res["warning"] = ("shrink_warn: 파일 크기 30%% 이상 급감 %d→%d바이트(%.1f%% 감소) — 통째 덮어쓰기(철칙 7) 확인 필요, 차단 아님"
                           % (_shrink_warn["before"], _shrink_warn["after"], _shrink_warn["shrink_pct"]))
    # 261229 WC3_PRE_EDIT_HOOK: 재잠금 = 파일 경로 순차 잠금 해제(대기 1번 승격) — 예외 안전.
    try:
        _wpm_rel = _wc3_path_mutex_release(who, holders=file_holders(p, include_stale=False))
        if _wpm_rel is not None:
            _res["wc3_path_mutex_release"] = _wpm_rel
    except Exception:
        pass
    return _res


def due(apply_changes):
    """해제 시간이 지난 파일을 모아 재잠금한다. --apply 없으면 미리보기만."""
    recs = open_records()
    expired, pending = [], []
    for f, rec in recs.items():
        try:
            dl = datetime.datetime.fromisoformat(rec["deadline"])
        except Exception:
            expired.append((f, rec))
            continue
        (expired if now() >= dl else pending).append((f, rec))

    out = {"ok": True, "applied": bool(apply_changes),
           "expired": [{"file": f, "who": r.get("who"), "why": r.get("why"), "deadline": r.get("deadline")}
                       for f, r in expired],
           "pending": [{"file": f, "minutes_left": round((datetime.datetime.fromisoformat(r["deadline"]) - now()).total_seconds() / 60, 1)}
                       for f, r in pending if r.get("deadline")],
           "results": []}
    if apply_changes:
        for f, r in expired:
            out["results"].append(relock(f, who="auto", why="해제 시간 만료(%s)" % r.get("who")))
    return out


def status():
    recs = open_records()
    rows = []
    for f, r in recs.items():
        left = None
        try:
            left = round((datetime.datetime.fromisoformat(r["deadline"]) - now()).total_seconds() / 60, 1)
        except Exception:
            pass
        rows.append({"file": f, "who": r.get("who"), "why": r.get("why"),
                     "minutes_left": left, "write_open": is_write_open(f),
                     "expired": (left is not None and left <= 0)})
    out = {"ok": True, "open_count": len(rows), "open": rows}
    if rw_split_enabled():
        try:
            _lr = list_reservations()
            out["reservations_count"] = _lr.get("count", 0)
            out["reservations"] = _lr.get("reservations", [])
        except Exception:
            pass
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="핵심 파일 잠금 해제/재잠금 도구")
    sub = ap.add_subparsers(dest="cmd", required=True)

    u = sub.add_parser("unlock", help="잠금 해제 + 사유 기록 + 자동 재잠금 예약")
    u.add_argument("file")
    u.add_argument("--who", default=os.environ.get("USER", "unknown"))
    u.add_argument("--why", required=True)
    u.add_argument("--minutes", type=int, default=DEFAULT_MINUTES)
    u.add_argument("--force", action="store_true", help="다른 일꾼이 쥔 파일도 강제로 연다(기록에 남음)")
    u.add_argument("--lease-token", default="", help="보유 티켓의 lease_token(있으면 일치해야 해제 · 261230 P0-2)")
    u.add_argument("--epoch", default="", help="보유 티켓의 lease_epoch(제시 시 일치해야 해제 · 261230 P0-2)")
    u.add_argument("--contract-keys", default="", help="선택: 계약 키 배열(쉼표 구분, 최대 7종) 기록 + 겹침 경고(차단 없음 · 261230-181)")
    u.add_argument("--expect-sha", default="", help="선택: 지금 파일 내용 sha256(8~64자 hex 접두 가능) — 다르면 상태 변경 없이 거부(롤백 CORE_LOCK_EXPECT_SHA_V1=0)")

    r = sub.add_parser("relock", help="백업·문법검사·해시갱신·444 잠금")
    r.add_argument("file")
    r.add_argument("--who", default=None, help="기본: 활성 쓰기 점유자(없으면 manual)")
    r.add_argument("--why", default="")
    r.add_argument("--expect-sha", default="", help="선택: 재잠금 직전 파일 내용 sha256(8~64자 hex 접두 가능) — 다르면 잠그지 않고 거부(롤백 CORE_LOCK_EXPECT_SHA_V1=0)")

    d = sub.add_parser("due", help="시간 지난 해제를 재잠금")
    d.add_argument("--apply", action="store_true")

    s = sub.add_parser("status", help="지금 열려 있는 파일")
    s.add_argument("--json", action="store_true")

    o = sub.add_parser("is-open", help="유효한 해제 기록이 있으면 rc=0")
    o.add_argument("file")

    rp = sub.add_parser("read-prep", help="읽기 준비: 쓰기·상태 변경 없이 지금 쓸 수 있는지만 본다(비차단)")
    rp.add_argument("file")
    rp.add_argument("--who", default="")
    rp.add_argument("--why", default="")
    rp.add_argument("--json", action="store_true")

    rs = sub.add_parser("reserve", help="쓰기 점유(state_reservation) 획득 — 충돌 시 상태 무변경 거부")
    rs.add_argument("file")
    rs.add_argument("--who", default=os.environ.get("USER", "unknown"))
    rs.add_argument("--why", required=True)
    rs.add_argument("--minutes", type=int, default=DEFAULT_MINUTES)
    rs.add_argument("--contract-keys", default="", help="선택: 계약 키 배열(쉼표 구분, 최대 7종) 기록 + 겹침 경고(차단 없음 · 261230-181)")

    rr = sub.add_parser("release", help="쓰기 점유 해제(점유자 본인 또는 auto)")
    rr.add_argument("file")
    rr.add_argument("--who", default=os.environ.get("USER", "unknown"))
    rr.add_argument("--why", default="")

    rl = sub.add_parser("reservations", help="현재 쓰기 점유 목록(비차단)")
    rl.add_argument("--json", action="store_true")

    rc = sub.add_parser("rtc03-precheck", help="RTC-03 인라인 80줄+ 기준선 초과 사전 점검(기본 경고만)")
    rc.add_argument("files", nargs="*")
    rc.add_argument("--all", action="store_true", help="대시보드 전체 HTML 점검(파일 생략과 같음)")
    rc.add_argument("--json", action="store_true")

    wy = sub.add_parser("wait-or-yield", help="잠금 충돌 시 최대 2회(30초) 확인 후 양보(보류/diff) 권고")
    wy.add_argument("file")
    wy.add_argument("--who", default="")
    wy.add_argument("--tries", type=int, default=WAIT_OR_YIELD_TRIES)
    wy.add_argument("--interval", type=float, default=WAIT_OR_YIELD_INTERVAL)
    wy.add_argument("--json", action="store_true")

    cks = sub.add_parser("contract-keys-selftest", help="contract_keys 정규화·기록·겹침 경고 단위시험(임시 파일만)")
    sub.add_parser("expect-sha-selftest", help="--expect-sha 원자 SHA 가드 단위시험(임시 파일만)")
    sub.add_parser("lease-fence-selftest", help="만료 작업권 fencing 단위시험(임시 파일만)")

    a = ap.parse_args(argv)

    if a.cmd == "contract-keys-selftest":
        res = contract_keys_selftest()
    elif a.cmd == "expect-sha-selftest":
        res = expect_sha_selftest()
    elif a.cmd == "lease-fence-selftest":
        res = lease_fence_selftest()
    elif a.cmd == "unlock":
        res = unlock(a.file, a.who, a.why, a.minutes, force=a.force,
                     lease_token=a.lease_token, epoch=(a.epoch if str(a.epoch).strip() != "" else None),
                     contract_keys=a.contract_keys, expect_sha=a.expect_sha)
    elif a.cmd == "relock":
        _who = a.who
        if _who is None:
            _who = "manual"
            if rw_split_enabled():
                _rr = _active_reservation(_load_reservations().get("reservations") or {}, _norm(a.file))
                if _rr and _rr.get("who"):
                    _who = _rr.get("who")
        res = relock(a.file, _who, a.why, expect_sha=a.expect_sha)
    elif a.cmd == "due":
        res = due(a.apply)
    elif a.cmd == "status":
        res = status()
    elif a.cmd == "read-prep":
        res = read_prep(a.file, who=a.who, why=a.why)
    elif a.cmd == "reserve":
        res = reserve_write(a.file, a.who, a.why, a.minutes, contract_keys=a.contract_keys)
    elif a.cmd == "release":
        res = release_reservation(a.file, who=a.who, why=a.why)
    elif a.cmd == "reservations":
        res = list_reservations()
    elif a.cmd == "rtc03-precheck":
        res = rtc03_precheck(paths=(a.files or None))
    elif a.cmd == "wait-or-yield":
        res = wait_or_yield(a.file, who=a.who, tries=a.tries, interval=a.interval)
    else:
        rec = valid_open(a.file)
        res = {"ok": True, "valid": bool(rec), "record": rec}

    if a.cmd == "unlock" and isinstance(res, dict) and res.get("impact_summary"):
        print(res["impact_summary"], file=sys.stderr)
    print(json.dumps(res, ensure_ascii=False))
    if a.cmd == "is-open":
        return 0 if res.get("valid") else 1
    if a.cmd == "rtc03-precheck":
        return 1 if res.get("status") == "block" else 0
    if a.cmd == "wait-or-yield":
        return 0 if res.get("proceed") else 1
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    sys.exit(main())


# ── 261230 ARCH-R1: Single Control Plane 예약·Fencing 통합 어댑터 ──
def cp_verify_reservation_fence(ticket_id: str, holder: str, target_paths, reserved_paths: dict) -> dict:
    try:
        from zr_modules import control_plane_v1 as _cp_v1
        if not _cp_v1.control_plane_enabled():
            return {"allowed": True, "bypassed": True, "reasons": []}
        return _cp_v1.get_control_plane().check_dispatch(
            ticket_id, holder, target_paths=target_paths, reserved_paths=reserved_paths
        )
    except Exception:
        return {"allowed": True, "bypassed": True, "reasons": []}
