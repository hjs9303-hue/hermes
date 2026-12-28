"""Offline candidate. Input snapshots only. No traversal, claim or registry writes.
Host owns receipt authentication, current generation, nofollow, destination CAS.
Run python3 -B map5_gap_scanner_v2.py to test. No ENV defaults to SKIP.
"""
import hashlib, json, unicodedata
from collections import Counter
import os
import re
def scan(catalog, current, receipts, *, now, enabled, verify=None):
    """Pure if verify is pure. Trusted caller supplies exact current path context."""
    if enabled != '1' or os.getenv('MAP5_GAP_SCANNER_V1')=='0':
        return {'ok': False, 'state': 'SKIP'}
    shelves = ('01_research','02_code','03_counterexample','04_dependency','05_performance')
    kinds = ('actual','performance','regression','rollback','dependency')
    def sha(s):
        return type(s) is str and re.fullmatch('[a-f0-9]{64}', s)
    def ident(s):
        return type(s) is str and re.fullmatch('[A-Za-z0-9_-]{1,100}', s)
    def valid(r, ctx, path, kind):
        if not callable(verify) or type(r) is not dict or not r:
            return 'UNKNOWN'
        if not (type(ctx) is dict and sha(ctx.get('sha')) and ident(ctx.get('attempt'))
                and type(ctx.get('gen')) is int and ctx['gen'] > 0):
            return 'UNKNOWN'
        if not (r.get('path') == path and r.get('kind') == kind and sha(r.get('sha'))
                and ident(r.get('attempt')) and type(r.get('gen')) is int
                and ident(r.get('id')) and ident(r.get('worker')) and ident(r.get('verifier'))
                and r['worker'] != r['verifier'] and type(r.get('at')) is int
                and 0 < r['at'] <= now and type(r.get('expires')) is int
                and r['expires'] > r['at'] and verify(path, kind, r, ctx) is True):
            return 'UNVERIFIED'
        if now >= r['expires'] or any(r[k] != ctx[k] for k in ('sha','gen','attempt')):
            return 'STALE'
        if type(r.get('rc')) is not int or r.get('verified') is not True:
            return 'UNVERIFIED'
        if r['rc'] != 0:
            return 'FAILED'
        if kind == 'performance':
            a,b = r.get('before'),r.get('after')
            if not (type(a) is int and type(b) is int and min(a,b)>=0
                    and ident(r.get('unit')) and r.get('direction') in ('up','down')):
                return 'UNKNOWN'
            if not (b>a if r['direction']=='up' else b<a):
                return 'NO_GAIN'
        elif r.get('observed') is not True:
            return 'UNKNOWN'
        return 'PROVEN'
    try:
        entries = catalog['entries']
        if not (catalog['schema']=='CENTRAL_LIBRARY_CATALOG_V1' and type(entries) is dict
                and 0<len(entries)<=10000 and type(now) is int and now>0
                and type(current) is dict and type(receipts) is dict
                and set(current)<=set(entries) and set(receipts)<=set(entries)):
            raise ValueError
        rows, used, names = [], set(), set()
        counts=Counter(dict.fromkeys(('skipped','unknown','large','medium','lines_unknown',
                                      'index_missing','index_stale','index_unknown'),0))
        groups=Counter()
        top=[]
        aliases=Counter(unicodedata.normalize('NFC',p).casefold() for p in entries)
        for path,meta in sorted(entries.items()):
            norm=unicodedata.normalize('NFC',path)
            if (len(path)>240 or aliases[norm.casefold()]!=1
                    or not re.fullmatch(r'(scripts|tools|state)/[A-Za-z0-9_가-힣-][A-Za-z0-9_.가-힣 -]*(/[A-Za-z0-9_가-힣-][A-Za-z0-9_.가-힣 -]*)*',norm)
                    or any(x.endswith(('.', ' ')) for x in norm.split('/'))
                    or re.search(r'(?i)(^|/)(nas|mnt|private|backup|secrets?|credentials?|auth)([._/-]|$)',norm)
                    or type(meta) is not dict or meta.get('name')!=path.split('/')[-1]
                    or meta.get('map_shelf') not in shelves):
                counts['skipped']+=1
                continue
            shelf=meta['map_shelf']
            groups[shelf]+=1
            pid=hashlib.sha256(path.encode()).hexdigest()
            bucket=receipts.get(path,{})
            if type(bucket) is not dict or not set(bucket)<=set(kinds):
                raise ValueError
            ctx=current.get(path)
            flags=[]
            def flag(key,label):
                flags.append(label)
                counts[key]+=1
            if meta.get('status') not in ('live','orphan','legacy'):
                flag('unknown','상태 미확인')
            lines=meta.get('lines')
            if type(lines) is not int or lines<0:
                flag('lines_unknown','줄수 미확인')
            elif lines>300:
                flag('large',f'{lines}줄 검토 권장')
            elif lines>150:
                flag('medium','150줄 초과 참고')
            # Only the host may supply independent full-file and indexed hashes.
            idx=ctx.get('index_sha') if type(ctx) is dict else None
            if idx is None:
                flag('index_missing','색인 증거 없음')
            elif not sha(idx) or not sha(ctx.get('sha')):
                flag('index_unknown','색인 미확인')
            elif idx!=ctx['sha']:
                flag('index_stale','색인 불일치')
            states=[]
            for kind,label in zip(kinds,('실행','성과','회귀','롤백','의존')):
                r=bucket.get(kind)
                state=valid(r,ctx,path,kind)
                if state=='PROVEN':
                    if r['id'] in used:
                        raise ValueError
                    used.add(r['id'])
                else:
                    if r is None:
                        counts[kind+'_missing']+=1
                    flag(kind+'_gap',label+(' 영수증 없음' if r is None else ' '+state))
                counts[state]+=1
                states.append(state)
            rows.append((pid,shelf,*states))
            if flags:
                priority=(4*('FAILED' in states)+3*('STALE' in states or '색인 불일치' in flags)
                          +2*('UNVERIFIED' in states)+int(type(lines) is int and lines>300))
                top.append((-priority,-len(flags),pid,shelf,' · '.join(flags)))
        empty=[s[:2] for s in shelves if not groups[s]]
        out=['# 5지도 증거 점검 · 읽기 전용',
             f"전체 {len(entries)} · 분석 {len(rows)} · 제외/미확인 {counts['skipped']} · 빈 서가(분석 대상 기준) {len(empty)}",
             ' / '.join(f'{s[:2]} {groups[s]}건' for s in shelves),
             f"상태 미확인 {counts['unknown']} · 151~300줄 {counts['medium']} · 300줄 초과 {counts['large']} · 줄수 미확인 {counts['lines_unknown']}",
             f"색인 증거 없음 {counts['index_missing']} · 불일치 {counts['index_stale']} · 미확인 {counts['index_unknown']}",
             '증거 판정 수 '+ ' / '.join(f'{s} {counts[s]}' for s in ('PROVEN','UNKNOWN','UNVERIFIED','STALE','FAILED','NO_GAIN')),
             '미입증 건수 (괄호 안은 영수증 누락)',
             ' / '.join(f"{label} {counts[k+'_gap']}({counts[k+'_missing']})" for k,label in zip(kinds,('실행','성과','회귀','롤백','의존'))),
             '## 우선 검토 Top 10 · 실패, 만료, 검증 불명, 크기 순',
             'library_catalog_v1.json → entries 키의 UTF-8 SHA256 · 분할/보관 자동 실행 없음']
        for _,__,pid,shelf,reason in sorted(top)[:10]:
            out.append(f'- {shelf[:2]} `{pid}` {reason}')
        return dict(ok=True,state='SCANNED',rows=rows,counts=dict(counts),empty=empty,
                    markdown='\n\n'.join(out)+'\n')
    except Exception:
        return {'ok':False,'state':'WAIT'}
def fingerprint(catalog,current,receipts,now):
    raw=json.dumps([catalog,current,receipts,now],sort_keys=True,allow_nan=False,
                   separators=(',',':')).encode()
    return hashlib.sha256(raw).hexdigest()
def publish(catalog,current=None,receipts=None,*,now=None,verify=None,commit=None,expected=None,snapshot=None):
    """Host pins snapshot, source freshness, trusted verifier and official lock.
    commit must CAS snapshot AND prior destination atomically, nofollow, no partial writes.
    This function never consumes a prebuilt result. No persistence by default.
    """
    try:
        if (os.getenv('MAP5_GAP_SCANNER_V1')!='1' or not callable(commit)
                or not callable(verify) or 'state' in catalog or 'rows' in catalog
                or not re.fullmatch('[a-f0-9]{64}|MISSING',expected)
                or snapshot!=fingerprint(catalog,current,receipts,now)):
            return False
        result=scan(catalog,current,receipts,now=now,enabled='1',verify=verify)
        if (not result['ok'] or not result['rows'] or result['counts'].get('skipped')
                or snapshot!=fingerprint(catalog,current,receipts,now)
                or os.getenv('MAP5_GAP_SCANNER_V1')!='1'):
            return False
        data=(result['markdown']+'\n입력 SHA256 '+snapshot+'\n').encode()
        return len(data)<=16384 and commit('state/map5_gaps_current.md',expected,snapshot,data) is True
    except Exception:
        return False
if __name__=='__main__':
    import unittest
    from unittest.mock import patch
    class Tests(unittest.TestCase):
        def setUp(self):
            env=patch.dict(os.environ,MAP5_GAP_SCANNER_V1='1')
            env.start()
            self.addCleanup(env.stop)
            self.p='scripts/zero_routines.py'
            self.meta=dict(name='zero_routines.py',domain='ops',map_shelf='04_dependency',
                           role='monolith',size_kb=20.6,lines=437,status='live')
            self.cat=dict(schema='CENTRAL_LIBRARY_CATALOG_V1',entries={self.p:self.meta})
            self.ctx=dict(sha='a'*64,attempt='A',gen=2)
            self.r=dict(self.ctx,path=self.p,kind='actual',id='R',worker='a',verifier='b',
                        at=90,expires=110,rc=0,verified=True,observed=True)
            self.opts=dict(enabled='1',now=100,verify=lambda *args:True)
        def gate(self):
            return scan(self.cat,{self.p:self.ctx},{self.p:{self.r['kind']:self.r}},**self.opts)
        def test_good(self):
            self.assertEqual(self.gate()['rows'][0][2:],('PROVEN',)+('UNKNOWN',)*4)
        def test_perf(self):
            self.r.update(kind='performance',before=10,after=0,direction='down',unit='ms')
            self.assertEqual(self.gate()['rows'][0][3],'PROVEN')
            self.r['after']=10
            self.assertEqual(self.gate()['rows'][0][3],'NO_GAIN')
            self.r['after']=False
            self.assertEqual(self.gate()['rows'][0][3],'UNKNOWN')
        def test_other(self):
            for i,k in enumerate(('regression','rollback','dependency'),4):
                self.r['kind']=k
                self.assertEqual(self.gate()['rows'][0][i],'PROVEN')
        def test_off(self):
            self.opts['enabled']='0'
            self.assertEqual(self.gate(),dict(ok=False,state='SKIP'))
        def test_untrusted(self):
            self.opts['verify']=lambda *a:1
            self.assertEqual(self.gate()['rows'][0][2],'UNVERIFIED')
        def test_empty(self):
            self.cat['entries'].clear()
            self.assertFalse(self.gate()['ok'])
        def test_missing(self):
            self.assertEqual(scan(self.cat,{},{},**self.opts)['rows'][0][2:],('UNKNOWN',)*5)
        def test_paths(self):
            self.cat['entries']['tools/zero_routines.py']=self.meta
            rows=self.gate()['rows']
            self.assertNotEqual(rows[0][0],rows[1][0])
            self.cat['entries']['../zero_routines.py']=self.meta
            self.assertEqual(self.gate()['counts']['skipped'],1)
        def test_hangul(self):
            self.cat['entries']['scripts/분류도구.py']=dict(self.meta,name='분류도구.py')
            self.assertEqual(len(self.gate()['rows']),2)
        def test_empty_shelves(self):
            self.assertEqual(self.gate()['empty'],['01','02','03','05'])
        def test_size(self):
            self.assertIn('437줄',self.gate()['markdown'])
            self.meta['lines']=4
            self.assertNotIn('437줄',self.gate()['markdown'])
            self.assertEqual(self.gate()['counts']['large'],0)
        def test_index(self):
            self.assertEqual(self.gate()['counts']['index_missing'],1)
            self.ctx['index_sha']='b'*64
            self.assertEqual(self.gate()['counts']['index_stale'],1)
            self.ctx['index_sha']='?'
            self.assertEqual(self.gate()['counts']['index_unknown'],1)
        def test_limit(self):
            for n in range(670):
                self.cat['entries'][f'scripts/{n}.py']=dict(self.meta,name=f'{n}.py')
            view=self.gate()['markdown']
            self.assertEqual(view.count('\n\n- '),10)
            self.assertLess(len(view.encode()),16384)
        def test_no_adapter(self):
            self.opts['verify']=None
            self.assertEqual(self.gate()['rows'][0][2],'UNKNOWN')
        def test_privacy(self):
            self.cat['entries']['scripts/nas/private.py']=dict(self.meta,name='private.py')
            self.assertNotIn('private',self.gate()['markdown'])
            self.assertEqual(self.gate()['counts']['skipped'],1)
        def pub(self, mode='1', change=None):
            self.calls=[]
            current={self.p:self.ctx}
            receipts={self.p:{'actual':self.r}}
            snap=fingerprint(self.cat,current,receipts,100)
            if change=='drift':
                self.meta['lines']=4
            def sink(*args):
                self.calls.append(args)
                return change!='conflict'
            with patch.dict(os.environ,MAP5_GAP_SCANNER_V1=mode):
                return publish(self.cat,current,receipts,now=100,verify=self.opts['verify'],
                               commit=sink,expected='MISSING',snapshot=snap)
        def test_env_stop(self):
            with patch.dict(os.environ,MAP5_GAP_SCANNER_V1='0'):
                self.assertEqual(self.gate()['state'],'SKIP')
        def test_no_verifier_publish(self):
            self.opts['verify']=None
            self.assertFalse(self.pub())
            self.assertFalse(self.calls)
        def test_sink(self):
            self.assertTrue(self.pub())
            self.assertEqual(self.calls[0][0],'state/map5_gaps_current.md')
            self.assertFalse(self.pub('0'))
            self.assertFalse(self.calls)
        def test_forged(self):
            self.cat={'state':'SCANNED','ok':True,'rows':[['PROVEN']]}
            self.assertFalse(self.pub())
            self.assertFalse(self.calls)
        def test_drift(self):
            self.assertFalse(self.pub(change='drift'))
            self.assertFalse(self.calls)
        def test_partial(self):
            self.cat['entries']['../bad']=self.meta
            self.assertFalse(self.pub())
            self.assertFalse(self.calls)
        def test_conflict(self):
            self.assertFalse(self.pub(change='conflict'))
        def test_verify_error(self):
            self.opts['verify']=lambda *a:1/0
            self.assertFalse(self.pub())
            self.assertFalse(self.calls)
    def negative(key,value,expected):
        def check(self):
            self.r[key]=value
            self.assertEqual(self.gate()['rows'][0][2],expected)
        return check
    for i,(key,value,state) in enumerate([
        ('sha','a'*16,'UNVERIFIED'),('sha','b'*64,'STALE'),('gen',1,'STALE'),
        ('gen',2.0,'UNVERIFIED'),('attempt','B','STALE'),('expires',100,'STALE'),
        ('at',101,'UNVERIFIED'),('at',False,'UNVERIFIED'),('rc',False,'UNVERIFIED'),
        ('rc',1,'FAILED'),('rc',0.0,'UNVERIFIED'),('verified','false','UNVERIFIED'),
        ('observed','false','UNKNOWN'),('worker','b','UNVERIFIED'),('id','','UNVERIFIED'),
        ('path','zero_routines.py','UNVERIFIED'),('sha','z'*64,'UNVERIFIED')]):
        setattr(Tests,'test_negative_'+str(i),negative(key,value,state))
    unittest.main()
