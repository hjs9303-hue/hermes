# Hermes Agent 스킬 분야별 연계 및 파이프라인

> 최종 갱신: 2026-09-08
> 기반: skills_index.json (592개 스킬, quality=0.94)

---

## 1. 운영 관리 (system-maintenance, 177개)

### 핵심 허브
- **skill-library-stewardship** (연결수=283) — 전수조사, 연결 강화, archive 정리, 5년 유지 관리
- **v2-structure-stewardship** (연결수=47) — v2 구조 관리
- **runtime-verification-protocol** (연결수=32) — 런타임 검증 프로토콜

### 하위 그룹별 허브
| 하위그룹 | 스킬 수 | 허브 | 연결수 |
|----------|---------|------|--------|
| skill-library | 2 | skill-library-stewardship | 283 |
| v2-structure | 3 | v2-structure-stewardship | 47 |
| runtime-verification | 2 | runtime-verification-protocol | 32 |
| session-retro | 3 | session-retro-discipline | 18 |
| meta-loop | 2 | meta-loop-verification | 10 |

### 파이프라인
```
스킬 생성 → skill_manage → 인덱스 rebuild → frontmatter_quality_check → 
skill_index_quality_gate → write_back(related_skills 자동 보강) → 
skill-library-stewardship(전수조사) → skill-network-strengthening(연결 강화)
```

### 핵심 연계
- `skill-library-stewardship` ↔ `skill-network-strengthening` (스킬 라이브러리 ↔ 네트워크 강화)
- `skill-library-maintenance` ↔ `skill-library-stewardship` (라이브러리 관리 ↔ 라이브러리 유지보수)
- `runtime-default-governance` ↔ `systemd-operational-verification` (런타임 거버넌스 ↔ 시스템 운영)

---

## 2. 지식 관리 (knowledge-storage, 89개)

### 핵심 허브
- **skill-knowledge-compound-maintainer** (연결수=119) — 지식 파이프라인 유지보수
- **evidence-first-cleanup** (연결수=96) — 증거 우선 정리
- **v2-canonical-path-consolidation** (연결수=91) — v2 정본 경로 통합

### 하위 그룹별 허브
| 하위그룹 | 스킬 수 | 허브 | 연결수 |
|----------|---------|------|--------|
| skill-knowledge | 2 | skill-knowledge-compound-maintainer | 119 |
| evidence-first | 2 | evidence-first-cleanup | 96 |
| v2-canonical | 2 | v2-canonical-path-consolidation | 91 |
| knowledge-pipeline | 3 | knowledge-pipeline-stewardship | 23 |
| youtube-textbook | 2 | youtube-textbook-delivery | 17 |

### 파이프라인
```
지식 수집 → evidence-first → knowledge-pipeline-stewardship → 
v2-canonical-path-consolidation → knowledge-asset-completion-verification → 
skill-knowledge-compound-maintainer(지식 복합 유지보수)
```

### 핵심 연계
- `knowledge-pipeline-stewardship` ↔ `pdf-study-knowledge-pipeline` (지식 파이프라인 ↔ PDF 학습)
- `investment-knowledge-pipeline` ↔ `knowledge-pipeline-closure-verification` (투자 지식 ↔ 지식 폐쇄)
- `knowledge-recall-automation` ↔ `knowledge-memory-hygiene-audit` (지식 회수 ↔ 지식 위생 감사)

---

## 3. 운영 파이프라인 (ops, 60개)

### 핵심 허브
- **youtube-pipeline-runtime-verification** (연결수=220) — YouTube 파이프라인 런타임 검증
- **service-restart-loop-investigation** (연결수=127) — 서비스 재시작 루프 조사
- **systemd-operational-verification** (연결수=47) — systemd 운영 검증

### 하위 그룹별 허브
| 하위그룹 | 스킬 수 | 허브 | 연결수 |
|----------|---------|------|--------|
| youtube-pipeline | 3 | youtube-pipeline-runtime-verification | 220 |
| news-knowledge | 2 | news-knowledge-pipeline-operations | 38 |
| 5435-knowledge | 2 | 5435-knowledge-quality-audit | 3 |

### 파이프라인
```
YouTube 수집 → youtube-pipeline-runtime-verification → 
service-restart-loop-investigation → youtube-pipeline-retro → 
youtube-knowledge-bridge-runner → youtube-education-pipeline
```

### 핵심 연계
- `youtube-pipeline-runtime-verification` ↔ `youtube-pipeline-e2e-retrospective` (런타임 ↔ E2E 회고)
- `news-pipeline-cleanup` ↔ `news-pipeline-transient-retry` (뉴스 파이프라인 정리 ↔ 일시 재시도)
- `telegram-channel-naming` ↔ `telegram-operational-verification` (텔레그램 채널 명명 ↔ 운영 검증)

---

## 4. 변경 실행 (execution-change, 57개)

### 핵심 허브
- **process-success-business-failure-detection** (연결수=63) — 프로세스 성공/비즈니스 실패 감지
- **backup-performance-investigation** (연결수=60) — 백업 성능 조사
- **ops-evidence-based-operations** (연결수=53) — 증거 기반 운영

### 파이프라인
```
변경 요청 → evidence-based-system-modification → 
process-success-business-failure-detection → 
backup-performance-investigation → 
ops-evidence-based-operations → 
improvement-proposal-evidence-standard
```

### 핵심 연계
- `evidence-based-system-modification` ↔ `improvement-proposal-evidence-standard` (증거 기반 수정 ↔ 개선 제안)
- `service-restart-loop-investigation` ↔ `gateway-restart-with-verification` (서비스 재시작 ↔ 게이트웨이 재시작)
- `systemd-operational-verification` ↔ `runtime-default-governance` (systemd 운영 ↔ 런타임 거버넌스)

---

## 5. 정보 수집 (information-collection, 55개)

### 핵심 허브
- **multi-source-ranking-synthesis** (연결수=85) — 다중 소스 순위 합성
- **investigation-first-discipline** (연결수=71) — 조사 우선 규율
- **workaround-root-cause-fix** (연결수=67) — 우회 방안 근본 수정

### 하위 그룹별 허브
| 하위그룹 | 스킬 수 | 허브 | 연결수 |
|----------|---------|------|--------|
| investigation-first | 2 | investigation-first-discipline | 71 |
| investigation-runtime | 2 | investigation-runtime-proof | 14 |
| investigation-map | 3 | investigation-map | 44 |

### 파이프라인
```
문제 발견 → investigation-first-discipline → 
investigation-map → 
multi-source-ranking-synthesis → 
workaround-root-cause-fix → 
improvement-proposal-evidence-standard
```

### 핵심 연계
- `investigation-map` ↔ `investigation-first-enforcement` (조사 지도 ↔ 조사 우선 집행)
- `model-provider-design` ↔ `model-config-drift-prevention` (모델 제공 설계 ↔ 구성 드리프트 방지)
- `provider-fallback-path` ↔ `llm-proxy-runtime-fix` (제공자 폴백 경로 ↔ LLM 프록시 런타임 수정)

---

## 6. 사용자 요청 (user-request, 46개)

### 핵심 허브
- **notification-alert-policy** (연결수=51) — 알림 정책
- **v2-shared-hermes-bot-interface-design** (연결수=51) — v2 공유 봇 인터페이스 설계
- **response-boundary-safety-net** (연결수=48) — 응답 경계 안전망

### 하위 그룹별 허브
| 하위그룹 | 스킬 수 | 허브 | 연결수 |
|----------|---------|------|--------|
| telegram-alert | 2 | telegram-alert-path-verification | 6 |
| telegram-multiplex | 2 | telegram-multiplex-lock-conflict | 7 |
| gateway-restart | 2 | gateway-restart-triage | 7 |

### 파이프라인
```
사용자 요청 → notification-alert-policy → 
v2-shared-hermes-bot-interface-design → 
response-boundary-safety-net → 
telegram-alert-path-verification → 
telegram-multiplex-lock-conflict → 
gateway-restart-triage
```

### 핵심 연계
- `telegram-alert-path-verification` ↔ `telegram-operational-debugging` (텔레그램 알림 경로 ↔ 디버깅)
- `gateway-restart-triage` ↔ `gateway-restart-with-verification` (게이트웨이 재시작 분류 ↔ 검증 포함 재시작)
- `v2-gateway-state-stale-detection` ↔ `v2-shared-hermes-bot-interface-design` (v2 게이트웨이 상태 ↔ v2 인터페이스)

---

## 7. 투자 분석 (investment, 27개)

### 핵심 허브
- **investment-chart-report-contract** (연결수=42) — 투자 차트 보고 계약
- **investment-telegram-delivery** (연결수=32) — 투자 텔레그램 전송
- **fvg-chart-analysis** (연결수=27) — FVG 차트 분석

### 하위 그룹별 허브
| 하위그룹 | 스킬 수 | 허브 | 연결수 |
|----------|---------|------|--------|
| investment-chart | 6 | investment-chart-report-contract | 42 |
| technical-analysis | 4 | technical-analysis-output-contracts | 14 |

### 파이프라인
```
시장 데이터 → fvg-chart-analysis → 
investment-chart-engine-maintenance → 
investment-chart-report-contract → 
investment-telegram-delivery → 
investment-decision-log-idempotency
```

### 핵심 연계
- `investment-chart-report-contract` ↔ `investment-chart-generation` (차트 보고 계약 ↔ 차트 생성)
- `investment-telegram-delivery` ↔ `telegram-gateway-ops` (투자 텔레그램 전송 ↔ 텔레그램 게이트웨이)
- `investment-replay-standard` ↔ `investment-technical-analysis-e2e` (투자 리플레이 ↔ 기술 분석 E2E)

---

## 8. 분석 판단 (analysis-judgment, 27개)

### 핵심 허브
- **session-inefficiency-analysis** (연결수=36) — 세션 비효율 분석
- **skill-utilization-verification** (연결수=36) — 스킬 활용 검증
- **audit-execution-gate** (연결수=13) — 감사 실행 게이트

### 파이프라인
```
세션 비효율 감지 → session-inefficiency-analysis → 
skill-utilization-verification → 
audit-execution-gate → 
improvement-proposal-evidence-standard
```

### 핵심 연계
- `session-inefficiency-analysis` ↔ `session-retro-infinite-buying-20260828` (세션 비효율 ↔ 무한 매수 회고)
- `skill-utilization-verification` ↔ `skill-library-stewardship` (스킬 활용 검증 ↔ 라이브러리 유지보수)
- `investigation-first-intent-parsing` ↔ `investigation-first-discipline` (의도 파싱 ↔ 조사 우선)

---

## 9. 거버넌스 (governance, 22개)

### 핵심 허브
- **skill-network-strengthening** (연결수=64) — 스킬 네트워크 강화
- **investigation-cache-architecture** (연결수=27) — 조사 캐시 아키텍처
- **skill-network-compound-maintenance** (연결수=19) — 스킬 네트워크 복합 유지보수

### 파이프라인
```
거버넌스 감사 → skill-network-strengthening → 
investigation-cache-architecture → 
skill-network-compound-maintenance → 
canonical-structure-governance → 
runtime-default-governance
```

### 핵심 연계
- `skill-network-strengthening` ↔ `skill-library-stewardship` (네트워크 강화 ↔ 라이브러리 유지보수)
- `investigation-cache-architecture` ↔ `session-investigation-auto-promotion` (조사 캐시 ↔ 세션 조사 자동 승격)
- `canonical-structure-governance` ↔ `runtime-ssot-governance` (정본 구조 거버넌스 ↔ 런타임 SSOT 거버넌스)

---

## 10. 스킬 생성부터 관리까지의 전체 파이프라인

```
┌─────────────────────────────────────────────────────────────────┐
│ 1. 스킬 생성 (skill_manage)                                      │
└─────────────────────┬───────────────────────────────────────────┘
                      ▼
┌─────────────────────────────────────────────────────────────────┐
│ 2. 인덱스 재생성 (skills_index_rebuild.py)                        │
│    • 3개 루트 스캔 (skills/, profiles/*/skills/, governance/RULE/skills/) │
│    • related_skills 자동 파생 (body + frontmatter)                │
│    • _derive_category_from_path() 카테고리 추출                   │
│    • 중복 방지 (governance/RULE/ 우선)                            │
└─────────────────────┬───────────────────────────────────────────┘
                      ▼
┌─────────────────────────────────────────────────────────────────┐
│ 3. 품질 검사 (frontmatter_quality_check.py)                       │
│    • YAML 파싱 오류 확인                                          │
│    • description/trigger/related_skills 필드 검증                 │
│    • result: PASS/FAIL                                            │
└─────────────────────┬───────────────────────────────────────────┘
                      ▼
┌─────────────────────────────────────────────────────────────────┐
│ 4. 품질 게이트 통과 (skill_index_quality_gate.py)                 │
│    • empty_related = 0                                            │
│    • trigger_coverage = 100%                                      │
│    • quality_score ≥ 0.90                                        │
│    • PASS → exit 0 / FAIL → exit 1                               │
└─────────────────────┬───────────────────────────────────────────┘
                      ▼
┌─────────────────────────────────────────────────────────────────┐
│ 5. Write-back (skills_index_rebuild.py 내부)                      │
│    • frontmatter related_skills 동기화                            │
│    • body에 skill_view/skill_manage 호출 추가 (## 참고 섹션)        │
│    • _write_back, _body_ref_added 카운터 출력                     │
└─────────────────────┬───────────────────────────────────────────┘
                      ▼
┌─────────────────────────────────────────────────────────────────┐
│ 6. 연결 강화 (skill-network-strengthening 워크플로우)              │
│    • Stage 1-9: 네트워크 진단 → frontmatter 정제 → hub 연결       │
│    • weak skill 강화 (same category peer → 2-hop → hub)          │
│    • body 참조 추가 (skill_view 호출)                              │
│    • bad-link audit                                              │
└─────────────────────┬───────────────────────────────────────────┘
                      ▼
┌─────────────────────────────────────────────────────────────────┐
│ 7. 라이브러리 관리 (skill-library-maintenance 워크플로우)          │
│    • Triage: core/archive/policy 분류                             │
│    • Move: 정책 스킬 → governance/RULE/skills/                    │
│    • Archive: 비활성 → skills/archive/                            │
│    • Rebuild: core-only 인덱스                                    │
│    • Verify: --core 모드 품질 게이트                              │
└─────────────────────┬───────────────────────────────────────────┘
                      ▼
┌─────────────────────────────────────────────────────────────────┐
│ 8. 5년 유지보수 (skill-library-stewardship 워크플로우)             │
│    • 전수조사: usage.calls=0 스킬 식별                            │
│    • 연결 강화: weak connection 보강                               │
│    • archive 정리: 오래된 스킬 보관                                │
│    • 5년 유지 관리: 정기 검토                                      │
└─────────────────────────────────────────────────────────────────┘
```

### 지원 도구
| 도구 | 역할 | 실행 시점 |
|------|------|-----------|
| `skills_index_rebuild.py` | 인덱스 재생성 | 스킬 생성/변경 시 |
| `frontmatter_quality_check.py` | 품질 사전 검사 | rebuild 전 |
| `skill_index_quality_gate.py` | 품질 게이트 | rebuild 후 |
| `skill_view(name=...)` | 스킬 로드 | 런타임 |
| `skill_manage` | 스킬 생성/수정/삭제 | 런타임 |

### `.gitignore` Whitelist
```gitignore
!.hermes/scripts/skills_index_rebuild.py
!.hermes/scripts/frontmatter_quality_check.py
!.hermes/scripts/skill_index_quality_gate.py
```

---

## 11. 카테고리별 스킬 수 요약

| 순위 | 카테고리 | 스킬 수 | 허브 | 허브 연결수 |
|------|----------|---------|------|-------------|
| 1 | system-maintenance | 177 | skill-library-stewardship | 283 |
| 2 | knowledge-storage | 89 | skill-knowledge-compound-maintainer | 119 |
| 3 | ops | 60 | youtube-pipeline-runtime-verification | 220 |
| 4 | execution-change | 57 | process-success-business-failure-detection | 63 |
| 5 | information-collection | 55 | multi-source-ranking-synthesis | 85 |
| 6 | user-request | 46 | notification-alert-policy | 51 |
| 7 | investment | 27 | investment-chart-report-contract | 42 |
| 8 | analysis-judgment | 27 | session-inefficiency-analysis | 36 |
| 9 | governance | 22 | skill-network-strengthening | 64 |
| 10 | archive | 8 | model-config-drift-retrospective | 9 |
| 11 | verification | 5 | youtube-knowledge-pipeline | 13 |
| 12 | knowledge | 3 | knowledge-pipeline-stewardship | 23 |

---

## 12. 6개 대분류별 핵심 연계 맵

```
运营管理 ──────── 지식관리
   │                    │
   │ skill-library-     │ knowledge-pipeline-
   │ stewardship        │ stewardship
   │                    │
   ▼                    ▼
运营管道 ──────── 변경실행
   │                    │
   │ youtube-pipeline-  │ evidence-based-
   │ runtime-verification│ system-modification
   │                    │
   ▼                    ▼
정보수집 ──────── 사용자요청
   │                    │
   │ investigation-     │ notification-
   │ first-discipline   │ alert-policy
   │                    │
   ▼                    ▼
투자분석 ──────── 분석판단
   │                    │
   │ investment-chart-  │ session-
   │ report-contract    │ inefficiency-
   │                    │ analysis
   │
   ▼
거버넌스
   │
   │ skill-network-
   │ strengthening
   │
   └────── 모든 분야 연결
```
