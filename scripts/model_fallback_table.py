#!/usr/bin/env python3
"""모델 자동감지 폴백 순서표 (261217-79). worker_status를 읽어 살아있는 담당 순서표를 만든다."""
import json, glob, os, sys
WS = os.path.expanduser("~/.hermes/worker_status")
DEAD = {"human", "blocked", "dead", "offline", "휴먼"}
def scan():
    rows = []
    for f in sorted(glob.glob(os.path.join(WS, "*.json"))):
        name = os.path.basename(f)[:-5]
        if name.startswith("_") or ".bak" in name:
            continue
        try:
            d = json.load(open(f))
        except Exception:
            rows.append((name, "읽기실패", ""))
            continue
        if not isinstance(d, dict):
            continue
        status = str(d.get("status") or d.get("state") or "미표시")
        model = str(d.get("model") or d.get("engine") or "")
        rows.append((name, status, model))
    return rows
def order(rows, simulate_dead=None):
    alive = [r for r in rows if r[1].lower() not in DEAD and r[0] != simulate_dead]
    dead = [r for r in rows if r not in alive]
    return alive, dead
if __name__ == "__main__":
    sim = sys.argv[sys.argv.index("--simulate-dead") + 1] if "--simulate-dead" in sys.argv else None
    rows = scan()
    alive, dead = order(rows, sim)
    print(f"전체 {len(rows)}명 · 살아있음 {len(alive)} · 제외 {len(dead)}")
    for i, (n, s, m) in enumerate(alive, 1):
        print(f"{i}. {n} ({s}) {m}".rstrip())
    if dead:
        print("제외:", ", ".join(f"{n}({s})" for n, s, m in dead))
    if sim:
        assert all(n != sim for n, s, m in alive), "죽은 모델이 순서표에 남음"
        print(f"폴백 확인: {sim} 빼고 다음 담당은 {alive[0][0] if alive else None}")
