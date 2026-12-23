#!/usr/bin/env python3
"""auto_remediation.py — 시스템 드리프트 자동 교정 (안전망 전용)
정책: 운영에 지장 없는 안전 자동수정만 허용. 위험 항목은 보고만.
"""
import os
import sys
import hashlib
import json
import shutil
import subprocess
from pathlib import Path
from datetime import datetime

HERMES_HOME = Path(os.environ.get("HERMES_HOME", str(Path.home() / ".hermes"))).expanduser()
PROFILE = os.environ.get("HERMES_PROFILE", "jiwoo_hermes_bot")
PROFILE_DIR = HERMES_HOME / "profiles" / PROFILE

# 텔레그램 발송 (정본 모듈 사용)
try:
    sys.path.insert(0, str(HERMES_HOME / "scripts"))
    from telegram_sender import send_message  # type: ignore
except Exception:
    send_message = None

# 안전 자동수정 허용 목록
SAFE_FIXES = {
    "symlink_repair",      # 깨진 심링크 복구
    "script_copy",         # 누락 스크립트 복사
    "index_rebuild",       # 인덱스 재구성
    "restore_rules_injection",  # 언어규칙 런타임 주입 복원
}

# 보고만 하고 자동수정하지 않는 항목
REPORT_ONLY = {
    "cron_clear_errors",   # cron 오류는 보고만
    "service_restart",     # 서비스 재시작은 보고만
    "config_model_default",  # 설정 변경은 보고만
    "govmap_ref_repair",   # 거버넌스 맵 깨진 참조는 보고만
    "regenerate_canonical_rules",  # 규칙 재생성은 보고만
    "repair_canonical_rules",      # 규칙 수리는 보고만
}


def sha256_file(path: str) -> str:
    return hashlib.sha256(open(path, "rb").read()).hexdigest()[:12]


def line_count(path: str) -> int:
    return sum(1 for _ in open(path))


def backup(path: str, label: str = "remediation") -> str | None:
    if not os.path.exists(path):
        return None
    archive = PROFILE_DIR / "governance" / "remediation" / "archive"
    archive.mkdir(parents=True, exist_ok=True)
    name = os.path.basename(path)
    stem, ext = os.path.splitext(name)
    prefix = f"{stem}_{label}_"
    old = sorted([f for f in os.listdir(archive) if f.startswith(prefix)], reverse=True)
    for o in old[1:]:
        try:
            os.remove(archive / o)
        except FileNotFoundError:
            pass
    ts = datetime.now().strftime("%Y%m%d_%H%M%S")
    dst = archive / f"{prefix}{ts}{ext}"
    shutil.copy2(path, dst)
    return str(dst)


def probe_system() -> list[dict]:
    findings = []
    scripts_dir = PROFILE_DIR / "scripts"
    cron_path = PROFILE_DIR / "cron" / "jobs.json"

    # cron 오류
    try:
        with open(cron_path) as f:
            jobs = json.load(f).get("jobs", [])
        err_jobs = [j for j in jobs if isinstance(j, dict) and j.get("last_error")]
        off_jobs = [j for j in jobs if isinstance(j, dict) and not j.get("enabled", True)]
        if err_jobs:
            names = ", ".join(j.get("name", "?")[:20] for j in err_jobs[:3])
            findings.append({
                "id": "CRON_오류S",
                "severity": "P1",
                "evidence": f"cron errors {len(err_jobs)}: {names}",
                "fix": "cron_clear_errors",
                "safe": False,
            })
        if len(off_jobs) > 3:
            findings.append({
                "id": "CRON_OFF_EXCESS",
                "severity": "P2",
                "evidence": f"cron OFF {len(off_jobs)}/{len(jobs)}",
                "fix": "cron_review_off",
                "safe": False,
            })
    except Exception as e:
        findings.append({
            "id": "CRON_READ_실패",
            "severity": "P0",
            "evidence": f"cron/jobs.json read fail: {e}",
            "fix": "manual",
            "safe": False,
        })

    # 누락 스크립트
    try:
        with open(cron_path) as f:
            jobs = json.load(f).get("jobs", [])
        missing = []
        for j in jobs:
            s = j.get("script") if isinstance(j, dict) else None
            if s:
                sp = scripts_dir / os.path.basename(s)
                if not sp.exists():
                    missing.append(os.path.basename(s))
        if missing:
            findings.append({
                "id": "SCRIPT_MISSING",
                "severity": "P1",
                "evidence": f"missing scripts: {', '.join(missing[:3])}",
                "fix": "script_copy",
                "safe": True,
                "targets": missing,
            })
    except Exception:
        pass

    # 깨진 심링크
    try:
        skills_dir = PROFILE_DIR / "skills"
        broken = []
        for f in os.listdir(skills_dir):
            p = skills_dir / f
            if p.is_symlink() and not p.exists():
                broken.append(f)
        if broken:
            findings.append({
                "id": "BR정상EN_SYMLINK",
                "severity": "P1",
                "evidence": f"broken symlinks {len(broken)}: {', '.join(broken[:3])}",
                "fix": "symlink_repair",
                "safe": True,
                "targets": broken,
            })
    except Exception:
        pass

    # 실패한 서비스
    try:
        r = subprocess.run(
            ["systemctl", "--user", "list-units", "--state=failed", "--no-legend"],
            capture_output=True, text=True, timeout=10,
        )
        failed = [line.split()[0] for line in r.stdout.splitlines() if "hermes" in line.lower()]
        if failed:
            findings.append({
                "id": "SERVICE_실패ED",
                "severity": "P0",
                "evidence": f"실패ED services {len(failed)}: {', '.join(failed[:3])}",
                "fix": "service_restart",
                "safe": False,
                "targets": failed,
            })
    except Exception:
        pass

    # INDEX staleness
    for idx_name, idx_path, actual_dir in [
        ("LESSON_INDEX", PROFILE_DIR / "governance" / "lessons" / "LESSON_INDEX.yaml",
         PROFILE_DIR / "governance" / "lessons"),
        ("DECISION_REGISTRY", PROFILE_DIR / "governance" / "DECISION_REGISTRY.md",
         PROFILE_DIR / "governance" / "DECISION"),
    ]:
        try:
            if os.path.exists(idx_path) and os.path.isdir(actual_dir):
                idx_entries = sum(1 for line in open(idx_path) if line.strip().startswith(("-", "|")))
                actual_files = sum(1 for f in os.listdir(actual_dir)
                                   if f.endswith(".md") and "TEMPLATE" not in f and "INDEX" not in f)
                if actual_files > idx_entries * 1.5 and actual_files > 5:
                    findings.append({
                        "id": f"INDEX_STALE_{idx_name}",
                        "severity": "P2",
                        "evidence": f"{idx_name}: index={idx_entries} actual={actual_files}",
                        "fix": "index_rebuild",
                        "safe": True,
                        "targets": [str(idx_path), str(actual_dir)],
                    })
        except Exception:
            pass

    # 언어규칙 런타임 주입
    try:
        canonical_path = HERMES_HOME / "governance" / "RULE" / "HERMES_LANGUAGE_RULES.md"
        runtime_path = HERMES_HOME / "governance" / "RULE" / "HERMES_LANGUAGE_RULES_RUNTIME.md"
        system_prompt_path = HERMES_HOME / "hermes-agent" / "agent" / "system_prompt.py"
        if not runtime_path.exists():
            findings.append({
                "id": "LANGUAGE_RULES_MISSING",
                "severity": "P1",
                "evidence": "HERMES_LANGUAGE_RULES_RUNTIME.md missing",
                "fix": "restore_rules_injection",
                "safe": True,
            })
        else:
            canonical_hash = hashlib.sha256(open(canonical_path, "rb").read()).hexdigest()[:16]
            runtime_text = open(runtime_path, encoding="utf-8").read()
            if canonical_hash not in runtime_text:
                findings.append({
                    "id": "LANGUAGE_RULES_드리프트",
                    "severity": "P1",
                    "evidence": f"canonical hash missing in runtime",
                    "fix": "regenerate_canonical_rules",
                    "safe": False,
                })
            if system_prompt_path.exists():
                system_prompt_text = open(system_prompt_path, encoding="utf-8").read()
                if "HERMES_LANGUAGE_RULES_RUNTIME.md" not in system_prompt_text:
                    findings.append({
                        "id": "LANGUAGE_RULES_INJECTION_MISSING",
                        "severity": "P1",
                        "evidence": "system_prompt.py does not reference runtime artifact",
                        "fix": "restore_rules_injection",
                        "safe": True,
                    })
    except Exception:
        pass

    return findings


def apply_fix(finding: dict, dry_run: bool = False) -> list[str]:
    fix = finding.get("fix", "")
    targets = finding.get("targets", [])
    actions = []

    if fix == "script_copy":
        for s in targets:
            src = HERMES_HOME / "scripts" / s
            dst = PROFILE_DIR / "scripts" / s
            if src.exists() and not dst.exists():
                if not dry_run:
                    shutil.copy2(src, dst)
                actions.append(f"script copied: {s}")

    elif fix == "symlink_repair":
        global_dir = HERMES_HOME / "skills"
        for s in targets:
            broken = PROFILE_DIR / "skills" / s
            src = global_dir / s
            if src.exists():
                if not dry_run:
                    if broken.is_symlink() or broken.exists():
                        broken.unlink()
                    broken.symlink_to(src)
                actions.append(f"symlink repaired: {s}")

    elif fix == "index_rebuild":
        idx_path, actual_dir = targets[0], targets[1]
        files = sorted(f for f in os.listdir(actual_dir)
                       if f.endswith(".md") and "TEMPLATE" not in f and "INDEX" not in f)
        if not dry_run:
            lines = [f"# {os.path.basename(os.path.dirname(idx_path))} INDEX",
                     f"> probed: {len(files)} entries / {datetime.now().strftime('%Y-%m-%d')}", ""]
            lines += [f"- {f}" for f in files]
            with open(idx_path, "w") as fh:
                fh.write("\n".join(lines))
        actions.append(f"index rebuilt: {len(files)} entries")

    elif fix == "restore_rules_injection":
        sp = HERMES_HOME / "hermes-agent" / "agent" / "system_prompt.py"
        marker = "HERMES_LANGUAGE_RULES_RUNTIME.md"
        injection_block = '''    # 출력규칙 단일 진실 주입 — 런타임 계약.
    # The compact runtime contract is auto-generated from the canonical
    # rulebook by `scripts/generate_runtime_core.py`. Inject that file so
    # prompt content stays aligned with the source of truth without
    # duplicating rule selection logic here.
    try:
        from pathlib import Path as _Path
        _runtime_path = _Path.home() / ".hermes" / "governance" / "RULE" / "HERMES_LANGUAGE_RULES_RUNTIME.md"
        if _runtime_path.exists():
            _runtime_text = _runtime_path.read_text(encoding="utf-8")
            stable_parts.insert(0, _runtime_text)
            # Preserve the runtime contract hash in the stable prompt so
            # session-cache validation can detect contract changes without
            # depending on volatile tiers.
            for _line in _runtime_text.splitlines():
                if _line.startswith("runtime_contract_hash:"):
                    stable_parts.insert(0, _line)
                    break
    except Exception:
        pass
'''
        try:
            text = open(sp, encoding="utf-8").read() if sp.exists() else ""
            if marker not in text:
                if injection_block not in text:
                    insert_anchor = "    # ── Context tier (cwd-dependent, may change between sessions) ──"
                    if insert_anchor in text:
                        text = text.replace(insert_anchor, injection_block + "\n" + insert_anchor, 1)
                    else:
                        text += "\n" + injection_block
                    if not dry_run:
                        with open(sp, "w", encoding="utf-8") as fh:
                            fh.write(text)
                    actions.append("restored HERMES_LANGUAGE_RULES_RUNTIME.md injection block in system_prompt.py")
                else:
                    actions.append("HERMES_LANGUAGE_RULES_RUNTIME.md injection block already present")
            else:
                actions.append("HERMES_LANGUAGE_RULES_RUNTIME.md marker already present")
        except Exception as e:
            actions.append(f"restore_rules_injection failed: {e}")

    else:
        actions.append(f"report-only: {fix} (needs manual action)")

    return actions


def main():
    import argparse
    parser = argparse.ArgumentParser(description="auto_remediation — system drift auto-fix (safe only)")
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--cycle", default="auto")
    args = parser.parse_args()

    ts = datetime.now().strftime("%Y-%m-%d %H:%M")
    findings = probe_system()
    safe = [f for f in findings if f.get("safe", False)]
    unsafe = [f for f in findings if not f.get("safe", False)]

    print(f"\nauto_remediation | {ts}")
    print(f"  findings: total={len(findings)} safe={len(safe)} report-only={len(unsafe)}")

    all_actions = []
    for f in safe:
        acts = apply_fix(f, dry_run=args.dry_run)
        all_actions.extend(acts)
        for a in acts:
            print(f"  FIX: {a}")

    for f in unsafe:
        acts = apply_fix(f, dry_run=args.dry_run)
        all_actions.extend(acts)
        for a in acts:
            print(f"  REPORT: {a}")

    if not all_actions:
        print("  no actions needed")

    # 텔레그램 알림 (운영 결과 전송)
    if send_message and all_actions:
        try:
            safe_actions = [a for a in all_actions if not a.startswith("report-only:")]
            report_actions = [a for a in all_actions if a.startswith("report-only:")]
            lines = [f"자동 교정 결과: {len(safe_actions)}개 수정, {len(report_actions)}개 보고"]
            if safe_actions:
                lines.append("")
                lines.append("수정됨:")
                for a in safe_actions[:5]:
                    lines.append(f"- {a}")
            if report_actions:
                lines.append("")
                lines.append("보고만 (수동 확인 필요):")
                for a in report_actions[:5]:
                    lines.append(f"- {a}")
            send_message("\n".join(lines))
        except Exception:
            pass

    # 결과 로그
    log_path = PROFILE_DIR / "governance" / "remediation" / "remediation.log"
    log_path.parent.mkdir(parents=True, exist_ok=True)
    with open(log_path, "a") as lf:
        lf.write(f"\n## {ts}\n")
        lf.write(f"- findings: {len(findings)}\n")
        lf.write(f"- safe fixes: {len(safe)}\n")
        lf.write(f"- report-only: {len(unsafe)}\n")
        lf.write(f"- actions: {len(all_actions)}\n")
        for a in all_actions:
            lf.write(f"  - {a}\n")

    print(f"\nDONE: findings={len(findings)} actions={len(all_actions)}")
    sys.exit(0)


if __name__ == "__main__":
    main()
