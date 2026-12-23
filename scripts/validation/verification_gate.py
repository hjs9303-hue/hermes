#!/usr/bin/env python3
"""
verification_gate: static schema + path validation for jobs.json.
Checks:
- JSON parseable
- required keys present
- script paths exist
- no absolute paths in script
- no $(date) literal in prompt
- enabled_toolsets is list if present
"""
from pathlib import Path
import json
import sys

JOBS = Path.home() / '.hermes/cron/jobs.json'
REQUIRED = {'id','name','schedule','script','prompt','enabled'}

def main():
    if not JOBS.exists():
        print('FAIL: jobs.json missing')
        return 2
    try:
        data = json.loads(JOBS.read_text())
    except Exception as e:
        print(f'FAIL: json parse error: {e}')
        return 2
    jobs = data.get('jobs', [])
    if not isinstance(jobs, list):
        print('FAIL: jobs is not a list')
        return 2
    errors = []
    for i, job in enumerate(jobs):
        miss = REQUIRED - set(job.keys())
        if miss:
            errors.append(f'job[{i}] missing keys: {sorted(miss)}')
        script = job.get('script','')
        if not script:
            # 허용: prompt 기반 agent 잡(no_agent=False, prompt 존재)
            if job.get('no_agent', False) is False and job.get('prompt'):
                pass
            else:
                errors.append(f'job[{i}] empty script')
        elif Path(script).is_absolute():
            errors.append(f'job[{i}] absolute script: {script}')
        else:
            # Derive hermes root from JOBS path to avoid cron HOME mismatch
            _hermes_root = JOBS.parent.parent
            _scripts_dir = _hermes_root / 'scripts'
            # Preserve nested script paths.  Using only the basename makes a
            # valid scripts/knowledge_base/<file> job look missing and turns
            # the global verification gate red.
            if not (_scripts_dir / Path(script)).exists():
                # Disabled/paused historical jobs cannot execute. Keep them
                # visible for cleanup without making the live gate fail.
                if job.get('enabled', False) or job.get('state') not in {'paused', 'completed'}:
                    errors.append(f'job[{i}] script not found: {script}')
        prompt = job.get('prompt','') or ''
        if '$(' in prompt:
            errors.append(f'job[{i}] prompt contains $(...): {prompt[:60]}')
        et = job.get('enabled_toolsets')
        if et is not None and not isinstance(et, list):
            errors.append(f'job[{i}] enabled_toolsets not list')
    if errors:
        print('FAIL:')
        for e in errors:
            print(' ', e)
        return 1
    print(f'PASS: jobs={len(jobs)}')
    return 0

def run(policy, hermess_root, profiles, auto_repair):
    """Wrapper for verification_gate.main() to match validation module interface."""
    import sys
    from io import StringIO
    global JOBS
    
    old_argv = sys.argv
    old_stdout = sys.stdout
    sys.argv = ["verification_gate"]
    captured = StringIO()
    sys.stdout = captured
    
    # Temporarily patch jobs path to use hermess_root
    old_jobs = JOBS
    JOBS = hermess_root / "cron" / "jobs.json"
    
    try:
        ret = main()
        output = captured.getvalue()
    finally:
        sys.argv = old_argv
        sys.stdout = old_stdout
        JOBS = old_jobs
    
    findings = []
    syncs = []
    if ret != 0:
        for line in output.strip().splitlines():
            if line.startswith("FAIL:") or line.startswith("FAIL ") or line.startswith("  job["):
                findings.append(("ERROR", line))
            elif line.startswith("PASS:"):
                syncs.append(line)
    return findings, syncs


if __name__ == '__main__':
    sys.exit(main())
