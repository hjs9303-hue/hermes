#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""shift_db_build.py — 교번앱 다이아 자료를 SQLite 로 옮긴다 (261217-DB03).

원본: dashboard/shift_dia.json (324KB) + dashboard/shift_data.json (112KB)
결과: dashboard/shift_dia.db  (SQLite, WAL)

표:
  dia(office, kind, n, json)   — 다이아 하나의 시간표 조각(legs·marks)
  meta(key, value)             — start, st, tr, subway, commute
  pattern(office, idx, t, n)   — 기본 교번 패턴(gwangan 120, hopo 126)
  overrides(date, json)        — 수동 변경(ov)
  plan2027(date, t, n)         — 2027 계획
  commute(shift, kind) → 앞으로 확장할 시간표

실행: python3 shift_db_build.py [--check]
  인자 없음 : DB를 다시 만든다.
  --check : 원본과 DB 건수·내용이 같은지 표본 대조만 한다.
  -h/--help : 사용법만 보여준다. 그 밖 인자는 rc2로 아무것도 쓰지 않는다.
"""
from __future__ import annotations
import json, os, sqlite3, sys, time

BASE = "/home/fred9303/.hermes/services/runtime/dashboard"
DIA = os.path.join(BASE, "shift_dia.json")
DATA = os.path.join(BASE, "shift_data.json")
DB = os.path.join(BASE, "shift_dia.db")


def _load_json(path):
    # 261220-324: 원본이 없거나 깨지면 traceback 대신 또렷한 FAIL로 알린다
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f), None
    except Exception as e:
        return None, "%s: %s" % (type(e).__name__, str(e)[:120])


def _shift_core():
    """261221-SHIFT-P3: 출퇴근 계산 단일 정본. SHIFT_SSOT_ENGINE=0 이면 None(기존 로컬 폴백)."""
    if os.getenv("SHIFT_SSOT_ENGINE", "1") == "0":
        return None
    try:
        import sys as _sys
        _p = os.path.join(os.environ.get("SHIFT_REAL_HOME", "/home/fred9303"), ".hermes/shared/lib")
        if _p not in _sys.path:
            _sys.path.insert(0, _p)
        import shift_commute_core as _core
        return _core
    except Exception:
        return None


def _scalar(v):
    return v if v is None or isinstance(v, (str, int, float)) else None


def build():
    if os.getenv("SHIFT_DB_STRICT_PRESERVE_V1", "1") == "0":
        print("HOLD: rebuild disabled; previous database preserved")
        return -1
    t0 = time.time()
    dia, err = _load_json(DIA)
    if err:
        print("FAIL 다이아 원본을 읽을 수 없어요:", err, "(기존 DB 그대로 둠)")
        return -1
    data, err = _load_json(DATA)
    if err:
        print("FAIL 교번 원본을 읽을 수 없어요:", err, "(기존 DB 그대로 둠)")
        return -1
    if not isinstance(dia, dict):
        dia = {}
    if not isinstance(data, dict):
        data = {}
    # 261220-431: 원본이 읽혀도 다이아·교번 패턴이 비면 빈 DB로 기존 DB를 덮지 않는다
    _ndia = sum(1 for kinds in dia.values() if isinstance(kinds, dict)
                for recs in kinds.values() if isinstance(recs, dict)
                for n in recs if str(n).lstrip("-").isdigit())
    _pat = {o: len(data.get(o)) if isinstance(data.get(o), list) else 0 for o in ("gwangan", "hopo")}
    _npat = sum(_pat.values())
    if not _ndia or not _pat["gwangan"] or not _pat["hopo"]:
        print("FAIL 다이아·교번 원본이 비어 있어요(dia=%d gwangan=%d hopo=%d) (기존 DB 그대로 둠)" % (_ndia, _pat["gwangan"], _pat["hopo"]))
        return -1
    # Pinned source contract (gwangan 120, hopo 126): owner must validate current official pattern.
    if _pat != {"gwangan": 120, "hopo": 126}:
        print("HOLD: pattern length mismatch; previous database preserved")
        return -1
    # 261220-2143: 1과 01처럼 정규화하면 겹치는 다이아 번호는 쓰기 전에 막아 기존 DB를 지킨다
    _seen = set()
    for office, kinds in dia.items():
        if not isinstance(kinds, dict):
            continue
        for kind, recs in kinds.items():
            if not isinstance(recs, dict):
                continue
            for n in recs:
                try:
                    nn = int(n)
                except (TypeError, ValueError):
                    continue
                key = (office, kind, nn)
                if key in _seen:
                    print("FAIL 다이아 번호가 겹쳐요(%s %s %d) (기존 DB 그대로 둠)" % key)
                    return -1
                _seen.add(key)
    # 261220-981: 원본이 일부만 읽혀 건수가 절반 미만으로 줄면 기존 DB를 작은 DB로 덮지 않는다
    if os.path.exists(DB):
        try:
            _old = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=15)
            _old_dia = _old.execute("SELECT COUNT(*) FROM dia").fetchone()[0]
            _old_pat = dict(_old.execute("SELECT office, COUNT(*) FROM pattern GROUP BY office").fetchall())
            _old.close()
        except sqlite3.Error:
            print("HOLD: old dia/pattern read failed; previous database preserved")
            return -1
        if (_old_dia and _ndia * 2 < _old_dia) or any(_old_pat.get(o) and _pat[o] * 2 < _old_pat[o] for o in _pat):
            print("FAIL 원본 건수가 기존 DB의 절반 미만이에요(dia %d->%d, gwangan %d->%d, hopo %d->%d) (기존 DB 그대로 둠)" % (_old_dia, _ndia, _old_pat.get("gwangan", 0), _pat["gwangan"], _old_pat.get("hopo", 0), _pat["hopo"]))
            return -1
    # 261220-1243: 부분 원본이 수동변경·2027계획·메타만 비워 기존 DB를 덮지 않는다
    _new_extra = {
        "overrides": len(data.get("ov")) if isinstance(data.get("ov"), dict) else 0,
        "plan2027": sum(1 for v in data.get("plan2027", {}).values() if isinstance(v, list) and v) if isinstance(data.get("plan2027"), dict) else 0,
        "meta": sum(1 for k in ("start", "st", "tr", "subway", "commute") if k in data),
    }
    if os.path.exists(DB):
        try:
            _old = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=15)
            _old_extra = {tb: _old.execute("SELECT COUNT(*) FROM " + tb).fetchone()[0] for tb in _new_extra}
            _old.close()
        except sqlite3.Error:
            print("HOLD: old extra metadata read failed; previous database preserved")
            return -1
        _lost = [tb for tb, n in _new_extra.items() if _old_extra.get(tb) and n * 2 < _old_extra[tb]]
        if _lost:
            print("FAIL 부분 원본이라 기존 DB를 지켰어요(%s)" % ", ".join("%s %d->%d" % (tb, _old_extra[tb], _new_extra[tb]) for tb in _lost))
            return -1
    # 261224-SHIFTDB1: 재빌드가 users(사번·pat_offset) 표를 지우지 않게 기존 DB 에서 먼저 읽어 둔다
    _users_old = []
    if os.path.exists(DB):
        try:
            _uc = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=15)
            try:
                _users_old = _uc.execute(
                    "SELECT emp, name, office, jo, pat_offset, kind, num, pat_set, updated FROM users").fetchall()
            except sqlite3.Error:
                _uc.close()
                print("HOLD: old user records unreadable; previous database preserved")
                return -1
            _uc.close()
        except sqlite3.Error:
            print("HOLD: old user records unreadable; previous database preserved")
            return -1
    # 261227-STRUCTB: 재빌드가 개인 근무 변경(user_ov) 표를 버리지 않게 기존 DB 에서 먼저 읽어 둔다
    _keep_user_ov = os.getenv("SHIFT_DB_KEEP_USER_OV_1227", "1") != "0"
    if not _keep_user_ov and os.path.exists(DB):
        print("HOLD: override preservation disabled; previous database preserved")
        return -1
    _user_ov_old = []
    if _keep_user_ov and os.path.exists(DB):
        try:
            _ovc = sqlite3.connect("file:%s?mode=ro" % DB, uri=True, timeout=15)
            try:
                _user_ov_old = _ovc.execute(
                    "SELECT emp, ymd, val, updated_at FROM user_ov").fetchall()
            except sqlite3.Error:
                _ovc.close()
                print("HOLD: old overrides unreadable; previous database preserved")
                return -1
            _ovc.close()
        except sqlite3.Error:
            print("HOLD: old overrides unreadable; previous database preserved")
            return -1
    con = sqlite3.connect(DB + ".tmp", timeout=15)
    con.execute("PRAGMA journal_mode=WAL")
    con.executescript("""
    DROP TABLE IF EXISTS dia;
    DROP TABLE IF EXISTS meta;
    DROP TABLE IF EXISTS pattern;
    DROP TABLE IF EXISTS overrides;
    DROP TABLE IF EXISTS plan2027;
    CREATE TABLE IF NOT EXISTS users(emp TEXT PRIMARY KEY, name TEXT, office TEXT, jo TEXT,
                     pat_offset INTEGER, kind TEXT, num INTEGER, pat_set INTEGER, updated REAL);
    CREATE TABLE dia(office TEXT NOT NULL, kind TEXT NOT NULL, n INTEGER NOT NULL,
                     json TEXT NOT NULL, PRIMARY KEY(office, kind, n));
    CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
    CREATE TABLE pattern(office TEXT NOT NULL, idx INTEGER NOT NULL, t TEXT, n INTEGER,
                         PRIMARY KEY(office, idx));
    CREATE TABLE overrides(date TEXT PRIMARY KEY, json TEXT NOT NULL);
    CREATE TABLE plan2027(date TEXT PRIMARY KEY, t TEXT, n INTEGER);
    """)
    for _u in _users_old:
        con.execute("INSERT OR REPLACE INTO users(emp,name,office,jo,pat_offset,kind,num,pat_set,updated)"
                    " VALUES(?,?,?,?,?,?,?,?,?)", _u)
    # 261227-STRUCTB: user_ov(사번별 개인 근무 변경) 표를 새 DB 에도 만들고 기존 행을 그대로 옮긴다
    if _keep_user_ov:
        con.execute("DROP TABLE IF EXISTS user_ov")
        con.execute("CREATE TABLE user_ov(emp TEXT NOT NULL, ymd TEXT NOT NULL, val TEXT NOT NULL, "
                    "updated_at REAL NOT NULL, PRIMARY KEY(emp, ymd))")
        for _ov in _user_ov_old:
            con.execute("INSERT OR REPLACE INTO user_ov(emp,ymd,val,updated_at) VALUES(?,?,?,?)", _ov)
    nd = 0
    for office, kinds in dia.items():
        if not isinstance(kinds, dict):
            continue
        for kind, recs in kinds.items():
            if not isinstance(recs, dict):
                continue
            for n, rec in recs.items():
                try:
                    nn = int(n)
                except (TypeError, ValueError):
                    continue
                _c = _shift_core()
                if _c is not None and isinstance(rec, dict):
                    for _k in ("s", "e"):
                        _v = rec.get(_k)
                        if isinstance(_v, str) and _v.strip():
                            try:
                                _c.to_min(_v.strip()[:5])
                            except Exception:
                                rec = dict(rec); rec.pop(_k, None)
                con.execute("INSERT INTO dia(office,kind,n,json) VALUES(?,?,?,?)",
                            (office, kind, nn, json.dumps(rec, ensure_ascii=False, separators=(",", ":"))))
                nd += 1
    for k in ("start", "st", "tr", "subway", "commute"):
        if k in data:
            con.execute("INSERT OR REPLACE INTO meta(key,value) VALUES(?,?)",
                        (k, json.dumps(data[k], ensure_ascii=False, separators=(",", ":"))))
    for office in ("gwangan", "hopo"):
        arr = data.get(office)
        if not isinstance(arr, list):
            arr = []
        for i, item in enumerate(arr):
            t = _scalar(item[0]) if isinstance(item, list) and item else None
            n = _scalar(item[1]) if isinstance(item, list) and len(item) > 1 else None
            con.execute("INSERT INTO pattern(office,idx,t,n) VALUES(?,?,?,?)", (office, i, t, n))
    ov = data.get("ov")
    for d, v in (ov if isinstance(ov, dict) else {}).items():
        con.execute("INSERT INTO overrides(date,json) VALUES(?,?)",
                    (d, json.dumps(v, ensure_ascii=False)))
    plan = data.get("plan2027")
    for d, v in (plan if isinstance(plan, dict) else {}).items():
        if isinstance(v, list) and v:
            con.execute("INSERT INTO plan2027(date,t,n) VALUES(?,?,?)",
                        (d, _scalar(v[0]), _scalar(v[1]) if len(v) > 1 else None))
    con.commit()
    con.execute("PRAGMA optimize")
    con.close()
    os.replace(DB + ".tmp", DB)
    sz = os.path.getsize(DB)
    print("built", DB, f"{sz/1024:.0f}KB", f"dia={nd}", f"{time.time()-t0:.1f}s")
    return nd


def check():
    dia, err = _load_json(DIA)
    if err:
        print("FAIL 다이아 원본을 읽을 수 없어요:", err)
        print("VERDICT FAIL")
        return False
    if not isinstance(dia, dict):
        dia = {}
    if not os.path.exists(DB):
        print("FAIL 다이아 DB가 없어요:", DB)
        print("VERDICT FAIL")
        return False
    con = sqlite3.connect(DB, timeout=15)
    ok = True
    try:
        n_db = con.execute("SELECT COUNT(*) FROM dia").fetchone()[0]
    except sqlite3.Error as e:
        print("FAIL 다이아 DB를 읽을 수 없어요:", str(e)[:120])
        con.close()
        print("VERDICT FAIL")
        return False
    def _valid(n):
        try:
            int(n)
            return True
        except (TypeError, ValueError):
            return False
    n_js = sum(1 for kinds in dia.values() if isinstance(kinds, dict)
               for recs in kinds.values() if isinstance(recs, dict)
               for n in recs if _valid(n))
    print("dia count db", n_db, "json", n_js, "OK" if n_db == n_js and n_js else "MISMATCH")
    # 261220-1046: 원본·DB가 둘 다 0건이면 같은 숫자라도 검수 통과로 숨기지 않는다
    if not n_js:
        print("FAIL 다이아 원본이 비어 있어요")
    ok &= bool(n_js) and n_db == n_js
    # 261220-1243: 대조는 다이아만이 아니라 패턴·수동변경·계획·메타 손실도 잡는다
    _data, _derr = _load_json(DATA)
    if _derr or not isinstance(_data, dict):
        print("FAIL 교번 원본을 읽을 수 없어요:", _derr or "모양 깨짐")
        ok = False
    else:
        _expect = {
            "pattern": sum(len(_data.get(o)) if isinstance(_data.get(o), list) else 0 for o in ("gwangan", "hopo")),
            "overrides": len(_data.get("ov")) if isinstance(_data.get("ov"), dict) else 0,
            "plan2027": sum(1 for v in _data.get("plan2027", {}).values() if isinstance(v, list) and v) if isinstance(_data.get("plan2027"), dict) else 0,
            "meta": sum(1 for k in ("start", "st", "tr", "subway", "commute") if k in _data),
        }
        for _tb, _exp in _expect.items():
            try:
                _got = con.execute("SELECT COUNT(*) FROM " + _tb).fetchone()[0]
            except sqlite3.Error:
                _got = -1
            print(_tb, "count db", _got, "json", _exp, "OK" if _got == _exp else "MISMATCH")
            ok &= _got == _exp
        # 261220-2143: 패턴·메타가 비어도 0=0으로 통과하지 않는다 (수동변경·2027계획 0은 허용)
        try:
            _pat_db = dict(con.execute("SELECT office, COUNT(*) FROM pattern GROUP BY office").fetchall())
        except sqlite3.Error:
            _pat_db = {}
        for _o in ("gwangan", "hopo"):
            _pat_js = len(_data.get(_o)) if isinstance(_data.get(_o), list) else 0
            if not _pat_js or not _pat_db.get(_o):
                print("FAIL %s 패턴이 비어 있어요(db %d, json %d)" % (_o, _pat_db.get(_o, 0), _pat_js))
                ok = False
        try:
            _meta_db = con.execute("SELECT COUNT(*) FROM meta").fetchone()[0]
        except sqlite3.Error:
            _meta_db = 0
        if not _expect["meta"] or not _meta_db:
            print("FAIL 메타가 비어 있어요(db %d, json %d)" % (_meta_db, _expect["meta"]))
            ok = False
    # 표본 20개 내용 대조
    import random
    random.seed(1)
    pairs = [(o, k, n) for o, kinds in dia.items() if isinstance(kinds, dict)
             for k, recs in kinds.items() if isinstance(recs, dict)
             for n in recs if _valid(n)]
    for o, k, n in random.sample(pairs, min(20, len(pairs))):
        row = con.execute("SELECT json FROM dia WHERE office=? AND kind=? AND n=?",
                          (o, k, int(n))).fetchone()
        if row is None:
            print("MISSING", o, k, n); ok = False; continue
        try:
            got = json.loads(row[0])
        except Exception:
            got = None
        if got != dia[o][k][n]:
            print("MISMATCH", o, k, n); ok = False
    # 속도 비교: JSON 통째 파싱 vs SQLite 단건 조회
    t0 = time.perf_counter()
    for _ in range(20):
        json.load(open(DIA, encoding="utf-8"))
    t_json = (time.perf_counter() - t0) / 20
    t0 = time.perf_counter()
    for _ in range(200):
        row = con.execute("SELECT json FROM dia WHERE office='gwangan' AND kind='weekday' AND n=1").fetchone()
        if row is not None:
            json.loads(row[0])
    t_sql = (time.perf_counter() - t0) / 200
    print(f"JSON whole-parse {t_json*1000:.1f}ms  vs  SQLite one record {t_sql*1000:.3f}ms  ({t_json/t_sql:.0f}x)")
    con.close()
    print("VERDICT", "OK" if ok else "FAIL")
    return ok


USAGE = "사용법: python3 shift_db_build.py [--check]  (인자 없음=빌드, --check=대조만, -h/--help=사용법)"


if __name__ == "__main__":
    args = sys.argv[1:]
    if args in (["-h"], ["--help"]):
        print(USAGE)
        sys.exit(0)
    if args == ["--check"]:
        sys.exit(0 if check() else 1)
    if not args:
        sys.exit(0 if build() >= 0 else 1)
    print(USAGE, file=sys.stderr)
    sys.exit(2)
