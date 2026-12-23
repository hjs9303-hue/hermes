---
name: pdf-study-pipeline
description: PDF 학습자료를 마크다운 노트 + 개념카드로 변환하고, 로컬과 NAS 양쪽에 저장하는 표준 파이프라인. 투자/공부 PDF
  뭉치를 일괄 처리할 때 사용한다.
index_description: PDF 학습자료 일괄 변환 스킬. 노트/개념카드/NAS 양쪽 저장 파이프라인을 제공한다.
trigger:
- 지텐 퇴근후스쿨
- PDF 투자자료
- 학습자료 일괄 변환
- NAS 투자 공부
- 개념카드 추출
- PDF 노트 저장
category: knowledge-storage
metadata_version: 2
status: L2 (Production Ready)
related_skills:
- youtube-textbook-delivery
- news-event-ingestion
- knowledge-pipeline-closure-verification
- evidence-first-cleanup
- v2-canonical-path-consolidation
---

# PDF 학습자료 처리 파이프라인

> 투자 PDF 뭉치 → 마크다운 노트 + 개념카드 + 양쪽 저장
> 클래스: knowledge-storage
> 복리 유지: 5년 뒤에도 NAS에서 열어볼 수 있어야 함

## 1. 사전 확인

- NAS 마운트 상태 확인: `ls /mnt/nas_10tb/hermes/...`
- PDF 폴더 경로 확인
- 저장 위치 확정:
  - 로컬: `/home/fred9303/.hermes/nas_learnings/study/투자자료/<폴더명>/노트/`
  - NAS: `/mnt/nas_10tb/hermes/헤르메스 학습 자료/투자자료/<폴더명>/노트/`

## 2. 일괄 변환 스크립트

```python
import subprocess
from pathlib import Path

source_dir = Path("/mnt/nas_10tb/...")
target_dir = Path("/home/fred9303/.hermes/nas_learnings/study/...")
target_dir.mkdir(parents=True, exist_ok=True)

for pdf in sorted(source_dir.rglob("*.pdf")):
    md_name = str(pdf.relative_to(source_dir)).replace("/", "_").replace(" ", "_").replace(".pdf", ".md")
    target_file = target_dir / md_name
    if target_file.exists():
        continue
    result = subprocess.run(["pdftotext", str(pdf), "-"], capture_output=True, text=True, timeout=30)
    if result.returncode == 0 and result.stdout.strip():
        target_file.write_text(f"# {pdf.name}\n\n> 원본: `{pdf}`\n> 학습일: YYYY-MM-DD\n> 상태: 완료\n\n---\n\n{result.stdout.strip()}\n\n", encoding='utf-8')
```

## 3. 저장 규칙

### 노트 저장 형식
```
# <PDF 원본 파일명>

> 원본: `<NAS 절대경로>`
> 학습일: YYYY-MM-DD
> 상태: 완료

---

<전체 텍스트>
```

### 개념카드 추출
- 폴더: `개념/`
- 각 카드: 용어 1개 = 파일 1개
- 파일명: 공백→언더스코어, 특수문자 제거, 50자 제한
- 내용: 용어 정의 + 출처 노트명 + 관련 노트 목록

### 불필요한 내용 필터링
네이버 프리미엄 콘텐츠의 법적고지/사업자정보/댓글은 다음 패턴으로 제거:
- URL (`https://...`)
- `사업자정보확인`, `상세 정보 확인`, `톡톡상담`
- `유사투자자문업`, `해당 콘텐츠는 프리미엄`
- `네이버(주)`, `네이버 클라우드`, `호스팅 서비스 제공자`
- 전화번호/사업자번호/이메일
- `많이 본 콘텐츠`, `일간`, `주간`, `PICK`

### 개념 추출 규칙
- 2~3단계 헤딩(`##`, `###`) 중 불용어(stopwords) 제외
- 볼드(`**키워드**`)에서 5~40자 내외 용어
- 약어 2~6자 대문자 (`PER`, `PBR`, `RSI` 등)
- `~란 무엇`, `~의 의미`, `~하는 법`, `~방법`, `~전략`, `~확인` 패턴
- 너무 긴 문장(>45자)은 제외

## 4. 양쪽 저장 (로컬 + NAS)

```bash
cp -r <로컬_노트폴더>/. "<NAS_동일경로>/"
```

- NAS 원본 PDF와 노트가 같은 위치에共存
- 5년 뒤에도 NAS에서 바로 열어볼 수 있음

## 5. 진행 추적

- 완료한 PDF 수를 세어 진행률 보고
- 다음 세션 진입 시 `SESSION_RESUME.md`에 학습 위치 기록
- 개별 노트에 `상태: 완료` 표기

## 6. 개념카드 품질 관리

자동 추출 시 다음 불량 패턴을 제거:
- 상위 구조 헤딩 (`1장`, `2장`, `PART A`, `서론`, `마무리` 등)
- 불용어: `핵심 포인트`, `실제 사례`, `시험 개념`, `가장 많이 헷갈리는 점`, `핵심 암기`, `비교`
- 네이버/플랫폼 부가 정보
- 불완전한 문장 조각

### 품질 게이트 강화
자동 추출 결과는 대부분 불완전하다. 다음 기준을 모두 충족해야 개념카드로 인정:
1. **완전한 문장**: 5~60자, 마침표/물음표/느낌표로 끝나거나 명사구/전문 용어
2. **투자 관련성**: 투자 키워드가 포함되거나 명백히 경제/투자 관련
3. **불용어 제외**: stopwords 대폭 확장 적용
4. **길이 제한**: 5~50자 (너무 긴 문장은 제외)
5. **중복 제거**: 같은 개념은 1개 카드로 통합

### 권장: 수동 핵심 용어 카드
자동 추출 품질이 낮으면, 직접 핵심 용어 80~120개를 선별하여 카드화:
- 용어, 정의, 출처 노트명, 메모란 포함
- 분류: 차트/캔들, 지표, 재무, 투자스타일, 리스크, 거시경제, 자산, 비트코인, 심리, 기업분석
- 파일명: 공백→언더스코어, 특수문자 제거, 50자 제한

## 7. 사용자 선호

- "모두 진행" = 전체 일괄 처리
- "NAS에도 저장" = 양쪽 저장 필수
- "개념카드 분리" = 핵심 용어만 카드화. 자동 추출 후 품질 검증 필수
- 학습 완료 후 다음 행동 자동 제시 선호
## 참고
- 연관 스킬 로드: `skill_view(name='youtube-textbook-delivery')`
