#!/usr/bin/env python3
import argparse
import datetime
import json
import os
import re

ENV_PATH = os.path.expanduser("~/.hermes/runtime/config/db5434.env")
DATA_DIR = os.path.expanduser("~/.hermes/services/runtime/dashboard/data")
HOLDING_JSON = os.path.join(DATA_DIR, "holding_matches.json")
CROSS_JSON = os.path.join(DATA_DIR, "cross_verify.json")

CHANNEL_GROUPS = [
    ("자산제곱", ["assets_x2"]),
    ("차분남", ["chavoonnam", "3431183638"]),
    ("코봉", ["cobong_edu", "cobong_brother", "cobongbro7"]),
    ("지텐", ["jiten", "jiten_edu"]),
]
CH_TO_GROUP = {ch: grp for grp, chs in CHANNEL_GROUPS for ch in chs}
ALL_CHANNELS = list(CH_TO_GROUP.keys())

WATCHLIST = [
    ("NVDA", "엔비디아", True, r"(엔비디아|NVDA|NVIDIA)"),
    ("TSLA", "테슬라", True, r"(테슬라|TSLA|Tesla)"),
    ("GOOGL", "구글/알파벳", True, r"(구글|알파벳|GOOGL|Alphabet)"),
    ("BTC", "비트코인", True, r"(비트코인|\bBTC\b|Bitcoin)"),
    ("005380", "현대차", True, r"(현대차|현대자동차|005380)"),
    ("005930", "삼성전자", True, r"(삼성전자|005930)"),
    ("TQQQ", "TQQQ", True, r"(\bTQQQ\b)"),
    ("SOXL", "SOXL", False, r"(\bSOXL\b)"),
    ("PLTR", "팔란티어", False, r"(팔란티어|PLTR|Palantir)"),
    ("AVGO", "브로드컴", False, r"(브로드컴|AVGO|Broadcom)"),
    ("MU", "마이크론", False, r"(마이크론|\bMU\b|Micron)"),
    ("AAPL", "애플", False, r"(애플|AAPL|Apple)"),
    ("MSFT", "마이크로소프트", False, r"(마이크로소프트|\bMSFT\b|Microsoft)"),
    ("AMZN", "아마존", False, r"(아마존|AMZN|Amazon)"),
]

MACRO_TOPICS = [
    ("MACRO_RATE", "FOMC·금리·국채", r"(FOMC|연준|파월|금리\s*인하|금리\s*동결|국채금리|10년물)"),
    ("MACRO_FX", "환율·엔캐리", r"(달러/원|원달러|환율|엔캐리|엔화|BOJ|일본은행)"),
    ("MACRO_AI", "AI·반도체 업황", r"(HBM|파운드리|데이터센터|AI\s*반도체|필라델피아\s*반도체)"),
    ("MACRO_GEO", "셧다운·관세·지정학", r"(셧다운|관세|트럼프|지정학|중동|러시아|우크라이나)"),
]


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


def run(days: int = 14):
    os.makedirs(DATA_DIR, exist_ok=True)
    pg = connect_pg()
    with pg.cursor() as cur:
        cur.execute(
            "SELECT id, channel_username, telegram_message_id, created_at, content "
            "FROM raw_messages WHERE channel_username = ANY(%s) "
            "AND created_at > now() - (%s || ' days')::interval "
            "ORDER BY created_at DESC",
            (ALL_CHANNELS, str(days)),
        )
        rows = cur.fetchall()
    pg.close()

    by_ticker = {}
    daily_topics = {}

    for rid, ch, mid, created_at, content in rows:
        if not content:
            continue
        grp = CH_TO_GROUP.get(ch, ch)
        txt = re.sub(r"\s+", " ", content).strip()
        if len(txt) < 15:
            continue
        date_str = created_at.strftime("%Y-%m-%d")
        url = f"https://t.me/{ch}/{mid}" if mid else ""
        snippet = txt[:160].rstrip() + ("…" if len(txt) > 160 else "")
        ev = {
            "source_id": rid,
            "channel": grp,
            "raw_channel": ch,
            "created_at": created_at.strftime("%Y-%m-%d %H:%M"),
            "snippet": snippet,
            "source_url": url,
        }

        for ticker, name_ko, is_core, pat in WATCHLIST:
            if re.search(pat, txt):
                ent = by_ticker.setdefault(ticker, {
                    "ticker": ticker,
                    "name_ko": name_ko,
                    "is_core": is_core,
                    "channels": set(),
                    "mentions": 0,
                    "latest": [],
                })
                ent["channels"].add(grp)
                ent["mentions"] += 1
                if len(ent["latest"]) < 2:
                    ent["latest"].append(ev)

                dk = (date_str, ticker, name_ko)
                d_ent = daily_topics.setdefault(dk, {"channels": {}, "date": date_str, "key": ticker, "label": f"{name_ko} ({ticker})"})
                if grp not in d_ent["channels"]:
                    d_ent["channels"][grp] = ev

        for mkey, mlabel, mpat in MACRO_TOPICS:
            if re.search(mpat, txt):
                dk = (date_str, mkey, mlabel)
                d_ent = daily_topics.setdefault(dk, {"channels": {}, "date": date_str, "key": mkey, "label": mlabel})
                if grp not in d_ent["channels"]:
                    d_ent["channels"][grp] = ev

    holding_items = []
    for ent in by_ticker.values():
        chs = sorted(ent["channels"])
        holding_items.append({
            "ticker": ent["ticker"],
            "name_ko": ent["name_ko"],
            "is_core": ent["is_core"],
            "channel_count": len(chs),
            "channels": chs,
            "mentions": ent["mentions"],
            "latest": ent["latest"],
        })
    holding_items.sort(key=lambda x: (-x["channel_count"], -int(x["is_core"]), -x["mentions"], x["ticker"]))

    cross_items = []
    for (_, _, _), d_ent in daily_topics.items():
        if len(d_ent["channels"]) >= 2:
            chs = sorted(d_ent["channels"].keys())
            evidences = [d_ent["channels"][c] for c in chs]
            cross_items.append({
                "date": d_ent["date"],
                "key": d_ent["key"],
                "label": d_ent["label"],
                "confidence": "높음",
                "channel_count": len(chs),
                "channels": chs,
                "evidences": evidences,
            })
    cross_items.sort(key=lambda x: (x["date"], x["channel_count"]), reverse=True)

    now_str = datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S KST")
    holding_payload = {
        "ok": True,
        "generated_at": now_str,
        "window_days": days,
        "message_count": len(rows),
        "items": holding_items[:10],
    }
    cross_payload = {
        "ok": True,
        "generated_at": now_str,
        "window_days": days,
        "message_count": len(rows),
        "items": cross_items[:10],
    }

    with open(HOLDING_JSON, "w", encoding="utf-8") as f:
        json.dump(holding_payload, f, ensure_ascii=False, indent=2)
    with open(CROSS_JSON, "w", encoding="utf-8") as f:
        json.dump(cross_payload, f, ensure_ascii=False, indent=2)

    return holding_payload, cross_payload


def selftest():
    with open(HOLDING_JSON, encoding="utf-8") as f:
        h = json.load(f)
    with open(CROSS_JSON, encoding="utf-8") as f:
        c = json.load(f)
    pg = connect_pg()
    evs = []
    for it in h["items"]:
        evs.extend(it["latest"])
    for it in c["items"]:
        evs.extend(it["evidences"])
    ok = 0
    with pg.cursor() as cur:
        for ev in evs:
            cur.execute("SELECT content FROM raw_messages WHERE id=%s", (ev["source_id"],))
            row = cur.fetchone()
            assert row is not None, f"missing id {ev['source_id']}"
            norm = re.sub(r"\s+", " ", (row[0] or "")).strip()
            head = ev["snippet"].rstrip("…")
            assert head in norm, f"snippet mismatch for {ev['source_id']}"
            ok += 1
    pg.close()
    print(f"SIGNALS_SELFTEST_OK verified={ok}/{len(evs)}")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--selftest", action="store_true")
    args = ap.parse_args()
    if args.selftest:
        selftest()
    else:
        hp, cp = run(args.days)
        print(f"SIGNALS_OK scanned={hp['message_count']} holdings={len(hp['items'])} cross_verified={len(cp['items'])}")
