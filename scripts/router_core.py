#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""router_core.py — N100 5대 축 통합 라우터(단일 진입점) · 261229 pickle_3_router5

한 줄 질의(--route "<작업 내용>") 하나로 N100의 5대 축을 동시에 조회해,
0원(무토큰) · 가장 빠른 축 우선으로 추천 순서 + 실제 실행 명령을 돌려준다.

5대 축
  1 script : scripts/zero_script_router.py (기존 스크립트 라우터 — 본체 수정 없이 그대로 감쌈)
  2 skill  : scripts/skill_router.py       (기존 스킬 라우터 — 본체 수정 없이 그대로 감쌈)
  3 llm    : scripts/free_llm_helper.py + state/llm_router.json (무료 티어 LLM 7역할)
  4 core   : 공용 코어 직접 호출 안내 (work_core · team_bus · research_core_5maps · stats_core · data_core · core_lock)
  5 watch  : 감시·일정/타이머/스캐너 (timer_hub · scan_registry · ui_dynamic_gate · pre_deploy_ui_gate · run_all_gates · policy_gate)

복리 연결(fail-open)
  state/stats_core_snapshot.json 이 있으면(통계코어) 추천 대상·질의와 겹치는
  고장/충돌/부하 주의 항목을 힌트로 붙인다. 파일이 없거나 깨져도 라우팅은 그대로 성공한다.

0원 · 롤백(1초)
  모든 축은 0원(무료)만 쓴다. ROUTER_CORE_V1=0 이면 어떤 축도 조회하지 않고
  bypass 로 끝난다(rc 0). 기존 라우터·맵 파일은 일절 수정하지 않는다(신규 파일 1개).

사용법
  router_core.py --route "<작업 내용>" [--json|--text]  5대 축 동시 조회 → 추천 순서 + 실행 명령
  router_core.py --axes [--json]                         5대 축 현황(소스·항목수·예상지연·0원 여부)
  router_core.py --selftest [--json]                     단위 테스트(5축 매칭·0원/속도 우선·통계 연계·롤백)

종료 코드: 0 성공 · 1 오류 · 2 인자 오류 · 4 자체시험 실패
"""
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import unicodedata
from concurrent.futures import ThreadPoolExecutor

VERSION = "261229.v1"
HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = HERE
HERMES_HOME = os.path.dirname(HERE)
STATE_DIR = os.environ.get("ROUTER_CORE_STATE_DIR") or os.path.join(HERMES_HOME, "state")

FLAG = "ROUTER_CORE_V1"
SNAPSHOT_ENV = "ROUTER_CORE_STATS_SNAPSHOT"
REGISTRY_ENV = "ROUTER_CORE_SCAN_REGISTRY"

AXIS_ORDER = ["script", "skill", "llm", "core", "watch"]  # 표시 순서(1~5)
AXIS_LABEL = {
    "script": "스크립트 축",
    "skill": "스킬 축",
    "llm": "무료LLM 축",
    "core": "코어 직접 호출 축",
    "watch": "감시·일정 축",
}
ORDER_RULE = "0원(무토큰)만 → 적합도 75% + 속도 25% → final 내림차순(동점: 빠른 축)"


def _enabled():
    """매 호출 시점 판정 — ROUTER_CORE_V1=0 이면 1초 안에 롤백(조회 0)."""
    return os.environ.get(FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _speed_score(est_ms):
    """예상 지연(ms) → 0~100 속도 점수(빠를수록 높음)."""
    try:
        ms = float(est_ms)
    except (TypeError, ValueError):
        ms = 9999.0
    if ms <= 25:
        return 100.0
    if ms <= 60:
        return 90.0
    if ms <= 150:
        return 70.0
    if ms <= 500:
        return 40.0
    return 15.0


def _final(h):
    return round(0.75 * float(h.get("relevance") or 0) + 0.25 * _speed_score(h.get("est_ms") or 999), 1)


def _run_json(cmd, timeout=6.0):
    """기존 라우터 CLI 호출 → (json|None, ms, err). 예외·실패도 밖으로 던지지 않는다(fail-open)."""
    t0 = time.perf_counter()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        ms = round((time.perf_counter() - t0) * 1000.0, 1)
        if p.returncode not in (0, 3):
            return None, ms, "rc=%s %s" % (p.returncode, (p.stderr or "").strip()[:120])
        out = (p.stdout or "").strip()
        if not out:
            return None, ms, "빈 출력"
        return json.loads(out), ms, ""
    except subprocess.TimeoutExpired:
        return None, round((time.perf_counter() - t0) * 1000.0, 1), "timeout"
    except Exception as e:  # noqa: BLE001 — 라우터는 어떤 축 실패도 견뎌야 한다
        return None, round((time.perf_counter() - t0) * 1000.0, 1), type(e).__name__


def _kw_score(text, low, keywords):
    """키워드 매칭 점수: 문장에 키워드가 있으면 키워드 길이만큼 합산(ASCII는 소문자 대조)."""
    score = 0
    matched = []
    for k in keywords or []:
        if not k:
            continue
        hit = (k in text) or (k.isascii() and k.lower() in low)
        if hit:
            score += max(1, len(k))
            matched.append(k)
    return score, matched


_MOD_CACHE = {}


def _get_mod(name):
    """기존 라우터 모듈을 인프로세스로 얇게 감싼다(수정 0). 실패하면 None → CLI 폴백."""
    if name in _MOD_CACHE:
        return _MOD_CACHE[name]
    mod = None
    try:
        if SCRIPTS not in sys.path:
            sys.path.insert(0, SCRIPTS)
        import importlib
        mod = importlib.import_module(name)
    except Exception:  # noqa: BLE001 — 모듈 문제 시 CLI 폴백
        mod = None
    _MOD_CACHE[name] = mod
    return mod


# ───────────────────────── 1. script 축 (zero_script_router 그대로 감쌈) ─────────────────────────
def _axis_script(q):
    zp = os.path.join(SCRIPTS, "zero_script_router.py")
    if not os.path.isfile(zp):
        return {"axis": "script", "status": "missing", "hits": [], "ms": 0.0, "note": "zero_script_router.py 없음"}
    data = None
    ms = 0.0
    err = ""
    via = "inproc"
    t0 = time.perf_counter()
    mod = _get_mod("zero_script_router")
    if mod is not None and hasattr(mod, "match"):
        try:
            data = mod.match(q)
            ms = round((time.perf_counter() - t0) * 1000.0, 1)
            log = getattr(mod, "_log_hit", None)  # CLI --match 와 같은 적중 기록 유지
            if callable(log):
                try:
                    log(data, None)
                except Exception:  # noqa: BLE001
                    pass
        except Exception as e:  # noqa: BLE001
            data = None
            err = type(e).__name__
    if data is None:
        data, ms, err = _run_json([sys.executable, zp, "--match", q, "--json"])
        via = "cli"
    if data is None:
        return {"axis": "script", "status": "error", "hits": [], "ms": ms, "note": err, "via": via}
    if data.get("blocked"):
        return {"axis": "script", "status": "blocked", "hits": [], "ms": ms,
                "note": str(data.get("blocked_reason") or ""), "via": via}
    hits = []
    for h in (data.get("hits") or []):
        try:
            score = int(h.get("score") or 0)
        except (TypeError, ValueError):
            score = 0
        if score <= 0:
            continue
        script = str(h.get("script") or "")
        sid = str(h.get("id") or "")
        if not script:
            continue
        safe = bool(h.get("safe_readonly"))
        rel = min(100, 12 + score * 8)
        if safe:
            # 읽기 전용 allowlist 스크립트는 router consume(고정 인자·실행 1건)로 안전 실행
            cmd = "python3 %s --consume %s --json" % (zp, shlex.quote(q))
        else:
            cmd = "python3 %s" % script
        hits.append({
            "axis": "script", "id": sid, "name": os.path.basename(script), "target": script,
            "relevance": rel, "est_ms": 45, "zero_won": True, "command": cmd,
            "raw_command": "python3 %s" % script,
            "detail": str(h.get("desc") or ""), "tier": h.get("tier"),
            "safe_readonly": safe, "matched": h.get("hits") or [],
        })
    return {"axis": "script", "status": "ok", "hits": hits, "ms": ms, "note": "", "via": via}


# ───────────────────────── 2. skill 축 (skill_router 그대로 감쌈) ─────────────────────────
def _axis_skill(q):
    sp = os.path.join(SCRIPTS, "skill_router.py")
    if not os.path.isfile(sp):
        return {"axis": "skill", "status": "missing", "hits": [], "ms": 0.0, "note": "skill_router.py 없음"}
    data = None
    ms = 0.0
    err = ""
    via = "inproc"
    t0 = time.perf_counter()
    native = os.environ.get("SKILL_ROUTER_N100", "1").strip().lower() not in ("0", "false", "off", "no")
    mod = _get_mod("skill_router") if native else None
    if mod is not None and hasattr(mod, "match"):
        try:
            data = mod.match(q)
            ms = round((time.perf_counter() - t0) * 1000.0, 1)
        except Exception as e:  # noqa: BLE001
            data = None
            err = type(e).__name__
    if data is None:
        data, ms, err = _run_json([sys.executable, sp, "--match", q, "--json"])
        via = "cli"
    if data is None:
        return {"axis": "skill", "status": "error", "hits": [], "ms": ms, "note": err, "via": via}
    if data.get("blocked"):
        return {"axis": "skill", "status": "blocked", "hits": [], "ms": ms,
                "note": str(data.get("blocked_reason") or ""), "via": via}
    hits = []
    for s in (data.get("skills") or []):
        try:
            score = int(s.get("score") or 0)
        except (TypeError, ValueError):
            score = 0
        if score <= 0:
            continue  # fallback(점수 0) 은 매칭 아님
        name = str(s.get("name") or "")
        path = str(s.get("path") or "")
        if not name:
            continue
        rel = min(100, 15 + score * 18)
        pillar = str(s.get("pillar") or "")
        hits.append({
            "axis": "skill", "id": "skill." + name, "name": name, "target": path,
            "relevance": rel, "est_ms": 50, "zero_won": True,
            "command": "python3 %s --match %s" % (sp, shlex.quote(q)),
            "detail": path + ((" · " + pillar) if pillar else ""),
            "safe_readonly": True, "matched": [],
        })
    return {"axis": "skill", "status": "ok", "hits": hits, "ms": ms, "note": "", "via": via}


# ───────────────────────── 3. llm 축 (무료 티어 LLM 7역할) ─────────────────────────
LLM_ROLES = [
    {"id": "role-1", "role": "초고속 초안·짧은 질답", "est_ms": 450, "provider": "cloudflare",
     "keywords": ["초안", "짧은 질답", "짧은 답", "빠른 답", "간단 질문", "한 줄 답", "인사"]},
    {"id": "role-2", "role": "문서 검색·RAG·핵심 요약", "est_ms": 450, "provider": "cloudflare",
     "keywords": ["문서 검색", "rag", "핵심 요약", "검색 요약", "발췌", "근거 찾기"]},
    {"id": "role-3", "role": "긴 문서 요약·번역·비교표", "est_ms": 3200, "provider": "gemini",
     "keywords": ["긴 문서", "긴문서", "번역", "비교표", "장문", "문서 요약", "논문 요약", "영어로", "한국어로", "요약"]},
    {"id": "role-4", "role": "데이터 표·체크리스트·리포트", "est_ms": 3200, "provider": "gemini",
     "keywords": ["데이터 표", "표 정리", "체크리스트", "리포트", "보고서", "정리표", "목록화"]},
    {"id": "role-5", "role": "신규 오픈 모델·프로토타이핑", "est_ms": 8300, "provider": "nvidia",
     "keywords": ["프로토타입", "프로토타이핑", "신규 모델", "새 모델", "실험"]},
    {"id": "role-6", "role": "웹훅·자동화·상시 경량", "est_ms": 450, "provider": "cloudflare",
     "keywords": ["웹훅", "상시 경량", "경량 자동화"]},
    {"id": "role-7", "role": "심층 추론·반론", "est_ms": 8300, "provider": "nvidia",
     "keywords": ["심층", "추론", "반론", "비판", "깊이 생각", "리즈닝", "reasoning"]},
]
LLM_GENERIC = ["무료llm", "무료 llm", "무료 ai", "llm", "ai 요약", "ai에게", "gpt", "제미나이", "gemini", "cerebras", "nvidia"]


def _llm_circuit():
    """state/free_llm_circuit.json → {provider: state} (fail-open)."""
    p = os.path.join(STATE_DIR, "free_llm_circuit.json")
    try:
        d = json.load(open(p, encoding="utf-8"))
        return {str(k): str((v or {}).get("state") or "") for k, v in (d.get("providers") or {}).items()}
    except Exception:
        return {}


def _axis_llm(q):
    helper = os.path.join(SCRIPTS, "free_llm_helper.py")
    if not os.path.isfile(helper):
        return {"axis": "llm", "status": "missing", "hits": [], "ms": 1.0, "note": "free_llm_helper.py 없음"}
    text = q
    low = text.lower()
    best = None
    for r in LLM_ROLES:
        score, matched = _kw_score(text, low, r["keywords"])
        if score <= 0:
            continue
        if best is None or score > best[0]:
            best = (score, r, matched)
    generic_hit = False
    if best is None:
        gscore, gmatched = _kw_score(text, low, LLM_GENERIC)
        if gscore <= 0:
            return {"axis": "llm", "status": "ok", "hits": [], "ms": 1.0, "note": ""}
        generic_hit = True
        best = (0, LLM_ROLES[0], gmatched)
    score, r, matched = best
    rel = 30 if generic_hit else min(100, 12 + score * 8)
    circuit = _llm_circuit()
    pstate = circuit.get(r["provider"], "")
    note = ""
    if pstate and pstate.upper() != "CLOSED":
        note = " (무료 경로 '%s' 회로 %s — 폴백 자동 우회)" % (r["provider"], pstate.upper())
    hit = {
        "axis": "llm", "id": "llm." + r["id"], "name": r["id"], "target": "free_llm:" + r["id"],
        "relevance": rel, "est_ms": r["est_ms"], "zero_won": True,
        "command": "python3 %s --role %s %s" % (helper, r["id"], shlex.quote(q)),
        "detail": ("%s · primary=%s · 무료 티어 전용(free_only)%s" % (r["role"], r["provider"], note)),
        "role": r["role"], "provider": r["provider"], "provider_state": pstate or "unknown",
        "matched": matched, "safe_readonly": False,
    }
    return {"axis": "llm", "status": "ok", "hits": [hit], "ms": 1.0, "note": note.strip()}


# ───────────────────────── 4. core 축 (공용 코어 직접 호출) ─────────────────────────
CORE_SOURCES = [
    {"id": "core.work_core", "name": "work_core", "file": "work_core.py",
     "keywords": ["작업코어", "작업 코어", "워크코어", "work_core", "work core", "5단", "워크플로우",
                  "intake", "인테이크", "티켓 처리", "티켓 검증", "완료 검증", "검증 영수증",
                  "strict-result", "in_toto", "실행 검증", "verify"],
     "command": "python3 {scripts}/work_core.py intake --ticket <티켓ID>",
     "desc": "5단 0원 작업코어(접수 intake → 검증 verify → 실행 run)"},
    {"id": "core.team_bus", "name": "team_bus", "file": "team_bus.py",
     "keywords": ["사내연락망", "연락코어", "연락 코어", "소통버스", "team_bus", "팀버스", "팀 버스",
                  "토픽", "공지 보내기", "공지", "메시지 보내기", "메시지 전송", "질문", "답장", "inbox"],
     "command": "python3 {scripts}/team_bus.py send <#토픽> \"<내용>\" --from pickle_3",
     "desc": "사내 연락망(토픽 구독형 소통버스)"},
    {"id": "core.research_core_5maps", "name": "research_core_5maps", "file": "research_core_5maps.py",
     "keywords": ["조사코어", "조사 코어", "5지도", "research_core", "research_core_5maps",
                  "조사 브리프", "브리프", "신선도", "freshness", "expiry", "만료 임박", "조사"],
     "command": "python3 {scripts}/research_core_5maps.py brief \"<키워드>\"",
     "desc": "조사코어 5지도 브리지(브리프·신선도·만료)"},
    {"id": "core.stats_core", "name": "stats_core", "file": "stats_core.py",
     "keywords": ["통계코어", "통계 코어", "stats_core", "top10", "탑10", "실패 핫스팟",
                  "고장 잘 나는", "부하 주범", "지표 집계", "통계 집계", "통계"],
     "command": "python3 {scripts}/stats_core.py top10",
     "desc": "통계코어 단일 진입점(고장·부하·지연 Top 10)"},
    {"id": "core.data_core", "name": "data_core", "file": "zr_modules/core_kit.py",
     "keywords": ["데이터코어", "데이터 코어", "data_core", "data_core_lookup", "데이터 조회",
                  "통합 조회", "로컬 조회", "중앙도서관", "도서관", "투자서재", "서재 조회", "8대 영역",
                  "도서관 조회", "library"],
     "command": "python3 {scripts}/zr_modules/core_kit.py --data-find \"<키워드>\"",
     "desc": "데이터코어 통합 조회(티켓·제안·조사로그·부품·조사지도·불만함·도서관/투자서재) + 속도팩·통계 연계"},
    {"id": "core.core_lock", "name": "core_lock", "file": "core_lock.py",
     "keywords": ["코어락", "core_lock", "444", "잠금 해제", "재잠금", "relock", "보호 파일 잠금", "잠금"],
     "command": "python3 {scripts}/core_lock.py unlock <파일> --who pickle_3_router5 --why \"<사유>\"",
     "desc": "핵심 파일 444 잠금 해제→재잠금 절차"},
]


def _axis_core(q):
    text = q
    low = text.lower()
    hits = []
    skipped = []
    for c in CORE_SOURCES:
        path = os.path.join(SCRIPTS, c["file"])
        score, matched = _kw_score(text, low, c["keywords"])
        if c["name"] in text or c["name"] in low:
            score += 20
            matched = list(matched) + [c["name"]]
        if score <= 0:
            continue
        exists = os.path.isfile(path)
        if not exists:
            skipped.append({"id": c["id"], "reason": "파일 없음(%s)" % c["file"]})
            continue
        rel = min(100, 12 + score * 8)
        hits.append({
            "axis": "core", "id": c["id"], "name": c["name"], "target": path,
            "relevance": rel, "est_ms": 20, "zero_won": True,
            "command": c["command"].format(scripts=SCRIPTS),
            "detail": c["desc"], "matched": matched, "safe_readonly": False,
        })
    note = ("미설치 코어 제외: " + ", ".join(x["id"] for x in skipped)) if skipped else ""
    return {"axis": "core", "status": "ok", "hits": hits, "ms": 1.0, "note": note}


# ───────────────────────── 5. watch 축 (감시·일정/타이머/스캐너) ─────────────────────────
WATCH_SOURCES = [
    {"id": "watch.timer_hub", "name": "timer_hub", "file": "timer_hub_core038.py",
     "keywords": ["타이머", "타이머 허브", "timer_hub", "timer hub", "core038", "스케줄", "주기 실행",
                  "정기 실행", "매시간", "매일", "15분", "3분", "1시간", "크론", "cron", "정기 작업",
                  "예약 작업", "배치 작업"],
     "command": "python3 {scripts}/timer_hub_core038.py --list",
     "desc": "CORE-038 4버킷(3m·15m·1h·daily) 타이머 허브 — 등록 작업 목록(읽기 전용)"},
    {"id": "watch.ui_dynamic_gate", "name": "ui_dynamic_gate", "file": "ui_dynamic_gate.py",
     "keywords": ["동적 게이트", "ui_dynamic_gate", "ui 게이트", "ui 검증", "ui 검사", "화면 오류",
                  "화면 깨짐", "라우트 검사", "화면 관문", "ui 관문", "canary"],
     "command": "python3 {scripts}/ui_dynamic_gate.py --canary-only",
     "desc": "화면 동적 게이트(라우트 렌더링·canary 검증)"},
    {"id": "watch.pre_deploy_ui_gate", "name": "pre_deploy_ui_gate", "file": "pre_deploy_ui_gate.py",
     "keywords": ["배포 전", "배포 게이트", "pre_deploy", "배포 전 ui", "배포 전 검문", "배포 검사"],
     "command": "python3 {scripts}/pre_deploy_ui_gate.py --app <앱> --json",
     "desc": "배포 전 0원 UI 검문 게이트"},
    {"id": "watch.run_all_gates", "name": "run_all_gates", "file": "run_all_gates.py",
     "keywords": ["전체 관문", "품질 관문", "관문 검사", "게이트 전체", "run_all_gates", "11계층", "종합 검사", "전체 검사"],
     "command": "python3 {scripts}/run_all_gates.py",
     "desc": "L1~L11 품질 관문 일괄 실행"},
    {"id": "watch.policy_gate", "name": "policy_gate", "file": "policy_gate.py",
     "keywords": ["정책 관문", "정책 검사", "policy_gate", "규칙 검사", "444 검사", "보호 정책"],
     "command": "python3 {scripts}/policy_gate.py",
     "desc": "정책 관문(보호 파일·규칙 위반 검사)"},
]
SCAN_GENERIC_KEYWORDS = ["스캐너", "스캔", "정기 감사", "정기 검사", "품질 스캔", "버그 스캔", "오류 스캔",
                         "감시", "점검 목록", "정기 점검", "모니터링", "scan registry", "scan_registry"]
# 스캐너 id 토큰 → 한글 힌트(대조용). 없어도 id 토큰(ASCII)으로 직접 매칭된다.
SCAN_TOKEN_KO = {
    "ast": "구문", "bug": "버그", "ui": "화면", "data": "데이터", "ticket": "티켓", "api": "엔드포인트",
    "sec": "보안", "sync": "동기화", "perf": "성능", "skill": "스킬", "complaint": "불만",
    "db": "디비", "queue": "큐", "dup": "중복", "llm": "할당량", "quota": "할당량", "infra": "인프라",
    "guard": "가드", "nas": "나스", "mount": "마운트", "tools": "도구", "core": "코어", "mesh": "메시",
    "gate": "게이트", "revive": "부활", "diagram": "다이어그램", "leave": "반납", "rsync": "rsync",
    "ackwait": "대기", "alert": "알림", "bridge": "브리지", "write": "쓰기", "canon": "정본",
    "work": "작업", "failure": "실패", "hotspots": "핫스팟", "team": "팀", "bus": "버스",
    "hygiene": "위생", "route": "라우트",
}


def _registry_path():
    return os.environ.get(REGISTRY_ENV) or os.path.join(STATE_DIR, "scan_registry.json")


def _load_scan_registry():
    """state/scan_registry.json → (scanners list, err). fail-open."""
    p = _registry_path()
    try:
        d = json.load(open(p, encoding="utf-8"))
        sc = d.get("scanners") if isinstance(d, dict) else d
        if not isinstance(sc, list):
            return [], "scanners 형식 아님"
        return sc, ""
    except Exception as e:  # noqa: BLE001
        return [], type(e).__name__


def _scan_meta_report():
    """state/scan_meta_report.json → results dict (최근 실행 rc·시각). fail-open."""
    p = os.path.join(STATE_DIR, "scan_meta_report.json")
    try:
        d = json.load(open(p, encoding="utf-8"))
        r = d.get("results") if isinstance(d, dict) else None
        return r if isinstance(r, dict) else {}
    except Exception:  # noqa: BLE001
        return {}


def _scanner_hits(text, low, scanners):
    """스캐너 id 토큰·한글 힌트로 개별 스캐너 매칭 → 점수순 상위 2건."""
    scored = []
    for s in scanners:
        sid = str((s or {}).get("id") or "")
        if not sid:
            continue
        score = 0
        matched = []
        if sid in low:
            score += 40
            matched.append(sid)
        for tok in sid.split("-"):
            t = tok.strip().lower()
            if len(t) < 2:
                continue
            if t.isascii() and len(t) >= 3 and t in low:
                score += max(2, len(t) * 2)
                matched.append(t)
            ko = SCAN_TOKEN_KO.get(t)
            if ko and ko in text:
                score += max(2, len(ko) * 2)
                matched.append(ko)
        if score >= 4:
            scored.append((score, sid, sorted(set(matched)), s))
    scored.sort(key=lambda x: (-x[0], x[1]))
    return scored[:2]


def _axis_watch(q):
    text = q
    low = text.lower()
    hits = []
    skipped = []
    for w in WATCH_SOURCES:
        path = os.path.join(SCRIPTS, w["file"])
        score, matched = _kw_score(text, low, w["keywords"])
        if w["name"] in text or w["name"] in low:
            score += 20
            matched = list(matched) + [w["name"]]
        if score <= 0:
            continue
        if not os.path.isfile(path):
            skipped.append(w["id"])
            continue
        rel = min(100, 12 + score * 8)
        hits.append({
            "axis": "watch", "id": w["id"], "name": w["name"], "target": path,
            "relevance": rel, "est_ms": 20, "zero_won": True,
            "command": w["command"].format(scripts=SCRIPTS),
            "detail": w["desc"], "matched": matched, "safe_readonly": True,
        })

    # scan_registry (동적 25+종)
    scanners, reg_err = _load_scan_registry()
    if not scanners:
        note_reg = "scan_registry 읽기 불가(%s)" % (reg_err or "없음")
    else:
        note_reg = ""
        spec = _scanner_hits(text, low, scanners)
        meta = _scan_meta_report() if spec else {}
        now = time.time()
        for score, sid, matched, s in spec:
            cmd_list = s.get("cmd") or []
            cmd = shlex.join([str(x) for x in cmd_list]) if isinstance(cmd_list, list) and cmd_list else "python3 %s" % _registry_path()
            # 스캐너 히트는 일반 스킬·스크립트 히트보다 한 단계 낮게(노이즈 방지): 8 + score*6
            rel = min(100, 8 + score * 6)
            extra = ""
            m = meta.get(sid) if isinstance(meta, dict) else None
            if isinstance(m, dict) and m.get("ts"):
                try:
                    age = int(max(0, now - float(m.get("ts") or 0)) // 60)
                    extra = " · 최근 실행 rc=%s · %d분 전" % (m.get("rc"), age)
                except (TypeError, ValueError):
                    extra = ""
            hits.append({
                "axis": "watch", "id": "watch.scan_registry." + sid, "name": sid,
                "target": ("scan:" + sid), "relevance": rel, "est_ms": 20, "zero_won": True,
                "command": cmd,
                "detail": "scan_registry 스캐너(활성=%s, 주기=%ss, timeout=%ss)%s" % (
                    bool(s.get("enabled")), s.get("interval_sec"), s.get("timeout_sec"), extra),
                "matched": matched, "safe_readonly": True, "scanner_id": sid,
            })
        if not spec:
            gscore, gmatched = _kw_score(text, low, SCAN_GENERIC_KEYWORDS)
            if gscore > 0:
                enabled = sum(1 for s in scanners if (s or {}).get("enabled"))
                rel = min(100, 12 + gscore * 8)
                hits.append({
                    "axis": "watch", "id": "watch.scan_registry", "name": "scan_registry",
                    "target": "scan_registry.json", "relevance": rel, "est_ms": 20, "zero_won": True,
                    "command": ("python3 -c \"import json;d=json.load(open('%s'));"
                                "[print(s['id'],' '.join(s['cmd'])) for s in d['scanners'] if s.get('enabled')]\"" % _registry_path()),
                    "detail": "정기 스캐너 등록부 %d종(활성 %d종) — 개별 스캐너 id/키워드로 다시 질의하면 실제 실행 명령을 반환" % (len(scanners), enabled),
                    "matched": gmatched, "safe_readonly": True,
                })
    notes = []
    if skipped:
        notes.append("미설치 감시원 제외: " + ", ".join(skipped))
    if note_reg:
        notes.append(note_reg)
    return {"axis": "watch", "status": "ok", "hits": hits, "ms": 2.0, "note": " / ".join(notes)}


# ───────────────────────── 랭킹(0원 우선 · 빠른 축 우선) ─────────────────────────
def _target_key(h):
    ax = h.get("axis")
    t = str(h.get("target") or "")
    if ax in ("script", "core", "watch") and t:
        if t.endswith(".py") or t.endswith(".json"):
            return "file:" + os.path.basename(t)
        return "%s:%s" % (ax, h.get("id"))
    if ax == "skill" and t:
        return "skill:" + t
    return "%s:%s" % (ax, h.get("id"))


def _rank_flat(flat):
    """플랫 후보 목록 → 0원 우선·final 내림차순·동점은 빠른 축 → 대상 중복 제거."""
    items = []
    for h in flat:
        hh = dict(h)
        hh["speed_score"] = _speed_score(hh.get("est_ms") or 999)
        hh["final_score"] = _final(hh)
        items.append(hh)
    items.sort(key=lambda h: (
        0 if h.get("zero_won") else 1,
        -float(h.get("final_score") or 0),
        float(h.get("est_ms") or 999),
        AXIS_ORDER.index(h["axis"]) if h.get("axis") in AXIS_ORDER else 99,
    ))
    recs = []
    bykey = {}
    for h in items:
        k = _target_key(h)
        if k in bykey:
            prev = bykey[k]
            prev.setdefault("also_matched_by", []).append("%s:%s" % (h.get("axis"), h.get("id")))
            continue
        bykey[k] = h
        recs.append(h)
    for i, h in enumerate(recs, 1):
        h["rank"] = i
    return recs


def _rank(axis_results):
    flat = []
    for ax in AXIS_ORDER:
        for h in ((axis_results.get(ax) or {}).get("hits") or []):
            flat.append(h)
    return _rank_flat(flat)


# ───────────────────────── 복리 연결: 통계코어 스냅샷 힌트 (fail-open) ─────────────────────────
DANGER_SECTIONS = {"failures", "conflicts", "ghosts", "cpu", "ui", "unwired", "delayed",
                   "tokens", "retries", "scanners", "warnings", "alerts", "hints", "top10"}
_LOAD_RE = re.compile(r'"(?:load1|load_1|load_avg_1m)"\s*:\s*([0-9]+(?:\.[0-9]+)?)')


def _stats_link(query, recs):
    path = os.environ.get(SNAPSHOT_ENV) or os.path.join(STATE_DIR, "stats_core_snapshot.json")
    out = {"linked": False, "path": path, "hints": []}
    try:
        if not os.path.isfile(path):
            out["reason"] = "stats_core_snapshot 없음(fail-open)"
            return out
        raw = open(path, encoding="utf-8").read()
        d = json.loads(raw)
        out["linked"] = True
        if isinstance(d, dict):
            out["updated_at"] = d.get("updated_at") or d.get("generated_at") or d.get("ts")
        # 위험 구역 레코드 평탄화
        records = []

        def walk(node, section):
            if isinstance(node, dict):
                if any(k in node for k in ("id", "name", "file", "path", "ticket", "item", "target", "title")):
                    records.append((section, json.dumps(node, ensure_ascii=False)))
                for k, v in node.items():
                    walk(v, k if isinstance(k, str) else section)
            elif isinstance(node, list):
                for v in node:
                    walk(v, section)

        top = d.get("categories") if isinstance(d, dict) and isinstance(d.get("categories"), dict) else d
        walk(top, "root")
        toks = [t for t in re.split(r"[\s,/·]+", query) if len(t) >= 2]
        targets = []
        for h in recs:
            for cand in (h.get("target"), h.get("name"), h.get("id")):
                if not cand:
                    continue
                b = os.path.basename(str(cand))
                if b and len(b) >= 3:
                    targets.append(b)
        seen = set()
        hints = []
        for section, txt in records:
            low = txt.lower()
            target_hit = any(t.lower() in low for t in targets if t)
            section = section if section in DANGER_SECTIONS else section
            query_hit = section in DANGER_SECTIONS and any(tok in txt for tok in toks)
            if not (target_hit or query_hit):
                continue
            key = (section, txt[:80])
            if key in seen:
                continue
            seen.add(key)
            hints.append("⚠ stats_core[%s]: %s" % (section, txt[:180]))
            if len(hints) >= 3:
                break
        m = _LOAD_RE.search(raw)
        if m:
            try:
                lv = float(m.group(1))
                if lv >= 7.5:
                    hints.insert(0, "⚠ stats_core: 최근 load1=%.2f (높음 — 무거운 작업은 보류·경량 우선)" % lv)
            except ValueError:
                pass
        out["hints"] = hints
        if not hints:
            out["reason"] = "연계됨(질의·추천 대상 관련 고장/부하 항목 없음)"
        return out
    except Exception as e:  # noqa: BLE001 — 통계코어가 깨져도 라우팅은 성공해야 한다
        out["linked"] = False
        out["reason"] = "snapshot 읽기 실패(fail-open): %s" % type(e).__name__
        out["hints"] = []
        return out


# ───────────────────────── 메인 라우팅 ─────────────────────────
def route(q, limit=5):
    t0 = time.perf_counter()
    q = unicodedata.normalize("NFC", str(q or "")).strip()
    if not _enabled():
        return {"ok": True, "router": "router_core", "version": VERSION, "enabled": False, "bypass": True,
                "flag": FLAG, "note": "ROUTER_CORE_V1=0 (OFF) — 1초 롤백: 어떤 축도 조회하지 않음",
                "query": q, "recommended": [], "axes_queried": 0,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1)}
    if not q:
        return {"ok": False, "router": "router_core", "version": VERSION, "error": "빈 질의(--route \"<작업 내용>\")",
                "query": q, "recommended": [], "axes_queried": 0,
                "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1)}

    with ThreadPoolExecutor(max_workers=5) as ex:
        futs = {
            "script": ex.submit(_axis_script, q),
            "skill": ex.submit(_axis_skill, q),
            "llm": ex.submit(_axis_llm, q),
            "core": ex.submit(_axis_core, q),
            "watch": ex.submit(_axis_watch, q),
        }
        axis_results = {}
        for ax in AXIS_ORDER:
            try:
                axis_results[ax] = futs[ax].result()
            except Exception as e:  # noqa: BLE001
                axis_results[ax] = {"axis": ax, "status": "error", "hits": [], "ms": 0.0, "note": type(e).__name__}

    recs_all = _rank(axis_results)
    recs = recs_all[:limit]
    # 추천 항목에서 불필요한 내부 키 정리(투명성은 유지)
    for h in recs:
        h.pop("speed_score", None)

    by_axis = {}
    for ax in AXIS_ORDER:
        r = axis_results.get(ax) or {}
        ax_hits = [h for h in recs if h.get("axis") == ax]
        ax_n = len((r.get("hits") or []))
        by_axis[ax] = {
            "status": r.get("status"),
            "hits_count": ax_n,
            "ms": r.get("ms"),
            "via": r.get("via") or "inproc",
            "note": r.get("note") or "",
            "top": [{"id": h.get("id"), "name": h.get("name"), "relevance": h.get("relevance"),
                     "final_score": h.get("final_score"), "command": h.get("command")} for h in ax_hits[:3]],
        }
        if ax_n and not ax_hits:
            # 상위 limit 밖으로 밀렸어도 해당 축 대표 1건은 보여준다
            all_ax = sorted((h for h in (r.get("hits") or [])), key=lambda x: -_final(x))[:1]
            by_axis[ax]["top"] = [{"id": h.get("id"), "name": h.get("name"), "relevance": h.get("relevance"),
                                   "final_score": _final(h), "command": h.get("command")} for h in all_ax]

    stats_link = _stats_link(q, recs)
    hints = list(stats_link.get("hints") or [])
    for ax in AXIS_ORDER:
        n = (axis_results.get(ax) or {}).get("note") or ""
        if n.startswith("(") and "회로" in n:
            hints.append("llm: " + n.strip("() "))
    fastest = None
    ok_axes = [(ax, (by_axis[ax].get("ms") or 999)) for ax in AXIS_ORDER if by_axis[ax].get("hits_count")]
    if ok_axes:
        fastest = min(ok_axes, key=lambda x: x[1])[0]

    elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
    return {
        "ok": True, "router": "router_core", "version": VERSION, "enabled": True, "bypass": False,
        "flag": FLAG, "query": q, "zero_won_first": True, "order_rule": ORDER_RULE,
        "axes_queried": 5, "recommended": recs,
        "by_axis": by_axis, "fastest_axis": fastest,
        "stats_link": stats_link, "hints": hints,
        "elapsed_ms": elapsed,
    }


# ───────────────────────── 5대 축 현황 ─────────────────────────
def _count_zero_map(path):
    try:
        d = json.load(open(path, encoding="utf-8"))
    except Exception:
        return 0

    def cnt(o):
        if isinstance(o, dict):
            if "script" in o and "id" in o:
                return 1
            return sum(cnt(v) for v in o.values())
        if isinstance(o, list):
            return sum(cnt(v) for v in o)
        return 0

    return cnt(d)


def _count_skill_map(path):
    try:
        d = json.load(open(path, encoding="utf-8"))
    except Exception:
        return 0

    def cnt(o):
        if isinstance(o, dict):
            if "keywords" in o and ("name" in o or "id" in o):
                return 1
            return sum(cnt(v) for v in o.values())
        if isinstance(o, list):
            return sum(cnt(v) for v in o)
        return 0

    return cnt(d)


def _llm_meta():
    out = {"roles": len(LLM_ROLES), "free_only": None, "endpoints_enabled": None}
    p = os.path.join(STATE_DIR, "llm_router.json")
    try:
        d = json.load(open(p, encoding="utf-8"))
        if isinstance(d, dict):
            pol = d.get("policy") or {}
            if "free_only" in pol:
                out["free_only"] = bool(pol.get("free_only"))
            eps = d.get("endpoints") or []
            if isinstance(eps, list):
                out["endpoints_enabled"] = sum(1 for e in eps if (e or {}).get("enabled"))
    except Exception:  # noqa: BLE001
        pass
    return out


def axes_status():
    zm = os.path.join(SCRIPTS, "zero_script_map.json")
    zp = os.path.join(SCRIPTS, "zero_script_router.py")
    sm = os.path.join(HERMES_HOME, "skills", "skill_map.json")
    sp = os.path.join(SCRIPTS, "skill_router.py")
    llm = _llm_meta()
    cores = []
    for c in CORE_SOURCES:
        p = os.path.join(SCRIPTS, c["file"])
        cores.append({"id": c["id"], "file": c["file"], "exists": os.path.isfile(p),
                      "command": c["command"].format(scripts=SCRIPTS), "desc": c["desc"]})
    scanners, reg_err = _load_scan_registry()
    watch_src = []
    for w in WATCH_SOURCES:
        p = os.path.join(SCRIPTS, w["file"])
        watch_src.append({"id": w["id"], "file": w["file"], "exists": os.path.isfile(p),
                          "command": w["command"].format(scripts=SCRIPTS)})
    snap = os.environ.get(SNAPSHOT_ENV) or os.path.join(STATE_DIR, "stats_core_snapshot.json")
    present = [c["file"].replace(".py", "") for c in cores if c["exists"]]
    missing = [c["file"].replace(".py", "") for c in cores if not c["exists"]]
    core_source = " · ".join(present) + ((" · 미설치:" + ",".join(missing)) if missing else "")
    return {
        "ok": True, "router": "router_core", "version": VERSION, "enabled": _enabled(), "flag": FLAG,
        "axes": [
            {"no": 1, "axis": "script", "label": AXIS_LABEL["script"], "zero_won": True,
             "available": os.path.isfile(zp) and os.path.isfile(zm), "entries": _count_zero_map(zm),
             "est_ms": 45, "source": "scripts/zero_script_router.py + scripts/zero_script_map.json",
             "note": "기존 스크립트 라우터 그대로 감쌈(--match --json)"},
            {"no": 2, "axis": "skill", "label": AXIS_LABEL["skill"], "zero_won": True,
             "available": os.path.isfile(sp) and os.path.isfile(sm), "entries": _count_skill_map(sm),
             "est_ms": 50, "source": "scripts/skill_router.py + skills/skill_map.json",
             "note": "기존 스킬 라우터 그대로 감쌈(--match --json)"},
            {"no": 3, "axis": "llm", "label": AXIS_LABEL["llm"], "zero_won": True,
             "available": os.path.isfile(os.path.join(SCRIPTS, "free_llm_helper.py")),
             "entries": llm["roles"], "est_ms": "450~8300",
             "source": "scripts/free_llm_helper.py + state/llm_router.json + config/agent_team_recipes.json",
             "free_only": llm["free_only"], "endpoints_enabled": llm["endpoints_enabled"],
             "note": "무료 티어 7역할(네트워크 호출 — 가장 느린 축)"},
            {"no": 4, "axis": "core", "label": AXIS_LABEL["core"], "zero_won": True,
             "available": any(c["exists"] for c in cores),
             "entries": sum(1 for c in cores if c["exists"]), "est_ms": 20,
             "source": "공용 코어 직접 호출: " + core_source,
             "items": cores, "note": "직접 매칭/호출 안내(인프로세스)"},
            {"no": 5, "axis": "watch", "label": AXIS_LABEL["watch"], "zero_won": True,
             "available": any(s["exists"] for s in watch_src) or bool(scanners),
             "entries": sum(1 for s in watch_src if s["exists"]) + len(scanners), "est_ms": 20,
             "source": "timer_hub · scan_registry(%d종) · ui_dynamic_gate · pre_deploy_ui_gate · run_all_gates · policy_gate" % len(scanners),
             "scanners": len(scanners), "scanners_enabled": sum(1 for s in scanners if (s or {}).get("enabled")),
             "items": watch_src, "note": ("scan_registry 오류: " + reg_err) if reg_err else "감시·검증 수단 매칭/안내"},
        ],
        "order_rule": ORDER_RULE,
        "stats_core_snapshot": {"path": snap, "exists": os.path.isfile(snap)},
    }


def _print_axes(a):
    print("[router_core] 5대 축 현황 · %s · flag %s=%s · 0원 전용" % (
        a.get("version"), FLAG, "on" if a.get("enabled") else "off(bypass)"))
    for x in a.get("axes") or []:
        print(" %d. %-6s %-12s 항목 %-4s ~%sms  0원=%s  %s" % (
            x["no"], x["axis"], x["label"], x["entries"], x["est_ms"], x["zero_won"], x["source"]))
    sc = a.get("stats_core_snapshot") or {}
    print(" 규칙: %s" % a.get("order_rule"))
    print(" 통계코어 스냅샷: %s (%s)" % ("있음" if sc.get("exists") else "없음 → fail-open", sc.get("path")))


def _print_route_text(r):
    if r.get("bypass"):
        print("[router_core] BYPASS — %s (조회 0 · %.1fms)" % (r.get("note"), r.get("elapsed_ms") or 0))
        return
    if not r.get("ok"):
        print("[router_core] ERROR: %s" % r.get("error"))
        return
    recs = r.get("recommended") or []
    print("[router_core] 0원 우선 추천 %d건 (%.0fms) · 질의: %s" % (len(recs), r.get("elapsed_ms") or 0, r.get("query")))
    for h in recs:
        print(" %d. [%s] %s (적합도 %s · ~%sms · %s)" % (
            h["rank"], h["axis"], h["name"], h["relevance"], h["est_ms"],
            "0원" if h.get("zero_won") else "유료"))
        print("    → %s" % h.get("command"))
    for hint in r.get("hints") or []:
        print(" ! " + hint)
    if not recs:
        print(" (5대 축 모두 매칭 없음 — 질의를 더 구체적으로)")


# ───────────────────────── 자체시험 ─────────────────────────
def selftest():
    tests = []
    tmpdir = None

    def rec(name, ok, detail):
        tests.append({"test": name, "ok": bool(ok), "detail": detail})

    old_hit = os.environ.get("ZERO_SCRIPT_HIT_LOG")
    old_flag = os.environ.get(FLAG)
    os.environ["ZERO_SCRIPT_HIT_LOG"] = "0"  # 자체시험이 적중 로그를 오염시키지 않게
    try:
        # 1) 5대 축 각각 매칭 + 300ms + 0원
        cases = [
            ("script", "부하 상태 점검", "load_gate"),
            ("skill", "대시보드 화면 검수", None),
            ("llm", "긴 문서 요약 번역 비교표 만들어줘", "role-3"),
            ("core", "사내연락망 공지 보내기", "team_bus"),
            ("watch", "화면 동적 게이트 검사", "ui_dynamic_gate"),
        ]
        lat = {}
        for ax, q, expect in cases:
            r = route(q)
            lat[ax] = r.get("elapsed_ms")
            recs = r.get("recommended") or []
            top = recs[0] if recs else {}
            ax_hits = (r.get("by_axis", {}).get(ax) or {}).get("hits_count") or 0
            ok = (top.get("axis") == ax) and ax_hits > 0 and bool(top.get("command")) and \
                float(r.get("elapsed_ms") or 9999) < 300 and all(h.get("zero_won") for h in recs)
            if expect:
                ids = [str(h.get("id") or "") + "|" + str(h.get("name") or "") for h in recs[:3]]
                ok = ok and any(expect in x for x in ids)
            rec("axis_%s" % ax, ok, {"query": q, "top_axis": top.get("axis"), "top_id": top.get("id"),
                                     "command": top.get("command"), "ms": r.get("elapsed_ms"),
                                     "hits": ax_hits})
        rec("latency_under_300ms", all((v or 9999) < 300 for v in lat.values()), lat)

        # 2) 0원 우선 + 동점이면 빠른 축 + 유료는 뒤로
        fake = [
            {"axis": "llm", "id": "x.paid", "name": "paid", "target": "paid.py", "relevance": 100, "est_ms": 10, "zero_won": False},
            {"axis": "script", "id": "x.slow", "name": "slow", "target": "slow.py", "relevance": 100, "est_ms": 45, "zero_won": True},
            {"axis": "watch", "id": "x.fast", "name": "fast", "target": "fast.py", "relevance": 100, "est_ms": 20, "zero_won": True},
        ]
        order = [h["id"] for h in _rank_flat(fake)]
        rec("zero_won_first_fast_tiebreak", order == ["x.fast", "x.slow", "x.paid"], order)

        # 3) 통계코어 스냅샷 연계(합성) + 없을 때 fail-open
        tmpdir = tempfile.mkdtemp(prefix="router_core_st_")
        snap = os.path.join(tmpdir, "stats_core_snapshot.json")
        with open(snap, "w", encoding="utf-8") as fh:
            json.dump({"updated_at": "2026-12-29T17:00:00+09:00",
                       "categories": {"failures": [{"file": "load_gate.py", "count": 9}],
                                      "cpu": {"top": [{"name": "server.py", "cpu": 41.2}]}}}, fh)
        os.environ[SNAPSHOT_ENV] = snap
        r = route("부하 상태 점검")
        sl = r.get("stats_link") or {}
        hints = sl.get("hints") or []
        rec("stats_link_hint", bool(sl.get("linked")) and any("load_gate" in h for h in hints),
            {"linked": sl.get("linked"), "hints": hints})
        os.environ[SNAPSHOT_ENV] = os.path.join(tmpdir, "nope.json")
        r = route("부하 상태 점검")
        sl = r.get("stats_link") or {}
        rec("stats_link_fail_open", bool(r.get("ok")) and sl.get("linked") is False and bool(sl.get("reason")),
            {"linked": sl.get("linked"), "reason": sl.get("reason")})
        os.environ.pop(SNAPSHOT_ENV, None)

        # 4) 1초 롤백: ROUTER_CORE_V1=0 → 조회 0·bypass
        os.environ[FLAG] = "0"
        t0 = time.perf_counter()
        r = route("부하 상태 점검")
        ms = round((time.perf_counter() - t0) * 1000.0, 1)
        rec("rollback_env0", bool(r.get("bypass")) and r.get("recommended") == [] and ms < 1000,
            {"bypass": r.get("bypass"), "ms": ms, "axes_queried": r.get("axes_queried")})

        # 5) 같은 대상 중복 제거(team_bus: script+core 동시 매칭 → 1건)
        if old_flag is not None:
            os.environ[FLAG] = old_flag
        else:
            os.environ.pop(FLAG, None)
        r = route("사내연락망 공지 보내기")
        tb = [h for h in (r.get("recommended") or [])
              if "team_bus" in str(h.get("id")) or "team_bus" in str(h.get("target"))]
        rec("dedupe_same_target", len(tb) == 1 and tb[0].get("axis") == "core", [h.get("id") for h in tb])

        # 6) --axes: 5축·전부 0원·기존 라우터 실존
        a = axes_status()
        axs = a.get("axes") or []
        rec("axes_five_zero_won", len(axs) == 5 and all(x.get("zero_won") for x in axs) and
            "zero_script_router.py" in axs[0]["source"] and "skill_router.py" in axs[1]["source"],
            [x["axis"] for x in axs])

        # 7) 기존 라우터 호환(본체 파일 실존·맵 실존)
        compat = {
            "zero_router": os.path.isfile(os.path.join(SCRIPTS, "zero_script_router.py")),
            "zero_map": os.path.isfile(os.path.join(SCRIPTS, "zero_script_map.json")),
            "skill_router": os.path.isfile(os.path.join(SCRIPTS, "skill_router.py")),
            "free_llm_helper": os.path.isfile(os.path.join(SCRIPTS, "free_llm_helper.py")),
        }
        rec("compat_existing_routers", all(compat.values()), compat)
    except Exception as e:  # noqa: BLE001
        rec("selftest_exception", False, "%s: %s" % (type(e).__name__, e))
    finally:
        if old_hit is None:
            os.environ.pop("ZERO_SCRIPT_HIT_LOG", None)
        else:
            os.environ["ZERO_SCRIPT_HIT_LOG"] = old_hit
        if old_flag is None:
            os.environ.pop(FLAG, None)
        else:
            os.environ[FLAG] = old_flag
        os.environ.pop(SNAPSHOT_ENV, None)
        if tmpdir:
            shutil.rmtree(tmpdir, ignore_errors=True)

    failed = [t for t in tests if not t["ok"]]
    return {"ok": not failed, "passed": len(tests) - len(failed), "failed": len(failed),
            "total": len(tests), "tests": tests}


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    cmd = args[0]
    rest = args[1:]
    as_json = "--json" in rest
    rest = [a for a in rest if a not in ("--json", "--text")]

    if cmd == "--route":
        q = " ".join(rest).strip()
        if not q:
            print("ERROR: --route \"<작업 내용>\" 이 필요합니다", file=sys.stderr)
            return 2
        r = route(q)
        if as_json:
            print(json.dumps(r, ensure_ascii=False))
        else:
            _print_route_text(r)
        return 0 if r.get("ok") else 1

    if cmd == "--axes":
        a = axes_status()
        if as_json:
            print(json.dumps(a, ensure_ascii=False))
        else:
            _print_axes(a)
        return 0

    if cmd == "--selftest":
        res = selftest()
        if as_json:
            print(json.dumps(res, ensure_ascii=False))
        else:
            for t in res["tests"]:
                print("[%s] %s · %s" % ("PASS" if t["ok"] else "FAIL", t["test"],
                                        json.dumps(t["detail"], ensure_ascii=False)[:220]))
            print("SELFTEST %s %d/%d" % ("PASS" if res["ok"] else "FAIL", res["passed"], res["total"]))
        return 0 if res["ok"] else 4

    print("ERROR: 알 수 없는 명령 %r (--route | --axes | --selftest)" % cmd, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
