#!/usr/bin/env python3
"""auto_unified_pickup_0tok.py — 04·08 통합 폐루프 0토큰 실행기 (270102-133).

하는 일 (새 데몬 0개 · 삭제 0 · 1초 롤백):
  1) 04 외부기술 흡수 폐루프 (CLOSED_LOOP_04_V1=1, 롤백=0):
     구글 드라이브 '헤르메스 프로젝트/05_시스템/공동수거함' 자동 수거(sha256 중복 차단)
     -> 0토큰 가치판단(아내/부부 신규 개발 금지 경계 · 시크릿 차단 · 잡음 제거)
     -> 검증(UTF-8/비어있지 않음/시크릿 없음/기존 스킬 존재)
     -> 기존 스킬 반영(이미 반영 확인 또는 안전한 초안 스테이징, 옵트인 --apply-skills 시 백업 후 멱등 반영)
     -> 실사용 추적(skill_usage.json · skill_router_entry_receipts.jsonl 실측 대조)
     -> 영수증 기록(~/.hermes/state/skill_absorption_receipts.jsonl)
  2) 08 앱 실화면 측정->설계->수정->재측정 순환 연결 (CLOSED_LOOP_08_V1=1, 롤백=0):
     실화면 측정(ui_audit_5apps_0tok_latest · closed_loop_state · meta-loop-qa · ui_bug_scan + 라이브 HTTP 프로브, 옵트인 --remeasure-5apps)
     -> 설계 처방 생성(본인 앱만 대상, 공부방·아내·부부 신규 개발은 경계 제외 고정)
     -> 수정 연결(큐 대기·진행중·완료 티켓 읽기전용 대조, 감사 이후 완료된 수리 건 재측정 권고)
     -> 재측정 전/후 비교(baseline 및 history 대비 개선·회귀 판정)
     -> 영수증 기록(~/.hermes/state/ui_screen_closed_loop_latest.json · history.jsonl)
  3) 통합 영수증(~/.hermes/state/closed_loop_04_08_latest.json) 및 #총괄 보고(--report-hq).

롤백(1초):
  - AUTO_UNIFIED_PICKUP_V1=0 또는 ENV=0 : 전체 즉시 종료(rc=0)
  - CLOSED_LOOP_04_V1=0 : 04 외부기술 흡수·스킬화·실사용 단계만 끄기
  - CLOSED_LOOP_08_V1=0 : 08 실화면 측정·설계·수정·재측정 단계만 끄기
"""
from __future__ import annotations

import argparse
import fcntl
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from typing import Any

SCRIPTS_DIR = pathlib.Path("/home/fred9303/.hermes/scripts")
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

try:
    import team_bus  # type: ignore
except Exception:
    team_bus = None

try:
    import triage_token_guard  # type: ignore
except Exception:
    triage_token_guard = None

# ── 기존 상수 호환 유지 ──
REMOTE = "jiwoo:헤르메스 프로젝트/05_시스템/공동수거함"
NAS_DST = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함"
SEEN = "/home/fred9303/.hermes/state/auto_unified_pickup_seen.json"
SKIP_SUBSTR = ("_ASK_", "_TEST_ASK_", "ASK_GPRO_")
SKIP_ABSORB_SUBSTR = (*SKIP_SUBSTR, "ORDER_GPRO_")

# ── 경로 기본값 (테스트 시 base_hermes로 격리 교체 가능) ──
DEFAULT_HERMES = pathlib.Path(os.environ.get("HERMES_HOME") or "/home/fred9303/.hermes")
ABSORPTION_RECEIPTS_REL = pathlib.Path("state/skill_absorption_receipts.jsonl")
ABSORPTION_DRAFTS_REL = pathlib.Path("state/skill_absorption_drafts")
UI_LOOP_LATEST_REL = pathlib.Path("state/ui_screen_closed_loop_latest.json")
UI_LOOP_HISTORY_REL = pathlib.Path("state/ui_screen_closed_loop_history.jsonl")
UNIFIED_LATEST_REL = pathlib.Path("state/closed_loop_04_08_latest.json")

# ── 04 외부기술 흡수 상수 ──
MAX_SCAN_FILE_BYTES = 350_000  # 거대 지시보드(770KB) 등 비기술 덤프 제외
SKIP_LOCAL_NAMES = ("00_코덱스123_지시보드.txt", "CODEPACK_BASE_SHA_LIVE.json")
ABSORB_EXTENSIONS = (".md", ".txt")

# 아내/부부 신규 개발 금지 경계 (부정·금지 선언 문구는 오탐 방지)
_BOUNDARY_ENTITY_RE = re.compile(r"(아내|부부|와이프|신혼|커플|\bwife\b|\bcouple\b)", re.IGNORECASE)
_BOUNDARY_STUDY_NEW_RE = re.compile(r"(공부방|공부앱|study[-_ ]?v2|study[-_ ]?app)", re.IGNORECASE)
_BOUNDARY_DEV_INTENT_RE = re.compile(
    r"(신규\s*개발|새\s*기능|기능\s*추가|신규\s*앱|새\s*앱|앱\s*제작|신규\s*구축|신규\s*도입|신규\s*제안|"
    r"개발\s*제안|기능\s*개발|기능\s*구현|추가\s*개발|new\s+feature|build\s+app|new\s+dev)",
    re.IGNORECASE,
)
_BOUNDARY_NEGATION_RE = re.compile(
    r"(금지|무접촉|미접촉|제외|차단|건드리지|안\s*함|하지\s*않|중단|불가|동결|보호|no[-_ ]?new[-_ ]?dev|forbidden|prohibit|exclude)",
    re.IGNORECASE,
)

# 시크릿 유출 0토큰 차단 패턴 (발견 시 fail-closed, 원문 미기록)
_SECRET_PATTERNS = (
    ("openai_or_sk_key", re.compile(r"\bsk-[A-Za-z0-9_-]{20,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{30,}\b")),
    ("github_pat", re.compile(r"\bgh[pousr]_[A-Za-z0-9]{25,}\b")),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{16,}\b")),
    ("private_key_block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("aws_access_key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
)

# 고위험 민감 키워드 (--apply-skills 자동 반영 시 보류)
_SENSITIVE_APPLY_RE = re.compile(r"(영구\s*삭제|rm\s+-rf|결제|유료\s*구독|비밀번호|권한\s*변경|외부\s*발송)", re.IGNORECASE)

# 도메인 -> 기존 정규 스킬 매핑 보강 (새 스킬 생성 금지, 기존 스킬로만 수렴)
SKILL_DOMAIN_KEYWORDS: dict[str, tuple[str, ...]] = {
    "0token-cli-toolkit": (
        "bgrep", "rtk", "duckdb", "lychee", "rumdl", "hyperfine", "ast-grep",
        "0token", "0토큰", "cli", "sweep", "bench", "벤치", "ripgrep", "gitleaks",
    ),
    "zero-token-core": (
        "0토큰", "무토큰", "0원", "쿠키", "크롤", "증분", "0token", "cli", "벤치",
    ),
    "human-ui-design": (
        "프리모", "디자인", "ui", "ux", "화면", "레이아웃", "다크모드", "대비", "css",
        "모바일", "반응형", "redesign", "design", "4tabs", "collab", "360px", "390px", "버튼",
    ),
    "app-platform-core": (
        "앱", "pwa", "실기기", "웹앱", "패치", "대시보드", "홈앱", "음악앱", "교번",
    ),
    "app-html-safe-patch": (
        "html", "css", "template.html", "music.html", "shift.html", "invest", "안전 패치",
    ),
    "hermes-project-unified-flow": (
        "공동수거함", "3대장", "아스트라", "클로드", "코덱스", "제미나이", "claude", "codex",
        "병렬", "이관", "수거", "배분", "한도", "운영 규칙", "통합 운영",
    ),
    "knowledge-core": (
        "kg", "edges", "지식", "그래프", "pgvector", "임베딩", "rag", "색인", "검색",
        "원자재", "공급망", "노드", "node", "parts",
    ),
    "verify-core": (
        "검증", "문지기", "영수증", "완료", "dod", "교차", "감수", "반례", "테스트", "체크리스트",
    ),
    "improve-loop-core": (
        "폐루프", "복리", "청산", "개선", "큐병목", "소묶음", "부하제어", "선점", "배정",
    ),
    "root-cause-core": (
        "5why", "근본원인", "재발", "버그", "장애", "결함", "수리", "원인",
    ),
    "infra-ops-core": (
        "인프라", "타이머", "크론", "도커", "컨테이너", "로그", "systemd", "load", "부하",
    ),
    "security-core": (
        "보안", "시크릿", "gitleaks", "인증", "프라이버시", "격리", "권한",
    ),
    "model-proxy-core": (
        "프록시", "라우팅", "모델", "프로필", "토큰", "한도", "quota",
    ),
    "backup-restore-drill": (
        "백업", "복구", "복원", "rclone", "드라이브", "미러", "nas",
    ),
    "trading-core": (
        "투자", "차트", "매매", "etf", "주식", "국채", "포트폴리오",
    ),
    "youtube-core": (
        "유튜브", "youtube", "쇼츠", "영상", "자막", "캡처",
    ),
    "korean-write-core": (
        "한글", "윤문", "말투", "보고서", "쉬운 말",
    ),
}

# ── 08 실화면 순환 상수 ──
PERSONAL_LIVE_ROUTES: tuple[dict[str, str], ...] = (
    {"key": "home", "label": "홈", "route": "/", "file": "index.html"},
    {"key": "music", "label": "음악", "route": "/music-app", "file": "music.html"},
    {"key": "shift", "label": "교번", "route": "/shift-app", "file": "shift.html"},
    {"key": "invest", "label": "투자서재", "route": "/invest_library.html", "file": "invest_library.html"},
    {"key": "collab", "label": "협업관제", "route": "/collab", "file": "collab.html"},
)
BOUNDARY_LOCKED_APPS = frozenset({"study", "study-app", "study-v2", "공부", "공부방", "wife", "couple", "부부", "아내"})
LIVE_ERROR_MARKERS = ("Traceback (most recent call last)", "Internal Server Error", "502 Bad Gateway", "504 Gateway")


# ── 공통 유틸리티 (원자적 쓰기 · 잠금 · 플래그) ──
def _env_on(name: str, default: str = "1") -> bool:
    if os.environ.get("ENV", "1").strip().lower() in ("0", "false", "off", "no"):
        return False
    return os.environ.get(name, default).strip().lower() not in ("0", "false", "off", "no")


def pickup_enabled() -> bool:
    return _env_on("AUTO_UNIFIED_PICKUP_V1", "1")


def loop04_enabled() -> bool:
    return pickup_enabled() and _env_on("CLOSED_LOOP_04_V1", "1")


def loop08_enabled() -> bool:
    return pickup_enabled() and _env_on("CLOSED_LOOP_08_V1", "1")


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def sha256_file(fp: str | pathlib.Path) -> str:
    h = hashlib.sha256()
    with open(fp, "rb") as f:
        for ch in iter(lambda: f.read(65536), b""):
            h.update(ch)
    return h.hexdigest()


def _sha256_text(text: str) -> str:
    return hashlib.sha256((text or "").encode("utf-8", errors="ignore")).hexdigest()


def _atomic_write_json(path: pathlib.Path, obj: Any) -> tuple[bool, str | None]:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(obj, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        return True, None
    except OSError as exc:
        return False, str(exc)[:160]


def _atomic_write_text(path: pathlib.Path, text: str) -> tuple[bool, str | None]:
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
        return True, None
    except OSError as exc:
        return False, str(exc)[:160]


def _append_jsonl_locked(path: pathlib.Path, rows: list[dict[str, Any]]) -> tuple[int, str | None]:
    if not rows:
        return 0, None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        lock_fp = path.with_name(path.name + ".lock")
        with open(lock_fp, "a+", encoding="utf-8") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                with open(path, "a", encoding="utf-8") as fh:
                    for row in rows:
                        fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                    fh.flush()
                    os.fsync(fh.fileno())
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)
        return len(rows), None
    except OSError as exc:
        return 0, str(exc)[:160]


def _read_json_safe(path: pathlib.Path) -> tuple[Any, float | None, str | None]:
    if not path.exists():
        return None, None, "MISSING"
    try:
        st = path.stat()
        age_min = round(max(0.0, time.time() - st.st_mtime) / 60.0, 1)
        return json.loads(path.read_text(encoding="utf-8", errors="replace")), age_min, None
    except (OSError, json.JSONDecodeError, ValueError) as exc:
        return None, None, f"{type(exc).__name__}:{str(exc)[:100]}"


def _read_jsonl_safe(path: pathlib.Path, max_lines: int = 5000) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    rows: list[dict[str, Any]] = []
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return []
    for ln in lines[-max_lines:]:
        s = ln.strip()
        if not s:
            continue
        try:
            obj = json.loads(s)
            if isinstance(obj, dict):
                rows.append(obj)
        except json.JSONDecodeError:
            continue
    return rows


# ══════════════════════════════════════════════════════════════════════════════
# 04 폐루프: 드라이브 자동수거 -> 가치판단 -> 검증 -> 기존 스킬 반영 -> 실사용
# ══════════════════════════════════════════════════════════════════════════════
def check_wife_couple_boundary(text: str, filename: str = "") -> tuple[bool, str]:
    """아내/부부 신규 개발 금지 경계 판정. 금지 규칙 자체를 인용하는 문장은 오탐하지 않는다."""
    combined = f"{filename}\n{text or ''}"
    for raw_line in combined.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if _BOUNDARY_NEGATION_RE.search(line):
            continue
        has_entity = bool(_BOUNDARY_ENTITY_RE.search(line))
        has_study = bool(_BOUNDARY_STUDY_NEW_RE.search(line))
        has_dev = bool(_BOUNDARY_DEV_INTENT_RE.search(line))
        if has_entity and has_dev:
            return True, f"wife_couple_new_dev_blocked:{line[:80]}"
        if has_study and has_dev:
            return True, f"study_new_dev_blocked:{line[:80]}"
    return False, ""


def scan_secret_leak(text: str) -> list[str]:
    """0토큰 시크릿 패턴 탐지 (규칙 이름만 반환, 원문 절대 반환 금지)."""
    hits: list[str] = []
    for rule_name, rx in _SECRET_PATTERNS:
        if rx.search(text or ""):
            hits.append(rule_name)
    return hits


def _load_existing_skills(base_hermes: pathlib.Path) -> dict[str, dict[str, Any]]:
    """기존 정규 스킬 목록 로드(N100_SKILLS_INDEX.json + skills/*/SKILL.md). 통합 리다이렉트는 정규 대상으로 수렴."""
    skills: dict[str, dict[str, Any]] = {}
    skills_dir = base_hermes / "skills"
    idx_path = base_hermes / "state" / "N100_SKILLS_INDEX.json"
    idx_data, _, _ = _read_json_safe(idx_path)
    redirects: dict[str, str] = {}

    if isinstance(idx_data, dict):
        for entry in (idx_data.get("skills") or []):
            if not isinstance(entry, dict):
                continue
            folder = str(entry.get("folder") or entry.get("name") or "").strip()
            desc = str(entry.get("description") or "").strip()
            if not folder:
                continue
            if "(통합됨)" in desc:
                m = re.search(r"정본은\s+([A-Za-z0-9_-]+)/SKILL\.md", desc)
                if m:
                    redirects[folder] = m.group(1)
                continue
            md_path = skills_dir / folder / "SKILL.md"
            skills[folder] = {
                "folder": folder,
                "description": desc,
                "skill_md": md_path,
                "exists": md_path.is_file(),
                "sha8": entry.get("sha8") or "",
                "mtime": entry.get("mtime"),
            }

    if skills_dir.is_dir():
        for md in sorted(skills_dir.glob("*/SKILL.md")):
            folder = md.parent.name
            if folder in skills or folder in redirects:
                continue
            try:
                head = md.read_text(encoding="utf-8", errors="ignore")[:500]
            except OSError:
                continue
            if "(통합됨)" in head:
                continue
            skills[folder] = {
                "folder": folder,
                "description": re.sub(r"\s+", " ", head)[:200],
                "skill_md": md,
                "exists": True,
                "sha8": "",
                "mtime": int(md.stat().st_mtime),
            }
    return skills


def _load_skill_redirects(base_hermes: pathlib.Path) -> dict[str, str]:
    """통합(리다이렉트) 스킬명 -> 정규 스킬 폴더 매핑을 읽는다."""
    redirects: dict[str, str] = {}
    idx_data, _, _ = _read_json_safe(base_hermes / "state" / "N100_SKILLS_INDEX.json")
    if isinstance(idx_data, dict):
        for entry in (idx_data.get("skills") or []):
            if not isinstance(entry, dict):
                continue
            folder = str(entry.get("folder") or entry.get("name") or "").strip()
            desc = str(entry.get("description") or "").strip()
            if folder and "(통합됨)" in desc:
                m = re.search(r"정본은\s+([A-Za-z0-9_-]+)/SKILL\.md", desc)
                if m:
                    redirects[folder] = m.group(1)
    return redirects


def _load_skill_usage_ledger(
    base_hermes: pathlib.Path,
    redirects: dict[str, str] | None = None,
) -> tuple[dict[str, dict[str, Any]], dict[str, int]]:
    """실사용 원장 로드: runtime/state/skill_usage.json(통합 리다이렉트 합산) + state/skill_router_entry_receipts.jsonl."""
    usage_map: dict[str, dict[str, Any]] = {}
    redir = redirects if redirects is not None else _load_skill_redirects(base_hermes)
    su_path = base_hermes / "runtime" / "state" / "skill_usage.json"
    su_data, _, _ = _read_json_safe(su_path)
    if isinstance(su_data, dict) and isinstance(su_data.get("skills"), dict):
        for k, v in su_data["skills"].items():
            if not isinstance(v, dict):
                continue
            canon = redir.get(str(k), str(k))
            used_ok = int(v.get("used_success_count") or 0)
            views = int(v.get("view_count") or 0)
            last_at = str(v.get("last_used_success_at") or v.get("last_used_at") or v.get("last_viewed_at") or "")
            prev = usage_map.get(canon)
            if prev is None:
                usage_map[canon] = {
                    "used_success_count": used_ok,
                    "view_count": views,
                    "total_count": used_ok + views,
                    "last_used_at": last_at,
                    "source": "skill_usage.json",
                }
            else:
                prev["used_success_count"] += used_ok
                prev["view_count"] += views
                prev["total_count"] += used_ok + views
                if last_at and last_at > str(prev.get("last_used_at") or ""):
                    prev["last_used_at"] = last_at

    router_hits: dict[str, int] = {}
    sr_rows = _read_jsonl_safe(base_hermes / "state" / "skill_router_entry_receipts.jsonl", max_lines=2000)
    for r in sr_rows:
        for nm in (r.get("parts_top") or []):
            s = str(nm or "")
            if s:
                cs = redir.get(s, s)
                router_hits[cs] = router_hits.get(cs, 0) + 1
        sk = str(r.get("skill") or r.get("matched_skill") or "").strip()
        if sk:
            csk = redir.get(sk, sk)
            router_hits[csk] = router_hits.get(csk, 0) + 1
    return usage_map, router_hits


def _extract_doc_anchors(filename: str, text: str) -> list[str]:
    """문서에서 검증·매칭에 쓸 대표 기술 키워드/제목 앵커를 0토큰으로 추출."""
    anchors: list[str] = []
    seen: set[str] = set()
    stem = re.sub(r"\.(md|txt)$", "", filename, flags=re.IGNORECASE)
    stem = re.sub(r"\.(md|txt)$", "", stem, flags=re.IGNORECASE)
    for tok in re.findall(r"[A-Za-z][A-Za-z0-9_-]{2,}|[가-힣]{2,}", stem):
        low = tok.lower()
        if low in ("reply", "ask", "gpro", "270102", "270101", "제미나이", "아스트라", "클로드", "통합", "md", "txt"):
            continue
        if low not in seen:
            seen.add(low)
            anchors.append(low)

    # 주요 영문 도구·규칙·환경변수 식별자 및 한글 핵심어
    body_head = (text or "")[:12000]
    for tok in re.findall(r"\b[A-Za-z][A-Za-z0-9_-]{3,28}\b", body_head):
        low = tok.lower()
        if low in (
            "http", "https", "true", "false", "none", "null", "json", "utf-8",
            "file", "path", "line", "test", "pass", "fail", "note", "info", "md",
        ):
            continue
        if low not in seen:
            seen.add(low)
            anchors.append(low)
            if len(anchors) >= 24:
                break
    return anchors


def _match_existing_skills(filename: str, text: str, skills: dict[str, dict[str, Any]]) -> list[dict[str, Any]]:
    """외부 기술 문서를 기존 정규 스킬과 0토큰 매칭하여 상위 후보를 반환한다."""
    hay = f"{filename}\n{(text or '')[:10000]}".lower()
    fname_low = filename.lower()
    scored: list[dict[str, Any]] = []

    for folder, meta in skills.items():
        if not meta.get("exists"):
            continue
        score = 0
        matched_terms: list[str] = []

        # 1) 도메인 핵심어 매칭
        for kw in SKILL_DOMAIN_KEYWORDS.get(folder, ()):
            kw_low = kw.lower()
            if kw_low in fname_low:
                score += 14
                matched_terms.append(kw)
            elif kw_low in hay:
                score += 7
                matched_terms.append(kw)

        # 2) 스킬 설명 내 동적 토큰 매칭 (신규 스킬 자동 대응)
        desc_tokens = re.findall(r"[A-Za-z][A-Za-z0-9_-]{3,}|[가-힣]{2,}", meta.get("description") or "")
        dyn_hits = 0
        for dt in set(t.lower() for t in desc_tokens):
            if dt in ("정본", "통합", "단일", "공용", "스킬", "기준", "작업", "관리", "자동", "원칙"):
                continue
            if dt in hay:
                dyn_hits += 1
                if dt not in matched_terms and len(matched_terms) < 10:
                    matched_terms.append(dt)
        score += min(24, dyn_hits * 3)

        if folder.lower() in hay:
            score += 20
            matched_terms.append(folder)

        if score >= 14:
            scored.append({
                "skill": folder,
                "score": score,
                "matched_terms": matched_terms[:8],
                "skill_md": str(meta["skill_md"]),
            })

    scored.sort(key=lambda x: (-x["score"], x["skill"]))
    return scored[:3]


def _extract_takeaways(text: str, max_bullets: int = 4, max_chars: int = 560) -> list[str]:
    """문서에서 기존 스킬에 붙일 핵심 규칙·요점 3~4줄을 0토큰으로 추출."""
    bullets: list[str] = []
    seen: set[str] = set()
    for raw in (text or "").splitlines():
        s = raw.strip()
        if not s or len(s) < 16:
            continue
        if s.startswith(("---", "|", "```", "http://", "https://")):
            continue
        is_struct = bool(re.match(r"^(#{1,3}\s+|[-*•]\s+|\d+[.)]\s+)", s))
        if not is_struct:
            continue
        clean = re.sub(r"^(#{1,3}\s+|[-*•]\s+|\d+[.)]\s+)", "", s).strip()
        clean = re.sub(r"[`*_]{1,2}", "", clean).strip()
        if len(clean) < 14 or len(clean) > 150:
            continue
        if any(w in clean for w in ("작성 시각", "작성 기준일", "업로드 위치", "REQ_ID")):
            continue
        if clean not in seen:
            seen.add(clean)
            bullets.append(clean)
            if len(bullets) >= max_bullets or sum(len(b) for b in bullets) >= max_chars:
                break
    return bullets


def _check_skill_reflection(skill_md_path: pathlib.Path, doc_sha8: str,
                            matched_terms: list[str], anchors: list[str]) -> tuple[bool, str, float]:
    """기존 SKILL.md 본문에 해당 외부기술의 앵커·마커가 이미 반영되어 있는지 실측 확인."""
    try:
        sk_text = skill_md_path.read_text(encoding="utf-8", errors="ignore").lower()
    except OSError:
        return False, "UNREADABLE_SKILL", 0.0
    if f"absorbed:sha8:{doc_sha8}" in sk_text:
        return True, "APPLIED_MARKER_VERIFIED", 1.0
    probe_terms = [t.lower() for t in (matched_terms + anchors[:8]) if len(t) >= 2]
    uniq_terms: list[str] = []
    for t in probe_terms:
        if t not in uniq_terms:
            uniq_terms.append(t)
    if not uniq_terms:
        return False, "NO_TERMS", 0.0
    hits = sum(1 for t in uniq_terms if t in sk_text)
    ratio = round(hits / len(uniq_terms), 3)
    if hits >= 3 and ratio >= 0.45:
        return True, "VERIFIED_EXISTING_SKILL_COVERAGE", ratio
    return False, "NOT_YET_IN_SKILL", ratio


def _apply_skill_reflection_safe(
    skill_md_path: pathlib.Path,
    backup_dir: pathlib.Path,
    doc_name: str,
    doc_sha8: str,
    takeaways: list[str],
) -> tuple[bool, str, str | None]:
    """--apply-skills 명시 호출 시에만 백업 후 기존 SKILL.md 끝에 멱등 반영."""
    if not skill_md_path.is_file():
        return False, "SKILL_MISSING", None
    if not os.access(skill_md_path, os.W_OK):
        return False, "SKILL_READONLY_LOCKED", None
    body_preview = "\n".join(takeaways)
    if _SENSITIVE_APPLY_RE.search(body_preview):
        return False, "SENSITIVE_KEYWORD_HOLD", None
    try:
        orig = skill_md_path.read_text(encoding="utf-8")
    except OSError as exc:
        return False, f"READ_ERR:{type(exc).__name__}", None

    marker = f"<!-- absorbed:sha8:{doc_sha8} -->"
    if marker in orig:
        return True, "ALREADY_APPLIED_IDEMPOTENT", None

    backup_dir.mkdir(parents=True, exist_ok=True)
    bak_fp = backup_dir / f"{skill_md_path.parent.name}_SKILL.md.bak_{time.strftime('%Y%m%d_%H%M%S')}"
    shutil.copy2(skill_md_path, bak_fp)

    block_lines = [
        "",
        f"## 외부기술 자동 흡수 반영 ({time.strftime('%Y-%m-%d')} · {doc_name})",
        marker,
    ]
    for b in (takeaways or [f"출처 문서 검증 반영: {doc_name}"]):
        block_lines.append(f"- {b}")
    new_text = orig.rstrip() + "\n" + "\n".join(block_lines) + "\n"
    ok_w, err_w = _atomic_write_text(skill_md_path, new_text)
    if not ok_w:
        return False, f"WRITE_ERR:{err_w}", str(bak_fp)

    # 반영 후 즉시 재읽기 검증
    try:
        check_txt = skill_md_path.read_text(encoding="utf-8")
        if marker in check_txt:
            return True, "APPLIED_TO_SKILL", str(bak_fp)
    except OSError:
        pass
    return False, "POST_VERIFY_FAILED", str(bak_fp)


def evaluate_external_doc(
    fp: pathlib.Path,
    skills: dict[str, dict[str, Any]],
    usage_map: dict[str, dict[str, Any]],
    router_hits: dict[str, int],
    drafts_dir: pathlib.Path,
    backup_dir: pathlib.Path,
    apply_skills: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """단일 외부 수거 문서에 대해 04 파이프라인(가치판단->검증->기존스킬반영->실사용)을 실행한다."""
    name = fp.name
    now = _now_iso()
    try:
        raw_bytes = fp.read_bytes()
    except OSError as exc:
        return {
            "ts": now, "file": name, "sha256": "", "sha8": "", "bytes": 0,
            "decision": "READ_ERROR", "value_score": 0,
            "matched_skill": "", "matched_skill_path": "",
            "verified": False, "skill_updated": False, "reflection_status": "READ_ERROR",
            "draft_path": "", "used": False, "usage_count": 0, "usage_last_at": "",
            "failed": True, "wife_couple_blocked": False, "reason": f"read_error:{type(exc).__name__}",
        }

    sha = hashlib.sha256(raw_bytes).hexdigest()
    sha8 = sha[:8]
    size_b = len(raw_bytes)

    # 검증 ①: 바이너리/NUL/빈 파일/HTML 오류 페이지 차단
    if size_b == 0 or b"\x00" in raw_bytes[:2048]:
        return {
            "ts": now, "file": name, "sha256": sha, "sha8": sha8, "bytes": size_b,
            "decision": "DROP_INVALID", "value_score": 0,
            "matched_skill": "", "matched_skill_path": "",
            "verified": False, "skill_updated": False, "reflection_status": "INVALID_FILE",
            "draft_path": "", "used": False, "usage_count": 0, "usage_last_at": "",
            "failed": True, "wife_couple_blocked": False, "reason": "empty_or_binary_file",
        }

    try:
        text = raw_bytes.decode("utf-8")
        utf8_ok = True
    except UnicodeDecodeError:
        text = raw_bytes.decode("utf-8", errors="replace")
        utf8_ok = False

    head_low = text[:600].lstrip().lower()
    if head_low.startswith("<!doctype html") or "accounts.google.com/servicelogin" in head_low:
        return {
            "ts": now, "file": name, "sha256": sha, "sha8": sha8, "bytes": size_b,
            "decision": "DROP_HTML_STUB", "value_score": 0,
            "matched_skill": "", "matched_skill_path": "",
            "verified": False, "skill_updated": False, "reflection_status": "HTML_ERROR_PAGE",
            "draft_path": "", "used": False, "usage_count": 0, "usage_last_at": "",
            "failed": True, "wife_couple_blocked": False, "reason": "html_login_or_error_page",
        }

    # 검증 ②: 시크릿 유출 차단 (fail-closed)
    secret_hits = scan_secret_leak(text)
    if secret_hits:
        return {
            "ts": now, "file": name, "sha256": sha, "sha8": sha8, "bytes": size_b,
            "decision": "BLOCKED_SECRET", "value_score": 0,
            "matched_skill": "", "matched_skill_path": "",
            "verified": False, "skill_updated": False, "reflection_status": "BLOCKED_SECRET",
            "draft_path": "", "used": False, "usage_count": 0, "usage_last_at": "",
            "failed": True, "wife_couple_blocked": False,
            "reason": f"secret_detected:{','.join(secret_hits)}",
        }

    # 가치판단 ①: 아내/부부 신규 개발 금지 경계
    blocked_wc, wc_reason = check_wife_couple_boundary(text, name)
    if blocked_wc:
        return {
            "ts": now, "file": name, "sha256": sha, "sha8": sha8, "bytes": size_b,
            "decision": "BLOCKED_BOUNDARY", "value_score": 0,
            "matched_skill": "", "matched_skill_path": "",
            "verified": True, "skill_updated": False, "reflection_status": "BLOCKED_WIFE_COUPLE_BOUNDARY",
            "draft_path": "", "used": False, "usage_count": 0, "usage_last_at": "",
            "failed": False, "wife_couple_blocked": True, "reason": wc_reason,
        }

    # 가치판단 ②: 기존 0토큰 트리아지 부품 재사용 (짧은 핑/ACK 제거)
    stripped = text.strip()
    non_empty_lines = [ln for ln in stripped.splitlines() if ln.strip()]
    triage_cat = "LOCAL"
    if triage_token_guard is not None:
        try:
            tr = triage_token_guard.triage_reply(stripped, seen_hashes=set())
            triage_cat = str(tr.get("category") or "LOCAL")
            if tr.get("action") in ("DROP_EMPTY", "LOCAL_TRIAGED") and len(stripped) < 400 and len(non_empty_lines) <= 4:
                return {
                    "ts": now, "file": name, "sha256": sha, "sha8": sha8, "bytes": size_b,
                    "decision": "DROP_NOISE", "value_score": 10,
                    "matched_skill": "", "matched_skill_path": "",
                    "verified": True, "skill_updated": False, "reflection_status": "NOISE_FILTERED",
                    "draft_path": "", "used": False, "usage_count": 0, "usage_last_at": "",
                    "failed": False, "wife_couple_blocked": False,
                    "reason": f"short_ping_or_ack:{triage_cat}",
                }
        except Exception:
            pass
    elif len(stripped) < 400 and len(non_empty_lines) <= 4:
        return {
            "ts": now, "file": name, "sha256": sha, "sha8": sha8, "bytes": size_b,
            "decision": "DROP_NOISE", "value_score": 10,
            "matched_skill": "", "matched_skill_path": "",
            "verified": True, "skill_updated": False, "reflection_status": "NOISE_FILTERED",
            "draft_path": "", "used": False, "usage_count": 0, "usage_last_at": "",
            "failed": False, "wife_couple_blocked": False, "reason": "short_text_filtered",
        }

    # 가치판단 ③: 구조·실행성·기존스킬 정합도 채점 (0~100)
    score = 0
    if len(stripped) >= 600 and len(non_empty_lines) >= 8:
        score += 10
    struct_hits = len(re.findall(r"(?m)^(#{1,3}\s+|\d+\.\s+|[-*]\s+|\|)", text[:12000]))
    score += min(25, struct_hits * 3)
    actionable_tokens = (
        "검증", "롤백", "env=0", "delete=0", "기준", "패턴", "체크리스트", "규칙",
        "원칙", "설계", "벤치", "cli", "지표", "실측", "반례", "게이트",
    )
    low_body = text[:12000].lower()
    act_hits = sum(1 for tok in actionable_tokens if tok in low_body)
    score += min(35, act_hits * 5)

    matches = _match_existing_skills(name, text, skills)
    if matches:
        score += min(30, matches[0]["score"])
    score = min(100, score)

    if score < 35:
        decision = "DROP_NOISE"
    elif score >= 60 and matches:
        decision = "ADOPT_TO_SKILL"
    else:
        decision = "HOLD_REVIEW"

    top_skill = matches[0]["skill"] if matches else ""
    top_skill_path = pathlib.Path(matches[0]["skill_md"]) if matches else None
    matched_terms = matches[0]["matched_terms"] if matches else []
    anchors = _extract_doc_anchors(name, text)
    takeaways = _extract_takeaways(text)

    # 검증 ③: 기존 대상 스킬 실존 확인
    skill_exists = bool(top_skill_path and top_skill_path.is_file())
    verified = bool(utf8_ok and (decision != "ADOPT_TO_SKILL" or skill_exists))

    # 기존 스킬 반영 단계
    skill_updated = False
    reflection_status = "SKIPPED_NON_ADOPT"
    coverage_ratio = 0.0
    draft_path_str = ""
    backup_path_str = ""

    if decision == "ADOPT_TO_SKILL" and top_skill_path and skill_exists:
        covered, cov_status, coverage_ratio = _check_skill_reflection(
            top_skill_path, sha8, matched_terms, anchors
        )
        if covered:
            skill_updated = True
            reflection_status = cov_status
        else:
            # 안전한 초안 스테이징 (기존 SKILL.md 무접촉 기본값)
            draft_fp = drafts_dir / f"{top_skill}__{sha8}.md"
            draft_lines = [
                f"# 기존 스킬 반영 초안 ({top_skill})",
                f"- 출처 파일: {name}",
                f"- SHA8: {sha8} · 가치점수: {score}/100 · 매칭어: {', '.join(matched_terms)}",
                f"- 대상 스킬: {top_skill_path}",
                f"- 멱등 마커: <!-- absorbed:sha8:{sha8} -->",
                "",
                "## 추출 요점",
            ] + [f"- {b}" for b in (takeaways or ["본문 핵심 규칙 수동 확인 필요"])]
            if not dry_run:
                ok_d, _ = _atomic_write_text(draft_fp, "\n".join(draft_lines) + "\n")
                if ok_d:
                    draft_path_str = str(draft_fp)
            if apply_skills and not dry_run:
                ok_a, st_a, bak_a = _apply_skill_reflection_safe(
                    top_skill_path, backup_dir, name, sha8, takeaways
                )
                skill_updated = ok_a
                reflection_status = st_a
                backup_path_str = bak_a or ""
            else:
                reflection_status = "STAGED_DRAFT"

    # 실사용 추적 단계 (실제 원장 대조 — 과장 금지)
    uinfo = usage_map.get(top_skill) if top_skill else None
    r_hits = router_hits.get(top_skill, 0) if top_skill else 0
    usage_count = int((uinfo or {}).get("total_count") or 0) + r_hits
    used_success = int((uinfo or {}).get("used_success_count") or 0)
    used = bool(top_skill and usage_count > 0)
    usage_last_at = str((uinfo or {}).get("last_used_at") or "")

    return {
        "ts": now,
        "file": name,
        "sha256": sha,
        "sha8": sha8,
        "bytes": size_b,
        "decision": decision,
        "value_score": score,
        "triage_category": triage_cat,
        "matched_skill": top_skill,
        "matched_skill_path": str(top_skill_path) if top_skill_path else "",
        "matched_terms": matched_terms,
        "verified": verified,
        "skill_updated": skill_updated,
        "reflection_status": reflection_status,
        "coverage_ratio": coverage_ratio,
        "draft_path": draft_path_str,
        "backup_path": backup_path_str,
        "used": used,
        "usage_count": usage_count,
        "used_success_count": used_success,
        "usage_last_at": usage_last_at,
        "failed": not verified,
        "wife_couple_blocked": False,
        "reason": f"{decision.lower()}:score={score}",
    }


def run_loop04_absorption(
    nas_dst: pathlib.Path,
    base_hermes: pathlib.Path,
    priority_files: list[str] | None = None,
    max_new: int = 15,
    apply_skills: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """04 폐루프 전체 실행: 수거함 신규/미처리 문서 가치판단->검증->기존스킬반영->실사용 영수증 기록."""
    if not loop04_enabled():
        return {"ok": True, "disabled": True, "reason": "CLOSED_LOOP_04_V1=0"}

    receipts_path = base_hermes / ABSORPTION_RECEIPTS_REL
    drafts_dir = base_hermes / ABSORPTION_DRAFTS_REL
    backup_dir = base_hermes / "backups" / "skill_absorption"

    existing_rows = _read_jsonl_safe(receipts_path)
    seen_shas = {str(r.get("sha256") or "") for r in existing_rows if r.get("sha256")}
    skills = _load_existing_skills(base_hermes)
    redirects = _load_skill_redirects(base_hermes)
    usage_map, router_hits = _load_skill_usage_ledger(base_hermes, redirects=redirects)

    candidates: list[pathlib.Path] = []
    seen_names: set[str] = set()
    if priority_files and nas_dst.is_dir():
        for nm in priority_files:
            if any(s in nm for s in SKIP_ABSORB_SUBSTR):
                continue
            p = nas_dst / nm
            if p.is_file() and nm not in seen_names:
                candidates.append(p)
                seen_names.add(nm)

    if nas_dst.is_dir():
        local_files = [
            p for p in nas_dst.iterdir()
            if p.is_file()
            and p.suffix.lower() in ABSORB_EXTENSIONS
            and p.name not in SKIP_LOCAL_NAMES
            and ".failed" not in p.name
            and not any(s in p.name for s in SKIP_ABSORB_SUBSTR)
            and p.stat().st_size <= MAX_SCAN_FILE_BYTES
        ]
        local_files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        for p in local_files:
            if p.name not in seen_names:
                candidates.append(p)
                seen_names.add(p.name)

    new_rows: list[dict[str, Any]] = []
    skipped_dup = 0
    for fp in candidates:
        if len(new_rows) >= max_new:
            break
        try:
            sha = sha256_file(fp)
        except OSError:
            continue
        if sha in seen_shas:
            skipped_dup += 1
            continue
        rec = evaluate_external_doc(
            fp=fp,
            skills=skills,
            usage_map=usage_map,
            router_hits=router_hits,
            drafts_dir=drafts_dir,
            backup_dir=backup_dir,
            apply_skills=apply_skills,
            dry_run=dry_run,
        )
        new_rows.append(rec)
        if rec.get("sha256"):
            seen_shas.add(rec["sha256"])

    appended = 0
    append_err = None
    if new_rows and not dry_run:
        appended, append_err = _append_jsonl_locked(receipts_path, new_rows)

    all_rows = existing_rows + new_rows
    tot = len(all_rows)
    adopted = sum(1 for r in all_rows if r.get("decision") == "ADOPT_TO_SKILL")
    skill_updated_n = sum(1 for r in all_rows if r.get("skill_updated"))
    used_n = sum(1 for r in all_rows if r.get("used"))
    applied_or_used = sum(1 for r in all_rows if r.get("skill_updated") or r.get("used"))
    verified_n = sum(1 for r in all_rows if r.get("verified"))
    failed_n = sum(1 for r in all_rows if r.get("failed"))
    blocked_wc_n = sum(1 for r in all_rows if r.get("wife_couple_blocked"))
    noise_n = sum(1 for r in all_rows if r.get("decision") == "DROP_NOISE")

    def _pct(a: int, b: int) -> float | None:
        return round(100.0 * a / b, 1) if b > 0 else None

    return {
        "ok": append_err is None,
        "receipts_path": str(receipts_path),
        "skills_catalog_count": len(skills),
        "evaluated_this_run": len(new_rows),
        "appended_this_run": appended,
        "skipped_duplicate_sha": skipped_dup,
        "total_receipts": tot,
        "adopted_count": adopted,
        "skill_updated_count": skill_updated_n,
        "used_count": used_n,
        "applied_or_used_count": applied_or_used,
        "verified_count": verified_n,
        "failed_count": failed_n,
        "wife_couple_blocked_count": blocked_wc_n,
        "noise_filtered_count": noise_n,
        "feedback_rate_pct": _pct(applied_or_used, tot),
        "verification_rate_pct": _pct(verified_n, tot),
        "failure_rate_pct": _pct(failed_n, tot),
        "append_error": append_err,
        "new_samples": [
            {
                "file": r["file"], "decision": r["decision"], "score": r["value_score"],
                "skill": r["matched_skill"], "skill_updated": r["skill_updated"],
                "used": r["used"], "usage_count": r["usage_count"], "verified": r["verified"],
            }
            for r in new_rows[:8]
        ],
    }


# ══════════════════════════════════════════════════════════════════════════════
# 08 폐루프: 실화면 측정 -> 설계 -> 수정 연결 -> 재측정 순환
# ══════════════════════════════════════════════════════════════════════════════
def _probe_live_route(base_url: str, route: str, timeout: float = 3.0) -> dict[str, Any]:
    url = base_url.rstrip("/") + route
    t0 = time.perf_counter()
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "hermes-loop08-probe/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            code = int(getattr(resp, "status", 0) or 0)
            body = resp.read(262144)
        ms = round((time.perf_counter() - t0) * 1000, 1)
        txt = body.decode("utf-8", errors="ignore")
        low = txt.lower()
        has_viewport = 'name="viewport"' in low or "name='viewport'" in low
        err_hits = [m for m in LIVE_ERROR_MARKERS if m in txt]
        ok = code == 200 and len(body) >= 200 and not err_hits
        return {
            "route": route, "ok": ok, "http": code, "bytes": len(body),
            "latency_ms": ms, "has_viewport": has_viewport,
            "error_markers": err_hits, "sha8": hashlib.sha256(body).hexdigest()[:8],
        }
    except (urllib.error.URLError, OSError, TimeoutError, ValueError) as exc:
        return {
            "route": route, "ok": False, "http": None, "bytes": 0,
            "latency_ms": round((time.perf_counter() - t0) * 1000, 1),
            "has_viewport": False, "error_markers": [type(exc).__name__], "sha8": "",
        }


def _scan_ui_queue_tickets(base_hermes: pathlib.Path, audit_mtime: float | None) -> dict[str, Any]:
    """백로그 큐에서 앱 UI 관련 대기·진행중·최근완료 티켓을 읽기전용으로 조사한다(일꾼명 오분류 차단)."""
    qroot = base_hermes / "local_queue" / "백로그_큐"
    out: dict[str, Any] = {
        "active_by_app": {},
        "completed_after_audit": [],
    }
    # 주의: 에이전트 이름('뮤즈', '협업' 등) 단독 매칭으로 비-UI 운영 티켓이 섞이지 않게 앱 전용 식별자만 사용
    app_hints = {
        "home": ("홈앱", "대시보드", "index.html", "홈화면", "homev2", "home3"),
        "music": ("음악앱", "뮤즈앱", "뮤즈웨이브", "musewave", "앱발전-뮤즈", "앱발전_뮤즈", "music.html", "/music", "music-app", "music_growth", "music-growth", "빌보드", "음악 글자잘림"),
        "shift": ("교번", "shift.html", "/shift-app", "shift-app", "다이아"),
        "invest": ("투자앱", "투자서재", "invest_library", "invest.html", "/invest", "하루서재"),
        "collab": ("협업관제", "관제앱", "collab.html", "/collab", "collab-ui", "collab_ui"),
    }
    ui_cues = (
        "앱발전", "앱_", "앱-", "[앱]", "디자인", "ui", "화면", "잘림", "다크", "홈앱", "대시보드",
        "음악앱", "musewave", "교번앱", "교번표", "투자앱", "투자서재", "협업관제", "관제앱",
        "프리모", "반응형", "오표시", "404", "드리프트", "app_builder", "browser", "실화면", "리디자인", "redesign",
    )

    def _classify_apps(probe_txt: str) -> list[str]:
        low = probe_txt.lower()
        found = []
        for app_k, hints in app_hints.items():
            if any(h.lower() in low for h in hints):
                found.append(app_k)
        return found

    def _extract_meta(head: str, fname: str) -> tuple[str, str, str]:
        m_id = re.search(r'^id:\s*"?([^"\n]+)"?', head, re.M)
        m_title = re.search(r'^title:\s*"?([^"\n]+)"?', head, re.M)
        m_files = re.search(r'^(?:target_file|files):\s*(.+)$', head, re.M)
        tid = m_id.group(1).strip() if m_id else fname[:24]
        title_txt = m_title.group(1).strip() if m_title else ""
        files_txt = m_files.group(1).strip() if m_files else ""
        return tid, title_txt, files_txt

    for sub in ("대기", "진행중"):
        d = qroot / sub
        if not d.is_dir():
            continue
        for fp in sorted(d.rglob("*.md"))[:300]:
            try:
                head = fp.read_text(encoding="utf-8", errors="ignore")[:1200]
            except OSError:
                continue
            tid, title_txt, files_txt = _extract_meta(head, fp.stem)
            probe_txt = f"{fp.name} {title_txt} {files_txt}"
            if not any(c in probe_txt.lower() for c in ui_cues):
                continue
            for ak in _classify_apps(probe_txt):
                out["active_by_app"].setdefault(ak, []).append({"id": tid, "status": sub, "file": fp.name})

    done_dir = qroot / "완료"
    if done_dir.is_dir() and audit_mtime is not None:
        for fp in done_dir.rglob("*.md"):
            try:
                st = fp.stat()
            except OSError:
                continue
            if st.st_mtime <= audit_mtime:
                continue
            try:
                head = fp.read_text(encoding="utf-8", errors="ignore")[:1500]
            except OSError:
                continue
            tid, title_txt, files_txt = _extract_meta(head, fp.stem)
            probe_txt = f"{fp.name} {title_txt} {files_txt}"
            if not any(c in probe_txt.lower() for c in ui_cues):
                continue
            apps_hit = _classify_apps(probe_txt)
            if not apps_hit:
                continue
            out["completed_after_audit"].append({
                "id": tid,
                "apps": apps_hit,
                "title": title_txt[:80],
                "completed_mtime": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime)),
                "file": fp.name,
            })
    out["completed_after_audit"].sort(key=lambda x: x["completed_mtime"], reverse=True)
    out["completed_after_audit"] = out["completed_after_audit"][:10]
    return out


def _build_design_spec(app_key: str, label: str, route: str, src_file: str,
                       defect_code: str, count: int, severity: str, detail: str) -> dict[str, Any]:
    rules = {
        "DYN_TEXT_CLIP": (
            "template/CSS 맨 뒤 확정 블록에 display:grid + min-width:0 + 말줄임/줄바꿈 여유 폭 적용"
            " (360·390px 실측 기준, 기존 기능 삭제 금지)"
        ),
        "DYN_H_OVERFLOW": "360·390px 컨테이너 max-width:100% · overflow-x:clip · 고정폭 제거",
        "DYN_TEXT_OVERLAP": "겹치는 텍스트·칩 요소에 flex-wrap/grid 행 분리 및 z-index 정리",
        "DYN_CONTRAST": "본문 4.5:1 이상 명암비 토큰(프리모 V4 아이보리 #FAF6EE + 잉크 #2B4C7E) 정렬",
        "DYN_TOP_COVER": "상단 고정 헤더/오류 토스트 위치·z-index 분리로 검색창·제목 가림 제거",
        "DYN_FIXED_HERO": "실측 고정 히어로의 position:fixed/sticky 해제 또는 높이 축소",
        "FIXED_HERO": "대형 히어로/배너의 position:fixed/sticky 제거로 스크롤 가용 면적 확보",
        "TOKEN_MISSING": "프리모 V4 웜아이보리(#FAF6EE) · 잉크블루(#2B4C7E) 기본 토큰 적용",
        "TOAST_TOP_RISK": "상단 오류 토스트/알림의 top/z-index를 콘텐츠 아래 안전 영역으로 분리",
        "STATIC_CLIP_RISK": "white-space:nowrap + overflow:hidden + 고정폭 규칙을 max-width:100% 반응형으로 교정",
        "DARK_BG_STATIC": "라이트 기본 배경과 다크 테마 선택자 분리(@media/data-theme 범위 한정)",
        "REG_SHIFT_DARK": "교번앱 다크모드 root/body 배경 변수 명시 및 계산 배경색 측정 복구",
        "LIVE_HTTP_FAIL": "로컬 서빙 라우트 HTTP 200·응답 본문·에러 문구 0건 즉시 점검",
    }
    return {
        "app": app_key,
        "label": label,
        "route": route,
        "source_file": src_file,
        "severity": severity,
        "defect_code": defect_code,
        "measured_count": count,
        "detail": detail[:220],
        "design_skill": "human-ui-design",
        "patch_skill": "app-html-safe-patch",
        "design_rule": rules.get(defect_code, "프리모 V4 기준 최소 CSS 조각 수정 후 360·390px 재측정"),
        "verify_cmd": f"python3 /home/fred9303/.hermes/scripts/ui_audit_modules/five_apps_0tok.py --app {app_key} --widths 360,390 --json",
        "rollback": "수정 전 HTML/CSS 백업 복구 또는 CLOSED_LOOP_08_V1=0",
    }


def _trigger_five_apps_remeasure(base_hermes: pathlib.Path) -> dict[str, Any]:
    """옵트인 --remeasure-5apps 시 기존 읽기전용 5앱 검사기를 안전 부하(load1<8)에서만 실행한다."""
    script = base_hermes / "scripts" / "ui_audit_modules" / "five_apps_0tok.py"
    if not script.is_file():
        return {"ran": False, "reason": "five_apps_script_missing"}
    try:
        load1 = float(os.getloadavg()[0])
    except OSError:
        load1 = 0.0
    if load1 >= 8.0:
        return {"ran": False, "reason": f"load_too_high:{load1:.2f}"}
    report_path = base_hermes / "state" / "ui_audit_5apps_0tok_latest.json"
    baseline_path = base_hermes / "state" / "ui_audit_5apps_gate_baseline.json"
    before_mtime = report_path.stat().st_mtime if report_path.exists() else 0.0
    env = dict(os.environ)
    env["UI_AUDIT_5APPS_REPORT"] = str(report_path)
    env["UI_AUDIT_5APPS_GATE_BASELINE"] = str(baseline_path)
    t0 = time.perf_counter()
    try:
        p = subprocess.run(
            [sys.executable, str(script), "--json"],
            capture_output=True, text=True, timeout=180, env=env,
        )
        after_mtime = report_path.stat().st_mtime if report_path.exists() else 0.0
        return {
            "ran": True,
            "ok": p.returncode in (0, 1),
            "rc": p.returncode,
            "elapsed_sec": round(time.perf_counter() - t0, 2),
            "apps": "home,music,shift,study(readonly),invest",
            "report_path": str(report_path),
            "report_updated": after_mtime > before_mtime,
            "stdout_bytes": len(p.stdout or ""),
        }
    except (subprocess.TimeoutExpired, OSError) as exc:
        return {"ran": False, "reason": f"exec_error:{type(exc).__name__}"}


def run_loop08_screen_cycle(
    base_hermes: pathlib.Path,
    base_url: str = "http://127.0.0.1:8082",
    skip_live_http: bool = False,
    remeasure_5apps: bool = False,
    dry_run: bool = False,
) -> dict[str, Any]:
    """08 폐루프 실행: 실화면 측정 -> 설계(아내/부부 신규개발 제외) -> 수정연결 -> 재측정 전/후 비교."""
    if not loop08_enabled():
        return {"ok": True, "disabled": True, "reason": "CLOSED_LOOP_08_V1=0"}

    remeasure_exec = None
    if remeasure_5apps and not dry_run:
        remeasure_exec = _trigger_five_apps_remeasure(base_hermes)

    st_dir = base_hermes / "state"
    ui5_path = st_dir / "ui_audit_5apps_0tok_latest.json"
    cl_path = st_dir / "ui_zero_audit" / "closed_loop_state.json"
    mqa_path = st_dir / "receipts" / "meta-loop-qa.json"
    ubs_path = st_dir / "ui_bug_scan_latest.json"
    base_path = st_dir / "ui_audit_5apps_gate_baseline.json"
    latest_path = base_hermes / UI_LOOP_LATEST_REL
    hist_path = base_hermes / UI_LOOP_HISTORY_REL

    ui5, ui5_age, ui5_err = _read_json_safe(ui5_path)
    ui_cl, cl_age, _ = _read_json_safe(cl_path)
    mqa, mqa_age, _ = _read_json_safe(mqa_path)
    ubs, ubs_age, _ = _read_json_safe(ubs_path)
    gate_base, _, _ = _read_json_safe(base_path)

    audit_mtime = ui5_path.stat().st_mtime if ui5_path.exists() else None
    q_links = _scan_ui_queue_tickets(base_hermes, audit_mtime)

    # 1) 실화면 측정: 라이브 HTTP 프로브 (본인 앱 5종만, 읽기전용 GET)
    live_probes: list[dict[str, Any]] = []
    if not skip_live_http:
        for rt in PERSONAL_LIVE_ROUTES:
            pr = _probe_live_route(base_url, rt["route"])
            pr["key"] = rt["key"]
            pr["label"] = rt["label"]
            live_probes.append(pr)

    # 2) 측정 결과 파싱 + 아내/부부 신규 개발 경계 분리 + 설계 처방 생성
    personal_apps: list[dict[str, Any]] = []
    boundary_excluded: list[dict[str, Any]] = []
    design_specs: list[dict[str, Any]] = []

    dyn_total_personal = 0
    static_total_personal = 0
    personal_pass = 0
    personal_fail = 0

    for app in ((ui5 or {}).get("apps") or []):
        if not isinstance(app, dict):
            continue
        ak = str(app.get("key") or "")
        lbl = str(app.get("label") or ak)
        rt = str(app.get("url") or "")
        sf = str(app.get("file") or "")
        sm = app.get("summary") or {}
        st_status = str(sm.get("status") or "UNKNOWN")
        dyn_cnt = int(sm.get("dynamic_total") or 0)
        sta_cnt = int(sm.get("static_total") or 0)

        if ak.lower() in BOUNDARY_LOCKED_APPS or lbl in BOUNDARY_LOCKED_APPS or "study" in rt.lower():
            boundary_excluded.append({
                "app": ak,
                "label": lbl,
                "route": rt,
                "observed_status": st_status,
                "dynamic_total": dyn_cnt,
                "static_total": sta_cnt,
                "action": "EXCLUDED_WIFE_COUPLE_NO_NEW_DEV",
                "reason": "아내/부부 신규 개발 금지 경계 (읽기 관측만 허용, 설계·수정 발주 금지)",
            })
            continue

        dyn_total_personal += dyn_cnt
        static_total_personal += sta_cnt
        if st_status == "PASS":
            personal_pass += 1
        else:
            personal_fail += 1

        app_base = (gate_base or {}).get(ak) if isinstance(gate_base, dict) else {}
        rec_app = {
            "key": ak,
            "label": lbl,
            "route": rt,
            "file": sf,
            "status": st_status,
            "dyn_status": sm.get("dyn_status"),
            "dynamic_total": dyn_cnt,
            "static_total": sta_cnt,
            "fixed_hero": int(sm.get("fixed_hero") or 0),
            "tokens": int(sm.get("tokens") or 0),
            "dark": int(sm.get("dark") or 0),
            "toast": int(sm.get("toast") or 0),
            "clip": int(sm.get("clip") or 0),
            "dyn_text_clip": int(sm.get("dyn_text_clip") or 0),
            "dyn_h_overflow": int(sm.get("dyn_h_overflow") or 0),
            "dyn_text_overlap": int(sm.get("dyn_text_overlap") or 0),
            "dyn_contrast": int(sm.get("dyn_contrast") or 0),
            "dyn_top_cover": int(sm.get("dyn_top_cover") or 0),
            "dyn_fixed_hero": int(sm.get("dyn_fixed_hero") or 0),
            "baseline_dyn_clip": (app_base or {}).get("dyn_text_clip"),
            "baseline_dyn_overflow": (app_base or {}).get("dyn_h_overflow"),
            "active_tickets": q_links["active_by_app"].get(ak, []),
        }
        personal_apps.append(rec_app)

        if rec_app["dyn_text_clip"] > 0:
            design_specs.append(_build_design_spec(
                ak, lbl, rt, sf, "DYN_TEXT_CLIP", rec_app["dyn_text_clip"], "P0",
                f"실측 글자 잘림 {rec_app['dyn_text_clip']}건(기준선 {rec_app['baseline_dyn_clip']})",
            ))
        if rec_app["dyn_h_overflow"] > 0:
            design_specs.append(_build_design_spec(
                ak, lbl, rt, sf, "DYN_H_OVERFLOW", rec_app["dyn_h_overflow"], "P0",
                f"실측 가로 넘침 {rec_app['dyn_h_overflow']}건",
            ))
        if rec_app["dyn_text_overlap"] > 0:
            design_specs.append(_build_design_spec(
                ak, lbl, rt, sf, "DYN_TEXT_OVERLAP", rec_app["dyn_text_overlap"], "P0",
                f"실측 글자 겹침 {rec_app['dyn_text_overlap']}건",
            ))
        if rec_app["dyn_contrast"] > 0:
            design_specs.append(_build_design_spec(
                ak, lbl, rt, sf, "DYN_CONTRAST", rec_app["dyn_contrast"], "P0",
                f"실측 명암비 미달 {rec_app['dyn_contrast']}건",
            ))
        if rec_app["dyn_top_cover"] > 0:
            design_specs.append(_build_design_spec(
                ak, lbl, rt, sf, "DYN_TOP_COVER", rec_app["dyn_top_cover"], "P0",
                f"실측 상단 가림/오류 토스트 {rec_app['dyn_top_cover']}건",
            ))
        if rec_app["dyn_fixed_hero"] > 0:
            design_specs.append(_build_design_spec(
                ak, lbl, rt, sf, "DYN_FIXED_HERO", rec_app["dyn_fixed_hero"], "P0",
                f"실측 고정 히어로 {rec_app['dyn_fixed_hero']}건",
            ))
        if rec_app["fixed_hero"] > 0:
            design_specs.append(_build_design_spec(
                ak, lbl, rt, sf, "FIXED_HERO", rec_app["fixed_hero"], "P1",
                f"정적 고정 히어로 {rec_app['fixed_hero']}건",
            ))
        if rec_app["tokens"] > 0:
            design_specs.append(_build_design_spec(
                ak, lbl, rt, sf, "TOKEN_MISSING", rec_app["tokens"], "P1",
                f"프리모 V4 토큰 누락 {rec_app['tokens']}건",
            ))
        if rec_app["toast"] > 0:
            design_specs.append(_build_design_spec(
                ak, lbl, rt, sf, "TOAST_TOP_RISK", rec_app["toast"], "P1",
                f"상단 토스트 가림 위험 {rec_app['toast']}건",
            ))
        if rec_app["clip"] > 0:
            design_specs.append(_build_design_spec(
                ak, lbl, rt, sf, "STATIC_CLIP_RISK", rec_app["clip"], "P1",
                f"정적 잘림·오버플로 위험 {rec_app['clip']}건",
            ))
        if rec_app["dark"] > 0:
            design_specs.append(_build_design_spec(
                ak, lbl, rt, sf, "DARK_BG_STATIC", rec_app["dark"], "P2",
                f"정적 어두운 배경 규칙 {rec_app['dark']}건",
            ))

    # 라이브 HTTP 실패가 있으면 최우선 P0 설계 처방 추가
    for pr in live_probes:
        if not pr["ok"]:
            design_specs.append(_build_design_spec(
                pr["key"], pr["label"], pr["route"], "", "LIVE_HTTP_FAIL", 1, "P0",
                f"라이브 HTTP 응답 이상(code={pr['http']}, err={pr['error_markers']})",
            ))

    # UI 폐루프 불변식 점검 (study 항목은 경계 제외, 본인 앱만 설계 연결)
    cl_counts: dict[str, int] = {}
    if isinstance(ui_cl, dict) and isinstance(ui_cl.get("sigs"), dict):
        for sig_key, sig_val in ui_cl["sigs"].items():
            if not isinstance(sig_val, dict):
                continue
            stt = str(sig_val.get("status") or "unknown")
            cl_counts[stt] = cl_counts.get(stt, 0) + 1
            cid = str(sig_val.get("check_id") or sig_key)
            if "study" in cid.lower():
                if stt in ("new", "fail", "needs_human"):
                    boundary_excluded.append({
                        "app": "study",
                        "check_id": cid,
                        "observed_status": stt,
                        "action": "EXCLUDED_WIFE_COUPLE_NO_NEW_DEV",
                        "reason": "공부방/아내 영역은 신규 개발·자동 수리 제안 제외",
                    })
                continue
            if cid == "reg_shift_dark" and stt in ("needs_human", "fail"):
                design_specs.append(_build_design_spec(
                    "shift", "교번", "/shift-app", "shift.html", "REG_SHIFT_DARK", 1, "P1",
                    f"교번 다크모드 측정 불가({sig_val.get('last_detail', '')})",
                ))

    sev_rank = {"P0": 0, "P1": 1, "P2": 2}
    design_specs.sort(key=lambda x: (sev_rank.get(x["severity"], 9), -int(x["measured_count"]), x["app"]))

    # 3) 수정 연결 (활성 티켓 매칭 + 감사 이후 완료된 수리 건 -> 재측정 트리거)
    fix_handoff = []
    for ds in design_specs:
        active_tks = q_links["active_by_app"].get(ds["app"], [])
        fix_handoff.append({
            "app": ds["app"],
            "severity": ds["severity"],
            "defect_code": ds["defect_code"],
            "measured_count": ds["measured_count"],
            "queue_state": "ALREADY_TICKETED" if active_tks else "READY_FOR_FIX_TICKET",
            "active_ticket_ids": [t["id"] for t in active_tks[:5]],
            "verify_cmd": ds["verify_cmd"],
        })

    completed_after = q_links["completed_after_audit"]
    remeasure_recommended = bool(completed_after or (ui5_age is not None and ui5_age > 360.0))

    # 4) 재측정 전/후 비교 (직전 히스토리 스냅샷과 대조)
    hist_rows = _read_jsonl_safe(hist_path, max_lines=500)
    prev_snap = hist_rows[-1] if hist_rows else None
    live_ok = sum(1 for p in live_probes if p["ok"])
    live_tot = len(live_probes)

    curr_metrics = {
        "ts": _now_iso(),
        "ui5_measured_at": ((ui5 or {}).get("meta") or {}).get("time") if isinstance(ui5, dict) else None,
        "ui5_age_min": ui5_age,
        "personal_apps_total": len(personal_apps),
        "personal_apps_pass": personal_pass,
        "personal_apps_fail": personal_fail,
        "dynamic_defects_personal": dyn_total_personal,
        "static_defects_personal": static_total_personal,
        "live_http_ok": live_ok,
        "live_http_total": live_tot,
        "closed_loop_sig_counts": cl_counts,
        "design_specs_count": len(design_specs),
        "boundary_excluded_count": len(boundary_excluded),
        "meta_loop_qa_rc": (mqa or {}).get("rc") if isinstance(mqa, dict) else None,
        "ui_bug_scan_ok": (ubs or {}).get("ok") if isinstance(ubs, dict) else None,
    }

    if prev_snap is None:
        delta = {
            "status": "BASELINE_CREATED",
            "prev_ts": None,
            "dynamic_before": None,
            "dynamic_after": dyn_total_personal,
            "delta_dynamic": None,
            "static_before": None,
            "static_after": static_total_personal,
            "delta_static": None,
            "fail_apps_before": None,
            "fail_apps_after": personal_fail,
            "delta_fail_apps": None,
        }
    else:
        d_dyn = dyn_total_personal - int(prev_snap.get("dynamic_defects_personal") or 0)
        d_sta = static_total_personal - int(prev_snap.get("static_defects_personal") or 0)
        d_fail = personal_fail - int(prev_snap.get("personal_apps_fail") or 0)
        if d_dyn < 0 or d_fail < 0 or (d_dyn == 0 and d_sta < 0):
            cst = "IMPROVED"
        elif d_dyn > 0 or d_fail > 0:
            cst = "REGRESSED"
        elif remeasure_recommended:
            cst = "REMEASURE_DUE"
        else:
            cst = "UNCHANGED"
        delta = {
            "status": cst,
            "prev_ts": prev_snap.get("ts"),
            "dynamic_before": prev_snap.get("dynamic_defects_personal"),
            "dynamic_after": dyn_total_personal,
            "delta_dynamic": d_dyn,
            "static_before": prev_snap.get("static_defects_personal"),
            "static_after": static_total_personal,
            "delta_static": d_sta,
            "fail_apps_before": prev_snap.get("personal_apps_fail"),
            "fail_apps_after": personal_fail,
            "delta_fail_apps": d_fail,
        }

    # 게이트 기준선 대비 변화도 함께 기록
    baseline_dyn_sum = None
    if isinstance(gate_base, dict):
        b_sum = 0
        for ak in ("home", "music", "shift", "invest"):
            ab = gate_base.get(ak)
            if isinstance(ab, dict):
                b_sum += int(ab.get("dyn_h_overflow") or 0) + int(ab.get("dyn_text_clip") or 0) + int(ab.get("dyn_text_overlap") or 0)
        baseline_dyn_sum = b_sum

    payload = {
        "ok": True,
        "schema": "ui_screen_closed_loop.v1",
        "ticket": "270102-133",
        "generated_at": curr_metrics["ts"],
        "sources": {
            "ui_audit_5apps_age_min": ui5_age,
            "ui_audit_5apps_err": ui5_err,
            "closed_loop_state_age_min": cl_age,
            "meta_loop_qa_age_min": mqa_age,
            "ui_bug_scan_age_min": ubs_age,
        },
        "remeasure_execution": remeasure_exec,
        "metrics": curr_metrics,
        "gate_baseline_personal_dyn_defects": baseline_dyn_sum,
        "live_probes": live_probes,
        "personal_apps": personal_apps,
        "boundary_excluded": boundary_excluded,
        "design_specs": design_specs,
        "fix_handoff": fix_handoff,
        "completed_fixes_since_last_audit": completed_after,
        "remeasure_recommended": remeasure_recommended,
        "remeasure_delta": delta,
    }

    written: dict[str, Any] = {}
    if not dry_run:
        ok_l, err_l = _atomic_write_json(latest_path, payload)
        written["latest"] = str(latest_path) if ok_l else f"ERR:{err_l}"
        # 중복 폭주 방지: 첫 스냅샷이거나 측정 시각·결함 수가 변했을 때만 이력 추가
        should_append = (
            prev_snap is None
            or prev_snap.get("ui5_measured_at") != curr_metrics["ui5_measured_at"]
            or prev_snap.get("dynamic_defects_personal") != curr_metrics["dynamic_defects_personal"]
            or prev_snap.get("static_defects_personal") != curr_metrics["static_defects_personal"]
            or prev_snap.get("live_http_ok") != curr_metrics["live_http_ok"]
        )
        if should_append:
            n_app, err_h = _append_jsonl_locked(hist_path, [curr_metrics])
            written["history"] = str(hist_path) if err_h is None else f"ERR:{err_h}"
            written["history_appended"] = n_app
        else:
            written["history"] = str(hist_path)
            written["history_appended"] = 0

    payload["written"] = written
    return payload


# ══════════════════════════════════════════════════════════════════════════════
# 원격 드라이브 수거 (기존 0토큰 로직 보존 + 원자 쓰기)
# ══════════════════════════════════════════════════════════════════════════════
def run_remote_pickup(
    remote: str = REMOTE,
    nas_dst: pathlib.Path | str = NAS_DST,
    seen_path: pathlib.Path | str = SEEN,
    dry_run: bool = False,
) -> dict[str, Any]:
    dst = pathlib.Path(nas_dst)
    sp = pathlib.Path(seen_path)
    dst.mkdir(parents=True, exist_ok=True)
    sp.parent.mkdir(parents=True, exist_ok=True)
    seen = json.load(open(sp, encoding="utf-8")) if sp.exists() else {"ids": {}, "hashes": {}}
    seen.setdefault("ids", {})
    seen.setdefault("hashes", {})

    rclone_bin = os.environ.get("RCLONE_BIN") or (
        "/home/fred9303/.local/bin/rclone" if os.path.isfile("/home/fred9303/.local/bin/rclone") else "rclone"
    )
    cfg_args: list[str] = []
    if not os.environ.get("RCLONE_CONFIG"):
        home_cfg = pathlib.Path.home() / ".config" / "rclone" / "rclone.conf"
        fallback_cfg = pathlib.Path("/home/fred9303/.config/rclone/rclone.conf")
        if not home_cfg.exists() and fallback_cfg.exists():
            cfg_args = ["--config", str(fallback_cfg)]

    try:
        p = subprocess.run(
            [rclone_bin, *cfg_args, "lsjson", remote, "--files-only", "--timeout", "45s"],
            capture_output=True, text=True, timeout=60,
        )
    except (subprocess.TimeoutExpired, OSError) as exc:
        return {
            "ok": False, "rc": -1, "err": type(exc).__name__,
            "remote_total": 0, "pulled": [], "skipped": 0, "seen_ids_total": len(seen["ids"]),
        }

    if p.returncode != 0:
        return {
            "ok": False, "rc": p.returncode, "err": (p.stderr or "")[:200],
            "remote_total": 0, "pulled": [], "skipped": 0, "seen_ids_total": len(seen["ids"]),
        }

    items = json.loads(p.stdout or "[]")
    pulled: list[str] = []
    skipped = 0
    for it in items:
        name = it.get("Name", "")
        fid = str(it.get("ID") or name)
        if not name or any(s in name for s in SKIP_SUBSTR):
            continue
        if fid in seen["ids"]:
            skipped += 1
            continue
        if dry_run:
            pulled.append(name)
            continue
        out_fp = dst / name
        try:
            cp = subprocess.run(
                [rclone_bin, *cfg_args, "copyto", f"{remote}/{name}", str(out_fp), "--drive-export-formats", "md", "--timeout", "60s"],
                capture_output=True, text=True, timeout=75,
            )
        except (subprocess.TimeoutExpired, OSError):
            continue
        if cp.returncode == 0 and out_fp.exists() and out_fp.stat().st_size > 0:
            dg = sha256_file(out_fp)
            seen["ids"][fid] = {"name": name, "sha256": dg, "ts": time.strftime("%Y-%m-%d %H:%M:%S")}
            if dg not in seen["hashes"]:
                seen["hashes"][dg] = name
                pulled.append(name)
            else:
                skipped += 1

    if not dry_run:
        seen["last_run"] = time.strftime("%Y-%m-%d %H:%M:%S")
        _atomic_write_json(sp, seen)

    return {
        "ok": True,
        "remote_total": len(items),
        "pulled": pulled,
        "skipped": skipped,
        "seen_ids_total": len(seen["ids"]),
    }


def format_hq_report(loop04: dict[str, Any], loop08: dict[str, Any], pickup: dict[str, Any]) -> str:
    """#총괄 1줄 영수증 보고(team_bus 240자 축약 한도 이내 유지)."""
    l4_tot = loop04.get("total_receipts", 0)
    l4_fb = loop04.get("feedback_rate_pct", "미확인")
    l4_ver = loop04.get("verification_rate_pct", "미확인")
    l4_wc = loop04.get("wife_couple_blocked_count", 0)

    m8 = loop08.get("metrics") or {}
    d8 = loop08.get("remeasure_delta") or {}
    dyn_b = d8.get("dynamic_before")
    dyn_a = m8.get("dynamic_defects_personal", "미확인")
    dyn_str = f"{dyn_b}->{dyn_a}" if dyn_b is not None else f"{dyn_a}"
    return (
        f"[폐루프04·08 270102-133] "
        f"04 수거{pickup.get('seen_ids_total', 0)}/흡수{l4_tot}"
        f"(환류{l4_fb}%·검증{l4_ver}%·차단{l4_wc}) | "
        f"08 HTTP{m8.get('live_http_ok', 0)}/{m8.get('live_http_total', 0)}·"
        f"동적결함{dyn_str}·처방{m8.get('design_specs_count', 0)}"
        f"(경계제외{m8.get('boundary_excluded_count', 0)})·{d8.get('status', '미확인')}"
    )


# ══════════════════════════════════════════════════════════════════════════════
# 격리 자체시험 (--selftest): 정상 + 반례(잡음·아내/부부경계·시크릿·재측정·롤백)
# ══════════════════════════════════════════════════════════════════════════════
def run_selftest() -> bool:
    with tempfile.TemporaryDirectory(prefix="loop04_08_selftest_") as td:
        root = pathlib.Path(td)
        hermes = root / ".hermes"
        nas = root / "nas_box"
        for sub in (
            "skills/zero-token-core",
            "skills/human-ui-design",
            "state/ui_zero_audit",
            "state/receipts",
            "runtime/state",
            "local_queue/백로그_큐/대기",
            "local_queue/백로그_큐/진행중",
            "local_queue/백로그_큐/완료",
        ):
            (hermes / sub).mkdir(parents=True, exist_ok=True)
        nas.mkdir(parents=True, exist_ok=True)

        # 기존 정규 스킬 2종 + 통합 리다이렉트 1종 + 실사용 원장
        (hermes / "skills/zero-token-core/SKILL.md").write_text(
            "# zero-token-core\n0토큰 CLI와 무토큰 자동화 원칙\n", encoding="utf-8"
        )
        (hermes / "skills/human-ui-design/SKILL.md").write_text(
            "# human-ui-design\n프리모 V4 모바일 화면 디자인 정본\n", encoding="utf-8"
        )
        (hermes / "state/N100_SKILLS_INDEX.json").write_text(json.dumps({
            "schema": "n100_skills_index.v1",
            "count": 3,
            "skills": [
                {"folder": "zero-token-core", "name": "zero-token-core", "description": "0토큰 CLI 도구와 무토큰 자동화 정본"},
                {"folder": "zero-token-toolbox", "name": "zero-token-toolbox", "description": "(통합됨) 정본은 zero-token-core/SKILL.md -> references/zero-token-toolbox.md"},
                {"folder": "human-ui-design", "name": "human-ui-design", "description": "프리모 V4 모바일 화면 디자인과 CSS 검증 정본"},
            ],
        }, ensure_ascii=False), encoding="utf-8")
        (hermes / "runtime/state/skill_usage.json").write_text(json.dumps({
            "version": 2,
            "skills": {
                "zero-token-core": {"used_success_count": 49, "view_count": 2, "last_used_at": "2027-01-02T12:00:00+00:00"},
                "zero-token-toolbox": {"used_success_count": 5, "view_count": 0, "last_used_at": "2027-01-02T12:30:00+00:00"},
                "human-ui-design": {"used_success_count": 145, "view_count": 0, "last_used_at": "2027-01-02T12:45:00+00:00"},
            },
        }, ensure_ascii=False), encoding="utf-8")

        # 04 시험용 문서 5종: 정상 기술문서, 잡음 핑, 아내/부부 신규개발 위반, 시크릿 유출, 발신 프롬프트(ORDER_GPRO_ 제외)
        (nas / "tech_cli_bench.md").write_text(
            "# 0토큰 CLI 벤치마크와 검증 패턴\n\n"
            "## 핵심 규칙\n"
            "- bgrep과 duckdb를 이용한 0토큰 전처리 패턴을 표준으로 고정한다.\n"
            "- 모든 자동화 스크립트는 ENV=0 1초 롤백과 delete=0 무삭제를 검증한다.\n"
            "- 실행 전 체크리스트와 반례 테스트 영수증을 반드시 기록한다.\n"
            "- 무토큰 CLI 도구의 응답 시간과 오류율 지표를 실측으로 비교한다.\n"
            "- 실패 시 조용한 성공 금지, 원인 코드와 복구 절차를 명확히 남긴다.\n"
            "참고: 아내/부부 신규 개발 금지 원칙은 철저히 준수한다.\n" + ("세부 검증 기준과 실측 설계 항목을 추가로 정리한다.\n" * 12),
            encoding="utf-8",
        )
        (nas / "ping_ack.md").write_text("REQ_ID: PING_OK\n수신 확인 완료\n", encoding="utf-8")
        (nas / "forbidden_wife_dev.md").write_text(
            "# 제안서\n아내를 위한 신규 기능 개발과 새 앱 제작 계획을 제안합니다.\n"
            "- 공부방 신규 개발 기능 추가 설계안\n" + ("상세 일정과 화면 구성을 적습니다.\n" * 10),
            encoding="utf-8",
        )
        fake_secret = "sk-" + "TestSecretValue1234567890ABCD"
        (nas / "leaked_secret.md").write_text(
            f"# 설정 메모\nAPI_KEY={fake_secret}\n0토큰 CLI 검증 규칙입니다.\n" * 8,
            encoding="utf-8",
        )
        (nas / "[제미나이]_ORDER_GPRO_LOOP_공부_TEST.md").write_text(
            "# 발신 지시서\nREQ_ID: ORDER_GPRO_LOOP_공부_TEST\n" + ("자문 요청 본문\n" * 15),
            encoding="utf-8",
        )

        # 1) 04 실행 (--apply-skills=True로 격리 반영 + 리다이렉트 실사용 합산 + ORDER_GPRO 제외 + 2회차 중복 차단)
        r04_1 = run_loop04_absorption(nas, hermes, max_new=10, apply_skills=True, dry_run=False)
        assert r04_1["ok"] is True and r04_1["evaluated_this_run"] == 4, f"04 1회차 실패: {r04_1}"
        rows = _read_jsonl_safe(hermes / ABSORPTION_RECEIPTS_REL)
        by_f = {r["file"]: r for r in rows}
        assert "[제미나이]_ORDER_GPRO_LOOP_공부_TEST.md" not in by_f, "ORDER_GPRO 발신 문서가 오흡수됨"
        assert by_f["tech_cli_bench.md"]["decision"] == "ADOPT_TO_SKILL", by_f["tech_cli_bench.md"]
        assert by_f["tech_cli_bench.md"]["skill_updated"] is True, by_f["tech_cli_bench.md"]
        assert by_f["tech_cli_bench.md"]["used"] is True and by_f["tech_cli_bench.md"]["usage_count"] == 56  # 49+2+5(리다이렉트 합산)
        assert by_f["tech_cli_bench.md"]["wife_couple_blocked"] is False  # 금지 인용 오탐 0
        assert by_f["ping_ack.md"]["decision"] == "DROP_NOISE"
        assert by_f["forbidden_wife_dev.md"]["decision"] == "BLOCKED_BOUNDARY"
        assert by_f["forbidden_wife_dev.md"]["wife_couple_blocked"] is True
        assert by_f["leaked_secret.md"]["decision"] == "BLOCKED_SECRET"
        assert by_f["leaked_secret.md"]["failed"] is True
        assert fake_secret not in (hermes / ABSORPTION_RECEIPTS_REL).read_text(encoding="utf-8")

        # 2회차 실행: sha256 중복 차단으로 신규 평가 0건
        r04_2 = run_loop04_absorption(nas, hermes, max_new=10, apply_skills=True, dry_run=False)
        assert r04_2["evaluated_this_run"] == 0 and r04_2["skipped_duplicate_sha"] == 4, r04_2

        # 2) 08 실행 (전/후 실측 -> 개선 감지 + 공부방 경계 제외 + 일꾼명 오분류 차단 + 정적 clip 처방)
        ui5_before = {
            "meta": {"time": "2027-01-02 09:35:14 KST"},
            "apps": [
                {"key": "music", "label": "음악", "url": "http://127.0.0.1:8082/music-app", "file": "music.html",
                 "summary": {"status": "FAIL", "dyn_status": "실측완료", "dynamic_total": 13, "static_total": 57, "dark": 56, "clip": 1, "dyn_text_clip": 13}},
                {"key": "study", "label": "공부", "url": "http://127.0.0.1:8082/study-v2/", "file": "study-v2/index.html",
                 "summary": {"status": "FAIL", "dyn_status": "실측완료", "dynamic_total": 5, "static_total": 2, "dark": 2, "dyn_text_clip": 5}},
            ],
        }
        ui5_fp = hermes / "state/ui_audit_5apps_0tok_latest.json"
        ui5_fp.write_text(json.dumps(ui5_before, ensure_ascii=False), encoding="utf-8")
        old_t = time.time() - 3600
        os.utime(ui5_fp, (old_t, old_t))
        (hermes / "state/ui_zero_audit/closed_loop_state.json").write_text(json.dumps({
            "sigs": {
                "ui_cl_reg_shift_dark": {"check_id": "reg_shift_dark", "status": "needs_human", "last_detail": "no bg"},
                "ui_cl_study_hardcut_warn": {"check_id": "study_hardcut_warn", "status": "new", "last_detail": "study warn"},
            }
        }, ensure_ascii=False), encoding="utf-8")
        (hermes / "state/receipts/meta-loop-qa.json").write_text(json.dumps({"rc": 0}), encoding="utf-8")
        (hermes / "state/ui_bug_scan_latest.json").write_text(json.dumps({"ok": True}), encoding="utf-8")
        (hermes / "local_queue/백로그_큐/완료/auto_270102-137_앱발전_뮤즈_잘림.md").write_text(
            '---\nid: "270102-137"\ntitle: "[앱발전-뮤즈] 360px 칩 잘림 수리"\n---\n', encoding="utf-8"
        )
        # 반례: 일꾼 이름 '뮤즈'가 들어간 비-UI 운영 규칙 티켓은 음악앱으로 오분류되지 않아야 함
        (hermes / "local_queue/백로그_큐/완료/auto_270101-247_공식_규칙_변경_피클은_창구_뮤즈_키링은_자율_올라운더.md").write_text(
            '---\nid: "270101-247"\ntitle: "[공식 규칙 변경] 피클은 창구, 뮤즈·키링은 자율 올라운더"\n---\n', encoding="utf-8"
        )

        r08_before = run_loop08_screen_cycle(hermes, skip_live_http=True, dry_run=False)
        assert r08_before["remeasure_delta"]["status"] == "BASELINE_CREATED"
        assert r08_before["remeasure_recommended"] is True
        done_ids = {c["id"] for c in r08_before["completed_fixes_since_last_audit"]}
        assert "270102-137" in done_ids and "270101-247" not in done_ids, f"일꾼명 오분류 감지: {done_ids}"
        assert any(d["defect_code"] == "STATIC_CLIP_RISK" for d in r08_before["design_specs"]), "정적 clip 처방 누락"
        assert all(d["app"] != "study" for d in r08_before["design_specs"]), "공부방 경계 위반!"
        assert len(r08_before["boundary_excluded"]) == 2  # study app + study_hardcut_warn

        # 수정 후 재측정 시뮬레이션: music 동적 결함 13 -> 0, dark 56 -> 0, clip 1 -> 0
        ui5_after = {
            "meta": {"time": "2027-01-02 22:10:00 KST"},
            "apps": [
                {"key": "music", "label": "음악", "url": "http://127.0.0.1:8082/music-app", "file": "music.html",
                 "summary": {"status": "PASS", "dyn_status": "실측완료", "dynamic_total": 0, "static_total": 0, "dark": 0, "clip": 0, "dyn_text_clip": 0}},
                {"key": "study", "label": "공부", "url": "http://127.0.0.1:8082/study-v2/", "file": "study-v2/index.html",
                 "summary": {"status": "PASS", "dyn_status": "실측완료", "dynamic_total": 0, "static_total": 0, "dark": 0, "clip": 0, "dyn_text_clip": 0}},
            ],
        }
        ui5_fp.write_text(json.dumps(ui5_after, ensure_ascii=False), encoding="utf-8")
        r08_after = run_loop08_screen_cycle(hermes, skip_live_http=True, dry_run=False)
        assert r08_after["remeasure_delta"]["status"] == "IMPROVED", r08_after["remeasure_delta"]
        assert r08_after["remeasure_delta"]["delta_dynamic"] == -13, r08_after["remeasure_delta"]

        # #총괄 요약 문구 길이(<=235자, 축약 미발생) 확인
        hq_line = format_hq_report(r04_1, r08_after, {"seen_ids_total": 4})
        assert len(hq_line) <= 235 and "13->0" in hq_line, f"HQ 보고 문구 이상(len={len(hq_line)}): {hq_line}"

        # 3) 1초 롤백 검증
        saved_env = {k: os.environ.get(k) for k in ("CLOSED_LOOP_04_V1", "CLOSED_LOOP_08_V1", "AUTO_UNIFIED_PICKUP_V1")}
        try:
            os.environ["CLOSED_LOOP_04_V1"] = "0"
            assert run_loop04_absorption(nas, hermes).get("disabled") is True
            os.environ["CLOSED_LOOP_08_V1"] = "0"
            assert run_loop08_screen_cycle(hermes, skip_live_http=True).get("disabled") is True
            os.environ["AUTO_UNIFIED_PICKUP_V1"] = "0"
            assert pickup_enabled() is False
        finally:
            for k, v in saved_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    print(json.dumps({
        "ok": True,
        "status": "LOOP04_08_SELFTEST_PASS",
        "tests_passed": 13,
        "loop04_adopt_verified_used": True,
        "loop04_redirect_usage_merged": True,
        "loop04_order_gpro_excluded": True,
        "loop04_noise_boundary_secret_blocked": True,
        "loop04_dedup_idempotent": True,
        "loop08_boundary_study_excluded": True,
        "loop08_agent_name_false_positive_blocked": True,
        "loop08_static_clip_spec_generated": True,
        "loop08_remeasure_improved_delta": -13,
        "hq_report_len": len(hq_line),
        "rollback_switches_verified": ["CLOSED_LOOP_04_V1=0", "CLOSED_LOOP_08_V1=0", "AUTO_UNIFIED_PICKUP_V1=0"],
    }, ensure_ascii=False))
    return True


def main(argv: list[str] | None = None) -> int:
    if not pickup_enabled():
        print("SKIP AUTO_UNIFIED_PICKUP_V1=0")
        return 0

    ap = argparse.ArgumentParser(description="04 외부기술 흡수·스킬화 + 08 앱 실화면 순환 0토큰 실행기")
    ap.add_argument("--selftest", action="store_true", help="격리 임시폴더 정상/반례/롤백 9종 자체시험")
    ap.add_argument("--dry-run", action="store_true", help="쓰기·버스발송 없이 판정만 실행")
    ap.add_argument("--skip-remote", action="store_true", help="구글 드라이브 rclone 수거 생략(로컬 수거함만)")
    ap.add_argument("--skip-live-http", action="store_true", help="08 라이브 HTTP 프로브 생략")
    ap.add_argument("--max-absorb", type=int, default=15, help="회차당 최대 외부문서 평가 건수")
    ap.add_argument("--apply-skills", action="store_true", help="옵트인: 비민감 검증 문서를 기존 SKILL.md에 백업 후 반영")
    ap.add_argument("--remeasure-5apps", action="store_true", help="옵트인: 기존 읽기전용 5앱 실화면 검사 재실행")
    ap.add_argument("--report-hq", action="store_true", help="전/후 수치와 영수증 1줄을 #총괄(사내 버스 info)로 보고")
    ap.add_argument("--no-bus", action="store_true", help="#총괄 wake 발송 생략")
    args = ap.parse_args(argv)

    if args.selftest:
        return 0 if run_selftest() else 1

    base_hermes = DEFAULT_HERMES
    nas_dst = pathlib.Path(NAS_DST)

    # 1) 드라이브 자동 수거
    if args.skip_remote:
        seen_data, _, _ = _read_json_safe(pathlib.Path(SEEN))
        seen_n = len((seen_data or {}).get("ids") or {}) if isinstance(seen_data, dict) else 0
        pickup_res = {"ok": True, "remote_total": 0, "pulled": [], "skipped": 0, "seen_ids_total": seen_n, "remote_skipped": True}
    else:
        pickup_res = run_remote_pickup(remote=REMOTE, nas_dst=nas_dst, seen_path=SEEN, dry_run=args.dry_run)

    # 2) 04 외부기술 흡수 -> 가치판단 -> 검증 -> 기존 스킬 반영 -> 실사용
    loop04_res = run_loop04_absorption(
        nas_dst=nas_dst,
        base_hermes=base_hermes,
        priority_files=pickup_res.get("pulled") or [],
        max_new=max(1, int(args.max_absorb)),
        apply_skills=bool(args.apply_skills),
        dry_run=bool(args.dry_run),
    )

    # 3) 08 실화면 측정 -> 설계 -> 수정 연결 -> 재측정 순환
    loop08_res = run_loop08_screen_cycle(
        base_hermes=base_hermes,
        skip_live_http=bool(args.skip_live_http),
        remeasure_5apps=bool(args.remeasure_5apps),
        dry_run=bool(args.dry_run),
    )

    # 4) 통합 영수증 저장
    unified = {
        "ok": bool(pickup_res.get("ok", True)) and bool(loop04_res.get("ok", True)) and bool(loop08_res.get("ok", True)),
        "schema": "closed_loop_04_08.v1",
        "ticket": "270102-133",
        "generated_at": _now_iso(),
        "dry_run": bool(args.dry_run),
        "pickup": {
            "ok": pickup_res.get("ok"),
            "remote_total": pickup_res.get("remote_total", 0),
            "pulled": len(pickup_res.get("pulled") or []),
            "pulled_names": (pickup_res.get("pulled") or [])[:10],
            "skipped": pickup_res.get("skipped", 0),
            "seen_ids_total": pickup_res.get("seen_ids_total", 0),
            "err": pickup_res.get("err"),
        },
        "loop04": loop04_res,
        "loop08": {
            "ok": loop08_res.get("ok"),
            "disabled": loop08_res.get("disabled", False),
            "metrics": loop08_res.get("metrics"),
            "remeasure_recommended": loop08_res.get("remeasure_recommended"),
            "remeasure_delta": loop08_res.get("remeasure_delta"),
            "design_specs_count": len(loop08_res.get("design_specs") or []),
            "boundary_excluded_count": len(loop08_res.get("boundary_excluded") or []),
            "completed_fixes_since_last_audit": loop08_res.get("completed_fixes_since_last_audit"),
            "written": loop08_res.get("written"),
        },
    }
    unified_path = base_hermes / UNIFIED_LATEST_REL
    if not args.dry_run:
        ok_u, err_u = _atomic_write_json(unified_path, unified)
        unified["unified_receipt"] = str(unified_path) if ok_u else f"ERR:{err_u}"

    # 5) 기존 신규 수거 #총괄 wake 유지 + 옵트인 --report-hq info 보고
    pulled_list = pickup_res.get("pulled") or []
    if pulled_list and not args.dry_run and not args.no_bus and team_bus is not None:
        team_bus.send(
            "#총괄",
            f"📥 [헤르메스 프로젝트 공동수거함 자동 수거] {len(pulled_list)}건: {', '.join(pulled_list[:5])}",
            source="pickle_1",
            kind="wake",
        )

    hq_res = None
    if args.report_hq:
        summary_line = format_hq_report(loop04_res, loop08_res, pickup_res)
        if team_bus is not None:
            idem = f"loop04_08_270102_133_{time.strftime('%Y%m%d_%H%M')}"
            hq_res = team_bus.send(
                "#총괄",
                summary_line,
                source="gemini_auto_2",
                kind="info",
                ticket="270102-133",
                idem_key=idem,
                dry_run=bool(args.dry_run),
            )
        else:
            hq_res = {"ok": False, "error": "team_bus_unavailable"}

    out = {
        "ok": unified["ok"],
        "remote_total": pickup_res.get("remote_total", 0),
        "pulled": len(pulled_list),
        "skipped": pickup_res.get("skipped", 0),
        "loop04": {
            "evaluated": loop04_res.get("evaluated_this_run", 0),
            "total_receipts": loop04_res.get("total_receipts", 0),
            "feedback_rate_pct": loop04_res.get("feedback_rate_pct"),
            "verification_rate_pct": loop04_res.get("verification_rate_pct"),
            "wife_couple_blocked": loop04_res.get("wife_couple_blocked_count", 0),
        },
        "loop08": {
            "live_http": f"{(loop08_res.get('metrics') or {}).get('live_http_ok', 0)}/{(loop08_res.get('metrics') or {}).get('live_http_total', 0)}",
            "dynamic_defects_personal": (loop08_res.get("metrics") or {}).get("dynamic_defects_personal"),
            "design_specs": len(loop08_res.get("design_specs") or []),
            "boundary_excluded": len(loop08_res.get("boundary_excluded") or []),
            "remeasure_recommended": loop08_res.get("remeasure_recommended"),
            "delta_status": (loop08_res.get("remeasure_delta") or {}).get("status"),
        },
        "unified_receipt": unified.get("unified_receipt"),
    }
    if hq_res is not None:
        out["hq_report"] = hq_res
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
