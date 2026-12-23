#!/usr/bin/env python3
"""inf40_calc.py — 무한매수 분할(기본 40) 진행률·평단가·LOC/지정가 주문가 계산기.

용도
    보유 ETF의 평단가·회차(T)·시드(분할 총액)를 넣으면,
    오늘 걸어야 할 매수 주문(금액·수량·단가)과 매도 목표가를 바로 계산한다.

규칙 출처 (임의 해석 금지 — 서버 안 정본만 사용)
    v4  : ~/.hermes/libs/backtest/unified_engine.py 의 run_lao_v4 (라오어 무한매수법 4.0)
          1회분 = 회차 시드 / 분할수
          전반전(T < 분할/2): 0.5회분 종가 매수 + 0.5회분 '별지점' 지정가(종가×(1-별%))
          후반전(T >= 분할/2): 1회분 종가 매수
          별% = max(별기준% - 별감소×T, 0)
          보유 중 종가 >= 평단×(1+목표%) 이면 전량 매도 후 다음날 새 회차
          T == 분할수: 추가 매수 없음(HOLD). 무한매도(리버스)는 모델링하지 않음.
    v22 : ~/.hermes/scripts/infinite_buy_v22_briefing.py 의 V22Engine (구 브리핑 규칙)
          별% = 10 - T/2
          전반전: 1회분 절반 평단 LOC + 1회분 절반 (평단×(1+별%)) LOC
          후반전: 1회분 전체 (평단×(1+별%)) LOC
          매도: 보유 1/4 평단×(1+별%) LOC + 3/4 평단×1.10 지정가
          쿼터손절: 39 < T <= 40

값은 전부 입력값과 위 산식으로만 만든다. 시세는 --symbol 로 prices.db의
실제 수집 종가를 쓰거나 --close 로 직접 넣는다. 추정·전망 수치는 넣지 않는다.

사용 예
    python3 ~/.hermes/scripts/investment/inf40_calc.py \
        --seed 4000 --avg 46.20 --shares 20 --t 3 --symbol TQQQ
    python3 ~/.hermes/scripts/investment/inf40_calc.py --selftest
    python3 ~/.hermes/scripts/investment/inf40_calc.py --verify-engine
"""
from __future__ import annotations

import argparse
import json
import math
import sqlite3
import sys
from datetime import date
from pathlib import Path

PRICES_DB = Path.home() / ".hermes" / "data" / "prices.db"

DEFAULT_DIVISIONS = 40
DEFAULT_TARGET_PCT = 15.0      # v4 목표% (run_lao_v4 기본값)
DEFAULT_STAR_BASE_PCT = 15.0   # v4 별기준% (run_lao_v4 기본값)
DEFAULT_STAR_DECAY = 0.75      # v4 별감소/회차 (run_lao_v4 기본값)


# --------------------------------------------------------------------------
# 시세 (실제 수집 데이터)
# --------------------------------------------------------------------------
def load_last_bar(symbol: str, db_path: Path = PRICES_DB) -> dict:
    """prices.db에서 종목의 마지막 일봉(실제 수집값)을 읽는다."""
    if not db_path.exists():
        raise FileNotFoundError(f"시세 DB 없음: {db_path}")
    with sqlite3.connect(str(db_path), timeout=15) as conn:
        row = conn.execute(
            "select symbol, date, open, high, low, close, volume, source, updated_at "
            "from ohlc where symbol = ? order by date desc limit 1",
            (symbol.upper(),),
        ).fetchone()
    if not row:
        raise LookupError(f"{symbol} 일봉이 prices.db에 없습니다")
    return {
        "symbol": row[0], "date": row[1], "open": row[2], "high": row[3],
        "low": row[4], "close": row[5], "volume": row[6],
        "source": row[7], "updated_at": row[8],
    }


# --------------------------------------------------------------------------
# 계산 본체
# --------------------------------------------------------------------------
def _r(x: float, n: int = 4) -> float:
    return round(float(x) + 0.0, n)


def calc(
    seed: float,
    t: float,
    avg_price: float,
    shares: float = 0.0,
    close: float | None = None,
    low: float | None = None,
    divisions: int = DEFAULT_DIVISIONS,
    rule: str = "v4",
    target_pct: float = DEFAULT_TARGET_PCT,
    star_base_pct: float = DEFAULT_STAR_BASE_PCT,
    star_decay: float = DEFAULT_STAR_DECAY,
    fee_bps: float = 0.0,
) -> dict:
    """오늘의 분할 매수/매도 주문을 계산한다. (반환값은 전부 표시용 숫자)"""
    if seed <= 0:
        raise ValueError("시드(분할 총액)는 0보다 커야 합니다")
    if divisions < 1:
        raise ValueError("분할 수는 1 이상이어야 합니다")
    if t < 0:
        raise ValueError("회차(T)는 0 이상이어야 합니다")
    if rule not in ("v4", "v22"):
        raise ValueError("rule은 v4 또는 v22")

    per_div = seed / divisions
    half_t = divisions / 2.0
    phase = "전반전" if t < half_t else "후반전"
    progress_pct = min(t / divisions * 100.0, 100.0)
    remaining_rounds = max(divisions - int(math.floor(t + 1e-9)), 0)

    if rule == "v4":
        star_pct = max(star_base_pct - star_decay * t, 0.0)
    else:
        star_pct = 10.0 - (t / 2.0)

    fee_rate = fee_bps / 10000.0
    orders: list[dict] = []

    def _add(kind, side, order_type, amount, price, note=""):
        qty = (amount / price) if price and price > 0 else 0.0
        orders.append({
            "kind": kind,
            "side": side,
            "type": order_type,
            "amount": _r(amount, 2),
            "price": _r(price, 4),
            "qty": _r(qty, 4),
            "fee": _r(amount * fee_rate, 4),
            "note": note,
        })

    buy_allowed = t < divisions
    if buy_allowed and close and close > 0:
        if rule == "v4":
            if phase == "전반전":
                _add("1", "BUY", "시장가(종가)", per_div * 0.5, close, "1회분의 절반")
                limit_px = close * (1.0 - star_pct / 100.0)
                note = f"1회분의 절반 · 지정가 = 종가×(1-별{star_pct:.2f}%)"
                if star_pct <= 0:
                    note += " · 별%가 0이라 지정가 주문 없음(엔진 규칙)"
                elif low is not None:
                    note += " · 당일 저가 {} {}".format(
                        _r(low, 2), "이하 → 체결" if low <= limit_px else "초과 → 미체결")
                _add("2", "BUY", "지정가", per_div * 0.5, limit_px, note)
            else:
                _add("1", "BUY", "시장가(종가)", per_div, close, "후반전 1회분 전액")
        else:  # v22 — 평단 기준 LOC
            if avg_price <= 0:
                raise ValueError("v22 규칙은 평단가가 필요합니다")
            star_px = avg_price * (1.0 + star_pct / 100.0)
            if phase == "전반전":
                _add("1", "BUY", "LOC(평단)", per_div * 0.5, avg_price, "1회분의 절반")
                _add("2", "BUY", f"LOC(평단{star_pct:+.2f}%)", per_div * 0.5, star_px,
                     "1회분의 절반")
            else:
                _add("1", "BUY", f"LOC(평단{star_pct:+.2f}%)", per_div, star_px,
                     "후반전 1회분 전액")

    # 매도 규칙
    if avg_price > 0 and shares > 0:
        if rule == "v4":
            target_px = avg_price * (1.0 + target_pct / 100.0)
            hit = bool(close and close >= target_px)
            orders.append({
                "kind": "S1", "side": "SELL", "type": "전량(목표가)",
                "amount": _r(shares * target_px, 2), "price": _r(target_px, 4),
                "qty": _r(shares, 4), "fee": _r(shares * target_px * fee_rate, 4),
                "note": f"평단×(1+목표{target_pct:g}%) · "
                        + ("종가 도달 → 전량 매도" if hit else
                           f"종가 {_r(close, 2)} 미달 → 매도 없음" if close else "종가 확인 필요"),
            })
        else:
            star_px = avg_price * (1.0 + star_pct / 100.0)
            _add("S1", "SELL", f"LOC(평단{star_pct:+.2f}%)", 0, star_px,
                 "보유 1/4")
            orders[-1]["qty"] = _r(shares * 0.25, 4)
            orders[-1]["amount"] = _r(shares * 0.25 * star_px, 2)
            _add("S2", "SELL", "지정가(+10%)", 0, avg_price * 1.10, "보유 3/4")
            orders[-1]["qty"] = _r(shares * 0.75, 4)
            orders[-1]["amount"] = _r(shares * 0.75 * avg_price * 1.10, 2)

    warnings: list[str] = []
    if not buy_allowed:
        warnings.append(f"T={t:g} — 분할 {divisions}회를 다 채웠습니다. 추가 매수 없음(HOLD).")
    if rule == "v4" and star_pct <= 0:
        if phase == "후반전":
            warnings.append("별%가 0 — 후반전이라 1회분 전액 종가(시장가) 매수만 나갑니다.")
        else:
            warnings.append("별%가 0 이하 — 지정가(별지점) 매수 없이 절반 시장가만 나갑니다.")
    if rule == "v4" and 39 < t <= 40:
        warnings.append("쿼터손절(39<T≤40)은 V2.2 규칙입니다. 이 계산기(v4)에는 손절 주문이 없습니다.")
    if rule == "v22" and 39 < t <= 40:
        warnings.append("쿼터손절 구간(39<T≤40) — 원금 1/4 기계 손절 규칙 확인.")
    if avg_price > 0 and close and close < avg_price:
        warnings.append(f"종가가 평단보다 {abs(close / avg_price - 1) * 100:.2f}% 낮습니다(평가손실 구간).")
    if remaining_rounds <= 3 and buy_allowed:
        warnings.append(f"남은 분할 {remaining_rounds}회 — 다음 단계(리버스/새 회차) 규칙을 미리 확인하세요.")

    est_value = _r(shares * close, 2) if (close and shares) else None
    est_pnl_pct = (_r((close / avg_price - 1.0) * 100.0, 2)
                   if (close and avg_price > 0 and shares > 0) else None)

    return {
        "rule": rule,
        "as_of": None,
        "seed": _r(seed, 2),
        "divisions": divisions,
        "per_division": _r(per_div, 2),
        "t": _r(t, 3),
        "progress_pct": _r(progress_pct, 2),
        "remaining_rounds": remaining_rounds,
        "phase": phase,
        "star_pct": _r(star_pct, 2),
        "avg_price": _r(avg_price, 4) if avg_price else None,
        "shares": _r(shares, 4) if shares else None,
        "close": _r(close, 4) if close else None,
        "low": _r(low, 4) if low is not None else None,
        "target_pct": target_pct if rule == "v4" else None,
        "est_value": est_value,
        "est_pnl_pct": est_pnl_pct,
        "orders": orders,
        "warnings": warnings,
    }


# --------------------------------------------------------------------------
# 출력
# --------------------------------------------------------------------------
def render(res: dict, source: str | None = None) -> str:
    lines: list[str] = []
    rule_name = "무한매수 4.0(정본 엔진)" if res["rule"] == "v4" else "무한매수 V2.2(구 브리핑)"
    lines.append(f"[무한매수 분할 계산기] 규칙 {rule_name}")
    if source:
        lines.append(f"시세: {source}")
    lines.append("")
    lines.append(f"시드 {res['seed']:,.2f} ÷ {res['divisions']}분할 = 1회분 {res['per_division']:,.2f}")
    lines.append(f"진행: T {res['t']:g} / {res['divisions']}  ({res['progress_pct']:.1f}%, {res['phase']}) "
                 f"· 남은 {res['remaining_rounds']}회 · 별% {res['star_pct']:+.2f}%")
    if res["avg_price"]:
        lines.append(f"평단 {res['avg_price']:,.4f} · 보유 {res['shares'] or 0:g}주"
                     + (f" · 종가 {res['close']:,.2f}" if res["close"] else ""))
    if res["est_value"] is not None:
        lines.append(f"평가금액 {res['est_value']:,.2f} (평단 대비 {res['est_pnl_pct']:+.2f}%)")
    lines.append("")
    if not res["orders"]:
        lines.append("오늘 주문: 없음")
    else:
        lines.append("오늘 걸 주문")
        for o in res["orders"]:
            side = "매수" if o["side"] == "BUY" else "매도"
            lines.append(f"  {o['kind']}. {side} {o['type']:<22} "
                         f"단가 {o['price']:>10,.4f} × {o['qty']:>10,.4f}주 "
                         f"= {o['amount']:>12,.2f}")
            if o["note"]:
                lines.append(f"     └ {o['note']}")
    if res["warnings"]:
        lines.append("")
        lines.append("확인")
        for w in res["warnings"]:
            lines.append(f"  · {w}")
    return "\n".join(lines)


# --------------------------------------------------------------------------
# 자체 검사 / 정본 엔진 대조
# --------------------------------------------------------------------------
def selftest() -> int:
    fails: list[str] = []

    def check(name, cond):
        print(("  OK   " if cond else "  FAIL ") + name)
        if not cond:
            fails.append(name)

    # 별% : T=0 → 15, T=10 → 7.5, T=20 → 0 (v4 정본 파라미터)
    r0 = calc(4000, 0, 46.2, 20, close=44.38, low=44.13)
    r10 = calc(4000, 10, 46.2, 20, close=44.38)
    r20 = calc(4000, 20, 46.2, 20, close=44.38)
    check("v4 별% T=0 → 15.00", r0["star_pct"] == 15.0)
    check("v4 별% T=10 → 7.50", r10["star_pct"] == 7.5)
    check("v4 별% T=20 → 0.00", r20["star_pct"] == 0.0)
    check("1회분 = 시드/분할 (4000/40=100)", r0["per_division"] == 100.0)

    # 전반전: 절반 시장가 + 절반 지정가, 합계 = 1회분
    buys = [o for o in r0["orders"] if o["side"] == "BUY"]
    check("전반전 매수 주문 2건", len(buys) == 2)
    check("전반전 매수 합계 = 1회분", abs(sum(o["amount"] for o in buys) - 100.0) < 1e-6)
    check("지정가 = 종가×(1-15%)", abs(buys[1]["price"] - round(44.38 * 0.85, 4)) < 1e-6)
    check("수량×단가 = 금액", all(abs(o["qty"] * o["price"] - o["amount"]) < 0.02 for o in buys))
    check("저가 44.13 > 지정가 → 미체결 표기", "미체결" in buys[1]["note"])

    # T=20 (후반전): 1회분 전액 1건, 별% 0 경고
    buys20 = [o for o in r20["orders"] if o["side"] == "BUY"]
    check("후반전 매수 1건", len(buys20) == 1)
    check("후반전 금액 = 1회분", abs(buys20[0]["amount"] - 100.0) < 1e-6)
    check("별% 0 경고 표시", any("별%가 0" in w for w in r20["warnings"]))

    # T=40: 매수 없음
    r40 = calc(4000, 40, 46.2, 20, close=44.38)
    check("T=분할수 → 매수 주문 없음", not [o for o in r40["orders"] if o["side"] == "BUY"])
    check("T=분할수 HOLD 경고", any("HOLD" in w for w in r40["warnings"]))

    # 매도 목표가 = 평단×(1+15%)
    sells = [o for o in r0["orders"] if o["side"] == "SELL"]
    check("매도 목표가 = 평단×1.15", abs(sells[0]["price"] - round(46.2 * 1.15, 4)) < 1e-6)
    check("목표가 미달이면 매도 없음 표기", "매도 없음" in sells[0]["note"])

    # v22 규칙: 별% = 10 - T/2, 매도 1/4 + 3/4
    v = calc(4000, 4, 46.2, 20, close=44.38, rule="v22")
    check("v22 별% T=4 → 8.00", v["star_pct"] == 8.0)
    vbuy = [o for o in v["orders"] if o["side"] == "BUY"]
    check("v22 LOC 단가 = 평단 / 평단×1.08",
          abs(vbuy[0]["price"] - 46.2) < 1e-6 and abs(vbuy[1]["price"] - round(46.2 * 1.08, 4)) < 1e-6)
    vsell = [o for o in v["orders"] if o["side"] == "SELL"]
    check("v22 매도 1/4 + 3/4 = 보유", abs(vsell[0]["qty"] + vsell[1]["qty"] - 20) < 1e-6)
    check("v22 쿼터손절 경고(39<T≤40)",
          any("쿼터손절" in w for w in calc(4000, 39.5, 46.2, 20, close=44.38, rule="v22")["warnings"]))

    # 경계: T=19.999 전반전, T=20 후반전
    check("T=19.9 전반전", calc(4000, 19.9, 46.2, 20, close=44.38)["phase"] == "전반전")
    check("T=20 후반전", calc(4000, 20, 46.2, 20, close=44.38)["phase"] == "후반전")

    # 잘못된 입력
    for bad in (("seed", dict(seed=0, t=0, avg_price=1)),):
        try:
            calc(**bad[1])
            check("시드 0 거부", False)
        except ValueError:
            check("시드 0 거부", True)

    print("")
    print(f"자체 검사 {len(fails)}건 실패" if fails else "자체 검사 전부 통과")
    return 0 if not fails else 1


def verify_engine() -> int:
    """정본 엔진(run_lao_v4)의 첫날 주문과 이 계산기의 주문을 같은 조건으로 대조.

    엔진은 '주문을 내는' 것이 아니라 '체결된 것만' 기록한다. 그래서 두 경우를 본다.
      (1) 당일 저가가 지정가 위 → 엔진은 시장가 절반만 체결, 계산기는 지정가 '미체결' 표기
      (2) 당일 저가가 지정가 아래 → 엔진은 시장가+지정가 2건 체결, 계산기 수량과 금액이 같아야 함
    """
    sys.path.insert(0, str(Path.home() / ".hermes"))
    from libs.backtest.unified_engine import run_lao_v4  # noqa: E402

    seed, divisions = 4000.0, 40
    ok = True

    def run_case(label: str, low: float) -> None:
        nonlocal ok
        bars = [{"date": date.today().isoformat(), "open": 44.38, "high": 44.38,
                 "low": low, "close": 44.38, "volume": 0}]
        out = run_lao_v4(bars, initial_cash=seed, divisions=divisions, fee_bps=0.0)
        eng = [t for t in out["trades"] if str(t.get("action", "")).startswith("BUY")]
        mine = [o for o in calc(seed, 0, 0, 0, close=44.38, low=low,
                                divisions=divisions)["orders"] if o["side"] == "BUY"]
        # 계산기 주문 중 실제로 체결됐어야 하는 건수
        expected = 1 + (1 if (len(mine) > 1 and low <= mine[1]["price"]) else 0)
        print(f"[{label}] 종가 44.38 · 저가 {low:.2f} → 엔진 체결 {len(eng)}건 / 기대 {expected}건")
        if len(eng) != expected:
            print("  건수 불일치")
            ok = False
        for e, m in zip(eng, mine):
            same = (abs(float(e["amount"]) - m["amount"]) < 0.01
                    and abs(float(e["price"]) - m["price"]) < 0.01)
            ok = ok and same
            print(f"  {e['action']:<16} 엔진 {e['amount']:>8.2f}@{e['price']:<8.4f} | "
                  f"계산기 {m['amount']:>8.2f}@{m['price']:<8.4f} {'일치' if same else '불일치'}")
        if len(eng) == 1:
            print(f"  지정가(계산기) {mine[1]['price']:.4f} — 엔진 미체결(저가가 지정가 위)과 표기 일치: "
                  f"{'미체결' in mine[1]['note']}")
            if "미체결" not in mine[1]["note"]:
                ok = False

    run_case("저가가 지정가 위", 44.13)
    run_case("저가가 지정가 아래", 30.00)
    print("정본 엔진 대조 " + ("일치" if ok else "불일치"))
    return 0 if ok else 1


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------
def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description="무한매수 분할 진행률·평단가·주문가 계산기")
    p.add_argument("--seed", type=float, help="분할 총액(회차 시드)")
    p.add_argument("--t", type=float, default=None, help="회차 T (매수 누적 횟수)")
    p.add_argument("--invested", type=float, default=None, help="누적 매수금 (T 대신 사용)")
    p.add_argument("--avg", type=float, default=0.0, help="평단가")
    p.add_argument("--shares", type=float, default=0.0, help="보유 수량")
    p.add_argument("--close", type=float, default=None, help="기준 종가(직접 입력)")
    p.add_argument("--low", type=float, default=None, help="당일 저가(지정가 체결 판정)")
    p.add_argument("--symbol", default=None, help="prices.db 종목 코드로 종가/저가 자동 조회")
    p.add_argument("--divisions", type=int, default=DEFAULT_DIVISIONS, help="분할 수(기본 40)")
    p.add_argument("--rule", choices=("v4", "v22"), default="v4", help="규칙(기본 v4 정본)")
    p.add_argument("--target-pct", type=float, default=DEFAULT_TARGET_PCT, help="v4 매도 목표 퍼센트(기본 15)")
    p.add_argument("--star-base", type=float, default=DEFAULT_STAR_BASE_PCT, help="v4 별기준 퍼센트(기본 15)")
    p.add_argument("--star-decay", type=float, default=DEFAULT_STAR_DECAY, help="v4 별감소/회차(기본 0.75)")
    p.add_argument("--fee-bps", type=float, default=0.0, help="수수료 bp(참고 표시)")
    p.add_argument("--json", action="store_true", help="JSON으로 출력")
    p.add_argument("--selftest", action="store_true", help="자체 검사")
    p.add_argument("--verify-engine", action="store_true", help="정본 엔진(run_lao_v4)과 대조")
    args = p.parse_args(argv)

    if args.selftest:
        return selftest()
    if args.verify_engine:
        return verify_engine()

    if args.seed is None:
        p.error("--seed 가 필요합니다 (예: --seed 4000)")

    source = None
    stale_note = None
    close, low = args.close, args.low
    if args.symbol:
        try:
            bar = load_last_bar(args.symbol)
        except (FileNotFoundError, LookupError) as e:
            print(f"시세를 읽지 못했습니다: {e}", file=sys.stderr)
            print("→ --close 로 종가를 직접 넣어 계산하세요 (예: --close 44.38 --low 44.13)",
                  file=sys.stderr)
            return 2
        source = (f"{bar['symbol']} {bar['date']} 종가 {bar['close']:,.2f} / 저가 {bar['low']:,.2f} "
                  f"(출처 {bar['source']}, 갱신 {bar['updated_at']})")
        close = close if close is not None else bar["close"]
        low = low if low is not None else bar["low"]
        stale_days = (date.today() - date.fromisoformat(str(bar["date"])[:10])).days
        if stale_days > 2:
            stale_note = (f"시세가 {stale_days}일 전({bar['date']}) 종가입니다 — "
                          f"주문 전 최신 종가인지 확인하세요.")
        else:
            stale_note = None

    t = args.t
    per_div = args.seed / args.divisions
    if t is None and args.invested is not None:
        t = round(args.invested / per_div, 3)
    if t is None:
        p.error("--t 또는 --invested 가 필요합니다")

    try:
        res = calc(
            seed=args.seed, t=t, avg_price=args.avg, shares=args.shares,
            close=close, low=low, divisions=args.divisions, rule=args.rule,
            target_pct=args.target_pct, star_base_pct=args.star_base,
            star_decay=args.star_decay, fee_bps=args.fee_bps,
        )
    except ValueError as e:
        print(f"입력값을 확인해 주세요: {e}", file=sys.stderr)
        return 2
    res["as_of"] = date.today().isoformat()
    if stale_note:
        res["warnings"].append(stale_note)
    if args.json:
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print(render(res, source))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
