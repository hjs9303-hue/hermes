import json,os,sys
sys.path.append("/home/fred9303/.local/lib/python3.14/site-packages")
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH","/home/fred9303/.cache/ms-playwright")
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch(); ctx=b.new_context(viewport={"width":390,"height":844}); page=ctx.new_page()
    errs=[]; page.on("pageerror", lambda e: errs.append(str(e))); page.on("console", lambda m: errs.append(m.text) if m.type=="error" else None)
    page.goto("http://127.0.0.1:8082/home-v2/", wait_until="networkidle", timeout=30000); page.wait_for_timeout(900)
    out=page.evaluate("""()=>{const q=s=>document.querySelector(s);return {
      heroHidden:q('#hv-hero').hidden, contHidden:q('#hv-continue').hidden, opsHidden:q('#hv-ops').hidden,
      stats:q('#st-progress').textContent, topApps:document.querySelectorAll('#top-apps a').length,
      brief:!!document.querySelector('.brief-num'), overflowX:Math.max(0,document.documentElement.scrollWidth-window.innerWidth)}}""")
    print(json.dumps(out,ensure_ascii=False), "errors:", errs)
    b.close()
