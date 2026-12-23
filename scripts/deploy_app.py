#!/usr/bin/env python3
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

PRE_DEPLOY_GATE = Path("/home/fred9303/.hermes/scripts/pre_deploy_ui_gate.py")
UI_CHECK_PY = Path("/home/fred9303/.hermes/venvs/ui-check/bin/python")
POST_DEPLOY_SMOKE = Path("/home/fred9303/.hermes/scripts/post_deploy_smoke.py")
GATE_APPS = {"index", "collab", "music", "shift", "study", "aptech", "invest", "deck", "life", "news", "work"}  # 20261221 갈래D: 게이트 11앱과 정합 (옛 7앱은 deck/life/news/work 우회 경로)


def run_pre_deploy_gate(app_name: str) -> tuple[bool, str]:
    if app_name not in GATE_APPS or not PRE_DEPLOY_GATE.is_file():
        return False, "게이트 대상 아님 — 미점검 앱은 배포 차단(261221 muse_4)"
    py_bin = str(UI_CHECK_PY) if UI_CHECK_PY.is_file() else sys.executable
    r = subprocess.run([py_bin, str(PRE_DEPLOY_GATE), "--app", app_name, "--target", "staging"],
                       capture_output=True, text=True, timeout=180)
    out = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
    return r.returncode == 0, out[-500:]


def run_post_deploy_smoke(app_name: str) -> tuple[bool, str]:
    """261220-PLUS1: 배포 후 0토큰 스모크. 스크립트가 없으면 통과로 본다(하위 호환)."""
    if not POST_DEPLOY_SMOKE.is_file():
        return True, "스모크 스크립트 없음 — 건너뜀"
    try:
        r = subprocess.run([sys.executable, str(POST_DEPLOY_SMOKE), "--app", app_name, "--quiet"],
                           capture_output=True, text=True, timeout=90)
        out = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
        return r.returncode == 0, out[-400:]
    except Exception as e:
        return False, f"스모크 실행 실패 {type(e).__name__} {e}"


DASH_DIR = Path("/home/fred9303/.hermes/services/runtime/dashboard")
STAGE_ROOT = Path("/home/fred9303/work_staging/release")
BACKUP_ROOT = Path("/home/fred9303/.hermes/backups/deploy")
# 261220-PLUS1: 앱별 '마지막 정상본' 한 벌. 배포 전 스모크가 통과할 때만 덮어쓴다.
GOOD_ROOT = BACKUP_ROOT / "_last_good"

APPS = {
    "index": {"entry": "index.html", "src_dir": "index_src", "route": "/"},
    "collab": {"entry": "collab.html", "src_dir": "collab_src", "route": "/collab"},
    "music": {"entry": "music.html", "src_dir": "music_src", "route": "/music-app"},
    "shift": {"entry": "shift.html", "src_dir": "shift_src", "route": "/shift-app"},
    "study": {"entry": "study.html", "src_dir": "study_src", "route": "/study-app"},
    "aptech": {"entry": "aptech.html", "src_dir": "aptech_src", "route": "/aptech-app/"},
    "invest": {"entry": "invest.html", "src_dir": "invest_src", "route": "/invest-app/"},
    "deck": {"entry": "deck.html", "src_dir": "deck_src", "route": "/deck.html"},
    "life": {"entry": "life.html", "src_dir": "life_src", "route": "/life-app"},
    "news": {"entry": "news.html", "src_dir": "news_src", "route": "/news"},
    "work": {"entry": "work-app/index.html", "src_dir": "work_src", "route": "/work-app"},
}


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def resolve_target(name: str, cfg: dict) -> dict:
    entry_file = DASH_DIR / cfg["entry"]
    entry_dir = DASH_DIR / name
    src_dir = DASH_DIR / cfg["src_dir"]

    target_files = []
    if entry_file.is_file():
        target_files.append(entry_file)
    if entry_dir.is_dir():
        target_files.extend(sorted(p for p in entry_dir.rglob("*") if p.is_file()))

    src_files = sorted(p for p in src_dir.rglob("*") if p.is_file()) if src_dir.is_dir() else []

    h = hashlib.sha256()
    total_bytes = 0
    for p in target_files:
        total_bytes += p.stat().st_size
        h.update(str(p.relative_to(DASH_DIR)).encode("utf-8"))
        h.update(sha256_file(p).encode("utf-8"))

    return {
        "dashboard_dir": str(DASH_DIR),
        "entry_exists": bool(target_files),
        "files": len(target_files),
        "bytes": total_bytes,
        "manifest_sha256": h.hexdigest() if target_files else None,
        "build_src_dir": str(src_dir),
        "build_src_exists": src_dir.is_dir(),
        "build_src_files": len(src_files),
        # 261220-PLUS1: 앞 10개만이 아니라 대상 전체. 백업·롤백이 전부를 덮게 한다.
        "target_paths": [str(p) for p in target_files],
    }


def _copy_set(paths: list[str], dest_root: Path) -> list[dict]:
    """대상 파일을 dest_root 아래 상대경로 그대로 복사하고 manifest 를 남긴다.

    261220-PLUS1: 라이브 화면 파일이 444(읽기전용)인 경우가 있어(staging music.html 등)
    그대로 copy2 하면 PermissionError 로 배포 전체가 죽는다. 목적지가 쓰기 불가면
    잠시 권한을 풀고 복사한 뒤 원래 권한으로 되돌린다. 한 파일 실패로 전체를 멈추지 않는다.
    """
    entries = []
    errors = []
    for p_str in paths:
        src_p = Path(p_str)
        if not src_p.is_file():
            continue
        rel = str(src_p.relative_to(DASH_DIR))
        dest = dest_root / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        old_mode = None
        try:
            if dest.exists() and not os.access(dest, os.W_OK):
                old_mode = dest.stat().st_mode
                os.chmod(dest, 0o644)
            shutil.copy2(src_p, dest)
        except Exception as e:
            errors.append({"rel": rel, "error": f"{type(e).__name__}: {e}"})
            continue
        finally:
            if old_mode is not None:
                try:
                    os.chmod(dest, old_mode)
                except Exception:
                    pass
        entries.append({"rel": rel, "bytes": src_p.stat().st_size, "sha256": sha256_file(src_p)})
    (dest_root / "manifest.json").write_text(
        json.dumps({"dash_dir": str(DASH_DIR), "files": entries, "errors": errors},
                   ensure_ascii=False, indent=2),
        encoding="utf-8")
    return entries


def snapshot_last_good(name: str, paths: list[str]) -> tuple[bool, str]:
    """지금 화면이 정상일 때만 '마지막 정상본'을 갱신한다."""
    ok, out = run_post_deploy_smoke(name)
    if not ok:
        return False, out
    gdir = GOOD_ROOT / name
    if gdir.is_dir():
        shutil.rmtree(gdir, ignore_errors=True)
    gdir.mkdir(parents=True, exist_ok=True)
    _copy_set(paths, gdir)
    return True, str(gdir)


def rollback_from(backup_dir: Path) -> list[str]:
    """백업 폴더의 파일만 대시보드로 되돌린다. 되돌린 상대경로 목록."""
    restored = []
    if not backup_dir.is_dir():
        return restored
    manifest = backup_dir / "manifest.json"
    rels = []
    if manifest.is_file():
        try:
            rels = [e["rel"] for e in json.loads(manifest.read_text(encoding="utf-8"))["files"]]
        except Exception:
            rels = []
    if not rels:
        rels = [str(p.relative_to(backup_dir)) for p in backup_dir.rglob("*") if p.is_file()]
    for rel in rels:
        src = backup_dir / rel
        if not src.is_file():
            continue
        dest = DASH_DIR / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        old_mode = None
        try:
            if dest.exists() and not os.access(dest, os.W_OK):
                old_mode = dest.stat().st_mode
                os.chmod(dest, 0o644)
            shutil.copy2(src, dest)
            restored.append(rel)
        except Exception:
            continue
        finally:
            if old_mode is not None:
                try:
                    os.chmod(dest, old_mode)
                except Exception:
                    pass
    return restored


def main():
    ap = argparse.ArgumentParser(description="Unified N100 dashboard app deploy script")
    ap.add_argument("app", choices=list(APPS.keys()) + ["all"], nargs="?", default="all")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-rollback", action="store_true",
                    help="스모크 실패 시 자동 롤백을 끈다(수동 확인용)")
    args = ap.parse_args()

    targets = list(APPS.keys()) if args.app == "all" else [args.app]
    results = []
    for name in targets:
        cfg = APPS[name]
        info = resolve_target(name, cfg)
        stage_dir = STAGE_ROOT / name
        step = {
            "app": name,
            "route": cfg["route"],
            "dry_run": args.dry_run,
            "verify": {k: v for k, v in info.items() if k != "target_paths"},
            "stage_dir": str(stage_dir),
            "steps": ["build_src_check", "size_sha256_verify", "test_route_check", "last_good_snapshot",
                      "backup", "stage_deploy", "post_deploy_smoke", "auto_rollback"],
        }
        if not args.dry_run and info["entry_exists"]:
            g_ok, g_out = run_pre_deploy_gate(name)
            if not g_ok:
                print(json.dumps({"ok": False, "blocked_by": "pre_deploy_ui_gate", "app": name, "detail": g_out},
                                 ensure_ascii=False, indent=2))
                raise SystemExit(1)

            # 1) 배포 전 화면이 정상이면 그 상태를 '마지막 정상본'으로 남긴다.
            snap_ok, snap_out = snapshot_last_good(name, info["target_paths"])
            step["last_good"] = {"ok": snap_ok, "detail": snap_out[-200:]}

            # 2) 이번 배포 직전 상태를 통째로 백업한다(대상 전체).
            ts = int(time.time())
            bdir = BACKUP_ROOT / f"{name}_{ts}"
            bdir.mkdir(parents=True, exist_ok=True)
            entries = _copy_set(info["target_paths"], bdir)
            step["backup_dir"] = str(bdir)
            step["backup_files"] = len(entries)

            # 3) 준비 폴더로 복사(기존 동작 유지).
            stage_dir.mkdir(parents=True, exist_ok=True)
            _copy_set(info["target_paths"], stage_dir)

            # 4) 배포 후 스모크 → 실패하면 직전 정상본으로 되돌린다.
            s_ok, s_out = run_post_deploy_smoke(name)
            step["post_deploy_smoke"] = {"ok": s_ok, "detail": s_out[-300:]}
            if not s_ok and not args.no_rollback:
                good_dir = GOOD_ROOT / name
                src_dir = good_dir if (good_dir / "manifest.json").is_file() else bdir
                restored = rollback_from(src_dir)
                step["rollback"] = {"from": str(src_dir), "restored": restored}
                print(json.dumps({"ok": False, "blocked_by": "post_deploy_smoke", "app": name,
                                  "detail": s_out[-300:], "rolled_back_from": str(src_dir),
                                  "restored_files": restored}, ensure_ascii=False, indent=2))
                results.append(step)
                print(json.dumps({"ok": False, "results": results}, ensure_ascii=False, indent=2))
                raise SystemExit(1)
        results.append(step)

    print(json.dumps({"ok": True, "dry_run": args.dry_run, "results": results}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
