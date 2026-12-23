#!/usr/bin/env python3
"""tg_contrarian_index.py — 공포탐욕지수 × 4대 채널 심리 역발상 지표 (261212-113)

시장 공포탐욕·VIX(기존 market_thermometer 정본 수집기 재사용)와
4대 텔레그램 채널의 최근 발언 톤(긍정/부정 낱말 빈도)을 합쳐
'역발상 매수 / 관망' 참고 지수 0~100 을 만든다.

원칙
- 지표를 못 받으면 50(중립)을 지어내지 않고 None + '미수집'으로 남긴다.
- 톤 점수는 실제 원장 문장의 낱말 빈도로만 계산하고, 근거 낱말 수를 함께 남긴다.
- 이 지수는 참고용이며 매매 지시가 아니다.

사용
  python3 ~/.hermes/scripts/investment/tg_contrarian_index.py
  python3 ~/.hermes/scripts/investment/tg_contrarian_index.py --days 7 --json
  python3 ~/.hermes/scripts/investment/tg_contrarian_index.py --selftest
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERMES = Path("/home/fred9303/.hermes")
sys.path.insert(0, str(HERMES / "scripts" / "investment"))
sys.path.insert(0, str(HERMES))

OUT_JSON = HERMES / "data" / "investment" / "tg_contrarian_index.json"
ENV_FILE = HERMES / "runtime" / "config" / "db5434.env"
KST = timezone(timedelta(hours=9))

CHANNELS: list[tuple[str, str]] = [
    ("자산제곱", "assets_x2"),
    ("지텐", "Ten_level"),
    ("차분남", "chavoonnam"),
    ("코봉", "cobong_edu"),
]

# 톤 낱말 — 실제 채널 문장에 쓰이는 말만 넣는다. 한 낱말이 양쪽에 겹치지 않게 한다.
BULL_WORDS = [
    "매수", "롱", "반등", "상승", "돌파", "신고가", "강세", "불장", "익절", "목표가 상향",
    "저점 매수", "분할매수", "물타기", "추매", "홀딩", "보유", "긍정", "기회", "저가 매수",
    "수급 개선", "실적 개선", "어닝 서프라이즈", "상방", "지지", "눌림목",
]
BEAR_WORDS = [
    "매도", "숏", "하락", "이탈", "신저가", "약세", "폭락", "손절", "경고", "리스크",
    "조정", "과열", "고점", "차익실현", "비중 축소", "현금 확보", "하방", "저항",
    "악재", "우려", "공포", "패닉", "디레버리징",
]

BULL_RE = re.compile("|".join(re.escape(w) for w in sorted(BULL_WORDS, key=len, reverse=True)))
BEAR_RE = re.compile("|".join(re.escape(w) for w in sorted(BEAR_WORDS, key=len, reverse=True)))

# 지수 구간 — 경계값을 명시해 화면과 계산이 같은 기준을 쓴다.
ZONES = [
    (0, 20, "극단적 탐욕", "채널이 들떠 있고 시장도 과열입니다. 추격 매수보다 비중 점검·익절 구간으로 봅니다."),
    (20, 40, "탐욕 우위", "낙관 쪽으로 기울었습니다. 신규 진입은 나눠서, 손절선은 먼저 정해 두는 편이 낫습니다."),
    (40, 60, "중립", "공포와 탐욕이 비슷합니다. 방향 베팅보다 계획한 단계만 지키는 구간입니다."),
    (60, 80, "공포 우위", "채널·시장 모두 위축됐습니다. 역발상 분할매수를 검토할 만한 구간입니다."),
    (80, 101, "극단적 공포", "항복 구간에 가깝습니다. 한 번에 들어가지 말고 단계별로만 접근합니다."),
]

# 시장 온도 → 공포 점수로 뒤집을 때 쓰는 VIX 구간 (market_thermometer 와 같은 12~35)
VIX_LOW, VIX_HIGH = 12.0, 35.0

W_FG, W_VIX, W_CH = 0.40, 0.30, 0.30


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
        host=env.get("DB_HOST", "127.0.0.1"), port=int(env.get("DB_PORT", 5432)),
        dbname=env.get("DB_NAME"), user=env.get("DB_USER"),
        password=env.get("DB_PASSWORD"), connect_timeout=5,
    )


def zone_of(score: float | None) -> dict:
    if score is None:
        return {"key": "미수집", "guide": "지표를 수집하지 못해 판단을 보류합니다.", "color": "#64748b"}
    for lo, hi, name, guide in ZONES:
        if lo <= score < hi:
            color = {"극단적 탐욕": "#f87171", "탐욕 우위": "#fbbf24",
                     "중립": "#94a3b8", "공포 우위": "#38bdf8", "극단적 공포": "#34d399"}[name]
            return {"key": name, "range": f"{lo}~{min(hi, 100)}", "guide": guide, "color": color}
    return {"key": "미수집", "guide": "지표를 수집하지 못해 판단을 보류했습니다.", "color": "#64748b"}


def channel_tone(days: int) -> tuple[list[dict], list[str]]:
    """채널별 최근 발언 톤. 긍정/부정 낱말 빈도로 -1..1 heat 를 만든다."""
    notes: list[str] = []
    out: list[dict] = []
    try:
        conn = _connect_pg()
    except Exception as exc:  # noqa: BLE001
        return [], [f"원장 연결 실패: {type(exc).__name__}: {str(exc)[:120]}"]
    if conn is None:
        return [], ["원장 연결 정보를 읽지 못했습니다(db5434.env)."]
    try:
        cur = conn.cursor()
        for label, username in CHANNELS:
            cur.execute(
                "SELECT content FROM raw_messages WHERE channel_username = %s "
                "AND created_at > now() - make_interval(days => %s) AND content IS NOT NULL",
                (username, int(days)),
            )
            rows = cur.fetchall()
            bull = bear = 0
            for (text,) in rows:
                t = text or ""
                bull += len(BULL_RE.findall(t))
                bear += len(BEAR_RE.findall(t))
            total = bull + bear
            heat = round((bull - bear) / total, 3) if total else None
            out.append({
                "channel": label,
                "username": username,
                "messages": len(rows),
                "bull_hits": bull,
                "bear_hits": bear,
                "tone_hits": total,
                "heat": heat,
                "tone": ("긍정 우위" if heat is not None and heat > 0.15 else
                         "부정 우위" if heat is not None and heat < -0.15 else
                         "중립" if heat is not None else "근거 부족"),
            })
            notes.append(f"{label}: 최근 {days}일 {len(rows)}건 · 긍정 {bull} / 부정 {bear}")
    finally:
        conn.close()
    return out, notes


def market_side() -> tuple[dict, list[str]]:
    """기존 정본 수집기(market_thermometer)에서 공포탐욕·VIX 를 가져온다."""
    notes: list[str] = []
    fg_val = fg_label = fg_asof = None
    vix = None
    try:
        import market_thermometer as mt  # noqa: PLC0415

        fg = mt.get_fear_greed()
        if fg.get("ok"):
            fg_val = fg.get("value")
            fg_label = fg.get("label")
            fg_asof = fg.get("as_of")
        else:
            notes.append("공포탐욕지수 미수집")
        v = mt.get_vix_index()
        if isinstance(v, (int, float)) and v > 0:
            vix = float(v)
        else:
            notes.append("VIX 미수집")
    except Exception as exc:  # noqa: BLE001
        notes.append(f"시장 지표 수집기 오류: {type(exc).__name__}: {str(exc)[:120]}")
    return {"fear_greed": fg_val, "fear_greed_label": fg_label,
            "fear_greed_as_of": fg_asof, "vix": vix}, notes


def build(days: int = 7) -> dict:
    tones, tone_notes = channel_tone(days)
    market, mkt_notes = market_side()

    # ── 시장 쪽: 공포가 클수록 점수가 높다(역발상 매수 쪽).
    fg = market["fear_greed"]
    fg_fear = round(100 - float(fg), 1) if isinstance(fg, (int, float)) else None

    vix = market["vix"]
    vix_fear = None
    if isinstance(vix, (int, float)):
        vix_fear = round(max(0.0, min(100.0, (vix - VIX_LOW) / (VIX_HIGH - VIX_LOW) * 100)), 1)

    # ── 채널 쪽: 톤 근거가 있는 채널만 메시지 수로 가중 평균.
    valid = [t for t in tones if t["heat"] is not None and t["tone_hits"] >= 10]
    ch_heat = None
    if valid:
        wsum = sum(t["tone_hits"] for t in valid)
        ch_heat = round(sum(t["heat"] * t["tone_hits"] for t in valid) / wsum, 3)
    ch_fear = round((1 - ch_heat) * 50, 1) if ch_heat is not None else None

    parts = [(W_FG, fg_fear, "공포탐욕 역점수"), (W_VIX, vix_fear, "VIX 공포점수"), (W_CH, ch_fear, "채널 공포점수")]
    avail = [(w, v, n) for w, v, n in parts if v is not None]
    if avail:
        wsum = sum(w for w, _v, _n in avail)
        score = round(sum(w * v for w, v, _n in avail) / wsum, 1)
        used = [n for _w, _v, n in avail]
        missing = [n for _w, v, n in parts if v is None]
    else:
        score, used, missing = None, [], [n for _w, _v, n in parts]

    z = zone_of(score)
    return {
        "ok": True,
        "generated_at": datetime.now(KST).isoformat(timespec="seconds"),
        "window_days": days,
        "score": score,
        "zone": z["key"],
        "zone_range": z.get("range"),
        "zone_color": z["color"],
        "guide": z["guide"],
        "disclaimer": "참고 지표입니다. 매수·매도 지시가 아니며, 수집되지 않은 지표는 중립으로 채우지 않습니다.",
        "weights": {"fear_greed": W_FG, "vix": W_VIX, "channel": W_CH},
        "components": {
            "fear_greed": {"value": fg, "label": market["fear_greed_label"],
                           "as_of": market["fear_greed_as_of"], "fear_score": fg_fear},
            "vix": {"value": vix, "fear_score": vix_fear, "band": [VIX_LOW, VIX_HIGH]},
            "channel": {"heat": ch_heat, "fear_score": ch_fear,
                        "channels_used": [t["channel"] for t in valid],
                        "channels_without_evidence": [t["channel"] for t in tones if t not in valid]},
        },
        "used_components": used,
        "missing_components": missing,
        "channels": tones,
        "notes": tone_notes + mkt_notes,
    }


def save(payload: dict) -> Path:
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    if OUT_JSON.exists():
        stamp = datetime.now(KST).strftime("%Y%m%d_%H%M%S")
        OUT_JSON.with_name(f"{OUT_JSON.name}.bak_{stamp}").write_bytes(OUT_JSON.read_bytes())
    tmp = OUT_JSON.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, OUT_JSON)
    return OUT_JSON


def selftest() -> int:
    if not OUT_JSON.exists():
        print("저장분 없음:", OUT_JSON)
        return 1
    d = json.loads(OUT_JSON.read_text(encoding="utf-8"))
    errs = []
    for k in ("score", "zone", "components", "channels", "weights"):
        if k not in d:
            errs.append(f"필수 키 없음: {k}")
    s = d.get("score")
    if s is not None and not (0 <= s <= 100):
        errs.append(f"점수 범위 밖: {s}")
    comp = d.get("components") or {}
    for name in ("fear_greed", "vix", "channel"):
        c = comp.get(name) or {}
        fs = c.get("fear_score")
        if fs is not None and not (0 <= fs <= 100):
            errs.append(f"{name} fear_score 범위 밖: {fs}")
    # 가중 평균 재계산 검증
    if s is not None:
        w = d["weights"]
        vals = []
        for key, wkey, field in (("fear_greed", "fear_greed", "fear_score"),
                                 ("vix", "vix", "fear_score"),
                                 ("channel", "channel", "fear_score")):
            v = (comp.get(key) or {}).get(field)
            if v is not None:
                vals.append((w[wkey], v))
        if vals:
            ws = sum(x for x, _ in vals)
            recomputed = round(sum(x * y for x, y in vals) / ws, 1)
            if abs(recomputed - s) > 0.15:
                errs.append(f"가중평균 불일치: 저장 {s} vs 재계산 {recomputed}")
    for ch in d.get("channels") or []:
        if ch.get("heat") is not None and not (-1 <= ch["heat"] <= 1):
            errs.append(f"{ch.get('channel')} heat 범위 밖: {ch['heat']}")
    if errs:
        print("검증 실패", len(errs))
        for e in errs[:10]:
            print(" -", e)
        return 1
    print(f"검증 통과: 점수 {s} · 구간 {d.get('zone')} · 채널 {len(d.get('channels') or [])}개")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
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
    print(f"저장: {path}")
    print(f"역발상 지수 {payload['score']} ({payload['zone']}) · 사용 {payload['used_components']} · 빠짐 {payload['missing_components']}")
    for ch in payload["channels"]:
        print(f"  {ch['channel']}: {ch['tone']} heat={ch['heat']} (긍정 {ch['bull_hits']} / 부정 {ch['bear_hits']}, {ch['messages']}건)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
