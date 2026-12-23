# Prompt Injection Pattern: YAML frontmatter → Meaningful Header

## Problem
`system_prompt.py` was extracting only the first 4 lines of `HERMES_LANGUAGE_RULES.md`:
- `---`
- `version: 6.3`
- `status: official`
- `ssot: true`

This meant the model saw metadata but not the actual rules. Output remained stiff because the enforcement text never reached the 프롬프트.

## Root Cause
The injection code stopped at the YAML frontmatter boundary without descending into the first rule section (`## 1. 기본 원칙`).

## Fix Pattern
1. Read the full SSOT file.
2. Skip YAML frontmatter (`---` ... `---`).
3. Extract from the first content line up to the first meaningful section header (`## 1. 기본 원칙` or equivalent).
4. Inject into `post_workspace_parts` after `nous_subscription_prompt`.

## Verification
- The injected block must contain the first rule header text, not just metadata.
- `pytest tests/agent/test_system_prompt.py -q` must pass.
- Cross-check: compare injected block bytes with the SSOT file's actual header bytes.

## Lesson
A loader docstring saying "shared by all bots" does not prove 런타임 injection. Grep the call site and inspect the actual injected text.
