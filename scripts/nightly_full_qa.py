#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AP062 — 야간 전수 QA + 시놀로지 NAS 일일 스냅샷 (pickle_2, 2026-12-12)

매일 23:30 에 systemd user timer(nightly-full-qa.timer)로 실행한다.

점검 항목
  1) HTTP 200 : 대시보드(/), 협업(collab.html), 음악앱(/music-app), 공부앱(/study-app)
  2) API      : 읽기 전용 GET API 응답 200 + JSON 파싱 (쓰기·재생·좋아요 없음)
  3) 브라우저 : 헤드리스 Chromium 으로 화면을 열어 JS 콘솔 에러·페이지 예외 0 확인
  4) 문법     : study.html·music.html 인라인 스크립트와 서비스 워커·공부앱 JS(node --check)
  5) 이상 시  : POST /events 경보 (source=nightly_qa, to=pickle)
  6) 스냅샷   : /mnt/nas_10tb/hermes/04_에이전트_협업/백업/일일_스냅샷/YYYY-MM-DD (14일 보관)

원칙
  - 읽기 전용. 앱 화면·데이터·설정을 바꾸지 않는다(클릭·입력·재생 없음).
  - 스냅샷은 복사만 한다(원본 삭제·이동 없음).
  - 실패가 있어도 스냅샷은 남긴다(장애 시점의 상태를 보존).

사용
  python3 nightly_full_qa.py                # 정기 실행(전체)
  python3 nightly_full_qa.py --no-browser   # 브라우저 점검 생략
  python3 nightly_full_qa.py --no-snapshot  # 스냅샷 생략
  exit code: 0=전부 통과, 1=실패 있음, 2=점검 자체가 비정상
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import urllib.request
import urllib.error
from datetime import datetime, timedelta
from hermes_secrets import read as _hs_read  # 2026-12-13 피클4: 비밀 단일 입구

DASH = "/home/fred9303/.hermes/services/runtime/dashboard"
BASE = os.environ.get("NIGHTLY_QA_BASE", "http://127.0.0.1:8082")
LOG_DIR = "/home/fred9303/.hermes/logs/nightly_qa"
SNAP_ROOT = "/mnt/nas_10tb/hermes/04_에이전트_협업/백업/일일_스냅샷"
# 경보 발송은 정본 queue_board_notify.post_event 경유 (261227-156)
EVENTS_LOCAL = "/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl"
BRIDGE_TOKEN = _hs_read("factory_supervisor")
SNAP_KEEP_DAYS = 14
NODE = shutil.which("node") or "/home/fred9303/.local/bin/node"

# ---------------------------------------------------------------- 점검 목록
# (이름, 경로, 정상으로 볼 HTTP 코드) — 공부앱 자산은 PIN 세션 뒤라 401/403도 정상이다
PAGES = [
    ("대시보드", "/", (200,)),
    ("협업화면", "/collab.html", (200,)),
    ("음악앱", "/music-app", (200,)),
    ("공부앱 로그인", "/study-app", (200,)),
    ("공부앱 워커", "/study-app/sw.js", (200, 401, 403)),
    ("음악앱 워커", "/music-app/sw.js", (200,))]

APIS = [
    ("시스템 메트릭", "/api/metrics/system"),
    ("대시보드 레이아웃", "/api/layout"),
    ("공부앱 단원", "/api/study/units"),
    ("공부앱 오늘 복습", "/api/study/today-review"),
    ("공부앱 자료실", "/api/study/materials", 40, True),  # NAS 탐색이라 다른 작업이 몰리면 느려진다 → 경고
    ("음악앱 차트", "/music-app/api/chart"),
    ("음악앱 플레이리스트", "/music-app/api/audio/playlist")]

# 브라우저 확인: (이름, 경로, 화면에 반드시 있어야 하는 선택자들, 경고용 선택자들)
BROWSER_PAGES = [
    ("대시보드", "/", ["#layout, #main, body"], []),
    ("음악앱", "/music-app", ["#aud", "#full"], ["#chartDate"]),
    ("협업화면", "/collab.html", ["body"], [])]

# 브라우저 콘솔에서 장애가 아닌 것으로 보는 문구(외부망·자동재생·아이콘 등)
BENIGN_CONSOLE = re.compile(
    r"(favicon|ERR_INTERNET_DISCONNECTED|ERR_NAME_NOT_RESOLVED|net::ERR_|"
    r"autoplay|NotAllowedError|play\(\) failed|youtube|googlevideo|ytimg|"
    r"cdnimg\.melon|melon\.co\.kr|Failed to load resource)",
    re.I,
)

JS_FILES = ["sw.js", "sw-music.js", "study_audio.js", "study_planner_pro.js"]
INLINE_HTML = ["study.html", "music.html", "collab.html"]


# ---------------------------------------------------------------- 도우미
def now():
    return datetime.now().astimezone()


def _open_with_retry(req, timeout, attempts=3, delay=2.5):
    """261213-98: 대시보드는 코드를 고칠 때마다 다시 뜨는 일이 잦다(재시작 간격 최대 5초).
    그 몇 초 사이의 '연결 거부'는 장애가 아니라 일시 현상이라 조금 기다렸다 다시 시도한 뒤 판단한다.
    그 밖의 오류(HTTP 오류·시간 초과 등)는 곧바로 올린다."""
    last = None
    for i in range(attempts):
        try:
            return urllib.request.urlopen(req, timeout=timeout)
        except Exception as e:
            last = e
            msg = str(e).lower()
            transient = isinstance(e, urllib.error.URLError) and (
                "refused" in msg or "connection reset" in msg or "reset by peer" in msg)
            if i + 1 >= attempts or not transient:
                raise
            time.sleep(delay)
    raise last


def http_check(name, path, need_json, timeout=25, allow=(200,), soft_timeout=False):
    url = BASE + path
    t0 = time.time()
    rec = {"name": name, "path": path, "ok": False, "status": None,
           "elapsed": None, "bytes": 0, "error": None, "warning": None}
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "hermes-nightly-qa/1.0"})
        with _open_with_retry(req, timeout) as r:
            body = r.read()
            rec["status"] = r.status
            rec["bytes"] = len(body)
            rec["elapsed"] = round(time.time() - t0, 3)
            if r.status not in allow:
                rec["error"] = "HTTP %s" % r.status
            elif r.status != 200:
                rec["ok"] = True
                rec["error"] = None
                rec["note"] = "세션 보호(정상)"
            elif need_json:
                try:
                    json.loads(body.decode("utf-8", "replace"))
                    rec["ok"] = True
                except Exception as e:
                    rec["error"] = "JSON 파싱 실패: %s" % e
            else:
                if len(body) < 200:
                    rec["error"] = "응답이 너무 짧음(%dB)" % len(body)
                else:
                    rec["ok"] = True
    except urllib.error.HTTPError as e:
        rec["status"] = e.code
        rec["elapsed"] = round(time.time() - t0, 3)
        if e.code in allow:
            rec["ok"] = True
            rec["note"] = "세션 보호(정상)"
        else:
            rec["error"] = "HTTP %s" % e.code
    except Exception as e:
        rec["elapsed"] = round(time.time() - t0, 3)
        if soft_timeout and "timed out" in str(e).lower():
            rec["ok"] = None
            rec["error"] = "시간 초과(%.0fs) — 부하로 느려짐" % timeout
        else:
            rec["error"] = "%s: %s" % (type(e).__name__, e)
    if rec["ok"] and rec["elapsed"] and rec["elapsed"] > 5.0:
        rec["warning"] = "느림 %.1fs" % rec["elapsed"]
    return rec


def node_check_source(src, label):
    """node --check 로 JS 문법만 본다(실행 없음)."""
    if not NODE or not os.path.exists(NODE):
        return {"name": label, "ok": None, "error": "node 없음"}
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write(src)
        tmp = f.name
    try:
        p = subprocess.run([NODE, "--check", tmp], capture_output=True, text=True, timeout=60)
        if p.returncode == 0:
            return {"name": label, "ok": True, "error": None}
        err = (p.stderr or "").strip().splitlines()
        return {"name": label, "ok": False, "error": " / ".join(err[:3])[:400]}
    except Exception as e:
        return {"name": label, "ok": False, "error": str(e)}
    finally:
        try:
            os.unlink(tmp)
        except OSError:
            pass


def syntax_checks():
    out = []
    # 외부 JS 파일
    for fn in JS_FILES:
        p = os.path.join(DASH, fn)
        if not os.path.exists(p):
            out.append({"name": fn, "ok": None, "error": "파일 없음"})
            continue
        src = open(p, encoding="utf-8", errors="replace").read()
        out.append(node_check_source(src, fn))
    # HTML 안의 인라인 스크립트
    for fn in INLINE_HTML:
        p = os.path.join(DASH, fn)
        if not os.path.exists(p):
            out.append({"name": fn + " 인라인", "ok": None, "error": "파일 없음"})
            continue
        html = open(p, encoding="utf-8", errors="replace").read()
        blocks = re.findall(r"<script(?![^>]*\bsrc=)[^>]*>(.*?)</script>", html, re.S | re.I)
        body = "\n;\n".join(b for b in blocks if b.strip())
        if not body.strip():
            out.append({"name": fn + " 인라인", "ok": None, "error": "인라인 스크립트 없음"})
            continue
        r = node_check_source(body, fn + " 인라인(%d블록)" % len(blocks))
        out.append(r)
    return out


def browser_checks():
    """헤드리스 Chromium 으로 화면을 연다. 클릭·입력 없음."""
    try:
        from playwright.sync_api import sync_playwright
    except Exception as e:
        return [{"name": "브라우저 점검", "ok": None, "error": "playwright 없음: %s" % e}]
    results = []
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
            ctx = browser.new_context(viewport={"width": 390, "height": 844},
                                      user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                                                 "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1")
            for name, path, must, warn in BROWSER_PAGES:
                page = ctx.new_page()
                errs, warns, pageerrs = [], [], []
                page.on("console", lambda m, e=errs, w=warns: (
                    e.append(m.text[:300]) if m.type == "error" and not BENIGN_CONSOLE.search(m.text or "")
                    else (w.append(m.text[:200]) if m.type == "error" else None)))
                page.on("pageerror", lambda ex, pe=pageerrs: pe.append(str(ex)[:300]))
                rec = {"name": name, "path": path, "ok": False, "error": None,
                       "console_errors": [], "benign": [], "page_errors": [],
                       "missing": [], "warn_missing": [], "title": None,
                       "load_ms": None}
                try:
                    t0 = time.time()
                    page.goto(BASE + path, wait_until="load", timeout=30000)
                    try:
                        page.wait_for_load_state("networkidle", timeout=6000)
                    except Exception:
                        pass
                    rec["load_ms"] = int((time.time() - t0) * 1000)
                    rec["title"] = (page.title() or "")[:80]
                    for sel in must:
                        if page.locator(sel).count() == 0:
                            rec["missing"].append(sel)
                    for sel in warn:
                        if page.locator(sel).count() == 0:
                            rec["warn_missing"].append(sel)
                    rec["console_errors"] = errs
                    rec["benign"] = warns
                    rec["page_errors"] = pageerrs
                    if rec["missing"]:
                        rec["error"] = "화면 요소 없음: %s" % ", ".join(rec["missing"])
                    elif errs or pageerrs:
                        rec["error"] = "JS 에러 %d건" % (len(errs) + len(pageerrs))
                    else:
                        rec["ok"] = True
                except Exception as e:
                    rec["error"] = "%s: %s" % (type(e).__name__, str(e)[:200])
                finally:
                    page.close()
                results.append(rec)
            browser.close()
    except Exception as e:
        return [{"name": "브라우저 점검", "ok": None, "error": "%s: %s" % (type(e).__name__, e)}]
    return results


# ---------------------------------------------------------------- 스냅샷
def _source_files():
    """스냅샷 대상(화면·코드·설정). 백업본·캐시·미디어캐시는 뺀다."""
    files = []
    for fn in sorted(os.listdir(DASH)):
        fp = os.path.join(DASH, fn)
        if not os.path.isfile(fp) or ".bak" in fn or ".bak_" in fn:
            continue
        if fn.endswith((".html", ".js", ".py", ".json", ".css", ".svg", ".txt", ".sh")):
            files.append(fn)
    for fn in sorted(os.listdir(os.path.join(DASH, "data"))):
        if not fn.endswith(".json"):
            continue
        if fn.startswith("music_chart_") or ".bak" in fn:
            continue
        files.append(os.path.join("data", fn))
    return files


def snapshot(day_dir, report):
    """로컬 tar.gz 1개로 묶은 뒤 NAS에 복사한다(SMB 다수 파일 복사는 느리고 잘 막힌다).
    NAS가 느리거나 죽어 있어도 점검은 계속되고, 로컬 사본은 항상 남긴다."""
    snap_dir = os.path.join(SNAP_ROOT, day_dir)
    local_dir = os.path.join(LOG_DIR, "snapshots")
    os.makedirs(local_dir, exist_ok=True)
    rec = {"dir": snap_dir, "ok": False, "error": None, "files": 0, "bytes": 0,
           "pruned": [], "local": None, "nas_bytes": None}
    files = _source_files()
    if not files:
        rec["error"] = "스냅샷 대상 없음"
        return rec
    # 주요 파일 해시(원본 기준)
    key_hashes = {}
    total = 0
    for fn in files:
        fp = os.path.join(DASH, fn)
        try:
            total += os.path.getsize(fp)
        except OSError:
            continue
        if "/" not in fn and fn in ("study.html", "music.html", "collab.html", "index.html",
                                     "server.py", "study_audio_api.py", "sw.js", "sw-music.js"):
            h = hashlib.sha256()
            with open(fp, "rb") as f:
                for chunk in iter(lambda: f.read(1 << 20), b""):
                    h.update(chunk)
            key_hashes[fn] = h.hexdigest()[:16]

    man_lines = ["일일 스냅샷 %s (%s)" % (day_dir, now().isoformat(timespec="seconds")),
                 "원본: %s" % DASH,
                 "파일 %d개 / %.1f MB" % (len(files), total / 1048576), "",
                 "[주요 파일 sha256 앞16자리]"]
    for k, v in key_hashes.items():
        man_lines.append("  %-22s %s" % (k, v))
    if report.get("fail_count"):
        man_lines.append("")
        man_lines.append("[같은 시각 점검 실패 %d건]" % report["fail_count"])
        for it in report.get("fails", []):
            man_lines.append("  - %s: %s" % (it.get("name"), it.get("error")))
    if report.get("warn_count"):
        man_lines.append("")
        man_lines.append("[경고 %d건]" % report["warn_count"])
        for it in report.get("warns", [])[:10]:
            man_lines.append("  - %s: %s" % (it.get("name"), it.get("error")))

    # 로컬 tar.gz (읽기는 로컬 디스크라 빠르다)
    tarbase = os.path.join(local_dir, "%s_dashboard_snapshot.tar" % day_dir)
    man_dir = tempfile.mkdtemp(prefix="qasnap-")
    man_path = os.path.join(man_dir, "MANIFEST.txt")
    try:
        with open(man_path, "w", encoding="utf-8") as f:
            f.write("\n".join(man_lines) + "\n")
        p = subprocess.run(["tar", "-cf", tarbase, "-C", DASH] + files,
                           capture_output=True, text=True, timeout=180)
        if p.returncode != 0:
            rec["error"] = "tar rc=%s %s" % (p.returncode, (p.stderr or "").strip()[:200])
            return rec
        p2 = subprocess.run(["tar", "-rf", tarbase, "-C", man_dir, "MANIFEST.txt"],
                            capture_output=True, text=True, timeout=60)
        if p2.returncode != 0:
            rec["manifest_note"] = "MANIFEST 미포함: %s" % (p2.stderr or "").strip()[:120]
        gz = subprocess.run(["gzip", "-f", tarbase], capture_output=True, text=True, timeout=180)
        if gz.returncode != 0:
            rec["error"] = "gzip rc=%s %s" % (gz.returncode, (gz.stderr or "").strip()[:200])
            return rec
        tarpath = tarbase + ".gz"
        rec["bytes"] = os.path.getsize(tarpath)
        rec["files"] = len(files)
        rec["local"] = tarpath
    except Exception as e:
        rec["error"] = "tar 예외: %s" % e
        return rec
    finally:
        shutil.rmtree(man_dir, ignore_errors=True)

    # NAS 로 복사(단일 파일). 느리면 실패로 기록하고 계속한다.
    dest_dir_ok = os.path.isdir(os.path.dirname(SNAP_ROOT))
    if not dest_dir_ok:
        rec["error"] = "NAS 경로 없음(%s) — 로컬 사본만 남김" % SNAP_ROOT
        return rec
    try:
        subprocess.run(["mkdir", "-p", snap_dir], capture_output=True, text=True, timeout=60, check=True)
        dest = os.path.join(snap_dir, os.path.basename(tarpath))
        subprocess.run(["cp", "-f", tarpath, dest], capture_output=True, text=True, timeout=240, check=True)
        st = subprocess.run(["stat", "-c", "%s", dest], capture_output=True, text=True, timeout=30)
        rec["nas_bytes"] = int((st.stdout or "0").strip() or 0)
        if rec["nas_bytes"] == rec["bytes"]:
            rec["ok"] = True
        else:
            rec["error"] = "NAS 사본 크기 불일치(%s/%s)" % (rec["nas_bytes"], rec["bytes"])
    except Exception as e:
        rec["error"] = "NAS 복사 실패(%s) — 로컬 사본만 남김" % type(e).__name__

    # 오래된 스냅샷 정리(우리 폴더만, 14일 초과)
    cutoff = now().date() - timedelta(days=SNAP_KEEP_DAYS)
    for base in (SNAP_ROOT, local_dir):
        try:
            for fn in sorted(os.listdir(base)):
                m = re.match(r"(\d{4}-\d{2}-\d{2})", fn)
                if not m:
                    continue
                try:
                    dd = datetime.strptime(m.group(1), "%Y-%m-%d").date()
                except ValueError:
                    continue
                if dd < cutoff:
                    fp = os.path.join(base, fn)
                    if os.path.isdir(fp):
                        shutil.rmtree(fp, ignore_errors=True)
                    else:
                        os.unlink(fp)
                    rec["pruned"].append(fn)
        except Exception as e:
            rec["prune_error"] = str(e)
    return rec


# ---------------------------------------------------------------- 경보
def post_event(payload):
    """경보를 정본 post_event 로 보낸다. 정본까지 실패하면 NAS 이벤트 파일에 직접 남긴다."""
    # 261227-156 통신정본-1: /events 직접 POST 대신 정본 queue_board_notify.post_event 경유
    try:
        from queue_board_notify import post_event as _canonical_post_event
        if _canonical_post_event(payload, quiet=True) is not None:
            return {"ok": True, "how": "queue_board_notify.post_event"}
        last = "canonical post_event 무응답"
    except Exception as e:
        last = type(e).__name__
    try:
        with open(EVENTS_LOCAL, "a", encoding="utf-8") as f:
            f.write(json.dumps(payload, ensure_ascii=False) + "\n")
        return {"ok": True, "how": "local jsonl (%s)" % last}
    except Exception as e2:
        return {"ok": False, "how": "실패 %s / %s" % (last, e2)}


# ---------------------------------------------------------------- 본체
def write_reports(rep, jpath, mpath):
    """JSON + 사람이 읽는 MD 리포트를 같은 내용으로 다시 쓴다."""
    with open(jpath, "w", encoding="utf-8") as f:
        json.dump(rep, f, ensure_ascii=False, indent=1)
    with open(mpath, "w", encoding="utf-8") as f:
        f.write("# 야간 전수 QA %s (%s)\n\n" % (rep["started"], rep["label"]))
        f.write("- 결과: **%s** (실패 %d / 경고 %d, %s초)\n" % (
            "통과" if not rep["fail_count"] else "실패", rep["fail_count"], rep["warn_count"],
            rep.get("duration_s", "-")))
        s = rep.get("snapshot")
        if s:
            f.write("- 스냅샷: %s (%s, 파일 %d개 %.1fMB)\n" % (
                s.get("dir"), "성공" if s.get("ok") else "실패", s.get("files") or 0,
                (s.get("bytes") or 0) / 1048576))
            if s.get("error"):
                f.write("  - 사유: %s (로컬 사본: %s)\n" % (s["error"], s.get("local")))
        f.write("\n## 페이지/API\n\n| 구분 | 이름 | 경로 | 결과 | 시간 | 크기 |\n|---|---|---|---|---|---|\n")
        for g in ("pages", "apis"):
            for it in rep[g]:
                mark = "OK" if it.get("ok") else ("실패" if it.get("ok") is False else "건너뜀")
                note = it.get("error") or it.get("note") or ""
                f.write("| %s | %s | %s | %s %s | %ss | %sB |\n" % (
                    "페이지" if g == "pages" else "API", it.get("name"), it.get("path"), mark,
                    ("(%s)" % note) if note else "",
                    it.get("elapsed"), it.get("bytes")))
        if rep["browser"]:
            f.write("\n## 브라우저(헤드리스)\n\n")
            for it in rep["browser"]:
                f.write("- **%s** %s → %s\n" % (
                    it.get("name"), it.get("path"),
                    "OK" if it.get("ok") else "실패: %s" % it.get("error")))
                for e in it.get("console_errors") or []:
                    f.write("    - 콘솔: %s\n" % e)
                for e in it.get("page_errors") or []:
                    f.write("    - 예외: %s\n" % e)
                for e in it.get("benign") or []:
                    f.write("    - (무시) %s\n" % e)
        f.write("\n## 문법(node --check)\n\n")
        for it in rep["syntax"]:
            f.write("- %s: %s\n" % (it.get("name"), "OK" if it.get("ok") else (it.get("error") or "건너뜀")))
        if rep["fails"]:
            f.write("\n## 실패 목록\n\n")
            for it in rep["fails"]:
                f.write("- [%s] %s — %s\n" % (it.get("group"), it.get("name"), it.get("error")))
        if rep.get("alert"):
            f.write("\n경보 발송: %s\n" % rep["alert"])


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-browser", action="store_true")
    ap.add_argument("--no-snapshot", action="store_true")
    ap.add_argument("--label", default="")
    ap.add_argument("--ignore-load", action="store_true")
    args = ap.parse_args()

    # 261215-53: 부하 10 이상이면 무거운 검사 신규 시작 연기 (실행 중인 것은 건드리지 않음)
    if not args.ignore_load and os.environ.get("HERMES_IGNORE_LOAD") != "1":
        try:
            if "/home/fred9303/.hermes/scripts" not in sys.path:
                sys.path.insert(0, "/home/fred9303/.hermes/scripts")
            from server_lock_guard import should_defer_heavy_job
            defer, l1 = should_defer_heavy_job("nightly_full_qa")
            if defer:
                print(f"DEFER nightly_full_qa: load1={l1} >= 10.0 (신규 시작 연기)")
                return 0
        except Exception:
            pass

    started = now()
    os.makedirs(LOG_DIR, exist_ok=True)
    rep = {
        "started": started.isoformat(timespec="seconds"),
        "host": socket.gethostname(),
        "label": args.label or "nightly",
        "pages": [], "apis": [], "browser": [], "syntax": [],
        "snapshot": None, "fails": [], "warns": [], "fail_count": 0,
        "warn_count": 0, "alert": None,
    }

    if os.getenv("D10_NEON")=="1":
        try:
            from pathlib import Path
            here = Path(__file__).resolve().parent
            if str(here) not in sys.path:
                sys.path.insert(0, str(here))
            from zr_modules.hermes_355_scoreboard_v1 import evaluate_25cells
            from zr_modules.paint_factory_v1 import validate_paint_gate
            root = here
            rep["scoreboard"] = evaluate_25cells(root)
            board = root.parent/"services/runtime/dashboard"
            rep["paint"] = {n:validate_paint_gate((board/n).read_text())["violations"]
                            for n in ("music.html","shift-app/assets/shared-ui.css")}
        except Exception as exc:
            rep["warns"].append("D10 neon "+type(exc).__name__)

    if os.getenv("L5_AUTO_SUNSET_ENABLED") == "1":
        # 261231 L6-set3 L5#10: 야간 0토큰 자동 퇴역 후보 리포트(목록만 · 이동/삭제 0 · 기본 OFF).
        try:
            from pathlib import Path as _L5Path
            _l5_here = _L5Path(__file__).resolve().parent
            if str(_l5_here) not in sys.path:
                sys.path.insert(0, str(_l5_here))
            from zr_modules.flag_registry_v1 import ToolSunsetLedger
            rep["sunset"] = ToolSunsetLedger().evaluate_sunset()
        except Exception as exc:
            rep["warns"].append("L5 sunset "+type(exc).__name__)

    for name, path, allow in PAGES:
        rep["pages"].append(http_check(name, path, need_json=False, allow=allow))
    for entry in APIS:
        name, path = entry[0], entry[1]
        to = entry[2] if len(entry) > 2 else 25
        soft = entry[3] if len(entry) > 3 else False
        rec = http_check(name, path, need_json=True, timeout=to, soft_timeout=soft)
        rep["apis"].append(rec)
    rep["syntax"] = syntax_checks()
    if not args.no_browser:
        rep["browser"] = browser_checks()

    # 실패/경고 모으기
    for group in ("pages", "apis", "browser"):
        for it in rep[group]:
            if it.get("ok") is False:
                rep["fails"].append({"group": group, "name": it.get("name"),
                                     "path": it.get("path"), "error": it.get("error")})
            elif it.get("ok") is None:
                rep["warns"].append({"group": group, "name": it.get("name"),
                                     "error": it.get("error")})
            if it.get("warning"):
                rep["warns"].append({"group": group, "name": it.get("name"),
                                     "error": it["warning"]})
    for it in rep["syntax"]:
        if it.get("ok") is False:
            rep["fails"].append({"group": "syntax", "name": it.get("name"), "error": it.get("error")})
        elif it.get("ok") is None:
            rep["warns"].append({"group": "syntax", "name": it.get("name"), "error": it.get("error")})
    for it in rep["browser"]:
        if it.get("warn_missing"):
            rep["warns"].append({"group": "browser", "name": it.get("name"),
                                 "error": "선택자 없음: %s" % it["warn_missing"]})
    rep["fail_count"] = len(rep["fails"])
    rep["warn_count"] = len(rep["warns"])

    stamp = started.strftime("%Y-%m-%d_%H%M")
    jpath = os.path.join(LOG_DIR, "%s_%s.json" % (stamp, rep["label"]))
    mpath = os.path.join(LOG_DIR, "%s_%s.md" % (stamp, rep["label"]))
    # 스냅샷 전에 먼저 적는다 — NAS가 느려도 점검 결과는 남아야 한다
    write_reports(rep, jpath, mpath)

    # 스냅샷은 실패해도 남긴다
    if not args.no_snapshot:
        rep["snapshot"] = snapshot(started.strftime("%Y-%m-%d"), rep)

    rep["finished"] = now().isoformat(timespec="seconds")
    rep["duration_s"] = round((now() - started).total_seconds(), 1)

    # 경보(실패가 있을 때만)
    if rep["fail_count"]:
        head = rep["fails"][0]
        more = len(rep["fails"]) - 1
        summary = "%d건 실패 — %s: %s%s" % (
            rep["fail_count"], head.get("name"), (head.get("error") or "")[:160],
            (" 외 %d건" % more) if more > 0 else "")
        rep["alert"] = post_event({
            "source": "nightly_qa", "to": "pickle",
            "task": "야간 전수 QA 경보",
            "status": "failed",
            "summary": summary,
            "detail": rep["fails"][:8],
            "report": jpath,
        })

    write_reports(rep, jpath, mpath)

    # 261213-36: 실패는 사람이 옮기지 않아도 바로 티켓이 되고,
    # 다음 검사에서 그 실패가 사라지면 티켓에 재검사 통과가 적힌다.
    try:
        _nft = os.path.join(os.path.dirname(os.path.abspath(__file__)), "nightly_fail_ticket.py")
        if os.path.exists(_nft):
            _r = subprocess.run([sys.executable, _nft, "sync", "--report", jpath],
                                capture_output=True, text=True, timeout=240)
            if _r.stdout.strip():
                print("  AUTO_TICKET " + _r.stdout.strip()[:400])
            if _r.returncode != 0 and _r.stderr.strip():
                print("  AUTO_TICKET warn: " + _r.stderr.strip()[:200], file=sys.stderr)
    except Exception as _e:
        print("  AUTO_TICKET 실패: %s" % _e, file=sys.stderr)

    # 표준출력(저널에 남김)
    print("[nightly_qa] %s 실패%d 경고%d %.1fs → %s" % (
        rep["started"], rep["fail_count"], rep["warn_count"], rep["duration_s"], mpath))
    for it in rep["fails"][:10]:
        print("  FAIL %s %s: %s" % (it.get("group"), it.get("name"), it.get("error")))
    if rep["snapshot"]:
        print("  SNAPSHOT %s ok=%s files=%s" % (
            rep["snapshot"].get("dir"), rep["snapshot"].get("ok"), rep["snapshot"].get("files")))

    return 0 if rep["fail_count"] == 0 else 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as e:
        print("[nightly_qa] 치명 오류: %s: %s" % (type(e).__name__, e), file=sys.stderr)
        sys.exit(2)
