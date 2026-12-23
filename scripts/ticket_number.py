#!/usr/bin/env python3
"""티켓 번호 발급 한 곳 (261215-135).

번호 겹침 원인:
  - prework_supply.py 는 대기/완료/보류만 훑고 파일명만 봤다.
    진행중/<에이전트>/ 안에 이미 배정된 번호를 못 봐서 같은 번호를 다시 냈다.
  - 두 프로세스가 같은 순간에 만들면 둘 다 같은 max+1 을 계산했다.

해결: 번호는 queue_board.next_ticket_id(대기·진행중 하위폴더·보류·완료·취소 전부 봄)
로 받고, 파일 잠금(.티켓번호.lock) + 예약 파일(.티켓번호_예약)로 같은 순간에도
서로 다른 번호를 준다.

쓰는 법:
    from ticket_number import alloc_id
    tid = alloc_id(root)          # root 기본값은 공유 백로그_큐
"""
import datetime
import fcntl
import pathlib
import sys

Q_DEFAULT = pathlib.Path('/home/fred9303/.hermes/local_queue/백로그_큐')
SCRIPTS = pathlib.Path.home() / '.hermes' / 'scripts'


def _qb_next(root):
    s = str(SCRIPTS)
    if s not in sys.path:
        sys.path.insert(0, s)
    from queue_board import next_ticket_id
    return next_ticket_id(root)


def alloc_id(root=None):
    """잠금 안에서 오늘 번호 하나를 예약해 돌려준다. 동시 호출에도 서로 다르다."""
    root = pathlib.Path(root) if root else Q_DEFAULT
    lock = root / '.티켓번호.lock'
    reserve = root / '.티켓번호_예약'
    with open(lock, 'a+', encoding='utf-8') as lf:
        try:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        except Exception:
            pass
        today = datetime.datetime.now().astimezone().strftime('%y%m%d')
        res_date, res_seq = '', 0
        try:
            raw = reserve.read_text(encoding='utf-8').strip()
            if ':' in raw:
                res_date, res_seq = raw.split(':', 1)
                res_seq = int(res_seq)
        except Exception:
            pass
        seq = int(_qb_next(root).split('-')[1])
        if res_date == today:
            seq = max(seq, res_seq + 1)
        try:
            reserve.write_text(f'{today}:{seq}', encoding='utf-8')
        except Exception:
            pass
        return f'{today}-{seq:02d}'
