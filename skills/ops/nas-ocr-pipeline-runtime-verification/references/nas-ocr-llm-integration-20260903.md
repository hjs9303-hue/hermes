# NAS OCR LLM Integration Findings — 2026-09-03

## 환경 주입 구조
- `event_extractor.py` 는 `NVIDIA_API_KEY`, `NVIDIA_BASE_URL`, `PIPELINE_LLM_MODEL` 환경변수를 직접 읽는다.
- service unit에 `EnvironmentFile=-/home/fred9303/.hermes/runtime/secrets/common.env` 를 추가한다.
- `.env` 를 정본으로 보고 service unit은 EnvironmentFile로만 참조한다.
- 프로세스 env 확인: `cat /proc/<PID>/environ | tr '\0' '\n' | grep -E 'NVIDIA|PIPELINE'`

## LLM 모델
- 기존: `google/gemma-4-31b-it` → 404 오류
- 변경: `nvidia/nemotron-3-super-120b-a12b` → 정상 200 OK
- news-consumer.service 와 nas-ocr.service 모두 동일 모델 사용.

## 검증된 JSON 파싱 전략
`response_format=json_object` 사용을 중단한다. 이 모드는 제공자에 따라
1) clean JSON
2) reasoning 텍스트 뒤 JSON
3) `{"{"..."}"}` 형태의 중첩 JSON 래퍼
를 반환한다. 단일 파서로는 커버할 수 없다.

### 실제로 검증된 접근
- 별도 헬퍼 `_call_extract_with_retry()` 사용
- 파싱 우선순위:
  1. 코드펜스 ` ```json` / ` ``` ` 제거
  2. 첫 `{` ~ 마지막 `}` candidate 추출 후 `json.loads(candidate)` 시도
  3. candidate가 dict이고 어떤 value가 `{`으로 시작하는 string이면, 그 value를 재귀적으로 `json.loads()` 시도
  4. candidate가 `{"` 또는 `{\n{`로 시작하면, 두 번째 `{`부터 depth-counters로 짝지어진 `}`까지 inner JSON 추출
  5. regex `\{.*\}` 로 object 추출 시도
  6. 모두 실패 시 None 반환 → 상위에서 빈 결과 반환

### 코드 변경 후 런타임 검증 필수
- `__pycache__/*.pyc` 삭제 후 신규 프로세스로 재검증
- 독립 `python3 -c "..."` 호출과 service 호출 결과가 다를 수 있으니
  service 컨텍스트에서 직접 결과를 검증한다

## 프롬프트 이스케이프 주의
`KNOWLEDGE_CONCEPT_EXTRACTION_PROMPT` 문자열 내 OUTPUT SCHEMA에
`{{` `}}` 이스케이프를 사용하면 LLM에 이중 중괄호가 전달되어
파싱이 항상 실패한다. 단일 `{` `}` 를 사용한다.

## 서비스 로그 확인
- `journalctl --user -u hermes-nas-ocr.service --since '<time>'`
- service 컨텍스트 디버깅이 필요하면 helper 함수 내에 임시 파일 쓰기로 응답을 캡처한 뒤 검증
