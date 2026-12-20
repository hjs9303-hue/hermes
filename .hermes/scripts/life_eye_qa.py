#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""생활앱 눈검수 — 390x844 캡처, 상태색·막대·숫자 합·완료 체크·대비 계산."""
import json
import sys

from playwright.sync_api import sync_playwright

TOK = open("/tmp/life_tok.txt").read().strip()
NAME, VAL = TOK.split("=", 1)
BASE = "http://127.0.0.1:8082"
OUT = "/tmp/life_shot"


def lum(rgb):
    def f(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def ratio(a, b):
    la, lb = lum(a), lum(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def parse_rgb(s):
    import re
    m = re.findall(r"[\d.]+", s)
    return tuple(int(float(x)) for x in m[:3])


def contrast_report(page, label):
    rows = page.evaluate("""() => {
      const out=[];
      const els=[...document.querySelectorAll('body *')].filter(e=>e.offsetParent!==null);
      const pick=(e)=>{
        const cs=getComputedStyle(e);
        let bg=cs.backgroundColor;
        let p=e;
        while((bg==='rgba(0, 0, 0, 0)'||bg==='transparent') && p && p!==document.documentElement){
          p=p.parentElement; if(p) bg=getComputedStyle(p).backgroundColor;
        }
        return {color:cs.color, bg:bg, fs:parseFloat(cs.fontSize), fw:cs.fontWeight,
                txt:(e.textContent||'').trim().slice(0,24)};
      };
      const want=['h1','.ttl','.hint3','.meta','.sumc span','.sumc b','.tab','.sync','h3.sec','.who','.dd'];
      want.forEach(sel=>{
        document.querySelectorAll(sel).forEach(e=>{ if(e.offsetParent!==null) out.push(pick(e)); });
      });
      return out;
    }""")
    res = []
    for r in rows:
        try:
            c = parse_rgb(r["color"]); b = parse_rgb(r["bg"])
            rt = ratio(c, b)
            need = 3.0 if (r["fs"] > 18 or (r["fs"] >= 14 and int(str(r["fw"]).replace("normal", "400")) >= 700)) else 4.5
            res.append({"txt": r["txt"], "fs": r["fs"], "ratio": round(rt, 2), "need": need,
                        "ok": rt >= need, "fg": r["color"], "bg": r["bg"]})
        except Exception:
            pass
    bad = [x for x in res if not x["ok"]]
    return {"label": label, "n": len(res), "bad": len(bad), "worst": sorted(res, key=lambda x: x["ratio"])[:6], "badrows": bad[:8]}


def shoot(browser, dark, name):
    ctx = browser.new_context(
        viewport={"width": 390, "height": 844}, device_scale_factor=2,
        color_scheme="dark" if dark else "light")
    ctx.add_cookies([{"name": NAME, "value": VAL, "url": BASE}])
    pg = ctx.new_page()
    errs = []
    pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
    pg.goto(BASE + "/life-app/test", wait_until="networkidle")
    pg.wait_for_timeout(1200)
    info = pg.evaluate("""() => {
      const q=s=>document.querySelector(s);
      const sum=[...document.querySelectorAll('.sumc b')].map(e=>+e.textContent);
      const lst=[...document.querySelectorAll('.lst .it')].length;
      const st={};
      document.querySelectorAll('.lst .it').forEach(e=>{
        const c=[...e.classList].find(x=>x.startsWith('s-'));
        st[c]=(st[c]||0)+1;
      });
      const bars=[...document.querySelectorAll('.bar i')].map(e=>e.style.width);
      return {sum, sumTotal:sum.reduce((a,b)=>a+b,0), listCount:lst, states:st,
              bars, title:document.title,
              who:[...document.querySelectorAll('.who')].map(e=>e.textContent.trim()),
              overflowX: document.documentElement.scrollWidth - document.documentElement.clientWidth,
              bodyText: (document.body.innerText||'').length};
    }""")
    pg.screenshot(path="%s/%s.png" % (OUT, name), full_page=True)
    cont = contrast_report(pg, name)
    # toggle test
    before = pg.evaluate("() => document.querySelectorAll('.it.s-done').length")
    pg.evaluate("""() => {
      const b=document.querySelector('.it.s-later .ck, .it.s-soon .ck, .it.s-missed .ck');
      if(b) b.click();
    }""")
    pg.wait_for_timeout(900)
    after = pg.evaluate("() => document.querySelectorAll('.it.s-done').length")
    pg.screenshot(path="%s/%s_after.png" % (OUT, name), full_page=True)
    ctx.close()
    return {"name": name, "info": info, "contrast": cont, "console_errors": errs[:5],
            "toggle": {"done_before": before, "done_after": after}}


def main():
    import os
    os.makedirs(OUT, exist_ok=True)
    with sync_playwright() as p:
        pw = p.chromium.launch(headless=True)
        r1 = shoot(pw, False, "light")
        r2 = shoot(pw, True, "dark")
        pw.close()
    print(json.dumps({"light": r1, "dark": r2}, ensure_ascii=False, indent=1))


if __name__ == "__main__":
    main()
