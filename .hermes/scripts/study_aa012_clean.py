#!/usr/bin/env python3
# AA012: 모의 문제 원자료(NCS 458·법령 589)에서 정답·보기 4개가 깨끗한 것만 골라
# 영역·단원별 풀이 데이터로 만든다. 겹치는 문제는 뺀다. 원본은 NAS 밖으로 내지 않는다.
import sys
if len(sys.argv)>1:
    print("사용법: study_aa012_clean.py (인자 없음)", file=sys.stderr if sys.argv[1:] not in (["-h"],["--help"]) else sys.stdout)
    raise SystemExit(0 if sys.argv[1:] in (["-h"],["--help"]) else 2)
import json, re, collections, os, math
BASE='/mnt/nas_10tb/hermes/01_부산교통공사_운전직/'
OUT='/home/fred9303/.hermes/services/runtime/dashboard/static/study_modules/data/study_mock_units.json'
def _safe_val(v):
    # 261220-1389: 무한값·NaN·목록·딕셔너리는 화면 자료에 넣지 않는다
    if isinstance(v,bool) or not isinstance(v,(str,int,float)):
        return ''
    if isinstance(v,float) and not math.isfinite(v):
        return ''
    return v


def clean(x):
    # 261220-170: 깨진 항목 모양은 전체를 죽이지 않고 그 항목만 건너뛴다
    if not isinstance(x,dict): return None,'bad_item'
    q=x.get('q')
    if not isinstance(q,str): return None,'bad_q'
    if x.get('answer') not in ('①','②','③','④'): return None,'no_answer'  # 261220-220: 빈 정답·①② 부분문자열 통과 방지
    pos=[]; start=0
    for m in '①②③④':
        i=q.find(m,start)
        if i<0: return None,'no_choice'
        pos.append(i); start=i+1
    stem=q[:pos[0]].strip()
    choices=[q[pos[i]+1:pos[i+1]].strip() for i in range(3)]
    tail=q[pos[3]+1:]
    cuts=[tail.find(t) for t in ('해설','답:','정답') if tail.find(t)>=0]
    cut=min(cuts) if cuts else len(tail)
    choices.append(tail[:cut].strip())
    expl=tail[cut:].strip() if cuts else ''
    if len(stem)<10: return None,'short_stem'
    if any(not c or len(c)>400 for c in choices): return None,'bad_choice'
    # 261220-1267: 같은 보기가 겹치면 정답이 하나로 정해지지 않고, 문제문에 정답이 드러나면 풀이가 되지 않는다
    if len(set(re.sub(r'\s+','',c) for c in choices)) != len(choices): return None,'dup_choice'
    if any(t in stem for t in ('답:','해설','정답')): return None,'spoiler'
    return {'q':stem,'choices':choices,'a':x['answer'],'why':expl},'ok'
def build(fn,key,subject,exist_fn):
    # 261220-378: 원본·기존 파일이 없거나 깨지면 traceback·빈 결과 덮기 대신 FAIL로 기존 결과를 지킨다
    try:
        with open(BASE+fn,encoding='utf-8') as f: doc=json.load(f)
        with open(BASE+exist_fn,encoding='utf-8') as f: exist=f.read()
    except Exception as e:
        print(json.dumps({'ok':False,'why':'원본을 읽지 못해 기존 결과를 지키고 멈춰요','file':fn,'error':type(e).__name__},ensure_ascii=False))
        raise SystemExit(1)
    items=doc.get('items') if isinstance(doc,dict) else None
    if not isinstance(items,list) or not items:
        print(json.dumps({'ok':False,'why':'원본 문제 목록이 비어 기존 결과를 지키고 멈춰요','file':fn},ensure_ascii=False))
        raise SystemExit(1)
    c=collections.Counter(); kept=[]; seen=set(); seen_id=set()
    for x in items:
        r,why=clean(x); c[why]+=1
        if not r: continue
        sig=re.sub(r'\s+','',r['q'])[:80]
        if sig in seen: c['dup_within']+=1; continue
        seen.add(sig)
        if r['q'][:40] in exist: c['overlap_existing']+=1; continue
        # 261220-1456: 같은 id·빈 id인 다른 문제가 겹친 화면 키로 나가지 않게 뒤 항목을 거른다
        _id=str(_safe_val(x.get('id',''))).strip()
        if not _id or _id in seen_id: c['dup_id']+=1; continue
        seen_id.add(_id)
        kept.append({'id':'aa012-'+_id,'subject':subject,'section':_safe_val(x.get(key,'')),
                     'q':r['q'],'choices':r['choices'],'a':r['a'],'why':r['why'],
                     'source':'시즌'+str(_safe_val(x.get('season','')))+' '+str(_safe_val(x.get('round','')))+'회 '+str(_safe_val(x.get('no','')))+'번'})
    return kept,{'total':len(items),'kept':len(kept),'reasons':dict(c),
                 'by_section':dict(collections.Counter(k['section'] for k in kept))}
ncs,nrep=build('study_ncs_mock_questions.json','area','ncs','study_ncs_modules.json')
law,lrep=build('study_law_mock_questions.json','unit','law','study_law_study.json')
# 261220-1042: 정제 결과가 비거나 기존의 절반 미만이면 기존 문항 파일을 덮지 않는다
_old={'ncs':0,'law':0}
try:
    with open(OUT,encoding='utf-8') as _f: _od=json.load(_f)
    if isinstance(_od,dict):
        for _k in _old: _old[_k]=len(_od.get(_k)) if isinstance(_od.get(_k),list) else 0
except Exception:
    pass
_new={'ncs':len(ncs),'law':len(law)}
if not _new['ncs'] or not _new['law'] or any(_old[_k] and _new[_k]*2<_old[_k] for _k in _old):
    print(json.dumps({'ok':False,'why':'정제 결과가 비거나 기존의 절반 미만이라 기존 문항을 지키고 멈춰요','old':_old,'new':_new},ensure_ascii=False))
    raise SystemExit(1)
data={'schema':'aa012/mock-units/v1','ncs':ncs,'law':law,'report':{'ncs':nrep,'law':lrep}}
with open(OUT+'.tmp','w',encoding='utf-8') as f: json.dump(data,f,ensure_ascii=False)
os.replace(OUT+'.tmp',OUT)
print(json.dumps({'out':OUT,'bytes':os.path.getsize(OUT),'ncs':nrep,'law':lrep},ensure_ascii=False,indent=1))
