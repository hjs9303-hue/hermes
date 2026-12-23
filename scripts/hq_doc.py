#!/usr/bin/env python3
"""hq_doc — 구조 문서의 '현황' 칸을 실제 시스템에서 다시 만들어 채운다.

지우님 지시(2026-12-13): "고정된 값이 아니라 동적으로 바뀌는 거지?"
→ 사람이 쓰는 것은 원칙·결정뿐. 숫자·구성·상태는 이 스크립트가 매번 새로 만든다.

사용
  hq_doc.py            구조_현행 문서의 AUTO 구역만 다시 씀(백업 남김)
  hq_doc.py --print    결과만 화면에
"""
import os, re, sys, glob, json, time, shutil, subprocess
from hermes_secrets import read as _hs_read  # 2026-12-13 피클4: 비밀 단일 입구

DOC = '/mnt/nas_10tb/hermes/04_에이전트_협업/공유/구조_현행_2026-12-14.md'
Q = '/home/fred9303/.hermes/local_queue/백로그_큐'
NICK = {'pickle': '피클', 'pickle_2': '피클2', 'pickle_3': '피클3', 'pickle_4': '피클4',
        'keyring': '키링', 'keyring_2': '키링2', 'keyring_3': '키링3', 'keyring_4': '키링4',
        'muse': '뮤즈', 'muse_2': '뮤즈2', 'queing': '큐잉', 'queing_2': '큐잉2', "queing": '큐잉',
        'hermes': '헤르메스', 'hermes_2': '헤르메스2', 'gemini': '제미나이',
        'gemini_2': '제미나이2', 'gemini_3': '제미나이3', 'gemini_4': '제미나이4',
        'gemini_5': '제미나이5'}


def ko(n):
    return NICK.get(n, n)


def sh(cmd):
    try:
        return subprocess.run(cmd, shell=True, capture_output=True, text=True, timeout=15).stdout
    except Exception:
        return ''


def build():
    L = ['<!-- AUTO:현황 (hq_doc.py가 매번 다시 만든다. 손으로 고치지 말 것) -->',
         '### 현황 (자동 생성 · %s)' % time.strftime('%Y-%m-%d %H:%M'), '']
    counts = {}
    for folder in ('대기', '진행중', '보류', '완료'):
        # 세는 도중에 파일이 옮겨질 수 있다(다른 일꾼이 동시에 작업). 그때는 건너뛴다.
        n = 0
        try:
            for p in glob.glob(os.path.join(Q, folder, '**', '*.md'), recursive=True):
                try:
                    if '.bak' in os.path.basename(p):
                        continue
                    os.stat(p)
                    n += 1
                except OSError:
                    continue
        except Exception:
            pass
        counts[folder] = n
    L.append('- **큐**: ' + ' · '.join('%s %d' % (k, v) for k, v in counts.items()))

    try:
        active = sorted(d for d in os.listdir(os.path.join(Q, '진행중'))
                        if os.path.isdir(os.path.join(Q, '진행중', d)))
    except OSError:
        active = []
    busy = []
    for d in active:
        try:
            fs = glob.glob(os.path.join(Q, '진행중', d, '*.md'))
        except OSError:
            continue
        real = [f for f in fs if '.bak' not in os.path.basename(f)]
        if real:
            busy.append(d)
    L.append('- **지금 일하는 사람**: ' + (', '.join(ko(b) for b in busy) if busy else '없음'))
    L.append('- **폴더 있는 사람**: %d명' % len(active))

    timers = sh("systemctl --user list-timers --all --no-pager | wc -l").strip()
    failed = sh("systemctl --user --failed --no-pager | grep -c 'loaded failed'").strip() or '0'
    runner = sh("systemctl --user is-active hq-run.timer").strip()
    L.append('- **타이머**: 약 %s개 · 실패 유닛 %s개 · 러너 `hq-run.timer` %s' % (timers, failed, runner))

    dcount = sh("docker ps --format '{{.Names}}' | wc -l").strip()
    L.append('- **도커**: %s개 실행 중' % dcount)

    idx = sh("curl -s -m 4 -H 'Authorization: Bearer " + _hs_read("shared_a7a71514") + "' "
             "http://127.0.0.1:7700/indexes").strip()
    try:
        total = json.loads(idx).get('total')
        L.append('- **검색 인덱스**: %s개' % total)
    except Exception:
        L.append('- **검색 인덱스**: 확인 실패')

    data = os.path.expanduser('~/.hermes/services/runtime/dashboard/data')
    nj = len(glob.glob(os.path.join(data, '*.json')))
    ns = len(glob.glob(os.path.join(data, '_schemas', '*.json')))
    L.append('- **대시보드 데이터**: JSON %d개 · 스키마 %d개 (%.0f%% 커버)' %
             (nj, ns, (ns * 100.0 / nj) if nj else 0))

    L.append('- **문서**: 공유 md %d개' % len(glob.glob('/mnt/nas_10tb/hermes/04_에이전트_협업/공유/*.md')))
    L.append('')
    L.append('<!-- /AUTO -->')
    return '\n'.join(L)


USAGE = '사용법: hq_doc.py [--print]  (무인자=현황 칸 갱신, --print=보기만)'


def main():
    args = sys.argv[1:]
    if args in (['-h'], ['--help']):
        print(USAGE)
        return 0
    if args not in ([], ['--print']):
        print(USAGE, file=sys.stderr)
        return 2
    block = build()
    if args == ['--print']:
        print(block)
        return 0
    if not os.path.exists(DOC):
        print('문서 없음:', DOC)
        return 1
    t = open(DOC, encoding='utf-8').read()
    if '<!-- AUTO:현황' in t:
        new = re.sub(r'<!-- AUTO:현황[\s\S]*?<!-- /AUTO -->', block, t)
    else:
        marker = '## 1. 사람 구성'
        new = t.replace(marker, block + '\n' + marker, 1)
    if new == t:
        print('바뀐 것 없음')
        return 0
    shutil.copy2(DOC, DOC + '.bak_doc')
    open(DOC, 'w', encoding='utf-8').write(new)
    print('현황 칸 갱신:', time.strftime('%H:%M'))
    return 0


if __name__ == '__main__':
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
