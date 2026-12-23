#!/usr/bin/env python3
"""
cron_and_config_linter.py - Static Pre-flight Integrity Gate for Hermes.

Checks:
1. cron/jobs.json:
   - File paths in `script` exist.
   - Scripts invoked in `prompt` exist.
   - Referenced `skills` exist in skills/ directory and have SKILL.md.
2. config.yaml:
   - Valid YAML syntax.
   - No unknown/deprecated keys under providers.
3. crontab 단순화B 규칙 (매분 금지·지표 단일 러너·아침 보고 통합).
4. Systemd user units (~/.config/systemd/user/*.service):
   - ExecStart target files exist and are accessible.

Exit code 0 on PASS, 1 on FAIL.
"""

import json
import os
import re
import sys
from pathlib import Path
import yaml

HERMES_HOME = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes"))
SYSTEMD_USER_DIR = Path.home() / ".config" / "systemd" / "user"


def check_cron_jobs() -> tuple[list[str], list[str]]:
    """Verify cron/jobs.json static integrity."""
    errors = []
    warnings = []
    jobs_file = HERMES_HOME / "cron" / "jobs.json"
    if not jobs_file.exists():
        warnings.append(f"cron jobs file not found at {jobs_file}")
        return errors, warnings

    try:
        with open(jobs_file, "r", encoding="utf-8") as f:
            data = json.load(f)
    except Exception as exc:
        errors.append(f"cron/jobs.json invalid JSON: {exc}")
        return errors, warnings

    jobs = data.get("jobs", []) if isinstance(data, dict) else (data if isinstance(data, list) else [])
    
    # Collect all valid skills
    valid_skills = set()
    skills_dir = HERMES_HOME / "skills"
    if skills_dir.exists():
        for skill_md in skills_dir.rglob("SKILL.md"):
            # skill name is the parent directory name
            if ".trash" not in skill_md.parts and ".curator_backups" not in skill_md.parts:
                valid_skills.add(skill_md.parent.name)

    for idx, job in enumerate(jobs):
        jid = job.get("id", f"job_{idx}")
        name = job.get("name", jid)
        is_enabled = job.get("enabled", True)
        dest = errors if is_enabled else warnings
        tag = "" if is_enabled else " (disabled)"

        # 1. Check script field
        script = job.get("script")
        if script:
            script_path = Path(script) if os.path.isabs(script) else (HERMES_HOME / "scripts" / script)
            if not script_path.exists():
                dest.append(f"[{name}{tag}] script file not found: {script} (expected at {script_path})")

        # 2. Check prompt references
        prompt = job.get("prompt", "")
        if prompt:
            # Check for python3/bash file references
            matches = re.findall(r"(?:python3?|bash|sh)\s+([~/][^\s\"']+)", prompt)
            for raw_path in matches:
                clean_path = raw_path.rstrip(".,;:!)]\"'")
                expanded = Path(os.path.expanduser(clean_path))
                if not expanded.exists():
                    alt = HERMES_HOME / clean_path.lstrip("./")
                    if not alt.exists():
                        dest.append(f"[{name}{tag}] prompt references missing file: {clean_path}")

        # 3. Check skills
        job_skills = list(job.get("skills", []))
        single_skill = job.get("skill")
        if single_skill and single_skill not in job_skills:
            job_skills.append(single_skill)

        for sk in job_skills:
            if sk and sk not in valid_skills:
                dest.append(f"[{name}{tag}] referenced skill '{sk}' does not exist or has no SKILL.md in skills/")

    return errors, warnings


def check_config_yaml() -> tuple[list[str], list[str]]:
    """Verify config.yaml structure and deprecated/unknown keys."""
    errors = []
    warnings = []
    cfg_file = HERMES_HOME / "config.yaml"
    if not cfg_file.exists():
        warnings.append(f"config.yaml not found at {cfg_file}")
        return errors, warnings

    try:
        with open(cfg_file, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f)
    except Exception as exc:
        errors.append(f"config.yaml syntax error: {exc}")
        return errors, warnings

    # Known keys in providers
    allowed_provider_keys = {"base_url", "api_key_env", "auto_discovery", "discovery_interval", "models", "priority"}
    providers = cfg.get("providers", {})
    if isinstance(providers, dict):
        for prov_name, prov_cfg in providers.items():
            if isinstance(prov_cfg, dict):
                for k in prov_cfg:
                    if k not in allowed_provider_keys:
                        errors.append(f"config.yaml providers.{prov_name} has unknown/unsupported key: '{k}'")

    return errors, warnings


def check_systemd_units() -> tuple[list[str], list[str]]:
    """Verify systemd user service targets."""
    errors = []
    warnings = []
    if not SYSTEMD_USER_DIR.exists():
        return errors, warnings

    for unit_file in SYSTEMD_USER_DIR.glob("hermes-*.service"):
        try:
            content = unit_file.read_text(encoding="utf-8")
        except Exception as exc:
            warnings.append(f"Failed to read unit {unit_file.name}: {exc}")
            continue

        for line in content.splitlines():
            line = line.strip()
            if line.startswith("ExecStart="):
                cmd_part = line[len("ExecStart="):].strip()
                tokens = cmd_part.split()
                if not tokens:
                    continue
                # If command is /bin/bash /path/to/script
                target_to_check = None
                if tokens[0] in ("/bin/bash", "/usr/bin/bash", "/bin/sh", "/usr/bin/sh", "/usr/bin/python3", "/bin/python3"):
                    if len(tokens) > 1 and not tokens[1].startswith("-"):
                        target_to_check = tokens[1]
                elif tokens[0].startswith("/"):
                    target_to_check = tokens[0]

                if target_to_check and not Path(target_to_check).exists():
                    errors.append(f"[{unit_file.name}] ExecStart target not found: {target_to_check}")

    return errors, warnings



def check_crontab_simplify(text=None) -> tuple[list[str], list[str]]:
    """단순화B 규칙: 매분 cron 금지, 시간당 지표는 metrics_hourly 단일 러너,
    아침 개별 보고는 발송 없이 09:30 요약으로 통합. (2026-12-21)"""
    errors, warnings = [], []
    if text is None:
        try:
            import subprocess
            r = subprocess.run(["crontab", "-l"], capture_output=True, text=True, timeout=30)
            text = r.stdout
        except Exception as exc:
            return [], [f"crontab 읽기 실패: {exc}"]
    active = []
    for ln in text.splitlines():
        s = ln.strip()
        if not s or s.startswith("#"):
            continue
        active.append(s.split(" #")[0])  # 주석 제외한 실행 부분만
    for ln in active:
        if ln.startswith("* * * * *"):
            errors.append(f"[단순화B] 매분 cron 금지(5분 이상으로 완화): {ln[:90]}")
    for name in ("evidence_metrics.py", "decision_design_metrics.py",
                 "gemini_classification_refresh.py", "artifact_registry.py", "metrics_canon.py"):
        hits = [ln for ln in active if name in ln]
        if hits:
            errors.append(f"[단순화B] 지표 개별 cron 재발({name}): metrics_hourly 러너로 통합하라")
    if not any("metrics_hourly.py" in ln for ln in active):
        errors.append("[단순화B] metrics_hourly.py 시간당 러너 cron 없음")
    morning_rules = [
        ("backup_daily_report.py", "--no-send", True),
        ("evidence_sample_audit.py", "--no-send", True),
        ("stale_ticket_report.py", "--no-send", True),
        ("wait_audit.py", "--no-alert", True),
        ("automation_failure_digest.py", "--send", False),
    ]
    for name, flag, must_have in morning_rules:
        for ln in active:
            if name in ln and ((flag in ln) != must_have):
                errors.append(f"[단순화B] 아침 보고 통합 위반({name}): "
                              f"{flag} {'필수' if must_have else '금지'} (09:30 요약으로 통합)")
    return errors, warnings


def main() -> int:
    print("=" * 60)
    print(" Hermes Pre-flight Static Integrity Gate")
    print("=" * 60)

    total_errors = []
    total_warnings = []

    # 1. Cron jobs
    cron_err, cron_warn = check_cron_jobs()
    total_errors.extend(cron_err)
    total_warnings.extend(cron_warn)

    # 2. Config YAML
    cfg_err, cfg_warn = check_config_yaml()
    total_errors.extend(cfg_err)
    total_warnings.extend(cfg_warn)

    # 3. crontab 단순화B
    simp_err, simp_warn = check_crontab_simplify()
    total_errors.extend(simp_err)
    total_warnings.extend(simp_warn)

    # 4. Systemd Units
    sys_err, sys_warn = check_systemd_units()
    total_errors.extend(sys_err)
    total_warnings.extend(sys_warn)

    if total_warnings:
        print("\n[WARNINGS]")
        for w in total_warnings:
            print(f"  * {w}")

    if total_errors:
        print("\n[FAILURES DETECTED]")
        for e in total_errors:
            print(f"  ❌ {e}")
        print(f"\nResult: FAILED ({len(total_errors)} issue(s) detected)\n")
        return 1
    else:
        print("\n✅ All static integrity checks passed (0 errors detected).\n")
        return 0


if __name__ == "__main__":
    sys.exit(main())
