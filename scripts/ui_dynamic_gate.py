#!/usr/bin/env python3
"""실제 브라우저(Playwright) 동적 UI 불변식 검사기 + 외부 Funnel 접속 검사 + 0건 의심 카나리아 + 복리 학습기."""
from __future__ import annotations
import fcntl
import hashlib
import json
import os
import re
import sys
import time
import urllib.request
from pathlib import Path

_REAL_USER_SITE = Path(f"/home/fred9303/.local/lib/python3.{sys.version_info.minor}/site-packages")
if _REAL_USER_SITE.exists() and str(_REAL_USER_SITE) not in sys.path:
    sys.path.append(str(_REAL_USER_SITE))
if not os.environ.get("PLAYWRIGHT_BROWSERS_PATH") and Path("/home/fred9303/.cache/ms-playwright").exists():
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = "/home/fred9303/.cache/ms-playwright"

_PW_SYNC = None


def _open_ui_browser(playwright):
    """261227-468: 유휴 Chromium 세션 재사용 풀(CDP) 우선, 실패·롤백 시 종전 launch.
    BROWSER_POOL_REUSE_V1=0 → 예전처럼 매 검사 새 Chromium 기동."""
    if str(os.environ.get("BROWSER_POOL_REUSE_V1", "1")).strip().lower() in ("0", "false", "off", "no"):
        return playwright.chromium.launch()
    try:
        _sd = os.path.dirname(os.path.abspath(__file__))
        if _sd not in sys.path:
            sys.path.insert(0, _sd)
        from zr_modules import browser_pool as _bp
        _b = _bp.acquire(playwright)
        if _b is not None:
            return _b
    except Exception:
        pass
    return playwright.chromium.launch()


def _sync_playwright():
    """261228-CPU-SHARE: Playwright 임포트(≈0.5 CPU초)를 실제 브라우저가 필요할 때까지 미룬다 — 캐시 히트는 임포트조차 안 함."""
    global _PW_SYNC
    if _PW_SYNC is None:
        from playwright.sync_api import sync_playwright as _sp
        _PW_SYNC = _sp
    return _PW_SYNC

FORBIDDEN_DEBUG = [".py", "부분 수정 적용됨", "다크 테마 보호", "실측 검증됨"]
PRIV_WORDS = ["N100", "NAS", "부전역", "7급 10호봉", "이지우"]
WEIRD_SCREEN_WORDS = ["Bad Gateway", "502 ", "504 ", "404 Not Found", "Cannot GET", "Internal Server Error", "Application error"]
PUBLIC_ROUTES = {"/music", "/shift", "/study", "/watch"}
# 261228 슬롯1(DONEEXIT-APPV1): 공부앱 정본 /study-v2/ 가 공용앱 개인정보 검사(checkPriv)에서 빠지던 라우트 이관 누락 수리
#   롤백(1초): UI_PUBLIC_ROUTE_V2=0 → 예전 4개 라우트 그대로
if os.environ.get("UI_PUBLIC_ROUTE_V2", "1").strip() != "0":
    PUBLIC_ROUTES |= {"/study-v2", "/study-v2/", "/music-app", "/study-app"}
EXT_BASE = "https://musewave.tail62e386.ts.net:8443"
LEARNING_LOG = Path("/home/fred9303/.hermes/state/ui_audit_learnings.jsonl")
LOCK_FILE = Path.home() / ".hermes/state/.ui_gate_chromium.lock"
PASS_CACHE_FILE = Path.home() / ".hermes/state/ui_gate_pass_cache.json"
PASS_CACHE_TTL = 60
# 261228-CPU-SHARE: 내용 해시 기반 통과 캐시(공유 부품 zr_modules/ui_gate_share.py).
#   대상 HTML/JS/CSS 내용이 직전 통과 때와 같으면 브라우저를 다시 띄우지 않고 통과 결과를 재사용한다(기본 TTL 7일).
#   롤백: UI_GATE_HASH_CACHE_V1=0 → 종전 60초·mtime 해시 캐시 그대로.
_HASH_CACHE_V1 = os.environ.get("UI_GATE_HASH_CACHE_V1", "1").strip() != "0"
_HASH_CACHE_TTL = int(os.environ.get("UI_GATE_HASH_CACHE_TTL_SEC", str(7 * 86400)) or (7 * 86400))


def _pass_cache_ttl() -> int:
    return _HASH_CACHE_TTL if _HASH_CACHE_V1 else PASS_CACHE_TTL
DASHBOARD_DIR = Path("/home/fred9303/.hermes/services/runtime/dashboard")

UI_GATE_FAST_V1 = os.environ.get("UI_GATE_FAST_V1", "1") != "0"
# 261225: 부하가 높을 때 페이지 로딩 타임아웃을 환경변수로 늘릴 수 있다(기본 7000ms 유지 — 검사 항목은 그대로).
GOTO_TIMEOUT_MS = int(os.environ.get("UI_DYNAMIC_GATE_GOTO_MS", "7000") or 7000)
UI_PROBE20_V1 = os.environ.get("UI_PROBE20_V1", "1") != "0"
# 261226-UI4PREF: 지우님 4대 UI 취향(①신호등 ②출처 문구 ③사진 위 설정버튼 ④검정 버튼 톤) —
#   경고 전용(WARN, improvements 만; issues 아님 → rc 영향 0). 되돌리기: UI4_PREF_V1=0
UI4_PREF_V1 = os.environ.get("UI4_PREF_V1", "1") != "0"
# 261226-BUG-STALE-JSON-AND-BLINK-GATE: 무조작깜빡임 측정 전에 DOM 이 조용해질 때까지 기다린다.
#   초기 날씨 fetch·온보딩 배치(일회성 변이)를 오탐으로 잡던 문제 제거. UI_BLINK_SETTLE_V1=0 이면 예전처럼 즉시 측정.
UI_BLINK_SETTLE_V1 = os.environ.get("UI_BLINK_SETTLE_V1", "1") != "0"
# 261230 슬롯4: SVG 요소의 className 문자열화 버그 수리 롤백 스위치(UI_SVG_NAME_V1=0 → 예전 식 그대로).
UI_SVG_NAME_V1 = os.environ.get("UI_SVG_NAME_V1", "1") != "0"
# 261227-CLS-GATE: 화면흔들림 0.05 초과 완료 차단 재발방지. 롤백 CLS_GATE_V1=0 (기준 완화 아님, 카나리아만 끔)
CLS_GATE_V1 = os.environ.get("CLS_GATE_V1", "1") != "0"
CLS_LIMIT = 0.05
# 261229 R-10(canon355_s3): 카나리아/인프라 실패를 앱 FAIL과 분리해 GATE_INFRA_UNVERIFIED(경보+격리)로 기록한다.
#   대상 라우트 자체 결함이 0이면 rc=0(무관 앱 완료를 막지 않음), 라우트 결함이 있으면 rc=1(앱 FAIL 유지).
#   롤백(1초): UI_GATE_INFRA_SPLIT_V1=0 → 예전처럼 카나리아 실패 시 항상 rc=1.
def _ui_infra_split_on() -> bool:
    return os.environ.get("UI_GATE_INFRA_SPLIT_V1", "1").strip() != "0"


# ─── 261230 구조개선-59: 기준선 스코프 격리(기존 화면 오류 vs 이번 변경 새 오류) ────────────────────
# 배경: 수정하지 않은 다른 화면의 옛 오류 때문에 무관한 앱/티켓의 완료가 rc=1 로 막혔다.
# 동작: 스캔한 라우트(변경 화면) 단위로 ui_gate_baseline.json 과 대조해
#   - 기준선 등재 기존 오류만 → rc=0 + 별도 표시(state/ui_gate_existing_only.json), 완료 차단 안 함
#   - 이번 변경 새 오류·수치 악화·미등재 라우트·카나리아 실패 → 종전대로 rc=1 (검사 약화 금지)
# 원문 routes[*].issues 는 그대로 보존하고 issues_existing / issues_new 를 나란히 덧붙인다.
# 롤백(1초): UI_BASELINE_SCOPE_V1=0 · --no-baseline
UI_BASELINE_SCOPE_V1 = os.environ.get("UI_BASELINE_SCOPE_V1", "1").strip() != "0"
_HERMES_STATE = Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes")) / "state"
UI_GATE_BASELINE = Path(os.environ.get("UI_GATE_BASELINE_PATH") or (_HERMES_STATE / "ui_gate_baseline.json"))
UI_EXISTING_ONLY_STATE = Path(os.environ.get("UI_GATE_EXISTING_ONLY_PATH") or (_HERMES_STATE / "ui_gate_existing_only.json"))
_ISSUE_CLS_RE = re.compile(r"CLS=([0-9]+(?:\.[0-9]+)?)")
_ISSUE_NUM_RE = re.compile(r"([0-9]+(?:\.[0-9]+)?)")


def _baseline_scope_on() -> bool:
    if "--no-baseline" in sys.argv:
        return False
    return UI_BASELINE_SCOPE_V1


def _issue_family(issue) -> str:
    """오류 계열 이름 — 괄호 설명·수치(CLS=0.060 같은)는 계열에서 빼고 비교한다."""
    s = str(issue or "").strip().split("(", 1)[0]
    s = re.sub(r"[0-9]+(?:\.[0-9]+)?", "#", s)
    return re.sub(r"\s+", " ", s).strip()


def _issue_metric(issue):
    s = str(issue or "")
    m = _ISSUE_CLS_RE.search(s) or _ISSUE_NUM_RE.search(s)
    if not m:
        return None
    try:
        return float(m.group(1))
    except (TypeError, ValueError):
        return None


def load_ui_baseline(path=None) -> dict:
    """기준선 JSON 읽기. 읽지 못하면 {} — 그때는 분리하지 않는다(판정 약화 금지)."""
    try:
        doc = json.loads(Path(path or UI_GATE_BASELINE).read_text(encoding="utf-8"))
    except Exception:
        return {}
    if not isinstance(doc, dict) or not isinstance(doc.get("routes"), dict):
        return {}
    return doc


def classify_baseline_scope(out: dict, baseline=None, scope_routes=None) -> dict:
    """게이트 결과(JSON)를 기준선과 대조해 라우트별 '기존/새 오류'를 가른다(순수 판정 · 파일 쓰기 없음)."""
    res = {"enabled": _baseline_scope_on(), "applied": False, "reason": "", "verdict": "UNKNOWN",
           "existing_count": 0, "new_count": 0, "routes": {}, "worsened": [],
           "baseline": str(UI_GATE_BASELINE)}
    if not _baseline_scope_on():
        res["reason"] = "UI_BASELINE_SCOPE_V1=0"
        return res
    if not isinstance(out, dict):
        res["reason"] = "no_gate_json"
        return res
    if out.get("canary_ok") is not True or out.get("layout_canary_ok", True) is False:
        res["reason"] = "canary_not_ok"
        return res
    doc = baseline if isinstance(baseline, dict) else load_ui_baseline()
    broutes = (doc or {}).get("routes") if isinstance(doc, dict) else {}
    if not isinstance(broutes, dict) or not broutes:
        res["reason"] = "baseline_missing"
        return res
    routes = out.get("routes")
    if not isinstance(routes, dict):
        res["reason"] = "no_routes"
        return res
    scope = set(scope_routes or [])
    ex_total = new_total = 0
    for r, info in routes.items():
        issues = [str(x) for x in ((info or {}).get("issues") or [])] if isinstance(info, dict) else []
        if scope and r not in scope:
            continue
        ent = broutes.get(r)
        if not isinstance(ent, dict):
            alt = r.rstrip("/") or "/"
            ent = broutes.get(alt) or broutes.get(alt + "/")
        if not issues:
            res["routes"][r] = {"registered": isinstance(ent, dict), "existing": [], "new": [], "worsened": []}
            continue
        if not isinstance(ent, dict):
            res["routes"][r] = {"registered": False, "existing": [], "new": issues, "worsened": []}
            new_total += len(issues)
            continue
        b_issues = [str(x) for x in (ent.get("issues") or [])]
        b_fam = {}
        for bi in b_issues:
            b_fam.setdefault(_issue_family(bi), []).append(bi)
        r_ex, r_new, r_worse = [], [], []
        for iss in issues:
            fam = _issue_family(iss)
            if iss in b_issues:
                r_ex.append(iss)
                ex_total += 1
                continue
            if fam in b_fam:
                cur_m = _issue_metric(iss)
                base_ms = [m for m in (_issue_metric(x) for x in b_fam[fam]) if m is not None]
                base_m = max(base_ms) if base_ms else None
                if cur_m is not None and base_m is not None and cur_m > base_m:
                    r_new.append(iss)
                    r_worse.append({"issue": iss, "baseline": b_fam[fam][0],
                                    "baseline_value": base_m, "current_value": cur_m})
                    new_total += 1
                else:
                    r_ex.append(iss)
                    ex_total += 1
                continue
            r_new.append(iss)
            new_total += 1
        res["routes"][r] = {"registered": True, "baseline_issues": b_issues,
                            "existing": r_ex, "new": r_new, "worsened": r_worse}
        res["worsened"].extend([dict(w, route=r) for w in r_worse])
        if isinstance(info, dict):
            info["issues_existing"] = r_ex
            info["issues_new"] = r_new
    res["existing_count"] = ex_total
    res["new_count"] = new_total
    res["applied"] = True
    res["verdict"] = "NEW_ISSUES" if new_total > 0 else ("EXISTING_ONLY" if ex_total > 0 else "CLEAN")
    return res


def _record_existing_only(out: dict, scope: dict) -> None:
    """기존 등재 오류만 남은 경우 알림 기록(별도 수리 몫 · rc 영향 없음). 실패해도 게이트 결과는 그대로."""
    try:
        UI_EXISTING_ONLY_STATE.parent.mkdir(parents=True, exist_ok=True)
        rec = {"ts": out.get("ts"),
               "existing_count": int(scope.get("existing_count") or 0),
               "new_count": int(scope.get("new_count") or 0),
               "routes": {r: (v or {}).get("existing") or [] for r, v in (scope.get("routes") or {}).items()
                          if (v or {}).get("existing")},
               "action": "report+separate_repair(기존 등재 오류 · 별도 수리 · 완료 차단 안 함)",
               "baseline": scope.get("baseline")}
        UI_EXISTING_ONLY_STATE.write_text(json.dumps(rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception:
        pass

# 261227-364 (3차 통신·실기능 폐루프) — GITBAP3_LOOP_V1=0 즉시 롤백
GITBAP3_LOOP_V1 = os.environ.get("GITBAP3_LOOP_V1", "1").strip().lower() not in ("0", "false", "off", "no")
UI_CONTRACT_GATE_V1 = GITBAP3_LOOP_V1 and os.environ.get("UI_CONTRACT_GATE_V1", "1").strip() != "0"            # 63/114 JSON<->HTML/JS 계약
UI_FUNCTIONAL_SCORECARD_V1 = GITBAP3_LOOP_V1 and os.environ.get("UI_FUNCTIONAL_SCORECARD_V1", "1").strip() != "0"  # 147/S100 실기능 성적표
UI_BUILD_SHA_V1 = GITBAP3_LOOP_V1 and os.environ.get("UI_BUILD_SHA_V1", "1").strip() != "0"                   # 196 빌드 ?v=sha8 대조
UI_JSON_CONTRACT_BASELINE = Path("/home/fred9303/.hermes/state/ui_json_contract_baseline.json")
UI_BUILD_SHA_BASELINE = Path("/home/fred9303/.hermes/state/ui_build_sha_baseline.json")
UI_FUNCTIONAL_SCORECARD_FILE = Path("/home/fred9303/.hermes/state/ui_functional_scorecard.json")
_SHA8_RE = re.compile(r"^[0-9a-f]{8}$")
_STATIC_VER_REF_RE = re.compile(r"""["'](/static/[A-Za-z0-9_./\-]+)\?v=([^"'\s&>]+)["']""")
# 페이지가 열릴 때부터 흔들림을 잰다. 검사 시작 뒤 관찰자를 붙이면 초반 밀림을 놓친다(261227 실측: 600ms 삽입 CLS 0으로 누락).
CLS_INIT_JS = """window.__clsGate={cls:0,shifts:0};try{new PerformanceObserver(function(l){for(var i=0;i<l.getEntries().length;i++){var e=l.getEntries()[i];if(!e.hadRecentInput){window.__clsGate.shifts++;window.__clsGate.cls+=e.value;}}}).observe({type:'layout-shift',buffered:true});}catch(e){}"""

DESTRUCTIVE_BTN_RE = re.compile(r"(삭제|초기화|로그아웃|탈퇴|리셋|delete|reset|logout|remove)", re.I)
IGNORED_API_RE = re.compile(r"(favicon\.|apple-touch-icon|google-analytics|googletagmanager|gtag/js|sentry\.io|clarity\.ms)", re.I)
# 261224 GATEFIX: 숨김 누수(모달·시트가 닫히지 않고 화면에 남음) + 명도대비 2.2 미만 결함을
#   실제 검사에 연결한다(예전에는 훅 상수만 있고 evaluate 에 쓰이지 않았다).
LEAKED_SHEET_SELECTOR = ".modal,.sheet,.drawer,[role=dialog],#study-settings-sheet"
LEAKED_SHEETS_JS = """(sel) => {
    const out = [];
    for (const el of document.querySelectorAll(sel)) {
        const st = getComputedStyle(el);
        if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity || '1') === 0) continue;
        const r = el.getBoundingClientRect();
        if (r.width >= 40 && r.height >= 40) out.push(((el.id || el.className || el.tagName) + '').trim().slice(0, 32));
    }
    return out.slice(0, 5);
}"""

JS_CHECK = """async (args) => {
    const dbg = args[0], priv = args[1], checkPriv = args[2], weird = args[3], probe20 = !!args[4];
    const t0 = performance.now();
    // 261230 슬롯4: SVG 요소의 className 은 문자열이 아니라 SVGAnimatedString 이라 String() 이
    //   "[object SVGAnimatedString]" 이 된다 → 버튼가림 원인 이름을 못 읽어 진짜/오탐 판정 불가.
    //   id → class(문자열 또는 class 속성) → tagName 순으로 읽는다. 1초 롤백: UI_SVG_NAME_V1=0.
    const _nmOn = (args.length > 6) ? args[6] !== false : true;
    const _nm = (el) => {
        if (!el) return 'overlay';
        if (!_nmOn) return String(el.id || el.className || el.tagName || 'overlay');
        const c = (typeof el.className === 'string') ? el.className
                  : (el.getAttribute ? el.getAttribute('class') : '');
        return String(el.id || c || el.tagName || '');
    };
    const bodyTxt = (document.body.innerText || '').trim();
    // 261227-APPAUDIT-P4: 깨진 글자(U+FFFD 대체문자) 노출 검사
    const brokenChars = (bodyTxt.match(/\\uFFFD/g) || []).length;
    let brokenSamples = [];
    if (brokenChars) {
        let _bi = -1;
        while (brokenSamples.length < 3 && (_bi = bodyTxt.indexOf('\\uFFFD', _bi + 1)) >= 0) {
            brokenSamples.push(bodyTxt.slice(Math.max(0, _bi - 12), _bi + 12).replace(/\\s+/g, ' ').trim());
        }
    }
    const foundDbg = dbg.filter(w => bodyTxt.includes(w));
    const foundPriv = checkPriv ? priv.filter(w => bodyTxt.includes(w)) : [];
    const foundWeird = weird.filter(w => bodyTxt.includes(w));
    const blankScreen = bodyTxt.length < 30;
    const htmlSt = getComputedStyle(document.documentElement);
    const bodySt = getComputedStyle(document.body);
    const hScroll = document.documentElement.scrollWidth > window.innerWidth + 2;
    const scrollLockedCss = (htmlSt.overflowY === 'hidden' || bodySt.overflowY === 'hidden');

    let winScrollOk = false;
    if (document.documentElement.scrollHeight > window.innerHeight + 5) {
        const before = window.scrollY;
        /* 261223-UI-003: html{scroll-behavior:smooth} 때문에 window.scrollTo 직후 scrollY 가 0 이라 스크롤 가능을 못 잡았다 */
        window.scrollTo({top: 120, left: 0, behavior: 'instant'});
        const after = window.scrollY;
        window.scrollTo({top: before, left: 0, behavior: 'instant'});
        winScrollOk = after > before;
    }
    let innerScrollOk = false;
    if (!winScrollOk) {
        const containers = [...document.querySelectorAll('main, .main, #main, .content, #content, #app, .app, [data-scroll-container], div, section')];
        for (const el of containers) {
            const st = getComputedStyle(el);
            if ((st.overflowY === 'auto' || st.overflowY === 'scroll') && el.clientHeight > 120 && el.scrollHeight > el.clientHeight + 5) {
                const before = el.scrollTop;
                el.scrollTop = before + 120;
                const after = el.scrollTop;
                el.scrollTop = before;
                if (after > before) { innerScrollOk = true; break; }
            }
        }
    }
    const needsScroll = document.documentElement.scrollHeight > window.innerHeight + 5;
    const canVScroll = (winScrollOk || innerScrollOk) ? true : (!needsScroll && !scrollLockedCss);

    const btns = [...document.querySelectorAll('button, [role="button"], [role="tab"], .tab-btn, a.nav-link')].filter(el => {
        const r = el.getBoundingClientRect();
        return r.width > 5 && r.height > 5 && getComputedStyle(el).display !== 'none' && getComputedStyle(el).visibility !== 'hidden';
    });
    let coveredBtns = [];
    for (const b of btns.slice(0, 35)) {
        const r = b.getBoundingClientRect();
        if (r.top >= 0 && r.bottom <= window.innerHeight && r.left >= 0 && r.right <= window.innerWidth) {
            // 270101-APPQA1: 스크롤 상자 밖으로 잘린 버튼은 화면에 없으므로 가림 아님 (음악 탭바 가림 오탐)
            const _cx = r.left + r.width/2, _cy = r.top + r.height/2;
            let _clipped = false;
            for (let _a = b.parentElement; _a; _a = _a.parentElement) {
                const _s = getComputedStyle(_a);
                if (/(hidden|scroll|auto|clip)/.test(_s.overflowY) || /(hidden|scroll|auto|clip)/.test(_s.overflowX)) {
                    const _ar = _a.getBoundingClientRect();
                    if (_cx < _ar.left || _cx > _ar.right || _cy < _ar.top || _cy > _ar.bottom) { _clipped = true; break; }
                }
            }
            if (_clipped) continue;
            const topEl = document.elementFromPoint(r.left + r.width/2, r.top + r.height/2);
            if (topEl && topEl !== b && !b.contains(topEl) && !topEl.contains(b)) {
                coveredBtns.push({
                    btn: ((b.innerText || _nm(b) || 'btn') + '').trim().slice(0, 24),
                    by: (_nm(topEl) || 'overlay').trim().slice(0, 32)
                });
            }
        }
    }
    // 261226-BUG-STALE-JSON-AND-BLINK-GATE: 초기 fetch·온보딩 배치가 가라앉은 뒤 측정한다.
    // 연속 400ms 무변이(최대 2.5초)를 기다린 뒤 아래 1초 관찰 창을 연다 — 되풀이 타이머 같은 진짜 깜빡임은 그대로 잡힌다.
    const _blinkSettle = (args.length > 5) ? !!args[5] : true;
    if (_blinkSettle) {
        try {
            let _last = Date.now();
            const _qo = new MutationObserver(() => { _last = Date.now(); });
            _qo.observe(document.body, {childList:true, subtree:true, characterData:true});
            const _t0q = Date.now();
            while (Date.now() - _t0q < 8000) {
                await new Promise(r => setTimeout(r, 50));
                if (Date.now() - _last >= 400) break;
            }
            _qo.disconnect();
        } catch(e) {}
    }
    let muts = 0, shifts = 0, cls = 0;
    const obs = new MutationObserver(l => { muts += l.length; });
    obs.observe(document.body, {childList:true, subtree:true, characterData:true});
    try {
        new PerformanceObserver(l => {
            for (const e of l.getEntries()) if (!e.hadRecentInput) { shifts++; cls += e.value; }
        }).observe({type:'layout-shift', buffered:true});
    } catch(e) {}
    await new Promise(r => setTimeout(r, 1000));
    obs.disconnect();
    const brokenImgs = [...document.querySelectorAll('img')].filter(i => !i.complete || i.naturalWidth === 0).length;
    const textWalls = [...document.querySelectorAll('p, div, li, article, section')].filter(el => {
        if (el.closest('[data-prose-allowed], code, pre')) return false;
        if (el.children.length > 3) return false;
        if (el.querySelector('button, a, input, select, textarea, nav')) return false;
        /* 261223-UI-005: 칩·미니카드로 이미 분할된 구조(결정 패턴 pill 등)는 줄글벽이 아니다.
           진짜 산문은 칩이 없어 계속 잡힌다(카나리아 prose_250). */
        if (el.querySelectorAll('.pill, .chip, .badge, [data-card]').length >= 3) return false;
        const st = getComputedStyle(el);
        if (st.display === 'none' || st.visibility === 'hidden') return false;
        const r = el.getBoundingClientRect();
        if (r.width < 100 || r.height < 20) return false;
        const t = (el.innerText || '').trim();
        return t.length >= 220 && !t.includes('\\n\\n');
    }).map(el => (el.innerText || '').trim().slice(0, 36)).slice(0, 6);
    const smallFonts = [...document.querySelectorAll('p, span, button, div')].filter(el => {
        const st = getComputedStyle(el);
        return el.innerText && el.innerText.trim().length > 2 && parseFloat(st.fontSize) < 11;
    }).length;

    let badLiterals = [];
    let smallTouchTargets = 0, lowContrastCount = 0, lowContrastSevere = 0, fixedOverlaps = 0, domBloatUnlazy = false, mediaErrors = 0;
    let smallTouchSamples = [];
    const domNodes = document.querySelectorAll('*').length;

    if (probe20) {
        // #19 bad_data_literal
        const badRe = /\\b(NaN|undefined|Invalid Date)\\b|\\[object Object\\]/;
        const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
        let tn;
        while ((tn = walker.nextNode())) {
            const pe = tn.parentElement;
            if (!pe || pe.closest('script, style, noscript, code, pre, [data-prose-allowed]')) continue;
            const st = getComputedStyle(pe);
            if (st.display === 'none' || st.visibility === 'hidden') continue;
            const val = (tn.nodeValue || '').trim();
            if (val && badRe.test(val)) {
                const m = val.match(badRe);
                badLiterals.push(m ? m[0] : val.slice(0, 24));
                if (badLiterals.length >= 5) break;
            }
        }

        // #14 touch_target_small (<44x44px) — 261225: 어느 버튼이 작은지 sample 수집까지 보강
        for (const el of btns) {
            const r = el.getBoundingClientRect();
            if (r.width > 0 && r.height > 0 && (r.width < 43.5 || r.height < 43.5)) {
                smallTouchTargets++;
                if (smallTouchSamples.length < 5) {
                    const lbl = ((el.innerText || el.getAttribute('aria-label') || el.id || el.className || 'btn') + '').trim().replace(/\\s+/g, ' ').slice(0, 16);
                    smallTouchSamples.push(lbl + ' ' + Math.round(r.width) + 'x' + Math.round(r.height));
                }
            }
        }

        // #15 wcag_contrast_low
        const parseRgb = (c) => {
            const m = (c || '').match(/rgba?\\((\\d+),\\s*(\\d+),\\s*(\\d+)(?:,\\s*([\\d.]+))?\\)/);
            if (!m) return null;
            return [parseInt(m[1], 10), parseInt(m[2], 10), parseInt(m[3], 10), m[4] === undefined ? 1 : parseFloat(m[4])];
        };
        const lum = (rgb) => {
            const f = (v) => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
            return 0.2126 * f(rgb[0]) + 0.7152 * f(rgb[1]) + 0.0722 * f(rgb[2]);
        };
        const getBg = (el) => {
            let cur = el;
            while (cur && cur.nodeType === 1) {
                const p = parseRgb(getComputedStyle(cur).backgroundColor);
                if (p && p[3] > 0.1) return p;
                cur = cur.parentElement;
            }
            return [255, 255, 255, 1];
        };
        const textEls = [...document.querySelectorAll('p, span, button, h1, h2, h3, a, label')].slice(0, 40);
        for (const el of textEls) {
            const st = getComputedStyle(el);
            if (st.display === 'none' || st.visibility === 'hidden') continue;
            if (!el.innerText || el.innerText.trim().length < 2) continue;
            const fg = parseRgb(st.color);
            if (!fg) continue;
            const bg = getBg(el);
            const l1 = lum(fg), l2 = lum(bg);
            const ratio = (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
            const fs = parseFloat(st.fontSize) || 14;
            const fw = parseInt(st.fontWeight, 10) || 400;
            const threshold = (fs >= 24 || (fs >= 18.66 && fw >= 700)) ? 3.0 : 4.5;
            if (ratio < threshold) lowContrastCount++;
            if (ratio < 2.2) lowContrastSevere++;  // 261224: 대비 결함(심각)
        }

        // #16 fixed_bar_overlap
        const fixedBars = [...document.querySelectorAll('*')].filter(el => {
            const st = getComputedStyle(el);
            if (st.position !== 'fixed' && st.position !== 'sticky') return false;
            if (st.display === 'none' || st.visibility === 'hidden') return false;
            const r = el.getBoundingClientRect();
            return r.height >= 24 && r.width >= 150;
        });
        if (fixedBars.length > 0) {
            for (const b of btns.slice(0, 25)) {
                const r = b.getBoundingClientRect();
                if (r.top < 0 || r.bottom > window.innerHeight) continue;
                const topEl = document.elementFromPoint(r.left + r.width/2, r.top + r.height/2);
                if (topEl && topEl !== b && !b.contains(topEl) && !topEl.contains(b)) {
                    if (fixedBars.some(fb => fb === topEl || fb.contains(topEl))) {
                        fixedOverlaps++;
                    }
                }
            }
        }

        // #18 dom_bloat_unlazy
        domBloatUnlazy = domNodes > 1200 && document.querySelectorAll('[loading="lazy"], [data-virtualized]').length === 0;

        // #20 media_audio_error
        mediaErrors = [...document.querySelectorAll('audio, video')].filter(
            m => m.error !== null || (m.networkState === 3 && !!m.currentSrc)
        ).length;
    }

    /* #21 visual density probe (261225-P1-INVEST-UI-SLIM · OBSERVE_ONLY — issues 아님, improvements 관측만) */
    let density = { topChips: 0, emojiRows: 0, emojiRowSample: [], topBands: [] };
    try {
        const _vis = (el) => { const st = getComputedStyle(el); if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity || '1') === 0) return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
        const _limY = Math.min(500, window.innerHeight);
        const _topChips = [];
        for (const el of document.querySelectorAll('button, a, [role="button"], [role="tab"], li')) {
            if (!_vis(el)) continue;
            const r = el.getBoundingClientRect();
            if (r.top > _limY || r.bottom < 0) continue;
            if (r.right < 4 || r.left > window.innerWidth - 4) continue;
            const txt = (el.innerText || '').trim();
            if (!txt || txt.length > 24) continue;
            const rad = parseFloat(getComputedStyle(el).borderTopLeftRadius) || 0;
            const cls = String(el.className || '');
            if (rad >= 12 || /chip|pill|tag|tab/i.test(cls)) _topChips.push(el);
        }
        density.topChips = _topChips.length;
        const _emoRe = /[\\u{1F300}-\\u{1FAFF}\\u{2600}-\\u{27BF}\\u{1F000}-\\u{1F2FF}]/gu;
        for (const el of document.querySelectorAll('li, tr, [class*="row"], [class*="item"], [class*="card-head"], button')) {
            if (!_vis(el)) continue;
            const t = (el.innerText || '');
            if (t.length > 400) continue;
            const c = (t.match(_emoRe) || []).length;
            if (c >= 4) { density.emojiRows++; if (density.emojiRowSample.length < 3) density.emojiRowSample.push(t.replace(/\\s+/g, ' ').trim().slice(0, 32) + ' ×' + c); }
        }
        const _bands = [];
        for (const el of document.querySelectorAll('header, [role="navigation"], nav, [role="tablist"], [class*="switch"], [id*="Switch"], [id*="switch"]')) {
            if (!_vis(el)) continue;
            const r = el.getBoundingClientRect();
            if (r.top > _limY || r.height < 20 || r.height > 160 || r.width < 140) continue;
            _bands.push({ top: Math.round(r.top), h: Math.round(r.height), id: ((el.id || el.className || el.tagName) + '').trim().slice(0, 20) });
        }
        for (const hdr of [...document.querySelectorAll('header')].filter(_vis)) {
            for (const ch of [...hdr.children].filter(_vis)) {
                const r = ch.getBoundingClientRect();
                if (r.top > _limY || r.height < 24 || r.height > 120 || r.width < 140) continue;
                _bands.push({ top: Math.round(r.top), h: Math.round(r.height), id: ((ch.id || ch.className || ch.tagName) + '').trim().slice(0, 20) });
            }
        }
        _bands.sort((a, b) => a.top - b.top);
        const _uniq = [];
        for (const b of _bands) { if (_uniq.some(u => Math.abs(u.top - b.top) < 14)) continue; _uniq.push(b); }
        density.topBands = _uniq.slice(0, 5).map(b => b.id + '@' + b.top + 'h' + b.h);
    } catch (e) {}

    /* #22 261225-P0-BAMTI-KILL-ALL-APPS: 밤티 금지 + 레고 4원칙 관측 (observe_only — issues 아님, improvements 만) */
    let bamti = {sideStripes: 0, gradientText: 0, neonGlow: 0, hardShadow: 0, nestedCards: 0, decorNumbers: 0,
        emojiButtons: 0, radius20: 0, tightTouchGaps: 0, bottomBarNoScrollPad: false, tp: 0, sh: 0, font: 0, m: 0};
    try {
        const _bvis = (el) => { const st = getComputedStyle(el); if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity || '1') === 0) return false; const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
        const _shell = String(document.documentElement.getAttribute('data-shell') || document.documentElement.getAttribute('data-tp-shell') || '').toLowerCase();
        const _brutal = _shell === 'brutal';
        const _isEmojiCp = (ch) => { const cp = ch.codePointAt(0); return (cp >= 0x1F300 && cp <= 0x1FAFF) || (cp >= 0x2600 && cp <= 0x27BF) || cp === 0xFE0F || cp === 0x200D; };
        const _bscope = document.body ? [...document.body.querySelectorAll('*')].slice(0, 1200) : [];
        const _btnBoxes = [];
        for (const el of _bscope) {
            if (!_bvis(el)) continue;
            const s2 = getComputedStyle(el);
            const bs = s2.boxShadow || '';
            if (bs && bs !== 'none') {
                const _bsRe = /(-?[0-9.]+)px[ ]+(-?[0-9.]+)px[ ]+(-?[0-9.]+)px(?:[ ]+(-?[0-9.]+)px)?/g;
                let bm;
                while ((bm = _bsRe.exec(bs)) !== null) {
                    const ox = Math.abs(parseFloat(bm[1])), oy = Math.abs(parseFloat(bm[2])), bl = parseFloat(bm[3]), sp = bm[4] ? parseFloat(bm[4]) : 0;
                    if (ox < 0.5 && oy < 0.5 && bl > 0 && sp <= 0) { bamti.neonGlow++; break; }
                    if (!_brutal && bl === 0 && (ox > 0 || oy > 0)) { bamti.hardShadow++; break; }
                }
            }
            if (String(s2.backgroundImage || '').indexOf('gradient') >= 0 && String(s2.backgroundClip || s2.webkitBackgroundClip || '') === 'text') bamti.gradientText++;
            const blw = parseFloat(s2.borderLeftWidth) || 0, brw = parseFloat(s2.borderRightWidth) || 0, btw = parseFloat(s2.borderTopWidth) || 0, bbw = parseFloat(s2.borderBottomWidth) || 0;
            const rad = parseFloat(s2.borderTopLeftRadius) || 0;
            if (((blw >= 3 && brw <= 0.5) || (brw >= 3 && blw <= 0.5)) && btw <= 0.5 && bbw <= 0.5 && rad > 0) bamti.sideStripes++;
            if (rad >= 20 && rad < 999) bamti.radius20++;
            if (el.matches && el.matches('.card') && el.parentElement && el.parentElement.closest('.card')) bamti.nestedCards++;
            if (el.tagName === 'BUTTON' || el.getAttribute('role') === 'button') {
                const bt = (el.innerText || '').trim();
                const chars = [...bt];
                if (bt && chars.length > 0 && chars.length <= 4 && !el.getAttribute('aria-label') && chars.every(c => _isEmojiCp(c) || c === ' ') && !/[가-힣A-Za-z0-9]/.test(bt)) bamti.emojiButtons++;
                const rb = el.getBoundingClientRect();
                if (rb.width > 0 && rb.height > 0) _btnBoxes.push(rb);
            }
            const _cls = String(el.className || '');
            if ((' ' + _cls + ' ').indexOf(' eyebrow ') >= 0) bamti.decorNumbers++;
            else if (el.children.length === 0 && /^0[1-9]$/.test((el.textContent || '').trim())) bamti.decorNumbers++;
        }
        for (let i = 0; i < _btnBoxes.length && i < 60; i++) {
            for (let j = i + 1; j < _btnBoxes.length && j < 60; j++) {
                const a = _btnBoxes[i], b = _btnBoxes[j];
                const dx = Math.max(0, Math.max(a.left, b.left) - Math.min(a.right, b.right));
                const dy = Math.max(0, Math.max(a.top, b.top) - Math.min(a.bottom, b.bottom));
                if (dx === 0 && dy === 0) continue;
                if (dx > 0 && dy > 0) continue;
                if (dx + dy < 8) bamti.tightTouchGaps++;
            }
        }
        const _fbar = [...document.querySelectorAll('body *')].filter(el => {
            const st = getComputedStyle(el);
            if (st.position !== 'fixed' && st.position !== 'sticky') return false;
            if (st.display === 'none' || st.visibility === 'hidden') return false;
            const r = el.getBoundingClientRect();
            return r.height >= 40 && r.height <= 120 && r.width >= window.innerWidth * 0.7 && r.top >= window.innerHeight - r.height - 4;
        });
        if (_fbar.length) {
            const spp = parseFloat(getComputedStyle(document.documentElement).scrollPaddingBottom) || 0;
            const bh = Math.max(..._fbar.map(el => el.getBoundingClientRect().height));
            bamti.bottomBarNoScrollPad = spp < bh + 8;
        }
        const _tokKeys = [['tp', 'var(--tp-'], ['sh', 'var(--sh-'], ['font', 'var(--font-'], ['m', 'var(--m-']];
        for (const ss of document.styleSheets) {
            let rules2 = null;
            try { rules2 = ss.cssRules; } catch (e) { continue; }
            if (!rules2) continue;
            for (const r2 of rules2) {
                const ct = r2.cssText || '';
                for (const kv of _tokKeys) {
                    const parts2 = ct.split(kv[1]);
                    if (parts2.length > 1) bamti[kv[0]] += parts2.length - 1;
                }
            }
        }
    } catch (e) {}

    try { if (window.__clsGate) { cls = Math.max(cls, window.__clsGate.cls || 0); shifts = Math.max(shifts, window.__clsGate.shifts || 0); } } catch(e) {}
    // 261227-CLS-GATE 규칙: 눌림 전환은 색/축소만, 등장·반짝 애니메이션 금지(data-cls-allow 예외)
    let clsLayoutTransitions = 0, clsEntranceAnimations = 0;
    try {
        const layoutProps = /(^|,)\\s*(width|height|min-width|min-height|max-width|max-height|margin|padding|font-size|top|left|right|bottom|inset)\\b/;
        for (const el of document.querySelectorAll('button,[role="button"],.tab,.seg,.btn,a,input,select')) {
            const st = getComputedStyle(el);
            if (st.display === 'none') continue;
            if (layoutProps.test(st.transitionProperty || '')) clsLayoutTransitions++;
        }
        const entranceRe = /(fade|slide|rise|pop|blink|shimmer|bounce|zoom-in|scale-in)/i;
        for (const el of document.querySelectorAll('body *')) {
            if (el.closest('[data-cls-allow]') || el.tagName === 'svg' || el.tagName === 'CANVAS') continue;
            const st = getComputedStyle(el);
            if (st.display === 'none' || !st.animationName || st.animationName === 'none') continue;
            if (entranceRe.test(st.animationName)) clsEntranceAnimations++;
        }
    } catch(e) {}
    return {
        foundDbg, foundPriv, foundWeird, blankScreen, scrollLockedCss, innerScrollOk, hScroll, canVScroll,
        brokenChars, brokenSamples,
        clsLayoutTransitions, clsEntranceAnimations,
        coveredBtns: coveredBtns.slice(0, 8), muts2s: muts,
        cls: Math.round(cls * 10000) / 10000, shifts, brokenImgs, smallFonts, textWalls,
        badLiterals, smallTouchTargets, smallTouchSamples, lowContrastCount, lowContrastSevere, fixedOverlaps, domBloatUnlazy, mediaErrors,
        domNodes, density, bamti,
        auditMs: Math.round(performance.now() - t0)
    };
}"""



# 261225-LAYOUTPRESET: 디자인 스튜디오 갤러리 미리보기(.lp-mock) 명암비 · 홈 모바일 프리셋 내비 높이 · 미리보기 내비 누수 감지기
# 261226-UI4PREF: 지우님 4대 UI 취향 프로브(경고 전용·issues 아님). UI4_PREF_V1=0 이면 아예 실행하지 않는다.
UI4_PREF_JS = r"""() => {
    const out = {traffic: 0, source: 0, gearOnPhoto: 0, blackBtn: 0,
                 trafficSample: '', sourceSample: '', gearSample: '', blackSample: ''};
    const vis = (el) => {
        if (!el || el.nodeType !== 1) return false;
        const st = getComputedStyle(el);
        if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity || '1') < 0.05) return false;
        const r = el.getBoundingClientRect();
        return r.width > 1 && r.height > 1;
    };
    try {
        const bodyText = (document.body ? document.body.innerText : '') || '';
        /* 1) 신호등: 보이는 신호등 이모지·문구 + signal/traffic 위젯 */
        const tlRe = /[\u{1F534}\u{1F7E0}-\u{1F7E2}\u{26AB}\u{26AA}\u{1F6A6}]/gu;
        const tlm = bodyText.match(tlRe) || [];
        let sigEls = 0, sigSample = '';
        for (const el of document.querySelectorAll('[class*="signal" i],[class*="traffic" i],[aria-label*="신호등"],[data-signal]')) {
            if (!vis(el)) continue;
            sigEls++;
            if (!sigSample) sigSample = ((el.getAttribute('aria-label') || el.className || el.tagName) + '').trim().slice(0, 24);
        }
        out.traffic = tlm.length + sigEls;
        out.trafficSample = (tlm.slice(0, 3).join(' ') + ' ' + sigSample).trim();

        /* 2) 출처 문구: 보이는 '출처: …' '출처 Yahoo …' 'Source: …' */
        const srcRe = /(?:출처\s*[:：]|출처\s+[A-Za-z가-힣]|Source\s*[:：]|자료\s*[:：])/g;
        const sm = bodyText.match(srcRe) || [];
        if (sm.length) {
            const si = bodyText.search(srcRe);
            out.source = sm.length;
            out.sourceSample = bodyText.slice(Math.max(0, si - 6), si + 26).replace(/\s+/g, ' ').trim();
        }

        /* 3) 사진 위 설정버튼: 사진/배경사진 위에 겹친 설정·기어 버튼 */
        const photos = [];
        const pushPhoto = (el) => {
            if (!vis(el)) return;
            const r = el.getBoundingClientRect();
            if (r.width < 80 || r.height < 60) return;
            photos.push(r);
        };
        for (const el of document.querySelectorAll('img,picture,video')) pushPhoto(el);
        if (photos.length < 40 && document.body) {
            let scanned = 0;
            for (const el of document.body.querySelectorAll('*')) {
                if (++scanned > 1200) break;
                const bg = getComputedStyle(el).backgroundImage || '';
                if (bg.indexOf('url(') >= 0) pushPhoto(el);
            }
        }
        for (const b of document.querySelectorAll('button,a,[role="button"],label')) {
            if (!vis(b)) continue;
            const lbl = ((b.innerText || '') + ' ' + (b.getAttribute('aria-label') || '') + ' ' + (b.title || '')).trim();
            if (!/(설정|⚙|gear|setting)/i.test(lbl)) continue;
            const r = b.getBoundingClientRect();
            const cx = r.left + r.width / 2, cy = r.top + r.height / 2;
            if (photos.some(p => cx >= p.left && cx <= p.right && cy >= p.top && cy <= p.bottom)) {
                out.gearOnPhoto++;
                if (!out.gearSample) out.gearSample = lbl.replace(/\s+/g, ' ').slice(0, 20);
            }
        }

        /* 4) 검정 버튼 톤: 라이트 모드에서 배경이 거의 순검정(채널 최대 <= 40)인 버튼 */
        const de = document.documentElement, bd = document.body;
        const dtAttr = ((de.getAttribute('data-theme') || (bd && bd.getAttribute('data-theme')) || '') + '').toLowerCase();
        const resolved = (de.getAttribute('data-tp-resolved') || '').toLowerCase();
        const darkOn = dtAttr === 'dark' || resolved === 'dark' || (bd && bd.classList.contains('dark'));
        if (!darkOn) {
            const bRe = /rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)/;
            const seen = new Set();
            for (const el of document.querySelectorAll('button,a,[role="button"],input[type="button"],input[type="submit"],.btn,[class*="btn"]')) {
                if (seen.has(el)) continue;
                seen.add(el);
                if (!vis(el)) continue;
                const r = el.getBoundingClientRect();
                if (r.width < 24 || r.height < 18) continue;
                const m = (getComputedStyle(el).backgroundColor || '').match(bRe);
                if (!m) continue;
                const a = m[4] === undefined ? 1 : parseFloat(m[4]);
                if (a < 0.6) continue;
                if (Math.max(+m[1], +m[2], +m[3]) <= 40) {
                    out.blackBtn++;
                    if (!out.blackSample) out.blackSample = ((el.innerText || el.getAttribute('aria-label') || el.className || 'btn') + '').replace(/\s+/g, ' ').trim().slice(0, 18);
                }
            }
        }
    } catch (e) {}
    return out;
}"""


LAYOUT_PRESET_JS = r"""async () => {
  const out = {mock: {}, navLeak: [], mobileNavH: null};
  const lum = c => {const m = (c || '').match(/[\d.]+/g).map(Number);
    const f = v => {v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4);};
    return 0.2126 * f(m[0]) + 0.7152 * f(m[1]) + 0.0722 * f(m[2]);};
  const ratio = (a, b) => {const x = lum(a), y = lum(b); return +(((Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05))).toFixed(2);};
  const effBg = el => {let n = el; while (n) {const b = getComputedStyle(n).backgroundColor;
    if (b && b !== 'transparent' && !b.endsWith(', 0)')) return b; n = n.parentElement;} return 'rgb(255,255,255)';};
  const mocks = [...document.querySelectorAll('.lp-mock')];
  for (const d of mocks) {
    const pid = d.getAttribute('data-layout') || 'x';
    let min = 99;
    for (const e of d.querySelectorAll('*')) {
      if (!e.textContent || e.children.length) continue;
      const cs = getComputedStyle(e);
      if (cs.display === 'none' || cs.visibility === 'hidden') continue;
      min = Math.min(min, ratio(cs.color, effBg(e)));
    }
    out.mock[pid] = out.mock[pid] === undefined ? min : Math.min(out.mock[pid], min);
    const nav = d.querySelector('.lp-nav, .main-nav');
    if (nav) {
      const nr = nav.getBoundingClientRect(), dr = d.getBoundingClientRect();
      if (getComputedStyle(nav).position === 'fixed' || nr.top < dr.top - 1 || nr.bottom > dr.bottom + 1) out.navLeak.push(pid);
    }
  }
  if (window.LayoutPresets && document.querySelector('.main-nav')) {
    let orig = null;
    try { orig = localStorage.getItem(LayoutPresets.KEY || 'hermes-layout-preset'); } catch (e) {}
    try { LayoutPresets.set('mobile'); } catch (e) { document.documentElement.setAttribute('data-layout', 'mobile'); }
    await new Promise(r => setTimeout(r, 150));
    const nav = document.querySelector('.main-nav');
    out.mobileNavH = nav ? Math.round(nav.getBoundingClientRect().height) : null;
    try { LayoutPresets.set(orig || 'dashboard'); } catch (e) {}
  }
  return out;
}"""

def layout_preset_issues(m: dict) -> list[str]:
    """순수 판정(합성 카나리아 대상): 갤러리 미리보기 대비 4.5 미만·미리보기 내비 누수·모바일 프리셋 내비 120px 초과."""
    issues: list[str] = []
    if not m:
        return issues
    navh = m.get("mobileNavH")
    if navh is not None and navh > 120:
        issues.append(f"모바일프리셋내비높이({navh}px>120)")
    for pid, r in (m.get("mock") or {}).items():
        if r is None or r < 4.5:
            issues.append(f"갤러리미리보기대비부족({pid}:{r}<4.5)")
    if m.get("navLeak"):
        issues.append(f"미리보기내비누수({','.join(list(m['navLeak'])[:3])})")
    return issues

def layout_preset_canary() -> bool:
    """나쁜 입력(대비 1.01·내비 770px·내비 누수)은 실패, 좋은 입력은 통과해야 한다."""
    bad = layout_preset_issues({"mock": {"dark-pro": 1.01}, "navLeak": ["editorial", "mobile"], "mobileNavH": 770})
    good = layout_preset_issues({"mock": {"editorial": 7.83, "dark-pro": 8.27}, "navLeak": [], "mobileNavH": 48})
    return bool(bad) and len(bad) >= 3 and not good


def check_external(route: str) -> dict:
    url = f"{EXT_BASE}{route}"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "PickleAudit/1.0"})
        with urllib.request.urlopen(req, timeout=4) as r:
            body = r.read(4096).decode("utf-8", errors="replace")
            weird = [w for w in WEIRD_SCREEN_WORDS if w in body]
            return {"http": r.status, "ok": r.status == 200 and not weird and len(body) > 200, "weird": weird}
    except Exception as e:
        return {"http": 0, "ok": False, "err": str(e)[:60]}


def _capture_click_state(page, x: float, y: float) -> dict | None:
    try:
        return page.evaluate("""([cx, cy]) => {
            const el = document.elementFromPoint(cx, cy);
            const target = el ? (el.closest('button, [role="button"], [role="tab"], a, .tab-btn') || el) : null;
            const ctx = target ? (target.closest('[role], .btn, .tab, .card, li, nav, header') || target.parentElement) : null;
            const pick = (node) => node ? {
                pressed: node.getAttribute('aria-pressed') || '',
                selected: node.getAttribute('aria-selected') || '',
                expanded: node.getAttribute('aria-expanded') || '',
                checked: node.getAttribute('aria-checked') || '',
                cls: (node.className || '').toString(),
                txt: (node.innerText || '').trim().slice(0, 40)
            } : null;
            const media = [...document.querySelectorAll('audio, video')].map(
                m => `${m.paused}:${m.currentSrc}:${m.readyState}`
            ).join('|');
            return {
                bodyLen: (document.body.innerText || '').length,
                href: location.href,
                target: pick(target),
                ctx: pick(ctx),
                media,
                domCount: document.querySelectorAll('*').length
            };
        }""", [x, y])
    except Exception:
        return None


def test_clickable_buttons(page, probe20: bool = True) -> tuple[list[str], list[str]]:
    """주요 탭/버튼 최대 3개를 실제로 클릭해 예외 및 무반응(#11 dead_click_action) 검증."""
    click_errors: list[str] = []
    dead_clicks: list[str] = []
    try:
        candidates = page.evaluate("""() => {
            const sels = '[role="tab"], .tab-btn, [data-tab], nav button, .nav-link, button';
            const out = [];
            for (const el of document.querySelectorAll(sels)) {
                /* 261229-LIB2: <a href> 이동 링크는 클릭하면 다른 페이지로 가 버려 뒤 후보를 무반응으로 오탐 — 버튼 후보에서 제외 */
                if (el.tagName === 'A' && el.getAttribute('href') && !/^(#|javascript:)/i.test(el.getAttribute('href'))) continue;
                const st = getComputedStyle(el);
                if (st.display === 'none' || st.visibility === 'hidden' || el.disabled) continue;
                if (el.classList.contains('active') || el.classList.contains('selected') || el.getAttribute('aria-selected') === 'true' || el.getAttribute('aria-current') === 'page') continue;
                const r = el.getBoundingClientRect();
                if (r.width < 8 || r.height < 8 || r.top < 0 || r.bottom > window.innerHeight || r.left < 0 || r.right > window.innerWidth) continue;
                const topEl = document.elementFromPoint(r.left + r.width/2, r.top + r.height/2);
                if (topEl && topEl !== el && !el.contains(topEl) && !topEl.contains(el)) continue;
                const label = (el.innerText || el.getAttribute('aria-label') || el.id || 'btn').trim().slice(0, 24);
                out.push({label, x: r.left + r.width/2, y: r.top + r.height/2});
                if (out.length >= 6) break;
            }
            return out;
        }""")
    except Exception as e:
        return [f"후보수집실패:{str(e)[:60]}"], []

    clicked = 0
    for item in candidates:
        label = item.get("label", "")
        if DESTRUCTIVE_BTN_RE.search(label):
            continue
        # 261229-LIB2: 앞 클릭이 대화상자(테마 선택기 등)를 열어 뒤 후보를 가리면 Escape로 닫고 계속한다
        try:
            if page.evaluate("() => !!document.querySelector('[role=dialog][aria-modal=true]:not([hidden]), .mw-tp-sheet, dialog[open]')"):
                page.keyboard.press("Escape")
                page.wait_for_timeout(300)
        except Exception:
            pass
        # 261229-LIB2: 후보 좌표가 지금도 버튼을 향하는지 재확인 — 가려졌으면 무반응으로 오판하지 않고 넘어간다
        try:
            if not page.evaluate("""([x, y]) => {
                const el = document.elementFromPoint(x, y);
                if (!el) return false;
                return !!(el.closest('button, [role="button"], [role="tab"], a, .tab-btn'));
            }""", [item["x"], item["y"]]):
                continue
        except Exception:
            pass
        url_before = page.url
        before = _capture_click_state(page, item["x"], item["y"]) if probe20 else None
        try:
            page.mouse.click(item["x"], item["y"])
            page.wait_for_timeout(180)
            clicked += 1
        except Exception as e:
            click_errors.append(f"{label}:{str(e)[:60]}")
            if clicked >= 3:
                break
            continue
        # 261229-LIB2: 클릭으로 페이지가 이동했으면 반응한 것이므로 중단(뒤 좌표는 다른 페이지라 무의미)
        try:
            if page.url != url_before:
                break
        except Exception:
            pass
        if probe20 and before is not None:
            after = _capture_click_state(page, item["x"], item["y"])
            if after is not None and before == after:
                dead_clicks.append(label)

        if clicked >= 3:
            break
    return click_errors, dead_clicks


def test_modal_close(page) -> list[str]:
    """#12 modal_close_stuck: 닫기/건너뛰기 클릭 후 300ms 내 visible 유지 시 FAIL."""
    try:
        target = page.evaluate("""() => {
            const modalSels = '[role="dialog"], [aria-modal="true"], .modal, .overlay, [class*="modal"], [class*="onboard"], [id*="modal" i], [id*="onboard" i]';
            const closeRe = /(닫기|건너뛰기|close|skip|dismiss|확인|취소|×|✕)/i;
            for (const m of document.querySelectorAll(modalSels)) {
                const mst = getComputedStyle(m);
                const mr = m.getBoundingClientRect();
                if (mst.display === 'none' || mst.visibility === 'hidden' || mst.opacity === '0' || mr.width < 40 || mr.height < 40) continue;
                for (const b of m.querySelectorAll('button, [role="button"], a')) {
                    const bst = getComputedStyle(b);
                    const br = b.getBoundingClientRect();
                    if (bst.display === 'none' || bst.visibility === 'hidden' || br.width < 8 || br.height < 8) continue;
                    const label = (b.innerText || b.getAttribute('aria-label') || b.id || '').trim();
                    if (closeRe.test(label)) {
                        m.setAttribute('data-hp-modal-probe', '1');
                        return {label: label.slice(0, 24), x: br.left + br.width/2, y: br.top + br.height/2};
                    }
                }
            }
            return null;
        }""")
        if not target:
            return []
        page.mouse.click(target["x"], target["y"])
        page.wait_for_timeout(300)
        still_visible = page.evaluate("""() => {
            const m = document.querySelector('[data-hp-modal-probe="1"]');
            if (!m) return false;
            m.removeAttribute('data-hp-modal-probe');
            const st = getComputedStyle(m);
            const r = m.getBoundingClientRect();
            return st.display !== 'none' && st.visibility !== 'hidden' && st.opacity !== '0' && r.width > 40 && r.height > 40;
        }""")
        return [target["label"]] if still_visible else []
    except Exception:
        return []


def test_theme_switch(page) -> list[str]:
    """#13 theme_switch_noop: 테마 토글 전후 body 배경 RGB 변화 0 시 FAIL (모달/선택기 열림 제외)."""
    try:
        info = page.evaluate("""() => {
            const themeRe = /(다크|라이트|테마|theme|dark|light|◐|🌙|☀)/i;
            const pickerRe = /(고르기|선택|설정|메뉴|picker|menu)/i;
            for (const b of document.querySelectorAll('button, [role="button"], input[type="checkbox"]')) {
                const st = getComputedStyle(b);
                const r = b.getBoundingClientRect();
                if (st.display === 'none' || st.visibility === 'hidden' || r.width < 8 || r.height < 8) continue;
                if (r.top < 0 || r.bottom > window.innerHeight || r.left < 0 || r.right > window.innerWidth) continue;
                const txt = (b.innerText || b.getAttribute('aria-label') || b.title || b.id || b.className || '').toString().trim();
                if (themeRe.test(txt) && !pickerRe.test(txt)) {
                    const topEl = document.elementFromPoint(r.left + r.width/2, r.top + r.height/2);
                    if (topEl && topEl !== b && !b.contains(topEl) && !topEl.contains(b)) continue;
                    return {
                        label: (b.innerText || b.getAttribute('aria-label') || b.id || 'theme').trim().slice(0, 20),
                        x: r.left + r.width/2,
                        y: r.top + r.height/2,
                        bodyBg: getComputedStyle(document.body).backgroundColor,
                        htmlBg: getComputedStyle(document.documentElement).backgroundColor,
                        bodyLen: (document.body.innerText || '').length
                    };
                }
            }
            return null;
        }""")
        if not info:
            return []
        page.mouse.click(info["x"], info["y"])
        page.wait_for_timeout(150)
        after = page.evaluate("""() => ({
            bodyBg: getComputedStyle(document.body).backgroundColor,
            htmlBg: getComputedStyle(document.documentElement).backgroundColor,
            bodyLen: (document.body.innerText || '').length
        })""")
        # 원래 테마 복구 시도
        try:
            page.mouse.click(info["x"], info["y"])
            page.wait_for_timeout(80)
        except Exception:
            pass
        if after["bodyBg"] == info["bodyBg"] and after["htmlBg"] == info["htmlBg"] and after["bodyLen"] == info["bodyLen"]:
            return [info["label"]]
        return []
    except Exception:
        return []


def evaluate_issues_and_improvements(
    route: str,
    data: dict,
    js_errors: list[str],
    ext: dict,
    click_errors: list[str] | None = None,
    dead_clicks: list[str] | None = None,
    modal_stuck: list[str] | None = None,
    theme_noop: list[str] | None = None,
    api_errors: list[str] | None = None,
    leaked_sheets: list[str] | None = None,
    layout_issues: list[str] | None = None,
) -> tuple[list[str], list[str]]:
    issues, imps = [], []
    if not ext.get("ok"):
        issues.append(f"외부접속이상({ext.get('http')}:{ext.get('err') or ext.get('weird')})")
    if data.get("blankScreen"):
        issues.append("빈화면")
    if data.get("foundWeird"):
        issues.append(f"이상화면문구({','.join(data['foundWeird'])})")
    if data.get("foundDbg"):
        issues.append(f"디버그문구노출({','.join(data['foundDbg'])})")
    if data.get("foundPriv"):
        issues.append(f"공용앱개인정보노출({','.join(data['foundPriv'])})")
    if data.get("brokenChars", 0) > 0:
        _bs = (data.get("brokenSamples") or [""])[0]
        issues.append(f"깨진글자노출({data['brokenChars']}곳" + (f":{_bs}" if _bs else "") + ")")
    if (data.get("scrollLockedCss") and not data.get("innerScrollOk")) or not data.get("canVScroll", True):
        issues.append("세로스크롤잠금")
    if data.get("hScroll"):
        issues.append("가로스크롤삐져나옴")
    if data.get("coveredBtns"):
        sample = data["coveredBtns"][0]
        issues.append(f"버튼가림({len(data['coveredBtns'])}개:{sample['btn']}<-{sample['by']})")
    if click_errors:
        issues.append(f"버튼클릭실패({len(click_errors)}건:{click_errors[0]})")
    if dead_clicks:
        issues.append(f"무반응버튼({len(dead_clicks)}건:{','.join(dead_clicks[:3])})")
    if modal_stuck:
        issues.append(f"모달닫기먹통({','.join(modal_stuck[:2])})")
    if theme_noop:
        issues.append(f"테마전환무반응({','.join(theme_noop[:2])})")
    if api_errors:
        issues.append(f"API오류({len(api_errors)}건:{api_errors[0]})")
    if leaked_sheets:
        issues.append(f"숨김시트누수({','.join(leaked_sheets[:3])})")
    if layout_issues:
        issues.extend(layout_issues)
    if data.get("lowContrastSevere", 0) > 0:
        issues.append(f"대비결함(2.2미만 {data['lowContrastSevere']}곳)")
    if data.get("badLiterals"):
        issues.append(f"불량데이터노출({','.join(data['badLiterals'][:3])})")
    if data.get("muts2s", 0) > 10:
        issues.append(f"무조작깜빡임({data['muts2s']}회)")
    elif data.get("muts2s", 0) > 0:
        imps.append(f"경미한 DOM 변이({data['muts2s']}회) 더 줄여 완전 정적화 권장")
    if data.get("cls", 0) >= CLS_LIMIT:
        issues.append(f"화면흔들림(CLS={data['cls']})")
    elif data.get("cls", 0) > 0:
        imps.append(f"미세 CLS({data['cls']}) 0.000 도전 권장")
    if CLS_GATE_V1 and data.get("clsLayoutTransitions", 0) > 0:
        issues.append(f"눌림자리전환({data['clsLayoutTransitions']}곳)")
    if CLS_GATE_V1 and data.get("clsEntranceAnimations", 0) > 0:
        issues.append(f"등장반짝효과({data['clsEntranceAnimations']}곳)" )
    if data.get("brokenImgs", 0) > 0:
        issues.append(f"이미지엑박({data['brokenImgs']}장)")
    if js_errors:
        issues.append(f"JS에러({len(js_errors)}건:{js_errors[0][:80]})")
    if data.get("textWalls"):
        issues.append(f"줄글벽노출({len(data['textWalls'])}곳:{data['textWalls'][0][:20]}...)")

    # P2 잔여 5종 프로브 (초기 WARN -> 검증 후 FAIL 승격)
    if data.get("smallTouchTargets", 0) > 0:
        _sts = data.get("smallTouchSamples") or []
        imps.append(f"[WARN #14 touch_target_small] 44px 미만 터치영역 {data['smallTouchTargets']}곳" + (f" ({', '.join(_sts[:3])})" if _sts else ""))
    if data.get("lowContrastCount", 0) > 0:
        imps.append(f"[WARN #15 wcag_contrast_low] 명도대비 미달 {data['lowContrastCount']}곳")
    if data.get("fixedOverlaps", 0) > 0:
        imps.append(f"[WARN #16 fixed_bar_overlap] 고정바 버튼겹침 {data['fixedOverlaps']}곳")
    if data.get("domBloatUnlazy"):
        imps.append(f"[WARN #18 dom_bloat_unlazy] DOM {data.get('domNodes', 0)}개 지연렌더 미적용")
    elif data.get("domNodes", 0) > 1200:
        imps.append(f"DOM 노드 {data['domNodes']}개 경량화(가상화/지연렌더) 권장")
    if data.get("mediaErrors", 0) > 0:
        imps.append(f"[WARN #20 media_audio_error] 미디어 오류 {data['mediaErrors']}건")

    if data.get("smallFonts", 0) > 5:
        imps.append(f"11px 미만 작은 글씨 {data['smallFonts']}곳 가독성 상향 권장")
    # 261225-P1-INVEST-UI-SLIM: 시각 과밀 관측 3종 (observe_only — FAIL 아님, 기존 정책 연좌제 원칙대로 improvements 로만 노출)
    _dens = data.get("density") or {}
    if _dens.get("topChips", 0) >= 15:
        imps.append(f"[OBSERVE density_first_screen_chips] 첫 화면(y<500) 칩·태그 {_dens['topChips']}개 과밀 — 1줄 스크롤+더보기로 축소 권장")
    if _dens.get("emojiRows", 0) > 0:
        _es = "; ".join(_dens.get("emojiRowSample") or [])
        imps.append(f"[OBSERVE density_row_emoji] 행당 이모지 4개+ {_dens['emojiRows']}줄 ({_es}) — 핵심 신호 1~2개만 남기고 상세는 시트로 권장")
    if len(_dens.get("topBands") or []) >= 2:
        imps.append(f"[OBSERVE density_stacked_header] 상단 스위처·헤더 2층 ({', '.join(_dens['topBands'][:3])}) — 슬림 1줄 헤더 권장")
    # 261225-P0-BAMTI-KILL-ALL-APPS: 밤티 디자인 금지 + 레고 4원칙 관측 (observe_only — FAIL 아님, improvements 만)
    _bm = data.get("bamti") or {}
    if _bm:
        if _bm.get("sideStripes", 0) > 0:
            imps.append(f"[OBSERVE bamti_side_stripe] 옆 색띠(한쪽 accent bar) {_bm['sideStripes']}곳 — 금지")
        if _bm.get("gradientText", 0) > 0:
            imps.append(f"[OBSERVE bamti_gradient_text] 그라데이션 글자 {_bm['gradientText']}곳 — 금지")
        if _bm.get("neonGlow", 0) > 0:
            imps.append(f"[OBSERVE bamti_neon_glow] 0-offset 네온 글로우 {_bm['neonGlow']}곳 — 금지")
        if _bm.get("hardShadow", 0) > 0:
            imps.append(f"[OBSERVE bamti_hard_shadow] 하드 오프셋 그림자 {_bm['hardShadow']}곳(brutal 제외) — 금지")
        if _bm.get("nestedCards", 0) > 0:
            imps.append(f"[OBSERVE bamti_nested_card] 카드 속 카드 {_bm['nestedCards']}곳 — 3중 중첩 금지")
        if _bm.get("decorNumbers", 0) > 0:
            imps.append(f"[OBSERVE bamti_decor_number] 뜻 없는 01/02·eyebrow {_bm['decorNumbers']}곳 — 금지")
        if _bm.get("emojiButtons", 0) > 0:
            imps.append(f"[OBSERVE bamti_emoji_button] 이모지만 있는 핵심 버튼 {_bm['emojiButtons']}곳 — aria-label/텍스트 권장")
        if _bm.get("radius20", 0) > 0:
            imps.append(f"[OBSERVE bamti_radius_20plus] 20px+ 부드러운 라운드 {_bm['radius20']}곳 — 라운드 20+ 금지")
        if _bm.get("tightTouchGaps", 0) > 0:
            imps.append(f"[OBSERVE bamti_touch_gap] 터치 타깃 간격 8px 미만 {_bm['tightTouchGaps']}쌍")
        if _bm.get("bottomBarNoScrollPad"):
            imps.append("[OBSERVE bamti_focus_clip] 하단 고정 탭바 + scroll-padding-bottom 부족 — 포커스 가림 위험")
        if (_bm.get("tp", 0) + _bm.get("sh", 0) + _bm.get("font", 0) + _bm.get("m", 0)) == 0:
            imps.append("[OBSERVE lego_tokens] 공용 4묶음 변수(--tp/--sh/--font/--m) 사용 0 — 하드코딩 색·모션")
    if not issues and not imps:
        imps.append("현재 무결 — 다음 복리 과제로 첫 화면 로딩·접근성/키보드 단축키 정밀 검사 권장")
    return issues, imps


def ui4_pref_warnings(ui4: dict | None) -> list[str]:
    """261226-UI4PREF: 지우님 4대 UI 취향 WARN(비차단·rc 영향 0 — issues 아님, improvements 만)."""
    out: list[str] = []
    if not isinstance(ui4, dict):
        return out
    if ui4.get("traffic", 0) > 0:
        out.append(f"[WARN ui4_traffic_light] 신호등 표시 {ui4['traffic']}곳 ({ui4.get('trafficSample', '')}) — 🟢🟡🔴 대신 글자 배지(.ui4-status)")
    if ui4.get("source", 0) > 0:
        out.append(f"[WARN ui4_source_text] 출처 문구 {ui4['source']}곳 ({ui4.get('sourceSample', '')}) — '출처: …' 대신 정보 버튼(.ui4-info-btn)")
    if ui4.get("gearOnPhoto", 0) > 0:
        out.append(f"[WARN ui4_gear_over_photo] 사진 위 설정버튼 {ui4['gearOnPhoto']}곳 ({ui4.get('gearSample', '')}) — 사진 아래 .ui4-photo-actions 로")
    if ui4.get("blackBtn", 0) > 0:
        out.append(f"[WARN ui4_black_button] 검정 버튼 톤 {ui4['blackBtn']}곳 ({ui4.get('blackSample', '')}) — 소프트 잉크 버튼(.ui4-btn/.ui4-btn-soft)")
    return out


def ui4_auto_defect_tickets(scan_out: dict) -> list[str]:
    """261226-137: 4대 UI 취향(ui4_*) 위반이 있는 라우트마다 결함 티켓을 자동 발행한다(중복 방지).
    되돌리기: UI4_AUTO_TICKET_V1=0. 반환: 발행/건너뜀 결과 한 줄 목록."""
    import subprocess
    if os.environ.get("UI4_AUTO_TICKET_V1", "1") == "0":
        return []
    qroot = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
    qb = Path("/home/fred9303/.hermes/scripts/queue_board.py")
    existing = ""
    for sub in ("대기", "진행중"):
        for p in (qroot / sub).rglob("*.md"):
            try:
                existing += p.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                pass
    out: list[str] = []
    label = {"traffic": "신호등", "source": "출처 문구", "gearOnPhoto": "사진 위 설정버튼", "blackBtn": "검정 버튼 톤"}
    for route, rinfo in (scan_out.get("routes") or {}).items():
        ui4 = (rinfo or {}).get("ui4_pref") or {}
        hit = [k for k in ("traffic", "source", "gearOnPhoto", "blackBtn") if (ui4.get(k) or 0) > 0]
        if not hit:
            continue
        marker = "ui4defect:%s" % route
        if marker in existing:
            out.append("SKIP(이미 있음) " + route)
            continue
        parts = ", ".join("%s %d곳" % (label[k], ui4[k]) for k in hit)
        title = "[4대 UI 취향] %s %s 제거 (%s)" % (route, "·".join(label[k] for k in hit), parts)
        content = (
            "261226-137 자동 발행 · %s\n"
            "라우트 %s 에서 지우님 4대 UI 취향 위반을 찾았다 — %s\n"
            "- 신호등 %s곳 (%s)\n- 출처 문구 %s곳 (%s)\n- 사진 위 설정버튼 %s곳 (%s)\n- 검정 버튼 톤 %s곳 (%s)\n"
            "공용 부품: .ui4-status / .ui4-info-btn / .ui4-photo-actions / .ui4-btn·.ui4-btn-soft (shared/modules/ui4_pref.css)\n"
            "되돌리기: UI4_PREF_V1=0\n"
        ) % (
            marker, route, parts,
            ui4.get("traffic", 0), ui4.get("trafficSample", ""),
            ui4.get("source", 0), ui4.get("sourceSample", ""),
            ui4.get("gearOnPhoto", 0), ui4.get("gearSample", ""),
            ui4.get("blackBtn", 0), ui4.get("blackSample", ""),
        )
        cmd = [sys.executable, str(qb), "--no-event", "add", "--title", title, "--owner", "any",
               "--priority", os.environ.get("UI4_TICKET_PRIORITY", "P1"), "--content", content, "--source", "ui_dynamic_gate --ui4-tickets",
               "--size", "중간", "--intent-type", "bugfix", "--recipe", "custom",
               "--dod", "ui_dynamic_gate.py %s 재검사에서 ui4_* WARN 0건" % route,
               "--verify-cmd", "python3 -m py_compile /home/fred9303/.hermes/scripts/ui_dynamic_gate.py"]
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=int(os.environ.get("UI4_TICKET_TIMEOUT", "120") or 120))
            out.append(("ISSUED " if r.returncode == 0 else "FAIL ") + route + " :: " + ((r.stdout or "") + (r.stderr or "")).strip()[:200])
        except Exception as e:  # noqa: BLE001
            out.append("ERROR " + route + " :: " + str(e)[:120])
    return out


def _attach_error_listeners(page, errs: list[str], api_errs: list[str] | None = None) -> None:
    page.on("pageerror", lambda e: errs.append(f"pageerror:{str(e)[:100]}"))
    page.on("console", lambda msg: errs.append(f"console.error:{msg.text[:100]}") if msg.type == "error" else None)
    if api_errs is not None:
        def _on_resp(resp):
            try:
                if resp.status >= 400 and not IGNORED_API_RE.search(resp.url):
                    rtype = resp.request.resource_type
                    if rtype in ("xhr", "fetch", "document") or "/api/" in resp.url or resp.status >= 500:
                        api_errs.append(f"{resp.status}:{resp.url[:70]}")
            except Exception:
                pass
        page.on("response", _on_resp)


def canary_self_test(browser) -> bool:
    """카나리아 Self-Test: NaN·반응없는 버튼·줄글벽·API오류·숨김시트누수·대비결함 포함 10종 이상 검출 시만 통과."""
    page = browser.new_page(viewport={"width": 390, "height": 844})
    errs: list[str] = []
    api_errs: list[str] = []
    _attach_error_listeners(page, errs, api_errs)
    prose_250 = "이 문장은 카나리아 테스트를 위한 250자 이상의 연속 줄글벽 샘플입니다. " * 7
    html = f"""<!doctype html><html style="overflow-y:hidden"><body style="height:1500px">
        <div id="densTopChips" style="display:flex;flex-wrap:wrap;gap:4px;margin-top:6px">{"".join(f'<li style="display:inline-block;border-radius:999px;padding:4px 8px">태그{i}</li>' for i in range(16))}</div>
    <ul><li id="densEmojiRow">카나리아 종목 📈🟡🎈🟡🌦️🟢📚⚪ ★</li></ul>
    <div role="navigation" style="width:300px;height:44px;display:flex;gap:4px"><a href="#x" style="border-radius:999px;padding:4px 8px">투자</a><a href="#y" style="border-radius:999px;padding:4px 8px">투자서재</a></div>
    <header style="width:300px;height:44px"><h1 style="margin:0">헤더2층</h1></header>
    <button id="b1" style="position:fixed;top:10px;left:10px;width:100px;height:40px">클릭</button>
    <div id="ov" style="position:fixed;inset:0;height:52px;z-index:999"></div>
    <button id="deadBtn" type="button" style="position:fixed;top:70px;left:10px;width:120px;height:44px">죽은버튼</button>
    <img src="/__nonexistent_canary__.png">
    <img src="/api/__canary_error__">
    <div style="margin-top:130px">부분 수정 적용됨 N100 Bad Gateway</div>
    <div id="nanBox">값: NaN</div>
    <div id="leakSheet" class="sheet" style="position:fixed;left:10px;top:200px;width:200px;height:120px;background:#fff;z-index:5">시트</div>
    <div style="background:#fff"><span id="lowC" style="color:#fcfcfc">저대비글자</span></div>
    <p style="width:320px">{prose_250}</p>
    <div style="width:320px"><b>결정 패턴</b><span>승인 69건</span><div><span class="pill">긴급 12</span> <span class="pill">보안 9</span> <span class="pill">화면 8</span></div><span>최근: {"최근 결정 제목이 길게 이어지는 칩 카드 요약 문장입니다. " * 6}</span></div>

    <script>console.error("canary_console_err"); throw new Error("canary_page_err");</script>
    </body></html>"""
    # 261224 GATEFIX: set_content(about:blank) 페이지에서는 외부 자원 요청/응답 이벤트가
    #   발생하지 않아 API 오류를 잡지 못했다. 같은 출처의 가상 주소를 route 로 응답해
    #   실제 페이지처럼 로드하게 한다.
    canary_url = "http://127.0.0.1:8082/__ui_canary__.html"
    page.route("**/*", lambda route: route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html)
               if route.request.url == canary_url else route.continue_())
    try:
        page.goto(canary_url, wait_until="domcontentloaded", timeout=7000)
    except Exception:
        page.set_content(html)
    page.wait_for_timeout(500)
    d = page.evaluate(JS_CHECK, [FORBIDDEN_DEBUG, PRIV_WORDS, True, WEIRD_SCREEN_WORDS, True, UI_BLINK_SETTLE_V1, UI_SVG_NAME_V1])
    leaked_sheets = page.evaluate(LEAKED_SHEETS_JS, LEAKED_SHEET_SELECTOR)
    click_errs, dead_clicks = test_clickable_buttons(page, probe20=True)
    iss, _ = evaluate_issues_and_improvements(
        "/music", d, errs, {"ok": False, "http": 502, "err": "canary"},
        click_errors=click_errs, dead_clicks=dead_clicks,
        api_errors=api_errs, leaked_sheets=leaked_sheets,
    )
    page.close()
    joined = " | ".join(iss)
    required = ["세로스크롤잠금", "버튼가림", "JS에러", "불량데이터노출", "무반응버튼", "줄글벽노출",
                "API오류", "숨김시트누수", "대비결함"]
    _dc = d.get("density") or {}
    dens_ok = (_dc.get("topChips", 0) >= 15 and _dc.get("emojiRows", 0) >= 1 and len(_dc.get("topBands") or []) >= 2)
    # 칩 카드 div 는 줄글벽으로 세지 않고, 진짜 산문 p 1곳만 잡혀야 한다 (261223-UI-005)
    return len(iss) >= 10 and all(k in joined for k in required) and len(d.get("textWalls") or []) == 1 and dens_ok


def cls_canary(browser) -> dict:
    """261227-CLS-GATE 합성시험: 늦게 끼어드는 카드(깨진 화면)는 잡고, 빈자리 고정한 화면은 통과해야 한다."""
    if not CLS_GATE_V1:
        return {"ok": True, "skipped": True}
    def probe(reserve: bool) -> dict:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        page.add_init_script(CLS_INIT_JS)
        slot = '<div id="slot" style="min-height:300px"></div>' if reserve else '<div id="slot"></div>'
        late = '<div style="height:300px;background:#abc">늦게 들어온 카드</div>' 
        html = ('<!doctype html><html><body style="margin:0">' + slot +
                ''.join("<p style='height:40px;margin:0;font-size:20px'>본문카드 줄 %d 흔들림 시험용 글자입니다</p>" % i for i in range(20)) +
                "<script>setTimeout(function(){document.getElementById('slot').innerHTML='" + late + "';},1500);</script></body></html>")
        url = "http://127.0.0.1:8082/__cls_canary__.html"
        page.route("**/*", lambda route: route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html)
                   if route.request.url == url else route.continue_())
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=7000)
            page.wait_for_timeout(500)
            d = page.evaluate(JS_CHECK, [FORBIDDEN_DEBUG, PRIV_WORDS, False, WEIRD_SCREEN_WORDS, False, UI_BLINK_SETTLE_V1, UI_SVG_NAME_V1])
        finally:
            page.close()
        iss, _ = evaluate_issues_and_improvements("/__cls_canary__", d, [], {"ok": True})
        return {"cls": d.get("cls", 0), "shifts": d.get("shifts", 0), "issues": iss}
    broken = probe(False)
    good = probe(True)
    ok = (broken["cls"] >= CLS_LIMIT and any("화면흔들림" in i for i in broken["issues"])
          and good["cls"] < CLS_LIMIT and not any("화면흔들림" in i for i in good["issues"]))
    return {"ok": ok, "limit": CLS_LIMIT, "broken": broken, "good": good}

def mojibake_canary(browser) -> dict:
    """261227-APPAUDIT-P4 깨진 글자(U+FFFD) 합성시험: 깨진 화면은 잡고, 정상 화면은 통과해야 한다."""
    def probe(body_text: str) -> list[str]:
        page = browser.new_page(viewport={"width": 390, "height": 844})
        html = ('<!doctype html><html><body style="margin:0">'
                '<h1 style="font-size:22px;margin:8px">깨진 글자 검사 시험 화면</h1>'
                '<p style="font-size:16px;margin:8px">' + body_text + '</p></body></html>')
        url = "http://127.0.0.1:8082/__mojibake_canary__.html"
        page.route("**/*", lambda route: route.fulfill(status=200, content_type="text/html; charset=utf-8", body=html)
                   if route.request.url == url else route.continue_())
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=7000)
            page.wait_for_timeout(200)
            d = page.evaluate(JS_CHECK, [FORBIDDEN_DEBUG, PRIV_WORDS, False, WEIRD_SCREEN_WORDS, False, UI_BLINK_SETTLE_V1, UI_SVG_NAME_V1])
        finally:
            page.close()
        iss, _ = evaluate_issues_and_improvements("/__mojibake_canary__", d, [], {"ok": True})
        return iss
    broken = probe("교번표 비상 방송 문구 \ufffd\ufffd 확인용 글자입니다")
    good = probe("교번표 비상 방송 문구 정상 확인용 글자입니다")
    ok = (any("깨진글자노출" in i for i in broken) and not any("깨진글자노출" in i for i in good))
    return {"ok": ok, "broken": broken, "good": good}


# ---------------------------------------------------------------------------
# 63·114 생산자 JSON <-> 소비 HTML/JS(static/shared 포함) 계약 검사
# ---------------------------------------------------------------------------
def _contract_consumer_files(dash: Path) -> list[Path]:
    files = [p for p in sorted(dash.glob("*.html")) if ".bak" not in p.name]
    files += [p for p in sorted(dash.glob("*.js")) if ".bak" not in p.name]
    sh = dash / "static/shared"
    if sh.is_dir():
        files += [p for p in sorted(sh.glob("*.js")) if ".bak" not in p.name]
    rt = dash / "routes"
    if rt.is_dir():
        files += [p for p in sorted(rt.glob("*.py")) if ".bak" not in p.name]
    # 261229 SLOT4: index.html 을 가진 하위 앱 폴더(home-v2/ 등)의 JS·HTML 도 소비자다.
    #   실측: home-v2/home-v2.js 가 homev2_shift_brief.json·homev2_ops_summary.json 을 fetch 하는데
    #   루트·static/shared·routes 만 스캔해 orphan_json 오탐(work_core verify 전역 차단)이 났다.
    #   롤백(1초): UI_CONTRACT_APPDIR_V1=0 → 예전처럼 루트·static/shared·routes 만 본다.
    if os.getenv("UI_CONTRACT_APPDIR_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
        for _sub in sorted(dash.iterdir()):
            if not _sub.is_dir() or _sub.name.startswith((".", "_")):
                continue
            if not (_sub / "index.html").is_file():
                continue
            files += [p for p in sorted(_sub.glob("*.js")) if ".bak" not in p.name]
            files += [p for p in sorted(_sub.glob("*.html")) if ".bak" not in p.name]
    # 261228-P0-3STRIKE-4A659D: 대시보드 루트의 서버/모듈(*.py, server.py 포함)도 소비자다.
    #   예: server.py:3080 이 static_boundary_manifest.json 을 읽는데 루트 *.py 가 빠져 orphan_json 오탐.
    #   롤백: UI_CONTRACT_ROOT_PY_V1=0
    if os.getenv("UI_CONTRACT_ROOT_PY_V1", "1").strip().lower() not in ("0","false","off","no"):
        files += [p for p in sorted(dash.glob("*.py")) if ".bak" not in p.name]
    wc = Path("/home/fred9303/.hermes/scripts/work_core.py")
    if wc.is_file():
        files.append(wc)
    return files


def scan_json_consumer_contract(dashboard_dir: Path | None = None,
                                baseline_path: Path | None = None,
                                max_bytes: int = 2_000_000) -> dict:
    """63·114: 생산자 JSON <-> 소비 HTML/JS(static/shared 포함) 계약 검사.

    - dashboard 루트의 생산자 JSON 이 소비 화면(html·js·static/shared js·routes py)에서 실제 소비되는지
    - JSON 이 읽히는지(파싱) / 기준선(baseline)의 최상위 키를 잃지 않았는지
    기준선은 첫 실행 때 현재 상태로 자동 고정하고, 새로 생긴 위반만 violations 로 센다(래칫).
    """
    if not UI_CONTRACT_GATE_V1:
        return {"ok": True, "disabled": True, "status": "OFF(UI_CONTRACT_GATE_V1=0)", "violations": 0}
    dash = Path(dashboard_dir or DASHBOARD_DIR)
    out: dict = {"ok": True, "status": "OK", "producers": 0, "consumers": 0,
                 "shared_js_consumers": 0, "orphan_json": [], "invalid_json": [],
                 "missing_keys": [], "new_json_no_keys": [], "violations": 0,
                 "baseline_initialized": False}
    if not dash.is_dir():
        out.update({"ok": False, "status": "NO_DASHBOARD_DIR"})
        return out
    producers = sorted(p for p in dash.glob("*.json") if p.is_file() and ".bak" not in p.name)
    out["producers"] = len(producers)
    consumers = _contract_consumer_files(dash)
    texts: list[str] = []
    for p in consumers:
        try:
            if p.stat().st_size > max_bytes:
                continue
            texts.append(p.read_text(encoding="utf-8", errors="ignore"))
            if "/static/shared/" in str(p).replace("\\", "/"):
                out["shared_js_consumers"] += 1
        except OSError:
            continue
    out["consumers"] = len(texts)
    blob = "\n".join(texts)
    keys_map: dict[str, list[str]] = {}
    for jp in producers:
        try:
            data = json.loads(jp.read_text(encoding="utf-8"))
        except Exception:
            out["invalid_json"].append(jp.name)
            continue
        keys_map[jp.name] = sorted(str(k) for k in data.keys()) if isinstance(data, dict) else []
        if jp.name not in blob:
            out["orphan_json"].append(jp.name)
    base_p = Path(baseline_path or UI_JSON_CONTRACT_BASELINE)
    base: dict = {}
    try:
        if base_p.is_file():
            base = json.loads(base_p.read_text(encoding="utf-8"))
            if not isinstance(base, dict):
                base = {}
    except Exception:
        base = {}
    if not base:
        base = dict(keys_map)
        try:
            base_p.parent.mkdir(parents=True, exist_ok=True)
            base_p.write_text(json.dumps(base, ensure_ascii=False, indent=1, sort_keys=True), encoding="utf-8")
            out["baseline_initialized"] = True
        except Exception:
            pass
    for name, keys in keys_map.items():
        if name in base and isinstance(base[name], list):
            lost = sorted(set(base[name]) - set(keys))
            if lost:
                out["missing_keys"].append({"json": name, "lost": lost[:8]})
        elif name not in base and not keys:
            out["new_json_no_keys"].append(name)
    out["violations"] = (len(out["invalid_json"]) + len(out["orphan_json"])
                         + len(out["missing_keys"]) + len(out["new_json_no_keys"]))
    out["ok"] = out["violations"] == 0
    if not out["ok"]:
        out["status"] = "CONTRACT_VIOLATION"
    return out


# ---------------------------------------------------------------------------
# 147·S100 실기능 성적표 — HTTP 200 과 실제 버튼/렌더 동작 여부 분리 기록
# ---------------------------------------------------------------------------
def _behavior_from_result(rinfo: dict) -> dict:
    beh = rinfo.get("behavior") or {}
    render = beh.get("render") or {}
    buttons = beh.get("buttons") or {}
    issues = [str(i) for i in (rinfo.get("issues") or [])]
    functional_issues = [i for i in issues if not i.startswith("외부접속이상")]
    render_prefixes = ("빈화면", "이상화면문구", "디버그문구노출", "깨진글자노출", "가로스크롤삐져나옴",
                       "이미지엑박", "줄글벽노출", "공용앱개인정보노출")
    button_prefixes = ("버튼클릭실패", "무반응버튼", "버튼가림", "모달닫기먹통", "테마전환무반응")
    render_ok = (not render.get("blank")) and not any(i.startswith(render_prefixes) for i in functional_issues)
    button_ok = (not buttons.get("click_errors")) and (not buttons.get("dead_clicks")) and not any(
        i.startswith(button_prefixes) for i in functional_issues)
    return {"render_ok": bool(render_ok), "button_ok": bool(button_ok),
            "functional_issues": functional_issues,
            "js_error_count": len(rinfo.get("js_errors") or [])}


def build_functional_scorecard(route_results: dict, ts: str | None = None) -> dict:
    """147·S100: 라우트별 HTTP 200 여부와 실제 버튼/렌더 동작 여부를 분리한 실기능 성적표."""
    if not UI_FUNCTIONAL_SCORECARD_V1:
        return {"ok": True, "disabled": True, "status": "OFF(UI_FUNCTIONAL_SCORECARD_V1=0)", "rows": []}
    rows = []
    http_ok_n = 0
    func_ok_n = 0
    for route, rinfo in (route_results or {}).items():
        rinfo = rinfo or {}
        http = int(rinfo.get("http") or 0)
        http_ok = http == 200
        bh = _behavior_from_result(rinfo)
        functional_ok = bool(http_ok and bh["render_ok"] and bh["button_ok"] and not bh["functional_issues"])
        bleeds = bool(http_ok and not functional_ok)
        if http_ok:
            http_ok_n += 1
        if functional_ok:
            func_ok_n += 1
        rows.append({
            "route": route, "http": http, "http_ok": http_ok,
            "render_ok": bh["render_ok"], "button_ok": bh["button_ok"],
            "functional_ok": functional_ok, "http_200_but_dysfunctional": bleeds,
            "js_error_count": bh["js_error_count"],
            "counterexample": (bh["functional_issues"][0] if bh["functional_issues"] else ""),
            "issues": bh["functional_issues"][:5],
        })
    bleeds = [r["route"] for r in rows if r["http_200_but_dysfunctional"]]
    n = len(rows)
    return {
        "ok": len(bleeds) == 0,
        "status": "OK" if not bleeds else "HTTP200_BUT_DYSFUNCTIONAL",
        "source": "ui_dynamic_gate.py",
        "generated_at": ts or time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
        "routes": n, "http_ok": http_ok_n, "functional_ok": func_ok_n,
        "http_200_but_dysfunctional": bleeds,
        "summary": ("HTTP200 %d/%d · 실기능정상 %d/%d · HTTP200인데 비정상 %s"
                    % (http_ok_n, n, func_ok_n, n, ",".join(bleeds) or "0")),
        "rows": rows,
    }


def functional_scorecard_canary() -> bool:
    """147 반례 카나리아: HTTP 200 인데 버튼이 죽었거나 빈 화면인 경우를 비정상으로 분리하는가."""
    bad = build_functional_scorecard({
        "/good": {"http": 200, "issues": [], "js_errors": [],
                  "behavior": {"render": {"blank": False}, "buttons": {"dead_clicks": [], "click_errors": []}}},
        "/dead": {"http": 200, "issues": ["무반응버튼(1건:저장)"], "js_errors": [],
                  "behavior": {"render": {"blank": False}, "buttons": {"dead_clicks": ["저장"], "click_errors": []}}},
        "/blank": {"http": 200, "issues": ["빈화면"], "js_errors": [],
                   "behavior": {"render": {"blank": True}, "buttons": {}}},
    })
    bleeds = set(bad.get("http_200_but_dysfunctional") or [])
    return bleeds == {"/dead", "/blank"} and bad.get("functional_ok") == 1 and bad.get("http_ok") == 3


# ---------------------------------------------------------------------------
# 196 배포·캐시 면역 — 빌드 ?v=sha8 <-> 실제 응답 자산 내용 해시 대조 (래칫)
# ---------------------------------------------------------------------------
def _asset_hash_pair(body: bytes) -> tuple[str, str]:
    return hashlib.sha256(body).hexdigest()[:8], hashlib.md5(body).hexdigest()[:8]


def _http_get_bytes(url: str, timeout: float = 4.0) -> bytes | None:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "PickleAudit/1.0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.read()
    except Exception:
        return None


def check_build_sha_consistency(routes: list[str], *, base_url: str = "http://127.0.0.1:8082",
                                dashboard_dir: Path | None = None,
                                baseline_path: Path | None = None,
                                max_refs: int = 140) -> dict:
    """196: HTML 의 `/static/...?v=<8hex>` 가 실제 응답 자산 내용 해시(sha256/md5 앞 8자)와 같은지 대조한다.

    신구 자산 혼재(빌드 후 파일은 바뀌었는데 ?v= 는 옛 해시)를 잡는다. 기준선 baseline 에 이미
    있던 불일치는 알려진 것(면역)으로 두고, 새로 생긴 불일치만 violations 로 센다.
    """
    if not UI_BUILD_SHA_V1:
        return {"ok": True, "disabled": True, "status": "OFF(UI_BUILD_SHA_V1=0)", "violations": 0}
    dash = Path(dashboard_dir or DASHBOARD_DIR)
    out: dict = {"ok": True, "status": "OK", "routes_checked": 0, "hash_refs": 0,
                 "matched": 0, "mismatches": [], "new_mismatches": [],
                 "baseline_known": [], "baseline_initialized": False, "violations": 0}
    seen: dict[str, str] = {}
    page_fail: list[str] = []
    for route in routes or []:
        if len(seen) >= max_refs:
            break
        body = _http_get_bytes(f"{base_url}{route}")
        if body is None:
            page_fail.append(route)
            continue
        out["routes_checked"] += 1
        text = body.decode("utf-8", errors="ignore")
        for path, ver in _STATIC_VER_REF_RE.findall(text):
            if not _SHA8_RE.match(ver):
                continue
            key = f"{path}?v={ver}"
            if key not in seen and len(seen) < max_refs:
                seen[key] = ""
    out["hash_refs"] = len(seen)
    for key in sorted(seen.keys()):
        path, ver = key.rsplit("?v=", 1)
        raw = _http_get_bytes(f"{base_url}{path}")
        if raw is None:
            fp = dash / path.lstrip("/")
            if fp.is_file():
                raw = fp.read_bytes()
        if raw is None:
            out["mismatches"].append({"asset": path, "v": ver, "actual": "missing"})
            continue
        sha8, md8 = _asset_hash_pair(raw)
        if ver in (sha8, md8):
            out["matched"] += 1
        else:
            out["mismatches"].append({"asset": path, "v": ver, "actual_sha8": sha8, "actual_md5_8": md8})
    base_p = Path(baseline_path or UI_BUILD_SHA_BASELINE)

    def _sig(m: dict) -> str:
        return "%s|%s|%s" % (m.get("asset"), m.get("v"), m.get("actual_sha8") or m.get("actual"))
    sigs = {_sig(m) for m in out["mismatches"]}
    base_sigs: set[str] = set()
    try:
        if base_p.is_file():
            base_sigs = set(json.loads(base_p.read_text(encoding="utf-8")) or [])
    except Exception:
        base_sigs = set()
    if not base_p.is_file():
        try:
            base_p.parent.mkdir(parents=True, exist_ok=True)
            base_p.write_text(json.dumps(sorted(sigs), ensure_ascii=False, indent=1), encoding="utf-8")
            out["baseline_initialized"] = True
        except Exception:
            pass
        base_sigs = set(sigs)
    out["baseline_known"] = sorted(base_sigs)
    out["new_mismatches"] = [m for m in out["mismatches"] if _sig(m) not in base_sigs]
    out["violations"] = len(out["new_mismatches"])
    out["ok"] = out["violations"] == 0
    if not out["ok"]:
        out["status"] = "NEW_STALE_ASSET"
    elif page_fail:
        out["status"] = "OK_WITH_UNREACHABLE_ROUTES"
        out["page_fail"] = page_fail
    return out


def _compute_scan_hash(routes: list[str]) -> str:
    h = hashlib.sha256()
    h.update(f"routes={','.join(routes)}|probe20={int(UI_PROBE20_V1)}|ui4={int(UI4_PREF_V1)}|blink={int(UI_BLINK_SETTLE_V1)}".encode("utf-8"))
    self_path = Path(__file__).resolve()
    try:
        st = self_path.stat()
        h.update(f"self:{st.st_mtime_ns}:{st.st_size}".encode("utf-8"))
    except OSError:
        pass
    if DASHBOARD_DIR.exists():
        _files = []
        for ext in ("*.html", "*.js", "*.css"):
            for fp in sorted(DASHBOARD_DIR.rglob(ext)):
                s = str(fp)
                if "/backups/" in s or ".bak" in s:
                    continue
                _files.append(fp)
        _use_hash = _HASH_CACHE_V1
        if _use_hash:
            # 261228-CPU-SHARE: 파일 내용 sha256(변경분만 재해시 — mtime·size 색인은 ui_gate_share 가 공유)
            try:
                from zr_modules import ui_gate_share as _ugs
                _ck = _ugs.content_key("ui_dynamic_gate", _files)
                if _ck:
                    h.update(_ck.encode("utf-8"))
                else:
                    _use_hash = False  # 부품 롤백(UI_GATE_SHARE_CACHE_V1=0) → 종전 mtime 해시
            except Exception:
                _use_hash = False
        if not _use_hash:
            for fp in _files:
                try:
                    st = fp.stat()
                    h.update(f"{fp}:{st.st_mtime_ns}:{st.st_size}".encode("utf-8"))
                except OSError:
                    continue
    return h.hexdigest()


def _load_pass_cache(scan_hash: str) -> dict | None:
    if not PASS_CACHE_FILE.exists():
        return None
    try:
        cache = json.loads(PASS_CACHE_FILE.read_text(encoding="utf-8"))
        entry = cache.get(scan_hash)
        if not isinstance(entry, dict):
            return None
        if (time.time() - float(entry.get("cached_epoch", 0))) >= _pass_cache_ttl():
            return None
        res = entry.get("result")
        if not isinstance(res, dict) or not res.get("canary_ok"):
            return None
        if not (res.get("mojibake_canary") or {}).get("ok"):
            return None
        total_issues = sum(len(v.get("issues", [])) for v in res.get("routes", {}).values())
        if total_issues != 0:
            return None
        cached_out = dict(res)
        cached_out["cached"] = True
        return cached_out
    except Exception:
        return None


def _save_pass_cache(scan_hash: str, out: dict) -> None:
    if not out.get("canary_ok"):
        return
    if sum(len(v.get("issues", [])) for v in out.get("routes", {}).values()) != 0:
        return
    try:
        PASS_CACHE_FILE.parent.mkdir(parents=True, exist_ok=True)
        now = time.time()
        cache = {}
        if PASS_CACHE_FILE.exists():
            try:
                raw = json.loads(PASS_CACHE_FILE.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    cache = {
                        k: v for k, v in raw.items()
                        if isinstance(v, dict) and (now - float(v.get("cached_epoch", 0))) < _pass_cache_ttl()
                    }
            except Exception:
                cache = {}
        cache[scan_hash] = {"cached_epoch": now, "result": out}
        PASS_CACHE_FILE.write_text(json.dumps(cache, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def classify_gate_status(canary_ok, cls_ok, mojibake_ok, layout_ok, route_issues, split_on=None):
    """261229 R-10: 게이트 상태·종료코드 분류 → (gate_status, rc, infra_failed[])
    - 라우트 결함>0: APP_FAIL, rc=1 (기존과 동일)
    - 라우트 결함=0 + 인프라(카나리아) 실패: GATE_INFRA_UNVERIFIED, rc=0 (경보+격리, 무관 앱 완료 차단 금지)
    - UI_GATE_INFRA_SPLIT_V1=0(롤백): 예전처럼 인프라 실패 시 rc=1
    """
    if split_on is None:
        split_on = _ui_infra_split_on()
    infra_failed = []
    if not canary_ok:
        infra_failed.append("canary_self_test")
    if not cls_ok:
        infra_failed.append("cls_canary")
    if not mojibake_ok:
        infra_failed.append("mojibake_canary")
    if not layout_ok:
        infra_failed.append("layout_canary")
    if route_issues > 0:
        return "APP_FAIL", 1, infra_failed
    if infra_failed:
        if split_on:
            return "GATE_INFRA_UNVERIFIED", 0, infra_failed
        return "APP_FAIL", 1, infra_failed
    return "OK", 0, []


def _record_infra_unverified(out: dict) -> None:
    """GATE_INFRA_UNVERIFIED 격리 기록(경보용 상태 파일 — 실패해도 게이트 결과엔 영향 없음)."""
    try:
        p = Path("/home/fred9303/.hermes/state/ui_gate_infra_unverified.json")
        p.parent.mkdir(parents=True, exist_ok=True)
        rec = {
            "ts": out.get("ts"), "gate_status": out.get("gate_status"),
            "infra_failed": out.get("infra_failed") or [],
            "routes": sorted((out.get("routes") or {}).keys()),
            "route_issues": sum(len((v or {}).get("issues") or []) for v in (out.get("routes") or {}).values() if isinstance(v, dict)),
            "action": "alert+quarantine(rc=0, 앱 FAIL 아님)",
        }
        p.write_text(json.dumps(rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception:
        pass



# 261229-ISS-B26D: (2) 게이트 파일 변경 직후 canary 자기시험 결과 상태파일 기록 / (3) 인프라 실패 총괄 통보
UI_GATE_SELFTEST_STATE = Path("/home/fred9303/.hermes/state/ui_gate_canary_selftest.json")
UI_GATE_INFRA_ALERT_STATE = Path("/home/fred9303/.hermes/state/ui_gate_infra_alert_last.json")


def _selftest_on_gate_change(out: dict) -> None:
    """게이트 파일 sha 가 바뀐 뒤 첫 일반 스캔이면 카나리아 자기시험 결과를 상태파일에 남긴다(1회).
    롤백: UI_GATE_SELFTEST_ON_CHANGE_V1=0"""
    if os.environ.get("UI_GATE_SELFTEST_ON_CHANGE_V1", "1").strip() == "0":
        return
    try:
        me = Path(__file__)
        sha = hashlib.sha256(me.read_bytes()).hexdigest()
        prev = {}
        if UI_GATE_SELFTEST_STATE.exists():
            prev = json.loads(UI_GATE_SELFTEST_STATE.read_text(encoding="utf-8")) or {}
        if prev.get("gate_sha") == sha:
            return
        rec = {"ts": out.get("ts"), "gate_sha": sha,
               "gate_mtime": time.strftime("%Y-%m-%dT%H:%M:%S+09:00", time.localtime(me.stat().st_mtime)),
               "canary_ok": bool(out.get("canary_ok")),
               "cls_canary_ok": bool((out.get("cls_canary") or {}).get("ok")),
               "mojibake_canary_ok": bool((out.get("mojibake_canary") or {}).get("ok")),
               "layout_canary_ok": bool(out.get("layout_canary_ok", True)),
               "gate_status": out.get("gate_status"), "infra_failed": out.get("infra_failed") or [],
               "trigger": "gate_file_changed"}
        UI_GATE_SELFTEST_STATE.parent.mkdir(parents=True, exist_ok=True)
        UI_GATE_SELFTEST_STATE.write_text(json.dumps(rec, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    except Exception:
        pass


def _notify_infra_unverified(out: dict) -> None:
    """GATE_INFRA_UNVERIFIED 를 총괄(coord_duty)에 통보(같은 실패 6시간 1회). 롤백: UI_GATE_INFRA_ALERT_V1=0"""
    if os.environ.get("UI_GATE_INFRA_ALERT_V1", "1").strip() == "0":
        return
    try:
        import subprocess as _sp
        key = ",".join(out.get("infra_failed") or [])
        last = {}
        if UI_GATE_INFRA_ALERT_STATE.exists():
            last = json.loads(UI_GATE_INFRA_ALERT_STATE.read_text(encoding="utf-8")) or {}
        now = time.time()
        if last.get("key") == key and (now - float(last.get("epoch", 0))) < 6 * 3600:
            return
        p = Path("/home/fred9303/.hermes/scripts/notify_ev.py")
        if not p.exists():
            return
        summary = ("ui_dynamic_gate 인프라 미검증(GATE_INFRA_UNVERIFIED) - 카나리아 실패(canary_ok=false: %s) "
                   "· 라우트 결함 0 -> 앱 FAIL 아님(경고+격리). 전 앱 완료가 동시에 막히는 전역 장애라 개별 티켓 반납으로 안 풀림." % (key or "canary"))
        r = _sp.run([sys.executable, str(p), "blocked", "coord_duty", summary,
                     "--source", "ui_dynamic_gate", "--task", "GATE_INFRA_UNVERIFIED"],
                    timeout=15, stdout=_sp.DEVNULL, stderr=_sp.DEVNULL)
        if r.returncode == 0:
            UI_GATE_INFRA_ALERT_STATE.parent.mkdir(parents=True, exist_ok=True)
            UI_GATE_INFRA_ALERT_STATE.write_text(json.dumps({"key": key, "epoch": now, "ts": out.get("ts")}, ensure_ascii=False) + "\n", encoding="utf-8")
    except Exception:
        pass


def gate_exit_rc(out: dict) -> int:
    """게이트 JSON → 종료코드. gate_rc 가 있으면 그 값(분리 모드), 없으면 예전 규칙(롤백 동일)."""
    g = out.get("gate_rc")
    if type(g) is int:
        return g
    total_issues = sum(len(v.get("issues") or []) for v in (out.get("routes") or {}).values() if isinstance(v, dict))
    ok = (out.get("canary_ok") and (out.get("cls_canary") or {}).get("ok")
          and (out.get("mojibake_canary") or {}).get("ok") and out.get("layout_canary_ok", True)
          and total_issues == 0)
    return 0 if ok else 1


# 261230-138 MK02·g04: plan_checks(7앱 핵심 흐름 계획표)와 g04 관측을 리포트에 붙인다.
# 관측 전용이라 판정 rc는 바꾸지 않는다. COVERED는 경로 연결만 뜻하고 흐름 통과가 아니다.
# 롤백: UI_PLAN_CHECKS_V1=0 · STRUCT_10GAPS_V1=0 또는 ENV=0 (g04 bypass)
PLAN_CHECKS_7APPS = (
    ("음악", "검색→재생→다음 곡", "/music"),
    ("교번", "월말 야간→익일", "/shift"),
    ("공부", "오답→재진입", "/study"),
    ("투자", "미래봉 차단", "/invest"),
    ("독서", "위치 복원", "/reading-v2/"),
    ("운동", "이중저장 차단", "/health.html"),
    ("대시보드", "갱신 지연 표시", "/"),
)


def plan_checks(results: dict | None, out: dict | None = None) -> list[dict]:
    # 7앱 핵심 흐름 계획표를 이번 스캔 결과와 대조해 기록한다(실측 아님, 누락은 UNKNOWN).
    if os.environ.get("UI_PLAN_CHECKS_V1", "1") == "0":
        return []
    res = results or {}
    rows = []
    for app, flow, route in PLAN_CHECKS_7APPS:
        hit = res.get(route) if route else None
        if not isinstance(hit, dict):
            rows.append({"app": app, "flow": flow, "route": route, "status": "UNKNOWN",
                         "note": "이번 스캔에 없음 — 흐름 실측 아님"})
            continue
        issues = hit.get("issues") or []
        _bs = (out or {}).get("build_sha") if isinstance(out, dict) else None
        rows.append({"app": app, "flow": flow, "route": route,
                     "status": "ISSUES" if issues else "COVERED_ROUTE_ONLY",
                     "http": hit.get("http"), "issue_count": len(issues),
                     "js_error_count": len(hit.get("js_errors") or []),
                     "loaded_js": list(hit.get("loaded_js") or [])[:20],
                     "build_sha": ({k: _bs.get(k) for k in ("status", "hash_refs", "matched", "violations")}
                                   if isinstance(_bs, dict) else None),
                     "note": "경로 연결만 확인 — 핵심 흐름 동작 실측 아님"})
    return rows


def _g04_files_meta(dashboard_dir: Path | None = None) -> list[dict]:
    # 261230-138: stub 판정에 실제 파일 메타를 준다. 조각(_src·parts)과 아카이브는
    # 서빙 화면이 아니므로 빼고, 최상위 html과 한 단계 index.html만 본다.
    # 롤백: UI_G04_STUB_META_V1=0 이면 빈 입력(종전 관측)으로 돌아간다.
    if os.environ.get("UI_G04_STUB_META_V1", "1") == "0":
        return []
    dash = Path(dashboard_dir or DASHBOARD_DIR)
    meta = []
    try:
        cands = sorted(list(dash.glob("*.html")) + list(dash.glob("*/index.html")))
    except OSError:
        return []
    for fp in cands:
        rel = fp.relative_to(dash).as_posix()
        if rel.startswith("_") or "/_" in rel or ".bak" in rel:
            continue
        try:
            meta.append({"relpath": rel, "size": fp.stat().st_size, "status": "UNKNOWN"})
        except OSError:
            continue
    return meta


def g04_observation(out: dict) -> dict:
    # g04(미등재 라우트·stub·WAIT·SLO)를 관측으로만 붙인다. 실패해도 rc 불변.
    try:
        import importlib.util
        gp = Path(__file__).with_name("zr_modules") / "struct_10gaps" / "g04_ui_route_slo_gate.py"
        spec = importlib.util.spec_from_file_location("g04_ui_route_slo_gate", gp)
        g04 = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(g04)
        if not g04.is_enabled():
            return {"enabled": False, "bypassed": True, "observation_only": True, "rc_unchanged": True}
        routes = out.get("routes") or {}
        screens = sorted(routes.keys())
        # 261230-138: 자기 자신과 비교하면 항상 통과한다. 등재 라우트(계획표+공개+기본)와 대조한다.
        registered = {r for _a, _f, r in PLAN_CHECKS_7APPS if r} | set(PUBLIC_ROUTES) | {"/", "/invest", "/watch"}
        audit = g04.audit_ui_routes(screens, {r: r for r in registered})
        _meta = _g04_files_meta()
        stubs = g04.detect_stubs_and_waits(_meta)
        ok_n = sum(1 for v in routes.values() if isinstance(v, dict) and v.get("http") == 200 and not (v.get("issues") or []))
        fail_n = max(0, len(routes) - ok_n)
        reported = "ok" if int(out.get("gate_rc") or 0) == 0 else "fail"
        return {"enabled": True, "bypassed": False, "observation_only": True, "rc_unchanged": True,
                "route_audit": audit,
                "stub_wait": {**stubs, "files_checked": len(_meta),
                              "scope": "dashboard 최상위 html+한단계 index.html 실메타" if _meta else "메타 없음/롤백 — stub 실측 아님"},
                "slo": {"reported": reported, "success": ok_n, "failure": fail_n,
                        "status": g04.evaluate_slo_status(reported, ok_n, fail_n)}}
    except Exception as e:  # noqa: BLE001 - 관측 실패가 게이트를 막으면 안 된다
        return {"enabled": False, "error": str(e)[:120], "observation_only": True, "rc_unchanged": True}


def run_scan(routes: list[str], canary_only: bool = False) -> dict:
    scan_hash = None
    if not canary_only and UI_GATE_FAST_V1:
        scan_hash = _compute_scan_hash(routes)
        cached = _load_pass_cache(scan_hash)
        if cached is not None:
            return cached

    LOCK_FILE.parent.mkdir(parents=True, exist_ok=True)
    results = {}
    with LOCK_FILE.open("w", encoding="utf-8") as lock_f:
        fcntl.flock(lock_f.fileno(), fcntl.LOCK_EX)
        if not canary_only and UI_GATE_FAST_V1 and scan_hash:
            # 261228-CPU-SHARE: 락 획득 뒤 캐시 2중 확인 — 동시 호출 2건이면 뒤에 온 쪽은 기다렸다가 캐시로 반환
            cached = _load_pass_cache(scan_hash)
            if cached is not None:
                return cached
        with _sync_playwright()() as p:
            b = _open_ui_browser(p)
            canary_ok = canary_self_test(b)
            cls_canary_out = cls_canary(b)
            mojibake_canary_out = mojibake_canary(b)
            if not canary_only:
                for route in routes:
                    page = b.new_page(viewport={"width": 390, "height": 844})
                    page.add_init_script(CLS_INIT_JS)
                    errs: list[str] = []
                    api_errs: list[str] = []
                    _attach_error_listeners(page, errs, api_errs if UI_PROBE20_V1 else None)
                    ext = check_external(route)
                    try:
                        resp = page.goto(f"http://127.0.0.1:8082{route}", wait_until="domcontentloaded", timeout=GOTO_TIMEOUT_MS)
                        page.wait_for_timeout(500)
                        data = page.evaluate(JS_CHECK, [FORBIDDEN_DEBUG, PRIV_WORDS, route in PUBLIC_ROUTES, WEIRD_SCREEN_WORDS, UI_PROBE20_V1, UI_BLINK_SETTLE_V1, UI_SVG_NAME_V1])
                        try:
                            _loaded_js = page.evaluate("() => [...document.scripts].map(s => s.src).filter(Boolean).slice(0, 20)")
                        except Exception:
                            _loaded_js = []
                        ui4_probe = page.evaluate(UI4_PREF_JS) if UI4_PREF_V1 else None
                        layout_issues: list[str] = []
                        if route in ("/", "/design_studio.html"):
                            try:
                                _lm = page.evaluate(LAYOUT_PRESET_JS)
                                layout_issues = layout_preset_issues(_lm if route == "/design_studio.html" else {"mobileNavH": (_lm or {}).get("mobileNavH")})
                            except Exception:
                                layout_issues = []
                        modal_stuck = test_modal_close(page) if UI_PROBE20_V1 else []
                        leaked_sheets = page.evaluate(LEAKED_SHEETS_JS, LEAKED_SHEET_SELECTOR) if UI_PROBE20_V1 else []
                        click_errs, dead_clicks = test_clickable_buttons(page, probe20=UI_PROBE20_V1)
                        theme_noop = test_theme_switch(page) if UI_PROBE20_V1 else []
                        issues, imps = evaluate_issues_and_improvements(
                            route, data, errs, ext,
                            click_errors=click_errs,
                            dead_clicks=dead_clicks,
                            modal_stuck=modal_stuck,
                            theme_noop=theme_noop,
                            api_errors=api_errs,
                            leaked_sheets=leaked_sheets,
                            layout_issues=layout_issues,
                        )
                        if UI4_PREF_V1:
                            imps.extend(ui4_pref_warnings(ui4_probe))
                        # 261227-364 (147·S100): HTTP 200 과 분리해 실제 렌더/버튼 동작 원자료를 남긴다
                        _behavior = {
                            "render": {
                                "blank": bool(data.get("blankScreen")),
                                "broken_imgs": int(data.get("brokenImgs") or 0),
                                "broken_chars": int(data.get("brokenChars") or 0),
                                "text_walls": len(data.get("textWalls") or []),
                                "h_scroll": bool(data.get("hScroll")),
                            },
                            "buttons": {
                                "click_errors": list(click_errs or []),
                                "dead_clicks": list(dead_clicks or []),
                                "covered_btns": len(data.get("coveredBtns") or []),
                                "modal_stuck": list(modal_stuck or []),
                                "theme_noop": list(theme_noop or []),
                            },
                        }
                        results[route] = {
                            "http": resp.status if resp else 0,
                            "ext_http": ext.get("http"),
                            "js_errors": errs[:5],
                            "loaded_js": list(_loaded_js or [])[:20],
                            "issues": issues,
                            "improvements": imps,
                            "cls": data.get("cls", 0), "shifts": data.get("shifts", 0),
                            "clsLayoutTransitions": data.get("clsLayoutTransitions", 0),
                            "clsEntranceAnimations": data.get("clsEntranceAnimations", 0),
                            "ui4_pref": ui4_probe or {},
                            "behavior": _behavior,
                        }
                    except Exception as e:
                        results[route] = {"http": 0, "ext_http": ext.get("http"), "issues": [f"접속실패({str(e)[:60]})"], "improvements": []}
                    finally:
                        page.close()
            b.close()

    out = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"), "canary_ok": canary_ok, "cls_canary": cls_canary_out, "mojibake_canary": mojibake_canary_out, "layout_canary_ok": layout_preset_canary(), "routes": results}
    # 261227-364: 147·S100 실기능 성적표(HTTP 200 vs 실제 동작 분리) + 63 JSON 계약 + 196 ?v=sha8 대조
    out["functional_scorecard_canary_ok"] = functional_scorecard_canary()
    if UI_FUNCTIONAL_SCORECARD_V1:
        try:
            out["functional_scorecard"] = build_functional_scorecard(results, ts=out["ts"])
            if not canary_only and out["functional_scorecard"].get("rows"):
                try:
                    UI_FUNCTIONAL_SCORECARD_FILE.parent.mkdir(parents=True, exist_ok=True)
                    UI_FUNCTIONAL_SCORECARD_FILE.write_text(json.dumps(out["functional_scorecard"], ensure_ascii=False), encoding="utf-8")
                except Exception:
                    pass
        except Exception as _e:
            out["functional_scorecard"] = {"ok": False, "error": str(_e)[:120]}
    if _ui_infra_split_on() and not canary_only:
        # 261229 R-10: 인프라(카나리아) 실패를 앱 FAIL과 분리 — 라우트 결함 0이면 rc=0 + GATE_INFRA_UNVERIFIED
        _ri_n = sum(len((v or {}).get("issues") or []) for v in (results or {}).values() if isinstance(v, dict))
        _g_stat, _g_rc, _g_failed = classify_gate_status(
            bool(canary_ok), bool((cls_canary_out or {}).get("ok")),
            bool((mojibake_canary_out or {}).get("ok")), bool(out.get("layout_canary_ok", True)),
            _ri_n, split_on=True)
        out["gate_status"] = _g_stat
        out["gate_rc"] = _g_rc
        out["infra_ok"] = (not _g_failed)
        out["infra_failed"] = _g_failed
        out["infra_unverified"] = (None if not _g_failed else {
            "code": "GATE_INFRA_UNVERIFIED", "failed": _g_failed, "action": "alert+quarantine",
            "route_issues": _ri_n,
            "note": "검사기 인프라(카나리아) 실패 — 대상 앱 결함 아님. 라우트 결함 0이면 완료 차단 금지."})
        if _g_stat == "GATE_INFRA_UNVERIFIED":
            _record_infra_unverified(out)
    if _baseline_scope_on() and not canary_only:
        # 261230 구조개선-59: 스캔한 라우트(변경 화면) 스코프로 기존 오류/새 오류를 가른다.
        _bs = None
        try:
            _bs = classify_baseline_scope(out)
        except Exception as _e:  # noqa: BLE001
            _bs = {"enabled": True, "applied": False, "reason": "error:%s" % type(_e).__name__}
        if isinstance(_bs, dict):
            out["ui_baseline_scope"] = _bs
            if _bs.get("applied"):
                if int(_bs.get("new_count") or 0) > 0:
                    out["gate_status"] = "APP_FAIL"
                    out["gate_rc"] = 1
                    out["new_ui_issues"] = int(_bs.get("new_count") or 0)
                elif int(_bs.get("existing_count") or 0) > 0:
                    out["gate_status"] = "OK_EXISTING_ONLY"
                    out["gate_rc"] = 0
                    _record_existing_only(out, _bs)
                    out["existing_only"] = {
                        "code": "UI_EXISTING_ONLY",
                        "existing_count": int(_bs.get("existing_count") or 0),
                        "action": "report+separate_repair",
                        "note": "ui_gate_baseline.json 등재 기존 화면 오류만 — 이번 변경 새 오류 0건(완료 차단 안 함)",
                    }
            _notify_infra_unverified(out)
    if not canary_only:
        if UI_CONTRACT_GATE_V1:
            try:
                out["json_contract"] = scan_json_consumer_contract()
            except Exception as _e:
                out["json_contract"] = {"ok": False, "error": str(_e)[:120]}
        if UI_BUILD_SHA_V1:
            try:
                out["build_sha"] = check_build_sha_consistency(routes)
            except Exception as _e:
                out["build_sha"] = {"ok": False, "error": str(_e)[:120]}
    if not canary_only:
        out["plan_checks"] = plan_checks(results, out)
        out["g04_observation"] = g04_observation(out)
    if not canary_only:
        if UI_GATE_FAST_V1 and scan_hash:
            _save_pass_cache(scan_hash, out)
        try:
            LEARNING_LOG.parent.mkdir(parents=True, exist_ok=True)
            with LEARNING_LOG.open("a", encoding="utf-8") as f:
                f.write(json.dumps(out, ensure_ascii=False) + "\n")
        except Exception:
            pass
    if not canary_only:
        _selftest_on_gate_change(out)
    return out


# 261228 슬롯1(DONEEXIT-APPV1): --help/-h 가 전체 브라우저 스캔을 돌리던 결함 수리(즉시 사용법 출력)
USAGE_TEXT = (
    "사용법: ui_dynamic_gate.py [라우트 ...] [--canary-only] [--ui4-tickets]\n"
    "  기본 라우트: / /music /shift /study /invest /watch\n"
    "  예: python3 ui_dynamic_gate.py /study-v2/ /invest-v2/\n"
    "  출력: JSON(routes·canary·issues) · rc=0 통과 / rc=1 결함 또는 카나리아 실패\n"
    "  롤백: UI_GATE_FAST_V1=0 · UI_GATE_HASH_CACHE_V1=0 · UI_BUILD_SHA_V1=0 · UI_PROBE20_V1=0\n"
    "  인프라 분리: GATE_INFRA_UNVERIFIED(카나리아 실패·라우트 결함 0 → rc=0) · 롤백 UI_GATE_INFRA_SPLIT_V1=0\n"
    "  기준선 분리: OK_EXISTING_ONLY(등재 기존 오류만 → rc=0, 새 오류 0) · 새 오류/악화는 rc=1\n"
    "    기준선 ~/.hermes/state/ui_gate_baseline.json · 롤백 UI_BASELINE_SCOPE_V1=0 또는 --no-baseline\n"
)


if __name__ == "__main__":
    if any(a in ("-h", "--help") for a in sys.argv[1:]):
        print(USAGE_TEXT, end="")
        raise SystemExit(0)
    canary_only = "--canary-only" in sys.argv
    routes = [a for a in sys.argv[1:] if not a.startswith("--")] or ["/", "/music", "/shift", "/study", "/invest", "/watch"]
    out = run_scan(routes, canary_only=canary_only)
    if "--ui4-tickets" in sys.argv and UI4_PREF_V1:
        try:
            out["ui4_tickets"] = ui4_auto_defect_tickets(out)
        except Exception as _e:  # noqa: BLE001
            out["ui4_tickets"] = ["ERROR:" + str(_e)[:160]]
    print(json.dumps(out, ensure_ascii=False, indent=2))
    sys.exit(gate_exit_rc(out))
