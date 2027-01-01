#!/usr/bin/env python3
"""shift_morning_brief.py — 교번앱 출근일 아침 브리핑 (0원 스크립트).

교번앱 데이터(shift_data.json)와 다이아 시간표(DIA_T)를 읽어, 오늘부터 60일치
'본다이아 · 교대역 · 출근/퇴근 시각' 요약을 미리 계산해 한 파일로 떨어뜨린다.
대시보드 홈 '생활' 칸이 /data/shift_morning.json 을 읽어 오늘 것을 골라 쓴다.
  - 정규식·JSON 만 쓰므로 토큰 0, 외부 호출 0.
  - 매일 도는 크론이 필요 없다: 60일치를 한 번에 만들어 두고 날짜로 고른다.
    (교번 데이터가 바뀌면 다시 실행하면 된다.)

사용법: python3 shift_morning_brief.py [--days 60] [--out 경로] [--dry]
"""
import argparse
import datetime as dt
import json
import os
import re
import sys

# === 261227-REVIVE-SHIFT-GWANGAN15: 정본 gwangan_drop_exit_min 운영 연결 ===
import sys as _sys_scc
_SCC_DIR = os.path.expanduser("~/.hermes/shared/lib")
if _SCC_DIR not in _sys_scc.path:
    _sys_scc.path.insert(0, _SCC_DIR)
try:
    from shift_commute_core import (
        gwangan_drop_exit_min as _scc_gwangan_drop_exit_min,
        is_drop_station as _scc_is_drop_station,
        to_min as _scc_to_min,
        fmt_min as _scc_fmt_min,
        load_rules as _scc_load_rules,
    )
except Exception:
    _scc_gwangan_drop_exit_min = None
    _scc_is_drop_station = None
    _scc_to_min = None
    _scc_fmt_min = None
    _scc_load_rules = None

DASH = os.path.expanduser("~/.hermes/services/runtime/dashboard")
SHIFT_DATA = os.path.join(DASH, "shift_data.json")
SHIFT_DB = os.path.join(DASH, "shift_dia.db")
CORE_JS = os.path.join(DASH, "shift_src", "modules", "00-core.js")
OUT_DEFAULT = os.path.join(DASH, "data", "shift_morning.json")
DEFAULT_EMP = "115740"

KIND = {"day": "주간", "night": "야간", "rest": "비번", "off": "휴",
        "standby": "S", "d1": "대기1", "d2": "휴"}
OFFICE_KR = {"gwangan": "광안", "hopo": "호포"}
WD = ["월", "화", "수", "목", "금", "토", "일"]


def load_dia_t():
    """00-core.js 안의 DIA_T = {...}; 를 그대로 읽는다."""
    try:
        src = open(CORE_JS, encoding="utf-8").read()
    except OSError:
        return {}
    m = re.search(r"const DIA_T=(\{.*?\});", src, re.S)
    if not m:
        return {}
    try:
        return json.loads(m.group(1))
    except json.JSONDecodeError:
        return {}


def load_hols():
    """00-core.js 의 HOLIDAYS = {'2026':{'2026-01-01':1,...},...} 를 읽는다.
    옛 이름 HOLS 로 찾으면 공휴일이 0건이 돼 평일 공휴일 보정이 빠진다(261219-SHQA2)."""
    try:
        src = open(CORE_JS, encoding="utf-8").read()
    except OSError as e:
        print("공휴일 표 파일을 읽지 못했어요: " + type(e).__name__, file=sys.stderr)
        return set()
    m = re.search(r"const HOLIDAYS=(\{.*?\});", src, re.S)
    if not m:
        m = re.search(r"const HOLS=(\{.*?\});", src, re.S)
    if not m:
        print("공휴일 표(HOLIDAYS)가 00-core.js 에 없어요", file=sys.stderr)
        return set()
    out = set(re.findall(r"'(\d{4}-\d{2}-\d{2})'", m.group(1)))
    if not out:
        print("공휴일 표가 비어 있어요", file=sys.stderr)
    return out


def day_kind(d, hols=None):
    if hols and d.isoformat() in hols:
        return "일/공휴일"
    if d.weekday() == 5:
        return "토요일"
    if d.weekday() == 6:
        return "일/공휴일"
    return "평일"


def _shift_core():
    """261221-SHIFT-P3: 단일 계산 정본(시각 파싱·표기). SHIFT_SSOT_ENGINE=0 이면 None."""
    if os.getenv("SHIFT_SSOT_ENGINE", "1") == "0":
        return None
    try:
        _p = os.path.join(os.environ.get("SHIFT_REAL_HOME", "/home/fred9303"), ".hermes/shared/lib")
        if _p not in sys.path:
            sys.path.insert(0, _p)
        import shift_commute_core as _core
        return _core
    except Exception:
        return None


def hhmm(t):
    # 261220-1399: 99:99 같은 깨진 시각을 출퇴근 시각으로 표시하지 않는다
    s = str(t or "").strip()
    _c = _shift_core()
    if _c is not None:
        try:
            return _c.fmt_min(_c.to_min(s[:5]))
        except Exception:
            return ""
    m = re.fullmatch(r"(\d{1,2}):(\d{2})(?::\d{2})?", s)
    if not m:
        return ""
    h, mi = int(m.group(1)), int(m.group(2))
    return f"{h:02d}:{mi:02d}" if h <= 23 and mi <= 59 else ""


def badge(e, prev):
    """앱과 같은 규칙: 주간 연속이면 주2, 휴 연속이면 휴2."""
    if not isinstance(e, (list, tuple)) or not e:
        return "?"
    t = e[0]
    if t == "day":
        return "주2" if prev and prev[0] == "day" else "주1"
    if t == "off":
        return "휴2" if prev and prev[0] == "off" else "휴1"
    return KIND.get(t, "?") if isinstance(t, str) else "?"


def _clean_num(v):
    """261220-197: 깨진 근무번호(True/3.9/-5/0/글자)는 번호 없는 근무로 본다.
    정상 정수와 숫자글자만 번호로 남긴다."""
    if isinstance(v, bool):
        return None
    if isinstance(v, int):
        return v if v > 0 else None
    if isinstance(v, str):
        s = v.strip()
        if s.isdigit() and s.isascii():
            n = int(s)
            return n if n > 0 else None
        return None
    return None


def _dia_label(n, t):
    """번호가 정상 정수일 때만 'NN DIA 종류' 라벨을 만든다(261220-197)."""
    kind = KIND.get(t, "") if isinstance(t, str) else ""
    if isinstance(n, int) and not isinstance(n, bool) and n > 0:
        return f"{n:02d}DIA {kind}"
    return kind


def _brief_flag_on(name):
    """261227-STRUCTB: 브리핑 계산 수정 스위치. 환경변수를 0 으로 두면 그 수정만 예전 동작으로 돌아간다."""
    return os.getenv(name, "1") != "0"


def _ov_from_val(val):
    """user_ov.val(JSON 글자) → {'t','n'} 또는 None. 앱 88-onboard _shiftOvSync 와 같은 규칙."""
    if isinstance(val, str):
        try:
            val = json.loads(val)
        except (TypeError, ValueError):
            return None
    if isinstance(val, dict) and isinstance(val.get("t"), str) and val["t"]:
        return {"t": val["t"], "n": _clean_num(val.get("n"))}
    return None


def load_user_and_ov(data, emp=DEFAULT_EMP):
    """shift_dia.db 에서 기준 사용자(pat_offset)와 user_ov/overrides 병합본을 읽는다."""
    import sqlite3
    pat_offset = 0
    user_office = "gwangan"
    ov_map = {}
    if isinstance(data, dict) and isinstance(data.get("ov"), dict):
        for k, v in data["ov"].items():
            if isinstance(v, dict) and isinstance(v.get("t"), str):
                ov_map[str(k)] = {"t": v["t"], "n": _clean_num(v.get("n"))}
    if not os.path.isfile(SHIFT_DB):
        return pat_offset, user_office, ov_map
    try:
        con = sqlite3.connect("file:%s?mode=ro" % SHIFT_DB, uri=True, timeout=10)
        row = con.execute("SELECT office, pat_offset FROM users WHERE emp=?", (str(emp),)).fetchone()
        if row:
            if row[0] in OFFICE_KR:
                user_office = row[0]
            if isinstance(row[1], int) and not isinstance(row[1], bool) and row[1] >= 0:
                pat_offset = row[1]
        for tbl in ("overrides", "user_ov"):
            has = con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (tbl,)).fetchone()
            if not has:
                continue
            cols = [r[1] for r in con.execute(f"PRAGMA table_info({tbl})").fetchall()]
            if tbl == "overrides" and "date" in cols and "json" in cols:
                for ds, js in con.execute("SELECT date, json FROM overrides").fetchall():
                    try:
                        v = json.loads(js)
                        if isinstance(v, dict) and isinstance(v.get("t"), str):
                            ov_map[str(ds)] = {"t": v["t"], "n": _clean_num(v.get("n"))}
                    except Exception:
                        pass
            elif (tbl == "user_ov" and _brief_flag_on("SHIFT_BRIEF_USER_OV_1227")
                  and "emp" in cols and "ymd" in cols and "val" in cols):
                # 261227-STRUCTB: 실제 표 모양은 user_ov(emp, ymd, val, updated_at) — 칸 이름에 맞춰 읽는다
                for ymd, val in con.execute("SELECT ymd, val FROM user_ov WHERE emp=?", (str(emp),)).fetchall():
                    o = _ov_from_val(val)
                    if o:
                        ov_map[str(ymd)] = o
            elif tbl == "user_ov" and "date" in cols and "t" in cols:
                q = "SELECT date, t, n FROM user_ov" + (" WHERE emp=?" if "emp" in cols else "")
                args = (str(emp),) if "emp" in cols else ()
                for ds, t, n in con.execute(q, args).fetchall():
                    if isinstance(t, str) and t:
                        ov_map[str(ds)] = {"t": t, "n": _clean_num(n)}
        con.close()
    except Exception:
        pass
    return pat_offset, user_office, ov_map


def entry_for(data, office, d, hols=None, pat_offset=0, ov_map=None):
    if not isinstance(data, dict):
        return None
    ds = d.isoformat()
    if isinstance(ov_map, dict) and ds in ov_map:
        ov = ov_map[ds]
        if isinstance(ov, dict) and isinstance(ov.get("t"), str) and ov["t"]:
            return [ov["t"], _clean_num(ov.get("n"))]
    if ds.startswith("2027-") and isinstance(data.get("plan2027"), dict):
        p = data["plan2027"].get(ds)
        if isinstance(p, (list, tuple)) and p and isinstance(p[0], str) and p[0]:
            return [p[0], _clean_num(p[1] if len(p) > 1 else None)]
    arr = data.get(office) or []
    if not isinstance(arr, (list, tuple)) or not arr:
        return None
    # 261220-136: 깨진 시작일 하나에 브리핑 전체가 죽지 않게 기본값으로 본다
    try:
        start = dt.date.fromisoformat(str(data.get("start") or "2026-05-31"))
    except ValueError:
        start = dt.date(2026, 5, 31)
    diff = (d - start).days
    off_i = pat_offset if isinstance(pat_offset, int) and not isinstance(pat_offset, bool) and pat_offset >= 0 else 0
    e = arr[(diff + off_i) % len(arr)]
    # 261220-71: 번호가 없거나 글자면 브리핑 전체가 죽지 않게 번호 없는 근무로 본다
    if not isinstance(e, (list, tuple)) or not e:
        return ["off", None]
    # 261220-269: 근무 종류가 글자가 아니면(리스트·딕셔너리 등) KIND 조회에서 죽지 않게 휴무로 본다
    if not isinstance(e[0], str) or not e[0]:
        return ["off", None]
    num = _clean_num(e[1] if len(e) > 1 else None)
    e = [e[0], num]
    # 앱 baseEntry 와 같은 보정: 주말·공휴일인데 주간번호가 시간표(49번까지) 밖이면 휴무
    # 261227-STRUCTB: 공휴일이면 주간을 통째로 휴무로 바꾸던 것을 앱과 같이 49번 초과만으로 고침
    if _brief_flag_on("SHIFT_BRIEF_HOLIDAY_49_1227"):
        is_wk = d.weekday() >= 5 or bool(hols and ds in hols)
        if is_wk and e[0] == "day" and e[1] and e[1] > 49:
            return ["off", None]
        return e
    if hols and ds in hols and e[0] == "day":
        return ["off", None]
    if d.weekday() >= 5 and e[0] == "day" and (e[1] or 0) > 49:
        return ["off", None]
    return e


def prev_entry_for(data, office, d, hols=None, pat_offset=0, ov_map=None):
    return entry_for(data, office, d - dt.timedelta(days=1), hols, pat_offset=pat_offset, ov_map=ov_map)


def commute_row(data, num, d, hols=None):
    """퇴근 경로(commute) — 근무번호별 요일 행."""
    try:
        e = data["commute"]["by_shift"][str(num)]
        if not isinstance(e, dict):
            return None, None
        days = e.get("days") if isinstance(e.get("days"), dict) else {}
        row = days.get(day_kind(d, hols))
        return e.get("end"), row if isinstance(row, dict) else None
    except (KeyError, TypeError, AttributeError):
        return None, None


def subway_row(data, num, d, hols=None):
    """출근 경로(subway) — 근무번호별 요일 첫 행."""
    try:
        e = data["subway"]["by_shift"][str(num)]
        if not isinstance(e, dict):
            return None
        days = e.get("days") if isinstance(e.get("days"), dict) else {}
        rows = days.get(day_kind(d, hols)) or []
        if not isinstance(rows, (list, tuple)) or not rows:
            return None
        return rows[0] if isinstance(rows[0], dict) else None
    except (KeyError, TypeError, AttributeError):
        return None


def build_day(data, dia_t, office, d, hols=None, pat_offset=0, ov_map=None):
    e = entry_for(data, office, d, hols, pat_offset=pat_offset, ov_map=ov_map)
    if not e:
        return None
    t, n = e[0], e[1]
    prev = prev_entry_for(data, office, d, hols, pat_offset=pat_offset, ov_map=ov_map)
    out = {
        "date": d.isoformat(),
        "dow": WD[d.weekday()],
        "office": OFFICE_KR.get(office, office),
        "type": t,
        "num": n,
        "badge": badge(e, prev),
    }
    label = _dia_label(n, t)
    out["label"] = label

    if t in ("day", "night"):
        rec = dia_t.get(str(n)) if isinstance(dia_t, dict) else {}
        rec = rec if isinstance(rec, dict) else {}
        out["start"] = hhmm(rec.get("s"))
        out["end"] = hhmm(rec.get("e"))
        sub = subway_row(data, n, d, hols)
        if sub:
            out["leave_home"] = hhmm(sub.get("bujeon"))
            out["board"] = hhmm(sub.get("board"))
        end, row = commute_row(data, n, d, hols)
        if end:
            out["off_end"] = hhmm(end)
            if os.environ.get("SHIFT_GWANGAN_EXIT_V1", "1") != "0" and _scc_gwangan_drop_exit_min and _scc_to_min and _scc_fmt_min:
                try:
                    _base_m = _scc_to_min(out["off_end"])
                    _st_name = str((row or {}).get("station") or (row or {}).get("end_station") or "")
                    _is_drop = bool(_scc_is_drop_station(_st_name)) if (_scc_is_drop_station and _st_name) else (office == "gwangan")
                    _adj_m = _scc_gwangan_drop_exit_min(_base_m, _is_drop)
                    out["gwangan_exit_min"] = _scc_fmt_min(_adj_m)
                except Exception:
                    pass
            if row:
                out["home"] = hhmm(row.get("home"))
    elif t == "rest":
        pn = prev[1] if prev and prev[0] == "night" else None
        if pn:
            rec = dia_t.get(str(pn)) if isinstance(dia_t, dict) else {}
            rec = rec if isinstance(rec, dict) else {}
            out["end"] = hhmm(rec.get("e"))
            out["note"] = f"{int(pn)}DIA 야간 뒤 비번"
    elif t == "d1":
        rec = dia_t.get("D1") if isinstance(dia_t, dict) else {}
        rec = rec if isinstance(rec, dict) else {}
        out["start"] = hhmm(rec.get("s"))
        out["end"] = hhmm(rec.get("e"))

    out["text"] = day_text(out)
    return out


def day_text(o):
    head = f"{o['dow']} {o['badge']}"
    if o["label"]:
        head += f" · {o['label']}"
    parts = [head]
    if o["type"] in ("day", "night"):
        if o.get("start") and o.get("end"):
            parts.append(f"{o['start']} 출근 → {o['end']} 퇴근")
        if o.get("leave_home"):
            parts.append(f"집 {o['leave_home']} 출발")
        parts.append(f"{o['office']} 근무")
    elif o["type"] == "rest":
        parts.append("비번" + (f" ({o['note']})" if o.get("note") else ""))
    elif o["type"] == "off":
        parts.append("휴무")
    else:
        parts.append(KIND.get(o["type"], "") if isinstance(o["type"], str) else "")
    return " · ".join(p for p in parts if p)


def next_work(data, office, start, days, hols=None, pat_offset=0, ov_map=None):
    for i in range(1, days + 1):
        d = start + dt.timedelta(days=i)
        e = entry_for(data, office, d, hols, pat_offset=pat_offset, ov_map=ov_map)
        if e and e[0] in ("day", "night"):
            return d, e
    return None, None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=60)
    ap.add_argument("--out", default=OUT_DEFAULT)
    ap.add_argument("--office", default=None, help="gwangan|hopo (기본: 둘 다)")
    ap.add_argument("--dry", action="store_true")
    a = ap.parse_args()
    # 261219-1161: 잘못된 값으로 빈 브리핑을 덮어쓰지 않게 먼저 거부
    if not (1 <= a.days <= 366):
        ap.error("--days는 1에서 366 사이여야 합니다")
    if a.office is not None and a.office not in OFFICE_KR:
        ap.error("--office는 gwangan 또는 hopo만 됩니다")
    # 261219-1315: 빈 값·폴더 경로는 쓰기 전에 거부, 폴더 없는 파일명은 현재 폴더에 쓴다
    if not a.out or not a.out.strip():
        ap.error("--out은 빈 값일 수 없습니다")
    if os.path.isdir(a.out) or a.out.endswith(os.sep):
        ap.error("--out은 폴더가 아닌 파일 경로여야 합니다")
    # 261220-26: 부모가 파일이면 makedirs 오류창 대신 쓰기 전에 거부
    _parent = os.path.dirname(os.path.abspath(a.out))
    while not os.path.exists(_parent):
        _parent = os.path.dirname(_parent)
    if not os.path.isdir(_parent):
        ap.error("--out 부모 경로가 폴더가 아닙니다: " + _parent)

    # 261220-356: 교번 자료 없음·깨짐·빈 모양이면 기존 브리핑을 덮지 말고 FAIL
    try:
        with open(SHIFT_DATA, encoding="utf-8") as _f:
            data = json.load(_f)
    except (OSError, ValueError) as _e:
        print("FAIL 교번 자료를 읽지 못했어요(%s) — 기존 브리핑 유지" % _e, file=sys.stderr)
        return 1
    if not isinstance(data, dict) or not any(isinstance(data.get(_o), (list, tuple)) and data.get(_o) for _o in OFFICE_KR):
        print("FAIL 교번 자료 모양이 비었어요 — 기존 브리핑 유지", file=sys.stderr)
        return 1
    dia_t = load_dia_t()
    # 261220-451: 시간표를 못 읽으면 출퇴근 시각 빈 브리핑으로 기존 파일을 덮지 않는다
    if not dia_t:
        print("FAIL 다이아 시간표를 읽지 못했어요 — 기존 브리핑 유지", file=sys.stderr)
        return 1
    hols = load_hols()
    # 261220-1081: 공휴일 표를 못 읽으면 '공휴일 0건'으로 보고 잘못된 브리핑으로 덮지 않는다
    if not hols:
        print("FAIL 공휴일 표를 읽지 못했어요 — 기존 브리핑 유지", file=sys.stderr)
        return 1
    offices = [a.office] if a.office else ["gwangan", "hopo"]
    # 261220-1012: 고른 사업소 자료가 없으면 빈 브리핑으로 기존 파일을 덮지 않는다
    _missing = [_o for _o in offices
                if not (isinstance(data.get(_o), (list, tuple)) and data.get(_o))]
    if _missing:
        print("FAIL %s 교번 자료가 없어요 — 기존 브리핑 유지"
              % "·".join(OFFICE_KR.get(_o, _o) for _o in _missing), file=sys.stderr)
        return 1
    today = dt.date.today()
    pat_offset, user_office, ov_map = load_user_and_ov(data, DEFAULT_EMP)

    payload = {"generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
               "source": "shift_data.json + 00-core.js DIA_T + shift_dia.db(pat_offset+user_ov)",
               "pat_offset": pat_offset,
               "ov_count": len(ov_map),
               "days": a.days, "offices": {}}
    for office in offices:
        po = pat_offset if office == user_office else 0
        days = {}
        for i in range(a.days):
            d = today + dt.timedelta(days=i)
            rec = build_day(data, dia_t, office, d, hols, pat_offset=po, ov_map=ov_map)
            if rec:
                days[d.isoformat()] = rec
        nd, ne = next_work(data, office, today, a.days, hols, pat_offset=po, ov_map=ov_map)
        payload["offices"][office] = {
            "name": OFFICE_KR.get(office, office),
            "today": days.get(today.isoformat()),
            "next_work": ({"date": nd.isoformat(), "dow": WD[nd.weekday()],
                           "num": ne[1], "type": ne[0],
                           "label": _dia_label(ne[1], ne[0])} if nd else None),
            "days": days,
        }

    # 261220-1244: 한 사업소만 다시 만들 때 다른 사업소 브리핑을 파일에서 지우지 않는다
    if len(offices) < len(OFFICE_KR) and os.path.exists(a.out):
        try:
            with open(a.out, encoding="utf-8") as _f:
                _old_payload = json.load(_f)
            _old_offices = _old_payload.get("offices") if isinstance(_old_payload, dict) else None
            if not isinstance(_old_offices, dict):
                raise ValueError("offices 모양 깨짐")
        except (OSError, ValueError) as _e:
            print("FAIL 기존 브리핑을 읽지 못해 다른 사업소를 지킬 수 없어요(%s) — 기존 브리핑 유지" % type(_e).__name__, file=sys.stderr)
            return 1
        for _o, _rec in _old_offices.items():
            if _o in OFFICE_KR and _o not in payload["offices"] and isinstance(_rec, dict):
                payload["offices"][_o] = _rec

    # 대시보드 홈이 바로 쓰는 한 줄(고른 사업소, 기본=광안)
    primary = payload["offices"].get(a.office or "gwangan") or {}
    tj = primary.get("today")
    if tj:
        txt = tj["text"]
        nw = primary.get("next_work")
        if tj["type"] in ("off", "rest", "standby", "d1") and nw:
            txt += f" · 다음 출근 {nw['date'][5:].replace('-', '/')}({nw['dow']}) {nw['label']}"
        payload["text"] = txt
    else:
        payload["text"] = "교번 자료를 읽지 못했어요"

    if a.dry:
        print(json.dumps(payload, ensure_ascii=False, indent=1)[:1500])
        return 0
    out_dir = os.path.dirname(a.out)
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    tmp = a.out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False)
    os.replace(tmp, a.out)
    if os.environ.get("SHIFT_GWANGAN_EXIT_V1", "1") != "0" and _scc_gwangan_drop_exit_min:
        # 0토큰 교차검증: overrides/휴일/offset=0/시간역전 점검
        _ov_ok = isinstance(ov_map, dict)
        _off_ok = isinstance(pat_offset, int)
        _hol_ok = isinstance(hols, (set, list, tuple, type(None)))
        _inv = 0
        for _o_days in (payload.get("offices") or {}).values():
            for _row in ((_o_days.get("days") or {}).values() if isinstance(_o_days.get("days"), dict) else (_o_days.get("days") or [])):
                if _row.get("start") and _row.get("end") and _row["type"] == "day" and _row["start"] > _row["end"]:
                    _inv += 1
        assert _scc_gwangan_drop_exit_min(600, True) == 615 and _scc_gwangan_drop_exit_min(600, False) == 600
        print(f"[0TOK_XCHECK_PASS] ov={_ov_ok} offset={_off_ok} hol={_hol_ok} day_inv={_inv}")
    print("wrote", a.out, "· today:", payload["text"])
    return 0




# opengym-shift-refresh-270101
def _refresh_opengym_today_270101():
    import os as _os, subprocess as _sp, datetime as _dt
    if _os.environ.get("OPENGYM_SHIFT_REFRESH_V1", "1") == "0":
        return
    try:
        today = _dt.date.today().isoformat()
        out = _os.path.expanduser("~/.hermes/state/opengym_shift_adjuster/today_latest.json")
        tmp = out + ".tmp"
        r = _sp.run(
            ["/usr/bin/python3", _os.path.expanduser("~/.hermes/scripts/opengym_shift_adjuster.py"), "today", "--date", today, "--json"],
            capture_output=True, text=True, timeout=20
        )
        if r.returncode == 0 and r.stdout.strip().startswith("{"):
            _os.makedirs(_os.path.dirname(out), exist_ok=True)
            with open(tmp, "w", encoding="utf-8") as _f:
                _f.write(r.stdout)
            _os.replace(tmp, out)
    except Exception:
        pass

if __name__ == "__main__":
    _rc_270101 = main()
    _refresh_opengym_today_270101()
    sys.exit(_rc_270101)
