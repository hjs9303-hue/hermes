#!/usr/bin/env python3
"""tg_decision_snapshot.py — 매매 판단 시점의 시장온도·채널시황·차트 스냅샷 보관 (261212-120)

무엇을 하나
- 매수/매도 판단을 내린 '그 순간'의 시장온도(공포탐욕·VIX), 4대 채널 심리(역발상 지표),
  관심종목 차트 요약(가격·RSI·이동평균 격차·지지/저항)을 한 덩어리로 찍어 JSON + MD 로 남긴다.
- 나중에 복기할 때 "그때 왜 그렇게 판단했나"의 근거를 그대로 되살릴 수 있게 하는 것이 목적.

원칙
- 없는 값을 지어내지 않는다. 수집 실패한 지표는 null + '미수집' 으로 남긴다.
- 이 파일은 참고 기록이며 매매 지시가 아니다.

사용
  python3 ~/.hermes/scripts/investment/tg_decision_snapshot.py --capture --note "TQQQ 1차 분할매수"
  python3 ~/.hermes/scripts/investment/tg_decision_snapshot.py --capture --symbols TQQQ,SOXL --json
  python3 ~/.hermes/scripts/investment/tg_decision_snapshot.py --list --limit 5
  python3 ~/.hermes/scripts/investment/tg_decision_snapshot.py --selftest
"""
from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERMES = Path("/home/fred9303/.hermes")
INV = HERMES / "scripts" / "investment"
sys.path.insert(0, str(INV))
sys.path.insert(0, str(HERMES))

DATA = HERMES / "data" / "investment"
OUT_JSON = DATA / "tg_decision_snapshots.json"
OUT_MD = DATA / "tg_decision_snapshots.md"
WATCHLIST = DATA / "watchlist_snapshot.json"
CONTRARIAN = DATA / "tg_contrarian_index.json"
KST = timezone(timedelta(hours=9))
MAX_KEEP = 300
MD_KEEP = 40


# ── 읽기 도우미 ────────────────────────────────────────────────
def _read_json(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return default


def _backup(path: Path) -> str:
    if not path.exists():
        return ""
    stamp = datetime.now(KST).strftime("%Y%m%d_%H%M%S")
    bak = path.with_name(f"{path.name}.bak_{stamp}")
    bak.write_bytes(path.read_bytes())
    return str(bak)


# ── 각 재료 수집 ───────────────────────────────────────────────
def market_part() -> tuple[dict, list[str]]:
    """시장온도 — 기존 정본 수집기(market_thermometer) 재사용."""
    notes: list[str] = []
    try:
        import market_thermometer as mt

        temp = mt.compute_market_temperature()
        m = temp.get("metrics") or {}
        out = {
            "temperature": temp.get("temperature"),
            "zone": temp.get("zone"),
            "zone_label": temp.get("zone_label") or "미수집",
            "guide": temp.get("guide") or "",
            "fear_greed": m.get("fear_greed"),
            "fear_greed_label": m.get("fear_greed_label") or "미수집",
            "fear_greed_as_of": m.get("fear_greed_as_of"),
            "vix": m.get("vix"),
            "updated_at": temp.get("updated_at"),
        }
        if out["temperature"] is None:
            notes.append("시장온도 미수집")
        if out["vix"] is None:
            notes.append("VIX 미수집")
        return out, notes
    except Exception as exc:  # noqa: BLE001
        notes.append(f"시장온도 수집 오류: {type(exc).__name__}: {str(exc)[:120]}")
        return {"temperature": None, "zone": None, "zone_label": "미수집", "guide": "",
                "fear_greed": None, "fear_greed_label": "미수집", "fear_greed_as_of": None,
                "vix": None, "updated_at": None}, notes


def channel_part() -> tuple[dict, list[str]]:
    """채널 심리 — 261212-113 역발상 지표 저장분을 그대로 인용(재계산은 그쪽 담당)."""
    d = _read_json(CONTRARIAN, None)
    if not isinstance(d, dict) or not d.get("ok"):
        return {"available": False, "generated_at": None, "score": None, "zone": None,
                "channel_heat": None, "channels": []}, ["역발상 지표 저장분 없음"]
    comp = d.get("components") or {}
    ch = comp.get("channel") or {}
    rows = []
    for c in d.get("channels") or []:
        rows.append({
            "channel": c.get("channel"),
            "tone": c.get("tone"),
            "heat": c.get("heat"),
            "messages": c.get("messages"),
            "bull_hits": c.get("bull_hits"),
            "bear_hits": c.get("bear_hits"),
        })
    notes = []
    if ch.get("heat") is None:
        notes.append("채널 톤 근거 부족")
    return {
        "available": True,
        "generated_at": d.get("generated_at"),
        "window_days": d.get("window_days"),
        "score": d.get("score"),
        "zone": d.get("zone"),
        "channel_heat": ch.get("heat"),
        "channels": rows,
    }, notes


def chart_part(symbols: list[str]) -> tuple[dict, list[str]]:
    """차트 요약 — 관심종목 스냅샷(일봉 종가 기준)에서 필요한 값만."""
    snap = _read_json(WATCHLIST, None)
    notes: list[str] = []
    if not isinstance(snap, dict):
        return {}, ["관심종목 스냅샷 없음"]
    by_symbol = {}
    for row in snap.get("symbols") or []:
        sym = (row.get("symbol") or "").upper()
        if not sym:
            continue
        by_symbol[sym] = {
            "symbol": sym,
            "price": row.get("price"),
            "change_pct": row.get("change_pct"),
            "rsi14": row.get("rsi14"),
            "ma20": row.get("ma20"),
            "ma60": row.get("ma60"),
            "gap20_pct": row.get("gap20_pct"),
            "gap60_pct": row.get("gap60_pct"),
            "support": (row.get("support") or [])[:3],
            "resistance": (row.get("resistance") or [])[:3],
            "data_as_of": row.get("data_as_of"),
        }
    wanted = [s.upper() for s in symbols] if symbols else list(by_symbol)[:6]
    out = {}
    for sym in wanted:
        if sym in by_symbol:
            out[sym] = by_symbol[sym]
        else:
            out[sym] = {"symbol": sym, "price": None, "note": "관심종목 스냅샷에 없음"}
            notes.append(f"{sym} 차트 자료 없음")
    return {"as_of": snap.get("generated_at"), "data_as_of": (snap.get("symbols") or [{}])[0].get("data_as_of") if snap.get("symbols") else None,
            "items": out}, notes


def summarize(market: dict, channel: dict, charts: dict) -> str:
    """사람이 읽는 한 줄 요약 — 수집된 값만으로 만든다."""
    bits = []
    t = market.get("temperature")
    if t is not None:
        bits.append(f"시장온도 {t}도({market.get('zone_label')})")
    else:
        bits.append("시장온도 미수집")
    if channel.get("score") is not None:
        bits.append(f"역발상 {channel.get('score')}({channel.get('zone')})")
    items = charts.get("items") or {}
    chg = [(s, v.get("change_pct")) for s, v in items.items() if v.get("change_pct") is not None]
    if chg:
        bits.append(" · ".join(f"{s} {c:+.2f}%" for s, c in chg[:4]))
    return " / ".join(bits)


def build(symbols: list[str] | None = None, note: str = "", source: str = "manual") -> dict:
    market, n1 = market_part()
    channel, n2 = channel_part()
    charts, n3 = chart_part(symbols or [])
    now = datetime.now(KST)
    snap = {
        "id": "snap-" + now.strftime("%Y%m%d-%H%M%S"),
        "captured_at": now.isoformat(timespec="seconds"),
        "source": source,
        "note": (note or "").strip()[:400],
        "symbols": list((charts.get("items") or {}).keys()),
        "summary": summarize(market, channel, charts),
        "market": market,
        "channel": channel,
        "chart": charts,
        "missing": n1 + n2 + n3,
        "disclaimer": "판단 시점 기록입니다. 매수·매도 지시가 아니며, 수집하지 못한 값은 비워 둡니다.",
    }
    return snap


# ── 저장 ──────────────────────────────────────────────────────
def save(snap: dict) -> tuple[Path, Path]:
    DATA.mkdir(parents=True, exist_ok=True)
    cur = _read_json(OUT_JSON, {}) or {}
    snaps = cur.get("snapshots") if isinstance(cur, dict) else None
    if not isinstance(snaps, list):
        snaps = []
    snaps.insert(0, snap)
    snaps = snaps[:MAX_KEEP]
    payload = {
        "ok": True,
        "generated_at": snap["captured_at"],
        "count": len(snaps),
        "latest": snaps[0] if snaps else None,
        "snapshots": snaps,
    }
    _backup(OUT_JSON)
    tmp = OUT_JSON.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, OUT_JSON)

    _backup(OUT_MD)
    lines = ["# 매매 판단 근거 스냅샷", "",
             "판단 시점의 시장온도·채널 심리·차트 요약 기록입니다. 매매 지시가 아닙니다.", ""]
    for s in snaps[:MD_KEEP]:
        m = s.get("market") or {}
        c = s.get("channel") or {}
        lines.append(f"## {s.get('captured_at', '')} · {s.get('id', '')}")
        if s.get("note"):
            lines.append(f"- 메모: {s['note']}")
        lines.append(f"- 요약: {s.get('summary') or '-'}")
        lines.append(f"- 시장온도: {m.get('temperature') if m.get('temperature') is not None else '미수집'}도"
                     f" ({m.get('zone_label') or '미수집'}) · 공포탐욕 "
                     f"{m.get('fear_greed') if m.get('fear_greed') is not None else '미수집'}"
                     f"({m.get('fear_greed_label') or '미수집'}) · VIX "
                     f"{m.get('vix') if m.get('vix') is not None else '미수집'}")
        lines.append(f"- 채널 심리: 역발상 {c.get('score') if c.get('score') is not None else '미수집'}"
                     f" ({c.get('zone') or '미수집'}) · 톤 heat "
                     f"{c.get('channel_heat') if c.get('channel_heat') is not None else '근거 부족'}")
        for ch in c.get("channels") or []:
            lines.append(f"  - {ch.get('channel')}: {ch.get('tone')} (heat {ch.get('heat')}, {ch.get('messages')}건)")
        for sym, v in (s.get("chart", {}).get("items") or {}).items():
            if v.get("price") is None:
                lines.append(f"- {sym}: 차트 자료 없음")
                continue
            lines.append(f"- {sym}: {v.get('price')} ({v.get('change_pct'):+.2f}%) · RSI {v.get('rsi14')}"
                         f" · 20일선 {v.get('gap20_pct')}% · 60일선 {v.get('gap60_pct')}%"
                         f" · 지지 {v.get('support')} · 저항 {v.get('resistance')} · 기준일 {v.get('data_as_of')}")
        if s.get("missing"):
            lines.append(f"- 미수집: {', '.join(s['missing'])}")
        lines.append("")
    tmp_md = OUT_MD.with_suffix(".md.tmp")
    tmp_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    os.replace(tmp_md, OUT_MD)
    return OUT_JSON, OUT_MD


def list_snapshots(limit: int = 5) -> dict:
    d = _read_json(OUT_JSON, {}) or {}
    snaps = d.get("snapshots") or []
    return {"ok": True, "count": len(snaps), "generated_at": d.get("generated_at"),
            "snapshots": snaps[:max(1, min(limit, 50))]}


def selftest() -> int:
    d = _read_json(OUT_JSON, None)
    if not isinstance(d, dict):
        print("저장분 없음:", OUT_JSON)
        return 1
    snaps = d.get("snapshots") or []
    errs = []
    if not snaps:
        errs.append("스냅샷이 비어 있음")
    for s in snaps[:20]:
        for k in ("id", "captured_at", "market", "channel", "chart"):
            if k not in s:
                errs.append(f"{s.get('id')}: 필수 키 없음 {k}")
        t = (s.get("market") or {}).get("temperature")
        if t is not None and not (0 <= t <= 100):
            errs.append(f"{s.get('id')}: 온도 범위 밖 {t}")
        sc = (s.get("channel") or {}).get("score")
        if sc is not None and not (0 <= sc <= 100):
            errs.append(f"{s.get('id')}: 역발상 점수 범위 밖 {sc}")
        for sym, v in ((s.get("chart") or {}).get("items") or {}).items():
            r = v.get("rsi14")
            if r is not None and not (0 <= r <= 100):
                errs.append(f"{s.get('id')} {sym}: RSI 범위 밖 {r}")
    if not OUT_MD.exists():
        errs.append("MD 파일 없음")
    if errs:
        print("검증 실패", len(errs))
        for e in errs[:10]:
            print(" -", e)
        return 1
    print(f"검증 통과: 스냅샷 {len(snaps)}건 · 최신 {snaps[0].get('captured_at')}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--capture", action="store_true")
    ap.add_argument("--symbols", default="")
    ap.add_argument("--note", default="")
    ap.add_argument("--source", default="manual")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        return selftest()
    if args.list:
        print(json.dumps(list_snapshots(args.limit), ensure_ascii=False, indent=1))
        return 0
    if not args.capture:
        ap.print_help()
        return 2
    syms = [s.strip().upper() for s in args.symbols.split(",") if s.strip()]
    snap = build(syms, args.note, args.source)
    if args.json:
        print(json.dumps(snap, ensure_ascii=False, indent=1))
        return 0
    pj, pm = save(snap)
    print(f"저장: {pj}")
    print(f"      {pm}")
    print(f"요약: {snap['summary']}")
    if snap["missing"]:
        print("미수집:", ", ".join(snap["missing"]))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
