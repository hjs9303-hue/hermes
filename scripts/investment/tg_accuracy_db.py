#!/usr/bin/env python3
"""tg_accuracy_db.py — 4대 텔레그램 채널 사후 적중률 추적 DB (261212-111)

채널이 종목·방향을 언급한 시점에서 7일 / 30일 뒤 실제 가격 변화를 대조해
채널별 적중률·신뢰도 점수를 만든다.

원칙
- 수치는 실제 수집 데이터(원장 raw_messages, prices.db, yfinance)에서만 만든다.
- 가격을 못 구한 언급은 '미확인'으로 남기고 적중률 분모에서 뺀다. 추정으로 채우지 않는다.
- 방향이 없는 단순 언급은 '방향없음'으로 따로 세고 적중률 계산에서 뺀다.

사용
  python3 ~/.hermes/scripts/investment/tg_accuracy_db.py            # 수집·계산·저장
  python3 ~/.hermes/scripts/investment/tg_accuracy_db.py --days 90  # 원장 조회 기간
  python3 ~/.hermes/scripts/investment/tg_accuracy_db.py --json     # 저장 없이 JSON만
  python3 ~/.hermes/scripts/investment/tg_accuracy_db.py --selftest # 저장분 정합성 검사
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERMES = Path("/home/fred9303/.hermes")
sys.path.insert(0, str(HERMES / "scripts" / "investment"))
sys.path.insert(0, str(HERMES))

OUT_JSON = HERMES / "data" / "investment" / "tg_accuracy_db.json"
PRICES_DB = HERMES / "data" / "prices.db"
ENV_FILE = HERMES / "runtime" / "config" / "db5434.env"

KST = timezone(timedelta(hours=9))

# 4대 채널: 표시 이름 → 원장 channel_username
CHANNELS: list[tuple[str, str]] = [
    ("자산제곱", "assets_x2"),
    ("지텐", "Ten_level"),
    ("차분남", "chavoonnam"),
    ("코봉", "cobong_edu"),
]

# 방향 판정 — tg_cobong_clean.py 의 정본 정규식을 그대로 쓴다.
DIR_LONG = re.compile(r"(롱|매수|상방|반등)")
DIR_SHORT = re.compile(r"(숏|매도|하방|하락)")

# 한 문장 안에서 종목명과 방향 낱말이 이만큼 안에 있어야 같은 주장으로 본다.
DIR_SPAN = 45

WINDOWS = (7, 30)


def _load_env(fp: Path) -> dict:
    env: dict[str, str] = {}
    if not fp.exists():
        return env
    for line in fp.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            env[k.strip()] = v.strip().strip("\"'")
    return env


def _connect_pg():
    import psycopg2  # noqa: PLC0415

    env = _load_env(ENV_FILE)
    if not env:
        return None
    return psycopg2.connect(
        host=env.get("DB_HOST", "127.0.0.1"),
        port=int(env.get("DB_PORT", 5432)),
        dbname=env.get("DB_NAME"),
        user=env.get("DB_USER"),
        password=env.get("DB_PASSWORD"),
        connect_timeout=5,
    )


# ── 가격 ────────────────────────────────────────────────────────────
_local_cache: dict[str, dict[str, float]] = {}
_yf_cache: dict[str, dict[str, float]] = {}
_yf_disk: dict | None = None
YF_CACHE_PATH = HERMES / "data" / "investment" / "tg_price_cache.json"
YF_CACHE_TTL_HOURS = 20
YF_EMPTY_TTL_HOURS = 4
# 가격을 새로 받아 볼 종목 수 상한 (한 회차 실행 시간을 묶어 두기 위한 것)
YF_MAX_SYMBOLS = 80


def _load_yf_disk() -> dict:
    global _yf_disk
    if _yf_disk is None:
        try:
            _yf_disk = json.loads(YF_CACHE_PATH.read_text(encoding="utf-8"))
        except Exception:
            _yf_disk = {}
    return _yf_disk


def _save_yf_disk() -> None:
    if _yf_disk is None:
        return
    try:
        YF_CACHE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = YF_CACHE_PATH.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(_yf_disk, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, YF_CACHE_PATH)
    except Exception:
        pass

# 원장 본문에서 티커처럼 보이지만 실제 가격 자산이 아닌 낱말들.
# (extract_tickers 는 대문자 약어를 넓게 잡으므로 여기서 걸러 낸다.)
NON_ASSET = {
    "AI", "IPO", "ETF", "ETN", "CPO", "MLCC", "BTM", "MSD", "KYC", "EMA", "RSI",
    "MACD", "PNL", "VWAP", "OBV", "USD", "USDT", "USD1", "KRW", "CEO", "CFO",
    "GDP", "CPI", "FOMC", "OPEC", "HBM", "DRAM", "NAND", "ADR", "EPS",
    "PER", "PBR", "ROE", "LLM", "GPU", "CPU", "TPU", "SaaS", "M&A",
    # 원장 본문에서 대문자로 잡히는 기관·기술·부품 약어 (가격 자산 아님)
    "SEC", "FSD", "DCE", "RDIMM", "CAPA", "BAAJA", "HLB", "KV", "SOI", "GMC",
    "MASGA", "RFHIC", "GLA", "SK", "USA", "US", "UK", "EU", "UN", "BOK", "IMF",
    "BIS", "WTO", "IEA", "EIA", "FDA", "FTC", "DOJ", "IRS", "TSA", "NATO",
    "QOQ", "YOY", "MOU", "IPO1", "SPAC", "REIT", "CB", "BW", "ATM", "NAV",
    "AUM", "TVL", "APR", "APY", "TVL1", "DEX", "CEX", "L2", "L1",
}

# 회사 이름이지 심볼이 아닌 것 → 실제 심볼
SYMBOL_ALIAS = {
    "BTC": "BTC-USD",
    "ETH": "ETH-USD",
    "XRP": "XRP-USD",
    "SOL": "SOL-USD",
    "DOGE": "DOGE-USD",
    "GOLD": "GC=F",
    "SILVER": "SI=F",
    "OIL": "CL=F",
    "WTI": "CL=F",
    "NIKKEI": "^N225",
    "KOSPI": "^KS11",
    "KOSDAQ": "^KQ11",
    "SPX": "^GSPC",
    "S&P500": "^GSPC",
    "NASDAQ": "^IXIC",
    "DOW": "^DJI",
    "USDKRW": "KRW=X",
    "USDJPY": "JPY=X",
    "DXY": "DX-Y.NYB",
    "TSMC": "TSM",
    "삼성전자": "005930.KS",
    "하이닉스": "000660.KS",
}


def normalize_symbol(tk: str) -> str:
    return SYMBOL_ALIAS.get(tk.upper(), tk)


def _local_closes(symbol: str) -> dict[str, float]:
    """prices.db 의 일별 종가. {YYYY-MM-DD: close}"""
    if symbol in _local_cache:
        return _local_cache[symbol]
    out: dict[str, float] = {}
    if PRICES_DB.exists():
        try:
            conn = sqlite3.connect(f"file:{PRICES_DB}?mode=ro", uri=True, timeout=15)
            cur = conn.execute("SELECT date, close FROM ohlc WHERE symbol=? ORDER BY date", (symbol,))
            for d, c in cur.fetchall():
                if c is not None:
                    out[str(d)[:10]] = float(c)
            conn.close()
        except Exception:
            out = {}
    _local_cache[symbol] = out
    return out


def _yf_closes(symbol: str) -> dict[str, float]:
    """yfinance 일별 종가. 디스크 캐시(20시간)를 먼저 보고, 오래됐으면 새로 받는다."""
    if symbol in _yf_cache:
        return _yf_cache[symbol]
    disk = _load_yf_disk()
    ent = disk.get(symbol)
    now = datetime.now(timezone.utc)
    if isinstance(ent, dict) and ent.get("fetched_at") and isinstance(ent.get("closes"), dict):
        try:
            age_h = (now - datetime.fromisoformat(ent["fetched_at"])).total_seconds() / 3600
        except Exception:
            age_h = 1e9
        if age_h < YF_CACHE_TTL_HOURS and len(ent["closes"]) >= 2:
            _yf_cache[symbol] = {k: float(v) for k, v in ent["closes"].items()}
            return _yf_cache[symbol]
        if ent.get("failed") and age_h < YF_EMPTY_TTL_HOURS:
            _yf_cache[symbol] = {}
            return {}

    if len(_yf_cache) >= YF_MAX_SYMBOLS:
        # 이번 회차 상한에 닿았다. 다음 회차가 이어받는다.
        _yf_cache[symbol] = {}
        return {}

    out: dict[str, float] = {}
    try:
        import yfinance as yf  # noqa: PLC0415

        start = (datetime.now() - timedelta(days=420)).strftime("%Y-%m-%d")
        df = yf.download(symbol, start=start, progress=False, auto_adjust=False, threads=False)
        if df is not None and len(df):
            closes = df["Close"]
            if hasattr(closes, "columns"):
                closes = closes.iloc[:, 0]
            for idx, val in closes.items():
                try:
                    v = float(val)
                except (TypeError, ValueError):
                    continue
                if v == v:  # NaN 제외
                    out[idx.strftime("%Y-%m-%d")] = v
    except Exception:
        out = {}

    if len(out) >= 2:
        disk[symbol] = {"fetched_at": now.isoformat(timespec="seconds"), "closes": out}
        _save_yf_disk()
    else:
        # 못 받은 심볼도 짧게 기록해 두어 매 회차 재시도 폭주를 막는다.
        disk[symbol] = {"fetched_at": now.isoformat(timespec="seconds"), "closes": {}, "failed": True}
        _save_yf_disk()
    _yf_cache[symbol] = out
    return out


def closes_for(symbol: str) -> tuple[dict[str, float], str]:
    """(종가사전, 출처). prices.db 우선, 모자라면 yfinance 로 채운다."""
    local = _local_closes(symbol)
    remote = _yf_closes(symbol)
    if local and remote:
        merged = dict(remote)
        merged.update(local)  # 로컬(검증된 원장) 값 우선
        return merged, "prices.db+yfinance"
    if local:
        return local, "prices.db"
    if remote:
        return remote, "yfinance"
    return {}, ""


def close_on_or_after(closes: dict[str, float], day: str) -> tuple[str, float] | None:
    """해당일 이후 첫 거래일 종가 (휴장 보정)."""
    keys = sorted(closes)
    lo, hi = 0, len(keys) - 1
    ans = None
    while lo <= hi:
        mid = (lo + hi) // 2
        if keys[mid] >= day:
            ans = keys[mid]
            hi = mid - 1
        else:
            lo = mid + 1
    if ans is None:
        return None
    return ans, closes[ans]


# ── 방향 판정 ───────────────────────────────────────────────────────
def direction_near(text: str, at: int) -> str:
    """at 위치(종목명) 주변 DIR_SPAN 자 안의 방향 낱말. 가까운 쪽 우선, 애매하면 ''."""
    cands: list[tuple[int, str]] = []
    for name, pat in (("long", DIR_LONG), ("short", DIR_SHORT)):
        for m in pat.finditer(text):
            d = abs(m.start() - at)
            if d <= DIR_SPAN:
                cands.append((d, name))
    if not cands:
        return ""
    cands.sort()
    best_d, best = cands[0]
    # 같은 거리에서 롱·숏이 동시에 걸리면 방향 없음으로 둔다.
    if len(cands) > 1 and cands[1][0] == best_d and cands[1][1] != best:
        return ""
    return best


def ticker_positions(text: str) -> list[tuple[str, int]]:
    """정본 파서로 티커를 뽑고 본문 내 위치까지 돌려준다.
    가격 자산이 아닌 약어(NON_ASSET)는 버리고, 축약형은 정식 심볼로 바꾼다.
    """
    from chatexport_common_parser import extract_tickers  # noqa: PLC0415

    found = extract_tickers(text)
    out: list[tuple[str, int]] = []
    seen: set[str] = set()
    for tk in dict.fromkeys(found):
        if tk.upper() in NON_ASSET:
            continue
        sym = normalize_symbol(tk)
        if sym in seen:
            continue
        m = re.search(re.escape(tk), text)
        if m:
            out.append((sym, m.start()))
            seen.add(sym)
    return out


# ── 수집·계산 ───────────────────────────────────────────────────────
def collect(days: int) -> tuple[list[dict], list[str]]:
    notes: list[str] = []
    try:
        conn = _connect_pg()
    except Exception as exc:  # noqa: BLE001
        return [], [f"원장 연결 실패: {type(exc).__name__}: {str(exc)[:120]}"]
    if conn is None:
        return [], ["원장 연결 정보를 읽지 못했습니다(db5434.env)."]

    rows: list[dict] = []
    try:
        cur = conn.cursor()
        for label, username in CHANNELS:
            cur.execute(
                "SELECT telegram_message_id, created_at, content FROM raw_messages "
                "WHERE channel_username = %s AND created_at > now() - make_interval(days => %s) "
                "AND content IS NOT NULL ORDER BY created_at ASC",
                (username, int(days)),
            )
            n_msg = 0
            for tg_id, created, content in cur.fetchall():
                n_msg += 1
                text = content or ""
                for tk, pos in ticker_positions(text):
                    rows.append({
                        "channel": label,
                        "channel_username": username,
                        "msg_id": tg_id,
                        "mentioned_at": created.isoformat(),
                        "date": created.strftime("%Y-%m-%d"),
                        "ticker": tk,
                        "direction": direction_near(text, pos),
                    })
            notes.append(f"{label}({username}): 최근 {days}일 메시지 {n_msg}건 조회")
    finally:
        conn.close()
    return rows, notes


def evaluate(rows: list[dict]) -> tuple[list[dict], dict]:
    today = datetime.now(KST).date()
    out: list[dict] = []
    for r in rows:
        rec = dict(r)
        base_date = r["date"]
        rec["windows"] = {}
        for w in WINDOWS:
            target = (datetime.strptime(base_date, "%Y-%m-%d").date() + timedelta(days=w)).isoformat()
            if datetime.strptime(target, "%Y-%m-%d").date() > today:
                rec["windows"][str(w)] = {"status": "대기", "note": f"{target} 이후 판정"}
                continue
            closes, src = closes_for(r["ticker"])
            if not closes:
                rec["windows"][str(w)] = {"status": "미확인", "note": "가격 자료 없음"}
                continue
            b = close_on_or_after(closes, base_date)
            a = close_on_or_after(closes, target)
            if not b or not a:
                rec["windows"][str(w)] = {"status": "미확인", "note": "기준일/목표일 종가 없음"}
                continue
            pct = (a[1] - b[1]) / b[1] * 100 if b[1] else None
            if pct is None:
                rec["windows"][str(w)] = {"status": "미확인", "note": "기준가 0"}
                continue
            d = r["direction"]
            if d == "long":
                verdict = "적중" if pct > 0 else "빗나감"
            elif d == "short":
                verdict = "적중" if pct < 0 else "빗나감"
            else:
                verdict = "방향없음"
            rec["windows"][str(w)] = {
                "status": verdict,
                "pct": round(pct, 2),
                "base_date": b[0],
                "base_close": round(b[1], 4),
                "target_date": a[0],
                "target_close": round(a[1], 4),
                "source": src,
            }
        out.append(rec)
    return out, {"generated_at": datetime.now(KST).isoformat(timespec="seconds")}


def summarize(records: list[dict]) -> dict:
    per_channel: dict[str, dict] = {}
    for label, _u in CHANNELS:
        per_channel[label] = {
            "mentions": 0,
            "with_direction": 0,
            "by_ticker": {},
            "windows": {str(w): {"judged": 0, "hit": 0, "miss": 0, "pending": 0,
                                 "unverified": 0, "no_direction": 0} for w in WINDOWS},
        }

    for r in records:
        ch = per_channel.get(r["channel"])
        if ch is None:
            continue
        ch["mentions"] += 1
        ch["by_ticker"][r["ticker"]] = ch["by_ticker"].get(r["ticker"], 0) + 1
        if r["direction"]:
            ch["with_direction"] += 1
        for w in WINDOWS:
            cell = ch["windows"][str(w)]
            st = r["windows"][str(w)]["status"]
            if st == "적중":
                cell["judged"] += 1
                cell["hit"] += 1
            elif st == "빗나감":
                cell["judged"] += 1
                cell["miss"] += 1
            elif st == "대기":
                cell["pending"] += 1
            elif st == "미확인":
                cell["unverified"] += 1
            elif st == "방향없음":
                cell["no_direction"] += 1

    for ch in per_channel.values():
        ch["by_ticker"] = dict(sorted(ch["by_ticker"].items(), key=lambda kv: -kv[1])[:15])
        for w in WINDOWS:
            cell = ch["windows"][str(w)]
            cell["accuracy_pct"] = round(cell["hit"] / cell["judged"] * 100, 1) if cell["judged"] else None
        # 신뢰도 점수: 30일 적중률을 표본 수로 눌러 준다(표본 20건에서 절반 무게).
        c30 = ch["windows"]["30"]
        acc = c30["accuracy_pct"]
        if acc is None:
            ch["confidence"] = None
        else:
            shrink = c30["judged"] / (c30["judged"] + 20)
            ch["confidence"] = round((50 + (acc - 50) * shrink), 1)
        ch["rank_basis"] = "30일 적중률 × 표본 신뢰도(표본 20건에서 절반)"
    return per_channel


def build(days: int) -> dict:
    rows, notes = collect(days)
    records, meta = evaluate(rows)
    per_channel = summarize(records)
    ranked = sorted(
        [k for k, v in per_channel.items() if v["confidence"] is not None],
        key=lambda k: -per_channel[k]["confidence"],
    )
    return {
        "ok": True,
        "generated_at": meta["generated_at"],
        "window_days": days,
        "channels": [{"label": l, "username": u} for l, u in CHANNELS],
        "price_windows": list(WINDOWS),
        "summary": per_channel,
        "ranked_by_confidence": ranked,
        "records": records,
        "source": {
            "messages": "db5434.raw_messages (channel_username)",
            "prices": "~/.hermes/data/prices.db ohlc 우선, 없으면 yfinance",
        },
        "notes": notes,
        "unverified_count": sum(
            1 for r in records for w in WINDOWS if r["windows"][str(w)]["status"] == "미확인"
        ),
    }


def save(payload: dict) -> Path:
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    if OUT_JSON.exists():
        stamp = datetime.now(KST).strftime("%Y%m%d_%H%M%S")
        bak = OUT_JSON.with_name(f"{OUT_JSON.name}.bak_{stamp}")
        bak.write_bytes(OUT_JSON.read_bytes())
    tmp = OUT_JSON.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, OUT_JSON)
    return OUT_JSON


def selftest() -> int:
    if not OUT_JSON.exists():
        print("저장분 없음:", OUT_JSON)
        return 1
    data = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    errs = []
    recs = data.get("records", [])
    if not isinstance(recs, list):
        errs.append("records 가 목록이 아님")
    for r in recs[:2000]:
        for key in ("channel", "ticker", "date", "direction", "windows"):
            if key not in r:
                errs.append(f"레코드 필수 키 누락: {key}")
                break
        for w in WINDOWS:
            cell = (r.get("windows") or {}).get(str(w)) or {}
            st = cell.get("status")
            if st not in ("적중", "빗나감", "대기", "미확인", "방향없음"):
                errs.append(f"알 수 없는 status: {st}")
            if st in ("적중", "빗나감"):
                if cell.get("base_close") in (None, 0):
                    errs.append("판정됐는데 기준가 없음")
                if not isinstance(cell.get("pct"), (int, float)):
                    errs.append("판정됐는데 pct 없음")
    # 요약 합계가 레코드 수와 맞는지
    for label, ch in (data.get("summary") or {}).items():
        for w in WINDOWS:
            c = ch["windows"][str(w)]
            tot = c["judged"] + c["pending"] + c["unverified"] + c["no_direction"]
            if tot != ch["mentions"]:
                errs.append(f"{label}/{w}일: 합계 {tot} != 언급 {ch['mentions']}")
    if errs:
        print("검증 실패", len(errs))
        for e in errs[:10]:
            print(" -", e)
        return 1
    print(f"검증 통과: 레코드 {len(recs)}건, 채널 {len(data.get('summary') or {})}개")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=120)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        return selftest()

    payload = build(args.days)
    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=1)[:4000])
        return 0
    path = save(payload)
    s = payload["summary"]
    print(f"저장: {path}")
    print(f"레코드 {len(payload['records'])}건 · 미확인 {payload['unverified_count']}건")
    for label, ch in s.items():
        w7, w30 = ch["windows"]["7"], ch["windows"]["30"]
        print(f"  {label}: 언급 {ch['mentions']} 방향 {ch['with_direction']} "
              f"| 7일 {w7['accuracy_pct']}%({w7['judged']}) 30일 {w30['accuracy_pct']}%({w30['judged']}) "
              f"| 신뢰도 {ch['confidence']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
