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
        try:
            wc = int(w.get("wrong_count") or 1)
        except (ValueError, TypeError):
            wc = 1  # 숫자로 못 읽는 값(위첨자 등)은 1회로 본다 (261220-65)
        if wc <= 0:
            wc = 1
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

    # 1) 복습 due (최대 4) — 문제은행에 있고 정답 있는 것만
    review_error = ""
    try:
        sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        import study_review_db as srdb
        for it in (srdb.review(limit=4, k=1).get("items") or []):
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

    rest = max(0, total - len(items))
    n_m = max(1, round(rest * 0.6)) if rest else 0
    n_n = max(1, round(rest * 0.2)) if rest >= 3 else 0
    n_l = max(0, rest - n_m - n_n)

    # 2) 기계(문제은행, 정답 있는 것)
    pool = [b for qid, b in by_id.items() if qid not in seen and _ok_item(b)]
    for b in _seeded_shuffle(pool, "study-today10-m:" + today)[:n_m]:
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
        for x in _seeded_shuffle(cand, "study-today10-%s:%s" % (kind, today))[:want]:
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
    ap.add_argument("cmd", choices=["plan", "weak", "check", "today10"])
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
    else:
        w = weak_concepts(10); p = plan(5, 3)
        print("weak", len(w), "sections", len(p["sections"]), "questions", p["total_questions"], "due", len(p["due_review"]))
