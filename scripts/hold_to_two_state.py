#!/usr/bin/env python3
"""두 상태 전환 (2026-12-22 B갈래): 보류 폴더 티켓을 대기(막힘)으로 옮긴다.
status="대기", ready="false", blocked_reason 유지(없으면 hold_reason/사유미기록으로 채움).
삭제 없음: 원본 백업 후 이동. 기본 dry-run, --apply 로 실행."""
import argparse, collections, datetime, json, pathlib, re, shutil, sys
ROOT = pathlib.Path.home() / ".hermes/local_queue/백로그_큐"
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
    if '선행' in br or '선행' in hr or d.get('waiting_for') or d.get('depends_on'): return '선행미완'
    ra=d.get('resume_after','')
    if ra and ra[:10]>now.date().isoformat(): return '기한대기(미래)'
    if not br and not hr: return '사유없음'
    return '기타사유'
def main():
    ap=argparse.ArgumentParser(description='보류→대기(막힘) 두 상태 전환'); ap.add_argument('--apply',action='store_true')
    a=ap.parse_args(); now=datetime.datetime.now()
    files=sorted(HOLD.glob('*.md')); cats=collections.Counter(); moved=[]; skipped=[]
    bak=ROOT/'_티켓백업'/('2state_'+now.strftime('%Y%m%d_%H%M%S'))
    for p in files:
        t=p.read_text(encoding='utf-8',errors='ignore'); d=fm(t); cat=category(d,now); cats[cat]+=1
        dst=WAIT/p.name
        if dst.exists(): skipped.append(p.name); continue
        br=d.get('blocked_reason') or d.get('hold_reason') or '사유 미기록 — 총괄팀 확인 필요'
        if a.apply:
            bak.mkdir(parents=True,exist_ok=True); shutil.copy2(p,bak/p.name)
            t=set_fm(t,'status','대기'); t=set_fm(t,'ready','false'); t=set_fm(t,'blocked_reason',br)
            if not d.get('decision_owner'): t=set_fm(t,'decision_owner','총괄팀')
            if not d.get('resume_after'): t=set_fm(t,'resume_after',(now+datetime.timedelta(days=1)).date().isoformat())
            t+=f"\n- {now:%Y-%m-%d %H:%M} 두상태전환(B갈래): 보류→대기(막힘) ready=false blocked_reason 유지 [{cat}]\n"
            tmp=WAIT/('.2state_'+p.name); tmp.write_text(t,encoding='utf-8'); tmp.rename(dst); p.unlink()
        moved.append({'id':d.get('id',''),'cat':cat,'file':p.name})
    print(json.dumps({'dry_run':not a.apply,'total':len(files),'moved':len(moved),
      'skipped_collision':skipped,'categories':dict(cats),'backup':str(bak) if a.apply else ''},ensure_ascii=False))
if __name__=='__main__': main()
