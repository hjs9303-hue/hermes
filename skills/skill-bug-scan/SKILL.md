---
name: skill-bug-scan
description: N100 전팀 공용 0토큰 스킬·문서 정합성 검사기(퇴역 에이전트명 및 옛 보관 경로 잔존, 중복 스킬·깨진 링크, 공유/00_공용스킬_통합.md 5대 규칙 불일치 탐지).
---

# skill-bug-scan (전팀 공용 표준 · 스킬·문서 4종)

## 실행 명령
- 빠른 점검: `python3 ~/.hermes/scripts/skill_bug_scan.py`
- JSON 출력: `python3 ~/.hermes/scripts/skill_bug_scan.py --json`

## 탐지 패턴
1) `retired_names_residual` — 퇴역 에이전트명 및 옛 보관 경로 잔존 탐지
2) `duplicate_skill_name` — `skills/*/SKILL.md` frontmatter `name:` 중복 탐지
3) `broken_skill_link` — `SKILL.md` 내 깨진 로컬 절대경로 링크 탐지
4) `shared_skill_5rules_mismatch` — `공유/00_공용스킬_통합.md` 5대 규칙 불일치 및 6,000B 초과 탐지
