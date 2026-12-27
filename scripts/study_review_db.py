#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261217-DB04 공부방 복습 DB — Postgres(pgvector 5434) 유사 문제 검색 + SQLite 오답 복습 주기.

- 문제은행(study_question_bank.json) 2587문항 -> 384차원 해시 char-3gram 벡터 -> pgvector `study_qvec`
- 오답노트(study_wrong_notes.json) -> SQLite `study_review.db` wrong 표 + 복습 주기(due_date)
- CLI: build | check | review [--limit N]
"""
import argparse, hashlib, json, math, os, sqlite3, sys, time
from datetime import date, datetime, timedelta
from pathlib import Path

DASH = Path("/home/fred9303/.hermes/services/runtime/dashboard")
DATA = DASH / "data"
BANK = DATA / "study_question_bank.json"
WRONG = Path(os.environ.get("STUDY_WRONG_PATH", DATA / "study_wrong_notes.json"))
SQLITE = Path(os.environ.get("STUDY_REVIEW_DB_PATH", DATA / "study_review.db"))
LAST_SOURCE_OK = True  # 261220-1112: 오답노트 파싱 성공 여부
ENV = Path("/home/fred9303/.hermes/runtime/config/db5434.env")
DIM = 384

INTERVAL_DAYS = {1: 1, 2: 3}   # wrong_count 1 -> 1일, 2 -> 3일, 3+ -> 7일
def _safe_count(n):
    # 261220-78: 숫자가 아닌 오답 횟수 하나로 복습 동기화 전체가 죽지 않게 1회로 본다
    # 261220-1391: 무한값은 OverflowError, 거대값은 SQLite 정수 범위를 넘으므로 1~999로 정리한다
    try:
        v=int(n or 1)
    except (TypeError, ValueError, OverflowError):
        return 1
    return max(1,min(999,v))
def interval_for(n):
    n = _safe_count(n)
    return INTERVAL_DAYS.get(n, 1 if n <= 0 else (7 if n >= 3 else 3))


def _env():
    d = {}
    # 261220-362: 설정 파일 없음·깨짐에 traceback으로 죽지 않게 빈 설정으로 본다
    try:
        _lines = ENV.read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return d
    for l in _lines:
        if "=" in l and not l.startswith("#"):
            k, v = l.split("=", 1)
            d[k.strip()] = v.strip().strip('"').strip("'")
    return d


def _norm_text(q, explain=""):
    s = (str(q or "") + " " + str(explain or "")).lower()
    return "".join(el for el in s if el.isalnum() or el == " ")


def vec_of(text, dim=DIM):
    """char 3-gram (공백 제거) 빈도 -> 해시 버킷 384차원 -> L2 정규화. 정수/실수 리스트."""
    s = "".join(el for el in str(text if text is not None else "").lower() if el.isalnum())
    v = [0.0] * dim
    if not s:
        return v
    for n in (2, 3):
        for i in range(0, max(0, len(s) - n + 1)):
            g = s[i:i + n]
            h = int(hashlib.md5(g.encode("utf-8")).hexdigest()[:8], 16)
            v[h % dim] += 1.0
    norm = math.sqrt(sum(x * x for x in v))
    if norm:
        v = [x / norm for x in v]
    return v


def vstr(v):
    return "[" + ",".join(f"{x:.6f}" for x in v) + "]"


def pg_conn():
    import psycopg2
    e = _env()
    # 261220-362: 설정이 비면 연결 traceback 대신 또렷한 FAIL
    if not e.get("DB_NAME"):
        print("FAIL 복습 DB 설정을 읽지 못했어요 — DB는 건드리지 않았어요", file=sys.stderr)
        raise SystemExit(1)
    cn = psycopg2.connect(host=e.get("DB_HOST", "127.0.0.1"), port=int(e.get("DB_PORT", 5432)),
                          dbname=e.get("DB_NAME"), user=e.get("DB_USER"), password=e.get("DB_PASSWORD"),
                          connect_timeout=4)
    cn.autocommit = True
    return cn


def build(limit=None):
    # 261220-362: 문제은행 없음·깨짐이면 DB를 건드리지 말고 FAIL
    try:
        bank = json.loads(BANK.read_text(encoding="utf-8"))
    except (OSError, ValueError, UnicodeDecodeError) as _e:
        print("FAIL 문제은행을 읽지 못했어요(%s) — DB는 건드리지 않았어요" % _e, file=sys.stderr)
        raise SystemExit(1)
    # 261220-138: 맨 위 모양이 깨져도(리스트/문자열) 전체가 죽지 않게
    if isinstance(bank, dict):
        items = bank.get("items") or []
    elif isinstance(bank, list):
        items = bank
    else:
        items = []
    if isinstance(items, dict):
        items = list(items.values())
    elif not isinstance(items, list):
        items = []
    if limit:
        items = items[:limit]
    # 261220-362: 쓸 문항이 없으면 빈 빌드로 DB를 건드리지 않는다
    if not items:
        print("FAIL 문제은행에 쓸 문항이 없어요 — DB는 건드리지 않았어요", file=sys.stderr)
        raise SystemExit(1)
    t0 = time.time()
    # 261220-1170: 쓸 행이 없으면 DB를 건드리지 않고, 중복 번호는 마지막 항목으로 합친다
    rows_by_qid = {}
    for it in items:
        if not isinstance(it, dict):
            continue
        qid = str(it.get("id") or "").strip()
        if not qid:
            continue
        txt = _norm_text(it.get("q"), it.get("explain"))
        rows_by_qid[qid] = (qid, str(it.get("subject") or ""), str(it.get("unit") or ""), vstr(vec_of(txt)))
    rows = list(rows_by_qid.values())
    if not rows:
        print("FAIL 문제은행에 쓸 문항이 없어요 — DB는 건드리지 않았어요", file=sys.stderr)
        raise SystemExit(1)
    cn = pg_conn(); cur = cn.cursor()
    cur.execute("CREATE EXTENSION IF NOT EXISTS vector")
    cur.execute("""CREATE TABLE IF NOT EXISTS study_qvec(
        qid TEXT PRIMARY KEY, subject TEXT, section TEXT,
        vec vector(384), updated_at TIMESTAMPTZ DEFAULT now())""")
    from psycopg2.extras import execute_values
    sql = "INSERT INTO study_qvec(qid,subject,section,vec) VALUES %s ON CONFLICT (qid) DO UPDATE SET subject=EXCLUDED.subject, section=EXCLUDED.section, vec=EXCLUDED.vec, updated_at=now()"
    execute_values(cur, sql, rows, template="(%s,%s,%s,%s::vector)", page_size=200)
    try:
        cur.execute("CREATE INDEX IF NOT EXISTS study_qvec_hnsw ON study_qvec USING hnsw (vec vector_cosine_ops)")
    except Exception as e:
        print("hnsw skip:", str(e)[:120])
    cur.execute("SELECT count(*) FROM study_qvec"); n = cur.fetchone()[0]
    print(f"[build] study_qvec {n}행 · {time.time()-t0:.2f}s (bank {len(items)})")
    return n


def sync_wrong_sqlite():
    """study_wrong_notes.json -> SQLite wrong 표. due_date = last_ts + interval(wrong_count)."""
    global LAST_SOURCE_OK
    try:
        w = json.loads(WRONG.read_text(encoding="utf-8"))
        parsed_ok = isinstance(w, (dict, list))
    except Exception:
        w = {}  # 261220-308: 오답노트 파일 없음·깨짐·빈 파일이면 빈 오답으로 본다
        parsed_ok = False
    LAST_SOURCE_OK = parsed_ok
    # 261220-138: 맨 위 모양이 깨져도(리스트/문자열) 동기화 전체가 죽지 않게
    if isinstance(w, dict):
        items = w.get("items") or {}
    elif isinstance(w, list):
        items = w
    else:
        items = {}
    # 261220-138: 항목 모양이 깨져도(리스트/null/문자열) 동기화 전체가 죽지 않게
    if isinstance(items, list):
        items = {str(x.get("id") or i): x for i, x in enumerate(items) if isinstance(x, dict)}
    elif not isinstance(items, dict):
        items = {}
    SQLITE.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(SQLITE), timeout=15)
    con.execute("""CREATE TABLE IF NOT EXISTS wrong(
        qid TEXT PRIMARY KEY, subject TEXT, section TEXT, q TEXT, a TEXT, picked TEXT, why TEXT,
        wrong_count INTEGER, first_ts TEXT, last_ts TEXT, interval_days INTEGER, due_date TEXT, updated_at TEXT)""")
    keep = []
    for qid, it in items.items():
        if not isinstance(it, dict):
            continue
        qid = str(qid)
        if qid.startswith("qa-") and not str(it.get("section") or ""):
            continue  # 261220-1112: 시험용 행은 복습에 내보내지 않는다
        keep.append(qid)
        wc = _safe_count(it.get("wrong_count"))
        ts = str(it.get("ts") or "")
        try:
            d = datetime.fromisoformat(ts).date()
        except Exception:
            d = date.today()
        due = (d + timedelta(days=interval_for(wc))).isoformat()
        con.execute("""INSERT INTO wrong(qid,subject,section,q,a,picked,why,wrong_count,first_ts,last_ts,interval_days,due_date,updated_at)
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
            ON CONFLICT(qid) DO UPDATE SET subject=excluded.subject, section=excluded.section, q=excluded.q, a=excluded.a,
              picked=excluded.picked, why=excluded.why, wrong_count=excluded.wrong_count,
              last_ts=excluded.last_ts, interval_days=excluded.interval_days, due_date=excluded.due_date, updated_at=excluded.updated_at""",
            (qid, str(it.get("subject") or ""), str(it.get("section") or ""), str(it.get("q") or ""),
             str(it.get("a") or ""), str(it.get("picked") or ""), str(it.get("why") or ""),
             wc, ts, ts, interval_for(wc), due, datetime.now().isoformat(timespec="seconds")))
    if parsed_ok:
        # 261220-1112: JSON에서 지운 오답은 DB에서도 지운다. 파싱 실패면 절대 지우지 않는다.
        if keep:
            con.execute("DELETE FROM wrong WHERE qid NOT IN (%s)" % ",".join("?" * len(keep)), keep)
        else:
            con.execute("DELETE FROM wrong")
    con.commit()
    n = con.execute("SELECT count(*) FROM wrong").fetchone()[0]
    due_n = con.execute("SELECT count(*) FROM wrong WHERE due_date <= date('now','localtime')").fetchone()[0]
    con.close()
    return n, due_n


def review(limit=8, k=3):
    """오답 중 복습 시점이 된 것 -> pgvector 유사 문제 k개씩."""
    t0 = time.time()
    n, due_n = sync_wrong_sqlite()
    con = sqlite3.connect(str(SQLITE), timeout=15); con.row_factory = sqlite3.Row
    rows = [dict(r) for r in con.execute(
        "SELECT * FROM wrong WHERE due_date <= date('now','localtime') ORDER BY wrong_count DESC, last_ts LIMIT ?", (limit,))]
    con.close()
    out = []
    if rows:
        cn = pg_conn(); cur = cn.cursor()
        for r in rows:
            cur.execute("SELECT vec::text FROM study_qvec WHERE qid=%s", (r["qid"],))
            got = cur.fetchone()
            sims = []
            if got:
                cur.execute("""SELECT qid, subject, section, 1-(vec <=> %s::vector) AS sim
                    FROM study_qvec WHERE qid <> %s ORDER BY vec <=> %s::vector LIMIT %s""",
                    (got[0], r["qid"], got[0], k))
                sims = [{"qid": a, "subject": b, "section": c, "sim": round(float(d), 3)} for a, b, c, d in cur.fetchall()]
            out.append({"qid": r["qid"], "subject": r["subject"], "section": r["section"], "wrong_count": r["wrong_count"],
                        "due": r["due_date"], "similar": sims})
        cn.close()
    ms = round((time.time() - t0) * 1000, 1)
    return {"ok": True, "source_ok": LAST_SOURCE_OK, "sqlite_wrong": n, "due": due_n, "limit": limit, "generated_ms": ms, "items": out}


def accuracy_sample(limit=20):
    """오답 qid 의 주제(section)·과목(subject)과 유사 top3 가 같은 비율."""
    res = review(limit=limit, k=3)
    tot = hit_sec = hit_sub = 0
    for it in res["items"]:
        for s in it["similar"]:
            tot += 1
            if s.get("section") and s.get("section") == it.get("section"):
                hit_sec += 1
            if s.get("subject") and it.get("subject") and s["subject"] == it["subject"]:
                hit_sub += 1
    return {"sample_items": len(res["items"]), "sim_pairs": tot,
            "same_section_rate": round(hit_sec / tot, 3) if tot else None,
            "same_subject_rate": round(hit_sub / tot, 3) if tot else None,
            "generated_ms": res["generated_ms"]}


# 261223-STUDY-014: py-fsrs 망각곡선(FSRS) 스케줄러 + 오늘의 복습 10문제 (부교공 운전직 전용)
# 261224-STUDY-WRONG-AUTO(EX3 슬롯3): 면접 과목 코드 추가 + 세부 과목명 정규화 + 오늘 복습 요약/목록
_ALLOWED_SUBJECTS = {"machine", "ncs", "law", "field", "interview"}


def normalize_subject(subject, default="machine"):
    """오답노트의 세부 과목(기계재료·NCS 수리능력·법령·면접 …)을 FSRS 과목 코드로 정리한다."""
    s = str(subject or "").strip()
    low = s.lower()
    if low in _ALLOWED_SUBJECTS:
        return low
    if "면접" in s or "interview" in low:
        return "interview"
    if "ncs" in low:
        return "ncs"
    if any(k in s for k in ("법령", "철도", "도시철도", "지방공기업")) or "law" in low:
        return "law"
    if "현장" in s or "field" in low:
        return "field"
    return default


def _is_korail(item):
    """코레일/KORAIL 타 과목 문항 여부 확인 (0건 유지)."""
    if not isinstance(item, dict):
        return False
    blob = " ".join(
        str(item.get(k) or "")
        for k in ("subject", "section", "source", "source_kind", "book", "unit", "q", "qid", "id")
    ).lower()
    return ("코레일" in blob) or ("korail" in blob)


def _fsrs_conn(db_path=None):
    p = Path(db_path) if db_path else SQLITE
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(p), timeout=15)
    con.execute("""CREATE TABLE IF NOT EXISTS fsrs_cards(
        qid TEXT PRIMARY KEY,
        subject TEXT NOT NULL DEFAULT 'machine',
        card_json TEXT NOT NULL,
        due TEXT NOT NULL,
        stability REAL,
        difficulty REAL,
        reps INTEGER DEFAULT 0,
        lapses INTEGER DEFAULT 0,
        last_rating TEXT,
        updated_at TEXT NOT NULL
    )""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_fsrs_due ON fsrs_cards(due)")
    return con


def _fsrs_rating_enum(fsrs_mod, rating_raw):
    key = str(rating_raw or "").strip().lower()
    mapping = {
        "again": fsrs_mod.Rating.Again,
        "다시 봄": fsrs_mod.Rating.Again,
        "다시": fsrs_mod.Rating.Again,
        "1": fsrs_mod.Rating.Again,
        "hard": fsrs_mod.Rating.Hard,
        "어려움": fsrs_mod.Rating.Hard,
        "2": fsrs_mod.Rating.Hard,
        "good": fsrs_mod.Rating.Good,
        "보통": fsrs_mod.Rating.Good,
        "3": fsrs_mod.Rating.Good,
        "easy": fsrs_mod.Rating.Easy,
        "완벽": fsrs_mod.Rating.Easy,
        "4": fsrs_mod.Rating.Easy,
    }
    return mapping.get(key), key


def _fsrs_interval_label(due_dt, now_dt):
    diff_sec = max(0, (due_dt - now_dt).total_seconds())
    if diff_sec < 3600:
        mins = max(1, round(diff_sec / 60))
        return f"{mins}분 뒤"
    if diff_sec < 86400:
        hrs = max(1, round(diff_sec / 3600))
        return f"{hrs}시간 뒤"
    days = max(1, round(diff_sec / 86400))
    return f"{days}일 뒤"


def fsrs_rate(qid, rating_raw, subject="machine", db_path=None):
    """문항 1건을 py-fsrs로 즉시 평가·갱신하고 다음 복습 일정을 반환한다."""
    import fsrs as _fsrs
    from datetime import timezone as _tz

    qid = str(qid or "").strip()[:160]
    if not qid:
        return {"ok": False, "error": "qid_required"}
    r_enum, r_key = _fsrs_rating_enum(_fsrs, rating_raw)
    if r_enum is None:
        return {"ok": False, "error": "invalid_rating"}
    subj = normalize_subject(subject, "machine")

    con = _fsrs_conn(db_path)
    try:
        row = con.execute("SELECT card_json FROM fsrs_cards WHERE qid=?", (qid,)).fetchone()
        card = _fsrs.Card.from_dict(json.loads(row[0])) if row else _fsrs.Card()
        sched = _fsrs.Scheduler()
        now_utc = datetime.now(_tz.utc)
        card_next, _log = sched.review_card(card, r_enum, now_utc)
        cdict = card_next.to_dict()
        due_iso = card_next.due.isoformat()
        now_iso = now_utc.isoformat(timespec="seconds")
        con.execute(
            """INSERT INTO fsrs_cards(qid, subject, card_json, due, stability, difficulty, reps, lapses, last_rating, updated_at)
               VALUES(?,?,?,?,?,?,?,?,?,?)
               ON CONFLICT(qid) DO UPDATE SET
                 subject=excluded.subject,
                 card_json=excluded.card_json,
                 due=excluded.due,
                 stability=excluded.stability,
                 difficulty=excluded.difficulty,
                 reps=excluded.reps,
                 lapses=excluded.lapses,
                 last_rating=excluded.last_rating,
                 updated_at=excluded.updated_at""",
            (
                qid,
                subj,
                json.dumps(cdict, ensure_ascii=False),
                due_iso,
                float(cdict.get("stability") or 0.0),
                float(cdict.get("difficulty") or 0.0),
                int(cdict.get("reps") or 0),
                int(cdict.get("lapses") or 0),
                r_key,
                now_iso,
            ),
        )
        con.commit()
    finally:
        con.close()

    days = round(max(0.0, (card_next.due - now_utc).total_seconds() / 86400.0), 2)
    return {
        "ok": True,
        "qid": qid,
        "rating": r_key,
        "due": due_iso,
        "interval_days": days,
        "label": _fsrs_interval_label(card_next.due, now_utc),
        "stability": round(float(cdict.get("stability") or 0.0), 3),
        "difficulty": round(float(cdict.get("difficulty") or 0.0), 3),
        "state": int(cdict.get("state") or 0),
        "subject": subj,
        "reps": int(cdict.get("reps") or 0),
        "lapses": int(cdict.get("lapses") or 0),
    }


def fsrs_delete(qid, db_path=None):
    """오답노트에서 지운 문항의 FSRS 카드를 함께 정리한다."""
    qid = str(qid or "").strip()
    if not qid:
        return {"ok": False, "error": "qid_required"}
    con = _fsrs_conn(db_path)
    try:
        cur = con.execute("DELETE FROM fsrs_cards WHERE qid=?", (qid,))
        con.commit()
        return {"ok": True, "qid": qid, "deleted": int(cur.rowcount or 0)}
    finally:
        con.close()


def fsrs_summary(db_path=None):
    """홈 '오늘 복습 N'용 요약 — 기한 도래 카드 수·과목별 분포·다음 예정 시각."""
    from datetime import timezone as _tz

    now_iso = datetime.now(_tz.utc).isoformat()
    con = _fsrs_conn(db_path)
    try:
        total = int(con.execute("SELECT count(*) FROM fsrs_cards").fetchone()[0])
        due = int(con.execute("SELECT count(*) FROM fsrs_cards WHERE due <= ?", (now_iso,)).fetchone()[0])
        by = con.execute("SELECT subject, count(*) FROM fsrs_cards GROUP BY subject").fetchall()
        nxt = con.execute("SELECT min(due) FROM fsrs_cards WHERE due > ?", (now_iso,)).fetchone()[0]
    finally:
        con.close()
    return {
        "ok": True,
        "scheduler": "py-fsrs",
        "total": total,
        "due": due,
        "by_subject": {str(a or "machine"): int(b) for a, b in by},
        "next_due": nxt,
        "now": now_iso,
    }


def _load_wrong_map(wrong_path=None):
    p = Path(wrong_path) if wrong_path else WRONG
    try:
        w = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}
    items = w.get("items") if isinstance(w, dict) else w
    if isinstance(items, list):
        items = {str(x.get("id") or i): x for i, x in enumerate(items) if isinstance(x, dict)}
    return items if isinstance(items, dict) else {}


def fsrs_due_notes(limit=30, db_path=None, wrong_path=None):
    """기한 도래 FSRS 카드를 오답노트(없으면 문제은행) 원문과 이어 복습 문항으로 돌려준다."""
    from datetime import timezone as _tz

    limit = max(1, min(50, int(limit or 30)))
    now_iso = datetime.now(_tz.utc).isoformat()
    con = _fsrs_conn(db_path)
    try:
        rows = con.execute(
            "SELECT qid, subject, due, stability, last_rating, reps, lapses FROM fsrs_cards WHERE due <= ? ORDER BY due ASC",
            (now_iso,),
        ).fetchall()
    finally:
        con.close()
    due_total = len(rows)
    wmap = _load_wrong_map(wrong_path)
    bank = None
    items, seen = [], set()
    for qid, subj, due, stab, last_r, reps, lapses in rows:
        if len(items) >= limit:
            break
        qid = str(qid or "")
        if not qid or qid in seen:
            continue
        w = wmap.get(qid)
        if not isinstance(w, dict):
            if bank is None:
                bank = _load_qbank_map()
            w = bank.get(qid)
        if not isinstance(w, dict) or _is_korail(w):
            continue
        qtext = str(w.get("q") or "")
        if not qtext:
            continue
        choices = w.get("choices") if isinstance(w.get("choices"), list) else []
        ans = str(w.get("a") if w.get("a") not in (None, "") else (w.get("answer") or ""))
        seen.add(qid)
        items.append({
            "id": qid, "qid": qid, "q": qtext[:400], "choices": choices[:8],
            "a": ans, "answer": ans,
            "explain": str(w.get("why") or w.get("explain") or "")[:800],
            "subject": normalize_subject(subj, "machine"),
            "fine_subject": str(w.get("subject") or ""),
            "section": str(w.get("section") or w.get("unit") or ""),
            "wrong_count": int(w.get("wrong_count") or 0),
            "fsrs_due": due, "fsrs_stability": stab, "fsrs_last_rating": last_r,
            "fsrs_reps": int(reps or 0), "fsrs_lapses": int(lapses or 0), "review": True,
        })
    return {"ok": True, "scheduler": "py-fsrs", "due_total": due_total, "returned": len(items), "items": items}


def _load_qbank_map():
    by_id = {}
    try:
        raw = json.loads(BANK.read_text(encoding="utf-8"))
        items = raw.get("items") if isinstance(raw, dict) else (raw if isinstance(raw, list) else [])
        for it in (items or []):
            if not isinstance(it, dict) or _is_korail(it):
                continue
            qid = str(it.get("id") or "").strip()
            if qid and str(it.get("answer") or "").strip():
                by_id[qid] = it
    except Exception:
        pass
    return by_id


def fsrs_today10(limit=10, db_path=None):
    """py-fsrs 기한 도래 복습 문항 우선 + 부족분은 study_today10.json에서 채운 부교공 전용 10문제."""
    from datetime import timezone as _tz

    limit = max(1, min(20, int(limit or 10)))
    now_iso = datetime.now(_tz.utc).isoformat()
    by_id = _load_qbank_map()
    items = []
    seen = set()

    con = _fsrs_conn(db_path)
    try:
        rows = con.execute(
            "SELECT qid, subject, due, stability, last_rating FROM fsrs_cards WHERE due <= ? ORDER BY due ASC LIMIT ?",
            (now_iso, limit * 2),
        ).fetchall()
    finally:
        con.close()

    for qid, subj, due, stab, last_r in rows:
        if len(items) >= limit:
            break
        b = by_id.get(qid)
        if not b or qid in seen or _is_korail(b):
            continue
        items.append({
            "qid": qid,
            "id": qid,
            "q": str(b.get("q") or "")[:300],
            "choices": b.get("choices") or [],
            "answer": b.get("answer") or "",
            "a": b.get("answer") or "",
            "explain": str(b.get("explain") or "")[:300],
            "subject": subj if subj in _ALLOWED_SUBJECTS else "machine",
            "section": b.get("unit") or "",
            "review": True,
            "fsrs_due": due,
            "fsrs_stability": stab,
            "fsrs_last_rating": last_r,
        })
        seen.add(qid)

    review_cnt = len(items)
    t10_path = DATA / "study_today10.json"
    if len(items) < limit and t10_path.is_file():
        try:
            t10 = json.loads(t10_path.read_text(encoding="utf-8"))
            for it in (t10.get("items") or []):
                if len(items) >= limit:
                    break
                if not isinstance(it, dict) or _is_korail(it):
                    continue
                qid = str(it.get("qid") or it.get("id") or "").strip()
                if not qid or qid in seen:
                    continue
                if not str(it.get("answer") or it.get("a") or "").strip():
                    continue
                it_copy = dict(it)
                it_copy["id"] = qid
                it_copy["qid"] = qid
                it_copy["a"] = it_copy.get("a") or it_copy.get("answer") or ""
                it_copy["answer"] = it_copy.get("answer") or it_copy.get("a") or ""
                items.append(it_copy)
                seen.add(qid)
        except Exception:
            pass

    return {
        "ok": bool(items),
        "scheduler": "py-fsrs",
        "total": len(items),
        "review": review_cnt,
        "korail_count": sum(1 for x in items if _is_korail(x)),
        "items": items[:limit],
    }


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["build", "sync", "review", "accuracy", "check", "summary", "due-notes"])
    ap.add_argument("--limit", type=int, default=8)
    ap.add_argument("--k", type=int, default=3)
    a = ap.parse_args()
    if not 1 <= a.limit <= 50:
        ap.error("--limit 은 1에서 50 사이여야 합니다 (받은 값: %s)" % a.limit)
    if not 1 <= a.k <= 10:
        ap.error("--k 는 1에서 10 사이여야 합니다 (받은 값: %s)" % a.k)
    if a.cmd == "build":
        build()
    elif a.cmd == "sync":
        print(sync_wrong_sqlite())
    elif a.cmd == "review":
        print(json.dumps(review(a.limit, a.k), ensure_ascii=False, indent=1)[:3000])
    elif a.cmd == "accuracy":
        print(json.dumps(accuracy_sample(a.limit), ensure_ascii=False))
    elif a.cmd == "summary":
        print(json.dumps(fsrs_summary(), ensure_ascii=False))
    elif a.cmd == "due-notes":
        print(json.dumps(fsrs_due_notes(a.limit), ensure_ascii=False)[:3000])
    elif a.cmd == "check":
        cn = pg_conn(); cur = cn.cursor()
        cur.execute("SELECT count(*) FROM study_qvec"); print("pg study_qvec", cur.fetchone()[0])
        con = sqlite3.connect(str(SQLITE), timeout=15); print("sqlite wrong", con.execute("SELECT count(*) FROM wrong").fetchone()[0])
