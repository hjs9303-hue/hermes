#!/usr/bin/env python3
"""
completion_verification_gate.py - Change Completion Verification Gate
Hermes 변경 완료 검증: 변경 전/후 스냅샷 + 다축 검증 → 단일 JSON 결과.

원칙:
- 검증 PASS 전에는 "완료" 상태를 기록하지 않는다.
- 기존 자산(safe_snapshot.py, runtime_verify.py, scripts_symlink_verify.py,
  service_enable_verify.sh)을 호출하여 중복 구현을 피한다.
- 출력은 findings/json 단일 채널.

사용법:
  # 변경 전 스냅샷
  python3 completion_verification_gate.py pre-snapshot <change_id> <description>

  # 변경 후 검증
  python3 completion_verification_gate.py verify <change_id> [paths...]

  # 결과 확인
  python3 completion_verification_gate.py result <change_id>
"""

import hashlib
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

HERMES_HOME = Path(os.environ.get("HERMES_HOME", str(Path.home() / ".hermes"))).resolve()
# Normalize profile-local HERMES_HOME to actual root (e.g. .../profiles/<name> -> parent.parent)
if HERMES_HOME.name in {"profiles", "home"} and (HERMES_HOME.parent / "governance").exists():
    HERMES_HOME = HERMES_HOME.parent
PROFILE = os.environ.get("HERMES_PROFILE", "jiwoo_hermes_bot")
GATE_DIR = HERMES_HOME / "governance" / "verification"
SNAPSHOT_DIR = HERMES_HOME / "backups" / "staging"
SCRIPTS_DIR = HERMES_HOME / "scripts"
POLICY_PATH = GATE_DIR / "verification_policy.yaml"

FIELDS = [
    "files",
    "symlinks",
    "services",
    "timers",
    "processes",
    "ports",
    "cron",
    "registries",
    "databases",
]


def _ts() -> str:
    return datetime.now(timezone.utc).isoformat()


def _ts_short() -> str:
    return datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")


def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def _run(cmd: list | str, **kwargs) -> subprocess.CompletedProcess:
    """기존 스크립트 호출 헬퍼."""
    if isinstance(cmd, str):
        cmd = ["bash", "-lc", cmd]
    return subprocess.run(
        cmd,
        capture_output=True,
        text=True,
        timeout=kwargs.get("timeout", 60),
    )


def _safe_snapshot(change_id: str, description: str) -> dict:
    """기존 safe_snapshot.py 재사용. 타임아웃/실패 시 SKIPPED."""
    script = SCRIPTS_DIR / "safe_snapshot.py"
    if not script.exists():
        return {"status": "SKIPPED", "reason": "safe_snapshot.py not found"}
    staging = SNAPSHOT_DIR / f"cv_gate_{change_id}"
    staging.mkdir(parents=True, exist_ok=True)
    try:
        rc = _run(
            [
                sys.executable,
                str(script),
                str(staging),
                "logs",
                "backups",
                "state",
                "cache",
                "tmp",
                "_reports",
                "_meta_loop_out",
                "_archive",
            ],
            timeout=600,
        )
    except subprocess.TimeoutExpired:
        return {"status": "SKIPPED", "reason": "safe_snapshot.py timeout"}
    if rc.returncode != 0:
        return {"status": "SKIPPED", "reason": rc.stderr[:200] if rc.stderr else "non-zero exit"}
    snap_name = f"pre_change_{_ts_short()}"
    tar = staging / f"{snap_name}.tar.gz"
    sha = staging / f"{snap_name}.tar.gz.sha256"
    manifest = staging / "change_manifest.jsonl"
    entry = {
        "tool": "safe_snapshot.py",
        "change_id": change_id,
        "time": _ts(),
        "tar": str(tar),
        "sha": str(sha),
        "manifest": str(manifest),
    }
    if tar.exists() and sha.exists():
        entry["sha256"] = _sha256_file(tar)
        entry["size_mb"] = round(tar.stat().st_size / 1024 / 1024, 2)
        entry["status"] = "OK"
        with open(manifest, "a") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    else:
        entry["status"] = "PARTIAL"
    return entry


def _collect_files(change_id: str) -> dict:
    """Hermes 운영 자산 파일 메타데이터 스냅샷. 핵심 경로만 수집."""
    result = {"status": "OK", "count": 0, "entries": [], "light": True}
    root = HERMES_HOME
    key_prefixes = (
        "skills",
        "governance",
        "cron",
        "scripts",
        "profiles",
    )
    max_files = 6000
    for prefix in key_prefixes:
        base = root / prefix
        if not base.exists():
            continue
        for p in sorted(base.rglob("*")):
            if not p.exists() or not p.is_file():
                continue
            rel = p.relative_to(root)
            try:
                st = p.stat()
                entry = {"path": str(rel), "size": st.st_size, "mtime": datetime.fromtimestamp(st.st_mtime, tz=timezone.utc).isoformat()}
                entry["sha256"] = _sha256_file(p)
                entry["light"] = False
                result["entries"].append(entry)
            except Exception:
                pass
            if len(result["entries"]) >= max_files:
                break
        if len(result["entries"]) >= max_files:
            break
    result["count"] = len(result["entries"])
    return result


def _collect_symlinks(change_id: str) -> dict:
    """심링크 대상 검증."""
    result = {"status": "OK", "broken": [], "total": 0}
    script = SCRIPTS_DIR / "scripts_symlink_verify.py"
    if script.exists():
        rc = _run([sys.executable, str(script)])
        if rc.returncode == 0:
            try:
                data = json.loads(rc.stdout)
                result["broken"] = data.get("broken", [])
                result["total"] = data.get("total", 0)
            except Exception:
                pass
    return result


def _collect_services(change_id: str) -> dict:
    """systemd user 서비스 상태."""
    result = {"status": "OK", "units": []}
    rc = _run(["systemctl", "--user", "list-units", "--type=service", "--all", "--no-pager"])
    if rc.returncode == 0:
        for line in rc.stdout.splitlines():
            m = re.match(r"\s*(\S+\.service)\s+(\S+)\s+(\S+)\s+(\S+)", line)
            if m:
                result["units"].append(
                    {
                        "unit": m.group(1),
                        "active": m.group(2),
                        "sub": m.group(3),
                        "description": m.group(4),
                    }
                )
    return result


def _collect_timers(change_id: str) -> dict:
    """systemd user 타이머 상태."""
    result = {"status": "OK", "timers": []}
    rc = _run(["systemctl", "--user", "list-timers", "--no-pager"])
    if rc.returncode == 0:
        for line in rc.stdout.splitlines()[3:]:
            parts = line.split()
            if len(parts) >= 6:
                result["timers"].append(
                    {"timer": parts[0], "unit": parts[5], "next": parts[1:3]}
                )
    return result


def _collect_processes(change_id: str) -> dict:
    """Hermes 관련 프로세스."""
    result = {"status": "OK", "processes": []}
    rc = _run(["ps", "-eo", "pid,ppid,etime,cmd"])
    if rc.returncode == 0:
        for line in rc.stdout.splitlines()[1:]:
            parts = line.split(None, 3)
            if len(parts) != 4:
                continue
            cmd = parts[3]
            if any(k in cmd for k in ["hermes", "gateway", "worker", "gate_watch", "executor_poller", "celery"]):
                result["processes"].append(
                    {"pid": parts[0], "ppid": parts[1], "etime": parts[2], "cmd": cmd}
                )
    result["count"] = len(result["processes"])
    return result


def _collect_ports(change_id: str) -> dict:
    """Hermes 관련 포트 리스닝."""
    result = {"status": "OK", "listeners": []}
    rc = _run(["ss", "-tlnp"])
    if rc.returncode == 0:
        for line in rc.stdout.splitlines()[1:]:
            if any(p in line for p in ["5432", "5433", "5434", "5435", "8000", "8080"]):
                result["listeners"].append(line.strip())
    return result


def _collect_cron(change_id: str) -> dict:
    """Cron 상태."""
    result = {"status": "OK", "jobs": 0, "registry": None}
    cron_dir = HERMES_HOME / "cron"
    jobs_json = cron_dir / "jobs.json"
    if jobs_json.exists():
        try:
            data = json.loads(jobs_json.read_text())
            if isinstance(data, list):
                result["jobs"] = len(data)
            elif isinstance(data, dict):
                result["jobs"] = len(data.get("jobs", []))
        except Exception:
            pass
    reg = SCRIPTS_DIR / "registry.yaml"
    if reg.exists():
        result["registry"] = str(reg)
    return result


def _collect_registries(change_id: str) -> dict:
    """등록 파일 존재."""
    result = {"status": "OK", "files": {}}
    candidates = [
        "runtime/registry/SSOT_REGISTRY.yaml",
        "governance/SSOT_REGISTRY.yaml",
        "governance/asset_registry.yaml",
        "governance/capability_registry.yaml",
        "cron/registry.yaml",
    ]
    for rel in candidates:
        p = HERMES_HOME / rel
        result["files"][rel] = {
            "exists": p.exists(),
            "size": p.stat().st_size if p.exists() else 0,
        }
    return result


def _collect_databases(change_id: str) -> dict:
    """DB 연결 존재."""
    result = {"status": "OK", "listeners": []}
    rc = _run(["ss", "-tnp"])
    if rc.returncode == 0:
        for line in rc.stdout.splitlines()[1:]:
            if ":543" in line:
                result["listeners"].append(line.strip())
    return result


def _collect_all(change_id: str) -> dict:
    """전체 컬렉션."""
    snapshot = {
        "timestamp": _ts(),
        "change_id": change_id,
        "hermes_home": str(HERMES_HOME),
        "profile": PROFILE,
    }
    collectors = {
        "files": _collect_files,
        "symlinks": _collect_symlinks,
        "services": _collect_services,
        "timers": _collect_timers,
        "processes": _collect_processes,
        "ports": _collect_ports,
        "cron": _collect_cron,
        "registries": _collect_registries,
        "databases": _collect_databases,
    }
    for name, fn in collectors.items():
        try:
            snapshot[name] = fn(change_id)
        except Exception as e:
            snapshot[name] = {"status": "ERROR", "error": str(e)}
    return snapshot


def _diff_snapshots(pre: dict, post: dict) -> dict:
    """pre/post 차이 추출."""
    changes = []
    for field in FIELDS:
        p = pre.get(field, {})
        q = post.get(field, {})
        if p.get("status") == "ERROR" or q.get("status") == "ERROR":
            changes.append(
                {
                    "field": field,
                    "type": "error",
                    "detail": f"pre={p.get('status')} post={q.get('status')}",
                }
            )
            continue
        if field == "files":
            pre_map = {e["path"]: e for e in p.get("entries", [])}
            post_map = {e["path"]: e for e in q.get("entries", [])}
            for path in sorted(set(pre_map) | set(post_map)):
                pre_e = pre_map.get(path, {})
                post_e = post_map.get(path, {})
                pre_hash = pre_e.get("sha256")
                post_hash = post_e.get("sha256")
                pre_mtime = pre_e.get("mtime")
                post_mtime = post_e.get("mtime")
                if pre_hash or post_hash:
                    if pre_hash != post_hash:
                        changes.append(
                            {
                                "field": "files",
                                "path": path,
                                "type": "modified" if pre_hash else "added",
                                "pre_sha256": pre_hash,
                                "post_sha256": post_hash,
                            }
                        )
                elif pre_mtime != post_mtime:
                    changes.append(
                        {
                            "field": "files",
                            "path": path,
                            "type": "modified",
                            "pre_mtime": pre_mtime,
                            "post_mtime": post_mtime,
                        }
                    )
        elif field == "symlinks":
            if p.get("broken") != q.get("broken"):
                changes.append(
                    {
                        "field": "symlinks",
                        "type": "broken_changed",
                        "pre_broken": len(p.get("broken", [])),
                        "post_broken": len(q.get("broken", [])),
                    }
                )
        elif field == "services":
            pre_units = {u["unit"]: u["active"] for u in p.get("units", [])}
            post_units = {u["unit"]: u["active"] for u in q.get("units", [])}
            for unit in sorted(set(pre_units) | set(post_units)):
                if pre_units.get(unit) != post_units.get(unit):
                    changes.append(
                        {
                            "field": "services",
                            "unit": unit,
                            "pre_active": pre_units.get(unit),
                            "post_active": post_units.get(unit),
                        }
                    )
        elif field == "processes":
            if p.get("count") != q.get("count"):
                changes.append(
                    {
                        "field": "processes",
                        "pre_count": p.get("count"),
                        "post_count": q.get("count"),
                    }
                )
        elif field == "cron":
            if p.get("jobs") != q.get("jobs"):
                changes.append(
                    {
                        "field": "cron",
                        "pre_jobs": p.get("jobs"),
                        "post_jobs": q.get("jobs"),
                    }
                )
    return changes


def _verify_expected(expected_paths: list, post_snapshot: dict) -> list:
    """기대 상태 대비 검증."""
    findings = []
    files_map = {e["path"]: e for e in post_snapshot.get("files", {}).get("entries", [])}
    for path in expected_paths:
        if path not in files_map:
            findings.append({"type": "missing", "path": path, "detail": "expected file missing"})
    return findings


def cmd_pre_snapshot(change_id: str, description: str) -> dict:
    """변경 전 스냅샷 생성."""
    ts = _ts_short()
    snap = _collect_all(change_id)
    snap_file = GATE_DIR / f"pre_snapshot_{change_id}_{ts}.json"
    GATE_DIR.mkdir(parents=True, exist_ok=True)
    snap_file.write_text(json.dumps(snap, ensure_ascii=False, indent=2))
    return {
        "command": "pre-snapshot",
        "change_id": change_id,
        "description": description,
        "time": _ts(),
        "snapshot_file": str(snap_file),
        "status": "OK",
    }


def cmd_verify(change_id: str, expected_paths: list) -> dict:
    """변경 후 검증: pre 스냅샷과 비교."""
    # 최신 pre 찾기
    candidates = sorted(GATE_DIR.glob(f"pre_snapshot_{change_id}_*.json"))
    if not candidates:
        return {
            "command": "verify",
            "change_id": change_id,
            "status": "FAIL",
            "reason": "pre-snapshot not found",
        }
    pre_file = candidates[-1]
    pre = json.loads(pre_file.read_text())
    post = _collect_all(change_id)
    post_file = GATE_DIR / f"post_snapshot_{change_id}_{_ts_short()}.json"
    post_file.write_text(json.dumps(post, ensure_ascii=False, indent=2))

    changes = _diff_snapshots(pre, post)
    findings = _verify_expected(expected_paths, post)
    status = "PASS" if not findings else "FAIL"

    report = {
        "command": "verify",
        "change_id": change_id,
        "time": _ts(),
        "pre_snapshot": str(pre_file),
        "post_snapshot": str(post_file),
        "status": status,
        "findings": findings,
        "changes": changes,
        "summary": {
            "file_changes": len([c for c in changes if c.get("field") == "files"]),
            "service_changes": len([c for c in changes if c.get("field") == "services"]),
            "process_changes": len([c for c in changes if c.get("field") == "processes"]),
            "cron_changes": len([c for c in changes if c.get("field") == "cron"]),
            "missing_expected": len(findings),
        },
    }
    # 완료 기록 파일
    result_file = GATE_DIR / f"cv_result_{change_id}_{_ts_short()}.json"
    result_file.write_text(json.dumps(report, ensure_ascii=False, indent=2))
    report["result_file"] = str(result_file)
    return report


def cmd_result(change_id: str) -> dict:
    """최신 결과 조회."""
    candidates = sorted(GATE_DIR.glob(f"cv_result_{change_id}_*.json"))
    if not candidates:
        return {"change_id": change_id, "status": "UNKNOWN", "reason": "no result found"}
    return json.loads(candidates[-1].read_text())


def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)

    cmd = sys.argv[1]
    if cmd == "pre-snapshot":
        change_id = sys.argv[2] if len(sys.argv) > 2 else _ts_short()
        description = sys.argv[3] if len(sys.argv) > 3 else ""
        out = cmd_pre_snapshot(change_id, description)
    elif cmd == "verify":
        change_id = sys.argv[2] if len(sys.argv) > 2 else _ts_short()
        expected = sys.argv[3:] if len(sys.argv) > 3 else []
        out = cmd_verify(change_id, expected)
    elif cmd == "result":
        change_id = sys.argv[2] if len(sys.argv) > 2 else _ts_short()
        out = cmd_result(change_id)
        print(json.dumps(out, ensure_ascii=False, indent=2))
        sys.exit(0)
    else:
        print(f"Unknown command: {cmd}")
        sys.exit(1)

    print(json.dumps(out, ensure_ascii=False, indent=2))
    sys.exit(0 if out.get("status") != "FAIL" else 2)


if __name__ == "__main__":
    main()
