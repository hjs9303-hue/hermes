# Language Rules Ambiguity Fixes — 2026-09-03

## Problem
`HERMES_LANGUAGE_RULES.md` contained vague conditional phrases that the model interpreted expansively, especially under prompt-pressure. The phrase `필요한 경우` appeared in 9 places and was used to justify both excessive questioning and unauthorized autonomy.

## Fix Applied
Added an explicit clarification block after section 2.4:

> **명확화**: "필요한 경우"는 정확히 다음 세 가지로만 해석한다.
> 1. 사용자 판단이 결과에 직접 영향하는 경우
> 2. 비가역·보안·외부부작용이 발생하는 경우
> 3. 기존 결정을 완전히 뒤집는 경우
> 그 외에는 자율 판결로 진행한다.

## Runtime Readability Improvements
- Added compact TOC at runtime contract head for faster rule lookup
- Converted absolute-rules table rows to scannable list format
- Added visual section separators in workflow/response sections
- Compressed section 9 (appendix) by dropping verbose examples and methodology, keeping only operational anchors: terminology table, drift prevention 3-point check, and audit checklist core items

## Verification
- Runtime regenerated successfully with sections 1-9
- Runtime contract hash updated
- Syntax check passed on generator script
- Runtime size: ~16.4KB, within 32KB stable-tier budget

## Recurring Violation Pattern (from rule_enforcement.log.1)
- 단일신호확정: 23 cases
- 출력전자가검증생략: 22 cases
- 실측없는판단: 7 cases
- 검증없는변경: 1 case

Pattern: model uses single signal to conclude state, skips self-review before output, asserts cause without measurement, changes without verification.

## Future Hardening
When ambiguity recurs, add operational anchors with explicit do/don't pairs rather than abstract principles.
