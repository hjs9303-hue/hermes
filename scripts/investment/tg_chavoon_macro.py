#!/usr/bin/env python3
import argparse
import datetime
import hashlib
import json
import os
import re
import sqlite3

DB_PATH = os.path.expanduser("~/.hermes/data/chavoon_macro.sqlite3")
JSON_PATH = os.path.expanduser("~/.hermes/data/chavoon_macro.json")
MD_PATH = "/mnt/nas_10tb/hermes/02_투자_자산/리서치/차분남_거시리스크_요약.md"
ENV_PATH = os.path.expanduser("~/.hermes/runtime/config/db5434.env")

CHANNELS = ["chavoonnam", "3431183638"]

NOISE_PAT = re.compile(
    r"(관점방\s*리셋|10명만|레퍼럴|가입\s*링크|광고\s*문의|무료\s*입장|선착순|파트너스\s*코드)"
)

CATEGORIES = [
    ("셧다운/재정", re.compile(r"(셧다운|임시예산안|예산안|부채한도|재정)")),
    ("금리/연준/유동성", re.compile(r"(금리|연준|FOMC|점도표|유동성|지준|RMP|국채|파월|워시|매파|비둘기)")),
    ("물가/경기", re.compile(r"(CPI|PPI|PCE|인플레|고용|실업|소매판매|PMI|GDP|경기침체|하락장|소비자심리)")),
    ("지정학/관세", re.compile(r"(전쟁|이란|중동|우크라이나|러시아|관세|트럼프|시진핑|중국|수출통제|청문회)")),
]

RISK_UP_PAT = re.compile(r"(위기|경고|우려|갈등|전쟁|인상|매파|압력|하락장|급락|폐쇄|위험|부담|긴축|지속)")
RISK_DN_PAT = re.compile(r"(넘겼다|해소|완화|통과|하회|부합|안정|합의|반등)")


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
        "CREATE TABLE IF NOT EXISTS chavoon_macro_items ("
        "msg_hash TEXT PRIMARY KEY, source_id INTEGER, channel TEXT, created_at TEXT, "
        "categories TEXT, risk_hits INTEGER, relief_hits INTEGER, delta_score INTEGER, "
        "snippet TEXT, source_url TEXT)"
    )
    conn.commit()


def classify_message(text: str):
    cats = [name for name, pat in CATEGORIES if pat.search(text)]
    if not cats:
        return None
    risk_hits = len(RISK_UP_PAT.findall(text))
    relief_hits = len(RISK_DN_PAT.findall(text))
    delta = risk_hits * 6 - relief_hits * 4
    return cats, risk_hits, relief_hits, delta


def run(days: int = 14):
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    pg = connect_pg()
    sq = sqlite3.connect(DB_PATH, timeout=15)
    init_sqlite(sq)

    rows = []
    with pg.cursor() as cur:
        cur.execute(
            "SELECT id, channel_username, telegram_message_id, created_at, content "
            "FROM raw_messages WHERE channel_username = ANY(%s) "
            "AND created_at > now() - (%s || ' days')::interval ORDER BY created_at DESC",
            (CHANNELS, str(days)),
        )
        raw_rows = cur.fetchall()
    pg.close()

    added = 0
    for rid, ch, mid, created_at, content in raw_rows:
        txt = re.sub(r"\s+", " ", (content or "")).strip()
        if len(txt) < 15 or NOISE_PAT.search(txt):
            continue
        cls = classify_message(txt)
        if not cls:
            continue
        cats, risk_hits, relief_hits, delta = cls
        msg_hash = hashlib.sha256(f"{rid}:{ch}:{created_at}".encode()).hexdigest()[:16]
        snippet = txt[:220].rstrip() + ("…" if len(txt) > 220 else "")
        url = f"https://t.me/{ch}/{mid}" if ch != "3431183638" and mid else ""
        ts_str = created_at.strftime("%Y-%m-%d %H:%M:%S")
        cur_sq = sq.execute("SELECT 1 FROM chavoon_macro_items WHERE msg_hash=?", (msg_hash,))
        if not cur_sq.fetchone():
            added += 1
        sq.execute(
            "INSERT OR REPLACE INTO chavoon_macro_items "
            "(msg_hash, source_id, channel, created_at, categories, risk_hits, relief_hits, delta_score, snippet, source_url) "
            "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (msg_hash, rid, ch, ts_str, ",".join(cats), risk_hits, relief_hits, delta, snippet, url),
        )
        rows.append({
            "source_id": rid,
            "channel": ch,
            "created_at": ts_str,
            "categories": cats,
            "risk_hits": risk_hits,
            "relief_hits": relief_hits,
            "delta_score": delta,
            "snippet": snippet,
            "source_url": url,
        })
    sq.commit()

    cat_stats = {name: {"count": 0, "risk_hits": 0, "relief_hits": 0, "delta": 0} for name, _ in CATEGORIES}
    total_delta = 0
    for r in rows:
        total_delta += r["delta_score"]
        for c in r["categories"]:
            cat_stats[c]["count"] += 1
            cat_stats[c]["risk_hits"] += r["risk_hits"]
            cat_stats[c]["relief_hits"] += r["relief_hits"]
            cat_stats[c]["delta"] += r["delta_score"]

    score = max(0, min(100, 50 + total_delta))
    level = "높음(경계)" if score >= 65 else ("보통(중립)" if score >= 40 else "낮음(완화)")

    payload = {
        "updated_at": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S KST"),
        "window_days": days,
        "raw_scanned": len(raw_rows),
        "macro_matched": len(rows),
        "added": added,
        "risk_score": score,
        "risk_level": level,
        "formula": "기준 50 + Σ(위험키워드×6 - 완화키워드×4), 0~100 클램프",
        "category_stats": cat_stats,
        "items": rows[:25],
    }

    with open(JSON_PATH, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, indent=2)

    md_lines = [
        "# 차분남 거시·지정학·셧다운 리스크 요약",
        "",
        f"- 갱신: {payload['updated_at']} · 최근 {days}일 원장 스캔 {len(raw_rows)}건 중 거시 매칭 {len(rows)}건",
        f"- **규칙 기반 리스크 스코어: {score} / 100 ({level})**",
        f"- 산식: `{payload['formula']}` (실제 수집 문장의 키워드 빈도 기반, 임의 해석 없음)",
        "",
        "## 카테고리별 집계",
        "| 카테고리 | 건수 | 위험 키워드 | 완화 키워드 | 순변동 |",
        "| --- | ---: | ---: | ---: | ---: |",
    ]
    for name, st in cat_stats.items():
        md_lines.append(f"| {name} | {st['count']} | {st['risk_hits']} | {st['relief_hits']} | {st['delta']:+d} |")

    md_lines.extend(["", "## 최근 주요 거시 메시지 (최대 12건)"])
    for r in rows[:12]:
        cats_txt = ", ".join(r["categories"])
        link_txt = f" · [원문]({r['source_url']})" if r["source_url"] else ""
        md_lines.append(f"- **{r['created_at'][:16]}** [{cats_txt}] (위험 {r['risk_hits']}/완화 {r['relief_hits']}) — {r['snippet']}{link_txt}")

    md_lines.extend(["", "> 정보 제공용 원문 요약입니다. 투자 조언이 아닙니다."])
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
    with pg.cursor() as cur:
        for item in data["items"]:
            cur.execute("SELECT content FROM raw_messages WHERE id=%s", (item["source_id"],))
            row = cur.fetchone()
            assert row is not None, f"missing source_id {item['source_id']}"
            norm = re.sub(r"\s+", " ", (row[0] or "")).strip()
            head = item["snippet"].rstrip("…")
            assert head in norm, f"snippet mismatch for {item['source_id']}"
            ok += 1
    pg.close()
    print(f"SELFTEST_OK matched={ok}/{len(data['items'])} score={data['risk_score']}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=14)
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
            print(f"CHAVOON_MACRO_OK scanned={res['raw_scanned']} matched={res['macro_matched']} added={res['added']} score={res['risk_score']} ({res['risk_level']})")
