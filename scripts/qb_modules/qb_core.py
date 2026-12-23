"""Shared helpers and constants for queue_board (QB_1SPLIT_V1)."""
"""queue_board.py v4 — 백로그 큐(폴더형) 로컬 보드. LLM 호출 0.

폴더가 곧 상태다:
  <root>/대기/            아무도 안 잡은 티켓
  <root>/진행중/<who>/    선점한 티켓
  <root>/완료/            끝난 티켓

v5 추가 (2026-12-12 pickle_2, 지우님 결정 #165):
  * 반납 기준을 30분(REAP_TTL_SEC=1800, 환경변수 QUEUE_REAP_TTL_SEC로 조정)으로 바꿨다. 일하는 사람은 30분마다 진행 기록(touch)을 남긴다.
  * 반납 때 return_count 를 올리고, 2회 이상 반납된 티켓은 owner 를 any 로 풀어 다른 사람이 가져가게 하고 피클에게 /events 로 알린다.

v6 추가 (2026-12-13 pickle_2, 261212-277):
  * 가짜 완료 벌칙: 가짜 완료로 잡힌 횟수가 기준(기본 2회, QUEUE_FAKE_BAN_THRESHOLD)에 닿으면
    그 일꾼은 헤르메스 티켓을 next/claim 에서 받지 못한다. 그 일꾼의 대기 중 헤르메스 티켓은
    키링2·피클2에게 돌아가며 넘긴다(fake_handover_from 표시 — 넘긴 일꾼은 다시 못 잡는다).
    장부는 ~/.hermes/state/queue_board.json
    (fake_completions / fake_banned). 보기·걸기·풀기: queue_board.py ban [--who X] [--list] [--clear]

v7 추가 (2026-12-13, 다섯 가지 결정):
  * 완료할 때 결과, 확인 방법, 다시 쓸 것, 실패 모양, 증거 자리 다섯 줄이
    티켓 진행 기록에 있어야 한다. 하나라도 빠지면 완료로 옮기지 않는다.
    --no-gate 와 gate: off 로도 이 검사는 끌 수 없다. 옛 완료는 되돌리지 않는다.
    검사, 점검, 조사 일은 보고서 자리가 증거면 되고 바뀐 파일이 없어도 된다.
    코드 일은 바뀐 파일 자리가 증거여야 한다.

v3 추가 (2026-12-11 피클):
  * done 시 티켓의 verify_cmd 를 먼저 실행해 exit 0 일 때만 완료/ 이동 + /events done.
    실패하면 오류를 그대로 출력하고 티켓을 그 자리에 둔다(거짓 완료 차단).
  * next 시 대기/에 집을 티켓이 없으면 상시 순환 풀(상시_풀.json)에서 1건을 자동 생성해 반환.
    풀까지 소진되면 POST /events 로 "백로그 고갈 · 새 오더 요청"을 쏜다.

v4 추가 (2026-12-12 뮤즈):
  * resume_after: 한도에 걸린 티켓을 밖에서 지켜보는 쪽(감시자·조율)이
    대기로 돌릴 때 "다시 시작할 시간"(예: resume_after: "2026-12-12 04:00")을
    티켓 앞부분에 적는다. 그 시간이 안 지난 티켓은 next/claim이 가져가지
    못하고, 시간이 지나면 다시 가져갈 수 있다.
  * release 명령: 진행중 티켓을 대기로 돌리면서 resume_after를 적는다.
    (한도에 걸린 일꾼은 스스로 적을 수 없어서 감시자·조율 쪽이 쓴다)
  * handoff(넘기기)는 resume_after와 관계없이 되고, 넘기면 대기 시간도 함께 풀린다.

사용)
  python3 ~/.hermes/scripts/queue_board.py list
  python3 ~/.hermes/scripts/queue_board.py next --who keyring
  python3 ~/.hermes/scripts/queue_board.py done --id Q2 --summary "..." --files a.pdf,b.pdf
  python3 ~/.hermes/scripts/queue_board.py block --id Q5 --reason "관리자 승인 필요" --decision-owner "총괄팀" --resume-after "2026-12-20"  # 보류 세 칸 필수
  python3 ~/.hermes/scripts/queue_board.py add --title "..." --owner keyring --priority 2 --content "..."
  (sync 은퇴 2026-12-22: 옛 상태 파일을 재생성하지 않음)
  python3 ~/.hermes/scripts/queue_board.py normalize        # priority를 상/중/하 1/2/5로 접기 (백업 후)
  python3 ~/.hermes/scripts/queue_board.py cancel --id AP010 --summary "..."
  python3 ~/.hermes/scripts/queue_board.py handoff --id AP014 --to hermes --summary "..."
  python3 ~/.hermes/scripts/queue_board.py release --id AP067 --resume-after "2026-12-12 04:00" --summary "한도 초기화 대기"
  python3 ~/.hermes/scripts/queue_board.py rework --list        # 가짜 완료 재작업 대기 보기
  python3 ~/.hermes/scripts/queue_board.py rework --id 261213-77 --to keyring_2 --summary "수동 인계"
우선순위 3단계: 상=1(0/P0/1/P1/high) · 중=2(2/3/P2/빈값·기본) · 하=5(4/5/9/normal/low). 원표기는 priority_raw 보존 (261221-CLS3-P1)
옵션: --root PATH(기본 공용 백로그_큐), --no-event, --who

v8 추가 (2026-12-14, 261214-47):
  * 가져가기(claim/next)·진행 기록(touch)·완료(done)·반납(release/block 자동반납)·
    넘기기(handoff)가 상태 이벤트를 자동 발행한다. 이벤트 요약에 티켓 번호·사람·
    단계·다음 할 일 3줄이 들어가 파일 열지 않고 게시판만 봐도 움직임이 보인다.
    다음 할 일은 --next, 본문 체크리스트, 단계별 기본값 순으로 채운다.
  * 넘길 때(handoff) 체크리스트 필수: 할 일 3~5단계·확인 방법·되돌리기.
    본문 '인수인계 체크리스트' 절이나 --checklist 로 주고, 없으면 넘기지 않는다.


v9 추가 (2026-12-16 pickle_2, 261216-168 1단계):
  * 검증·게이트·증거검사 보조 함수군은 queue_board_verify.py, 알림 보조 함수군은
    queue_board_notify.py 로 나눴다. 이 파일은 그 이름들을 다시 불러 그대로 쓴다.

v10 추가 (2026-12-18 pickle_2, 261216-51):
  * 대기 정렬을 일의 4분면(긴급중요·중요여유·긴급단순·나중에) + 동적 점수(긴급·중요·
    규모·나이)로 바꿨다. pick_next 와 list 가 같은 order_key 를 쓴다.
    QUEUE_SORT=legacy 로 예전(우선순위 숫자·이름) 정렬을 그대로 재현할 수 있다.
    확인: queue_board.py quadrant --compare
"""


import sys as _qdb_sys
if "/home/fred9303/.hermes/scripts" not in _qdb_sys.path:
    _qdb_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import qdb_query
import argparse


import json


import os


from hermes_secrets import read as _hs_read  # 2026-12-13 피클4: 비밀 단일 입구


import re


import shutil


import subprocess


import sys


import tempfile


import time


import urllib.request


from datetime import datetime, timedelta


from pathlib import Path


_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))


if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)


try:
    import completion_five as _five
except Exception:  # 검사를 못 불러오면 완료를 막는다(아래 _close 참고)
    _five = None


try:
    import hold_three as _hold
except Exception:  # 검사를 못 불러오면 보류를 막는다(아래 _close 참고)
    _hold = None


from queue_board_notify import (
    EVENTS_URL, TOKEN, say, post_event, _STAGE_NEXT, _split_steps, _checklist_section, _extract_next_steps,
    _validate_handoff_checklist, _status_event,
)


from queue_board_verify import (
    VERIFY_TIMEOUT, get_verify_cmd, run_verify, _VERIFY_L3_RE, _VERIFY_L1_RE, _VERIFY_L0_RE, verify_level,
    _VERIFY_LEVEL_WORD, FAKE_EMPTY_RE, DOC_SUFFIXES, GATE_ROOTS, _gate_declared_output, _GATE_BASES,
    _GATE_SKIP_DIRS, GATE_MAX_DEPTH, _gate_walk_find, _gate_find_file, _gate_is_code_ticket,
    CODE_FILE_SUFFIXES, _gate_files_are_code, _gate_modified_after_claim, run_gate, VERIFY_ONLY_LOG,
    VERIFY_ONLY_MIN_BYTES, _VERIFY_KIND_WORDS, _CODE_KIND_WORDS, _VERIFY_DOC_SUFFIXES, _gate_ticket_kind,
    _gate_is_verify_only, _gate_verify_evidence, _gate_verify_only_pass, derive_verify_cmd, _EVID_PATH_RE,
    _EVID_URL_RE, _EVID_DOC_KIND_WORDS, _EVID_PLACEHOLDER, _evidence_kind_is_doc, _evidence_hits,
    _declared_done_files_changed, _check_evidence_for_done, _check_syntax_gate_for_done,
    _suggest_next_ticket_after_done, restore_verify_cmd, is_behavioral_verify,
)


import queue_board_verify as _qb_verify


ROOT = Path("/home/fred9303/.hermes/local_queue/백로그_큐")


POOL_NAME = "상시_풀.json"


STATE_PATH = Path(os.environ.get("QUEUE_STATE_PATH") or os.path.expanduser("~/.hermes/state/queue_board.json"))


POOL_COOLDOWN_H = 12          # 같은 풀 항목을 다시 만들기까지의 최소 간격


REAP_TTL_SEC = int(os.environ.get("QUEUE_REAP_TTL_SEC", "1800"))  # 2026-12-12 지우님 결정: 30분 진행 없으면 반납(#165)


LONG_TASK_TTL_SEC = int(os.environ.get("QUEUE_LONG_TASK_TTL_SEC", "86400"))  # 261213-46: 긴 일(하루+)은 24시간 동안 안 튕김


EVENTS_LOG = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")


MIN_QUIET_RECLAIM_SEC = int(os.environ.get("QUEUE_MIN_QUIET_RECLAIM_SEC", "1200"))


DEAD_WORKER_MIN = int(os.environ.get("QUEUE_DEAD_WORKER_MIN", "20"))  # 2026-12-14: 일꾼이 이만큼 조용하면 죽은 것으로 보고 회수 (261218-개선1: 15→20분, 최소 창 통일)


_ARTIFACT_BASES = (
    Path("/home/fred9303/.hermes/scripts"),
    Path("/home/fred9303/.hermes/services/runtime/dashboard"),
)


_ARTIFACT_SCAN_LIMIT = 8


_ARTIFACT_DIR_FILE_CAP = 60


FAKE_BAN_THRESHOLD = int(os.environ.get("QUEUE_FAKE_BAN_THRESHOLD", "2"))  # 가짜 완료 2회 = 헤르메스 티켓 배제 (261212-277)


FAKE_BAN_TAKERS = ("keyring_2", "pickle_2")  # 배제된 일꾼의 헤르메스 티켓을 받는 쪽 (261212-277)


REWORK_TAKERS = tuple(x.strip().lower() for x in
                      os.environ.get("QUEUE_REWORK_TAKERS", "keyring_2,pickle_2").split(",")
                      if x.strip())  # 가짜 완료 재작업을 받는 쪽 (261213-50)


FAKE_SIMILAR_COOLDOWN_H = float(os.environ.get("QUEUE_FAKE_SIMILAR_COOLDOWN_H", "6"))  # 가짜 낸 일꾼이 비슷한 일을 못 받는 시간 (261213-50)


QUEUE_DAILY_CREATE_CAP = int(os.environ.get("QUEUE_DAILY_CREATE_CAP", "10"))


QUEUE_BULK_CREATE_CAP = int(os.environ.get("QUEUE_BULK_CREATE_CAP", "5"))


QUEUE_WAIT_EXPIRE_DAYS = int(os.environ.get("QUEUE_WAIT_EXPIRE_DAYS", "7"))


BULK_WORDS = ("전수조사", "전수 점검", "전수점검", "일괄조사")


QUEUE_ADAPT_TARGET_WAIT_H = float(os.environ.get("QUEUE_ADAPT_TARGET_WAIT_H", "24"))


QUEUE_ADAPT_ABS_WAIT = int(os.environ.get("QUEUE_ADAPT_ABS_WAIT", "80"))


QUEUE_ADAPT_ABS_DAILY_PER_SOURCE = int(os.environ.get("QUEUE_ADAPT_ABS_DAILY_PER_SOURCE", "50"))


QUEUE_ADAPT_BURST_PER_HOUR = int(os.environ.get("QUEUE_ADAPT_BURST_PER_HOUR", "10"))


ADAPT_GATE_LOG = Path.home() / ".hermes" / "state" / "adaptive_gate.jsonl"


PRIORITY_MAP = {"urgent": 0, "highest": 0, "critical": 0, "긴급": 0, "최우선": 0, "p0": 0,
                "high": 1, "상": 1, "p1": 1,
                "중": 2, "p2": 2, "p3": 3,
                "normal": 5, "medium": 5, "보통": 5,
                "low": 9, "하": 9}  # 2026-12-22 C: P0/긴급=0 최우선, P1/상=1, P2/중=2 (옛 표기가 50으로 떨어지던 버그)


def prio_value(raw, default=50):
    """'high' → 1, 'normal' → 5, 'low' → 9, 숫자면 그대로. 모르는 값은 default."""
    if raw is None:
        return default
    s = str(raw).strip().strip('"').strip("'").lower()
    if not s:
        return default
    try:
        return int(float(s))
    except ValueError:
        if re.match(r"^p\d+$", s):
            return int(s[1:])
        return PRIORITY_MAP.get(s, default)


PRIO3 = (1, 2, 5)  # 상/중/하 (261221-CLS3-P1)


def fold_priority(raw):
    """기존 priority 표기 → 상/중/하 1/2/5. ticket_class_check.fold_priority와 같은 규칙.

    상=1: 0/P0/1/P1/urgent/critical/highest/high/상
    중=2: 2/3/P2/빈값/모르는 값 (신규 기본값)
    하=5: 4/5/7/9/50/99/normal/medium/보통/low/하
    값 1/2/5를 유지해 기존 게이트 문턱(prio>1 차단 등)은 바꾸지 않는다.
    """
    s = str(raw or "").strip().strip('"').strip("'").lower()
    if s in ("", "2", "3", "p2", "중"):
        return 2
    if s in ("0", "p0", "1", "p1", "urgent", "critical", "highest", "high", "상", "긴급", "최우선"):
        return 1
    if s in ("4", "5", "7", "9", "50", "99", "normal", "medium", "보통", "low", "하"):
        return 5
    m = re.match(r"^p(\d)$", s)
    if m:
        return 1 if int(m.group(1)) <= 1 else 2
    try:
        n = int(float(s))
    except ValueError:
        return 2
    return 1 if n <= 1 else (2 if n <= 3 else 5)


def meta_prio(meta, default=50):
    """티켓 머리말의 우선순위 — `priority` 가 없으면 `prio` 도 본다.

    티켓마다 적는 이름이 달라서(priority / prio), 한쪽만 읽으면 전부 기본값(50)이 되어
    '우선순위 높은 1건' 선택이 무력해진다 (261212-206 작업 중 발견).
    """
    base = None
    for k in ("priority", "prio"):
        v = meta.get(k)
        if v is not None and str(v).strip() != "":
            base = prio_value(v, default)
            break
    if base is None:
        base = default
    # 2026-12-22 C: 상(1)으로 접힌 티켓 안에서 옛 P0/긴급 원표기는 최우선(0)으로
    # 살린다. 중/하로 내린 티켓(priority 2/5)은 원표기로 되살리지 않는다.
    if base <= 1:
        raw = str((meta or {}).get("priority_raw") or "").strip().strip('"').strip("'").lower()
        if raw in ("0", "p0", "긴급", "최우선", "urgent", "critical", "highest"):
            return 0
    return base


SIZE_WORDS = {"작음": "작음", "중간": "중간", "큼": "큼",
              "small": "작음", "medium": "중간", "large": "큼"}


def size_value(raw):
    """'작음/중간/큼'(또는 small/medium/large) → 한글 규모. 모르면 ''(미지정)."""
    return SIZE_WORDS.get(str(raw or "").strip().lower(), "")


QUAD_LABELS = {1: "긴급중요", 2: "중요여유", 3: "긴급단순", 4: "나중에"}


QUAD_DEADLINE_SOON_H = 24.0    # 마감이 이 안쪽이면 긴급


QUAD_RESUME_SOON_H = 3.0       # 다시 시작할 시각이 이 안쪽이면 긴급


QUAD_ESCALATE_SOON_H = 12.0    # 에스컬레이션이 이 안쪽이면 긴급


QUAD_AGING_FULL_H = 48.0       # 나이 보너스가 최대치로 차는 시간


QUAD_URGENT_AT = 6             # 긴급 문턱 — 이 위여야 1분면(중요한 것) 또는 3분면(단순한 것)


QUAD_IMPORTANT_AT = 3          # 중요 문턱


QUAD_TROUBLE_RE = re.compile(
    r"(장애|오류|에러|복구|긴급|차단|먹통|중단|깨짐|깨졌|안\s*됨|실패|누락|터짐|멈춤|불안정|위험|다운|죽었|손실)")


QUAD_CORE_RE = re.compile(
    r"(설계|구조|아키텍처|중장기|로드맵|체계|규칙화|파이프라인|엔진|통합|전략|기반)")


QUAD_QUICK_RE = re.compile(
    r"(정리|한\s*줄|1줄|빠른|간단|묶기|오타|문구|라벨|색|정렬|표시)")


QUAD_BOSS_RE = re.compile(r"(지우님|승인|결재|지시)")


QUAD_SIZE_PENALTY = {"작음": 0.0, "small": 0.0, "light": 0.0,
                     "중간": 0.8, "medium": 0.8,
                     "큼": 1.6, "large": 1.6, "xl": 1.6}


def quad_sort_mode():
    """대기 정렬 방식.

    기본 quadrant(4분면) · QUEUE_SORT=legacy 면 예전 정렬 ·
    QUEUE_SORT=score 면 0원 정수 스코어(simple_score) 정렬(261220-V3A).
    """
    m = str(os.environ.get("QUEUE_SORT") or "").strip().lower()
    if m == "score":
        return "score"
    return "legacy" if m in ("legacy", "old", "prio", "priority", "off", "0", "false") else "quadrant"


QSCORE_SIZE_BONUS = {"작음": 15, "small": 15, "light": 15,
                     "중간": 5, "medium": 5, "보통": 5,
                     "큼": -999, "large": -999, "xl": -999, "우산": -999}


def simple_score(meta):
    """261220-V3A: 0원 정수 스코어. 클수록 먼저 집는다.

    score = impact*30 + unblocks*20 + size_bonus - retry_penalty*25
      impact       P0/긴급=4 · P1/상=3 · P2/중=2 · 그 밖=1
      unblocks     후속·자식 수(chain 의 '|any|' 꼬리 수, 상한 3)
      size_bonus   light +15 · medium +5 · 큼·우산 -999(실행팀 선점 차단)
      retry_penalty return_count + release_count
    """
    meta = meta or {}
    prio = meta_prio(meta)
    impact = 4 if prio <= 0 else (3 if prio <= 1 else (2 if prio <= 2 else 1))
    unblocks = 0
    raw = str(meta.get("unblocks") or "").strip()
    if raw.isdigit():
        unblocks = int(raw)
    else:
        chain = str(meta.get("chain") or "")
        unblocks = len([x for x in chain.split("\n") if x.strip()])
        kids = str(meta.get("children") or "")
        if kids:
            unblocks = max(unblocks, len([x for x in kids.split(",") if x.strip()]))
    unblocks = min(3, max(0, unblocks))
    size = str(meta.get("size") or meta.get("tier") or "").strip().lower()
    bonus = QSCORE_SIZE_BONUS.get(size, 0)
    penalty = _q_int(meta.get("return_count")) + _q_int(meta.get("release_count"))
    return impact * 30 + unblocks * 20 + bonus - penalty * 25


def _q_int(v, default=0):
    try:
        return int(float(str(v).strip()))
    except Exception:
        return default


def _q_ts(raw):
    """티켓 머리의 시각('2026-12-18', '2026-12-18 09:00', ISO+오프셋) → naive 현지 datetime."""
    if raw is None:
        return None
    s = str(raw).strip().strip('"').strip("'")
    if not s:
        return None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M",
                "%Y-%m-%dT%H:%M:%S", "%Y-%m-%dT%H:%M", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    return d.astimezone().replace(tzinfo=None) if d.tzinfo else d


def _q_id_date(tid):
    """'261217-114' 처럼 번호 앞 여섯 자리에 만들어진 날짜가 있으면 그 날."""
    m = re.match(r"^(\d{2})(\d{2})(\d{2})-", str(tid or ""))
    if not m:
        return None
    try:
        return datetime(2000 + int(m.group(1)), int(m.group(2)), int(m.group(3)))
    except ValueError:
        return None


def quad_age_hours(meta, mtime_h=None, now=None):
    """티켓이 얼마나 묵었나(시간). 만든 시각 → 반납/배정/선점 시각 → 번호 날짜 → 파일 시각."""
    now = now or datetime.now()
    cands = []
    for k in ("created", "returned_at", "assigned_at", "claimed_at"):
        d = _q_ts((meta or {}).get(k))
        if d:
            cands.append(d)
    d = _q_id_date((meta or {}).get("id"))
    if d:
        cands.append(d)
    if cands:
        return max(0.0, (now - min(cands)).total_seconds() / 3600.0)
    if mtime_h is not None:
        return max(0.0, float(mtime_h))
    return 0.0


def _q_est_minutes(meta):
    """est('30분', '1시간 30분') → 분. 못 읽으면 0."""
    try:
        return int(_est_seconds(meta or {}) // 60)
    except Exception:
        return 0


def quad_info(meta, body="", mtime_h=None, now=None):
    """대기 티켓 1건을 4분면으로 분류하고 동적 점수를 낸다(읽기 전용, 부작용 없음).

    반환: {q, label, urgent, important, age_h, dyn, score, why}
      q        1 긴급중요 / 2 중요여유 / 3 긴급단순 / 4 나중에
      score    작을수록 먼저 집는다 = q*100 + dyn
      why      그 판정에 쓰인 근거(사람이 읽는 말)

    판정 규칙(숫자는 위 상수)
      긴급도 u = 우선순위 + 마감 임박 + 재개 임박 + 반복 반납/실패 + 에스컬레이션 + 제목의 장애 낱말
      중요도 i = 우선순위 + 프로젝트 소속 + 지우님 지시 + 제목의 구조/설계 낱말
      단순함 quick = 규모 '작음' 또는 est 30분 이내 또는 제목의 빠른손질 낱말
      1 긴급중요: u>=6 이고 i>=3        (마감·재개 임박, 장애, 반복 실패 복구 + 중요한 일)
      2 중요여유: i>=3                  (중요하지만 급하지 않다 — 구조·설계·중장기)
      3 긴급단순: u>=6 또는 quick       (작고 빨리 끝나는 일, 급한 단순 건)
      4 나중에  : 나머지 + 보류성(사람이 멈춰 둔 일)
    낱말은 제목만 본다 — 본문에는 완료 양식('실패 모양' 등)이 늘 들어 있어 신호가 아니라 잡음이다.
    """
    meta = meta or {}
    now = now or datetime.now()
    prio = meta_prio(meta)
    size = str(meta.get("size") or meta.get("tier") or "").strip().lower()
    title = str(meta.get("title") or "")
    est_min = _q_est_minutes(meta)
    quick = (size in ("작음", "small", "light")) or (0 < est_min <= 30) or bool(QUAD_QUICK_RE.search(title))
    why_u, why_i = [], []

    u = 0                                    # 긴급도 — 지금 해야 하는 이유
    if prio <= 0:
        u += 8; why_u.append("prio0긴급")
    elif prio <= 1:
        u += 5; why_u.append("prio1")
    elif prio <= 2:
        u += 3; why_u.append("prio2")
    elif prio <= 3:
        u += 2; why_u.append("prio3")
    elif prio <= 5:
        u += 1
    dl = _q_ts(meta.get("deadline") or meta.get("due") or meta.get("deadline_at") or meta.get("마감"))
    if dl:
        h = (dl - now).total_seconds() / 3600.0
        if h <= 0:
            u += 6; why_u.append("마감지남")
        elif h <= QUAD_DEADLINE_SOON_H:
            u += 4; why_u.append("마감%d시간전" % round(h))
        elif h <= 72:
            u += 2; why_u.append("마감%d일전" % round(h / 24.0))
    rs = _q_ts(meta.get("resume_after"))
    if rs:
        h = (rs - now).total_seconds() / 3600.0
        if 0 <= h <= QUAD_RESUME_SOON_H:
            u += 3; why_u.append("재개%.0f시간후" % h)
        elif h > 24:
            u -= 1; why_u.append("재개%d일후" % round(h / 24.0))
    rc = _q_int(meta.get("return_count")) + _q_int(meta.get("retry_count"))
    if rc >= 2:
        u += 3; why_u.append("반납%d회" % rc)
    esc = _q_ts(meta.get("escalated_at"))
    if esc and 0 <= (now - esc).total_seconds() / 3600.0 <= QUAD_ESCALATE_SOON_H:
        u += 3; why_u.append("에스컬레이션")
    if QUAD_TROUBLE_RE.search(title):
        u += 3; why_u.append("장애낱말")

    i = 0                                    # 중요도 — 해 두면 남는 것
    if prio <= 0:
        i += 5; why_i.append("prio0긴급")
    elif prio <= 1:
        i += 4; why_i.append("prio1")
    elif prio <= 2:
        i += 3; why_i.append("prio2")
    elif prio <= 3:
        i += 2; why_i.append("prio3")
    elif prio <= 5:
        i += 1
    # 규모는 중요도가 아니라 '쓰는 시간'이다 — 중요도에 넣지 않고 점수(규모벌점)로만 쓴다.
    if str(meta.get("parent") or "").strip() or str(meta.get("project") or "").strip():
        i += 1
    if str(meta.get("project_order") or "").strip():
        i += 1
    if QUAD_BOSS_RE.search(str(meta.get("source") or "")):
        i += 2; why_i.append("지우님지시")
    if QUAD_CORE_RE.search(title):
        i += 2; why_i.append("핵심낱말")

    # 보류성(사람이 멈춰 둔 것)은 순서상 '나중에'로 내린다 — 사유는 why 에 남긴다.
    st = str(meta.get("status") or "").strip()
    paused = ""
    if st in ("보류", "취소"):
        paused = "보류 표시(status: %s)" % st
    elif str(meta.get("wait_human") or "").strip().lower() in ("1", "true", "yes", "y"):
        paused = "사람 답 대기(wait_human)"
    elif str(meta.get("hq_hold") or "").strip():
        paused = "보류(hq_hold)"

    if paused:
        q = 4; why = ["보류성: " + paused] + why_u
    elif u >= QUAD_URGENT_AT and i >= QUAD_IMPORTANT_AT:
        q = 1; why = why_u + why_i
    elif i >= QUAD_IMPORTANT_AT:
        q = 2; why = why_i + why_u
    elif u >= QUAD_URGENT_AT or quick:
        q = 3; why = why_u + ["빠른건" if quick else ""]
    else:
        q = 4; why = why_u + why_i
    why = list(dict.fromkeys([w for w in why if w]))[:6]

    age = quad_age_hours(meta, mtime_h, now)
    size_pen = QUAD_SIZE_PENALTY.get(size, 0.4)
    aging = min(age, QUAD_AGING_FULL_H) / QUAD_AGING_FULL_H * 2.5
    dyn = -(u * 2.0 + i * 1.0) + size_pen - aging
    return {"q": q, "label": QUAD_LABELS[q], "urgent": u, "important": i,
            "age_h": round(age, 2), "dyn": round(dyn, 3),
            "score": round(q * 100.0 + dyn, 3),
            "simple_score": simple_score(meta),  # 261220-V3A: 0원 정수 스코어
            "why": "·".join(why)}


def order_key(meta, body="", mtime_h=None, name="", bias=0, mode=None):
    """대기 티켓 정렬 키(작을수록 먼저). mode legacy 면 예전 그대로(우선순위 숫자·이름)."""
    _m = mode or quad_sort_mode()
    if _m == "legacy":
        return (meta_prio(meta), bias, name)
    if _m == "score":
        # 스코어는 클수록 먼저 → 음수로 뒤집는다.
        return (-simple_score(meta), bias, name)
    return (quad_info(meta, body, mtime_h)["score"], bias, name)


def now_iso():
    return datetime.now().astimezone().replace(microsecond=0).isoformat()


RESUME_FMT = "%Y-%m-%d %H:%M"  # 예: "2026-12-12 04:00" (서버 현지 시간)


def parse_resume(raw):
    """resume_after 값("2026-12-12 04:00" 또는 ISO)을 datetime으로. 못 읽으면 None."""
    if raw is None:
        return None
    s = str(raw).strip().strip('"')
    if not s:
        return None
    for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%dT%H:%M",
                "%Y-%m-%d %H:%M:%S", "%Y-%m-%dT%H:%M:%S"):
        try:
            return datetime.strptime(s, fmt)
        except ValueError:
            continue
    try:
        d = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return None
    # [261221-445] 시간대 붙은 값(+09:00)은 현지 naive 로 바꾼다.
    # 여기서 aware 를 그대로 돌려주면 resume_blocked_until·cmd_release 의
    # `datetime.now()`(naive) 와 비교할 때 TypeError 로 죽는다.
    return d.astimezone().replace(tzinfo=None) if d.tzinfo else d


def resume_blocked_until(meta):
    """아직 안 지난 resume_after가 있으면 그 시각, 없으면 None."""
    dt = parse_resume(meta.get("resume_after"))
    if dt is None:
        return None
    if dt > datetime.now():
        return dt
    return None


def blocked_tickets(root, who):
    """resume_after가 안 지나서 지금은 못 가져가는 대기 티켓 (시각 오름차순)."""
    out = []
    for p in pending_files(root):
        meta, _ = parse(p)
        if not usable(p, meta, who):
            continue
        until = resume_blocked_until(meta)
        if until is not None:
            out.append((until, p, meta))
    out.sort(key=lambda t: t[0])
    return out


FM = re.compile(r"^---\n(.*?)\n---\n", re.S)


def _is_readonly(meta):
    """readonly 티켓(검수·선작업·조사)이면 True. 이 티켓은 files: 를 읽기 대상으로만 본다.

    2026-12-15: 검수 티켓이 대상 파일을 files: 에 적어 잠그던 병목을 없앤다.
    """
    v = str(meta.get("readonly") or "").strip().lower()
    return v in ("1", "true", "yes", "y")


def _split_file_field(raw):
    """파일 칸 값(쉼표·세미콜론·파이프 구분)을 파일 이름 목록으로."""
    out = []
    s = str(raw or "").strip().strip('"').strip("'")
    if not s:
        return out
    for part in s.replace(";", ",").replace("|", ",").split(","):
        x = part.strip().strip('"').strip("'")
        # 2026-12-21 갈래B: "a.py b.py" 공백 나열도 파일별로 쪼갠다
        toks = x.split()
        if len(toks) > 1 and all(("/" in tok or "." in tok) for tok in toks):
            for tok in toks:
                tok = tok.strip('"').strip("'")
                if tok and tok not in out:
                    out.append(tok)
            continue
        if x and x not in out:
            out.append(x)
    return out


def _body_target_files(body):
    """본문에 적힌 target_file: 줄 — frontmatter 가 아니라 ## 내용 아래에 적히는 경우 대응.

    261218-개선3: 진행 기록 절부터는 보지 않는다(로그 문장 속 'target_file: ...' 오탐 방지).
    한 줄이 키:값 형태로 시작하는 것만 읽는다.
    """
    text = str(body or "")
    cut = text.find("## 진행 기록")
    if cut >= 0:
        text = text[:cut]
    out = []
    for m in re.finditer(r"^[ \t]*(?:target_file|target|files):[ \t]*(.+?)[ \t]*$", text, re.M):
        for s in _split_file_field(m.group(1)):
            if s.lower() not in ("none", "null", "-") and s not in out:
                out.append(s)
    return out


def _ticket_files(meta, body=None):
    """티켓이 잠그는 파일 목록. files: a,b,c · target: a · target_file: a 를 모두 읽는다.

    2026-12-13 (키링4): 한 파일 한 명 규칙을 여러 파일로 넓히기 위해 추가.
    2026-12-15: readonly 티켓은 잠그지 않는다(읽기 전용 검수·선작업).
    261218-개선3: target_file(머리말 및 본문 ## 내용 아래)도 읽는다.
    """
    if _is_readonly(meta):
        return []
    out = []
    raw = (meta.get("files") or "").strip()
    if raw:
        for s in _split_file_field(raw):
            if s not in out:
                out.append(s)
    for key in ("target", "target_file"):
        for s in _split_file_field(meta.get(key) or ""):
            if s not in out:
                out.append(s)
    if body:
        for s in _body_target_files(body):
            if s not in out:
                out.append(s)
    return out


_FILE_LOCK_STALE_SEC = 3 * 3600


_FILE_LOCK_DEAD_STATUS = {"dead", "offline"}


def _active_lock_exempt(meta, ticket_path=None, claimed_by=""):
    """진행중 티켓이 파일 잠금을 지금 행사하지 않는 상태인가.

    2026-12-21 갈래B: 예전에는 blocked_reason·wait_human·일꾼 상태
    (idle/human/한도)만으로 잠금이 풀려 같은 파일을 여러 티켓이 동시에
    잡았다(queue_board.py 진행중 5건). 이제 면제는 ①파일 잠금을 기다리는
    티켓 자체 ②3시간 무진행 ③죽은 일꾼+30분 무진행 ④임대 만료+1시간
    무진행일 때만이다. 막힌 티켓의 회수는 reap/release 가 맡는다.
    """
    m = meta or {}
    _br = str(m.get("blocked_reason") or "").strip()
    if _br.startswith("동일 파일 충돌") or _br.startswith("파일 잠금"):
        return True
    age = None
    if ticket_path is not None:
        try:
            age = time.time() - Path(ticket_path).stat().st_mtime
        except Exception:
            age = None
    if age is not None and age > _FILE_LOCK_STALE_SEC:
        return True
    if age is not None and age > 3600:
        try:
            _lease = parse_resume(m.get("lease_until"))
            if _lease is not None and _lease < datetime.now():
                return True
        except Exception:
            pass
    if age is not None and age > 1800:
        who_has = str(m.get("claimed_by") or "").strip() or str(claimed_by or "").strip()
        try:
            ws = _worker_status(_norm_who(who_has) or who_has)
            if ws and str(ws.get("status") or "").lower() in _FILE_LOCK_DEAD_STATUS:
                return True
        except Exception:
            pass
    return False


def _core_lock_open_files():
    """core_lock.py 가 지금 열어 둔(잠금 해제 중인) 파일들. 읽기 실패는 빈 집합(안전 폴백)."""
    try:
        import core_lock as _cl
        return {str(f) for f in (_cl.open_records() or {}) if f}
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    try:
        logp = Path(os.path.expanduser("~/.hermes/state/core_lock_log.jsonl"))
        live = {}
        for line in logp.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue
            f = ev.get("file")
            if not f:
                continue
            if ev.get("action") == "unlock":
                live[f] = ev
            elif ev.get("action") == "relock":
                live.pop(f, None)
        return set(live.keys())
    except Exception:
        return set()


_PARSE_CACHE = {}   # path(str) -> ((mtime, size), meta, body)


def parse(path):
    """티켓 파일을 (frontmatter, 본문) 으로. (mtime, size) 캐시로 되풀이 읽기를 없앤다.

    2026-12-14 13:46: pick_next 한 번에 같은 파일을 86번씩 다시 읽어 1.2초를 쓰던 것을 고침.
    파일이 바뀌면 mtime/size 가 달라져 자동 무효화된다.
    """
    key = str(path)
    try:
        st = Path(path).stat()
        sig = (st.st_mtime_ns, st.st_size)
    except OSError:
        return _parse_uncached(path)
    hit = _PARSE_CACHE.get(key)
    if hit and hit[0] == sig:
        return hit[1], hit[2]
    meta, body = _parse_uncached(path)
    _PARSE_CACHE[key] = (sig, meta, body)
    return meta, body


_FM_KEY_RE = re.compile(r'^[A-Za-z가-힣_][A-Za-z0-9가-힣_]*:\s')


def _fm_blocks(text):
    """앞에 붙은 frontmatter 블록을 연속으로 모두 읽어 (합친글, 남은본문) 으로.

    2026-12-16 keyring_2: 티켓 일부는 --- 블록이 두 개로 쪼개져 있어(앞: 상태, 뒤: id·owner)
    FM.match 로 첫 블록만 읽으면 id 를 놓친다. 실측 100건 중 40건대.
    닫는 --- 가 값 뒤에 붙은 파일(`resume_after: ""---`)도 있고,
    닫는 --- 자체가 없는 파일(선작업 티켓)도 있다.
    """
    out = []
    pos = 0
    n = len(text)
    for _ in range(4):
        if text[pos:pos + 3] != '---':
            break
        nl = text.find('\n', pos)
        if nl < 0:
            break
        rest = text[nl + 1:]
        a = rest.find('\n---')
        b = rest.find('---\n')
        cands = [(i, s) for i, s in ((a, 4), (b, 3)) if i >= 0]
        if not cands:
            # 닫는 --- 없음: key: value 연속 줄만 취하고, 본문은 그 뒤부터다
            kv = []
            consumed = 0
            for ln in rest.splitlines(keepends=True):
                if _FM_KEY_RE.match(ln):
                    kv.append(ln.rstrip('\r\n'))
                    consumed += len(ln)
                elif ln.strip():
                    break
                else:
                    consumed += len(ln)
            if kv:
                out.append('\n'.join(kv))
            pos = nl + 1 + consumed
            break
        cut, step = min(cands)
        body_part = rest[:cut]
        lines = [ln for ln in body_part.splitlines() if ln.strip()]
        if not lines or sum(1 for ln in lines if _FM_KEY_RE.match(ln)) < max(1, len(lines) // 2):
            break
        out.append(body_part)
        pos = nl + 1 + cut + step
        while pos < n and text[pos] in '\r\n':
            pos += 1
    if not out:
        return None, text
    return '\n'.join(out), text[pos:]


def _parse_fm_lines(fmtext):
    meta = {}
    for line in fmtext.splitlines():
        if ":" not in line or line.strip().startswith("#"):
            continue
        k, v = line.split(":", 1)
        key_s = k.strip()
        v = v.strip()
        # verify_cmd 나 따옴표로 감싼 값은 내부 '#' 때문에 잘리지 않게 한다(261218-83).
        if key_s != "verify_cmd" and not (len(v) >= 2 and v[0] == '"' and v[-1] == '"'):
            v = v.split("#")[0].strip()
        # 앞머리 값은 "로 감싸서 저장한다. strip('"')은 끝따옴표까지
        # 떼어내 verify_cmd 같은 명령을 자르므로, 앞뒤가 짝을 이룰 때만 벗긴다.
        if len(v) >= 2 and v[0] == '"' and v[-1] == '"':
            v = v[1:-1]
        meta[key_s] = v
    return meta


def _parse_uncached(path):
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        # 그 사이 다른 일꾼이 옮기거나 지운 티켓. 목록을 뜬 뒤 읽기 전에 사라질 수 있다.
        return {}, ""
    meta = {}
    body = text
    _fmtext, _rest = _fm_blocks(text)
    if _fmtext is not None:
        meta = _parse_fm_lines(_fmtext)
        body = _rest
        # 261218-P7: 첫 머리말 블록에 id 가 없고 본문 앞부분(예: '제안 번호: NNN') 뒤에
        # 두 번째 --- 머리말 블록이 이어지면, 첫 블록의 최신 값을 유지하면서 id 등 빈 칸을 보충한다.
        if not str(meta.get("id") or "").strip() and _rest:
            _gap_m = re.search(r'(?m)^---[ \t]*\r?\n', _rest[:2000])
            if _gap_m:
                _fmtext2, _rest2 = _fm_blocks(_rest[_gap_m.start():])
                if _fmtext2 is not None:
                    meta2 = _parse_fm_lines(_fmtext2)
                    if str(meta2.get("id") or "").strip():
                        for _k2, _v2 in meta2.items():
                            if not str(meta.get(_k2) or "").strip() and str(_v2 or "").strip():
                                meta[_k2] = _v2
                        body = _rest[:_gap_m.start()] + _rest2
    return meta, body


def _mirror_to_queue_db(path, meta):
    """261219-270: frontmatter 를 쓴 직후 queue.db tickets 한 줄을 같은 상태로 맞춘다.
    폴더 이동이 여전히 정본이고, 이 미러는 조회 정본(queue.db)을 따라오게 하는 것뿐이다.
    실패는 삼킨다(전이를 막지 않는다)."""
    try:
        import queue_db as _qdb
    except Exception:
        return
    try:
        parts = Path(path).parts
        folder = holder = ""
        for i, seg in enumerate(parts):
            if seg in ("대기", "보조", "보류", "완료", "제안함", "취소"):  # 261219-270 보조 포함
                folder = seg
                break
            if seg == "진행중":
                folder = "진행중"
                holder = parts[i + 1] if i + 1 < len(parts) - 1 else ""
                break
        if not folder:
            return
        rel = "/".join(parts[parts.index(folder):])
        _qdb.mirror(rel, meta, folder=folder, holder=holder)
    except Exception:
        return


def write_fm(path, meta, body, updates=None):
    # 2026-12-17 키링1: body 앞에 남아 있는 frontmatter 블록을 먼저 떼어낸다.
    #   parse 는 앞 블록을 최대 4개까지만 합치므로, 블록이 더 많거나 사이에 빈 줄이 끼면
    #   body 에 '---\nkey...\n---' 가 남는다. 그대로 write_fm 하면 블록이 겹쳐
    #   status 가 두 벌이 되고 폴더(보류)와 status(진행중)가 어긋난다(실측 19건).
    if isinstance(body, str) and body.lstrip().startswith('---'):
        _b = body.lstrip('\r\n')
        try:
            _blocks, _rest = _fm_blocks(_b)
        except Exception:
            _blocks, _rest = None, _b
        if _blocks is not None:
            body = _rest
    if updates:
        meta = {**meta, **{k: str(v) for k, v in updates.items()}}
    # 261217-136 (제안 136): 부분 dict 로 write_fm 을 불러도 기존 핵심 머리말(id·title·owner·status·created)을 잃지 않는다.
    if not (str(meta.get("id") or "").strip() and str(meta.get("title") or "").strip()) and path.exists():
        try:
            _prev_meta, _ = parse(path)
            for _rk in ("id", "title", "owner", "status", "created"):
                if not str(meta.get(_rk) or "").strip() and str(_prev_meta.get(_rk) or "").strip():
                    meta[_rk] = _prev_meta[_rk]
        except Exception:
            pass
    # 261221-CLS3-P1: 머리말 쓰기 단일 관문에서 priority를 1/2/5로 접는다.
    # 제안함 승격·선점·반납 등 어느 경로로 써도 3단계 밖 값이 남지 않는다.
    # 완료/취소는 역사라 건드리지 않고, 머리말 없는 파일(meta에 id 없음)도 건드리지 않는다.
    _segs = set(Path(path).parts)
    if meta.get("id") and not (_segs & {"완료", "취소"}) \
            and str(meta.get("status") or "").strip() not in ("완료", "취소"):
        _raw_p = meta.get("priority")
        if _raw_p is None or str(_raw_p).strip() == "":
            _raw_p = meta.get("prio")
        _folded_p = fold_priority(_raw_p)
        if str(_raw_p or "").strip() not in ("1", "2", "5") and str(_raw_p or "").strip():
            meta["priority_raw"] = str(_raw_p).strip()
        meta["priority"] = str(_folded_p)
        # prio(감독관 배정 우선순위)는 priority와 별도 값이라 따로 접는다.
        if str(meta.get("prio") or "").strip():
            meta["prio"] = str(fold_priority(meta.get("prio")))
    lines = "".join(f'{k}: "{v}"\n' if k not in ("priority",) and not str(v).isdigit()
                    else f"{k}: {v}\n" for k, v in meta.items())
    text = f"---\n{lines}---\n{body}"
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".t_", suffix=".md")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    os.replace(tmp, path)
    _mirror_to_queue_db(path, meta)


_TRACKED_FOLDERS = ("대기", "보조", "보류", "완료", "제안함", "취소", "진행중")


def _tracked_rel(path):
    parts = Path(path).parts
    for i, seg in enumerate(parts):
        if seg in _TRACKED_FOLDERS:
            return "/".join(parts[i:]), seg
    return "", ""


def _mirror_after_move(path):
    """이동/생성 뒤 새 경로로 queue.db 거울을 맞춘다(단일 관문의 뒷단).
    추적 폴더 밖이면 거울에 넣지 않는다 — 옛 행 제거는 _transition_move 몫."""
    try:
        rel, _folder = _tracked_rel(path)
        if not rel:
            return False
        _m, _b = parse(path)
        _mirror_to_queue_db(path, _m)
        return True
    except Exception:
        return False


def _unmirror_path(path):
    """추적 폴더를 떠난 티켓의 옛 queue.db 행을 지운다(유령 행 방지)."""
    try:
        rel, _folder = _tracked_rel(path)
        if not rel:
            return False
        import queue_db as _qdb
        _remove = getattr(_qdb, "remove", None)
        return bool(_remove(rel)) if _remove else False
    except Exception:
        return False


def _transition_move(src, dst, meta=None, body=None, updates=None, log_line=None):
    """261219-270: 모든 폴더 전이는 이 함수 하나로 지난다.
    순서: 머리말 쓰기(write_fm 거울) → 이동 → 새 경로 거울(_mirror_after_move).
    추적 밖으로 나가면 옛 행을 지운다. 선점(claim/next)의 원자 rename은
    동시 선점 방지라 예외로 두되, 그 뒤 write_fm(dest)가 같은 거울을 탄다.
    직접 rename/move로 옮기면 건당 거울 불일치 2(누락+유령)가 생긴다."""
    src, dst = Path(src), Path(dst)
    if meta is not None and body is not None:
        _body = body
        if log_line:
            _body = _body.rstrip() + f"\n- {now_iso()} {log_line}\n"
        write_fm(src, meta, _body, updates)
    dst.parent.mkdir(parents=True, exist_ok=True)
    if src != dst:
        shutil.move(str(src), str(dst))
    if log_line and meta is None:
        try:
            append_log(dst, log_line)
        except Exception:
            _mirror_after_move(dst)
    elif not _mirror_after_move(dst):
        _unmirror_path(src)
    try:
        _invalidate_file_cache()
    except Exception:
        pass
    return dst


_FILE_LIST_CACHE = {"pending": None, "active": None, "done": None, "ts": 0.0}


_FILE_LIST_TTL = 5.0  # 5초 캐시 (요청 사이에 NAS 재탐색 방지)


def _invalidate_file_cache():
    _FILE_LIST_CACHE["pending"] = None
    _FILE_LIST_CACHE["active"] = None
    _FILE_LIST_CACHE["done"] = None
    _FILE_LIST_CACHE["ts"] = 0.0


QDB_BUSY_TIMEOUT_MS = int(os.environ.get("QUEUE_DB_BUSY_TIMEOUT_MS", "5000"))


QDB_WRITE_ATTEMPTS = int(os.environ.get("QUEUE_DB_WRITE_ATTEMPTS", "3"))


def _qdb_connect(db_path, readonly=False):
    """WAL·synchronous=NORMAL·busy_timeout 고정 접속. 읽기 전용이면 mode=ro."""
    import sqlite3
    if readonly:
        con = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True, timeout=5.0)
        try:
            con.execute("PRAGMA busy_timeout=%d" % QDB_BUSY_TIMEOUT_MS)
        except Exception:
            pass
        return con
    con = sqlite3.connect(str(db_path), timeout=5.0, isolation_level=None)
    for pragma in ("PRAGMA journal_mode=WAL",
                   "PRAGMA synchronous=NORMAL",
                   "PRAGMA busy_timeout=%d" % QDB_BUSY_TIMEOUT_MS,
                   "PRAGMA wal_autocheckpoint=500"):
        try:
            con.execute(pragma)
        except Exception:
            pass
    return con


def _qdb_is_busy(exc):
    s = str(exc).lower()
    return ("locked" in s) or ("busy" in s)


def _qdb_write(con, fn, attempts=None):
    """BEGIN IMMEDIATE → fn(con) → COMMIT. 잠김이면 ROLLBACK 후 지터 재시도.

    지터: 0.03*(2**시도) + random(0, 0.02) 초 — 같은 순간에 몰린 재시도를 흩는다.
    반환: (ok, 마지막예외 또는 None, 시도횟수)
    """
    import random
    n = QDB_WRITE_ATTEMPTS if attempts is None else max(1, int(attempts))
    last = None
    for attempt in range(n):
        try:
            con.execute("BEGIN IMMEDIATE")
            try:
                fn(con)
                con.execute("COMMIT")
                return True, None, attempt + 1
            except Exception:
                try:
                    con.execute("ROLLBACK")
                except Exception:
                    pass
                raise
        except Exception as e:
            last = e
            if not _qdb_is_busy(e) or attempt == n - 1:
                return False, e, attempt + 1
            time.sleep(0.03 * (2 ** attempt) + random.uniform(0, 0.02))
    return False, last, n


_ACTIVE_TARGET_MEMO = {"key": None, "at": 0.0, "rows": []}


def _worker_pool_40_enabled():
    """WORKER_POOL_40_V1=0 이면 구형 진행중/<worker>/ 폴더 방식으로 즉시 롤백."""
    return str(os.environ.get("WORKER_POOL_40_V1", "1")).strip() != "0"


def _ticket_holder(meta, path=None):
    """티켓 점유자(leased_by -> claimed_by -> 레거시 폴더명)."""
    m = meta or {}
    who = str(m.get("leased_by") or m.get("claimed_by") or "").strip()
    if who:
        return who
    if path is not None:
        pp = Path(path)
        if pp.parent.name and pp.parent.name != "진행중":
            return pp.parent.name.strip()
    return ""


def _active_target_map(root):
    """진행중/*.md 및 진행중/<who>/*.md 의 (holder/name, 잠근 파일 집합) 목록 — 10초 캐시."""
    now_t = time.time()
    key = str(root)
    if _ACTIVE_TARGET_MEMO["key"] == key and (now_t - _ACTIVE_TARGET_MEMO["at"]) < 10.0:
        return _ACTIVE_TARGET_MEMO["rows"]
    rows = []
    try:
        base = Path(root) / "진행중"
        paths = []
        if base.exists():
            for d in sorted(base.iterdir()):
                if d.is_file() and d.suffix == ".md" and ".bak" not in d.name and not d.name.startswith("."):
                    paths.append(d)
                elif d.is_dir() and not d.name.startswith("."):
                    paths.extend(sorted(p for p in d.glob("*.md")
                                      if p.is_file() and ".bak" not in p.name and not p.name.startswith(".")))
        for p in paths:
            try:
                _pm, _pbody = parse(p)
            except Exception:
                continue
            holder = _ticket_holder(_pm, p) or p.parent.name
            if _active_lock_exempt(_pm, p, holder):
                continue
            _dtfs = set(_ticket_files(_pm, _pbody))
            if _dtfs:
                rows.append((f"{holder}/{p.name[:30]}", _dtfs))
    except Exception:
        rows = []
    _ACTIVE_TARGET_MEMO.update(key=key, at=now_t, rows=rows)
    return rows


PREWORK_LANE = "보조"


def is_prework_meta(meta):
    """이 티켓이 선작업(보조 레인)인지 — 머리말 표시로만 판정한다."""
    m = meta or {}
    if str(m.get("prework") or "").strip().lower() in ("1", "true", "yes"):
        return True
    if str(m.get("lane") or "").strip().lower() in ("prework", "보조"):
        return True
    return str(m.get("title") or "").strip().startswith("[선작업]")


def prework_lane_dir(root):
    d = Path(root) / PREWORK_LANE
    d.mkdir(parents=True, exist_ok=True)
    return d


def wait_lane_dir(root, meta=None, path=None):
    """티켓이 돌아갈 대기 자리. 선작업은 보조/ 로 돌려 대기 숫자를 부풀리지 않는다."""
    if is_prework_meta(meta):
        return prework_lane_dir(root)
    if path is not None and Path(path).parent.name == PREWORK_LANE:
        return prework_lane_dir(root)
    d = Path(root) / "대기"
    d.mkdir(parents=True, exist_ok=True)
    return d


def wait_only_files(root):
    """실제 실행 대기(대기/)만. 보조 레인의 선작업은 빼고 센다."""
    d = Path(root) / "대기"
    if not d.exists():
        return []
    return sorted([p for p in d.glob("*.md") if p.is_file()], key=lambda p: p.name)


def pending_files(root):
    now = time.time()
    if _FILE_LIST_CACHE["pending"] is not None and (now - _FILE_LIST_CACHE["ts"]) < _FILE_LIST_TTL:
        return _FILE_LIST_CACHE["pending"]
    d = root / "대기"
    d.mkdir(parents=True, exist_ok=True)
    result = sorted([p for p in d.rglob("*.md") if p.is_file()], key=lambda p: p.name)
    # 261217-9910: 선작업이 사는 보조 레인도 같은 대기 풀로 본다(선점·찾기·번호검사).
    _bd = root / PREWORK_LANE
    if _bd.exists():
        result = sorted(result + [p for p in _bd.glob("*.md") if p.is_file()],
                        key=lambda p: p.name)
    _FILE_LIST_CACHE["pending"] = result
    _FILE_LIST_CACHE["ts"] = now
    return result


def active_files(root):
    now = time.time()
    if _FILE_LIST_CACHE["active"] is not None and (now - _FILE_LIST_CACHE["ts"]) < _FILE_LIST_TTL:
        # 캐시된 파일 중 실제 존재하는 것만 필터링
        cached = _FILE_LIST_CACHE["active"]
        valid = [p for p in cached if p.exists() and p.is_file()]
        if len(valid) == len(cached):
            return valid
        # 일부 파일이 사라졌으면 재스캔
    out = []
    base = root / "진행중"
    if base.exists():
        for entry in sorted(base.iterdir()):
            if entry.is_file() and entry.suffix == ".md" and ".bak" not in entry.name and not entry.name.startswith("."):
                out.append(entry)
            elif entry.is_dir() and not entry.name.startswith("."):
                out.extend(sorted(p for p in entry.glob("*.md")
                                  if p.is_file() and ".bak" not in p.name and not p.name.startswith(".")))
    _FILE_LIST_CACHE["active"] = out
    _FILE_LIST_CACHE["ts"] = now
    return out


def done_files(root):
    now = time.time()
    if _FILE_LIST_CACHE["done"] is not None and (now - _FILE_LIST_CACHE["ts"]) < _FILE_LIST_TTL:
        return _FILE_LIST_CACHE["done"]
    d = root / "완료"
    if d.exists():
        result = sorted([p for p in d.rglob("*.md") if p.is_file()], key=lambda p: p.name)
    else:
        result = []
    _FILE_LIST_CACHE["done"] = result
    _FILE_LIST_CACHE["ts"] = now
    return result


def _est_seconds(meta):
    """티켓 est(예: '30분', '1시간 30분')를 초로. 못 읽으면 0."""
    est = (meta.get("est") or "").strip()
    if not est:
        return 0
    h = 0
    m = re.search(r"(\d+)\s*시간", est)
    if m:
        h = int(m.group(1))
    m2 = re.search(r"(\d+)\s*분", est)
    mins = int(m2.group(1)) if m2 else 0
    return h * 3600 + mins * 60


def is_long_task(meta, body=""):
    """긴 일(261213-46): 피클이 정한 장기 작업 기준(하루+ / heavy / 큼 / 명시 태그)."""
    for k in ("long_task", "no_reap"):
        v = str(meta.get(k) or "").strip().lower()
        if v in ("1", "true", "yes", "y", "긴일"):
            return True
    if str(meta.get("size") or "").strip().lower() in ("큼", "대형", "large", "xl"):
        return True
    if str(meta.get("tier") or "").strip().lower() == "heavy":
        return True
    est = str(meta.get("est") or "").strip()
    if any(w in est for w in ("하루", "일주일", "장기", "수일", "며칠")):
        return True
    if _est_seconds(meta) >= 7200:
        return True
    return False


def _recent_event_ts(tid):
    """events.jsonl 끝부분에서 해당 티켓의 최근 진행(doing/running/claim) 시각(epoch)을 찾는다."""
    if not tid or not EVENTS_LOG.exists():
        return 0.0
    tid_u = str(tid).upper()
    latest = 0.0
    try:
        with open(EVENTS_LOG, "rb") as f:
            f.seek(0, 2)
            sz = f.tell()
            f.seek(max(0, sz - 256 * 1024))
            lines = f.read().decode("utf-8", "replace").splitlines()
        for line in lines:
            if tid_u not in line.upper():
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue
            if str(ev.get("status") or "").lower() not in ("doing", "running", "claim"):
                continue
            ts_s = str(ev.get("ts") or "")
            if not ts_s:
                continue
            try:
                dt = datetime.fromisoformat(ts_s)
                latest = max(latest, dt.timestamp())
            except Exception:
                pass
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return latest


def _lease_until_iso(meta, body="", ttl_sec=None):
    """선점·진행 기록 때 티켓에 박는 임대 만료 시각(ISO) (2026-12-17)."""
    ttl = REAP_TTL_SEC if ttl_sec is None else ttl_sec
    if is_long_task(meta, body):
        ttl = max(ttl, LONG_TASK_TTL_SEC)
    ttl = max(ttl, MIN_QUIET_RECLAIM_SEC)   # 261218-개선1: 임대도 20분 아래로는 안 준다
    return datetime.fromtimestamp(time.time() + ttl).astimezone().replace(microsecond=0).isoformat()


def artifact_last_mtime(meta, tid=""):
    """티켓이 선언한 산출물(files:)·증거 폴더의 가장 최근 수정 시각(261218-개선1 요구 2).

    실측(2026-12-18): 티켓 한 장의 mtime 만 보면 `261218-TD01` 처럼 대상 코드를 고치는 중인
    일꾼이 놀고 있는 것으로 보여 6분 만에 회수됐다. 대상 파일·증거 폴더 mtime 도 활동 증거로 센다.
    """
    latest = 0.0
    raw = str((meta or {}).get("files") or "").replace(";", ",")
    names = [x.strip().strip('"\'') for x in raw.split(",") if x.strip()]
    for name in names[:_ARTIFACT_SCAN_LIMIT]:
        p = Path(name)
        cands = [p] if p.is_absolute() else [b / name for b in _ARTIFACT_BASES]
        for c in cands:
            try:
                if c.is_file():
                    mt = c.stat().st_mtime
                    if mt > latest:
                        latest = mt
            except OSError:
                continue
    if tid:
        try:
            ev = ROOT / "증거" / str(tid)
            if ev.is_dir():
                latest = max(latest, ev.stat().st_mtime)
                n = 0
                for q in ev.rglob("*"):
                    n += 1
                    if n > _ARTIFACT_DIR_FILE_CAP:
                        break
                    try:
                        if q.is_file():
                            latest = max(latest, q.stat().st_mtime)
                    except OSError:
                        continue
        except OSError:
            pass
    return latest


def effective_last_progress(p, meta, body=""):
    """파일 mtime·최근 /events 진행 기록·산출물(files:·증거) mtime 중 가장 최신(261213-46, 261218-개선1)."""
    mt = p.stat().st_mtime
    ev_ts = _recent_event_ts(meta.get("id") or "")
    art_ts = artifact_last_mtime(meta, meta.get("id") or "")
    return max(mt, ev_ts, art_ts)


def _today_str():
    return datetime.now().astimezone().date().isoformat()


def tickets_created_today(root, source=None):
    """오늘 만들어진 티켓 수. source 를 주면 그 출처(생성기)만 센다(261213-1000)."""
    today = _today_str()
    paths = []
    for sub in ("대기", "보류"):
        d = root / sub
        if d.is_dir():
            paths += list(d.glob("*.md"))
    act = root / "진행중"
    if act.is_dir():
        paths += list(act.rglob("*.md"))
    done = root / "완료"
    if done.is_dir():
        for p in done.rglob("*.md"):
            try:
                if datetime.fromtimestamp(p.stat().st_mtime).astimezone().date().isoformat() == today:
                    paths.append(p)
            except OSError:
                pass
    n = 0
    for p in paths:
        try:
            m, _ = parse(p)
        except Exception:
            continue
        if not str(m.get("created") or "").startswith(today):
            continue
        if source is None or (m.get("source") or "").strip() == source:
            n += 1
    return n


def expire_old_waiting(root, days=None):
    """대기에 만료를 둔다 — 만든 지 days 일 지난 티켓은 취소/로 내리고 사유를 남긴다(261213-1000).
    다시 시작 시각을 기다리는 티켓(resume_after)과 보류는 건드리지 않는다."""
    days = QUEUE_WAIT_EXPIRE_DAYS if days is None else days
    if days <= 0:
        return []
    now = datetime.now().astimezone()
    expired = []
    for p in pending_files(root):
        try:
            meta, body = parse(p)
        except Exception:
            continue
        if meta.get("resume_after") or (meta.get("status") or "").strip() in ("보류", "취소"):
            continue
        raw = str(meta.get("created") or "").strip()
        if not raw:
            continue
        try:
            made = datetime.fromisoformat(raw)
            if made.tzinfo is None:
                made = made.replace(tzinfo=now.tzinfo)
        except Exception:
            continue
        if (now - made).days < days:
            continue
        tid = meta.get("id") or p.stem
        try:
            dst = canceled_dir(root) / p.name
            _transition_move(p, dst, meta, body,
                             {"status": "취소", "canceled_at": now_iso(),
                              "canceled_reason": "만료 — 대기 %d일 초과(261213-1000)" % days},
                             log_line="queue_board: 대기 %d일 만료 → 취소 (261213-1000 규칙)" % days)
            expired.append(tid)
            post_event({"source": "queue_board", "to": meta.get("owner", "any"),
                        "task": "[%s] 대기 %d일 만료 — 자동 취소" % (tid, days),
                        "status": "canceled",
                        "summary": "대기에 %d일 넘게 남아 있던 티켓을 만료로 취소했습니다. 다시 필요하면 새로 만들어 주세요(261213-1000)." % days})
        except Exception:
            pass
    return expired


def _worker_ticket_mtime(who):
    """그 일꾼이 쥔 진행중 티켓 중 가장 최근 수정 시각(261218-개선1 요구 2).

    touch 는 티켓 파일을 고치는 일이라 파일 mtime 으로 남는다. 예전에는 events.jsonl 만 봐서
    일하고 있는 일꾼을 '죽은 일꾼'으로 판정해 곧바로 회수하던 구멍이 있었다.
    """
    w = (who or "").strip().lower()
    latest = 0.0
    if not w:
        return 0.0
    try:
        base = ROOT / "진행중"
        for p in (base / w).glob("*.md"):
            try:
                mt = p.stat().st_mtime
            except OSError:
                continue
            if mt > latest:
                latest = mt
        if base.is_dir():
            for p in base.glob("*.md"):
                if not p.is_file() or ".bak" in p.name or p.name.startswith("."):
                    continue
                try:
                    pm, _ = parse(p)
                    if _norm_who(_ticket_holder(pm, p)) != w:
                        continue
                    mt = p.stat().st_mtime
                except Exception:
                    continue
                if mt > latest:
                    latest = mt
    except OSError:
        pass
    return latest


def _worker_last_seen(who):
    """그 일꾼이 마지막으로 남긴 기록 시각(epoch) — events.jsonl + 진행중 티켓 mtime. 없으면 0."""
    w = (who or "").strip().lower()
    if not w:
        return 0.0
    _ticket_seen = _worker_ticket_mtime(w)
    if not EVENTS_LOG.exists():
        return _ticket_seen
    latest = 0.0
    try:
        with open(EVENTS_LOG, "rb") as f:
            f.seek(0, 2)
            size = f.tell()
            f.seek(max(0, size - 400000))
            chunk = f.read().decode("utf-8", "replace")
        for line in chunk.splitlines():
            if not line.strip():
                continue
            try:
                d = json.loads(line)
            except Exception:
                continue
            if str(d.get("source") or "").strip().lower() != w:
                continue
            t = str(d.get("ts") or "")
            if not t:
                continue
            try:
                dt = datetime.fromisoformat(t.replace("Z", "+00:00"))
                ep = dt.timestamp()
            except Exception:
                continue
            if ep > latest:
                latest = ep
    except Exception:
        return _ticket_seen
    return max(latest, _ticket_seen)


def _worker_is_dead(who):
    """일꾼이 DEAD_WORKER_MIN 넘게 조용하면 True(죽은 것으로 본다). 기록이 없으면 None.

    261218-개선1: 조용함의 기준에 진행중 티켓 mtime 도 들어간다(_worker_last_seen).
    """
    seen = _worker_last_seen(who)
    if not seen:
        return None
    return (time.time() - seen) > DEAD_WORKER_MIN * 60


_DONE_PROJECT_RULES = [('선작업', ['선작업']), ('음악앱', ['음악', 'music', '뮤직', '가사', '차트', '플레이리스트', '곡', '앨범', '유튜브_영상', '영상_탭', '플레이어', '내플리', '재생', 'lyr', 'charts', '좋아요', '하트', '전주']), ('공부방', ['공부', 'study', '610', 'OX', '기계일반', '면접', '운전직', '시험', 'NCS', '법령', '카드', '문제은행', 'AP0', '조판', '부교공', '기출', '회사정보']), ('교번앱', ['교번', 'shift', '다이아', '근무표', 'DIA', '출근', '퇴근', '주박']), ('업무앱', ['업무앱', '업무_매뉴얼', '매뉴얼', 'work앱', '지도기관사']), ('투자', ['투자', '무한매수', 'VR', 'TQQQ', '라오어', '주식', '자산', '포트폴리오', 'MH0', 'IB', 'AX', '리서치', '종목', '현금', '매수']), ('앱테크', ['앱테크', '출첵', '출석체크', '포인트', '설문']), ('뉴스', ['뉴스', 'news']), ('협업관제_큐구조', ['협업관제', '대시보드', 'dashboard', '큐', 'queue', '감독관', '선점', '티켓', '조율', '총괄', '에이전트', '헤르메스', '브릿지', '워커', '타이머', '백로그', '제안함', '상태판', '상황판', 'collab', '구조', '규칙', 'timer', '검수', 'QA', '자동검사', '자동승인', '쪽지', '인수인계', '정기작업', '감시', '등록부', '낭비', '성과', '소통', '배정', '위험도', '경로와', '실행환경', '저장소', '조사지도', '아카이브', '분류', '명부', '문서', '지원팀', '제미나이', '키링', '피클', '뮤즈', '큐잉', '한도', '휴먼', '복리', '병목', '부하', '서버', 'API', '502', '404', '콘솔', '오류', '장애', '수리', '복구', '연결', '테스트', '스킬', '흡수', '공용', '가짜', '검사', '제안', '자동화', '알림', '모듈', '일꾼', '팀', 'DB', '데이터', '루프', '청소', '봇', '다리', '설치', '놀면', '목록', '포트']), ('앱공통_디자인', ['디자인', '앱_', '전체앱', '설정_탭', '홈_', '화면', '버튼', '폰트', '다크모드', '테마', '주소', 'pages', '공유앱', '역링크']), ('자료_OCR', ['OCR', 'PDF', '지식그래프', '수집', '크롤', '스크랩']), ('백업_보안', ['백업', '보안', '비밀번호', 'NAS', '복원', '스냅샷'])]


def done_project_of(name, title=""):
    text = (str(name) + " " + str(title)).lower()
    for proj, kws in _DONE_PROJECT_RULES:
        for k in kws:
            if k.lower() in text:
                return proj
    return "기타"


# [DEDUP 2026-12-23] shadowed cached done_files(L1283):
# def done_files(root):
#     d = root / "완료"
#     return sorted(d.rglob("*.md")) if d.exists() else []


_NAME_ID_RE = re.compile(r"^(?:auto_)?(\d{6}-[0-9A-Za-z]+)_")


def ticket_id_of(path, meta=None):
    """티켓 번호. 앞머리 id 칸이 없으면 파일 이름 auto_<번호>_ 에서 읽는다.

    2026-12-16 keyring_2: 앞머리에 id 가 아예 없는 티켓이 있었다(261216-56·261216-33).
    파일 이름은 auto_261216-56_… 인데 startswith("261216-56_") 가 False 라
    find_ticket 이 못 찾아 '없음'으로 끝났다. auto_ 접두사를 벗겨서 본다.
    """
    if meta is None:
        meta, _ = parse(path)
    mid = (meta.get("id") or "").strip()
    if mid:
        return mid
    m = _NAME_ID_RE.match(Path(path).name)
    return m.group(1) if m else ""


def find_ticket(root, tid):
    tid = tid.upper()
    files = pending_files(root) + active_files(root)
    for p in files:
        meta, _ = parse(p)
        if meta and meta.get("id", "").upper() == tid:
            return p, meta
    for p in files:
        if ticket_id_of(p).upper() == tid:
            meta, _ = parse(p)
            if meta:
                return p, meta
    for p in files:
        if p.name.upper().startswith(tid + "_"):
            meta, _ = parse(p)
            if meta:
                return p, meta
    return None, {}


def is_muse(path):
    return path.name.startswith("muse_")


_STATE_CACHE = None


def _state_cached():
    global _STATE_CACHE
    if _STATE_CACHE is None:
        _STATE_CACHE = load_state()
    return _STATE_CACHE


def _refresh_state_cache():
    global _STATE_CACHE
    _STATE_CACHE = load_state()
    return _STATE_CACHE


def _norm_who(who):
    return (who or "").strip().lower()


def _is_hermes_lane(owner):
    return (owner or "").strip().lower().split("_")[0] == "hermes"


def _hermes_prework_marked(meta):
    """261216-237: 선작업 표시(제목 [선작업]·prework·lane=prework)가 있는 티켓인지."""
    m = meta or {}
    if str(m.get("prework") or "").strip().lower() in ("1", "true", "yes"):
        return True
    if str(m.get("lane") or "").strip().lower() in ("prework", "보조"):
        return True
    return "[선작업]" in str(m.get("title") or "")


def fake_strikes(who):
    """그 일꾼이 지금까지 가짜 완료로 잡힌 횟수."""
    w = _norm_who(who)
    if not w:
        return 0
    rec = (_state_cached().get("fake_completions") or {}).get(w) or {}
    try:
        return int(rec.get("count", 0))
    except Exception:
        return 0


def is_fake_banned(who):
    """가짜 완료가 기준을 넘어 헤르메스 티켓을 받을 수 없는 일꾼인가."""
    w = _norm_who(who)
    if not w:
        return False
    bans = _state_cached().get("fake_banned") or {}
    return isinstance(bans, dict) and w in bans


def handover_hermes_tickets(who, root=None):
    """금지된 일꾼의 대기 중 헤르메스 티켓을 owner=any 로 풀어준다. 넘긴 티켓 id 목록을 돌려준다."""
    root = Path(root or ROOT)
    moved = []
    i = 0
    try:
        for p in pending_files(root):
            meta, _ = parse(p)
            if not _is_hermes_lane(meta.get("owner")):
                continue
            taker = FAKE_BAN_TAKERS[i % len(FAKE_BAN_TAKERS)]
            i += 1
            append_log(p, f"{who}: 가짜 완료 벌칙 — 헤르메스 티켓을 {taker} 에게 넘김(261212-277)")
            write_fm(p, meta, parse(p)[1], {"owner": taker, "fake_handover_from": who})
            moved.append(f"{meta.get('id') or p.stem}→{taker}")
    except Exception as exc:
        say(f"[warn] 헤르메스 티켓 넘기기 실패: {exc}")
    return moved


_TITLE_STOP = {"그리고", "하기", "것을", "하는", "위한", "대한", "있는", "없는", "모든",
               "다시", "때문", "이번", "정리", "고치기", "만들기"}


def _family_of(meta):
    """티켓이 속한 지시 묶음 — source 값(같은 지시에서 나온 티켓끼리 같은 값)."""
    return (meta.get("source") or "").strip()[:120]


def _title_words(title):
    return {w for w in re.findall(r"[가-힣]{2,}|[A-Za-z]{3,}", title or "") if w not in _TITLE_STOP}


def _active_load(root, who):
    d = Path(root) / "진행중" / who
    try:
        return len([x for x in d.glob("*.md") if x.is_file()])
    except OSError:
        return 0


def pick_rework_taker(faker, root=None):
    """가짜를 낸 일꾼을 뺀 인수자 중 진행중이 적은 쪽. 같으면 돌아가며 고른다."""
    root = Path(root or ROOT)
    f = _norm_who(faker)
    cands = [t for t in REWORK_TAKERS if _norm_who(t) != f]
    if not cands:
        return ""
    try:
        turn = int(_state_cached().get("rework_turn") or 0)
    except Exception:
        turn = 0
    n = len(cands)
    order = {t: i for i, t in enumerate(cands)}
    cands.sort(key=lambda t: (_active_load(root, t), (order[t] - turn) % n))
    return cands[0]


def similar_fake_reason(who, meta, path=None):
    """그 일꾼이 최근(기본 6시간) 가짜로 끝낸 일과 같은 계열이거나 낱말이 겹치는가."""
    w = _norm_who(who)
    if not w:
        return ""
    rec = (_state_cached().get("fake_completions") or {}).get(w) or {}
    hist = rec.get("history") or []
    if not hist:
        return ""
    cutoff = time.time() - FAKE_SIMILAR_COOLDOWN_H * 3600
    src = _family_of(meta)
    words = _title_words(meta.get("title") or (path.stem if path is not None else ""))
    for item in hist[-10:]:
        try:
            when = datetime.fromisoformat(str(item.get("at"))).timestamp()
        except Exception:
            continue
        if when < cutoff:
            continue
        isrc = (item.get("source") or "").strip()
        if src and isrc and isrc == src:
            return f"최근 가짜 완료({str(item.get('at'))[:16]})와 같은 지시 묶음"
        overlap = words & _title_words(item.get("title") or "")
        if len(overlap) >= 2:
            return f"최근 가짜 완료와 비슷한 일({', '.join(sorted(overlap)[:3])})"
    return ""


def handoff_fake_rework(path, meta, body, who, reason="", root=None,
                        announce=True, taker=None, dry=False):
    """가짜로 끝난 티켓을 다른 일꾼에게 바로 넘긴다(261213-50).

    대기/로 되돌려 30분 뒤 아무나 집게 두지 않고, owner를 인수자로 박아
    대기/로 곧장 보낸다. 가짜를 낸 일꾼은 이 티켓을 다시 잡지 못한다.
    """
    root = Path(root or ROOT)
    faker = _norm_who(who or meta.get("claimed_by") or meta.get("owner"))
    to = _norm_who(taker) or pick_rework_taker(faker, root)
    if not to or to == faker:
        say(f"[warn] [{meta.get('id') or path.stem}] 재작업을 넘길 일꾼이 없습니다 (가짜 낸 쪽 {faker}).")
        return None
    tid = meta.get("id") or path.stem
    try:
        nth = int(meta.get("rework_count") or 0) + 1
    except Exception:
        nth = 1
    _today = now_iso()[:10]
    _prev_at = str(meta.get("rework_at") or "").strip()[:10]
    try:
        _prev_daily = int(meta.get("rework_daily_count") or (meta.get("rework_count") if _prev_at == _today else 0) or 0)
    except Exception:
        _prev_daily = 0
    daily_nth = (_prev_daily + 1) if _prev_at == _today else 1
    upd = {"status": "대기", "claimed_by": "", "owner": to,
           "rework_from": faker, "rework_at": now_iso(), "rework_count": str(nth),
           "rework_daily_count": str(daily_nth),
           "rework_reason": (reason or "")[:200]}
    _locked_repeat = daily_nth >= 2
    if _locked_repeat:
        _decider = str(meta.get("decision_owner") or "").strip() or "pickle"
        upd.update({
            "ready": "false",
            "no_reclaim": "true",
            "decision_owner": _decider,
            "hold_reason": f"하루 {daily_nth}회 거짓 완료 반송(자동 잠금)",
        })
    if dry:
        return {"ticket": tid, "taker": to, "from": faker, "count": nth,
                "daily_count": daily_nth, "locked": _locked_repeat, "dry": True}
    try:
        append_log(path, f"{faker}: 가짜 완료 — 재작업을 {to} 에게 넘김(261213-50) · {reason or ''}".rstrip(" ·"))
    except Exception:
        pass
    _wd = wait_lane_dir(root, meta)
    if path.parent != _wd:
        _transition_move(path, _wd / path.name, meta, body, upd)
    else:
        write_fm(path, meta, body, upd)
    if announce:
        try:
            post_event({"source": "queue_board", "to": to,
                        "task": f"[{tid}] 가짜 완료 재작업 인계: {path.stem}",
                        "status": "assigned",
                        "summary": (f"{faker}가 가짜로 끝낸 티켓입니다. 대기/에 두었으니 "
                                    f"{to}가 이어서 처리해 주세요. 사유: {reason or ''}")[:600]})
        except Exception:
            pass
    say(f"[재작업 인계] [{tid}] {faker or '?'} → {to} · 대기/ (사유: {reason or '-'})"
        + (f" · [자동 잠금: 하루 {daily_nth}회 반송 → ready=false, no_reclaim=true, decision_owner={upd.get('decision_owner')}]" if _locked_repeat else ""))
    return {"ticket": tid, "taker": to, "from": faker, "count": nth,
            "daily_count": daily_nth, "locked": _locked_repeat}


def note_rework_turn(taker):
    """다음 인계 때 다른 쪽이 받도록 순번을 기록한다."""
    st = _refresh_state_cache()
    try:
        st["rework_turn"] = (int(st.get("rework_turn") or 0) + 1) % max(1, len(REWORK_TAKERS))
    except Exception:
        st["rework_turn"] = 0
    save_state(st)


def note_fake_completion(who, reason, path=None, announce=True, root=None):
    """가짜 완료 1회를 장부에 적는다. 기준에 닿으면 그 일꾼을 헤르메스 티켓에서 뺀다."""
    w = _norm_who(who)
    if not w:
        return 0
    st = _refresh_state_cache()
    led = st.get("fake_completions")
    if not isinstance(led, dict):
        led = {}
    rec = dict(led.get(w) or {})
    try:
        n = int(rec.get("count", 0)) + 1
    except Exception:
        n = 1
    reasons = [str(x)[:300] for x in (rec.get("reasons") or []) if str(x).strip()]
    if reason:
        reasons.append(str(reason)[:300])
    hist = list(rec.get("history") or [])
    if path is not None:
        try:
            _m, _b = parse(path)
            hist.append({"at": now_iso(),
                         "source": _family_of(_m),
                         "title": (_m.get("title") or path.stem)[:120]})
            hist = hist[-10:]
        except Exception:
            pass
    rec.update({"count": n, "last": now_iso(), "reasons": reasons[-5:],
                "history": hist,
                "ticket": str(path.name) if path is not None else rec.get("ticket", "")})
    led[w] = rec
    st["fake_completions"] = led
    bans = st.get("fake_banned")
    if not isinstance(bans, dict):
        bans = {}
    banned_now = n >= FAKE_BAN_THRESHOLD and w not in bans
    if banned_now:
        bans[w] = {"banned_at": now_iso(), "strikes": n, "reason": str(reason or "")[:300], "handed_over": []}
    st["fake_banned"] = bans
    save_state(st)
    global _STATE_CACHE
    _STATE_CACHE = st
    if banned_now:
        moved = handover_hermes_tickets(w, root=root)
        bans[w]["handed_over"] = moved
        st["fake_banned"] = bans
        save_state(st)
        _STATE_CACHE = st
        say(f"[벌칙] {w}: 가짜 완료 {n}회 — 헤르메스 티켓 배제. 넘긴 티켓 {len(moved)}건")
        if announce:
            post_event({"source": "queue_board", "to": "pickle",
                        "task": f"[261212-277] 가짜 완료 {n}회 — {w} 헤르메스 티켓 배제",
                        "status": "info",
                        "summary": (f"{w}는 이제 헤르메스 티켓을 받지 않습니다. 대기 중 헤르메스 티켓 "
                                    f"{len(moved)}건을 키링2·피클2에게 넘겼습니다: {', '.join(moved)[:300]}")[:600]})
    return n


def _dir_sig(d):
    """디렉터리의 (mtime, md 파일 수) — 캐시 무효화 신호. 파일이 늘거나 지워지면 바뀐다."""
    try:
        st = d.stat()
        n = sum(1 for _ in d.glob("*.md"))
        return (st.st_mtime, n)
    except OSError:
        return None


_DONE_IDS_CACHE = {}   # root -> (sig, ids)


def _done_ids(root):
    """완료/ + 취소/ 에 있는 티켓 id 집합. waiting_for 해제 판정에 쓴다(2026-12-14).

    **캐시**: 완료·취소 폴더의 (mtime, 파일수)가 그대로면 다시 읽지 않는다.
    이 함수가 매 pick_next 마다 570여 개 파일을 파싱해 1.5초씩 쓰던 것을 고쳤다(2026-12-14 12:28).
    파일명에서 id 를 못 뽑는 것만 frontmatter 를 본다.
    """
    root_k = str(root)
    sigs = []
    for sub in ("완료", "취소"):
        d = Path(root) / sub
        sigs.append(_dir_sig(d) if d.exists() else None)
    sig = tuple(sigs)

    cached = _DONE_IDS_CACHE.get(root_k)
    if cached and cached[0] == sig:
        return cached[1]

    ids = set()
    for sub in ("완료", "취소"):
        d = Path(root) / sub
        if not d.exists():
            continue
        for p in d.rglob("*.md"):
            if ".bak" in p.name or p.name.startswith("."):
                continue
            m = re.match(r"^(?:auto_)?([0-9]{6}-[0-9A-Za-z]+)_", p.name)
            if m:
                ids.add(m.group(1).upper())
                continue
            # 파일명에 id 가 없을 때만 frontmatter 를 연다(드물다)
            try:
                head = p.read_text(encoding="utf-8", errors="replace")[:600]
                mm = re.search(r'^id:\s*"?([0-9A-Za-z_\-]+)"?\s*$', head, re.M)
                if mm:
                    ids.add(mm.group(1).upper())
            except Exception:
                pass
    _DONE_IDS_CACHE[root_k] = (sig, ids)
    return ids


def _dep_ids(raw):
    """depends_on/waiting_for 값에서 티켓 번호만 뽑는다.

    2026-12-21 갈래B: ["261220-PAIN1", "261220-AUDIT2"] JSON 나열,
    쉼표·공백 나열, 단일 번호를 모두 같은 규칙으로 읽는다. 예전 claim
    게이트는 전체 문자열을 한 번호로 봐서 JSON 선행이 영영 안 풀렸다.
    """
    out = []
    for x in re.findall(r"\d{6}-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)?", str(raw or "")):
        if x not in out:
            out.append(x)
    return out


def waiting_unmet(meta, root):
    """waiting_for 가 있고 그 티켓이 아직 완료되지 않았으면 True(지금 잡으면 안 됨)."""
    need = _dep_ids((meta or {}).get("waiting_for"))
    if not need:
        return False
    done = {str(x).upper() for x in _done_ids(root)}
    return any(n.upper() not in done for n in need)


def _closed_path_of(root, tid):
    """[261217-134] 완료/·취소/ 에서 번호가 정확히 같은 파일 하나(안내 문구용)."""
    pat = re.compile(r"^(?:auto_)?%s_" % re.escape(str(tid)), re.I)
    for sub in ("완료", "취소"):
        d = Path(root) / sub
        if not d.exists():
            continue
        for f in d.rglob("*.md"):
            if ".bak" in f.name or f.name.startswith("."):
                continue
            if pat.match(f.name):
                return f
    return None


def _closed_dup_reason(root, path, meta):
    """[261217-134] 이미 닫힌 번호·다른 사람이 쥔 같은 번호는 선점하지 못하게 한다.

    왜: 261217-127 은 261217-132 로 정정·완료된 뒤에도 남은 사본을 gemini_agent 가
    14:13·14:16 두 번 다시 가져갔다. 같은 번호 티켓이 둘 이상이면 find_ticket 이 먼저
    만난 파일을 돌려주므로, 어느 쪽이 닫힌 것인지 코드가 알 수 없어 같은 일을 두 번 한다.

    판정은 파일 이름이 tid + "_" 로 시작하는지(정확 일치)로 한다. _done_ids 는 빠른
    거름망으로만 쓰고(이름 앞자리 기준이라 자식 번호가 부모로 잘릴 수 있다),
    실제 차단은 정확 일치 파일이 있을 때만 한다(정상 티켓을 막지 않는다).
    """
    meta = meta or {}
    tid = str(meta.get("id") or ticket_id_of(path, meta) or "").strip().upper()
    if not tid:
        return ""
    root = Path(root)
    done = _done_ids(root)
    parts = tid.split("-")
    cands = {"-".join(parts[:2]), tid}
    if len(parts) > 2:
        cands.add("-".join(parts[:-1]))
    sup = str(meta.get("superseded_by") or "").strip().upper()
    if sup and (sup in done):
        return (f"CLOSED_ID:{tid}: {sup} 로 정정·완료된 티켓의 옛 사본입니다(superseded_by). "
                f"다시 가져갈 수 없습니다 — 번호를 정정해야 합니다.")
    if cands & done:
        closed = _closed_path_of(root, tid)
        if closed is not None:
            return (f"CLOSED_ID:{tid}: 이미 완료·취소로 닫힌 번호입니다"
                    f" ({closed.parent.name}/{closed.name}). "
                    f"남은 사본은 다시 가져갈 수 없습니다 — 번호를 정정해야 합니다.")
    try:
        actives = active_files(root)
    except Exception:
        actives = []
    for other in actives:
        try:
            if Path(other).resolve() == Path(path).resolve():
                continue
        except OSError:
            continue
        if ".bak" in Path(other).name or Path(other).name.startswith("."):
            continue
        try:
            om, _ob = parse(other)
        except Exception:
            continue
        otid = str((om or {}).get("id") or ticket_id_of(other, om) or "").strip().upper()
        if otid != tid:
            continue
        if str((om or {}).get("blocked_reason") or "").strip():
            continue
        holder = (om or {}).get("claimed_by") or Path(other).parent.name

        def _tkey(v):
            """제목 비교용 열쇠: 띄어쓰기·기호를 지우고 소문자로."""
            return re.sub(r"[^0-9a-z가-힣]+", "", str(v or "").lower())

        if _tkey((om or {}).get("title")) and _tkey((om or {}).get("title")) == _tkey(meta.get("title")):
            return (f"DUP_ID:{tid}:{holder}: 같은 번호·같은 제목의 사본을 {holder} 가 이미 쥐고 있습니다"
                    f"({Path(other).parent.name}/{Path(other).name}). "
                    f"같은 일을 두 번 하지 않도록 사본은 가져가지 않습니다.")
        # 다른 일이 같은 번호를 쓰는 경우: 막으면 일이 멈추므로 집게 두고 크게 알린다.
        say(f"⚠️ DUPLICATE_NUMBER:{tid}:{holder}: 같은 번호를 다른 일이 이미 쓰고 있습니다 "
            f"({Path(other).parent.name}/{Path(other).name} · {str((om or {}).get('title') or '')[:40]}). "
            f"번호를 정정하세요: python3 ~/.hermes/scripts/ticket_renumber.py renumber --id {tid} --to <새 번호> --file <이 파일>")
    return ""


_TEAM_CACHE = {"ts": 0.0, "teams": {}}


def _team_members(owner):
    """팀 이름(실행팀·총괄팀·지원팀…)을 구성원 id 집합으로 편다.

    2026-12-14 실측: 생성기가 owner 에 팀 이름을 적는 바람에(대기 3건) 그 티켓을
    아무도 가져가지 못했다. usable() 은 정확한 일꾼 id 만 비교하기 때문이다.
    팀 이름은 registry/teams.json(정본 + 옛 별칭)으로 풀어 구성원이면 잡게 한다.
    파일이 없거나 못 읽으면 빈 집합 — 기존 동작 그대로 둔다.
    """
    own = (owner or "").strip()
    if not own:
        return set()
    try:
        now = time.time()
        if now - _TEAM_CACHE["ts"] > 60:
            path = os.path.expanduser("~/.hermes/registry/teams.json")
            d = json.load(open(path, encoding="utf-8"))
            teams = {}
            for t, mem in (d.get("teams") or {}).items():
                teams[str(t).strip()] = {str(m).strip().lower() for m in (mem or [])}
            for alias, canon in (d.get("legacy_aliases") or {}).items():
                if canon in teams:
                    teams.setdefault(str(alias).strip(), set()).update(teams[canon])
            _TEAM_CACHE.update(ts=now, teams=teams)
        return _TEAM_CACHE["teams"].get(own, set())
    except Exception:
        return set()


QUICK_REJECT_COOLDOWN_MIN = 60


SUPPORT_WORKERS_QB = ("hermes", "hermes_2", "queing", "queing_2", "queing")


def _quick_reject_banned(meta, who):
    """1분 안 완료가 거절된 사람은 60분 동안 같은 티켓을 다시 가져가지 못한다(261215-27).

    예외: 검사 실패로 되돌아온 정당한 재시도는 이 기록을 남기지 않으므로 막히지 않는다.
    거절 기록은 증거 없이 빨리 끝내려 한 경우에만 남는다. 다른 사람은 바로 가져갈 수 있다.
    """
    by = _norm_who((meta or {}).get("quick_reject_by"))
    w = _norm_who(who)
    if not by or not w or by != w:
        return False
    raw = str((meta or {}).get("quick_reject_at") or "").strip().strip('"')
    if not raw:
        return True
    try:
        from datetime import datetime as _dt
        dt = _dt.fromisoformat(raw.replace("Z", "+00:00"))
        now = _dt.now().astimezone()
        if dt.tzinfo is None:
            dt = dt.astimezone()
        return (now - dt).total_seconds() < QUICK_REJECT_COOLDOWN_MIN * 60
    except Exception:
        return True


def _needs_strong_blocked(meta, who):
    """quick_rejects 2회 이상(needs_strong=1)은 지원팀이 다시 집지 못한다(261215-27)."""
    return str((meta or {}).get("needs_strong") or "").strip() == "1" and _norm_who(who) in SUPPORT_WORKERS_QB


def _reentry_done_only(meta, path, who):
    """261218-개선2: 게이트 반송된 티켓이라도 완료 기록과 검수 PASS 증거가 있으면
    원 담당자(rework_from)가 다시 잡아 done 만 다시 걸 수 있게 재진입을 허용한다."""
    w = _norm_who(who)
    if not w or _norm_who((meta or {}).get("rework_from")) != w:
        return False
    try:
        txt = Path(path).read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return False
    has_pass = ("PASS" in txt) or ("통과" in txt)
    has_record = ("완료 기록" in txt) or ("- 결과" in txt) or ("결과:" in txt)
    return bool(has_pass and has_record)


_TARGET_SEARCH_ROOTS = (
    "~/.hermes/services/runtime/dashboard",
    "~/.hermes/scripts",
    "/home/fred9303/.hermes/services/runtime/dashboard",
    "/home/fred9303/.hermes/scripts",
)


def _resolve_target_name(name):
    """이름만 적힌 대상 파일을 실제 위치로 찾는다(대시보드·스크립트, 깊이 3)."""
    nm = str(name or "").strip().strip('"')
    if not nm:
        return ""
    exp = os.path.expanduser(nm)
    if os.path.exists(exp) or os.path.exists(nm):
        return nm
    base = os.path.basename(nm)
    if not base:
        return ""
    hits = []
    for root in _TARGET_SEARCH_ROOTS:
        r = os.path.expanduser(root)
        if not os.path.isdir(r):
            continue
        for dp, dn, fn in os.walk(r):
            # 261218-개선2-fix: _archive·legacy_unused 는 이미 보관된 옛 파일이라 보정 대상이 아니다.
            dn[:] = [x for x in dn if x not in (".git", "__pycache__", "node_modules", "backups", ".bak",
                                                "_archive", "legacy_unused")]
            if dp.count(os.sep) - r.count(os.sep) > 2:
                dn[:] = []
                continue
            if base in fn:
                hits.append(os.path.join(dp, base))
    hits = list(dict.fromkeys(os.path.realpath(h) for h in hits))
    if len(hits) == 1:
        return hits[0]
    return ""


def _fix_target_files(dst, meta, body=None):
    """261218-개선2: claim 시 target_file 이 실재하는지 보고, 이름만 맞는 파일은 실제 경로로 보정한다.
    못 찾으면 막지 않고 티켓에 한 줄 남긴다(grep -rl 로 찾으라는 안내)."""
    fixed = {}
    missing = []
    for key in ("files", "target_file"):
        raw = str((meta or {}).get(key) or "").strip()
        if not raw:
            continue
        parts = [x.strip() for x in raw.split(",") if x.strip()]
        new = []
        changed = False
        for x in parts:
            got = _resolve_target_name(x)
            if got and got != x:
                new.append(got)
                changed = True
            else:
                new.append(x)
                if not got and not os.path.exists(os.path.expanduser(x)) and not os.path.exists(x):
                    missing.append(x)
        if changed:
            fixed[key] = ", ".join(new)
    if fixed:
        try:
            # 261218-개선2-fix: claim 은 파일을 옮긴 뒤 메타를 dst 에 쓴다. 그런데 호출부가 넘기는
            # meta 는 '이동 전(대기)' 메타라, 그대로 write_fm 하면 status=대기·claimed_by="" 로
            # 되돌아가 진행중 폴더에 '대기' 상태 티켓이 생긴다(claim 이 조용히 실패하는 유령).
            # 그래서 지금 파일에 적힌 메타를 다시 읽어 그것을 기준으로 보정한다.
            cur_meta, cur_body = parse(dst)
            if cur_meta:
                write_fm(dst, cur_meta, cur_body or body or "", fixed)
            else:
                write_fm(dst, meta, body or "", fixed)
        except Exception:
            pass
        try:
            append_log(dst, "target_file 보정 — " + ", ".join("%s: %s" % (k, v) for k, v in fixed.items()))
        except Exception:
            pass
    if missing:
        try:
            append_log(dst, "target_file 실재 확인 실패: %s — grep -rl 로 실제 파일을 찾아 고치세요"
                       % ", ".join(sorted(set(missing))[:5]))
        except Exception:
            pass
    return fixed


def _prune_stale_reservations(dry=False):
    """261218-개선2: 다음일_예약.json(파일 예약 대기열)에 남은 24시간 넘은 예약을 치운다."""
    try:
        import state_reservation as _sr
        st = _sr.load_reservations()
    except Exception:
        return 0
    files = st.get("files") or {}
    dropped = 0
    now = time.time()
    for fname, q in list(files.items()):
        keep = []
        for item in (q or []):
            try:
                ts = datetime.fromisoformat(str(item.get("ts") or ""))
                old = (now - ts.timestamp()) > 86400
            except Exception:
                old = True
            if old:
                dropped += 1
                continue
            keep.append(item)
        if keep:
            files[fname] = keep
        else:
            files.pop(fname, None)
    if dropped and not dry:
        st["files"] = files
        try:
            _sr.save_reservations(st)
        except Exception:
            return 0
    return dropped


def _designated_owner(meta):
    """지정 담당자. owner 가 any/빈값이면 fallback_owner 지정을 따른다.

    2026-12-21 갈래B: 261219-270 은 muse_4_2 지정이 fallback_owner 에만
    남아 owner=any 로 풀리며 아무나 잡았다. 지정은 반납·자동반납 뒤에도
    살아 있어야 한다.
    """
    m = meta or {}
    for k in ("owner", "fallback_owner"):
        v = str(m.get(k) or "").strip().lower()
        if v and v not in ("any", "미정", "none", "null"):
            return v
    return ""


def _owner_allowed(meta, who, path=None):
    """261218-10148: owner가 지정된 티켓은 그 담당자만 선점 가능. owner=any만 누구나."""
    owner = _designated_owner(meta)
    w = (who or "").strip().lower()
    if not owner or owner in ("any", "미정", "none", "null"):
        base_w = w.split("_")[0]
        if base_w in ("hermes", "queueing", "queuing", "nvidia", "openrouter"):
            _tier = str((meta or {}).get("tier") or "").strip().lower()
            _size = str((meta or {}).get("size") or "").strip().lower()
            return _tier == "light" or _size in ("작음", "small", "light")
        return True
    base_w = w.split("_")[0]
    _tm = _team_members(owner)
    if _tm:
        return bool(w) and (w in _tm or base_w in _tm)
    if path is not None and is_muse(path):
        return base_w == "muse"
    return owner == w or owner == base_w


def usable(path, meta, who, help_others=False):
    # 261217-136 (제안 136): 머리말 id 가 비어 있는 손상 티켓은 [?] 로 선점하지 않는다.
    if not str((meta or {}).get("id") or "").strip():
        return False
    owner = _designated_owner(meta)
    w = (who or "").strip().lower()
    # 헤르메스 입구 차단 (261216-237, 지우님 강제성 지시 2026-12-16):
    # 헤르메스 계열은 선작업 표시(제목 [선작업]·prework·lane)가 있는 티켓만 집는다. owner=any여도 본티켓은 거절.
    if w in ("gemini_agent", "gemini_web") and (not owner or owner in ("any", "미정", "none", "null")):
        return False
    if w.split("_")[0] == "hermes" and not _hermes_allowed_ticket(meta):
        return False
    if _quick_reject_banned(meta, w) or _needs_strong_blocked(meta, w):
        return False
    # 가짜 완료 재작업 인계(261213-50): 가짜를 낸 쪽은 그 티켓도, 비슷한 일도 받지 않는다.
    if w and _norm_who(meta.get("rework_from")) == w:
        # 261218-개선2: 완료 기록 + 검수 PASS 가 있는 반송 건은 원 담당자가 done 만 다시 걸 수 있다.
        if not _reentry_done_only(meta, path, w):
            return False
    if w and similar_fake_reason(w, meta, path):
        return False
    # 벌칙 확장(261213): 기준을 넘긴 일꾼은 코드 티켓도 받지 않는다.
    # owner=any여도 코드면 안 된다. 문서·확인 같은 가벼운 일은 계속 받을 수 있다.
    if is_fake_banned(w):
        try:
            _bm, _bb = parse(path)
        except Exception:
            _bm, _bb = meta, ""
        if _gate_is_code_ticket(_bm, _bb, (_bm.get("lane") or "")):
            return False
    if not owner or owner in ("any", "미정", "none", "null"):
        return True
    base_w = w.split("_")[0]
    # 2026-12-14: owner 가 팀 이름이면 구성원이 가져간다(팀 이름 때문에 멈추던 티켓).
    _tm = _team_members(owner)
    if _tm:
        return bool(w) and (w in _tm or base_w in _tm)
    # 가짜 완료 벌칙(261212-277): 기준을 넘긴 일꾼은 헤르메스 티켓을 받지 않는다.
    if _is_hermes_lane(owner) and is_fake_banned(w):
        return False
    if w and (meta.get("fake_handover_from") or "").strip().lower() == w:
        return False  # 자기 가짜 완료로 남에게 넘긴 티켓은 다시 잡지 않는다
    if is_muse(path):
        return base_w == "muse"
    if owner == w or owner == base_w:
        return True
    # 261218-10148: owner 가 지정된 티켓은 help_others 로도 다른 사람이 가로채지 못한다.
    return False


LESSONS_PATH = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/lessons_learned.jsonl")


def _guess_area(text):
    t = (text or "").lower()
    if any(k in t for k in ("music", "음악", "chart", "가사", "lyric")):
        return "음악앱"
    if any(k in t for k in ("collab", "협업", "debate", "결재")):
        return "협업관제"
    if any(k in t for k in ("study", "공부", "610", "1502", "ncs")):
        return "공부앱"
    if any(k in t for k in ("invest", "투자", "차트", "백테스트")):
        return "투자앱"
    return "공통"


def _record_lesson(ticket_id, title_or_name, reason):
    try:
        area = _guess_area(f"{title_or_name} {reason}")
        row = {"ts": now_iso(), "ticket": str(ticket_id), "area": area, "lesson": str(reason)[:180]}
        with open(LESSONS_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def _print_relevant_lessons(title_or_name, body=""):
    try:
        if not LESSONS_PATH.exists():
            return
        area = _guess_area(f"{title_or_name} {body[:300]}")
        rows = [json.loads(line) for line in LESSONS_PATH.read_text(encoding="utf-8").splitlines() if line.strip()]
        matched = [r for r in reversed(rows) if area in (r.get("area") or "") or r.get("area") == "공통"][:3]
        if matched:
            say("⚠️ [과거 오답노트 — 작업 전 확인]")
            for r in matched:
                say(f"  · ({r.get('area','?')}) {r.get('lesson','')}")
    except Exception:
        pass


_BUSY_FILES_CACHE = {}   # path(str) -> ((mtime, size), files tuple)


_BUSY_LIST_CACHE = {}   # root -> (sig, [paths])


_BUSY_FILES_CACHE = {}  # path(str) -> ((mtime, size), files tuple)


def _busy_list(root):
    """진행중 폴더의 *.md 경로 목록. NAS 디렉터리 스캔이 느려 폴더 시그니처로 캐시한다."""
    base = Path(root) / "진행중"
    if not base.exists():
        return []
    try:
        st = base.stat()
        n = sum(1 for _ in base.glob("*"))
        sig = (st.st_mtime_ns, n)
    except OSError:
        return []
    hit = _BUSY_LIST_CACHE.get(str(root))
    if hit and hit[0] == sig:
        return hit[1]
    out = [p for p in base.rglob("*.md")
           if ".bak" not in p.name and not p.name.startswith(".")]
    _BUSY_LIST_CACHE[str(root)] = (sig, out)
    return out


def _busy_files(root):
    """진행중 티켓들이 지금 잠근 파일 집합 (+ core_lock.py 가 열어 둔 파일).

    NAS 지연 대응: _active_target_map 의 10초 캐시를 함께 쓴다.
    261218-개선3: files: 뿐 아니라 target:·target_file:(본문 포함)을 읽고,
    막힘·사람답 대기·3시간 무진행·죽은 일꾼 티켓은 잠금에서 뺀다(_active_lock_exempt).
    """
    busy = set()
    try:
        for _dp_name, _dtfs in _active_target_map(root):
            busy.update(_dtfs)
    except Exception:
        pass
    try:
        busy.update(_core_lock_open_files())
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return busy


_LIVE_MUSIC = "music.html"


def _is_music_mod(f):
    s = (f or "").replace("\\", "/")
    return "music_src/" in s or s.endswith("manifest.json") or s.endswith("template.html")


_HERMES_CMP_ROOT = "/home/fred9303/.hermes"


def _norm_file(f):
    """파일 표기 정규화(261215-103 + 261220 v2 4단계): '~' 확장 · 구분자 통일 · 상대경로(.hermes 기준) 절대화 · realpath.

    디렉터리 단위 표기('dir/' · 'dir/*')는 꼬리를 떼고 경로만 남긴다.
    """
    s = (f or "").strip().strip('"').strip("'").replace("\\", "/")
    if not s:
        return ""
    if s.endswith("/*"):
        s = s[:-2]
    s = s.rstrip("/")
    if not s:
        return ""
    if s.startswith("~/"):
        s = "/home/fred9303/" + s[2:]
    elif not s.startswith("/") and "/" in s:
        s = _HERMES_CMP_ROOT + "/" + s
    if s.startswith("/"):
        try:
            s = os.path.realpath(s)
        except Exception:
            pass
    return s


def _is_dir_like(raw, resolved):
    """디렉터리 단위 작업 표기인가(끝 '/' · '/*' 또는 실제 디렉터리)."""
    r = (raw or "").strip().strip('"').strip("'").replace("\\", "/")
    if r.endswith("/") or r.endswith("/*"):
        return True
    try:
        return bool(resolved) and resolved.startswith("/") and os.path.isdir(resolved)
    except Exception:
        return False


def _same_file(a, b):
    """두 표기가 같은 파일(또는 폴더 아래 파일)을 가리키는가.

    261220 v2 4단계: 경로 정규화(realpath·상대경로=.hermes 기준·'~' 확장)로 대조하고,
    폴더 단위 작업(dir/ · dir/*)은 그 아래 경로도 겹침으로 본다.
    """
    na, nb = _norm_file(a), _norm_file(b)
    if not na or not nb:
        return False
    if na == nb:
        return True
    da = _is_dir_like(a, na)
    db = _is_dir_like(b, nb)
    if da and nb.startswith(na.rstrip("/") + "/"):
        return True
    if db and na.startswith(nb.rstrip("/") + "/"):
        return True
    if "/" in na and "/" in nb:
        return False  # 둘 다 완전경로인데 다르면 다른 파일
    ba = na.rsplit("/", 1)[-1]
    bb = nb.rsplit("/", 1)[-1]
    return bool(ba) and ba == bb


def _clash_files(mine, busy):
    """261217-9908: _files_clash 와 같은 판정으로 겹치는 '내 쪽 파일' 목록을 돌려준다(안내용)."""
    hit = []
    for f in mine:
        nf = (f or "").replace("\\", "/")
        live = (nf == _LIVE_MUSIC or nf.endswith("/" + _LIVE_MUSIC))
        if live:
            if any(_same_file(x, _LIVE_MUSIC) or _is_music_mod(x) for x in busy):
                hit.append(f)
            continue
        if _is_music_mod(nf):
            if any(_same_file(nf, x) for x in busy) or any(_same_file(_LIVE_MUSIC, x) for x in busy):
                hit.append(f)
            continue
        if any(_same_file(nf, x) for x in busy):
            hit.append(f)
    return hit


def _files_clash(mine, busy):
    """모듈 티켓끼리는 다른 모듈이면 안 겹친다. 라이브 music.html 직접 수정만 전체를 잠근다."""
    return bool(_clash_files(mine, busy))


def _active_title_keys(root):
    """진행중인 티켓들의 (번호, 제목열쇠) 집합 — pick_next 중복 사본 거르기용(가벼움).

    [261217-146] 같은 번호·같은 제목 사본이 대기에 남아 있으면 pick_next 가 그걸 뽑고
    claim 단계에서 DUP_ID 로 튕겨 헛바퀴를 돈다. active_files()+parse(캐시됨)만 쓴다.
    """
    keys = set()
    try:
        for o in active_files(root):
            try:
                om, _ = parse(o)
            except Exception:
                continue
            tid = str((om or {}).get("id") or ticket_id_of(o, om) or "").strip().upper()
            tk = re.sub(r"[^0-9a-z가-힣]+", "", str((om or {}).get("title") or "").lower())
            if tid and tk:
                keys.add((tid, tk))
    except Exception:
        return set()
    return keys


def _active_dup_skip(meta, keys):
    if not keys:
        return False
    tid = str((meta or {}).get("id") or "").strip().upper()
    tk = re.sub(r"[^0-9a-z가-힣]+", "", str((meta or {}).get("title") or "").lower())
    return bool(tid and tk and (tid, tk) in keys)


LAST_PROJECT_PATH = Path(os.environ.get("QUEUE_LAST_PROJECT_PATH")
                         or os.path.expanduser("~/.hermes/state/last_project.json"))


def _norm_project(s):
    return re.sub(r"\s+", "", str(s or "")).strip().lower()


def load_last_projects():
    try:
        d = json.loads(LAST_PROJECT_PATH.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def record_last_project(who, project, ticket=""):
    """완료한 일꾼의 직전 완료 project를 가볍게 남긴다(실패해도 완료는 계속)."""
    w = _norm_who(who)
    pj = str(project or "").strip()
    if not w or not pj:
        return False
    try:
        st = load_last_projects()
        st[w] = {"project": pj, "ticket": str(ticket or ""), "at": now_iso()}
        LAST_PROJECT_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = LAST_PROJECT_PATH.with_name(LAST_PROJECT_PATH.name + ".tmp")
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, LAST_PROJECT_PATH)
        return True
    except Exception:
        return False


def last_project_of(who):
    """그 일꾼이 마지막으로 완료한 티켓의 project(없으면 '')."""
    d = load_last_projects().get(_norm_who(who))
    if isinstance(d, dict):
        return str(d.get("project") or "").strip()
    return str(d or "").strip()


def _same_project(meta, project):
    lp = _norm_project(project)
    if not lp:
        return False
    return _norm_project((meta or {}).get("project")) == lp


_LAST_STICKY_NOTE = ""


def _sticky_reorder(cands, who):
    """261219-S09: 같은 prio 안에서 직전 완료 project와 같은 티켓을 맨 앞으로.

    · 직전 완료 project(last_project)가 없으면 순서를 건드리지 않는다.
    · 앞쪽에 나보다 우선순위 숫자가 작은(더 급한) 후보가 있으면 양보한다
      — 0순위 긴급 티켓 양보 규칙 유지.
    · 4분면 점수 정렬은 그대로 두고, 첫 자리만 바꾼다(같은 prio 끼리의 가산점).
    """
    global _LAST_STICKY_NOTE
    _LAST_STICKY_NOTE = ""
    lp = last_project_of(who)
    if not lp or len(cands) < 2:
        return cands
    hit_i = None
    for i, c in enumerate(cands):
        try:
            if _same_project(c[4], lp):
                hit_i = i
                break
        except Exception:
            continue
    if hit_i is None or hit_i == 0:
        return cands
    hit = cands[hit_i]
    hit_prio = meta_prio(hit[4])
    for c in cands[:hit_i]:
        try:
            if meta_prio(c[4]) < hit_prio:
                return cands      # 더 급한 티켓이 앞에 있다 → 양보
        except Exception:
            continue
    _LAST_STICKY_NOTE = "직전 완료 project '%s' 이어서: [%s] %s" % (
        lp, hit[4].get("id", "?"), str(hit[4].get("title") or "")[:40])
    return [hit] + [c for j, c in enumerate(cands) if j != hit_i]


def pick_next(root, who, help_others=False, exclude=None):
    cands = []
    busy = _busy_files(root)
    try:
        _ACTIVE_TITLES = _active_title_keys(root)
    except Exception:
        _ACTIVE_TITLES = set()
    _excl = {str(x) for x in (exclude or ())}
    for p in pending_files(root):
        if _excl and str(p) in _excl:
            continue
        if not p.exists():          # 누군가 이미 집어 간 경우 — 캐시가 낡은 것뿐
            _invalidate_file_cache()
            continue
        try:
            meta, _pb = parse(p)
        except FileNotFoundError:
            _invalidate_file_cache()
            continue
        if not usable(p, meta, who, help_others):
            continue
        _gb = _claim_gate_block(meta, root, _pb, who=who)
        if _gb:
            continue
        # 261218 실행팀 자동 승격: 1회 이상 반납 또는 tier=heavy는 상위 슬롯(keyring_1/2, pickle_3/4)만 선점
        _low_exec = who in ("gemini_auto", "gemini_auto1", "gemini_auto2", "keyring_3", "keyring_4", "keyring_5")
        _tier_m = str(meta.get("tier") or "").strip().lower()
        _rq_m = max(int(meta.get("requeue_count") or 0), int(meta.get("return_count") or 0))  # AA025: 반납 수도 자동 승격 기준
        _own_m = str(meta.get("owner") or "").strip().lower()
        if _low_exec and _own_m != who.lower() and (_tier_m == "heavy" or _rq_m >= 1):
            continue
        # 261217-146: 이미 다른 사람이 쥔 같은 번호·같은 제목 사본은 pick_next 도 건너뛴다.
        #   (예전에는 claim 만 막아 pick_next 가 뽑고 튕기며 헛바퀴를 돌았다)
        if _active_dup_skip(meta, _ACTIVE_TITLES):
            continue
        if resume_blocked_until(meta) is not None:
            continue
        if waiting_unmet(meta, root):
            continue
        # 261215-103: 격리돼야 할 티켓(결정 대기 decision_owner / 수동 격리 흔적 hold_reason)이
        #   대기에 남아 있으면 잡지 않는다. 단 blocked_reason 은 자동회수가 대기로 돌려보낼 때도
        #   남기므로(선행 일 막힘) 차단에 넣으면 영영 안 잡히는 회귀가 난다 — 제외한다.
        if str(meta.get("decision_owner") or "").strip() or str(meta.get("hold_reason") or "").strip():
            continue
        # 파일 충돌: 진행중인 사람이 쥔 파일을 요구하면 건너뛴다(2026-12-14).
        mine = _ticket_files(meta, _pb)
        if mine and busy and _files_clash(mine, busy):
            continue
        _size = (meta.get("size") or meta.get("tier") or "").lower()
        _is_small = (_size in ("작음", "light", "small") or "qa_" in p.name or "fix_" in p.name)
        _w = (who or "").lower()
        if _w in ("pickle_3", "pickle_4", "keyring_3", "keyring_4", "keyring_5"):
            _bias = 0 if _is_small else 1
        elif _w in ("pickle", "pickle_2", "keyring", "keyring_2", "queing", "queing_2"):
            _bias = 0 if not _is_small else 1
        else:
            _bias = 0
        try:
            _mt_h = (time.time() - p.stat().st_mtime) / 3600.0
        except Exception:
            _mt_h = None
        # 261216-51: 4분면(긴급중요→중요여유→긴급단순→나중에) + 분면 안 동적 점수.
        cands.append(order_key(meta, _pb, _mt_h, p.name, _bias) + (p, meta))
    cands.sort()
    if cands:
        cands = _sticky_reorder(cands, who)   # 261219-S09 같은 project 이어 집기
    return (cands[0][3], cands[0][4]) if cands else (None, {})


def _claim_start_record(path, who, tid="", how="가져감"):
    """선점이 끝나면 '선점, 조사 시작' 한 줄을 자동으로 남긴다(261218-개선1 요구 1).

    실측(2026-12-18 15:15, 261218-개선1): claim 은 '대기 → 진행중 가져감'만 적었고
    '## 시작 기록 (자동)' 칸은 비어 있었다. 감독관 배정으로 잡힌 티켓은 그 한 줄조차 없어
    큐가 보기에 '조용한 티켓'이 됐다. 선점 즉시 시작 기록을 남겨 그 공백을 없앤다.
    """
    try:
        append_log(path, "%s: 선점, 조사 시작 (%s) — 조사지도·대상 파일부터 확인" % (who, how))
    except Exception:
        pass
    try:
        text = path.read_text(encoding="utf-8")
        head = "## 시작 기록 (자동)"
        if head in text and "선점, 조사 시작:" not in text:
            stamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M")
            line = "- 선점, 조사 시작: %s · %s (자동 기록)" % (stamp, who)
            path.write_text(text.replace(head, head + "\n" + line, 1), encoding="utf-8")
    except Exception:
        pass


def append_log(path, line):
    meta, body = parse(path)
    body = body.rstrip() + f"\n- {now_iso()} {line}\n"
    write_fm(path, meta, body)


def load_state():
    try:
        return json.loads(STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(st):
    STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(STATE_PATH.parent), prefix=".qs_", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=2)
    os.replace(tmp, STATE_PATH)


def load_pool(root):
    p = root / POOL_NAME
    if not p.exists():
        return []
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except Exception as exc:
        say(f"[warn] {POOL_NAME} 읽기 실패: {exc}")
        return []
    items = data.get("items", data) if isinstance(data, dict) else data
    return [x for x in items if isinstance(x, dict) and x.get("pool_id")]


def pool_already_queued(root, pool_id):
    for p in pending_files(root) + active_files(root):
        meta, body = parse(p)
        if meta.get("pool_id") == pool_id or f"pool_id: {pool_id}" in body:
            return True
    return False


CHAIN_ITEM_SEP = ";"


CHAIN_FIELD_SEP = "|"


def chain_kind(title, content="", target_file=""):
    """261219-12 (AA010 후속): 변경 종류 5종 분류 — 설치/코드/규칙/자료/일반.

    머리말 `변경:` 이 있으면 그 값을 먼저 믿고, 없으면 제목 낱말 → 코드 파일 확장자 순서로 본다.
    """
    _t = str(title or "")
    _body = str(content or "")[:1500]
    _tf = str(target_file or "")
    m = re.search(r"^변경\s*:\s*(설치|코드|규칙|자료|일반)", _body, re.M)
    if m:
        return m.group(1)
    if re.search(r"설치|도입|흡수|적용", _t):
        return "설치"
    if re.search(r"규칙|지침|필독|운영규칙|정본", _t):
        return "규칙"
    if re.search(r"자료|조사|수집|색인|목록|전수", _t):
        return "자료"
    _code = re.findall(r"[\w\-./]+\.(?:py|html|js|css|sh)", _tf + " " + _body)
    if _code:
        return "코드"
    return "일반"


CHAIN_TEMPLATES = {
    "설치": "[후속] {t} 연동 확인: 사용 증거(호출 횟수·붙은 화면·줄어든 숫자)|any|5",
    "코드": "[후속] {t} 코드 변경 영향도 조사(관계망)|any|5",
    "규칙": "[후속] {t} 규칙 전파 확인(정본·입구·운영규칙·스킬)|any|5",
    "자료": "[후속] {t} 연관성 조사: 기존 결정·티켓 연결|any|5",
    "일반": "[후속] {t} 완료 후 영향도·배운점·전파 확인|any|5",
}


def chain_line_for(ct, title="", content="", target_file=""):
    """제목·본문으로 5종을 골라 chain 한 줄을 만든다(칸 구분자 | 는 제거된 ct 사용)."""
    kind = chain_kind(title, content, target_file)
    return CHAIN_TEMPLATES.get(kind, CHAIN_TEMPLATES["일반"]).format(t=ct)


def parse_chain(meta):
    """머리말 chain 값 → [{"title","owner","prio","size"}] (잘못 적힌 칸은 기본값)."""
    raw = str(meta.get("chain") or "").strip()
    out = []
    if not raw:
        return out
    for chunk in raw.split(CHAIN_ITEM_SEP):
        chunk = chunk.strip()
        if not chunk:
            continue
        f = [x.strip() for x in chunk.split(CHAIN_FIELD_SEP)]
        title = f[0]
        if not title:
            continue
        owner = (f[1].lower() if len(f) > 1 and f[1]
                 else str(meta.get("owner") or "any").lower())
        prio_raw = f[2] if len(f) > 2 and f[2] else "5"
        size = size_value(f[3]) if len(f) > 3 else ""
        resume = f[4] if len(f) > 4 and f[4] else ""
        out.append({"title": title, "owner": owner,
                    "prio": fold_priority(prio_raw), "size": size, "resume": resume})
    return out


def chain_children(root, parent_id):
    """이 부모 티켓이 이미 만든 연쇄 티켓 파일 이름(대기·진행중·완료 전부)."""
    prefix = f"auto_chain_{parent_id}_"
    found = set()
    for sub in ("대기", "보류", "제안함", "완료", "취소"):
        d = root / sub
        if d.exists():
            found.update(p.name for p in d.glob(prefix + "*.md"))
    active = root / "진행중"
    if active.exists():
        for d in active.iterdir():
            if d.is_dir():
                found.update(p.name for p in d.glob(prefix + "*.md"))
    return found


def spawn_chain(root, parent_id, meta, who, summary, no_event=False, dry=False):
    """완료된 티켓의 chain 목록대로 대기/에 다음 티켓을 만든다. 같은 부모로 두 번 만들지 않는다."""
    items = parse_chain(meta)
    if not items:
        return []
    made = []
    already = chain_children(root, parent_id)
    for i, it in enumerate(items, 1):
        slug = re.sub(r"[^\w가-힣]+", "_", it["title"])[:40].strip("_") or "다음"
        name = f"auto_chain_{parent_id}_{i}_{slug}.md"
        if name in already:
            continue
        # 261222-SLIM-BYPASS1: spawn_chain()도 slim_gates 24h 중복·일일 상한 통과 필수 (AUTO_BYPASS_GATE=0 OFF)
        if os.getenv("AUTO_BYPASS_GATE", "1") == "1":
            try:
                import sys as _s_bp
                _bp_dir = str(Path.home() / ".hermes/shared/lib")
                if _bp_dir not in _s_bp.path:
                    _s_bp.path.insert(0, _bp_dir)
                from slim_gates import allow_ticket_create as _bp_allow
                _bp_ok, _bp_reason = _bp_allow("auto_chain", f"{parent_id}:{it['title']}")
                if not _bp_ok:
                    print(f"🚫 [AUTO_BYPASS_GATE:{_bp_reason}] 연쇄 생성 억제: {name}")
                    continue
            except Exception:
                pass
        # 261220-키링: 번호는 예약 잠금 발급기(alloc_id)로 받는다.
        # 예전엔 next_ticket_id 를 그대로 불러, 같은 순간에 두 프로세스가 만들면
        # 같은 번호가 나왔다(실측: 261220-1166 이 대기·완료에 동시 존재).
        try:
            from ticket_number import alloc_id as _chain_alloc
            tid = _chain_alloc(root)
        except Exception:
            tid = next_ticket_id(root)
        m = {"id": tid, "title": it["title"], "owner": it["owner"], "priority": it["prio"], "status": "대기", "tier": "light", "stage": "검수",
             "size": it["size"], "est": "30분", "created": now_iso(),
             "source": f"연쇄 티켓 — {parent_id} 완료 후 자동 생성", "parent": parent_id,
             # 261219-12 (AA010 후속): 규칙 1 — 후속은 부모에 선행 연결(depends_on)을 건다.
             "depends_on": parent_id}
        if it.get("resume"):
            m["resume_after"] = it["resume"]
        lines = "".join(f'{k}: "{v}"\n' if k not in ("priority",) and not str(v).isdigit()
                        else f"{k}: {v}\n" for k, v in m.items())
        body = (f"\n# {it['title']}\n\n"
                f"앞선 일({parent_id})이 끝나서 자동으로 만들어진 다음 일이에요.\n\n"
                f"- 앞선 일: {parent_id} {meta.get('title') or ''}\n"
                f"- 앞선 완료 요약: {summary or '(없음)'}\n"
                f"- 만든 주체: {who}\n\n"
                f"## 진행 기록\n- {now_iso()} queue_board: {parent_id} 완료 → 연쇄 티켓 자동 생성\n")
        if dry:
            say(f"[연쇄] (미리보기) {tid} {name} owner={it['owner']} pri={it['prio']}")
            made.append((tid, name))
            continue
        # 후속 흐름제어 (2026-12-20 muse_3): 열린 후속 총량 상한. 넘으면 파일을 만들지 않고 부모 기록 한 줄로 합친다(보류로 보내 불리지 않음).
        CHAIN_OPEN_CAP = 10
        _wait = qdb_query.list_paths(root, "대기") if (root / "대기").exists() else []
        _hold = list((root / "보류").rglob("*.md")) if (root / "보류").exists() else []
        _chain_wait = sum(1 for p in _wait if p.name.startswith("auto_chain_"))
        _chain_open = _chain_wait + sum(1 for p in _hold if p.name.startswith("auto_chain_"))
        if _chain_open >= CHAIN_OPEN_CAP or len(_wait) >= 40 or len(_hold) >= 80:
            try:
                _led = root.parent / "후속_상한_기록.md"
                with open(_led, "a", encoding="utf-8") as _fh:
                    _fh.write(f"- {now_iso()} 부모 {parent_id} 후속 합침(열린 후속 {_chain_open}건 상한): {it['title']}\n")
            except Exception as _io_exc:
                print(f"[io_warn] {_io_exc}", file=sys.stderr)
            say(f"[연쇄] {parent_id}: 열린 후속 {_chain_open}건 상한이라 새 파일 없이 합쳤습니다.")
            continue
        _route = "대기"  # 2026-12-21 보류 급증 차단: 상한이면 위에서 기록 합침, 아니면 대기만 (2026-12-22 C: 닿지 않는 status:보류 분기 제거)
        dest = root / _route / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(f"---\n{lines}---\n{body}", encoding="utf-8")
        _mirror_after_move(dest)  # 261219-270 연쇄 생성도 거울
        register_number_map(root, tid, f"{_route}/{name}", it["title"])
        say(f"[연쇄] {parent_id} 완료 → {tid} {_route}/{name} "
            f"(owner {it['owner']}, pri {it['prio']})")
        if not no_event:
            post_event({"source": who, "to": it["owner"],
                        "task": f"[{tid}] 연쇄 티켓: {it['title']}",
                        "status": "assigned",
                        "summary": f"{parent_id} 완료 후 자동 생성 — {_route}/{name}"})
        made.append((tid, name))
    if not made:
        say(f"[연쇄] {parent_id}: 만들 다음 일이 없거나 이미 만들어져 있습니다.")
    return made


_ID_SET_CACHE = {}   # root -> (dir signature, monotonic ts, id set)


_ID_SET_TTL = 5.0


def _root_sig(root):
    """대기·진행중·보류·완료·취소의 (mtime, 항목수) 서명 — 목록이 바뀌면 캐시 무효."""
    root = Path(root)
    parts = []
    for sub in ("대기", "진행중", "보류", "완료", "취소", "보류_중복정리"):
        d = root / sub
        if not d.exists():
            continue
        try:
            st = d.stat()
            parts.append((sub, st.st_mtime_ns, sum(1 for _ in d.glob("*"))))
        except OSError:
            pass
    return tuple(parts)


def _fast_id_set(root):
    """티켓 번호 집합을 파일 내용 전체 파싱 없이 만든다.

    기존 next_ticket_id/_global_id_exists 는 대기·진행중·보류·완료·취소의
    모든 .md 를 읽어 앞부분 350~전부 파싱했다(5~6초). 파일명에 번호가 있는
    경우가 대부분이라 이름만 보고, 이름이 없는 파일만 앞 500자를 읽는다.
    같은 프로세스 안에서는 짧은 TTL 캐시로 두 번 훑지 않는다.
    """
    root = Path(root)
    key = str(root)
    sig = _root_sig(root)
    now = time.time()
    hit = _ID_SET_CACHE.get(key)
    if hit and hit[0] == sig and (now - hit[1]) < _ID_SET_TTL:
        return hit[2]

    ids = set()
    mapp = root / MAP_NAME
    if mapp.exists():
        try:
            body = mapp.read_text(encoding="utf-8", errors="ignore")
            ids.update(x.strip().strip("\"'")
                       for x in re.findall(r"^\|\s*#\d+\s*\|\s*([^|]+?)\s*\|", body, re.M))
        except Exception:
            pass
    # 261217-145: 우회 생성 감지 기록(intake_bypass_seen)에 남은 번호도 다시 쓰지 않는다.
    try:
        import json as _json_bp
        _bp = Path(os.path.expanduser("~/.hermes/state/intake_bypass_seen.json"))
        _is_real_root = False
        try:
            _is_real_root = (Path(root).resolve() == Path(ROOT).resolve())
        except Exception:
            _is_real_root = False
        if _is_real_root and _bp.exists():
            for _bn in (_json_bp.loads(_bp.read_text(encoding="utf-8")).get("seen") or []):
                _bm = re.match(r"^(?:auto_)?(\d{6}-\d{2,3})_", str(_bn))
                if _bm:
                    ids.add(_bm.group(1))
    except Exception:
        pass
    for sub in ("대기", "진행중", "보류", "완료", "취소", "보류_중복정리"):
        d = root / sub
        if not d.exists():
            continue
        for f in d.rglob("*.md"):
            if ".bak" in f.name or f.name.startswith("."):
                continue
            m = re.match(r"^(?:auto_)?(\d{6}-\d{2,3})_", f.name)
            if m:
                ids.add(m.group(1))
                continue
            try:
                head = f.read_text(encoding="utf-8", errors="ignore")[:500]
            except OSError:
                continue
            m2 = re.search(r'^id:\s*"?([^"\n]+)', head, re.M)
            if m2:
                ids.add(m2.group(1).strip().strip("\"'"))
    _ID_SET_CACHE[key] = (sig, now, ids)
    return ids


def next_ticket_id(root):
    # 2026-12-16 병목 개선: 전체 파일 파싱 대신 번호 집합 캐시/파일명 스캔.
    # 정확성은 유지(번호 없는 파일은 앞부분에서 id 추출)하면서 5초 → 0.2초대.
    today = datetime.now().astimezone().strftime("%y%m%d")
    ids = _fast_id_set(root)
    seqs = []
    for tid in ids:
        m = re.match(rf"^(?:auto_)?{today}-(\d+)$", str(tid))
        if m:
            seqs.append(int(m.group(1)))
    # 안전장치: 오늘 번호가 하나도 안 보이면 예전처럼 전체 파싱으로 재확인
    if not seqs:
        seqs = []
        for sub in ("대기", "진행중", "보류", "완료", "취소"):
            d = Path(root) / sub
            if not d.exists():
                continue
            for p in d.rglob("*.md"):
                if ".bak" in p.name:
                    continue
                try:
                    meta, _ = parse(p)
                except Exception:
                    continue
                tid = str(meta.get("id") or "").strip().strip('"').strip("'")
                m = re.match(rf"^(?:auto_)?{today}-(\d+)$", tid)
                if m:
                    seqs.append(int(m.group(1)))
    # 261217-145: 번호 예약표(.티켓번호_예약)에 남은 오늘 번호도 이미 쓴 것으로 본다.
    try:
        _rk = Path(root) / ".티켓번호_예약"
        _rd, _rs = _rk.read_text(encoding="utf-8").strip().split(":", 1)
        if _rd == today:
            seqs.append(int(_rs))
    except Exception:
        pass
    nxt = (max(seqs) + 1) if seqs else 1
    return f"{today}-{nxt:02d}"


def next_ticket_seq(root):
    ids = []
    for p in pending_files(root) + active_files(root):
        meta, _ = parse(p)
        m = re.match(r"AP(\d+)$", (meta.get("id") or "").upper())
        if m:
            ids.append(int(m.group(1)))
    return (max(ids) + 1) if ids else 1


def create_from_pool(root, who, no_event):
    """상시 풀에서 1건 생성 → 대기/ 에 티켓 파일. 반환: 티켓 path 또는 None."""
    pool = load_pool(root)
    if not pool:
        return None
    st = load_state()
    created = st.setdefault("pool_created", {})
    now = datetime.now().astimezone()
    order = st.get("pool_cursor", 0) % len(pool)
    for i in range(len(pool)):
        item = pool[(order + i) % len(pool)]
        pid = item["pool_id"]
        if pool_already_queued(root, pid):
            continue
        last = created.get(pid)
        if last:
            try:
                gap_h = (now - datetime.fromisoformat(last)).total_seconds() / 3600
                if gap_h < float(item.get("cooldown_h", POOL_COOLDOWN_H)):
                    continue
            except ValueError:
                pass
        tid = next_ticket_id(root)
        name = f"auto_pool_{pid}.md"
        dest = root / "대기" / name
        body = item.get("body") or f"# {item.get('title', pid)}\n"
        body = body.replace("{date}", now.strftime("%Y-%m-%d"))
        meta = {
            "id": tid, "owner": who, "priority": fold_priority(item.get("priority", 2)),
            "status": "대기", "est": item.get("est", "30분"), "created": now_iso(),
            "source": f"상시 순환 풀({POOL_NAME}) 자동 생성 — 대기 고갈",
            "pool_id": pid,
        }
        lines = "".join(f'{k}: "{v}"\n' if k not in ("priority",) and not str(v).isdigit()
                        else f"{k}: {v}\n" for k, v in meta.items())
        text = (f"---\n{lines}---\n\n{body}\n\n"
                "완료할 때는 진행 기록에 원인, 과정, 결과, 확인 방법, 다시 쓸 것, 실패 모양, 증거 자리 "
                "다섯 줄을 적어야 합니다. 하나라도 빠지면 완료로 닫히지 않습니다.\n"
                        "\n## 완료 기록 양식\n- 원인: \n- 과정: \n- 결과: \n- 검증(방법·증거 자리): \n- 교훈/실패 모양: \n"
                f"\n## 진행 기록\n- {now_iso()} queue_board: 상시 풀 티켓 생성\n")
        dest.write_text(text, encoding="utf-8")
        _mirror_after_move(dest)  # 261219-270 풀 생성도 거울
        created[pid] = now_iso()
        st["pool_cursor"] = (order + i + 1) % len(pool)
        save_state(st)
        say(f"[상시 풀] 대기 고갈 → {tid} 자동 생성: {name} ({item.get('title', pid)})")
        if not no_event:
            post_event({"source": "queue_board", "to": who,
                        "task": f"[{tid}] 상시 풀 자동 생성: {item.get('title', pid)}",
                        "status": "queued",
                        "summary": f"대기/에 집을 티켓이 없어 상시 순환 풀에서 1건 보충 ({name})"})
        register_number_map(root, tid, f"대기/{name}", item.get("title", pid))
        return dest
    say("[상시 풀] 남은 항목이 모두 대기열에 있거나 쿨다운 중입니다.")
    return None


MAP_NAME = "번호매핑.md"


def register_number_map(root, tid, relpath, title=""):
    """새 티켓을 공용 번호매핑.md 에 `| #N | id | 상대경로 |` 로 자동 등록한다.

    이미 같은 id 가 표에 있으면 건드리지 않는다(멱등). 실패해도 티켓 생성은 막지 않는다.
    반환: 부여한 번호(int) 또는 None.
    """
    try:
        p = Path(root) / MAP_NAME
        if not p.exists():
            return None
        lock = Path(root) / ".번호매핑.lock"
        _redis_locked = False
        _redis_owner = f"qb:{os.getpid()}"
        try:
            import redis_lock_cache as _rlc
            _redis_locked = _rlc.acquire_lock("queue_board:number_map", _redis_owner, ttl=15)
        except Exception:
            pass
        try:
            with open(lock, "a+", encoding="utf-8") as lf:
                try:
                    import fcntl
                    fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
                except Exception:
                    pass
                body = p.read_text(encoding="utf-8")
                tid_s = str(tid).strip()
                if re.search(rf"^\|\s*#\d+\s*\|\s*{re.escape(tid_s)}\s*\|", body, re.M):
                    return None
                nums = [int(m) for m in re.findall(r"^\|\s*#(\d+)\s*\|", body, re.M)]
                nxt = (max(nums) + 1) if nums else 1
                if not body.endswith("\n"):
                    body += "\n"
                body += f"| #{nxt} | {tid_s} | {relpath} |\n"
                body = re.sub(r"현재 마지막:\s*#\d+", f"현재 마지막: #{nxt}", body)
                tmp = p.with_name(p.name + ".tmp")
                tmp.write_text(body, encoding="utf-8")
                os.replace(tmp, p)
                return nxt
        finally:
            if _redis_locked:
                try:
                    import redis_lock_cache as _rlc
                    _rlc.release_lock("queue_board:number_map", _redis_owner)
                except Exception:
                    pass
    except Exception as exc:
        print(f"[warn] 번호매핑 등록 실패: {exc}", file=sys.stderr)
        return None


def backfill_number_map(root, lanes=("대기", "진행중")):
    """대기·진행중 티켓 중 번호매핑.md 에 없는 id 를 자동 등록한다(수동 누락 방지).

    반환: 새로 등록한 건수. 실패해도 목록 조회는 막지 않는다.
    """
    root = Path(root)
    p = root / MAP_NAME
    if not p.exists():
        return 0
    try:
        body = p.read_text(encoding="utf-8")
    except Exception:
        return 0
    mapped = {m.strip() for m in re.findall(r"^\|\s*#\d+\s*\|\s*([^|]+?)\s*\|", body, re.M)}
    added = 0
    for lane in lanes:
        d = root / lane
        if not d.exists():
            continue
        for path in sorted(d.rglob("*.md")):
            if ".bak" in path.name:
                continue
            try:
                with path.open("r", encoding="utf-8", errors="replace") as fh:
                    t = fh.read(400)
            except Exception:
                continue
            m = re.search(r'^id:\s*"?([^"\n]+)', t, re.M)
            tid = (m.group(1).strip() if m else path.stem.split("_")[0])
            if not tid or tid in mapped:
                continue
            n = register_number_map(root, tid, str(path.relative_to(root)))
            if n:
                mapped.add(tid)
                added += 1
    return added


def _global_id_exists(tid, root=None):
    """이미 쓰인 번호인지 확인. 2026-12-16 병목 개선: 전체 파일 파싱 대신
    _fast_id_set(파일명+번호매핑)을 쓰고, 지정한 root 기준이다(옛날엔 하드코딩된
    실제 루트를 매번 rglob 해서 6초)."""
    root = Path(root or ROOT)
    tid = str(tid or "").strip().strip("\"'")
    if not tid:
        return False
    return tid in _fast_id_set(root)


try:
    import dup_words as _dup_words
except Exception:  # 토큰기를 못 읽어도 입구가 멈추면 안 된다
    _dup_words = None


_CODE_EXT = ("py", "js", "html", "css", "scss", "ts", "tsx", "jsx", "vue",
             "json", "sh", "yml", "yaml", "service", "timer")


_INTAKE_PATH_RE = re.compile(
    r"(?:~|\.{1,2})?[\w./\-]*[\w\-]\.(?:" + "|".join(_CODE_EXT) + r")\b")


def _intake_is_doc_ref(p):
    """티켓/제안 문서·자리표시자는 '고칠 코드 파일'이 아니다."""
    name = Path(p).name
    if "백로그_큐" in p or "/backups/" in p:
        return True
    if re.match(r"^(?:auto_)?\d{6,8}[-_]", name):
        return True
    if re.match(r"^(?:auto_)?\d{8}_", name):
        return True
    if re.search(r"YYYY|XXX|<[^>]*>|\{\{|\$\{", p):
        return True
    if name.startswith(".") or "*" in p or "?" in p:  # 261221-1302 자리표시(.timer, *.sh) 제외
        return True
    if any(k in p for k in ("/조사지도/", "/제미나이_함/", "/gemini_", "/shared/", "/설계/", "/참고/")) or name.lower().endswith(".md"):  # 261221-1302
        return True
    return False


def _intake_targets(title, body):
    """본문이 지목한 코드 파일 후보(중복 제거, 최대 10)."""
    out, seen = [], set()
    for m in _INTAKE_PATH_RE.findall(title + " " + body):
        if _intake_is_doc_ref(m):
            continue
        key = Path(m).name
        if key in seen:
            continue
        seen.add(key)
        out.append(m)
        if len(out) >= 10:
            break
    return out


def _intake_file_exists(raw):
    """_gate_find_file 재사용(깊이 제한·무거운 폴더 제외가 이미 들어 있다)."""
    try:
        p = str(raw or "").strip().strip("`'\"")
        if not p:
            return False
        # 261214-25 보수: ~ 와 ./ 를 실제 경로로 편다.
        # (예전엔 '~/.hermes/scripts/x.py' 가 정규식에서 '~' 가 빠져
        #  '/.hermes/scripts/x.py' 라는 없는 절대경로로 바뀌어 정상 티켓이 거절됐다)
        if p.startswith("~"):
            p = str(Path(p).expanduser())
        elif p.startswith("./"):
            p = p[2:]
        return bool(_gate_find_file(p))
    except Exception:
        return False


def _intake_norm(s):
    return re.sub(r"[^0-9A-Za-z가-힣]+", "", str(s or "")).lower()


def _intake_title_of(meta, path):
    """티켓 제목: meta['title'] → 없으면 파일이름에서 auto_<id>_ 접두를 떼어 쓴다."""
    t = (meta.get("title") or "").strip()
    if t:
        return t
    stem = Path(path).stem
    stem = re.sub(r"^(?:auto_)?\d{6,8}[-_]", "", stem)
    return stem.replace("_", " ")


class _DupWordsFallback:
    """dup_words 를 못 읽을 때 쓰는 최소 대체(껍데기 단어만 뺀다)."""
    _STOP = set('auto dev qa music 뮤직앱 음악앱 차트 chart 모듈 파일 코드 검수 점검 정리 작업'.split())

    @staticmethod
    def words(t):
        return {w.lower() for w in re.findall(r'[가-힣]{2,}|[A-Za-z]{2,}', str(t or ''))
                if not re.fullmatch(r'\d+', w) and w.lower() not in _DupWordsFallback._STOP}


if _dup_words is None:
    _dup_words = _DupWordsFallback


def _intake_dup_check(root, title):
    """같은 제목(정규화)의 티켓이 대기·진행중·보류에 있으면 그 경로를 돌려준다."""
    want = _intake_norm(title)
    if len(want) < 8:
        return None
    pools = []
    d = root / "대기"
    if d.exists():
        pools.extend(p for p in d.glob("*.md") if p.is_file() and ".bak" not in p.name)
    _bd = root / PREWORK_LANE        # 261217-9910: 보조 레인도 중복 검사에 넣는다
    if _bd.exists():
        pools.extend(p for p in _bd.glob("*.md") if p.is_file() and ".bak" not in p.name)
    base = root / "진행중"
    if base.exists():
        for who in base.iterdir():
            if who.is_dir():
                pools.extend(p for p in who.glob("*.md") if ".bak" not in p.name)
    d = root / "보류"
    if d.exists():
        pools.extend(p for p in d.glob("*.md") if p.is_file() and ".bak" not in p.name)
    for p in pools:
        try:
            m, _b = parse(p)
        except Exception:
            continue
        other = _intake_norm(re.sub(r"^(?:auto_)?\d{6,8}[-_]", "", Path(p).stem)
                                  .replace("_", " "))
        if not other:
            continue
        if other == want:
            return p
        # 한쪽이 다른 쪽을 통째로 품는 경우(자동 생성 제목이 길어지는 일이 많다)
        short, long_ = (other, want) if len(other) <= len(want) else (want, other)
        if len(short) >= 8 and short in long_:
            return p
        # 261214-51: 껍데기 단어(날짜·접두어·화면이름·일반어)를 뺀 낱말로만 겹침을 센다.
        # 사전은 공유/중복_제외어.txt — 코드는 dup_words 가 읽는다(없으면 내장 기본값).
        # 261214-25 보수(짧은 쪽의 70%)는 그대로 둔다.
        w_short = _dup_words.words(str(_intake_title_of(m, p)))
        w_want = _dup_words.words(str(title))
        if w_short and w_want:
            inter = w_short & w_want
            smaller = w_short if len(w_short) <= len(w_want) else w_want
            _ENT = {"지원팀", "총괄팀", "실행팀", "기동팀", "개발팀", "조율팀",
                    "피클", "뮤즈", "키링", "헤르메스", "큐잉", "제미나이"}
            if ((w_short | w_want) - inter) & _ENT:
                continue  # 대상(팀·사람)이 다르면 같은 일이 아니다 (261216 오탐 수리)
            if len(inter) >= 2 and len(inter) / len(smaller) >= 0.6:
                return p
    return None


def _intake_reject(root, tid, title, reason, targets, source):
    """대기에 넣지 않고 제안함/근거없음_YYYYMMDD.md 에 남긴다(조용히 사라지지 않게)."""
    day = datetime.now().astimezone().strftime("%Y%m%d")
    box = root / "제안함"
    try:
        box.mkdir(parents=True, exist_ok=True)
        f = box / f"근거없음_{day}.md"
        stamp = datetime.now().astimezone().isoformat(timespec="seconds")
        head = "" if f.exists() else f"# 근거없음으로 돌려보낸 티켓 ({day})\n\n생성 입구 거름망(261214-25)이 근거·중복 검사에서 걸러낸 것들입니다.\n\n"
        with f.open("a", encoding="utf-8") as fp:
            fp.write(head + f"## [{tid}] {title}\n"
                            f"- 걸린 때: {stamp}\n"
                            f"- 출처: {source or 'queue_board add'}\n"
                            f"- 사유: {reason}\n"
                            + "".join(f"- 지목한 파일: `{t}`\n" for t in targets)
                            + "\n")
    except Exception as exc:
        say(f"[warn] 근거없음 기록 실패: {exc}")
    if not getattr(a_no_event, "v", False):
        try:
            post_event({"source": "queue_board", "to": "pickle",
                        "task": f"[거름망] {tid} 생성 거절: {title[:40]}",
                        "status": "notice",
                        "summary": f"근거·중복 검사에서 걸려 대기에 넣지 않았습니다 — {reason}"})
        except Exception:
            pass


class _NoEvent:
    v = False


a_no_event = _NoEvent()


def _intake_gate(root, tid, title, body, source, no_event):
    """통과면 (True, ''), 거절이면 (False, 사유)."""
    a_no_event.v = bool(no_event)
    targets = _intake_targets(title, body)
    if targets:
        missing = [t for t in targets if not _intake_file_exists(t)]
        if len(missing) == len(targets):
            return False, ("본문이 지목한 파일이 모두 없습니다: "
                           + ", ".join(missing[:5]))
    dup = _intake_dup_check(root, title)
    if dup is not None:
        return False, f"같은 제목의 티켓이 이미 있습니다: {dup.parent.name}/{dup.name}"
    # 261223-CORE-041: 35탄 동일 수정 대상(target_paths) 활성 티켓 중복 차단 (SINGLE_SOURCE_35_V1=0 롤백)
    if targets and str(os.environ.get("SINGLE_SOURCE_35_V1", "1")).strip().lower() not in ("0", "false", "no", "off"):
        try:
            from zr_modules import zr_hygiene as _zrh35
            _active: list[dict] = []
            _pools = []
            _d_wait = root / "대기"
            if _d_wait.exists():
                _pools.extend(p for p in _d_wait.glob("*.md") if p.is_file() and ".bak" not in p.name)
            _d_run = root / "진행중"
            if _d_run.exists():
                for _wdir in _d_run.iterdir():
                    if _wdir.is_dir():
                        _pools.extend(p for p in _wdir.glob("*.md") if p.is_file() and ".bak" not in p.name)
            for _ap in _pools:
                try:
                    _am, _ab = parse(_ap)
                    _atid = str(_am.get("id") or _ap.stem).strip()
                    _afiles = [x.strip() for x in str(_am.get("files") or "").split(",") if x.strip()]
                    if not _afiles:
                        _afiles = _intake_targets(str(_am.get("title") or ""), _ab)
                    if _afiles:
                        _active.append({"id": _atid, "status": "active", "target_paths": _afiles})
                except Exception:
                    continue
            _col = _zrh35.check_ticket_collision(tid, targets, _active)
            if not _col.get("allow", True) and _col.get("collisions"):
                _c0 = _col["collisions"][0]
                return False, (
                    f"동일 대상 수정 활성 티켓 중복 차단(SINGLE_SOURCE_35_V1): "
                    f"{_c0['conflicting_ticket']} ({', '.join(_c0['overlap_targets'][:3])})"
                )
        except Exception:
            pass
    return True, ""


def _adapt_ts(raw):
    try:
        dt = datetime.fromisoformat(str(raw).strip().strip('"'))
        return dt if dt.tzinfo else dt.replace(tzinfo=datetime.now().astimezone().tzinfo)
    except Exception:
        return None


def _adaptive_gate_log(source, gate, root=None):
    try:
        ADAPT_GATE_LOG.parent.mkdir(parents=True, exist_ok=True)
        row = {"ts": now_iso(), "source": source, "root": str(root or ""), **gate}
        with ADAPT_GATE_LOG.open("a", encoding="utf-8") as fp:
            fp.write(json.dumps(row, ensure_ascii=False) + "\n")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


_COMPLEXITY_SCRIPTS = os.path.expanduser("~/.hermes/scripts")


_COMPLEXITY_ADD_INTENT = re.compile(
    r"(타이머|크론|cron|루프|워커|규칙)[^\n]{0,25}(만들|추가|신설|등록|늘리|발행)")


_COMPLEXITY_STACK = re.compile(r"ExecStartPost|얹|합치|통합|기존\s*타이머에")


def _complexity_gate(title, body):
    """상한을 넘긴 상태에서 '새로 만드는' 티켓이면 거절 문구를, 아니면 None."""
    t = (title or "") + "\n" + (body or "")
    if _COMPLEXITY_STACK.search(t):
        return None
    if not _COMPLEXITY_ADD_INTENT.search(t):
        return None
    keys = set()
    if re.search(r"타이머|timer|systemd\s*유닛|크론|cron", t, re.I):
        keys.add("timers")
    if re.search(r"루프|반복\s*실행|워커|상시\s*실행", t):
        keys.add("loops")
    if re.search(r"규칙", t):
        keys.add("rule_lines")
    try:
        if _COMPLEXITY_SCRIPTS not in sys.path:
            sys.path.insert(0, _COMPLEXITY_SCRIPTS)
        import complexity_budget as _cb
        m = _cb.measure()
    except Exception:
        return None  # 측정 실패로 발행을 막지는 않는다
    bad = {k: v for k, v in _cb.over(m).items() if k in keys}
    if not bad:
        return None
    now = " · ".join(f"{_cb.LABEL[k]} 지금 {v}/상한 {cap}" for k, (v, cap) in bad.items())
    tips = " ".join(_cb.advise(bad))
    return (f"[거절] 복잡도 예산 초과 — {now}. 새로 만들지 말고, 기존 것에 얹는 방식"
            f"(ExecStartPost 등)으로 다시 발행하세요. {tips} (정말로 필요하면 --force)")


_HUMAN_SRC_HINTS = ("지시", "jiwoo", "jiu_approved", "승인", "approved", "지우님")


_AUTO_SRC_HINTS = ("auto", "자동", "제안함 자동 채택", "qa_miss", "qa-miss", "적응형",
                   "연쇄", "chain", "self_heal", "selfheal")


def _human_approved_issue(a):
    """사람이 직접 올린 긴급·사용자 승인 건인가 (흐름상한 예외)."""
    if bool(getattr(a, "approved", False)):
        return True
    src = str(getattr(a, "source", "") or "").strip().lower()
    return any(h in src for h in _HUMAN_SRC_HINTS)


def _auto_issue(a, title=""):
    """자동 감시·자동 연쇄·에이전트 자동 생성분인가 (긴급 예외 대상 아님)."""
    if _human_approved_issue(a):
        return False
    src = str(getattr(a, "source", "") or "").strip().lower()
    tid = str(getattr(a, "id", "") or "").strip().lower()
    ttl = str(title or getattr(a, "title", "") or "").strip().lower()
    if tid.startswith("auto") or ttl.startswith("auto") or ttl.startswith("[후속]"):
        return True
    if "auto_chain" in ttl or "auto_chain" in src:
        return True
    return any(h in src for h in _AUTO_SRC_HINTS)


def _is_chain_followup(a, title=""):
    """연쇄 후속 티켓인가 — 문이 닫혀 있으면 제안함이 아니라 보류로 보낸다."""
    ttl = str(title or getattr(a, "title", "") or "").strip()
    src = str(getattr(a, "source", "") or "").strip().lower()
    return ttl.startswith("[후속]") or "auto_chain" in ttl or "auto_chain" in src or "연쇄후속" in ttl


_DOD_PLACEHOLDER = ("없음", "미정", "tbd", "todo", "-", "?", "나중에", "추후")


def _dod_one_line(raw):
    """DoD 를 1줄로 정규화. 빈 값/자리표시자는 '' 반환."""
    s = " ".join(str(raw or "").split()).strip().strip('"').strip()
    s = s.replace('"', "'")[:200].strip()
    if len(s) < 4 or s.lower() in _DOD_PLACEHOLDER:
        return ""
    return s


def _dod_extract(content, title=""):
    """본문에서 합격/완료 기준·dod 줄을 뽑는다. 없으면 ''."""
    for line in str(content or "").splitlines():
        m = re.match(r"\s*[-*]?\s*(?:dod|합격\s*기준|완료\s*기준|완료기준)\s*[:：]\s*(.+)$", line, re.I)
        if m:
            got = _dod_one_line(m.group(1))
            if got:
                return got
    return ""


def _dod_derive(title, verify_cmd):
    """누락 시 자동 부착할 기본 DoD 1줄(verify_cmd 기반)."""
    vc = " ".join(str(verify_cmd or "").split())
    if len(vc) > 60:
        vc = vc[:60].rstrip() + "…"
    if vc and vc != "true":
        return _dod_one_line(f"검사 명령({vc}) 통과 + 증거(파일/화면) 기록")
    return _dod_one_line("완료 기록 다섯 줄(원인/과정/결과/검증/교훈) + 증거 기록")


def _verify_baseline_patterns(*raws):
    pats = []
    for raw in raws:
        for part in re.split(r"[;\n|]+", str(raw or "")):
            p = part.strip().strip('"').strip()
            if len(p) >= 3 and p not in pats:
                pats.append(p)
    return pats


def _verify_baseline_classify(out, patterns):
    """verify 출력의 실패 줄을 (아는 실패, 새 실패 후보)로 나눈다."""
    lines = [ln.strip() for ln in str(out or "").splitlines() if ln.strip()]
    fail = [ln for ln in lines if re.search(
        r"fail|error|실패|오류|assert|traceback|✗|×|exception", ln, re.I)]
    if not fail:
        fail = lines
    known = [ln for ln in fail if any(p in ln for p in patterns)]
    new = [ln for ln in fail if ln not in known]
    return known, new


_DUP_LANE_RANK = {"대기": 0, "보류": 1, "진행중": 2, "완료": 3}


def _dup_ts_of(raw, path=None):
    """created 문자열 → (타임스탬프 초, 'created'|'mtime'|''). 못 읽으면 파일 mtime."""
    s = str(raw or "").strip().strip('"')
    if s:
        try:
            dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.astimezone()
            return dt.timestamp(), "created"
        except ValueError:
            for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
                try:
                    return datetime.strptime(s, fmt).astimezone().timestamp(), "created"
                except ValueError:
                    continue
    if path is not None:
        try:
            return path.stat().st_mtime, "mtime"
        except OSError:
            pass
    return None, ""


def _dup_lane_files(root):
    """대기·보류·진행중·완료 네 자리의 티켓 파일. 보류 안 '_' 로 시작하는 보관함은 뺀다."""
    root = Path(root)
    out = []
    for lane in ("대기", "보류", "진행중", "완료"):
        d = root / lane
        if not d.exists():
            continue
        if lane == "진행중":
            for who in sorted(d.iterdir()):
                if who.is_dir():
                    out += [(lane, p) for p in sorted(who.glob("*.md")) if p.is_file()]
            continue
        for p in d.rglob("*.md"):
            if not p.is_file() or ".bak" in p.name or p.name.startswith("."):
                continue
            if any(part.startswith("_") for part in p.relative_to(d).parts[:-1]):
                continue
            out.append((lane, p))
    return out


def _dup_groups_from_db(root):
    """261220-907: 중복 id 그룹을 queue.db(단일 조회 정본)에서 만든다.
    폴더 3494파일 파싱(실측 1.23초) 대신 DB 행으로 그룹만 잡고, 중복 그룹 파일만 파싱한다.
    DB 없음/행 없음/중복 파일이 실물에 없으면 None(폴더 스캔 폴백)."""
    try:
        import queue_db as _qdb
        rows = list(_qdb.db_rows().values())
    except Exception:
        return None
    if not rows:
        return None
    lanes = ("대기", "보류", "진행중", "완료")
    by_id = {}
    for r in rows:
        lane = str(r.get("folder") or "")
        rel = str(r.get("filename") or "")
        tid = str(r.get("id") or "").strip().strip('"')
        if lane not in lanes or not tid or not rel.endswith(".md") or ".bak" in rel:
            continue
        parts = rel.split("/")
        if any(x.startswith("_") for x in parts[1:-1]):
            continue
        by_id.setdefault(tid, []).append((lane, rel))
    groups = {}
    for tid, items in by_id.items():
        if len({x[0] for x in items}) < 2:
            continue
        for lane, rel in items:
            fp = Path(root) / rel
            if not fp.is_file():
                return None  # DB가 실물과 어긋남 -> 폴더 스캔으로 정확히
            try:
                meta, _body = parse(fp)
            except Exception:
                continue
            groups.setdefault(tid, []).append((lane, rel, meta, fp))
    return groups


def _dup_id_warnings(root):
    """다른 자리(대기/보류/진행중/완료)에 같은 id 가 함께 있으면 경고 한 건씩 돌려준다.
    정본 후보: resume_after 가 비어 있지 않은 쪽 우선, 같으면 created(없으면 파일 mtime) 가 더 오래된 쪽.
    같은 자리 안 중복은 이 검사 대상이 아니다."""
    root = Path(root)
    groups = _dup_groups_from_db(root)
    if groups is not None:
        return _dup_warnings_from_groups(groups)
    groups = {}
    for lane, p in _dup_lane_files(root):
        try:
            meta, _body = parse(p)
        except Exception:
            continue
        tid = str(meta.get("id") or "").strip().strip('"')
        if not tid:
            continue
        try:
            rel = p.relative_to(root).as_posix()
        except ValueError:
            rel = "%s/%s" % (lane, p.name)
        groups.setdefault(tid, []).append((lane, rel, meta, p))
    return _dup_warnings_from_groups(groups)


def _dup_warnings_from_groups(groups):
    out = []
    for tid in sorted(groups):
        rows = groups[tid]
        if len({r[0] for r in rows}) < 2:
            continue
        scored = []
        for lane, rel, meta, p in rows:
            ra = str(meta.get("resume_after") or "").strip()
            ts, ts_src = _dup_ts_of(meta.get("created"), p)
            scored.append({"lane": lane, "rel": rel, "has_ra": bool(ra),
                           "ts": ts, "ts_src": ts_src,
                           "created": str(meta.get("created") or "").strip()})
        scored.sort(key=lambda r: (0 if r["has_ra"] else 1,
                                   r["ts"] if r["ts"] is not None else float("inf"),
                                   _DUP_LANE_RANK.get(r["lane"], 9), r["rel"]))
        canon, others = scored[0], scored[1:]
        any_ra = any(r["has_ra"] for r in scored)
        if canon["has_ra"] and not any(r["has_ra"] for r in others):
            reason = "resume_after 있음"
        elif canon["ts"] is not None:
            when = canon["created"][:16].replace("T", " ")
            src_word = "created" if (canon["ts_src"] == "created" and when) else "파일 mtime"
            other_ts = [r["ts"] for r in others if r["ts"] is not None]
            tie = any(abs(t - canon["ts"]) < 1e-6 for t in other_ts)
            if tie:
                reason = "%s 같음(%s) → %s 우선" % (src_word, when or "-", canon["lane"])
            else:
                reason = ("%s 더 오래됨(%s)" % (src_word, when)) if when else ("%s 더 오래됨" % src_word)
            if any_ra:
                reason += " · 둘 다 resume_after 있음"
        else:
            reason = "정본 판단 자료 없음"
        locs = [r["rel"] for r in scored]
        summary = ("⚠ 중복 id [%s] 자리 %d곳: %s → 정본 후보: %s (%s)" % (
            tid, len({r["lane"] for r in scored}), " · ".join(locs), canon["rel"], reason))
        out.append({"id": tid, "locations": locs, "canonical": canon["rel"],
                    "canonical_reason": reason, "summary": summary})
    return out


ROUTER_PY = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/스킬/skill_router.py"


def _print_skill_router(ticket_text):
    """261215-115: 집은 티켓 제목·본문으로 공용 스킬 라우터를 돌려 읽을 스킬을 보여준다.

    261217-129: 라우터가 1~3개로 상한을 강제하므로 고른 스킬 수를 함께 보여 준다.
    """
    try:
        if not os.path.exists(ROUTER_PY):
            return
        _r = subprocess.run([sys.executable, ROUTER_PY, "--json", (ticket_text or "")[:800]],
                            capture_output=True, text=True, timeout=15)
        _j = json.loads(_r.stdout or "")
        _sk = _j.get("skills") or []
        if _sk:
            print("🧭 [공용 스킬] 이 일에 먼저 읽을 스킬 %d개(상한 3):" % int(_j.get("count") or len(_sk)))
            for _s in _sk[:3]:
                print("  - %s\t%s" % (_s.get("name", ""), _s.get("path", "")))
            if _j.get("note"):
                print("  " + str(_j["note"]).lstrip("# "))
    except Exception:
        try:  # 옛 라우터(--json 없음) 호환: 탭 줄만 세어 보여 준다
            _r = subprocess.run([sys.executable, ROUTER_PY, (ticket_text or "")[:800]],
                                capture_output=True, text=True, timeout=15)
            _names = [l for l in (_r.stdout or "").splitlines() if "\t" in l]
            if _names:
                print("🧭 [공용 스킬] 이 일에 먼저 읽을 스킬 %d개(상한 3):" % len(_names[:3]))
                for _l in _names[:3]:
                    print("  - " + _l)
        except Exception:
            pass


def _record_skill_routing(ticket_text, ticket_id, who):
    """261217-129: 티켓을 잡을 때 라우터가 고른 스킬 수를 원장에 한 줄 남긴다.

    원장: ~/.hermes/runtime/state/skill_routing_ledger.jsonl (SKILL_ROUTING_LEDGER 로 바꿀 수 있다)
    집계: python3 <공유/스킬>/skill_router.py --stats
    기록이 실패해도 선점은 막지 않는다(예외를 삼킨다).
    """
    try:
        if not os.path.exists(ROUTER_PY):
            return
        _r = subprocess.run([sys.executable, ROUTER_PY, "--json", (ticket_text or "")[:800]],
                            capture_output=True, text=True, timeout=15)
        _j = json.loads(_r.stdout or "")
        _line = {"ts": now_iso(), "ticket_id": str(ticket_id or ""), "agent": str(who or ""),
                 "count": int(_j.get("count") or 0),
                 "skills": [s.get("name") for s in (_j.get("skills") or [])],
                 "capped": bool(_j.get("capped"))}
        _p = os.environ.get("SKILL_ROUTING_LEDGER") or os.path.expanduser(
            "~/.hermes/runtime/state/skill_routing_ledger.jsonl")
        _d = os.path.dirname(_p)
        if _d and not os.path.isdir(_d):
            os.makedirs(_d, exist_ok=True)
        with open(_p, "a", encoding="utf-8") as _f:
            _f.write(json.dumps(_line, ensure_ascii=False) + "\n")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def _print_precheck(path):
    """티켓을 잡은 직후 사전검사 결과를 보여 준다(막지 않음).

    claim 시점엔 완료 기록이 없는 게 당연하므로, 완료 기록 누락은 '경고'가
    아니라 'done 때 적어야 할 것' 안내로 보여 준다. 그 밖의 실제 함정
    (files 빈칸·본문 경로 없음·verify_cmd 인라인)만 경고로 띄운다.
    """
    if not path:
        return
    try:
        import sys as _sys
        if os.path.dirname(os.path.abspath(__file__)) not in _sys.path:
            _sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
        import ticket_precheck as _tp
        _warns, _oks = _tp.check_one(path)
    except Exception:
        return
    # 완료 기록 관련 경고는 안내로 분리
    _done_hint = [w for w in _warns if "완료 기록" in w]
    _real = [w for w in _warns if "완료 기록" not in w]
    if _real:
        print("⚠️ [사전검사] 완료 전에 확인하세요(막지 않음):")
        for _w in _real:
            print("   ! " + _w)
    if _done_hint:
        try:
            import ticket_precheck as _tp2
            _meta, _body, _full = _tp2.parse(path)
            import completion_five as _cf
            _need = ["결과", "확인 방법", "증거 자리", "다시 쓸 것"]
            if str((_meta or {}).get("size") or "").strip() == "큼":
                _need += ["원인", "과정"]
            print("📝 [완료 안내] done 때 진행 기록에 이 줄을 적어야 통과해요: " + " · ".join(_need))
        except Exception:
            print("📝 [완료 안내] done 때 결과·확인 방법·증거 자리·다시 쓸 것 네 줄을 진행 기록에 적어야 통과해요.")


def _print_claim_context(ticket_text, path=None):
    try:
        from zr_modules import zr_queue as _zrq
        if _zrq.relay_memo_enabled():
            _rm_meta = {}
            if path is not None:
                try:
                    _rm_meta, _ = parse(path)
                except Exception:
                    _rm_meta = {}
            _rm = _zrq.extract_latest_relay_memo(ticket_text, meta=_rm_meta, max_lines=3)
            if _rm.get("lines"):
                print(f"[팀 릴레이 메모 · {_rm.get('header') or '최신'}]")
                for _rln in _rm["lines"]:
                    print(f"  {_rln}")
    except Exception:
        pass
    _print_precheck(path)
    # 261216-91: 지시·티켓이 들어오면 색인에서 관련 과거기록 5건을 먼저 붙인다 (0.2초)
    try:
        import subprocess as _sp91, os as _os91
        _dr = _os91.path.join(_os91.path.dirname(_os91.path.abspath(__file__)), "directive_recall.py")
        if _os91.path.exists(_dr):
            _t91 = _sp91.run(["python3", _dr, "--no-log", (ticket_text or "")[:600]],
                             capture_output=True, text=True, timeout=6)
            _o91 = (_t91.stdout or "").strip()
            if _o91:
                print(_o91)
    except Exception:
        pass
    # 261218-32: 선점·재개 시 조사지도(qlog)에서 같은 주제의 이미 조사한 기록을 먼저 붙인다.
    # "매번 처음부터 찾지 않는다"(2026-12-17 지우님 지시)를 claim 단계에서 자동으로 지킨다.
    # qlog 는 점수를 안 주므로 제목 낱말이 2개 이상 겹치는 기록만 보여 준다(엉뚱한 인용 방지).
    try:
        import subprocess as _spq, os as _osq, json as _jq, re as _req
        _qlog = _osq.path.join(_osq.path.dirname(_osq.path.abspath(__file__)), "qlog.py")
        _qtitle = (ticket_text or "").strip().splitlines()
        _qtitle = _qtitle[0][:80] if _qtitle else ""
        _stop = {"티켓", "auto", "그리고", "하기", "정리", "확인", "작업", "강제화", "시", "의", "를", "을", "와", "과",
                 "자동", "적재", "시작", "종료", "에이전트", "전", "후", "등", "및", "위한", "대한", "관련", "개선",
                 "제안", "교훈", "조사지도", "queue", "board", "py", "md", "html", "앱", "버그", "오류", "수정"}
        _toks = {t for t in _req.findall(r"[가-힣]{2,}|[A-Za-z][A-Za-z0-9_-]{2,}", _qtitle.lower()) if t not in _stop}
        if _osq.path.exists(_qlog) and len(_toks) >= 2:
            _rq = _spq.run([sys.executable, _qlog, "find", _qtitle, "--limit", "8"],
                           capture_output=True, text=True, timeout=8)
            if '"hits"' in (_rq.stdout or ""):
                _hq = (_jq.loads(_rq.stdout) or {}).get("hits") or []
                _good = []
                for _h in _hq:
                    _ev = str(_h.get("evidence") or "").strip()
                    if not _ev:
                        continue
                    _txt = (str(_h.get("question") or "") + " " + str(_h.get("answer") or "")[:400]).lower()
                    _hit = {t for t in _toks if t in _txt}
                    if len(_hit) >= 2:
                        _good.append((len(_hit), _h))
                _good.sort(key=lambda x: -x[0])
                if _good:
                    print("🗺️ 조사지도에 이미 조사한 기록 — 다시 조사하지 말고 인용:")
                    for _n, _h in _good[:3]:
                        _qa = str(_h.get("question") or "")[:70]
                        _ev = str(_h.get("evidence") or "").split("/")[-1][:55]
                        print(f"  · {_qa} ({_ev})")
    except Exception:
        pass
    print("먼저 조회 (브리지 exec 경유): python3 ~/.hermes/scripts/meili_search.py \"<낱말>\" · python3 ~/.hermes/scripts/qlog.py find \"<티켓 제목 낱말>\" · fd <번호> 백로그_큐/증거/ (탐색은 find/grep 대신 fd/rg 사용) — 이미 실측된 항목은 다시 조사하지 않습니다.")
    print("조사 끝나면 남기기 (막지 않는 안내): python3 ~/.hermes/scripts/qlog.py add --q \"<질문>\" --a \"<결론>\" --ev \"<증거>\" --agent <이름>")
    try:
        import research_db as _rdb
        _con = _rdb.connect()
        _cites = _rdb.lookup_for_text(_con, "claim", ticket_text or "",
                                      ticket_id=(path.stem if path else None))
        _con.close()
        if _cites:
            print("🔎 조사기록 저장소에 이미 확인된 대상 — 다시 조사하지 말고 인용:")
            for c in _cites[:2]:
                _cl = str(c.get('claim') or '')
                if len(_cl) > 140:
                    _cl = _cl[:140] + '…'
                print(f"  · {c['key']} — {_cl} ({c['ts']} · 티켓 {c['ticket_id']})")
    except Exception:
        pass
    _print_skill_router(ticket_text)
    # 261215-87: 성공 레시피 자동 주입 + 지적 수정 뒤 회귀 체크 1줄 (compound_loop.py)
    try:
        import compound_loop as _compound_87
        _compound_87.print_claim_injection(ticket_text, path, print)
    except Exception:
        pass
    import re, urllib.request
    dash = Path("/home/fred9303/.hermes/services/runtime/dashboard")
    cands = sorted(set(re.findall(r"[A-Za-z0-9_/-]+\.(?:py|js|html)", ticket_text)))
    print("⚡ [1초 원샷 가이드]")
    for rel in cands[:2]:
        hits = list(dash.rglob(Path(rel).name))
        if hits:
            fp = hits[0]
            try:
                lines = fp.read_text(encoding="utf-8", errors="ignore").splitlines()
                print(f"  - 파일: {fp} ({len(lines)}줄)")
                # 261216-54: 대형파일 줄번호 지도 (통째로 읽지 않고 자리를 바로 찾게)
                if len(lines) > 900:
                    _marks = []
                    for _i, _l in enumerate(lines, 1):
                        _s = _l.strip()
                        if not _s:
                            continue
                        if (re.match(r"^(def |class |async def |function |export (default )?(function|class|const|let)|const \w+\s*=)", _s)
                                or re.match(r"^#{1,3} ", _s)
                                or re.match(r"^(//\s*===|/\*\s*===|<!--\s*===)", _s)):
                            _marks.append(f"L{_i} {_s[:44]}")
                        if len(_marks) >= 12:
                            break
                    if _marks:
                        print(f"    ↳ 줄번호 지도({len(lines)}줄 · 앞 12곳): " + " | ".join(_marks))
            except Exception:
                pass
    try:
        err_log = Path("/home/fred9303/.hermes/logs/dashboard_err.log")
        if err_log.exists():
            tail = [l for l in err_log.read_text(errors="ignore").splitlines() if "Error" in l or "Traceback" in l][-2:]
            for t in tail:
                print(f"  - 최근에러: {t[:100]}")
    except Exception:
        pass


def _dependency_done(dep, root):
    """선행 티켓이 완료/취소됐는지. 번호 전체 일치 또는 파일명 포함으로 본다."""
    dep = str(dep or "").strip().strip('"')
    if not dep:
        return True
    dep_u = dep.upper()
    for sub in ("완료", "취소"):
        d = Path(root) / sub
        if not d.exists():
            continue
        for p in d.rglob("*.md"):
            if ".bak" in p.name:
                continue
            if dep_u in p.name.upper():
                return True
            try:
                m, _ = parse(p)
            except Exception:
                continue
            if str(m.get("id") or "").strip().upper() == dep_u:
                return True
    return False


_WORKER_BLOCKED_STATUS = {"human", "quota", "resting", "offline", "blocked",
                        "error", "limit_waiting", "near_limit"}


def _agent_state_set(who, state, ticket=None, note="", pid=None):
    """261217-9903: 일꾼 상태 한 줄을 agent_state.json 에 남긴다(토큰 0원)."""
    try:
        import sys as _sys_a
        _hd = os.path.dirname(os.path.abspath(__file__))
        if _hd not in _sys_a.path:
            _sys_a.path.insert(0, _hd)
        import agent_state as _as_a
        _as_a.set_state(who, state, ticket=ticket, note=note, pid=pid)
    except Exception:
        pass


def _worker_status(who):
    """일꾼 상태 JSON(있으면). 없으면 None."""
    w = (who or "").strip().lower()
    if not w:
        return None
    p = Path(os.path.expanduser("~/.hermes/worker_status")) / f"{w}.json"
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def _worker_available(who):
    """(가능?, 사유). 특정 담당이 다른 일을 하고 있거나 인간·휴식·쿼터면 불가."""
    w = (who or "").strip().lower()
    if not w or w == "any":
        return True, "공용 담당"
    team = _team_members(w)
    if team:
        states = []
        for m in team:
            d = _worker_status(m)
            if d:
                states.append(str(d.get("status") or "").lower())
        if not states:
            return True, "팀 구성 확인 불가(가용 간주)"
        if any(s in ("idle", "quiet", "") for s in states):
            return True, "팀 구성원 여유"
        if all(s in _WORKER_BLOCKED_STATUS for s in states):
            return False, "팀 전원 사용 불가"
        return True, "팀 일부 여유"
    d = _worker_status(w)
    if d is None:
        return True, "상태 파일 없음(가용 간주)"
    st = str(d.get("status") or "").lower()
    if st in _WORKER_BLOCKED_STATUS:
        return False, f"담당 사용 불가({st})"
    if st in ("working", "busy"):
        return False, f"담당 다른 일 중({st})"
    return True, f"담당 가능({st or 'idle'})"


def _return_lock_reason(meta, who=""):
    """AA025 반납잠금 판정 한 곳. claim 과 list 가 같은 함수를 쓴다.

    반납 3회 이상 + owner any/빈값 → 담당 지정 전 선점 불가(RETURN_LOOP_LOCK).
    gemini_auto 계열은 반납 1회 이상 티켓 재선점 금지(AUTO_RETURN_BLOCK).
    빈 문자열이면 잠금 없음.
    """
    try:
        rc = int((meta or {}).get("return_count") or 0)
    except Exception:
        rc = 0
    own = str((meta or {}).get("owner") or "any").strip().lower()
    w = str(who or "").strip().lower()
    if rc >= 2:
        _ret_dt = _q_ts((meta or {}).get("returned_at") or (meta or {}).get("last_returned_at"))
        if _ret_dt is not None:
            _now_dt = datetime.now(_ret_dt.tzinfo) if _ret_dt.tzinfo else datetime.now()
            _elapsed = (_now_dt - _ret_dt).total_seconds()
            if 0 <= _elapsed < 900:
                _rem = int(900 - _elapsed)
                return f"RETURN_COOLDOWN_15M: 반납 {rc}회 티켓은 15분 재선점 쿨다운 중입니다 ({_rem}초 남음)"
    if rc >= 3 and own in ("", "any"):
        return f"RETURN_LOOP_LOCK: 반납 {rc}회 티켓은 담당자 지정(owner) 전에는 선점할 수 없습니다"
    if w in ("gemini_auto", "gemini_auto_2", "gemini_auto1", "gemini_auto2") and rc >= 1 and own != w:
        return f"AUTO_RETURN_BLOCK:{w}: 반납 {rc}회 티켓은 AUTO 재선점 금지입니다"
    return ""


def _claim_gate_block(meta, root, body=None, who=None):
    """가져가기 전 하드 게이트: 준비 미달/게이트/보류/결정 대기/의도 멈춤. 빈 문자열이면 가능."""
    ready = str(meta.get("ready") or "").strip().lower()
    if ready in ("false", "0", "no", "n"):
        return ("준비 미달(ready=false) — 고치는 법: 차단 사유(gate/blocked/hold/resume_after)를 "
                "풀고 ready를 true로 바꾼 뒤 다시 선점하세요")
    # AA051: 목록 잡기가능과 실제 claim 판정을 하나로 맞춘다.
    # claimed_by 잔류·waiting_for 미완료·담당 지정은 목록에서도 잡기가능으로 보이지 않는다.
    _cb = str(meta.get("claimed_by") or "").strip()
    if _cb and _cb.lower() != str(who or "").strip().lower():
        return f"이미 선점됨(claimed_by: {_cb})"
    try:
        if waiting_unmet(meta, root):
            return f"선행 대기(waiting_for: {str(meta.get('waiting_for') or '').strip()})"
    except Exception:
        pass
    _own = _designated_owner(meta)
    if _own:
        if who is None:
            return f"담당 지정(owner: {_own})"
        if not _owner_allowed(meta, who):
            return f"OWNER_MISMATCH:{meta.get('id') or ''}:{_own}:{who}: 지정된 담당자({_own})만 선점할 수 있습니다(owner=any만 누구나 가능)."
    # 261218-10148: 부모 총괄 티켓은 선점 입구에서 차단한다.
    _tid_u = str(meta.get("id") or "").strip().upper()
    _title_s = str(meta.get("title") or "")
    _tags_s = str(meta.get("tags") or "")
    _kind_s = str(meta.get("kind") or "").strip().lower()
    _body_s = body or ""
    if (_kind_s in ("parent", "coordinator", "총괄", "부모")
            or ("-PJ" in _tid_u and ("총괄" in _title_s or "총괄" in _tags_s))
            or ("총괄 티켓은 선점하지 않" in _body_s)
            or ("부모 총괄 티켓은 선점하지 않" in _body_s)):
        return "부모 총괄 티켓(선점 금지)"
    if str(meta.get("no_reclaim") or "").strip().lower() in ("1", "true", "yes", "y"):
        return "재선점 잠금(no_reclaim)"
    for key, label in (("gate_reason", "게이트 미해제"), ("blocked_reason", "파일 잠금/차단"),
                      ("hold_reason", "보류"), ("hq_hold", "보류(hq_hold)")):
        _v = str(meta.get(key) or "").strip()
        if not _v:
            continue
        # 261218 교착 수리: 만들 때 적힌 '부하 비정상' gate_reason 은 그 시점 스냅샷.
        # 부하는 지금 따로 재므로 옛 스냅샷이 영영 선점을 막지 않게 무시한다(queue_gate_helpers 와 같은 규칙).
        if key == "gate_reason" and _v.startswith("부하 비정상"):
            continue
        # 261219-976: 승인 완료 표시(approved*)는 차단 사유가 아니다.
        # queue_gate_helpers._status_based_approval 과 같은 규칙으로 맞춘다.
        if key == "gate_reason" and _v.lower().startswith("approved"):
            continue
        # 261219-111: '파일 잠금 중: X' 가 지금은 거짓이면(아무도 X 안 잡음) 막지 않는다.
        if key == "gate_reason" and _v.startswith("파일 잠금 중"):
            try:
                import queue_gate_helpers as _qgh
                if _qgh.file_gate_is_stale(_v, root):
                    continue
            except Exception:
                pass
        # 261219-127: blocked_reason '동일 파일 충돌: X — …' 가 지금은 거짓이면 무시한다.
        if key == "blocked_reason" and _v.startswith("동일 파일 충돌"):
            try:
                import queue_gate_helpers as _qgh
                if _qgh.conflict_block_is_stale(_v, root):
                    continue
            except Exception:
                pass
        return f"{label}: {_v[:120]}"
    if str(meta.get("decision_owner") or "").strip():
        return f"결정 대기(decision_owner: {meta.get('decision_owner')})"
    if str(meta.get("blocked_by") or "").strip():
        return f"차단됨(blocked_by): {meta.get('blocked_by')}"
    # 261217-142: 사람 답을 기다리는 티켓(wait_human)은 다른 사람이 가져가지 않는다.
    if str(meta.get("wait_human") or "").strip().lower() in ("1", "true", "yes", "y"):
        return "사람 답 대기(wait_human)"
    # 261217-142: 대기 폴더에 잘못 들어와도 머리에 status: 보류/취소 면 가져가지 않는다.
    _st = str(meta.get("status") or "").strip()
    if _st in ("보류", "취소"):
        return f"보류 표시(status: {_st})"
    # 261217-142: resume_after 가 아직 안 지난 티켓은 선점하지 않는다(감독관 _prep_gate_block 과 같은 규칙).
    try:
        _until = resume_blocked_until(meta)
    except Exception:
        _until = None
    if _until is not None:
        return (f"재개일 전(resume_after: {str(meta.get('resume_after') or '').strip()}) — "
                "고치는 법: 재개일이 지난 뒤 선점하거나 총괄팀이 resume_after를 당기세요")
    # 261218 피클1->피클2: 동일 파일(target_file) 진행중 충돌 차단
    # 261218-개선3: files:·target:·target_file:(본문 포함) 모두, 경로 정규화·basename·
    #   music.html 모듈 락(_clash_files) 기준으로 판정하고, 막힘·사람답 대기·stale·죽은 일꾼은
    #   잠금에서 뺀다. core_lock.py 가 열어 둔 파일도 잠긴 것으로 본다.
    _mine_files = _ticket_files(meta, body)
    # 2026-12-21 갈래B: files 메타가 없으면 잠금이 비어 동시 수정이 난다.
    # 검수·선작업·readonly 가 아니면 메타를 채우기 전에는 선점하지 않는다.
    if not _mine_files and not _is_readonly(meta) \
            and str(meta.get("stage") or "").strip() not in ("검수", "선작업") \
            and not is_prework_meta(meta):
        return ("FILES_META_MISSING: files:/target_file: 메타 없음 — "
                "고치는 법: 티켓 머리말에 files: <대상파일> (예: files: queue_board.py)를 적고 다시 선점하세요")
    if _mine_files:
        # 261218-RC01 P0-1: 대기 1건마다 진행중 폴더를 glob+read 하던 것(58회·실측 22.8초)을
        #   한 번 만든 지도(_active_target_map, 파일 지문이 바뀌면 다시)로 바꾼다.
        for _dp_name, _dtfs in _active_target_map(root):
            _hit = _clash_files(_mine_files, _dtfs)
            if _hit:
                return (f"동일 파일 충돌 차단({_hit[0]} · 진행중: {_dp_name}) — "
                        "고치는 법: 진행중 티켓이 끝난 뒤 선점하세요(같은 파일 동시 수정 금지)")
        _cl_hit = _clash_files(_mine_files, _core_lock_open_files())
        if _cl_hit:
            return (f"동일 파일 충돌 차단({_cl_hit[0]} · 파일 잠금 열림) — "
                    "고치는 법: 편집 중인 파일이 다시 잠긴 뒤 선점하세요")
    # 261218 피클1->피클2: 미완료 선행 티켓(depends_on) 차단
    # 2026-12-21 갈래B: JSON 나열 포함 복수 선행을 전부 검사한다.
    _deps = [d for d in _dep_ids(meta.get("depends_on"))
             if d.upper() != str(meta.get("id") or "").upper()]
    if _deps:
        _done_upper = {str(x).upper() for x in _done_ids(root)}
        _unmet = [d for d in _deps if d.upper() not in _done_upper]
        if _unmet:
            return (f"선행 티켓 미완료({', '.join(_unmet)} · depends_on: {meta.get('depends_on')}) — "
                    "고치는 법: 선행 티켓 완료 뒤 선점하거나 depends_on 번호 오기입을 고치세요")
    return ""


def _approve_queue(root, dry_run=False, limit=0):
    """대기 티켓을 상태 기반 승인으로 정리한다(2026-12-16 병목 개선).

    다섯 조건을 모두 만족하는 티켓만 ready=true/approved_at 기록. 결정 대기·
    준비 미달·파일 잠금·부하 비정상은 건드리지 않고 사유를 남긴다.
    """
    root = Path(root)
    try:
        gate = _adaptive_gate(root, "approval")
    except Exception as exc:
        gate = {"open": False, "reason": f"적응형 문 확인 실패: {exc}"}
    out = {"at": now_iso(), "root": str(root), "gate": gate,
           "dry_run": bool(dry_run), "scanned": 0, "approved": [], "blocked": [],
           "already": 0}
    if not gate.get("open"):
        out["msg"] = f"부하 비정상 — 승인하지 않았습니다: {gate.get('reason', '사유 미기록')}"
        return out
    for p in pending_files(root):
        if limit and out["scanned"] >= limit:
            break
        try:
            meta, body = parse(p)
        except Exception:
            continue
        out["scanned"] += 1
        approved_at = str(meta.get("approved_at") or "").strip()
        if approved_at:
            try:
                _at = datetime.fromisoformat(approved_at.replace("Z", "+00:00"))
                if _at.tzinfo is None:
                    _at = _at.astimezone()
                if (time.time() - _at.timestamp()) < 10 * 60:
                    out["already"] += 1
                    continue
            except Exception:
                pass
        ok, reason = _status_based_approval(meta, root, gate=gate)
        tid = meta.get("id") or p.stem
        if not ok:
            out["blocked"].append({"id": tid, "file": p.name, "reason": reason})
            continue
        rec = {"id": tid, "file": p.name, "reason": reason}
        if dry_run:
            out["approved"].append(rec)
            continue
        updates = {"ready": "true", "approved_at": now_iso()}
        # 승인 판정을 통과했다는 것은 게이트 사유가 없다는 뜻이지만, 옛 표기를 정리한다.
        if str(meta.get("gate_reason") or "").strip():
            updates["gate_reason"] = ""
        if str(meta.get("blocked_reason") or "").strip():
            updates["blocked_reason"] = ""
        try:
            write_fm(p, meta, body, updates)
            append_log(p, f"queue_board: 상태 기반 승인 — {reason}")
            post_event({"source": "queue_board", "to": meta.get("owner") or "any",
                        "task": f"[{tid}] 상태 기반 승인", "status": "approved",
                        "summary": f"준비 완료·파일 잠금 없음·담당 가능·결정 대기 아님·부하 정상으로 승인했습니다. ({reason})"})
            out["approved"].append(rec)
        except Exception as exc:
            out["blocked"].append({"id": tid, "file": p.name, "reason": f"승인 기록 실패: {exc}"})
    out["approved_count"] = len(out["approved"])
    out["blocked_count"] = len(out["blocked"])
    out["msg"] = (f"승인 {out['approved_count']}건 · 보류/차단 {out['blocked_count']}건"
                  if not dry_run else f"실행 예정 승인 {out['approved_count']}건 · 차단 {out['blocked_count']}건")
    return out


def _run_done_smoke_gate():
    import subprocess, urllib.request
    dash = Path("/home/fred9303/.hermes/services/runtime/dashboard")
    for js in list(dash.glob("*.js"))[:6]:
        r = subprocess.run(["node", "--check", str(js)], capture_output=True, text=True, timeout=5)
        if r.returncode != 0:
            return False, f"JS 문법 오류({js.name}): {r.stderr.strip()[:100]}"
    for ep in ("/", "/collab", "/music-app"):
        try:
            code = urllib.request.urlopen(f"http://127.0.0.1:8082{ep}", timeout=4).status
            if code >= 500:
                return False, f"HTTP {code} 오류({ep})"
        except Exception as e:
            return False, f"8082 접속 실패({ep}): {e}"
    return True, "OK"


def _hermes_allowed_ticket(meta, body=""):
    """헤르메스는 명시된 선작업만 맡는다. 코드·화면·검수·완료 판단은 맡기지 않는다."""
    title = str((meta or {}).get("title") or "")
    if _hermes_prework_marked(meta):
        bad = ("수정", "고치", "구현", "검수", "감사", "삭제", "완료 판단", "버튼", "화면")
        return not any(x in title for x in bad)
    return False


STALE_HUMAN_MIN = 30   # 261219-S02: 이보다 낡은 human 꼬리표는 '추정'으로 본다


def _human_tag_is_stale(who, ws_updated):
    """261219-S02: 상태 파일의 human 꼬리표가 낡았고 지우님 실제 지시가 없으면 True.

    생존확인 핑 무응답이 남긴 human 은 지우님 지시가 아니다(제안 485·542).
    실제 지시는 state/worker_directives.json 의 kind=human 으로 구분한다.
    """
    try:
        import worker_verdict as _wv
        # 저장된 지시만 본다. directive_for() 는 상태 파일의 human 을 그대로 지시로
        # 되돌려 주므로(옛 기록 호환) 쓰면 지금 판정하려는 꼬리표를 스스로 증거로 삼는다.
        _d = (_wv.load_directives() or {}).get(who) or {}
        if str(_d.get("kind") or "") == "human":
            _rst = _wv.parse_ts(_d.get("reset_at"))
            if _rst is None or _rst > _wv.now():
                return False   # 아직 살아 있는 지우님 지시 -> 막는다
    except Exception:
        return False           # 지시를 못 읽으면 안전하게 막는 쪽
    try:
        import worker_verdict as _wv
        _at = _wv.parse_ts(ws_updated)
        if _at is None:
            return False
        return (_wv.now() - _at).total_seconds() / 60.0 >= STALE_HUMAN_MIN
    except Exception:
        return False


def _worker_claim_block(who):
    """261218-10148: 쿼터 소진·휴먼 담당자 선점 입구 차단 (마지막 활동 + 충전 시간 판정)."""
    w = _norm_who(who)
    if not w:
        return ""
    hermes_home = Path(os.environ.get("HERMES_HOME") or "/home/fred9303/.hermes")
    ws_path = hermes_home / "worker_status" / f"{w}.json"
    ws_status = ""
    ws_reset = ""
    ws_updated = ""
    try:
        if ws_path.exists():
            _d = json.loads(ws_path.read_text(encoding="utf-8"))
            ws_status = str(_d.get("status") or "").strip().lower()
            ws_reset = str(_d.get("reset_at") or "").strip()
            ws_updated = str(_d.get("updated_at") or "").strip()
    except Exception:
        pass
    try:
        import worker_verdict as _wv
        _v = _wv.judge(w)
        _v_state = str(_v.get("state") or "")
        _v_why = str((_v.get("basis") or {}).get("why") or "")
        if _v_state == "human":
            return f"HUMAN_BLOCKED:{w}: {_v_why or '휴먼·쿼터 대기 중'}"
        # 261219-919: 판정기가 '일하는 중/빈손(배정 가능)'이라 했는데 상태 파일의 human 글자만
        # 보고 막던 불일치. 판정기의 최신 활동 우선이 상태 파일보다 위다 → 판정을 따른다.
        # 261219-S02: 판정기가 human 이 아니라고 했으면(resting·suspect_* 포함) 상태 파일
        # 글자만 보고 막지 않는다. 낡은 human 꼬리표가 그 이름을 영구 차단하던 자리.
        if _v_state:
            return ""
    except Exception:
        _v_state = ""
    if ws_status in ("human", "quota", "limit_waiting", "near_limit", "offline", "blocked", "error"):
        _reset_passed = False
        if ws_reset:
            try:
                _rt = datetime.fromisoformat(ws_reset.replace("Z", "+00:00"))
                if _rt.tzinfo is None:
                    _rt = _rt.astimezone()
                _reset_passed = time.time() >= _rt.timestamp()
            except Exception:
                pass
        if not _reset_passed and _v_state != "working":
            # 261219-S02: 판정기를 못 쓸 때(예외)만 상태 파일 글자를 믿는다. 이때도 지우님
            # 실제 지시가 없고 꼬리표가 30분 넘게 낡았으면 '추정'으로 보고 막지 않는다.
            if _human_tag_is_stale(w, ws_updated):
                return ""
            return f"QUOTA_HUMAN_BLOCKED:{w}: 상태={ws_status}" + (f" (충전={ws_reset})" if ws_reset else "")
    return ""


def _booster_live_count(root, base):
    """261220: 키링 가족(본체+사이드) 진행중 살아있는 티켓 수(blocked/wait_human/3시간 무손댐 제외)."""
    try:
        import booster_control as _bc
        names = _bc.slot_folders(base)
    except Exception:
        names = [base]
    n = 0
    for nm in names:
        d = Path(root) / "진행중" / nm
        if not d.is_dir():
            continue
        try:
            for t in d.glob("*.md"):
                if ".bak" in t.name or t.name.startswith("."):
                    continue
                try:
                    tm, _ = parse(t)
                    if str(tm.get("blocked_reason") or "").strip():
                        continue
                    if str(tm.get("wait_human") or "").strip() in ("1", "true", "yes"):
                        continue
                    if (time.time() - t.stat().st_mtime) > 3 * 3600:
                        continue
                except Exception:
                    pass
                n += 1
        except Exception:
            continue
    return n


def _booster_slot_block(who, root):
    """261220: 키링 가족 병렬 슬롯 문지기.
    부스터 OFF·load_gate 차단이면 사이드 이름 선점 금지(1인 1티켓 복귀).
    ON이면 1인 상한(최대 3) 안에서만 사이드 이름 허용."""
    w = _norm_who(who)
    if not w:
        return ""
    try:
        import booster_control as _bc
    except Exception:
        return ""
    base = _bc.family(w)
    if not base:
        return ""
    side = _bc.slot_index(w)
    lim = int(_bc.effective_slot_limit(base))
    if lim <= 1:
        if side > 0:
            return f"BOOSTER_OFF:{w}: 병렬 슬롯은 부스터 ON이고 부하게이트를 통과할 때만 열립니다. 본체 이름({base})으로 1건만 잡으세요."
        if _booster_live_count(root, base) >= 1:
            return f"SLOT_LIMIT:{w}: 부스터 OFF(또는 load_gate 차단)라 {base} 가족은 진행중 1건까지만 허용합니다."
        return ""
    if side > lim - 1:
        return f"SLOT_LIMIT:{w}: 지금 부스터 상한은 1인 {lim}슬롯(본체 1+사이드 {lim-1})입니다. 사이드 {side}는 열 수 없습니다."
    n = _booster_live_count(root, base)
    if n >= lim:
        return f"SLOT_LIMIT:{w}: {base} 가족 진행중 {n}건이 부스터 상한 {lim}건에 닿았습니다."
    return ""


def _is_done_protected(meta, max_sec=600):
    """PROP-636: done_started_at이 max_sec(10분) 이내면 선점·회수 보호."""
    v = str((meta or {}).get("done_started_at") or "").strip()
    if not v:
        return False
    try:
        ts = float(v)
    except Exception:
        return False
    return (time.time() - ts) < max_sec


def _set_done_started(p, clear=False):
    if not p or not Path(p).is_file():
        return
    s = Path(p).read_text(encoding="utf-8", errors="replace")
    if not s.startswith("---"):
        return
    parts = s.split("---", 2)
    if len(parts) < 3:
        return
    lines = [ln for ln in parts[1].splitlines() if not ln.startswith("done_started_at:")]
    if not clear:
        lines.append(f'done_started_at: "{int(time.time())}"')
    Path(p).write_text("---" + "\n".join(lines) + "\n---" + parts[2], encoding="utf-8")


def _active_copy_of(root, tid):
    """진행중/<누군가>/ 에 같은 id 티켓이 있으면 그 경로를 돌려준다. 261219-041."""
    tid = str(tid or "").strip().upper()
    if not tid:
        return None
    base = Path(root) / "진행중"
    if not base.exists():
        return None
    for who in base.iterdir():
        if not who.is_dir():
            continue
        for f in who.glob("*.md"):
            if ".bak" in f.name or f.name.startswith("."):
                continue
            try:
                m, _ = parse(f)
            except Exception:
                continue
            if str((m or {}).get("id") or "").strip().upper() == tid:
                return f
    return None


def _quarantine_dup_copy(root, p, tid, why):
    """대기 사본을 보류_중복정리/ 로 옮기고 한 줄 남긴다(지우지 않는다). 261219-041."""
    try:
        dst_dir = Path(root) / "보류_중복정리"
        dst_dir.mkdir(parents=True, exist_ok=True)
        try:
            s = p.read_text(encoding="utf-8", errors="replace")
            lines = s.rsplit("\n", 1)
            note = f"\n\n## 사본 정리 ({now_iso()})\n- {why}: 대기 사본을 보류_중복정리 로 옮김(진행중/에 같은 번호가 있음).\n"
            p.write_text(s + note, encoding="utf-8")
        except Exception:
            pass
        dst = dst_dir / p.name
        if dst.exists():
            dst = dst_dir / (p.stem + ".dup_" + time.strftime("%H%M%S") + p.suffix)
        _transition_move(p, dst)  # 보류_중복정리는 추적 밖 → 옛 거울 행 제거
        return dst
    except Exception:
        return None


def _cmd_claim_locked(a):
    if getattr(a, "id", None):
        _cp636, _cm636 = find_ticket(a.root, a.id)
        if _cp636 and _is_done_protected(_cm636):
            say(f"[선점 보류 · PROP-636] {a.id}은(는) 완료 처리 진행 중(done_started_at 10분 보호)입니다.")
            return 2
    # 261222-108: 퇴역 이름은 teams.json retired + team_bus.RETIRED_EXTRA 에서 읽는다(하드코딩 폐기).
    _raw_who = str(getattr(a, "who", "") or "").strip().lower()
    _retired = set()
    try:
        import json as _j108
        _d108 = _j108.load(open(os.path.expanduser("~/.hermes/registry/teams.json"), encoding="utf-8"))
        _retired |= {str(x).strip().lower() for x in (_d108.get("retired") or [])}
        _retired |= {str(x).strip().lower() for x in (_d108.get("retired_display_names") or {})}
    except Exception:
        _retired |= {"gemini", "gemini_2", "gemini_3", "gemini_4", "gemini_5", "hermes_3", "hermes_4"}
    try:
        import team_bus as _tb108
        _retired |= {str(x).strip().lower() for x in getattr(_tb108, "RETIRED_EXTRA", set())}
    except Exception:
        pass
    if _raw_who and _raw_who in _retired and os.environ.get("QUEUE_ROLLBACK_108", "") != "1":
        say(f"RETIRED_WORKER:{_raw_who}: 퇴역한 에이전트 이름은 티켓을 가져갈 수 없습니다.")
        return
    root = Path(a.root)
    reap_stale(root)
    try:
        _prune_stale_reservations()   # 261218-개선2: 24시간 넘은 파일 예약 정리
    except Exception:
        pass
    p, meta = find_ticket(root, a.id)
    _, body = parse(p) if p else (None, "")
    if not p:
        # AA051/AA044: 보류·제안함·취소·완료에 있으면 위치를 밝혀 거부한다(없는 티켓과 구분).
        _found_loc = ""
        for _sub in ("보류", "제안함", "취소", "완료"):
            _d = root / _sub
            if not _d.exists():
                continue
            for _f in _d.rglob("*.md"):
                if str(a.id).upper() not in _f.name.upper():
                    continue
                try:
                    _m, _ = parse(_f)
                except Exception:
                    continue
                if str((_m or {}).get("id") or "").upper() == str(a.id).upper() or _f.name.upper().startswith(str(a.id).upper() + "_"):
                    _found_loc = _sub
                    break
            if _found_loc:
                break
        if _found_loc:
            say(f"ALREADY_CLAIMED:{a.id}: 현재 '{_found_loc}' 폴더에 있음 — 대기/보조 폴더 티켓만 선점 가능합니다.")
        else:
            say(f"ALREADY_CLAIMED:{a.id}: 티켓을 찾을 수 없습니다(대기/진행중/보류/완료 어디에도 없음).")
        return
    if p.parent.name not in ("대기", PREWORK_LANE):
        _loc = f"{p.parent.parent.name}/{p.parent.name}" if p.parent.parent.name == "진행중" else p.parent.name
        _st = (meta or {}).get("status") or "?"
        _cb = (meta or {}).get("claimed_by") or ""
        say(f"ALREADY_CLAIMED:{a.id}: 현재 '{_loc}' 폴더에 있음(status={_st}, claimed_by={_cb or '없음'}) — 대기/보조 폴더 티켓만 선점 가능합니다.")
        return
    # 261217-136 (제안 136): 머리말 id 가 사라진 손상 티켓은 선점을 막는다.
    if not str((meta or {}).get("id") or "").strip():
        say(f"CORRUPT_NO_ID:{a.id}: 티켓 머리말에 id 가 없습니다 — 복구 전에는 선점할 수 없습니다.")
        return
    # 261219-935 (합쳐진 261219-Q81) — 대기 사본에 claimed_by 가 남아 있으면 다시 선점하지 않는다.
    #   261219-477 실사례: keyring_3 가 07:00 선점·07:14 수정 완료한 티켓을 hermes_21 이
    #   07:10 대기 사본으로 다시 선점했다.
    _prev_cb = str((meta or {}).get("claimed_by") or "").strip()
    if _prev_cb and _prev_cb.lower() != _norm_who(getattr(a, "who", "") or ""):
        # 261219-041: 같은 번호가 진행중/ 에 있으면 이 대기 파일은 사본이다. 지우지 말고 보류_중복정리 로 옮긴다.
        try:
            _tid_dup = str((meta or {}).get("id") or a.id or "").strip()
            _act = _active_copy_of(root, _tid_dup)
            if _act is not None and Path(p).parent.name == "대기":
                _qd = _quarantine_dup_copy(root, Path(p), _tid_dup,
                                           f"진행중/{_act.parent.name}/ 에 같은 번호가 있음")
                if _qd is not None:
                    say(f"DUP_COPY_MOVED:{a.id}: 대기 사본을 보류_중복정리 로 옮겼습니다(진행중/{_act.parent.name}/ 에 이미 있음).")
                    return
        except Exception:
            pass
        say(f"ALREADY_CLAIMED:{a.id}: 이미 {_prev_cb} 이(가) 쥔 티켓입니다(claimed_by) — 대기 사본이어도 다시 선점하지 않습니다.")
        return
    # [261217-134] 닫힌 번호·중복 번호 재선점 차단 (2026-12-17 pickle_2)
    _dup = _closed_dup_reason(root, p, meta)
    if _dup:
        # 261219-041: DUP_ID(같은 번호·제목 사본) + 진행중에 원본이 있으면 대기 사본을 보류_중복정리 로 옮긴다.
        if _dup.startswith("DUP_ID:") and Path(p).parent.name == "대기":
            try:
                _act_d = _active_copy_of(root, str((meta or {}).get("id") or a.id or "").strip())
                if _act_d is not None:
                    _qd_d = _quarantine_dup_copy(root, Path(p), str((meta or {}).get("id") or a.id or ""),
                                                 f"진행중/{_act_d.parent.name}/ 에 같은 번호가 있음")
                    if _qd_d is not None:
                        say(f"DUP_COPY_MOVED:{a.id}: 대기 사본을 보류_중복정리 로 옮겼습니다(진행중/{_act_d.parent.name}/ 에 이미 있음).")
                        return
            except Exception:
                pass
        say(_dup)
        if not str(meta.get("closed_dup_alerted") or "").strip():
            try:
                append_log(p, f"{getattr(a, 'who', '?')}: 선점 거부({_dup.split(':')[0]}) — {_dup[:200]}")
                _m2, _b2 = parse(p)
                write_fm(p, _m2, _b2, {"closed_dup_alerted": now_iso()})
            except Exception:
                pass
            if not getattr(a, "no_event", False):
                try:
                    post_event({"source": _norm_who(getattr(a, "who", "")) or "queue_board",
                                "to": "pickle",
                                "task": f"[{meta.get('id') or a.id}] 닫힌·중복 번호라 선점 차단: {p.stem}",
                                "status": "notice",
                                "summary": _dup[:500]})
                except Exception:
                    pass
        return
    # 261221 muse_4: 같은 제목 티켓이 다른 번호로 진행중이면 중복 시작 차단
    #   (제미나이 레인 같은 작업 반복 시작 실사례). 제목 정규화 비교.
    try:
        _my_tk = re.sub(r"[^0-9a-z가-힣]+", "", str((meta or {}).get("title") or "").lower())
        _my_id = str((meta or {}).get("id") or a.id or "").strip().upper()
        if _my_tk:
            for _tid2, _tk2 in _active_title_keys(root):
                if _tk2 == _my_tk and _tid2 != _my_id:
                    say(f"DUP_TITLE_ACTIVE:{a.id}: 같은 제목 티켓 {_tid2} 가 이미 진행중입니다 — 중복 시작을 막습니다. 그 티켓이 끝난 뒤에 가져가세요.")
                    return
    except Exception:
        pass
    # 20261221 갈래D: 선점 부하 게이트 임계값을 레인상한 off 구간(>10)과 통일.
    # 옛 >12는 레인상한(>10)에 가려 발동 불가였고, 예외 시 통과(fail-open)였다.
    try:
        import load_thresholds as _lt
        _load1, _lerr = _lt.load1()
        if _load1 is None:
            if meta_prio(meta) > 1:
                _lt.log_event("claim", "load_read_fail_block", None, _lerr)
                say(f"LOAD_GATE:{a.id}: 부하를 읽지 못해 일반 선점을 막습니다(fail-open 금지). (prio 0/1 긴급은 통과)")
                return
        elif _load1 > _lt.CLAIM_MAX and meta_prio(meta) > 1:
            _lt.log_event("claim", "block", round(_load1, 2), f"id={a.id}")
            say(f"LOAD_GATE:{a.id}: 부하 {_load1:.1f} 로 높아 일반 선점을 막습니다 — 진행 중 작업이 끝나 부하가 내려간 뒤 가져가세요. (prio 0/1 긴급은 통과)")
            return
    except ImportError as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    # 261221-49: 레인 상한 게이트 — 부하 6~10 은 절반, >10 은 긴급(prio 0/1)만 (lane_cap.py)
    try:
        import lane_cap as _lc49
        _l49 = float(open("/proc/loadavg").read().split()[0])
        if not _lc49.allows(meta_prio(meta), load1=_l49):
            say(f"LANE_CAP:{a.id}: 부하 {_l49:.1f} (레인 상한 0개 구간) — 일반 티켓 선점을 막습니다. 부하가 10 아래로 내려가면 다시 열립니다. (prio 0/1 긴급은 통과)")
            return
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    # AA025 AUTO 실패 반납 고리 차단: 반납 3회 이상+owner any는 담당 지정 전 선점 금지,
    # AUTO는 반납 1회 이상 티켓 재선점 금지(쿨다운 포함). 잠금 해제는 owner 지정으로만.
    _rl_aa025 = _return_lock_reason(meta, getattr(a, "who", "") or "")
    if _rl_aa025:
        if _rl_aa025.startswith("RETURN_LOOP_LOCK"):
            say(f"RETURN_LOOP_LOCK:{a.id}: 반납 {meta.get('return_count')}회 티켓은 담당자 지정(owner) 전에는 선점할 수 없습니다. 총괄팀이 담당을 정해 주세요.")
        else:
            say(f"{_rl_aa025.replace('AUTO_RETURN_BLOCK:', 'AUTO_RETURN_BLOCK:' + str(a.id) + ':', 1)}. 상위 담당자가 맡아 주세요.")
        return
    _gb = _claim_gate_block(meta, root, body, who=_norm_who(getattr(a, "who", "")) or _raw_who)
    if _gb:
        if _gb.startswith("OWNER_MISMATCH:"):
            say(_gb)
        else:
            say(f"[대기] {a.id} 선점 차단 — {_gb}")
        return
    _claim_who = _norm_who(getattr(a, "who", ""))
    _wb = _worker_claim_block(_claim_who or _raw_who)
    if _wb:
        say(f"{_wb}: 휴먼·쿼터 소진 상태라 티켓을 가져갈 수 없습니다.")
        return
    _bsb = _booster_slot_block(_claim_who or _raw_who, Path(a.root))
    if _bsb:
        say(_bsb)
        return
    if not _owner_allowed(meta, _claim_who or _raw_who, path=p):
        _own_req = str(meta.get("owner") or "").strip()
        say(f"OWNER_MISMATCH:{a.id}:{_own_req}:{_claim_who or _raw_who}: 지정된 담당자({_own_req})만 선점할 수 있습니다(owner=any만 누구나 가능).")
        return
    if _is_hermes_lane(_claim_who) and not _hermes_allowed_ticket(meta, body):
        say(f"HERMES_PREWORK_ONLY:{a.id}: 헤르메스는 명시된 선작업만 맡습니다. 코드·화면·검수·완료 판단은 맡기지 않습니다.")
        return
    if _quick_reject_banned(meta, _claim_who):
        say(f"QUICK_REJECT_COOLDOWN:{a.id}:{_claim_who}: 1분 안 완료가 거절된 티켓은 거절된 사람이 60분 동안 다시 가져갈 수 없습니다. 다른 사람이 가져가거나 60분 뒤에 다시 시도하세요. 검사 실패로 되돌아온 재시도는 이 제한에 걸리지 않습니다.")
        return
    if _needs_strong_blocked(meta, _claim_who):
        say(f"NEEDS_STRONG:{a.id}:{_claim_who}: 두 번 이상 빨리 끝내려다 거절된 티켓은 강한 담당자가 맡아야 합니다.")
        return
    if _claim_who and (_claim_who != "pickle"):
        _mine = list((root / "진행중" / _claim_who).glob("*.md"))
        # 2026-12-14: 쥔 티켓이 막혀 있으면 새 일을 못 받게 하지 않는다.
        # (막힌 티켓은 세지 않는다 — 그래야 일이 끊기지 않는다)
        _live = []
        for _t in _mine:
            try:
                _tm, _ = parse(_t)
                if str(_tm.get("blocked_reason") or "").strip():
                    continue                      # 막힌 티켓은 세지 않음
                if str(_tm.get("wait_human") or "").strip() in ("1", "true", "yes"):
                    continue
                if (time.time() - _t.stat().st_mtime) > 3 * 3600:
                    continue                      # 3시간 넘게 손 안 댄 것도 세지 않음
                _live.append(_t)
            except Exception:
                _live.append(_t)
        if _live:
            # 261217-137(제안 217): 같은 이름 워커가 둘 이상이면 남이 잡은 티켓이 내 한도로
            # 세어져 회차가 통째로 빈손이 된다. 최소 조치로 '누가 언제 잡았는지'를 함께 찍는다.
            def _claim_probe(_t):
                try:
                    _tm, _ = parse(_t)
                    _cb = str(_tm.get("claimed_by") or _tm.get("owner") or "").strip() or "?"
                    _ca = str(_tm.get("claimed_at") or _tm.get("assigned_at") or "").strip()
                    _age = int((time.time() - _t.stat().st_mtime) / 60)
                    return "%s[%s%s·%d분 전 손댐]" % (
                        _t.name[:30], _cb,
                        ("·" + _ca[:16]) if _ca else "·시각없음", _age)
                except Exception:
                    return _t.name[:30]
            say(f"ONE_TICKET_LIMIT:{a.who}: 이미 진행 중인 티켓이 있어 새 티켓을 잡을 수 없습니다.")
            say("  (막힌 티켓은 세지 않습니다. 지금 쥔 것: %s)" % ", ".join(_claim_probe(t) for t in _live[:3]))
            say(f"  같은 이름 워커가 둘 이상이면 남이 잡은 티켓이 내 한도로 세어질 수 있습니다. "
                f"위 목록의 잡은 사람·시각을 보고 내가 잡은 것인지 확인한 뒤, 아니면 "
                f"`--who {a.who}_2` 처럼 이름을 달리 쓰세요.")
            return
        if _mine:
            say(f"  · 쥐고 있던 티켓 {len(_mine)}건이 막혀 있어 새 일을 받습니다(막지 않음)")
    _print_relevant_lessons(p.name, body)
    _print_claim_context(body, p)
    print("[필수 0토큰 도구] locate_code.py -> safe_edit.py -> quick_test.py -> verify_check.py (skills/zero-token-toolbox)")
    if _is_hermes_lane(meta.get("owner")) and is_fake_banned(_norm_who(getattr(a, "who", ""))):
        say(f"FAKE_BANNED 경고:{a.who}: 가짜 완료 {fake_strikes(a.who)}회 — 경고 후 진행(막지 않음)")
    if is_fake_banned(_norm_who(getattr(a, "who", ""))) and _gate_is_code_ticket(meta, body, (meta.get("lane") or "")):
        say(f"FAKE_BANNED 경고:{a.who}: 가짜 완료 {fake_strikes(a.who)}회 — 경고 후 진행(막지 않음)")
    if _norm_who(getattr(a, "who", "")) and (meta.get("fake_handover_from") or "").strip().lower() == _norm_who(a.who):
        say(f"FAKE_BANNED 경고:{a.who}: 자기 가짜 완료로 넘긴 티켓 — 경고 후 진행(막지 않음)")
    if _norm_who(getattr(a, "who", "")) and _norm_who(meta.get("rework_from")) == _norm_who(a.who):
        say(f"REWORK_FROM_SELF 경고:{a.who}: 가짜로 끝낸 티켓 — 경고 후 진행(막지 않음)")
    _sim = similar_fake_reason(getattr(a, "who", ""), meta, p)
    if _sim:
        # 2026-12-14 지우님: "조건때문에 일이 비정상적으로 시작하지 못하게 해줘"
        say(f"FAKE_SIMILAR 경고:{a.who}: {_sim} — 경고 후 진행(막지 않음)")
    if waiting_unmet(meta, root):
        # 2026-12-14: 기다리던 티켓이 이미 완료됐으면 풀어 준다(영구 대기 금지).
        _wf = str(meta.get("waiting_for") or "").strip().strip('"')
        _wf_done = False
        try:
            if _wf:
                _wf_done = any((root / "완료").rglob("*%s*" % _wf)) or \
                           any((root / "취소").rglob("*%s*" % _wf))
        except Exception:
            pass
        if _wf_done:
            say(f"WAITING_FOR 자동 해제:{meta.get('id') or a.id} (선행 {_wf} 완료) — 진행합니다")
        else:
            say(f"WAITING_FOR:{meta.get('id') or a.id}:{meta.get('waiting_for')}")
            say(f"[대기] {meta.get('id') or a.id} 는 {meta.get('waiting_for')} 결정을 기다리는 티켓입니다. "
                f"그 티켓이 완료되면 자동으로 풀립니다.")
            return
    until = resume_blocked_until(meta)
    if until is not None:
        # 2026-12-14: 다시 볼 날짜가 지났거나, 선행 티켓이 이미 끝났으면 기다리지 않는다.
        _past = until.timestamp() < time.time()
        _dep_done = False
        try:
            _dep = str(meta.get("depends_on") or "").strip().strip('"')
            if _dep:
                _dep_done = any((root / "완료").rglob("*%s*" % _dep))
        except Exception:
            pass
        if _past or _dep_done:
            say(f"RESUME_AFTER 자동 해제:{meta.get('id') or a.id} "
                f"({'날짜 지남' if _past else '선행 티켓 완료'}) — 진행합니다")
        else:
            say(f"RESUME_AFTER:{meta.get('id') or a.id}:{until.strftime(RESUME_FMT)}")
            say(f"[대기] {meta.get('id') or a.id} 티켓은 {until.strftime(RESUME_FMT)} 뒤에 다시 시작하는 티켓입니다. 그때까지 가져갈 수 없습니다.")
            return
    my_files = _ticket_files(meta, body)
    if my_files:
        for active in (root / "진행중").rglob("*.md"):
            am, abody = parse(active)
            # 2026-12-14: 막힌 티켓은 파일 잠금도 잡지 않는다.
            # (막혀 있는 일이 파일을 쥐고 있으면 아무도 그 파일로 일을 못 한다)
            # 261218-개선3: 막힘·사람답 대기·3시간 무진행·죽은 일꾼은 잠금을 행사하지 않는다.
            if _active_lock_exempt(am, active, active.parent.name):
                continue
            busy = set(_ticket_files(am, abody))
            if not busy:
                continue
            overlap = _clash_files(my_files, busy)   # 261217-9908: 모듈 단위 락
            if overlap:
                who_has = am.get("claimed_by") or active.parent.name
                say(f"FILE_LOCKED:{overlap[0]}:by:{who_has}")
                say(f"[대기] {', '.join(overlap)} 파일을 {who_has} 님이 이미 고치고 있어요. "
                    f"겹치면 서로 덮어써서 사고가 나니, 그 파일이 끝난 뒤에 잡으세요.")
                return
        # 261218-개선3: core_lock.py 로 열어 둔 파일도 잠긴 것으로 본다(못 읽으면 빈 집합).
        _cl_overlap = _clash_files(my_files, _core_lock_open_files())
        if _cl_overlap:
            say(f"FILE_LOCKED:{_cl_overlap[0]}:by:core_lock")
            say(f"[대기] {', '.join(_cl_overlap)} 파일이 지금 잠금 해제되어 편집 중입니다(core_lock). "
                f"다시 잠긴 뒤에 잡으세요.")
            return
    # [261216-230] state_reservation: 상태 기반 승인 및 파일별 FIFO 예약 연동
    try:
        import state_reservation as _sr
        _sr_files = [x.strip() for x in str(meta.get("files") or "").split(",") if x.strip()]
        _sr_app = _sr.check_approval(
            ready=True,
            file_unlocked=True,
            assignable=True,
            not_waiting_decision=not bool(str(meta.get("waiting_for") or "").strip()),
            load_normal=True,
        )
        if _sr_app.get("approved"):
            for _sf in _sr_files:
                _sr.reserve_file(_sf, _claim_who or a.who, str(meta.get("id") or a.id))
    except Exception:
        pass
    dst = root / "진행중" / a.who / p.name
    dst.parent.mkdir(parents=True, exist_ok=True)
    meta = {k: v for k, v in meta.items() if k not in ("resume_after", "quick_reject_by", "quick_reject_at")}  # 다른 사람이 가져가면 거절 기록은 지운다
    # [261217-175 중복 선점 수정] 호스트가 달라도 막히는 원자적 선점.
    # 기존: 잠금이 로컬 flock(board.lock, /tmp/qb_claim.lock)뿐이라 다른 호스트/VM
    #   실행끼리 서로 안 막혔고, write_fm(p) 가 이미 이동된 대기 파일을 되살려
    #   (tmp 후 os.replace) 전원 rename 에 성공해 중복 CLAIMED 가 났다(실측 20명 중 11명).
    # 수정: (1) 공유 큐 루트에 티켓별 O_CREAT|O_EXCL 마커로 한 명만 통과시키고,
    #       (2) rename 을 먼저 해 원본을 가져간 사람만 성공하게 하며,
    #       (3) 메타는 이동 뒤 dst 에 쓴다(사라진 원본을 되살리지 않음).
    _tid_key = re.sub(r"[^A-Za-z0-9_.-]+", "_", str(meta.get("id") or a.id))
    _lock_dir = root / ".claim_locks"
    _marker = _lock_dir / (_tid_key + ".lock")
    _token = "%s:%s:%s" % (a.who, os.getpid(), time.time_ns())
    # [261217-DB12] Redis 분산 선점 잠금(lock:claim:{tid}) 강제 (Redis 불가 시 기존 파일 마커 폴백)
    _redis_claim_locked = False
    try:
        import redis_lock_cache as _rlc
        if _rlc.ping():
            if not _rlc.acquire_lock(f"claim:{_tid_key}", _token, ttl=60):
                say(f"ALREADY_CLAIMED:{a.id}")
                return
            _redis_claim_locked = True
    except Exception:
        pass
    _got_marker = False
    for _attempt in range(2):
        try:
            _lock_dir.mkdir(parents=True, exist_ok=True)
            _fd = os.open(_marker, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            with os.fdopen(_fd, "w", encoding="utf-8") as _mf:
                _mf.write(_token + "\n")
            _got_marker = True
            break
        except FileExistsError:
            try:
                _age = time.time() - _marker.stat().st_mtime
            except OSError:
                _age = 0
            if _age > 120:  # 죽은 실행이 남긴 마커만 치우고 한 번 재시도
                try:
                    _marker.unlink()
                except OSError:
                    pass
                continue
            break
        except OSError:
            break  # 마커를 못 만들면 rename 원자성만으로 진행
    if not _got_marker and _marker.exists():
        if _redis_claim_locked:
            try:
                import redis_lock_cache as _rlc
                _rlc.release_lock(f"claim:{_tid_key}", _token)
            except Exception:
                pass
        say(f"ALREADY_CLAIMED:{a.id}")
        return
    try:
        if dst.exists():
            say(f"ALREADY_CLAIMED:{a.id}")
            return
        os.rename(p, dst)  # 원본이 이미 이동됐으면 FileNotFoundError -> ALREADY
    except FileNotFoundError:
        say(f"ALREADY_CLAIMED:{a.id}")
        return
    finally:
        if _got_marker:
            try:
                if _marker.read_text(encoding="utf-8").strip() == _token:
                    _marker.unlink()
            except OSError:
                pass
        if _redis_claim_locked:
            try:
                import redis_lock_cache as _rlc
                _rlc.release_lock(f"claim:{_tid_key}", _token)
            except Exception:
                pass
    try:
        write_fm(dst, meta, body, {"status": "진행중", "claimed_by": a.who, "claimed_at": now_iso(),
                                   "lease_until": _lease_until_iso(meta, body), "reclaim_asked_at": "",
                                   "ready": "true"})
    except Exception:
        try:
            if not p.exists():
                os.rename(dst, p)  # 메타 쓰기 실패 시 대기로 되돌린다
                _mirror_after_move(p)  # 261219-270 롤백도 거울 복원
        except OSError:
            pass
        raise
    try:
        _fix_target_files(dst, meta, body)   # 261218-개선2: target_file 실재 확인·보정
    except Exception:
        pass
    say(f"CLAIMED:{meta.get('id') or a.id}:{a.who}")
    _record_skill_routing(body, meta.get("id") or a.id, a.who)
    _agent_state_set(a.who, "working", ticket=str(meta.get('id') or a.id),
                     note="선점 " + str(meta.get('title') or p.stem)[:120], pid=os.getpid())
    append_log(dst, f"{a.who}: 대기 → 진행중 가져감")
    _claim_start_record(dst, a.who, meta.get("id") or a.id, how="claim")
    _status_event("가져감", "running", a.who, meta, p.stem, body=body,
                  next_steps=getattr(a, "next", ""), no_event=a.no_event)
    _store_sync(meta.get("id") or a.id, "진행중", a.who, "claim", meta.get("title") or p.stem)
    suggest_similar_lessons(meta.get("title") or p.stem, body)


DOC_JOURNAL = Path(os.path.expanduser("~/.hermes/scripts/queue_doc_journal.py"))


LESSON_HOOK = Path(os.path.expanduser("~/.hermes/scripts/ticket_lesson_hook.py"))


def record_completion_doc(root):
    """완료된 티켓의 한 줄 요약을 받을곳 '완료기록' 문서에 남긴다.

    이 기록이 실패해도 티켓 완료 자체는 그대로 둔다(기록은 곁다리다).
    """
    try:
        if not DOC_JOURNAL.exists():
            return
        subprocess.run([sys.executable, str(DOC_JOURNAL), "--root", str(root), "--quiet"],
                       timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=False)
    except Exception as exc:
        print(f"[warn] 완료 기록 자동화 실패: {exc}", file=sys.stderr)


def suggest_similar_lessons(title, body="", limit=3):
    """비슷한 과거 배움/규칙이 있으면 자동으로 알려준다 (261212-262)."""
    try:
        hermes_dir = os.path.expanduser("~/.hermes")
        if hermes_dir not in sys.path:
            sys.path.insert(0, hermes_dir)
        from learning.retriever import search_lessons
        query = f"{title} {body[:200]}".strip()
        if not query:
            return
        hits = search_lessons(query, limit=limit)
        if not hits:
            return
        say(f"[과거 배움 알림] 비슷한 티켓에서 배운 규칙 {len(hits)}건:")
        for h in hits:
            say(f"  - ({h.get('category', '일반')}, 신뢰도 {h.get('confidence', 0)}) {h.get('lesson', '')[:120]}")
    except Exception:
        pass


def record_fake_completion_lesson(path, reason):
    """가짜 완료가 잡히면 ticket_lesson_hook.py 를 통해 교훈을 쌓고 반복 시 규칙으로 승격한다 (261212-264)."""
    try:
        if not LESSON_HOOK.exists():
            return
        env = dict(os.environ)
        env.setdefault("HERMES_HOME", os.path.expanduser("~/.hermes"))
        subprocess.run(
            [sys.executable, str(LESSON_HOOK), "--ticket", str(path), "--summary", str(reason)[:500]],
            timeout=30, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False, env=env,
        )
    except Exception:
        pass


def record_ticket_lesson(path, summary):
    """티켓이 끝나면 "뭘 배웠어요?"를 묻는다 (261212-257).

    learning 부품이 없거나 실패해도 티켓 완료는 그대로 둔다(곁다리).
    """
    try:
        if not LESSON_HOOK.exists():
            return
        subprocess.run([sys.executable, str(LESSON_HOOK), "--ticket", str(path),
                        "--summary", summary or ""],
                       timeout=60, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                       check=False)
    except Exception as exc:
        print(f"[warn] 티켓 교훈 훅 실패: {exc}", file=sys.stderr)


def record_ticket_concept(path, meta, who, summary, files=None):
    """해결한 티켓을 지식 그래프 개념(concepts/)에 추가한다 (261212-258)."""
    try:
        concepts_dir = Path("/home/fred9303/.hermes/knowledge/concepts")
        if not concepts_dir.exists():
            return
        tid = str(meta.get("id") or path.stem).strip()
        safe_tid = "".join(c if c.isalnum() or c in "-_" else "_" for c in tid)
        concept_id = f"CON-ticket-{safe_tid}"
        title = str(meta.get("title") or path.stem).strip()
        concept = {
            "concept_id": concept_id,
            "name": title,
            "normalized_name": title.lower(),
            "type": "ticket_resolution",
            "domain": "hermes_ops",
            "category": str(meta.get("owner") or who or "").strip(),
            "definition": (summary or title)[:1000],
            "aliases": [tid],
            "tags": {
                "auto": [x for x in [who, "ticket_done"] if x],
                "manual": [],
                "final": [x for x in [who, "ticket_done"] if x],
            },
            "evidence": [
                {
                    "source_document": f"TICKET-{tid}",
                    "source_type": "ticket",
                    "ticket_path": str(path),
                    "files": files or [],
                }
            ],
            "created_at": now_iso(),
        }
        out_path = concepts_dir / f"{concept_id}.json"
        out_path.write_text(json.dumps(concept, ensure_ascii=False, indent=2), encoding="utf-8")
    except Exception as exc:
        print(f"[warn] 지식 그래프 개념 기록 실패: {exc}", file=sys.stderr)


def _elapsed_since_claim(meta):
    """선점(claimed_at) 뒤 몇 초 지났는지. 없으면 None."""
    raw = (meta.get("claimed_at") or meta.get("created") or "").strip()
    if not raw:
        return None
    try:
        from datetime import datetime as _dt
        claimed = _dt.fromisoformat(raw)
        now = _dt.now().astimezone()
        if claimed.tzinfo is None:
            claimed = claimed.astimezone()
        return (now - claimed).total_seconds()
    except Exception:
        return None


def _quick_evidence_ok(meta, body, summary, files):
    """빠르게 끝냈어도 증거가 있으면 거절하지 않는다.
    실제 파일이 있고, 요약이나 본문에 확인한 자리와 건수가 함께 있어야 한다."""
    import os as _os
    items = [x.strip() for x in (files or "").split(",") if x.strip()] if isinstance(files, str) else list(files or [])
    real = [x for x in items if _os.path.isfile(x) and _os.path.getsize(x) > 0]
    text = (summary or "") + "\n" + (body or "")
    has_place = bool(real) or bool(re.search(r"/(?:home|mnt|tmp)/[^\s'`,)]+", text))
    has_count = bool(re.search(r"\d+\s*(?:건|곳|개|줄|카드|섹션)|카드\s*\d+", text))
    return bool(real and has_place and has_count)


_TOO_QUICK_MIN = {"중간": 60, "큼": 120}


_TOO_QUICK_MIN_DEFAULT = 60


def _too_quick_floor(meta):
    size = str((meta or {}).get("size") or "").strip()
    return _TOO_QUICK_MIN.get(size, _TOO_QUICK_MIN_DEFAULT)


def _too_quick_exempt(meta, body=""):
    """시간 조건을 면제하는 정당한 경우: 작은 일·검사/조사 일·재작업."""
    meta = meta or {}
    if str(meta.get("size") or "").strip() == "작음":
        return True
    try:
        if int(meta.get("return_count") or 0) > 0:
            return True
        if int(meta.get("quick_rejects") or 0) > 0:
            return True
    except Exception:
        pass
    hay = " ".join(str(meta.get(k) or "") for k in ("title", "kind", "종류"))
    if any(w in hay for w in ("검사", "점검", "조사", "검수", "리서치")):
        return True
    return False


def _reject_too_quick(root, p, meta, who, elapsed_sec, floor_sec=None):
    """선점 뒤 최소 시간이 안 됐고 증거도 없다 — 대기로 되돌린다.
    가짜 완료 벌칙은 붙이지 않는다(횟수만 티켓에 적는다)."""
    tid = meta.get("id") or p.stem.split("_")[0]
    try:
        m2, b2 = parse(p)
    except Exception:
        m2, b2 = dict(meta), ""
    try:
        n = int(m2.get("quick_rejects") or 0) + 1
    except Exception:
        n = 1
    upd = {"status": "대기", "quick_rejects": str(n), "claimed_by": "",
           "quick_reject_by": _norm_who(who), "quick_reject_at": now_iso()}
    if n >= 2:
        upd["needs_strong"] = "1"
    try:
        append_log(p, f"{who}: {elapsed_sec:.0f}초 만에 완료 시도 → 자동 거절(가짜 완료 의심 {n}회), 대기 복귀")
        m3, b3 = parse(p)
        write_fm(p, m3, b3, upd)
    except Exception as exc:
        say(f"[too_quick] 기록 실패({tid}): {exc}")
    try:
        _t = p.read_text(encoding="utf-8", errors="ignore")
        if "거절 뒤 모양 고침" not in _t:
            _paths = sorted(set(re.findall(r"/(?:home|mnt)/[^\s'`,)]+", _t)))[:6]
            _block = "\n\n## 거절 뒤 모양 고침\n- 거절 이유: 빨리 끝냈으나 확인한 자리와 건수와 증거가 부족했습니다.\n"
            _block += "".join("- 확인할 자리: %s\n" % _x for _x in _paths) or "- 확인할 자리: 티켓 본문에 적힌 폴더와 파일\n"
            _block += "- 끝난 모양: 실제로 확인한 자리와 건수와 증거 파일이 함께 있어야 완료입니다.\n"
            _block += "- 다시 배정 조건: 모양을 고친 뒤에만 지원팀으로 다시 보냅니다.\n"
            p.write_text(_t + _block, encoding="utf-8")
    except Exception:
        pass
    try:
        _wd = wait_lane_dir(root, parse(p)[0])      # 261217-9910: 선작업은 보조/ 로 돌아간다
        _transition_move(p, _wd / p.name)
    except Exception as exc:
        say(f"[too_quick] 대기 복귀 실패({tid}): {exc}")
        return 6
    _fl = f"{floor_sec:.0f}초" if floor_sec else "최소 시간"
    say(f"[too_quick] {tid} {elapsed_sec:.0f}초 완료 시도 → 거절·대기 복귀 "
        f"(이 규모는 {_fl} 이상 필요, 증거가 있으면 면제 · {n}회)")
    post_event({"source": who, "to": "pickle",
                "task": f"[{tid}] 1분 안 완료 자동 거절: {p.stem}",
                "status": "queued",
                "summary": f"가져간 지 {elapsed_sec:.0f}초 만에 완료를 시도해 거절하고 대기로 되돌렸습니다(가짜 완료 의심 {n}회)."})
    return 6


STORE_DB = os.path.expanduser("~/.hermes/hq/state.db")


STORE_SRC = "/home/fred9303/.hermes/local_queue/백로그_큐/제안함/복리구조-시제품"


_STORE_MAP = {"대기": "대기", "진행중": "진행", "완료": "완료", "보류": "보류", "취소": "반납"}


def _norm_store_tid(tid):
    """저장소 id 를 하나로 맞춘다. 파일 이름에서 만든 id 는 'auto'·'auto_lyr' 처럼
    잘리거나 'auto_261213-132'처럼 접두어가 붙어 같은 티켓이 두 이름으로 갈렸다
    (2026-12-13: 어긋남 57건의 절반이 이름 차이). 숫자 티켓 번호를 정본으로 쓴다."""
    t = str(tid or "").strip().strip('"')
    m = re.search(r"(\d{6}-\d+)", t)
    if m:
        return m.group(1)
    return t


def _store_sync(tid, md_state, actor, reason="", title=""):
    """md 상태를 저장소에도 적는다. md가 정본이고, 저장소가 막으면 md는 그대로 둔다.

    저장소는 '대기→진행→검증→완료' 같은 단계를 일부러 강제한다. 미러가 그 규칙을
    억지로 뚫으면 저장소의 기록이 거짓이 되므로(2026-12-13: 'not allowed: 대기 → 완료'
    499건), 열린 상태(대기·진행·보류)만 맞추고 닫힌 상태는 저장소가 받아 줄 때만 적는다.
    """
    tid = _norm_store_tid(tid)
    if not tid:
        return False
    CLOSED = {"완료", "반납"}
    try:
        if STORE_SRC not in sys.path:
            sys.path.insert(0, STORE_SRC)
        from state_store import StateStore
        st = StateStore(STORE_DB)
        to = _STORE_MAP.get(md_state, md_state)
        try:
            cur = st.get(tid)
        except Exception:
            cur = None
        if cur is None:
            if to in CLOSED:
                print(f"  · 저장소: {tid} 는 이미 닫힌 티켓({md_state}) — 새 행을 만들지 않습니다", file=sys.stderr)
                return True
            for kd in ("운영", "문서", "코드", "검사"):
                try:
                    st.create_ticket(tid, title or tid, kd, actor or "pickle")
                    break
                except Exception:
                    continue
            cur = st.get(tid)
        if cur and cur.get("state") == to:
            return True
        # 261214-95: 저장소는 이미 닫힌 티켓(완료/반납)을 다시 열린 상태로 못 되돌린다
        # (TRANSITIONS["완료"] = set()). 자동검증 반송·.bak 정리 같은 md 쪽 이동이
        # 그걸 시도할 때마다 'not allowed: 완료 -> 대기' 실패 알림이 쌓였다.
        # 규칙은 그대로 두고, 닫힌 행은 건너뛴다(md 가 정본).
        if cur and cur.get("state") in CLOSED and to not in CLOSED:
            try:
                os.makedirs(os.path.dirname(STORE_FAIL_LOG), exist_ok=True)
                with open(STORE_FAIL_LOG, "a", encoding="utf-8") as f:
                    f.write("%s | %s | 건너뜀(저장소 %s 유지 · md %s)\n"
                            % (time.strftime('%Y-%m-%d %H:%M:%S'), tid, cur.get("state"), to))
            except Exception as _io_exc:
                print(f"[io_warn] {_io_exc}", file=sys.stderr)
            return True
        try:
            if to == "완료" and cur and cur.get("state") == "진행":
                st.transition(tid, "검증", actor or "pickle", "md 이동 미러: 검증 단계")
                kind = cur.get("kind")
                ev = {
                    "코드": {"changed_files": reason or "queue_board 미러", "check_result": "md 이동 완료"},
                    "검사": {"checked_target": reason or "queue_board 미러", "result": "md 이동 완료"},
                    "문서": {"document_path": reason or "queue_board 미러", "sources": "md 이동 완료"},
                    "결정": {"decided_by": actor or "pickle", "decision": "md 이동 완료", "next_action": reason or "없음"},
                }.get(kind, {"changed_files": "queue_board 미러", "check_result": "md 이동 완료"})
                st.transition(tid, to, actor or "pickle", reason or "md 이동 미러", evidence=ev)
            else:
                st.transition(tid, to, actor or "pickle", reason or "md 이동 미러")
        except Exception:
            # 단계가 막히면 '대기'로 한 번 내렸다가 다시 올린다(보류→진행 같은 역방향).
            if to in CLOSED:
                print(f"  · 저장소: {tid} 는 단계 규칙상 {to}로 바로 못 갑니다 — md만 기록", file=sys.stderr)
                return True
            try:
                if cur and cur.get("state") != "대기":
                    st.transition(tid, "대기", actor or "pickle", "미러: 단계 맞추기")
                st.transition(tid, to, actor or "pickle", reason or "md 이동 미러")
            except Exception:
                raise
        return True
    except Exception as exc:
        _note_store_failure(tid, exc)
        return False


STORE_FAIL_LOG = os.path.expanduser("~/.hermes/hq/store_failures.log")


def _note_store_failure(tid, exc):
    """저장소 기록 실패를 조용히 넘기지 않는다(2026-12-13 피클4).
    stderr 한 줄은 실행이 출력을 안 보면 사라진다. 로그에 남기고,
    10분에 3건까지만 총괄팀 이벤트로도 알린다(폭주 방지)."""
    msg = f"{time.strftime('%Y-%m-%d %H:%M:%S')} | {tid} | {str(exc)[:160]}"
    try:
        os.makedirs(os.path.dirname(STORE_FAIL_LOG), exist_ok=True)
        with open(STORE_FAIL_LOG, "a", encoding="utf-8") as f:
            f.write(msg + "\n")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    print(f"  · 저장소 기록 실패({str(exc)[:60]}) — md는 정상(로그 남김)", file=sys.stderr)
    try:
        now = time.time()
        recent = []
        if os.path.exists(STORE_FAIL_LOG):
            for line in open(STORE_FAIL_LOG, encoding="utf-8").read().splitlines()[-50:]:
                try:
                    recent.append(datetime.datetime.strptime(line[:19], "%Y-%m-%d %H:%M:%S").timestamp())
                except Exception:
                    continue
        if sum(1 for t in recent if now - t < 600) <= 3:
            post_event({"source": "pickle_4", "to": "muse_2", "status": "failed",
                        "task": f"[{tid}] 저장소 기록 실패",
                        "summary": f"md는 정상인데 저장소에 못 적었습니다: {str(exc)[:120]}"})
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def _body_next_ideas(body, limit=5):
    """티켓 본문 끝에 적은 개선점 절(## 다음에 고칠 개선점 등)의 항목을 뽑는다.
    2026-12-18 지우님: 티켓을 닫을 때마다 일하면서 생긴 개선점을 제안함에 남기게."""
    if not body:
        return []
    lines = body.splitlines()
    marks = [i for i, l in enumerate(lines)
             if l.lstrip().startswith("#") and re.search(
                 r"(다음에 고칠 개선점|남은 개선점|다음 개선점|후속 개선점)", l)]
    if not marks:
        return []
    out = []
    for ln in lines[marks[-1] + 1:]:
        st = ln.strip()
        if st.startswith("#"):
            break
        m = re.match(r"^(?:[-*]|\d+[.)])\s+(.+)$", st)
        if m:
            t = re.sub(r"^\[[ xX]\]\s*", "", m.group(1).strip())
            if t and t not in out:
                out.append(t[:160])
            if len(out) >= limit:
                break
    return out


def _intake_next_idea(root, meta, who, steps, summary=""):
    """261218-PROP02: 완료 시 다음개선 자동 제안 생성 중단.
    티켓이 끝날 때마다 제안함 파일이 자동 생성되어 결정대기가 적체되므로,
    완료 시점의 자동 생성은 중단하고 반복 패턴일 때만 메타루프 기준으로 올린다."""
    return None


def _research_map_used(body):
    """261219-888: 완료 시 '조사지도 참조 여부'를 0원으로 판정한다.
    본문 '## 조사지도 참조' 절에 '해당 없음'이 아닌 실제 참조 기록이 있으면 True."""
    import re as _re
    if not body:
        return False
    m = _re.search(r"^##\s*조사지도 참조\s*$(.*?)(?=^##\s|\Z)", body, _re.M | _re.S)
    if not m:
        return False
    for line in m.group(1).splitlines():
        s = line.strip().lstrip("-*\u00b7 ").strip()
        if not s:
            continue
        if s.startswith("해당 없음") or "신규 조사" in s:
            continue
        if len(s) >= 4:
            return True
    return False


def _duration_min_since(meta):
    """261219-888: started_at(없으면 claimed_at, created) ~ 지금까지 분. 모르면 None."""
    raw = str((meta or {}).get("started_at") or (meta or {}).get("claimed_at")
              or (meta or {}).get("created") or "").strip()
    if not raw:
        return None
    try:
        _st = datetime.fromisoformat(raw)
        _now = datetime.now().astimezone()
        if _st.tzinfo is None:
            _st = _st.astimezone()
        return max(0, int(round((_now - _st).total_seconds() / 60.0)))
    except Exception:
        return None


def _close(a, status, verb):
    root = a.root
    p, meta = find_ticket(root, a.id)
    if not p:
        say(f"[error] {a.id} 티켓을 대기/·진행중/에서 찾지 못했습니다.")
        return 2
    who = (a.who or meta.get("claimed_by") or meta.get("owner") or "keyring").lower()
    files = [x.strip() for x in (a.files or "").split(",") if x.strip()]

    _verified_at = ""
    _verify_level = 0
    _verify_cmd_str = ""
    _verify_baseline_note = ""
    if status == "done":
        # 261216-104: 시간은 거절 사유가 아니다. 빠른 완료는 기록만 남기고,
        # 판정은 아래 상태·증거 문(다섯 줄, 산출물 게이트, 검사 명령)이 한다.
        _elapsed = _elapsed_since_claim(meta)
        _floor = _too_quick_floor(meta)
        if _elapsed is not None and _elapsed < _floor:
            append_log(p, f"{who}: 빠른 완료 {_elapsed:.0f}초 — 시간으로는 막지 않고 증거로 판정")
            # AA056: 빠른 완료는 행동시험(실제 실행·응답 검사)이 있을 때만 통과.
            # 글자·문법 검사(grep·py_compile 등)뿐이면 거절해 대기로 돌린다.
            _vcmd = get_verify_cmd(meta, parse(p)[1]) or derive_verify_cmd(
                str(meta.get("title") or ""), parse(p)[1])
            if not _too_quick_exempt(meta, parse(p)[1]) and not is_behavioral_verify(_vcmd):
                return _reject_too_quick(root, p, meta, who, _elapsed, _floor)
        # 다섯 가지 검사: 하나라도 빠지면 완료로 닫지 않는다.
        # 빠진 기록은 가짜 완료가 아니므로 벌칙과 재작업 인계는 하지 않는다.
        if _five is None:
            say("[다섯 가지 검사] 검사 모듈을 못 불러왔습니다 — 검사 없이 완료합니다(막지 않음)")
        _missing = _five.missing_five(meta, parse(p)[1],
                                      summary=a.summary or "",
                                      files=a.files or "")
        if _missing:
            # 2026-12-14 지우님: "누구라도 작업종료만시키면되는거아니야?"
            # 기록이 없다고 완료를 막지 않는다. 아는 값으로 채우고 그대로 닫는다.
            try:
                _newbody, _filled = _five.autofill_five(
                    meta, parse(p)[1], summary=a.summary or "", files=a.files or "")
                if _filled:
                    meta["five_autofilled"] = ", ".join(_filled)
                    write_fm(p, meta, _newbody)
                    append_log(p, f"{who}: 다섯 줄 자동 채움(막지 않음) — {', '.join(_filled)}")
                    say(f"  · 기록이 비어 있어 자동으로 채웠습니다: {', '.join(_filled)}")
            except Exception as _e:
                append_log(p, f"{who}: 자동 채움 실패(완료는 계속) — {_e}")
        g_ok, g_why = run_gate(p, meta, parse(p)[1], who, a.files or "",
                               disabled=getattr(a, "no_gate", False),
                               summary=a.summary or "")
        if not g_ok:
            say("=" * 66)
            say(f"[게이트 실패] [{meta.get('id','?')}] {p.name} — 완료로 옮기지 않았습니다")
            say(f"  이유: {g_why}")
            # 261217-136 (제안 186): 앱 검수(app_qa_gate) 증거 누락은 코드가 이미 적용된 상태에서
            # 검수 실행만 빠진 경우이므로 가짜 완료 벌점·타인 재배정 없이 현재 자리에서 보완하게 한다.
            _is_app_qa_miss = ("자동 렌더·클릭 검수 통과 증거가 없습니다" in str(g_why or ""))
            if _is_app_qa_miss:
                say("  → 앱 검수(app_deep_qa.py <앱> --force)를 돌린 뒤 같은 자리에서 다시 done 하세요. (벌점·타인 재배정 없음)")
                say("  → 정말 검사가 필요 없으면 --no-gate 또는 티켓에 gate: off")
                say("=" * 66)
                append_log(p, f"{who}: 앱 검수 증거 누락 — 현재 자리 유지(벌점·재배정 없음) · {g_why[:160]}")
                return 4
            say("  → 산출물·변경 파일을 갖춘 뒤 다시 done 하세요. (거짓 완료 차단)")
            say("  → 정말 검사가 필요 없으면 --no-gate 또는 티켓에 gate: off")
            say("=" * 66)
            append_log(p, f"{who}: 검증 게이트 실패 — {g_why[:160]}")
            if not a.no_event:
                post_event({"source": who, "to": "pickle",
                            "task": f"[{meta.get('id','?')}] 게이트 실패로 완료 보류: {p.stem}",
                            "status": "failed", "summary": g_why[:600]})
            record_fake_completion_lesson(p, f"가짜 완료 차단(게이트): {g_why}")
            note_fake_completion(who, f"가짜 완료 차단(게이트): {g_why}", p,
                                 announce=not a.no_event, root=root)
            _rw = handoff_fake_rework(p, meta, parse(p)[1], who,
                                      f"가짜 완료 차단(게이트): {g_why}", root=root,
                                      announce=not a.no_event)
            if _rw:
                note_rework_turn(_rw["taker"])
            return 4
        if g_why and "경고" in g_why:
            say(f"[게이트 통과·경고] {g_why}")
        ok, cmd, rc, out = run_verify(p, meta, parse(p)[1], a.verify_timeout,
                                       summary=a.summary or "", files=a.files or "")
        # PROP-625: 실패를 전부터 있던 것(baseline)과 이번 변경 탓 후보로 나눈다.
        # 아는 실패만 남으면 경고로 낮춰 완료를 막지 않고, 새 실패가 섞이면 구분해 막는다.
        if not ok:
            _bl_pats = _verify_baseline_patterns(
                getattr(a, "verify_baseline", ""), meta.get("verify_baseline"))
            if _bl_pats:
                _bl_known, _bl_new = _verify_baseline_classify(out, _bl_pats)
                if _bl_known and not _bl_new and rc not in (2, 125, 126):
                    _verify_baseline_note = (
                        "전부터 있던 실패 %d건만 남음(경고로 낮춤): %s"
                        % (len(_bl_known), " / ".join(_bl_known)[:200]))
                    say("[검증 경고·PROP-625] " + _verify_baseline_note)
                    append_log(p, f"{who}: {_verify_baseline_note} — 완료 차단 안 함")
                    ok = True
                else:
                    say("[검증 구분·PROP-625] 전부터 있던 실패 %d건 · 이번 변경 탓 후보 %d건"
                        % (len(_bl_known), len(_bl_new)))
                    for _ln in _bl_new[:10]:
                        say("  · 새 실패 후보: " + _ln[:200])
                    append_log(p, f"{who}: verify 실패 구분 — 아는 실패 {len(_bl_known)}건, "
                                  f"새 실패 후보 {len(_bl_new)}건")
        if not ok:
            say("=" * 66)
            say(f"[검증 실패] [{meta.get('id','?')}] {p.name} — 완료로 옮기지 않았습니다 (rc={rc})")
            say(f"  명령: {cmd}")
            if out:
                say("  출력:")
                for line in out.splitlines()[:40]:
                    say("    " + line)
            say("  → 산출물/경로를 고친 뒤 다시 done 하세요. (거짓 완료 차단)")
            say("=" * 66)
            append_log(p, f"{who}: verify_cmd 실패(rc={rc}) — 완료 차단, {cmd[:160]}")
            try:
                _vt = p.read_text(encoding="utf-8", errors="ignore")
                if "## verify 실패 메모" not in _vt:
                    _vb = ("\n\n## verify 실패 메모\n"
                           "- 거절 이유: verify_cmd 가 rc=%s 로 실패해 완료가 막혔습니다.\n"
                           "- 명령: %s\n"
                           "- 출력(앞부분): %s\n"
                           "- 고칠 곳: 산출물 경로/명령을 맞춘 뒤 다시 done 하세요.\n"
                           % (rc, cmd[:200], (out or "")[:300].replace("\n", " ")))
                    p.write_text(_vt + _vb, encoding="utf-8")
            except Exception:
                pass
            if not a.no_event:
                post_event({"source": who, "to": "pickle",
                            "task": f"[{meta.get('id','?')}] 검증 실패로 완료 보류: {p.stem}",
                            "status": "failed",
                            "summary": (out or f"rc={rc}")[:600]})
            # rc=2(명령어 문법 오류)·125(실행 실패)는 검증 명령 자체가 고장 난 거라
            # 일꾼 가짜 완료가 아니다. 벌칙을 붙이지 않고 도구 오류로만 알린다.
            if rc == 126:
                # 검사 없음은 가짜 완료가 아니다 — 벌칙 없이 보강 대기로 돌린다.
                append_log(p, f"{who}: 검사 없어 보강 대기로 돌림 — 검사 명령을 붙인 뒤 다시 완료하세요")
                _wait = wait_lane_dir(root, meta)      # 261217-9910: 선작업은 보조/ 로
                _transition_move(p, _wait / p.name, meta, parse(p)[1],
                                 {"status": "대기", "claimed_by": "",
                                  "owner": _designated_owner(meta) or "any",
                                  "verify_level": "0", "verify_result": "보강 필요(검사 없음)"})
                say("[보강 대기] 검사 명령이 없어 완료로 닫지 않고 대기로 돌렸습니다")
                return 3
            if rc in (2, 125):
                say(f"[검증 도구 오류] verify_cmd 자체가 실행되지 않았습니다(rc={rc}) — 벌칙 없이 보류")
                if not a.no_event:
                    post_event({"source": who, "to": "pickle",
                                "task": f"[{meta.get('id','?')}] 검증 명령 고장(rc={rc}): {p.stem}",
                                "status": "failed",
                                "summary": f"verify_cmd가 실행되지 않아 완료를 보류했습니다(rc={rc}). 명령을 고쳐야 합니다: {cmd[:300]}"})
                return 3
            record_fake_completion_lesson(p, f"가짜 완료 차단(검증 rc={rc}): {cmd}")
            note_fake_completion(who, f"가짜 완료 차단(검증 rc={rc}): {cmd}", p,
                                 announce=not a.no_event, root=root)
            _rw = handoff_fake_rework(p, meta, parse(p)[1], who,
                                      f"가짜 완료 차단(검증 rc={rc}): {cmd}", root=root,
                                      announce=not a.no_event)
            if _rw:
                note_rework_turn(_rw["taker"])
            return 3
        if cmd:
            _verify_cmd_str = cmd
            _verify_level = verify_level(cmd)
            say(("[검증 경고 통과·PROP-625] " if _verify_baseline_note else "[검증 통과] ")
                + f"{_VERIFY_LEVEL_WORD[_verify_level]} · {cmd}")
            _verified_at = now_iso()
            append_log(p, f"{who}: 검사 결과 통과({_VERIFY_LEVEL_WORD[_verify_level]}) — {cmd}")
            # 261215-42: 존재만 보는 1단 검사뿐이면 완료로 닫지 않고
            # 보강 대기로 돌린다. 실행·실사용 검사를 붙인 뒤 다시 완료한다.
            if _verify_level <= 1 and not getattr(a, "no_gate", False):
                append_log(p, f"{who}: 1단 검사뿐이라 완료 대신 보강 대기로 돌림 — "
                              "티켓 머리의 검사 명령을 실행하거나 화면 응답을 보는 검사로 고쳐 주세요")
                _wait = wait_lane_dir(root, meta)      # 261217-9910: 선작업은 보조/ 로
                _transition_move(p, _wait / p.name, meta, parse(p)[1],
                                 {"status": "대기", "claimed_by": "",
                                  "owner": _designated_owner(meta) or "any",
                                  "verify_level": str(_verify_level),
                                  "verify_result": "보강 필요(1단 검사뿐)"})
                _store_sync(meta.get("id") or a.id, "대기", who, "보강 대기",
                            meta.get("title") or p.stem)
                if not a.no_event:
                    post_event({"source": who, "to": "all",
                                "task": f"[{meta.get('id','?')}] 보강 대기로 돌렸습니다: {p.stem}",
                                "status": "notice",
                                "summary": "파일이 있는지만 보는 검사뿐이라 완료로 닫지 않았습니다. "
                                           "실제로 실행하거나 화면 응답을 보는 검사를 붙인 뒤 다시 완료해 주세요."})
                say(f"[{meta.get('id','?')}] 1단 검사뿐이라 완료 대신 보강 대기(대기/)로 돌렸습니다.")
                return 9

    _hold_vals = {}
    if status != "done":
        # 보류 세 칸 강제(2026-12-14): 이유·결정할 사람·다시 시작할 날짜가
        # 모두 없으면 보류로 넘기지 않고 티켓을 제자리에 둔다.
        if _hold is None:
            say("[보류 세 칸 검사] 검사를 불러오지 못해 보류로 옮기지 않았습니다.")
            return 6
        _txt = p.read_text(encoding="utf-8", errors="ignore")
        _reason = getattr(a, "reason", "") or a.summary or ""
        _miss = _hold.missing(_txt, reason=_reason,
                              decision_owner=getattr(a, "decision_owner", "") or "",
                              resume_after=getattr(a, "resume_after", "") or "")
        # 2026-12-14 지우님 지시: 다시 볼 날짜가 비어 있으면 오늘+7일로 적는다.
        # (이유·결정할 사람 두 칸은 그대로 강제 — 보류 세 칸 규칙은 유지)
        if _hold.LABELS["resume_after"] in _miss:
            a.resume_after = (datetime.now().date() + timedelta(days=7)).isoformat()
            try:
                append_log(p, f"{who}: 다시 볼 날짜가 없어 오늘+7일({a.resume_after})로 적음")
            except Exception:
                pass
            _miss = _hold.missing(_txt, reason=_reason,
                                  decision_owner=getattr(a, "decision_owner", "") or "",
                                  resume_after=a.resume_after)
        if _miss:
            # 2026-12-14 지우님: "조건때문에 일이 ... 종료되지 못하게 해줘"
            # 세 칸이 비었다고 보류를 막지 않는다. 아는 값으로 채우고 넘긴다.
            _av, _filled = _hold.autofill(_txt, reason=_reason,
                                          decision_owner=getattr(a, "decision_owner", "") or "",
                                          resume_after=getattr(a, "resume_after", "") or "")
            if not getattr(a, "decision_owner", ""):
                a.decision_owner = _av.get("decision_owner") or ""
            if not getattr(a, "resume_after", ""):
                a.resume_after = _av.get("resume_after") or ""
            if not _reason:
                _reason = _av.get("blocked_reason") or ""
            say("  · 보류 세 칸을 자동으로 채웠습니다(막지 않음): %s" % ", ".join(_filled))
            append_log(p, f"{who}: 보류 세 칸 자동 채움(막지 않음) — {', '.join(_filled)}")
            _miss = []
        if not a.summary:
            a.summary = _reason
        _hold_vals = _hold.values(_txt, reason=_reason,
                                  decision_owner=getattr(a, "decision_owner", "") or "",
                                  resume_after=getattr(a, "resume_after", "") or "")
    _vnote = ""
    if status == "done":
        if _verified_at:
            _vnote = " · 검사 결과 통과(%s) · %s" % (
                _VERIFY_LEVEL_WORD[_verify_level], (_verify_cmd_str or ""))
        else:
            _vnote = " · 검사 결과 없음(사유: %s)" % ((out or "").strip()[:120] or "사유 없음")
    append_log(p, f"{who}: {verb} — {a.summary or ''}{_vnote}".rstrip(" —"))
    _fm_upd = {
        # 2026-12-22 보류 폐지: 차단도 대기/에 두고 ready=false+blocked_reason으로 격리
        "status": "완료" if status == "done" else "대기",
        f"{'completed' if status == 'done' else 'blocked'}_at": now_iso(),
    }
    if status != "done":
        _fm_upd.update({"ready": "false", "claimed_by": ""})
    # 261215-168 (135 사례): 완료한 사람과 티켓 주인이 다르면 그 사실을 남긴다.
    #   (owner muse 인데 keyring_5 가 닫고 claimed_by 가 비어 있던 일)
    try:
        _owner_who = _norm_who(meta.get("owner") or "")
        _claim_who = _norm_who(meta.get("claimed_by") or "")
        if status == "done" and _owner_who and _owner_who != "any" and who != _owner_who:
            _fm_upd["completed_by"] = who
            if not _claim_who:
                _fm_upd["completion_note"] = (
                    f"주인 {meta.get('owner')} 와 다른 {who} 가 닫음 · claimed_by 비어 있었음")
                append_log(p, f"{who}: 주인({meta.get('owner')})과 다른 사람이 완료 — "
                              "claimed_by 빈 상태 기록 남김")
    except Exception:
        pass
    # 2026-12-14 why5_queue_clean_core ③: verify_cmd 를 실제로 통과한 완료에만
    # verified_at 을 남긴다(검증 없이 통과한 완료에는 남기지 않는다).
    if _verified_at:
        _fm_upd["verified_at"] = _verified_at
        _fm_upd["verify_level"] = str(_verify_level)
        _fm_upd["verify_result"] = "전부터 있던 실패만(경고)" if _verify_baseline_note else "통과"
        if _verify_baseline_note:
            _fm_upd["verify_baseline_result"] = _verify_baseline_note[:200]
        if _verify_cmd_str:
            _fm_upd["verify_cmd"] = _verify_cmd_str.replace("\n", " ").strip()
        # 4단: 하루 뒤 같은 검사를 다시 돌릴 시각을 적어 둔다.
        # 새 일정은 만들지 않고 기존 자동 검사 회차가 recheck 를 함께 돈다.
        _fm_upd["recheck_after"] = (datetime.now().astimezone()
                                    + timedelta(hours=24)).replace(microsecond=0).isoformat()
    elif status == "done":
        _fm_upd["verify_level"] = "0"
        _fm_upd["verify_result"] = "검사 없음"
    _fm_upd.update(_hold_vals)
    if status == "done":
        # 261219-888: 완료 티켓에 소요시간(분)·조사지도 참조 여부를 0원으로 자동 기록한다.
        _started = str(meta.get("started_at") or meta.get("claimed_at") or "").strip()
        if _started:
            _fm_upd["started_at"] = _started
        _dur = _duration_min_since(meta)
        if _dur is not None:
            _fm_upd["duration_min"] = _dur
        try:
            _fm_upd["used_research_map"] = "true" if _research_map_used(parse(p)[1]) else "false"
        except Exception:
            _fm_upd["used_research_map"] = "false"
    _close_body = parse(p)[1]
    _ba_line = ""
    if status == "done":
        try:
            from zr_modules import zr_queue as _zrq
            _ba_line = _zrq.build_before_after_line(
                meta=meta,
                body=_close_body,
                summary=getattr(a, "summary", "") or "",
                verify_result=_fm_upd.get("verify_result", ""),
                action="done",
            )
            if _ba_line:
                _fm_upd["before_after"] = _ba_line
            if _zrq.relay_memo_enabled():
                _close_body, _done_hn = _zrq.append_relay_memo_section(
                    _close_body,
                    who=who,
                    stage=meta.get("stage", ""),
                    action="done",
                    raw_note=getattr(a, "handoff_note", ""),
                    summary=getattr(a, "summary", "") or "",
                    files=getattr(a, "files", "") or meta.get("files", ""),
                    next_point=getattr(a, "next", "") or "",
                    before_after=_ba_line,
                )
                if _done_hn:
                    _fm_upd["handoff_note"] = _done_hn
        except Exception:
            pass
    write_fm(p, meta, _close_body, _fm_upd)
    if status == "done":
        # 261217-SL09: 완료 폴더 이름과 project 칸을 같은 값으로 맞춘다.
        # project 칸에 완료/ 아래에 없는 이름(예: 세부 주제)이 들어 있으면
        # done_project_of 로 폴더를 정하고 project 칸도 그 값으로 다시 적는다.
        _done_root = root / "완료"
        _known_dirs = {d.name for d in _done_root.iterdir() if d.is_dir()} if _done_root.exists() else set()
        _proj = (meta.get("project") or "").strip()
        if _proj not in _known_dirs:
            _proj = done_project_of(p.name, meta.get("title") or "")
        _fm_upd["project"] = _proj
        # 261219-S09: 같은 project 이어 집기용 — 일꾼의 직전 완료 project 기록(실패해도 완료는 계속)
        try:
            record_last_project(who, _proj, meta.get("id") or a.id)
        except Exception:
            pass
        # 2026-12-18 keyring1-4: 첫 write_fm 이 status=완료·completed_at 를 이미 적었다.
        # 여기서 옛 meta(진행중)를 넘기면 write_fm 이 그걸 다시 써서 완료를 덮어쓴다
        # (완료 폴더에 status: 진행중 이 남던 83건의 원인). 방금 쓴 파일의 머리말을 다시 읽어 넘긴다.
        _cur_meta, _cur_body = parse(p)
        write_fm(p, _cur_meta, _cur_body, {"project": _proj})
        dest_dir = _done_root / _proj
        dest_dir.mkdir(parents=True, exist_ok=True)
    else:
        dest_dir = wait_lane_dir(root, meta)     # 261217-9910: 선작업은 보조/ 로
    _transition_move(p, dest_dir / p.name)  # 261219-270 단일 전이 관문(새 경로 거울 포함)
    _store_sync(meta.get("id") or a.id, "완료" if status == "done" else "대기",
                a.who or meta.get("claimed_by") or meta.get("owner"), "close", meta.get("title") or p.stem)
    _status_event("완료" if status == "done" else "차단", status, who, meta,
                  p.stem, body=parse(dest_dir / p.name)[1],
                  summary=a.summary or "",
                  next_steps=getattr(a, "next", ""), files=files,
                  no_event=a.no_event)
    say(f"[{meta.get('id','?')}] → {'완료/' if status=='done' else '대기/(차단 ready=false)'}  {a.summary or ''}"
        + (f" | Before→After: {_ba_line}" if (status == "done" and _ba_line) else ""))
    if status == "done":
        try:
            if os.getenv("BRIEF_V2_046", "1") != "0":
                import zero_token_project_brief as _ztpb
                _ztpb.refresh_project_brief_snapshot(queue_root=root)
        except Exception:
            pass
        record_completion_doc(root)
        record_ticket_lesson(dest_dir / p.name, a.summary or "")
        record_ticket_concept(dest_dir / p.name, meta, who, a.summary or "", files)
        try:
            # 261215-194: 완료된 티켓에서 확인된 사실을 조사기록 저장소에 자동 적재
            import research_db as _rdb2
            _c2 = _rdb2.connect()
            _rdb2.record_completion_fact(
                _c2, meta.get("id") or a.id, a.summary or "", files,
                agent=who)
            _c2.close()
        except Exception as _e:
            pass
        try:
            _idea_steps = _split_steps(getattr(a, "next", ""))
            if not _idea_steps:
                try:
                    _idea_steps = _body_next_ideas(parse(dest_dir / p.name)[1])
                except Exception:
                    _idea_steps = []
            _idea = _intake_next_idea(root, meta, who, _idea_steps, a.summary or "")
            if _idea:
                say("  · 다음 개선점을 제안함에 남겼습니다: %s" % _idea.name)
        except Exception as _ie:
            say("[warn] 다음 개선점 기록 건너뜀: %s" % _ie)
        try:
            spawn_chain(root, meta.get("id"), meta, who, a.summary or "", a.no_event)
        except Exception as exc:
            say(f"[warn] 연쇄 티켓 생성 실패: {exc}")
        try:
            import agent_teach
            agent_teach.extract_from_done(meta.get("id", "?"), who, a.summary or "", files=files)
        except Exception:
            pass
    _res_file = root / "다음일_예약.json"
    _res_info = None
    try:
        if _res_file.exists():
            _rdata = json.loads(_res_file.read_text(encoding="utf-8"))
            if who in _rdata:
                _res_info = _rdata.get(who)
    except Exception:
        _res_info = None
    if _res_info and (root / "대기" / str(_res_info.get("file") or "")).exists():
        say(f"예약된 다음 일: [{_res_info.get('id','?')}] {_res_info.get('file')} (pri {_res_info.get('prio','?')}) → 바로 이어하기: queue_board.py next --who {who}")
    else:
        nxt, nmeta = pick_next(root, who)
        if nxt:
            say(f"다음 대기: [{nmeta.get('id','?')}] {nxt.name} (pri {nmeta.get('priority','?')}) → 계속: queue_board.py next --who {who}")
        else:
            say(f"{who} 담당 대기 없음 → queue_board.py next --who {who} (상시 풀 자동 보충)")
    return 0


def _done_dry_run(a):
    """261216-keyring_3_2: 완료 전 검사 미리보기. 상태·파일·이벤트를 바꾸지 않는다."""
    root = Path(a.root)
    p, meta = find_ticket(root, a.id)
    if not p:
        say(f"[미리보기] {a.id} 티켓을 대기/·진행중/에서 찾지 못했습니다.")
        return 2
    body = parse(p)[1]
    bad = []
    say(f"[미리보기] {a.id} · {p.parent.name}/ · 담당 {meta.get('claimed_by') or meta.get('owner') or '?'}")
    # 1) 다섯 줄
    try:
        _miss = _five.missing_five(meta, body, summary=a.summary or "", files=a.files or "") if _five else ["검사모듈없음"]
    except Exception as _e:
        _miss = [f"검사오류:{_e}"]
    if _miss:
        say(f"  ✗ 다섯 줄 빠짐: {', '.join(_miss)}  → 완료 때 자동으로 채워지긴 하지만 적어 두는 게 안전")
    else:
        say("  ✓ 다섯 줄 모두 있음")
    # 2) 증거(요약·파일) — 망가뜨리지 않는 읽기 검사
    try:
        _hits = _evidence_hits(" ".join(str(getattr(a, k, "") or "") for k in ("summary", "files")))
        if _hits[0] or _hits[1]:
            say(f"  ✓ 증거: 파일 {len(_hits[0])}개 · 주소 {len(_hits[1])}개")
        elif _declared_done_files_changed(meta):
            say("  ✓ 증거: 선점 뒤 바뀐 files 인정")
        else:
            say("  ⚠ 증거 없음: --summary 에 바뀐 파일 경로나 확인한 화면 주소를 적어 주세요(경고만, 막지는 않음)")
            bad.append("evidence")
    except Exception as _e:
        say(f"  ⚠ 증거 검사 오류: {_e}")
    # 3) 문법(파일 경로가 있으면)
    try:
        _ok = _check_syntax_gate_for_done(a)
        say("  ✓ 문법 검사 통과" if _ok else "  ✗ 문법 오류 — 완료가 막힙니다")
        if not _ok:
            bad.append("syntax")
    except Exception as _e:
        say(f"  ⚠ 문법 검사 오류: {_e}")
    # 4) 게이트
    try:
        _gok, _gwhy = run_gate(p, meta, body, getattr(a, "who", "") or meta.get("claimed_by") or "",
                               a.files or "", disabled=getattr(a, "no_gate", False), summary=a.summary or "")
        say(("  ✓ 게이트 통과" if _gok else f"  ✗ 게이트 실패: {_gwhy}") + (f" ({_gwhy})" if _gok and _gwhy else ""))
        if not _gok:
            bad.append("gate")
    except Exception as _e:
        say(f"  ⚠ 게이트 검사 오류: {_e}")
    # 5) verify_cmd
    try:
        _vok, _cmd, _rc, _out = run_verify(p, meta, body, getattr(a, "verify_timeout", VERIFY_TIMEOUT),
                                           summary=a.summary or "", files=a.files or "")
        if _vok and _rc is None:
            say("  ✓ 검증: 검사 명령 없음 또는 자동 생성 없음 — (문서 유형 통과 / 아니면 보강 대기)")
        elif _vok:
            say(f"  ✓ 검증 통과 (rc={_rc}): {_cmd}")
        else:
            say(f"  ✗ 검증 실패 (rc={_rc}): {_cmd}")
            _bl_pats = _verify_baseline_patterns(
                getattr(a, "verify_baseline", ""), meta.get("verify_baseline"))
            if _bl_pats:
                _bl_known, _bl_new = _verify_baseline_classify(_out, _bl_pats)
                say("  · 구분(PROP-625): 전부터 있던 실패 %d건 · 이번 변경 탓 후보 %d건%s"
                    % (len(_bl_known), len(_bl_new),
                       " — 아는 실패만이라 실제 완료는 경고로 통과" if _bl_known and not _bl_new else ""))
                if _bl_known and not _bl_new:
                    pass
                else:
                    bad.append("verify")
            else:
                bad.append("verify")
    except Exception as _e:
        say(f"  ⚠ 검증 오류: {_e}")
    say(f"[미리보기 결과] {'완료 가능' if not bad else '고칠 것: ' + ', '.join(bad)} — 아무것도 옮기지 않았습니다(실제 완료는 --dry-run 없이)")
    return 0 if not bad else 1


def _report_block_to_team_bus(ticket_id, reason, who=""):
    """261219-893: 반납·보류·실패 시 조용히 끝내지 않고 team_bus #총괄 에 막힘보고(ask)."""
    try:
        import block_report as _br
        r = _br.report(str(ticket_id or ""), str(reason or "")[:400], who=str(who or ""))
        if not r.get("ok") and "왕복 상한" not in str(r.get("detail") or ""):
            say(f"[막힘보고] team_bus 로 못 보냄: {r.get('detail')}")
    except Exception as exc:
        try:
            say(f"[막힘보고] 생략: {exc}")
        except Exception:
            pass


def canceled_dir(root):
    d = root / "취소"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _stage_handoff_smoke():
    """stage 검수 인계 전 0토큰 스모크: 파이썬 구문 + JS 구문 + 8082 HTTP 200."""
    import subprocess
    ok, why = _run_done_smoke_gate()
    if not ok:
        return False, why
    for pyf in ("queue_board.py", "queue_gate_helpers.py"):
        fp = Path(__file__).resolve().parent / pyf
        if fp.exists():
            r = subprocess.run(["python3", "-m", "py_compile", str(fp)],
                               capture_output=True, text=True, timeout=10)
            if r.returncode != 0:
                return False, f"py_compile 실패({pyf}): {r.stderr.strip()[:120]}"
    return True, "OK"


def _cmd_stage_handoff(a, root, p, meta, stage_to):
    """1장 3단계(stage) 인계: 실행 → 검수.

    0토큰 스모크(구문·8082 200)를 통과하면 티켓을 대기/로 되돌리고
    stage=검수, owner=any(지원팀 검수 풀)로 넘긴다. 교훈·아카이브 문서 마감은
    지원팀이 한다(조립식 분업, 2026-12-19 지우님 확정).
    """
    tid = meta.get("id") or a.id
    if stage_to != "검수":
        # 다른 단계는 지금은 검수만 지원한다
        say(f"[error] --stage 는 '검수' 만 지원합니다 (받은 값: {stage_to})")
        return 2
    if not getattr(a, "force", False):
        _ok, _why = _stage_handoff_smoke()
        if not _ok:
            say(f"[스모크 실패] {tid} — 검수 인계 못 했습니다: {_why}")
            say("  → 고친 뒤 다시 하거나, 정말 진행하려면 --force")
            return 9
    else:
        say(f"[warn] {tid}: --force 로 스모크를 건너뛰고 검수 인계합니다.")
    _m, _b = parse(p)
    _log = (f"{a.who or 'queue_board'}: stage {_m.get('stage') or '(없음)'} → 검수 인계"
            f" — 0토큰 스모크 통과{(' (--force)' if getattr(a, 'force', False) else '')}"
            + (f" · {a.summary}" if getattr(a, "summary", "") else ""))
    _upd = {
        "stage": "검수",
        "status": "대기",
        "owner": "any",
        "fallback_owner": "",
        # 검수는 읽기 전용 — 파일 잠금을 쥐지 않아 다음 실행 티켓이 그 파일로 일할 수 있다.
        "readonly": "true",
        "claimed_by": "",
        "claimed_at": "",
        "lease_until": "",
        "stage_handoff_at": now_iso(),
        "stage_handoff_by": (a.who or "queue_board"),
        "stage_handoff_from": str(_m.get("claimed_by") or ""),
    }
    if getattr(a, "summary", ""):
        _upd["stage_handoff_note"] = str(a.summary)[:200]
    write_fm(p, _m, _b, _upd)
    append_log(p, _log)
    # 진행중/<who>/ → 대기/ 로 옮긴다(검수 풀이 집는다)
    try:
        if p.parent.parent.name == "진행중":
            dst_dir = Path(root) / "대기"
            dst_dir.mkdir(parents=True, exist_ok=True)
            dst = dst_dir / p.name
            if dst.exists():
                dst = dst_dir / (p.stem + f"_stage_{now_iso().replace(':', '').replace('-', '')[:14]}.md")
            p = _transition_move(p, dst, log_line=f"{a.who or 'queue_board'}: 폴더 진행중/ → 대기/ 로 이동(검수 인계)")
    except Exception as exc:
        say(f"[warn] 대기/ 이동 실패: {exc}")
    try:
        _status_event("넘김", "assigned", (a.who or "queue_board").lower(), meta, p.stem,
                      body=parse(p)[1],
                      summary=f"stage 검수 인계(스모크 통과) {a.summary or ''}".strip(),
                      next_steps=getattr(a, "next", "") or "지원팀 1차 검수 → 교훈 보강 → done",
                      to="any", no_event=getattr(a, "no_event", False))
    except Exception:
        pass
    try:
        _store_sync(tid, "대기", "any", "handoff", meta.get("title") or p.stem)
    except Exception:
        pass
    say(f"[{tid}] stage=검수 인계 완료 · owner=any · 대기/ 로 이동 · 스모크 통과")
    return 0


import contextlib as _ctx


BOARD_LOCK_PATH = Path(os.environ.get("QUEUE_BOARD_LOCK", "/home/fred9303/.hermes/locks/board.lock"))


BOARD_LOCK_TIMEOUT = float(os.environ.get("QUEUE_BOARD_LOCK_TIMEOUT", "60"))


_READ_ONLY_CMDS = {"list", "sync"}  # sync는 2026-12-22 은퇴(무쓰기), syncmap은 쓰기라 락 유지


@_ctx.contextmanager
def _board_lock(cmd_name="", timeout=None):
    """보드 전체 락. 타임아웃 안에 못 잡으면 BoardBusy 를 던진다(큐를 건드리지 않는다).

    261220-904: timeout 을 주면 그 시간만 기다린다. 자동검증의 '하루 뒤 다시 보기'처럼
    없어도 되는 단계는 짧게 시도하고, 다른 일꾼이 큐를 잡고 있으면 바로 건너뛴다.
    (CIFS D-state 로 락을 쥔 프로세스가 있으면 60초를 통째로 버리던 것을 막는다.)
    """
    import fcntl as _fcntl
    _wait = BOARD_LOCK_TIMEOUT if timeout is None else max(0.0, float(timeout))
    BOARD_LOCK_PATH.parent.mkdir(parents=True, exist_ok=True)
    f = open(BOARD_LOCK_PATH, "a+", encoding="utf-8")
    got = False
    deadline = time.time() + _wait
    _t0 = time.time()  # 20261221 갈래D: 잠금 경합 측정 (대기시간·BOARD_BUSY 기록)
    def _lock_metric(action, wait_s):
        try:
            _mp = Path.home() / ".hermes/state/board_lock_events.jsonl"
            _mp.parent.mkdir(parents=True, exist_ok=True)
            with _mp.open("a", encoding="utf-8") as _mf:
                _mf.write(json.dumps({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
                                      "cmd": cmd_name, "action": action,
                                      "wait_ms": int(wait_s * 1000),
                                      "pid": os.getpid()}, ensure_ascii=False) + "\n")
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
    try:
        while True:
            try:
                _fcntl.flock(f.fileno(), _fcntl.LOCK_EX | _fcntl.LOCK_NB)
                got = True
                if time.time() - _t0 >= 0.5:
                    _lock_metric("acquired_after_wait", time.time() - _t0)
                break
            except (BlockingIOError, PermissionError):
                # SMB 는 PermissionError, 로컬은 BlockingIOError. 둘 다 '아직 못 잡음'.
                if time.time() >= deadline:
                    _lock_metric("board_busy", time.time() - _t0)
                    raise BoardBusy(cmd_name, timeout=_wait)
                time.sleep(0.05)
        try:
            f.seek(0); f.truncate(); f.write(f"{os.getpid()} {time.time():.0f} {cmd_name}\n"); f.flush()
        except Exception:
            pass
        yield
    finally:
        if got:
            try:
                _fcntl.flock(f.fileno(), _fcntl.LOCK_UN)
            except Exception:
                pass
        f.close()


class BoardBusy(Exception):
    def __init__(self, cmd_name="", timeout=None):
        self.cmd_name = cmd_name
        self.timeout = BOARD_LOCK_TIMEOUT if timeout is None else timeout
        super().__init__(f"보드 락 획득 실패({cmd_name}) — {int(self.timeout)}초 초과")


_qb_verify.bind_core(find_ticket=find_ticket, parse=parse, append_log=append_log, write_fm=write_fm)


import sys as _sys_qgh


_sys_qgh.path.insert(0, '/home/fred9303/.hermes/scripts')


import queue_gate_helpers as _qgh


from queue_gate_helpers import reap_stale, _adaptive_gate, _status_based_approval, _periodic_lock_resume_release


_qgh.__dict__.update(globals())

