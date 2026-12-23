# 2026-09-02 provider 429 연쇄실패

## 트리거
- supervisor_bot 크론 여러 개가 `provider=nous/model=stepfun/step-3.7-flash:free`에 집중되어 있음.
- 실제 실패 job: `dcf73a2ca4bc`, `8160a2ab5272`, 과거 `20b84bfde466`
- 에러 패턴:
  - `HTTP 429: Hold up for a bit, you've exceeded the rate limit on your API key.`
  - `HTTP 429: The requested model is temporarily at capacity upstream.`

## 확인된 실제 상태
- 기본값: `jiwoo_hermes_bot`만 변경, supervisor_bot는 별도 변경 필요
- supervisor_bot 정본 경로: `/home/fred9303/.hermes/resources/config/bots/supervisor_bot.yaml`
- jobs.json snapshot이 None인 job도 있고, 일부는 문자열 스냅샷을 가지고 있음.
- `cronjob` tool로 model/provider 필드를 설정할 수 없음.
- `hermes cron edit <job_id>`는 "Job not found"로 실패. Hermes CLI와 tool이 다른 스토어를 보고 있음.

## 실제로 효과 있었던 수정
1. `hermes config set --profile supervisor_bot model.*`로 기본 모델 변경.
2. `profiles/supervisor_bot/cron/jobs.json`을 직접 열어 다음 필드 갱신:
   - 실패 크론: `model`, `provider`, `base_url`
   - snapshot이 이미 구값인 크론: `model_snapshot`, `provider_snapshot`
3. 일시정지한 크론을 `cronjob action=resume`으로 재개.
4. Gateway 재시작은 내부에서 불가하므로, 다음 cron 실행에서 반영되도록 함.

## 모델 전환 선택
- 기본값: `nvidia/meta/llama-3.2-11b-vision-instruct`
- fallback: `nous/stepfun/step-3.7-flash:free`
- 선택 이유: 이미 image_knowledge_bridge가 NVIDIA 직접 호출을 사용 중이고, watcher venv에서 동작 검증됨.

## 운영 팁
- supervisor_bot jobs.json의 model/provider가 None이면, config 기본값을 그대로 따른다.
- snapshot이 이전 기본값과 다르면 다음 실행에서 fail-closed되므로, config 변경 후 snapshot도 같이 갱신해야 한다.
