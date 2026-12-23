#!/usr/bin/env python3
"""tg_accuracy_ext.py — 채널·저자·유저선 사후 적중률 야간 채점 확장 (261221-INV-ACC1)

기존 tg_accuracy_db.py(+7/+30d)는 그대로 두고, 그 결과 JSON 을 입력으로 받아
  · +3 / +7 / +30일 세 창
  · 창 구간 최대낙폭(MDD)
  · 표본 N / 미확인 M
을 야간 1회(03:10 KST) 누적해 accuracy_ext.sqlite3 에 쌓는다.

원칙
- 기본 OFF: 환경변수 ACC_EXT_V1 이 1/true/on 일 때만 실제로 계산·저장한다.
  (기본값 0 이면 즉시 종료 — 타이머를 걸어 두어도 아무 것도 바꾸지 않는다.)
- 가격은 prices.db 를 mode=ro 로만 읽는다. 네트워크(yfinance)는 --allow-network 를
  명시했을 때만, 기존 tg_accuracy_db 의 캐시 규칙을 그대로 빌려 쓴다.
- 위험 임계치를 무인으로 바꾸지 않는다. 주간 결재판에 올릴 '제안 문장'만 만든다.
- 가격을 못 구한 언급은 '미확인(M)'으로 세고 적중률 분모에서 뺀다. 추정으로 채우지 않는다.

사용
  python3 ~/.hermes/scripts/investment/tg_accuracy_ext.py --dry-run      # 저장 없이 요약만
  ACC_EXT_V1=1 python3 ~/.hermes/scripts/investment/tg_accuracy_ext.py   # 실제 누적 저장
  python3 ~/.hermes/scripts/investment/tg_accuracy_ext.py --selftest     # 저장분 정합성
"""
from __future__ import annotations

import argparse
import json
import os
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERMES = Path("/home/fred9303/.hermes")
INV_DIR = HERMES / "scripts" / "investment"
sys.path.insert(0, str(INV_DIR))
sys.path.insert(0, str(HERMES))

# 시험용 경로 바꿔치기(합성시험) — 비우면 실경로. 운영에서는 비워 둔다.
BASE_JSON = Path(os.environ.get("ACC_EXT_BASE") or (HERMES / "data" / "investment" / "tg_accuracy_db.json"))
EXT_DB = Path(os.environ.get("ACC_EXT_DB") or (HERMES / "data" / "investment" / "accuracy_ext.sqlite3"))
PRICES_DB = Path(os.environ.get("ACC_EXT_PRICES") or (HERMES / "data" / "prices.db"))
KST = timezone(timedelta(hours=9))

# 기존 모듈은 +7/+30 만 본다. 여기서는 +3 을 더해 세 창으로 채점한다.
WINDOWS = (3, 7, 30)
ENV_FLAG = "ACC_EXT_V1"
TRUTHY = {"1", "true", "on", "yes", "y"}


def flag_on() -> bool:
    return (os.environ.get(ENV_FLAG, "0") or "").strip().lower() in TRUTHY


# ── 가격 (읽기 전용) ──────────────────────────────────────────────────
_local: dict[str, dict[str, float]] = {}


def closes_ro(symbol: str, allow_network: bool = False) -> tuple[dict[str, float], str]:
    """(종가사전, 출처). prices.db mode=ro 우선. 네트워크는 명시 허용 때만."""
    if symbol in _local:
        local = _local[symbol]
    else:
        local = {}
        if PRICES_DB.exists():
            try:
                conn = sqlite3.connect(f"file:{PRICES_DB}?mode=ro", uri=True, timeout=15)
                try:
                    cur = conn.execute(
                        "SELECT date, close FROM ohlc WHERE symbol=? ORDER BY date", (symbol,)
                    )
                    for d, c in cur.fetchall():
                        if c is not None:
                            local[str(d)[:10]] = float(c)
                finally:
                    conn.close()
            except Exception:
                local = {}
        _local[symbol] = local
    if local:
        return local, "prices.db"
    if not allow_network:
        return {}, ""
    try:
        import tg_accuracy_db as base  # 기존 모듈의 캐시 규칙을 그대로 쓴다

        remote = base._yf_closes(symbol)
    except Exception:
        remote = {}
    return ({k: float(v) for k, v in remote.items()} if remote else {}), ("yfinance" if remote else "")


def close_on_or_after(closes: dict[str, float], day: str) -> tuple[str, float] | None:
    """해당일 이후 첫 거래일 종가 (휴장 보정)."""
    keys = sorted(closes)
    lo, hi, ans = 0, len(keys) - 1, None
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


def max_drawdown(closes: dict[str, float], start: str, end: str) -> float | None:
    """[start, end] 구간 종가의 최대낙폭(%). 값이 2개 미만이면 None."""
    pts = [closes[d] for d in sorted(closes) if start <= d <= end]
    if len(pts) < 2:
        return None
    peak, mdd = pts[0], 0.0
    for v in pts[1:]:
        if v > peak:
            peak = v
        elif peak > 0:
            mdd = max(mdd, (peak - v) / peak * 100.0)
    return round(mdd, 2)


# ── 채점 ─────────────────────────────────────────────────────────────
def load_records() -> tuple[list[dict], dict]:
    if not BASE_JSON.exists():
        raise SystemExit(f"기본 결과가 없습니다: {BASE_JSON} (먼저 tg_accuracy_db.py 를 돌리세요)")
    data = json.loads(BASE_JSON.read_text(encoding="utf-8"))
    recs = data.get("records") or []
    meta = {
        "base_generated_at": data.get("generated_at"),
        "base_window_days": data.get("window_days"),
        "channels": [c.get("label") for c in (data.get("channels") or [])],
        "records_in": len(recs),
    }
    return recs, meta


def score(records: list[dict], allow_network: bool = False) -> tuple[list[dict], dict]:
    today = datetime.now(KST).date()
    out: list[dict] = []
    for r in records:
        base_date = str(r.get("date") or "")[:10]
        ticker = r.get("ticker") or ""
        direction = r.get("direction") or ""
        if not base_date or not ticker:
            continue
        for w in WINDOWS:
            target = (datetime.strptime(base_date, "%Y-%m-%d").date() + timedelta(days=w)).isoformat()
            row = {
                "channel": r.get("channel") or "",
                "ticker": ticker,
                "mentioned_at": r.get("mentioned_at") or "",
                "base_date": base_date,
                "direction": direction,
                "window": w,
                "target_date": target,
                "status": "",
                "pct": None,
                "mdd": None,
                "base_close": None,
                "target_close": None,
                "price_source": "",
                "note": "",
            }
            if datetime.strptime(target, "%Y-%m-%d").date() > today:
                row["status"] = "대기"
                row["note"] = f"{target} 이후 판정"
                out.append(row)
                continue
            closes, src = closes_ro(ticker, allow_network=allow_network)
            if not closes:
                row["status"] = "미확인"
                row["note"] = "가격 자료 없음"
                out.append(row)
                continue
            b = close_on_or_after(closes, base_date)
            a = close_on_or_after(closes, target)
            if not b or not a:
                row["status"] = "미확인"
                row["note"] = "기준일/목표일 종가 없음"
                out.append(row)
                continue
            pct = (a[1] - b[1]) / b[1] * 100 if b[1] else None
            if pct is None:
                row["status"] = "미확인"
                row["note"] = "기준가 0"
                out.append(row)
                continue
            if direction == "long":
                verdict = "적중" if pct > 0 else "빗나감"
            elif direction == "short":
                verdict = "적중" if pct < 0 else "빗나감"
            else:
                verdict = "방향없음"
            row.update({
                "status": verdict,
                "pct": round(pct, 2),
                "mdd": max_drawdown(closes, b[0], a[0]),
                "base_close": round(b[1], 4),
                "target_close": round(a[1], 4),
                "price_source": src,
            })
            out.append(row)
    return out, {"generated_at": datetime.now(KST).isoformat(timespec="seconds"), "today": today.isoformat()}


def aggregate(rows: list[dict], channels: list[str]) -> dict:
    per: dict[str, dict] = {}
    for label in channels:
        per[label] = {
            str(w): {"n": 0, "hit": 0, "miss": 0, "unverified": 0, "pending": 0,
                     "no_direction": 0, "mdd_sum": 0.0, "mdd_n": 0, "mdd_worst": None,
                     "accuracy_pct": None}
            for w in WINDOWS
        }
    for r in rows:
        ch = per.get(r["channel"])
        if ch is None:
            continue
        cell = ch[str(r["window"])]
        st = r["status"]
        if st == "적중":
            cell["n"] += 1
            cell["hit"] += 1
        elif st == "빗나감":
            cell["n"] += 1
            cell["miss"] += 1
        elif st == "미확인":
            cell["unverified"] += 1
        elif st == "대기":
            cell["pending"] += 1
        elif st == "방향없음":
            cell["no_direction"] += 1
        if isinstance(r.get("mdd"), (int, float)):
            cell["mdd_sum"] += float(r["mdd"])
            cell["mdd_n"] += 1
            if cell["mdd_worst"] is None or float(r["mdd"]) > cell["mdd_worst"]:
                cell["mdd_worst"] = float(r["mdd"])
    for ch in per.values():
        for w in WINDOWS:
            cell = ch[str(w)]
            cell["accuracy_pct"] = (
                round(cell["hit"] / cell["n"] * 100, 1) if cell["n"] else None
            )
            cell["mdd_avg"] = (
                round(cell["mdd_sum"] / cell["mdd_n"], 2) if cell["mdd_n"] else None
            )
            cell["sample_ok"] = cell["n"] >= 20  # 표본 20건 미만은 판단 보류
            del cell["mdd_sum"], cell["mdd_n"]
    return per


def proposals(per: dict) -> list[str]:
    """주간 결재판에 올릴 제안 문장만 만든다. 임계치·순위를 자동으로 바꾸지 않는다."""
    out: list[str] = []
    for label, ch in per.items():
        c30 = ch["30"]
        if c30["accuracy_pct"] is None:
            out.append(f"[보류] {label}: 30일 판정 표본 0건 (미확인 {c30['unverified']}건) — 자료 보강 필요")
            continue
        tag = "판단가능" if c30["sample_ok"] else "판단보류"
        out.append(
            f"[{tag}] {label}: 30일 적중률 {c30['accuracy_pct']}% "
            f"(N={c30['n']}, 미확인 M={c30['unverified']}, 평균MDD {c30['mdd_avg']}%)"
            + ("" if c30["sample_ok"] else " — 표본 20건 미만이라 신뢰도 반영은 결재 후")
        )
    return out


# ── 세후 EV 게이트 (261222-INV-P0-1, READ_ONLY) ─────────────────────
# 실거래 연결 없음. 결측은 0으로 치환하지 않고 MISSING으로 분리. 끄기: NET_EV_GATE_V1=0
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

_Q4 = Decimal("0.0001")
_Q2 = Decimal("0.01")


def _dec_or_none(v):
    if v is None or (isinstance(v, str) and not v.strip()):
        return None
    try:
        d = Decimal(str(v))
    except (InvalidOperation, TypeError, ValueError):
        return None
    return d if d.is_finite() else None


def calc_net_ev_decimal(gross_ret, buy_amt_krw, market, *, win_rate="1",
                        avg_loss_ret="0", fee_rt="0.00015",
                        fx_spread_rt="0.0010", slip_rt="0.0010",
                        annual_gain_exceeds_deduct=True) -> dict:
    """Decimal 세후·수수료·슬리피지 EV. 국내 매도세 0.20%, 해외 양도세 22%."""
    if os.getenv("NET_EV_GATE_V1", "1") != "1":
        return {"status": "BYPASSED", "net_ret": None, "ev_ratio": None, "net_krw": None}
    vals = [_dec_or_none(v) for v in (gross_ret, buy_amt_krw, win_rate, avg_loss_ret, fee_rt, fx_spread_rt, slip_rt)]
    if any(v is None for v in vals) or market not in ("KR_STOCK", "KR_ETF", "OVERSEAS"):
        return {"status": "MISSING", "net_ret": None, "ev_ratio": None, "net_krw": None}
    gr, amt, wr, lr, fee, fx, slip = vals
    if amt <= 0 or not (Decimal("0") <= wr <= Decimal("1")):
        return {"status": "MISSING", "net_ret": None, "ev_ratio": None, "net_krw": None}
    if market == "KR_STOCK":
        cost, tax = fee * 2 + Decimal("0.0020") + slip * 2, Decimal("0")
    elif market == "KR_ETF":
        cost, tax = fee * 2 + slip * 2, Decimal("0")
    else:
        cost = fee * 2 + fx * 2 + slip * 2
        tax = max(gr - cost, Decimal("0")) * Decimal("0.22") if annual_gain_exceeds_deduct else Decimal("0")
    net_ret = (gr - cost - tax).quantize(_Q4, ROUND_HALF_UP)
    net_loss = (abs(lr) + cost).quantize(_Q4, ROUND_HALF_UP)
    ev = ((wr * net_ret) - ((Decimal("1") - wr) * net_loss)).quantize(_Q4, ROUND_HALF_UP)
    return {"status": "OK", "net_ret": str(net_ret), "ev_ratio": str(ev), "net_krw": str((amt * net_ret).quantize(_Q2, ROUND_HALF_UP))}


def signal_noise_gate(n, net_ev_ratio, win_rate, payoff_ratio, strategy_tag="", horizon_days=5) -> dict:
    """20건 노이즈 필터: 표본 부족 보류, EV·승률·손익비 미달 격리, 장기전략 5일 면제."""
    ev, wr, pr = (_dec_or_none(v) for v in (net_ev_ratio, win_rate, payoff_ratio))
    if ev is None or wr is None or pr is None or n is None:
        return {"status": "MISSING", "demoted": False}
    if str(strategy_tag).upper() in ("VR", "MUMMAE", "무매") and int(horizon_days) <= 5:
        return {"status": "EXEMPT_60D", "demoted": False}
    if int(n) < 20:
        return {"status": "INSUFFICIENT", "demoted": False}
    if ev <= 0 or wr < Decimal("0.4000") or pr < Decimal("1.2000"):
        return {"status": "DEMOTED", "demoted": True}
    return {"status": "ACTIVE", "demoted": False}


# ── 저장 ─────────────────────────────────────────────────────────────
SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
  run_id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts TEXT NOT NULL,
  windows TEXT NOT NULL,
  base_generated_at TEXT,
  records_in INTEGER,
  rows_out INTEGER,
  unverified_m INTEGER,
  dry_run INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS ext_rows (
  run_id INTEGER NOT NULL,
  channel TEXT, ticker TEXT, mentioned_at TEXT, base_date TEXT, direction TEXT,
  window INTEGER, target_date TEXT, status TEXT, pct REAL, mdd REAL,
  base_close REAL, target_close REAL, price_source TEXT, note TEXT
);
CREATE TABLE IF NOT EXISTS channel_stats (
  run_id INTEGER NOT NULL, channel TEXT, window INTEGER,
  n INTEGER, hit INTEGER, miss INTEGER, unverified_m INTEGER, pending INTEGER,
  no_direction INTEGER, accuracy_pct REAL, mdd_avg REAL, mdd_worst REAL
);
CREATE INDEX IF NOT EXISTS ix_ext_rows_run ON ext_rows(run_id);
CREATE INDEX IF NOT EXISTS ix_stats_run ON channel_stats(run_id);
"""


# ── T+1 미래참조 차단 스키마 (261222-INV-P0-2, READ_ONLY) ─────────────
# 끄기: WF_TRACKER_V1=0 (store에서 표를 만들지 않음). 삭제 없음, 결측은 NULL.
WF_SCHEMA = """
CREATE TABLE IF NOT EXISTS signal_events (
  signal_id TEXT PRIMARY KEY,
  source_channel TEXT NOT NULL,
  ticker TEXT NOT NULL,
  market TEXT NOT NULL CHECK (market IN ('KR_STOCK','KR_ETF','OVERSEAS')),
  strategy_tag TEXT NOT NULL,
  signal_date_t TEXT NOT NULL,
  entry_date_t1 TEXT NOT NULL,
  entry_open_t1 TEXT,
  stop_loss_price TEXT,
  wf_split TEXT NOT NULL CHECK (wf_split IN ('IS','OOS')),
  data_as_of TEXT NOT NULL,
  CHECK (entry_date_t1 > signal_date_t)
);
CREATE TABLE IF NOT EXISTS signal_outcomes (
  signal_id TEXT NOT NULL,
  horizon_days INTEGER NOT NULL CHECK (horizon_days IN (5, 20, 60)),
  exit_date TEXT,
  exit_price TEXT,
  gross_ret TEXT,
  net_ret TEXT,
  max_drawdown TEXT,
  hit_flag INTEGER CHECK (hit_flag IN (0, 1)),
  status TEXT NOT NULL CHECK (status IN ('PENDING','OK','MISSING','STALE')),
  PRIMARY KEY (signal_id, horizon_days),
  FOREIGN KEY (signal_id) REFERENCES signal_events(signal_id)
);
"""


def ensure_wf_schema(conn) -> bool:
    """WF_TRACKER_V1이 꺼져 있으면 만들지 않는다. 만들었으면 True."""
    if os.getenv("WF_TRACKER_V1", "1") != "1":
        return False
    conn.executescript(WF_SCHEMA)
    return True


def store(rows: list[dict], per: dict, meta: dict, ts: str, dry_run: bool = False) -> int:
    """한 회차를 누적 저장. ts 는 이번 회차 생성 시각(meta2['generated_at'])."""
    conn = sqlite3.connect(str(EXT_DB), timeout=10)
    try:
        conn.executescript(SCHEMA)
        ensure_wf_schema(conn)
        unverified = sum(1 for r in rows if r["status"] == "미확인")
        cur = conn.execute(
            "INSERT INTO runs(ts, windows, base_generated_at, records_in, rows_out, unverified_m, dry_run)"
            " VALUES(?,?,?,?,?,?,?)",
            (
                ts,
                ",".join(str(w) for w in WINDOWS),
                meta.get("base_generated_at"),
                int(meta.get("records_in") or 0),
                len(rows),
                unverified,
                1 if dry_run else 0,
            ),
        )
        run_id = int(cur.lastrowid)
        conn.executemany(
            "INSERT INTO ext_rows(run_id, channel, ticker, mentioned_at, base_date, direction,"
            " window, target_date, status, pct, mdd, base_close, target_close, price_source, note)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                (run_id, r["channel"], r["ticker"], r["mentioned_at"], r["base_date"],
                 r["direction"], int(r["window"]), r["target_date"], r["status"], r["pct"],
                 r["mdd"], r["base_close"], r["target_close"], r["price_source"], r["note"])
                for r in rows
            ],
        )
        conn.executemany(
            "INSERT INTO channel_stats(run_id, channel, window, n, hit, miss, unverified_m,"
            " pending, no_direction, accuracy_pct, mdd_avg, mdd_worst)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                (run_id, label, int(w), c["n"], c["hit"], c["miss"], c["unverified"],
                 c["pending"], c["no_direction"], c["accuracy_pct"], c.get("mdd_avg"),
                 c.get("mdd_worst"))
                for label, ch in per.items() for w, c in ((int(k), v) for k, v in ch.items())
            ],
        )
        conn.commit()
        return run_id
    finally:
        conn.close()


def selftest() -> int:
    if not EXT_DB.exists():
        print("저장분 없음:", EXT_DB)
        return 1
    conn = sqlite3.connect(f"file:{EXT_DB}?mode=ro", uri=True, timeout=15)
    try:
        errs: list[str] = []
        runs = conn.execute("SELECT run_id, rows_out, unverified_m FROM runs").fetchall()
        if not runs:
            errs.append("runs 비어 있음")
        for run_id, rows_out, unv in runs:
            got = conn.execute("SELECT COUNT(*) FROM ext_rows WHERE run_id=?", (run_id,)).fetchone()[0]
            if got != rows_out:
                errs.append(f"run {run_id}: ext_rows {got} != rows_out {rows_out}")
            got_unv = conn.execute(
                "SELECT COUNT(*) FROM ext_rows WHERE run_id=? AND status='미확인'", (run_id,)
            ).fetchone()[0]
            if got_unv != unv:
                errs.append(f"run {run_id}: 미확인 {got_unv} != {unv}")
            stat_n = conn.execute(
                "SELECT COALESCE(SUM(n),0) FROM channel_stats WHERE run_id=?", (run_id,)
            ).fetchone()[0]
            judged = conn.execute(
                "SELECT COUNT(*) FROM ext_rows WHERE run_id=? AND status IN ('적중','빗나감')", (run_id,)
            ).fetchone()[0]
            if stat_n != judged:
                errs.append(f"run {run_id}: channel_stats N합 {stat_n} != 판정 {judged}")
        if errs:
            print("검증 실패", len(errs))
            for e in errs[:10]:
                print(" -", e)
            return 1
        print(f"검증 통과: 회차 {len(runs)}건, ext_rows {conn.execute('SELECT COUNT(*) FROM ext_rows').fetchone()[0]}행")
        return 0
    finally:
        conn.close()


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="저장하지 않고 요약만 출력")
    ap.add_argument("--allow-network", action="store_true", help="prices.db 에 없을 때만 yfinance 조회")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        return selftest()

    if not flag_on() and not args.dry_run:
        print(f"{ENV_FLAG}=0 (기본 OFF) — 채점을 건너뜁니다. 켜려면 {ENV_FLAG}=1")
        return 0

    records, meta = load_records()
    rows, meta2 = score(records, allow_network=args.allow_network)
    per = aggregate(rows, meta["channels"])
    prop = proposals(per)
    summary = {
        "generated_at": meta2["generated_at"],
        "windows": list(WINDOWS),
        "records_in": meta["records_in"],
        "rows_out": len(rows),
        "unverified_m": sum(1 for r in rows if r["status"] == "미확인"),
        "channels": per,
        "proposals": prop,
        "base_generated_at": meta["base_generated_at"],
    }
    if args.json:
        print(json.dumps(summary, ensure_ascii=False, indent=1)[:6000])
        return 0

    if args.dry_run:
        print("드라이런(저장 안 함) — DB 를 쓰지 않았습니다.")
    else:
        run_id = store(rows, per, meta, meta2["generated_at"], dry_run=False)
        print(f"저장: run_id={run_id} → {EXT_DB}")
    print(f"레코드 {meta['records_in']}건 → 채점행 {len(rows)}행 · 미확인 M {summary['unverified_m']}")
    for label, ch in per.items():
        line = [f"  {label}:"]
        for w in WINDOWS:
            c = ch[str(w)]
            line.append(f"+{w}d {c['accuracy_pct']}%(N={c['n']},M={c['unverified']})")
        print(" ".join(line))
    print("주간 결재판 제안:")
    for p in prop:
        print("  -", p)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
