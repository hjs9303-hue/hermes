# hermes-news-intelligence.service 타임아웃 조사 패턴 (2026-09-15)

## 증상
- 서비스가 반복 `failed (Result: timeout)` 상태
- 매번 5분 정확히 종료 (300초)
- CPU 2.5s, peak 37.5M — 가벼운 편이므로 네트워크/DB 지연 추정

## 원인
- `TimeoutStartSec=300` (5분)이었으나 실제 실행에 9분 이상 소요
- `--notify` 플래그가 Telegram 전송을 블로킹하는 것으로 추정
- 서비스가 oneshot Type이라 timeout=killed 발생

## 수정
1. `TimeoutStartSec=300` → `900` (15분)
2. `--notify` 제거 → stdout/journal만 출력, Telegram은 별도 경로로

## 검증
- 재시작 후 `code=exited, status=0/SUCCESS` 확인
- 9분 소요, peak 39.5M
- error_sentinel_latest.json의 `failed_unhealed_units`에서 제거됨

## 교훈
- systemd oneshot 서비스의 timeout은 "최대 실행 시간"이므로, 실제 평균 실행 시간 + 여유를 두어야 함
- `--notify` 같은 동기 블로킹 호출이 있으면 타임아웃 위험
- `Type=oneshot`이면 `TimeoutStartSec`가 start 동작 전체에 적용됨
- 타임아웃 해소 후에도 첫 실행은 반드시 `is-active` + `status` + 프로세스 존속 확인 3단계로 검증
