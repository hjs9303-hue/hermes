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
    except Exception:
        pass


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
    # Reuse only a proven step; legacy partial effects require readback, not an automatic re-execution.
    if phase == "verify":
        res.update({"verdict": "RESUME_OK", "reason": "reverify_unproven_commit",
                    "next_step": "verify", "skip_steps": []})
    elif prev_step == "intake" and not pd.get("exec") and not pd.get("prep"):
        res.update({"verdict": "FRESH", "reason": "prior_intake_only"})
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


def choose_worker(requires_heavy_audit=False, codex_available=False, today_iso=""):
    day = today_iso or datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d")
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


def _gitleaks_fast_on():
    return flag_on(_GITLEAKS_FAST_FLAG)


def _gitleaks_bin_id(exe):
    try:
        st = os.stat(exe)
        return "%s:%d:%d" % (exe, st.st_size, st.st_mtime_ns)
    except Exception:
        return ""


def _gitleaks_cfg_id():
    # work_core 는 --config 없이 기본 규칙만 쓴다. env 로 설정이 바뀌면 캐시 키도 달라진다.
    return "|".join(str(os.getenv(k, "")) for k in ("GITLEAKS_CONFIG", "GITLEAKS_CONFIG_TOML"))


def _gitleaks_cache_load(path):
    try:
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _gitleaks_cache_store(path, key, entry):
    import fcntl
    try:
        with open(path + ".lock", "a") as lk:
            fcntl.flock(lk.fileno(), fcntl.LOCK_EX)
            try:
                cur = _gitleaks_cache_load(path)
                cur[key] = entry
                if len(cur) > _GITLEAKS_CACHE_MAX:
                    old = sorted(cur, key=lambda k: float((cur.get(k) or {}).get("ts") or 0))
                    for k in old[: len(cur) - _GITLEAKS_CACHE_MAX]:
                        cur.pop(k, None)
                tmp = "%s.tmp.%d" % (path, os.getpid())
                with open(tmp, "w", encoding="utf-8") as fh:
                    json.dump(cur, fh, ensure_ascii=False)
                os.replace(tmp, path)
            finally:
                fcntl.flock(lk.fileno(), fcntl.LOCK_UN)
        return True
    except Exception:
        return False


def _gitleaks_verify_one(gitleaks_exe, ep):
    """verify 대상 1개 gitleaks 검사. GITLEAKS_FAST_V1=1 이면 동일 입력의 깨끗한(rc=0) 결과는 캐시에서 되살린다."""
    if not _gitleaks_fast_on():
        out, err, rc = run_cmd([gitleaks_exe, "detect", "--no-git", "--source", ep, "--exit-code", "1"], timeout=25)
        return {"tool": "gitleaks", "target": ep, "rc": rc, "ok": is_rc_zero(rc), "tail": (out or err)[-250:]}
    key = sha = bin_id = cfg_id = ""
    try:
        if os.path.isfile(ep) and os.path.getsize(ep) <= 32 * 1024 * 1024:
            h = hashlib.sha256()
            with open(ep, "rb") as fh:
                for chunk in iter(lambda: fh.read(1024 * 1024), b""):
                    h.update(chunk)
            sha = h.hexdigest()
            key = (ep if os.path.isabs(ep) else os.path.join(os.getcwd(), ep)) + "|" + os.path.realpath(ep)
            bin_id = _gitleaks_bin_id(gitleaks_exe)
            cfg_id = _gitleaks_cfg_id()
            if key and bin_id:
                cur = _gitleaks_cache_load(_GITLEAKS_CACHE_FILE)
                ent = cur.get(key) if isinstance(cur, dict) else None
                if (isinstance(ent, dict) and ent.get("sha") == sha and ent.get("bin") == bin_id
                        and ent.get("cfg") == cfg_id and ent.get("rc") == 0):
                    return {"tool": "gitleaks", "target": ep, "rc": 0, "ok": True, "tail": str(ent.get("tail") or "")}
    except Exception:
        pass
    out, err, rc = run_cmd([gitleaks_exe, "detect", "--no-git", "--source", ep, "--exit-code", "1"], timeout=25)
    tail = (out or err)[-250:]
    if is_rc_zero(rc) and key and sha and bin_id:
        try:
            _gitleaks_cache_store(_GITLEAKS_CACHE_FILE, key, {
                "sha": sha, "bin": bin_id, "cfg": cfg_id, "rc": 0, "tail": tail,
                "ts": time.time(), "size": os.path.getsize(ep)})
        except Exception:
            pass
    return {"tool": "gitleaks", "target": ep, "rc": rc, "ok": is_rc_zero(rc), "tail": tail}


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


# ══════════════════ 261228 VERIFY_ROUTE_FIX: 검증 오탐 2곳 최소 델타 ══════════════════
#  ① 콤마 경로 목록(…/a.py,…/b.py)·없는 파일(.md/.py 등)을 서빙 URL 라우트로 오인해
#     ui_dynamic_gate 404 로 실패하던 분기 → _ui_verify_route_target() 이 True 인 것만 라우트.
#  ② ui_dynamic_gate 의 Page.goto 일시 타임아웃(부하)은 1회만 다시 시도(타임아웃 상향) + 안내(hint).
#  롤백: WORK_CORE_VERIFY_ROUTE_FIX_V1=0 (①) · WORK_CORE_UI_GOTO_RETRY_V1=0 (②)
_UI_VERIFY_ROUTE_EXTS = (".html", ".htm")
_UI_VERIFY_ROUTE_BLOCKED_HEAD = ("tmp", "var", "home", "mnt", "etc", "usr", "opt", "proc", "dev", "run")


def _ui_verify_route_fix_on():
    return os.getenv("WORK_CORE_VERIFY_ROUTE_FIX_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _ui_gate_goto_retry_on():
    return os.getenv("WORK_CORE_UI_GOTO_RETRY_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _ui_verify_route_target(tgt, ep=""):
    """검증 대상이 '서빙 URL 라우트'(/music · /collab.html)인지 판정. 로컬 파일 경로·콤마 목록은 False."""
    s = str(tgt or "").strip()
    path = ep or os.path.expanduser(s)
    if not s.startswith("/") or os.path.exists(path):
        return False
    if not _ui_verify_route_fix_on():
        return True  # 롤백: 예전 그대로 (startswith('/') and not exists)
    if "," in s or any(ch in s for ch in (" ", "\t", "\n")):
        return False
    low = s.split("?", 1)[0].split("#", 1)[0].lower()
    head = low.lstrip("/").split("/", 1)[0]
    if head in _UI_VERIFY_ROUTE_BLOCKED_HEAD:
        return False
    m = re.search(r"\.([a-z0-9]{1,8})$", low)
    if m and ("." + m.group(1)) not in _UI_VERIFY_ROUTE_EXTS:
        return False  # .md/.py/.json/.txt 같은 파일 확장자 → 라우트 아님
    return True


def _ui_gate_goto_timeout(out, err, rc):
    """ui_dynamic_gate 결과가 접속(goto) 타임아웃 실패인지 — 문구 기반 판별."""
    if is_rc_zero(rc):
        return False
    blob = str(out or "") + "\n" + str(err or "")
    if "Timeout" not in blob:
        return False
    return ("Page.goto" in blob) or ("접속실패" in blob)


def _ui_gate_retry_goto_ms():
    try:
        cur = int(os.getenv("UI_DYNAMIC_GATE_GOTO_MS") or 7000)
    except ValueError:
        cur = 7000
    try:
        want = int(os.getenv("WORK_CORE_UI_GOTO_RETRY_MS") or 15000)
    except ValueError:
        want = 15000
    return max(cur, want)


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
            if computed.get("stable_input_rev"):
                report.setdefault("stable_input_rev", computed["stable_input_rev"])
                report.setdefault("files_sha256", computed["files_sha256"])
        elif not rev.startswith("sha256:"):
            report["input_rev"] = "sha256:" + rev.lower()
        # 261228 BUNDLE3 #3b: input_rev 가 이미 있어도 대상 파일 sha 증거는 남긴다(완료출구 SHA 재검증 입력).
        if not report.get("files_sha256"):
            _ev_paths = [p for p in (report.get("input_paths") or []) if str(p or "").strip()]
            if not _ev_paths:  # 3c: 검증 대상(target_hashes → checks[].target)에서 증거 경로를 모은다
                _ev_paths = [str(k) for k in ((report.get("verify") or {}).get("target_hashes") or {}) if str(k or "").strip()]
            if not _ev_paths:
                for _c in ((report.get("verify") or {}).get("checks") or []):
                    if isinstance(_c, dict) and isinstance(_c.get("target"), str) and _c["target"].strip() \
                            and _c["target"] not in _ev_paths:
                        _ev_paths.append(_c["target"])
            _ev_paths = [p for p in _ev_paths if isinstance(p, str) and os.path.isabs(p) and os.path.isfile(p)]
            if _ev_paths:
                _ev_rev = compute_input_rev(report.get("ticket") or report.get("query") or "", _ev_paths)
                if _ev_rev.get("stable_input_rev"):
                    report.setdefault("stable_input_rev", _ev_rev["stable_input_rev"])
                    report.setdefault("files_sha256", _ev_rev["files_sha256"])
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
        # ④ artifact_sha256 — 261228 WORKCORE_COVERAGE_V1: 검증 결과 해시와 다른 필드·다른 source 로 가른다
        art = str(report.get("artifact_sha256") or "").strip()
        if coverage_v1_on():
            report["verify_result_digest"] = _in_toto_output_digest(report)
            report["verify_result_digest_source"] = "verify_result_sha256"
            if not _IN_TOTO_SHA_RE.match(art):
                # 산출물 해시가 없을 때 검증 결과 해시를 artifact_sha256 에 대신 채우지 않는다
                report["artifact_sha256"] = ""
                report["artifact_sha256_source"] = "none"
        else:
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
        # 261228 CODEPACK-5: 완성된 영수증만 공유 — 임시파일에 다 쓴 뒤 교체(쓰는 중 부분읽기 차단)
        tmp = "%s.tmp.%d" % (p, os.getpid())
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(stamped, ensure_ascii=False, indent=2) + "\n")
        try:
            os.chmod(tmp, stat.S_IMODE(os.stat(p).st_mode))
        except Exception:
            pass
        os.replace(tmp, p)
        return True
    except Exception:
        return False


def classify_outcome(report):
    """4-state contract: CANDIDATE_DONE | NEED_AI | HOLD | FAIL"""
    if report.get("status") == "BLOCKED_SECRET_INPUT":
        return "FAIL"
    if ((report.get("prep") or {}).get("reason") == "PREP_RECEIPT_MISSING"
            or (report.get("close") or {}).get("reason") == "PREP_RECEIPT_MISSING"):
        return "HOLD"
    if (report.get("close") or {}).get("reason") == "LIMIT_REDESIGN_3Q_MISSING":
        return "HOLD"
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
    if coverage_v1_on():
        for _c in (verify.get("checks") or []):
            if isinstance(_c, dict) and _c.get("tool") == "coverage_all_targets" and _c.get("ok") is False:
                return "HOLD"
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


# ══════════════════ 261228 WORK_CORE_ROUTER5_V1: 5단 얇은 라우터코어 (조사→스킬→스크립트→LLM프록시→검증) ══════════════════
#  기존 work_core·core_kit·skill_router·zero_script_router·조사지도를 "새 코어 없이" 얇게 연결만 한다.
#  롤백(1초):
#    WORK_CORE_ROUTER5_V1=0 → 5단 라우터 전부 비활성(기존 intake/verify 출력·동작 그대로).
#    RESEARCH_ROUTER_V1=0   → 조사라우터만 비활성(재조사 스킵·reused_advice 없음).
#    VERIFY_ROUTER_V1=0     → 검증라우터만 비활성(대상 유형별 선택 검사 없이 기존 검사 그대로).
#    ROUTER5_ADVICE_V1=0 / ROUTER5_FTS_V1=0 / ROUTER5_SKILL_V1=0 / ROUTER5_SCRIPT_V1=0 / ROUTER5_PROXY_PROBE_V1=0 / ROUTER5_LEDGER_V1=0
#    WORK_CORE_ROUTER5_SYNC_V1=0 → ROUTER5_SAFE_SCRIPTS 3종 고정(allowlist 정본 동기화 끔)
ROUTER5_MASTER_FLAG = "WORK_CORE_ROUTER5_V1"
ROUTER5_RESEARCH_FLAG = "RESEARCH_ROUTER_V1"
ROUTER5_VERIFY_FLAG = "VERIFY_ROUTER_V1"
ROUTER5_PATH = ("research", "skill", "script", "llm_proxy", "verify")
ROUTER5_SAFE_SCRIPTS_BASE = frozenset({"hq_guard_lint", "skill_bug_scan", "app_boundary_lint"})
ROUTER5_SAFE_SCRIPTS = ROUTER5_SAFE_SCRIPTS_BASE  # 폴백(정본 import 실패·롤백 시)
ROUTER5_SYNC_FLAG = "WORK_CORE_ROUTER5_SYNC_V1"


def router5_safe_scripts():
    """261228 ROUTER5_SYNC: allowlist 정본 zero_script_router.SAFE_ALLOWLIST 를 동적 import(실패 시 기존 3종 폴백).
    1초 롤백: WORK_CORE_ROUTER5_SYNC_V1=0 → 하드코딩 3종(ROUTER5_SAFE_SCRIPTS_BASE) 그대로."""
    if not flag_on(ROUTER5_SYNC_FLAG):
        return ROUTER5_SAFE_SCRIPTS_BASE
    mod = _router5_load_module("zero_script_router")
    try:
        src = getattr(mod, "SAFE_ALLOWLIST", None) if mod is not None else None
        if src:
            names = frozenset(str(x) for x in src if isinstance(x, str) and x.strip())
            if names:
                return names
    except Exception:
        pass
    return ROUTER5_SAFE_SCRIPTS_BASE
ROUTER5_LEDGER_PATH_DEFAULT = os.path.join(STATE, "router5_ledger.jsonl")
ROUTER5_VERIFY_CATEGORIES = ("ui", "python", "db_sql", "config_doc", "other")
_UI_EXTS = (".html", ".htm", ".css", ".js", ".mjs", ".cjs", ".jsx", ".ts", ".tsx", ".vue")
_DB_SQL_EXTS = (".sql", ".ddl", ".db", ".sqlite", ".sqlite3", ".duckdb")
_DOC_EXTS = (".md", ".txt", ".rst", ".adoc")
_CONFIG_EXTS = (".json", ".yml", ".yaml", ".toml", ".ini", ".cfg", ".conf", ".service", ".timer",
                ".sh", ".bash", ".env", ".xml", ".csv", ".tsv")
_ROUTED_CHECKS = {
    "ui": ("ui_gate(ui_dynamic_gate|ui_unmapped_fallback)", "gitleaks"),
    "python": ("py_compile", "qa_ratchet_ast_fast", "secret_scan_incremental_cache", "gitleaks"),
    "db_sql": ("db_quick_check|sql_lite_syntax", "db_bug_scan", "gitleaks"),
    "config_doc": ("config_syntax|doc_nonempty|shell_syntax", "gitleaks"),
    "other": ("file_nonempty", "gitleaks"),
}


def router5_on(specific_flag=None):
    """5단 라우터 스위치. WORK_CORE_ROUTER5_V1=0 전체 롤백, specific_flag=0 개별 롤백."""
    if not flag_on(ROUTER5_MASTER_FLAG):
        return False
    if specific_flag and not flag_on(specific_flag):
        return False
    return True


def _router5_max_age_h():
    try:
        return float(os.environ.get("RESEARCH_ROUTER_MAX_AGE_H", "168") or 168)
    except Exception:
        return 168.0


def _router5_remote_path(s):
    """NAS 등 원격 경로 — stat/realpath 금지(느린 CIFS 대기·인우 경로 접근 차단)."""
    t = str(s or "")
    return t.startswith("/mnt/") or t.startswith("//") or t.startswith("\\\\") or t.startswith("nas:")


def _router5_norm_paths(paths):
    out = []
    for p in (paths or []):
        s = str(p or "").strip()
        if not s or _router5_remote_path(s):
            continue
        if s.startswith("/") and "/" not in s[1:]:
            continue  # '/music' 같은 서빙 라우트 문자열은 파일 해시 대상 아님
        ep = os.path.expanduser(s)
        try:
            ep = os.path.realpath(ep)
        except Exception:
            continue
        if ep not in out:
            out.append(ep)
    return sorted(out)


def _router5_target_hashes(paths):
    """대상 파일별 현재 sha256 — 재사용 판정의 '현재 해시/버전' 근거(없는 파일·라우트 문자열 제외)."""
    out = {}
    for p in _router5_norm_paths(paths):
        if os.path.isfile(p):
            out[p] = _resume_file_sha(p)
    return out


def _router5_run_bounded(fn, timeout):
    """보조 조회(과거 자문·FTS)가 느려도 intake 를 막지 않도록 데몬 스레드로 시간 제한."""
    import threading
    box = {}

    def _target():
        try:
            box["value"] = fn()
        except Exception as e:  # noqa: BLE001 — 보조 조회 실패는 조용한 폴백
            box["error"] = type(e).__name__ + ":" + str(e)[:120]

    th = threading.Thread(target=_target, daemon=True)
    th.start()
    try:
        th.join(max(0.05, float(timeout or 0.05)))
    except Exception:
        return None, "join_failed"
    if th.is_alive():
        return None, "timeout"
    if "error" in box:
        return None, box["error"]
    return box.get("value"), ""


def _router5_load_module(name):
    """scripts/<name>.py 로컬 모듈 지연 import(실패는 None — 조용한 폴백)."""
    try:
        mod = sys.modules.get(name)
        if mod is not None and getattr(mod, "__file__", "") and len(sys.modules[name].__file__ or "") > 0:
            return mod
    except Exception:
        pass
    try:
        if SCRIPTS not in sys.path:
            sys.path.insert(0, SCRIPTS)
        import importlib
        return importlib.import_module(name)
    except Exception:
        return None


# ---------- 조사라우터: 조사지도(색인·research FTS·find_advice) + work_core_runs 검증 영수증 ----------
def _router5_advice_lookup(query):
    """core_kit.find_advice(과거 자문 색인) — 네트워크/DB 지연이 있어도 시간 제한 후 조용히 빈 값."""
    if not flag_on("ROUTER5_ADVICE_V1"):
        return {"ok": False, "skipped": True, "reason": "ROUTER5_ADVICE_V1=0", "count": 0, "hits": []}
    q = str(query or "").strip()
    if not q:
        return {"ok": True, "count": 0, "hits": []}
    try:
        timeout = float(os.environ.get("ROUTER5_ADVICE_TIMEOUT", "0.8") or 0.8)
    except Exception:
        timeout = 0.8

    def _call():
        if SCRIPTS not in sys.path:
            sys.path.insert(0, SCRIPTS)
        import zr_modules.core_kit as _ck
        return _ck.find_advice(q, limit=3)

    val, err = _router5_run_bounded(_call, timeout)
    if err:
        return {"ok": False, "error": err, "count": 0, "hits": [], "source": "advice_recycle"}
    if isinstance(val, dict):
        hits = val.get("hits") or []
        return {"ok": bool(val.get("ok", True)), "count": len(hits), "hits": hits[:3],
                "error": val.get("error"), "source": val.get("source", "advice_recycle")}
    return {"ok": False, "error": "unexpected_result", "count": 0, "hits": [], "source": "advice_recycle"}


def _router5_research_fts_lookup(query, days=14, limit=3):
    """research.db(research_fts) 읽기 전용 조회 — 같은 대상의 이전 조사 기록(보조 증거)."""
    if not flag_on("ROUTER5_FTS_V1"):
        return {"ok": False, "skipped": True, "reason": "ROUTER5_FTS_V1=0", "count": 0, "hits": []}
    q = str(query or "").strip()
    dbp = os.environ.get("RESEARCH_DB_PATH") or os.path.join(HERMES, "data", "research.db")
    if not q or not os.path.isfile(dbp):
        return {"ok": True, "count": 0, "hits": [], "db": dbp}

    def _call():
        if SCRIPTS not in sys.path:
            sys.path.insert(0, SCRIPTS)
        import research_db as _rd
        con = sqlite3.connect("file:%s?mode=ro" % dbp, uri=True, timeout=0.2)
        try:
            return _rd.search_research_fts(con, q, days=days, limit=limit)
        finally:
            con.close()

    val, err = _router5_run_bounded(_call, 0.5)
    if err:
        return {"ok": False, "error": err, "count": 0, "hits": []}
    hits = val if isinstance(val, list) else []
    return {"ok": True, "count": len(hits), "hits": hits[:3]}


def _router5_receipt_files(limit=300):
    """work_core_runs/run_*.json 최신순 목록 (mtime·이름 내림차순)."""
    d = WORK_CORE_RUNS_DIR
    if not os.path.isdir(d):
        return []
    try:
        names = [n for n in os.listdir(d) if n.startswith("run_") and n.endswith(".json")]
    except Exception:
        return []
    items = []
    for n in names:
        p = os.path.join(d, n)
        try:
            items.append((os.path.getmtime(p), p, n))
        except Exception:
            pass
    items.sort(key=lambda x: (x[0], x[2]), reverse=True)
    return items[:max(1, int(limit or 300))]


def _router5_collect_target_hashes(obj, out, depth=0):
    """영수증 안 어디에 있든 target_hashes {경로: sha256} 를 모은다(신규 router5/verify 기록)."""
    if depth > 4 or not isinstance(obj, (dict, list)):
        return
    if isinstance(obj, list):
        for it in obj[:60]:
            _router5_collect_target_hashes(it, out, depth + 1)
        return
    th = obj.get("target_hashes")
    if isinstance(th, dict):
        for k, v in th.items():
            if isinstance(v, str) and len(v) == 64 and str(k) not in out:
                out[str(k)] = v
    for key in ("verify", "router5", "prep", "stages"):
        if key in obj:
            _router5_collect_target_hashes(obj.get(key), out, depth + 1)


def _router5_receipt_target_hashes(rec):
    """영수증에 저장된 대상 파일별 sha256: target_hashes → prep.target_summary 순."""
    out = {}
    _router5_collect_target_hashes(rec, out)
    prep = rec.get("prep") if isinstance(rec, dict) else None
    if isinstance(prep, dict):
        ts = prep.get("target_summary")
        if isinstance(ts, list):
            for it in ts:
                if isinstance(it, dict) and it.get("path") and it.get("sha256"):
                    p = str(it["path"])
                    if _router5_remote_path(p):
                        continue
                    try:
                        p = os.path.realpath(os.path.expanduser(p))
                    except Exception:
                        continue
                    out.setdefault(p, str(it["sha256"]))
    return out


def _router5_receipt_paths(rec):
    """영수증이 검증한 대상 파일 경로 목록(input_paths·checks[].target·target_hashes)."""
    paths = []

    def _add(raw):
        s = str(raw or "").strip()
        if not s or _router5_remote_path(s):
            return
        if s.startswith("/") and "/" not in s[1:]:
            return  # '/music' 같은 라우트 문자열(원격·비파일 stat 없이 문자열로 판정)
        ep = os.path.expanduser(s)
        try:
            ep = os.path.realpath(ep)
        except Exception:
            return
        if ep not in paths:
            paths.append(ep)

    if isinstance(rec, dict):
        for p in (rec.get("input_paths") or []):
            _add(p)
        v = rec.get("verify") if isinstance(rec.get("verify"), dict) else {}
        for c in (v.get("checks") or []):
            if isinstance(c, dict) and c.get("target"):
                _add(c.get("target"))
        for p in _router5_receipt_target_hashes(rec):
            _add(p)
    return paths


def _router5_receipt_success(rec):
    """검증 성공 증거 판정 — (ok, reason, rc_evidence). rc=0·CANDIDATE_DONE·verify.ok·checks 전부 ok."""
    if not isinstance(rec, dict):
        return False, "not_dict", ""
    outcome = str(rec.get("outcome") or "").strip()
    status = str(rec.get("status") or "").strip()
    v = rec.get("verify") if isinstance(rec.get("verify"), dict) else {}
    if outcome in ("FAIL", "HOLD", "NEED_AI") or status in ("BLOCKED_VERIFY", "BLOCKED_SECRET_INPUT"):
        return False, "verify_failed:%s" % (outcome or status), ""
    if outcome != "CANDIDATE_DONE":
        return False, "outcome_not_CANDIDATE_DONE:%s" % (outcome or "-"), ""
    if v.get("ok") is not True or v.get("skipped") is True:
        return False, "verify_not_ok", ""
    checks = v.get("checks") if isinstance(v.get("checks"), list) else []
    if not checks:
        return False, "verify_checks_missing", ""
    if not all(isinstance(c, dict) and c.get("ok") is True and c.get("skipped") is not True for c in checks):
        return False, "verify_checks_failed", ""
    # rc=0 증거: 최상위 rc → verify.rc → (legacy: 필드 없음) CANDIDATE_DONE+verify.ok+전체 checks ok 로 도출
    if "rc" in rec:
        rc = rec.get("rc")
        if isinstance(rc, bool) or rc != 0:
            return False, "rc_not_zero:%s" % (rc,), "rc_field"
        return True, "ok", "rc_field"
    if "rc" in v:
        vrc = v.get("rc")
        if isinstance(vrc, bool) or vrc != 0:
            return False, "verify_rc_not_zero:%s" % (vrc,), "verify_rc"
        return True, "ok", "verify_rc"
    return True, "ok", "derived_from_CANDIDATE_DONE"


def _router5_stale_advice_summary(out, advice, fts, survey):
    """조사라우터 결과에 보조 조사지도 조회 결과를 붙인다(단독으로는 재사용 성공 아님)."""
    out["sources"]["advice"] = {"ok": bool(advice.get("ok")), "count": int(advice.get("count") or 0),
                               "hits": advice.get("hits") or [], "error": advice.get("error")}
    out["sources"]["research_fts"] = {"ok": bool(fts.get("ok")), "count": int(fts.get("count") or 0),
                                     "hits": fts.get("hits") or [], "error": fts.get("error")}
    out["sources"]["survey_index"] = {"count": len(survey or []), "hits": list(survey or [])[:5]}
    out["advice_count"] = int(advice.get("count") or 0)
    out["research_fts_count"] = int(fts.get("count") or 0)
    out["survey_index_count"] = len(survey or [])


def router5_research(query="", ticket="", paths=None, limit_receipts=300, index_matches=None):
    """조사라우터 — 대상 파일 현재 해시 + 검증 성공 영수증(rc=0·CANDIDATE_DONE)이 일치할 때만 재사용.

    반환 status: REUSED(skip_research=True) · STALE(변경/만료/실패 → 변경분만 재조사) · MISS · DISABLED.
    조사지도 색인·research FTS·core_kit.find_advice 는 보조 증거로 함께 담는다(문구만 같다고 재사용 성공 아님).
    """
    t0 = time.perf_counter()
    out = {
        "enabled": bool(router5_on(ROUTER5_RESEARCH_FLAG)),
        "flag": ROUTER5_RESEARCH_FLAG,
        "status": "DISABLED",
        "verdict": "DISABLED",
        "skip_research": False,
        "stale": False,
        "reused_advice": None,
        "changed_files": [],
        "reinvestigate_paths": [],
        "stale_reason": "",
        "stale_reasons": [],
        "targets": [],
        "sources": {"work_core_runs": {"scanned": 0, "related": 0, "fresh": [], "stale": []}},
        "elapsed_ms": 0.0,
    }
    if not out["enabled"]:
        out["reason"] = "RESEARCH_ROUTER_V1=0/WORK_CORE_ROUTER5_V1=0"
        return out
    qtext = " ".join(x for x in [str(query or "").strip(), str(ticket or "").strip()] if x).strip()
    cur = _router5_target_hashes(paths)
    out["targets"] = [{"path": k, "sha256": v, "bytes": os.path.getsize(k) if os.path.isfile(k) else None}
                      for k, v in cur.items()]
    # 조사지도 보조 조회(조사 인덱스 · 과거 자문 · research FTS)
    survey = index_matches if index_matches is not None else find_index_matches(qtext, limit=5)
    advice = _router5_advice_lookup(qtext)
    fts = _router5_research_fts_lookup(qtext)
    _router5_stale_advice_summary(out, advice, fts, survey)

    if not cur:
        out["status"] = out["verdict"] = "MISS"
        out["reason"] = "no_target_files"
        out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        return out

    max_age = _router5_max_age_h()
    ws = out["sources"]["work_core_runs"]
    files = _router5_receipt_files(limit=limit_receipts)
    ws["scanned"] = len(files)
    best = None
    stale_candidates = []
    for mtime, p, n in files:
        try:
            with open(p, encoding="utf-8", errors="ignore") as fh:
                rec = json.load(fh)
        except Exception:
            continue
        if not isinstance(rec, dict):
            continue
        rpaths = _router5_receipt_paths(rec)
        same_ticket = bool(ticket and str(rec.get("ticket") or "").strip() == str(ticket).strip())
        overlap = [q for q in cur if q in rpaths]
        if not overlap and not same_ticket:
            continue
        ws["related"] += 1
        success, why, rc_ev = _router5_receipt_success(rec)
        age_h = max(0.0, (time.time() - mtime) / 3600.0)
        rh = _router5_receipt_target_hashes(rec)
        covered = all(q in rpaths or q in rh for q in cur)
        changed_files = []
        hash_state = "unknown"
        if covered:
            if rh and all(q in rh for q in cur):
                changed_files = [q for q in cur if rh.get(q) != cur[q]]
                hash_state = "match" if not changed_files else "changed"
            else:
                prev_rev = str(rec.get("input_rev") or "").strip()
                if prev_rev and set(rpaths) == set(cur):
                    rev = compute_input_rev(str(rec.get("ticket") or ticket or ""), list(cur))
                    if rev.get("input_rev") == prev_rev:
                        hash_state = "match"
                    else:
                        hash_state = "changed"
                        changed_files = list(cur)
                else:
                    hash_state = "unknown"
        else:
            if rh:
                changed_files = [q for q in cur if rh.get(q) != cur[q]]
            hash_state = "partial"
        info = {
            "receipt": n,
            "ticket": str(rec.get("ticket") or ""),
            "age_h": round(age_h, 2),
            "success": bool(success),
            "reason": why,
            "rc_evidence": rc_ev,
            "hash_state": hash_state,
            "changed_files": changed_files,
            "same_ticket": same_ticket,
            "overlap": len(overlap),
            "covered": bool(covered),
        }
        if success and hash_state == "match" and covered and age_h <= max_age:
            ws["fresh"].append(info)
            if best is None:
                best = (info, rec)
            break  # 최신순 스캔이므로 첫 성공 재사용이 가장 최신
        reasons = []
        if not success:
            reasons.append("verify_failed:" + why)
        if hash_state == "changed":
            reasons.append("hash_changed")
        elif hash_state == "unknown":
            reasons.append("hash_unverifiable")
        elif hash_state == "partial":
            reasons.append("target_partial")
        if covered and age_h > max_age:
            reasons.append("expired")
        info["stale_reasons"] = reasons
        if len(ws["stale"]) < 10:
            ws["stale"].append(info)
        stale_candidates.append((n, info, reasons, changed_files))

    if best is not None:
        info, rec = best
        out["status"] = out["verdict"] = "REUSED"
        out["skip_research"] = True
        out["stale"] = False
        out["matched_receipt"] = info["receipt"]
        out["matched_ticket"] = info["ticket"]
        reused = {
            "source": "work_core_runs",
            "receipt": info["receipt"],
            "ticket": info["ticket"],
            "outcome": "CANDIDATE_DONE",
            "verify_ok": True,
            "rc": 0,
            "rc_evidence": info["rc_evidence"],
            "age_hours": info["age_h"],
            "target_hashes": {q: cur[q] for q in cur},
            "matched_paths": list(cur.keys()),
            "advice_hits": {"advice": (advice.get("hits") or [])[:2],
                            "research_fts": (fts.get("hits") or [])[:2],
                            "survey_index": list(survey or [])[:2]},
            "note": "검증 성공 영수증(rc=0·CANDIDATE_DONE) + 대상 파일 현재 해시 일치 → 재조사 스킵",
        }
        out["reused_advice"] = reused
        out["reason"] = "verified_receipt_hash_match"
    elif stale_candidates:
        n, info, reasons, changed = stale_candidates[0]
        out["status"] = out["verdict"] = "STALE"
        out["stale"] = True
        out["stale_reasons"] = reasons
        out["stale_reason"] = ",".join(reasons)
        out["related_receipt"] = n
        out["related_ticket"] = info.get("ticket")
        out["changed_files"] = list(changed)
        if "hash_changed" in reasons or "target_partial" in reasons:
            # 변경분만 재조사 — 해시가 그대로인 대상은 재사용 후보로 남긴다.
            uniq = [q for q in cur if q not in changed]
            out["reusable_paths"] = uniq
            out["reinvestigate_paths"] = list(changed) or list(cur.keys())
        else:
            out["reusable_paths"] = []
            out["reinvestigate_paths"] = list(cur.keys())
        out["reason"] = "stale:" + out["stale_reason"]
    else:
        out["status"] = out["verdict"] = "MISS"
        out["reason"] = "no_related_receipt"
        out["reinvestigate_paths"] = list(cur.keys())
    out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 2)
    return out


# ---------- 스킬라우터·스크립트라우터·LLM 프록시 (얇은 연결) ----------
def router5_skill_stage(text):
    """skill_router.match — 필요한 최소(최대 2개) 정본 스킬만 고른다."""
    if not flag_on("ROUTER5_SKILL_V1"):
        return {"status": "disabled", "reason": "ROUTER5_SKILL_V1=0", "count": 0, "skills": []}
    mod = _router5_load_module("skill_router")
    if mod is None:
        return {"status": "fallback", "reason": "skill_router_unavailable", "count": 0, "skills": []}
    try:
        res = mod.match(str(text or "")[:400])
    except Exception as e:
        return {"status": "fallback", "reason": "error:" + type(e).__name__, "count": 0, "skills": []}
    skills = []
    for s in (res.get("skills") or [])[:2]:
        if not isinstance(s, dict):
            continue
        skills.append({"name": s.get("name"), "pillar": s.get("pillar"), "score": s.get("score"),
                       "path": s.get("path")})
    return {"status": "matched" if skills else "none", "count": len(skills), "skills": skills,
            "blocked": bool(res.get("blocked")), "blocked_reason": res.get("blocked_reason") or "",
            "fallback": bool(res.get("fallback"))}


def router5_script_stage(text):
    """zero_script_router.match — 규칙으로 해결되는 반복 업무·검사의 무토큰 후보(실행은 claim 단계 정본)."""
    if not flag_on("ROUTER5_SCRIPT_V1"):
        return {"status": "disabled", "reason": "ROUTER5_SCRIPT_V1=0", "count": 0, "hits": [], "zero_token": False}
    mod = _router5_load_module("zero_script_router")
    if mod is None:
        return {"status": "fallback", "reason": "zero_script_router_unavailable", "count": 0,
                "hits": [], "zero_token": False, "consume_candidate": None}
    try:
        res = mod.match(str(text or "")[:400])
    except Exception as e:
        return {"status": "fallback", "reason": "error:" + type(e).__name__, "count": 0,
                "hits": [], "zero_token": False, "consume_candidate": None}
    hits = []
    zero_token = False
    consume_candidate = None
    safe_scripts = router5_safe_scripts()  # 261228 ROUTER5_SYNC: 정본 allowlist(롤백 WORK_CORE_ROUTER5_SYNC_V1=0)
    for h in (res.get("hits") or [])[:3]:
        if not isinstance(h, dict):
            continue
        base = os.path.basename(str(h.get("script") or ""))
        stem = base[:-3] if base.endswith(".py") else base
        allow = bool(h.get("safe_readonly")) and stem in safe_scripts
        if allow and consume_candidate is None:
            consume_candidate = base
        if h.get("safe_readonly") is True:
            zero_token = True
        hits.append({"id": h.get("id"), "script": base, "score": h.get("score"),
                     "safe_readonly": bool(h.get("safe_readonly")), "tier": h.get("tier"),
                     "team": h.get("matched_team"), "consume_candidate": allow})
    return {"status": "matched" if hits else "none", "count": len(hits), "hits": hits,
            "zero_token": bool(zero_token), "consume_candidate": consume_candidate,
            "blocked": bool(res.get("blocked")), "blocked_reason": res.get("blocked_reason") or ""}


def router5_llm_proxy_stage(needed, reason=""):
    """LLM 프록시 단계 — 무토큰으로 해결되지 않을 때만 필요. 정본 llm_router.json 역할 순서·:18081 상태만 확인."""
    out = {"status": "needed" if needed else "skipped", "needed": bool(needed), "reason": reason or "",
           "proxy": "http://127.0.0.1:18081", "role": "executor", "providers": [], "healthy": None,
           "zero_token_call": False}
    try:
        rp = os.path.join(STATE, "llm_router.json")
        if os.path.isfile(rp):
            with open(rp, encoding="utf-8", errors="ignore") as fh:
                rd = json.load(fh)
            roles = rd.get("roles") if isinstance(rd, dict) else None
            if isinstance(roles, dict):
                order = roles.get("executor") or roles.get("fast") or []
                out["providers"] = [str(x) for x in order][:4]
    except Exception:
        pass
    if needed and flag_on("ROUTER5_PROXY_PROBE_V1"):
        try:
            import urllib.request as _ur
            try:
                timeout = float(os.environ.get("ROUTER5_PROXY_PROBE_TIMEOUT", "0.3") or 0.3)
            except Exception:
                timeout = 0.3
            with _ur.urlopen("http://127.0.0.1:18081/health", timeout=timeout) as r:
                out["healthy"] = (getattr(r, "status", 200) == 200)
        except Exception as e:
            out["healthy"] = False
            out["probe_error"] = type(e).__name__
    return out


# ---------- 검증라우터: 대상 유형별 필수 검사만 선택 실행 ----------
def _router5_classify_target(tgt):
    """대상 → ui / python / db_sql / config_doc / other."""
    s = str(tgt or "").strip()
    ep = os.path.expanduser(s)
    low = ep.lower()
    if s.startswith("/") and "/" not in s[1:]:
        return "ui"  # '/music' 같은 단일 구간 서빙 라우트(stat 없이 문자열 판정)
    if _router5_remote_path(s):
        if low.endswith(_UI_EXTS):
            return "ui"
        if low.endswith(".py"):
            return "python"
        if low.endswith(_DB_SQL_EXTS):
            return "db_sql"
        if low.endswith(_CONFIG_EXTS) or low.endswith(_DOC_EXTS):
            return "config_doc"
        return "other"
    if os.path.isdir(ep):
        try:
            if any(f.endswith(".py") for f in os.listdir(ep)):
                return "python"
        except Exception:
            pass
        return "other"
    if low.endswith(_UI_EXTS):
        return "ui"
    if low.endswith(".py"):
        return "python"
    if low.endswith(_DB_SQL_EXTS):
        return "db_sql"
    if low.endswith(_CONFIG_EXTS) or low.endswith(_DOC_EXTS):
        return "config_doc"
    return "other"


def router5_verify_plan(targets, full=False):
    """검증라우터 계획 — by_file[대상]={category, tools} · categories · skipped_categories."""
    by_file = {}
    cats = []
    for t in (targets or []):
        s = str(t or "").strip()
        if not s or s in by_file:
            continue
        cat = _router5_classify_target(s)
        by_file[s] = {"category": cat, "tools": list(_ROUTED_CHECKS.get(cat) or ())}
        if cat not in cats:
            cats.append(cat)
    cats_order = [c for c in ROUTER5_VERIFY_CATEGORIES if c in cats]
    skipped = []
    for c in ROUTER5_VERIFY_CATEGORIES:
        if c not in cats_order:
            skipped.extend(_ROUTED_CHECKS.get(c) or ())
    counts = " · ".join("%s=%d" % (c, sum(1 for v in by_file.values() if v.get("category") == c))
                        for c in ROUTER5_VERIFY_CATEGORIES)
    return {
        "enabled": True,
        "flag": ROUTER5_VERIFY_FLAG,
        "full": bool(full),
        "routed": not bool(full),
        "table_version": "261228_thin_router5",
        "by_file": by_file,
        "categories": cats_order,
        "skipped_categories": [c for c in ROUTER5_VERIFY_CATEGORIES if c not in cats_order],
        "full_extra": ["mid_flow_touched_check", "db_bug_scan"] if full else [],
        "route_line": counts,
    }


def _router5_db_check(tgt, ep):
    """DB·SQL 대상 전용 검사 — .sql 완결 문장성 / .db PRAGMA quick_check / 기타 DB 파일 읽기."""
    low = ep.lower()
    if low.endswith((".sql", ".ddl")):
        try:
            with open(ep, encoding="utf-8", errors="ignore") as fh:
                txt = fh.read(400000)
        except Exception as e:
            return {"tool": "sql_lite_syntax", "target": tgt, "ok": False, "detail": "read_error:" + type(e).__name__}
        s = txt.strip()
        if not s:
            return {"tool": "sql_lite_syntax", "target": tgt, "ok": False, "detail": "empty_sql"}
        stmts = []
        buf = ""
        for ch in s:
            buf += ch
            if ch == ";" and sqlite3.complete_statement(buf):
                stmts.append(buf.strip())
                buf = ""
        tail = buf.strip()
        ok = bool(stmts) and (not tail or sqlite3.complete_statement(tail + ";"))
        return {"tool": "sql_lite_syntax", "target": tgt, "ok": ok, "statements": len(stmts),
                "detail": "ok" if ok else "incomplete_sql_statement"}
    if low.endswith((".db", ".sqlite", ".sqlite3")):
        con = None
        try:
            con = sqlite3.connect("file:%s?mode=ro" % ep, uri=True, timeout=0.5)
            row = con.execute("PRAGMA quick_check(1)").fetchone()
            res_txt = str(row[0]) if row else "no_result"
            tbls = con.execute("SELECT COUNT(*) FROM sqlite_master WHERE type='table'").fetchone()[0]
            ok = res_txt.lower() == "ok"
            return {"tool": "db_quick_check", "target": tgt, "ok": ok, "result": res_txt[:80], "tables": int(tbls)}
        except Exception as e:
            return {"tool": "db_quick_check", "target": tgt, "ok": False, "detail": "sqlite_error:" + type(e).__name__}
        finally:
            if con is not None:
                try:
                    con.close()
                except Exception:
                    pass
    try:
        sz = os.path.getsize(ep)
        return {"tool": "db_file_readable", "target": tgt, "ok": sz > 0, "bytes": sz}
    except Exception as e:
        return {"tool": "db_file_readable", "target": tgt, "ok": False, "detail": type(e).__name__}


def _router5_config_doc_check(tgt, ep):
    """설정·문서 대상 전용 검사 — JSON/YAML/TOML/셸 문법 · 문서 비어 있지 않음."""
    low = ep.lower()
    try:
        sz = os.path.getsize(ep)
        if sz > 8 * 1024 * 1024 and not low.endswith(_DOC_EXTS):
            return {"tool": "config_nonempty", "target": tgt, "ok": True, "bytes": sz, "detail": "large_file_nonempty"}
        with open(ep, "rb") as fh:
            raw = fh.read(8 * 1024 * 1024 + 1)
    except Exception as e:
        return {"tool": "config_syntax", "target": tgt, "ok": False, "detail": "read_error:" + type(e).__name__}
    if not raw.strip():
        return {"tool": "doc_nonempty", "target": tgt, "ok": False, "detail": "empty_file"}
    if low.endswith(_DOC_EXTS):
        return {"tool": "doc_nonempty", "target": tgt, "ok": True, "bytes": sz}
    txt = raw.decode("utf-8", errors="replace")
    if low.endswith(".json"):
        try:
            json.loads(txt)
            return {"tool": "config_syntax", "target": tgt, "ok": True, "kind": "json"}
        except Exception as e:
            return {"tool": "config_syntax", "target": tgt, "ok": False, "kind": "json",
                    "detail": "json_error:" + str(e)[:120]}
    if low.endswith((".yml", ".yaml")):
        try:
            import yaml as _yaml
        except Exception:
            return {"tool": "config_syntax", "target": tgt, "ok": True, "kind": "yaml",
                    "detail": "yaml_module_missing_nonempty_ok"}
        try:
            _yaml.safe_load(txt)
            return {"tool": "config_syntax", "target": tgt, "ok": True, "kind": "yaml"}
        except Exception as e:
            return {"tool": "config_syntax", "target": tgt, "ok": False, "kind": "yaml",
                    "detail": "yaml_error:" + str(e)[:120]}
    if low.endswith(".toml"):
        try:
            import tomllib as _tl
        except Exception:
            return {"tool": "config_syntax", "target": tgt, "ok": True, "kind": "toml",
                    "detail": "tomllib_missing_nonempty_ok"}
        try:
            _tl.loads(txt)
            return {"tool": "config_syntax", "target": tgt, "ok": True, "kind": "toml"}
        except Exception as e:
            return {"tool": "config_syntax", "target": tgt, "ok": False, "kind": "toml",
                    "detail": "toml_error:" + str(e)[:120]}
    if low.endswith((".sh", ".bash")):
        _, err, rc = run_cmd(["bash", "-n", ep], timeout=10)
        return {"tool": "shell_syntax", "target": tgt, "ok": is_rc_zero(rc), "rc": rc, "err": (err or "")[:200]}
    ok = b"\x00" not in raw[:4096]
    return {"tool": "config_nonempty", "target": tgt, "ok": ok, "bytes": sz}


def _router5_other_check(tgt, ep):
    try:
        sz = os.path.getsize(ep)
        return {"tool": "file_nonempty", "target": tgt, "ok": sz > 0, "bytes": sz}
    except Exception as e:
        return {"tool": "file_nonempty", "target": tgt, "ok": False, "detail": type(e).__name__}


def _router5_db_scan_summary():
    """db_bug_scan.py 읽기 전용 요약(전체 DB 상태) — DB·SQL 대상이 있거나 --full 일 때만 실행."""
    script = os.path.join(SCRIPTS, "db_bug_scan.py")
    if not os.path.isfile(script):
        return {"tool": "db_bug_scan", "ok": True, "skipped": True, "reason": "script_missing"}
    out, err, rc = run_cmd([sys.executable, script], timeout=15)
    if not is_rc_zero(rc):
        return {"tool": "db_bug_scan", "ok": True, "warn": True, "rc": rc, "detail": "scan_failed", "err": (err or "")[:160]}
    try:
        j = _strict_json_obj(out.encode("utf-8", "replace")) if strict_json_result_on() else json.loads(out)
    except Exception:
        return {"tool": "db_bug_scan", "ok": True, "warn": True, "rc": rc, "detail": "non_json_output"}
    non_wal = j.get("active_non_wal") or []
    empty = j.get("empty_db") or []
    return {"tool": "db_bug_scan", "ok": True, "warn": bool(non_wal or empty), "rc": rc,
            "total_db": j.get("total_db"), "active_non_wal": non_wal[:5], "empty_db": empty[:5],
            "pg_ports": j.get("pg_ports")}


def router5_intake(query="", ticket="", paths=None, index_matches=None):
    """5단 라우터 단일 입구 — 조사 → 스킬 → 스크립트 → LLM 프록시(필요 시) → 검증 계획."""
    t0 = time.perf_counter()
    text = " ".join(x for x in [str(query or "").strip(), str(ticket or "").strip()] if x).strip()[:400]
    research = router5_research(query=text, ticket=ticket or "", paths=paths, index_matches=index_matches)
    skill = router5_skill_stage(text)
    script = router5_script_stage(text)
    skip_research = bool(research.get("skip_research"))
    zero_token = bool(skip_research or script.get("zero_token") or script.get("consume_candidate"))
    llm_needed = not zero_token
    if skip_research:
        llm_reason = "research_reused"
    elif script.get("consume_candidate"):
        llm_reason = "zero_token_script_allowlist:" + str(script.get("consume_candidate"))
    elif script.get("zero_token"):
        llm_reason = "zero_token_script_route"
    else:
        llm_reason = "not_solved_by_zero_token_routes"
    llm_proxy = router5_llm_proxy_stage(llm_needed, llm_reason)
    vplan = router5_verify_plan(paths or [], full=False) if router5_on(ROUTER5_VERIFY_FLAG) else {"enabled": False}
    r_status = research.get("status") or "MISS"
    path_line = "research:%s%s → skill=%d → script=%d%s → llm_proxy=%s → verify=%s" % (
        r_status, "(skip)" if skip_research else "", int(skill.get("count") or 0),
        int(script.get("count") or 0), "(zero_token)" if script.get("zero_token") else "",
        "NEEDED" if llm_needed else "SKIP", "+".join(vplan.get("categories") or []) or "pending")
    stage_errors = []
    for nm, st in (("research", research), ("skill", skill), ("script", script),
                   ("llm_proxy", llm_proxy), ("verify", vplan)):
        if st.get("status") == "fallback" or st.get("error"):
            stage_errors.append(nm)
    r_summary = {
        "status": r_status,
        "skip_research": skip_research,
        "stale": bool(research.get("stale")),
        "stale_reason": research.get("stale_reason") or "",
        "stale_reasons": research.get("stale_reasons") or [],
        "changed_files": research.get("changed_files") or [],
        "reinvestigate_paths": research.get("reinvestigate_paths") or [],
        "reusable_paths": research.get("reusable_paths") or [],
        "matched_receipt": research.get("matched_receipt"),
        "matched_ticket": research.get("matched_ticket"),
        "related_receipt": research.get("related_receipt"),
        "targets": research.get("targets") or [],
        "advice_count": research.get("advice_count", 0),
        "research_fts_count": research.get("research_fts_count", 0),
        "survey_index_count": research.get("survey_index_count", 0),
        "advice_hits": (research.get("sources") or {}).get("advice", {}).get("hits", [])[:2],
        "research_fts_hits": (research.get("sources") or {}).get("research_fts", {}).get("hits", [])[:2],
        "survey_index_hits": (research.get("sources") or {}).get("survey_index", {}).get("hits", [])[:3],
        "reason": research.get("reason") or "",
        "elapsed_ms": research.get("elapsed_ms", 0.0),
    }
    out = {
        "enabled": True,
        "flag": ROUTER5_MASTER_FLAG,
        "path": list(ROUTER5_PATH),
        "passed": not stage_errors,
        "stage_errors": stage_errors,
        "path_line": path_line,
        "zero_token": zero_token,
        "zero_token_candidate": zero_token,
        "skip_research": skip_research,
        "research_status": r_status,
        "stale": bool(research.get("stale")),
        "stale_reason": research.get("stale_reason") or "",
        "changed_files": research.get("changed_files") or [],
        "reused_advice": research.get("reused_advice"),
        "stages": {
            "research": r_summary,
            "skill": skill,
            "script": script,
            "llm_proxy": llm_proxy,
            "verify": {"status": "planned", **vplan},
        },
        "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2),
    }
    return out


def router5_ledger_write(r5, ticket="", worker=""):
    """5단 라우터 통과 계측 1줄 기록(질의·본문 미저장). 롤백: ROUTER5_LEDGER_V1=0."""
    if not flag_on("ROUTER5_LEDGER_V1") or dry_run_on():
        return False
    if not isinstance(r5, dict) or not r5.get("enabled"):
        return False
    path = os.environ.get("WORK_CORE_ROUTER5_LEDGER") or ROUTER5_LEDGER_PATH_DEFAULT
    rec = {
        "ts": int(time.time()),
        "ticket": str(ticket or "")[:80],
        "worker": str(worker or "")[:40],
        "passed": bool(r5.get("passed")),
        "path_line": str(r5.get("path_line") or "")[:240],
        "zero_token": bool(r5.get("zero_token")),
        "skip_research": bool(r5.get("skip_research")),
        "research_status": str(r5.get("research_status") or ""),
        "llm_proxy_needed": bool((((r5.get("stages") or {}).get("llm_proxy") or {}).get("needed"))),
        "elapsed_ms": r5.get("elapsed_ms"),
    }
    try:
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return True
    except Exception:
        return False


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
    # 261228 WORK_CORE_ROUTER5_V1: 5단 얇은 라우터코어 — 조사→스킬→스크립트→LLM프록시→검증 경로 계측(롤백 0).
    if router5_on():
        _r5 = router5_intake(query=q_text, ticket=ticket or "", paths=paths,
                             index_matches=res.get("index_matches") or [])
        res["router5"] = _r5
        res["skip_research"] = bool(_r5.get("skip_research"))
        res["reused_advice"] = _r5.get("reused_advice")
        res["zero_token"] = bool(_r5.get("zero_token"))
        router5_ledger_write(_r5, ticket=ticket or "", worker=worker or lease_owner or "")
    res["recent_lesson"] = recent_failure_lesson(ticket, paths)
    # 261228 CONTRACT6 ④: 이전 세션 실패 출구(원인·다음 조치·재개 조건)를 intake 응답으로 자동 전달(롤백 CONTRACT6_WIRE_V1=0).
    if flag_on("CONTRACT6_WIRE_V1") and flag_on("CONTRACT6_FAILURE_EXIT_V1") and str(ticket or "").strip():
        try:
            res["prior_failure_exit"] = _contract6_prior_failure_exit(ticket)
        except Exception:
            res["prior_failure_exit"] = None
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
    if not all(isinstance(rid, str) and rid.strip() for rid in matched) or len(set(matched)) != len(matched):
        return {"enabled": True, "matched": matched, "rc": 1, "zero_token_done": False,
                "slot_needed": True, "result_status": "NEED_AI", "note": "invalid_match_contract_no_recipe_execution"}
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
    return {"enabled": True, "matched": matched, "results": rows, "ok_count": ok_cnt, "total": len(rows),
            "rc": rc, "zero_token_done": all_ok, "slot_needed": not all_ok and not result_unknown,
            "coverage_ok": coverage_ok, "result_status": "UNKNOWN" if result_unknown else ("OK" if all_ok else "NEED_AI"),
            "recovery_phase": "verify" if result_unknown else None,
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
#   속도 1순위: 티켓 경로·중복은 queue.db(SQLite) 0.1초 조회, 역의존은 dependency_mesh.json 문자열 정규식만(파싱 없음).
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


def _prep_comment_canon_id(path):
    """티켓 머리말(frontmatter)의 정본 id 값(따옴표 제거). 없으면 ''."""
    try:
        with open(path, encoding="utf-8", errors="ignore") as fh:
            head = fh.read(4096)
    except Exception:
        return ""
    lines = head.replace("\r\n", "\n").split("\n")
    if not lines or lines[0].strip() != "---":
        return ""
    for ln in lines[1:]:
        if ln.strip() == "---":
            break
        m = re.match(r'^id:\s*["\']?([^"\'\n]+?)["\']?\s*$', ln.strip())
        if m:
            return m.group(1).strip()
    return ""


def _prep_comment_find_ticket(ticket):
    """티켓 파일 경로를 queue.db(filename) 우선으로 찾는다(폴더 전체 스캔 금지 · 이름 일치만 보조).
    261228 PREP_COMMENT_EXACT_ID_V1: 파일명 부분일치는 힌트일 뿐, 머리말 정본 id 가 정확히 같은
    파일만 반환한다(같은 정본 ID 파일이 둘 이상이면 쓰지 않고 None). 롤백 0 → 옛 부분일치 그대로."""
    tid = str(ticket or "").strip()
    if not tid:
        return None, {}
    exact = flag_on("PREP_COMMENT_EXACT_ID_V1")
    rows = _prep_comment_qdb_rows(
        "SELECT filename, folder, title FROM tickets WHERE UPPER(id)=UPPER(?) LIMIT 3", (tid,))
    for fn, folder, title in rows:
        if not fn:
            continue
        cand = fn if os.path.isabs(fn) else os.path.join(QUEUE_ROOT, fn)
        if os.path.isfile(cand):
            if exact and _prep_comment_canon_id(cand).upper() != tid.upper():
                continue
            return cand, {"id": tid, "folder": folder or "", "title": title or ""}
    import glob as _g
    pats = [os.path.join(QUEUE_ROOT, d, "*%s*.md" % tid) for d in ("대기", "보류", "완료", "진행중")]
    pats.append(os.path.join(QUEUE_ROOT, "진행중", "*", "*%s*.md" % tid))
    hits = []
    for pat in pats:
        for cand in _g.glob(pat):
            if not os.path.isfile(cand):
                continue
            if not exact:
                return cand, {"id": tid, "folder": "", "title": ""}
            if _prep_comment_canon_id(cand).upper() != tid.upper():
                continue
            if cand not in hits:
                hits.append(cand)
    if exact:
        if len(hits) > 1:
            return None, {"id": tid, "_prep_comment_dup": hits}
        if hits:
            return hits[0], {"id": tid, "folder": "", "title": ""}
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
    # 261228 MESH-UNIFY: 정본 dependency_mesh.json 직결(동일 바이트 slim 복사본 통합). 롤백: DEP_MESH_UNIFY_V1=0 → slim 경로.
    _unify = os.environ.get("DEP_MESH_UNIFY_V1", "1").strip().lower() not in ("0", "false", "off", "no")
    mesh = os.environ.get("WORK_CORE_DEP_MESH") or os.path.join(
        STATE, "dependency_mesh.json" if _unify else "dependency_mesh_slim.json")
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


def _prep_comment_file_facts(paths, holders=None):
    """261228 PREP_FILE_FACTS_V1: 대상 파일 존재·크기·잠금 보유자·최근 수정 시각 1줄(롤백 0 → 줄 없음)."""
    ps = [str(p).strip() for p in (paths or []) if str(p).strip()]
    if not ps:
        return "⑥ 파일 사실: 대상 파일 없음"
    hs = holders if holders is not None else _prep_comment_holders(ps)
    by_path = {}
    for h in hs or []:
        key = os.path.expanduser(str(h.get("path") or "").strip())
        by_path.setdefault(key, []).append("%s/%s" % (h.get("owner") or "", h.get("id") or h.get("claimed_by") or ""))
    items = []
    for p in ps[:3]:
        ep = os.path.expanduser(p)
        try:
            st = os.stat(ep)
            if os.path.isdir(ep):
                sz = "폴더"
            else:
                b = int(st.st_size)
                sz = ("%dB" % b) if b < 1024 else (("%dKB" % (b // 1024)) if b < 1024 * 1024 else ("%.1fMB" % (b / 1048576.0)))
            hh = by_path.get(ep) or []
            htxt = ("잠금 " + ",".join(hh[:2])) if hh else "잠금 없음"
            mt = time.strftime("%m-%d %H:%M", time.localtime(st.st_mtime))
            items.append("%s 있음 %s · %s · 수정 %s" % (p, sz, htxt, mt))
        except OSError:
            items.append("%s 없음" % p)
    if len(ps) > 3:
        items.append("외 %d개" % (len(ps) - 3))
    return "⑥ 파일 사실: " + " | ".join(items)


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
    # 261228 SLOT5: 중복방지 해시에 대상 실파일 sha256 포함(표시문만 보던 의사해시 보완 · 롤백 WORK_CORE_PREP_HASH_SHA_V1=0).
    _sha_basis = "|".join("%s:%s" % (t.get("path") or "", t.get("sha256") or "") for t in tsum if isinstance(t, dict) and t.get("sha256")) if flag_on("WORK_CORE_PREP_HASH_SHA_V1") else ""
    h16 = hashlib.sha256("\n".join([line1, line2, line3, line4] + ([_sha_basis] if _sha_basis else [])).encode("utf-8")).hexdigest()[:16]
    line5 = "⑤ 중복방지 해시 %s" % h16
    lines5 = [line1, line2, line3, line4, line5]
    # 261228 PREP_FILE_FACTS_V1: 대상 파일 존재·크기·잠금 보유자·최근 수정 시각 1줄(롤백 0 → 줄 없음).
    if flag_on("PREP_FILE_FACTS_V1"):
        try:
            lines5.append(_prep_comment_file_facts(paths, holders))
        except Exception:
            pass
    # 261228 WORK_CORE_NO_POLL_RULE_V1: 사전 안내문 1줄 규칙(롤백 0 → 줄 없음).
    _poll_rule = no_poll_rule_line()
    if _poll_rule:
        lines5.append("⑦ 진행 규칙: " + _poll_rule)
    return h16, lines5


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
            "lines": len(lines5), "ms": int((time.time() - t0) * 1000)}


# ══════════════════ 261228 PREP_RECEIPT_GATE_V1: prep 3곳 자동 조회·도장 문지기 ══════════════════
#  ① 조사지도 목차 · ② 부품맵/5지도 사용 현황 · ③ 교훈·반례(kg.db hive_lessons)를
#  prep 단계에서 0토큰 읽기 전용으로 훑어 prep_receipt.sources_checked(found/missing) 도장을 남긴다.
#  - PREP_RECEIPT_GATE_V1=1(기본) · 0 → 스캔·도장 0 (1초 롤백, 기존 결과 그대로)
#  - PREP_RECEIPT_STRICT=0(기본 경고 모드) · 1 → 도장 없는 실행/마감을 PREP_RECEIPT_MISSING 으로 차단
PREP_RECEIPT_GATE_FLAG = "PREP_RECEIPT_GATE_V1"
PREP_RECEIPT_STRICT_FLAG = "PREP_RECEIPT_STRICT"
PREP_RECEIPT_VERSION = 1


def prep_receipt_gate_on():
    return flag_on(PREP_RECEIPT_GATE_FLAG)


def prep_receipt_strict_on():
    return os.getenv(PREP_RECEIPT_STRICT_FLAG, "0").strip().lower() in ("1", "true", "on", "yes")


def _prep_receipt_paths():
    return {
        "research_index": os.environ.get("PREP_RECEIPT_RESEARCH_INDEX")
        or os.path.join(STATE, "research_slim_staging", "RESEARCH_INDEX_SLIM.md"),
        "five_maps": os.environ.get("PREP_RECEIPT_FIVE_MAPS")
        or os.path.join(STATE, "five_maps_usage.jsonl"),
        "hive_lessons": os.environ.get("PREP_RECEIPT_KG_DB")
        or os.path.join(HERMES, "data", "kg.db"),
    }


def _prep_receipt_state_path():
    return os.environ.get("WORK_CORE_PREP_RECEIPT_STATE") or os.path.join(STATE, "prep_receipt_stamps.json")


def _prep_receipt_check_research_index(path):
    try:
        st = os.stat(path)
        if not os.path.isfile(path) or st.st_size <= 0:
            return {"status": "missing", "path": path}
        with open(path, encoding="utf-8", errors="ignore") as fh:
            lines = sum(1 for ln in fh if ln.strip())
        if lines <= 0:
            return {"status": "missing", "path": path, "lines": 0}
        return {"status": "found", "path": path, "bytes": int(st.st_size), "lines": int(lines)}
    except Exception as e:
        return {"status": "missing", "path": path, "error": type(e).__name__}


def _prep_receipt_check_five_maps(path):
    try:
        if not os.path.isfile(path):
            return {"status": "missing", "path": path}
        entries, latest = 0, ""
        with open(path, encoding="utf-8", errors="ignore") as fh:
            for ln in fh:
                s = ln.strip()
                if s:
                    entries += 1
                    latest = s
        if entries <= 0:
            return {"status": "missing", "path": path, "entries": 0}
        return {"status": "found", "path": path, "entries": int(entries), "latest": latest[:180]}
    except Exception as e:
        return {"status": "missing", "path": path, "error": type(e).__name__}


def _prep_receipt_check_hive_lessons(path):
    try:
        if not os.path.isfile(path):
            return {"status": "missing", "path": path}
        con = sqlite3.connect("file:%s?mode=ro" % path, uri=True, timeout=0.5)
        try:
            row = con.execute(
                "SELECT COUNT(*), COALESCE(SUM(CASE WHEN archived=0 THEN 1 ELSE 0 END),0) FROM hive_lessons"
            ).fetchone()
        finally:
            con.close()
        total, active = int(row[0] or 0), int(row[1] or 0)
        return {"status": "found" if total > 0 else "missing", "path": path,
                "count": total, "active": active}
    except Exception as e:
        return {"status": "missing", "path": path, "error": type(e).__name__}


def prep_receipt_scan():
    """3곳 읽기 전용 조회 → sources_checked(found/missing) 도장 생성(0토큰)."""
    paths = _prep_receipt_paths()
    details = {
        "research_index": _prep_receipt_check_research_index(paths["research_index"]),
        "five_maps": _prep_receipt_check_five_maps(paths["five_maps"]),
        "hive_lessons": _prep_receipt_check_hive_lessons(paths["hive_lessons"]),
    }
    sources_checked = {k: ("found" if v.get("status") == "found" else "missing") for k, v in details.items()}
    found = sum(1 for v in sources_checked.values() if v == "found")
    missing = len(sources_checked) - found
    return {
        "enabled": True,
        "version": PREP_RECEIPT_VERSION,
        "scanned_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "sources_checked": sources_checked,
        "found": found,
        "missing": missing,
        "all_found": missing == 0,
        "stamp": "found" if missing == 0 else ("missing" if found == 0 else "partial"),
        "details": details,
    }


def _prep_receipt_record(stamp, ticket="", input_sha16=""):
    """도장을 ticket 키로 최신 1건 보관(별도 상태 파일 · 기존 티켓·영수증 스키마 무변)."""
    tid = str(ticket or "").strip()
    if not tid or not isinstance(stamp, dict) or not isinstance(stamp.get("sources_checked"), dict):
        return None
    sp = _prep_receipt_state_path()
    try:
        import fcntl as _prfcntl
        os.makedirs(os.path.dirname(sp), exist_ok=True)
        lh = open(sp + ".lock", "a", encoding="utf-8")
        try:
            _prfcntl.flock(lh.fileno(), _prfcntl.LOCK_EX)
            try:
                with open(sp, encoding="utf-8") as fh:
                    doc = json.load(fh)
                if not isinstance(doc, dict):
                    doc = {}
            except Exception:
                doc = {}
            items = doc.get("items") if isinstance(doc.get("items"), dict) else {}
            items[tid] = {
                "scanned_at": stamp.get("scanned_at"),
                "sources_checked": stamp.get("sources_checked") or {},
                "all_found": bool(stamp.get("all_found")),
                "stamp": stamp.get("stamp"),
                "input_sha16": str(input_sha16 or ""),
            }
            if len(items) > 200:
                keep = sorted(items.items(), key=lambda kv: str((kv[1] or {}).get("scanned_at") or ""), reverse=True)[:200]
                items = dict(keep)
            tmp = "%s.tmp.%d" % (sp, os.getpid())
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump({"version": PREP_RECEIPT_VERSION, "items": items}, fh, ensure_ascii=False)
            os.chmod(tmp, 0o600)
            os.replace(tmp, sp)
        finally:
            try:
                _prfcntl.flock(lh.fileno(), _prfcntl.LOCK_UN)
            except Exception:
                pass
            lh.close()
        return True
    except Exception:
        return None


def _prep_receipt_lookup(ticket="", prep_res=None):
    """prep 결과의 prep_receipt 또는 ticket 상태파일에서 도장 확인."""
    if isinstance(prep_res, dict):
        pr = prep_res.get("prep_receipt")
        if isinstance(pr, dict) and isinstance(pr.get("sources_checked"), dict) and pr.get("sources_checked"):
            return pr
    tid = str(ticket or "").strip()
    if not tid:
        return None
    try:
        with open(_prep_receipt_state_path(), encoding="utf-8") as fh:
            doc = json.load(fh)
        _items = doc.get("items") if isinstance(doc, dict) else None
        item = _items.get(tid) if isinstance(_items, dict) else None
        if isinstance(item, dict) and isinstance(item.get("sources_checked"), dict) and item.get("sources_checked"):
            return item
    except Exception:
        pass
    return None


def prep_receipt_gate_check(ticket="", prep_res=None):
    """PREP_RECEIPT_STRICT=1: 도장 없는 실행/마감 차단(PREP_RECEIPT_MISSING).
    기본 STRICT=0 은 경고만 남기고 통과 · GATE=0 은 판정 없음(1초 롤백)."""
    if not prep_receipt_gate_on():
        return {"enabled": False, "strict": False, "ok": True, "reason": "PREP_RECEIPT_GATE_V1=0"}
    strict = prep_receipt_strict_on()
    stamp = _prep_receipt_lookup(ticket, prep_res)
    has = bool(stamp)
    out = {"enabled": True, "strict": strict, "stamp_present": has,
           "sources_checked": (stamp or {}).get("sources_checked") or {}}
    if has:
        out["ok"] = True
        return out
    if strict:
        out.update({"ok": False, "blocked": True, "reason": "PREP_RECEIPT_MISSING",
                    "warn": "prep_receipt 도장이 없습니다 — prep 단계(prep_receipt)를 먼저 실행하세요."})
        return out
    out.update({"ok": True, "warn": "PREP_RECEIPT_MISSING", "warning": "prep_receipt 도장 없음(경고 모드)"})
    return out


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


def limit_redesign_3q_on():
    return flag_on(LIMIT_REDESIGN_3Q_FLAG)


def limit_redesign_3q_strict_on():
    return os.getenv(LIMIT_REDESIGN_3Q_STRICT_FLAG, "0").strip().lower() in ("1", "true", "on", "yes")


def limit_redesign_3q_has_markers(text):
    """3문장 구조 표식: ①·②·③ 모두 있거나 원인·재설계·대체 모두 있어야 한다."""
    t = str(text or "")
    return all(m in t for m in LIMIT_REDESIGN_3Q_CIRCLED) or all(w in t for w in LIMIT_REDESIGN_3Q_WORDS)


def limit_redesign_3q_check(status="", reason="", extra_text=""):
    """보류/막힘/대기 기록 판정. LIMIT_REDESIGN_3Q_V1=0 이면 판정 없음(1초 롤백).
    상태표식(WAIT/HOLD/STOP/BLOCKED)과 사유의 한계 키워드가 둘 다 있을 때만 3문장 표식을 본다.
    기본 STRICT=0 은 경고(LIMIT_REDESIGN_3Q_MISSING)만 · STRICT=1 은 차단(blocked=True)."""
    if not limit_redesign_3q_on():
        return {"enabled": False, "skipped": True, "ok": True, "flag": LIMIT_REDESIGN_3Q_FLAG + "=0"}
    st = str(status or "").upper()
    status_hit = any(tok in st for tok in LIMIT_REDESIGN_3Q_STATUS_TOKENS)
    text = " ".join(str(x or "") for x in (reason, extra_text)).strip()
    m = LIMIT_REDESIGN_3Q_KEYWORD_RE.search(text)
    strict = limit_redesign_3q_strict_on()
    out = {"enabled": True, "flag": LIMIT_REDESIGN_3Q_FLAG, "version": LIMIT_REDESIGN_3Q_VERSION,
           "strict": strict, "status_hit": bool(status_hit), "keyword_hit": m.group(0) if m else "",
           "markers_ok": None, "applies": False}
    if not status_hit or not m:
        out["ok"] = True
        return out
    out["applies"] = True
    has = limit_redesign_3q_has_markers(text)
    out["markers_ok"] = has
    if has:
        out["ok"] = True
        return out
    if strict:
        out.update({"ok": False, "blocked": True, "warn": "LIMIT_REDESIGN_3Q_MISSING",
                    "reason": "LIMIT_REDESIGN_3Q_MISSING", "hint": LIMIT_REDESIGN_3Q_HINT})
    else:
        out.update({"ok": True, "warn": "LIMIT_REDESIGN_3Q_MISSING",
                    "warning": "한계 사유에 재설계 3문장(①/②/③) 없음(경고 모드)", "hint": LIMIT_REDESIGN_3Q_HINT})
    return out


def limit_redesign_3q_report_check(report):
    """stage_close 기록(report)의 상태·사유 묶음으로 문지기 판정."""
    if not isinstance(report, dict) or not limit_redesign_3q_on():
        return {"enabled": False, "skipped": True, "ok": True, "flag": LIMIT_REDESIGN_3Q_FLAG + "=0"}
    statuses = [str(report.get("status") or ""), str(report.get("outcome") or "")]
    texts = []
    for key in ("reason", "note", "hint"):
        v = report.get(key)
        if isinstance(v, str) and v.strip():
            texts.append(v)
    for sub in ("intake", "prep", "exec", "verify", "resume", "close"):
        d = report.get(sub)
        if isinstance(d, dict):
            for key in ("status", "outcome", "verdict", "reason", "note", "error", "hint"):
                v = d.get(key)
                if isinstance(v, str) and v.strip():
                    if key in ("status", "outcome", "verdict"):
                        statuses.append(v)
                    else:
                        texts.append(v)
    return limit_redesign_3q_check(" ".join(statuses), " ".join(texts))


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
    done_criteria = evaluate_done_criteria(ticket, goal, paths)  # read-only checks before execution
    prepass = run_recipe_prepass(ticket, goal, paths)  # Existing authorized route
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
        out, err, rc = run_cmd(cmd, timeout=45)
    # Fix #1 & #2: rc must be exact int 0 (not bool False), and recipe output/artifact must exist when artifact_path is expected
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
    if v11_prep_on() and not _v11p_reuse and ok and type(rc) is int and rc == 0:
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
                try:
                    j = _strict_json_obj(out.encode("utf-8", "replace")) if strict_json_result_on() else json.loads(out)
                    _issues = sum(len(v.get("issues", [])) for v in (j.get("routes") or {}).values())
                    ok = is_rc_zero(rc) and bool(j.get("canary_ok")) and bool(j.get("layout_canary_ok", True)) and _issues == 0
                except Exception:
                    ok = is_rc_zero(rc) and '"issues": []' in out
                _uichk = {"tool": "ui_dynamic_gate", "target": tgt, "route": ui_route, "rc": rc, "ok": ok, "hard_block": True, "tail": out[-600:]}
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
    if _vr_on:
        _res["route"] = _route_plan
        _res["target_hashes"] = _router5_target_hashes(all_targets)  # 조사라우터 재사용 판정용 대상별 sha256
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
    _final4_contract_observe(report)   # 261228 프로젝트4-6: 관찰 모드(차단 0) · 롤백 FINAL4_CONTRACT_V1=0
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
        if v11_consumption_on() and isinstance(report, dict) and "v11_consumption" not in report:
            report["v11_consumption"] = v11_consumption_report(report)
    except Exception:
        pass
    _resume_stamp_receipt(report)
    stamp_terminal_receipt(report, base)   # C2: run_id·정수 rc (chain 계산 전 필수)
    stamp_boundary_trace3(report)   # 261227 LASTSHOT-2: (ticket·lease_epoch·artifact_sha256) 영수증 자동 기록 · 롤백 BOUNDARY_TRACE3_V1=0
    stamp_in_toto_receipt(report)   # 261228 WORK_CORE↔IN_TOTO: 5요소(input_rev·worker·cmd·artifact_sha256·chain_digest) 직결 · 롤백 IN_TOTO_WORKCORE_WIRE_V1=0
    # 261228 CODEPACK-5: 완성된 영수증만 공유 — 임시파일(run_*.json.tmp.*는 읽는 쪽 조건 제외)에 다 쓴 뒤 교체
    _rcpt_tmp = "%s.tmp.%d" % (path, os.getpid())
    with open(_rcpt_tmp, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    os.replace(_rcpt_tmp, path)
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
    if _stg_close:
        _close_out["stage_signal"] = _stg_close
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
            if alias:
                if tid != alias and tid != ref_b:
                    continue
            else:
                if tid != sid and tid != ref_b:
                    continue
            p, meta = _fce._find_source_ticket(_qb, root, sid)
            if not p:
                res["held"].append({"ticket": sid, "reason": "ticket_not_open"})
                continue
            ev = _fce.evaluate_source_ticket(sid, str(p), link=ent,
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

    p_sr = sub.add_parser("strict-result", help="261228 공공리서치 ROUTER: 엄격 정형 결과 판정 precheck (STRICT_JSON_RESULT_V1 기본 ON · 롤백 0)")
    p_sr.add_argument("--file", default="-", help="원문 JSON 경로 (기본 '-' = 표준입력)")
    p_sr.add_argument("--expected", required=True, help='요청 신원 {"request_id":"..","scope":"..","version":".."}')
    p_sr.add_argument("--fields", required=True, help='payload 필드 타입 {"count":"int","note":"str","ok":"bool"}')
    p_sr.add_argument("--dry-run", action="store_true", default=argparse.SUPPRESS, help="261227-361 (85) dry-run 가드")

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
    p_run.add_argument("--dry-run", action="store_true", default=argparse.SUPPRESS, help="261227-361 (85) dry-run 가드")

    args = ap.parse_args()
    global _DRY_RUN_ACTIVE
    _DRY_RUN_ACTIVE = bool(getattr(args, "dry_run", False))
    if not is_enabled():
        print(json.dumps({"ok": True, "bypassed": "rollback_switch_0"}, ensure_ascii=False))
        return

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
        _sd_v = input_selfdiag(args.target, args.touched, args.artifact, args.rc, None, None,
                               bool(getattr(args, "skip_verify", False)), args.ticket)
        if _sd_v.get("ok") is not True:
            _sdv_res = {"stage": "verify", "ok": False, "mode": get_mode(), "reason": "input_selfdiag_blocked",
                        "INPUT_SELFDIAG": _sd_v, "missing": _sd_v.get("missing") or [],
                        "hint": _sd_v.get("hint") or "", "MISSING_ARG_HINT": _sd_v.get("hint") or "",
                        "checks": [], "ticket": args.ticket, "outcome": "BLOCKED_VERIFY",
                        "note": _sd_v.get("hint") or ""}
            print(json.dumps(_sdv_res, ensure_ascii=False, indent=2))
            print(_sd_v.get("hint") or "", file=sys.stderr)
            sys.exit(2)
        _ahint = _missing_arg_hint(args.target, args.touched, args.artifact, args.rc, bool(getattr(args, "skip_verify", False)), ticket=args.ticket)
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
    _sd_r = input_selfdiag(args.target, args.touched, args.artifact, args.rc, None, None,
                           bool(getattr(args, "skip_verify", False)), args.ticket)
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
    _ahint = _missing_arg_hint(args.target, args.touched, args.artifact, args.rc, bool(getattr(args, "skip_verify", False)), ticket=args.ticket)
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
    if flag_on("WORK_CORE_INTAKE_GATE_V1") and (report["intake"].get("blocked") or report["intake"].get("ok") is not True):
        report.update({"status": "BLOCKED_INTAKE", "outcome": "HOLD",
                       "hold": True, "reason": report["intake"].get("reason") or "intake_unverified"})
        report["close"] = {"stage": "close", "skipped": True, "reason": "intake_not_admitted"}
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


if __name__ == "__main__":
    main()
