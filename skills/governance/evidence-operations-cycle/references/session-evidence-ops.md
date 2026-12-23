# Session-specific 증거 ops references

## File paths
- 거버넌스/findings/{OPEN,ACKNOWLEDGED,FIXING,VERIFIED,CLOSED}/FIND-*.json
- 거버넌스/기준선/known_issues.yaml
- 거버넌스/증거/dependency_graph.yaml
- 거버넌스/증거/impact/ (impact reports, when persisted)
- 거버넌스/decisions/TRACE-*.yaml
- 런타임/레지스트리/snapshot_hashes.jsonl

## Subprocess patterns for dependency_graph.py
- subprocess.run([... 'script_name.py' ...])
- run_module('script_name.py')
- SCRIPTS / 'script_name.py'

## Core file list (is_core=True in impact_analyzer.py)
- scripts/reality_gate.py
- scripts/evidence_authority.py
- scripts/session_start_verify.py
- scripts/change_gate.py
