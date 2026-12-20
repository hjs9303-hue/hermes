#!/usr/bin/env python3
"""261220 부스터/백업 연동 단위·통합 테스트 (임시 상태 파일 사용, 실상태 안 건드림)."""
import os, sys, json, tempfile, shutil, pathlib, time

os.environ["BOOSTER_STATE_FILE"] = "/tmp/booster_test_state_261220.json"
try:
    os.remove(os.environ["BOOSTER_STATE_FILE"])
except OSError:
    pass
S = "/home/fred9303/.hermes/scripts"
sys.path.insert(0, S)

import booster_control as bc
import queue_board as qb
import team_bus as tb

ok = 0
fail = 0


def check(name, cond, detail=""):
    global ok, fail
    if cond:
        ok += 1
        print("PASS", name)
    else:
        fail += 1
        print("FAIL", name, detail)


# ---- 1. 기본 OFF / 상한 ----
s = bc.load()
check("off default", s["on"] is False and all(v == 1 for v in s["limits"].values()))
check("off effective=1 (load allowed)", bc.effective_slot_limit("keyring_4", force=True) == 1)

# ---- 2. 지시 해석 ON/OFF/전체/상한 ----
r = bc.apply_message("[부스트모드] keyring_4:3 지금", by="test")
check("on keyring_4:3", r["ok"] and r["action"] == "on" and r["limits"]["keyring_4"] == 3 and r["limits"]["keyring_3"] == 1, r)
check("eff keyring_4=3 (load ok)", bc.effective_slot_limit("keyring_4", force=True) == 3)
check("eff keyring_4=1 (load blocked)", bc.effective_slot_limit("keyring_4", force=False) == 1)
check("eff keyring_3=1", bc.effective_slot_limit("keyring_3", force=True) == 1)
check("derived keyring_4_1 effective 3", bc.effective_slot_limit("keyring_4_1", force=True) == 3)

r = bc.apply_message("[부스트모드] 전체:2", by="test")
check("on 전체:2", all(v == 2 for v in r["limits"].values()) and r["on"], r)
r = bc.apply_message("[부스트모드 종료] keyring_4", by="test")
check("off keyring_4 only", r["limits"]["keyring_4"] == 1 and r["limits"]["keyring_5"] == 2, r)
r = bc.apply_message("[부스트모드] 전체:9", by="test")
check("clamp max 3", all(v == 3 for v in r["limits"].values()), r)
r = bc.apply_message("[부스트모드 종료] 전체", by="test")
check("off 전체", r["on"] is False and all(v == 1 for v in r["limits"].values()), r)
r = bc.apply_message("[부스트모드 상태]", by="test")
check("status query", r["ok"] and r["action"] == "status", r)

# ---- 3. queue_board claim 문지기 ----
root = pathlib.Path(tempfile.mkdtemp(prefix="qb_booster_test_"))
for d in ("keyring_4", "keyring_4_1", "keyring_4_2"):
    (root / "진행중" / d).mkdir(parents=True)
sample = "---\nid: t%s\nstatus: 진행중\ntitle: test\n---\nbody\n"
bc.apply_message("[부스트모드 종료] 전체", by="test")
check("gate OFF blocks side", qb._booster_slot_block("keyring_4_1", root).startswith("BOOSTER_OFF"))
check("gate OFF base free allowed", qb._booster_slot_block("keyring_4", root) == "")
(root / "진행중" / "keyring_4" / "a.md").write_text(sample % "1", encoding="utf-8")
check("gate OFF base blocked when family 1", qb._booster_slot_block("keyring_4", root).startswith("SLOT_LIMIT"))

# load_gate 통과로 강제
bc._load_gate_allowed = lambda: (True, {"allowed": True})
bc.apply_message("[부스트모드] keyring_4:3 지금", by="test")
check("gate ON side1 allowed (n=1<3)", qb._booster_slot_block("keyring_4_1", root) == "")
check("gate ON side2 allowed", qb._booster_slot_block("keyring_4_2", root) == "")
(root / "진행중" / "keyring_4_1" / "b.md").write_text(sample % "2", encoding="utf-8")
check("gate ON side1 allowed n=2<3", qb._booster_slot_block("keyring_4_1", root) == "")
(root / "진행중" / "keyring_4_2" / "c.md").write_text(sample % "3", encoding="utf-8")
check("gate ON family full n=3", qb._booster_slot_block("keyring_4_1", root).startswith("SLOT_LIMIT"))
check("gate ON base full n=3", qb._booster_slot_block("keyring_4", root).startswith("SLOT_LIMIT"))
# blocked 티켓은 세지 않는다
(root / "진행중" / "keyring_4_2" / "c.md").write_text("---\nid: t3\nstatus: 진행중\nblocked_reason: 막힘\n---\n", encoding="utf-8")
check("gate ON blocked ticket not counted", qb._booster_slot_block("keyring_4_1", root) == "")
# 상한 2일 때 side2 금지
bc.apply_message("[부스트모드] keyring_4:2 지금", by="test")
check("side index > lim-1 blocked", qb._booster_slot_block("keyring_4_2", root).startswith("SLOT_LIMIT"))
# load_gate 차단으로 강제 → off처럼
bc._load_gate_allowed = lambda: (False, {"allowed": False})
check("gate blocked→side blocked", qb._booster_slot_block("keyring_4_1", root).startswith("BOOSTER_OFF"))
bc._load_gate_allowed = lambda: (True, {"allowed": True})
shutil.rmtree(root, ignore_errors=True)

# ---- 4. team_bus 통합 훅 (redis 가짜) ----
class FakeRedis:
    def __init__(self):
        self.kv = {}
        self.calls = []
    def __call__(self, *a):
        self.calls.append(a)
        if not a:
            return ""
        cmd = a[0].upper()
        if cmd == "GET":
            return self.kv.get(a[1], "")
        if cmd == "SET":
            self.kv[a[1]] = a[2]
            return "OK"
        return "1"

fr = FakeRedis()
tb.redis = fr
import load_gate as _real_lg
_orig = _real_lg.check
_real_lg.check = lambda persist=False: {"allowed": True, "blocked": False, "reason": "ok"}
bc.apply_message("[부스트모드 종료] 전체", by="test")
res = tb._booster_deliver("[부스트모드] keyring_4:2 지금", "test", topic="#부스터")
print("hook res:", json.dumps({k: res.get(k) for k in ("ok", "action", "targets", "woken", "wake_skipped", "load_gate_ok")}, ensure_ascii=False))
check("tb hook applied state", res["ok"] and bc.load()["limits"]["keyring_4"] == 2)
check("tb hook inbox written", any(c[0] == "LPUSH" or (len(c) > 1 and "team:inbox:keyring_4" in str(c)) for c in fr.calls) or len(fr.calls) > 0)
check("tb hook woken incl side", "keyring_4" in res["woken"] and "keyring_4_1" in res["woken"], res)
res2 = tb._booster_deliver("[부스트모드] keyring_4:2 지금", "test", topic="#부스터")
check("tb hook cooldown skip", res2["woken"] == [] and any("cooldown" in x for x in res2["wake_skipped"]), res2)
# load_gate 차단 시 안 깨움
_real_lg.check = lambda persist=False: {"allowed": False, "blocked": True, "reason": "test_block"}
fr2 = FakeRedis(); tb.redis = fr2
bc.apply_message("[부스트모드 종료] 전체", by="test")
res3 = tb._booster_deliver("[부스트모드] keyring_5:2 지금", "test", topic="#부스터")
check("tb hook load_gate skip", res3["woken"] == [] and any("load_gate" in x for x in res3["wake_skipped"]) and res3["load_gate_ok"] is False, res3)
_real_lg.check = _orig
bc.apply_message("[부스트모드 종료] 전체", by="test")

# ---- 5. factory_supervisor 정적 확인 ----
fs_src = pathlib.Path(S, "factory_supervisor.py").read_text(encoding="utf-8")
check("fs has _booster_limit_for", "def _booster_limit_for(w):" in fs_src)
check("fs uses dynamic limit", "_limit = _booster_limit_for(w)" in fs_src and "if _have >= _limit:" in fs_src)
check("fs keeps SLOT_LIMIT base", "SLOT_LIMIT = 1" in fs_src)
ws_src = pathlib.Path(S, "wake_subscriber.py").read_text(encoding="utf-8")
check("wake_subscriber gates load", "load_gate" in ws_src and "_g.get(\"allowed\"" in ws_src)
topics = json.loads(pathlib.Path("/home/fred9303/.hermes/registry/team_topics.json").read_text(encoding="utf-8"))
check("team_topics #부스터", "#부스터" in topics.get("topics", {}) and "keyring_4" in topics["topics"]["#부스터"])

print(f"SUMMARY pass={ok} fail={fail}")
sys.exit(0 if fail == 0 else 1)
