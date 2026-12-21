#!/usr/bin/env python3
"""고아/시험 페이지 재유입 + 접속 카운터 검수 패턴 (261221 단순화 담당A, muse_4).
zero_routines r40 이 정기 실행. --apply 를 받아도 읽기 전용.
규칙: dashboard 루트에 *-test.html·*_test.html·*_demo.html·home2.html 재유입 금지
      (예외 music_test.html = music_src/build.py 스테이징 게이트 전용),
      아카이브 매니페스트 존재, 카운터 상태 파일 존재·파싱 가능.
"""
import json, os, re, sys
DASH = os.path.expanduser("~/.hermes/services/runtime/dashboard")
ARCH = os.path.expanduser("~/.hermes/archive/orphan_pages_20261221")
STATE = os.path.expanduser("~/.hermes/state/app_access_counts.json")
EXEMPT = {"music_test.html"}
def main():
    bad = []
    for f in sorted(os.listdir(DASH)):
        if f.endswith(".html") and f not in EXEMPT and re.search(r"(-test|_test|_demo)\.html$|^home2\.html$", f):
            bad.append("루트 재유입: " + f)
    if not os.path.exists(os.path.join(ARCH, "MANIFEST.md")):
        bad.append("아카이브 매니페스트 없음")
    apps = 0
    try:
        apps = len(json.load(open(STATE, encoding="utf-8")).get("apps", {}))
    except Exception as e:
        bad.append("카운터 상태 읽기 실패: %s" % e)
    root_n = len([f for f in os.listdir(DASH) if f.endswith(".html")])
    ok = not bad
    print("ORPHAN_GUARD %s root_html=%d counter_apps=%d %s" %
          ("OK" if ok else "NG", root_n, apps, "; ".join(bad)))
    return 0 if ok else 1
if __name__ == "__main__":
    sys.exit(main())
