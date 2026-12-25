#!/usr/bin/env python3
"""AA057: 잡을 수 있는 일 0건이 10분 지속되면 원인 분류·안전한 잠금만 자동 해제·결정 건만 총괄 통보 (0토큰).
기존 5분 정리 주기(auto_queue_self_heal.py)에 얹어 돈다. 새 타이머를 만들지 않는다.
안전 해제 범위: ready만 꺼져 있고 선행이 완료됐거나 재개 시각이 지난 비민감 티켓뿐.
결정·삭제·비밀번호·구매·키 발급·부모 총괄·차단 사유 있는 건은 절대 건드리지 않는다."""
import json, re, subprocess, sys, tempfile, time
from pathlib import Path

BASE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
STATE = Path.home() / ".hermes/state/claimable_zero.json"
SENS = ("결정", "비밀번호", "삭제", "구매", "결제", "키 발급", "키발급", "보안", "승인")
ZERO_LIMIT_SEC = 600      # 0건 10분 지속 시 해소 동작
NOTIFY_EVERY_SEC = 1800   # 총괄 통보 최소 간격

def meta(head):
    d = {}
    for k in ("id","ready","decision_owner","blocked_reason","hold_reason","gate_reason","hq_hold",
              "blocked_by","no_reclaim","wait_human","resume_after","depends_on","returned_at",
              "released_at","status","kind","title","tags","not_ready_reason"):
        m = re.search(r"^" + k + r":[ \t]*(.*)$", head, re.M)
        if m:
            d[k] = m.group(1).strip().strip(chr(34)).strip()
    return d

def parse_dt(raw):
    s = (raw or "").strip().strip(chr(34))
    if not s:
        return None
    s2 = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", s)
    if re.match(r"^\d{4}-\d{2}-\d{2} \d", s2):
        s2 = s2.replace(" ", "T", 1)
    try:
        import datetime
        dt = datetime.datetime.fromisoformat(s2)
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt.timestamp()

def ids_in(folder):
    out = set()
    if Path(folder).exists():
        for f in Path(folder).rglob("*.md"):
            if ".bak" in f.name:
                continue
            m = re.search(r"^id:[ \t]*\"?([^\"\n]+)", f.read_text(encoding="utf-8", errors="ignore")[:1500], re.M)
            if m:
                out.add(m.group(1).strip().upper())
    return out

def classify(base, now):
    wait = Path(base) / "대기"
    done_ids = ids_in(Path(base) / "완료")
    rows = []
    for f in sorted(wait.glob("*.md")) if wait.exists() else []:
        txt = f.read_text(encoding="utf-8", errors="ignore")
        head, d = txt[:2500], meta(txt[:2500])
        reasons = []
        sens_hay = f.name + d.get("title","") + d.get("hold_reason","") + d.get("blocked_reason","")
        if any(k in sens_hay for k in SENS):
            reasons.append("민감")
        if d.get("ready", "").lower() not in ("true", "1", "yes", "y"):
            # 261225: 사유(not_ready_reason·depends_on·status:split 및 다른 차단 필드)가 전혀 없는 고아 ready:false는 차단 사유로 보지 않는다
            _rv = d.get("ready", "").lower()
            _legit = _rv not in ("false", "0", "no")
            if _rv in ("false", "0", "no"):
                _deps = d.get("depends_on", "").strip()
                _other = any(d.get(k, "").strip() not in ("", "[]", "none", "null")
                             for k in ("blocked_reason", "hold_reason", "gate_reason", "hq_hold", "blocked_by",
                                       "decision_owner", "resume_after", "fail_reason"))
                _legit = (bool(d.get("not_ready_reason", "")) or _deps not in ("", "[]", "none", "null")
                          or d.get("status", "").lower() == "split" or _other
                          or d.get("wait_human", "").lower() in ("1", "true", "yes", "y")
                          or d.get("no_reclaim", "").lower() not in ("", "0", "false", "no", "n"))
            if _legit:
                reasons.append("ready미달")
        if d.get("decision_owner"):
            reasons.append("결정대기")
        for k in ("blocked_reason", "hold_reason", "gate_reason", "hq_hold", "blocked_by"):
            v = d.get(k, "")
            if v and not (k == "gate_reason" and v.startswith("부하 비정상")):
                reasons.append("차단사유")
                break
        if d.get("no_reclaim", "").lower() in ("1", "true", "yes", "y"):
            reasons.append("재선점잠금")
        if d.get("wait_human", "").lower() in ("1", "true", "yes", "y"):
            reasons.append("사람답대기")
        if d.get("status") in ("보류", "취소"):
            reasons.append("보류표시")
        tid = d.get("id", "").upper()
        if d.get("kind", "").lower() in ("parent", "coordinator", "총괄", "부모") or "-PJ" in tid or "총괄 티켓은 선점하지 않" in txt:
            reasons.append("부모총괄")
        dep = d.get("depends_on", "").strip().upper()
        dep_done = bool(dep) and dep in done_ids
        if dep and not dep_done:
            reasons.append("선행미완")
        ra = parse_dt(d.get("resume_after"))
        resume_passed = ra is not None and ra <= now
        if ra is not None and ra > now:
            reasons.append("재개일전")
        for k in ("returned_at", "released_at"):
            rt = parse_dt(d.get(k))
            if rt is not None and now - rt < 1800:
                reasons.append("반납직후")
                break
        rows.append({"file": f, "id": d.get("id", f.stem), "reasons": reasons,
                     "dep_done": dep_done, "resume_passed": resume_passed})
    return rows

def sweep(base=BASE, state_path=STATE, now=None, apply=True):
    now = time.time() if now is None else now
    rows = classify(base, now)
    claimable = [r for r in rows if not r["reasons"]]
    from collections import Counter
    counts = Counter(x for r in rows for x in r["reasons"])
    state = {}
    try:
        state = json.loads(Path(state_path).read_text(encoding="utf-8"))
    except Exception:
        state = {}
    fixed, notify_due = [], False
    if claimable:
        state = {"zero_since": None, "last_notify": state.get("last_notify", 0)}
    else:
        since = state.get("zero_since") or now
        state["zero_since"] = since
        if now - since >= ZERO_LIMIT_SEC:
            for r in rows:
                # 안전한 경우만: ready만 꺼져 있고 선행 완료 또는 재개 시각 경과
                if r["reasons"] == ["ready미달"] and (r["dep_done"] or r["resume_passed"]):
                    if apply:
                        txt = r["file"].read_text(encoding="utf-8", errors="ignore")
                        txt = re.sub(r"^ready:.*$", chr(39).join(["ready: ", "true", ""]).replace(chr(39), chr(34)), txt, count=1, flags=re.M) if re.search(r"^ready:", txt, re.M) else txt.replace("---\n", "---\nready: \"true\"\n", 1)
                        txt += "\n- AA057: 잡을 수 있는 일 0건 10분 지속 — 선행 완료/재개 경과 확인해 ready 자동 해제 (0토큰)\n"
                        r["file"].write_text(txt, encoding="utf-8")
                    fixed.append(r["id"])
            if fixed:
                rows = classify(base, now)
                claimable = [r for r in rows if not r["reasons"]]
                counts = Counter(x for r in rows for x in r["reasons"])
                if claimable:
                    state["zero_since"] = None
            if not claimable and now - float(state.get("last_notify") or 0) >= NOTIFY_EVERY_SEC:
                notify_due = True
                state["last_notify"] = now
    Path(state_path).parent.mkdir(parents=True, exist_ok=True)
    Path(state_path).write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    return {"waiting": len(rows), "claimable": len(claimable), "reasons": dict(counts),
            "fixed": fixed, "decision": [r["id"] for r in rows if "결정대기" in r["reasons"]],
            "zero_since": state.get("zero_since"), "notify_due": notify_due}

def self_test():
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        (base / "대기").mkdir(); (base / "완료").mkdir()
        (base / "완료" / "DEP1.md").write_text("---\nid: \"DEP1\"\n---\n완료", encoding="utf-8")
        (base / "대기" / "T1.md").write_text("---\nid: \"T1\"\nready: \"false\"\ndepends_on: \"DEP1\"\ntitle: \"선행끝남\"\n---\n본문", encoding="utf-8")
        (base / "대기" / "T2.md").write_text("---\nid: \"T2\"\nready: \"true\"\ndecision_owner: \"pickle_2\"\ntitle: \"결정건\"\n---\n본문", encoding="utf-8")
        (base / "대기" / "T3.md").write_text("---\nid: \"T3\"\nready: \"false\"\ndepends_on: \"DEP1\"\nhold_reason: \"비밀번호 확인\"\ntitle: \"민감건\"\n---\n본문", encoding="utf-8")
        st = base / "state.json"
        now = time.time()
        st.write_text(json.dumps({"zero_since": now - 660, "last_notify": 0}), encoding="utf-8")
        r = sweep(base, st, now=now, apply=True)
        assert r["fixed"] == ["T1"], r
        assert r["claimable"] == 1 and r["decision"] == ["T2"], r
        assert "ready: \"false\"" in (base / "대기" / "T3.md").read_text(encoding="utf-8"), "민감건이 열림"
        r2 = sweep(base, st, now=now + 60, apply=True)
        assert r2["zero_since"] is None and r2["fixed"] == [], r2
        print("SELF_TEST_OK fixed=T1 claimable=1 decision=T2 sensitive_untouched=1 reset=1")

USAGE = "사용법: zero_claimable_guard.py [--self-test]  (무인자=잡을 수 있는 일 0건 점검·안전 잠금 해제)"

if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_claimable_guard', 1, True)
    _args = sys.argv[1:]
    if _args in (["-h"], ["--help"]):
        print(USAGE); sys.exit(0)
    if _args == ["--self-test"]:
        self_test(); sys.exit(0)
    if _args:
        print(USAGE, file=sys.stderr); sys.exit(2)
    res = sweep()
    print("CLAIMABLE_ZERO " + json.dumps(res, ensure_ascii=False))
    if res["notify_due"]:
        msg = ("[AA057] 잡을 수 있는 일 0건이 10분 넘게 지속돼요. 대기 %d건 원인 %s. "
               "안전한 잠금은 자동으로 풀었고, 결정 대기 %s만 총괄 확인 부탁해요." % (res["waiting"], res["reasons"], res["decision"][:10]))
        subprocess.run(["python3", str(Path.home() / ".hermes/scripts/team_bus.py"), "send", "#총괄", msg,
                        "--from", "supervisor_0token"], capture_output=True, text=True, timeout=15)
