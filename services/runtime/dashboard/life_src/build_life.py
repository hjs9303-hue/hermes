#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""생활앱 조립: life_src/template.html + life_src/modules/*.js → dashboard/life.html
   사용: python3 build_life.py --dist (테스트페이지) / --write (라이브)
   261217-122: 집안 관리(40)·돈 흐름(50) 모듈 추가.
   261217-124: 유주 기록(60) 모듈 추가.
"""
import pathlib
import sys

SRC = pathlib.Path(__file__).resolve().parent
DASH = SRC.parent
TEMPLATE = SRC / "template.html"
OUT = DASH / "life.html"
PLACEHOLDER = "/* @@LIFE-BODY@@ */"
ORDER = ["00-core.js", "10-home.js", "20-schedule.js", "30-nav.js",
         "40-home-manage.js", "50-money.js", "60-yuju.js"]


def main():
    parts = []
    for name in ORDER:
        p = SRC / "modules" / name
        parts.append(p.read_text(encoding="utf-8"))
    body = "\n\n".join(parts)
    tpl = TEMPLATE.read_text(encoding="utf-8")
    if PLACEHOLDER not in tpl:
        raise SystemExit("placeholder missing")
    html = tpl.replace(PLACEHOLDER, body, 1)
    dist = SRC / "dist" / "life.html"
    if "--dist" in sys.argv:
        # 테스트페이지에만 반영 (라이브는 손대지 않음)
        dist.parent.mkdir(parents=True, exist_ok=True)
        dist.write_text(html, encoding="utf-8")
        print("wrote dist", dist, len(html))
    elif "--write" in sys.argv:
        OUT.write_text(html, encoding="utf-8")
        dist.parent.mkdir(parents=True, exist_ok=True)
        dist.write_text(html, encoding="utf-8")
        print("wrote", OUT, len(html))
    else:
        print("dry", len(html))


if __name__ == "__main__":
    main()
