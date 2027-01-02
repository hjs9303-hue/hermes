#!/usr/bin/env python3
"""두 상태 전환 (2026-12-22 B갈래): 보류 폴더 티켓을 대기(막힘)으로 옮긴다.
status="대기", ready="false", blocked_reason 유지(없으면 hold_reason/사유미기록으로 채움).
삭제 없음: 원본 백업 후 이동. 기본 dry-run, --apply 로 실행.
2026-12-25 면역(ERR-20261224-06): 대기 같은 이름 충돌 시 보류 사본을 방치하지 않고
보류_중복정리로 격리한다(방치하면 zero_hold_reentry_check 재유입 1건으로 영구 잡힌다).
"""
import argparse, collections, datetime, json, os, pathlib, re, shutil, sys

DEFAULT_ROOT = pathlib.Path.home() / ".hermes/local_queue/백로그_큐"
ROOT = DEFAULT_ROOT
WAIT, HOLD = ROOT/"대기", ROOT/"보류"

def fm(t):
    d={}
    m=re.match(r'^---\n(.*?)\n---',t,re.S)
    if m:
        for line in m.group(1).splitlines():
            if ':' in line:
                k,v=line.split(':',1); d.setdefault(k.strip(),v.strip().strip('"\''))
    return d
def set_fm(t,k,v):
    v=str(v).replace('"','\\"')
    if re.search(rf'(?m)^{k}:',t): return re.sub(rf'(?m)^{k}:.*$',f'{k}: "{v}"',t,count=1)
    return t.replace('---\n',f'---\n{k}: "{v}"\n',1) if t.startswith('---\n') else f'---\n{k}: "{v}"\n---\n'+t
def category(d, now):
    br=d.get('blocked_reason',''); hr=d.get('hold_reason','')
    if hr=='대기상한_자동' or d.get('cap_hold_count') or br.startswith('대기상한'): return '상한밀림'
    if '시험 뒤' in br or (d.get('resume_after','')>='2027'): return '기한대기(시험)'
    if br.startswith('사유 미기록'): return '사유미기록'
    if '결정 필요' in br or '반납' in br or '자동 격리' in br or 'quota' in br: return '사람결정/반납'
    if '선작업' in br: return '선작업대기'
    if '선행' in br or '선행' in hr or (str(d.get('waiting_for') or '').strip().strip('"') not in ('', '[]', 'null', 'None')) or (str(d.get('depends_on') or '').strip().strip('"') not in ('', '[]', 'null', 'None')): return '선행미완'
    ra = d.get('resume_after', '')
    if str(ra or '').strip():
        from ticket_bug_scan import resume_due_now
        if not resume_due_now(ra, now):
            return '기한대기(미래)'
    if not br and not hr: return '사유없음'
    return '기타사유'
def main():
    global ROOT, WAIT, HOLD
    ap=argparse.ArgumentParser(description='보류→대기(막힘) 두 상태 전환')
    ap.add_argument('--apply',action='store_true')
    ap.add_argument('--root',default=None,help='큐 루트(기본 ~/.hermes/local_queue/백로그_큐, 시험용)')
    a=ap.parse_args(); custom=bool(a.root)
    ROOT=pathlib.Path(a.root).expanduser() if custom else DEFAULT_ROOT
    WAIT, HOLD = ROOT/"대기", ROOT/"보류"
    now=datetime.datetime.now()
    files=sorted(HOLD.glob('*.md'))
    for _sub in ("선행대기","입구우회","반복반납_격리"):  # 2026-12-24 구조개선1: 하위폴더 잔여까지(반복반납_격리 포함: 두상태 정책)
        if (HOLD/_sub).is_dir(): files+=sorted((HOLD/_sub).glob('*.md'))
    cats=collections.Counter(); moved=[]; skipped=[]; collided=[]; dep_wait_kept=[]
    bak=ROOT/'_티켓백업'/('2state_'+now.strftime('%Y%m%d_%H%M%S'))
    dup_dir=ROOT/'보류_중복정리'
    for p in files:
        t=p.read_text(encoding='utf-8',errors='ignore'); d=fm(t); cat=category(d,now); cats[cat]+=1
        # 261228 SLOT3 4칸 단순화: 선행대기 주차(hold_kind: dep_wait)는 선행이 완료(rc=0)될 때까지 보류/선행대기/ 에 둔다.
        #   (두상태전환 B갈래가 매번 대기로 끌어내려 4칸이 무너지던 것 차단 · 롤백: HOLD_DRAIN_SKIP_DEP_WAIT_V1=0)
        if str(d.get('hold_kind') or '').strip() == 'dep_wait' and os.getenv('HOLD_DRAIN_SKIP_DEP_WAIT_V1', '1') != '0':
            dep_wait_kept.append({'id': d.get('id',''), 'file': p.name})
            continue
        if d.get('hold_reason', '').startswith('결정대기 72h 초과'):
            continue
        dst=WAIT/p.name
        if dst.exists():
            # 2026-12-25: 대기 정본과 같은 이름 충돌 → 보류 사본을 제자리에 두면
            # zero_hold_reentry_check 가 재유입으로 잡는다(실측 23:43·23:57). 중복정리로 격리.
            if a.apply:
                dup_dir.mkdir(parents=True,exist_ok=True)
                bak.mkdir(parents=True,exist_ok=True); shutil.copy2(p,bak/(p.parent.name+"_"+p.name))
                dname=dup_dir/p.name
                if dname.exists(): dname=dup_dir/(p.stem+'.'+now.strftime('%H%M%S')+p.suffix)
                note=(f"\n\n## 두 상태 중복 정리 ({now:%Y-%m-%d %H:%M})\n"
                      f"- 대기 정본 `{dst.name}` 과 이름 충돌 → 보류 사본을 보류_중복정리로 격리(백업 {bak.name})\n")
                tmp=dup_dir/('.2state_dup_'+p.name); tmp.write_text(t+note,encoding='utf-8'); tmp.rename(dname); p.unlink()
                if not custom:
                    try:
                        sys.path.insert(0,str(pathlib.Path.home()/".hermes/scripts")); import queue_db as _qdb
                        _old="보류/"+(p.name if p.parent==HOLD else p.parent.name+"/"+p.name)
                        _qdb.remove(_old)
                    except Exception: pass
            collided.append({'id':d.get('id',''),'cat':cat,'file':p.name})
            continue
        br=d.get('blocked_reason') or d.get('hold_reason') or '사유 미기록 — 총괄팀 확인 필요'
        if a.apply:
            bak.mkdir(parents=True,exist_ok=True); shutil.copy2(p,bak/(p.parent.name+"_"+p.name))
            t=set_fm(t,'status','대기'); t=set_fm(t,'ready','false'); t=set_fm(t,'blocked_reason',br)
            # 261224 ORG-STOP-PINGPONG: 자동 decision_owner/resume_after(+1일) 기본값 주입 폐지(무한 연기·00:00 스파이크 원인)
            t+=f"\n- {now:%Y-%m-%d %H:%M} 두상태전환(B갈래): 보류→대기(막힘) ready=false blocked_reason 유지 [{cat}]\n"
            tmp=WAIT/('.2state_'+p.name); tmp.write_text(t,encoding='utf-8'); tmp.rename(dst); p.unlink()
            if not custom:
                try:  # queue.db 거울 즉시 맞춤(옛 보류 행 제거+대기 행)
                    sys.path.insert(0,str(pathlib.Path.home()/".hermes/scripts")); import queue_db as _qdb
                    _old="보류/"+(p.name if p.parent==HOLD else p.parent.name+"/"+p.name)
                    _qdb.remove(_old); _qdb.mirror("대기/"+dst.name,_qdb.parse_meta(dst),folder="대기",holder="")
                except Exception: pass
        moved.append({'id':d.get('id',''),'cat':cat,'file':p.name})
    print(json.dumps({'dry_run':not a.apply,'total':len(files),'moved':len(moved),
      'skipped_collision':skipped,'archived_collision':collided,'categories':dict(cats),
      'dep_wait_kept':len(dep_wait_kept),'dep_wait_kept_ids':[x.get('id') for x in dep_wait_kept[:40]],
      'backup':str(bak) if a.apply else ''},ensure_ascii=False))
if __name__=='__main__': main()
