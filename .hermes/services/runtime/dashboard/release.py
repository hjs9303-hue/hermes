#!/usr/bin/env python3
"""개발-시험-배포 3단계 릴리스 도구 (음악·교번 공용).

구조 강제:
  · 라이브(shift.html / music.html)는 **합본 교체로만** 바뀐다. release.py promote 만 쓴다.
  · 시험 페이지(/shift-app/test · /music-app/test)는 staging 합본을 서빙한다.
    staging 은 promote 전에 사람이 열어 보는 자리다.
  · 라이브는 promote 후 0444 로 잠근다 → 직접 쓰기가 OS 단계에서 막힌다.
  · 같은 모듈은 한 사람만(lock), 다른 모듈은 동시에(lock 은 모듈 단위).

명령:
  python3 release.py check   <app>                  # 합본 vs 라이브 지문·드리프트만 본다
  python3 release.py stage   <app> [--who X]        # 합본을 dist + staging 에 올린다(라이브 안 건드림)
  python3 release.py promote <app> [--who X] [--force]
  python3 release.py lock    <app> <mod,mod> --who X
  python3 release.py unlock  <app> <mod,mod> [--who X]
  python3 release.py locks   <app>
  python3 release.py status  <app>
"""
import datetime
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time

DASH = pathlib.Path(__file__).resolve().parent
STAGING = pathlib.Path("/home/fred9303/work_staging/release")
LOCKS = DASH / ".release_locks"

APPS = {
    "shift": {"src": DASH / "shift_src", "live": DASH / "shift.html",
              "dist": DASH / "shift_src" / "dist" / "shift.html",
              "staging": STAGING / "shift.html", "url": "/shift-app/test"},
    "music": {"src": DASH / "music_src", "live": DASH / "music.html",
              "dist": DASH / "music_src" / "dist" / "music.html",
              "staging": STAGING / "music.html", "url": "/music-app/test"},
}


QA_RECEIPT_DIR = pathlib.Path("/home/fred9303/.hermes/state/qa_receipts") if pathlib.Path("/home/fred9303/.hermes").is_dir() else pathlib.Path.home() / ".hermes" / "state" / "qa_receipts"
PRE_DEPLOY_GATE = pathlib.Path("/home/fred9303/.hermes/scripts/pre_deploy_ui_gate.py")
UI_CHECK_PY = pathlib.Path("/home/fred9303/.hermes/venvs/ui-check/bin/python")


def pre_deploy_gate(app):
    """배포 전 0원 테스트 페이지 UI 게이트 통과 확인·자동 실행 (261218-9932)."""
    if not PRE_DEPLOY_GATE.is_file():
        return True, "pre_deploy_ui_gate.py 없음(건너뜀)", None
    scripts_dir = str(PRE_DEPLOY_GATE.parent)
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    try:
        import pre_deploy_ui_gate as _pdug
        ok, why, rec = _pdug.verify_receipt(app)
        if ok:
            return True, why, rec
    except Exception:
        pass
    py_bin = str(UI_CHECK_PY) if UI_CHECK_PY.is_file() else sys.executable
    r = subprocess.run([py_bin, str(PRE_DEPLOY_GATE), "--app", app, "--target", "staging"],
                       capture_output=True, text=True, timeout=180)
    out = ((r.stdout or "") + "\n" + (r.stderr or "")).strip()
    if r.returncode != 0:
        return False, "배포 전 UI 게이트 차단: " + out[-400:], None
    return True, "배포 전 UI 게이트 자동 실행 통과", None


def _app_src_mtime(app):
    """앱 정본(모듈·템플릿)의 마지막 수정 시각."""
    src = cfg(app)["src"]
    latest = 0.0
    for p in src.rglob("*"):
        if p.suffix in (".js", ".html", ".json") and p.name != "manifest.json" and "dist" not in p.parts and "backups" not in p.parts:
            try:
                latest = max(latest, p.stat().st_mtime)
            except OSError:
                pass
    return latest


def qa_gate(app, max_age_h=24):
    """검수 합격 영수증 확인 (261217-104). (ok, 사유, 영수증)"""
    p = QA_RECEIPT_DIR / (app + ".json")
    try:
        rec = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return False, "검수 영수증이 없습니다 — python3 ~/.hermes/scripts/app_deep_qa.py %s --force 로 먼저 검수하세요" % app, None
    if rec.get("status") not in ("PASS_3DAY_CACHED", "PASS"):
        return False, "검수 영수증이 합격이 아닙니다 (%s)" % rec.get("status"), rec
    age = time.time() - float(rec.get("ts") or 0)
    if age > max_age_h * 3600:
        return False, "검수 영수증이 낡았습니다 (%d시간 전)" % int(age // 3600), rec
    if float(rec.get("ts") or 0) < _app_src_mtime(app):
        return False, "검수 뒤에 앱 정본이 바뀌었습니다 — 다시 검수하세요", rec
    return True, "검수 합격 영수증 있음 (%s)" % rec.get("ts_str"), rec


def md5_file(p):
    return hashlib.md5(pathlib.Path(p).read_bytes()).hexdigest()


def now():
    return datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def cfg(app):
    if app not in APPS:
        raise SystemExit("모르는 앱: %s (shift|music)" % app)
    return APPS[app]


def manifest(app):
    p = cfg(app)["src"] / "manifest.json"
    return json.loads(p.read_text(encoding="utf-8")), p


def run_build(app):
    """build.py 를 돌려 dist 합본을 새로 만든다. 라이브는 건드리지 않는다."""
    c = cfg(app)
    args = [sys.executable, "build.py"]
    if app == "shift":
        args.append("--dist")           # shift build 는 --dist 로 dist 만 쓴다
    r = subprocess.run(args, cwd=str(c["src"]), capture_output=True, text=True, timeout=180)
    out = (r.stdout or "").strip()
    try:
        rep = json.loads(out[out.index("{"):]) if "{" in out else {}
    except Exception:
        rep = {}
    if not c["dist"].is_file():
        raise SystemExit("합본이 만들어지지 않았습니다: %s\n%s\n%s"
                         % (c["dist"], out[-500:], (r.stderr or "")[-500:]))
    return rep, r.returncode


def module_md5s(app):
    man, _ = manifest(app)
    out = {}
    for m in man["modules"]:
        p = cfg(app)["src"] / m["file"]
        out[m["name"]] = md5_file(p) if p.is_file() else ""
    return out


def changed_modules(app):
    man, _ = manifest(app)
    base = man.get("module_md5") or {}
    cur = module_md5s(app)
    return [n for n, h in cur.items() if base.get(n) != h]


def lock_path(app, mod):
    return LOCKS / ("%s__%s.json" % (app, mod))


def read_lock(app, mod):
    p = lock_path(app, mod)
    if not p.is_file():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def conflicts(app, who):
    out = []
    for mod in changed_modules(app):
        lk = read_lock(app, mod)
        if lk and lk.get("who") != who:
            out.append((mod, lk.get("who"), lk.get("at")))
    return out


def cmd_check(app):
    rep, rc = run_build(app)
    c = cfg(app)
    man, _ = manifest(app)
    live_md5 = md5_file(c["live"]) if c["live"].is_file() else ""
    dist_md5 = md5_file(c["dist"])
    base = man.get("source_md5", "")
    print(json.dumps({
        "app": app,
        "build_rc": rc,
        "dist_md5": dist_md5,
        "live_md5": live_md5,
        "baseline_md5": base,
        "bundle_equals_live": dist_md5 == live_md5,
        "live_drifted_from_baseline": bool(base) and live_md5 != base,
        "changed_modules": changed_modules(app),
        "syntax": rep.get("syntax_ok", rep.get("identical_to_live")),
    }, ensure_ascii=False, indent=1))
    return 0


def cmd_stage(app, who):
    conf = conflicts(app, who)
    if conf:
        print(json.dumps({"staged": False, "why": "다른 사람이 잡은 모듈이 있습니다",
                          "conflicts": conf}, ensure_ascii=False, indent=1))
        return 5
    rep, rc = run_build(app)
    if rc not in (0,) and not cfg(app)["dist"].is_file():
        print(json.dumps({"staged": False, "why": "build 실패 rc=%s" % rc}, ensure_ascii=False))
        return 4
    c = cfg(app)
    c["staging"].parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(c["dist"], c["staging"])
    info = {"app": app, "staged": True, "staging": str(c["staging"]),
            "staging_md5": md5_file(c["staging"]), "bytes": c["staging"].stat().st_size,
            "test_url": "http://127.0.0.1:8082" + c["url"],
            "who": who, "at": now(),
            "changed_modules": changed_modules(app)}
    print(json.dumps(info, ensure_ascii=False, indent=1))
    return 0


def cmd_promote(app, who, force):
    c = cfg(app)
    if not c["staging"].is_file():
        print(json.dumps({"promoted": False, "why": "시험 합본이 없습니다. 먼저 stage 하세요"},
                         ensure_ascii=False))
        return 2
    conf = conflicts(app, who)
    if conf and not force:
        print(json.dumps({"promoted": False, "why": "다른 사람이 잡은 모듈이 있습니다",
                          "conflicts": conf}, ensure_ascii=False, indent=1))
        return 5
    qok, qwhy, qrec = qa_gate(app)
    if not qok and not force:
        print(json.dumps({"promoted": False, "why": qwhy, "qa_receipt": qrec}, ensure_ascii=False, indent=1))
        return 6
    pgok, pgwhy, pgrec = pre_deploy_gate(app)
    if not pgok:
        print(json.dumps({"promoted": False, "why": pgwhy, "pre_deploy_gate": pgrec}, ensure_ascii=False, indent=1))
        return 7
    rep, rc = run_build(app)          # 지금 모듈로 다시 조립
    fresh = md5_file(c["dist"])
    staged = md5_file(c["staging"])
    if fresh != staged and not force:
        print(json.dumps({"promoted": False,
                          "why": "시험 합본이 지금 모듈과 다릅니다(확인한 것과 다른 것을 올릴 뻔함). 다시 stage 하세요",
                          "staged_md5": staged, "fresh_md5": fresh}, ensure_ascii=False, indent=1))
        return 3
    man, mpath = manifest(app)
    live_md5 = md5_file(c["live"]) if c["live"].is_file() else ""
    base = man.get("source_md5", "")
    if base and live_md5 != base and not force:
        print(json.dumps({"promoted": False,
                          "why": "라이브가 기준과 다릅니다(직접 수정됨). 정본에 합친 뒤 resplit/force",
                          "live_md5": live_md5, "baseline_md5": base}, ensure_ascii=False, indent=1))
        return 3

    bak_dir = pathlib.Path.home() / ".hermes" / "backups" / "dashboard" / datetime.date.today().isoformat()
    bak_dir.mkdir(parents=True, exist_ok=True)
    bak = bak_dir / ("%s.bak_promote_%s" % (
        c["live"].name, datetime.datetime.now().strftime("%Y%m%d_%H%M%S_%f")))
    if c["live"].is_file():
        shutil.copy2(c["live"], bak)
        try:
            os.chmod(bak, 0o644)   # 0444 라이브를 그대로 복사하면 백업도 읽기전용이 된다
        except OSError:
            pass

    # 잠금 풀고 → 합본 교체 → 다시 잠금(0444). 직접 쓰기는 이 잠금에 막힌다.
    try:
        os.chmod(c["live"], 0o644)
    except OSError:
        pass
    shutil.copy2(c["dist"], c["live"])
    try:
        os.chmod(c["live"], 0o444)
    except OSError:
        pass

    new_md5 = md5_file(c["live"])
    man["source_md5"] = new_md5
    man["module_md5"] = module_md5s(app)
    man["promoted_at"] = datetime.datetime.now().isoformat(timespec="seconds")
    man["promoted_by"] = who
    mpath.write_text(json.dumps(man, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    out_obj = {"app": app, "promoted": True, "qa_receipt": qwhy, "live_md5": new_md5,
               "backup": str(bak), "bytes": c["live"].stat().st_size,
               "mode": oct(c["live"].stat().st_mode & 0o777),
               "who": who, "at": now()}
    if app == "music":
        out_obj["pages_dev_sync"] = sync_pages_dev(c["live"])
    print(json.dumps(out_obj, ensure_ascii=False, indent=1))
    return 0


def sync_pages_dev(live_path):
    """음악앱 승격 직후 외부 pages.dev 배포본이 새 자산 해시와 자동 동기화됐는지 확인한다."""
    import urllib.request
    base_url = "https://musewave-music.pages.dev"
    try:
        html_txt = pathlib.Path(live_path).read_text(encoding="utf-8")
        assets = sorted(set(re.findall(r"mw-(?:app|style-[a-z]+)-[a-f0-9]+\.(?:js|css)", html_txt)))
        req = urllib.request.Request(base_url + "/", headers={"Cache-Control": "no-cache", "User-Agent": "MuseWave-Release/1.0"})
        with urllib.request.urlopen(req, timeout=10) as resp:
            status = getattr(resp, "status", 200)
            remote_html = resp.read().decode("utf-8", errors="replace")
        missing = [a for a in assets if a not in remote_html]
        asset_statuses = {}
        for a in assets:
            areq = urllib.request.Request(f"{base_url}/music-app/{a}", headers={"User-Agent": "MuseWave-Release/1.0"})
            with urllib.request.urlopen(areq, timeout=10) as aresp:
                asset_statuses[a] = getattr(aresp, "status", 200)
        ok = (status == 200) and not missing and all(v == 200 for v in asset_statuses.values())
        return {"ok": ok, "url": base_url + "/", "http": status, "assets": asset_statuses, "missing": missing}
    except Exception as exc:
        return {"ok": False, "url": base_url + "/", "error": str(exc)[:200]}


def cmd_lock(app, mods, who):
    LOCKS.mkdir(parents=True, exist_ok=True)
    got, refused = [], []
    for mod in mods:
        lk = read_lock(app, mod)
        if lk and lk.get("who") != who:
            refused.append({"module": mod, "held_by": lk.get("who"), "at": lk.get("at")})
            continue
        lock_path(app, mod).write_text(json.dumps(
            {"app": app, "module": mod, "who": who, "at": now()}, ensure_ascii=False), encoding="utf-8")
        got.append(mod)
    print(json.dumps({"locked": got, "refused": refused}, ensure_ascii=False, indent=1))
    return 0 if not refused else 5


def cmd_unlock(app, mods, who):
    freed, kept = [], []
    for mod in mods:
        lk = read_lock(app, mod)
        if not lk:
            continue
        if who and lk.get("who") != who:
            kept.append({"module": mod, "held_by": lk.get("who")})
            continue
        lock_path(app, mod).unlink(missing_ok=True)
        freed.append(mod)
    print(json.dumps({"unlocked": freed, "kept": kept}, ensure_ascii=False, indent=1))
    return 0


def cmd_locks(app):
    out = {}
    if LOCKS.is_dir():
        for p in sorted(LOCKS.glob(app + "__*.json")):
            try:
                d = json.loads(p.read_text(encoding="utf-8"))
            except Exception:
                continue
            out[d.get("module", p.stem)] = {"who": d.get("who"), "at": d.get("at")}
    print(json.dumps({"app": app, "locks": out}, ensure_ascii=False, indent=1))
    return 0


def cmd_status(app):
    man, _ = manifest(app)
    c = cfg(app)
    live_md5 = md5_file(c["live"]) if c["live"].is_file() else ""
    print(json.dumps({
        "app": app,
        "live": str(c["live"]),
        "live_mode": oct(c["live"].stat().st_mode & 0o777) if c["live"].is_file() else None,
        "live_md5": live_md5,
        "baseline_md5": man.get("source_md5"),
        "drifted": bool(man.get("source_md5")) and live_md5 != man.get("source_md5"),
        "staging_exists": c["staging"].is_file(),
        "changed_modules": changed_modules(app),
        "promoted_at": man.get("promoted_at"),
        "promoted_by": man.get("promoted_by"),
        "test_url": "http://127.0.0.1:8082" + c["url"],
    }, ensure_ascii=False, indent=1))
    return 0


def cmd_baseline(app):
    """지금 모듈 상태를 기준선으로 삼는다(라이브는 안 건드림). 이후 changed_modules 가 실제 수정만 보여준다."""
    man, mpath = manifest(app)
    man["module_md5"] = module_md5s(app)
    man["baseline_at"] = datetime.datetime.now().isoformat(timespec="seconds")
    mpath.write_text(json.dumps(man, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    print(json.dumps({"app": app, "baseline_set": True, "modules": len(man["module_md5"])},
                     ensure_ascii=False, indent=1))
    return 0


def main():
    a = sys.argv[1:]
    if not a:
        print(__doc__)
        return 1
    cmd = a[0]
    app = a[1] if len(a) > 1 else ""
    who = "unknown"
    if "--who" in a:
        who = a[a.index("--who") + 1]
    force = "--force" in a
    rest = [x for i, x in enumerate(a[2:], start=2) if not x.startswith("--")
            and (i == 0 or a[i - 1] != "--who")]
    if cmd == "check":
        return cmd_check(app)
    if cmd == "stage":
        return cmd_stage(app, who)
    if cmd == "promote":
        return cmd_promote(app, who, force)
    if cmd == "lock":
        return cmd_lock(app, [m for m in (rest[0] if rest else "").split(",") if m], who)
    if cmd == "unlock":
        return cmd_unlock(app, [m for m in (rest[0] if rest else "").split(",") if m], who)
    if cmd == "locks":
        return cmd_locks(app)
    if cmd == "baseline":
        return cmd_baseline(app)
    if cmd == "status":
        return cmd_status(app)
    print("모르는 명령: %s" % cmd)
    return 1


if __name__ == "__main__":
    sys.exit(main())
