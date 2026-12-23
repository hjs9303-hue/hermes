# -*- coding: utf-8 -*-
"""
Galaxy Watch8 Classic 46mm (480x480 circular, rotating bezel)
4-App Ultra-Light PWA Suite (server.py / routes/watch.py absorption module)

- New daemons / new packages / scripts/ root files: 0
- Rollback flag: WATCH_SUITE_V1=0 (instant fallback, zero delete)
- Invest: READ_ONLY (order_enabled: false hardcoded)
- Study: Busan Metro Line 2 train-operator (기계일반+NCS+철도안전법령) only
- Privacy: zero PII, zero tokens/secrets, badge/number summaries only
- NO POST /exec
"""

import hashlib
import json
import os
import re
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

KST = timezone(timedelta(hours=9))

WATCH_FLAG_ENV = "WATCH_SUITE_V1"
SAFE_RADIUS_PX = 210
DISPLAY_SIZE_PX = 480
MAX_HTML_BYTES = 10240

FORBIDDEN_STUDY_TERMS = (
    "전기기초",
    "VVVF",
    "vvvf",
    "산안산기",
    "산업안전",
    "플랜",
)

SECRET_KEY_PATTERN = re.compile(
    r"(token|secret|password|passwd|api_?key|auth|cookie|bearer|private_?key|ssn|phone|email)",
    re.IGNORECASE,
)

SECRET_VAL_PATTERN = re.compile(
    r"(sk-[A-Za-z0-9_-]{8,}|ghp_[A-Za-z0-9]{10,}|Bearer\s+\S+|eyJ[A-Za-z0-9_-]{10,}|01[016789]-?\d{3,4}-?\d{4})"
)

ALLOWED_ROUTES = {
    "/watch": "clock",
    "/watch/shift": "shift",
    "/watch/invest": "invest",
    "/watch/study": "study",
    "/watch/music": "music",
}

DEFAULT_STUDY_CARDS = [
    {
        "id": "st_01",
        "cat": "기계제작",
        "q": "선반 작업에서 칩이 길게 말리는 연속형 칩 발생 조건은?",
        "a": "연성재료 · 고속절삭 · 큰 경사각 · 얇은 절입",
    },
    {
        "id": "st_02",
        "cat": "기계설계",
        "q": "볼트 체결 시 풀림 방지용 스프링 와셔의 핵심 원리는?",
        "a": "탄성 반발력과 모서리 파고듦(마찰 증대)",
    },
    {
        "id": "st_03",
        "cat": "기계재료",
        "q": "탄소강 담금질(Quenching) 후 취성 제거 열처리는?",
        "a": "뜨임(Tempering) — 경도 약간↓, 인성↑",
    },
    {
        "id": "st_04",
        "cat": "NCS",
        "q": "명제 P→Q가 참일 때 반드시 참인 동치 명제는?",
        "a": "대우(~Q → ~P)",
    },
]

DEFAULT_INVEST_ITEMS = [
    {"sym": "TQQQ", "price": "-", "chg": "-", "sig": "HOLD", "note": "데이터 대기"},
    {"sym": "SOXL", "price": "-", "chg": "-", "sig": "HOLD", "note": "데이터 대기"},
    {"sym": "NVDA", "price": "-", "chg": "-", "sig": "HOLD", "note": "데이터 대기"},
]

SHIFT_LABELS = {
    "주": "주간",
    "주간": "주간",
    "야": "야간",
    "야간": "야간",
    "비": "비번",
    "비번": "비번",
    "휴": "휴일",
    "휴일": "휴일",
    "연": "연차",
}

WATCH_MANIFEST_JSON = json.dumps(
    {
        "name": "N100 Watch Hub",
        "short_name": "N100워치",
        "start_url": "/watch",
        "display": "standalone",
        "background_color": "#000000",
        "theme_color": "#000000",
        "icons": [],
    },
    ensure_ascii=False,
)

# Ultra-light single HTML shell (< 10KB UTF-8, inline CSS + JS, zero external deps)
WATCH_HTML_TEMPLATE = """<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no,viewport-fit=cover">
<meta name="theme-color" content="#000000">
<title>N100 Watch</title>
<link rel="manifest" href="/watch/manifest.json">
<style>
:root{--bg:#000;--fg:#f4f4f5;--mut:#a1a1aa;--ac:#38bdf8;--ok:#34d399;--wn:#fbbf24;--er:#f87171;--card:#18181b}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent;user-select:none}
html,body{margin:0;padding:0;width:100%;height:100%;background:var(--bg);color:var(--fg);font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif;overflow:hidden;touch-action:pan-y}
.shell{position:relative;width:min(100vw,100vh,480px);height:min(100vw,100vh,480px);margin:0 auto;border-radius:50%;clip-path:circle(50% at 50% 50%);background:#000;display:flex;align-items:center;justify-content:center;overflow:hidden}
.rings{position:absolute;inset:0;width:100%;height:100%;pointer-events:none;transform:rotate(-90deg)}
.rings circle{fill:none;stroke-linecap:round}
.safe{position:relative;z-index:2;width:62%;height:62%;display:flex;flex-direction:column;align-items:center;justify-content:center;text-align:center;gap:6px;padding:6px}
.kicker{font-size:12px;letter-spacing:.08em;color:var(--mut);text-transform:uppercase}
.big{font-size:48px;font-weight:700;line-height:1.05;font-variant-numeric:tabular-nums;letter-spacing:-.02em}
.mid{font-size:26px;font-weight:700;line-height:1.18;word-break:keep-all}
.sub{font-size:15px;line-height:1.3;color:var(--mut);word-break:keep-all;max-height:3.9em;overflow:hidden}
.pill{display:inline-flex;align-items:center;gap:6px;padding:5px 14px;border-radius:999px;background:var(--card);font-size:14px;font-weight:600;border:1px solid #27272a}
.ok{color:var(--ok)}.wn{color:var(--wn)}.er{color:var(--er)}.ac{color:var(--ac)}
.row{display:flex;gap:8px;justify-content:center;flex-wrap:wrap;margin-top:4px}
.card{width:100%;padding:12px 14px;border-radius:20px;background:var(--card);border:1px solid #27272a}
.dots{position:absolute;bottom:22px;left:0;right:0;display:flex;justify-content:center;gap:7px;z-index:3}
.dot{width:7px;height:7px;border-radius:50%;background:#3f3f46;transition:all .18s}
.dot.on{width:18px;border-radius:99px;background:var(--ac)}
.ro{position:absolute;top:22px;left:50%;transform:translateX(-50%);font-size:10px;color:#71717a;letter-spacing:.06em;z-index:3}
.aod .rings,.aod .dots,.aod .ro,.aod .sub,.aod .row,.aod .pill{opacity:.22}
.aod .big,.aod .mid{font-weight:400;color:#d4d4d8}
.tl4{display:grid;grid-template-columns:1fr 1fr;gap:5px;width:100%}
.tl4c{background:var(--card);border:1px solid #27272a;border-radius:11px;padding:4px;display:flex;flex-direction:column;align-items:center}
.tl4k{font-size:10px;color:var(--mut)}.tl4v{font-size:18px;font-weight:800;font-variant-numeric:tabular-nums}
.tl4c.ok{background:rgba(16,185,129,.16);border-color:rgba(16,185,129,.5)}.tl4c.er{background:rgba(239,68,68,.22);border-color:rgba(239,68,68,.7)}
.tl4p{font-size:11px;font-weight:700;padding:3px 9px;border-radius:999px;max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.tl4p.ok{background:rgba(16,185,129,.2);color:var(--ok)}.tl4p.er{background:rgba(239,68,68,.25);color:var(--er)}
@media(max-width:360px){.big{font-size:38px}.mid{font-size:21px}.sub{font-size:13px}}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
</style>
</head>
<body>
<main id="app" class="shell" role="application" aria-label="N100 워치 허브">
<div class="ro" id="hdr">N100 · RO</div>
<svg class="rings" viewBox="0 0 480 480" aria-hidden="true">
<circle cx="240" cy="240" r="224" stroke="#18181b" stroke-width="10"/>
<circle id="rDone" cx="240" cy="240" r="224" stroke="#34d399" stroke-width="10" stroke-dasharray="1407" stroke-dashoffset="1407"/>
<circle cx="240" cy="240" r="208" stroke="#18181b" stroke-width="7"/>
<circle id="rCpu" cx="240" cy="240" r="208" stroke="#38bdf8" stroke-width="7" stroke-dasharray="1307" stroke-dashoffset="1307"/>
</svg>
<section id="view" class="safe" tabindex="0"></section>
<nav class="dots" id="dots" aria-label="앱 전환"></nav>
</main>
<script>
(()=>{
"use strict";
const VIEWS=["clock","shift","invest","study","music"];
const INIT="__INIT_VIEW__";
let vi=Math.max(0,VIEWS.indexOf(INIT)),ii=0,si=0,flip=false,st=null,etag="",aodT=0,wAcc=0,tx=null;
const $=id=>document.getElementById(id);
const app=$("app"),view=$("view"),dots=$("dots"),hdr=$("hdr");
const esc=s=>String(s??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const wake=()=>{app.classList.remove("aod");clearTimeout(aodT);aodT=setTimeout(()=>app.classList.add("aod"),15000)};
const setArc=(id,r,pct)=>{const c=2*Math.PI*r,p=Math.max(0,Math.min(1,pct||0)),el=$(id);if(el){el.setAttribute("stroke-dasharray",c.toFixed(1));el.setAttribute("stroke-dashoffset",(c*(1-p)).toFixed(1))}};
const sigCls=s=>s==="BUY"||s==="BULL"?"ok":s==="SELL"||s==="BEAR"||s==="WARN"?"er":"wn";
const renderDots=()=>{dots.innerHTML=VIEWS.map((v,i)=>`<span class="dot${i===vi?" on":""}"></span>`).join("")};
function render(){
renderDots();
const v=VIEWS[vi];
if(!st){view.innerHTML=`<div class="kicker">로딩 중</div><div class="mid">N100 연결</div>`;return}
const h=st.health||{},sh=st.shift||{},inv=st.invest||{},std=st.study||{},mus=st.music||{};
const done=Number(h.done_count||0),goal=Math.max(1,Number(h.goal_count||20)),cpu=Number(h.cpu_pct||0);
setArc("rDone",224,done/goal);
setArc("rCpu",208,cpu/100);
if(v==="clock"){
const now=new Date(),hh=String(now.getHours()).padStart(2,"0"),mm=String(now.getMinutes()).padStart(2,"0");
hdr.textContent=`관제 ${hh}:${mm}`;
const dt=h.done_today??done,dg=h.doing??Number(h.workers||0),wt=h.wait??"-",cc=Number(h.critical_count||0),cs=h.critical_summary||"";
const cls=cc>0?"er":"ok";
view.innerHTML=`<div class="tl4"><div class="tl4c"><span class="tl4k">오늘 완료</span><b class="tl4v">${esc(dt)}</b></div><div class="tl4c"><span class="tl4k">진행중</span><b class="tl4v">${esc(dg)}</b></div><div class="tl4c"><span class="tl4k">대기</span><b class="tl4v">${esc(wt)}</b></div><div class="tl4c ${cls}"><span class="tl4k">치명경보</span><b class="tl4v">${cc}</b></div></div><div class="tl4p ${cls}">${cc>0?"🚨 "+esc(cs||("치명경보 "+cc+"건")):"🟢 정상 · 치명경보 0건"}</div><div class="sub">CPU ${cpu}% · load ${esc(h.load_1m??"-")}</div>`;
}else if(v==="shift"){
hdr.textContent="오늘 교번";
const cls=sh.is_off?"ok":"ac";
view.innerHTML=`<div class="kicker">${esc(sh.date||"오늘")}</div><div class="mid ${cls}">${esc(sh.label||"미확인")}</div><div class="pill ${cls}">${esc(sh.countdown||"--:--")}</div><div class="sub">${esc(sh.next_hint||"휴식 11h 준수")}</div>`;
}else if(v==="invest"){
hdr.textContent="투자 · RO";
const items=inv.items&&inv.items.length?inv.items:[{sym:"TQQQ",price:"-",chg:"-",sig:"HOLD",note:"대기"}];
const it=items[ii%items.length];
view.innerHTML=`<div class="kicker">READ_ONLY · ${ii%items.length+1}/${items.length}</div><div class="big" style="font-size:38px">${esc(it.sym)}</div><div class="pill ${sigCls(it.sig)}">${esc(it.sig||"HOLD")}</div><div class="sub">${esc(it.price||"-")} (${esc(it.chg||"-")})<br>${esc(it.note||"")}</div>`;
}else if(v==="study"){
hdr.textContent="30초 암기";
const cards=std.cards&&std.cards.length?std.cards:[{cat:"기계일반",q:"카드 없음",a:"-"}];
const c=cards[si%cards.length];
view.innerHTML=`<div class="kicker">${esc(c.cat||"기계일반")} · ${si%cards.length+1}/${cards.length}</div><div class="card"><div class="mid" style="font-size:19px">${esc(flip?c.a:c.q)}</div></div><div class="sub">${flip?"정답 · 탭=질문":"질문 · 탭=정답"}</div>`;
}else if(v==="music"){
hdr.textContent="음악 · RO";
view.innerHTML=`<div class="kicker">${esc(mus.state||"IDLE")}</div><div class="mid" style="font-size:21px">${esc(mus.title||"재생 정보 없음")}</div><div class="sub">${esc(mus.artist||"베젤 회전: 화면 전환")}</div>`;
}
}
function step(dir){
wake();
const v=VIEWS[vi];
if(v==="invest"&&dir!==0&&st?.invest?.items?.length>1){ii=(ii+dir+st.invest.items.length)%st.invest.items.length;render();return}
if(v==="study"&&dir!==0&&st?.study?.cards?.length>1){si=(si+dir+st.study.cards.length)%st.study.cards.length;flip=false;render();return}
vi=(vi+dir+VIEWS.length)%VIEWS.length;flip=false;render();
}
function goView(dir){wake();vi=(vi+dir+VIEWS.length)%VIEWS.length;flip=false;render()}
async function poll(){
if(document.visibilityState!=="visible")return;
try{
const hdrs=etag?{"If-None-Match":etag}:{};
const r=await fetch("/watch/api/state",{cache:"no-store",headers:hdrs});
if(r.status===304){render();return}
if(!r.ok)return;
etag=r.headers.get("ETag")||"";
st=await r.json();
render();
}catch(_){if(!st)render()}
}
app.addEventListener("wheel",e=>{
e.preventDefault();
wAcc+=e.deltaY;
if(Math.abs(wAcc)>=36){step(wAcc>0?1:-1);wAcc=0}
},{passive:false});
app.addEventListener("touchstart",e=>{wake();tx=e.touches[0].clientX},{passive:true});
app.addEventListener("touchend",e=>{
if(tx===null)return;
const dx=e.changedTouches[0].clientX-tx;tx=null;
if(Math.abs(dx)>=40)goView(dx<0?1:-1);
},{passive:true});
view.addEventListener("click",()=>{
wake();
if(VIEWS[vi]==="study"){flip=!flip;render();return}
if(VIEWS[vi]==="invest"){step(1);return}
goView(1);
});
document.addEventListener("keydown",e=>{
if(e.key==="ArrowRight"||e.key==="ArrowDown")step(1);
else if(e.key==="ArrowLeft"||e.key==="ArrowUp")step(-1);
else if(e.key===" "||e.key==="Enter"){e.preventDefault();view.click()}
});
document.addEventListener("visibilitychange",()=>{if(document.visibilityState==="visible"){wake();poll()}});
wake();render();poll();
setInterval(()=>{if(document.visibilityState==="visible"&&VIEWS[vi]==="clock")render()},30000);
setInterval(poll,60000);
})();
</script>
</body>
</html>"""


def is_watch_enabled() -> bool:
    """Instant rollback gate: WATCH_SUITE_V1=0 disables all /watch routes."""
    return os.environ.get(WATCH_FLAG_ENV, "1") != "0"


def sanitize_value(value: Any) -> Any:
    """Mask potential tokens, secrets, phone numbers, or emails."""
    if isinstance(value, str):
        if SECRET_VAL_PATTERN.search(value):
            return "[REDACTED]"
        return value
    if isinstance(value, list):
        return [sanitize_value(v) for v in value]
    if isinstance(value, dict):
        out: Dict[str, Any] = {}
        for k, v in value.items():
            if SECRET_KEY_PATTERN.search(str(k)):
                continue
            out[k] = sanitize_value(v)
        return out
    return value


def check_study_isolation(cards: List[Dict[str, str]]) -> List[Dict[str, str]]:
    """Drop any card containing forbidden subjects for Busan Metro train-operator app."""
    safe: List[Dict[str, str]] = []
    for c in cards:
        blob = " ".join(str(c.get(k, "")) for k in ("cat", "q", "a"))
        if any(term in blob for term in FORBIDDEN_STUDY_TERMS):
            continue
        safe.append(
            {
                "id": str(c.get("id", ""))[:24],
                "cat": str(c.get("cat", "기계일반"))[:16],
                "q": str(c.get("q", ""))[:64],
                "a": str(c.get("a", ""))[:64],
            }
        )
    return safe


def _read_json_safe(path: Path) -> Dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def compat_read_health(base_dir: Path) -> Dict[str, Any]:
    """Compat shim reading state/system_health.json (flat or sections.queue)."""
    raw = _read_json_safe(base_dir / "state" / "system_health.json")
    q = (raw.get("sections") or {}).get("queue") if isinstance(raw.get("sections"), dict) else {}
    if not isinstance(q, dict):
        q = {}
    done = raw.get("done_count", raw.get("completed", q.get("done", 0)))
    workers = raw.get("active_workers", raw.get("workers", q.get("doing", 0)))
    goal = raw.get("goal_count", (int(done) + int(q.get("remaining", 0))) if q.get("remaining") is not None else 20)
    load_1m = raw.get("load_1m", raw.get("loadavg_1m"))
    if load_1m is None:
        try:
            load_val = os.getloadavg()[0]
            load_1m = f"{load_val:.2f}"
        except Exception:
            load_val = 0.0
            load_1m = "-"
    else:
        try:
            load_val = float(load_1m)
        except Exception:
            load_val = 0.0
    cpu = raw.get("cpu_pct", raw.get("cpu"))
    if cpu is None:
        cpus = os.cpu_count() or 4
        cpu = min(100, round(load_val / cpus * 100))
    status = str(raw.get("status", "OK")).upper()[:12]
    try:
        cpu_num = max(0, min(100, int(round(float(cpu)))))
    except Exception:
        cpu_num = 0
    return {
        "status": status,
        "done_count": int(done) if isinstance(done, (int, float)) else 0,
        "goal_count": max(1, int(goal)) if isinstance(goal, (int, float)) else 20,
        "workers": int(workers) if isinstance(workers, (int, float)) else 0,
        "cpu_pct": cpu_num,
        "load_1m": str(load_1m)[:8],
    }


def compat_read_shift(base_dir: Path, now_kst: Optional[datetime] = None) -> Dict[str, Any]:
    """Compat shim reading today shift info (Busan Metro Line 2 120-day cycle)."""
    now_kst = now_kst or datetime.now(KST)
    today_str = now_kst.strftime("%Y-%m-%d")
    raw = _read_json_safe(base_dir / "state" / "shift_today.json")
    if not raw:
        raw = _read_json_safe(base_dir / "state" / "shift.json")
    if not raw:
        sm = _read_json_safe(base_dir / "services" / "runtime" / "dashboard" / "data" / "shift_morning.json")
        gw = ((sm.get("offices") or {}).get("gwangan") or {}) if isinstance(sm.get("offices"), dict) else {}
        td = gw.get("today") if isinstance(gw.get("today"), dict) else {}
        nw = gw.get("next_work") if isinstance(gw.get("next_work"), dict) else {}
        if td:
            raw = {
                "date": td.get("date", today_str),
                "code": td.get("badge") or td.get("label") or "",
                "is_off": td.get("type") == "off",
                "next_hint": f"다음 {str(nw.get('date', ''))[5:10]} {nw.get('label', '')}".strip() if nw else "11시간 휴식 준수",
            }
    code = str(raw.get("code", raw.get("shift", raw.get("today", "")))).strip()
    label = SHIFT_LABELS.get(code, code[:8] if code else "미확인")
    is_off = bool(raw.get("is_off")) or code in ("비", "비번", "휴", "휴일", "연") or code.startswith(("휴", "비"))
    countdown = str(raw.get("countdown", ""))[:16]
    target_iso = raw.get("next_change_iso")
    if not countdown and isinstance(target_iso, str):
        try:
            tgt = datetime.fromisoformat(target_iso.replace("Z", "+00:00"))
            diff = int((tgt - now_kst).total_seconds())
            if diff > 0:
                hh, rem = divmod(diff, 3600)
                mm = rem // 60
                countdown = f"D-{hh:02d}:{mm:02d}"
            else:
                countdown = "교대 시각"
        except Exception:
            countdown = "--:--"
    if not countdown:
        countdown = "휴식 중" if is_off else "--:--"
    next_hint = "출근 없음 · 휴식 우선" if is_off else str(raw.get("next_hint", "11시간 휴식 준수"))[:24]
    return {
        "date": str(raw.get("date", today_str))[5:10],
        "label": label,
        "is_off": is_off,
        "countdown": countdown,
        "next_hint": next_hint,
    }


def compat_read_invest(base_dir: Path) -> Dict[str, Any]:
    """Compat shim for READ_ONLY watch badges. order_enabled is always False."""
    raw = _read_json_safe(base_dir / "state" / "invest_signals.json")
    rows = raw.get("items", raw.get("signals", []))
    if not rows:
        eb = _read_json_safe(base_dir / "state" / "invest_entry_board.json")
        rows = eb.get("symbols", [])
    items: List[Dict[str, str]] = []
    if isinstance(rows, list):
        for r in rows[:6]:
            if not isinstance(r, dict):
                continue
            sym = str(r.get("sym", r.get("symbol", "")))[:10].upper()
            if not sym:
                continue
            sig = str(r.get("sig", r.get("signal", ""))).strip()[:8].upper()
            if not sig:
                sigs = r.get("signals") or []
                trend = str(r.get("weekly_trend", "")).upper()
                if isinstance(sigs, list) and sigs:
                    sig = "WARN" if any("과열" in str(x) for x in sigs) else "BULL"
                elif trend == "UP":
                    sig = "BULL"
                elif trend == "DOWN":
                    sig = "HOLD"
                else:
                    sig = "HOLD"
            if sig not in ("BUY", "SELL", "HOLD", "BULL", "BEAR", "WARN"):
                sig = "HOLD"
            rsi = r.get("rsi")
            chg = r.get("chg", r.get("change_pct"))
            if chg is None and rsi is not None:
                chg = f"RSI {rsi}"
            note = r.get("note")
            if not note:
                sigs = r.get("signals") or []
                note = sigs[0] if isinstance(sigs, list) and sigs else (r.get("name") or "READ_ONLY")
            items.append(
                {
                    "sym": sym,
                    "price": str(r.get("price", "-"))[:12],
                    "chg": str(chg if chg is not None else "-")[:10],
                    "sig": sig,
                    "note": str(note)[:20],
                }
            )
    if not items:
        items = list(DEFAULT_INVEST_ITEMS)
    return {
        "mode": "READ_ONLY",
        "order_enabled": False,
        "items": items,
    }


def _strip_md_line(text: str) -> str:
    clean = re.sub(r"[#*`>\[\]]+", "", str(text or ""))
    clean = re.sub(r"\s+", " ", clean).strip()
    return clean


def compat_read_study(base_dir: Path) -> Dict[str, Any]:
    """Compat shim loading 30s flash cards with strict subject isolation."""
    raw = _read_json_safe(base_dir / "state" / "study_watch_cards.json")
    cards_raw = raw.get("cards", []) if isinstance(raw, dict) else []
    parsed: List[Dict[str, str]] = []
    if isinstance(cards_raw, list):
        for c in cards_raw:
            if isinstance(c, dict) and c.get("q") and c.get("a"):
                parsed.append(c)
    if not parsed:
        jinri = _read_json_safe(base_dir / "services" / "runtime" / "dashboard" / "data" / "study_jinri_concepts.json")
        concepts = jinri.get("concepts", []) if isinstance(jinri, dict) else []
        for idx, c in enumerate(concepts[:16]):
            if not isinstance(c, dict):
                continue
            q = _strip_md_line(c.get("title", ""))
            lines = [_strip_md_line(ln) for ln in str(c.get("body_md", "")).splitlines() if _strip_md_line(ln)]
            a = lines[1] if len(lines) > 1 else (lines[0] if lines else "")
            if q and a:
                parsed.append(
                    {
                        "id": str(c.get("concept_id", f"jr_{idx}"))[:24],
                        "cat": str(c.get("category", "기계일반"))[:16],
                        "q": q[:64],
                        "a": a[:64],
                    }
                )
    safe_cards = check_study_isolation(parsed if parsed else DEFAULT_STUDY_CARDS)
    return {"cards": safe_cards[:20]}


def compat_read_music(base_dir: Path) -> Dict[str, Any]:
    """Optional compat shim for read-only playback status badge."""
    raw = _read_json_safe(base_dir / "state" / "music_now.json")
    return {
        "state": str(raw.get("state", "IDLE"))[:10].upper(),
        "title": str(raw.get("title", "재생 정보 없음"))[:24],
        "artist": str(raw.get("artist", "베젤 회전: 화면 전환"))[:24],
    }


def build_watch_state(base_dir: Path, now_kst: Optional[datetime] = None) -> Tuple[Dict[str, Any], str]:
    """Build sanitized JSON payload + ETag for /watch/api/state."""
    now_kst = now_kst or datetime.now(KST)
    payload: Dict[str, Any] = {
        "v": "39.1",
        "ts": now_kst.strftime("%m/%d %H:%M"),
        "mode": "READ_ONLY",
        "order_enabled": False,
        "health": compat_read_health(base_dir),
        "shift": compat_read_shift(base_dir, now_kst),
        "invest": compat_read_invest(base_dir),
        "study": compat_read_study(base_dir),
        "music": compat_read_music(base_dir),
    }
    clean = sanitize_value(payload)
    clean["mode"] = "READ_ONLY"
    clean["order_enabled"] = False
    clean["invest"]["order_enabled"] = False
    body = json.dumps(clean, ensure_ascii=False, separators=(",", ":"))
    etag = '"' + hashlib.sha256(body.encode("utf-8")).hexdigest()[:16] + '"'
    return clean, etag


def render_watch_html(init_view: str = "clock") -> bytes:
    """Render single ultra-light HTML shell (<= 10KB UTF-8)."""
    view_key = init_view if init_view in ALLOWED_ROUTES.values() else "clock"
    html = WATCH_HTML_TEMPLATE.replace("__INIT_VIEW__", view_key)
    raw = html.encode("utf-8")
    if len(raw) > MAX_HTML_BYTES:
        raise ValueError(f"Watch HTML exceeds {MAX_HTML_BYTES}B limit: {len(raw)}B")
    return raw


def handle_watch_request(
    path: str,
    base_dir: Path,
    if_none_match: str = "",
) -> Tuple[int, Dict[str, str], bytes]:
    """
    Pure stdlib HTTP handler shim for server.py absorption.
    Returns (status_code, headers, body_bytes).
    Zero POST /exec, zero mutations, delete=0.
    """
    if not is_watch_enabled():
        return (
            503,
            {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store"},
            b'{"ok":false,"reason":"WATCH_SUITE_V1=0"}',
        )
    if path == "/watch/manifest.json":
        return (
            200,
            {"Content-Type": "application/manifest+json; charset=utf-8", "Cache-Control": "public, max-age=3600"},
            WATCH_MANIFEST_JSON.encode("utf-8"),
        )
    if path == "/watch/api/state":
        clean, etag = build_watch_state(base_dir)
        if if_none_match and if_none_match.strip() == etag:
            return (304, {"ETag": etag, "Cache-Control": "no-store"}, b"")
        body = json.dumps(clean, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        return (
            200,
            {
                "Content-Type": "application/json; charset=utf-8",
                "Cache-Control": "no-store",
                "ETag": etag,
                "X-Watch-Mode": "READ_ONLY",
            },
            body,
        )
    if path in ALLOWED_ROUTES:
        html_bytes = render_watch_html(ALLOWED_ROUTES[path])
        return (
            200,
            {
                "Content-Type": "text/html; charset=utf-8",
                "Cache-Control": "no-cache",
                "X-Content-Type-Options": "nosniff",
            },
            html_bytes,
        )
    return (404, {"Content-Type": "text/plain; charset=utf-8"}, b"Not Found")


class WatchRoutes:
    """DashboardHandler Mixin for /watch* routes."""

    def route_watch_get_get(self, path, query=None):
        clean_path = path.rstrip("/") if path != "/" and path.endswith("/") and path != "/watch/" else path
        if clean_path == "/watch/":
            clean_path = "/watch"
        if not (clean_path == "/watch" or clean_path.startswith("/watch/")):
            return False
        base_dir = Path(__file__).resolve().parents[4]
        inm = self.headers.get("If-None-Match", "")
        if clean_path == "/watch/api/state" and hasattr(self, "_ops6_numbers"):
            clean, _ = build_watch_state(base_dir)
            try:
                o6 = self._ops6_numbers()
                h = clean.setdefault("health", {})
                h["done_today"] = o6.get("done_today")
                h["doing"] = o6.get("doing")
                h["wait"] = o6.get("wait")
                h["critical_count"] = o6.get("critical_count", 0)
                h["critical_summary"] = o6.get("critical_summary", "")
            except Exception:
                pass
            body_b = json.dumps(clean, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
            etag = '"' + hashlib.sha256(body_b).hexdigest()[:16] + '"'
            if inm and inm.strip() == etag:
                status, headers, body = 304, {"ETag": etag, "Cache-Control": "no-store"}, b""
            else:
                status, headers, body = (
                    200,
                    {"Content-Type": "application/json; charset=utf-8", "Cache-Control": "no-store", "ETag": etag, "X-Watch-Mode": "READ_ONLY"},
                    body_b,
                )
        else:
            status, headers, body = handle_watch_request(clean_path, base_dir, if_none_match=inm)
        self.send_response(status)
        for k, v in headers.items():
            self.send_header(k, v)
        self.end_headers()
        if body:
            self.wfile.write(body)
        return True


def _self_test() -> int:
    import tempfile

    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        state = base / "state"
        state.mkdir(parents=True)
        (state / "system_health.json").write_text(
            json.dumps({"status": "OK", "done_count": 14, "goal_count": 20, "workers": 3, "cpu_pct": 28.4, "load_1m": "0.72"}),
            encoding="utf-8",
        )
        (state / "shift_today.json").write_text(
            json.dumps({"date": "2026-12-23", "code": "비번", "next_hint": "출근 없음 · 휴식 우선"}),
            encoding="utf-8",
        )
        (state / "invest_signals.json").write_text(
            json.dumps(
                {
                    "api_key": "sk-secret123456789",
                    "items": [
                        {"sym": "TQQQ", "price": "82.10", "chg": "+1.8%", "sig": "BULL", "note": "추세 상단"},
                        {"sym": "SOXL", "price": "31.40", "chg": "-0.9%", "sig": "HOLD", "note": "관망"},
                        {"sym": "NVDA", "price": "138.2", "chg": "+2.1%", "sig": "BUY", "note": "돌파 관찰"},
                    ],
                }
            ),
            encoding="utf-8",
        )
        (state / "study_watch_cards.json").write_text(
            json.dumps(
                {
                    "cards": [
                        {"id": "ok1", "cat": "기계설계", "q": "응력집중계수 정의는?", "a": "최대응력 / 공칭응력"},
                        {"id": "ng1", "cat": "금지테스트", "q": "VVVF 전기기초 산안산기 플랜", "a": "차단되어야 함"},
                    ]
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

        for route in ALLOWED_ROUTES:
            code, hdrs, body = handle_watch_request(route, base)
            assert code == 200, f"route {route} returned {code}"
            assert len(body) <= MAX_HTML_BYTES, f"HTML too big: {len(body)}"
        html_size = len(render_watch_html("clock"))

        code, hdrs, raw = handle_watch_request("/watch/api/state", base)
        assert code == 200
        text = raw.decode("utf-8")
        assert "sk-secret" not in text
        assert "api_key" not in text
        assert "VVVF" not in text
        assert "전기기초" not in text
        assert "산안산기" not in text
        data = json.loads(text)
        assert data["mode"] == "READ_ONLY"
        assert data["order_enabled"] is False
        assert data["invest"]["order_enabled"] is False
        assert data["shift"]["is_off"] is True
        assert len(data["study"]["cards"]) == 1

        code304, _, body304 = handle_watch_request("/watch/api/state", base, if_none_match=hdrs["ETag"])
        assert code304 == 304 and body304 == b""

        os.environ[WATCH_FLAG_ENV] = "0"
        try:
            code_rb, _, body_rb = handle_watch_request("/watch", base)
            assert code_rb == 503 and b"WATCH_SUITE_V1=0" in body_rb
        finally:
            os.environ[WATCH_FLAG_ENV] = "1"

        with tempfile.TemporaryDirectory() as empty_td:
            c2, _, raw2 = handle_watch_request("/watch/api/state", Path(empty_td))
            assert c2 == 200
            d2 = json.loads(raw2.decode("utf-8"))
            assert d2["shift"]["label"] == "미확인"
            assert d2["order_enabled"] is False

        print(f"SELF_TEST_OK HTML_BYTES={html_size} API_BYTES={len(raw)} MAX_HTML={MAX_HTML_BYTES} ROUTES={len(ALLOWED_ROUTES)}")
    return 0


if __name__ == "__main__":
    import sys

    if "--self-test" in sys.argv:
        sys.exit(_self_test())
    print(f"watch_suite_39 ready (enabled={is_watch_enabled()}, html_bytes={len(render_watch_html())})")
