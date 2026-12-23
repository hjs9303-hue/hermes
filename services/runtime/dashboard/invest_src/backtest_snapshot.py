#!/usr/bin/env python3
"""unified_engine 실측 백테스트 → dashboard/data/invest_backtest.json 스냅샷.

서버를 다시 띄우지 않고 화면이 읽을 수 있게 정적 JSON 한 장으로 떨군다.
  python3 invest_src/backtest_snapshot.py            # 6종목 + TQQQ
  python3 invest_src/backtest_snapshot.py NVDA TSLA  # 일부만
"""
from __future__ import annotations
import datetime, json, pathlib, sys

HERMES = pathlib.Path("/home/fred9303/.hermes")
sys.path.insert(0, str(HERMES))
DASH = HERMES / "services" / "runtime" / "dashboard"
OUT = DASH / "data" / "invest_backtest.json"
DEFAULT = ["TQQQ", "NVDA", "TSLA", "GOOGL", "BTC-USD", "005380.KS", "005930.KS"]
KEEP = ("total_return_pct", "cagr_pct", "mdd_pct", "sharpe", "win_rate_pct",
        "profit_factor", "profit_factor_infinite", "total_trades", "closed_trades",
        "avg_win_pct", "avg_loss_pct", "exposure_pct", "final_value", "initial_cash")

def main(argv=None, runner=None, out_path=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["-h"], ["--help"]):
        print("사용법: backtest_snapshot.py [종목 ...]  (인자 없으면 기본 7종목)")
        return 0
    bad = [a for a in args if a.startswith("-")]
    if bad:
        print("모르는 옵션입니다: " + ", ".join(bad), file=sys.stderr)
        return 2
    if runner is None:
        from libs.backtest import unified_engine as ue
        runner = lambda sym, s, e: ue.run_all(sym, s, e, strategies=ue.STRATEGIES, initial_cash=20000.0, fee_bps=2.0)
    symbols = list(dict.fromkeys((a.strip().upper() for a in args if a.strip()))) or DEFAULT
    end = datetime.date.today()
    start = end.replace(year=end.year - 3)
    out = {"generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
           "start": start.isoformat(), "end": end.isoformat(),
           "initial_cash": 20000.0, "fee_bps": 2.0,
           "note": "unified_engine.py 실측(종가 기준, 수수료 2bp). 투자 권유가 아니에요.",
           "symbols": {}}
    for sym in symbols:
        try:
            rep = runner(sym, start.isoformat(), end.isoformat())
            rows = {}
            for name, r in rep["results"].items():
                rows[name] = {k: r["metrics"].get(k) for k in KEEP}
            out["symbols"][sym.upper()] = {"ok": True, "bars": rep.get("bars"),
                                           "start": rep.get("start"), "end": rep.get("end"),
                                           "results": rows}
        except Exception as exc:  # noqa: BLE001
            out["symbols"][sym.upper()] = {"ok": False, "error": str(exc)[:200]}
    ok = [s for s, v in out["symbols"].items() if v.get("ok")]
    fail = [s for s in out["symbols"] if s not in ok]
    if not ok:
        # 261220-1758A: 전부 실패면 옛 스냅샷을 덮지 않고 실패로 알린다
        print(json.dumps({"written": None, "ok": ok, "fail": fail}, ensure_ascii=False), file=sys.stderr)
        return 1
    dest = pathlib.Path(out_path) if out_path else OUT
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".tmp")
    tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(dest)
    print(json.dumps({"written": str(dest), "ok": ok, "fail": fail}, ensure_ascii=False))
    return 1 if fail else 0

if __name__ == "__main__":
    raise SystemExit(main())
