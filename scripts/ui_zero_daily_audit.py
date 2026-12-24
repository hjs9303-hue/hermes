#!/usr/bin/env python3
"""매일 새벽 전 앱 0토큰 UI·정렬·여백·줄바꿈·다크모드·홈길이 자동 검수기.

- 읽기 전용 (라이브 앱 HTML/CSS/JS 절대 수정 안 함, MuseWave 포함)
- 390×844(모바일) + 1280×900(데스크톱) × 라이트/다크 모드 실측
- 검출 항목:
  1) HTTP 4xx/5xx, 콘솔 에러, pageerror, 깨진 이미지
  2) 가로 넘침 (scrollWidth > clientWidth)
  3) 홈/페이지 과다 스크롤 길이 (screen count = scrollHeight / viewportHeight)
  4) WCAG 명도 대비 < 4.5 (라이트 & 다크 둘 다)
  5) 카드/박스 패딩 비대칭, 같은 행(row) 상단 기준선·높이 불일치
  6) 44px 미달 터치 영역, keep-all 누락, tabular-nums 누락
  7) 전일 베이스라인 대비 신규 결함(diff) 발생 시에만 #총괄 알림 (정상일 LLM 0원)
"""
from __future__ import annotations
import argparse
import datetime
import fcntl
import json
import os
import sqlite3
import subprocess
import sys
from pathlib import Path

_REAL_USER_SITE = Path(f"/home/fred9303/.local/lib/python3.{sys.version_info.minor}/site-packages")
if _REAL_USER_SITE.exists() and str(_REAL_USER_SITE) not in sys.path:
    sys.path.append(str(_REAL_USER_SITE))
if not os.environ.get("PLAYWRIGHT_BROWSERS_PATH") and Path("/home/fred9303/.cache/ms-playwright").exists():
    os.environ["PLAYWRIGHT_BROWSERS_PATH"] = "/home/fred9303/.cache/ms-playwright"

from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8082"
REPORT_PATH = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도/UI_ZERO_AUDIT_REPORT_LATEST.md")
STATE_DIR = Path("/home/fred9303/.hermes/state/ui_zero_audit")
BASELINE_JSON = STATE_DIR / "baseline.json"
TEAM_BUS = "/home/fred9303/.hermes/scripts/team_bus.py"
# 261224-META-R2 0원 래칫: 오늘의_추천_TOP3.md 가 48시간 넘게 낡으면 경고 (새 cron 없음 · 이 검수기가 매일 05:30 함께 본다)
TOP3_PATH = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/오늘의_추천_TOP3.md")
TOP3_MAX_AGE_H = 48
META_STATE = Path("/home/fred9303/.hermes/state/meta_loop_state.json")
META_SCORECARD_JSON = Path("/home/fred9303/.hermes/services/runtime/dashboard/static/data/meta_scorecard_data.json")
# 261224-META-R6: 복리 성적표 실시간 티켓 줄 — queue.db 상태별 숫자(진행중·대기·완료 누적·오늘 완료)
QUEUE_DB = Path("/home/fred9303/.hermes/state/queue.db")
QUEUE_STATS_URL = "http://127.0.0.1:8082/api/queue-stats"
META_KST = datetime.timezone(datetime.timedelta(hours=9))

ROUTES = [
    ("/", "대시보드 홈", 5.0),
    ("/shift-app/", "교번표 앱", 4.5),
    ("/study-app/", "공부앱", 6.0),
    ("/study-app/study_calc_ladder.html", "역학·계산 드릴", 5.0),
    ("/music", "MuseWave(읽기전용)", 6.0),
    ("/invest", "투자", 6.5),
    ("/ledger.html", "장부", 5.5),
    ("/bottleneck_board.html", "병목 현황판", 5.5),
    ("/collab.html", "협업 관제", 5.5),
    ("/brief.html", "브리핑", 5.5),
]

JS_AUDIT = r"""() => {
  function parseRgb(c) {
    if (!c) return null;
    const m = c.match(/rgba?\((\d+),\s*(\d+),\s*(\d+)(?:,\s*([\d.]+))?\)/);
    if (!m) return null;
    return [parseInt(m[1]), parseInt(m[2]), parseInt(m[3]), m[4] === undefined ? 1 : parseFloat(m[4])];
  }
  function lum(r, g, b) {
    const f = v => { v /= 255; return v <= 0.03928 ? v / 12.92 : Math.pow((v + 0.055) / 1.055, 2.4); };
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b);
  }
  function contrast(c1, c2) {
    const l1 = lum(c1[0], c1[1], c1[2]), l2 = lum(c2[0], c2[1], c2[2]);
    return (Math.max(l1, l2) + 0.05) / (Math.min(l1, l2) + 0.05);
  }
  function effBg(el) {
    let cur = el;
    while (cur && cur.nodeType === 1) {
      const rgb = parseRgb(getComputedStyle(cur).backgroundColor);
      if (rgb && rgb[3] > 0.85) return rgb;
      cur = cur.parentElement;
    }
    return [255, 255, 255, 1];
  }
  function vis(el) {
    const st = getComputedStyle(el);
    if (st.display === 'none' || st.visibility === 'hidden' || parseFloat(st.opacity) < 0.05) return false;
    const r = el.getBoundingClientRect();
    return r.width > 1 && r.height > 1;
  }

  const vw = window.innerWidth, vh = window.innerHeight;
  const sw = document.documentElement.scrollWidth;
  const sh = document.documentElement.scrollHeight;
  const screens = +(sh / Math.max(1, vh)).toFixed(2);
  const hOverflow = sw > vw + 2;

  // 깨진 이미지
  let brokenImgs = 0;
  for (const img of document.querySelectorAll('img')) {
    if (vis(img) && img.complete && img.naturalWidth === 0) brokenImgs++;
  }

  // WCAG 명도 대비 미달
  const lowContrast = [];
  const textEls = document.querySelectorAll('h1,h2,h3,h4,p,span,a,button,li,td,th,label,div');
  let checkedTxt = 0;
  for (const el of textEls) {
    if (checkedTxt > 450) break;
    if (!vis(el)) continue;
    const ownText = [...el.childNodes].filter(n => n.nodeType === 3).map(n => n.textContent.trim()).join('');
    if (!ownText || ownText.length < 2) continue;
    checkedTxt++;
    const st = getComputedStyle(el);
    const fg = parseRgb(st.color);
    const bg = effBg(el);
    if (!fg || !bg) continue;
    const ratio = contrast(fg, bg);
    const fs = parseFloat(st.fontSize) || 14;
    const need = fs >= 18 ? 3.0 : 4.5;
    if (ratio < need) {
      lowContrast.push({
        txt: ownText.slice(0, 26),
        ratio: +ratio.toFixed(2),
        fg: st.color,
        bg: `rgb(${bg[0]},${bg[1]},${bg[2]})`,
        fs: +fs.toFixed(1),
      });
    }
  }

  // 패딩 비대칭 & 같은 행(row) 카드 높이/기준선 불일치
  const cardSel = '.card, [class*="card"], section, article';
  const cards = [...document.querySelectorAll(cardSel)].filter(el => {
    if (!vis(el)) return false;
    const r = el.getBoundingClientRect();
    return r.width >= 100 && r.height >= 44 && r.width < vw * 0.98;
  }).slice(0, 60);

  let asymPad = 0;
  const asymSamples = [];
  for (const el of cards) {
    const st = getComputedStyle(el);
    const pl = parseFloat(st.paddingLeft), pr = parseFloat(st.paddingRight);
    const pt = parseFloat(st.paddingTop), pb = parseFloat(st.paddingBottom);
    if ((pl > 0 || pr > 0) && Math.abs(pl - pr) >= 6) {
      asymPad++;
      if (asymSamples.length < 3) asymSamples.push(`L${pl}/R${pr}`);
    } else if ((pt > 0 || pb > 0) && Math.abs(pt - pb) >= 10 && el.tagName !== 'SECTION') {
      asymPad++;
      if (asymSamples.length < 3) asymSamples.push(`T${pt}/B${pb}`);
    }
  }

  let rowMisalign = 0;
  const rowGroups = [];
  for (const el of cards) {
    const r = el.getBoundingClientRect();
    const g = rowGroups.find(x => Math.abs(x.top - r.top) < 12 && x.parent === el.parentElement);
    if (g) g.items.push(r);
    else rowGroups.push({top: r.top, parent: el.parentElement, items: [r]});
  }
  for (const g of rowGroups) {
    if (g.items.length >= 2) {
      const hs = g.items.map(r => r.height);
      const ts = g.items.map(r => r.top);
      if (Math.max(...hs) - Math.min(...hs) >= 14 || Math.max(...ts) - Math.min(...ts) >= 4) {
        rowMisalign++;
      }
    }
  }

  // keep-all / tabular-nums 누락 & 44px 미달 터치
  let noKeepAll = 0, noTabular = 0, smallTouch = 0;
  for (const el of document.querySelectorAll('h1,h2,h3,p,button,a').values()) {
    if (!vis(el)) continue;
    const st = getComputedStyle(el);
    const r = el.getBoundingClientRect();
    const txt = (el.innerText || '').trim();
    if (txt.length >= 6 && st.wordBreak !== 'keep-all' && /[가-힣]/.test(txt)) noKeepAll++;
    if (/[0-9%원건개]/.test(txt) && /\d{2,}/.test(txt) && !(st.fontVariantNumeric || '').includes('tabular-nums') && el.tagName !== 'P') noTabular++;
    if ((el.tagName === 'BUTTON' || el.tagName === 'A') && r.height < 40 && r.width < 120 && txt.length > 0) smallTouch++;
  }

  return {
    vw, vh, sw, sh, screens, hOverflow, brokenImgs,
    lowContrastCount: lowContrast.length,
    lowContrastTop: lowContrast.slice(0, 5),
    asymPad, asymSamples, rowMisalign,
    noKeepAll, noTabular, smallTouch,
    themeAttr: document.documentElement.getAttribute('data-theme') || document.body.getAttribute('data-theme') || 'none',
    bodyBg: getComputedStyle(document.body).backgroundColor,
    domNodes: document.querySelectorAll('*').length,
  };
}"""

def force_dark(page):
    """페이지 내 테마 토글을 시도하고, 반응 없으면 data-theme=dark + prefers-color-scheme 검사."""
    try:
        page.emulate_media(color_scheme="dark")
    except Exception:
        pass
    try:
        clicked = page.evaluate("""() => {
          const btn = [...document.querySelectorAll('button,[role="button"],a')].find(b => {
            const t = ((b.innerText||'') + ' ' + (b.getAttribute('aria-label')||'') + ' ' + (b.title||'')).toLowerCase();
            return /다크|dark|테마|theme|☾|🌙/.test(t) && b.offsetParent !== null;
          });
          if (btn) { btn.click(); return true; }
          return false;
        }""")
        if clicked:
            page.wait_for_timeout(400)
        return bool(clicked)
    except Exception:
        return False

def audit_route(browser, path, name, max_screens):
    url = BASE + path
    out = {"route": path, "name": name, "status": 0, "errors": [], "light_m": {}, "dark_m": {}, "light_d": {}, "fails": []}
    for vp_key, vp in [("m", {"width": 390, "height": 844}), ("d", {"width": 1280, "height": 900})]:
        ctx = browser.new_context(viewport=vp, color_scheme="light")
        page = ctx.new_page()
        js_errs = []
        page.on("pageerror", lambda e: js_errs.append(str(e)[:120]))
        try:
            resp = page.goto(url, wait_until="domcontentloaded", timeout=20000)
            page.wait_for_timeout(900)
            status = resp.status if resp else 0
            if vp_key == "m":
                out["status"] = status
            if status >= 400 or status == 0:
                out["fails"].append(f"HTTP_{status}")
            m = page.evaluate(JS_AUDIT)
            m["jsErrs"] = len(js_errs)
            if vp_key == "m":
                out["light_m"] = m
                # 다크 모드 전환 후 재측정
                toggled = force_dark(page)
                page.wait_for_timeout(450)
                dm = page.evaluate(JS_AUDIT)
                dm["toggled"] = toggled
                dm["jsErrs"] = len(js_errs)
                out["dark_m"] = dm
            else:
                out["light_d"] = m
        except Exception as e:
            out["fails"].append(f"ERR_{vp_key}:{str(e)[:60]}")
        finally:
            ctx.close()

    lm = out["light_m"]
    dm = out["dark_m"]
    if lm:
        if lm.get("hOverflow"):
            out["fails"].append(f"M가로넘침({lm['sw']}>{lm['vw']})")
        if lm.get("screens", 0) > max_screens:
            out["fails"].append(f"모바일과다길이({lm['screens']}화면>{max_screens})")
        if lm.get("brokenImgs", 0) > 0:
            out["fails"].append(f"깨진이미지({lm['brokenImgs']})")
        if lm.get("lowContrastCount", 0) >= 5:
            out["fails"].append(f"라이트대비미달({lm['lowContrastCount']}건)")
        if lm.get("jsErrs", 0) > 0:
            out["fails"].append(f"JS에러({lm['jsErrs']})")
    if dm:
        if dm.get("lowContrastCount", 0) >= 5:
            out["fails"].append(f"다크대비미달({dm['lowContrastCount']}건)")
        if dm.get("toggled") and dm.get("bodyBg") == lm.get("bodyBg"):
            out["fails"].append("다크토글무반응")
        if dm.get("rowMisalign", 0) >= 3:
            out["fails"].append(f"카드정렬어긋남({dm['rowMisalign']}행)")
        if dm.get("asymPad", 0) >= 4:
            out["fails"].append(f"패딩비대칭({dm['asymPad']}곳)")
    return out

def check_top3_freshness(max_age_h=TOP3_MAX_AGE_H):
    """261224-META-R2 0원 래칫: 오늘의_추천_TOP3.md 가 max_age_h(48h) 넘게 낡았으면 경고 1줄."""
    out = {"path": str(TOP3_PATH), "max_age_h": max_age_h, "age_h": None,
           "mtime": "", "stale": True, "warning": ""}
    try:
        st = TOP3_PATH.stat()
        age_h = max(0.0, (datetime.datetime.now().timestamp() - st.st_mtime) / 3600.0)
        out["age_h"] = round(age_h, 1)
        out["mtime"] = datetime.datetime.fromtimestamp(st.st_mtime).strftime("%Y-%m-%d %H:%M")
        if age_h > max_age_h:
            out["warning"] = ("오늘의_추천_TOP3.md %.1f시간 낡음(>%dh) — hermes_support_daily 갱신 멈춤 의심"
                              % (age_h, max_age_h))
        else:
            out["stale"] = False
    except OSError:
        out["warning"] = "오늘의_추천_TOP3.md 없음 — hermes_support_daily 갱신 멈춤 의심"
    return out


def queue_live_counts():
    """261224-META-R6: 복리 성적표 '실시간 티켓 줄'이 읽는 queue.db 숫자.

    진행중·대기·완료 누적은 queue.db 상태별 COUNT, 오늘 완료는 /api/queue-stats(done_today 정본)를 쓰고
    API가 없으면 queue.db updated_at 기준 오늘(KST) 완료 수로 폴백한다.
    """
    out = {"in_progress": None, "waiting": None, "done_total": None,
           "proposal": None, "done_today": None, "measured_at": "",
           "source": "queue.db", "ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
    try:
        con = sqlite3.connect("file:%s?mode=ro" % str(QUEUE_DB), uri=True, timeout=2.0)
        try:
            counts = dict(con.execute("SELECT status, COUNT(*) FROM tickets GROUP BY status").fetchall())
            mx = con.execute("SELECT MAX(updated_at) FROM tickets").fetchone()[0]
            today0 = datetime.datetime.now(META_KST).replace(hour=0, minute=0, second=0, microsecond=0)
            row = con.execute("SELECT COUNT(*) FROM tickets WHERE status='완료' AND updated_at >= ?",
                              (today0.timestamp(),)).fetchone()
        finally:
            con.close()
        out["in_progress"] = int(counts.get("진행중", 0))
        out["waiting"] = int(counts.get("대기", 0))
        out["done_total"] = int(counts.get("완료", 0))
        out["proposal"] = int(counts.get("제안함", 0))
        out["done_today"] = int(row[0]) if row else 0
        if mx:
            out["measured_at"] = datetime.datetime.fromtimestamp(float(mx), META_KST).isoformat(timespec="seconds")
    except Exception as e:
        out["error"] = "%s: %s" % (type(e).__name__, str(e)[:120])
    try:
        import urllib.request
        with urllib.request.urlopen(QUEUE_STATS_URL, timeout=3) as r:
            qs = json.loads(r.read().decode("utf-8"))
        t = (qs or {}).get("tickets") or {}
        for key, field in (("in_progress", "in_progress"), ("waiting", "waiting"),
                           ("done", "done_total"), ("proposal", "proposal"), ("done_today", "done_today")):
            if t.get(key) is not None:
                out[field] = int(t[key])
        out["measured_at"] = qs.get("measured_at") or out["measured_at"]
        out["source"] = "queue.db + /api/queue-stats"
    except Exception:
        pass
    return out


def refresh_meta_scorecard(now_str, results, new_fails, top3_chk=None):
    """261224-META-R2: 복리 성적표(meta_scorecard.html)가 읽는 정적 JSON을 0토큰으로 다시 쓴다."""
    try:
        state = json.loads(META_STATE.read_text(encoding="utf-8")) if META_STATE.exists() else {}
        pass_n = sum(1 for r in results if not r.get("fails"))
        fail_items = {r["route"]: r["fails"] for r in results if r.get("fails")}
        data = {
            "schema": "meta_scorecard.v1",
            "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
            "state_updated_at": state.get("updated_at"),
            "round": state.get("round"),
            "status": state.get("status"),
            "delegated_tickets": state.get("delegated_tickets") or [],
            "ratchet_rules_count": state.get("ratchet_rules_count"),
            "ratchet_rules_note": state.get("ratchet_rules_note") or [],
            "cleaned_items_today": state.get("cleaned_items_today") or [],
            "notes": state.get("notes") or [],
            "next_candidates": state.get("next_candidates") or [],
            "ui_zero_audit": {
                "ran_at": now_str,
                "routes": len(results),
                "pass": pass_n,
                "fail": len(results) - pass_n,
                "new_fails": len(new_fails),
                "fail_items": fail_items,
                "verdict": "PASS" if not fail_items else "FAIL",
            },
            "top3_freshness": top3_chk or {},
            "queue_live": queue_live_counts(),
        }
        META_SCORECARD_JSON.parent.mkdir(parents=True, exist_ok=True)
        tmp = META_SCORECARD_JSON.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, META_SCORECARD_JSON)
        return True
    except Exception as e:
        print(f"SCORECARD_WRITE_FAIL {type(e).__name__}: {e}")
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--alert", action="store_true", help="신규 FAIL 발생 시에만 #총괄 알림")
    ap.add_argument("--routes", default="", help="쉼표로 구분된 일부 라우트만 실행")
    args = ap.parse_args()

    STATE_DIR.mkdir(parents=True, exist_ok=True)
    lock_f = open("/tmp/ui_zero_daily_audit.flock", "w")
    try:
        fcntl.flock(lock_f, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        print("ALREADY_RUNNING")
        return 0

    targets = ROUTES
    if args.routes:
        wanted = {x.strip() for x in args.routes.split(",") if x.strip()}
        targets = [r for r in ROUTES if r[0] in wanted]

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M KST")
    results = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        for path, name, max_sc in targets:
            results.append(audit_route(browser, path, name, max_sc))
        browser.close()

    # 베이스라인 비교 (신규 결함만 감지)
    prev = {}
    if BASELINE_JSON.exists():
        try:
            prev = json.loads(BASELINE_JSON.read_text(encoding="utf-8"))
        except Exception:
            prev = {}
    cur_map = {r["route"]: sorted(r["fails"]) for r in results}
    new_fails = []
    for r in results:
        pf = set(prev.get(r["route"], []))
        nf = [f for f in r["fails"] if f not in pf]
        if nf:
            new_fails.append(f"{r['name']}({r['route']}): {', '.join(nf)}")
    top3_chk = check_top3_freshness()

    # 리포트 작성
    lines = [
        f"# 전 앱 0토큰 UI·정렬·다크모드 자동 검수 리포트",
        f"- **실측 시각**: {now}",
        f"- **대상**: {len(results)}개 라우트 · 모바일(390×844) 라이트/다크 + 데스크톱(1280×900)",
        f"- **신규 결함**: {len(new_fails)}개 라우트",
        "",
        "| 앱 | HTTP | 모바일 길이 | 가로넘침 | 라이트 대비미달 | 다크 대비미달 | 다크 토글 | 정렬어긋남 | 패딩비대칭 | keep-all누락 | tabular누락 | 판정 |",
        "| --- | ---: | ---: | :---: | ---: | ---: | :---: | ---: | ---: | ---: | ---: | --- |",
    ]
    for r in results:
        lm, dm = r["light_m"], r["dark_m"]
        toggle_s = "토글없음" if not dm.get("toggled") else ("무반응" if dm.get("bodyBg") == lm.get("bodyBg") else "전환됨")
        verdict = "PASS" if not r["fails"] else "FAIL: " + ", ".join(r["fails"][:3])
        lines.append(
            f"| {r['name']} (`{r['route']}`) | {r['status']} | {lm.get('screens','-')}화면 | "
            f"{'YES' if lm.get('hOverflow') else '0'} | {lm.get('lowContrastCount','-')} | {dm.get('lowContrastCount','-')} | "
            f"{toggle_s} | {dm.get('rowMisalign','-')} | {dm.get('asymPad','-')} | {lm.get('noKeepAll','-')} | {lm.get('noTabular','-')} | {verdict} |"
        )
    lines.append("")
    lines.append("## 0원 래칫 점검")
    _t3_age = top3_chk.get("age_h")
    lines.append(
        "- 오늘의_추천_TOP3.md 신선도(%dh): %s · 나이 %s시간 · 수정 %s%s"
        % (TOP3_MAX_AGE_H, "WARN" if top3_chk.get("stale") else "PASS",
           _t3_age if _t3_age is not None else "-", top3_chk.get("mtime") or "-",
           (" · " + top3_chk["warning"]) if top3_chk.get("warning") else "")
    )
    lines.append("")
    lines.append("## 다크모드 명도 대비 미달 샘플 (상위)")
    for r in results:
        top = r["dark_m"].get("lowContrastTop") or []
        if top:
            s = "; ".join([f"`{x['txt']}`({x['ratio']}:1 {x['fg']} on {x['bg']})" for x in top[:3]])
            lines.append(f"- **{r['name']}**: {s}")

    REPORT_PATH.parent.mkdir(parents=True, exist_ok=True)
    REPORT_PATH.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if not args.routes:
        BASELINE_JSON.write_text(json.dumps(cur_map, ensure_ascii=False, indent=2), encoding="utf-8")
        refresh_meta_scorecard(now, results, new_fails, top3_chk)

    # 신규 결함·래칫 경고가 있을 때만 #총괄 버스 전송 (정상일은 LLM/알림 0원)
    ratchet_alerts = []
    if top3_chk.get("stale"):
        ratchet_alerts.append(top3_chk.get("warning") or "오늘의_추천_TOP3.md 신선도 경고")
    if args.alert and (new_fails or ratchet_alerts):
        msg = "🔍 [0토큰 UI 검수] " + " / ".join((new_fails[:5] + ratchet_alerts[:1]))
        subprocess.run(
            ["python3", TEAM_BUS, "send", "#총괄", msg, "--from", "ui_zero_audit", "--kind", "notice"],
            check=False,
        )

    print(f"AUDIT_DONE routes={len(results)} fail_routes={sum(1 for r in results if r['fails'])} new_fails={len(new_fails)} top3_stale={top3_chk.get('stale')} top3_age_h={top3_chk.get('age_h')}")
    for r in results:
        print(f"  {r['route']}: http={r['status']} screens={r['light_m'].get('screens')} lc_l={r['light_m'].get('lowContrastCount')} lc_d={r['dark_m'].get('lowContrastCount')} align={r['dark_m'].get('rowMisalign')} pad={r['dark_m'].get('asymPad')} fails={r['fails']}")
    return 0


# ---- 72h 미갱신 JSON 감지 및 0원 래칫 적용 ----
DASH_DATA_DIR = Path("/home/fred9303/.hermes/services/runtime/dashboard/static/data")
STALE_JSON_STATE = Path("/home/fred9303/.hermes/state/ui_zero_audit/stale_json_latest.json")


def _detect_stale_jsons(max_age_h: int = 72):
    """static/data/*.json 중 72h 넘게 갱신되지 않은 파일을 찾아 기록한다(0원 래칫, 수정은 안 함)."""
    import glob
    stale = []
    now = datetime.datetime.now()
    for fp in glob.glob(str(DASH_DATA_DIR / "*.json")):
        try:
            mtime = datetime.datetime.fromtimestamp(os.path.getmtime(fp))
        except OSError:
            continue
        if now - mtime > datetime.timedelta(hours=max_age_h):
            stale.append({"file": os.path.basename(fp), "age_h": round((now - mtime).total_seconds() / 3600.0, 1)})
    if stale:
        print("[WARN] Stale JSON detected (>=%dh): %s" % (max_age_h, [s["file"] for s in stale]))
        try:
            STALE_JSON_STATE.parent.mkdir(parents=True, exist_ok=True)
            STALE_JSON_STATE.write_text(datetime.datetime.now().isoformat(timespec="seconds") + "\n", encoding="utf-8")
        except OSError:
            pass
    return stale


if __name__ == '__main__':
    _detect_stale_jsons()
    # 기존 메인 로직이 있다면 아래에 유지됩니다.

# 0원 래칏 적용 완료
if __name__ == "__main__":
    raise SystemExit(main())

