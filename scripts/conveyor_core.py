#!/usr/bin/env python3
"""무중단 컨베이어 핵심(conveyor_core.py) — 6공정 자동 전이 · 앱별 WIP=2 · 안돈 1초 롤백.

설계 정본: ~/.hermes/data/gemini_replies/
  REPLY_ASK_2026-12-22_N100_기가팩토리_전면표준화_무중단컨베이어_심층자문.md §3-(1)
티켓: CORE-002 (project 협업관제_큐구조)

역할
- 6공정(intake→prep→dispatch→edit→gate→done)을 사람 개입 없이 판정(next_stage).
- 앱별 동시 작업 상한 WIP=2, 전체 상한은 부하에 따라 8/3(allowed_total_slots).
- 불량(빌드/스모크 깨짐) 감지 시 그 앱 라인만 정지(conv:andon:<app> TTL 1800초),
  마지막 정상 스냅샷 1초 롤백(snap_restore_fn), 원인 티켓 격리(conv:quarantine).

안전장치
- `CONVEYOR_V1=0` 이면 전이·슬롯 판정 비활성(conveyor_enabled() False).
- `ANDON_V1=0` 이면 안돈 정지 비활성(trigger_andon 이 ok=False).
- Redis 가 없으면(rd=None) 메모리 dict 로 동작(시험·단독 실행용).
- 이 모듈은 큐 파일을 직접 옮기지 않는다. 판정·상태만 돌려준다.

쓰는 법
  python3 conveyor_core.py --selftest     # 합성 3건 검증 (rc 0)
  python3 conveyor_core.py --check        # 현재 flag·상한 JSON
"""
import json
import os
import time

WIP_APP_CAP = 2
TOTAL_CAP_NORMAL = 8
TOTAL_CAP_HIGH_LOAD = 3
HIGH_LOAD_CUT = 7.5
ANDON_TTL_SEC = 1800
EVENTS_PATH = os.path.expanduser("~/.hermes/state/factory_events.jsonl")

STAGES = ("intake", "prep", "dispatch", "edit", "gate", "done")


def conveyor_enabled() -> bool:
    return os.getenv("CONVEYOR_V1", "1") == "1"


def andon_enabled() -> bool:
    return os.getenv("ANDON_V1", "1") == "1"


def allowed_total_slots(load1: float) -> int:
    """부하가 높으면 전체 슬롯을 3으로 낮춘다."""
    try:
        load1 = float(load1)
    except (TypeError, ValueError):
        return TOTAL_CAP_HIGH_LOAD
    return TOTAL_CAP_HIGH_LOAD if load1 >= HIGH_LOAD_CUT else TOTAL_CAP_NORMAL


def next_stage(ticket: dict) -> str:
    """사람 개입 없는 0.1초 공정 전이 판정. CONVEYOR_V1=0 이면 현재 단계 유지."""
    cur = (ticket or {}).get("stage", "intake")
    if cur not in STAGES:
        return "hold_bad_intake"
    if not conveyor_enabled():
        return cur
    if cur == "intake":
        return "prep" if ticket.get("has_4fields") else "hold_bad_intake"
    if cur == "prep":
        return "dispatch"
    if cur == "dispatch":
        return "edit"
    if cur == "edit":
        return "gate" if ticket.get("edit_ok") else "andon_isolate"
    if cur == "gate":
        return "done" if ticket.get("gate_ok") else "andon_isolate"
    return "done"


class _MemStore:
    """Redis 없는 환경(단독 실행·시험)용 최소 대체."""

    def __init__(self):
        self.kv = {}
        self.quarantine = []
        self.events = []

    def setex(self, k, ttl, v):
        self.kv[k] = (v, time.time() + ttl)

    def get(self, k):
        v = self.kv.get(k)
        if not v:
            return None
        return v[0] if v[1] > time.time() else None

    def delete(self, k):
        self.kv.pop(k, None)

    def publish(self, ch, msg):
        self.events.append((ch, msg))

    def lpush(self, k, v):
        self.quarantine.insert(0, v)

    def ltrim(self, k, a, b):
        self.quarantine = self.quarantine[a:b + 1]


def _kv(rd, op, key, *args):
    if rd is None or isinstance(rd, _MemStore):
        st = rd if rd is not None else _DEFAULT_STORE
        return getattr(st, op)(key, *args)
    return getattr(rd, op)(key, *args)


_DEFAULT_STORE = _MemStore()


def wip_used(rd, app: str) -> int:
    v = rd.get(f"conv:wip:{app}") if rd is not None else None
    try:
        return int(v or 0)
    except (TypeError, ValueError):
        return 0


def app_has_slot(rd, app: str) -> bool:
    return wip_used(rd, app) < WIP_APP_CAP


def is_andon(rd, app: str):
    if rd is None:
        return None
    return rd.get(f"conv:andon:{app}")


def _log_event(ev: dict):
    """factory_events.jsonl 에 한 줄 추가(실패해도 동작에 영향 없음)."""
    try:
        os.makedirs(os.path.dirname(EVENTS_PATH), exist_ok=True)
        with open(EVENTS_PATH, "a", encoding="utf-8") as f:
            f.write(json.dumps(ev, ensure_ascii=False) + "\n")
    except Exception:
        pass


def trigger_andon(r, app: str, ticket_id: str, reason_code: str, snap_restore_fn=None) -> dict:
    """불량 감지 즉시 그 앱 라인 정지 + 마지막 정상 스냅샷 1초 롤백 + 원인 티켓 격리."""
    if not andon_enabled():
        return {"ok": False, "reason": "ANDON_V1=0"}
    store = r if r is not None else _DEFAULT_STORE
    store.setex(f"conv:andon:{app}", ANDON_TTL_SEC, f"{ticket_id}:{reason_code}")
    restored = False
    try:
        if callable(snap_restore_fn):
            restored = bool(snap_restore_fn(app))
    except Exception:
        restored = False
    ev = {
        "ts": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
        "ev": "andon", "app": app, "ticket": ticket_id,
        "code": reason_code, "restored": restored,
    }
    _log_event(ev)
    try:
        store.publish("board:events", json.dumps(ev, ensure_ascii=False))
        store.lpush("conv:quarantine", json.dumps(ev, ensure_ascii=False))
        store.ltrim("conv:quarantine", 0, 199)
    except Exception:
        pass
    return {"ok": True, "andon": True, "app": app, "ticket": ticket_id, "restored": restored}


def clear_andon(r, app: str) -> bool:
    if r is None:
        _DEFAULT_STORE.delete(f"conv:andon:{app}")
        return True
    try:
        r.delete(f"conv:andon:{app}")
        return True
    except Exception:
        return False


def selftest() -> int:
    """합성 3건: ① 전이 사슬 ② 부하 슬롯 상한 ③ 안돈·롤백·격리 + 롤백 플래그."""
    ok = True
    # 1) 전이 사슬
    t = {"stage": "intake", "has_4fields": True}
    seq = [t["stage"]]
    for _ in range(5):
        t["stage"] = next_stage(t)
        seq.append(t["stage"])
        if t["stage"] == "prep": t["edit_ok"] = True
        if t["stage"] == "gate": t["gate_ok"] = True
    assert seq == ["intake", "prep", "dispatch", "edit", "gate", "done"], seq
    assert next_stage({"stage": "intake"}) == "hold_bad_intake"
    assert next_stage({"stage": "edit", "edit_ok": False}) == "andon_isolate"
    assert next_stage({"stage": "gate", "gate_ok": False}) == "andon_isolate"
    print("[1] stage-chain ok", seq)

    # 2) 부하별 전체 슬롯 + 앱 WIP=2
    assert allowed_total_slots(1.0) == TOTAL_CAP_NORMAL
    assert allowed_total_slots(8.0) == TOTAL_CAP_HIGH_LOAD
    assert allowed_total_slots(7.5) == TOTAL_CAP_HIGH_LOAD
    assert allowed_total_slots("bad") == TOTAL_CAP_HIGH_LOAD
    st = _MemStore()
    st.setex("conv:wip:music", 60, "2")
    assert app_has_slot(st, "music") is False
    st.setex("conv:wip:music", 60, "1")
    assert app_has_slot(st, "music") is True
    print("[2] slots ok normal=8 high=3 wip_cap=2")

    # 3) 안돈 + 롤백 + 격리, 롤백 플래그
    st2 = _MemStore()
    called = {"n": 0}
    def snap(app):
        called["n"] += 1
        return True
    res = trigger_andon(st2, "study", "CORE-002", "E_BUILD_FAIL", snap)
    assert res["ok"] and res["andon"] and res["restored"] and called["n"] == 1, res
    assert is_andon(st2, "study") and "CORE-002" in is_andon(st2, "study")
    assert len(st2.quarantine) == 1
    assert is_andon(st2, "study") and is_andon(st2, "music") is None  # 앱 1개만 정지
    os.environ["ANDON_V1"] = "0"
    try:
        r2 = trigger_andon(st2, "study", "T2", "E_QA_FAIL", snap)
        assert r2 == {"ok": False, "reason": "ANDON_V1=0"}
    finally:
        os.environ.pop("ANDON_V1", None)
    os.environ["CONVEYOR_V1"] = "0"
    try:
        assert conveyor_enabled() is False
        assert next_stage({"stage": "intake", "has_4fields": True}) == "intake"
    finally:
        os.environ.pop("CONVEYOR_V1", None)
    print("[3] andon+rollback+quarantine ok, flags ok")
    print("SELFTEST PASS" if ok else "FAIL")
    return 0 if ok else 1


if __name__ == "__main__":
    import sys
    if "--selftest" in sys.argv:
        sys.exit(selftest())
    if "--check" in sys.argv:
        print(json.dumps({
            "conveyor_enabled": conveyor_enabled(),
            "andon_enabled": andon_enabled(),
            "wip_app_cap": WIP_APP_CAP,
            "total_normal": TOTAL_CAP_NORMAL,
            "total_high_load": TOTAL_CAP_HIGH_LOAD,
            "high_load_cut": HIGH_LOAD_CUT,
        }, ensure_ascii=False))
        sys.exit(0)
    print("usage: conveyor_core.py --selftest | --check")
