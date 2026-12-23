from __future__ import annotations

"""스마트홈 — 삼성 스마트싱스 기기 목록·상태 (읽기 전용, 261217-OS07).

- 토큰은 비밀 파일에서만 읽는다(값을 로그·화면·오류메시지에 남기지 않는다).
  찾는 자리: ~/.hermes/registry/secrets/smartthings_token.secret
             ~/.hermes/registry/secrets/smartthings_pat.secret
- 읽기만 한다. 기기 제어(전원·도어락·잠금)는 절대 하지 않는다.
- 결과는 ~/.hermes/state/smart_home.json 에 10분 캐시.
"""
import json
import time
import urllib.request
from pathlib import Path

from . import _base as B

META = {"id": "smart_home", "title": "스마트홈 (스마트싱스)", "icon": "🏠", "order": 45,
        "desc": "삼성 스마트싱스·지그비 기기 상태와 이상 감지"}

SECRET_PATHS = [
    Path("/home/fred9303/.hermes/registry/secrets/smartthings_token.secret"),
    Path("/home/fred9303/.hermes/registry/secrets/smartthings_pat.secret"),
]
STATE_FILE = Path("/home/fred9303/.hermes/state/smart_home.json")
API = "https://api.smartthings.com/v1"
CACHE_SEC = 600


def _read_token():
    for p in SECRET_PATHS:
        try:
            if p.exists():
                t = p.read_text(encoding="utf-8").strip()
                if t:
                    return t, str(p)
        except Exception:
            continue
    return "", ""


def _api_get(path, token, timeout=15):
    req = urllib.request.Request(API + path, headers={"Authorization": "Bearer " + token,
                                                       "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8", "replace"))


def _load_state():
    try:
        if STATE_FILE.exists():
            return json.loads(STATE_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def _save_state(d):
    try:
        STATE_FILE.parent.mkdir(parents=True, exist_ok=True)
        STATE_FILE.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _fetch(token, state):
    """기기 목록·상태. 10분 캐시. 반환: (devices, error)",
    error 는 사람에게 보여도 되는 짧은 말만(토큰 값 없음)."""
    now = time.time()
    if state.get("ts") and (now - float(state.get("ts") or 0)) < CACHE_SEC and state.get("devices"):
        return state["devices"], state.get("error", "")
    try:
        d = _api_get("/devices?max=200", token)
    except Exception as e:
        code = getattr(e, "code", None)
        msg = "토큰/연결 확인 필요" if code in (401, 403) else "스마트싱스에 닿지 못했어요"
        return state.get("devices") or [], msg
    out = []
    for it in (d.get("items") or []):
        st = it.get("status") or ""
        out.append({"id": it.get("deviceId", ""), "name": it.get("label") or it.get("name") or "이름 없음",
                    "type": it.get("deviceTypeName") or "", "components": it.get("components") or [],
                    "online": str(it.get("onlineStatus") or "").upper() == "ONLINE",
                    "status": st, "room": it.get("roomId") or ""})
    state["devices"] = out
    state["ts"] = now
    state["error"] = ""
    state["count"] = len(out)
    _save_state(state)
    return out, ""


def _status_value(token, did, caps=None):
    """기기 하나의 주요 상태(온도·습도·전력·스위치·배터리). 실패하면 {}."""
    try:
        d = _api_get("/devices/%s/status" % did, token, timeout=10)
    except Exception:
        return {}
    out = {}
    for comp in (d.get("components") or {}).values():
        for k in ("switch", "switchLevel", "motion", "contact", "lock", "presence"):
            if k in comp:
                try:
                    out[k] = comp[k].get("value")
                except Exception:
                    pass
        for k, nm in (("temperatureMeasurement", "temperature"), ("relativeHumidityMeasurement", "humidity"),
                      ("powerMeter", "power"), ("battery", "battery"),
                      ("illuminanceMeasurement", "illuminance")):
            if k in comp and isinstance(comp[k], dict):
                try:
                    out[nm] = comp[k].get("value")
                except Exception:
                    pass
    return out


def collect():
    token, where = _read_token()
    state = _load_state()
    if not token:
        return B.result(
            "unknown", "스마트싱스 토큰이 아직 없어요 — 기기 목록을 불러오려면 토큰 한 개가 필요해요",
            facts=[B.fact("연결 상태", "토큰 없음", "unknown", "비밀 파일에서만 읽어요"),
                   B.fact("찾는 자리", "registry/secrets/smartthings_token.secret", "unknown", "")],
            items=[B.item("삼성 계정에서 Personal Access Token 을 만들어 위 비밀 파일에 넣으면 "
                          "기기 수·온라인 상태·이상 감지가 여기에 뜹니다.", "warn", "읽기 전용")],
            links=[B.link("삼성 스마트싱스 토큰 만들기", "https://account.smartthings.com/tokens", "공식")],
            note="토큰 값은 읽기만 하고 화면·로그에 남기지 않습니다. 제어(전원·잠금)는 하지 않습니다.",
            source="%s" % (where or "비밀 파일 없음"), data_at=B.iso() if hasattr(B, "iso") else "")

    devices, err = _fetch(token, state)
    if not devices and err:
        return B.result("error", "스마트싱스에서 기기 목록을 가져오지 못했어요 (%s)" % err,
                        facts=[B.fact("토큰 파일", where, "ok", ""), B.fact("기기 수", "0", "error", "")],
                        items=[B.item("토큰이 만료됐거나 인터넷이 막혔을 수 있어요. 토큰 파일을 새 값으로 바꿔 보세요.",
                                      "warn", "")],
                        note="토큰 값은 표시하지 않습니다.", source=where, data_at=B.iso() if hasattr(B, "iso") else "")

    online = sum(1 for x in devices if x.get("online"))
    offline = [x for x in devices if not x.get("online")]
    comps = {}
    for x in devices:
        t = (x.get("type") or "기타").strip() or "기타"
        comps[t] = comps.get(t, 0) + 1
    facts = [B.fact("기기 수", str(len(devices)), "ok" if devices else "warn", ""),
             B.fact("온라인", "%d/%d" % (online, len(devices)), "ok" if online == len(devices) else "warn", ""),
             B.fact("오프라인", str(len(offline)), "warn" if offline else "ok", "")]
    top = sorted(comps.items(), key=lambda kv: -kv[1])[:4]
    if top:
        facts.append(B.fact("기기 종류", ", ".join("%s %d" % (k, v) for k, v in top), "", ""))

    items = []
    for x in offline[:5]:
        items.append(B.item("오프라인 · %s" % x["name"], "warn", x.get("type", "")))
    # 이상 감지 표본: 배터리 낮음(≤20)·온도 범위 밖(≤5℃ or ≥35℃)·전력 큰 값(≥3000W)
    samples = 0
    for x in devices[:40]:
        if not x.get("online"):
            continue
        s = _status_value(token, x["id"], None)
        samples += 1
        try:
            if "battery" in s and s["battery"] is not None and float(s["battery"]) <= 20:
                items.append(B.item("배터리 낮음 · %s (%s%%)" % (x["name"], s["battery"]), "warn", "교체 검토"))
            if "temperature" in s and s["temperature"] is not None:
                t = float(s["temperature"])
                if t <= 5 or t >= 35:
                    items.append(B.item("온도 이상 · %s (%s℃)" % (x["name"], t), "warn", "실내 환경"))
            if "power" in s and s["power"] is not None and float(s["power"]) >= 3000:
                items.append(B.item("전력 큼 · %s (%sW)" % (x["name"], s["power"]), "warn", "사용량 확인"))
        except Exception:
            pass
    if items:
        items = items[:8]

    headline = "기기 %d개 · 온라인 %d · 이상 %d건" % (len(devices), online, len(items))
    return B.result("ok" if (devices and not items) else ("warn" if devices else "unknown"), headline,
                    facts=facts, items=items,
                    note="스마트싱스 읽기 전용. 제어·자동화는 승인 없이 하지 않습니다. 상태 표본 %d개 조회." % samples,
                    source=where, data_at=B.iso() if hasattr(B, "iso") else "")
