#!/usr/bin/env python3
"""스킬 사용 기록을 세션 로그에서 읽어 skill_usage.json 에 반영한다.

261227-125 감리 REVISE (원장 무결성):
- SESSION_LOG(skill_usage_session.jsonl) 는 순수 append-only. processed 표시를 위한
  덮어쓰기(rewrite)를 하지 않는다 — 동시 append·malformed 행이 그대로 보존된다.
- 집계 커서 last_committed_offset 과 seen_event_ids 는 새 상태 파일 없이 기존
  usage JSON(skill_usage.json) 안에 저장하고, 집계가 100% 성공한 뒤에만
  fcntl.flock 배타 락 아래 tmp -> flush -> fsync -> os.replace 로
  usage 데이터와 커서를 한 번에 원자적으로 커밋한다.
- event_id 는 공식 (actor, attempt_id, generation, part_rev, scope) 5필드에서만
  결정적으로 파생한다(timestamp·이름 추측 금지). 없는 레거시 행은
  legacy_event_id_status="UNKNOWN" 으로 보존한다. offset reset/replay/archive 금지.
- SKILL_USAGE_STRICT_V1=0 이면 옛 동작(rewrite)으로 되돌린다(롤백 스위치).
"""

import fcntl
import hashlib
import json
import os
from datetime import datetime, timezone
from pathlib import Path

SESSION_LOG = Path.home() / '.hermes/runtime/state/skill_usage_session.jsonl'
HOOK_LOG = Path.home() / '.hermes/runtime/state/skill_usage_hook.jsonl'
HOOK_OFFSET = Path.home() / '.hermes/runtime/state/skill_usage_hook.offset'
USAGE_JSON = Path.home() / '.hermes/runtime/state/skill_usage.json'
SEEN_MAX = 2000
EVENT_ID_FIELDS = ('actor', 'attempt_id', 'generation', 'part_rev', 'scope')


def strict_enabled():
    return os.environ.get('SKILL_USAGE_STRICT_V1', '1') != '0'


def hook_enabled():
    return os.environ.get('SKILL_USAGE_HOOK_V1', '1') != '0'


def derive_event_id(entry):
    """공식 5필드에서만 결정적 event_id 를 파생한다. 없으면 None(레거시)."""
    if not isinstance(entry, dict):
        return None
    eid = entry.get('event_id')
    if isinstance(eid, str) and eid.strip():
        return eid.strip()
    vals = []
    for k in EVENT_ID_FIELDS:
        v = entry.get(k)
        if v is None or str(v).strip() == '':
            return None
        vals.append(str(v).strip())
    return 'evt:' + hashlib.sha256('\x1f'.join(vals).encode('utf-8')).hexdigest()[:32]


def _load_usage():
    try:
        d = json.loads(USAGE_JSON.read_text(encoding='utf-8'))
        if isinstance(d, dict):
            return d
    except Exception:
        pass
    return {'version': 1, 'last_updated': datetime.now(timezone.utc).isoformat(),
            'total_skills': 0, 'skills': {}}


def _read_from(path, offset):
    """offset 이후의 '완전한 줄'만 읽는다. 반환: (rows, new_offset, size, shrunk)."""
    if not path.exists():
        return [], offset, 0, False
    size = path.stat().st_size
    if size < offset:
        # 로그가 줄어든 경우: offset reset 금지 — 아무것도 읽지 않고 그대로 둔다.
        return [], offset, size, True
    with path.open('rb') as f:
        f.seek(offset)
        data = f.read()
    if not data:
        return [], offset, size, False
    cut = data.rfind(b'\n')
    if cut < 0:
        # 아직 쓰다 만 조각(개행 없음)은 다음 회차로 미룬다.
        return [], offset, size, False
    chunk = data[:cut + 1]
    rows = [ln for ln in chunk.splitlines() if ln.strip()]
    return rows, offset + len(chunk), size, False


def _aggregate(usage, entries):
    """usage(dict)에 entries 반영(순수 계산). 반환: 추가된 스킬 수."""
    now = datetime.now(timezone.utc).isoformat()
    skills = usage.setdefault('skills', {})
    added = 0
    for entry in entries:
        names = entry.get('skills') or []
        if isinstance(names, str):
            names = [names]
        names = [n for n in names if not str(n).startswith('test_')]
        for nm in names:
            e = skills.setdefault(nm, {'view_count': 0, 'last_viewed_at': None,
                                       'last_used_at': None, 'first_seen_at': now,
                                       'source': 'auto'})
            e['view_count'] = int(e.get('view_count', 0)) + 1
            e['last_viewed_at'] = now
            e['last_used_at'] = now
            added += 1
    if added:
        usage['last_updated'] = now
        usage['version'] = 2
        usage['total_skills'] = len(skills)
    return added


def _atomic_commit(usage):
    """usage JSON + cursor + seen_event_ids 원자적 동시 커밋(flock + tmp->fsync->replace)."""
    USAGE_JSON.parent.mkdir(parents=True, exist_ok=True)
    lock_path = USAGE_JSON.with_suffix(USAGE_JSON.suffix + '.lock')
    tmp_path = USAGE_JSON.with_name('.%s.%d.tmp' % (USAGE_JSON.name, os.getpid()))
    raw = (json.dumps(usage, ensure_ascii=False) + '\n').encode('utf-8')
    with open(lock_path, 'a+') as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        try:
            with open(tmp_path, 'wb') as tf:
                tf.write(raw)
                tf.flush()
                os.fsync(tf.fileno())
            os.replace(tmp_path, USAGE_JSON)
        except Exception:
            try:
                if tmp_path.exists():
                    tmp_path.unlink()
            except OSError:
                pass
            raise
        finally:
            fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def legacy_main():
    """SKILL_USAGE_STRICT_V1=0 롤백 스위치 — 옛 동작(rewrite) 그대로."""
    from skill_usage_recorder import record_skills
    hook_entries = []
    if hook_enabled() and HOOK_LOG.exists():
        try:
            offset = int(HOOK_OFFSET.read_text().strip() or 0)
        except Exception:
            offset = 0
        size = HOOK_LOG.stat().st_size
        if size < offset:
            offset = 0
        with HOOK_LOG.open('r', encoding='utf-8', errors='ignore') as f:
            f.seek(offset)
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    e = json.loads(line)
                except Exception:
                    continue
                skill = e.get('skill') or e.get('name')
                if not skill:
                    continue
                hook_entries.append({'ts': e.get('ts', ''), 'skills': [skill],
                                     'source': e.get('source', 'skill_hook')})
            new_offset = f.tell()
        HOOK_OFFSET.parent.mkdir(parents=True, exist_ok=True)
        HOOK_OFFSET.write_text(str(new_offset))
    if not SESSION_LOG.exists() and not hook_entries:
        print('no session log')
        return 0
    lines = SESSION_LOG.read_text(encoding='utf-8', errors='ignore').splitlines() if SESSION_LOG.exists() else []
    unprocessed, processed_entries = [], []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            entry = json.loads(line)
        except Exception:
            continue
        if entry.get('processed'):
            processed_entries.append(entry)
            continue
        unprocessed.append(entry)
    unprocessed.extend(hook_entries)
    if not unprocessed:
        print('no new skills to record')
        return 0
    for entry in unprocessed:
        skills = entry.get('skills', [])
        if skills:
            record_skills(skills)
            entry['processed'] = True
            processed_entries.append(entry)
    SESSION_LOG.write_text(''.join(
        json.dumps(e, ensure_ascii=False) + '\n' for e in processed_entries
    ), encoding='utf-8')
    total_recorded = sum(len(e.get('skills', [])) for e in processed_entries if e.get('processed'))
    print(f'recorded {total_recorded} skill(s) from {len(unprocessed)} new entries')
    return 0


def _main_view():
    if not strict_enabled():
        return legacy_main()
    usage = _load_usage()
    first_run = 'last_committed_offset' not in usage
    offset = int(usage.get('last_committed_offset', 0) or 0)
    hook_offset = usage.get('last_committed_hook_offset')
    if hook_offset is None:
        try:
            hook_offset = int(HOOK_OFFSET.read_text().strip() or 0)
        except Exception:
            hook_offset = 0
    hook_offset = int(hook_offset or 0)

    rows, new_offset, _size, shrunk = _read_from(SESSION_LOG, offset)
    hook_rows, new_hook_offset = [], hook_offset
    if hook_enabled():
        hook_rows, new_hook_offset, _hsize, _hshrunk = _read_from(HOOK_LOG, hook_offset)

    seen = list(usage.get('seen_event_ids') or [])
    seen_set = set(seen)
    pending = []
    malformed, legacy, skipped_dup = 0, 0, 0
    for raw in rows:
        try:
            e = json.loads(raw.decode('utf-8', 'replace'))
        except Exception:
            malformed += 1
            continue
        if not isinstance(e, dict):
            malformed += 1
            continue
        eid = derive_event_id(e)
        if first_run and e.get('processed'):
            # 마이그레이션: 기존 processed:true 행은 이미 반영된 것으로 본다(재집계 금지).
            if eid and eid not in seen_set:
                seen_set.add(eid)
                seen.append(eid)
            continue
        if eid is None:
            legacy += 1
        elif eid in seen_set:
            skipped_dup += 1
            continue
        else:
            seen_set.add(eid)
            seen.append(eid)
        pending.append((e, eid))

    for raw in hook_rows:
        try:
            h = json.loads(raw.decode('utf-8', 'replace'))
        except Exception:
            malformed += 1
            continue
        if not isinstance(h, dict):
            malformed += 1
            continue
        skill = h.get('skill') or h.get('name')
        if not skill:
            continue
        pending.append(({'ts': h.get('ts', ''), 'skills': [skill],
                         'source': h.get('source', 'skill_hook')}, None))

    if not pending and new_offset == offset and new_hook_offset == hook_offset and not malformed:
        print('no new skills to record')
        return 0

    # 커밋 직전까지 아무것도 쓰지 않는다: 집계 계산을 100% 끝낸 뒤 한 번에 커밋.
    cur = _load_usage()
    added = _aggregate(cur, [e for e, _ in pending])
    cur['last_committed_offset'] = int(new_offset)
    cur['last_committed_hook_offset'] = int(new_hook_offset)
    cur['seen_event_ids'] = seen[-SEEN_MAX:]
    if legacy or malformed or first_run:
        cur['legacy_event_id_status'] = 'UNKNOWN'
    if legacy or malformed:
        cur['legacy_events_preserved'] = int(cur.get('legacy_events_preserved', 0)) + legacy + malformed
    if shrunk:
        cur['last_offset_shrink_detected'] = True
    _atomic_commit(cur)
    try:
        HOOK_OFFSET.parent.mkdir(parents=True, exist_ok=True)
        HOOK_OFFSET.write_text(str(int(new_hook_offset)))
    except OSError:
        pass
    print('recorded %d skill(s) from %d new entries (offset %d->%d, dup_skipped %d)' % (
        added, len(pending), offset, new_offset, skipped_dup))
    return 0


def _router_3axis_exec_bridge():
    """261230 ROUTER_3AXIS_EXEC_V1: 추천 → 사용 영수증 자동 연결.
    work_core 완료 영수증(run_*.json)의 skill_real_use.counted → skill_usage.json used_success_count.
    롤백(1초): ROUTER_3AXIS_EXEC_V1=0 → 아무것도 하지 않음. 실패해도 기존 집계는 그대로."""
    try:
        if os.environ.get('ROUTER_3AXIS_EXEC_V1', '1').strip().lower() in ('0', 'false', 'off', 'no'):
            return
        from skill_usage_recorder import record_real_use_from_receipts
        r = record_real_use_from_receipts()
        if r.get('recorded'):
            print('router_3axis_exec: recorded %d used_success from %d receipts' % (
                int(r.get('recorded') or 0), int(r.get('scanned_receipts') or 0)))
    except Exception as exc:  # noqa: BLE001
        print('router_3axis_exec: skip (%s)' % type(exc).__name__)


def main():
    rc = _main_view()
    _router_3axis_exec_bridge()
    return rc


if __name__ == '__main__':
    raise SystemExit(main())
