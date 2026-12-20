---
유형: area
상태: 확정
검증상태: 검증완료
마지막검증일: 2026-09-06
재검증조건: []
다음행동: ""
근거: []
영향: []
관련조사: []
관련의사결정: []
관련문제사건:
---

# llm-proxy-fallback-verification

- 상태: 확정
- 검증일: 2026-09-06
- owner: supervisor_bot

## 교정 이력 (2026-09-06)
이전: 미확인-조사필요 (2026-08-27 이후 미갱신)
교정: Proxy 동시성 안정화 + Nous Rate Guard + Router 완료 후 검증완료로 승격

## 확인된 사실 (2026-09-06 실측)
- Proxy 포트 18081에서 Nous direct 라우팅 정상 작동
- `/nous/health` 엔드포인트 정상: nous_direct=true, rate_limited=false
- E2E 테스트: 30/30 동시 투자 요청 100% 성공
- Rate Guard: 429 감지→30s 쿨다운→Proxy fallback 동작 확인
- Nous direct → Proxy fallback 경로 자동 전환 정상
- MAX_CONCURRENT=10에서 100% 성공, 20에서 50% 실패 → 안전 한계 10 결정

## 구조
```
task=investment/general/cron → Nous 직접 호출 (NousRateGuard 보호)
task=뉴스/OCR → NVIDIA Proxy 경유
Rate Guard 차단 시 → 자동 Proxy fallback
```

## 관련 AREA
- llm-proxy-runtime-fix-20260825
- proxy-infrastructure-stabilization
- auth-sync-structural-gap-20260824
- provider-rate-limit-429
