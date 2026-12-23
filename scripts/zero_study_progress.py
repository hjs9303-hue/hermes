#!/usr/bin/env python3
"""0토큰 공부앱 오답·진도 집계. attempts/wrong_notes/review.db를 읽어 요약 JSON을 만든다."""
import argparse, json, math, os, sqlite3, sys, tempfile
from collections import Counter, defaultdict
from datetime import date, timedelta

DEFAULT_DIR = os.path.expanduser("~/.hermes/services/runtime/dashboard/data")

def load_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default

def _items(data, default):
    # 261219-1158: 최상위 목록/딕셔너리/items 모양이 달라도 죽지 않게
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        v = data.get("items", default)
        return v if isinstance(v, (list, dict)) else default
    return default

def _ok(v):
    # 261220-257: "false"/"0" 글자가 bool()에서 참이 돼 오답이 정답으로 집계되던 것 방지
    if isinstance(v, bool):
        return v
    if isinstance(v, (int, float)):
        # 261220-2141: NaN·무한값은 정답 표시가 깨진 것이므로 정답으로 세지 않는다
        return math.isfinite(v) and v != 0
    if isinstance(v, str):
        return v.strip().lower() in ("true", "1", "yes", "y", "t")
    return False

def summarize(data_dir, days=14):
    if not isinstance(days, int) or not 1 <= days <= 366:
        raise ValueError("days는 1~366이어야 합니다")
    attempts = _items(load_json(os.path.join(data_dir, "study_attempts.json"), {}), [])
    if isinstance(attempts, dict):
        attempts = list(attempts.values())
    wrong_notes = _items(load_json(os.path.join(data_dir, "study_wrong_notes.json"), {}), {})
    if isinstance(wrong_notes, list):
        wrong_notes = {str(i): v for i, v in enumerate(wrong_notes)}
    today = date.today()
    since = today - timedelta(days=days - 1)
    daily = {}
    unit_total, unit_wrong = Counter(), Counter()
    subject_total, subject_wrong = Counter(), Counter()
    total = correct = 0
    for a in attempts:
        if not isinstance(a, dict):
            continue
        d = str(a.get("date") or str(a.get("ts", ""))[:10])
        ok = _ok(a.get("ok"))
        total += 1; correct += ok
        subj = str(a.get("subject") or "unknown")
        unit = f"{subj}/{a.get('unit') or a.get('section') or 'unknown'}"
        subject_total[subj] += 1; unit_total[unit] += 1
        if not ok:
            subject_wrong[subj] += 1; unit_wrong[unit] += 1
        try:
            dd = date.fromisoformat(d)
        except ValueError:
            continue
        if since <= dd <= today:
            row = daily.setdefault(d, {"date": d, "total": 0, "correct": 0, "wrong": 0})
            row["total"] += 1; row["correct"] += ok; row["wrong"] += (not ok)
    for row in daily.values():
        row["accuracy"] = round(row["correct"] / row["total"], 3) if row["total"] else None
    weak_units = [
        {"unit": u, "total": unit_total[u], "wrong": unit_wrong[u],
         "wrong_rate": round(unit_wrong[u] / unit_total[u], 3)}
        for u in unit_total if unit_wrong[u] > 0
    ]
    weak_units.sort(key=lambda r: (-r["wrong_rate"], -r["wrong"], r["unit"]))
    subjects = [
        {"subject": s, "total": subject_total[s], "wrong": subject_wrong[s],
         "accuracy": round(1 - subject_wrong[s] / subject_total[s], 3)}
        for s in sorted(subject_total)
    ]
    due = []
    db = os.path.join(data_dir, "study_review.db")
    if os.path.exists(db):
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=15)
            con.row_factory = sqlite3.Row
            for r in con.execute(
                "select qid,subject,section,wrong_count,due_date from wrong "
                "where due_date is not null and due_date<=? order by due_date,wrong_count desc",
                (today.isoformat(),)):
                due.append(dict(r))
            con.close()
        except sqlite3.Error as _e:
            # 261220-1020: 복습DB가 깨졌는데 복습 0건으로 요약을 덮지 않는다
            raise ValueError("복습DB를 읽지 못해 기존 진도 요약을 지키고 멈춰요: %s" % str(_e)[:80])
    return {
        "generated_for": today.isoformat(),
        "window_days": days,
        "attempts_total": total,
        "attempts_correct": correct,
        "accuracy": round(correct / total, 3) if total else None,
        "daily": [daily[k] for k in sorted(daily)],
        "subjects": subjects,
        "weak_units": weak_units[:10],
        "wrong_notes_count": len(wrong_notes),
        "review_due_count": len(due),
        "review_due": due[:20],
        "sources": ["study_attempts.json", "study_wrong_notes.json", "study_review.db"],
    }

def self_test():
    with tempfile.TemporaryDirectory() as td:
        today = date.today().isoformat()
        json.dump({"items": [
            {"date": today, "subject": "machine", "unit": "v1-u1", "ok": True},
            {"date": today, "subject": "machine", "unit": "v1-u1", "ok": False},
            {"date": today, "subject": "law", "unit": "l1", "ok": False},
        ]}, open(os.path.join(td, "study_attempts.json"), "w"))
        json.dump({"items": {"q1": {}, "q2": {}}},
                  open(os.path.join(td, "study_wrong_notes.json"), "w"))
        s = summarize(td)
        assert s["attempts_total"] == 3 and s["attempts_correct"] == 1, s
        assert s["daily"][0]["total"] == 3 and s["wrong_notes_count"] == 2, s
        assert s["weak_units"][0]["wrong_rate"] == 1.0, s
        # 261219-1158 깨진 모양: 최상위 목록, items가 문자열
        json.dump([{"date": today, "subject": "law", "ok": True}],
                  open(os.path.join(td, "study_attempts.json"), "w"))
        json.dump({"items": "broken"},
                  open(os.path.join(td, "study_wrong_notes.json"), "w"))
        s2 = summarize(td)
        assert s2["attempts_total"] == 1 and s2["wrong_notes_count"] == 0, s2
        json.dump([{"date": today, "subject": "law", "ok": "false"},
                   {"date": today, "subject": "law", "ok": "0"},
                   {"date": today, "subject": "law", "ok": True}],
                  open(os.path.join(td, "study_attempts.json"), "w"))
        s3 = summarize(td)
        assert s3["attempts_total"] == 3 and s3["attempts_correct"] == 1, s3
        # 261220-2141: NaN·무한값 정답 표시는 정답 아님, 정상 숫자는 그대로
        assert [_ok(x) for x in (float("nan"), float("inf"), float("-inf"), True, 1, False, 0, "true", "false")] == [False, False, False, True, True, False, False, True, False]
        for bad in (0, 367):
            try:
                summarize(td, days=bad); raise AssertionError(f"days={bad} 허용됨")
            except ValueError:
                pass
    print("self-test ok")

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", default=DEFAULT_DIR)
    ap.add_argument("--output", default=None)
    ap.add_argument("--days", type=int, default=14)
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        self_test(); return 0
    if not 1 <= args.days <= 366:
        ap.error("--days는 1~366이어야 합니다")  # 종료코드 2, 출력 파일 안 씀 (261219-1252)
    # 261219-1302: 없는 자료 폴더를 0 진도로 덮지 않게 먼저 거부
    if not os.path.isdir(args.data_dir):
        ap.error("--data-dir 폴더가 없습니다: %s" % args.data_dir)
    out = args.output or os.path.join(args.data_dir, "study_progress_summary.json")
    if not os.path.isdir(os.path.dirname(os.path.abspath(out))):
        ap.error("--output 폴더가 없습니다: %s" % os.path.dirname(out))
    # 261220-416: 원본 둘 다 없거나 깨지면 0 진도로 기존 요약을 덮지 않는다(정상 빈 원본은 허용)
    # 261220-1020: 한쪽만 깨져도 그쪽이 0으로 줄어 덮이므로, 있는 원본이 깨지면 멈춘다
    def _src_state(name):
        _path = os.path.join(args.data_dir, name)
        if not os.path.exists(_path):
            return None
        try:
            with open(_path, encoding="utf-8") as _f:
                json.load(_f)
            return True
        except (OSError, ValueError):
            return False
    _states = {n: _src_state(n) for n in ("study_attempts.json", "study_wrong_notes.json")}
    _broken = [n for n, v in _states.items() if v is False]
    if _broken:
        ap.error("원본이 깨져 기존 진도 요약을 지키고 멈춰요: %s" % ", ".join(_broken))
    if not any(_states.values()):
        ap.error("학습기록·오답노트 원본을 둘 다 읽지 못해 기존 진도 요약을 지키고 멈춰요")
    try:
        summary = summarize(args.data_dir, args.days)
    except ValueError as _e:
        ap.error(str(_e))
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(summary, f, ensure_ascii=False, indent=1)
    os.replace(tmp, out)
    print(json.dumps({k: summary[k] for k in
          ("generated_for", "attempts_total", "accuracy", "wrong_notes_count", "review_due_count")},
          ensure_ascii=False))
    print("output:", out)
    return 0

if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_study_progress', 1, True)
    sys.exit(main())
