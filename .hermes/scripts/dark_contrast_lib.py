#!/usr/bin/env python3
"""다크모드 대비 검수 v3: 모든 규칙을 라이트/다크 두 변수집합으로 각각 풀어 잰다."""
import re, sys

NAMED = {'white': '#ffffff', 'black': '#000000'}

def norm(h):
    h = h.lstrip('#')
    if len(h) == 3:
        h = ''.join(c*2 for c in h)
    if len(h) == 8:
        h = h[:6]
    if len(h) != 6:
        return None
    try:
        int(h, 16)
    except ValueError:
        return None
    return '#' + h.lower()

def lum(h):
    h = norm(h)
    if not h:
        return None
    r, g, b = (int(h[i:i+2], 16)/255 for i in (1, 3, 5))
    f = lambda c: c/12.92 if c <= 0.03928 else ((c+0.055)/1.055)**2.4
    return 0.2126*f(r) + 0.7152*f(g) + 0.0722*f(b)

def ratio(a, b):
    la, lb = lum(a), lum(b)
    if la is None or lb is None:
        return None
    hi, lo = max(la, lb), min(la, lb)
    return (hi+0.05)/(lo+0.05)

def split_rules(css):
    out = []
    def walk(text, ctx):
        i, n = 0, len(text)
        while i < n:
            j = text.find('{', i)
            if j < 0:
                break
            sel = text[i:j].strip()
            d, k = 1, j+1
            while k < n and d:
                if text[k] == '{': d += 1
                elif text[k] == '}': d -= 1
                k += 1
            body = text[j+1:k-1]
            if '{' in body:
                walk(body, (ctx+' | ' if ctx else '') + sel)
            else:
                out.append((sel, body, ctx))
            i = k
    css = re.sub(r'/\*.*?\*/', '', css, flags=re.S)
    walk(css, '')
    return out

VAR_USE = re.compile(r'var\(\s*(--[\w-]+)\s*(?:,\s*([^)]*))?\)')
HEXRE = re.compile(r'#[0-9a-fA-F]{3,8}\b')

def collect(rules, dark):
    vals = {}
    for sel, body, ctx in rules:
        s = sel.lower()
        isdark = 'dark' in s or 'dark' in (ctx or '').lower()
        if dark != isdark:
            continue
        base = s.split('>>>')[-1].strip()
        if not re.search(r'(:root|^html\b|^body\b|^html\[|^\*$)', base):
            continue
        for m in re.finditer(r'(--[\w-]+)\s*:\s*([^;}]+)', body):
            hv = HEXRE.search(m.group(2))
            if hv:
                vals[m.group(1)] = hv.group(0)
    return vals

def resolve(v, vars_, d=0):
    if d > 8: return None
    def rep(m):
        return vars_.get(m.group(1)) or (m.group(2) or '')
    nv = VAR_USE.sub(rep, v)
    return resolve(nv, vars_, d+1) if VAR_USE.search(nv) else nv

def colors(body, prop, vars_):
    res = []
    for m in re.finditer(r'(?<![\w-])' + prop + r'\s*:\s*([^;}]+)', body):
        v = resolve(m.group(1), vars_)
        if v is None: continue
        for h in HEXRE.findall(v):
            c = norm(h)
            if c: res.append(c)
        for nm, h in NAMED.items():
            if re.search(r'(?<![\w-])' + nm + r'(?![\w-])', v, re.I):
                res.append(h)
    return res

def audit(path):
    src = open(path, encoding='utf-8', errors='replace').read()
    st = re.findall(r'<style[^>]*>(.*?)</style>', src, re.S)
    css = '\n'.join(st) if st else src
    rules = split_rules(css)
    lv = collect(rules, False)
    dv = dict(lv); dv.update(collect(rules, True))
    has_dark = bool(collect(rules, True)) or any('dark' in (c or '').lower() for _,_,c in rules) or any('dark' in s.lower() for s,_,_ in rules)
    dark_find, light_find = [], []
    for sel, body, ctx in rules:
        s = sel.lower()
        rule_dark_only = ('dark' in s) or ('dark' in (ctx or '').lower())
        # 다크 모드 결과: 다크 규칙이면 당연히 다크 변수, 일반 규칙도 다크 변수로 다시 잰다
        for label, vars_, bucket in (('DARK', dv, dark_find), ('light', lv, light_find)):
            if label == 'DARK' and not has_dark:
                continue
            if label == 'light' and rule_dark_only:
                continue
            fg = colors(body, 'color', vars_)
            bg = colors(body, 'background-color', vars_) + colors(body, 'background', vars_)
            if not fg or not bg: continue
            worst = None
            for f in fg:
                for b in bg:
                    r = ratio(f, b)
                    if r is not None and (worst is None or r < worst[0]):
                        worst = (r, f, b)
            if worst and worst[0] < 3.0:
                bucket.append({'sel': sel[:110], 'fg': worst[1], 'bg': worst[2], 'r': round(worst[0], 2)})
    return dark_find, light_find, has_dark, len(rules)

if __name__ == '__main__':
    mode = sys.argv[1]
    for p in sys.argv[2:]:
        d, l, hd, nr = audit(p)
        if mode == 'dark':
            print('=== %s rules=%d dark_theme=%s DARK_LOW=%d' % (p, nr, hd, len(d)))
            seen = set()
            for f in d:
                k = (f['sel'], f['fg'], f['bg'])
                if k in seen: continue
                seen.add(k)
                print('  %-5.2f %s fg=%s bg=%s' % (f['r'], f['sel'], f['fg'], f['bg']))
        else:
            print('=== %s LIGHT_LOW=%d' % (p, len(l)))
