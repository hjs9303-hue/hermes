#!/usr/bin/env python3
"""0토큰 로컬 AST 코드 의존 지식그래프 색인 (graphify 방식: 로컬 파싱, 벡터DB·LLM 없음).

사용: kg_graphify_index.py [--scripts-dir DIR] [--struct-dir DIR] [--out FILE]
기본값은 티켓 261222-KG-GRAPHIFY1 대상 자리다. scripts 바로 아래 .py만 읽는다(재귀 없음).
"""
import argparse, ast, collections, datetime, os, re, sys

def scan(scripts_dir, struct_dir, exclude_doc=None):
    files = sorted(f for f in os.listdir(scripts_dir) if f.endswith('.py')) if os.path.isdir(scripts_dir) else []
    stems = {os.path.splitext(f)[0] for f in files}
    edges = collections.defaultdict(set)      # file -> local modules imported
    importers = collections.defaultdict(set)  # local module -> files importing it
    ext_imports = collections.Counter()
    defs = collections.Counter(); parse_fail = []
    total_lines = 0
    for f in files:
        path = os.path.join(scripts_dir, f)
        try:
            src = open(path, encoding='utf-8', errors='replace').read()
        except OSError as e:
            parse_fail.append((f, type(e).__name__)); continue
        total_lines += src.count('\n') + 1
        try:
            tree = ast.parse(src)
        except SyntaxError as e:
            parse_fail.append((f, f'SyntaxError line {e.lineno}')); continue
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                defs['함수'] += 1
            elif isinstance(node, ast.ClassDef):
                defs['클래스'] += 1
            elif isinstance(node, ast.Import):
                for a in node.names:
                    top = a.name.split('.')[0]
                    if top in stems and top != os.path.splitext(f)[0]:
                        edges[f].add(top); importers[top].add(f)
                    elif top not in stems:
                        ext_imports[top] += 1
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split('.')[0]
                if top in stems and top != os.path.splitext(f)[0]:
                    edges[f].add(top); importers[top].add(f)
                elif top not in stems:
                    ext_imports[top] += 1
    docs = []
    if os.path.isdir(struct_dir):
        for f in sorted(os.listdir(struct_dir)):
            if f.endswith('.md') and f != exclude_doc:
                txt = open(os.path.join(struct_dir, f), encoding='utf-8', errors='replace').read()
                mentioned = sorted({m for m in re.findall(r'([A-Za-z0-9_]+\.py)', txt) if os.path.splitext(m)[0] in stems})
                docs.append((f, mentioned))
    return dict(files=files, stems=stems, edges=edges, importers=importers,
                ext_imports=ext_imports, defs=defs, parse_fail=parse_fail,
                total_lines=total_lines, docs=docs)

def render(r, scripts_dir, struct_dir):
    now = datetime.datetime.now().astimezone().strftime('%Y-%m-%d %H:%M %Z')
    edge_n = sum(len(v) for v in r['edges'].values())
    hubs = sorted(r['importers'].items(), key=lambda kv: (-len(kv[1]), kv[0]))[:20]
    busy = sorted(r['edges'].items(), key=lambda kv: (-len(kv[1]), kv[0]))[:20]
    orphans = [f for f in r['files'] if not r['edges'].get(f) and os.path.splitext(f)[0] not in r['importers']]
    L = []
    L.append('# 03. 코드 의존 지식그래프 (0토큰 로컬 AST 색인)')
    L.append('')
    L.append(f"- 갱신: {now} · 도구: `~/.hermes/scripts/kg_graphify_index.py` (graphify 방식, 로컬 AST, 벡터DB·LLM 없음)")
    L.append(f"- 대상: `{scripts_dir}` 바로 아래 파이썬 {len(r['files'])}개 · 총 {r['total_lines']:,}줄 · 구조 문서 {len(r['docs'])}개")
    L.append(f"- 함수 {r['defs']['함수']:,}개 · 클래스 {r['defs']['클래스']:,}개 · 로컬 의존 간선 {edge_n}개 · 파싱 실패 {len(r['parse_fail'])}개")
    L.append(f"- 다시 만들기: `python3 ~/.hermes/scripts/kg_graphify_index.py` (인자 없으면 이 파일 갱신)")
    L.append('')
    L.append('## 많이 불리는 중심 모듈 (다른 스크립트가 가져다 쓰는 순)')
    L.append('')
    if hubs:
        for name, who in hubs:
            L.append(f"- `{name}.py` ← {len(who)}개: {', '.join(sorted(who)[:8])}" + (' 외' if len(who) > 8 else ''))
    else:
        L.append('- 없음')
    L.append('')
    L.append('## 의존이 많은 스크립트 (가져다 쓰는 로컬 모듈 순)')
    L.append('')
    if busy:
        for f, deps in busy:
            L.append(f"- `{f}` → {len(deps)}개: {', '.join(sorted(deps))}")
    else:
        L.append('- 없음')
    L.append('')
    L.append('## 구조 문서가 가리키는 스크립트')
    L.append('')
    for f, mentioned in r['docs']:
        L.append(f"- `{f}`: {len(mentioned)}개" + (f" ({', '.join(mentioned[:12])}" + (' 외)' if len(mentioned) > 12 else ')') if mentioned else ''))
    L.append('')
    L.append('## 외부 라이브러리 상위 20 (가져오기 횟수)')
    L.append('')
    L.append(', '.join(f"{k} {v}" for k, v in r['ext_imports'].most_common(20)) or '- 없음')
    L.append('')
    L.append(f"## 홀로 선 스크립트 (로컬 의존·피의존 0) {len(orphans)}개")
    L.append('')
    L.append(', '.join(f'`{f}`' for f in orphans[:60]) + (f" 외 {len(orphans)-60}개" if len(orphans) > 60 else ''))
    L.append('')
    L.append(f"## 파싱 실패 {len(r['parse_fail'])}개")
    L.append('')
    for f, why in r['parse_fail'][:40]:
        L.append(f'- `{f}`: {why}')
    if not r['parse_fail']:
        L.append('- 없음')
    L.append('')
    return '\n'.join(L), edge_n, len(orphans)

def main():
    home = os.path.expanduser('~')
    ap = argparse.ArgumentParser()
    ap.add_argument('--scripts-dir', default=os.path.join(home, '.hermes/scripts'))
    ap.add_argument('--struct-dir', default=os.path.join(home, '.hermes/data/최신_작업현황_구조'))
    ap.add_argument('--out', default=os.path.join(home, '.hermes/data/최신_작업현황_구조/03_코드의존_지식그래프.md'))
    a = ap.parse_args()
    r = scan(a.scripts_dir, a.struct_dir, exclude_doc=os.path.basename(a.out))
    text, edge_n, orphan_n = render(r, a.scripts_dir, a.struct_dir)
    tmp = a.out + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        fh.write(text)
    os.replace(tmp, a.out)
    print(f"files={len(r['files'])} lines={r['total_lines']} funcs={r['defs']['함수']} classes={r['defs']['클래스']} edges={edge_n} hubs={len(r['importers'])} orphans={orphan_n} parse_fail={len(r['parse_fail'])} docs={len(r['docs'])} out={a.out} bytes={len(text.encode())}")
    return 0

if __name__ == '__main__':
    sys.exit(main())
