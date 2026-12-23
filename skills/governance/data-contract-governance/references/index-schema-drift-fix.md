# INDEX.yaml Schema Drift Fix — Lesson

## What happened

`decision_trace.py` wrote `INDEX.yaml` as JSON:
```json
{"decisions":[{"id":"TRACE-001"}],"last_trace_id":"TRACE-001"}
```

`_next_id()` read it as plain text:
```text
last_trace_id: TRACE-001
```

Result: `_next_id()` failed to parse JSON, returned `TRACE-001` again, and created duplicate trace files. Dashboard then saw 0 traces because it expected `decisions[]`.

## Root cause

Same-모듈 write/read 계약 드리프트. The writer and reader in the same 모듈 used different formats for the same file.

## Fix applied

1. Schema lock file added: `거버넌스/decisions/decision_index_schema.yaml`
2. `_next_id()` and `_update_index()` both use JSON 계약
3. Index repair: rebuild from actual `TRACE-*.yaml` file list
4. Dashboard defensive read: `DATA_SCHEMA_WARNING` instead of silent 0

## Rule

For any shared index/레지스트리 file:
- Define one schema 계약 file adjacent to it
- Writer and reader must use the same parse path
- Never mix JSON write with line-based read in the same 모듈
- After repair, validate round-trip: write → read → count matches actual files
