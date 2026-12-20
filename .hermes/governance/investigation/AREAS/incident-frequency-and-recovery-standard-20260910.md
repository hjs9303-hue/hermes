# 반복 장애 빈도·복구 표준

기준일: 2026-09-10
조사범위: 최근 30일 hermes-gateway.service journal 및 기존 복구 감사 문서
판정방식: 수치는 로그 관찰 횟수이며, 하나의 장애가 여러 줄을 만들 수 있다.

## 1. 최근 30일 관찰 빈도

| 순위 | 장애 유형 | 관찰 로그 수 | 핵심 영향 | 우선순위 |
|---:|---|---:|---|---|
| 1 | 워커 재시작 루프·재시작 한도 초과 | 58,179 관련 줄 / 한도 초과 19,155줄 | 봇 작업 반복 중단 | P0 |
| 2 | Nous 429 rate limit | 579줄 | 응답 지연·fallback 증가 | P1 |
| 3 | Telegram 네트워크 fallback | 88줄 | 수신·전송 지연 | P1 |
| 4 | 크론 모델 설정 drift 차단 | 51줄 | 작업 안전 중단 | P1 |
| 5 | Nous 5xx·upstream 오류 | 18줄 | 직접 호출 실패 | P1 |
| 6 | 존재하지 않는 스킬·도구 호출 | 14줄 | 해당 작업 실패 | P2 |
| 7 | 빈 모델 응답 | 6줄 | 재시도·fallback 지연 | P1 |
| 8 | Telegram 409 중복 polling | 4줄 | 봇 수신 충돌 | P0 |

### 해석 주의

- 워커 재시작 줄 수는 사건 수가 아니라 반복 루프의 크기다.
- 워커 한도 초과는 hermes_gpt12_bot 17,291줄, jiwoo_hermes_bot 1,864줄이었다.
- Nous 429 모델별 관찰은 poolside 273줄, inclusionai 37줄, stepfun 36줄이었다.
- 백업/NAS 전송 실패는 최근 gateway 로그 빈도에는 포함되지 않지만, 기존 복구 감사에서 장기 위험으로 확인됐다.

## 2. 표준 복구 분류표

| 증상 | 먼저 확인 | 표준 복구 | 금지 행동 | 완료 증거 |
|---|---|---|---|---|
| 워커 재시작 루프 | 최초 traceback·종료 원인·PID 반복 | 원인 확인 후 한 번만 수정·재기동 | 원인 없이 restart 반복 | 안정 유지 + 실제 업무 1건 |
| Nous 429 | 키 한도인지 모델 용량인지, 직접 Nous인지 proxy인지 | cooldown·backoff·승인된 후보·NVIDIA 보조 | 특정 모델 무조건 고정 | 429 감소 + provider/model 로그 |
| Telegram 네트워크 | DNS·기본 API·fallback IP·토큰·409 | 네트워크 회복 후 연결 재검증 | 네트워크 오류를 토큰 교체로 처리 | getUpdates/sendMessage 정상 |
| 크론 drift | 생성 당시 snapshot과 현재 모델 | 의도 판정 후 명시적으로 pin/update | drift 경고 무시·일괄 갱신 | 다음 실행 성공 + snapshot 일치 |
| Nous 5xx | upstream인지 로컬 코드인지 | 제한 재시도 후 후보·NVIDIA 보조 | 무한 재시도 | 직접 호출 또는 fallback 200 |
| 빈 응답 | 원문·streaming·파서·모델 재현 | 파서와 모델 안정성 분리 확인 후 fallback | Telegram부터 수정 | 유효 content + probe |
| Telegram 409 | 중복 polling PID·systemd 소유권 | 중복 주체 확인 후 하나만 유지 | 모든 Hermes 프로세스 kill | 단일 polling + 수신 |
| 스킬·도구 미탐색 | active profile skill index·정본 경로 | 정본 이름·경로 정합화 | 없는 스킬 즉석 생성 | 같은 호출 성공 |
| NAS/백업 실패 | 마운트·권한·checksum·로컬 보존 | 로컬 보존·NAS 재전송·복구 drill | 실패 파일 삭제 | checksum + 실제 추출 |

## 3. 공통 복구 절차

1. 보호: 반복 재시작·반복 API 호출·대량 재시도를 멈춘다.
2. 분리: gateway, worker, provider, Telegram, cron, storage, skill 중 하나로 분류한다.
3. 증거 수집: 상태·journal·PID·실제 HTTP 결과를 읽기 전용으로 수집한다.
4. 직접 원인을 확인하기 전에는 수정·재시작하지 않는다.
5. 한 번에 한 조치만 수행한다.
6. active가 아니라 실제 입력→처리→출력을 확인한다.
7. 원인·영향·복구·검증 증거를 incident 기록에 남긴다.
8. 같은 유형이 다시 발생하면 기존 조치를 예방책이 아닌 미완료로 판정한다.

## 4. 필수 검증 명령

```bash
systemctl --user status hermes-gateway.service hermes-llm-proxy.service
systemctl --user show hermes-gateway.service -p MainPID,ExecStart,Environment
ps -ef | rg 'hermes_cli.main|worker.py|uvicorn.*llm_proxy'
journalctl --user -u hermes-gateway.service --since '30 minutes ago' --no-pager
journalctl --user -u hermes-gateway.service --since '30 minutes ago' --no-pager | rg -i 'provider=|model=|fallback|401|429|500|502|503|empty'
curl -sS http://127.0.0.1:18081/health
curl -sS http://127.0.0.1:18081/v1/models
python3 scripts/verify_model_consistency.py
```

## 5. 표준 incident 기록 필드

- incident_id: INC-YYYYMMDD-HHMMSS-short-id
- detected_at: ISO-8601
- component: gateway, worker, provider, telegram, cron, storage, skill 중 하나
- symptom: 사용자에게 보인 증상
- evidence: journal 또는 명령 결과 경로
- root_cause: confirmed, probable, unknown 중 하나
- action: 수행한 최소 복구 조치
- verification: 실제 기능 검증 결과
- rollback: 되돌리기 방법 또는 not-needed
- prevention: 재발 방지 조치
- status: open, recovered, monitoring, closed 중 하나

원인 미확정 상태에서 closed로 기록하지 않는다. 로그 줄 수만으로 사건을 닫지 않는다.

## 6. 개선 표준

### P0 워커 재시작 루프

- 최초 traceback을 보존하고 restart limit을 별도 기록한다.
- 짧은 시간 반복 종료 시 재시작보다 원인 조사 상태로 전환한다.
- gateway active와 worker 업무 성공을 별도로 판정한다.

### P1 Nous 장애

- provider·model·key·task를 한 로그에 기록한다.
- 401/403은 인증·권한, 429는 한도·용량, 5xx는 upstream으로 분리한다.
- 후보 변경은 canary와 실제 probe 후 승인한다.
- Nous 전체 실패 시에만 NVIDIA 보조로 전환한다.

### P1 설정 drift

- 전역·프로필·canonical·registry·cron snapshot을 함께 비교한다.
- 자동 일괄 동기화하지 않고 영향 대상만 명시적으로 갱신한다.

### P1 Telegram

- 네트워크 fallback과 409 중복 polling을 별도 사건으로 기록한다.
- 토큰 교체·프로세스 종료·재시작은 원인 확인 후에만 한다.

### P2 스킬·도구 경로

- active profile과 정본 skill index를 먼저 확인한다.
- 없는 스킬을 즉석에서 만들지 않는다.
- 같은 오류가 2회 이상 반복되면 skill index 또는 경로 drift로 승격한다.

## 7. 장기 유지 기준

- 자동화는 감지·기록까지 우선하고, 모델 변경·대량 재시작·파일 삭제는 자동 실행하지 않는다.
- 복구 성공은 서비스 active가 아니라 실제 업무 결과로 판정한다.
- 같은 장애가 3회 이상 반복되면 복구 문제가 아니라 구조 개선 과제로 승격한다.
- 매월 빈도·평균 복구 시간·사람 개입 횟수·재발 여부를 검토한다.
