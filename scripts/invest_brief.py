#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""invest_brief.py — 투자앱 2/5: 아침 자산 브리핑 + 리스크 경보 (읽기 전용).

- 시각 창: 매일 08:00~08:59 KST 에만 돈다(그 밖은 조용히 종료). --force 로 창 무시(시험용).
- 입력: ~/invest/invest_state.json (1단계 산출물: summary·holdings·watch)
- 발송: n100-notify (ntfy jiwoo-alert). 새 타이머를 만들지 않고 기존 5분 유닛 훅에서 불린다.
- 중복 방지: ~/.hermes/runtime/state/invest_brief_state.json 에 그날 보냄 표시.
- 리스크: 보유 종목 일간 -5% 이하(관심종목 watch 의 change_pct 로 판단),
          단일 종목 비중 30% 초과(같은 심볼 여러 계좌 합산). 하루 최대 5건, 심볼+사유 하루 1회.

사용:
  python3 ~/.hermes/scripts/invest_brief.py            # 창 검사 후 발송
  python3 ~/.hermes/scripts/invest_brief.py --force    # 창 무시, 시험 문구([시험])로 발송
  python3 ~/.hermes/scripts/invest_brief.py --dry-run  # 발송 없이 문구만 출력
"""
import argparse
import json
import math
import os
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

STATE_IN = os.path.expanduser("~/invest/invest_state.json")
STATE_DIR = os.path.expanduser("~/.hermes/runtime/state")
STATE_OUT = os.path.join(STATE_DIR, "invest_brief_state.json")
DASH_DIR = os.path.expanduser("~/.hermes/services/runtime/dashboard")
MARKET_JSON = os.path.join(DASH_DIR, "invest_market.json")
NEWS_JSON = os.path.join(DASH_DIR, "invest_news.json")
NOTIFY = os.path.expanduser("~/.local/bin/n100-notify")
JOURNAL = os.path.expanduser("~/invest/invest_journal.py")  # 261218-04: 매일 자산 스냅샷 누적
KST = timezone(timedelta(hours=9))
MAX_ALERTS = 5
DAY_DROP = -5.0      # 일간 -5% 이하
WEIGHT_LIMIT = 30.0  # 단일 종목 30% 초과


def load_json(path, default=None):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def _num(v, default=0.0):
    # 261220-1745A: bool/NaN/inf/깨진 숫자는 브리핑·경보 값으로 쓰지 않는다
    if isinstance(v, bool):
        return default
    try:
        x = float(v)
    except Exception:
        return default
    return x if math.isfinite(x) else default


def won(n):
    try:
        return f"{int(round(float(n))):,}원"
    except Exception:
        return "-"



def record_snapshot(day):
    """261218-04: 오늘 자산 스냅샷 1건 누적(멱등). 하루 첫 추가 때만 거래일지도 갱신.
    새 타이머 없이 이 08:00 창 실행에 얹는다. 실패해도 아침 브리핑은 그대로 진행."""
    if not os.path.exists(JOURNAL):
        print("SNAPSHOT_NO_SCRIPT", JOURNAL)
        return False
    try:
        r = subprocess.run([sys.executable, JOURNAL, "--snapshot-only"],
                           capture_output=True, text=True, timeout=60)
        out = (r.stdout or "").strip()
        line = out.splitlines()[-1] if out else ""
        print("SNAPSHOT", r.returncode, line[:160])
        if r.returncode == 0 and '"status": "added"' in line:
            t = subprocess.run([sys.executable, JOURNAL, "--trades-only"],
                               capture_output=True, text=True, timeout=150)
            tout = (t.stdout or "").strip()
            tline = tout.splitlines()[-1] if tout else ""
            print("TRADES", t.returncode, tline[:160])
        return r.returncode == 0
    except Exception as e:  # noqa
        print("SNAPSHOT_ERR", str(e)[:120])
        return False

def _market_news_lines():
    """261219-F05: 08시 아침 브리핑에 시황(지수)과 뉴스 한두 줄을 덧붙인다. 읽기 전용 JSON만 읽는다."""
    out = []
    mk = load_json(MARKET_JSON)
    mk = mk if isinstance(mk, dict) else {}
    mkt = mk.get("market") if isinstance(mk.get("market"), dict) else {}
    parts = []
    indices = mkt.get("indices") if isinstance(mkt.get("indices"), list) else []
    for ix in [x for x in indices if isinstance(x, dict)][:2]:
        last = _num(ix.get("last"), None)
        chg = _num(ix.get("change_pct"), None)
        if last is None or chg is None:
            continue
        _nm = ix.get("name") if isinstance(ix.get("name"), str) and ix.get("name") else (ix.get("symbol") if isinstance(ix.get("symbol"), str) and ix.get("symbol") else "?")
        parts.append("%s %s (%+.2f%%)" % (_nm,
                     format(last, ",.2f"), chg))
    if parts:
        when = mkt.get("as_of_label") or mkt.get("session_date") or ""
        # 261220-1842A: 날짜표시 모양이 깨지면 표시만 빼고 브리핑은 살린다
        when = when if isinstance(when, str) else ""
        out.append("시황: " + " · ".join(parts) + ((" · " + when) if when else ""))
    nw = load_json(NEWS_JSON)
    nw = nw if isinstance(nw, dict) else {}
    items = [x for x in nw.get("my_news", []) if isinstance(x, dict)] if isinstance(nw.get("my_news"), list) else []
    pick = [x for x in items if x.get("verdict") == "send"] or items
    nlines = []
    for it in pick[:2]:
        raw_syms = it.get("symbols") if isinstance(it.get("symbols"), list) else []
        syms = ", ".join(v for s in raw_syms if isinstance(s, dict) for v in [s.get("name") if isinstance(s.get("name"), str) and s.get("name") else s.get("code")] if isinstance(v, str) and v)
        _title = it.get("title")
        t = _title.strip() if isinstance(_title, str) else ""
        if not t:
            continue
        nlines.append("- " + (("[" + syms + "] ") if syms else "") + t[:50])
    if nlines:
        out.append("뉴스:")
        out.extend(nlines)
    return out


def build_lines(state, day, test_tag):
    """브리핑 본문 + 리스크 목록을 만든다."""
    s = state.get("summary") if isinstance(state, dict) and isinstance(state.get("summary"), dict) else {}
    total = _num(s.get("total_value"))
    buy = _num(s.get("total_buy"))
    pl = _num(s.get("pl"))
    pct = _num(s.get("pl_pct"))
    lines = []
    head = "[시험] " if test_tag else ""
    lines.append(f"{head}아침 자산 브리핑 · {day}")
    lines.append(f"총자산 {won(total)} · 총매입 {won(buy)} · 평가손익 {won(pl)} ({pct:+.2f}%)")

    raw_holds = state.get("holdings") if isinstance(state, dict) else []
    holds = [h for h in raw_holds if isinstance(h, dict)] if isinstance(raw_holds, list) else []
    if holds:
        hs = sorted(holds, key=lambda h: _num(h.get("rate")))
        low = hs[:3]
        high = list(reversed(hs[-3:]))
        lines.append("하위 종목: " + ", ".join(
            f"{h.get('name','?')} {_num(h.get('rate'))*100:+.1f}%" for h in low))
        lines.append("상위 종목: " + ", ".join(
            f"{h.get('name','?')} {_num(h.get('rate'))*100:+.1f}%" for h in high))

    # 일간 등락: state 의 watch.change_pct 는 30일 변화율(비율)이라 일간으로 못 쓴다.
    # watch 의 candles(최근 30개 종가) 마지막 두 개로 하루 전 대비를 계산한다.
    raw_watch = state.get("watch") if isinstance(state, dict) else []
    watch = {str(w.get("symbol", "")).upper(): w for w in raw_watch if isinstance(w, dict)} if isinstance(raw_watch, list) else {}

    def day_change(w):
        c = w.get("candles") if isinstance(w.get("candles"), list) else []
        if len(c) >= 2:
            prev = _num(c[-2], None)
            cur = _num(c[-1], None)
            # 261220-1842A: 음수·0 종가는 가짜 급락 경보를 만들지 않는다
            if prev is not None and prev > 0 and cur is not None and cur > 0:
                result = (cur - prev) / prev * 100.0
                return result if math.isfinite(result) else None
        return None

    alerts = []
    # 1) 일간 -5% 이하 (보유 종목 중 watch 에 시세가 있는 것만 계산 가능)
    for h in holds:
        sym = str(h.get("symbol", "")).upper().split(".")[0]
        w = watch.get(sym)
        if not w:
            continue
        cp = day_change(w)
        if cp is None:
            continue
        if cp <= DAY_DROP:
            alerts.append((f"{sym}", "day_drop", f"{h.get('name','?')} 하루 {cp:+.1f}% (일간 -5% 이하)"))
    # 2) 단일 종목 비중 30% 초과 (같은 심볼 여러 계좌 합산)
    if total > 0:
        agg = {}
        names = {}
        for h in holds:
            sym = str(h.get("symbol", "")).upper().split(".")[0]
            agg[sym] = agg.get(sym, 0.0) + _num(h.get("value_krw"))
            names[sym] = h.get("name") or sym
        for sym, v in sorted(agg.items(), key=lambda kv: -kv[1]):
            w = v / total * 100.0
            if w > WEIGHT_LIMIT:
                alerts.append((sym, "weight", f"{names[sym]} 비중 {w:.1f}% (30% 초과)"))
    extra = _market_news_lines()
    if extra:
        lines.append("")
        lines.extend(extra)
    lines.append("※ 조회 전용 · 주문·매매는 하지 않아요")
    return lines, alerts


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="시각 창 무시(시험 발송, [시험] 표시)")
    ap.add_argument("--dry-run", action="store_true", help="발송하지 않고 출력만")
    a = ap.parse_args()

    now = datetime.now(KST)
    if not a.force and now.hour != 8:
        return 0  # 시각 창 밖: 조용히 종료

    day = now.strftime("%Y-%m-%d")
    state = load_json(STATE_IN)
    if not isinstance(state, dict) or not state:
        print("NO_STATE", STATE_IN)
        return 1
    # 부분 자료(총자산 없음·0, 보유 없음)로 0원 브리핑을 보내고 그날 보낸 것으로
    # 기록하면 진짜 브리핑이 막힌다. 발송·기록·스냅샷 없이 실패로 알린다.
    summary = state.get("summary")
    holds = state.get("holdings")
    total_value = _num(summary.get("total_value")) if isinstance(summary, dict) else 0
    if not isinstance(summary, dict) or total_value <= 0 or not isinstance(holds, list) or not holds:
        print("PARTIAL_STATE", STATE_IN, "total", total_value, "holdings", len(holds) if isinstance(holds, list) else holds)
        return 1
    # 중복방지 파일이 있는데 깨졌으면 빈 상태로 보고 덮지 않는다(같은 날 재발송 방지).
    if os.path.exists(STATE_OUT):
        st = load_json(STATE_OUT)
        if not isinstance(st, dict):
            print("BROKEN_BRIEF_STATE", STATE_OUT)
            return 1
    else:
        st = {}
    # 261218-04: 08시 창에서 오늘 자산 스냅샷 1건 누적(+처음 추가된 날은 거래일지도 갱신). 멱등.
    if not a.force and not a.dry_run:
        record_snapshot(day)

    if not a.force and st.get("brief_date") == day:
        print("SKIP_ALREADY_SENT", day)
        return 0

    lines, alerts = build_lines(state, day, a.force)

    # 리스크 알림: 하루 최대 5건, 심볼+사유 하루 1회
    sent_risks = st.get("risks") if st.get("risk_date") == day else {}
    if not isinstance(sent_risks, dict):
        sent_risks = {}
    risk_lines = []
    count = 0
    for sym, kind, text in alerts:
        key = f"{sym}:{kind}"
        if key in sent_risks:
            continue
        if count >= MAX_ALERTS:
            break
        risk_lines.append(text)
        sent_risks[key] = now.isoformat(timespec="seconds")
        count += 1

    body = "\n".join(lines)
    if risk_lines:
        body += "\n\n⚠️ 리스크 경보 " + str(len(risk_lines)) + "건\n" + "\n".join("- " + r for r in risk_lines)

    print(body)
    if a.dry_run:
        return 0

    try:
        import ntfy_core_push
        if ntfy_core_push.is_night_quiet():
            print("SKIP_NIGHT_QUIET")
            return 0
    except Exception:
        pass

    title = ("[시험] " if a.force else "") + "아침 자산 브리핑"
    r = subprocess.run([NOTIFY, title, body], capture_output=True, text=True, timeout=20)
    print("NOTIFY", r.returncode, (r.stdout or "").strip()[:80])
    if r.returncode != 0:
        return 1

    if not a.force:
        save_json(STATE_OUT, {
            "brief_date": day,
            "brief_at": now.isoformat(timespec="seconds"),
            "risk_date": day if risk_lines else st.get("risk_date", ""),
            "risks": sent_risks,
        })
    return 0


if __name__ == "__main__":
    sys.exit(main())
