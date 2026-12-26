#!/usr/bin/env python3
"""261222-SIMPL-D4-E1: 스킬 해시 매니페스트 diff 검사 (0토큰).
공유/스킬/스킬해시매니페스트.json 의 47개 겹침 스킬이 양쪽 정본
(~/.hermes/skills, 공유/스킬)에서 매니페스트 해시와 일치하는지 검사한다.
불일치 시 자동 동기화하지 않고 목록만 출력한다(총괄 선택 후 동기화).
사용: zero_skill_hash_diff.py [--apply] [--manifest 경로]  (apply여도 읽기 전용)
"""
import hashlib, json, os, sys
DEFAULT = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/스킬/스킬해시매니페스트.json"

def sha(p):
    try:
        return hashlib.sha256(open(p, "rb").read()).hexdigest()
    except OSError:
        return None

def main():
    mp = DEFAULT
    if "--manifest" in sys.argv:
        mp = sys.argv[sys.argv.index("--manifest") + 1]
    try:
        doc = json.load(open(mp, encoding="utf-8"))
    except Exception as e:
        print("SKILL_HASH_DIFF 매니페스트 읽기 실패 %s: %s" % (mp, e)); return 1
    skills = doc.get("skills", {})
    bad, warnings = [], []
    warn_local_drift = os.getenv("C2_SKILL_HASH_DRIFT_WARN_V1", "1") != "0"
    for name, ent in sorted(skills.items()):
        want = ent.get("sha256")
        hashes = {side: sha(ent.get(side, "")) for side in ("hermes_path", "shared_path")}
        for side, got in hashes.items():
            if got is None or got != want:
                message = "%s %s %s" % (name, side, "없음" if got is None else got[:8] + "!=" + str(want)[:8])
                if warn_local_drift and side == "hermes_path" and got is not None and hashes["shared_path"] == want:
                    warnings.append(message)
                else:
                    bad.append(message)
    if warnings:
        print("SKILL_HASH_DIFF WARN 로컬 사본 차이 %d건: %s" % (len(warnings), "; ".join(warnings[:10])))
    if bad:
        print("SKILL_HASH_DIFF 불일치 %d건/%d개: %s" % (len(bad), len(skills), "; ".join(bad[:10])))
        return 1
    if not warnings:
        print("SKILL_HASH_DIFF OK 겹침 %d개 양쪽 해시 매니페스트 일치" % len(skills))
    return 0

if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_skill_hash_diff', 1, True)
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
