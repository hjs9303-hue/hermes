#!/usr/bin/env python3
"""팀 보드(대시보드판) — 티켓 폴더를 읽어 대시보드의 team.html을 다시 그린다.
2026-12-13 지우님 지시: 앱 화면이 아니라 대시보드에 구현."""
import glob, html, json, os, re, time

Q = '/home/fred9303/.hermes/local_queue/백로그_큐'
OUT = os.path.expanduser('~/.hermes/services/runtime/dashboard/team.html')
한글 = {'pickle_4': '피클4', 'pickle_3': '피클3', 'pickle_2': '피클2', 'pickle': '피클1',
        'keyring_4': '키링4', 'keyring_3': '키링3', 'keyring_2': '키링2', 'keyring': '키링1',
        'muse_2': '뮤즈2', 'muse': '뮤즈', 'queing_2': '큐잉2', 'queing': '큐잉', 'hermes': '헤르메스'}


def field(t, name, default=''):
    m = re.search(r'^%s:\s*"?(.+?)"?$' % name, t, re.M)
    return m.group(1) if m else default


def read(f):
    t = open(f, encoding='utf-8', errors='replace').read()
    b = os.path.basename(f)
    tid = b.split('_')[0]
    if tid == 'auto':
        tid = 'auto_' + b.split('_')[1]
    chunks = len(re.findall(r'조각\s*([0-9]+)[^:]*:', t))
    done = len(re.findall(r'조각\s*[0-9]+[^\n]*(?:끝|완료|됨)', t))
    return {
        'id': tid, '제목': (field(t, 'title') or b[:-3])[:44],
        '조각수': chunks, '끝난조각': done,
        '팀': '## 팀 구성' in t,
        '다음': field(t, '다음'),
        'prio': field(t, 'prio', '2'),
        '조용한분': round((time.time() - os.path.getmtime(f)) / 60),
    }


def bar(d, n):
    if not n:
        return '<span class="solo">개인 일</span>'
    cells = ''.join('<i class="%s"></i>' % ('on' if k < d else '') for k in range(n))
    return '<span class="chunks">%s</span><span class="cnt">%d/%d 조각</span>' % (cells, d, n)


def person(who, items):
    rows = ''.join(
        '<div class="t %s"><div class="tt">%s</div><div class="meta">%s<span class="q">%d분째 조용</span>'
        '%s%s<span class="p">우선 %s</span></div></div>' % (
            'warn' if i['조용한분'] > 30 else ('mild' if i['조용한분'] > 15 else ''),
            html.escape(i['제목']), bar(i['끝난조각'], i['조각수']), i['조용한분'],
            '<span class="badge">팀</span>' if i['팀'] else '',
            '<span class="next">→ %s</span>' % html.escape(i['다음']) if i['다음'] else '',
            i['prio'])
        for i in items)
    return '<div class="person"><div class="who">%s</div>%s</div>' % (html.escape(한글.get(who, who)), rows or '<div class="idle">쉬는 중</div>')


def main():
    people = {}
    for f in glob.glob(os.path.join(Q, '진행중', '*', '*.md')):
        if '.bak' in os.path.basename(f):
            continue
        who = os.path.basename(os.path.dirname(f))
        people.setdefault(who, []).append(read(f))
    order = ['pickle_4', 'pickle_2', 'pickle_3', 'keyring_4', 'keyring_2', 'keyring_3', 'muse_2', 'queing_2', 'hermes']
    blocks = ''.join(person(w, people[w]) for w in sorted(people, key=lambda x: order.index(x) if x in order else 99))
    wait = [read(f) for f in glob.glob(os.path.join(Q, '대기', '*.md')) if '.bak' not in os.path.basename(f)]
    wait.sort(key=lambda x: x['prio'])
    wait_html = ''.join('<div class="w"><span class="p">P%s</span>%s%s</div>' % (
        w['prio'], html.escape(w['제목']), '<span class="badge">팀</span>' if w['팀'] else '') for w in wait) \
        or '<div class="idle">대기 없음</div>'

    page = '''<!doctype html><html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>팀 보드</title>
<link rel="manifest" href="/manifest-team.json">
<meta name="theme-color" content="#1f6f43">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="apple-mobile-web-app-title" content="팀 보드">
<link rel="apple-touch-icon" sizes="180x180" href="/team-icon-180.png">
<style>
:root{--bg:#f6f3ec;--ink:#1f1c17;--line:#ded7c9;--warn:#c2410c;--mild:#b45309;--on:#1f6f43}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font-family:-apple-system,"Apple SD Gothic Neo","Noto Sans KR",sans-serif}
header{padding:16px 16px 6px;display:flex;justify-content:space-between;align-items:baseline;gap:10px;flex-wrap:wrap}
h1{margin:0;font-size:19px;letter-spacing:-.3px}
.sub{color:#6b6357;font-size:12px}
nav a{color:#1f6f43;font-size:12px;text-decoration:none;margin-left:10px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(168px,1fr));gap:9px;padding:10px 16px 16px}
.person{background:#fffdf8;border:1px solid var(--line);border-radius:14px;padding:10px}
.who{font-size:13px;font-weight:700;margin-bottom:7px}
.t{border-top:1px solid #efe9dc;padding:7px 0 4px}.t:first-of-type{border-top:0}
.tt{font-size:12px;line-height:1.35}
.meta{margin-top:5px;display:flex;flex-wrap:wrap;gap:6px;align-items:center;font-size:10.5px;color:#6b6357}
.chunks i{display:inline-block;width:12px;height:5px;border-radius:2px;background:#e6dfd0;margin-right:2px}
.chunks i.on{background:var(--on)}
.cnt{color:var(--on);font-weight:600}
.warn .q{color:var(--warn);font-weight:700}.mild .q{color:var(--mild)}
.badge{background:#1f6f43;color:#fff;border-radius:6px;padding:0 5px;font-size:9.5px}
.next{background:#1d4ed8;color:#fff;border-radius:6px;padding:0 6px;font-weight:700}
.p{border:1px solid var(--line);border-radius:6px;padding:0 5px}
.idle{color:#9a9285;font-size:11.5px;padding:4px 0}
h2{font-size:13px;margin:4px 16px 6px;color:#5c554a}
.wrap{display:flex;flex-direction:column;gap:5px;padding:0 16px 22px}
.w{background:#fffdf8;border:1px solid var(--line);border-radius:10px;padding:8px 10px;font-size:12px;display:flex;gap:7px;align-items:center}
footer{padding:0 16px 20px;color:#8b8375;font-size:10.5px}
</style></head><body>
<header><div><h1>팀 보드</h1>
<div class="sub">%s 기준 · 사람 %d명 일하는 중 · 30분 넘게 조용하면 주황</div></div>
<nav><a href="/">홈</a><a href="/collab.html">협업</a><a href="/team.html">팀 보드</a></nav></header>
<div class="grid">%s</div>
<h2>기다리는 일</h2><div class="wrap">%s</div>
<footer>조각 막대는 팀 티켓의 진척입니다. 한 조각은 30분이 상한이고, 파란 화살표는 다음 타자입니다.</footer>
<script src="/static/shared/pwa-install.js" data-app="team" data-sw="/team-sw.js" data-scope="/team.html" data-name="팀 보드" data-color="#1f6f43" defer></script>
</body></html>''' % (time.strftime('%H:%M'), len(people), blocks, wait_html)

    import tempfile as _tf
    _d = os.path.dirname(OUT)
    _fd, _tmp = _tf.mkstemp(prefix='.team_', suffix='.html', dir=_d)
    with os.fdopen(_fd, 'w', encoding='utf-8') as _f:
        _f.write(page)
    os.replace(_tmp, OUT)   # 444 잠금이어도 원자적으로 교체(디렉터리 쓰기 권한만 필요)
    try:
        os.chmod(OUT, 0o444)
    except Exception:
        pass
    print(json.dumps({'ok': True, '사람': len(people), '대기': len(wait), 'out': OUT}, ensure_ascii=False))


if __name__ == '__main__':
    main()
