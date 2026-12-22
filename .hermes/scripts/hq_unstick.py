#!/usr/bin/env python3
"""hq_unstick — '막혔다'고 보고만 하고 진행중 폴더에 남아 있는 티켓을 보류로 옮긴다.

왜 필요한가 (2026-12-13 사례):
피클3가 09:18부터 283번(NAS DSM 보안구멍)을 쥐고 "보류 — 관리자 승인 필요"라고
두 번 보고했는데, 티켓은 진행중 폴더에 그대로 있었다. 1인1티켓 규칙 때문에
새 일을 못 잡아 40분을 놀았다. 쉬는 게 아니라 막힌 일에 묶여 있던 것이다.

사용
  hq_unstick.py            대상만 보여준다
  hq_unstick.py --apply    보류/로 옮긴다(내용은 그대로, .bak 남김)
"""
import os, re, sys, glob, shutil, datetime

Q = os.environ.get('HQ_QUEUE_ROOT', '/home/fred9303/.hermes/local_queue/백로그_큐')
sys.path.insert(0, os.path.expanduser('~/.hermes/scripts'))
import hold_three as _hold  # 보류 세 칸 강제(2026-12-14)
STALE_MIN = 8


def find():
    out = []
    now = datetime.datetime.now().timestamp()
    for p in glob.glob(os.path.join(Q, '진행중', '*', '*.md')):
        if '.bak' in os.path.basename(p) or os.path.basename(p).startswith('.'):
            continue
        t = open(p, encoding='utf-8', errors='replace').read()
        tail = t[-800:]
        if not re.search(r'보류\s*[—-]|blocked|막힘|승인 필요', tail):
            continue
        age = (now - os.path.getmtime(p)) / 60.0
        if age < STALE_MIN:
            continue
        out.append((p, age))
    return out


USAGE = '사용법: hq_unstick.py [--apply]  (무인자=미리보기, --apply 단독=실제로 보류로 옮김)'


def main():
    args = sys.argv[1:]
    if args in (['-h'], ['--help']):
        print(USAGE)
        return 0
    if args not in ([], ['--apply']):
        print(USAGE, file=sys.stderr)
        return 2
    apply_ = args == ['--apply']
    hits = find()
    if not hits:
        print('막힌 채 쥐고 있는 티켓 없음')
        return 0
    now = datetime.datetime.now().astimezone().strftime('%Y-%m-%dT%H:%M:%S+09:00')
    skipped = 0
    for p, age in hits:
        who = os.path.basename(os.path.dirname(p))
        print('· %-28s 쥔 사람 %-8s %.0f분째 변화 없음' % (os.path.basename(p)[:28], who, age))
        _miss = _hold.missing(open(p, encoding='utf-8', errors='replace').read())
        if _miss:
            skipped += 1
            print('  보류 세 칸 빠짐(%s) — 옮기지 않음. 티켓에 세 칸을 적어야 보류로 넘어간다.'
                  % ', '.join(_miss))
            continue
        if not apply_:
            continue
        t = open(p, encoding='utf-8').read()
        t2 = re.sub(r'^status:.*$', 'status: "대기"', t, count=1, flags=re.M)  # 2026-12-22 보류 폐지
        if 'status:' not in t2[:600]:
            t2 = t2.replace('---\n', '---\nstatus: "대기"\nready: "false"\n', 1)
        t2 += '\n## ⛔ 대기(막힘)로 옮김 (%s, hq_unstick)\n- 진행중에 남아 있으면 1인1티켓 규칙 때문에 그 일꾼이 새 일을 못 잡는다.\n- 막힌 이유를 풀면 다시 진행중으로 옮기면 된다.\n' % now
        shutil.copy2(p, p + '.bak_unstick')
        _dst = os.path.join(Q, '대기', os.path.basename(p))
        open(_dst, 'w', encoding='utf-8').write(t2)
        if os.path.abspath(_dst) != os.path.abspath(p):
            os.remove(p)
        print('  → 대기(막힘)/로 이동')
    if not apply_:
        print('\n(--apply 로 옮긴다)')
    return 6 if skipped else 0


if __name__ == '__main__':
    sys.exit(main())
