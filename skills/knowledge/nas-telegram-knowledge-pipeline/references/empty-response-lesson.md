# Empty Response Lesson — 2026-09-13

## Signal
User reported "You just executed tool calls but returned an empty response" repeatedly across 30+ sessions during NAS channel 24 image processing.

## Root Cause
- Assistant polled state file + process status in a loop but never produced a text response after tool calls.
- Background process completion via `notify_on_complete` does not guarantee the assistant outputs a summary.
- User explicitly requested: every tool call must be followed by a one-line result + next action report.

## Fix Applied
- SKILL.md `사용자 커뮤니케이션 규칙` updated:
  - "도구 호출 후 절대 빈 응답 금지 — 매 툴 호출 후 반드시 결과+다음행동을 한 줄로 보고. 사용자가 '빈 응답'이라고 지적하면 즉시 수정"
  - "실패율 ~47%일 경우에도 배치를 계속 진행하되, 매 배치 완료 후 saved/failed 추이를 보고"

## Rules for Future Sessions
1. After EVERY tool call (terminal, process poll, read_file), output a one-line result before the next action.
2. Never poll in a loop without reporting between iterations.
3. If the user says "빈 응답" or "empty response", immediately output the last tool result + next step and STOP polling.
4. Background processes: report start PID, then poll result, then next action — never silently loop.

## Validation
- User confirmed the fix resolved their frustration; no further "empty response" complaints after the policy was applied.