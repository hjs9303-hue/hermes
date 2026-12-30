#!/usr/bin/env python3
"""AA057: 잡을 수 있는 일 0건이 10분 지속되면 원인 분류·안전한 잠금만 자동 해제·결정 건만 총괄 통보 (0토큰).
기존 5분 정리 주기(auto_queue_self_heal.py)에 얹어 돈다. 새 타이머를 만들지 않는다.
안전 해제 범위: ready만 꺼져 있고 선행이 완료됐거나 재개 시각이 지난 비민감 티켓뿐.
결정·삭제·비밀번호·구매·키 발급·부모 총괄·차단 사유 있는 건은 절대 건드리지 않는다."""
import datetime, json, os, re, subprocess, sys, tempfile, time
from pathlib import Path
from zr_modules.noreclaim_hybrid import parse_no_reclaim

BASE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
STATE = Path.home() / ".hermes/state/claimable_zero.json"
SENS = ("결정", "비밀번호", "삭제", "구매", "결제", "키 발급", "키발급", "보안", "승인")
ZERO_LIMIT_SEC = 600      # 0건 10분 지속 시 해소 동작
NOTIFY_EVERY_SEC = 1800   # 총괄 통보 최소 간격
ALERT_LIMIT_SEC = 900     # 261226-PREVENTIVE: 선점 가능 0건 && 대기>0 15분 지속 → events.jsonl 경보
EVENTS = Path.home() / ".hermes/state/events.jsonl"


def alert_enabled():
    """ZERO_CLAIMABLE_ALERT_V1=0 이면 15분 지속 경보 끄기(롤백)."""
    return os.getenv("ZERO_CLAIMABLE_ALERT_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def post_event(events_path, ev):
    p = Path(events_path)
    p.parent.mkdir(parents=True, exist_ok=True)
    ev = dict(ev)
    ev.setdefault("ts", datetime.datetime.now().astimezone().isoformat(timespec="seconds"))
    with open(p, "a", encoding="utf-8") as f:
        f.write(json.dumps(ev, ensure_ascii=False) + "\n")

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
        nr = d.get("no_reclaim", "")
        nr_mode = parse_no_reclaim(nr)["mode"] if (os.getenv("C2_LEGACY_NORECLAIM_V1", "1") != "0"
                 and os.getenv("NO_RECLAIM_NAME_ONLY_V1", "1") != "0"
                 and os.getenv("NO_RECLAIM_SCOPE_V1", "1") != "0") else None
        nr_global = nr_mode in ("global", "ambiguous")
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
                          or (nr_global if nr_mode is not None else nr.lower() not in ("", "0", "false", "no", "n")))
            if _legit:
                reasons.append("ready미달")
        if d.get("decision_owner"):
            reasons.append("결정대기")
        for k in ("blocked_reason", "hold_reason", "gate_reason", "hq_hold", "blocked_by"):
            v = d.get(k, "")
            # 261230 pickle_4: '담당 불가: ...' gate_reason 도 만들 때의 스냅샷 — 담당 가능 여부는 지금 다시 잰다.
            # 롤백: DEP_STALE_OWNER_V1=0 → 담당 불가를 다시 차단 사유로 본다.
            if v and not (k == "gate_reason" and (
                    v.startswith("부하 비정상")
                    or (v.startswith("담당 불가") and os.environ.get("DEP_STALE_OWNER_V1", "1").strip() != "0"))):
                reasons.append("차단사유")
                break
        if (nr_global if nr_mode is not None else nr.lower() in ("1", "true", "yes", "y")):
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

def sweep(base=BASE, state_path=STATE, now=None, apply=True, events_path=None):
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
        state = {"zero_since": None, "last_notify": state.get("last_notify", 0),
                 "alert_zero_since": state.get("alert_zero_since"),
                 "alert_fired": state.get("alert_fired", False)}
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
    # 261226-PREVENTIVE: 선점 가능 0건 && 대기>0 15분 지속 → events.jsonl 경보
    #  에피소드당 1회만(중복 억제), ready>0/대기0 이 되면 자동 해제(1-way valve 아님). ZERO_CLAIMABLE_ALERT_V1=0 롤백.
    alert = {"enabled": alert_enabled(), "fired": False, "cleared": False, "duration_sec": 0,
             "alerted": False}
    if alert["enabled"]:
        ep = Path(events_path) if events_path else EVENTS
        if rows and not claimable:
            since_a = state.get("alert_zero_since") or now
            state["alert_zero_since"] = since_a
            dur = max(0.0, now - float(since_a))
            alert["duration_sec"] = int(dur)
            if dur >= ALERT_LIMIT_SEC and not state.get("alert_fired"):
                post_event(ep, {
                    "status": "alert", "kind": "claimable_zero_15m", "source": "supervisor_0token",
                    "task": "선점 가능 0건 %d분 지속 (대기 %d건)" % (int(dur // 60), len(rows)),
                    "summary": "선점 가능(ready:true) 티켓이 %d분째 0건입니다. 대기 %d건 원인 %s."
                               % (int(dur // 60), len(rows), dict(counts)),
                    "waiting": len(rows), "claimable": 0, "reasons": dict(counts),
                    "zero_since": since_a, "threshold_sec": ALERT_LIMIT_SEC,
                })
                state["alert_fired"] = True
                state["alert_fired_at"] = now
                alert["fired"] = True
            alert["alerted"] = bool(state.get("alert_fired"))
        else:
            if state.get("alert_fired"):
                post_event(ep, {
                    "status": "ok", "kind": "claimable_zero_15m_cleared", "source": "supervisor_0token",
                    "task": "선점 가능 복구 — 경보 자동 해제",
                    "summary": "선점 가능 %d건(대기 %d건)으로 돌아와 경보를 해제했습니다."
                               % (len(claimable), len(rows)),
                    "waiting": len(rows), "claimable": len(claimable),
                })
                alert["cleared"] = True
            state["alert_zero_since"] = None
            state["alert_fired"] = False
            state.pop("alert_fired_at", None)
            alert["alerted"] = False
    else:
        # ENV=0 롤백: 경보 상태·이벤트 흔적 남기지 않음
        state.pop("alert_zero_since", None)
        state.pop("alert_fired", None)
        state.pop("alert_fired_at", None)
    Path(state_path).parent.mkdir(parents=True, exist_ok=True)
    Path(state_path).write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    return {"waiting": len(rows), "claimable": len(claimable), "reasons": dict(counts),
            "fixed": fixed, "decision": [r["id"] for r in rows if "결정대기" in r["reasons"]],
            "zero_since": state.get("zero_since"), "notify_due": notify_due, "alert": alert}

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

    # 261226-PREVENTIVE: 선점 가능 0건 15분 경보 — 음성·양성·중복억제·자동해제·재발화·ENV=0 롤백
    with tempfile.TemporaryDirectory() as td:
        base = Path(td)
        (base / "대기").mkdir(); (base / "완료").mkdir()
        tpath = base / "대기" / "T9.md"
        tpath.write_text("---\nid: \"T9\"\nready: \"true\"\ndecision_owner: \"pickle_2\"\ntitle: \"결정대기\"\n---\n본문", encoding="utf-8")
        st = base / "state.json"
        ev = base / "events.jsonl"
        now = time.time()

        def _lines():
            if not ev.exists():
                return []
            return [json.loads(x) for x in ev.read_text(encoding="utf-8").splitlines() if x.strip()]

        # 음성: 14분(<15분) 은 조용
        st.write_text(json.dumps({"zero_since": None, "last_notify": now, "alert_zero_since": now - 840}),
                      encoding="utf-8")
        r = sweep(base, st, now=now, apply=True, events_path=ev)
        assert r["alert"]["fired"] is False and r["alert"]["duration_sec"] == 840 and _lines() == [], r
        # 양성: 15분 경과 → events.jsonl 경보 1건
        r = sweep(base, st, now=now + 61, apply=True, events_path=ev)
        assert r["alert"]["fired"] is True and len(_lines()) == 1, r
        assert _lines()[0]["kind"] == "claimable_zero_15m" and _lines()[0]["status"] == "alert", _lines()
        assert _lines()[0]["waiting"] == 1 and _lines()[0]["claimable"] == 0, _lines()
        # 중복 억제: 다음 틱에도 추가 경보 없음
        r = sweep(base, st, now=now + 361, apply=True, events_path=ev)
        assert r["alert"]["fired"] is False and r["alert"]["alerted"] is True and len(_lines()) == 1, r
        # 자동 해제: 선점 가능 티켓 등장 → 해제 이벤트 1건 + 래치 리셋
        tpath.write_text("---\nid: \"T9\"\nready: \"true\"\ntitle: \"선점가능\"\n---\n본문", encoding="utf-8")
        r = sweep(base, st, now=now + 421, apply=True, events_path=ev)
        evs = _lines()
        assert r["claimable"] == 1 and r["alert"]["cleared"] is True and len(evs) == 2, r
        assert evs[-1]["kind"] == "claimable_zero_15m_cleared" and evs[-1]["status"] == "ok", evs
        # 1-way valve 아님: 다시 0건이 15분 지속되면 또 발화
        tpath.write_text("---\nid: \"T9\"\nready: \"true\"\ndecision_owner: \"pickle_2\"\ntitle: \"결정대기\"\n---\n본문", encoding="utf-8")
        r = sweep(base, st, now=now + 500, apply=True, events_path=ev)
        assert r["alert"]["fired"] is False, r
        r = sweep(base, st, now=now + 500 + ALERT_LIMIT_SEC, apply=True, events_path=ev)
        assert r["alert"]["fired"] is True and len(_lines()) == 3, r
        # ENV=0 롤백: 경보 0건, 상태 키 제거
        os.environ["ZERO_CLAIMABLE_ALERT_V1"] = "0"
        try:
            r = sweep(base, st, now=now + 2000, apply=True, events_path=ev)
            assert r["alert"]["enabled"] is False and r["alert"]["fired"] is False, r
            assert len(_lines()) == 3, _lines()
            stj = json.loads(st.read_text(encoding="utf-8"))
            assert "alert_fired" not in stj and "alert_zero_since" not in stj, stj
        finally:
            os.environ.pop("ZERO_CLAIMABLE_ALERT_V1", None)
        print("ALERT_SELF_TEST_OK negative=silent positive=fired dedupe=1 autoclear=cleared rearm=fired rollback=silent")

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
