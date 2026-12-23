#!/usr/bin/env python3
import argparse
import datetime
import hashlib
import json
import os
import re
import sqlite3

DB_PATH = os.path.expanduser("~/.hermes/data/earnings_db.sqlite3")
JSON_PATH = os.path.expanduser("~/.hermes/data/earnings_db.json")
MD_PATH = "/mnt/nas_10tb/hermes/02_투자_자산/리서치/빅테크_반도체_실적DB.md"
ENV_PATH = os.path.expanduser("~/.hermes/runtime/config/db5434.env")

CHANNELS = ["insidertracking", "tazastock", "moneythemestock", "assets_x2", "chavoonnam"]

TICKERS = [
    ("NVDA", "엔비디아", r"(엔비디아|NVDA|NVIDIA)"),
    ("MU", "마이크론", r"(마이크론|\bMU\b|Micron)"),
    ("AVGO", "브로드컴", r"(브로드컴|AVGO|Broadcom)"),
    ("ORCL", "오라클", r"(오라클|ORCL|Oracle)"),
    ("ADBE", "어도비", r"(어도비|ADBE|Adobe)"),
    ("TSLA", "테슬라", r"(테슬라|TSLA|Tesla)"),
    ("GOOGL", "구글/알파벳", r"(구글|알파벳|GOOGL|Alphabet)"),
    ("AAPL", "애플", r"(애플|AAPL|Apple)"),
    ("MSFT", "마이크로소프트", r"(마이크로소프트|\bMSFT\b|Microsoft)"),
    ("META", "메타", r"(메타|META|Meta)"),
    ("005930.KS", "삼성전자", r"(삼성전자|005930)"),
    ("005380.KS", "현대차", r"(현대차|005380)"),
    ("TSM", "TSMC", r"(TSMC|\bTSM\b|대만\s*TSMC)"),
    ("AMD", "AMD", r"(\bAMD\b)"),
    ("JBL", "자빌", r"(자빌|JBL|Jabil)"),
    ("LEN", "레나", r"(레나|LEN|Lennar)"),
]

EARNINGS_KW = re.compile(r"(실적|어닝|서프라이즈|컨센서스|가이던스|EPS|매출|발표\s*예정|장전:|장후:)")

DAY_MAP = {"월요일": 0, "화요일": 1, "수요일": 2, "목요일": 3, "금요일": 4}


def load_pg_env():
    env = {}
    with open(ENV_PATH, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env[k.strip()] = v.strip()
    return env


def connect_pg():
    import psycopg2
    env = load_pg_env()
    return psycopg2.connect(
        host=env.get("DB_HOST", "127.0.0.1"),
        port=env.get("DB_PORT", "5434"),
        dbname=env.get("DB_NAME", "hermes"),
        user=env.get("DB_USER", "hermes"),
        password=env.get("DB_PASSWORD", ""),
        connect_timeout=5,
    )


def init_sqlite(conn):
    conn.execute(
        "CREATE TABLE IF NOT EXISTS earnings_events ("
        "event_hash TEXT PRIMARY KEY, ticker TEXT, name_ko TEXT, kind TEXT, "
        "event_date TEXT, d_day TEXT, session_kst TEXT, consensus TEXT, "
        "result_status TEXT, source_id INTEGER, channel TEXT, created_at TEXT, "
        "snippet TEXT, source_url TEXT)"
    )
    conn.commit()


def next_monday(ref_date: datetime.date) -> datetime.date:
    days_ahead = (7 - ref_date.weekday()) % 7
    if days_ahead == 0:
        days_ahead = 7
    return ref_date + datetime.timedelta(days=days_ahead)


def parse_weekly_schedule(rid, ch, mid, created_at, content, today: datetime.date):
    items = []
    mon = next_monday(created_at.date())
    url = f"https://t.me/{ch}/{mid}" if mid else ""
    for line in content.splitlines():
        line = line.strip()
        m = re.match(r"^(월요일|화요일|수요일|목요일|금요일)\s*(장전|장후)\s*:\s*(.+)$", line)
        if not m:
            continue
        day_ko, sess, body = m.group(1), m.group(2), m.group(3).strip()
        if body == "없음":
            continue
        ev_date = mon + datetime.timedelta(days=DAY_MAP[day_ko])
        kst_date = ev_date + datetime.timedelta(days=1) if sess == "장후" else ev_date
        d_diff = (kst_date - today).days
        d_day = f"D-{d_diff}" if d_diff > 0 else ("D-Day" if d_diff == 0 else f"D+{abs(d_diff)}")
        sess_kst = f"{kst_date.strftime('%Y-%m-%d')} 새벽(KST) / 미 {ev_date.strftime('%m/%d')} {sess}"
        for part in [p.strip() for p in body.split(",")]:
            tm = re.search(r"\(([A-Z0-9.]+)\)", part)
            ticker = tm.group(1) if tm else part[:12]
            name_ko = re.sub(r"\s*\([^)]*\)", "", part).strip()
            items.append({
                "ticker": ticker,
                "name_ko": name_ko,
                "kind": "예정일정",
                "event_date": kst_date.strftime("%Y-%m-%d"),
                "d_day": d_day,
                "session_kst": sess_kst,
                "consensus": "미확인(원장 미수집)",
                "result_status": "발표 예정",
                "source_id": rid,
                "channel": ch,
                "created_at": created_at.strftime("%Y-%m-%d %H:%M:%S"),
                "snippet": line[:180],
                "source_url": url,
            })
    return items


def run(days: int = 30):
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    today = datetime.date.today()
    pg = connect_pg()
    sq = sqlite3.connect(DB_PATH, timeout=15)
    init_sqlite(sq)

    with pg.cursor() as cur:
        cur.execute(
            "SELECT id, channel_username, telegram_message_id, created_at, content "
            "FROM raw_messages WHERE channel_username = ANY(%s) "
            "AND created_at > now() - (%s || ' days')::interval "
            "ORDER BY created_at DESC",
            (CHANNELS, str(days)),
        )
        raw_rows = cur.fetchall()
    pg.close()

    records = []
    seen_sched = set()
    for rid, ch, mid, created_at, content in raw_rows:
        if not content:
            continue
        if ch == "insidertracking" and "차주 한국시간" in content and "장후:" in content:
            for it in parse_weekly_schedule(rid, ch, mid, created_at, content, today):
                key = (it["ticker"], it["event_date"])
                if key not in seen_sched:
                    seen_sched.add(key)
                    records.append(it)
            continue

        txt = re.sub(r"\s+", " ", content).strip()
        if not EARNINGS_KW.search(txt):
            continue
        for ticker, name_ko, pat_str in TICKERS:
            if re.search(pat_str, txt):
                url = f"https://t.me/{ch}/{mid}" if mid else ""
                ev_date = created_at.strftime("%Y-%m-%d")
                d_diff = (created_at.date() - today).days
                d_day = f"D+{abs(d_diff)}" if d_diff <= 0 else f"D-{d_diff}"
                status = "실적 상회 언급" if ("상회" in txt or "서프라이즈" in txt) else ("실적 하회 언급" if "하회" in txt else "실적/일정 언급")
                records.append({
                    "ticker": ticker,
                    "name_ko": name_ko,
                    "kind": "실적언급",
                    "event_date": ev_date,
                    "d_day": d_day,
                    "session_kst": "원장 수집일 기준",
                    "consensus": "미확인(원장 미수집)",
                    "result_status": status,
                    "source_id": rid,
                    "channel": ch,
                    "created_at": created_at.strftime("%Y-%m-%d %H:%M:%S"),
                    "snippet": txt[:180].rstrip() + ("…" if len(txt) > 180 else ""),
                    "source_url": url,
                })
                break

    added = 0
    for r in records:
        eh = hashlib.sha256(f"{r['ticker']}:{r['kind']}:{r['event_date']}:{r['source_id']}".encode()).hexdigest()[:16]
        if not sq.execute("SELECT 1 FROM earnings_events WHERE event_hash=?", (eh,)).fetchone():
            added += 1
        sq.execute(
            "INSERT OR REPLACE INTO earnings_events "
            "(event_hash, ticker, name_ko, kind, event_date, d_day, session_kst, consensus, result_status, source_id, channel, created_at, snippet, source_url) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (eh, r["ticker"], r["name_ko"], r["kind"], r["event_date"], r["d_day"], r["session_kst"],
             r["consensus"], r["result_status"], r["source_id"], r["channel"], r["created_at"], r["snippet"], r["source_url"]),
        )
    sq.commit()

    upcoming = [r for r in records if r["kind"] == "예정일정"]
    mentions = [r for r in records if r["kind"] == "실적언급"][:20]

    payload = {
        "updated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S KST"),
        "window_days": days,
        "raw_scanned": len(raw_rows),
        "upcoming_count": len(upcoming),
        "mentions_count": len(mentions),
        "added": added,
        "upcoming": upcoming,
        "mentions": mentions,
    }
    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    md_lines = [
        "# 주요 빅테크·반도체 실적 발표일(D-Day) 및 결과 DB",
        "",
        f"- 갱신: {payload['updated_at']} · 최근 {days}일 원장 스캔 {len(raw_rows)}건",
        "- 출처: `db5434.raw_messages` (`insidertracking`, `tazastock`, `moneythemestock`, `assets_x2`, `chavoonnam`). 미수집 컨센서스/수치는 `미확인(원장 미수집)`으로 표기.",
        "",
        "## 차주 예정 실적 일정 (KST 기준)",
        "| 종목 | 티커 | 발표일(KST) | D-Day | 컨센서스 | 출처 |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for r in upcoming:
        link = f"[원문]({r['source_url']})" if r["source_url"] else r["channel"]
        md_lines.append(f"| {r['name_ko']} | {r['ticker']} | {r['session_kst']} | **{r['d_day']}** | {r['consensus']} | {link} |")

    md_lines.extend([
        "",
        "## 최근 실적·어닝 관련 원장 기록 (최대 15건)",
        "| 날짜 | 종목 | 상태 | 요약 | 출처 |",
        "| --- | --- | --- | --- | --- |",
    ])
    for r in mentions[:15]:
        link = f"[원문]({r['source_url']})" if r["source_url"] else r["channel"]
        sn = r["snippet"].replace("|", "/")
        md_lines.append(f"| {r['event_date']} | {r['name_ko']} ({r['ticker']}) | {r['result_status']} | {sn[:100]} | {link} |")

    md_lines.extend(["", "> 정보 제공용 원장 DB입니다. 투자 조언이 아닙니다."])
    os.makedirs(os.path.dirname(MD_PATH), exist_ok=True)
    with open(MD_PATH, "w", encoding="utf-8") as f:
        f.write("\n".join(md_lines) + "\n")

    sq.close()
    return payload


def selftest():
    with open(JSON_PATH, encoding="utf-8") as f:
        data = json.load(f)
    pg = connect_pg()
    ok = 0
    all_items = data["upcoming"] + data["mentions"]
    with pg.cursor() as cur:
        for item in all_items:
            cur.execute("SELECT content FROM raw_messages WHERE id=%s", (item["source_id"],))
            row = cur.fetchone()
            assert row is not None, f"missing source_id {item['source_id']}"
            norm = re.sub(r"\s+", " ", (row[0] or "")).strip()
            head = item["snippet"].rstrip("…")
            assert head in norm, f"snippet mismatch for {item['source_id']}"
            ok += 1
    pg.close()
    print(f"EARNINGS_SELFTEST_OK matched={ok}/{len(all_items)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=30)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        selftest()
    else:
        res = run(args.days)
        if args.json:
            print(json.dumps(res, ensure_ascii=False, indent=2))
        else:
            print(f"EARNINGS_DB_OK scanned={res['raw_scanned']} upcoming={res['upcoming_count']} mentions={res['mentions_count']} added={res['added']}")
