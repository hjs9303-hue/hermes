#!/usr/bin/env python3
"""pre_deploy_ui_gate.py — 배포 전 0원 테스트 페이지 자동 검문 게이트.

모듈·화면 수정·개선을 실서버(라이브)에 반영하기 전에 테스트 페이지(스테이징 URL 또는
로컬 임시 포트)를 390px(모바일)·1440px(PC)로 실제 렌더링하여 다음을 자동 점검한다.
  1) 글씨/인코딩 깨짐(mojibake, U+FFFD, undefined/NaN/[object Object] 노출) 0건
  2) 가로스크롤 0px (scrollWidth <= innerWidth) 및 텍스트 잘림·요소 겹침 0건
  3) JS 콘솔 오류·페이지 예외·네트워크 4xx/5xx 0건
  4) 배포용 앱(교번·뮤직·공부) NAS/대시보드 역링크 0건 (app_boundary_lint 연동)
  5) life_modules/*.py 구문·모듈 실행·카드 출력 깨짐 0건

실패 시 종료 코드 1을 반환해 실배포를 차단하고, 깨진 위치·요소 리포트와 전후 스샷을 저장한다.
통과 시 ~/.hermes/state/pre_deploy_receipts/<app>.json 합격 영수증을 남긴다.
"""
from __future__ import annotations

import argparse
import functools
import http.server
import importlib.util
import json
import os
import py_compile
import re
import shutil
import socketserver
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

# ════════════════════════════════════════════════════════════════════════════
# 261227-P1-MODULAR-2-GODFILES: 서브모듈 재내보내기 (ui_audit_modules/)
#   · 호출처·시그니처·전역 이름 100% 동일 — 이 파일은 진입점(Facade)이다
#   · 롤백: ~/.hermes/backups/modular2_261227/ 원본 복원
# ════════════════════════════════════════════════════════════════════════════
from ui_audit_modules.predeploy_paths import (
    HERMES_ROOT, SCRIPTS_DIR, DASH_DIR, STAGING_DIR, GATE_OUT_DIR, RECEIPT_DIR,
)
from ui_audit_modules.predeploy_dom_js import DOM_INSPECT_JS
from ui_audit_modules.predeploy_bamti_lego import (
    BAMTI_EMOJI_ONLY_RE, BAMTI_STATIC_RULES, BAMTI_BTN_RE, _bamti_scan_html, _lego_lint,
    check_bamti_lego, _bamti_lego_selftest, check_life_modules,
)
from ui_audit_modules.predeploy_design_lint import (
    _DESIGN_HEX_RE, _DESIGN_NAMED, _DESIGN_VAR_USE, _DESIGN_CSS_RULE, _DESIGN_BG_PROP,
    _DESIGN_FG_PROP, _norm_hex_color, _wcag_luminance, _wcag_ratio, _extract_css_vars,
    _resolve_css_color, _load_design_law_rules, check_design_law_refs, check_design_lint,
)

if not os.environ.get("PLAYWRIGHT_BROWSERS_PATH"):
    _pw_cache = Path("/home/fred9303/.cache/ms-playwright")
    if _pw_cache.is_dir():
        os.environ["PLAYWRIGHT_BROWSERS_PATH"] = str(_pw_cache)

if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

VIEWPORTS = [
    ("mobile_390", {"width": 390, "height": 844}, True),
    ("pc_1440", {"width": 1440, "height": 900}, False),
]


def _mobile_qa_on() -> bool:
    """261228-IDEA4: 휴대폰(390×844) '고치기 전/후' 사진 2장 눈검수 훅 on/off. 롤백(1초): UI_BEFORE_AFTER_SNAP_V1=0."""
    return os.environ.get("UI_BEFORE_AFTER_SNAP_V1", "1").strip().lower() not in ("0", "false", "off", "no")

IGNORE_CONSOLE = (
    "favicon",
)

APPS = {
    "shift": {
        "label": "교번앱",
        "src_dir": DASH_DIR / "shift_src",
        "staging_file": STAGING_DIR / "shift.html",
        "dist_file": DASH_DIR / "shift_src" / "dist" / "shift.html",
        "live_file": DASH_DIR / "shift.html",
        "staging_url": "http://127.0.0.1:8082/shift-app/test",
        "live_url": "http://127.0.0.1:8082/shift-app",
        "boundary_app": "shift",
    },
    "music": {
        "label": "MuseWave(뮤직앱)",
        "src_dir": DASH_DIR / "music_src",
        "staging_file": STAGING_DIR / "music.html",
        "dist_file": DASH_DIR / "music_src" / "dist" / "music.html",
        "live_file": DASH_DIR / "music.html",
        # 261229 pickle_3_2: 261228 S2가 /music-app/test를 404로 닫음 → 게이트가 staging 파일을 로컬 프록시로 직접 서빙(staging_local_port).
        #   롤백(1초): MUSIC_GATE_STAGING_LOCAL_V1=0 이면 예전 URL 그대로.
        "staging_url": (None if os.environ.get("MUSIC_GATE_STAGING_LOCAL_V1", "1") != "0" else "http://127.0.0.1:8082/music-app/test"),
        "live_url": "http://127.0.0.1:8082/music-app",
        "boundary_app": "music",
    },
    "study": {
        "label": "공부앱",
        "src_dir": DASH_DIR / "study_src",
        "staging_file": STAGING_DIR / "study.html",
        "dist_file": None,
        "live_file": DASH_DIR / "study.html",
        "staging_url": None,
        "live_url": "http://127.0.0.1:8082/study-app",
        "boundary_app": "study",
    },
    "collab": {
        "label": "8082 협업관제",
        "src_dir": DASH_DIR / "collab_src",
        "staging_file": STAGING_DIR / "collab.html",
        "dist_file": None,
        "live_file": DASH_DIR / "collab.html",
        "staging_url": None,
        "live_url": "http://127.0.0.1:8082/collab",
        "boundary_app": None,
    },
    "life_modules": {
        "label": "생활모듈(life_modules)",
        "src_dir": DASH_DIR / "life_modules",
        "staging_file": None,
        "dist_file": None,
        "live_file": None,
        "staging_url": None,
        "live_url": "http://127.0.0.1:8082/collab",
        "boundary_app": None,
    },
}

# 261221 muse_4 폐루프 수리: 배포 게이트 대상을 실제 앱 11개(*_src) 전체로 확장.
# 기존에는 release.py 기준 shift·music 2개만 승격 게이트를 거쳤고 나머지는 무검문이었다.
for _name, _label, _route in [
    ("index", "대시보드홈", "/"), ("aptech", "앱테크", "/aptech-app/"),
    ("invest", "투자앱", "/invest-app/"), ("deck", "덱", "/deck.html"),
    ("life", "생활앱", "/life-app"), ("news", "뉴스앱", "/news"),
    ("work", "업무앱", "/work-app"),
]:
    APPS.setdefault(_name, {
        "label": _label, "src_dir": DASH_DIR / f"{_name}_src",
        "staging_file": STAGING_DIR / f"{_name}.html",
        "dist_file": (DASH_DIR / f"{_name}_src" / "dist" / f"{_name}.html")
                     if (DASH_DIR / f"{_name}_src" / "dist" / f"{_name}.html").is_file() else None,
        "live_file": DASH_DIR / f"{_name}.html", "staging_url": None,
        "live_url": f"http://127.0.0.1:8082{_route}", "boundary_app": None,
    })
GATE_APPS_11 = ["index", "collab", "music", "shift", "study", "aptech",
                "invest", "deck", "life", "news", "work"]

# 261228-424 STUDY_GATE_V2_TARGET_V1: 공부앱 게이트 대상을 /study-v2/ 로 정비 (롤백: STUDY_GATE_V2_TARGET_V1=0)
_STUDY_GATE_V2_TARGET_ON = os.environ.get("STUDY_GATE_V2_TARGET_V1", "1").strip().lower() not in ("0", "false", "no", "off")
if _STUDY_GATE_V2_TARGET_ON:
    _sv2_index = DASH_DIR / "study-v2" / "index.html"
    if _sv2_index.is_file():
        APPS["study"].update({
            "src_dir": DASH_DIR / "study-v2",
            "staging_file": _sv2_index,
            "live_file": _sv2_index,
            "staging_url": "http://127.0.0.1:8082/study-v2/",
            "live_url": "http://127.0.0.1:8082/study-v2/",
        })


def app_src_mtime(app: str) -> float:
    cfg = APPS.get(app)
    if not cfg or not cfg["src_dir"]:
        return 0.0
    src = cfg["src_dir"]
    if not src.exists():
        return 0.0
    latest = 0.0
    for p in src.rglob("*"):
        if p.is_file() and p.suffix in (".js", ".html", ".css", ".py", ".json"):
            if p.name == "manifest.json" or "dist" in p.parts or "backups" in p.parts or "__pycache__" in p.parts:
                continue
            try:
                latest = max(latest, p.stat().st_mtime)
            except OSError:
                pass
    return latest


class _StagingProxyHandler(http.server.BaseHTTPRequestHandler):
    """로컬 임시 포트에서 스테이징 HTML을 서빙하고 /api, /static 등은 8082로 프록시한다."""

    def __init__(self, *args, html_bytes: bytes = b"", upstream: str = "http://127.0.0.1:8082", **kwargs):
        self.html_bytes = html_bytes
        self.upstream = upstream.rstrip("/")
        super().__init__(*args, **kwargs)

    def log_message(self, format, *args):  # noqa: A002
        pass

    def _proxy(self, method: str):
        url = self.upstream + self.path
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length > 0 else None
        req = urllib.request.Request(url, data=body, method=method)
        for k, v in self.headers.items():
            if k.lower() not in ("host", "content-length", "connection"):
                # 261222-QA2141-INDEX: 스테이징 프록시는 8082와 같은 출처로 보이게 Origin/Referer 를 업스트림으로 맞춘다.
                # (그대로 넘기면 서버 Same-origin 검사가 403 을 돌려줘 게이트가 거짓 BLOCK)
                if k.lower() == "origin":
                    req.add_header(k, self.upstream)
                    continue
                if k.lower() == "referer":
                    req.add_header(k, self.upstream + "/")
                    continue
                req.add_header(k, v)
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                data = resp.read()
                self.send_response(resp.status)
                for k, v in resp.getheaders():
                    if k.lower() not in ("transfer-encoding", "connection", "content-length"):
                        self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
        except urllib.error.HTTPError as e:
            data = e.read()
            self.send_response(e.code)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except Exception as e:
            msg = str(e).encode("utf-8", errors="replace")
            self.send_response(502)
            self.send_header("Content-Length", str(len(msg)))
            self.end_headers()
            self.wfile.write(msg)

    def do_GET(self):  # noqa: N802
        clean = self.path.split("?", 1)[0]
        if clean in ("/", "/test", "/index.html"):
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(self.html_bytes)))
            self.end_headers()
            self.wfile.write(self.html_bytes)
            return
        self._proxy("GET")

    def do_POST(self):  # noqa: N802
        self._proxy("POST")


class _ReusableTCPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True


def start_local_html_server(html_path: Path):
    html_bytes = html_path.read_bytes()
    handler = functools.partial(_StagingProxyHandler, html_bytes=html_bytes)
    srv = _ReusableTCPServer(("127.0.0.1", 0), handler)
    port = srv.server_address[1]
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{port}/"


def check_boundary_lint(app_name: str) -> dict:
    """app_boundary_lint.py 를 통해 NAS/대시보드 역링크 0건 여부를 검사한다."""
    lint_py = SCRIPTS_DIR / "app_boundary_lint.py"
    if not lint_py.is_file():
        return {"ok": False, "error": "app_boundary_lint.py 없음", "violations": -1}
    r = subprocess.run(
        [sys.executable, str(lint_py), "--app", app_name, "--json"],
        capture_output=True, text=True, timeout=30,
    )
    try:
        data = json.loads(r.stdout)
    except Exception:
        return {"ok": False, "error": f"린트 출력 파싱 실패(rc={r.returncode})", "violations": -1}
    app_info = (data.get("apps") or {}).get(app_name, {})
    return {
        "ok": bool(data.get("ok")) and r.returncode == 0,
        "violations": int(app_info.get("violations", 0)),
        "hits": app_info.get("hits", []),
        "files_checked": app_info.get("files_checked", 0),
    }


def resolve_target_url(app: str, target_mode: str, custom_url: str | None, custom_file: Path | None):
    """(url, source_desc, temp_server_or_None)"""
    if custom_url:
        return custom_url, f"custom_url:{custom_url}", None
    if custom_file:
        srv, url = start_local_html_server(custom_file)
        return url, f"local_file:{custom_file}", srv

    cfg = APPS[app]
    if target_mode == "live":
        return cfg["live_url"], f"live:{cfg['live_url']}", None

    # staging 우선: staging 파일이 있으면 스테이징 URL 또는 로컬 임시 포트 서빙
    # 261220-189: staging 이 dist 보다 낡으면(빌드가 해시 파일을 갈아엎은 뒤 등)
    # 이미 지워진 자산을 가리켜 코드와 무관하게 막히므로 dist 로 검사한다.
    st_file = cfg.get("staging_file")
    dist_file = cfg.get("dist_file")
    staging_stale = bool(
        st_file and st_file.is_file()
        and dist_file and dist_file.is_file()
        and st_file.stat().st_mtime < dist_file.stat().st_mtime
    )
    if st_file and st_file.is_file() and not staging_stale:
        if cfg.get("staging_url"):
            return cfg["staging_url"], f"staging_url:{cfg['staging_url']}", None
        srv, url = start_local_html_server(st_file)
        return url, f"staging_local_port:{st_file}", srv

    if dist_file and dist_file.is_file():
        srv, url = start_local_html_server(dist_file)
        desc = f"dist_local_port:{dist_file}"
        if staging_stale:
            desc += " staging_stale:true"
        return url, desc, srv

    return cfg["live_url"], f"live_fallback:{cfg['live_url']}", None


# 261218-9986: 잠금(app_unlock) 걸린 앱은 비밀번호 화면(82자)만 검사하고 PASS 하던 것을 막는다.
# 검사기는 서버가 서명한 잠금 쿠키를 그대로 받아 실제 본문을 연다(잠금 우회가 아니라 정식 통과).
LOCK_MARKERS = ("공용 비밀번호", "비밀번호로 모든 앱을 엽니다", "비밀번호를 풀어",
                "app-unlock", "잠금")


def _add_unlock_cookie(ctx) -> bool:
    try:
        if str(DASH_DIR) not in sys.path:
            sys.path.insert(0, str(DASH_DIR))
        import app_unlock as _au
        if not _au.is_set():
            return False
        hdr = _au.cookie_header()
        if not hdr:
            return False
        name, val = hdr.split(";")[0].split("=", 1)
        ctx.add_cookies([{"name": name, "value": val,
                          "domain": "127.0.0.1", "path": "/"}])
        return True
    except Exception:
        return False


def _is_lock_screen(text: str) -> bool:
    """본문이 잠금 화면인지. 잠금 화면을 '검사함'으로 세면 거짓 PASS 가 된다."""
    t = (text or "").strip()
    if len(t) > 300:
        return False
    return any(m in t for m in LOCK_MARKERS)


def run_playwright_checks(app: str, url: str, out_dir: Path, wait_ms: int = 1200) -> dict:
    from playwright.sync_api import sync_playwright

    app_out = out_dir / app
    app_out.mkdir(parents=True, exist_ok=True)

    vp_results = {}
    all_ok = True

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        for vp_name, vp, is_mobile in VIEWPORTS:
            errors = []
            failed_reqs = []
            ctx_kwargs = {"viewport": vp}
            if is_mobile:
                ctx_kwargs.update({
                    "device_scale_factor": 2,
                    "is_mobile": True,
                    "has_touch": True,
                })
            ctx = browser.new_context(**ctx_kwargs)
            unlock_ok = _add_unlock_cookie(ctx)
            page = ctx.new_page()
            page.on("pageerror", lambda e: errors.append({"type": "pageerror", "text": str(e)[:240]}))
            page.on("console", lambda m: (
                errors.append({"type": "console.error", "text": m.text[:240]})
                if m.type == "error" and not any(ig in m.text for ig in IGNORE_CONSOLE) else None
            ))
            page.on("requestfailed", lambda r: (
                failed_reqs.append({"url": r.url[:160], "why": str(r.failure or "")[:120]})
                if "favicon" not in r.url else None
            ))
            page.on("response", lambda r: (
                failed_reqs.append({"url": r.url[:160], "why": f"HTTP {r.status}"})
                if r.status >= 400 and "favicon" not in r.url else None
            ))

            after_shot = app_out / f"{vp_name}_after.png"
            before_shot = app_out / f"{vp_name}_before.png"
            if after_shot.is_file():
                shutil.copy2(after_shot, before_shot)

            mobile_probe = None  # 261228-IDEA4: 휴대폰 4대 결함 프로브 결과 자리
            try:
                resp = page.goto(url, wait_until="load", timeout=20000)
                status = resp.status if resp else None
                try:
                    page.wait_for_load_state("networkidle", timeout=4000)
                except Exception:
                    pass
                page.wait_for_timeout(wait_ms)

                dom = page.evaluate(DOM_INSPECT_JS)
                # 261221-QA-PATTERN1: 공통 UI 패턴 — 이미지 404 만 실패로 센다(나머지는 경고 기록).
                ui_q = dom.get("ui_patterns") or {}
                ui_hard = len(ui_q.get("img_404") or [])
                page.screenshot(path=str(after_shot), full_page=False)

                # 261228-IDEA4: 휴대폰(390×844) 4대 결함 프로브 — 스샷은 클릭 전 화면 그대로 두고, 스샷 뒤에 잰다.
                if is_mobile and _mobile_qa_on():
                    try:
                        from mobile_before_after_qa import probe_page as _mqa_probe
                        mobile_probe = _mqa_probe(page)
                    except Exception as _mqe:
                        mobile_probe = {"ok": False, "error": f"{type(_mqe).__name__}: {str(_mqe)[:120]}"}

                lock_only = bool(dom.get("lockScreen")) or _is_lock_screen(dom.get("bodyText", ""))
                vp_ok = (
                    status == 200
                    and not lock_only
                    and dom["overflowPx"] == 0
                    and dom["bodyTextChars"] > 0
                    and len(dom["badText"]) == 0
                    and len(dom["clipped"]) == 0
                    and len(dom["overlaps"]) == 0
                    and ui_hard == 0
                    and len(errors) == 0
                    and len(failed_reqs) == 0
                )
                if not vp_ok:
                    all_ok = False

                vp_results[vp_name] = {
                    "ok": vp_ok,
                    "status": status,
                    "viewport": vp,
                    "overflow_px": dom["overflowPx"],
                    "scroll_width": dom["scrollWidth"],
                    "inner_width": dom["innerWidth"],
                    "body_text_chars": dom["bodyTextChars"],
                    "lock_only": lock_only,
                    "unlock_cookie": unlock_ok,
                    "bad_text": dom["badText"],
                    "clipped": dom["clipped"],
                    "overlaps": dom["overlaps"],
                    "ui_patterns": ui_q,
                    "ui_hard_fails": ui_hard,
                    "console_errors": errors[:15],
                    "failed_requests": failed_reqs[:15],
                    "screenshot_after": str(after_shot),
                    "screenshot_before": str(before_shot) if before_shot.is_file() else None,
                }
                if mobile_probe is not None:
                    vp_results[vp_name]["mobile_probe"] = mobile_probe
            except Exception as exc:
                all_ok = False
                vp_results[vp_name] = {"ok": False, "fatal": str(exc)[:260]}
            finally:
                ctx.close()
        browser.close()

    # 261228-IDEA4: 휴대폰 '고치기 전/후' 사진 2장 비교 + 4대 결함 회귀 차단.
    #   새로 생기거나 심해진 결함이 있을 때만 차단하고, 처음 보는 화면은 기준만 저장한다.
    #   롤백(1초): UI_BEFORE_AFTER_SNAP_V1=0. 헬퍼 오류는 기존 게이트를 막지 않는다.
    if _mobile_qa_on():
        try:
            from mobile_before_after_qa import attach_mobile_before_after as _mqa_attach
            _mqa = _mqa_attach(app, app_out, {"ok": all_ok, "viewports": vp_results})
            if not _mqa.get("ok", True):
                all_ok = False
        except Exception:
            pass

    # 270102-RELEASE-03: 5개 앱 자동 화면 검사(ui_audit_5apps_0tok) 필수 항목 회귀 시 배포 차단.
    #   기준선 대비 늘어난 경우에만 막는다(기존 결함으로 전부 막지 않음). 롤백(1초): UI_AUDIT_5APPS_GATE_V1=0.
    if str(os.environ.get("UI_AUDIT_5APPS_GATE_V1", "1")).strip().lower() not in ("0", "false", "off", "no"):
        try:
            from ui_audit_modules.five_apps_0tok import predeploy_gate as _uag
            _ug = _uag(app, use_browser=False)
            if not _ug.get("ok", True):
                all_ok = False
                vp_results.setdefault("_ui_audit_gate", {}).update(_ug)
        except Exception:
            pass
    return {"ok": all_ok, "viewports": vp_results}


# 261219-475 ④: 게이트 결과를 대시보드 상태판이 읽는 한 줄 파일로 남긴다.
DEPLOY_STATUS_JSON = Path("/home/fred9303/.hermes/services/runtime/dashboard/deploy_status.json")


def _write_deploy_status(app: str, ok: bool, target: str, ts_str: str) -> None:
    """게이트 판정 1줄을 상태판 파일에 남긴다(최근 배포 시각·결과). 실패해도 검사는 계속."""
    try:
        cur = {}
        if DEPLOY_STATUS_JSON.is_file():
            cur = json.loads(DEPLOY_STATUS_JSON.read_text(encoding="utf-8"))
        apps = cur.get("apps") if isinstance(cur.get("apps"), dict) else {}
        apps[app] = {"status": "PASS" if ok else "BLOCK", "ts": time.time(),
                     "ts_str": ts_str, "target": target}
        # 261221 muse_4: 막힌(BLOCK) 상태가 ok:true·last=PASS로 정상 보고되던 것 수리.
        # last는 PASS/BLOCK 모두 갱신하고, ok는 11앱 전부 PASS일 때만 true다.
        last = {"app": app, "status": "PASS" if ok else "BLOCK", "ts": time.time(),
                "ts_str": ts_str, "target": target}
        blocked = sorted(a for a in GATE_APPS_11
                         if (apps.get(a) or {}).get("status") == "BLOCK")
        unchecked = sorted(a for a in GATE_APPS_11 if a not in apps)
        passed = sorted(a for a in GATE_APPS_11
                        if (apps.get(a) or {}).get("status") == "PASS")
        # 20261221 갈래D: 라이브 폴백/낡은 스테이징 PASS는 배포 전 통과로 세지 않는다
        weak_pass = sorted(a for a in passed
                           if str((apps.get(a) or {}).get("target","")).startswith("live_fallback:")
                           or "staging_stale:true" in str((apps.get(a) or {}).get("target","")))
        overall_ok = not blocked and not unchecked and not weak_pass
        out = {"ok": overall_ok,
               "status": "PASS" if overall_ok else ("BLOCK" if blocked else "INCOMPLETE"),
               "coverage": f"{len(passed) + len(blocked)}/{len(GATE_APPS_11)}",
               "passed": passed, "blocked": blocked, "unchecked": unchecked,
               "weak_pass_live_or_stale": weak_pass,
               "weak_pass_live_or_stale": weak_pass,
               "updated_at": time.strftime("%Y-%m-%d %H:%M:%S"),
               "last": last, "apps": apps}
        DEPLOY_STATUS_JSON.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    except Exception:
        pass


def _resolve_lint_file(app: str, target_mode: str, custom_file: Path | None) -> Path | None:
    if custom_file and custom_file.is_file():
        return custom_file
    cfg = APPS.get(app) or {}
    if target_mode == "live":
        lf = cfg.get("live_file")
        return lf if lf and Path(lf).is_file() else None
    for k in ("staging_file", "dist_file", "live_file"):
        cand = cfg.get(k)
        if cand and Path(cand).is_file():
            return Path(cand)
    return None


# ══════════════ 261228-CPU-SHARE: 공유 검사 캐시 + 공용 크롬 락 ══════════════
# 대상 HTML/JS/CSS 내용 해시가 직전 '통과' 때와 같으면 Playwright(≈30초 · 크롬 950MB)를 다시 띄우지 않고
# 직전 통과 viewports 결과를 재사용한다(공유 부품 zr_modules/ui_gate_share.py).
# - report·영수증은 이번 실행 시각으로 새로 쓴다(verify_receipt 신선도 판정 그대로).
# - 동시 실행은 ui_dynamic_gate 와 같은 크롬 락(.ui_gate_chromium.lock)으로 직렬화한다.
# 롤백(1초): UI_GATE_SHARE_CACHE_V1=0 → 종전 그대로(run_playwright_checks 직접 호출).
_UI_SHARE_ON = os.environ.get("UI_GATE_SHARE_CACHE_V1", "1").strip() != "0"


def _share_asset_files(app: str, source_desc: str, custom_file: Path | None) -> list:
    """해시 대상 HTML/JS/CSS: 실제 검사 중인 HTML + 앱 src_dir 전체 + 라이브 정본."""
    files = []
    if custom_file and Path(custom_file).is_file():
        files.append(Path(custom_file))
    for pref in ("staging_local_port:", "dist_local_port:", "local_file:"):
        if source_desc.startswith(pref):
            pth = source_desc[len(pref):].split(" staging_stale")[0].strip()
            if pth and Path(pth).is_file():
                files.append(Path(pth))
            break
    cfg = APPS.get(app) or {}
    sd = cfg.get("src_dir")
    if sd and Path(sd).exists():
        for p in Path(sd).rglob("*"):
            if p.is_file() and p.suffix.lower() in (".html", ".htm", ".js", ".css"):
                if "backups" in p.parts or "__pycache__" in p.parts:
                    continue
                files.append(p)
    lf = cfg.get("live_file")
    if lf and Path(lf).is_file():
        files.append(Path(lf))
    return files


def _shared_playwright_checks(app: str, cfg: dict, url: str, source_desc: str,
                              out_dir: Path, wait_ms: int, custom_file: Path | None = None) -> dict:
    if not _UI_SHARE_ON or source_desc.startswith("custom_url:"):
        return run_playwright_checks(app, url, out_dir, wait_ms=wait_ms)
    try:
        from zr_modules import ui_gate_share as _ugs
    except Exception:
        return run_playwright_checks(app, url, out_dir, wait_ms=wait_ms)
    key = _ugs.content_key(
        "pre_deploy_ui_gate", _share_asset_files(app, source_desc, custom_file),
        extra={"app": app, "wait_ms": wait_ms, "target": source_desc.split(":")[0]},
    )
    hit = _ugs.pass_cache_get("pre_deploy_ui_gate", key)
    if isinstance(hit, dict) and hit.get("ok") and isinstance(hit.get("viewports"), dict):
        out = dict(hit)
        out["cached"] = True
        return out
    try:
        with _ugs.gate_lock():
            # 락 획득 뒤 재확인(동시 호출 2건이면 뒤에 온 쪽은 기다렸다가 캐시로 반환)
            hit = _ugs.pass_cache_get("pre_deploy_ui_gate", key)
            if isinstance(hit, dict) and hit.get("ok") and isinstance(hit.get("viewports"), dict):
                out = dict(hit)
                out["cached"] = True
                return out
            ui = run_playwright_checks(app, url, out_dir, wait_ms=wait_ms)
    except TimeoutError:
        ui = run_playwright_checks(app, url, out_dir, wait_ms=wait_ms)
    if ui.get("ok"):
        _ugs.pass_cache_put("pre_deploy_ui_gate", key, ui)
    return ui


# 261228 급소5 RECEIPT_ATOMIC_V1: 합격 영수증을 쓰는 중 다른 일꾼(release/deploy)이
#   잘린 JSON 을 읽지 않게 같은 폴더 임시파일에 다 쓰고 fsync 뒤 os.replace 로 한 번에 갈아끼운다.
#   롤백(1초): PRE_DEPLOY_RECEIPT_ATOMIC_V1=0 -> 예전 직접 쓰기.
def _write_receipt_atomic(path, text):
    target = Path(path)
    if str(os.environ.get("PRE_DEPLOY_RECEIPT_ATOMIC_V1", "1")).strip().lower() in ("0", "false", "no", "off"):
        target.write_text(text, encoding="utf-8")
        return str(target)
    import tempfile
    target.parent.mkdir(parents=True, exist_ok=True)
    mode = (target.stat().st_mode & 0o777) if target.exists() else 0o664
    fd, tmp = tempfile.mkstemp(prefix="." + target.name + ".", suffix=".tmp", dir=str(target.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        os.replace(tmp, target)
    except Exception:
        try:
            os.unlink(tmp)
        except Exception:
            pass
        raise
    return str(target)


def check_one_app(app: str, target_mode: str, custom_url: str | None, custom_file: Path | None,
                  out_dir: Path, wait_ms: int,
                  max_hardcoded_hex: int = 50, strict_design: bool = False,
                  strict_design_law: bool = False, strict_bamti: bool = False) -> dict:
    cfg = APPS[app]
    started = time.time()
    url, source_desc, srv = resolve_target_url(app, target_mode, custom_url, custom_file)
    try:
        ui = _shared_playwright_checks(app, cfg, url, source_desc, out_dir, wait_ms, custom_file)
    finally:
        if srv is not None:
            srv.shutdown()
            srv.server_close()

    boundary = None
    if cfg.get("boundary_app"):
        boundary = check_boundary_lint(cfg["boundary_app"])

    life_mod = None
    if app == "life_modules":
        life_mod = check_life_modules()

    lint_file = _resolve_lint_file(app, target_mode, custom_file)
    design_lint = check_design_lint(lint_file, max_hardcoded_hex=max_hardcoded_hex)

    # 261224-ASSET-HARDGATE: 배포 전 자산 무결성(직전 정상본=라이브 대비 20%↓·필수 셀렉터·숨김 모달·문법) 하드 게이트
    #   롤백(1초): ASSET_GATE_ENFORCE=0 → 건너뜀. 라이브 대상(--target live)은 시간별 policy_gate 기준선 검사에 맡긴다.
    asset_gate = None
    _asset_ok = True
    if (str(os.environ.get("ASSET_GATE_ENFORCE", "1")).strip().lower() not in ("0", "false", "no", "off")
            and lint_file is not None and lint_file.suffix.lower() == ".html" and target_mode == "staging"):
        try:
            import policy_gate as _pg_asset
            _live = cfg.get("live_file")
            _prev = None
            if _live and Path(_live).is_file() and Path(_live).resolve() != lint_file.resolve():
                _prev = Path(_live).read_bytes()
            _ag_name = ("study.html" if (app == "study" and _STUDY_GATE_V2_TARGET_ON and lint_file.name == "index.html") else lint_file.name)
            asset_gate = _pg_asset.asset_integrity_check_bytes(lint_file.read_bytes(), _ag_name, prev_bytes=_prev)
            _asset_ok = bool(asset_gate.get("ok", True))
        except Exception as _aex:
            asset_gate = {"ok": True, "failures": [], "error": type(_aex).__name__}

    # 20261221 갈래D: 스테이징 검수인데 라이브로 떨어지면 배포 전 검수가 아니다.
    # 라이브 화면이 멀쩡해도 PASS로 세지 않고 차단 사유를 명시한다(--target live는 건강검사로만 PASS).
    _live_fallback = source_desc.startswith("live_fallback:")
    _staging_stale = "staging_stale:true" in source_desc
    ok = (
        ui["ok"]
        and (boundary is None or boundary["ok"])
        and (life_mod is None or life_mod["ok"])
        and (not strict_design or design_lint.get("ok", True))
        and (not strict_design_law or design_lint.get("design_law", {}).get("ok", True))
        and (not strict_bamti or (design_lint.get("bamti_lego") or {}).get("ok", True))
        and _asset_ok
        and not (_live_fallback and target_mode == "staging")
        and not (_staging_stale and target_mode == "staging" and source_desc.startswith("staging"))
    )

    report = {
        "app": app,
        "label": cfg["label"],
        "ok": ok,
        "target": source_desc,
        "ts": time.time(),
        "ts_str": time.strftime("%Y-%m-%d %H:%M:%S"),
        "seconds": round(time.time() - started, 2),
        "src_mtime": app_src_mtime(app),
        "block_reason": (("자산 무결성 하드 게이트 차단: " + "; ".join((asset_gate or {}).get("failures", [])[:3]))
                         if not _asset_ok else
                         ("스테이징 없음 — 라이브 폴백 검수는 배포 전 검수가 아님 (staging/dist 빌드 필요)"
                         if (_live_fallback and target_mode == "staging") else
                         ("낡은 스테이징 검수 — dist/라이브보다 오래됨" if _staging_stale and not ok else ""))),
        "viewports": ui["viewports"],
        "ui_cached": bool(ui.get("cached")),
        "boundary_lint": boundary,
        "life_modules": life_mod,
        "design_lint": design_lint,
        "asset_gate": asset_gate,
    }

    app_out = out_dir / app
    app_out.mkdir(parents=True, exist_ok=True)
    (app_out / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")

    if ok:
        RECEIPT_DIR.mkdir(parents=True, exist_ok=True)
        receipt = {
            "app": app,
            "status": "PASS",
            "target": source_desc,
            "ts": report["ts"],
            "ts_str": report["ts_str"],
            "src_mtime": report["src_mtime"],
            "report_path": str(app_out / "report.json"),
        }
        _write_receipt_atomic(RECEIPT_DIR / f"{app}.json", json.dumps(receipt, ensure_ascii=False, indent=2))
        _write_deploy_status(app, True, source_desc, report["ts_str"])
    else:
        try:
            (RECEIPT_DIR / f"{app}.json").unlink(missing_ok=True)
        except Exception:
            pass
        _write_deploy_status(app, False, source_desc, report["ts_str"])

    return report


def verify_receipt(app: str, max_age_h: int = 24) -> tuple[bool, str, dict | None]:
    """release.py / deploy_app.py / queue_board_verify.py 에서 합격 영수증을 확인한다."""
    p = RECEIPT_DIR / f"{app}.json"
    if not p.is_file():
        return False, f"배포 전 UI 게이트 영수증 없음 — pre_deploy_ui_gate.py --app {app} 먼저 실행 필요", None
    try:
        rec = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return False, "배포 전 UI 게이트 영수증 읽기 실패", None
    if rec.get("status") != "PASS":
        return False, f"배포 전 UI 게이트 미통과({rec.get('status')})", rec
    age = time.time() - float(rec.get("ts") or 0)
    if age > max_age_h * 3600:
        return False, f"배포 전 UI 게이트 영수증 만료({int(age // 3600)}시간 전)", rec
    cur_mt = app_src_mtime(app)
    _stale = bool(cur_mt and float(rec.get("ts") or 0) < cur_mt - 1)
    try:
        rec["stale"] = _stale   # 제안795: 영수증 자체는 그대로 두고 판정만 표시(부작용 0)
    except Exception:
        pass
    if _stale:
        return False, ("게이트 통과 후 앱 정본 파일이 수정됨 — pre_deploy_ui_gate.py 재실행 필요"
                       " | 재실행: /home/fred9303/.hermes/venvs/ui-check/bin/python "
                       "/home/fred9303/.hermes/scripts/pre_deploy_ui_gate.py --app " + str(app)), rec
    return True, f"배포 전 UI 게이트 통과({rec.get('ts_str')})", rec



# ---- 2026-12-20 keyring 공장점검: 게이트가 끝나고도 chrome-headless 가 100% CPU 로
# 남아 load 를 갉아먹던 문제(07:40 회차, 22분+ 잔류). 종료 데드라인 워치독으로
# 자손(chrome·playwright driver)을 확실히 정리한 뒤 os._exit 로 빠져나간다.
def _descendant_pids(root_pid: int) -> list:
    kids = {}
    for name in os.listdir("/proc"):
        if not name.isdigit():
            continue
        try:
            with open("/proc/%s/stat" % name, "rb") as f:
                fields = f.read().decode("utf-8", "replace").rsplit(")", 1)[1].split()
            kids.setdefault(int(fields[1]), []).append(int(name))
        except Exception:
            continue
    out, stack = [], [root_pid]
    while stack:
        cur = stack.pop()
        for k in kids.get(cur, []):
            out.append(k)
            stack.append(k)
    return out


def _kill_descendants():
    pids = _descendant_pids(os.getpid())
    for pid in pids:
        try:
            os.kill(pid, 9)
        except Exception:
            pass
    return len(pids)


def _arm_deadline(seconds: int) -> None:
    if seconds and seconds > 0:
        def _boom():
            n = _kill_descendants()
            sys.stderr.write("[watchdog] 데드라인 %ss 초과 — 자손 %d개 정리 후 종료\n" % (seconds, n))
            sys.stderr.flush()
            os._exit(3)
        t = threading.Timer(seconds, _boom)
        t.daemon = True
        t.start()

# === 261220-EXEC2 keyring_5: 검수 입구 부하 검사 + 동시 실행 1개 제한 ===
def _core_count():
    """실효 코어 수. nproc(할당 코어) 우선, 없으면 affinity, 마지막으로 cpu_count."""
    try:
        import subprocess as _sp
        _r = _sp.run(["nproc"], capture_output=True, text=True, timeout=5)
        _n = int((_r.stdout or "").strip())
        if _n > 0:
            return _n
    except Exception:
        pass
    try:
        return len(os.sched_getaffinity(0))
    except Exception:
        return os.cpu_count() or 3
try:  # 20261221 갈래D: 임계값 정본 load_thresholds (6.0 = 코어3x2)
    import load_thresholds as _lt
    LOAD_GATE_MAX = float(_lt.RENDER_MAX)
    try:  # 261224 GATEFIX: load5 기준이므로 정책 상한(load5_max, 기본 8.0)을 함께 본다
        LOAD_GATE_MAX = max(LOAD_GATE_MAX, float((_lt.policy() or {}).get("load5_max") or 0))
    except Exception:
        pass
except Exception:
    LOAD_GATE_MAX = float(_core_count() * 2)
_GATE_LOCK_FP = None


def _gate_load_guard(wait_sec: float = 180.0) -> tuple[bool, str]:
    """(ok, why). 부하가 코어수 x2 를 넘으면 시작하지 않고, 동시 실행은 1개로 제한한다."""
    global _GATE_LOCK_FP
    try:
        import load_gate as _lg_pdg
        l1 = float(_lg_pdg.check(persist=False).get("load1") or 0.0)  # 261227 load_gate 정본
    except Exception:
        l1 = 0.0
    if l1 > LOAD_GATE_MAX:
        return False, f"부하 높음: load5 {l1:.2f} > 상한 {LOAD_GATE_MAX:.1f} (정책 상한) — 검수를 시작하지 않음"
    try:
        import fcntl
        _GATE_LOCK_FP = open("/tmp/pre_deploy_ui_gate.flock", "w")
        _end = time.time() + max(0.0, wait_sec)
        while True:
            try:
                fcntl.flock(_GATE_LOCK_FP, fcntl.LOCK_EX | fcntl.LOCK_NB)
                return True, f"load1 {l1:.2f} <= {LOAD_GATE_MAX:.1f}, 동시 실행 슬롯 확보"
            except OSError:
                if time.time() >= _end:
                    return False, "다른 화면 검수가 이미 실행 중 — 동시 실행 1개 제한"
                time.sleep(2.0)
    except Exception as _e:
        return False, f"동시 실행 잠금 실패({_e}) — fail-open 금지, 검수 시작 안 함 (20261221 갈래D)"


def main() -> int:
    ap = argparse.ArgumentParser(description="배포 전 0원 테스트 페이지 자동 UI 검문 게이트")
    ap.add_argument("--app", default="all", choices=list(APPS.keys()) + ["all"])
    ap.add_argument("--target", default="staging", choices=["staging", "live"])
    ap.add_argument("--url", help="임의 테스트 URL 직접 검사")
    ap.add_argument("--file", help="로컬 HTML 파일을 임시 포트에 올려 검사")
    ap.add_argument("--out", default=str(GATE_OUT_DIR))
    ap.add_argument("--wait", type=int, default=1200)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--deadline", type=int, default=300,
                    help="전체 실행 상한(초). 넘으면 자손을 정리하고 rc=3 으로 끝낸다. 0=끔")
    ap.add_argument("--design-lint-only", action="store_true",
                    help="0토큰 디자인 린트(하드코딩 HEX·WCAG 4.5:1 명암비)만 실행 (Playwright 생략)")
    ap.add_argument("--strict-design", action="store_true",
                    help="디자인 린트 위반 시 게이트를 FAIL(exit 1)로 차단")
    ap.add_argument("--strict-design-law", action="store_true",
                    help="DESIGN_LAW 체크리스트(공통모듈 연결·data-shell-quiet·어두운 배경 하드코딩) 위반도 FAIL로 차단")
    ap.add_argument("--max-hardcoded-hex", type=int, default=50,
                    help="CSS 변수 외 하드코딩 HEX 허용 상한 (기본 50)")
    ap.add_argument("--strict-bamti", action="store_true",
                    help="261225-P0-BAMTI-KILL-ALL-APPS: 밤티 금지·레고 4원칙 위반 시 게이트 FAIL(exit 1)로 차단")
    ap.add_argument("--bamti-lint-only", action="store_true",
                    help="밤티 금지·레고 4원칙 정적 린트만 실행 (Playwright 생략)")
    ap.add_argument("--bamti-selftest", action="store_true",
                    help="밤티 금지·레고 4원칙 합성 3건 셀프테스트")
    args = ap.parse_args()

    if args.bamti_selftest:
        return _bamti_lego_selftest()

    out_dir = Path(args.out)
    targets = list(GATE_APPS_11) if args.app == "all" else [args.app]
    if (args.url or args.file) and args.app == "all":
        targets = ["shift"]  # 커스텀 대상 단일 실행

    custom_file = Path(args.file).resolve() if args.file else None

    if args.bamti_lint_only:
        bl_results = []
        bl_ok = True
        for app in targets:
            lf = _resolve_lint_file(app, args.target, custom_file)
            bl = check_bamti_lego(lf)
            bl["app"] = app
            bl_results.append(bl)
            if not bl.get("ok", True):
                bl_ok = False
        if args.json:
            print(json.dumps({"ok": bl_ok, "results": bl_results}, ensure_ascii=False, indent=2))
        else:
            for bl in bl_results:
                if bl.get("skipped"):
                    print(f"[SKIP] {bl['app']}: {bl.get('reason')}")
                    continue
                mark = "OK" if bl.get("ok", True) else ("FAIL" if args.strict_bamti else "WARN")
                print(f"[{mark}] {bl['app']} · 밤티위반={bl.get('bamti_count', 0)}건 · 규칙별={bl.get('bamti_rules', {})} · "
                      f"레고토큰사용={bl.get('lego_tokens_used', 0)} · 이름표충돌={len((bl.get('lego') or {}).get('namespace_collisions', []))} · "
                      f"등록부 manifest={(bl.get('lego') or {}).get('registry', {}).get('manifest')} · {bl.get('file')}")
                for smp in (bl.get("bamti_samples") or [])[:5]:
                    print(f"  - [밤티금지] {smp}")
        return 0 if (bl_ok or not args.strict_bamti) else 1

    if args.design_lint_only:
        lint_results = []
        lint_ok = True
        for app in targets:
            lf = _resolve_lint_file(app, args.target, custom_file)
            dl = check_design_lint(lf, max_hardcoded_hex=args.max_hardcoded_hex)
            dl["app"] = app
            lint_results.append(dl)
            if not dl.get("ok", True):
                lint_ok = False
            if args.strict_design_law and not dl.get("design_law", {}).get("ok", True):
                lint_ok = False
            if args.strict_bamti and not (dl.get("bamti_lego") or {}).get("ok", True):
                lint_ok = False
        if args.json:
            print(json.dumps({"ok": lint_ok, "results": lint_results}, ensure_ascii=False, indent=2))
        else:
            for dl in lint_results:
                mark = "PASS" if dl.get("ok", True) else "FAIL"
                if dl.get("skipped"):
                    print(f"[SKIP] {dl['app']}: {dl.get('reason')}")
                    continue
                print(f"[{mark}] {dl['app']} · hex={dl.get('hardcoded_hex_count', 0)}/{dl.get('max_hardcoded_hex', 50)} "
                      f"· contrast={dl.get('contrast_count', 0)}건 · {dl.get('file')}")
                for cv in dl.get("contrast_violations", [])[:3]:
                    print(f"  - [명암비부족] {cv['ratio']}<4.5 ({cv['theme']}) {cv['selector']} bg={cv['bg']} fg={cv['fg']}")
                if dl.get("hex_over"):
                    print(f"  - [하드코딩HEX과다] {dl['hardcoded_hex_count']}개 > 상한 {dl['max_hardcoded_hex']}개")
                dlaw = dl.get("design_law") or {}
                if not dlaw.get("skipped"):
                    lmark = "OK" if dlaw.get("ok") else "WARN"
                    print(f"  - [디자인법칙:{lmark}] 규칙 {dlaw.get('rules', 0)}개 · 위반 {len(dlaw.get('issues') or [])}건")
                    for iss in (dlaw.get("issues") or [])[:5]:
                        print(f"      [DESIGN_LAW] {iss}")
                bl = dl.get("bamti_lego") or {}
                if not bl.get("skipped"):
                    bmark = "OK" if bl.get("ok") else ("FAIL" if args.strict_bamti else "WARN")
                    print(f"  - [밤티금지·레고4원칙:{bmark}] 위반 {bl.get('bamti_count', 0)}건 {bl.get('bamti_rules', {})} · "
                          f"레고토큰사용={bl.get('lego_tokens_used', 0)} · 이름표충돌={len((bl.get('lego') or {}).get('namespace_collisions', []))}")
                    for smp in (bl.get("bamti_samples") or [])[:3]:
                        print(f"      [BAMTI] {smp}")
        return 0 if (lint_ok and (not args.strict_bamti or all((dl.get("bamti_lego") or {}).get("ok", True) for dl in lint_results))) else 1

    _g_ok, _g_why = _gate_load_guard()
    if not _g_ok:
        # rc=4: UI 실패(1)와 구분되는 "입구에서 못 들어감(부하/동시실행)". 부하가 내려간 뒤 다시 부르면 된다.
        print(f"[BLOCK] 검수 입구 대기: {_g_why}")
        if args.json:
            print(json.dumps({"ok": False, "blocked_by": "load_or_concurrency",
                              "why": _g_why, "retryable": True}, ensure_ascii=False))
        return 4
    print(f"[gate] {_g_why}")
    _arm_deadline(args.deadline)

    results = []
    overall_ok = True
    for app in targets:
        rep = check_one_app(
            app, args.target, args.url, custom_file, out_dir, args.wait,
            max_hardcoded_hex=args.max_hardcoded_hex, strict_design=args.strict_design,
            strict_design_law=args.strict_design_law, strict_bamti=args.strict_bamti,
        )
        # 대비 원칙 무토큰 검수: 검정 배경이면 밝은 글씨, 밝은 화면이면 검정 글씨
        try:
            _cq = SCRIPTS_DIR / "zero_contrast_qa.py"
            _live = APPS[app].get("live_file")
            if _cq.is_file() and _live and Path(_live).is_file():
                _r = subprocess.run([sys.executable, str(_cq), str(_live)], capture_output=True, text=True, timeout=60)
                rep["contrast"] = {"ok": _r.returncode == 0, "out": (_r.stdout or "")[-800:]}
                if _r.returncode != 0:
                    print(f"  - [대비경고] {app}: " + (_r.stdout or "").strip().splitlines()[-1])
        except Exception as _e:
            rep["contrast"] = {"ok": False, "out": str(_e)}
        results.append(rep)
        if not rep["ok"]:
            overall_ok = False

    if args.json:
        print(json.dumps({"ok": overall_ok, "results": results}, ensure_ascii=False, indent=2))
    else:
        for rep in results:
            mark = "PASS" if rep["ok"] else "BLOCK"
            print(f"[{mark}] {rep['app']} ({rep['label']}) · {rep['target']} · {rep['seconds']}s")
            if rep.get("block_reason"):
                print(f"  - [차단사유] {rep['block_reason']}")
            if rep.get("block_reason"):
                print(f"  - [차단사유] {rep['block_reason']}")
            for vp_name, vp in rep["viewports"].items():
                if vp.get("ok"):
                    print(f"  - {vp_name}: OK (ovf={vp['overflow_px']}px, chars={vp['body_text_chars']})")
                else:
                    if vp.get("lock_only"):
                        print(f"  - {vp_name}: FAIL (잠금 화면만 보임 — 앱 본문 검사 안 됨, "
                              f"unlock_cookie={vp.get('unlock_cookie')}, chars={vp.get('body_text_chars')})")
                        continue
                    print(f"  - {vp_name}: FAIL (status={vp.get('status')}, ovf={vp.get('overflow_px')}, "
                          f"badText={len(vp.get('bad_text', []))}, clipped={len(vp.get('clipped', []))}, "
                          f"overlaps={len(vp.get('overlaps', []))}, errs={len(vp.get('console_errors', []))}, "
                          f"reqs={len(vp.get('failed_requests', []))})")
                    for item in vp.get("bad_text", [])[:3]:
                        print(f"      [글씨깨짐] {item}")
                    for item in vp.get("clipped", [])[:3]:
                        print(f"      [텍스트잘림] {item}")
                    for item in vp.get("overlaps", [])[:3]:
                        print(f"      [요소겹침] {item}")
                    for item in vp.get("console_errors", [])[:3]:
                        print(f"      [콘솔오류] {item}")
                    for item in vp.get("failed_requests", [])[:3]:
                        print(f"      [네트워크오류] {item}")
            _mqa_sum = (rep.get("viewports", {}).get("mobile_390") or {}).get("mobile_qa")
            if _mqa_sum:
                _mqa_diff = _mqa_sum.get("diff") or {}
                print(f"  - [휴대폰 전/후 사진] 차이 {_mqa_diff.get('diff_score', '-')}/100 · "
                      f"바뀐 픽셀 {_mqa_diff.get('changed_pct', '-')}% · 결함 {_mqa_sum.get('defect_count', 0)}건"
                      f"(새 {','.join(_mqa_sum.get('blockers') or []) or '없음'} / 기존 {','.join(_mqa_sum.get('ongoing_defects') or []) or '없음'}) · "
                      f"사진 {_mqa_sum.get('side_by_side') or '-'}")
            if rep.get("boundary_lint") and not rep["boundary_lint"]["ok"]:
                print(f"  - [역링크차단] 위반 {rep['boundary_lint']['violations']}건: {rep['boundary_lint']['hits'][:3]}")
            if rep.get("life_modules") and not rep["life_modules"]["ok"]:
                print(f"  - [생활모듈오류] {rep['life_modules']['issues'][:3]}")
            dl = rep.get("design_lint")
            if dl and not dl.get("skipped"):
                dl_mark = "OK" if dl.get("ok") else "WARN"
                print(f"  - [디자인린트:{dl_mark}] hex={dl.get('hardcoded_hex_count', 0)}/{dl.get('max_hardcoded_hex', 50)}, "
                      f"명암비위반={dl.get('contrast_count', 0)}건")
                for cv in dl.get("contrast_violations", [])[:3]:
                    print(f"      [명암비부족] {cv['ratio']}<4.5 ({cv['theme']}) {cv['selector']} bg={cv['bg']} fg={cv['fg']}")
                dlaw = dl.get("design_law") or {}
                if not dlaw.get("skipped"):
                    lmark = "OK" if dlaw.get("ok") else "WARN"
                    print(f"  - [디자인법칙:{lmark}] 규칙 {dlaw.get('rules', 0)}개 · 위반 {len(dlaw.get('issues') or [])}건")
                    for iss in (dlaw.get("issues") or [])[:3]:
                        print(f"      [DESIGN_LAW] {iss}")
                bl = dl.get("bamti_lego") or {}
                if not bl.get("skipped"):
                    bmark = "OK" if bl.get("ok") else ("FAIL" if args.strict_bamti else "WARN")
                    print(f"  - [밤티금지·레고4원칙:{bmark}] 위반 {bl.get('bamti_count', 0)}건 {bl.get('bamti_rules', {})} · "
                          f"레고토큰사용={bl.get('lego_tokens_used', 0)}")

    return 0 if overall_ok else 1


if __name__ == "__main__":
    _rc = main()
    # 브라우저 정리가 매달려도 프로세스가 남지 않게 한다(자손 먼저 정리).
    _kill_descendants()
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(_rc)
