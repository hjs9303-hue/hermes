#!/usr/bin/env python3
"""lane_cap_selftest.py — 261221-49 레인 상한 실행 검사 (2단)."""
import sys, os, py_compile
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lane_cap as m

assert m.band(4.0) == "full" and m.cap(total=6, load1=4.0)["cap"] == 6, "full"
h = m.cap(total=6, load1=8.0)
assert h["band"] == "half" and h["cap"] == 3, ("half", h)
o = m.cap(total=6, load1=12.0)
assert o["band"] == "off" and o["cap"] == 0, ("off", o)
assert m.allows(0, load1=12.0) and m.allows(1, load1=12.0), "긴급 통과"
assert not m.allows(2, load1=12.0), "일반 차단"
assert m.allows(2, load1=8.0) and m.allows(2, load1=4.0), "full/half 일반 통과"
py_compile.compile(os.path.join(os.path.dirname(os.path.abspath(__file__)), "lane_runner.py"), doraise=True)
print("lane_cap selftest OK")
