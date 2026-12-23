# supervisor_bot 크론 패턴 (2026-09-01 실측)

## 자동 반복 크론
| 이름 | 스케줄 | 스크립트 | LLM 호출 |
|------|--------|----------|----------|
| 텔레그램-건강체크 | `0 */2 * * *` | 없음 (agent) | 있음 |
| 텔레그램-이미지-지식연결 | `0 */4 * * *` | 없음 (agent) | 있음 |
| 5435-지식품질-모니터 | `0 9 * * *` | `quality_check_5435.py` | 없음 |
| 메타루프-런타임-검증 | `0 */6 * * *` | 없음 (agent) | 있음 |
| 투자-워치독 | `0 9-16/2 * * 1-5` | `investment_watchdog.py` | 없음 |
| skill-lifecycle-daily | `0 0 * * *` | 없음 (agent) | 있음 |

## 수동/1회성 크론
| 이름 | 스케줄 | 스크립트 | 비고 |
|------|--------|----------|------|
| 수업인덱스-재생성 | `{}` | `regen_lesson_index.sh` | 수동 실행 전용 |
| 신호-결과-추적 | `{}` | `run_signal_outcome_tracker.sh` | 수동 실행 전용 |
| 소스경로-정규화 | `{}` | `source_path_normalizer.py` | 수동 실행 전용 |
| 기술-결과-추적 | `{}` | `run_technical_outcome_tracker.sh` | 수동 실행 전용 |

## 실패 패턴
- 메타루프-런타임-검증: provider rate limit. 3h→6h로 조정 완료.
- `cronjob` 도구 오류: `'str' object has no attribute 'get'` → 직접 JSON 편집으로 대체.

## 경로
- 크론 설정: `/home/fred9303/.hermes/profiles/supervisor_bot/cron/jobs.json`
- 출력 로그: `/home/fred9303/.hermes/profiles/supervisor_bot/cron/output/`
