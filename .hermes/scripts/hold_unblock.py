#!/usr/bin/env python3
"""보류 해제 — dep_unlock 로 일원화 (2026-12-21 갈래B).

옛 구현은 선행 번호 정규식이 숫자 접미사만 읽어 261220-PAIN1 같은
선행을 못 봤고, 해제해도 ready=false 가 남아 대기에 죽은 티켓이 됐다.
이제 dep_unlock.py 한 곳이 대기 ready 정합 + 보류 승격(상한 가드)을 맡고,
이 파일은 기존 호출부(hq_check_all·zero_routines) 호환 껍데기다.
--apply 없으면 미리보기(dry-run), --json 이면 JSON 한 줄.
"""
import argparse, json, pathlib, subprocess, sys


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    script = pathlib.Path.home() / ".hermes/scripts/dep_unlock.py"
    cmd = [sys.executable, str(script)] + ([] if a.apply else ["--dry-run"])
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=300)
    try:
        d = json.loads((r.stdout or "").strip().splitlines()[-1])
    except Exception:
        d = {"error": (r.stdout or r.stderr or "")[-300:], "rc": r.returncode}
    released = list(d.get("promoted_from_hold") or [])
    kept = [{"file": x, "why": "대기 상한(45) 여유 없음"}
            for x in (d.get("promotable_kept_cap") or [])]
    out = {"apply": a.apply, "released": released, "kept": kept,
           "unlocked": d.get("unlocked") or [],
           "demoted_ready_false": d.get("demoted_ready_false") or [],
           "no_ticket_ref": []}
    if a.json:
        print(json.dumps(out, ensure_ascii=False))
    else:
        print("해제%s: %d건" % ("" if a.apply else "(미리보기)", len(released)))
        for n in released:
            print("  →", n)
        print("남김(상한): %d건" % len(kept))
    return 0 if r.returncode == 0 else r.returncode


if __name__ == "__main__":
    sys.exit(main())
