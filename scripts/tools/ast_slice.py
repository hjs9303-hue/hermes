#!/usr/bin/env python3
"""0-token Python AST code slicer (EFF-001 + REPLY #55탄 safety pins).
Extracts only imports, module-level constants, and the requested function/class."""
import ast, pathlib, sys

def slice_symbol(path: str, symbol: str) -> str:
    src = pathlib.Path(path).read_text(encoding="utf-8", errors="ignore")
    lines = src.splitlines()
    tree = ast.parse(src, filename=path)
    out = []
    for node in tree.body:
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            out.append("\n".join(lines[node.lineno-1:node.end_lineno]))
        elif isinstance(node, ast.Assign) and all(isinstance(t, ast.Name) and t.id.isupper() for t in node.targets):
            out.append("\n".join(lines[node.lineno-1:node.end_lineno]))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and node.name == symbol:
            start = node.decorator_list[0].lineno if node.decorator_list else node.lineno
            out.append("\n".join(lines[start-1:node.end_lineno]))
    if not out:
        raise KeyError(f"symbol not found: {symbol}")
    return "\n\n".join(out) + "\n"

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("usage: ast_slice.py <file.py> <symbol>", file=sys.stderr)
        sys.exit(2)
    print(slice_symbol(sys.argv[1], sys.argv[2]))
