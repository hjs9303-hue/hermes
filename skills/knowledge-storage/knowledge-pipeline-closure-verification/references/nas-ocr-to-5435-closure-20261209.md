# NAS OCR 파이프라인 → 5435 지식 파이프라인 닫힘 검증 (2026-12-09)

## 상황
NAS OCR 파이프라인(`nas_ocr_pipeline_v3.py`)이 기계자료 PDF 8개를 처리하여 OCR 텍스트 추출 완료. 이제 이 텍스트가 5435 DB의 `concepts`/`relations`로 연결되어야 파이프라인이 "완전 닫힘" 상태가 됨.

## 검증 체크리스트 (knowledge-pipeline-closure-verification 3중 검증 기준)

### 1. 프로세스 증거
- [ ] OCR 파이프라인 `process_pdf()` → `adaptive_ocr()` → `text_layer_extract()` 정상 실행
- [ ] `_save_extracted_to_5435()` 호출 확인 (v3에서는 이 함수가 있는지 확인 필요)
- [ ] `event_extractor.extract_knowledge_concepts()` 실행 여부

### 2. 로그 증거
- [ ] `nas_ocr_progress.jsonl`에 `extracted` 이벤트 기록 (`method`: text_layer/ocr_fast/ocr_deep)
- [ ] `pipeline_log.jsonl`에 DB 저장 관련 로그 기록

### 3. DB 증거 (5435 personalos)
```sql
-- OCR source concepts 확인
SELECT count(*) FROM concepts WHERE source_type = 'ocr';

-- OCR source relations 확인
SELECT count(*) FROM relations WHERE source = 'ocr';

-- 최근 OCR 처리 파일별 concepts
SELECT c.concept_id, c.name, c.created_at 
FROM concepts c 
WHERE c.source_type = 'ocr' 
ORDER BY c.created_at DESC LIMIT 20;

-- OCR source relations 상세
SELECT r.subject_id, r.object_id, r.predicate, r.created_at
FROM relations r
WHERE r.source = 'ocr'
ORDER BY r.created_at DESC LIMIT 20;
```

## 현재 상태 (이번 세션)

### OCR 텍스트 추출: ✅ 완료 (8개 파일)
- 상태 파일 `ocr_pipeline_v3_state.json`의 `processed`에 8개 파일 모두 진입
- `OCR텍스트/` 폴더에 `.txt` 파일 8개 생성 확인

### 5435 지식 저장: ⏳ 검증 필요
- v3 파이프라인 코드에 `_save_extracted_to_5435()` 호출 경로가 있는지 확인 필요
- `event_extractor.py`가 `common.env`의 `NVIDIA_API_KEY` 등을 상속받아 실행되는지 확인 필요
- systemd service `hermes-nas-ocr.service`에 `EnvironmentFile=-/home/fred9303/.hermes/runtime/secrets/common.env` 설정 여부 확인

## v2 vs v3 차이점 확인 필요
v2(`nas_ocr_pipeline_v2.py`)에는 `_save_extracted_to_5435()` 함수가 있었으나, v3로 리팩토링되면서 이 부분이 유지되었는지, 아니면 별도 브릿지 단계로 분리되었는지 확인 필요.

### 확인 명령
```bash
grep -n "_save_extracted_to_5435\|event_extractor\|extract_knowledge_concepts" \
  /home/fred9303/.hermes/scripts/nas_ocr_pipeline_v3.py
```

## 연계 파이프라인 구조

```
NAS PDF (원본)
    ↓ [nas_ocr_pipeline_v3.py]
OCR 텍스트 (.txt) → OCR텍스트/ 폴더
    ↓ [_save_extracted_to_5435() or 별도 브릿지]
event_extractor.extract_knowledge_concepts()
    ↓ [concepts/topics/tickers 추출]
_ensure_concept() → concepts 테이블 upsert
    ↓ [_upsert_relation()]
relations 테이블 저장 (source='ocr')
```

## 다음 행동
1. v3 코드에서 5435 저장 경로 확인
2. 없으면 별도 브릿지 스크립트/크론으로 연결 필요
3. 5435 DB에서 `source_type='ocr'` concepts/relations 증가 확인
4. 검증 완료 시 "완전 닫힘"으로 분류

## 관련 스킬
- `nas-ocr-pipeline-runtime-verification`: OCR 런타임 검증
- `pdf-study-pipeline`: OCR 텍스트 → 마크다운 노트/개념카드 변환
- `knowledge-pipeline-closure-verification`: 다중 파이프라인 닫힘 검증 표준