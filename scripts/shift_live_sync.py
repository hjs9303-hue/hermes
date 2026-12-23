#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""shift_live_sync.py — 교번앱 '실시간 정보' 1/3: 부산 기상 위험(강풍·안개·강수).

기상청 특보 API 는 인증키가 필요해(apihub 401) 키 없이도 받을 수 있는
Open-Meteo(모델 기반 실황·예보)로 지상구간 위험을 자체 판정한다.
  - 호포·증산·양산 지상구간(도심 밖 고가·지상)은 강풍·안개에 민감
  - 좌표: PLACE_DEFAULTS 의 wxPlaces 와 같은 값
출력: dashboard/data/shift_live.json
  {"ok":true,"synced_at":...,"source":"open-meteo","alerts":[{...}],"places":{...}}
alerts 는 '기상청 특보'가 아니라 Open-Meteo 값으로 계산한 자체 위험 플래그다.
"""
import datetime as dt
import json
import os
import urllib.request

DASH = os.path.expanduser("~/.hermes/services/runtime/dashboard")
OUT = os.path.join(DASH, "data", "shift_live.json")

# (키, 이름, 위도, 경도)
PLACES = [
    ("gwangan", "광안", 35.153, 129.118),
    ("hopo", "호포", 35.310, 129.010),
    ("jeungsan", "증산", 35.283, 128.972),
    ("yangsan", "양산중앙", 35.338, 129.037),
]

# 자체 판정 임계값 (기상청 특보 기준을 참고한 보수적 값, 특보 그 자체는 아님)
GUST_KMH = 54.0      # 순간풍속 15 m/s 이상 -> 강풍 주의
GUST_HI = 72.0       # 20 m/s 이상 -> 강풍 경계
VIS_M = 1000.0       # 시정 1km 미만 -> 안개 주의
VIS_HI = 200.0       # 200m 미만 -> 짙은 안개
RAIN_MM = 10.0       # 시간당 10mm 이상 -> 호우 주의
SNOW_CM = 1.0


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


def fetch(lat, lon):
    u = ("https://api.open-meteo.com/v1/forecast?latitude=%s&longitude=%s"
         "&hourly=temperature_2m,precipitation,weather_code,visibility,"
         "wind_speed_10m,wind_gusts_10m&timezone=Asia%%2FSeoul&forecast_days=2"
         % (lat, lon))
    req = urllib.request.Request(u, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8"))


def verdict(now_idx, h):
    if not isinstance(h, dict):
        h = {}
    if isinstance(now_idx, bool) or not isinstance(now_idx, int):
        now_idx = 0

    def at(k):
        a = h.get(k)
        if not isinstance(a, (list, tuple)):
            return None
        v = a[now_idx] if 0 <= now_idx < len(a) else None
        if isinstance(v, bool):
            return None
        try:
            f = float(v)
        except (TypeError, ValueError, OverflowError):
            return None
        # 261220-304: 무한·NaN은 없는 값으로 본다(날씨 코드 변환 죽음·inf 거짓 경보 방지)
        return f if f == f and f not in (float("inf"), float("-inf")) else None

    gust = at("wind_gusts_10m")
    vis = at("visibility")
    rain = at("precipitation")
    _code = at("weather_code")
    temp = at("temperature_2m")
    # 261220-1396: 음수·범위 밖 값과 소수 날씨코드는 없는 값으로 본다(거짓 경보 방지)
    if gust is not None and gust < 0:
        gust = None
    if vis is not None and vis < 0:
        vis = None
    if rain is not None and rain < 0:
        rain = None
    if temp is not None and not (-60 <= temp <= 60):
        temp = None
    code = int(_code) if _code is not None and float(_code).is_integer() and 0 <= _code <= 99 else 0
    out = []
    if gust is not None and gust >= GUST_KMH:
        out.append({"kind": "wind", "level": "경계" if gust >= GUST_HI else "주의",
                    "text": "순간풍속 %.0f km/h" % gust})
    if vis is not None and vis < VIS_M:
        out.append({"kind": "fog", "level": "경계" if vis < VIS_HI else "주의",
                    "text": "시정 %.0f m" % vis})
    if rain is not None and rain >= RAIN_MM:
        out.append({"kind": "rain", "level": "주의", "text": "시간당 %.1f mm" % rain})
    if code in (71, 73, 75, 77, 85, 86):
        out.append({"kind": "snow", "level": "주의", "text": "눈(코드 %d)" % code})
    return {"gust": gust, "vis": vis, "rain": rain, "code": code, "temp": temp,
            "alerts": out}


def main():
    _c = _shift_core()
    now = dt.datetime.now(_c.KST) if _c is not None else dt.datetime.now()
    now_key = now.strftime("%Y-%m-%dT%H:00")
    places, alerts = {}, []
    ok_count = 0
    failed = []
    for key, name, lat, lon in PLACES:
        try:
            j = fetch(lat, lon)
            # 261220-919: 모양이 깨진 응답을 정상 조회로 세지 않는다
            if not isinstance(j, dict) or not isinstance(j.get("hourly"), dict):
                raise ValueError("날씨 응답 모양이 올바르지 않습니다")
            h = j["hourly"]
            times = h.get("time")
            if not isinstance(times, list) or not times:
                raise ValueError("날씨 시간 목록이 비어 있습니다")
            # 현재 시각이 목록에 없으면 자정 자료로 지금을 판정하지 않고 지역 실패로 센다
            if now_key not in times:
                raise ValueError("날씨 시간 목록에 현재 시각이 없습니다")
            idx = times.index(now_key)
            v = verdict(idx, h)
            v["name"] = name
            ok_count += 1
            places[key] = v
            for a in v["alerts"]:
                alerts.append({"place": name, "place_key": key, **a})
        except Exception as e:
            failed.append(key)
            places[key] = {"name": name, "error": str(e), "alerts": []}
    # 261220-373: 네 지역 조회가 전부 실패하면 빈 경보로 기존 자료를 덮지 않는다
    if not ok_count:
        print(json.dumps({"ok": False, "why": "날씨 조회 전부 실패해 기존 자료를 지켰어요", "out": OUT}, ensure_ascii=False))
        return 1
    # 261220-919: 일부 지역 실패면 그 지역 기존 경보를 지우지 않는다
    if failed:
        try:
            with open(OUT, encoding="utf-8") as _f:
                _prev = json.load(_f)
        except Exception:
            _prev = {}
        if isinstance(_prev, dict):
            _prev_places = _prev.get("places") if isinstance(_prev.get("places"), dict) else {}
            _prev_alerts = _prev.get("alerts") if isinstance(_prev.get("alerts"), list) else []
            for _key in failed:
                _old_place = _prev_places.get(_key)
                if isinstance(_old_place, dict):
                    places[_key] = {**_old_place, "stale_error": places[_key].get("error", "")}
                    alerts.extend(a for a in _prev_alerts if isinstance(a, dict) and a.get("place_key") == _key)
    doc = {
        "ok": not failed,
        "failed_places": failed,
        "synced_at": now.isoformat(timespec="seconds"),
        "source": "open-meteo",
        "note": "기상청 특보 API가 아니라 Open-Meteo 수치로 자체 판정한 위험 플래그입니다.",
        "thresholds": {"gust_kmh": GUST_KMH, "vis_m": VIS_M, "rain_mm": RAIN_MM},
        "alerts": alerts,
        "places": places,
    }
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    tmp = OUT + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(doc, f, ensure_ascii=False)
    os.replace(tmp, OUT)
    print(json.dumps({"ok": not failed, "alerts": len(alerts), "failed_places": failed, "out": OUT}, ensure_ascii=False))
    # 261220-919: 일부 실패를 성공 종료로 숨기지 않는다
    return 0 if not failed else 1


USAGE = """쓰는 법 (recognised-args-only, 261219-1169)
  python3 shift_live_sync.py          기상 위험 동기화해 shift_live.json 갱신
그 밖의 인자(--help 포함)는 네트워크·쓰기 없이 이 도움말만 출력한다."""

if __name__ == "__main__":
    import sys
    args = sys.argv[1:]
    if args in (["-h"], ["--help"]):
        print(USAGE); raise SystemExit(0)
    if args:
        print(USAGE); print("잘못된 인자:", " ".join(args), file=sys.stderr); raise SystemExit(2)
    raise SystemExit(main())
