#!/usr/bin/env python3
"""무토큰 대비 검수: 검정 배경이면 밝은 글씨, 밝은 화면이면 검정 글씨.
CSS 규칙에서 background/background-color 와 color 가 모두 hex 인 경우
WCAG 대비비를 계산해 4.5 미만이면 실패로 보고한다.
사용: python3 zero_contrast_qa.py [파일...]  (기본: dashboard *.html + *_src)
"""
import re, sys, pathlib

def lum(hexc):
    h = hexc.lstrip('#')
    if len(h) == 3: h = ''.join(c*2 for c in h)
    if len(h) != 6: return None
    r,g,b = [int(h[i:i+2],16)/255 for i in (0,2,4)]
    f = lambda c: c/12.92 if c <= 0.03928 else ((c+0.055)/1.055)**2.4
    return 0.2126*f(r)+0.7152*f(g)+0.0722*f(b)

def ratio(a,b):
    la,lb = lum(a),lum(b)
    if la is None or lb is None: return None
    hi,lo = max(la,lb),min(la,lb)
    return (hi+0.05)/(lo+0.05)

RULE = re.compile(r'([^{}]{1,120})\{([^{}]{1,600})\}')
BG = re.compile(r'background(?:-color)?\s*:\s*(#[0-9a-fA-F]{3,6})\b')
FG = re.compile(r'(?<![-\w])color\s*:\s*(#[0-9a-fA-F]{3,6})\b')

def check(path):
    # 없는 파일·못 읽는 파일은 부족 0건 통과가 아니라 None(검사 실패)으로 구분한다
    try: text = pathlib.Path(path).read_text(encoding='utf-8', errors='ignore')
    except Exception: return None
    bad=[]
    for sel, body in RULE.findall(text):
        bg, fg = BG.search(body), FG.search(body)
        if not bg or not fg: continue
        r = ratio(bg.group(1), fg.group(1))
        if r is not None and r < 4.5:
            bad.append((round(r,2), sel.strip()[-60:], bg.group(1), fg.group(1)))
    return bad

USAGE = '사용법: python3 zero_contrast_qa.py [파일...]  (인자 없음=대시보드 전체 대비 검수, -h/--help=이 도움말)'

def main():
    args = sys.argv[1:]
    if args in (['-h'], ['--help']):
        print(USAGE); return 0
    if any(a.startswith('-') for a in args):
        print(USAGE, file=sys.stderr); return 2
    if args:
        files = [pathlib.Path(a) for a in args]
    else:
        dash = pathlib.Path.home()/'.hermes/services/runtime/dashboard'
        files = sorted(dash.glob('*.html'))
        for src in sorted(dash.glob('*_src')):
            files += [p for p in src.rglob('*') if p.suffix in ('.js','.css','.html') and '.bak' not in p.name]
        files += sorted((dash/'static/shared').glob('*.css'))
    total=0; unread=0
    for f in files:
        bad = check(f)
        if bad is None:
            unread+=1
            print(f'검사 실패: 파일을 읽지 못함 {f}')
            continue
        for r,sel,bg,fg in bad:
            total+=1
            print(f'대비부족 {r} {f.name} {sel} bg={bg} fg={fg}')
    print(f'대비 검수 완료: 파일 {len(files)}개, 부족 {total}건, 못읽음 {unread}건')
    if not files or unread:
        return 1
    return 1 if total else 0

if __name__ == '__main__':
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_contrast_qa', 1, True)
    sys.exit(main())
