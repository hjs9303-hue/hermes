#!/usr/bin/env python3
"""
Dependency Graph Registry — 스크립트·모듈 간 의존성을 추출해서 저장.

동작:
  1. scripts/*.py, governance/**/*.py 스캔
  2. import / from / subprocess.run 경로 분석
  3. dependency_graph.yaml 생성

사용:
  dependency_graph.py build
  dependency_graph.py query <node_name>
"""
import ast, json, sys, re
from pathlib import Path
from datetime import datetime, timezone

HERMES = Path('/home/fred9303/.hermes')
SCRIPTS = HERMES / 'scripts'
GRAPH_PATH = HERMES / 'governance' / 'evidence' / 'dependency_graph.yaml'

STD_LIB = {'json','sys','datetime','subprocess','argparse','os','pathlib',
           'hashlib','socket','time','yaml','math','random','collections',
           'itertools','functools','typing','re','csv','logging','traceback',
           'inspect','textwrap','string','decimal','fractions','statistics',
           'uuid','sqlite3','shutil','io','contextlib','enum','dataclasses',
           'copy','pprint','glob','errno','signal','threading','multiprocessing',
           'concurrent','asyncio','http','urllib','email','xml','html'}

def scan_imports(filepath):
    """파일에서 import/from 경로 추출."""
    imports = []
    try:
        tree = ast.parse(filepath.read_text())
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    imports.append(alias.name.split('.')[0])
            elif isinstance(node, ast.ImportFrom):
                if node.module:
                    imports.append(node.module.split('.')[0])
    except SyntaxError:
        pass
    return imports

def scan_subprocess_calls(filepath):
    """subprocess.run으로 호출하는 스크립트 경로 추출."""
    deps = []
    try:
        text = filepath.read_text()
        # subprocess.run([... 'script_name.py' ...])
        matches = re.findall(r"subprocess\.run\([^)]*?['\"]([^'\"]+\.py)['\"]", text)
        # 동적 경로: SCRIPTS / 'xxx.py' 또는 SCRIPTS / name 변수
        dynamic = re.findall(r"SCRIPTS\s*/\s*['\"]([^'\"]+\.py)['\"]", text)
        # run_module('xxx.py') 패턴
        run_module_calls = re.findall(r"run_module\(['\"]([^'\"]+\.py)['\"]", text)
        all_matches = matches + dynamic + run_module_calls
        for m in all_matches:
            p = Path(m)
            if not p.is_absolute():
                p = SCRIPTS / p.name
            if p.exists():
                deps.append(str(p.relative_to(HERMES)))
    except Exception:
        pass
    return list(set(deps))


def _resolve_module(imp):
    """모듈 이름 → 노드 키(hermes 기준 상대경로). 없으면 None."""
    for c in (SCRIPTS / f'{imp}.py',
              SCRIPTS / imp / '__init__.py',
              HERMES / f'governance/{imp}.py',
              HERMES / 'governance' / imp / '__init__.py'):
        if c.exists() and c.is_file():
            try:
                return str(c.relative_to(HERMES))
            except ValueError:
                return None
    return None


def dangling(nodes):
    """노드 집합에 없는 depends_on 항목 수(허공 연결)."""
    n = 0
    for v in nodes.values():
        for d in v.get('depends_on', []):
            if d not in nodes:
                n += 1
    return n


def build():
    """전체 의존성 그래프 생성."""
    nodes = {}
    edges = []

    # 스크립트 스캔
    # 하위 패키지 모듈(scripts/validation/*.py 등)도 노드로 넣는다.
    # 안 넣으면 'scripts/validation/__init__.py' 같은 정상 연결이 허공 연결로 남는다.
    # scripts/ 바로 아래 + 한 단계 하위 패키지만. _archive·backups·quarantine 같은
    # 쓰레기 폴더까지 훑으면 노드가 3배로 부풀어 중심성 순위가 망가진다.
    SKIP_DIR = {'_archive', 'backups', '__pycache__', '.tmp_legacy_quarantine',
                'node_modules', 'venvs', 'site-packages'}
    py_files = []
    for p in SCRIPTS.rglob('*.py'):
        if not p.is_file():
            continue
        sub = p.relative_to(SCRIPTS).parts[:-1]
        if len(sub) > 1 or any(part in SKIP_DIR or part.startswith('.tmp')
                               for part in sub):
            continue
        py_files.append(p)
    for p in HERMES.glob('governance/**/*.py'):
        if p.is_file() and '__pycache__' not in p.parts:
            py_files.append(p)

    for f in py_files:
        rel = str(f.relative_to(HERMES))
        imports = scan_imports(f)
        subproc = scan_subprocess_calls(f)
        # 실제 존재하는 파일만 edges로
        valid_imports = []
        for imp in imports:
            if imp in STD_LIB:
                continue
            # 모듈명 → 실제 파일 경로(노드 이름과 같은 꼴)로 바꾼다.
            # 예전에는 'queue_board' 같은 맨 이름을 그대로 넣어, 노드 이름
            # 'scripts/queue_board.py' 와 맞지 않아 227/282 연결이 허공을 가리켰다.
            _rel = _resolve_module(imp)
            if _rel:
                valid_imports.append(_rel)
        all_deps = list(set(valid_imports + subproc))
        nodes[rel] = {
            'type': 'script',
            'depends_on': all_deps,
        }
        for dep in all_deps:
            edges.append({'from': rel, 'to': dep})

    graph = {
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'node_count': len(nodes),
        'edge_count': len(edges),
        'nodes': nodes,
        'edges': edges,
    }

    GRAPH_PATH.parent.mkdir(parents=True, exist_ok=True)
    _dang = dangling(nodes)
    graph['dangling_edge_count'] = _dang
    GRAPH_PATH.write_text(json.dumps(graph, indent=2, ensure_ascii=False))
    print(f"BUILT: {len(nodes)} nodes, {len(edges)} edges, dangling {_dang} → {GRAPH_PATH}")
    if _dang:
        print("WARN: 연결 %d개가 그래프에 없는 이름을 가리킵니다 — 의존도 계산이 틀어집니다." % _dang)

def query(node_name):
    """특정 노드의 의존성 조회."""
    if not GRAPH_PATH.exists():
        print("GRAPH_MISSING: Run 'build' first.")
        sys.exit(1)
    graph = json.loads(GRAPH_PATH.read_text())
    nodes = graph.get('nodes', {})

    # 정확 매칭 또는 glob
    matches = [k for k in nodes if node_name in k]
    if not matches:
        print(f"NOT_FOUND: {node_name}")
        sys.exit(1)

    for m in matches:
        deps = nodes[m].get('depends_on', [])
        print(f"NODE: {m}")
        print(f"  depends_on ({len(deps)}):")
        for d in deps:
            print(f"    - {d}")
        # 역참조: 이 노드에 의존하는 것들
        reverse = [e['from'] for e in graph.get('edges', []) if e['to'] == m]
        print(f"  depended_by ({len(reverse)}):")
        for r in reverse:
            print(f"    - {r}")

def main():
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(1)
    cmd = sys.argv[1]
    if cmd == 'build':
        build()
    elif cmd == 'query':
        if len(sys.argv) < 3:
            print("usage: dependency_graph.py query <node_name>")
            sys.exit(1)
        query(sys.argv[2])
    else:
        print(f"unknown: {cmd}")
        sys.exit(1)

if __name__ == '__main__':
    main()
