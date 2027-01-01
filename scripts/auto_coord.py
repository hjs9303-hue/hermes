#!/usr/bin/env python3
# 261221 muse_4: 자동 조율 — 탐지 후 확실한 것만 표시/전환, 취소·삭제 금지
import json, pathlib, re, subprocess, sys, time, datetime
ROOT = pathlib.Path.home() / ".hermes/local_queue/백로그_큐"
EVENTS = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
METRICS = pathlib.Path.home() / ".hermes/state/coord_metrics.jsonl"
def meta(p):
    m = {"_file": p.name}
    try: txt = p.read_text(encoding="utf-8", errors="ignore")
    except OSError: return m, ""
    fm = re.match(r"---\n(.*?)\n---", txt, re.S)
    if fm:
        for line in fm.group(1).splitlines():
            mm = re.match(r'([\w_]+):\s*"?([^"]*)"?\s*$', line)
            if mm: m[mm.group(1)] = mm.group(2)
    return m, txt
def mark(p, txt, tag, note):
    if tag in txt: return False
    stamp = time.strftime("%Y-%m-%d %H:%M")
    try:
        with p.open("a", encoding="utf-8") as f:
            f.write(f"\n- {stamp} 자동조율 {tag}: {note}\n")
        return True
    except OSError:
        return False
def main():
    # 1) 선행 완료 해제 연동
    _dep = subprocess.run([sys.executable, str(pathlib.Path.home()/".hermes/scripts/dep_unlock.py")],
                   capture_output=True, text=True, timeout=300)
    try:
        _dep_out = json.loads((_dep.stdout or "").strip().splitlines()[-1])
    except Exception:
        _dep_out = {"error": (_dep.stdout or _dep.stderr or "")[-200:]}
    import sqlite3 as _sq
    _qdb = pathlib.Path.home() / ".hermes/state/queue.db"
    waiting = []
    if _qdb.exists():
        try:
            with _sq.connect(f"file:{_qdb}?mode=ro", uri=True, timeout=10) as _c:
                for (fn,) in _c.execute("SELECT filename FROM tickets WHERE status='대기' ORDER BY filename"):
                    p = ROOT / fn if "/" in fn else ROOT / "대기" / fn
                    if p.is_file():
                        waiting.append(p)
        except Exception:
            waiting = []
    today = datetime.date.today()
    titles, actions, ambiguous = {}, {"중복표시":0,"쪼개기후보":0,"재검토일":0}, []
    ages, loops = [], 0
    for p in waiting:
        m, txt = meta(p)
        tid = m.get("id", p.name)
        title = re.sub(r"\s+", "", m.get("title", "")).lower()
        if title and title in titles:
            if mark(p, txt, "[중복대표병합]", f"대표 {titles[title]} 에 병합 검토 (자동 취소 없음)"):
                actions["중복표시"] += 1
            ambiguous.append(f"{tid} 중복")
        elif title:
            titles[title] = tid
        try: rc = int(m.get("return_count") or 0)
        except ValueError: rc = 0
        if rc >= 3:
            loops += 1
            if mark(p, txt, "[쪼개기후보]", f"반납 {rc}회 — 작은 티켓으로 분리 검토"):
                actions["쪼개기후보"] += 1
        created = (m.get("created") or "")[:10]
        try: age = (today - datetime.date.fromisoformat(created)).days
        except ValueError: age = 0
        ages.append(age)
        if age >= 3:
            review = (today + datetime.timedelta(days=2)).isoformat()
            if mark(p, txt, "[재검토일]", f"{review} 총괄 재검토 (대기 {age}일)"):
                actions["재검토일"] += 1
            ambiguous.append(f"{tid} 오래된대기 {age}일")
    rec = {"schema_version": 2, "source": "auto_coord",
           "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
           "date": today.isoformat(), "waiting": len(waiting),
           "dep_unlock": {k: len(_dep_out.get(k) or []) if isinstance(_dep_out.get(k), list) else _dep_out.get(k)
                          for k in ("unlocked", "demoted_ready_false", "promoted_from_hold")},
           "interventions": sum(actions.values()), "actions": actions,
           "return_loops": loops,
           "avg_wait_age_days": round(sum(ages)/len(ages), 1) if ages else 0}
    METRICS.parent.mkdir(parents=True, exist_ok=True)
    with METRICS.open("a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False) + "\n")
    # 사건 기록: 정본 events.jsonl 에 조율 사건 기록
    try:
        with EVENTS.open("a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": time.strftime("%Y-%m-%d %H:%M:%S"),
                "source": "muse_4", "to": "all", "kind": "coord",
                "summary": f"자동조율: 대기 {len(waiting)} 개입 {rec['interventions']} 반납고리 {loops} 평균나이 {rec['avg_wait_age_days']}일"},
                ensure_ascii=False) + "\n")
    except OSError as _e:
        print(f"[silent-io] auto_coord events write failed: {_e}", file=sys.stderr)
    if ambiguous:
        msg = ("[muse_4 자동조율] 개입 %d건(중복표시 %d·쪼개기후보 %d·재검토일 %d), "
               "애매한 건 총괄 판단 필요: %s. 결정은 결정기록에 남겨주세요."
               % (rec["interventions"], actions["중복표시"], actions["쪼개기후보"],
                  actions["재검토일"], ", ".join(ambiguous[:8])))
        subprocess.run([sys.executable, str(pathlib.Path.home()/".hermes/scripts/team_bus.py"),
                        "send", "#총괄", msg, "--from", "muse_4"],
                       capture_output=True, timeout=60)
    print(json.dumps(rec, ensure_ascii=False))
if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
