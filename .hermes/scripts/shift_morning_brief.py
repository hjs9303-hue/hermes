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

DASH = os.path.expanduser("~/.hermes/services/runtime/dashboard")
SHIFT_DATA = os.path.join(DASH, "shift_data.json")
CORE_JS = os.path.join(DASH, "shift_src", "modules", "00-core.js")
OUT_DEFAULT = os.path.join(DASH, "data", "shift_morning.json")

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


def hhmm(t):
    # 261220-1399: 99:99 같은 깨진 시각을 출퇴근 시각으로 표시하지 않는다
    s = str(t or "").strip()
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


def entry_for(data, office, d, hols=None):
    if not isinstance(data, dict):
        return None
    arr = data.get(office) or []
    if not isinstance(arr, (list, tuple)) or not arr:
        return None
    # 261220-136: 깨진 시작일 하나에 브리핑 전체가 죽지 않게 기본값으로 본다
    try:
        start = dt.date.fromisoformat(str(data.get("start") or "2026-05-31"))
    except ValueError:
        start = dt.date(2026, 5, 31)
    diff = (d - start).days
    e = arr[diff % len(arr)]
    # 261220-71: 번호가 없거나 글자면 브리핑 전체가 죽지 않게 번호 없는 근무로 본다
    if not isinstance(e, (list, tuple)) or not e:
        return ["off", None]
    # 261220-269: 근무 종류가 글자가 아니면(리스트·딕셔너리 등) KIND 조회에서 죽지 않게 휴무로 본다
    if not isinstance(e[0], str) or not e[0]:
        return ["off", None]
    num = _clean_num(e[1] if len(e) > 1 else None)
    e = [e[0], num]
    # 앱 baseEntry 와 같은 보정: 공휴일 주간, 주말 시간표(49번까지) 밖 주간번호면 휴무
    if hols and d.isoformat() in hols and e[0] == "day":
        return ["off", None]
    if d.weekday() >= 5 and e[0] == "day" and (e[1] or 0) > 49:
        return ["off", None]
    return e


def prev_entry_for(data, office, d, hols=None):
    return entry_for(data, office, d - dt.timedelta(days=1), hols)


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


def build_day(data, dia_t, office, d, hols=None):
    e = entry_for(data, office, d, hols)
    if not e:
        return None
    t, n = e[0], e[1]
    prev = prev_entry_for(data, office, d, hols)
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


def next_work(data, office, start, days, hols=None):
    for i in range(1, days + 1):
        d = start + dt.timedelta(days=i)
        e = entry_for(data, office, d, hols)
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

    payload = {"generated_at": dt.datetime.now().astimezone().isoformat(timespec="seconds"),
               "source": "shift_data.json + 00-core.js DIA_T",
               "days": a.days, "offices": {}}
    for office in offices:
        days = {}
        for i in range(a.days):
            d = today + dt.timedelta(days=i)
            rec = build_day(data, dia_t, office, d, hols)
            if rec:
                days[d.isoformat()] = rec
        nd, ne = next_work(data, office, today, a.days, hols)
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
    print("wrote", a.out, "· today:", payload["text"])
    return 0


if __name__ == "__main__":
    sys.exit(main())
