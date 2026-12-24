#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""shift_rhythm_guard.py — 교번 리듬 무음·알림 가드 (#31-1, 0토큰).

교번 정본 데이터(dashboard/data/shift_morning.json)에서 오늘~3일 뒤 근무 형태를 읽어
야간·비번·수면 시간대의 quiet_window 를 계산해 state/shift_rhythm_guard.json 에 둔다.

알림 헬퍼(ntfy_core_push·telegram_sender·send_telegram_alert)는 이 가드를 보고
  · SHIFT_RHYTHM_GUARD_V1=0 이면 아무 판단도 하지 않고 기존 동작으로 복귀(1초 롤백)
  · 무음 창이고 '긴급' 키워드가 없는 일반 알림이면 발송을 건너뛴다.
교번 앱(shift.html)은 건드리지 않는 읽기 전용 오버레이이며 새 데몬·타이머를 만들지 않는다.

쓰는 법
  python3 shift_rhythm_guard.py --refresh            # 교번 데이터로 상태 갱신
  python3 shift_rhythm_guard.py --check              # 지금 무음인지 확인
  python3 shift_rhythm_guard.py --check --now 2026-12-29T11:00:00+09:00
  python3 shift_rhythm_guard.py --selftest           # 자체 점검
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

KST = timezone(timedelta(hours=9))
HOME = Path.home()
HERMES = HOME / '.hermes'
STATE_PATH = HERMES / 'state' / 'shift_rhythm_guard.json'
SHIFT_JSON = HERMES / 'services' / 'runtime' / 'dashboard' / 'data' / 'shift_morning.json'
LOG_PATH = HERMES / 'logs' / 'shift_rhythm_guard.log'
PREFERRED_OFFICE = 'gwangan'
DAYS_AHEAD = 3
FLAG_ENV = 'SHIFT_RHYTHM_GUARD_V1'
URGENT_KEYWORDS = ('긴급', '장애', 'p0', '복구', 'crash', 'critical', 'urgent', '🔥', '119')


def _parse_hm(s):
    """'HH:MM' → (h, m). 99:99 같은 깨진 시각은 None."""
    if not s:
        return None
    m = re.fullmatch(r'(\d{1,2}):(\d{2})', str(s).strip()[:5])
    if not m:
        return None
    h, mi = int(m.group(1)), int(m.group(2))
    if h > 23 or mi > 59:
        return None
    return h, mi


def _at(date_str, hm, plus_min=0, day_offset=0):
    d = datetime.strptime(date_str, '%Y-%m-%d').replace(tzinfo=KST)
    d = d + timedelta(days=day_offset, hours=hm[0], minutes=hm[1] + plus_min)
    return d


def compute_windows(days, today, days_ahead=DAYS_AHEAD):
    """days(date→entry) 에서 오늘~days_ahead일 quiet_window 목록을 계산한다."""
    windows = []

    def add(start_dt, end_dt, reason, kind):
        if end_dt <= start_dt:
            return
        windows.append({
            'start': start_dt.isoformat(),
            'end': end_dt.isoformat(),
            'reason': reason,
            'kind': kind,
        })

    for off in range(0, days_ahead + 1):
        d = today + timedelta(days=off)
        ds = d.isoformat()
        entry = days.get(ds)
        if not isinstance(entry, dict):
            continue
        t = str(entry.get('type') or '')

        if t == 'day':
            # 주간 근무 전 밤잠: 전날 22:30 ~ 출근 준비 45분 전 기상(leave_home 없으면 출근 75분 전)
            leave = _parse_hm(entry.get('leave_home'))
            start_hm = _parse_hm(entry.get('start'))
            if leave:
                wake = _at(ds, leave, plus_min=-45)
            elif start_hm:
                wake = _at(ds, start_hm, plus_min=-75)
            else:
                wake = None
            if wake:
                start = _at(ds, (22, 30), day_offset=-1)
                add(start, wake, '주간 근무 전 수면', 'pre_shift_sleep')
        elif t == 'night':
            # 야간 근무 전 수면: 전날 23:30 ~ 출근 준비 60분 전(leave_home 없으면 start 60분 전)
            leave = _parse_hm(entry.get('leave_home')) or _parse_hm(entry.get('start'))
            start = _at(ds, (23, 30), day_offset=-1)
            end = _at(ds, leave, plus_min=-60) if leave else _at(ds, (18, 0))
            if end <= start:
                start = _at(ds, (9, 30))
                end = start + timedelta(hours=6)
            add(start, end, '야간 근무 전 수면', 'night_presleep')
        elif t == 'rest':
            # 야간 후 회복 수면(비번 당일): 귀가(또는 근무 종료+45분)부터 7시간
            home = _parse_hm(entry.get('home'))
            endhm = _parse_hm(entry.get('end'))
            if home:
                base = _at(ds, home)
            elif endhm:
                base = _at(ds, endhm, plus_min=45)
            else:
                base = _at(ds, (10, 0))
            add(base, base + timedelta(hours=7), '야간 후 회복 수면(비번)', 'recovery_sleep')
        elif t in ('off', 'standby', 'd1', 'd2'):
            # 일반 수면: 23:00 ~ 다음날 08:00(휴) / 07:00(대기 S)
            start = _at(ds, (23, 0))
            wake_hm = (7, 0) if t == 'standby' else (8, 0)
            end = _at(ds, wake_hm, day_offset=1)
            reason = '대기(S) 수면' if t == 'standby' else '휴무 수면'
            add(start, end, reason, 'sleep')
    windows.sort(key=lambda w: w['start'])
    return windows


def _load_shift(shift_json):
    try:
        return json.loads(Path(shift_json).read_text(encoding='utf-8'))
    except Exception:
        return None


def _choose_office(shift_data):
    offices = shift_data.get('offices') if isinstance(shift_data, dict) else None
    if not isinstance(offices, dict) or not offices:
        return None, None
    if PREFERRED_OFFICE in offices:
        return PREFERRED_OFFICE, offices[PREFERRED_OFFICE]
    key = next(iter(offices))
    return key, offices[key]


def _active_window(windows, now_dt):
    now_s = now_dt.astimezone(KST)
    for w in windows:
        try:
            s = datetime.fromisoformat(w['start'])
            e = datetime.fromisoformat(w['end'])
        except Exception:
            continue
        if s <= now_s < e:
            return w
    return None


def refresh(now_dt=None, state_path=None, shift_json=None):
    """교번 데이터로 state/shift_rhythm_guard.json 을 새로 쓴다."""
    sp = Path(state_path) if state_path else STATE_PATH
    sj = Path(shift_json) if shift_json else SHIFT_JSON
    now_dt = (now_dt or datetime.now(KST)).astimezone(KST)
    shift_data = _load_shift(sj)
    prev = {}
    try:
        prev = json.loads(sp.read_text(encoding='utf-8'))
    except Exception:
        prev = {}
    if not isinstance(shift_data, dict):
        # 교번 데이터를 못 읽으면 기존 창을 유지하되 decided=False 로 표시해 기존 22~08 규칙에 맡긴다
        out = dict(prev) if isinstance(prev, dict) else {}
        out.update({
            'schema': 'shift_rhythm_guard.v1',
            'flag': FLAG_ENV,
            'generated_at': now_dt.isoformat(timespec='seconds'),
            'source': str(sj),
            'source_ok': False,
            'decided': False,
            'in_quiet': False,
            'current_window': None,
            'now': now_dt.isoformat(timespec='seconds'),
        })
        _atomic_write(sp, out)
        return out

    office_key, office = _choose_office(shift_data)
    days = office.get('days') if isinstance(office, dict) else {}
    if not isinstance(days, dict):
        days = {}
    windows = compute_windows(days, now_dt.date(), DAYS_AHEAD + 1)
    active = _active_window(windows, now_dt)
    coverage_until = (now_dt.date() + timedelta(days=DAYS_AHEAD)).isoformat()
    today_entry = days.get(now_dt.date().isoformat(), {}) if isinstance(days, dict) else {}
    summary = []
    for off in range(0, DAYS_AHEAD + 1):
        d = (now_dt.date() + timedelta(days=off)).isoformat()
        e = days.get(d) or {}
        summary.append({
            'date': d,
            'type': e.get('type'),
            'badge': e.get('badge'),
            'label': e.get('label'),
            'text': e.get('text'),
        })
    try:
        src_mtime = sj.stat().st_mtime
    except Exception:
        src_mtime = 0.0
    out = {
        'schema': 'shift_rhythm_guard.v1',
        'flag': FLAG_ENV,
        'generated_at': now_dt.isoformat(timespec='seconds'),
        'source': str(sj),
        'source_ok': True,
        'source_generated_at': shift_data.get('generated_at'),
        'source_mtime': src_mtime,
        'office': office_key,
        'office_name': (office or {}).get('name'),
        'now': now_dt.isoformat(timespec='seconds'),
        'decided': True,
        'in_quiet': active is not None,
        'current_window': active,
        'today': {
            'date': today_entry.get('date'),
            'type': today_entry.get('type'),
            'badge': today_entry.get('badge'),
            'label': today_entry.get('label'),
            'text': today_entry.get('text'),
        },
        'coverage_until': coverage_until,
        'quiet_windows': windows,
        'summary_3days': summary,
        'policy': {
            'exempt_keywords': list(URGENT_KEYWORDS),
            'note': '무음 창에서도 긴급 키워드와 --unit 시스템 장애 알림은 통과. SHIFT_RHYTHM_GUARD_V1=0 이면 전체 해제.',
        },
    }
    _atomic_write(sp, out)
    return out


def _atomic_write(path, obj):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + '.tmp')
        tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2), encoding='utf-8')
        os.replace(tmp, path)
    except Exception:
        pass


def load_state(auto_refresh=True):
    """state JSON 을 읽고, 없거나 교번 원본이 바뀌었으면 자동 갱신한다."""
    sp = STATE_PATH
    st = None
    try:
        st = json.loads(sp.read_text(encoding='utf-8'))
    except Exception:
        st = None
    if auto_refresh:
        try:
            src_mtime = SHIFT_JSON.stat().st_mtime
        except Exception:
            src_mtime = None
        stale = (
            not isinstance(st, dict)
            or st.get('schema') != 'shift_rhythm_guard.v1'
            or (src_mtime is not None and abs(float(st.get('source_mtime') or 0) - src_mtime) > 0.5)
            or not st.get('decided')
        )
        if stale:
            try:
                return refresh()
            except Exception:
                return st if isinstance(st, dict) else {}
    return st if isinstance(st, dict) else {}


def is_quiet_now(now_dt=None):
    """지금이 교번 리듬 무음 창인지 반환한다.

    반환: {'enabled','decided','in_quiet','reason','today'}
    decided=False 이면 이 가드가 판단하지 않는다는 뜻(호출자는 기존 규칙 사용).
    """
    if os.getenv(FLAG_ENV, '1') == '0':
        return {'enabled': False, 'decided': False, 'in_quiet': False, 'reason': 'flag_off'}
    now_dt = (now_dt or datetime.now(KST))
    if now_dt.tzinfo is None:
        now_dt = now_dt.replace(tzinfo=KST)
    now_dt = now_dt.astimezone(KST)
    st = load_state()
    if not st or not st.get('decided'):
        return {'enabled': True, 'decided': False, 'in_quiet': False,
                'reason': 'no_shift_data', 'today': st.get('today') if st else None}
    try:
        cov = datetime.fromisoformat(str(st.get('coverage_until')) + 'T23:59:59+09:00')
    except Exception:
        cov = None
    if cov is not None and now_dt > cov:
        try:
            st = refresh(now_dt=now_dt)
        except Exception:
            pass
        try:
            cov2 = datetime.fromisoformat(str(st.get('coverage_until')) + 'T23:59:59+09:00')
        except Exception:
            cov2 = None
        if cov2 is not None and now_dt > cov2:
            return {'enabled': True, 'decided': False, 'in_quiet': False,
                    'reason': 'coverage_expired', 'today': st.get('today')}
    active = _active_window(st.get('quiet_windows') or [], now_dt)
    return {
        'enabled': True,
        'decided': True,
        'in_quiet': active is not None,
        'reason': (active or {}).get('reason') or 'awake',
        'window': active,
        'today': st.get('today'),
    }


def is_urgent_text(text):
    """긴급·장애 키워드가 있으면 True (무음 예외)."""
    if not text:
        return False
    low = str(text).lower()
    return any(k in low for k in URGENT_KEYWORDS)


def should_suppress(text=None, urgent=False, now_dt=None):
    """일반 알림을 지금 건너뛰어야 하면 True."""
    if urgent:
        return False
    if text and is_urgent_text(text):
        return False
    res = is_quiet_now(now_dt)
    return bool(res.get('decided') and res.get('in_quiet'))


def record_suppressed(channel, detail=''):
    try:
        LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
        with LOG_PATH.open('a', encoding='utf-8') as f:
            f.write(json.dumps({
                'at': datetime.now(KST).isoformat(timespec='seconds'),
                'event': 'suppressed', 'channel': channel, 'detail': str(detail)[:120],
            }, ensure_ascii=False) + '\n')
    except Exception:
        pass


def _selftest():
    # 주간(day) 12:11 출근, 야간(night) 20:35 출근, 비번(rest) 09:31 종료·10:16 귀가, 휴(off)
    days = {
        '2026-12-27': {'type': 'day', 'leave_home': '11:25'},
        '2026-12-28': {'type': 'night', 'leave_home': '19:48'},
        '2026-12-29': {'type': 'rest', 'end': '09:31', 'home': '10:16'},
        '2026-12-30': {'type': 'off'},
    }
    w = compute_windows(days, datetime(2026, 12, 27).date(), 3)
    assert any(x['kind'] == 'pre_shift_sleep' for x in w), w
    assert any(x['kind'] == 'night_presleep' for x in w), w
    assert any(x['kind'] == 'recovery_sleep' for x in w), w
    assert any(x['kind'] == 'sleep' for x in w), w
    # 2026-12-29 10:30 (야간 후 회복 수면 중) → quiet
    r1 = _active_window(w, datetime(2026, 12, 29, 10, 30, tzinfo=KST))
    assert r1 and r1['kind'] == 'recovery_sleep', r1
    # 2026-12-28 21:00 (야간 근무 중) → not quiet
    r2 = _active_window(w, datetime(2026, 12, 28, 21, 0, tzinfo=KST))
    assert r2 is None, r2
    # 2026-12-27 08:00 (주간 전 밤잠: 26일 22:30~10:40) → quiet
    r3 = _active_window(w, datetime(2026, 12, 27, 8, 0, tzinfo=KST))
    assert r3 and r3['kind'] == 'pre_shift_sleep', r3
    assert is_urgent_text('긴급 장애 알림') and not is_urgent_text('일반 브리핑')
    print(json.dumps({'selftest': 'ok', 'windows': len(w)}, ensure_ascii=False))


def main(argv=None):
    ap = argparse.ArgumentParser(description='교번 리듬 무음 가드')
    ap.add_argument('--refresh', action='store_true')
    ap.add_argument('--check', action='store_true')
    ap.add_argument('--selftest', action='store_true')
    ap.add_argument('--now', default=None, help='ISO 시각(시험용)')
    a = ap.parse_args(argv)
    now_dt = datetime.fromisoformat(a.now) if a.now else None
    if a.selftest:
        _selftest()
        return 0
    if a.refresh:
        st = refresh(now_dt=now_dt)
        print(json.dumps({
            'ok': st.get('source_ok'), 'in_quiet': st.get('in_quiet'),
            'today': st.get('today'), 'window': st.get('current_window'),
            'windows': len(st.get('quiet_windows') or []),
        }, ensure_ascii=False))
        return 0
    if a.check:
        print(json.dumps(is_quiet_now(now_dt), ensure_ascii=False))
        return 0
    ap.print_help()
    return 0


if __name__ == '__main__':
    sys.exit(main())
