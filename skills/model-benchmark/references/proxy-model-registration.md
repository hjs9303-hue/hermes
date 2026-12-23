## 모델 등록과 실제 요청 확인

### 판정
- providers.yaml의 해당 provider models/model_map/context_windows/model_patterns에 구체적 모델명이 없으면, 오래된 프록시는 첫 후보로 조용히 대체해 200을 돌려준다. 새 가드에서는 503 'model not registered'.
- 모델이 등록돼 있어도 업스트림에서 DEGRADED/함수 오류면 503 'model/input mismatch'가 나고 격리된다. 대체가 아니다.
- 등록되고 정상이면 200에 X-Hermes-Model이 요청 모델과 같다.

### 등록 순서
1. 정본 providers.yaml의 해당 provider models/model_map/context_windows/model_patterns에 모델 ID/패밀리/컨텍스트/패턴을 추가한다. 백업 먼저.
2. nous 계열이면 provider enabled=true와 OAuth 토큰/동기화를 확인한다. 토큰은 짧게 만료되므로 sync 후 재기동한다.
3. 프록시를 재기동한다(설정 변경은 재기동 전까지 반영 안 됨). /v1/models에 새 모델이 보이는지, /health의 quarantined_models에 없는지 확인한다.
4. 한 번 실제 요청해 X-Hermes-Model이 요청 모델과 같은지 확인한다. 다르면 그 요청은 표본이 아니다.
5. 업스트림 DEGRADED면 격리 만료 후 재시도하고 원인 함수/모델 상태를 확인한다. 격리 중 다른 후보로 대체되지 않는다(가드 없을 때 주의).
6. 조용한 대체를 막으려면 대체 로직에서 구체적 미등록 모델명을 503으로 막고 'auto'만 폴백하게 한다. 옛 대체 로직은 아카이브.

### 함정
- 등록만 하고 재기동하지 않으면 설정이 안 먹는다.
- 격리된 모델은 '등록됐지만 실패'이지 '미등록'이 아니다. 둘을 섞어 대체 성공으로 오판하지 않는다.
- /v1/models 노출은 카탈로그이고 실제 성공이 아니다. X-Hermes-Model과 200을 함께 본다.
- 토큰 동기화와 재기동을 한 번에 하지 않으면 새 토큰/설정이 안 먹는다.
