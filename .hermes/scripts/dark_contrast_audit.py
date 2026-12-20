#!/usr/bin/env python3
"""다크 대비 최종 검수: 같은 선택자에 다크 전용 덮어쓰기가 있으면 건너뛴다."""
import re, sys
sys.path.insert(0, '/home/fred9303/.hermes/scripts')
from dark_contrast_lib import split_rules, collect, colors, ratio, norm

def sel_key(sel):
    """선택자에서 태그/클래스 토큰 집합 (순서 무관 비교용)."""
    s = re.sub(r'html\[data-theme=["\']?dark["\']?\]|html\[data-ds-theme=["\']?dark["\']?\]|\[data-theme=["\']?dark["\']?\]', '', sel)
    s = s.replace('>>>', ' ')
    toks = re.findall(r'\.[\w-]+|#[\w-]+', s)
    return frozenset(toks)

def audit(path, threshold=3.0):
    src = open(path, encoding='utf-8', errors='replace').read()
    st = re.findall(r'<style[^>]*>(.*?)</style>', src, re.S)
    css = '\n'.join(st) if st else src
    rules = split_rules(css)
    lv = collect(rules, False)
    dv = dict(lv); dv.update(collect(rules, True))

    # 다크 전용 규칙이 덮어쓰는 선택자 키 모음
    dark_keys = set()
    for sel, body, ctx in rules:
        if 'dark' in sel.lower() or 'dark' in (ctx or '').lower():
            dark_keys.add(sel_key(sel))

    real = []
    for sel, body, ctx in rules:
        if 'dark' in sel.lower() or 'dark' in (ctx or '').lower():
            continue
        fg = colors(body, 'color', dv)
        bg = colors(body, 'background-color', dv) + colors(body, 'background', dv)
        if not fg or not bg:
            continue
        worst = None
        for f in fg:
            for b in bg:
                r = ratio(f, b)
                if r is not None and (worst is None or r < worst[0]):
                    worst = (r, f, b)
        if not worst or worst[0] >= threshold:
            continue
        k = sel_key(sel)
        if k and k in dark_keys:
            continue  # 다크에서 따로 덮어씀
        real.append({'sel': sel[:110], 'fg': worst[1], 'bg': worst[2], 'r': round(worst[0], 2)})
    return real

if __name__ == '__main__':
    for p in sys.argv[1:]:
        r = audit(p)
        print('=== %s REAL_DARK_LOW=%d' % (p, len(r)))
        for f in r:
            print('  %-5.2f %s fg=%s bg=%s' % (f['r'], f['sel'], f['fg'], f['bg']))
