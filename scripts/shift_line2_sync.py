#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""부산교통공사 공공데이터 오픈API → 2호선 열차시각표 로컬 캐시 (261217-9927).

serviceKey 는 환경변수 BUSAN_SUBWAY_KEY 또는 ~/.hermes/config/busan_subway.key 에서 읽는다.
키가 없으면 아무 것도 하지 않고 종료한다(앱은 shift_dia.json 으로 계속 동작).

  python3 shift_line2_sync.py            # 하루 1회 캐시 갱신(이미 오늘 것이면 건너뜀)
  python3 shift_line2_sync.py --force
"""
import datetime
import json
import math
import os
import pathlib
import sys
import urllib.parse
import urllib.request

DASH = pathlib.Path("/home/fred9303/.hermes/services/runtime/dashboard")
OUT = DASH / "shift_line2.json"
KEY_ENV = "BUSAN_SUBWAY_KEY"
KEY_FILE = pathlib.Path("/home/fred9303/.hermes/config/busan_subway.key")
BASE = "https://apis.data.go.kr/6260000/BusanSubwayInfoService"

# 앱이 쓰는 역 이름과 API 역 이름 차이 보정
ALIAS = {"양산": "양산", "경성대·부경대": "경성대부경대", "국제금융센터·부산은행": "국제금융센터부산은행",
         "부산대양산캠퍼스": "부산대양산캠퍼스"}


def service_key():
    v = os.environ.get(KEY_ENV, "").strip()
    if v:
        return v
    try:
        return KEY_FILE.read_text(encoding="utf-8").strip()
    except Exception:
        return ""


def get(path, params, key):
    q = dict(params)
    q["serviceKey"] = key
    q.setdefault("_type", "json")
    url = "%s/%s?%s" % (BASE, path, urllib.parse.urlencode(q, safe=""))
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=20) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _txt(v):
    # 261220-1385: 목록·딕셔너리·무한값을 글자로 둔갑시키지 않는다
    if isinstance(v,bool) or not isinstance(v,(str,int,float)):
        return ""
    if isinstance(v,float) and not math.isfinite(v):
        return ""
    return str(v).strip()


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


def _valid_time(v):
    # 261220-1444: 99:99·글자 시각은 정상 열차행으로 보지 않는다(콜론·숫자만 모두)
    s = _txt(v)
    if not s or not s.isascii():
        return False
    if ":" in s:
        parts = s.split(":")
        if len(parts) not in (2, 3) or not all(x.isdigit() for x in parts):
            return False
        _c = _shift_core()
        if _c is not None:
            # 261221-SHIFT-P3: 단일 정본(core.to_min)으로 시각 검증
            try:
                _c.to_min(s[:5])
            except Exception:
                return False
            if len(parts) == 3 and not (0 <= int(parts[2]) <= 59):
                return False
            return True
        hh, mm = int(parts[0]), int(parts[1])
        ss = int(parts[2]) if len(parts) == 3 else 0
    elif s.isdigit() and len(s) in (4, 6):
        hh, mm = int(s[:2]), int(s[2:4])
        ss = int(s[4:6]) if len(s) == 6 else 0
    else:
        return False
    return 0 <= hh <= 23 and 0 <= mm <= 59 and 0 <= ss <= 59


def _valid_train(row):
    if not (isinstance(row,dict) and all(_txt(row.get(k)) for k in ("train","from","to"))):
        return False
    if not _valid_time(row.get("dep")):
        return False
    arr = row.get("arr")
    return not _txt(arr) or _valid_time(arr)


def items(js):
    # 261220-141: 응답 모양이 깨져도 전체 동기화가 죽지 않게 딕셔너리 항목만 남긴다
    if not isinstance(js, dict):
        return []
    resp = js.get("response")
    body = resp.get("body") if isinstance(resp, dict) else None
    if not isinstance(body, dict):
        return []
    it = body.get("items")
    if isinstance(it, dict):
        it = it.get("item")
    if isinstance(it, dict):
        it = [it]
    if not isinstance(it, list):
        return []
    return [x for x in it if isinstance(x, dict)]


def main():
    # 261219-1289: 도움말은 단독일 때만. 모르는 인자와 섞이면 오타를 가리지 않게 rc2로 거부
    args = sys.argv[1:]
    if args in (["-h"], ["--help"]):
        print("사용법: python3 shift_line2_sync.py [--force]  # 2호선 열차시각표 캐시 갱신")
        return 0
    if args not in ([], ["--force"]):
        print(json.dumps({"ok": False, "why": "모르는 인자: %s (쓸 수 있는 인자는 --force 뿐)" % " ".join(args)}, ensure_ascii=False))
        return 2
    key = service_key()
    if not key:
        print(json.dumps({"ok": False, "why": "no serviceKey (BUSAN_SUBWAY_KEY)"}, ensure_ascii=False))
        # 261220-1037: 키가 없어 동기화를 못 했으면 성공 종료로 숨기지 않는다(키 발급은 결정 건)
        return 1
    force = "--force" in sys.argv
    if OUT.is_file() and not force:
        try:
            old = json.loads(OUT.read_text(encoding="utf-8"))
            _trains = old.get("trains") if isinstance(old, dict) else None
            # 261220-1037: 오늘 캐시라도 열차 0건이면 성공으로 숨기지 않고 다시 조회한다
            if isinstance(old, dict) and old.get("synced_on") == datetime.date.today().isoformat() and isinstance(_trains, list) and _trains and all(_valid_train(x) for x in _trains):
                print(json.dumps({"ok": True, "cached": True, "trains": len(_trains)}, ensure_ascii=False))
                return 0
        except Exception:
            pass
    trains, err = [], ""
    try:
        js = get("getTrainTime", {"pageNo": 1, "numOfRows": 1000, "line": "2"}, key)
        for it in items(js):
            no = _txt(it.get("trainno")) or _txt(it.get("trainNo"))
            dep = _txt(it.get("depttime")) or _txt(it.get("depTime"))
            arr = _txt(it.get("arrtime")) or _txt(it.get("arrTime"))
            fr = _txt(it.get("startstation")) or _txt(it.get("startStation"))
            to = _txt(it.get("endstation")) or _txt(it.get("endStation"))
            if not (no and fr and to and _valid_time(dep) and (not arr or _valid_time(arr))):
                continue
            trains.append({"train": no, "from": ALIAS.get(fr, fr), "to": ALIAS.get(to, to),
                           "dep": dep, "arr": arr or dep, "board": False})
    except Exception as e:
        err = str(e)[:200]
    doc = {"ok": bool(trains), "synced_on": datetime.date.today().isoformat(),
           "synced_at": datetime.datetime.now().isoformat(timespec="seconds"),
           "source": "부산교통공사 부산도시철도 열차시각표 조회 서비스_GW",
           "error": err, "trains": trains}
    # 261220-1234: 일부만 받은 응답으로 기존 좋은 캐시를 작은 캐시로 덮지 않는다
    try:
        _old_doc = json.loads(OUT.read_text(encoding="utf-8")) if OUT.is_file() else {}
        _old_n = sum(1 for x in _old_doc.get("trains") if _valid_train(x)) if isinstance(_old_doc, dict) and isinstance(_old_doc.get("trains"), list) else 0
    except Exception:
        _old_n = 0
    if trains and _old_n and len(trains) * 2 < _old_n:
        print(json.dumps({"ok": False, "trains": len(trains), "old_trains": _old_n,
                          "error": "새 열차가 기존의 절반 미만이라 기존 캐시를 지켰어요"}, ensure_ascii=False))
        return 1
    if trains:
        # 261220-411: 쓰다 끊겨도 캐시가 깨지지 않게 임시파일에서 교체한다
        tmp = OUT.with_suffix(OUT.suffix + ".tmp")
        tmp.write_text(json.dumps(doc, ensure_ascii=False), encoding="utf-8")
        tmp.replace(OUT)
    print(json.dumps({"ok": bool(trains), "trains": len(trains), "error": err}, ensure_ascii=False))
    # 261220-411: 전부 실패면 기존 캐시를 지키되 실패로 알려 타이머가 알게 한다
    return 0 if trains else 1


if __name__ == "__main__":
    sys.exit(main())
