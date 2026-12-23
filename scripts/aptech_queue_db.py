#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""앱테크 출첵 알림 Redis 지연큐 + SQLite 포인트 이력 (261217-DB08).

261220-1251: 상태파일이 없거나 깨졌거나 state 가 객체가 아니면 queue-add·points-sync 는
빈 상태로 성공하지 않고 StateError 로 또렷이 실패한다(종료 1). selftest FAIL 도 종료 1.

- Redis ZSET `aptech:notify:queue:<who>`: 점수=발송 시각 epoch. `queue-add` 가 출첵 항목마다
  다음 알림 시각을 넣고, `queue-due` 가 지금 시각(<= now)인 것만 꺼내 `aptech:notify:sent:<who>`
  (리스트)로 옮긴다 — 같은 알림이 두 번 나가지 않는다.
- SQLite `~/.hermes/runtime/state/aptech/points.db`:
  table point_history(who, kind, ref, date, amount, reward, site, name, created_at) — UNIQUE(who, kind, ref)
  NAS state_<who>.json 의 earnings(확정 수익)와 checkins(출첵 기록)에서 적립 이력을 채운다.
- 네이버 항목은 건너뛴다(티켓 조건). 추천인 코드는 다루지 않는다.
"""
import argparse, hashlib, json, math, os, re, sqlite3, sys, time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import redis

KST = timezone(timedelta(hours=9))
STORE_DIR = Path('/mnt/nas_10tb/hermes/99_시스템_운영_백업/aptech')
LOCAL_DIR = Path('/home/fred9303/.hermes/runtime/state/aptech')
DB_PATH = LOCAL_DIR / 'points.db'
REDIS_HOST, REDIS_PORT = '127.0.0.1', 6379
EXCLUDE_SITE_WORDS = ('네이버', 'naver')


def _dir():
    try:
        STORE_DIR.mkdir(parents=True, exist_ok=True)
        p = STORE_DIR / '.wtest'
        p.write_text('ok', encoding='utf-8'); p.unlink(missing_ok=True)
        return STORE_DIR
    except Exception:
        LOCAL_DIR.mkdir(parents=True, exist_ok=True)
        return LOCAL_DIR


def _r():
    return redis.Redis(host=REDIS_HOST, port=REDIS_PORT, decode_responses=True)


class StateError(Exception):
    """상태파일이 없거나 깨졌거나 state 가 객체가 아닐 때 — 빈 상태로 성공하지 않는다(261220-1251)."""


def _validate_who(who):
    # 261220-1733D: who가 상태파일 경로를 벗어나지 않게 한다
    if not isinstance(who, str) or not re.fullmatch(r"[\w-]{1,64}", who):
        raise StateError('who 모양이 잘못됐습니다: %r' % (who,))
    return who


def _validate_limit(limit):
    if isinstance(limit, bool) or not isinstance(limit, int) or not 1 <= limit <= 100:
        raise StateError('limit은 1~100 정수여야 합니다: %r' % (limit,))
    return limit


def _parse_at(at):
    m = re.fullmatch(r"(\d{1,2}):(\d{2})", str(at or "").strip())
    if not m or int(m.group(1)) > 23 or int(m.group(2)) > 59:
        raise StateError('--at은 HH:MM(00:00~23:59)이어야 합니다: %r' % (at,))
    return int(m.group(1)), int(m.group(2))


def _amount(v):
    if isinstance(v, bool) or v is None:
        return None
    try:
        n = float(v)
    except (TypeError, ValueError):
        return None
    return n if math.isfinite(n) else None


def _list_field(st, key):
    v = st.get(key)
    if v is None:
        return []
    if not isinstance(v, list):
        raise StateError('상태파일의 %s 가 목록이 아닙니다' % key)
    return v


def _state(who):
    who = _validate_who(who)
    p = _dir() / ('state_%s.json' % who)
    if not p.exists():
        raise StateError('상태파일이 없습니다: %s' % p)
    try:
        raw = json.loads(p.read_text(encoding='utf-8'))
    except Exception as e:
        raise StateError('상태파일을 읽을 수 없습니다(깨짐): %s (%s)' % (p, e))
    if not isinstance(raw, dict):
        raise StateError('상태파일 최상위가 객체가 아닙니다: %s' % p)
    st = raw.get('state')
    if not isinstance(st, dict):
        raise StateError('상태파일의 state 가 객체가 아닙니다: %s' % p)
    return st


def _skip(text):
    t = str(text or '').lower()
    return any(w in t for w in EXCLUDE_SITE_WORDS)


def qkey(who): return 'aptech:notify:queue:%s' % who
def skey(who): return 'aptech:notify:sent:%s' % who


def queue_add(who, at='08:30', offset_min=0):
    hh, mm = _parse_at(at)
    st = _state(who)
    r = _r()
    now = datetime.now(KST)
    due = now.replace(hour=hh, minute=mm, second=0, microsecond=0) + timedelta(minutes=int(offset_min))
    if due <= now:
        due += timedelta(days=1)
    added = 0
    for c in _list_field(st, 'checkins'):
        if not isinstance(c, dict):
            continue
        label = '%s %s' % (c.get('site') or '', c.get('name') or '')
        if _skip(label):
            continue
        member = json.dumps({'id': c.get('id') or '', 'site': c.get('site') or '',
                             'name': c.get('name') or '', 'day': due.strftime('%Y-%m-%d')},
                            ensure_ascii=False, sort_keys=True)
        if r.zscore(qkey(who), member) is None:
            r.zadd(qkey(who), {member: due.timestamp()})
            added += 1
    return {'who': who, 'added': added, 'queued': r.zcard(qkey(who)), 'due_at': due.isoformat()}


def queue_due(who, now=None, limit=20):
    _validate_who(who); limit = _validate_limit(limit)
    r = _r()
    now = now or time.time()
    members = r.zrangebyscore(qkey(who), '-inf', now, start=0, num=limit)
    out = []
    for m in members:
        if r.zrem(qkey(who), m):
            r.rpush(skey(who), m)
            try:
                out.append(json.loads(m))
            except Exception:
                out.append({'raw': m})
    return {'who': who, 'due': len(out), 'items': out, 'left': r.zcard(qkey(who))}


def _db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(DB_PATH), timeout=15)
    c.execute('''CREATE TABLE IF NOT EXISTS point_history (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        who TEXT NOT NULL, kind TEXT NOT NULL, ref TEXT NOT NULL,
        date TEXT, amount REAL DEFAULT 0, reward TEXT, site TEXT, name TEXT,
        created_at TEXT, UNIQUE(who, kind, ref))''')
    c.execute('CREATE INDEX IF NOT EXISTS idx_ph_who_date ON point_history(who, date)')
    return c


def points_sync(who):
    st = _state(who)
    c = _db()
    ins = 0; skipped = 0
    for e in _list_field(st, 'earnings'):
        if not isinstance(e, dict):
            continue
        site = str(e.get('site') or ''); name = str(e.get('name') or '')
        if _skip(site + name):
            continue
        amount = _amount(e.get('amount') or 0)
        if amount is None:
            skipped += 1
            continue
        ref = str(e.get('id') or hashlib.sha1((site + name + str(e.get('date'))).encode()).hexdigest()[:12])
        cur = c.execute('INSERT OR IGNORE INTO point_history (who, kind, ref, date, amount, reward, site, name, created_at) '
                        'VALUES (?,?,?,?,?,?,?,?,?)',
                        (who, 'earning', ref, str(e.get('date') or '')[:10], amount,
                         str(e.get('reward') or ''), site, name, datetime.now(KST).isoformat(timespec='seconds')))
        ins += cur.rowcount
    for ck in _list_field(st, 'checkins'):
        if not isinstance(ck, dict) or not ck.get('doneDate'):
            continue
        site = str(ck.get('site') or ''); name = str(ck.get('name') or '')
        if _skip(site + name):
            continue
        ref = '%s_%s' % (ck.get('id') or name, ck.get('doneDate'))
        cur = c.execute('INSERT OR IGNORE INTO point_history (who, kind, ref, date, amount, reward, site, name, created_at) '
                        'VALUES (?,?,?,?,?,?,?,?,?)',
                        (who, 'checkin', ref, str(ck.get('doneDate'))[:10], 0,
                         str(ck.get('reward') or ''), site, name, datetime.now(KST).isoformat(timespec='seconds')))
        ins += cur.rowcount
    c.commit()
    n = c.execute('SELECT count(*) FROM point_history WHERE who=?', (who,)).fetchone()[0]
    tot = c.execute('SELECT coalesce(sum(amount),0) FROM point_history WHERE who=? AND kind=?', (who, 'earning')).fetchone()[0]
    c.close()
    return {'who': who, 'inserted': ins, 'skipped_bad_amount': skipped, 'rows': n, 'earning_total': tot, 'db': str(DB_PATH)}


def points_list(who, limit=10):
    _validate_who(who); limit = _validate_limit(limit)
    c = _db()
    rows = c.execute('SELECT kind, date, amount, reward, site, name FROM point_history WHERE who=? '
                     'ORDER BY date DESC, id DESC LIMIT ?', (who, limit)).fetchall()
    n = c.execute('SELECT count(*) FROM point_history WHERE who=?', (who,)).fetchone()[0]
    c.close()
    return {'who': who, 'rows': n, 'recent': [dict(zip(('kind', 'date', 'amount', 'reward', 'site', 'name'), r)) for r in rows]}


def selftest():
    who = 'kr3test'
    r = _r()
    r.delete(qkey(who), skey(who))
    # 시험용 가짜 상태: 출첵 2건(네이버 1건 포함) + 확정 수익 2건(네이버 1건 포함)
    fake = _dir() / ('state_%s.json' % who)
    fake.write_text(json.dumps({'state': {
        'earnings': [
            {'id': 'e1', 'site': '토스', 'name': '출첵', 'date': '2026-12-17', 'amount': 100, 'reward': '포인트', 'status': 'confirmed'},
            {'id': 'e2', 'site': '네이버', 'name': '포인트', 'date': '2026-12-17', 'amount': 50, 'reward': '포인트', 'status': 'confirmed'}],
        'checkins': [
            {'id': 'c1', 'site': '지마켓', 'name': '출첵', 'doneDate': '2026-12-17', 'reward': '캐시'},
            {'id': 'c2', 'site': '네이버페이', 'name': '출첵', 'doneDate': '2026-12-17', 'reward': '포인트'}]}},
        ensure_ascii=False), encoding='utf-8')
    a = queue_add(who, at='08:30')
    d0 = queue_due(who, now=time.time())
    d1 = queue_due(who, now=time.time() + 86400 * 2)
    d2 = queue_due(who, now=time.time() + 86400 * 2)
    p1 = points_sync(who)
    p2 = points_sync(who)
    pl = points_list(who, 5)
    fake.unlink(missing_ok=True)
    c = _db(); c.execute('DELETE FROM point_history WHERE who=?', (who,)); c.commit(); c.close()
    r.delete(qkey(who), skey(who))
    ok = (a['added'] == 1 and d0['due'] == 0 and d1['due'] == 1 and d2['due'] == 0
          and p1['inserted'] == 2 and p2['inserted'] == 0 and pl['rows'] == 2)
    print(json.dumps({'selftest': 'PASS' if ok else 'FAIL', 'add': a['added'], 'due_before': d0['due'],
                      'due_after': d1['due'], 'due_again': d2['due'], 'pts_first': p1['inserted'],
                      'pts_second': p2['inserted'], 'pts_rows': pl['rows'],
                      'naver_rows': sum(1 for x in pl['recent'] if '네이버' in (x.get('site') or ''))},
                     ensure_ascii=False))
    return ok


if __name__ == '__main__':
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    ap = argparse.ArgumentParser()
    ap.add_argument('cmd', choices=['queue-add', 'queue-due', 'points-sync', 'points-list', 'selftest'])
    ap.add_argument('who', nargs='?', default='jiwoo')
    ap.add_argument('--at', default='08:30')
    ap.add_argument('--limit', type=int, default=20)
    a = ap.parse_args()
    try:
        if a.cmd == 'queue-add': print(json.dumps(queue_add(a.who, a.at), ensure_ascii=False))
        elif a.cmd == 'queue-due': print(json.dumps(queue_due(a.who, limit=a.limit), ensure_ascii=False))
        elif a.cmd == 'points-sync': print(json.dumps(points_sync(a.who), ensure_ascii=False))
        elif a.cmd == 'points-list': print(json.dumps(points_list(a.who, a.limit), ensure_ascii=False))
        else:
            if not selftest():
                sys.exit(1)
    except (StateError, ValueError) as e:
        print(json.dumps({'ok': False, 'error': str(e)}, ensure_ascii=False))
        sys.exit(1)
