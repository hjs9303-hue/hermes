#!/usr/bin/env python3
"""
hold_triage.py — N100 백로그 큐 보류함 0토큰 자동 분류·재배치·복구 엔진 (v1.0)

원칙:
1. 0토큰: LLM API 호출 0회, 100% 결정론적 규칙 + 파일시스템/로그 역추적.
2. 삭제 0건: os.remove / unlink 사용 금지. 만료/중복 건은 모두 보관_만료/YYYY-MM/ 이동.
3. 즉시 OFF 스위치: 환경변수 HOLD_TRIAGE_V1=0 또는 /dev/shm/hold_triage.disabled 존재 시 즉시 종료.
4. 보호 최우선(Fail-Safe): 화이트리스트/핀/부모우산/미래재검토 조건이 1개라도 걸리면 무조건 B1_PROTECTED_HOLD.
5. 동시성 안전: fcntl 파일 락 (+ 선택적 Redis 락) 및 원자적 이동(shutil.move + manifest 기록).
6. 원클릭 롤백: --rollback <manifest_jsonl>로 모든 이동을 100% 원복.

사용 예:
  HOLD_TRIAGE_V1=1 python3 hold_triage.py --dry-run
  HOLD_TRIAGE_V1=1 python3 hold_triage.py --apply --max-ready 45
  python3 hold_triage.py --rollback ~/.hermes/state/triage_manifests/triage_20261221_213000.jsonl
"""

from __future__ import annotations

import argparse
import datetime as dt
import fcntl
import json
import os
import re
import shutil
import subprocess
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Set, Tuple

# =============================================================================
# 1. 기본 경로 및 상수 정의
# =============================================================================

DEFAULT_QUEUE_ROOT = Path.home() / ".hermes" / "local_queue" / "백로그_큐"
DEFAULT_STATE_DIR = Path.home() / ".hermes" / "state" / "triage_manifests"
KILL_SWITCH_FILE = Path("/dev/shm/hold_triage.disabled")
LOCK_FILE_PATH = Path("/dev/shm/hold_triage.lock")

DIR_HOLD = "보류"
DIR_READY = "대기"
DIR_IN_PROGRESS = "진행중"
DIR_DONE = "완료"
DIR_PROPOSAL = "제안함"
DIR_ARCHIVE = "보관_만료"

# 버킷 코드
B1_PROTECTED = "B1_PROTECTED_HOLD"       # 절대 보호 (의도적 보류 / 시험후 / 지우님 지시 / 부모 우산)
B2_ARCHIVE = "B2_AUTO_ARCHIVE"           # 자동 보관 후보 (완료함 정확 대체/중복 -> 보관_만료/)
B3_RESUME = "B3_RESUME_READY"            # 즉시 복귀 대상 (대기상한 / 429 일시에러 / 선행완료 -> 대기/ 또는 제안함/)
B4_SPLIT = "B4_NEEDS_SPLIT"              # 쪼개기·선행해소 필요 (3회 반납 / 선행 미완료 -> 보류 유지 + 분할초안)
B5_MANUAL = "B5_MANUAL_REVIEW"           # 수동 확인 안전망 (사유 미기록 미확정 / 코어 버그 검증 필요)

# =============================================================================
# 2. 0토큰 정규식 규칙 테이블
# =============================================================================

PROTECTED_PATTERNS = [
    re.compile(r"시험\s*(뒤|후|끝나|이후)", re.IGNORECASE),
    re.compile(r"지우님\s*(지시|승인|확인|결정|직접)", re.IGNORECASE),
    re.compile(r"승인\s*대기|수동\s*승인|사용자\s*승인", re.IGNORECASE),
    re.compile(r"부모\s*우산|우산\s*티켓|UMBRELLA|EPIC|YTALL", re.IGNORECASE),
    re.compile(r"리드레이|leadray", re.IGNORECASE),
    re.compile(r"절대\s*(보류|보호|삭제\s*금지)|hold_pin\s*:\s*true", re.IGNORECASE),
]

REVIEW_DATE_RE = re.compile(
    r"(?:resume_after|review_after|재검토|재개\s*예정)\s*[:：]?\s*(\d{4}-\d{2}-\d{2})"
    r"|(\d{4}-\d{2}-\d{2})\s*(?:재검토|이후\s*재개|재개)",
    re.IGNORECASE,
)

TRANSIENT_ERROR_PATTERNS = [
    re.compile(r"RESOURCE_EXHAUSTED", re.IGNORECASE),
    re.compile(r"\b429\b|rate\s*limit|quota\s*exceeded|too\s*many\s*requests", re.IGNORECASE),
    re.compile(r"\b502\b|\b503\b|\b504\b|service\s*unavailable|bad\s*gateway", re.IGNORECASE),
    re.compile(r"ConnectionResetError|ReadTimeout|ConnectTimeout|timed\s*out", re.IGNORECASE),
]

CAP_OVERFLOW_PATTERNS = [
    re.compile(r"대기상한[_\s]*자동", re.IGNORECASE),
    re.compile(r"대기\s*상한\s*\d+건", re.IGNORECASE),
    re.compile(r"적응형\s*문\s*닫힘|큐\s*상한|ready[_\s]*cap", re.IGNORECASE),
]

SPLIT_PATTERNS = [
    re.compile(r"30분\s*기록\s*끊김\s*3회", re.IGNORECASE),
    re.compile(r"3회\s*반납\s*초과|반납\s*3회|retry_exceeded", re.IGNORECASE),
]

DEPENDENCY_PATTERNS = [
    re.compile(r"선작업\s*단계|전환\s*조건\s*미충족|선행\s*미완료|선행\s*티켓|blocked_by", re.IGNORECASE),
]

EMPTY_REASON_PATTERNS = [
    re.compile(r"사유\s*미기록|총괄팀\s*확인\s*필요|미기재|^없음$|^none$|^null$|^-$", re.IGNORECASE),
]

CORE_BUG_GUARD_PATTERNS = [
    re.compile(r"board_lock|감독관\s*재배정|잡기가능|id없는\s*티켓|완료게이트|문구\s*오독", re.IGNORECASE),
    re.compile(r"core_lock|hq_check|락\s*충돌|데드락|무한\s*핑퐁", re.IGNORECASE),
]

# 스네이크케이스('_') 경계에서도 정확히 ID를 추출 (GM5A vs GM5B 분리 보장)
TICKET_ID_RE = re.compile(r"(?<![A-Za-z0-9])(\d{6}-[A-Z0-9]+(?:-[A-Z0-9]+)?)(?![A-Za-z0-9])")

DEP_ID_RE = re.compile(
    r"(?:depends_on|blocked_by|선행|선작업)\s*[:：]?\s*\[?([0-9]{6}-[A-Z0-9]+(?:,\s*[0-9]{6}-[A-Z0-9]+)*)\]?",
    re.IGNORECASE,
)

PROJECT_RE = re.compile(r"(?:^|\n)\s*(?:project|프로젝트)\s*[:：]\s*([^\n]+)", re.IGNORECASE)
PRIORITY_RE = re.compile(r"(?:^|\n)\s*(?:priority|우선순위)\s*[:：]\s*(P[0-3]|[0-3]|높음|중간|낮음|긴급)", re.IGNORECASE)
REASON_FIELD_RE = re.compile(
    r"(?:^|\n)\s*(?:blocked_reason|hold_reason|보류\s*사유|사유)\s*[:：]\s*([^\n]*)",
    re.IGNORECASE,
)
PARENT_FIELD_RE = re.compile(r"(?:^|\n)\s*(?:parent_id|부모\s*티켓)\s*[:：]\s*([0-9]{6}-[A-Z0-9]+)", re.IGNORECASE)


# =============================================================================
# 3. 데이터 모델
# =============================================================================

@dataclass
class TicketMeta:
    path: Path
    filename: str
    ticket_id: Optional[str]
    project: str
    priority_rank: int
    hold_reason: str
    review_after: Optional[str]
    depends_on: List[str]
    parent_id: Optional[str]
    mtime_iso: str
    size_bytes: int
    line_count: int
    is_markdown: bool
    raw_text: str = field(repr=False)


@dataclass
class TriageDecision:
    filename: str
    ticket_id: Optional[str]
    project: str
    priority_rank: int
    original_reason: str
    traced_reason: str
    bucket: str
    target_dir: str
    confidence: str
    evidence: List[str]
    action: str


# =============================================================================
# 4. 즉시 OFF 스위치 & 동시성 락
# =============================================================================

def check_kill_switch() -> Optional[str]:
    env_val = os.environ.get("HOLD_TRIAGE_V1", "1").strip().lower()
    if env_val in ("0", "false", "off", "no"):
        return f"환경변수 HOLD_TRIAGE_V1={env_val} 설정으로 즉시 중단됨"
    if KILL_SWITCH_FILE.exists():
        return f"긴급 중단 파일({KILL_SWITCH_FILE}) 감지로 즉시 중단됨"
    return None


class DualLock:
    """로컬 fcntl 락 + 선택적 Redis(:6379) 분산 락."""

    def __init__(self, lock_path: Path = LOCK_FILE_PATH, redis_key: str = "hermes:lock:hold_triage", ttl: int = 180):
        self.lock_path = lock_path
        self.redis_key = redis_key
        self.ttl = ttl
        self._fp = None
        self._redis_client = None
        self._redis_token = f"{os.getpid()}-{dt.datetime.now().timestamp()}"

    def __enter__(self):
        self.lock_path.parent.mkdir(parents=True, exist_ok=True)
        self._fp = open(self.lock_path, "w", encoding="utf-8")
        try:
            fcntl.flock(self._fp.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            self._fp.close()
            raise RuntimeError(f"다른 hold_triage 프로세스가 실행 중입니다 ({self.lock_path})")

        try:
            import redis  # type: ignore
            client = redis.Redis(host="127.0.0.1", port=6379, socket_connect_timeout=0.5, socket_timeout=0.5)
            acquired = client.set(self.redis_key, self._redis_token, nx=True, ex=self.ttl)
            if not acquired:
                fcntl.flock(self._fp.fileno(), fcntl.LOCK_UN)
                self._fp.close()
                raise RuntimeError(f"Redis 분산 락 획득 실패 ({self.redis_key})")
            self._redis_client = client
        except ImportError:
            pass
        except Exception:
            self._redis_client = None
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        if self._redis_client is not None:
            try:
                cur = self._redis_client.get(self.redis_key)
                if cur and cur.decode("utf-8", errors="ignore") == self._redis_token:
                    self._redis_client.delete(self.redis_key)
            except Exception:
                pass
        if self._fp is not None:
            try:
                fcntl.flock(self._fp.fileno(), fcntl.LOCK_UN)
            finally:
                self._fp.close()


# =============================================================================
# 5. 파싱 및 인덱스 빌더 (0토큰)
# =============================================================================

def parse_priority(text: str) -> int:
    m = PRIORITY_RE.search(text)
    if not m:
        return 2
    val = m.group(1).upper()
    mapping = {"P0": 0, "0": 0, "긴급": 0, "P1": 1, "1": 1, "높음": 1, "P2": 2, "2": 2, "중간": 2, "P3": 3, "3": 3, "낮음": 3}
    return mapping.get(val, 2)


def normalize_title_tokens(filename: str) -> Tuple[str, Set[str]]:
    stem = Path(filename).stem
    cleaned = re.sub(r"^(?:\d{4}-\d{2}-\d{2}[_-]?|\d{6}-(?:[A-Z0-9]+_)?)", "", stem)
    tokens = {t.lower() for t in re.split(r"[\s_\-./()\[\]]+", cleaned) if len(t) >= 2}
    return cleaned.lower(), tokens


def extract_ticket_meta(path: Path) -> TicketMeta:
    stat = path.stat()
    mtime_iso = dt.datetime.fromtimestamp(stat.st_mtime).strftime("%Y-%m-%d %H:%M:%S")
    is_md = path.suffix.lower() == ".md"
    raw_text = ""
    if is_md:
        try:
            raw_text = path.read_text(encoding="utf-8", errors="replace")
        except Exception:
            raw_text = ""

    id_match = TICKET_ID_RE.search(path.name) or TICKET_ID_RE.search(raw_text[:800])
    ticket_id = id_match.group(1) if id_match else None

    proj_match = PROJECT_RE.search(raw_text[:1500])
    project = proj_match.group(1).strip().strip("`'\"") if proj_match else "미분류"

    reason_match = REASON_FIELD_RE.search(raw_text[:2500])
    hold_reason = reason_match.group(1).strip().strip("`'\"") if reason_match else ""

    review_after = None
    rm = REVIEW_DATE_RE.search(raw_text)
    if rm:
        review_after = rm.group(1) or rm.group(2)

    depends_on: List[str] = []
    for dm in DEP_ID_RE.finditer(raw_text):
        for part in dm.group(1).split(","):
            pid = part.strip()
            if pid and pid != ticket_id:
                depends_on.append(pid)

    pm = PARENT_FIELD_RE.search(raw_text[:1500])
    parent_id = pm.group(1).strip() if pm else None

    return TicketMeta(
        path=path,
        filename=path.name,
        ticket_id=ticket_id,
        project=project or "미분류",
        priority_rank=parse_priority(raw_text[:1500]),
        hold_reason=hold_reason,
        review_after=review_after,
        depends_on=sorted(set(depends_on)),
        parent_id=parent_id,
        mtime_iso=mtime_iso,
        size_bytes=stat.st_size,
        line_count=raw_text.count("\n") + 1 if raw_text else 0,
        is_markdown=is_md,
        raw_text=raw_text,
    )


def build_queue_index(queue_root: Path) -> Dict[str, object]:
    done_ids: Set[str] = set()
    done_exact_titles: Dict[str, str] = {}
    done_superseded_refs: Dict[str, str] = {}
    active_ids: Set[str] = set()
    referenced_parents: Set[str] = set()

    done_dir = queue_root / DIR_DONE
    if done_dir.exists():
        for p in done_dir.rglob("*.md"):
            tid_m = TICKET_ID_RE.search(p.name)
            if tid_m:
                done_ids.add(tid_m.group(1))
            norm_title, _ = normalize_title_tokens(p.name)
            if len(norm_title) >= 8:
                done_exact_titles[norm_title] = p.name
            try:
                head = p.read_text(encoding="utf-8", errors="replace")[:1500]
                for sm in re.finditer(r"(?:supersedes|대체|흡수|통합\s*완료)\s*[:：]?\s*([0-9]{6}-[A-Z0-9]+)", head, re.IGNORECASE):
                    done_superseded_refs[sm.group(1)] = p.name
            except Exception:
                pass

    for dname in (DIR_READY, DIR_IN_PROGRESS):
        d = queue_root / dname
        if d.exists():
            for p in d.glob("*.md"):
                tid_m = TICKET_ID_RE.search(p.name)
                if tid_m:
                    active_ids.add(tid_m.group(1))
                try:
                    head = p.read_text(encoding="utf-8", errors="replace")[:1200]
                    pm = PARENT_FIELD_RE.search(head)
                    if pm:
                        referenced_parents.add(pm.group(1).strip())
                except Exception:
                    pass

    return {
        "done_ids": done_ids,
        "done_exact_titles": done_exact_titles,
        "done_superseded_refs": done_superseded_refs,
        "active_ids": active_ids,
        "referenced_parents": referenced_parents,
    }


# =============================================================================
# 6. 사유 미기록 28건 자동 역추적기 (0토큰)
# =============================================================================

def reverse_trace_empty_reason(meta: TicketMeta, queue_root: Path) -> Tuple[str, List[str]]:
    evidence: List[str] = []
    body = meta.raw_text

    for pat in PROTECTED_PATTERNS:
        m = pat.search(body)
        if m:
            evidence.append(f"본문 역추적 보호 키워드 감지: '{m.group(0)}'")
            return f"[역추적:보호] {m.group(0)}", evidence

    for pat in TRANSIENT_ERROR_PATTERNS:
        m = pat.search(body)
        if m:
            evidence.append(f"본문 역추적 일시에러 감지: '{m.group(0)}'")
            return f"[역추적:일시에러] {m.group(0)}", evidence

    for pat in CAP_OVERFLOW_PATTERNS:
        m = pat.search(body)
        if m:
            evidence.append(f"본문 역추적 대기상한 문구 감지: '{m.group(0)}'")
            return f"[역추적:대기상한] {m.group(0)}", evidence

    for pat in SPLIT_PATTERNS:
        m = pat.search(body)
        if m:
            evidence.append(f"본문 역추적 3회반납/끊김 감지: '{m.group(0)}'")
            return f"[역추적:3회반납] {m.group(0)}", evidence

    for pat in DEPENDENCY_PATTERNS:
        m = pat.search(body)
        if m:
            evidence.append(f"본문 역추적 선행의존 감지: '{m.group(0)}'")
            return f"[역추적:선행의존] {m.group(0)}", evidence

    if (queue_root / ".git").exists():
        try:
            proc = subprocess.run(
                ["git", "-C", str(queue_root), "log", "-n", "2", "--pretty=format:%s", "--", str(meta.path)],
                capture_output=True,
                text=True,
                timeout=1.0,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                msg = proc.stdout.strip().splitlines()[0]
                evidence.append(f"git log 역추적: {msg}")
                return f"[역추적:git] {msg}", evidence
        except Exception:
            pass

    evidence.append("본문/git 역추적 결과 명확한 보류 사유 미발견 -> 안전망 수동확인")
    return "미확정(역추적 실패)", evidence


# =============================================================================
# 7. 핵심 분류 엔진 (엄격한 우선순위 게이트)
# =============================================================================

def is_reason_empty(reason: str) -> bool:
    s = reason.strip()
    if not s:
        return True
    return any(p.search(s) for p in EMPTY_REASON_PATTERNS)


def classify_ticket(
    meta: TicketMeta,
    idx: Dict[str, object],
    today: dt.date,
    queue_root: Path,
) -> TriageDecision:
    evidence: List[str] = []
    done_ids: Set[str] = idx["done_ids"]  # type: ignore
    done_exact_titles: Dict[str, str] = idx["done_exact_titles"]  # type: ignore
    done_superseded_refs: Dict[str, str] = idx["done_superseded_refs"]  # type: ignore
    active_ids: Set[str] = idx["active_ids"]  # type: ignore
    referenced_parents: Set[str] = idx["referenced_parents"]  # type: ignore

    if not meta.is_markdown:
        return TriageDecision(
            filename=meta.filename,
            ticket_id=meta.ticket_id,
            project=meta.project,
            priority_rank=meta.priority_rank,
            original_reason=meta.hold_reason or "(비-MD 파일)",
            traced_reason="비-마크다운 보조/유령 파일",
            bucket=B5_MANUAL,
            target_dir=DIR_HOLD,
            confidence="HIGH",
            evidence=["확장자가 .md가 아님 — 참조 깨짐 방지를 위해 자동 이동 차단"],
            action="MANUAL_REVIEW",
        )

    header_only = f"{meta.filename}\n{meta.hold_reason}"
    combined_header_and_body = f"{meta.filename}\n{meta.hold_reason}\n{meta.raw_text}"

    # [0순위] 절대 보호 화이트리스트
    # '승인 대기/사용자 승인/지우님 승인' 일반 단어는 본문 로그에도 자주 등장하므로,
    # 제목 또는 hold_reason 에 명시된 경우에만 보호하고 시험/지시/우산/리드레이는 본문 포함 보호한다.
    for pat in PROTECTED_PATTERNS:
        is_approval_word = ("승인" in pat.pattern)
        target_text = header_only if is_approval_word else combined_header_and_body
        m = pat.search(target_text)
        if m:
            evidence.append(f"화이트리스트 보호 규칙 매칭: '{m.group(0)}'")
            return TriageDecision(
                filename=meta.filename,
                ticket_id=meta.ticket_id,
                project=meta.project,
                priority_rank=meta.priority_rank,
                original_reason=meta.hold_reason or "(본문 명시)",
                traced_reason=meta.hold_reason or f"보호키워드({m.group(0)})",
                bucket=B1_PROTECTED,
                target_dir=DIR_HOLD,
                confidence="HIGH",
                evidence=evidence,
                action="KEEP_HOLD",
            )

    if meta.review_after:
        try:
            review_dt = dt.date.fromisoformat(meta.review_after)
            if review_dt > today:
                evidence.append(f"미래 재검토 일자 보호: {meta.review_after} > {today.isoformat()}")
                return TriageDecision(
                    filename=meta.filename,
                    ticket_id=meta.ticket_id,
                    project=meta.project,
                    priority_rank=meta.priority_rank,
                    original_reason=meta.hold_reason or f"재검토 예정({meta.review_after})",
                    traced_reason=f"미래 재검토 예정({meta.review_after})",
                    bucket=B1_PROTECTED,
                    target_dir=DIR_HOLD,
                    confidence="HIGH",
                    evidence=evidence,
                    action="KEEP_HOLD",
                )
        except ValueError:
            pass

    if meta.ticket_id and meta.ticket_id in referenced_parents:
        evidence.append(f"활성 자식 티켓이 parent_id={meta.ticket_id}를 참조 중 (우산 티켓 보호)")
        return TriageDecision(
            filename=meta.filename,
            ticket_id=meta.ticket_id,
            project=meta.project,
            priority_rank=meta.priority_rank,
            original_reason=meta.hold_reason or "부모 우산 티켓",
            traced_reason="활성 자식 티켓 보유 부모 티켓",
            bucket=B1_PROTECTED,
            target_dir=DIR_HOLD,
            confidence="HIGH",
            evidence=evidence,
            action="KEEP_HOLD",
        )

    traced_reason = meta.hold_reason
    if is_reason_empty(meta.hold_reason):
        traced_reason, trace_ev = reverse_trace_empty_reason(meta, queue_root)
        evidence.extend(trace_ev)
        if traced_reason.startswith("[역추적:보호]"):
            return TriageDecision(
                filename=meta.filename,
                ticket_id=meta.ticket_id,
                project=meta.project,
                priority_rank=meta.priority_rank,
                original_reason=meta.hold_reason or "(미기록)",
                traced_reason=traced_reason,
                bucket=B1_PROTECTED,
                target_dir=DIR_HOLD,
                confidence="HIGH",
                evidence=evidence,
                action="KEEP_HOLD",
            )

    is_core_bug_guard = (
        meta.project in ("기가팩토리_코어", "협업관제_큐구조")
        and any(p.search(combined_header_and_body) for p in CORE_BUG_GUARD_PATTERNS)
    )

    # [1순위] 완료함 정확 일치 / 명시적 흡수·대체
    norm_title, _ = normalize_title_tokens(meta.filename)
    archive_reason = None

    if meta.ticket_id and meta.ticket_id in done_ids:
        archive_reason = f"동일 티켓 ID({meta.ticket_id})가 완료/에 이미 존재"
    elif meta.ticket_id and meta.ticket_id in done_superseded_refs:
        archive_reason = f"완료 티켓({done_superseded_refs[meta.ticket_id]})이 {meta.ticket_id}를 명시적으로 대체/흡수함"
    elif len(norm_title) >= 8 and norm_title in done_exact_titles and not is_core_bug_guard:
        archive_reason = f"정규화 제목이 완료 티켓({done_exact_titles[norm_title]})과 100% 일치"
    elif meta.ticket_id and meta.ticket_id in active_ids:
        archive_reason = f"동일 티켓 ID({meta.ticket_id})가 이미 대기/ 또는 진행중/에 활성 존재(중복 사본)"

    if archive_reason:
        if is_core_bug_guard and not (meta.ticket_id and (meta.ticket_id in done_ids or meta.ticket_id in done_superseded_refs)):
            evidence.append(f"코어/큐 버그 제안 가드 발동 — 코드 반영 여부 수동 확인 필요 ({archive_reason})")
            return TriageDecision(
                filename=meta.filename,
                ticket_id=meta.ticket_id,
                project=meta.project,
                priority_rank=meta.priority_rank,
                original_reason=meta.hold_reason or "(미기록)",
                traced_reason=traced_reason,
                bucket=B5_MANUAL,
                target_dir=DIR_HOLD,
                confidence="MEDIUM",
                evidence=evidence,
                action="MANUAL_REVIEW",
            )
        evidence.append(archive_reason)
        return TriageDecision(
            filename=meta.filename,
            ticket_id=meta.ticket_id,
            project=meta.project,
            priority_rank=meta.priority_rank,
            original_reason=meta.hold_reason or "(미기록)",
            traced_reason=traced_reason,
            bucket=B2_ARCHIVE,
            target_dir=DIR_ARCHIVE,
            confidence="HIGH",
            evidence=evidence,
            action="MOVE_ARCHIVE",
        )

    # [2순위] 일시 API 에러(429 등) 또는 대기상한 초과
    check_text = f"{meta.hold_reason}\n{traced_reason}"
    for pat in TRANSIENT_ERROR_PATTERNS:
        m = pat.search(check_text)
        if m:
            evidence.append(f"일시 인프라/일꾼 에러({m.group(0)})로 오분류된 보류 -> 즉시 복귀 대상")
            return TriageDecision(
                filename=meta.filename,
                ticket_id=meta.ticket_id,
                project=meta.project,
                priority_rank=meta.priority_rank,
                original_reason=meta.hold_reason or "(미기록)",
                traced_reason=traced_reason,
                bucket=B3_RESUME,
                target_dir=DIR_READY,
                confidence="HIGH",
                evidence=evidence,
                action="MOVE_READY",
            )

    for pat in CAP_OVERFLOW_PATTERNS:
        m = pat.search(check_text)
        if m:
            evidence.append(f"큐 상한 초과/문 닫힘({m.group(0)})으로 밀린 실행 가능 티켓 -> 슬롯 우선 복귀")
            return TriageDecision(
                filename=meta.filename,
                ticket_id=meta.ticket_id,
                project=meta.project,
                priority_rank=meta.priority_rank,
                original_reason=meta.hold_reason or "(미기록)",
                traced_reason=traced_reason,
                bucket=B3_RESUME,
                target_dir=DIR_READY,
                confidence="HIGH",
                evidence=evidence,
                action="MOVE_READY",
            )

    # [3순위] 3회 반납/30분 끊김 또는 선행 미완료
    if any(p.search(check_text) for p in SPLIT_PATTERNS):
        if any(p.search(meta.raw_text) for p in TRANSIENT_ERROR_PATTERNS):
            evidence.append("3회 끊김 사유이나 본문에 429/일시에러 로그 존재 -> 쪼개기 대신 즉시 복귀")
            return TriageDecision(
                filename=meta.filename,
                ticket_id=meta.ticket_id,
                project=meta.project,
                priority_rank=meta.priority_rank,
                original_reason=meta.hold_reason,
                traced_reason="일시에러 기인 반납(복귀)",
                bucket=B3_RESUME,
                target_dir=DIR_READY,
                confidence="MEDIUM",
                evidence=evidence,
                action="MOVE_READY",
            )
        evidence.append(f"3회 반납/30분 끊김 (본문 {meta.line_count}줄) -> 2~3개 하위 티켓 분할 필요")
        return TriageDecision(
            filename=meta.filename,
            ticket_id=meta.ticket_id,
            project=meta.project,
            priority_rank=meta.priority_rank,
            original_reason=meta.hold_reason,
            traced_reason=traced_reason,
            bucket=B4_SPLIT,
            target_dir=DIR_HOLD,
            confidence="HIGH",
            evidence=evidence,
            action="KEEP_SPLIT",
        )

    if any(p.search(check_text) for p in DEPENDENCY_PATTERNS) or meta.depends_on:
        if meta.depends_on and all(dep in done_ids for dep in meta.depends_on):
            evidence.append(f"모든 선행 티켓({', '.join(meta.depends_on)})이 완료/에 존재 -> 자동 복귀 승격")
            return TriageDecision(
                filename=meta.filename,
                ticket_id=meta.ticket_id,
                project=meta.project,
                priority_rank=meta.priority_rank,
                original_reason=meta.hold_reason,
                traced_reason="선행 완료 확인(자동 승격)",
                bucket=B3_RESUME,
                target_dir=DIR_READY,
                confidence="HIGH",
                evidence=evidence,
                action="MOVE_READY",
            )
        unresolved = [d for d in meta.depends_on if d not in done_ids]
        evidence.append(f"선행 조건 미충족 (미완료 ID: {', '.join(unresolved) if unresolved else '미명시'})")
        return TriageDecision(
            filename=meta.filename,
            ticket_id=meta.ticket_id,
            project=meta.project,
            priority_rank=meta.priority_rank,
            original_reason=meta.hold_reason,
            traced_reason=traced_reason,
            bucket=B4_SPLIT,
            target_dir=DIR_HOLD,
            confidence="HIGH",
            evidence=evidence,
            action="KEEP_SPLIT",
        )

    # [4순위] 미확정 안전망
    if is_core_bug_guard:
        evidence.append("코어/큐 버그 제안 — 실제 코드 패치 여부 확인 필요")
    else:
        evidence.append("자동 분류 조건 미충족 -> 오폐기 방지를 위해 수동 검토 안전망으로 격리")

    return TriageDecision(
        filename=meta.filename,
        ticket_id=meta.ticket_id,
        project=meta.project,
        priority_rank=meta.priority_rank,
        original_reason=meta.hold_reason or "(미기록)",
        traced_reason=traced_reason or "(미확정)",
        bucket=B5_MANUAL,
        target_dir=DIR_HOLD,
        confidence="LOW",
        evidence=evidence,
        action="MANUAL_REVIEW",
    )


# =============================================================================
# 8. 스로틀링 배치 계획 (대기/ 상한 45건 준수 -> 초과분 제안함/ 이관)
# =============================================================================

def apply_ready_cap_throttling(decisions: List[TriageDecision], current_ready_count: int, max_ready: int) -> None:
    available_slots = max(0, max_ready - current_ready_count)
    resume_list = [d for d in decisions if d.bucket == B3_RESUME]
    resume_list.sort(key=lambda d: (d.priority_rank, d.filename))

    for i, d in enumerate(resume_list):
        if i < available_slots:
            d.target_dir = DIR_READY
            d.action = "MOVE_READY"
            d.evidence.append(f"대기/ 여유 슬롯 배정 ({i + 1}/{available_slots}, 현재 대기 {current_ready_count}/{max_ready})")
        else:
            d.target_dir = DIR_PROPOSAL
            d.action = "MOVE_PROPOSAL"
            d.evidence.append(
                f"대기/ 상한({max_ready}) 보호를 위해 제안함/으로 이관 (재보류 핑퐁 차단, Low Watermark 도달 시 자동 승격)"
            )


# =============================================================================
# 9. 실행(--apply) & 원클릭 롤백(--rollback) — 삭제 0건 보장
# =============================================================================

def safe_move_no_delete(src: Path, dst_dir: Path) -> Path:
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / src.name
    if dst.exists():
        ts = dt.datetime.now().strftime("%H%M%S")
        dst = dst_dir / f"{src.stem}__dup_{ts}{src.suffix}"
    shutil.move(str(src), str(dst))
    return dst


def execute_apply(
    queue_root: Path,
    decisions: List[TriageDecision],
    manifest_dir: Path,
    today: dt.date,
) -> Tuple[Path, int]:
    manifest_dir.mkdir(parents=True, exist_ok=True)
    ts = dt.datetime.now().strftime("%Y%m%d_%H%M%S")
    manifest_path = manifest_dir / f"triage_{ts}.jsonl"
    month_tag = today.strftime("%Y-%m")
    hold_dir = queue_root / DIR_HOLD
    moved_count = 0

    with open(manifest_path, "w", encoding="utf-8") as mf:
        for d in decisions:
            if d.action not in ("MOVE_ARCHIVE", "MOVE_READY", "MOVE_PROPOSAL"):
                continue
            src = hold_dir / d.filename
            if not src.exists():
                continue

            if d.action == "MOVE_ARCHIVE":
                dst_dir = queue_root / DIR_ARCHIVE / month_tag
            elif d.action == "MOVE_READY":
                dst_dir = queue_root / DIR_READY
            else:
                dst_dir = queue_root / DIR_PROPOSAL

            dst = safe_move_no_delete(src, dst_dir)
            moved_count += 1
            record = {
                "timestamp": dt.datetime.now().isoformat(timespec="seconds"),
                "action": d.action,
                "bucket": d.bucket,
                "src": str(src),
                "dst": str(dst),
                "evidence": d.evidence,
            }
            mf.write(json.dumps(record, ensure_ascii=False) + "\n")

    return manifest_path, moved_count


def execute_rollback(manifest_path: Path) -> Tuple[int, int]:
    if not manifest_path.exists():
        raise FileNotFoundError(f"매니페스트 파일 없음: {manifest_path}")

    lines = manifest_path.read_text(encoding="utf-8").splitlines()
    restored = 0
    skipped = 0
    for line in reversed(lines):
        if not line.strip():
            continue
        rec = json.loads(line)
        src = Path(rec["src"])
        dst = Path(rec["dst"])
        if dst.exists() and not src.exists():
            src.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(dst), str(src))
            restored += 1
        else:
            skipped += 1
    return restored, skipped


# =============================================================================
# 10. Markdown 리포트 생성기 & CLI 엔트리포인트
# =============================================================================

def render_markdown_report(
    decisions: List[TriageDecision],
    mode: str,
    current_ready: int,
    max_ready: int,
    manifest_path: Optional[Path] = None,
) -> str:
    counts: Dict[str, int] = {B1_PROTECTED: 0, B2_ARCHIVE: 0, B3_RESUME: 0, B4_SPLIT: 0, B5_MANUAL: 0}
    action_counts: Dict[str, int] = {}
    for d in decisions:
        counts[d.bucket] = counts.get(d.bucket, 0) + 1
        action_counts[d.action] = action_counts.get(d.action, 0) + 1

    total = len(decisions)
    lines = [
        f"# 보류함 0토큰 분류 리포트 ({mode.upper()})",
        f"- 실행 시각: {dt.datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
        f"- 전체 대상: {total}건 | 현재 대기/: {current_ready}/{max_ready}건",
        f"- 삭제 건수: **0건** (만료/중복은 모두 `{DIR_ARCHIVE}/` 이동)",
    ]
    if manifest_path:
        lines.append(f"- 롤백 매니페스트: `{manifest_path}`")
    lines.append("")
    lines.append("## 버킷별 집계")
    lines.append("| 버킷 | 건수 | 비율 | 조치 |")
    lines.append("|---|---:|---:|---|")
    bucket_desc = {
        B1_PROTECTED: "보류/ 절대 보호 유지",
        B2_ARCHIVE: "보관_만료/YYYY-MM/ 이동 (삭제 0건)",
        B3_RESUME: f"대기/ 복귀 ({action_counts.get('MOVE_READY', 0)}건) + 제안함/ 이관 ({action_counts.get('MOVE_PROPOSAL', 0)}건)",
        B4_SPLIT: "보류/ 유지 + 쪼개기/선행해소 대상",
        B5_MANUAL: "보류/ 유지 + 수동 검토 안전망",
    }
    for b in (B1_PROTECTED, B2_ARCHIVE, B3_RESUME, B4_SPLIT, B5_MANUAL):
        c = counts.get(b, 0)
        pct = (c / total * 100.0) if total else 0.0
        lines.append(f"| `{b}` | {c} | {pct:.1f}% | {bucket_desc[b]} |")

    lines.append("")
    lines.append("## 상세 분류 내역 (상위 30건 미리보기)")
    lines.append("| 파일명 | 버킷 | 조치 | 핵심 근거 |")
    lines.append("|---|---|---|---|")
    for d in decisions[:30]:
        ev = "; ".join(d.evidence[:2]).replace("|", "/")
        lines.append(f"| `{d.filename}` | `{d.bucket}` | `{d.action}` | {ev} |")

    return "\n".join(lines) + "\n"



# 261221-PROP-PULL1: 제안함 -> 대기 Low Watermark(35건) 자동 Pull 승격 및 14일 TTL 만료 이관
def prop_pull_from_proposal(
    queue_root: Path,
    today: dt.date,
    low_watermark: int = 35,
    max_ready: int = 45,
    ttl_days: int = 14,
    apply: bool = False,
    manifest_dir: Optional[Path] = None,
) -> Dict[str, object]:
    if os.environ.get("PROP_PULL_V1", "1").strip() == "0":
        return {"ok": True, "skipped": "PROP_PULL_V1=0", "expired": [], "promoted": []}
    ready_dir = queue_root / DIR_READY
    prop_dir = queue_root / "제안함"
    arch_dir = queue_root / DIR_ARCHIVE / today.strftime("%Y-%m")
    cur_ready = len(list(ready_dir.glob("*.md"))) if ready_dir.exists() else 0
    if not prop_dir.exists():
        return {"ok": True, "current_ready": cur_ready, "expired": [], "promoted": []}

    expired: List[str] = []
    candidates: List[Tuple[int, str, Path]] = []
    for p in sorted(prop_dir.glob("*.md")):
        txt = ""
        try:
            txt = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            pass
        p_rank = parse_priority(txt)
        is_pin = ("pin: true" in txt.lower()) or ("pinned" in txt.lower()) or ("#pin" in txt.lower()) or ("pin" in p.name.lower())
        try:
            mtime_d = dt.date.fromtimestamp(p.stat().st_mtime)
            age_days = max(0, (today - mtime_d).days)
        except Exception:
            age_days = 0
        if age_days >= ttl_days and not is_pin:
            expired.append(p.name)
            if apply:
                safe_move_no_delete(p, arch_dir)
            continue
        score = (3 - min(3, max(0, p_rank))) * 100 + min(age_days * 5, 50)
        candidates.append((score, p.name, p))

    promoted: List[Tuple[str, int]] = []
    if cur_ready <= low_watermark and max_ready > cur_ready:
        slots = max_ready - cur_ready
        candidates.sort(key=lambda x: (-x[0], x[1]))
        for score, name, p in candidates[:slots]:
            promoted.append((name, score))
            if apply:
                safe_move_no_delete(p, ready_dir)

    if apply and manifest_dir and (expired or promoted):
        manifest_dir.mkdir(parents=True, exist_ok=True)
        mp = manifest_dir / f"prop_pull_{dt.datetime.now().strftime('%Y%m%d_%H%M%S')}.jsonl"
        with open(mp, "w", encoding="utf-8") as mf:
            for fn in expired:
                mf.write(json.dumps({"action": "PROP_TTL_ARCHIVE", "file": fn}, ensure_ascii=False) + "\n")
            for fn, sc in promoted:
                mf.write(json.dumps({"action": "PROP_PULL_READY", "file": fn, "score": sc}, ensure_ascii=False) + "\n")

    return {
        "ok": True,
        "current_ready": cur_ready,
        "low_watermark": low_watermark,
        "max_ready": max_ready,
        "expired_count": len(expired),
        "promoted_count": len(promoted),
        "expired": expired,
        "promoted": promoted,
    }


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="N100 보류함 0토큰 자동 분류·재배치 스크립트")
    parser.add_argument("--queue-root", type=Path, default=DEFAULT_QUEUE_ROOT, help="백로그 큐 루트 경로")
    parser.add_argument("--state-dir", type=Path, default=DEFAULT_STATE_DIR, help="매니페스트/리포트 저장 경로")
    parser.add_argument("--max-ready", type=int, default=45, help="대기/ 최대 상한 (기본 45)")
    parser.add_argument("--today", type=str, default=dt.date.today().isoformat(), help="기준 날짜 (YYYY-MM-DD)")
    parser.add_argument("--report-out", type=Path, default=None, help="Markdown 리포트 출력 경로")
    parser.add_argument("--json-out", type=Path, default=None, help="JSON 상세 결과 출력 경로")

    mode_group = parser.add_mutually_exclusive_group(required=True)
    mode_group.add_argument("--dry-run", action="store_true", help="파일 이동 없이 분류 시뮬레이션 및 리포트만 출력")
    mode_group.add_argument("--apply", action="store_true", help="실제 파일 이동 수행 (삭제 0건, 매니페스트 기록)")
    mode_group.add_argument("--rollback", type=Path, metavar="MANIFEST", help="지정 매니페스트 기반 100%% 원복")

    args = parser.parse_args(argv)

    if args.rollback:
        with DualLock():
            restored, skipped = execute_rollback(args.rollback)
        print(f"[ROLLBACK 완료] 복구={restored}건, 건너뜀={skipped}건 (manifest={args.rollback})")
        return 0

    kill_reason = check_kill_switch()
    if kill_reason:
        print(f"[HOLD_TRIAGE OFF] {kill_reason}", file=sys.stderr)
        return 2

    today = dt.date.fromisoformat(args.today)
    hold_dir = args.queue_root / DIR_HOLD
    ready_dir = args.queue_root / DIR_READY

    if not hold_dir.exists():
        print(f"[ERROR] 보류 디렉토리 없음: {hold_dir}", file=sys.stderr)
        return 1

    with DualLock():
        idx = build_queue_index(args.queue_root)
        current_ready = len(list(ready_dir.glob("*.md"))) if ready_dir.exists() else 0

        entries = sorted(p for p in hold_dir.iterdir() if p.is_file())
        decisions: List[TriageDecision] = []
        for entry in entries:
            meta = extract_ticket_meta(entry)
            decisions.append(classify_ticket(meta, idx, today, args.queue_root))

        apply_ready_cap_throttling(decisions, current_ready, args.max_ready)

        manifest_path: Optional[Path] = None
        if args.apply:
            manifest_path, moved = execute_apply(args.queue_root, decisions, args.state_dir, today)
            print(f"[APPLY 완료] 이동={moved}건, 삭제=0건, 매니페스트={manifest_path}")
        else:
            print(f"[DRY-RUN 완료] 분석={len(decisions)}건 (실제 파일 이동 없음)")

        pull_res = prop_pull_from_proposal(
            queue_root=args.queue_root,
            today=today,
            low_watermark=35,
            max_ready=args.max_ready,
            ttl_days=14,
            apply=args.apply,
            manifest_dir=args.state_dir,
        )
        print(f"[PROP-PULL] ready={pull_res.get('current_ready')} promoted={pull_res.get('promoted_count', 0)} expired={pull_res.get('expired_count', 0)}")

        report_md = render_markdown_report(
            decisions=decisions,
            mode="apply" if args.apply else "dry-run",
            current_ready=current_ready,
            max_ready=args.max_ready,
            manifest_path=manifest_path,
        )

        if args.report_out:
            args.report_out.parent.mkdir(parents=True, exist_ok=True)
            args.report_out.write_text(report_md, encoding="utf-8")
        else:
            print(report_md)

        if args.json_out:
            args.json_out.parent.mkdir(parents=True, exist_ok=True)
            args.json_out.write_text(
                json.dumps([asdict(d) for d in decisions], ensure_ascii=False, indent=2),
                encoding="utf-8",
            )

    return 0


if __name__ == "__main__":
    sys.exit(main())
