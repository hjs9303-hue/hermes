#!/usr/bin/env python3
"""261212-107: 자산제곱(assets_x2) 채널 메시지에서 실적·매크로·IPO 일정을 구조화.

무엇을 하나
  텔레그램 채널 assets_x2(자산제곱)의 실제 수집 원문(raw_messages)만 읽어,
  메시지 안에 **명시적 날짜**와 **일정 키워드**가 함께 있는 문장에서만 일정을 뽑는다.
  뽑은 일정을 투자 탭 D-Day 카드용 JSON 한 장으로 만든다.

원칙
  - 실제 수집 데이터만 쓴다. 날짜·일정이 원문에 없으면 만들지 않는다.
  - 확인되지 않은 투자 해석·전망은 넣지 않는다. 원문 문장을 그대로 근거로 남긴다.
  - 날짜를 못 읽은 문장은 버린다(추측 금지).

산출물
  ~/.hermes/services/runtime/dashboard/data/assetsx2_calendar.json
  ~/.hermes/data/investment/assetsx2_calendar.json (미러)

사용
  python3 inv_assetsx2_calendar.py [--days 30] [--print]
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
HERMES = os.path.expanduser("~/.hermes")
DASHBOARD = os.path.join(HERMES, "services", "runtime", "dashboard")
OUT = os.path.join(DASHBOARD, "data", "assetsx2_calendar.json")
MIRROR = os.path.join(HERMES, "data", "investment", "assetsx2_calendar.json")
CHANNEL = "assets_x2"

# 일정 종류
KIND_RULES = [
    ("실적", re.compile(r"(실적\s*(발표|공개)|어닝|earnings|분기\s*보고서|10-Q|10-K|컨퍼런스\s*콜|실적\s*시즌)", re.I)),
    ("금리", re.compile(r"(FOMC|연준|연방공개시장위원회|금리\s*(결정|인상|인하)|기준금리|금통위)", re.I)),
    ("물가", re.compile(r"(CPI|PCE|소비자물가|물가\s*(지표|발표)|인플레이션\s*지표)", re.I)),
    ("고용", re.compile(r"(비농업|고용보고서|실업률|고용\s*지표|ADP)", re.I)),
    ("지표", re.compile(r"(GDP|소매판매|소비심리|PMI|ISM|산업생산|무역수지)", re.I)),
    ("IPO", re.compile(r"(IPO|기업공개|상장|데뷔|직상장|스팩)", re.I)),
    ("행사", re.compile(r"(컨퍼런스|CES|GTC|개최|시연|발표회|쇼|엑스포|정상회의|회의)", re.I)),
]

# 명시적 날짜
RE_FULL = re.compile(r"(20\d{2})\s*[년\-\.]\s*(\d{1,2})\s*[월\-\.]\s*(\d{1,2})\s*일?")
RE_MD = re.compile(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일")
RE_SLASH = re.compile(r"(?<![\d.])(\d{1,2})\s*/\s*(\d{1,2})(?![\d.])")
RE_RANGE = re.compile(r"(\d{1,2})\s*/\s*(\d{1,2})\s*[~\-]\s*(\d{1,2})")
RE_YEARMONTH = re.compile(r"(20\d{2})\s*년\s*(\d{1,2})\s*월(?!\s*\d)")
# 상대 날짜: "오는 13~16일", "이달 14일", "내달 14일까지"
RE_RELDAY = re.compile(r"(오는|이달|금월|이번\s*달|내달|다음\s*달|차월)\s*(\d{1,2})\s*(?:[~\-]\s*(\d{1,2}))?\s*일")
RE_DAY_FROM = re.compile(r"(\d{1,2})\s*일부터\s*(?:(내달|다음\s*달)\s*)?(\d{1,2})\s*일까지")

# 시점 단서 (이미 지난 일정/막연한 표현은 제외)
RE_PAST = re.compile(r"(지난|작년|전날|어제|이미|발표됐|발표했다|나왔다|기록했다)")
RE_VAGUE = re.compile(r"(예정|계획|전망|추진|검토|목표|임박|가능성|시사)")


def _load_pg_env():
    env = {}
    for path in glob.glob(os.path.join(HERMES, "runtime", "config", "db5434.env")):
        try:
            for line in open(path, encoding="utf-8"):
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    env[k.strip()] = v.strip().strip("\"'")
        except OSError:
            pass
    return env


def fetch_messages(days: int):
    """assets_x2 원문을 실제 DB에서 읽는다. 실패하면 빈 목록."""
    try:
        import psycopg2
    except Exception:
        return [], "psycopg2 없음"
    env = _load_pg_env()
    if not env.get("DB_NAME"):
        return [], "DB 설정 없음"
    try:
        conn = psycopg2.connect(
            host=env.get("DB_HOST", "127.0.0.1"),
            port=int(env.get("DB_PORT", 5432)),
            dbname=env.get("DB_NAME"),
            user=env.get("DB_USER"),
            password=env.get("DB_PASSWORD"),
            connect_timeout=5,
        )
    except Exception as exc:
        return [], f"DB 연결 실패: {exc.__class__.__name__}"
    try:
        with conn.cursor() as cur:
            cur.execute(
                """SELECT id, created_at, telegram_message_id, content
                   FROM raw_messages
                   WHERE channel_username = %s AND ingested_at > now() - (%s || ' days')::interval
                   ORDER BY created_at DESC""",
                (CHANNEL, str(int(days))),
            )
            rows = cur.fetchall()
    except Exception as exc:
        conn.close()
        return [], f"DB 조회 실패: {exc.__class__.__name__}"
    conn.close()
    out = []
    for r in rows:
        out.append({
            "id": r[0],
            "created_at": r[1],
            "tg_id": r[2],
            "content": r[3] or "",
        })
    return out, None


def _kind(text: str):
    for name, rx in KIND_RULES:
        if rx.search(text):
            return name
    return None


def _sentences(text: str):
    flat = re.sub(r"\s+", " ", text).strip()
    return [s.strip() for s in re.split(r"(?<=[.!?。])\s+|[\n•·]", flat) if s.strip()]


def _resolve_date(parts, base: datetime):
    """(year, month, day) 후보를 실제 date로. 연도 없으면 기준일 근처로 맞춘다."""
    try:
        if len(parts) == 3:
            y, m, d = int(parts[0]), int(parts[1]), int(parts[2])
        else:
            m, d = int(parts[0]), int(parts[1])
            y = base.year
            if m < base.month - 6:      # 12월에 적힌 '1월'은 다음 해
                y += 1
        return datetime(y, m, d, tzinfo=KST).date()
    except ValueError:
        return None


RE_UPPER = re.compile(r"\b([A-Z]{2,}[0-9]*)\b")


def _short_title(sent: str, kind: str) -> str:
    """원문 문장을 카드에 읽히는 한 줄로. 원문 낱말은 그대로 두고 앞뒤 군더더기만 덜어낸다."""
    t = re.sub(r"^\s*[<\[\(]?\s*(?:[^\]\)>]{0,20}(?:단독|속보|종합)\s*[\]\)>]?)\s*", "", sent)
    t = re.sub(r"^\d{1,2}일(?:\(현지시간\)|\(현지\s*시각\))?\s*", "", t)
    t = re.sub(r"^\[[^\]]{1,20}\]\s*", "", t)
    t = re.sub(r"\s+", " ", t).strip()
    if len(t) > 90:
        cut = t[:90]
        for sep in ("다.", "음.", "함.", ",", "…"):
            i = cut.rfind(sep)
            if i > 40:
                cut = cut[: i + len(sep)]
                break
        t = cut.rstrip(" ,") + ("…" if not cut.rstrip().endswith(("다.", "음.", "함.")) else "")
    return f"[{kind}] {t}"


def _signature(sent: str, kind: str) -> str:
    """같은 사건을 여러 메시지가 다르게 적은 경우 묶기 위한 서명."""
    tokens = {m.group(1) for m in RE_UPPER.finditer(sent) if len(m.group(1)) >= 2}
    keep = {t for t in tokens if not re.fullmatch(r"(CEO|CIO|AI|ETF|Q[1-4]|US|KR)", t)}
    if keep:
        return kind + "|" + ",".join(sorted(keep))
    core = re.sub(r"[^0-9A-Za-z가-힣]", "", sent)[:24]
    return kind + "|" + core


def extract(messages):
    """메시지 → 일정 후보. 명시적 날짜가 있는 문장만."""
    today = datetime.now(KST).date()
    seen = {}
    if not isinstance(messages, list):
        return []
    for msg in messages:
        if not isinstance(msg, dict):
            continue
        created = msg.get("created_at")
        content = msg.get("content")
        if not isinstance(created, datetime) or not isinstance(content, str):
            continue
        base = created.astimezone(KST) if created.tzinfo else created.replace(tzinfo=KST)
        for sent in _sentences(content):
            if len(sent) < 8:
                continue
            kind = _kind(sent)
            if not kind:
                continue
            # 이미 지난 사건 서술은 제외
            dates = []
            m = RE_FULL.search(sent)
            if m:
                d = _resolve_date(m.groups(), base)
                if d:
                    dates.append(d)
            if not dates:
                for m in RE_MD.finditer(sent):
                    d = _resolve_date(m.groups(), base)
                    if d:
                        dates.append(d)
            if not dates:
                m = RE_RANGE.search(sent)
                if m:
                    mo, d1, d2 = (int(x) for x in m.groups())
                    d = _resolve_date((mo, d1), base)
                    if d:
                        dates.append(d)
                    d2v = _resolve_date((mo, d2), base)
                    if d2v:
                        dates.append(d2v)
            if not dates:
                for m in RE_SLASH.finditer(sent):
                    mo, dd = int(m.group(1)), int(m.group(2))
                    if 1 <= mo <= 12 and 1 <= dd <= 31:
                        d = _resolve_date((mo, dd), base)
                        if d:
                            dates.append(d)
            if not dates:
                m = RE_RELDAY.search(sent)
                if m:
                    word, d1, d2 = m.group(1), int(m.group(2)), m.group(3)
                    if word in ("내달", "다음 달", "차월"):
                        y, mo = (base.year + 1, 1) if base.month == 12 else (base.year, base.month + 1)
                    else:
                        y, mo = base.year, base.month
                    d = _resolve_date((y, mo, d1), base)
                    if d:
                        dates.append(d)
                    if d2:
                        d2v = _resolve_date((y, mo, int(d2)), base)
                        if d2v:
                            dates.append(d2v)
            if not dates:
                m = RE_DAY_FROM.search(sent)
                if m:
                    d1 = int(m.group(1))
                    word, d2 = m.group(2), int(m.group(3))
                    y, mo = base.year, base.month
                    a = _resolve_date((y, mo, d1), base)
                    if word:
                        y2, mo2 = (y + 1, 1) if mo == 12 else (y, mo + 1)
                    else:
                        y2, mo2 = y, mo
                    b = _resolve_date((y2, mo2, d2), base)
                    if a:
                        dates.append(a)
                    if b:
                        dates.append(b)
            if not dates:
                continue

            past = bool(RE_PAST.search(sent))
            vague = bool(RE_VAGUE.search(sent))
            dates = sorted(set(dates))
            start, end = dates[0], dates[-1]
            if end < today - timedelta(days=1):
                continue  # 이미 지난 일정은 카드에 안 올린다
            if start < today - timedelta(days=1):
                start = end  # 시작은 지났고 끝이 남았으면 남은 날짜로
            if past:
                continue  # 이미 지난 사건을 서술한 문장
            sig = _signature(sent, kind)
            item = {
                "date": start.isoformat(),
                "kind": kind,
                "title": _short_title(sent, kind),
                "confidence": "낮음" if vague else "보통",
                "source_url": f"https://t.me/{CHANNEL}/{msg.get('tg_id')}" if msg.get("tg_id") else None,
                "source_msg_id": msg.get("id"),
                "posted_at": base.isoformat(timespec="seconds"),
            }
            if end != start:
                item["date_end"] = end.isoformat()
            prev = seen.get(sig)
            if prev:
                # 같은 사건을 여러 메시지가 적었으면 이른 날짜·넓은 구간으로 합친다
                prev_end = prev.get("date_end", prev["date"])
                new_end = item.get("date_end", item["date"])
                first = min(prev["date"], item["date"])
                last = max(prev_end, new_end)
                prev["date"] = first
                if last != first:
                    prev["date_end"] = last
                else:
                    prev.pop("date_end", None)
                prev["sources"] = (prev.get("sources") or [prev.get("source_url")]) + [item["source_url"]]
                prev["source_url"] = prev.get("sources")[0] if prev.get("sources") else prev.get("source_url")
                if item["confidence"] == "낮음":
                    prev["confidence"] = "낮음"
            else:
                seen[sig] = item
    items = sorted(seen.values(), key=lambda x: (x["date"], x["kind"]))
    return items


def _write_json(path, data):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)


def build(days: int = 30):
    messages, err = fetch_messages(days)
    items = extract(messages)
    today = datetime.now(KST).date()
    for i in items:
        i["d_day"] = (datetime.strptime(i["date"], "%Y-%m-%d").date() - today).days
    payload = {
        "ok": err is None,
        "generated_at": datetime.now(KST).isoformat(timespec="seconds"),
        "channel": CHANNEL,
        "channel_name": "자산제곱",
        "window_days": days,
        "message_count": len(messages),
        "event_count": len(items),
        "items": items[:60],
        "basis": "assets_x2 원문에서 명시적 날짜 + 일정 키워드가 함께 있는 문장만 추출 (추측·전망 없음)",
        "error": err,
    }
    return payload


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--print", dest="do_print", action="store_true")
    args = ap.parse_args()
    if args.days < 1 or args.days > 365:
        ap.error("--days는 1~365 사이여야 합니다")
    payload = build(args.days)
    if args.do_print:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0 if payload["ok"] else 1
    if not payload["ok"]:
        # DB 실패 때 기존 일정을 빈 일정으로 덮지 않는다.
        print(f"assetsx2 calendar: 실패 err={payload['error']} (기존 파일 유지)")
        return 1
    _write_json(OUT, payload)
    _write_json(MIRROR, payload)
    print(f"assetsx2 calendar: msgs={payload['message_count']} events={payload['event_count']} err={payload['error']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
