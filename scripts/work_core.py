#!/usr/bin/env python3
"""work_core.py v3.5 — Single 5-stage 0-won standard workflow entrypoint for all Pickles.
Fixes 5 edge-case defects:
  1. Empty-output / missing-artifact recipe with rc=0 cannot pass as DONE.
  2. Boolean False (False == 0 in Python) is never treated as rc == 0.
  3. Non-UI tasks are not blocked by REFS=0 (REFS>0 applies to UI-related targets only).
  4. Secret-pattern inputs are blocked BEFORE invoking preflight/executors.
  5. UI verification (ui_dynamic_gate) failure blocks DONE even in WARN mode.
261227 v3.3 — WIRE 1·2·3 + 4단계 효율 보강 (각 플래그 0 = 1초 롤백):
  - WIRE 1 DONE_CHECK_GATE_V1: done_check_gate() — rc 정확히 int 0 + 비어 있지 않은 artifact_path(빈손 rc=0 차단).
  - WIRE 2 CORE_LOCK_PRECHECK_V1: intake 에 core_lock 상태·design_only(role) 오배정 차단·최근 반복 실패 교훈 1줄 통합.
  - WIRE 3 RECIPE_PREPASS_REAL_V1: prep 이 0토큰 레시피를 먼저 매칭·실행(rc=0 → 슬롯 없이 종결, 모델 슬롯 미개방 건만 절감).
  - verify: touched files 확장자별로만(.py→py_compile, .html/.css/.js→ui_dynamic_gate) 실행.
  - close: work_core_runs 를 티켓별 최신 1건 + 최근 실패 1건만 유지(_archive/ 로 이동, rm 0) · 동일 실패 2회 누적 시 교훈 1줄 기록.
261227 v3.4 — WORK_CORE_REBASE_ONCE_V1 (롤백 0 = 비활성): 지연 패치 0원 자동 재적용 1회.
  - try_rebase_patch_once(target_path, old_snippet, new_snippet) + CLI `rebase-once`
  - exact 1회 → 교체 · 공백/줄 밀림 → 줄 끝 공백 정규화 + 고유 앵커 1곳(trimmed_anchor) · 0곳/2곳+ 모호 → CONFLICT_MANUAL_NEEDED(원본 무손상)
  - .py 는 py_compile 실패 시 즉시 원복(ROLLBACK_SYNTAX_FAIL) · 0o444 → CONFLICT_LOCKED
261227 v3.5 — WORK_CORE_DONE_CRITERIA_V1 (롤백 0 = 비활성): prep 완료기준 선검사.
  - 티켓 본문의 기준 SHA 와 대상 파일 현재 sha256 이 다르면 stale_basis: true.
  - 완료 기준의 안전 읽기 전용 검사(정규식/포함/존재/py_compile — 임의 셸 실행 금지)만으로 충족 확인 → already_resolved: true, slot_needed: false, slot_saved: true.
Rollback switch: WORK_CORE_ENABLED=0 (alias: WORK_CORE_FLOW_V1=0) · WORK_CORE_REBASE_ONCE_V1=0 · WORK_CORE_DONE_CRITERIA_V1=0 · WORK_STAGE_SIGNAL_V1=0(신호등·4칸 단계·통신 3단 자동 스위치 OFF)
261227 v3.6 — WAVE3 4대 폐루프 얇은 배선(combo_wave3_loops.py, 각 ENV=0 롤백):
  - T04 생산성: run 단계(intake/prep/exec/verify/close) 시간 기록 + 병목 Top1 → report.e2e (롤백 WAVE3_E2E_TIMER_V1=0)
  - T44 협업/앱: 실행 결과 + 완료기준 + 검증 묶음 요약 → report.bundle (롤백 WAVE3_BUNDLE_SUMMARY_V1=0)
  - T26·T39 학습: 실패 오류 정규화 압축 / 성공패턴 lessons_work_core.md 1줄 환류('+' 줄) → close.wave3_lesson (롤백 WAVE3_LEARN_LESSON_V1=0)
  - T33 데이터(스냅샷 일관성)는 n100_diag_snapshot.py 에서 호출(롤백 WAVE3_SNAPSHOT_CONSISTENCY_V1=0) · 전체 일괄 롤백 WAVE3_LOOPS_V1=0
261227 gate_fix — WORK_CORE_IMMUNITY_REPLAY_V1: verify 단계에서 state/error_immunity_cases.jsonl 의
  미해결 반례를 실제 ticket·실제 target 파일 기준으로 매칭(스모크/임시파일 반례는 제외)해 먼저 재시험(immunity_recheck)
  → 영수증에 immunity_checked_count 를 기록 · 다시 통과한 반례는 그 줄에 resolved=true 기록 · 재현된 반례는 verify 실패로 막는다.
  새 CLI `immunity-replay`. 롤백: WORK_CORE_IMMUNITY_REPLAY_V1=0.
261227 IDEA-2 — WORK_CORE_RESUME_STEP_V1 (롤백 0): 작업코어 재개 무결성(Restate 원리).
  영수증·intake·verify 에 committed_step(마지막 커밋 단계) + input_rev(티켓 지문 + 대상 파일 sha256) 기록.
  중단 후 재개 시 이미 쓴 lease_token 재사용·같은 입력 중복 실행은 HOLD, 커밋된 단계(prep/exec)는 건너뛰고 이어서 실행.
  롤백: WORK_CORE_RESUME_STEP_V1=0 → 가드 전부 비활성(기존 동작 그대로).
261227 LASTSHOT-2 — BOUNDARY_TRACE3_V1(롤백 0): 영수증에 lease_epoch + artifact_sha256 자동 기록(6경계 3값 연결).
261228 WORK_CORE_PREP_COMMENT_V1 (롤백 0): prep(--no-llm) 완료 시 티켓에 `## 무토큰 사전조사` 5줄을 1회 자동 기록.
  - ① queue.db 0.1초 중복·의존(선행/역의존) ② core_lock.file_holders 보유자 ③ 조사지도·레시피(target_summary·recipe_prepass)
    ④ 최근 실패 교훈 ⑤ 중복 방지 해시(같은 해시면 재기록 스킵) — queue_board.py comment 와 같은 규칙·보드락·원자적 replace.
  - 롤백: WORK_CORE_PREP_COMMENT_V1=0 → 기록 0(파일 무변).
261228 WORK_CORE↔IN_TOTO 영수증 체인 직결 (롤백 IN_TOTO_WORKCORE_WIRE_V1=0):
  stage_close() 영수증 기록부에서 in_toto_receipt_audit.stamp_chain_digest() 를 지연 import 로 호출해
  input_rev(①)·worker(②)·cmd(③)·artifact_sha256(④)·chain_digest(⑤) 5요소 완전 영수증을 만든다.
  run 흐름에서 close 뒤 e2e_record() 가 영수증에 e2e 를 덧붙이면 refinalize_receipt_chain() 으로 지문을 다시 찍는다.
"""
import argparse, datetime, hashlib, importlib.util, json, os, re, shlex, shutil, sqlite3, stat, subprocess, sys, time

HOME = os.path.expanduser("~")
HERMES = os.path.join(HOME, ".hermes")
SCRIPTS = os.path.join(HERMES, "scripts")
STATE = os.path.join(HERMES, "state")
# 261227 fix: 실제 큐는 local_queue/백로그_큐(진행중/대기/완료). 옛 ~/.hermes/projects는 테스트 폴더.
QUEUE_ROOT = os.environ.get("WORK_CORE_QUEUE_ROOT") or os.path.join(HERMES, "local_queue", "백로그_큐")
PROJECTS = QUEUE_ROOT  # 호환 별칭
LEGACY_PROJECTS = os.path.join(HERMES, "projects")
DASHBOARD_DIR = os.path.join(HERMES, "services", "runtime", "dashboard")
QUEUE_DB = os.path.join(STATE, "queue.db")
PREFLIGHT = os.path.join(SCRIPTS, "free_preflight.py")
UI_GATE = os.path.join(SCRIPTS, "ui_dynamic_gate.py")
TEAM_BUS = os.path.join(SCRIPTS, "team_bus.py")
LESSONS_LOG = os.path.join(STATE, "lessons_work_core.md")
CODEX_EXPIRY_DATE = "2027-01-26"
WORK_CORE_RUNS_DIR = os.path.join(STATE, "work_core_runs")
WORK_CORE_ARCHIVE_DIR = os.path.join(WORK_CORE_RUNS_DIR, "_archive")
RECIPE_ENGINE = os.path.join(SCRIPTS, "support_recipes", "recipe_exec_engine.py")
CORE_LOCK_SCRIPT = os.path.join(SCRIPTS, "core_lock.py")
WORKER_STATUS_DIR = os.path.join(HERMES, "worker_status")
VERIFY_AUDIT_GATE = os.path.join(SCRIPTS, "verify_audit_gate.py")  # 261227 부재 확인 → WIRE 1 은 done_check_gate 로 내부 흡수

SECRET_PATTERNS = [
    ("openai_or_api_sk", re.compile(r"\bsk-[A-Za-z0-9_-]{16,}\b")),
    ("github_pat", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{25,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[0-9A-Za-z-]{10,}\b")),
    ("bearer_pk_or_jwt", re.compile(r"\b(?:Bearer\s+[A-Za-z0-9._-]{16,}|pk_[0-9a-f]{12,})\b", re.IGNORECASE)),
    ("private_key_pem", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----")),
]


def is_enabled():
    return os.getenv("WORK_CORE_ENABLED", "1") != "0" and os.getenv("WORK_CORE_FLOW_V1", "1") != "0"


def flag_on(name):
    """261227 WIRE 플래그 — 기본 1(켬), 0/false/off/no 면 즉시 롤백."""
    return os.getenv(name, "1").strip().lower() not in ("0", "false", "off", "no")


# ══════════════════ 261227 IDEA-2: 작업코어 재개 무결성 (Restate 원리) ══════════════════
#   롤백: WORK_CORE_RESUME_STEP_V1=0(또는 false/off/no) → 이 가드 전부 비활성 · 기존 동작 그대로.
#   - 영수증(work_core_runs/run_*.json)과 intake/verify 결과에 committed_step(마지막 커밋 단계) + input_rev(티켓 본문 + 대상 파일 sha256) 기록.
#   - 중단 후 재개 시 같은 티켓의 직전 영수증과 대조:
#       · 이미 쓰인 lease_token 재사용(승계) → HOLD(stale_lease_token_reused)
#       · 같은 input_rev 가 이미 verify 통과로 커밋됨 → HOLD(duplicate_committed_step) — 중복 실행 0
#       · input_rev 가 같으면 커밋된 단계(prep/exec)를 건너뛰고 이어서 실행(resume_from · skip_steps)
#       · input_rev 가 바뀜 → 새 작업으로 처음부터
#   - HOLD 시 새 영수증을 쓰지 않아(기존 커밋 영수증 보존) 감사 기록은 state/work_core_resume_holds.jsonl 에 남긴다.
RESUME_STEPS = ("intake", "prep", "exec", "verify")
RESUME_HOLDS_LOG = os.path.join(STATE, "work_core_resume_holds.jsonl")
_RESUME_TICKET_VOLATILE_RE = re.compile(
    r"^(status|leased_by|claimed_by|claimed_at|lease_until|reclaim_asked_at|lease_token|updated_at|completed_at|done_at)\s*:", re.I)
_RESUME_TICKET_LOG_LINE_RE = re.compile(r"^\s*[-*]\s*\d{4}-\d{2}-\d{2}[T ]")
_RESUME_TICKET_COMMENT_HEAD_RE = re.compile(r"^##\s*(댓글|로그|진행\s*기록|의견|완료)")


def resume_step_enabled():
    """롤백: WORK_CORE_RESUME_STEP_V1=0 → 재개 무결성 가드 끔(기존 동작 그대로)."""
    return flag_on("WORK_CORE_RESUME_STEP_V1")


def resume_ticket_fingerprint(ticket):
    """티켓 본문 지문 — 클레임으로 바뀌는 필드(claimed_by·lease_token·로그·댓글)는 빼서 재개 사이에 안정적."""
    tid = str(ticket or "").strip()
    text = _find_ticket_text(tid) if tid else ""
    if not text:
        return {"ticket_sha256": hashlib.sha256(("ticket:" + tid).encode("utf-8")).hexdigest(), "ticket_found": False}
    lines = text.replace("\r\n", "\n").split("\n")
    i, stable = 0, []
    if lines and lines[0].strip() == "---":
        i = 1
        while i < len(lines) and lines[i].strip() != "---":
            ln = lines[i]
            if not _RESUME_TICKET_VOLATILE_RE.match(ln.strip()):
                stable.append(ln.strip())
            i += 1
        i += 1
    body = []
    for ln in lines[i:]:
        s = ln.strip()
        if _RESUME_TICKET_COMMENT_HEAD_RE.match(s):
            break
        if _RESUME_TICKET_LOG_LINE_RE.match(ln):
            continue
        body.append(ln.rstrip())
    canon = "\n".join(stable) + "\n--\n" + "\n".join(body).strip()
    return {"ticket_sha256": hashlib.sha256(canon.encode("utf-8", "ignore")).hexdigest(), "ticket_found": True}


def _resume_file_sha(path):
    ep = os.path.expanduser(str(path).strip())
    try:
        if not ep or not os.path.isfile(ep):
            return "missing"
        h = hashlib.sha256()
        with open(ep, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception as e:
        return "error:" + type(e).__name__


def _resume_norm_paths(paths):
    out = []
    for p in paths or []:
        s = str(p or "").strip()
        if not s:
            continue
        ep = os.path.expanduser(s)
        try:
            ep = os.path.realpath(ep)
        except Exception:
            pass
        if ep not in out:
            out.append(ep)
    return sorted(out)


def compute_input_rev(ticket="", paths=None):
    """input_rev = sha256(안정화한 티켓 지문 + 대상 파일들의 현재 내용). 같은 입력이면 항상 같은 값."""
    tid = str(ticket or "").strip()
    fp = resume_ticket_fingerprint(tid) if tid else {"ticket_sha256": hashlib.sha256(b"").hexdigest()}
    files = {}
    for p in _resume_norm_paths(paths):
        files[p] = _resume_file_sha(p)
    canon = json.dumps({"ticket_id": tid, "ticket_sha256": fp["ticket_sha256"], "files": files},
                       sort_keys=True, ensure_ascii=False)
    return {"input_rev": "sha256:" + hashlib.sha256(canon.encode("utf-8")).hexdigest(),
            "ticket_sha256": fp["ticket_sha256"], "files": files, "input_paths": sorted(files.keys())}


def _resume_receipts_for_ticket(ticket):
    """work_core_runs 에서 이 티켓의 영수증을 최신(파일명 역순)부터 읽는다. 손상 파일은 건너뛴다."""
    tid = str(ticket or "").strip()
    out = []
    if not tid or not os.path.isdir(WORK_CORE_RUNS_DIR):
        return out
    try:
        names = sorted((n for n in os.listdir(WORK_CORE_RUNS_DIR)
                        if n.startswith("run_") and n.endswith(".json")), reverse=True)
    except Exception:
        return out
    for n in names:
        p = os.path.join(WORK_CORE_RUNS_DIR, n)
        try:
            with open(p, encoding="utf-8", errors="ignore") as fh:
                d = json.load(fh)
        except Exception:
            continue
        if not isinstance(d, dict) or str(d.get("ticket") or "").strip() != tid:
            continue
        out.append({"name": n, "path": p, "data": d})
    return out


def _resume_prior_tokens(receipts):
    toks = []
    for r in receipts or []:
        d = r.get("data") or {}
        for t in (d.get("lease_token"), (d.get("resume") or {}).get("previous_lease_token")):
            t = str(t or "").strip()
            if t and t not in toks:
                toks.append(t)
        pt = str((d.get("resume") or {}).get("lease_token") or "").strip()
        if pt and pt not in toks:
            toks.append(pt)
    return toks


def _resume_log_hold(ticket, phase, guard):
    try:
        os.makedirs(os.path.dirname(RESUME_HOLDS_LOG), exist_ok=True)
        rec = {"at": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "ticket": str(ticket or ""), "phase": phase,
               "verdict": "HOLD", "reason": (guard or {}).get("reason"),
               "lease_token": (guard or {}).get("lease_token") or "",
               "previous_receipt": (guard or {}).get("previous_receipt"),
               "input_rev": (guard or {}).get("input_rev"),
               "previous_input_rev": (guard or {}).get("previous_input_rev")}
        with open(RESUME_HOLDS_LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception:
        pass


def resume_guard(ticket="", lease_token="", paths=None, phase="intake"):
    """재개 무결성 가드 — verdict: FRESH | RESUME_OK | HOLD.
    구 lease_token 재사용·이미 커밋된 같은 입력의 중복 실행은 HOLD(중복 실행 0)."""
    res = {"enabled": resume_step_enabled(), "phase": phase}
    tid = str(ticket or "").strip()
    if not res["enabled"]:
        res.update({"skipped": True, "reason": "WORK_CORE_RESUME_STEP_V1=0"})
        return res
    cur_tok = extract_lease_token(tid, lease_token) if tid else str(lease_token or "").strip()
    given_paths = [p for p in (paths or []) if str(p or "").strip()]
    receipts = _resume_receipts_for_ticket(tid) if tid else []
    if not receipts:
        rev = compute_input_rev(tid, given_paths)
        res.update({"verdict": "FRESH", "reason": "no_prior_receipt", "input_rev": rev["input_rev"],
                    "input_paths": rev["input_paths"], "lease_token": cur_tok})
        return res
    prev = receipts[0]
    pd = prev.get("data") or {}
    prev_step = str(pd.get("committed_step") or "").strip()
    prev_rev = str(pd.get("input_rev") or "").strip()
    prev_tok = str(pd.get("lease_token") or "").strip()
    eff_paths = given_paths or list(pd.get("input_paths") or [])
    rev = compute_input_rev(tid, eff_paths)
    cur_rev = rev["input_rev"]
    same_rev = bool(prev_rev and cur_rev == prev_rev)
    prev_verify_ok = bool((pd.get("verify") or {}).get("ok") is True or str(pd.get("outcome") or "") == "CANDIDATE_DONE")
    prior_tokens = _resume_prior_tokens(receipts)
    res.update({"previous_receipt": prev["name"], "previous_committed_step": prev_step or None,
                "previous_lease_token_present": bool(prev_tok), "input_rev": cur_rev,
                "previous_input_rev": prev_rev or None, "input_same": same_rev,
                "input_paths": rev["input_paths"], "lease_token": cur_tok})
    if not prev_step:
        res.update({"verdict": "FRESH", "reason": "prior_receipt_without_committed_step"})
        return res
    # 1) 이전에 쓰인 lease_token 재사용(승계) 차단
    if cur_tok and cur_tok in prior_tokens:
        res.update({"verdict": "HOLD", "hold": True, "reason": "stale_lease_token_reused"})
        return res
    # 2) verify 재개인데 새 lease_token 이 없으면 HOLD (이전 토큰이 비어 있던 영수증은 예외)
    if not cur_tok and prev_tok and phase == "verify":
        res.update({"verdict": "HOLD", "hold": True, "reason": "lease_token_required_for_resume"})
        return res
    # 3) 이미 verify 통과로 커밋된 같은 입력 → 중복 실행 차단
    if prev_step == "verify" and prev_verify_ok and same_rev:
        res.update({"verdict": "HOLD", "hold": True, "reason": "duplicate_committed_step"})
        return res
    # 4) 입력이 바뀌면 새 작업으로 처음부터
    if not same_rev:
        res.update({"verdict": "FRESH", "reason": "input_changed_after_commit", "input_changed": True})
        return res
    # 5) 커밋된 단계 다음부터 재개 — 이미 커밋된 단계는 건너뛰어 중복 실행 0
    if prev_step == "verify":
        skip, next_step = ["prep", "exec"], "verify"
    elif prev_step == "exec":
        skip, next_step = ["prep", "exec"], "verify"
    elif prev_step == "prep":
        skip, next_step = ["prep"], "exec"
    else:
        skip, next_step = [], "prep"
    res.update({"verdict": "RESUME_OK", "reason": "resume_from_committed_step",
                "resume_from": prev_step, "next_step": next_step, "skip_steps": skip})
    return res


def _resume_stamp_receipt(report):
    """영수증에 committed_step(마지막 커밋 단계) + input_rev 를 기록(없을 때)."""
    if not resume_step_enabled() or not isinstance(report, dict):
        return report
    try:
        steps = [s for s in RESUME_STEPS if report.get(s)]
        if steps:
            report["committed_step"] = steps[-1]
        elif not report.get("committed_step"):
            report["committed_step"] = "intake"
        if not report.get("input_rev"):
            paths = list(report.get("input_paths") or [])
            if not paths:
                for c in ((report.get("verify") or {}).get("checks") or []):
                    t = c.get("target")
                    if t and t not in paths:
                        paths.append(t)
            rev = compute_input_rev(report.get("ticket") or "", paths)
            report["input_rev"] = rev["input_rev"]
            report.setdefault("input_paths", rev["input_paths"])
    except Exception:
        pass
    return report


# ══════════════════ 261227-361: 81·85·90·161·S45·S60 — 최소 반례 누적 · dry-run 가드 · git bisect 보조 ══════════════════
#  85  dry-run 가드: --dry-run / WORK_CORE_DRY_RUN=1 이면 하위 쓰기·재시작 명령을 실행하지 않는다(롤백 WORK_CORE_DRY_RUN_GUARD_V1=0).
#  81·161·S60: verify 실패 시 최소 반례(ticket·target·reason) 1개로 축소해 state/error_immunity_cases.jsonl 에 누적
#              (롤백 WORK_CORE_IMMUNITY_CASES_V1=0, S45: ok=True 결과는 절대 기록 안 함).
#  90  git bisect 보조: scripts git 리포 정상/실패 커밋 비교 `bisect_compare_commits()` + CLI bisect-compare
#              (롤백 WORK_CORE_BISECT_HELPER_V1=0).
IMMUNITY_CASES = os.path.join(STATE, "error_immunity_cases.jsonl")
_DRY_RUN_ACTIVE = False


def dry_run_on():
    """--dry-run 또는 WORK_CORE_DRY_RUN=1 이면 하위 쓰기·재시작 차단 가드(85)가 켜진다."""
    return bool(_DRY_RUN_ACTIVE) or os.environ.get("WORK_CORE_DRY_RUN", "").strip().lower() in ("1", "true", "on", "yes")


def _dry_run_guard_on():
    """롤백: WORK_CORE_DRY_RUN_GUARD_V1=0 → --dry-run 이어도 차단 없이 예전처럼 실행."""
    return flag_on("WORK_CORE_DRY_RUN_GUARD_V1")


_WRITE_BASENAMES = {"rm", "mv", "cp", "chmod", "chown", "tee", "dd", "truncate", "touch", "mkdir", "ln", "install", "rsync"}
_RESTART_BASENAMES = {"kill", "pkill", "killall", "reboot", "shutdown", "poweroff", "halt"}
_RESTART_RE = re.compile(r"\b(?:systemctl|service)\b.*\b(?:restart|start|stop|reload|try-restart|enable|disable|daemon-reload|mask|unmask)\b")


def _dry_run_guard(cmd):
    """85: dry-run 이면 하위 쓰기·재시작 명령을 실행하지 않고 차단 사유(문자열)를 돌려준다. None=허용."""
    if not (dry_run_on() and _dry_run_guard_on()):
        return None
    parts = [str(x) for x in (cmd if isinstance(cmd, (list, tuple)) else [cmd])]
    joined = " ".join(parts)
    base = os.path.basename(parts[0]) if parts else ""
    if base in _WRITE_BASENAMES:
        return "write_binary:" + base
    if base in _RESTART_BASENAMES:
        return "restart_binary:" + base
    if _RESTART_RE.search(joined):
        return "service_restart"
    if base.startswith("python") and "py_compile" in parts:
        return "py_compile_writes_pyc"
    if any(os.path.basename(p) in ("deploy.py", "deploy.sh") for p in parts):
        return "deploy_script"
    if any(os.path.basename(p) == "core_lock.py" for p in parts) and any(x in parts for x in ("unlock", "relock", "due")):
        return "core_lock_mutation"
    if any(os.path.basename(p) == "queue_board.py" for p in parts) and any(x in parts for x in ("done", "claim", "add", "return", "hold", "move")):
        return "queue_board_mutation"
    if any(os.path.basename(p) == "team_bus.py" for p in parts) and "send" in parts:
        return "team_bus_send"
    return None


def _immunity_cases_on():
    """롤백: WORK_CORE_IMMUNITY_CASES_V1=0 → verify 실패 최소 반례 누적 안 함."""
    return flag_on("WORK_CORE_IMMUNITY_CASES_V1")


def _minimal_counterexample(target, res):
    """81: 실패한 검사 중 핵심 실패 1개만 남겨 최소 반례(tool·target·reason)로 축소한다.
    (done_check_gate·artifact_check 같은 부수 검사보다 실제 내용 검사 실패를 우선한다.)"""
    fails = [c for c in (res.get("checks") or []) if isinstance(c, dict) and not c.get("ok")]
    if fails:
        core = [c for c in fails if str(c.get("tool") or "") not in ("done_check_gate", "artifact_check", "immunity_recheck")]
        c = (core or fails)[0]
        reason = c.get("reason") or c.get("err") or ("%s rc=%s" % (c.get("tool") or "check", c.get("rc")))
        return {"tool": str(c.get("tool") or "check"), "target": str(c.get("target") or target or ""),
                "reason": str(reason)[:200]}
    reason = str(res.get("reason") or "verify_failed")
    return {"tool": "", "target": str(target or ""), "reason": reason[:200]}


def record_immunity_case(ticket, target, res, source="work_core.verify"):
    """161·S60: verify 실패 시 최소 반례(ticket·target·reason)를 error_immunity_cases.jsonl 에 자동 누적.
    S45: ok=True(가짜 PASS)인 결과는 기록하지 않는다. 동일 반례가 300초 안에 연달아 오면 중복 기록 0."""
    if not _immunity_cases_on():
        return {"recorded": False, "skipped": True, "reason": "WORK_CORE_IMMUNITY_CASES_V1=0"}
    if res.get("ok") or res.get("skipped"):
        return {"recorded": False, "skipped": True, "reason": "not_a_failure"}
    if dry_run_on() and _dry_run_guard_on():
        return {"recorded": False, "skipped": True, "reason": "dry_run_no_write"}
    minimal = _minimal_counterexample(target, res)
    tkt = str(ticket or "").strip()
    rec = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "ticket": tkt,
           "target": str(minimal.get("target") or target or ""), "reason": str(minimal.get("reason") or ""),
           "tool": minimal.get("tool") or "", "mode": str(res.get("mode") or ""), "source": source}
    prior_same = 0
    last_same_ts = 0.0
    try:
        if os.path.isfile(IMMUNITY_CASES):
            with open(IMMUNITY_CASES, encoding="utf-8", errors="ignore") as fh:
                for ln in fh:
                    try:
                        old = json.loads(ln)
                    except Exception:
                        continue
                    if (str(old.get("ticket") or "") == tkt and str(old.get("target") or "") == rec["target"]
                            and str(old.get("reason") or "") == rec["reason"]):
                        prior_same += 1
                        try:
                            last_same_ts = max(last_same_ts, float(old.get("ts_epoch") or 0))
                        except (TypeError, ValueError):
                            pass
    except Exception:
        pass
    rec["recurred"] = prior_same
    rec["ts_epoch"] = int(time.time())
    if prior_same and (rec["ts_epoch"] - last_same_ts) < 300:
        return {"recorded": False, "deduped": True, "case": rec, "file": IMMUNITY_CASES}
    try:
        os.makedirs(os.path.dirname(IMMUNITY_CASES), exist_ok=True)
        with open(IMMUNITY_CASES, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return {"recorded": True, "case": rec, "file": IMMUNITY_CASES}
    except Exception as e:
        return {"recorded": False, "error": str(e)[:160], "case": rec}


def _immunity_record_on_verify(res, ticket, target):
    """161·S60: verify 실패 결과에 최소 반례 자동 누적 결과를 붙여 돌려준다(성공이면 그냥 통과)."""
    try:
        if res.get("ok") or res.get("skipped"):
            return res
        _bad = [c for c in (res.get("checks") or []) if isinstance(c, dict) and not c.get("ok")]
        if _bad and all(str(c.get("tool") or "") == "immunity_recheck" for c in _bad):
            # 261227 gate_fix: 반례 재시험 재현은 이미 기록된 원 반례로 충분 — immunity_recheck 반례를 또 쌓지 않는다.
            return res
        rec = record_immunity_case(ticket, target, res)
        if rec is not None:
            res["immunity_case"] = rec
    except Exception as e:  # 면역 기록 실패가 검증 결과를 바꾸지 않는다
        res["immunity_case"] = {"recorded": False, "error": type(e).__name__}
    return res


def _immunity_replay_on():
    """롤백: WORK_CORE_IMMUNITY_REPLAY_V1=0 → verify 단계 반례 자동 재시험(immunity_recheck) 생략."""
    return flag_on("WORK_CORE_IMMUNITY_REPLAY_V1")


def _immunity_cases_path():
    return os.environ.get("WORK_CORE_IMMUNITY_CASES_PATH") or IMMUNITY_CASES


def _immunity_is_smoke_case(case):
    """스모크/테스트 반례(261227-361-SMOKE 등)·임시경로(/tmp, ~/.hermes/tmp)는 실제 티켓을 막지 않는다."""
    tkt = str(case.get("ticket") or "").strip().upper()
    if any(x in tkt for x in ("SMOKE", "CANARY", "-TEST", "_TEST")):
        return True
    tgt = str(case.get("target") or "")
    if "/.hermes/tmp/" in tgt or tgt.startswith("/tmp/") or "/slot1_" in tgt:
        return True
    return False


def _immunity_norm_path(raw):
    p = str(raw or "").strip()
    if not p:
        return ""
    p = os.path.expanduser(p)
    if not os.path.isabs(p):
        for base in (SCRIPTS, DASHBOARD_DIR):
            cand = os.path.join(base, p)
            if os.path.exists(cand):
                p = cand
                break
    try:
        return os.path.realpath(p)
    except Exception:
        return os.path.abspath(p)


def _immunity_replay_one(case):
    """반례 1건을 지금 상태로 다시 검사: resolved(이제 통과) / still_failing(재현) / skipped(재시험 불가)."""
    tool = str(case.get("tool") or "").strip()
    tgt = os.path.expanduser(str(case.get("target") or "").strip())
    if dry_run_on() and _dry_run_guard_on():
        return {"replay": "skipped", "reason": "dry_run_no_write"}
    if tool == "py_compile" and tgt.endswith(".py") and os.path.isfile(tgt):
        try:
            with open(tgt, "rb") as fh:
                src = fh.read()
            compile(src, tgt, "exec")  # py_compile 과 같은 문법 판정(파일 쓰기 0)
            return {"replay": "resolved", "tool": tool, "target": tgt}
        except SyntaxError as e:
            return {"replay": "still_failing", "tool": tool, "target": tgt, "reason": ("SyntaxError: %s" % e)[:160]}
        except Exception as e:
            return {"replay": "skipped", "tool": tool, "target": tgt, "reason": type(e).__name__}
    if tool == "gitleaks" and os.path.isfile(tgt) and shutil.which("gitleaks"):
        try:
            r = subprocess.run([shutil.which("gitleaks"), "detect", "--no-git", "--source", tgt, "--exit-code", "1"],
                               capture_output=True, text=True, timeout=25)
            if r.returncode == 0:
                return {"replay": "resolved", "tool": tool, "target": tgt}
            return {"replay": "still_failing", "tool": tool, "target": tgt, "reason": "gitleaks rc=%s" % r.returncode}
        except Exception as e:
            return {"replay": "skipped", "tool": tool, "target": tgt, "reason": type(e).__name__}
    return {"replay": "skipped", "tool": tool or "?", "target": tgt, "reason": "unreplayable_tool_or_missing_target"}


def immunity_recheck(ticket="", targets=None, all_cases=False):
    """쌓인 반례(error_immunity_cases.jsonl)를 지금 상태로 재시험한다(immunity_recheck).
    - 실제 티켓·실제 파일 경로 기준으로만 매칭(스모크/임시파일 반례 제외 → 정상 티켓이 영원히 막히지 않음).
    - 통과한 반례는 그 줄에 resolved=true·resolved_at 를 기록(임시파일 쓰기 후 원자적 교체).
    - 롤백: WORK_CORE_IMMUNITY_REPLAY_V1=0 → skipped.
    """
    path = _immunity_cases_path()
    out = {"enabled": True, "tool": "immunity_recheck", "checked_count": 0, "replayed": 0,
           "resolved": [], "still_failing": [], "skipped": [], "file": path}
    if not _immunity_replay_on():
        out.update({"enabled": False, "skipped": True, "reason": "WORK_CORE_IMMUNITY_REPLAY_V1=0"})
        return out
    if not os.path.isfile(path):
        return out
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            raw_lines = fh.read().splitlines()
    except Exception as e:
        out["error"] = type(e).__name__
        return out
    tset = {_immunity_norm_path(x) for x in (targets or []) if str(x or "").strip()}
    tset.discard("")
    tkt = str(ticket or "").strip()
    changed = False
    new_lines = list(raw_lines)
    for i, ln in enumerate(raw_lines):
        if not ln.strip():
            continue
        try:
            case = json.loads(ln)
        except Exception:
            continue
        if not isinstance(case, dict):
            continue
        if _immunity_is_smoke_case(case) or case.get("resolved"):
            continue
        ct = str(case.get("ticket") or "").strip()
        ctgt = _immunity_norm_path(case.get("target"))
        is_match = bool(all_cases)
        if not is_match:
            if tkt and ct and ct == tkt:
                is_match = True
            elif ctgt and ctgt in tset:
                is_match = True
        if not is_match:
            continue
        rr = _immunity_replay_one(case)
        out["checked_count"] += 1
        item = {"ticket": ct, "target": str(case.get("target") or ""),
                "tool": str(case.get("tool") or ""), "reason": str(case.get("reason") or "")[:120]}
        st = rr.get("replay")
        if st == "resolved":
            out["replayed"] += 1
            out["resolved"].append(item)
            case["resolved"] = True
            case["resolved_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            case["resolved_by"] = "immunity_recheck"
            new_lines[i] = json.dumps(case, ensure_ascii=False)
            changed = True
        elif st == "still_failing":
            out["replayed"] += 1
            item["replay_reason"] = str(rr.get("reason") or "")[:160]
            out["still_failing"].append(item)
        else:
            item["skip_reason"] = str(rr.get("reason") or "")
            out["skipped"].append(item)
    if changed and not (dry_run_on() and _dry_run_guard_on()):
        try:
            tmp = path + ".tmp.%d" % os.getpid()
            with open(tmp, "w", encoding="utf-8") as fh:
                fh.write("\n".join(new_lines) + "\n")
            try:
                os.chmod(tmp, stat.S_IMODE(os.stat(path).st_mode))
            except Exception:
                pass
            os.replace(tmp, path)
            out["resolved_written"] = True
        except Exception as e:
            out["error"] = "write:" + type(e).__name__
            out["resolved_written"] = False
    return out


def _immunity_replay_on_verify(res, ticket, target, touched=None):
    """verify 단계: 반례 자동 재시험 결과를 붙인다. 재현(still_failing)이면 verify 실패로 막는다.
    영수증에는 res['immunity_checked_count'] 로 남는다. 롤백: WORK_CORE_IMMUNITY_REPLAY_V1=0."""
    if not _immunity_replay_on() or res.get("skipped"):
        return res
    try:
        targets = [x for x in ([target] + list(touched or [])) if str(x or "").strip()]
        rr = immunity_recheck(ticket=ticket, targets=targets)
        res["immunity_checked_count"] = int(rr.get("checked_count") or 0)
        res["immunity_recheck"] = {k: (rr.get(k) if k not in ("resolved", "still_failing", "skipped")
                                       else (rr.get(k) or [])[:5]) for k in
                                   ("enabled", "checked_count", "replayed", "resolved", "still_failing", "skipped", "file")}
        if rr.get("still_failing"):
            res.setdefault("checks", []).append({
                "tool": "immunity_recheck", "ok": False, "checked": rr.get("checked_count"),
                "still_failing": len(rr.get("still_failing")), "detail": rr.get("still_failing")[:3]})
            res["ok"] = False
        elif rr.get("checked_count"):
            res.setdefault("checks", []).append({
                "tool": "immunity_recheck", "ok": True, "checked": rr.get("checked_count"),
                "resolved": len(rr.get("resolved") or []), "skipped": len(rr.get("skipped") or [])})
    except Exception as e:  # 재시험이 검증 결과를 망가뜨리지 않는다
        res["immunity_checked_count"] = 0
        res["immunity_recheck"] = {"error": type(e).__name__}
    return res


def bisect_compare_commits(good, bad, path="", test_cmd=""):
    """90: ~/.hermes/scripts git 리포에서 정상(good)/실패(bad) 커밋을 비교해
    범위 커밋·경로 diff·git bisect run 계획을 돌려준다(읽기 전용 — 리포를 바꾸지 않는다).
    롤백: WORK_CORE_BISECT_HELPER_V1=0."""
    out = {"ok": False, "tool": "git_bisect_helper", "repo": SCRIPTS, "good": good, "bad": bad,
           "path": path or "", "commits": [], "count": 0, "diff_stat": "", "bisect_plan": ""}
    if not flag_on("WORK_CORE_BISECT_HELPER_V1"):
        out.update({"skipped": True, "reason": "WORK_CORE_BISECT_HELPER_V1=0"})
        return out
    if not good or not bad:
        out["reason"] = "good_and_bad_required"
        return out

    def _git(*gargs):
        try:
            r = subprocess.run(["git", "-C", SCRIPTS, *gargs], capture_output=True, text=True, timeout=20)
            return r.returncode, (r.stdout or "").strip(), (r.stderr or "").strip()
        except Exception as e:
            return 1, "", str(e)

    rc, o, e = _git("rev-parse", "--is-inside-work-tree")
    if rc != 0 or o != "true":
        out["reason"] = "not_a_git_repo: " + (e or o)[:120]
        return out
    rc, o, e = _git("rev-list", "--count", "%s..%s" % (good, bad))
    if rc != 0:
        out["reason"] = "bad_range: " + (e or o)[:160]
        return out
    try:
        out["count"] = int(o or 0)
    except ValueError:
        out["count"] = 0
    largs = ["log", "--oneline", "--no-decorate", "%s..%s" % (good, bad)]
    if path:
        largs += ["--", path]
    rc, o, e = _git(*largs)
    out["commits"] = [ln for ln in (o or "").splitlines() if ln.strip()][:50]
    rc, o, e = _git("diff", "--stat", "%s..%s" % (good, bad), "--", path or ".")
    out["diff_stat"] = (o or "")[-800:]
    bc = ("git -C %s bisect run %s" % (SCRIPTS, test_cmd)) if test_cmd else ("git -C %s bisect run <test_cmd>" % SCRIPTS)
    out["bisect_plan"] = "git -C %s bisect start %s %s && %s && git -C %s bisect reset" % (SCRIPTS, bad, good, bc, SCRIPTS)
    out["ok"] = True
    return out




# ---------- 261227 WORK_STAGE_SIGNAL_V1: 작업코어 문턱(intake/prep/verify/close) ↔ 통신 3단 자동 스위치 + 대시보드 신호등 ----------
# 롤백: WORK_STAGE_SIGNAL_V1=0 → 상태파일 쓰기·팀버스 발송 0 (기존과 100% 동일).
#  · 4칸: ■□□□ 시작(intake) → ■■□□ 준비(prep) → ■■■□ 검사(verify) → ■■■■ 완료(close, 성공)
#  · 신호등: 🟢 진행(green) · 🟡 주의(오래 멈춤, 대시보드가 시간으로 판정) · 🟠 휴식(limit_locks/한도대기)
#            🔴 막힘(충돌·오류) · ⚪ 대기/완료(gray)
#  · 상태(티켓|단계|빛)가 실제로 바뀐 경우에만 team_bus 로 1통(반복 수다 0).
#    green 은 kind=progress → 받는 쪽(team_bus TB_SIGNAL_HOOK_V1)이 worker_status last_seen(살아 있음) 갱신.
#    막힘·휴식·완료는 kind=info → 적재만(깨우기·토큰 0).
STAGE_SIGNAL_STATE = os.path.join(STATE, "work_stage_lights.json")
STAGE_SIGNAL_DASH = os.path.join(DASHBOARD_DIR, "stage_lights.json")
STAGE_SIGNAL_SQ = {0: "□□□□", 1: "■□□□", 2: "■■□□", 3: "■■■□", 4: "■■■■"}
STAGE_SIGNAL_EMOJI = {"green": "🟢", "yellow": "🟡", "orange": "🟠", "red": "🔴", "gray": "⚪"}


def _stage_signal_norm_worker(v):
    """lease_token('muse_4:527257:9f5e…')·표시 이름에서 일꾼 ID만."""
    w = str(v or "").strip().lower()
    if not w:
        return ""
    if ":" in w:
        w = w.split(":", 1)[0].strip()
    return w


def _stage_signal_worker(ticket, hint=""):
    """지금 이 티켓을 쥔 일꾼(진행중 티켓 claimed_by) 1순위 → 명시 힌트 → WORK_CORE_WORKER.
    (티켓에 남은 옛 lease_token 은 이전 담당자 이름일 수 있어 1순위로 쓰지 않는다.)"""
    w = ""
    if ticket:
        try:
            w = _stage_signal_norm_worker(check_active_lease(ticket))
        except Exception:
            w = ""
    if not w:
        w = _stage_signal_norm_worker(hint) or _stage_signal_norm_worker(os.environ.get("WORK_CORE_WORKER", ""))
    return w


def _stage_signal_resting(worker):
    """한도 잠금(limit_locks.json 유효) 또는 상태파일이 한도 대기면 → 🟠 휴식."""
    w = _stage_signal_norm_worker(worker)
    if not w:
        return False
    try:
        with open(os.path.join(STATE, "limit_locks.json"), encoding="utf-8") as fh:
            d = json.load(fh)
        rec = d.get(w) if isinstance(d, dict) else None
        if isinstance(rec, dict) and float(rec.get("until_ts") or 0) > time.time():
            return True
    except Exception:
        pass
    try:
        with open(os.path.join(WORKER_STATUS_DIR, w + ".json"), encoding="utf-8") as fh:
            st = json.load(fh)
        if str(st.get("status") or "").strip().lower() in ("limit_waiting", "near_limit", "human"):
            return True
    except Exception:
        pass
    return False


def _stage_signal_classify(stage, res):
    """(step, stage_kr, light, light_kr, note) — 정직한 4칸 + 신호등 색."""
    res = res if isinstance(res, dict) else {}
    if stage == "intake":
        if res.get("blocked") or res.get("ok") is False:
            return 1, "시작", "red", "막힘", str(res.get("reason") or "blocked")[:60]
        return 1, "시작", "green", "진행", ""
    if stage == "prep":
        if res.get("blocked") or res.get("error") or res.get("ok") is False:
            return 2, "준비", "red", "막힘", str(res.get("reason") or res.get("error") or ("rc=%s" % res.get("rc")))[:60]
        return 2, "준비", "green", "진행", ""
    if stage == "verify":
        if res.get("ok"):
            return 3, "검사", "green", "진행", ""
        return 3, "검사", "red", "막힘", str(res.get("reason") or "verify_failed")[:60]
    if stage == "close":
        if _is_failure_report(res):
            for sub in ("verify", "prep", "intake"):
                if isinstance(res.get(sub), dict) and res.get(sub):
                    step, kr, light, light_kr, note = _stage_signal_classify(sub, res.get(sub))
                    break
            else:
                step, kr, light, light_kr, note = 1, "시작", "red", "막힘", ""
            if light == "green":
                _out = str(res.get("outcome") or "")
                if _out in ("HOLD", "NEED_AI"):
                    light, light_kr, note = "yellow", "주의", _out[:40]
                else:
                    light, light_kr = "red", "막힘"
                    note = str(_out or res.get("status") or note or "blocked")[:40]
            return step, kr, light, light_kr, note
        return 4, "완료", "gray", "완료", ""
    return 0, "", "gray", "대기", ""


def _stage_signal_write(path, data):
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = "%s.tmp.%d" % (path, os.getpid())
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(data, ensure_ascii=False, indent=1))
        os.replace(tmp, path)
        return True
    except Exception:
        return False


def _stage_signal_update(rec, sig):
    """flock 안에서 read-modify-write. 반환 (changed, should_send).
    · 같은 상태(sig)면 아무것도 안 씀 → (False, False).
    · 상태가 바뀌어도 같은 티켓에서 이미 보낸 적 있는 (단계,빛)이면 상태만 갱신하고 발송 생략(반복 수다 0)."""
    import fcntl
    lockp = STAGE_SIGNAL_STATE + ".flock"
    try:
        os.makedirs(os.path.dirname(STAGE_SIGNAL_STATE), exist_ok=True)
        fd = os.open(lockp, os.O_CREAT | os.O_RDWR, 0o664)
    except OSError:
        fd = None
    try:
        if fd is not None:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX)
            except OSError:
                pass
        st = {}
        try:
            with open(STAGE_SIGNAL_STATE, encoding="utf-8") as fh:
                st = json.load(fh) or {}
        except Exception:
            st = {}
        workers = st.get("workers") if isinstance(st.get("workers"), dict) else {}
        prev = workers.get(rec.get("worker")) if isinstance(workers.get(rec.get("worker")), dict) else {}
        if prev.get("sig") == sig:
            return False, False
        prev_sent = prev.get("sent_sigs") if isinstance(prev.get("sent_sigs"), list) else []
        if str(prev.get("ticket") or "") != str(rec.get("ticket") or ""):
            prev_sent = []
        should_send = sig not in prev_sent
        rec["sent_sigs"] = ((prev_sent + [sig])[:8] if should_send else prev_sent)
        workers[rec.get("worker")] = rec
        out = {"version": 1, "updated_at": rec.get("updated_at"), "workers": workers}
        _stage_signal_write(STAGE_SIGNAL_STATE, out)
        _stage_signal_write(STAGE_SIGNAL_DASH, out)   # 대시보드 정적 서빙 사본(/stage_lights.json)
        return True, should_send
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


def _stage_signal_send(source, msg, kind, ticket):
    """통신 3단 자동 스위치: team_bus.py send 1통(상태 바뀔 때만 호출). 실패해도 본 흐름 불변."""
    if not os.path.exists(TEAM_BUS):
        return False
    try:
        _, _, rc = run_cmd([sys.executable, TEAM_BUS, "send", "#총괄", msg,
                            "--from", source, "--kind", kind, "--ticket", str(ticket or "")], timeout=20)
        return is_rc_zero(rc)
    except Exception:
        return False


def stage_signal(stage, ticket="", worker="", res=None, paths=None):
    """261227 WORK_STAGE_SIGNAL_V1 — 문턱 통과를 대시보드 상태파일에 쓰고,
    상태(티켓|단계|빛)가 실제로 바뀐 경우에만 통신 3단 자동 스위치로 1통 보낸다."""
    if not flag_on("WORK_STAGE_SIGNAL_V1"):
        return None
    if dry_run_on() and _dry_run_guard_on():
        return {"ok": True, "dry_run": True, "skipped": True, "stage": stage}
    try:
        res = res if isinstance(res, dict) else {}
        t = str(ticket or res.get("ticket") or "").strip()
        w = _stage_signal_worker(t, worker)
        if not w:
            return None
        step, stage_kr, light, light_kr, note = _stage_signal_classify(stage, res)
        if light == "green" and _stage_signal_resting(w):
            light, light_kr = "orange", "휴식"
        if stage == "intake" and paths:
            _names = [os.path.basename(str(p).rstrip("/")) for p in paths if str(p).strip()][:2]
            if _names:
                note = (note + " · " if note else "") + "파일 " + ", ".join(_names)
        squares = STAGE_SIGNAL_SQ.get(step, "□□□□")
        now = datetime.datetime.now().astimezone().replace(microsecond=0)
        now_iso = now.isoformat()
        sig = "%s|%s|%s" % (t, step, light)
        rec = {"worker": w, "ticket": t, "stage": stage, "stage_kr": stage_kr,
               "step": step, "squares": squares, "light": light, "light_kr": light_kr,
               "emoji": STAGE_SIGNAL_EMOJI.get(light, "⚪"), "note": note,
               "updated_at": now_iso, "ts": int(now.timestamp()), "sig": sig}
        changed, should_send = _stage_signal_update(rec, sig)
        if not changed:
            return {"ok": True, "changed": False, "sent": False, "sig": sig,
                    "squares": squares, "light": light, "light_kr": light_kr,
                    "worker": w, "ticket": t}
        if not should_send:
            return {"ok": True, "changed": True, "sent": False, "deduped": True, "sig": sig,
                    "squares": squares, "light": light, "light_kr": light_kr,
                    "worker": w, "ticket": t}
        # 통신 3단 자동 스위치 — 상태 바뀔 때만 1통
        send_kind = "progress" if light == "green" else "info"
        msg = "%s %s %s · %s · %s" % (rec["emoji"], squares, stage_kr, w, t or "-")
        if note:
            msg += " · " + note
        sent = _stage_signal_send(w, msg, send_kind, t)
        return {"ok": True, "changed": True, "sent": bool(sent), "sig": sig,
                "squares": squares, "light": light, "light_kr": light_kr,
                "worker": w, "ticket": t}
    except Exception:
        return None



def _rb_find_line_block(lines, needle):
    """줄 배열에서 needle(줄 배열)과 정확히 같은 연속 구간의 시작 인덱스 전부."""
    if not needle or not lines or len(needle) > len(lines):
        return []
    n = len(needle)
    first = needle[0]
    return [i for i in range(0, len(lines) - n + 1) if lines[i] == first and lines[i:i + n] == needle]


def _rb_trim_edge_blanks(lines):
    a, b = 0, len(lines)
    while a < b and lines[a].strip() == "":
        a += 1
    while b > a and lines[b - 1].strip() == "":
        b -= 1
    return lines[a:b]


def try_rebase_patch_once(target_path, old_snippet, new_snippet):
    """WORK_CORE_REBASE_ONCE_V1 — 지연 패치를 AI 없이 0원으로 딱 1회 자동 재적용.
    규칙: old_snippet 정확 1회 → 교체(exact). 공백/줄 밀림 불일치 → 줄 끝 공백 정규화 + 고유 앵커
    1곳(trimmed_anchor). 0곳 또는 2곳 이상(모호) → 원본 무손상 CONFLICT_MANUAL_NEEDED.
    .py 는 적용 직후 py_compile 실패 시 즉시 원복(ROLLBACK_SYNTAX_FAIL). 0o444 는 쓰지 않고
    CONFLICT_LOCKED(core_lock_conflict). WORK_CORE_REBASE_ONCE_V1=0 이면 비활성(DISABLED)."""
    ep = os.path.expanduser(str(target_path or "").strip())
    res = {"tool": "rebase_once", "flag": "WORK_CORE_REBASE_ONCE_V1", "enabled": True,
           "target_path": ep, "status": None, "ok": False, "method": None, "changed": False,
           "matches": 0, "sha256_before": None, "sha256_after": None}
    if not flag_on("WORK_CORE_REBASE_ONCE_V1"):
        res.update({"enabled": False, "status": "DISABLED", "ok": True, "bypassed": "rollback_switch_0",
                    "reason": "WORK_CORE_REBASE_ONCE_V1=0"})
        return res
    if not ep or not os.path.isfile(ep):
        res.update({"status": "CONFLICT_MANUAL_NEEDED", "reason": "target_not_found"})
        return res
    old = str(old_snippet if old_snippet is not None else "").replace("\r\n", "\n").replace("\r", "\n")
    new = str(new_snippet if new_snippet is not None else "").replace("\r\n", "\n").replace("\r", "\n")
    if old.endswith("\n"):
        old = old[:-1]
    if new.endswith("\n"):
        new = new[:-1]
    if not old.strip():
        res.update({"status": "CONFLICT_MANUAL_NEEDED", "reason": "empty_old_snippet"})
        return res
    try:
        mode = stat.S_IMODE(os.stat(ep).st_mode)
        with open(ep, "rb") as fh:
            raw = fh.read()
    except OSError as e:
        res.update({"status": "CONFLICT_MANUAL_NEEDED", "reason": "read_failed: %s" % e})
        return res
    sha_before = hashlib.sha256(raw).hexdigest()
    res.update({"mode": oct(mode), "sha256_before": sha_before, "sha256_after": sha_before})
    if (mode & 0o222) == 0:
        res.update({"status": "CONFLICT_LOCKED", "reason": "core_lock_conflict",
                    "core_lock_conflict": True, "locked_mode": oct(mode)})
        return res
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        res.update({"status": "CONFLICT_MANUAL_NEEDED", "reason": "target_not_utf8"})
        return res
    nl = "\r\n" if "\r\n" in text else "\n"
    new_lines = new.split("\n") if new != "" else []

    def _apply_span(raw_lines, start, end, method_name):
        merged = raw_lines[:start] + new_lines + raw_lines[end:]
        return nl.join(merged), method_name

    new_text, method = None, None
    cnt = text.count(old)
    res["matches"] = cnt
    if cnt == 1:
        new_text, method = text.replace(old, new, 1), "exact"
    elif cnt >= 2:
        res.update({"status": "CONFLICT_MANUAL_NEEDED", "reason": "ambiguous_exact_match"})
        return res
    else:
        raw_lines = text.replace("\r\n", "\n").split("\n")
        fn = [ln.rstrip() for ln in raw_lines]
        s_trim = _rb_trim_edge_blanks(old.split("\n"))
        s_norm = [ln.rstrip() for ln in s_trim]
        hits = _rb_find_line_block(fn, s_norm)
        if len(hits) == 1:
            new_text, method = _apply_span(raw_lines, hits[0], hits[0] + len(s_norm), "trimmed_anchor")
            res["matches"] = 1
        elif len(hits) >= 2:
            res.update({"status": "CONFLICT_MANUAL_NEEDED", "reason": "ambiguous_trimmed_match", "matches": len(hits)})
            return res
        else:
            # 줄 앞뒤 공백까지 정규화한 문맥(고유 앵커)이 파일 전체에서 정확히 1곳일 때만 적용한다.
            fs = [ln.strip() for ln in raw_lines]
            s_full = [ln.strip() for ln in s_trim]
            hits2 = _rb_find_line_block(fs, s_full)
            if len(hits2) == 1:
                new_text, method = _apply_span(raw_lines, hits2[0], hits2[0] + len(s_full), "trimmed_anchor")
                res["matches"] = 1
            elif len(hits2) >= 2:
                res.update({"status": "CONFLICT_MANUAL_NEEDED", "reason": "ambiguous_trimmed_match", "matches": len(hits2)})
                return res
            else:
                res.update({"status": "CONFLICT_MANUAL_NEEDED", "reason": "no_match", "matches": 0})
                return res

    if new_text == text:
        res.update({"status": "REBASED_OK", "ok": True, "method": method, "changed": False,
                    "sha256_after": sha_before})
        return res
    try:
        with open(ep, "wb") as fh:
            fh.write(new_text.encode("utf-8"))
    except OSError as e:
        try:
            with open(ep, "wb") as fh:
                fh.write(raw)
        except OSError:
            pass
        locked = isinstance(e, PermissionError)
        res.update({"status": "CONFLICT_LOCKED" if locked else "CONFLICT_MANUAL_NEEDED",
                    "reason": ("core_lock_conflict" if locked else "write_failed: %s" % e), "method": method})
        return res
    sha_after = hashlib.sha256(new_text.encode("utf-8")).hexdigest()
    res["sha256_after"] = sha_after
    if ep.lower().endswith(".py"):
        try:
            pr = subprocess.run([sys.executable, "-m", "py_compile", ep], capture_output=True, text=True, timeout=20)
            py_rc, py_err = int(pr.returncode), (pr.stderr or "").strip()
        except Exception as e:
            py_rc, py_err = 1, str(e)
        res["syntax_checked"] = True
        res["py_compile_rc"] = py_rc
        if py_rc != 0:
            restore_ok = True
            try:
                with open(ep, "wb") as fh:
                    fh.write(raw)
            except OSError as e:
                restore_ok = False
                py_err = (py_err + " | restore_failed: %s" % e).strip()
            res.update({"status": "ROLLBACK_SYNTAX_FAIL", "method": method, "changed": False,
                        "rolled_back": restore_ok, "reason": "py_compile_failed",
                        "sha256_after": sha_before, "syntax_error": py_err[:400]})
            return res
    res.update({"status": "REBASED_OK", "ok": True, "method": method, "changed": True,
                "syntax_checked": ep.lower().endswith(".py")})
    return res


def done_check_gate(rc, artifact_path):
    """WIRE 1 (DONE_CHECK_GATE_V1): verify_audit_gate.py 없음 → 15줄 내외 내부 흡수.
    rc 는 정확히 int 0 이고, artifact_path 는 비어 있지 않은 실재·비어있지 않은 파일이어야 한다(빈손 rc=0 차단)."""
    if not flag_on("DONE_CHECK_GATE_V1"):
        return {"tool": "done_check_gate", "enabled": False, "skipped": True, "ok": True, "reason": "DONE_CHECK_GATE_V1=0"}
    ap = str(artifact_path or "").strip()
    ap_exp = os.path.expanduser(ap) if ap else ""
    try:
        art_ok = bool(ap_exp) and os.path.isfile(ap_exp) and os.path.getsize(ap_exp) > 0
    except OSError:
        art_ok = False
    rc_ok = type(rc) is int and rc == 0
    reason = "" if (rc_ok and art_ok) else ("rc_not_int_zero" if not rc_ok else ("empty_artifact_path" if not ap else "artifact_missing_or_empty"))
    return {"tool": "done_check_gate", "enabled": True, "rc": rc if type(rc) is int else repr(rc), "rc_is_int_zero": rc_ok,
            "artifact_path": ap, "artifact_nonempty": art_ok, "ok": rc_ok and art_ok, "reason": reason}


def core_lock_status():
    """WIRE 2 (CORE_LOCK_PRECHECK_V1): core_lock.py status --json 실측(지금 열려 있는 보호 파일)."""
    if not os.path.exists(CORE_LOCK_SCRIPT):
        return {"available": False, "open_count": 0, "open": [], "error": "core_lock.py missing"}
    out, err, rc = run_cmd([sys.executable, CORE_LOCK_SCRIPT, "status", "--json"], timeout=10)
    try:
        j = json.loads(out)
        return {"available": True, "ok": bool(j.get("ok")), "open_count": int(j.get("open_count") or 0), "open": j.get("open") or []}
    except Exception:
        return {"available": True, "ok": False, "open_count": 0, "open": [], "rc": rc, "error": (err or out)[:200]}


def design_only_check(worker):
    """WIRE 2: worker_status/<worker>.json 의 role == design_only 오배정 차단 가드."""
    w = os.path.basename(str(worker or "").strip())
    if not w:
        return {"worker": "", "role": "", "design_only": False, "checked": False}
    p = os.path.join(WORKER_STATUS_DIR, w + ".json")
    try:
        with open(p, encoding="utf-8", errors="ignore") as fh:
            d = json.load(fh)
    except Exception:
        return {"worker": w, "role": "", "design_only": False, "checked": False}
    role = str(d.get("role") or "").strip()
    return {"worker": w, "role": role, "design_only": role.lower() == "design_only", "checked": True, "file": p}


def core_lock_conflicts(cl_status, paths, worker=""):
    """intake 대상 파일이 다른 일꾼이 연 core_lock 파일과 겹치면 충돌 목록."""
    out = []
    w = os.path.basename(str(worker or "").strip())
    want = {}
    for p in (paths or []):
        ep = os.path.expanduser(str(p).strip())
        if ep:
            want[os.path.realpath(ep)] = str(p)
    if not want:
        return out
    for rec in (cl_status or {}).get("open") or []:
        f = rec.get("file") or ""
        try:
            rf = os.path.realpath(f)
        except Exception:
            rf = f
        holder = os.path.basename(str(rec.get("who") or "").strip())
        # 호출 일꾼을 알 수 있을 때만 충돌로 판정한다(공유 미배정 티켓의 사전 점검은 차단하지 않음).
        if rf in want and w and holder != w:
            out.append({"path": want[rf], "holder": rec.get("who"), "minutes_left": rec.get("minutes_left")})
    return out


def recent_failure_lesson(ticket="", paths=None, limit=1):
    """4단계 효율: 같은 티켓/대상 파일의 최근 반복 실패 교훈 1줄을 lessons_work_core.md 에서 찾는다."""
    if not os.path.exists(LESSONS_LOG):
        return None
    keys = [str(ticket or "").strip()] if str(ticket or "").strip() else []
    keys += [os.path.basename(os.path.expanduser(str(p).strip())) for p in (paths or []) if str(p).strip()]
    keys = [k for k in keys if k]
    if not keys:
        return None
    hits = []
    try:
        with open(LESSONS_LOG, encoding="utf-8", errors="ignore") as fh:
            for line in fh:
                s = line.strip()
                if not s.startswith("-"):
                    continue
                for k in keys:
                    if re.search(r"(?<![A-Za-z0-9_-])" + re.escape(k) + r"(?![A-Za-z0-9_-])", s):
                        hits.append(s[:300])
                        break
    except Exception:
        return None
    if not hits:
        return None
    return hits[-1] if limit == 1 else hits[-limit:]


def get_mode():
    # 261227 fix: 공지·설계대로 기본 WARN. ENFORCE는 WORK_CORE_MODE=ENFORCE 로만.
    m = os.getenv("WORK_CORE_MODE", "ENFORCE").strip().upper()
    return m if m in ("WARN", "ENFORCE") else "WARN"


def is_rc_zero(rc):
    """Fix #2: Reject bool False (False == 0 in Python) and require exact int 0."""
    return type(rc) is int and rc == 0


def detect_secret_inputs(*texts):
    """Fix #4: Detect secret-like values BEFORE invoking preflight or executor."""
    hits = []
    for text in texts:
        if not text:
            continue
        s = str(text)
        for name, pat in SECRET_PATTERNS:
            if pat.search(s):
                hits.append(name)
    return sorted(set(hits))


def is_ui_related_target(target, ui_related_flag=None):
    """Fix #3: Distinguish UI-related targets from backend/script/data tasks."""
    if ui_related_flag is not None:
        return bool(ui_related_flag)
    t = (target or "").strip().lower()
    if not t:
        return False
    ui_markers = (".html", ".htm", ".css", ".js", "/dashboard/", "/static/", "_src/", "ui_", "home3", "invest", "study", "music", "health", "collab", "watch", "shift")
    return any(m in t for m in ui_markers)


def choose_worker(requires_heavy_audit=False, codex_available=False, today_iso=""):
    day = today_iso or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    if requires_heavy_audit and codex_available and day <= CODEX_EXPIRY_DATE:
        return "codex_audit"
    return "free_worker_primary"


def run_cmd(cmd, timeout=35):
    _guard = _dry_run_guard(cmd)
    if _guard:
        print("[DRY-RUN BLOCKED] %s · %s" % (_guard, " ".join(str(x) for x in (cmd if isinstance(cmd, (list, tuple)) else [cmd]))[:200]), file=sys.stderr)
        return "DRY_RUN_BLOCKED:" + _guard, "", 126
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return (r.stdout or "").strip(), (r.stderr or "").strip(), int(r.returncode)
    except Exception as e:
        return "", str(e), 1


def find_index_matches(query, limit=5):
    kws = [w.lower() for w in re.findall(r"[가-힣a-zA-Z0-9_]{2,}", query)][:8]
    if not kws:
        return []
    hits = []
    for p in (
        os.path.join(HERMES, "조사지도_INDEX.md"),
        os.path.join(STATE, "조사지도_INDEX.md"),
        os.path.join(PROJECTS, "조사지도_INDEX.md"),
        os.path.join(LEGACY_PROJECTS, "조사지도_INDEX.md"),
    ):
        if not os.path.exists(p):
            continue
        try:
            with open(p, encoding="utf-8", errors="ignore") as fh:
                for line in fh:
                    s = line.strip()
                    if not s:
                        continue
                    low = s.lower()
                    if any(k in low for k in kws):
                        hits.append(s[:140])
                        if len(hits) >= limit:
                            return hits
        except Exception:
            pass
    return hits


def _inprog_root():
    return os.path.join(QUEUE_ROOT, "진행중")


def _ticket_id_matches(ticket, fn, head=""):
    """티켓 ID 정확/경계 매칭 — '261227-1'이 '261227-156'에 부분문자열로 걸리는 오탐 차단."""
    tid = (ticket or "").strip().strip('"').strip("'")
    if not tid:
        return False
    m = re.search(r'^id:\s*["\']?([^"\'\n]+)["\']?\s*$', head or "", re.M)
    if m and m.group(1).strip() == tid:
        return True
    stem = fn[:-3] if fn.endswith(".md") else fn
    if stem == tid:
        return True
    return tid in stem.split("_")


def _iter_inprog_tickets():
    """진행중/ 루트 파일과 담당자 하위 폴더(예: 진행중/keyring_2/*.md)를 모두 순회."""
    in_prog = _inprog_root()
    if not os.path.isdir(in_prog):
        return
    for dp, dirs, files in os.walk(in_prog):
        dirs[:] = sorted(d for d in dirs if d not in ("backups", ".claim_locks", "__pycache__"))
        for fn in sorted(files):
            if fn.endswith(".md"):
                yield dp, fn


UI_ROUTE_MAP = {
    "music": "/music", "shift": "/shift", "study": "/study", "invest": "/invest",
    "watch": "/watch", "health": "/health.html", "growth": "/growth.html",
    "brief": "/brief", "collab": "/collab.html", "invest_library": "/invest_library.html",
}
UI_ROUTE_DIR_MAP = (
    ("invest_library_src", "/invest_library.html"),
    ("invest_src", "/invest"),
    ("study_src", "/study"),
    ("music_src", "/music"),
    ("shift_src", "/shift"),
)


def _ui_route_for_target(target, ep=""):
    """UI 파일/경로 → ui_dynamic_gate 라우트. 서빙 화면이 없으면 ''."""
    if target and target.startswith("/") and not os.path.exists(os.path.expanduser(target)):
        return target
    s = str(ep or os.path.expanduser(target or "")).replace("\\", "/")
    low = s.lower()
    for d, rt in UI_ROUTE_DIR_MAP:
        if ("/" + d + "/") in low or low.startswith(d + "/"):
            return rt
    bn = os.path.basename(low)
    stem = bn[:-5] if bn.endswith(".html") else bn
    if stem in UI_ROUTE_MAP:
        return UI_ROUTE_MAP[stem]
    if bn in UI_ROUTE_MAP:
        return UI_ROUTE_MAP[bn]
    keys = [k for k in UI_ROUTE_MAP if k in low]
    if keys:
        return UI_ROUTE_MAP[max(keys, key=len)]
    # 대시보드 폴더 안의 실제 .html 파일은 정적 경로로 (index.html은 홈)
    if bn.endswith((".html", ".htm")):
        try:
            dash = os.path.realpath(DASHBOARD_DIR)
            real = os.path.realpath(s)
            if os.path.exists(real) and real.startswith(dash + os.sep):
                rel = os.path.relpath(real, dash).replace(os.sep, "/")
                return "/" if rel in ("index.html", "index.htm") else "/" + rel
        except Exception:
            pass
    return ""


def extract_lease_token(ticket, lease_token=""):
    if (lease_token or "").strip():
        return lease_token.strip()
    if not ticket:
        return ""
    for dp, fn in _iter_inprog_tickets():
        p = os.path.join(dp, fn)
        try:
            with open(p, encoding="utf-8", errors="ignore") as fh:
                head = fh.read(3000)
        except Exception:
            continue
        if not _ticket_id_matches(ticket, fn, head):
            continue
        m = re.search(r'^lease_token:\s*["\']?([^"\'\n]+)["\']?', head, re.M)
        if m:
            return m.group(1).strip()
    return ""

# ══════════════════ 261227 LASTSHOT-2: 6경계 3값(task_id·lease_epoch·artifact_sha256) 영수증 자동 기록 ══════════════════
#  롤백: BOUNDARY_TRACE3_V1=0 → 아래 필드를 영수증에 더하지 않는다(기존 스키마 그대로).
def boundary_trace3_on():
    return os.getenv("BOUNDARY_TRACE3_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def extract_lease_epoch(ticket, default=0):
    """티켓 머리말 lease_epoch(선점 세대) → 없으면 env HERMES_LEASE_EPOCH → default."""
    tid = str(ticket or "").strip()
    if tid:
        try:
            for dp, fn in _iter_inprog_tickets():
                p = os.path.join(dp, fn)
                try:
                    with open(p, encoding="utf-8", errors="ignore") as fh:
                        head = fh.read(3000)
                except Exception:
                    continue
                if not _ticket_id_matches(tid, fn, head):
                    continue
                m = re.search(r'^lease_epoch:\s*["\']?(\d+)', head, re.M)
                if m:
                    return int(m.group(1))
                break
        except Exception:
            pass
    try:
        env = str(os.getenv("HERMES_LEASE_EPOCH", "") or "").strip()
        if env.isdigit():
            return int(env)
    except Exception:
        pass
    try:
        return int(default or 0)
    except Exception:
        return 0


def _sha256_file(path):
    try:
        p = os.path.expanduser(str(path or "").strip())
        if not p or not os.path.isfile(p):
            return ""
        h = hashlib.sha256()
        with open(p, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return ""


def _sha256_targets_bundle(paths):
    """검증 대상 파일 내용 해시 묶음(없으면 '')."""
    rows = []
    for p in sorted(set(str(x).strip() for x in (paths or []) if str(x or "").strip())):
        d = _sha256_file(p)
        if d:
            rows.append("%s  %s" % (d, os.path.expanduser(p)))
    if not rows:
        return ""
    return hashlib.sha256("\n".join(rows).encode("utf-8")).hexdigest()


def stamp_boundary_trace3(report):
    """영수증 최상위에 lease_epoch · artifact_sha256(+artifact_path/source) 기록. 실패해도 영수증은 그대로 쓴다."""
    if not isinstance(report, dict):
        return report
    if not boundary_trace3_on():
        return report
    try:
        report["lease_epoch"] = extract_lease_epoch(report.get("ticket") or "")
    except Exception:
        report["lease_epoch"] = 0
    try:
        art_paths, target_paths = [], []
        for k in ("artifact", "artifact_path"):
            v = report.get(k)
            if isinstance(v, str) and v.strip():
                art_paths.append(v.strip())
        checks = (report.get("verify") or {}).get("checks") or []
        for c in checks:
            if not isinstance(c, dict):
                continue
            if c.get("tool") in ("artifact_check", "done_check_gate", "recipe_result_check"):
                for k in ("path", "artifact_path"):
                    v = c.get(k)
                    if isinstance(v, str) and v.strip():
                        art_paths.append(v.strip())
            t = c.get("target")
            if isinstance(t, str) and t.strip():
                target_paths.append(t.strip())
        for p in (report.get("input_paths") or []):
            if isinstance(p, str) and p.strip():
                target_paths.append(p.strip())
        picked, digest = "", ""
        for cand in art_paths:
            digest = _sha256_file(cand)
            if digest:
                picked = os.path.expanduser(cand)
                break
        source = "artifact" if digest else ""
        if not digest and target_paths:
            digest = _sha256_targets_bundle(target_paths)
            source = "targets_bundle" if digest else ""
        report["artifact_path"] = picked
        report["artifact_sha256"] = digest
        report["artifact_sha256_source"] = source or "none"
    except Exception:
        report.setdefault("artifact_path", "")
        report.setdefault("artifact_sha256", "")
        report.setdefault("artifact_sha256_source", "none")
    return report


# ══════════════════ 261228 WORK_CORE↔IN_TOTO 영수증 체인 직결 (IN_TOTO_WORKCORE_WIRE_V1) ══════════════════
#   영수증(state/work_core_runs/run_*.json) 최상위에 in-toto 5요소를 채운다:
#     ① input_rev(sha256) ② worker ③ cmd ④ artifact_sha256 ⑤ chain_digest(정본 SHA-256)
#   - in_toto_receipt_audit 은 지연 import(영수증 기록 시 1회) — 상단 import 0.
#   - chain_digest 는 나머지 4요소를 모두 채운 뒤 맨 마지막에 계산한다(그 뒤 report 에 필드 추가 금지).
#   - 롤백: IN_TOTO_WORKCORE_WIRE_V1=0 → 아무 필드도 더하지 않는다(기존 스키마 그대로).
#   - close 뒤 e2e_record() 가 영수증 파일에 e2e 를 덧붙이는 run 흐름은 refinalize_receipt_chain() 이 지문을 다시 찍는다.
IN_TOTO_AUDIT_SCRIPT = os.path.join(SCRIPTS, "validation", "in_toto_receipt_audit.py")
_IN_TOTO_SHA_RE = re.compile(r"^(?:sha256:)?[0-9a-fA-F]{64}$")


def in_toto_wire_on():
    """롤백: IN_TOTO_WORKCORE_WIRE_V1=0 → 영수증 체인 직결 비활성(기존 스키마 그대로)."""
    return os.getenv("IN_TOTO_WORKCORE_WIRE_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _load_in_toto_audit():
    """지연 import: validation/in_toto_receipt_audit.py. 없거나 실패하면 None(영수증은 그대로 쓴다)."""
    cands = [IN_TOTO_AUDIT_SCRIPT]
    try:
        cands.append(os.path.join(os.path.dirname(os.path.abspath(__file__)), "validation", "in_toto_receipt_audit.py"))
    except Exception:
        pass
    for cand in cands:
        try:
            if cand and os.path.isfile(cand):
                spec = importlib.util.spec_from_file_location("work_core_in_toto_receipt_audit", cand)
                if spec and spec.loader:
                    mod = importlib.util.module_from_spec(spec)
                    spec.loader.exec_module(mod)
                    return mod
        except Exception:
            continue
    return None


def _in_toto_cmd_line():
    """영수증에 남길 실제 실행 명령(현재 프로세스 argv)."""
    try:
        argv = [str(a) for a in sys.argv if str(a).strip()]
        if argv:
            return " ".join(shlex.quote(a) for a in argv)[:4000]
    except Exception:
        pass
    return "work_core.py"


def _in_toto_output_digest(report):
    """파일 산출물 해시가 없을 때 쓰는 출력 해시 — 검증 결과(payload)의 SHA-256."""
    payload = {
        "ticket": report.get("ticket") or "",
        "status": report.get("status") or "",
        "outcome": report.get("outcome") or "",
        "verify": report.get("verify") or {},
    }
    raw = json.dumps(payload, sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def stamp_in_toto_receipt(report):
    """영수증에 in-toto 5요소(input_rev·worker·cmd·artifact_sha256·chain_digest)를 채운다.
    실패해도 영수증은 그대로 쓴다(예외 삼킴). 롤백: IN_TOTO_WORKCORE_WIRE_V1=0."""
    if not isinstance(report, dict):
        return report
    if not in_toto_wire_on():
        return report
    try:
        # ① input_rev — 없거나 sha256 형식이 아니면 티켓 지문 + 대상 파일 내용으로 계산
        rev = str(report.get("input_rev") or "").strip()
        if not _IN_TOTO_SHA_RE.match(rev):
            paths = [p for p in (report.get("input_paths") or []) if str(p or "").strip()]
            if not paths:
                for c in ((report.get("verify") or {}).get("checks") or []):
                    if isinstance(c, dict):
                        t = c.get("target")
                        if isinstance(t, str) and t.strip() and t not in paths:
                            paths.append(t)
            if not paths:
                for k in ("target", "artifact", "artifact_path"):
                    v = report.get(k)
                    if isinstance(v, str) and v.strip() and v not in paths:
                        paths.append(v)
            computed = compute_input_rev(report.get("ticket") or report.get("query") or "", paths)
            report["input_rev"] = computed["input_rev"]
            if not report.get("input_paths"):
                report["input_paths"] = computed["input_paths"]
        elif not rev.startswith("sha256:"):
            report["input_rev"] = "sha256:" + rev.lower()
        # ② worker — 티켓 담당자 → lease_token/WORK_CORE_WORKER 힌트 → work_core
        worker = str(report.get("worker") or "").strip()
        if not worker:
            hint = str(report.get("lease_token") or "") or os.environ.get("WORK_CORE_WORKER", "")
            try:
                worker = _stage_signal_worker(report.get("ticket") or "", hint)
            except Exception:
                worker = ""
            if not worker:
                worker = _stage_signal_norm_worker(hint)
            report["worker"] = worker or "work_core"
        # ③ cmd — 실제 실행 명령(argv)
        if not (isinstance(report.get("cmd"), str) and report.get("cmd").strip()):
            report["cmd"] = _in_toto_cmd_line()
        # ④ artifact_sha256 — stamp_boundary_trace3 가 비워 뒀으면 검증 결과 해시로 채운다
        art = str(report.get("artifact_sha256") or "").strip()
        if not _IN_TOTO_SHA_RE.match(art):
            report["artifact_sha256"] = _in_toto_output_digest(report)
            report["artifact_sha256_source"] = "verify_result_sha256"
        # ⑤ chain_digest — 다른 모든 필드를 채운 뒤 마지막에 (원본 불변 사본에 지문 부착)
        mod = _load_in_toto_audit()
        if mod is not None:
            stamped = mod.stamp_chain_digest(report)
            report["chain_digest"] = stamped.get("chain_digest")
    except Exception:
        pass
    return report


def refinalize_receipt_chain(path):
    """close 뒤 e2e_record() 처럼 영수증 파일에 필드가 덧붙은 경우 chain_digest 를 다시 찍는다.
    반환: True=다시 찍음, False=대상 없음/실패/롤백."""
    if not in_toto_wire_on() or not path or not os.path.isfile(str(path)):
        return False
    try:
        mod = _load_in_toto_audit()
        if mod is None:
            return False
        p = str(path)
        with open(p, encoding="utf-8") as fh:
            d = json.load(fh)
        if not isinstance(d, dict):
            return False
        stamped = mod.stamp_chain_digest(d)
        with open(p, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(stamped, ensure_ascii=False, indent=2) + "\n")
        return True
    except Exception:
        return False


def classify_outcome(report):
    """4-state contract: CANDIDATE_DONE | NEED_AI | HOLD | FAIL"""
    if report.get("status") == "BLOCKED_SECRET_INPUT":
        return "FAIL"
    intake = report.get("intake") or {}
    # 261227 IDEA-2: 재개 무결성 HOLD(구 lease_token 재사용·같은 입력 중복 실행)는 FAIL 이 아니라 HOLD 판정.
    if intake.get("hold") or (intake.get("resume") or {}).get("verdict") == "HOLD":
        return "HOLD"
    if report.get("hold") or (report.get("resume") or {}).get("verdict") == "HOLD" or report.get("status") == "HOLD":
        return "HOLD"
    if intake.get("blocked"):
        return "FAIL"
    if intake.get("active_lease_owner") and not report.get("lease_token"):
        return "HOLD"
    prep = report.get("prep") or {}
    # An already-satisfied precheck may save an execution slot, but cannot
    # override the independent verification result used for DONE receipts.
    if prep.get("locked_paths") and not report.get("verify", {}).get("ok"):
        return "HOLD"
    verify = report.get("verify") or {}
    if verify.get("ok"):
        return "CANDIDATE_DONE"
    if verify.get("reason") == "missing_verify_target" and prep.get("ok"):
        return "NEED_AI"
    return "FAIL"


def check_active_lease(ticket):
    """진행중 티켓(루트·담당자 폴더 모두)에서 실제 owner(claimed_by)를 반환. 부분문자열 오탐 없음."""
    if not ticket:
        return None
    for dp, fn in _iter_inprog_tickets():
        p = os.path.join(dp, fn)
        try:
            with open(p, encoding="utf-8", errors="ignore") as fh:
                head = fh.read(2000)
        except Exception:
            continue
        if not _ticket_id_matches(ticket, fn, head):
            continue
        m = re.search(r'^claimed_by:\s*["\']?([^"\'\n]+)["\']?', head, re.M)
        if m and m.group(1).strip():
            return m.group(1).strip()
        owner = os.path.basename(dp)
        if owner and owner != "진행중":
            return owner
        return "unknown"
    return None


def detect_locked_paths(paths):
    locked = []
    for p in paths or []:
        ep = os.path.expanduser(p)
        if not os.path.exists(ep):
            continue
        try:
            mode = stat.S_IMODE(os.stat(ep).st_mode)
            if (mode & 0o222) == 0:
                locked.append({"path": ep, "mode": oct(mode)})
        except Exception:
            pass
    return locked


def stage_intake(query, ticket="", worker="", paths=None, lease_token=""):
    secret_hits = detect_secret_inputs(query, ticket, " ".join(paths or []))
    if secret_hits:
        return {
            "stage": "intake",
            "ok": False,
            "blocked": True,
            "reason": "secret_input_detected",
            "secret_types": secret_hits,
        }
    dups = []
    q_text = (query or ticket or "").strip()
    if os.path.exists(QUEUE_DB) and q_text:
        kws = [w for w in re.findall(r"[가-힣a-zA-Z0-9_-]{2,}", q_text)][:4]
        con = None
        try:
            con = sqlite3.connect(QUEUE_DB)
            cur = con.cursor()
            tables = [r[0] for r in cur.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
            if "tickets" in tables:
                cols = [r[1] for r in cur.execute("PRAGMA table_info(tickets)").fetchall()]
                id_col = "id" if "id" in cols else cols[0]
                t_col = "title" if "title" in cols else id_col
                s_col = "status" if "status" in cols else id_col
                for kw in kws:
                    rows = cur.execute(
                        f"SELECT {id_col}, {s_col}, {t_col} FROM tickets WHERE {id_col} LIKE ? OR {t_col} LIKE ? LIMIT 5",
                        (f"%{kw}%", f"%{kw}%"),
                    ).fetchall()
                    for r in rows:
                        rec = {"id": r[0], "status": r[1], "title": str(r[2])[:80]}
                        if rec not in dups:
                            dups.append(rec)
        except Exception as e:
            dups.append({"error": str(e)})
        finally:
            if con is not None:
                try:
                    con.close()
                except Exception:
                    pass
    lease_owner = check_active_lease(ticket)
    res = {
        "stage": "intake",
        "ok": True,
        "query": q_text,
        "queue_db_exists": os.path.exists(QUEUE_DB),
        "queue_matches": dups[:8],
        "index_matches": find_index_matches(q_text, limit=5),
        "active_lease_owner": lease_owner,
    }
    # WIRE 2 (CORE_LOCK_PRECHECK_V1) + 4단계 효율: core_lock·design_only·반복 실패 교훈을 1회 호출에 함께 반환.
    if flag_on("CORE_LOCK_PRECHECK_V1"):
        cl = core_lock_status()
        wname = (worker or lease_owner or os.environ.get("WORK_CORE_WORKER", "") or "").strip()
        dchk = design_only_check(wname)
        conflicts = core_lock_conflicts(cl, paths, wname)
        if conflicts:
            cl = dict(cl, conflicts=conflicts)
        res["core_lock"] = cl
        res["design_only"] = dchk
        if dchk.get("design_only"):
            # design_only(설계 전용) 일꾼에 실행 티켓이 배정된 오배정 차단.
            res["ok"] = False
            res["blocked"] = True
            res["reason"] = "design_only_worker_misassigned"
        elif conflicts:
            res["ok"] = False
            res["blocked"] = True
            res["reason"] = "core_lock_conflict"
    # 261227 IDEA-2 (WORK_CORE_RESUME_STEP_V1): 재개 무결성 — committed_step·input_rev 기록 + 구 lease/중복 실행 HOLD
    if resume_step_enabled():
        _rg = resume_guard(ticket, lease_token, paths, phase="intake")
        res["resume"] = _rg
        res["committed_step"] = "intake"
        res["input_rev"] = _rg.get("input_rev")
        res["input_paths"] = _rg.get("input_paths") or []
        if _rg.get("verdict") == "HOLD":
            res["hold"] = True
            if res.get("ok", True):
                res["ok"] = False
                res["blocked"] = True
                res["reason"] = "resume_hold:" + str(_rg.get("reason") or "")
            _resume_log_hold(ticket, "intake", _rg)
    res["recent_lesson"] = recent_failure_lesson(ticket, paths)
    return res


def _find_ticket_text(ticket):
    """티켓 ID로 진행중·대기·보류 큐의 티켓 본문을 찾는다(매칭·요약용, 없으면 '')."""
    if not ticket:
        return ""
    for sub in ("진행중", "대기", "보류"):
        root = os.path.join(QUEUE_ROOT, sub)
        if not os.path.isdir(root):
            continue
        for dp, dirs, files in os.walk(root):
            dirs[:] = sorted(d for d in dirs if d not in ("backups", ".claim_locks", "__pycache__"))
            for fn in sorted(files):
                if not fn.endswith(".md"):
                    continue
                p = os.path.join(dp, fn)
                try:
                    with open(p, encoding="utf-8", errors="ignore") as fh:
                        text = fh.read(30000)
                except Exception:
                    continue
                if _ticket_id_matches(ticket, fn, text[:3000]):
                    return text
    return ""


def _load_recipe_engine():
    if not os.path.exists(RECIPE_ENGINE):
        return None
    try:
        spec = importlib.util.spec_from_file_location("work_core_recipe_engine", RECIPE_ENGINE)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    except Exception:
        return None


def model_slot_open(ticket):
    """모델 슬롯이 이 티켓에 이미 열려 있는지(worker_status/*.json status active + ticket 일치)."""
    tid = (ticket or "").strip()
    if not tid or not os.path.isdir(WORKER_STATUS_DIR):
        return None
    try:
        for fn in sorted(os.listdir(WORKER_STATUS_DIR)):
            if not fn.endswith(".json") or ".bak" in fn:
                continue
            try:
                with open(os.path.join(WORKER_STATUS_DIR, fn), encoding="utf-8", errors="ignore") as fh:
                    d = json.load(fh)
            except Exception:
                continue
            if str(d.get("ticket") or "").strip() != tid:
                continue
            if str(d.get("status") or "").strip().lower() in ("active", "running", "working", "busy"):
                return str(d.get("worker") or fn[:-5])
    except Exception:
        pass
    return None


def summarize_targets(paths, goal="", max_paths=5):
    """4단계 효율: 레시피 미매칭 건 — 대상 파일의 현재 sha256·줄 수만 가볍게 요약(통째 읽기 방지)."""
    kws = [w.lower() for w in re.findall(r"[가-힣A-Za-z0-9_]{2,}", goal or "")][:4]
    out = []
    for p in (paths or [])[:max_paths]:
        ep = os.path.expanduser(str(p).strip())
        if not ep:
            continue
        if not os.path.isfile(ep):
            out.append({"path": str(p), "exists": False})
            continue
        try:
            h = hashlib.sha256()
            with open(ep, "rb") as fh:
                for chunk in iter(lambda: fh.read(65536), b""):
                    h.update(chunk)
            lines = related = 0
            with open(ep, encoding="utf-8", errors="ignore") as fh:
                for ln in fh:
                    lines += 1
                    if kws and any(k in ln.lower() for k in kws):
                        related += 1
            out.append({"path": ep, "exists": True, "sha256": h.hexdigest(), "bytes": os.path.getsize(ep),
                        "lines": lines, "related_lines": related})
        except Exception as e:
            out.append({"path": ep, "exists": True, "error": str(e)[:120]})
    return out


def run_recipe_prepass(ticket, goal, paths):
    """WIRE 3 (RECIPE_PREPASS_REAL_V1): 0토큰 레시피를 먼저 매칭·실행. rc=0(전부 ok)이면 슬롯 없이 종결 가능."""
    if not flag_on("RECIPE_PREPASS_REAL_V1"):
        return {"enabled": False, "skipped": True, "reason": "RECIPE_PREPASS_REAL_V1=0"}
    eng = _load_recipe_engine()
    if eng is None:
        return {"enabled": True, "matched": [], "rc": 1, "error": "recipe_exec_engine_unavailable"}
    text = _find_ticket_text(ticket) or (goal or ticket or "")
    ctx = {"ticket_text": text, "ticket_id": ticket or "", "files": [str(x) for x in (paths or [])][:5]}
    try:
        matched = list(eng.match_active_recipes(text, ctx["files"], context=ctx) or [])
    except Exception as e:
        return {"enabled": True, "matched": [], "rc": 1, "error": "match_failed:" + str(e)[:120]}
    if not matched:
        return {"enabled": True, "matched": [], "rc": None, "zero_token_done": False, "slot_needed": True,
                "note": "no_recipe_match", "summary": "0토큰 레시피 매칭 없음"}
    if dry_run_on() and _dry_run_guard_on():
        # 85: dry-run 이면 매칭된 0토큰 레시피도 실행하지 않는다(하위 쓰기 차단).
        return {"enabled": True, "matched": matched, "dry_run": True, "skipped": True, "rc": None,
                "zero_token_done": False, "slot_needed": True, "note": "dry_run_recipe_prepass_blocked",
                "summary": "0토큰 레시피 매칭 %d종 — dry-run 이라 실행 차단" % len(matched)}
    dry = os.environ.get("WORK_CORE_PREP_DRY", "0").strip() == "1"
    try:
        res = eng.run_batch(matched, stage="worker_prework", context=ctx, record_stats=not dry)
    except Exception as e:
        return {"enabled": True, "matched": matched, "rc": 1, "error": "run_failed:" + str(e)[:120]}
    rows = [{"recipe_id": r.get("recipe_id"), "status": r.get("status"), "valid": bool(r.get("valid"))}
            for r in (res.get("results") or [])]
    ok_cnt = sum(1 for r in rows if r.get("status") == "ok" and r.get("valid"))
    all_ok = bool(rows) and ok_cnt == len(rows)
    rc = 0 if all_ok else 1
    slot_open = model_slot_open(ticket)
    saved = bool(all_ok and not slot_open)
    if all_ok:
        tail = "슬롯 없이 종결 가능 · " + ("모델 슬롯 미개방 → 절감" if saved else "모델 슬롯 이미 열림 → 절감 제외")
    else:
        tail = "모델 슬롯 필요"
    summary = "0토큰 레시피 매칭 %d종(%s) rc=%d · %s" % (
        len(rows), ", ".join("%s:%s" % (r.get("recipe_id"), r.get("status")) for r in rows), rc, tail)
    return {"enabled": True, "matched": matched, "results": rows, "ok_count": ok_cnt, "total": len(rows),
            "rc": rc, "zero_token_done": all_ok, "slot_needed": not all_ok,
            "model_slot_open": slot_open, "slot_saved": saved, "summary": summary}


# ---------- WORK_CORE_DONE_CRITERIA_V1: prep 완료기준 선검사 (기준 SHA·안전 읽기 전용 검사, 0=롤백) ----------
_DC_FLAG = "WORK_CORE_DONE_CRITERIA_V1"
_DC_SHA_RE = re.compile(
    r"(?:기준[\s_]*sha(?:256)?|기준[\s_]*해시|base[_-]?sha(?:256)?|baseline[_-]?sha(?:256)?|sha256[_-]?before)"
    r"\s*[:：=]\s*[`\"']?(?:sha256:)?([0-9a-fA-F]{7,64})", re.I)


def _dc_split_fm(text):
    fm = {}
    t = str(text or "")
    if not t.startswith("---"):
        return fm, t
    end = t.find("\n---", 3)
    if end < 0:
        return fm, t
    head = t[3:end]
    body = t[end + 4:]
    for line in head.splitlines():
        if ":" not in line:
            continue
        k, v = line.split(":", 1)
        fm[k.strip()] = v.strip().strip('"').strip("'")
    return fm, body


def _dc_target_paths(ticket_text, paths):
    out = []

    def add(raw):
        s = str(raw or "").strip().strip('"').strip("'").strip("`")
        if not s or s.lower() in ("none", "null", "-"):
            return
        ep = os.path.expanduser(s)
        if ep not in out:
            out.append(ep)

    for p in (paths or []):
        add(p)
    if ticket_text:
        fm, body = _dc_split_fm(ticket_text)
        for k in ("target_file", "files", "target"):
            for part in str(fm.get(k) or "").split(","):
                add(part)
        if not out:
            m = re.search(r"(?m)^\s*(?:target_file|files|target)\s*:\s*(.+)$", body[:4000])
            if m:
                for part in m.group(1).split(","):
                    add(part)
    return out


def _dc_sha_file(path):
    try:
        h = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(65536), b""):
                h.update(chunk)
        return h.hexdigest()
    except Exception:
        return ""


def _dc_region(text):
    """완료 기준을 찾을 구간: ## 완료 기준/합격 기준 절 + 완료 기준: 단일 줄."""
    lines = str(text or "").splitlines()
    grab = False
    hits = []
    for ln in lines:
        if re.match(r"^\s*#{1,4}\s*(?:완료\s*기준|합격\s*기준|DoD)", ln, re.I):
            grab = True
            continue
        if grab:
            if re.match(r"^\s*#{1,6}\s+", ln):
                grab = False
                continue
            hits.append(ln)
        if re.match(r"^\s*[-*]?\s*(?:완료\s*기준|합격\s*기준|dod)\s*[:：]", ln, re.I):
            hits.append(ln)
    return hits


def _dc_py_compile_check(path):
    try:
        with open(path, "r", encoding="utf-8") as fh:
            src = fh.read()
        compile(src, path, "exec")
        return {"type": "py_compile", "path": path, "ok": True, "detail": "compile_ok"}
    except FileNotFoundError:
        return {"type": "py_compile", "path": path, "ok": False, "detail": "missing"}
    except SyntaxError as e:
        return {"type": "py_compile", "path": path, "ok": False, "detail": "syntax_error: %s line %s" % (e.msg, e.lineno)}
    except Exception as e:
        return {"type": "py_compile", "path": path, "ok": False, "detail": str(e)[:100]}


def _dc_safe_checks(ticket_text, targets):
    """완료 기준에서 안전한 읽기 전용 검사(정규식·포함·존재·py_compile)만 실행. 임의 셸 명령 금지."""
    checks = []
    lines = _dc_region(ticket_text)
    for ln in lines:
        for m in re.finditer(r"(?:정규식|regex)\s*[:：]?\s*[`\"']([^`\"']+)[`\"']", ln, re.I):
            pat = m.group(1)
            try:
                rx = re.compile(pat[:300])
            except Exception as e:
                checks.append({"type": "regex", "pattern": pat[:120], "ok": False, "detail": "invalid_regex:%s" % str(e)[:80]})
                continue
            ok, detail = False, ""
            for t in targets:
                try:
                    with open(t, encoding="utf-8", errors="ignore") as fh:
                        if rx.search(fh.read(2_000_000)):
                            ok, detail = True, t
                            break
                except Exception:
                    continue
            checks.append({"type": "regex", "pattern": pat[:120], "ok": ok, "detail": detail or "no_match_or_no_target"})
        for m in re.finditer(r"(?:포함|contains)\s*[:：]?\s*[`\"']([^`\"']+)[`\"']", ln, re.I):
            lit = m.group(1)
            ok, detail = False, ""
            for t in targets:
                try:
                    with open(t, encoding="utf-8", errors="ignore") as fh:
                        if lit in fh.read(2_000_000):
                            ok, detail = True, t
                            break
                except Exception:
                    continue
            checks.append({"type": "contains", "literal": lit[:120], "ok": ok, "detail": detail or "not_found"})
        for m in re.finditer(r"(?:존재|exists?)\s*[:：]?\s*[`\"']([^`\"']+)[`\"']", ln, re.I):
            p = os.path.expanduser(m.group(1).strip())
            ex = os.path.exists(p)
            checks.append({"type": "exists", "path": p, "ok": ex, "detail": "exists" if ex else "missing"})
        for m in re.finditer(r"(?:py_compile|문법\s*검사)\s*[:：]?\s*[`\"']([^`\"']+)[`\"']", ln, re.I):
            checks.append(_dc_py_compile_check(os.path.expanduser(m.group(1).strip())))
        if re.search(r"py_compile|문법\s*검사", ln, re.I) and not re.search(r"(?:py_compile|문법\s*검사)\s*[:：]?\s*[`\"']", ln, re.I):
            for t in targets:
                if t.lower().endswith(".py"):
                    checks.append(_dc_py_compile_check(t))
    seen, out = set(), []
    for c in checks:
        k = json.dumps(c, ensure_ascii=False, sort_keys=True)
        if k not in seen:
            seen.add(k)
            out.append(c)
    return out


def evaluate_done_criteria(ticket, goal, paths):
    """prep 완료기준 선검사 — 기준 SHA 변경(stale_basis)·안전 검사 이미 충족(already_resolved → 슬롯 절감)."""
    res = {"tool": "done_criteria_precheck", "flag": _DC_FLAG, "enabled": True, "ticket": ticket or "",
           "ticket_text_found": False, "targets": [], "basis_sha": None, "target_sha256": None,
           "basis_match": None, "stale_basis": False, "criteria_found": False, "checkable": False,
           "checks": [], "all_passed": False, "already_resolved": False, "slot_needed": True, "slot_saved": False}
    if not flag_on(_DC_FLAG):
        res.update({"enabled": False, "skipped": True, "reason": "WORK_CORE_DONE_CRITERIA_V1=0"})
        return res
    text = _find_ticket_text(ticket) if ticket else ""
    if not text and goal:
        text = str(goal)
    res["ticket_text_found"] = bool(text)
    tg = _dc_target_paths(text, paths)
    res["targets"] = tg
    if not text:
        return res
    m = _DC_SHA_RE.search(text)
    if m:
        base_sha = m.group(1).lower()
        res["basis_sha"] = base_sha
        if tg:
            cur = _dc_sha_file(tg[0])
            res["target_sha256"] = cur or None
            if cur:
                bm = cur.lower().startswith(base_sha) if len(base_sha) < 64 else (cur.lower() == base_sha)
                res["basis_match"] = bm
                res["stale_basis"] = not bm
    checks = _dc_safe_checks(text, tg)
    res["checks"] = checks
    res["criteria_found"] = bool(_dc_region(text)) or bool(checks)
    res["checkable"] = bool(checks)
    if checks:
        res["all_passed"] = all(c.get("ok") for c in checks)
        if res["all_passed"]:
            res["already_resolved"] = True
            res["slot_needed"] = False
            res["slot_saved"] = True
    return res


# ══════════════════ 261228 WORK_CORE_PREP_COMMENT_V1: prep 완료 → 티켓 `## 무토큰 사전조사` 5줄 1회 자동 기록 ══════════════════
#   롤백: WORK_CORE_PREP_COMMENT_V1=0(또는 false/off/no) → 기록 0(기존 동작 그대로).
#   속도 1순위: 티켓 경로·중복은 queue.db(SQLite) 0.1초 조회, 역의존은 dependency_mesh_slim.json 문자열 정규식만(파싱 없음).
#   기록은 queue_board.py comment 와 같은 규칙(섹션 아래 `- [ts] **who**:` 누적)·같은 보드락(flock)·원자적 os.replace.
PREP_COMMENT_FLAG = "WORK_CORE_PREP_COMMENT_V1"
PREP_COMMENT_SECTION = "## 무토큰 사전조사"
PREP_COMMENT_WHO = "work_core.prep"
_CORE_LOCK_MOD = None


def _prep_comment_state_path():
    return os.environ.get("WORK_CORE_PREP_COMMENT_STATE") or os.path.join(STATE, "work_core_prep_comment_hashes.json")


def _prep_comment_qdb_rows(sql, args=()):
    """queue.db 0.1초 조회(읽기 전용 · 실패는 빈 목록)."""
    if not os.path.exists(QUEUE_DB):
        return []
    con = None
    try:
        con = sqlite3.connect("file:%s?mode=ro" % QUEUE_DB, uri=True, timeout=0.2)
        return con.execute(sql, args).fetchall()
    except Exception:
        return []
    finally:
        if con is not None:
            try:
                con.close()
            except Exception:
                pass


def _prep_comment_find_ticket(ticket):
    """티켓 파일 경로를 queue.db(filename) 우선으로 찾는다(폴더 전체 스캔 금지 · 이름 일치만 보조)."""
    tid = str(ticket or "").strip()
    if not tid:
        return None, {}
    rows = _prep_comment_qdb_rows(
        "SELECT filename, folder, title FROM tickets WHERE UPPER(id)=UPPER(?) LIMIT 3", (tid,))
    for fn, folder, title in rows:
        if not fn:
            continue
        cand = fn if os.path.isabs(fn) else os.path.join(QUEUE_ROOT, fn)
        if os.path.isfile(cand):
            return cand, {"id": tid, "folder": folder or "", "title": title or ""}
    import glob as _g
    pats = [os.path.join(QUEUE_ROOT, d, "*%s*.md" % tid) for d in ("대기", "보류", "완료", "진행중")]
    pats.append(os.path.join(QUEUE_ROOT, "진행중", "*", "*%s*.md" % tid))
    for pat in pats:
        for cand in _g.glob(pat):
            if os.path.isfile(cand):
                return cand, {"id": tid, "folder": "", "title": ""}
    return None, {"id": tid}


def _prep_comment_dep_counts(ticket, ticket_text):
    """의존: 선행=티켓 머리말 depends_on 개수 · 역의존=dependency_mesh_slim 에서 이 티켓을 depends_on 에 든 건수(문자열 정규식)."""
    tid = str(ticket or "").strip()
    pre = 0
    m = re.search(r"^depends_on\s*:\s*(.+)$", ticket_text or "", re.M)
    if m:
        raw = m.group(1).strip().strip("[]")
        pre = len([x for x in re.findall(r"[A-Za-z0-9가-힣][A-Za-z0-9가-힣_-]*", raw)
                   if x.lower() not in ("none", "null", "any")])
    rev = 0
    mesh = os.environ.get("WORK_CORE_DEP_MESH") or os.path.join(STATE, "dependency_mesh_slim.json")
    if tid and os.path.exists(mesh):
        try:
            with open(mesh, encoding="utf-8", errors="ignore") as fh:
                raw_mesh = fh.read()
            rev = len(re.findall(r'"depends_on"\s*:\s*\[[^\]]*?"' + re.escape(tid) + r'"', raw_mesh))
        except Exception:
            rev = 0
    return pre, rev


def _prep_comment_dup_count(ticket, goal, title=""):
    """queue.db 0.1초 중복 후보: 대기·진행중·보류 티켓 제목 키워드 매칭(자기 제외)."""
    tid = str(ticket or "").strip()
    src = (goal or "") + " " + (title or "")
    kws = []
    for w in re.findall(r"[가-힣A-Za-z0-9_-]{2,}", src):
        if w.lower() in ("티켓", "작업", "수정", "개선", "진행", "확인", "추가", "버그", "오류", "그리고"):
            continue
        if w not in kws:
            kws.append(w)
        if len(kws) >= 3:
            break
    if not kws:
        return [], []
    where = " OR ".join(["title LIKE ?"] * len(kws))
    args = tuple([tid] + ["%" + k + "%" for k in kws])
    rows = _prep_comment_qdb_rows(
        "SELECT id, folder FROM tickets WHERE folder IN ('대기','진행중','보류') AND id <> ? AND (%s) LIMIT 30" % where, args)
    ids = []
    for i, _f in rows:
        if i and i not in ids:
            ids.append(i)
    return ids, kws


def _prep_comment_holders(paths):
    """② 대상 파일 보유자 — core_lock.file_holders() 그대로 사용(지연 import 1회)."""
    global _CORE_LOCK_MOD
    out = []
    ps = [str(p).strip() for p in (paths or []) if str(p).strip()]
    if not ps:
        return out
    mod = _CORE_LOCK_MOD
    if mod is None:
        try:
            _spec = importlib.util.spec_from_file_location("work_core_core_lock_prep", CORE_LOCK_SCRIPT)
            mod = importlib.util.module_from_spec(_spec)
            _spec.loader.exec_module(mod)
        except Exception:
            mod = False
        _CORE_LOCK_MOD = mod
    if not mod:
        return out
    for p in ps:
        try:
            hs = mod.file_holders(p)
        except Exception:
            hs = []
        for h in hs or []:
            out.append({"path": p, "owner": str(h.get("owner") or ""), "id": str(h.get("id") or ""),
                        "claimed_by": str(h.get("claimed_by") or "")})
    return out


def _prep_comment_board_lock(timeout=None):
    """queue_board.py comment 와 같은 보드락 파일(flock). 다른 작업자가 큐를 잡고 있으면 기다리지 않고 건너뛴다."""
    import contextlib as _ctx
    import fcntl as _fcntl
    lp = os.environ.get("QUEUE_BOARD_LOCK") or os.path.join(HERMES, "locks", "board.lock")
    _wait = float(os.environ.get("WORK_CORE_PREP_COMMENT_LOCK_WAIT", "3") if timeout is None else timeout)

    @_ctx.contextmanager
    def _cm():
        os.makedirs(os.path.dirname(lp), exist_ok=True)
        f = open(lp, "a+", encoding="utf-8")
        got = False
        try:
            deadline = time.time() + _wait
            while True:
                try:
                    _fcntl.flock(f.fileno(), _fcntl.LOCK_EX | _fcntl.LOCK_NB)
                    got = True
                    break
                except (BlockingIOError, PermissionError):
                    if time.time() >= deadline:
                        yield False
                        return
                    time.sleep(0.02)
            yield True
        finally:
            if got:
                try:
                    _fcntl.flock(f.fileno(), _fcntl.LOCK_UN)
                except Exception:
                    pass
            f.close()
    return _cm()


def _prep_comment_build(ticket, goal, paths, res, ticket_text, title=""):
    """5줄 본문(①~⑤)과 중복 방지 해시(①~④ 내용 sha256 앞 16자)."""
    res = res if isinstance(res, dict) else {}
    dup_ids, _kws = _prep_comment_dup_count(ticket, goal, title)
    dep_pre, dep_rev = _prep_comment_dep_counts(ticket, ticket_text)
    dup_txt = "%d건" % len(dup_ids)
    if dup_ids:
        dup_txt += "(" + ",".join(dup_ids[:3]) + ")"
    line1 = "① queue.db 중복 %s · 의존 선행 %d건·역의존 %d건" % (dup_txt, dep_pre, dep_rev)
    holders = _prep_comment_holders(paths)
    if holders:
        h_txt = "%d명(%s)" % (len(holders), ", ".join("%s/%s" % (h["owner"], h["id"]) for h in holders[:2]))
    else:
        h_txt = "없음"
    line2 = "② 대상 파일 보유자 %s" % h_txt
    prepass = res.get("recipe_prepass") if isinstance(res.get("recipe_prepass"), dict) else {}
    rc_txt = str(prepass.get("summary") or "").strip()
    hits = res.get("recipe_hits")
    if hits:
        rc_txt = (rc_txt + " · recipe_hits %d" % len(hits)).strip(" ·") if isinstance(hits, (list, tuple)) else (rc_txt + " · recipe_hits 있음")
    if not rc_txt:
        rc_txt = "레시피 정보 없음"
    tsum = res.get("target_summary") if isinstance(res.get("target_summary"), list) else []
    if tsum:
        names = []
        for t in tsum[:3]:
            if not isinstance(t, dict):
                continue
            if t.get("exists"):
                _b = int(t.get("bytes") or 0)
                _bs = ("%dB" % _b) if _b < 1024 else ("%dKB" % (_b // 1024))
                names.append("%s %s/%d줄" % (os.path.basename(str(t.get("path") or "")), _bs, int(t.get("lines") or 0)))
            else:
                names.append("%s(없음)" % os.path.basename(str(t.get("path") or "")))
        ts_txt = "대상 %d개(%s)" % (len(tsum), ", ".join(names))
    elif paths:
        ts_txt = "대상 파일 %d개 요약 없음" % len(paths)
    else:
        ts_txt = "대상 파일 없음"
    line3 = "③ 조사지도·레시피: %s · %s" % (rc_txt[:140], ts_txt[:120])
    lesson = res.get("recent_lesson")
    if not lesson:
        try:
            lesson = recent_failure_lesson(ticket, paths)
        except Exception:
            lesson = None
    l_txt = re.sub(r"\s+", " ", str(lesson)).strip()[:120] if lesson else "없음"
    line4 = "④ 최근 실패 교훈: %s" % l_txt
    h16 = hashlib.sha256("\n".join([line1, line2, line3, line4]).encode("utf-8")).hexdigest()[:16]
    line5 = "⑤ 중복방지 해시 %s" % h16
    return h16, [line1, line2, line3, line4, line5]


def record_prep_comment(ticket, goal, paths, res):
    """stage_prep(--no-llm) 완료 시 티켓에 `## 무토큰 사전조사` 5줄을 1회 자동 기록.
    롤백: WORK_CORE_PREP_COMMENT_V1=0 → 기록 0(파일 무변)."""
    if not flag_on(PREP_COMMENT_FLAG):
        return {"enabled": False, "skipped": True, "recorded": False, "reason": "WORK_CORE_PREP_COMMENT_V1=0"}
    if dry_run_on():
        return {"enabled": True, "skipped": True, "recorded": False, "dry_run": True, "reason": "dry_run"}
    tid = str(ticket or "").strip()
    if not tid:
        return {"enabled": True, "skipped": True, "recorded": False, "reason": "no_ticket"}
    t0 = time.time()
    path, meta = _prep_comment_find_ticket(tid)
    if not path:
        return {"enabled": True, "skipped": True, "recorded": False, "reason": "ticket_not_found", "ticket": tid}
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            text_now = fh.read()
    except OSError as e:
        return {"enabled": True, "skipped": True, "recorded": False, "reason": "read_failed:" + str(e)[:80]}
    h16, lines5 = _prep_comment_build(tid, goal, paths, res, text_now, meta.get("title") or "")
    sp = _prep_comment_state_path()
    state = {}
    try:
        with open(sp, encoding="utf-8") as fh:
            state = json.load(fh) or {}
    except Exception:
        state = {}
    prev = state.get(tid) if isinstance(state.get(tid), dict) else {}
    if str(prev.get("hash") or "") == h16 or ("해시 " + h16) in text_now:
        if str(prev.get("hash") or "") != h16:
            try:
                state[tid] = {"hash": h16, "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "path": path}
                os.makedirs(os.path.dirname(sp), exist_ok=True)
                tmp0 = sp + ".tmp.%d" % os.getpid()
                with open(tmp0, "w", encoding="utf-8") as fh:
                    fh.write(json.dumps(state, ensure_ascii=False, indent=1))
                os.chmod(tmp0, 0o600)
                os.replace(tmp0, sp)
            except Exception:
                pass
        return {"enabled": True, "recorded": False, "skipped": True, "reason": "same_hash", "hash": h16, "ticket": tid}
    with _prep_comment_board_lock() as got:
        if not got:
            return {"enabled": True, "recorded": False, "skipped": True, "reason": "board_busy", "hash": h16, "ticket": tid}
        try:
            with open(path, encoding="utf-8", errors="ignore") as fh:
                text_now = fh.read()
        except OSError as e:
            return {"enabled": True, "recorded": False, "reason": "read_failed:" + str(e)[:80]}
        if ("해시 " + h16) in text_now:
            return {"enabled": True, "recorded": False, "skipped": True, "reason": "same_hash", "hash": h16, "ticket": tid}
        ts = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
        block = ["- [%s] **%s**" % (ts, PREP_COMMENT_WHO)] + ["  - " + ln for ln in lines5]
        norm = text_now.replace("\r\n", "\n")
        lines = norm.split("\n")
        h_idx = None
        for i, ln in enumerate(lines):
            if ln.strip() == PREP_COMMENT_SECTION:
                h_idx = i
                break
        if h_idx is None:
            base = text_now.rstrip("\n")
            new_text = (base + "\n\n" if base else "") + PREP_COMMENT_SECTION + "\n" + "\n".join(block) + "\n"
        else:
            end = len(lines)
            for j in range(h_idx + 1, len(lines)):
                if lines[j].lstrip().startswith("## "):
                    end = j
                    break
            ins = h_idx
            for j in range(end - 1, h_idx, -1):
                if lines[j].strip():
                    ins = j
                    break
            lines[ins + 1:ins + 1] = block
            new_text = "\n".join(lines).rstrip("\n") + "\n"
        try:
            import tempfile as _tf
            st_mode = stat.S_IMODE(os.stat(path).st_mode)
            fd, tmpw = _tf.mkstemp(dir=os.path.dirname(path), prefix=".t_", suffix=".md")
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(new_text)
            os.chmod(tmpw, st_mode or 0o600)
            os.replace(tmpw, path)
        except Exception as e:
            return {"enabled": True, "recorded": False, "reason": "write_failed:" + str(e)[:120], "hash": h16, "ticket": tid}
        try:
            state[tid] = {"hash": h16, "at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"), "path": path}
            os.makedirs(os.path.dirname(sp), exist_ok=True)
            tmp2 = sp + ".tmp.%d" % os.getpid()
            with open(tmp2, "w", encoding="utf-8") as fh:
                fh.write(json.dumps(state, ensure_ascii=False, indent=1))
            os.chmod(tmp2, 0o600)
            os.replace(tmp2, sp)
        except Exception:
            pass
    return {"enabled": True, "recorded": True, "hash": h16, "ticket": tid, "section": PREP_COMMENT_SECTION,
            "lines": 5, "ms": int((time.time() - t0) * 1000)}


def stage_prep(goal, ticket, paths, no_llm=False, artifact_path=""):
    secret_hits = detect_secret_inputs(goal, ticket, " ".join(paths or []))
    if secret_hits:
        return {
            "stage": "prep",
            "ok": False,
            "blocked": True,
            "reason": "secret_input_detected",
            "secret_types": secret_hits,
            "executor_called": False,
        }
    locked = detect_locked_paths(paths)
    prepass = run_recipe_prepass(ticket, goal, paths)  # WIRE 3: 0토큰 레시피 선처리(롤백 RECIPE_PREPASS_REAL_V1=0)
    done_criteria = evaluate_done_criteria(ticket, goal, paths)  # WORK_CORE_DONE_CRITERIA_V1
    if not os.path.exists(PREFLIGHT):
        return {"stage": "prep", "ok": False, "error": "free_preflight.py missing", "locked_paths": locked,
                "recipe_prepass": prepass, "done_criteria": done_criteria,
                "stale_basis": bool(done_criteria.get("stale_basis")),
                "already_resolved": bool(done_criteria.get("already_resolved")),
                "slot_needed": bool(done_criteria.get("slot_needed")),
                "slot_saved": bool(done_criteria.get("slot_saved"))}
    cmd = [sys.executable, PREFLIGHT]
    if goal:
        cmd += ["--goal", goal]
    if ticket:
        cmd += ["--ticket", ticket]
    if paths:
        cmd += ["--paths"] + list(paths)
    # 261227 fix: prep 기본 --no-llm(35초 무료 LLM 대기 방지). 필요 시 WORK_CORE_PREFLIGHT_LLM=1.
    use_llm = os.getenv("WORK_CORE_PREFLIGHT_LLM", "0").strip().lower() in ("1", "true", "on", "yes")
    if no_llm or not use_llm:
        cmd += ["--no-llm"]
    out, err, rc = run_cmd(cmd, timeout=45)
    # Fix #1 & #2: rc must be exact int 0 (not bool False), and recipe output/artifact must exist when artifact_path is expected
    rc_ok = is_rc_zero(rc)
    has_output = bool((out or "").strip())
    artifact_ok = True
    if artifact_path:
        ap_exp = os.path.expanduser(artifact_path)
        artifact_ok = os.path.exists(ap_exp) and os.path.getsize(ap_exp) > 0
    ok = rc_ok and has_output and artifact_ok
    res = {
        "stage": "prep",
        "ok": ok,
        "rc": rc,
        "has_output": has_output,
        "artifact_ok": artifact_ok,
        "locked_paths": locked,
        "slot_pack": out[:2000],
        "stderr": err[:300],
        "recipe_prepass": prepass,
    }
    # WORK_CORE_DONE_CRITERIA_V1: 완료기준 선검사 결과(기준 SHA 변경·안전 검사 이미 충족 → 슬롯 절감).
    res["done_criteria"] = done_criteria
    res["stale_basis"] = bool(done_criteria.get("stale_basis"))
    res["already_resolved"] = bool(done_criteria.get("already_resolved"))
    res["slot_needed"] = bool(done_criteria.get("slot_needed"))
    res["slot_saved"] = bool(done_criteria.get("slot_saved"))
    # 4단계 효율: 0토큰 레시피로 종결되지 못한 건(미매칭 포함)은 대상 파일 sha256·줄 수만 가볍게 요약 첨부(통째 읽기 방지).
    if prepass.get("enabled") and not prepass.get("zero_token_done"):
        res["target_summary"] = summarize_targets(paths, goal)
        res["prep_summary"] = "%s · 대상 파일 %d개 sha256·줄 수 요약" % (prepass.get("summary") or "", len(res["target_summary"]))
    elif prepass.get("enabled"):
        res["prep_summary"] = prepass.get("summary") or ""
    if done_criteria.get("enabled") and done_criteria.get("criteria_found"):
        _dc_tail = "완료기준 선검사 " + ("이미 충족 · 슬롯 절감" if done_criteria.get("already_resolved") else "미충족")
        res["prep_summary"] = ((res.get("prep_summary") or "") + " · " + _dc_tail).strip(" ·")
    # 261228 WORK_CORE_PREP_COMMENT_V1: prep(--no-llm) 완료 → 티켓에 `## 무토큰 사전조사` 5줄 1회 자동 기록(롤백 0).
    if ticket and (no_llm or not use_llm):
        try:
            res["prep_comment"] = record_prep_comment(ticket, goal, paths, res)
        except Exception as _pc_exc:
            res["prep_comment"] = {"enabled": True, "recorded": False, "error": str(_pc_exc)[:160]}
    return res


def stage_exec(ticket, exception=False, heavy_audit=False, codex_available=False):
    worker = "exception_main_pickle" if exception else choose_worker(heavy_audit, codex_available)
    return {
        "stage": "exec",
        "mode": get_mode(),
        "worker": worker,
        "codex_expiry_date": CODEX_EXPIRY_DATE,
        "ticket": ticket,
    }


def _ui_unmapped_fallback_check(tgt, ep):
    """261227 UI_UNMAPPED_FALLBACK_V1: 라우트 미매핑 UI 파일도 skipped-ok 로 통과시키지 않는다.
    만진 파일만 실제로 검사한다(.js node --check · .css 중괄호 균형 · .html 태그 존재, 전부 비어 있지 않음 필수).
    검사 불가(node 없음 등)는 fail-closed. 롤백: UI_UNMAPPED_FALLBACK_V1=0 (옛 skipped-ok 복귀)."""
    base = {"tool": "ui_unmapped_fallback", "target": tgt, "route": "", "hard_block": True,
            "reason": "ui_route_unmapped_fallback"}
    try:
        with open(ep, "rb") as fh:
            data = fh.read()
    except Exception as e:
        return dict(base, ok=False, detail="read_error:" + type(e).__name__)
    if not data.strip():
        return dict(base, ok=False, detail="empty_file")
    low = ep.lower()
    if low.endswith(".js"):
        node = shutil.which("node")
        if not node:
            return dict(base, ok=False, detail="node_missing_fail_closed")
        _, err, rc = run_cmd([node, "--check", ep], timeout=15)
        return dict(base, ok=is_rc_zero(rc), rc=rc, detail="node_check" if is_rc_zero(rc) else err[:300])
    txt = data.decode("utf-8", errors="ignore")
    if low.endswith(".css"):
        ok = txt.count("{") > 0 and txt.count("{") == txt.count("}")
        return dict(base, ok=ok, detail="css_brace_balance:%d/%d" % (txt.count("{"), txt.count("}")))
    ok = "<" in txt and ">" in txt
    return dict(base, ok=ok, detail="html_tag_present" if ok else "html_tag_missing")


def stage_verify(target, skip_verify=False, is_new_ticket=False, refs_count=None, ui_related=None, artifact_path="",
                 recipe_rc=None, recipe_output=None, touched=None, claim_rc=None, ticket=""):
    mode = get_mode()
    if skip_verify:
        if mode == "ENFORCE":
            return {
                "stage": "verify",
                "ok": False,
                "mode": mode,
                "reason": "skip_verify_blocked_in_enforce",
                "checks": [],
            }
        return {"stage": "verify", "ok": True, "skipped": True, "mode": mode, "checks": []}

    checks = []

    # WIRE 1 (DONE_CHECK_GATE_V1): 빈손 rc=0 차단 — 완료 주장 rc 는 정확히 int 0 + 비어 있지 않은 산출물 경로.
    if claim_rc is not None and flag_on("DONE_CHECK_GATE_V1"):
        checks.append(done_check_gate(claim_rc, artifact_path))

    # Fix #1 & #2: Recipe rc must be exact int 0 (not bool False) and produce non-empty artifact/output
    if recipe_rc is not None:
        if flag_on("DONE_CHECK_GATE_V1"):
            checks.append(dict(done_check_gate(recipe_rc, artifact_path), tool="recipe_result_check"))
        else:
            rc_ok = is_rc_zero(recipe_rc)
            has_out = bool((recipe_output or "").strip()) if recipe_output is not None else False
            art_ok = bool(artifact_path and os.path.exists(os.path.expanduser(artifact_path)) and os.path.getsize(os.path.expanduser(artifact_path)) > 0)
            checks.append({
                "tool": "recipe_result_check",
                "rc": recipe_rc,
                "rc_is_int_zero": rc_ok,
                "has_output_or_artifact": has_out or art_ok,
                "ok": rc_ok and (has_out or art_ok),
            })

    if artifact_path:
        ap_exp = os.path.expanduser(artifact_path)
        art_ok = os.path.exists(ap_exp) and os.path.getsize(ap_exp) > 0
        checks.append({"tool": "artifact_check", "path": ap_exp, "ok": art_ok})

    # 4단계 효율: touched files 확장자별로만 실행(.py→py_compile, .html/.css/.js→ui_dynamic_gate).
    all_targets = []
    for t in ([target] if target else []) + list(touched or []):
        t = str(t or "").strip()
        if t and t not in all_targets:
            all_targets.append(t)

    if not all_targets and not checks:
        return _immunity_replay_on_verify({
            "stage": "verify",
            "ok": False,
            "mode": mode,
            "reason": "missing_verify_target",
            "checks": [],
            "note": "빈 검증 통과 차단: --target 지정 필요",
        }, ticket, target, touched)

    UI_EXT = (".html", ".htm", ".css", ".js")
    for tgt in all_targets:
        ep = os.path.expanduser(tgt)
        # 261227 fix: 존재하는 로컬 .html/.css/.js 도 UI 게이트를 타도록(반전 분기 제거).
        ui_route = ""
        if os.path.exists(UI_GATE):
            if tgt.startswith("/") and not os.path.exists(ep):
                ui_route = tgt
            elif os.path.isfile(ep) and ep.lower().endswith(UI_EXT):
                ui_route = _ui_route_for_target(tgt, ep)
        if ui_route:
            out, err, rc = run_cmd([sys.executable, UI_GATE, ui_route], timeout=60)
            # Fix #5: UI gate failure ALWAYS blocks DONE, regardless of WARN/ENFORCE mode
            try:
                j = json.loads(out)
                _issues = sum(len(v.get("issues", [])) for v in (j.get("routes") or {}).values())
                ok = is_rc_zero(rc) and bool(j.get("canary_ok")) and bool(j.get("layout_canary_ok", True)) and _issues == 0
            except Exception:
                ok = is_rc_zero(rc) and '"issues": []' in out
            checks.append({"tool": "ui_dynamic_gate", "target": tgt, "route": ui_route, "rc": rc, "ok": ok, "hard_block": True, "tail": out[-600:]})
        elif os.path.isfile(ep) and ep.lower().endswith(UI_EXT):
            if flag_on("UI_UNMAPPED_FALLBACK_V1"):
                checks.append(_ui_unmapped_fallback_check(tgt, ep))
            else:
                checks.append({"tool": "ui_dynamic_gate", "target": tgt, "route": "", "ok": True,
                               "skipped": True, "reason": "ui_route_unmapped"})
        elif ep.endswith(".py") and os.path.exists(ep):
            if dry_run_on() and _dry_run_guard_on():
                # 85: dry-run 에서는 .pyc 를 쓰지 않는 읽기 전용 AST 문법 검사(하위 쓰기 차단).
                _, err, rc = run_cmd([sys.executable, "-B", "-c",
                                      "import ast,sys; ast.parse(open(sys.argv[1],'rb').read(), sys.argv[1])", ep], timeout=15)
                checks.append({"tool": "py_compile", "target": ep, "rc": rc, "ok": is_rc_zero(rc), "err": err[:300],
                               "dry_run_readonly_ast": True})
            else:
                _, err, rc = run_cmd([sys.executable, "-m", "py_compile", ep], timeout=15)
                checks.append({"tool": "py_compile", "target": ep, "rc": rc, "ok": is_rc_zero(rc), "err": err[:300]})
        elif os.path.isdir(ep):
            py_files = [os.path.join(ep, f) for f in os.listdir(ep) if f.endswith(".py")][:20]
            bad = []
            for pf in py_files:
                if dry_run_on() and _dry_run_guard_on():
                    _, _, rc = run_cmd([sys.executable, "-B", "-c",
                                        "import ast,sys; ast.parse(open(sys.argv[1],'rb').read(), sys.argv[1])", pf], timeout=10)
                else:
                    _, _, rc = run_cmd([sys.executable, "-m", "py_compile", pf], timeout=10)
                if not is_rc_zero(rc):
                    bad.append(pf)
            checks.append({"tool": "dir_py_compile", "count": len(py_files), "bad": bad, "ok": not bad})

        gitleaks = shutil.which("gitleaks")
        if gitleaks and os.path.exists(ep):
            out, err, rc = run_cmd([gitleaks, "detect", "--no-git", "--source", ep, "--exit-code", "1"], timeout=25)
            checks.append({"tool": "gitleaks", "target": ep, "rc": rc, "ok": is_rc_zero(rc), "tail": (out or err)[-250:]})

    # Fix #3: REFS=0 only blocks UI-related new tickets, never unrelated backend/data tasks
    if is_new_ticket and refs_count is not None and refs_count <= 0:
        if is_ui_related_target(target, ui_related):
            checks.append({"tool": "refs_check", "refs_count": refs_count, "ui_related": True, "ok": mode != "ENFORCE", "warn": mode == "WARN"})
        else:
            checks.append({"tool": "refs_check", "refs_count": refs_count, "ui_related": False, "skipped_non_ui": True, "ok": True})

    if not checks:
        _res = {"stage": "verify", "ok": False, "mode": mode, "reason": "no_applicable_checker", "checks": []}
        return _immunity_record_on_verify(_immunity_replay_on_verify(_res, ticket, target, touched), ticket, target)
    _res = {"stage": "verify", "ok": all(c.get("ok") for c in checks), "mode": mode, "checks": checks}
    return _immunity_record_on_verify(_immunity_replay_on_verify(_res, ticket, target, touched), ticket, target)


def _is_failure_report(report):
    v = report.get("verify") or {}
    if str(report.get("status") or "") in ("BLOCKED_VERIFY", "BLOCKED_SECRET_INPUT"):
        return True
    if report.get("outcome") in ("FAIL", "HOLD"):
        return True
    if v and not v.get("ok") and not v.get("skipped"):
        return True
    return False


def _failure_signature(report):
    if not _is_failure_report(report):
        return ""
    v = report.get("verify") or {}
    reason = str(v.get("reason") or report.get("reason") or "").strip()
    if not reason:
        bad = sorted(str(c.get("tool") or "?") for c in (v.get("checks") or []) if not c.get("ok"))
        reason = ("checks_failed:" + ",".join(bad)) if bad else "unknown"
    tid = str(report.get("ticket") or report.get("query") or "-").strip()
    return f"{tid} | {reason}"


def _count_failure_signature(sig, limit=2):
    """같은 실패 서명이 work_core_runs(보관 포함)에 몇 번 누적됐는지(2에서 멈춤)."""
    if not sig:
        return 0
    tid = sig.split(" | ", 1)[0]
    cnt = 0
    for d in (WORK_CORE_RUNS_DIR, WORK_CORE_ARCHIVE_DIR):
        if not os.path.isdir(d):
            continue
        try:
            names = sorted((n for n in os.listdir(d) if n.startswith("run_") and n.endswith(".json")), reverse=True)
        except Exception:
            continue
        for n in names:
            try:
                with open(os.path.join(d, n), encoding="utf-8", errors="ignore") as fh:
                    txt = fh.read()
            except Exception:
                continue
            if tid and tid != "-" and tid not in txt:
                continue
            try:
                rep = json.loads(txt)
            except Exception:
                continue
            if _failure_signature(rep) == sig:
                cnt += 1
                if cnt >= limit:
                    return cnt
    return cnt


def append_lesson_if_blocked(report):
    """close: 동일 실패 2회 누적 시 lessons_work_core.md 에 1줄 자동 기록(중복 기록 0)."""
    sig = _failure_signature(report)
    if not sig:
        return None
    cnt = _count_failure_signature(sig)
    if cnt < 2:
        return None
    ticket = str(report.get("ticket") or report.get("query") or "-").strip()
    reason = sig.split(" | ", 1)[1] if " | " in sig else ""
    try:
        if os.path.exists(LESSONS_LOG):
            with open(LESSONS_LOG, encoding="utf-8", errors="ignore") as fh:
                for ln in fh:
                    if ticket in ln and (not reason or reason in ln):
                        return None
    except Exception:
        pass
    os.makedirs(os.path.dirname(LESSONS_LOG), exist_ok=True)
    ts = time.strftime("%Y-%m-%d %H:%M")
    status = report.get("status") or report.get("outcome") or "FAIL"
    with open(LESSONS_LOG, "a", encoding="utf-8") as fh:
        fh.write(f"- [{ts}] {ticket} | {status} ({reason}) — 동일 실패 {cnt}회 누적 교훈\n")
    return LESSONS_LOG


def rotate_work_core_runs():
    """close: 티켓별 최신 1건 + 최근 실패 1건만 남기고 오래된 영수증은 _archive/ 로 이동(삭제 rm 0)."""
    if not os.path.isdir(WORK_CORE_RUNS_DIR):
        return {"moved": 0}
    groups = {}
    try:
        names = [n for n in os.listdir(WORK_CORE_RUNS_DIR) if n.startswith("run_") and n.endswith(".json")]
    except Exception:
        return {"moved": 0}
    for n in names:
        p = os.path.join(WORK_CORE_RUNS_DIR, n)
        try:
            with open(p, encoding="utf-8", errors="ignore") as fh:
                d = json.load(fh)
        except Exception:
            continue
        key = str(d.get("ticket") or d.get("query") or "").strip() or "_no_ticket"
        groups.setdefault(key, []).append((n, p, _is_failure_report(d)))
    moved = 0
    for key, items in groups.items():
        if len(items) <= 2:
            continue
        items.sort(key=lambda x: x[0])
        latest_n, latest_p, latest_fail = items[-1]
        keep = {latest_n}
        prev_fail = next((n for n, p, fail in reversed(items[:-1]) if fail), None)
        if prev_fail:
            keep.add(prev_fail)
        elif latest_fail:
            # 최신이 실패여도 직전 성공 영수증 1건은 남겨 queue_board 대조가 끊기지 않게 한다.
            prev_ok = next((n for n, p, fail in reversed(items[:-1]) if not fail), None)
            if prev_ok:
                keep.add(prev_ok)
        for n, p, fail in items:
            if n in keep:
                continue
            try:
                os.makedirs(WORK_CORE_ARCHIVE_DIR, exist_ok=True)
                dst = os.path.join(WORK_CORE_ARCHIVE_DIR, n)
                if os.path.exists(dst):
                    base, ext = os.path.splitext(n)
                    dst = os.path.join(WORK_CORE_ARCHIVE_DIR, f"{base}__{int(time.time() * 1000)}{ext}")
                os.replace(p, dst)
                moved += 1
            except Exception:
                pass
    return {"moved": moved}


def stage_close(report, notify=False):
    if dry_run_on() and _dry_run_guard_on():
        # 85: dry-run 에서는 영수증·교훈·회전·통신 어느 것도 쓰지 않는다.
        return {"stage": "close", "dry_run": True, "skipped": True, "would_save": WORK_CORE_RUNS_DIR,
                "lesson_logged": None, "rotated": 0, "notified": False}
    _resume_stamp_receipt(report)
    stamp_boundary_trace3(report)   # 261227 LASTSHOT-2: (ticket·lease_epoch·artifact_sha256) 영수증 자동 기록 · 롤백 BOUNDARY_TRACE3_V1=0
    stamp_in_toto_receipt(report)   # 261228 WORK_CORE↔IN_TOTO: 5요소(input_rev·worker·cmd·artifact_sha256·chain_digest) 직결 · 롤백 IN_TOTO_WORKCORE_WIRE_V1=0
    out_dir = WORK_CORE_RUNS_DIR
    os.makedirs(out_dir, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    ms = int((time.time() % 1) * 1000)
    base = f"run_{ts}_{ms:03d}_{os.getpid()}"
    path = os.path.join(out_dir, base + ".json")
    n = 1
    while os.path.exists(path):
        path = os.path.join(out_dir, f"{base}_{n}.json")
        n += 1
    with open(path, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    lesson_path = append_lesson_if_blocked(report)
    w3_lesson = None
    try:  # 261227 WAVE3 T26·T39: 성공패턴 1줄 환류 / 실패 오류 정규화 압축(롤백 WAVE3_LEARN_LESSON_V1=0)
        import combo_wave3_loops as _w3mod
        w3_lesson = _w3mod.learn_from_report(report)
    except Exception:
        w3_lesson = None
    rotated = rotate_work_core_runs()
    _stg_close = stage_signal("close", ticket=str(report.get("ticket") or ""),
                              worker=str(report.get("lease_token") or ""), res=report)
    notified = False
    if notify and os.path.exists(TEAM_BUS):
        msg = f"[work_core v3.3] {report.get('ticket') or report.get('query')} | {report.get('status')} | 증거={os.path.basename(path)}"
        # 261227 fix: team_bus 실제 CLI — send <#토픽> "내용" [--from] [--kind info|wake]
        _, _, rc = run_cmd([sys.executable, TEAM_BUS, "send", "#총괄", msg, "--from", "pickle", "--kind", "info"], timeout=20)
        notified = is_rc_zero(rc)
    _close_out = {"stage": "close", "saved": path, "lesson_logged": lesson_path, "rotated": rotated.get("moved", 0), "notified": notified, "wave3_lesson": w3_lesson}
    if _stg_close:
        _close_out["stage_signal"] = _stg_close
    return _close_out


def main():
    ap = argparse.ArgumentParser(description="Single 5-stage 0-won workflow entrypoint (v3.1)")
    ap.add_argument("--dry-run", action="store_true", help="261227-361 (85): 하위 쓰기·재시작 차단 미리보기")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_in = sub.add_parser("intake")
    p_in.add_argument("--query", default="")
    p_in.add_argument("--ticket", default="")
    p_in.add_argument("--lease-token", default="")
    p_in.add_argument("--worker", default="", help="호출 일꾼 이름(없으면 진행중 티켓 claimed_by 사용)")
    p_in.add_argument("--paths", nargs="*", default=[], help="대상 파일(있으면 core_lock 충돌·파일 교훈 확인)")
    p_in.add_argument("--dry-run", action="store_true", default=argparse.SUPPRESS, help="261227-361 (85) dry-run 가드")

    p_rb = sub.add_parser("rebase-once", help="WORK_CORE_REBASE_ONCE_V1: 지연 패치 0원 자동 재적용 1회")
    p_rb.add_argument("--target", "--target-path", dest="target", required=True, help="패치 대상 파일 경로")
    p_rb.add_argument("--old-snippet", default=None, help="원래(old) 조각 텍스트")
    p_rb.add_argument("--old-file", default=None, help="원래(old) 조각이 든 파일 경로")
    p_rb.add_argument("--new-snippet", default=None, help="바꿀(new) 조각 텍스트")
    p_rb.add_argument("--new-file", default=None, help="바꿀(new) 조각이 든 파일 경로")
    p_rb.add_argument("--dry-run", action="store_true", default=argparse.SUPPRESS, help="261227-361 (85) dry-run 가드")

    p_bc = sub.add_parser("bisect-compare", help="261227-361 (90): scripts git 리포 정상/실패 커밋 비교 + git bisect run 계획")
    p_bc.add_argument("--good", required=True, help="정상(통과) 커밋")
    p_bc.add_argument("--bad", required=True, help="실패 커밋")
    p_bc.add_argument("--path", default="", help="원인 경로 필터(선택)")
    p_bc.add_argument("--test-cmd", default="", help="git bisect run 에 넘길 검사 명령(선택, 계획에만 표시)")

    p_ir = sub.add_parser("immunity-replay", help="261227 gate_fix: 쌓인 반례(error_immunity_cases.jsonl) 자동 재시험")
    p_ir.add_argument("--ticket", default="", help="이 티켓의 반례만")
    p_ir.add_argument("--target", action="append", default=[], help="이 파일의 반례만(반복 가능)")
    p_ir.add_argument("--all", action="store_true", dest="all_cases", help="실제 미해결 반례 전부")
    p_ir.add_argument("--dry-run", action="store_true", default=argparse.SUPPRESS, help="resolved 기록 쓰기 생략")

    p_ve = sub.add_parser("verify")
    p_ve.add_argument("--target", default="")
    p_ve.add_argument("--skip-verify", action="store_true")
    p_ve.add_argument("--is-new", action="store_true")
    p_ve.add_argument("--refs-count", type=int, default=None)
    p_ve.add_argument("--ui-related", action="store_true", default=None)
    p_ve.add_argument("--artifact", default="")
    p_ve.add_argument("--ticket", default="")
    p_ve.add_argument("--lease-token", default="")
    p_ve.add_argument("--touched", nargs="*", default=[], help="touched files(확장자별로만 검사)")
    p_ve.add_argument("--rc", type=int, default=None, help="완료 주장 rc — DONE_CHECK_GATE_V1: int 0 + 비어 있지 않은 --artifact 만 통과")
    p_ve.add_argument("--dry-run", action="store_true", default=argparse.SUPPRESS, help="261227-361 (85) dry-run 가드")

    p_pr = sub.add_parser("prep")
    p_pr.add_argument("--goal", default="")
    p_pr.add_argument("--ticket", default="")
    p_pr.add_argument("--paths", nargs="*", default=[])
    p_pr.add_argument("--artifact", default="")
    p_pr.add_argument("--no-llm", action="store_true")
    p_pr.add_argument("--lease-token", default="")
    p_pr.add_argument("--dry-run", action="store_true", default=argparse.SUPPRESS, help="261227-361 (85) dry-run 가드")

    p_run = sub.add_parser("run")
    p_run.add_argument("--ticket", default="")
    p_run.add_argument("--query", default="")
    p_run.add_argument("--goal", default="")
    p_run.add_argument("--paths", nargs="*", default=[])
    p_run.add_argument("--target", default="")
    p_run.add_argument("--skip-verify", action="store_true")
    p_run.add_argument("--is-new", action="store_true")
    p_run.add_argument("--refs-count", type=int, default=None)
    p_run.add_argument("--ui-related", action="store_true", default=None)
    p_run.add_argument("--artifact", default="")
    p_run.add_argument("--lease-token", default="")
    p_run.add_argument("--touched", nargs="*", default=[])
    p_run.add_argument("--rc", type=int, default=None)
    p_run.add_argument("--no-llm", action="store_true")
    p_run.add_argument("--exception", action="store_true")
    p_run.add_argument("--heavy-audit", action="store_true")
    p_run.add_argument("--codex-available", action="store_true")
    p_run.add_argument("--notify", action="store_true")
    p_run.add_argument("--dry-run", action="store_true", default=argparse.SUPPRESS, help="261227-361 (85) dry-run 가드")

    args = ap.parse_args()
    global _DRY_RUN_ACTIVE
    _DRY_RUN_ACTIVE = bool(getattr(args, "dry_run", False))
    if not is_enabled():
        print(json.dumps({"ok": True, "bypassed": "rollback_switch_0"}, ensure_ascii=False))
        return

    if args.cmd == "rebase-once":
        old_s, new_s = args.old_snippet, args.new_snippet
        if old_s is None and args.old_file:
            try:
                with open(os.path.expanduser(args.old_file), encoding="utf-8") as fh:
                    old_s = fh.read()
            except OSError as e:
                print(json.dumps({"ok": False, "status": "CONFLICT_MANUAL_NEEDED",
                                  "reason": "old_file_read_failed: %s" % e}, ensure_ascii=False, indent=2))
                sys.exit(2)
        if new_s is None and args.new_file:
            try:
                with open(os.path.expanduser(args.new_file), encoding="utf-8") as fh:
                    new_s = fh.read()
            except OSError as e:
                print(json.dumps({"ok": False, "status": "CONFLICT_MANUAL_NEEDED",
                                  "reason": "new_file_read_failed: %s" % e}, ensure_ascii=False, indent=2))
                sys.exit(2)
        if old_s is None:
            print(json.dumps({"ok": False, "status": "CONFLICT_MANUAL_NEEDED",
                              "reason": "old_snippet_required"}, ensure_ascii=False, indent=2))
            sys.exit(2)
        if dry_run_on() and _dry_run_guard_on():
            print(json.dumps({"ok": True, "status": "DRY_RUN", "dry_run": True, "target": args.target,
                              "would": "rebase_once", "old_len": len(old_s),
                              "new_len": len("" if new_s is None else new_s)}, ensure_ascii=False, indent=2))
            return
        rb = try_rebase_patch_once(args.target, old_s, "" if new_s is None else new_s)
        print(json.dumps(rb, ensure_ascii=False, indent=2))
        if rb.get("status") in ("REBASED_OK", "DISABLED"):
            return
        sys.exit(2)
    if args.cmd == "bisect-compare":
        res = bisect_compare_commits(args.good, args.bad, path=args.path, test_cmd=args.test_cmd)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        if not res.get("ok"):
            sys.exit(2)
        return
    if args.cmd == "immunity-replay":
        _ir_all = bool(args.all_cases) or (not args.ticket and not args.target)
        res = immunity_recheck(ticket=args.ticket, targets=args.target, all_cases=_ir_all)
        print(json.dumps(res, ensure_ascii=False, indent=2))
        return
    if args.cmd == "intake":
        res = stage_intake(args.query, args.ticket, worker=args.worker, paths=args.paths, lease_token=args.lease_token)
        _stg = stage_signal("intake", ticket=args.ticket or args.query, worker=args.worker, res=res, paths=args.paths)
        if _stg:
            res["stage_signal"] = _stg
        print(json.dumps(res, ensure_ascii=False, indent=2))
        if not res.get("ok", True):
            sys.exit(2)
        return
    if args.cmd == "prep":
        res = stage_prep(args.goal, args.ticket, args.paths, no_llm=args.no_llm, artifact_path=args.artifact)
        _stg = stage_signal("prep", ticket=args.ticket, res=res, paths=args.paths)
        if _stg:
            res["stage_signal"] = _stg
        print(json.dumps(res, ensure_ascii=False, indent=2))
        if res.get("blocked"):
            sys.exit(2)
        return
    if args.cmd == "verify":
        # 261227 IDEA-2 (WORK_CORE_RESUME_STEP_V1): 구 lease_token 재사용·같은 입력 중복 verify 는 실행 전에 HOLD.
        _vpaths = [p for p in ([args.target] if args.target else []) + list(args.touched or []) if str(p or "").strip()]
        _vg = resume_guard(args.ticket, args.lease_token, _vpaths, phase="verify") if resume_step_enabled() else None
        if _vg is not None and _vg.get("verdict") == "HOLD":
            _resume_log_hold(args.ticket, "verify", _vg)
            _hres = {"stage": "verify", "ok": False, "hold": True, "mode": get_mode(),
                     "reason": "resume_hold:" + str(_vg.get("reason") or ""), "checks": [],
                     "ticket": args.ticket, "lease_token": _vg.get("lease_token") or "",
                     "committed_step": "verify", "input_rev": _vg.get("input_rev"), "resume": _vg,
                     "outcome": "HOLD", "receipt": None,
                     "note": "재개 무결성 HOLD — 새 영수증을 쓰지 않고 기존 커밋 영수증을 보존"}
            _stg = stage_signal("verify", ticket=args.ticket, res=_hres)
            if _stg:
                _hres["stage_signal"] = _stg
            print(json.dumps(_hres, ensure_ascii=False, indent=2))
            sys.exit(2)
        res = stage_verify(
            args.target,
            skip_verify=args.skip_verify,
            is_new_ticket=args.is_new,
            refs_count=args.refs_count,
            ui_related=args.ui_related,
            artifact_path=args.artifact,
            touched=args.touched,
            claim_rc=args.rc,
            ticket=args.ticket,
        )
        if _vg is not None:
            res["resume"] = _vg
            res["committed_step"] = "verify"
            res["input_rev"] = _vg.get("input_rev")
            res["input_paths"] = _vg.get("input_paths") or []
        if args.ticket:
            ltok = extract_lease_token(args.ticket, args.lease_token)
            vrep = {
                "ticket": args.ticket,
                "lease_token": ltok,
                "verify": res,
                "status": "READY_TO_CLOSE" if res.get("ok") else "BLOCKED_VERIFY",
            }
            if _vg is not None:
                vrep["committed_step"] = "verify"
                vrep["input_rev"] = _vg.get("input_rev")
                vrep["input_paths"] = _vg.get("input_paths") or []
                vrep["resume"] = _vg
            vrep["immunity_checked_count"] = int(res.get("immunity_checked_count") or 0)
            vrep["outcome"] = classify_outcome(vrep)
            _stg = stage_signal("verify", ticket=args.ticket, res=res)
            if _stg:
                res["stage_signal"] = _stg
            try:  # 261227 WAVE3 T44: 실행 결과 + 완료기준 묶음 검증 요약(롤백 WAVE3_BUNDLE_SUMMARY_V1=0)
                import combo_wave3_loops as _w3b
                _w3b_res = _w3b.bundle_summary(vrep)
                if _w3b_res:
                    vrep["bundle"] = _w3b_res
            except Exception:
                pass
            vrep["close"] = stage_close(vrep, notify=False)
            res["ticket"] = args.ticket
            if vrep.get("bundle"):
                res["bundle"] = vrep["bundle"]
            res["lease_token"] = ltok
            res["outcome"] = vrep["outcome"]
            res["receipt"] = vrep["close"].get("saved")
            res["lease_epoch"] = vrep.get("lease_epoch")
            res["artifact_sha256"] = vrep.get("artifact_sha256")
        print(json.dumps(res, ensure_ascii=False, indent=2))
        if not res.get("ok"):
            sys.exit(2)
        return

    report = {"ticket": args.ticket, "lease_token": extract_lease_token(args.ticket, args.lease_token), "query": args.query or args.goal or args.ticket}
    # Fix #4: Secret check BEFORE intake/prep/exec
    secret_hits = detect_secret_inputs(report["query"], args.goal, args.ticket, " ".join(args.paths or []))
    if secret_hits:
        report["status"] = "BLOCKED_SECRET_INPUT"
        report["reason"] = "secret_input_detected"
        report["secret_types"] = secret_hits
        report["executor_called"] = False
        report["close"] = stage_close(report, notify=args.notify)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        sys.exit(2)

    # 261227 WAVE3 T04: E2E 단계 시간 기록/병목 Top1 타이머 (롤백 WAVE3_E2E_TIMER_V1=0)
    _w3mod = None
    _w3_timer = None
    try:
        import combo_wave3_loops as _w3mod
        if _w3mod.flag_on("WAVE3_E2E_TIMER_V1"):
            _w3_timer = _w3mod.StageTimer()
    except Exception:
        _w3mod = None
        _w3_timer = None
    _rpaths = [p for p in (list(args.paths or []) + ([args.target] if args.target else []) + list(args.touched or [])) if str(p or "").strip()]
    report["intake"] = stage_intake(report["query"], args.ticket, paths=(_rpaths or args.paths), lease_token=args.lease_token)
    _stg = stage_signal("intake", ticket=args.ticket or report["query"], res=report["intake"], paths=args.paths)
    if _stg:
        report["intake"]["stage_signal"] = _stg
    if _w3_timer:
        _w3_timer.mark("intake")
    _rinfo = report["intake"].get("resume") or {}
    if report["intake"].get("hold"):
        # 261227 IDEA-2 (WORK_CORE_RESUME_STEP_V1): 재개 무결성 HOLD — 새 영수증을 쓰지 않는다(기존 커밋 영수증 보존), 중복 실행 0.
        report["status"] = "HOLD"
        report["hold"] = True
        report["reason"] = report["intake"].get("reason")
        report["outcome"] = "HOLD"
        report["close"] = {"stage": "close", "skipped": True, "reason": "resume_hold_no_receipt"}
        print(json.dumps(report, ensure_ascii=False, indent=2))
        sys.exit(2)
    if _rinfo.get("enabled") and not _rinfo.get("skipped"):
        report["resume"] = _rinfo
        report["committed_step"] = "intake"
        report["input_rev"] = _rinfo.get("input_rev")
        report["input_paths"] = _rinfo.get("input_paths") or []
    _rskip = list(_rinfo.get("skip_steps") or []) if _rinfo.get("verdict") == "RESUME_OK" else []
    if "prep" in _rskip:
        # 중단 후 재개: 이미 커밋된 prep 는 다시 돌리지 않는다(중복 실행 0).
        report["prep"] = {"stage": "prep", "skipped": True, "reason": "resume_committed_step",
                          "resumed_from": _rinfo.get("resume_from"), "input_rev": _rinfo.get("input_rev")}
    else:
        report["prep"] = stage_prep(args.goal or report["query"], args.ticket, args.paths, no_llm=args.no_llm, artifact_path=args.artifact)
    _stg = stage_signal("prep", ticket=args.ticket, res=report["prep"], paths=args.paths)
    if _stg:
        report["prep"]["stage_signal"] = _stg
    if _w3_timer:
        _w3_timer.mark("prep")
    _prepass = (report.get("prep") or {}).get("recipe_prepass") or {}
    _dc_run = (report.get("prep") or {}).get("done_criteria") or {}
    if "exec" in _rskip:
        # 중단 후 재개: 이미 커밋된 exec 는 다시 실행하지 않는다(중복 실행 0).
        report["exec"] = {"stage": "exec", "skipped": True, "reason": "resume_committed_step", "slot_opened": False,
                          "resumed_from": _rinfo.get("resume_from")}
    elif _prepass.get("zero_token_done"):
        # WIRE 3: 0토큰 레시피 선처리가 rc=0 → 모델 슬롯을 열지 않고 종결 가능.
        report["exec"] = {"stage": "exec", "skipped": True, "reason": "zero_token_recipe_done", "slot_opened": False}
        report["slot_saved"] = bool(_prepass.get("slot_saved"))
    elif _dc_run.get("already_resolved"):
        # WORK_CORE_DONE_CRITERIA_V1: 안전 검사로 이미 충족 확인 → AI 슬롯을 열지 않고 종결 후보로 넘긴다.
        report["exec"] = {"stage": "exec", "skipped": True, "reason": "done_criteria_already_resolved", "slot_opened": False}
        report["slot_saved"] = bool(_dc_run.get("slot_saved", True))
    else:
        report["exec"] = stage_exec(args.ticket, exception=args.exception, heavy_audit=args.heavy_audit, codex_available=args.codex_available)
    if _w3_timer:
        _w3_timer.mark("exec")
    report["verify"] = stage_verify(
        args.target,
        skip_verify=args.skip_verify,
        is_new_ticket=args.is_new,
        refs_count=args.refs_count,
        ui_related=args.ui_related,
        artifact_path=args.artifact,
        touched=args.touched,
        claim_rc=args.rc,
        ticket=args.ticket,
    )
    report["status"] = "READY_TO_CLOSE" if report["verify"].get("ok") else "BLOCKED_VERIFY"
    report["immunity_checked_count"] = int(report["verify"].get("immunity_checked_count") or 0)
    report["outcome"] = classify_outcome(report)
    _stg = stage_signal("verify", ticket=args.ticket, res=report["verify"])
    if _stg:
        report["verify"]["stage_signal"] = _stg
    if _w3_timer:
        _w3_timer.mark("verify")
    if _w3mod is not None:  # 261227 WAVE3 T44: 실행 결과 + 완료기준 묶음 검증 요약(롤백 WAVE3_BUNDLE_SUMMARY_V1=0)
        try:
            _w3b_res = _w3mod.bundle_summary(report)
            if _w3b_res:
                report["bundle"] = _w3b_res
        except Exception:
            pass
    report["close"] = stage_close(report, notify=args.notify)
    if _w3mod is not None and _w3_timer is not None:  # 261227 WAVE3 T04: E2E 단계 시간 기록 + 병목 Top1
        try:
            _w3_timer.mark("close")
            report["e2e"] = _w3mod.e2e_record(report, _w3_timer, ticket=args.ticket or report.get("query") or "")
        except Exception:
            pass
        try:  # 261228 WORK_CORE↔IN_TOTO: e2e_record 가 영수증에 e2e 를 덧붙였으면 chain_digest 재계산
            refinalize_receipt_chain((report.get("close") or {}).get("saved") or "")
        except Exception:
            pass
    print(json.dumps(report, ensure_ascii=False, indent=2))
    if not report["verify"].get("ok"):
        sys.exit(2)


if __name__ == "__main__":
    main()
