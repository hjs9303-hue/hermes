#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""zero_token_diag_matcher.py — 반복 실패 0원 원인·처방 자동 매칭기 (V1)

목적
  - N100 에서 반복되는 오류 로그·실패 이벤트를 **LLM 호출 0회**로 즉시 진단한다.
  - 입력(읽기 전용):
      1) ~/.hermes/state/regression_cases.json   (자동 승격 예방주사 vac_* 포함)
      2) ~/.hermes/state/regression_latch.json   (영구 회귀 래치)
      3) ~/.hermes/state/lessons_work_core.md    (BLOCKED_VERIFY / READY_TO_CLOSE 교훈)
      4) 내장 N100 패턴 카탈로그(PATTERNS, 30종 이상)
  - 출력(dict, 키 6개 고정):
      {matched, cause, fix_hint, rollback_env, source, confidence}
      * 모르면 추측하지 않고 cause="UNKNOWN" · matched=False · confidence=0.0 을 돌려준다.
      * rollback_env 는 그 원인과 묶인 스위치(검증된 것만). 없으면 "" (빈 문자열).
        이 매처 자체를 끄는 스위치는 ZERO_DIAG_MATCHER_V1=0 (항상).

안전 규칙
  - 순수 Python stdlib (json/os/re/sys/time 밖에 안 씀).
  - 네트워크·LLM·서브프로세스 0회. 파일 쓰기 0회(상태 파일은 읽기만). 새 데몬/타이머/DB 0.
  - 속도: 모듈 로드 뒤 diagnose() 1회 < 50ms (실측 0.1ms 수준).

롤백
  ZERO_DIAG_MATCHER_V1=0  → diagnose() 는 matched=False, source="rollback" (아무것도 매칭하지 않음)

CLI
  python3 zero_token_diag_matcher.py diagnose "<오류 텍스트>" [--json]
  python3 zero_token_diag_matcher.py diagnose --stdin      # 한 줄에 한 샘플, JSON 한 줄씩 출력
  python3 zero_token_diag_matcher.py status [--json]
  python3 zero_token_diag_matcher.py list                  # 내장 패턴 목록
  (테스트용) ZERO_DIAG_STATE_DIR=/tmp/... 로 상태 폴더를 격리할 수 있다.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time

# ---------------------------------------------------------------- 상수
ROLLBACK_ENV = "ZERO_DIAG_MATCHER_V1"
ROLLBACK_SPEC = "ZERO_DIAG_MATCHER_V1=0"
SCHEMA = "zero_token_diag_matcher_v1"

DEFAULT_STATE_DIR = os.path.join(os.path.expanduser("~"), ".hermes", "state")
STATE_DIR_ENV = "ZERO_DIAG_STATE_DIR"

CASES_FILE = "regression_cases.json"
LATCH_FILE = "regression_latch.json"
LESSONS_FILE = "lessons_work_core.md"

CAUSE_UNKNOWN = "UNKNOWN"


# ---------------------------------------------------------------- 내장 N100 패턴 카탈로그 (>= 15종)
# confidence: 정규식이 얼마나 구체적인지의 값(0~1). 겹치면 높은 쪽이 이긴다.
# rollback_env: 그 원인과 묶인, 코드·보고서로 확인된 스위치만 적는다. 모르면 "".
PATTERNS = [
    {
        "cause": "timeout_no_heartbeat",
        "regex": r"timeout_no_heartbeat|no[_\s-]?heartbeat\b|하트비트\s*(?:없이|누락|타임아웃|끊김)",
        "fix_hint": "하트비트 없이 30분 넘게 멈춘 티켓이에요. 20분 안에 끝나는 단위로 쪼개고, 중간에 진행 기록(하트비트)을 먼저 남기세요.",
        "rollback_env": "",
        "confidence": 0.95,
    },
    {
        "cause": "sqlite_locked",
        "regex": r"database is locked|OperationalError:\s*database is locked|sqlite[^\n]{0,24}\blocked\b",
        "fix_hint": "SQLite가 다른 쓰기에 잠겨 busy_timeout을 넘긴 상태예요(research.db 로그 28건). RESEARCH_DB_BUSY_TIMEOUT_V1 기본값(15000ms)이 켜져 있는지 확인하고, 5초 간격 연속 실패면 백업·롤업과 시간대를 분리하세요.",
        "rollback_env": "RESEARCH_DB_BUSY_TIMEOUT_V1=0",
        "confidence": 0.95,
    },
    {
        "cause": "http_429_rate_limit",
        "regex": r"(?:HTTP|status(?:_code)?|code|error|err|rc)[^\n]{0,12}\b429\b|\b429\b[^\n]{0,24}(?:Too Many|rate|limit|quota|error|응답|요청|초과|과부하)|Too Many Requests|RESOURCE_EXHAUSTED|rate[_\s-]?limit(?:ed|_exceeded|\s*(?:exceeded|초과))",
        "fix_hint": "무료 LLM/API가 429(요청 한도)에 걸렸어요. 같은 호출은 캐시로 재사용하고 15~60초 백오프 뒤 한 번만 다시 시도하세요. Gemini 일일 한도(Individual quota reached)면 reset 시각까지 기다리거나 다른 무료 공급자로 우회하세요.",
        "rollback_env": "FREE_LLM_CIRCUIT_V1=0",
        "confidence": 0.93,
    },
    {
        "cause": "file_held",
        "regex": r"FILE_HELD|다른 일꾼이 이 파일을 쥐고|파일[이은]?\s*다른 일꾼[^\n]{0,10}(?:쥐고|잠금)",
        "fix_hint": "다른 일꾼이 이 파일을 수정 잠금 중이에요(FILE_HELD, rc=1). --force 금지·30초 안에 풀리면 재시도, 아니면 HOLD로 넘기고 보유자(who)가 끝나기를 기다리세요.",
        "rollback_env": "",
        "confidence": 0.95,
    },
    {
        "cause": "bad_address_rsync",
        "regex": r"Bad address\s*\(?14\)?|write failed[^\n]{0,30}Bad address|rsync[^\n]{0,60}Bad address",
        "fix_hint": "NAS(CIFS) 전송이 Bad address (14)로 끊긴 rsync rc=11 실패예요. 호스트 덤프는 보존돼 있으니 NAS 마운트 상태를 확인하고 다음 회차에 재시도하세요. 야간 NAS 지연 시간대와 백업 시간을 분리하세요.",
        "rollback_env": "",
        "confidence": 0.93,
    },
    {
        "cause": "rc124_timeout",
        "regex": r"\brc\s*[=:]?\s*124\b|\brc124\b|TimeoutExpired|SIGKILL[^\n]{0,24}(?:timeout|타임아웃|초과)|(?:timeout|타임아웃)[^\n]{0,20}SIGKILL",
        "fix_hint": "제한 시간을 넘겨 SIGKILL(rc=124)로 잘렸어요. 큰 단위를 쪼개고, nice 19로 굶는 작업은 HUB_JOB_NICE_LOAD_V1(load1≥8이면 nice 제외)과 ZERO_ROUTINES_WALL_BUDGET_SEC 벽시계 예산(240s)을 확인하세요.",
        "rollback_env": "ZERO_ROUTINES_WALL_BUDGET_SEC=0",
        "confidence": 0.94,
    },
    {
        "cause": "sha_mismatch",
        "regex": r"sha_mismatch(?:_after_verify)?|no_file_sha_evidence|sha256\s*(?:mismatch|불일치)|해시\s*(?:불일치|어긋|다름)",
        "fix_hint": "검증 뒤 파일 해시가 바뀌었거나(sha_mismatch_after_verify) 해시 증거가 없어요(no_file_sha_evidence). 수정을 멈추고 검증을 다시 돌려 영수증에 target_hashes/files_sha256을 남기세요. 확인용 1초 롤백: COMPLETION_EXIT_SHA_V1=0.",
        "rollback_env": "COMPLETION_EXIT_SHA_V1=0",
        "confidence": 0.94,
    },
    {
        "cause": "policy_gate_rc1",
        "regex": r"policy[_-]?gate[^\n]{0,24}rc\s*[=:]?\s*1\b|hub_core038_1h:policy-gate=rc1|policy_gate_rtc_detail[^\n]{0,24}rc[^\d]{0,3}1\b|ASSET_GATE\s+status=(?:fail|error)|STG_REPORT\s+status=(?:fail|error)|HUB_GUARD[^\n]{0,20}failures=[1-9]",
        "fix_hint": "policy_gate.py가 규칙 위반 1건 이상으로 rc=1을 냈어요. python3 policy_gate.py 출력의 위반 목록(RTC/STG/HUB/ASSET)에서 걸린 파일 한 곳만 고치세요. 잠금 없는 코어 파일 편집(HUB_UNLEASED_EDIT)이면 core_lock을 먼저 잡으세요.",
        "rollback_env": "",
        "confidence": 0.94,
    },
    {
        "cause": "core_lock_overrun",
        "regex": r"\"over_budget\"\s*:\s*true|\bover_budget\b[^\n]{0,20}true|core_lock[^\n]{0,24}(?:overrun|over_budget)|잠금[^\n]{0,20}예산\s*초과",
        "fix_hint": "코어 파일 잠금(core_lock)을 15초 예산 넘게 쥐었어요(hold_ms 15088~21104). 한 번에 파일 1개·작은 델타만 고치고 바로 release 하세요. 잠금 대기 2회(30초) 상한을 지키세요.",
        "rollback_env": "",
        "confidence": 0.90,
    },
    {
        "cause": "missing_verify_target",
        "regex": r"missing_verify_target|verify\s*target\s*(?:없음|누락|missing)",
        "fix_hint": "검증 대상 파일(verify target)이 비어 있어요. 티켓 DoD의 산출물 경로와 verify.target_hashes를 채운 뒤 다시 검증하세요.",
        "rollback_env": "",
        "confidence": 0.92,
    },
    {
        "cause": "selftest_fake_reply",
        "regex": r"selftest_fake_reply|형식뿐인\s*답장",
        "fix_hint": "근거·해시가 빠진 형식뿐인 답장 차단 시연 케이스예요. 완료 보고에는 산출물 경로·해시·검증 출력을 붙이세요.",
        "rollback_env": "",
        "confidence": 0.92,
    },
    {
        "cause": "provider_circuit_open",
        "regex": r"provider_circuit_open|circuit[_ -]?open\b|CB_OPEN_SKIP|\bCB_OPEN\b|회로\s*차단기?[^\n]{0,8}(?:열|열림|open)",
        "fix_hint": "LLM 공급자 회로 차단기가 열려 있어요. 1순위 공급자를 건너뛰어 fallback으로 가거나 15분 뒤 회로가 닫힌 뒤 재시도하세요. 회로 판독만 끄려면 FREE_LLM_CIRCUIT_V1=0.",
        "rollback_env": "FREE_LLM_CIRCUIT_V1=0",
        "confidence": 0.92,
    },
    {
        "cause": "pool_full",
        "regex": r"\bpool_full\b|worker\s*pool\s*(?:full|가득)|일꾼\s*(?:풀|슬롯)[^\n]{0,4}(?:가득|꽉|full)",
        "fix_hint": "일꾼 풀이 꽉 차서 깨우기가 억제됐어요(pool_full). 슬롯이 비면 다음 회차에 자동으로 다시 깨웁니다. 반복 호출하지 마세요.",
        "rollback_env": "",
        "confidence": 0.92,
    },
    {
        "cause": "syntax_error",
        "regex": r"\bSyntaxError\b|\bIndentationError\b|\bPY_COMPILE_FAIL\b|py_compile[^\n]{0,20}(?:fail|실패|rc=1)",
        "fix_hint": "파이썬 문법 오류예요. python3 -m py_compile <파일> 한 번으로 줄·열을 확인하고 그 자리만 고치세요.",
        "rollback_env": "",
        "confidence": 0.93,
    },
    {
        "cause": "disk_full",
        "regex": r"No space left on device|\bENOSPC\b|inode[^\n]{0,12}(?:고갈|exhaust)|디스크[^\n]{0,6}(?:가득|꽉)",
        "fix_hint": "디스크나 아이노드가 가득 찼어요. 가장 큰 로그·임시파일부터 용량을 확인하세요(삭제는 사람 승인 후).",
        "rollback_env": "",
        "confidence": 0.92,
    },
    {
        "cause": "ui_dynamic_gate_fail",
        "lesson_keys": ["ui_dynamic_gate"],
        "regex": r"\bui_dynamic_gate\b|UI\s*동적\s*게이트",
        "fix_hint": "UI 동적 게이트가 실패했어요. 해당 화면을 띄워 콘솔 오류·가로 넘침·빈 카드가 없는지 눈으로 보고, 그다음 검사 명령을 직접 다시 돌리세요.",
        "rollback_env": "",
        "confidence": 0.90,
    },
    {
        "cause": "done_check_gate_fail",
        "lesson_keys": ["done_check_gate"],
        "regex": r"\bdone_check_gate\b|완료\s*조건\s*게이트",
        "fix_hint": "완료조건 게이트(done_check_gate)가 막았어요. 티켓 DoD 문장을 체크리스트로 옮겨 누락 항목을 먼저 채우세요.",
        "rollback_env": "",
        "confidence": 0.90,
    },
    {
        "cause": "quota_exhausted",
        "regex": r"quota\s*(?:exceeded|exhausted|reached|소진)|limit_waiting\b|QUOTA_BURN|할당량\s*(?:소진|초과)|일일\s*한도\s*(?:초과|소진)|사용량\s*한도",
        "fix_hint": "무료 API 한도(쿼터)를 다 썼어요. reset 시각까지 기다리거나 다른 무료 공급자/캐시로 우회하세요. 같은 호출을 반복하지 마세요.",
        "rollback_env": "",
        "confidence": 0.90,
    },
    {
        "cause": "lease_expired",
        "regex": r"expired_lease|lease\s*(?:expired|만료|회수)|임대\s*(?:만료|회수)",
        "fix_hint": "일꾼 임대(lease)가 만료돼 회수된 티켓이에요. 대기열로 돌아가면 다음 주기에 자동 재선점됩니다. 중복으로 새 티켓을 만들지 마세요.",
        "rollback_env": "",
        "confidence": 0.90,
    },
    {
        "cause": "stale_daemon",
        "regex": r"stale_daemon|older_than_queue_db|유령\s*선점|stale\s*pid",
        "fix_hint": "큐 DB보다 오래된 데몬 PID가 남아 있다는 경고예요. 그 PID가 살아 있는지 ps -p로 확인하고, 죽었으면 다음 재시작 회차에 정리됩니다.",
        "rollback_env": "",
        "confidence": 0.90,
    },
    {
        "cause": "silent_except_io",
        "regex": r"silent_except_io|조용한\s*(?:실패|예외\s*삼킴)",
        "fix_hint": "except Exception: pass 같은 조용한 예외 삼킴이 기준치를 넘었어요. 새로 늘어난 파일에 [io_warn] 로그를 남기세요.",
        "rollback_env": "",
        "confidence": 0.90,
    },
    {
        "cause": "oom_killed",
        "regex": r"Out of memory|\bOOM(?:Killed|Killer)?\b|Killed process|Cannot allocate memory|메모리\s*부족",
        "fix_hint": "메모리 부족(OOM)으로 프로세스가 종료됐어요. 한 번에 읽는 파일을 줄이거나 분할 처리하세요.",
        "rollback_env": "",
        "confidence": 0.90,
    },
    {
        "cause": "gitleaks_leak",
        "regex": r"gitleaks[^\n]{0,40}(?:leak|detected|rc\s*=\s*1)|secret\s*(?:leak|detected)",
        "fix_hint": "비밀값 스캔(gitleaks)에 걸렸어요. 토큰·키를 코드에서 빼고 환경변수·금고 참조로 바꾼 뒤 다시 검사하세요.",
        "rollback_env": "",
        "confidence": 0.90,
    },
    {
        "cause": "permission_denied",
        "regex": r"Permission denied|\bEACCES\b|Operation not permitted",
        "fix_hint": "파일 권한이 없어 막혔어요(Permission denied). 소유자·모드(444/664)를 확인하고, 강제 chmod 전에 core_lock 점유부터 보세요.",
        "rollback_env": "",
        "confidence": 0.88,
    },
    {
        "cause": "file_not_found",
        "regex": r"FileNotFoundError|No such file or directory|\bENOENT\b",
        "fix_hint": "파일 경로가 없어요(FileNotFoundError). 티켓 DoD에 적힌 실제 경로인지 확인하고, 상대경로 대신 절대경로로 쓰세요.",
        "rollback_env": "",
        "confidence": 0.88,
    },
    {
        "cause": "board_busy",
        "regex": r"\bBOARD_BUSY\b|\bQUEUE_ORDER_BLOCK\b|queue[_\s]?db[^\n]{0,20}(?:busy|locked|잠김)",
        "fix_hint": "큐 보드 잠금(BOARD_BUSY·rc=75·QUEUE_ORDER_BLOCK)으로 밀린 상태예요. 잠금 대기는 2회(30초)까지만 하고, 다른 슬롯이 끝나면 자동으로 풀립니다.",
        "rollback_env": "",
        "confidence": 0.88,
    },
    {
        "cause": "sqlite_no_timeout",
        "regex": r"sqlite_no_timeout|sqlite3\.connect[^\n]{0,40}(?:no timeout|timeout\s*없|timeout\s*누락)",
        "fix_hint": "sqlite3.connect에 timeout/busy_timeout이 없어요. timeout=15와 PRAGMA busy_timeout=15000을 함께 주세요.",
        "rollback_env": "",
        "confidence": 0.88,
    },
    {
        "cause": "dead_nas_glob_board",
        "regex": r"dead_nas_glob_board|/mnt/nas[^\n]{0,30}(?:unreachable|없|죽|끊)|NAS\s*(?:마운트|연결)[^\n]{0,10}(?:끊|죽|없)",
        "fix_hint": "NAS 경로가 죽어 있어 항목을 못 읽었어요(dead_nas_glob_board). NAS 마운트 상태를 먼저 확인하고, 없으면 건너뛰도록 처리하세요.",
        "rollback_env": "",
        "confidence": 0.88,
    },
    {
        "cause": "ratchet_increased",
        "regex": r"RATCHET_NEW_DEBT|ratchet__[^\n]{0,40}increased|new=\d+\s*total=\d+\s*baseline=\d+",
        "fix_hint": "품질 기준선(ratchet baseline)을 넘었다는 경고예요. 새로 늘어난 파일 1곳을 고치고, baseline 상향은 승인 후에만 하세요.",
        "rollback_env": "",
        "confidence": 0.86,
    },
    {
        "cause": "rsync_rc11",
        "regex": r"rsync[^\n]{0,40}\brc\s*[=:]?\s*11\b|rsync rc=11",
        "fix_hint": "rsync rc=11은 파일 전송 중 오류(I/O·권한·Bad address)예요. stderr의 write failed 줄을 먼저 확인하세요.",
        "rollback_env": "",
        "confidence": 0.86,
    },
    {
        "cause": "verify_fail",
        "regex": r"\bverify_fail\b|BLOCKED_VERIFY",
        "fix_hint": "자동 검증이 실패했어요. 완료를 말하기 전에 티켓의 검사 명령(py_compile·gitleaks·done_check_gate 등)을 직접 한 번 돌려 통과부터 확인하세요.",
        "rollback_env": "",
        "confidence": 0.85,
    },
    {
        "cause": "load_gate_block",
        "regex": r"load_gate_block|부하\s*게이트|HEALTHY_AI\b|AIMD[^\n]{0,20}(?:block|halve|차단)",
        "fix_hint": "시스템 부하가 높아 부하 게이트(load_gate)가 새 작업을 잠시 막은 상태예요. 기다리면 자동으로 풀립니다(순서는 유지).",
        "rollback_env": "LOAD_GATE_AIMD_V1=0",
        "confidence": 0.85,
    },
    {
        "cause": "lock_held",
        "regex": r"\block_held\b|lock held|락\s*점유",
        "fix_hint": "다른 작업이 잠금을 쥐고 있어 깨우기가 잠시 건너뛰어졌어요(lock_held). 잠금이 풀리면 다음 주기에 다시 깨웁니다 — 재시도 폭주 금지.",
        "rollback_env": "",
        "confidence": 0.85,
    },
    {
        "cause": "upstream_5xx",
        "regex": r"HTTP[^\n]{0,12}(?:502|503|504)\b|Bad Gateway|Service Unavailable|Gateway Timeout",
        "fix_hint": "외부 서버가 502/503/504로 응답했어요. 잠시 뒤 한 번만 재시도하고, 계속되면 공급자 상태를 확인하세요.",
        "rollback_env": "",
        "confidence": 0.85,
    },
    {
        "cause": "connection_error",
        "regex": r"Connection refused|Connection reset by peer|Network is unreachable|Name or service not known|Temporary failure in name resolution",
        "fix_hint": "연결이 거부·리셋됐거나 이름 해석이 안 돼요. 대상 서비스(포트)가 떠 있는지 먼저 보고, 꺼져 있으면 재시작 회차를 기다리세요.",
        "rollback_env": "",
        "confidence": 0.85,
    },
    {
        "cause": "lock_timeout",
        "regex": r"lock\s*timeout|flock[^\n]{0,20}(?:timeout|failed|실패)|잠금[^\n]{0,10}(?:타임아웃|실패|대기 초과)",
        "fix_hint": "잠금 대기 시간이 초과됐어요. 잠금을 오래 쥐는 작업을 쪼개고, 대기는 30초·2회 상한을 지키세요.",
        "rollback_env": "",
        "confidence": 0.82,
    },
    {
        "cause": "request_timeout",
        "regex": r"ReadTimeout|ConnectTimeout|read timed out|connection timed out",
        "fix_hint": "외부 요청이 응답 시간을 넘겼어요(timeout). 타임아웃을 늘리기보다 요청 단위를 쪼개고 1회만 재시도하세요.",
        "rollback_env": "",
        "confidence": 0.82,
    },
    {
        "cause": "wake_cooldown_skip",
        "regex": r"\bcooldown_skip\b|쿨다운[^\n]{0,6}건너",
        "fix_hint": "같은 일꾼이 쿨다운 중이라 깨우기를 건너뛰었어요(정상 동작). 쿨다운이 끝나면 다음 회차에 자동으로 다시 시도합니다.",
        "rollback_env": "",
        "confidence": 0.80,
    },
]

# 미리 컴파일 (모듈 로드 1회)
for _p in PATTERNS:
    _p["_re"] = re.compile(_p["regex"], re.IGNORECASE)


# ---------------------------------------------------------------- 공통 유틸
def enabled():
    """롤백 스위치. ZERO_DIAG_MATCHER_V1=0 이면 False."""
    return os.environ.get(ROLLBACK_ENV, "1").strip() != "0"


def _state_dir(state_dir=None):
    if state_dir:
        return state_dir
    return os.environ.get(STATE_DIR_ENV) or DEFAULT_STATE_DIR


def _read_json(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        return d if isinstance(d, dict) else None
    except Exception:
        return None


def _read_text(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return f.read()
    except Exception:
        return ""


def _token_match(low_text, token):
    """텍스트(소문자) 안에 토큰이 '단어 경계'로 있는지. 식별자가 아니면 부분 문자열."""
    tok = str(token or "").strip().lower()
    if len(tok) < 3:
        return False
    if re.fullmatch(r"[a-z0-9_]+", tok):
        pat = r"(?<![a-z0-9_])" + re.escape(tok) + r"(?![a-z0-9_])"
        return re.search(pat, low_text) is not None
    return tok in low_text


def _unknown_result():
    return {
        "matched": False,
        "cause": CAUSE_UNKNOWN,
        "fix_hint": "알려진 N100 패턴·회귀 사례·교훈과 맞지 않아요. 억지로 추측하지 않으니, 원문 로그 3~5줄과 파일명을 함께 사람에게 넘기세요.",
        "rollback_env": "",
        "source": "none",
        "confidence": 0.0,
    }


def _disabled_result():
    return {
        "matched": False,
        "cause": CAUSE_UNKNOWN,
        "fix_hint": "ZERO_DIAG_MATCHER_V1=0 롤백 상태 — 0원 진단 매칭을 건너뜁니다.",
        "rollback_env": ROLLBACK_SPEC,
        "source": "rollback",
        "confidence": 0.0,
    }


# ---------------------------------------------------------------- 학습 데이터 파서
_LATCH_TOKEN_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]{3,}|[A-Za-z0-9_]+\.[A-Za-z0-9_]+")
_LESSON_FAIL_RE = re.compile(
    r"^-\s+\[(\d{4}-\d{2}-\d{2} \d{2}:\d{2})\]\s+([^|]+?)\s+\|\s+"
    r"(?:BLOCKED_VERIFY|READY_TO_CLOSE)\s+\(([^)]*)\)"
)
_STOPWORDS = frozenset(
    "from import required regex forbidden files pattern with error errors python file files line "
    "lines true false none http https html json that this when then into only more than have been "
    "will should would could about after before under over between through during without within "
    "against because while where which what there here they them their your also just like some "
    "such very much many most make made take taken does done being were was are not but can may "
    "must use used using all any and the to in on is it as at by be do if no so up we he she my me "
    "an a i s t".split()
)


def _is_strong_token(tok):
    """래치 매칭에 쓸 '희소 식별자' 인지: 8자 이상, 언더스코어/점 포함, 또는 중간 대문자."""
    if len(tok) >= 8:
        return True
    if "_" in tok or "." in tok:
        return True
    return any(c.isupper() for c in tok[1:])


def _latch_tokens(case, guard_regex):
    """래치 케이스에서 희소 식별자 토큰과 컴파일된 guard 정규식을 뽑는다."""
    parts = [str(case.get("id") or ""), str(case.get("title") or ""), str(case.get("symptom") or "")]
    guard = case.get("guard") or {}
    if isinstance(guard, dict) and guard.get("pattern"):
        parts.append(str(guard.get("pattern")))
    seen, strong = set(), []
    for raw in _LATCH_TOKEN_RE.findall(" ".join(parts)):
        tok = raw.strip("._-").lower()
        if len(tok) < 4 or tok in _STOPWORDS or tok in seen:
            continue
        if tok.isdigit():
            continue
        seen.add(tok)
        if _is_strong_token(raw.strip("._-")) or _is_strong_token(tok):
            strong.append(tok)
    gre = None
    if isinstance(guard, dict) and guard.get("pattern"):
        try:
            gre = re.compile(str(guard["pattern"]), re.MULTILINE)
        except re.error:
            gre = None
    return strong, gre


def _parse_lessons(text):
    """lessons_work_core.md 의 실패 교훈 줄에서 사유 토큰을 센다."""
    out = {}
    for line in (text or "").splitlines():
        m = _LESSON_FAIL_RE.match(line.strip())
        if not m:
            continue
        ts, ticket, reasons = m.group(1), m.group(2).strip(), m.group(3)
        for raw in reasons.split(","):
            r = raw.strip()
            if r.startswith("checks_failed:"):
                r = r[len("checks_failed:"):].strip()
            if not r or r.lower() == "unknown":
                continue
            rec = out.setdefault(r, {"count": 0, "ticket": ticket, "last_ts": ts})
            rec["count"] += 1
            rec["last_ts"] = ts
            rec["ticket"] = ticket
    return out


# ---------------------------------------------------------------- 매처
class DiagMatcher(object):
    """상태 파일을 한 번만 읽고(스냅샷) diagnose(text) 를 여러 번 호출한다. 쓰기 0."""

    def __init__(self, state_dir=None):
        self.state_dir = _state_dir(state_dir)
        self.loaded_at = None
        self.cases = []
        self.latches = []
        self.lessons_reasons = {}
        self.lesson_lines = 0
        self._by_lesson_source = False
        self.load()

    # -- 스냅샷 로드(읽기 전용)
    def load(self):
        self.loaded_at = time.time()
        self.cases = self._load_cases()
        self.latches = self._load_latches()
        text = _read_text(os.path.join(self.state_dir, LESSONS_FILE))
        self.lesson_lines = len(text.splitlines())
        self.lessons_reasons = _parse_lessons(text)
        return self

    def _load_cases(self):
        d = _read_json(os.path.join(self.state_dir, CASES_FILE))
        out = []
        if not d:
            return out
        for c in d.get("cases") or []:
            if not isinstance(c, dict):
                continue
            vac = c.get("vaccine") if isinstance(c.get("vaccine"), dict) else {}
            reason = str(c.get("reason") or vac.get("cause") or "").strip()
            tokens = []
            if reason:
                tokens.append(reason)
            vcause = str(vac.get("cause") or "").strip()
            if vcause and vcause not in tokens:
                tokens.append(vcause)
            ckey = str(vac.get("cause_key") or "").strip()
            if ckey:
                tokens.append(ckey)
            out.append({
                "id": str(c.get("id") or ""),
                "reason": reason,
                "tokens": tokens,
                "detail": str(c.get("detail") or ""),
                "vaccine_hint": str(vac.get("hint") or ""),
                "hits": int(c.get("hits") or 0),
                "status": str(c.get("status") or ""),
            })
        # 예방주사(승격 케이스)를 먼저
        out.sort(key=lambda x: (0 if x["id"].startswith("vac_") else 1, -x["hits"]))
        return out

    def _load_latches(self):
        d = _read_json(os.path.join(self.state_dir, LATCH_FILE))
        out = []
        if not d:
            return out
        for c in d.get("cases") or []:
            if not isinstance(c, dict):
                continue
            strong, gre = _latch_tokens(c, None)
            out.append({
                "id": str(c.get("id") or ""),
                "title": str(c.get("title") or ""),
                "fix": str(c.get("fix") or ""),
                "strong": strong,
                "guard_re": gre,
            })
        return out

    # -- 매칭
    def diagnose(self, text):
        if not enabled():
            return _disabled_result()
        raw = "" if text is None else str(text)
        if not raw.strip():
            return _unknown_result()
        low = raw.lower()

        # 1) regression_cases.json — 예방주사·오답노트 (학습된 실제 사례)
        case_hit = None
        for c in self.cases:
            for tok in c["tokens"]:
                if _token_match(low, tok):
                    case_hit = (c, tok)
                    break
            if case_hit:
                break
        if case_hit:
            c, tok = case_hit
            cause = c["reason"] or tok
            builtin = _builtin_by_cause(cause)
            if not builtin and "|" in cause:
                builtin = _builtin_by_cause(cause.split("|")[0].split(":")[-1])
            if builtin:
                hint = builtin["fix_hint"]
                rb = builtin["rollback_env"]
            else:
                hint = c["vaccine_hint"] or c["detail"] or "같은 원인의 이전 실패 사례가 regression_cases.json에 있어요."
                rb = ""
            return {
                "matched": True,
                "cause": cause,
                "fix_hint": hint,
                "rollback_env": rb,
                "source": "regression_cases:" + (c["id"] or "?"),
                "confidence": 0.97,
            }

        # 2) regression_latch.json — 영구 회귀 래치 (guard 정규식 또는 희소 식별자)
        latch_hit = None
        for c in self.latches:
            if c["guard_re"] is not None:
                try:
                    if c["guard_re"].search(raw):
                        latch_hit = (c, 0.93)
                        break
                except Exception:
                    pass
            hits = [t for t in c["strong"] if _token_match(low, t)]
            if hits:
                latch_hit = (c, 0.92 if len(hits) >= 2 else 0.88)
                break
        if latch_hit:
            c, conf = latch_hit
            return {
                "matched": True,
                "cause": c["id"] or "regression_latch",
                "fix_hint": c["fix"] or c["title"] or "영구 회귀 래치에 걸린 원인이에요.",
                "rollback_env": "REGRESSION_LATCH_V1=0",
                "source": "regression_latch:" + (c["id"] or "?"),
                "confidence": conf,
            }

        # 3) 내장 N100 패턴 카탈로그
        best = None
        for idx, p in enumerate(PATTERNS):
            if p["_re"].search(raw):
                key = (p["confidence"], -idx)
                if best is None or key > best[0]:
                    best = (key, p)
        if best is not None:
            p = best[1]
            _keys = [p["cause"]] + list(p.get("lesson_keys") or [])
            in_lessons = any(k in self.lessons_reasons for k in _keys)
            return {
                "matched": True,
                "cause": p["cause"],
                "fix_hint": p["fix_hint"],
                "rollback_env": p["rollback_env"],
                "source": "builtin+lessons_work_core.md" if in_lessons else "builtin",
                "confidence": p["confidence"],
            }

        # 4) lessons_work_core.md 에만 있는 사유(데이터 주도 — 내일 새 사유가 생겨도 잡힘)
        for reason, info in sorted(self.lessons_reasons.items(), key=lambda kv: -kv[1]["count"]):
            if _token_match(low, reason):
                return {
                    "matched": True,
                    "cause": reason,
                    "fix_hint": "lessons_work_core.md 에 %d회 반복된 실패 사유(%s)예요. 같은 원인의 이전 티켓(%s) 기록을 먼저 확인하세요."
                    % (info["count"], reason, info["ticket"]),
                    "rollback_env": "",
                    "source": "lessons_work_core.md",
                    "confidence": 0.78,
                }

        # 5) 모르면 정직하게 UNKNOWN
        return _unknown_result()

    # -- 상태 요약(읽기 전용)
    def status(self):
        d = {
            "schema": SCHEMA,
            "enabled": enabled(),
            "rollback_env": ROLLBACK_SPEC,
            "state_dir": self.state_dir,
            "pattern_count": len(PATTERNS),
            "learned": {
                "regression_cases": len(self.cases),
                "regression_latch": len(self.latches),
                "lessons_lines": self.lesson_lines,
                "lessons_reasons": len(self.lessons_reasons),
                "lessons_reason_names": sorted(self.lessons_reasons),
            },
            "llm_calls": 0,
            "readonly": True,
        }
        if not d["enabled"]:
            d["note"] = "ZERO_DIAG_MATCHER_V1=0 — 매칭 꺼짐"
        return d


def _builtin_by_cause(cause):
    c = str(cause or "").strip().lower()
    for p in PATTERNS:
        if p["cause"] == c:
            return p
    return None


# ---------------------------------------------------------------- 편의 함수
def diagnose(text, state_dir=None):
    """원샷 편의 함수(매 호출 상태 재로드 — 배치에서는 DiagMatcher 재사용 권장)."""
    return DiagMatcher(state_dir=state_dir).diagnose(text)


# ---------------------------------------------------------------- CLI
USAGE = """zero_token_diag_matcher.py — 반복 실패 0원 원인·처방 매칭기 (LLM 0회 · 읽기 전용)

사용:
  python3 zero_token_diag_matcher.py diagnose "<오류 텍스트>"   # JSON 1줄 출력
  python3 zero_token_diag_matcher.py diagnose --stdin            # 한 줄씩 JSON 출력
  python3 zero_token_diag_matcher.py status                      # 상태 요약 JSON
  python3 zero_token_diag_matcher.py list                        # 내장 패턴 cause 목록

롤백: ZERO_DIAG_MATCHER_V1=0
출력: {matched, cause, fix_hint, rollback_env, source, confidence}
"""


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help", "help"):
        sys.stdout.write(USAGE)
        return 0
    cmd = args[0]
    rest = [a for a in args[1:] if a != "--json"]

    if cmd == "status":
        print(json.dumps(DiagMatcher().status(), ensure_ascii=False))
        return 0
    if cmd == "list":
        for p in PATTERNS:
            print("%-24s %.2f  %s" % (p["cause"], p["confidence"], p["rollback_env"] or "-"))
        print("patterns=%d rollback=%s" % (len(PATTERNS), ROLLBACK_SPEC))
        return 0
    if cmd == "diagnose":
        m = DiagMatcher()
        if "--stdin" in rest:
            for line in sys.stdin.read().splitlines():
                if not line.strip():
                    continue
                print(json.dumps(m.diagnose(line), ensure_ascii=False))
            return 0
        text = " ".join(rest)
        print(json.dumps(m.diagnose(text), ensure_ascii=False))
        return 0
    # 서브커맨드 없이 텍스트만 준 경우도 diagnose
    print(json.dumps(DiagMatcher().diagnose(" ".join(args)), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
