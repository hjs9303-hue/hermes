# 대량 이미지 채널 병목 패턴

## 증상
- 10,000장 이상의 이미지를 가진 채널에서 파이프라인이 ~1,000장 처리 후 중단
- `/tmp/nas_channel_<id>_full.log`에 진행 상황이 1000장 이후로 업데이트되지 않음
- `--limit 50`으로 재시작해도 `todo: 50`에서 한 번도 진행하지 않음
- 프로세스가 `exit code 0`으로 종료되더라도 실제로는 중단 상태

## 확인 방법
1. 프로세스 상태 확인: `ps aux | grep nas_universal_image_analyzer`
2. 로그 마지막 줄 확인: `tail -1 /tmp/nas_channel_<id>_full.log`
3. 진행 상황 확인: `grep "failed=\|saved=\|todo:" /tmp/nas_channel_<id>_full.log`
4. 백그라운드 프로세스 종료 여부: `process(action="list")` 또는 `ps`

**중요**: `exit code 0`은 완료가 아닌 중단을 의미할 수 있음. 반드시 로그를 직접 확인할 것.

## 근본 원인 (추정)
`nas_universal_image_analyzer.py`의 이미지 처리 파이프라인에서 base64 인코딩 또는 프록시 POST 단계가 대량 이미지에서 blocking됨. 정확한 원인은 아직 분석 중.

## 대응 전략
| 상황 | 조치 |
|------|------|
| 대량 채널 실행 전 | `--limit 10` 파일럿 필수, `--limit 100`으로 5분 관찰 |
| 1,000장에서 정지 | 프로세스 kill 후 `--limit 500`으로 재시도 |
| `--limit 50`에서도 정지 | 채널 전체를 small batch로 분할 실행 불가. 기술적 해결 필요 |
| 프로세스 exit code 0 | 로그 확인 후 미완료 판정. 백로그에 기록 |

## 참고 채널
- 채널 24 (차트분석하는남자): 21,289장 → 2026-09-07 ~1,000장 중단 → 다음 세션 이월