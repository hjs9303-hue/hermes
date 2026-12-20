import pathlib, sys
USAGE = "사용법: zero_dup_theme_check.py (인자 없음=대시보드 첫 화면 테마 css/js 중복 검사, -h/--help=이 도움말)"
if sys.argv[1:] in (["-h"], ["--help"]):
    print(USAGE); sys.exit(0)
if sys.argv[1:]:
    print(USAGE, file=sys.stderr); sys.exit(2)
t=pathlib.Path.home().joinpath('.hermes/services/runtime/dashboard/index.html').read_text(errors='ignore')
assert t.count('design-theme.css')==1 and t.count('design-theme.js')==1,(t.count('design-theme.css'),t.count('design-theme.js'))
print('dup check ok css=1 js=1')
