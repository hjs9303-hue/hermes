# Session 2026-08-05 Evidence Truncation Pitfall

## Problem
`session_start_verify.py` added 증거 extraction from `evidence_authority` finding. Initial implementation parsed the full JSON output, but `run_module()` truncates stdout to 500 chars. This caused `json.loads()` to fail silently, leaving 증거 fields empty.

## Root Cause
`run_module()` in `session_start_verify.py`:
```python
findings.append({'check': name, 'status': 'PASS', 'output': stdout[:500]})
```

The `evidence_authority.py` output is a multi-line JSON >500 chars. Truncation breaks JSON parsing.

## Fix
Use regex extraction instead of full JSON parse:
```python
m_ts = re.search(r'"timestamp":\\s*"([^"]+)"', ea_output)
m_path = re.search(r'"snapshot_path":\\s*"([^"]+)"', ea_output)
```

This works because the needed fields (`timestamp`, `snapshot_path`) appear early in the output, before the 500-char cutoff.

## Secondary Issue: Check Name Mismatch
`run_module()` stores check as `'evidence_authority.py'` (with extension), but the extraction code looked for `'evidence_authority'` (without extension). Fixed by matching both:
```python
evidence_authority = next((f for f in findings if f['check'] in ('evidence_authority', 'evidence_authority.py')), {})
```

## Lesson
When extracting structured data from truncated tool output:
1. Assume stdout truncation exists in wrapper functions
2. Prefer regex/re search over full JSON parse for early-appearing fields
3. Verify the exact `check` name string used by the 실행기
