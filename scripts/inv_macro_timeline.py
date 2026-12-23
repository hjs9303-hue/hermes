#!/usr/bin/env python3
"""연준 유동성·금리·CPI·FOMC 거시 이벤트 타임라인 누적 DB (keyring_3 / 261212-121).

수집 원장(raw_messages, db5434)에서 거시 일정·이벤트 문장만 뽑아
SQLite에 누적 저장하고, 최신 Markdown 타임라인을 다시 그린다.

원칙
- 실제 수집 원문에서 날짜·시간·키워드가 확인된 것만 넣는다. 추정해서 채우지 않는다.
- 같은 이벤트는 (날짜, 시각, 키워드, 출처 메시지) 기준으로 중복 저장하지 않는다.
- /mnt/nas_10tb/인우 및 flag 경로는 읽지도 쓰지도 않는다.
"""
import argparse
import datetime
import json
import os
import re
import sqlite3
import sys
from pathlib import Path

DASH = "/home/fred9303/.hermes/services/runtime/dashboard"
sys.path.insert(0, DASH)
import server as S  # noqa: E402

# NAS(CIFS) 위 SQLite는 잠금이 안 잡혀 "database is locked"가 난다.
# 누적 DB는 로컬 홈에 두고, 사람이 보는 Markdown만 NAS에 쓴다.
DB_PATH = os.path.expanduser("~/.hermes/data/macro_events.sqlite3")
MD_PATH = "/mnt/nas_10tb/hermes/02_투자_자산/리서치/거시이벤트_타임라인.md"

# 거시 이벤트 키워드 → 분류
KINDS = [
    ("FOMC", r"(FOMC|연방공개시장위원회)"),
    ("금리결정", r"(금리\s*결정|기준금리|금리\s*인하|금리\s*인상|정책금리)"),
    ("연준발언", r"(연준\s*의장|파월|기자회견|연설|의사록)"),
    ("유동성", r"(RMP|지급준비금\s*관리\s*매입|역레포|양적\s*긴축|양적\s*완화|QT|QE|유동성)"),
    ("물가", r"(CPI|소비자물가|PCE|근원물가|생산자물가|PPI)"),
    ("고용", r"(고용보고서|비농업|실업률|신규실업수당)"),
    ("국채", r"(국채\s*입찰|국채금리|10년물|2년물|장단기)"),
    ("성장", r"(GDP|경상수지|무역수지|소매판매|ISM)"),
]

DATE_SLASH = re.compile(r"(\d{1,2})\s*/\s*(\d{1,2})(?:\s*\(\s*[월화수목금토일]\s*\))?")
DATE_KOR = re.compile(r"(\d{1,2})\s*월\s*(\d{1,2})\s*일")
DATE_ISO = re.compile(r"(20\d{2})-(\d{2})-(\d{2})")
# "22년 12월 14일"처럼 연도가 붙은 과거 표기를 먼저 잡아 잘못된 연도 보정을 막는다.
DATE_KR_YEAR = re.compile(r"(\d{2,4})\s*년\s*(\d{1,2})\s*월\s*(\d{1,2})\s*일")
TIME = re.compile(r"(\d{1,2}):(\d{2})")
BULLET = re.compile(r"📌|•|▶|✔|✅|\n")

NOISE = re.compile(r"(광고문의|레퍼럴|가입링크|무료입장|선착순|타점방|리마인드)")


def kind_of(text):
    if not isinstance(text, str):
        return []
    hits = [k for k, pat in KINDS if re.search(pat, text, re.I)]
    return hits


def year_for(month, ref):
    year = ref.year
    if month - ref.month > 6:
        year -= 1
    elif ref.month - month > 6:
        year += 1
    return year


def extract(text, ref_dt):
    """문장 하나에서 (날짜, 시각, 분류) 후보를 뽑는다."""
    out = []
    if not isinstance(text, str) or not hasattr(ref_dt, "year"):
        return out
    kinds = kind_of(text)
    if not kinds:
        return out
    dates = []
    for m in DATE_ISO.finditer(text):
        y, mo, d = (int(x) for x in m.groups())
        dates.append((y, mo, d))
    for m in DATE_KR_YEAR.finditer(text):
        y, mo, d = (int(m.group(1)), int(m.group(2)), int(m.group(3)))
        if y < 100:
            y += 2000
        if 1 <= mo <= 12 and 1 <= d <= 31:
            dates.append((y, mo, d))
    if not dates:
        for m in DATE_SLASH.finditer(text):
            mo, d = int(m.group(1)), int(m.group(2))
            if 1 <= mo <= 12 and 1 <= d <= 31:
                dates.append((year_for(mo, ref_dt), mo, d))
    if not dates:
        for m in DATE_KOR.finditer(text):
            # "22년 12월 14일"의 일부를 잘라 쓰지 않도록 앞에 연도 표기가 붙은 경우는 건너뛴다.
            if re.search(r"\d{2,4}\s*년\s*$", text[: m.start()]):
                continue
            mo, d = int(m.group(1)), int(m.group(2))
            if 1 <= mo <= 12 and 1 <= d <= 31:
                dates.append((year_for(mo, ref_dt), mo, d))
    if not dates:
        return out
    times = [(h, mi) for h, mi in TIME.findall(text)
             if int(h) <= 23 and int(mi) <= 59]
    for (y, mo, d) in dates:
        try:
            dt = datetime.date(y, mo, d)
        except ValueError:
            continue
        out.append({"date": dt, "times": times, "kinds": kinds})
    return out


def scan(days):
    conn = S._get_pg_connection("db5434.env")
    if conn is None:
        raise SystemExit("수집 원장에 연결하지 못했습니다.")
    cur = conn.cursor()
    cur.execute(
        """
        SELECT channel_username, telegram_message_id, content, created_at
        FROM raw_messages
        WHERE created_at > now() - (%s || ' days')::interval
          AND content ~* '(FOMC|연준|CPI|PCE|RMP|지급준비금|기준금리|금리 결정|국채|GDP|고용보고서)'
        ORDER BY created_at DESC
        """,
        (str(days),),
    )
    rows = cur.fetchall()
    events = []
    for uname, mid, content, created in rows:
        if not isinstance(content, str) or not content or NOISE.search(content):
            continue
        ref = created or datetime.datetime.now()
        for chunk in BULLET.split(content):
            chunk = re.sub(r"\s+", " ", chunk).strip()
            if len(chunk) < 8 or len(chunk) > 400:
                continue
            for ev in extract(chunk, ref):
                times = ev["times"]
                events.append(
                    {
                        "event_date": ev["date"].isoformat(),
                        "event_time": f"{int(times[0][0]):02d}:{times[0][1]}" if times else "",
                        "kind": ",".join(ev["kinds"]),
                        "text": chunk[:300],
                        "source": uname or "",
                        "msg_id": mid,
                        "collected_at": ref.isoformat(timespec="seconds"),
                    }
                )
    return events


def init_db(db_path):
    Path(db_path).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(db_path, timeout=15)
    con.execute(
        """
        CREATE TABLE IF NOT EXISTS macro_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            event_date TEXT NOT NULL,
            event_time TEXT NOT NULL DEFAULT '',
            kind TEXT NOT NULL,
            text TEXT NOT NULL,
            source TEXT NOT NULL DEFAULT '',
            msg_id INTEGER,
            collected_at TEXT NOT NULL,
            first_seen TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
            UNIQUE(event_date, event_time, kind, text, source, msg_id)
        )
        """
    )
    con.commit()
    return con


def store(con, events):
    added = 0
    for e in events:
        cur = con.execute(
            """INSERT OR IGNORE INTO macro_events
               (event_date,event_time,kind,text,source,msg_id,collected_at)
               VALUES (?,?,?,?,?,?,?)""",
            (e["event_date"], e["event_time"], e["kind"], e["text"], e["source"], e["msg_id"], e["collected_at"]),
        )
        added += cur.rowcount
    con.commit()
    return added


def render(con, days=45):
    today = datetime.date.today()
    limit = (today + datetime.timedelta(days=days)).isoformat()
    floor = (today - datetime.timedelta(days=14)).isoformat()
    cur = con.execute(
        """SELECT event_date,event_time,kind,text,source,msg_id
           FROM macro_events WHERE event_date BETWEEN ? AND ?
           ORDER BY event_date, event_time""",
        (floor, limit),
    )
    rows = cur.fetchall()
    lines = ["# 거시 이벤트 타임라인 (연준·금리·물가·유동성)", ""]
    lines.append(f"- 갱신: {datetime.datetime.now():%Y-%m-%d %H:%M} KST · keyring_3 자동 누적")
    lines.append(f"- 범위: {floor} ~ {limit} (앞뒤 2주/6주)")
    lines.append("- 출처: 텔레그램 수집 원장에서 날짜·키워드가 확인된 문장만. 이 문서는 투자 조언이 아닙니다.")
    lines.append("- 한 문장에 날짜가 둘 이상이면 각 날짜에 따로 등록됩니다(예: '12월 11일 만료, 내년 3월 19일까지 연장').")
    lines.append("")
    by_date = {}
    for r in rows:
        by_date.setdefault(r[0], []).append(r)
    for d in sorted(by_date):
        lines.append(f"## {d}")
        lines.append("")
        for ev in by_date[d]:
            t = f"`{ev[1]}` " if ev[1] else ""
            link = f" · [원문](https://t.me/{ev[4]}/{ev[5]})" if ev[4] and ev[5] else ""
            lines.append(f"- {t}**{ev[2]}** — {ev[3]}{link}")
        lines.append("")
    if not rows:
        lines.append("- 기간 내 확인된 이벤트가 없습니다.")
    lines.append("")
    cur = con.execute("SELECT count(*), min(event_date), max(event_date) FROM macro_events")
    total, mn, mx = cur.fetchone()
    lines.append(f"---")
    lines.append(f"누적 이벤트 {total}건 · 최초 {mn} · 최근 {mx}")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7, help="원장 스캔 기간(일)")
    ap.add_argument("--db", default=DB_PATH)
    ap.add_argument("--md", default=MD_PATH)
    ap.add_argument("--json", action="store_true")
    args = ap.parse_args()
    for p in (args.db, args.md):
        if "인우" in p:
            raise SystemExit("금지 경로에는 쓰지 않습니다.")
    events = scan(args.days)
    con = init_db(args.db)
    added = store(con, events)
    md = render(con)
    Path(args.md).write_text(md, encoding="utf-8")
    if args.json:
        print(json.dumps({"scanned": len(events), "added": added, "db": args.db, "md": args.md}, ensure_ascii=False))
    else:
        print(f"scanned={len(events)} added={added} db={args.db} md={args.md}")


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
