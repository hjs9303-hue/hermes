#!/usr/bin/env python3
"""0-token stale module guard for resident Python workers (261223-APP-002 / REPLY #47).

Compares watched module file mtimes and SHA256 prefixes against running worker
/proc/<pid>/stat start_epoch and optional loaded_sha manifests.
Rollback: STALE_GUARD_V1=0
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
from pathlib import Path
from typing import Dict, List, Optional, Tuple


def get_boot_time_epoch(proc_stat_path: str = "/proc/stat") -> float:
    with open(proc_stat_path, "r", encoding="utf-8") as fh:
        for line in fh:
            if line.startswith("btime "):
                return float(line.split()[1])
    raise RuntimeError(f"btime not found in {proc_stat_path}")


def get_process_start_epoch(pid: int, proc_root: str = "/proc") -> float:
    stat_file = Path(proc_root) / str(pid) / "stat"
    raw = stat_file.read_text(encoding="utf-8").strip()
    close_paren = raw.rfind(")")
    if close_paren == -1:
        raise ValueError(f"Malformed stat line for pid {pid}")
    after_comm = raw[close_paren + 2 :].split()
    start_ticks = int(after_comm[19])
    clk_tck = os.sysconf("SC_CLK_TCK")
    btime = get_boot_time_epoch(str(Path(proc_root) / "stat"))
    return btime + (start_ticks / float(clk_tck))


def file_sha256_prefix(path: Path, length: int = 12) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()[:length]


def get_process_cmdline(pid: int, proc_root: str = "/proc") -> str:
    cmdline_file = Path(proc_root) / str(pid) / "cmdline"
    data = cmdline_file.read_bytes()
    return data.replace(b"\x00", b" ").decode("utf-8", errors="replace").strip()


def snapshot_module_hashes(module_names: List[str]) -> Dict[str, str]:
    loaded: Dict[str, str] = {}
    for mod_name in module_names:
        mod = sys.modules.get(mod_name)
        if mod is None:
            continue
        mod_file = getattr(mod, "__file__", None)
        if not mod_file or not os.path.isfile(mod_file):
            continue
        loaded[mod_name] = file_sha256_prefix(Path(mod_file))
    return loaded


def check_worker_staleness(
    pid: int,
    watched_files: List[Path],
    loaded_manifest_path: Optional[Path] = None,
    proc_root: str = "/proc",
    skew_tolerance_sec: float = 1.0,
) -> Dict[str, object]:
    start_epoch = get_process_start_epoch(pid, proc_root=proc_root)
    cmdline = get_process_cmdline(pid, proc_root=proc_root)

    loaded_shas: Dict[str, str] = {}
    if loaded_manifest_path and loaded_manifest_path.exists():
        loaded_shas = json.loads(loaded_manifest_path.read_text(encoding="utf-8"))

    stale_modules: List[Dict[str, object]] = []
    for path in watched_files:
        if not path.exists():
            continue
        mtime = path.stat().st_mtime
        if mtime <= start_epoch + skew_tolerance_sec:
            continue

        mod_stem = path.stem
        disk_sha = file_sha256_prefix(path)
        loaded_sha = loaded_shas.get(mod_stem)
        if loaded_sha and loaded_sha == disk_sha:
            continue

        stale_modules.append(
            {
                "module": mod_stem,
                "path": str(path),
                "mtime": round(mtime, 3),
                "proc_start": round(start_epoch, 3),
                "delta_sec": round(mtime - start_epoch, 3),
                "loaded_sha": loaded_sha or "unknown",
                "disk_sha": disk_sha,
                "reason": "sha_mismatch" if loaded_sha else "mtime_newer_than_start",
            }
        )

    return {
        "pid": pid,
        "cmdline": cmdline,
        "start_epoch": round(start_epoch, 3),
        "stale": len(stale_modules) > 0,
        "stale_modules": stale_modules,
    }


def detect_stale_workers(
    watch_map: Dict[str, List[Path]],
    manifest_dir: Optional[Path] = None,
    proc_root: str = "/proc",
) -> Tuple[int, List[Dict[str, object]]]:
    checked = 0
    alerts: List[Dict[str, object]] = []
    for entry in Path(proc_root).iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        try:
            cmdline = get_process_cmdline(pid, proc_root=proc_root)
        except OSError:
            continue
        if not cmdline:
            continue

        for target_script, watched_files in watch_map.items():
            if target_script not in cmdline:
                continue
            checked += 1
            manifest_path = (
                manifest_dir / f"{pid}.loaded_sha.json" if manifest_dir else None
            )
            try:
                res = check_worker_staleness(
                    pid=pid,
                    watched_files=watched_files,
                    loaded_manifest_path=manifest_path,
                    proc_root=proc_root,
                )
            except (OSError, ValueError, KeyError, json.JSONDecodeError):
                continue
            if res["stale"]:
                alerts.append(res)
    return checked, alerts


def check_default_workers(hermes_home: Optional[Path] = None) -> Dict[str, object]:
    """Run default stale-module check for resident Hermes workers (STALE_GUARD_V1=0 disables)."""
    if os.getenv("STALE_GUARD_V1", "1") == "0":
        return {"enabled": False, "checked": 0, "alerts": []}
    hh = hermes_home or Path("/home/fred9303/.hermes")
    scripts_dir = hh / "scripts"
    watch_map = {
        "queue_mirror_watch.py": [
            scripts_dir / "queue_db.py",
            scripts_dir / "queue_mirror_watch.py",
        ],
    }
    manifest_dir = hh / "state/worker_sha_manifests"
    checked, alerts = detect_stale_workers(watch_map, manifest_dir=manifest_dir)
    return {"enabled": True, "checked": checked, "alerts": alerts}


if __name__ == "__main__":
    print(json.dumps(check_default_workers(), ensure_ascii=False))
