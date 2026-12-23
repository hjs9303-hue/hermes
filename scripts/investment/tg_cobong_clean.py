#!/usr/bin/env python3
"""코봉 교육방 노이즈 제거 + 핵심 BTC/ETH 가격대·시황 구조화 (티켓 261212-110 / pickle_2).

수집 원장(raw_messages, db5434)의 코봉 교육방 메시지에서
- 광고·알림톡·리마인드·링크만 있는 단문을 버리고
- 지지/저항/저점/고점/타점 같은 '가격대' 표현이 붙은 숫자만 구조화한다.

원칙
- 확인되지 않은 수치·해석을 만들지 않는다. 숫자는 원문에 적힌 표기 그대로만 옮긴다.
- 방향(롱/숏)은 원문에 그 단어가 있을 때만 표시하고, 없으면 비워 둔다.
- 같은 메시지·같은 가격은 한 번만 저장한다(재실행 시 added=0).
- /mnt/nas_10tb/인우 및 flag 경로는 읽지도 쓰지도 않는다.

쓰는 법
  python3 ~/.hermes/scripts/investment/tg_cobong_clean.py            # 수집·저장·리포트 갱신
  python3 ~/.hermes/scripts/investment/tg_cobong_clean.py --json     # 앱/알림용 JSON만 출력
  python3 ~/.hermes/scripts/investment/tg_cobong_clean.py --days 30  # 최근 30일만
  python3 ~/.hermes/scripts/investment/tg_cobong_clean.py --selftest # 저장분이 원문과 맞는지 검사
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import shutil
import sqlite3
import sys

DASH = "/home/fred9303/.hermes/services/runtime/dashboard"
sys.path.insert(0, DASH)

DB_PATH = os.path.expanduser("~/.hermes/data/cobong_clean.sqlite3")
JSON_PATH = os.path.expanduser("~/.hermes/data/cobong_clean.json")
MD_PATH = "/mnt/nas_10tb/hermes/02_투자_자산/리서치/코봉_가격대_시황.md"

DEFAULT_CHANNELS = ["cobong_edu"]

# ── 버릴 문장/메시지 표시 ────────────────────────────────────────────────
AD_PAT = re.compile(
    r"(이벤트|페이백|입금\s*전|신규\s*가입|가입\s*링크|레퍼럴|경품|상금|무료입장|선착순|"
    r"개인톡|강퇴|추방|필독|바로가기|리마인드|알림톡|하트\s*누르고|클릭하기|#동기부여|"
    r"팀\s*원칙|가이드라인|투빗|엘뱅크|USDT\s*지급|당첨|참가\s*신청|정원|수강|"
    r"인증\s*샷|성공\s*카드|거래량|시드\s*증거금|입금하|송금하|트레이딩뷰|선긋고|글씨|사용법|보는법|설정법|"
    r"수평선\s*지표|역추세\s*구간|템플릿|복사하|저장하)"
)
URL_PAT = re.compile(r"https?://\S+")
URL_ONLY = re.compile(r"^(https?://\S+\s*)+$")

# ── 가격대 표현 ────────────────────────────────────────────────────────
# 붙은 단위: 82.8K / 84.4k / 1,234 달러 / $112,000 / 500불
PRICE_PATS = [
    # 82.8K / 84.4k 처럼 뒤에 조사가 붙는 표기가 흔하므로 뒤 글자는 영문·숫자만 막는다.
    (re.compile(r"(?<![\d.,])(\d{1,3}(?:\.\d+)?)\s*[Kk](?![A-Za-z0-9])"), 1000.0),
    (re.compile(r"(?<![\d.,])\$\s?(\d{1,3}(?:,\d{3})+|\d{2,7}(?:\.\d+)?)"), 1.0),
    (re.compile(r"(?<![\d.,])(\d{1,3}(?:,\d{3})+|\d{2,7}(?:\.\d+)?)\s*(?:달러|불)"), 1.0),
]
# 단위 없이 숫자만 적은 경우(예: "이더 2323 저점"). 자산 이름과 가격대 표현이 함께 있을 때만 쓴다.
PLAIN_NUM = re.compile(r"(?<![\d.,])(\d{3,6})(?![\d.,])")
PLAIN_SKIP_AFTER = re.compile(r"^\s*(년|월|일|%|배|개|명|원|시간|분|초|주|회|가지|불고기)")
KIND_ORDER = [
    ("저점", r"저점"),
    ("고점", r"고점"),
    ("지지", r"지지"),
    ("저항", r"저항"),
    ("타점", r"타점"),
    ("롱타점", r"롱\s*타점|롱타점"),
    ("숏타점", r"숏\s*타점|숏타점"),
    ("기회구간", r"기회\s*구간"),
    ("익절", r"익절"),
    ("손절", r"손절"),
    ("목표가", r"목표"),
    ("구간", r"구간"),
    ("라인", r"라인"),
]
LEVEL_KW = re.compile(
    r"(지지|저항|저점|고점|타점|구간|라인|롱|숏|기회|분할|목표|손절|익절|진입|반등|조정)"
)
DIR_LONG = re.compile(r"(롱|매수|상방|반등)")
DIR_SHORT = re.compile(r"(숏|매도|하방|하락)")
VIEW_KW = re.compile(r"(본류|관점|지지\s*구간|저항\s*구간|숏\s*대기|롱\s*대기|추세|오름숏|눌림롱)")
# 시황으로 보기에는 자기 자랑·유도 문구인 줄은 뺀다.
VIEW_DROP = re.compile(
    r"(코봉단|자부심|클래스|퍼포먼스|부러워|특권|독이\s*든|어디에도\s*없|좋아요|눌러|인증|"
    r"계좌|수익|명품|믿고|따라오|브리핑\s*대기|올라갑니다|공포로만|노다지)"
)

# 자산별로 말이 되는 가격 범위(원문 표기를 잘못 읽은 값을 거르는 용도)
# 손실·수익 금액을 말하는 자리("1K씩 쳐물리", "500불 천불씩 벌어")는 가격대가 아니다.
AMOUNT_CTX = re.compile(r"(씩|쳐물|벌어|벌었|벌기|수익\s*[0-9]|챙겨|쓸어)")

ASSET_RANGE = {"BTC": (20000.0, 400000.0), "ETH": (500.0, 20000.0)}


def asset_of(text):
    if re.search(r"(이더|ETH|이더리움)", text, re.I):
        return "ETH"
    if re.search(r"(비트|BTC|비트코인|코인)", text, re.I):
        return "BTC"
    return ""


def clean(text):
    return re.sub(r"\s+", " ", (text or "")).strip()


def _fit_asset(asset, value):
    """문장에 붙은 자산 이름과 숫자 크기가 안 맞으면(예: 이더 문장 속 80K) 범위로 다시 고른다."""
    for cand in ([asset] if asset else []) + [a for a in ASSET_RANGE if a != asset]:
        lo, hi = ASSET_RANGE[cand]
        if lo <= value <= hi:
            return cand
    return asset or ""


def kind_of(text):
    for name, pat in KIND_ORDER:
        if re.search(pat, text):
            return name
    return "가격대"


def kind_at(sent, center, span=45):
    """숫자에서 가장 가까운 가격대 표현을 종류로 삼는다(멀리 있는 단어를 끌어오지 않도록)."""
    best = None
    for name, pat in KIND_ORDER:
        for m in re.finditer(pat, sent):
            d = abs(m.start() - center)
            if d <= span and (best is None or d < best[0]):
                best = (d, name)
    return best[1] if best else "가격대"


def direction_at(sent, center, span=45):
    res = []
    for name, pat in (("long", DIR_LONG), ("short", DIR_SHORT)):
        for m in re.finditer(pat, sent):
            d = abs(m.start() - center)
            if d <= span:
                res.append((d, name))
    if not res:
        return ""
    res.sort()
    if len(res) > 1 and res[0][1] != res[1][1] and abs(res[0][0] - res[1][0]) <= 10:
        return ""  # 롱·숏이 비슷한 거리에 있으면 방향을 비워 둔다
    return res[0][1]


def direction_of(text):
    has_long = bool(DIR_LONG.search(text))
    has_short = bool(DIR_SHORT.search(text))
    if has_long and not has_short:
        return "long"
    if has_short and not has_long:
        return "short"
    return ""


def fetch(channels, days):
    import server as S  # noqa: E402  (정본 PG 연결 헬퍼 재사용)

    conn = S._get_pg_connection("db5434.env")
    if conn is None:
        raise SystemExit("뉴스 원장(db5434)에 연결하지 못했습니다.")
    try:
        cur = conn.cursor()
        sql = (
            "SELECT id, telegram_message_id, channel_username, created_at, content "
            "FROM raw_messages WHERE channel_username = ANY(%s)"
        )
        params = [list(channels)]
        if days:
            sql += " AND created_at > now() - make_interval(days => %s)"
            params.append(int(days))
        sql += " ORDER BY created_at ASC"
        cur.execute(sql, tuple(params))
        rows = cur.fetchall()
    finally:
        conn.close()
    return [
        {
            "id": r[0],
            "tg_id": r[1],
            "channel": r[2],
            "created": r[3],
            "date": r[3].strftime("%Y-%m-%d") if r[3] else "",
            "text": r[4] or "",
        }
        for r in rows
    ]


def split_sentences(text):
    parts = re.split(r"(?<=[.!?~])\s+|\n+|(?<=:D)\s+", text)
    return [clean(p) for p in parts if clean(p)]


def drop_reason(text):
    stripped = clean(URL_PAT.sub(" ", text))
    if not stripped:
        return "link_only"
    if URL_ONLY.match(clean(text)):
        return "link_only"
    if len(stripped) < 25:
        return "too_short"
    return ""


def extract_levels(msg):
    """메시지 한 건에서 (가격, 종류, 자산, 표기, 문장) 목록을 뽑는다."""
    out = []
    text = msg["text"]
    for sent in split_sentences(text):
        if AD_PAT.search(sent):
            continue
        taken = set()
        for pat, mult in PRICE_PATS:
            for m in pat.finditer(sent):
                raw = m.group(1)
                try:
                    value = float(raw.replace(",", "")) * mult
                except ValueError:
                    continue
                window = sent[max(0, m.start() - 45): m.end() + 45]
                if not LEVEL_KW.search(window):
                    continue
                if AMOUNT_CTX.search(sent[max(0, m.start() - 12): m.start()]) or AMOUNT_CTX.search(sent[m.end():m.end() + 12]):
                    continue
                asset = asset_of(window) or asset_of(sent) or ("BTC" if 20000 <= value <= 400000 else "")
                asset = _fit_asset(asset, value)
                lo, hi = ASSET_RANGE.get(asset, (0.0, 0.0))
                if not asset or not (lo <= value <= hi):
                    continue
                taken.add((asset, round(value, 4)))
                out.append(
                    {
                        "asset": asset,
                        "kind": kind_at(sent, m.start()),
                        "direction": direction_at(sent, m.start()),
                        "price": value,
                        "price_text": m.group(0).strip(),
                        "sentence": sent[:300],
                    }
                )
        # 단위 없는 숫자: 문장에 자산 이름이 있고 가격대 표현이 숫자 바로 옆에 있을 때만
        if not asset_of(sent):
            continue
        for m in PLAIN_NUM.finditer(sent):
            if PLAIN_SKIP_AFTER.match(sent[m.end():m.end() + 4]):
                continue
            window = sent[max(0, m.start() - 20): m.end() + 20]
            if not LEVEL_KW.search(window):
                continue
            if AMOUNT_CTX.search(sent[max(0, m.start() - 12): m.start()]) or AMOUNT_CTX.search(sent[m.end():m.end() + 12]):
                continue
            value = float(m.group(1))
            asset = asset_of(window) or asset_of(sent)
            asset = _fit_asset(asset, value)
            lo, hi = ASSET_RANGE.get(asset, (0.0, 0.0))
            if not asset or not (lo <= value <= hi):
                continue
            if (asset, round(value, 4)) in taken:
                continue
            taken.add((asset, round(value, 4)))
            out.append(
                {
                    "asset": asset,
                    "kind": kind_at(sent, m.start(), span=25),
                    "direction": direction_at(sent, m.start(), span=25),
                    "price": value,
                    "price_text": m.group(0).strip(),
                    "sentence": sent[:300],
                }
            )
    return out


def extract_views(msg):
    """가격 없이 방향·시황만 말한 문장(화면에 '최근 시황'으로 보여줄 것)."""
    out = []
    for sent in split_sentences(msg["text"]):
        if AD_PAT.search(sent) or URL_PAT.search(sent):
            continue
        if not VIEW_KW.search(sent):
            continue
        if VIEW_DROP.search(sent):
            continue
        if any(pat.search(sent) for pat, _ in PRICE_PATS):
            continue
        if not (25 <= len(sent) <= 220):
            continue
        out.append(sent)
    return out


def fingerprint(*parts):
    h = hashlib.sha256()
    h.update("|".join(str(p) for p in parts).encode("utf-8"))
    return h.hexdigest()[:32]


def open_db():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    conn = sqlite3.connect(DB_PATH, timeout=15)
    conn.execute(
        """CREATE TABLE IF NOT EXISTS levels(
            fingerprint TEXT PRIMARY KEY, msg_id INTEGER, tg_id INTEGER, channel TEXT,
            date TEXT, asset TEXT, kind TEXT, direction TEXT, price REAL, price_text TEXT,
            sentence TEXT, added_at TEXT)"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS views(
            fingerprint TEXT PRIMARY KEY, msg_id INTEGER, channel TEXT, date TEXT,
            sentence TEXT, added_at TEXT)"""
    )
    conn.execute(
        """CREATE TABLE IF NOT EXISTS runs(
            ts TEXT, scanned INTEGER, dropped_json TEXT, levels_added INTEGER, views_added INTEGER)"""
    )
    conn.commit()
    return conn


def backup(path):
    if os.path.exists(path):
        stamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        shutil.copy2(path, f"{path}.bak_{stamp}")


def collect(channels, days):
    rows = fetch(channels, days)
    levels, views, dropped = [], [], {}
    for msg in rows:
        reason = drop_reason(msg["text"])
        if reason:
            dropped[reason] = dropped.get(reason, 0) + 1
            continue
        found = extract_levels(msg)
        if not found:
            v = extract_views(msg)
            if v:
                views.append({"msg": msg, "sentences": v})
            else:
                dropped["no_level_or_view"] = dropped.get("no_level_or_view", 0) + 1
            continue
        for item in found:
            item.update({"msg_id": msg["id"], "tg_id": msg["tg_id"], "channel": msg["channel"], "date": msg["date"]})
            item["fingerprint"] = fingerprint(msg["channel"], msg["id"], item["asset"], item["price"])
            levels.append(item)

    conn = open_db()
    now = datetime.datetime.now().isoformat(timespec="seconds")
    added_l = added_v = 0
    for it in levels:
        cur = conn.execute(
            "INSERT OR IGNORE INTO levels VALUES (?,?,?,?,?,?,?,?,?,?,?,?)",
            (
                it["fingerprint"], it["msg_id"], it["tg_id"], it["channel"], it["date"],
                it["asset"], it["kind"], it["direction"], it["price"], it["price_text"],
                it["sentence"], now,
            ),
        )
        added_l += cur.rowcount
    views = views[-40:]
    seen_sent = set()
    for v in views:
        uniq = []
        for sent in v["sentences"]:
            key = fingerprint(sent[:120])
            if key in seen_sent or conn.execute("SELECT 1 FROM views WHERE sentence = ? LIMIT 1", (sent,)).fetchone():
                continue
            seen_sent.add(key)
            uniq.append(sent)
        for sent in uniq:
            fp = fingerprint(v["msg"]["channel"], v["msg"]["id"], sent[:60])
            cur = conn.execute(
                "INSERT OR IGNORE INTO views VALUES (?,?,?,?,?,?)",
                (fp, v["msg"]["id"], v["msg"]["channel"], v["msg"]["date"], sent, now),
            )
            added_v += cur.rowcount
    conn.execute(
        "INSERT INTO runs VALUES (?,?,?,?,?)",
        (now, len(rows), json.dumps(dropped, ensure_ascii=False), added_l, added_v),
    )
    conn.commit()

    stored_levels = [
        {
            "date": r[0], "asset": r[1], "kind": r[2], "direction": r[3],
            "price": r[4], "price_text": r[5], "sentence": r[6],
            "channel": r[7], "msg_id": r[8],
        }
        for r in conn.execute(
            "SELECT date, asset, kind, direction, price, price_text, sentence, channel, msg_id "
            "FROM levels ORDER BY date DESC, price DESC"
        )
    ]
    stored_views = [
        {"date": r[0], "sentence": r[1], "msg_id": r[2]}
        for r in conn.execute(
            "SELECT date, sentence, msg_id FROM views ORDER BY date DESC LIMIT 25"
        )
    ]
    # 화면에 올릴 시황은 최근 40줄까지만 (원장 전체는 DB에 그대로 남는다)
    stats = {
        "levels": len(stored_levels),
        "views": conn.execute("SELECT COUNT(*) FROM views").fetchone()[0],
        "by_asset": {a: conn.execute("SELECT COUNT(*) FROM levels WHERE asset=?", (a,)).fetchone()[0] for a in ("BTC", "ETH")},
        "by_kind": {
            k: c
            for k, c in conn.execute("SELECT kind, COUNT(*) FROM levels GROUP BY kind ORDER BY 2 DESC")
        },
        "by_month": {
            m: c
            for m, c in conn.execute("SELECT substr(date,1,7), COUNT(*) FROM levels GROUP BY 1 ORDER BY 1")
        },
    }
    conn.close()

    payload = {
        "ok": True,
        "ticket": "261212-110",
        "generated_at": now,
        "basis": {
            "source": "raw_messages (db5434) · 코봉 교육방 실수집 원문",
            "channels": list(channels),
            "period": (f"누적 저장분 (이번 스캔 범위 최근 {days}일)" if days else "누적 저장분 (전체 스캔)"),
            "rule": "원문에 지지·저항·저점·고점·타점 등 가격대 표현과 함께 적힌 숫자만 옮김",
        },
        "scanned": len(rows),
        "dropped": dropped,
        "added_this_run": {"levels": added_l, "views": added_v},
        "stats": stats,
        "levels": stored_levels,
        "latest_levels": stored_levels[:12],
        "recent_views": stored_views,
        "disclaimer": "투자 조언이 아닙니다. 채널이 적어 둔 가격대를 원문 그대로 정리한 기록입니다.",
    }
    return payload


def write_outputs(payload, md_path=MD_PATH):
    backup(JSON_PATH)
    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    lines = []
    st = payload["stats"]
    lines.append("# 코봉 교육방 — 핵심 가격대·시황 정리")
    lines.append("")
    lines.append(f"기준: {payload['basis']['source']} · 갱신 {payload['generated_at']}")
    lines.append(f"훑은 메시지 {payload['scanned']:,}건 중 남긴 것 {payload['scanned'] - sum(payload['dropped'].values()):,}건 · "
                 f"버린 단문 {payload['dropped'].get('link_only', 0):,}건(링크만) · "
                 f"{payload['dropped'].get('too_short', 0):,}건(너무 짧음) · "
                 f"{payload['dropped'].get('no_level_or_view', 0):,}건(가격대·시황 없음)")
    lines.append(f"남은 가격대 {st['levels']}건 (BTC {st['by_asset'].get('BTC', 0)} · ETH {st['by_asset'].get('ETH', 0)}) · 시황 문장 {st['views']}건")
    lines.append("")
    lines.append("## 가격대 (최근 순)")
    lines.append("")
    lines.append("| 날짜 | 자산 | 종류 | 가격 | 방향 | 원문 표기 |")
    lines.append("|---|---|---|---|---|---|")
    for it in payload["levels"][:40]:
        price = f"{it['price']:,.0f}"
        lines.append(
            f"| {it['date']} | {it['asset']} | {it['kind']} | {price} | "
            f"{'롱' if it['direction'] == 'long' else ('숏' if it['direction'] == 'short' else '')} | "
            f"`{it['price_text']}` |"
        )
    lines.append("")
    lines.append("## 최근 시황 문장 (가격 없이 방향만 말한 줄)")
    lines.append("")
    for v in payload["recent_views"][:15]:
        lines.append(f"- {v['date']} · {v['sentence']}")
    lines.append("")
    lines.append("## 읽는 법")
    lines.append("- 가격은 채널이 원문에 적은 표기(예: `82.8K`)를 그대로 숫자로 옮긴 값입니다. 해석·전망을 더하지 않았습니다.")
    lines.append("- 방향은 원문에 롱/숏 단어가 있을 때만 표시합니다.")
    lines.append("- 코봉 교육방은 실제 타점을 외부 링크(스레드·텔레그램)로 넘기는 경우가 많아, 숫자가 남은 메시지가 적습니다.")
    lines.append("")
    lines.append(f"_{payload['disclaimer']}_")
    lines.append("")
    md_text = "\n".join(lines)

    os.makedirs(os.path.dirname(md_path), exist_ok=True)
    backup(md_path)
    with open(md_path, "w", encoding="utf-8") as f:
        f.write(md_text)
    return JSON_PATH, md_path, len(md_text.encode("utf-8"))


def selftest():
    import server as S  # noqa: E402

    payload = json.load(open(JSON_PATH, encoding="utf-8"))
    assert payload.get("ok") is True, "JSON ok 값이 없습니다"
    conn = S._get_pg_connection("db5434.env")
    if conn is None:
        raise SystemExit("뉴스 원장에 연결하지 못했습니다.")
    problems = 0
    cache = {}
    try:
        cur = conn.cursor()
        for it in payload["levels"]:
            mid = it["msg_id"]
            if mid not in cache:
                cur.execute("SELECT content FROM raw_messages WHERE id = %s", (mid,))
                row = cur.fetchone()
                cache[mid] = row[0] if row else ""
            body = re.sub(r"\s+", " ", cache[mid] or "")
            if it["price_text"] not in body:
                print(f"✗ 원문에 없는 표기: {it['price_text']} (msg {mid})")
                problems += 1
            lo, hi = ASSET_RANGE[it["asset"]]
            if not (lo <= it["price"] <= hi):
                print(f"✗ 범위 밖 가격: {it['price']} ({it['asset']})")
                problems += 1
    finally:
        conn.close()
    print(f"검사 {len(payload['levels'])}건 · 문제 {problems}건 · 저장 위치 {JSON_PATH}")
    return 0 if problems == 0 else 1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--channels", default=",".join(DEFAULT_CHANNELS))
    ap.add_argument("--days", type=int, default=0)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--md", default=MD_PATH)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()

    if args.selftest:
        return selftest()

    channels = [c.strip() for c in args.channels.split(",") if c.strip()]
    payload = collect(channels, args.days)
    jp, mp, msize = write_outputs(payload, args.md)

    if args.json:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return 0

    st = payload["stats"]
    print(f"훑은 메시지 {payload['scanned']:,}건 · 버린 단문 {sum(payload['dropped'].values()):,}건 "
          f"({payload['dropped']})")
    print(f"이번 추가: 가격대 {payload['added_this_run']['levels']}건 · 시황 {payload['added_this_run']['views']}건")
    print(f"누적: 가격대 {st['levels']}건 {st['by_asset']} · 시황 {st['views']}건")
    print(f"종류별 {st['by_kind']}")
    print(f"월별 {st['by_month']}")
    print(f"저장: {jp} · {mp} ({msize:,}B)")
    for it in payload["latest_levels"][:8]:
        print(f"  {it['date']} {it['asset']} {it['kind']} {it['price']:,.0f} ({it['price_text']})")
    return 0


if __name__ == "__main__":
    sys.exit(main())
