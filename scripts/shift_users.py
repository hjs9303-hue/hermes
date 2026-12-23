"""shift_users.py — 교번앱 사번 다중사용자·120일 순환DB·오늘 다이아 매칭 (261216-47 1/3).

shift_dia.db 에 붙어:
  - users(emp PK, name, office, jo, pat_offset, kind, num, updated)
  - pattern(office, idx, t, n)  ← 이미 있는 마스터 순환(광안120·호포126)
  - plan2027(date, t, n)        ← 확정 계획
으로 '사번 → 오늘 다이아'를 계산한다.

계산 규칙은 앱 00-core.js baseEntry 와 같다:
  diff = (date - START).days
  idx  = (diff + pat_offset) mod len
  주말/공휴일(일요일 포함)에 day 번호 > 49 면 'off'(퐁당휴)
  확정 계획(plan2027)이 있으면 그걸 우선한다.
"""
import sqlite3
import datetime, sys
import os  # 261221-SHIFT-P3: _shift_core 롤백 플래그(SHIFT_SSOT_ENGINE) 읽기

START = "2026-05-31"
WEEKEND_LIMIT = 49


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


def _con(db_path):
    c = sqlite3.connect(str(db_path), timeout=15)
    c.execute(
        "CREATE TABLE IF NOT EXISTS users("
        "emp TEXT PRIMARY KEY, name TEXT, office TEXT, jo TEXT, "
        "pat_offset INTEGER, kind TEXT, num INTEGER, pat_set INTEGER, updated REAL)"
    )
    return c


def init_db(db_path):
    c = _con(db_path)
    c.commit()
    c.close()


def upsert_user(db_path, emp, name="", office="gwangan", jo="A",
                pat_offset=None, kind="", num=None, pat_set=0):
    emp = str(emp or "").strip()
    if not emp:
        raise ValueError("emp required")
    import time as _t
    c = _con(db_path)
    c.execute(
        "INSERT INTO users(emp,name,office,jo,pat_offset,kind,num,pat_set,updated) "
        "VALUES(?,?,?,?,?,?,?,?,?) "
        "ON CONFLICT(emp) DO UPDATE SET name=excluded.name, office=excluded.office, "
        "jo=excluded.jo, pat_offset=excluded.pat_offset, kind=excluded.kind, "
        "num=excluded.num, pat_set=excluded.pat_set, updated=excluded.updated",
        (emp, str(name or ""), str(office or "gwangan"), str(jo or "A"),
         pat_offset, str(kind or ""), num, 1 if pat_set else 0, _t.time()),
    )
    c.commit()
    c.close()
    return get_user(db_path, emp)


def get_user(db_path, emp):
    c = _con(db_path)
    c.row_factory = sqlite3.Row
    r = c.execute("SELECT * FROM users WHERE emp=?", (str(emp or "").strip(),)).fetchone()
    c.close()
    return dict(r) if r else None


def list_users(db_path, limit=200):
    # 261220-339: 개수가 글자·없음·무한값이면 sqlite 오류로 죽지 않게 기본값으로 본다
    limit = max(1, min(1000, _to_int(limit, 200) or 200))
    c = _con(db_path)
    c.row_factory = sqlite3.Row
    rows = c.execute("SELECT * FROM users ORDER BY updated DESC LIMIT ?", (limit,)).fetchall()
    c.close()
    return [dict(r) for r in rows]


def _pattern(db_path, office):
    # 261220-285: 순환표가 아직 없거나 사업소 모양이 깨져도 계산 전체가 죽지 않게 빈 순환으로 본다
    c = _con(db_path)
    try:
        rows = c.execute(
            "SELECT idx, t, n FROM pattern WHERE office=? ORDER BY idx",
            (str(office or "gwangan"),),
        ).fetchall()
    except sqlite3.Error:
        rows = []
    c.close()
    # 261220-1172: 번호에 빈틈·중복이 있으면 뒤 항목이 앞으로 밀려
    # 잘못된 다이아를 주므로, 0부터 빠짐없이 이어질 때만 순환표로 쓴다
    idxs = [r[0] for r in rows]
    if idxs != list(range(len(rows))):
        return []
    return [(r[1] or "off", r[2]) for r in rows]


def _plan2027(db_path, ds):
    c = _con(db_path)
    try:
        r = c.execute("SELECT t, n FROM plan2027 WHERE date=?", (ds,)).fetchone()
    except sqlite3.Error:
        r = None
    c.close()
    return (r[0], r[1]) if r else None


def load_holidays(dash_dir=None):
    """00-core.js 의 HOLIDAYS 상수에서 공휴일 날짜 집합을 읽는다.
    (shift_data.json 에는 공휴일 표가 없다 — 앱 JS 상수가 정본)"""
    import re
    try:
        base = dash_dir or "/home/fred9303/.hermes/services/runtime/dashboard"
        src = open(
            base + "/shift_src/modules/00-core.js", encoding="utf-8"
        ).read()
        out = set()
        i = src.find("const HOLIDAYS=")
        j = src.find("};", i) if i >= 0 else -1
        if i < 0 or j <= i:
            # 261220 휴일표 고착 방어: 정본 표가 없으면 파일 전체 날짜를 긁지 않고 알린다
            print("휴일표(HOLIDAYS)를 찾지 못해 공휴일 판정을 건너뛰어요", file=sys.stderr)
            return set()
        for d in re.findall(r"'(\d{4}-\d{2}-\d{2})'", src[i:j]):
            out.add(d)
        if not out:
            print("휴일표(HOLIDAYS)가 비어 공휴일 판정을 건너뛰어요", file=sys.stderr)
        return out
    except Exception as e:
        print("휴일표를 읽지 못해 공휴일 판정을 건너뛰어요: " + type(e).__name__, file=sys.stderr)
        return set()


_HOLIDAYS_CACHE = None


def _is_holiday(ds, holidays=None):
    """일요일 또는 공휴일이면 True(261219-SHQA1).

    공휴일 표 정본은 00-core.js HOLIDAYS(load_holidays). holidays를 넘기면
    그 집합을 쓰고, 안 넘기면 정본 표를 한 번 읽어 캐시한다.
    """
    global _HOLIDAYS_CACHE
    try:
        d = datetime.date.fromisoformat(ds)
    except (TypeError, ValueError):
        return False
    if d.weekday() == 6:
        return True
    if holidays is None:
        if _HOLIDAYS_CACHE is None:
            _loaded = load_holidays()
            # 한 번의 읽기 실패(빈 집합)를 캐시에 고착시키지 않고 다음에 다시 읽는다
            if _loaded:
                _HOLIDAYS_CACHE = _loaded
            holidays = _loaded
        else:
            holidays = _HOLIDAYS_CACHE
    if not isinstance(holidays, (set, list, tuple, dict)):
        return False
    return ds in holidays


def _to_int(v, default=0):
    """숫자 아닌 값(예: 'bad', 'abc')이 와도 default 로 떨어지는 안전 변환 (261220-129)."""
    # 261220-1408: 참값·소수는 맞춤값으로 인정하지 않는다(순환 밀림 방지)
    if isinstance(v, bool):
        return default
    if isinstance(v, float):
        return int(v) if v == v and v not in (float("inf"), float("-inf")) and v.is_integer() else default
    if isinstance(v, str):
        s = v.strip()
        return int(s) if s.lstrip("-").isdigit() and s.isascii() else default
    try:
        if v is None or v == "":
            return default
        return int(v)
    except (TypeError, ValueError, OverflowError):
        # 261220-339: 무한값(inf)도 깨진 숫자로 보고 기본값으로 떨어진다
        return default


def _office_kr(office, default=None):
    """261221-SHIFT-P3: 사업소 한글명은 core 규칙(offices)이 정본. 없으면 기본값."""
    _c = _shift_core()
    if _c is not None:
        try:
            return (_c.load_rules().get("offices") or {}).get(office, default or office)
        except Exception:
            pass
    return default or office


def dia_for(db_path, office, pat_offset, ds, holidays=None):
    """그 날짜의 다이아. 반환 {t, n, src}."""
    # 261220-285: 깨진 날짜 하나로 교번 계산 전체가 죽지 않게 휴무·없음으로 본다
    try:
        d = datetime.date.fromisoformat(ds)
    except (TypeError, ValueError):
        return {"t": "off", "n": None, "src": "none"}
    p = _plan2027(db_path, ds)
    if p and p[0]:
        # 261220-339: 무한값 번호가 결과로 새어 JSON을 깨지 않게 없음으로 본다
        n = p[1] if not (isinstance(p[1], float) and p[1] != p[1] or p[1] in (float("inf"), float("-inf"))) else None
        return {"t": p[0], "n": n, "src": "plan2027"}
    pat = _pattern(db_path, office)
    if not pat:
        return {"t": "off", "n": None, "src": "none"}
    diff = (d - datetime.date.fromisoformat(START)).days
    idx = (diff + _to_int(pat_offset, 0)) % len(pat)
    t, n = pat[idx]
    dow = d.weekday()  # 0=월 .. 6=일
    is_wk = dow >= 5 or _is_holiday(ds, holidays)
    if is_wk and t == "day" and n and _to_int(n, 0) > WEEKEND_LIMIT:
        t, n = "off", None
    if isinstance(n, float) and (n != n or n in (float("inf"), float("-inf"))):
        n = None
    return {"t": t, "n": n, "src": "pattern", "idx": idx}


def today_for_emp(db_path, emp, ds=None, holidays=None):
    u = get_user(db_path, emp)
    if not u:
        return None
    ds = ds or datetime.date.today().isoformat()
    r = dia_for(db_path, u.get("office") or "gwangan",
                u.get("pat_offset") or 0, ds, holidays=holidays)
    r["emp"] = u.get("emp")
    r["name"] = u.get("name")
    r["office"] = u.get("office") or "gwangan"
    r["date"] = ds
    return r


if __name__ == "__main__":
    import sys
    _args = sys.argv[1:]
    if _args and _args not in (["-h"], ["--help"]):
        print("사용법: shift_users.py [-h|--help] (라이브러리라 인자 없이 실행하면 안내만 나옵니다)", file=sys.stderr)
        raise SystemExit(2)
    print("shift_users.py는 교번앱 사번·순환 계산 라이브러리예요. 직접 실행으로는 아무것도 하지 않고, 앱 서버가 import해서 씁니다.")
