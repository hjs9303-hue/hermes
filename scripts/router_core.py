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

순이익 라우터(261230 PICKLE_NET_GAIN_ROUTER_V1 · pickle_net_gain_router.py)
  위임 순이익(direct_cost - delegation_cost)을 따져 zero_token / pickle_direct /
  gemini_research / codex_codepack / joint_audit 를 고른다. route(ctx={task_type·비용…}) 또는
  --net-gain '<json>' 으로 호출. 모듈이 없거나 실패해도 본 라우팅은 그대로(fail-open).
  롤백: PICKLE_NET_GAIN_ROUTER_V1=0(배선 off) · ENV=0 또는 PICKLE_ROUTING_V1=0(pickle_direct 로 즉시 롤백).

0원 · 롤백(1초)
  모든 축은 0원(무료)만 쓴다. ROUTER_CORE_V1=0 이면 어떤 축도 조회하지 않고
  bypass 로 끝난다(rc 0). 기존 라우터·맵 파일은 일절 수정하지 않는다(신규 파일 1개).

사용법
  router_core.py --route "<작업 내용>" [--json|--text]  5대 축 동시 조회 → 추천 순서 + 실행 명령
  router_core.py --route "…" --task-type research --direct-cost 100 --external-cost 20   순이익 라우터 결정 첨부(net_gain)
  router_core.py --net-gain '<json>' [--json]            순이익 라우터 결정 1건(JSON 입력, 없으면 stdin)
  router_core.py --axes [--json]                         5대 축 현황(소스·항목수·예상지연·0원 여부)
  router_core.py --selftest [--json]                     단위 테스트(5축 매칭·0원/속도 우선·통계 연계·롤백·순이익)

종료 코드: 0 성공 · 1 오류 · 2 인자 오류 · 4 자체시험 실패
"""
import hashlib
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
from datetime import datetime, timezone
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


# ══════════════════ 261230 ROUTER_3AXIS_EXEC_V1: 3축 보정 + 실행 사다리 + 영수증 ══════════════════
#  지우 님 승인("연락코어 다음에는 라우터코어를 가장 먼저 연결") — 신규 라우터·DB·코어·데몬 0, 기존 JSON·함수만 얇게 읽는다.
#  ① 3축 순위 보정(읽기 전용): 시간축(만료 스위치·미배선 자산 제외 + 최근 성공 사용 신선도)
#     공간축(티켓 대상 파일·앱 이름 ↔ 후보 이름/경로/detail 일치) · 인과축(skill_usage·script_stats·parts_usage_scores 이력)
#  ② 실행 사다리: 캐시 → 정형 함수(zero_script_router consume) → 기존 부품(core_kit.find_part)
#     → 레시피(recipe_exec_engine 매칭) → 무료 AI(free_llm_helper 안내). 첫 성공 칸에서 멈춘다.
#  ③ 영수증: state/router_3axis_exec.jsonl 1줄(질의 원문은 sha16 만, 원문 미저장).
#  롤백(1초): ROUTER_3AXIS_EXEC_V1=0 → 보정 0·사다리 0·영수증 0(기존 동작과 동일).
EXEC3_FLAG = "ROUTER_3AXIS_EXEC_V1"
EXEC3_LADDER = ("cache", "function", "part", "recipe", "free_ai")
EXEC3_USAGE_JSON_ENV = "ROUTER_3AXIS_USAGE_JSON"
EXEC3_ASSET_INDEX_ENV = "ROUTER_3AXIS_ASSET_INDEX"
EXEC3_ENV_EXPIRY_ENV = "ROUTER_3AXIS_ENV_EXPIRY"
EXEC3_RECEIPT_ENV = "ROUTER_3AXIS_EXEC_RECEIPT"
_EXEC3_INACTIVE = ("PREPARED_UNWIRED", "ORPHAN", "DEPRECATED", "ARCHIVED", "RETIRED", "STALE")
_EXEC3_SIG_CACHE = {"ts": 0.0, "sig": None}


def _exec3_on():
    """기본 ON. ROUTER_3AXIS_EXEC_V1=0 이면 1초 롤백 — 3축 보정·사다리·영수증 전부 비활성."""
    return os.environ.get(EXEC3_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _exec3_read_json(path):
    try:
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)
    except Exception:  # noqa: BLE001 — 보조 신호는 없으면 없는 대로
        return None


def _exec3_signals(force=False):
    """기존 로컬 JSON(읽기 전용)만 모은다. 5초 캐시. 새 DB·새 엔진 0."""
    now = time.time()
    if not force and _EXEC3_SIG_CACHE["sig"] is not None and now - _EXEC3_SIG_CACHE["ts"] < 5.0:
        return _EXEC3_SIG_CACHE["sig"]
    sig = {"usage": {}, "script_stats": {}, "recipe_stats": {}, "part_scores": {},
           "expired_switches": set(), "asset_status": {}}
    up = os.environ.get(EXEC3_USAGE_JSON_ENV) or os.path.join(
        HERMES_HOME, "runtime", "state", "skill_usage.json")
    d = _exec3_read_json(up)
    if isinstance(d, dict) and isinstance(d.get("skills"), dict):
        sig["usage"] = d["skills"]
    d = _exec3_read_json(os.path.join(STATE_DIR, "router_v2_script_stats.json"))
    if isinstance(d, dict):
        sig["script_stats"] = d
    d = _exec3_read_json(os.path.join(STATE_DIR, "support_recipe_stats.json"))
    if isinstance(d, dict) and isinstance(d.get("recipes"), dict):
        sig["recipe_stats"] = d["recipes"]
    d = _exec3_read_json(os.path.join(STATE_DIR, "parts_usage_scores.json"))
    if isinstance(d, dict) and isinstance(d.get("scores"), dict):
        sig["part_scores"] = d["scores"]
    ep = os.environ.get(EXEC3_ENV_EXPIRY_ENV) or os.path.join(STATE_DIR, "env_switch_expiry.json")
    d = _exec3_read_json(ep)
    if isinstance(d, dict) and isinstance(d.get("switches"), dict):
        for nm, v in d["switches"].items():
            if not isinstance(v, dict):
                continue
            bad = str(v.get("status") or "").lower() in ("expired", "retired", "disabled")
            try:
                if v.get("expires_at_ts") is not None and float(v.get("expires_at_ts")) < now:
                    bad = True
            except (TypeError, ValueError):
                pass
            if bad and nm:
                sig["expired_switches"].add(str(nm))
    ap = os.environ.get(EXEC3_ASSET_INDEX_ENV) or os.path.join(
        HERMES_HOME, "data", "auto_asset_index.tsv")
    try:
        with open(ap, encoding="utf-8", errors="ignore") as fh:
            head = fh.readline().rstrip("\n").split("\t")
            col = {c: i for i, c in enumerate(head)}
            i_st, i_nm = col.get("status", 0), col.get("name", 2)
            for line in fh:
                p = line.rstrip("\n").split("\t")
                if len(p) <= max(i_st, i_nm):
                    continue
                nm = p[i_nm].strip().lower()
                if nm:
                    sig["asset_status"][nm] = p[i_st].strip().upper()
    except Exception:  # noqa: BLE001
        _ = None  # 261230 slot3: 무시(조용한 예외 정리)
    _EXEC3_SIG_CACHE["ts"] = now
    _EXEC3_SIG_CACHE["sig"] = sig
    return sig


def _exec3_age_days(iso):
    if not iso:
        return None
    try:
        s = str(iso).strip().replace("Z", "+00:00")
        dt = datetime.fromisoformat(s)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0.0, (datetime.now(timezone.utc) - dt).total_seconds() / 86400.0)
    except Exception:  # noqa: BLE001
        return None


def _exec3_tokens(q, ctx):
    toks = set()
    for f in ((ctx or {}).get("files") or []):
        b = os.path.basename(str(f).strip()).lower()
        if not b:
            continue
        toks.add(b)
        stem = b.rsplit(".", 1)[0]
        toks.add(stem)
        for part in re.split(r"[_\-.]+", stem):
            if len(part) >= 3:
                toks.add(part)
    for w in re.findall(r"[0-9a-z가-힣]{2,}", str(q or "").lower()):
        if len(w) >= 2:
            toks.add(w)
    return toks


def _exec3_script_stat(sig, name):
    st = str(name or "")
    stem = st[:-3] if st.endswith(".py") else st
    stats = sig.get("script_stats") or {}
    if not stem:
        return {}
    if isinstance(stats.get(stem), dict):
        return stats[stem]
    for k, v in stats.items():
        ks = str(k)
        if (ks == stem or ks.endswith("." + stem) or ks.split(".")[-1] == stem) and isinstance(v, dict):
            return v
    return {}


def _exec3_adjust(recs, q, ctx=None, signals=None):
    """3축(시간·공간·인과) 읽기 전용 보정. 반환: (보정된 목록, 제외된 목록). 새 DB 0."""
    if not recs:
        return recs, []
    sig = signals if isinstance(signals, dict) else _exec3_signals()
    toks = _exec3_tokens(q, ctx or {})
    file_lows = {os.path.basename(str(f).strip()).lower()
                 for f in ((ctx or {}).get("files") or []) if str(f).strip()}
    kept, excluded = [], []
    for h in recs:
        hh = dict(h)
        ax = str(hh.get("axis") or "")
        nm = str(hh.get("name") or "")
        tgt = str(hh.get("target") or "")
        blob = " ".join(str(x) for x in (nm, tgt, hh.get("detail") or "", hh.get("id") or "")).lower()
        t_d, s_d, c_d = 0, 0, 0
        t_why = s_why = c_why = ""

        # ── 시간축①: 만료 스위치·미배선(폐기) 자산은 추천에서 제외(삭제 아님 — excluded 로 따로 반환)
        for sw in sig.get("expired_switches") or ():
            if sw and sw.lower() in blob:
                t_d = -999
                t_why = "만료 스위치:" + sw
                break
        if t_d != -999:
            for an, st in (sig.get("asset_status") or {}).items():
                if an and an in blob and st in _EXEC3_INACTIVE:
                    t_d = -999
                    t_why = "미배선·폐기 자산:" + an
                    break
        if t_d == -999:
            hh["axis3"] = {"excluded": True, "time": {"delta": -999, "note": t_why},
                           "space": {"delta": 0, "note": ""}, "causal": {"delta": 0, "note": ""},
                           "adjust": -999}
            excluded.append(hh)
            continue

        # ── 시간축②: 최근 성공 사용 신선도
        if ax == "skill":
            e = (sig.get("usage") or {}).get(nm) or {}
            age = _exec3_age_days(e.get("last_used_success_at") or e.get("last_used_at"))
            if age is not None:
                if age <= 3:
                    t_d += 5; t_why = "3일 내 성공 사용"
                elif age <= 14:
                    t_d += 2; t_why = "14일 내 성공 사용"
                elif age >= 30:
                    t_d -= 2; t_why = "30일 넘게 성공 사용 없음"

        # ── 공간축: 대상 파일·앱 이름이 후보와 맞으면 가점
        for tk in toks:
            if len(tk) >= 3 and tk in blob:
                s_d += 3
                s_why = s_why or ("대상 일치:" + tk)
                if s_d >= 9:
                    break
        for fl in file_lows:
            if fl in blob:
                s_d += 6
                s_why = "티켓 대상 파일:" + fl
                break
        if s_d > 15:
            s_d = 15

        # ── 인과축: 과거 성공/실패 이력
        if ax == "skill":
            e = (sig.get("usage") or {}).get(nm) or {}
            try:
                used = int(e.get("used_success_count") or 0)
                wrong = int(e.get("wrong_recommend_count") or 0)
            except (TypeError, ValueError):
                used, wrong = 0, 0
            if used > 0:
                c_d += min(10, 3 + 2 * used); c_why = "과거 성공 사용 %d회" % used
            elif wrong > 0:
                c_d -= min(6, 2 * wrong); c_why = "과거 오추천 %d회" % wrong
        elif ax in ("script", "watch", "core"):
            st = _exec3_script_stat(sig, nm)
            try:
                ok_n = int(st.get("ok") or 0); fail_n = int(st.get("fail") or 0)
            except (TypeError, ValueError):
                ok_n, fail_n = 0, 0
            if ok_n + fail_n > 0:
                ratio = ok_n / float(ok_n + fail_n)
                c_d += int(round(6 * ratio)) - (4 if fail_n > ok_n else 0)
                c_why = "과거 실행 ok=%d fail=%d" % (ok_n, fail_n)
            elif ax == "script":
                psc = (sig.get("part_scores") or {}).get("script:" + nm) or (sig.get("part_scores") or {}).get(nm)
                if isinstance(psc, dict):
                    try:
                        if os.getenv("ROUTER_VERIFIED_USES_V1", "1") == "0":
                            uses = int(psc.get("uses") or 0)
                        else:
                            rail = _get_mod("zr_modules.workers_rail")
                            lookup = getattr(rail, "_part_uses", None)
                            count = psc.get("verified_uses")
                            uses = lookup("script", nm, {"scores": {"script:" + nm: psc}}) if callable(lookup) else 0
                            if type(count) is not int or count < 0:
                                uses = 0
                    except (TypeError, ValueError):
                        uses = 0
                    if uses > 0:
                        c_d += min(8, 2 + uses); c_why = "부품 사용 %d회" % uses

        total = t_d + s_d + c_d
        hh["final_score"] = round(float(hh.get("final_score") or 0) + total, 1)
        hh["axis3"] = {"excluded": False, "time": {"delta": t_d, "note": t_why},
                       "space": {"delta": s_d, "note": s_why},
                       "causal": {"delta": c_d, "note": c_why}, "adjust": total}
        kept.append(hh)

    kept.sort(key=lambda x: (
        0 if x.get("zero_won") else 1,
        -float(x.get("final_score") or 0),
        float(x.get("est_ms") or 999),
        AXIS_ORDER.index(x["axis"]) if x.get("axis") in AXIS_ORDER else 99,
    ))
    for i, h in enumerate(kept, 1):
        h["rank"] = i
    return kept, excluded


# ───────────────────────── 실행 사다리: 캐시 → 정형 함수 → 기존 부품 → 레시피 → 무료 AI ─────────────────────────
def _exec3_receipt_path():
    return os.environ.get(EXEC3_RECEIPT_ENV) or os.path.join(STATE_DIR, "router_3axis_exec.jsonl")


def _exec3_receipt_write(rec):
    p = _exec3_receipt_path()
    try:
        d = os.path.dirname(p)
        if d:
            os.makedirs(d, exist_ok=True)
        with open(p, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return True
    except Exception:  # noqa: BLE001
        return False


def _exec3_cache_rung(q):
    """L0 캐시 — 기존 preflight_ttl_cache.json · data/shared_explain_cache.db 읽기 전용 조회."""
    t0 = time.perf_counter()
    out = {"rung": "cache", "status": "miss", "hits": []}
    try:
        p = os.path.join(STATE_DIR, "preflight_ttl_cache.json")
        d = _exec3_read_json(p)
        items = (d.get("items") or {}) if isinstance(d, dict) else {}
        now = time.time()
        qn = str(q or "").strip()
        for k, ent in items.items():
            if not isinstance(ent, dict):
                continue
            body = str(ent.get("body") or "")
            if not body or not qn:
                continue
            if qn in body or (len(qn) >= 8 and qn[:24] in body):
                out["hits"].append({"source": "preflight_ttl_cache", "key": k,
                                    "age_s": round(now - float(ent.get("ts") or 0), 1),
                                    "preview": body[:120]})
                if len(out["hits"]) >= 2:
                    break
    except Exception:  # noqa: BLE001
        pass
    try:
        import sqlite3
        dbp = os.path.join(HERMES_HOME, "data", "shared_explain_cache.db")
        if os.path.isfile(dbp) and str(q or "").strip():
            sha = hashlib.sha256(str(q).encode("utf-8")).hexdigest()
            con = sqlite3.connect("file:%s?mode=ro" % dbp, uri=True, timeout=1.0)
            try:
                row = con.execute(
                    "SELECT app_id, item_id, explain_text, hit_count FROM explain_cache WHERE source_sha256=?",
                    (sha,)).fetchone()
            finally:
                con.close()
            if row:
                out["hits"].append({"source": "shared_explain_cache", "app_id": row[0],
                                    "item_id": row[1], "hit_count": row[3],
                                    "preview": str(row[2])[:120]})
    except Exception:  # noqa: BLE001
        _ = None  # 261230 slot3: 무시(조용한 예외 정리)
    if out["hits"]:
        out["status"] = "hit"
    out["ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
    return out


def _router_l6_plan_mode_on():
    """261231 L6-SET2 design 02: 계획 수립(run_function=False) 중 효과 있는 함수 실행 금지.
    기본 OFF — ROUTER_L6_PLAN_MODE_V1=1 일 때만 켜진다(1초 롤백: =0)."""
    return os.environ.get("ROUTER_L6_PLAN_MODE_V1", "0").strip().lower() in ("1", "true", "on", "yes")


def _exec3_function_rung(q, ticket="", run=True):
    """정형 함수 — zero_script_router.consume_match(allowlist 읽기·점검 1건 실제 실행 + 영수증)."""
    t0 = time.perf_counter()
    out = {"rung": "function", "status": "miss", "results": []}
    mod = _get_mod("zero_script_router")
    if mod is None or not hasattr(mod, "consume_match"):
        out["status"] = "unavailable"
        out["ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
        return out
    if not run and _router_l6_plan_mode_on():
        # 261231 L6-SET2: run_function=False(계획 모드)면 consume_match 를 호출하지 않는다(효과 0).
        out["status"] = "plan_only"
        out["plan_only"] = True
        out["ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
        return out
    try:
        res = mod.consume_match(q, ticket_id=str(ticket or ""))
        results = res.get("results") or []
        out["results"] = [{k: r.get(k) for k in ("id", "mode", "script", "rc", "ms", "reason") if k in r}
                          for r in results[:3]]
        out["consumed_count"] = int(res.get("consumed_count") or 0)
        if out["consumed_count"] > 0:
            out["status"] = "hit"
        elif results:
            out["status"] = "matched_not_run"
    except Exception as e:  # noqa: BLE001
        out["status"] = "error"
        out["error"] = type(e).__name__
    out["ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
    return out


def _exec3_part_rung(q):
    """기존 부품 — zr_modules.core_kit.find_part(부품 도감 조회, parts_lookup_log 영수증은 기존대로)."""
    t0 = time.perf_counter()
    out = {"rung": "part", "status": "miss", "top": []}
    try:
        if SCRIPTS not in sys.path:
            sys.path.insert(0, SCRIPTS)
        from zr_modules import core_kit as _ck
        res = _ck.find_part(str(q)[:60], limit=3)
        hits = res.get("hits") or []
        out["count"] = len(hits)
        out["top"] = [{"name": h.get("name"), "kind": h.get("kind"), "path": h.get("path")}
                      for h in hits[:3]]
        if hits:
            out["status"] = "hit"
    except Exception as e:  # noqa: BLE001
        out["status"] = "error"
        out["error"] = type(e).__name__
    out["ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
    return out


def _exec3_recipe_rung(q, files=None):
    """레시피 — support_recipes/recipe_exec_engine.match_active_recipes(0토큰 키워드 매칭)."""
    t0 = time.perf_counter()
    out = {"rung": "recipe", "status": "miss", "matched": []}
    try:
        import importlib.util
        p = os.path.join(SCRIPTS, "support_recipes", "recipe_exec_engine.py")
        if not os.path.isfile(p):
            out["status"] = "unavailable"
            out["ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
            return out
        mod = sys.modules.get("_router_core_recipe_engine")
        if mod is None:
            spec = importlib.util.spec_from_file_location("_router_core_recipe_engine", p)
            mod = importlib.util.module_from_spec(spec)
            sys.modules["_router_core_recipe_engine"] = mod
            spec.loader.exec_module(mod)
        matched = mod.match_active_recipes(str(q), files=list(files or []))
        out["matched"] = list(matched)[:5]
        if matched:
            out["status"] = "matched"
    except Exception as e:  # noqa: BLE001
        out["status"] = "error"
        out["error"] = type(e).__name__
    out["ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
    return out


def _exec3_free_ai_rung(q):
    """무료 AI — free_llm_helper 안내(호출은 하지 않는다 · 0토큰 보장)."""
    t0 = time.perf_counter()
    out = {"rung": "free_ai", "status": "none", "top": []}
    try:
        r = _axis_llm(q)
        hits = r.get("hits") or []
        out["top"] = [{"id": h.get("id"), "name": h.get("name"), "command": h.get("command")}
                      for h in hits[:1]]
        if hits:
            out["status"] = "recommended"
    except Exception as e:  # noqa: BLE001
        out["status"] = "error"
        out["error"] = type(e).__name__
    out["ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
    return out


def exec_ladder(q, ticket="", files=None, run_function=True, write_receipt=True):
    """실행 사다리 1회 — 캐시 → 정형 함수 → 기존 부품 → 레시피 → 무료 AI 순. 첫 성공 칸에서 멈춘다.
    실제로 부른 칸은 기존 영수증(zero_router_consume.jsonl·parts_lookup_log.jsonl)과
    state/router_3axis_exec.jsonl 1줄로 남는다. 롤백: ROUTER_3AXIS_EXEC_V1=0."""
    t0 = time.perf_counter()
    q = unicodedata.normalize("NFC", str(q or "")).strip()
    out = {"ok": True, "router": "router_core", "ladder_version": "261230.v1", "flag": EXEC3_FLAG,
           "enabled": _exec3_on(), "query": q, "ticket": str(ticket or ""),
           "order": list(EXEC3_LADDER), "rungs": [], "stop_rung": None}
    if not _exec3_on():
        out.update({"bypass": True, "note": "%s=0 (OFF) — 사다리 실행 0" % EXEC3_FLAG})
        out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
        return out
    if not q:
        out.update({"ok": False, "error": "빈 질의"})
        return out
    files = [str(x).strip() for x in (files or []) if str(x).strip()]
    rungs = []
    stop = None
    r = _exec3_cache_rung(q)
    rungs.append(r)
    if r["status"] == "hit":
        stop = "cache"
    else:
        r = _exec3_function_rung(q, ticket=ticket, run=run_function)
        rungs.append(r)
        if r["status"] == "hit":
            stop = "function"
        else:
            r = _exec3_part_rung(q)
            rungs.append(r)
            if r["status"] == "hit":
                stop = "part"
            else:
                r = _exec3_recipe_rung(q, files=files)
                rungs.append(r)
                if r["status"] == "matched":
                    stop = "recipe"
                else:
                    r = _exec3_free_ai_rung(q)
                    rungs.append(r)
                    if r["status"] == "recommended":
                        stop = "free_ai"
    out["rungs"] = rungs
    out["stop_rung"] = stop
    out["skipped"] = [x for x in EXEC3_LADDER if x not in [y.get("rung") for y in rungs]]
    out["elapsed_ms"] = round((time.perf_counter() - t0) * 1000.0, 1)
    rec = {"ts": int(time.time()),
           "iso": datetime.now(timezone.utc).isoformat(timespec="seconds"),
           "ticket": str(ticket or ""),
           "q_sha16": hashlib.sha256(q.encode("utf-8")).hexdigest()[:16],
           "stop_rung": stop,
           "rungs": [{"rung": x.get("rung"), "status": x.get("status"), "ms": x.get("ms")} for x in rungs],
           "elapsed_ms": out["elapsed_ms"], "flag": EXEC3_FLAG, "version": "261230.v1"}
    if write_receipt:
        out["receipt_path"] = _exec3_receipt_path()
        out["receipt_written"] = _exec3_receipt_write(rec)
    return out


def _print_exec_text(r):
    if r.get("bypass"):
        print("[router_core] BYPASS — %s" % r.get("note"))
        return
    if not r.get("ok"):
        print("[router_core] ERROR: %s" % r.get("error"))
        return
    print("[router_core] 실행 사다리 · 정지=%s · %.0fms · 순서 %s" % (
        r.get("stop_rung") or "없음", r.get("elapsed_ms") or 0, " → ".join(r.get("order") or [])))
    for x in r.get("rungs") or []:
        print("  - %-8s %-16s %sms" % (x.get("rung"), x.get("status"), x.get("ms")))
    if r.get("skipped"):
        print("  (건너뜀: %s)" % ", ".join(r.get("skipped")))
    if r.get("receipt_path"):
        print("  영수증: %s (%s)" % (r.get("receipt_path"), "기록" if r.get("receipt_written") else "실패"))


def _pop_opt(args_list, name):
    """--이름 값 (또는 --이름=값) 하나를 꺼낸다. 반환: (값|None, 남은 인자)."""
    out = None
    kept = []
    i = 0
    while i < len(args_list):
        a = args_list[i]
        if a == name and i + 1 < len(args_list):
            out = args_list[i + 1]
            i += 2
            continue
        if a.startswith(name + "="):
            out = a.split("=", 1)[1]
            i += 1
            continue
        kept.append(a)
        i += 1
    return out, kept


# ───────────────────────── 순이익 라우터 (261230 PICKLE_NET_GAIN_ROUTER_V1 · pickle_net_gain_router) ─────────────────────────
NETGAIN_FILE = "pickle_net_gain_router.py"
NETGAIN_WIRE_FLAG = "PICKLE_NET_GAIN_ROUTER_V1"
NETGAIN_CTX_OPTS = (
    ("--task-type", "task_type"), ("--summary", "summary"),
    ("--direct-cost", "direct_cost"), ("--request-cost", "request_cost"),
    ("--external-cost", "external_cost"), ("--wait-cost", "wait_cost"),
    ("--harvest-cost", "harvest_cost"), ("--review-cost", "review_cost"),
    ("--fix-cost", "fix_cost"), ("--apply-cost", "apply_cost"),
    ("--source-sha", "source_sha"), ("--acceptance", "acceptance_criteria"),
    ("--scope", "allowed_scope"), ("--fingerprint", "fingerprint"),
    ("--recent-orders", "recent_orders"), ("--task-id", "task_id"),
)


def _netgain_wired():
    """배선 on/off — PICKLE_NET_GAIN_ROUTER_V1=0 이면 1초 롤백(모듈 호출 0).
    모듈 자체 롤백(ENV=0 · PICKLE_ROUTING_V1=0 → pickle_direct)은 route_task 가 판정한다."""
    return os.environ.get(NETGAIN_WIRE_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _netgain_mod():
    if not os.path.isfile(os.path.join(SCRIPTS, NETGAIN_FILE)):
        return None
    return _get_mod("pickle_net_gain_router")


def _netgain_num(v, default=0.0):
    try:
        return float(v)
    except (TypeError, ValueError):
        return default


def net_gain_decide(task_type, summary="", direct_cost=0.0, request_cost=0.0, external_cost=0.0,
                    wait_cost=0.0, harvest_cost=0.0, review_cost=0.0, fix_cost=0.0, apply_cost=0.0,
                    has_reusable_recipe=False, is_high_risk_structural=False, source_sha=None,
                    acceptance_criteria=None, allowed_scope=None, fingerprint=None,
                    recent_orders=None, task_id=""):
    """pickle_net_gain_router.route_task 위임 결정 → dict. 모듈·입력이 없거나 깨져도 예외 없이 fail-open."""
    if not _netgain_wired():
        return {"enabled": False, "wired": False, "flag": NETGAIN_WIRE_FLAG,
                "note": "%s=0 (배선 off — 순이익 라우터 호출 0)" % NETGAIN_WIRE_FLAG}
    mod = _netgain_mod()
    if mod is None:
        return {"enabled": False, "wired": False, "flag": NETGAIN_WIRE_FLAG,
                "note": "%s 없음 → fail-open(본 라우팅만 사용)" % NETGAIN_FILE}
    try:
        costs = mod.CostEstimate(
            direct_cost=_netgain_num(direct_cost), request_cost=_netgain_num(request_cost),
            external_cost=_netgain_num(external_cost), wait_cost=_netgain_num(wait_cost),
            harvest_cost=_netgain_num(harvest_cost), review_cost=_netgain_num(review_cost),
            fix_cost=_netgain_num(fix_cost), apply_cost=_netgain_num(apply_cost))
        ac = acceptance_criteria
        if isinstance(ac, str):
            ac = [x.strip() for x in ac.split("|") if x.strip()]
        sc = allowed_scope
        if isinstance(sc, str):
            sc = [x.strip() for x in sc.split(",") if x.strip()]
        ro = recent_orders
        if isinstance(ro, str):
            ro = [x.strip() for x in ro.split(",") if x.strip()]
        req = mod.RouteRequest(
            task_id=str(task_id or ""), task_type=str(task_type or "").strip().lower(),
            summary=str(summary or ""), costs=costs,
            has_reusable_recipe=bool(has_reusable_recipe),
            is_high_risk_structural=bool(is_high_risk_structural),
            source_sha=(str(source_sha).strip() if source_sha else None),
            acceptance_criteria=ac, allowed_scope=sc,
            fingerprint=(str(fingerprint).strip() if fingerprint else None))
        d = mod.route_task(req, recent_orders=ro or (), env=os.environ)
        return {"enabled": True, "wired": True, "flag": NETGAIN_WIRE_FLAG,
                "route": d.route.value, "blocked": bool(d.blocked), "async_mode": bool(d.async_mode),
                "net_gain": d.net_gain, "reason": d.reason, "fingerprint": d.fingerprint,
                "rollback_active": bool(d.rollback_active), "missing_fields": list(d.missing_fields),
                "direct_cost": costs.direct_cost, "delegation_cost": costs.delegation_cost}
    except Exception as e:  # noqa: BLE001 — 순이익 라우터는 실패해도 본 라우팅을 막지 않는다(fail-open)
        return {"enabled": True, "wired": True, "flag": NETGAIN_WIRE_FLAG, "error": type(e).__name__}


# ───────────────────────── 메인 라우팅 ─────────────────────────
def _duel_hint():
    from stats_core import query_routing
    data=query_routing()
    if data.get("state")!="FOUND" or not data.get("routing_top"):
        return None
    return data["routing_top"][0]


def route(q, limit=5, ctx=None):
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
    axis3_meta = None
    if _exec3_on():
        try:
            recs_all, _axis3_excl = _exec3_adjust(recs_all, q, ctx)
            axis3_meta = {"enabled": True, "flag": EXEC3_FLAG,
                          "excluded": [{"id": h.get("id"), "name": h.get("name"),
                                        "note": ((h.get("axis3") or {}).get("time") or {}).get("note")}
                                       for h in _axis3_excl][:5],
                          "adjusted": sum(1 for h in recs_all
                                          if isinstance(h.get("axis3"), dict) and h["axis3"].get("adjust"))}
        except Exception as e:  # noqa: BLE001 — 보정 실패는 원래 추천을 그대로 쓴다
            axis3_meta = {"enabled": True, "flag": EXEC3_FLAG, "error": type(e).__name__}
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
    if os.getenv("ENV")!="0":
        try:
            hint=_duel_hint()
            if hint:
                stats_link["model_advice"]=hint
        except (ImportError, OSError, ValueError, TypeError, AttributeError, KeyError):
            pass
        if isinstance(ctx,dict) and ctx.get("worker"):
            from zr_modules.control_plane_v1 import worker_dispatch_state
            stats_link["dispatch"]=worker_dispatch_state(ctx["worker"],ctx.get("priority"))
    hints = list(stats_link.get("hints") or [])
    for ax in AXIS_ORDER:
        n = (axis_results.get(ax) or {}).get("note") or ""
        if n.startswith("(") and "회로" in n:
            hints.append("llm: " + n.strip("() "))
    fastest = None
    ok_axes = [(ax, (by_axis[ax].get("ms") or 999)) for ax in AXIS_ORDER if by_axis[ax].get("hits_count")]
    if ok_axes:
        fastest = min(ok_axes, key=lambda x: x[1])[0]

    net_gain = None
    if ctx and isinstance(ctx, dict) and ctx.get("task_type") and _netgain_wired():
        try:
            net_gain = net_gain_decide(
                task_type=ctx.get("task_type"), summary=ctx.get("summary") or q,
                direct_cost=ctx.get("direct_cost", 0.0), request_cost=ctx.get("request_cost", 0.0),
                external_cost=ctx.get("external_cost", 0.0), wait_cost=ctx.get("wait_cost", 0.0),
                harvest_cost=ctx.get("harvest_cost", 0.0), review_cost=ctx.get("review_cost", 0.0),
                fix_cost=ctx.get("fix_cost", 0.0), apply_cost=ctx.get("apply_cost", 0.0),
                has_reusable_recipe=bool(ctx.get("has_reusable_recipe")),
                is_high_risk_structural=bool(ctx.get("is_high_risk_structural")),
                source_sha=ctx.get("source_sha"), acceptance_criteria=ctx.get("acceptance_criteria"),
                allowed_scope=ctx.get("allowed_scope"), fingerprint=ctx.get("fingerprint"),
                recent_orders=ctx.get("recent_orders"),
                task_id=ctx.get("task_id") or ctx.get("ticket") or "")
        except Exception as e:  # noqa: BLE001 — 순이익 라우터 실패는 본 라우팅을 막지 않는다(fail-open)
            net_gain = {"enabled": True, "flag": NETGAIN_WIRE_FLAG, "error": type(e).__name__}

    elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
    _out = {
        "ok": True, "router": "router_core", "version": VERSION, "enabled": True, "bypass": False,
        "flag": FLAG, "query": q, "zero_won_first": True, "order_rule": ORDER_RULE,
        "axes_queried": 5, "recommended": recs,
        "by_axis": by_axis, "fastest_axis": fastest,
        "stats_link": stats_link, "hints": hints,
        "elapsed_ms": elapsed,
    }
    if axis3_meta is not None:
        _out["axis3_exec"] = axis3_meta
    if net_gain is not None:
        _out["net_gain"] = net_gain
    return _out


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
        _ = None  # 261230 slot3: 무시(조용한 예외 정리)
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
    view = {}
    if os.getenv("OFA_ENGINE_V1") == "1" and os.getenv("ENV") != "0":
        try:
            import ofa_decision_engine_v1 as ofa
            view["ofa_read_only"] = ofa.decide(ofa.CORE_ROUTER, ofa.MAP_DEP, "STALE" if missing else "FOUND", ofa.AXIS_SPACE, side_effect=False)
        except Exception as exc:
            view["ofa_read_only"] = {"verdict": "BLOCK_AUTO", "reason_code": "OFA_ERROR",
                                     "error": type(exc).__name__}
    return {**view,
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
        "net_gain_router": {"wired": _netgain_wired(), "flag": NETGAIN_WIRE_FLAG,
                           "module": NETGAIN_FILE,
                           "exists": os.path.isfile(os.path.join(SCRIPTS, NETGAIN_FILE))},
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
    ng = a.get("net_gain_router") or {}
    print(" 순이익 라우터: %s · 배선 %s · 모듈 %s" % (
        "있음" if ng.get("exists") else "없음 → fail-open",
        "on" if ng.get("wired") else "off(롤백)", ng.get("module")))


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

        # 8) 261230 ROUTER_3AXIS_EXEC_V1: 3축 보정(합성) + 사다리 + 영수증 + 롤백
        old_e3 = os.environ.get(EXEC3_FLAG)
        old_envs = {k: os.environ.get(k) for k in (
            EXEC3_FLAG, EXEC3_USAGE_JSON_ENV, EXEC3_ASSET_INDEX_ENV,
            EXEC3_ENV_EXPIRY_ENV, EXEC3_RECEIPT_ENV, "ZERO_ROUTER_DRYRUN")}
        try:
            _d3 = tempfile.mkdtemp(prefix="router_core_e3_")
            _usage = os.path.join(_d3, "skill_usage.json")
            with open(_usage, "w", encoding="utf-8") as fh:
                import datetime as _dtm
                _now_iso = _dtm.datetime.now(_dtm.timezone.utc).isoformat()
                json.dump({"skills": {
                    "good_skill": {"view_count": 1, "used_success_count": 5, "wrong_recommend_count": 0,
                                   "lookup_count": 0, "last_used_success_at": _now_iso},
                    "plain_skill": {"view_count": 1, "used_success_count": 0, "wrong_recommend_count": 0,
                                    "lookup_count": 1}}}, fh, ensure_ascii=False)
            _exp = os.path.join(_d3, "env_switch_expiry.json")
            with open(_exp, "w", encoding="utf-8") as fh:
                json.dump({"switches": {"OLD_DEAD_FLAG_V1": {"status": "expired"}}}, fh)
            os.environ[EXEC3_USAGE_JSON_ENV] = _usage
            os.environ[EXEC3_ENV_EXPIRY_ENV] = _exp
            os.environ[EXEC3_ASSET_INDEX_ENV] = os.path.join(_d3, "none.tsv")
            _EXEC3_SIG_CACHE["sig"] = None
            _fake = [
                {"axis": "skill", "id": "skill.plain_skill", "name": "plain_skill", "target": "/x/plain_skill/SKILL.md",
                 "relevance": 50, "est_ms": 50, "zero_won": True, "final_score": 50.0, "detail": "plain"},
                {"axis": "skill", "id": "skill.good_skill", "name": "good_skill", "target": "/x/good_skill/SKILL.md",
                 "relevance": 50, "est_ms": 50, "zero_won": True, "final_score": 50.0, "detail": "good"},
                {"axis": "script", "id": "script.dead", "name": "dead.py", "target": "/x/dead.py",
                 "relevance": 50, "est_ms": 45, "zero_won": True, "final_score": 50.0, "detail": "OLD_DEAD_FLAG_V1 스위치"},
            ]
            _kept, _excl = _exec3_adjust(_fake, "검증", {"files": ["/app/good_skill.py"]})
            _names = [h.get("name") for h in _kept]
            rec("axis3_causal_rank", _names and _names[0] == "good_skill" and
                (_kept[0].get("axis3") or {}).get("causal", {}).get("delta", 0) > 0,
                {"order": _names, "good_axis3": _kept[0].get("axis3") if _kept else None})
            rec("axis3_time_expired_excluded", len(_excl) == 1 and _excl[0].get("name") == "dead.py" and
                "만료" in str(((_excl[0].get("axis3") or {}).get("time") or {}).get("note")),
                [h.get("name") for h in _excl])
            rec("axis3_space_target", (_kept[0].get("axis3") or {}).get("space", {}).get("delta", 0) > 0,
                _kept[0].get("axis3") if _kept else None)

            # 사다리 + 영수증 (드라이런: 실제 스크립트 실행 없음, 임시 영수증 경로)
            _rcpt = os.path.join(_d3, "router_3axis_exec.jsonl")
            os.environ[EXEC3_RECEIPT_ENV] = _rcpt
            os.environ["ZERO_ROUTER_DRYRUN"] = "1"
            _lr = exec_ladder("부하 상태 점검", ticket="ST-R3E")
            _lines = 0
            try:
                _lines = len([x for x in open(_rcpt, encoding="utf-8").read().splitlines() if x.strip()])
            except OSError:
                _lines = 0
            rec("exec_ladder_order_receipt", _lr.get("ok") and _lr.get("order") == list(EXEC3_LADDER) and
                _lines == 1 and bool(_lr.get("stop_rung")),
                {"stop": _lr.get("stop_rung"), "receipt_lines": _lines,
                 "rungs": [(x.get("rung"), x.get("status")) for x in _lr.get("rungs") or []]})

            # 사용 영수증 브리지(합성 영수증 → used_success) + 멱등 + 롤백
            _sur = _get_mod("skill_usage_recorder")
            _br1 = _br2 = _br3 = None
            if _sur is not None and hasattr(_sur, "record_real_use_from_receipts"):
                _runs = os.path.join(_d3, "runs")
                os.makedirs(_runs, exist_ok=True)
                with open(os.path.join(_runs, "run_st1.json"), "w", encoding="utf-8") as fh:
                    json.dump({"run_id": "st1", "ticket": "T1", "status": "READY_TO_CLOSE",
                               "outcome": "CANDIDATE_DONE", "rc": 0, "verify": {"ok": True, "rc": 0},
                               "skill_real_use": {"measured": True, "counted_n": 1, "counted": ["good_skill"]}}, fh)
                _up2 = os.path.join(_d3, "u2.json")
                with open(_up2, "w", encoding="utf-8") as fh:
                    json.dump({"version": 2, "skills": {}}, fh)
                _br1 = _sur.record_real_use_from_receipts(runs_dir=_runs, usage_path=_up2)
                _br2 = _sur.record_real_use_from_receipts(runs_dir=_runs, usage_path=_up2)
                os.environ[EXEC3_FLAG] = "0"
                _br3 = _sur.record_real_use_from_receipts(runs_dir=_runs, usage_path=_up2)
                os.environ.pop(EXEC3_FLAG, None)
            rec("usage_bridge_receipt_idempotent",
                bool(_br1 and _br1.get("recorded") == 1 and _br2 and _br2.get("recorded") == 0
                     and _br3 and _br3.get("flag_off")),
                {"br1": (_br1 or {}).get("recorded"), "br2": (_br2 or {}).get("recorded"),
                 "br3_off": (_br3 or {}).get("flag_off")})

            # 롤백(1초): ROUTER_3AXIS_EXEC_V1=0 → 사다리 bypass·route 에 axis3_exec 없음
            os.environ[EXEC3_FLAG] = "0"
            _rb = exec_ladder("부하 상태 점검", write_receipt=False)
            _rr = route("부하 상태 점검")
            rec("exec3_rollback_env0", bool(_rb.get("bypass")) and _rr.get("axis3_exec") is None and
                all("axis3" not in h for h in (_rr.get("recommended") or [])),
                {"bypass": _rb.get("bypass"), "axis3_exec": _rr.get("axis3_exec")})
            shutil.rmtree(_d3, ignore_errors=True)
        finally:
            for k, v in old_envs.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            if old_e3 is None:
                os.environ.pop(EXEC3_FLAG, None)
            _EXEC3_SIG_CACHE["sig"] = None

        # 9) 261230 PICKLE_NET_GAIN_ROUTER_V1: 순이익 라우터 실배선 + 규칙 + 롤백
        _ng_old = {k: os.environ.get(k) for k in (NETGAIN_WIRE_FLAG, "PICKLE_ROUTING_V1", "ENV")}
        try:
            os.environ.pop("ENV", None)
            os.environ.pop("PICKLE_ROUTING_V1", None)
            os.environ[NETGAIN_WIRE_FLAG] = "1"
            _ng_pos = net_gain_decide("research", "compare 5 frameworks", direct_cost=100,
                                      request_cost=5, external_cost=10, review_cost=5)
            _ng_neg = net_gain_decide("research", "tiny lookup", direct_cost=20,
                                      request_cost=10, external_cost=10, wait_cost=5)
            _ng_simple = net_gain_decide("simple", "minor wording tweak", direct_cost=100, external_cost=10)
            _ng_recipe = net_gain_decide("simple", "use saved recipe", direct_cost=100,
                                         external_cost=10, has_reusable_recipe=True)
            _ng_struct = net_gain_decide("structural", "migrate core bus", direct_cost=100,
                                         external_cost=10, is_high_risk_structural=True)
            _ng_bad = net_gain_decide("codepack", "patch parser", direct_cost=100, external_cost=10,
                                      acceptance_criteria=["pass tests"])
            _ng_ok = net_gain_decide("codepack", "patch parser", direct_cost=100, external_cost=10,
                                     source_sha="abc123def456", acceptance_criteria=["pass tests"],
                                     allowed_scope=["parser.py"])
            _ng_dup = net_gain_decide("research", "compare 5 frameworks", direct_cost=100,
                                      request_cost=5, external_cost=10, review_cost=5,
                                      recent_orders=[_ng_pos.get("fingerprint")])
            rec("netgain_route_rules",
                _ng_pos.get("route") == "gemini_research" and _ng_pos.get("async_mode") and
                _ng_neg.get("route") == "pickle_direct" and _ng_neg.get("reason") == "non_positive_net_gain" and
                _ng_simple.get("route") == "pickle_direct" and _ng_recipe.get("route") == "zero_token" and
                _ng_struct.get("route") == "joint_audit" and bool(_ng_bad.get("blocked")) and
                "source_sha" in (_ng_bad.get("missing_fields") or []) and
                _ng_ok.get("route") == "codex_codepack" and not _ng_ok.get("blocked") and
                bool(_ng_dup.get("blocked")) and _ng_dup.get("reason") == "duplicate_order_fingerprint",
                {"pos": _ng_pos.get("route"), "neg": _ng_neg.get("reason"), "recipe": _ng_recipe.get("route"),
                 "struct": _ng_struct.get("route"), "bad_missing": _ng_bad.get("missing_fields"),
                 "ok": _ng_ok.get("route"), "dup": _ng_dup.get("reason")})

            # route(ctx) 훅 + 롤백: PICKLE_ROUTING_V1=0 → pickle_direct · 배선 off → net_gain 없음
            _rc_ctx = {"task_type": "research", "direct_cost": 100, "request_cost": 5, "external_cost": 10}
            _r_ng = route("긴 문서 요약", ctx=_rc_ctx)
            _ng1 = _r_ng.get("net_gain") or {}
            os.environ["PICKLE_ROUTING_V1"] = "0"
            _r_roll = route("긴 문서 요약", ctx=_rc_ctx)
            _ng2 = _r_roll.get("net_gain") or {}
            os.environ.pop("PICKLE_ROUTING_V1", None)
            os.environ[NETGAIN_WIRE_FLAG] = "0"
            _r_off = route("긴 문서 요약", ctx=_rc_ctx)
            rec("netgain_wired_route_rollback",
                _ng1.get("route") == "gemini_research" and bool(_ng1.get("wired")) and
                _ng2.get("route") == "pickle_direct" and bool(_ng2.get("rollback_active")) and
                "net_gain" not in _r_off and bool(_r_off.get("ok")),
                {"wired": _ng1.get("route"), "rollback": _ng2.get("route"),
                 "rollback_active": _ng2.get("rollback_active"), "off_has_netgain": "net_gain" in _r_off})

            _ng_mod = _netgain_mod()
            _ng_auto_t = _ng_mod.can_auto_apply(True) if _ng_mod is not None else None
            _ng_auto_f = _ng_mod.can_auto_apply(False) if _ng_mod is not None else None
            _ng_kpi = _ng_mod.KpiRecord().as_display_dict() if _ng_mod is not None else {}
            rec("netgain_autoapply_kpi_honesty",
                _ng_auto_t == (True, "verified_ok") and
                _ng_auto_f == (False, "blocked_unverified_external_output") and
                bool(_ng_kpi) and all(v == "[미확인]" for v in _ng_kpi.values()),
                {"auto_true": _ng_auto_t, "auto_false": _ng_auto_f, "kpi": _ng_kpi})
        except Exception as e:  # noqa: BLE001
            rec("netgain_exception", False, "%s: %s" % (type(e).__name__, e))
        finally:
            for k, v in _ng_old.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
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
        _tk, rest = _pop_opt(rest, "--ticket")
        _fl, rest = _pop_opt(rest, "--files")
        _ctx = {"ticket": _tk or "", "files": [x.strip() for x in (_fl or "").split(",") if x.strip()]}
        for _opt, _key in NETGAIN_CTX_OPTS:
            _v, rest = _pop_opt(rest, _opt)
            if _v is not None:
                _ctx[_key] = _v
        for _flag, _key in (("--recipe", "has_reusable_recipe"), ("--high-risk", "is_high_risk_structural")):
            if _flag in rest:
                _ctx[_key] = True
                rest = [a for a in rest if a != _flag]
        q = " ".join(rest).strip()
        if not q:
            print("ERROR: --route \"<작업 내용>\" 이 필요합니다", file=sys.stderr)
            return 2
        r = route(q, ctx=_ctx)
        if as_json:
            print(json.dumps(r, ensure_ascii=False))
        else:
            _print_route_text(r)
        return 0 if r.get("ok") else 1

    if cmd == "--exec":
        _tk, rest = _pop_opt(rest, "--ticket")
        _fl, rest = _pop_opt(rest, "--files")
        q = " ".join(rest).strip()
        if not q:
            print("ERROR: --exec \"<작업 내용>\" 이 필요합니다", file=sys.stderr)
            return 2
        _files = [x.strip() for x in (_fl or "").split(",") if x.strip()]
        r = exec_ladder(q, ticket=_tk or "", files=_files)
        if as_json:
            print(json.dumps(r, ensure_ascii=False))
        else:
            _print_exec_text(r)
        return 0 if r.get("ok") else 1

    if cmd == "--net-gain":
        _raw, rest = _pop_opt(rest, "--body")
        if _raw is None:
            _raw = " ".join(rest).strip()
        if not _raw:
            try:
                _raw = "" if sys.stdin.isatty() else sys.stdin.read().strip()
            except Exception:  # noqa: BLE001
                _raw = ""
        if not _raw:
            print("ERROR: --net-gain '<JSON>' (또는 stdin JSON) 이 필요합니다", file=sys.stderr)
            return 2
        try:
            body = json.loads(_raw)
        except Exception as e:  # noqa: BLE001
            print("ERROR: --net-gain JSON 파싱 실패: %s" % e, file=sys.stderr)
            return 2
        if not isinstance(body, dict):
            print("ERROR: --net-gain 입력은 JSON 객체여야 합니다", file=sys.stderr)
            return 2
        r = net_gain_decide(
            task_type=body.get("task_type") or "", summary=body.get("summary") or "",
            direct_cost=body.get("direct_cost", 0.0), request_cost=body.get("request_cost", 0.0),
            external_cost=body.get("external_cost", 0.0), wait_cost=body.get("wait_cost", 0.0),
            harvest_cost=body.get("harvest_cost", 0.0), review_cost=body.get("review_cost", 0.0),
            fix_cost=body.get("fix_cost", 0.0), apply_cost=body.get("apply_cost", 0.0),
            has_reusable_recipe=bool(body.get("has_reusable_recipe")),
            is_high_risk_structural=bool(body.get("is_high_risk_structural")),
            source_sha=body.get("source_sha"), acceptance_criteria=body.get("acceptance_criteria"),
            allowed_scope=body.get("allowed_scope"), fingerprint=body.get("fingerprint"),
            recent_orders=body.get("recent_orders"), task_id=body.get("task_id") or "")
        if as_json:
            print(json.dumps(r, ensure_ascii=False))
        elif r.get("enabled") is False:
            print("[router_core] 순이익 라우터: %s" % r.get("note"))
        elif r.get("error"):
            print("[router_core] 순이익 라우터 오류(fail-open): %s" % r.get("error"))
        else:
            print("[router_core] 순이익 라우터 → %s · blocked=%s · async=%s · net_gain=%.1f · reason=%s · fp=%s" % (
                r.get("route"), r.get("blocked"), r.get("async_mode"), float(r.get("net_gain") or 0.0),
                r.get("reason"), r.get("fingerprint")))
            if r.get("missing_fields"):
                print("  누락 필드: %s" % ", ".join(r.get("missing_fields") or []))
        return 0 if not r.get("error") else 1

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

    print("ERROR: 알 수 없는 명령 %r (--route | --exec | --net-gain | --axes | --selftest)" % cmd, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
