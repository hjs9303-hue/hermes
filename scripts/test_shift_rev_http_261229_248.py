#!/usr/bin/env python3
"""261229-248 HTTP 레이스 시험: /shift-app/api/user-ov-tx 에 동시 6요청 → 1건 200, 5건 409."""
import json
import sqlite3
import threading
import urllib.request

BASE = "http://127.0.0.1:8082"
X, Y = "T248X", "T248Y"
D = "2026-12-23"
DB = "/home/fred9303/.hermes/services/runtime/dashboard/shift_dia.db"
N = 6


def post(path, body):
    req = urllib.request.Request(BASE + path, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=20) as r:
            return r.status, json.loads(r.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode() or "{}")


def get(path):
    with urllib.request.urlopen(BASE + path, timeout=20) as r:
        return json.loads(r.read().decode())


# 정리 후 시작
con = sqlite3.connect(DB)
con.execute("DELETE FROM user_ov WHERE emp IN (?,?)", (X, Y))
try:
    con.execute("DELETE FROM shift_rev WHERE emp IN (?,?)", (X, Y))
except Exception:
    pass
con.commit(); con.close()

g0 = get("/shift-app/api/user-ov?emp=" + X)
print("initial rev", g0.get("rev"), "rows", len(g0.get("user_ov") or {}))

res = []
bar = threading.Barrier(N)
lock = threading.Lock()


def w(i):
    bar.wait()
    st, body = post("/shift-app/api/user-ov-tx", {
        "ops": [{"emp": X, "ymd": D, "val": {"t": "night", "n": 20 + i}},
                {"emp": Y, "ymd": D, "val": {"t": "day", "n": 1 + i}}],
        "expected_revision": {X: 0, Y: 0},
    })
    with lock:
        res.append((st, body.get("code"), body.get("revs")))


ts = [threading.Thread(target=w, args=(i,)) for i in range(N)]
[t.start() for t in ts]
[t.join() for t in ts]
ok = [r for r in res if r[0] == 200]
cf = [r for r in res if r[0] == 409]
print("race:", len(ok), "x200,", len(cf), "x409", "codes", sorted(set(str(r[1]) for r in cf)))

gx = get("/shift-app/api/user-ov?emp=" + X)
gy = get("/shift-app/api/user-ov?emp=" + Y)
print("after rev", gx.get("rev"), gy.get("rev"), "vals", gx.get("user_ov", {}).get(D), gy.get("user_ov", {}).get(D))

st2, b2 = post("/shift-app/api/user-ov-tx", {
    "ops": [{"emp": X, "ymd": D, "val": "stale"}],
    "expected_revision": {X: 0},
})
print("stale expected ->", st2, b2.get("code"), b2.get("current_revision"))

# 단건 user-ov 도 expected_revision 지원
st3, b3 = post("/shift-app/api/user-ov", {"emp": X, "ymd": D, "val": "단건", "expected_revision": 99})
print("single stale ->", st3, b3.get("code"))
st4, b4 = post("/shift-app/api/user-ov", {"emp": X, "ymd": D, "val": "단건", "expected_revision": 1})
print("single ok ->", st4, b4.get("ok"), b4.get("rev"))

# 정리
for e in (X, Y):
    post("/shift-app/api/user-ov", {"emp": e, "ymd": D, "delete": True})
con = sqlite3.connect(DB)
con.execute("DELETE FROM user_ov WHERE emp IN (?,?)", (X, Y))
try:
    con.execute("DELETE FROM shift_rev WHERE emp IN (?,?)", (X, Y))
except Exception:
    pass
con.commit(); con.close()
print("cleaned")

ok_all = (len(ok) == 1 and len(cf) == N - 1 and gx.get("rev") == 1 and gy.get("rev") == 1
          and st2 == 409 and st3 == 409 and st4 == 200)
print("RESULT", "ALL_PASS" if ok_all else "FAIL")
