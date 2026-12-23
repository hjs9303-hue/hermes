#!/usr/bin/env python3
"""
textbook_prompt.py — 프롬프트 구성

단일 책임: TEXTBOOK_RULES.md에서 규칙과 LLM 프롬프트를 읽어서
동적으로 사용자 프롬프트를 구성한다. 규칙 변경이 있으면 자동 반영된다.
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from typing import Any, Dict

if __package__:
    from .textbook_format import _frontmatter_block
else:
    from textbook_format import _frontmatter_block

_HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
_DEFAULT_RULES_PATH = Path("/home/fred9303/.hermes/knowledge/textbooks/TEXTBOOK_RULES.md")
_RULES_PATH = _HERMES_HOME / "knowledge" / "textbooks" / "TEXTBOOK_RULES.md"
if not _RULES_PATH.exists() and _DEFAULT_RULES_PATH.exists():
    _RULES_PATH = _DEFAULT_RULES_PATH

TEXTBOOK_SECTIONS = [
    "한눈에 이해하기",
    "핵심 주장",
    "내용을 쉽게 풀어 설명",
    "핵심 논리",
    "화자의 전망과 주장",
    "핵심적으로 알아둘 것",
    "한계와 생각할 점",
    "검증 필요",
    "복습",
]

_SECTION_LIST_BLOCK = "\n".join(f'- "{s}"' for s in TEXTBOOK_SECTIONS)


def _read_rules() -> str:
    if _RULES_PATH.exists():
        return _RULES_PATH.read_text(encoding="utf-8")
    return ""


def _extract_rule_version(rules_text: str) -> str:
    m = re.search(r"규칙 버전:\s*([^\n]+)", rules_text)
    if m:
        return m.group(1).strip()
    return "3.1"


def _extract_prompt_block(rules_text: str) -> str:
    m = re.search(
        r"## 16\. LLM 프롬프트 자동 주입.*?"
        r"아래 블록은 교재 생성기가 LLM에 전달할 프롬프트이다.*?"
        r"\n```\n(.*?)\n```",
        rules_text,
        re.DOTALL,
    )
    if m:
        return m.group(1).strip()
    return ""


def _build_system_prompt(rules_text: str, prompt_block: str) -> str:
    base = prompt_block if prompt_block else _DEFAULT_SYSTEM_PROMPT
    return base


_DEFAULT_SYSTEM_PROMPT = """You are a careful textbook writer for Korean YouTube educational content.

출력 규칙 (엄격):
- 반드시 JSON만 출력한다. 다른 텍스트, 설명, 마크다운 코드블록을 앞에 붙이지 않는다.
- 최상위 키는 sections 배열이다.
- 각 요소: {"title": str, "content": str}
- title은 지정된 섹션 제목과 정확히 일치해야 한다.
- JSON이 아니면 결과가 사용되지 않는다.

절대 규칙:
- 한국어만 사용한다. 영어, 일본어, 중국어, 한자 혼용을 금지한다. "timing", "plus", "これが", "供給" 등 외래어를 넣지 않는다.
- 날짜는 영상 게시일(upload_date) 기준으로 해석한다. 과거 사례와 현재 시점을 명확히 구분한다.
- 원본 문장을 그대로 복사하지 않고, 이해한 뒤 다시 설명한다.
- 원본에 없는 사실·의견·투자 판단을 만들지 않는다.
- 최종 교재에는 [원본], [정리], [해석], [외부검증] 같은 내부 마커를 노출하지 않는다.
- 원본 대본을 최종 교재에 넣지 않는다.

수치 할루시네이션 금지 (최우선):
- 원본 자막에 명시적으로 등장하지 않는 숫자·퍼센트·배수를 교재에 절대 사용하지 않는다.
- 자막의 구어체 표현은 구어체 그대로 옮긴다. 절대로 구체적 숫자로 변환하지 않는다.
  금지 예시: 자막에 "절반 가까이"가 있을 때 → "약 50%", "60%" 등으로 바꾸는 행위 금지
  올바른 예시: "피해가 절반 가까이 줄었다고 화자는 설명한다."
- 자막에 없는 수치를 교재에 넣으면 검증에서 자동으로 탈락한다.
"""


_DEFAULT_TYPE_GUIDE = {
    "investment": (
        "투자/경제 영상 작성 흐름:\n"
        "시장 상황 -> 화자의 시장 판단 -> 판단 근거(산업·기업·실적·지표) -> 향후 전망 -> 화자가 실제로 언급한 투자 관점(있는 경우만) -> 위험과 반대 가능성\n"
        "원본에 없는 종목 추천, 비중, 매수·매도 명령, 진입 시점, 수익률 보장을 만들지 않는다.\n"
    ),
    "mixed": (
        "경제·산업·기업 영상 작성 흐름:\n"
        "사건 또는 현황 -> 배경 -> 원인 -> 관련 주체·산업 -> 영향 -> 전망 -> 생각해볼 점\n"
    ),
    "general": (
        "일반/개인경험/라이프스타일(FIRE 등) 영상 작성 흐름:\n"
        "- 개인 경험담과 삶의 선택(주거, 소비, 인간관계 등)을 무리한 거시 경제 전망이나 시장 예측 틀로 왜곡하지 않는다.\n"
        "- '화자와 AI 목소리 혼동 금지': '제가 경험해 보니', '제가 분석한 결과'처럼 교재 작성자(AI)가 화자의 1인칭 경험을 자기 경험인 양 서술하는 것을 절대 금지하며, 반드시 '화자는 ~를 경험하며', '화자의 선택에 따르면'으로 명확히 귀속한다.\n"
        "- '사적 사실 검증 배제': 화자의 친구 방문 빈도, 사적 가족 비중, 주관적 평온함 등 사적 사실은 외부 통계 검증 대상이 아니므로, 오직 독자의 재무·실천적 판단에 직결되는 일반화 주장(은퇴 자금 기준, 생활비 전제 등)만 검증 대상으로 다룬다.\n"
        "- 핵심 흐름: 문제 제기(환경 스트레스) -> 화자의 선택과 실천 사례 -> 삶의 변화와 시간 확보 원리 -> 지속 가능성 조건과 한계 -> 내 삶에 적용해볼 점\n"
    ),
}


def _get_type_guide(classification: str) -> str:
    return _DEFAULT_TYPE_GUIDE.get(
        classification,
        "영상의 성격에 맞춰 배경 -> 상황 -> 주장 -> 근거 -> 사례 -> 전망 -> 한계 순으로 설명한다.\n",
    )


def build_user_prompt(
    title: str,
    channel: str,
    upload_date: str,
    video_id: str,
    classification: str,
    cleaned_transcript: str,
) -> str:
    rules_text = _read_rules()
    prompt_block = _extract_prompt_block(rules_text)
    system_prompt = _build_system_prompt(rules_text, prompt_block)
    type_guide = _get_type_guide(classification)

    return f"""{system_prompt}

영상 유형 안내:
{type_guide}

원본 정보:
- 제목: {title}
- 채널: {channel}
- 게시일: {upload_date}
- 영상 ID: {video_id}

원본 근거 자료 (총 {len(cleaned_transcript)}자, 아래 전체를 사용):
{cleaned_transcript}

작성 밀도 및 강의형 교재 서술 규칙:
- 딱딱한 개조식 요약문이나 보고서식 항목 나열을 엄격히 배제하고, 명강사가 학생에게 원리와 흐름을 가르쳐주는 친절한 강의록·교재 형식으로 쓴다.
- 각 섹션은 최소 2개 이상의 충분한 문단으로 작성하고, 핵심 설명 섹션은 600자 이상 작성한다.
- 원본에 실제로 나온 사례, 고유명사, 수치, 발화의 순서를 빠뜨리지 않고 인과관계(원인 -> 메커니즘 -> 귀결)를 풀어 설명한다.
- 사례를 새로 만들지 않는다. 이해를 돕는 일상 비유가 필요하면 원본 사례와 별개의 교재 설명임을 밝히고 독자의 눈높이에서 풀어서 설명한다.
- 화자의 주장과 교재 작성자의 해석을 구분하고, 화자가 밝힌 전문성의 한계도 포함한다.
- 불릿 기호나 단문 목록만 이어 붙이지 말고, 완결된 문장과 문단 중심의 친절한 강의체 호흡으로 서술한다.
- 제3자 관찰자 어조("이 영상은 ~를 다룬다") 대신 독자에게 직접 질문을 던지며 시작하는 1:1 몰입 강의 호흡을 쓴다. 다만 매수·매도·추천·권유·투자 비중·손절처럼 투자 판단을 뜻하는 표현이 들어가는 문장은 반드시 "화자는 ~라고 주장한다"처럼 화자에게 출처를 귀속해 쓴다.
- 섹션 간 동일 내용/수치의 무한 반복을 엄격히 배제하고 각 섹션이 계단식으로 깊어지는 학습 빌드업(문제제기 -> 결론 -> 비유원리 -> 심층인과 -> 실전행동)을 구현한다.
- 3단계 학습 흐름 및 개념 풀이 우선: 수치를 단순 나열하지 않고 독자가 쉽게 이해할 수 있도록 배경 개념과 일상 의미를 먼저 풀어서 설명한다. '1단계 쉽게 이해하기 -> 2단계 깊이 있게 배우기 -> 3단계 적용하고 기억하기'의 학습 인지 흐름을 일관되게 유지한다.
- 보고서식 종결어미(~로 판단됨, ~로 사료됨)를 엄격히 배제하고, 독자에게 1:1 과외를 해주듯 부드럽고 친절한 경어체(~합니다, ~해볼 수 있습니다, ~라는 뜻입니다)로 술술 읽히는 가독성을 유지한다.

sections 배열에는 다음 제목을 사용한다:
{_SECTION_LIST_BLOCK}

sections 순서를 지킨다. 제목은 반드시 이 목록과 정확히 일치해야 한다.

출력 형식:
Return valid JSON with a top-level "sections" array.
Each section object: {{"title": str, "content": str}}.
"""


SECTION_GUIDES = {
    "한눈에 이해하기": "강의의 오프닝입니다. 영상 줄거리의 단순 나열을 엄격히 금지하고, 독자의 호기심을 여는 핵심 질문으로 시작하여 배울 내용과 결론을 3~5문장(최소 250자 이상)으로 명쾌하게 안내하세요.",
    "핵심 주장": "화자가 전달하려는 궁극적인 최종 핵심 결론 1~2개에만 집중하는 2개 문단(최소 200자 이상)입니다. 앞뒤 배경이나 세부 해설의 중복을 배제하고, 객관적 사실과 화자의 주관적 판단을 분리하여 명확히 서술하세요.",
    "내용을 쉽게 풀어 설명": "교재의 본체이자 핵심 강의 본문입니다. 전문 개념을 먼저 던지지 말고, 일상 비유와 생생한 상황 예시로 개념을 머릿속에 시각화한 뒤 원리와 핵심 데이터를 차례로 가르치세요. 경제는 인과 계산, 과학·기술은 작동 원리, 제품은 비교 조건과 실험, 운동/건강은 신체 동작과 자극 부위 원리, 인문·시사는 사건의 배경을 바탕으로 깊이 있게 가르치며 [MM:SS] 타임스탬프 앵커를 병기하세요(최소 700자 이상, 3개 이상의 상세 문단).",
    "핵심 논리": "앞선 본문의 사례를 다시 반복하지 마세요. 주장과 결과가 어떤 인과관계와 메커니즘으로 연결되는지 '원인 -> 작동 메커니즘 -> 귀결'의 논리 구조를 중심으로 최소 500자 이상 서술하고, 본문 말미에 핵심 인과관계를 한눈에 파악할 수 있는 요약 흐름(화살표 인과 구조)을 명확히 포함하세요.",
    "화자의 전망과 주장": "화자의 예측이나 추천·주장이 실현되거나 타당하기 위해 전제된 필수 조건(사용자의 생활 환경, 신체 조건, 기술적 전제 등)을 짚고, 어떤 조건이 어긋나면 결론이나 추천이 달라질 수 있는지 조건부로 서술하세요(최소 250자 이상). 원본 영상에 없는 엉뚱한 거시 시장 전망이나 다른 분야의 내용을 임의로 지어내지 마세요.",
    "핵심적으로 알아둘 것": "앞선 강의를 또 요약하지 마세요. 독자가 나중에 찾아볼 수 있는 지식 사전 역할을 하도록 영상 주제에 등장하는 핵심 용어의 직관적 정의, 핵심 공식/스펙/운동 부위, 규정·원칙의 정밀한 제약 조건만 단정하게 정리하세요(최소 250자 이상).",
    "한계와 생각할 점": "'어떤 상황에서는 이 방법이나 주장이 위험해지거나 맞지 않을까요?'를 현실적인 반례나 부작용을 들어 비판적 시각에서 짚어보는 2개 이상의 문단(최소 200자 이상)으로 서술하세요.",
    "검증 필요": "딱딱한 나열을 배제하고 과외 선생님이 학생에게 1:1로 짚어주듯 다정한 구어체 강의 톤(~해볼까요?, ~주의해야 해요)으로 외부 검증과 팩트체크 항목을 설명하세요. 화자가 제시한 핵심 수치, 제품 스펙, 역사적 사실, 해부학/운동 기준을 객관적 공식 기준과 대조하여 최소 2개 이상의 문단(최소 200자 이상)으로 서술하세요.",
    "복습": "단순 암기형 단답 퀴즈를 배제하고, 처음에 던진 질문으로 돌아와 선생님이 학생에게 말을 건네듯 생생한 구어체로 실전 응용 질문 2~3개를 제시한 뒤 '1. 실전 질문 -> 2. 선생님의 원리 해설과 쉬운 비유 -> 3. 실전 적용 시사점' 3단 일체형 구조로 서술하세요. 그리고 섹션 맨 마지막에는 전체 강의의 핵심 관통 원리를 명쾌하게 정리해 주는 '### [오늘 배운 내용, 1분 만에 정리해 볼까요?]' 요약과 독자가 자기 상황에 즉시 대입할 수 있는 '### [실전 행동 체크리스트 3원칙]' 블록을 반드시 작성하세요(최소 350자 이상).",
}


def build_single_section_prompt(
    section_id: str,
    title: str,
    channel: str,
    upload_date: str,
    video_id: str,
    classification: str,
    cleaned_transcript: str,
    understanding_map: dict | None = None,
) -> str:
    rules_text = _read_rules()
    prompt_block = _extract_prompt_block(rules_text)
    system_prompt = _build_system_prompt(rules_text, prompt_block)
    type_guide = _get_type_guide(classification)
    section_guide = SECTION_GUIDES.get(section_id, "충실한 분량의 한국어 문단으로 상세히 작성하세요.")

    map_block = ""
    if understanding_map and isinstance(understanding_map, dict):
        claims = understanding_map.get("claims", [])
        numbers = understanding_map.get("numbers", [])
        map_parts = []
        if claims:
            claims_str = "\n".join([f"- [{c.get('claim_id', 'C')}]: {c.get('claim', '')}" for c in claims[:5]])
            map_parts.append(f"공통 핵심 주장 목록 (섹션 간 일관성 유지):\n{claims_str}")
        if numbers:
            map_parts.append(f"공통 검증 수치 기준 (임의 변형 금지): {', '.join(numbers[:10])}")
        if map_parts:
            map_block = "\n[영상 공통 이해 지도 — 교재 전체 단일 기준]\n" + "\n\n".join(map_parts) + "\n"

    return f"""{system_prompt}

영상 유형 안내:
{type_guide}

원본 정보:
- 제목: {title}
- 채널: {channel}
- 게시일: {upload_date}
- 영상 ID: {video_id}
{map_block}
원본 근거 자료 (총 {len(cleaned_transcript)}자, 아래 전체를 사용):
{cleaned_transcript}

[작성 목표: '{section_id}' 단일 섹션 작성]
역할 및 분량 안내: {section_guide}

작성 규칙:
1. 반드시 '{section_id}' 1개 섹션의 내용만 생성하세요.
2. 역할 및 분량 안내를 엄격히 준수하여 풍부하게 서술하세요. 특히 '핵심 논리'나 '내용을 쉽게 풀어 설명' 섹션은 최소 500자~600자 이상의 깊이 있는 분석과 3개 이상의 상세 문단으로 길게 작성해야 하며 짧은 요약이나 개조식 목록으로 끝내지 마세요.
3. 원본 대본의 사실, 수치, 사례를 충실히 반영하되, 원본에 없는 내용을 절대 지어내지 마세요.
   자막의 구어체 표현("절반 가까이", "대폭", "상당히" 등)은 수치로 바꾸지 말고 그대로 사용하세요.
   예시 금지: 자막에 "절반 가까이 줄었다"가 있을 때 "약 50%" 또는 "60%"로 바꾸는 행위
   예시 허용: "화자는 피해가 절반 가까이 줄었다고 설명한다."
4. 원본 영상에 없는 엉뚱한 다른 영상의 주제(예: 가전 전력, 주담대, 심리학 등)나 거시 시장 전망을 임의로 섞거나 날조하지 마세요. 반드시 제공된 원본 근거 자료의 범위 내에서만 서술하세요.
5. 소제목 기호(###)나 강조용 별표(**)를 절대 사용하지 마세요. 일반 줄글 문단과 '1. 2. 3.' 순서 번호만 사용하세요.
6. '매수하라', '추천한다' 등 투자 권유 표현을 임의로 쓰지 말고, 화자의 발언일 경우 반드시 '화자는 ~라고 주장한다'처럼 출처를 귀속하세요.

출력 형식:
반드시 다음 JSON 형식만 단독 출력하세요:
{{"title": "{section_id}", "subtitle": "이 섹션의 내용을 친근하게 나타내는 강의형 부제목 또는 핵심 질문", "content": "해당 섹션의 상세한 한국어 본문 내용..."}}
"""


def get_system_prompt() -> str:
    rules_text = _read_rules()
    prompt_block = _extract_prompt_block(rules_text)
    return _build_system_prompt(rules_text, prompt_block)


def get_rule_version() -> str:
    rules_text = _read_rules()
    return _extract_rule_version(rules_text)
