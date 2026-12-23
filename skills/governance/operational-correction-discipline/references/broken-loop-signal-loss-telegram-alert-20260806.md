# Broken Loop / Signal Loss — telegram_alert.py 교정

## 발견일
2026-08-06

## 증거
- `telegram_alert.py check` → tier만 확인, 로그 기록 안 함
- `ssot_drift_check.py` → `telegram_alert.sh` 호출 (존재하지 않음)
- 결과: alert 경로는 설계되어 있지만 실제로는 끊어져 있음

## 교정
1. `telegram_alert.py`의 `check` 명령에서도 비정상 tier일 때 `log_alert()` 호출하도록 수정
2. `ssot_drift_check.py`가 호출하던 `telegram_alert.sh`(존재하지 않음) 대신 `telegram_alert.py send`를 호출하도록 수정

## 검증
- `telegram_alert.py check` NORMAL → 로그 없음 (정상)
- `ssot_drift_check.py` 0 드리프트 → alert 없음 (정상)
- WARNING/CRITICAL 발생시 `telegram_alert_log.jsonl` 생성 확인 필요

## 패턴
- Broken Loop: 설계는 있지만 데이터 흐름이 끊어진 상태
- Signal Loss: 이벤트는 발생할 수 있지만 증거/log 저장소까지 연결되지 않음
- Conditional Creation: 정상 상태에서는 파일을 생성하지 않는 설계인데, "없음"을 오탐으로 처리함
