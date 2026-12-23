#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""교번표 build: shift_src/template.html + modules/*.js -> shift.html

정본(single source of truth)
- HTML 구조·CSS : shift_src/template.html
- 동작 스크립트  : shift_src/modules/*.js
- shift.html     : 조립 결과물. 직접 고치면 manifest.source_md5 와 달라져
                   --write 가 거부한다(라이브 직접 수정 감지).

쓰는 법
  python3 build.py --check     원문과 같은지 검사만 (기본)
  python3 build.py --write     조립해서 shift.html 로 쓴다
  python3 build.py --write --force   라이브가 정본과 달라도 강제로 덮는다
"""
import datetime
import os
import hashlib
import json
import pathlib
import re
import shutil
import subprocess
import sys

SRC = pathlib.Path(__file__).resolve().parent
DASH = SRC.parent
LIVE = DASH / "shift.html"
TEMPLATE = SRC / "template.html"
OUT = SRC / "dist" / "shift.html"
PLACEHOLDER = "/* @@SH-MODULE-BODY@@ */"
SLICE_RE = re.compile(r"^/\* --- 원문 (\d+)-(\d+)행: .* --- \*/$")
END = "/* @@SH-SLICE-END@@ */"

NODE = "/home/fred9303/.local/bin/node"


def md5_text(s):
    return hashlib.md5(s.encode("utf-8")).hexdigest()


LAZY_CHUNKS = {
    "line2": ["modules/86-line2.js"],
    "stat": [
        "modules/75-worktools.js",
        "modules/90-stat.js",
        "modules/92-pay.js",
        "modules/93-paycalc.js",
    ],
    "emg": ["modules/80-sixtools.js"],
    "caltools": ["modules/30-change.js", "modules/40-team.js"],
}
LAZY_FILES = {f for files in LAZY_CHUNKS.values() for f in files}


def read_modules():
    """manifest 순서대로 각 모듈 파일의 조각을 모아 core/lazy 본문으로 잇는다."""
    man = json.loads((SRC / "manifest.json").read_text(encoding="utf-8"))
    pieces = []
    core_pieces = []
    chunk_pieces = {k: [] for k in LAZY_CHUNKS}
    file_to_chunk = {f: k for k, files in LAZY_CHUNKS.items() for f in files}
    for m in man["modules"]:
        path = SRC / m["file"]
        if not path.exists():
            raise SystemExit("모듈 파일 없음: %s" % m["file"])
        found = []
        cur, buf = None, []
        for line in path.read_text(encoding="utf-8").split("\n"):
            mm = SLICE_RE.match(line)
            if mm:
                cur, buf = (int(mm.group(1)), int(mm.group(2))), []
            elif cur is not None and line.strip() == END:
                found.append("\n".join(buf))
                cur, buf = None, []
            elif cur is not None:
                buf.append(line)
        if not found:
            raise SystemExit("모듈 %s 에 조각이 없습니다" % m["name"])
        joined = "\n".join(found)
        pieces.append(joined)
        ck = file_to_chunk.get(m["file"])
        if ck:
            chunk_pieces[ck].append(joined)
        else:
            core_pieces.append(joined)
    chunks = {k: "\n;\n".join(v) for k, v in chunk_pieces.items()}
    return man, "\n".join(pieces), "\n;\n".join(core_pieces), chunks


def assemble(template, body):
    if PLACEHOLDER not in template:
        raise SystemExit("template 에 자리표시 %s 가 없습니다" % PLACEHOLDER)
    return template.replace(PLACEHOLDER, body, 1)


def syntax_ok(html, extra_js=None):
    """인라인 script + 외부 번들 JS를 node --check 로 문법 검사한다."""
    m = re.findall(r"<script(?![^>]*src=)[^>]*>(.*?)</script>", html, re.S)
    parts = list(m)
    if extra_js:
        parts.extend(extra_js.values())
    if not parts:
        return True, "스크립트 없음"
    if not pathlib.Path(NODE).exists():
        return True, "node 없음(검사 건너뜀)"
    tmp = pathlib.Path("/tmp/_shift_check.js")
    for idx, code in enumerate(parts):
        tmp.write_text(code, encoding="utf-8")
        r = subprocess.run([NODE, "--check", str(tmp)], capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            return False, ("part[%d]: " % idx) + (r.stderr or "").strip()[:400]
    return True, "ok"


USAGE = """쓰는 법 (recognised-args-only, 261219-1154)
  python3 build.py --check          원문과 같은지 검사만 (기본)
  python3 build.py --write          조립해서 shift.html 로 쓴다
  python3 build.py --write --force  라이브가 정본과 달라도 강제로 덮는다
  python3 build.py --dist           dist 합본만 쓴다
  python3 build.py --dry-run        조립·게이트 검사만, 아무것도 쓰지 않는다
그 밖의 인자(모르는 인자·잘못된 조합)는 아무것도 쓰지 않고 종료코드 2로 끝난다."""



ASSET_DIR = DASH / "static" / "shift"
SHIFT_APP_ASSET_DIR = DASH / "shift-app" / "assets"


def _write_assets(assets, public_assets=None):
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    for name, text in assets.items():
        p = ASSET_DIR / name
        p.write_text(text, encoding="utf-8")
    if public_assets:
        SHIFT_APP_ASSET_DIR.mkdir(parents=True, exist_ok=True)
        for name, text in public_assets.items():
            p = SHIFT_APP_ASSET_DIR / name
            p.write_text(text, encoding="utf-8")


def externalize(template, body, core_body, chunks):
    """261222-SHIFT-P2: CSS·공용자산·코어JS·지연로딩 청크를 /shift-app/assets/* 외부 번들로 분리한다.

    server.py 의 _dash_exempt 는 /shift-app/* 경로를 인증 면제(200 OK)하므로
    pages.dev 공개 프록시에서도 401 없이 브라우저 캐시 + 지연 로딩이 동작한다.
    """
    assets = {"shift-app.js": body}
    pub_assets = {}
    js_to_check = {}

    # 1) template 내 <style> 블록들을 순서대로 하나의 shift-styles.css 로 분리
    styles = []
    first_style_marker = "__SHIFT_STYLE_LINK_MARKER__"
    def _collect_style(m):
        styles.append(m.group(1))
        return first_style_marker if len(styles) == 1 else ""
    html = re.sub(r"<style[^>]*>(.*?)</style>", _collect_style, template, flags=re.S)
    css_text = "\n".join(styles)
    css_ver = md5_text(css_text)[:8]
    pub_assets["shift-styles.css"] = css_text
    html = html.replace(
        first_style_marker,
        '<link rel="stylesheet" href="/shift-app/assets/shift-styles.css?v=%s">' % css_ver,
        1,
    )

    # 2) 코어 JS + 지연 로딩 청크 JS를 /shift-app/assets/ 로 분리
    core_ver = md5_text(core_body)[:8]
    pub_assets["shift-core.js"] = core_body
    js_to_check["shift-core.js"] = core_body

    chunk_urls = {}
    for cname, ctext in chunks.items():
        fname = "shift-lazy-%s.js" % cname
        cver = md5_text(ctext)[:8]
        pub_assets[fname] = ctext
        js_to_check[fname] = ctext
        chunk_urls[cname] = "/shift-app/assets/%s?v=%s" % (fname, cver)

    loader_tag = (
        "<script>window.__SHIFT_CHUNKS__=%s;</script>\n"
        '<script src="/shift-app/assets/shift-core.js?v=%s"></script>'
    ) % (json.dumps(chunk_urls, ensure_ascii=False, separators=(",", ":")), core_ver)

    target_tag = "<script>%s</script>" % PLACEHOLDER
    if target_tag not in html:
        raise SystemExit("template 에 %s 태그가 없습니다" % target_tag)
    html = html.replace(target_tag, loader_tag, 1)

    return html, assets, pub_assets, js_to_check


def _inline_local_assets(html, pub_assets, js_to_check):
    """261222-SHIFT-P2: /static/*·/shared_tokens.css 공용 자산을 /shift-app/assets/* 로 번들링한다.

    기존 261221-PUBFIX 는 pages.dev 401 회피를 위해 HTML에 136KB를 인라인했으나,
    /shift-app/assets/* 는 _dash_exempt 대상이므로 공개 프록시 200 OK + 브라우저 캐시 +
    shift.html 150KB 이하 경량화를 동시에 달성한다.
    """
    def _read(url):
        rel = url.split("?")[0].lstrip("/")
        return rel, (DASH / rel).read_text(encoding="utf-8")

    # 로컬 stylesheet 링크들을 위치 그룹별로 번들 (shared-head.css, shared-ui.css)
    head_css = []
    ui_css = []
    seen_head_css = False
    seen_ui_css = False
    def _css(m):
        nonlocal seen_head_css, seen_ui_css
        if m.group(1).startswith("/shift-app/"):
            return m.group(0)
        rel, css = _read(m.group(1))
        if "common_design_tokens" in rel or "shared_tokens" in rel:
            head_css.append("/* %s */\n%s" % (rel, css))
            if not seen_head_css:
                seen_head_css = True
                return "__SHIFT_SHARED_HEAD_CSS__"
            return ""
        ui_css.append("/* %s */\n%s" % (rel, css))
        if not seen_ui_css:
            seen_ui_css = True
            return "__SHIFT_SHARED_UI_CSS__"
        return ""

    html = re.sub(r'<link[^>]+rel="stylesheet"[^>]+href="(/[^"]+)"[^>]*>', _css, html)
    html = re.sub(r'<link[^>]+href="(/[^"]+\.css[^"]*)"[^>]+rel="stylesheet"[^>]*>', _css, html)

    if head_css:
        hc = "\n".join(head_css)
        pub_assets["shared-head.css"] = hc
        html = html.replace(
            "__SHIFT_SHARED_HEAD_CSS__",
            '<link rel="stylesheet" href="/shift-app/assets/shared-head.css?v=%s">' % md5_text(hc)[:8],
            1,
        )
    if ui_css:
        uc = "\n".join(ui_css)
        pub_assets["shared-ui.css"] = uc
        html = html.replace(
            "__SHIFT_SHARED_UI_CSS__",
            '<link rel="stylesheet" href="/shift-app/assets/shared-ui.css?v=%s">' % md5_text(uc)[:8],
            1,
        )

    # 로컬 script 태그: theme-switcher(defer), pwa-install(defer+data-*), 나머지 공용 JS 번들
    shared_js = []
    seen_shared_js = False
    def _js(m):
        nonlocal seen_shared_js
        attrs = m.group(1)
        url = re.search(r'\bsrc="([^"]+)"', attrs).group(1)
        if not url.startswith("/") or url.startswith("/shift-app/"):
            return m.group(0)
        rel, js = _read(url)
        ver = md5_text(js)[:8]
        if "theme-switcher.js" in rel:
            pub_assets["theme-switcher.js"] = js
            js_to_check["theme-switcher.js"] = js
            return '<script src="/shift-app/assets/theme-switcher.js?v=%s" defer></script>' % ver
        if "pwa-install.js" in rel:
            pub_assets["pwa-install.js"] = js
            js_to_check["pwa-install.js"] = js
            keep = "".join(' %s="%s"' % kv for kv in
                           re.findall(r'(data-[a-z-]+)="([^"]*)"', attrs))
            return '<script src="/shift-app/assets/pwa-install.js?v=%s"%s defer></script>' % (ver, keep)
        shared_js.append("/* %s */\n%s" % (rel, js))
        if not seen_shared_js:
            seen_shared_js = True
            return "__SHIFT_SHARED_JS__"
        return ""

    html = re.sub(r'<script([^>]*\bsrc="[^"]+"[^>]*)>\s*</script>', _js, html)
    if shared_js:
        sj = "\n;\n".join(shared_js)
        pub_assets["shared-bundle.js"] = sj
        js_to_check["shared-bundle.js"] = sj
        html = html.replace(
            "__SHIFT_SHARED_JS__",
            '<script src="/shift-app/assets/shared-bundle.js?v=%s"></script>' % md5_text(sj)[:8],
            1,
        )

    # 재발 방지: /static/ 또는 /shared_tokens.css 등 미면제 로컬 참조가 남으면 빌드 실패
    left = re.findall(
        r'<link[^>]+rel="stylesheet"[^>]+href="(/(?!shift-app/)[^"]+)"'
        r'|<link[^>]+href="(/(?!shift-app/)[^"]+\.css[^"]*)"[^>]+rel="stylesheet"'
        r'|<script[^>]*\bsrc="(/(?!shift-app/)[^"]+)"', html)
    assert not any(left), "로컬 자산 /shift-app/assets 분리 누락: %s" % (left,)
    assert '/shift-app/assets/pwa-install.js' in html, "pwa-install 분리 실패"
    return html




# 대시보드·NAS 역링크(동료 배포 유출) 검문 패턴 — 261222-SHIFT-P1
# 주석(HTML/블록)은 뺀 실제 코드·마크업에서만 센다.
REVERSE_LINK_PATTERNS = {
    "사설IP": r"(?<![\d.])(127\.0\.0\.1|10\.\d{1,3}\.\d{1,3}\.\d{1,3}"
              r"|192\.168\.\d{1,3}\.\d{1,3}"
              r"|172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3}"
              r"|100\.64\.\d{1,3}\.\d{1,3})(?![\d.])",
    "터널도메인": r"[A-Za-z0-9.-]*tail62e386[A-Za-z0-9.-]*",
    "대시보드포트": r"https?://[^\s\"\']*:8082\b|//[^\s\"\']*:8082\b",
    "관리자경로": r"[\"\'(]/(?:admin|hermes-dashboard)(?:[/\"\'\?#]|$)",
    "localhost": r"https?://localhost\b|//localhost[:/]",
}


def _strip_comments(html):
    """HTML 주석과 블록 주석을 걷어낸다. 주석 속 예시 문자열은 유출이 아니다."""
    t = re.sub(r"<!--.*?-->", "", html, flags=re.S)
    t = re.sub(r"/\*.*?\*/", "", t, flags=re.S)
    return t


def reverse_link_hits(html):
    """역링크 검문: {패턴이름: [걸린 문자열, ...]} (0건이면 빈 dict)."""
    t = _strip_comments(html)
    hits = {}
    for name, pat in REVERSE_LINK_PATTERNS.items():
        found = re.findall(pat, t)
        if found:
            hits[name] = sorted(set(found))[:5]
    return hits


def _gate(html, live_html=""):
    """크기/DOM/닫힘/부분덮기 4단 게이트 (261221-SHIFT-P1·ZEROERR1). 150KB 상한은 P2 경량화 전까지 경고만.

    261221-SHIFT-ZEROERR1: 실패를 성공으로 위장해 기존 화면을 조용히 축소 덮는 사고를 막는다.
    조립 결과가 라이브보다 10% 넘게 줄면 '부분 덮기'로 보고 쓰지 않는다(12-21 92KB 절단 사고류).
    긴급 복구는 SHIFT_SHRINK_GUARD=0 으로 끈다(평시 항상 1).
    """
    problems = []
    size = len(html.encode("utf-8"))
    if size < 80000:
        problems.append("크기 하한 미달 %dB (절단 의심)" % size)
    if "</html>" not in html:
        problems.append("</html> 닫힘 없음")
    for anchor in ('id="app"', "card", "payGrade"):
        if anchor not in html:
            problems.append("핵심 DOM 앵커 없음: %s" % anchor)
    # (2) 역링크 0건 검문 — 동료 배포 시 대시보드·NAS 주소 유출 차단 (261222-SHIFT-P1)
    hits = reverse_link_hits(html)
    for name, found in hits.items():
        problems.append("역링크 유출(%s) %d건: %s" % (name, len(found), found))
    # (4) 150KB 상한 — 261222-SHIFT-P2: 기본 상한 150KB(153,600B) 적용
    max_kb = os.getenv("SHIFT_MAX_KB", "150").strip()
    if max_kb:
        try:
            limit = int(float(max_kb) * 1024)
        except ValueError:
            problems.append("SHIFT_MAX_KB 값이 숫자가 아님: %r" % max_kb)
        else:
            if size > limit:
                problems.append("크기 상한 초과 %dB > %dB (SHIFT_MAX_KB=%s)"
                                % (size, limit, max_kb))
    if live_html and os.getenv("SHIFT_SHRINK_GUARD", "1") != "0":
        live_size = len(live_html.encode("utf-8"))
        if live_size >= 80000 and size < live_size * 0.9:
            problems.append("부분 덮기 차단: 라이브 %dB → 조립 %dB (%.0f%% 감소, SHIFT_SHRINK_GUARD=0 으로 해제)"
                            % (live_size, size, (1 - size / live_size) * 100))
    return problems, size


def _atomic_write(path, text):
    tmp = path.with_suffix(path.suffix + ".tmp_m4")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _cap_backups(pattern, keep=3):
    """shift.html.bak_build_* 최신 keep개만 유지, 나머지는 지우지 않고 _archive로 이동."""
    files = sorted(DASH.glob(pattern), key=lambda x: x.stat().st_mtime, reverse=True)
    moved = []
    if len(files) > keep:
        arch = DASH / "_bak_archive_shift"
        arch.mkdir(exist_ok=True)
        for f in files[keep:]:
            dest = arch / f.name
            if not dest.exists():
                shutil.move(str(f), str(dest))
                moved.append(f.name)
    return moved

def main():
    args = sys.argv[1:]
    if args in (["-h"], ["--help"]):
        print(USAGE)
        return 0
    allowed = {"--check", "--write", "--force", "--dist", "--dry-run"}
    unknown = [a for a in args if a not in allowed]
    modes = [a for a in args if a in ("--check", "--write", "--dist", "--dry-run")]
    if unknown or len(modes) > 1 or ("--force" in args and "--write" not in args) or len(args) != len(set(args)):
        print(USAGE)
        print("잘못된 인자:", " ".join(args), file=sys.stderr)
        return 2
    do_write = "--write" in args
    force = "--force" in args
    # 261216-307: --dist 는 dist 합본만 쓴다. 라이브(shift.html)는 release.py promote 로만 바뀐다.
    dist_only = "--dist" in args

    man, body, core_body, chunks = read_modules()
    template = TEMPLATE.read_text(encoding="utf-8")
    html, _assets, _pub_assets, _js_to_check = externalize(template, body, core_body, chunks)
    html = _inline_local_assets(html, _pub_assets, _js_to_check)
    live = LIVE.read_text(encoding="utf-8") if LIVE.is_file() else ""

    report = {
        "template_lines": template.count("\n") + 1,
        "modules": len(man["modules"]),
        "body_lines": body.count("\n") + 1,
        "out_lines": html.count("\n") + 1,
        "identical_to_live": md5_text(html) == md5_text(live),
        "live_changed_since_split": md5_text(live) != man.get("source_md5"),
    }
    ok, err = syntax_ok(html, _js_to_check)
    report["syntax_ok"] = ok
    if not ok:
        report["syntax_error"] = err
    gate_problems, out_bytes = _gate(html, live)
    report["out_bytes"] = out_bytes
    report["gate_problems"] = gate_problems
    report["reverse_link_hits"] = reverse_link_hits(html)
    report["size_over_150kb_p2_pending"] = out_bytes > 153600
    safe_deploy = os.getenv("SHIFT_SAFE_DEPLOY", "1") != "0"
    report["safe_deploy"] = safe_deploy
    if "--dry-run" in args:
        report["written"] = False
        report["dry_run"] = True
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 0 if (ok and not gate_problems) or not safe_deploy else 4

    if dist_only:
        if safe_deploy and gate_problems:
            report["written"] = False
            report["why"] = "게이트 실패: " + "; ".join(gate_problems)
            print(json.dumps(report, ensure_ascii=False, indent=1))
            return 4
        if not ok:
            report["written"] = False
            report["why"] = "문법 검사 실패 — 쓰지 않았습니다"
            print(json.dumps(report, ensure_ascii=False, indent=1))
            return 4
        OUT.parent.mkdir(parents=True, exist_ok=True)
        _write_assets(_assets, _pub_assets)
        OUT.write_text(html, encoding="utf-8")
        report["written"] = True
        report["target"] = "dist"
        report["dist_md5"] = md5_text(html)
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 0

    if do_write:
        # 261221-SHIFT-P1: modules/*.js가 유일 정본(SSOT). live_changed_since_split
        # 교착으로 조립이 영원히 막히지 않게, 라이브가 달라도 백업 후 정본으로 덮는다.
        if safe_deploy and gate_problems:
            report["written"] = False
            report["why"] = "게이트 실패: " + "; ".join(gate_problems)
            print(json.dumps(report, ensure_ascii=False, indent=1))
            return 4
        if not ok:
            report["written"] = False
            report["why"] = "문법 검사 실패 — 쓰지 않았습니다"
            print(json.dumps(report, ensure_ascii=False, indent=1))
            return 4
        OUT.parent.mkdir(parents=True, exist_ok=True)
        backup = DASH / ("shift.html.bak_build_%s" %
                         datetime.datetime.now().strftime("%Y%m%d_%H%M%S"))
        shutil.copy2(LIVE, backup)
        _write_assets(_assets, _pub_assets)
        _atomic_write(OUT, html)
        _atomic_write(LIVE, html)
        man["source_md5"] = md5_text(html)
        man["built_at"] = datetime.datetime.now().isoformat(timespec="seconds")
        (SRC / "manifest.json").write_text(
            json.dumps(man, ensure_ascii=False, indent=1), encoding="utf-8")
        report["written"] = True
        report["backup"] = str(backup)
        report["bak_archived"] = _cap_backups("shift.html.bak_build_*", keep=3)

    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
