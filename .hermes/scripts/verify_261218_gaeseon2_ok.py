import os, subprocess, sys, tempfile, time

def run():
    S = os.path.expanduser("~/.hermes/scripts")
    p = os.path.join(S, "queue_board.py")
    r = subprocess.run([sys.executable, "-m", "py_compile", p], capture_output=True, text=True)
    print("py_compile rc", r.returncode, r.stderr[:300])

    # ---- 단위 시험: 함수만 ast 로 떼어낸다(import 부작용 회피) ----
    import ast
    src = open(p, encoding="utf-8").read()
    tree = ast.parse(src)
    want = {"_reentry_done_only", "_resolve_target_name", "_prune_stale_reservations", "_fix_target_files"}
    nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in want]
    print("found funcs", sorted(n.name for n in nodes))

    # 가짜 티켓으로 _reentry_done_only 시험 (norm_who, Path 만 있으면 됨)
    ns = {"Path": __import__("pathlib").Path, "os": os, "time": time, "_norm_who": lambda s: str(s or "").strip().lower(), "_TARGET_SEARCH_ROOTS": ("~/.hermes/services/runtime/dashboard", "~/.hermes/scripts")}
    mod = ast.Module(body=nodes, type_ignores=[])
    exec(compile(mod, "qb_funcs", "exec"), ns)

    with tempfile.NamedTemporaryFile("w", suffix=".md", delete=False, encoding="utf-8") as f:
        f.write("summary: 완료 기록 있음\n- 앱 검수: PASS\n")
        tp = f.name
    ok1 = ns["_reentry_done_only"]({"rework_from": "keyring_2"}, tp, "keyring_2") is True
    ok2 = ns["_reentry_done_only"]({"rework_from": "keyring_2"}, tp, "other") is False
    print("reentry same-owner", ok1, "other", ok2)

    got = ns["_resolve_target_name"]("queue_board.py")
    print("resolve queue_board.py ->", got[:60])

    d = ns["_prune_stale_reservations"](dry=True)
    print("stale reservations (dry):", d)

    print("RESULT", "PASS" if (r.returncode == 0 and ok1 and ok2 and got) else "FAIL")
    return 0 if (r.returncode == 0 and ok1 and ok2 and got) else 1

if __name__ == "__main__":
    sys.exit(run())
