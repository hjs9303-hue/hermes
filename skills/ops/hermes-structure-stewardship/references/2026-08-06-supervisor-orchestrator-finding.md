# Supervisor Bot Hidden Orchestrator Finding
> Date: 2026-08-06
> Severity: Structural — affects long-term maintainability

## 발견

`hermes-gateway.service`가 `gateway.main --config supervisor_bot/config.yaml`로 실행되면서,
내부적으로 6개 profile gateway를 생성하고 있다.

이것은 "단일 Gateway"가 아니라 **supervisor_bot이 숨겨진 오케스트레이터**인 구조다.

## 증거

```text
hermes-gateway.service
 └─ gateway.main --config supervisor_bot/config.yaml
      ├─ jiwoo_hermes_bot gateway run
      ├─ supervisor_bot gateway run
      ├─ jiwoo_investing_bot gateway run
      ├─ hermes_gpt3_bot gateway run
      ├─ hermes_gpt4_bot gateway run
      └─ hermes_gpt12_bot gateway run
```

supervisor_bot gateway만 kanban dispatcher lock을 보유하고 있음.

## 문제

1. **단일 장애점** — supervisor config 오류 시 전체 봇 중단
2. **권한-역할 불일치** — supervisor_bot이 오케스트레이터 역할
3. **드리프트** — supervisor config만 수정해도 전체 영향
4. **5년 유지 불가** — 구조가 모호해서 새 운영자가 이해하기 어려움

## 해결 방향

supervisor_bot의 책임을 분리:
- 프로세스 생성 → systemd
- 권한 관리 → Execution Kernel
- 라우팅 → Dispatcher
- 상태 확인 → Observer
- 정책 → Governance

supervisor_bot은 → capability로 전환