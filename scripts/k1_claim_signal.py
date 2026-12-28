#!/usr/bin/env python3
# 빈손 일꾼(keyring_1_6/1_7/1_8)과 지금 잡을 만한 대기 티켓을 한 줄 JSON 으로 알려 준다.
import glob, json, os, re

Q = '/home/fred9303/.hermes/local_queue/백로그_큐'
MID = ['keyring_1_6', 'keyring_1_7', 'keyring_1_8']


def front(text):
    if not text.startswith('---'):
        return ''
    parts = text.split('---', 2)
    return parts[1] if len(parts) > 2 else ''


def val(fmb, key):
    m = re.search(r'^' + key + r':\s*(.*)$', fmb, re.M)
    return m.group(1).strip().strip('"').strip("'") if m else ''


def files_of(text):
    lines = text.splitlines()
    out = []
    for i, ln in enumerate(lines):
        if ln.startswith('files:'):
            rest = ln.split(':', 1)[1].strip()
            if rest:
                out.append(rest)
            j = i + 1
            while j < len(lines) and (lines[j].startswith(' ') or lines[j].startswith('- ') or lines[j].startswith('\t')):
                out.append(lines[j].strip())
                j += 1
            break
    joined = ' '.join(out)
    return re.findall(r'[\w./가-힣-]+\.\w+', joined)


busy = set()
for p in glob.glob(Q + '/진행중/**/*.md', recursive=True):
    try:
        t = open(p, errors='ignore').read()
    except Exception:
        continue
    for f in files_of(t):
        busy.add(os.path.basename(f))

idle = [w for w in MID if not glob.glob(Q + '/진행중/' + w + '/*.md')]

cands = []
for p in glob.glob(Q + '/대기/*.md'):
    try:
        t = open(p, errors='ignore').read()
    except Exception:
        continue
    fmb = front(t)
    if val(fmb, 'tier') == 'light':
        continue
    if val(fmb, 'owner') not in ('any', ''):
        continue
    if val(fmb, 'claimed_by') or val(fmb, 'leased_by'):
        continue
    if val(fmb, 'ready').lower() == 'false':
        continue
    if val(fmb, 'parent'):
        continue
    fs = files_of(t)
    if any(os.path.basename(f) in busy for f in fs):
        continue
    base = os.path.basename(p)
    tid = val(fmb, 'id')
    if not tid:
        m = re.search(r'(\d{6}-\d+)', base)
        tid = m.group(1) if m else base[:-3]
    cands.append({'id': tid, 'prio': val(fmb, 'prio') or val(fmb, 'priority'),
                  'tier': val(fmb, 'tier'), 'file': base})

gate = {}
try:
    gate = json.load(open('/home/fred9303/.hermes/state/load_gate.json'))
except Exception:
    pass

free = None
try:
    ls = json.load(open('/home/fred9303/.hermes/state/load_state.json'))
    ra = ls.get('resource_aimd_v1') or {}
    if 'budget' in ra and 'active_leases' in ra:
        free = int(ra['budget']) - int(ra['active_leases'])
except Exception:
    pass

print(json.dumps({'idle': idle, 'cands': cands, 'band': gate.get('band'),
                  'max_lanes': gate.get('max_lanes'), 'allowed': gate.get('allowed'),
                  'blocked': gate.get('blocked'), 'free_slots': free}, ensure_ascii=False))
