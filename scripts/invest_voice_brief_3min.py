#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""invest_voice_brief_3min.py — INVEST_BRIEFING_2026 아침 3분 투자 음성 브리핑 (0토큰 · READ_ONLY).

제미나이_함 INVEST_BRIEFING_2026_아침3분_음성브리핑_대본템플릿.md(대본 구조)에
실제 수집 데이터(코스피·나스닥·환율·금리·현대차 4중 신호)를 대입해 3분 내외 MP3를 만든다.

입력(모두 읽기 전용):
  - dashboard/invest_market.json            코스피·코스닥 지수 (없으면 확인 불가)
  - dashboard/invest_state.json             환율 usdkrw
  - dashboard/invest_yt100_tax_macro.json   미국 10년물 금리(macro.yield_curve.dgs10)
  - state/invest_entry_board.json           현대차 005380.KS 현재가·RSI·주간추세·신호
  - dashboard/invest_masters_signals.json   현대차 4중 신호등(big4)·종합 상태·점수

출력:
  - dashboard/static/audio/invest_voice_brief_2026_YYYYMMDD.mp3 + invest_voice_brief_2026.mp3(최신 사본)
  - dashboard/static/data/invest_voice_brief_2026.json (화면/검증용 매니페스트)
  - ~/.hermes/state/invest_voice_brief_2026_state.json

롤백: 환경변수 INVEST_VOICE_BRIEF_V1=0 → 아무것도 하지 않음.
사용: python3 ~/.hermes/scripts/invest_voice_brief_3min.py [--dry-run] [--no-tts] [--force]
      (08:40 국장 장전 브리핑 흐름의 invest_brief.py 08시 창에서 자동 호출)
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from decimal import Decimal, InvalidOperation
from pathlib import Path

HOME = Path.home()
HERMES = HOME / ".hermes"
DASH = HERMES / "services" / "runtime" / "dashboard"
STATE = HERMES / "state"
STATIC_AUDIO = DASH / "static" / "audio"
STATIC_DATA = DASH / "static" / "data"
TEMPLATE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함/INVEST_BRIEFING_2026_아침3분_음성브리핑_대본템플릿.md")
VOICE = "ko-KR-SunHiNeural"
KST = datetime.timezone(datetime.timedelta(hours=9))
ROLLBACK_FLAG = "INVEST_VOICE_BRIEF_V1=0"
WEEKDAY_KO = "월화수목금토일"

STATE_CN = {"GREEN": "녹색 우호", "YELLOW": "황색 중립", "RED": "적색 유의", "WAIT_DATA": "회색 확인 불가"}
TREND_KO = {"UP": "상승 추세", "DOWN": "하락 추세", "FLAT": "보합"}


def _load(path: Path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:
        return None


def _dec(v):
    if v is None or isinstance(v, bool):
        return None
    try:
        return Decimal(str(v))
    except (InvalidOperation, ValueError):
        return None


def _fmt_num(d):
    """천단위 쉼표 · 소수 2자리(정수면 생략) — 없으면 None."""
    if d is None:
        return None
    if d == d.to_integral_value():
        return format(d.quantize(Decimal("1")), ",f")
    return format(d.quantize(Decimal("0.01")), ",f")


def _fmt_pct(d):
    if d is None:
        return None
    return format(d.quantize(Decimal("0.01")), "f") + "퍼센트"


def _read_tts_configured():
    return (HERMES / "scripts" / "tts" / "voice_tts_utils.py").is_file()


def collect(today: datetime.datetime):
    """실제 수집값을 모은다. 없는 값은 None(확인 불가) — 0으로 채우지 않는다."""
    mk = _load(DASH / "invest_market.json") or {}
    st = _load(DASH / "invest_state.json") or {}
    yt = _load(DASH / "invest_yt100_tax_macro.json") or {}
    eb = _load(STATE / "invest_entry_board.json") or {}
    ms = _load(DASH / "invest_masters_signals.json") or {}

    idx = {}
    for it in (mk.get("market") or {}).get("indices") or []:
        idx[it.get("symbol")] = it
    kospi = idx.get("KOSPI") or {}
    kosdaq = idx.get("KOSDAQ") or {}
    nasdaq = idx.get("NASDAQ") or idx.get("IXIC") or {}

    d = {
        "date": today.strftime("%Y-%m-%d"),
        "date_ko": "%d월 %d일 %s요일" % (today.month, today.day, WEEKDAY_KO[today.weekday()]),
        "collected_at": today.strftime("%Y-%m-%d %H:%M") + " KST",
        "kospi": _fmt_num(_dec(kospi.get("last"))),
        "kospi_pct": _fmt_pct(_dec(kospi.get("change_pct"))),
        "kosdaq": _fmt_num(_dec(kosdaq.get("last"))),
        "nasdaq": _fmt_num(_dec(nasdaq.get("last"))),
        "nasdaq_pct": _fmt_pct(_dec(nasdaq.get("change_pct"))),
        "usdkrw": _fmt_num(_dec((st.get("fx") or {}).get("usdkrw"))),
        "fx_as_of": str(st.get("updated") or "")[:16].replace("T", " "),
        "market_note": str((mk.get("market") or {}).get("delay_note") or ""),
        "market_status": str((mk.get("market") or {}).get("status") or ""),
    }

    yc = ((yt.get("macro") or {}).get("yield_curve") or {})
    d["us10y"] = _fmt_pct(_dec(yc.get("dgs10")))
    d["us10y_as_of"] = str(yc.get("date") or "")
    d["us2y"] = _fmt_pct(_dec(yc.get("dgs2")))
    d["bok_rate"] = None  # 이 N100 자료에는 한국은행 기준금리 실측 소스가 없다 → 확인 불가

    # 현대차
    h = None
    for s in eb.get("symbols") or []:
        if str(s.get("sym", "")).startswith("005380"):
            h = s
            break
    d["h_price"] = _fmt_num(_dec((h or {}).get("price")))
    d["h_rsi"] = _fmt_num(_dec((h or {}).get("rsi")))
    d["h_trend"] = TREND_KO.get(str((h or {}).get("weekly_trend") or ""), None)
    d["h_signals"] = [str(x) for x in ((h or {}).get("signals") or []) if x]
    d["h_as_of"] = str(eb.get("ts") or "")[:16].replace("T", " ")

    hs = None
    for s in ms.get("symbols") or []:
        if str(s.get("ticker", "")).startswith("005380"):
            hs = s
            break
    summ = (hs or {}).get("summary") or {}
    big4 = {b.get("id"): b for b in (summ.get("big4") or [])}
    d["h_final_state"] = STATE_CN.get(str(summ.get("final_state") or ""), None)
    d["h_score"] = str(summ.get("score") or "") or None
    d["h_label"] = summ.get("label")
    d["h_ema"] = STATE_CN.get(str((big4.get("ema") or {}).get("state") or ""), None)
    d["h_bb"] = STATE_CN.get(str((big4.get("bb") or {}).get("state") or ""), None)
    d["h_macro"] = STATE_CN.get(str((big4.get("macro") or {}).get("state") or ""), None)
    d["h_book"] = STATE_CN.get(str((big4.get("book") or {}).get("state") or ""), None)
    d["masters_as_of"] = str(ms.get("data_as_of") or "")

    d["missing"] = []
    if not d["kospi"]:
        d["missing"].append("코스피 지수")
    if not d["nasdaq"]:
        d["missing"].append("나스닥 지수")
    if not d["bok_rate"]:
        d["missing"].append("한국은행 기준금리")
    if not d["h_final_state"]:
        d["missing"].append("현대차 종합 신호")
    return d


def build_script(d):
    """템플릿 4단 구성(도입 → 결론 → 이유 → 상세 → 복기/마무리)으로 구어체 대본을 만든다."""
    NA = "확인 불가"
    kospi_txt = (d["kospi"] + ("로 전일 대비 " + d["kospi_pct"] + " 움직였습니다" if d["kospi_pct"] else "")) if d["kospi"] else "확인 불가"
    nq_sentence = ("미국 나스닥 지수는 " + d["nasdaq"] + (" " + d["nasdaq_pct"] if d["nasdaq_pct"] else "") + "을 기록했습니다.") if d["nasdaq"] else "미국 나스닥 지수는 확인 불가입니다."
    fx_txt = d["usdkrw"] + "원" if d["usdkrw"] else "확인 불가"
    u10 = d["us10y"] or "확인 불가"
    bok = d["bok_rate"] or "확인 불가"
    price = d["h_price"] + "원" if d["h_price"] else "확인 불가"
    trend = d["h_trend"] or "회색 확인 불가"
    ema = d["h_ema"] or "회색 확인 불가"
    bb = d["h_bb"] or "회색 확인 불가"
    macro = d["h_macro"] or "회색 확인 불가"
    book = d["h_book"] or "회색 확인 불가"
    final_st = d["h_final_state"] or "회색 확인 불가"
    score = d["h_score"] or "확인 불가"
    label = d["h_label"] or "확인 불가"
    rsi = d["h_rsi"] or "확인 불가"

    warn = ""
    if d["missing"]:
        warn = "주의할 점으로, 현재 %s 데이터가 비어 있거나 수집되지 않아 임의로 0으로 채우지 않고 확인 불가로 비워 두었습니다." % "·".join(d["missing"])
    else:
        warn = "오늘 인용한 모든 지표는 최신 수집 기준이며, 지연이나 결측 항목은 없습니다."

    paras = []
    paras.append("좋은 아침입니다. %s %s 기준, 아침 3분 관찰 브리핑을 시작합니다. 오늘 브리핑은 기록과 점검만을 위한 읽기 전용 자료이며, 모든 판단은 직접 확인한 뒤 내려 주세요." % (d["date_ko"], d["collected_at"]))
    paras.append("먼저 결론부터 정리합니다. 오늘 전반적인 시장 관찰 신호는 종목별로 갈린 상태입니다. 관심 종목 현대차의 4중 신호등 종합은 %s %s점, %s로 기록됐습니다. 국내 대표 지수 흐름과 밤사이 해외 지수, 환율과 금리를 종합하면 관찰을 이어가며 확인이 필요한 구간입니다." % (final_st, score, label))
    paras.append("이유는 주요 지표 세 가지에서 확인됩니다. 첫째, 직전 마감 기준 코스피 지수는 %s입니다. %s 둘째, 원 달러 환율은 %s으로 수집됐습니다. 셋째, 미국 10년물 국채금리는 %s, 미국 2년물은 %s, 한국은행 기준금리는 %s입니다. %s" % (kospi_txt, nq_sentence, fx_txt, u10, d["us2y"] or NA, bok, warn))
    paras.append("다음은 관심 종목 상세 점검입니다. 먼저 현대차, 표준 티커 영영오삼팔공 점 케이에스입니다. 기준가는 %s, 추세 신호는 %s, 모멘텀 신호는 %s, 거시 환경 신호는 %s입니다. 4중 신호를 하나씩 보면, 이평선 마스터 %s, 볼밴 대가 %s, 거시 수호자 %s, 교과서 현자 %s입니다. 상대강도지수는 %s 수준으로 수집됐습니다." % (price, trend, ema, macro, ema, bb, macro, book, rsi))
    extra = ""
    if d["h_signals"]:
        _sig = [re.sub(r"[^\w\s가-힣]", "", s).strip() for s in d["h_signals"]]
        extra = " 오늘 감지된 신호는 " + ", ".join([s for s in _sig if s]) + "입니다."
    paras.append("추가 관찰 종목은 오늘 따로 없습니다." + extra)
    paras.append("복기 안내입니다. 오늘은 예정된 복기 대상이 없습니다. 수집 시각은 환율 %s, 현대차 시세 %s, 미국 금리 %s 기준입니다." % (d["fx_as_of"] or NA, d["h_as_of"] or NA, d["us10y_as_of"] or NA))
    paras.append("이상으로 아침 3분 관찰 브리핑을 마칩니다. 이 브리핑은 관찰과 기록 전용이며, 매수나 매도 지시가 아닙니다. 감사합니다.")
    text = "\n".join(paras)
    return text


def tts_make(text: str, out_mp3: Path):
    """무료 TTS: edge-tts(ko-KR-SunHiNeural) → gTTS 폴백. 성공 시 (engine, bytes)."""
    out_mp3.parent.mkdir(parents=True, exist_ok=True)
    engine = ""
    try:
        import asyncio
        import edge_tts
        asyncio.run(edge_tts.Communicate(text, VOICE).save(str(out_mp3)))
        if out_mp3.exists() and out_mp3.stat().st_size > 1024:
            engine = "edge-tts"
    except Exception:
        engine = ""
    if not engine:
        try:
            from gtts import gTTS
            gTTS(text=text, lang="ko").save(str(out_mp3))
            if out_mp3.exists() and out_mp3.stat().st_size > 1024:
                engine = "gtts"
        except Exception:
            engine = ""
    return engine, (out_mp3.stat().st_size if out_mp3.exists() else 0)



def tts_make_edge_boundary(text: str, out_mp3: Path, out_json: Path):
    """edge-tts 로 합성하면서 WordBoundary 이벤트(단어별 offset/duration)를 JSON 으로 함께 저장한다.
    자막(ASS/SRT) 타임코드를 단어 경계로 맞출 때 쓴다. 실패하면 예외를 그대로 올린다."""
    import asyncio
    import edge_tts

    async def _run():
        comm = edge_tts.Communicate(text, VOICE, boundary="WordBoundary")
        events = []
        with open(out_mp3, "wb") as f:
            async for ch in comm.stream():
                if ch.get("type") == "audio":
                    f.write(ch.get("data") or b"")
                elif ch.get("type") == "WordBoundary":
                    events.append({
                        "offset_ms": round(float(ch.get("offset") or 0) / 1e6, 1),
                        "duration_ms": round(float(ch.get("duration") or 0) / 1e6, 1),
                        "text": ch.get("text") or "",
                    })
        out_json.write_text(json.dumps({"schema": "wordboundary.v1", "voice": VOICE, "chars": len(text),
                                        "events": events}, ensure_ascii=False, indent=1), encoding="utf-8")
        return events

    return asyncio.run(_run())

def ffprobe_seconds(path: Path):
    try:
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
                           capture_output=True, text=True, timeout=30)
        return round(float(r.stdout.strip()), 1)
    except Exception:
        return None


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="MP3·파일 저장 없이 대본만 출력")
    ap.add_argument("--no-tts", action="store_true", help="대본·매니페스트만 쓰고 TTS 생략")
    ap.add_argument("--force", action="store_true", help="롤백 플래그 무시(시험용)")
    ap.add_argument("--word-boundary", action="store_true", help="edge-tts WordBoundary 이벤트를 JSON 으로 함께 저장(자막 타임코드)")
    a = ap.parse_args(argv)

    if not a.force and os.environ.get("INVEST_VOICE_BRIEF_V1", "1").strip() == "0":
        print("SKIP INVEST_VOICE_BRIEF_V1=0")
        return 0

    now = datetime.datetime.now(KST)
    d = collect(now)
    text = build_script(d)
    left = re.findall(r"\[[^\]]{1,40}\]", text)
    if left:
        print("PLACEHOLDER_LEFT", left[:5])
        return 2
    if a.dry_run:
        print(text)
        print("---CHARS", len(text))
        return 0

    day = now.strftime("%Y%m%d")
    STATIC_AUDIO.mkdir(parents=True, exist_ok=True)
    STATIC_DATA.mkdir(parents=True, exist_ok=True)
    mp3_day = STATIC_AUDIO / ("invest_voice_brief_2026_%s.mp3" % day)
    mp3_latest = STATIC_AUDIO / "invest_voice_brief_2026.mp3"

    want_wb = bool(a.word_boundary) or os.environ.get("INVEST_VOICE_WORDBOUNDARY_V1", "0").strip() == "1"
    wb_path = STATIC_AUDIO / ("invest_voice_brief_2026_%s_wordboundary.json" % day)
    wb_n = 0
    engine, size = ("", 0)
    if not a.no_tts:
        if want_wb:
            try:
                wb_n = len(tts_make_edge_boundary(text, mp3_day, wb_path))
                if mp3_day.exists() and mp3_day.stat().st_size > 1024:
                    engine = "edge-tts"
                    size = mp3_day.stat().st_size
            except Exception:
                engine = ""
                wb_n = 0
            if not engine:
                engine, size = tts_make(text, mp3_day)
        else:
            engine, size = tts_make(text, mp3_day)
        if size <= 1024 and mp3_day.exists():
            size = mp3_day.stat().st_size
        if size > 1024:
            shutil.copy2(mp3_day, mp3_latest)
    secs = ffprobe_seconds(mp3_day) if mp3_day.exists() else None

    manifest = {
        "ok": True,
        "schema": "invest_voice_brief_2026.v1",
        "title": "%d월 %d일 아침 3분 투자 음성 브리핑" % (now.month, now.day),
        "date": d["date"],
        "generated_at": now.isoformat(timespec="seconds"),
        "text": text,
        "chars": len(text),
        "seconds": secs,
        "engine": engine or None,
        "voice": VOICE if engine == "edge-tts" else ("ko" if engine == "gtts" else None),
        "url": ("/static/audio/" + mp3_day.name) if size > 1024 else None,
        "url_latest": ("/static/audio/" + mp3_latest.name) if size > 1024 else None,
        "bytes": size,
        "word_boundary": ({"url": "/static/audio/" + wb_path.name, "events": wb_n} if (want_wb and wb_n) else None),
        "data": d,
        "missing": d["missing"],
        "read_only": True,
        "rollback": ROLLBACK_FLAG,
        "template": str(TEMPLATE),
        "template_sha256": (hashlib.sha256(TEMPLATE.read_bytes()).hexdigest() if TEMPLATE.is_file() else None),
        "decimal_source": "invest_market/invest_state/invest_yt100_tax_macro/invest_entry_board/invest_masters_signals",
    }
    mf = STATIC_DATA / "invest_voice_brief_2026.json"
    mf.write_text(json.dumps(manifest, ensure_ascii=False, indent=1), encoding="utf-8")
    st = STATE / "invest_voice_brief_2026_state.json"
    st.write_text(json.dumps({"date": d["date"], "generated_at": manifest["generated_at"], "bytes": size, "engine": engine,
                              "url": manifest["url"]}, ensure_ascii=False), encoding="utf-8")
    print("VOICE_BRIEF ok=%s chars=%d seconds=%s bytes=%d engine=%s manifest=%s" % (True, len(text), secs, size, engine or "-", mf))
    print("MISSING", d["missing"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
