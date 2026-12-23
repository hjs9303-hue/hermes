# RAG-Anything 패턴 도입 설계 (HKUDS/RAG-Anything 흡수)

> 현재 Hermes OCR/지식 파이프라인은 텍스트 중심이다.
> 이 문서는 RAG-Anything에서 쓸 만한 패턴을 설계한 것이며, 실행은 포함하지 않는다.

---

## 1. 현재 상태

- OCR 산출물: 텍스트 `.txt` 중심
- 후속 처리: 개념화/문제 생성은 텍스트만 사용
- 이미지/도표/수식: 별도 처리 없거나 단일 후속 파이프라인 없음
- 검색: 키워드/정확일치 위주
- 관계 추론: 약함

---

## 2. 제안 구조

### 2.1 대상 패턴
1. **Hybrid Intelligent Retrieval** — 키워드 + 의미 검색 혼합
2. **Knowledge Graph Index** — 문서 내 엔티티/관계 색인
3. **Multimodal Content Understanding** — 이미지/도표/수식 텍스트와 결합

### 2.2 디렉터리 레이아웃
```
rag-layer/
├── README.md
├── hybrid_retrieval/
│   ├── retriever.py
│   └── ranking.py
├── knowledge_graph/
│   ├── extractor.py
│   ├── index.json
│   └── schema.md
└── multimodal/
    ├── image_caption_hook.py
    ├── table_parser_hook.py
    └── math_parser_hook.py
```

### 2.3 변경 범위
- OCR 후처리 스크립트에 hook 추가
- 검색 요청 시 hybrid_retrieval 우회 옵션 추가
- 기존 OCR 본문 정본은 그대로 둠

---

## 3. 리스크

1. 외부 모델 의존성 증가
2. 색인 저장소 추가 → 운영 복잡도 증가
3. 정본성 분리: OCR 원문 + 보조 색인

완화:
- hook은 선택적 적용, 기본은 기존 텍스트 경로
- 색인은 읽기 전용으로 시작
- OCR 정본과 색인을 분리 관리

---

## 4. 검증 기준

- 기존 텍스트 검색 결과가 변하지 않는다.
- 새로운 retrieval은 선택 옵션으로만 제공된다.
- 이미지/도표/수식이 있을 때만 추가 hook이 동작한다.
- 정본 OCR 파일이 변경되지 않는다.

---

## 5. 상태

- 설계 완료, 실행 미시작
- 변경 필요 범위: OCR 후처리, 검색 경로, 색인 저장소
- 보류 사유: 외부 의존성/운영 복잡도 증가로 pilot 필요
