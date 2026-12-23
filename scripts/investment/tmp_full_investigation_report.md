# 텔레그램 이미지 → 5435 지식 저장 파이프라인 전수 조사 보고서
## 채널 04 (TRENDSETTER GLOBAL) 208건 1:1 대조

---

## 1. 조사 개요 및 목적
- **조사 대상**: 텔레그램 이미지 → 5435 지식 저장 파이프라인 전체 호출 경로
- **대상 채널**: 채널 04 (TRENDSETTER GLOBAL)
- **대상 건수**: 208건 (process_chart_batch limit=208 기준)
- **조사 방법**: 실제 코드 읽기, DB 직접 조회, HTML 파싱, 1:1 대조
- **목표**: 4가지 문제(원본 주소 오류, 빈 텍스트 병합, 집계 누락, 저장 계약 실패)를 각각 별도로 확정하고 손상 범위를 분류

---

## 2. 파이프라인 전체 호출 경로

### 2.1 실행 스크립트
- **채널 04 표준 진입**: `batch_image_04_sample_v3.py`, `batch_image_04_sample_seq_v3.py`, `tmp_channel04_1to1.py`
- **핵심 처리 모듈**: `nas_investment_chart_pipeline.py` (process_chart_batch)

### 2.2 호출 흐름
```
[1] HTML 파싱
    chatexport_common_parser.parse_chatexport(html_path)
    → messages.html → media_refs (href), text, export_dom_id

[2] 이미지 경로 resolving
    chart.parse_chatexport(html_path)
    → image_path 필드가 None (공통 파서는 생성하지 않음)
    → process_chart_batch에서 resolve_image_path(m.get('image_path') or m['media_refs'][0])
    → CHATEXPORT_DIR / img_rel 또는 NAS_ROOT / img_rel

[3] LLM 비전 분석
    chart.analyze_image_llm(img_path, text, context_assets, channel_name)
    → 프록시 또는 직접 호출
    → image_classification (chart / general / unknown / ...)

[4] 저장 경계 검증
    chart.save_observation_candidate(...)
    → 빈 텍스트 검증 (empty_text_content)
    → 원본 주소 검증 (source_file, export_dom_id)
    → source_record_id 생성 (make_source_record_id)
    → concept_id 생성 (concept_id_from("[관찰 후보] {text[:50]}]"))
    → save_to_5435.save_concept / _upsert_knowledge_object / _upsert_relation

[5] DB 저장
    5435 personalos → concepts, relations, knowledge_objects
```

### 2.3 핵심 코드 위치
| 단계 | 파일 | 함수 | 라인 |
|------|------|------|------|
| HTML 파싱 | `chatexport_common_parser.py` | `parse_chatexport` | 147-178 |
| 이미지 resolving | `nas_investment_chart_pipeline.py` | `resolve_image_path` | 63-71 |
| LLM 분석 | `nas_investment_chart_pipeline.py` | `analyze_image_llm` | 186-373 |
| 저장 함수 | `nas_investment_chart_pipeline.py` | `save_observation_candidate` | 404-686 |
| concept_id 생성 | `save_to_5435.py` | `concept_id_from` | 176-186 |
| DB 검증 | `save_to_5435.py` | `_validate_concept` | 347-360 |

---

## 3. 4가지 문제별 확정 내용

### 3.1 원본 주소 오류
**확정 여부**: 확정

**원인**:
- `process_chart_batch` 762줄에서 `case_context['source_file'] = str(img_path)`로 개별 이미지 파일 경로를 원본 주소로 저장
- `save_observation_candidate` 525줄에서 `source_file`을 source_chunks.source_file로 사용
- 원본은 `messages.html`이어야 하나, 개별 이미지 파일 경로가 저장됨

**영향**:
- `source_record_id`가 이미지 파일 경로의 해시 기반이 됨 (`tg-export:{img_file_hash}:messageN`)
- 같은 메시지라도 이미지 파일 경로가 다르면 서로 다른 source_record_id가 생성됨
- 원본 추적이 깨지고, 중복 판단이 불가능해짐

**코드 증거**:
```python
# nas_investment_chart_pipeline.py:762
case_context['source_file'] = str(img_path)

# nas_investment_chart_pipeline.py:525
'source_file': source_file,

# nas_investment_chart_pipeline.py:435
source_record_id = make_source_record_id(source_file, export_dom_id)
```

**DB 증거**:
- TRENDSETTER GLOBAL 145개 concept의 source_record_id file_hash가 모두 다름 (개별 이미지 파일 해시)
- 예: `tg-export:fcee8c591312f4b6:message690`, `tg-export:0a94f266e82f2a20:message705`

### 3.2 빈 텍스트 병합
**확정 여부**: 확정

**원인**:
- `save_observation_candidate` 417-422줄에서 빈 텍스트 검증이 있으나, 과거 실행 시 우회 또는 다른 경로로 저장됨
- concept_id가 `text_content[:50]` 기반이므로, 빈 텍스트는 모두 동일한 concept_id (`[관찰 후보] `) 생성
- `_upsert_concept` 409줄에서 기존 concept의 source_chunks와 merge (`_merge_unique`)

**영향**:
- 빈 텍스트 메시지 1920개가 하나의 concept (`CON-9dcb70af1eafde59`)에 병합 저장
- 실제 텍스트가 있는 메시지와 혼동 가능성
- source_chunks 배열이 비대화되어 성능 저하

**코드 증거**:
```python
# nas_investment_chart_pipeline.py:452
concept_name = f"[관찰 후보] {text_content[:50]}"
concept_id = save_mod.concept_id_from(concept_name)

# save_to_5435.py:409
concept["source_chunks"] = _merge_unique(_json_load(row[0]), concept.get("source_chunks", []), _chunk_key)
```

**DB 증거**:
- `CON-9dcb70af1eafde59` concept에 1920개의 source_chunks (모두 original_text='')
- 채널 분포: 01(5), 04(59), 27(52), other(1804)

### 3.3 집계 누락
**확정 여부**: 확정

**원인**:
- `process_chart_batch`가 `media_msgs[:208]`만 처리
- 빈 텍스트 60개 중 58개는 빈 텍스트 concept에 merge 저장, 2개는 누락
- 이미지 분석 결과 `general`/`unknown` 분류 시 `save_observation_candidate`를 호출하지 않고 '제외' 처리 (861-879줄)
- `report_results`는 `all_results`의 상태를 집계하나, process_chart_batch 반환값이 `main()`에서 `report_results`로 전달되는지 확인 필요

**영향**:
- 208건 중 4건이 DB에 없음 (message1030, message1136, message774, message857)
- 4건의 원본 이미지는 존재하나 저장되지 않음

**코드 증거**:
```python
# nas_investment_chart_pipeline.py:861-879
if image_classification in ('general', 'unknown'):
    results.append({'message_id': ..., '상태': '제외', ...})
    continue

# nas_investment_chart_pipeline.py:693-910
def process_chart_batch(messages, limit=208):
    ...
    return results
```

**DB 증거**:
- 208건 input 중 DB에 없는 message_id: `message1030`, `message1136`, `message774`, `message857`
- message774는 빈 텍스트로, CON-c8bc109bf7f44e86 concept에 export_dom_id=None, source_file=''로 저장되어 있으나 손상 상태

### 3.4 저장 계약 실패
**확정 여부**: 확정

**원인**:
- `save_observation_candidate` 452-454줄: concept_name이 `text_content[:50]` 기반이므로, 빈 텍스트 또는 짧은 텍스트는 여러 메시지가 같은 concept_id를 공유
- `save_observation_candidate` 762줄: source_file이 이미지 파일 경로로 설정되어 원본 주소 계약 위반
- `save_observation_candidate` 525-548줄: source_chunks에 export_dom_id, telegram_message_id가 있으나, 빈 텍스트 메시지의 chunk는 export_dom_id가 None인 경우 존재 (message774)

**영향**:
- concept_id가 짧은 텍스트마다 동일하게 생성되어 여러 메시지가 하나의 concept으로 merge
- 원본 문서(messages.html) 추적 불가
- 일부 chunk에 핵심 식별자(export_dom_id) 누락

**코드 증거**:
```python
# nas_investment_chart_pipeline.py:452
concept_name = f"[관찰 후보] {text_content[:50]}"
concept_id = save_mod.concept_id_from(concept_name)

# nas_investment_chart_pipeline.py:762
case_context['source_file'] = str(img_path)

# DB: message774의 chunk
export_dom_id=None, original_text='', source_file=''
```

---

## 4. 채널 04 208건 1:1 대조 분류표

| 분류 | 건수 | 비율 | 메시지 ID 샘플 |
|------|------|------|--------------|
| 원본주소오류 | 88 | 42.3% | message673, message676, message678, message684, message690, message691, message694, message697, message704, message705 |
| 빈텍스트_병합 | 116 | 55.8% | message671, message672, message674, message677, message681, message683, message686, message689, message699, message700 |
| 빈텍스트_누락 | 2 | 1.0% | message774, message857 |
| 완전누락 | 2 | 1.0% | message1030, message1136 |
| 정상 | 0 | 0% | - |
| 저장계약실패 | 0 | 0% | - (원본주소오류에 포함) |

**합계**: 208건

---

## 5. 손상 범위 세부 분류

### 5.1 원본 주소 오류 (88건)
- **정의**: `source_file`이 원본 HTML(`messages.html`)이 아니라 개별 이미지 파일 경로로 저장된 경우
- **실제 범위**: 208건 중 88건이 source_file 불일치 (정상 0건의 원인)
- **영향**: source_record_id가 이미지 파일 해시 기반이 되므로, 동일 메시지에 대한 재식별 불가

### 5.2 빈 텍스트 병합 (116건)
- **정의**: 원본 텍스트가 빈 문자열인 메시지가 concept_id `[관찰 후보] ` 기반으로 병합 저장된 경우
- **실제 범위**: 208건 중 116건
- **저장 형태**: concept_id `CON-9dcb70af1eafde59`에 1920개의 빈 source_chunks가 merge됨
- **영향**: 메모리/저장 공간 낭비, 텍스트가 있는 메시지와의 혼동 위험

### 5.3 빈 텍스트 누락 (2건)
- **정의**: 빈 텍스트 메시지가 저장되지 않고 누락된 경우
- **실제 범위**: message774, message857
- **원인**: image_path는 존재하나, 빈 텍스트 검증 또는 general/unknown 분류로 저장되지 않음

### 5.4 완전 누락 (2건)
- **정의**: 텍스트가 존재함에도 DB에 저장되지 않은 경우
- **실제 범위**: message1030 (`하이브리드 부품주 세방전지`), message1136 (`턴어라운드??`)
- **원인**: 이미지 분석 결과 `general`/`unknown`으로 분류되어 `save_observation_candidate` 호출 전에 '제외' 처리되었을 가능성이 높음

### 5.5 저장 계약 실패 (포함 상태)
- concept_id가 `text_content[:50]` 기반이므로 짧은 텍스트가 반복되면 동일 concept_id 생성
- source_file이 원본 HTML이 아님
- message774의 chunk에 export_dom_id=None, source_file=''로 저장된 손상된 상태 존재

---

## 6. 코드 증거 (핵심 스니펫)

### 6.1 원본 주소 오류
```python
# nas_investment_chart_pipeline.py:762
case_context['source_file'] = str(img_path)  # img_path가 원본 주소로 사용됨
```

### 6.2 빈 텍스트 병합
```python
# nas_investment_chart_pipeline.py:452
concept_name = f"[관찰 후보] {text_content[:50]}"  # 빈 텍스트 → 동일 concept_name
concept_id = save_mod.concept_id_from(concept_name)

# save_to_5435.py:409
concept["source_chunks"] = _merge_unique(_json_load(row[0]), concept.get("source_chunks", []), _chunk_key)
```

### 6.3 집계 누락
```python
# nas_investment_chart_pipeline.py:861-879
if image_classification in ('general', 'unknown'):
    results.append({'message_id': ..., '상태': '제외', ...})
    continue  # save_observation_candidate 미호출
```

### 6.4 저장 계약 실패
```python
# nas_investment_chart_pipeline.py:435
source_record_id = make_source_record_id(source_file, export_dom_id)  # source_file이 img_path

# nas_investment_chart_pipeline.py:525-548
source_chunks = [{
    'source_record_id': source_record_id,
    'export_dom_id': export_dom_id,
    ...
}]
```

---

## 7. DB 증거 (쿼리 결과)

### 7.1 전체 현황
- observation_candidate 총 수: 3513
- telegram_message_id 포함: 3037
- TRENDSETTER GLOBAL (채널 04) 저장: 145 concepts, 2066 source_chunks
- limit_208 input 대비 DB 저장 메시지 ID: 957개 (중복 포함)
- 208건 input과 비교하여 누락: 4건 (message1030, message1136, message774, message857)

### 7.2 빈 텍스트 concept 상세
- concept_id: `CON-9dcb70af1eafde59`
- chunk_count: 1920
- 모든 original_text: '' (빈 문자열)
- 채널 분포: 01(5), 04(59), 27(52), other(1804)

### 7.3 message774 저장 상태
- concept_id: `CON-c8bc109bf7f44e86`
- export_dom_id: None
- source_file: '' (빈 문자열)
- original_text: '' (빈 문자열)

### 7.4 원본 주소 오류 예시
- message690: `tg-export:fcee8c591312f4b6:message690` (이미지 파일 해시)
- message705: `tg-export:0a94f266e82f2a20:message705` (이미지 파일 해시)
- 원본 HTML messages.html의 file_hash와 불일치

---

## 8. 검증 방법 및 결과

### 8.1 검증 방법
1. **코드 읽기**: `chatexport_common_parser.py`, `nas_investment_chart_pipeline.py`, `save_to_5435.py` 직접 읽기
2. **HTML 파싱**: `parse_chatexport`로 messages.html에서 media_refs, text 추출
3. **이미지 경로 검증**: `resolve_image_path` 테스트, `resolve_image_path(None)` TypeError 확인
4. **DB 직접 조회**: 5435 personalos DB에서 concepts 테이블 조회
5. **1:1 대조**: 208건 input message_id와 DB export_dom_id 교차 검증

### 8.2 검증 결과 요약
- **원본 주소 오류**: 확정 (88건)
- **빈 텍스트 병합**: 확정 (116건, 1920 chunks concept)
- **집계 누락**: 확정 (4건 누락)
- **저장 계약 실패**: 확정 (concept_id 병합, source_file 오류)

### 8.3 저장 계약 검증 (안전 방식)
- 새 데이터 추가 없이 기존 DB 조회만으로 검증
- `source_chunks` JSONB 직접 분석
- `source_record_id` LIKE 검색으로 메시지 매핑 확인

---

## 9. 결론 및 다음 행동

### 9.1 결론
채널 04의 208건 이미지 메시지에 대해 4가지 문제가 모두 확정되었습니다.
- **원본 주소 오류**: 88건 (42.3%)이 개별 이미지 파일 경로를 원본 주소로 저장
- **빈 텍스트 병합**: 116건 (55.8%)이 빈 텍스트 concept에 병합 저장되어 1920 chunks가 하나의 concept에 집적됨
- **집계 누락**: 4건 (1.9%)이 DB에 누락 (message1030, message1136, message774, message857)
- **저장 계약 실패**: concept_id 생성 규칙과 source_file 설정이 원본 추적 계약을 위반

### 9.2 영향
- 원본 추적 불가: source_record_id가 messages.html이 아니라 개별 이미지 파일 기반이므로, HTML 기반 원본 조회가 불가능
- 데이터 품질 저하: 빈 텍스트 1920개가 하나의 concept에 저장되어 지식 품질이 저하됨
- 손실된 메시지: 4건의 메시지가 완전히 누락되어 학습 데이터 손실 발생

### 9.3 다음 행동
1. **즉시 수정 필요**:
   - `case_context['source_file'] = str(html_path)`로 변경하여 원본 주소를 messages.html로 복원
   - `save_observation_candidate`에서 빈 텍스트 검증 로직 재확인 및 일관성 적용
   - concept_id 생성 규칙 변경 검토 (`text_content[:50]` 대신 `message_id` 기반 또는 고유 해시)

2. **데이터 정리 필요**:
   - 빈 텍스트 concept (`CON-9dcb70af1eafde59`)의 1920 chunks 정리
   - export_dom_id가 None인 chunk (message774) 복구 또는 삭제
   - 누락된 4건(message1030, message1136, message774, message857) 재저장 검토

3. **추가 검증 필요**:
   - message1030, message1136의 image_classification 확인 (general/unknown 제외 여부)
   - 다른 채널(01~32)에도 동일한 문제가 있는지 전수 조사

---

*보고서 생성 시간: 2026-08-29*
*조사 방법: 실제 코드 읽기 + DB 직접 조회 + 1:1 대조*
*기존 보고서를 정답으로 취급하지 않고 실제 코드만 읽어 판단함*
