#!/usr/bin/env python3
"""261229-248 검증: user_ov 맞교환·대근 단일 트랜잭션 + expected_revision 409 + 동시성 레이스.

routes/shift.py 의 _shift_ov_apply_tx 를 임시 SQLite DB 에서 직접 돌린다.
"""
import importlib.util
import os
import sqlite3
import sys
import tempfile
import threading

SHIFT_PY = "/home/fred9303/.hermes/services/runtime/dashboard/routes/shift.py"

spec = importlib.util.spec_from_file_location("shift_routes_248", SHIFT_PY)
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

tmpd = tempfile.mkdtemp(prefix="kr32_248_")
db = os.path.join(tmpd, "shift_dia.db")
A, B = "T248A", "T248B"
D = "2026-12-23"
fails = []


def chk(name, cond, extra=""):
    print(("PASS " if cond else "FAIL ") + name + ((" · " + str(extra)) if extra else ""))
    if not cond:
        fails.append(name)


def rows():
    con = sqlite3.connect(db)
    r = dict(con.execute("SELECT emp||'|'||ymd, val FROM user_ov").fetchall())
    con.close()
    return r


def rev(emp):
    con = sqlite3.connect(db)
    r = mod._shift_rev_get(con, emp)
    con.close()
    return r


# 1) 맞교환: 두 사번 두 칸을 한 트랜잭션으로
r1 = mod._shift_ov_apply_tx(db, [
    {"emp": A, "ymd": D, "val": {"t": "night", "n": 25}},
    {"emp": B, "ymd": D, "val": {"t": "day", "n": 3}},
], expected_revision={A: 0, B: 0})
chk("1 swap commit revs", r1["revs"] == {A: 1, B: 1}, r1)
chk("1 rows", rows() == {A + "|" + D: '{"t":"night","n":25}', B + "|" + D: '{"t":"day","n":3}'}, rows())

# 2) expected_revision 불일치 → ShiftRevConflict, 아무것도 안 바뀜
try:
    mod._shift_ov_apply_tx(db, [
        {"emp": A, "ymd": D, "val": {"t": "day", "n": 1}},
        {"emp": B, "ymd": D, "val": {"t": "night", "n": 2}},
    ], expected_revision={A: 0, B: 1})
    chk("2 conflict raised", False, "no exception")
except mod.ShiftRevConflict as e:
    chk("2 conflict raised", True, e.current)
    chk("2 conflict current", e.current == {A: 1}, e.current)
chk("2 rows unchanged", rows() == {A + "|" + D: '{"t":"night","n":25}', B + "|" + D: '{"t":"day","n":3}'}, rows())
chk("2 rev unchanged", (rev(A), rev(B)) == (1, 1), (rev(A), rev(B)))

# 3) 한쪽만 낡은 expected_revision → 전체 롤백(원자성)
try:
    mod._shift_ov_apply_tx(db, [
        {"emp": A, "ymd": D, "val": "휴충당"},
        {"emp": B, "ymd": D, "val": "휴충당"},
    ], expected_revision={A: 1, B: 0})
    chk("3 partial conflict raised", False, "no exception")
except mod.ShiftRevConflict as e:
    chk("3 partial conflict raised", e.current == {B: 1}, e.current)
chk("3 atomic rollback", rows()[A + "|" + D] == '{"t":"night","n":25}' and rev(A) == 1, rows())

# 4) 동시 레이스: 8스레드가 같은 expected_revision 으로 맞교환 → 정확히 1건만 성공, 나머지 409
N = 8
res = []
bar = threading.Barrier(N)
lock = threading.Lock()


def worker(i):
    try:
        bar.wait()
        out = mod._shift_ov_apply_tx(db, [
            {"emp": A, "ymd": D, "val": {"t": "day", "n": 100 + i}},
            {"emp": B, "ymd": D, "val": {"t": "night", "n": 200 + i}},
        ], expected_revision={A: 1, B: 1})
        with lock:
            res.append(("ok", i, out["revs"]))
    except mod.ShiftRevConflict as e:
        with lock:
            res.append(("409", i, e.current))
    except Exception as e:
        with lock:
            res.append(("err", i, repr(e)))


ts = [threading.Thread(target=worker, args=(i,)) for i in range(N)]
[t.start() for t in ts]
[t.join() for t in ts]
oks = [x for x in res if x[0] == "ok"]
cfs = [x for x in res if x[0] == "409"]
errs = [x for x in res if x[0] == "err"]
chk("4 race one winner", len(oks) == 1, (len(oks), len(cfs), len(errs)))
chk("4 race rest 409", len(cfs) == N - 1, len(cfs))
chk("4 race revs", (rev(A), rev(B)) == (2, 2), (rev(A), rev(B)))
chk("4 race pair consistent", rows()[A + "|" + D].replace("100", "x").replace("101", "x").replace("102", "x").replace("103", "x").replace("104", "x").replace("105", "x").replace("106", "x").replace("107", "x") == '{"t":"day","n":x}'
    and rows()[B + "|" + D].replace("200", "x").replace("201", "x").replace("202", "x").replace("203", "x").replace("204", "x").replace("205", "x").replace("206", "x").replace("207", "x") == '{"t":"night","n":x}', rows())

# 5) 대근 + 삭제 한 트랜잭션
r5 = mod._shift_ov_apply_tx(db, [
    {"emp": B, "ymd": D, "delete": True},
    {"emp": A, "ymd": "2026-12-24", "val": "대근"},
], expected_revision={A: 2, B: 2})
chk("5 대근+삭제 tx", r5["revs"] == {A: 3, B: 3} and (B + "|" + D) not in rows() and rows()[A + "|2026-12-24"] == "대근", r5)

# 6) 정수 expected_revision 하나로도 검사
try:
    mod._shift_ov_apply_tx(db, [{"emp": A, "ymd": D, "val": "x"}], expected_revision=2)
    chk("6 int expected conflict", False, "no exception")
except mod.ShiftRevConflict as e:
    chk("6 int expected conflict", e.current == {A: 3}, e.current)

# 7) 스위치 확인
os.environ["SHIFT_REV_GUARD_V1"] = "0"
chk("7 guard off", mod._shift_rev_guard_v1() is False)
os.environ.pop("SHIFT_REV_GUARD_V1", None)
chk("7 guard default on", mod._shift_rev_guard_v1() is True)

print("RESULT", "ALL_PASS" if not fails else ("FAILS=" + ",".join(fails)))
sys.exit(1 if fails else 0)
