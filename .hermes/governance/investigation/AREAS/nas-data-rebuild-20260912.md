# NAS 데이터 정비 영향도 조사

## 영향 범위

### 직접 영향
- document_registry.json: 111개 DOC-N 목록
- chunks_v2/: 57개 청크 파일, 50개 고유 doc_id
- chunks_textbook/chunks.json: 5920개 청크, 263개 doc_id
- relations/candidates.json: 5938개 관계 (미연동)
- alias_map_v3.json: 12개 verified 매핑
- text/: 111개 DOC-N 디렉토리 (정본)

### 간접 영향
- NAS 매핑 데이터 전반
- chunks_v2/doc_id → registry DOC-N 연결
- chunks_textbook/doc_id → registry DOC-N 연결
- relations/concept_id → DOC-N 연결 (미해결)

## 데이터 흐름

```
text/DOC-N/metadata.json (정본)
    ↓
document_registry.json (111개 DOC-N 등록)
    ↓
alias_map_v4.json (chunks_v2/textbook doc_id → DOC-N 번역)
    ↓
chunks_v2/ (57개 파일, 50개 doc_id)
chunks_textbook/chunks.json (5920개 청크, 263개 doc_id)
```

## 문제 영역

1. **DOC-N 체계 불일치**: chunks_v2 doc_id는 주제명 기반, registry는 DOC-N000xxx 기반
2. **정본 부재**: text/에 해당 파일이 없는 chunks_v2 doc_id 38개
3. **관계 데이터 미연동**: relations/candidates.json의 concept_id → DOC-N 매핑 없음
4. **registry 미등록**: alias_map_v4의 새 DOC-N 301개가 registry에 미등록

## 5Why 분석

### Why 1: chunks_v2 doc_id가 registry DOC-N과 다른가?
- chunks_v2 파일명은 주제명 기반, registry는 DOC-N000xxx 기반
- 독립적으로 생성된 청크 파일 시스템

### Why 2: 정본(text/)과 청크 사이에 공통 키가 없는가?
- text/는 DOC-N 디렉토리명 기반
- chunks_v2는 주제명 기반 document_id
- filename_match 시도했으나 매칭 불가

### Why 3: 독립적 DOC-N 생성 체계가 존재하는가?
- chunks_v2, chunks_textbook, relations가 각각 독립적 DOC-N 생성
- 중앙 정본(text/)과의 통합 규칙 부재

### Why 4: 통합 규칙이 부재한 이유는?
- 초기 데이터 적재 시 정본 통합 계획 미수립
- 각각의 파이프라인이 독립적으로 DOC-N 생성

### Why 5: 근본 원인
- **독립적 DOC-N 생성**: 3개 청크 시스템이 독립적으로 DOC-N 생성 → 정본(text/)과의 공통 키 부재
- **중앙 정본 부재**: text/가 정본이지만 청크 파일은 별도 관리

## 개선안

### Strategy: text/를 정본으로 확립
- 모든 DOC-N은 text/ 디렉토리명에서 유도
- 청크 파일은 text/DOC-N/ 하위에 저장

### Structure: 3단계 통합
1. text/ 디렉토리명 → registry DOC-N (기존)
2. chunks_v2/doc_id → alias_map_v4 → registry DOC-N (번역 계층)
3. chunks_textbook/doc_id → alias_map_v4 → registry DOC-N (번역 계층)

### Style: 최소 부품
- alias_map_v4.json 하나로 통합
- 이전 버전(v1~v3)은 .bak로 보관
- 새 스킬/규칙 추가하지 않음

## 검증 포인트

1. chunks_v2/doc_id → alias_map_v4 매핑: 50/50
2. chunks_textbook/doc_id → alias_map_v4 매핑: 263/263
3. 새 DOC-N 중복 없음: 0개
4. registry 등록: 301개 미등록 (다음 단계)
