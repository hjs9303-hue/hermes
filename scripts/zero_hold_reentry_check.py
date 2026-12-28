#!/usr/bin/env python3
"""보류 재유입 감지 (두 상태 검수 패턴, 2026-12-22 B갈래).
실패 조건: 보류 폴더에 티켓 존재 / 대기인데 status=보류 / ready=false인데 막힘 이유 없음.
사용: zero_hold_reentry_check.py [--root 큐루트] [--selftest]"""
import argparse, glob, os, re, sys, tempfile, pathlib
def fm(t):
    d={}; pos=0
    for _ in range(4):
        if not t[pos:].startswith('---'): break
        end=t.find('\n---',pos+3)
        if end<0: break
        for line in t[pos+3:end].splitlines():
            m=re.match(r'^([A-Za-z_][\w-]*)\s*:\s*"?([^"\n]*)"?\s*$',line)
            if m and m.group(1) not in d: d[m.group(1)]=m.group(2).strip()
        pos=end+4
        while pos<len(t) and t[pos] in '\r\n': pos+=1
    return d
def check(root):
    # HOLD_REENTRY_NOT_READY_V1: 12-25 다른 큐 검사기 7종과 같이 not_ready_reason 도 차단 사유로 인정. 0이면 기존 동작 그대로.
    _not_ready_v1 = os.getenv('HOLD_REENTRY_NOT_READY_V1', '1') != '0'
    # 2026-12-24 구조개선1: 아카이브 보관함(_*, archive, 아카이브*)은 재유입이 아니다
    # 261228 SLOT3 4칸 단순화: 보류/선행대기/(hold_kind: dep_wait) 는 선행 미완료 주차장 — 재유입이 아니다(롤백: HOLD_REENTRY_ALLOW_DEP_WAIT_V1=0)
    _allow_depw = os.getenv('HOLD_REENTRY_ALLOW_DEP_WAIT_V1', '1') != '0'
    hold=[x for x in glob.glob(os.path.join(root,'보류','**','*.md'), recursive=True)
          if not any(seg.startswith('_') or seg in ('archive',) or seg.startswith('아카이브')
                     or (_allow_depw and seg == '선행대기')
                     for seg in os.path.relpath(x, os.path.join(root,'보류')).split(os.sep)[:-1])]
    bad_status=[]; no_reason=[]; ready_true_blocked=0; blocked=0; ready=0
    for p in glob.glob(os.path.join(root,'대기','*.md')):
        d=fm(open(p,encoding='utf-8',errors='ignore').read(8000))
        if d.get('status')=='보류': bad_status.append(os.path.basename(p))
        if str(d.get('ready','')).lower()=='false':
            blocked+=1
            if not (d.get('blocked_reason') or d.get('hold_reason') or (_not_ready_v1 and str(d.get('not_ready_reason') or '').strip())): no_reason.append(os.path.basename(p))
        else:
            ready+=1
            br=d.get('blocked_reason','')
            if br and not br.startswith('대기상한_자동'): ready_true_blocked+=1
    ok=not hold and not bad_status and not no_reason
    print(f"hold_reentry={len(hold)} waiting_ready={ready} waiting_blocked={blocked} "
          f"status_hold_in_wait={len(bad_status)} blocked_no_reason={len(no_reason)} ready_with_reason={ready_true_blocked}")
    for x in hold[:10]: print(' 보류잔류:',os.path.basename(x))
    for x in no_reason[:10]: print(' 이유없음:',x)
    return 0 if ok else 1
def selftest():
    with tempfile.TemporaryDirectory() as td:
        for s in ('대기','보류'): os.makedirs(os.path.join(td,s))
        pathlib.Path(td,'대기','a.md').write_text('---\nid: "1"\nstatus: "대기"\nready: "false"\nblocked_reason: "선행대기"\n---\n본문\n')
        assert check(td)==0
        pathlib.Path(td,'보류','b.md').write_text('---\nid: "2"\n---\n본문\n')
        assert check(td)==1
        os.remove(os.path.join(td,'보류','b.md'))
        pathlib.Path(td,'대기','c.md').write_text('---\nid: "3"\nstatus: "대기"\nready: "false"\n---\n본문\n')
        assert check(td)==1
    print('selftest 3/3'); return 0
if __name__=='__main__':
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_hold_reentry_check', 1, True)
    ap=argparse.ArgumentParser(description='보류 재유입 감지'); ap.add_argument('--root',default=os.path.expanduser('~/.hermes/local_queue/백로그_큐')); ap.add_argument('--selftest',action='store_true')
    a=ap.parse_args(); sys.exit(selftest() if a.selftest else check(a.root))
