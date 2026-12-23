#!/usr/bin/env python3
# 공부앱 레이아웃 검수: install.css 가로넘침·잘림 방지 규칙이 있는지 본다 (261219-ST82B)
# 인자 없음=검수, -h/--help=사용법만, 그 밖 인자는 rc2로 검수하지 않는다.
import pathlib, re, sys

USAGE = "사용법: python3 study_layout_check.py  (인자 없음=검수, -h/--help=사용법만)"


# 261220-1405: 인쇄전용·엉뚱한 선택자 속 규칙은 화면 규칙으로 인정하지 않는다
NEED = [
    ("overflow-x:hidden", ("html", "body")),
    ("table-layout:fixed", ("table",)),
    ("white-space:normal!important", ("th", "td")),
    ("word-break:keep-all", ("th", "td")),
    ("min-width:0!important", ("table", "th", "td")),
]


def _strip_print(css):
    out, i = [], 0
    while True:
        m = re.search(r"@media[^{]*\bprint\b[^{]*\{", css[i:], re.I)
        if not m:
            out.append(css[i:])
            return "".join(out)
        out.append(css[i:i + m.start()])
        j, depth = i + m.end(), 1
        while j < len(css) and depth:
            depth += (css[j] == "{") - (css[j] == "}")
            j += 1
        i = j


def check_css(css):
    live = re.sub(r"/\*.*?\*/", "", css, flags=re.S)
    live = _strip_print(live)
    blocks = []
    for sel, body in re.findall(r"([^{}]+)\{([^{}]*)\}", live):
        # 261220-1480: 선언은 정확히 일치할 때만 인정한다(hiddenx 같은 깨진 값 제외)
        decls = set()
        for decl in body.split(";"):
            d = re.sub(r"\s*:\s*", ":", decl.strip().lower())
            d = re.sub(r"\s+(!important)$", r"\1", d)
            if d:
                decls.add(d)
                # !important가 붙은 같은 선언도 인정한다(규칙 자체가 !important를 요구하면 위 정확 일치로만 본다)
                if d.endswith("!important"):
                    decls.add(d[:-len("!important")])
        blocks.append((sel, decls))
    def _tag_ok(sel, tags):
        # 261220-1480: .body 같은 클래스 이름은 태그 선택자가 아니다
        for part in sel.split(","):
            for compound in re.split(r"[\s>+~]+", part.strip()):
                m = re.match(r"([a-zA-Z][\w-]*)", compound)
                if m and m.group(1).lower() in tags:
                    return True
        return False
    bad = []
    for rule, tags in NEED:
        ok = any(rule in decls and _tag_ok(sel, tags) for sel, decls in blocks)
        if not ok:
            bad.append(rule)
    return bad


def main():
    if sys.argv[1:] in (["-h"], ["--help"]):
        print(USAGE)
        return 0
    if sys.argv[1:]:
        print(USAGE)
        return 2
    try:
        css = pathlib.Path.home().joinpath(".hermes/services/runtime/dashboard/static/study_modules/css/install.css").read_text()
    except OSError as e:
        print("세로깨짐·가로넘침·잘림·겹침 검수 실패", ["install.css 읽기 실패: " + str(e)])
        return 1
    bad = check_css(css)
    print("세로깨짐·가로넘침·잘림·겹침 검수", "실패" if bad else "통과", bad)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
