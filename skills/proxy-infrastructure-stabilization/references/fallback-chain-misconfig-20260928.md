# Fallback Chain Misconfig — 2026-09-28 실측 레시피

## 증상
```
Rate limited — switching to fallback provider... (반복)
⚠️ Provider unreachable — switching to fallback provider...
⏱️ 요청이 잠시 많아 처리 중입니다.
```
Telegram에 rate-limit 메시지가 반복 표시, 작업이 끊김.

## 진단 절차 (순서대로)

### 1. 어떤 체인이 있는지 확인
```bash
grep -n "fallback_providers\|fallback_chain" ~/.hermes/config/routing_preference.yaml
grep -n "fallback_providers" ~/.hermes/resources/config/bots/jiwoo_hermes_bot.yaml
```

### 2. gateway가 실제로 읽는 파일 확인
gateway 프로세스: `ps aux | grep hermes_cli.main`
그 프로세스의 `llm_policy_file` 값 읽기 — bots/jiwoo_hermes_bot.yaml에 있음.
`routing_preference.yaml`은 이 경로를 통해 간접 로드됨.

### 3. 동일 공급자 연쇄 확인
fallback_providers 전부 `provider: nous`면 → Nous가 막히면 전부 막힘.
서로 다른 물리적 공급자(nvidia, openai 등)가 있어야 함.

### 4. 모델 존재 여부 + 연결 확인
```python
# gateway 프로세스 env에서 키 가져와서 직접 테스트
with open(f'/proc/{gateway_pid}/environ') as f:
    env = dict(v.split('=',1) for v in f.read().split('\0') if '=' in v)
key = env.get('NVIDIA_API_KEY','')
# NVIDIA: curl https://integrate.api.nvidia.com/v1/models
# Nous: 직접 호출 불가 (키 없는 환경에서 401)
```

### 5. 지연 시간 측정
실측 결과 (2026-09-28):
- nvidia/nemotron-3-super-120b-a12b: 0.28s ✓
- meta/llama-3.2-11b-vision-instruct: 0.42s ✓
- nvidia/nemotron-3-ultra-550b-a55b: 0.91s ✓
- google/gemma-4-31b-it: 10s TIMEOUT ✗

## 수정 패턴

**폴백 체인 구조:**
```yaml
fallback_providers:
  - provider: nvidia          # 1순위: NVIDIA GPU
    model: nvidia/nemotron-3-super-120b-a12b
    base_url: https://integrate.api.nvidia.com/v1
    key_env: NVIDIA_API_KEY
  - provider: nvidia          # 2순위
    model: meta/llama-3.2-11b-vision-instruct
    base_url: https://integrate.api.nvidia.com/v1
    key_env: NVIDIA_API_KEY
  - provider: nous            # 마지막: Nous (rate-limit 시)
    model: inclusionai/ling-3.0-flash-sante:free
```

**3-file 동기화:**
- `~/.hermes/config/config.yaml` — fallback_providers
- `~/.hermes/config/routing_preference.yaml` — 정책 정본 (llm_policy_file)
- `~/.hermes/resources/config/bots/jiwoo_hermes_bot.yaml` — gateway 직접 읽는 파일

## 자주 빠지는 함정
1. **dead model**: `meituan/longcat-2.0:free` → 404, 체인 중단 원인
2. **같은 공급자 반복**: nous 3개 연속 = 폴백 무효
3. **gemma-4-31b-it**: 10초 타임아웃 → 체인 맨 앞에 두면 전체 지연
4. **NVIDIA_API_KEY 누락**: gateway 프로세스 env에 있어야 함 (보통 .env 또는 systemd Environment=)

## 적용 확인
```bash
# gateway 재시작 없이: routing_preference.yaml은 llm_policy_file로 실시간 로드
# bots/jiwoo_hermes_bot.yaml의 fallback_providers는 다음 에이전트 생성 시 적용
# 적용 후 에러 로그: grep "Fallback provider resolved" /home/fred9303/.hermes/runtime/jiwoo_hermes_bot/logs/gateway.log
```