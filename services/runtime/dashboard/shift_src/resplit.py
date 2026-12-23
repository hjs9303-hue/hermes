#!/usr/bin/env python3
"""shift_src 재분리: 라이브 shift.html 을 정본(모듈+template)으로 다시 쪼갠다.

- 라이브의 본문 스크립트를 manifest 모듈 순서의 첫 코드줄(앵커)로 경계를 잡아 자른다.
- template.html = 라이브에서 본문만 자리표시로 바꾼 것.
- 결과: build.py 로 다시 조립하면 라이브와 바이트 단위로 같아진다.

사용: python3 resplit.py [--write]
"""
import datetime
import hashlib
import json
import pathlib
import re
import shutil
import sys

SRC = pathlib.Path(__file__).resolve().parent
DASH = SRC.parent
LIVE = DASH / "shift.html"
TEMPLATE = SRC / "template.html"
PLACEHOLDER = "/* @@SH-MODULE-BODY@@ */"
SLICE_RE = re.compile(r"^/\* --- 원문 (\d+)-(\d+)행: .* --- \*/$")
END = "/* @@SH-SLICE-END@@ */"
MAIN_RE = re.compile(r"(<script(?![^>]*src=)[^>]*>)(.*?)(</script>)", re.S)
STAMP = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")


def md5_text(s):
    return hashlib.md5(s.encode("utf-8")).hexdigest()


def module_first_line(path):
    cur = False
    for line in path.read_text(encoding="utf-8").split("\n"):
        if SLICE_RE.match(line):
            cur = True
            continue
        if cur and line.strip() == END:
            return None
        if cur and line.strip():
            return line.strip()
    return None


USAGE = "사용: python3 resplit.py [--write]  (무인자=읽기전용 검사, --write=재분리 쓰기)"


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if args in (["-h"], ["--help"]):
        print(USAGE)
        return 0
    if args not in ([], ["--write"]):
        print(USAGE, file=sys.stderr)
        return 2
    do_write = args == ["--write"]
    live = LIVE.read_text(encoding="utf-8")
    matches = list(MAIN_RE.finditer(live))
    if not matches:
        raise SystemExit("라이브에 인라인 스크립트가 없습니다")
    big = max(matches, key=lambda m: len(m.group(2)))
    body = big.group(2).split("\n")

    man = json.loads((SRC / "manifest.json").read_text(encoding="utf-8"))
    anchors, pos = [], 0
    for m in man["modules"]:
        fl = module_first_line(SRC / m["file"])
        if fl is None:
            raise SystemExit("모듈 %s 에 내용이 없습니다" % m["name"])
        idx = None
        for i in range(pos, len(body)):
            if body[i].strip() == fl:
                idx = i
                break
        if idx is None:
            pref = fl[:30]
            for i in range(pos, len(body)):
                if body[i].strip().startswith(pref):
                    idx = i
                    break
        if idx is None:
            raise SystemExit("앵커를 못 찾음: %s (%s)" % (m["name"], fl[:40]))
        anchors.append(idx)
        pos = idx + 1

    if anchors[0] != 0:
        print("경고: 첫 앵커가 0이 아님(%d). 앞부분을 core 로 붙입니다" % anchors[0])
        anchors[0] = 0

    bounds = anchors + [len(body)]
    parts, new_man = [], []
    for i, m in enumerate(man["modules"]):
        a, b = bounds[i], bounds[i + 1]
        seg = "\n".join(body[a:b])
        parts.append(seg)
        new_man.append({
            "name": m["name"],
            "file": m["file"],
            "range": [a + 1, b],
            "title": m.get("title", m["name"]),
            "lines": b - a,
        })

    body_joined = "\n".join(parts)
    if body_joined != big.group(2):
        raise SystemExit("재조립 본문이 원본과 다릅니다 — 중단")

    template = live[:big.start(2)] + PLACEHOLDER + live[big.end(2):]
    if template.replace(PLACEHOLDER, body_joined, 1) != live:
        raise SystemExit("template 재조립이 라이브와 다릅니다 — 중단")

    report = {
        "modules": len(new_man),
        "body_lines": body_joined.count("\n") + 1,
        "live_md5": md5_text(live),
        "resplit_md5": md5_text(template.replace(PLACEHOLDER, body_joined, 1)),
        "roundtrip_ok": md5_text(template.replace(PLACEHOLDER, body_joined, 1)) == md5_text(live),
        "written": False,
    }
    if not do_write:
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 0

    for i, m in enumerate(new_man):
        p = SRC / m["file"]
        if p.exists():
            shutil.copy2(p, p.with_name(p.name + ".bak_resplit_" + STAMP))
        a, b = m["range"]
        text = ("/* --- 원문 %d-%d행: %s --- */\n%s\n%s\n"
                % (a, b, m["title"], parts[i], END))
        p.write_text(text, encoding="utf-8")

    if TEMPLATE.exists():
        shutil.copy2(TEMPLATE, TEMPLATE.with_name(TEMPLATE.name + ".bak_resplit_" + STAMP))
    TEMPLATE.write_text(template, encoding="utf-8")

    man["modules"] = new_man
    man["source_md5"] = md5_text(live)
    man["resplit_at"] = datetime.datetime.now().isoformat(timespec="seconds")
    (SRC / "manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
    report["written"] = True
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
