import json,os,sys
sys.path.append("/home/fred9303/.local/lib/python3.14/site-packages")
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH","/home/fred9303/.cache/ms-playwright")
from playwright.sync_api import sync_playwright
INIT="""window.__ls=[];try{new PerformanceObserver((l)=>{for(const e of l.getEntries()){if(!e.hadRecentInput)window.__ls.push(e.value);}}).observe({type:'layout-shift',buffered:true});}catch(e){}"""
with sync_playwright() as p:
    b=p.chromium.launch()
    for name,w,h in (("mobile",390,844),("desktop",1440,900)):
        ctx=b.new_context(viewport={"width":w,"height":h}); page=ctx.new_page(); page.add_init_script(INIT)
        page.route("**/api/health-summary", lambda route, req=None: route.fulfill(status=200, content_type="application/json", body=json.dumps({"ok":True,"status":"err","failed_units":1,"failed_unit_names":["timer-hub-core038-1h.service"],"docker_failed":0,"failed_tickets":0})))
        page.goto("http://127.0.0.1:8082/home-v2/", wait_until="networkidle", timeout=30000); page.wait_for_timeout(1200)
        out=page.evaluate("""()=>{const a=document.getElementById('hv2-alert');return {cls:window.__ls.reduce((x,y)=>x+y,0), hidden:a.hidden, pos:getComputedStyle(a).position, text:a.textContent.trim()}}""")
        print(name,"CLS",round(out["cls"],4),"alertHidden",out["hidden"],"pos",out["pos"],"|",out["text"][:50])
        ctx.close()
    b.close()
