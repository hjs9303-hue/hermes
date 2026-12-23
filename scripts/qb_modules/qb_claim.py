"""Extracted from queue_board.py: _cmd_claim_locked (explicit _qb namespace, QB_STRANGLER_V1)."""
from __future__ import annotations
import os


def _wp40_on(_qb):
    f = getattr(_qb, '_worker_pool_40_enabled', None)
    if f is not None:
        return f()
    try:
        from qb_modules.qb_core import _worker_pool_40_enabled as _g
        return _g()
    except Exception:
        return True


def _holder_of(_qb, meta, path=None):
    f = getattr(_qb, '_ticket_holder', None)
    if f is not None:
        return f(meta, path)
    try:
        from qb_modules.qb_core import _ticket_holder as _g
        return _g(meta, path)
    except Exception:
        return ''


def _cmd_claim_locked_impl(_qb, a):
    if getattr(a, 'id', None):
        _cp636, _cm636 = _qb.find_ticket(a.root, a.id)
        if _cp636 and _qb._is_done_protected(_cm636):
            _qb.say(f'[선점 보류 · PROP-636] {a.id}은(는) 완료 처리 진행 중(done_started_at 10분 보호)입니다.')
            return 2
        if _cp636 and os.getenv("ENTRY4_FINALIZE_V1", "1") != "0":
            try:
                from zr_modules import zr_queue as _zrq46
                _txt46 = _cp636.read_text(encoding="utf-8", errors="replace")
                _tid46 = str((_cm636 or {}).get("id") or a.id or "").strip()
                _own46 = str(getattr(a, "who", "") or "").strip().lower()
                _ok46, _rsn46 = _zrq46.entry4_guard(_txt46, tid=_tid46, lease_p=_zrq46.FINALIZING_LEASE_PATH, owner=_own46)
                if not _ok46:
                    if _rsn46.startswith("hold_finalizing_until:"):
                        _qb.say(f'[선점 보류 · ENTRY4_FINALIZE_V1] {a.id}은(는) 마감 보호락 구간입니다 ({_rsn46}).')
                        return 2
                    if os.getenv("ENTRY4_STRICT_MISSING4", "0") == "1" and _rsn46.startswith("hold_missing_4:"):
                        _qb.say(f'[선점 보류 · ENTRY4_FINALIZE_V1] {a.id} 입구 4칸 누락 ({_rsn46}).')
                        return 2
            except Exception:
                pass
    _raw_who = str(getattr(a, 'who', '') or '').strip().lower()
    _rb = _qb.retired_who_block(_raw_who)
    if _rb:
        _qb.say(_rb)
        return
    root = _qb.Path(a.root)
    _qb.reap_stale(root)
    try:
        _qb._prune_stale_reservations()
    except Exception:
        pass
    p, meta = _qb.find_ticket(root, a.id)
    _, body = _qb.parse(p) if p else (None, '')
    if not p:
        _found_loc = ''
        for _sub in ('보류', '제안함', '취소', '완료'):
            _d = root / _sub
            if not _d.exists():
                continue
            for _f in _d.rglob('*.md'):
                if str(a.id).upper() not in _f.name.upper():
                    continue
                try:
                    _m, _ = _qb.parse(_f)
                except Exception:
                    continue
                if str((_m or {}).get('id') or '').upper() == str(a.id).upper() or _f.name.upper().startswith(str(a.id).upper() + '_'):
                    _found_loc = _sub
                    break
            if _found_loc:
                break
        if _found_loc:
            _qb.say(f"ALREADY_CLAIMED:{a.id}: 현재 '{_found_loc}' 폴더에 있음 — 대기/보조 폴더 티켓만 선점 가능합니다.")
        else:
            _qb.say(f'ALREADY_CLAIMED:{a.id}: 티켓을 찾을 수 없습니다(대기/진행중/보류/완료 어디에도 없음).')
        return
    if p.parent.name not in ('대기', _qb.PREWORK_LANE):
        _loc = f'{p.parent.parent.name}/{p.parent.name}' if p.parent.parent.name == '진행중' else p.parent.name
        _st = (meta or {}).get('status') or '?'
        _cb = (meta or {}).get('claimed_by') or ''
        _qb.say(f"ALREADY_CLAIMED:{a.id}: 현재 '{_loc}' 폴더에 있음(status={_st}, claimed_by={_cb or '없음'}) — 대기/보조 폴더 티켓만 선점 가능합니다.")
        return
    if not str((meta or {}).get('id') or '').strip():
        _qb.say(f'CORRUPT_NO_ID:{a.id}: 티켓 머리말에 id 가 없습니다 — 복구 전에는 선점할 수 없습니다.')
        return
    _prev_cb = str((meta or {}).get('claimed_by') or '').strip()
    if _prev_cb and _prev_cb.lower() != _qb._norm_who(getattr(a, 'who', '') or ''):
        try:
            _tid_dup = str((meta or {}).get('id') or a.id or '').strip()
            _act = _qb._active_copy_of(root, _tid_dup)
            if _act is not None and _qb.Path(p).parent.name == '대기':
                _qd = _qb._quarantine_dup_copy(root, _qb.Path(p), _tid_dup, f'진행중/{_act.parent.name}/ 에 같은 번호가 있음')
                if _qd is not None:
                    _qb.say(f'DUP_COPY_MOVED:{a.id}: 대기 사본을 보류_중복정리 로 옮겼습니다(진행중/{_act.parent.name}/ 에 이미 있음).')
                    return
        except Exception:
            pass
        _qb.say(f'ALREADY_CLAIMED:{a.id}: 이미 {_prev_cb} 이(가) 쥔 티켓입니다(claimed_by) — 대기 사본이어도 다시 선점하지 않습니다.')
        return
    _dup = _qb._closed_dup_reason(root, p, meta)
    if _dup:
        if _dup.startswith('DUP_ID:') and _qb.Path(p).parent.name == '대기':
            try:
                _act_d = _qb._active_copy_of(root, str((meta or {}).get('id') or a.id or '').strip())
                if _act_d is not None:
                    _qd_d = _qb._quarantine_dup_copy(root, _qb.Path(p), str((meta or {}).get('id') or a.id or ''), f'진행중/{_act_d.parent.name}/ 에 같은 번호가 있음')
                    if _qd_d is not None:
                        _qb.say(f'DUP_COPY_MOVED:{a.id}: 대기 사본을 보류_중복정리 로 옮겼습니다(진행중/{_act_d.parent.name}/ 에 이미 있음).')
                        return
            except Exception:
                pass
        _qb.say(_dup)
        if not str(meta.get('closed_dup_alerted') or '').strip():
            try:
                _qb.append_log(p, f"{getattr(a, 'who', '?')}: 선점 거부({_dup.split(':')[0]}) — {_dup[:200]}")
                _m2, _b2 = _qb.parse(p)
                _qb.write_fm(p, _m2, _b2, {'closed_dup_alerted': _qb.now_iso()})
            except Exception:
                pass
            if not getattr(a, 'no_event', False):
                try:
                    _qb.post_event({'source': _qb._norm_who(getattr(a, 'who', '')) or 'queue_board', 'to': 'pickle', 'task': f"[{meta.get('id') or a.id}] 닫힌·중복 번호라 선점 차단: {p.stem}", 'status': 'notice', 'summary': _dup[:500]})
                except Exception:
                    pass
        return
    try:
        _my_tk = _qb.re.sub('[^0-9a-z가-힣]+', '', str((meta or {}).get('title') or '').lower())
        _my_id = str((meta or {}).get('id') or a.id or '').strip().upper()
        if _my_tk:
            for _tid2, _tk2 in _qb._active_title_keys(root):
                if _tk2 == _my_tk and _tid2 != _my_id:
                    _qb.say(f'DUP_TITLE_ACTIVE:{a.id}: 같은 제목 티켓 {_tid2} 가 이미 진행중입니다 — 중복 시작을 막습니다. 그 티켓이 끝난 뒤에 가져가세요.')
                    return
    except Exception:
        pass
    try:
        import load_thresholds as _lt
        _load1, _lerr = _lt.load1()
        if _load1 is None:
            if _qb.meta_prio(meta) > 1:
                _lt.log_event('claim', 'load_read_fail_block', None, _lerr)
                _qb.say(f'LOAD_GATE:{a.id}: 부하를 읽지 못해 일반 선점을 막습니다(fail-open 금지). (prio 0/1 긴급은 통과)')
                return
        elif _load1 > _lt.CLAIM_MAX and _qb.meta_prio(meta) > 1:
            _lt.log_event('claim', 'block', round(_load1, 2), f'id={a.id}')
            _qb.say(f'LOAD_GATE:{a.id}: 부하 {_load1:.1f} 로 높아 일반 선점을 막습니다 — 진행 중 작업이 끝나 부하가 내려간 뒤 가져가세요. (prio 0/1 긴급은 통과)')
            return
    except ImportError:
        pass
    try:
        import lane_cap as _lc49
        _l49 = float(open('/proc/loadavg').read().split()[0])
        if not _lc49.allows(_qb.meta_prio(meta), load1=_l49):
            _qb.say(f'LANE_CAP:{a.id}: 부하 {_l49:.1f} (레인 상한 0개 구간) — 일반 티켓 선점을 막습니다. 부하가 10 아래로 내려가면 다시 열립니다. (prio 0/1 긴급은 통과)')
            return
    except Exception:
        pass
    try:
        _rc_cnt = int((meta or {}).get('return_count') or 0)
    except Exception:
        _rc_cnt = 0
    _own_val = str((meta or {}).get('owner') or 'any').strip().lower()
    if _rc_cnt >= 2 and _own_val in ('', 'any'):
        _qb.say(f"RETURN_LOOP_LOCK:{a.id}: 반납 {_rc_cnt}회 티켓은 담당자 지정(owner) 전에는 선점할 수 없습니다. 총괄팀이 담당을 정해 주세요.")
        return
    _rl_aa025 = _qb._return_lock_reason(meta, getattr(a, 'who', '') or '')
    if _rl_aa025:
        if _rl_aa025.startswith('RETURN_LOOP_LOCK'):
            _qb.say(f"RETURN_LOOP_LOCK:{a.id}: 반납 {meta.get('return_count')}회 티켓은 담당자 지정(owner) 전에는 선점할 수 없습니다. 총괄팀이 담당을 정해 주세요.")
        else:
            _qb.say(f"{_rl_aa025.replace('AUTO_RETURN_BLOCK:', 'AUTO_RETURN_BLOCK:' + str(a.id) + ':', 1)}. 상위 담당자가 맡아 주세요.")
        return
    _gb = _qb._claim_gate_block(meta, root, body, who=_qb._norm_who(getattr(a, 'who', '')) or _raw_who)
    if _gb:
        if _gb.startswith('OWNER_MISMATCH:'):
            _qb.say(_gb)
        else:
            _qb.say(f'[대기] {a.id} 선점 차단 — {_gb}')
        return
    _claim_who = _qb._norm_who(getattr(a, 'who', ''))
    # 261223-CORE-024 Pre-flight Gate: limit_locks.json 확인 및 만료된 유령 락 자동 해제
    _ll_who = _claim_who or _raw_who
    if _ll_who:
        try:
            _hh = _qb.Path(_qb.os.environ.get('HERMES_HOME') or '/home/fred9303/.hermes')
            _ll_p = _hh / 'state' / 'limit_locks.json'
            if _ll_p.exists():
                _ll = _qb.json.loads(_ll_p.read_text(encoding='utf-8'))
                if isinstance(_ll, dict) and _ll_who in _ll and isinstance(_ll[_ll_who], dict):
                    _until = float(_ll[_ll_who].get('until_ts') or 0)
                    if _until > _qb.time.time():
                        _why = str(_ll[_ll_who].get('why') or '한도초과 잠금 중')
                        _qb.say(f'LIMIT_LOCKED:{_ll_who}: {_why}')
                        return
                    del _ll[_ll_who]
                    _ll_tmp = _ll_p.with_suffix('.json.tmp')
                    _ll_tmp.write_text(_qb.json.dumps(_ll, ensure_ascii=False, indent=1), encoding='utf-8')
                    _qb.os.replace(_ll_tmp, _ll_p)
        except Exception:
            pass
    _wb = _qb._worker_claim_block(_claim_who or _raw_who)
    if _wb:
        _qb.say(f'{_wb}: 휴먼·쿼터 소진 상태라 티켓을 가져갈 수 없습니다.')
        return
    _bsb = _qb._booster_slot_block(_claim_who or _raw_who, _qb.Path(a.root))
    if _bsb:
        _qb.say(_bsb)
        return
    if not _qb._owner_allowed(meta, _claim_who or _raw_who, path=p):
        _own_req = str(meta.get('owner') or '').strip()
        _qb.say(f'OWNER_MISMATCH:{a.id}:{_own_req}:{_claim_who or _raw_who}: 지정된 담당자({_own_req})만 선점할 수 있습니다(owner=any만 누구나 가능).')
        return
    if _qb._is_hermes_lane(_claim_who) and (not _qb._hermes_allowed_ticket(meta, body)):
        _qb.say(f'HERMES_PREWORK_ONLY:{a.id}: 헤르메스는 명시된 선작업만 맡습니다. 코드·화면·검수·완료 판단은 맡기지 않습니다.')
        return
    if _qb._quick_reject_banned(meta, _claim_who):
        _qb.say(f'QUICK_REJECT_COOLDOWN:{a.id}:{_claim_who}: 1분 안 완료가 거절된 티켓은 거절된 사람이 60분 동안 다시 가져갈 수 없습니다. 다른 사람이 가져가거나 60분 뒤에 다시 시도하세요. 검사 실패로 되돌아온 재시도는 이 제한에 걸리지 않습니다.')
        return
    if _qb._needs_strong_blocked(meta, _claim_who):
        _qb.say(f'NEEDS_STRONG:{a.id}:{_claim_who}: 두 번 이상 빨리 끝내려다 거절된 티켓은 강한 담당자가 맡아야 합니다.')
        return
    if _claim_who and _claim_who != 'pickle':
        _mine = list((root / '진행중' / _claim_who).glob('*.md'))
        if (root / '진행중').is_dir():
            for _fp in (root / '진행중').glob('*.md'):
                if not _fp.is_file() or '.bak' in _fp.name or _fp.name.startswith('.'):
                    continue
                try:
                    _fm_f, _ = _qb.parse(_fp)
                    if _qb._norm_who(_holder_of(_qb, _fm_f, _fp)) == _claim_who:
                        _mine.append(_fp)
                except Exception:
                    pass
        _live = []
        for _t in _mine:
            try:
                _tm, _ = _qb.parse(_t)
                if str(_tm.get('blocked_reason') or '').strip():
                    continue
                if str(_tm.get('wait_human') or '').strip() in ('1', 'true', 'yes'):
                    continue
                if _qb.time.time() - _t.stat().st_mtime > 3 * 3600:
                    continue
                _live.append(_t)
            except Exception:
                _live.append(_t)
        if _live:

            def _claim_probe(_t):
                try:
                    _tm, _ = _qb.parse(_t)
                    _cb = str(_tm.get('claimed_by') or _tm.get('owner') or '').strip() or '?'
                    _ca = str(_tm.get('claimed_at') or _tm.get('assigned_at') or '').strip()
                    _age = int((_qb.time.time() - _t.stat().st_mtime) / 60)
                    return '%s[%s%s·%d분 전 손댐]' % (_t.name[:30], _cb, '·' + _ca[:16] if _ca else '·시각없음', _age)
                except Exception:
                    return _t.name[:30]
            _qb.say(f'ONE_TICKET_LIMIT:{a.who}: 이미 진행 중인 티켓이 있어 새 티켓을 잡을 수 없습니다.')
            _qb.say('  (막힌 티켓은 세지 않습니다. 지금 쥔 것: %s)' % ', '.join((_claim_probe(t) for t in _live[:3])))
            _qb.say(f'  같은 이름 워커가 둘 이상이면 남이 잡은 티켓이 내 한도로 세어질 수 있습니다. 위 목록의 잡은 사람·시각을 보고 내가 잡은 것인지 확인한 뒤, 아니면 `--who {a.who}_2` 처럼 이름을 달리 쓰세요.')
            return
        if _mine:
            _qb.say(f'  · 쥐고 있던 티켓 {len(_mine)}건이 막혀 있어 새 일을 받습니다(막지 않음)')
    _qb._print_relevant_lessons(p.name, body)
    _qb._print_claim_context(body, p)
    print('[필수 0토큰 도구] locate_code.py -> safe_edit.py -> quick_test.py -> verify_check.py (skills/zero-token-toolbox)')
    if _qb._is_hermes_lane(meta.get('owner')) and _qb.is_fake_banned(_qb._norm_who(getattr(a, 'who', ''))):
        _qb.say(f'FAKE_BANNED 경고:{a.who}: 가짜 완료 {_qb.fake_strikes(a.who)}회 — 경고 후 진행(막지 않음)')
    if _qb.is_fake_banned(_qb._norm_who(getattr(a, 'who', ''))) and _qb._gate_is_code_ticket(meta, body, meta.get('lane') or ''):
        _qb.say(f'FAKE_BANNED 경고:{a.who}: 가짜 완료 {_qb.fake_strikes(a.who)}회 — 경고 후 진행(막지 않음)')
    if _qb._norm_who(getattr(a, 'who', '')) and (meta.get('fake_handover_from') or '').strip().lower() == _qb._norm_who(a.who):
        _qb.say(f'FAKE_BANNED 경고:{a.who}: 자기 가짜 완료로 넘긴 티켓 — 경고 후 진행(막지 않음)')
    if _qb._norm_who(getattr(a, 'who', '')) and _qb._norm_who(meta.get('rework_from')) == _qb._norm_who(a.who):
        _qb.say(f'REWORK_FROM_SELF 경고:{a.who}: 가짜로 끝낸 티켓 — 경고 후 진행(막지 않음)')
    _sim = _qb.similar_fake_reason(getattr(a, 'who', ''), meta, p)
    if _sim:
        _qb.say(f'FAKE_SIMILAR 경고:{a.who}: {_sim} — 경고 후 진행(막지 않음)')
    if _qb.waiting_unmet(meta, root):
        _wf = str(meta.get('waiting_for') or '').strip().strip('"')
        _wf_done = False
        try:
            if _wf:
                _wf_done = any((root / '완료').rglob('*%s*' % _wf)) or any((root / '취소').rglob('*%s*' % _wf))
        except Exception:
            pass
        if _wf_done:
            _qb.say(f"WAITING_FOR 자동 해제:{meta.get('id') or a.id} (선행 {_wf} 완료) — 진행합니다")
        else:
            _qb.say(f"WAITING_FOR:{meta.get('id') or a.id}:{meta.get('waiting_for')}")
            _qb.say(f"[대기] {meta.get('id') or a.id} 는 {meta.get('waiting_for')} 결정을 기다리는 티켓입니다. 그 티켓이 완료되면 자동으로 풀립니다.")
            return
    until = _qb.resume_blocked_until(meta)
    if until is not None:
        _past = until.timestamp() < _qb.time.time()
        _dep_done = False
        try:
            _dep = str(meta.get('depends_on') or '').strip().strip('"')
            if _dep:
                _dep_done = any((root / '완료').rglob('*%s*' % _dep))
        except Exception:
            pass
        if _past or _dep_done:
            _qb.say(f"RESUME_AFTER 자동 해제:{meta.get('id') or a.id} ({('날짜 지남' if _past else '선행 티켓 완료')}) — 진행합니다")
        else:
            _qb.say(f"RESUME_AFTER:{meta.get('id') or a.id}:{until.strftime(_qb.RESUME_FMT)}")
            _qb.say(f"[대기] {meta.get('id') or a.id} 티켓은 {until.strftime(_qb.RESUME_FMT)} 뒤에 다시 시작하는 티켓입니다. 그때까지 가져갈 수 없습니다.")
            return
    my_files = _qb._ticket_files(meta, body)
    if my_files:
        for active in (root / '진행중').rglob('*.md'):
            am, abody = _qb.parse(active)
            if _qb._active_lock_exempt(am, active, active.parent.name):
                continue
            busy = set(_qb._ticket_files(am, abody))
            if not busy:
                continue
            overlap = _qb._clash_files(my_files, busy)
            if overlap:
                who_has = am.get('claimed_by') or active.parent.name
                _qb.say(f'FILE_LOCKED:{overlap[0]}:by:{who_has}')
                _qb.say(f"[대기] {', '.join(overlap)} 파일을 {who_has} 님이 이미 고치고 있어요. 겹치면 서로 덮어써서 사고가 나니, 그 파일이 끝난 뒤에 잡으세요.")
                return
        _cl_overlap = _qb._clash_files(my_files, _qb._core_lock_open_files())
        if _cl_overlap:
            _qb.say(f'FILE_LOCKED:{_cl_overlap[0]}:by:core_lock')
            _qb.say(f"[대기] {', '.join(_cl_overlap)} 파일이 지금 잠금 해제되어 편집 중입니다(core_lock). 다시 잠긴 뒤에 잡으세요.")
            return
    try:
        import state_reservation as _sr
        _sr_files = [x.strip() for x in str(meta.get('files') or '').split(',') if x.strip()]
        _sr_app = _sr.check_approval(ready=True, file_unlocked=True, assignable=True, not_waiting_decision=not bool(str(meta.get('waiting_for') or '').strip()), load_normal=True)
        if _sr_app.get('approved'):
            for _sf in _sr_files:
                _sr.reserve_file(_sf, _claim_who or a.who, str(meta.get('id') or a.id))
    except Exception:
        pass
    if _wp40_on(_qb):
        try:
            from zr_modules import zr_queue as _zq
            _ok_slot, _act_n, _lim_n = _zq.can_acquire_pool_slot(qroot=str(root))
            if not _ok_slot:
                _qb.say(f'POOL_FULL:{_act_n}/{_lim_n}: 단일 워커 풀 동시성 상한({_lim_n})에 도달했습니다.')
                return
        except Exception:
            pass
    if _wp40_on(_qb):
        dst = root / '진행중' / p.name
    else:
        dst = root / '진행중' / a.who / p.name
    dst.parent.mkdir(parents=True, exist_ok=True)
    meta = {k: v for k, v in meta.items() if k not in ('resume_after', 'quick_reject_by', 'quick_reject_at')}
    _tid_key = _qb.re.sub('[^A-Za-z0-9_.-]+', '_', str(meta.get('id') or a.id))
    _lock_dir = root / '.claim_locks'
    _marker = _lock_dir / (_tid_key + '.lock')
    _token = '%s:%s:%s' % (a.who, _qb.os.getpid(), _qb.time.time_ns())
    _redis_claim_locked = False
    try:
        import redis_lock_cache as _rlc
        if _rlc.ping():
            if not _rlc.acquire_lock(f'claim:{_tid_key}', _token, ttl=60):
                _qb.say(f'ALREADY_CLAIMED:{a.id}')
                return
            _redis_claim_locked = True
    except Exception:
        pass
    _got_marker = False
    for _attempt in range(2):
        try:
            _lock_dir.mkdir(parents=True, exist_ok=True)
            _fd = _qb.os.open(_marker, _qb.os.O_CREAT | _qb.os.O_EXCL | _qb.os.O_WRONLY)
            with _qb.os.fdopen(_fd, 'w', encoding='utf-8') as _mf:
                _mf.write(_token + '\n')
            _got_marker = True
            break
        except FileExistsError:
            try:
                _age = _qb.time.time() - _marker.stat().st_mtime
            except OSError:
                _age = 0
            if _age > 120:
                try:
                    _marker.unlink()
                except OSError:
                    pass
                continue
            break
        except OSError:
            break
    if not _got_marker and _marker.exists():
        if _redis_claim_locked:
            try:
                import redis_lock_cache as _rlc
                _rlc.release_lock(f'claim:{_tid_key}', _token)
            except Exception:
                pass
        _qb.say(f'ALREADY_CLAIMED:{a.id}')
        return
    try:
        if dst.exists():
            _qb.say(f'ALREADY_CLAIMED:{a.id}')
            return
        _qb.os.rename(p, dst)
    except FileNotFoundError:
        _qb.say(f'ALREADY_CLAIMED:{a.id}')
        return
    finally:
        if _got_marker:
            try:
                if _marker.read_text(encoding='utf-8').strip() == _token:
                    _marker.unlink()
            except OSError:
                pass
        if _redis_claim_locked:
            try:
                import redis_lock_cache as _rlc
                _rlc.release_lock(f'claim:{_tid_key}', _token)
            except Exception:
                pass
    _lease_tok = ''
    if _qb.os.getenv('ARCH_5Y_34_V1', '1') != '0':
        import secrets as _sec
        _lease_tok = f'{a.who}:{_qb.os.getpid()}:{_sec.token_hex(6)}'
    try:
        _fm_upd = {'status': '진행중', 'leased_by': a.who, 'claimed_by': a.who, 'claimed_at': _qb.now_iso(), 'lease_until': _qb._lease_until_iso(meta, body), 'reclaim_asked_at': '', 'ready': 'true'}
        if _lease_tok:
            _fm_upd['lease_token'] = _lease_tok
        _qb.write_fm(dst, meta, body, _fm_upd)
    except Exception:
        try:
            if not p.exists():
                _qb.os.rename(dst, p)
                _qb._mirror_after_move(p)
        except OSError:
            pass
        raise
    try:
        _qb._fix_target_files(dst, meta, body)
    except Exception:
        pass
    _qb.say(f"CLAIMED:{meta.get('id') or a.id}:{a.who}")
    if _lease_tok:
        _qb.say(f'LEASE_TOKEN:{_lease_tok}')
    _hn = str(meta.get('handoff_note') or '').strip()
    if _hn and _qb.os.getenv('ARCH_5Y_34_V1', '1') != '0':
        _qb.say('[이어달리기 체크포인트 3줄]')
        for _hln in _hn.replace(' | ', '\n').splitlines()[:3]:
            _qb.say(f'  {_hln}')
    _qb._record_skill_routing(body, meta.get('id') or a.id, a.who)
    _qb._agent_state_set(a.who, 'working', ticket=str(meta.get('id') or a.id), note='선점 ' + str(meta.get('title') or p.stem)[:120], pid=_qb.os.getpid())
    try:
        _who_ack = str(getattr(a, 'who', '') or '').strip().lower()
        if _who_ack and _who_ack not in ('any', 'unknown', 'none'):
            _ack_p = _qb.Path.home() / '.hermes/state/boot_ack.json'
            _ack_raw = _qb.json.loads(_ack_p.read_text(encoding='utf-8')) if _ack_p.exists() else {}
            _acks = dict(_ack_raw.get('acks', {})) if isinstance(_ack_raw, dict) else {str(x): None for x in _ack_raw}
            if _who_ack not in _acks or not _acks[_who_ack]:
                _acks[_who_ack] = _qb.now_iso()
                _ack_p.parent.mkdir(parents=True, exist_ok=True)
                _ack_p.write_text(_qb.json.dumps({'schema_version': 2, 'acks': _acks}, ensure_ascii=False, indent=1), encoding='utf-8')
    except Exception:
        pass
    _qb.append_log(dst, f'{a.who}: 대기 → 진행중 가져감')
    # 261220-924 (4): 착수 1초 전 파일 점유 info 방송 — 같은 파일 동시수정을 막는다
    try:
        _tf = str(meta.get('target_file') or '').strip()
        if _tf and os.getenv('QB_OCCUPY_BROADCAST_V1', '1') != '0':
            import team_bus as _tb924
            _tb924.send('#실행', '[점유] %s → %s (%s)' % (a.who, _tf, meta.get('id') or a.id),
                        source=a.who or 'queue_board', kind='info', ticket=str(meta.get('id') or a.id))
    except Exception:
        pass
    _qb._claim_start_record(dst, a.who, meta.get('id') or a.id, how='claim')
    _qb._status_event('가져감', 'running', a.who, meta, p.stem, body=body, next_steps=getattr(a, 'next', ''), no_event=a.no_event)
    _qb._store_sync(meta.get('id') or a.id, '진행중', a.who, 'claim', meta.get('title') or p.stem)
    _qb.suggest_similar_lessons(meta.get('title') or p.stem, body)
