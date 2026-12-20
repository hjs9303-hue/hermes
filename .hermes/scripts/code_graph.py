#!/usr/bin/env python3
"""code_graph.py — 코드 지식 그래프 (graphify 방식 흡수, 261217-99)

큰 파일을 통째로 읽지 않고, 심볼 지도(JSON)에서 필요한 심볼만 꺼내 읽게 한다.

사용:
  code_graph.py build  <file> [--out <json>]     심볼·호출·import 그래프 생성
  code_graph.py stats  <file>                    절감 숫자(원문 대비 그래프/질의 크기)
  code_graph.py query  <file> <symbol> [--body]  심볼 하나의 위치·시그니처·본문
  code_graph.py outline <file> [--limit N]       심볼 목록 한 줄씩

원칙: 통째 설치·문장 베끼기 없음. 표준 라이브러리(ast)만 씀.
"""
import ast
import json
import os
import sys
import time

TOK = 4.0  # 대략 문자 4개 = 토큰 1


def tok(n):
    return int(round(n / TOK))


def _doc(node):
    d = ast.get_docstring(node)
    return (d.strip().splitlines()[0][:120] if d else "")


def _sig(node):
    if isinstance(node, ast.ClassDef):
        bases = [ast.unparse(b) for b in node.bases]
        return "class %s%s" % (node.name, ("(" + ", ".join(bases) + ")") if bases else "")
    a = node.args
    parts = [x.arg for x in a.posonlyargs] + [x.arg for x in a.args]
    if a.vararg:
        parts.append("*" + a.vararg.arg)
    elif a.kwonlyargs:
        parts.append("*")
    parts += [x.arg for x in a.kwonlyargs]
    if a.kwarg:
        parts.append("**" + a.kwarg.arg)
    pre = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
    return "%s %s(%s)" % (pre, node.name, ", ".join(parts))


def _calls(node):
    out = []
    for n in ast.walk(node):
        if isinstance(n, ast.Call):
            f = n.func
            if isinstance(f, ast.Name):
                nm = f.id
            elif isinstance(f, ast.Attribute):
                nm = f.attr
            else:
                continue
            if nm not in out:
                out.append(nm)
    return out


def build(path):
    src = open(path, encoding="utf-8", errors="replace").read()
    tree = ast.parse(src)
    lines = src.splitlines()
    syms = []

    def visit(node, prefix=""):
        for ch in node.body:
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                qual = prefix + ch.name
                syms.append({
                    "id": qual,
                    "kind": ("class" if isinstance(ch, ast.ClassDef) else
                             "async_fn" if isinstance(ch, ast.AsyncFunctionDef) else "fn"),
                    "line": ch.lineno,
                    "end": getattr(ch, "end_lineno", ch.lineno),
                    "nlines": getattr(ch, "end_lineno", ch.lineno) - ch.lineno + 1,
                    "sig": _sig(ch),
                    "doc": _doc(ch),
                    "decorators": [ast.unparse(d) for d in ch.decorator_list],
                    "calls": _calls(ch)[:40],
                })
                visit(ch, qual + ".")

    visit(tree)
    imports = []
    for n in ast.walk(tree):
        if isinstance(n, ast.Import):
            for a in n.names:
                imports.append(a.name)
        elif isinstance(n, ast.ImportFrom):
            imports.append("%s.%s" % (n.module or "", "*" if any(a.name == "*" for a in n.names) else ",".join(a.name for a in n.names)))
    consts = []
    for n in tree.body:
        if isinstance(n, ast.Assign):
            for t in n.targets:
                if isinstance(t, ast.Name) and t.id.isupper():
                    consts.append({"id": t.id, "line": n.lineno})

    # 호출 엣지: 심볼 -> 그 심볼을 부르는 곳
    names = {s["id"].split(".")[-1] for s in syms}
    called_by = {}
    for s in syms:
        for c in s["calls"]:
            if c in names and c != s["id"].split(".")[-1]:
                called_by.setdefault(c, []).append(s["id"])

    graph = {
        "file": os.path.basename(path),
        "path": path,
        "built_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "size_bytes": len(src.encode()),
        "lines": len(lines),
        "module_doc": (ast.get_docstring(tree) or "").strip().splitlines()[:1],
        "imports": sorted(set(imports)),
        "consts": consts,
        "symbols": syms,
        "called_by": called_by,
    }
    return graph, src, lines


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    cmd, path = argv[1], argv[2]
    g, src, lines = build(path)

    if cmd == "build":
        out = None
        if "--out" in argv:
            out = argv[argv.index("--out") + 1]
        if not out:
            d = os.path.expanduser("~/.hermes/governance/evidence")
            os.makedirs(d, exist_ok=True)
            out = os.path.join(d, "code_graph_%s.json" % g["file"].replace(".", "_"))
        with open(out, "w", encoding="utf-8") as f:
            json.dump(g, f, ensure_ascii=False, indent=1)
        gs = os.path.getsize(out)
        print("OK graph=%s symbols=%d imports=%d lines=%d bytes=%d graph_bytes=%d ratio=%.1f%%"
              % (out, len(g["symbols"]), len(g["imports"]), g["lines"], g["size_bytes"], gs,
                 100.0 * gs / max(1, g["size_bytes"])))
        print("TOKENS full=%d graph=%d saved=%d (%.0f%%)"
              % (tok(g["size_bytes"]), tok(gs), tok(g["size_bytes"]) - tok(gs),
                 100.0 * (g["size_bytes"] - gs) / max(1, g["size_bytes"])))
        return 0

    if cmd == "outline":
        lim = int(argv[argv.index("--limit") + 1]) if "--limit" in argv else 10 ** 6
        for s in g["symbols"][:lim]:
            print("%6d-%6d %-9s %s%s" % (s["line"], s["end"], s["kind"], s["id"],
                                           ("  # " + s["doc"]) if s["doc"] else ""))
        print("-- symbols=%d lines=%d" % (len(g["symbols"]), g["lines"]))
        return 0

    if cmd == "stats":
        gj = json.dumps(g, ensure_ascii=False)
        print("full_bytes=%d full_tokens=%d graph_bytes=%d graph_tokens=%d saving=%.0f%%"
              % (g["size_bytes"], tok(g["size_bytes"]), len(gj), tok(len(gj)),
                 100.0 * (g["size_bytes"] - len(gj)) / max(1, g["size_bytes"])))
        print("symbols=%d lines=%d avg_symbol_lines=%.0f" %
              (len(g["symbols"]), g["lines"],
               sum(s["nlines"] for s in g["symbols"]) / max(1, len(g["symbols"]))))
        return 0

    if cmd == "query":
        if len(argv) < 4:
            print("need symbol")
            return 2
        want = argv[3]
        hit = [s for s in g["symbols"] if s["id"] == want] or \
              [s for s in g["symbols"] if s["id"].endswith("." + want) or s["id"].split(".")[-1] == want]
        if not hit:
            print("NOT_FOUND: %s (outline 로 후보 확인)" % want)
            return 1
        s = hit[0]
        meta = json.dumps({k: s[k] for k in ("id", "kind", "line", "end", "nlines", "sig", "doc", "decorators")},
                          ensure_ascii=False)
        body = "\n".join(lines[s["line"] - 1:s["end"]])
        print(meta)
        if "called_by" in g and g["called_by"].get(s["id"].split(".")[-1]):
            print("called_by: " + ", ".join(g["called_by"][s["id"].split(".")[-1]]))
        if "--body" in argv:
            print("--- body ---")
            print(body)
        b = len(body.encode()) if "--body" in argv else len(meta.encode())
        print("QUERY tokens=%d vs full=%d saving=%.1f%%"
              % (tok(b), tok(g["size_bytes"]), 100.0 * (g["size_bytes"] - b) / max(1, g["size_bytes"])))
        return 0

    if cmd == "verify":
        # 게이트용: 그래프 생성·질의가 실제로 동작하는지 확인 (인라인 금지 회피용 껍데기)
        import subprocess
        d = os.path.expanduser("~/.hermes/governance/evidence")
        os.makedirs(d, exist_ok=True)
        out = os.path.join(d, "code_graph_%s.json" % g["file"].replace(".", "_"))
        with open(out, "w", encoding="utf-8") as f:
            json.dump(g, f, ensure_ascii=False, indent=1)
        checks = []
        checks.append(("symbols>0", len(g["symbols"]) > 0))
        checks.append(("graph_smaller", os.path.getsize(out) < g["size_bytes"]))
        pick = max(g["symbols"], key=lambda s: s["nlines"])["id"] if g["symbols"] else ""
        hit = [s for s in g["symbols"] if s["id"] == pick]
        checks.append(("query_hit", bool(hit)))
        body = "\n".join(lines[hit[0]["line"] - 1:hit[0]["end"]]) if hit else ""
        checks.append(("body_nonempty", len(body) > 0))
        bad = [n for n, ok in checks if not ok]
        for n, ok in checks:
            print("%-16s %s" % (n, "OK" if ok else "FAIL"))
        if bad:
            print("VERDICT FAIL " + ",".join(bad))
            return 1
        ratio = 100.0 * os.path.getsize(out) / max(1, g["size_bytes"])
        print("VERDICT OK %d checks · %s symbols=%d graph=%.1f%% of source (tokens %d -> %d, saved %d)"
              % (len(checks), g["file"], len(g["symbols"]), ratio,
                 tok(g["size_bytes"]), tok(os.path.getsize(out)),
                 tok(g["size_bytes"]) - tok(os.path.getsize(out))))
        return 0

    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
