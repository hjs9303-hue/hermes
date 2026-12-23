# Telegram 채널 → 5435 지식 흡수 파이프라인
# 버전: 1.1
# 생성일: 2026-09-04
# 최종검증: 2026-09-04 (개선판 v2 재실행)

## 1. 목적
NAS에 저장된 Telegram HTML 내보내기 + 사진을 읽어서
5435 개념/관계로 구조화한다.

## 2. 입력
- NAS HTML: /mnt/nas_10tb/.../차분남*/messages*.html
- NAS 사진: /mnt/nas_10tb/.../차분남*/photos/*.jpg
- DB: personalos (5435)
- 저장 모듈: save_to_5435.py

## 3. 파이프라인 단계

### 3.1 HTML → JSONL (parsing)
```
입력: messages.html
출력: /tmp/chabun_jsonl/chabun_{channel}.jsonl
형식: {"message_id", "date", "text", "media_path", "channel"}
```

### 3.2 JSONL 병합
```
입력: 개별 JSONL 파일
출력: /tmp/chabun_jsonl/chabun_all.jsonl
```

### 3.3 JSONL → raw_messages / raw_news
```
방법: psycopg2 execute_values로 bulk insert
원칙: content_hash dedup은 bridge에서 처리
```

### 3.4 텍스트 방법론 추출
```
스크립트: methodology_extractor_{channel}.py
출력: concepts (type=judgment_element)
예: 거래량, RSI, MACD, 볼린저밴드...
```

### 3.5 이미지 분석 (비전 모델)
```
스크립트: nas_image_learner_{channel}_v2.py
모델: meta/llama-3.2-11b-vision-instruct
출력: concepts (name="차분남 이미지 분석: {자산} | {파일명}")
중요: source_chunks=[{"source": 절대경로, "type":"telegram_image"}]
      asset은 정규화 테이블로 통일
      JSON 파서는 depth 카운터로 중첩 JSON 지원
```

### 3.6 개념 연결
```
a. 방법론 → MSG-CASE-* : judgment_element uses_evidence message
b. CASE-* → MSG-CASE-* : case illustrates message
c. 이미지 → MSG-CASE-* : image concept illustrates message
   매칭 키: 날짜(ddMonthYYYY) + 자산(정규화)
   날짜 변환: DD-MM-YYYY → DDMonthYYYY (양방향)
   자산 정규화: BTC/Bitcoin/BTCUSDT → 비트코인
```

### 3.7 정리
```
- relations: source='news' 사용 (canonical)
- relation_id: MD5(relation:{src}:{tgt}:{type})
- concept_id: concept_id_from(name, domain, type)
```

## 4. 핵심 규칙

### 4.1 concept_id 안정성
- name 기반 생성: `concept_id_from(name, domain, concept_type='judgment_element')`
- 경로/시간 의존 금지
- 변경 불가: 생성부가 결정한 ID를 그대로 사용

### 4.2 자산 정규화
```
bitcoin/BTC/BTCUSDT/btc usd → 비트코인
gold/XAU/XAUUSD → 금
kospi/KOSDAQ → 코스피
nasdaq/NDX → 나스닥
ethereum/ETH/ETHUSDT → 이더리움
dollar/USD/USDT/USDKRW → 달러
hynix/SK hynix/000660 → 하이닉스
```

### 4.3 날짜 포맷
- 파일명: `photo_1000@18-08-2026_12-16-11.jpg` → `18August2026`
- MSG-CASE: `MSG-CASE-18August2026-<keyword>-비트코인-...`
- 변환: `dd-mm-yyyy` → `ddMonthyyyy`
- keyword는 `차분/차트/클레/NO` 등 다양함

### 4.4 JSON 파싱
- 비전 모델 출력은 중첩 JSON 가능
- 정규식 `r'\{[^{}]*\}'` 금지
- depth 카운터로 outermost object 추출
- 내부 `summary` JSON에서 asset 재귀 파싱

### 4.5 API 키
- 환경변수 우선: NVIDIA_API_KEY
- 없으면: /home/fred9303/.hermes/resources/secrets/auth/{profile}.env 에서 로드
- 키 길이 검증 후 로드하여 401 조기에 발견

## 5. 산출물

### 5.1 중간 파일
- /tmp/chabun_jsonl/*.jsonl
- /tmp/nas_gapmae_state.json
- /tmp/methodology_extractor_{channel}.py
- /tmp/nas_image_learner_{channel}_v2.py

### 5.2 DB 결과
- raw_messages: 원본 메시지
- raw_news: 브릿지된 원문
- concepts: 방법론 + 이미지 개념
- relations: uses_evidence / illustrates

### 5.3 검증 쿼리
```sql
-- 이미지→메시지 직접 연결 수
SELECT COUNT(*) FROM relations
WHERE source_id IN (SELECT concept_id FROM concepts WHERE name LIKE '차분남 이미지 분석:%')
  AND target_id LIKE 'MSG-CASE-%';

-- 방법론→메시지 연결 수
SELECT COUNT(*) FROM relations
WHERE source_id LIKE 'CON-%' AND target_id LIKE 'MSG-CASE-%차분%';
```

## 6. 실행 명령

### 텍스트 파이프라인
```bash
# 1. HTML 파싱
python3 /tmp/parse_telegram_html.py --channel gapmae --input /mnt/nas_10tb/...

# 2. DB 적재
python3 /tmp/bridge_raw_to_news.py

# 3. 방법론 추출
python3 /tmp/methodology_extractor_gapmae.py

# 4. 연결 생성
python3 /tmp/connect_methodology_cases.py
python3 /tmp/connect_case_to_messages.py
```

### 이미지 파이프라인
```bash
# 환경변수
export NVIDIA_API_KEY=$(grep NVIDIA_API_KEY /home/fred9303/.hermes/resources/secrets/auth/jiwoo_investing_bot.env | cut -d= -f2)
export NAS_IMAGE_VISION_MODEL='meta/llama-3.2-11b-vision-instruct'

# 실행
python3 /tmp/nas_image_learner_gapmae_v2.py
```

## 7. 재실행 안전 규칙
- 상태 파일(/tmp/nas_*_state.json)은 구조 변경 때만 리셋
- 평소에는 resume 모드로 실행
- concept_id가 경로 독립적이므로 재실행해도 기존 relations 유지
- relations 충돌: ON CONFLICT DO NOTHING

## 8. 장기 유지보수 체크리스트
- [ ] concept_id 생성 규칙: name+domain+type 기반인가?
- [ ] source_chunks에 절대경로가 저장되는가?
- [ ] 자산 정규화 테이블이 최신인가?
- [ ] 날짜 포맷 변환이 양방향인가?
- [ ] API 키 폴백 경로가 유지되는가?
- [ ] relations source가 canonical 값인가?
- [ ] JSON 파서가 중첩 JSON을 지원하는가?

## 9. 검증 결과 (2026-09-04)
- 이미지 분석: 1010장 중 1004 saved, 6 failed
- 이미지→메시지 직접 연결: 1,798건
- 방법론→메시지: 1,212건
- 사례→메시지: 862건
- 미매칭 97건: 날짜 포맷 불일치 또는 해당 날짜 메시지 없음
