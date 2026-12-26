#!/usr/bin/env python3
"""STRICT 0-token AST Real-Consumer Gate v2 (anti-Goodhart & anti-unused-helper):
- Excludes self-checkers, test_*, docstrings, comments.
- Splits consumers into:
  * live_consumers: JSON filename used at module top-level OR inside a function that IS called in the file.
  * unused_helper_hits: JSON filename only inside a def() that is NEVER called inside the same file (FALSE POSITIVE warning!)."""
import ast, json, pathlib

h = pathlib.Path.home() / ".hermes"
ACTIVE_6 = [
    "scan_registry.json",
    "llm_router.json",
    "queue_router.json",
    "app_core.json",
    "life_rhythm_core.json",
    "study_wife_core.json",
]
ACTIVE_STEMS = tuple(c.removesuffix(".json") for c in ACTIVE_6)
EXCLUDE_PREFIX = ("core_mesh", "export_core_map", "five_cores", "zero_core", "test_", "core_real_consumer_gate")
EXCLUDE_SUFFIX = ("_check.py",)
IO_NAMES = {"open", "load", "loads", "read_text", "read_bytes"}

def is_excluded(name: str) -> bool:
    return name.startswith(EXCLUDE_PREFIX) or name.endswith(EXCLUDE_SUFFIX)

def analyze(path: pathlib.Path):
    try:
        src = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return set(), set()
    # Pre-filter before ast.parse: skip files that do not mention any active core stem
    if not any(stem in src for stem in ACTIVE_STEMS):
        return set(), set()
    try:
        tree = ast.parse(src)
    except Exception:
        return set(), set()
    # Collect all called function names inside the module
    called = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name):
                called.add(node.func.id)
            elif isinstance(node.func, ast.Attribute):
                called.add(node.func.attr)

    def block_hits_io(nodes):
        has_io = False
        strs = set()
        for n in nodes:
            for sub in ast.walk(n):
                if isinstance(sub, ast.Call):
                    fn = sub.func
                    nm = fn.id if isinstance(fn, ast.Name) else (fn.attr if isinstance(fn, ast.Attribute) else "")
                    if nm in IO_NAMES:
                        has_io = True
                if isinstance(sub, ast.Constant) and isinstance(sub.value, str):
                    strs.add(sub.value)
        return strs if has_io else set()

    # Top-level statements excluding def/class definitions
    top_nodes = [n for n in tree.body if not isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))]
    live_strs = set(block_hits_io(top_nodes))
    unused_strs = set()

    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            body = node.body
            # skip docstring
            if body and isinstance(body[0], ast.Expr) and isinstance(body[0].value, ast.Constant):
                body = body[1:]
            s = block_hits_io(body)
            if not s:
                continue
            if node.name in called or node.name == "main":
                live_strs |= s
            else:
                unused_strs |= s
    return live_strs, unused_strs - live_strs

files = [p for p in list((h / "scripts").glob("*.py")) + list((h / "scripts/zr_modules").glob("*.py")) if not is_excluded(p.name)]
analyzed = [(p.name, *analyze(p)) for p in files]

live_map, unused_map = {}, {}
live_cnt = 0
for core in ACTIVE_6:
    lv = sorted({n for n, l, u in analyzed if any(core in s for s in l)})
    un = sorted({n for n, l, u in analyzed if any(core in s for s in u)})
    live_map[core] = lv
    if un:
        unused_map[core] = un
    if lv:
        live_cnt += 1

print(json.dumps({
    "gate": "core_real_consumer_gate_ast_v2_strict",
    "active_cores": len(ACTIVE_6),
    "live_consumed": live_cnt,
    "live_rate_pct": round(live_cnt * 100 / len(ACTIVE_6), 1),
    "live_consumers": live_map,
    "unused_helper_warnings": unused_map,
}, ensure_ascii=False))
