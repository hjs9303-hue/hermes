#!/usr/bin/env python3
"""
Minimal consistency_map generator.
Generates a JSON consistency map for all or selected profiles.
"""
import argparse
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


def get_profile_names():
    return [
        "jiwoo_hermes_bot",
        "supervisor_bot",
        "hermes_gpt3_bot",
        "hermes_gpt4_bot",
        "hermes_gpt12_bot",
        "jiwoo_investing_bot",
    ]


def check_symlink(path):
    p = Path(path)
    if not p.exists():
        return {"path": str(p), "exists": False, "symlink": False}
    try:
        is_sym = p.is_symlink()
        target = str(p.resolve()) if is_sym else None
        return {"path": str(p), "exists": True, "symlink": is_sym, "target": target}
    except Exception:
        return {"path": str(p), "exists": True, "symlink": False}


def build_profile(profile, hermess_root):
    skills_path = hermess_root / "skills"
    scripts_path = hermess_root / "scripts"
    cron_path = hermess_root / "cron"

    result = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "profile": profile,
        "canonical_targets": {
            "skills": {
                "path": str(skills_path),
                "exists": skills_path.exists(),
                "isdir": skills_path.is_dir() if skills_path.exists() else False,
            },
            "scripts": {
                "path": str(scripts_path),
                "exists": scripts_path.exists(),
                "isdir": scripts_path.is_dir() if scripts_path.exists() else False,
            },
            "cron": {
                "path": str(cron_path),
                "exists": cron_path.exists(),
                "isdir": cron_path.is_dir() if cron_path.exists() else False,
            },
        },
        "symlinks": {
            "skills": check_symlink(skills_path),
            "scripts": check_symlink(scripts_path),
        },
        "runtime_services": [],
        "runtime_processes": [],
    }
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--profile", required=True)
    parser.add_argument("--format", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    hermess_root = Path(os.environ.get("HERMES_HOME", Path.home() / ".hermes")).resolve()
    profiles = get_profile_names() if args.profile == "all" else [args.profile]

    data = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "profiles": {p: build_profile(p, hermess_root) for p in profiles},
    }

    out = Path(args.output)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
