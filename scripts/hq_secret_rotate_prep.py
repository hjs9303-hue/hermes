#!/usr/bin/env python3
"""hq_secret_rotate_prep.py — .env 범용 키 회전 준비 및 안전 교체 스크립트.

기존 hq_secret_rotate.py(텔레그램 봇 전용)의 안전 패턴을 확장해
값 비출력, 형식 검증, 영향받는 systemd 유닛 안내, .bak_rotate 백업, 600 권한 유지를 수행한다.
기본은 --dry-run(준비·점검만)이며, 실제 파일 변경은 --apply 명시 시에만 수행한다.
"""
import argparse
import json
import os
import re
import subprocess
import time
from pathlib import Path

HOME = Path.home()
DEFAULT_ENV = HOME / ".hermes" / ".env"
SYSTEMD_USER_DIR = HOME / ".config" / "systemd" / "user"

SCOPE_UNITS = {
    "LLM": ["pickle-bridge.service", "hermes-gateway.service"],
    "알림": ["hermes-gateway.service"],
    "수집": ["hermes-news-collector.service"],
    "관리": ["pickle-bridge.service", "hermes-dashboard-web.service"],
}


def validate_new_value(raw: str) -> tuple[bool, str]:
    if not raw:
        return False, "empty_value"
    if "\n" in raw or "\r" in raw:
        return False, "multiline_not_allowed"
    if len(raw) < 8:
        return False, "too_short_min_8"
    return True, "ok"


def affected_units(key: str, scope: str) -> list[str]:
    units: set[str] = set(SCOPE_UNITS.get(scope, []))
    if SYSTEMD_USER_DIR.exists():
        for svc in SYSTEMD_USER_DIR.glob("*.service"):
            try:
                txt = svc.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
            if key in txt:
                units.add(svc.name)
    return sorted(units)


def rotate_key_in_file(env_path: Path, key: str, new_val: str, apply: bool) -> dict:
    lines = env_path.read_text(encoding="utf-8").splitlines()
    found = False
    new_lines: list[str] = []
    for line in lines:
        stripped = line.strip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            k = stripped.split("=", 1)[0].strip()
            if k == key:
                found = True
                new_lines.append(f"{key}={new_val}")
                continue
        new_lines.append(line)

    if not found:
        new_lines.append(f"{key}={new_val}")

    backup_path = None
    if apply:
        ts = time.strftime("%Y%m%d_%H%M%S")
        backup_path = env_path.with_name(f"{env_path.name}.bak_rotate_{ts}")
        backup_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        os.chmod(backup_path, 0o600)

        tmp = env_path.with_name(f"{env_path.name}.tmp_rotate")
        tmp.write_text("\n".join(new_lines) + "\n", encoding="utf-8")
        os.chmod(tmp, 0o600)
        os.replace(tmp, env_path)

    return {
        "key_existed": found,
        "applied": apply,
        "backup": str(backup_path) if backup_path else None,
        "mode": "0600" if apply else "dry-run",
    }


def main() -> int:
    ap = argparse.ArgumentParser(description="Safe secret rotation prep (never prints secret values)")
    ap.add_argument("--key", required=True, help="Target key name (e.g. PICKLE_BRIDGE_TOKEN)")
    ap.add_argument("--scope", default="관리", choices=["LLM", "알림", "수집", "관리"])
    ap.add_argument("--new-value-file", type=Path, required=True)
    ap.add_argument("--env-file", type=Path, default=DEFAULT_ENV)
    ap.add_argument("--apply", action="store_true", help="Actually write changes (requires approval)")
    args = ap.parse_args()

    if not re.match(r"^[A-Za-z_][A-Za-z0-9_]*$", args.key):
        print(json.dumps({"ok": False, "error": "invalid_key_name"}, ensure_ascii=False))
        return 2

    if not args.new_value_file.exists():
        print(json.dumps({"ok": False, "error": "new_value_file_not_found"}, ensure_ascii=False))
        return 2

    raw_val = args.new_value_file.read_text(encoding="utf-8").strip()
    valid, reason = validate_new_value(raw_val)
    if not valid:
        print(json.dumps({"ok": False, "error": reason}, ensure_ascii=False))
        return 3

    if not args.env_file.exists():
        print(json.dumps({"ok": False, "error": "env_file_not_found"}, ensure_ascii=False))
        return 2

    res = rotate_key_in_file(args.env_file, args.key, raw_val, apply=args.apply)
    units = affected_units(args.key, args.scope)

    out = {
        "ok": True,
        "key": args.key,
        "scope": args.scope,
        "validation": "passed",
        "affected_units": units,
        **res,
    }
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
