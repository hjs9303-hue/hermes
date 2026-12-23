"""Read-only company facts for the existing Hermes stock workspace."""
from __future__ import annotations

import hashlib
import json
import os
import re
import threading
import time
import urllib.request
from contextlib import nullcontext
from pathlib import Path
from typing import Any, Callable


_TICKER = re.compile(r"[A-Z0-9^][A-Z0-9.^=\-]{0,19}")
_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_CACHE_LOCK = threading.Lock()
_CACHE_SECONDS = 6 * 60 * 60
_ANALYSIS_CACHE: dict[str, tuple[float, dict[str, Any]]] = {}
_ANALYSIS_CACHE_SECONDS = 7 * 24 * 60 * 60
_ANALYSIS_FAILURES: dict[str, float] = {}
_ANALYSIS_FAILURE_SECONDS = 5 * 60
_ANALYSIS_LOCKS: dict[str, threading.Lock] = {}
_CACHE_MAX_ITEMS = 512
_ANALYSIS_STALE_SECONDS = 90 * 24 * 60 * 60
ANALYSIS_CONTRACT_VERSION = "company-economics-v2"
_ANALYSIS_CACHE_PATH = (
    Path(__file__).resolve().parents[3]
    / "runtime/state/dashboard_company_analysis_cache.json"
)
_PERSISTENT_ANALYSIS: dict[str, dict[str, Any]] = {}
_PERSISTENT_ANALYSIS_LOADED = False

_PLAIN_KO_REPLACEMENTS = {
    "서비스을 이용료로 내요": "서비스를 이용하고 사용료를 내요",
    "기업용 솔루션을": "기업용 서비스를",
    "파운드리와": "반도체 위탁생산과",
    "라이선스를": "사용권을",
    "수익화 가능성": "돈을 벌 가능성",
    "서비스을": "서비스를",
    "자동차 전장·오디오": "자동차용 전자장비와 오디오",
    "자동차 전자장비·오디오": "자동차용 전자장비와 오디오",
    "자동차 전자장비 오디오": "자동차용 전자장비와 오디오",
    "기업용 솔루션": "기업용 서비스",
    "파운드리": "반도체 위탁생산",
    "시스템 LSI": "시스템 반도체",
    "자동차 전장": "자동차 전자장비",
    "전장": "자동차 전자장비",
    "웨어러블": "착용형 기기",
    "커넥티드카": "인터넷 연결 자동차",
    "스토리지": "저장장치",
    "팹리스": "반도체 설계회사",
    "AI 가속 컴퓨팅": "AI 계산을 빠르게 하는 기술",
    "네트워킹 장비": "서버 연결 장비",
    "시스템 통합업체": "기업 전산 구축업체",
    "1차 협력사": "주요 부품 협력사",
    "라이선스": "사용권",
    "해지율": "구독 취소 비율",
    "수익화": "돈을 버는 방식",
    "모니터링": "확인",
    "채택": "도입",
    "반도체 사이클": "반도체 업황 흐름",
    "사이클": "흐름",
}

SECTOR_KO = {
    "Technology": "기술",
    "Communication Services": "통신·콘텐츠",
    "Consumer Cyclical": "경기소비재",
    "Consumer Defensive": "생활소비재",
    "Financial Services": "금융",
    "Healthcare": "헬스케어",
    "Industrials": "산업재",
    "Energy": "에너지",
    "Basic Materials": "소재",
    "Real Estate": "부동산",
    "Utilities": "유틸리티",
}

INDUSTRY_KO = {
    "Semiconductors": "반도체",
    "Consumer Electronics": "전자기기",
    "Software - Infrastructure": "기업용 소프트웨어·클라우드",
    "Software - Application": "응용 소프트웨어",
    "Internet Content & Information": "인터넷 서비스·콘텐츠",
    "Auto Manufacturers": "자동차",
    "Banks - Diversified": "종합 금융",
}

ENTITY_KO = {
    "EQUITY": "기업",
    "ETF": "상장지수펀드",
    "MUTUALFUND": "펀드",
    "CRYPTOCURRENCY": "가상자산",
    "INDEX": "시장지수",
    "FUTURE": "선물",
}

INFO_FIELDS = (
    "symbol", "quoteType", "longName", "shortName", "sector", "industry",
    "longBusinessSummary", "website", "country", "city", "fullTimeEmployees",
    "marketCap", "totalRevenue", "grossMargins", "operatingMargins",
    "profitMargins", "trailingPE", "forwardPE", "priceToBook",
    "enterpriseToEbitda", "returnOnEquity", "debtToEquity", "freeCashflow",
    "operatingCashflow", "currency", "currentPrice", "regularMarketPrice",
    "fiftyTwoWeekHigh", "fiftyTwoWeekLow", "mostRecentQuarter",
)


def _clean_info(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    clean: dict[str, Any] = {}
    for key in INFO_FIELDS:
        if key not in raw:
            continue
        value = raw.get(key)
        if isinstance(value, (str, int, float, bool)) or value is None:
            clean[key] = value
    return clean


def _default_provider(ticker: str) -> dict[str, Any]:
    import yfinance as yf
    return _clean_info(yf.Ticker(ticker).get_info())


def _watch_points(info: dict[str, Any], entity_type: str) -> list[str]:
    if entity_type != "EQUITY":
        return [
            "이 상품이 무엇을 따라 움직이는지 먼저 확인해 보세요.",
            "가격 움직임과 실제 기업 실적을 같은 것으로 보지 않는 것이 중요해요.",
        ]
    points = ["매출이 꾸준히 늘면서 실제 현금도 함께 들어오는지 살펴보세요."]
    if info.get("operatingMargins") is not None:
        points.append("영업이익률이 유지되는지 보면 본업의 힘을 알 수 있어요.")
    if info.get("debtToEquity") is not None:
        points.append("빚이 이익보다 빠르게 늘지 않는지 확인해 보세요.")
    if info.get("trailingPE") is not None or info.get("forwardPE") is not None:
        points.append("좋은 회사라도 기대가 가격에 너무 많이 반영됐는지 함께 봐야 해요.")
    return points[:4]


def _analysis_facts(profile: dict[str, Any]) -> dict[str, Any]:
    """LLM에는 사업 해설에 필요한 확인 자료만 전달한다."""
    raw_summary = str(profile.get("business_summary_en") or "")
    if len(raw_summary) > 1200:
        raw_summary = f"{raw_summary[:750]}\n[중간 제품 목록 생략]\n{raw_summary[-450:]}"
    return {
        "ticker": profile.get("ticker"),
        "name": profile.get("name"),
        "sector": profile.get("sector"),
        "industry": profile.get("industry"),
        "country": profile.get("country"),
        "business_summary": raw_summary,
    }


def _analysis_prompt(profile: dict[str, Any]) -> str:
    facts = json.dumps(_analysis_facts(profile), ensure_ascii=False)
    return f"""너는 기업을 처음 공부하는 사람에게 회사의 돈 버는 구조를 쉽게 설명하는 분석가다.
아래 확인 자료만 바탕으로 회사마다 내용이 달라지는 한국어 해설을 작성하라.

확인 자료:
{facts}

규칙:
- 초보자에게 친절한 경제 선생님처럼 쉽고 일상적인 존댓말로 바로 JSON만 출력한다.
- business_summary는 `무엇을 팔아요 → 누가 사요 → 돈은 이렇게 벌어요 → 이익은 이것에 흔들려요` 네 문장을 이 순서로 쓰되, 딱딱한 항목 나열이 아닌 자연스러운 설명문으로 작성한다.
- 과거 매각되거나 분할·중단된 사업(예: 효성화학 특수가스 매각 등 과거 이력)은 현재 운영 사업처럼 소개하지 말고, 확인 자료에 기재된 현재 주력 사업과 수익 구조만 정확히 설명한다.
- economic_engine은 이 회사에서 수요·판매량·판매가격·원가·설비투자 중 어떤 변화가 어떻게 이익으로 이어지는지 2~4문장의 생생한 이야기로 설명한다. 전문용어(스프레드, 가동률 등)는 문장 안에서 뜻을 쉽게 풀어서 가르친다.
- economic_engine에는 확인 자료로 설명 가능한 회사별 제품이나 고객 사례를 하나 넣되, 최신 실적처럼 단정하지 않는다.
- 긴 제품 목록은 2~4개 수익원으로 묶고 조직 약어와 어려운 말을 실제 제품·서비스로 풀어 쓴다.
- 확인 자료에 없는 고객·수치·매출 비중·순위·이익률·최신 실적은 임의로 지어내지 않는다.
- 제조·판매·서비스 제공을 서로 바꾸지 말고, 불명확한 내용은 확인 항목에 넣는다.
- watch_points는 초보자가 다음에 확인할 핵심 질문을 `~확인해 보세요` 형태로 쓴다.
- one_line_summary는 이 기업을 이해하는 핵심 요약을 '📌 오늘의 한 줄 정리' 형식으로 명료하게 쓴다.
- 매매 권유, 주가 전망, 검색 중 같은 고정 문구는 쓰지 않는다.

JSON 형식:
{{
  "easy_intro": "회사별 실제 제품·고객·수익 방식을 담은 한 문장",
  "business_summary": "무엇을 팔아요: [실제 제품]. 누가 사요: [실제 고객]. 돈은 이렇게 벌어요: [실제 수익 방식]. 이익은 이것에 흔들려요: [실제 변수].",
  "economic_engine": "수요나 가격과 비용의 변화가 이 회사의 매출과 이익으로 이어지는 원리를 설명한 2~4문장",
  "watch_points": ["회사별 실제 확인 항목 1", "회사별 실제 확인 항목 2", "회사별 실제 확인 항목 3"],
  "one_line_summary": "이 회사를 이해하는 가장 핵심적인 한 줄 정리"
}}

대괄호 안의 안내와 위 예시 문구는 출력하지 말고, 확인 자료의 구체적인 내용으로 모두 바꾼다."""


def _prune_timed_cache(cache: dict, now: float, ttl: float) -> None:
    """만료 항목과 오래된 초과 항목을 함께 제거한다. 호출 시 _CACHE_LOCK 필요."""
    for key, value in list(cache.items()):
        timestamp = value[0] if isinstance(value, tuple) else value
        if now - float(timestamp) >= ttl:
            cache.pop(key, None)
    if len(cache) > _CACHE_MAX_ITEMS:
        ordered = sorted(
            cache.items(),
            key=lambda item: item[1][0] if isinstance(item[1], tuple) else item[1],
        )
        for key, _ in ordered[:len(cache) - _CACHE_MAX_ITEMS]:
            cache.pop(key, None)


def _prune_runtime_caches(now: float) -> None:
    """장기 실행 시 캐시와 종목별 잠금이 무한히 늘지 않게 한다."""
    _prune_timed_cache(_CACHE, now, _CACHE_SECONDS)
    _prune_timed_cache(_ANALYSIS_CACHE, now, _ANALYSIS_CACHE_SECONDS)
    _prune_timed_cache(_ANALYSIS_FAILURES, now, _ANALYSIS_FAILURE_SECONDS)
    live_keys = set(_ANALYSIS_CACHE) | set(_ANALYSIS_FAILURES)
    for key, lock in list(_ANALYSIS_LOCKS.items()):
        if key not in live_keys and not lock.locked():
            _ANALYSIS_LOCKS.pop(key, None)


def _load_persistent_analysis() -> None:
    """검증된 파생 해설만 기존 runtime/state의 단일 캐시로 불러온다."""
    global _PERSISTENT_ANALYSIS_LOADED
    if _PERSISTENT_ANALYSIS_LOADED:
        return
    _PERSISTENT_ANALYSIS_LOADED = True
    try:
        payload = json.loads(_ANALYSIS_CACHE_PATH.read_text(encoding="utf-8"))
    except (FileNotFoundError, OSError, ValueError, TypeError):
        return
    items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(items, dict):
        return
    now = time.time()
    for key, record in items.items():
        if not isinstance(key, str) or not isinstance(record, dict):
            continue
        saved_at = float(record.get("saved_at") or 0)
        if now - saved_at > _ANALYSIS_STALE_SECONDS:
            continue
        analysis = record.get("analysis")
        if not isinstance(analysis, dict):
            continue
        try:
            normalized = _parse_analysis(json.dumps(analysis, ensure_ascii=False))
        except (TypeError, ValueError):
            continue
        normalized.update({
            "analysis_basis": analysis.get("analysis_basis"),
            "analysis_generated_at": saved_at,
            "analysis_facts_fetched_at": analysis.get("analysis_facts_fetched_at"),
            "analysis_contract_version": ANALYSIS_CONTRACT_VERSION,
        })
        _PERSISTENT_ANALYSIS[key] = {
            "ticker": str(record.get("ticker") or "").upper(),
            "saved_at": saved_at,
            "analysis": normalized,
        }
        if now - saved_at < _ANALYSIS_CACHE_SECONDS:
            _ANALYSIS_CACHE[key] = (saved_at, dict(normalized))


def _write_persistent_analysis() -> None:
    """원문이나 재무 자료를 복제하지 않고 검증된 AI 파생물만 원자적으로 저장한다."""
    now = time.time()
    live = {
        key: record for key, record in _PERSISTENT_ANALYSIS.items()
        if now - float(record.get("saved_at") or 0) <= _ANALYSIS_STALE_SECONDS
    }
    if len(live) > _CACHE_MAX_ITEMS:
        keep = sorted(
            live.items(), key=lambda item: float(item[1].get("saved_at") or 0), reverse=True
        )[:_CACHE_MAX_ITEMS]
        live = dict(keep)
    _PERSISTENT_ANALYSIS.clear()
    _PERSISTENT_ANALYSIS.update(live)
    _ANALYSIS_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
    temporary = _ANALYSIS_CACHE_PATH.with_name(
        f".{_ANALYSIS_CACHE_PATH.name}.{os.getpid()}.{threading.get_ident()}.tmp"
    )
    temporary.write_text(
        json.dumps({"version": 1, "items": live}, ensure_ascii=False, separators=(",", ":")),
        encoding="utf-8",
    )
    os.replace(temporary, _ANALYSIS_CACHE_PATH)


def _previous_verified_analysis(ticker: str, now: float) -> dict[str, Any] | None:
    matches = [
        record for record in _PERSISTENT_ANALYSIS.values()
        if record.get("ticker") == ticker
        and now - float(record.get("saved_at") or 0) <= _ANALYSIS_STALE_SECONDS
    ]
    if not matches:
        return None
    record = max(matches, key=lambda item: float(item.get("saved_at") or 0))
    result = dict(record["analysis"])
    result.update({
        "analysis_basis": "이전 검증 해설 · 새 생성 일시 실패",
        "analysis_generated_at": float(record.get("saved_at") or 0),
        "analysis_stale": True,
        "analysis_cache_status": "previous_verified",
        "analysis_contract_version": ANALYSIS_CONTRACT_VERSION,
    })
    return result


def _analysis_content_signature(analysis: dict[str, Any]) -> str:
    content = " ".join([
        str(analysis.get("business_summary") or ""),
        str(analysis.get("economic_engine") or ""),
        " ".join(str(item) for item in analysis.get("watch_points") or []),
    ])
    return hashlib.sha256(re.sub(r"\s+", " ", content).strip().encode("utf-8")).hexdigest()


def _validate_analysis_against_facts(analysis: dict[str, Any], facts: dict[str, Any]) -> None:
    """자료에 없는 수치와 다른 회사에서 복사된 동일 본문을 저장 전에 막는다."""
    output = " ".join([
        str(analysis.get("easy_intro") or ""),
        str(analysis.get("business_summary") or ""),
        str(analysis.get("economic_engine") or ""),
        " ".join(str(item) for item in analysis.get("watch_points") or []),
    ])
    fact_text = " ".join(str(value or "") for value in facts.values())
    output_numbers = set(re.findall(r"\d+(?:\.\d+)?%?", output))
    fact_numbers = set(re.findall(r"\d+(?:\.\d+)?%?", fact_text))
    # 제품군 개수처럼 설명을 정리하는 숫자까지 막지 않는다. 출처 없는
    # 실적·비율·금액 주장만 차단해 사실성 검사가 과잉 거부가 되지 않게 한다.
    sensitive_words = re.compile(
        r"매출|매출액|이익|이익률|수익률|성장률|점유율|시장점유율|"
        r"달러|원|유로|억|조|분기|연간|전년|전분기"
    )
    for match in re.finditer(r"\d+(?:\.\d+)?%?", output):
        number = match.group(0)
        context = output[max(0, match.start() - 24):match.end() + 24]
        if number not in fact_numbers and (number.endswith("%") or sensitive_words.search(context)):
            raise ValueError("company analysis contains an unverified number")
    signature = _analysis_content_signature(analysis)
    ticker = str(facts.get("ticker") or "").upper()
    for record in _PERSISTENT_ANALYSIS.values():
        if record.get("ticker") == ticker:
            continue
        previous = record.get("analysis")
        if isinstance(previous, dict) and _analysis_content_signature(previous) == signature:
            raise ValueError("company analysis duplicated another company's explanation")


def _analysis_request_payload(prompt: str) -> dict[str, Any]:
    """모델 선택은 중앙 프록시가 맡고 환경변수는 운영 비상 우회만 허용한다."""
    payload: dict[str, Any] = {
        "task": os.getenv("HERMES_COMPANY_ANALYSIS_TASK", "company_analysis"),
        "workload_type": "interactive",
        # 첫 생성은 기다리되 UI 요청을 무한정 점유하지 않는 상한이다.
        # 확인 자료와 해설 규격이 같으면 검증 결과를 재사용한다.
        "request_deadline_seconds": 45,
        # 전용 후보가 둘이고 프록시는 후보당 한 번만 호출한다.
        "max_attempts": 2,
        "messages": [{"role": "user", "content": prompt}],
        "temperature": 0.2,
        # 해설 JSON은 reasoning 토큰까지 합쳐 1400에서 잘려 파싱이 실패했다(261213-132).
        # 실측 완결 응답이 758 completion tokens였으므로 여유를 둔 3000으로 올린다.
        "max_tokens": 3000,
        "reasoning_effort": "low",
    }
    model_override = os.getenv("HERMES_COMPANY_ANALYSIS_MODEL", "").strip()
    if model_override:
        payload["model"] = model_override
    return payload


def _default_analysis_caller(prompt: str) -> str:
    endpoint = os.getenv(
        "HERMES_LLM_PROXY_URL",
        "http://127.0.0.1:18081/v1/chat/completions",
    )
    payload = _analysis_request_payload(prompt)
    request = urllib.request.Request(
        endpoint,
        data=json.dumps(payload, ensure_ascii=False).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    # 프록시가 자체 마감과 응답 정리를 끝낼 여유만 더 준다. 이 계층은
    # 재시도하지 않아 같은 회사 요청의 중복 실행을 막는다.
    with urllib.request.urlopen(request, timeout=50) as response:
        body = json.loads(response.read().decode("utf-8"))
    return str(body["choices"][0]["message"]["content"])


def _parse_analysis(content: str) -> dict[str, Any]:
    text = str(content or "").strip()
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.I)
    raw = None
    decoder = json.JSONDecoder()
    for match in re.finditer(r"\{", text):
        try:
            candidate, _ = decoder.raw_decode(text[match.start():])
        except json.JSONDecodeError:
            continue
        if isinstance(candidate, dict) and {"easy_intro", "business_summary", "economic_engine", "watch_points"} <= set(candidate):
            raw = candidate
            break
    if raw is None:
        raise ValueError("company analysis JSON missing")
    def plain_korean(value: Any) -> str:
        text_value = str(value or "").strip()
        for source, replacement in _PLAIN_KO_REPLACEMENTS.items():
            text_value = text_value.replace(source, replacement)
        text_value = text_value.replace("서비스을", "서비스를").replace("사용권를", "사용권을")
        text_value = re.sub(r"\)\s+의", ")의", text_value)
        return text_value

    intro = plain_korean(raw.get("easy_intro"))
    summary = plain_korean(raw.get("business_summary"))
    mechanics = plain_korean(raw.get("economic_engine"))
    points = [plain_korean(item) for item in raw.get("watch_points", []) if str(item).strip()]
    one_line = plain_korean(raw.get("one_line_summary", ""))
    if len(intro) < 15 or len(summary) < 80 or len(mechanics) < 50 or len(points) < 2:
        raise ValueError("company analysis incomplete")
    placeholder_text = " ".join([intro, summary, mechanics, *points])
    if re.search(
        r"친구에게 말하듯|정체성을 한 문장으로 설명|"
        r"회사별 실제|이 회사에 맞는 확인 항목|확인 항목 [123]|"
        r"\[(?:실제 제품|실제 고객|실제 수익 방식|실제 변수)\]|\.{3}",
        placeholder_text,
    ):
        raise ValueError("company analysis copied prompt placeholder")
    for label in ("무엇을 팔아요:", "누가 사요:", "돈은 이렇게 벌어요:", "이익은 이것에 흔들려요:"):
        if label not in summary:
            raise ValueError("company analysis learning step missing")
    if re.search(
        r"(?:매출|이익|수익)(?:의|에서)?\s*(?:대부분|절반 이상)|"
        r"가장 큰 (?:매출|이익|수익)|(?:높은|낮은) 이익률|"
        r"이익률(?:이|은|가)?\s*(?:높|낮)|수익성이 (?:높|낮)",
        summary,
    ):
        raise ValueError("unsupported business share claim")
    combined = " ".join([intro, summary, mechanics, *points])
    if re.search(r"\b(?:DX|DS|SDC)\b|디바이스 경험|디바이스 솔루션|세그먼트|포트폴리오", combined, re.I):
        raise ValueError("company analysis contains unexplained jargon")
    if re.search(r"(?:회사|기업)이야|돈을 벌어(?:[.!]|$)|좌우해(?:[.!]|$)", combined):
        raise ValueError("company analysis is not polite Korean")
    if re.search(r"확인된 자료가 없습니다|정보가 없어 알 수 없|자료가 없어 알 수 없|알 수 없습니다|알 수 없어요", summary):
        raise ValueError("company analysis lacks facts")
    return {
        "easy_intro": intro[:300],
        "business_summary": summary[:1800],
        "economic_engine": mechanics[:1200],
        "watch_points": points[:4],
        "one_line_summary": one_line[:300],
    }


def analyze_company_business(
    profile: dict[str, Any],
    *,
    caller: Callable[[str], str] | None = None,
    use_cache: bool = True,
) -> dict[str, Any]:
    """기존 기업 자료를 회사별 쉬운 사업 해설로 재구성한다."""
    if not profile.get("is_company"):
        raise ValueError("company analysis requires an equity profile")
    facts = _analysis_facts(profile)
    key = hashlib.sha256(json.dumps(
        {"contract": ANALYSIS_CONTRACT_VERSION, "facts": facts},
        ensure_ascii=False,
        sort_keys=True,
    ).encode("utf-8")).hexdigest()
    ticker = str(facts.get("ticker") or "").upper()
    now = time.time()
    managed_runtime = use_cache and caller is None
    key_lock = None
    if managed_runtime:
        with _CACHE_LOCK:
            _load_persistent_analysis()
            _prune_runtime_caches(now)
            cached = _ANALYSIS_CACHE.get(key)
            if cached:
                result = dict(cached[1])
                result.update({"analysis_stale": False, "analysis_cache_status": "reused"})
                return result
            if key in _ANALYSIS_FAILURES:
                previous = _previous_verified_analysis(ticker, now)
                if previous:
                    return previous
                raise RuntimeError("company analysis cooling down after provider failure")
            key_lock = _ANALYSIS_LOCKS.setdefault(key, threading.Lock())

    with key_lock if key_lock is not None else nullcontext():
        if managed_runtime:
            with _CACHE_LOCK:
                _prune_runtime_caches(time.time())
                cached = _ANALYSIS_CACHE.get(key)
                if cached:
                    result = dict(cached[1])
                    result.update({"analysis_stale": False, "analysis_cache_status": "reused"})
                    return result
                if key in _ANALYSIS_FAILURES:
                    previous = _previous_verified_analysis(ticker, time.time())
                    if previous:
                        return previous
                    raise RuntimeError("company analysis cooling down after provider failure")
        try:
            result = _parse_analysis((caller or _default_analysis_caller)(_analysis_prompt(profile)))
            if managed_runtime:
                with _CACHE_LOCK:
                    _validate_analysis_against_facts(result, facts)
        except Exception:
            if managed_runtime:
                with _CACHE_LOCK:
                    _ANALYSIS_FAILURES[key] = time.time()
                    _prune_runtime_caches(time.time())
                    previous = _previous_verified_analysis(ticker, time.time())
                    if previous:
                        return previous
            raise
        generated_at = time.time()
        result["analysis_basis"] = (
            "기업 설명 원문을 바탕으로 한 AI 해설"
            if facts["business_summary"]
            else "회사명·업종을 바탕으로 한 AI 해설"
        )
        result.update({
            "analysis_generated_at": generated_at,
            "analysis_facts_fetched_at": profile.get("fetched_at"),
            "analysis_stale": False,
            "analysis_cache_status": "generated",
            "analysis_contract_version": ANALYSIS_CONTRACT_VERSION,
        })
        if managed_runtime:
            with _CACHE_LOCK:
                _ANALYSIS_FAILURES.pop(key, None)
                _ANALYSIS_CACHE[key] = (generated_at, dict(result))
                _PERSISTENT_ANALYSIS[key] = {
                    "ticker": ticker,
                    "saved_at": generated_at,
                    "analysis": dict(result),
                }
                _prune_runtime_caches(generated_at)
                try:
                    _write_persistent_analysis()
                except OSError:
                    # 캐시 파일 장애가 이미 검증된 현재 응답까지 실패시키지 않는다.
                    pass
        return result



def _analysis_cache_key(profile: dict[str, Any]) -> str:
    facts = _analysis_facts(profile)
    return hashlib.sha256(json.dumps(
        {"contract": ANALYSIS_CONTRACT_VERSION, "facts": facts},
        ensure_ascii=False,
        sort_keys=True,
    ).encode("utf-8")).hexdigest()


def _cached_analysis_for(profile: dict[str, Any]) -> dict[str, Any] | None:
    """이미 검증된 해설만 골라 돌려준다. 새 생성은 하지 않는다(응답 지연 방지)."""
    key = _analysis_cache_key(profile)
    ticker = str(profile.get("ticker") or "").upper()
    now = time.time()
    with _CACHE_LOCK:
        _load_persistent_analysis()
        _prune_runtime_caches(now)
        cached = _ANALYSIS_CACHE.get(key)
        if cached:
            result = dict(cached[1])
            result.update({"analysis_stale": False, "analysis_cache_status": "reused"})
            return result
        return _previous_verified_analysis(ticker, now)


def _start_analysis_async(profile: dict[str, Any]) -> None:
    """해설이 아직 없으면 뒤에서 한 번만 만들어 둔다. 화면 응답은 기다리지 않는다."""
    ticker = str(profile.get("ticker") or "").upper()
    key = _analysis_cache_key(profile)
    with _CACHE_LOCK:
        if key in _ANALYSIS_FAILURES and time.time() - _ANALYSIS_FAILURES[key] < _ANALYSIS_FAILURE_SECONDS:
            return
        lock = _ANALYSIS_LOCKS.setdefault(key, threading.Lock())
        if lock.locked():
            return

    def _work() -> None:
        try:
            analyze_company_business(profile)
        except Exception:
            pass

    threading.Thread(target=_work, name="company-analysis-" + (ticker or "?"), daemon=True).start()


def profile_with_analysis(ticker: str) -> dict[str, Any]:
    """기업 카드가 바로 쓸 수 있도록 프로필에 검증된 해설을 붙여 돌려준다.

    해설이 아직 없으면 프로필만 돌려주고 analysis_pending=True 로 알린 뒤
    뒤에서 생성을 시작한다(화면이 40초 타임아웃에 걸려 '조회 실패'가 되지 않게).
    """
    profile = get_company_profile(ticker)
    if not profile.get("is_company"):
        return profile
    payload = dict(profile)
    try:
        analysis = _cached_analysis_for(profile)
    except Exception:
        analysis = None
    if analysis:
        payload.update(analysis)
        # stale(이전 검증본) 폴백이면 재생성을 걸어 둔다. 안 걸면 영원히 낡은 채로 남는다.
        if analysis.get("analysis_stale"):
            payload["analysis_pending"] = True
            try:
                _start_analysis_async(profile)
            except Exception:
                pass
        return payload
    payload["analysis_pending"] = True
    try:
        _start_analysis_async(profile)
    except Exception:
        pass
    return payload

def company_analysis_fallback(profile: dict[str, Any], *, source_available: bool) -> dict[str, str]:
    """AI 실패 시 추측이나 장문 번역 없이 원문 확보 여부를 정확히 알린다."""
    name = str(profile.get("name") or profile.get("ticker") or "이 기업")
    if source_available:
        return {
            "easy_intro": f"{name}의 기업 원문은 확인했지만 쉬운 AI 해설을 잠시 불러오지 못했어요.",
            "business_summary": "확인되지 않은 내용으로 돈 버는 구조를 채우지 않았어요. 아래 원문에서 사업 내용을 확인하거나 잠시 후 다시 열어 주세요.",
            "analysis_basis": "기업 원문 확보 · AI 해설 일시 실패",
        }
    return {
        "easy_intro": f"{name}의 사업 설명 원문을 확보하지 못했어요.",
        "business_summary": "확인되지 않은 내용으로 돈 버는 구조를 채우지 않았어요. 기업 공시나 공식 사업 설명이 확보되면 다시 분석해 주세요.",
        "analysis_basis": "자료 부족 · AI 해설 미완료",
    }


def get_company_profile(
    ticker: str,
    *,
    provider: Callable[[str], dict[str, Any]] | None = None,
    use_cache: bool = True,
) -> dict[str, Any]:
    symbol = str(ticker or "").strip().upper()
    if not _TICKER.fullmatch(symbol):
        raise ValueError("invalid ticker")

    now = time.time()
    if use_cache and provider is None:
        with _CACHE_LOCK:
            _prune_runtime_caches(now)
            cached = _CACHE.get(symbol)
        if cached:
            return dict(cached[1])

    info = _clean_info((provider or _default_provider)(symbol))
    if not info:
        raise RuntimeError("company profile unavailable")
    # quoteSummary가 인증 오류(401) 등으로 실패하여 핵심 재무 지표가 누락된 경우 캐싱하지 않음
    is_partial_profile = (str(info.get("quoteType") or "").upper() == "EQUITY" and not info.get("totalRevenue") and not info.get("sector"))
    entity_type = str(info.get("quoteType") or "UNKNOWN").upper()
    name = str(info.get("longName") or info.get("shortName") or symbol)
    sector = str(info.get("sector") or "")
    industry = str(info.get("industry") or "")
    industry_ko = INDUSTRY_KO.get(industry, industry)
    sector_ko = SECTOR_KO.get(sector, sector)
    if entity_type == "EQUITY":
        field = industry_ko or sector_ko or "사업"
        easy_intro = f"{name}는 {field} 분야에서 일하는 회사예요. 아래에서 무엇을 팔고 어떻게 돈을 버는지 차근차근 볼 수 있어요."
    else:
        kind = ENTITY_KO.get(entity_type, "금융자산")
        easy_intro = f"{name}는 일반 회사가 아니라 {kind}이에요. 기업 실적 대신 무엇을 따라 움직이는 상품인지 먼저 이해하는 것이 좋아요."

    result = {
        "ticker": symbol,
        "name": name,
        "entity_type": entity_type,
        "entity_label": ENTITY_KO.get(entity_type, "금융자산"),
        "is_company": entity_type == "EQUITY",
        "easy_intro": easy_intro,
        "business_summary_en": str(info.get("longBusinessSummary") or "")[:4000],
        "sector": sector_ko or None,
        "industry": industry_ko or None,
        "country": info.get("country"),
        "city": info.get("city"),
        "website": info.get("website"),
        "employees": info.get("fullTimeEmployees"),
        "metrics": {key: info.get(key) for key in (
            "marketCap", "totalRevenue", "grossMargins", "operatingMargins",
            "profitMargins", "trailingPE", "forwardPE", "priceToBook",
            "enterpriseToEbitda", "returnOnEquity", "debtToEquity",
            "freeCashflow", "operatingCashflow", "currency", "currentPrice",
            "regularMarketPrice", "fiftyTwoWeekHigh", "fiftyTwoWeekLow",
        )},
        "watch_points": _watch_points(info, entity_type),
        "source": "Yahoo Finance company profile",
        "source_url": f"https://finance.yahoo.com/quote/{symbol}/profile/",
        "fetched_at": now,
    }
    if use_cache and provider is None and not is_partial_profile:
        with _CACHE_LOCK:
            _CACHE[symbol] = (now, dict(result))
            _prune_runtime_caches(now)
    return result
