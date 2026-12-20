#!/usr/bin/env python3
from __future__ import annotations
import json
import os
import datetime
from typing import Dict, List, Any, Optional

DEFAULT_STATE_FILE = '/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/다음일_예약.json'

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
    tmp = path + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)

def reserve_file(file_path: str, agent: str, ticket_id: str, path: str = DEFAULT_STATE_FILE) -> Dict[str, Any]:
    state = load_reservations(path)
    q: List[Dict[str, str]] = state['files'].setdefault(file_path, [])
    if not any(item['agent'] == agent and item['ticket_id'] == ticket_id for item in q):
        q.append({'agent': agent, 'ticket_id': ticket_id, 'ts': datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).isoformat(timespec='seconds')})
    save_reservations(state, path)
    position = next(i for i, item in enumerate(q) if item['agent'] == agent and item['ticket_id'] == ticket_id)
    return {'file': file_path, 'position': position, 'active_holder': q[0], 'queue_len': len(q)}

def release_file(file_path: str, agent: str, ticket_id: str, path: str = DEFAULT_STATE_FILE) -> Optional[Dict[str, str]]:
    state = load_reservations(path)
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
