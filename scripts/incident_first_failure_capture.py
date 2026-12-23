#!/usr/bin/env python3
"""Read-only journal evidence capture for the first failure of a service."""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import subprocess
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / "runtime" / "incidents"
INDEX_NAME = "INDEX.json"
# Ordinary network fallback warnings are not enough to call something the first failure.
ERROR_RE = re.compile(r"ERROR|Traceback|FAILED|exited code|restart limit|status=\d+")
SECRET_RE = re.compile(r"(?i)(authorization|api[_-]?key|token|password|secret)=\S+")


def _run(args: list[str], timeout: float = 20.0) -> tuple[int, str, str]:
    try:
        p = subprocess.run(args, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout or "", p.stderr or ""
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 125, "", str(exc)


def redact(line: str) -> str:
    return SECRET_RE.sub(lambda m: m.group(1) + "=<redacted>", line)


def first_failure(lines: list[str]) -> dict[str, object]:
    hits = [i for i, line in enumerate(lines) if ERROR_RE.search(line)]
    if not hits:
        return {"found": False, "index": None, "line": None, "context": []}
    index = hits[0]
    start = max(0, index - 20)
    end = min(len(lines), index + 41)
    return {
        "found": True,
        "index": index,
        "line": redact(lines[index]),
        "context": [redact(line) for line in lines[start:end]],
    }


def signature(unit: str, first: dict[str, object]) -> str:
    seed = f"{unit}|{first.get('line') or 'evidence_gap'}"
    return hashlib.sha256(seed.encode()).hexdigest()[:16]


def rebuild_index(output_dir: Path) -> Path:
    artifacts = []
    for path in sorted(output_dir.glob("first-failure-*.json")):
        if path.name == INDEX_NAME:
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        try:
            artifact_ref = str(path.relative_to(ROOT))
        except ValueError:
            artifact_ref = str(path)
        artifacts.append({
            "artifact": artifact_ref,
            "unit": data.get("unit"),
            "captured_at": data.get("captured_at"),
            "classification": data.get("classification"),
            "incident_signature": data.get("incident_signature"),
            "first_failure": (data.get("first_failure") or {}).get("line"),
        })
    index = {
        "version": "1.0",
        "updated_at": datetime.now(timezone.utc).isoformat(),
        "read_only_source": True,
        "artifacts": artifacts,
    }
    path = output_dir / INDEX_NAME
    path.write_text(json.dumps(index, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return path


def render_rootcause_markdown(incident: dict[str, object]) -> str:
    unit = str(incident.get("unit") or "unknown")
    captured_at = str(incident.get("captured_at") or "")
    classification = str(incident.get("classification") or "evidence_gap")
    sig = str(incident.get("incident_signature") or "")
    service = incident.get("service") or {}
    state = service.get("state") if isinstance(service, dict) else {}
    first = incident.get("first_failure") or {}
    first_line = first.get("line") if isinstance(first, dict) else None
    context = first.get("context") if isinstance(first, dict) else []

    active_state = state.get("ActiveState", "unknown") if isinstance(state, dict) else "unknown"
    sub_state = state.get("SubState", "unknown") if isinstance(state, dict) else "unknown"
    exit_status = state.get("ExecMainStatus", "unknown") if isinstance(state, dict) else "unknown"
    restarts = state.get("NRestarts", "unknown") if isinstance(state, dict) else "unknown"

    context_block = "\n".join(str(line) for line in (context or [])[:30]) or "(로그 문맥 없음)"

    return (
        f"# {unit} 실패 원인 분석 보고\n\n"
        f"> 수집 일시: {captured_at}\n"
        f"> 형식: Fact / Evidence / Risk / Decision\n"
        f"> 분류: {classification} (signature: {sig})\n\n"
        f"---\n\n"
        f"## Fact\n"
        f"- 유닛 `{unit}` 상태: ActiveState={active_state}, SubState={sub_state}, "
        f"ExecMainStatus={exit_status}, NRestarts={restarts}\n"
        f"- 첫 실패 로그: {first_line or '미확인 (evidence_gap)'}\n\n"
        f"## Evidence\n"
        f"```text\n{context_block}\n```\n\n"
        f"## Risk\n"
        f"- 서비스 중단 또는 반복 재시작으로 인한 기능 지연 가능성\n\n"
        f"## Decision\n"
        f"- {incident.get('next_step', '증거 검토 후 최소 복구 적용')}\n"
    )


def capture(unit: str, since: str, output_dir: Path) -> Path:
    rc, journal, stderr = _run(["journalctl", "--user", "-u", unit, "--since", since, "--no-pager", "-o", "short-iso"])
    lines = journal.splitlines()
    first = first_failure(lines)
    show_rc, show, show_err = _run(["systemctl", "--user", "show", unit, "-p", "ActiveState,SubState,MainPID,NRestarts,ExecMainStatus", "--no-pager"])
    state = dict(item.split("=", 1) for item in show.splitlines() if "=" in item)
    now = datetime.now(timezone.utc)
    incident = {
        "captured_at": now.isoformat(),
        "unit": unit,
        "since": since,
        "read_only": True,
        "journal": {"returncode": rc, "stderr": stderr[-500:] if stderr else "", "line_count": len(lines)},
        "service": {"returncode": show_rc, "stderr": show_err[-500:] if show_err else "", "state": state},
        "first_failure": first,
        "incident_signature": signature(unit, first),
        "classification": "first_failure_found" if first["found"] else "evidence_gap",
        "impact": "unknown_pending_runtime_verification",
        "next_step": "Classify and apply minimal recovery only after reviewing this artifact.",
    }
    output_dir.mkdir(parents=True, exist_ok=True)
    stamp = now.strftime("%Y%m%dT%H%M%SZ")
    safe_unit = re.sub(r"[^A-Za-z0-9_.-]+", "_", unit)
    path = output_dir / f"first-failure-{safe_unit}-{stamp}.json"
    path.write_text(json.dumps(incident, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    md_path = output_dir / f"rootcause-{safe_unit}-{stamp}.md"
    md_path.write_text(render_rootcause_markdown(incident), encoding="utf-8")
    rebuild_index(output_dir)
    return path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--unit", required=True)
    parser.add_argument("--since", default="2 hours ago")
    parser.add_argument("--output-dir", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    path = capture(args.unit, args.since, args.output_dir)
    print(json.dumps({"ok": True, "read_only": True, "artifact": str(path)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
