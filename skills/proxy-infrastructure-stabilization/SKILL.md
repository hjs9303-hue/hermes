---
name: proxy-infrastructure-stabilization
description: "Systematic approach to resolving Proxy 503 errors, iron-proxy infrastructure issues, and implementing dynamic score-based model routing in Hermes LLM Gateway"
index_description: "Systematic approach to resolving Proxy 503 errors, iron-proxy infrastructure issues, and implementing dynamic score-based model routing in Hermes LLM Gateway"
trigger:
  - "Proxy 503"
  - "iron-proxy 실행 실패"
  - "LLM 라우팅 동적화"
  - "429 자동 fallback"
  - "providers.yaml 라우팅"
category: ops
metadata_version: 2
status: "L2 (Production Ready)"
related_skills:
  - model-provider-policy
  - llm-endpoint-router
  - model-provider-config-drift-prevention
  - telegram-operational-verification
  - service-restart-loop-investigation
  - youtube-pipeline-runtime-verification
  - cron-operations
---

# Proxy Infrastructure & Dynamic LLM Routing Stabilization

## 🎯 목적
1. **iron-proxy 인프라 복구**: 503 에러 = 구성 문제, Proxy 실행 안 됨
2. **동적 라우팅 구현**: Nous ↔ NVIDIA score 기반 모델 선택

---

## 🔧 핵심 인사이트

### Proxy 503 문제의 진짜 원인
- **동시성 문제 아님** → **YAML/플래그/환경변수 문제**
- `-c` 플래그 → `-config` 플래그로 변경
- `tunnel_port` 필수, `management` 필수, `secrets` 필수

### Nous ↔ Proxy 라우팅 구조
```
Hermes Gateway
       │
  동적 점수화
       │
┌──────┴──────┐
│   Nous      │        │ NVIDIA Proxy │
│ (무료모델)  │ ◄────► │  (고성능GPU)  │
│ 82, 88, 91  │        │  429 감지 시  │
└──────┬──────┘        └──────▲───────┘
       │                     │
       └──────── 429 ────────┘
           자동 전환
```

---

## 📋 실행 절차

### 단계 1: Proxy 인프라 복구
```bash
# 1. Binary 확인
ls -la ~/.hermes/profiles/*/bin/iron-proxy
~/.hermes/profiles/*/bin/iron-proxy --version

# 2. Config 재작성 (iron-proxy v0.39.0 스키ema)
cat > ~/.hermes/proxy/proxy.yaml << 'EOF'
tunnel_port: 9090
management:
  listen: 127.0.0.1:9092
  api_key_env: HERMES_IRON_PROXY_MGMT_KEY
secrets:
  - source:
      type: env
      var: NVIDIA_API_KEY
    replace:
      proxy_value: nvidiatest
    rules:
      - hosts: ["nvapi.nvidia.com"]
EOF

# 3. 환경변수 설정
export NVIDIA_API_KEY="auth.json에서 추출한 값"
export HERMES_IRON_PROXY_MGMT_KEY="임의키"

# 4. 실행 및 포트 확인

> 상세 예시·절차 전체는 `references/detail.md` 참고 (`safe_read.py`로 필요한 줄만 읽기).
