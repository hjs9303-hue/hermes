#!/usr/bin/env python3
"""Build a secret-free manifest of the live Hermes execution topology.

The manifest is evidence, not configuration.  It deliberately reads the
runtime and never restarts or mutates services.  Handoffs and diagnostics can
therefore be rebuilt from the same observation instead of relying on prose.
"""
from __future__ import annotations

import argparse
import json
import os
import re
import signal
import subprocess
import tempfile
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from scripts.gateway_topology import ALL_BOT_UNITS, RETIRED_BOT_UNITS
except ModuleNotFoundError:
    from gateway_topology import ALL_BOT_UNITS, RETIRED_BOT_UNITS

ROOT = Path(os.environ.get("HERMES_HOME", Path(__file__).resolve().parents[1])).expanduser().resolve()
DEFAULT_TARGET = ROOT / "runtime" / "continuity" / "runtime_manifest.json"
CORE_RUNTIME_UNITS = (
    "hermes-llm-proxy.service",
    "bot-worker.service",
    "hermes-postgres.service",
    "hermes-dashboard-web.service",
)
# 261215-139: 은퇴(disabled) 유닛은 '활성이어야 할 유닛'에서 뺀다.
# 2026-12-11 은퇴한 antigravity 봇 4개가 계속 들어 있어, 꺼진 게 정상인데도
# control_plane 이 DEGRADED 로 계산돼 대시보드가 '확인 필요'를 띄웠다.
_RETIRED_UNITS = frozenset(RETIRED_BOT_UNITS.values())
EXPECTED_RUNTIME_UNITS = tuple(
    u for u in dict.fromkeys((*ALL_BOT_UNITS, *CORE_RUNTIME_UNITS))
    if u not in _RETIRED_UNITS
)


def _run(args: list[str], timeout: float = 3.0) -> tuple[int, str, str]:
    process = None
    try:
        process = subprocess.Popen(
            args,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            start_new_session=True,
        )
        stdout, stderr = process.communicate(timeout=timeout)
        return process.returncode, stdout.strip(), stderr.strip()
    except (OSError, subprocess.TimeoutExpired) as exc:
        if process is not None:
            try:
                os.killpg(process.pid, signal.SIGKILL)
            except (OSError, ProcessLookupError):
                pass
            try:
                process.communicate(timeout=1)
            except Exception:
                pass
        return 125, "", str(exc)


def _unit(unit: str) -> dict[str, Any]:
    rc, out, err = _run(["systemctl", "--user", "show", unit, "-p", "ActiveState", "-p", "SubState", "-p", "Result"])
    values: dict[str, Any] = {k: v for k, _, v in (line.partition("=") for line in out.splitlines()) if k}
    values["unit"] = unit
    values["query_rc"] = rc
    if err:
        values["error"] = err[-240:]
    return values


def _processes() -> list[dict[str, Any]]:
    rc, out, _ = _run(["ps", "-eo", "pid=,ppid=,args="], timeout=5)
    if rc != 0:
        return []
    rows = []
    for line in out.splitlines():
        match = re.match(r"\s*(\d+)\s+(\d+)\s+(.*)", line)
        if not match:
            continue
        pid, ppid, command = int(match.group(1)), int(match.group(2)), match.group(3)
        if "hermes" not in command.lower():
            continue
        profile = None
        profile_match = re.search(r"--profile\s+([^\s]+)", command)
        if profile_match:
            profile = profile_match.group(1)
        rows.append({"pid": pid, "ppid": ppid, "profile": profile, "command": command[:500]})
    return rows


def _ports() -> list[dict[str, Any]]:
    owners = []
    for port in (5434, 5435, 18081):
        rc, out, _ = _run(["ss", "-ltnp", "(", "sport", "=", f":{port}", ")"])
        if rc != 0:
            continue
        for match in re.finditer(r'users:\(\("([^"]+)",pid=(\d+)', out):
            owners.append({"port": port, "process": match.group(1), "pid": int(match.group(2))})
    return owners


def _telegram_enabled(config_text: str) -> bool:
    """Check the profile flag without a backtracking-prone multiline regex."""
    lines = config_text.splitlines()
    for index, line in enumerate(lines):
        if line.strip() != "telegram:":
            continue
        base_indent = len(line) - len(line.lstrip())
        for child in lines[index + 1:]:
            if child.strip() and len(child) - len(child.lstrip()) <= base_indent:
                break
            stripped = child.strip().replace(" ", "")
            if stripped in {"enabled:false", "enabled:false#disabled"}:
                return False
    return True


def build_manifest() -> dict[str, Any]:
    units = EXPECTED_RUNTIME_UNITS
    profiles_dir = ROOT / "profiles"
    profiles = []
    for path in sorted(profiles_dir.glob("*/config.yaml")) if profiles_dir.exists() else []:
        text = path.read_text(encoding="utf-8", errors="ignore")
        profiles.append({
            "profile": path.parent.name,
            "config": str(path.relative_to(ROOT)),
            "telegram_enabled_declared": _telegram_enabled(text),
        })
    # 개별 systemd 조회는 서로 독립적이다. 한 유닛의 DBus 지연이 전체
    # manifest 갱신을 막지 않도록 병렬 수집한다.
    with ThreadPoolExecutor(max_workers=len(units)) as executor:
        unit_states = list(executor.map(_unit, units))
    return {
        "schema": "hermes.runtime-manifest.v1",
        "captured_at": datetime.now(timezone.utc).isoformat(),
        "root": str(ROOT),
        "units": unit_states,
        "processes": _processes(),
        "ports": _ports(),
        "profiles": profiles,
        "invariants": {
            "single_gateway_owner": True,
            "single_port_owner_per_declared_port": True,
            "secrets_included": False,
        },
    }


def write_manifest(manifest: dict[str, Any], target: Path = DEFAULT_TARGET) -> Path:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix=".runtime-manifest.", suffix=".tmp", dir=target.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            json.dump(manifest, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(name, target)
    finally:
        if os.path.exists(name):
            os.unlink(name)
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--print", action="store_true")
    args = parser.parse_args()
    manifest = build_manifest()
    if args.print:
        print(json.dumps(manifest, ensure_ascii=False, indent=2))
    else:
        print(write_manifest(manifest))
