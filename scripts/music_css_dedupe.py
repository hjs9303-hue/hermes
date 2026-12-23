#!/usr/bin/env python3
"""music_css_dedupe.py — music_src/template.html 의 <style> 블록 중복 선언 정리 도구.

출처: 2026-12-18 keyring1 제안 425 (당시 /tmp/cc3.py 로만 있던 것을 상비).
- --check (기본): 바꾸지 않고, 지워질 선언 수와 '블록별 유효 선언 맵' 동일 여부만 본다.
- --write: 위 대조가 모두 같을 때만 백업 후 파일을 쓴다.
  백업: music_src/backups/template.html.bak_cssdedupe_<YYYYmmdd_HHMMSS>
- 유효 맵(eff_map)이 한 블록이라도 달라지면 rc=1, 아무것도 쓰지 않는다.

사용:
  python3 ~/.hermes/scripts/music_css_dedupe.py --check
  python3 ~/.hermes/scripts/music_css_dedupe.py --write
"""
import argparse
import shutil
import sys
import time
from pathlib import Path

try:
    import tinycss2
except Exception as e:  # pragma: no cover
    print("tinycss2 없음:", e)
    sys.exit(2)

P_DEFAULT = "/home/fred9303/.hermes/services/runtime/dashboard/music_src/template.html"

FAM = ['background', 'border', 'margin', 'padding', 'font', 'flex', 'animation', 'transition',
       'overflow', 'grid', 'list-style', 'text-decoration', 'outline', 'place', 'gap', 'inset', 'columns']


def family(name):
    n = name.lower()
    if n.startswith('border-radius'):
        return 'border-radius'
    for f in FAM:
        if n == f or n.startswith(f + '-'):
            return f
    return n


def walk_rules(nodes, media=''):
    for n in nodes:
        if n.type == 'qualified-rule':
            sel = ' '.join(tinycss2.serialize(n.prelude).split())
            yield (media, sel, n)
        elif n.type == 'at-rule' and n.lower_at_keyword in ('media', 'supports') and n.content is not None:
            mk = (media + ' || ' if media else '') + '@' + n.lower_at_keyword + ' ' + tinycss2.serialize(n.prelude).strip()
            yield from walk_rules(n.content, mk)


def decl_nodes(rule):
    nodes = tinycss2.parse_declaration_list(rule.content, skip_comments=False, skip_whitespace=False)
    return nodes, [n for n in nodes if n.type == 'declaration']


def eff_map(css):
    rules = tinycss2.parse_stylesheet(css, skip_comments=True, skip_whitespace=True)
    out = {}
    for media, sel, node in walk_rules(rules):
        _, ds = decl_nodes(node)
        cur = out.setdefault((media, sel), {})
        for d in ds:
            v = ' '.join(tinycss2.serialize(d.value).split())
            imp = bool(d.important)
            prev = cur.get(d.lower_name)
            if prev is None or imp or not prev[1]:
                cur[d.lower_name] = (v, imp)
    return out


def _has_error(nodes):
    for n in nodes or []:
        if getattr(n, 'type', None) == 'error':
            return True
        content = getattr(n, 'content', None)
        if isinstance(content, list) and _has_error(content):
            return True
    return False


def clean_css(css):
    # 포함표시 주석뿐인 블록은 tinycss2 해석 오류 노드가 생겨 직렬화에서 죽는다.
    # 그런 블록과 해석 오류가 있는 블록은 건드리지 않고 그대로 둔다.
    if '@@MW-INCLUDE' in css:
        return css, {'dropped_decls': 0, 'emptied_rules': 0, 'skipped': 1}
    rules = tinycss2.parse_stylesheet(css, skip_comments=False, skip_whitespace=False)
    if _has_error(rules):
        return css, {'dropped_decls': 0, 'emptied_rules': 0, 'skipped': 1}
    flat = list(walk_rules(rules))
    rid = {id(n): i for i, (m, s, n) in enumerate(flat)}
    rule_decls = {}
    for i, (m, s, n) in enumerate(flat):
        _, ds = decl_nodes(n)
        rule_decls[i] = ds

    groups = {}
    for i, (m, s, n) in enumerate(flat):
        groups.setdefault((m, s), []).append(i)

    drop = set()  # (rule_idx, decl_idx)
    for key, idxlist in groups.items():
        if len(idxlist) < 2:
            continue
        occs = []
        for idx in idxlist:
            for di, d in enumerate(rule_decls[idx]):
                occs.append((idx, di, d))
        byname = {}
        for k, (idx, di, d) in enumerate(occs):
            byname.setdefault(d.lower_name, []).append(k)
        for name, ks in byname.items():
            if len(ks) < 2:
                continue
            imps = [k for k in ks if occs[k][2].important]
            win = imps[-1] if imps else ks[-1]
            for k in ks:
                if k == win:
                    continue
                idx, di, d = occs[k]
                fam = family(name)
                unsafe = False
                for k2 in range(k + 1, len(occs)):
                    idx2, di2, d2 = occs[k2]
                    if family(d2.lower_name) == fam and d2.lower_name != name:
                        unsafe = True
                        break
                if not unsafe:
                    drop.add((idx, di))

    # 선언 목록 안 해석 오류도 직렬화에서 죽으므로 블록째 건너뛴다.
    for i, (m, s, n) in enumerate(flat):
        children, _ds = decl_nodes(n)
        if _has_error(children):
            return css, {'dropped_decls': 0, 'emptied_rules': 0, 'skipped': 1}
    stats = {'dropped_decls': 0, 'emptied_rules': 0, 'skipped': 0}

    def rebuild(nodes):
        out = []
        for n in nodes:
            if n.type == 'qualified-rule':
                idx = rid[id(n)]
                children, ds = decl_nodes(n)
                dmap = {id(d): i for i, d in enumerate(ds)}
                kept = 0
                parts = []
                for c in children:
                    if c.type == 'declaration':
                        di = dmap[id(c)]
                        if (idx, di) in drop:
                            stats['dropped_decls'] += 1
                            continue
                        kept += 1
                    parts.append(tinycss2.serialize([c]))
                if kept == 0:
                    stats['emptied_rules'] += 1
                    continue
                out.append(tinycss2.serialize(n.prelude) + '{' + ''.join(parts) + '}')
            elif n.type == 'at-rule' and n.lower_at_keyword in ('media', 'supports') and n.content is not None:
                inner = rebuild(n.content)
                if not inner.strip():
                    continue
                out.append('@' + n.at_keyword + ' ' + tinycss2.serialize(n.prelude).strip() + '{' + inner + '}')
            else:
                out.append(tinycss2.serialize([n]))
        return ''.join(out)

    return rebuild(rules), stats


def run(path, write=False):
    import re
    P = Path(path)
    if not P.is_file():
        print("대상 없음:", P)
        return 2
    try:
        raw = P.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError) as e:  # 261220-1807G: 못 읽으면 traceback 없이 실패
        print('대상 읽기 실패:', P, e)
        return 2
    pat = re.compile(r'(<style[^>]*>)(.*?)(</style>)', re.S)
    if not pat.search(raw):  # 261220-1453 style 0개를 성공으로 위장하지 않는다
        print('RESULT: FAIL — style 블록이 없어요')
        return 1
    total = {'blocks': 0, 'dropped_decls': 0, 'emptied_rules': 0, 'skipped_blocks': 0}

    def repl(m):
        old = m.group(2)
        if not old.strip():
            return m.group(0)
        new, st = clean_css(old)
        total['blocks'] += 1
        total['dropped_decls'] += st['dropped_decls']
        total['emptied_rules'] += st['emptied_rules']
        total['skipped_blocks'] += st.get('skipped', 0)
        return m.group(1) + new + m.group(3)

    new_raw = pat.sub(repl, raw)
    print('template bytes %d -> %d (saved %d)' % (len(raw.encode()), len(new_raw.encode()), len(raw.encode()) - len(new_raw.encode())))
    print('stats', total)

    old_blocks = [m.group(2) for m in pat.finditer(raw)]
    new_blocks = [m.group(2) for m in pat.finditer(new_raw)]
    bad = 0
    for i, (a, b) in enumerate(zip(old_blocks, new_blocks)):
        ea = eff_map(a)
        eb = eff_map(b)
        if ea != eb:
            bad += 1
            if bad <= 3:
                ka = set(ea)
                kb = set(eb)
                print('MISMATCH block', i, 'lost', len(ka - kb), 'new', len(kb - ka))
    print('blocks mismatched:', bad, '/', len(old_blocks))

    if bad:
        print('RESULT: MISMATCH — 쓰지 않음')
        return 1
    if total['dropped_decls'] == 0:
        print('RESULT: NOTHING_TO_DROP — 지울 중복 선언 0건이라 파일을 건드리지 않음')
        return 0
    if not write:
        print('RESULT: CHECK_OK (dry run)')
        return 0

    # 대조 통과 → 백업 후 쓰기
    bdir = P.parent / 'backups'
    bdir.mkdir(parents=True, exist_ok=True)
    bpath = bdir / ('template.html.bak_cssdedupe_' + time.strftime('%Y%m%d_%H%M%S'))
    n = 2
    while bpath.exists():  # 261220-1807G: 같은 초 백업이 앞 백업을 덮지 않게
        bpath = bdir / ('template.html.bak_cssdedupe_' + time.strftime('%Y%m%d_%H%M%S') + f'_{n}')
        n += 1
    shutil.copy2(P, bpath)
    # 261220-1807G: 임시 파일에 다 쓴 뒤 바꿔 중단돼도 템플릿이 반쯤 깨지지 않게
    tmp = P.with_name(P.name + '.tmp_cssdedupe')
    try:
        tmp.write_text(new_raw, encoding='utf-8')
        tmp.replace(P)
    except OSError as e:
        print('쓰기 실패:', P, e)
        try:
            tmp.unlink()
        except OSError:
            pass
        return 1
    print('WRITTEN. backup:', bpath)
    return 0


def main():
    ap = argparse.ArgumentParser(description='music_src/template.html CSS 중복 선언 정리/대조')
    ap.add_argument('--check', action='store_true', help='바꾸지 않고 대조만 (기본)')
    ap.add_argument('--write', action='store_true', help='유효 맵이 같을 때만 백업 후 적용')
    ap.add_argument('--path', default=P_DEFAULT, help='대상 template.html 경로')
    a = ap.parse_args()
    if a.check and a.write:  # 261220-1453 확인만 하려다 쓰는 사고 방지
        ap.error('--check와 --write는 같이 쓸 수 없어요')
    sys.exit(run(a.path, write=a.write))


if __name__ == '__main__':
    main()
