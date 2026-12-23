#!/usr/bin/env python3
"""
textbook_format.py — 마크다운 포맷

단일 책임: LLM 결과를 최종 교재 마크다운으로 변환만 담당한다.
"""

import re
from typing import Any, Dict


def _yaml_value(value: Any) -> str:
    """Frontmatter가 제목의 콜론·따옴표 때문에 깨지지 않게 인용한다."""
    text = "" if value is None else str(value)
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _frontmatter_block(video_id: str, meta: Dict[str, Any], rule_version: str) -> str:
    return f"""---
title: {_yaml_value(meta.get('title', video_id))}
channel: {_yaml_value(meta.get('channel', ''))}
upload_date: {_yaml_value(meta.get('upload_date', ''))}
video_id: {_yaml_value(video_id)}
classification: {_yaml_value(meta.get('classification', 'general'))}
rule_version: {_yaml_value(rule_version)}
source_path: {_yaml_value(meta.get('path', ''))}
format: "release-textbook"
---
"""


def format_textbook_md(
    video_id: str,
    meta: Dict[str, Any],
    llm_result: Dict[str, Any],
    rule_version: str,
) -> str:
    frontmatter = _frontmatter_block(video_id, meta, rule_version)
    title = str(meta.get("title", video_id)).strip() or video_id
    lines = [frontmatter, "", f"# {title}", "", "> 교재 릴리즈 · 규칙 버전 " + rule_version, ""]

    sections = llm_result.get("sections", [])
    for sec in sections:
        title = sec.get("title", "").strip()
        title = re.sub(r"^[#\s]+", "", title)
        content = sec.get("content", "").strip()
        content = _strip_markers(content)
        # 본문 내 불필요한 마크다운 해시(4개 이상)와 강조 별표(*) 기호 제거하여 가독성 정화 (코드 블록 및 소제목 ### 보존)
        if "```" in content:
            # 코드 블록(예: mermaid, python 등) 외부의 해시/별표만 정제
            parts = content.split("```")
            for idx in range(0, len(parts), 2):
                parts[idx] = re.sub(r"^#{4,6}\s*", "", parts[idx], flags=re.MULTILINE)
                parts[idx] = parts[idx].replace("**", "").replace("***", "")
            content = "```".join(parts)
        else:
            content = re.sub(r"^#{4,6}\s*", "", content, flags=re.MULTILINE)
            content = content.replace("**", "").replace("***", "")
        # [MM:SS] 또는 [HH:MM:SS] 타임스탬프를 클릭 가능한 유튜브 딥링크로 자동 변환 (HTML/Markdown 호환)
        def _replace_ts(match):
            ts = match.group(1)
            parts = [int(p) for p in ts.split(":")]
            if len(parts) == 2:
                seconds = parts[0] * 60 + parts[1]
            elif len(parts) == 3:
                seconds = parts[0] * 3600 + parts[1] * 60 + parts[2]
            else:
                return match.group(0)
            url = f"https://youtu.be/{video_id}?t={seconds}"
            return f"[{ts}]({url})"

        # 이미 링크 형태가 아닌 독립 [MM:SS] 패턴만 변환
        content = re.sub(r"(?<!\]\()\[(\d{1,2}:\d{2}(?::\d{2})?)\](?!\()", _replace_ts, content)

        if not title:
            continue
        lines.append(f"## {title}")
        lines.append("")
        lines.append(content)
        lines.append("")

    full_md = "\n".join(lines)
    # 용어 사전 내부 앵커링: '핵심적으로 알아둘 것'에 'N. 용어:' 형태가 정의되어 있으면 앞선 섹션의 첫 등장 용어를 링크로 연결
    full_md = _link_glossary_terms(full_md)
    return full_md


def _link_glossary_terms(md: str) -> str:
    """주요 용어 사전에 정의된 용어를 본문에서 감지하여 내부 앵커로 연결한다."""
    sec_marker = "## 핵심적으로 알아둘 것"
    if sec_marker not in md:
        return md

    head, tail = md.split(sec_marker, 1)

    # 1. 용어 목록 및 앵커 태그 추출
    terms: list[str] = []
    # 예: "1. 어닝 서프라이즈: ...", "- 디커플링: ..."
    term_pattern = re.compile(r"^(?:(?:\d+\.|\-)\s*)([A-Za-z0-9가-힣\s\(\)\-\_]{2,25}):\s+", re.MULTILINE)
    for m in term_pattern.finditer(tail):
        raw_term = m.group(1).strip()
        # 괄호 제거 순수 용어 (예: "포워드 PER(주가수익비율)" -> "포워드 PER")
        base_term = re.sub(r"\(.*?\)", "", raw_term).strip()
        if len(base_term) >= 2 and base_term not in terms:
            terms.append(base_term)

    if not terms:
        return md

    # 용어 길이를 기준으로 내림차순 정렬 (긴 용어 우선 매칭)
    terms.sort(key=len, reverse=True)

    # 2. 본문(head)에서 각 용어의 첫 등장 위치를 찾아 링크 치환
    # 단, 마크다운 링크, 헤더(#), 코드 블록 내부의 단어는 제외
    for term in terms:
        anchor_id = "term-" + re.sub(r"[^A-Za-z0-9가-힣]+", "-", term).strip("-")
        # tail의 해당 용어 항목에 앵커 아이디 삽입 (중복 방지)
        target_re = re.compile(rf"(^|\n)((?:\d+\.|\-)\s*{re.escape(term)}[^\n]*:)", re.MULTILINE)
        if f'id="{anchor_id}"' not in tail:
            tail = target_re.sub(rf'\1<span id="{anchor_id}"></span>\2', tail, count=1)

        # head에서 term을 찾되, 이미 링크 [term](...) 형태나 헤더 라인이 아닌 일반 본문에서 첫 등장만 치환
        # 음수 룩비하인드/룩어헤드 간소화: \b 또는 한국어 경계
        pos = head.find(term)
        while pos != -1:
            # 해당 위치가 링크나 헤더 내부인지 검사
            line_start = head.rfind("\n", 0, pos) + 1
            line = head[line_start:head.find("\n", pos) if head.find("\n", pos) != -1 else len(head)]
            if line.strip().startswith("#") or f"[{term}]" in line:
                pos = head.find(term, pos + len(term))
                continue
            # 정상 치환
            head = head[:pos] + f"[{term}](#{anchor_id})" + head[pos + len(term):]
            break

    return head + sec_marker + tail




def _strip_markers(text: str) -> str:
    markers = ["[원본]", "[정리]", "[해석]", "[외부검증]", "[검증 완료]"]
    for marker in markers:
        text = text.replace(marker, "")
    # 내부 마커 대신 사용자에게 의미가 분명한 일반 문장으로 노출한다.
    text = text.replace("[검증 필요]", "검증이 필요한 항목:")
    if "```" in text:
        parts = text.split("```")
        for idx in range(0, len(parts), 2):
            parts[idx] = _collapse_blank_lines(parts[idx])
            parts[idx] = _normalize_spaces(parts[idx])
        return "```".join(parts).strip()
    text = _collapse_blank_lines(text)
    text = _normalize_spaces(text)
    return text.strip()


def _collapse_blank_lines(text: str) -> str:
    import re
    return re.sub(r"\n{3,}", "\n\n", text)


def _normalize_spaces(text: str) -> str:
    import re
    return re.sub(r" {2,}", " ", text)
