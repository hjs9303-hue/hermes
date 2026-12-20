#!/usr/bin/env python3
"""261220 조건부 자동 부스터 단위 테스트 (임시 상태·임시 큐 사용, 실상태 안 건드림)."""
import os, sys, shutil, tempfile, pathlib, time

STATE = "/tmp/booster_auto_test_state_261220.json"
os.environ["BOOSTER_STATE_FILE"] = STATE
try:
    os.remove(STATE)
except OSError:
    pass
sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import booster_control as bc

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


def reset():
    try:
        os.remove(STATE)
    except OSError:
        pass


def make_queue(n, shared=False, tag="q"):
    root = pathlib.Path(tempfile.mkdtemp(prefix="booster_auto_%s_" % tag))
    for d in ("대기", "진행중", "보류", "완료"):
        (root / d).mkdir(parents=True, exist_ok=True)
    for i in range(n):
        fname = "shared_target.py" if shared else "tf_%s_%03d.py" % (tag, i)
        fp = "/tmp/booster_auto_targets/%s/%s" % (tag, fname)
        txt = (
            "---\n"
            'id: "T%s%03d"\n'
            'title: "auto booster test %d"\n'
            'status: "대기"\n'
            'ready: "true"\n'
            'owner: "any"\n'
            'files: "%s"\n'
            "---\nbody\n"
        ) % (tag, i, i, fp)
        (root / "대기" / ("%s_%03d.md" % (tag, i))).write_text(txt, encoding="utf-8")
    return root


LOW = {"allowed": True, "load1": 1.5, "d_state": 0}
HIGH_LOAD = {"allowed": True, "load1": 3.6, "d_state": 0}
HIGH_D = {"allowed": True, "load1": 1.0, "d_state": 2}
GATE_BLOCK = {"allowed": False, "load1": 1.0, "d_state": 0}
ABOVE_ON_LOAD = {"allowed": True, "load1": 2.01, "d_state": 0}
ABOVE_ON_D = {"allowed": True, "load1": 1.0, "d_state": 2}

q25 = make_queue(25, tag="u25")
q15 = make_queue(15, tag="u15")
q10 = make_queue(10, tag="u10")
q_overlap = make_queue(25, shared=True, tag="ov")
q_mixed = make_queue(20, tag="mix")
# mixed: add 10 more tickets sharing one target file among themselves -> +1 group
for i in range(10):
    fp = "/tmp/booster_auto_targets/mix/same_file.py"
    (q_mixed / "대기" / ("mix_shared_%02d.md" % i)).write_text(
        "---\nid: \"MS%02d\"\ntitle: \"shared test %d\"\nstatus: \"대기\"\n"
        "ready: \"true\"\nowner: \"any\"\nfiles: \"%s\"\n---\nbody\n" % (i, i, fp),
        encoding="utf-8")

# ---- 1. 카운트·비겹침 그룹 ----
c25 = bc.count_executable_groups(queue_root=q25)
check("count 25 unique groups", c25["claimable"] == 25 and c25["groups"] == 25, c25)
cov = bc.count_executable_groups(queue_root=q_overlap)
check("overlap tickets merge into 1 group", cov["claimable"] == 25 and cov["groups"] == 1, cov)
cm = bc.count_executable_groups(queue_root=q_mixed)
check("mixed 20 unique + 10 same file = 21 groups", cm["claimable"] == 30 and cm["groups"] == 21, cm)

# ---- 2. ON 조건 ----
reset()
logs = []
r = bc.auto_tick(queue_root=q25, load_info=LOW, log_fn=logs.append)
s = bc.load()
check("auto ON 20+ & low load", r["action"] == "on" and r["changed"] and all(v == 2 for v in s["limits"].values()) and s["mode"] == "auto", r)
check("auto ON logged once", len(logs) == 1 and "자동 ON" in logs[0], logs)
r2 = bc.auto_tick(queue_root=q25, load_info=LOW, log_fn=logs.append)
check("auto ON idempotent no duplicate log", r2["action"] == "noop" and len(logs) == 1, r2)

# ---- 3. 히스테리시스: 15건이면 유지, 10건이면 OFF ----
r3 = bc.auto_tick(queue_root=q15, load_info=LOW, log_fn=logs.append)
check("hysteresis hold at 15 (10<15<20)", r3["action"] == "noop" and all(v == 2 for v in bc.load()["limits"].values()) and len(logs) == 1, r3)
r4 = bc.auto_tick(queue_root=q10, load_info=LOW, log_fn=logs.append)
check("hysteresis OFF at <=10", r4["action"] == "off" and all(v == 1 for v in bc.load()["limits"].values()) and len(logs) == 2, r4)
r5 = bc.auto_tick(queue_root=q10, load_info=LOW, log_fn=logs.append)
check("auto OFF idempotent", r5["action"] == "noop" and len(logs) == 2, r5)

# ---- 4. OFF 복귀(부하·D·게이트) ----
for name, li in (("load1>=3.5", HIGH_LOAD), ("d_state>=2", HIGH_D), ("load_gate blocked", GATE_BLOCK)):
    reset()
    l0 = []
    bc.auto_tick(queue_root=q25, load_info=LOW, log_fn=l0.append)
    r = bc.auto_tick(queue_root=q25, load_info=li, log_fn=l0.append)
    check("auto OFF on " + name, r["action"] == "off" and all(v == 1 for v in bc.load()["limits"].values()) and sum("자동 OFF" in m for m in l0) == 1, r)

# ---- 5. ON 차단(load1>2.0 / d>=2 / 게이트 차단) ----
for name, li in (("load1>2.0", ABOVE_ON_LOAD), ("d_state>1", ABOVE_ON_D), ("gate blocked", GATE_BLOCK)):
    reset()
    l0 = []
    r = bc.auto_tick(queue_root=q25, load_info=li, log_fn=l0.append)
    check("auto ON blocked on " + name, r["action"] == "noop" and all(v == 1 for v in bc.load()["limits"].values()) and len(l0) == 0, r)

# 겹침 그룹만 25장이면 그룹 1 → ON 안 됨
reset()
l0 = []
r = bc.auto_tick(queue_root=q_overlap, load_info=LOW, log_fn=l0.append)
check("overlap-only queue does not ON", r["action"] == "noop" and all(v == 1 for v in bc.load()["limits"].values()) and len(l0) == 0, r)

# ---- 6. 수동 종료 우선권 + 2시간 쿨다운 ----
reset()
before = time.time()
r = bc.apply_message("[부스트모드 종료] 전체", by="test")
s = bc.load()
check("manual off sets cooldown ~2h", r["ok"] and s["mode"] == "manual" and 7100 <= (s["manual_off_until_ts"] - before) <= 7300, s.get("manual_off_until_ts"))
l0 = []
r2 = bc.auto_tick(queue_root=q25, load_info=LOW, log_fn=l0.append)
check("auto tick respects manual off cooldown", r2["action"] == "skip_manual" and all(v == 1 for v in bc.load()["limits"].values()) and len(l0) == 0, r2)
# 쿨다운 끝난 뒤(now를 +3h)에는 다시 ON 가능
r3 = bc.auto_tick(queue_root=q25, load_info=LOW, now=before + 3 * 3600, log_fn=l0.append)
check("after cooldown auto can turn on", r3["action"] == "on" and all(v == 2 for v in bc.load()["limits"].values()), r3)
# 자동 ON 중 수동 종료 → 즉시 OFF + 쿨다운
r4 = bc.apply_message("[부스트모드 종료] 전체", by="test")
s4 = bc.load()
check("manual off from auto ON turns off immediately", all(v == 1 for v in s4["limits"].values()) and s4["mode"] == "manual" and s4["manual_off_until_ts"] > time.time() + 7000, s4["manual_off_until"])

# ---- 7. 수동 3슬롯은 자동이 덮어쓰지 않음 ----
reset()
bc.apply_message("[부스트모드] 전체:3", by="test")
s = bc.load()
check("manual 전체:3 applied", s["mode"] == "manual" and all(v == 3 for v in s["limits"].values()))
l0 = []
r = bc.auto_tick(queue_root=q25, load_info={"allowed": True, "load1": 9.9, "d_state": 9}, log_fn=l0.append)
check("manual 3 slot not overwritten (even high load)", r["action"] == "skip_manual" and all(v == 3 for v in bc.load()["limits"].values()) and len(l0) == 0, r)
r2 = bc.auto_tick(queue_root=q10, load_info=LOW, log_fn=l0.append)
check("manual 3 slot not overwritten (low load)", r2["action"] == "skip_manual" and all(v == 3 for v in bc.load()["limits"].values()), r2)

# ---- 8. 수동 timed 키링1 2슬롯 1시간 시험 ----
reset()
before = time.time()
r = bc.apply_message("[부스트모드] keyring:2 60분", by="test")
s = bc.load()
check("manual keyring:2 60m applies", r["ok"] and s["limits"]["keyring"] == 2 and s["limits"]["keyring_2"] == 1 and s["mode"] == "manual" and 3590 <= (s["manual_until_ts"] - before) <= 3610, s.get("manual_until"))
l0 = []
r2 = bc.auto_tick(queue_root=q25, load_info=LOW, log_fn=l0.append)
check("auto does not overwrite timed keyring:2", r2["action"] == "skip_manual" and bc.load()["limits"]["keyring"] == 2 and len(l0) == 0, r2)
l1 = []
r3 = bc.auto_tick(queue_root=q25, load_info=GATE_BLOCK, now=before + 3700, log_fn=l1.append)
s3 = bc.load()
check("timed manual expires to 전체:1 and logs", all(v == 1 for v in s3["limits"].values()) and s3["mode"] == "manual" and any("수동 시험 만료" in m for m in l1), (r3, l1, s3["limits"]))

# ---- 9. status/effective 실동작 sanity ----
reset()
r = bc.apply_message("[부스트모드 상태]", by="test")
check("status query still works", r["ok"] and r["action"] == "status")

print(f"SUMMARY pass={ok} fail={fail}")
for q in (q25, q15, q10, q_overlap, q_mixed):
    shutil.rmtree(str(q), ignore_errors=True)
try:
    os.remove(STATE)
except OSError:
    pass
sys.exit(0 if fail == 0 else 1)
