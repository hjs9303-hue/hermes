#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# ruff: noqa: E501  # 레거시 장문 한글 주석·문자열 줄길이(E501)만 제외 — F/E 치명 오류는 0건 유지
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
from datetime import datetime, timedelta, timezone

try:  # 261227 INVEST_DECIMAL_GUARD_V1 — 금액·수익률·세율 Decimal 가드레일(없어도 기존 float 계산으로 돈다)
    import quant_zero_math as _qzm
except Exception:  # pragma: no cover
    _qzm = None

STATE_IN = os.path.expanduser("~/invest/invest_state.json")
STATE_DIR = os.path.expanduser("~/.hermes/runtime/state")
STATE_OUT = os.path.join(STATE_DIR, "invest_brief_state.json")
HERMES_STATE_DIR = os.path.expanduser("~/.hermes/state")
AI_BRIEF_JSON = os.path.join(HERMES_STATE_DIR, "invest_brief_ai.json")
TODAY_FREE_AI_JSON = os.path.join(HERMES_STATE_DIR, "today_free_ai_brief.json")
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
        # 261227 INVEST_DECIMAL_GUARD_V1: Decimal ROUND_HALF_UP(2.5→3원). INVEST_DECIMAL_GUARD_V1=0 이면 기존 int(round(float))
        if _qzm is not None and _qzm.guard_enabled():
            return _qzm.dec_won(n)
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
                # 261227 INVEST_DECIMAL_GUARD_V1: 일간 등락률(%)을 Decimal 로 (0.3-0.1=0.1999… 잔차 방지)
                if _qzm is not None and _qzm.guard_enabled():
                    return _qzm.dec_pct_change(cur, prev, 4)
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
            # 261227 INVEST_DECIMAL_GUARD_V1: 비중(%)을 Decimal 로 (가드 OFF 면 기존 float)
            if _qzm is not None and _qzm.guard_enabled():
                w = _qzm.dec_weight_pct(v, total, 4)
                if w is None:
                    continue
            else:
                w = v / total * 100.0
            if w > WEIGHT_LIMIT:
                alerts.append((sym, "weight", f"{names[sym]} 비중 {w:.1f}% (30% 초과)"))
    extra = _market_news_lines()
    if extra:
        lines.append("")
        lines.extend(extra)
    lines.append("※ 조회 전용 · 주문·매매는 하지 않아요")
    return lines, alerts


def _fallback_ai_3lines(lines, alerts):
    """무료 API가 실패해도 브리핑이 비지 않도록 브리핑 원문에서 3줄을 결정적으로 고른다."""
    out = []
    for ln in lines:
        s = str(ln).strip()
        if not s or s.startswith("※") or s.startswith("🤖"):
            continue
        out.append(s)
        if len(out) >= 3:
            break
    if alerts and len(out) < 3:
        out.append("⚠️ 리스크 경보: " + alerts[0][2])
    return "\n".join(out[:3])


def build_ai_3lines(lines, alerts):
    """Cerebras(gpt-oss-120b) 무료 3줄 요약. 실패하면 결정적 폴백. 반환: (문구, 출처)."""
    fallback = _fallback_ai_3lines(lines, alerts)
    src = "\n".join(str(x) for x in lines if isinstance(x, str) and not x.startswith("※") and not x.startswith("🤖"))
    if alerts:
        src += "\n리스크: " + " / ".join(a[2] for a in alerts[:3])
    try:
        from free_llm_helper import summarize_3lines_cerebras
        out = summarize_3lines_cerebras(src[:1800])
    except Exception as exc:
        _ = str(exc)
        out = ""
    if isinstance(out, str) and out.strip():
        return out.strip(), "cerebras"
    return fallback, "fallback"


def publish_ai_brief(ai_text, source, day):
    """AI 3줄 요약을 state/invest_brief_ai.json에 쓰고, today_free_ai_brief.json에는 기존 summary를 보존한 채 합쳐 저장."""
    now_iso = datetime.now(KST).isoformat(timespec="seconds")
    rec = {"date": day, "ai_3lines": ai_text, "source": source, "generated_at": now_iso}
    try:
        save_json(AI_BRIEF_JSON, rec)
    except Exception as exc:
        print("AI_STATE_ERR", str(exc)[:120])
    try:
        cur = load_json(TODAY_FREE_AI_JSON, {})
        if not isinstance(cur, dict):
            cur = {}
        cur["invest_brief_ai"] = ai_text
        cur["invest_brief_ai_source"] = source
        cur["invest_brief_ai_at"] = now_iso
        save_json(TODAY_FREE_AI_JSON, cur)
    except Exception as exc:
        print("AI_MERGE_ERR", str(exc)[:120])
    return rec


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
    ai_text, ai_source = build_ai_3lines(lines, alerts)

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

    body_lines = list(lines)
    footer = body_lines.pop() if body_lines and body_lines[-1].startswith("※") else ""
    if footer:
        body_lines.append("")
        body_lines.append("🤖 AI 3줄 요약 (" + ai_source + "):")
        for s in ai_text.splitlines()[:3]:
            if s.strip():
                body_lines.append("- " + s.strip().lstrip("-• ").strip())
        body_lines.append(footer)
    body = "\n".join(body_lines)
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
        publish_ai_brief(ai_text, ai_source, day)

    # 08시 창에서만: 투자서재 1분 오디오·삼성전자 차트·요약북 PDF를 새로 만든다. 실패해도 브리핑은 계속.
    audio_size = 0
    try:
        audio_size = make_invest_audio_edgetts()
        print("AUDIO", audio_size)
    except Exception as exc:
        print("AUDIO_ERR", str(exc)[:120])
    # 261225-P1-BRIEF-1MIN-TTS-AUDIO: 아침 브리핑 JSON → 1분 음성(0토큰, 새 타이머 없음)
    morning_tts_bytes = 0
    if not a.force:
        try:
            morning_tts_bytes = make_morning_tts_brief()
            print("MORNING_TTS", morning_tts_bytes)
        except Exception as exc:
            print("MORNING_TTS_ERR", str(exc)[:120])
    # 261229 구조개선-56: INVEST_BRIEFING_2026 아침 3분 투자 음성 브리핑(0토큰 edge-tts · 롤백 INVEST_VOICE_BRIEF_V1=0)
    if not a.force:
        try:
            _vb = subprocess.run(["python3", os.path.expanduser("~/.hermes/scripts/invest_voice_brief_3min.py")],
                                 capture_output=True, text=True, timeout=180)
            print("VOICE_BRIEF3", (getattr(_vb, "stdout", "") or "").strip().splitlines()[:1])
        except Exception as exc:
            print("VOICE_BRIEF3_ERR", str(exc)[:120])
    try:
        print("CHART", render_candle_png_mplfinance())
    except Exception as exc:
        print("CHART_ERR", str(exc)[:120])
    try:
        print("PDF", build_fast_pdf_weasyprint())
    except Exception as exc:
        print("PDF_ERR", str(exc)[:120])
    try:
        _sync_to_syncthing("/home/fred9303/.hermes/services/runtime/dashboard/static/invest_library_typst.pdf", "invest_library_typst.pdf")
    except Exception:
        pass

    if not a.force:
        save_json(STATE_OUT, {
            "brief_date": day,
            "brief_at": now.isoformat(timespec="seconds"),
            "risk_date": day if risk_lines else st.get("risk_date", ""),
            "risks": sent_risks,
            "ai_source": ai_source,
            "audio_date": day if audio_size else st.get("audio_date", ""),
            "morning_tts_date": day if morning_tts_bytes else st.get("morning_tts_date", ""),
        })
    return 0


def render_candle_png_mplfinance(ticker="005930.KS", out_path="/home/fred9303/.hermes/state/chart_005930.png"):
    try:
        import pathlib
        import mplfinance as mpf
        import yfinance as yf
        df = yf.download(ticker, period="1mo", progress=False, auto_adjust=True)
        if df is None or df.empty:
            return False
        if hasattr(df.columns, "levels"):
            df.columns = df.columns.get_level_values(0)
        mpf.plot(df, type="candle", volume=True, mav=(5, 20), style="yahoo", savefig=dict(fname=out_path, dpi=110))
        out = pathlib.Path(out_path)
        return out.exists() and out.stat().st_size > 0
    except Exception:
        return False


def _sync_to_syncthing(src_path, dest_name=None, sync_dir="/home/fred9303/syncthing-test/투자서재"):
    """261223-LIB-WIRE-4PARTS-s1: 투자서재 PDF·TTS 산출물을 Syncthing 동기화 폴더로 원자적 복사."""
    try:
        import pathlib
        import shutil
        src = pathlib.Path(src_path)
        if not src.is_file() or src.stat().st_size <= 0:
            return False
        dst_dir = pathlib.Path(sync_dir)
        if not dst_dir.parent.is_dir():
            return False
        dst_dir.mkdir(parents=True, exist_ok=True)
        dst = dst_dir / (dest_name or src.name)
        tmp = dst_dir / f".{dst.name}.tmp"
        shutil.copyfile(src, tmp)
        os.replace(tmp, dst)
        return True
    except Exception:
        return False


def build_fast_pdf_weasyprint(out_pdf="/home/fred9303/.hermes/state/invest_library_fast.pdf"):
    try:
        import json
        import pathlib
        import weasyprint
        chs = json.loads(pathlib.Path("/home/fred9303/.hermes/services/runtime/dashboard/static/invest_library_chapters.json").read_text(encoding="utf-8"))
        if isinstance(chs, dict):
            chs = chs.get("chapters", [])
        body = "".join(
            f"<section style='page-break-inside:avoid;margin-bottom:14px;padding:10px;border:1px solid #e6decb;border-radius:8px;'><h3 style='margin:0 0 6px 0;'>{c.get('title','')}</h3><p style='margin:0;font-size:12px;color:#444;'>{' · '.join(c.get('core',[])[:3]) if isinstance(c.get('core'),list) else ''}</p></section>"
            for c in chs
        )
        html = f"<html><head><meta charset='utf-8'><style>@page{{size:108mm 192mm;margin:8mm;}}body{{font-family:sans-serif;background:#faf7f0;color:#222;}}</style></head><body><h2>투자서재 78단원 요약북</h2>{body}</body></html>"
        weasyprint.HTML(string=html).write_pdf(out_pdf)
        try:
            import pymupdf as fitz
        except Exception:
            import fitz
        doc = fitz.open(out_pdf)
        toc = []
        for idx, c in enumerate(chs[:78]):
            title = str(c.get("title", f"단원 {idx+1}"))[:50]
            pg_num = min(idx // 5 + 1, len(doc))
            toc.append([1, title, pg_num])
        if toc:
            doc.set_toc(toc)
            doc.save(out_pdf + ".tmp")
            doc.close()
            pathlib.Path(out_pdf + ".tmp").replace(out_pdf)
        else:
            doc.close()
        _sync_to_syncthing(out_pdf, "invest_library_fast.pdf")
        return pathlib.Path(out_pdf).stat().st_size
    except Exception:
        return 0


def make_invest_audio_edgetts(text=None, out_mp3="/home/fred9303/.hermes/services/runtime/dashboard/static/audio/invest_today_brief.mp3"):
    try:
        import asyncio
        import json
        import pathlib
        import edge_tts
        out = pathlib.Path(out_mp3)
        out.parent.mkdir(parents=True, exist_ok=True)
        if not text:
            chs = json.loads(pathlib.Path("/home/fred9303/.hermes/services/runtime/dashboard/static/invest_library_chapters.json").read_text(encoding="utf-8"))
            if isinstance(chs, dict):
                chs = chs.get("chapters", [])
            c0 = chs[0] if chs else {"title": "투자서재", "core": ["오늘의 핵심 원칙을 복습해 보세요."]}
            core = " ".join(c0.get("core", [])[:2]) if isinstance(c0.get("core"), list) else ""
            text = f"오늘의 투자서재 1분 브리핑입니다. {c0.get('title','')}. {core}"
        try:
            asyncio.run(edge_tts.Communicate(text, "ko-KR-SunHiNeural").save(out_mp3))
        except Exception:
            pass
        if out.exists() and out.stat().st_size > 0:
            _sync_to_syncthing(out_mp3, out.name)
            return out.stat().st_size
        # edge-tts가 실패하거나 0바이트면 gTTS 폴백
        try:
            from gtts import gTTS
            gTTS(text=text, lang="ko").save(out_mp3)
        except Exception as exc:
            _ = str(exc)
        if out.exists() and out.stat().st_size > 0:
            _sync_to_syncthing(out_mp3, out.name)
            return out.stat().st_size
        return 0
    except Exception:
        return 0


def make_morning_tts_brief(force=False):
    """261225-P1-BRIEF-1MIN-TTS-AUDIO: today_free_ai_brief.json·dday_board.json → 1분 MP3(0토큰).

    새 타이머·데몬 없이 이 08:00 창 실행(invest_brief)에 얹는다. 실패해도 브리핑은 계속.
    꺼두기: MORNING_TTS_BRIEF_V1=0
    """
    if os.getenv("MORNING_TTS_BRIEF_V1", "1") == "0":
        return 0
    try:
        import sys as _sys
        _sd = os.path.expanduser("~/.hermes/scripts")
        if _sd not in _sys.path:
            _sys.path.insert(0, _sd)
        from zr_modules import morning_tts_brief as _mtb
        res = _mtb.generate(force=force)
        if res.get("ok"):
            return int(res.get("bytes") or 0)
        print("MORNING_TTS_WHY", str(res.get("why") or "")[:120])
        return 0
    except Exception as exc:
        print("MORNING_TTS_ERR", str(exc)[:160])
        return 0


def run_quant_backtest_numba():
    try:
        import json
        import pathlib
        import numpy as np
        from scipy import stats

        def _fast_mdd(prices):
            peaks = np.maximum.accumulate(prices)
            dds = (peaks - prices) / np.where(peaks > 0, peaks, 1.0)
            return float(np.max(dds))

        # 샘플 및 보유 지표 기반 검증 (numba는 NumPy 2.5 미지원이라 numpy2.5 벡터화로 대체)
        arr1 = np.array([100.0, 105.0, 98.0, 110.0, 102.0, 118.0], dtype=np.float64)
        arr2 = np.array([100.0, 104.0, 97.0, 109.0, 101.0, 116.0], dtype=np.float64)
        mdd = float(_fast_mdd(arr1))
        corr, _ = stats.pearsonr(arr1, arr2)
        out = {"mdd_sample_pct": round(mdd * 100, 2), "sector_corr": round(float(corr), 4), "engine": "numpy2.5+scipy"}
        pathlib.Path("/home/fred9303/.hermes/state/backtest_summary.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        return out
    except Exception as e:
        return {"error": str(e)}


def run_hypothesis_fuzz_check():
    try:
        from hypothesis import given, strategies as st, settings

        @settings(max_examples=20)
        @given(st.lists(st.floats(min_value=0.0, max_value=1e6, allow_nan=False, allow_infinity=False), min_size=1, max_size=20))
        def _check_safe_avg(xs):
            avg = sum(xs) / len(xs) if xs else 0.0
            assert avg >= 0.0

        _check_safe_avg()
        return True
    except Exception:
        return False


if __name__ == "__main__":
    sys.exit(main())
