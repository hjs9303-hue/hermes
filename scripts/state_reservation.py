#!/usr/bin/env python3
from __future__ import annotations
import json
import os
import datetime
from typing import Dict, List, Any, Optional

import contextlib
import fcntl
import hashlib
import tempfile
import time
from pathlib import Path


@contextlib.contextmanager
def _ledger(path):
    fd = os.open(Path(path).parent, os.O_DIRECTORY | os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield load_reservations(path)
    finally:
        os.close(fd)


def _canonical(root, name):
    p = Path(name)
    if not p.is_absolute():
        p = root / p
    return str(p.resolve().relative_to(root))


DEFAULT_STATE_FILE = '/home/fred9303/.hermes/local_queue/백로그_큐/다음일_예약.json'

def check_approval(ready: bool, file_unlocked: bool, assignable: bool, not_waiting_decision: bool, load_normal: bool) -> Dict[str, Any]:
    reasons = []
    if not ready: reasons.append('not_ready')
    if not file_unlocked: reasons.append('file_locked')
    if not assignable: reasons.append('not_assignable')
    if not not_waiting_decision: reasons.append('waiting_decision')
    if not load_normal: reasons.append('high_load')
    return {'approved': len(reasons) == 0, 'reasons': reasons}

def load_reservations(path: str = DEFAULT_STATE_FILE) -> Dict[str, Any]:
    if not os.path.exists(path):
        return {'files': {}}
    with open(path, 'r', encoding='utf-8') as f:
        data = json.load(f)
    if isinstance(data, list):
        return {'files': {}, 'legacy_list': data}
    if 'files' not in data:
        data['files'] = {}
    return data

def save_reservations(data: Dict[str, Any], path: str = DEFAULT_STATE_FILE) -> None:
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=Path(path).parent,
                                     delete=False) as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
        f.flush()
        if Path(path).exists():
            os.fchmod(f.fileno(), Path(path).stat().st_mode & 0o777)
        os.fsync(f.fileno())
    os.replace(f.name, path)


def _legacy_hit(root, key, bases):
    return (_canonical(root, key) in bases or
            (not Path(key).is_absolute() and
             (_canonical(root, 'scripts/'+key) in bases or
              any(Path(k).name == key for k in bases))))


def scope_order(order, owner, bases, root, path=DEFAULT_STATE_FILE,
                action='reserve', ttl=900, generation=None):
    """Exact existing regular files only. Recheck before handing off.
    Orders use stable intent IDs shared by all workers.
    """
    if os.getenv('L5_SCOPE_LEDGER_ENFORCE') != '1':
        return 'OBSERVE'
    root = Path(root).resolve()
    if (not isinstance(order,str) or not order.strip() or not isinstance(owner,str)
            or not owner.strip() or not isinstance(bases,dict) or not bases
            or type(ttl) is not int or not 1 <= ttl <= 86400):
        return 'INVALID'
    with _ledger(path) as state:
        records = state.setdefault('l5_scopes', {})
        if any(rec["root"] != str(root) for rec in records.values()):
            return "INVALID"
        if isinstance(state.get('legacy_list'), list) and state['legacy_list']:
            return 'LOCK_REVIEW'
        for name, sha in bases.items():
            if not isinstance(name, str):
                return 'INVALID'
            p = root / name
            if (Path(name).is_absolute() or '..' in Path(name).parts or p.resolve() != p
                    or str(p.relative_to(root)) != name
                    or not p.is_file() or p.stat().st_nlink != 1):
                return 'INVALID'
            if hashlib.sha256(p.read_bytes()).hexdigest() != sha:
                return 'STALE'
        fingerprint = hashlib.sha256(json.dumps(bases, sort_keys=True).encode()).hexdigest()
        locks = root / "state/core_lock_reservations.json"
        if locks.exists():
            for key in json.loads(locks.read_text())["reservations"]:
                if _legacy_hit(root, key, bases):
                    return "LOCK_REVIEW"
        for key, q in state['files'].items():
            if q and _legacy_hit(root, key, bases):
                return 'LEGACY_BUSY'
        now = time.time()
        for key, rec in records.items():
            if rec['done']:
                if key == order or rec['scope_hash'] == fingerprint:
                    return 'LINK_EXISTING'
            elif rec['lease_until'] > now:
                if key == order:
                    if rec['owner_tier'] != owner or rec['base_sha'] != bases:
                        return 'SKIP_DUPLICATE'
                    if action == 'reserve':
                        return 'SKIP_DUPLICATE'
                    if generation != rec['generation']:
                        return 'STALE_LEASE'
                    if action == 'verify':
                        return 'VALID'
                    if action == 'done':
                        rec['done'] = True
                        save_reservations(state, path)
                        return 'DONE'
                    return 'INVALID'
                if bases.keys() & rec['base_sha'].keys():
                    return 'CONFLICT'
        if action != 'reserve':
            return 'STALE_LEASE'
        gen = records.get(order, {}).get('generation', 0)+1
        records[order] = dict(owner_tier=owner, base_sha=bases, scope_hash=fingerprint,
                              lease_until=now+ttl, generation=gen, done=False, root=str(root))
        save_reservations(state, path)
        return ('RESERVED', gen)


def reserve_file(file_path: str, agent: str, ticket_id: str, path: str = DEFAULT_STATE_FILE) -> Dict[str, Any]:
    with _ledger(path) as state:
        if os.getenv('L5_SCOPE_LEDGER_ENFORCE') == '1':
            for rec in state.get('l5_scopes', {}).values():
                if not rec['done'] and rec['lease_until'] > time.time():
                    if _legacy_hit(Path(rec['root']), file_path, rec['base_sha']):
                        raise BlockingIOError("L5 scope reserved")
        q: List[Dict[str, str]] = state['files'].setdefault(file_path, [])
        if not any(item['agent'] == agent and item['ticket_id'] == ticket_id for item in q):
            q.append({'agent': agent, 'ticket_id': ticket_id, 'ts': datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).isoformat(timespec='seconds')})
        save_reservations(state, path)
        position = next(i for i, item in enumerate(q) if item['agent'] == agent and item['ticket_id'] == ticket_id)
        return {'file': file_path, 'position': position, 'active_holder': q[0], 'queue_len': len(q)}

def release_file(file_path: str, agent: str, ticket_id: str, path: str = DEFAULT_STATE_FILE) -> Optional[Dict[str, str]]:
    with _ledger(path) as state:
        q: List[Dict[str, str]] = state['files'].get(file_path, [])
        q = [item for item in q if not (item['agent'] == agent and item['ticket_id'] == ticket_id)]
        if q:
            state['files'][file_path] = q
            next_holder = q[0]
        else:
            state['files'].pop(file_path, None)
            next_holder = None
        save_reservations(state, path)
        return next_holder
