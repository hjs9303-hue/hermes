# -*- coding: utf-8 -*-
import sys
def CHECK():
    import re, os
    p = "/home/fred9303/.hermes/services/runtime/dashboard/music_src/template.html"
    if not os.path.exists(p):
        return False, "template.html 없음"
    s = open(p, encoding="utf-8").read()
    # f-lyr.open 배경을 !important 로 고정하면 JS lyrTint 가 못 이긴다
    hard = len(re.findall(r"\.f-lyr\.open\{[^}]*background:[^;]*!important", s))
    hard += len(re.findall(r"\.full\.lyr-on \.f-lyr\.open\{[^}]*background:[^;]*!important", s))
    has_tint = "lyrTint" in s or os.path.exists("/home/fred9303/.hermes/services/runtime/dashboard/music_src/modules/02-lyrics.js")
    ok = hard == 0
    return ok, "f-lyr 배경 !important 고정=%d개 (0이어야 JS 색이 보임)" % hard
def main():
    ok, msg = CHECK()
    print(("OK " if ok else "FAIL ") + msg)
    return 0 if ok else 1
if __name__ == "__main__":
    sys.exit(main())
