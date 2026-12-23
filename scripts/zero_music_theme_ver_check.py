import sys
if sys.argv[1:] in (["-h"], ["--help"]):
    print("사용법: zero_music_theme_ver_check.py  (인자 없이 실행하면 음악앱 테마 버전 검사)")
    raise SystemExit(0)
if sys.argv[1:]:
    print("사용법: zero_music_theme_ver_check.py", file=sys.stderr)
    raise SystemExit(2)
import pathlib,re,hashlib
home=pathlib.Path.home(); dash=home/'.hermes/services/runtime/dashboard'
theme=dash/'static/shared/design-theme.js'
try:
    theme_bytes=theme.read_bytes()
    actual=hashlib.md5(theme_bytes).hexdigest()[:8]
except OSError as exc:
    print(f"music theme ver FAIL 테마 파일을 읽지 못함: {theme} ({exc})")
    raise SystemExit(1)
if not theme_bytes.strip():  # 261220-1807J: 빈 테마 파일은 통과 아님
    print("music theme ver FAIL 테마 파일이 비어 있어요")
    raise SystemExit(1)
fails=[]
for rel in ['music_src/template.html','music_src/dist/music.html','music.html']:
    try:
        text=(dash/rel).read_text(errors='ignore')
    except OSError as exc:
        fails.append(f"{rel} 파일을 읽지 못함 ({exc})")
        continue
    # 261220-1807J: 버전 없는 참조도 모아 전부 실제 해시인지 본다
    vs=re.findall(r'design-theme\.js(?:\?v=([0-9a-f]+))?',text)
    if not vs or any(v!=actual for v in vs):
        fails.append(f"{rel} 버전 표기 {vs} != 실제 {actual}")
if fails:
    print("music theme ver FAIL")
    for f in fails: print(" -",f)
    raise SystemExit(1)
print('music theme ver ok',actual)
