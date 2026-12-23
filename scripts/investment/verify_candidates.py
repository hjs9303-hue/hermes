#!/usr/bin/env python3
"""
투자자료 지식 승격 검증기 v2
- 3등급: 검증됨 / 부분 지식 / 정보 부족
- 4가지 결함 수정: target/sl 동일, 의향 표현, 의미 중복, 방향성 검사
"""
import re, json
from datetime import datetime, timezone

# ─── 검증 규칙 ───

ENTRY_KEYWORDS = ['진입', '매수', '롱', '숏', '추가매수', '물타기', '포지션 개시']
EXIT_KEYWORDS = ['청산', '익절', '손절', '전량', '포지션 종료', '수익 실현']
WATCH_KEYWORDS = ['관망', '대기', '보류', '관찰']
ENTRY_FORBIDDEN = ['익절', '청산', '손절', '관망', '대기', '보류']
# 실제 실행이 아닌 의향·계획 표현
INTENTION_KEYWORDS = ['고려', '생각', '예정', '가능', '검토', '예상', '계획', '시도', '시도해볼', '생각중', '고려중', '진입해볼']
TARGET_CURRENT_KEYWORDS = ['현재', '현 구간', '현재가', '지금', '현재 가격']


def classify_action(text: str) -> str | None:
    """실제 행동 분류 (엄격)"""
    text_lower = text.lower()
    # 의향·계획 표현은 관망
    if any(kw in text_lower for kw in WATCH_KEYWORDS):
        return '관망'
    if any(kw in text_lower for kw in INTENTION_KEYWORDS):
        return '관망'
    if any(kw in text_lower for kw in EXIT_KEYWORDS):
        if '익절' in text_lower:
            return '익절'
        if '손절' in text_lower:
            return '손절'
        return '청산'
    if any(kw in text_lower for kw in ENTRY_KEYWORDS):
        return '진입'
    return None


def validate_entry(entry_text: str) -> tuple[bool, str]:
    """entry 검증: 실제 실행 진입인지 확인"""
    if not entry_text or entry_text == '확인 불가':
        return False, '진입 없음'
    for forbidden in ENTRY_FORBIDDEN:
        if forbidden in entry_text.lower():
            return False, f'진입에 금지어 포함: {forbidden}'
    # 의향·계획 표현이 있으면 진입이 아님
    for intention in INTENTION_KEYWORDS:
        if intention in entry_text.lower():
            return False, f'진입이 의향/계획 표현임: {intention}'
    if not any(kw in entry_text.lower() for kw in ENTRY_KEYWORDS):
        return False, '진입 키워드 없음'
    return True, '진입 키워드 확인'


def validate_stop_loss(sl_text: str) -> tuple[bool, str]:
    """stop_loss 검증: 구체적이어야 함"""
    if not sl_text or sl_text == '확인 불가':
        return False, '손절 없음'
    has_price = bool(re.search(r'\d+[Kk%]|[\d,]+달러|[\d,]+원|%', sl_text))
    if has_price:
        return True, '구체적 가격/퍼센트 포함'
    if '손절' in sl_text or 'stop' in sl_text.lower():
        return True, '손절 키워드 포함'
    return False, '손절이 추정임'


def validate_target(target_text: str) -> tuple[bool, str]:
    """target 검증: 구체적이어야 함"""
    if not target_text or target_text == '확인 불가':
        return False, '목표 없음'
    for kw in TARGET_CURRENT_KEYWORDS:
        if kw in target_text:
            return False, f'목표가 현재 가격 표현임: {kw}'
    has_price = bool(re.search(r'\d+[Kk%]|[\d,]+달러|[\d,]+원|%', target_text))
    if has_price:
        return True, '구체적 가격/퍼센트 포함'
    if '목표' in target_text or 'target' in target_text.lower():
        return True, '목표 키워드 포함'
    return False, '목표가 추정임'


def validate_target_sl_not_equal(target_text: str, sl_text: str) -> tuple[bool, str]:
    """target과 stop_loss가 다른 값인지 확인"""
    if not target_text or target_text == '확인 불가':
        return True, '목표 없음 — 동일성 검사 생략'
    if not sl_text or sl_text == '확인 불가':
        return True, '손절 없음 — 동일성 검사 생략'
    target_nums = re.findall(r'[\d,]+[Kk]?', target_text)
    sl_nums = re.findall(r'[\d,]+[Kk]?', sl_text)
    if target_nums and sl_nums:
        if target_nums[0] == sl_nums[0]:
            return False, f'목표와 손절이 동일한 값: {target_nums[0]}'
    return True, '목표와 손절이 다른 값'


def validate_direction(entry_text: str, target_text: str, sl_text: str) -> tuple[bool, str]:
    """롱/숏 방향성 검증"""
    if not entry_text or entry_text == '확인 불가':
        return True, '진입 없음 — 방향성 검사 생략'
    if not target_text or target_text == '확인 불가':
        return True, '목표 없음 — 방향성 검사 생략'
    if not sl_text or sl_text == '확인 불가':
        return True, '손절 없음 — 방향성 검사 생략'

    def extract_prices(text: str) -> list[float]:
        prices = []
        for m in re.finditer(r'([\d,]+)([Kk]?)', text):
            num_str = m.group(1).replace(",", "").strip()
            if not num_str:
                continue
            try:
                num = float(num_str)
            except ValueError:
                continue
            suffix = m.group(2)
            if suffix in ('K', 'k'):
                num *= 1000
            prices.append(num)
        return prices

    entry_prices = extract_prices(entry_text)
    target_prices = extract_prices(target_text)
    sl_prices = extract_prices(sl_text)

    if not entry_prices or not target_prices or not sl_prices:
        return True, '가격을 숫자로 추출할 수 없음 — 방향성 검사 생략'

    entry_price = entry_prices[0]
    target_price = target_prices[0]
    sl_price = sl_prices[0]

    is_long = any(kw in entry_text.lower() for kw in ['롱', 'long', '매수'])
    is_short = any(kw in entry_text.lower() for kw in ['숏', 'short', '공매도'])

    if is_long:
        if target_price <= entry_price:
            return False, f'롱인데 목표({target_price}) <= 진입({entry_price})'
        if sl_price >= entry_price:
            return False, f'롱인데 손절({sl_price}) >= 진입({entry_price})'
    elif is_short:
        if target_price >= entry_price:
            return False, f'숏인데 목표({target_price}) >= 진입({entry_price})'
        if sl_price <= entry_price:
            return False, f'숏인데 손절({sl_price}) <= 진입({entry_price})'

    return True, '롱/숏 방향성 논리적 일치'


def validate_condition_invalidation(condition: str, invalidation: str) -> tuple[bool, str]:
    """condition과 invalidation이 서로 다른지 확인"""
    if not condition or condition == '확인 불가':
        return False, '조건 없음'
    if not invalidation or invalidation == '확인 불가':
        return False, '무효화 없음'
    # 정확히 동일하면 탈락
    if condition.strip() == invalidation.strip():
        return False, '조건과 무효화가 동일'
    # 의미적 중복: 단어 집합 유사도 70% 이상이면 탈락
    cond_words = set(condition.split())
    inv_words = set(invalidation.split())
    if len(cond_words) > 0 and len(inv_words) > 0:
        overlap = len(cond_words & inv_words) / max(len(cond_words | inv_words), 1)
        if overlap > 0.7:
            return False, f'조건과 무효화가 의미적으로 중복됨 (유사도 {overlap:.0%})'
    return True, '조건과 무효화가 다름'


def count_filled_fields(tm: dict) -> int:
    """7개 항목 중 구체적으로 채워진 수 계산"""
    fields = ['condition', 'observation', 'confirmation', 'entry', 'stop_loss', 'target', 'invalidation']
    count = 0
    for f in fields:
        val = tm.get(f, '')
        if val and val.strip() and val != '확인 불가':
            count += 1
    return count


def verify_candidate(definition: str, action_text: str | None = None) -> dict:
    """후보 검증 (v2)
    입력 계약:
      - definition: 관찰/해석/매매법후보 JSON이 포함된 원본 문자열
      - action_text: 실제 행동 문자열. 생략 또는 None이면 definition에서
        추출한 entry만을 행동 판정에 사용한다. 전체 JSON을 넘겨도 무시한다.
    """
    result = {
        '등급': '정보 부족',
        '행동': None,
        '채운_항목': 0,
        '통과': [],
        '실패': [],
        '이유': '',
    }

    observed_match = re.search(r'관찰:\s*(.+?)(?:\n해석:|$)', definition, re.DOTALL)
    interp_match = re.search(r'해석:\s*(.+?)(?:\n매매법 후보:|$)', definition, re.DOTALL)
    tm_match = re.search(r'매매법 후보:\s*(\{.*\})', definition, re.DOTALL)

    observed_text = observed_match.group(1).strip() if observed_match else ''
    interp_text = interp_match.group(1).strip() if interp_match else ''
    tm = {}
    if tm_match:
        try:
            tm = json.loads(tm_match.group(1))
        except Exception:
            pass

    filled = count_filled_fields(tm)
    result['채운_항목'] = filled

    # 원본 증거
    result['통과'].append('원본 증거 존재')

    # 관찰 사실
    if len(observed_text) > 10:
        result['통과'].append('관찰 사실 있음')
    else:
        result['실패'].append('관찰 사실 없음')

    # 작성자 해석
    if len(interp_text) > 10:
        result['통과'].append('작성자 해석 있음')
    else:
        result['실패'].append('작성자 해석 없음')

    # 7항목 충족
    if filled >= 4:
        result['통과'].append(f'7항목 중 {filled}개 채워짐')
    else:
        result['실패'].append(f'7항목 중 {filled}개만 채워짐')

    # 행동 분류: 전체 JSON이 넘어와도 entry만 사용
    entry_for_action = (action_text or '').strip()
    if entry_for_action.startswith('{'):
        entry_for_action = tm.get('entry', '') or ''
    action = classify_action(entry_for_action)
    result['행동'] = action

    if action == '진입':
        result['통과'].append('행동: 진입')
    elif action == '익절':
        result['실패'].append('행동이 익절임 (진입 아님)')
    elif action == '관망':
        result['실패'].append('행동이 관망/의향임')
    elif action == '청산':
        result['실패'].append('행동이 청산임 (진입 아님)')
    elif action == '손절':
        result['실패'].append('행동이 손절임 (진입 아님)')
    else:
        result['실패'].append('행동이 명확하지 않음')

    # entry 검증 (의향 표현 필터링 추가)
    entry_ok, entry_reason = validate_entry(tm.get('entry', ''))
    if entry_ok:
        result['통과'].append(entry_reason)
    else:
        result['실패'].append(entry_reason)

    # stop_loss 검증
    sl_ok, sl_reason = validate_stop_loss(tm.get('stop_loss', ''))
    if sl_ok:
        result['통과'].append(sl_reason)
    else:
        result['실패'].append(sl_reason)

    # target 검증
    target_ok, target_reason = validate_target(tm.get('target', ''))
    if target_ok:
        result['통과'].append(target_reason)
    else:
        result['실패'].append(target_reason)

    # target과 stop_loss 동일성 검사 (신규)
    tsl_ok, tsl_reason = validate_target_sl_not_equal(tm.get('target', ''), tm.get('stop_loss', ''))
    if tsl_ok:
        result['통과'].append(tsl_reason)
    else:
        result['실패'].append(tsl_reason)

    # 방향성 검사 (신규)
    dir_ok, dir_reason = validate_direction(tm.get('entry', ''), tm.get('target', ''), tm.get('stop_loss', ''))
    if dir_ok:
        result['통과'].append(dir_reason)
    else:
        result['실패'].append(dir_reason)

    # condition/invalidation 검증 (의미 중복 검사 추가)
    ci_ok, ci_reason = validate_condition_invalidation(tm.get('condition', ''), tm.get('invalidation', ''))
    if ci_ok:
        result['통과'].append(ci_reason)
    else:
        result['실패'].append(ci_reason)

    # 3등급 종합 판정
    critical_failures = [f for f in result['실패'] if any(kw in f for kw in [
        '행동이', '진입에', '손절 없음', '목표 없음', '조건 없음', '무효화 없음',
        '동일한 값', '방향성', '중복됨', '의향/계획'
    ])]

    if len(critical_failures) == 0 and filled >= 5 and action == '진입':
        result['등급'] = '검증됨'
        result['이유'] = '진입 행동 명확, 7항목 충분, 구체적 기준, 방향성 일치'
    elif len(observed_text) > 10 and len(interp_text) > 10 and filled >= 2:
        result['등급'] = '부분 지식'
        result['이유'] = f'관찰/해석 명확, 7항목 중 {filled}개 채워짐, 일부 기준 미충족'
    else:
        result['등급'] = '정보 부족'
        result['이유'] = '관찰/해석 없음 또는 항목 미충족'

    return result


def verify_all(candidates: list[dict]) -> None:
    print('\n' + '='*80)
    print('후보 검증 결과 v2')
    print('='*80)

    stats = {'검증됨': 0, '부분 지식': 0, '정보 부족': 0}

    for idx, c in enumerate(candidates):
        r = verify_candidate(c.get("definition", ""), c.get("definition", ""))
        stats[r['등급']] = stats.get(r['등급'], 0) + 1

        concept_name_display = c.get('name', '')[:60]
        print(f"\n--- {c.get('concept_id', '?')[:30]}... ---")
        print(f"name: {concept_name_display}")
        print(f"등급: {r['등급']}")
        print(f"행동: {r['행동']}")
        print(f"채운 항목: {r['채운_항목']}/7")
        print(f"이유: {r['이유']}")
        print(f"통과: {', '.join(r['통과'][:5])}")
        print(f"실패: {', '.join(r['실패'][:5])}")

    print('\n' + '='*80)
    print('요약')
    print('='*80)
    for level in ['검증됨', '부분 지식', '정보 부족']:
        count = stats.get(level, 0)
        print(f"  {level}: {count}")
    print(f"  전체: {len(candidates)}")


if __name__ == '__main__':
    candidates = [
        {
            'concept_id': 'CON-44bc61f931b5562b',
            'name': '[관찰 후보] Long position openBTC 4H 기준 이평선 정배열',
            'definition': '[관찰 후보]\n상태: 검증됨\n관찰: 캔들: 상승 추세 지속 중, 20 EMA 터치, 단기 고점 조정, 거래량: 매수세가 들어오는 흐름, 이동평균선: 정배열 된 상태, 지지/저항: 82.8K 테스트, 추세선: 상승 추세, 패턴: 반등 발생\n해석: 작성자는 현재 롱 포지션을 잡아볼 것을 제안하고 있습니다. 단기적으로 해당 구간에서 매수세가 들어오는 흐름이 많기 때문입니다. 또한, 반등 발생하여 82.8K 테스트 하는 모습을 보인다면 숏 스위칭까지 고려 중입니다.\n매매법 후보: {"condition": "캔들 상승 추세 지속 중, 20 EMA 터치, 단기 고점 조정", "observation": "거래량: 매수세가 들어오는 흐름", "confirmation": "지지/저항: 82.8K 테스트", "entry": "롱 포지션", "stop_loss": "82.8K", "target": "82.8K", "invalidation": "반등 발생"}\n검증: 진입 행동 명확, 7항목 충분, 구체적 기준',
            'quality': {'source': 'nas_investment_chart_pipeline', 'status': '검증됨', 'confidence': 0.7},
            'tags': ['chart', 'trading_method', 'investment', 'candidate', 'mixed', 'nvidia'],
            'source_chunks': [{'document_id': 'message425', 'chunk_id': 'obs-message425', 'source_type': 'telegram_chatexport', 'source_id': 'message425'}],
            'relations': [{'relation_type': 'analyzes_asset', 'target_id': 'CON-9079681e3da82fad'}],
        },
        {
            'concept_id': 'CON-0efb0d67eee3b051',
            'name': '[관찰 후보] Short Position Open.BTC 다시 빗각 저항 구간 도달',
            'definition': '[관찰 후보]\n상태: 검증됨\n관찰: 캔들: 상승 추세, 거래량: 상승 추세, 이동평균선: 상승 추세, 지지/저항: 69.5K, 추세선: 상승 추세, 패턴: 상승 추세\n해석: BTC가 69.5K까지 상승 추세를 유지하고 있으며, 이전 관점과 동일하게 숏 포지션 진입을 고려하고 있습니다.\n매매법 후보: {"condition": "BTC가 69.5K까지 상승 추세를 유지하고 있으며, 이전 관점과 동일하게 숏 포지션 진입을 고려하고 있습니다.", "observation": "캔들, 거래량, 이동평균선, 지지/저항, 추세선, 패턴", "confirmation": "BTC가 69.5K까지 상승 추세를 유지하고 있으며, 이전 관점과 동일하게 숏 포지션 진입을 고려하고 있습니다.", "entry": "숏 포지션 진입", "stop_loss": "69.5K", "target": "69.5K", "invalidation": "BTC가 69.5K까지 상승 추세를 유지하지 못할 경우"}\n검증: 진입 행동 명확, 7항목 충분, 구체적 기준',
            'quality': {'source': 'nas_investment_chart_pipeline', 'status': '검증됨', 'confidence': 0.7},
            'tags': ['chart', 'trading_method', 'investment', 'candidate', 'mixed', 'nvidia'],
            'source_chunks': [{'document_id': 'message450', 'chunk_id': 'obs-message450', 'source_type': 'telegram_chatexport', 'source_id': 'message450'}],
            'relations': [{'relation_type': 'analyzes_asset', 'target_id': 'CON-3b109faa1c0c411a'}],
        },
        {
            'concept_id': 'CON-266e4fbfb2f391c7',
            'name': '[관찰 후보] Short Position Open.BTC 4H 기준 단기 20, 50 이평선 겹침',
            'definition': '[관찰 후보]\n상태: 검증됨\n관찰: 캔들: 상승 추세, 거래량: 상승 추세, 이동평균선: 20, 50 이평선 겹침, 지지/저항: 73K, 추세선: 상승 추세, 패턴: 단기 수평 매물 자리\n해석: 현재의 상승 추세는 20, 50 이평선의 겹침과 지지/저항의 73K에 의해 유지되고 있으며, 단기 수평 매물 자리 패턴이 나타나고 있습니다. 이는 현재의 상승 추세가 지속될 가능성이 높지만, 73K 돌파 시에는 일부 로스컷이 발생할 수 있습니다.\n매매법 후보: {"condition": "상승 추세, 20, 50 이평선 겹침, 지지/저항 73K", "observation": "캔들, 거래량, 이동평균선, 지지/저항, 추세선, 패턴", "confirmation": "상승 추세 유지, 20, 50 이평선 겹침, 지지/저항 73K", "entry": "최대 73K까지 분할로 진입", "stop_loss": "73K 돌파 시 일부 로스컷", "target": "73K 돌파", "invalidation": "73K 돌파 후 일부 로스컷"}\n검증: 진입 행동 명확, 7항목 충분, 구체적 기준',
            'quality': {'source': 'nas_investment_chart_pipeline', 'status': '검증됨', 'confidence': 0.7},
            'tags': ['chart', 'trading_method', 'investment', 'candidate', 'mixed', 'nvidia'],
            'source_chunks': [{'document_id': 'message522', 'chunk_id': 'obs-message522', 'source_type': 'telegram_chatexport', 'source_id': 'message522'}],
            'relations': [{'relation_type': 'analyzes_asset', 'target_id': 'CON-3b109faa1c0c411a'}],
        },
        {
            'concept_id': 'CON-a3923df0f290eae2',
            'name': '[관찰 후보] 저항 구간 확실하게 돌파하면서 76K까지 상승',
            'definition': '[관찰 후보]\n상태: 검증됨\n관찰: 저항 구간이 확실하게 돌파되었으며, 76K까지 상승했다. 현재 80K까지 저항대가 없으며, 소폭 조정될 때 눌림 롱 위주로 타점을 잡아볼 예정이다.\n해석: 저항 구간이 돌파되었을 때, 상승세가 지속될 가능성이 높다. 그러나 현재 80K까지 저항대가 없기 때문에, 숏 포지션 시도는 위험한 자리이다.\n매매법 후보: {"condition": "저항 구간이 돌파되었을 때", "observation": "상승세가 지속될 가능성이 높다", "confirmation": "80K까지 저항대가 없을 때", "entry": "소폭 조정될 때 눌림 롱 위주로 타점 잡기", "stop_loss": "80K까지", "target": "90K까지", "invalidation": "80K까지 저항대가 생길 때"}\n검증: 진입 행동 명확, 7항목 충분, 구체적 기준',
            'quality': {'source': 'nas_investment_chart_pipeline', 'status': '검증됨', 'confidence': 0.7},
            'tags': ['chart', 'trading_method', 'investment', 'candidate', 'mixed', 'nvidia'],
            'source_chunks': [{'document_id': 'message???', 'chunk_id': 'obs-message???', 'source_type': 'telegram_chatexport', 'source_id': 'message???'}],
            'relations': [{'relation_type': 'analyzes_asset', 'target_id': 'CON-9079681e3da82fad'}],
        },
    ]

    verify_all(candidates)
