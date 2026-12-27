#!/usr/bin/env python3
"""queue_claim_display_check.py — 큐 '선점 표시' 무토큰 일일 점검 (261227-CLAIM-META1).

읽기 전용. 아무것도 옮기거나 지우지 않는다.
점검 4가지:
  1) 대기 티켓에 ready 표시(ready: true|false)가 다 있는가
  2) 진행중 티켓에 담당 표시(claimed_by 또는 leased_by)가 다 있는가
  3) 진행중 담당자가 workers_registry 에 등록된 이름인가(비인격 보유)
  4) 진행중 담당자의 프로세스가 살아 있는가(agent_state pid / state)
사용: python3 queue_claim_display_check.py [--root <큐루트>] [--json]
"""
import os, re, sys, json, glob, argparse

ROOT = os.path.expanduser("~/.hermes/local_queue/백로그_큐")
REG = os.path.expanduser("~/.hermes/state/workers_registry.json")
ASTATE = os.path.expanduser("~/.hermes/state/agent_state.json")


def fm(path):
    try:
        t = open(path, encoding="utf-8", errors="replace").read(6000)
    except Exception:
        return {}
    m = re.match(r"^---\n(.*?)\n---", t, re.S)
    d = {}
    if m:
        for ln in m.group(1).splitlines():
            if ":" in ln:
                k, v = ln.split(":", 1)
                d[k.strip()] = v.strip().strip('"').strip("'")
    return d


def registry_names():
    try:
        d = json.load(open(REG, encoding="utf-8"))
        return set((d.get("workers") or {}).keys())
    except Exception:
        return set()


def agent_states():
    try:
        d = json.load(open(ASTATE, encoding="utf-8"))
        return d.get("agents") or {}
    except Exception:
        return {}


def _fresh(ts, minutes=20):
    """agent_state updated_at 이 minutes 안이면 최근 활동으로 본다."""
    import datetime
    try:
        t = datetime.datetime.fromisoformat(str(ts)[:19])
        return (datetime.datetime.now() - t).total_seconds() <= minutes * 60
    except Exception:
        return False


def is_family(name, reg):
    """keyring_3_1 처럼 등록 이름 + _숫자 꼴의 가족 레인인가."""
    if not name or not reg:
        return False
    parts = name.split("_")
    for i in range(len(parts) - 1, 0, -1):
        base = "_".join(parts[:i])
        if base in reg and parts[i].isdigit():
            return True
    return False


def scan(root):
    reg = registry_names()
    st = agent_states()
    wait = sorted(glob.glob(os.path.join(root, "대기", "*.md")))
    prog = sorted(glob.glob(os.path.join(root, "진행중", "*.md")) +
                  glob.glob(os.path.join(root, "진행중", "*", "*.md")))
    out = {
        "대기": len(wait), "ready_없음": [], "진행중": len(prog),
        "담당_없음": [], "비인격": [], "미등록_가족레인": [],
        "프로세스_살아있음": 0, "프로세스_죽음": [],
        "판정": "정상",
    }
    for p in wait:
        d = fm(p)
        r = (d.get("ready") or "").strip().lower()
        if r not in ("true", "false"):
            out["ready_없음"].append(d.get("id") or os.path.basename(p))
    for p in prog:
        d = fm(p)
        tid = d.get("id") or os.path.basename(p)
        holder = (d.get("claimed_by") or d.get("leased_by") or "").strip()
        if not holder:
            out["담당_없음"].append(tid)
            continue
        if reg and holder not in reg:
            if is_family(holder, reg):
                out["미등록_가족레인"].append(f"{tid}:{holder}")
            else:
                out["비인격"].append(f"{tid}:{holder}")
        a = st.get(holder) or {}
        if a.get("state") == "working" and _fresh(a.get("updated_at")):
            out["프로세스_살아있음"] += 1
        else:
            out["프로세스_죽음"].append(f"{tid}:{holder}:{a.get('state', '상태없음')}")
    if out["ready_없음"] or out["담당_없음"] or out["비인격"]:
        out["판정"] = "막힘"
    elif out["프로세스_죽음"]:
        out["판정"] = "낡음"
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=ROOT)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    r = scan(a.root)
    if a.json:
        print(json.dumps(r, ensure_ascii=False))
        return 0
    print(f"[선점표시점검] 판정={r['판정']} · 대기 {r['대기']} ready없음 {len(r['ready_없음'])} · "
          f"진행중 {r['진행중']} 담당없음 {len(r['담당_없음'])} 비인격 {len(r['비인격'])} · "
          f"가족레인미등록 {len(r['미등록_가족레인'])} · "
          f"최근활동 {r['프로세스_살아있음']} 낡음 {len(r['프로세스_죽음'])}")
    for k in ("ready_없음", "담당_없음", "비인격", "미등록_가족레인", "프로세스_죽음"):
        if r[k]:
            print(f"  {k}: " + ", ".join(r[k][:8]) + (" …" if len(r[k]) > 8 else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
