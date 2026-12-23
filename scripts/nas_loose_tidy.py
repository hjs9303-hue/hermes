#!/usr/bin/env python3
"""NAS 루즈파일 정돈 (0토큰) - 261219-S18
기본은 미리보기. --apply 때만 04_에이전트_협업 루트의 *보고서.md를 03_보고서_리서치/로 이동.
삭제 없음, 시스템 파일(events.jsonl·*.lock·README·쪽지_확인.json 등)은 건드리지 않음, 이름 겹치면 건너뜀."""
import os,sys,shutil,json
ROOT="/mnt/nas_10tb/hermes/04_에이전트_협업"
DST=os.path.join(ROOT,"03_보고서_리서치")
KEEP={"00_README_에이전트_필독.md","README.md","_폴더지시.md","events.jsonl","다리_접근기록.jsonl","쪽지_확인.json"}
def main():
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    _args=sys.argv[1:]
    _usage="사용법: nas_loose_tidy.py [--apply]  (무인자=미리보기, --apply 단독=보고서 파일 이동)"
    if _args in (["-h"],["--help"]):
        print(_usage); return 0
    if _args not in ([],["--apply"]):
        print(_usage,file=sys.stderr); return 2
    apply=_args==["--apply"]
    moved=[]; skipped=[]
    for f in sorted(os.listdir(ROOT)):
        p=os.path.join(ROOT,f)
        if not os.path.isfile(p) or os.path.islink(p): continue
        if f in KEEP or f.endswith(".lock"): skipped.append(f); continue
        if f.endswith("보고서.md"):
            d=os.path.join(DST,f)
            if os.path.exists(d): skipped.append(f+" (이름 겹침)"); continue
            if apply: shutil.move(p,d)
            moved.append(f)
        else: skipped.append(f)
    print(json.dumps({"apply":apply,"moved_count":len(moved),"moved":moved,"kept":skipped},ensure_ascii=False,indent=1))
if __name__=="__main__": sys.exit(main())
