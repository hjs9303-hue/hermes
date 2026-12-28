#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""glossary_and_repro_capsule.py — 📖 38+40번: 공식 용어 사전 + 역사 재현 캡슐 (0원 · 읽기 전용)

한 줄 요약:
  옛 이름·별칭·한글 별명을 정본 경로/ID로 즉시 번역해 중복 부품 생성을 막고(38번),
  regression_cases.json 의 실제 회귀 사례를 작은 캡슐 JSON으로 뽑아 격리 환경에서
  1초 안에 재현 검증한다(40번).

무엇을 하나:
  · resolve <이름>           : aliases 테이블 + state/library_catalog_v1.json 연동.
                               옛 이름·별칭·한글 별명 → 정본 ID·정본 경로·카탈로그 6필드.
                               모르면 정직하게 UNKNOWN (지어내지 않음).
  · capsule export --case ID : regression_cases.json 의 실제 사례 1건 →
                               입력값·코드 버전(sha256)·환경 조건을 담은 작은 캡슐 JSON(repro_capsule_v1).
  · capsule replay <json|->  : 캡슐의 무결성(sha256) 확인 + 입력값으로 케이스 ID·문구·개수 규칙을
                               순수 stdlib 로 다시 계산해 격리(임시 디렉터리)에서 재현.
                               핵심 재현은 1초 예산(elapsed_ms < 1000) 안에 끝난다.
                               --with-module 을 주면 현재 라이브 모듈도 임시 상태 디렉터리에서
                               한 번 더 실행해 같은 ID가 나오는지 교차 확인한다(별도 측정).
  · capsule list             : regression_cases.json 사례 목록(케이스 ID 찾기용).
  · aliases                  : 지금 품고 있는 별칭 테이블 전체 출력.
  · selftest                 : 격리 자체시험(임시 폴더만 사용 · 라이브 상태 읽기/쓰기 0).
  · status                   : 경로·롤백 스위치·항목 수.

재사용(새 저장소 0 · 새 데몬/타이머/DB 0 · 삭제 0):
  ~/.hermes/state/library_catalog_v1.json   — 부품 색인(읽기만). 별칭 해석 결과에 domain·map_shelf·role 붙임.
  ~/.hermes/state/regression_cases.json     — 회귀 오답노트(읽기만). capsule export 원본.
  ~/.hermes/state/glossary_aliases_v1.json  — (선택) 추가 별칭 파일. 있으면 읽어서 합친다(쓰지 않음).
  ~/.hermes/scripts/zr_modules/regression_auto_vaccine.py · qa_ratchet_guards.py
                                            — (선택) capsule replay --with-module 교차실행에만 사용.

1초 롤백:
  GLOSSARY_CAPSULE_V1=0 → 아무 파일도 읽지 않고 ROLLBACK_SAFE_STOP(rc 0).

경로 우선순위(격리 시험용):
  GLOSSARY_STATE_DIR / QA_RATCHET_STATE_DIR > ~/.hermes/state
  GLOSSARY_CATALOG_PATH  > <state_dir>/library_catalog_v1.json
  GLOSSARY_CASES_PATH / QA_RATCHET_CASES_PATH > <state_dir>/regression_cases.json
  GLOSSARY_SCRIPTS_DIR   > 이 스크립트 옆(zr_modules 있으면) > <state_dir>/../scripts

읽기 전용 원칙:
  운영 상태 파일(~/.hermes/state/*) 쓰기 0 · 삭제 0. capsule replay 의 임시 파일은
  tempfile.TemporaryDirectory 안에만 만들고 끝나면 사라진다.
"""
from __future__ import annotations

import argparse
import contextlib
import hashlib
import importlib
import io
import json
import os
import platform
import socket
import sys
import tempfile
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

# ───────────────────────────── 상수 ─────────────────────────────
VERSION = "1.0.0"
SCHEMA_RESOLVE = "glossary_resolve_v1"
SCHEMA_CAPSULE = "repro_capsule_v1"
SCHEMA_REPLAY = "repro_replay_v1"
SCHEMA_CASES = "qa_regression_cases_v1"
SCHEMA_ALIAS_FILE = "glossary_aliases_v1"
ENV_TOGGLE = "GLOSSARY_CAPSULE_V1"
ENV_BUDGET_MS = "GLOSSARY_REPLAY_BUDGET_MS"
DEFAULT_BUDGET_MS = 1000.0
_OFF = ("0", "false", "off", "no", "")
KST = timezone(timedelta(hours=9))
EXTRA_ALIAS_FILE = "glossary_aliases_v1.json"
CAPSULE_KINDS = ("vaccine_repeat", "verify_fail", "generic_regression")

REPLAY_RULES = {
    "vaccine_repeat": "id=vac_sha1(cause_key)[:12] · hits==fail_count · detail='💉 예방주사(같은 원인 N회): hint' · N>=2",
    "verify_fail": "id=rc_sha1(ticket|guard|reason|artifact|detail[:160])[:12] · detail 세그먼트(py_compile OK/존재) · verdict=hold",
    "generic_regression": "id=rc_sha1(ticket|guard|reason|artifact|detail[:160])[:12] · reason/verdict 일치",
}

# 원인(source)별 책임 스크립트(코드 버전 기록용). 없으면 missing=true 로 정직하게 남긴다.
CODE_OWNERS = {
    "vaccine_repeat": [
        "scripts/zr_modules/regression_auto_vaccine.py",
        "scripts/zr_modules/qa_ratchet_guards.py",
    ],
    "verify_fail": [
        "scripts/queue_auto_verify.py",
        "scripts/zr_modules/qa_ratchet_guards.py",
    ],
    "generic_regression": [
        "scripts/zr_modules/qa_ratchet_guards.py",
    ],
}

# ───────────────────────────── aliases 테이블 (38번) ─────────────────────────────
# 한 항목 = 같은 뜻의 이름 묶음 → 정본 ID 1개 + 정본 경로 1개.
# 근거는 모두 이 공장 문서·라이브 실측에서 확인한 것만 (지어낸 별명 금지).
ALIASES: list[dict] = [
    # ── 파일 정본 · 옛 이름(shim/wrapper) ──
    {"id": "intake_contract", "kind": "file", "path": "scripts/intake_contract.py",
     "label": "코드팩 접수 계약(단일 정본)",
     "aliases": ["codepack_intake_contract.py", "codepack_intake_contract",
                 "코드팩 접수 계약", "코드팩 검사 계약", "코드팩 인테이크 계약"],
     "note": "261228 S2 1원화 — codepack_intake_contract.py는 재export deprecated wrapper. 실제 호출자 drive_box_0token_sync.sh는 import intake_contract."},
    {"id": "qa_core", "kind": "file", "path": "scripts/zr_modules/qa_core.py",
     "label": "앱 정밀 검수기 본체(무토큰 Playwright)",
     "aliases": ["app_deep_qa.py", "app_deep_qa", "앱 정밀 검수기", "앱딥QA", "앱 심층 QA"],
     "note": "261225 분할 — app_deep_qa.py는 SHIM(target=zr_modules.qa_core). 롤백 QA_SUP_SPLIT_V1=0"},
    {"id": "supervisor_core", "kind": "file", "path": "scripts/zr_modules/supervisor_core.py",
     "label": "협업 큐 감독관 본체",
     "aliases": ["factory_supervisor.py", "factory_supervisor", "협업 큐 감독관", "감독관 코어", "팩토리 슈퍼바이저"],
     "note": "261225 분할 — factory_supervisor.py는 SHIM(target=zr_modules.supervisor_core). 롤백 QA_SUP_SPLIT_V1=0"},
    {"id": "qa_ratchet_guards", "kind": "file", "path": "scripts/zr_modules/qa_ratchet_guards.py",
     "label": "QA 래칫 가드(회귀 오답노트·AST 가드)",
     "aliases": ["ast_recursion_guard.py", "ast_recursion_guard", "QA 래칫 가드", "QA래칫가드",
                 "회귀 오답노트 가드", "qa_ratchet_guards.py"],
     "note": "ast_recursion_guard.py는 얇은 호환 별칭(로직 중복 0). 오답노트 케이스 ID 규칙 _case_id가 여기에 있다. 롤백 QA_RATCHET_V1=0"},
    {"id": "regression_auto_vaccine", "kind": "file", "path": "scripts/zr_modules/regression_auto_vaccine.py",
     "label": "실패 자동 백신(예방주사 공장)",
     "aliases": ["regression_auto_vaccine.py", "예방주사 공장", "예방주사", "자동 백신", "자동 예방주사", "자동백신"],
     "note": "같은 원인 2회+ → regression_cases.json에 vac_* 예방주사 케이스 승격. 롤백 REGRESSION_AUTO_VACCINE_V1=0"},
    {"id": "queue_auto_verify", "kind": "file", "path": "scripts/queue_auto_verify.py",
     "label": "완료 티켓 자동 검증 워커",
     "aliases": ["queue_auto_verify.py", "자동검증 워커", "완료 자동검증", "큐 자동검증", "자동 검증 워커"],
     "note": "5분마다 완료 티켓 검증. 실패 시 qa_ratchet_guards.latch_regression으로 rc_* 오답노트 래치(source=queue_auto_verify, 롤백 QA_RATCHET_WIRE_V1=0)"},
    {"id": "work_core", "kind": "file", "path": "scripts/work_core.py",
     "label": "작업코어(5단 작업 파이프라인)",
     "aliases": ["work_core.py", "작업코어", "작업 코어", "워크코어"],
     "note": "N100_MAP 정본 진입점 work_core.py run --ticket … 롤백 WORK_CORE_FLOW_V1=0"},
    {"id": "queue_board", "kind": "file", "path": "scripts/queue_board.py",
     "label": "백로그 큐 보드(번호표)",
     "aliases": ["queue_board.py", "큐보드", "큐 보드", "번호표", "번호표 보드"],
     "note": "백로그 정본 큐 local_queue/백로그_큐/* 조작은 queue_board.py로만."},
    {"id": "free_preflight", "kind": "file", "path": "scripts/free_preflight.py",
     "label": "출발 전 무료 사전점검",
     "aliases": ["free_preflight.py", "출발 전 사전점검", "출발 전 준비물 검사", "무료 사전점검", "프리플라이트"],
     "note": "작업 출발 전 준비물·예방주사 확인 훅(regression_cases.json의 백신 경고를 읽는 곳)."},
    {"id": "zero_token_diag_matcher", "kind": "file", "path": "scripts/zero_token_diag_matcher.py",
     "label": "막힘 자동 통역기(0원 진단 매처)",
     "aliases": ["zero_token_diag_matcher.py", "막힘 자동 통역기", "0원 진단 매처", "진단 매처", "제로토큰 진단"],
     "note": "13번 흡수 — BLOCKED 코드표·장애 원인 0원 매칭. 롤백 ZERO_DIAG_MATCHER_V1=0"},
    {"id": "map5_real_gap_scanner", "kind": "file", "path": "scripts/map5_real_gap_scanner.py",
     "label": "5지도 빈틈 스캐너",
     "aliases": ["map5_real_gap_scanner.py", "5지도 빈틈 스캐너", "빈틈 스캐너", "map5 스캐너"],
     "note": "22·49번 흡수 — 5지도(조사·코드·반례·의존·성과) 빈틈 전수 스캔. 롤백 MAP5_GAP_SCANNER_V1=0"},
    {"id": "impact_valid_gate", "kind": "file", "path": "scripts/impact_valid_gate.py",
     "label": "부품 변경 영향지도·유효기간 게이트",
     "aliases": ["impact_valid_gate.py", "영향도 유효성 게이트", "영향지도 게이트", "영향 유효성", "SHA 유효기간 게이트"],
     "note": "1·3번 흡수 — dependency_mesh 기반 영향지도 + 옛 영수증 SHA 차단. 롤백 IMPACT_VALID_GATE_V1=0"},
    {"id": "codepack_conveyor", "kind": "file", "path": "scripts/codepack_conveyor.py",
     "label": "코드팩 자동수거 컨베이어",
     "aliases": ["codepack_conveyor.py", "코드팩 컨베이어", "코드팩 자동수거", "코드팩 자동수거 컨베이어"],
     "note": "아이디어1 코드팩 자동 흡수. 롤백 CODEPACK_CONVEYOR_V1=0"},
    {"id": "state_based_4gate_router", "kind": "concept", "path": "scripts/shift_codex_day_router.py",
     "concept": "상태 기반 4관문",
     "label": "실시간 상태 기반 4관문 라우터",
     "aliases": ["shift_codex_day_router.py", "shift_codex_day_router",
                 "상태 기반 4관문", "상태기반 4관문", "4관문 라우터", "밤낮 교대제", "밤/낮 시계 교대제",
                 "밤낮 시계 교대제", "시계 교대제"],
     "note": "v1 밤/낮 시계 교대제 폐지 → v2 실시간 상태 4관문(① load1<10 ② codex_auto 빈손 ③ 파일 충돌 0 ④ STOP 0). 롤백 STATE_BASED_ROUTER_V1=0"},
    {"id": "glossary_and_repro_capsule", "kind": "file", "path": "scripts/glossary_and_repro_capsule.py",
     "label": "공식 용어 사전 + 역사 재현 캡슐(이 스크립트)",
     "aliases": ["glossary_and_repro_capsule.py", "공식 용어 사전", "용어 사전", "용어사전",
                 "역사 재현 캡슐", "재현 캡슐"],
     "note": "38+40번 흡수 — resolve / capsule export·replay. 롤백 GLOSSARY_CAPSULE_V1=0"},

    # ── 상태 파일 ──
    {"id": "queue_db", "kind": "db", "path": "state/queue.db",
     "label": "백로그 정본 큐 DB",
     "aliases": ["queue.db", "tickets_wal.db", "tickets_wal", "옛 티켓 미러 DB", "티켓 WAL DB"],
     "note": "옛 중복 미러 tickets_wal.db → 정본 state/queue.db 단일 입구(LEGACY_DB_SINGLE_ENTRY_V1)."},
    {"id": "library_catalog", "kind": "data", "path": "state/library_catalog_v1.json",
     "label": "중앙 도서관 색인(5지도 카탈로그)",
     "aliases": ["library_catalog_v1.json", "library_catalog", "중앙 도서관 색인", "도서관 색인",
                 "도서관 카탈로그", "5지도 색인"],
     "note": "670개 부품 색인(domain·map_shelf·role·status). resolve가 여기서 카탈로그 정보를 붙인다. 롤백 LIBRARY_TAGGER_V1=0"},
    {"id": "regression_cases", "kind": "data", "path": "state/regression_cases.json",
     "label": "회귀 오답노트(케이스 저장소)",
     "aliases": ["regression_cases.json", "오답노트", "회귀 오답노트", "회귀 케이스", "반려 사례 노트"],
     "note": "qa_regression_cases_v1 — rc_* / vac_* 케이스. capsule export 원본."},
    {"id": "regression_latch", "kind": "data", "path": "state/regression_latch.json",
     "label": "영구 회귀 래치",
     "aliases": ["regression_latch.json", "영구 회귀 래치", "회귀 래치"],
     "note": "한 번 고친 버그 영구 가드 목록(regression_latch.py check)."},
    {"id": "queue_failure_counters", "kind": "data", "path": "state/queue_failure_counters.json",
     "label": "실패 원인별 카운터",
     "aliases": ["queue_failure_counters.json", "실패 카운터", "실패 횟수 장부", "실패 원인 카운터"],
     "note": "예방주사 승격의 입력 카운터(timeout_no_heartbeat 등)."},
    {"id": "waste_guard_3rules", "kind": "rule", "path": "local_rules/waste_guard_3rules.txt",
     "label": "중간 낭비 금지 3원칙",
     "aliases": ["waste_guard_3rules.txt", "waste_guard_3rules", "낭비 금지 3원칙",
                 "중간 낭비 금지 3원칙", "낭비금지3원칙"],
     "note": "잠금 대기 2회(30초) 상한 · 반복 읽기 금지 · 무거운 실험 금지."},
    {"id": "n100_map", "kind": "doc", "path": "N100_MAP.md",
     "label": "N100 작업장 1분 정본 지도",
     "aliases": ["N100_MAP.md", "N100_MAP", "1분 정본 지도", "정본 지도", "N100 지도"],
     "note": "새 세션은 작업 전 이 1페이지만 먼저 읽는다."},

    # ── 스킬(호환 심링크 → core-* 정본). 나머지 심링크는 resolve가 실제 심링크를 읽어 즉시 해석 ──
    {"id": "skill_zero_token_toolbox", "kind": "skill", "path": "skills/core-zero-token/zero-token-toolbox",
     "label": "스킬 정본: 제로토큰 툴박스",
     "aliases": ["skills/zero-token-toolbox", "zero-token-toolbox"],
     "note": "호환 심링크 skills/zero-token-toolbox → core-zero-token/zero-token-toolbox."},
    {"id": "skill_ops", "kind": "skill", "path": "skills/core-safety-backup-auth/ops",
     "label": "스킬 정본: ops",
     "aliases": ["skills/ops"],
     "note": "호환 심링크 skills/ops → core-safety-backup-auth/ops."},
    {"id": "skill_investment", "kind": "skill", "path": "skills/core-invest-engine/investment",
     "label": "스킬 정본: investment",
     "aliases": ["skills/investment"],
     "note": "호환 심링크 skills/investment → core-invest-engine/investment."},
    {"id": "skill_human_ui_design", "kind": "skill", "path": "skills/core-app-ui-design/human-ui-design",
     "label": "스킬 정본: human-ui-design",
     "aliases": ["skills/human-ui-design", "human-ui-design"],
     "note": "호환 심링크 skills/human-ui-design → core-app-ui-design/human-ui-design."},
    {"id": "skill_knowledge", "kind": "skill", "path": "skills/core-study-textbook/knowledge",
     "label": "스킬 정본: knowledge",
     "aliases": ["skills/knowledge"],
     "note": "호환 심링크 skills/knowledge → core-study-textbook/knowledge."},

    # ── 폐기된 유물(261225) — 이름을 다시 만들지 말 것 ──
    {"id": "retired_relics_261225", "kind": "retired", "path": "",
     "label": "폐기된 유물(재사용 금지)",
     "aliases": ["free_team_prework.py", "prework_supply.py", "auto_split_hold.py",
                 "full_app_qa.py", "eyecheck_zero_guard.py"],
     "note": "261225 유물 폐기 — 재사용 금지. 새 부품을 다시 만들지 말고 core_kit.find_part()/N100_MAP 확인."},
]


# ───────────────────────────── 환경·경로 ─────────────────────────────

def enabled() -> bool:
    """GLOSSARY_CAPSULE_V1=0 이면 전 기능 우회(1초 롤백)."""
    return str(os.environ.get(ENV_TOGGLE, "1")).strip().lower() not in _OFF


def now_iso() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def _state_dir() -> Path:
    d = os.environ.get("GLOSSARY_STATE_DIR") or os.environ.get("QA_RATCHET_STATE_DIR")
    if d:
        return Path(d)
    return Path.home() / ".hermes" / "state"


def _hermes_root() -> Path:
    return _state_dir().parent


def catalog_path() -> Path:
    v = os.environ.get("GLOSSARY_CATALOG_PATH")
    return Path(v) if v else (_state_dir() / "library_catalog_v1.json")


def cases_path() -> Path:
    v = os.environ.get("GLOSSARY_CASES_PATH") or os.environ.get("QA_RATCHET_CASES_PATH")
    return Path(v) if v else (_state_dir() / "regression_cases.json")


def scripts_dir() -> Path:
    v = os.environ.get("GLOSSARY_SCRIPTS_DIR")
    if v:
        return Path(v)
    here = Path(__file__).resolve().parent
    if (here / "zr_modules").is_dir():
        return here
    cand = _hermes_root() / "scripts"
    if (cand / "zr_modules").is_dir():
        return cand
    return here


def budget_ms() -> float:
    try:
        return float(os.environ.get(ENV_BUDGET_MS, DEFAULT_BUDGET_MS) or DEFAULT_BUDGET_MS)
    except (TypeError, ValueError):
        return DEFAULT_BUDGET_MS


def _load_json(path: Path):
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            return json.load(fh)
    except Exception:
        return None


def _digest(obj) -> str:
    raw = json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


def _int(v) -> int:
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def _rollback_stop() -> dict:
    return {
        "ok": True, "enabled": False, "skipped": True,
        "status": "ROLLBACK_SAFE_STOP", "verdict": "SKIPPED",
        "bypassed": "%s=0" % ENV_TOGGLE,
        "message": "GLOSSARY_CAPSULE_V1=0 — 아무것도 읽지 않고 안전 정지.",
    }


# ───────────────────────────── 38번: 공식 용어 사전(resolve) ─────────────────────────────

def _norm_query(q) -> str:
    s = str(q if q is not None else "").strip().strip("`'\"")
    s = s.replace("\\", "/").strip()
    s = s.replace("~/.hermes/", "").replace("~/.hermes", "")
    if "/.hermes/" in s:
        s = s.split("/.hermes/", 1)[1]
    s = s.lstrip("/")
    while s.startswith("./"):
        s = s[2:]
    return s


def _extra_alias_entries() -> list[dict]:
    """(선택) state/glossary_aliases_v1.json 이 있으면 읽어서 합친다. 쓰지 않는다."""
    p = _state_dir() / EXTRA_ALIAS_FILE
    d = _load_json(p)
    out: list[dict] = []
    if isinstance(d, dict) and isinstance(d.get("entries"), list):
        for e in d["entries"]:
            if isinstance(e, dict) and e.get("id") is not None:
                out.append(e)
    return out


def all_entries() -> list[dict]:
    return list(ALIASES) + _extra_alias_entries()


def _entry_keys(e: dict) -> list[str]:
    keys: list[str] = []
    eid = str(e.get("id") or "")
    path = str(e.get("path") or "")
    if eid:
        keys.append(eid)
    if path:
        keys.append(path)
        base = path.rsplit("/", 1)[-1]
        keys.append(base)
        if "." in base:
            keys.append(base.rsplit(".", 1)[0])
    for a in (e.get("aliases") or []):
        keys.append(str(a))
    return keys


def _alias_index(entries: list[dict]) -> dict[str, dict]:
    idx: dict[str, dict] = {}
    for e in entries:
        for k in _entry_keys(e):
            kk = _norm_query(k).lower()
            if kk and kk not in idx:
                idx[kk] = e
    return idx


def _catalog_entries():
    d = _load_json(catalog_path())
    if isinstance(d, dict) and isinstance(d.get("entries"), dict):
        return d["entries"]
    return None


def _catalog_meta(c: dict) -> dict:
    return {k: c.get(k) for k in ("domain", "map_shelf", "role", "size_kb", "lines", "status")}


def resolve_name(query) -> dict:
    """옛 이름·별칭·한글 별명 → 정본 ID/경로. 모르면 정직하게 UNKNOWN."""
    out = {"schema": SCHEMA_RESOLVE, "version": VERSION, "query": str(query if query is not None else ""),
           "enabled": True}
    if not enabled():
        out.update(_rollback_stop())
        out["resolved"] = False
        return out
    t0 = time.perf_counter()
    qn = _norm_query(query)
    ql = qn.lower()
    out["normalized"] = qn
    if not ql:
        out.update({"ok": False, "resolved": False, "status": "UNKNOWN", "match": "none",
                    "canonical_id": None, "canonical_path": None,
                    "message": "빈 이름 — 해석할 이름이 없다."})
        out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        return out

    entries = all_entries()
    idx = _alias_index(entries)
    cat = _catalog_entries()
    root = _hermes_root()

    e = idx.get(ql)
    match = "alias"
    if e is not None:
        path = str(e.get("path") or "")
        eid = str(e.get("id") or "")
        canon_keys = {_norm_query(eid).lower()}
        if path:
            canon_keys.add(_norm_query(path).lower())
            canon_keys.add(path.rsplit("/", 1)[-1].lower())
            base = path.rsplit("/", 1)[-1]
            if "." in base:
                canon_keys.add(base.rsplit(".", 1)[0].lower())
        match = "canonical" if ql in canon_keys and (ql == _norm_query(eid).lower() or ql == _norm_query(path).lower()
                                                     or (path and ql == path.rsplit("/", 1)[-1].lower())) else "alias"
        path = str(e.get("path") or "")
        exists = bool(path) and (root / path).exists()
        cat_meta = None
        in_cat = False
        if path and cat is not None and path in cat and isinstance(cat[path], dict):
            in_cat = True
            cat_meta = _catalog_meta(cat[path])
        res = {
            "ok": True, "resolved": True, "status": "RESOLVED", "match": match,
            "canonical_id": str(e.get("id") or ""),
            "kind": str(e.get("kind") or "file"),
            "label": str(e.get("label") or ""),
            "canonical_path": path,
            "canonical_abs": str(root / path) if path else "",
            "exists": exists,
            "in_catalog": in_cat,
            "catalog": cat_meta,
            "aliases": [str(a) for a in (e.get("aliases") or [])],
            "note": str(e.get("note") or ""),
            "reusable": str(e.get("kind") or "") != "retired",
            "source": "aliases_table",
        }
        if e.get("concept"):
            res["concept"] = str(e.get("concept"))
        res["line"] = _resolve_line(query, res)
        res["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 2)
        out.update(res)
        return out

    # 2) library_catalog_v1.json 색인에서 찾기 (정본 경로 키 또는 이름)
    if cat:
        key = qn
        if key in cat:
            return _resolve_from_catalog(out, query, key, cat, root, t0)
        hits = sorted(k for k, v in cat.items()
                      if k.lower() == ql or (isinstance(v, dict) and str(v.get("name") or "").lower() == ql))
        if len(hits) == 1:
            return _resolve_from_catalog(out, query, hits[0], cat, root, t0)
        if len(hits) > 1:
            out.update({"ok": False, "resolved": False, "status": "AMBIGUOUS", "match": "catalog",
                        "candidates": hits, "canonical_id": None, "canonical_path": None,
                        "message": "카탈로그에 같은 이름이 %d개 — 후보 중 하나를 정본 경로로 지정하세요." % len(hits)})
            out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 2)
            return out

    # 3) 실제 심링크(호환 경로)면 정본 실경로로 즉시 해석
    if qn:
        p = root / qn
        try:
            is_link = p.is_symlink()
        except OSError:
            is_link = False
        if is_link:
            try:
                real = p.resolve()
                rroot = root.resolve()
                rel = str(real.relative_to(rroot))
            except Exception:
                rel = ""
            if rel:
                res = {
                    "ok": True, "resolved": True, "status": "RESOLVED", "match": "symlink",
                    "canonical_id": "symlink:" + rel, "kind": "skill" if rel.startswith("skills/") else "file",
                    "label": os.path.basename(rel.rstrip("/")), "canonical_path": rel,
                    "canonical_abs": str(root / rel), "exists": (root / rel).exists(),
                    "in_catalog": False, "catalog": None, "aliases": [qn], "note": "호환 심링크 → 정본 실경로",
                    "reusable": True, "source": "symlink",
                }
                res["line"] = _resolve_line(query, res)
                res["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 2)
                out.update(res)
                return out

    out.update({
        "ok": False, "resolved": False, "status": "UNKNOWN", "match": "none",
        "canonical_id": None, "canonical_path": None,
        "candidates": [],
        "message": "aliases 테이블·library_catalog_v1.json 모두에 없음 — 새 부품 만들기 전 core_kit.find_part()/parts_index 확인.",
    })
    out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 2)
    return out


def _resolve_from_catalog(out: dict, query, key: str, cat: dict, root: Path, t0: float) -> dict:
    c = cat.get(key) if isinstance(cat.get(key), dict) else {}
    base = key.rsplit("/", 1)[-1]
    res = {
        "ok": True, "resolved": True, "status": "RESOLVED", "match": "catalog",
        "canonical_id": "catalog:" + key, "kind": "file", "label": base,
        "canonical_path": key, "canonical_abs": str(root / key),
        "exists": (root / key).exists(), "in_catalog": True, "catalog": _catalog_meta(c),
        "aliases": [base], "note": "library_catalog_v1.json 색인에서 찾음(별칭 테이블에 없음).",
        "reusable": True, "source": "library_catalog_v1",
    }
    res["line"] = _resolve_line(query, res)
    res["elapsed_ms"] = round((time.perf_counter() - t0) * 1000, 2)
    out.update(res)
    return out


def _resolve_line(query, res: dict) -> str:
    tgt = res.get("canonical_path") or res.get("canonical_id") or ""
    extra = ""
    if res.get("concept"):
        extra = " [%s]" % res["concept"]
    return "%s → %s (%s%s%s)" % (
        query, tgt, res.get("label") or res.get("kind") or "",
        extra, "" if res.get("reusable", True) else " · 재사용 금지")


# ───────────────────────────── 40번: 역사 재현 캡슐(export/replay) ─────────────────────────────

def _classify_case(case: dict) -> str:
    if isinstance(case.get("vaccine"), dict) or str(case.get("source") or "") == "auto_vaccine":
        return "vaccine_repeat"
    if str(case.get("reason") or "") == "verify_fail" or str(case.get("source") or "") == "queue_auto_verify":
        return "verify_fail"
    return "generic_regression"


def _rc_case_id(c: dict) -> str:
    """qa_ratchet_guards._case_id 와 같은 공식(명시 id 없을 때)."""
    sig = "|".join([
        str(c.get("ticket_id") or ""),
        str(c.get("guard") or ""),
        str(c.get("reason") or ""),
        str(c.get("artifact") or ""),
        str(c.get("detail") or "")[:160],
    ])
    return "rc_" + hashlib.sha1(sig.encode("utf-8", "ignore")).hexdigest()[:12]


def _vac_case_id(v: dict) -> str:
    """regression_auto_vaccine._new_vaccine_case 와 같은 공식."""
    key = str(v.get("cause_key") or "")
    if not key:
        return ""
    return "vac_" + hashlib.sha1(key.encode("utf-8")).hexdigest()[:12]


def _detail_stats(detail: str) -> dict:
    segs = [s.strip() for s in str(detail or "").split(";") if s.strip()]
    okn = sum(1 for s in segs if s.endswith("py_compile OK"))
    exist = sum(1 for s in segs if s.endswith("존재"))
    return {"segments": len(segs), "py_compile_ok": okn, "exists": exist}


def _case_input(case: dict, kind: str) -> dict:
    inp = {
        "ticket_id": str(case.get("ticket_id") or ""),
        "source": str(case.get("source") or ""),
        "guard": str(case.get("guard") or ""),
        "layer": str(case.get("layer") or ""),
        "reason": str(case.get("reason") or ""),
        "verdict": str(case.get("verdict") or ""),
        "status": str(case.get("status") or ""),
        "hits": _int(case.get("hits")),
        "first_seen": str(case.get("first_seen") or ""),
        "last_seen": str(case.get("last_seen") or ""),
        "artifact": str(case.get("artifact") or ""),
        "detail": str(case.get("detail") or ""),
    }
    if kind == "vaccine_repeat":
        v = case.get("vaccine") if isinstance(case.get("vaccine"), dict) else {}
        inp["vaccine"] = {
            "schema": str(v.get("schema") or ""),
            "cause_key": str(v.get("cause_key") or ""),
            "cause": str(v.get("cause") or ""),
            "hint": str(v.get("hint") or ""),
            "fail_count": _int(v.get("fail_count")),
            "tickets": [str(t) for t in (v.get("tickets") or [])],
            "sources": [str(s) for s in (v.get("sources") or [])],
            "rollback": str(v.get("rollback") or ""),
        }
        tickets = inp["vaccine"]["tickets"]
        top = tickets[0] if tickets else (inp["ticket_id"] or "probe")
        cause = inp["vaccine"]["cause"] or inp["reason"]
        inp["probe_counters"] = {"tickets": {top: {cause: inp["vaccine"]["fail_count"]}}}
    return inp


def _case_expect(case: dict, kind: str, inp: dict) -> dict:
    cid = str(case.get("id") or "")
    exp = {"case_id": cid, "reason": str(case.get("reason") or ""), "verdict": str(case.get("verdict") or ""),
           "hits": _int(case.get("hits"))}
    if kind == "vaccine_repeat":
        v = inp["vaccine"]
        rid = _vac_case_id(v)
        exp.update({
            "id_rule": "vac_sha1(cause_key)[:12]",
            "recomputed_id": rid, "id_match": rid == cid,
            "fail_count": _int(v.get("fail_count")),
            "detail_format": "💉 예방주사(같은 원인 {fail_count}회): {hint}",
            "min_count": 2,
        })
    else:
        rid = _rc_case_id(inp)
        exp.update({"id_rule": "rc_sha1(ticket_id|guard|reason|artifact|detail[:160])[:12]",
                    "recomputed_id": rid, "id_match": rid == cid})
        if kind == "verify_fail":
            st = _detail_stats(inp["detail"])
            exp.update({"detail_segments": st["segments"], "detail_py_compile_ok": st["py_compile_ok"],
                        "detail_exists": st["exists"]})
    return exp


def _code_versions(kind: str) -> dict:
    root = _hermes_root()
    out = {}
    for rel in CODE_OWNERS.get(kind, []):
        p = root / rel
        try:
            if p.is_file():
                raw = p.read_bytes()
                out[rel] = {"sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw)}
            else:
                out[rel] = {"missing": True}
        except OSError:
            out[rel] = {"missing": True}
    return out


def _environment() -> dict:
    return {
        "host": socket.gethostname(),
        "platform": "%s-%s" % (platform.system(), platform.machine()),
        "python": platform.python_version(),
        "tz": "Asia/Seoul",
        "utc_offset": "+09:00",
        "source_schema": SCHEMA_CASES,
        "toggles": {ENV_TOGGLE: "1"},
    }


def _summary_line(case: dict, kind: str) -> str:
    cid = str(case.get("id") or "")
    if kind == "vaccine_repeat":
        v = case.get("vaccine") if isinstance(case.get("vaccine"), dict) else {}
        return "예방주사 %s 원인 반복(%d회) — %s" % (v.get("cause") or case.get("reason"), _int(v.get("fail_count")), cid)
    if kind == "verify_fail":
        return "자동검증 실패 %s — %s" % (case.get("ticket_id") or "", cid)
    return "회귀 사례 %s — %s" % (case.get("reason") or "", cid)


def build_capsule(case_id: str) -> tuple[dict | None, dict | None]:
    """regression_cases.json 의 사례 1건 → 작은 캡슐 JSON. (capsule, error) 반환."""
    if not enabled():
        return None, _rollback_stop()
    src = cases_path()
    data = _load_json(src)
    if not isinstance(data, dict) or not isinstance(data.get("cases"), list):
        return None, {"ok": False, "status": "CASES_NOT_FOUND", "cases_path": str(src),
                      "message": "regression_cases.json 이 없거나 schema 가 다름"}
    cases = [c for c in data["cases"] if isinstance(c, dict)]
    case = next((c for c in cases if str(c.get("id") or "") == str(case_id)), None)
    if case is None:
        return None, {"ok": False, "status": "CASE_NOT_FOUND", "case_id": str(case_id),
                      "available": [str(c.get("id") or "") for c in cases],
                      "message": "그 id의 회귀 케이스가 없음"}
    kind = _classify_case(case)
    inp = _case_input(case, kind)
    exp = _case_expect(case, kind, inp)
    cap = {
        "schema": SCHEMA_CAPSULE,
        "version": VERSION,
        "exported_at": now_iso(),
        "case_id": str(case.get("id") or ""),
        "kind": kind,
        "summary": _summary_line(case, kind),
        "input": inp,
        "code_version": _code_versions(kind),
        "environment": _environment(),
        "expect": exp,
        "replay_rule": REPLAY_RULES[kind],
    }
    base = {k: v for k, v in cap.items() if k not in ("capsule_id", "integrity_sha256")}
    cap["capsule_id"] = "cap_" + _digest(base)[:12]
    cap["integrity_sha256"] = _digest(cap)
    return cap, None


def _module_check_vaccine(inp: dict, cid: str, scripts: Path) -> dict:
    mod = scripts / "zr_modules" / "regression_auto_vaccine.py"
    if not mod.is_file():
        return {"ran": False, "skipped": True, "reason": "module_not_found",
                "module": str(mod), "ok": True}
    t0 = time.perf_counter()
    old_env = {k: os.environ.get(k) for k in ("QA_RATCHET_STATE_DIR", "REGRESSION_AUTO_VACCINE_V1")}
    added_path = False
    try:
        with tempfile.TemporaryDirectory(prefix="glossary_capsule_") as td:
            st = Path(td) / "state"
            st.mkdir(parents=True, exist_ok=True)
            (st / "regression_cases.json").write_text(
                json.dumps({"schema": SCHEMA_CASES, "cases": [], "updated_at": None}), encoding="utf-8")
            probe = inp.get("probe_counters") or {"tickets": {}}
            (st / "queue_failure_counters.json").write_text(
                json.dumps({"version": 1, "tickets": probe.get("tickets") or {}}), encoding="utf-8")
            os.environ["QA_RATCHET_STATE_DIR"] = str(st)
            os.environ["REGRESSION_AUTO_VACCINE_V1"] = "1"
            sp = str(scripts)
            if sp not in sys.path:
                sys.path.insert(0, sp)
                added_path = True
            m = importlib.import_module("zr_modules.regression_auto_vaccine")
            out = m.scan(promote=True)
            produced = [str(p.get("case_id") or "") for p in out.get("promoted") or []]
            data = _load_json(st / "regression_cases.json") or {}
            ids = [str(c.get("id") or "") for c in (data.get("cases") or []) if isinstance(c, dict)]
            hit = next((c for c in (data.get("cases") or []) if isinstance(c, dict) and c.get("id") == cid), None)
            ok = bool(hit) and cid in produced and str(hit.get("reason") or "") == str(inp.get("reason") or "")
            return {
                "ran": True, "skipped": False, "ok": ok,
                "module": str(mod),
                "module_sha256": hashlib.sha256(mod.read_bytes()).hexdigest(),
                "produced_case_id": produced[0] if produced else "",
                "case_id_match": cid in ids,
                "produced_fail_count": _int(((hit or {}).get("vaccine") or {}).get("fail_count")) if hit else 0,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2),
                "isolated_state_dir": True,
            }
    except Exception as exc:  # 정직하게 실패를 기록
        return {"ran": True, "skipped": False, "ok": False, "module": str(mod),
                "error": "%s: %s" % (type(exc).__name__, str(exc)[:200]),
                "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2), "isolated_state_dir": True}
    finally:
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        if added_path:
            try:
                sys.path.remove(str(scripts))
            except ValueError:
                pass


def _module_check_verify_fail(inp: dict, cid: str, scripts: Path) -> dict:
    mod = scripts / "zr_modules" / "qa_ratchet_guards.py"
    if not mod.is_file():
        return {"ran": False, "skipped": True, "reason": "module_not_found",
                "module": str(mod), "ok": True}
    t0 = time.perf_counter()
    old_env = {k: os.environ.get(k) for k in ("QA_RATCHET_STATE_DIR", "QA_RATCHET_V1", "REGRESSION_AUTO_VACCINE_V1")}
    added_path = False
    try:
        with tempfile.TemporaryDirectory(prefix="glossary_capsule_") as td:
            st = Path(td) / "state"
            st.mkdir(parents=True, exist_ok=True)
            (st / "regression_cases.json").write_text(
                json.dumps({"schema": SCHEMA_CASES, "cases": [], "updated_at": None}), encoding="utf-8")
            (st / "queue_failure_counters.json").write_text(json.dumps({"version": 1, "tickets": {}}), encoding="utf-8")
            os.environ["QA_RATCHET_STATE_DIR"] = str(st)
            os.environ["QA_RATCHET_V1"] = "1"
            os.environ["REGRESSION_AUTO_VACCINE_V1"] = "0"
            sp = str(scripts)
            if sp not in sys.path:
                sys.path.insert(0, sp)
                added_path = True
            q = importlib.import_module("zr_modules.qa_ratchet_guards")
            args = {"ticket_id": inp.get("ticket_id") or "", "source": inp.get("source") or "queue_auto_verify",
                    "reason": inp.get("reason") or "verify_fail", "guard": inp.get("guard") or "queue_auto_verify",
                    "detail": inp.get("detail") or "", "verdict": inp.get("verdict") or "hold"}
            r = q.latch_regression(args)
            ok = bool(r.get("ok")) and str(r.get("id") or "") == cid
            return {
                "ran": True, "skipped": False, "ok": ok,
                "module": str(mod),
                "module_sha256": hashlib.sha256(mod.read_bytes()).hexdigest(),
                "produced_case_id": str(r.get("id") or ""),
                "case_id_match": str(r.get("id") or "") == cid,
                "added": bool(r.get("added")),
                "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2),
                "isolated_state_dir": True,
            }
    except Exception as exc:
        return {"ran": True, "skipped": False, "ok": False, "module": str(mod),
                "error": "%s: %s" % (type(exc).__name__, str(exc)[:200]),
                "elapsed_ms": round((time.perf_counter() - t0) * 1000, 2), "isolated_state_dir": True}
    finally:
        for k, v in old_env.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v
        if added_path:
            try:
                sys.path.remove(str(scripts))
            except ValueError:
                pass


def replay_capsule(cap, *, with_module: bool = False) -> dict:
    """캡슐 1건을 격리(임시 계산)로 재현 검증. 핵심 재현 elapsed_ms < 1000 예산."""
    out = {"schema": SCHEMA_REPLAY, "version": VERSION, "enabled": True}
    if not enabled():
        out.update(_rollback_stop())
        return out
    t0 = time.perf_counter()
    checks: list[dict] = []

    def check(name: str, ok: bool, detail: str = "", skipped: bool = False) -> bool:
        checks.append({"name": name, "ok": True if skipped else bool(ok), "skipped": bool(skipped),
                       "detail": str(detail)[:240]})
        return bool(ok)

    if not isinstance(cap, dict) or cap.get("schema") != SCHEMA_CAPSULE:
        out.update({"ok": False, "verdict": "CAPSULE_CORRUPT", "status": "BAD_SCHEMA",
                    "checks": [], "message": "repro_capsule_v1 스키마가 아님"})
        return out

    cid = str(cap.get("case_id") or "")
    kind = str(cap.get("kind") or "")
    out["case_id"] = cid
    out["kind"] = kind
    out["capsule_id"] = str(cap.get("capsule_id") or "")

    # 1) 무결성
    body = {k: v for k, v in cap.items() if k != "integrity_sha256"}
    calc = _digest(body)
    given = str(cap.get("integrity_sha256") or "")
    integrity_ok = check("integrity_sha256", given == calc, "given=%s calc=%s" % (given[:12], calc[:12]))
    base = {k: v for k, v in cap.items() if k not in ("capsule_id", "integrity_sha256")}
    check("capsule_id", str(cap.get("capsule_id") or "") == "cap_" + _digest(base)[:12],
          str(cap.get("capsule_id") or ""))
    check("kind_known", kind in CAPSULE_KINDS, kind)

    inp = cap.get("input") if isinstance(cap.get("input"), dict) else {}
    exp = cap.get("expect") if isinstance(cap.get("expect"), dict) else {}

    if kind == "vaccine_repeat":
        v = inp.get("vaccine") if isinstance(inp.get("vaccine"), dict) else {}
        ck = str(v.get("cause_key") or "")
        rid = _vac_case_id(v)
        check("id_recompute", rid == cid and bool(ck), "recomputed=%s recorded=%s" % (rid, cid))
        check("expect_id_match", str(exp.get("recomputed_id") or "") == cid and bool(exp.get("id_match")),
              "expect.recomputed_id=%s" % exp.get("recomputed_id"))
        fc = _int(v.get("fail_count"))
        hits = _int(inp.get("hits"))
        check("hits_eq_fail_count", fc == hits == _int(exp.get("hits")), "hits=%s fail_count=%s" % (hits, fc))
        check("threshold_min2", fc >= 2, "fail_count=%s" % fc)
        rebuilt = "💉 예방주사(같은 원인 %d회): %s" % (fc, str(v.get("hint") or ""))
        check("detail_rebuilt", str(inp.get("detail") or "") == rebuilt, rebuilt[:80])
        check("cause_consistent",
              str(v.get("cause") or "") == str(inp.get("reason") or "") == str(exp.get("reason") or ""),
              "cause=%s reason=%s" % (v.get("cause"), inp.get("reason")))
        check("rollback_note", str(v.get("rollback") or "") == "REGRESSION_AUTO_VACCINE_V1=0",
              str(v.get("rollback") or ""))
        probe = inp.get("probe_counters") if isinstance(inp.get("probe_counters"), dict) else {}
        pt = probe.get("tickets") if isinstance(probe.get("tickets"), dict) else {}
        pcount = sum(_int(vv.get(str(v.get("cause") or inp.get("reason") or ""))) for vv in pt.values() if isinstance(vv, dict))
        check("probe_counters_sum", pcount == fc, "probe_sum=%s fail_count=%s" % (pcount, fc))
    elif kind == "verify_fail":
        rid = _rc_case_id(inp)
        check("id_recompute", rid == cid, "recomputed=%s recorded=%s" % (rid, cid))
        check("expect_id_match", str(exp.get("recomputed_id") or "") == cid and bool(exp.get("id_match")),
              "expect.recomputed_id=%s" % exp.get("recomputed_id"))
        check("reason_verify_fail", str(inp.get("reason") or "") == "verify_fail" == str(exp.get("reason") or ""),
              str(inp.get("reason") or ""))
        check("verdict_hold", str(inp.get("verdict") or "") == "hold" == str(exp.get("verdict") or ""),
              str(inp.get("verdict") or ""))
        st = _detail_stats(inp.get("detail") or "")
        exp_st = {"segments": _int(exp.get("detail_segments")), "py_compile_ok": _int(exp.get("detail_py_compile_ok")),
                  "exists": _int(exp.get("detail_exists"))}
        check("detail_stats_match", st == exp_st and st["segments"] >= 1, "calc=%s expect=%s" % (st, exp_st))
        check("detail_has_pycompile", st["py_compile_ok"] >= 1, "py_compile_ok=%d" % st["py_compile_ok"])
    elif kind == "generic_regression":
        rid = _rc_case_id(inp)
        check("id_recompute", rid == cid, "recomputed=%s recorded=%s" % (rid, cid))
        check("expect_id_match", str(exp.get("recomputed_id") or "") == cid and bool(exp.get("id_match")),
              "expect.recomputed_id=%s" % exp.get("recomputed_id"))
        check("reason_present", bool(str(inp.get("reason") or "")), str(inp.get("reason") or ""))
        check("verdict_match", str(inp.get("verdict") or "") == str(exp.get("verdict") or ""),
              str(inp.get("verdict") or ""))
    else:
        check("kind_known", False, kind)

    core_ms = round((time.perf_counter() - t0) * 1000, 2)
    budget = budget_ms()
    under = core_ms <= budget
    check("under_budget_ms", under, "elapsed_ms=%.2f budget_ms=%.0f" % (core_ms, budget))
    core_ok = all(c["ok"] for c in checks)
    if not integrity_ok:
        verdict = "CAPSULE_CORRUPT"
    else:
        verdict = "REPRODUCED" if core_ok else "REPLAY_FAIL"

    mod_res = None
    if with_module and integrity_ok and kind in ("vaccine_repeat", "verify_fail"):
        scripts = scripts_dir()
        if kind == "vaccine_repeat":
            mod_res = _module_check_vaccine(inp, cid, scripts)
        else:
            mod_res = _module_check_verify_fail(inp, cid, scripts)
        if mod_res.get("ran") and not mod_res.get("ok"):
            verdict = "REPLAY_FAIL"

    total_ms = round((time.perf_counter() - t0) * 1000, 2)
    passed = sum(1 for c in checks if c["ok"] and not c["skipped"])
    skipped = sum(1 for c in checks if c["skipped"])
    out.update({
        "ok": verdict == "REPRODUCED",
        "verdict": verdict,
        "case_id": cid,
        "kind": kind,
        "checks": checks,
        "checks_total": len(checks),
        "checks_passed": passed,
        "checks_skipped": skipped,
        "checks_failed": len(checks) - passed - skipped,
        "elapsed_ms": core_ms,
        "budget_ms": budget,
        "under_1s": under,
        "total_elapsed_ms": total_ms,
        "isolated": True,
        "live_state_writes": 0,
        "module_check": mod_res,
    })
    return out


# ───────────────────────────── CLI ─────────────────────────────

def _print_json(obj) -> None:
    txt = json.dumps(obj, ensure_ascii=False, indent=2)
    try:
        print(txt)
    except UnicodeEncodeError:
        sys.stdout.buffer.write((txt + "\n").encode("utf-8"))


def cmd_resolve(argv) -> int:
    ap = argparse.ArgumentParser(prog="glossary_and_repro_capsule.py resolve")
    ap.add_argument("name", help="옛 이름·별칭·한글 별명·경로")
    a = ap.parse_args(argv)
    res = resolve_name(a.name)
    _print_json(res)
    if res.get("status") == "ROLLBACK_SAFE_STOP":
        return 0
    return 0 if res.get("resolved") else 1


def cmd_aliases(argv) -> int:
    ap = argparse.ArgumentParser(prog="glossary_and_repro_capsule.py aliases")
    ap.add_argument("--json", action="store_true", help="전체 항목(aliases 포함) JSON")
    a = ap.parse_args(argv)
    if not enabled():
        _print_json(_rollback_stop())
        return 0
    entries = all_entries()
    rows = [{"id": e.get("id"), "kind": e.get("kind"), "path": e.get("path"),
             "label": e.get("label"), "aliases": e.get("aliases") or [], "note": e.get("note") or ""}
            for e in entries]
    if a.json:
        _print_json({"schema": "glossary_aliases_v1", "version": VERSION, "count": len(rows), "entries": rows})
    else:
        _print_json({"schema": "glossary_aliases_v1", "version": VERSION, "count": len(rows),
                     "alias_count": sum(len(r["aliases"]) for r in rows)})
        for r in rows:
            print("%-28s %-8s %-52s %s" % (r["id"], r["kind"], r["path"] or "-", r["label"]))
    return 0


def cmd_capsule(argv) -> int:
    ap = argparse.ArgumentParser(prog="glossary_and_repro_capsule.py capsule")
    sub = ap.add_subparsers(dest="action", required=True)

    ap_exp = sub.add_parser("export", help="regression_cases.json 사례 → 캡슐 JSON")
    ap_exp.add_argument("--case", required=True, dest="case_id")
    ap_exp.add_argument("--out", default="", help="캡슐 JSON 저장 경로(선택)")
    ap_exp.add_argument("--info", action="store_true", help="캡슐 대신 요약 정보 출력")
    ap_exp.add_argument("--json", action="store_true")

    ap_rep = sub.add_parser("replay", help="캡슐 JSON → 격리 재현 검증")
    ap_rep.add_argument("path", help="캡슐 JSON 파일 경로 또는 - (표준입력)")
    ap_rep.add_argument("--with-module", action="store_true",
                        help="현재 라이브 모듈도 임시 상태 디렉터리에서 교차실행(별도 측정)")
    ap_rep.add_argument("--json", action="store_true")

    ap_lst = sub.add_parser("list", help="regression_cases.json 사례 목록")
    ap_lst.add_argument("--json", action="store_true")

    a = ap.parse_args(argv)
    if not enabled():
        _print_json(_rollback_stop())
        return 0

    if a.action == "export":
        cap, err = build_capsule(a.case_id)
        if err is not None:
            _print_json(err)
            return 0 if err.get("status") == "ROLLBACK_SAFE_STOP" else 1
        txt = json.dumps(cap, ensure_ascii=False, indent=2)
        if a.out:
            try:
                outp = Path(a.out)
                outp.parent.mkdir(parents=True, exist_ok=True)
                outp.write_text(txt + "\n", encoding="utf-8")
            except OSError as exc:
                _print_json({"ok": False, "status": "OUT_WRITE_FAILED", "error": str(exc)[:200]})
                return 1
        if a.info or a.json:
            compact = json.dumps(cap, ensure_ascii=False, separators=(",", ":"))
            _print_json({"ok": True, "status": "EXPORTED", "case_id": cap["case_id"], "kind": cap["kind"],
                         "capsule_id": cap["capsule_id"], "capsule_bytes_compact": len(compact.encode("utf-8")),
                         "capsule_bytes_pretty": len(txt.encode("utf-8")),
                         "integrity_sha256": cap["integrity_sha256"], "out": a.out or ""})
        else:
            _print_json(cap)
        return 0

    if a.action == "replay":
        if a.path == "-":
            try:
                cap = json.loads(sys.stdin.read())
            except Exception as exc:
                _print_json({"schema": SCHEMA_REPLAY, "ok": False, "verdict": "CAPSULE_CORRUPT",
                             "status": "BAD_JSON", "error": str(exc)[:200]})
                return 1
        else:
            p = Path(a.path)
            cap = _load_json(p)
            if cap is None:
                _print_json({"schema": SCHEMA_REPLAY, "ok": False, "verdict": "CAPSULE_CORRUPT",
                             "status": "CAPSULE_NOT_FOUND", "path": str(p)})
                return 1
        res = replay_capsule(cap, with_module=bool(a.with_module))
        _print_json(res)
        if res.get("status") == "ROLLBACK_SAFE_STOP":
            return 0
        return 0 if res.get("verdict") == "REPRODUCED" else 1

    if a.action == "list":
        data = _load_json(cases_path())
        cases = [c for c in (data.get("cases") if isinstance(data, dict) else []) or [] if isinstance(c, dict)]
        rows = [{"id": c.get("id"), "kind": _classify_case(c), "source": c.get("source"), "reason": c.get("reason"),
                 "ticket_id": c.get("ticket_id"), "hits": _int(c.get("hits")), "status": c.get("status"),
                 "verdict": c.get("verdict")} for c in cases]
        _print_json({"schema": "regression_cases_list_v1", "cases_path": str(cases_path()),
                     "updated_at": data.get("updated_at") if isinstance(data, dict) else None,
                     "count": len(rows), "cases": rows})
        return 0
    return 2


def cmd_status(argv) -> int:
    ap = argparse.ArgumentParser(prog="glossary_and_repro_capsule.py status")
    ap.parse_args(argv)
    if not enabled():
        _print_json(_rollback_stop())
        return 0
    entries = all_entries()
    cat = _catalog_entries()
    _print_json({
        "schema": "glossary_capsule_status_v1", "version": VERSION, "enabled": True,
        "rollback_env": ENV_TOGGLE + "=0",
        "entries": len(entries), "embedded_aliases": len(ALIASES),
        "extra_alias_file": str(_state_dir() / EXTRA_ALIAS_FILE),
        "state_dir": str(_state_dir()),
        "catalog_path": str(catalog_path()), "catalog_loaded": bool(cat),
        "catalog_entries": len(cat) if cat else 0,
        "cases_path": str(cases_path()), "cases_exists": cases_path().is_file(),
        "scripts_dir": str(scripts_dir()),
        "vaccine_module": (scripts_dir() / "zr_modules" / "regression_auto_vaccine.py").is_file(),
        "ratchet_module": (scripts_dir() / "zr_modules" / "qa_ratchet_guards.py").is_file(),
        "budget_ms": budget_ms(),
    })
    return 0


# ───────────────────────────── 자체시험(격리) ─────────────────────────────

def _capture(argv) -> tuple[int, str]:
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        try:
            rc = main(argv)
        except SystemExit as exc:  # argparse 오류
            rc = int(exc.code or 0)
    return rc, buf.getvalue()


def selftest() -> int:
    results: list[tuple[str, bool, str]] = []

    def ck(name: str, cond, detail: str = "") -> bool:
        ok = bool(cond)
        results.append((name, ok, str(detail)[:200]))
        return ok

    t_start = time.perf_counter()
    saved_env = {k: os.environ.get(k) for k in (
        "GLOSSARY_STATE_DIR", "QA_RATCHET_STATE_DIR", "GLOSSARY_CATALOG_PATH", "GLOSSARY_CASES_PATH",
        "QA_RATCHET_CASES_PATH", "GLOSSARY_SCRIPTS_DIR", ENV_TOGGLE, ENV_BUDGET_MS)}

    with tempfile.TemporaryDirectory(prefix="glossary_capsule_selftest_") as td:
        root = Path(td)
        state = root / "state"
        state.mkdir(parents=True, exist_ok=True)
        try:
            for k in ("GLOSSARY_STATE_DIR", "QA_RATCHET_STATE_DIR", "GLOSSARY_CATALOG_PATH",
                      "GLOSSARY_CASES_PATH", "QA_RATCHET_CASES_PATH", "GLOSSARY_SCRIPTS_DIR", ENV_TOGGLE):
                os.environ.pop(k, None)
            os.environ["GLOSSARY_STATE_DIR"] = str(state)

            # ── 격리 픽스처: 카탈로그 + 실제 파일 모양 + 스킬 심링크 ──
            cat = {"schema": "CENTRAL_LIBRARY_CATALOG_V1", "entries": {
                "scripts/intake_contract.py": {"name": "intake_contract.py", "domain": "work",
                                               "map_shelf": "02_code", "role": "monolith",
                                               "size_kb": 16.4, "lines": 321, "status": "live"},
                "scripts/foo_part.py": {"name": "foo_part.py", "domain": "tools", "map_shelf": "02_code",
                                        "role": "satellite", "size_kb": 1.0, "lines": 12, "status": "live"},
                "scripts/dup_a.py": {"name": "same.py", "domain": "tools", "map_shelf": "02_code",
                                     "role": "satellite", "size_kb": 1.0, "lines": 12, "status": "live"},
                "scripts/dup_b.py": {"name": "same.py", "domain": "tools", "map_shelf": "02_code",
                                     "role": "satellite", "size_kb": 1.0, "lines": 12, "status": "live"},
            }}
            (state / "library_catalog_v1.json").write_text(json.dumps(cat, ensure_ascii=False), encoding="utf-8")
            (root / "scripts").mkdir(parents=True, exist_ok=True)
            (root / "scripts" / "intake_contract.py").write_text("# fixture\n", encoding="utf-8")
            (root / "skills" / "core-x" / "foo").mkdir(parents=True, exist_ok=True)
            (root / "skills" / "legacy_link").symlink_to("core-x/foo")

            # ── 1) resolve: 옛 이름 → 정본 ──
            r = resolve_name("codepack_intake_contract.py")
            ck("resolve_old_to_canonical", r.get("resolved") and r.get("canonical_path") == "scripts/intake_contract.py"
               and r.get("canonical_id") == "intake_contract", r.get("line", ""))
            ck("resolve_alias_match", r.get("match") == "alias" and r.get("in_catalog") is True
               and (r.get("catalog") or {}).get("domain") == "work", str(r.get("catalog")))
            ck("resolve_exists_true", r.get("exists") is True, str(r.get("canonical_abs")))
            r = resolve_name("~/.hermes/scripts/intake_contract.py")
            ck("resolve_path_normalize", r.get("resolved") and r.get("match") == "canonical"
               and r.get("canonical_path") == "scripts/intake_contract.py", r.get("match", ""))
            r = resolve_name("tickets_wal.db")
            ck("resolve_tickets_wal_to_queue_db", r.get("canonical_path") == "state/queue.db"
               and r.get("kind") == "db", r.get("line", ""))
            r = resolve_name("shift_codex_day_router.py")
            ck("resolve_shift_router_to_4gate", r.get("canonical_id") == "state_based_4gate_router"
               and r.get("concept") == "상태 기반 4관문" and "4관문" in str(r.get("label")),
               r.get("line", ""))
            r = resolve_name("밤낮 교대제")
            ck("resolve_korean_alias", r.get("canonical_id") == "state_based_4gate_router", r.get("line", ""))
            r = resolve_name("오답노트")
            ck("resolve_korean_오답노트", r.get("canonical_path") == "state/regression_cases.json", r.get("line", ""))
            r = resolve_name("예방주사 공장")
            ck("resolve_korean_vaccine", r.get("canonical_path") == "scripts/zr_modules/regression_auto_vaccine.py",
               r.get("line", ""))
            r = resolve_name("free_team_prework.py")
            ck("resolve_retired_not_reusable", r.get("resolved") and r.get("kind") == "retired"
               and r.get("reusable") is False, r.get("line", ""))
            # 카탈로그 단독(별칭 테이블에 없는 이름)
            r = resolve_name("foo_part.py")
            ck("resolve_catalog_only", r.get("match") == "catalog"
               and r.get("canonical_path") == "scripts/foo_part.py" and r.get("in_catalog") is True,
               r.get("line", ""))
            r = resolve_name("same.py")
            ck("resolve_catalog_ambiguous", r.get("status") == "AMBIGUOUS" and r.get("resolved") is False
               and len(r.get("candidates") or []) == 2, str(r.get("candidates")))
            r = resolve_name("skills/legacy_link")
            ck("resolve_symlink", r.get("match") == "symlink"
               and r.get("canonical_path") == "skills/core-x/foo", r.get("line", ""))
            r = resolve_name("no_such_part_zzz_981")
            ck("resolve_unknown_honest", r.get("status") == "UNKNOWN" and r.get("resolved") is False
               and r.get("ok") is False and r.get("canonical_path") is None, r.get("status", ""))
            r = resolve_name("")
            ck("resolve_empty_unknown", r.get("status") == "UNKNOWN", r.get("status", ""))
            # (선택) 추가 별칭 파일 병합
            (state / EXTRA_ALIAS_FILE).write_text(json.dumps({"schema": SCHEMA_ALIAS_FILE, "entries": [
                {"id": "extra_part", "kind": "file", "path": "scripts/foo_part.py", "label": "추가별칭부품",
                 "aliases": ["엑스트라부품"], "note": "selftest"}]}, ensure_ascii=False), encoding="utf-8")
            r = resolve_name("엑스트라부품")
            ck("resolve_extra_alias_file", r.get("canonical_id") == "extra_part", r.get("line", ""))
            (state / EXTRA_ALIAS_FILE).unlink()
            r = resolve_name("엑스트라부품")
            ck("resolve_extra_alias_removed", r.get("status") == "UNKNOWN", r.get("status", ""))

            # ── 2) 캡슐 픽스처: 회귀 케이스 3종 ──
            h = hashlib.sha1
            det = "alpha.py: py_compile OK; beta.py: py_compile OK; 문서.md: 존재; gamma.py: py_compile OK"
            rc_id = "rc_" + h(("|".join(["T-VERIFY", "queue_auto_verify", "verify_fail", "", det[:160]])).encode()).hexdigest()[:12]
            vac_ck = "fail:timeout_no_heartbeat|counter"
            vac_id = "vac_" + h(vac_ck.encode()).hexdigest()[:12]
            gen_id = "rc_" + h(("|".join(["T-GEN", "", "selftest_fake_reply", "", "detail-x"])).encode()).hexdigest()[:12]
            hint = "테스트 힌트: 20분 단위로 쪼개세요."
            cases_fx = {"schema": SCHEMA_CASES, "updated_at": "2026-12-28T11:10:04+09:00", "cases": [
                {"id": vac_id, "ticket_id": "T-LOAD", "source": "auto_vaccine", "guard": "auto_vaccine",
                 "layer": "preflight", "reason": "timeout_no_heartbeat",
                 "detail": "💉 예방주사(같은 원인 4회): " + hint, "artifact": "", "replay": "", "verdict": "warn",
                 "status": "open", "first_seen": "2026-12-28T11:10:04+09:00",
                 "last_seen": "2026-12-28T11:10:04+09:00", "hits": 4, "resolved_at": None,
                 "vaccine": {"schema": "regression_auto_vaccine_v1", "cause_key": vac_ck,
                             "cause": "timeout_no_heartbeat", "hint": hint, "fail_count": 4,
                             "tickets": ["T-LOAD", "T-OTHER"], "sources": ["queue_failure_counters"],
                             "rollback": "REGRESSION_AUTO_VACCINE_V1=0"}},
                {"id": rc_id, "ticket_id": "T-VERIFY", "source": "queue_auto_verify", "guard": "queue_auto_verify",
                 "layer": "", "reason": "verify_fail", "detail": det, "artifact": "", "replay": "",
                 "verdict": "hold", "status": "open", "first_seen": "2026-12-28T00:29:21+09:00",
                 "last_seen": "2026-12-28T00:29:21+09:00", "hits": 1, "resolved_at": None},
                {"id": gen_id, "ticket_id": "T-GEN", "source": "selftest", "guard": "",
                 "layer": "", "reason": "selftest_fake_reply", "detail": "detail-x", "artifact": "",
                 "replay": "", "verdict": "hold", "status": "open",
                 "first_seen": "2026-12-28T00:00:00+09:00", "last_seen": "2026-12-28T00:00:00+09:00",
                 "hits": 1, "resolved_at": None},
            ]}
            (state / "regression_cases.json").write_text(json.dumps(cases_fx, ensure_ascii=False), encoding="utf-8")

            # ── 3) capsule export/replay ──
            cap, err = build_capsule(vac_id)
            ck("export_vaccine_ok", err is None and isinstance(cap, dict) and cap.get("schema") == SCHEMA_CAPSULE,
               str(err))
            ck("export_vaccine_kind", cap and cap.get("kind") == "vaccine_repeat", cap.get("kind", "") if cap else "")
            ck("export_capsule_small", cap and len(json.dumps(cap, ensure_ascii=False, separators=(",", ":")).encode()) < 4096,
               "%d B" % (len(json.dumps(cap, ensure_ascii=False, separators=(",", ":")).encode()) if cap else -1))
            ck("export_integrity_and_id", cap and cap.get("capsule_id", "").startswith("cap_")
               and len(cap.get("integrity_sha256", "")) == 64, cap.get("capsule_id", "") if cap else "")
            rep = replay_capsule(cap)
            ck("replay_vaccine_reproduced", rep.get("verdict") == "REPRODUCED" and rep.get("ok") is True
               and rep.get("checks_failed") == 0, "%s/%s" % (rep.get("verdict"), rep.get("checks_passed")))
            ck("replay_under_1s", rep.get("under_1s") is True and float(rep.get("elapsed_ms", 9e9)) < 1000.0,
               "elapsed_ms=%s" % rep.get("elapsed_ms"))
            ck("replay_isolated_no_writes", "live_state_writes" in rep and rep.get("live_state_writes") == 0
               and rep.get("isolated") is True, "")
            repm = replay_capsule(cap, with_module=True)
            mc = repm.get("module_check") or {}
            ck("replay_with_module_skip_when_absent", repm.get("verdict") == "REPRODUCED"
               and (mc.get("skipped") is True or mc.get("ran") is True), str(mc)[:150])

            # 무결성 훼손 → CAPSULE_CORRUPT
            bad = json.loads(json.dumps(cap))
            bad["input"]["vaccine"]["fail_count"] = 3
            rbad = replay_capsule(bad)
            ck("replay_tamper_corrupt", rbad.get("verdict") == "CAPSULE_CORRUPT" and rbad.get("ok") is False,
               rbad.get("verdict", ""))
            # 재서명(무결성은 맞지만 값이 틀림) → REPLAY_FAIL
            bad2 = json.loads(json.dumps(cap))
            bad2["input"]["vaccine"]["cause_key"] = "fail:other|counter"
            bad2.pop("integrity_sha256", None)
            b0 = {k: v for k, v in bad2.items() if k != "capsule_id"}
            bad2["capsule_id"] = "cap_" + _digest(b0)[:12]
            bad2["integrity_sha256"] = _digest(bad2)
            rbad2 = replay_capsule(bad2)
            ck("replay_resigned_wrong_id_fails", rbad2.get("verdict") == "REPLAY_FAIL" and rbad2.get("ok") is False,
               rbad2.get("verdict", ""))
            rbad3 = replay_capsule({"schema": "something_else"})
            ck("replay_bad_schema_corrupt", rbad3.get("verdict") == "CAPSULE_CORRUPT", rbad3.get("verdict", ""))

            capv, errv = build_capsule(rc_id)
            ck("export_verify_fail_ok", errv is None and capv and capv.get("kind") == "verify_fail", str(errv))
            repv = replay_capsule(capv)
            ck("replay_verify_fail_reproduced", repv.get("verdict") == "REPRODUCED"
               and repv.get("checks_failed") == 0, "%s/%s" % (repv.get("verdict"), repv.get("checks_passed")))
            expv = (capv or {}).get("expect") or {}
            ck("verify_fail_detail_stats", expv.get("detail_segments") == 4
               and expv.get("detail_py_compile_ok") == 3 and expv.get("detail_exists") == 1, str(expv))

            capg, errg = build_capsule(gen_id)
            reps_g = replay_capsule(capg) if capg else {}
            ck("export_generic_and_replay", errg is None and (capg or {}).get("kind") == "generic_regression"
               and reps_g.get("verdict") == "REPRODUCED", "%s %s" % (errg, reps_g.get("verdict")))

            missing, merr = build_capsule("rc_doesnotexist0000")
            ck("export_case_not_found", missing is None and (merr or {}).get("status") == "CASE_NOT_FOUND",
               str((merr or {}).get("status")))

            # 라이브 상태 파일 읽기만 했는지: 픽스처 mtime/내용 그대로
            before = (state / "regression_cases.json").read_bytes()
            _ = replay_capsule(cap)
            ck("fixture_state_untouched", (state / "regression_cases.json").read_bytes() == before, "")

            # ── 4) CLI 경로(프로세스 내 캡처) ──
            rc, out = _capture(["resolve", "tickets_wal.db"])
            ok_cli = False
            try:
                ok_cli = json.loads(out).get("canonical_path") == "state/queue.db"
            except Exception:
                pass
            ck("cli_resolve_rc0", rc == 0 and ok_cli, "rc=%s" % rc)
            rc, out = _capture(["resolve", "zzz_unknown_name_77"])
            ok_unk = False
            try:
                ok_unk = json.loads(out).get("status") == "UNKNOWN"
            except Exception:
                pass
            ck("cli_resolve_unknown_rc1", rc == 1 and ok_unk, "rc=%s" % rc)
            cap_path = root / "cap_out.json"
            rc, out = _capture(["capsule", "export", "--case", vac_id, "--out", str(cap_path)])
            ok_exp = cap_path.is_file()
            try:
                ok_exp = ok_exp and json.loads(cap_path.read_text(encoding="utf-8")).get("schema") == SCHEMA_CAPSULE
            except Exception:
                ok_exp = False
            ck("cli_export_out_file", rc == 0 and ok_exp, "rc=%s" % rc)
            rc, out = _capture(["capsule", "replay", str(cap_path)])
            try:
                ok_rep = json.loads(out).get("verdict") == "REPRODUCED"
            except Exception:
                ok_rep = False
            ck("cli_replay_rc0", rc == 0 and ok_rep, "rc=%s" % rc)
            rc, out = _capture(["capsule", "list"])
            try:
                ok_lst = json.loads(out).get("count") == 3
            except Exception:
                ok_lst = False
            ck("cli_capsule_list", rc == 0 and ok_lst, "rc=%s" % rc)
            rc, out = _capture(["status"])
            try:
                ok_st = json.loads(out).get("enabled") is True
            except Exception:
                ok_st = False
            ck("cli_status", rc == 0 and ok_st, "rc=%s" % rc)

            # ── 5) 롤백 GLOSSARY_CAPSULE_V1=0 → 아무것도 읽지 않고 ROLLBACK_SAFE_STOP rc 0 ──
            os.environ[ENV_TOGGLE] = "0"
            r = resolve_name("tickets_wal.db")
            ck("rollback_resolve", r.get("status") == "ROLLBACK_SAFE_STOP" and r.get("resolved") is False
               and r.get("enabled") is False, str(r.get("status")))
            c2, e2 = build_capsule(vac_id)
            ck("rollback_export", c2 is None and (e2 or {}).get("status") == "ROLLBACK_SAFE_STOP",
               str((e2 or {}).get("status")))
            r2 = replay_capsule(cap)
            ck("rollback_replay", r2.get("status") == "ROLLBACK_SAFE_STOP" and r2.get("verdict") == "SKIPPED",
               str(r2.get("status")))
            rc, out = _capture(["resolve", "tickets_wal.db"])
            try:
                ok_rb = json.loads(out).get("status") == "ROLLBACK_SAFE_STOP"
            except Exception:
                ok_rb = False
            ck("rollback_cli_rc0", rc == 0 and ok_rb, "rc=%s" % rc)
            # 경로가 아예 없어도(읽기 0) 롤백은 안전 정지
            os.environ["GLOSSARY_STATE_DIR"] = str(root / "no_such_state_dir")
            r3 = resolve_name("tickets_wal.db")
            ck("rollback_reads_nothing", r3.get("status") == "ROLLBACK_SAFE_STOP", str(r3.get("status")))
            os.environ.pop(ENV_TOGGLE, None)
        finally:
            for k, v in saved_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    passed = sum(1 for _, ok, _ in results if ok)
    total = len(results)
    elapsed = round((time.perf_counter() - t_start) * 1000, 2)
    for name, ok, detail in results:
        print("[%s] %s%s" % ("PASS" if ok else "FAIL", name, (" — " + detail) if (detail and not ok) else ""))
    summary = {"schema": "glossary_capsule_selftest_v1", "ok": passed == total, "passed": passed,
               "total": total, "failed": total - passed, "elapsed_ms": elapsed}
    print(json.dumps(summary, ensure_ascii=False))
    return 0 if passed == total else 1


# ───────────────────────────── main ─────────────────────────────

def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd, rest = argv[0], argv[1:]
    if cmd == "resolve":
        return cmd_resolve(rest)
    if cmd == "aliases":
        return cmd_aliases(rest)
    if cmd == "capsule":
        return cmd_capsule(rest)
    if cmd == "status":
        return cmd_status(rest)
    if cmd == "selftest":
        ap = argparse.ArgumentParser(prog="glossary_and_repro_capsule.py selftest")
        ap.parse_args(rest)
        return selftest()
    print(json.dumps({"ok": False, "status": "UNKNOWN_COMMAND", "command": cmd,
                      "commands": ["resolve", "aliases", "capsule export|replay|list", "status", "selftest"]},
                     ensure_ascii=False))
    return 2


if __name__ == "__main__":
    sys.exit(main())
