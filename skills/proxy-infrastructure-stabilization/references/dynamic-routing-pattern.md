# Dynamic LLM Routing Pattern

## 🎯 핵심 원칙

- **고정 model 우선순위 금지** → score 기반 동적 선택
- **Nous 429 자동 Proxy fallback**
- **NVIDIA 고성능 GPU 우선 활용**

---

## 📊 라우팅 구조

```
작업 유형별 후보군
       ↓
점수 기반 SORT (latency × 429 rate × cache hit)
       ↓
최고점 모델 자동 선택
       ↓
실패/429 시점
       ↓
NousRateGuard → 30초 cooldown → Proxy fallback
```

---

## 🏗️ providers.yaml 패턴

### general (채팅/일반 질문)
```yaml
general:
  candidates:
  - provider: nous
    model: stepfun/step-3.7-flash:free    # Nous 우선
  - provider: nous
    model: poolside/laguna-xs-2.1:free
  - provider: nvidia
    model: gemma-4-31b-it                  # NVIDIA 보완
  - provider: nvidia
    model: nemotron-3-super-120b-a12b
```

### investment (투자 분석)
```yaml
investment:
  candidates:
  - provider: nous        # Nous → NVIDIA fallback 체인
    model: inclusionai/ling-3.0-flash-fin:free
  - provider: nvidia
    model: gemma-4-31b-it
```

### cron (대량 작업)
```yaml
cron:
  candidates:
  - provider: nvidia      # 고부하 → Proxy 우선
    model: nemotron-3.5-lightning-30b-a3b
  - provider: nvidia
    model: nemotron-3-super-120b-a12b
  - provider: nous
    model: poolside/laguna-xs-2.1:free
```

---

## ⚙️ 동적 스코어링 로직

| 요인 | 가중치 | 설명 |
|------|--------|------|
| latency_ms | 0.5x | 낮을수록 좋음 |
| 429_rate | 0.3x | 0에 가까울수록 좋음 |
| cache_hit | 0.2x | 캐시 적중률 |

**점수 = (1/latency) \* (1-429_rate) \* (1+cache_hit)**

---

## 🔄 429 처리 절차

1. Nous API 429 수신
2. NousRateGuard record_429()
3. 30초 cooldown 시작
4. Proxy fallback 자동 트리거
5. NVIDIA로 요청 재전송
6. 성공 시 cooldown 해제