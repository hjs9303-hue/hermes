#!/usr/bin/env python3
"""261220-1182 검증: run_standard.py 0원 선처리 2단 컨베이어(conveyor)."""
import json, os, subprocess, sys, tempfile, pathlib

S = "/home/fred9303/.hermes/scripts/run_standard.py"
ok = True

def chk(name, cond, extra=""):
    global ok
    print(("OK  " if cond else "FAIL"), name, extra)
    if not cond:
        ok = False

src = open(S, encoding="utf-8").read()
chk("cmd_conveyor 정의", "def cmd_conveyor(" in src)
chk("2단 분기 함수", "_conveyor_is_standard" in src and "_conveyor_run_verify" in src)
chk("로그 상수", "CONVEYOR_LOG" in src and "CONVEYOR_HANDOFF" in src)
chk("--apply 옵션", '"--apply"' in src)
chk("main 등록", '"conveyor": cmd_conveyor' in src)
chk("list 안내", "0원 선처리 2단 컨베이어" in src)
chk("import time", "\nimport time\n" in src)

r = subprocess.run([sys.executable, "-m", "py_compile", S], capture_output=True, text=True)
chk("py_compile", r.returncode == 0, (r.stderr or "")[:120])

r = subprocess.run([sys.executable, S, "conveyor", "--help"], capture_output=True, text=True, timeout=60)
chk("conveyor --help", r.returncode == 0 and "--apply" in (r.stdout or ""), "rc=%s" % r.returncode)

# 합성 3건: 통과(std) / 실패 / custom
T = pathlib.Path(tempfile.mkdtemp())
(T / "대기").mkdir()
def mk(name, meta):
    (T / "대기" / name).write_text("---\n" + meta + "\n---\n본문\n", encoding="utf-8")
mk("auto_261221-9999_a.md", 'id: "261221-9999"\nstatus: "대기"\ntitle: "정리 시험"\nrecipe: "3"\nverify_cmd: "true"\nfiles: "a.py"')
mk("auto_261221-9998_b.md", 'id: "261221-9998"\nstatus: "대기"\ntitle: "판단 필요"\nrecipe: "custom"\nverify_cmd: "true"')
mk("auto_261221-9997_c.md", 'id: "261221-9997"\nstatus: "대기"\ntitle: "정리 실패"\nrecipe: "2"\nverify_cmd: "false"')

sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import run_standard as rs
import argparse
a = argparse.Namespace(root=str(T), limit=10, timeout=10, who="x", apply=False)
rc = rs.cmd_conveyor(a)
chk("dry-run rc 0", rc == 0)

# log 확인: 합성 root 로 돌려도 로그가 공용이므로 개수는 함수 반환 대신 히스토리 jsonl 로
r2 = subprocess.run([sys.executable, S, "conveyor", "--root", str(T), "--limit", "10"],
                    capture_output=True, text=True, timeout=120)
try:
    j = json.loads((r2.stdout or "").strip().splitlines()[-1])["conveyor"]
except Exception:
    j = {}
chk("합성 통과 1건", j.get("standard_ok") == 1, str(j))
chk("합성 실패 1건 인계", j.get("handoff_fail") >= 1, str(j))
chk("합성 custom 1건 인계", j.get("handoff_custom") >= 1, str(j))
chk("dry-run 은 done 0", j.get("done") == 0, str(j))

print("VERDICT", "OK" if ok else "FAIL")
raise SystemExit(0 if ok else 1)
