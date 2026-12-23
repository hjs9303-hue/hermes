#!/usr/bin/env python3
"""261221-100T4: Post-IPO 오버행·배당락 캘린더 + D-3 ntfy 알림 (0토큰, READ_ONLY).

원칙
  - 실제 수집 자료에 있는 날짜만 쓴다(추측·전망 금지). 날짜를 못 읽으면 버린다.
  - 실주문·매매 없음. 파일 삭제 없음. 외부 API 호출 없음(로컬 자료만).
  - D-3 알림은 n100-notify + notify_dedup 으로 같은 일정 하루 1회만.

자료원
  A) /mnt/nas_10tb/hermes/02_투자_자산/투자자료/05_아카이브/처리자료_기존_202608/OCR텍스트/*오버행*.txt
     - 표 행: "오버행해제일 상장일 종목명 ..."
  B) 절대수익의 법칙 텔레그램 채널 messages*.html (tg39_zero_tools.channel_blocks)
     - 오버행/보호예수/락업/배당락 낱말 + 명시적 날짜가 함께 있는 문장만

산출물
  ~/.hermes/services/runtime/dashboard/data/ipo_catalyst_calendar.json
  ~/.hermes/data/investment/ipo_catalyst_calendar.json (미러)

사용
  python3 inv_ipo_catalyst_calendar.py [--days 120] [--print] [--notify] [--notify-dry]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
HERMES = os.path.expanduser("~/.hermes")
DASHBOARD = os.path.join(HERMES, "services", "runtime", "dashboard")
OUT = os.path.join(DASHBOARD, "data", "ipo_catalyst_calendar.json")
MIRROR = os.path.join(HERMES, "data", "investment", "ipo_catalyst_calendar.json")
OCR_DIR = "/mnt/nas_10tb/hermes/02_투자_자산/투자자료/05_아카이브/처리자료_기존_202608/OCR텍스트"
CHANNEL = "절대수익의 법칙"
NOTIFY_BINS = [os.path.join(HERMES, "bin", "n100-notify"),
               os.path.expanduser("~/.local/bin/n100-notify")]

OVER_KW = ("보호예수", "오버행", "락업", "lock-up", "lockup", "의무보유")
DIV_KW = ("배당락", "배당 지급", "배당금 지급", "분배금")

RE_ISO = re.compile(r"(20\d{2})[.\-/년]\s*(\d{1,2})[.\-/월]\s*(\d{1,2})\s*일?")
RE_MD = re.compile(r"(?<!\d)(\d{1,2})\s*월\s*(\d{1,2})\s*일")


def _today() -> date:
    return datetime.now(KST).date()


def _d(y, m, d):
    try:
        return date(int(y), int(m), int(d))
    except ValueError:
        return None


def _resolve(year, month, day, base: date):
    y = int(year) if year else base.year
    dt = _d(y, month, day)
    if dt is None:
        return None
    if not year and dt < base - timedelta(days=180):
        dt = _d(y + 1, month, day)
    return dt


def _dates_in(sent: str, base: date):
    out = []
    for m in RE_ISO.finditer(sent):
        dt = _resolve(m.group(1), m.group(2), m.group(3), base)
        if dt:
            out.append(dt)
    if not out:
        for m in RE_MD.finditer(sent):
            dt = _resolve(None, m.group(1), m.group(2), base)
            if dt:
                out.append(dt)
    return sorted(set(out))


def _kind(sent: str):
    low = sent.lower()
    if any(k in low for k in DIV_KW):
        return "배당락"
    if any(k in low for k in OVER_KW):
        return "오버행"
    return None


def _name_from(sent: str):
    m = re.search(r"([가-힣A-Za-z0-9&\.]{2,20})\s*(?:의)?\s*(?:보호예수|오버행|락업|lock-?up)", sent, re.I)
    return m.group(1) if m else ""


def from_ocr(today: date):
    items, warn = [], []
    files = sorted(glob.glob(os.path.join(OCR_DIR, "*오버행*.txt")))
    if not files:
        warn.append("OCR 오버행 원문 파일을 찾지 못했어요.")
        return items, warn
    path = files[-1]  # 파일명 날짜순 마지막 = 가장 최근
    try:
        text = open(path, encoding="utf-8", errors="replace").read()
    except OSError as exc:
        warn.append(f"OCR 원문 읽기 실패: {str(exc)[:60]}")
        return items, warn
    rows = re.findall(r"(20\d{2}-\d{2}-\d{2})\s+(20\d{2}-\d{2}-\d{2})\s+(\S+)", text)
    for rel, listed, name in rows:
        dt = _d(*rel.split("-"))
        if not dt or dt < today:
            continue
        items.append({
            "date": dt.isoformat(),
            "kind": "오버행",
            "name": name,
            "title": f"[오버행] {name} 보호예수 해제",
            "listed": listed,
            "source": "OCR Post-IPO 오버행 표",
            "source_file": os.path.basename(path),
        })
    warn.append(f"OCR 표 {len(rows)}행 중 미래 {len(items)}건 (원문 {os.path.basename(path)})")
    return items, warn


def from_channel(today: date):
    items, warn = [], []
    try:
        sys.path.insert(0, os.path.join(HERMES, "scripts"))
        import tg39_zero_tools as T  # noqa: WPS433
        rows = T.channel_blocks(CHANNEL)
    except Exception as exc:  # noqa: BLE001
        warn.append(f"채널 원문 읽기 실패: {str(exc)[:80]}")
        return items, warn
    seen = set()
    scanned = 0
    for r in rows:
        txt = r.get("t") or ""
        if not txt or len(txt) < 10:
            continue
        low = txt.lower()
        if not any(k in low for k in OVER_KW + DIV_KW):
            continue
        scanned += 1
        base = today
        m = re.match(r"(\d{2})\.(\d{2})\.(\d{4})", r.get("d") or "")
        if m:
            base = _d(m.group(3), m.group(2), m.group(1)) or today
        for sent in re.split(r"(?<=[.!?。])\s+|[•·\n]", txt):
            sent = sent.strip()
            if len(sent) < 10:
                continue
            kind = _kind(sent)
            if not kind:
                continue
            for dt in _dates_in(sent, base):
                if dt < today:
                    continue
                name = _name_from(sent)
                sig = (dt.isoformat(), kind, name or sent[:30])
                if sig in seen:
                    continue
                seen.add(sig)
                items.append({
                    "date": dt.isoformat(),
                    "kind": kind,
                    "name": name,
                    "title": f"[{kind}] " + re.sub(r"\s+", " ", sent)[:110],
                    "source": f"텔레그램 {CHANNEL}",
                    "posted": r.get("d") or "",
                })
    warn.append(f"채널 본문 {len(rows)}건 중 키워드 {scanned}건 → 미래 일정 {len(items)}건")
    return items, warn


def build(days: int = 120):
    today = _today()
    limit = today + timedelta(days=days)
    items, warnings = [], []
    for fn in (from_ocr, from_channel):
        got, w = fn(today)
        items.extend(got)
        warnings.extend(w)
    # 중복 정리: 같은 날짜·종류·이름
    uniq, seen = [], set()
    for it in items:
        key = (it["date"], it["kind"], (it.get("name") or it["title"])[:20])
        if key in seen:
            continue
        seen.add(key)
        dt = date.fromisoformat(it["date"])
        if dt > limit:
            continue
        it["d_day"] = (dt - today).days
        uniq.append(it)
    uniq.sort(key=lambda x: (x["date"], x["kind"], x.get("name") or ""))
    return {
        "ok": True,
        "generated_at": datetime.now(KST).isoformat(timespec="seconds"),
        "today": today.isoformat(),
        "window_days": days,
        "item_count": len(uniq),
        "d3": [i for i in uniq if 0 <= i["d_day"] <= 3],
        "items": uniq,
        "warnings": warnings,
        "basis": "실제 수집 자료(OCR 오버행 표·절대수익의 법칙 채널)에 명시적 날짜가 있는 항목만. 매매 전 공시로 재확인 필요.",
        "read_only": True,
    }


def _write_json(path: str, data) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def _notify_bin():
    for p in NOTIFY_BINS:
        if os.path.isfile(p) and os.access(p, os.X_OK):
            return p
    return None


def notify(payload, dry: bool = False):
    d3 = payload.get("d3") or []
    if not d3:
        return {"sent": 0, "note": "D-3 이내 일정 없음"}
    lines = [f"{i['date']} (D-{i['d_day']}) {i['title'][:70]}" for i in d3]
    msg = "\n".join(lines[:6])
    title = f"[오버행·배당락 D-3] {len(d3)}건"
    try:
        sys.path.insert(0, os.path.join(HERMES, "scripts"))
        from notify_dedup import should_send  # noqa: WPS433
        key = "ipo_catalyst_d3:" + ",".join(sorted(i["date"] for i in d3))
        allow, note = should_send("ipo_catalyst_d3", "jiwoo", title, msg,
                                  gap_min=720, again_hours=12, key=key)
    except Exception as exc:  # noqa: BLE001
        allow, note = True, f"dedup 건너뜀: {str(exc)[:50]}"
    if not allow:
        return {"sent": 0, "blocked": True, "note": note, "message": msg}
    if dry:
        return {"sent": 0, "dry": True, "note": note, "message": msg}
    nb = _notify_bin()
    if not nb:
        return {"sent": 0, "error": "n100-notify 도구 없음", "message": msg}
    try:
        proc = subprocess.run([nb, title, msg], capture_output=True, text=True, timeout=10, check=False)
        return {"sent": 1 if proc.returncode == 0 else 0, "rc": proc.returncode,
                "out": (proc.stdout or proc.stderr or "").strip()[:120], "message": msg}
    except Exception as exc:  # noqa: BLE001
        return {"sent": 0, "error": str(exc)[:80], "message": msg}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=120)
    ap.add_argument("--print", dest="do_print", action="store_true")
    ap.add_argument("--notify", action="store_true")
    ap.add_argument("--notify-dry", dest="notify_dry", action="store_true")
    args = ap.parse_args()
    if not 1 <= args.days <= 365:
        ap.error("--days는 1~365 사이여야 합니다")
    payload = build(args.days)
    if args.notify or args.notify_dry:
        payload["notify"] = notify(payload, dry=args.notify_dry)
    if args.do_print:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0
    _write_json(OUT, payload)
    _write_json(MIRROR, payload)
    print(f"ipo catalyst calendar: items={payload['item_count']} d3={len(payload['d3'])} "
          f"notify={payload.get('notify', {}).get('sent', '-')}")
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
