#!/usr/bin/env python3
"""shift_commute60.py — 출근 60분 전 '2줄 맞춤 알림' (0원).

261219-485 항목 6. 교번앱(shift_morning.json) + 날씨(Open-Meteo) + 열차/지하철(DIA_T·shift_dia.json)을
묶어 출근 60분 전에 딱 두 줄로 알린다. 비번·휴무일에는 아무 것도 보내지 않는다.

  python3 shift_commute60.py            # 60분 창 안이면 알림
  python3 shift_commute60.py --dry      # 창 여부만 확인(발송 없음)
  python3 shift_commute60.py --force    # 지금 무조건 미리보기 출력

알림은 로컬 대시보드(n100-notify)로만. 외부 메신저·문자 없음.
"""
import argparse
import json
import os
import subprocess
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

def _shift_core():
    """261221-SHIFT-P3: 단일 계산 정본. SHIFT_SSOT_ENGINE=0 이면 None(기존 로컬 폴백)."""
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


HOME = os.path.expanduser("~")
DASH = HOME + "/.hermes/services/runtime/dashboard"
MORNING = DASH + "/data/shift_morning.json"
STATE = HOME + "/.hermes/data/shift_commute60_state.json"
KST = timezone(timedelta(hours=9))
WINDOW_MIN = 60
PLACE = "부산"
WMO = {0: "맑음", 1: "대체로 맑음", 2: "구름조금", 3: "흐림", 45: "안개", 48: "서리안개",
       51: "약한 이슬비", 53: "이슬비", 55: "강한 이슬비", 56: "약한 어는 이슬비",
       57: "어는 이슬비", 61: "약한 비", 63: "비", 65: "강한 비",
       66: "약한 어는 비", 67: "어는 비", 71: "약한 눈", 73: "눈", 75: "강한 눈",
       77: "싸락눈", 80: "소나기", 81: "소나기", 82: "강한 소나기",
       85: "약한 눈 소나기", 86: "눈 소나기", 95: "뇌우", 96: "뇌우·우박", 99: "뇌우·우박"}  # 261220-260 빠진 코드 보강


def load(p, default):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return default


def office_day(now):
    d = load(MORNING, {})
    if not isinstance(d, dict):
        return None, None
    off = d.get("offices")
    if not isinstance(off, dict):
        off = {}
    for key in ("gwangan", "범전", "beomjeon"):
        o = off.get(key)
        if not isinstance(o, dict) or not o:
            continue
        days = o.get("days")
        day = days.get(now.strftime("%Y-%m-%d")) if isinstance(days, dict) else None
        if isinstance(day, dict) and day:
            return o.get("name") or key, day
    # offices 가 비었으면 today 필드로
    for key, o in off.items():
        if not isinstance(o, dict):
            continue
        today = o.get("today")
        if isinstance(today, dict) and today.get("date") == now.strftime("%Y-%m-%d"):
            return o.get("name") or key, today
    return None, None


def weather_line():
    try:
        q = urllib.parse.quote(PLACE)
        g = json.loads(urllib.request.urlopen(
            "https://geocoding-api.open-meteo.com/v1/search?name=%s&count=1&language=ko&countryCode=KR" % q,
            timeout=8).read().decode())
        r = (g.get("results") or [{}])[0]
        lat, lon = r.get("latitude"), r.get("longitude")
        if lat is None:
            return ""
        w = json.loads(urllib.request.urlopen(
            "https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
            "&current=temperature_2m,precipitation,weather_code"
            "&daily=precipitation_probability_max,temperature_2m_min,temperature_2m_max"
            "&timezone=Asia%%2FSeoul&forecast_days=1" % (lat, lon), timeout=8).read().decode())
        cur = w.get("current") or {}
        dy = w.get("daily") or {}
        code = cur.get("weather_code")
        desc = WMO.get(code, "미확인")
        tmin = (dy.get("temperature_2m_min") or [None])[0]
        tmax = (dy.get("temperature_2m_max") or [None])[0]
        rp = (dy.get("precipitation_probability_max") or [None])[0]
        def _num(v):
            # 261220-354: 날씨 숫자가 글자로 와도 날씨 줄 전체가 사라지지 않게
            try:
                n=float(v)
            except (TypeError,ValueError):
                return None
            return n if n==n and n not in (float("inf"),float("-inf")) else None
        bits = [desc]
        _t=_num(cur.get("temperature_2m")); _lo=_num(tmin); _hi=_num(tmax); _rp=_num(rp)
        if _t is not None:
            bits.append("%.0f°C" % _t)
        if _lo is not None and _hi is not None:
            bits.append("최저%.0f/최고%.0f" % (_lo, _hi))
        if _rp is not None:
            bits.append("강수 %.0f%%" % _rp)
        return " · ".join(bits)
    except Exception:
        return ""


def train_line(day):
    """DIA_T·shift_dia 에서 탑승 열차 한 줄."""
    dia = load(DASH + "/shift_dia.json", {})
    num = day.get("num")
    typ = day.get("type") or ""
    if not num:
        return ""
    dow = day.get("dow") or ""
    kind = "weekday"
    if dow == "토":
        kind = "saturday"
    elif dow in ("일",) or typ == "off":
        kind = "holiday"
    try:
        o = dia.get("gwangan") or dia.get("광안") or {}
        legs = (((o.get(kind) or {}).get(str(num)) or {}).get("legs")) or []
    except Exception:
        legs = []
    if not isinstance(legs, list):
        legs = []
    board = [l for l in legs if isinstance(l, dict) and l.get("board")]
    # 261220-1425: 목록·딕셔너리 값과 99:99 같은 깨진 열차행은 알림에 넣지 않는다
    def _txt(v):
        return str(v).strip() if isinstance(v, (str, int)) and not isinstance(v, bool) else ""
    for l in board:
        _dep = parse_leave_home(l.get("dep")) if isinstance(l.get("dep"), str) else None
        _train, _from, _to = _txt(l.get("train")), _txt(l.get("fromStation")), _txt(l.get("toStation"))
        if _dep and _train and _from and _to:
            return "%s %02d:%02d %s→%s" % (_train, _dep[0], _dep[1], _from, _to)
    return ""


def notify(title, msg):
    try:
        r = subprocess.run(["n100-notify", title, msg], capture_output=True, text=True, timeout=15)
        return r.returncode == 0
    except Exception:
        return False


def parse_leave_home(value):
    # 261220-83: 깨진 출발 시각 하나로 출근 알림 전체가 죽지 않게 못 읽으면 None
    # 261220-1425: 07:05:99처럼 초가 깨진 시각도 정상으로 보지 않는다
    if not isinstance(value, str):
        return None
    parts = value.strip().split(":")
    if len(parts) not in (2, 3) or not all(x.isdigit() and x.isascii() for x in parts):
        return None
    hh, mm = int(parts[0]), int(parts[1])
    ss = int(parts[2]) if len(parts) == 3 else 0
    if not (0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 59):
        return None
    _c = _shift_core()
    if _c is not None:
        try:
            _c.to_min("%02d:%02d" % (hh, mm))
        except Exception:
            return None
    return hh, mm

def night_one_line(now):
    """밤 9시 내일 교번 정본 1줄 알림(shift_morning.json 기반)."""
    tmr = now + timedelta(days=1)
    name, day = office_day(tmr)
    if not day:
        return None, "교번 데이터 없음(shift_morning.json)"
    txt = day.get("text") or ""
    if not txt:
        return None, "내일 교번 문구 없음"
    return day, "내일(%s) %s" % (tmr.strftime("%m/%d"), txt)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--night", action="store_true", help="밤 9시 내일 교번 1줄 알림(shift_morning.json 정본)")
    ap.add_argument("--date", default="", help="시험용 날짜 YYYY-MM-DD (창 판정은 무시)")
    a = ap.parse_args()
    now = datetime.now(KST)
    if a.night:
        day, line = night_one_line(now)
        if not day:
            print(line)
            return 1
        if a.dry or a.force:
            print(line)
            return 0
        ok = notify("내일 교번 알림", line)
        print("발송", "성공" if ok else "실패")
        return 0 if ok else 1
    if a.date:
        try:
            d0 = datetime.strptime(a.date, "%Y-%m-%d").replace(tzinfo=KST)
        except ValueError:
            ap.error("--date 는 YYYY-MM-DD 날짜여야 합니다 (받은 값: %s)" % a.date)
        # 시험: 그날 출발 60분 전 시각으로 now 를 옮긴다
        name0, day0 = office_day(d0)
        parsed0 = parse_leave_home(day0.get("leave_home")) if day0 else None
        if parsed0:
            now = d0.replace(hour=parsed0[0], minute=parsed0[1]) - timedelta(minutes=30)
        else:
            now = d0
    today = now.strftime("%Y-%m-%d")
    st = load(STATE, {})
    if not isinstance(st, dict):  # 261220-229: 깨진 상태 모양에 알림 전체가 죽지 않게
        st = {}

    name, day = office_day(now)
    # 261220-1287: 내일 새벽 출발이 60분 안이면 오늘 밤에도 알린다
    leave_dt = None; lh = None
    for _base in (now, now + timedelta(days=1)):
        _name, _day = (name, day) if _base is now else office_day(_base)
        if not _day or not _day.get("leave_home"):
            continue
        _parsed = parse_leave_home(_day["leave_home"])
        if not _parsed:
            continue
        _leave = _base.replace(hour=_parsed[0], minute=_parsed[1], second=0, microsecond=0)
        if 0 <= (_leave - now).total_seconds() / 60.0 <= WINDOW_MIN or (_base is now and a.force):
            name, day, lh, leave_dt = _name, _day, _day["leave_home"], _leave
            break
    if leave_dt is None:
        if not day:
            # 261220-1004: 데이터 없음은 알림 건너뜀을 성공으로 숨기지 않는다
            print("교번 데이터 없음(shift_morning.json) — 알림 실패")
            return 1
        if (day.get("type") or "") in ("off", "휴", "rest") and not day.get("leave_home"):
            print("%s %s — 휴무/비번, 알림 없음" % (name, today))
            return 0
        if not day.get("leave_home"):
            print("%s %s — 출발 시각이 없어 알림 실패" % (name, today))
            return 1
        lh = day["leave_home"]
        parsed = parse_leave_home(lh)
        if not parsed:
            print("%s %s — 출발 시각을 읽을 수 없어 알림 실패(%s)" % (name, today, lh))
            return 1
        leave_dt = now.replace(hour=parsed[0], minute=parsed[1], second=0, microsecond=0)
    today = leave_dt.strftime("%Y-%m-%d")  # 중복 방지 기준은 출발일
    mins = (leave_dt - now).total_seconds() / 60.0

    line1 = "출근 %s %s · %s 출발(집) · %s 탑승" % (day.get("start", "?"), day.get("label", ""),
                                              lh, day.get("board", "?"))
    wl = weather_line()
    tl = train_line(day)
    line2 = " ".join(x for x in [wl and ("날씨 " + wl), tl] if x) or "날씨·열차 정보 미확인"
    msg = line1 + "\n" + line2

    in_window = 0 <= mins <= WINDOW_MIN
    if a.force:
        print(msg)
        return 0
    if not in_window:
        print("출발 %s까지 %.0f분 — 60분 창 아님" % (lh, mins))
        return 0
    if st.get("last_sent_date") == today and not a.dry:
        print("오늘 이미 보냄(%s)" % today)
        return 0
    if a.dry:
        print("[dry] 발송 예정\n" + msg)
        return 0
    ok = notify("출근 60분 전", msg)
    if ok:
        # 261220-354: 상태 폴더 없음·쓰기 실패에 발송 뒤 죽어 중복 발송되지 않게
        try:
            os.makedirs(os.path.dirname(STATE), exist_ok=True)
            with open(STATE, "w", encoding="utf-8") as _f:
                json.dump({"last_sent_date": today, "sent_at": now.isoformat(timespec="seconds")},
                          _f, ensure_ascii=False)
        except OSError as _e:
            print("상태 저장 실패(알림은 보냄):", _e)
    print("발송", "성공" if ok else "실패")
    # 261220-908: 발송 실패를 성공 종료로 숨기지 않는다
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
