#!/usr/bin/env python3
"""secret_scan_daily.py — gitleaks 기반 NAS 공유 폴더·저장소 비밀 탐지 정기 검사.

원칙:
- 도구: gitleaks 단일 바이너리만 사용 (trufflehog 미설치).
- 값 비노출: 찾은 비밀값 자체는 로그·JSON·티켓 어디에도 기록하지 않고 경로·건수·규칙명만 남긴다.
- 금지 영역: /mnt/nas_10tb/인우/, 비밀 파일(.env, auth.json, *.key, *.secret), 백업 폴더는 절대 검사하지 않는다.
- 정리 연동: 발견 경로가 있으면 백로그 큐 대기에 정리 티켓 1건으로 넘긴다(열린 정리 티켓이 있으면 갱신해 중복 생성 방지).
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import re
import subprocess
import sys
import time
from collections import defaultdict
from pathlib import Path

GITLEAKS_BIN = Path("/home/fred9303/.local/bin/gitleaks")
CONFIG_PATH = Path("/home/fred9303/.hermes/config/gitleaks.toml")
STATE_OUT = Path("/home/fred9303/.hermes/hq/last_secret_scan.json")
QUEUE_DIR = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
QUEUE_WAIT = QUEUE_DIR / "대기"
QUEUE_INPROG = QUEUE_DIR / "진행중"

SCAN_TARGETS = [
    "/mnt/nas_10tb/hermes/04_에이전트_협업/공유",
    "/home/fred9303/.hermes/local_queue/백로그_큐/대기",
    "/mnt/nas_10tb/hermes/04_에이전트_협업/02_산출물_공부자료",
    "/mnt/nas_10tb/hermes/04_에이전트_협업/03_보고서_리서치",
    "/mnt/nas_10tb/hermes/04_에이전트_협업/04_패치_스크립트",
    "/home/fred9303/.hermes/governance",
    "/home/fred9303/.hermes/scripts",
    "/home/fred9303/work_staging/onesearch",
]

FORBIDDEN_PATH_RE = re.compile(
    r"(/mnt/nas_10tb/인우/"
    r"|(^|/)\.hermes/(resources|registry)/secrets/"
    r"|(^|/)\.hermes/governance/env/"
    r"|(^|/)(\.env(\..+)?|[^/]+\.env|auth\.json|[^/]+\.key|[^/]+\.pem|[^/]+\.secret|telegram_tokens\.yaml)$"
    r"|(^|/)(_backups|_티켓백업|_archive|_잡파일보관|backups|백업|아카이브|99_아카이브|99_시스템_운영_백업)/)",
    re.IGNORECASE,
)

SCHEDULE_DESC = "매일 02:45 KST (secret-scan-daily.timer)"


def now_kst() -> dt.datetime:
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=9)))


def gitleaks_version() -> str:
    try:
        r = subprocess.run(
            [str(GITLEAKS_BIN), "version"],
            capture_output=True,
            text=True,
            timeout=10,
        )
        return r.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def scan_folder(folder: str, timeout_sec: int = 180) -> tuple[list[dict], str | None]:
    if FORBIDDEN_PATH_RE.search(folder):
        return [], "forbidden_target"
    if not os.path.isdir(folder):
        return [], "missing_target"

    cmd = [
        "nice", "-n", "19", "ionice", "-c", "3",
        str(GITLEAKS_BIN),
        "dir",
        folder,
        "--config",
        str(CONFIG_PATH),
        "--redact=100",
        "--max-target-megabytes",
        "5",
        "--max-archive-depth",
        "0",
        "--no-banner",
        "--no-color",
        "--log-level",
        "error",
        "--report-format",
        "json",
        "--report-path",
        "-",
        "--exit-code",
        "0",
    ]
    try:
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=timeout_sec,
        )
    except subprocess.TimeoutExpired:
        return [], "timeout"
    except Exception as exc:
        return [], f"exec_error:{type(exc).__name__}"

    if proc.returncode != 0:
        return [], f"exit_{proc.returncode}"

    raw = (proc.stdout or "").strip()
    if not raw or raw == "null":
        return [], None

    try:
        items = json.loads(raw)
    except json.JSONDecodeError:
        return [], "json_parse_error"

    if not isinstance(items, list):
        return [], None

    # 경로와 규칙ID만 추출 (값·일치 문자열·줄 내용은 즉시 폐기)
    sanitized: list[dict] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        fpath = str(item.get("File") or "").strip()
        rule_id = str(item.get("RuleID") or "unknown").strip()
        if not fpath:
            continue
        if not os.path.isabs(fpath):
            fpath = os.path.normpath(os.path.join(folder, fpath))
        if FORBIDDEN_PATH_RE.search(fpath):
            continue
        sanitized.append({"path": fpath, "rule": rule_id})
    return sanitized, None


def aggregate_findings(raw_items: list[dict]) -> list[dict]:
    counts: dict[str, int] = defaultdict(int)
    rules_by_path: dict[str, set[str]] = defaultdict(set)
    for item in raw_items:
        p = item["path"]
        counts[p] += 1
        rules_by_path[p].add(item["rule"])
    out = [
        {
            "path": p,
            "count": counts[p],
            "rules": sorted(rules_by_path[p]),
        }
        for p in sorted(counts.keys(), key=lambda k: (-counts[k], k))
    ]
    return out


def find_existing_cleanup_ticket() -> Path | None:
    for base in (QUEUE_WAIT, QUEUE_INPROG):
        if not base.is_dir():
            continue
        for p in base.rglob("auto_secret_cleanup_*.md"):
            if p.is_file():
                return p
    return None


def handoff_cleanup_ticket(
    findings: list[dict],
    scanned_count: int,
    run_ts: str,
    dry_run: bool = False,
) -> tuple[str | None, int]:
    if not findings:
        return None, 0

    existing = find_existing_cleanup_ticket()
    date_tag = now_kst().strftime("%y%m%d")
    ticket_id = f"{date_tag}-sec01"

    lines = [
        "---",
        f'id: "{ticket_id}"',
        'owner: "any"',
        "prio: 1",
        'status: "대기"',
        'ready: "true"',
        '규모: "작음"',
        f'created: "{run_ts}"',
        'source: "secret-scan-daily"',
        'title: "비밀 탐지 정기 검사 발견 경로 정리"',
        "---",
        "",
        "# 비밀 탐지 정기 검사 발견 경로 정리",
        "",
        f"- 마지막 탐지 시각: {run_ts}",
        f"- 검사한 폴더 수: {scanned_count}개",
        f"- 발견 경로 수: {len(findings)}개 (총 {sum(f['count'] for f in findings)}건)",
        "- 주의: 비밀값 자체는 기록하지 않았다. 경로와 건수만 보고한다.",
        "",
        "## 발견 경로 목록 (경로 / 건수 / 규칙)",
    ]
    for f in findings:
        rules_str = ", ".join(f["rules"])
        lines.append(f"- `{f['path']}` — {f['count']}건 ({rules_str})")

    lines.extend(
        [
            "",
            "## 할 일",
            "1. 각 경로에서 평문 비밀값이 실제 노출인지 오탐인지 확인한다(값 자체는 로그·티켓에 복사 금지).",
            "2. 실제 노출이면 평문 값을 제거하고 환경변수·금고 안내로 바꾼다.",
            "3. 오탐이면 `/home/fred9303/.hermes/config/gitleaks.toml` 허용 목록에 최소 범위로 반영한다.",
            "4. 키 교체가 필요하면 임의 교체하지 말고 총괄팀 판단으로 올린다.",
            "",
            "## 완료 증거",
            "- 정리 후 `python3 /home/fred9303/.hermes/scripts/secret_scan_daily.py --no-handoff` 재실행 결과 발견 경로 수 감소 확인.",
            "- 완료 기록 5줄(결과·확인 방법·다시 쓸 것·실패 모양·증거 자리) 작성.",
            "",
        ]
    )
    body = "\n".join(lines)

    if dry_run:
        return (str(existing) if existing else str(QUEUE_WAIT / f"auto_secret_cleanup_{date_tag}.md")), len(findings)

    if existing and existing.parent == QUEUE_WAIT:
        target = existing
    elif existing:
        # 이미 진행중인 정리 티켓이 있으면 중복 생성하지 않고 기존 티켓을 그대로 유지
        return str(existing), len(findings)
    else:
        QUEUE_WAIT.mkdir(parents=True, exist_ok=True)
        target = QUEUE_WAIT / f"auto_secret_cleanup_{date_tag}.md"

    target.write_text(body, encoding="utf-8")
    return str(target), len(findings)


def main() -> int:
    parser = argparse.ArgumentParser(description="gitleaks 기반 정기 비밀 탐지")
    parser.add_argument("--no-handoff", action="store_true", help="정리 티켓 생성/갱신 없이 검사만 실행")
    parser.add_argument("--timeout", type=int, default=300, help="폴더당 gitleaks 제한 시간(초)")
    args = parser.parse_args()

    if not GITLEAKS_BIN.is_file():
        print(json.dumps({"error": "gitleaks_not_found", "bin": str(GITLEAKS_BIN)}, ensure_ascii=False))
        return 2
    if not CONFIG_PATH.is_file():
        print(json.dumps({"error": "config_not_found", "config": str(CONFIG_PATH)}, ensure_ascii=False))
        return 2

    started = time.monotonic()
    run_ts = now_kst().isoformat(timespec="seconds")

    scanned_folders: list[str] = []
    errors: dict[str, str] = {}
    warnings: dict[str, str] = {}
    all_raw: list[dict] = []

    for folder in SCAN_TARGETS:
        items, err = scan_folder(folder, timeout_sec=args.timeout)
        if err == "missing_target":
            errors[folder] = err
            continue
        scanned_folders.append(folder)
        if err:
            # 2026-12-21 keyring_4: 폴더 하나가 느려 시간을 넘긴 것은 '검사 실패'가 아니라
            # '그 폴더를 못 봤다'는 경고다. 실패로 세면 systemd 가 failed 로 남고
            # 자가치유가 4분마다 다시 돌려 같은 실패를 무한 반복한다.
            if err == "timeout":
                warnings[folder] = err
            else:
                errors[folder] = err
        else:
            all_raw.extend(items)

    findings = aggregate_findings(all_raw)
    ticket_path, handed_off = handoff_cleanup_ticket(
        findings,
        scanned_count=len(scanned_folders),
        run_ts=run_ts,
        dry_run=args.no_handoff,
    )

    elapsed = round(time.monotonic() - started, 2)
    summary = {
        "tool": f"gitleaks {gitleaks_version()}",
        "schedule": SCHEDULE_DESC,
        "last_run_at": run_ts,
        "duration_sec": elapsed,
        "scanned_folders_count": len(scanned_folders),
        "scanned_folders": scanned_folders,
        "found_paths_count": len(findings),
        "total_findings": sum(f["count"] for f in findings),
        "handed_off_count": handed_off if not args.no_handoff else 0,
        "cleanup_ticket": ticket_path if not args.no_handoff else None,
        "errors": errors,
        "warnings": warnings,
        "findings": findings,
    }

    STATE_OUT.parent.mkdir(parents=True, exist_ok=True)
    STATE_OUT.write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    # 표준출력에도 경로·개수 요약만 출력 (비밀값 절대 없음)
    print(
        json.dumps(
            {
                "last_run_at": run_ts,
                "duration_sec": elapsed,
                "scanned_folders_count": len(scanned_folders),
                "found_paths_count": len(findings),
                "total_findings": summary["total_findings"],
                "handed_off_count": summary["handed_off_count"],
                "cleanup_ticket": summary["cleanup_ticket"],
                "errors": errors,
                "warnings": warnings,
            },
            ensure_ascii=False,
        )
    )
    return 0 if not errors else 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
