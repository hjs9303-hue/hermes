"""261217-AX25 · VR 2주 사이클 리포트 자동 생성 · 지표 변화 요약 · NAS 저장.

- VR5 정본 엔진(libs.engines.value_rebalancing_v5.VR5Engine)과
  거시·시장 지표(routes.invest_macro)를 묶어 2주 사이클 복기 마크다운을 만든다.
- 순수 UTF-8 마크다운만 저장하며, 개인 계좌/보유 내역은 절대 넣지 않는다.
- 투자 판단(사라·팔라·목표가) 금지 문구 자동 검수(lint_no_judgment)를 통과한 문서만 저장한다.
- 확인 안 된 수치나 직전 비교 대상이 없으면 '미확인'으로 적고, 모든 숫자에 출처·기준일을 붙인다.
"""
from __future__ import annotations

import json
import os
import re
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
DEFAULT_NAS_DIR = Path("/mnt/nas_10tb/hermes/02_투자_자산/브리프")
DEFAULT_STATE_FILE = Path.home() / ".hermes" / "runtime" / "state" / "vr_cycle_snapshots.json"
CYCLE_DAYS = 14

# 투자 판단 금지어 목록 (사라·팔라·목표가 등)
FORBIDDEN_PATTERNS = (
    r"사라",
    r"팔라",
    r"매수\s*추천",
    r"매도\s*추천",
    r"강력\s*매수",
    r"강력\s*매도",
    r"목표가",
    r"적정\s*주가",
    r"지금\s*사야",
    r"지금\s*팔아야",
    r"추천\s*종목",
    r"비중\s*확대\s*권고",
    r"비중\s*축소\s*권고",
)
_FORBIDDEN_RE = re.compile("|".join(FORBIDDEN_PATTERNS))


def _nas_dir() -> Path:
    override = os.environ.get("VR_REPORT_NAS_DIR")
    return Path(override) if override else DEFAULT_NAS_DIR


def _state_file() -> Path:
    override = os.environ.get("VR_REPORT_STATE_FILE")
    return Path(override) if override else DEFAULT_STATE_FILE


def lint_no_judgment(text: str) -> dict:
    """투자 판단(사라·팔라·목표가) 문구가 들어갔는지 검사한다."""
    matches = _FORBIDDEN_RE.findall(text or "")
    unique = []
    for m in matches:
        s = m.strip()
        if s and s not in unique:
            unique.append(s)
    return {"ok": len(unique) == 0, "violations": unique}


def _load_state() -> dict:
    fp = _state_file()
    if not fp.is_file():
        return {"snapshots": [], "last_generated_at": None, "last_report_path": None}
    try:
        data = json.loads(fp.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("snapshots", [])
            return data
    except Exception:
        pass
    return {"snapshots": [], "last_generated_at": None, "last_report_path": None}


def _save_state(state: dict) -> None:
    fp = _state_file()
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def _fmt_num(val, digits=2, prefix="", suffix="") -> str:
    if val is None or not isinstance(val, (int, float)):
        return "미확인"
    s = f"{val:,.{digits}f}"
    return f"{prefix}{s}{suffix}"


def _calc_delta(cur, prev, digits=2, prefix="", suffix=""):
    if cur is None or prev is None:
        return "미확인"
    if not isinstance(cur, (int, float)) or not isinstance(prev, (int, float)):
        return "미확인"
    diff = round(cur - prev, digits)
    sign = "+" if diff > 0 else ("-" if diff < 0 else "")
    adiff = abs(diff)
    if prev != 0:
        pct = round((cur / prev - 1.0) * 100.0, 2)
        psign = "+" if pct > 0 else ""
        return f"{sign}{prefix}{adiff:,.{digits}f}{suffix} ({psign}{pct:.2f}%)"
    return f"{sign}{prefix}{adiff:,.{digits}f}{suffix}"


def _series_2w_change(series, cur_val, digits=2, suffix=""):
    """시계열(series)에서 약 14일 전 값과 현재 값을 비교해 2주 변화를 계산한다."""
    if not isinstance(series, list) or len(series) < 2 or not isinstance(cur_val, (int, float)):
        return "미확인", "미확인"
    pts = [p for p in series if isinstance(p, dict) and isinstance(p.get("value"), (int, float)) and p.get("date")]
    if len(pts) < 2:
        return "미확인", "미확인"
    # 약 10거래일(14일) 전 지점 탐색 (없으면 가장 오래된 지점 사용)
    ref_idx = max(0, len(pts) - 11)
    ref = pts[ref_idx]
    delta_str = _calc_delta(cur_val, ref["value"], digits=digits, suffix=suffix)
    return delta_str, ref["date"]


def _compute_vr_snapshot(params: dict) -> dict:
    """VR5Engine을 호출해 현재 사이클 V·Pool·밴드 계산 결과를 구한다."""
    from routes.investment import _calc_vr5_payload

    query = {
        "v": [str(params.get("v", 10000))],
        "pool": [str(params.get("pool", 5000))],
        "g": [str(params.get("g", 10))],
        "deposit": [str(params.get("deposit", 500))],
        "band": [str(params.get("band", 15))],
        "pool_limit": [str(params.get("pool_limit", 50))],
        "mode": [str(params.get("mode", "거치식"))],
        "shares": [str(params.get("shares", 0))],
        "price": [str(params.get("price", 0))],
        "cur_value": [str(params.get("cur_value", params.get("v", 10000)))],
    }
    res = _calc_vr5_payload(query)
    if not res.get("ok"):
        raise ValueError(res.get("error") or "VR5 계산 실패")
    return {
        "symbol": str(params.get("symbol") or "TQQQ").upper(),
        "mode": res.get("mode", "거치식"),
        "V": res.get("V"),
        "V_next": res.get("V_next"),
        "P": res.get("P"),
        "new_P": res.get("new_P"),
        "G": res.get("G"),
        "deposit": res.get("deposit"),
        "band_pct": res.get("band_pct"),
        "pool_limit_pct": res.get("pool_limit_pct"),
        "upper": res.get("upper"),
        "lower": res.get("lower"),
        "current_value": res.get("current_value"),
        "next_cycle_V": res.get("next_cycle_V"),
        "action": res.get("action"),
        "trade_value": res.get("trade_value"),
        "engine": res.get("engine", "libs.engines.value_rebalancing_v5.VR5Engine"),
    }


def _collect_market_summary(macro_payload: dict | None = None, kr_payload: dict | None = None) -> list[dict]:
    """macro/kr_market 응답에서 출처·기준일·2주 변화가 포함된 지표 행을 추출한다."""
    if macro_payload is None or kr_payload is None:
        from routes import invest_macro
        if macro_payload is None:
            macro_payload = invest_macro.get_payload()
        if kr_payload is None:
            kr_payload = invest_macro.get_kr_payload()

    rows = []
    risk_items = ((macro_payload or {}).get("risk") or {}).get("items") or {}

    def _add_yahoo_item(label, item, unit="", digits=2):
        if not isinstance(item, dict) or item.get("value") is None:
            rows.append({
                "name": label, "value_str": "미확인", "change_2w": "미확인",
                "date": "미확인", "source": "미확인",
            })
            return
        val = item.get("value")
        chg_2w, ref_date = _series_2w_change(item.get("series"), val, digits=digits, suffix=unit)
        rows.append({
            "name": label,
            "value_str": _fmt_num(val, digits=digits, suffix=unit),
            "change_2w": f"{chg_2w} (기준 {ref_date} 대비)" if chg_2w != "미확인" else "미확인",
            "date": item.get("date") or "미확인",
            "source": item.get("source") or "Yahoo Finance",
        })

    _add_yahoo_item("S&P 500 (^GSPC)", risk_items.get("sp500"), "", 2)
    _add_yahoo_item("VIX 변동성 지수 (^VIX)", risk_items.get("vix"), "", 2)
    _add_yahoo_item("미국 10년물 국채금리 (^TNX)", risk_items.get("us10y"), "%", 2)
    _add_yahoo_item("금 선물 (GC=F)", risk_items.get("gold"), " USD", 2)
    _add_yahoo_item("WTI 원유 (CL=F)", risk_items.get("oil"), " USD", 2)

    fng = risk_items.get("fear_greed")
    if isinstance(fng, dict) and fng.get("value") is not None:
        rows.append({
            "name": "공포탐욕지수",
            "value_str": f"{fng['value']} ({fng.get('label_ko') or '미확인'})",
            "change_2w": "미확인 (당일 지수만 제공)",
            "date": fng.get("date") or "미확인",
            "source": fng.get("source") or "Alternative.me",
        })
    else:
        rows.append({
            "name": "공포탐욕지수", "value_str": "미확인", "change_2w": "미확인",
            "date": "미확인", "source": "미확인",
        })

    fx_live = ((macro_payload or {}).get("fx") or {}).get("live") or {}
    if isinstance(fx_live, dict) and fx_live.get("value") is not None:
        chg_2w, ref_date = _series_2w_change(fx_live.get("series"), fx_live.get("value"), digits=2, suffix="원")
        rows.append({
            "name": "원/달러 환율 (USD/KRW)",
            "value_str": _fmt_num(fx_live.get("value"), digits=2, suffix="원"),
            "change_2w": f"{chg_2w} (기준 {ref_date} 대비)" if chg_2w != "미확인" else "미확인",
            "date": fx_live.get("date") or "미확인",
            "source": fx_live.get("source") or "Frankfurter (ECB)",
        })
    else:
        rows.append({
            "name": "원/달러 환율 (USD/KRW)", "value_str": "미확인", "change_2w": "미확인",
            "date": "미확인", "source": "미확인",
        })

    kr_items = (kr_payload or {}).get("items") or {}
    for key, label in (("kospi", "코스피 (^KS11)"), ("kosdaq", "코스닥 (^KQ11)"), ("samsung", "삼성전자 (005930.KS)")):
        it = kr_items.get(key)
        if isinstance(it, dict) and it.get("ok") and it.get("value") is not None:
            digits = int(it.get("digits") or 0)
            unit = "원" if it.get("unit") == "원" else "pt"
            chg_2w, ref_date = _series_2w_change(it.get("series"), it.get("value"), digits=digits, suffix=unit)
            dd = it.get("drawdown_pct")
            dd_str = f", 52주 고점 대비 {dd:+.2f}%" if isinstance(dd, (int, float)) else ""
            rows.append({
                "name": label,
                "value_str": _fmt_num(it.get("value"), digits=digits, suffix=unit) + dd_str,
                "change_2w": f"{chg_2w} (기준 {ref_date} 대비)" if chg_2w != "미확인" else "미확인",
                "date": it.get("date") or "미확인",
                "source": it.get("source") or "Yahoo Finance",
            })
        else:
            rows.append({
                "name": label, "value_str": "미확인", "change_2w": "미확인",
                "date": "미확인", "source": "미확인",
            })

    return rows


def _band_position_text(vr: dict) -> str:
    act = vr.get("action")
    if act == "SELL":
        return "현재 평가금이 밴드 상단 위에 위치 (규칙상 상단 리밸런싱 구간)"
    if act == "BUY":
        return "현재 평가금이 밴드 하단 아래에 위치 (규칙상 하단 리밸런싱 구간)"
    return "현재 평가금이 상단·하단 밴드 안에 위치 (규칙상 유지 구간)"


def render_markdown(now_dt: datetime, vr: dict, prev_snap: dict | None, market_rows: list[dict]) -> str:
    date_str = now_dt.strftime("%Y-%m-%d")
    ts_str = now_dt.isoformat(timespec="seconds")

    prev_date = prev_snap.get("date", "미확인") if prev_snap else "미확인"
    prev_v = prev_snap.get("V") if prev_snap else None
    prev_p = prev_snap.get("P") if prev_snap else None

    v_delta = _calc_delta(vr.get("V"), prev_v, digits=2, prefix="$")
    p_delta = _calc_delta(vr.get("P"), prev_p, digits=2, prefix="$")
    total_cur = (vr.get("V") or 0) + (vr.get("P") or 0)
    total_prev = (prev_v + prev_p) if (isinstance(prev_v, (int, float)) and isinstance(prev_p, (int, float))) else None
    total_delta = _calc_delta(total_cur, total_prev, digits=2, prefix="$")

    lines = [
        f"# VR 2주 사이클 지표 복기 리포트 ({date_str})",
        "",
        f"- 생성 시각: {ts_str}",
        f"- 사이클 주기: {CYCLE_DAYS}일 (2주 단위 자동 복기)",
        f"- 대상 종목·운용 방식: {vr.get('symbol', 'TQQQ')} · {vr.get('mode', '거치식')}",
        "- 안내: 이 문서는 정보 복기 전용이며 매매 권유나 향후 가격 예측을 포함하지 않습니다.",
        "",
        "## 1. V · Pool 변화 요약",
        "",
        f"- 계산 출처: `{vr.get('engine')}` (기준일: {date_str})",
        f"- 직전 비교 기준일: {prev_date}",
        f"- 현재 V (목표 평가금): {_fmt_num(vr.get('V'), 2, '$')} · 직전 대비 변화: {v_delta}",
        f"- 현재 Pool (대기 현금): {_fmt_num(vr.get('P'), 2, '$')} · 직전 대비 변화: {p_delta}",
        f"- V + Pool 합계: {_fmt_num(total_cur, 2, '$')} · 직전 대비 변화: {total_delta}",
        f"- 다음 사이클 V (V_next): {_fmt_num(vr.get('V_next'), 2, '$')} · 다다음 예상 V: {_fmt_num(vr.get('next_cycle_V'), 2, '$')}",
        f"- 밴드 범위 (±{_fmt_num(vr.get('band_pct'), 1, '', '%')}, Pool 한도 {_fmt_num(vr.get('pool_limit_pct'), 1, '', '%')}): 하단 {_fmt_num(vr.get('lower'), 2, '$')} ~ 상단 {_fmt_num(vr.get('upper'), 2, '$')}",
        f"- 현재 평가금: {_fmt_num(vr.get('current_value'), 2, '$')} → {_band_position_text(vr)}",
        "",
        "## 2. 시장 · 거시 지표 변화 요약",
        "",
    ]

    for row in market_rows:
        lines.append(
            f"- {row['name']}: {row['value_str']} | 2주 변화: {row['change_2w']} | 기준일: {row['date']} | 출처: {row['source']}"
        )

    lines.extend([
        "",
        "## 3. 검수 및 참고 기준",
        "",
        "- 숫자 표기 원칙: 모든 수치는 출처·기준일과 함께 기록하며, 조회·비교 불가 항목은 미확인으로 표기함.",
        "- 개인 계좌·보유 수량 등 민감 정보는 리포트에 포함하지 않음.",
        "- 금지 문구 검수: 매매 권유·추천·가격 예측 표현 제외 확인 완료.",
        "",
    ])
    return "\n".join(lines)


def generate_report(params: dict | None = None, macro_payload: dict | None = None,
                    kr_payload: dict | None = None, save_nas: bool = True) -> dict:
    """VR 2주 사이클 리포트 1건을 생성하고 판단 문구 검수 후 NAS에 저장한다."""
    now_dt = datetime.now(KST)
    date_str = now_dt.strftime("%Y-%m-%d")
    state = _load_state()
    snapshots = state.get("snapshots") or []
    prev_snap = snapshots[-1] if snapshots else None

    vr = _compute_vr_snapshot(params or {})
    market_rows = _collect_market_summary(macro_payload=macro_payload, kr_payload=kr_payload)
    md_text = render_markdown(now_dt, vr, prev_snap, market_rows)

    lint = lint_no_judgment(md_text)
    if not lint["ok"]:
        raise ValueError("판단 금지 문구가 포함되어 저장을 중단했어요: " + ", ".join(lint["violations"]))

    out_dir = _nas_dir()
    out_path = out_dir / f"{date_str}_VR_2주사이클_리포트.md"
    size_bytes = len(md_text.encode("utf-8"))

    if save_nas:
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path.write_text(md_text, encoding="utf-8")
        snap_entry = {
            "date": date_str,
            "generated_at": now_dt.isoformat(timespec="seconds"),
            "symbol": vr["symbol"],
            "mode": vr["mode"],
            "V": vr["V"],
            "P": vr["P"],
            "V_next": vr["V_next"],
            "upper": vr["upper"],
            "lower": vr["lower"],
            "report_path": str(out_path),
            "bytes": size_bytes,
        }
        snapshots.append(snap_entry)
        state["snapshots"] = snapshots[-26:]
        state["last_generated_at"] = now_dt.isoformat(timespec="seconds")
        state["last_report_path"] = str(out_path)
        _save_state(state)

    return {
        "ok": True,
        "date": date_str,
        "generated_at": now_dt.isoformat(timespec="seconds"),
        "report_path": str(out_path),
        "bytes": size_bytes,
        "lint": lint,
        "vr": vr,
        "prev_snapshot": prev_snap,
        "market_count": len(market_rows),
        "market_rows": market_rows,
        "markdown": md_text,
    }


def list_reports(limit: int = 10) -> list[dict]:
    out_dir = _nas_dir()
    if not out_dir.is_dir():
        return []
    files = sorted(out_dir.glob("*_VR_2주사이클_리포트.md"), key=lambda p: p.name, reverse=True)
    items = []
    for p in files[:limit]:
        try:
            st = p.stat()
            items.append({
                "name": p.name,
                "path": str(p),
                "bytes": st.st_size,
                "mtime": datetime.fromtimestamp(st.st_mtime, KST).isoformat(timespec="seconds"),
            })
        except OSError:
            continue
    return items


def ensure_biweekly_report() -> dict | None:
    """마지막 생성일로부터 14일 이상 지났거나 리포트가 0건이면 자동 생성한다."""
    state = _load_state()
    last_ts = state.get("last_generated_at")
    reports = list_reports(limit=1)
    should_run = False
    if not reports or not last_ts:
        should_run = True
    else:
        try:
            last_dt = datetime.fromisoformat(last_ts)
            if (datetime.now(KST) - last_dt).total_seconds() >= CYCLE_DAYS * 86400:
                should_run = True
        except Exception:
            should_run = True
    if not should_run:
        return None
    return generate_report(save_nas=True)


def get_status_payload(auto_check: bool = False) -> dict:
    auto_generated = None
    auto_error = None
    if auto_check:
        try:
            res = ensure_biweekly_report()
            if res:
                auto_generated = res.get("report_path")
        except Exception as exc:  # noqa: BLE001
            auto_error = str(exc)[:140]

    reports = list_reports(limit=10)
    latest_md = ""
    latest_lint = {"ok": True, "violations": []}
    if reports:
        try:
            latest_md = Path(reports[0]["path"]).read_text(encoding="utf-8")
            latest_lint = lint_no_judgment(latest_md)
        except OSError:
            latest_md = ""
    state = _load_state()
    return {
        "ok": True,
        "cycle_days": CYCLE_DAYS,
        "nas_dir": str(_nas_dir()),
        "reports": reports,
        "latest": reports[0] if reports else None,
        "latest_markdown": latest_md,
        "latest_lint": latest_lint,
        "last_generated_at": state.get("last_generated_at"),
        "snapshots_count": len(state.get("snapshots") or []),
        "auto_generated": auto_generated,
        "auto_error": auto_error,
    }


if __name__ == "__main__":
    import argparse
    ap = argparse.ArgumentParser(description="VR 2주 사이클 리포트 생성")
    ap.add_argument("--auto", action="store_true", help="14일 경과 시에만 자동 생성")
    ap.add_argument("--v", type=float, default=10000.0)
    ap.add_argument("--pool", type=float, default=5000.0)
    ap.add_argument("--g", type=float, default=10.0)
    ap.add_argument("--deposit", type=float, default=500.0)
    ap.add_argument("--band", type=float, default=15.0)
    ap.add_argument("--pool-limit", type=float, default=50.0)
    ap.add_argument("--mode", default="거치식")
    ap.add_argument("--symbol", default="TQQQ")
    args = ap.parse_args()
    if args.auto:
        out = get_status_payload(auto_check=True)
    else:
        out = generate_report({
            "v": args.v, "pool": args.pool, "g": args.g,
            "deposit": args.deposit, "band": args.band,
            "pool_limit": args.pool_limit, "mode": args.mode, "symbol": args.symbol,
        })
    print(json.dumps({k: v for k, v in out.items() if k != "markdown"}, ensure_ascii=False, indent=2))
