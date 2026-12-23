# Stable-tier Prompt Budget — 2026-09-03 Session Detail

## 문제
- 모든 봇이 `stepfun/step-3.7-flash:free` 단일 모델
- stable tier: SOUL_COMMON + 런타임 규칙 + 스킬 인덱스 + 각종 가이드가 합쳐져 부피 큼
- 실제 API 입력 토큰이 23,889~60,989로 급등
- `rule_enforcement.log`에 규칙 위반이 반복
- 직접 "규칙을 못읽는다" 오류는 없지만, 입력 토큰 61k 근처에서 규칙 밀림 가능성 확인

## 해결: 3축 구조
1. **스킬 인덱스 예산 렌더링**: 134개 스킬일 때 설명 80자 트리밍
2. **Skills 프롬프트 상한**: `HERMES_SKILLS_PROMPT_BUDGET` 기본 10,000자
3. **Stable-tier 전체 상한**: `HERMES_STABLE_PROMPT_BUDGET` 기본 32,000자
4. **규칙 위반 피드백 루프**: `rule_enforcement.log.1` 최근 40줄 스캔 → stable tier 경고 추가

## 코드 변경
- `agent/prompt_builder.py::build_skills_system_prompt()`: 설명 트리밍 + budget gate
- `agent/system_prompt.py::build_system_prompt_parts()`: rule feedback loop + stable budget gate

## 환경변수
```bash
HERMES_SKILLS_PROMPT_BUDGET=10000
HERMES_STABLE_PROMPT_BUDGET=32000
```

## 검증
- syntax: `python3 -m py_compile` 통과
- stable tier 추정: 약 46KB → 트리밍 후 skills 13KB + stable 상한 32KB로 관리
