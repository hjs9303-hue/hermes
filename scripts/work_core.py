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
261228 WORK_CORE_NO_POLL_RULE_V1 (롤백 0): 사전 안내문(prep 준비팩·무토큰 사전조사)에 1줄 규칙 추가 —
  "배포+즉시 검증(합성/드라이런) 끝나면 크론·타이머·백업 회차 대기·반복 폴링 금지 — 즉시 종료하고 다음 회차 확인은 0토큰 감시에 인계."
261228 WORK_CORE_ARTIFACT_AUTO_HINT_V1 (롤백 0): --rc 호출에 --artifact 가 비면 증거/*{ticket}*.md 최신 실존 파일 경로를
  input_selfdiag 힌트 문구에 정확히 출력(힌트만 — 가짜 통과 금지, 증거 파일 없으면 여전히 rc=2 차단).
261228 WORK_CORE↔IN_TOTO 영수증 체인 직결 (롤백 IN_TOTO_WORKCORE_WIRE_V1=0):
  stage_close() 영수증 기록부에서 in_toto_receipt_audit.stamp_chain_digest() 를 지연 import 로 호출해
  input_rev(①)·worker(②)·cmd(③)·artifact_sha256(④)·chain_digest(⑤) 5요소 완전 영수증을 만든다.
  run 흐름에서 close 뒤 e2e_record() 가 영수증에 e2e 를 덧붙이면 refinalize_receipt_chain() 으로 지문을 다시 찍는다.
261228 GITLEAKS_FAST_V1 (롤백 0): verify gitleaks '깨끗함(rc=0)' 결과를 내용 sha256·경로·바이너리·config env 기준으로 메모해
  같은 파일 재검증 때 gitleaks 프로세스를 다시 띄우지 않는다(발견 rc!=0·디렉터리는 항상 새로 실행).
261228 v3.7 — WORK_CORE_ROUTER5_V1: 5단 얇은 라우터코어(기존 부품 연결만, 새 코어 0).
  - 조사라우터(RESEARCH_ROUTER_V1): intake 에서 조사지도 색인·research FTS·core_kit.find_advice·work_core_runs 영수증을 먼저 조회.
    대상 파일 현재 sha256/버전 + 검증 성공 증거(rc=0·CANDIDATE_DONE·verify.ok)가 일치할 때만 REUSED(reused_advice·skip_research=true).
    변경(hash_changed)·만료(expired)·실패(verify_failed)면 STALE → changed_files/reinvestigate_paths 만 재조사.
  - 스킬라우터·스크립트라우터·LLM 프록시: skill_router.match(최대 2) · zero_script_router.match(무토큰 후보) · llm_router.json/프록시 :18081 상태.
  - 검증라우터(VERIFY_ROUTER_V1): verify 대상 유형(ui/python/db_sql/config_doc/other)별 필수 검사만 선택 실행.
    UI 전용 수정엔 DB 전체검사(db_bug_scan)·py_compile 미실행. --full 은 라우팅 없이 전체 검사. 보안(gitleaks)·문법 검사는 기본 항상 유지.
  - intake 결과 router5.path/path_line · zero_token · skip_research · stages(5) 계측 + state/router5_ledger.jsonl 1줄.
  - 롤백(1초): WORK_CORE_ROUTER5_V1=0 전체 · RESEARCH_ROUTER_V1=0 · VERIFY_ROUTER_V1=0 · ROUTER5_ADVICE_V1=0 · ROUTER5_FTS_V1=0 · ROUTER5_SKILL_V1=0 · ROUTER5_SCRIPT_V1=0 · ROUTER5_PROXY_PROBE_V1=0 · ROUTER5_LEDGER_V1=0
261231 SLOT2 WORK_CORE_ENFORCE_RO_V1 (기본 0=OFF · 1초 롤백): skill_router.plan() 의 write_allowed=false /
  mode=read_only·simulate / enforce_at=permission_gate_and_executor 신호를 실행(exec)·검증(verify) 입구에서 강제.
  - stage_intake: ENFORCE ON 이면 query 로 skill_router.plan 지연 호출 → 문맥 보관·enforce_ro_plan 요약 첨부(읽기 0비용·차단 0).
  - stage_exec(쓰기 시도): ON + 쓰기 금지 신호 → blocked=True, slot_opened=False, reason=ENFORCE_RO_BLOCKED.
  - stage_verify: 완료 주장(claim_rc/recipe_rc)만 쓰기 시도로 보고 차단, 그 외에는 경고만(enforce_ro 필드).
  - 신호 조달: 명시 plan → 문맥(set_ro_plan) → env WORK_CORE_RO_PLAN_JSON → skill_router.plan(text). 새 DB·데몬 0.
  - ON 일 때만 결과에 enforce_ro / enforce_ro_plan 필드를 덧붙인다(OFF 이면 출력 100% 동일).
270101 WORK_CORE_REUSE_CHECK_V1 (기본 1 · 1초 롤백 WORK_CORE_REUSE_CHECK_V1=0):
  새 스크립트·크론·주문서 생성 의도가 intake/prep 로 들어오면 기존 부품(~/.hermes/scripts/ · crontab -l ·
  state/n100_asset_registry.json · metrics)에서 유사 후보 TOP 5 를 찾아 res["reuse_gate"] 로 안내(재사용 유도).
  CLI `--check-reuse <keyword_or_name>`. WORK_CORE_REUSE_ENFORCE_V1 기본 0(observe_only 경고만) ·
  =1 이면 후보 있고 WORK_CORE_REUSE_ACK != 1 일 때 차단. 새 DB·데몬·삭제 0.
270102 261230-58 조용한 IO 실패 기록: reuse_check errors·scripts_unreadable, checkpoint/autoreuse/zr/router_plan 실패를 결과·stderr 에 남김(폴백 동작 동일).
"""
import argparse, datetime, hashlib, importlib.util, json, math, os, re, shlex, shutil, sqlite3, stat, subprocess, sys, time
from dataclasses import dataclass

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


# ── 261231 SLOT2 WORK_CORE_ENFORCE_RO_V1 (기본 0=OFF · 1초 롤백) ─────────────────────────────
# skill_router.plan() 의 write_allowed=false · mode=read_only/simulate · enforce_at=permission_gate_and_executor 신호를
# 실행(exec)·검증(verify) 입구에서 강제하는 최소 훅. 새 DB·데몬 0 · 파일 쓰기 0 · 기본 OFF 이면 기존 동작 100% 동일.
ENFORCE_RO_ENV = "WORK_CORE_ENFORCE_RO_V1"
RO_PLAN_ENV = "WORK_CORE_RO_PLAN_JSON"
_RO_PLAN_CTX = {}


def enforce_ro_on():
    """WORK_CORE_ENFORCE_RO_V1 — 기본 0(OFF). =1/true/on/yes 일 때만 라우터 읽기전용 신호를 실행기에서 강제한다."""
    return os.getenv(ENFORCE_RO_ENV, "0").strip().lower() in ("1", "true", "on", "yes")


def set_ro_plan(plan):
    """라우터 plan 신호를 같은 프로세스 문맥에 보관(stage_exec·stage_verify 가 소비). dict 만 허용."""
    if isinstance(plan, dict):
        _RO_PLAN_CTX["plan"] = plan
        return True
    return False


def _ro_plan_summary(plan):
    p = plan if isinstance(plan, dict) else {}
    return {"mode": p.get("mode"), "write_allowed": p.get("write_allowed"),
            "enforce_at": p.get("enforce_at"), "complexity": p.get("complexity"),
            "match_confidence": p.get("match_confidence"),
            "steps": [str(s.get("skill") or "") for s in (p.get("steps") or []) if isinstance(s, dict)][:6]}


def _load_skill_router_plan(text):
    """skill_router.plan(text) 지연 호출 — 새 DB·데몬 0, 실패는 None(fail-open: 차단 아님)."""
    try:
        path = os.path.join(SCRIPTS, "skill_router.py")
        if not os.path.exists(path):
            return None
        spec = importlib.util.spec_from_file_location("_wc_enforce_ro_skill_router", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        res = mod.plan(str(text or "")[:800])
        return res if isinstance(res, dict) else None
    except Exception:
        return None


def ro_plan_restrictive(plan):
    """라우터 plan 이 쓰기 금지 신호인가: write_allowed=false · mode=read_only/simulate · enforce_at=permission_gate_and_executor."""
    if not isinstance(plan, dict):
        return False
    if plan.get("write_allowed") is False:
        return True
    if str(plan.get("mode") or "") in ("read_only", "simulate"):
        return True
    if str(plan.get("enforce_at") or "") == "permission_gate_and_executor":
        return True
    return False


def resolve_ro_plan(plan=None, text=""):
    """라우터 plan 신호 조달 순서: 명시 plan dict → 프로세스 문맥(set_ro_plan) → env WORK_CORE_RO_PLAN_JSON → skill_router.plan(text)."""
    if isinstance(plan, dict):
        return plan, "explicit"
    if isinstance(_RO_PLAN_CTX.get("plan"), dict):
        return _RO_PLAN_CTX["plan"], "context"
    raw = os.getenv(RO_PLAN_ENV, "").strip()
    if raw:
        try:
            p = json.loads(raw)
            if isinstance(p, dict):
                return p, "env"
        except Exception:
            pass
    if text:
        p = _load_skill_router_plan(text)
        if isinstance(p, dict):
            return p, "skill_router"
    return None, "none"


def enforce_ro_gate(stage, ticket="", text="", plan=None, write_attempt=True):
    """실행/검증 입구 최소 쓰기 게이트.
    반환 dict: flag/enabled/active/blocked/write_attempt/stage/ticket/plan_source/warning/reason/mode/write_allowed/enforce_at/steps.
    - 기본 OFF(enabled=False) → blocked=False, 호출부는 아무것도 바꾸지 않는다(기존 동작 100% 동일).
    - ON + 쓰기 금지 신호 + write_attempt → blocked=True + 경고.
    - ON + 쓰기 금지 신호 + write_attempt=False → 읽기만 허용 + 경고.
    - ON + write_allowed=true 신호 → 정상 통과 + 경고."""
    out = {"flag": ENFORCE_RO_ENV, "enabled": enforce_ro_on(), "active": False, "blocked": False,
           "write_attempt": bool(write_attempt), "stage": str(stage or ""), "ticket": str(ticket or ""),
           "plan_source": "none", "warning": "", "reason": "",
           "mode": None, "write_allowed": None, "enforce_at": None, "steps": []}
    if not out["enabled"]:
        return out
    p, src = resolve_ro_plan(plan=plan, text=text)
    out["plan_source"] = src
    if not isinstance(p, dict):
        out["warning"] = "enforce_ro: 라우터 plan 신호 없음 — 통과(경고만)"
        return out
    out.update({"mode": p.get("mode"), "write_allowed": p.get("write_allowed"),
                "enforce_at": p.get("enforce_at"), "steps": _ro_plan_summary(p)["steps"]})
    if ro_plan_restrictive(p):
        out["active"] = True
        if write_attempt:
            out["blocked"] = True
            out["reason"] = "ENFORCE_RO_BLOCKED"
            out["warning"] = ("읽기 전용 신호(write_allowed=false · mode=%s · enforce_at=%s) — %s 단계 쓰기 시도 차단"
                              % (p.get("mode"), p.get("enforce_at"), stage))
        else:
            out["warning"] = "읽기 전용 신호 — %s 단계 읽기 허용(쓰기 시도 없음)" % stage
    else:
        out["warning"] = "쓰기 허용 신호(write_allowed=%s) — %s 단계 정상 통과" % (p.get("write_allowed"), stage)
    return out


# ══════════════════ 270101 WORK_CORE_REUSE_CHECK_V1: 새로 만들기 전 기존 부품·메타루프 확인 ══════════════════
#  - 새 파일·스크립트·크론·주문서 생성 의도가 intake/prep 로 들어오면 ~/.hermes/scripts/ · crontab -l ·
#    state/n100_asset_registry.json · metrics 를 읽기 전용으로 훑어 유사 후보 TOP 5 를 res["reuse_gate"] 로 안내한다.
#  - CLI: python3 work_core.py --check-reuse <keyword_or_name>  (읽기 전용 · 쓰기 0)
#  - 스위치: WORK_CORE_REUSE_CHECK_V1 (기본 1 · =0 → 스캔 0·필드 0: 종전과 100% 동일)
#            WORK_CORE_REUSE_ENFORCE_V1 (기본 0 = observe_only 경고/안내만 · =1 이면 후보 있고 미확인 시 차단)
#            WORK_CORE_REUSE_ACK=1 (ENFORCE=1 일 때 '후보 확인함' 표시 → 차단 해제)
#  - 새 DB·데몬·삭제·재시작 0 · 실패는 fail-open(작업을 막지 않음).
REUSE_CHECK_ENV = "WORK_CORE_REUSE_CHECK_V1"
REUSE_ENFORCE_ENV = "WORK_CORE_REUSE_ENFORCE_V1"
REUSE_ACK_ENV = "WORK_CORE_REUSE_ACK"
_REUSE_STOP = {"새", "새로", "새로이", "신규", "새로운", "만들", "만들어", "만들기", "만들지", "생성", "작성",
               "짜", "짜줘", "해줘", "해", "하고", "하자", "하나", "좀", "것", "및", "또는", "위해", "위한",
               "그리고", "추가", "신설", "구축", "모듈", "도구", "툴", "파일", "데몬", "타이머", "서비스",
               "the", "a", "an", "new", "create", "make", "add", "file", "for", "and", "to", "of", "in", "with"}
_REUSE_SYNONYMS = (
    ("인박스", "inbox"), ("받은편지함", "inbox"), ("메일", "mail"), ("우편", "mail"),
    ("중복", "dedup merge"), ("크론", "cron"), ("예약", "cron schedule timer"), ("주기", "cron periodic"),
    ("감시", "watch patrol monitor"), ("순찰", "patrol"), ("감독", "supervisor watch"),
    ("청소", "clean sweep"), ("정리", "clean sweep"), ("수거", "collect harvest sync"),
    ("스캔", "scan"), ("점검", "check audit gate"), ("검사", "check gate verify"), ("검증", "verify gate"),
    ("티켓", "ticket"), ("큐", "queue"), ("대기열", "queue"), ("알림", "alert notify"),
    ("요약", "digest summary"), ("동기화", "sync"), ("백업", "backup"), ("시험", "test selftest"),
    ("공부", "study"), ("투자", "invest"), ("음악", "music"), ("교번", "shift"),
    ("라우터", "router"), ("인벤토리", "inventory asset"), ("자산", "asset inventory"),
    ("복구", "recover restore"), ("이력", "history log"),
)
_REUSE_NEW_INTENT = (
    re.compile(r"(새|새로|새로이|신규|새로운)\s*\S{0,8}\s*(스크립트|크론|cron|주문서|파일|데몬|타이머|모듈|도구|툴|앱|서비스|프로그램)"),
    re.compile(r"(스크립트|크론|cron|주문서|데몬|타이머|모듈|도구|툴|프로그램|서비스)[^.\n]{0,14}(새로\s*(만들|짜|작성|생성)|신규|만들|생성|작성|짜|신설)"),
    re.compile(r"(만들|생성|작성|짜|구축|신설)\S{0,6}\s*(스크립트|크론|cron|주문서|데몬|타이머|새\s?파일|새\s?모듈|툴|도구)"),
)
_REUSE_NEW_NEG = re.compile(r"(만들지\s*마|생성하지\s*마|작성하지\s*마|신규\s*(생성|작성|만들)\s*(금지|마)|새로\s*만들지)")


def reuse_check_on():
    """WORK_CORE_REUSE_CHECK_V1 기본 1 · =0/false/off/no → 스캔 0·필드 0(종전과 100% 동일)."""
    return flag_on(REUSE_CHECK_ENV)


def reuse_enforce_on():
    """WORK_CORE_REUSE_ENFORCE_V1 기본 0(observe_only) · =1/true/on/yes → 후보 있고 미확인 시 차단."""
    return os.getenv(REUSE_ENFORCE_ENV, "0").strip().lower() in ("1", "true", "on", "yes")


def reuse_new_intent(text):
    """새 파일·스크립트·크론·주문서 '생성 의도' 감지(부정문 '만들지 마' 등은 제외)."""
    t = str(text or "").strip()
    if not t or _REUSE_NEW_NEG.search(t):
        return False
    return any(rx.search(t) for rx in _REUSE_NEW_INTENT)


def _reuse_query_tokens(text):
    """검색 토큰: 영문·숫자 토큰(불용어 제외) + 한글 동의어 확장(조사가 붙어도 substring 매칭)."""
    raw = str(text or "").lower()
    toks = []
    for w in re.findall(r"[a-z0-9][a-z0-9_.-]{1,}", raw):
        w = w.strip("._-")
        if len(w) >= 2 and w not in _REUSE_STOP:
            toks.append(w)
            if w.endswith("s") and len(w) > 3:
                toks.append(w[:-1])
    for key, expand in _REUSE_SYNONYMS:
        if key in raw:
            toks.extend(expand.split())
    return list(dict.fromkeys(toks))[:12]


def _reuse_name_score(low, toks):
    hit, sc = [], 0.0
    for tk in toks:
        if tk in low:
            sc += 4.0 if re.search(r"(^|[_\-./])%s($|[_\-./])" % re.escape(tk), low) else 2.5
            hit.append(tk)
    return sc, hit


def reuse_check(keyword, limit=5):
    """기존 부품·메타루프 후보 TOP N (읽기 전용 · 0원 · fail-open).
    소스: ~/.hermes/scripts/ 파일명+첫 1.2KB(docstring) · crontab -l · state/n100_asset_registry.json · metrics/."""
    t0 = time.monotonic()
    src = str(keyword or "").strip()
    toks = _reuse_query_tokens(src)
    out = {"flag": REUSE_CHECK_ENV, "enabled": reuse_check_on(), "enforce": reuse_enforce_on(),
           "keyword": src[:200], "tokens": toks, "candidates": [], "count": 0,
           "advice": "", "sources": {"scripts": 0, "scripts_unreadable": 0, "crontab": 0, "registry": False, "metrics": 0},
           "errors": [], "elapsed_ms": 0.0}
    if not out["enabled"]:
        out["advice"] = "WORK_CORE_REUSE_CHECK_V1=0 (비활성 — 1초 롤백 상태)"
        return out
    if not toks:
        out["advice"] = "검색 키워드가 일반어뿐 — --check-reuse <부품명/키워드> 로 확인하세요."
        out["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 1)
        return out
    H = os.path.expanduser("~/.hermes")
    cands = {}

    def _put(name, kind, path, score, matched, where, tag=None):
        if score <= 0:
            return
        key = str(name).lower()
        cur = cands.get(key)
        rec = {"name": name, "kind": kind, "path": path, "score": round(score, 1),
               "matched": matched[:6], "where": where}
        if tag:
            rec["tag"] = tag
        if cur is None or rec["score"] > cur["score"]:
            cands[key] = rec

    # 1) scripts/ — 파일명 + 첫 1.2KB(docstring 제목줄) 유사도
    try:
        names = sorted(os.listdir(SCRIPTS))
        out["sources"]["scripts"] = len(names)
        for fn in names:
            p = os.path.join(SCRIPTS, fn)
            low = fn.lower()
            sc, hit = _reuse_name_score(low, toks)
            where = "name" if sc else ""
            is_dir = os.path.isdir(p)
            if not is_dir:
                try:
                    with open(p, "rb") as fh:
                        head = fh.read(1200).decode("utf-8", "ignore").lower()
                    hsc, hhit = 0.0, []
                    for tk in toks:
                        if tk in hit:
                            continue
                        if tk in head:
                            hsc += 1.0
                            hhit.append(tk)
                    if hsc:
                        sc += hsc
                        hit = hit + hhit
                        where = (where + "+desc") if where else "desc"
                except OSError:
                    out["sources"]["scripts_unreadable"] += 1
            _put(fn, "dir" if is_dir else "script", p, sc, hit, where)
    except OSError as _e:
        out["errors"].append(f"scripts:{type(_e).__name__}:{_e}")

    # 2) crontab -l — 명령 파일명 + 주석(설명) 유사도
    try:
        cr = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=3)
        lines = [ln.strip() for ln in (cr.stdout or "").splitlines()
                 if ln.strip() and not ln.strip().startswith("#")]
        out["sources"]["crontab"] = len(lines)
        for ln in lines:
            low = ln.lower()
            sc, hit = _reuse_name_score(low, toks)
            for tk in toks:
                if tk not in hit and tk in low:
                    sc += 1.0
                    hit.append(tk)
            if sc > 0:
                bns = re.findall(r"[A-Za-z0-9_.-]+\.(?:py|sh)", ln)
                nm = bns[-1] if bns else ("cron:" + ln[:40])
                _put(nm, "cron", ln[:180], sc, hit, "cron")
    except Exception as _e:
        out["errors"].append(f"crontab:{type(_e).__name__}:{_e}")

    # 3) state/n100_asset_registry.json — 활성 태그 보강 + state 자산·유닛·하위폴더 이름
    tags = {}
    try:
        reg_p = os.path.join(H, "state", "n100_asset_registry.json")
        if os.path.isfile(reg_p):
            with open(reg_p, encoding="utf-8", errors="ignore") as fh:
                reg = json.load(fh)
            out["sources"]["registry"] = True
            for e in reg.get("entries") or []:
                nm = str(e.get("name") or "")
                if not nm:
                    continue
                tags[nm.lower()] = e.get("tag")
                if e.get("kind") == "state_json":
                    sc, hit = _reuse_name_score(nm.lower(), toks)
                    _put(nm, "state", os.path.join(H, "state", nm), sc, hit, "registry", e.get("tag"))
            for u in reg.get("active_units") or []:
                sc, hit = _reuse_name_score(str(u).lower(), toks)
                _put(u, "unit", "systemd --user " + str(u), sc, hit, "registry", "ACTIVE")
            for sd in reg.get("subdirs") or []:
                nm = str(sd.get("name") or "")
                sc, hit = _reuse_name_score(nm.lower(), toks)
                _put(nm, "dir", os.path.join(SCRIPTS, nm), sc, hit, "registry")
    except Exception as _e:
        out["errors"].append(f"registry:{type(_e).__name__}:{_e}")
    for k, rec in cands.items():
        if rec.get("kind") == "script" and k in tags and tags[k]:
            rec["tag"] = tags[k]

    # 4) metrics/ — 있으면 파일명, 없으면 state/*metric* 이름으로 대체
    try:
        mdirs = [os.path.join(H, "metrics"), os.path.join(H, "state", "metrics")]
        mfiles = []
        for d in mdirs:
            if os.path.isdir(d):
                for fn in os.listdir(d):
                    mfiles.append((fn, os.path.join(d, fn)))
        sdir = os.path.join(H, "state")
        if os.path.isdir(sdir):
            for fn in os.listdir(sdir):
                if "metric" in fn.lower():
                    mfiles.append((fn, os.path.join(sdir, fn)))
        out["sources"]["metrics"] = len(mfiles)
        for fn, p in mfiles:
            sc, hit = _reuse_name_score(fn.lower(), toks)
            _put(fn, "metric", p, sc, hit, "metrics")
    except OSError as _e:
        out["errors"].append(f"metrics:{type(_e).__name__}:{_e}")

    _all = sorted(cands.values(), key=lambda r: (-r["score"], r["kind"] != "script", r["name"].lower()))
    # 다양성 재정렬: 각 검색 토큰마다 최고 후보 1건을 먼저 확보(개념 하나가 다른 개념을 밀어내지 않게) 후 점수순으로 채움
    _picked, _seen = [], set()
    for _tk in toks:
        for _r in _all:
            if _r["name"] not in _seen and _tk in (_r.get("matched") or []):
                _picked.append(_r); _seen.add(_r["name"]); break
        if len(_picked) >= limit:
            break
    for _r in _all:
        if len(_picked) >= limit:
            break
        if _r["name"] not in _seen:
            _picked.append(_r); _seen.add(_r["name"])
    ordered = _picked[:limit]
    out["candidates"] = ordered
    out["count"] = len(ordered)
    if ordered:
        out["advice"] = ("기존 부품 후보 %d건 — 새로 만들기 전에 ①재사용 ②확장 ③그래도 신규면 사유 기록(%s)"
                         % (len(ordered), ", ".join(r["name"] for r in ordered[:3])))
    else:
        out["advice"] = "유사 기존 부품 0건 — 신규 생성 진행 가능"
    out["elapsed_ms"] = round((time.monotonic() - t0) * 1000, 1)
    return out


def reuse_gate_for(text, stage="intake", limit=5):
    """생성 의도일 때만 기존 부품 후보를 찾는다. 의도 아님/CHECK=0 → None(호출부는 아무것도 안 바꿈)."""
    if not reuse_check_on() or not reuse_new_intent(text):
        return None
    chk = reuse_check(text, limit=limit)
    ack = os.getenv(REUSE_ACK_ENV, "0").strip().lower() in ("1", "true", "on", "yes")
    enforce = reuse_enforce_on()
    blocked = bool(enforce and chk.get("candidates") and not ack)
    return {"flag": REUSE_CHECK_ENV, "enforce_flag": REUSE_ENFORCE_ENV, "enabled": True,
            "stage": stage, "intent": True, "mode": "ENFORCE" if enforce else "OBSERVE_ONLY",
            "enforce": enforce, "ack": ack, "blocked": blocked,
            "candidates": chk.get("candidates") or [], "count": chk.get("count", 0),
            "tokens": chk.get("tokens") or [], "sources": chk.get("sources") or {},
            "advice": chk.get("advice") or "", "elapsed_ms": chk.get("elapsed_ms", 0.0)}


def reuse_gate_apply(res, text, stage="intake"):
    """stage_intake/prep 결과에 res["reuse_gate"] 를 붙인다. 의도 없음/CHECK=0 이면 res 무변경(기존과 동일)."""
    try:
        g = reuse_gate_for(text, stage=stage)
        if not g or not isinstance(res, dict):
            return res
        res["reuse_gate"] = g
        if g.get("blocked"):
            res["ok"] = False
            res["blocked"] = True
            if not res.get("reason"):
                res["reason"] = "reuse_gate_candidates_found"
    except Exception:
        return res
    return res


def reuse_check_cli(keyword):
    """CLI `--check-reuse <keyword>` — 읽기 전용 JSON (쓰기 0 · 새 DB 0)."""
    chk = reuse_check(keyword)
    chk["ok"] = True
    return chk



def d10_prep_on():
    """Astra10 T8 D10_PREP — 기본 ON(1) · D10_PREP=0/false/off/no 면 종전 동작 100% 동일.
    prep 중복 조회 제거(v11 전키 조회 후 옛 callsite 재조회 생략 · warm 중복 조회 생략)."""
    return os.getenv("D10_PREP", "1").strip().lower() not in ("0", "false", "off", "no")


def d10_resume_on():
    """Astra10 T9 D10_RESUME — 기본 ON(1) · D10_RESUME=0/false/off/no 면 종전 동작 100% 동일.
    순수 준비(prep) 실패 재시도 재검증 · 체크포인트 이어달리기 연계 · HOLD 도 영수증 남김."""
    return os.getenv("D10_RESUME", "1").strip().lower() not in ("0", "false", "off", "no")


def _wc3_hook(stage, **kw):
    """261229 WORK_CORE_3STAGE_V1 3단계(intake/pre_edit/verify) 훅 진입점 — 실패해도 본체 영향 없음(롤백 WORK_CORE_3STAGE_V1=0)."""
    try:
        from zr_modules import work_core_3stage_v1 as _m
        return _m.hook(stage, **kw)
    except Exception:
        return None


# ══════════════════ 261228 WORKCORE_COVERAGE_V1: 변경 파일 전수 커버리지 · 산출물/검증 해시 분리 ══════════════════
#  - 승인된 변경 파일(all_targets) 전부에 통과 증거가 있을 때만 verify 통과(하나라도 빠지면 coverage_all_targets ok=False → HOLD).
#  - 디렉터리 검사는 [:20] 절단 제거(최대 128) · .py 0개면 차단.
#  - 산출물 해시(artifact_sha256)와 검증 결과 해시(verify_result_digest)를 다른 필드·다른 source 로 분리.
#  - 테스트 대역(mock)은 spec/autospec 이 있고 실제 있는 함수일 때만 통과로 센다.
#  - 롤백(1초): WORKCORE_COVERAGE_V1=0 → 예전 동작 그대로.
COVERAGE_MAX_DIR_PY = 128


def coverage_v1_on():
    """261228 WORKCORE_COVERAGE_V1 (기본 1) — 0/false/off/no 면 예전 동작."""
    return os.getenv("WORKCORE_COVERAGE_V1", "1").strip().lower() not in ("0", "false", "off", "no")


# ══════════════════ 261229 QUALITY_EXACT_COVERAGE_V1: 1:1 정확 커버리지 계약 (코드팩 QUALITY_EXACT_COVERAGE_V1_WAIT 흡수) ══════════════════
#   후보 계약(codepack_modules/quality_exact_coverage_v1/candidate_contracts.py) 원문 로직을 work_core 에 이식한다.
#   순수 판정(파일·권한 없음) · 결과는 참고값(advisory)이라 기존 verify/완료 판정을 바꾸지 않는다.
#   - match_recipe_receipts: 매칭 레시피 전부가 같은 티켓·input_rev·lease_epoch 문맥에서 recipe_id 1:1 ·
#     valid is True · status=="ok" · rc int 0 일 때만 CANDIDATE (rc 를 status 로 지어내지 않는다).
#   - check_touched_coverage: 승인된 touched 전부에 semantic|ui 증거 1:1 + 같은 문맥의 UI 라우트 코호트일 때만 CANDIDATE.
#   - 롤백(1초): QUALITY_EXACT_COVERAGE_V1=0 → enabled=False(SAFE_STOP, 호출부는 기록 생략).
QEC_FLAG = "QUALITY_EXACT_COVERAGE_V1"
QEC_SEMANTIC_TOOLS = ("semantic_check", "semantic", "behavior_check")


def qec_on():
    return os.getenv(QEC_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


@dataclass(frozen=True)
class QecDecision:
    status: str
    reason: str


def _qec_hold(reason):
    return QecDecision("HOLD", reason)


def _qec_sha(value):
    return type(value) is str and re.fullmatch(r"[0-9a-f]{64}", value) is not None


def _qec_word(value):
    return type(value) is str and bool(value.strip()) and len(value) <= 512 and "\x00" not in value


def _qec_context(context):
    return (type(context) is dict and _qec_word(context.get("ticket"))
            and _qec_sha(context.get("input_rev"))
            and type(context.get("lease_epoch")) is int
            and context["lease_epoch"] > 0)


def _qec_bound(expected, actual):
    return (_qec_context(actual) and actual["ticket"] == expected["ticket"]
            and actual["input_rev"] == expected["input_rev"]
            and actual["lease_epoch"] == expected["lease_epoch"])


def _qec_recipe_id(value):
    return type(value) is str and re.fullmatch(r"[A-Za-z][A-Za-z0-9_.-]{0,63}", value) is not None


def _qec_scope_path(value):
    return (_qec_word(value) and "\\" not in value
            and all(piece not in ("", ".", "..") for piece in value.split("/")))


def _qec_route(value):
    return (_qec_word(value) and value.startswith("/") and not value.startswith("//")
            and "?" not in value and "#" not in value and "\\" not in value
            and all(piece not in (".", "..") for piece in value.split("/")))


def match_recipe_receipts(matched, results, expected, *, enabled=True):
    """정확한 1:1 레시피 코호트 — 코드팩 candidate_contracts.match_recipe_receipts 원문 로직."""
    from collections import Counter
    if enabled is not True:
        return QecDecision("SAFE_STOP", "disabled")
    if not _qec_context(expected):
        return _qec_hold("expected_context_invalid")
    if (type(matched) not in (list, tuple) or not matched or len(matched) > 128
            or not all(_qec_recipe_id(x) for x in matched)):
        return _qec_hold("matched_invalid")
    wanted = Counter(matched)
    if any(n != 1 for n in wanted.values()):
        return _qec_hold("matched_duplicate")
    if type(results) is not list or len(results) != len(matched):
        return _qec_hold("result_count_mismatch")
    if any(type(row) is not dict or not _qec_recipe_id(row.get("recipe_id")) for row in results):
        return _qec_hold("result_shape_invalid")
    got = Counter(row["recipe_id"] for row in results)
    if got != wanted or any(n != 1 for n in got.values()):
        return _qec_hold("recipe_identity_mismatch")
    for row in results:
        if not _qec_bound(expected, row):
            return _qec_hold("recipe_context_mismatch")
        if row.get("valid") is not True or row.get("status") != "ok":
            return _qec_hold("recipe_semantic_not_ok")
        if type(row.get("rc")) is not int or row["rc"] != 0:
            return _qec_hold("recipe_rc_not_int_zero")
    return QecDecision("CANDIDATE", "exact_recipe_cohort")


def check_touched_coverage(touched, checks, ui, expected, *, enabled=True):
    """정확한 touched 커버리지 — 코드팩 candidate_contracts.check_touched_coverage 원문 로직."""
    from collections import Counter
    if enabled is not True:
        return QecDecision("SAFE_STOP", "disabled")
    if not _qec_context(expected):
        return _qec_hold("expected_context_invalid")
    if type(touched) is not dict or not touched or len(touched) > 128:
        return _qec_hold("touched_invalid")
    route_set = set()
    for path, proof in touched.items():
        if not _qec_scope_path(path) or type(proof) is not dict or not _qec_sha(proof.get("sha256")):
            return _qec_hold("touched_identity_invalid")
        if proof.get("checker") not in ("semantic", "ui"):
            return _qec_hold("checker_not_semantic")
        if proof["checker"] == "ui":
            if not _qec_route(proof.get("route")):
                return _qec_hold("ui_route_invalid")
            route_set.add(proof["route"])
        elif "route" in proof:
            return _qec_hold("unexpected_route")
    if type(checks) is not list or len(checks) != len(touched):
        return _qec_hold("check_count_mismatch")
    if any(type(row) is not dict or not _qec_scope_path(row.get("target")) for row in checks):
        return _qec_hold("check_shape_invalid")
    actual = Counter(row["target"] for row in checks)
    if set(actual) != set(touched) or any(n != 1 for n in actual.values()):
        return _qec_hold("check_target_mismatch")
    for row in checks:
        spec = touched[row["target"]]
        if not _qec_bound(expected, row):
            return _qec_hold("check_context_mismatch")
        if row.get("sha256") != spec["sha256"] or row.get("checker") != spec["checker"]:
            return _qec_hold("check_source_or_checker_mismatch")
        if (row.get("valid") is not True or row.get("status") != "PASS"
                or type(row.get("rc")) is not int or row["rc"] != 0):
            return _qec_hold("check_semantic_not_ok")
        if spec["checker"] == "ui" and row.get("route") != spec["route"]:
            return _qec_hold("check_route_mismatch")
        if spec["checker"] != "ui" and "route" in row:
            return _qec_hold("unexpected_route")
    if not route_set:
        if ui is not None:
            return _qec_hold("unexpected_ui_report")
        return QecDecision("CANDIDATE", "exact_touched_cohort")
    if type(ui) is not dict or not _qec_bound(expected, ui):
        return _qec_hold("ui_context_invalid")
    if (type(ui.get("rc")) is not int or ui["rc"] != 0
            or ui.get("canary_ok") is not True or ui.get("layout_canary_ok") is not True):
        return _qec_hold("ui_canary_or_rc_invalid")
    routes = ui.get("routes")
    if type(routes) is not dict or set(routes) != route_set:
        return _qec_hold("ui_route_set_mismatch")
    for route in route_set:
        row = routes[route]
        if (type(row) is not dict or row.get("checked") is not True
                or type(row.get("issues")) is not list or row["issues"]):
            return _qec_hold("ui_route_semantic_not_ok")
    return QecDecision("CANDIDATE", "exact_touched_and_ui_cohort")


def qec_expected_context(ticket, paths=None):
    """현재 실행 문맥 → 계약 expected(ticket · 64hex input_rev · lease_epoch int>0). 없으면 None."""
    tid = str(ticket or "").strip()
    if not tid:
        return None
    try:
        rev = compute_input_rev(tid, paths or [])
        input_rev = str(rev.get("input_rev") or "")
        if input_rev.startswith("sha256:"):
            input_rev = input_rev[len("sha256:"):]
        ctx = {"ticket": tid, "input_rev": input_rev, "lease_epoch": int(extract_lease_epoch(tid, default=0) or 0)}
        return ctx if _qec_context(ctx) else None
    except Exception:
        return None


def qec_recipe_cohort(ticket, matched, raw_rows, paths=None):
    """run_recipe_prepass 실행 직후 실제 결과 행만 계약에 넘긴다(rc 는 행에 기록된 값 그대로, 지어내지 않음)."""
    if not qec_on():
        return {"enabled": False, "skipped": True, "flag": QEC_FLAG + "=0"}
    try:
        ctx = qec_expected_context(ticket, paths)
        rows = []
        for r in (raw_rows if isinstance(raw_rows, list) else []):
            if not isinstance(r, dict):
                rows.append(None)
                continue
            row = {"recipe_id": r.get("recipe_id"), "valid": r.get("valid"), "status": r.get("status"), "rc": r.get("rc")}
            if ctx:
                row.update({"ticket": ctx["ticket"], "input_rev": ctx["input_rev"], "lease_epoch": ctx["lease_epoch"]})
            rows.append(row)
        d = match_recipe_receipts(matched, rows, ctx, enabled=True)
        return {"enabled": True, "status": d.status, "reason": d.reason}
    except Exception as e:
        return {"enabled": True, "status": "HOLD", "reason": "adapter_error:" + type(e).__name__}


def _qec_rel_target(path):
    """절대경로 → 안전한 scope-relative 식별자(홈 기준, '..' 금지). 계약 _scope_path 형식."""
    try:
        ep = os.path.realpath(os.path.expanduser(str(path or "")))
        home = os.path.realpath(os.path.expanduser("~")).rstrip("/") + "/"
        rel = ep[len(home):] if ep.startswith(home) else ep.lstrip("/")
        return rel if _qec_scope_path(rel) else None
    except Exception:
        return None


def qec_verify_cohort(ticket, all_targets, checks, ui_reports=None):
    """stage_verify 직후: 통과한 실제 검사 결과와 UI 게이트 원문 요약을 정확 1:1 커버리지 계약에 넘긴다.
    문법 검사(py_compile)만 있는 대상은 semantic 증거가 아니라 CANDIDATE 가 될 수 없다(사유를 기록)."""
    if not qec_on():
        return {"enabled": False, "skipped": True, "flag": QEC_FLAG + "=0"}
    try:
        targets = [str(t) for t in (all_targets or [])]
        ctx = qec_expected_context(ticket, targets)
        if ctx is None:
            return {"enabled": True, "status": "HOLD", "reason": "expected_context_invalid"}
        touched = {}
        cks = []
        routes = {}
        ui_reps = ui_reports if isinstance(ui_reports, dict) else {}
        for t in targets:
            ep = os.path.expanduser(t)
            rel = _qec_rel_target(ep)
            sha = _resume_file_sha(ep) if os.path.isfile(ep) else ""
            if not rel or not _qec_sha(sha):
                return {"enabled": True, "status": "HOLD", "reason": "target_identity_invalid"}
            ui_c = None
            sem_c = None
            for c in (checks or []):
                if not isinstance(c, dict) or c.get("target") != t:
                    continue
                if c.get("tool") == "ui_dynamic_gate" and c.get("ok") is True and c.get("route"):
                    ui_c = c
                elif c.get("tool") in QEC_SEMANTIC_TOOLS and c.get("ok") is True:
                    sem_c = c
            if ui_c is not None:
                route = str(ui_c.get("route") or "")
                touched[rel] = {"sha256": sha, "checker": "ui", "route": route}
                cks.append(dict(ctx, target=rel, sha256=sha, checker="ui", route=route,
                                valid=ui_c.get("ok") is True, status="PASS" if ui_c.get("ok") is True else "FAIL",
                                rc=ui_c.get("rc") if type(ui_c.get("rc")) is int else None))
                rep = ui_reps.get(ui_c.get("route"))
                for _r, _rr in ((rep or {}).get("routes") or {}).items():
                    routes[str(_r)] = ({"checked": True, "issues": list(_rr.get("issues") or [])}
                                       if isinstance(_rr, dict) else {"checked": False, "issues": ["invalid"]})
            elif sem_c is not None:
                touched[rel] = {"sha256": sha, "checker": "semantic"}
                cks.append(dict(ctx, target=rel, sha256=sha, checker="semantic",
                                valid=sem_c.get("ok") is True, status="PASS" if sem_c.get("ok") is True else "FAIL",
                                rc=sem_c.get("rc") if type(sem_c.get("rc")) is int else None))
            else:
                return {"enabled": True, "status": "HOLD", "reason": "no_semantic_or_ui_proof"}
        ui_arg = None
        if routes:
            reps = [r for r in ui_reps.values() if isinstance(r, dict)]
            ui_arg = dict(ctx,
                          rc=0 if reps and all(r.get("rc") == 0 for r in reps) else 1,
                          canary_ok=bool(reps) and all(r.get("canary_ok") is True for r in reps),
                          layout_canary_ok=bool(reps) and all(r.get("layout_canary_ok") is True for r in reps),
                          routes=routes)
        d = check_touched_coverage(touched, cks, ui_arg, ctx, enabled=True)
        return {"enabled": True, "status": d.status, "reason": d.reason}
    except Exception as e:
        return {"enabled": True, "status": "HOLD", "reason": "adapter_error:" + type(e).__name__}


# ══════════════════ 261229 COMMIT_RECONCILE_V1: 커밋 후 응답 유실·재시도 원자 정합성 (공공리서치 QUALITY 팩 흡수) ══════════════════
#  - 영수증 쓰기는 write_receipt_atomic(tmp → os.replace) 한 벌만 쓴다(stage_close 와 같은 코드).
#  - 재시도(resume_guard) 전에 권위 키(티켓·임대 세대)를 영수증 폴더에서 통째로 readback 한다:
#      ABSENT(아직 커밋 없음 → 재시도 허용) · EXISTING(같은 다이제스트 커밋 → 재시도 금지) ·
#      CONFLICT(같은 시도에 다른 다이제스트) · UNKNOWN(깨진 영수증·깨진 tmp → 맹목 재시도 금지) · STALE(임대 세대 바뀜).
#  - 격리 시험: python3 work_core.py commit-reconcile --selftest (임시 폴더에서 실제 원자 writer 로 10경우).
#  - 롤백(1초): COMMIT_RECONCILE_V1=0 → readback 생략(예전 동작 그대로).
COMMIT_RECONCILE_FLAG = "COMMIT_RECONCILE_V1"


def commit_reconcile_on():
    return flag_on(COMMIT_RECONCILE_FLAG)


def write_receipt_atomic(path, report):
    """영수증 원자 쓰기 한 벌 — 임시파일에 다 쓴 뒤 os.replace(같은 시도 재시도가 부분 영수증을 못 보게)."""
    tmp = "%s.tmp.%d" % (path, os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    os.replace(tmp, path)
    return path


def commit_reconcile_readback(ticket, digest, *, lease_epoch=None, runs_dir=None):
    """재시도 전 권위 키 readback — verdict: ABSENT|EXISTING|CONFLICT|UNKNOWN|STALE.
    메모리 추정이 아니라 영수증 폴더를 통째로 다시 읽는다. 이 티켓의 깨진 영수증·깨진 tmp 가 있으면 UNKNOWN."""
    tid = str(ticket or "").strip()
    out = {"enabled": True, "flag": COMMIT_RECONCILE_FLAG, "ticket": tid, "digest": digest,
           "verdict": "ABSENT", "receipt": None, "unreadable": [], "tmp_bad": [], "lease_epoch": lease_epoch}
    if not tid:
        out.update({"verdict": "UNKNOWN", "reason": "ticket_missing"})
        return out
    d = runs_dir or WORK_CORE_RUNS_DIR
    if not os.path.isdir(d):
        out["reason"] = "no_runs_dir"
        return out
    try:
        names = sorted(os.listdir(d), reverse=True)
    except Exception as exc:
        out.update({"verdict": "UNKNOWN", "reason": "runs_dir_unreadable:%s" % type(exc).__name__})
        return out
    needle_a = '"ticket": "%s"' % tid
    needle_b = '"ticket":"%s"' % tid
    best = None
    for n in names:
        if not (n.startswith("run_") and (n.endswith(".json") or ".json.tmp." in n)):
            continue
        p = os.path.join(d, n)
        if not os.path.isfile(p):
            continue
        try:
            with open(p, encoding="utf-8", errors="ignore") as fh:
                raw = fh.read()
            data = json.loads(raw)
        except Exception:
            if needle_a in raw or needle_b in raw:
                (out["tmp_bad"] if ".json.tmp." in n else out["unreadable"]).append(n)
            continue
        if not isinstance(data, dict) or str(data.get("ticket") or "").strip() != tid:
            continue
        if ".json.tmp." in n:
            continue  # 완성된 tmp = 교체 전 크래시 → 커밋 아님(재시도 허용)
        if best is None and str(data.get("committed_step") or "").strip():
            best = (n, data)
    if out["unreadable"] or out["tmp_bad"]:
        out.update({"verdict": "UNKNOWN", "reason": "receipt_unreadable_or_partial"})
        return out
    if best is None:
        out["reason"] = "no_committed_receipt"
        return out
    n, data = best
    out["receipt"] = n
    rec_digest = str(data.get("stable_input_rev") or data.get("input_rev") or "").strip()
    if lease_epoch is not None and data.get("lease_epoch") is not None:
        try:
            if int(lease_epoch) != int(data.get("lease_epoch")):
                out.update({"verdict": "STALE", "reason": "lease_epoch_changed"})
                return out
        except Exception:
            pass
    if digest and rec_digest and digest == rec_digest:
        out["verdict"] = "EXISTING"
    elif not digest or not rec_digest:
        out.update({"verdict": "UNKNOWN", "reason": "digest_missing"})
    else:
        out["verdict"] = "CONFLICT"
    return out


def commit_reconcile_selftest():
    """격리 시험 — 임시 폴더에서 실제 원자 writer(write_receipt_atomic)와 readback 을 돌린다.
    운영 폴더·실제 티켓·실제 커밋 권위는 건드리지 않는다."""
    import tempfile
    import shutil
    root = tempfile.mkdtemp(prefix="wc_commit_reconcile_")
    cases = []

    def rec(ticket, digest, *, epoch=1, step="verify", verify_ok=True):
        return {"ticket": ticket, "committed_step": step, "input_rev": digest,
                "stable_input_rev": digest, "lease_epoch": epoch,
                "verify": {"ok": bool(verify_ok), "skipped": False,
                           "checks": [{"ok": True, "tool": "py_compile"}]}}

    def chk(name, got, want):
        cases.append({"case": name, "ok": got == want, "got": got, "want": want})

    try:
        write_receipt_atomic(os.path.join(root, "run_20260101_000000_000_1.json"), rec("T-N", "d1"))
        chk("normal_existing", commit_reconcile_readback("T-N", "d1", runs_dir=root).get("verdict"), "EXISTING")
        chk("before_commit_absent", commit_reconcile_readback("T-B", "d2", runs_dir=root).get("verdict"), "ABSENT")
        write_receipt_atomic(os.path.join(root, "run_20260101_000001_000_2.json"), rec("T-A", "d3"))
        chk("ack_loss_existing", commit_reconcile_readback("T-A", "d3", runs_dir=root).get("verdict"), "EXISTING")
        chk("conflict", commit_reconcile_readback("T-A", "other", runs_dir=root).get("verdict"), "CONFLICT")
        with open(os.path.join(root, "run_20260101_000002_000_3.json"), "w", encoding="utf-8") as fh:
            fh.write('{"ticket": "T-C", "committed_step": "verify", ')
        chk("unreadable_unknown", commit_reconcile_readback("T-C", "d4", runs_dir=root).get("verdict"), "UNKNOWN")
        with open(os.path.join(root, "run_20260101_000003_000_4.json.tmp.99"), "w", encoding="utf-8") as fh:
            fh.write('{"ticket": "T-D", "committed_st')
        chk("partial_tmp_unknown", commit_reconcile_readback("T-D", "d5", runs_dir=root).get("verdict"), "UNKNOWN")
        with open(os.path.join(root, "run_20260101_000004_000_5.json.tmp.98"), "w", encoding="utf-8") as fh:
            json.dump(rec("T-E", "d6"), fh, ensure_ascii=False)
        chk("complete_tmp_absent", commit_reconcile_readback("T-E", "d6", runs_dir=root).get("verdict"), "ABSENT")
        chk("stale_epoch", commit_reconcile_readback("T-N", "d1", lease_epoch=2, runs_dir=root).get("verdict"), "STALE")
        chk("no_ticket_unknown", commit_reconcile_readback("", "d7", runs_dir=root).get("verdict"), "UNKNOWN")
        _p = os.path.join(root, "run_20260101_000005_000_6.json")
        write_receipt_atomic(_p, rec("T-F", "d8"))
        _tmps = [x for x in os.listdir(root) if x.startswith(os.path.basename(_p)) and ".tmp." in x]
        with open(_p, encoding="utf-8") as fh:
            _ok_json = isinstance(json.load(fh), dict)
        chk("atomic_writer_clean", bool(_ok_json and not _tmps), True)
    finally:
        shutil.rmtree(root, ignore_errors=True)
    return {"ok": all(c["ok"] for c in cases), "passed": sum(1 for c in cases if c["ok"]),
            "total": len(cases), "cases": cases, "flag": COMMIT_RECONCILE_FLAG,
            "rollback": COMMIT_RECONCILE_FLAG + "=0", "isolated_dir_removed": not os.path.isdir(root)}


# ══════════════════ 261228 공공리서치 ROUTER: 엄격 정형 결과 판정 (롤백 STRICT_JSON_RESULT_V1=0 · 기본 ON — 261228 슬롯1 승격) ══════════════════
#   코드팩 REVIEW_ONLY_PUBLIC_RESEARCH_ROUTER_V1 의 순수 계약 strict_result 를 work_core 에 이식한다.
#   - 엔벨로프(정확 키 집합): {"request_id","scope","version","rc","status","payload"}
#     · request_id/scope/version = 비어 있지 않은 str(≤128) · rc = native int(0..255, bool 거부)
#     · status ∈ {"ok","need_human","fail"} · status=="ok" 이면 rc==0
#     · payload 키·타입은 payload_fields 로 정확 지정(type(x) is t → bool 은 int 자리에 못 들어감)
#   - 원문 bytes 1..16384B · 중복 키(object_pairs_hook) · NaN/Infinity/1e999 거부
#   - 통과해도 의미(업무) 검증은 별도 — independent_verification_required=True.
#   - 기본 ON(261228 슬롯1 승격 · 미설정/1/true/on/yes): 자식 검증 도구 JSON 파싱 3곳(core_lock status ·
#     db_bug_scan · ui_dynamic_gate)에 같은 규칙의 엄격 로더(_strict_json_obj) 적용 — 중복 키·비유한수·크기
#     초과면 기존 안전 분기(예외→경고/차단)로 떨어진다(261228 슬롯2 카나리 오탐 0·미탐 0 확인 후 승격).
#   - 롤백(1초, STRICT_JSON_RESULT_V1=0/false/off/no): 기존 json.loads 그대로(관찰·skip, 안전 우회 없음).
STRICT_JSON_RESULT_FLAG = "STRICT_JSON_RESULT_V1"
STRICT_JSON_RESULT_DEFAULT = "1"
STRICT_JSON_MAX_BYTES = 16384


def strict_json_result_on():
    """STRICT_JSON_RESULT_V1 (기본 ON) — 0/false/off/no 일 때만 꺼진다(1초 롤백)."""
    return os.getenv(STRICT_JSON_RESULT_FLAG, STRICT_JSON_RESULT_DEFAULT).strip().lower() not in ("0", "false", "off", "no")


def strict_result(raw, expected, payload_fields):
    """엄격 정형 결과 판정 — 통과 시 dict, 불합격 None. (코드팩 ROUTER_V1 strict_result 동일 계약)"""
    if type(raw) is not bytes or not 0 < len(raw) <= STRICT_JSON_MAX_BYTES:
        return None
    if type(expected) is not dict or set(expected) != {"request_id", "scope", "version"}:
        return None
    if any(type(v) is not str or not v.strip() or len(v) > 128 for v in expected.values()):
        return None
    if type(payload_fields) is not dict or not all(type(k) is str and k and v in (str, int, bool) for k, v in payload_fields.items()):
        return None

    def pairs(items):
        out = {}
        for k, v in items:
            if k in out:
                raise ValueError("duplicate")
            out[k] = v
        return out

    def constant(_):
        raise ValueError("nonfinite")

    def finite(s):
        v = float(s)
        if not math.isfinite(v):
            raise ValueError("nonfinite")
        return v

    try:
        d = json.loads(raw.decode("utf-8"), object_pairs_hook=pairs, parse_constant=constant, parse_float=finite)
    except (UnicodeDecodeError, ValueError, TypeError, RecursionError, OverflowError):
        return None
    if type(d) is not dict or set(d) != set(expected) | {"rc", "status", "payload"}:
        return None
    if any(type(d[k]) is not str or d[k] != v for k, v in expected.items()):
        return None
    if type(d["rc"]) is not int or not 0 <= d["rc"] <= 255:
        return None
    if d["status"] not in ("ok", "need_human", "fail") or (d["status"] == "ok" and d["rc"] != 0):
        return None
    p = d["payload"]
    if type(p) is not dict or set(p) != set(payload_fields):
        return None
    if any(type(p[k]) is not t or (t is str and (not p[k].strip() or len(p[k]) > 4096)) for k, t in payload_fields.items()):
        return None
    return {"schema_valid": True, "status": d["status"], "rc": d["rc"], "payload": p,
            "independent_verification_required": True}


def strict_result_precheck(raw, expected, payload_fields):
    """precheck 진입점 — OFF 면 skip(기존 동작 그대로), ON 이면 strict_result 판정."""
    if not strict_json_result_on():
        return {"enabled": False, "skipped": True, "flag": STRICT_JSON_RESULT_FLAG + "=0"}
    res = strict_result(raw, expected, payload_fields)
    if res is None:
        return {"enabled": True, "accepted": False, "schema_valid": False}
    return {"enabled": True, "accepted": True, "schema_valid": True, "status": res["status"], "rc": res["rc"],
            "payload": res["payload"], "independent_verification_required": True}


def _strict_json_obj(raw, max_bytes=262144):
    """자식 도구 JSON 출력용 엄격 로더 — strict_result 와 같은 규칙(중복 키·비유한수·크기·UTF-8)을 json.loads 대체로.
    위반 시 ValueError 계열 예외 → 호출부의 기존 except 안전 분기로 떨어진다(새 통과 경로 없음)."""
    if type(raw) is not bytes or not 0 < len(raw) <= max_bytes:
        raise ValueError("strict_json_size")
    def _pairs(items):
        out = {}
        for k, v in items:
            if k in out:
                raise ValueError("strict_json_duplicate_key")
            out[k] = v
        return out
    def _const(_):
        raise ValueError("strict_json_nonfinite")
    def _finite(txt):
        v = float(txt)
        if not math.isfinite(v):
            raise ValueError("strict_json_nonfinite")
        return v
    return json.loads(raw.decode("utf-8"), object_pairs_hook=_pairs, parse_constant=_const, parse_float=_finite)


# ══════════════════ 261228 WORK_CORE_NO_POLL_RULE_V1: 사전 안내문 1줄 규칙(롤백 0) ══════════════════
NO_POLL_RULE_FLAG = "WORK_CORE_NO_POLL_RULE_V1"
NO_POLL_RULE_TEXT = ("배포+즉시 검증(합성/드라이런) 끝나면 크론·타이머·백업 회차 대기·반복 폴링 금지 "
                     "— 즉시 종료하고 다음 회차 확인은 0토큰 감시에 인계.")


def no_poll_rule_line():
    """사전 안내문에 박는 1줄 규칙. WORK_CORE_NO_POLL_RULE_V1=0 이면 빈 문자열(1초 롤백)."""
    return NO_POLL_RULE_TEXT if flag_on(NO_POLL_RULE_FLAG) else ""


# ══════════════════ 261228 KODEX3 V1.1 P0-1: prep 재사용 계약 (prep.py 순수 판단 흡수) ══════════════════
#   같은 권위 키(source·scope·rule·permission·input SHA + lease 세대 + freshness bucket)와
#   실제 산출물 SHA(sha256(slot_pack 원문))·TTL 이 모두 맞을 때만 기존 준비팩을 재사용한다(PREP_REUSE).
#   PREP_REUSE 는 완료가 아니다 — 실제 실행·검증은 기존 단계 그대로. 판정은 stage_prep 만 소비한다.
#   롤백(1초): V11_PREP_CONTRACT_V1=0 → 재사용·영수증 저장 0(기존처럼 매번 무료 사전검사 실행).
V11_PREP_FLAG = "V11_PREP_CONTRACT_V1"
V11_PREP_TTL_S = 600
V11_PREP_MAX_ITEMS = 80
V11_PREP_MAX_CHARS = 64000


def v11_prep_on():
    return flag_on(V11_PREP_FLAG)


@dataclass(frozen=True)
class PrepKey:
    source_sha: str
    scope_sha: str
    rule_sha: str
    permission_sha: str
    input_sha: str
    generation: int
    freshness_bucket: str


@dataclass(frozen=True)
class PrepReceipt:
    key: PrepKey
    rc: int
    semantic: str
    observed_at: float
    artifact_sha: str


def _v11p_sha(s):
    return isinstance(s, str) and re.fullmatch(r"[0-9a-f]{64}", s) is not None


def _v11p_numeric(x):
    try:
        return type(x) in (int, float) and math.isfinite(x)
    except (OverflowError, TypeError):
        return False


def prep_decision(current, receipt, *, artifact_current_sha, now, ttl, lock_state):
    """prep.py prep_decision 원문 로직(순수 판단 · 실행/완료 게이트 아님)."""
    if (not isinstance(current, PrepKey)
            or not all(_v11p_sha(x) for x in (current.source_sha, current.scope_sha, current.rule_sha,
                                              current.permission_sha, current.input_sha))
            or type(current.generation) is not int or current.generation < 0
            or not isinstance(current.freshness_bucket, str) or not current.freshness_bucket
            or not _v11p_numeric(now) or not _v11p_numeric(ttl) or ttl <= 0):
        return "HOLD_UNKNOWN_PROVENANCE"
    if (isinstance(receipt, PrepReceipt) and receipt.key == current
            and type(receipt.rc) is int and receipt.rc == 0 and receipt.semantic == "PREP_PASS"
            and _v11p_sha(artifact_current_sha) and artifact_current_sha == receipt.artifact_sha
            and _v11p_numeric(receipt.observed_at) and 0 <= now - receipt.observed_at <= ttl):
        return "PREP_REUSE"
    return {"OWNED": "REBUILD_PREP_ONLY", "BUSY": "WAIT_EXISTING_EVENT",
            "NOT_REQUESTED": "ACQUIRE_EXISTING_LOCK"}.get(lock_state, "HOLD_UNKNOWN_LOCK") \
        if isinstance(lock_state, str) else "HOLD_UNKNOWN_LOCK"


def _v11p_text_sha(s):
    return hashlib.sha256(str(s).encode("utf-8", "ignore")).hexdigest()


def _v11p_state_path():
    return os.environ.get("WORK_CORE_V11_PREP_STATE") or os.path.join(STATE, "v11_prep_receipts.json")


def _v11p_eff_no_llm(no_llm):
    use_llm = os.getenv("WORK_CORE_PREFLIGHT_LLM", "0").strip().lower() in ("1", "true", "on", "yes")
    return bool(no_llm) or not use_llm


def _v11p_key(goal, ticket, paths, eff_no_llm):
    """현재 prep 입력의 7요소 권위 키. 티켓 머리말은 파일 1개만 읽는다(전체 탐색 0)."""
    tid = str(ticket or "").strip()
    tpath, _meta = _prep_comment_find_ticket(tid) if tid else (None, {})
    head = ""
    if tpath:
        try:
            with open(tpath, encoding="utf-8", errors="ignore") as fh:
                head = fh.read(3500)
        except Exception:
            head = ""
    tsha = _sha256_file(tpath) if tpath else ""
    try:  # 261229-273 prep 자기 댓글이 키를 바꿔 재사용이 깨지지 않게(안정 해시)
        from zr_modules import prep_reuse_usage as _pru_sha
        _stable = _pru_sha.stable_ticket_sha(tpath) if tpath else ""
        if _stable:
            tsha = _stable
    except Exception:
        pass
    source_sha = tsha if _v11p_sha(tsha) else _v11p_text_sha("work_core.prep|ticket=%s|goal=%s" % (tid, goal or ""))
    norm = _resume_norm_paths(paths)
    scope_sha = _v11p_text_sha(json.dumps(norm, ensure_ascii=False))
    rule_sha = _v11p_text_sha("work_core.prep.v11|eff_no_llm=%d|preflight=%s|done_criteria=%s|prepass=%s" % (
        1 if eff_no_llm else 0, _sha256_file(PREFLIGHT) or "missing",
        os.getenv("WORK_CORE_DONE_CRITERIA_V1", "1"), os.getenv("RECIPE_PREPASS_REAL_V1", "1")))
    files = {p: (_sha256_file(p) or "missing") for p in norm}
    input_sha = _v11p_text_sha(json.dumps({"goal": str(goal or ""), "files": files}, sort_keys=True, ensure_ascii=False))
    m_tok = re.search(r'^lease_token:\s*["\']?([^"\'\n]+)', head, re.M)
    m_ep = re.search(r'^lease_epoch:\s*["\']?(\d+)', head, re.M)
    m_cb = re.search(r'^claimed_by:\s*["\']?([^"\'\n]+)', head, re.M)
    lease_token = m_tok.group(1).strip() if m_tok else ""
    lease_epoch = int(m_ep.group(1)) if m_ep else 0
    claimed_by = m_cb.group(1).strip() if m_cb else ""
    permission_sha = _v11p_text_sha(json.dumps({"lease_token": lease_token, "lease_epoch": lease_epoch,
                                                 "claimed_by": claimed_by}, sort_keys=True, ensure_ascii=False))
    bucket = "kst-h:" + time.strftime("%Y%m%dT%H", time.gmtime(time.time() + 9 * 3600))
    return PrepKey(source_sha, scope_sha, rule_sha, permission_sha, input_sha, lease_epoch, bucket)


def _v11p_item_id(key):
    return _v11p_text_sha("|".join((key.source_sha, key.scope_sha, key.input_sha)))[:32]


def _v11p_lock_state(paths):
    """기존 core_lock 보유 현황 → BUSY|NOT_REQUESTED|UNKNOWN (새 락 0)."""
    try:
        hs = _prep_comment_holders(paths)
    except Exception:
        return "UNKNOWN"
    return "BUSY" if hs else "NOT_REQUESTED"


def _v11p_load():
    try:
        with open(_v11p_state_path(), encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


# 261229 슬롯1 · COMBO-A: prep 호출부 중복 체크 — 같은 티켓·같은 입력이면 최근 5분 내 prep 영수증을
#   임대토큰(permission)·시(hour) 버킷과 무관하게 재사용해 free_preflight 서브프로세스를 1회로 줄인다.
#   롤백(1초): WORK_CORE_PREP_CALLSITE_REUSE_V1=0 → 예전처럼 V11 키가 맞을 때만 재사용.
def prep_callsite_lookup(goal, ticket, paths, no_llm=False):
    if not flag_on("WORK_CORE_PREP_CALLSITE_REUSE_V1"):
        return {"enabled": False, "decision": "OFF", "slot_pack": None}
    try:
        eff_no_llm = _v11p_eff_no_llm(no_llm)
        key = _v11p_key(goal, ticket, paths, eff_no_llm)
        iid = _v11p_item_id(key)          # source_sha+scope_sha+input_sha 만으로 찾는다(permission·bucket 무시)
        ttl = float(os.environ.get("WORK_CORE_PREP_CALLSITE_TTL_S", "300") or 300)
        now = time.time()
        doc = _v11p_load()
        items = doc.get("items") if isinstance(doc.get("items"), dict) else {}
        best = None
        for it in items.values():
            if not isinstance(it, dict) or not isinstance(it.get("key"), dict):
                continue
            k = it["key"]
            if _v11p_text_sha("|".join((str(k.get("source_sha") or ""), str(k.get("scope_sha") or ""),
                                        str(k.get("input_sha") or ""))))[:32] != iid:
                continue
            if it.get("rc") != 0 or it.get("semantic") != "PREP_PASS":
                continue
            sp = it.get("slot_pack")
            if not isinstance(sp, str) or not sp:
                continue
            if hashlib.sha256(sp.encode("utf-8")).hexdigest() != it.get("artifact_sha"):
                continue
            age = now - float(it.get("observed_at") or 0)
            if age < 0 or age > ttl:
                continue
            if best is None or float(it.get("observed_at") or 0) > float(best.get("observed_at") or 0):
                best = it
        if best is not None:
            return {"enabled": True, "decision": "PREP_REUSE_CALLSITE", "reused": True,
                    "age_s": round(now - float(best.get("observed_at") or 0), 1),
                    "input_sha16": key.input_sha[:16],
                    "slot_pack": best.get("slot_pack")}
    except Exception as _cs_e:
        return {"enabled": True, "decision": "ERROR", "error": type(_cs_e).__name__, "slot_pack": None}
    return {"enabled": True, "decision": "MISS", "slot_pack": None}


def v11_prep_lookup(goal, ticket, paths, no_llm=False):
    """저장된 prep 영수증과 현재 키를 대조. PREP_REUSE 면 slot_pack 원문을 함께 돌려준다."""
    eff_no_llm = _v11p_eff_no_llm(no_llm)
    key = _v11p_key(goal, ticket, paths, eff_no_llm)
    try:
        ttl = int(os.environ.get("WORK_CORE_V11_PREP_TTL_S", str(V11_PREP_TTL_S)) or V11_PREP_TTL_S)
    except Exception:
        ttl = V11_PREP_TTL_S
    now = time.time()
    items = _v11p_load().get("items") or {}
    item = items.get(_v11p_item_id(key)) if isinstance(items, dict) else None
    receipt = None
    art_sha = ""
    slot_pack = None
    if isinstance(item, dict) and isinstance(item.get("key"), dict):
        try:
            k = PrepKey(**{f: item["key"].get(f) for f in ("source_sha", "scope_sha", "rule_sha",
                       "permission_sha", "input_sha", "generation", "freshness_bucket")})
            receipt = PrepReceipt(k, item.get("rc"), item.get("semantic"), item.get("observed_at"), item.get("artifact_sha"))
            if isinstance(item.get("slot_pack"), str):
                slot_pack = item["slot_pack"]
                art_sha = hashlib.sha256(slot_pack.encode("utf-8")).hexdigest()
        except Exception:
            receipt = None
    lock_state = _v11p_lock_state(paths)
    decision = prep_decision(key, receipt, artifact_current_sha=art_sha, now=now, ttl=ttl, lock_state=lock_state)
    out = {"enabled": True, "flag": V11_PREP_FLAG, "decision": decision, "ttl_s": ttl,
           "lock_state": lock_state, "bucket": key.freshness_bucket, "input_sha16": key.input_sha[:16], "reused": False}
    if decision == "PREP_REUSE":
        out["reused"] = True
        out["artifact_sha"] = art_sha
        out["age_s"] = round(now - float(receipt.observed_at), 1)
        out["slot_pack"] = slot_pack
    return out


def v11_prep_store(goal, ticket, paths, no_llm, slot_pack, rc, sources_checked=None):
    """성공한 prep(slot_pack 원문 + 정확한 int rc=0)을 권위 키 영수증으로 1건 저장. 실패·과대는 저장 안 함."""
    if not (isinstance(slot_pack, str) and slot_pack and type(rc) is int and rc == 0):
        return None
    if len(slot_pack) > V11_PREP_MAX_CHARS:
        return None
    import fcntl as _v11fcntl
    key = _v11p_key(goal, ticket, paths, _v11p_eff_no_llm(no_llm))
    art_sha = hashlib.sha256(slot_pack.encode("utf-8")).hexdigest()
    iid = _v11p_item_id(key)
    path = _v11p_state_path()
    os.makedirs(os.path.dirname(path), exist_ok=True)
    lh = open(path + ".lock", "a", encoding="utf-8")
    try:
        _v11fcntl.flock(lh.fileno(), _v11fcntl.LOCK_EX)
        doc = _v11p_load()
        items = doc.get("items") if isinstance(doc.get("items"), dict) else {}
        items[iid] = {"key": {"source_sha": key.source_sha, "scope_sha": key.scope_sha, "rule_sha": key.rule_sha,
                              "permission_sha": key.permission_sha, "input_sha": key.input_sha,
                              "generation": key.generation, "freshness_bucket": key.freshness_bucket},
                      "rc": 0, "semantic": "PREP_PASS", "observed_at": time.time(),
                      "artifact_sha": art_sha, "slot_pack": slot_pack}
        if isinstance(sources_checked, dict) and sources_checked:
            items[iid]["sources_checked"] = dict(sources_checked)  # 261228 PREP_RECEIPT_GATE_V1 도장(기존 필드 무변)
        if len(items) > V11_PREP_MAX_ITEMS:
            keep = sorted(items.items(), key=lambda kv: (kv[1] or {}).get("observed_at") or 0, reverse=True)[:V11_PREP_MAX_ITEMS]
            items = dict(keep)
        tmp = "%s.tmp.%d" % (path, os.getpid())
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump({"version": 1, "flag": V11_PREP_FLAG, "items": items}, fh, ensure_ascii=False)
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    finally:
        try:
            _v11fcntl.flock(lh.fileno(), _v11fcntl.LOCK_UN)
        except Exception:
            pass
        lh.close()
    return {"enabled": True, "flag": V11_PREP_FLAG, "decision": "STORED", "stored": True,
            "bucket": key.freshness_bucket, "input_sha16": key.input_sha[:16], "artifact_sha": art_sha[:16], "reused": False}


# ══════════════════ 261228 KODEX3 V1.1 P0-4: 실소비 계약 (consumption.py 순수 판정 흡수) ══════════════════
#   추천→전달→읽음→사용→검증(또는 과거 검증 재사용→검증) 사슬을 인정된 정본 영수증으로만 판정한다.
#   allow_close 는 계약 적합성만 나타낸다(완료·종결 판정은 기존 공식 큐·검증이 다시 확인).
#   증거가 없으면 USAGE_UNKNOWN — 사용량 미확인을 0으로 집계하지 않는다.
#   롤백(1초): V11_CONSUMPTION_CONTRACT_V1=0 → 판정 없음(기존 동작 그대로).
V11_CONSUMPTION_FLAG = "V11_CONSUMPTION_CONTRACT_V1"
KEYS = ("ticket_id", "attempt_id", "lease_epoch", "input_rev", "source_rev", "scope_sha", "rule_rev", "auth_scope", "worker")
EQUIV = ("input_rev", "source_rev", "scope_sha", "rule_rev", "auth_scope")


def v11_consumption_on():
    return os.environ.get(V11_CONSUMPTION_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _v11c_sha(s):
    return isinstance(s, str) and len(s) == 64 and all(c in "0123456789abcdef" for c in s)


def _v11c_word(s):
    return isinstance(s, str) and bool(s.strip())


def _v11c_rc0(v):
    return type(v) is int and v == 0


def contract(expected, events, meter, verified_original=None):
    """consumption.py contract 원문 로직 — 작업코어·무토큰 실제 소비 계약(허가가 아니라 적합성 판정)."""
    def hold(reason):
        return {"allow_close": False, "reason": reason, "class": "UNKNOWN"}

    def bound(obj):
        return isinstance(obj, dict) and all(k in obj and type(obj[k]) is type(expected[k]) and obj[k] == expected[k] for k in KEYS)

    if not isinstance(expected, dict) or any(k not in expected for k in KEYS):
        return hold("BINDING_MISSING")
    if (type(expected["lease_epoch"]) is not int or expected["lease_epoch"] < 0
            or any(not _v11c_word(expected[k]) for k in KEYS if k != "lease_epoch")
            or not _v11c_sha(expected["scope_sha"])):
        return hold("INVALID_BINDING")
    if not isinstance(events, list) or len(events) < 2 or not all(bound(e) for e in events):
        return hold("ATTEMPT_OR_SCOPE_MISMATCH")
    ids = [e.get("receipt_id") for e in events]
    seq = [e.get("seq") for e in events]
    if (any(not _v11c_word(i) for i in ids) or len(set(ids)) != len(ids)
            or any(type(s) is not int or s < 0 for s in seq) or any(a >= b for a, b in zip(seq, seq[1:]))):
        return hold("REPLAY_OR_ORDER")
    stages = [e.get("stage") for e in events]
    reuse = stages == ["reuse", "verify"]
    if not reuse and stages != ["recommend", "deliver", "read", "use", "verify"]:
        return hold("CONSUMPTION_CHAIN_MISSING")
    action, verify = events[-2:]
    artifact = action.get("artifact_sha")
    if not _v11c_sha(artifact) or verify.get("artifact_sha") != artifact:
        return hold("ARTIFACT_MISMATCH")
    if not _v11c_rc0(action.get("rc")) or not _v11c_rc0(verify.get("rc")) or verify.get("semantic") != "PASS":
        return hold("EXEC_OR_VERIFY_FAILED")
    reviewer = verify.get("reviewer")
    actor = expected["worker"]
    if not _v11c_word(reviewer) or reviewer == actor:
        return hold("INDEPENDENT_REVIEW_MISSING")
    if reuse:
        old = verified_original
        if (not isinstance(old, dict) or old.get("independent_pass") is not True or old.get("artifact_sha") != artifact
                or not _v11c_word(action.get("original_receipt_id")) or old.get("receipt_id") != action.get("original_receipt_id")
                or not all(k in old and type(old[k]) is type(expected[k]) and old[k] == expected[k] for k in EQUIV)):
            return hold("STALE_OR_UNVERIFIED_ORIGINAL")
    elif not _v11c_word(action.get("recipe_rev")) or not all(e.get("recipe_rev") == action.get("recipe_rev") for e in events):
        return hold("RECIPE_VERSION_MISMATCH")
    known = bound(meter) and meter.get("coverage_complete") is True and type(meter.get("model_calls")) is int and meter["model_calls"] >= 0
    calls = meter["model_calls"] if known else None
    classification = ("REUSED_NO_NEW_MODEL" if reuse else "EXECUTED_NO_MODEL") if calls == 0 else ("REUSED_MODEL_CALLS" if reuse else "EXECUTED_MODEL_CALLS") if calls is not None else "USAGE_UNKNOWN"
    return {"allow_close": True, "reason": "PASS", "class": classification, "new_model_calls": calls, "recipe_executed": not reuse}


def v11_consumption_report(report):
    """종결 보고서의 정본 소비 증거(report['consumption'])만 계약에 넘긴다. 없으면 USAGE_UNKNOWN(0 집계 금지)."""
    if not v11_consumption_on() or not isinstance(report, dict):
        return None
    blk = report.get("consumption")
    if isinstance(blk, dict) and "expected" in blk:
        try:
            return contract(blk.get("expected"), blk.get("events"), blk.get("meter"), blk.get("verified_original"))
        except Exception as e:
            return {"allow_close": False, "reason": "ADAPTER_ERROR:" + type(e).__name__, "class": "UNKNOWN"}
    return {"allow_close": False, "reason": "EVIDENCE_MISSING", "class": "USAGE_UNKNOWN"}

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
# 261228 VOLATILE_REV_FIX_V1: 승인 루프가 다시 쓰는 approved_at·long_wait_boost 도 휘발 필드로 무시(롤백 0 → 옛 정규식).
_RESUME_TICKET_VOLATILE_RE_V2 = re.compile(
    r"^(status|leased_by|claimed_by|claimed_at|lease_until|reclaim_asked_at|lease_token|updated_at|completed_at|done_at|approved_at|long_wait_boost)\s*:", re.I)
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
    _vol_re = _RESUME_TICKET_VOLATILE_RE_V2 if flag_on("VOLATILE_REV_FIX_V1") else _RESUME_TICKET_VOLATILE_RE
    if lines and lines[0].strip() == "---":
        i = 1
        while i < len(lines) and lines[i].strip() != "---":
            ln = lines[i]
            if not _vol_re.match(ln.strip()):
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
    _fp = {"ticket_sha256": hashlib.sha256(canon.encode("utf-8", "ignore")).hexdigest(), "ticket_found": True}
    # 261228 BUNDLE3 #3: 휘발 표시·회수 필드를 뺀 '안정 지문'을 덧붙인다(기존 ticket_sha256 은 그대로).
    #   왜: 클레임·회수·승인·표시 갱신만으로 영수증이 stale 이 되어 재검증·반납이 반복되던 문제(24h 1,023건 churn).
    #   롤백: STABLE_INPUT_REV_V1=0
    try:
        import stable_input_rev as _sir_stable
        if _sir_stable.flag_on():
            _fp["ticket_sha256_stable"] = _sir_stable.stable_ticket_fingerprint(tid, text)
    except Exception:
        pass
    return _fp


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
    _rev = {"input_rev": "sha256:" + hashlib.sha256(canon.encode("utf-8")).hexdigest(),
            "ticket_sha256": fp["ticket_sha256"], "files": files, "input_paths": sorted(files.keys())}
    # 261228 BUNDLE3 #3: 안정 지문이 있으면 stable_input_rev·files_sha256 을 함께 낸다(input_rev 값은 불변).
    try:
        if fp.get("ticket_sha256_stable"):
            _scanon = json.dumps({"ticket_id": tid, "ticket_sha256": fp["ticket_sha256_stable"], "files": files},
                                 sort_keys=True, ensure_ascii=False, separators=(",", ":"))
            _rev["stable_input_rev"] = "sha256:" + hashlib.sha256(_scanon.encode("utf-8")).hexdigest()
            _rev["files_sha256"] = files
    except Exception:
        pass
    return _rev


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
        # 261228 LIMIT_REDESIGN_3Q_V1: HOLD 기록 사유에 한계 키워드+3문장 표식 판정 부착(경고 우선, 기록 차단 0).
        _l3_hold = limit_redesign_3q_check(rec.get("verdict") or "HOLD", str(rec.get("reason") or ""))
        if _l3_hold.get("applies"):
            rec["limit_redesign_3q"] = _l3_hold
        with open(RESUME_HOLDS_LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as e:
        print(f"[work_core] _resume_log_hold failed: {e}", file=sys.stderr)


def _resume_verified_commit_v1(report):
    # This is reusable verification-step evidence, not authorization to close.
    if not isinstance(report, dict) or report.get("outcome") in ("HOLD", "FAIL"):
        return False
    verify = report.get("verify")
    if not isinstance(verify, dict) or verify.get("ok") is not True or verify.get("skipped"):
        return False
    checks = verify.get("checks")
    if not isinstance(checks, list) or not checks:
        return False
    return all(isinstance(c, dict) and c.get("ok") is True
               and not any(c.get(k) for k in ("skipped", "skipped_non_ui", "warn", "dry_run_readonly_ast"))
               and (c.get("tool") != "dir_py_compile" or (type(c.get("count")) is int and c["count"] > 0))
               for c in checks)


# ══════════════════ 261229 MASTER44_S2 WORK_CORE_LEASE_GEN_GUARD_V1: 세대 번호 안 맞는 옛 작업 보고 자동 반려 ══════════════════
#   진행중 티켓 머리말의 lease_epoch·lease_token 이 정본이다. 호출 일꾼이 제시한 세대
#   (--lease-token 또는 env HERMES_LEASE_EPOCH/WORK_CORE_LEASE_EPOCH/WC3_LEASE_EPOCH)가 현재보다 낮거나
#   토큰이 다르면 그 보고는 재선점 뒤 옛 세대의 것 → HOLD(반려). 제시값이 없으면 판단 근거가 없으니 종전 그대로.
#   롤백(1초): WORK_CORE_LEASE_GEN_GUARD_V1=0.
LEASE_GEN_GUARD_FLAG = "WORK_CORE_LEASE_GEN_GUARD_V1"


def lease_gen_guard_enabled():
    return flag_on(LEASE_GEN_GUARD_FLAG)


def _inprog_ticket_lease_meta(ticket):
    """진행중 티켓 머리말의 현재 작업권(세대·토큰) — 읽기 전용. 진행중에 없으면 None."""
    tid = str(ticket or "").strip()
    if not tid:
        return None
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
            em = re.search(r'^lease_epoch:\s*["\']?(\d+)', head, re.M)
            tm = re.search(r'^lease_token:\s*["\']?([^"\'\n]+)["\']?', head, re.M)
            ep = int(em.group(1)) if em else 0
            tok = tm.group(1).strip() if tm else ""
            if ep <= 0 and not tok:
                return None
            return {"epoch": ep, "token": tok, "path": p}
    except Exception:
        return None
    return None


def _presented_lease_epoch_env():
    for k in ("HERMES_LEASE_EPOCH", "WORK_CORE_LEASE_EPOCH", "WC3_LEASE_EPOCH"):
        v = str(os.getenv(k, "") or "").strip()
        if v.lstrip("-").isdigit():
            return int(v)
    return 0


def lease_generation_guard(ticket, lease_token=""):
    """옛 세대 작업 보고 반려 판정 — verdict OK | HOLD.
    토큰 불일치(다른 세대·다른 주인 토큰) > 제시 세대 < 현재 세대 순으로 본다."""
    out = {"enabled": lease_gen_guard_enabled(), "ticket": str(ticket or "").strip()}
    if not out["enabled"] or not out["ticket"]:
        out.update({"verdict": "OK", "reason": "disabled_or_no_ticket"})
        return out
    cur = _inprog_ticket_lease_meta(out["ticket"])
    if not cur:
        out.update({"verdict": "OK", "reason": "no_inprogress_lease_meta"})
        return out
    out["current_epoch"] = cur["epoch"]
    given_tok = str(lease_token or "").strip()
    if given_tok and cur["token"] and given_tok != cur["token"]:
        out.update({"verdict": "HOLD", "hold": True, "reason": "lease_token_stale_generation",
                    "presented_token": True, "current_token": True})
        return out
    pe = _presented_lease_epoch_env()
    if pe:
        out["presented_epoch"] = pe
        if cur["epoch"] and pe < cur["epoch"]:
            out.update({"verdict": "HOLD", "hold": True, "reason": "lease_epoch_stale"})
            return out
    out.update({"verdict": "OK", "reason": "generation_match"})
    return out


# ══════════════════ 261229 CONTRACT2 WORK_CORE_HANDOVER_RESUME_V1: 인계 시 이전 작업권 무효화 + 마지막 검증 단계부터 재개 ══════════════════
#   기존: 인계(새 주인·새 lease_epoch) 뒤에도 이전 주인의 verify 커밋을 '중복 실행'으로 HOLD 하거나
#   unproven_commit_verify_required 로 막아, 새 주인이 work_core 경로로 이어 마감하지 못했다.
#   이제: ① 호출자가 현재 티켓의 작업권(현재 lease_token 또는 현재 세대 env)을 제시한 새 주인일 때만
#   이전 영수증과 현재 티켓의 세대·토큰이 다르면 '인계'로 본다(옛 토큰·무제시는 종전처럼 HOLD).
#   ② 이전 영수증에 verify.ok=true 가 있고 입력(input_rev)이 같으면 prep/exec 를 건너뛰고 verify 단계부터 재개(RESUME_OK).
#   롤백(1초): WORK_CORE_HANDOVER_RESUME_V1=0.
HANDOVER_RESUME_FLAG = "WORK_CORE_HANDOVER_RESUME_V1"


def _handover_resume_info(tid, pd, cur_tok="", presented_token=""):
    """이전 영수증의 작업권(세대·토큰)과 현재 진행중 티켓의 작업권을 비교해 인계 여부를 판정(읽기 전용)."""
    meta = _inprog_ticket_lease_meta(tid) or {}
    try:
        cur_ep = int(meta.get("epoch") or 0)
    except Exception:
        cur_ep = 0
    cur_tk = str(meta.get("token") or cur_tok or "").strip()
    try:
        prev_ep = int(pd.get("lease_epoch") or 0)
    except Exception:
        prev_ep = 0
    prev_tk = str(pd.get("lease_token") or "").strip()
    changed = bool(prev_ep and cur_ep and prev_ep != cur_ep)
    if prev_tk and cur_tk and prev_tk != cur_tk:
        changed = True
    if not prev_ep and not prev_tk and (cur_ep or cur_tk):
        changed = True  # 세대 기록 전 옛 영수증은 이전 작업권의 커밋으로 본다
    presented_tok = str(presented_token or "").strip()
    pe = _presented_lease_epoch_env()
    owner_verified = bool((presented_tok and cur_tk and presented_tok == cur_tk)
                          or (pe and cur_ep and pe == cur_ep))
    v = pd.get("verify") if isinstance(pd.get("verify"), dict) else {}
    has_verify_ok = bool(v.get("ok") is True and not v.get("skipped"))
    return {"handed_over": bool(changed), "owner_verified": bool(owner_verified),
            "prev_epoch": prev_ep, "cur_epoch": cur_ep,
            "prev_token_present": bool(prev_tk), "cur_token_present": bool(cur_tk),
            "has_verify_ok": has_verify_ok}


def resume_guard(ticket="", lease_token="", paths=None, phase="intake"):
    """재개 무결성 가드 — verdict: FRESH | RESUME_OK | HOLD.
    구 lease_token 재사용·이미 커밋된 같은 입력의 중복 실행은 HOLD(중복 실행 0)."""
    res = {"enabled": resume_step_enabled(), "phase": phase}
    tid = str(ticket or "").strip()
    if not res["enabled"]:
        res.update({"skipped": True, "reason": "WORK_CORE_RESUME_STEP_V1=0"})
        return res
    if tid and lease_gen_guard_enabled():
        _lg = lease_generation_guard(tid, lease_token)
        res["lease_generation"] = _lg
        if _lg.get("verdict") == "HOLD":
            res.update({"verdict": "HOLD", "hold": True, "reason": _lg.get("reason")})
            return res
    cur_tok = extract_lease_token(tid, lease_token) if tid else str(lease_token or "").strip()
    given_paths = [p for p in (paths or []) if str(p or "").strip()]
    receipts = _resume_receipts_for_ticket(tid) if tid else []
    if tid and commit_reconcile_on():
        # 261229 COMMIT_RECONCILE_V1: 재시도 전 권위 키 readback — 깨진 영수증·미완 tmp 면 UNKNOWN → HOLD(맹목 재시도 금지)
        _cr_rev = compute_input_rev(tid, given_paths)
        _cr_digest = str(_cr_rev.get("stable_input_rev") or _cr_rev.get("input_rev") or "")
        try:
            _cr_ep = int(extract_lease_epoch(tid) or 0) or None
        except Exception:
            _cr_ep = None
        _cr = commit_reconcile_readback(tid, _cr_digest, lease_epoch=_cr_ep)
        res["commit_reconcile"] = _cr
        if _cr.get("verdict") == "UNKNOWN":
            res.update({"verdict": "HOLD", "hold": True, "reason": "commit_readback_unknown",
                        "input_rev": _cr_rev.get("input_rev"), "lease_token": cur_tok})
            return res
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
    # 261228 BATCH-B #1: 클레임·회수·재배정·우선순위 같은 휘발 필드만 바뀌어 옛 input_rev 가 달라져도
    #   티켓 본문 + 대상 파일이 같으면 stable_input_rev 는 같다 → 같은 입력으로 판정해 재검증·반송 폭주를 줄인다.
    #   영수증에 stable_input_rev 가 둘 다 있을 때만 사용(옛 영수증은 옛 input_rev 비교 유지). 롤백: STABLE_INPUT_REV_V1=0
    prev_sv = str(pd.get("stable_input_rev") or "").strip()
    cur_sv = str(rev.get("stable_input_rev") or "").strip()
    same_basis = "input_rev"
    try:
        if prev_sv and cur_sv:
            import stable_input_rev as _sir_cmp
            if _sir_cmp.flag_on():
                same_rev = prev_sv == cur_sv
                same_basis = "stable_input_rev"
    except Exception:
        same_rev = bool(prev_rev and cur_rev == prev_rev)
        same_basis = "input_rev"
    prev_verify_ok = flag_on("WORK_CORE_RESUME_EVIDENCE_V1") and _resume_verified_commit_v1(pd)
    prior_tokens = _resume_prior_tokens(receipts)
    res.update({"previous_receipt": prev["name"], "previous_committed_step": prev_step or None,
                "previous_lease_token_present": bool(prev_tok), "input_rev": cur_rev,
                "previous_input_rev": prev_rev or None, "input_same": same_rev,
                "input_same_basis": same_basis, "stable_input_rev": cur_sv or None,
                "previous_stable_input_rev": prev_sv or None,
                "input_paths": rev["input_paths"], "lease_token": cur_tok})
    if not prev_step:
        res.update({"verdict": "FRESH", "reason": "prior_receipt_without_committed_step"})
        return res
    # 1) 이전에 쓰인 lease_token 재사용(승계) 차단 — [261229 슬롯1 · COMBO-B] 같은 lease_epoch 이면 같은 임대의 재시도로 보고 통과
    #    [261231 제안968] 직전 영수증이 verify 실패(verify.ok!=True)이고 현재 티켓 lease_token 과 일치하는 재시도도 허용
    _ep_cur = 0
    _ep_prev = 0
    try:
        _ep_cur = int(extract_lease_epoch(tid) or 0)
        _ep_prev = int(pd.get("lease_epoch") or 0)
    except Exception:
        _ep_cur = _ep_prev = 0
    _same_lease = bool(os.getenv("RESUME_LEASE_EPOCH_GUARD_V1", "1") != "0" and _ep_cur and _ep_prev and _ep_cur == _ep_prev)
    _cur_meta = _inprog_ticket_lease_meta(tid) if tid else None
    _ticket_cur_tok = str((_cur_meta or {}).get("token") or "").strip()
    _prev_v = pd.get("verify") if isinstance(pd.get("verify"), dict) else {}
    _verify_failed_cur_tok_retry = bool(
        flag_on("WORK_CORE_VERIFY_FAIL_RETRY_V1")
        and _prev_v.get("ok") is not True
        and _ticket_cur_tok
        and cur_tok
        and cur_tok == _ticket_cur_tok
    )
    if cur_tok and cur_tok in prior_tokens and not _same_lease and not _verify_failed_cur_tok_retry:
        res.update({"verdict": "HOLD", "hold": True, "reason": "stale_lease_token_reused"})
        return res
    # 2) verify 재개인데 새 lease_token 이 없으면 HOLD (이전 토큰이 비어 있던 영수증은 예외)
    if not cur_tok and prev_tok and phase == "verify":
        res.update({"verdict": "HOLD", "hold": True, "reason": "lease_token_required_for_resume"})
        return res
    # 261229 CONTRACT2: 인계된 새 주인(현재 작업권 제시)만 마지막 검증 단계부터 재개한다.
    _ho = {}
    if flag_on(HANDOVER_RESUME_FLAG):
        _ho = _handover_resume_info(tid, pd, cur_tok, lease_token)
        if not (_ho.get("handed_over") and _ho.get("owner_verified")):
            _ho = {}
    # 3) 이미 verify 통과로 커밋된 같은 입력 → 중복 실행 차단(단, 인계된 새 주인은 verify 단계부터 재개)
    if prev_step == "verify" and prev_verify_ok and same_rev:
        if _ho.get("has_verify_ok"):
            res.update({"verdict": "RESUME_OK", "reason": "handover_resume_from_verify",
                        "resume_from": "verify", "next_step": "verify",
                        "skip_steps": ["prep", "exec"], "handover": _ho})
            return res
        res.update({"verdict": "HOLD", "hold": True, "reason": "duplicate_committed_step"})
        return res
    # 4) 입력이 바뀌면 새 작업으로 처음부터
    if not same_rev:
        res.update({"verdict": "FRESH", "reason": "input_changed_after_commit", "input_changed": True})
        return res
    # Reuse only a proven step; legacy partial effects require readback, not an automatic re-execution.
    if phase == "verify":
        res.update({"verdict": "RESUME_OK", "reason": "reverify_unproven_commit",
                    "next_step": "verify", "skip_steps": []})
        if _ho.get("has_verify_ok"):
            res.update({"reason": "handover_resume_from_verify", "resume_from": "verify",
                        "skip_steps": ["prep", "exec"], "handover": _ho})
    elif (d10_resume_on() and prev_step == "intake"
          and pd.get("outcome") == "FAIL" and not pd.get("executor_called")
          and not pd.get("exec") and (pd.get("prep") or {}).get("ok") is True
          and _same_lease and cur_tok and cur_tok == prev_tok and prev_rev == cur_rev):
        # Retry a pure preparation via v11 (TTL, permission and artifact checks).
        old = pd["prep"]
        proof = (old.get("v11_prep") or {}).get("artifact_sha")
        if (_v11p_sha(proof) and not old.get("blocked") and not old.get("locked_paths")
                and not (old.get("recipe_prepass") or {}).get("matched")
                and not old.get("already_resolved") and not old.get("stale_basis")
                and not old.get("slot_saved") and old.get("artifact_ok") is True
                and old.get("has_output") is True and type(old.get("rc")) is int and old["rc"] == 0):
            res.update(verdict="RESUME_OK", reason="validated_prep_retry", skip_steps=[],
                       resume_from="prep", prep_proof=proof)
        else:
            res.update(verdict="HOLD", hold=True, reason="prep_proof_missing")
    elif prev_step == "intake" and not pd.get("exec") and not pd.get("prep"):
        res.update({"verdict": "FRESH", "reason": "prior_intake_only"})
    elif _ho.get("has_verify_ok"):
        # 인계된 새 주인 + 이전 영수증에 verify.ok=true → prep/exec 건너뛰고 verify 부터 이어 마감.
        res.update({"verdict": "RESUME_OK", "reason": "handover_resume_from_verify",
                    "resume_from": "verify", "next_step": "verify",
                    "skip_steps": ["prep", "exec"], "handover": _ho})
    elif _verify_failed_cur_tok_retry:
        # [261231 제안968] 직전 verify 실패 영수증 후 현재 티켓 lease_token 일치 재시도는 허용(새 prep/exec/verify 실행).
        res.update({"verdict": "RESUME_OK", "reason": "retry_after_verify_failed",
                    "next_step": "prep", "skip_steps": []})
    else:
        res.update({"verdict": "HOLD", "hold": True, "reason": "unproven_commit_verify_required",
                    "recovery_phase": "verify"})
    return res


def _resume_stamp_receipt(report):
    """영수증에 committed_step(마지막 커밋 단계) + input_rev 를 기록(없을 때)."""
    if not resume_step_enabled() or not isinstance(report, dict):
        return report
    try:
        steps = [s for s in RESUME_STEPS if report.get(s)]
        report["provisional_stage"] = steps[-1] if steps else "intake"
        report["committed_step"] = ("verify" if flag_on("WORK_CORE_RESUME_EVIDENCE_V1")
                                     and _resume_verified_commit_v1(report) else "intake")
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
            if rev.get("stable_input_rev"):
                report.setdefault("stable_input_rev", rev["stable_input_rev"])
                report.setdefault("files_sha256", rev["files_sha256"])
    except Exception:
        pass
    return report


# ══════════════════ 270101-P1-RESUME-CHECKPOINT: 단계별 마지막 검증 단계 체크포인트(기존 영수증 재사용 · 신규 DB 0) ══════════════════
#  - 기존 work_core_runs/run_*.json 영수증의 report["checkpoint"] 한 칸에 마지막 검증 단계를 남긴다.
#  - 실패·빈값·뒤로 가기면 이전 체크포인트를 그대로 둔다(작업팩 02: 실패 숨기기·빈값 덮기 방어).
#  - 재개 시 실제 파일 sha 를 먼저 보고, 이미 반영된 수정은 다시 덮어쓰지 않는다.
#  롤백: RESUME_CHECKPOINT_V1=0
RESUME_CHECKPOINT_FLAG = "RESUME_CHECKPOINT_V1"
RESUME_CHECKPOINT_STEPS = ("intake", "prep", "exec", "verify", "close")
RESUME_CHECKPOINT_LABELS = {"intake": "범위확정", "prep": "조사완료", "exec": "원인확정·수정완료",
                            "verify": "실검증완료", "close": "종료"}


def resume_checkpoint_on():
    return flag_on(RESUME_CHECKPOINT_FLAG)


def checkpoint_merge(prev, new):
    """이전 체크포인트(prev) + 새 체크포인트(new) → (merged, verdict).
    verdict: updated | kept_previous | blocked_empty | blocked_backward | blocked_failed"""
    if not isinstance(prev, dict) or not prev.get("stage"):
        prev = None
    if not isinstance(new, dict):
        return (prev, "blocked_empty")
    st = str(new.get("stage") or "").strip()
    lb = str(new.get("label") or "").strip()
    if st not in RESUME_CHECKPOINT_STEPS or not lb or not str(new.get("input_sha") or "").strip():
        return (prev, "blocked_empty")
    if new.get("failed") is True or new.get("ok") is False:
        return (prev, "blocked_failed")
    if prev:
        if RESUME_CHECKPOINT_STEPS.index(st) < RESUME_CHECKPOINT_STEPS.index(str(prev.get("stage"))):
            return (prev, "blocked_backward")
    out = dict(new)
    if prev and prev.get("stage") != st:
        out["previous_stage"] = prev.get("stage")
    out["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
    return (out, "updated")


def _checkpoint_artifact_sha(report):
    try:
        paths = list(report.get("input_paths") or [])
        if not paths:
            for c in ((report.get("verify") or {}).get("checks") or []):
                t = c.get("target")
                if t and t not in paths:
                    paths.append(t)
        for p in paths:
            if p and os.path.isfile(p):
                with open(p, "rb") as _fh:
                    return hashlib.sha256(_fh.read()).hexdigest()
    except Exception as _e:
        print(f"[work_core] checkpoint artifact sha failed: {type(_e).__name__}: {_e}", file=sys.stderr)
    return ""


def checkpoint_from_report(report):
    """영수증 report 에서 '검증된 마지막 단계' 하나를 뽑는다. 없으면 None."""
    if not isinstance(report, dict):
        return None
    v = report.get("verify") or {}
    c = report.get("close") or {}
    e = report.get("exec") or {}
    p = report.get("prep") or {}
    stage = None
    if isinstance(c, dict) and c.get("saved"):
        stage = "close"
    elif isinstance(v, dict) and v.get("ok") is True and not v.get("skipped"):
        stage = "verify"
    elif isinstance(e, dict) and not e.get("skipped") and e.get("slot_opened"):
        stage = "exec"
    elif isinstance(p, dict) and not p.get("skipped") and not p.get("hold") and p.get("ok") is not False:
        stage = "prep"
    elif report.get("intake"):
        stage = "intake"
    if not stage:
        return None
    return {"stage": stage, "label": RESUME_CHECKPOINT_LABELS[stage],
            "ticket": str(report.get("ticket") or ""),
            "input_sha": str(report.get("input_rev") or report.get("stable_input_rev") or ""),
            "artifact_sha": _checkpoint_artifact_sha(report),
            "worker": str(report.get("worker") or ""), "ok": True}


def checkpoint_stamp_receipt(report):
    """stage_close 에서 영수증에 checkpoint 한 칸을 남긴다(빈값·실패·뒤로 가기면 이전 것 유지)."""
    if not resume_checkpoint_on() or not isinstance(report, dict):
        return report
    try:
        new = checkpoint_from_report(report)
        prev = None
        for r in _resume_receipts_for_ticket(report.get("ticket") or ""):
            cp = (r.get("data") or {}).get("checkpoint")
            if isinstance(cp, dict) and cp.get("stage"):
                prev = cp
                break
        merged, verdict = checkpoint_merge(prev, new)
        report["checkpoint_verdict"] = verdict
        if merged:
            report["checkpoint"] = merged
    except Exception as exc:
        report["checkpoint_verdict"] = "error:" + type(exc).__name__
    return report


def checkpoint_resume_file_state(ticket, paths=None, receipts=None):
    """재개 시 실제 파일 상태 먼저 확인 — 체크포인트 artifact_sha 와 지금 파일 sha 비교."""
    out = {"found": False, "stage": "", "same": False, "block_duplicate_edit": False,
           "current_sha": "", "checkpoint_sha": ""}
    try:
        cp = None
        recs = receipts if receipts is not None else _resume_receipts_for_ticket(ticket)
        for r in (recs or []):
            c = (r.get("data") or {}).get("checkpoint")
            if isinstance(c, dict) and c.get("stage") in ("exec", "verify", "close"):
                cp = c
                break
        if not cp:
            return out
        out["found"] = True
        out["stage"] = cp.get("stage")
        out["checkpoint_sha"] = cp.get("artifact_sha") or ""
        cur = ""
        for p in (paths or []):
            if p and os.path.isfile(p):
                cur = hashlib.sha256(open(p, "rb").read()).hexdigest()
                break
        out["current_sha"] = cur
        out["same"] = bool(cur and out["checkpoint_sha"] and cur == out["checkpoint_sha"])
        out["block_duplicate_edit"] = out["same"] and out["stage"] in ("exec", "verify", "close")
    except Exception as exc:
        out["error"] = type(exc).__name__
    return out


def checkpoint_selftest():
    """합성 3건(작업팩 02): 정상 1건 통과 / 실패 1건 기존 유지 / 빈값 1건 차단 + 중단→재개 1건."""
    import tempfile
    ok = True
    prev = {"stage": "prep", "label": "조사완료", "input_sha": "a" * 8, "artifact_sha": "s1"}
    n1 = {"stage": "exec", "label": RESUME_CHECKPOINT_LABELS["exec"], "input_sha": "a" * 8,
          "artifact_sha": "s2", "ok": True}
    m1, v1 = checkpoint_merge(prev, n1)
    ok = ok and (v1 == "updated" and m1.get("stage") == "exec")
    m2, v2 = checkpoint_merge(m1, {"stage": "verify", "label": "실검증완료", "input_sha": "a" * 8, "failed": True})
    ok = ok and (v2 == "blocked_failed" and m2 == m1)
    m3, v3 = checkpoint_merge(m1, {"stage": "verify", "label": "", "input_sha": ""})
    ok = ok and (v3 == "blocked_empty" and m3 == m1)
    m4, v4 = checkpoint_merge(m1, {"stage": "intake", "label": "범위확정", "input_sha": "a" * 8})
    ok = ok and (v4 == "blocked_backward" and m4 == m1)
    with tempfile.TemporaryDirectory() as td:
        f = os.path.join(td, "target.txt")
        open(f, "w", encoding="utf-8").write("after edit\n")
        sha = hashlib.sha256(open(f, "rb").read()).hexdigest()
        recs = [{"name": "run_x.json", "path": "x", "data": {"ticket": "t-selftest", "checkpoint": {
            "stage": "exec", "label": RESUME_CHECKPOINT_LABELS["exec"], "artifact_sha": sha, "input_sha": "a" * 8}}}]
        rs = checkpoint_resume_file_state("t-selftest", [f], receipts=recs)
        ok = ok and (rs.get("found") and rs.get("same") and rs.get("block_duplicate_edit"))
        open(f, "w", encoding="utf-8").write("changed again\n")
        rs2 = checkpoint_resume_file_state("t-selftest", [f], receipts=recs)
        ok = ok and (rs2.get("found") and not rs2.get("same") and not rs2.get("block_duplicate_edit"))
    print("RESUME_CHECKPOINT_SELFTEST", "PASS" if ok else "FAIL",
          "normal=" + v1, "fail_kept=" + v2, "empty_blocked=" + v3, "backward_blocked=" + v4,
          "resume_same_blocks_dup=True", "rollback_env=RESUME_CHECKPOINT_V1=0")
    return 0 if ok else 1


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
    except Exception as e:
        print(f"[work_core] immunity_cases read failed: {e}", file=sys.stderr)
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


# ── [SPLIT 261229 READY_DIFF] wc_stage_signal 8함수 → 1줄 re-export (원문은 split_drafts_261229/wc_stage_signal.py) ──
from split_drafts_261229.wc_stage_signal import bind_core as _sp_bind; globals().update(_sp_bind(sys.modules[__name__]))  # 원복: 이 2줄 삭제 + 원본 정의 복원
# ── [END SPLIT wc_stage_signal] ──

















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
        except OSError as rb_e:
            print(f"[work_core] rollback write failed for {ep}: {rb_e}", file=sys.stderr)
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


def _nonempty_artifact_file(path):
    if not isinstance(path, str) or not path.strip():
        return False
    try:
        p = os.path.expanduser(path.strip())
        if flag_on("WORK_CORE_ARTIFACT_FILE_V1"):
            return os.path.isfile(p) and os.path.getsize(p) > 0
        # 261228 WORK_CORE_ARTIFACT_FILE_V1=0 롤백: 옛 판정(폴더도 통과) 그대로.
        return os.path.exists(p) and os.path.getsize(p) > 0
    except (OSError, ValueError):
        return False


def done_check_gate(rc, artifact_path):
    """WIRE 1 (DONE_CHECK_GATE_V1): verify_audit_gate.py 없음 → 15줄 내외 내부 흡수.
    rc 는 정확히 int 0 이고, artifact_path 는 비어 있지 않은 실재·비어있지 않은 파일이어야 한다(빈손 rc=0 차단)."""
    if not flag_on("DONE_CHECK_GATE_V1"):
        return {"tool": "done_check_gate", "enabled": False, "skipped": True, "ok": True, "reason": "DONE_CHECK_GATE_V1=0"}
    ap = str(artifact_path or "").strip()
    ap_exp = os.path.expanduser(ap) if ap else ""
    if flag_on("WORK_CORE_ARTIFACT_FILE_V1"):
        art_ok = _nonempty_artifact_file(ap_exp)
    else:
        try:  # 261228 WORK_CORE_ARTIFACT_FILE_V1=0 롤백: 옛 판정 그대로.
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
        j = _strict_json_obj(out.encode("utf-8", "replace")) if strict_json_result_on() else json.loads(out)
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


def _contract6_prior_failure_exit(ticket):
    """261228 CONTRACT6 ④: 이 티켓의 가장 최근 영수증에서 failure_exit(원인·다음조치·재개조건)를 꺼낸다.
    최신 영수증이 성공이면 전달할 실패 출구가 없으므로 None. 롤백: CONTRACT6_WIRE_V1=0."""
    tid = str(ticket or "").strip()
    if not tid or not os.path.isdir(WORK_CORE_RUNS_DIR):
        return None
    try:
        names = sorted((n for n in os.listdir(WORK_CORE_RUNS_DIR)
                        if n.startswith("run_") and n.endswith(".json")), reverse=True)[:80]
    except Exception:
        return None
    for n in names:
        try:
            with open(os.path.join(WORK_CORE_RUNS_DIR, n), encoding="utf-8", errors="ignore") as fh:
                d = json.load(fh)
        except Exception:
            continue
        if not isinstance(d, dict) or str(d.get("ticket") or "").strip() != tid:
            continue
        fe = d.get("failure_exit")
        if isinstance(fe, dict) and fe:
            out = dict(fe)
            out["from_receipt"] = n
            return out
        return None  # 최신 영수증이 성공·실패출구 없음
    return None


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


def choose_worker(requires_heavy_audit=False, codex_available=False, today_iso="", worker_loads=None, active_kernels=0, max_session_kernels=None):
    day = today_iso or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
    if neon_r3_enabled("NEON_R3_SCHED"):
        cap_k = int(max_session_kernels if max_session_kernels is not None else os.getenv("NEON_MAX_SESSION_KERNELS", "4"))
        if int(active_kernels or 0) >= cap_k:
            return "DEFER_KERNEL_CAP"
        if worker_loads:
            ranked = sorted(worker_loads.items(), key=lambda kv: (int(kv[1]), kv[0]))
            if ranked:
                return ranked[0][0]
    if requires_heavy_audit and codex_available and day <= CODEX_EXPIRY_DATE:
        return "codex_audit"
    return "free_worker_primary"


def run_cmd(cmd, timeout=35, env=None):
    _guard = _dry_run_guard(cmd)
    if _guard:
        print("[DRY-RUN BLOCKED] %s · %s" % (_guard, " ".join(str(x) for x in (cmd if isinstance(cmd, (list, tuple)) else [cmd]))[:200]), file=sys.stderr)
        return "DRY_RUN_BLOCKED:" + _guard, "", 126
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, env=env)
        return (r.stdout or "").strip(), (r.stderr or "").strip(), int(r.returncode)
    except Exception as e:
        return "", str(e), 1


# ══════════════════ 261228 GITLEAKS_FAST_V1: verify gitleaks '깨끗함(rc=0)' 내용해시 메모 (롤백 0) ══════════════════
#   같은 파일(같은 내용 sha256 · 같은 경로 · 같은 gitleaks 바이너리 · 같은 config env)이 이미 rc=0 으로 검사됐으면
#   gitleaks 를 다시 띄우지 않고 그 결과를 되살린다. 발견(rc!=0)·디렉터리·읽기 실패는 항상 새로 실행(캐시 안 함).
#   롤백: GITLEAKS_FAST_V1=0 → 예전처럼 매 verify 마다 gitleaks 실행.
_GITLEAKS_FAST_FLAG = "GITLEAKS_FAST_V1"
_GITLEAKS_CACHE_FILE = os.path.join(STATE, "work_core_gitleaks_clean_cache_v1.json")
_GITLEAKS_CACHE_MAX = 1500


# ── [SPLIT 261229 READY_DIFF] wc_gitleaks 6함수 → 1줄 re-export (원문은 split_drafts_261229/wc_gitleaks.py) ──
from split_drafts_261229.wc_gitleaks import bind_core as _sp_bind; globals().update(_sp_bind(sys.modules[__name__]))  # 원복: 이 2줄 삭제 + 원본 정의 복원
# ── [END SPLIT wc_gitleaks] ──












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
        os.path.join(HERMES, "local_rules", "조사지도", "조사지도_INDEX_로컬.md"),  # 261228 router5: 실제 로컬 조사지도 색인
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
        except Exception as e:
            print(f"[work_core] index read failed ({p}): {e}", file=sys.stderr)
    return hits


# ══════════════════ 261229 RESEARCH_CORE_HOOK_V1: 조사코어 시작·끝 폐루프(경고 전용·차단 0·0원) ══════════════════
#  시작: 작업 준비(intake/prep) 때 기존 map_lookup.py 를 1회 호출해 유사 자산 Top 3를 첨부(research_core_top3).
#  끝  : stage_close 에서 완료 보고에 '연결한 진입점 근거'가 있으면 WIRED, 없으면 SPEC_ONLY 로 기록·경고(research_core).
#  롤백(1초): RESEARCH_CORE_HOOK_V1=0 → 두 훅 모두 비활성(기존 동작 그대로).
RESEARCH_CORE_HOOK_FLAG = "RESEARCH_CORE_HOOK_V1"
_RC_TOP3_CACHE = {}
_RC_ENTRY_KEYS = ("entry_point", "entrypoint", "entry_point_path", "entrypoint_path",
                  "wired_entry", "wired_to", "call_site", "call_sites",
                  "entry_refs", "entry_evidence", "entry", "wired")


# ── [SPLIT 261229 2차] wc_research_core 7함수 → 1줄 re-export (원문은 split_drafts_261229/wc_research_core.py) ──
from split_drafts_261229.wc_research_core import bind_core as _sp_bind; globals().update(_sp_bind(sys.modules[__name__]))  # 원복: 이 2줄 삭제 + 원본 정의 복원
# ── [END SPLIT wc_research_core] ──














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
    "watch": "/watch.html", "health": "/health.html", "growth": "/growth.html",
    "brief": "/brief", "collab": "/collab.html", "invest_library": "/invest_library.html",
}
UI_ROUTE_DIR_MAP = (
    ("invest_library_src", "/invest_library.html"),
    ("invest_src", "/invest"),
    ("study_src", "/study"),
    ("music_src", "/music"),
    ("shift_src", "/shift"),
)


# ── [SPLIT 261229 READY_DIFF] wc_ui_gate 7함수 → 1줄 re-export (원문은 split_drafts_261229/wc_ui_gate.py) ──
from split_drafts_261229.wc_ui_gate import bind_core as _sp_bind; globals().update(_sp_bind(sys.modules[__name__]))  # 원복: 이 2줄 삭제 + 원본 정의 복원
# ── [END SPLIT wc_ui_gate] ──


# ══════════════════ 261228 VERIFY_ROUTE_FIX: 검증 오탐 2곳 최소 델타 ══════════════════
#  ① 콤마 경로 목록(…/a.py,…/b.py)·없는 파일(.md/.py 등)을 서빙 URL 라우트로 오인해
#     ui_dynamic_gate 404 로 실패하던 분기 → _ui_verify_route_target() 이 True 인 것만 라우트.
#  ② ui_dynamic_gate 의 Page.goto 일시 타임아웃(부하)은 1회만 다시 시도(타임아웃 상향) + 안내(hint).
#  롤백: WORK_CORE_VERIFY_ROUTE_FIX_V1=0 (①) · WORK_CORE_UI_GOTO_RETRY_V1=0 (②)
_UI_VERIFY_ROUTE_EXTS = (".html", ".htm")
_UI_VERIFY_ROUTE_BLOCKED_HEAD = ("tmp", "var", "home", "mnt", "etc", "usr", "opt", "proc", "dev", "run")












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

# ══════════════════ 261230 ARCH-R1: work_core.py 1차 핵심 분해 위임 (단방향 DAG · 순환참조 0) ══════════════════
#  - zr_modules/wc_receipt_audit.py  (영수증·경계추적·AE3·스킬계측·in-toto·결과분류·리스검사 791줄 분리)
#  - zr_modules/wc_router5_intake.py (5단 라우터코어: 조사·스킬·스크립트·LLM프록시·검증계획·원장 987줄 분리)
#  롤백: WORK_CORE_MODULAR_V1=0 설정 시 진단 플래그로 표시(기존 공개 심볼 100% 재노출).
from zr_modules import wc_receipt_audit as _wc_receipt_audit
from zr_modules.wc_receipt_audit import (  # noqa: F401
    boundary_trace3_on, extract_lease_epoch, _sha256_file, _sha256_targets_bundle,
    stamp_boundary_trace3, AE_RECEIPT_3FIELDS_FLAG, _AE3_OUTPUT_KEYS, _AE3_TRUNC_MARKERS,
    _AE3_UI_EXTS, ae_receipt3_on, _ae3_collect_ui_targets, ae3_ui_covered,
    ae3_transport_ok, ae3_token_missing_reason, stamp_ae_receipt3, SKILL_REAL_USE_FLAG,
    _SKILL_REAL_USE_METER_PATH, skill_real_use_meter_on, _load_skill_real_use_meter, _skill_real_use_ledger_skills,
    _skill_real_use_rc, stamp_skill_real_use, WASTE_LOOP_FLAG, _WASTE_KIND_MAX,
    _WASTE_WHAT_MAX, _WASTE_SAVED_MAX, waste_loop_on, _waste_s,
    _waste_normalize, _waste_from_cli, stamp_waste_found, IN_TOTO_AUDIT_SCRIPT,
    _IN_TOTO_SHA_RE, in_toto_wire_on, _load_in_toto_audit, _in_toto_cmd_line,
    _in_toto_output_digest, stamp_in_toto_receipt, refinalize_receipt_chain, classify_outcome,
    check_active_lease, detect_locked_paths, stamp_receipt7, receipt_fields7_on,
    RECEIPT_FIELDS7_FLAG,
)
from zr_modules import wc_router5_intake as _wc_router5_intake
from zr_modules.wc_router5_intake import (  # noqa: F401
    ROUTER5_MASTER_FLAG, ROUTER5_RESEARCH_FLAG, ROUTER5_VERIFY_FLAG, ROUTER5_PATH,
    ROUTER5_SAFE_SCRIPTS_BASE, ROUTER5_SAFE_SCRIPTS, ROUTER5_SYNC_FLAG, router5_safe_scripts,
    ROUTER5_LEDGER_PATH_DEFAULT, ROUTER5_VERIFY_CATEGORIES, _UI_EXTS, _DB_SQL_EXTS,
    _DOC_EXTS, _CONFIG_EXTS, _ROUTED_CHECKS, router5_on,
    _router5_max_age_h, _router5_remote_path, _router5_norm_paths, _router5_target_hashes,
    _router5_run_bounded, _router5_load_module, _router5_advice_lookup, _router5_research_fts_lookup,
    _router5_receipt_files, _router5_collect_target_hashes, _router5_receipt_target_hashes, _router5_receipt_paths,
    _router5_receipt_success, _router5_stale_advice_summary, _router5_receipt_memo, _router5_receipt_summary,
    _ROUTER5_RCPT_MEMO, router5_research, router5_skill_stage, router5_script_stage,
    router5_llm_proxy_stage, _router5_classify_target, router5_verify_plan, _router5_db_check,
    _router5_config_doc_check, _router5_other_check, _router5_db_scan_summary, router5_intake,
    router5_ledger_write, ROUTER5_TICKET_TEXT_FLAG, router5_match_query,
)

def _bind_extracted_work_core_modules():
    _wc_receipt_audit.bind_runtime(
        HOME=HOME,
        SCRIPTS=SCRIPTS,
        flag_on=flag_on,
        coverage_v1_on=coverage_v1_on,
        compute_input_rev=compute_input_rev,
        _iter_inprog_tickets=_iter_inprog_tickets,
        _ticket_id_matches=_ticket_id_matches,
        # 261230 MERGE(current 93670b19 유지): split_drafts_261229 주입 헬퍼 3종도 추출모듈로 단방향 주입
        _ui_route_for_target=globals().get("_ui_route_for_target"),
        _stage_signal_worker=globals().get("_stage_signal_worker"),
        _stage_signal_norm_worker=globals().get("_stage_signal_norm_worker"),
    )
    _wc_router5_intake.bind_runtime(
        HERMES=HERMES,
        SCRIPTS=SCRIPTS,
        STATE=STATE,
        WORK_CORE_RUNS_DIR=WORK_CORE_RUNS_DIR,
        flag_on=flag_on,
        dry_run_on=dry_run_on,
        strict_json_result_on=strict_json_result_on,
        is_rc_zero=is_rc_zero,
        _strict_json_obj=_strict_json_obj,
        run_cmd=run_cmd,
        compute_input_rev=compute_input_rev,
        _resume_file_sha=_resume_file_sha,
        find_index_matches=find_index_matches,
        _find_ticket_text=globals().get("_find_ticket_text"),
    )

_bind_extracted_work_core_modules()


def _axis3_intake_ticket_context(ticket, paths=None, worker="", recent_lesson=None, timeout_s=0.5):
    """MK01: stage_intake 착수 시 axis3_resolver.build_ticket_context 로 현행 버전 교훈 최대 1건 연결.
    AXIS3_CORE_TRIO_V1=0 / AXIS3_HIVEMIND_V1=0 / ENV=0 또는 불일치·시간초과 시 None(기존 부가 요약·권한 불변)."""
    for _k in ("ENV", "AXIS3_CORE_TRIO_V1", "AXIS3_HIVEMIND_V1"):
        if os.environ.get(_k, "1").strip() == "0":
            return None
    tid = str(ticket or "").strip()
    if not tid:
        return None
    t0 = time.monotonic()
    try:
        ax3_dir = os.path.join(os.path.dirname(os.path.abspath(__file__)), "axis3_core_modules")
        if not os.path.isdir(ax3_dir):
            ax3_dir = os.path.join(SCRIPTS, "axis3_core_modules")
        if ax3_dir not in sys.path:
            sys.path.insert(0, ax3_dir)
        from axis3_schema import Axis3Record as _Ax3Rec
        from axis3_resolver import build_ticket_context as _ax3_build_ctx
        now_iso = time.strftime("%Y-%m-%dT%H:%M:%S+09:00", time.gmtime(time.time() + 9 * 3600))
        recs = []
        if isinstance(recent_lesson, str) and recent_lesson.strip():
            recs.append(_Ax3Rec(
                canonical_id=f"lesson:{tid}",
                revision=1,
                created_at=now_iso,
                valid_from=now_iso,
                lifecycle_state="now",
                memory_tier="semantic",
                causal_status="verified_causal",
                evidence_ref="lessons_work_core.md",
                scope="public",
                ticket_id=tid,
                summary=recent_lesson.strip()[:220],
            ))
        if time.monotonic() - t0 > timeout_s:
            return None
        scope = str(worker or "").strip() or "public"
        ctx = _ax3_build_ctx(recs, tid, [], now_iso, scope)
        if not isinstance(ctx, dict) or ctx.get("bypassed"):
            return None
        # 교훈 최대 1건 제한
        nv = list(ctx.get("now_verified") or [])[:1]
        pf = [] if nv else list(ctx.get("past_failures") or [])[:1]
        pr = [] if (nv or pf) else list(ctx.get("procedural_recipes") or [])[:1]
        return {
            "bypassed": False,
            "ticket_id": tid,
            "now_verified": nv,
            "past_failures": pf,
            "procedural_recipes": pr,
        }
    except Exception:
        return None


def _autoreuse(res, text, ticket, paths):
    if os.getenv("ENV", "1").strip() == "0" or os.getenv("WORK_CORE_AUTOREUSE_V1") == "0":
        return
    if not res.get("ok") or res.get("blocked") or res.get("hold"):
        return
    found = {}
    def lookup():
        try:
            from contextlib import suppress
            from wc_modules.s2_rootcause import scan_secrets
            words = {w.strip(".") for w in re.findall(r"[\w.-]+", text.lower(), re.ASCII)}
            targets = {os.path.basename(p).lower() for p in paths or []}
            stems = {n.split(".")[0] for n in targets | words if re.fullmatch(r"[a-z0-9]+(?:_[a-z0-9]+)+(?:\.py|\.json)?", n)}
            groups = [] if targets or stems else [set(_reuse_query_tokens(w)) for w in text.split()]
            tokens = set().union(*groups)
            prefixes = tuple(k+"_" for k in stems)
            def matches(n):
                stem = os.path.splitext(n)[0]
                parts = set(stem.split("_"))
                return (n in targets or n in words or stem in stems or stem.startswith(prefixes)
                        or (len(parts) > 1 and parts <= tokens and not any(parts <= g for g in groups)))
            modules = {"wc_modules/"+n for n in os.listdir(os.path.join(SCRIPTS, "wc_modules"))
                       if n.endswith(".py") and matches(n.lower()) and not scan_secrets(n)}
            if modules: found["modules"] = sorted(modules)
            with suppress(Exception):
                with open(os.path.join(STATE, "n100_asset_registry.json"), encoding="utf8") as f:
                    reg = json.load(f)
                rows = reg["entries"] if reg["schema"] == "n100_asset_registry.v1" else []
                names = {r["name"] for r in rows if isinstance(r, dict)
                         and r.get("tag") in ("LIVE_ON", "ACTIVE_RECENT")
                         and re.fullmatch(r"[\w-]+\.(py|json)", r.get("name") or "")
                         and matches(r["name"].lower()) and not scan_secrets(r["name"])}
                if names: found["assets"] = sorted(names)
            files = {n.split("/")[-1] for n in modules.union(found.get("assets", []))}
            files.update(n for n in targets | words if re.fullmatch(r"[a-z0-9_-]+\.py", n) and not scan_secrets(n))
            with suppress(Exception):
                with open(os.path.join(HERMES, "docs", "DECISIONS_LATEST.md"), encoding="utf8") as f:
                    hits = [s.strip() for s in f if s.startswith("- ")
                            and files.intersection(re.findall(r"[\w.-]+\.(?:py|json)(?![\w.-])", s, re.ASCII)) and not scan_secrets(s)]
                if hits: found["decisions"] = hits
            from kg_store import kg_1hop_brief
            nodes = ["file:"+n for n in sorted(files)]
            if ticket: nodes.insert(0, "ticket:"+ticket.removeprefix("ticket:"))
            for node in nodes:
                if time.monotonic() >= deadline or os.getenv("ENV") == "0": break
                brief = kg_1hop_brief(os.getenv("HERMES_KG_DB", os.path.join(HERMES, "data", "kg.db")), node)
                if brief and brief != "kg_status=miss" and not scan_secrets(brief):
                    found["kg"] = {**found.get("kg", {}), node: brief}
        except Exception as _e:
            found["error"] = f"{type(_e).__name__}: {_e}"
    try:
        import threading
        deadline = time.monotonic() + 2.0
        task = threading.Thread(target=lookup, daemon=True)
        task.start()
        task.join(max(0, deadline - time.monotonic()))
        if found and os.getenv("ENV", "1").strip() != "0":
            res["autoreuse"] = dict(mode="observe_only", **found)
    except Exception as _e:
        print(f"[work_core] autoreuse failed: {type(_e).__name__}: {_e}", file=sys.stderr)

def stage_intake(query, ticket="", worker="", paths=None, lease_token="", *, artifact_path=""):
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
    q_match = router5_match_query(ticket, q_text) if ticket else q_text  # 261229 ROUTER5_TICKET_TEXT_V1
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
        "index_matches": find_index_matches(q_match, limit=5),
        "active_lease_owner": lease_owner,
    }
    if enforce_ro_on():  # 261231 WORK_CORE_ENFORCE_RO_V1(기본 OFF): 라우터 plan 신호를 문맥에 보관
        _ro_ip = _load_skill_router_plan(q_text)
        if isinstance(_ro_ip, dict):
            set_ro_plan(_ro_ip)
            res["enforce_ro_plan"] = _ro_plan_summary(_ro_ip)
    if research_core_hook_on():
        try:  # 261229 RESEARCH_CORE_HOOK_V1(시작): 기존 map_lookup.py 1회 호출 → 유사 자산 Top 3 첨부(경고 전용·차단 0)
            res["research_core_top3"] = research_core_top3(q_match, ticket=ticket)
        except Exception:
            res["research_core_top3"] = None
    # 270101 WORK_CORE_REUSE_CHECK_V1: 새 스크립트·크론·주문서 생성 의도면 기존 부품 후보 TOP 5 안내(기본 observe_only).
    if reuse_check_on():
        reuse_gate_apply(res, q_text, stage="intake")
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
    # 261228 WORK_CORE_ROUTER5_V1: 5단 얇은 라우터코어 — 조사→스킬→스크립트→LLM프록시→검증 경로 계측(롤백 0).
    if router5_on():
        _r5 = router5_intake(query=q_match, ticket=ticket or "", paths=paths,
                             index_matches=res.get("index_matches") or [])
        res["router5"] = _r5
        res["skip_research"] = bool(_r5.get("skip_research"))
        res["reused_advice"] = _r5.get("reused_advice")
        res["zero_token"] = bool(_r5.get("zero_token"))
        router5_ledger_write(_r5, ticket=ticket or "", worker=worker or lease_owner or "")
    res["recent_lesson"] = recent_failure_lesson(ticket, paths)
    _ax3_ctx = _axis3_intake_ticket_context(ticket, paths, worker=worker or lease_owner or "", recent_lesson=res["recent_lesson"])
    if _ax3_ctx is not None:
        res["axis3_ticket_context"] = _ax3_ctx
    # 261228 CONTRACT6 ④: 이전 세션 실패 출구(원인·다음 조치·재개 조건)를 intake 응답으로 자동 전달(롤백 CONTRACT6_WIRE_V1=0).
    if flag_on("CONTRACT6_WIRE_V1") and flag_on("CONTRACT6_FAILURE_EXIT_V1") and str(ticket or "").strip():
        try:
            res["prior_failure_exit"] = _contract6_prior_failure_exit(ticket)
        except Exception:
            res["prior_failure_exit"] = None
    _wc3_intake = _wc3_hook("intake", query=q_text, ticket=ticket or "", worker=worker or lease_owner or "", paths=paths)
    res["wc3"] = _wc3_intake
    # 261229 고립부품2 연결(lease_epoch_fence): 재선점으로 세대가 올라간 뒤 옛 일꾼(구 lease_epoch)의 덮어쓰기 차단(롤백 WC3_LEASE_FENCE_WIRE_V1=0).
    if flag_on("WC3_LEASE_FENCE_WIRE_V1") and isinstance(_wc3_intake, dict) and _wc3_intake.get("stale_generation"):
        res["ok"] = False
        res["blocked"] = True
        res["reason"] = "lease_epoch_stale"
    # 261229-594: 워커 회차 시작 — 자기 dispatch 파일에서 새 배정 줄을 커서부터 읽는다(롤백 ASSIGN_DISPATCH_FILE_V1=0)
    try:
        _dsp_w = (worker or lease_owner or os.environ.get("WORK_CORE_WORKER", "") or "").strip()
        if _dsp_w:
            from zr_modules import dispatch_file as _df_dsp
            res["dispatch_new"] = _df_dsp.read_new(_dsp_w)
    except Exception:
        pass
    # 270101 WORK_CORE_5WHY_GATE_V1: 5Why 입구 3칸 정적 게이트(모듈 위임·관찰 기본·롤백 0)
    if flag_on("WORK_CORE_5WHY_GATE_V1") and str(os.getenv("ENV", "1")).strip() != "0":
        try:
            from wc_modules import s2_rootcause as _wc5
            _w5 = _wc5.intake_check(ticket=ticket or "", text=q_text, paths=paths,
                                    ticket_text=_find_ticket_text(ticket or ""))
            res["why5_gate"] = _w5
            if _w5.get("blocked") and res.get("ok", True):
                res["ok"] = False
                res["blocked"] = True
                res["reason"] = "why5_gate_blocked:" + ",".join(_w5.get("violations") or [])
        except Exception:
            pass
    # 270102-181: 증거 파일 누락 사전 안내(기본 warn)·차단(block) — 기존 종료 검사 재사용, 예외 안전.
    absorb_mode = os.getenv("WORK_CORE_CONTENT_ABSORB_INTAKE", "warn").strip().lower()
    if absorb_mode in ("warn", "block") and res.get("ok") and not (res.get("hold") or res.get("blocked")):
        try:
            from zr_modules import work_core_3stage_v1 as wc3

            if wc3.enabled("verify"):
                title, _, _ = wc3._ticket_meta(ticket)
                absorb = wc3.check_content_absorb(ticket=ticket, title=title,
                                                  query="" if title else q_text, artifact=artifact_path)
                if absorb.get("applies"):
                    res["content_absorb"] = absorb
                    if (absorb_mode == "block" and title and not absorb["ok"]
                            and (res.get("resume") or {}).get("verdict") in (None, "FRESH")):
                        res.update(ok=False, blocked=True, reason=absorb["reason"])
                    elif not absorb["ok"]:
                        absorb["message"] = ("내용이 보존된 위치를 확인한 뒤 티켓·증거·산출물에 "
                                             "`content_absorb_checked: true`를 남기세요.")
        except Exception as _ab_e:
            print("[work_core] content_absorb intake skip: %s: %s" % (type(_ab_e).__name__, _ab_e), file=sys.stderr)
    _autoreuse(res, q_text, ticket, paths)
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
                        if flag_on("V02_PREP_FLOW"):
                            head = fh.read(3000)
                            if not _ticket_id_matches(ticket, fn, head):
                                continue
                            text = head + fh.read(27000)
                        else:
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
    except Exception as e:
        print(f"[work_core] model_slot_open scan failed: {e}", file=sys.stderr)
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


def run_recipe_prepass(ticket, goal, paths, read_only=False):
    """WIRE 3 (RECIPE_PREPASS_REAL_V1): 0토큰 레시피를 먼저 매칭·실행. rc=0(전부 ok)이면 슬롯 없이 종결 가능.
    270101 DAG1: read_only=True 이면 prep 안 숨은 쓰기 레시피 실행을 fail-closed 차단 유지."""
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
    if not all(isinstance(rid, str) and rid.strip() for rid in matched) or len(set(matched)) != len(matched):
        return {"enabled": True, "matched": matched, "rc": 1, "zero_token_done": False,
                "slot_needed": True, "result_status": "NEED_AI", "note": "invalid_match_contract_no_recipe_execution"}
    if read_only:
        # 270101 DAG1: 읽기/조사 병렬 단계에서는 prep 안 숨은 쓰기 레시피 실행을 무조건 차단 유지(fail-closed).
        return {"enabled": True, "matched": matched, "read_only_dag": True, "skipped": True, "rc": None,
                "zero_token_done": False, "slot_needed": True, "note": "prep_hidden_write_recipe_blocked",
                "summary": "0토큰 레시피 매칭 %d종 — DAG1 읽기 병렬 단계라 쓰기 가능 레시피 실행 차단" % len(matched)}
    if dry_run_on() and _dry_run_guard_on():
        # 85: dry-run 이면 매칭된 0토큰 레시피도 실행하지 않는다(하위 쓰기 차단).
        return {"enabled": True, "matched": matched, "dry_run": True, "skipped": True, "rc": None,
                "zero_token_done": False, "slot_needed": True, "note": "dry_run_recipe_prepass_blocked",
                "summary": "0토큰 레시피 매칭 %d종 — dry-run 이라 실행 차단" % len(matched)}
    if os.getenv("WORK_CORE_PREPASS_COVERAGE_V1", "1") == "0":
        return {"enabled": False, "skipped": True, "zero_token_done": False,
                "reason": "prepass_coverage_disabled_safe_stop"}
    dry = os.environ.get("WORK_CORE_PREP_DRY", "0").strip() == "1"
    try:
        res = eng.run_batch(matched, stage="worker_prework", context=ctx, record_stats=not dry)
    except Exception as e:
        return {"enabled": True, "matched": matched, "rc": 1, "result_status": "UNKNOWN",
                "zero_token_done": False, "slot_needed": False, "recovery_phase": "verify",
                "error": "run_failed:" + type(e).__name__}
    raw_rows = res.get("results") if isinstance(res, dict) else None
    if not isinstance(raw_rows, list):
        raw_rows = []
    rows = [{"recipe_id": r.get("recipe_id"), "status": r.get("status"), "valid": r.get("valid") is True}
            for r in raw_rows if isinstance(r, dict)]
    ok_cnt = sum(1 for r in rows if r.get("status") == "ok" and r.get("valid"))
    ids = [r.get("recipe_id") for r in rows]
    valid_ids = all(isinstance(rid, str) and rid.strip() for rid in matched + ids)
    coverage_ok = (valid_ids and len(raw_rows) == len(rows) == len(matched)
                   and len(set(matched)) == len(matched)
                   and len(set(ids)) == len(ids) and set(ids) == set(matched))
    typed_status_ok = all(isinstance(r.get("valid"), bool) and isinstance(r.get("status"), str)
                          for r in raw_rows if isinstance(r, dict))
    result_unknown = not coverage_ok or not typed_status_ok
    all_ok = bool(rows) and not result_unknown and ok_cnt == len(rows)
    rc = 0 if all_ok else 1
    try:
        slot_open = model_slot_open(ticket)
    except Exception:
        slot_open = None
    saved = bool(all_ok and slot_open is False)
    if all_ok:
        tail = "검증 후보 · " + ("모델 슬롯 미개방 → 절감 후보" if saved else ("모델 슬롯 이미 열림 → 절감 제외" if slot_open is True else "슬롯 상태 미확인 → 절감 제외"))
    elif result_unknown:
        tail = "실행 결과 미확인 · 기존 verify 경로로 확인 필요"
    else:
        tail = "모델 슬롯 필요"
    summary = "0토큰 레시피 매칭 %d종(%s) rc=%d · %s" % (
        len(rows), ", ".join("%s:%s" % (r.get("recipe_id"), r.get("status")) for r in rows), rc, tail)
    out = {"enabled": True, "matched": matched, "results": rows, "ok_count": ok_cnt, "total": len(rows),
           "rc": rc, "zero_token_done": all_ok, "slot_needed": not all_ok and not result_unknown,
           "coverage_ok": coverage_ok, "result_status": "UNKNOWN" if result_unknown else ("OK" if all_ok else "NEED_AI"),
           "recovery_phase": "verify" if result_unknown else None,
           "model_slot_open": slot_open, "slot_saved": saved, "summary": summary}
    # 261229 QUALITY_EXACT_COVERAGE_V1: 실제 실행 결과만 정확 1:1 코호트 계약에 넘겨 참고값으로 기록(기존 all_ok 판정 불변).
    if qec_on():
        try:
            out["quality_exact_coverage"] = qec_recipe_cohort(ticket, matched, raw_rows, paths)
        except Exception as _qec_e:
            out["quality_exact_coverage"] = {"enabled": True, "status": "HOLD", "reason": "adapter_error:" + type(_qec_e).__name__}
    return out


# ---------- WORK_CORE_DONE_CRITERIA_V1: prep 완료기준 선검사 (기준 SHA·안전 읽기 전용 검사, 0=롤백) ----------
_DC_FLAG = "WORK_CORE_DONE_CRITERIA_V1"
_DC_SHA_RE = re.compile(
    r"(?:기준[\s_]*sha(?:256)?|기준[\s_]*해시|base[_-]?sha(?:256)?|baseline[_-]?sha(?:256)?|sha256[_-]?before)"
    r"\s*[:：=]\s*[`\"']?(?:sha256:)?([0-9a-fA-F]{7,64})", re.I)


# ── [SPLIT 261229 READY_DIFF] wc_done_criteria 7함수 → 1줄 re-export (원문은 split_drafts_261229/wc_done_criteria.py) ──
from split_drafts_261229.wc_done_criteria import bind_core as _sp_bind; globals().update(_sp_bind(sys.modules[__name__]))  # 원복: 이 2줄 삭제 + 원본 정의 복원
# ── [END SPLIT wc_done_criteria] ──














# ══════════════════ 261228 WORK_CORE_PREP_COMMENT_V1: prep 완료 → 티켓 `## 무토큰 사전조사` 5줄 1회 자동 기록 ══════════════════
#   롤백: WORK_CORE_PREP_COMMENT_V1=0(또는 false/off/no) → 기록 0(기존 동작 그대로).
#   속도 1순위: 티켓 경로·중복은 queue.db(SQLite) 0.1초 조회, 역의존은 dependency_mesh.json 문자열 정규식만(파싱 없음).
#   기록은 queue_board.py comment 와 같은 규칙(섹션 아래 `- [ts] **who**:` 누적)·같은 보드락(flock)·원자적 os.replace.
PREP_COMMENT_FLAG = "WORK_CORE_PREP_COMMENT_V1"
PREP_COMMENT_SECTION = "## 무토큰 사전조사"
PREP_COMMENT_WHO = "work_core.prep"
_CORE_LOCK_MOD = None


# ── [SPLIT 261229 2차] wc_prep_comment 11함수 → 1줄 re-export (원문은 split_drafts_261229/wc_prep_comment.py) ──
from split_drafts_261229.wc_prep_comment import bind_core as _sp_bind; globals().update(_sp_bind(sys.modules[__name__]))  # 원복: 이 2줄 삭제 + 원본 정의 복원
# ── [END SPLIT wc_prep_comment] ──






















# ══════════════════ 261228 PREP_RECEIPT_GATE_V1: prep 3곳 자동 조회·도장 문지기 ══════════════════
#  ① 조사지도 목차 · ② 부품맵/5지도 사용 현황 · ③ 교훈·반례(kg.db hive_lessons)를
#  prep 단계에서 0토큰 읽기 전용으로 훑어 prep_receipt.sources_checked(found/missing) 도장을 남긴다.
#  - PREP_RECEIPT_GATE_V1=1(기본) · 0 → 스캔·도장 0 (1초 롤백, 기존 결과 그대로)
#  - PREP_RECEIPT_STRICT=0(기본 경고 모드) · 1 → 도장 없는 실행/마감을 PREP_RECEIPT_MISSING 으로 차단
PREP_RECEIPT_GATE_FLAG = "PREP_RECEIPT_GATE_V1"
PREP_RECEIPT_STRICT_FLAG = "PREP_RECEIPT_STRICT"
PREP_RECEIPT_VERSION = 1


# ── [SPLIT 261229 2차] wc_prep_receipt 11함수 → 1줄 re-export (원문은 split_drafts_261229/wc_prep_receipt.py) ──
from split_drafts_261229.wc_prep_receipt import bind_core as _sp_bind; globals().update(_sp_bind(sys.modules[__name__]))  # 원복: 이 2줄 삭제 + 원본 정의 복원
# ── [END SPLIT wc_prep_receipt] ──






















# ══════════════════ 261228 LIMIT_REDESIGN_3Q_V1: 상한·부하·한도 보류 시 재설계 3문장 문지기 ══════════════════
#  보류/막힘/대기(WAIT/HOLD/STOP/BLOCKED) 기록의 사유에 상한·부하·타임아웃·한도
#  (상한|부하|타임아웃|한도|limit|timeout|load|429)가 있는데 재설계 3문장 표식
#  (①·②·③ 모두 또는 원인·재설계·대체 모두)이 없으면 경고한다. 단순 보류·중단 금지.
#  - LIMIT_REDESIGN_3Q_V1=1(기본) · 0 → 판정 없음(1초 롤백, 기록 그대로)
#  - LIMIT_REDESIGN_3Q_STRICT=0(기본 경고 모드) · 1 → 3문장 없는 한계 보류 기록을 차단(LIMIT_REDESIGN_3Q_MISSING)
LIMIT_REDESIGN_3Q_FLAG = "LIMIT_REDESIGN_3Q_V1"
LIMIT_REDESIGN_3Q_STRICT_FLAG = "LIMIT_REDESIGN_3Q_STRICT"
LIMIT_REDESIGN_3Q_VERSION = 1
LIMIT_REDESIGN_3Q_STATUS_TOKENS = ("WAIT", "HOLD", "STOP", "BLOCKED")
LIMIT_REDESIGN_3Q_KEYWORD_RE = re.compile(
    r"상한|부하|타임아웃|한도|429|(?<![A-Za-z])(?:limit|timeout|load)(?![A-Za-z])", re.IGNORECASE)
LIMIT_REDESIGN_3Q_CIRCLED = ("①", "②", "③")
LIMIT_REDESIGN_3Q_WORDS = ("원인", "재설계", "대체")
LIMIT_REDESIGN_3Q_HINT = ("상한·부하·타임아웃·한도로 멈추기 전에 3문장을 사유에 적으세요: "
                          "① 왜 이 제한이 걸렸나 ② 구조를 바꾸면 제한 자체를 없앨 수 있나 ③ 더 싸고 정확한 검증 길은?")


# ── [SPLIT 261229 READY_DIFF] wc_limit3q 5함수 → 1줄 re-export (원문은 split_drafts_261229/wc_limit3q.py) ──
from split_drafts_261229.wc_limit3q import bind_core as _sp_bind; globals().update(_sp_bind(sys.modules[__name__]))  # 원복: 이 2줄 삭제 + 원본 정의 복원
# ── [END SPLIT wc_limit3q] ──










# ══════════════════ 261230 PREP_WARM_AFTER_CLAIM_V1: prep 동기 45초 대기를 선점 직후 백그라운드로(비차단) ══════════════════
#  병목 1위 실측: stage_prep 의 free_preflight 동기 대기(timeout=45초, prep p95 26초·최대 55초)가 intake 뒤에 붙어 lookup p95 34초.
#  run 시작(선점 직후·intake 앞)에 stage_prep 과 똑같은 인자로 free_preflight 를 백그라운드 스레드에서 미리 1회 돌리고(락 0),
#  끝나면 기존 v11 prep 영수증(prep_callsite, TTL 5분)에 저장한다 → stage_prep 는 캐시 히트면 서브프로세스 생략(기존 로직).
#  stage_prep 이 먼저 도착하면 warm 결과를 남은 시간(최대 45초 - 경과)만큼만 기다려 그대로 쓴다. 실패·불일치면 종전처럼 동기 실행.
#  새 파일·새 DB·새 락 0 · 기존 prep/preflight 캐시 그대로 재사용. 롤백(1초): PREP_WARM_AFTER_CLAIM_V1=0 → warm 0, 종전 그대로.
PREP_WARM_FLAG = "PREP_WARM_AFTER_CLAIM_V1"
_PREP_WARM = {"key": None, "thread": None, "started": 0.0, "done": False, "out": "", "err": "", "rc": None}


def prep_warm_on():
    return flag_on(PREP_WARM_FLAG)


def _prep_warm_key(goal, ticket, paths, no_llm):
    return (str(goal or ""), str(ticket or ""), tuple(str(x) for x in (paths or [])), bool(no_llm))


def _prep_warm_argv(goal, ticket, paths, no_llm):
    """stage_prep 과 똑같은 free_preflight 명령줄(같은 캐시 키가 되도록 인자 순서·--no-llm 조건 동일)."""
    cmd = [sys.executable, PREFLIGHT]
    if goal:
        cmd += ["--goal", goal]
    if ticket:
        cmd += ["--ticket", ticket]
    if paths:
        cmd += ["--paths"] + list(paths)
    use_llm = os.getenv("WORK_CORE_PREFLIGHT_LLM", "0").strip().lower() in ("1", "true", "on", "yes")
    if no_llm or not use_llm:
        cmd += ["--no-llm"]
    return cmd


def _prep_warm_worker(goal, ticket, paths, no_llm, _gen=None):
    """warm 스레드 본체: free_preflight 1회(비차단·락 0) → 성공하면 기존 v11 prep 영수증에 저장(캐시 채움)."""
    _out, _err, _rc = "", "", None
    try:
        if not prep_warm_on() or dry_run_on() or not os.path.exists(PREFLIGHT):
            return None
        r = subprocess.run(_prep_warm_argv(goal, ticket, paths, no_llm), capture_output=True, text=True, timeout=45)
        _out, _err, _rc = (r.stdout or "").strip(), (r.stderr or "").strip(), int(r.returncode)
    except subprocess.TimeoutExpired as _we:
        _out, _err, _rc = "", "PREFLIGHT_TIMEOUT", 124 if flag_on("V02_PREP_FLOW") else 1
    except Exception as _we:
        _out, _err, _rc = "", str(_we), 1
    if _gen is not None and _PREP_WARM.get("gen") != _gen:
        return None  # 취소된 warm(준비 재개 경로) — 결과 저장·반영 0
    if flag_on("V02_PREP_FLOW"):
        import threading
        if _PREP_WARM.get("thread") is not threading.current_thread():
            return None
    _PREP_WARM.update({"out": _out, "err": _err, "rc": _rc, "done": True})
    try:
        if is_rc_zero(_rc) and (_out or "").strip() and v11_prep_on():
            v11_prep_store(goal, ticket, paths, no_llm, _out, _rc)
    except Exception:
        pass
    return _out, _err, _rc


def prep_warm_cancel():
    """진행 중인 prep warm 결과를 폐기한다 — 준비 재개(RESUME_OK) 경로에서 경쟁 저장·오염을 막는다."""
    try:
        _PREP_WARM.update({"gen": int(_PREP_WARM.get("gen") or 0) + 1, "key": None, "done": False,
                           "out": "", "err": "", "rc": None})
    except Exception:
        pass


def prep_warm_start(goal, ticket, paths, no_llm=False, *, full_miss=False):
    """선점 직후 1회: free_preflight 를 백그라운드 스레드로 미리 돌린다. 캐시·warm 이 이미 있으면 아무것도 안 한다.
    full_miss=True: 호출부가 이미 v11 전체 키 조회를 마쳤다 → 옛 callsite 재조회(디스크 순회)를 생략."""
    try:
        if not prep_warm_on() or dry_run_on() or not os.path.exists(PREFLIGHT):
            return None
        if detect_secret_inputs(goal, ticket, " ".join(paths or [])):
            return None
        _key = _prep_warm_key(goal, ticket, paths, no_llm)
        _th = _PREP_WARM.get("thread")
        if _th is not None and getattr(_th, "is_alive", lambda: False)() and _PREP_WARM.get("key") == _key:
            return _key
        try:
            if not full_miss and prep_callsite_lookup(goal, ticket, paths, no_llm=no_llm).get("reused"):
                return None  # 이미 5분 내 prep 영수증 있음 — 서브프로세스 생략(기존 캐시)
        except Exception:
            pass
        import threading as _thr
        _gen = int(_PREP_WARM.get("gen") or 0) + 1
        _PREP_WARM.update({"key": _key, "started": time.time(), "done": False, "out": "", "err": "", "rc": None, "gen": _gen})
        _t = _thr.Thread(target=_prep_warm_worker, args=(goal, ticket, paths, no_llm, _gen), name="prep_warm", daemon=True)
        _PREP_WARM["thread"] = _t
        _t.start()
        return _key
    except Exception:
        return None


def prep_warm_take(goal, ticket, paths, no_llm=False):
    """stage_prep 이 warm 결과를 받는다. 아직 돌면 남은 시간(최대 45초 - 경과)만 기다린다.
    성공이면 (out, err, rc), 아니면 None(→ 종전처럼 동기 run_cmd)."""
    try:
        if not prep_warm_on():
            return None
        if _PREP_WARM.get("key") != _prep_warm_key(goal, ticket, paths, no_llm):
            return None
        _th = _PREP_WARM.get("thread")
        _once = flag_on("V02_PREP_FLOW")
        if _th is not None and _th.is_alive() and not (_once and _PREP_WARM.get("done")):
            _left = max(0.0, 45.0 - (time.time() - float(_PREP_WARM.get("started") or time.time())))
            _th.join(_left)
        if _th is not None and _th.is_alive():
            if _once and not _PREP_WARM.get("done"):
                return "", "PREFLIGHT_TIMEOUT", 124
            if not _once:
                return None
        if not _PREP_WARM.get("done"):
            return None
        _rc = _PREP_WARM.get("rc")
        _out = _PREP_WARM.get("out") or ""
        if _once and _th is not _PREP_WARM.get("thread"):
            return "", "PREFLIGHT_SUPERSEDED", 124
        if _once and type(_rc) is int and _rc in (4, 124):
            return _out, (_PREP_WARM.get("err") or ""), _rc
        if is_rc_zero(_rc) and _out.strip():
            return _out, (_PREP_WARM.get("err") or ""), _rc
        return None
    except Exception:
        return None


def extract_minimal_canon_slices(task_type):
    import pathlib
    if os.getenv("ENV") == "0" or os.getenv("ID_CONTEXT_SLIM_V1","0") != "1":
        return None
    profiles = {
        "QUEUE_LIFECYCLE": (6144, [(3,"작업권"),(6,"개념적 생명주기"),(3,"상호 제약")]),
        "META_ROUTING": (8192, [(0,"2."),(8,"4단계"),(9,"전환 대상"),(10,"5대 근본"),(8,"배정 5대")]),
        "DATA_INTEGRITY": (6144, [(2,"결합 원칙"),(3,"상호 제약"),(5,"공통 원칙"),(3,"4대기둥")]),
        "UI_APP_CANARY": (4096, [(4,"#18")]),
        "DOC_OR_AUDIT": (4096, [(0,"4."),(1,"판정 기준 5가지")])}
    if task_type not in profiles:
        return {"mode":"[미확인]", "reason":"unknown_task_type"}
    budget, selected = profiles[task_type]
    docs = pathlib.Path(HERMES)/"docs"
    cache = getattr(extract_minimal_canon_slices,"_cache",{})
    extract_minimal_canon_slices._cache = cache
    chunks, omitted, sources = [], [], {}
    used = disk = 0
    for i, marker in [(0,"1."),(0,"3.")]+selected:
        if i not in sources:
            files = list((docs/"canon").glob(f"{i:02d}_*.md")) if i else [docs/"TEAM_GUIDE.md"]
            if len(files)!=1:
                raise ValueError("ambiguous_canon")
            path = files[0]
            st = path.stat()
            stamp = (path, st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns)
            if cache.get(i, (None,))[0] != stamp:
                raw = path.read_bytes()
                disk += len(raw)
                sections = re.split(r"(?m)(?=^#{1,3} )",raw.decode("utf-8"))
                cache[i]=(stamp, sections)
            sources[i]=(path.name,cache[i][1])
        name, sections = sources[i]
        matches = [s for s in sections if s and marker in s.splitlines()[0]]
        if not matches or used+len(matches[0].encode())>budget:
            if i==0 and marker in ("1.","3."):
                raise ValueError("pinned_guide_missing")
            omitted.append([name,marker])
            continue
        data=matches[0].encode()
        chunks.append({"source":name,"sha256_12":hashlib.sha256(data).hexdigest()[:12],"text":matches[0]})
        used+=len(data)
    return {"task_type":task_type,"slices":chunks,"truncated_sections":omitted,
            "text_bytes":used,"source_bytes":disk,"budget":budget}


def _dag_stage1_on():
    return str(os.environ.get("WORK_CORE_DAG_STAGE1_V1", "1")).strip().lower() not in ("0", "false", "off", "no", "")


def _dag_stage1_parallel_read(query, goal, ticket, paths, intake_paths=None, lease_token="", no_llm=False, artifact_path=""):
    """270101 DAG1: 읽기/조사 전용 stage_intake + read_only stage_prep 병렬 실행 및 compute_input_rev(:1495) 리비전 재검증.
    입력 파일이 중간에 바뀌면(rev_before != rev_after) 병렬 결과를 폐기하고 순차 재실행한다(fail-closed).
    롤백: WORK_CORE_DAG_STAGE1_V1=0"""
    from concurrent.futures import ThreadPoolExecutor
    eff_paths = list(intake_paths or paths or [])
    rev_before = compute_input_rev(ticket, eff_paths)
    with ThreadPoolExecutor(max_workers=2) as pool:
        f_in = pool.submit(stage_intake, query, ticket, paths=eff_paths, lease_token=lease_token,
                           artifact_path=artifact_path)
        f_pr = pool.submit(stage_prep, goal or query, ticket, paths, no_llm=no_llm, artifact_path=artifact_path, read_only_dag=True)
        in_res = f_in.result()
        pr_res = f_pr.result()
    rev_after = compute_input_rev(ticket, eff_paths)
    rev_match = (rev_before.get("input_rev") == rev_after.get("input_rev"))
    meta = {
        "enabled": True,
        "parallel": True,
        "rev_before": rev_before.get("input_rev"),
        "rev_after": rev_after.get("input_rev"),
        "rev_match": rev_match,
    }
    if not rev_match:
        meta["fallback_reason"] = "input_rev_drift_revalidated"
        in_res = stage_intake(query, ticket, paths=eff_paths, lease_token=lease_token,
                              artifact_path=artifact_path)
        pr_res = None
    return in_res, pr_res, meta


def stage_prep(goal, ticket, paths, no_llm=False, artifact_path="", read_only_dag=False):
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
    _trace = {}
    _t0 = time.monotonic()
    def _mark(label):
        nonlocal _t0
        end = time.monotonic()
        _trace[label] = round((end-_t0)*1000, 2)
        _t0 = end
    locked = detect_locked_paths(paths)
    done_criteria = evaluate_done_criteria(ticket, goal, paths)  # read-only checks before execution
    _mark("paths_criteria")
    prepass = run_recipe_prepass(ticket, goal, paths, read_only=read_only_dag)  # Existing authorized route
    _mark("recipes")
    if prepass.get("result_status") == "UNKNOWN":
        return {"stage": "prep", "ok": False, "reason": "prepass_result_unknown", "locked_paths": locked,
                "recipe_prepass": prepass, "done_criteria": done_criteria, "slot_needed": False,
                "slot_saved": False, "recovery_phase": "verify"}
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
    # 261228 KODEX3 V1.1 P0-1 V11_PREP_CONTRACT_V1: 같은 권위 키·산출물 SHA·TTL 이면 준비팩만 재사용(실행·검증은 기존 그대로).
    #   롤백: V11_PREP_CONTRACT_V1=0 → 판정·저장 0, 기존처럼 매번 free_preflight 실행.
    _v11p = None
    _v11p_reuse = False
    if v11_prep_on():
        try:
            _v11p = v11_prep_lookup(goal, ticket, paths, no_llm=no_llm)
            _v11p_reuse = bool(_v11p.get("decision") == "PREP_REUSE" and isinstance(_v11p.get("slot_pack"), str))
        except Exception as _v11e:
            _v11p = {"enabled": True, "flag": V11_PREP_FLAG, "decision": "HOLD_UNKNOWN_PROVENANCE",
                     "error": type(_v11e).__name__, "reused": False}
            _v11p_reuse = False
    if _v11p_reuse:
        out, err, rc = _v11p.get("slot_pack") or "", "", 0
    else:
        # [261229 슬롯1 · COMBO-A] 같은 티켓·같은 입력 5분 내 prep 영수증이 있으면 서브프로세스 생략
        # D10_PREP: v11 전체 키 조회를 이미 마쳤으면 lease·규칙 해시를 무시하는 옛 callsite 재조회를 생략한다(중복 디스크 순회 0).
        _cs = ({} if d10_prep_on() and _v11p is not None
               else prep_callsite_lookup(goal, ticket, paths, no_llm=no_llm))
        if _cs.get("reused") and isinstance(_cs.get("slot_pack"), str):
            out, err, rc = _cs.get("slot_pack") or "", "", 0
            _v11p = {"enabled": True, "flag": "WORK_CORE_PREP_CALLSITE_REUSE_V1",
                     "decision": "PREP_REUSE_CALLSITE", "reused": True, "age_s": _cs.get("age_s"),
                     "input_sha16": _cs.get("input_sha16", ""), "slot_pack": _cs.get("slot_pack")}
        else:
            # 261230 PREP_WARM_AFTER_CLAIM_V1: 선점 직후 백그라운드로 미리 돌린 준비 조회가 있으면 받는다(락 0).
            #   없거나 실패면 종전처럼 동기 실행. 롤백: PREP_WARM_AFTER_CLAIM_V1=0
            _mark("lookup")
            _wm = prep_warm_take(goal, ticket, paths, no_llm=no_llm) if prep_warm_on() else None
            _mark("warm_wait")
            if _wm is not None:
                out, err, rc = _wm
                _v11p = {"enabled": True, "flag": PREP_WARM_FLAG, "decision": "PREP_REUSE_WARM",
                         "reused": True, "slot_pack": out}
                if not is_rc_zero(rc):
                    _v11p.update(decision="WARM_FAILED", reused=False)
            else:
                if flag_on("WORK_CORE_PREP_BUSY_WAIT_V1") and isinstance(_v11p, dict) and _v11p.get("decision") == "WAIT_EXISTING_EVENT":
                    _mark("busy_wait")
                    return {"stage": "prep", "ok": False, "blocked": True, "hold": True, "rc": 4, "slot_needed": False,
                            "reason": "WAIT_EXISTING_EVENT", "v11_prep": _v11p, "recipe_prepass": prepass, "timing_ms": _trace}
                out, err, rc = run_cmd(cmd, timeout=45)
    # Fix #1 & #2: rc must be exact int 0 (not bool False), and recipe output/artifact must exist when artifact_path is expected
                _mark("subprocess")
    _mark("lookup_rest")
    if flag_on("V02_PREP_FLOW") and (rc in (4,124) or (rc == 1 and "timed out after" in err)):
        return {"stage":"prep", "ok":False, "blocked":True, "rc":rc, "slot_needed":False,
                "reason":"PREFLIGHT_HOLD", "recipe_prepass":prepass, "timing_ms":_trace}
    rc_ok = is_rc_zero(rc)
    has_output = bool((out or "").strip())
    artifact_ok = True
    if artifact_path:
        ap_exp = os.path.expanduser(artifact_path)
        artifact_ok = _nonempty_artifact_file(ap_exp)
    ok = rc_ok and has_output and artifact_ok
    # 261228 PREP_RECEIPT_GATE_V1: prep 단계에서 3곳 자동 조회 도장 생성(기본 ON · 0=롤백).
    _pr_stamp = None
    if prep_receipt_gate_on():
        try:
            _pr_stamp = prep_receipt_scan()
        except Exception as _pr_exc:
            _pr_stamp = {"enabled": True, "sources_checked": {}, "stamp": "missing",
                         "error": type(_pr_exc).__name__}
    if v11_prep_on() and not _v11p_reuse and (_v11p or {}).get("decision") != "PREP_REUSE_CALLSITE" and ok and type(rc) is int and rc == 0:
        try:
            _v11st = v11_prep_store(goal, ticket, paths, no_llm, out, rc,
                                    sources_checked=(_pr_stamp or {}).get("sources_checked"))
            if _v11st:
                _v11p = _v11st
        except Exception as _v11e:
            if isinstance(_v11p, dict):
                _v11p["store_error"] = type(_v11e).__name__
    # 261228 WORK_CORE_NO_POLL_RULE_V1: 사전 안내문(준비팩) 맨 앞 1줄 규칙(롤백 0 → 원문 그대로).
    _poll_rule = no_poll_rule_line()
    _slot_out = (("[진행 규칙] " + _poll_rule + "\n") + out) if _poll_rule else out
    res = {
        "stage": "prep",
        "ok": ok,
        "rc": rc,
        "has_output": has_output,
        "artifact_ok": artifact_ok,
        "locked_paths": locked,
        "slot_pack": _slot_out[:2000],
        "stderr": err[:300],
        "recipe_prepass": prepass,
    }
    if isinstance(_v11p, dict):
        res["v11_prep"] = {k: v for k, v in _v11p.items() if k != "slot_pack"}
    # WORK_CORE_DONE_CRITERIA_V1: 완료기준 선검사 결과(기준 SHA 변경·안전 검사 이미 충족 → 슬롯 절감).
    res["done_criteria"] = done_criteria
    res["stale_basis"] = bool(done_criteria.get("stale_basis"))
    res["already_resolved"] = bool(done_criteria.get("already_resolved"))
    res["slot_needed"] = bool(done_criteria.get("slot_needed"))
    res["slot_saved"] = bool(done_criteria.get("slot_saved"))
    # 261228 PREP_RECEIPT_GATE_V1: prep_receipt.sources_checked 도장 기록 + STRICT=1 차단.
    if prep_receipt_gate_on() and isinstance(_pr_stamp, dict) and _pr_stamp.get("sources_checked"):
        _pr_input = (_v11p or {}).get("input_sha16") if isinstance(_v11p, dict) else ""
        if _prep_receipt_record(_pr_stamp, ticket=ticket, input_sha16=_pr_input or "") is not None:
            _pr_stamp["recorded"] = True
        res["prep_receipt"] = _pr_stamp
    _pr_gate = prep_receipt_gate_check(ticket=ticket, prep_res=res)
    res["prep_receipt_gate"] = _pr_gate
    if _pr_gate.get("blocked"):
        res["ok"] = False
        res["blocked"] = True
        res["reason"] = "PREP_RECEIPT_MISSING"
    # 4단계 효율: 0토큰 레시피로 종결되지 못한 건(미매칭 포함)은 대상 파일 sha256·줄 수만 가볍게 요약 첨부(통째 읽기 방지).
    if prepass.get("enabled") and not prepass.get("zero_token_done"):
        res["target_summary"] = summarize_targets(paths, goal)
        res["prep_summary"] = "%s · 대상 파일 %d개 sha256·줄 수 요약" % (prepass.get("summary") or "", len(res["target_summary"]))
    elif prepass.get("enabled"):
        res["prep_summary"] = prepass.get("summary") or ""
    if done_criteria.get("enabled") and done_criteria.get("criteria_found"):
        _dc_tail = "완료기준 선검사 " + ("이미 충족 · 슬롯 절감" if done_criteria.get("already_resolved") else "미충족")
        res["prep_summary"] = ((res.get("prep_summary") or "") + " · " + _dc_tail).strip(" ·")
    # 261228 WORK_CORE_PREP_COMMENT_V1 + SLOT5: prep 이 성공(ok=True)일 때만 티켓에 `## 무토큰 사전조사` 5줄 1회 자동 기록(실패 prep 댓글 0).
    if ticket and (no_llm or not use_llm) and res.get("ok") is True:
        try:
            res["prep_comment"] = record_prep_comment(ticket, goal, paths, res)
        except Exception as _pc_exc:
            res["prep_comment"] = {"enabled": True, "recorded": False, "error": str(_pc_exc)[:160]}
    if research_core_hook_on():
        try:  # 261229 RESEARCH_CORE_HOOK_V1(시작): 기존 map_lookup.py 1회 호출 → 유사 자산 Top 3 첨부(경고 전용·차단 0)
            res["research_core_top3"] = research_core_top3(goal or ticket, ticket=ticket)
        except Exception:
            res["research_core_top3"] = None
    # 270101 WORK_CORE_REUSE_CHECK_V1: 새 스크립트·크론·주문서 생성 의도면 기존 부품 후보 TOP 5 안내(기본 observe_only).
    if reuse_check_on():
        reuse_gate_apply(res, goal or ticket, stage="prep")
    if flag_on("V02_PREP_FLOW"):
        _mark("receipt_comment_research")
        res["timing_ms"] = _trace
    if os.getenv("ENV") != "0" and os.getenv("ID_CONTEXT_SLIM_V1","0")=="1":
        kind = os.getenv("CANON_TASK_TYPE") or next((k for k,rx in (
            ("META_ROUTING","메타|라우팅|meta_loop"),
            ("QUEUE_LIFECYCLE","티켓|대기열|queue"),
            ("UI_APP_CANARY","카나리|화면|html"),
            ("DATA_INTEGRITY","데이터|정합|integrity"),
            ("DOC_OR_AUDIT","문서|감사|audit")) if re.search(rx,str(goal),re.I)), "")
        try:
            res["canon_context"] = extract_minimal_canon_slices(kind)
        except (OSError,ValueError) as exc:
            res["canon_context"] = {"unverified":type(exc).__name__}
    return res


def _mid_flow_unverified_files(declared_targets):
    """261228 WORK_CORE_4LINK_V1: git status(타임아웃) 대신 0.05초 mtime 스캔으로 최근 30분 수정 .py 중 미검증 파일 경고."""
    if not flag_on("WORK_CORE_MID_FLOW_V1"):
        return None
    declared_bn = {os.path.basename(str(x).strip()) for x in (declared_targets or []) if str(x).strip()}
    cutoff = time.time() - 1800
    missing = []
    try:
        with os.scandir(SCRIPTS) as it:
            for e in it:
                if not e.name.endswith(".py") or not e.is_file(follow_symlinks=False):
                    continue
                if e.stat(follow_symlinks=False).st_mtime >= cutoff and e.name not in declared_bn:
                    missing.append(e.name)
    except Exception:
        return None
    return {
        "tool": "mid_flow_touched_check",
        "method": "mtime_30m",
        "ok": True,
        "warn": bool(missing),
        "unverified_count": len(missing),
        "unverified_sample": sorted(missing)[:8],
    }


def _fast_4link_checks(py_files):
    """261228 WORK_CORE_4LINK_V1: (1) qa_ratchet_guards AST 오손·자기재귀 (2) secret_scan_incremental.db 캐시."""
    if not flag_on("WORK_CORE_4LINK_V1") or not py_files:
        return []
    out = []
    # 1) AST precheck + direct self-recursion on touched .py only (<0.05s)
    try:
        from zr_modules import qa_ratchet_guards as _qrg
        ast_hits = []
        for pf in py_files[:5]:
            pr = _qrg.precheck_file(pf, use_baseline=True) or {}
            nh = pr.get("new_hits") or pr.get("hits") or []
            if nh:
                ast_hits.append(f"{os.path.basename(pf)}:{len(nh)}")
        rec = _qrg.scan_direct_self_recursion(scope_files=py_files[:5], write_state=False) or {}
        rh = rec.get("hits") or []
        out.append({
            "tool": "qa_ratchet_ast_fast",
            "ok": True,  # 경고 전용
            "warn": bool(ast_hits or rh),
            "ast_new_hits": ast_hits[:5],
            "self_recursion_hits": len(rh),
        })
    except Exception as e:
        out.append({"tool": "qa_ratchet_ast_fast", "ok": True, "skipped": type(e).__name__})
    # 2) secret_scan_incremental.db cache check (<0.01s)
    sdb = os.path.join(HERMES, "state", "secret_scan_incremental.db")
    if os.path.exists(sdb):
        try:
            import sqlite3 as _sq
            con = _sq.connect(f"file:{sdb}?mode=ro", uri=True, timeout=1.0)
            cached_clean, miss = 0, 0
            for pf in py_files[:5]:
                try:
                    st = os.stat(pf)
                    row = con.execute("SELECT size, findings, mtime FROM files WHERE path=?", (pf,)).fetchone()
                    if row and row[0] == st.st_size and row[1] == 0 and abs(float(row[2]) - st.st_mtime) < 2.0:
                        cached_clean += 1
                    else:
                        miss += 1
                except Exception:
                    miss += 1
            con.close()
            out.append({
                "tool": "secret_scan_incremental_cache",
                "ok": True,
                "cached_clean": cached_clean,
                "cache_miss": miss,
            })
        except Exception as e:
            out.append({"tool": "secret_scan_incremental_cache", "ok": True, "skipped": type(e).__name__})
    return out

def stage_exec(ticket, exception=False, heavy_audit=False, codex_available=False, prep_res=None):
    worker = "exception_main_pickle" if exception else choose_worker(heavy_audit, codex_available)
    res = {
        "stage": "exec",
        "mode": get_mode(),
        "worker": worker,
        "codex_expiry_date": CODEX_EXPIRY_DATE,
        "ticket": ticket,
    }
    # 261231 WORK_CORE_ENFORCE_RO_V1(기본 OFF): 실행 입구는 쓰기 시도 — 라우터 읽기 전용 신호면 차단.
    _ro_exec = enforce_ro_gate("exec", ticket=ticket,
                               plan=(prep_res or {}).get("router_plan") if isinstance(prep_res, dict) else None,
                               write_attempt=True)
    if _ro_exec.get("enabled"):
        res["enforce_ro"] = _ro_exec
        if _ro_exec.get("blocked"):
            res.update({"ok": False, "blocked": True, "slot_opened": False,
                        "reason": _ro_exec.get("reason") or "ENFORCE_RO_BLOCKED"})
            return res
    # 261228 PREP_RECEIPT_STRICT=1: 도장 없는 실행 차단(PREP_RECEIPT_MISSING) · 기본 0=경고만.
    _pr_exec = prep_receipt_gate_check(ticket=ticket, prep_res=prep_res)
    res["prep_receipt_gate"] = _pr_exec
    if _pr_exec.get("blocked"):
        res.update({"ok": False, "blocked": True, "slot_opened": False,
                    "reason": "PREP_RECEIPT_MISSING"})
        return res
    if flag_on("WORK_CORE_MID_FLOW_V1"):
        sp = str((prep_res or {}).get("slot_pack") or "") if isinstance(prep_res, dict) else ""
        res["slot_pack_present"] = bool(sp.strip())
        if sp.strip():
            res["slot_pack_sha256"] = hashlib.sha256(sp.encode("utf-8", "ignore")).hexdigest()[:16]
            res["slot_pack_has_parts"] = ("[기존 부품·DB 실측" in sp) or ("[부품맵 매칭" in sp)
            res["slot_pack_has_impact"] = ("[영향도 조사" in sp)
        try:
            _sig = stage_signal("exec", ticket=ticket, worker=worker, res=res)
            if _sig:
                res["stage_signal"] = _sig
        except Exception:
            pass
    return res




WC_INPUT_SELFDIAG_FLAG = "WC_INPUT_SELFDIAG_V1"
ARTIFACT_AUTO_HINT_FLAG = "WORK_CORE_ARTIFACT_AUTO_HINT_V1"


def _evidence_ticket_files(ticket):
    """증거/*{ticket}*.md 최신 실존·비어 있지 않은 파일 후보(읽기 전용 · 증거 폴더 1곳만 · 전체 탐색 0).
    261228 WORK_CORE_ARTIFACT_AUTO_HINT_V1: 안내 힌트 전용 — 완료 판정(가짜 통과)에는 절대 쓰지 않는다."""
    tid = str(ticket or "").strip()
    if not tid:
        return []
    try:
        ev_dir = os.environ.get("WORK_CORE_EVIDENCE_DIR") or os.path.join(QUEUE_ROOT, "증거")
        if not os.path.isdir(ev_dir):
            return []
        lowt = tid.casefold()
        parts = [re.escape(p) for p in re.split(r"[-_]", lowt) if p]
        if not parts:
            return []
        bpat = re.compile(r"(^|[^0-9A-Za-z])" + r"[-_]".join(parts) + r"([^0-9A-Za-z]|$)")
        cands = []
        for name in os.listdir(ev_dir):
            if not name.lower().endswith(".md"):
                continue
            low = name[:-3].casefold()
            if not bpat.search(low):
                continue
            fp = os.path.join(ev_dir, name)
            try:
                if not os.path.isfile(fp):
                    continue
                st = os.stat(fp)
            except OSError:
                continue
            if st.st_size <= 0:
                continue
            cands.append((st.st_mtime, name, fp))
        cands.sort(key=lambda x: (x[0], x[1]), reverse=True)
        return [fp for _, _, fp in cands]
    except Exception:
        return []


def _artifact_hint_for_ticket(ticket):
    """(--artifact 누락 힌트에 붙일 문구, 찾은 증거 파일 목록). 플래그 0 → ("", [])."""
    if not flag_on(ARTIFACT_AUTO_HINT_FLAG):
        return "", []
    tid = str(ticket or "").strip()
    if not tid:
        return "", []
    evs = _evidence_ticket_files(tid)
    if evs:
        return (" 찾은 증거 파일: %s — 예: --rc 0 --artifact '%s'" % (evs[0], evs[0])), evs
    return (" 증거 파일(증거/*%s*.md)이 아직 없습니다 — 먼저 실증 파일(비어 있지 않은 .md)을 만들고 그 경로를 --artifact 로 지정하세요." % tid), []


def input_selfdiag(target=None, touched=None, artifact_path="", claim_rc=None, recipe_rc=None,
                   recipe_output=None, skip_verify=False, ticket=""):
    """261228 WC_INPUT_SELFDIAG_V1 (#127): stage_verify·실행 전 입력 자가진단(1초 미리 차단).

    done_check_gate 가 나중에 BLOCKED_VERIFY 로 돌려보낼 필수 인자(--artifact/--target) 누락을
    실행 전에 stat 만으로 미리 잡는다. 롤백: WC_INPUT_SELFDIAG_V1=0 → 이 함수가 항상 ok(기존 동작).
    """
    res = {"tool": "input_selfdiag", "flag": WC_INPUT_SELFDIAG_FLAG, "enabled": True, "ok": True,
           "missing": [], "hint": ""}
    if not flag_on(WC_INPUT_SELFDIAG_FLAG):
        res.update(enabled=False, skipped=True)
        return res
    if skip_verify:
        return res
    ap = str(artifact_path or "").strip()
    need_artifact = (claim_rc is not None and flag_on("DONE_CHECK_GATE_V1")) or recipe_rc is not None
    if need_artifact:
        if not ap:
            res["missing"].append("artifact")
        else:
            exp = os.path.expanduser(ap)
            try:
                if not os.path.exists(exp):
                    res["missing"].append("artifact_missing")
                elif not os.path.isfile(exp):
                    res["missing"].append("artifact_not_file")
                elif os.path.getsize(exp) <= 0:
                    res["missing"].append("artifact_empty")
            except OSError:
                res["missing"].append("artifact_unreadable")
    elif ap:
        try:
            exp = os.path.expanduser(ap)
            if os.path.exists(exp) and os.path.isfile(exp) and os.path.getsize(exp) <= 0:
                res["missing"].append("artifact_empty")
        except OSError:
            pass
    if not str(target or "").strip() and not [t for t in (touched or []) if str(t or "").strip()]:
        res["missing"].append("target")
    if res["missing"]:
        res["ok"] = False
        parts = []
        if any(c.startswith("artifact") for c in res["missing"]):
            # 261228 WORK_CORE_ARTIFACT_AUTO_HINT_V1: 증거/*{ticket}*.md 최신 실존 파일 정확 경로를 힌트에 출력(롤백 0 → 덧붙임 없음).
            _ah_suf, _ah_evs = _artifact_hint_for_ticket(ticket)
            if _ah_evs:
                res["artifact_hint"] = _ah_evs[0]
                res["artifact_candidates"] = _ah_evs[:3]
            parts.append("--rc/--recipe-rc 를 주려면 --artifact <비어 있지 않은 실증 파일 경로> 를 지정하세요. 예: --rc 0 --artifact ~/.hermes/state/EVIDENCE.md" + _ah_suf)
        if "target" in res["missing"]:
            parts.append("--target <검증 대상 파일 경로> (또는 --touched) 가 필요합니다.")
        res["hint"] = "INPUT_SELFDIAG: " + ",".join(res["missing"]) + " — " + " ".join(parts)
    return res


def _missing_arg_hint(target=None, touched=None, artifact_path="", claim_rc=None, skip_verify=False, ticket=""):
    """WORK_CORE_ARG_HINT_V1: --artifact/--target 누락을 stage_verify 전에 MISSING_ARG_HINT 1줄로 즉시 반환(롤백 0)."""
    if str(os.environ.get("WORK_CORE_ARG_HINT_V1", "1")).strip().lower() in ("0", "false", "off", "no", ""):
        return ""
    if skip_verify:
        return ""
    if claim_rc is not None and not str(artifact_path or "").strip():
        _ah_suf, _ah_evs = _artifact_hint_for_ticket(ticket)
        return "MISSING_ARG_HINT: --rc 를 주면 --artifact <비어 있지 않은 증거 파일 경로> 도 함께 지정하세요. 예: --rc 0 --artifact ~/.hermes/state/EVIDENCE.md" + _ah_suf
    if not str(target or "").strip() and not [t for t in (touched or []) if str(t or "").strip()]:
        return "MISSING_ARG_HINT: --target <검증 대상 파일 경로> (또는 --touched) 가 필요합니다."
    return ""



def _cli_verify_precheck(args):
    """270102 거인 Top3 통합: verify/run CLI 입력 검사·누락 힌트 단일 계산."""
    skip = bool(getattr(args, "skip_verify", False))
    sd = input_selfdiag(
        args.target, args.touched, args.artifact,
        args.rc, None, None, skip, args.ticket,
    )
    if sd.get("ok") is not True:
        return sd, ""
    return sd, _missing_arg_hint(
        args.target, args.touched, args.artifact,
        args.rc, skip, ticket=args.ticket,
    )
def _cov_norm_target(t):
    s = str(t or "").strip()
    if not s:
        return ""
    if s.startswith(("/", "~")) or os.sep in s:
        try:
            return os.path.abspath(os.path.expanduser(s))
        except Exception:
            return s
    return s


def coverage_all_targets_check(targets, checks):
    """WORKCORE_COVERAGE_V1: 승인된 변경 파일(대상) 전부에 통과 증거가 있는지. 하나라도 빠지면 ok=False."""
    norm_targets = []
    for t in targets or []:
        n = _cov_norm_target(t)
        if n and n not in norm_targets:
            norm_targets.append(n)
    covered = {}
    for c in checks or []:
        if not isinstance(c, dict) or c.get("ok") is not True:
            continue
        if any(c.get(k) for k in ("skipped", "warn", "skipped_non_ui", "dry_run_readonly_ast")):
            continue
        t = _cov_norm_target(c.get("target"))
        if not t:
            continue
        if c.get("tool") == "dir_py_compile":
            cnt = c.get("count")
            if not (type(cnt) is int and cnt > 0) or c.get("truncated"):
                continue
        covered.setdefault(t, []).append(str(c.get("tool") or ""))
    missing = [t for t in norm_targets if t not in covered]
    ok = bool(norm_targets) and not missing
    return {"tool": "coverage_all_targets", "ok": ok, "targets": len(norm_targets),
            "covered": len(norm_targets) - len(missing), "missing": missing[:10],
            "reason": "" if ok else ("empty_target_set" if not norm_targets else "missing_evidence")}


def coverage_dir_py_check(ep, dry_run_ast=False):
    """WORKCORE_COVERAGE_V1: 디렉터리 .py 전수 검사(최대 128) — [:20] 절단·0개 통과 제거."""
    try:
        all_py = sorted(os.path.join(ep, f) for f in os.listdir(ep) if f.endswith(".py"))
    except Exception as e:
        return {"tool": "dir_py_compile", "target": ep, "count": 0, "total": 0, "truncated": False,
                "bad": [], "ok": False, "err": type(e).__name__}
    truncated = len(all_py) > COVERAGE_MAX_DIR_PY
    py_files = all_py[:COVERAGE_MAX_DIR_PY]
    bad = []
    for pf in py_files:
        if dry_run_ast:
            _, _, rc = run_cmd([sys.executable, "-B", "-c",
                                "import ast,sys; ast.parse(open(sys.argv[1],'rb').read(), sys.argv[1])", pf], timeout=10)
        else:
            _, _, rc = run_cmd([sys.executable, "-m", "py_compile", pf], timeout=10)
        if not is_rc_zero(rc):
            bad.append(pf)
    ok = bool(py_files) and not bad and not truncated
    out = {"tool": "dir_py_compile", "target": ep, "count": len(py_files), "total": len(all_py),
           "truncated": truncated, "bad": bad, "ok": ok}
    if not py_files:
        out["reason"] = "empty_dir_py_set"
    elif truncated:
        out["reason"] = "dir_py_cap_exceeded:%d" % len(all_py)
    return out


def coverage_mock_ok(obj, attr=""):
    """WORKCORE_COVERAGE_V1: spec/autospec 없는 mock 이나 없는 함수를 받는 mock 은 통과로 세지 않는다."""
    try:
        from unittest import mock as _mock
    except Exception:
        return True
    if isinstance(obj, _mock.NonCallableMock):
        if getattr(obj, "_mock_methods", None) is None:
            return False
        if attr:
            try:
                getattr(obj, attr)
            except AttributeError:
                return False
    return True


def stage_verify(target, skip_verify=False, is_new_ticket=False, refs_count=None, ui_related=None, artifact_path="",
                 recipe_rc=None, recipe_output=None, touched=None, claim_rc=None, ticket="", full=False):
    """261231 WORK_CORE_ENFORCE_RO_V1(기본 OFF): 검증 입구 최소 게이트. 완료 주장(claim_rc/recipe_rc)만 쓰기 시도로 본다."""
    _ro_v = enforce_ro_gate("verify", ticket=ticket,
                            write_attempt=bool(claim_rc is not None or recipe_rc is not None))
    if _ro_v.get("blocked"):
        return {"stage": "verify", "ok": False, "blocked": True, "mode": get_mode(),
                "reason": _ro_v.get("reason") or "ENFORCE_RO_BLOCKED", "checks": [],
                "enforce_ro": _ro_v, "note": _ro_v.get("warning") or ""}
    _res = _stage_verify_impl(target, skip_verify=skip_verify, is_new_ticket=is_new_ticket, refs_count=refs_count,
                              ui_related=ui_related, artifact_path=artifact_path,
                              recipe_rc=recipe_rc, recipe_output=recipe_output, touched=touched,
                              claim_rc=claim_rc, ticket=ticket, full=full)
    if _ro_v.get("enabled") and isinstance(_res, dict):
        _res["enforce_ro"] = _ro_v
    return _res


def _stage_verify_impl(target, skip_verify=False, is_new_ticket=False, refs_count=None, ui_related=None, artifact_path="",
                       recipe_rc=None, recipe_output=None, touched=None, claim_rc=None, ticket="", full=False):
    mode = get_mode()
    # 261228 WC_INPUT_SELFDIAG_V1 (#127): 검증 실행 전 필수 입력 누락을 미리 차단(롤백 0).
    _sd_pre = input_selfdiag(target=target, touched=touched, artifact_path=artifact_path,
                             claim_rc=claim_rc, recipe_rc=recipe_rc, recipe_output=recipe_output,
                             skip_verify=skip_verify, ticket=ticket)
    if _sd_pre.get("ok") is not True:
        return {"stage": "verify", "ok": False, "mode": mode, "reason": "input_selfdiag_blocked",
                "INPUT_SELFDIAG": _sd_pre, "missing": _sd_pre.get("missing") or [],
                "hint": _sd_pre.get("hint") or "", "checks": [], "note": _sd_pre.get("hint") or ""}
    if skip_verify:
        if mode == "ENFORCE":
            return {
                "stage": "verify",
                "ok": False,
                "mode": mode,
                "reason": "skip_verify_blocked_in_enforce",
                "checks": [],
            }
        return {"stage": "verify", "ok": False, "skipped": True, "mode": mode,
                "reason": "verification_not_executed", "checks": []}

    checks = []
    _qec_ui_rep = {}  # 261229 QUALITY_EXACT_COVERAGE_V1: ui_dynamic_gate 원문 요약(라우트 코호트)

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
            art_ok = _nonempty_artifact_file(artifact_path)
            checks.append({
                "tool": "recipe_result_check",
                "rc": recipe_rc,
                "rc_is_int_zero": rc_ok,
                "has_output_or_artifact": has_out or art_ok,
                "ok": rc_ok and (has_out or art_ok),
            })

    if artifact_path:
        ap_exp = os.path.expanduser(artifact_path) if isinstance(artifact_path, str) else ""
        art_ok = _nonempty_artifact_file(ap_exp)
        checks.append({"tool": "artifact_check", "path": ap_exp, "ok": art_ok})

    # 4단계 효율: touched files 확장자별로만 실행(.py→py_compile, .html/.css/.js→ui_dynamic_gate).
    all_targets = []
    _wc_routefix_on = _ui_verify_route_fix_on()
    for t in ([target] if target else []) + list(touched or []):
        t = str(t or "").strip()
        if not t:
            continue
        _tparts = [t]
        if _wc_routefix_on and "," in t:
            # 261228 VERIFY_ROUTE_FIX: 콤마로 이어 붙인 경로 목록을 한 문자열(URL 라우트)로 오인하던 것 → 각각 검증.
            _cand = [x.strip() for x in t.split(",") if x.strip()]
            if len(_cand) > 1:
                _tparts = _cand
        for _tp in _tparts:
            if _tp not in all_targets:
                all_targets.append(_tp)

    # 261228 WORK_CORE_ROUTER5_V1: 검증라우터 — 대상 유형(UI/파이썬/DB·SQL/설정·문서)별 필수 검사만 선택 실행(롤백 VERIFY_ROUTER_V1=0).
    _vr_on = router5_on(ROUTER5_VERIFY_FLAG)
    _route_plan = router5_verify_plan(all_targets, full=bool(full)) if _vr_on else None
    _routed = bool(_vr_on and not full)
    _route_cats = set((_route_plan or {}).get("categories") or [])
    # 전역 mtime 경고 스캔은 라우팅 모드에서 python 대상이 있을 때만(UI 전용 수정엔 불필요), --full·롤백은 항상.
    if (not _routed) or ("python" in _route_cats) or bool(full):
        _mf = _mid_flow_unverified_files(all_targets)
        if _mf:
            checks.append(_mf)
    _py_touched = [os.path.expanduser(t) for t in all_targets if str(t).endswith(".py") and os.path.exists(os.path.expanduser(t))]
    if _py_touched:
        checks.extend(_fast_4link_checks(_py_touched))

    if not all_targets and not checks:
        _mres = {
            "stage": "verify",
            "ok": False,
            "mode": mode,
            "reason": "missing_verify_target",
            "checks": [],
            "note": "빈 검증 통과 차단: --target 지정 필요",
        }
        if _vr_on:
            _mres["route"] = _route_plan
        return _immunity_replay_on_verify(_mres, ticket, target, touched)

    UI_EXT = (".html", ".htm", ".css", ".js")
    for tgt in all_targets:
        ep = os.path.expanduser(tgt)
        _cat = ((_route_plan or {}).get("by_file", {}).get(tgt) or {}).get("category") if _vr_on else None
        # 261228 검증라우터: DB·SQL / 설정·문서 / 기타는 해당 유형 전용 검사만 실행(UI·py_compile 미실행).
        # --full 이면 라우팅을 끄고 모든 유형 검사 + 전역 검사(db_bug_scan 등)를 함께 돌린다.
        if _cat == "db_sql" and (_routed or full):
            checks.append(_router5_db_check(tgt, ep))
        elif _cat == "config_doc" and (_routed or full):
            checks.append(_router5_config_doc_check(tgt, ep))
        elif _cat == "other" and (_routed or full) and os.path.exists(ep):
            checks.append(_router5_other_check(tgt, ep))
        else:
            # 261227 fix: 존재하는 로컬 .html/.css/.js 도 UI 게이트를 타도록(반전 분기 제거).
            ui_route = ""
            if os.path.exists(UI_GATE):
                if _ui_verify_route_target(tgt, ep):
                    ui_route = tgt
                elif os.path.isfile(ep) and ep.lower().endswith(UI_EXT):
                    ui_route = _ui_route_for_target(tgt, ep)
            if ui_route:
                out, err, rc = run_cmd([sys.executable, UI_GATE, ui_route], timeout=60)
                _goto_retry = False
                if _ui_gate_goto_retry_on() and _ui_gate_goto_timeout(out, err, rc):
                    # 261228 UI_GATE_GOTO_RETRY: 부하 중 Page.goto 일시 타임아웃은 1회만 다시 시도(타임아웃 상향).
                    #   롤백: WORK_CORE_UI_GOTO_RETRY_V1=0 → 예전처럼 재시도 없음.
                    _env2 = dict(os.environ)
                    _env2["UI_DYNAMIC_GATE_GOTO_MS"] = str(_ui_gate_retry_goto_ms())
                    _out2, _err2, _rc2 = run_cmd([sys.executable, UI_GATE, ui_route], timeout=120, env=_env2)
                    if _out2 or _err2 or not is_rc_zero(_rc2):
                        out, err, rc = _out2, _err2, _rc2
                    _goto_retry = True
                # Fix #5: UI gate failure ALWAYS blocks DONE, regardless of WARN/ENFORCE mode
                _gate_j = None
                try:
                    j = _strict_json_obj(out.encode("utf-8", "replace")) if strict_json_result_on() else json.loads(out)
                    _gate_j = j
                    _issues = sum(len(v.get("issues", [])) for v in (j.get("routes") or {}).values())
                    ok = is_rc_zero(rc) and bool(j.get("canary_ok")) and bool(j.get("layout_canary_ok", True)) and _issues == 0
                    if qec_on():  # 261229 QUALITY_EXACT_COVERAGE_V1: 게이트 원문 routes/issues 요약(재구성 아님)
                        try:
                            _qec_ui_rep[ui_route] = {"rc": rc if type(rc) is int else None,
                                                     "canary_ok": j.get("canary_ok") is True,
                                                     "layout_canary_ok": (j.get("layout_canary_ok", None) is True),
                                                     "routes": {str(_r): {"checked": True, "issues": list((_v or {}).get("issues") or [])}
                                                                for _r, _v in (j.get("routes") or {}).items() if isinstance(_v, dict)}}
                        except Exception:
                            pass
                except Exception:
                    ok = is_rc_zero(rc) and '"issues": []' in out
                _uichk = {"tool": "ui_dynamic_gate", "target": tgt, "route": ui_route, "rc": rc, "ok": ok, "hard_block": True, "tail": out[-600:]}
                # 261229 UI_BASELINE_SPLIT_V1: 실패 원인이 ui_gate_baseline.json 등재 기존(옛날) 화면 오류뿐이고 이번 변경 새 오류 0건이면
                # 기존 오류는 별도 수리 티켓 초안으로 분리하고 본래 기능 작업은 재차단하지 않는다(롤백 UI_BASELINE_SPLIT_V1=0).
                if (not _uichk["ok"]) and _gate_j is not None and flag_on("UI_BASELINE_SPLIT_V1"):
                    try:
                        from zr_modules import work_core_3stage_v1 as _wc3_split
                        _sp = _wc3_split.ui_baseline_split_check(_gate_j, route=ui_route, ticket=ticket or "", worker="")
                    except Exception:
                        _sp = None
                    if isinstance(_sp, dict) and _sp.get("split"):
                        _uichk["gate_ok"] = False
                        _uichk["ok"] = True
                        _uichk["ui_baseline_split"] = {k: _sp.get(k) for k in (
                            "split", "pass", "reason", "route", "new_count", "existing_count",
                            "known_issues", "changed_issues", "draft_path", "proposal_path")}
                        _uichk["hint"] = ("기존 기준선 화면 오류 %d건만 있음(새 오류 0건) — 별도 수리 티켓 초안으로 분리: %s" % (
                            int(_sp.get("existing_count") or 0), _sp.get("draft_path") or "-"))
                if _goto_retry:
                    _uichk["goto_timeout_retried"] = True
                    if not ok:
                        _uichk["hint"] = ("ui_dynamic_gate 접속 타임아웃 재시도 후에도 실패 — 부하 확인 후 재실행"
                                          " (UI_DYNAMIC_GATE_GOTO_MS=%d)" % _ui_gate_retry_goto_ms())
                checks.append(_uichk)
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
                if coverage_v1_on():
                    checks.append(coverage_dir_py_check(ep, dry_run_ast=bool(dry_run_on() and _dry_run_guard_on())))
                else:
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
            checks.append(_gitleaks_verify_one(gitleaks, ep))  # [GITLEAKS_FAST_V1] 내용해시 깨끗함 메모 (롤백 0)

    # 261228 검증라우터: 전체 DB 상태(db_bug_scan)는 DB·SQL 대상이 있거나 --full 일 때만(UI 전용 수정에 DB 전체검사 금지).
    if _vr_on and (bool(full) or "db_sql" in _route_cats):
        checks.append(_router5_db_scan_summary())

    # Fix #3: REFS=0 only blocks UI-related new tickets, never unrelated backend/data tasks
    if is_new_ticket and refs_count is not None and refs_count <= 0:
        if is_ui_related_target(target, ui_related):
            checks.append({"tool": "refs_check", "refs_count": refs_count, "ui_related": True, "ok": mode != "ENFORCE", "warn": mode == "WARN"})
        else:
            checks.append({"tool": "refs_check", "refs_count": refs_count, "ui_related": False, "skipped_non_ui": True, "ok": True})

    if not checks:
        _res = {"stage": "verify", "ok": False, "mode": mode, "reason": "no_applicable_checker", "checks": []}
        if _vr_on:
            _res["route"] = _route_plan
        return _immunity_record_on_verify(_immunity_replay_on_verify(_res, ticket, target, touched), ticket, target)
    if coverage_v1_on():
        checks.append(coverage_all_targets_check(all_targets, [c for c in checks if isinstance(c, dict)]))
    _res = {"stage": "verify", "ok": all(c.get("ok") for c in checks), "mode": mode, "checks": checks}
    _uis = [c.get("ui_baseline_split") for c in checks if isinstance(c, dict) and c.get("ui_baseline_split")]
    if _uis:
        _res["ui_baseline_split"] = _uis
    if _vr_on:
        _res["route"] = _route_plan
        _res["target_hashes"] = _router5_target_hashes(all_targets)  # 조사라우터 재사용 판정용 대상별 sha256
    # 261229 QUALITY_EXACT_COVERAGE_V1: 실제 검사 결과를 정확 1:1 커버리지 계약에 넘겨 참고값으로 기록(기존 ok 판정 불변).
    if qec_on():
        try:
            _res["quality_exact_coverage"] = qec_verify_cohort(ticket, all_targets, checks, _qec_ui_rep)
        except Exception as _qec_e:
            _res["quality_exact_coverage"] = {"enabled": True, "status": "HOLD", "reason": "adapter_error:" + type(_qec_e).__name__}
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
    seen = set()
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
            if flag_on("WORK_CORE_FAILURE_LEARN_V1"):
                if type(rep) is not dict or rep.get("outcome") != "FAIL":
                    continue
                if _failure_signature(rep) == sig:
                    ticket, epoch, token = rep.get("ticket"), rep.get("lease_epoch"), rep.get("lease_token")
                    if (not isinstance(ticket, str) or ticket.strip() != tid or type(epoch) is not int
                        or epoch <= 0 or not isinstance(token, str) or not token.strip()):
                        continue
                    key = (ticket.strip(), epoch)
                    if key in seen:
                        continue
                    seen.add(key)
                    cnt += 1
                    if cnt >= limit:
                        return cnt
            else:
                # 261228 WORK_CORE_FAILURE_LEARN_V1=0 롤백: 옛 집계(중복·HOLD 포함) 그대로.
                if _failure_signature(rep) == sig:
                    cnt += 1
                    if cnt >= limit:
                        return cnt
    return cnt


def append_lesson_if_blocked(report):
    """close: 동일 실패 2회 누적 시 lessons_work_core.md 에 1줄 자동 기록(중복 기록 0)."""
    if flag_on("WORK_CORE_FAILURE_LEARN_V1") and (type(report) is not dict or report.get("outcome") != "FAIL"):
        return None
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
    except Exception as e:
        print(f"[work_core] lessons_log read failed: {e}", file=sys.stderr)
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


def stamp_terminal_receipt(report, run_id):
    """C2_TERMINAL_RECEIPT_EXACT_V1: 종결 영수증에 run_id·정수 rc 를 찍는다(chain 계산 전).
    rc=0 은 verify.ok=True·skipped 아님·checks 전부 ok 일 때만, 아니면 1. 누락을 0으로 만들지 않는다."""
    if not isinstance(report, dict):
        return report
    report["run_id"] = str(run_id or "")
    v = report.get("verify") if isinstance(report.get("verify"), dict) else {}
    checks = v.get("checks") if isinstance(v.get("checks"), list) else []
    ok = bool(v.get("ok") is True and v.get("skipped") not in (True,)
              and checks and all(isinstance(c, dict) and c.get("ok") is True and c.get("skipped") is not True for c in checks))
    rc = 0 if ok else 1
    if isinstance(report.get("verify"), dict):
        report["verify"]["rc"] = rc
    report["rc"] = rc
    return report

def _final4_contract_observe(report):
    """261228 프로젝트4-6: final4_verify_bundle_rebalance.cross_check_outcome 관찰 모드 훅.
    완료 주장(outcome=CANDIDATE_DONE)과 영수증 실물(SHA·rc·tests)을 교차 대조해 결과만 영수증에 남긴다(차단·판정 변경 0).
    롤백(1초): FINAL4_CONTRACT_V1=0 → 아무것도 하지 않음."""
    if not isinstance(report, dict) or not flag_on("FINAL4_CONTRACT_V1"):
        return report
    if "final4_contract" in report:
        return report
    try:
        import final4_verify_bundle_rebalance as _f4
        _claim = {"status": report.get("outcome") or report.get("status") or "",
                  "ticket": report.get("ticket") or "",
                  "files_sha256": report.get("files_sha256") or {},
                  "input_sha": report.get("input_rev") or ""}
        _res = _f4.cross_check_outcome(_claim, report)
        report["final4_contract"] = {
            "flag": "FINAL4_CONTRACT_V1", "mode": "observe_only",
            "verdict": _res.get("verdict"), "allow": bool(_res.get("allow")),
            "reasons": list(_res.get("reasons") or [])[:8],
        }
    except Exception as _f4e:
        report["final4_contract"] = {
            "flag": "FINAL4_CONTRACT_V1", "mode": "observe_only",
            "verdict": "ERROR", "error": type(_f4e).__name__,
        }
    return report


# ───────────── 261229 PATCH_AUTOWAKE_V1: 완료·반납 후 후행(의존) 티켓 자동 깨우기 ─────────────
def autowake_flag_on():
    """롤백 스위치: AUTOWAKE_DIRECT_V1=0 이면 즉시 중단(기본 켜짐)."""
    return os.environ.get("AUTOWAKE_DIRECT_V1", "1").strip().lower() not in ("0", "false", "no", "off", "disable", "disabled")


def _autowake_dependents(ticket_id, limit=30):
    """대기·보류 폴더에서 이 티켓을 선행(depends_on)으로 기다리는 후행 티켓 id 목록(읽기 전용)."""
    tid = str(ticket_id or "").strip()
    if not tid:
        return []
    out = []
    pat = re.compile(r"(?<![A-Za-z0-9가-힣_-])" + re.escape(tid) + r"(?![A-Za-z0-9가-힣_-])")
    for sub in ("대기", "보류"):
        root = os.path.join(QUEUE_ROOT, sub)
        if not os.path.isdir(root):
            continue
        try:
            names = sorted(n for n in os.listdir(root) if n.endswith(".md"))
        except OSError:
            continue
        for fn in names:
            try:
                with open(os.path.join(root, fn), encoding="utf-8", errors="ignore") as fh:
                    text = fh.read(6000)
            except OSError:
                continue
            m = re.search(r"^depends_on\s*:\s*(.+)$", text, re.M)
            if not m or not pat.search(m.group(1)):
                continue
            out.append(fn[:-3])
            if len(out) >= limit:
                return out
    return out


def autowake_after_close(ticket="", outcome="", receipt_path=""):
    """완료(CANDIDATE_DONE)·반납(BLOCKED_*/HOLD) 직후 후행 티켓을 지연 없이 깨운다.
    1) 이 티켓을 선행으로 기다리는 대기·보류 티켓이 있을 때만 동작
    2) dep_unlock.py 즉시 실행(15분 버킷 대기 제거 · 비차단 flock 으로 중복 실행 방지)
    3) state_wake.emit('반납') → assign(ticket_wake --scan) 즉시 배정 깨우기
    실패해도 본선(영수증)은 영향 없음(fail-open). 롤백: AUTOWAKE_DIRECT_V1=0."""
    if not autowake_flag_on():
        return {"enabled": False, "skipped": "AUTOWAKE_DIRECT_V1=0"}
    tid = str(ticket or "").strip()
    res = {"enabled": True, "ticket": tid, "outcome": str(outcome or ""), "dependents": [], "woke": False}
    if not tid:
        return res
    deps = _autowake_dependents(tid)
    res["dependents"] = deps
    if not deps:
        return res
    try:
        import fcntl
        lock_dir = os.path.join(STATE, "locks")
        os.makedirs(lock_dir, exist_ok=True)
        lf = open(os.path.join(lock_dir, "autowake_dep_unlock.lock"), "w")
        try:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            res["dep_unlock"] = {"skipped": "lock_busy"}
            lf.close()
            lf = None
        if lf is not None:
            try:
                du = os.path.join(SCRIPTS, "dep_unlock.py")
                if os.path.exists(du):
                    _o, _e, _rc = run_cmd([sys.executable, du], timeout=60)
                    res["dep_unlock"] = {"rc": _rc, "tail": str(_o or "")[-160:]}
                else:
                    res["dep_unlock"] = {"skipped": "dep_unlock_missing"}
            finally:
                try:
                    fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
                finally:
                    lf.close()
    except Exception as exc:  # noqa: BLE001
        res["dep_unlock"] = {"error": type(exc).__name__}
    try:
        if SCRIPTS not in sys.path:
            sys.path.insert(0, SCRIPTS)
        import state_wake as _sw
        _sw.emit("반납", ticket=tid, who="work_core_autowake")
        res["woke"] = True
        res["wake"] = "state_wake:반납"
    except Exception as exc:  # noqa: BLE001
        res["wake"] = "error:" + type(exc).__name__
    return res


# ───────────── 261230 ADAPTIVE_SCHED_EWMA_V1: 완료 영수증 자원 유형·소요 EWMA 기록 훅(관측만) ─────────────
#  적응형 자원 배정(adaptive_sched_v1.py)이 배정 가중치로 쓸 유형별 소요 EWMA(알파=0.3)를 완료 영수증 기록부에서 남긴다.
#  어떤 판정·영수증 내용도 바꾸지 않는다. 롤백(1초): ADAPTIVE_SCHED_EWMA_V1=0 · ADAPTIVE_RESOURCE_SCHED_V1=0 · ENV=0
def adaptive_sched_ewma_enabled():
    if os.getenv("ADAPTIVE_SCHED_EWMA_V1", "1").strip().lower() in ("0", "false", "off", "no"):
        return False
    if os.getenv("ADAPTIVE_RESOURCE_SCHED_V1", "1").strip() == "0":
        return False
    if os.getenv("ENV", "").strip() == "0":
        return False
    return True


def adaptive_sched_ewma_hook(report, receipt_path=""):
    """완료 영수증 1건 → queue.db 의 진행중→지금 사이 벽시계 분으로 유형별 EWMA 기록. 실패는 조용히 None."""
    if not isinstance(report, dict) or not adaptive_sched_ewma_enabled():
        return None
    try:
        tid = str(report.get("ticket") or "").strip()
        if not tid:
            return None
        if SCRIPTS not in sys.path:
            sys.path.insert(0, SCRIPTS)
        from zr_modules import adaptive_sched_v1 as _asv
        title = ""
        started = None
        db = os.path.join(STATE, "queue.db")
        try:
            con = sqlite3.connect("file:%s?mode=ro" % db, uri=True, timeout=1.5)
            try:
                row = con.execute("SELECT title FROM tickets WHERE id=? LIMIT 1", (tid,)).fetchone()
                if row:
                    title = str(row[0] or "")
                row2 = con.execute(
                    "SELECT MAX(ts) FROM events WHERE ticket_id=? AND detail LIKE '진행중%'",
                    (tid,)).fetchone()
                if row2 and row2[0]:
                    started = float(row2[0])
            finally:
                con.close()
        except Exception:
            started = None
        if started is None:
            return None
        now = time.time()
        mins = max(0.0, (now - started) / 60.0)
        if mins > 24 * 60.0:
            return None
        return _asv.record_receipt_ewma(tid, title=title, minutes=mins, now_ts=now)
    except Exception:
        return None


# 261230 C2 token observability candidate; no status or usage mutation.
def _token_reason_v1_enabled():
    return os.environ.get("TOKEN_MISSING_REASON_V1", "0").strip().lower() == "1"


def _token_reason_v1(report):
    """Classify missing-usage reasons only from exact, independently verified attempt evidence."""
    if not isinstance(report, dict):
        return "UNKNOWN"
    c = report.get("consumption")
    if not isinstance(c, dict):
        return "UNKNOWN"
    exp, events, meter = c.get("expected"), c.get("events"), c.get("meter")
    # Never infer provenance from a worker's name, intake.zero_token or ticket-only aggregate.
    if not isinstance(exp, dict) or not isinstance(meter, dict):
        return "UNKNOWN"
    if not all(k in exp and k in meter and type(meter[k]) is type(exp[k])
               and meter[k] == exp[k] for k in KEYS):
        return "UNKNOWN"
    if not _v11c_word(meter.get("receipt_id")):
        return "UNKNOWN"
    try:
        verdict = contract(exp, events, meter, c.get("verified_original"))
    except Exception:
        return "UNKNOWN"
    if verdict.get("allow_close") is not True:
        return "UNKNOWN"
    status = meter.get("provider_usage_status")
    known_usage = all(type(meter.get(k)) is int and meter[k] >= 0
                      for k in ("input_tokens", "output_tokens"))
    if known_usage and status != "reported":
        return "UNKNOWN"  # conflict: never claim a missing provider record with measured values
    if "cache_hit" in meter and type(meter["cache_hit"]) is not bool:
        return "UNKNOWN"
    calls = meter.get("model_calls")
    positive_calls = type(calls) is int and calls > 0
    seen = meter.get("provider_response_seen") is True
    # These explicit producer metadata fields are an opt-in receipt extension.
    # An absent field means UNKNOWN, not no usage.
    if meter.get("cache_hit") is True:
        old = c.get("verified_original")
        if (status in (None, "not_collected") and
                verdict.get("class") == "REUSED_NO_NEW_MODEL" and
                isinstance(old, dict) and _v11c_word(meter.get("cache_receipt_id")) and
                old.get("receipt_id") == meter.get("cache_receipt_id")):
            return "cached_0token"
        return "UNKNOWN"
    if status == "reported":
        # Not a missing-usage reason: preserve measured fields, never manufacture zero.
        if (seen and meter.get("coverage_complete") is True and positive_calls
                and known_usage):
            return None
        return "UNKNOWN"
    if status == "parse_err" and seen and positive_calls:
        return "parse_err"
    if (status == "not_reported" and seen and positive_calls
            and meter.get("coverage_complete") is True):
        return "no_provider_usage"
    if (status == "not_collected" and meter.get("collector_scope") == "external_worker"
            and _v11c_word(meter.get("external_receipt_id"))
            and isinstance(events, list) and len(events) >= 2
            and events[-2].get("execution_origin") == "external_worker"
            and events[-2].get("external_receipt_id") == meter["external_receipt_id"]):
        return "external_worker"
    return "UNKNOWN"


def _stamp_bound_usage(report):
    """기존 소비 계약을 통과한 동일 시도만 계측하고, 설치본과 실제 사용본을 대조한다."""
    if os.getenv("ENV") == "0":
        return
    c = report.get("consumption")
    if not isinstance(c, dict):
        return
    exp, events, meter = c.get("expected"), c.get("events"), c.get("meter")
    if (not isinstance(events, list) or len(events) != 5 or not isinstance(events[-2], dict)
            or events[-2].get("stage") != "use"
            or not contract(exp, events, meter, c.get("verified_original"))["allow_close"]):
        return
    if (report.get("ticket") != exp["ticket_id"] or report.get("attempt_id") != exp["attempt_id"]
            or type(report.get("lease_epoch")) is not int or report["lease_epoch"] != exp["lease_epoch"]
            or any(k in report and report[k] != exp[k] for k in KEYS)):
        return
    usage = report.get("token_usage")
    if (_token_reason_v1(report) is None and (usage is None or isinstance(usage, dict)
            and usage.get("status") == "UNKNOWN" and all(usage.get(k) is None for k in ("input", "output", "cached")))):
        import stats_core
        tk = (report.get("perf") or {}).get("tokens") or {}
        attr = tk.get("attribution") or {}
        i, o = meter["input_tokens"], meter["output_tokens"]
        if (not attr.get("invalid_calls") and not attr.get("estimated_calls")
                and attr.get("measured_tokens") in (None, i + o)
                and tk.get("used") in (None, i + o) and attr.get("in") in (None, i)
                and attr.get("out") in (None, o) and attr.get("tokens") in (None, i + o)
                and attr.get("expected_calls") in (None, meter["model_calls"])
                and not stats_core._sl_metadata_conflict(report, {"expected_calls": meter["model_calls"], "complete": True})):
            report["token_usage"] = dict(usage or {}, status="EXACT", input=i, output=o,
                                         cached=None, source="consumption.meter")
    sha = events[-2]["artifact_sha"]
    if (report.get("artifact_sha256") != sha or not _v11c_rc0(report.get("rc"))
            or report.get("use_receipt_id", events[-2]["receipt_id"]) != events[-2]["receipt_id"]):
        return
    from pathlib import Path
    ledger = Path.home() / ".hermes/state/cloud_comm_receipts.tsv"
    matches = set()
    if not ledger.is_file():
        return
    with ledger.open(encoding="utf-8") as rows:
        for row in rows:
            fields = row.rstrip("\n").split("\t")
            if len(fields) != 7 or fields[2] != "CODEPACK" or fields[4] != "APPLIED(rc=0)":
                continue
            m = re.fullmatch(r"ok task_id=([A-Za-z0-9][A-Za-z0-9._-]{2,127}) installed_sha=" + sha, fields[6])
            if m and ".." not in m[1]:
                matches.add((m[1], fields[1]))
    if len(matches) == 1:
        task, req = matches.pop()
        if report.get("task_id", task) == task and report.get("req_id", req) == req:
            report.update(task_id=task, req_id=req, use_receipt_id=events[-2]["receipt_id"])


def _token_reason_v1_stamp(report):
    if not _token_reason_v1_enabled() or not isinstance(report, dict):
        return None
    reason = _token_reason_v1(report)
    if reason is None:
        return None
    # Preserve pre-existing live fields; only fill missing or explicit UNKNOWN.
    if report.get("token_missing_reason") in (None, "", "UNKNOWN"):
        report["token_missing_reason"] = reason
    return reason


def token_missing_reason_summary(reports):
    """Same supplied cohort only; pure, no reread/backfill/mutation, no false-zero conversion."""
    if not _token_reason_v1_enabled():
        return None
    counts = dict.fromkeys(("no_provider_usage", "cached_0token", "external_worker",
                            "parse_err", "UNKNOWN", "NOT_MISSING"), 0)
    for report in reports:
        reason = _token_reason_v1(report)
        counts["NOT_MISSING" if reason is None else reason] += 1
    return {"total": sum(counts.values()), "counts": counts}


def _l6_observe(report):
    """Bounded to the existing receipt. Never grants permission or runs a step."""
    import os
    if os.getenv("HERMES_L6", "0") != "1" or type(report) is not dict or "l6" in report:
        return
    try:
        import stats_core
        usage = stats_core.l6_observe_stats(report)
        if not usage:
            return
        import re
        r = report.get("l6_evidence") or {}
        checks = {}
        def record(key, value):
            checks[key] = "UNKNOWN" if value is None else ("PASS" if value else "FAIL")
        p = r.get("plan")
        if isinstance(p, dict):
            steps = p.get("steps", [])
            order = {x["id"]: i for i,x in enumerate(steps)}
            valid = (p.get("mode") in ("read","write") and 0 < len(steps) == len(order) <= 3 and
                     all(type(k) is str and k for k in order) and all(
                         x.get("mode") in ("read",p["mode"]) and type(x.get("next")) is list and
                         all(order.get(dst,-1) > i for dst in x["next"]) for i,x in enumerate(steps)))
            record("plan", valid)
        else:
            record("plan", None)
        lease = r.get("lease")
        if isinstance(lease, dict):
            epoch = report.get("lease_epoch")
            record("lease", type(epoch) is int and type(lease.get("current")) is int and
                   epoch == lease["current"] and lease.get("active") is True and
                   bool(lease.get("owner")) and lease.get("owner") == report.get("worker"))
        else:
            record("lease", None)
        e = r.get("effect")
        record("resume", None if e is None else
               (e.get("seen") is True and e.get("reissue") is False and
                e.get("action") in ("readback","hold")))
        sha = report.get("artifact_sha256")
        proof = report.get("v11_consumption") or {}
        rc = report.get("rc")
        if type(rc) is not int or rc != 0 or proof.get("allow_close") is False:
            record("close", False)
        elif not sha or not r.get("target_sha") or not r.get("test_sha") or "allow_close" not in proof:
            record("close", None)
        else:
            record("close", bool(re.fullmatch("[0-9a-f]{64}", sha)) and sha == r["target_sha"] and
                   bool(re.fullmatch("[0-9a-f]{64}", r["test_sha"])) and proof["allow_close"] is True
                   and r.get("readback") is True)
        record("usage", None if usage["reason"] == "coverage" else usage["usage"] != "UNKNOWN")
        q = r.get("reuse")
        record("reuse", None if q is None else (q.get("state") == "FOUND" and q.get("fresh") is True
               and bool(q.get("scope")) and q["scope"] == q.get("source_scope")))
        c = r.get("regression")
        record("resolve", None if c is None else (bool(re.fullmatch("[0-9a-f]{64}",c.get("sha","")))
               and c["sha"] == c.get("verified_sha") and c.get("independent") is True and
               c.get("passed") is True and type(c.get("recurrences")) is int and c["recurrences"] == 0))
        a = r.get("live")
        record("live", None if a is None else (a.get("switch") is True and type(a.get("external")) is int
               and a["external"] > 0 and a.get("origin") == "production" and bool(a.get("receipt"))
               and a["receipt"] == report.get("run_id")))
        required = {"close", "usage"} | {key for key, src in
                    (("plan","plan"),("lease","lease"),("resume","effect"),("reuse","reuse"),
                     ("resolve","regression"),("live","live")) if src in r}
        report["l6"] = {"phase":1, "legacy_rc":rc if type(rc) is int else None, "checks":checks,
                        "usage":usage, "would_block":any(checks[k] != "PASS" for k in required)}
    except Exception:
        report.setdefault("l6", {"phase":1, "observation":"UNKNOWN", "would_block":True})


def stage_close(report, notify=False):
    if dry_run_on() and _dry_run_guard_on():
        # 85: dry-run 에서는 영수증·교훈·회전·통신 어느 것도 쓰지 않는다.
        return {"stage": "close", "dry_run": True, "skipped": True, "would_save": WORK_CORE_RUNS_DIR,
                "lesson_logged": None, "rotated": 0, "notified": False}
    # 261228 PREP_RECEIPT_STRICT=1: 도장 없는 마감 차단(PREP_RECEIPT_MISSING) · 기본 0=경고만.
    _pr_close = prep_receipt_gate_check(ticket=str(report.get("ticket") or ""), prep_res=report.get("prep"))
    if _pr_close.get("blocked"):
        return {"stage": "close", "skipped": True, "blocked": True, "saved": None,
                "reason": "PREP_RECEIPT_MISSING", "prep_receipt_gate": _pr_close}
    # 261228 LIMIT_REDESIGN_3Q_V1: 한계 보류 기록에 재설계 3문장 없으면 경고 부착(STRICT=1 차단).
    _l3_close = limit_redesign_3q_report_check(report)
    if _l3_close.get("applies") and isinstance(report, dict):
        report["limit_redesign_3q"] = _l3_close
    if _l3_close.get("blocked"):
        return {"stage": "close", "skipped": True, "blocked": True, "saved": None,
                "reason": "LIMIT_REDESIGN_3Q_MISSING", "limit_redesign_3q": _l3_close}
    if ((__import__("os").getenv("HERMES_L6") == "1" and __import__("os").getenv("L6_PHASE") == "1" and __import__("os").getenv("ENV") != "0")) and (report.get("status")=="READY_TO_CLOSE" or report.get("outcome")=="CANDIDATE_DONE"):
        try:
            from zr_modules.control_plane_v1 import bind_l6
            from pathlib import Path as _Path
            import json as _json
            c=bind_l6(tid=report["ticket"],who=report.get("worker"))
            state=_json.loads((_Path.home()/".hermes/state/skill_to_gate_state.json").read_text())
            report.setdefault("worker",c["worker_id"])
            report.setdefault("consumption",state["runtime_receipts"][c["ticket_id"]]["l6_consumption"])
            report["v11_consumption"]=v11_consumption_report(report)
            if not report["v11_consumption"] or report["v11_consumption"].get("allow_close") is not True:
                raise ValueError("CONSUMPTION")
        except Exception:
            report.update(status="HOLD",outcome="HOLD",ok=False,rc=1,result="HOLD")
            return {"stage":"close","blocked":True,"saved":None,"reason":"[파일만 적용·대기]"}
    _order = flag_on("ASTRA_CONSUMPTION_ORDER_V1")
    if _order and v11_consumption_on():
        try:
            _verdict = v11_consumption_report(report)
            if not isinstance(_verdict, dict) or type(_verdict.get("allow_close")) is not bool:
                raise ValueError("invalid verdict")
            report["v11_consumption"] = _verdict
        except Exception:
            report["v11_consumption"] = {"allow_close":False, "class":"UNKNOWN", "reason":"CONTRACT_ERROR"}
    _final4_contract_observe(report)   # 261228 프로젝트4-6: 관찰 모드(차단 0) · 롤백 FINAL4_CONTRACT_V1=0
    # 261229 RESEARCH_CORE_HOOK_V1(끝): 완료 보고에 연결한 진입점 근거 → WIRED / 없으면 SPEC_ONLY 로 기록·경고(차단 0 · 롤백 RESEARCH_CORE_HOOK_V1=0).
    _rc_close = None
    try:
        _rc_close = research_core_close_verdict(report)
        if _rc_close and isinstance(report, dict):
            report.setdefault("research_core", _rc_close)
    except Exception:
        _rc_close = None
    out_dir = WORK_CORE_RUNS_DIR
    os.makedirs(out_dir, exist_ok=True)
    ts = time.strftime("%Y%m%d_%H%M%S")
    ms = int((time.time() % 1) * 1000)
    base = f"run_{ts}_{ms:03d}_{os.getpid()}"
    path = os.path.join(out_dir, base + ".json")
    n = 1
    while os.path.exists(path):
        base = f"{base}_{n}"
        path = os.path.join(out_dir, base + ".json")
        n += 1
    # 261228 CONTRACT6 (롤백 CONTRACT6_WIRE_V1=0): ⑥ 실제 성과 영수증(perf) + ④ 실패 출구(failure_exit)를 영수증 쓰기·체인 전에 붙인다.
    try:
        if flag_on("CONTRACT6_WIRE_V1") and isinstance(report, dict):
            import combo_wave3_loops as _c6mod
            if flag_on("CONTRACT6_PERF_RECEIPT_V1") and not isinstance(report.get("perf"), dict):
                _c6_perf = _c6mod.perf_receipt(report, exclude_receipt=path)
                if _c6_perf:
                    report["perf"] = _c6_perf
            if flag_on("CONTRACT6_FAILURE_EXIT_V1") and not isinstance(report.get("failure_exit"), dict):
                _c6_fe = _c6mod.failure_exit(report)
                if _c6_fe:
                    report["failure_exit"] = _c6_fe
    except Exception:
        pass
    # 261228 KODEX3 V1.1 P0-4 V11_CONSUMPTION_CONTRACT_V1: 정본 소비 증거가 있으면 계약 판정을 영수증에 남긴다(기존 판정 덮어쓰기 0).
    try:
        if not _order and v11_consumption_on() and isinstance(report, dict) and "v11_consumption" not in report:
            report["v11_consumption"] = v11_consumption_report(report)
    except Exception:
        pass
    _token_reason_v1_stamp(report)  # TOKEN_MISSING_REASON_V1; before receipt chain
    _resume_stamp_receipt(report)
    checkpoint_stamp_receipt(report)
    stamp_terminal_receipt(report, base)   # C2: run_id·정수 rc (chain 계산 전 필수)
    stamp_boundary_trace3(report)   # 261227 LASTSHOT-2: (ticket·lease_epoch·artifact_sha256) 영수증 자동 기록 · 롤백 BOUNDARY_TRACE3_V1=0
    stamp_ae_receipt3(report)   # 261230 AE_RECEIPT_3FIELDS: ui_covered·transport_ok·token_missing_reason 정직 3필드(0 위장 금지) · 롤백 AE_RECEIPT_3FIELDS_V1=0
    stamp_receipt7(report)   # 261230-177: 기존 값 매핑 7필드(ticket_id·attempt_id·artifact_revision·stage·target·evidence_ref·result) · 롤백 RECEIPT_FIELDS7_V1=0
    try:
        _stamp_bound_usage(report)
    except (OSError, ValueError, TypeError, KeyError, AttributeError, ImportError) as exc:
        report["usage_link_error"] = type(exc).__name__
    stamp_skill_real_use(report)   # 261230 부품Top2: skill_real_use 실측(추천 스킬 × lease·sha·rc=0) · 롤백 SKILL_REAL_USE_METER_V1=0
    stamp_waste_found(report)   # 261230 WASTE_LOOP_V1: 실제로 겪은 낭비 1칸 waste_found(없으면 생략) · 롤백 WASTE_LOOP_V1=0
    if ((__import__("os").getenv("HERMES_L6") == "1" and __import__("os").getenv("L6_PHASE") == "1" and __import__("os").getenv("ENV") != "0")) and (
            report.get("status")=="READY_TO_CLOSE" or report.get("outcome")=="CANDIDATE_DONE"
            or report.get("status") in ("DONE","완료","LIVE ON")):
        try:
            from zr_modules.qa_ratchet_guards import l6_completion
            l6_completion(report)
            _l6_observe(report)
            if report["l6"]["would_block"] is not False:
                raise ValueError("OBSERVATION_FAILED")
        except Exception as exc:
            report.update(status="HOLD",outcome="HOLD",rc=1,result="HOLD",ok=False,
                          l6_reason=type(exc).__name__,summary="[파일만 적용·대기]")
            return {"stage":"close","blocked":True,"saved":None,"reason":"[파일만 적용·대기]"}
    else:
        _l6_observe(report)
    stamp_in_toto_receipt(report)   # 261228 WORK_CORE↔IN_TOTO: 5요소(input_rev·worker·cmd·artifact_sha256·chain_digest) 직결 · 롤백 IN_TOTO_WORKCORE_WIRE_V1=0
    try:  # 261230 #5431-(1) NET_BENEFIT_V1: 기존 영수증 필드만으로 순이익 1줄(추가 비용 vs 줄어든 비용) · 롤백 NET_BENEFIT_V1=0
        import stats_core as _nb_sc
        if _nb_sc.net_benefit_on():
            _nb = _nb_sc.net_benefit_fields(report)
            if isinstance(_nb, dict):
                report["net_benefit"] = _nb
                _itmod = _load_in_toto_audit()
                if _itmod is not None:
                    report["chain_digest"] = _itmod.stamp_chain_digest(report).get("chain_digest")
    except Exception:
        pass
    # 261228 CODEPACK-5: 완성된 영수증만 공유 — 임시파일(run_*.json.tmp.*는 읽는 쪽 조건 제외)에 다 쓴 뒤 교체
    # 261229 COMMIT_RECONCILE_V1: 원자 writer 를 write_receipt_atomic 한 벌로 모은다(격리 시험이 같은 코드를 검사).
    write_receipt_atomic(path, report)
    # 261230 ADAPTIVE_SCHED_EWMA_V1: 완료 영수증 자원 유형·소요 EWMA 기록 훅(관측만 · 롤백 ADAPTIVE_SCHED_EWMA_V1=0)
    try:
        _asv_ewma = adaptive_sched_ewma_hook(report, path)
    except Exception:
        _asv_ewma = None
    # 261228-479 CHANGE_ATTR_HOOK_V1: 정본(감시) 파일 변경 주체 자동 기록(강제). 롤백 CHANGE_ATTR_V1=0
    try:
        if os.environ.get("CHANGE_ATTR_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
            _ca_fs = report.get("files_sha256") if isinstance(report, dict) else None
            if isinstance(_ca_fs, dict) and _ca_fs:
                import importlib.util as _ilu
                _ca_p = os.path.join(os.path.dirname(os.path.abspath(__file__)), "change_attribution.py")
                _sp = _ilu.spec_from_file_location("change_attribution", _ca_p)
                _ca = _ilu.module_from_spec(_sp); _sp.loader.exec_module(_ca)
                _ca.record_paths(list(_ca_fs.keys()), who=str(report.get("worker") or ""),
                                 why="work_core stage_close 자동기록 (%s)" % (report.get("status") or "close"),
                                 ticket=str(report.get("ticket") or ""), event="work_core_close")
    except Exception:
        pass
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
    if _asv_ewma:
        _close_out["adaptive_sched_ewma"] = _asv_ewma
    if _stg_close:
        _close_out["stage_signal"] = _stg_close
    if _rc_close:
        _close_out["research_core"] = _rc_close
    try:  # 261229 PATCH_AUTOWAKE_V1: 완료·반납 직후 후행 티켓 자동 깨우기(롤백 AUTOWAKE_DIRECT_V1=0)
        _aw = autowake_after_close(ticket=str(report.get("ticket") or ""),
                                   outcome=str(report.get("outcome") or report.get("status") or ""),
                                   receipt_path=path)
        if _aw.get("enabled"):
            _close_out["autowake"] = _aw
    except Exception:
        pass
    return _close_out


# ───────────── 261228 WORK_CORE_SOURCE_CLOSE_V1: 별칭 영수증 → 매핑된 원천 티켓 자동 마감 ─────────────
def source_close_flag_on():
    return str(os.environ.get("WORK_CORE_SOURCE_CLOSE_V1", "1")).strip().lower() not in ("0", "false", "off", "no", "")


def source_close_after_verify(ticket, receipt_path=""):
    """verify(CANDIDATE_DONE) 직후: 이 티켓을 별칭/영수증으로 매핑한 원천 티켓(들)을 fast_close_exit 로 자동 완료.
    실패해도 verify 결과에는 영향 없음(fail-open, 결과만 source_close 키에 남김). 롤백: WORK_CORE_SOURCE_CLOSE_V1=0."""
    tid = str(ticket or "").strip()
    if not source_close_flag_on():
        return {"enabled": False, "skipped": "WORK_CORE_SOURCE_CLOSE_V1=0"}
    res = {"enabled": True, "ticket": tid, "closed": [], "held": []}
    if not tid:
        return res
    try:
        if SCRIPTS not in sys.path:
            sys.path.insert(0, SCRIPTS)
        from zr_modules import fast_close_exit as _fce
        if not _fce.source_close_flag_on():
            return {"enabled": False, "skipped": "WORK_CORE_SOURCE_CLOSE_V1=0"}
        import queue_board as _qb
        from pathlib import Path as _SCPath
        links = _fce.source_close_map_load().get("links") or {}
        rname = os.path.basename(str(receipt_path or ""))
        rstem = rname[:-5] if rname.endswith(".json") else rname
        root = _SCPath(QUEUE_ROOT)
        for sid, ent in sorted(links.items()):
            if not isinstance(ent, dict):
                continue
            alias = str(ent.get("alias_ticket") or "").strip()
            ref = str(ent.get("receipt") or "").strip()
            ref_b = os.path.basename(ref)
            if ref_b.endswith(".json"):
                ref_b = ref_b[:-5]
            # 261230 SOURCE_CLOSE_SURGERY: 매칭은 별칭(없으면 원천 ID) 하나만 — 옛 영수증 이름으로 다른 시도를 닫지 않는다
            if alias:
                if tid != alias:
                    continue
            else:
                if tid != sid:
                    continue
            # 261230 SOURCE_CLOSE_SURGERY: 이미 소비된 매핑은 재사용하지 않는다
            if str(ent.get("consumed_at") or "").strip():
                res["held"].append({"ticket": sid, "reason": "already_consumed"})
                continue
            # 261230 SOURCE_CLOSE_SURGERY: 방금 만든 영수증이 매핑된 영수증과 다르면 옛 영수증으로 닫지 않는다
            if rstem and ref_b and rstem != ref_b:
                res["held"].append({"ticket": sid, "reason": "receipt_not_current"})
                continue
            p, meta = _fce._find_source_ticket(_qb, root, sid)
            if not p:
                res["held"].append({"ticket": sid, "reason": "ticket_not_open"})
                continue
            _link_ent = dict(ent)
            if rstem:
                _link_ent["receipt"] = rstem
            ev = _fce.evaluate_source_ticket(sid, str(p), link=_link_ent,
                                             allow_changed=bool(ent.get("allow_changed_files")))
            if not ev.get("ok"):
                res["held"].append({"ticket": sid, "reason": ev.get("reason")})
                continue
            rc, out = _fce._source_close_transition(_qb, root, p, meta, ev, "work_core_source_close", dry_run=False)
            if rc == 0:
                res["closed"].append({"ticket": sid, "alias": ev.get("alias_ticket"),
                                      "receipt": ev.get("receipt_name"), "dest": out.get("dest")})
            else:
                res["held"].append({"ticket": sid, "reason": out.get("reason")})
    except Exception as exc:  # noqa: BLE001
        res["error"] = type(exc).__name__
    return res


def _link_zr_hold(ticket):
    if os.getenv("CORE_LINK_WORK_ZR_READ_V1") != "1":
        return
    import pathlib
    now = time.time()
    state = pathlib.Path(HERMES) / "state"
    errors = (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError)
    # CircuitRecord uses a caller-selected store and target, never infer a global brake.
    target = os.getenv("CORE_LINK_ZR_QUEUE_TARGET")
    store = os.getenv("CORE_LINK_ZR_QUEUE_FILE", "")
    if (os.getenv("CB_HYSTERESIS_V1", "1").strip().lower() not in ("0", "false", "off", "no")
            and target and store.endswith(".json") and pathlib.Path(store).name == store):
        try:
            rec = json.loads((state / store).read_text(encoding="utf-8"))[target]
            field = {"open": "next_probe_at", "half_open": "probe_in_flight_until"}[rec["state"]]
            until = rec[field]
            if rec["name"] == target and type(until) in (int, float) and math.isfinite(until) and until > now:
                return "zr_" + field
        except errors as _e:
            print(f"[work_core] zr circuit record read failed: {type(_e).__name__}: {_e}", file=sys.stderr)
    if not ticket or os.getenv("ZR_CEX_SPLIT_V1", "1").strip() == "0":
        return
    try:
        data = json.loads((state / "zr_completion_exit_bg.json").read_text(encoding="utf-8"))
        row = data["attempts"][ticket.strip()]
        ts = row["ts"]
        delay = float(os.getenv("ZR_CEX_BG_BACKOFF_SEC") or 1800)
        if type(ts) in (int, float) and ts > 0 and 0 <= now - ts < delay < float("inf"):
            if row["ok"] is False:
                return "zr_retry"
            if row["ok"] is True and type(row["rc"]) is int and row["rc"] == 0:
                return "zr_duplicate"
    except FileNotFoundError:
        pass  # 기록 없음 = 보류 없음(정상 상태)
    except errors as _e:
        print(f"[work_core] zr completion record read failed: {type(_e).__name__}: {_e}", file=sys.stderr)


def main():
    # 270101 WORK_CORE_REUSE_CHECK_V1: CLI --check-reuse <keyword_or_name> (읽기 전용 · 쓰기 0)
    _rv_kw = None
    _argv = sys.argv[1:]
    for _i, _a in enumerate(_argv):
        if _a == "--check-reuse":
            _rv_kw = " ".join(x for x in _argv[_i + 1:] if x != "--dry-run").strip()
            break
        if _a.startswith("--check-reuse="):
            _rv_kw = _a.split("=", 1)[1].strip()
            break
    if _rv_kw is not None:
        print(json.dumps(reuse_check_cli(_rv_kw), ensure_ascii=False, indent=2))
        return
    # 270101-P1-RESUME-CHECKPOINT: CLI --checkpoint-selftest (임시 폴더 합성만 · 쓰기 0)
    if "--checkpoint-selftest" in sys.argv[1:]:
        sys.exit(checkpoint_selftest())
    ap = argparse.ArgumentParser(description="Single 5-stage 0-won workflow entrypoint (v3.1)")
    ap.add_argument("--dry-run", action="store_true", help="261227-361 (85): 하위 쓰기·재시작 차단 미리보기")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_in = sub.add_parser("intake")
    p_in.add_argument("--query", default="")
    p_in.add_argument("--ticket", default="")
    p_in.add_argument("--lease-token", default="")
    p_in.add_argument("--artifact", default="")
    p_in.add_argument("--worker", default="", help="호출 일꾼 이름(없으면 진행중 티켓 claimed_by 사용)")
    p_in.add_argument("--paths", nargs="*", default=[], help="대상 파일(있으면 core_lock 충돌·파일 교훈 확인)")
    p_in.add_argument("--dry-run", action="store_true", default=argparse.SUPPRESS, help="261227-361 (85) dry-run 가드")

    p_sr = sub.add_parser("strict-result", help="261228 공공리서치 ROUTER: 엄격 정형 결과 판정 precheck (STRICT_JSON_RESULT_V1 기본 ON · 롤백 0)")
    p_sr.add_argument("--file", default="-", help="원문 JSON 경로 (기본 '-' = 표준입력)")
    p_sr.add_argument("--expected", required=True, help='요청 신원 {"request_id":"..","scope":"..","version":".."}')
    p_sr.add_argument("--fields", required=True, help='payload 필드 타입 {"count":"int","note":"str","ok":"bool"}')
    p_sr.add_argument("--dry-run", action="store_true", default=argparse.SUPPRESS, help="261227-361 (85) dry-run 가드")

    p_cr = sub.add_parser("commit-reconcile", help="261229 COMMIT_RECONCILE_V1: 커밋 후 응답 유실·재시도 원자 정합성 — 격리 자가시험(--selftest) 또는 권위 키 readback(--ticket)")
    p_cr.add_argument("--selftest", action="store_true", help="임시 폴더에서 실제 원자 writer·readback 10경우 시험")
    p_cr.add_argument("--ticket", default="", help="이 티켓의 권위 키 readback")
    p_cr.add_argument("--digest", default="", help="비교할 다이제스트(기본: 티켓 input_rev)")
    p_cr.add_argument("--lease-epoch", type=int, default=None)
    p_cr.add_argument("--dry-run", action="store_true", default=argparse.SUPPRESS, help="261227-361 (85) dry-run 가드")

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
    p_ve.add_argument("--full", action="store_true", help="검증라우터 우회: 대상 유형별 선택 대신 전체 검사 실행(보안·문법 가드는 기본 항상 유지)")
    p_ve.add_argument("--waste-kind", default="", help="261230 WASTE_LOOP_V1: 실제로 겪은 낭비 종류(있을 때만 · 없으면 생략)")
    p_ve.add_argument("--waste-what", default="", help="261230 WASTE_LOOP_V1: 실제로 겪은 낭비 1줄 설명")
    p_ve.add_argument("--waste-saved-est", default="", help="261230 WASTE_LOOP_V1: 아낀 추정치(예: '약 3분', 선택)")
    p_ve.add_argument("--router-plan", default="", help="261231 WORK_CORE_ENFORCE_RO_V1: 라우터 plan JSON 문자열 또는 @파일")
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
    p_run.add_argument("--full", action="store_true", help="검증라우터 우회: 전체 검사 실행")
    p_run.add_argument("--no-llm", action="store_true")
    p_run.add_argument("--exception", action="store_true")
    p_run.add_argument("--heavy-audit", action="store_true")
    p_run.add_argument("--codex-available", action="store_true")
    p_run.add_argument("--notify", action="store_true")
    p_run.add_argument("--waste-kind", default="", help="261230 WASTE_LOOP_V1: 실제로 겪은 낭비 종류(있을 때만 · 없으면 생략)")
    p_run.add_argument("--waste-what", default="", help="261230 WASTE_LOOP_V1: 실제로 겪은 낭비 1줄 설명")
    p_run.add_argument("--waste-saved-est", default="", help="261230 WASTE_LOOP_V1: 아낀 추정치(예: '약 3분', 선택)")
    p_run.add_argument("--router-plan", default="", help="261231 WORK_CORE_ENFORCE_RO_V1: 라우터 plan JSON 문자열 또는 @파일")
    p_run.add_argument("--dry-run", action="store_true", default=argparse.SUPPRESS, help="261227-361 (85) dry-run 가드")

    args = ap.parse_args()
    global _DRY_RUN_ACTIVE
    _DRY_RUN_ACTIVE = bool(getattr(args, "dry_run", False))
    if args.cmd in ("run", "prep") and not dry_run_on():
        reason = _link_zr_hold(args.ticket)
        if reason:
            print(json.dumps({"status": "HOLD", "hold": True, "outcome": "HOLD",
                              "reason": reason, "slot_opened": False}))
            sys.exit(2)
    _rp_raw = str(getattr(args, "router_plan", "") or "").strip()
    if _rp_raw:  # 261231 WORK_CORE_ENFORCE_RO_V1: 명시 라우터 plan 신호(JSON 또는 @파일) → 문맥 보관
        try:
            _rp_txt = (open(os.path.expanduser(_rp_raw[1:]), encoding="utf-8").read()
                       if _rp_raw.startswith("@") else _rp_raw)
            set_ro_plan(json.loads(_rp_txt))
        except Exception as _e:
            print(f"[work_core] router_plan load failed: {type(_e).__name__}: {_e}", file=sys.stderr)
    if not is_enabled():
        print(json.dumps({"ok": True, "bypassed": "rollback_switch_0"}, ensure_ascii=False))
        return

    if args.cmd == "commit-reconcile":
        if args.selftest:
            _cr_st = commit_reconcile_selftest()
            print(json.dumps(_cr_st, ensure_ascii=False, indent=1))
            sys.exit(0 if _cr_st.get("ok") else 1)
        _cr_dg = args.digest or ""
        if not _cr_dg and args.ticket:
            try:
                _cr_dg = str(compute_input_rev(args.ticket, []).get("stable_input_rev") or "")
            except Exception:
                _cr_dg = ""
        _cr_res = commit_reconcile_readback(args.ticket, _cr_dg, lease_epoch=args.lease_epoch)
        print(json.dumps(_cr_res, ensure_ascii=False))
        sys.exit(0 if _cr_res.get("verdict") in ("ABSENT", "EXISTING") else 2)
    if args.cmd == "strict-result":
        try:
            _raw = sys.stdin.buffer.read() if args.file == "-" else open(os.path.expanduser(args.file), "rb").read()
            _exp = json.loads(args.expected)
            _tmap = {"str": str, "int": int, "bool": bool}
            _fn = json.loads(args.fields)
            _fields = {str(k): _tmap[v] for k, v in _fn.items()} if isinstance(_fn, dict) and all(v in _tmap for v in _fn.values()) else None
        except Exception as e:
            print(json.dumps({"ok": False, "error": "bad_args:" + str(e)[:120]}, ensure_ascii=False))
            sys.exit(2)
        _pre = strict_result_precheck(_raw, _exp, _fields)
        print(json.dumps(_pre, ensure_ascii=False))
        if _pre.get("skipped") or _pre.get("accepted"):
            return
        sys.exit(3)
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
        res = stage_intake(args.query, args.ticket, worker=args.worker, paths=args.paths,
                           lease_token=args.lease_token, artifact_path=args.artifact)
        _stg = stage_signal("intake", ticket=args.ticket or args.query, worker=args.worker, res=res, paths=args.paths)
        if _stg:
            res["stage_signal"] = _stg
        print(json.dumps(res, ensure_ascii=False, indent=2))
        if not res.get("ok", True):
            sys.exit(2)
        return
    if args.cmd == "prep":
        res = stage_prep(args.goal, args.ticket, args.paths, no_llm=args.no_llm, artifact_path=args.artifact)
        _autoreuse(res, args.goal or "", args.ticket, args.paths)
        _stg = stage_signal("prep", ticket=args.ticket, res=res, paths=args.paths)
        try:  # 261229-273 work_core.prep 실사용률 계기(얇은 연결 · 롤백 PREP_REUSE_ENFORCE_V1=0)
            from zr_modules import prep_reuse_usage as _pru
            _pru_rec = _pru.record_stage(args.ticket, res, args.paths)
            if isinstance(_pru_rec, dict):
                res["reuse_usage"] = {"decision": _pru_rec.get("decision"), "reused": bool(_pru_rec.get("reused")), "tool_first": True, "reuse_only": bool(_pru_rec.get("reused")), "join_or_wait": not bool(_pru_rec.get("reused"))}
        except Exception:
            pass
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
        _sd_v, _ahint = _cli_verify_precheck(args)
        if _sd_v.get("ok") is not True:
            _sdv_res = {"stage": "verify", "ok": False, "mode": get_mode(), "reason": "input_selfdiag_blocked",
                        "INPUT_SELFDIAG": _sd_v, "missing": _sd_v.get("missing") or [],
                        "hint": _sd_v.get("hint") or "", "MISSING_ARG_HINT": _sd_v.get("hint") or "",
                        "checks": [], "ticket": args.ticket, "outcome": "BLOCKED_VERIFY",
                        "note": _sd_v.get("hint") or ""}
            print(json.dumps(_sdv_res, ensure_ascii=False, indent=2))
            print(_sd_v.get("hint") or "", file=sys.stderr)
            sys.exit(2)
        if _ahint:
            _ahres = {"stage": "verify", "ok": False, "mode": get_mode(), "reason": "missing_arg_hint",
                      "MISSING_ARG_HINT": _ahint, "hint": _ahint, "checks": [], "ticket": args.ticket,
                      "outcome": "BLOCKED_VERIFY", "note": _ahint}
            print(json.dumps(_ahres, ensure_ascii=False, indent=2))
            print(_ahint, file=sys.stderr)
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
            full=bool(getattr(args, "full", False)),
        )
        _wc3_hook("apply_verify", res=res, ticket=args.ticket, target=args.target, paths=list(args.touched or []), artifact=args.artifact)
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
                **({"artifact":args.artifact} if (__import__("os").getenv("HERMES_L6") == "1" and __import__("os").getenv("L6_PHASE") == "1" and __import__("os").getenv("ENV") != "0") else {}),
                "verify": res,
                "status": "READY_TO_CLOSE" if res.get("ok") else "BLOCKED_VERIFY",
            }
            _waste_v = _waste_from_cli(args)   # 261230 WASTE_LOOP_V1: 있을 때만 1칸
            if _waste_v:
                vrep["waste_found"] = _waste_v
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
            if (vrep.get("close") or {}).get("blocked"):
                _cl_reason = str((vrep.get("close") or {}).get("reason") or "PREP_RECEIPT_MISSING")
                vrep["status"] = "BLOCKED_PREP_RECEIPT" if _cl_reason == "PREP_RECEIPT_MISSING" else "BLOCKED_" + _cl_reason
                vrep["outcome"] = "HOLD"
                res["ok"] = False
                res["blocked"] = True
                res["reason"] = _cl_reason
                if isinstance((vrep.get("close") or {}).get("limit_redesign_3q"), dict):
                    vrep["limit_redesign_3q"] = vrep["close"]["limit_redesign_3q"]
            if vrep.get("outcome") == "CANDIDATE_DONE":
                _sc_v = source_close_after_verify(args.ticket, (vrep.get("close") or {}).get("saved") or "")
                if _sc_v.get("enabled"):
                    vrep["source_close"] = _sc_v
                    res["source_close"] = _sc_v
            res["ticket"] = args.ticket
            if vrep.get("bundle"):
                res["bundle"] = vrep["bundle"]
            res["lease_token"] = ltok
            res["outcome"] = vrep["outcome"]
            res["receipt"] = vrep["close"].get("saved")
            res["run_id"] = vrep.get("run_id")
            res["rc"] = vrep.get("rc")
            res["lease_epoch"] = vrep.get("lease_epoch")
            res["artifact_sha256"] = vrep.get("artifact_sha256")
            if isinstance(vrep.get("limit_redesign_3q"), dict):
                res["limit_redesign_3q"] = vrep["limit_redesign_3q"]
        print(json.dumps(res, ensure_ascii=False, indent=2))
        if not res.get("ok"):
            sys.exit(2)
        return

    report = {"ticket": args.ticket, "lease_token": extract_lease_token(args.ticket, args.lease_token), "query": args.query or args.goal or args.ticket}
    _waste_r = _waste_from_cli(args)   # 261230 WASTE_LOOP_V1: 있을 때만 1칸
    if _waste_r:
        report["waste_found"] = _waste_r
    _sd_r, _ahint = _cli_verify_precheck(args)
    if _sd_r.get("ok") is not True:
        report["status"] = "BLOCKED_VERIFY"
        report["reason"] = "input_selfdiag_blocked"
        report["INPUT_SELFDIAG"] = _sd_r
        report["missing"] = _sd_r.get("missing") or []
        report["hint"] = _sd_r.get("hint") or ""
        report["MISSING_ARG_HINT"] = _sd_r.get("hint") or ""
        report["verify"] = {"stage": "verify", "ok": False, "mode": get_mode(), "reason": "input_selfdiag_blocked",
                            "INPUT_SELFDIAG": _sd_r, "missing": _sd_r.get("missing") or [],
                            "hint": _sd_r.get("hint") or "", "checks": [], "note": _sd_r.get("hint") or ""}
        report["outcome"] = "BLOCKED_VERIFY"
        report["close"] = {"stage": "close", "skipped": True, "reason": "input_selfdiag_no_receipt"}
        print(json.dumps(report, ensure_ascii=False, indent=2))
        print(_sd_r.get("hint") or "", file=sys.stderr)
        sys.exit(2)
    if _ahint:
        report["status"] = "BLOCKED_VERIFY"
        report["reason"] = "missing_arg_hint"
        report["MISSING_ARG_HINT"] = _ahint
        report["verify"] = {"stage": "verify", "ok": False, "mode": get_mode(), "reason": "missing_arg_hint",
                            "MISSING_ARG_HINT": _ahint, "hint": _ahint, "checks": [], "note": _ahint}
        report["outcome"] = "BLOCKED_VERIFY"
        report["close"] = {"stage": "close", "skipped": True, "reason": "missing_arg_hint_no_receipt"}
        print(json.dumps(report, ensure_ascii=False, indent=2))
        print(_ahint, file=sys.stderr)
        sys.exit(2)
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

    # 261230 PREP_WARM_AFTER_CLAIM_V1: 선점 직후·intake 앞 — 준비 조회(free_preflight 동기 45초)를 백그라운드로 미리 1회.
    #   intake 와 겹쳐 돌고, stage_prep 는 결과(또는 v11 prep 캐시 영수증)를 받아 서브프로세스를 생략한다.
    #   롤백(1초): PREP_WARM_AFTER_CLAIM_V1=0 → warm 0, 종전처럼 stage_prep 에서 동기 실행.
    if prep_warm_on():
        try:
            # D10_PREP: stage_prep 이 v11 전체 키로 조회하므로 여기서 옛 callsite 재조회(디스크 순회)를 또 하지 않는다.
            # 타이밍은 종전 그대로(intake 앞 warm) — RESUME_OK 경로에서만 아래에서 warm 을 취소한다.
            prep_warm_start(args.goal or report["query"], args.ticket, args.paths, no_llm=args.no_llm,
                            full_miss=d10_prep_on())
        except Exception:
            pass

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
    _dag1_prep = None
    if _dag_stage1_on() and not detect_secret_inputs(report["query"], args.ticket, " ".join(_rpaths or args.paths or [])):
        _dag1_in, _dag1_prep, _dag1_meta = _dag_stage1_parallel_read(
            report["query"], args.goal or report["query"], args.ticket, args.paths,
            intake_paths=(_rpaths or args.paths), lease_token=args.lease_token,
            no_llm=args.no_llm, artifact_path=args.artifact,
        )
        report["intake"] = _dag1_in
        report["dag_stage1"] = _dag1_meta
    else:
        report["intake"] = stage_intake(report["query"], args.ticket, paths=(_rpaths or args.paths),
                                        lease_token=args.lease_token, artifact_path=args.artifact)
    _stg = stage_signal("intake", ticket=args.ticket or report["query"], res=report["intake"], paths=args.paths)
    if _stg:
        report["intake"]["stage_signal"] = _stg
    if _w3_timer:
        _w3_timer.mark("intake")
    _rinfo = report["intake"].get("resume") or {}
    if report["intake"].get("hold"):
        if d10_resume_on():
            try:
                report["checkpoint_plan"] = _d10_plan(args.ticket, _rinfo.get("input_rev") or "", dict(_rinfo, hold=True))
            except Exception as _d10pe:
                report["checkpoint_plan"] = {"error": type(_d10pe).__name__}
        # 261227 IDEA-2 (WORK_CORE_RESUME_STEP_V1): 재개 무결성 HOLD — 새 영수증을 쓰지 않는다(기존 커밋 영수증 보존), 중복 실행 0.
        report["status"] = "HOLD"
        report["hold"] = True
        report["reason"] = report["intake"].get("reason")
        report["outcome"] = "HOLD"
        report["close"] = {"stage": "close", "skipped": True, "reason": "resume_hold_no_receipt"}
        print(json.dumps(report, ensure_ascii=False, indent=2))
        sys.exit(2)
    if flag_on("WORK_CORE_INTAKE_GATE_V1") and (report["intake"].get("blocked") or report["intake"].get("ok") is not True):
        report.update({"status": "BLOCKED_INTAKE", "outcome": "HOLD",
                       "hold": True, "reason": report["intake"].get("reason") or "intake_unverified"})
        report["close"] = {"stage": "close", "skipped": True, "reason": "intake_not_admitted"}
        print(json.dumps(report, ensure_ascii=False, indent=2))
        sys.exit(2)
    # 261229 고립부품2 연결(pre_edit): 파일 경로 순차 잠금(file_path_mutex_queue) + 만료 세대 쓰기 차단(lease_epoch_fence) — 롤백 WC3_WRITE_GATE_V1=0.
    if flag_on("WC3_WRITE_GATE_V1") and _rpaths:
        _wc3_pe = _wc3_hook("pre_edit", target=_rpaths[0], ticket=args.ticket or "", worker=os.environ.get("WORK_CORE_WORKER", ""), paths=_rpaths)
        if _wc3_pe is not None:
            report["wc3_pre_edit"] = _wc3_pe
        if isinstance(_wc3_pe, dict) and _wc3_pe.get("write_blocked"):
            report.update({"status": "HOLD", "hold": True, "outcome": "HOLD",
                           "reason": "wc3_write_blocked:" + str(_wc3_pe.get("block_reason") or ""),
                           "wc3_block_alerts": _wc3_pe.get("alerts") or []})
            report["prep"] = {"stage": "prep", "skipped": True, "reason": "wc3_write_blocked"}
            report["exec"] = {"stage": "exec", "skipped": True, "reason": "wc3_write_blocked", "slot_opened": False}
            report["verify"] = {"stage": "verify", "skipped": True, "ok": False, "reason": "wc3_write_blocked", "checks": []}
            report["close"] = {"stage": "close", "skipped": True, "reason": "wc3_write_blocked_no_receipt"}
            print(json.dumps(report, ensure_ascii=False, indent=2))
            sys.exit(2)
    if _rinfo.get("enabled") and not _rinfo.get("skipped"):
        report["resume"] = _rinfo
        report["committed_step"] = "intake"
        report["input_rev"] = _rinfo.get("input_rev")
        report["input_paths"] = _rinfo.get("input_paths") or []
    _rskip = list(_rinfo.get("skip_steps") or []) if _rinfo.get("verdict") == "RESUME_OK" else []
    _retry_prep = None
    if d10_resume_on():
        if _rinfo.get("prep_proof"):
            try:
                _retry_prep = _d10_retry_prep(_rinfo, args.ticket, args.goal or report["query"],
                                              args.paths, args.no_llm, args.artifact)
            except Exception:
                _retry_prep = None
            if _retry_prep is None:
                # 지뢰 수정: 영수증/진단 로그를 남긴 뒤 종료한다(무기록 sys.exit(2) 금지).
                prep_warm_cancel()
                report.update(status="HOLD", outcome="HOLD", reason="prep_revalidation_required")
                try:
                    report["close"] = stage_close(report, notify=args.notify)
                except Exception as _d10ce:
                    report["close"] = {"stage": "close", "saved": None, "error": type(_d10ce).__name__}
                _resume_log_hold(args.ticket, "prep", dict(_rinfo, reason="prep_revalidation_required"))
                print(json.dumps(report, ensure_ascii=False, indent=2))
                sys.exit(2)
            _rskip = ["prep"]
        try:
            _plan = _d10_plan(args.ticket, _rinfo.get("input_rev") or "", dict(_rinfo, skip_steps=_rskip))
        except Exception as _d10pe:
            _plan = {"error": type(_d10pe).__name__, "skipped_stages": []}
        report["checkpoint_plan"] = _plan
        if _rskip and not set(_rskip).issubset(_plan.get("skipped_stages", [])) and os.getenv("STAGE_CHECKPOINT_V1", "1") == "1":
            # 지뢰 수정: 영수증/진단 로그를 남긴 뒤 종료한다(무기록 sys.exit(2) 금지).
            prep_warm_cancel()
            report.update(status="HOLD", outcome="HOLD", reason="checkpoint_mismatch")
            try:
                report["close"] = stage_close(report, notify=args.notify)
            except Exception as _d10ce:
                report["close"] = {"stage": "close", "saved": None, "error": type(_d10ce).__name__}
            _resume_log_hold(args.ticket, "prep", dict(_rinfo, reason="checkpoint_mismatch"))
            print(json.dumps(report, ensure_ascii=False, indent=2))
            sys.exit(2)
        # 270101-P1-RESUME-CHECKPOINT: 검증 실패로 재개할 때 실제 파일 상태를 먼저 본다 — 이미 반영된 수정은 다시 덮지 않는다.
        if resume_checkpoint_on() and "exec" not in _rskip:
            try:
                _cfs = checkpoint_resume_file_state(args.ticket, _rpaths)
                if _cfs.get("found"):
                    report["checkpoint_file_state"] = _cfs
                    if _cfs.get("block_duplicate_edit"):
                        _rskip = list(_rskip) + ["exec"]
                        report["checkpoint_duplicate_edit_blocked"] = True
            except Exception:
                pass
        if _rskip:
            prep_warm_cancel()  # RESUME_OK(건너뛰기/재검증) 경로 — 앞서 시작한 warm 이 v11 영수증을 덮지 않게 폐기
    if _retry_prep is not None:
        report["prep"] = _retry_prep
    elif "prep" in _rskip:
        # 중단 후 재개: 이미 커밋된 prep 는 다시 돌리지 않는다(중복 실행 0).
        report["prep"] = {"stage": "prep", "skipped": True, "reason": "resume_committed_step",
                          "resumed_from": _rinfo.get("resume_from"), "input_rev": _rinfo.get("input_rev")}
    elif _dag1_prep is not None:
        report["prep"] = _dag1_prep
    else:
        report["prep"] = stage_prep(args.goal or report["query"], args.ticket, args.paths, no_llm=args.no_llm, artifact_path=args.artifact)
    _stg = stage_signal("prep", ticket=args.ticket, res=report["prep"], paths=args.paths)
    if _stg:
        report["prep"]["stage_signal"] = _stg
    if _w3_timer:
        _w3_timer.mark("prep")
    _prep_hold_reason = report["prep"].get("reason")
    if _prep_hold_reason in ("PREFLIGHT_HOLD", "WAIT_EXISTING_EVENT"):
        _close_reason = "wait_existing_event" if _prep_hold_reason == "WAIT_EXISTING_EVENT" else "retry_after_preflight"
        report.update(status="HOLD", hold=True, outcome="HOLD", reason=_prep_hold_reason,
                      exec={"skipped":True,"slot_opened":False}, verify={"skipped":True,"ok":False},
                      close={"skipped":True,"reason":_close_reason})
        print(json.dumps(report, ensure_ascii=False, indent=2))
        sys.exit(2)
    if (report.get("prep") or {}).get("reason") == "PREP_RECEIPT_MISSING":
        report.update({"status": "BLOCKED_PREP_RECEIPT", "hold": True, "outcome": "HOLD",
                       "reason": "PREP_RECEIPT_MISSING"})
        report["exec"] = {"stage": "exec", "skipped": True, "reason": "PREP_RECEIPT_MISSING", "slot_opened": False}
        report["verify"] = {"stage": "verify", "skipped": True, "ok": False, "reason": "PREP_RECEIPT_MISSING", "checks": []}
        report["close"] = stage_close(report, notify=args.notify)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        sys.exit(2)
    _prepass = (report.get("prep") or {}).get("recipe_prepass") or {}
    _dc_run = (report.get("prep") or {}).get("done_criteria") or {}
    if _prepass.get("result_status") == "UNKNOWN":
        # Existing HOLD exit; do not open another worker or claim completion after partial/unknown effects.
        report.update({"status": "HOLD", "hold": True, "outcome": "HOLD",
                       "reason": "prepass_result_unknown", "recovery_phase": "verify"})
        report["exec"] = {"stage": "exec", "skipped": True, "reason": "prepass_result_unknown", "slot_opened": False}
        report["verify"] = {"stage": "verify", "skipped": True, "ok": False, "reason": "prepass_result_unknown", "checks": []}
        report["close"] = stage_close(report, notify=args.notify)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        sys.exit(2)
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
        report["exec"] = stage_exec(args.ticket, exception=args.exception, heavy_audit=args.heavy_audit, codex_available=args.codex_available, prep_res=report.get("prep"))
    if (report.get("exec") or {}).get("reason") == "ENFORCE_RO_BLOCKED":
        # 261231 WORK_CORE_ENFORCE_RO_V1: 실행 입구 차단 — 검증·마감(영수증)으로 넘어가지 않고 HOLD 종료.
        report.update(status="HOLD", hold=True, outcome="HOLD", reason="ENFORCE_RO_BLOCKED")
        report["verify"] = {"stage": "verify", "skipped": True, "ok": False, "reason": "ENFORCE_RO_BLOCKED", "checks": []}
        report["close"] = {"stage": "close", "skipped": True, "reason": "enforce_ro_blocked_no_receipt"}
        if _w3_timer:
            _w3_timer.mark("verify")
        print(json.dumps(report, ensure_ascii=False, indent=2))
        sys.exit(2)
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
        recipe_rc=_prepass.get("rc") if _prepass.get("zero_token_done") and args.artifact else None,
        ticket=args.ticket,
        full=bool(getattr(args, "full", False)),
    )
    _wc3_hook("apply_verify", res=report["verify"], ticket=args.ticket, target=args.target, paths=list(args.touched or []), artifact=args.artifact)
    report["status"] = "READY_TO_CLOSE" if report["verify"].get("ok") is True and not report["verify"].get("skipped") else "BLOCKED_VERIFY"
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
    if (report.get("close") or {}).get("blocked"):
        _cl_reason = str((report.get("close") or {}).get("reason") or "PREP_RECEIPT_MISSING")
        report["status"] = "BLOCKED_PREP_RECEIPT" if _cl_reason == "PREP_RECEIPT_MISSING" else "BLOCKED_" + _cl_reason
        report["hold"] = True
        report["outcome"] = "HOLD"
        report["reason"] = _cl_reason
        if isinstance((report.get("close") or {}).get("limit_redesign_3q"), dict):
            report["limit_redesign_3q"] = report["close"]["limit_redesign_3q"]
    if report.get("outcome") == "CANDIDATE_DONE":
        try:
            _sc_r = source_close_after_verify(args.ticket, (report.get("close") or {}).get("saved") or "")
            if _sc_r.get("enabled"):
                report["source_close"] = _sc_r
        except Exception:
            pass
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
    if report.get("outcome") != "CANDIDATE_DONE" or report["verify"].get("ok") is not True or report["verify"].get("skipped"):
        sys.exit(2)



def _d10_retry_prep(info, ticket, goal, paths, no_llm, artifact):
    # Pure preparation only. Revalidate authority and current safety evidence.
    proof = info.get("prep_proof")
    if not proof or info.get("verdict") != "RESUME_OK" or artifact or not v11_prep_on():
        return None
    if detect_secret_inputs(goal, ticket, " ".join(paths or [])) or detect_locked_paths(paths):
        return None
    checked = v11_prep_lookup(goal, ticket, paths, no_llm)
    if (checked.get("decision") != "PREP_REUSE" or checked.get("lock_state") != "NOT_REQUESTED"
            or checked.get("artifact_sha") != proof or not checked.get("slot_pack")):
        return None
    dc = evaluate_done_criteria(ticket, goal, paths)
    if dc.get("stale_basis") or dc.get("already_resolved"):
        return None
    row = dict(stage="prep", ok=True, skipped=True, reason="resume_verified_prep", rc=0,
               has_output=True, artifact_ok=True, locked_paths=[], done_criteria=dc,
               slot_pack=checked["slot_pack"][:2000], recipe_prepass={},
               v11_prep={k: v for k, v in checked.items() if k != "slot_pack"})
    if prep_receipt_gate_on():
        row["prep_receipt"] = prep_receipt_scan()
    row["prep_receipt_gate"] = prep_receipt_gate_check(ticket=ticket, prep_res=row)
    if row["prep_receipt_gate"].get("blocked"):
        return None
    return row


def _d10_plan(ticket, rev, prior):
    # Consume the existing authority proof, never promote a partial execution.
    steps = prior.get("skip_steps", []) if prior.get("verdict") == "RESUME_OK" else []
    evidence = {s: dict(input_sha=rev, status="DONE") for s in ["intake", *steps]}
    if prior.get("hold"):
        evidence["prep"] = dict(input_sha=rev, status="HOLD")
    return wc_checkpoint_resume_plan(ticket, rev, evidence=evidence)


def wc_checkpoint_resume_plan(ticket_id: str, input_sha: str, db_path: str | None = None, *, evidence=None) -> dict:
    """R2 과제 3: 단계별 체크포인트 이어달리기 조회 (롤백: STAGE_CHECKPOINT_V1=0)."""
    from zr_modules.stage_checkpoint_v1 import StageCheckpointStore
    if evidence is not None:
        class Receipts(StageCheckpointStore):
            # __init__ 생략: resume_plan 은 모듈함수 checkpoint_enabled() 와 self.get_checkpoints() 만 쓴다
            # (self.db_path/self._lock/_connect 미참조 — 라이브 stage_checkpoint_v1.py 원문 확인).
            def __init__(self):
                pass
            def get_checkpoints(self, tid):
                return evidence if tid == ticket_id else {}
        return Receipts().resume_plan(ticket_id, current_input_sha=input_sha)
    return StageCheckpointStore(db_path).resume_plan(ticket_id, current_input_sha=input_sha)

_bind_extracted_work_core_modules()



# ══════════════════ 261231 GEMINI NEON ARCH R3: 통합 매니페스트·단일 배정 점수표·Hermes 오버레이 ══════════════════
#   새 프레임워크 없이 기존 work_core.py 에 3개 경량 관리 서브커맨드를 내장한다.
#   1초 롤백: NEON_ARCH_R3=0 또는 ENV=0 (delete=0).
NEON_SYSTEMD_UNITS = (
    "timer-hub-core038-3m.service",
    "timer-hub-core038-15m.service",
    "timer-hub-core038-1h.service",
    "timer-hub-core038-daily.service",
    "muse4-worker.service",
    "hermes-worker.service",
    "hermes-llm-proxy.service",
)
NEON_LEGACY_DROPINS = (
    "timer-hub-core038-daily.service.d/70-d10-neon.conf",
    "hermes-llm-proxy.service.d/70-d10-t4t5.conf",
)


def neon_r3_enabled(pillar_env=None):
    if os.getenv("ENV", "").strip() == "0":
        return False
    if os.getenv("NEON_ARCH_R3", "1").strip() == "0":
        return False
    if pillar_env and os.getenv(pillar_env, "1").strip() == "0":
        return False
    return True


def neon_parse_manifest_env(manifest_path):
    """단일 선언형 런타임 매니페스트(config/d10_switches.env) 파싱."""
    out = {}
    with open(manifest_path, "r", encoding="utf-8") as f:
        for raw in f:
            line = raw.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def neon_manifest_render_dropins(manifest_path="/home/fred9303/.hermes/config/d10_switches.env"):
    """7개 systemd 유닛에 동일한 1장 드롭인(71-d10-switches.conf) 생성 + 옛 개별 드롭인 .bak 격리 계획(delete=0)."""
    if not neon_r3_enabled("NEON_R3_MANIFEST"):
        return {"rollback": True, "units": {}, "legacy_quarantine": []}
    body = (
        "# Auto-generated by Gemini Neon Arch R3 single declarative manifest\n"
        "# Canonical source: %s\n"
        "# 1-second rollback: set NEON_ARCH_R3=0 or ENV=0 in canonical file -> systemctl --user daemon-reload\n"
        "[Service]\n"
        "EnvironmentFile=%s\n" % (manifest_path, manifest_path)
    )
    units = {}
    for u in NEON_SYSTEMD_UNITS:
        units["%s.d/71-d10-switches.conf" % u] = body
    quarantine = [{"from": d, "to": d + ".bak.neon_r3", "delete": False} for d in NEON_LEGACY_DROPINS]
    return {"rollback": False, "manifest_path": manifest_path, "units": units, "legacy_quarantine": quarantine}


def neon_manifest_render_rollback(manifest_path="/home/fred9303/.hermes/config/d10_switches.env"):
    """1초 롤백 스크립트 생성(delete=0)."""
    return (
        "# 1초 롤백 (ENV=0 또는 NEON_ARCH_R3=0)\n"
        "sed -i 's/^NEON_ARCH_R3=1/NEON_ARCH_R3=0/' %s\n"
        "systemctl --user daemon-reload\n"
        "systemctl --user restart hermes-worker.service muse4-worker.service hermes-llm-proxy.service\n"
        % manifest_path
    )


def neon_check_pid_drift(manifest_path, pid_env_map=None):
    """단일 매니페스트 대비 실행 중 프로세스(PID) 환경변수 드리프트를 감지한다."""
    if not neon_r3_enabled("NEON_R3_MANIFEST"):
        return {"ok": True, "rollback": True, "drifts": []}
    expected = neon_parse_manifest_env(manifest_path)
    tracked_prefixes = ("D10_", "NEON_", "L5_", "STRICT_", "WORKERS_REGISTRY_")
    tracked_keys = [k for k in expected if k.startswith(tracked_prefixes)]
    drifts = []
    for pid, env_dict in sorted((pid_env_map or {}).items()):
        mismatches = []
        for k in tracked_keys:
            actual = env_dict.get(k)
            if actual != expected[k]:
                mismatches.append({"key": k, "expected": expected[k], "actual": actual})
        if mismatches:
            drifts.append({"pid": pid, "mismatch_count": len(mismatches), "mismatches": mismatches})
    return {"ok": len(drifts) == 0, "tracked_key_count": len(tracked_keys), "drift_pid_count": len(drifts), "drifts": drifts}


def neon_assign_score_table(candidates, active_in_progress=None, max_session_kernels=None, worker_loads=None, max_in_progress=None):
    """Pillar 3: 진행중 20건 경합·중복 프리플라이트·max_session_kernels: 4 충돌 방지용 단일 배정 점수표.

    candidates: list of dict {ticket_id, worker_id, priority(1..5), target_paths(list), ewma_min(float), retry_count(int)}
    active_in_progress: list of dict {ticket_id, worker_id, target_paths(list), kernel_active(bool)}
    """
    if not neon_r3_enabled("NEON_R3_SCHED"):
        return {"rollback": True, "admitted": list(candidates or []), "deferred": []}
    cap_k = int(max_session_kernels if max_session_kernels is not None else os.getenv("NEON_MAX_SESSION_KERNELS", "4"))
    cap_ip = int(max_in_progress if max_in_progress is not None else os.getenv("NEON_MAX_IN_PROGRESS", "20"))
    active = list(active_in_progress or [])
    loads = dict(worker_loads or {})
    active_kernels = sum(1 for a in active if a.get("kernel_active", True))
    held_paths = {}
    for a in active:
        tid_a = str(a.get("ticket_id") or "")
        for tp in (a.get("target_paths") or []):
            held_paths[str(tp)] = tid_a

    scored = []
    deferred = []
    for c in (candidates or []):
        tid = str(c.get("ticket_id") or "")
        wid = str(c.get("worker_id") or "free_worker_primary")
        tpaths = [str(x) for x in (c.get("target_paths") or [])]
        conflict_holder = next((held_paths[tp] for tp in tpaths if tp in held_paths), "")
        if conflict_holder:
            deferred.append({"ticket_id": tid, "worker_id": wid, "admit": False, "reason": "target_conflict:%s" % conflict_holder})
            continue
        prio = int(c.get("priority", 3) or 3)
        wload = int(loads.get(wid, 0) or 0)
        ewma = float(c.get("ewma_min", 5.0) or 5.0)
        retries = int(c.get("retry_count", 0) or 0)
        score = round(prio * 100.0 - wload * 25.0 - ewma * 2.0 - retries * 15.0, 2)
        scored.append({"ticket_id": tid, "worker_id": wid, "score": score, "target_paths": tpaths})

    scored.sort(key=lambda x: (-x["score"], x["ticket_id"]))
    admitted = []
    cur_k = active_kernels
    cur_ip = len(active)
    claimed_paths = set(held_paths.keys())
    for item in scored:
        if cur_k >= cap_k:
            deferred.append({**item, "admit": False, "reason": "kernel_cap_reached:%d/%d" % (cur_k, cap_k)})
            continue
        if cur_ip >= cap_ip:
            deferred.append({**item, "admit": False, "reason": "in_progress_cap_reached:%d/%d" % (cur_ip, cap_ip)})
            continue
        overlap = [tp for tp in item["target_paths"] if tp in claimed_paths]
        if overlap:
            deferred.append({**item, "admit": False, "reason": "batch_target_conflict:%s" % overlap[0]})
            continue
        claimed_paths.update(item["target_paths"])
        cur_k += 1
        cur_ip += 1
        admitted.append({**item, "admit": True, "reason": "ok"})

    return {
        "rollback": False,
        "max_session_kernels": cap_k,
        "max_in_progress": cap_ip,
        "active_kernels_before": active_kernels,
        "active_kernels_after": cur_k,
        "admitted": admitted,
        "deferred": deferred,
    }


def neon_parse_hermes_git_status(status_txt_path):
    """Pillar 5: meta/hermes_agent_git_status.txt 를 파싱해 추적 수정(M)과 미추적(??) 목록을 분리한다."""
    from pathlib import Path as _NeonPath
    txt = _NeonPath(status_txt_path).read_text(encoding="utf-8")
    version = "unknown"
    modified = []
    untracked = []
    diffstat = ""
    for line in txt.splitlines():
        if line.startswith("# "):
            version = line[2:].strip()
        elif line.startswith(" M ") or line.startswith("M  "):
            modified.append(line[3:].strip())
        elif line.startswith("?? "):
            untracked.append(line[3:].strip())
        elif "files changed" in line:
            diffstat = line.strip()
    return {
        "hermes_version": version,
        "tracked_modified": modified,
        "untracked_local": untracked,
        "diffstat": diffstat,
    }


def neon_build_hermes_overlay_plan(status_txt_path, overlay_dir):
    """Pillar 5: hermes-agent 로컬 수정(33~42줄) + 미추적 30건 외부 오버레이/패치셋 분리 생성기(delete=0)."""
    if not neon_r3_enabled("NEON_R3_HERMES_OVERLAY"):
        return {"rollback": True, "overlay_dir": str(overlay_dir)}
    parsed = neon_parse_hermes_git_status(status_txt_path)
    from pathlib import Path as _NeonPath
    out_dir = _NeonPath(overlay_dir)
    patches_dir = out_dir / "patches"
    patches_dir.mkdir(parents=True, exist_ok=True)
    patch_entries = []
    for idx, rel in enumerate(parsed["tracked_modified"], 1):
        pname = "%04d-%s.patch" % (idx, rel.replace("/", "_").replace(".py", ""))
        pfile = patches_dir / pname
        stub = (
            "# Neon R3 Hermes External Overlay Patch Slot\n"
            "# Base: hermes-agent %s | Target: %s\n"
            "# Capture live diff: git -C ~/.hermes/hermes-agent diff -- %s > %s\n"
            "# Dry-run before upgrade: git -C ~/.hermes/hermes-agent apply --check %s\n"
            % (parsed["hermes_version"], rel, rel, pfile.name, pfile.name)
        )
        pfile.write_text(stub, encoding="utf-8", newline="\n")
        patch_entries.append({
            "index": idx,
            "target": rel,
            "patch_file": "patches/" + pname,
            "sha256": hashlib.sha256(stub.encode("utf-8")).hexdigest(),
        })
    manifest = {
        "schema": "neon.hermes.overlay.v1",
        "hermes_version": parsed["hermes_version"],
        "diffstat": parsed["diffstat"],
        "delete_count": 0,
        "upgrade_loss_risk_pct": 0,
        "rollback_env": "NEON_R3_HERMES_OVERLAY=0",
        "tracked_patches": patch_entries,
        "untracked_local_files": parsed["untracked_local"],
        "untracked_count": len(parsed["untracked_local"]),
    }
    mpath = out_dir / "OVERLAY_MANIFEST.json"
    mpath.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8", newline="\n")
    return manifest


def neon_verify_hermes_overlay(overlay_dir):
    """오버레이 매니페스트와 패치 파일 SHA-256 무결성을 검증한다(변조 시 fail-closed)."""
    from pathlib import Path as _NeonPath
    out_dir = _NeonPath(overlay_dir)
    mpath = out_dir / "OVERLAY_MANIFEST.json"
    if not mpath.is_file():
        return {"ok": False, "reason": "manifest_missing"}
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    for entry in manifest.get("tracked_patches") or []:
        pf = out_dir / entry["patch_file"]
        if not pf.is_file():
            return {"ok": False, "reason": "patch_missing:" + entry["patch_file"]}
        actual_sha = hashlib.sha256(pf.read_bytes()).hexdigest()
        if actual_sha != entry["sha256"]:
            return {"ok": False, "reason": "patch_sha_mismatch:" + entry["patch_file"]}
    return {"ok": True, "tracked_patches": len(manifest.get("tracked_patches") or []), "untracked_count": manifest.get("untracked_count", 0)}


if __name__ == "__main__":
    main()
