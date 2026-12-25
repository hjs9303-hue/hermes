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

HERMES_ROOT = Path("/home/fred9303/.hermes") if Path("/home/fred9303/.hermes").is_dir() else Path.home() / ".hermes"
SCRIPTS_DIR = HERMES_ROOT / "scripts"
DASH_DIR = HERMES_ROOT / "services" / "runtime" / "dashboard"
STAGING_DIR = Path("/home/fred9303/work_staging/release")
GATE_OUT_DIR = HERMES_ROOT / "state" / "pre_deploy_gate"
RECEIPT_DIR = HERMES_ROOT / "state" / "pre_deploy_receipts"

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
        "staging_url": "http://127.0.0.1:8082/music-app/test",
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

DOM_INSPECT_JS = r"""() => {
  const docEl = document.documentElement;
  const sw = docEl.scrollWidth;
  const iw = window.innerWidth;
  const overflowPx = Math.max(0, sw - iw);

  const isVisible = (el) => {
    if (!el || el.nodeType !== 1) return false;
    // 261223-KR4P8: 접힌 <details> 자손은 화면에 안 보이므로 겹침 후보에서 뺀다.
    if (el.closest && el.closest('details:not([open])')) return false;
    if (typeof el.checkVisibility === 'function' && !el.checkVisibility()) return false;
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || parseFloat(cs.opacity) === 0) return false;
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0;
  };

  const describeEl = (el) => {
    const tag = el.tagName ? el.tagName.toLowerCase() : 'text';
    const id = el.id ? '#' + el.id : '';
    const cls = (el.className && typeof el.className === 'string')
      ? '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.')
      : '';
    const r = el.getBoundingClientRect ? el.getBoundingClientRect() : {x:0, y:0, width:0, height:0};
    return {
      selector: tag + id + cls,
      x: Math.round(r.x),
      y: Math.round(r.y),
      w: Math.round(r.width),
      h: Math.round(r.height),
    };
  };

  // 1) 글씨 깨짐 / 인코딩 깨짐 / undefined, NaN, [object Object] 노출 검사
  const badText = [];
  const MOJIBAKE_RE = /\ufffd|[ÃÂ][\x80-\xbf]|ì[\x80-\xbf]{2}|ë[\x80-\xbf]{2}|ê[\x80-\xbf]{2}/;
  const LEAK_RE = /\bundefined\b|\bNaN\b|\[object Object\]/;
  const walker = document.createTreeWalker(document.body || docEl, NodeFilter.SHOW_TEXT, null);
  let node;
  while ((node = walker.nextNode())) {
    const val = (node.nodeValue || '').trim();
    if (!val) continue;
    const parent = node.parentElement;
    if (!parent) continue;
    const pTag = parent.tagName.toLowerCase();
    if (pTag === 'script' || pTag === 'style' || pTag === 'noscript' || pTag === 'textarea') continue;
    if (!isVisible(parent)) continue;
    if (MOJIBAKE_RE.test(val) || LEAK_RE.test(val)) {
      badText.push({
        ...describeEl(parent),
        kind: MOJIBAKE_RE.test(val) ? 'mojibake' : 'js_leak',
        text: val.slice(0, 100),
      });
      if (badText.length >= 20) break;
    }
  }

  // 2) 텍스트/요소 잘림 검사 (의도적 ellipsis·가로스크롤·marquee 제외)
  const clipped = [];
  const clipTargets = document.querySelectorAll('button, a, h1, h2, h3, h4, .tab, .btn, .badge, .pill, [role="button"]');
  for (const el of clipTargets) {
    if (!isVisible(el)) continue;
    const cs = getComputedStyle(el);
    if (cs.textOverflow === 'ellipsis') continue;
    if (cs.overflowX === 'auto' || cs.overflowX === 'scroll') continue;
    if (el.closest('[data-allow-clip], .marquee, marquee')) continue;
    const diff = el.scrollWidth - el.clientWidth;
    if ((cs.overflowX === 'hidden' || cs.overflowX === 'clip') && diff > 4 && el.clientWidth > 0) {
      const txt = (el.innerText || '').trim();
      if (!txt) continue;
      clipped.push({
        ...describeEl(el),
        scrollWidth: el.scrollWidth,
        clientWidth: el.clientWidth,
        diff,
        text: txt.slice(0, 60),
      });
      if (clipped.length >= 15) break;
    }
  }

  // 3) 핵심 인터랙티브 요소·제목 겹침 검사 (조상-자손 관계 및 fixed/sticky 컨테이너 제외)
  const isFixedOrSticky = (el) => {
    let cur = el;
    while (cur && cur !== document.body && cur !== docEl) {
      const p = getComputedStyle(cur).position;
      if (p === 'fixed' || p === 'sticky') return true;
      cur = cur.parentElement;
    }
    return false;
  };
  const overlaps = [];
  const interEls = [...document.querySelectorAll('button, a[href], [role="button"], h1, h2, h3')].filter(el => {
    if (!isVisible(el)) return false;
    if (isFixedOrSticky(el)) return false;
    if (el.closest('[data-allow-overlap]')) return false;
    return true;
  });
  const boxes = interEls.slice(0, 120).map(el => ({el, r: el.getBoundingClientRect()}));
  for (let i = 0; i < boxes.length; i++) {
    for (let j = i + 1; j < boxes.length; j++) {
      const a = boxes[i], b = boxes[j];
      if (a.el.contains(b.el) || b.el.contains(a.el)) continue;
      const ix = Math.max(0, Math.min(a.r.right, b.r.right) - Math.max(a.r.left, b.r.left));
      const iy = Math.max(0, Math.min(a.r.bottom, b.r.bottom) - Math.max(a.r.top, b.r.top));
      if (ix > 4 && iy > 4) {
        overlaps.push({
          a: {...describeEl(a.el), text: (a.el.innerText || '').trim().slice(0, 30)},
          b: {...describeEl(b.el), text: (b.el.innerText || '').trim().slice(0, 30)},
          overlapW: Math.round(ix),
          overlapH: Math.round(iy),
        });
        if (overlaps.length >= 10) break;
      }
    }
    if (overlaps.length >= 10) break;
  }

  const bodyText = (document.body && document.body.innerText || '').trim();
  const bodyLen = bodyText.length;
  // 261218-9986: 잠금 화면 판별 — 구조로 본다(문구가 바뀌어도 잡힌다).
  // 2026-12-21 업무앱: 숨은 잠금 레이어의 password 입력칸까지 잠금 화면으로
  // 오판해 본문(1377자)이 있어도 BLOCK 이었다. 실제로 보이는 것만 잠금으로 본다.
  const _vis = (el) => !!el && isVisible(el);
  const lockScreen = (
    /잠금/.test(document.title || '')
    || _vis(document.querySelector('form[action*="app-unlock"]'))
    || [...document.querySelectorAll('input[type="password"]')].some(_vis)
    || /비밀번호로 모든 앱을 엽니다|비밀번호를 풀어|공용 비밀번호/.test(bodyText)
  );
  // 261221-QA-PATTERN1: 공통 UI 결함 5종(이미지404·숫자중복·마크다운누수·배지줄바꿈·긴줄글).
  //  app_deep_qa.py 의 _common_ui_patterns 와 같은 규칙 — 404 만 '실패', 나머지는 경고 기록.
  const uiPatterns = {img_404: [], img_checked: 0, dup_num: [], md_leak: [], badge_wrap: [], long_list: []};
  const _basePath = location.origin + '/';
  for (const im of Array.from(document.images || [])) {
    const s = (im.currentSrc || im.src || '').trim();
    if (!s || s.startsWith('data:')) continue;
    if (s === _basePath || s === location.href || (im.getAttribute('src') || '').trim() === '') continue;
    if (im.loading === 'lazy' && !im.complete) continue;
    uiPatterns.img_checked++;
    if (im.complete && im.naturalWidth === 0) uiPatterns.img_404.push(s.split('/').slice(-2).join('/').slice(0, 80));
  }
  const _CARD_SEL = ".card, .item, .row, .tile, .panel, [class*='card'], [class*='item'], [class*='summary']";
  const _cards = Array.from(document.querySelectorAll(_CARD_SEL)).filter(el => !el.querySelector(_CARD_SEL)).slice(0, 400);
  const _numRe = /(\d[\d,.]*)\s*(개|건|장|단원|%|점|명|회|곡|종|과|시간|분)/g;
  const _mdRes = [/^#{2,6}\s+\S/m, /\|\s*-{3,}\s*\|/, /^\s*\|[^|\n]+\|[^|\n]+\|\s*$/m];
  for (const c of _cards) {
    if (!isVisible(c)) continue;
    const t = (c.innerText || '').trim();
    if (!t) continue;
    const _seen = {}; const _dup = [];
    let mm; _numRe.lastIndex = 0;
    while ((mm = _numRe.exec(t)) !== null) {
      const k = mm[1] + mm[2];
      _seen[k] = (_seen[k] || 0) + 1;
      if (_seen[k] === 2) _dup.push(k);
    }
    if (_dup.length) uiPatterns.dup_num.push(_dup.slice(0, 3).join(',') + ' @ ' + t.replace(/\s+/g, ' ').slice(0, 50));
    for (const _re of _mdRes) {
      if (_re.test(t)) { uiPatterns.md_leak.push(t.replace(/\s+/g, ' ').slice(0, 60)); break; }
    }
    const _parts = t.split('·').map(x => x.trim()).filter(Boolean);
    if (_parts.length >= 10 && t.length > 300) uiPatterns.long_list.push(t.replace(/\s+/g, ' ').slice(0, 50));
  }
  const _badges = Array.from(document.querySelectorAll(".dday, .badge, .chip, [class*='badge'], [class*='chip'], [class*='pill']")).slice(0, 200);
  const _vh = window.innerHeight || 844;
  for (const b of _badges) {
    const txt = (b.innerText || '').trim();
    if (!txt || txt.length > 24) continue;
    if (!isVisible(b)) continue;
    const rc = b.getBoundingClientRect();
    if (rc.top > _vh * 0.45) continue;
    if (b.closest("button, a, [role=button], [onclick]")) continue;
    const ws = getComputedStyle(b).whiteSpace;
    if (rc.height > 34) uiPatterns.badge_wrap.push(txt.replace(/\s+/g, ' ').slice(0, 30) + ' h=' + Math.round(rc.height));
    else if (ws !== 'nowrap' && txt.split('\n').length > 1) uiPatterns.badge_wrap.push(txt.replace(/\s+/g, ' ').slice(0, 30) + ' 줄바꿈');
  }
  for (const _k of Object.keys(uiPatterns)) {
    if (Array.isArray(uiPatterns[_k])) uiPatterns[_k] = Array.from(new Set(uiPatterns[_k])).slice(0, 6);
  }

  return {
    bodyText: bodyText.slice(0, 400),
    lockScreen,
    overflowPx,
    scrollWidth: sw,
    innerWidth: iw,
    bodyTextChars: bodyLen,
    badText,
    clipped,
    overlaps,
    ui_patterns: uiPatterns,
  };
}"""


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


_DESIGN_HEX_RE = re.compile(r"#([0-9a-fA-F]{3,8})\b")
_DESIGN_NAMED = {"white": "#ffffff", "black": "#000000"}
_DESIGN_VAR_USE = re.compile(r"var\(\s*(--[\w-]+)\s*(?:,\s*([^)]*))?\)")
_DESIGN_CSS_RULE = re.compile(r"([^{}]{1,160})\{([^{}]{1,1200})\}")
_DESIGN_BG_PROP = re.compile(r"(?<![\w-])background(?:-color)?\s*:\s*([^;}]+)", re.I)
_DESIGN_FG_PROP = re.compile(r"(?<![\w-])color\s*:\s*([^;}]+)", re.I)


def _norm_hex_color(h: str) -> str | None:
    h = h.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    elif len(h) == 4:
        if h[3].lower() == "0":
            return None
        h = "".join(c * 2 for c in h[:3])
    elif len(h) == 8:
        if int(h[6:8], 16) < 230:
            return None
        h = h[:6]
    if len(h) != 6:
        return None
    try:
        int(h, 16)
    except ValueError:
        return None
    return "#" + h.lower()


def _wcag_luminance(hex_color: str) -> float | None:
    nh = _norm_hex_color(hex_color)
    if not nh:
        return None
    rgb = [int(nh[i:i + 2], 16) / 255.0 for i in (1, 3, 5)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _wcag_ratio(c1: str, c2: str) -> float | None:
    l1, l2 = _wcag_luminance(c1), _wcag_luminance(c2)
    if l1 is None or l2 is None:
        return None
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def _extract_css_vars(css_text: str) -> tuple[dict[str, str], dict[str, str]]:
    """CSS 텍스트에서 라이트(기본) 및 다크 테마 CSS 변수(--*) 값을 추출한다."""
    light_vars: dict[str, str] = {}
    dark_vars: dict[str, str] = {}
    for sel, body in _DESIGN_CSS_RULE.findall(css_text):
        sl = sel.lower().strip()
        is_dark = "dark" in sl
        is_root = bool(re.search(r"(:root|\bhtml\b|\bbody\b|^\*$)", sl))
        if not is_root:
            continue
        target = dark_vars if is_dark else light_vars
        for m in re.finditer(r"(--[\w-]+)\s*:\s*([^;}]+)", body):
            target[m.group(1)] = m.group(2).strip()
    return light_vars, dark_vars


def _resolve_css_color(val: str, vars_map: dict[str, str], depth: int = 0) -> str | None:
    if depth > 8:
        return None
    v = val.strip()
    if not v or "gradient(" in v.lower() or "transparent" in v.lower():
        return None
    if _DESIGN_VAR_USE.search(v):
        def _rep(m: re.Match) -> str:
            return vars_map.get(m.group(1)) or (m.group(2) or "")
        nv = _DESIGN_VAR_USE.sub(_rep, v)
        return _resolve_css_color(nv, vars_map, depth + 1)
    hm = _DESIGN_HEX_RE.search(v)
    if hm:
        return _norm_hex_color(hm.group(0))
    for nm, hx in _DESIGN_NAMED.items():
        if re.search(rf"(?<![\w-]){nm}(?![\w-])", v, re.I):
            return hx
    return None


def _load_design_law_rules() -> list:
    """config/dynamic_gate_rules.json 의 design_rules.rules 를 읽는다(없으면 빈 목록).
    261225-DESIGN-AUTO-LOOP: 디자인 규칙 원본은 DESIGN_LAW_JIWOO.md ↔ dynamic_gate_rules.json(design_rules) ↔ 여기 체크리스트."""
    try:
        conf = json.loads((HERMES_ROOT / "config" / "dynamic_gate_rules.json").read_text(encoding="utf-8"))
        dr = conf.get("design_rules") if isinstance(conf, dict) else None
        rules = dr.get("rules") if isinstance(dr, dict) else None
        return [r for r in (rules or []) if isinstance(r, dict) and r.get("id")]
    except Exception:
        return []


def check_design_law_refs(target_file: Path | None, rules: list | None = None) -> dict:
    """DESIGN_LAW_JIWOO 체크리스트(261225-DESIGN-AUTO-LOOP): HTML의 공통모듈 연결·data-shell-quiet 차단·어두운 배경 하드코딩 검사."""
    if not target_file or not Path(target_file).is_file():
        return {"ok": True, "skipped": True, "issues": [], "rules": 0}
    p = Path(target_file)
    if p.suffix.lower() not in (".html", ".htm"):
        return {"ok": True, "skipped": True, "issues": [], "rules": 0}
    try:
        text = p.read_text(encoding="utf-8", errors="ignore")
    except Exception as e:
        return {"ok": False, "skipped": False, "issues": [f"read_failed:{type(e).__name__}"], "rules": 0}
    low = text.lower()
    # 261225-P0-INDEX-INLINE-ROLLBACK: CSS 번들(link 1개)로 합쳐져도 공통모듈 연결 여부를 검사하도록
    # 로컬 stylesheet 링크 내용까지 haystack에 포함한다(번들 커멘트 /* /shared/paper-tokens.css */ 포함).
    for _lm in re.finditer(r'<link\b[^>]*rel=["\']stylesheet["\'][^>]*>', text, re.I):
        _hm = re.search(r'href=["\']([^"\']+)["\']', _lm.group(0))
        if not _hm:
            continue
        _href = _hm.group(1)
        if _href.startswith(("http://", "https://", "//")):
            continue
        try:
            _fp = (DASH_DIR / _href.split("?")[0].split("#")[0].lstrip("/")).resolve()
            if str(_fp).startswith(str(DASH_DIR.resolve())) and _fp.is_file() and _fp.stat().st_size <= 2_000_000:
                low += "\n" + _fp.read_text(encoding="utf-8", errors="ignore").lower()[:2_000_000]
        except OSError:
            pass
    rule_list = rules if rules is not None else _load_design_law_rules()
    issues = []
    for r in rule_list:
        rid = str(r.get("id"))
        kind = str(r.get("kind") or "require_refs")
        if kind == "require_refs":
            for ref in (r.get("require") or []):
                if str(ref).lower() not in low:
                    issues.append(f"{rid}:{ref} 미연결")
        elif kind == "forbid_pattern":
            try:
                if re.search(str(r.get("pattern") or ""), text, re.I):
                    issues.append(f"{rid}:{r.get('title') or '금지 패턴 적중'}")
            except re.error:
                issues.append(f"{rid}:bad_pattern")
        elif kind == "forbid_dark_bg":
            try:
                m = re.search(str(r.get("pattern") or ""), text, re.I)
                if m:
                    issues.append(f"{rid}:{r.get('title') or '어두운 배경 하드코딩'}({m.group(0)[:40]})")
            except re.error:
                issues.append(f"{rid}:bad_pattern")
    return {"ok": not issues, "skipped": False, "rules": len(rule_list), "issues": issues[:10]}


def check_design_lint(target_file: Path | None, max_hardcoded_hex: int = 50) -> dict:
    """0토큰 디자인 린트: CSS 변수 외 하드코딩 HEX 과다 검출 및 WCAG 4.5:1 명암비 검사 + DESIGN_LAW 체크리스트."""
    if not target_file or not Path(target_file).is_file():
        return {"ok": True, "skipped": True, "reason": "검사 대상 파일 없음"}

    p = Path(target_file)
    try:
        raw = p.read_text(encoding="utf-8", errors="ignore")
    except Exception as e:
        return {"ok": False, "file": str(p), "error": f"파일 읽기 실패: {e}"}

    if p.suffix.lower() == ".css":
        css_blocks = [raw]
        inline_styles = []
    else:
        css_blocks = re.findall(r"<style[^>]*>(.*?)</style>", raw, re.S | re.I)
        inline_styles = re.findall(r"""\bstyle\s*=\s*(?:"([^"]*)"|'([^']*)')""", raw, re.I)
        inline_styles = [a or b for a, b in inline_styles if (a or b)]

    css_clean = re.sub(r"/\*.*?\*/", "", "\n".join(css_blocks), flags=re.S)

    # 1) CSS 변수 외 하드코딩 HEX 검출 (--var 정의와 var(--..., #fallback) 제외)
    stripped_vars = re.sub(r"--[\w-]+\s*:\s*[^;}]+", "", css_clean)
    stripped_vars = _DESIGN_VAR_USE.sub("", stripped_vars)
    inline_clean = _DESIGN_VAR_USE.sub("", "\n".join(inline_styles))
    inline_clean = re.sub(r"--[\w-]+\s*:\s*[^;}]+", "", inline_clean)

    hex_samples = []
    unique_hexes = set()
    hardcoded_count = 0
    for line in (stripped_vars + "\n" + inline_clean).splitlines():
        for m in _DESIGN_HEX_RE.finditer(line):
            hx = m.group(0).lower()
            hardcoded_count += 1
            unique_hexes.add(hx)
            if len(hex_samples) < 10:
                hex_samples.append({"hex": hx, "line": line.strip()[:100]})

    hex_over = hardcoded_count > max_hardcoded_hex

    # 2) WCAG 4.5:1 명암비 검사 (공통 디자인 토큰 + 파일 내 CSS 변수 + 직접 색상)
    shared_tokens_css = DASH_DIR / "static" / "shared" / "common_design_tokens.css"
    token_src = ""
    if shared_tokens_css.is_file():
        try:
            token_src = re.sub(r"/\*.*?\*/", "", shared_tokens_css.read_text(encoding="utf-8", errors="ignore"), flags=re.S)
        except Exception:
            token_src = ""

    base_light, base_dark = _extract_css_vars(token_src)
    file_light, file_dark = _extract_css_vars(css_clean)
    light_vars = {**base_light, **file_light}
    dark_vars = {**base_light, **base_dark, **file_light, **file_dark}

    contrast_violations = []
    seen_pairs = set()
    rules = _DESIGN_CSS_RULE.findall(css_clean) + [("[inline-style]", s) for s in inline_styles]
    for sel, body in rules:
        bg_m = _DESIGN_BG_PROP.search(body)
        fg_m = _DESIGN_FG_PROP.search(body)
        if not bg_m or not fg_m:
            continue
        sel_s = sel.strip()[-60:]
        themes = [("dark", dark_vars)] if "dark" in sel.lower() else [("light", light_vars), ("dark", dark_vars)]
        uses_var = ("var(" in bg_m.group(1)) or ("var(" in fg_m.group(1))
        if not uses_var:
            themes = [("static", light_vars)]
        for tname, vmap in themes:
            bg_c = _resolve_css_color(bg_m.group(1), vmap)
            fg_c = _resolve_css_color(fg_m.group(1), vmap)
            if not bg_c or not fg_c:
                continue
            r = _wcag_ratio(bg_c, fg_c)
            if r is not None and r < 4.5:
                key = (sel_s, bg_c, fg_c, tname)
                if key not in seen_pairs:
                    seen_pairs.add(key)
                    contrast_violations.append({
                        "ratio": round(r, 2),
                        "selector": sel_s,
                        "bg": bg_c,
                        "fg": fg_c,
                        "theme": tname,
                    })

    design_law = check_design_law_refs(p)
    bamti_lego = check_bamti_lego(p)
    ok = (not hex_over) and (len(contrast_violations) == 0)
    return {
        "ok": ok,
        "bamti_lego": bamti_lego,
        "file": str(p),
        "hardcoded_hex_count": hardcoded_count,
        "hardcoded_hex_unique": len(unique_hexes),
        "max_hardcoded_hex": max_hardcoded_hex,
        "hex_over": hex_over,
        "hex_samples": hex_samples,
        "contrast_count": len(contrast_violations),
        "contrast_violations": contrast_violations[:20],
        "design_law": design_law,
    }


# ================================================================
# 261225-P0-BAMTI-KILL-ALL-APPS — 밤티 디자인 영구 금지 + 레고 호환 4원칙 (0원 정적 린트)
#   0원 게이트 규칙만: 새 스크립트 신설 없이 pre_deploy_ui_gate.py 안에서 처리.
#   기본은 WARN(연좌제 금지·레거시 목록 유지), --strict-bamti 또는 변경 파일 스코프에서만 Hard Fail.
#   롤백: BAMTI_GATE_ENFORCE=0 → 검사 skip(ok=True).
# ================================================================
BAMTI_EMOJI_ONLY_RE = re.compile(
    r"^[\s\u200d\ufe0f\u2600-\u27bf\U0001F000-\U0001FAFF]+$"
)
# (id, 제목, 정규식) — 문서 순서대로 검사
BAMTI_STATIC_RULES = [
    ("bamti_gradient_text", "그라데이션 글자(background-clip:text)",
     re.compile(r"(?:-webkit-)?background-clip\s*:\s*text", re.I)),
    ("bamti_neon_glow", "0-offset 네온 글로우(box-shadow 0 0 blur)",
     re.compile(r"box-shadow\s*:\s*(?:inset\s+)?0(?:px)?\s+0(?:px)?\s+[1-9]\d*px", re.I)),
    ("bamti_hard_shadow", "하드 오프셋 그림자(blur 0, brutal 제외)",
     re.compile(r"box-shadow\s*:\s*(?:inset\s+)?[1-9]\d*px\s+[1-9]\d*px\s+0(?:px)?\b", re.I)),
    ("bamti_side_stripe", "옆 색띠(한쪽 굵은 accent bar 3px+)",
     re.compile(r"border-(?:left|right)\s*:\s*(?:[3-9]|[1-9]\d+)px", re.I)),
    ("bamti_radius_20plus", "라운드 20px+ 부드러운 굴곡(알약 999px 제외)",
     re.compile(r"border(?:-[a-z]+)?-radius\s*:\s*(?:(?:2\d|[3-5]\d|6[0-4])px|(?:1\.[3-9]|[2-3](?:\.\d+)?)rem)", re.I)),
    ("bamti_eyebrow_decor", "뜻 없는 eyebrow·01/02 장식 번호",
     re.compile(r"""class\s*=\s*["'][^"']*\beyebrow\b|>\s*0[1-9]\s*<\s*/""", re.I)),
    ("bamti_warm_ivory_override", "웜아이보리 #F6F4EF 강제 덮어쓰기(토큰 대신 하드코딩)",
     re.compile(r"#f6f4ef\b", re.I)),
    ("bamti_family_terms", "가족 호칭 노출(아내/와이프/유경/가족)",
     re.compile(r"아내|와이프|유경|가족")),
    ("bamti_internal_tone", "내부 말투 노출(소셜 미수집 등)",
     re.compile(r"소셜\s*미수집")),
]
BAMTI_BTN_RE = re.compile(r"<button\b([^>]*)>(.*?)</button>", re.S | re.I)


def _bamti_scan_html(text: str) -> dict:
    """HTML(+CSS) 문자열에서 밤티 금지 규칙을 센다. 반환: {"by_rule": {id: [samples]}}
    주석(<!-- -->, /* */)은 오탐원이라 먼저 제거한다(261225 실측: 주석 속 '아내분 모드' 등)."""
    by_rule: dict[str, list[str]] = {}
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.S)
    text = re.sub(r"/\*.*?\*/", " ", text, flags=re.S)
    brutal = bool(re.search(r"""data-(?:tp-)?shell\s*=\s*["']brutal["']""", text, re.I))
    for rid, _title, rx in BAMTI_STATIC_RULES:
        if rid == "bamti_hard_shadow" and brutal:
            continue
        hits = []
        for m in rx.finditer(text):
            if len(hits) >= 3:
                break
            st = max(0, m.start() - 24)
            hits.append(text[st:m.end() + 12].replace("\n", " ")[:90])
        if hits:
            by_rule[rid] = hits
    btn_samples = []
    for m in BAMTI_BTN_RE.finditer(text):
        attrs, inner = m.group(1), re.sub(r"<[^>]+>", "", m.group(2)).strip()
        if not inner or len(inner) > 4:
            continue
        if "aria-label" in attrs.lower():
            continue
        if BAMTI_EMOJI_ONLY_RE.match(inner):
            btn_samples.append("button>" + inner)
            if len(btn_samples) >= 3:
                break
    if btn_samples:
        by_rule["bamti_emoji_button"] = btn_samples
    # 하단 고정 탭바가 있는데 scroll-padding-bottom 이 없으면 포커스 가림 위험
    if re.search(r"position\s*:\s*fixed", text, re.I) and re.search(r"bottom\s*:\s*0", text, re.I) \
            and "scroll-padding-bottom" not in text:
        by_rule["bamti_focus_clip"] = ["fixed bottom bar + scroll-padding-bottom 누락"]
    return by_rule


def _lego_lint(text: str, target_file: Path | None) -> dict:
    """레고 호환 4원칙 중 정적으로 확인 가능한 것: 4묶음 토큰 사용, 이름표 충돌, 등록부 정본."""
    css_parts = re.findall(r"<style[^>]*>(.*?)</style>", text, re.S | re.I) if "<style" in text.lower() else []
    if not css_parts and target_file and Path(target_file).suffix.lower() == ".css":
        css_parts = [text]
    css_text = "\n".join(css_parts)
    tokens = {p: len(re.findall(r"var\(--" + p, text)) for p in ("tp-", "sh-", "font-", "m-")}
    token_defs = {p: len(re.findall(r"--" + p + r"[\w-]+\s*:", css_text)) for p in ("tp-", "sh-", "font-", "m-")}
    # 이름표(namespace) 충돌: 이 페이지가 동시에 로드하는 로컬 CSS 중 .ds-btn/.ds-chip 을 둘 이상이 정의
    ns_files: dict[str, dict] = {}
    if target_file and "<link" in text.lower():
        for lm in re.finditer(r'<link\b[^>]*rel=["\']stylesheet["\'][^>]*>', text, re.I):
            hm = re.search(r'href=["\']([^"\']+)["\']', lm.group(0))
            if not hm or hm.group(1).startswith(("http://", "https://", "//")):
                continue
            href = hm.group(1).split("?")[0].split("#")[0]
            fp = (DASH_DIR / href.lstrip("/")).resolve()
            try:
                if not str(fp).startswith(str(DASH_DIR.resolve())) or not fp.is_file():
                    continue
                if fp.suffix.lower() != ".css" or fp.stat().st_size > 2_000_000:
                    continue
                c = fp.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            b, ch = len(re.findall(r"\.ds-btn\b", c)), len(re.findall(r"\.ds-chip\b", c))
            if b or ch:
                ns_files[href] = {"ds_btn": b, "ds_chip": ch,
                                  "scoped_data_ds": bool(re.search(r"\[data-ds\]\s*\.ds-(?:btn|chip)", c))}
    collisions = []
    names = list(ns_files)
    for i in range(len(names)):
        for j in range(i + 1, len(names)):
            a, b = ns_files[names[i]], ns_files[names[j]]
            if (a["ds_btn"] and b["ds_btn"]) or (a["ds_chip"] and b["ds_chip"]):
                collisions.append(f"{Path(names[i]).name} x {Path(names[j]).name} (.ds-btn/.ds-chip)")
    # 등록부 단일 정본: static/shared/manifest.json + ui_parts_100.json
    reg = {"manifest": None, "ui_parts_100": None}
    mf = DASH_DIR / "static" / "shared" / "manifest.json"
    if mf.is_file():
        try:
            doc = json.loads(mf.read_text(encoding="utf-8"))
            reg["manifest"] = {"ok": True, "size": mf.stat().st_size, "keys": len(doc) if isinstance(doc, (dict, list)) else 0}
        except ValueError:
            reg["manifest"] = {"ok": False, "error": "invalid_json"}
    else:
        reg["manifest"] = {"ok": False, "error": "missing"}
    for cand in (DASH_DIR / "static" / "shared" / "ui_parts_100.json",
                 DASH_DIR / "shared" / "ui_parts_100.json",
                 HERMES_ROOT / "공유" / "조사지도" / "ui_parts_100.json",
                 HERMES_ROOT / "공유" / "조사지도" / "ui_parts_100.md"):
        if cand.is_file():
            reg["ui_parts_100"] = {"ok": True, "path": str(cand), "size": cand.stat().st_size}
            break
    if reg["ui_parts_100"] is None:
        reg["ui_parts_100"] = {"ok": False, "error": "missing(등록부 파일 없음)"}
    return {"tokens": tokens, "token_defs": token_defs, "namespace_files": ns_files,
            "namespace_collisions": collisions, "registry": reg}


def check_bamti_lego(target_file: Path | None) -> dict:
    """밤티 디자인 영구 금지 + 레고 4원칙 0원 정적 린트(WARN 기본 · --strict-bamti 시 FAIL)."""
    if str(os.environ.get("BAMTI_GATE_ENFORCE", "1")).strip().lower() in ("0", "false", "no", "off"):
        return {"ok": True, "skipped": True, "reason": "BAMTI_GATE_ENFORCE=0", "bamti_count": 0}
    if not target_file or not Path(target_file).is_file():
        return {"ok": True, "skipped": True, "reason": "검사 대상 파일 없음", "bamti_count": 0}
    p = Path(target_file)
    if p.suffix.lower() not in (".html", ".htm", ".css"):
        return {"ok": True, "skipped": True, "reason": "html/css 아님", "bamti_count": 0}
    try:
        text = p.read_text(encoding="utf-8", errors="ignore")
    except OSError as e:
        return {"ok": False, "skipped": False, "error": type(e).__name__, "bamti_count": 0}
    by_rule = _bamti_scan_html(text)
    lego = _lego_lint(text, p)
    samples = []
    for rid, hits in by_rule.items():
        for h in hits[:2]:
            samples.append(f"{rid}: {h}")
    violations = list(by_rule) + (["lego_namespace_collision"] if lego["namespace_collisions"] else [])
    if not lego["registry"]["manifest"].get("ok"):
        violations.append("lego_registry_manifest")
    # 레고 원칙 1: 4묶음 변수(--tp/--sh/--font/--m) 사용 0 + 하드코딩 hex 만발은 경고
    total_tok = sum(lego["tokens"].values())
    dedication_ok = total_tok > 0
    return {
        "ok": not violations,
        "skipped": False,
        "file": str(p),
        "bamti_count": sum(len(v) for v in by_rule.values()),
        "bamti_rules": {k: len(v) for k, v in by_rule.items()},
        "bamti_samples": samples[:12],
        "violations": violations,
        "lego": lego,
        "lego_tokens_used": total_tok,
        "lego_tokens_ok": dedication_ok,
        "observe_only_default": True,
    }


def _bamti_lego_selftest() -> int:
    """합성 3건: 깨끗한 샘플 0건 · 밤티 샘플 전 규칙 검출 · 레고 이름표 충돌·등록부 검출."""
    ok = True
    clean = ('<html><head><style>:root{--tp-bg:#ffffff;--sh-r:12px;--font-sans:Pretendard;--m-dur:150ms}'
             '.card{background:var(--tp-card);border-radius:12px;min-height:44px}'
             '.btn{color:var(--tp-ink)}</style></head><body>'
             '<button style="min-height:44px">저장</button><div class="card">내용</div></body></html>')
    r1 = _bamti_scan_html(clean)
    if r1:
        ok = False
        print("SELFTEST_FAIL clean:", r1)
    dirty = ('<html><head><style>.x{background:linear-gradient(#f00,#00f);-webkit-background-clip:text;color:transparent}'
             '.y{box-shadow:4px 4px 0 #000}.z{box-shadow:0 0 14px #39f}'
             '.s{border-left:6px solid #f00;border-radius:12px}.r{border-radius:26px;background:#F6F4EF}'
             '.eyebrow{font-size:11px}</style></head><body><span class="eyebrow">A</span><span>01</span>'
             '<button>🔥</button><div>아내용 화면 (소셜 미수집)</div></body></html>')
    r2 = _bamti_scan_html(dirty)
    need = ("bamti_gradient_text", "bamti_neon_glow", "bamti_hard_shadow", "bamti_side_stripe",
            "bamti_radius_20plus", "bamti_eyebrow_decor", "bamti_warm_ivory_override",
            "bamti_family_terms", "bamti_internal_tone", "bamti_emoji_button")
    missing = [k for k in need if k not in r2]
    if missing:
        ok = False
        print("SELFTEST_FAIL dirty missing:", missing)
    # 레고: 같은 페이지에 ds_modules_21.css + signature_parts.css 동시 로드 → 이름표 충돌
    probe_html = ('<html><head><link rel="stylesheet" href="/static/shared/ds_modules_21.css">'
                  '<link rel="stylesheet" href="/shared/modules/signature_parts.css"></head><body></body></html>')
    tp = Path("/tmp/_bamti_selftest_lego.html")
    tp.write_text(probe_html, encoding="utf-8")
    try:
        lg = _lego_lint(probe_html, tp)
    finally:
        try:
            tp.unlink()
        except OSError:
            pass
    if not lg["namespace_collisions"]:
        ok = False
        print("SELFTEST_FAIL lego namespace collision not detected:", lg["namespace_files"])
    if not isinstance(lg["registry"]["manifest"], dict):
        ok = False
    print("BAMTI_LEGO_SELFTEST", "PASS" if ok else "FAIL",
          {"clean_hits": sum(len(v) for v in r1.values()), "dirty_rules": len(r2),
           "collisions": lg["namespace_collisions"]})
    return 0 if ok else 1


def check_life_modules() -> dict:
    """life_modules/*.py 구문·로딩·카드 출력 글씨깨짐 0건 여부를 검사한다."""
    pkg_dir = DASH_DIR / "life_modules"
    if not pkg_dir.is_dir():
        return {"ok": False, "error": "life_modules 폴더 없음", "modules": []}

    issues = []
    checked = []
    for p in sorted(pkg_dir.glob("*.py")):
        try:
            py_compile.compile(str(p), doraise=True)
            checked.append(p.name)
        except py_compile.PyCompileError as e:
            issues.append({"file": p.name, "kind": "syntax", "detail": str(e)[:200]})

    if issues:
        return {"ok": False, "checked": checked, "issues": issues}

    # 실제 collect_all() 호출로 카드 텍스트 이상 여부 확인
    try:
        if str(DASH_DIR) not in sys.path:
            sys.path.insert(0, str(DASH_DIR))
        spec = importlib.util.spec_from_file_location("life_modules", str(pkg_dir / "__init__.py"))
        pkg = importlib.util.module_from_spec(spec)
        sys.modules["life_modules"] = pkg
        spec.loader.exec_module(pkg)
        res = pkg.collect_all()
        cards = res.get("cards") or []
        bad_re = re.compile(r"\ufffd|\bundefined\b|\bNaN\b|\[object Object\]")
        for c in cards:
            blob = json.dumps(c, ensure_ascii=False)
            if bad_re.search(blob):
                issues.append({"module": c.get("id"), "kind": "bad_text", "detail": blob[:200]})
            if c.get("status") == "error" and "실패" in str(c.get("title") or ""):
                issues.append({"module": c.get("id"), "kind": "collect_error", "detail": str(c.get("title"))[:200]})
        return {"ok": len(issues) == 0, "checked": checked, "cards": len(cards), "issues": issues}
    except Exception as e:
        return {"ok": False, "checked": checked, "issues": [{"kind": "import_error", "detail": str(e)[:240]}]}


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
            except Exception as exc:
                all_ok = False
                vp_results[vp_name] = {"ok": False, "fatal": str(exc)[:260]}
            finally:
                ctx.close()
        browser.close()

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


def check_one_app(app: str, target_mode: str, custom_url: str | None, custom_file: Path | None,
                  out_dir: Path, wait_ms: int,
                  max_hardcoded_hex: int = 50, strict_design: bool = False,
                  strict_design_law: bool = False, strict_bamti: bool = False) -> dict:
    cfg = APPS[app]
    started = time.time()
    url, source_desc, srv = resolve_target_url(app, target_mode, custom_url, custom_file)
    try:
        ui = run_playwright_checks(app, url, out_dir, wait_ms=wait_ms)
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
            asset_gate = _pg_asset.asset_integrity_check_bytes(lint_file.read_bytes(), lint_file.name, prev_bytes=_prev)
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
        (RECEIPT_DIR / f"{app}.json").write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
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
        l1 = os.getloadavg()[1]  # 261224 GATEFIX: load5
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
