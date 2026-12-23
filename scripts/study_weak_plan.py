import os
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261217-OS04 맞춤형 교육 — 취약 개념 복습 구성 (기계일반 전용)

기존 자원만 연결한다(새 서비스 없음):
  - study_wrong_notes.json  : 오답노트(문항별 wrong_count·section·why)
  - study_attempts.json     : 풀이 기록(unit/section·ok) — 맞힘/틀림만 쌓여 있음
  - study_question_bank.json: 문제은행 2587문항(과목·단원·section)
  - study_review_db.py      : DB04 SQLite(복습 주기 due) + pgvector 유사 문제

취약 점수(개념 단위 = unit 또는 section):
  wrong_count 합 × 3   (오답노트)
+ 틀린 시도 수 × 2     (attempts ok=False)
+ 오답 1건당 1점        (반복 오답 가산)
취약 개념 → 그 개념의 문항 목록(문제은행에서)을 복습 세트로 뽑는다.
  - 오답 문항(있다면) 먼저, 이어서 같은 개념의 안 푼 문항 최대 N개
  - DB04 review() 의 due 오답은 '먼저 볼 것' 으로 맨 앞에 붙인다.

CLI: study_weak_plan.py plan [--limit 5] [--per 3] | weak [--limit 10] | check
API: GET /api/study/weak-plan?limit=5&per=3
"""
import argparse, json, os, sys, time
from pathlib import Path

DASH = Path("/home/fred9303/.hermes/services/runtime/dashboard")
DATA = DASH / "data"
WRONG = DATA / "study_wrong_notes.json"
ATTEMPTS = DATA / "study_attempts.json"
BANK = DATA / "study_question_bank.json"

SKIP_SUBJECTS = {"전과목", "NCS"}   # 기계일반 전용, 전기기초 제외

# ---------------------------------------------------------------- 261221-STUDY-PACE-WEIGHT
# 이중 기억 감쇠(24h내 x0.92 / 24~72h x0.72 기존 / 72h+ x0.65) · 기계·법령 1.35 만점 가중치
# D-day 3구간 배분(기계:법령:NCS = 5:3:2 / 4:4:2 / 5:4:1) · NCS 영역별 킬러컷(의사소통 780자/수리·자료·문제해결 350자 후순위)
# bridge_supplement TWIN1 2순위 공급 · STUDY_LOOP_V1=0 이면 전부 OFF(기존 동작 그대로)
def _loop_on():
    return os.environ.get("STUDY_LOOP_V1", "1") != "0"

def _parse_ts(v):
    try:
        import datetime as _dt
        s = str(v or "").strip()
        if not s:
            return None
        d = _dt.datetime.fromisoformat(s.replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=_dt.timezone(_dt.timedelta(hours=9)))
        return d
    except Exception:
        return None

def decay_factor(gap_hours):
    """정답 간격별 취약점수 감쇠. 간격 모르면 단기(0.92)로 보수적으로 본다."""
    if gap_hours is None or gap_hours < 24:
        return 0.92
    if gap_hours < 72:
        return 0.72
    return 0.65

def subject_weight(subject):
    s = str(subject or "")
    return 1.35 if ("기계" in s or "법령" in s or s in ("machine", "law")) else 1.0

def exam_dday(today_iso=None):
    """시험일(기본 2027-05-15, STUDY_EXAM_DATE 로 교체 가능)까지 남은 일수."""
    import datetime as _dt
    raw = os.environ.get("STUDY_EXAM_DATE", "2027-05-15").strip()
    try:
        exam = _dt.date.fromisoformat(raw)
        today = _dt.date.fromisoformat(today_iso) if today_iso else _dt.date.fromisoformat(_kst_date())
        return (exam - today).days
    except Exception:
        return None

def pace_ratio(dday):
    """D-day 구간별 (기계, 법령, NCS) 배분비."""
    if dday is None or dday > 90:
        return (5, 3, 2)
    if dday > 30:
        return (4, 4, 2)
    return (5, 4, 1)

def pace_allocation(rest, dday):
    """rest개를 구간비로 나눈다(최대잔여법, 합=rest 보장)."""
    rest = max(0, int(rest or 0))
    ratio = pace_ratio(dday)
    if not rest:
        return {"machine": 0, "law": 0, "ncs": 0, "ratio": ratio}
    tot = float(sum(ratio))
    raw = [rest * r / tot for r in ratio]
    base = [int(x) for x in raw]
    for i in sorted(range(3), key=lambda i: -(raw[i] - base[i]))[: rest - sum(base)]:
        base[i] += 1
    return {"machine": base[0], "law": base[1], "ncs": base[2], "ratio": ratio}

def ncs_killer(item):
    """NCS 킬러컷: 긴 지문은 삭제가 아니라 후순위(킬러 문항 시간 방어)."""
    if not isinstance(item, dict):
        return False
    sec = str(item.get("section") or "")
    qlen = len(str(item.get("q") or ""))
    if "의사소통" in sec:
        return qlen > 780
    if any(k in sec for k in ("수리", "자료", "문제해결")):
        return qlen > 350
    return False



# ---------------------------------------------------------------- 261221-STUDY-LOOP-A (레인A)
# W01~W10 롤업 · 취약 2 공급 · TWIN1 · weights 스냅샷. STUDY_LOOP_V1=0 이면 전부 OFF.
LOOP_DB = DATA / "study_review.db"
WEIGHTS_JSON = DATA / "study_concept_weights.json"
LOOP_HALFLIFE_DAYS = 14.0


def _loop_conn():
    import sqlite3
    con = sqlite3.connect(str(LOOP_DB), timeout=10)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    return con


def _median(vals):
    v = sorted(x for x in vals if x > 0)
    if not v:
        return 0
    m = len(v) // 2
    return v[m] if len(v) % 2 else (v[m - 1] + v[m]) / 2.0


def r2x_study_loop_rollup(db_path=None, now_iso=None, snapshot=True):
    """W01~W10 롤업: study_events -> study_concept_weights(+json 스냅샷).

    오답 +10 · 실패 +6 · 오답+장시간(>2x중앙값) +4 · 용어 +2 · TTS +1
    정답 x0.72 · 3연속 정답 -5 · 14일 반감기 · 표본<2 는 중립 25.
    삭제 0건: 기존 테이블/행은 그대로 두고 값만 갱신한다.
    """
    if not _loop_on():
        return {"ok": True, "enabled": False, "reason": "STUDY_LOOP_V1=0"}
    p = str(db_path or LOOP_DB)
    con = _loop_conn() if db_path is None else __import__("sqlite3").connect(p)
    con.row_factory = __import__("sqlite3").Row
    try:
        try:
            evs = con.execute(
                "SELECT ts, event_type, concept_key, is_correct, duration_ms FROM study_events "
                "WHERE concept_key <> '' ORDER BY ts, id"
            ).fetchall()
        except Exception as e:
            return {"ok": False, "error": "events_read_failed: %s" % str(e)[:120]}
        if not evs:
            return {"ok": True, "enabled": True, "concepts": 0, "events": 0, "updated": 0}
        dur = [int(r["duration_ms"] or 0) for r in evs if r["event_type"] in ("attempt", "quiz", "cbt")]
        med = _median(dur)
        now = _parse_ts(now_iso) if now_iso else None
        if now is None:
            import datetime as _dt
            now = _dt.datetime.now(_dt.timezone.utc)
        acc = {}
        for r in evs:
            ck = str(r["concept_key"])
            st = acc.setdefault(ck, {"raw": 0.0, "streak": 0, "n": 0, "last": ""})
            et = str(r["event_type"] or "")
            ok = r["is_correct"]
            dm = int(r["duration_ms"] or 0)
            st["n"] += 1
            st["last"] = str(r["ts"] or "")
            if et in ("attempt", "quiz", "cbt"):
                if ok == 0:
                    st["raw"] += 10.0
                    if med and dm > 2 * med:
                        st["raw"] += 4.0
                    st["streak"] = 0
                elif ok == 1:
                    st["raw"] = st["raw"] * 0.72
                    st["streak"] += 1
                    if st["streak"] >= 3:
                        st["raw"] -= 5.0
                        st["streak"] = 0
            elif et == "fail":
                st["raw"] += 6.0
            elif et == "term_tap":
                st["raw"] += 2.0
            elif et == "tts_replay":
                st["raw"] += 1.0
            elif et == "twin_pass":
                st["raw"] = st["raw"] * 0.85
        updated = 0
        now_s = _now_iso_loop()
        for ck, st in acc.items():
            if st["n"] < 2:
                score = 25.0          # 표본 부족 = 중립
            else:
                last = _parse_ts(st["last"])
                days = 0.0
                if last is not None:
                    try:
                        days = max(0.0, (now - last).total_seconds() / 86400.0)
                    except Exception:
                        days = 0.0
                score = st["raw"] * (0.5 ** (days / LOOP_HALFLIFE_DAYS))
            score = max(0.0, min(100.0, round(score, 2)))
            con.execute(
                "INSERT INTO study_concept_weights (concept_key, weak_score, last_ts, streak_ok, updated_at) "
                "VALUES (?,?,?,?,?) ON CONFLICT(concept_key) DO UPDATE SET "
                "weak_score=excluded.weak_score, last_ts=excluded.last_ts, "
                "streak_ok=excluded.streak_ok, updated_at=excluded.updated_at",
                (ck, score, st["last"] or now_s, int(st["streak"]), now_s),
            )
            updated += 1
        con.commit()
        out = {"ok": True, "enabled": True, "concepts": len(acc), "events": len(evs), "updated": updated,
               "median_ms": med, "load1_skip": False}
        if snapshot:
            try:
                rows = con.execute(
                    "SELECT concept_key, weak_score, last_ts, streak_ok FROM study_concept_weights ORDER BY weak_score DESC"
                ).fetchall()
                snap = {"ts": now_s, "ticket": "261221-STUDY-LOOP-A", "count": len(rows),
                        "items": [{"concept_key": r["concept_key"], "weak_score": round(float(r["weak_score"]), 2),
                                   "last_ts": r["last_ts"], "streak_ok": int(r["streak_ok"])} for r in rows]}
                tmp = str(WEIGHTS_JSON) + ".tmp"
                open(tmp, "w", encoding="utf-8").write(json.dumps(snap, ensure_ascii=False))
                os.replace(tmp, str(WEIGHTS_JSON))
                out["snapshot"] = str(WEIGHTS_JSON)
            except OSError as e:
                out["snapshot_error"] = str(e)[:120]
        return out
    finally:
        try:
            con.close()
        except Exception:
            pass


def _now_iso_loop():
    import datetime as _dt
    return _dt.datetime.now(_dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def weak_from_weights(limit=6):
    """concept_key('과목::단원') -> 취약 상위 목록. DB 가 비면 빈 목록(중립 25 제외)."""
    if not _loop_on():
        return {"ok": True, "enabled": False, "items": []}
    try:
        con = _loop_conn()
        try:
            rows = con.execute(
                "SELECT concept_key, weak_score, last_ts FROM study_concept_weights "
                "WHERE weak_score > 25.0 ORDER BY weak_score DESC LIMIT ?", (int(limit),)
            ).fetchall()
        finally:
            con.close()
    except Exception as e:
        return {"ok": False, "error": str(e)[:120], "items": []}
    items = []
    for r in rows:
        ck = str(r["concept_key"])
        subj, _, concept = ck.partition("::")
        items.append({"concept_key": ck, "subject": subj or "기계일반", "concept": concept or ck,
                      "weak_score": round(float(r["weak_score"]), 2), "last_ts": r["last_ts"]})
    return {"ok": True, "enabled": True, "count": len(items), "items": items}


def twin_questions(qid, limit=2):
    """TWIN1: 오답 직후 같은 단원(unit) 쌍둥이 문항 1~2개. 자기 자신은 뺀다."""
    by_id = _bank_map()
    it = by_id.get(str(qid))
    if not it:
        return {"ok": False, "error": "unknown_qid", "qid": str(qid)}
    concept = str(it.get("unit") or "").strip()
    lim = _safe_num(limit, 2, 1, 5)
    out = _questions_for(_norm_subject(it.get("subject")), concept, per=lim + 1,
                         exclude={str(qid)}, by_id=by_id)[:lim]
    return {"ok": True, "qid": str(qid), "concept": concept,
            "subject": it.get("subject") or "", "count": len(out), "items": out}


def _load(p, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def _safe_num(v, default, lo=0, hi=100):
    # 261220-296: 깨진 숫자(글자·불리언·무한) 하나로 복습 구성이 죽지 않게 기본값으로 본다
    if isinstance(v, bool):
        return default
    try:
        n = int(v)
    except (TypeError, ValueError, OverflowError):
        return default
    return max(lo, min(hi, n))


def _norm_subject(s):
    """과목명이 섞여 있다(문제은행은 '기계재료'·'기계일반' 등, 오답노트는 'machine')."""
    s = str(s or "").strip()
    if s in ("", "machine", "etc"):
        return "기계일반"
    return s


def _bank_map():
    d = _load(BANK, {})
    items = d.get("items") if isinstance(d, dict) else d
    if not isinstance(items, list):
        items = []
    by_id = {}
    for it in items:
        if not isinstance(it, dict):
            continue  # 261220-120: 깨진 항목 하나에 복습 전체가 죽지 않게 건너뜀
        if _norm_subject(it.get("subject")) in SKIP_SUBJECTS:
            continue
        by_id[str(it.get("id"))] = it
    return by_id


def weak_concepts(limit=10):
    """취약 개념(단원 section) 목록 — 점수 내림차순."""
    limit = _safe_num(limit, 10, 0, 100)
    by_id = _bank_map()
    _w = _load(WRONG, {})
    wrong = _w.get("items") if isinstance(_w, dict) else None
    if not isinstance(wrong, dict):
        wrong = {}
    _a = _load(ATTEMPTS, {})
    attempts = _a.get("items") if isinstance(_a, dict) else None
    if not isinstance(attempts, list):
        attempts = []

    score = {}   # key = (subject, unit_label)
    def bump(subject, label, pts, why, wcnt=1):
        s = _norm_subject(subject)
        # 261220-36: qa-unit-9925 같은 내부 단원 코드가 취약 개념으로 노출되지 않게 제외
        if s in SKIP_SUBJECTS or not label or str(label).strip().startswith("qa-"):
            return
        k = (s, str(label).strip())
        cur = score.setdefault(k, {"subject": s, "concept": k[1], "score": 0.0,
                                   "wrong_items": 0, "wrong_count": 0, "fail_attempts": 0,
                                   "last": ""})
        cur["score"] += pts
        if why == "wrong":
            cur["wrong_items"] += 1
            cur["wrong_count"] += wcnt
        else:
            cur["fail_attempts"] += 1

    for wid, w in (wrong or {}).items():
        if not isinstance(w, dict):
            continue
        it = by_id.get(str(wid), {})
        label = it.get("unit") or w.get("section") or ""
        subj = it.get("subject") or w.get("subject") or ""
        # 261220-2051: 무한값(OverflowError)·거대값이 점수를 폭주시키지 않게 1~100으로 clamp
        wc = _safe_num(w.get("wrong_count"), 1, 1, 100)
        bump(subj, label, 3.0 * wc + 1.0, "wrong", wc)
        k = (_norm_subject(subj), str(label).strip())
        if k in score:
            ts = str(w.get("ts") or "")
            if ts > score[k]["last"]:
                score[k]["last"] = ts

    for a in attempts:
        if not isinstance(a, dict):
            continue
        if a.get("ok") is False:
            label = a.get("section") or ""
            if not label and a.get("unit"):
                # unit 코드(v1-u1) → 문제은행의 unit 이름
                for it in by_id.values():
                    if it.get("unit_id") == a.get("unit") or it.get("unit") == a.get("unit"):
                        label = it.get("unit") or ""
                        break
            bump(a.get("subject"), label or str(a.get("unit") or ""), 2.0, "fail")
            ts = str(a.get("ts") or "")
            k = (_norm_subject(a.get("subject")), str(label or a.get("unit") or "").strip())
            if k in score and ts > score[k]["last"]:
                score[k]["last"] = ts

    if _loop_on():
        # 261221-STUDY-PACE-WEIGHT: 정답 간격 이중감쇠 + 기계·법령 1.35 가중치
        _hist = {}
        for a in attempts:
            if not isinstance(a, dict):
                continue
            _label = str(a.get("section") or a.get("unit") or "").strip()
            _k = (_norm_subject(a.get("subject")), _label)
            _ts = _parse_ts(a.get("ts"))
            if _k in score and _ts is not None:
                _hist.setdefault(_k, []).append((_ts, a.get("ok") is True))
        for _k, _ev in _hist.items():
            _ev.sort(key=lambda x: x[0])
            _prev = None
            _applied = []
            for _ts, _ok in _ev:
                if _ok:
                    _gap = (_ts - _prev).total_seconds() / 3600.0 if _prev else None
                    _f = decay_factor(_gap)
                    score[_k]["score"] *= _f
                    _applied.append(_f)
                _prev = _ts
            if _applied:
                score[_k]["decay"] = _applied
        for _r in score.values():
            _w = subject_weight(_r["subject"])
            if _w != 1.0:
                _r["score"] *= _w
                _r["weight"] = _w
    rows = sorted(score.values(), key=lambda x: (-x["score"], x["last"]))
    for r in rows:
        r["score"] = round(r["score"], 1)
    return rows[:limit]


def _questions_for(subject, concept, per=3, exclude=None, by_id=None):
    per = _safe_num(per, 3, 0, 50)
    by_id = by_id or _bank_map()
    exclude = exclude or set()
    same = [it for it in by_id.values()
            if _norm_subject(it.get("subject")) == subject and str(it.get("unit") or "").strip() == concept]
    if not same:
        # 261220-36: 시도 기록은 machine->기계일반인데 단원 문항 과목이 기계재료 등이라
        # 과목까지 맞추면 문항 0개가 된다. 단원명이 같으면 과목이 달라도 뽑는다.
        same = [it for it in by_id.values()
                if str(it.get("unit") or "").strip() == concept]
    # 아직 안 푼(오답 없는) 문항부터 — 오답 문항은 reprovide 한다
    out = []
    for it in same:
        qid = str(it.get("id"))
        if qid in exclude:
            continue
        out.append({"qid": qid, "q": str(it.get("q") or "")[:300],
                    "section": it.get("unit") or "", "subject": it.get("subject") or "",
                    "choices": it.get("choices") or [], "answer": it.get("answer") or "",
                    "explain": str(it.get("explain") or "")[:400],
                    "source": it.get("source") or "", "no": it.get("no")})
        if len(out) >= per:
            break
    return out


def plan(limit=5, per=3):
    """취약 개념별 복습 구성: 개념 → 문항 N개. due 오답이 있으면 맨 앞에 둔다."""
    limit = _safe_num(limit, 5, 1, 100)
    per = _safe_num(per, 3, 0, 50)
    t0 = time.time()
    by_id = _bank_map()
    weak = weak_concepts(limit=max(limit, 1))
    _w = _load(WRONG, {})
    wrong = _w.get("items") if isinstance(_w, dict) else None
    if not isinstance(wrong, dict):
        wrong = {}

    # DB04 SQLite due (있으면) — 실패해도 계획은 만든다
    due_qids = []
    try:
        sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        import study_review_db as srdb
        rv = srdb.review(limit=max(limit, 1), k=1)
        due_qids = [it.get("qid") for it in rv.get("items") or [] if it.get("qid")]
    except Exception:
        due_qids = []

    sections = []
    used = set()
    for w in weak:
        qs = _questions_for(w["subject"], w["concept"], per=per, exclude=used, by_id=by_id)
        used.update(q["qid"] for q in qs)
        sections.append({
            "subject": (qs[0]["subject"] if qs and qs[0].get("subject") else w["subject"]),
            "concept": w["concept"], "score": w["score"],
            "wrong_items": w["wrong_items"], "wrong_count": w["wrong_count"],
            "fail_attempts": w["fail_attempts"], "last": w["last"],
            "questions": qs,
        })

    due_items = []
    for qid in due_qids[:limit]:
        it = by_id.get(str(qid))
        if not it:
            continue
        due_items.append({"qid": qid, "subject": it.get("subject") or "", "section": it.get("unit") or "",
                          "q": str(it.get("q") or "")[:160],
                          "wrong": bool(str(qid) in wrong)})

    ms = round((time.time() - t0) * 1000, 1)
    return {"ok": True, "generated_ms": ms, "weak_count": len(weak),
            "due_review": due_items, "sections": sections,
            "total_questions": sum(len(s["questions"]) for s in sections)}




# ---------------------------------------------------------------- AA038 오늘의 10문제 (0토큰)
MOCK = DASH / "static" / "study_modules" / "data" / "study_mock_units.json"
TODAY10 = DATA / "study_today10.json"
TODAY10_TOTAL = 10


def _kst_date():
    import datetime as _dt
    return (_dt.datetime.utcnow() + _dt.timedelta(hours=9)).date().isoformat()


def _seeded_shuffle(items, seed_text):
    import hashlib as _h
    key = _h.md5(str(seed_text or "").encode("utf-8")).hexdigest()
    s = int(key[:8], 16)
    a = list(items) if isinstance(items, (list, tuple)) else []
    for i in range(len(a) - 1, 0, -1):
        s = (s * 1103515245 + 12345) & 0x7FFFFFFF
        j = s % (i + 1)
        a[i], a[j] = a[j], a[i]
    return a



def _jinri_overlay_map():
    p = DATA / "study_jinri_overlay.json"
    if not p.is_file():
        return {}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}

def _ok_item(x, ans_keys=("answer", "a")):
    # 261220-206: 깨진 문항 모양은 죽지 않고 제외, 빈 보기만으로는 통과 금지
    if not isinstance(x, dict) or not str(x.get("q") or "").strip():
        return False
    ch = x.get("choices")
    if not isinstance(ch, (list, tuple)):
        return False
    if sum(1 for c in ch if str(c or "").strip()) < 2:
        return False
    return any(str(x.get(k) or "").strip() for k in ans_keys)


def today10(date_key=None, total=TODAY10_TOTAL):
    """오늘의 10문제: 복습(due) 먼저 → 기계·NCS·법령에서 정답 있는 문항만."""
    total = _safe_num(total, TODAY10_TOTAL, 0, 50)
    date_key = date_key.strip() if isinstance(date_key, str) and date_key.strip() else None
    try:
        from zoneinfo import ZoneInfo
        import datetime as _dt
        today = date_key or _dt.datetime.now(ZoneInfo("Asia/Seoul")).date().isoformat()
    except Exception:
        today = date_key or _kst_date()
    by_id = _bank_map()
    items = []
    seen = set()

    # 1) 복습 due (최대 4, STUDY_LOOP_V1 이면 2) — 문제은행에 있고 정답 있는 것만
    review_error = ""
    _rv_lim = 2 if _loop_on() else 4
    try:
        sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        import study_review_db as srdb
        for it in (srdb.review(limit=_rv_lim, k=1).get("items") or []):
            if not isinstance(it, dict):
                continue
            qid = str(it.get("qid") or "")
            b = by_id.get(qid)
            if b and qid not in seen and _ok_item(b):
                items.append({"qid": qid, "q": str(b.get("q") or "")[:300], "choices": b.get("choices") or [],
                              "answer": b.get("answer") or "", "explain": str(b.get("explain") or "")[:300],
                              "subject": "machine", "section": b.get("unit") or it.get("section") or "",
                              "review": True})
                seen.add(qid)
    except Exception as e:
        # 261220-1175: 복습 조회 실패를 숨기지 않는다
        review_error = "%s: %s" % (type(e).__name__, str(e)[:120])

    # 261221-STUDY-LOOP-A: 취약 2 (concept_weights 상위 -> 같은 단원 문항, 중립 25 제외)
    if _loop_on():
        try:
            for _w in (weak_from_weights(limit=6).get("items") or []):
                if len(items) >= _rv_lim + 2:
                    break
                for _q in _questions_for(_w.get("subject") or "기계일반", _w.get("concept") or "",
                                         per=2, exclude=seen, by_id=by_id):
                    if _q["qid"] in seen:
                        continue
                    items.append({"qid": _q["qid"], "q": _q["q"], "choices": _q["choices"],
                                  "answer": _q["answer"], "explain": _q["explain"],
                                  "subject": "machine", "section": _q["section"],
                                  "review": False, "weak": True})
                    seen.add(_q["qid"])
                    if len(items) >= _rv_lim + 2:
                        break
        except Exception:
            pass

    rest = max(0, total - len(items))
    _dday = exam_dday(today)
    if _loop_on():
        # 기계 6 = 복습 2 + 취약 2 + 기초 2 · 남은 4는 NCS 2 + 법령 2
        n_m = min(rest, max(0, 6 - len(items)))
        _rem = max(0, rest - n_m)
        n_n = _rem // 2
        n_l = _rem - n_n
        _alloc = {"ratio": None, "machine": n_m, "law": n_l, "ncs": n_n}
    else:
        _alloc = {"ratio": None}
        n_m = max(1, round(rest * 0.6)) if rest else 0
        n_n = max(1, round(rest * 0.2)) if rest >= 3 else 0
        n_l = max(0, rest - n_m - n_n)

    # 2) 기계(문제은행, 정답 있는 것)
    _ovl = _jinri_overlay_map()
    _truth_only = os.environ.get("STUDY_TRUTH_ONLY", "1") != "0"
    _qual_on = os.environ.get("STUDY_QUALITY_V1", "1") != "0"
    pool = [
        b for qid, b in by_id.items()
        if qid not in seen and _ok_item(b)
        and (not _truth_only or b.get("source_kind") == "기계의진리")
        and (not _qual_on or not isinstance(_ovl.get(qid), dict) or _ovl[qid].get("active", True))
    ]
    _ordered = _seeded_shuffle(pool, "study-today10-m:" + today)
    if _loop_on() and len(_ordered) < n_m:
        # 261221-STUDY-PACE-WEIGHT: 진리 부족분만 bridge_supplement(품질 통과·활성)로 2순위 공급
        _have = {str(b.get("id")) for b in _ordered}
        _bridge = [
            b for qid, b in by_id.items()
            if qid not in seen and qid not in _have and _ok_item(b)
            and isinstance(_ovl.get(qid), dict)
            and _ovl[qid].get("bridge_supplement") and _ovl[qid].get("active", True)
        ]
        _ordered = _ordered + _seeded_shuffle(_bridge, "study-today10-bridge:" + today)
    for b in _ordered[:n_m]:
        qid = str(b.get("id"))
        items.append({"qid": qid, "q": str(b.get("q") or "")[:300], "choices": b.get("choices") or [],
                      "answer": b.get("answer") or "", "explain": str(b.get("explain") or "")[:300],
                      "subject": "machine", "section": b.get("unit") or "", "review": False})
        seen.add(qid)

    # 3) NCS·법령(모의 문제 파일, 정답 있는 것)
    try:
        mock = json.loads(MOCK.read_text(encoding="utf-8"))
    except Exception:
        mock = {}
    if not isinstance(mock, dict):
        mock = {}  # 261220-296: 모의문제 파일 맨 위 모양이 깨져도 오늘의 10문제가 죽지 않게
    for kind, want in (("ncs", n_n), ("law", n_l)):
        if not want:
            continue
        _pool = mock.get(kind)
        cand = [x for x in _pool if _ok_item(x, ("a", "answer"))] if isinstance(_pool, list) else []
        _shuf = _seeded_shuffle(cand, "study-today10-%s:%s" % (kind, today))
        if kind == "ncs" and _loop_on():
            # 261221-STUDY-PACE-WEIGHT: 킬러컷(의사소통 780자/수리 등 350자 초과)은 후순위, 삭제 아님
            _shuf = [x for x in _shuf if not ncs_killer(x)] + [x for x in _shuf if ncs_killer(x)]
        for x in _shuf[:want]:
            qid = "%s-%s" % (kind, x.get("id") or "")
            if qid in seen:
                continue
            items.append({"qid": qid, "q": str(x.get("q") or "")[:300], "choices": x.get("choices") or [],
                          "answer": x.get("a") or x.get("answer") or "",
                          "explain": str(x.get("why") or x.get("explain") or "")[:300],
                          "subject": kind, "section": x.get("section") or "", "review": False})
            seen.add(qid)

    counts = {"machine": 0, "ncs": 0, "law": 0}
    for x in items:
        if not x.get("review"):
            counts[x["subject"]] = counts.get(x["subject"], 0) + 1
    # 261220-402: 전부 비면 기존 오늘의 10문제를 빈 목록으로 덮지 않는다
    out = {"ok": bool(items), "date": today, "total": len(items), "review": sum(1 for x in items if x.get("review")),
           "counts": counts, "all_have_answer": all(bool(str(x.get("answer") or "").strip()) for x in items),
           "pace": {"ticket": "261221-STUDY-PACE-WEIGHT", "loop_on": _loop_on(),
                    "dday": _dday, "ratio": list(_alloc["ratio"]) if _alloc.get("ratio") else None,
                    "alloc": {"machine": n_m, "law": n_l, "ncs": n_n}},
           "items": items}
    if review_error:
        out["review_error"] = review_error
    # 261220-1175: 목표보다 적게 만들면 기존 더 많은 오늘10을 덮지 않는다
    if items and total and len(items) < total:
        try:
            prev = json.loads(TODAY10.read_text(encoding="utf-8"))
            prev_n = len(prev.get("items") or []) if isinstance(prev, dict) else 0
        except Exception:
            prev_n = 0
        if prev_n > len(items):
            out["ok"] = False
            out["kept_previous"] = True
            out["error"] = "문항이 %d/%d개로 줄어 기존 오늘의 10문제를 지키고 저장하지 않았어요" % (len(items), total)
            return out
        out["partial"] = True
    if not items:
        out["kept_previous"] = True
        out["error"] = "문항을 하나도 만들지 못해 기존 오늘의 10문제를 지키고 저장하지 않았어요"
        return out
    try:
        TODAY10.parent.mkdir(parents=True, exist_ok=True)
        tmp = str(TODAY10) + ".tmp"
        open(tmp, "w", encoding="utf-8").write(json.dumps(out, ensure_ascii=False))
        os.replace(tmp, TODAY10)
    except OSError as e:
        # 261220-1009: 저장 실패를 ok:true 성공으로 숨기지 않는다
        out["ok"] = False
        out["save_error"] = str(e)[:120]
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["plan", "weak", "check", "today10", "rollup", "twin"])
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--per", type=int, default=3)
    a = ap.parse_args()
    if not 1 <= a.limit <= 20:
        ap.error("--limit 은 1에서 20 사이여야 합니다 (받은 값: %s)" % a.limit)
    if not 1 <= a.per <= 10:
        ap.error("--per 은 1에서 10 사이여야 합니다 (받은 값: %s)" % a.per)
    if a.cmd == "plan":
        print(json.dumps(plan(a.limit, a.per), ensure_ascii=False, indent=1))
    elif a.cmd == "weak":
        print(json.dumps(weak_concepts(a.limit), ensure_ascii=False, indent=1)[:3000])
    elif a.cmd == "today10":
        r = today10()
        if r.get("save_error"):
            print("today10 %s total=%d 저장 실패: %s" % (r["date"], r["total"], r["save_error"]), file=sys.stderr)
            raise SystemExit(1)
        # 261220-1177: 급감해 기존 문항을 지킨 경우와 복습 조회 실패를
        # 정기실행(zero_routines r11, 종료코드만 봄)이 성공으로 보지 않게 한다
        if r.get("kept_previous") or not r.get("ok"):
            print("today10 %s total=%d 저장 안 함: %s" % (r["date"], r["total"], r.get("error") or "문항을 만들지 못했어요"), file=sys.stderr)
            raise SystemExit(1)
        if r.get("review_error"):
            print("today10 %s total=%d 복습 조회 실패: %s" % (r["date"], r["total"], r["review_error"]), file=sys.stderr)
            raise SystemExit(1)
        print("today10 %s total=%d review=%d counts=%s all_answer=%s saved=%s" % (
            r["date"], r["total"], r["review"], r["counts"], r["all_have_answer"],
            str(TODAY10)))
        if not r["total"]:
            raise SystemExit(1)
    elif a.cmd == "rollup":
        r = r2x_study_loop_rollup()
        print(json.dumps(r, ensure_ascii=False)[:800])
        if not r.get("ok"):
            raise SystemExit(1)
    elif a.cmd == "twin":
        qid = sys.argv[-1] if sys.argv[-1] not in ("twin",) else ""
        print(json.dumps(twin_questions(qid, limit=a.per), ensure_ascii=False)[:1500])
    else:
        w = weak_concepts(10); p = plan(5, 3)
        print("weak", len(w), "sections", len(p["sections"]), "questions", p["total_questions"], "due", len(p["due_review"]))
