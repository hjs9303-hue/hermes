#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261221 auto-discovery-2d9252d1 검증: 구조 티켓 files 중복 점검 스크립트 + 판정."""
import json, subprocess, sys
from pathlib import Path

S = Path.home() / ".hermes/scripts/struct_ticket_merge_check.py"
fails = []
def chk(name, cond, det=""):
    print(("PASS " if cond else "FAIL ") + name + (" — " + str(det)[:200] if det else ""))
    if not cond: fails.append(name)

chk("스크립트 존재", S.exists())
r = subprocess.run([sys.executable, str(S), "--json"], capture_output=True, text=True, timeout=60)
chk("실행 rc0", r.returncode == 0, r.stderr[-200:])
d = json.loads(r.stdout)
chk("구조 티켓 집계", d["structural_tickets"] >= 1, d["structural_tickets"])
chk("files 없는 티켓 따로 셈", isinstance(d["without_files"], list) and len(d["without_files"]) == d["structural_tickets"] - d["with_files"])
chk("묶음 판정 있음", "verdict" in d and len(d["verdict"]) > 0, d["verdict"])

# 합성 시험: 임시 큐로 같은 files 3건 / 다른 files 1건 / files 없음 1건
import tempfile, shutil, importlib.util
with tempfile.TemporaryDirectory() as td:
    for sub in ("대기", "보류"):
        (Path(td) / sub).mkdir()
    def mk(folder, tid, files):
        fm = "---\nid: \"%s\"\nproject: \"협업관제_큐구조\"\npriority: \"1\"\ntitle: \"t %s\"\nfiles: \"%s\"\n---\n본문\n" % (tid, tid, files)
        (Path(td) / folder / ("auto_%s.md" % tid)).write_text(fm, encoding="utf-8")
    mk("대기", "T1", "a.py,b.py")
    mk("대기", "T2", "a.py, b.py")
    mk("보류", "T3", "a.py,b.py")
    mk("대기", "T4", "c.py")
    mk("대기", "T5", "")
    spec = importlib.util.spec_from_file_location("stmc", str(S))
    m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    m.QUEUE = td
    rows = m.collect()
    g = m.groups(rows)
    chk("합성: 같은 files 3건이 한 묶음", list(g.values()) == [["T1", "T2", "T3"]] or sorted(list(g.values())[0]) == ["T1", "T2", "T3"], g)
    chk("합성: 다른 files·빈 files 는 묶음 아님", len(g) == 1 and len(rows) == 5, (len(g), len(rows)))
print("VERDICT", "OK" if not fails else "FAIL " + ",".join(fails))
sys.exit(0 if not fails else 1)
