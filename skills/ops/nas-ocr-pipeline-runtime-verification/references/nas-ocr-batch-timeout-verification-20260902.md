# NAS OCR Batch Timeout Verification — 2026-09-02

## 감지된 문제
- `nas_ocr_pipeline_v2.py all`이 `batch_end` 이벤트 기록 후에도 메인 프로세스가 종료되지 않고 hanging.
- `/tmp/nas_ocr_pipeline_v2.lock` 크기 0, `/tmp/nas_ocr_*.txt.lock` 258개 잔여.
- 과거 4시간 이상 running 상태에서 tesseract 하위 프로세스는 이미 없었음.

## 근본 원인
1. `run_batch()`에 배치 런타임 상한이 없어, 단일 파일 OCR이 느릴 경우 전체 배치가 무한히 대기할 수 있음.
2. 종료 코드 판정이 `'success'` 소문자 비교로, 실제 `PipelineStatus.SUCCESS`와 불일치하여 실패로 오판할 수 있음.

## 코드 수정
- `NAS_OCR_BATCH_MAX_SECONDS` 환경변수로 배치 런타임 상한 적용. `SIGALRM` 사용.
- `results`, `timed_out`, `pdfs`, `batch_limit`을 `try` 블록 밖에서 초기화하여 `UnboundLocalError` 방지.
- `overall_status` 비교를 `in {PipelineStatus.SUCCESS, 'SUCCESS'}`로 변경.

## 검증 결과
```json
{"event":"batch_timeout","seconds":20,"ts":"2026-09-02T18:18:44.427477"}
{"event":"batch_complete","ts":"2026-09-02T18:18:44.433968","overall_status":"SUCCESS"}
```
- timeout 발생 시 `batch_timeout` 로그 정상 발생.
- process `exit 0` 확인.
- 서비스 재시작 정상: `ActiveState=active`, 새 PID 부여.

## 추가 검증: 시스템 전환 검증 (2026-09-02 18:14–18:20)
- **문제**: systemd transient unit 재사용 시 `Unit was already loaded or has a fragment file` 오류 발생.
- **원인**: `systemd-run`으로 생성한 transient unit이 실패한 뒤에도 systemd에 잔존.
- **해결**: 
  1. `rm -f /run/user/1000/systemd/transient/<unit>.service`
  2. `systemctl --user reset-failed <unit>` 
  3. `systemctl --user daemon-reload`
  4. 다른 unit 이름으로 재시도
- **확인**: `hermes-nas-ocr-verify2.service` → `exit 0`, `batch_complete` 정상.

## 버그 패턴: SIGALRM + try 블록 변수 초기화
- `SIGALRM`으로 `_BatchTimeout`이 발생하면 `try` 블록 내 변수가 초기화되지 않은 상태에서 `except` 이후 코드가 실행되어 `UnboundLocalError`가 발생할 수 있다.
- **필수 패턴**: `results`, `timed_out`, `pdfs`, `batch_limit`은 `try` 블록 **밖**에서 미리 초기화한다.
- **적용 위치**: `run_batch()` 함수 상단, `_single_instance_guard()` 직후.

## 버그 패턴: exit code 판정 불일치
- `overall_status`가 `PipelineStatus.SUCCESS` enum 값을 반환하는데, 문자열 `'success'`와 비교하면 항상 False가 되어 불필요한 `exit 1`이 발생한다.
- **필수 패턴**: `in {PipelineStatus.SUCCESS, 'SUCCESS'}`로 비교한다.

## 운영 권장
- systemd unit에 `NAS_OCR_BATCH_MAX_SECONDS`를 기본 `0`으로 두고, 필요 시 값만 주입.
- 정기 실행 시 `/tmp/nas_ocr_*.txt.lock` 잔여가 누적되면 서비스 재시작으로 정리.
- **타임아웃 테스트 워크플로**: 실제 환경에서 `NAS_OCR_BATCH_MAX_SECONDS=20`으로 systemd transient unit 실행 → `batch_timeout` 이벤트 확인 → `exit 0` 확인 → unit 잔존 정리.
