#!/usr/bin/env python3
"""모듈 고정 검수: 전 앱 조립본==라이브인지 확인. 어긋나면 종료코드 1 (검수 실패).
라이브 직접수정 금지 — 조각(*_src/)만 수정 → build.py --write 조립 → 이 검수 통과."""
import subprocess, sys, pathlib
D=pathlib.Path.home()/".hermes/services/runtime/dashboard"
APPS=["study","music","collab","index","shift","invest","news","work","aptech","life","deck"]
USAGE="사용법: modular_freeze_check.py [앱이름 ...]  (인자 없음=전 앱, 앱이름은 study music collab index shift invest news work aptech life deck 중 선택, -h/--help=이 도움말)"
def main():
    args=sys.argv[1:]
    if args in (["-h"],["--help"]):
        print(USAGE); return 0
    unknown=[a for a in args if a not in APPS]
    if unknown:
        print("모르는 앱 이름:",", ".join(unknown),file=sys.stderr)
        print(USAGE,file=sys.stderr); return 2
    only=args or APPS
    bad=[]
    for a in only:
        src=D/f"{a}_src"
        build=src/"build.py"
        if not build.exists():
            alt=list(src.glob("build*.py")) if src.exists() else []
            if not alt: print(f"{a}: build 없음 SKIP"); continue
            build=alt[0]
        args=[sys.executable,str(build)] + ([] if a=="invest" else ["--check"])
        r=subprocess.run(args,capture_output=True,text=True,timeout=120,cwd=str(src))
        out=(r.stdout+r.stderr).strip().splitlines()
        tail=out[-1] if out else ""
        ok=r.returncode==0 and "match=False" not in tail and "DIFF" not in tail
        print(f"{a}: {'OK' if ok else 'FAIL'} rc={r.returncode} {tail[:160]}")
        if not ok: bad.append(a)
    if bad:
        print("모듈 고정 검수 실패:",",".join(bad),"— 라이브 직접수정 의심. 조각으로 동기화 후 재조립하라.")
        return 1
    print("모듈 고정 검수 통과:",",".join(only),"조립본==라이브")
    return 0
if __name__=="__main__":
    raise SystemExit(main())
