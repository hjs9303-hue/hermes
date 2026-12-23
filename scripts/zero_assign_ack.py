#!/usr/bin/env python3
"""zero_assign_ack.py — 배정 수신확인 비율과 5분 경고·10분 재배정 후보 (AA059).

배정(assigned_at) 뒤 선점(claimed_at)까지 걸린 시간을 세어 수신확인 비율을
보이고, 지금 배정만 되고 확인이 없는 대기 티켓을 5분 경고·10분 재배정
후보로 나눈다. 기본은 읽기 전용이며 실제 재배정은 하지 않는다(긴 일 시작
중인 사람을 바로 뺏지 않기 위해 후보 표시까지만 한다).
"""
import argparse, datetime, json, pathlib, re, statistics, sys

ROOT = pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐")

def parse_dt(v):
    v = str(v or "").strip().strip('"').strip("'")
    for f in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"):
        try:
            return datetime.datetime.strptime(v, f).replace(tzinfo=None)
        except Exception:
            pass
    return None

def front(text):
    head = text[:3000]
    out = {}
    for k in ("id", "assigned_at", "claimed_at", "claimed_by", "owner", "assigned_by", "ready", "blocked_reason", "resume_after", "decision_owner"):
        m = re.search(rf"^{k}:\s*\"?([^\"\n]*)", head, re.M)
        out[k] = m.group(1).strip() if m else ""
    return out

def evaluate(rows, now):
    """rows: [(상태, 머리말dict)] -> 비율과 후보. 합성 시험용 순수 함수."""
    gaps, warn, reassign = [], [], []
    for state, m in rows:
        a, c = parse_dt(m.get("assigned_at")), parse_dt(m.get("claimed_at"))
        if a and c and c >= a:
            gaps.append((c - a).total_seconds() / 60)
        own = str(m.get("owner") or "").strip().lower()
        blocked = (str(m.get("ready") or "").strip().lower() in ("false", "0", "no")
                   or str(m.get("blocked_reason") or "").strip()
                   or str(m.get("decision_owner") or "").strip())
        resume = parse_dt(m.get("resume_after"))
        if resume and resume > now:
            blocked = True
        if state == "대기" and a and own not in ("", "any") and not blocked and not str(m.get("claimed_by") or "").strip():
            age = (now - a).total_seconds() / 60
            if age >= 10:
                reassign.append({"id": m.get("id"), "owner": m.get("owner"), "age_min": round(age, 1)})
            elif age >= 5:
                warn.append({"id": m.get("id"), "owner": m.get("owner"), "age_min": round(age, 1)})
    n = len(gaps)
    return {
        "기준시각": now.strftime("%Y-%m-%d %H:%M KST"),
        "배정_선점_쌍": n,
        "5분내_확인": sum(g <= 5 for g in gaps),
        "10분내_확인": sum(g <= 10 for g in gaps),
        "5분_수신확인율": round(100 * sum(g <= 5 for g in gaps) / n, 1) if n else None,
        "10분_수신확인율": round(100 * sum(g <= 10 for g in gaps) / n, 1) if n else None,
        "중앙값_분": round(statistics.median(gaps), 1) if n else None,
        "경고5분_후보": warn,
        "재배정10분_후보": reassign,
    }

def scan(root=ROOT):
    rows = []
    for state in ("대기", "진행중", "완료"):
        d = root / state
        if not d.exists():
            continue
        for p in d.rglob("*.md"):
            try:
                rows.append((state, front(p.read_text(errors="ignore"))))
            except Exception:
                pass
    return rows

def self_test():
    now = datetime.datetime(2026, 12, 19, 21, 30)
    rows = [
        ("완료", {"id": "T1", "assigned_at": "2026-12-19T21:00:00+09:00", "claimed_at": "2026-12-19T21:03:00+09:00"}),
        ("완료", {"id": "T2", "assigned_at": "2026-12-19T21:00:00+09:00", "claimed_at": "2026-12-19T21:20:00+09:00"}),
        ("대기", {"id": "T3", "assigned_at": "2026-12-19T21:23:00+09:00", "claimed_by": "", "owner": "keyring_2"}),
        ("대기", {"id": "T4", "assigned_at": "2026-12-19T21:10:00+09:00", "claimed_by": "", "owner": "muse"}),
        ("대기", {"id": "T5", "assigned_at": "2026-12-19T21:29:00+09:00", "claimed_by": "", "owner": "muse"}),
    ]
    r = evaluate(rows, now)
    assert r["배정_선점_쌍"] == 2 and r["5분_수신확인율"] == 50.0, r
    assert [x["id"] for x in r["경고5분_후보"]] == ["T3"], r
    assert [x["id"] for x in r["재배정10분_후보"]] == ["T4"], r
    print("self-test PASS", json.dumps(r, ensure_ascii=False))
    return 0

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    r = evaluate(scan(), datetime.datetime.now())
    if a.json:
        print(json.dumps(r, ensure_ascii=False, indent=1))
    else:
        print(f"배정 수신확인 {r['기준시각']} · 쌍 {r['배정_선점_쌍']}건 · 5분내 {r['5분내_확인']}건({r['5분_수신확인율']}%) · 10분내 {r['10분내_확인']}건({r['10분_수신확인율']}%) · 중앙값 {r['중앙값_분']}분 · 목표 90%")
        print(f"경고(5분) {len(r['경고5분_후보'])}건 · 재배정 후보(10분) {len(r['재배정10분_후보'])}건")
        for x in r["재배정10분_후보"][:10]:
            print(f"  재배정후보 {x['id']} owner={x['owner']} {x['age_min']}분")
    return 0

if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_assign_ack', 1, True)
    sys.exit(main())
