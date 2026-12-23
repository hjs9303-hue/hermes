#!/usr/bin/env python3
"""
Telegram Investment Channel & Knowledge Graph Search Bridge
37개 채널 프로필 및 헤르메스 영구 두뇌 지식 그래프(81개 원전, 129개 개념, 93개 인과관계망)를
통합 검색하여 질의(종목/키워드/기법/자연어 질문)에 최적의 실전 인사이트를 반환한다.
"""

import json
import os
import glob
import re
from pathlib import Path
from typing import Dict, Any, List

HERMES_ROOT = Path("/home/fred9303/.hermes")
KNOWLEDGE_DIR = HERMES_ROOT / "knowledge/investment"
INDEX_FILE = HERMES_ROOT / "knowledge/index/knowledge_index.json"

_STOPWORDS = {
    "이", "가", "은", "는", "을", "를", "의", "에", "와", "과", "도", "로", "으로", "에서",
    "뭐야", "어때", "알려줘", "설명해줘", "어떻게", "해줘", "해주세요", "관련", "대해", "대해서"
}


def _clean_str(text: str) -> str:
    """공백 및 특수문자 정규화"""
    return "".join(text.split()).lower()


def _extract_query_tokens(raw_q: str) -> List[str]:
    """자연어 질문에서 핵심 검색 토큰 추출 및 조사 제거"""
    tokens = re.findall(r"[0-9A-Za-z가-힣]{2,}", raw_q)
    results = []
    for t in tokens:
        if t in _STOPWORDS:
            continue
        # 한국어 조사 접미사 제거
        stripped = re.sub(r"(이|가|은|는|을|를|의|에|와|과|도|로|으로|에서)$", "", t)
        if stripped and stripped not in _STOPWORDS and len(stripped) >= 2:
            results.append(stripped.lower())
        else:
            results.append(t.lower())
    return list(dict.fromkeys(results))


def search_channel_knowledge(query: str, max_results: int = 3) -> Dict[str, Any]:
    """
    사용자의 질의어(종목명, 키워드, 지표, 자연어 질문 등)와 매칭되는 채널 지식 및 지식 그래프를 검색한다.
    """
    raw_q = query.strip()
    q = raw_q.lower()
    clean_q = _clean_str(raw_q)
    tokens = _extract_query_tokens(raw_q)
    matches = []

    # 1. 14대 채널 지식 프로필 검색
    profile_files = sorted(glob.glob(str(KNOWLEDGE_DIR / "*_profile.json")))

    for pfile in profile_files:
        try:
            with open(pfile, "r", encoding="utf-8") as f:
                data = json.load(f)
        except Exception:
            continue

        score = 0
        reasons = []

        channel_name = data.get("channel_name", data.get("expert_name", ""))
        source_id = data.get("source_id", "")
        clean_channel = _clean_str(channel_name)

        # 1-1. 채널/전문가명 매칭
        if clean_q in clean_channel or clean_q in _clean_str(source_id) or any(t in clean_channel for t in tokens):
            score += 40
            reasons.append("채널/전문가 일치")

        # 1-2. 언급된 종목 목록 매칭
        stocks = data.get("top_frequent_stocks", []) + data.get("top_mentioned_stocks", []) + data.get("top_leader_stocks", [])
        for s in stocks:
            stock_name = s[0] if isinstance(s, (list, tuple)) else str(s)
            clean_s = _clean_str(stock_name)
            if clean_q == clean_s or (len(clean_q) >= 2 and clean_q in clean_s) or any(t == clean_s for t in tokens):
                score += 30
                reasons.append(f"주요 언급 종목 일치 ({stock_name})")
                break

        # 1-3. 핵심 원칙 및 프레임워크 텍스트 매칭
        principles = (
            data.get("core_principles", [])
            + data.get("core_momentum_rules", [])
            + data.get("core_rotation_principles", [])
            + data.get("core_macro_framework", [])
            + data.get("core_research_framework", [])
            + data.get("core_trading_framework", [])
            + data.get("core_catalyst_rules", [])
            + data.get("core_supply_principles", [])
            + data.get("core_btc_cycle_principles", [])
            + data.get("core_whale_rules", [])
            + data.get("core_surge_rules", [])
            + data.get("core_philosophies", [])
        )

        matched_principles = []
        for p in principles:
            clean_p = _clean_str(p)
            token_hits = sum(1 for t in tokens if t in clean_p)
            if clean_q in clean_p:
                score += 25
                matched_principles.append(p)
            elif token_hits >= 1 and any(len(t) >= 3 and t in clean_p for t in tokens):
                score += 15 * token_hits
                matched_principles.append(p)

        # 1-4. 코어 지표 및 위험관리 매칭
        indicators = data.get("core_indicators", {})
        if isinstance(indicators, dict):
            for ind_key, ind_val in indicators.items():
                ind_name = ind_val.get("name", "") if isinstance(ind_val, dict) else str(ind_val)
                entry_rule = ind_val.get("entry_rule", "") if isinstance(ind_val, dict) else ""
                forbidden_rule = ind_val.get("forbidden_rule", "") if isinstance(ind_val, dict) else ""
                principle_desc = ind_val.get("principle", "") if isinstance(ind_val, dict) else ""

                haystack = _clean_str(f"{ind_key} {ind_name} {principle_desc}")
                token_hits = sum(1 for t in tokens if t in haystack)
                if clean_q in haystack or (token_hits >= 1 and any(len(t) >= 3 and t in haystack for t in tokens)):
                    score += 35 + (token_hits * 5)
                    matched_principles.append(f"{ind_name}: {entry_rule or forbidden_rule or principle_desc}")

        risk_mgmt = data.get("risk_management", {})
        if isinstance(risk_mgmt, dict):
            for rk, rv in risk_mgmt.items():
                if isinstance(rv, str):
                    clean_rv = _clean_str(rv)
                    if clean_q in clean_rv or any(len(t) >= 3 and t in clean_rv for t in tokens):
                        score += 20
                        matched_principles.append(f"리스크 관리 ({rk}): {rv}")

        # 1-5. 매크로 테제 매칭
        macro = data.get("us_strikes_back_macro", {})
        if isinstance(macro, dict):
            macro_text = _clean_str(f"{macro.get('title', '')} {macro.get('core_thesis', '')}")
            if clean_q in macro_text or any(len(t) >= 3 and t in macro_text for t in tokens):
                score += 35
                matched_principles.append(f"{macro.get('title')}: {macro.get('core_thesis')}")
            for lp in macro.get("liquidity_principles", []):
                clean_lp = _clean_str(lp)
                if clean_q in clean_lp or any(len(t) >= 3 and t in clean_lp for t in tokens):
                    score += 20
                    matched_principles.append(lp)

        if score > 0:
            matches.append({
                "source_type": "profile",
                "channel_name": channel_name,
                "score": score,
                "reasons": reasons,
                "principles": matched_principles if matched_principles else principles[:2],
                "sample": data.get("sample_signals", data.get("sample_insights", data.get("sample_reports", [])))[:1]
            })

    # 2. 헤르메스 영구 두뇌 지식 그래프(인과 관계망) 검색 연동
    if INDEX_FILE.exists():
        try:
            with open(INDEX_FILE, "r", encoding="utf-8") as f:
                index_data = json.load(f)

            graph_matches = []
            for r in index_data.get("relations", []):
                reason = r.get("reason", "")
                clean_reason = _clean_str(reason)
                token_hits = sum(1 for t in tokens if t in clean_reason)
                if clean_q in clean_reason or (token_hits >= 1 and any(len(t) >= 3 and t in clean_reason for t in tokens)):
                    rel_type = r.get("relation", "")
                    graph_matches.append(f"[{rel_type}] {reason}")

            if graph_matches:
                matches.append({
                    "source_type": "knowledge_graph",
                    "channel_name": "헤르메스 지식 그래프 (인과 관계망)",
                    "score": 45 + min(len(graph_matches) * 5, 20),
                    "reasons": ["81개 원전 인과 관계망 일치"],
                    "principles": graph_matches[:3],
                    "sample": []
                })
        except Exception:
            pass

    matches.sort(key=lambda x: x["score"], reverse=True)
    top_matches = matches[:max_results]

    return {
        "query": query,
        "total_matched": len(matches),
        "results": top_matches
    }


def format_knowledge_brief(query: str) -> str:
    """검색 결과를 간결하고 명확한 브리핑 텍스트로 서식화한다."""
    res = search_channel_knowledge(query)
    if not res["results"]:
        return f"💡 [{query}] 관련하여 축적된 실전 지식이 없습니다."

    lines = [f"📚 [{query}] 관련 실전 투자 지식 브리핑\n"]
    for idx, item in enumerate(res["results"], 1):
        lines.append(f"{idx}. {item['channel_name']}")
        for p in item["principles"][:2]:
            lines.append(f"   • {p}")
        lines.append("")

    return "\n".join(lines).strip()


if __name__ == "__main__":
    import sys
    test_q = sys.argv[1] if len(sys.argv) > 1 else "비트코인"
    print(format_knowledge_brief(test_q))
