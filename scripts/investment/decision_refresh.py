#!/usr/bin/env python3
"""관심종목 판단 파일만 가볍게 새로 만든다.

차트 그림과 보고서를 만들지 않고, 기존 분석 계산으로 판단 파일만 다시 쓴다.
값을 임의로 만들지 않는다. 계산이 실패한 종목은 기존 파일을 그대로 두고 실패로 보고한다.
"""
import argparse
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

HERMES = Path("/home/fred9303/.hermes")
CHARTS = HERMES / "charts"
WATCHLIST = HERMES / "services/runtime/dashboard/data/watchlist_snapshot.json"
sys.path.insert(0, str(HERMES))


def tickers_from_watchlist():
    try:
        data = json.loads(WATCHLIST.read_text(encoding="utf-8"))
        return [s["symbol"] for s in data.get("symbols", []) if s.get("symbol")]
    except Exception:
        return []



LOG = CHARTS / "decision_log.jsonl"


def _direction(state):
    text = str(state or "")
    if "매수 가능" in text or "상승" in text:
        return "BUY"
    if "매도" in text or "하락 우세" in text:
        return "SELL"
    return "HOLD"


def record_decision(decision):
    """판단이 새로 만들어질 때 복기용 기록을 한 줄 남긴다. 같은 판단은 두 번 쌓지 않는다."""
    try:
        key = "|".join([
            str(decision.get("ticker") or ""),
            str(decision.get("data_as_of") or ""),
            str(decision.get("state") or ""),
        ])
        if LOG.exists():
            for line in LOG.read_text(encoding="utf-8").splitlines():
                try:
                    old = json.loads(line)
                except Exception:
                    continue
                old_key = "|".join([
                    str(old.get("ticker") or ""),
                    str(old.get("data_as_of") or ""),
                    str(old.get("state") or ""),
                ])
                if old_key == key:
                    return False
        prices = decision.get("key_prices") or {}
        why = " ".join(decision.get("blocks") or []) or str(decision.get("action") or "")
        record = {
            "date": str(decision.get("data_as_of") or "")[:10],
            "data_as_of": decision.get("data_as_of"),
            "ticker": decision.get("ticker"),
            "state": decision.get("state"),
            "direction": _direction(decision.get("state")),
            "why": why,
            "action": decision.get("action"),
            "price": prices.get("current"),
            "key_prices": prices,
            "generated_at": decision.get("generated_at"),
        }
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with LOG.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, ensure_ascii=False) + "\n")
        return True
    except Exception:
        return False


def refresh(ticker, outdir):
    import scripts.investment.engine.common as common
    import scripts.investment.engine.data_analysis as engine

    # 분석 계산만 따로 불러오면 공통 도구가 빠져 있어 이어 붙인다.
    for name in dir(common):
        if not hasattr(engine, name):
            setattr(engine, name, getattr(common, name))
    build_evidence_based_decision = engine.build_evidence_based_decision
    fetch_multi_tf_data = engine.fetch_multi_tf_data
    run_multi_tf_analysis = engine.run_multi_tf_analysis

    analysis = run_multi_tf_analysis(fetch_multi_tf_data(ticker), ticker)
    decision = build_evidence_based_decision(analysis, [])
    outdir.mkdir(parents=True, exist_ok=True)
    path = outdir / f"{ticker}_investment_decision.json"
    if path.exists():
        history = outdir / ".history"
        history.mkdir(exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        shutil.copy2(path, history / f"{ticker}_decision_{stamp}.json")
    # 자료 날짜가 오래됐으면 파일 안에 표시해 최신처럼 보이지 않게 한다.
    try:
        _asof = datetime.fromisoformat(str(decision.get("data_as_of") or "")).date()
        _age = (datetime.now().date() - _asof).days
    except Exception:
        _age = None
    decision["stale"] = bool(_age is not None and _age > 4)
    decision["stale_reason"] = ("자료 날짜가 %d일 전이에요" % _age) if decision["stale"] else ""
    record_decision(decision)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(decision, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)
    return {
        "ticker": ticker,
        "state": decision.get("state"),
        "data_as_of": decision.get("data_as_of"),
        "short_resistance": (decision.get("key_prices") or {}).get("short_resistance"),
        "blocks": decision.get("blocks"),
        "path": str(path),
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("tickers", nargs="*")
    parser.add_argument("--outdir", default=str(CHARTS))
    args = parser.parse_args()
    tickers = args.tickers or tickers_from_watchlist()
    results, failures = [], []
    for ticker in tickers:
        try:
            results.append(refresh(ticker, Path(args.outdir)))
        except Exception as exc:  # 한 종목 실패가 나머지를 막지 않는다
            failures.append({"ticker": ticker, "error": str(exc)[:200]})
    print(json.dumps({"ok": not failures, "results": results, "failures": failures},
                     ensure_ascii=False))
    return 1 if failures or not results else 0


if __name__ == "__main__":
    raise SystemExit(main())
