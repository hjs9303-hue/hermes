#!/usr/bin/env python3
"""
textbook_verify.py — 검증·필터

단일 책임: LLM 결과의 형식·분량·투자 안전 검증만 담당한다.
"""

import re
from typing import Any, Dict

if __package__:
    from .textbook_prompt import TEXTBOOK_SECTIONS
else:
    from textbook_prompt import TEXTBOOK_SECTIONS


# ---------------------------------------------------------------------------
# 구어체 수치 매핑 (한국어 자막에서 숫자 대신 구어체로 표현하는 경우)
# key: 숫자 문자열, value: 자막에서 허용되는 구어체 표현 목록
# ---------------------------------------------------------------------------
_SPOKEN_NUMBER_ALIASES: Dict[str, list] = {
    "50": ["절반", "반"],
    "100": ["전체", "모두", "모든", "100%", "100 %"],
    "200": ["두 배", "두배", "2배"],
    "300": ["세 배", "세배", "3배"],
    "10": ["열", "10여"],
    "20": ["스물", "이십"],
    "30": ["서른", "삼십"],
}

_KOREAN_UNIT_MULTIPLIERS = {
    "조": 1_000_000_000_000,
    "억": 100_000_000,
    "만": 10_000,
    "천": 1_000,
}


def _number_in_transcript(num_str: str, transcript: str) -> bool:
    """수치가 자막에서 근거를 갖는지 확인한다."""
    # 원문 그대로 있으면 통과
    if num_str in transcript:
        return True
    # 쉼표 제거 버전 확인 (자막과 수치 양쪽 모두 쉼표 정규화)
    transcript_no_commas = transcript.replace(",", "")
    num_clean = num_str.replace(",", "")
    if num_clean in transcript or num_clean in transcript_no_commas:
        return True
    # 퍼센트 붙은 버전 양방향 확인
    bare = num_clean.rstrip("%")
    if (
        bare in transcript
        or bare in transcript_no_commas
        or bare + "%" in transcript
        or bare + "%" in transcript_no_commas
        or bare + " %" in transcript
        or bare + " %" in transcript_no_commas
    ):
        return True
    # 구어체 매핑 확인
    for spoken in _SPOKEN_NUMBER_ALIASES.get(bare, []):
        if spoken in transcript:
            return True
    # 자막 내 한글 수치 단위 결합 형태 확인 (예: 6000 -> 6천, 6000만 -> 6천만)
    try:
        val = float(bare)
        for unit_str, mult in _KOREAN_UNIT_MULTIPLIERS.items():
            if val >= mult and (val % mult == 0):
                short_num = int(val // mult)
                if f"{short_num}{unit_str}" in transcript or f"{short_num} {unit_str}" in transcript:
                    return True
            elif mult > val >= (mult / 10):
                short_num = val / mult
                short_str = f"{short_num:g}"
                if f"{short_str}{unit_str}" in transcript or f"{short_str} {unit_str}" in transcript:
                    return True
    except (ValueError, ZeroDivisionError):
        pass
    return False


def _is_neutral_number(num_val: float, raw_num: str) -> bool:
    """연도·목록번호·날짜처럼 사실 주장과 무관한 중립적 숫자이면 True."""
    # 연도
    if 1900 <= num_val <= 2099:
        return True
    # 1~9: 퍼센트 아닌 단순 순번·개수
    if 1 <= num_val <= 9 and "%" not in raw_num:
        return True
    # 10~31: 날짜·일수 범위 (퍼센트 아닐 때)
    if 10 <= num_val <= 31 and "%" not in raw_num:
        return True
    return False


_CANONICAL_SECTION_ALIASES = {
    "한눈에 이해하기": ["한눈에 이해하기", "오늘은 무엇을 배울까요?", "강의 시작"],
    "핵심 주장": ["핵심 주장", "이 영상이 전하려는 핵심 이야기", "화자의 핵심 메시지"],
    "내용을 쉽게 풀어 설명": ["내용을 쉽게 풀어 설명", "같은 3억 대출, 왜 내는 돈이 다를까요?", "선생님의 핵심 강의"],
    "핵심 논리": ["핵심 논리", "왜 이런 차이가 생기는 걸까요?", "원인과 결과"],
    "화자의 전망과 주장": ["화자의 전망과 주장", "5년 뒤 갈아타기, 정말 유리할까요?", "앞으로의 전망과 전략"],
    "핵심적으로 알아둘 것": ["핵심적으로 알아둘 것", "이것만은 꼭 기억하세요", "기억할 지식 사전"],
    "한계와 생각할 점": ["한계와 생각할 점", "이런 상황에서는 오히려 위험해요", "현실에서 주의할 점"],
    "검증 필요": ["검증 필요", "영상 속 숫자와 조건, 정말 맞을까요?", "선생님과 함께 사실 확인"],
    "복습": ["복습", "이제 내 상황에 적용해 볼까요?", "강의 마무리와 실전 적용"],
}


def _canonicalize_title(raw_title: str) -> str:
    """원시 섹션 제목(강의형 또는 별칭 포함)을 9대 정본 섹션명으로 매핑한다."""
    t = raw_title.strip()
    # 1. 완전 일치 또는 접두/괄호 일치 ("한눈에 이해하기 (오늘은 무엇을 배울까요?)")
    for canon in TEXTBOOK_SECTIONS:
        if t == canon or t.startswith(f"{canon} (") or t.startswith(f"{canon}:") or t.startswith(f"{canon} -"):
            return canon
        if f"({canon})" in t:
            return canon
    # 2. 강의형 추천 별칭 매핑
    for canon, aliases in _CANONICAL_SECTION_ALIASES.items():
        if any(t.startswith(a) for a in aliases):
            return canon
        if canon in t:
            return canon
    return t


def verify_result(
    video_id: str,
    result: Dict[str, Any],
    transcript: str,
    classification: str,
) -> str:
    sections = result.get("sections", [])
    if not isinstance(sections, list) or len(sections) == 0:
        return "섹션이 생성되지 않았습니다."

    required_sections = set(TEXTBOOK_SECTIONS)
    raw_titles = [sec.get("title", "").strip() for sec in sections if isinstance(sec, dict)]
    canonical_titles = [_canonicalize_title(rt) for rt in raw_titles]

    missing = required_sections - set(canonical_titles)
    if missing:
        return f"필수 섹션이 누락되었습니다: {sorted(missing)}"
    if canonical_titles[:len(TEXTBOOK_SECTIONS)] != TEXTBOOK_SECTIONS:
        return "필수 섹션 순서가 규칙과 다릅니다."
    if len(canonical_titles) != len(TEXTBOOK_SECTIONS):
        return "허용되지 않은 추가 섹션이 포함되었습니다."

    min_content_len = 120
    total_content_len = 0
    for idx, sec in enumerate(sections):
        title = _canonicalize_title(sec.get("title", "").strip())
        content = sec.get("content", "").strip()
        if len(content) < min_content_len:
            return f"섹션 '{title}'의 내용이 너무 짧습니다. ({len(content)}자)"
        total_content_len += len(content)

    # 짧은 요약문이 통과하지 못하도록 하되(Rule 4),
    # 과도한 길이 요구로 인한 실패를 방지하기 위해 상한선을 4500자로 완화한다.
    minimum_total = max(1800, min(4500, int(len(transcript) * 0.25)))
    if total_content_len < minimum_total:
        return f"전체 설명 분량이 부족합니다. ({total_content_len}자, 최소 {minimum_total}자)"

    for key_title in ("내용을 쉽게 풀어 설명", "핵심 논리"):
        content = next(
            (sec.get("content", "") for sec in sections if _canonicalize_title(sec.get("title", "").strip()) == key_title),
            ""
        )
        if len(content.strip()) < 400:
            return f"핵심 섹션 '{key_title}'의 설명이 부족합니다. ({len(content.strip())}자)"

    investment_keywords = [
        "매수하라",
        "매도하라",
        "권장한다",
        "추천한다",
        "투자 비중",
        "포트폴리오 구성",
        "사야 한다",
        "팔아야 한다",
        "들어가라",
        "나가라",
        "매수 추천",
        "매도 추천",
    ]
    for sec in sections:
        raw_title = sec.get("title", "").strip()
        title = _canonicalize_title(raw_title)
        content = sec.get("content", "").strip()

        # 출처 미귀속 투자 권유 표현 감지 ('검증 필요' 섹션은 팩트체크 메타 항목이므로 조사/대조 문맥 허용)
        for sentence in re.split(r"(?<=[.!?。])|\n", content):
            if any(kw in sentence for kw in investment_keywords):
                has_source = any(source in sentence for source in ("화자", "원본", "영상"))
                is_meta_check = title == "검증 필요" and any(m in sentence for m in ("검증 대상", "항목", "대조", "확인", "vs"))
                if not has_source and not is_meta_check:
                    return (
                        f"섹션 '{title}'에 출처 미귀속 투자 판단 표현이 감지되었습니다. "
                        f"해당 문장에 '화자는 ~라고 주장한다' 형태로 출처를 명시하세요."
                    )

        # 영상에 없는 수치를 사실처럼 보강하지 않도록 확인
        # (단, '내용을 쉽게 풀어 설명'의 이해 돕기용 가정/비교 계산 예시나 '핵심적으로 알아둘 것', '검증 필요'의 대조 기준값/산식은 허용)
        # figure 태그 안의 이미지 파일명/타임스탬프 등 기술 메타데이터는 숫자 검사 대상에서 제외
        if title not in ("내용을 쉽게 풀어 설명", "핵심적으로 알아둘 것", "검증 필요", "복습"):
            clean_content = re.sub(r"<figure[\s\S]*?</figure>", "", content)
            clean_content = re.sub(r"\[\d{1,2}:\d{2}\]", "", clean_content)
            for raw_num in re.findall(r"(?<![.\w])\d[\d,]*(?:\.\d+)?%?", clean_content):
                num_bare = raw_num.replace(",", "").rstrip("%")
                try:
                    num_val = float(num_bare)
                except ValueError:
                    continue
                if _is_neutral_number(num_val, raw_num):
                    continue
                if not _number_in_transcript(raw_num, transcript):
                    return (
                        f"섹션 '{title}'에 원본 자막에서 확인되지 않는 수치가 있습니다: {raw_num}. "
                        f"자막의 구어체 표현(예: '절반 가까이', '대폭' 등)을 그대로 사용하세요."
                    )

        # 화자와 AI 목소리 혼동 차단 (AI가 1인칭으로 화자 행세를 하거나 '제가 직접' 등을 쓰는 현상 감지)
        first_person_patterns = [
            r"(?:제가|저의|제가\s*직접)\s*(?:경험|살아보니|느껴보니|선택한|결정한|퇴사한|이주한)",
            r"(?:제가|저의)\s*(?:분석해\s*보니|살펴본\s*결과|생각하기에)",
        ]
        for fp_pat in first_person_patterns:
            if re.search(fp_pat, content):
                return (
                    f"섹션 '{title}'에 화자와 AI의 목소리가 혼동된 1인칭 표현이 감지되었습니다. "
                    f"교재 작성자가 화자 행세를 하지 말고, 반드시 '화자는 ~를 경험하며', '화자의 선택에 따르면'으로 객관 귀속하세요."
                )

        # 인물 심리/동기 자의적 단정 차단 (화자 발언 근거 없는 심리전/기선제압 단정 감지)
        motive_patterns = [
            r"전형적인\s*(?:기선\s*제압|심리전|노림수|꼼수|쇼|보여주기식)",
            r"(?:의도적으로|일부러)\s*(?:굴욕을\s*주기|망신을\s*주기|기선\s*제압)",
        ]
        for pat in motive_patterns:
            if re.search(pat, content):
                if not any(src in content for src in ("화자는", "화자의 해석", "영상에서는", "화자에 따르면")):
                    return (
                        f"섹션 '{title}'에 근거 없는 인물 동기·심리 단정 표현이 포함되어 있습니다. "
                        f"화자의 개인적 해석이라면 반드시 '화자는 ~라고 해석한다'로 귀속하세요."
                    )

        # 6번 섹션 용어 정의 모순 감지 ('적국 조항/적전국 조항' vs '안보리 거부권' 등 왜곡 방어)
        if title == "핵심적으로 알아둘 것":
            if "적국" in content or "적전국" in content:
                if "거부권" in content or "안전보장이사회" in content or "상임이사국" in content:
                    return (
                        f"섹션 '{title}'에 잘못된 용어 정의가 감지되었습니다: "
                        f"유엔 헌장의 '적국 조항'과 안보리 상임이사국의 '거부권'은 서로 다른 제도입니다. 정의를 분리하여 정확히 기술하세요."
                    )

        # 정책 대출 조건 과도한 단순화 및 무조건적 일반화 방어
        if any(term in content for term in ("보금자리론", "디딤돌대출", "체증식")):
            if re.search(r"만\s*40세\s*미만(?:이면|은)\s*(?:무조건|누구나|모두|언제나|선택할\s*수\s*있|가능하)", content):
                return (
                    f"섹션 '{title}'에 정책 금융 조건의 과도한 단순화가 감지되었습니다. "
                    f"체증식 상환은 만기, 고정금리 여부, 소득 및 주택 가격 등 세부 요건이 수반되므로 일반화하지 마세요."
                )

        # 금융/의사결정 단정 방어 (무조건 정답이라거나 은퇴 시 빚 전액 소멸 같은 왜곡 방어)
        if re.search(r"(?:체증식이|원금균등이)\s*(?:무조건\s*정답|반드시\s*정답|유일한\s*정답|뒤도\s*돌아보지\s*말고)", content):
            return (
                f"섹션 '{title}'에 특정 상환 방식을 무조건적인 정답으로 단정하는 표현이 감지되었습니다. "
                f"학습자가 스스로 조건(소득, 보유 기간, 금리 등)에 따라 유불리를 판단할 수 있도록 객관적 장단점으로 서술하세요."
            )
        if re.search(r"(?:5년\s*갚으면|5년\s*상환하면)\s*(?:남은\s*원금이\s*없|빚이\s*다\s*사라|원금을\s*다\s*털)", content):
            return (
                f"섹션 '{title}'에 5년 상환 시 원금이 모두 사라진다는 취지의 사실 왜곡이 감지되었습니다. "
                f"30년 만기 원금균등도 5년 상환 후 거액의 원금 잔액이 남는다는 점을 정확히 기술하세요."
            )

        # 미검증 금융 계산/총이자 확정 단정 방어 (상환표나 전제 조건 없는 기하급수적 단정 방어)
        if "체증식" in content:
            for sent in re.split(r"(?<=[.!?])|\n", content):
                if re.search(r"기하급수적으로\s*(?:폭증|증가|늘어)", sent):
                    if not any(src in sent for src in ("화자는", "화자의 표현", "일반적인 우려")):
                        return (
                            f"섹션 '{title}'에 체증식 상환액 증가에 대한 과도한 단정적 표현이 감지되었습니다: '{sent.strip()[:60]}'. "
                            f"실제 상환 조건과 전제를 함께 서술하거나 '화자는 ~라고 표현한다'로 귀속하세요."
                        )

        # 가전/제품 비교 영상에서 소비전력(W)과 전력량(Wh) 단위 오표기 감지
        # (예: "전력 소비량이 180~200W 수준", "전력 소비량 180~200W" 등 -> Wh 또는 전력량이어야 함)
        if any(term in content for term in ("에어프라이어", "가전", "전자레인지", "인덕션")):
            if re.search(r"(?:180\s*~\s*200|180에서\s*200)\s*W(?![hH])", content):
                # 15분간 조리 시 사용 전력량은 180~200Wh임
                if "전력량" in content or "전기 사용량" in content or "소비량" in content:
                    return (
                        f"섹션 '{title}'에 공학 단위 오류가 감지되었습니다: "
                        f"15분간 사용한 전기 사용량/전력량은 순간 출력인 'W'가 아니라 누적 전력량인 'Wh'로 표기해야 합니다."
                    )

        # 제품 리뷰 영상에서 원본 자막에 없는 거시 시장 전망 날조 차단
        if any(term in transcript for term in ("노써치", "에어프라이어", "직접 사서 비교")) and title == "화자의 전망과 주장":
            if any(term in content for term in ("시장이 2024년까지", "시장 성장", "시장 규모", "연평균 성장률", "글로벌 시장")):
                if not any(term in transcript for term in ("2024년까지 성장", "시장 성장", "시장 규모")):
                    return (
                        f"섹션 '{title}'에 원본 자막에 없는 거시 시장 전망이 날조되었습니다. "
                        f"제품 리뷰 영상에서는 시장 전망이 아닌 화자의 제품 선택 기준과 사용 시나리오를 조건부로 서술하세요."
                    )

        # 원본 영상 미제공 자백 및 허위 작성 감지
        # (예: "원본 자막이 제공되지 않아", "자막이 없으므로", "제공된 자료는 구글 오류" 등)
        transcript_confession_patterns = [
            r"원본\s*자막이\s*(?:제공되지|확인되지|없|불충분)",
            r"자막이나\s*대본이\s*없(?:어|으므로|기\s*때문에)",
            r"제공된\s*자료는\s*(?:구글\s*오류|오류\s*메시지|에러\s*페이지)",
            r"실제\s*영상의\s*자막이나\s*대본이\s*없",
        ]
        for c_pat in transcript_confession_patterns:
            if re.search(c_pat, content):
                return (
                    f"섹션 '{title}'에 원본 자막 부재 자백 문구가 감지되었습니다: "
                    f"신뢰할 수 있는 원본 자막이 확보되지 않은 상태에서 작성된 교재는 발행할 수 없습니다."
                )

        # Google 자동화 차단 및 검색 에러 문구 본문 유입 차단
        google_bot_error_patterns = [
            r"GoogleSorry",
            r"automated queries",
            r"To protect our users",
            r"unusual traffic",
            r"See Google Help",
        ]
        for g_pat in google_bot_error_patterns:
            if re.search(g_pat, content, re.IGNORECASE):
                return (
                    f"섹션 '{title}'에 Google 자동화 요청 차단 오류 페이지 내용이 유입되었습니다."
                )

        # 타 주제(가전 전력 등) 내용 혼입 차단: 영상 자막에 전혀 없는 가전 전력 내용이 운동/역사/인문 교재에 등장하는 경우
        if not any(kw in transcript for kw in ("전력", "소비전력", "와트", "가전", "에어프라이어", "전기")):
            if any(term in content for term in ("소비전력", "사용 전력량", "와트(W)", "와트시(Wh)", "에너지 효율 등급")):
                return (
                    f"섹션 '{title}'에 원본 자막과 무관한 타 주제(가전 전력 규정 등)의 내용이 혼입되었습니다."
                )

        # P0 결함 차단: LLM JSON 파싱 잔재 및 키/구조체 본문 유출 감지
        json_leak_patterns = [
            r'[{}"\]\[]\s*,\s*[{"]',
            r'"title"\s*:\s*"',
            r'"content"\s*:\s*"',
            r'"sections"\s*:\s*\[',
            r'}\s*,\s*{\s*"title"',
        ]
        for j_pat in json_leak_patterns:
            if re.search(j_pat, content):
                return (
                    f"섹션 '{title}'에 LLM JSON 구조화 데이터가 본문으로 유출되었습니다. "
                    f"파싱 오류 또는 잘린 JSON 조각이 없는 순수 본문이어야 합니다."
                )

        if "####" in content:
            return f"섹션 '{title}'에 과도한 마크다운 헤더(####)가 포함되어 있습니다."

    # 섹션 간 문장 복제/중복 검사 (섹션 간 문장이 40% 이상 동일하게 복사된 경우 차단)
    for i in range(len(sections)):
        t1 = sections[i].get("title", "").strip()
        c1 = sections[i].get("content", "").strip()
        sents1 = set(s.strip() for s in re.split(r"[.!?\n]+", c1) if len(s.strip()) > 25)
        if not sents1:
            continue
        for j in range(i + 1, len(sections)):
            t2 = sections[j].get("title", "").strip()
            c2 = sections[j].get("content", "").strip()
            sents2 = set(s.strip() for s in re.split(r"[.!?\n]+", c2) if len(s.strip()) > 25)
            if not sents2:
                continue
            common = sents1 & sents2
            overlap = len(common) / min(len(sents1), len(sents2))
            if overlap >= 0.4:
                return (
                    f"섹션 '{t1}'과 '{t2}' 사이에 동일한 문장이나 내용이 과도하게 중복되었습니다 ({int(overlap*100)}%). "
                    f"교재 3.1 원칙에 따라 각 섹션 고유의 학습 목적에 맞춰 독립적으로 서술하세요."
                )

    return ""
