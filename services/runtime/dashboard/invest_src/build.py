#!/usr/bin/env python3
"""투자앱 빌드 — invest_src/modules/*.js 를 순서대로 붙여 dashboard/invest.html 을 만든다.

- 모듈 파일은 사람이 고치는 단위(기능별 1파일), 빌드 결과는 앱이 쓰는 단위.
- 합치기 전에 node --check 로 문법 검사한다. 실패하면 라이브에 쓰지 않는다.
- 쓰기 전에 기존 invest.html 을 화면 폴더 밖 ~/.hermes/backups/dashboard/YYYY-MM-DD/invest.html.bak_YYYYMMDDHHMMSS 로 백업한다. 화면 폴더 안에 백업 사본을 만들지 않는다.

쓰는 법:
  python3 invest_src/build.py            # 검사만 (기본 dry-run)
  python3 invest_src/build.py --write    # 백업하고 invest.html 갱신
"""
import hashlib, json, os, pathlib, re, sys, datetime, shutil, subprocess, tempfile

SRC = pathlib.Path(__file__).resolve().parent
DASH = SRC.parent
LIVE = DASH / "invest.html"
LAZY_OUT = DASH / "static" / "shared" / "invest-lazy.js"
TPL = SRC / "template.html"
MODS = SRC / "modules"
MARK = "/*@@INV_MODULES@@*/"

CORE_MODULES = [
    "00-core.js",
    "06-market.js",
    "08-home.js",
    "26-invest-polish.js",
    "29-ax34-home-fold.js",
]

ORDER = [
    "00-core.js", "01-calc.js", "02-vr.js", "03-pct.js",
    "04-sim.js", "05-record.js", "06-market.js", "07-settings.js",
    "08-home.js", "09-chart.js", "10-strategy.js", "11-news.js", "12-macro.js", "13-kr-drawdown.js", "14-vr-cycle-report.js",
    "15-round-table.js", "16-big-num.js", "17-cycles.js", "18-journal.js",
    "19-etf-rsi.js", "20-guide.js", "21-columns.js", "22-onboarding.js",
    "23-search-theme.js", "24-order-alert.js", "25-invest-templates.js", "26-invest-polish.js", "27-ax29-briefing.js", "27-sector-heatmap.js", "28-ax21-volatility-distribution.js", "29-ax34-home-fold.js", "30-ax13-gold-btc.js", "31-ax15-emerging-etf.js", "32-ax20-correlation-heatmap.js", "33-tg39-treasure.js",
    "34-chart-lwc.js",
    "35-ict-lab.js",
    "36-cockpit-home.js",  # 261221-INV-COCKPIT-UI 조종석 홈(기본 OFF)
    "37-cobong-channel.js",  # 261222-INVEST-001 코봉 채널 계산(순수함수, READ_ONLY)
    "38-vr-charts.js",  # 261222-INVEST-012 VR 4종 차트(READ_ONLY, VR_CHART_V1=0 롤백)
    "39-five-checklist.js",  # 261222-INVEST-015 5대장 실전 체크리스트 탭 및 1페이지 요약 뷰
    "39-uga-v6.js",  # 261222-INVEST-013 UGA FINAL v6 피보나치 피벗·STATE 엔진 (READ_ONLY, UGA_V6_V1=0 롤백)
]


# 261220-APP2: 주문·매매 영구 차단 정적 가드 (설계: 공유/제미나이_설계정본/2026-12-20_투자앱_브리핑_리스크설계.md)
# 조회·계산·알림 전용. 주문 실행 키워드/엔드포인트가 조각에 들어오면 조립을 실패시킨다.
# 주의: /api/investment/order-alert(알림 조회)는 허용, /order·/buy·/sell 등 실행 경로는 차단.
ORDER_GUARD_PATTERNS = [
    r"\bplace_order\b", r"\bsubmit_order\b", r"\bexecute_trade\b",
    r"\bcancel_order\b", r"\bmodify_order\b", r"\bplaceOrder\b", r"\bsubmitOrder\b",
    r"/(?:api/[^\"'\s]*/)?(?:order|orders|buy|sell|cancel|modify)(?:[/?\"\'\s]|$)",
    "즉시매수", "예약매매",
]
def order_guard_hits(text):
    hits = []
    for pat in ORDER_GUARD_PATTERNS:
        for m in re.finditer(pat, text, re.I):
            # order-alert(알림) 경로는 실행이 아니므로 제외
            if text[m.start():m.start()+30].lower().startswith("/api/investment/order-alert"):
                continue
            hits.append({"pattern": pat, "match": m.group(0)[:40]})
    return hits

def main():
    args = sys.argv[1:]
    if args in (["--help"], ["-h"]):
        print("사용법: python3 invest_src/build.py [--write]  # 기본은 검사만, --write 때만 라이브 갱신")
        return
    if args not in ([], ["--write"], ["--check"]):
        print(json.dumps({"written": False, "why": f"모르는 인자: {args}"}, ensure_ascii=False))
        sys.exit(2)
    missing = [m for m in ORDER if not (MODS / m).is_file()]
    if missing:
        sys.exit(f"모듈 파일 없음: {missing}")
    # AX35: 모듈 파일이 있는데 조립 순서에서 빠지면 라이브에 안 실리는 사고를 막는다.
    orphans = sorted(p.name for p in MODS.glob("*.js") if p.name not in ORDER)
    if orphans:
        sys.exit(f"조립 순서에 빠진 모듈: {orphans}")

    lazy_mode = os.environ.get("INVEST_LAZY_V1", "1").strip() != "0"
    parts = []
    core_parts = []
    lazy_parts = []
    for m in ORDER:
        chunk = f"/* ===== {m} ===== */\n" + (MODS / m).read_text(encoding="utf-8").rstrip()
        parts.append(chunk)
        if m in CORE_MODULES:
            core_parts.append(chunk)
        else:
            lazy_parts.append(chunk)
    body = "\n\n".join(parts)
    core_body = "\n\n".join(core_parts)
    lazy_body = "\n\n".join(lazy_parts)
    lazy_hash = hashlib.sha256(lazy_body.encode("utf-8")).hexdigest()[:8]

    # 0) 주문 차단 정적 가드 (템플릿 포함)
    tpl_text = TPL.read_text(encoding="utf-8")
    hits = order_guard_hits(body + "\n" + tpl_text)
    if hits:
        print(json.dumps({"written": False, "why": "주문 차단 가드 위반", "order_guard_hits": hits[:10]}, ensure_ascii=False))
        sys.exit(1)

    # 1) 문법 검사 (node --check)
    check = {"node_ok": False, "node_rc": None, "node_err": ""}
    if shutil.which("node"):
        with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
            f.write(body)
            tmp = f.name
        r = subprocess.run(["node", "--check", tmp], capture_output=True, text=True, timeout=60)
        check = {"node_ok": r.returncode == 0, "node_rc": r.returncode, "node_err": (r.stderr or "")[:800]}
        pathlib.Path(tmp).unlink(missing_ok=True)
        if not check["node_ok"]:
            print(json.dumps({"written": False, "why": "node --check 실패", **check}, ensure_ascii=False, indent=1))
            sys.exit(1)
    else:
        check["node_err"] = "node 없음 — 문법 검사 건너뜀"

    # 2) 템플릿에 삽입
    tpl = TPL.read_text(encoding="utf-8")
    if MARK not in tpl:
        sys.exit("템플릿에 삽입 지점 표시가 없음")
    if lazy_mode:
        inline_js = f'window.__INV_LAZY_URL__="/static/shared/invest-lazy.js?v={lazy_hash}";\n' + core_body
    else:
        inline_js = body
    html = tpl.replace(MARK, inline_js)
    # 261223: 상단 요약 카드(parts/invest_top_card.html)를 빌드가 지우지 않도록 매번 주입한다.
    _tp = DASH / "parts" / "invest_top_card.html"
    if _tp.is_file() and "PLAIN_4PILLAR_CARD_V1" not in html and "<body>" in html:
        html = html.replace("<body>", "<body>\n" + _tp.read_text(encoding="utf-8"), 1)

    # 3) 꼬리 검사: 모든 탭 렌더 함수가 있는지
    need = ["renderCalc", "renderVR", "renderPct", "renderSim", "renderRec", "renderNews", "renderSet", "renderHome", "renderChart", "renderStrategy", "renderGuide", "renderColumns"]
    lack = [n for n in need if f"function {n}(" not in body]
    if lack:
        print(json.dumps({"written": False, "why": f"렌더 함수 누락: {lack}"}, ensure_ascii=False))
        sys.exit(1)

    out = {"order_guard_hits": 0, "node": check, "modules": len(ORDER),
           "lazy_mode": lazy_mode, "bytes": len(html.encode()),
           "lazy_bytes": len(lazy_body.encode()) if lazy_mode else 0,
           "tabs_ok": True, "written": False}

    if args == ["--write"]:
        if LIVE.exists():
            now = datetime.datetime.now()
            stamp = now.strftime("%Y%m%d%H%M%S")
            bak_dir = pathlib.Path.home() / ".hermes" / "backups" / "dashboard" / now.date().isoformat()
            bak_dir.mkdir(parents=True, exist_ok=True)
            bak = bak_dir / f"invest.html.bak_{stamp}"
            shutil.copy2(LIVE, bak)
            out["backup"] = str(bak)
        if lazy_mode:
            LAZY_OUT.parent.mkdir(parents=True, exist_ok=True)
            LAZY_OUT.write_text(lazy_body, encoding="utf-8")
            out["lazy_out"] = str(LAZY_OUT)
        LIVE.write_text(html, encoding="utf-8")
        out["written"] = True
        out["live"] = str(LIVE)
    else:
        out["why"] = "검사만 (--write 없음)"

    print(json.dumps(out, ensure_ascii=False, indent=1))

if __name__ == "__main__":
    main()
