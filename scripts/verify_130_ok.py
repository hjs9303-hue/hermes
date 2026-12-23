#!/usr/bin/env python3
"""261217-130 검증: _ticket_targets 가 readonly·files: 를 반영하는지 AST 로 함수만 떼어 확인.

factory_supervisor 는 import 만 해도 한 회차가 실제로 돌므로 절대 import 하지 않는다.
"""
import sys as _qdb_sys
if "/home/fred9303/.hermes/scripts" not in _qdb_sys.path:
    _qdb_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import qdb_query
import ast
import pathlib
import re
import sys

P = pathlib.Path("/home/fred9303/.hermes/scripts/factory_supervisor.py")
src = P.read_text(encoding="utf-8")
tree = ast.parse(src)

WANT = {"_ticket_targets", "_ticket_files_declared", "_is_readonly_ticket"}
nodes = [n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name in WANT]
ns = {"re": re}
mod = ast.Module(body=nodes, type_ignores=[])
exec(compile(ast.fix_missing_locations(mod), "<extract>", "exec"), ns)

CONFLICT = re.compile(r'([A-Za-z0-9_.-]+\.(?:html|js|py|css))')
ns["_CONFLICT_FILES_RE"] = CONFLICT
tt = ns["_ticket_targets"]

cases = []
# 1) files: 에 화이트리스트 밖 앱 파일
cases.append(("shift.html 선언", 'title: "x"\nfiles: "shift.html"', {"shift.html"}))
# 2) 여러 개 + 경로형
cases.append(("경로형 2개", 'files: "/home/fred9303/x/aptech.html, 01_script_00.js"', {"aptech.html", "01_script_00.js"}))
# 3) readonly 는 잠그지 않는다
cases.append(("readonly", 'readonly: true\nfiles: "server.py"\ntitle: "검수"', set()))
# 4) 선작업도 잠그지 않는다
cases.append(("선작업", 'title: "[선작업] 서버 점검 server.py"', set()))
# 5) 기존 화이트리스트 본문 스캔 유지
cases.append(("본문 화이트리스트", 'title: "고치기"\nserver.py 를 고친다', {"server.py"}))
# 6) files 없음 + 화이트리스트 없음 -> 빈 집합
cases.append(("대상 없음", 'title: "문서 정리"', set()))

bad = 0
for name, txt, want in cases:
    got = tt("261217-000_test.md", txt)
    ok = got == want
    if not ok:
        bad += 1
    print(("OK  " if ok else "FAIL") + " %-18s -> %s (기대 %s)" % (name, sorted(got), sorted(want)))

# 7) 실제 진행중/대기 티켓에 대해 새 판정이 겹침을 실제로 잡는지
B = pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐")
def read(p):
    return p.read_text(encoding="utf-8", errors="ignore")
doing = []
for d in (B / "진행중").iterdir():
    if d.is_dir():
        for f in d.glob("*.md"):
            if ".bak" in f.name or f.name.startswith("."):
                continue
            doing.append((d.name, f.name, read(f)))
busy = set()
for w, fn, t in doing:
    busy |= tt(fn, t)
print("진행중 %d건 busy = %s" % (len(doing), sorted(busy)))
waiting = qdb_query.list_paths(B, "대기")
blocked = []
for f in waiting:
    t = read(f)
    hit = tt(f.name, t) & busy
    if hit:
        blocked.append((f.name, sorted(hit)))
print("대기 %d건 중 파일 겹침으로 막히는 수 = %d" % (len(waiting), len(blocked)))
for b in blocked:
    print("   ", b)

print("VERDICT", "OK" if bad == 0 else "FAIL(%d)" % bad)
sys.exit(0 if bad == 0 else 1)
