#!/usr/bin/env python3
"""0원 크론 래퍼: Broken loop + Knowledge 연결률 주간 리포트 (원 잡 jiwoo_d31b42739cb1, 월 03:00).

목적
- 원 프롬프트의 8가지 지표 수집 + flow_linker --verify + journalctl 확인을 LLM 없이 그대로
  실행하고, BROKEN_LOOP_RESOLUTION_REPORT.md 를 같은 경로·같은 구성으로 갱신한다.
- 지난 회차 스냅샷(~/.hermes/state/cron0won_broken_loop_history.json)과 비교해 추세를 적는다.
- 측정값만으로 문장을 만들고, 추측은 '측정 불가'로 표시한다(0토큰 템플릿).

롤백: jobs.json.bak_noagent4_261226 복원(또는 `hermes -p default cron edit jiwoo_d31b42739cb1 --agent`)
"""
from __future__ import annotations

import json
import os
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERMES = Path(os.environ.get("HERMES_HOME", "/home/fred9303/.hermes"))
SCRIPTS = HERMES / "scripts"
REPORT = HERMES / "resources" / "state" / "BROKEN_LOOP_RESOLUTION_REPORT.md"
HISTORY = HERMES / "state" / "cron0won_broken_loop_history.json"
LOG = HERMES / "logs" / "cron0won_weekly_broken_loop.log"

PROFILE = "jiwoo_hermes_bot"
PROFILE_DIR = HERMES / "profiles" / PROFILE
LOOKUP_DIR = HERMES / "resources" / "state" / "runtime"
QUARANTINE_ARCHIVE = HERMES / "archive" / "profiles" / PROFILE / "quarantine-curator-backups-20260803"
UNITS = [
    "archive-health-gate",
    "skill-usage-tracker",
    "cron-health-scan",
    "knowledge-index-refresh",
    "phase8-verification-gate",
    "silent-death-probe",
]
ARTIFACTS = {
    "hermes_paths.py": [],
    "flow_linker.py": ["scripts/knowledge"],
    "knowledge_link_applier.py": ["scripts/knowledge"],
    "cron_health_scan.py": [],
    "phase8_verification_gate.py": [],
    "silent_death_probe.py": [],
}
SEARCH_ROOTS = [
    ("scripts", 3),
    ("libs", 3),
    ("knowledge", 3),
    ("governance", 3),
    ("tools", 3),
    ("_archive", 4),
    ("archive", 4),
    ("runtime", 3),
]
FLOW_LINKER = SCRIPTS / "knowledge" / "flow_linker.py"
KNOWLEDGE_DIR = HERMES / "governance" / "knowledge"


def _log(text: str) -> None:
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().astimezone().strftime("%Y-%m-%d %H:%M:%S %Z")
        with LOG.open("a", encoding="utf-8") as f:
            f.write(f"[{stamp}] {text}\n")
        tail = LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-200:]
        LOG.write_text("\n".join(tail) + "\n", encoding="utf-8")
    except Exception:
        pass


def _run(cmd: list[str], cwd: Path | None = None, timeout: int = 30) -> tuple[int, str, str]:
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout, cwd=str(cwd) if cwd else None)
        return p.returncode, (p.stdout or "").strip(), (p.stderr or "").strip()
    except subprocess.TimeoutExpired:
        return 124, "", f"timeout {timeout}s"
    except Exception as exc:  # noqa: BLE001
        return 127, "", str(exc)


def _find_artifact(name: str, extra_dirs: list[str]) -> str | None:
    candidates = [SCRIPTS / d / name for d in extra_dirs]
    for c in candidates:
        if c.exists():
            return str(c)
    for root_name, maxdepth in SEARCH_ROOTS:
        root = HERMES / root_name
        if not root.is_dir():
            continue
        base_depth = len(root.parts)
        for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
            p = Path(dirpath)
            if len(p.parts) - base_depth >= maxdepth:
                dirnames[:] = []
            dirnames[:] = [d for d in dirnames if d not in ("__pycache__", "node_modules", ".git")]
            if name in filenames:
                return str(p / name)
    return None


def _broken_symlinks(root: Path) -> list[str]:
    broken: list[str] = []
    if not root.exists():
        return broken
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for n in list(dirnames) + filenames:
            full = Path(dirpath) / n
            try:
                if full.is_symlink() and not full.exists():
                    broken.append(str(full))
            except OSError:
                pass
    return broken


def _unit_states() -> dict[str, str]:
    states: dict[str, str] = {}
    for u in UNITS:
        parts = []
        for suffix in ("service", "timer"):
            rc, out, _ = _run(["systemctl", "--user", "is-active", f"{u}.{suffix}"], timeout=10)
            parts.append(f"{suffix}={out.splitlines()[0] if out else 'unknown'}(rc={rc})")
        states[u] = " ".join(parts)
    return states


def _flow_linker_verify() -> tuple[int, list[str], str]:
    rc, out, err = _run([sys.executable, str(FLOW_LINKER), "--verify"], cwd=KNOWLEDGE_DIR, timeout=40)
    lines = [l for l in out.splitlines() if l.strip()]
    return rc, lines, err


def _journal_lines() -> tuple[int, list[str]]:
    rc, out, err = _run(
        ["journalctl", "--user", "-u", "knowledge-index-refresh.service", "--since", "7 days ago", "--no-pager"],
        timeout=20,
    )
    if rc != 0 and not out:
        return rc, [err or "journalctl 실패"]
    lines = [l for l in out.splitlines() if l.strip()]
    no_entries = len(lines) == 1 and "No entries" in lines[0]
    return 0, ([] if no_entries else lines[-10:])


def _load_history() -> list[dict]:
    try:
        data = json.loads(HISTORY.read_text(encoding="utf-8"))
        return data if isinstance(data, list) else []
    except Exception:
        return []


def _save_history(hist: list[dict]) -> None:
    try:
        HISTORY.parent.mkdir(parents=True, exist_ok=True)
        tmp = HISTORY.with_suffix(".tmp")
        tmp.write_text(json.dumps(hist[-52:], ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, HISTORY)
    except Exception:
        pass


def main() -> int:
    now = datetime.now().astimezone()
    # 1) 지표 수집
    lookups = sorted(LOOKUP_DIR.glob("session_start_lookup_*.json")) if LOOKUP_DIR.is_dir() else []
    lookups_recent = [p for p in lookups if now.timestamp() - p.stat().st_mtime <= 7 * 86400]
    broken = _broken_symlinks(PROFILE_DIR / "skills")
    resume = PROFILE_DIR / "SESSION_RESUME.md"
    resume_lines = len(resume.read_text(encoding="utf-8", errors="replace").splitlines()) if resume.exists() else None
    start_check = SCRIPTS / "session_start_check.py"
    q_files = sorted(p for p in QUARANTINE_ARCHIVE.rglob("*") if p.is_file()) if QUARANTINE_ARCHIVE.is_dir() else []
    q_exists = QUARANTINE_ARCHIVE.is_dir()
    units = _unit_states()
    inactive_units = [u for u, s in units.items() if s.count("(rc=0)") == 0]
    artifacts: dict[str, str | None] = {a: _find_artifact(a, d) for a, d in ARTIFACTS.items()}
    art_present = [a for a, p in artifacts.items() if p]
    art_missing = [a for a, p in artifacts.items() if not p]
    flow_rc, flow_lines, flow_err = _flow_linker_verify()
    flow_metric_lines = [l for l in flow_lines if any(k in l for k in ("incidents_with_decision", "decisions_with_lesson", "lessons_with_decision"))]
    flow_warn_pass = [l for l in flow_lines if l.startswith(("WARN", "PASS"))]
    jrc, j_lines = _journal_lines()
    applied_lines = [l for l in j_lines if ("applied" in l.lower() or "suggestions" in l.lower())]

    prev = None
    hist = _load_history()
    if hist:
        prev = hist[-1]

    snapshot = {
        "generated_at": now.isoformat(timespec="seconds"),
        "artifacts_present": len(art_present),
        "artifacts_total": len(artifacts),
        "lookups_total": len(lookups),
        "lookups_7d": len(lookups_recent),
        "broken_symlinks": len(broken),
        "resume_lines": resume_lines,
        "quarantine_archive_files": len(q_files),
        "inactive_units": inactive_units,
        "flow_metric_lines": len(flow_metric_lines),
        "journal_applied_lines": len(applied_lines),
    }

    def trend(key: str) -> str:
        if prev is None:
            return "첫 0원 실행(비교 대상 없음)"
        if key not in prev:
            return "이전 기록에 없음"
        a, b = prev.get(key), snapshot.get(key)
        if a == b:
            return f"지난 회차와 동일({b})"
        return f"지난 회차 {a} → 이번 {b}"

    # 2) 리포트 작성 (기존과 같은 경로·같은 절 구성)
    L: list[str] = []
    L.append("# BROKEN LOOP RESOLUTION REPORT")
    L.append("")
    L.append(f"*0토큰 템플릿 실행: {now.strftime('%Y-%m-%d %H:%M %Z')} (`cron0won_weekly_broken_loop.py`)*")
    L.append("")
    L.append("## Key Metrics")
    L.append(f"- **Session start lookup files (recent)**: {len(lookups_recent)} (전체 {len(lookups)})  ")
    L.append(f"- **Broken symlinks in `profiles/{PROFILE}/skills/`**: {len(broken)}  ")
    L.append(f"- **`SESSION_RESUME.md` lines**: {resume_lines if resume_lines is not None else 'missing'}  ")
    L.append(f"- **`session_start_check.py`**: {'present' if start_check.exists() else 'missing'}  ")
    L.append(f"- **Quarantine archive files**: {len(q_files)} ({'디렉터리 있음' if q_exists else 'directory missing'})  ")
    L.append(f"- **Systemd user units for specified names**: active {len(UNITS) - len(inactive_units)}/{len(UNITS)}  ")
    for u in UNITS:
        L.append(f"  - `{u}`: {units[u]}  ")
    L.append(f"- **Artifacts existing**: {len(art_present)}/{len(artifacts)}  ")
    for a, p in artifacts.items():
        L.append(f"  - `{a}`: {'present' if p else 'missing'}" + (f" (`{p}`)" if p and not p.startswith(str(SCRIPTS / a)) else "") + "  ")
    L.append("")
    L.append("## Resolution Rate")
    L.append(f"- **Artifacts + runtime connection**: **{len(art_present)}** ({len(art_present)}/{len(artifacts)} artifacts · runtime lookup files {len(lookups)})  ")
    L.append(f"- **추세**: 아티팩트 {trend('artifacts_present')} · 조회 파일 {trend('lookups_total')}")
    L.append("")
    L.append("## Runtime Gap Findings")
    if not lookups:
        L.append(f"- `{LOOKUP_DIR}` 에 `session_start_lookup_*.json` 이 0건 — 런타임 연결 데이터 없음.")
    else:
        L.append(f"- `session_start_lookup_*.json` 전체 {len(lookups)}건(최근 7일 {len(lookups_recent)}건).")
    if not q_exists:
        L.append(f"- 격리 아카이브 디렉터리 없음: `{QUARANTINE_ARCHIVE}`.")
    else:
        L.append(f"- 격리 아카이브 파일 {len(q_files)}개.")
    if inactive_units:
        L.append(f"- 비활성/미설치 systemd user 유닛 {len(inactive_units)}/{len(UNITS)}: " + ", ".join(f"`{u}`" for u in inactive_units) + ".")
    if broken:
        L.append(f"- 깨진 심링크 {len(broken)}건: " + ", ".join(f"`{b}`" for b in broken[:5]))
    if art_missing:
        L.append(f"- 누락 아티팩트 {len(art_missing)}/6: " + ", ".join(f"`{a}`" for a in art_missing) + ".")
    L.append("")
    L.append("## Knowledge Connection Rate")
    L.append(f"- **flow_linker --verify**: rc={flow_rc} · 출력 {len(flow_lines)}줄" + (f" (`{flow_lines[0]}`)" if flow_lines else "") )
    if flow_metric_lines:
        for l in flow_metric_lines[:10]:
            L.append(f"  - `{l}`")
    else:
        L.append("  - `incidents_with_decision`·`decisions_with_lesson`·`lessons_with_decision` WARN/PASS 줄 **0건** (verify 모드가 모드 문구만 출력)")
    if flow_err:
        L.append(f"  - stderr: `{flow_err[:200]}`")
    if jrc != 0:
        L.append(f"- **journalctl knowledge-index-refresh (7일)**: 확인 실패 ({jrc}) {'; '.join(j_lines)[:200]}")
    elif not j_lines:
        L.append("- **journalctl knowledge-index-refresh (7일)**: 기록 0건")
    else:
        L.append(f"- **journalctl knowledge-index-refresh (7일)**: 마지막 {len(j_lines)}줄 확인, applied/suggestions 줄 {len(applied_lines)}건")
        for l in j_lines[-3:]:
            L.append(f"  - `{l[:180]}`")
    L.append(f"- **추세**: 연결률 지표 {trend('flow_metric_lines')}")
    L.append("")
    L.append("## Per-Loop Resolution Table")
    L.append("| Loop ID | Artifacts Present | Runtime Connection Files | Resolution Status |")
    L.append("|---|---|---|---|")
    L.append(f"| 1 | {len(art_present)}/{len(artifacts)} | {len(lookups)} | {'Complete' if not art_missing and lookups else 'Partial (' + str(len(art_present)) + '/6 artifacts, ' + str(len(lookups)) + ' runtime files)'} |")
    L.append("")
    L.append("## Critical Findings")
    n = 0
    if not flow_metric_lines:
        n += 1
        L.append(f"{n}. **Knowledge 연결률 미출력**: `flow_linker.py --verify` 가 지표 WARN/PASS 줄을 내지 않음.")
    if inactive_units:
        n += 1
        L.append(f"{n}. **비활성 systemd 유닛 {len(inactive_units)}/{len(UNITS)}**: " + ", ".join(f"`{u}`" for u in inactive_units) + ".")
    if art_missing:
        n += 1
        L.append(f"{n}. **누락 아티팩트 {len(art_missing)}/6**: " + ", ".join(f"`{a}`" for a in art_missing) + ".")
    if broken:
        n += 1
        L.append(f"{n}. **깨진 심링크 {len(broken)}건** in `profiles/{PROFILE}/skills/`.")
    if not lookups:
        n += 1
        L.append(f"{n}. **런타임 연결 파일 0건**: `session_start_lookup_*.json` 없음.")
    if not q_exists:
        n += 1
        L.append(f"{n}. **격리 아카이브 없음**: `{QUARANTINE_ARCHIVE}`.")
    if resume_lines is not None:
        n += 1
        L.append(f"{n}. **`SESSION_RESUME.md` {resume_lines}줄** ({trend('resume_lines')}).")
    if n == 0:
        L.append("1. 이번 회차에서 새로 발견된 이상 없음.")
    L.append("")
    L.append("## Next Session Priorities")
    p = 0
    if not flow_metric_lines:
        p += 1
        L.append(f"{p}. `scripts/knowledge/flow_linker.py --verify` 가 `incidents_with_decision`·`decisions_with_lesson`·`lessons_with_decision` WARN/PASS 를 출력하도록 보강.")
    if art_missing:
        p += 1
        L.append(f"{p}. 누락 아티팩트 복구 또는 은퇴 확정: " + ", ".join(f"`{a}`" for a in art_missing) + ".")
    if inactive_units:
        p += 1
        L.append(f"{p}. 비활성 유닛 복구 또는 공식 폐기: " + ", ".join(f"`{u}`" for u in inactive_units) + ".")
    if broken:
        p += 1
        L.append(f"{p}. 깨진 심링크 {len(broken)}건 정리.")
    if not lookups:
        p += 1
        L.append(f"{p}. `session_start_lookup_*.json` 을 만드는 런타임 연결 경로 확인.")
    if p == 0:
        L.append("1. 특별한 조치 없음 — 다음 주간 회차까지 유지.")
    L.append("")
    L.append(f"*Report generated on {now.strftime('%Y-%m-%d %H:%M %Z')} by cron0won_weekly_broken_loop.py (0 tokens).*")
    L.append("")

    try:
        REPORT.parent.mkdir(parents=True, exist_ok=True)
        tmp = REPORT.with_suffix(".tmp")
        tmp.write_text("\n".join(L), encoding="utf-8")
        os.replace(tmp, REPORT)
    except Exception as exc:  # noqa: BLE001
        _log(f"report_write_error={exc}")
        print(f"주간 Broken Loop 리포트 쓰기 실패: {exc}")
        return 1

    hist.append(snapshot)
    _save_history(hist)

    summary = [
        f"주간 Broken Loop 리포트 갱신 ({now.strftime('%Y-%m-%d %H:%M %Z')} · 0토큰)",
        f"- 아티팩트 {len(art_present)}/{len(artifacts)} · lookup {len(lookups)}건 · SESSION_RESUME {resume_lines}줄 · 깨진 심링크 {len(broken)}",
        f"- 비활성 유닛 {len(inactive_units)}/{len(UNITS)} · flow_linker 지표줄 {len(flow_metric_lines)} · knowledge-index-refresh 로그 {len(j_lines)}줄",
        f"- 리포트: {REPORT}",
    ]
    _log(" | ".join(summary))
    print("\n".join(summary))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:  # noqa: BLE001
        print(f"주간 Broken Loop 리포트 실패: 예기치 않은 오류 {exc}")
        sys.exit(1)
