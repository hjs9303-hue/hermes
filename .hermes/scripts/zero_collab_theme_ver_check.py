import sys
if sys.argv[1:] in (["-h"], ["--help"]):
    print("사용법: zero_collab_theme_ver_check.py  (인자 없이 실행하면 협업관제 테마 버전 검사)")
    raise SystemExit(0)
if sys.argv[1:]:
    print("사용법: zero_collab_theme_ver_check.py", file=sys.stderr)
    raise SystemExit(2)
import pathlib, re, hashlib
home = pathlib.Path.home()
dash = home / ".hermes/services/runtime/dashboard"
try:
    js_path = dash / "static/shared/design-theme.js"
    data = js_path.read_bytes()
    actual = hashlib.md5(data).hexdigest()[:8]
    html = (dash / "collab.html").read_text(errors="ignore")
except OSError as e:
    print("collab theme ver FAIL: 파일 없음/읽기 실패", e)
    raise SystemExit(1)

# 261220-1807I: 빈 테마 파일은 해시가 같아도 통과시키지 않는다.
if not data.strip():
    print("collab theme ver FAIL: 테마 파일이 비었습니다", js_path)
    raise SystemExit(1)

# 261220-1807I: 버전 없는 참조(?v= 없음)도 참조로 센다.
# 예전엔 ?v= 붙은 것만 모아 비교해서, 버전 없는 참조가 섞여 있어도 통과했다.
refs = re.findall(r"design-theme\.js(?:\?v=([0-9a-f]*))?", html)
if not refs:
    print("collab theme ver FAIL: collab.html 에 design-theme.js 참조가 없습니다")
    raise SystemExit(1)
versionless = sum(1 for v in refs if not v)
if versionless:
    print("collab theme ver FAIL: 버전 없는 design-theme.js 참조 %d개" % versionless)
    raise SystemExit(1)
bad = sorted({v for v in refs if v != actual})
if bad:
    print("collab theme ver FAIL: 버전 불일치", bad, actual)
    raise SystemExit(1)
print("collab theme ver ok", actual, "(%d개 참조)" % len(refs))
