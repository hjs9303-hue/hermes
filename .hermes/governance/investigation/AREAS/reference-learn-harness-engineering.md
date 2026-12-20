유형: area
상태: 미확인
검증상태: 미검증
마지막검증일: 2026-08-30
재검증조건: []
다음행동: ""
근거: []
영향: []
관련조사: []
관련의사결정: []
관련문제사건:


## 상태: 미확인
# learn-harness-engineering 흡수 정리

> 외부 레포: https://github.com/walkinglabs/learn-harness-engineering
> 실측일: 2026-08-20
> 상태: 참고 문서만 저장, 런타임 변경 없음

## 핵심 프레임워크

이 레포는 "모델이 아니라 하니스가 신뢰성을 만든다"는 관점에서 AI 코딩 에이전트 운영 환경을 5개 서브시스템으로 분류한다.

- Instructions: AGENTS.md / CLAUDE.md 등 시작 지시문
- State: progress.md / feature_list.json / git log 등 상태 추적
- Verification: test / lint / type-check / smoke-run / e2e
- Scope: 한 기능씩(WIP=1), overreach 방지
- Session Lifecycle: init → 작업 → clean-state → handoff

## 흡수 판정

### ALREADY_COVERED
- Instructions → Hermes governance/ops 스킬군과 1:1 대응
- State → ops skill들과 대응
- Verification → runtime-verification-protocol 등 존재
- Scope → 여러 scope-control 스킬 존재
- Session Lifecycle → session-close-protocol 등 존재

### COMPLEMENT
1. **audit-harness.sh 노이션**: Node.js 없이 repo 파일만 읽어 5대 서브시스템 존재 여부를 자동 진단. Hermes에는 이 관점의 repo-only audit이 없다.
2. **최소 산출물 체크리스트**: AGENTS.md + feature_list.json + progress.md + init.sh + session-handoff 5개 파일만으로 최소 하니스를 완성하는 관점. Hermes의 session handoff/clean-state 흐름과 직접 매칭.

### CONFLICT
- 없음

## Hermes 스킬 매핑

| LHE 개념 | Hermes 스킬/규칙 |
|----------|------------------|
| Instructions | governance-ssot / hermes-tool-runtime-proof |
| State | session-memory-lifecycle / progress tracking |
| Verification | runtime-verification-protocol / ops-completion-gate |
| Scope | pipeline-core-vs-followup-boundary / WIP=1 |
| Session Lifecycle | session-close-protocol / session-evidence-transfer |
| audit-repo-only | ops-evidence-based-operations / v2-operational-verification |

## 참고: Frontier Harness Breakdowns (2026-08 최신)

- Pi: minimal kernel + programmable expansion + context engineering
- Claude Code: four-layer memory, five-level compaction, hooks, sub-agent isolation
- Codex: repository as source of truth, AGENTS.md as directory page, worktree isolation
- DeepSeek: everything-is-a-plugin, capability seams, event pipeline

이 중 "repository as source of truth"와 "agent-readable workspace"는 Hermes의 정본/실행경로 우선 규칙과 일치한다.

## 참고: anthropics/claude-cookbooks (미확인)

- URL: https://github.com/anthropics/claude-cookbooks
- 라이선스: MIT
- 언어: Jupyter Notebook
- 최근 푸시: 2026-08-19
- 주요 디렉터리(실측): `skills/`, `patterns/`, `tool_use/`, `observability/`, `coding/`, `managed_agents/`, `extended_thinking/`, `cost_optimization/`, `evals/`, `finetuning/`, `multimodal/`, `claude_agent_sdk/`
- 미확인: README 본문, `CLAUDE.md`, `registry.yaml`, 각 cookbook 실내용, skills/ 내부 스킬 정의
- 흡수 판정: 자료 부족으로 현재는 참고만. 추후 `patterns/`, `tool_use/`, `observability/`, `skills/`만 선별 실측 후 Hermes 매핑 검토.

## 후속 검토 포인트

- audit-harness.sh 패턴을 Hermes ops에 단일 스킬로 추가할지 여부
- harness-creator의 최소 artifact 체크리스트를 Hermes session template에 반영할지 여부
- claude-cookbooks의 `patterns/`, `tool_use/`, `observability/`, `skills/` 실측 후 COMPLEMENT 항목 보충
- agenticSeek: 구조적 패턴만 참고. GPL-3.0이므로 코드 직접 반영은 보류.
- openai/simple-evals: 모듈화 eval 러너 패턴 참고. MIT이나 현재는 구조 관찰만.
- andrewyng/context-hub: 문서/컨텍스트 허브. MIT, 구조 관찰만. 주요 디렉터리: cli/, content/, docs/, scripts/. docs/ 에 design/content-guide/feedback-and-annotations 존재. skills/ 관점은 Hermes skill registry 참고 가능.
