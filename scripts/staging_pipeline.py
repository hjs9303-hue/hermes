#!/usr/bin/env python3
"""staging_pipeline — 11앱 스테이징 빌드 + 배포전 게이트 순차 실행 (무토큰, 2026-12-21 muse_4).

원칙(성공 위장 금지):
- src 조립본(PARTS/assemble) 또는 build --check 통과한 dist/라이브 진입파일만 스테이징으로 쓴다.
- --check 실패(src != live)면 그 앱은 스테이징을 갱신하지 않고 BLOCK 으로 보고한다.
- 게이트는 pre_deploy_ui_gate --target staging 만 쓴다(라이브 폴백 PASS 금지).
- flock 으로 동시 실행을 막고, load1>12 면 게이트를 건너뛰어 BLOCK 이 아닌 SKIPPED 로 보고한다.
사용: staging_pipeline.py [--apps a,b] [--no-gate] [--dry-run] [--force]
"""
import argparse, fcntl, hashlib, json, os, shutil, subprocess, sys, time
from pathlib import Path

DASH = Path.home() / ".hermes/services/runtime/dashboard"
STAGE = Path.home() / "work_staging/release"
STATE = Path.home() / ".hermes/state/staging_pipeline.json"
GATE = Path.home() / ".hermes/scripts/pre_deploy_ui_gate.py"
UI_PY = Path.home() / ".hermes/venvs/ui-check/bin/python"
APPS = {  # entry: 라이브 진입파일, dist: 있으면 우선
 "index": ("index.html", None), "collab": ("collab.html", None),
 "music": ("music.html", "music_src/dist/music.html"),
 "shift": ("shift.html", "shift_src/dist/shift.html"),
 "study": ("study.html", None), "aptech": ("aptech.html", None),
 "invest": ("invest.html", None), "deck": ("deck.html", None),
 "life": ("life.html", "life_src/dist/life.html"),
 "news": ("news.html", None), "work": ("work-app/index.html", None),
}

def sha(b): return hashlib.sha256(b).hexdigest()

def parts_bytes(src):
    """build.py 의 PARTS 목록을 읽어 조각을 이어 붙인다. 없으면 None."""
    bp = src / "build.py"
    if not bp.is_file(): return None
    ns = {}
    try:
        code = bp.read_text(encoding="utf-8", errors="ignore")
        for line in code.splitlines():
            if line.startswith("PARTS"):
                exec(line if line.rstrip().endswith("]") else "", {}, ns)
                break
        if "PARTS" not in ns:  # 여러 줄 PARTS
            i = code.index("PARTS"); j = code.index("]", i)
            exec(code[i:j+1], {}, ns)
    except Exception:
        return None
    out = []
    for p in ns.get("PARTS", []):
        fp = src / p
        if fp.is_dir():
            names = sorted(n for n in os.listdir(fp)
                           if not n.startswith(".") and ".bak" not in n
                           and not n.endswith(("~", ".orig"))
                           and (fp / n).is_file())
            if not names: return None
            out += [(fp / n).read_bytes() for n in names]
        elif fp.is_file():
            out.append(fp.read_bytes())
        else:
            return None
    return b"".join(out) if out else None

def assemble_bytes(app):
    if app in ("news",): return None  # news assemble()는 news-feed.js라 HTML 스테이징이 아님
    bp = DASH / f"{app}_src/build.py"
    if not bp.is_file() or "def assemble" not in bp.read_text(encoding="utf-8", errors="ignore"):
        return None
    snippet = ("import importlib.util,sys; s=importlib.util.spec_from_file_location('b',sys.argv[1]);"
               "m=importlib.util.module_from_spec(s); s.loader.exec_module(m); d=m.assemble();"
               "d=d[-1] if isinstance(d,tuple) else d;"
               "sys.stdout.buffer.write(d if isinstance(d,bytes) else b'')")
    try:
        r = subprocess.run([sys.executable, "-c", snippet, str(bp)], capture_output=True, timeout=60)
        return r.stdout if r.returncode == 0 and len(r.stdout) > 500 else None
    except Exception:
        return None

def _load_src_build(app):
    """앱의 *_src/build.py 를 모듈로 읽는다(main 은 __main__ 가드 밖에서 안 돈다)."""
    import importlib.util
    bp = DASH / f"{app}_src/build.py"
    if not bp.is_file():
        return None
    try:
        s = importlib.util.spec_from_file_location(f"_stage_{app}_build", str(bp))
        m = importlib.util.module_from_spec(s)
        s.loader.exec_module(m)
        return m
    except Exception:
        return None


def special_bytes(app):
    """build.py 가 assemble()/PARTS 로 안 잡히는 앱의 src 조립본(2026-12-23 keyring_4).
    invest: template.html 의 /*@@INV_MODULES@@*/ 자리에 ORDER 모듈을 끼운다.
    news:   껍데기 정본 news_src/news.html (토큰 태그 강제는 shell_data 가 한다)."""
    if app == "invest":
        m = _load_src_build("invest")
        if not m or not hasattr(m, "ORDER") or not hasattr(m, "MARK"):
            return None
        src = DASH / "invest_src"
        mods, tpl = src / "modules", src / "template.html"
        if not tpl.is_file():
            return None
        parts = []
        for name in m.ORDER:
            fp = mods / name
            if not fp.is_file():
                return None
            parts.append(f"/* ===== {name} ===== */")
            parts.append(fp.read_text(encoding="utf-8").rstrip())
        body = "\n\n".join(parts)
        t = tpl.read_text(encoding="utf-8")
        if m.MARK not in t:
            return None
        if hasattr(m, "order_guard_hits") and m.order_guard_hits(body + "\n" + t):
            return None
        return t.replace(m.MARK, body).encode("utf-8")
    if app == "news":
        m = _load_src_build("news")
        if not m or not hasattr(m, "shell_data"):
            return None
        try:
            return m.shell_data("news.html")
        except SystemExit:
            return None
    return None


def build_check(app):
    bp = DASH / f"{app}_src/build.py"
    if not bp.is_file(): return None, "build.py 없음"
    if app == "deck": return None, "deck --check 는 라이브를 써서 건너뜀(PARTS 대조로 대체)"
    try:
        r = subprocess.run([sys.executable, str(bp), "--check"], capture_output=True,
                           text=True, timeout=60, cwd=str(bp.parent))
        return r.returncode, (r.stdout + r.stderr).strip()[-200:]
    except Exception as e:
        return 9, str(e)[:200]

def stage_one(app, dry):
    entry, dist = APPS[app]
    live = DASH / entry
    src = DASH / f"{app}_src"
    rec = {"app": app, "ts": time.strftime("%F %T")}
    data, source = None, ""
    # 2026-12-21 업무앱: build.py 가 인라인 변환(_inline)을 하면 parts 원본은
    # 라이브와 달라 게이트가 실제 화면을 못 본다(pwa </script> 버그를 놓침).
    # 그런 앱은 assemble() 최종본을 우선한다(deck처럼 assemble이 라이브를
    # 쓰는 앱은 _inline 표식이 없어 기존 parts 경로 유지).
    _bp = src / "build.py"
    _inline_build = _bp.is_file() and "_inline" in _bp.read_text(encoding="utf-8", errors="ignore")
    pb = (assemble_bytes(app) or parts_bytes(src)) if _inline_build else (parts_bytes(src) or assemble_bytes(app))
    if not pb:
        pb = special_bytes(app)  # 2026-12-23 keyring_4: invest/news src 조립본
    if pb:
        data, source = pb, "src_assemble"
    else:
        rc, msg = build_check(app)
        rec["build_check_rc"], rec["build_check"] = rc, msg
        if rc not in (0, None):
            rec.update(ok=False, block="build --check 실패(src!=live) — 스테이징 미갱신")
            return rec
        cand = (DASH / dist) if dist and (DASH / dist).is_file() else live
        if not cand.is_file():
            rec.update(ok=False, block=f"진입파일 없음 {cand}")
            return rec
        data, source = cand.read_bytes(), f"copy:{cand.relative_to(DASH)}"
    rec["source"] = source
    rec["bytes"] = len(data); rec["sha256"] = sha(data)
    rec["live_match"] = live.is_file() and sha(live.read_bytes()) == rec["sha256"]
    if pb and not rec["live_match"]:
        rec["note"] = "조립본이 라이브와 다름(미배포 변경) — 스테이징 검수가 배포 전 검수 역할"
    dest = STAGE / f"{app}.html"
    if not dry:
        STAGE.mkdir(parents=True, exist_ok=True)
        if dest.is_file() and sha(dest.read_bytes()) != rec["sha256"]:
            arch = STAGE / "_archive_muse4"; arch.mkdir(exist_ok=True)
            shutil.copy2(dest, arch / f"{app}.html.{time.strftime('%Y%m%d_%H%M%S')}")
        tmp = dest.with_suffix(".html.tmp")
        tmp.write_bytes(data); os.replace(tmp, dest)
    rec["staging"] = str(dest); rec["ok"] = True
    return rec


def notify_team(out):
    """261221-STAGE1: 게이트가 BLOCK/ERROR 이거나, 전 앱이 SKIPPED_LOAD 라
    실제 검수가 한 번도 안 돈 경우 #총괄에 알린다(성공 위장 금지)."""
    try:
        rs = out.get("results") or []
        if not rs:
            return ""
        blocks = [r for r in rs if r.get("gate") in ("BLOCK", "ERROR")]
        skipped = [r for r in rs
                   if str(r.get("gate", "")).upper().startswith("SKIPPED")]
        if blocks:
            head = ("[스테이징게이트] BLOCK %d/%d — %s (load1 %s)"
                    % (len(blocks), len(rs), ", ".join(r.get("app", "?") for r in blocks), out.get("load1")))
        elif len(skipped) == len(rs):
            head = ("[스테이징게이트] %d앱 전부 SKIPPED_LOAD — 게이트가 실제로 돌지 않음"
                    " (load1 %s, 부하 상한 초과로 건너뜀)" % (len(rs), out.get("load1")))
        else:
            return ""
        tb = Path.home() / ".hermes/scripts/team_bus.py"
        if not tb.is_file():
            return head + " | team_bus 없음(공지 미발송)"
        subprocess.run([sys.executable, str(tb), "send", "#총괄", head,
                        "--from", "staging_pipeline", "--kind", "info",
                        "--ticket", "261221-STAGE1"],
                       capture_output=True, text=True, timeout=30)
        return head
    except Exception as e:
        return "notify_error:%s" % type(e).__name__


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apps", default=",".join(APPS))
    ap.add_argument("--no-gate", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="load 높아도 게이트 실행")
    a = ap.parse_args()
    lock = open("/tmp/staging_pipeline.flock", "w")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print(json.dumps({"ok": False, "skipped": "이미 실행 중(flock)"}, ensure_ascii=False)); return 2
    apps = [x.strip() for x in a.apps.split(",") if x.strip() in APPS]
    results = [stage_one(x, a.dry_run) for x in apps]
    try:
        import load_gate as _lg_stp
        load1 = float(_lg_stp.check(persist=False).get("load1") or 0.0)  # 261227 load_gate 정본
    except Exception:
        load1 = 0.0
    for rec in results:
        if a.no_gate or a.dry_run or not rec.get("ok"):
            rec["gate"] = "skipped(no-gate/dry/block)"; continue
        if load1 > 12 and not a.force:
            rec["gate"] = f"SKIPPED load1={load1:.1f}>12"; continue
        py = str(UI_PY) if UI_PY.is_file() else sys.executable
        try:
            r = subprocess.run([py, str(GATE), "--app", rec["app"], "--target", "staging"],
                               capture_output=True, text=True, timeout=240)
            rec["gate_rc"] = r.returncode
            rec["gate"] = "PASS" if r.returncode == 0 else ("SKIPPED_LOAD" if r.returncode == 4 else "BLOCK")
            rec["gate_tail"] = (r.stdout + r.stderr).strip()[-300:]
        except Exception as e:
            rec["gate"] = "ERROR"; rec["gate_tail"] = str(e)[:200]
    out = {"ts": time.strftime("%F %T"), "load1": round(load1, 2),
           "ok": all(r.get("ok") and r.get("gate") in ("PASS",) or a.no_gate or a.dry_run
                     for r in results),
           "results": results}
    if not a.dry_run:
        STATE.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        out["notify"] = notify_team(out)
    print(json.dumps(out, ensure_ascii=False))
    return 0 if out["ok"] else 1

if __name__ == "__main__":
    sys.exit(main())
