#!/usr/bin/env python3
"""모듈 조각 담당 표시·겹침 막기 (무토큰).

조각을 고치기 전에 담당을 표시하고, 다른 사람이 같은 조각을 잡으면 막는다.
  modular_claim.py claim <앱> <조각상대경로> --who <이름> [--ticket <번호>] [--ttl-min 120]
  modular_claim.py release <앱> <조각상대경로> --who <이름>
  modular_claim.py list
  modular_claim.py check <앱> <조각상대경로>
표시는 modular_zero_status.json 에도 실려 대시보드·검수에서 보인다.
"""
import argparse, fcntl, json, os, pathlib, sys, time

HOME = pathlib.Path.home()
D = HOME / ".hermes/services/runtime/dashboard"
REG = pathlib.Path(os.environ.get("MODULAR_CLAIMS", HOME / ".hermes/modular_fragment_claims.json"))
LOCKF = REG.with_suffix(".lock")


def load():
    try:
        data = json.loads(REG.read_text(encoding="utf-8"))
    except Exception:
        data = {}
    if not isinstance(data, dict):
        return {}
    now = time.time()
    out = {}
    for k, v in data.items():
        if not isinstance(v, dict) or not v.get("owner"):
            continue
        exp = v.get("expires", 0)
        if isinstance(exp, bool) or not isinstance(exp, (int, float)):
            continue
        if exp > now:
            out[k] = v
    return out


def save(data):
    REG.parent.mkdir(parents=True, exist_ok=True)
    tmp = REG.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, REG)


def key(app, frag):
    frag = frag.replace("\\", "/").lstrip("/")
    # 앱_src/ 접두사를 줘도 받아준다
    prefix = f"{app}_src/"
    if frag.startswith(prefix):
        frag = frag[len(prefix):]
    return f"{app}:{frag}", frag


def main():
    ap = argparse.ArgumentParser(description="모듈 조각 담당 표시·겹침 막기")
    ap.add_argument("cmd", choices=["claim", "release", "list", "check"])
    ap.add_argument("app", nargs="?")
    ap.add_argument("frag", nargs="?")
    ap.add_argument("--who", default="")
    ap.add_argument("--ticket", default="")
    ap.add_argument("--ttl-min", type=int, default=120)
    a = ap.parse_args()

    LOCKF.parent.mkdir(parents=True, exist_ok=True)
    lock = open(LOCKF, "w")
    fcntl.flock(lock, fcntl.LOCK_EX)
    data = load()

    if a.cmd == "list":
        if not data:
            print("담당 표시 없음")
        for k in sorted(data):
            v = data[k]
            left = int((v["expires"] - time.time()) / 60)
            print(f"{k} 담당={v['owner']} 티켓={v.get('ticket','')} 남은시간={left}분")
        save(data)
        return 0

    if not a.app or not a.frag:
        print("앱과 조각 경로가 필요해요", file=sys.stderr)
        return 2
    k, frag = key(a.app, a.frag)

    if a.cmd == "check":
        v = data.get(k)
        print(f"{k} 담당={v['owner']} 티켓={v.get('ticket','')}" if v else f"{k} 담당 없음")
        return 0

    if not a.who:
        print("--who 이름이 필요해요", file=sys.stderr)
        return 2

    if a.cmd == "claim":
        if a.ttl_min <= 0:
            print("--ttl-min은 양수여야 해요", file=sys.stderr)
            return 2
        src = D / f"{a.app}_src" / frag
        if not os.environ.get("MODULAR_CLAIMS") and not src.exists():
            print(f"조각이 없어요: {src}", file=sys.stderr)
            return 2
        v = data.get(k)
        if v and v["owner"] != a.who:
            left = int((v["expires"] - time.time()) / 60)
            print(f"겹침 막힘: {k} 은 {v['owner']} 담당(티켓={v.get('ticket','')}, {left}분 남음)")
            return 1
        data[k] = {"owner": a.who, "ticket": a.ticket, "at": time.strftime("%F %T"),
                   "expires": time.time() + a.ttl_min * 60}
        save(data)
        print(f"담당 표시: {k} → {a.who} ({a.ttl_min}분)")
        return 0

    if a.cmd == "release":
        v = data.get(k)
        if v and v["owner"] != a.who:
            print(f"남의 담당이라 못 풀어요: {k} 담당={v['owner']}")
            return 1
        data.pop(k, None)
        save(data)
        print(f"담당 해제: {k}")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
