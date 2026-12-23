---
name: kobong-trading-method
description: "코봉방 전용 매매법 스킬. 타점 구간, 트리거 전환, OIP, 볼륨스파이크, 리마인드 시스템 기반의 코봉님 스타일 분석 및 진입/손절/목표가 도출."
index_description: "코봉방 전용 매매법. 타점, 트리거, OIP, 볼륨스파이크, 리마인드 시스템 기반 진입/손절/목표."
trigger:
  - "코봉 매매법"
  - "코봉방 분석"
  - "타점 구간"
  - "트리거 전환"
  - "코봉 전략"
  - "kobong trading"
  - "리마인드 시스템"
category: investment
metadata_version: 1
status: L2 (Production Ready)
related_skills:
  - investment-chart-generation
  - investment-telegram-delivery
  - technical-analysis-enrichment-separation
  - chabun-nam-trading-method
---

# 코봉 매매법 (Kobong Trading Method)

> Trigger: 사용자가 코봉방 데이터, 코봉님 매매 스타일, 타점/트리거 분석을 요청할 때.
> Data Source: `raw_news WHERE source_channel_id IN (2269612258, 2604928045)`

---

## 1. 핵심 체계 (4축)

### 1.1 타점 구간 (Entry Zone)
- **구간 도착** $\rightarrow$ 진입 준비 시작
- 가격이 특정 구간에 도달해야 매매 시작. **추격 절대 금지**
- 구간은 "지금 잘 볼 구간", "금일 타점 구간" 등으로 사전 고지됨
- 구간 도달 시 1차 관망 $\rightarrow$ 트리거 확인 후 진입

### 1.2 트리거 전환 (Trigger Confirmation)
- **구간 도착 ≠ 자동 진입**
- 구간 도착 후 반드시 "트리거 전환"을 확인해야 진입
- 트리거 미충족 시 관망 (기다림이 핵심)
- "왜 오늘은 트리거를 봐야하는지" 같은 문구 = 트리거 확인 안내

### 1.3 OIP + 볼륨스파이크 (Institutional Footprint)
- **OIP**: 기관/고래의 진입 흔적. 상단 OIP와 가격이 버티는지 확인
- **볼륨스파이크**: 비정상적 거래량 급증 구간
- OIP + 볼륨스파이크 겹치면서 가격이 안 밀리면 = 강한 지지 신호
- "상단 OIP랑 볼륨스파이크가 겹쳤는데도 가격이 안밀리고 버티면?" $\rightarrow$ 롱 관전 포인트

### 1.4 리마인드 시스템 (리마인드 1~21+)
- 코봉님이 주기적으로 "리마인드 전달" 발송
- 과거 분석을 현재 상황에 재적용하는 리뷰 시스템
- "리마인드 10", "리마인드 13" 등 넘버링으로 시리즈 관리
- 구간 리마인드 = 해당 구간의 핵심 재확인

---

## 2. 매매 규칙 (우선순위 순)

### 진입 규칙
1. **구간 도착 대기**: 먼저 타점 구간이 고지되면 해당 가격까지 기다린다.
2. **트리거 확인**: 구간 도달 후 트리거 전환이 될 때까지 관망.
3. **추격 금지**: 구간 도달 전 미리 들어가지 않음. "추격 절대 금지" 원칙.
4. **분할 진입**: 1차 진입 후 추가 진입은 리마인드/트리거 재확인 후.

### 손절 규칙
1. **조심사항 준수**: "조심사항 18" 등 고지된 주의 사항 위반 시 즉시 손절.
2. **구간 이탈**: 지지구간 붕괴 시 손절.
3. **트리거 실패**: 트리거 전환 없이 반대 방향 이탈 시.

### 목표가 규칙
1. **상단 매물대/이전 고점**: 수평 매물대를 목표로 설정.
2. **OIP 해소**: OIP 구간 돌파 시 추가 상승 가능.

### 관망 규칙
1. **불확실 구간 회피**: 확실한 구간이 아니면 진입하지 않음.
2. **프레임 불일치 시 대기**: 단기/장기 신호 충돌 시 관망.

---

## 3. 코봉방 특수 키워드 사전

| 키워드 | 의미 | 매매 의미 |
|--------|------|-----------|
| 타점 구간 | 매수/매도 진입이 유효한 가격 구간 | 핵심 진입 존 |
| 트리거 전환 | 추세 전환 확인 시점 | 진입 타이밍 |
| OIP | 기관 진입 흔적 | 스마트머니 추종 |
| 볼륨스파이크 | 비정상 거래량 급증 | 세력 활동 신호 |
| 리마인드 N | 과거 핵심 리뷰 | 전략 재확인 |
| 조심사항 N | 주의해야 할 리스크 | 손절/관망 트리거 |
| 우가선 | 상승 추세선 (우상향) | 추세 판정 |
| RVOL | 상대 거래량 | 이상 신호 탐지 |
| 매물대 | 매도 벽이 있는 가격대 | 저항/목표가 |
| 추격 절대 금지 | 추격 매수/매도 금지 | 원칙 |

---

## 4. 데이터 수집 파이프라인

### 4.1 태그 기반 분리 수집
```sql
-- 코봉방 전체 데이터 추출
SELECT rn.id, rn.title, rn.body, rn.collected_at, nq.status, nq.last_error
FROM raw_news rn
LEFT JOIN news_queue nq ON rn.id = nq.raw_news_id
WHERE rn.source_channel_id IN (2269612258, 2604928045)
ORDER BY rn.collected_at DESC;
```

### 4.2 카테고리별 분류
```sql
-- 타점 구간 관련
SELECT * FROM raw_news
WHERE source_channel_id IN (2269612258, 2604928045)
  AND (body ILIKE '%타점%' OR body ILIKE '%구간%');

-- 리마인드 시리즈
SELECT * FROM raw_news
WHERE source_channel_id IN (2269612258, 2604928045)
  AND body ILIKE '%리마인드%'
ORDER BY collected_at;

-- 조심사항/주의사항
SELECT * FROM raw_news
WHERE source_channel_id IN (2269612258, 2604928045)
  AND (body ILIKE '%조심%' OR body ILIKE '%주의%');
```

### 4.3 데이터 내보내기 스크립트
```bash
# 코봉 데이터 전체 내보내기
docker exec unruffled_newton psql -U hermes -d hermes -c "
COPY (
  SELECT json_build_object(
    'id', rn.id,
    'title', rn.title,
    'body', rn.body,
    'collected_at', rn.collected_at,
    'status', nq.status
  )
  FROM raw_news rn
  LEFT JOIN news_queue nq ON rn.id = nq.raw_news_id
  WHERE rn.source_channel_id IN (2269612258, 2604928045)
) TO STDOUT;
" > /home/fred9303/.hermes/nas_learnings/study/투자자료/코봉방데이터/kobong_export.json
```

---

## 5. 출력 형식

코봉방 스타일 분석 요청 시 다음 형식으로 답변:

```
[코봉 매매법 분석]

관찰: 현재 타점 구간 / 트리거 상태 / OIP·볼륨 상황 요약
리마인드: 관련 과거 리마인드 포인트 참조
해석: 진입 / 관망 / 손절 판단
구간: 타점 구간 도달 여부 및 대응
트리거: 전환 확인 필요 조건
주의: 조심사항 및 리스크 포인트
```

---

## 6. 금지 사항

- 확실한 구간이 아닌 곳에서 임의 진입 제안하지 않음.
- 트리거 확인 없이 진입을 유도하지 않음.
- 코봉님 분석이 아닌 일반적 기술분석과 혼동하지 않음.
- "추격 매수/매도" 제안 절대 금지.

---

## 7. Pitfalls

### P1: 구간 도착 전 조기 진입
- "아마 여기서 반등할 것 같다" $\rightarrow$ 즉시 손절 가능. 반드시 구간 도달 후 대기.

### P2: 트리거 무시
- 구간 도달했지만 트리거 확인 없이 진입 $\rightarrow$ 성공률 급락.

### P3: 리마인드 미활용
- 과거 분석(리마인드)을 현재 상황에 재적용하지 않으면 반복 실수 발생.

---

## 참고
- 연관 스킬: `skill_view(name='investment-chart-generation')`
- 데이터 정본: `/home/fred9303/.hermes/libs/core/news_consumer_v2.py`
- 브릿지: `/home/fred9303/.hermes/libs/core/event_extractor.py`
- 연관 스킬 로드: `skill_view(name='investment-chart-generation')`
