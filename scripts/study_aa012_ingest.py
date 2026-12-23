#!/usr/bin/env python3
# AA012: NCS·법령 모의고사 PDF를 영역/단원별 문제 데이터로 변환 (원본은 NAS 안에만 둔다)
import sys
if sys.argv[1:] in (['-h'], ['--help']):
    print('사용법: study_aa012_ingest.py (인자 없음: PDF 변환 실행 / -h|--help: 이 도움말)')
    raise SystemExit(0)
if sys.argv[1:]:
    print('사용법: study_aa012_ingest.py (인자 없음: PDF 변환 실행 / -h|--help: 이 도움말)', file=sys.stderr)
    raise SystemExit(2)
import fitz, re, json, hashlib, os
SRC='/mnt/nas_10tb/시험자료/부교공 NCS 법령 자료/'
OUT='/mnt/nas_10tb/hermes/01_부산교통공사_운전직/'
AREAS=[(1,10,'의사소통능력'),(11,20,'수리능력'),(21,30,'문제해결능력'),(31,40,'자원관리능력'),(41,50,'정보능력')]
def area_of(n):
    # 261220-343: 번호가 글자·없음이어도 죽지 않게 기타로 본다
    # 261220-1437: 참값·소수는 문항번호로 인정하지 않는다
    if isinstance(n,bool) or isinstance(n,float):
        return '기타'
    if isinstance(n,str) and not (n.strip().isascii() and n.strip().lstrip('-').isdigit()):
        return '기타'
    try:
        n=int(n)
    except (TypeError,ValueError,OverflowError):
        return '기타'
    for a,b,name in AREAS:
        if a<=n<=b: return name
    return '기타'
def clean(s):
    s=str(s or '')
    s=re.sub(r'부산교통공사 ncs 동형 모의고사\s*부산교통공사 ncs\s*시즌\d\s*\d+쪽',' ',s)
    s=re.sub(r'부산교통공사 관계법령[^\n]*\d+쪽',' ',s)
    return re.sub(r'\s+',' ',s).strip()
def parse_ncs(fname,season):
    d=fitz.open(SRC+fname); txt='\n'.join(p.get_text() for p in d)
    parts=re.split(r'<제(\d+)회>',txt); items=[]
    for i in range(1,len(parts)-1,2):
        rnd=int(parts[i]); body=parts[i+1]
        # question starts: line beginning N. where N sequential-ish
        starts=[(m.start(),int(m.group(1))) for m in re.finditer(r'(?m)^\s*(\d{1,2})\.\s',body)]
        # keep first occurrence of each number in increasing order
        seq=[]; expect=1
        for pos,n in starts:
            if n==expect:
                seq.append((pos,n)); expect+=1
                if expect>50: break
        for idx,(pos,n) in enumerate(seq):
            end=seq[idx+1][0] if idx+1<len(seq) else len(body)
            chunk=body[pos:end]
            ans=re.findall(r'답:\s*([①②③④⑤])',chunk)
            choices=len(re.findall(r'[①②③④⑤]',chunk))
            stem=clean(re.sub(r'^\d{1,2}\.\s*','',chunk))[:2000]
            items.append({'id':f'ncs-s{season}-r{rnd}-q{n}','season':season,'round':rnd,'no':n,
                          'area':area_of(n),'q':stem,'answer':ans[-1] if ans else None,
                          'choice_marks':choices,'source':fname})
    return items
LAWS=[('철도안전법','1. 철도안전법'),('지방공기업법','2. 지방공기업법'),('도시철도법','3. 도시철도법'),
      ('철도사업법','4. 철도사업법'),('부산교통공사법','3. 도시철도법'),('궤도운송법','1. 철도안전법')]
def parse_law(fname,season):
    d=fitz.open(SRC+fname); txt='\n'.join(p.get_text() for p in d)
    parts=re.split(r'<제(\d+)회>|제(\d+)회정답및해설',txt); items=[]
    last={}
    for i in range(1,len(parts)-2,3):
        rnd=int(parts[i] or parts[i+1]); last[rnd]=i
    for rnd,i in sorted(last.items()):
        body=parts[i+2]
        # answer table appears before <제N회> in previous chunk; parse from parts[i-1] tail
        prev=parts[i-1] if i>=1 else ''
        answers={}
        head=body[:1200]
        toks=re.findall(r'[①②③④⑤]',head)
        # answer table: 10 answers appear before first question stem; take first 10 if table-like
        if len(toks)>=10 and re.match(r'\s*(?:\d+\s*|[①②③④⑤]\s*){15,}',body):
            for j,a in enumerate(toks[:10],1): answers[j]=a
        if not answers:
            mm=list(re.finditer(r'제%d회정답및해설'%rnd,prev)); mm=mm[-1] if mm else None
            if mm:
                toks=re.findall(r'[①②③④⑤]',prev[mm.end():mm.end()+400])
                for j,a in enumerate(toks[:10],1): answers[j]=a
        starts=[(mm.start(),int(mm.group(1))) for mm in re.finditer(r'(?m)^\s*(\d{1,2})\.\s',body)]
        seq=[]; expect=1
        for pos,n in starts:
            if n==expect:
                seq.append((pos,n)); expect+=1
                if expect>10: break
        for idx,(pos,n) in enumerate(seq):
            end=seq[idx+1][0] if idx+1<len(seq) else len(body)
            chunk=body[pos:end]
            unit='6. 숫자·함정 총정리'
            for kw,u in LAWS:
                if kw in chunk: unit=u; break
            stem=clean(re.sub(r'^\d{1,2}\.\s*','',chunk))[:2000]
            items.append({'id':f'law-s{season}-r{rnd}-q{n}','season':season,'round':rnd,'no':n,
                          'unit':unit,'q':stem,'answer':answers.get(n),
                          'choice_marks':len(re.findall(r'[①②③④⑤]',chunk)),'source':fname})
    return items
# 261220-343: 원본 PDF가 없거나 깨지면 traceback으로 죽거나 기존 결과를 덮지 말고 FAIL로 알린다
_errors=[]
def _safe_parse(fn,fname,season):
    try:
        return fn(fname,season)
    except Exception as e:
        _errors.append(fname+': '+type(e).__name__)
        return []
ncs_parts=[_safe_parse(parse_ncs,'[A4]부산교통공사 ncs 시즌1 정답해설 189p.pdf',1),_safe_parse(parse_ncs,'[A4]부산교통공사 ncs 시즌2 해설 정답 177p.pdf',2)]
law_parts=[_safe_parse(parse_law,'[A4컬러]부산교통공사 관계법령 시즌1 종합 359P.pdf',1),_safe_parse(parse_law,'[A4컬러]부산교통공사 관계법령 시즌2 종합 165P.pdf',2)]
ncs=ncs_parts[0]+ncs_parts[1]; law=law_parts[0]+law_parts[1]
def _reject_reason(parts,total,old_total):
    # 261220-1053: 한 시즌만 빈 결과거나 기존 절반 미만으로 급감하면 덮지 않는다
    if any(not part for part in parts): return '시즌별 변환 결과가 비었어요'
    if old_total and total*2<old_total: return '변환 결과가 기존 절반 미만으로 급감했어요'
    return ''
def _old_total(name):
    try:
        items=json.load(open(OUT+name,encoding='utf-8')).get('items')
        return len(items) if isinstance(items,list) else 0
    except Exception:
        return 0
if _errors:
    print(json.dumps({'ok':False,'why':'원본 PDF를 읽지 못해 기존 결과를 지키고 멈춰요','errors':_errors},ensure_ascii=False))
    raise SystemExit(1)
# 261220-435: PDF가 읽혀도 문항이 비면 빈 목록으로 기존 모의문제를 덮지 않는다
if not ncs or not law:
    print(json.dumps({'ok':False,'why':'변환된 문항이 비어 기존 결과를 지키고 멈춰요','ncs':len(ncs),'law':len(law)},ensure_ascii=False))
    raise SystemExit(1)
for _label,_parts,_total,_name in [('ncs',ncs_parts,len(ncs),'study_ncs_mock_questions.json'),('law',law_parts,len(law),'study_law_mock_questions.json')]:
    _why=_reject_reason(_parts,_total,_old_total(_name))
    if _why:
        print(json.dumps({'ok':False,'why':_why+' 기존 결과를 지키고 멈춰요','kind':_label,'new':_total,'old':_old_total(_name)},ensure_ascii=False))
        raise SystemExit(1)
def stats(items,key):
    from collections import Counter
    items=[x for x in items if isinstance(x,dict)] if isinstance(items,list) else []
    return {'total':len(items),'with_answer':sum(1 for x in items if x.get('answer')),
            'by_'+key:dict(Counter(str(x.get(key) or '기타') for x in items)),
            'dup_stems':len(items)-len({hashlib.md5(str(x.get('q') or '')[:120].encode()).hexdigest() for x in items})}
# dedup vs existing NCS modules text
exist=''
try:
    exist=open(OUT+'study_ncs_modules.json',encoding='utf-8').read()
except OSError: pass
overlap=sum(1 for x in ncs if x['q'][:40] and x['q'][:40] in exist)
report={'ncs':stats(ncs,'area'),'law':stats(law,'unit'),'ncs_overlap_existing_modules':overlap}
# 261220-922: 두 결과를 임시파일에 다 쓴 뒤에만 교체한다(중단 시 기존 파일 보존)
_pairs=[('study_ncs_mock_questions.json',ncs),('study_law_mock_questions.json',law)]
for name,items in _pairs:
    with open(OUT+name+'.tmp','w',encoding='utf-8') as f:
        json.dump({'schema':'aa012/v1','items':items},f,ensure_ascii=False)
for name,items in _pairs:
    os.replace(OUT+name+'.tmp',OUT+name)
    report[name]=os.path.getsize(OUT+name)
print(json.dumps(report,ensure_ascii=False,indent=1))
