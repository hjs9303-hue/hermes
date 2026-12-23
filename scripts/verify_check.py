#!/usr/bin/env python3
"""검수 분야 0토큰 도우미: 파일 실재·크기·md5·문법·AST 중복정의·미사용 임포트·8082 응답을 1줄 증거로 출력.

사용법: verify_check.py [--no-http] 파일...
- .py 파일은 AST로 파싱해 최상위 함수/클래스 중복 정의를 차단한다(FAIL_DUP_DEF).
- 미사용 임포트는 경고(WARN_UNUSED_IMPORT)만 낸다. 동적 사용을 오탐할 수 있어 차단하지 않는다.
- --no-http: 대시보드 응답 확인을 건너뛴다(합성 시험·오프라인 검문용).
"""
import ast
import hashlib
import subprocess
import sys
import urllib.request
from pathlib import Path


def check_python(p: Path) -> list[str]:
    """AST 검문: 중복 정의는 실패 목록, 미사용 임포트는 경고 목록으로 돌려준다."""
    src = p.read_text(encoding="utf-8", errors="ignore")
    tree = ast.parse(src, filename=str(p))  # SyntaxError는 호출자가 실패로 처리
    seen: dict[str, int] = {}
    fails: list[str] = []
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            if node.name in seen:
                fails.append(f"FAIL_DUP_DEF {p.name} {node.name} line={node.lineno} first={seen[node.name]}")
            else:
                seen[node.name] = node.lineno
    imported: dict[str, int] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                imported[(a.asname or a.name).split(".")[0]] = node.lineno
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                if a.name != "*":
                    imported[a.asname or a.name] = node.lineno
    used = {n.id for n in ast.walk(tree) if isinstance(n, ast.Name)}
    used |= {n.attr for n in ast.walk(tree) if isinstance(n, ast.Attribute)}
    warns = [f"WARN_UNUSED_IMPORT {p.name} {name} line={line}"
             for name, line in sorted(imported.items()) if name not in used and src.count(name) <= 1]
    return fails + warns


def main(argv: list[str]) -> int:
    no_http = "--no-http" in argv
    files = [a for a in argv if a != "--no-http"]
    for x in files:
        p = Path(x).expanduser()
        if not p.exists():
            print(f"FAIL_MISSING: {p}")
            return 1
        h = hashlib.md5(p.read_bytes()).hexdigest()[:10]
        if p.suffix == ".py":
            try:
                problems = check_python(p)
            except SyntaxError as e:
                print(f"FAIL_SYNTAX {p.name} line={e.lineno} {e.msg}")
                return 1
            for line in problems:
                print(line)
            if any(line.startswith("FAIL_") for line in problems):
                return 1
            subprocess.run(["python3", "-m", "py_compile", str(p)], check=True, timeout=60)
        print(f"FILE_OK {p.name} size={p.stat().st_size} md5={h}")
    if not no_http:
        r = urllib.request.urlopen("http://127.0.0.1:8082/", timeout=2)
        print(f"HTTP_8082={r.status}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
