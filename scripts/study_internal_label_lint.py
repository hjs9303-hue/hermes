#!/usr/bin/env python3
# 공부앱 화면 내부 표기 검수: 보이는 글에 주석 표기·내부 파일명·TODO가 있으면 실패
# 숨은 정보 칸(source·note·*_asset 등)의 파일명은 화면에 안 보이므로 오탐 제외 (261219-STQA3)
import pathlib, sys, re, json
D = pathlib.Path.home() / ".hermes/services/runtime/dashboard"
SKIP_KEYS = {"source", "note", "file", "path", "url", "id", "key", "asset", "diagram_file", "diagram_png", "linked_diagram"}  # 261220-1125: 숨은 도식 자산 칸
PATTERNS = [
    ("html주석", re.compile(r"<!--")),
    # 261220-ss1342·261220-1217: 값에 보이는 파일명 확장자를 넓힌다
    # 261220-1414: 한글이 붙어도(자료.json입니다) 잡되 jsonx 같은 다른 확장자는 제외
    ("내부파일명", re.compile(r"[\w\-]+\.(?:json|js|py|html|md|css|txt|pdf|db|sqlite|png|jpg|jpeg|svg|zip|webp|gif|mp3|mp4|xlsx|docx|pptx|hwpx|hwp)(?![A-Za-z0-9])", re.I)),
    # 261220-ss1342: 소문자 작업표기도 잡는다 / 261220-1414: TODO입니다도 잡는다
    ("작업표기", re.compile(r"\b(?:TODO|FIXME|XXX)(?![A-Za-z0-9_])", re.I)),
]
KEY_PATTERNS = [x for x in PATTERNS if x[0] in ("html주석", "작업표기")]

def walk(o, key="", depth=0):
    # 261220-S2105D: 아주 깊게 중첩된 자료에서 재귀로 죽지 않게 깊이를 제한한다
    if depth > 100:
        yield ("__deep__", "")
        return
    if key in SKIP_KEYS or key.endswith("_asset"):
        return
    if isinstance(o, dict):
        for k, v in o.items():
            # 261220-ss1342: 키의 작업표기는 보이므로 검사한다(파일명 키는 오탐이라 제외)
            if str(k) not in SKIP_KEYS and not str(k).endswith("_asset"):
                yield ("__key__", str(k))
            yield from walk(v, str(k), depth + 1)
    elif isinstance(o, list):
        for v in o:
            yield from walk(v, key, depth + 1)
    elif isinstance(o, str):
        yield o

def check_file(p):
    try:
        data = json.loads(p.read_text(errors="ignore"))
    except Exception:
        return [p.name + ": json읽기실패"]
    # 261220-1414: 본문이 숫자·글자·참값 같은 모양이면 공부 자료가 아니므로 통과시키지 않는다
    if not isinstance(data, (dict, list)):
        return [p.name + ": 본문모양깨짐"]
    bad = []
    try:
        for item in walk(data):
            if isinstance(item, tuple) and item[0] == "__deep__":
                bad.append(p.name + ": 너무깊은중첩")
                break
            if isinstance(item, tuple):
                s, pats = item[1], KEY_PATTERNS
            else:
                s, pats = item, PATTERNS
            for label, pat in pats:
                if pat.search(s):
                    bad.append(p.name + ": " + label)
                    break
    except RecursionError:
        return [p.name + ": 너무깊은중첩"]
    return bad

USAGE = "사용법: study_internal_label_lint.py [--help]  (인자 없이 실행하면 공부앱 내부 표기 검수)"

def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv in (["--help"], ["-h"]):
        print(USAGE)
        return 0
    if argv:
        print("모르는 인자: " + " ".join(argv), file=sys.stderr)
        print(USAGE, file=sys.stderr)
        return 2
    files = sorted((D / "static/study_modules/data").glob("*.json"))
    if not files:
        print("FAIL 검사 대상 json 0건")
        return 1
    bad = []
    for p in files:
        bad += check_file(p)
    print("FAIL " + ", ".join(bad) if bad else "OK 내부 표기 노출 0건")
    return 1 if bad else 0

if __name__ == "__main__":
    sys.exit(main())
