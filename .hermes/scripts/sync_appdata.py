#!/usr/bin/env python3
"""공부앱 오답노트·학습이력, 투자 매매일지, 백테스트 요약을 PersonalOS Postgres로 동기화.

- 원본 JSON 파일은 읽기만 한다(쓰지 않음). 파일 읽기 폴백은 그대로 유지된다.
- 여러 번 돌려도 결과가 같다(idempotent). 바뀐 행만 갱신한다.
- 사용: python3 sync_appdata.py [--dry-run]
"""
import argparse
import hashlib
import json
import os
import sys
from datetime import datetime, timezone

DASH = os.environ.get("DASHBOARD_DIR", "/home/fred9303/.hermes/services/runtime/dashboard")
DATA = os.path.join(DASH, "data")
DSN = os.environ.get("PERSONALOS_DSN", "host=localhost port=5435 dbname=personalos user=osuser")


def _load(path):
    if not os.path.exists(path):
        return None
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def _sha(path):
    if not os.path.exists(path):
        return None
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _ts(v):
    if not v:
        return None
    try:
        return datetime.fromisoformat(str(v).replace("Z", "+00:00"))
    except Exception:
        return None


def _d(v):
    if not v:
        return None
    s = str(v)[:10]
    try:
        datetime.strptime(s, "%Y-%m-%d")
        return s
    except Exception:
        return None


def _num(v):
    try:
        return float(v) if v is not None and v != "" else None
    except Exception:
        return None


def collect():
    out = {}

    # 1) 오답노트
    p = os.path.join(DATA, "study_wrong_notes.json")
    d = _load(p) or {}
    items = d.get("items") or {}
    rows = []
    if isinstance(items, dict):
        it = items.items()
    else:
        it = [(x.get("id"), x) for x in items if isinstance(x, dict)]
    for key, v in it:
        if not isinstance(v, dict):
            continue
        nid = str(v.get("id") or key)
        if not nid:
            continue
        rows.append((
            nid, v.get("subject"), v.get("source"), v.get("section"),
            v.get("q"), v.get("a"), v.get("picked"), v.get("why"),
            int(v.get("wrong_count") or 1), _ts(v.get("ts")),
            json.dumps(v, ensure_ascii=False),
        ))
    out["wrong_notes"] = {"path": p, "rows": rows}

    # 2) 학습이력
    p = os.path.join(DATA, "study_attempts.json")
    d = _load(p) or {}
    rows = []
    for i, v in enumerate(d.get("items") or []):
        if not isinstance(v, dict):
            continue
        key = v.get("id") or v.get("key") or "idx-%d" % i
        rows.append((str(key), json.dumps(v, ensure_ascii=False)))
    out["study_attempts"] = {"path": p, "rows": rows}

    # 3) 투자 매매일지
    p = os.path.join(DATA, "invest_journal.json")
    d = _load(p) or {}
    rows = []
    for i, v in enumerate(d.get("items") or []):
        if not isinstance(v, dict):
            continue
        key = v.get("id") or v.get("key") or "idx-%d" % i
        reason = v.get("reason") or v.get("memo") or v.get("note") or ""
        if isinstance(reason, (dict, list)):
            reason = json.dumps(reason, ensure_ascii=False)
        rows.append((
            str(key), v.get("symbol"), v.get("side"),
            _d(v.get("date") or v.get("traded_on") or v.get("ts")),
            _num(v.get("price")), _num(v.get("qty") or v.get("quantity")),
            str(reason)[:2000] if reason else None,
            json.dumps(v, ensure_ascii=False),
        ))
    out["invest_journal"] = {"path": p, "rows": rows}

    # 4) 백테스트 요약
    p = os.path.join(DATA, "invest_backtest.json")
    d = _load(p) or {}
    rows = []
    if d:
        gen = d.get("generated_at")
        key = "run-%s" % (gen or "latest")
        syms = d.get("symbols")
        rows.append((
            key, _ts(gen), _d(d.get("start")), _d(d.get("end")),
            _num(d.get("initial_cash")),
            len(syms) if isinstance(syms, (list, dict)) else None,
            json.dumps(d, ensure_ascii=False),
        ))
    out["backtest_runs"] = {"path": p, "rows": rows}
    return out


UPSERT = {
    "wrong_notes": ("""INSERT INTO public.app_wrong_notes
        (note_id,subject,source,section,question,answer,picked,why,wrong_count,first_ts,payload,synced_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s,%s::jsonb,now())
        ON CONFLICT (note_id) DO UPDATE SET subject=EXCLUDED.subject, source=EXCLUDED.source,
          section=EXCLUDED.section, question=EXCLUDED.question, answer=EXCLUDED.answer,
          picked=EXCLUDED.picked, why=EXCLUDED.why, wrong_count=EXCLUDED.wrong_count,
          first_ts=EXCLUDED.first_ts, payload=EXCLUDED.payload, synced_at=now()"""),
    "study_attempts": ("""INSERT INTO public.app_study_attempts (attempt_key,payload,synced_at)
        VALUES (%s,%s::jsonb,now())
        ON CONFLICT (attempt_key) DO UPDATE SET payload=EXCLUDED.payload, synced_at=now()"""),
    "invest_journal": ("""INSERT INTO public.app_invest_journal
        (entry_key,symbol,side,traded_on,price,quantity,reason_text,payload,synced_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s::jsonb,now())
        ON CONFLICT (entry_key) DO UPDATE SET symbol=EXCLUDED.symbol, side=EXCLUDED.side,
          traded_on=EXCLUDED.traded_on, price=EXCLUDED.price, quantity=EXCLUDED.quantity,
          reason_text=EXCLUDED.reason_text, payload=EXCLUDED.payload, synced_at=now()"""),
    "backtest_runs": ("""INSERT INTO public.app_backtest_runs
        (run_key,generated_at,period_start,period_end,initial_cash,symbol_count,payload,synced_at)
        VALUES (%s,%s,%s,%s,%s,%s,%s::jsonb,now())
        ON CONFLICT (run_key) DO UPDATE SET generated_at=EXCLUDED.generated_at,
          period_start=EXCLUDED.period_start, period_end=EXCLUDED.period_end,
          initial_cash=EXCLUDED.initial_cash, symbol_count=EXCLUDED.symbol_count,
          payload=EXCLUDED.payload, synced_at=now()"""),
}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()
    data = collect()
    summary = []
    if args.dry_run:
        for name, v in data.items():
            summary.append((name, len(v["rows"]), "dry-run"))
        for s in summary:
            print("DRY %-16s rows=%d" % (s[0], s[1]))
        return 0

    import psycopg2
    conn = psycopg2.connect(DSN)
    conn.autocommit = False
    try:
        with conn.cursor() as cur:
            for name, v in data.items():
                sql = UPSERT[name]
                for row in v["rows"]:
                    cur.execute(sql, row)
                mtime = None
                if os.path.exists(v["path"]):
                    mtime = datetime.fromtimestamp(os.path.getmtime(v["path"]), tz=timezone.utc)
                cur.execute(
                    "INSERT INTO public.app_sync_log (dataset,source_path,source_mtime,source_sha256,rows_upserted)"
                    " VALUES (%s,%s,%s,%s,%s)",
                    (name, v["path"], mtime, _sha(v["path"]), len(v["rows"])))
                print("OK   %-16s rows=%d" % (name, len(v["rows"])))
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
