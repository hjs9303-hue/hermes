> 공용 스킬: 키링·뮤즈·피클·큐잉이 함께 읽어요. 비밀 값은 적지 않아요. 헤르메스는 명시 선작업만 해요.

---
name: model-instability-recovery
description: 모델 응답이 불규칙하거나 가끔만 작동하는 증상은 대부분 **모델 자체의 불안정**이 원인이다. 응답 경로·메시지 포맷·텔레그램
  발신 문제로 오해하기 쉽지만, 먼저 모델/제공자 상태를 확인한다.
index_description: 모델 응답이 불규칙하거나 가끔만 작동하는 증상은 대부분 **모델 자체의 불안정**이 원인이다. 응답 경로·메시지
  포맷·텔레그램 발신 문제로 오해하기 쉽지만, 먼저 모델/제공자 상태를 확인한다.
trigger:
- 모델
category: ops
metadata_version: 2
status: L2 (Production Ready)
related_skills:
- local-llm-script-integration
- db-canonical-role-separation
- gateway-restart-with-verification
- systemd-operational-verification
- youtube-pipeline-runtime-verification
- news-knowledge-pipeline-operations
- service-restart-loop-investigation
- telegram-operational-verification
---

skill_view(name='5435-knowledge-quality-monitoring')
# Model Instability Recovery

모델 응답이 불규칙하거나 가끔만 작동하는 증상은 대부분 **모델 자체의 불안정**이 원인이다. 응답 경로·메시지 포맷·텔레그램 발신 문제로 오해하기 쉽지만, 먼저 모델/제공자 상태를 확인한다.

## 증상 패턴

- 같은 질문에 답이 있을 때도 있고 없을 때도 있다.
- 응답이 아예 오지 않거나, 오래 걸리다가 끊긴다.
- 로그에 `Empty model resolved ... recovering last-known-good model ...` 경고가 있다.
- `Nous Portal` 인증이 곧 만료되거나, 무료 모델을 사용 중이다.

## 복구 순서

1. 현재 모델 확인
   - `cat ~/.hermes/resources/config/bots/<profile>.yaml | grep -E "default:|provider:"`
   - `hermes status` 로 provider 인증 만료 시각 확인
2. 모델/provider/base_url 정합 확인
   - Hermes의 실제 profile 설정은 다음 두 경로로 교차검증한다:
     - `hermes config get model`
     - `hermes profile show <profile>`
   - CLI 전역 config와 profile-local config가 다를 수 있다. 변경은 profile-local에서 수행한다.
3. Nous provider 모델로 전환할 때
   - 명령:
     - `hermes config set model.default stepfun/step-3.7-flash:free`
     - `hermes config set model.provider nous`
     - `hermes config set model.base_url https://inference-api.nousresearch.com/v1`
   - 확인:
     - `hermes config get model`
     - `hermes profile show <profile>`
   - 반영:
     - `hermes gateway restart`
     - 재시작 후 약 60초 관찰
4. 안정 모델로 전환 또는 fallback_model 추가
   - 안정 모델: `nvidia/nemotron-3-super-120b-a12b`, `deepseek/deepseek-v4-flash`
   - fallback_model 형식:
     ```yaml
     model:
       fallback_model:
         provider: deepseek
         model: deepseek/deepseek-v4-flash
         base_url: https://openrouter.ai/api/v1
     ```
5. Hermes CLI 중복 프로세스 정리
   - `ps -ef | grep pts/.\\+ hermes | grep -v grep | awk '{print $2}' | xargs -r kill`
6. Gateway 재시작
   - `systemctl --user restart hermes-gateway.service`
   - 재시작 후 약 60초 관찰
7. 실제 동작 검증
   - 텔레그램/CLI로 실제 질문 1회
   - 응답 시간/내용이 정상인지 확인

## 텔레그램 inbound 정상인데 모델 응답이 안 보일 때

사용자가 "수신은 되는데 모델응답이 안됨"이라고 보고하는 경우, 텔레그램 경로가 아니라 **LLM 제공자 경로**일 가능성이 높다. 다음 순서로 분리한다.

1. inbound 정상 확인: `gateway.log`에 최근 `inbound message`와 `Sending response`가 실제로 있는지 확인
2. outbound 정상 확인: canonical secret으로 `sendMessage` → `message_id` 확인
3. 프록시 직접 probe: `curl -sS http://127.0.0.1:8080/v1/chat/completions -H "Content-Type: application/json" -d '{"model":"...","messages":[{"role":"user","content":"pong"}],"max_tokens":5}'`
4. 프록시 로그 확인: `journalctl --user -u hermes-llm-proxy.service -n 200` 에서 `provider ... failed, trying next` 또는 `all providers failed:` 패턴 확인
5. providers.yaml 확인: `providers:` 에서 `enabled:` 와 `routing.default.providers:` 순서 확인. 현재 LLM 프록시는 여기 순서대로 시도한다.

이 단계에서 probe가 503이고 `all providers failed:`가 보이면, 원인은 **모델/제공자 경로**다. 텔레그램 재시작은 의미가 없다.

## 절대 금지

- 증상만 보고 응답 경로·메시지 포맷부터 수정하지 않는다.
- 무료 모델을 그대로 두고 계속 재시작만 반복하지 않는다.
- fallback_model 없이 단일 모델에 의존한 채 운용하지 않는다.
- 텔레그램 inbound/sendMessage 테스트를 생략한 채 provider만 바꾸지 않는다. 단, sendMessage가 정상이고 inbound 로그도 정상인 경우에만 provider 쪽으로 집중한다.
- 프록시 404는 모델명 오류일 수 있다. 모델 라우팅 경로를 먼저 확인하고, `/v1/chat/completions` 대신 `/v1/models` 또는 `/health` 응답 여부로 라우팅 유무를 분리해서 판단한다. 단일 404로 "프록시 장애"로 단정하지 않는다.

## 런타임 import 오류 패턴

프록시가 `/health`와 `/v1/models`는 정상이면서 특정 모델에서만 503일 때, 설정보다 **런타임 import 누락**일 수 있다.

확인 순서:
1. `py_compile <proxy_file>` 실행
2. `/v1/models` 200 + `/v1/chat/completions` 특정 모델 503 → import 오류 의심
3. 프록시 로그에서 `NameError`, `ModuleNotFoundError`, `ImportError` 검색
4. 필요시 최소 패치 후 `systemctl --user restart <proxy.service>`

## 프록시 직접 probe 표준

```bash
curl -sS http://127.0.0.1:8080/v1/chat/completions \
  -H 'Content-Type: application/json' \
  -d '{"model":"<provider>/<model>","messages":[{"role":"user","content":"pong"}],"max_tokens":5}'
```

응답 해석:
- 200: 모델 경로 정상
- 404: 라우팅 누락 또는 모델명 오류. provider prefix를 제거/변경해 재시도
- 503: 모델/제공자 장애 또는 프록시 내부 오류. `/v1/models` 200 여부로 프록시 자체 정상 여부 분리
- 401: provider 키 인증 오류
- 408: 타임아웃

## 느려짐/지연 심화 probe (기존 유지)
...

## AGI CLI (agy) 미응답 패턴

봇 로그에 TimeoutError만 있고 agy 프로세스가 살아있으나 응답이 없을 때, **타임아웃을 늘리는 것은 근본 해결이 아니다**. agy 자체가 멈춰있으면 300초든 900초든 의미 없다.

### 확인 순서
1. **agy 직접 실행**: `agy -p "test" --model <model> --effort low --print-timeout 60s`
   - 응답 오면: 봇 코드 문제 (asyncio.wait_for, env, 프로세스 관리)
   - 응답 안 오면: agy/모델/제공자 문제 — 타임아웃 연장 무의미
2. **프로세스 상태 확인**: `ps aux | grep agy` — 실제 agy subprocess가 살아있는지
3. **봇 코드 타임아웃 확인**: `grep -n "wait_for\|timeout" bot.py` — Python 타임아웃과 agy `--print-timeout`이 둘 다 있는지
4. **Python 타임아웃 < agy 타임아웃이면 Python이 먼저 agy를 죽인다** — 이 것이 2026-09-14 패턴

### 이번 세션 사례 (2026-09-14)
- bot.py `asyncio.wait_for(timeout=300)`이 agy `--print-timeout 900s`보다 짧아 Python이 agy를 강제 종료
- 타임아웃 300→900으로 변경했지만 실제 문제는 agy 자체가 응답을 생성하지 못하는 것
- 간단한 "안녕"에도 응답 없음 → 타임아웃 문제 아님
- `agy -p "안녕" --print-timeout 300s` 직접 실행 → "print timeout after 30s with turn in progress" → agy 자체 장애 확인
- 수정: timeout 300초 복원 (900→300), 봇 재시작

### 판정 기준
- `TimeoutError: Antigravity 작업 실행 시간(5분)이 초과` → Python 타임아웃이 agy보다 짧은 것일 수 있음
- 간단한 입력에도 응답 없음 → 타임아웃이 아님, agy/모델 장애
- `agy --print-timeout`을 아무리 늘려도 "partial output"만 반환 → agy 자체 문제, 타임아웃 연장으로 해결 불가

## 모델 선택 규칙

- 기본 모델 우선 검증: 프록시 설정의 기본 모델 1개로 먼저 probe
- 다중 모델 시도는 기본 모델이 실패한 뒤에 진행
- 불필요한 모델 스위칭은 config 변경 가능성을 높이고 추적을 어렵게 만듦

## 환경 특수성

- 이 환경에서 `Nous Portal` 인증은 OAuth 기반이며 만료 후 자동 갱신이 불안정할 수 있다.
- 무료 모델(`:free` suffix)은 응답이 불규칙하고 context length 제한이 변동된다.
- 여러 봇이 동일 프로파일 모델을 공유하므로, 한 봇의 모델 장애가 전체로 퍼질 수 있다.
- Hermes gateway는 여러 worker를 multiplex로 운영하지만, 현재 LLM 트래픽은 `hermes-llm-proxy.service` 로 집중되므로, proxy 503은 전체 봇 응답 실패로 나타난다.
## 참고
- 연관 스킬 로드: ``
- 연관 스킬 로드: `skill_view(name='local-llm-script-integration')`
