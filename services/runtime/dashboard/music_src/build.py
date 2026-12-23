#!/usr/bin/env python3
"""MuseWave build: template.html + modules/*.js -> music.html.

Single source of truth:
- HTML/CSS and small tail scripts: music_src/template.html
- Main inline script: music_src/modules/*.js
- music.html is generated output. Direct edits are detected against
  manifest.source_md5 and --write refuses to overwrite them.
"""
import datetime
import hashlib
import os
import json
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

SRC = pathlib.Path(__file__).resolve().parent
DASH = SRC.parent
LIVE = DASH / "music.html"
TEMPLATE = SRC / "template.html"
OUT = SRC / "dist" / "music.html"
PLACEHOLDER = "/* @@MW-MODULE-BODY@@ */"
SLICE_RE = re.compile(r"^/\* --- 원문 (\d+)-(\d+)행: .* --- \*/$")
END = "/* @@MW-SLICE-END@@ */"
MAIN_RE = re.compile(r"(<script(?![^>]*src=)[^>]*>)(.*?)(</script>)", re.S)


STYLE_RE = re.compile(r"<style[^>]*>(.*?)</style>", re.S)
INCLUDE_RE = re.compile(r"<!-- @@MW-INCLUDE:([A-Za-z0-9_./-]+)@@ -->")

def _expand_includes(template):
    """261219-MODSEP1: template.html 의 불러오기 자리만 남기고 기능 조각은 parts/ 파일이 원본이다.
    조각을 원래 자리에 그대로 끼워 넣으므로 조립 결과는 분리 전과 바이트 단위로 같다."""
    def _repl(m):
        p = (SRC / m.group(1)).resolve()
        if SRC.resolve() not in p.parents:
            raise ValueError(f"include 경로 이탈: {m.group(1)}")
        return p.read_text(encoding="utf-8")
    return INCLUDE_RE.sub(_repl, template)


def md5_text(s):
    return hashlib.md5(s.encode("utf-8")).hexdigest()


def _write_hashed_asset(dist_dir, prefix, ext, content):
    h = hashlib.md5(content.encode("utf-8")).hexdigest()[:8]
    name = f"{prefix}-{h}.{ext}"
    # 261220-1207: 옛 해시 자산을 지우지 않는다. 검사만 조립해도 라이브가
    # 가리키는 옛 번들이 사라져 본문 스크립트 404 빈 화면이 됐다.
    (dist_dir / name).write_text(content, encoding="utf-8")
    return name


def _inline_local_assets(html):
    """261221-PUBFIX: pages.dev 공개 프록시가 /static/*·/shared_tokens.css 를
    401(pin_required)로 막아 공용 CSS/JS 19건이 죽었다(공부앱 사고와 같은 원인).
    핵심 CSS/JS 인라인 원칙: 로컬 stylesheet/script 참조를 파일 내용으로 바꿔
    같은 자리에 인라인한다. 폰트(https)만 외부로 남는다.
    script의 data-* 속성(pwa-install 등)은 document.currentScript로 읽으므로 남긴다."""
    def _read(url):
        rel = url.split("?")[0].lstrip("/")
        if rel.startswith("music-app/"):
            rel = rel[len("music-app/"):]
        fp = DASH / rel
        return rel, fp.read_text(encoding="utf-8")
    def _css(m):
        rel, css = _read(m.group(1))
        return '<style data-inline="%s">\n%s\n</style>' % (rel, css.replace("</style", "<\\/style"))
    html = re.sub(r'<link[^>]+rel="stylesheet"[^>]+href="(/[^"]+)"[^>]*>', _css, html)
    html = re.sub(r'<link[^>]+href="(/[^"]+\.css[^"]*)"[^>]+rel="stylesheet"[^>]*>', _css, html)
    def _js(m):
        attrs = m.group(1)
        url = re.search(r'\bsrc="([^"]+)"', attrs).group(1)
        if not url.startswith("/"):
            return m.group(0)
        rel, js = _read(url)
        keep = "".join(' %s="%s"' % kv for kv in
                       re.findall(r'(data-[a-z-]+)="([^"]*)"', attrs))
        return '<script data-inline="%s"%s>\n%s\n</script>' % (
            rel, keep, js.replace("</script", "<\\/script"))
    html = re.sub(r'<script([^>]*\bsrc="[^"]+"[^>]*)>\s*</script>', _js, html)
    return html


def _music_qa_guard(html):
    """261222-MUSIC-005: 화면에 보이는 글에 [object Object]·내부 경로가 새면 라이브 반영을 막아요.
    MUSIC_QA_GUARD_V1=0 이면 끔. 주석·스크립트·스타일은 화면 글자가 아니라서 뺀다."""
    if os.environ.get("MUSIC_QA_GUARD_V1", "1") == "0":
        return []
    visible = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    visible = re.sub(r"<(script|style)\b[^>]*>.*?</\1>", "", visible, flags=re.S | re.I)
    defects = []
    if "[object Object]" in visible:
        defects.append("lyric_object_leak")
    for bad in ("/mnt/nas", ".hermes", "NAS 서버"):
        if bad in visible:
            defects.append("internal_term:" + bad)
    return defects


def _externalize_assets(template, body, dist_dir):
    """261221-PUBFIX: 해시 자산 파일은 호환용으로 계속 쓰되, HTML에는
    링크 대신 내용을 인라인한다(공개 경로에서 자산이 막혀도 카드·버튼 유지)."""
    dist_dir.mkdir(parents=True, exist_ok=True)
    js_name = _write_hashed_asset(dist_dir, "mw-app", "js", body)

    marker = "web-polish.css"
    split_pos = template.find(marker)
    if split_pos < 0:
        split_pos = template.find("</head>")
    if split_pos < 0:
        split_pos = len(template)

    base_css, ext_css = [], []
    first_base_inserted = False

    def _repl(m):
        nonlocal first_base_inserted
        css = (m.group(1) or "").strip()
        if m.start() < split_pos:
            if css:
                base_css.append(css)
            if not first_base_inserted:
                first_base_inserted = True
                return "__MW_STYLE_BASE_LINK__"
            return ""
        if css:
            ext_css.append(css)
        return ""

    out = STYLE_RE.sub(_repl, template)
    if base_css:
        base_name = _write_hashed_asset(dist_dir, "mw-style-base", "css", "\n".join(base_css))
        out = out.replace("__MW_STYLE_BASE_LINK__",
                          '<style data-inline="mw-style-base">\n' + "\n".join(base_css).replace("</style", "<\\/style") + "\n</style>", 1)
    else:
        out = out.replace("__MW_STYLE_BASE_LINK__", "", 1)

    if ext_css:
        ext_name = _write_hashed_asset(dist_dir, "mw-style-ext", "css", "\n".join(ext_css))
        ext_link = '<style data-inline="mw-style-ext">\n' + "\n".join(ext_css).replace("</style", "<\\/style") + "\n</style>\n"
        if "</head>" in out:
            out = out.replace("</head>", ext_link + "</head>", 1)
        else:
            out = ext_link + out

    inline_tag = f"<script>{PLACEHOLDER}</script>"
    if inline_tag in out:
        out = out.replace(inline_tag, "<script>\n" + body.replace("</script", "<\\/script") + "\n</script>", 1)
    else:
        out = out.replace(PLACEHOLDER, body, 1)
    return _inline_local_assets(out)


USAGE = """usage: build.py [--check | --dist | --write | --test-only]

음악앱(music.html) 조립 도구.

  (인자 없음)  검사만: 조립 결과를 계산해 dist/music.html 에 쓰고 결과만 보고
  --check      위와 같음(검사만). 라이브(music.html)는 건드리지 않음
  --dist       dist 합본만 씀. 라이브는 그대로
  --write      dist 합본 + 라이브(music.html) 교체
               (백업·문법·크기·테스트 페이지 게이트를 모두 통과할 때만)
  --test-only  테스트 페이지(music_test.html)에만 반영하고 라이브는 유지
  -h, --help   이 사용법만 보여 주고 끝냄(조립·쓰기 없음)

모르는 인자이거나 도움말이 다른 인자와 섞이면 사용법만 stderr 로 내고
아무것도 조립·기록하지 않은 채 rc=2 로 끝납니다.
"""

KNOWN_ARGS = ("--check", "--dist", "--write", "--test-only")
HELP_ARGS = ("-h", "--help")


def _arg_gate(argv):
    """261220-139: 조립·쓰기보다 먼저 인자를 검사한다.

    반환값 None 이면 정상 진행, 숫자면 그 값을 종료코드로 쓴다.
    """
    args = list(argv[1:])
    unknown = [a for a in args if a not in KNOWN_ARGS and a not in HELP_ARGS]
    if any(a in HELP_ARGS for a in args):
        if len(args) == 1:
            sys.stdout.write(USAGE)
            return 0
        bad = unknown or [a for a in args if a not in HELP_ARGS]
        sys.stderr.write("build.py: 도움말(-h/--help)은 단독으로만 쓸 수 있습니다: %s\n\n"
                         % " ".join(bad))
        sys.stderr.write(USAGE)
        return 2
    if unknown:
        sys.stderr.write("build.py: 모르는 인자: %s\n\n" % " ".join(unknown))
        sys.stderr.write(USAGE)
        return 2
    return None


def main():
    _gate_rc = _arg_gate(sys.argv)
    if _gate_rc is not None:
        return _gate_rc
    man = json.loads((SRC / "manifest.json").read_text(encoding="utf-8"))
    if not TEMPLATE.exists():
        print(json.dumps({"written": False, "why": "template.html 없음"}, ensure_ascii=False))
        return 2
    template = _expand_includes(TEMPLATE.read_text(encoding="utf-8"))
    if PLACEHOLDER not in template:
        print(json.dumps({"written": False, "why": "template 자리표시 없음"}, ensure_ascii=False))
        return 2

    # Marker line ranges are informational only; pieces are matched by
    # manifest order within each module so edits that add/remove lines
    # do not break the next build.
    by_module = {}
    for m in man["modules"]:
        found, cur, buf = [], None, []
        for line in (SRC / m["file"]).read_text(encoding="utf-8").split("\n"):
            mm = SLICE_RE.match(line)
            if mm:
                cur, buf = (int(mm.group(1)), int(mm.group(2))), []
            elif cur is not None and line == END:
                found.append("\n".join(buf))
                cur, buf = None, []
            elif cur is not None:
                buf.append(line)
        by_module[m["name"]] = found

    sections = man["sections"]
    counters = {}
    ordered = []
    slice_owner = {}
    for s in sections:
        mod = s.get("mod")
        idx = counters.get(mod, 0)
        counters[mod] = idx + 1
        if mod not in by_module or idx >= len(by_module[mod]):
            print(json.dumps({"written": False, "why": f"모듈 조각 없음 {mod} #{idx}"}, ensure_ascii=False))
            return 2
        ordered.append(by_module[mod][idx])
        slice_owner[(s["a"], s["b"])] = next(m["file"] for m in man["modules"] if m["name"] == mod)
    pieces = {(s["a"], s["b"]): p for s, p in zip(sections, ordered)}
    body = "\n".join(ordered)
    # 261220-1207: 라이브 본문은 인라인이 아니라 해시 번들 파일이다.
    # 조립 전에 라이브가 가리키는 번들을 읽어 어긋남 판정에 쓴다.
    live = LIVE.read_text(encoding="utf-8") if LIVE.exists() else ""
    live_inline = ""
    _ref = re.search(r"/music-app/(mw-app-[a-f0-9]+\.js)", live)
    if _ref and (OUT.parent / _ref.group(1)).exists():
        live_inline = (OUT.parent / _ref.group(1)).read_text(encoding="utf-8")
    if not live_inline:
        # 261221-PUBFIX: 인라인 라이브에서는 가장 큰 인라인 script가 본문이다
        _cands = [m.group(2) for m in MAIN_RE.finditer(live)]
        live_inline = max(_cands, key=len).strip("\n") if _cands else ""
        live_inline = live_inline.replace("<\\/script", "</script")
    newhtml = _externalize_assets(template, body, OUT.parent)
    live_md5 = md5_text(live)
    baseline_md5 = man.get("source_md5", "")
    live_changed = bool(baseline_md5 and live_md5 != baseline_md5)

    modules_drift = {}
    for mod in [x["file"] for x in man["modules"]]:
        miss = [f"{a}-{b}" for (a, b), owner in slice_owner.items()
                if owner == mod and pieces[(a, b)].strip() and pieces[(a, b)].strip() not in live_inline]
        if miss:
            modules_drift[mod] = miss

    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(newhtml, encoding="utf-8")
    result = {
        "slices": len(pieces),
        "modules_drift": modules_drift,
        "body_md5_expected": man.get("body_md5"),
        "body_md5_rebuilt": md5_text(body),
        "body_identical": body == live_inline,
        "html_identical_to_live": newhtml == live,
        "live_changed_since_baseline": live_changed,
        "live_md5": live_md5,
        "baseline_md5": baseline_md5,
        "template_md5": md5_text(template),
        "out": str(OUT),
        "out_bytes": OUT.stat().st_size,
        "written": False,
    }

    # 261216-307: --dist 는 dist 합본만 쓴다. 라이브(music.html)는 release.py promote 로만 바뀐다.
    if "--dist" in sys.argv:
        result["written"] = True
        result["target"] = "dist"
        result["why"] = "dist 합본만 씀(라이브 그대로)"
        print(json.dumps(result, ensure_ascii=False, indent=1))
        return 0

    if "--write" not in sys.argv:
        result["why"] = "검사만 (--write 없음)"
        print(json.dumps(result, ensure_ascii=False, indent=1))
        return 0

    _qa_defects = _music_qa_guard(newhtml)
    if _qa_defects:
        result["ok"] = False
        result["why"] = "차단(음악 QA 가드: " + ", ".join(_qa_defects) + ")"
        result["qa_defects"] = _qa_defects
        print(json.dumps(result, ensure_ascii=False, indent=1))
        return 5

    if live_changed:
        result["why"] = "라이브 직접 수정 감지 — 덮어쓰지 않음. 모듈/템플릿에 먼저 합치거나 reslice로 기준을 다시 잡으세요"
        print(json.dumps(result, ensure_ascii=False, indent=1))
        return 3

    node = shutil.which("node")
    if node:
        with tempfile.NamedTemporaryFile("w", suffix=".js", encoding="utf-8", delete=False) as f:
            f.write(body)
            tmp = f.name
        chk = subprocess.run([node, "--check", tmp], capture_output=True, text=True, timeout=60)
        pathlib.Path(tmp).unlink(missing_ok=True)
        if chk.returncode != 0:
            result["why"] = "JS 문법 오류 — 라이브에 쓰지 않음"
            result["syntax_error"] = (chk.stderr or chk.stdout)[-500:]
            print(json.dumps(result, ensure_ascii=False, indent=1))
            return 4

    today = datetime.date.today()
    bak_dir = pathlib.Path.home() / ".hermes" / "backups" / "dashboard" / today.isoformat()
    bak_dir.mkdir(parents=True, exist_ok=True)
    bak = bak_dir / f"music.html.bak_{datetime.datetime.now():%Y%m%d_%H%M%S}"
    if LIVE.exists():
        shutil.copy2(LIVE, bak)
    # LIVE_PROTECT_GATE: 모듈 JS 문법 통과 + 크기 70% 이상일 때만 라이브 교체
    import subprocess as _sp
    import tempfile as _tf
    with _tf.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as _tmp:
        _tmp.write(body)
        _tmp_path = _tmp.name
    _r = _sp.run(["node", "--check", _tmp_path], capture_output=True, text=True)
    pathlib.Path(_tmp_path).unlink(missing_ok=True)
    if _r.returncode != 0:
        result["ok"] = False
        result["why"] = f"차단(빌드 합본 JS 문법 오류: {_r.stderr.strip()[:160]})"
        print(json.dumps(result, ensure_ascii=False))
        return 1
    if LIVE.exists() and len(newhtml.encode("utf-8")) < LIVE.stat().st_size * 0.7:
        result["ok"] = False
        result["why"] = f"차단(빌드 크기 급감: {len(newhtml.encode('utf-8'))} < 70% of {LIVE.stat().st_size})"
        print(json.dumps(result, ensure_ascii=False))
        return 1
    # TEST_PAGE_STAGING_GATE: 먼저 테스트 페이지(music_test.html)에 배포 -> 실제 8082 200 확인 -> 통과 시만 라이브 승격
    TEST_PAGE = LIVE.with_name("music_test.html")
    TEST_PAGE.write_text(newhtml, encoding="utf-8")
    import urllib.request as _ur
    try:
        _resp = _ur.urlopen("http://127.0.0.1:8082/music_test.html", timeout=3)
        _body = _resp.read()
        if _resp.status != 200 or len(_body) < (LIVE.stat().st_size * 0.7 if LIVE.exists() else 100000):
            raise RuntimeError(f"test_page_bad status={_resp.status} len={len(_body)}")
    except Exception as _ex:
        result["ok"] = False
        result["why"] = f"차단(테스트 페이지 검증 실패 — 라이브 무변경 유지: {_ex})"
        print(json.dumps(result, ensure_ascii=False))
        return 1
    if "--test-only" in sys.argv:
        result["ok"] = True
        result["why"] = "테스트 페이지(/music_test.html) 반영·검증 통과 (라이브 유지)"
        print(json.dumps(result, ensure_ascii=False))
        return 0
    if LIVE.exists():
        import os as _os, shutil as _sh
        _os.chmod(LIVE, 0o644)
        _sh.copy2(LIVE, LIVE.with_name("music.html.bak_prebuild"))
    LIVE.write_text(newhtml, encoding="utf-8")
    import os as _os
    _os.chmod(LIVE, 0o444)

    # Refresh manifest so the next build knows the new baseline and line ranges.
    pos = 1
    for s, piece in zip(sections, ordered):
        lines = piece.count("\n") + 1
        s["a"], s["b"], s["lines"] = pos, pos + lines - 1, lines
        pos += lines
    for m in man["modules"]:
        idx = [i for i, s in enumerate(sections) if s.get("mod") == m["name"]]
        m["sections"] = len(idx)
        m["lines"] = sum(sections[i]["lines"] for i in idx)
        m["bytes"] = len("\n".join(ordered[i] for i in idx).encode("utf-8")) if idx else 0
    man["source_md5"] = md5_text(newhtml)
    man["body_md5"] = md5_text(body)
    man["body_bytes"] = len(body.encode("utf-8"))
    man["body_lines"] = body.count("\n") + 1
    man["template_md5"] = md5_text(template)
    man["built_at"] = datetime.datetime.now().isoformat(timespec="seconds")
    (SRC / "manifest.json").write_text(json.dumps(man, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    result.update({"written": True, "backup": str(bak), "live_md5_after": man["source_md5"]})
    print(json.dumps(result, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
