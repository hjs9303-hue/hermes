#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""app_build_guard.py — 5대 앱 빌드·배포 가드 + 정상본 1초 자동 롤백 (0토큰, LLM 0회)

티켓 261220-V3B. 만든 사람: keyring_4.

하는 일
  1) 빌드 전 라이브 파일을 정상본(<app>.last_good)으로 보존한다(삭제 0건).
  2) *_src/build.py 를 실행해 조립 결과를 라이브에 쓴다(--write 일 때만).
  3) 390x844 모바일 스모크(mobile_smoke_5apps.py)로 그 앱을 확인한다.
  4) 실패하면 정상본을 os.replace() 로 라이브에 되돌린다(측정해 초 단위로 보고).
     되돌린 뒤 다시 스모크해 회복 여부를 확인하고, 깨진 라이브는 백업 폴더에 보존한다.

쓰는 법
  python3 ~/.hermes/scripts/app_build_guard.py --app study            # 검사만(라이브 무수정)
  python3 ~/.hermes/scripts/app_build_guard.py --app study --write    # 실제 빌드+가드
  python3 ~/.hermes/scripts/app_build_guard.py --rehearse             # 임시폴더 롤백 리허설
  python3 ~/.hermes/scripts/app_build_guard.py --all --json /tmp/g.json
종료 코드: 0 정상, 1 실패(롤백했거나 검사 실패).
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

DASH = Path.home() / ".hermes" / "services" / "runtime" / "dashboard"
SCRIPTS = Path.home() / ".hermes" / "scripts"
STATE = Path.home() / ".hermes" / "state" / "app_last_good"
BAK = Path.home() / ".hermes" / "backups" / "dashboard"
VENV_PY = Path.home() / ".hermes" / "venvs" / "ui-check" / "bin" / "python"
SMOKE = SCRIPTS / "mobile_smoke_5apps.py"

# 키: (라이브 파일, 빌드 스크립트, 스모크 앱 키)
APPS = {
    "study": ("study.html", "study_src/build.py", "study"),
    "shift": ("shift.html", "shift_src/build.py", "shift"),
    "music": ("music.html", "music_src/build.py", "music"),
    "invest": ("invest.html", "invest_src/build.py", "invest"),
    "collab": ("collab.html", "collab_src/build.py", "collab"),
}


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _stamp():
    return datetime.now().strftime("%Y%m%d_%H%M%S")


def snapshot(app: str, live: Path) -> Path:
    """빌드 전 정상본 보존. 실패해도 원본은 건드리지 않는다."""
    STATE.mkdir(parents=True, exist_ok=True)
    dst = STATE / f"{app}.last_good"
    tmp = STATE / f".{app}.tmp"
    shutil.copy2(live, tmp)
    os.replace(tmp, dst)
    return dst


def smoke(app_key: str, json_path: Path) -> dict:
    """390x844 모바일 스모크 1회 (해당 앱만)."""
    cmd = [str(VENV_PY), str(SMOKE), "--only", app_key, "--json", str(json_path), "--quiet"]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=180)
    try:
        data = json.loads(Path(json_path).read_text(encoding="utf-8"))
        app = (data.get("apps") or [{}])[0]
        app["rc"] = r.returncode
        return app
    except Exception as e:
        return {"ok": False, "rc": r.returncode, "fatal": f"smoke 결과 없음: {e}",
                "stderr": (r.stderr or "")[:300]}


def build(app: str, write: bool) -> dict:
    live_name, build_rel, app_key = APPS[app]
    live = DASH / live_name
    build_py = DASH / build_rel
    out = {"app": app, "live": str(live), "build": str(build_py), "when": _now()}
    if not live.exists():
        return {**out, "ok": False, "fatal": "라이브 파일 없음"}
    if not build_py.exists():
        return {**out, "ok": False, "fatal": "build.py 없음"}

    last_good = snapshot(app, live)
    out["last_good"] = str(last_good)
    out["last_good_bytes"] = last_good.stat().st_size

    # 1) 조립 검사
    chk = subprocess.run([sys.executable, str(build_py), "--check"],
                         capture_output=True, text=True, timeout=180)
    out["check_rc"] = chk.returncode
    out["check_out"] = (chk.stdout or chk.stderr or "").strip()[:300]

    if write:
        # 444 잠금 파일은 쓰기 전에 u+w (교번앱 shift.html 관례)
        mode = live.stat().st_mode
        writable = os.access(live, os.W_OK)
        if not writable:
            os.chmod(live, mode | 0o200)
        try:
            wr = subprocess.run([sys.executable, str(build_py), "--write"],
                                capture_output=True, text=True, timeout=300)
            out["write_rc"] = wr.returncode
            out["write_out"] = (wr.stdout or wr.stderr or "").strip()[:300]
        finally:
            if not writable:
                os.chmod(live, mode)
        if out.get("write_rc") != 0:
            out.update({"ok": False, "rolled_back": True})
            out["rollback"] = rollback(app, live, last_good, "빌드 --write 실패")
            return out

    # 2) 모바일 스모크
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as tf:
        jp = Path(tf.name)
    s = smoke(app_key, jp)
    out["smoke"] = {k: s.get(k) for k in
                    ("ok", "status", "error_count", "failed_request_count",
                     "overflow_px", "body_text_chars", "fatal")}
    if s.get("ok"):
        out["ok"] = True
        return out

    # 3) 실패 → 1초 롤백
    reason = (f"스모크 실패(status={s.get('status')}, 오류={s.get('error_count')}, "
              f"가로넘침={s.get('overflow_px')}, {s.get('fatal') or ''})").strip()
    out["rolled_back"] = True
    out["rollback"] = rollback(app, live, last_good, reason)
    # 4) 회복 확인
    s2 = smoke(app_key, jp)
    out["smoke_after_rollback"] = {k: s2.get(k) for k in
                                   ("ok", "status", "error_count", "overflow_px")}
    out["ok"] = bool(s2.get("ok"))
    return out


def notify_core(app: str, msg: str) -> bool:
    """#코어 에 info 한 줄(0원, 아무도 깨우지 않음). 실패해도 롤백은 계속한다."""
    try:
        r = subprocess.run([sys.executable, str(SCRIPTS / "team_bus.py"), "send", "#코어",
                            f"[앱빌드가드] {app}: {msg}", "--from", "keyring_4",
                            "--kind", "info"],
                           capture_output=True, text=True, timeout=30)
        return r.returncode == 0
    except Exception:
        return False


def rollback(app: str, live: Path, last_good: Path, reason: str) -> dict:
    """깨진 라이브는 백업에 보존하고 정상본을 os.replace 로 되돌린다. 소요 초를 잰다."""
    bak_dir = BAK / datetime.now().strftime("%Y%m%d")
    bak_dir.mkdir(parents=True, exist_ok=True)
    broken = bak_dir / f"{live.name}.bak_guard_{_stamp()}"
    try:
        shutil.copy2(live, broken)
    except Exception as e:
        broken = Path(f"(보존 실패: {e})")
    t0 = time.perf_counter()
    mode = live.stat().st_mode
    writable = os.access(live, os.W_OK)
    if not writable:
        os.chmod(live, mode | 0o200)
    try:
        os.replace(last_good, live)  # 원자적 교체
    finally:
        if not writable:
            try:
                os.chmod(live, mode)
            except Exception:
                pass
    took = time.perf_counter() - t0
    notify_core(app, f"빌드 실패로 정상본 복원 {round(took, 3)}초 · {reason[:120]}")
    return {"reason": reason, "broken_copy": str(broken),
            "seconds": round(took, 3), "restored_from": str(last_good),
            "restored_bytes": live.stat().st_size}


def rehearse() -> dict:
    """임시폴더에서 롤백 경로를 그대로 리허설한다(라이브 무수정·삭제 0건)."""
    with tempfile.TemporaryDirectory(prefix="guard_rehearsal_") as td:
        t = Path(td)
        live = t / "app.html"
        good = t / "app.last_good"
        live.write_bytes(b"BROKEN" * 100)
        good.write_bytes(b"GOOD" * 100)
        t0 = time.perf_counter()
        os.replace(good, live)
        took = time.perf_counter() - t0
        return {"ok": live.read_bytes() == b"GOOD" * 100 and not good.exists(),
                "seconds": round(took, 3), "live_bytes": live.stat().st_size,
                "note": "임시폴더 격리 · 라이브 파일 무수정"}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", default="")
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--write", action="store_true")
    ap.add_argument("--rehearse", action="store_true")
    ap.add_argument("--json", default="")
    args = ap.parse_args()

    if args.rehearse:
        r = rehearse()
        print(json.dumps({"rehearsal": r}, ensure_ascii=False))
        return 0 if r["ok"] else 1

    apps = list(APPS) if args.all else ([args.app] if args.app in APPS else [])
    if not apps:
        print("--app <study|shift|music|invest|collab> 또는 --all / --rehearse")
        return 2

    results = [build(a, args.write) for a in apps]
    summary = {"when": _now(), "write": args.write, "apps": results,
               "ok": all(r.get("ok") for r in results)}
    for r in results:
        flag = "OK  " if r.get("ok") else "FAIL"
        extra = ""
        if r.get("rolled_back"):
            rb = r.get("rollback") or {}
            extra = f" → 롤백 {rb.get('seconds')}초"
        print(f"[{flag}] {r['app']:<7} check_rc={r.get('check_rc')} "
              f"smoke={ (r.get('smoke') or {}).get('ok') }{extra}")
        if r.get("fatal"):
            print(f"        · {r['fatal']}")
    if args.json:
        Path(args.json).write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
    return 0 if summary["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
