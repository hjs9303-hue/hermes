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

동적 지능 순환(270101 DYNLOOP · 무토큰 판단)
  기존 원장 셋(state/agent_perf_stats.json · logs/llm-usage.jsonl · state/receipts/quota_ledger_latest.json)만 읽어
  난이도별 reasoning_effort(python_sql/low/medium/high/xhigh) · 실행 방법 · 후보(계정·모델) 동적 점수 ·
  표본 부족(신규) 후보의 저위험 탐색 · 한도 기회비용 · 실패 시 재시도 전략을 route() 결과 "dyn_loop" 에 붙인다.
  원장이 없거나 깨져도 라우팅은 그대로(fail-open).

0원 · 롤백(1초)
  모든 축은 0원(무료)만 쓴다. ROUTER_CORE_V1=0 이면 어떤 축도 조회하지 않고
  bypass 로 끝난다(rc 0). 기존 라우터·맵 파일은 일절 수정하지 않는다(신규 파일 1개).

사용법
  router_core.py --route "<작업 내용>" [--json|--text]  5대 축 동시 조회 → 추천 순서 + 실행 명령
  router_core.py --route "…" --task-type research --direct-cost 100 --external-cost 20   순이익 라우터 결정 첨부(net_gain)
  router_core.py --net-gain '<json>' [--json]            순이익 라우터 결정 1건(JSON 입력, 없으면 stdin)
  router_core.py --axes [--json]                         5대 축 현황(소스·항목수·예상지연·0원 여부)
  router_core.py --quota [--refresh] [--json]             할당량 원장 실측·배정(5h/7d 잔여·리셋, 0토큰)
  router_core.py --selftest [--json]                     단위 테스트(5축 매칭·0원/속도 우선·통계 연계·롤백·순이익)

종료 코드: 0 성공 · 1 오류 · 2 인자 오류 · 4 자체시험 실패
"""
import hashlib
import json
import math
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


# ───────────────────────── 할당량 원장 연계 (270101 QUOTA_LEDGER_V1) ─────────────────────────
# 원장 파일(state/receipts/quota_ledger_latest.json) 하나만 읽는다(새 DB·데몬·스위치 0).
#   기록: codex_guard_wrapper.py(정상 실행 직후 Codex 실측) · quota_refresh_agy(agy usage, 0토큰)
#   읽기: route()·순이익 라우터 배정이 제공자별로 안전한 계정을 고르고 한도 소진 계정을 피한다.
# 규칙
#   ① 계정 ≠ 한도 풀(pool_id): 같은 풀(동일 계정·동일 리셋 시각)은 잔여를 합산하지 않는다.
#   ② 상태는 measured / stale / unknown 셋뿐 — unknown 은 여유 한도로 치지 않는다.
#   ③ 5h 또는 7d 사용률이 임계(기본 95%) 이상인 계정은 회피한다.
#   ④ 원장이 없거나 깨져도 라우팅은 그대로(fail-open, 후보 첫 번째 기본값).
QUOTA_SCHEMA = "quota_ledger_v1"
QUOTA_THRESHOLD_DEFAULT = 95.0
QUOTA_STALE_SEC = 1800.0
QUOTA_CANDIDATES = {
    "codex": ("codex_auto", "codex_auto_2", "codex_auto_3"),
    "gemini": ("gemini_pro", "gemini_2"),
}
QUOTA_AGY_HOMES = ("gemini_pro", "gemini_2")
QUOTA_TOKEN_ACCOUNTING = {
    "cached_input_tokens_included_in_input_tokens": True,
    "reasoning_output_tokens_included_in_output_tokens": True,
    "total_tokens_equals": "input_tokens + output_tokens",
    "verified_on_rollouts": "2744/2744 rows (2027-01-01 N100 실측): total==input+output, reasoning<=output",
    "note": "이중 계산 없음 — cached 는 input 안에, reasoning 은 output 안에 포함",
}
_QUOTA_PATH_OVERRIDE = None

# 270101 COLLAB3: 워커 이름(큐·배정기) ↔ 한도 원장 계정 이름 별칭 — 이름 불일치 구멍 닫기(새 스위치 0·0토큰).
QUOTA_ACCOUNT_ALIASES = {
    "gemini_auto": "gemini_pro",
    "gemini_auto_2": "gemini_2",
}


def quota_canonical_account(name):
    """워커명/계정명 → 한도 원장 계정명(예: gemini_auto→gemini_pro, gemini_auto_2→gemini_2)."""
    s = str(name or "").strip()
    return QUOTA_ACCOUNT_ALIASES.get(s, s)


def quota_worker_aliases(name):
    """계정명에 매핑된 워커 이름 목록(예: gemini_pro → ['gemini_auto'])."""
    c = quota_canonical_account(name)
    return [w for w, a in QUOTA_ACCOUNT_ALIASES.items() if a == c]


def quota_entry_for(ledger, worker_or_account):
    """한도 원장에서 워커명/계정명에 해당하는 계정 항목 1개를 찾는다(별칭 포함, 없으면 None)."""
    accounts = (ledger or {}).get("accounts") if isinstance(ledger, dict) else None
    if not isinstance(accounts, dict):
        return None
    for key in (str(worker_or_account or "").strip(), quota_canonical_account(worker_or_account)):
        if key and isinstance(accounts.get(key), dict):
            return accounts[key]
    return None


def _quota_path():
    return _QUOTA_PATH_OVERRIDE or os.path.join(STATE_DIR, "receipts", "quota_ledger_latest.json")


def _quota_schema_doc():
    return {
        "schema": QUOTA_SCHEMA,
        "account_fields": ["account", "provider", "model", "account_ref", "account_email", "org_id", "pool_id",
                           "token_usage", "primary_5h_used_percent", "primary_5h_resets_at",
                           "secondary_7d_used_percent", "secondary_7d_resets_at", "measured_at"],
        "state_values": ["measured", "stale", "unknown"],
        "stale_after_sec": QUOTA_STALE_SEC,
        "threshold_percent": QUOTA_THRESHOLD_DEFAULT,
        "pool_rule": "pool_id 같은 항목은 잔여 합산 금지(대표 1개만 계산)",
        "unknown_rule": "unknown 은 여유 한도로 계산하지 않는다(안전 폴백으로만 선택, 사유 표기)",
        "token_accounting": QUOTA_TOKEN_ACCOUNTING,
        "sources": ["codex_guard_wrapper.py (rollout 실측)", "agy usage (0토큰 CLI)"],
    }


def _quota_parse_iso(value):
    """ISO8601 문자열(또는 epoch) → epoch 초(float) 또는 None."""
    if value is None:
        return None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        try:
            return float(value)
        except (TypeError, ValueError):
            return None
    s = str(value).strip()
    if not s:
        return None
    try:
        if s.endswith("Z"):
            s = s[:-1] + "+00:00"
        d = datetime.fromisoformat(s)
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        return d.timestamp()
    except Exception:  # noqa: BLE001 — 깨진 시각은 모름(None)
        return None


def _quota_iso(epoch):
    try:
        return datetime.fromtimestamp(float(epoch), tz=timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    except Exception:  # noqa: BLE001
        return None


def _quota_num(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        return float(v)
    except (TypeError, ValueError):
        return None


def _quota_load(path=None):
    """원장 JSON 읽기(fail-open). 반환: (ledger|None, 오류문자열)."""
    p = path or _quota_path()
    d = _exec3_read_json(p)
    if isinstance(d, dict) and isinstance(d.get("accounts"), dict):
        return d, ""
    return None, ("missing" if not os.path.isfile(p) else "invalid")


def _quota_window(used, resets_epoch, now, threshold):
    """창 하나(5h 또는 7d)의 유효 사용률. 리셋 시각이 지났으면 새 창으로 보고 0%로 본다."""
    used_f = _quota_num(used)
    resets_ep = _quota_num(resets_epoch)
    countdown_sec = max(0, int(resets_ep - now)) if resets_ep else None
    out = {"used_percent": used_f, "remaining_percent": None,
           "resets_at_epoch": int(resets_ep) if resets_ep else None,
           "resets_at": _quota_iso(resets_ep) if resets_ep else None,
           "countdown_sec": countdown_sec,
           "reset_passed": False, "effective_used_percent": None,
           "effective_remaining_percent": None, "exhausted": None}
    if used_f is None:
        return out
    if resets_ep and resets_ep <= now:
        out["reset_passed"] = True
        out["countdown_sec"] = 0
        out["effective_used_percent"] = 0.0
        out["effective_remaining_percent"] = 100.0
        out["exhausted"] = False
        return out
    eff = max(0.0, min(100.0, used_f))
    out["effective_used_percent"] = round(eff, 2)
    out["effective_remaining_percent"] = round(100.0 - eff, 2)
    out["exhausted"] = bool(eff >= threshold)
    return out


def _quota_weekly_pace(entry, w7, now, warmup_sec=1800, *, state="measured"):
    """최근 1h/6h/24h 소비속도 기반 주간 조기소진 예측(충전 직후 왜곡 방지 포함)."""
    used_7d = w7.get("effective_used_percent")
    rem_7d = w7.get("effective_remaining_percent")
    cd_7d = w7.get("countdown_sec")
    res = {"weekly_eta_exhaust_sec": None, "weekly_early_exhaust_risk": False,
           "prediction_suppressed_reason": None, "burn_rate_per_hour": None,
           "burn_rate_source": None, "weekly_prediction_status": "unknown",
           "weekly_available_percent_per_hour": None}
    if w7.get("reset_passed"):
        res["prediction_suppressed_reason"] = "reset_needs_measurement"
        return res
    if state != "measured" or used_7d is None or rem_7d is None or cd_7d is None or cd_7d <= 0:
        res["prediction_suppressed_reason"] = "missing_or_stale_weekly_data"
        return res
    measured_at = _quota_parse_iso(entry.get("measured_at"))
    if measured_at is None or not math.isfinite(measured_at) or measured_at > now:
        res["prediction_suppressed_reason"] = "missing_or_invalid_measurement_time"
        return res
    res["weekly_available_percent_per_hour"] = round(rem_7d * 3600.0 / cd_7d, 3)
    elapsed_7d = 604800.0 - (w7["resets_at_epoch"] - measured_at)
    if elapsed_7d < float(warmup_sec) or used_7d < 5.0:
        res["prediction_suppressed_reason"] = "post_reset_warmup"
        return res
    rates = []
    br = entry.get("burn_rates") if isinstance(entry.get("burn_rates"), dict) else {}
    for k in ("1h", "6h", "24h"):
        v = _quota_num(br.get(k))
        if v is not None and math.isfinite(v) and v > 0:
            rates.append(v)
    peak_rate = max(rates) if rates else used_7d * 3600.0 / elapsed_7d
    res["burn_rate_source"] = "recent" if rates else "cycle_average"
    res["weekly_prediction_status"] = "estimated"
    res["burn_rate_per_hour"] = round(peak_rate, 3)
    if peak_rate > 0:
        eta_sec = (rem_7d / peak_rate) * 3600.0
        res["weekly_eta_exhaust_sec"] = int(eta_sec)
        if eta_sec < cd_7d:
            res["weekly_early_exhaust_risk"] = True
    return res


def quota_account_state(entry, now=None, threshold=QUOTA_THRESHOLD_DEFAULT, *, weekly_pace=True):
    """원장 항목 1개 → 한도 상태(measured/stale/unknown)와 유효 잔여율·회피 여부."""
    now = time.time() if now is None else float(now)
    e = entry if isinstance(entry, dict) else {}
    _raw_acct = str(e.get("account") or "").strip()
    acct = quota_canonical_account(_raw_acct)
    provider = str(e.get("provider") or "")
    measured_ep = _quota_parse_iso(e.get("measured_at"))
    ep5 = e.get("primary_5h_resets_at_epoch")
    ep7 = e.get("secondary_7d_resets_at_epoch")
    if ep5 is None:
        ep5 = _quota_parse_iso(e.get("primary_5h_resets_at"))
    if ep7 is None:
        ep7 = _quota_parse_iso(e.get("secondary_7d_resets_at"))
    w5 = _quota_window(e.get("primary_5h_used_percent"), ep5, now, threshold)
    w7 = _quota_window(e.get("secondary_7d_used_percent"), ep7, now, threshold)
    has_any = (w5["used_percent"] is not None) or (w7["used_percent"] is not None)
    age = (now - measured_ep) if measured_ep is not None else None
    if measured_ep is None or not has_any:
        state = "unknown"
        why = str(e.get("unknown_reason") or e.get("state_reason") or "no_measurement")
    elif age is not None and age > QUOTA_STALE_SEC:
        state = "stale"
        why = "age_sec=%d>%d" % (int(age), int(QUOTA_STALE_SEC))
    else:
        state = "measured"
        why = "fresh"
    rems = [w["effective_remaining_percent"] for w in (w5, w7) if w["effective_remaining_percent"] is not None]
    score = round(min(rems), 2) if rems else None
    exhausted = any(w["exhausted"] is True for w in (w5, w7)) if state != "unknown" else False
    pace = _quota_weekly_pace(e, w7, now, state=state) if weekly_pace else {}
    needs_recheck = bool(w5["reset_passed"])
    return {
        "account": acct, "provider": provider,
        "pool_id": str(e.get("pool_id") or (provider + ":" + acct if acct else "")),
        "state": state, "state_reason": why,
        "measured_at": e.get("measured_at"), "age_sec": int(age) if age is not None else None,
        "source": e.get("source"),
        "primary_5h_used_percent": w5["effective_used_percent"],
        "primary_5h_remaining_percent": w5["effective_remaining_percent"],
        "primary_5h_resets_at": w5["resets_at"],
        "primary_5h_resets_at_epoch": w5["resets_at_epoch"],
        "primary_5h_countdown_sec": w5["countdown_sec"],
        "primary_5h_reset_passed": w5["reset_passed"],
        "needs_ledger_recheck": needs_recheck,
        "recheck_reason": "5h_reset_passed" if needs_recheck else None,
        "secondary_7d_used_percent": w7["effective_used_percent"],
        "secondary_7d_remaining_percent": w7["effective_remaining_percent"],
        "secondary_7d_resets_at": w7["resets_at"],
        "secondary_7d_resets_at_epoch": w7["resets_at_epoch"],
        "secondary_7d_countdown_sec": w7["countdown_sec"],
        "secondary_7d_reset_passed": w7["reset_passed"],
        **pace,
        "score": score, "exhausted": bool(exhausted),
        "safe": bool(state != "unknown" and not exhausted),
        **({"account_alias_of": _raw_acct} if _raw_acct and _raw_acct != acct else {}),
        **({"worker_aliases": quota_worker_aliases(acct)} if quota_worker_aliases(acct) else {}),
    }


def _quota_tier(st):
    """고를 순서: ① measured 안전 ② stale 안전 ③ unknown ④ 한도 초과(회피 대상). unknown 은 여유로 치지 않는다."""
    if st.get("state") == "measured" and not st.get("exhausted"):
        return 0
    if st.get("state") == "stale" and not st.get("exhausted"):
        return 1
    if st.get("state") == "unknown":
        return 2
    return 3


def _quota_sort_key(st):
    score = st.get("score")
    return (_quota_tier(st), -(score if score is not None else -1.0), str(st.get("account") or ""))


def quota_pick_account(provider, candidates=None, ledger=None, threshold=QUOTA_THRESHOLD_DEFAULT, now=None, path=None):
    """제공자(provider) 안에서 잔여 한도가 가장 안전한 계정 1개를 고른다.
    - measured 안전 → stale 안전 → unknown(안전 폴백, 여유로 계산 안 함) → 한도 초과 순.
    - 5h 또는 7d 사용률 ≥ threshold 인 계정은 회피하고, unknown 만 남으면 unknown 을 고르며 사유를 남긴다.
    - 같은 풀(pool_id)은 후보를 풀 단위로 1번만 세고 잔여를 합산하지 않는다."""
    now = time.time() if now is None else float(now)
    led = ledger if isinstance(ledger, dict) and "accounts" in ledger else None
    if led is None:
        led, err = _quota_load(path)
    else:
        err = ""
    _raw_names = list(candidates) if candidates else list(QUOTA_CANDIDATES.get(provider, ()))
    names = []
    for _n in _raw_names:
        _cn = quota_canonical_account(_n)
        if _cn and _cn not in names:
            names.append(_cn)
    if led is None:
        states = [quota_account_state({"account": a, "provider": provider}, now=now, threshold=threshold) for a in names]
        return {"provider": provider, "available": False, "ledger_error": err or "missing",
                "threshold": threshold, "selected": names[0] if names else None,
                "reason": "ledger_missing_default" if names else "no_candidates",
                "account": states[0] if states else None, "candidates": states, "pools": [],
                "unknown_not_counted_as_plenty": True}
    accounts = led.get("accounts") if isinstance(led.get("accounts"), dict) else {}
    for k, v in accounts.items():
        if isinstance(v, dict) and str(v.get("provider") or "").lower() == provider and k not in names:
            names.append(k)
    rows = []
    for name in names:
        ent = accounts.get(name) if isinstance(accounts.get(name), dict) else {"account": name, "provider": provider}
        st = quota_account_state(ent, now=now, threshold=threshold, weekly_pace=False)
        if not st.get("account"):
            st["account"] = name
        if not st.get("provider"):
            st["provider"] = provider
        if not st.get("pool_id"):
            st["pool_id"] = "%s:%s" % (provider, st["account"])
        rows.append((st, ent))
    rows.sort(key=lambda row: _quota_sort_key(row[0]))
    states = [st for st, _ in rows]
    seen_pools = {}
    weekly_sources = {}
    for st, ent in rows:
        pid = st["pool_id"]
        if pid not in seen_pools:
            seen_pools[pid] = st
            weekly_sources[pid] = (ent, st["state"])
            continue
        base = seen_pools[pid]
        base.setdefault("duplicate_accounts", []).append(st["account"])
        if st["state"] == "unknown":
            continue
        for window in ("primary_5h", "secondary_7d"):
            used_key = window + "_used_percent"
            used, base_used = st[used_key], base[used_key]
            if used is not None and (base_used is None or used > base_used):
                for field in ("used_percent", "remaining_percent", "resets_at",
                              "resets_at_epoch", "countdown_sec", "reset_passed"):
                    key = window + "_" + field
                    base[key] = st[key]
                if window == "secondary_7d":
                    weekly_sources[pid] = (ent, st["state"])
                if used >= threshold:
                    base.update(exhausted=True, safe=False)
        base["needs_ledger_recheck"] = base["primary_5h_reset_passed"]
        base["recheck_reason"] = "5h_reset_passed" if base["needs_ledger_recheck"] else None
        if st["score"] is not None and (base["score"] is None or st["score"] < base["score"]):
            base["score"] = st["score"]

    pool_paces = {}
    for pid, base in seen_pools.items():
        ent, state = weekly_sources[pid]
        w7 = {field: base["secondary_7d_" + output] for field, output in (
            ("effective_used_percent", "used_percent"),
            ("effective_remaining_percent", "remaining_percent"),
            ("resets_at_epoch", "resets_at_epoch"),
            ("countdown_sec", "countdown_sec"),
            ("reset_passed", "reset_passed"),
        )}
        pool_paces[pid] = _quota_weekly_pace(ent, w7, now, state=state)
        base.update(pool_paces[pid])
    for st in states:
        st.update(pool_paces[st["pool_id"]])
    order = sorted(seen_pools, key=lambda pid: _quota_sort_key(seen_pools[pid]))
    picked = seen_pools[order[0]] if order else None
    if picked is None:
        return {"provider": provider, "available": True, "threshold": threshold, "selected": None,
                "reason": "no_candidates", "account": None, "candidates": [], "pools": [],
                "ledger_updated_at": led.get("updated_at"), "unknown_not_counted_as_plenty": True}
    if picked.get("state") == "unknown":
        reason = "unknown_fallback"
    elif picked.get("exhausted"):
        reason = "all_exhausted_best_effort"
    elif picked.get("state") == "stale":
        reason = "stale_best_remaining"
    else:
        reason = "best_remaining"
    pools = []
    for pid in order:
        st = seen_pools[pid]
        members = [st.get("account")] + list(st.get("duplicate_accounts") or [])
        pools.append({"pool_id": pid, "representative": st.get("account"), "members": members,
                      "shared": len(members) > 1, "counted_once": True,
                      "state": st.get("state"),
                      "remaining_5h_percent": st.get("primary_5h_remaining_percent"),
                      "remaining_7d_percent": st.get("secondary_7d_remaining_percent"),
                      "primary_5h_resets_at": st.get("primary_5h_resets_at"),
                      "secondary_7d_resets_at": st.get("secondary_7d_resets_at"),
                      **pool_paces[pid],
                      "note": "같은 풀 잔여는 합산하지 않음(대표 1개만 계산)"})
    return {"provider": provider, "available": True, "threshold": threshold,
            "selected": picked.get("account"), "reason": reason, "account": picked,
            "candidates": states, "pools": pools,
            "ledger_updated_at": led.get("updated_at"), "ledger_error": None,
            "unknown_not_counted_as_plenty": True}


def quota_assign(providers=("codex", "gemini"), ledger=None, threshold=QUOTA_THRESHOLD_DEFAULT, now=None, path=None):
    """제공자별 계정 배정 1회 계산 → {provider: quota_pick_account 결과}."""
    led = ledger if isinstance(ledger, dict) and "accounts" in ledger else None
    err = ""
    if led is None:
        led, err = _quota_load(path)
    out = {"available": isinstance(led, dict), "ledger_path": path or _quota_path(),
           "ledger_updated_at": (led or {}).get("updated_at") if isinstance(led, dict) else None,
           "ledger_error": None if isinstance(led, dict) else (err or "missing"),
           "threshold": threshold, "unknown_not_counted_as_plenty": True, "providers": {}}
    for prov in providers:
        out["providers"][str(prov)] = quota_pick_account(
            str(prov), ledger=led, threshold=threshold, now=now, path=path)
    out["transfer"] = quota_dynamic_transfer(out)
    return out


def quota_dynamic_transfer(assign_out, weekly_transfer_threshold=80.0, max_concurrent_per_pool=2, active_pool_counts=None):
    """주간 사용률 임계(기본 80%) 또는 조기소진 위험 시 타 제공자로 자동 이관 및 동시배정 초과 방지."""
    provs = (assign_out or {}).get("providers") or {}
    counts = active_pool_counts or {}
    gem = (provs.get("gemini") or {}).get("account") or {}
    cod = (provs.get("codex") or {}).get("account") or {}
    gem_u7 = gem.get("secondary_7d_used_percent")
    gem_pool = gem.get("pool_id")
    cod_pool = cod.get("pool_id")
    gem_over_conc = bool(gem_pool and counts.get(gem_pool, 0) >= max_concurrent_per_pool)
    cod_over_conc = bool(cod_pool and counts.get(cod_pool, 0) >= max_concurrent_per_pool)
    need_transfer = bool(
        (isinstance(gem_u7, (int, float)) and gem_u7 >= weekly_transfer_threshold)
        or gem.get("weekly_early_exhaust_risk")
        or gem_over_conc
    )
    if need_transfer and cod.get("safe") and not cod_over_conc:
        return {"recommended": True, "from": "gemini", "to": "codex",
                "reason": "concurrency_limit" if gem_over_conc else "weekly_80pct_or_early_exhaust"}
    return {"recommended": False, "from": None, "to": None, "reason": "no_transfer_needed"}


def _quota_apply_net_gain(ng, quota=None):
    """순이익 라우터가 고른 위임 경로(gemini_research/codex_codepack/joint_audit)에
    한도 원장의 안전한 계정을 붙이고, 그 제공자의 모든 계정이 임계 초과면 pickle_direct 로 회피한다.
    unknown 은 회피하지도 여유로 치지도 않는다(사유 unknown_fallback 으로 표기)."""
    if not isinstance(ng, dict):
        return ng
    route_v = str(ng.get("route") or "")
    need = {"gemini_research": ("gemini",), "codex_codepack": ("codex",),
            "joint_audit": ("codex", "gemini")}.get(route_v)
    if not need:
        return ng
    q = quota if isinstance(quota, dict) and quota.get("available") else quota_assign(providers=need)
    if not isinstance(q, dict) or not q.get("available"):
        return ng
    out = dict(ng)
    picks = {}
    for prov in need:
        p = (q.get("providers") or {}).get(prov) or {}
        acct = p.get("account") or {}
        picks[prov] = {"selected": p.get("selected"), "reason": p.get("reason"),
                       "state": acct.get("state"),
                       "remaining_5h_percent": acct.get("primary_5h_remaining_percent"),
                       "remaining_7d_percent": acct.get("secondary_7d_remaining_percent"),
                       "threshold": q.get("threshold")}
    out["quota_accounts"] = picks
    if all(picks[prov].get("reason") == "all_exhausted_best_effort" for prov in need):
        out["route_original"] = route_v
        out["route"] = "pickle_direct"
        out["quota_blocked"] = True
        out["quota_block_reason"] = "quota_exhausted:" + ",".join(need)
        out["reason"] = "quota_exhausted_" + "+".join(need)
    else:
        out["quota_blocked"] = False
    return out


def quota_parse_agy_usage(text):
    """`agy usage` 출력 파싱(0토큰 CLI). 예:
      Gemini Models<TAB>Weekly Limit Remaining<TAB>28%<TAB>2027-01-05T14:12:58Z
      Gemini Models<TAB>Five Hour Limit Remaining<TAB>90%<TAB>2027-01-01T08:19:19Z
    → {'signed_in': True, 'groups': {'gemini_models': {'weekly_remaining_percent': 28.0, ...}, ...}}
    로그인 안 됨 문구만 있으면 {'signed_in': False, 'error': ...}."""
    groups = {}
    signed_in = False
    err = None
    for raw in (text or "").splitlines():
        ln = raw.replace("\\t", "\t").strip()
        if not ln:
            continue
        low = ln.lower()
        if "sign in" in low or low.startswith("error"):
            err = ln[:160]
            continue
        parts = ln.split("\t")
        if len(parts) < 3:
            continue
        grp = parts[0].strip().lower().replace(" ", "_")
        label = parts[1].strip().lower()
        val = parts[2].strip().rstrip("%").strip()
        ts = parts[3].strip() if len(parts) > 3 else ""
        try:
            pct = float(val)
        except ValueError:
            continue
        signed_in = True
        g = groups.setdefault(grp, {})
        ep = _quota_parse_iso(ts) if ts else None
        if "weekly" in label:
            g["weekly_remaining_percent"] = pct
            g["weekly_resets_at"] = _quota_iso(ep) if ep else None
            g["weekly_resets_at_epoch"] = int(ep) if ep else None
        elif "five hour" in label or "five_hour" in label or "5h" in label:
            g["five_hour_remaining_percent"] = pct
            g["five_hour_resets_at"] = _quota_iso(ep) if ep else None
            g["five_hour_resets_at_epoch"] = int(ep) if ep else None
    return {"signed_in": signed_in, "error": err, "groups": groups}


def _quota_rebuild_pools(led):
    """같은 pool_id 를 하나의 풀로 묶는다 — 잔여는 합산하지 않고 대표(가장 최신 실측) 1개만 기록."""
    accts = led.get("accounts") if isinstance(led.get("accounts"), dict) else {}
    pools = {}
    for name, ent in accts.items():
        if not isinstance(ent, dict):
            continue
        pid = str(ent.get("pool_id") or ("%s:%s" % (ent.get("provider") or "?", name)))
        p = pools.setdefault(pid, {"pool_id": pid, "provider": ent.get("provider"),
                                   "members": [], "counted_once": True,
                                   "note": "같은 풀은 잔여를 합산하지 않는다(대표 1개만)"})
        p["members"].append(name)
    for pid, p in pools.items():
        p["shared"] = len(p["members"]) > 1
        best = None
        for m in p["members"]:
            ent = accts.get(m) if isinstance(accts.get(m), dict) else {}
            mt = _quota_parse_iso(ent.get("measured_at"))
            if mt is not None and (best is None or mt > best[0]):
                best = (mt, m)
        if best:
            rep = accts.get(best[1]) or {}
            p["representative"] = best[1]
            p["measured_at"] = rep.get("measured_at")
            p["primary_5h_resets_at"] = rep.get("primary_5h_resets_at")
            p["secondary_7d_resets_at"] = rep.get("secondary_7d_resets_at")
            # 풀 값은 멤버 중 가장 많이 쓴(보수적) 값 — 잔여를 합산하지 않는다
            u5s = [accts[m].get("primary_5h_used_percent") for m in p["members"]
                   if isinstance(accts.get(m), dict) and isinstance(accts[m].get("primary_5h_used_percent"), (int, float))
                   and not isinstance(accts[m].get("primary_5h_used_percent"), bool)]
            u7s = [accts[m].get("secondary_7d_used_percent") for m in p["members"]
                   if isinstance(accts.get(m), dict) and isinstance(accts[m].get("secondary_7d_used_percent"), (int, float))
                   and not isinstance(accts[m].get("secondary_7d_used_percent"), bool)]
            p["primary_5h_used_percent"] = max(u5s) if u5s else None
            p["secondary_7d_used_percent"] = max(u7s) if u7s else None
            p["members_disagree"] = bool((len(set(u5s)) > 1) or (len(set(u7s)) > 1))
    led["pools"] = pools
    return pools


def _quota_write_merge(entries, path=None):
    """원장에 entries(계정키→항목)를 합쳐 원자적으로 저장. receipts 폴더 flock 으로 다른 기록자와 직렬화."""
    p = path or _quota_path()
    res = {"path": p, "updated": False}
    try:
        d = os.path.dirname(p)
        if d:
            os.makedirs(d, exist_ok=True)
        import fcntl
        dir_fd = os.open(d or ".", os.O_RDONLY)
        try:
            fcntl.flock(dir_fd, fcntl.LOCK_EX)
            try:
                with open(p, encoding="utf-8") as fh:
                    led = json.load(fh)
                if not isinstance(led, dict):
                    led = {}
            except Exception:  # noqa: BLE001 — 없거나 깨진 원장은 새로 만든다
                led = {}
            accts = led.get("accounts") if isinstance(led.get("accounts"), dict) else {}
            for k, v in (entries or {}).items():
                if isinstance(v, dict):
                    accts[str(k)] = v
            led = {"schema": QUOTA_SCHEMA, "updated_at": _quota_iso(time.time()),
                   "accounts": accts, "unknown_not_counted_as_plenty": True}
            _quota_rebuild_pools(led)
            tmp = p + ".tmp.%d" % os.getpid()
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(led, fh, ensure_ascii=False, indent=1)
            os.replace(tmp, p)
            res.update({"updated": True, "accounts": len(accts)})
        finally:
            try:
                fcntl.flock(dir_fd, fcntl.LOCK_UN)
            except Exception:  # noqa: BLE001
                pass
            os.close(dir_fd)
    except Exception as exc:  # noqa: BLE001 — 원장 쓰기 실패가 라우터를 막지 않는다
        res["error"] = type(exc).__name__
    return res


def quota_refresh_agy(homes=None, path=None, timeout=20, stale_sec=None, now=None, ledger=None):
    """`agy usage`(0토큰 CLI)로 Gemini 계정의 5h/7d 잔여율·리셋 시각을 읽어 원장에 합친다.
    - agy 는 '남은 %' 를 보고하므로 used = 100 - remaining 로 통일(Codex 와 같은 의미 체계).
    - 5h/7d 리셋 시각이 같은 홈끼리는 같은 한도 풀(pool_id) — 잔여를 합산하지 않는다.
    - stale_sec 이 주어지면 원장 Gemini 실측이 그보다 새로우면 건너뛴다(게이트가 자주 불러도 agy 호출 최소화)."""
    now = time.time() if now is None else float(now)
    base = os.path.join(os.path.expanduser("~"), ".gemini-homes")
    home_list = [str(h) for h in (homes or QUOTA_AGY_HOMES)]
    led = ledger if isinstance(ledger, dict) else _quota_load(path)[0]
    if stale_sec is not None and isinstance(led, dict):
        newest = None
        for _k, e in (led.get("accounts") or {}).items():
            if not isinstance(e, dict) or str(e.get("provider") or "") != "gemini":
                continue
            ep = _quota_parse_iso(e.get("measured_at"))
            if ep is not None and (newest is None or ep > newest):
                newest = ep
        if newest is not None and (now - newest) <= float(stale_sec):
            return {"ok": True, "skipped": "fresh", "age_sec": int(now - newest), "stale_sec": float(stale_sec)}
    agy = shutil.which("agy") or "/home/fred9303/.local/bin/agy"
    if not os.path.isfile(agy):
        return {"ok": False, "reason": "agy_missing", "accounts": {}}

    def _one(h):
        hd = os.path.join(base, h)
        if not os.path.isdir(hd):
            return h, None, "home_missing"
        env = dict(os.environ)
        env["HOME"] = hd
        try:
            p = subprocess.run([agy, "usage"], capture_output=True, text=True, timeout=timeout, env=env)
        except Exception as e:  # noqa: BLE001
            return h, None, type(e).__name__
        return h, (p.stdout or ""), ((p.stderr or "").strip()[:160] or None)

    try:
        with ThreadPoolExecutor(max_workers=max(1, min(2, len(home_list)))) as ex:
            outs = list(ex.map(_one, home_list))
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "reason": "exec_error:%s" % type(e).__name__, "accounts": {}}
    measured_at = _quota_iso(now)
    entries, errors = {}, {}
    for h, out, err in outs:
        home_dir = os.path.join(base, h)
        ent = {"account": h, "provider": "gemini", "home": home_dir, "model": None,
               "token_usage": None, "token_usage_note": "agy usage 는 잔여율만 보고(토큰 수 미제공)",
               "source": "agy usage", "measured_at": None,
               "primary_5h_used_percent": None, "primary_5h_resets_at": None, "primary_5h_resets_at_epoch": None,
               "secondary_7d_used_percent": None, "secondary_7d_resets_at": None,
               "secondary_7d_resets_at_epoch": None,
               "pool_id": "gemini:" + h, "source_state": "UNKNOWN"}
        if out is None:
            ent["unknown_reason"] = "agy_" + str(err or "error")
            errors[h] = ent["unknown_reason"]
            entries[h] = ent
            continue
        parsed = quota_parse_agy_usage(out)
        if not parsed.get("signed_in"):
            ent["unknown_reason"] = "agy_not_signed_in"
            if parsed.get("error"):
                ent["agy_error"] = parsed["error"]
            errors[h] = "agy_not_signed_in"
            entries[h] = ent
            continue
        g = (parsed.get("groups") or {}).get("gemini_models") or {}
        r5 = g.get("five_hour_remaining_percent")
        r7 = g.get("weekly_remaining_percent")
        e5 = g.get("five_hour_resets_at_epoch")
        e7 = g.get("weekly_resets_at_epoch")
        if r5 is None and r7 is None:
            ent["unknown_reason"] = "gemini_models_rows_missing"
            errors[h] = "gemini_models_rows_missing"
            entries[h] = ent
            continue
        fp = "%s|%s" % (e5 or "-", e7 or "-")
        ent.update({
            "primary_5h_used_percent": (round(100.0 - float(r5), 2) if r5 is not None else None),
            "primary_5h_resets_at": g.get("five_hour_resets_at"),
            "primary_5h_resets_at_epoch": e5,
            "secondary_7d_used_percent": (round(100.0 - float(r7), 2) if r7 is not None else None),
            "secondary_7d_resets_at": g.get("weekly_resets_at"),
            "secondary_7d_resets_at_epoch": e7,
            "remaining_5h_percent_reported": r5, "remaining_7d_percent_reported": r7,
            "measured_at": measured_at, "source_state": "EXACT",
            "value_basis": "used = 100 - remaining (agy usage reports Limit Remaining)",
            "pool_id": ("gemini:pool:" + hashlib.sha1(fp.encode("utf-8")).hexdigest()[:12]) if (e5 or e7) else ("gemini:" + h),
            "groups": parsed.get("groups") or {},
            "agy_stderr": err,
        })
        entries[h] = ent
    wr = _quota_write_merge(entries, path=path) if entries else {"updated": False}
    return {"ok": True, "measured_at": measured_at, "accounts": list(entries.keys()),
            "errors": errors or None, "entries": entries, "ledger": wr, "stale_sec": stale_sec}


# ───────────────────────── 270101 DYNLOOP: 동적 지능 순환(무토큰 판단) ─────────────────────────
#  모델·계정·추론 강도·실행 방법·재시도 전략을 AI 호출 없이 Python 계산만으로 고른다(무토큰).
#  새 DB·파일·원장·스위치 없음 — 이미 있는 원장 셋만 읽는다(읽기 실패는 fail-open, 사유만 남김).
#    성과 원장 state/agent_perf_stats.json  … auto_assign._worker_perf_scores 와 같은 공식(first_ok+verify−rework)
#    실행 원장 logs/llm-usage.jsonl          … 최근 호출의 성공률(ok)·소요(ms)·토큰 비용
#    한도 원장 state/receipts/quota_ledger_latest.json … quota_assign() 재사용(잔여율·리셋)
#  결정 ① 난이도(decide_collab_level L0~L5) → reasoning_effort·실행 방법
#       ② 후보(계정·모델) 동적 점수 = 성공률·속도·토큰 비용·재작업률·문맥 연속성·잔여 한도
#       ③ 표본 부족(신규) 후보 → 저위험 작업에서만 제한적 탐색(3회 중 1회 회전, 영구 배제 없음)
#       ④ 한도 기회비용 → 잔여 한도 낮은 계정은 단순 작업에서 회피하고 중요 작업에 보존
#       ⑤ 실패 시 재시도 전략 → enrich_context / raise_effort / switch_model / independent_consult
DYN_VERSION = "270101.v1"
DYN_USAGE_TAIL_BYTES = 384 * 1024
DYN_CACHE_TTL_SEC = 60.0
DYN_MIN_SAMPLES = 3
DYN_EXPLORE_EVERY = 3
DYN_RESERVE_USED_PCT = 70.0
DYN_CONSERVE_PENALTY = 20.0
DYN_UNCERTAIN_PENALTY = 8.0  # 표본 부족 후보는 중요 작업에서만 감점(탐색은 저위험 작업 전용)
DYN_SPEED_REF_MIN = 60.0
DYN_TOKEN_REF = 50000.0
DYN_WEIGHTS = {"success": 0.30, "speed": 0.15, "cost": 0.10, "rework": 0.15, "context": 0.10, "quota": 0.20}
DYN_EFFORT_BY_LEVEL = {"L0": "python_sql", "L1": "low", "L2": "medium", "L3": "medium", "L4": "high", "L5": "xhigh"}
DYN_EFFORT_LADDER = ("python_sql", "low", "medium", "high", "xhigh")
DYN_RETRY_LADDER = ("enrich_context", "raise_effort", "switch_model", "independent_consult")
DYN_RETRY_RX = (
    ("enrich_context", re.compile(r"문맥|context|잘림|truncat|토큰\s*부족|입력\s*부족|incomplete|missing|누락|자료\s*부족", re.I)),
    ("switch_model", re.compile(r"한도|quota|rate[\s_-]?limit|429|소진|exhaust|unavailable|사용\s*불가|timeout|시간\s*초과|crash|exception|도구\s*오류|tool_error|model_error", re.I)),
    ("raise_effort", re.compile(r"추론|reason|논리|logic|오답|틀|부정확|정확도|검증|verify|assert|테스트|test|실패|fail|시험|품질", re.I)),
)
#  시험용 경로 주입(기존 _QUOTA_PATH_OVERRIDE 와 같은 패턴 — 환경변수 스위치 아님)
_DYN_PERF_PATH_OVERRIDE = None
_DYN_USAGE_PATH_OVERRIDE = None
_DYN_CACHE = {}


def _dyn_num(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    if f != f or f in (float("inf"), float("-inf")):
        return None
    return f


def _dyn_cached(kind, path, loader):
    """같은 파일이 안 바뀌었으면(mtime·size) 다시 읽지 않는다. 자주 커지는 로그는 TTL(60초) 안이면 재사용."""
    now = time.time()
    try:
        st = os.stat(path)
        sig = (st.st_mtime_ns, st.st_size)
    except OSError:
        _DYN_CACHE.pop((kind, path), None)
        return loader(path)
    hit = _DYN_CACHE.get((kind, path))
    if hit and (hit[0] == sig or (now - hit[2]) < DYN_CACHE_TTL_SEC):
        return hit[1]
    val = loader(path)
    _DYN_CACHE[(kind, path)] = (sig, val, now)
    return val


def _dyn_perf_lookup(names, path=None):
    """agent_perf_stats.json 에서 필요한 worker 행만 뽑는다(전체 JSON 파싱 대신 '"who"' 행만 찾아 그 객체만 디코드).
    점수식은 auto_assign._worker_perf_scores 와 동일(first_ok_pct + verify_pass_pct − rework_pct)."""
    p = path or _DYN_PERF_PATH_OVERRIDE or os.path.join(STATE_DIR, "agent_perf_stats.json")
    want = sorted({str(n).strip().lower() for n in (names or ()) if str(n).strip()})
    try:
        st = os.stat(p)
        sig = (st.st_mtime_ns, st.st_size)
    except OSError:
        return {}, "missing"
    key = ("perf", p, tuple(want))
    hit = _DYN_CACHE.get(key)
    if hit and hit[0] == sig:
        return hit[1]
    try:
        with open(p, encoding="utf-8", errors="ignore") as fh:
            raw = fh.read()
    except OSError:
        return {}, "error"
    rows = {}
    for nm in want:
        idx = raw.find('"who": "%s"' % nm)
        if idx < 0:
            continue
        s = raw.rfind("{", 0, idx)
        if s < 0:
            continue
        try:
            row, _end = json.JSONDecoder().raw_decode(raw, s)
        except Exception:  # noqa: BLE001 — 이상한 행은 건너뛴다
            continue
        if not isinstance(row, dict) or str(row.get("who") or "").strip().lower() != nm:
            continue
        ok = _dyn_num(row.get("first_ok_pct"))
        vp = _dyn_num(row.get("verify_pass_pct"))
        rw = _dyn_num(row.get("rework_pct"))
        rows[nm] = {"done": int(_dyn_num(row.get("done")) or 0), "first_ok_pct": ok,
                    "verify_pass_pct": vp, "rework_pct": rw, "avg_min": _dyn_num(row.get("avg_min")),
                    "perf_score": round((ok or 0.0) + (vp or 0.0) - (rw or 0.0), 2)}
    state = "ok" if rows else ("no_match" if '"workers"' in raw else "empty_or_invalid")
    _DYN_CACHE[key] = (sig, (rows, state))
    return rows, state


def _dyn_bump(agg, key, ok, ms, tok, model):
    a = agg.get(key)
    if a is None:
        a = agg[key] = {"n": 0, "ok_n": 0, "ok_known": 0, "ms_sum": 0.0, "ms_n": 0,
                        "tok_sum": 0.0, "tok_n": 0, "models": {}}
    a["n"] += 1
    if ok is not None:
        a["ok_known"] += 1
        a["ok_n"] += 1 if ok else 0
    if ms is not None:
        a["ms_sum"] += ms
        a["ms_n"] += 1
    if tok is not None:
        a["tok_sum"] += tok
        a["tok_n"] += 1
    if model:
        a["models"][model] = a["models"].get(model, 0) + 1


def _dyn_finish(agg):
    out = {}
    for k, a in agg.items():
        top = sorted(a["models"].items(), key=lambda kv: (-kv[1], kv[0]))[:1]
        out[k] = {"n": a["n"],
                  "ok_rate": round(a["ok_n"] / float(a["ok_known"]), 4) if a["ok_known"] else None,
                  "avg_ms": round(a["ms_sum"] / a["ms_n"], 1) if a["ms_n"] else None,
                  "tokens_avg": round(a["tok_sum"] / a["tok_n"], 1) if a["tok_n"] else None,
                  "top_model": top[0][0] if top else None}
    return out


def _dyn_usage_parse(path):
    """logs/llm-usage.jsonl 꼬리(최근 DYN_USAGE_TAIL_BYTES) → worker별·모델별 성공률/소요/토큰 평균, 티켓별 담당 이력."""
    agg_w, agg_m, tickets = {}, {}, {}
    n = 0
    try:
        size = os.path.getsize(path)
        with open(path, "rb") as fh:
            if size > DYN_USAGE_TAIL_BYTES:
                fh.seek(size - DYN_USAGE_TAIL_BYTES)
                fh.readline()  # 잘린 첫 줄 버림
            for raw in fh:
                raw = raw.strip()
                if not raw:
                    continue
                try:
                    r = json.loads(raw)
                except Exception:  # noqa: BLE001 — 깨진 줄은 건너뛴다
                    continue
                if not isinstance(r, dict):
                    continue
                n += 1
                ok = r.get("ok") if isinstance(r.get("ok"), bool) else (False if r.get("error") else None)
                ms = _dyn_num(r.get("ms"))
                ms = ms if (ms is not None and ms > 0) else None
                it, ot = r.get("input_tokens"), r.get("output_tokens")
                if not (isinstance(it, int) and not isinstance(it, bool) and isinstance(ot, int) and not isinstance(ot, bool)):
                    it, ot = r.get("in"), r.get("out")
                tok = (it + ot) if (_dyn_num(it) is not None and _dyn_num(ot) is not None) else None
                model = str(r.get("model_used") or r.get("model") or "").strip() or None
                worker = str(r.get("worker_id") or "").strip().lower() or None
                if worker:
                    _dyn_bump(agg_w, worker, ok, ms, tok, model)
                if model:
                    _dyn_bump(agg_m, model, ok, ms, tok, None)
                tid = str(r.get("ticket_id") or "").strip()
                if tid and worker:
                    t = tickets.setdefault(tid, {})
                    t[worker] = t.get(worker, 0) + 1
    except OSError:
        return {"by_worker": {}, "by_model": {}, "tickets": {}, "n": 0}, (
            "missing" if not os.path.isfile(path) else "error")
    return ({"by_worker": _dyn_finish(agg_w), "by_model": _dyn_finish(agg_m), "tickets": tickets, "n": n},
            ("ok" if n else "empty_or_invalid"))


def _dyn_usage_ledger(path=None):
    p = path or _DYN_USAGE_PATH_OVERRIDE or os.path.join(HERMES_HOME, "logs", "llm-usage.jsonl")
    return _dyn_cached("usage", p, _dyn_usage_parse)


def _dyn_preload():
    """route() 가 축 조회와 나란히 미리 읽어 두는 동적 순환 원장 캐시(같은 스레드풀 · 실패는 조용히 무시).
    기본 후보(QUOTA_CANDIDATES) 이름으로 성과 행과 실행 원장을 데워 둔다 — 같은 이름 집합이면 뒤에서 재읽기 0."""
    try:
        names = set()
        for _cands in QUOTA_CANDIDATES.values():
            for _a in _cands:
                _acct = quota_canonical_account(_a)
                names.add(str(_a).lower())
                names.add(str(_acct).lower())
                for _w in quota_worker_aliases(_acct):
                    names.add(str(_w).lower())
        _dyn_perf_lookup(names)
        _dyn_usage_ledger()
        return True
    except Exception:  # noqa: BLE001
        return False


def _dyn_quota_map(quota):
    """quota_assign() 결과 → {계정: 한도 상태(+quota_selected 표시)}."""
    out = {}
    for _prov, r in ((quota or {}).get("providers") or {}).items():
        if not isinstance(r, dict):
            continue
        sel = str(r.get("selected") or "")
        for c in (r.get("candidates") or []):
            if isinstance(c, dict) and c.get("account"):
                cc = dict(c)
                cc["quota_selected"] = bool(sel and str(c.get("account")) == sel)
                out[str(c["account"])] = cc
    return out


def dyn_retry_strategy(ctx=None, attempt=None, last_error="", current_effort=""):
    """실패 유형·횟수에 따라 다음 대응 1개를 고른다(무토큰).
    같은 호출 무조건 반복 대신 enrich_context → raise_effort → switch_model → independent_consult 순으로 올린다.
    실패 신호가 없으면 None."""
    ctx = ctx if isinstance(ctx, dict) else {}
    try:
        n = int(ctx.get("prior_failures", ctx.get("repeat_failures",
                    ctx.get("fail_count", ctx.get("failed_attempts", 0)))) or 0)
    except (TypeError, ValueError):
        n = 0
    if attempt is not None:
        try:
            n = max(n, int(attempt))
        except (TypeError, ValueError):
            pass
    err = str(last_error or ctx.get("last_error") or ctx.get("error_type") or ctx.get("error") or "").strip()
    hist = [str(x) for x in (ctx.get("retry_history") or [])] if isinstance(ctx.get("retry_history"), (list, tuple)) else []
    if n <= 0 and not err:
        return None
    primary, why = "", ""
    for strat, rx in DYN_RETRY_RX:
        if err and rx.search(err):
            primary, why = strat, "실패 유형 일치(%s)" % strat
            break
    if not primary:
        primary = DYN_RETRY_LADDER[min(max(n, 1) - 1, len(DYN_RETRY_LADDER) - 1)]
        why = "실패 유형 미상 → 실패 횟수 %d 기준" % n
    idx = max(DYN_RETRY_LADDER.index(primary), min(max(n, 1) - 1, len(DYN_RETRY_LADDER) - 1))
    if n >= len(DYN_RETRY_LADDER):
        idx = len(DYN_RETRY_LADDER) - 1
    strategy = DYN_RETRY_LADDER[idx]
    avoid = False
    if strategy in hist:  # 이미 쓴 전략이면 한 단계 위로
        avoid = True
        strategy = next((s for s in DYN_RETRY_LADDER[idx + 1:] if s not in hist), DYN_RETRY_LADDER[-1])
    out = {"strategy": strategy, "attempt": n, "error_type": (primary if err else "unknown"), "reason": why,
           "avoid_repeat": avoid, "multi_verify": strategy == "independent_consult",
           "verifiers": 2 if strategy == "independent_consult" else 1}
    if strategy == "raise_effort":
        cur = str(current_effort or "").strip().lower()
        nxt = "high"
        if cur in DYN_EFFORT_LADDER:
            nxt = DYN_EFFORT_LADDER[min(DYN_EFFORT_LADDER.index(cur) + 1, len(DYN_EFFORT_LADDER) - 1)]
        out["effort_after"] = nxt
    return out


def dyn_loop(q, ctx=None, recs=None, collab=None, quota=None, perf=None, usage=None):
    """동적 지능 순환 1회 판정(무토큰 Python). route() 가 부르고 단독 호출도 된다.
    원장이 없거나 깨져도 예외 없이 '지금 있는 정보만'으로 판정한다(fail-open)."""
    t0 = time.perf_counter()
    ctx = ctx if isinstance(ctx, dict) else {}
    if collab is None:
        try:
            collab = decide_collab_level(q, ctx, recs)
        except Exception:  # noqa: BLE001
            collab = {"level": "L2", "label": COLLAB_LEVELS["L2"]["label"], "reason": "collab_fallback"}
    level = str((collab or {}).get("level") or "L2").upper()
    if level not in DYN_EFFORT_BY_LEVEL:
        level = "L2"
    effort_base = DYN_EFFORT_BY_LEVEL[level]
    simple = level in ("L0", "L1", "L2")
    low_risk = (simple and not ctx.get("is_high_risk_structural")
                and str(ctx.get("risk") or "").strip().lower() not in ("high", "critical", "높음", "치명", "심각")
                and not ctx.get("system_wide")
                and str(ctx.get("priority") or "").strip().lower() not in ("high", "urgent", "p0", "p1"))
    # ① 실행 방법 — L0 는 모델 없이 Python/SQL(0토큰), 나머지는 추론 강도를 붙여 LLM
    top_zero = next((h for h in (recs or []) if isinstance(h, dict) and h.get("zero_won")
                     and h.get("axis") in ("script", "core", "watch") and h.get("command")), None)
    if effort_base == "python_sql":
        execution = {"method": "python_sql", "zero_token": True, "command": (top_zero or {}).get("command"),
                     "why": "L0 — 기존 해결법·Python/SQL 직접 해결(모델 호출 0토큰)"}
    else:
        execution = {"method": "llm", "zero_token": False,
                     "command": (top_zero or {}).get("command") if (top_zero and level == "L1") else None,
                     "why": "%s — 추론 강도 %s%s" % (level, effort_base,
                                                   (" · 0원 기존 도구 매칭=%s" % top_zero.get("name")) if top_zero else "")}
    multi_verify = level == "L5" or (level == "L4" and bool(ctx.get("cross_validate") or ctx.get("needs_cross_check")))
    # 원장 셋 읽기(fail-open) — 한도 원장(수 ms) 먼저 → 후보 이름이 정해지면 성과 원장은 그 이름 행만 조회
    if not isinstance(quota, dict):
        try:
            quota = quota_assign()
        except Exception:  # noqa: BLE001
            quota = {"available": False, "ledger_error": "exception"}
    quota_state = "ok" if quota.get("available") else str(quota.get("ledger_error") or quota.get("error") or "missing")
    qmap = _dyn_quota_map(quota)
    want_perf = set()
    for _acct in qmap:
        for _w in (quota_worker_aliases(_acct) or [_acct]):
            want_perf.add(str(_w).lower())
            want_perf.add(str(_acct).lower())
    if isinstance(perf, dict):
        perf_state = "injected"
    else:
        try:
            perf, perf_state = _dyn_perf_lookup(want_perf)
        except Exception:  # noqa: BLE001
            perf, perf_state = {}, "error"
    if isinstance(usage, dict):
        usage_state = "injected"
    else:
        try:
            usage, usage_state = _dyn_usage_ledger()
        except Exception:  # noqa: BLE001
            usage, usage_state = {}, "error"
    by_worker = (usage or {}).get("by_worker") or {}
    tickets = (usage or {}).get("tickets") or {}
    ticket_key = str(ctx.get("ticket") or "").strip()
    ticket_workers = tickets.get(ticket_key) if ticket_key else None
    try:
        _qled, _ = _quota_load()
    except Exception:  # noqa: BLE001
        _qled = None
    # ② 후보 점수 — 기존 한도 원장 계정(+워커 별칭)에 성과·실행 지표를 붙여 0~100
    cands = []
    for acct, st in qmap.items():
        _ent = quota_entry_for(_qled, acct) if _qled else None
        for w in (quota_worker_aliases(acct) or [acct]):
            wl = str(w).lower()
            p = (perf or {}).get(wl) or (perf or {}).get(str(acct).lower())
            p = p if isinstance(p, dict) else None
            u = by_worker.get(wl) or by_worker.get(str(acct).lower()) or {}
            u = u if isinstance(u, dict) else {}
            used_vals = [x for x in (st.get("primary_5h_used_percent"), st.get("secondary_7d_used_percent"))
                         if isinstance(x, (int, float)) and not isinstance(x, bool)]
            used_eff = max(used_vals) if used_vals else None
            rem_vals = [x for x in (st.get("primary_5h_remaining_percent"), st.get("secondary_7d_remaining_percent"))
                        if isinstance(x, (int, float)) and not isinstance(x, bool)]
            quota_rem = min(rem_vals) if rem_vals else None
            s_success = s_speed = None
            if p and p.get("first_ok_pct") is not None:
                s_success = max(0.0, min(1.0, ((p.get("first_ok_pct") or 0.0) + (p.get("verify_pass_pct") or 0.0)) / 200.0))
            if s_success is None and isinstance(u.get("ok_rate"), (int, float)):
                s_success = max(0.0, min(1.0, float(u["ok_rate"])))
            if p and p.get("avg_min") is not None:
                s_speed = max(0.0, 1.0 - min(1.0, float(p["avg_min"]) / DYN_SPEED_REF_MIN))
            if s_speed is None and isinstance(u.get("avg_ms"), (int, float)):
                s_speed = max(0.0, 1.0 - min(1.0, float(u["avg_ms"]) / (DYN_SPEED_REF_MIN * 60000.0)))
            s_cost = 0.5 if not isinstance(u.get("tokens_avg"), (int, float)) else max(
                0.0, 1.0 - min(1.0, float(u["tokens_avg"]) / DYN_TOKEN_REF))
            s_rework = 0.5 if (not p or p.get("rework_pct") is None) else max(
                0.0, 1.0 - min(1.0, float(p["rework_pct"]) / 100.0))
            if not ticket_workers:
                s_ctx = 0.5
            else:
                s_ctx = 1.0 if (wl in ticket_workers or str(acct).lower() in ticket_workers) else 0.0
            s_quota = 0.5 if quota_rem is None else max(0.0, min(1.0, float(quota_rem) / 100.0))
            breakdown = {"success": round(s_success if s_success is not None else 0.5, 4),
                         "speed": round(s_speed if s_speed is not None else 0.5, 4),
                         "cost": round(s_cost, 4), "rework": round(s_rework, 4),
                         "context": round(s_ctx, 4), "quota": round(s_quota, 4)}
            base = 100.0 * sum(DYN_WEIGHTS[k] * breakdown[k] for k in DYN_WEIGHTS)
            low_quota = bool(used_eff is not None and used_eff >= DYN_RESERVE_USED_PCT)
            conserve = bool(low_quota and simple)      # ④ 단순 작업에서 회피(기회비용)
            preserve = bool(low_quota and not simple)  # ④ 중요 작업에 보존
            samples = int((p or {}).get("done") or 0)
            # 270102 DYN-RECORD: 성과 원장에 없는 계정(codex_auto*)도 실행 원장 표본이
            # 충분하면 탐색 대상이 아니다. 예전엔 usage_n 36건이어도 영구 exploration 이었다.
            usage_n = int(u.get("n") or 0)
            samples_effective = max(samples, usage_n)
            exploration = bool(samples_effective < DYN_MIN_SAMPLES)
            uncertain_important = bool(exploration and not simple)  # ③ 표본 부족 후보는 중요 작업에서 감점(배제는 아님)
            score = base - (DYN_CONSERVE_PENALTY if conserve else 0.0) - (DYN_UNCERTAIN_PENALTY if uncertain_important else 0.0)
            exhausted = bool(st.get("exhausted")) or (used_eff is not None and used_eff >= QUOTA_THRESHOLD_DEFAULT)
            cands.append({
                "worker": wl, "account": acct, "provider": str(st.get("provider") or ""),
                "model": u.get("top_model") or ((_ent or {}).get("model") if isinstance(_ent, dict) else None),
                "score": round(max(0.0, score), 1), "base_score": round(base, 1), "breakdown": breakdown,
                "samples": samples, "usage_n": usage_n, "samples_effective": samples_effective,
                "exploration": exploration, "uncertain_important": uncertain_important,
                "conserve": conserve, "preserve": preserve, "low_quota": low_quota,
                "exhausted": exhausted, "quota_selected": bool(st.get("quota_selected")),
                "quota_state": st.get("state"), "remaining_5h": st.get("primary_5h_remaining_percent"),
                "remaining_7d": st.get("secondary_7d_remaining_percent"),
                "resets_5h_at": st.get("primary_5h_resets_at"), "resets_7d_at": st.get("secondary_7d_resets_at"),
                "countdown_5h_sec": st.get("primary_5h_countdown_sec"), "countdown_7d_sec": st.get("secondary_7d_countdown_sec"),
                "quota_age_sec": st.get("age_sec"), "burn_rate_per_hour": st.get("burn_rate_per_hour"),
                "perf_score": (p or {}).get("perf_score"), "ok_rate": u.get("ok_rate"),
                "avg_min": (p or {}).get("avg_min"), "tokens_avg": u.get("tokens_avg"),
                "rework_pct": (p or {}).get("rework_pct"),
            })
    cands.sort(key=lambda c: (-c["score"], 0 if c["quota_selected"] else 1, c["worker"]))
    healthy = [c for c in cands if not c["exhausted"]]
    explore_pool = [c for c in healthy if c["exploration"] and not c["conserve"] and c.get("quota_state") == "measured"]  # 270102: stale/unknown 한도 계정은 탐색 배정 제외(기록은 후보에 남음)
    # ③ 표본 부족 후보는 저위험 작업에서만, 3회 중 1회(키 해시 회전) 탐색 기회
    key = ticket_key or str(q or "")
    due = bool(low_risk and explore_pool and int(hashlib.sha256(key.encode("utf-8")).hexdigest()[:8], 16)
               % DYN_EXPLORE_EVERY == 0)
    picked, via = None, None
    if due:
        picked, via = explore_pool[0], "exploration_trial"
    elif healthy:
        picked, via = healthy[0], "best_score"
    elif cands:
        picked, via = cands[0], "all_exhausted_best_effort"
    assign = None
    if picked:
        assign = {"worker": picked["worker"], "account": picked["account"], "provider": picked["provider"],
                  "model": picked["model"], "score": picked["score"], "via": via,
                  "exploration": picked["exploration"], "conserve": picked["conserve"],
                  "preserve_for_important": picked["preserve"], "breakdown": picked["breakdown"]}
    # ⑤ 실패 신호가 있으면 재시도 전략
    retry = None
    try:
        retry = dyn_retry_strategy(ctx, current_effort=effort_base)
        if retry:
            if retry.get("strategy") == "switch_model":
                alt = next((c for c in healthy if picked is None or c["worker"] != picked["worker"]), None)
                if alt:
                    retry["switch_to"] = {"worker": alt["worker"], "account": alt["account"],
                                          "model": alt["model"], "score": alt["score"]}
            elif retry.get("strategy") == "independent_consult":
                multi_verify = True
    except Exception:  # noqa: BLE001
        retry = None
    effort = effort_base
    if retry and retry.get("strategy") == "raise_effort" and retry.get("effort_after") in DYN_EFFORT_LADDER:
        if DYN_EFFORT_LADDER.index(retry["effort_after"]) > DYN_EFFORT_LADDER.index(effort):
            effort = retry["effort_after"]
    cand_keys = ("worker", "account", "provider", "model", "score", "breakdown", "samples", "usage_n",
                 "exploration", "uncertain_important", "conserve", "preserve", "exhausted", "quota_state", "remaining_5h",
                 "remaining_7d", "resets_5h_at", "resets_7d_at", "countdown_5h_sec", "countdown_7d_sec", "quota_age_sec", "burn_rate_per_hour", "samples_effective", "perf_score", "ok_rate", "avg_min", "tokens_avg", "rework_pct")
    return {
        "version": DYN_VERSION, "zero_token": True, "enabled": True,
        "difficulty": {"level": level, "label": (COLLAB_LEVELS.get(level) or {}).get("label"),
                       "reason": str((collab or {}).get("reason") or "")[:120]},
        "reasoning_effort": effort, "effort_base": effort_base,
        "multi_verify": bool(multi_verify), "verifiers": 2 if multi_verify else (1 if effort != "python_sql" else 0),
        "execution": execution, "assignment": assign,
        "candidates_total": len(cands), "candidates": [{k: c[k] for k in cand_keys} for c in cands[:5]],
        "opportunity_cost": {"threshold_used_percent": DYN_RESERVE_USED_PCT, "simple_task": simple,
                             "held_back_simple": [c["worker"] for c in cands if c["conserve"]],
                             "preserved_important": [c["worker"] for c in cands if c["preserve"]],
                             "note": "잔여 한도 낮은 계정(사용률 %d%%↑)은 단순 작업에서 회피(−%s점)·중요 작업에 보존"
                                     % (int(DYN_RESERVE_USED_PCT), DYN_CONSERVE_PENALTY)},
        "exploration": {"min_samples": DYN_MIN_SAMPLES, "under_sampled": [c["worker"] for c in cands if c["exploration"]],
                        "low_risk": low_risk, "rotation_mod": DYN_EXPLORE_EVERY, "trial_due": due,
                        "note": "성과 표본 %d건 미만 후보는 저위험 작업에서 %d회 중 1회 탐색(미지 지표는 중립 0.5, 영구 배제 없음)"
                                % (DYN_MIN_SAMPLES, DYN_EXPLORE_EVERY)},
        "retry_strategy": retry, "weights": DYN_WEIGHTS,
        "sources": {"perf": perf_state, "usage": usage_state, "quota": quota_state},
        "elapsed_ms": round((time.perf_counter() - t0) * 1000.0, 1),
    }


# ───────────────────────── 270101 COLLAB3: 사건 기반 협업 단계(L0~L5) 동적 판정 ─────────────────────────
#  기본은 단독 실행(L0~L2). 명시적 복합·고위험·반복 실패일 때만 L3~L5 로 올린다(신규 DB·스위치·LLM 호출 0).
#  L0 Python·SQL 직접 해결(기존 해결법) · L1 단일 무료 모델(단순 분류·추출·요약) · L2 단일 적합 모델(일반 분석·설계)
#  L3 전문가 국소 자문 · L4 전문가 2인 교차 검증 · L5 전문가 3~4인 회의
COLLAB_LEVELS = {
    "L0": {"label": "Python·SQL 직접 해결", "use": "기존 해결법이 존재", "experts": []},
    "L1": {"label": "단일 무료 모델", "use": "단순 분류·추출·요약", "experts": ["free_llm"]},
    "L2": {"label": "단일 적합 모델", "use": "일반 분석·설계", "experts": ["single"]},
    "L3": {"label": "전문가 국소 자문", "use": "특정 판단이 어려울 때", "experts": ["Astra"]},
    "L4": {"label": "전문가 2인 교차 검증", "use": "중요한 변경·복합 난제", "experts": ["Neon", "Astra"]},
    "L5": {"label": "전문가 3~4인 회의", "use": "시스템 전체 구조·고위험 의사결정", "experts": ["Neon", "Astra", "Sol", "Claude"]},
}
COLLAB_L0_RX = re.compile(r"파이썬|python|sql|쿼리|스크립트|정규식|일괄\s*치환|기계적|단순\s*변경", re.I)
COLLAB_L1_RX = re.compile(r"요약|분류|추출|번역|정리|포맷|목록화|태그\s*붙|맞춤법|오타")
COLLAB_L2_RX = re.compile(r"분석|설계|검토|조사|원인|개선안|계획|평가|리뷰")
COLLAB_L3_RX = re.compile(r"판정|자문|전문가|국소|최소\s*수정|근본\s*원인|영향\s*범위|어느\s*쪽|상충|모호")
COLLAB_L4_RX = re.compile(r"교차\s*검증|2인|두\s*명|복합\s*난제|중요한\s*변경|계약\s*변경|스키마\s*변경|여러\s*파일|다중\s*파일|전면\s*개편")
COLLAB_L5_RX = re.compile(r"전체\s*구조|시스템\s*전체|전수|마이그레이션|고위험|전면\s*재설계|다중\s*서비스|전사|아키텍처\s*재설계|근본\s*구조")


def decide_collab_level(q, ctx=None, recs=None):
    """질의·문맥·추천 결과로 사건 기반 협업 단계(L0~L5)를 고른다. 반환: level·label·reason·experts·escalated.
    기본은 단독 실행(L0~L2) — ctx 의 명시적 신호(복합·고위험·반복 실패·회의)나 질의의 명시 표현이 있을 때만 L3~L5 로 올린다."""
    ctx = ctx if isinstance(ctx, dict) else {}
    text = str(q or "")
    _ex = str(ctx.get("collab_level") or "").strip().upper()
    if _ex in COLLAB_LEVELS:
        return {"level": _ex, "label": COLLAB_LEVELS[_ex]["label"], "reason": "명시 지정(collab_level=%s)" % _ex,
                "experts": list(COLLAB_LEVELS[_ex]["experts"]), "escalated": _ex not in ("L0", "L1", "L2")}
    # 1) 기본 단독 단계 (L0~L2)
    lvl, base_reason = 2, "기본 단독 실행(일반 분석·설계)"
    _tt = str(ctx.get("task_type") or "").strip().lower()
    _l1 = bool(COLLAB_L1_RX.search(text) or _tt in ("classify", "extract", "summary", "translate", "format"))
    _l2 = bool(COLLAB_L2_RX.search(text) or _tt in ("analysis", "design", "review", "research"))
    if _l2:
        lvl, base_reason = 2, "일반 분석·설계 신호"
    elif _l1:
        lvl, base_reason = 1, "단순 분류·추출·요약 신호"
    if (COLLAB_L0_RX.search(text) or _tt in ("python", "sql", "script", "bulk", "mechanical", "fix")
            or ctx.get("has_reusable_recipe") or ctx.get("existing_solution")):
        lvl, base_reason = 0, "기존 해결법·Python·SQL 직접 해결"
    if recs and isinstance(recs, list) and not _l2:
        _top = recs[0] if recs else None
        if (isinstance(_top, dict) and _top.get("zero_won") and _top.get("axis") in ("script", "watch", "core")
                and float(_top.get("relevance") or 0) >= 50):
            lvl, base_reason = 0, "0원 기존 도구·코어 직접 호출 매칭(%s)" % (_top.get("name") or _top.get("id") or "")
    # 2) 상승 신호 — 있을 때만 L3~L5
    esc = []
    try:
        _rf = int(ctx.get("prior_failures", ctx.get("repeat_failures", ctx.get("fail_count", 0))) or 0)
    except Exception:  # noqa: BLE001
        _rf = 0
    if _rf >= 3:
        esc.append((5, "반복 실패 %d회" % _rf))
    elif _rf == 2:
        esc.append((4, "반복 실패 2회"))
    elif _rf == 1:
        esc.append((3, "직전 실패 1회 — 국소 자문 필요"))
    _risk = str(ctx.get("risk") or ctx.get("risk_level") or "").strip().lower()
    _syswide = (bool(ctx.get("system_wide")) or str(ctx.get("scope") or "").strip().lower() in ("system", "전체", "all")
                or bool(COLLAB_L5_RX.search(text)))
    _cx = str(ctx.get("complexity") or "").strip().lower()
    try:
        _files = ctx.get("files")
        _nfiles = len(_files) if isinstance(_files, (list, tuple, set)) else int(ctx.get("files_count") or 0)
    except Exception:  # noqa: BLE001
        _nfiles = 0
    if _risk in ("critical", "치명", "심각"):
        esc.append((5, "치명 위험(critical)"))
    if ctx.get("is_high_risk_structural") or _risk in ("high", "높음"):
        if _syswide or _cx in ("extreme", "매우복합"):
            esc.append((5, "고위험 구조 변경 + 시스템 전체 범위"))
        else:
            esc.append((4, "고위험 구조 변경"))
    if _syswide:
        esc.append((5, "시스템 전체 구조·고위험 의사결정 신호"))
    if ctx.get("meeting") or ctx.get("expert_meeting") or re.search(r"전문가\s*회의|[34]\s*인\s*회의|교차\s*토론", text):
        esc.append((5, "전문가 회의 명시"))
    if _cx in ("extreme", "매우복합", "system"):
        esc.append((5, "초고난도(complexity=%s)" % _cx))
    if ctx.get("cross_validate") or ctx.get("needs_cross_check") or COLLAB_L4_RX.search(text):
        esc.append((4, "중요한 변경·복합 난제(교차 검증)"))
    if _cx in ("complex", "복합", "high"):
        esc.append((4, "복합 난제(complexity=%s)" % _cx))
    if _nfiles >= 10:
        esc.append((5, "대상 파일 %d개(시스템 전체)" % _nfiles))
    elif _nfiles >= 4:
        esc.append((4, "대상 파일 %d개(복합 변경)" % _nfiles))
    if ctx.get("needs_consult") or COLLAB_L3_RX.search(text):
        esc.append((3, "특정 판단 어려움 — 국소 자문 신호"))
    _escalated = False
    if esc:
        _top_lvl = max(e[0] for e in esc)
        if _top_lvl > lvl:
            lvl = _top_lvl
            _escalated = True
            base_reason = " + ".join(dict.fromkeys(
                r for l, r in sorted(esc, key=lambda x: -x[0]) if l == _top_lvl))
    _key = "L%d" % lvl
    return {"level": _key, "label": COLLAB_LEVELS[_key]["label"], "reason": base_reason,
            "experts": list(COLLAB_LEVELS[_key]["experts"]), "escalated": _escalated}


# ───────────────────────── 270101 할당량 원장: 제공자별로 안전한 계정 배정 ─────────────────────────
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

    with ThreadPoolExecutor(max_workers=6) as ex:
        _dyn_pref = ex.submit(_dyn_preload)  # 270101 DYNLOOP: 축 조회와 겹쳐 원장 읽기(지연 숨김)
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
    try:
        _collab = decide_collab_level(q, ctx, recs)
    except Exception:  # noqa: BLE001 — 판정 실패해도 라우팅은 그대로(fail-open)
        _collab = {"level": "L2", "label": COLLAB_LEVELS["L2"]["label"],
                   "reason": "collab_level_fallback", "experts": ["single"]}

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

    # 270101 할당량 원장: 제공자별로 안전한 계정 배정 + 위임 경로 한도 회피(원장 없으면 fail-open)
    _quota = None
    try:
        _quota = quota_assign()
        if net_gain is not None:
            net_gain = _quota_apply_net_gain(net_gain, _quota)
    except Exception:  # noqa: BLE001 — 원장 문제로 본 라우팅을 막지 않는다
        _quota = {"available": False, "error": "exception"}

    # 270101 DYNLOOP: 성과·실행·한도 원장만 읽어(무토큰) 추론 강도·실행 방법·후보·재시도 전략을 고른다
    _dyn = None
    try:
        _dyn = dyn_loop(q, ctx=ctx, recs=recs, collab=_collab, quota=_quota)
    except Exception as e:  # noqa: BLE001 — 동적 순환 실패는 본 라우팅을 막지 않는다(fail-open)
        _dyn = {"enabled": True, "error": type(e).__name__}

    elapsed = round((time.perf_counter() - t0) * 1000.0, 1)
    _out = {
        "ok": True, "router": "router_core", "version": VERSION, "enabled": True, "bypass": False,
        "flag": FLAG, "query": q, "zero_won_first": True, "order_rule": ORDER_RULE,
        "axes_queried": 5, "recommended": recs,
        "by_axis": by_axis, "fastest_axis": fastest,
        "stats_link": stats_link, "hints": hints,
        "collab_level": _collab.get("level"), "collab_reason": _collab.get("reason"),
        "elapsed_ms": elapsed,
    }
    if axis3_meta is not None:
        _out["axis3_exec"] = axis3_meta
    if _quota is not None:
        _out["quota"] = _quota
    if _dyn is not None:
        _out["dyn_loop"] = _dyn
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
    if r.get("collab_level"):
        print(" 협업 단계: %s (%s) — %s" % (
            r.get("collab_level"), (COLLAB_LEVELS.get(r.get("collab_level")) or {}).get("label", ""),
            r.get("collab_reason") or ""))
    _dl = r.get("dyn_loop") if isinstance(r.get("dyn_loop"), dict) else None
    if _dl and _dl.get("reasoning_effort"):
        _da = _dl.get("assignment") or {}
        print(" 동적 순환: 추론 %s · 실행 %s%s" % (
            _dl.get("reasoning_effort"), (_dl.get("execution") or {}).get("method"),
            (" · 배정 %s(%s)" % (_da.get("worker"), _da.get("via")) if _da else " · 배정 후보 없음")))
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

        # 10) 270101 할당량 원장: measured/stale/unknown · 임계 회피 · 같은 풀 중복 합산 금지 · route 훅
        global _QUOTA_PATH_OVERRIDE
        _old_qpath = _QUOTA_PATH_OVERRIDE
        _old_qenv = {k: os.environ.get(k) for k in (NETGAIN_WIRE_FLAG, "PICKLE_ROUTING_V1", "ENV")}
        _qd = tempfile.mkdtemp(prefix="router_core_q_")
        try:
            _qp = os.path.join(_qd, "quota_ledger_latest.json")
            _now = time.time()
            _nowiso = _quota_iso(_now)

            def _qe(acct, prov, pool, u5, u7, mt, r5=3600, r7=86400):
                return {"account": acct, "provider": prov, "pool_id": pool, "measured_at": mt,
                        "primary_5h_used_percent": u5,
                        "primary_5h_resets_at_epoch": (int(_now + r5) if u5 is not None else None),
                        "secondary_7d_used_percent": u7,
                        "secondary_7d_resets_at_epoch": (int(_now + r7) if u7 is not None else None)}

            _qled = {"schema": QUOTA_SCHEMA, "updated_at": _nowiso, "accounts": {
                "codex_auto": _qe("codex_auto", "codex", "codex:acct1", 99.0, 10.0, _nowiso),
                "codex_auto_2": _qe("codex_auto_2", "codex", "codex:acct2", 20.0, 30.0, _nowiso),
                "codex_auto_3": _qe("codex_auto_3", "codex", "codex:acct3", None, None, None),
                "gemini_pro": _qe("gemini_pro", "gemini", "gemini:pool:same", 11.0, 73.0, _nowiso),
                "gemini_2": _qe("gemini_2", "gemini", "gemini:pool:same", 11.0, 73.0, _nowiso),
            }}
            with open(_qp, "w", encoding="utf-8") as fh:
                json.dump(_qled, fh, ensure_ascii=False)
            _QUOTA_PATH_OVERRIDE = _qp
            _qcodex = quota_pick_account("codex")
            rec("quota_pick_avoid_threshold",
                _qcodex.get("selected") == "codex_auto_2" and _qcodex.get("reason") == "best_remaining" and
                (_qcodex.get("account") or {}).get("safe") is True,
                {"selected": _qcodex.get("selected"), "reason": _qcodex.get("reason"),
                 "states": {c["account"]: c["state"] for c in _qcodex.get("candidates") or []}})
            _qgem = quota_pick_account("gemini")
            _gpools = _qgem.get("pools") or []
            rec("quota_pool_no_double_count",
                _qgem.get("selected") in ("gemini_pro", "gemini_2") and len(_gpools) == 1 and
                sorted(_gpools[0].get("members") or []) == ["gemini_2", "gemini_pro"] and
                _gpools[0].get("counted_once") is True and _gpools[0].get("shared") is True and
                "sum" not in _gpools[0] and "added_remaining_percent" not in _gpools[0],
                {"pools": [(p.get("pool_id"), p.get("members")) for p in _gpools], "selected": _qgem.get("selected")})
            # 270102-177) burn_rates 없음 → 추정(cycle_average)/미확인 명시를 숨기지 않는지
            _np_now = time.time()
            _np_base = {"account": "gemini_pro", "provider": "gemini", "pool_id": "gemini:pool:same",
                        "measured_at": _quota_iso(_np_now),
                        "primary_5h_used_percent": 11.0,
                        "primary_5h_resets_at_epoch": int(_np_now + 3600),
                        "secondary_7d_used_percent": 40.0,
                        "secondary_7d_resets_at_epoch": int(_np_now + 432000)}
            _np_w7 = _quota_window(_np_base.get("secondary_7d_used_percent"),
                                   _np_base.get("secondary_7d_resets_at_epoch"), _np_now,
                                   QUOTA_THRESHOLD_DEFAULT)
            _np_pace_noburn = _quota_weekly_pace(_np_base, _np_w7, _np_now)
            _np_pace_burn = _quota_weekly_pace(dict(_np_base, burn_rates={"1h": 1.5, "6h": 0.8}),
                                               _np_w7, _np_now)
            _np_st_unknown = quota_account_state(
                {"account": "gemini_pro", "provider": "gemini", "measured_at": _quota_iso(_np_now),
                 "primary_5h_used_percent": 11.0,
                 "primary_5h_resets_at_epoch": int(_np_now + 3600)}, now=_np_now)
            rec("quota_burnrate_missing_marked_estimated",
                _np_pace_noburn.get("burn_rate_source") == "cycle_average"
                and _np_pace_noburn.get("weekly_prediction_status") == "estimated"
                and (_np_pace_noburn.get("weekly_available_percent_per_hour") or 0) > 0
                and _np_pace_noburn.get("weekly_eta_exhaust_sec") is not None
                and _np_pace_burn.get("burn_rate_source") == "recent"
                and abs((_np_pace_burn.get("burn_rate_per_hour") or 0) - 1.5) < 1e-9
                and _np_st_unknown.get("weekly_prediction_status") == "unknown"
                and _np_st_unknown.get("weekly_available_percent_per_hour") is None,
                {"noburn_src": _np_pace_noburn.get("burn_rate_source"),
                 "noburn_status": _np_pace_noburn.get("weekly_prediction_status"),
                 "noburn_pace": _np_pace_noburn.get("weekly_available_percent_per_hour"),
                 "burn_src": _np_pace_burn.get("burn_rate_source"),
                 "burn_rate": _np_pace_burn.get("burn_rate_per_hour"),
                 "unknown_status": _np_st_unknown.get("weekly_prediction_status"),
                 "unknown_pace": _np_st_unknown.get("weekly_available_percent_per_hour")})
            _qled2 = {"schema": QUOTA_SCHEMA, "accounts": {
                "codex_auto": _qe("codex_auto", "codex", "codex:a", 97.0, 10.0, _nowiso),
                "codex_auto_2": _qe("codex_auto_2", "codex", "codex:b", None, None, None)}}
            _q2 = quota_pick_account("codex", ledger=_qled2, candidates=("codex_auto", "codex_auto_2"))
            rec("quota_unknown_fallback_not_plenty",
                _q2.get("selected") == "codex_auto_2" and _q2.get("reason") == "unknown_fallback" and
                (_q2.get("account") or {}).get("safe") is False,
                {"selected": _q2.get("selected"), "reason": _q2.get("reason"),
                 "safe": (_q2.get("account") or {}).get("safe")})
            _qled3 = {"schema": QUOTA_SCHEMA, "accounts": {
                "codex_auto": _qe("codex_auto", "codex", "codex:a", 99.0, 10.0, _nowiso),
                "codex_auto_2": _qe("codex_auto_2", "codex", "codex:b", 96.0, 10.0, _nowiso),
                "codex_auto_3": _qe("codex_auto_3", "codex", "codex:c", 97.0, 10.0, _nowiso)}}
            with open(_qp, "w", encoding="utf-8") as fh:
                json.dump(_qled3, fh, ensure_ascii=False)
            os.environ.pop("ENV", None)
            os.environ.pop("PICKLE_ROUTING_V1", None)
            os.environ[NETGAIN_WIRE_FLAG] = "1"
            _ngq = net_gain_decide("codepack", "patch parser", direct_cost=100, external_cost=10,
                                   source_sha="abc123def456", acceptance_criteria=["pass tests"],
                                   allowed_scope=["parser.py"])
            _ngq = _quota_apply_net_gain(_ngq, quota_assign(providers=("codex",)))
            rec("quota_netgain_block_all_exhausted",
                _ngq.get("route") == "pickle_direct" and _ngq.get("quota_blocked") is True and
                _ngq.get("route_original") == "codex_codepack" and
                str(_ngq.get("reason") or "").startswith("quota_exhausted"),
                {"route": _ngq.get("route"), "reason": _ngq.get("reason"), "orig": _ngq.get("route_original")})
            _old_iso = _quota_iso(_now - 7200)
            _qs = quota_account_state({"account": "x", "provider": "codex", "primary_5h_used_percent": 88.0,
                                       "primary_5h_resets_at_epoch": int(_now - 60),
                                       "measured_at": _old_iso}, now=_now)
            rec("quota_stale_and_reset_window",
                _qs.get("state") == "stale" and _qs.get("primary_5h_reset_passed") is True and
                _qs.get("primary_5h_remaining_percent") == 100.0 and _qs.get("safe") is True,
                {"state": _qs.get("state"), "reset_passed": _qs.get("primary_5h_reset_passed"),
                 "remaining_5h": _qs.get("primary_5h_remaining_percent")})
            _pa = quota_parse_agy_usage("Gemini Models\tWeekly Limit Remaining\t28%\t2027-01-05T14:12:58Z\n"
                                        "Gemini Models\tFive Hour Limit Remaining\t90%\t2027-01-01T08:19:19Z\n"
                                        "Claude and GPT models\tWeekly Limit Remaining\t100%\t\n"
                                        "Claude and GPT models\tFive Hour Limit Remaining\t100%\t\n")
            _g = (_pa.get("groups") or {}).get("gemini_models") or {}
            rec("quota_agy_usage_parse",
                _pa.get("signed_in") is True and _g.get("weekly_remaining_percent") == 28.0 and
                _g.get("five_hour_remaining_percent") == 90.0 and
                _g.get("weekly_resets_at") == "2027-01-05T14:12:58Z" and
                ((_pa.get("groups") or {}).get("claude_and_gpt_models") or {}).get("weekly_remaining_percent") == 100.0,
                {"groups": list((_pa.get("groups") or {}).keys()), "gemini": _g})
            _pb = quota_parse_agy_usage("Error: Please sign in to view account usage. Launch the CLI without arguments to sign in.\n")
            rec("quota_agy_usage_signin_unknown",
                _pb.get("signed_in") is False and not (_pb.get("groups") or {}),
                {"signed_in": _pb.get("signed_in"), "error": _pb.get("error")})
            with open(_qp, "w", encoding="utf-8") as fh:
                json.dump(_qled, fh, ensure_ascii=False)
            _rrq = route("부하 상태 점검")
            _rq = _rrq.get("quota") or {}
            rec("quota_route_hook",
                _rq.get("available") is True and
                ((_rq.get("providers") or {}).get("gemini") or {}).get("selected") in ("gemini_pro", "gemini_2") and
                ((_rq.get("providers") or {}).get("codex") or {}).get("selected") == "codex_auto_2",
                {"available": _rq.get("available"),
                 "gemini": ((_rq.get("providers") or {}).get("gemini") or {}).get("selected"),
                 "codex": ((_rq.get("providers") or {}).get("codex") or {}).get("selected")})
            _QUOTA_PATH_OVERRIDE = os.path.join(_qd, "nope.json")
            _rrq2 = route("부하 상태 점검")
            rec("quota_route_fail_open",
                isinstance(_rrq2.get("quota"), dict) and _rrq2["quota"].get("available") is False and
                bool(_rrq2.get("ok")),
                {"available": (_rrq2.get("quota") or {}).get("available"),
                 "ledger_error": (_rrq2.get("quota") or {}).get("ledger_error")})
        except Exception as e:  # noqa: BLE001
            rec("quota_exception", False, "%s: %s" % (type(e).__name__, e))
        finally:
            _QUOTA_PATH_OVERRIDE = _old_qpath
            for k, v in _old_qenv.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
            shutil.rmtree(_qd, ignore_errors=True)

        # 11) 270101 COLLAB3: 사건 기반 협업 단계(L0~L5) + 워커명↔한도 원장 별칭
        try:
            _cl0 = decide_collab_level("부하 상태 점검", {"has_reusable_recipe": True})
            _cl1 = decide_collab_level("긴 문서 요약과 분류", {"task_type": "summary"})
            _cl2 = decide_collab_level("라우터 설계 분석 검토")
            _cl3 = decide_collab_level("L2_behavior 원인 판정과 최소 수정안 자문", {"needs_consult": True})
            _cl3f = decide_collab_level("티켓 완료 오류 고치기", {"prior_failures": 1})
            _cl4 = decide_collab_level("여러 파일 계약 변경 설계", {"complexity": "complex",
                                                                 "files": ["a.py", "b.py", "c.py", "d.py"]})
            _cl4r = decide_collab_level("구조 변경 검토", {"is_high_risk_structural": True})
            _cl5 = decide_collab_level("시스템 전체 구조 재설계 검토", {"system_wide": True, "risk": "high"})
            _cl5f = decide_collab_level("완료 차단 원인", {"prior_failures": 3})
            _cld = decide_collab_level("공지 문구 확인")
            _clx = decide_collab_level("임의 질의", {"collab_level": "L4"})
            rec("collab_level_l0", _cl0.get("level") == "L0" and bool(_cl0.get("reason")), _cl0)
            rec("collab_level_l1", _cl1.get("level") == "L1" and bool(_cl1.get("reason")), _cl1)
            rec("collab_level_l2_default", _cl2.get("level") == "L2" and _cld.get("level") == "L2"
                and _cl2.get("escalated") is False and _cld.get("escalated") is False,
                {"l2": _cl2.get("level"), "default": _cld.get("level")})
            rec("collab_level_l3_consult",
                _cl3.get("level") == "L3" and _cl3f.get("level") == "L3" and bool(_cl3.get("reason")),
                {"consult": _cl3.get("level"), "prior1": _cl3f.get("level")})
            rec("collab_level_l4_crosscheck",
                _cl4.get("level") == "L4" and _cl4r.get("level") == "L4"
                and _cl4.get("experts") == ["Neon", "Astra"],
                {"complex": _cl4.get("level"), "highrisk": _cl4r.get("level"), "experts": _cl4.get("experts")})
            rec("collab_level_l5_meeting",
                _cl5.get("level") == "L5" and _cl5f.get("level") == "L5"
                and len(_cl5.get("experts") or []) == 4 and _clx.get("level") == "L4",
                {"system": _cl5.get("level"), "prior3": _cl5f.get("level"),
                 "experts": _cl5.get("experts"), "explicit": _clx.get("level")})
            _rqcl = route("시스템 전체 구조 전수 조사와 마이그레이션 설계 검토")
            rec("collab_level_route_field",
                _rqcl.get("collab_level") == "L5" and bool(_rqcl.get("collab_reason"))
                and "collab_level" in _rqcl and "collab_reason" in _rqcl,
                {"collab_level": _rqcl.get("collab_level"), "reason": str(_rqcl.get("collab_reason"))[:80]})
            _rqdefault = route("부하 상태 점검")
            rec("collab_level_route_default_low",
                _rqdefault.get("collab_level") in ("L0", "L1", "L2") and bool(_rqdefault.get("collab_reason")),
                {"collab_level": _rqdefault.get("collab_level"), "reason": _rqdefault.get("collab_reason")})
            _na = time.time()
            _naiso = _quota_iso(_na)
            _led_a = {"schema": QUOTA_SCHEMA, "accounts": {
                "gemini_pro": {"account": "gemini_pro", "provider": "gemini", "pool_id": "gemini:pool:same",
                               "measured_at": _naiso, "primary_5h_used_percent": 11.0,
                               "primary_5h_resets_at_epoch": int(_na + 3600),
                               "secondary_7d_used_percent": 73.0, "secondary_7d_resets_at_epoch": int(_na + 86400)},
                "gemini_2": {"account": "gemini_2", "provider": "gemini", "pool_id": "gemini:pool:same",
                             "measured_at": _naiso, "primary_5h_used_percent": 11.0,
                             "primary_5h_resets_at_epoch": int(_na + 3600),
                             "secondary_7d_used_percent": 73.0, "secondary_7d_resets_at_epoch": int(_na + 86400)}}}
            _ent_a = quota_entry_for(_led_a, "gemini_auto")
            _ent_a2 = quota_entry_for(_led_a, "gemini_auto_2")
            rec("quota_alias_entry_lookup",
                isinstance(_ent_a, dict) and _ent_a.get("account") == "gemini_pro"
                and isinstance(_ent_a2, dict) and _ent_a2.get("account") == "gemini_2",
                {"gemini_auto": (_ent_a or {}).get("account"), "gemini_auto_2": (_ent_a2 or {}).get("account")})
            _st_a = quota_account_state({"account": "gemini_auto", "provider": "gemini", "measured_at": _naiso,
                                         "primary_5h_used_percent": 99.0,
                                         "primary_5h_resets_at_epoch": int(_na + 3600)})
            rec("quota_alias_state_exhausted",
                _st_a.get("account") == "gemini_pro" and _st_a.get("account_alias_of") == "gemini_auto"
                and _st_a.get("exhausted") is True and "gemini_auto" in (_st_a.get("worker_aliases") or []),
                {"account": _st_a.get("account"), "alias_of": _st_a.get("account_alias_of"),
                 "exhausted": _st_a.get("exhausted"), "aliases": _st_a.get("worker_aliases")})
            _pa_a = quota_pick_account("gemini", candidates=("gemini_auto", "gemini_auto_2"),
                                       ledger=_led_a, now=_na)
            _pa_names = [c.get("account") for c in (_pa_a.get("candidates") or [])]
            rec("quota_alias_pick_canonical",
                _pa_a.get("selected") in ("gemini_pro", "gemini_2")
                and sorted(_pa_names) == ["gemini_2", "gemini_pro"]
                and [p.get("pool_id") for p in (_pa_a.get("pools") or [])] == ["gemini:pool:same"],
                {"selected": _pa_a.get("selected"), "candidates": _pa_names,
                 "pools": [p.get("pool_id") for p in (_pa_a.get("pools") or [])]})
        except Exception as e:  # noqa: BLE001
            rec("collab3_exception", False, "%s: %s" % (type(e).__name__, e))
        # 12) 270101 DYNLOOP: 동적 지능 순환 — 성과·실행·한도 원장만 읽어(무토큰) route() 배정이 달라진다
        global _DYN_PERF_PATH_OVERRIDE, _DYN_USAGE_PATH_OVERRIDE
        _dd = tempfile.mkdtemp(prefix="router_core_dyn_")
        _old_dyn = (_DYN_PERF_PATH_OVERRIDE, _DYN_USAGE_PATH_OVERRIDE, _QUOTA_PATH_OVERRIDE)
        try:
            _now_d = time.time()
            _now_diso = _quota_iso(_now_d)

            def _dyn_write(name, obj, jsonl=False):
                pth = os.path.join(_dd, name)
                with open(pth, "w", encoding="utf-8") as fh:
                    if jsonl:
                        for row in obj:
                            fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                    else:
                        json.dump(obj, fh, ensure_ascii=False)
                return pth

            def _dyn_ledger(used):
                accts = {}
                for acc, (u5, u7) in used.items():
                    accts[acc] = {"account": acc, "provider": "codex", "measured_at": _now_diso,
                                  "primary_5h_used_percent": u5, "primary_5h_resets_at_epoch": int(_now_d + 3600),
                                  "secondary_7d_used_percent": u7, "secondary_7d_resets_at_epoch": int(_now_d + 86400),
                                  "pool_id": "codex:pool:" + acc}
                for acc in ("gemini_pro", "gemini_2"):  # 기본 후보 2개는 소진 상태 — codex 후보끼리 겨루게
                    accts[acc] = {"account": acc, "provider": "gemini", "measured_at": _now_diso,
                                  "primary_5h_used_percent": 99.0, "primary_5h_resets_at_epoch": int(_now_d + 3600),
                                  "secondary_7d_used_percent": 99.0, "secondary_7d_resets_at_epoch": int(_now_d + 86400),
                                  "pool_id": "gemini:pool:" + acc}
                return {"schema": QUOTA_SCHEMA, "updated_at": _now_diso, "accounts": accts}

            _dyn_perf_def = {"workers": [
                {"who": "codex_auto", "done": 40, "first_ok_pct": 90.0, "verify_pass_pct": 95.0, "rework_pct": 10.0, "avg_min": 5.0},
                {"who": "codex_auto_2", "done": 40, "first_ok_pct": 50.0, "verify_pass_pct": 50.0, "rework_pct": 60.0, "avg_min": 30.0},
            ]}
            _dyn_usage_def = [
                {"ts": _now_diso, "worker_id": "codex_auto", "model": "m-test-a", "ok": True, "ms": 4000, "input_tokens": 200, "output_tokens": 100, "ticket_id": "T-OLD"},
                {"ts": _now_diso, "worker_id": "codex_auto", "model": "m-test-a", "ok": True, "ms": 6000, "input_tokens": 200, "output_tokens": 100, "ticket_id": "T-OLD"},
                {"ts": _now_diso, "worker_id": "codex_auto_2", "model": "m-test-b", "ok": True, "ms": 3000, "input_tokens": 150, "output_tokens": 150, "ticket_id": "T-CTX"},
                {"ts": _now_diso, "worker_id": "codex_auto_2", "model": "m-test-b", "ok": False, "ms": 9000, "error": "boom", "ticket_id": "T-CTX"},
                {"ts": _now_diso, "worker_id": "codex_auto_2", "model": "m-test-b", "ok": True, "ms": 3000, "input_tokens": 150, "output_tokens": 150, "ticket_id": "T-CTX"},
            ]
            _pf = _dyn_write("perf.json", _dyn_perf_def)
            _uf = _dyn_write("usage.jsonl", _dyn_usage_def, jsonl=True)
            _q1 = _dyn_write("q1.json", _dyn_ledger({"codex_auto": (10.0, 10.0), "codex_auto_2": (20.0, 20.0),
                                                     "codex_auto_3": (0.0, 0.0)}))
            _q2 = _dyn_write("q2.json", _dyn_ledger({"codex_auto": (90.0, 90.0), "codex_auto_2": (10.0, 10.0),
                                                     "codex_auto_3": (99.0, 99.0)}))
            _pf_swap = _dyn_write("perf_swap.json", {"workers": [
                {"who": "codex_auto", "done": 40, "first_ok_pct": 50.0, "verify_pass_pct": 50.0, "rework_pct": 60.0, "avg_min": 30.0},
                {"who": "codex_auto_2", "done": 40, "first_ok_pct": 90.0, "verify_pass_pct": 95.0, "rework_pct": 10.0, "avg_min": 5.0},
            ]})
            _DYN_PERF_PATH_OVERRIDE, _DYN_USAGE_PATH_OVERRIDE, _QUOTA_PATH_OVERRIDE = _pf, _uf, _q1
            _due_key = next("T-%d" % i for i in range(500)
                            if int(hashlib.sha256(("T-%d" % i).encode("utf-8")).hexdigest()[:8], 16) % DYN_EXPLORE_EVERY == 0)
            _nodue_key = next("T-%d" % i for i in range(500)
                              if int(hashlib.sha256(("T-%d" % i).encode("utf-8")).hexdigest()[:8], 16) % DYN_EXPLORE_EVERY != 0)

            # ① 단순 반복 = 무토큰 python_sql · 낮은 난이도 = low
            _r0 = route("파이썬으로 반복 로그 일괄 치환 스크립트", ctx={"ticket": _nodue_key})
            _d0 = _r0.get("dyn_loop") or {}
            _r1 = route("긴 문서 요약 정리", ctx={"ticket": _nodue_key})
            _d1 = _r1.get("dyn_loop") or {}
            rec("dyn_effort_simple",
                _d0.get("reasoning_effort") == "python_sql" and (_d0.get("execution") or {}).get("method") == "python_sql"
                and (_d0.get("execution") or {}).get("zero_token") is True
                and _d1.get("reasoning_effort") == "low" and (_d1.get("execution") or {}).get("method") == "llm",
                {"L0_effort": _d0.get("reasoning_effort"), "L0_method": (_d0.get("execution") or {}).get("method"),
                 "L1_effort": _d1.get("reasoning_effort"), "L1_method": (_d1.get("execution") or {}).get("method"),
                 "L1_pick": (_d1.get("assignment") or {}).get("worker")})

            # ② 고난도/구조 변경 = high · 미해결 난제 = xhigh + 복수 독립 검증
            _r4 = route("여러 파일 계약 변경 설계 검토", ctx={"ticket": _nodue_key})
            _d4 = _r4.get("dyn_loop") or {}
            _r5 = route("시스템 전체 구조 전수 조사와 마이그레이션 설계 검토", ctx={"ticket": _nodue_key})
            _d5 = _r5.get("dyn_loop") or {}
            rec("dyn_effort_hard",
                _d4.get("reasoning_effort") == "high" and _d5.get("reasoning_effort") == "xhigh"
                and _d5.get("multi_verify") is True and int(_d5.get("verifiers") or 0) >= 2,
                {"L4_effort": _d4.get("reasoning_effort"), "L5_effort": _d5.get("reasoning_effort"),
                 "L5_multi": _d5.get("multi_verify"), "L5_verifiers": _d5.get("verifiers")})

            # ③ 신규/표본 부족 모델·계정 = 저위험 작업에서만 제한적 탐색(회전), 영구 배제 없음
            _r3a = route("긴 문서 요약 정리", ctx={"ticket": _due_key})
            _dl3a = _r3a.get("dyn_loop") or {}
            _a3 = _dl3a.get("assignment") or {}
            _r3b = route("긴 문서 요약 정리", ctx={"ticket": _nodue_key})
            _b3 = (_r3b.get("dyn_loop") or {}).get("assignment") or {}
            _r3c = route("시스템 전체 구조 전수 조사와 마이그레이션 설계 검토", ctx={"ticket": _due_key})
            _dl3c = _r3c.get("dyn_loop") or {}
            _c3 = _dl3c.get("assignment") or {}
            rec("dyn_exploration_lowrisk",
                _a3.get("worker") == "codex_auto_3" and _a3.get("via") == "exploration_trial"
                and _b3.get("worker") == "codex_auto" and _c3.get("worker") == "codex_auto"
                and (_dl3c.get("exploration") or {}).get("trial_due") is False
                and "codex_auto_3" in [c.get("worker") for c in (_dl3c.get("candidates") or [])],
                {"due_pick": _a3.get("worker"), "via": _a3.get("via"), "nodue_pick": _b3.get("worker"),
                 "high_risk_pick": _c3.get("worker"),
                 "under_sampled": (_dl3a.get("exploration") or {}).get("under_sampled")})

            # ④ 한도 기회비용 — 고사용률 계정은 단순 작업에서 회피, 중요 작업에 보존
            _DYN_PERF_PATH_OVERRIDE, _DYN_USAGE_PATH_OVERRIDE, _QUOTA_PATH_OVERRIDE = _pf, _uf, _q2
            _r4a = route("긴 문서 요약 정리", ctx={"ticket": _nodue_key})
            _dl4a = _r4a.get("dyn_loop") or {}
            _r4b = route("여러 파일 계약 변경 설계 검토", ctx={"ticket": _nodue_key})
            _dl4b = _r4b.get("dyn_loop") or {}
            rec("dyn_quota_opportunity_cost",
                (_dl4a.get("assignment") or {}).get("worker") == "codex_auto_2"
                and "codex_auto" in ((_dl4a.get("opportunity_cost") or {}).get("held_back_simple") or [])
                and (_dl4b.get("assignment") or {}).get("worker") == "codex_auto"
                and "codex_auto" in ((_dl4b.get("opportunity_cost") or {}).get("preserved_important") or []),
                {"simple_pick": (_dl4a.get("assignment") or {}).get("worker"),
                 "simple_held_back": (_dl4a.get("opportunity_cost") or {}).get("held_back_simple"),
                 "important_pick": (_dl4b.get("assignment") or {}).get("worker"),
                 "important_preserved": (_dl4b.get("opportunity_cost") or {}).get("preserved_important")})

            # ⑤ 실패 시 재시도 전략 분기 — 유형·횟수에 따라 다르게, 같은 전략 반복 금지
            _DYN_PERF_PATH_OVERRIDE, _DYN_USAGE_PATH_OVERRIDE, _QUOTA_PATH_OVERRIDE = _pf, _uf, _q1
            _q5 = "티켓 처리 흐름 분석 검토"
            _dl5a = (route(_q5, ctx={"ticket": _nodue_key, "prior_failures": 1, "last_error": "문맥 잘림 토큰 부족"}) or {}).get("dyn_loop") or {}
            _dl5b = (route(_q5, ctx={"ticket": _nodue_key, "prior_failures": 1, "last_error": "assertion 테스트 실패"}) or {}).get("dyn_loop") or {}
            _dl5c = (route(_q5, ctx={"ticket": _nodue_key, "prior_failures": 2, "last_error": "rate limit 429 한도"}) or {}).get("dyn_loop") or {}
            _dl5d = (route(_q5, ctx={"ticket": _nodue_key, "prior_failures": 4}) or {}).get("dyn_loop") or {}
            _st_a = _dl5a.get("retry_strategy") or {}
            _st_b = _dl5b.get("retry_strategy") or {}
            _st_c = _dl5c.get("retry_strategy") or {}
            _st_d = _dl5d.get("retry_strategy") or {}
            _st_e = dyn_retry_strategy({"prior_failures": 1, "last_error": "context 잘림",
                                        "retry_history": ["enrich_context"]}, current_effort="medium") or {}
            rec("dyn_retry_strategy_branches",
                _st_a.get("strategy") == "enrich_context" and _st_b.get("strategy") == "raise_effort"
                and _st_b.get("effort_after") == "high" and _dl5b.get("reasoning_effort") == "high"
                and _st_c.get("strategy") == "switch_model" and bool((_st_c.get("switch_to") or {}).get("worker"))
                and _st_d.get("strategy") == "independent_consult" and _st_d.get("multi_verify") is True
                and _dl5d.get("reasoning_effort") == "xhigh" and _dl5d.get("multi_verify") is True
                and _st_e.get("strategy") == "raise_effort" and _st_e.get("avoid_repeat") is True,
                {"context": _st_a.get("strategy"), "test_fail": _st_b.get("strategy"),
                 "effort_after": _st_b.get("effort_after"), "rate_limit": _st_c.get("strategy"),
                 "switch_to": (_st_c.get("switch_to") or {}).get("worker"), "repeat4": _st_d.get("strategy"),
                 "repeat4_effort": _dl5d.get("reasoning_effort"), "same_strategy_again": _st_e.get("strategy")})

            # ⑥ 성과·실행·한도 원장 부재 → fail-open(기존 route 그대로 + 사유 표기)
            _DYN_PERF_PATH_OVERRIDE = os.path.join(_dd, "no_perf.json")
            _DYN_USAGE_PATH_OVERRIDE = os.path.join(_dd, "no_usage.jsonl")
            _QUOTA_PATH_OVERRIDE = os.path.join(_dd, "no_quota.json")
            _rf = route("부하 상태 점검", ctx={"ticket": _nodue_key})
            _dlf = _rf.get("dyn_loop") or {}
            _sf = _dlf.get("sources") or {}
            rec("dyn_fail_open_ledgers_missing",
                bool(_rf.get("ok")) and bool(_rf.get("recommended")) and _sf.get("perf") == "missing"
                and _sf.get("usage") == "missing" and _sf.get("quota") != "ok"
                and bool(_dlf.get("reasoning_effort")) and isinstance(_dlf.get("assignment"), dict)
                and bool(_dlf.get("candidates")),
                {"ok": _rf.get("ok"), "sources": _sf, "effort": _dlf.get("reasoning_effort"),
                 "picked": (_dlf.get("assignment") or {}).get("worker"),
                 "recs": len(_rf.get("recommended") or [])})

            # ⑦ route() 배정이 '성과 원장'에 따라 실제로 달라진다(+ 문맥 연속성·토큰 비용·모델명은 원장에서)
            _DYN_PERF_PATH_OVERRIDE, _DYN_USAGE_PATH_OVERRIDE, _QUOTA_PATH_OVERRIDE = _pf, _uf, _q1
            _q7 = "티켓 처리 흐름 분석 검토"
            _rn = (route(_q7, ctx={"ticket": _nodue_key}) or {}).get("dyn_loop") or {}
            _as1 = _rn.get("assignment") or {}
            _DYN_PERF_PATH_OVERRIDE = _pf_swap
            _rs = (route(_q7, ctx={"ticket": _nodue_key}) or {}).get("dyn_loop") or {}
            _as2 = _rs.get("assignment") or {}
            rec("dyn_route_assignment_varies_by_perf",
                _as1.get("worker") == "codex_auto" and _as2.get("worker") == "codex_auto_2"
                and _as1.get("model") == "m-test-a" and _as2.get("model") == "m-test-b",
                {"perf_a_pick": _as1.get("worker"), "perf_b_pick": _as2.get("worker"),
                 "model_a": _as1.get("model"), "model_b": _as2.get("model"),
                 "score_a": _as1.get("score"), "score_b": _as2.get("score")})
            _DYN_PERF_PATH_OVERRIDE = _pf
            _rctx = (route(_q7, ctx={"ticket": "T-CTX"}) or {}).get("dyn_loop") or {}
            _cc = {c.get("worker"): c for c in (_rctx.get("candidates") or [])}
            _b1 = ((_cc.get("codex_auto") or {}).get("breakdown") or {})
            _b2 = ((_cc.get("codex_auto_2") or {}).get("breakdown") or {})
            rec("dyn_ledger_fields_context_token",
                _b2.get("context") == 1.0 and _b1.get("context") == 0.0
                and abs(float(_b1.get("cost") or 0.0) - 0.994) < 0.01
                and (_cc.get("codex_auto_2") or {}).get("ok_rate") == 0.6667
                and (_cc.get("codex_auto") or {}).get("tokens_avg") == 300.0,
                {"ctx_self": _b2.get("context"), "ctx_other": _b1.get("context"),
                 "cost_other": _b1.get("cost"), "ok_rate_2": (_cc.get("codex_auto_2") or {}).get("ok_rate"),
                 "tokens_1": (_cc.get("codex_auto") or {}).get("tokens_avg")})
            # 270102 DYN-RECORD: reset fields + usage samples exploration
            _c3rec = (_cc.get("codex_auto") or {})
            rec("dyn_record_reset_and_samples",
                "resets_5h_at" in _c3rec and "countdown_7d_sec" in _c3rec
                and _c3rec.get("samples_effective") == max(_c3rec.get("samples") or 0, _c3rec.get("usage_n") or 0)
                and (_cc.get("codex_auto_2") or {}).get("exploration") is False,
                {"usage_n_2": (_cc.get("codex_auto_2") or {}).get("usage_n")})
        except Exception as e:  # noqa: BLE001
            rec("dynloop_exception", False, "%s: %s" % (type(e).__name__, e))
        finally:
            _DYN_PERF_PATH_OVERRIDE, _DYN_USAGE_PATH_OVERRIDE, _QUOTA_PATH_OVERRIDE = _old_dyn
            _DYN_CACHE.clear()
            shutil.rmtree(_dd, ignore_errors=True)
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
        for _opt, _key in (("--collab-level", "collab_level"), ("--risk", "risk"),
                           ("--prior-failures", "prior_failures"), ("--complexity", "complexity")):
            _v, rest = _pop_opt(rest, _opt)
            if _v is not None:
                _ctx[_key] = _v
        for _flag, _key in (("--system-wide", "system_wide"), ("--meeting", "meeting"),
                            ("--cross-validate", "cross_validate"), ("--needs-consult", "needs_consult")):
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
        try:
            r = _quota_apply_net_gain(r)
        except Exception:  # noqa: BLE001
            pass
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

    if cmd == "--quota":
        _prov, rest = _pop_opt(rest, "--provider")
        _thr, rest = _pop_opt(rest, "--threshold")
        _stale, rest = _pop_opt(rest, "--if-stale")
        _refresh = "--refresh" in rest
        _quiet = "--quiet" in rest
        rest = [a for a in rest if a not in ("--refresh", "--quiet")]
        try:
            _thr_f = float(_thr) if _thr is not None else QUOTA_THRESHOLD_DEFAULT
        except (TypeError, ValueError):
            _thr_f = QUOTA_THRESHOLD_DEFAULT
        _ref = None
        if _refresh or _stale is not None:
            _stale_f = None
            if _stale is not None:
                try:
                    _stale_f = float(_stale)
                except (TypeError, ValueError):
                    _stale_f = None
            _ref = quota_refresh_agy(homes=QUOTA_AGY_HOMES, stale_sec=_stale_f)
        _provs = (_prov,) if _prov else ("codex", "gemini")
        _q = quota_assign(providers=_provs, threshold=_thr_f)
        if as_json:
            print(json.dumps({"quota": _q, "refresh": _ref, "schema_doc": _quota_schema_doc()}, ensure_ascii=False))
            return 0
        if _quiet:
            return 0
        print("[router_core] 할당량 원장: %s · %s" % (
            "있음" if _q.get("available") else "없음(%s)" % _q.get("ledger_error"), _q.get("ledger_path")))
        if _ref is not None:
            if _ref.get("skipped"):
                print("  agy 갱신 건너뜀(%s · age=%ss)" % (_ref.get("skipped"), _ref.get("age_sec")))
            elif _ref.get("ok"):
                print("  agy 갱신: %s (실패 %s)" % (", ".join(_ref.get("accounts") or []), _ref.get("errors") or "없음"))
            else:
                print("  agy 갱신 실패: %s" % _ref.get("reason"))
        for _p, _r in (_q.get("providers") or {}).items():
            _a = _r.get("account") or {}
            print("  - %s → %s (%s · %s · 5h 잔여=%s%% · 7d 잔여=%s%% · 리셋 5h=%s 7d=%s)" % (
                _p, _r.get("selected"), _r.get("reason"), _a.get("state"),
                _a.get("primary_5h_remaining_percent"), _a.get("secondary_7d_remaining_percent"),
                _a.get("primary_5h_resets_at"), _a.get("secondary_7d_resets_at")))
            for _pl in _r.get("pools") or []:
                _pace = _pl["weekly_available_percent_per_hour"]
                _status = "추정" if _pl["weekly_prediction_status"] == "estimated" else "미확인"
                print("    풀 %s · 주간 시간당 가용량 %s · 소진 예측 %s" % (
                    _pl["pool_id"], "미확인" if _pace is None else "%g%%p/h" % _pace, _status))
                if _pl.get("shared"):
                    print("    같은 풀(합산 안 함): %s · 대표 %s" % (", ".join(_pl.get("members") or []), _pl.get("representative")))
            for _c in _r.get("candidates") or []:
                print("      · %-14s %-8s 사용 5h=%s%% 7d=%s%% 이유=%s" % (
                    _c.get("account"), _c.get("state"), _c.get("primary_5h_used_percent"),
                    _c.get("secondary_7d_used_percent"), _c.get("state_reason")))
        return 0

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

    if cmd == "--vq":
        print(json.dumps(vq_report(), ensure_ascii=False))
        return 0
    if cmd == "--vq-selftest":
        r = vq_selftest()
        print(json.dumps(r, ensure_ascii=False))
        return 0 if r["ok"] else 4

    print("ERROR: 알 수 없는 명령 %r (--route | --exec | --net-gain | --axes | --selftest)" % cmd, file=sys.stderr)
    return 2



# ── 270102-102 단일 작업시장 · 모델별 가상 대기열 (VIRTUAL_QUEUE_V1=0 롤백) ──
# 5개 속성(owner · model · effort · account · scope)을 섞지 않고 따로 읽는다.
# 새 DB·물리 대기열 없이 queue.db 티켓 메타 + quota_ledger 로 그때그때 계산한다.
VQ_MODES = ("STRICT", "PREFER", "AUTO")
VQ_RETRY_CAP = 3


def vq_enabled():
    return os.environ.get("VIRTUAL_QUEUE_V1", "1").strip() != "0"


def vq_provider_of(model):
    m = str(model or "").lower()
    if "gemini" in m:
        return "gemini"
    if any(k in m for k in ("gpt", "codex", "o3", "o4", "openai")):
        return "codex"
    return None


def vq_attrs(meta):
    """티켓 메타에서 5개 속성을 따로 읽는다. owner=any 는 '누가 잡아도 된다'일 뿐
    모델 예약(model_mode STRICT/PREFER + model_requested)을 해제하지 않는다."""
    m = meta or {}
    owner = str(m.get("owner") or "").strip()
    if owner.lower() in ("any", "미정", "none", "null"):
        owner = ""
    model = str(m.get("model_requested") or m.get("model") or "").strip()
    effort = str(m.get("reasoning_effort_requested") or m.get("reasoning_effort") or "").strip()
    account = str(m.get("account") or m.get("model_account") or "").strip()
    scope = str(m.get("scope") or "").strip()
    mode = str(m.get("model_mode") or "auto").strip().upper()
    if mode not in VQ_MODES:
        mode = "AUTO"
    return {"owner": owner, "model": model, "effort": effort, "account": account,
            "scope": scope, "mode": mode}


def vq_model_state(attrs, ledger=None, now=None):
    """예약 모델/계정의 지금 잔여 상태. 한도가 돌아오면 다음 계산에서 바로 다시 통과한다."""
    acc = str(attrs.get("account") or "").strip()
    prov = vq_provider_of(attrs.get("model"))
    if not prov and acc:
        prov = "gemini" if acc.startswith("gemini") else ("codex" if acc.startswith("codex") else None)
    if not prov:
        return {"known": False, "available": True, "provider": None, "reason": "provider_unknown"}
    cands = [acc] if acc else None
    r = quota_pick_account(prov, candidates=cands, ledger=ledger, now=now)
    sel = r.get("selected")
    st = r.get("account") or {}
    ok = bool(sel) and not st.get("exhausted")
    return {"known": True, "provider": prov, "available": ok, "selected": sel,
            "exhausted": bool(st.get("exhausted")), "reason": r.get("reason"),
            "resets_at": st.get("primary_5h_resets_at") or st.get("secondary_7d_resets_at")}


def vq_best_provider(ledger=None, now=None, exclude=None):
    best = None
    for prov in sorted(QUOTA_CANDIDATES.keys()):
        if prov == exclude:
            continue
        r = quota_pick_account(prov, ledger=ledger, now=now)
        st = r.get("account") or {}
        if r.get("selected") and not st.get("exhausted"):
            score = st.get("score")
            cand = (score if isinstance(score, (int, float)) else 0.0, prov, r.get("selected"))
            if best is None or cand[0] > best[0]:
                best = cand
    if not best:
        return None
    return {"provider": best[1], "account": best[2]}


def vq_admit(meta, worker=None, ledger=None, now=None):
    """배정 직전 한 줄 판정. allow=False 면 지금은 잡지 않고 대기열에 그대로 둔다(보존)."""
    if not vq_enabled():
        return {"allow": True, "reason": "vq_off", "mode": "OFF"}
    a = vq_attrs(meta)
    try:
        rc = int((meta or {}).get("pingpong_strikes") or 0)
    except Exception:
        rc = 0
    if rc >= VQ_RETRY_CAP:
        return {"allow": False, "reason": "vq_retry_cap", "attrs": a, "pingpong_strikes": rc}
    if not a["model"] and not a["account"]:
        return {"allow": True, "reason": "vq_unreserved", "attrs": a}
    st = vq_model_state(a, ledger=ledger, now=now)
    if a["mode"] == "STRICT":
        if st.get("available"):
            return {"allow": True, "reason": "vq_strict_ok", "attrs": a, "model_state": st}
        return {"allow": False, "reason": "vq_strict_quota_parked", "attrs": a, "model_state": st}
    if a["mode"] == "PREFER":
        if st.get("available"):
            return {"allow": True, "reason": "vq_prefer_reserved", "attrs": a, "model_state": st}
        alt = vq_best_provider(ledger=ledger, now=now, exclude=st.get("provider"))
        return {"allow": True, "reason": "vq_prefer_fallback", "attrs": a, "model_state": st, "fallback": alt}
    return {"allow": True, "reason": "vq_auto", "attrs": a, "model_state": st}


def vq_report(root=None, ledger=None, now=None):
    """대기 폴더를 모델별 가상 대기열로 묶어 지금 잡을 수 있는지 센다(읽기 전용)."""
    import glob as _g, pathlib as _pl
    root = root or os.path.expanduser("~/.hermes/local_queue/백로그_큐")
    out = {"enabled": vq_enabled(), "checked": 0, "queues": {}, "parked": []}
    for f in sorted(_g.glob(os.path.join(root, "대기", "*.md"))):
        meta = {}
        try:
            head = _pl.Path(f).read_text(encoding="utf-8", errors="replace").split("\n---\n", 1)[0]
            for line in head.splitlines():
                if ":" in line and not line.startswith("#"):
                    k, _, v = line.partition(":")
                    meta[k.strip()] = v.strip().strip('"')
        except Exception:
            continue
        a = vq_attrs(meta)
        key = a["model"] or "(무예약)"
        d = vq_admit(meta, ledger=ledger, now=now)
        q = out["queues"].setdefault(key, {"model": a["model"], "mode": a["mode"], "waiting": 0, "admissible": 0})
        q["waiting"] += 1
        if d.get("allow"):
            q["admissible"] += 1
        else:
            out["parked"].append({"id": meta.get("id"), "reason": d.get("reason")})
        out["checked"] += 1
    return out


def vq_selftest():
    import copy as _copy
    led, err = _quota_load()
    tests = []

    def T(name, ok, detail=""):
        tests.append({"test": name, "ok": bool(ok), "detail": detail})

    now = time.time()
    # 1) owner=any 가 모델 예약을 풀지 않는다
    a = vq_attrs({"owner": "any", "model_requested": "gemini-4-hydrogen-low", "model_mode": "STRICT"})
    T("owner_any_keeps_reservation", a["owner"] == "" and a["mode"] == "STRICT" and a["model"] != "", a)
    # 2) 5개 속성 분리
    a2 = vq_attrs({"owner": "keyring", "model_requested": "gemini-4-x", "reasoning_effort_requested": "python_sql",
                   "account": "gemini_2", "scope": "jiwoo_private", "model_mode": "prefer"})
    T("five_attrs_split", (a2["owner"], a2["model"], a2["effort"], a2["account"], a2["scope"], a2["mode"])
      == ("keyring", "gemini-4-x", "python_sql", "gemini_2", "jiwoo_private", "PREFER"), a2)
    # 3) 한도 소진 STRICT → 보존(park), 회복되면 재개
    if isinstance(led, dict) and led.get("accounts"):
        hot = _copy.deepcopy(led)
        for k, v in hot.get("accounts", {}).items():
            v["primary_5h_used_percent"] = 99.0
            v["secondary_7d_used_percent"] = 99.0
            v["measured_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now))
        m = {"owner": "any", "model_requested": "gemini-4-hydrogen-low", "model_mode": "STRICT", "pingpong_strikes": 0}
        d_hot = vq_admit(m, ledger=hot, now=now)
        d_ok = vq_admit(m, ledger=led, now=now)
        T("strict_parked_when_exhausted", d_hot.get("allow") is False and d_hot.get("reason") == "vq_strict_quota_parked", d_hot.get("reason"))
        T("strict_resumes_after_recovery", d_ok.get("allow") is True, d_ok.get("reason"))
        m2 = dict(m, model_mode="PREFER")
        d_pref = vq_admit(m2, ledger=hot, now=now)
        T("prefer_falls_back", d_pref.get("allow") is True and d_pref.get("reason") == "vq_prefer_fallback", d_pref.get("reason"))
        m3 = dict(m, model_mode="AUTO")
        T("auto_always_allows", vq_admit(m3, ledger=hot, now=now).get("allow") is True)
    # 4) 무한 재시도 방지
    d_cap = vq_admit({"owner": "any", "model_requested": "gemini-4-hydrogen-low", "model_mode": "STRICT", "pingpong_strikes": 3}, ledger=led, now=now)
    T("retry_cap_blocks", d_cap.get("allow") is False and d_cap.get("reason") == "vq_retry_cap", d_cap.get("reason"))
    # 5) 롤백 스위치
    os.environ["VIRTUAL_QUEUE_V1"] = "0"
    T("rollback_switch_off", vq_admit({"model_requested": "gemini-4-x", "model_mode": "STRICT", "pingpong_strikes": 9}).get("reason") == "vq_off")
    os.environ.pop("VIRTUAL_QUEUE_V1", None)
    # 6) 예약 없는 티켓은 그대로 통과
    T("unreserved_passes", vq_admit({"owner": "keyring"}).get("reason") == "vq_unreserved")
    passed = sum(1 for t in tests if t["ok"])
    return {"ok": passed == len(tests), "passed": passed, "total": len(tests), "tests": tests}


if __name__ == "__main__":
    sys.exit(main())
