#!/usr/bin/env python3
"""weekly_bak_log_clean.py — 30일 지난 .bak / 임시 로그를 안전하게 아카이브하는 주간 정리기.

만든 곳: keyring_2 / 티켓 261212-101 (2026-12-12)

안전 원칙
  * 기본은 dry-run. 실제 이동은 --apply 를 줘야 한다.
  * 삭제하지 않는다. `~/.hermes/trash_bak_archive/<YYYYMMDD>/<원래경로>` 로 옮겨 되돌릴 수 있게 한다.
  * 허용된 뿌리 디렉터리 화이트리스트 안에서만 본다.
  * `인우` 가 들어간 경로, `flag` 가 들어간 경로, .git / node_modules / venvs / site-packages 는 절대 건드리지 않는다.
  * 현재 서비스가 쓰는 로그(최근 30일 안에 수정된 것)는 후보에서 빠진다.
  * 이동 후보는 .bak* / .tmp / .log 확장자로 한정한다. 그 외 파일은 손대지 않는다.

사용
  python3 weekly_bak_log_clean.py            # 점검만 (보고서 JSON 출력)
  python3 weekly_bak_log_clean.py --apply    # 실제 아카이브 이동
  python3 weekly_bak_log_clean.py --days 30 --json
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import stat
import sys
import tempfile
import time
from pathlib import Path

HOME = Path("/home/fred9303")
ARCHIVE_ROOT = HOME / ".hermes" / "trash_bak_archive"

# 이 뿌리들 안에서만 본다. (maxdepth 로 깊이를 제한한다)
ROOTS = [
    (HOME, 1),
    (HOME / ".hermes" / "scripts", 1),
    (HOME / ".hermes" / "services" / "runtime" / "dashboard", 1),
    (HOME / "work_staging", 1),
    (HOME / ".hermes" / "logs", 2),
]

BLOCK_WORDS = ("인우", "flag", "node_modules", ".git", "venvs", "site-packages",
               "trash_bak_archive", "_bak_archive")
SUFFIXES = (".bak", ".tmp", ".log")
PATTERNS = (".bak_", ".bak2", ".bak3", ".bak.", ".bak-")

MAX_FILES = 5000  # 폭주 방지


def blocked(path: Path) -> bool:
    s = str(path)
    return any(w in s for w in BLOCK_WORDS)


def is_candidate(p: Path) -> bool:
    name = p.name
    if name.endswith(".bak") or name.endswith(".tmp") or name.endswith(".log"):
        return True
    return any(m in name for m in PATTERNS)


def walk_root(root: Path, maxdepth: int, cutoff: float, out: list, *, tar_log_dir=None):
    if not root.exists() or blocked(root):
        return
    root_depth = len(root.parts)
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        d = Path(dirpath)
        if blocked(d) or len(d.parts) - root_depth >= maxdepth:
            dirnames[:] = []
        else:
            dirnames[:] = [x for x in dirnames if not blocked(d / x)]
        for fn in filenames:
            if len(out) >= MAX_FILES:
                return
            p = d / fn
            if blocked(p) or p.is_symlink() or not p.is_file():
                continue
            # *.tar.gz directly under logs are report-only when the guard is on.
            if p.parent == tar_log_dir and p.name.endswith(".tar.gz"):
                continue
            if not is_candidate(p):
                continue
            try:
                st = p.stat()
            except OSError:
                continue
            if st.st_mtime >= cutoff:
                continue
            out.append({"path": str(p), "bytes": st.st_size,
                        "mtime": time.strftime("%Y-%m-%d", time.localtime(st.st_mtime))})


def _regular_files(folder: Path, pattern: str):
    if folder.is_symlink() or blocked(folder):
        return
    for path in folder.glob(pattern):
        if blocked(path):
            continue
        try:
            info = path.lstat()
        except OSError:
            continue
        if stat.S_ISREG(info.st_mode):
            yield path, info


def _bloat_report(hermes: Path):
    tar_logs = sorted(_regular_files(hermes / "logs", "*.tar.gz"),
                      key=lambda row: (row[1].st_mtime_ns, row[0].name))
    excess = tar_logs[:max(0, len(tar_logs) - 7)]
    state_alerts = sorted(
        (path.name, info.st_size)
        for path, info in _regular_files(hermes / "state", "*.json")
        if info.st_size >= 5 * 1024 * 1024
    )
    return {
        "tar_logs": len(tar_logs),
        "archive_move_candidates": [
            {"from": str(path), "to": str(hermes / "backups" / path.name), "bytes": info.st_size}
            for path, info in excess
        ],
        "state_json_alerts": [{"name": name, "bytes": size} for name, size in state_alerts],
    }


def _write_bloat_report(state: Path, report):
    if state.is_symlink() or blocked(state) or not state.is_dir():
        return
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=state,
                                     prefix=".weekly_bloat_guard.", delete=False) as stream:
        json.dump(report, stream, ensure_ascii=False, indent=1)
        stream.write("\n")
    os.replace(stream.name, state / "weekly_bloat_guard.json")


# --- 생명주기 평가 (티켓 270101-ADV3-SELF-COMPRESS, 2027-01-01 muse_2) ---
# scripts_layer_map.json의 lifecycle 병합 결과를 재사용해 부품을 6축으로
# 평가한다. 읽기 전용: 삭제·아카이브 이동을 하지 않으며, 은퇴 후보 산출까지만
# 한다. 실제 아카이브 이동은 의존성·복구 검증 뒤 별도 승인으로만 한다.
# 끄는 법: LIFECYCLE_EVAL_V1=0 (보고에서 평가 절이 빠진다).
LAYER_MAP = HOME / ".hermes" / "state" / "scripts_layer_map.json"
SCRIPTS_DIR = HOME / ".hermes" / "scripts"
# 저빈도여도 사고 때 핵심인 부품: 사용 빈도만으로 은퇴시키지 않는다.
PROTECTED_WORDS = ("backup", "restore", "recover", "snapshot", "rollback",
                   "rescue", "watchdog", "reaper")
_STAGE = {"실사용(동적/로그)": "채택·재사용", "휴면 보관": "실험·보관",
          "은퇴 후보": "은퇴 후보(아카이브 이동은 의존성·복구 검증 후 별도 승인)"}


def _is_protected(name: str, core_indeg: dict) -> bool:
    return name in core_indeg or any(w in name for w in PROTECTED_WORDS)


def _final_verdict(name: str, verdict: str, core_indeg: dict) -> str:
    if _is_protected(name, core_indeg):
        if verdict == "은퇴 후보":
            return "보호(저빈도 핵심)·은퇴후보 취소"
        return "보호 유지"
    return verdict


def lifecycle_eval(map_path: Path = LAYER_MAP) -> dict:
    """생명주기 6축 평가. 측정 못 한 축은 None으로 정직하게 남긴다."""
    try:
        data = json.loads(map_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"available": False, "reason": "scripts_layer_map.json 없음/깨짐"}
    core_indeg = {c["name"].removesuffix(".py"): c.get("indeg", 0)
                  for c in data.get("core", []) if isinstance(c, dict)}
    zero_ref = {row[0].removesuffix(".py") for row in data.get("zero_ref_old7", [])
                if isinstance(row, list) and row}
    entries, overrides, retire_final = {}, [], []
    for name, info in sorted((data.get("lifecycle") or {}).items()):
        verdict = (info or {}).get("verdict", "미판정")
        final = _final_verdict(name, verdict, core_indeg)
        if final != verdict and verdict == "은퇴 후보":
            overrides.append(name)
        if final == "은퇴 후보":
            retire_final.append(name)
        script = SCRIPTS_DIR / (name + ".py")
        size = script.stat().st_size if script.is_file() else None
        entries[name] = {
            "verdict_before": verdict,
            "verdict_final": final,
            "stage": "보호 유지" if final.startswith("보호")
                     else _STAGE.get(verdict, "미분류"),
            "axes": {
                "실행빈도": ("높음(실사용)" if verdict.startswith("실사용")
                             else "낮음" + ("·무참조7일+" if name in zero_ref else "")),
                "고유가치": ("보호분류" if _is_protected(name, core_indeg)
                             else "일반"),
                "의존관계_indeg": core_indeg.get(name, 0),
                "유지비용_bytes": size,
                "사고기여도": None,   # 미측정: 추정으로 채우지 않는다
                "토큰절약량": None,   # 미측정
            },
        }
    adapters = data.get("adapters") or []
    lifecycle = data.get("lifecycle") or {}
    named = {
        "팀버스(team_bus)": {
            "core_indeg": core_indeg.get("team_bus"),
            "판정": _final_verdict("team_bus", "실사용(동적/로그)", core_indeg)},
        "사내통신방(hq 계열)": {
            "adapter_count": sum(1 for a in adapters if a.startswith("hq")),
            "lifecycle": {k: v.get("verdict") for k, v in lifecycle.items()
                          if k.startswith("hq")}},
        "하이브마인드(hive_lesson_decay)": {
            "lifecycle": (lifecycle.get("hive_lesson_decay") or {}).get("verdict")},
        "하이브링": {"상태": "scripts 안에서 해당 파일 미확인"},
    }
    counts = {}
    for e in entries.values():
        counts[e["verdict_final"]] = counts.get(e["verdict_final"], 0) + 1
    return {"available": True, "map_ts": data.get("ts"),
            "lifecycle_verified_at": data.get("lifecycle_verified_at"),
            "evaluated": len(entries), "final_counts": counts,
            "protected_overrides": overrides,
            "retirement_candidates_final": retire_final,
            "named_systems": named, "entries": entries,
            "deletions": 0, "archive_moves": 0}


def lifecycle_self_test() -> int:
    """보호 규칙 시험: 백업·복구류와 코어는 어떤 판정에서도 은퇴 후보가 안 된다."""
    core = {"team_bus": 8}
    cases = [
        ("local_db_backup_rotate", "은퇴 후보", True),
        ("nas_snapshot", "은퇴 후보", True),
        ("restore_drill", "휴면 보관", True),
        ("rollback_helper", "은퇴 후보", True),
        ("bridge_watchdog", "은퇴 후보", True),
        ("team_bus", "은퇴 후보", True),
        ("neon_hub_brief", "은퇴 후보", False),
        ("chart_formatter", "휴면 보관", False),
    ]
    failed = []
    for name, verdict, protected in cases:
        final = _final_verdict(name, verdict, core)
        if protected and final == "은퇴 후보":
            failed.append(name)
        if not protected and final != verdict:
            failed.append(name)
    report = lifecycle_eval()
    if report.get("available"):
        bad = [n for n in report["retirement_candidates_final"]
               if _is_protected(n, {c["name"].removesuffix(".py"): 1
                                    for c in json.loads(
                                        LAYER_MAP.read_text(encoding="utf-8")
                                    ).get("core", [])})]
        if bad:
            failed.extend(bad)
        if report["deletions"] or report["archive_moves"]:
            failed.append("삭제/이동 발생")
    print(json.dumps({"self_test": "fail" if failed else "pass",
                      "failed": failed,
                      "evaluated": report.get("evaluated"),
                      "protected_overrides": report.get("protected_overrides"),
                      "retirement_candidates_final":
                          report.get("retirement_candidates_final")},
                     ensure_ascii=False))
    return 1 if failed else 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    modes = ap.add_mutually_exclusive_group()
    modes.add_argument("--apply", action="store_true")
    modes.add_argument("--dry-run", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--lifecycle", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return lifecycle_self_test()
    if args.lifecycle:
        print(json.dumps(lifecycle_eval(), ensure_ascii=False, indent=1))
        return 0

    guard_on = os.environ.get("WEEKLY_BLOAT_GUARD_V1", "1") != "0"
    hermes = HOME / ".hermes"
    tar_log_dir = hermes / "logs" if guard_on else None
    cutoff = time.time() - args.days * 86400
    found: list = []
    for root, depth in ROOTS:
        walk_root(root, depth, cutoff, found, tar_log_dir=tar_log_dir)

    found.sort(key=lambda x: -x["bytes"])
    total = sum(f["bytes"] for f in found)

    moved, failed = [], []
    if args.apply and found:
        stamp = time.strftime("%Y%m%d")
        for f in found:
            src = Path(f["path"])
            try:
                rel = src.relative_to(HOME)
            except ValueError:
                failed.append({"path": str(src), "error": "outside_home"})
                continue
            dst = ARCHIVE_ROOT / stamp / rel
            try:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.move(str(src), str(dst))
                moved.append({"from": str(src), "to": str(dst), "bytes": f["bytes"]})
            except OSError as e:
                failed.append({"path": str(src), "error": str(e)})

    report = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "mode": "apply" if args.apply else "dry-run",
        "older_than_days": args.days,
        "candidates": len(found),
        "candidate_bytes": total,
        "candidate_mb": round(total / 1048576, 2),
        "moved": len(moved),
        "failed": len(failed),
        "top": found[:15],
        "failures": failed[:10],
        "archive_root": str(ARCHIVE_ROOT),
    }
    if os.environ.get("LIFECYCLE_EVAL_V1", "1") != "0":
        life = lifecycle_eval()
        report["lifecycle_eval"] = {k: life.get(k) for k in (
            "available", "evaluated", "final_counts", "protected_overrides",
            "retirement_candidates_final", "named_systems",
            "deletions", "archive_moves")}
    if guard_on:
        guard = _bloat_report(hermes)
        report["bloat_guard"] = guard
        if args.apply:
            try:
                _write_bloat_report(hermes / "state", {"ts": report["ts"], **guard})
            except OSError as exc:
                guard["report_write_error"] = str(exc)

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=1))
    else:
        print(f"[{report['mode']}] {args.days}일 지난 .bak·임시로그 후보 "
              f"{report['candidates']}건 / {report['candidate_mb']}MB")
        for f in found[:15]:
            print(f"  - {f['mtime']} {f['bytes']:>10,}B  {f['path']}")
        if args.apply:
            print(f"  아카이브 이동 {len(moved)}건, 실패 {len(failed)}건 → {ARCHIVE_ROOT}")
        else:
            print("  (점검 모드: 아무것도 옮기지 않았습니다. 실제 정리는 --apply)")
        if guard_on:
            candidates = guard["archive_move_candidates"]
            alerts = guard["state_json_alerts"]
            error = guard.get("report_write_error")
            if candidates or alerts or error:
                names = ", ".join(json.dumps(row["name"], ensure_ascii=False) for row in alerts)
                details = f" ({names})" if names else ""
                print(f"  주간 용량 경보: tar.gz 이동 후보 {len(candidates)}건, "
                      f"state JSON 5 MiB 이상 {len(alerts)}건{details}"
                      + (" · 상태 보고서 쓰기 실패" if error else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
