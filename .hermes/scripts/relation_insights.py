#!/usr/bin/env python3
"""관계망 활용 도구: 의존그래프+티켓+스킬지도를 한 번에 읽어 5가지 분석.
1 영향 범위 2 고립 찾기 3 중심성 순위 4 규칙·스킬 연결 5 선행 체인 그림
사용: relation_insights.py report|impact <파일>|attach <티켓경로>
대표 티켓 261217-141(노션·옵시디언)·261217-144(관계망 영향범위)에 합친 구현."""
import json, re, sys
from collections import defaultdict, Counter
from pathlib import Path

H = Path('/home/fred9303/.hermes')
Q = Path('/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐')
SHARE = Q.parent
MARK = '<!-- relation-insights -->'

def load_dep():
    p = H/'governance/evidence/dependency_graph.yaml'
    d = json.loads(p.read_text(encoding='utf-8'))
    nodes = d.get('nodes', {})
    rev = defaultdict(set)
    for n, v in nodes.items():
        for dep in v.get('depends_on', []):
            rev[dep].add(n)
    return nodes, rev, d.get('generated_at','')

def parse_fm(text):
    fm = {}
    if text.startswith('---'):
        end = text.find('\n---', 3)
        if end > 0:
            for line in text[3:end].splitlines():
                m = re.match(r'([\w가-힣_]+):\s*"?([^"]*)"?\s*$', line)
                if m: fm[m.group(1)] = m.group(2).strip()
    return fm

def load_tickets():
    out = []
    for folder in ['대기','보류','보류_중복정리','완료']:
        for p in (Q/folder).glob('*.md'):
            out.append((folder, p))
    for p in (Q/'진행중').rglob('*.md'):
        out.append(('진행중', p))
    tickets = []
    for folder, p in out:
        try: text = p.read_text(encoding='utf-8', errors='ignore')
        except Exception: continue
        fm = parse_fm(text)
        tickets.append({'folder': folder, 'path': str(p), 'name': p.name,
                        'id': fm.get('id',''), 'title': fm.get('title',''),
                        'parent': fm.get('parent','') or fm.get('parent_project',''),
                        'project': fm.get('project',''), 'text': text})
    return tickets

FILE_RE = re.compile(r'[\w가-힣./-]+\.(?:py|html|js|md|json|yaml)')
ID_RE = re.compile(r'2612\d{2}-[A-Za-z0-9]+')

def impact(name, nodes, rev, tickets):
    key = name if name in nodes else next((n for n in nodes if n.endswith('/'+name) or n == name), None)
    seen, stack = set(), [key] if key else []
    while stack:
        cur = stack.pop()
        for up in rev.get(cur, []):
            if up not in seen:
                seen.add(up); stack.append(up)
    base = Path(name).name
    mentioning = [t for t in tickets if base in t['text'] and t['folder'] != '완료']
    risk = min(100, min(40, len(seen)*10) + min(40, len(mentioning)) + (20 if key and rev.get(key) else 0))
    return {'file': name, 'in_graph': bool(key), 'dependents': sorted(seen),
            'tickets': [f"{t['folder']}/{t['name']}" for t in mentioning], 'risk': risk}

def chains(tickets):
    ids = {t['id'] for t in tickets if t['id']}
    edges, dead = [], Counter()
    for t in tickets:
        if t['folder'] == '완료' or not t['id']: continue
        refs = set()
        if t['parent']: refs.add(t['parent'].replace('261217-','') if False else t['parent'])
        for line in t['text'].splitlines():
            if '선행' in line:
                refs.update(ID_RE.findall(line))
        for r in refs:
            if r == t['id']: continue
            edges.append((r, t['id']))
            if r not in ids: dead[r] += 1
    nxt = defaultdict(list)
    for a, b in edges: nxt[a].append(b)
    best = []
    def dfs(node, path, seen):
        nonlocal best
        if len(path) > len(best): best = list(path)
        for m in nxt.get(node, []):
            if m not in seen:
                seen.add(m); path.append(m); dfs(m, path, seen); path.pop(); seen.discard(m)
    for a in list(nxt)[:400]:
        dfs(a, [a], {a})
    return edges, dead, best

def report():
    nodes, rev, gen = load_dep()
    tickets = load_tickets()
    deg = Counter()
    for n, v in nodes.items():
        deg[n] += len(v.get('depends_on', [])) + len(rev.get(n, []))
    orphans = [n for n in nodes if deg[n] == 0]
    top = deg.most_common(15)
    active = [t for t in tickets if t['folder'] != '완료']
    iso_tickets = [t for t in active if not t['parent'] and not t['project']
                   and not ID_RE.search(t['text'].split('---',2)[-1])]
    skill = json.loads((H/'runtime/state/skill_dependency_map.json').read_text(encoding='utf-8'))
    sstats = skill.get('stats', {})
    graph = skill.get('graph', {})
    sdeg = Counter()
    if isinstance(graph, dict):
        for k, v in graph.items():
            sdeg[k] += len(v) if isinstance(v, (list, dict)) else 0
    edges, dead, best = chains(tickets)
    samples = [impact(f, nodes, rev, tickets) for f in
               ['queue_board.py','factory_supervisor.py','free_team_prework.py','music.html']]
    L = []
    L.append('# 관계망 활용 보고서 (2026-12-17)')
    L.append('')
    L.append(f"- 의존그래프: 노드 {len(nodes)}개, 연결 {sum(len(v.get('depends_on',[])) for v in nodes.values())}개 (생성 {gen})")
    L.append(f"- 티켓: 전체 {len(tickets)}건, 활성(완료 제외) {len(active)}건")
    L.append('')
    L.append('## 1. 영향 범위 (티켓 잡기 전 자동 붙이기)')
    for s in samples:
        L.append(f"- {s['file']}: 그래프 포함 {'예' if s['in_graph'] else '아니오'}, 영향 파일 {len(s['dependents'])}개, 언급 활성 티켓 {len(s['tickets'])}건, 위험 {s['risk']}")
    L.append('- 사용: `relation_insights.py attach <티켓경로>` → 티켓 본문에 영향 블록 자동 기록(중복 실행 시 교체)')
    L.append('')
    L.append('## 2. 고립 파일·티켓 (죽은 자산 후보)')
    L.append(f"- 연결 0개 파일: {len(orphans)}개 / {len(nodes)}개")
    L.append('- 예: ' + ', '.join(orphans[:10]))
    L.append(f"- 부모·프로젝트·참조 없는 활성 티켓: {len(iso_tickets)}건")
    L.append('- 예: ' + ', '.join(t['name'] for t in iso_tickets[:10]))
    L.append('')
    L.append('## 3. 중심성 순위 (핵심 파일, 고칠 때 검수 강화)')
    for n, d in top:
        L.append(f"- {n}: 연결 {d}")
    L.append('')
    L.append('## 4. 규칙·스킬 연결')
    L.append(f"- 스킬 지도: 노드 {sstats.get('nodes','?')}개, 연결 {sstats.get('edges','?')}개, 고립 스킬 {len(sstats.get('isolated',[]))}개")
    if sdeg:
        L.append('- 연결 많은 스킬: ' + ', '.join(f'{k}({v})' for k, v in sdeg.most_common(10)))
    L.append('- 고립 스킬 예: ' + ', '.join(sstats.get('isolated', [])[:10]))
    L.append('')
    L.append('## 5. 선행 체인')
    L.append(f"- 선행·부모 연결 {len(edges)}개, 없는 선행(죽은 선행) {len(dead)}종")
    if dead:
        L.append('- 죽은 선행 예: ' + ', '.join(f'{k}({v}건)' for k, v in dead.most_common(10)))
    L.append(f"- 가장 긴 체인 {len(best)}단계: " + ' → '.join(best))
    L.append('')
    L.append('```mermaid')
    L.append('graph LR')
    chain_edges = list(zip(best, best[1:]))[:20]
    for a, b in chain_edges:
        L.append(f'  {re.sub(r"[^A-Za-z0-9]","_",a)}["{a}"] --> {re.sub(r"[^A-Za-z0-9]","_",b)}["{b}"]')
    L.append('```')
    L.append('')
    L.append('대표 티켓: 261217-141(노션·옵시디언 관계망), 261217-144(관계망 영향범위). 새 티켓 0개로 합침.')
    out = SHARE/'2026-12-17_관계망_활용_보고서.md'
    out.write_text('\n'.join(L)+'\n', encoding='utf-8')
    print(json.dumps({'report': str(out), 'bytes': out.stat().st_size,
        'nodes': len(nodes), 'orphans': len(orphans), 'iso_tickets': len(iso_tickets),
        'active_tickets': len(active), 'chain_edges': len(edges), 'dead': len(dead),
        'longest_chain': len(best), 'top': top[:3],
        'samples': [{k: (len(v) if isinstance(v, list) else v) for k, v in s.items()} for s in samples]},
        ensure_ascii=False))

def attach(path):
    nodes, rev, _ = load_dep(); tickets = load_tickets()
    p = Path(path); text = p.read_text(encoding='utf-8')
    files = sorted({Path(f).name for f in FILE_RE.findall(text)
                    if f.endswith(('.py','.html','.js'))})[:8]
    lines = [MARK, '## 영향 범위 자동 기록 (관계망)']
    for f in files:
        s = impact(f, nodes, rev, tickets)
        lines.append(f"- {f}: 영향 파일 {len(s['dependents'])}개, 언급 활성 티켓 {len(s['tickets'])}건, 위험 {s['risk']}")
    if not files: lines.append('- 언급 파일 없음')
    block = '\n'.join(lines) + '\n'
    if MARK in text:
        text = re.sub(re.escape(MARK)+r'.*?(?=\n## (?!영향 범위)|\Z)', block.rstrip(), text, flags=re.S)
    else:
        text = text.rstrip() + '\n\n' + block
    p.write_text(text, encoding='utf-8')
    print(json.dumps({'attached': str(p), 'files': files, 'bytes': p.stat().st_size}, ensure_ascii=False))

if __name__ == '__main__':
    cmd = sys.argv[1] if len(sys.argv) > 1 else 'report'
    if cmd == 'report': report()
    elif cmd == 'impact':
        nodes, rev, _ = load_dep()
        print(json.dumps(impact(sys.argv[2], nodes, rev, load_tickets()), ensure_ascii=False))
    elif cmd == 'attach': attach(sys.argv[2])
