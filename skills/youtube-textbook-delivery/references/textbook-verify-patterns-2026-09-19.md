# Textbook Verification Patterns (2026-09-19)

## Context
During sRILHNf2AsU textbook review, `textbook_verify.py::verify_result()` flagged the review section (복습) twice:
1. First: excessive `###` headers in 복습 section → FAIL
2. Second: bold markers `**` in 복습 section → FAIL

## Root Cause
- `verify_result()` scans ALL `### ` patterns in the entire file, including inside `## 복습`
- `#### 1. 핵심 요약` contains `### ` (first 3 chars match) → detected as excessive header
- `**키워드**` in list items detected as emphasis markers → FAIL

## Fix Applied
- Removed ALL `#` headers inside `## 복습` section → use plain numbered lists
- Removed ALL `**bold**` markers inside `## 복습` section → use plain text
- After fix: verification PASSED

## Verification Rules for 복습 Section
1. NO `#` headers of any level (`#`, `##`, `###`, `####`, `#####`)
2. NO `**` bold markers anywhere in the section
3. Use `1. 2. 3.` numbered lists or plain text
4. Section structure (5 subsections):
   - 1. 핵심 요약 (3줄 정리)
   - 2. 질문과 답변
   - 3. 사례 연구
   - 4. 핵심 질문 (자기 점검용)
   - 5. 실전 액션 아이템

## Verified State
- File: `/home/fred9303/.hermes/knowledge/textbooks/general/저는 주식 팔고 현금만 들고 있습니다(ft.미국주식인사이더).md`
- Size: 24,548 bytes / 209 lines
- Verification: PASSED (9 sections, 복습 957 chars)
- No `###` patterns in file (grep: 0 matches)
- No `**` in 복습 section (verified via line-by-line scan)