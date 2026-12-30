#!/usr/bin/env python3
"""hq_index — 티켓을 검색 인덱스에 '메타데이터와 태그까지' 넣는다.

지금 상태(2026-12-13 실측): tickets 인덱스에 문서 7,839개(실제 티켓은 500여 개),
필드는 key·id·folder·title·snippet 뿐이고 **필터 가능한 속성이 0개**다.
그래서 태그를 붙여도 검색에서 쓸 수가 없다.

이 스크립트가 하는 일
  1. md 큐에서 티켓을 읽어 상태·담당·종류·태그를 뽑는다
  2. tickets 인덱스를 비우고 다시 채운다(문서 수를 실제 티켓 수로 맞춘다)
  3. filterableAttributes = state·owner·kind·tags·folder 를 등록한다
  4. 필터 검색으로 확인한다

사용
  hq_index.py --dry     무엇이 들어갈지만 보여준다
  hq_index.py           실제 반영
"""
import os, re, sys, glob, json, time, urllib.request

Q = '/home/fred9303/.hermes/local_queue/백로그_큐'
MEILI = 'http://127.0.0.1:7700'
from hermes_secrets import read as _hs_read  # 비밀 단일 입구
KEY = _hs_read("shared_a7a71514")
FOLDER_STATE = {'대기': '대기', '진행중': '진행', '보류': '보류', '완료': '완료'}
# Meilisearch 문서 식별자는 영문·숫자·하이픈·밑줄만 된다. 한글 상태를 코드로 바꾼다.
CODE = {'대기': 'wait', '진행': 'run', '보류': 'hold', '완료': 'done'}


def call(path, method='GET', body=None, timeout=30):
    url = MEILI + path
    data = json.dumps(body, ensure_ascii=False).encode('utf-8') if body is not None else None
    req = urllib.request.Request(url, data=data, method=method,
                                 headers={'Authorization': 'Bearer ' + KEY,
                                          'Content-Type': 'application/json'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        raw = r.read().decode('utf-8', 'replace')
    try:
        return json.loads(raw)
    except Exception:
        return raw


def collect():
    docs = []
    for folder, state in FOLDER_STATE.items():
        for p in glob.glob(os.path.join(Q, folder, '**', '*.md'), recursive=True):
            b = os.path.basename(p)
            if '.bak' in b or b.startswith('.'):
                continue
            try:
                t = open(p, encoding='utf-8', errors='replace').read()
            except OSError:
                continue
            m = re.match(r'^---\n(.*?)\n---', t, re.S)
            if not m:
                continue
            head = m.group(1)
            def f(k):
                mm = re.search(r'^%s:\s*(.+)$' % k, head, re.M)
                return mm.group(1).strip().strip('"') if mm else ''
            tid = f('id') or b.split('_')[0]
            tags = [x.strip() for x in f('태그').split(',') if x.strip()]
            kind = f('종류') or ('코드' if f('tier') in ('code', 'heavy') else '')
            owner = re.sub(r'\(.*?\)', '', f('owner')).strip() or 'any'
            body = t[m.end():].strip().replace('\n', ' ')
            docs.append({
                'key': '%s_%s' % (CODE.get(state, 'x'), re.sub(r'[^A-Za-z0-9_-]', '-', tid)),
                'id': tid,
                'title': f('title') or b[:-3],
                'state': state,
                'owner': owner,
                'kind': kind,
                'tags': tags,
                'folder': folder,
                'updated': f('completed_at') or f('claimed_at') or f('created') or '',
                'snippet': body[:300],
                'path': os.path.relpath(p, Q),
            })
    return docs


USAGE = '사용법: hq_index.py [--dry]  (무인자=색인 다시 넣기, --dry=읽기만)'


def main():
    args = sys.argv[1:]
    if args in (['-h'], ['--help']):
        print(USAGE)
        return 0
    if args not in ([], ['--dry']):
        print(USAGE, file=sys.stderr)
        return 2
    dry = args == ['--dry']
    # 261229 슬롯4: 전면 DELETE 재구축은 폐기 — tickets 색인 정본은 meili_sync.py 다.
    #   이 스크립트가 무인자로 돌면 옛 스키마로 색인을 통째 덮어써 meili_sync 증분상태와 어긋난다.
    if not dry and os.environ.get('HQ_INDEX_REBUILD_V1', '0').strip() != '1':
        print('중단: hq_index.py 전면 재구축은 261229 폐기됨 — tickets 색인 정본은 meili_sync.py 다. '
              '읽기만 하려면 --dry, 정말 재구축하려면 HQ_INDEX_REBUILD_V1=1.', file=sys.stderr)
        return 2
    docs = collect()
    print('읽은 티켓 %d건' % len(docs))
    from collections import Counter
    print('  상태:', dict(Counter(d['state'] for d in docs)))
    print('  태그 붙은 것: %d건' % sum(1 for d in docs if d['tags']))
    if dry:
        for d in docs[:3]:
            print(' ', json.dumps(d, ensure_ascii=False)[:200])
        print(json.dumps({'dry': True, 'tickets': len(docs), 'rc': 0}, ensure_ascii=False))
        return 0

    print('인덱스 정리 중(예전 7,839개 → 실제 티켓 수로)')
    call('/indexes/tickets/documents', 'DELETE')
    for i in range(0, len(docs), 200):
        call('/indexes/tickets/documents', 'POST', docs[i:i + 200])
    print('문서 투입 완료')

    call('/indexes/tickets/settings/filterable-attributes', 'PUT',
         ['state', 'owner', 'kind', 'tags', 'folder'])
    call('/indexes/tickets/settings/searchable-attributes', 'PUT', ['title', 'snippet', 'id'])
    time.sleep(2)

    st = call('/indexes/tickets/stats')
    print('문서 수:', st.get('numberOfDocuments'))
    test = call('/indexes/tickets/search', 'POST', {'q': '', 'filter': 'tags = "앱/투자"', 'limit': 3})
    hits = test.get('hits', []) if isinstance(test, dict) else []
    print('태그 필터 시험(tags=앱/투자): %d건 %s' % (len(hits), hits[0]['title'][:40] if hits else ''))
    f2 = call('/indexes/tickets/search', 'POST', {'q': '', 'filter': 'state = "대기"', 'limit': 1})
    print('상태 필터 시험(state=대기): %s' % (f2.get('estimatedTotalHits') if isinstance(f2, dict) else f2))
    return 0


if __name__ == '__main__':
    sys.exit(main())
