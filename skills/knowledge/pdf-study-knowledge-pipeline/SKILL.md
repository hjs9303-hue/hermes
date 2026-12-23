---
name: pdf-study-knowledge-pipeline
description: NAS/로컬 PDF 학습 자료를 읽어 마크다운 노트·개념카드·5435 concept JSON으로 이어지는 5년 유지 학습 파이프라인.
  PDF 읽기 → 노트 저장 → 개념 추출 → 5435 등록 전체 흐름을 다룬다.
index_description: PDF 학습자료에서 5435 concept JSON까지 이어지는 5년 유지 학습 파이프라인. NAS 정본 보존,
  로컬+NAS 이중화 노트 저장, 개념카드 분리, 5435 concept JSON 등록 단계를 정의한다.
trigger:
- 지텐 퇴근후스쿨
- 투자 PDF 공부
- 학습 노트 저장
- 개념카드 추출
- PDF concept JSON
- 학습 파이프라인
- 5년 유지 학습
category: knowledge
metadata_version: 2
status: L2 (Production Ready)
related_skills:
- knowledge-pipeline-closure-verification
- youtube-knowledge-pipeline
- nas-telegram-knowledge-pipeline
- knowledge-pipeline-stewardship
---

# PDF 학습 자료 지식 파이프라인

> 원문 정본(NAS PDF) → 마크다운 노트 → 개념카드 → 5435 concept JSON
> 5년 유지 + 복리 구조 + 다음 세션 연속성 보장

## 1. 원문 정본 규칙

- **원문 정본은 NAS PDF**다. 로컬에 중복 저장하지 않는다.
- NAS 원본 경로 예: `/mnt/nas_10tb/hermes/헤르메스 학습 자료/투자자료/<폴더>/`
- 원문 정본이 없는 개념은 5435에 등록하지 않는다.
- PDF 파일명에 공백/특수문자가 있어도 원본 경로는 그대로 보존한다.

## 2. 학습 노트 저장 구조

```
<도메인>/
├── <자료명>/
│   ├── 노트/                         ← PDF별 마크다운 노트
│   │   ├── <PDF명_1>.md
│   │   ├── <PDF명_2>.md
│   │   └── ...
│   ├── 개념/                         ← 핵심 개념 카드 (마크다운)
│   │   ├── <용어_1>.md
│   │   ├── <용어_2>.md
│   │   └── ...
│   ├── 개념_json/                    ← 5435 concept JSON (NAS 백업)
│   │   ├── CON-*.json
│   │   └── ...
│   ├── 배울점.md                     ← 세션 단위 핵심 배울점
│   └── <자료명>_진행.md              ← 세션 연속성 파일
```

### 2.1 노트 파일 형식

각 노트 파일은 다음 형식을 따른다.

```markdown
# <PDF 제목>

> 원본: `<NAS 절대경로>`
> 학습일: YYYY-MM-DD
> 상태: 완료

---

## 핵심 요약
- ...

## 세부 내용
- ...

## 출처/참고
- ...
```

### 2.2 개념카드 형식

```markdown
# <용어>

> 핵심 개념 카드

## 정의
<한 줄 정의>

## 출처
- <노트 파일명.md>

## 메모
- 
```

### 2.3 진행 파일 형식

```markdown
# <자료명> 학습 진행

> 시작일: YYYY-MM-DD
> 현재 상태: 진행중
> 전체 PDF: N개

---

## 완료한 PDF
1. ...

## 생성된 구조
...

## 다음 세션에서 이어할 것
...
```

## 3. 자동 변환 규칙

대량 PDF는 자동 변환해도 된다. 단, 다음 품질 게이트를 통과해야 한다.

### 3.1 자동 변환 품질 게이트

1. pdftotext 추출 결과 텍스트 길이가 50자 이상인가
2. 네이버 법적고지/사업자정보/댓글/URL 노이즈를 제거했는가
3. 불완전한 문장 조각(< 5자, > 60자)을 제외했는가
4. 투자/경제 관련성이 있는 라인만 추출했는가
5. 상위 구조 헤딩(1장, 2장, PART A, 서론 등)은 제외했는가

### 3.2 자동 추출 금지

- 네이버 프리미엄 콘텐츠의 법적고지/사업자정보를 카드로 생성하지 않는다
- 불완전한 문장 조각(실패:, 오류:, 비어있음:, PICK 등)을 카드로 생성하지 않는다
- 페이지 번호/URL만 있는 라인을 카드로 생성하지 않는다

### 3.3 수동 검증 필요

- 자동 추출 결과는 반드시 수동 검증을 거친다
- 검증 전에는 "자동 추출 완료"만 표시하고 "완료"로 선언하지 않는다
- 검증 후 불량 카드는 삭제하고 핵심 용어만 남긴다

## 4. 개념카드 추출 규칙

### 4.1 핵심 용어 선별 기준

다음 조건을 모두 만족하는 용어만 카드로 만든다.

1. **완전성**: 5자 이상 50자 이하의 완전한 명사구/문장
2. **투자 관련성**: 투자/경제/주식/채권/암호화폐 관련 용어 포함
3. **실용성**: 실제 학습/검색에서 자주 찾을 용어
4. **중복 아님**: 이미 존재하는 카드와 중복되지 않음

### 4.2 카드 분류

| 카테고리 | 예시 |
|----------|------|
| chart | 양봉, 음봉, 망치형, 지지선, 저항선, 리테스트, 채널 |
| indicator | RSI, PER, PBR, ROE, 이동평균선, 골든크로스, 볼린저밴드 |
| finance | 영업이익, 순이익, 현금흐름, 시가총액, 유상증자 |
| strategy | 스윙, 단타, 장기투자, DCA, 적립식, 밸류리밸런싱 |
| risk | 손절, 익절, MDD, 변동성, 분산, 3대금지 |
| macro | 금리, 인플레이션, 디플레이션, 스태그플레이션, 양적완화 |
| asset | ETF, 채권, 스테이블코인, 김치프리미엄 |
| bitcoin | 도미넌스, LTH, SHT, 온체인 |
| psychology | FOMO, 공포탐욕지수, 포모 |
| business | 산업이해, 사업모델, 기업분석4단계, 매수전체크리스트 |
| economy | 올드머니, 뉴머니, 리쇼어링, 공급망 |

### 4.3 자동 추출 + 수동 검증 필수

자동 추출만으로는 품질이 낮다. 반드시 다음 단계를 거친다.

1. **자동 추출**: 1차로 많은 용어를 뽑는다
2. **품질 게이트**: 불용어/불완전 문장/네이버 법적고지/이모지 제거
3. **수동 검증**: 핵심 용어만 선별하여 80~120개로 정제
4. **category 매핑**: 4.2 표에 따라 카테고리 지정

자동 추출 결과를 그대로 사용하지 않는다.

### 4.3 자동 추출 금지 패턴

다음 패턴은 카드로 생성하지 않는다.

- 불용어: 1장, 2장, 서론, 마무리, 목차, 핵심 포인트, 쉬게 설명, 실제 사례, 시험 개념, 핵심 암기, 비교
- 네이버 법적고지: 사업자정보확인, 상세 정보 확인, 톡톡상담, 유사투자자문업, 댓글, 네이버(주), 개인정보처리방침, 이용약관, 법적고지, 고객센터, 호스팅 서비스 제공자, 네이버 클라우드, Copyright, 무단 전재, 재배포 금지, 구독 채널, 많이 본 콘텐츠, 일간, 주간, PICK, 시나리오 확인, 시황입니다, 새로오신 팀원, 익절 안하신분, 놓치고 있는 콘텐츠, 양방향 소통, 저자 : 주월, 트레드 경제분야 인플루언서, 재테크농부, 네이버 전체 1위, 로켓랩, 엔비디아 1500%, 테슬라 800%, 급등의 원리, 손익비 프리미엄, 좋은 자리에 있는 종목, 1페이지 주가차트, 지텐 투자 스쿨 사업자, 대표자 박민경, 통신판매업신고번호, 220-81-62517, 1588-3820, ccnaver@naver.com, 경기도 성남시 분당구, NAVER 1784, 13561
- 이모지/기호: ✅, ❌, ⚠️, ❗, 📌, 💎, 💡, 🌟, ☠️, 🏀, 🎉, 🚀, 💪, 📈, 📉, 📊, 🎈, 😴, 💥, 🎢
- 불완전한 문장: 실패:, 오류:, 비어있음:, 처리됨:, 스킵됨:
- URL: http, https, contents.premium.naver.com
- 숫자만: /d+.d+ 등
- 너무 짧은 문장: < 5자
- 너무 긴 문장: > 60자

## 5. 5435 concept JSON 등록 규칙

### 5.1 등록 전 확인

1. 개념이 원문 PDF로 역추적 가능한가
2. source_chunks가 설정되어 있는가
3. concept_id가 공통 저장부 규칙을 따르는가
4. category/domain/difficulty가 정원에 속하는가
5. **registry(document_registry.json) 등록 건수와 실제 OCR 파일 수가 일치하는가** — 불일치 시 레지스트리 드리프트 상태로 먼저 교정한다

### 5.2 concept JSON 형식

```json
{
  "concept_id": "CON-GTEN-<8자리>",
  "name": "<용어>",
  "normalized_name": "<용어>",
  "type": "knowledge_concept",
  "domain": "investment",
  "category": "<chart|indicator|finance|strategy|risk|macro|asset|bitcoin|psychology|business|economy>",
  "definition": "<한 줄 정의>",
  "aliases": [],
  "hierarchy": {
    "parent_candidates": [],
    "child_candidates": []
  },
  "relations_hint": {
    "component_of": [],
    "depends_on": [],
    "prerequisite_candidates": [],
    "expands_candidates": []
  },
  "tags": {
    "auto": ["<용어>", "<category>"],
    "manual": [],
    "final": ["<용어>", "<category>"]
  },
  "difficulty": "beginner",
  "confidence": 0.85,
  "quality": {
    "score": 1.0,
    "status": "accepted"
  },
  "evidence": [
    {
      "source_document": "<자료명>/<노트파일.md>",
      "page": "",
      "chunk_id": "",
      "confidence_contribution": 0.85,
      "source_type": "text",
      "structure": {}
    }
  ],
  "source_chunks": [],
  "created_at": "<ISO-8601>"
}
```

### 5.3 금지 패턴

- concepts 테이블 직접 INSERT 금지 (공통 저장부 우회 금지)
- source_chunks 없는 개념 생성 금지
- 원문으로 역추적 불가능한 개념 생성 금지
- 자료원별 별도 지식 정본 생성 금지

## 6. 세션 종료 시 저장 규칙

학습 세션 종료 시 다음을 저장한다.

1. **진행 파일 업데이트**: 완료한 PDF, 남은 PDF, 다음 세션 진입점
2. **배울점.md 업데이트**: 이번 세션 핵심 배울점
3. **SESSION_RESUME.md**: 다음 세션 백로그에 학습 위치 기록
4. **NAS 동기화**: 노트/개념/개념_json/배울점.md/진행 파일을 NAS로 복사

## 7. 참고 스킬

- `knowledge-pipeline-stewardship`: 5435 지식 정본 감독 기준
- `knowledge-pipeline-closure-verification`: 학습 완료 검증
- `knowledge-pipeline-closure-verification`: 학습 자산 완료 검증
- `youtube-knowledge-pipeline`: 유튜브 학습 파이프라인 (구조 참고)

## 9. 대량 PDF 일괄 훑기 패턴

폴더별 PDF 전체를 빠르게 훑을 때는 다음 패턴을 사용한다.

```bash
for f in "/mnt/nas_10tb/hermes/헤르메스 학습 자료/투자자료/<폴더>/"*.pdf; do
  echo "=== $(basename "$f") ==="
  pdftotext "$f" - | head -60
  echo
done
```

- `head -60`은 핵심만 빠르게 확인하는 용도
- 전체 저장이 목적이면 자동 변환 스크립트를 사용한다
- 네이버 콘텐츠는 끝에 법적고지가 반복되므로 `tail` 확인은 필요할 때만 한다

### 9.1 폴더 분류 기준

투자 PDF는 다음 폴더 구조를 권장한다.

- `초보자용 기초경제강의`: 기초 입문
- `초보자 기초 차트`: 차트/캔들/지표 기초
- `거시경제`: 금리, 인플레이션, 관세, 유동성, 지정학
- `마인드세팅`: 투자 심리, 습관, FOMO
- `비트코인교육`: 온체인, 도미넌스, 김치프리미엄
- `주식이야기`: 13F, 개별 종목 사례
- `시황`: 시장 일지
- `개념`, `개념_json`, `노트`, `배울점.md`, `<자료명>_진행.md`는 학습 산출물

## 10. 검증 체크리스트

파이프라인 완료 후 다음을 검증한다.

- [ ] NAS 원본 PDF가 실제로 존재하는가
- [ ] 노트 파일이 NAS와 로컬에 모두 존재하는가
- [ ] 개념카드가 80~120개로 수동 정제되었는가
- [ ] 5435 concept JSON이 공통 저장부를 통과했는가
- [ ] source_chunks가 원문 PDF까지 역추적 가능한가
- [ ] 진행 파일이 업데이트되었는가
- [ ] 배울점.md가 업데이트되었는가
- [ ] 다음 세션에서 진행 파일 읽고 이어할 수 있는가
## 참고
- 연관 스킬 로드: `skill_view(name='knowledge-pipeline-closure-verification')`
