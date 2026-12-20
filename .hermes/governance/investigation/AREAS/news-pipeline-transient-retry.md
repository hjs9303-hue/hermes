# news-pipeline-transient-retry

type: area
status: completed
created: 2026-09-02
updated: 2026-09-02

## Summary
뉴스 파이프라인 404 복구 및 extraction 실패 자동 재시도 구조 개선.

## Facts
- 404 오류는 환경변수 전달, PYTHONPATH, model_map 3개 경로 문제로 발생했다.
- run_news_consumer.sh에서 PYTHONPATH 절대 경로 export로 우회 유지 중.
- pipeline_config.py resolve_model_map()이 providers.yaml에서 동적 해석 유지.
- Extraction failed after retries의 근본 원인은 실패 정교화 분류 누락이었다.
- TransientExtractionError를 신설하고 503/429/5xx를 transient로 분류한다.
- extract_with_retry에서 transient는 audit 로그 남기고 상위로 전달한다.
- FAILED_FINAL -> FAILED로 변경해 _recover_stale_queue가 attempts<3 항목을 자동 RETRY하도록 연결했다.

## Verification
- service active running 확인
- queue recovery 34~47 items 자동 복구 확인
- Event Saved 9004, 9005, 9006, 9016 저장 확인
- news→5435 saved: event=9004 concept=CON-... objects=1 relations=1
- event=9005 objects=2 relations=0
- event=9006 objects=1 relations=0
- event=9016 objects=1 relations=0
- 404는 최근 30분간 0건

## Lessons
- 503/429 같은 HTTP 오류는 provider chain 전체가 소진되어도 transient 여부를 버리면 안 된다.
- FAILED_FINAL은 자동 재시도 로직과 충돌한다.
- Confidence < threshold와 No entities found는 정상 흐름이므로 INFO 레벨이 적합하다.

## Decisions
- DEC-20260902-003: Extraction 실패는 일시적이면 자동 재시도, 영구적이면 FAILED_FINAL
- DEC-20260902-004: 503/429/5xx는 transient로 분류해 provider chain exhausted 시 TransientExtractionError로 상위 전달
