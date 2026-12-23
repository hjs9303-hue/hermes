#!/usr/bin/env python3
"""공부앱 시험 전용 컨텍스트 격리 가드 — 티켓 261221-STUDY-ISO1.

부산교통공사 운전직 시험 준비(기계일반 계열) 콘텐츠만 통과시키고,
투자·뉴스·음악·교번·N100 시스템 잡음이 섞이지 않게 거른다.

설계 정본: ~/.hermes/shared/gemini_designs/2026-12-21_토큰최적화_부하제어_공부앱격리.md 3장
Neon Phase 0 보정: 일반 명사 부분문자열 차단 금지(정상 기출 삭제 사고 방지).
  → '시스템'·'교번'·'뉴스' 같은 낱말이 본문에 들어 있다고 지우지 않는다.
  → 선언된 domain / topic / tags 필드만 검사한다.

플래그: STUDY_STRICT_ISOLATION=0 이면 즉시 통과(긴급 디버깅용).
LLM 호출 0건 · 외부 의존 0건 · 표준 라이브러리만 사용.
"""
from __future__ import annotations

import json
import os
from typing import Any, Dict, Iterable, List

STUDY_STRICT_ISOLATION = os.getenv("STUDY_STRICT_ISOLATION", "1") == "1"

# 이 도메인 표식이 붙은 항목만 정상 콘텐츠로 본다.
ALLOWED_DOMAIN = "busan_metro_driver_exam"

# 시험 비대상 주제 — topic/tags 같은 '선언 필드'에서만 본다. 본문 부분문자열 금지.
EXCLUDED_TOPICS = ("전기기초", "vvvf", "심화 고장", "내부 운영")

# 타 앱 영역 표식 — domain 이 이 값이면 공부방에 넣지 않는다.
FOREIGN_DOMAINS = ("invest", "news", "music", "shift", "system", "aptech")

# 데이터 빌드 단계에서 원천 제외할 더미 접두어.
DUMMY_ID_PREFIXES = ("qa-", "test-", "dummy-")

_DECLARED_FIELDS = ("topic", "topics", "tags", "tag", "category", "categories")


def _norm(value: Any) -> str:
    return str(value or "").strip().lower()


def _declared_topics(item: Dict[str, Any]) -> List[str]:
    """topic/tags 처럼 '선언된' 주제 필드만 모은다. 본문(q/body)은 보지 않는다."""
    out: List[str] = []
    for field in _DECLARED_FIELDS:
        if field not in item:
            continue
        raw = item.get(field)
        if isinstance(raw, (list, tuple, set)):
            out.extend(_norm(v) for v in raw)
        elif isinstance(raw, dict):
            out.extend(_norm(k) for k, v in raw.items() if v)
        else:
            out.append(_norm(raw))
    return [t for t in out if t]


def is_dummy_id(item: Dict[str, Any]) -> bool:
    qid = _norm(item.get("id"))
    return any(qid.startswith(p) for p in DUMMY_ID_PREFIXES)


def is_foreign_domain(item: Dict[str, Any]) -> bool:
    domain = _norm(item.get("domain"))
    if not domain:
        return False  # domain 미선언은 정상(현행 문항은 domain 필드가 없다)
    if domain in FOREIGN_DOMAINS:
        return True
    return domain != ALLOWED_DOMAIN


def is_excluded_topic(item: Dict[str, Any]) -> bool:
    topics = _declared_topics(item)
    if not topics:
        return False
    for t in topics:
        for bad in EXCLUDED_TOPICS:
            if bad in t:
                return True
    return False


def reject_reason(item: Any) -> str:
    """넣지 않는 이유. 통과면 빈 문자열."""
    if not isinstance(item, dict):
        return "invalid_type"
    if is_dummy_id(item):
        return "dummy_id"
    if is_foreign_domain(item):
        return "foreign_domain"
    if is_excluded_topic(item):
        return "excluded_topic"
    return ""


def filter_study_items(items: Iterable[Any]) -> List[Dict[str, Any]]:
    """공부방에 노출할 문항만 남긴다. STUDY_STRICT_ISOLATION=0 이면 그대로 통과."""
    seq = list(items or [])
    if not STUDY_STRICT_ISOLATION:
        return [it for it in seq if isinstance(it, dict)]
    return [it for it in seq if isinstance(it, dict) and not reject_reason(it)]


def audit_study_items(items: Iterable[Any]) -> Dict[str, Any]:
    """0원 검수용 요약 — 총 건수와 사유별 제외 건수."""
    seq = list(items or [])
    kept = filter_study_items(seq)
    dropped: Dict[str, int] = {}
    for it in seq:
        reason = reject_reason(it) if isinstance(it, dict) else "invalid_type"
        if reason:
            dropped[reason] = dropped.get(reason, 0) + 1
    return {
        "enabled": STUDY_STRICT_ISOLATION,
        "allowed_domain": ALLOWED_DOMAIN,
        "total": len(seq),
        "kept": len(kept),
        "dropped": sum(dropped.values()),
        "dropped_by_reason": dropped,
    }


def _selftest() -> int:
    ok = True

    def check(name: str, cond: bool) -> None:
        nonlocal ok
        if not cond:
            ok = False
            print("FAIL", name)
        else:
            print("ok  ", name)

    good = {"id": "major-v1-u1-q1", "subject": "기계재료", "q": "다음 중 기계적 성질에 해당하는 것은?",
            "choices": ["① 비중", "② 열팽창계수", "③ 인성", "④ 절삭성"], "answer": "③"}
    # 일반 명사가 본문에 있어도 살아남아야 한다(정상 기출 삭제 방지)
    noisy_good = dict(good, id="major-v1-u1-q2",
                      q="교번 근무 중 시스템 점검 공지와 뉴스가 화면에 떠도, 기계설계 도면 치수는?")
    foreign = dict(good, id="invest-1", domain="invest")
    vvvf = dict(good, id="major-x-1", topic="VVVF 심화 고장")
    jeongi = dict(good, id="major-x-2", tags=["전기기초", "직류기"])
    dummy = dict(good, id="qa-0001")
    dom_ok = dict(good, id="major-y-1", domain=ALLOWED_DOMAIN)

    check("정상 문항 통과", reject_reason(good) == "")
    check("본문 일반명사(교번/시스템/뉴스) 통과", reject_reason(noisy_good) == "")
    check("타 도메인(invest) 제외", reject_reason(foreign) == "foreign_domain")
    check("VVVF 심화 고장 제외", reject_reason(vvvf) == "excluded_topic")
    check("전기기초 태그 제외", reject_reason(jeongi) == "excluded_topic")
    check("qa- 더미 제외", reject_reason(dummy) == "dummy_id")
    check("허용 도메인 통과", reject_reason(dom_ok) == "")

    kept = filter_study_items([good, noisy_good, foreign, vvvf, jeongi, dummy, dom_ok])
    check("묶음 필터 결과 3건", len(kept) == 3)
    audit = audit_study_items([good, noisy_good, foreign, vvvf, jeongi, dummy, dom_ok])
    check("감사 요약 dropped=4", audit["dropped"] == 4)

    # 실제 문항 은행이 있으면 회귀 검사: domain/topic 미선언 문항은 하나도 지우지 않는다
    bank = os.getenv("STUDY_BANK_JSON", "")
    if bank and os.path.exists(bank):
        with open(bank, encoding="utf-8") as fh:
            data = json.load(fh)
        items = data.get("items") if isinstance(data, dict) else data
        res = audit_study_items(items)
        print("bank:", json.dumps(res, ensure_ascii=False))
        check("은행 총건수 유지", res["kept"] == res["total"])

    print("SELFTEST", "PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(_selftest())
