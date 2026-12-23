#!/usr/bin/env python3
"""music_sync_gate — 음악앱 '모듈→라이브' 재분해가 맞았는지 자동 판정한다.

성공 기준은 하나다: `--write` 없이 빌드한 결과의 본문이 라이브와 같은가.
같으면 그때부터 build.py --write 가 안전하다. 다르면 몇 바이트, 몇 블록이 다른지 보여준다.
라이브 파일은 절대 쓰지 않는다."""
import hashlib, json, os, re, subprocess, sys, time

D = os.path.expanduser('~/.hermes/services/runtime/dashboard')
LIVE = os.path.join(D, 'music.html')
SRC = os.path.join(D, 'music_src')
DIST = os.path.join(SRC, 'dist', 'music.html')
USAGE = '사용법: python3 music_sync_gate.py  (인자 없음: 빌드본과 라이브 본문이 같은지 판정)'


def md5(p):
    h = hashlib.md5()
    with open(p, 'rb') as f:
        for b in iter(lambda: f.read(1 << 20), b''):
            h.update(b)
    return h.hexdigest()


def body(p):
    t = open(p, encoding='utf-8', errors='replace').read()
    m = re.search(r'<body[\s\S]*</body>', t)
    return m.group(0) if m else t


def head(p):
    # 261220-1826C: 테마·버전 링크는 head에 있어 본문만 같아도 화면이 다르다
    t = open(p, encoding='utf-8', errors='replace').read()
    m = re.search(r'<head[\s\S]*?</head>', t)
    return m.group(0) if m else ''


def _body_text_len(p):
    # 261220-1465: 태그만 있는 빈 본문은 통과 근거가 못 된다
    inner = re.sub(r'<[^>]+>', ' ', body(p))
    return len(re.sub(r'\s+', '', inner))


def main(argv=None):
    args = sys.argv[1:] if argv is None else argv
    if args:
        if args in (['-h'], ['--help']):
            print(USAGE); return 0
        print(USAGE, file=sys.stderr); return 2
    if not os.path.exists(LIVE):
        print(json.dumps({'ok': False, 'why': '라이브 없음'})); return 1
    # 261220-377: 사라졌거나 못 읽는 파일에서 traceback 으로 죽지 않고 판정을 남긴다
    try:
        live_md5 = md5(LIVE)
        live_body = hashlib.md5(body(LIVE).encode()).hexdigest()
    except OSError as e:
        print(json.dumps({'ok': False, 'why': '라이브 못 읽음',
                          'error': str(e)[:200]}, ensure_ascii=False)); return 1

    _build_started = time.time()
    try:
        r = subprocess.run([sys.executable, os.path.join(SRC, 'build.py')],
                           capture_output=True, text=True, timeout=180, cwd=SRC)
    except subprocess.TimeoutExpired:
        # 261219-MSG1: 빌드가 안 끝난 것과 통과를 구분 (옛 산출물로 판정 금지)
        print(json.dumps({'ok': False, 'why': '빌드 시간초과'}, ensure_ascii=False)); return 1
    except OSError as e:
        # 261220-1293: 빌드 폴더·실행 파일이 없어도 traceback이 아니라 판정 실패
        print(json.dumps({'ok': False, 'why': '빌드 실행 불가', 'error': str(e)[:200]}, ensure_ascii=False)); return 1
    if r.returncode != 0:
        # 261219-MSG1: 빌드 실패면 옛 dist와 비교하지 않음
        print(json.dumps({'ok': False, 'why': '빌드 실패',
                          'stderr': (r.stderr or r.stdout or '')[-200:]}, ensure_ascii=False)); return 1
    # 261220-1826C: 빌드가 dist를 다시 쓰지 않았으면 낡은 산출물로 판정 금지
    try:
        if os.path.exists(DIST) and os.path.getmtime(DIST) < _build_started - 1:
            print(json.dumps({'ok': False, 'why': '빌드본이 낡음 — 이번 빌드가 dist를 갱신하지 않음'}, ensure_ascii=False)); return 1
    except OSError:
        pass
    if not os.path.exists(DIST):
        print(json.dumps({'ok': False, 'why': '빌드 산출물 없음',
                          'stderr': (r.stderr or '')[-200:]}, ensure_ascii=False)); return 1

    try:
        dist_body = hashlib.md5(body(DIST).encode()).hexdigest()
        live_bytes = os.path.getsize(LIVE)
        dist_bytes = os.path.getsize(DIST)
        dist_md5 = md5(DIST)
    except OSError as e:
        print(json.dumps({'ok': False, 'why': '빌드본 못 읽음',
                          'error': str(e)[:200]}, ensure_ascii=False)); return 1
    try:
        live_text = _body_text_len(LIVE)
        dist_text = _body_text_len(DIST)
    except OSError as e:
        print(json.dumps({'ok': False, 'why': '본문 못 읽음', 'error': str(e)[:200]}, ensure_ascii=False)); return 1
    if live_bytes == 0 or dist_bytes == 0 or live_text < 50 or dist_text < 50:
        # 261220-1465: 둘 다 비어 같아도 깨진 화면이다
        print(json.dumps({'ok': False, 'why': '빈 파일·빈 본문 — 통과 아님',
                          '라이브_바이트': live_bytes, '빌드본_바이트': dist_bytes,
                          '라이브_본문글자': live_text, '빌드본_본문글자': dist_text}, ensure_ascii=False)); return 1
    try:
        head_same = hashlib.md5(head(DIST).encode()).hexdigest() == hashlib.md5(head(LIVE).encode()).hexdigest() and bool(head(LIVE))
    except OSError:
        head_same = False
    same = dist_body == live_body and head_same

    # 다른 부분을 사람이 볼 수 있게: 라이브에만 있는 줄 표본
    extra = []
    if not same:
        try:
            lb = body(LIVE).splitlines()
            db = set(l.strip() for l in body(DIST).splitlines())
        except OSError:
            lb, db = [], set()
        for line in lb:
            s = line.strip()
            if len(s) > 40 and s not in db:
                extra.append(s[:100])
            if len(extra) >= 5:
                break

    print(json.dumps({
        'ok': same,
        '판정': '통과 (빌드=라이브)' if same else '어긋남 — --write 금지',
        '라이브_md5': live_md5[:12],
        '빌드본_md5': dist_md5[:12],
        '본문_같음': dist_body == live_body,
        '머리말_같음': head_same,
        '라이브에만_있는_줄_표본': extra,
        '라이브_바이트': live_bytes,
        '빌드본_바이트': dist_bytes,
    }, ensure_ascii=False))
    return 0 if same else 1


if __name__ == '__main__':
    sys.exit(main())
