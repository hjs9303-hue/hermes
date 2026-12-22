#!/usr/bin/env python3
"""390px 정렬/글자잘림/카드 비뚤어짐 스캔 (교번 제외 10앱)."""
import json, os, sys, time
from playwright.sync_api import sync_playwright

BASE = "http://127.0.0.1:8082"
APPS = [("index", "/"), ("music", "/music.html"), ("invest", "/invest.html"),
        ("study", "/study.html"), ("life", "/life.html"), ("news", "/news.html"),
        ("deck", "/deck.html"), ("aptech", "/aptech.html"),
        ("collab", "/collab.html"), ("work", "/work-app")]
APP_CLICKS = {
    "deck": ["카드 1:1", "슬라이드", "어둡게"],
    "work": ["일차별", "고장 찾기", "용어 사전", "비상 대응", "자료실", "홈"],
    "life": ["가족일정", "집안관리", "돈흐름", "유주기록", "홈"],
    "index": [],  # 하단탭은 별도 라벨 클릭
}
INDEX_TABS = ["투자", "뉴스", "생활", "운영", "홈"]
BAD = ["삭제", "초기화", "로그아웃", "결제", "구매", "전송", "보내기", "제출",
       "저장", "확인", "취소", "닫기", "설치", "잠금", "디자인", "설정", "작업"]
TAB_SEL = ("[role=tab], nav button, nav a, button[class*=tab], [class*=tab] button,"
           " [class*=Tab] button, footer button, [class*=bottom] button,"
           " [class*=Bottom] button, [class*=nav] button")

SCAN = r"""() => {
  const W = document.documentElement.clientWidth;
  const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none'
      && parseFloat(s.opacity) > 0.05; };
  const sel = el => {
    let p = el.tagName.toLowerCase();
    if (el.id) p += '#' + el.id;
    const cls = [...el.classList].slice(0, 3).join('.');
    if (cls) p += '.' + cls;
    return p.slice(0, 90);
  };
  const txt = el => (el.innerText || el.textContent || '').trim().replace(/\s+/g, ' ').slice(0, 60);
  const inScrollX = el => { let a = el.parentElement;
    while (a && a !== document.body) { const s = getComputedStyle(a);
      if ((s.overflowX === 'auto' || s.overflowX === 'scroll') && a.scrollWidth > a.clientWidth + 4) return true;
      a = a.parentElement; } return false; };
  const inSvg = el => !!el.closest('svg');
  const all = [...document.querySelectorAll('body *')].filter(el => vis(el) && !inSvg(el));
  const out = {vw: W, docOverflowX: document.documentElement.scrollWidth - W,
    scrollH: document.documentElement.scrollHeight,
    hOverflow: [], clippedX: [], clippedY: [], nowrapSpill: [], spillParent: [],
    cardRow: [], cardStack: [], overlap: [], tiny: [], cramped: [], imgDistort: [],
    breakAll: [], fixedBars: [], leftInsets: {}};
  // 1) 화면 밖으로 나간 요소
  for (const el of all) {
    const r = el.getBoundingClientRect();
    if (r.width < 8 || r.height < 8) continue;
    const excess = Math.max(r.right - W, -r.left);
    if (excess > 2 && !inScrollX(el)) {
      const s = getComputedStyle(el);
      if (s.position === 'fixed' && r.width > W) { /* fixed 전체폭은 별도 */ }
      out.hOverflow.push({sel: sel(el), text: txt(el), left: Math.round(r.left),
        right: Math.round(r.right), w: Math.round(r.width), excess: Math.round(excess),
        pos: s.position});
    }
  }
  // 부모와 같은 초과는 자식만 남기기 (가장 안쪽 우선): 초과값 같고 포함관계면 부모 제거
  out.hOverflow.sort((a, b) => b.excess - a.excess);
  out.hOverflow = out.hOverflow.slice(0, 40);
  // 2) 글자 잘림 (overflow hidden + scroll 크기 초과)
  for (const el of all) {
    if (!txt(el)) continue;
    const s = getComputedStyle(el);
    const dx = el.scrollWidth - el.clientWidth, dy = el.scrollHeight - el.clientHeight;
    if (dx > 3 && (s.overflowX === 'hidden' || s.overflowX === 'clip') && !inScrollX(el)) {
      out.clippedX.push({sel: sel(el), text: txt(el), dx, cw: el.clientWidth,
        ellipsis: s.textOverflow === 'ellipsis', nowrap: s.whiteSpace === 'nowrap'});
    }
    if (dy > 6 && (s.overflowY === 'hidden' || s.overflowY === 'clip')
        && el.clientHeight > 10 && el.tagName !== 'BODY') {
      // 자식이 전부 absolute인 장식 컨테이너 제외
      const kids = [...el.children].filter(vis);
      if (kids.length && kids.every(k => getComputedStyle(k).position === 'absolute')) continue;
      out.clippedY.push({sel: sel(el), text: txt(el), dy, ch: el.clientHeight});
    }
    if (s.whiteSpace === 'nowrap' && dx > 3 && s.overflowX === 'visible' && !inScrollX(el)
        && el.children.length === 0) {
      out.nowrapSpill.push({sel: sel(el), text: txt(el), dx});
    }
    if (s.wordBreak === 'break-all' && /[가-힣]/.test(txt(el)) && el.children.length === 0
        && txt(el).length > 8) {
      out.breakAll.push({sel: sel(el), text: txt(el)});
    }
  }
  out.clippedX.sort((a, b) => b.dx - a.dx); out.clippedX = out.clippedX.slice(0, 30);
  out.clippedY.sort((a, b) => b.dy - a.dy); out.clippedY = out.clippedY.slice(0, 20);
  out.nowrapSpill = out.nowrapSpill.slice(0, 20);
  out.breakAll = out.breakAll.slice(0, 10);
  // 3) 부모 밖으로 삐져나온 글자 요소
  for (const el of all) {
    if (el.children.length || !txt(el) || !el.parentElement) continue;
    const r = el.getBoundingClientRect(), pr = el.parentElement.getBoundingClientRect();
    if (pr.width < 40) continue;
    const over = Math.max(r.right - pr.right, pr.left - r.left);
    if (over > 4 && !inScrollX(el)) {
      const ps = getComputedStyle(el.parentElement);
      if (ps.overflowX === 'hidden') continue; // 잘림 항목에서 이미 잡음
      out.spillParent.push({sel: sel(el), parent: sel(el.parentElement), text: txt(el),
        over: Math.round(over)});
    }
  }
  out.spillParent.sort((a, b) => b.over - a.over); out.spillParent = out.spillParent.slice(0, 20);
  // 4) 카드 행/스택 비뚤어짐
  const cardLike = el => /card|tile|item|panel|box/i.test(el.className || '')
    || ['ARTICLE', 'LI', 'SECTION'].includes(el.tagName);
  const parents = new Set();
  all.filter(cardLike).forEach(el => { if (el.parentElement) parents.add(el.parentElement); });
  for (const p of parents) {
    const kids = [...p.children].filter(k => vis(k) && cardLike(k));
    if (kids.length < 2) continue;
    const rects = kids.map(k => ({k, r: k.getBoundingClientRect()}));
    // 같은 행 높이 차
    const rows = [];
    for (const it of rects) {
      const row = rows.find(x => Math.abs(x[0].r.top - it.r.top) <= 4);
      if (row) row.push(it); else rows.push([it]);
    }
    for (const row of rows) {
      if (row.length < 2) continue;
      const hs = row.map(x => x.r.height);
      const diff = Math.max(...hs) - Math.min(...hs);
      if (diff > 14 && diff > Math.max(...hs) * 0.18) {
        out.cardRow.push({parent: sel(p), n: row.length,
          heights: hs.map(h => Math.round(h)), diff: Math.round(diff),
          texts: row.map(x => txt(x.k).slice(0, 24))});
      }
      // 행 안 카드 너비 들쭉날쭉 (같은 행 3개 이상, 의도된 2열 비대칭 제외 위해 25% 초과만)
      const ws = row.map(x => x.r.width);
      if (row.length >= 3 && Math.max(...ws) - Math.min(...ws) > Math.max(...ws) * 0.3) {
        out.cardRow.push({parent: sel(p), n: row.length, widthRagged: ws.map(w => Math.round(w)),
          texts: row.map(x => txt(x.k).slice(0, 24))});
      }
    }
    // 세로 스택 전체폭 카드 좌/우 정렬
    const wide = rects.filter(x => x.r.width > W * 0.6);
    if (wide.length >= 3) {
      const lefts = wide.map(x => Math.round(x.r.left)), rights = wide.map(x => Math.round(x.r.right));
      const lSpread = Math.max(...lefts) - Math.min(...lefts);
      const rSpread = Math.max(...rights) - Math.min(...rights);
      if (lSpread > 4 || rSpread > 4) {
        out.cardStack.push({parent: sel(p), n: wide.length, lefts: [...new Set(lefts)].slice(0, 8),
          rights: [...new Set(rights)].slice(0, 8), lSpread, rSpread});
      }
    }
  }
  out.cardRow = out.cardRow.slice(0, 20); out.cardStack = out.cardStack.slice(0, 20);
  // 5) 형제 겹침 (글자 있는 요소끼리, absolute 배지 제외)
  const byParent = new Map();
  for (const el of all) {
    if (!el.parentElement || el.children.length > 2 || !txt(el)) continue;
    const s = getComputedStyle(el);
    if (s.position === 'absolute' || s.position === 'fixed') continue;
    const r = el.getBoundingClientRect();
    if (r.width < 30 || r.height < 14) continue;
    if (!byParent.has(el.parentElement)) byParent.set(el.parentElement, []);
    byParent.get(el.parentElement).push({el, r});
  }
  for (const [p, kids] of byParent) {
    if (kids.length < 2 || kids.length > 40) continue;
    for (let i = 0; i < kids.length; i++) for (let j = i + 1; j < kids.length; j++) {
      const a = kids[i].r, b = kids[j].r;
      const ox = Math.min(a.right, b.right) - Math.max(a.left, b.left);
      const oy = Math.min(a.bottom, b.bottom) - Math.max(a.top, b.top);
      if (ox > 8 && oy > 8) {
        const area = ox * oy, small = Math.min(a.width * a.height, b.width * b.height);
        if (area > small * 0.35) {
          out.overlap.push({parent: sel(p), a: sel(kids[i].el), aText: txt(kids[i].el).slice(0, 30),
            b: sel(kids[j].el), bText: txt(kids[j].el).slice(0, 30),
            ox: Math.round(ox), oy: Math.round(oy)});
        }
      }
    }
  }
  out.overlap = out.overlap.slice(0, 15);
  // 6) 작은 글자 / 줄간격 눌림
  for (const el of all.slice(0, 1500)) {
    const hasText = [...el.childNodes].some(n => n.nodeType === 3 && n.textContent.trim().length >= 2);
    if (!hasText) continue;
    const s = getComputedStyle(el), fs = parseFloat(s.fontSize);
    if (fs < 10) out.tiny.push({sel: sel(el), text: txt(el).slice(0, 40), fs});
    const lh = parseFloat(s.lineHeight);
    const r = el.getBoundingClientRect();
    if (lh && fs && lh / fs < 1.12 && r.height > fs * 1.9 && txt(el).length > 20) {
      out.cramped.push({sel: sel(el), text: txt(el).slice(0, 40), fs, lh: Math.round(lh * 10) / 10});
    }
  }
  out.tiny = out.tiny.slice(0, 20); out.cramped = out.cramped.slice(0, 10);
  // 7) 이미지 찌그러짐
  document.querySelectorAll('img').forEach(img => {
    if (!vis(img) || !img.naturalWidth) return;
    const r = img.getBoundingClientRect(), s = getComputedStyle(img);
    if (s.objectFit !== 'fill' && s.objectFit !== 'none') return;
    const nat = img.naturalWidth / img.naturalHeight, ren = r.width / r.height;
    if (Math.abs(nat - ren) / nat > 0.12 && r.width > 40) {
      out.imgDistort.push({sel: sel(img), src: (img.currentSrc || '').slice(-50),
        nat: Math.round(nat * 100) / 100, ren: Math.round(ren * 100) / 100,
        w: Math.round(r.width), h: Math.round(r.height)});
    }
  });
  // 8) fixed 바 + 본문 여백
  document.querySelectorAll('body *').forEach(el => {
    const s = getComputedStyle(el);
    if (s.position !== 'fixed' || !vis(el)) return;
    const r = el.getBoundingClientRect();
    if (r.width > W * 0.7 && r.height >= 40 && r.height < 220) {
      out.fixedBars.push({sel: sel(el), top: Math.round(r.top), h: Math.round(r.height),
        text: txt(el).slice(0, 40)});
    }
  });
  out.bodyPadBottom = parseFloat(getComputedStyle(document.body).paddingBottom) || 0;
  // 9) 전체폭 블록 왼쪽 들여쓰기 분포
  for (const el of all) {
    const r = el.getBoundingClientRect();
    if (r.width > W * 0.75 && r.width <= W && r.height > 30 && cardLike(el)) {
      const L = Math.round(r.left);
      out.leftInsets[L] = (out.leftInsets[L] || 0) + 1;
    }
  }
  return out;
}"""


def dismiss(page):
    try:
        for m in page.query_selector_all('[role=dialog][aria-modal="true"]'):
            if not m.is_visible():
                continue
            bb = m.bounding_box()
            if not bb or bb["width"] < 200 or bb["height"] < 200:
                continue
            for b in m.query_selector_all("button,a,[role=button]"):
                try:
                    if b.is_visible() and (b.inner_text() or "").strip() in ("건너뛰기", "닫기", "시작하기"):
                        b.click(timeout=3000)
                        page.wait_for_timeout(800)
                        return True
                except Exception:
                    pass
    except Exception:
        pass
    return False


def find_label(page, label):
    cands = []
    for h in page.query_selector_all("button,a,[role=tab],[role=button]"):
        try:
            if not h.is_visible():
                continue
            t = (h.inner_text() or "").strip()
        except Exception:
            continue
        if t == label:
            return h
        if t.startswith(label) and len(t) < len(label) + 8:
            cands.append(h)
    return cands[0] if cands else None


def scan_state(page, app, state):
    # iframe 앱(news) 대응: 메인 + 같은 호스트 프레임
    frames = [page] + [f for f in page.frames[1:] if f.url.startswith(BASE)]
    merged = None
    for fr in frames:
        try:
            m = fr.evaluate(SCAN)
        except Exception as e:
            continue
        m["frame"] = fr.url
        if merged is None:
            merged = m
        else:
            for k in ("hOverflow", "clippedX", "clippedY", "nowrapSpill", "spillParent",
                      "cardRow", "cardStack", "overlap", "tiny", "cramped",
                      "imgDistort", "breakAll", "fixedBars"):
                merged[k] = merged.get(k, []) + m.get(k, [])
            merged["docOverflowX"] = max(merged["docOverflowX"], m["docOverflowX"])
    if merged is None:
        merged = {"error": "scan failed"}
    merged["app"] = app
    merged["state"] = state
    merged["url"] = page.url
    return merged


def main():
    only = sys.argv[1:]
    apps = [(n, p) for n, p in APPS if not only or n in only]
    os.makedirs("/tmp/align_scan", exist_ok=True)
    results = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        for name, path in apps:
            ctx = browser.new_context(
                viewport={"width": 390, "height": 844}, service_workers="block",
                user_agent="Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) "
                           "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 "
                           "Mobile/15E148 Safari/604.1")
            page = ctx.new_page()
            home = BASE + path
            try:
                resp = page.goto(home, wait_until="domcontentloaded", timeout=30000)
                page.wait_for_timeout(3500)
                dismissed = dismiss(page)
                if dismissed:
                    page.wait_for_timeout(800)
                r = scan_state(page, name, "첫화면")
                r["status"] = resp.status if resp else None
                r["dismissed"] = dismissed
                results.append(r)
                try:
                    page.screenshot(path=f"/tmp/align_scan/{name}_home.png")
                except Exception:
                    pass
                # 탭 클릭 후 화면도 스캔
                labels = list(APP_CLICKS.get(name, []))
                if name == "index":
                    labels = INDEX_TABS
                if not labels:
                    seen = set()
                    for h in page.query_selector_all(TAB_SEL)[:80]:
                        try:
                            t = (h.inner_text() or "").strip().replace("\n", " ")[:20]
                            if not t or t in seen or any(b in t for b in BAD):
                                continue
                            if not h.is_visible():
                                continue
                            seen.add(t)
                            labels.append(t)
                            if len(labels) >= 6:
                                break
                        except Exception:
                            continue
                for label in labels[:7]:
                    try:
                        h = find_label(page, label)
                        if h is None:
                            results.append({"app": name, "state": label, "error": "버튼 없음"})
                            continue
                        h.scroll_into_view_if_needed(timeout=3000)
                        h.click(timeout=4000)
                        page.wait_for_timeout(1100)
                        dismiss(page)
                        if page.url.split("#")[0] != home.split("#")[0] and name != "news":
                            results.append({"app": name, "state": label, "nav": page.url})
                            page.goto(home, wait_until="domcontentloaded", timeout=30000)
                            page.wait_for_timeout(2500)
                            dismiss(page)
                            continue
                        results.append(scan_state(page, name, label))
                    except Exception as e:
                        results.append({"app": name, "state": label,
                                        "error": str(e)[:160].replace("\n", " ")})
                        try:
                            page.goto(home, wait_until="domcontentloaded", timeout=30000)
                            page.wait_for_timeout(2000)
                            dismiss(page)
                        except Exception:
                            pass
            except Exception as e:
                results.append({"app": name, "state": "첫화면", "fatal": str(e)[:250]})
            ctx.close()
            print(f"done {name}", flush=True)
        browser.close()
    out = {"ts": time.strftime("%Y-%m-%d %H:%M:%S"), "results": results}
    with open("/tmp/align_scan/result.json", "w") as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    # 요약 출력
    for r in results:
        if "error" in r or "fatal" in r or "nav" in r:
            print(f"[{r['app']}/{r['state']}] {r.get('error') or r.get('fatal') or ('이동 ' + r['nav'])}")
            continue
        counts = {k: len(r.get(k, [])) for k in
                  ("hOverflow", "clippedX", "clippedY", "nowrapSpill", "spillParent",
                   "cardRow", "cardStack", "overlap", "tiny", "cramped",
                   "imgDistort", "breakAll")}
        print(f"[{r['app']}/{r['state']}] docOX={r['docOverflowX']} scrollH={r['scrollH']} "
              f"{counts} insets={r.get('leftInsets')} fixed={r.get('fixedBars')} padB={r.get('bodyPadBottom')}")


if __name__ == "__main__":
    main()
