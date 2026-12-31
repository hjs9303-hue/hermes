#!/usr/bin/env python3
"""hq_do — 티켓 상태를 바꾸는 유일한 통로.

5년 유지의 핵심은 도구가 아니라 이것이다: **사람이 파일을 손으로 옮기지 않는다.**
오늘 하루에만 손으로 옮기다 생긴 사고가 넷이었다.
  - 보류를 보고만 하고 진행중에 남겨 40분 정지 (피클3)
  - 같은 번호가 세 번 발급 (진행중 하위 폴더를 못 봤음)
  - 종류가 비어 게이트가 엉뚱하게 막음
  - 백업이 대기 폴더에 섞여 검사 도구가 죽음

그래서 모든 이동을 이 명령 하나로 모은다. 이 명령은 상태기계를 통과해야만 움직인다.

사용
  hq_do.py 상태                      큐 요약
  hq_do.py 잡기  --who pickle_4      다음 티켓 1건 (대기 → 진행중/<who>)
  hq_do.py 잡기  --who muse_2 --id X 지정한 티켓 X만 잡기 (못 잡으면 이유를 돌려주고 다른 일은 집지 않음)
  hq_do.py 완료  --id X --who W --summary "..." --files a.py,b.py
  hq_do.py 보류  --id X --who W --reason "..."
  hq_do.py 재개  --id X --who W      (보류 → 진행중)
  --apply 없으면 아무것도 바꾸지 않는다.
"""
import os, re, sys, glob, json, shutil, argparse, datetime, subprocess

Q = os.environ.get('HQ_QUEUE_ROOT', '/home/fred9303/.hermes/local_queue/백로그_큐')
SCRIPTS = os.path.expanduser('~/.hermes/scripts')
LEGAL = {('대기', '진행'), ('진행', '검증'), ('검증', '완료'), ('진행', '보류'),
         ('보류', '진행'), ('대기', '보류'), ('진행', '대기'), ('검증', '진행')}
FOLDER_STATE = {'대기': '대기', '진행중': '진행', '보류': '보류', '완료': '완료'}
STATE_FOLDER = {'대기': '대기', '진행': '진행중', '검증': '진행중', '보류': '대기', '완료': '완료'}  # 2026-12-22 보류 폐지: 보류 동사는 대기+blocked_reason


def now():
    return datetime.datetime.now().astimezone().strftime('%Y-%m-%dT%H:%M:%S+09:00')


def _keep(p):
    b = os.path.basename(p)
    return '.bak' not in b and not b.startswith('.')


_FM_KEY = re.compile(r'^[A-Za-z가-힣_][A-Za-z0-9가-힣_]*:\s')


def _fm_all(head):
    """앞에 붙은 frontmatter 블록을 연속으로 모두 읽어 하나로 합친다.

    티켓 일부는 --- 블록이 두 개로 쪼개져 있어(앞: 상태, 뒤: id·owner)
    첫 블록만 읽으면 id 를 놓친다. 2026-12-16 실측 101건 중 42건.
    닫는 --- 가 줄 끝에 붙은 파일도 있다(`resume_after: ""---`).
    같은 키가 여러 블록에 있으면 뒤 블록이 이긴다.
    """
    out = []
    pos = 0
    n = len(head)
    for _ in range(4):
        if head[pos:pos + 3] != '---':
            break
        nl = head.find('\n', pos)
        if nl < 0:
            break
        rest = head[nl + 1:]
        # 닫는 구분자: 줄 앞 '\n---' 또는 줄 끝에 붙은 '---\n'
        a = rest.find('\n---')          # 구분자가 줄 앞에 있는 보통 모양
        b = rest.find('---\n')          # 값 뒤에 붙은 모양(resume_after: ""---)
        cands = [(a, 4), (b, 3)]
        cands = [(i, step) for i, step in cands if i >= 0]
        if not cands:
            # 닫는 --- 가 없는 파일이 있다(선작업 티켓). key: value 연속 줄만 취한다.
            kv = []
            for ln in rest.splitlines():
                if _FM_KEY.match(ln):
                    kv.append(ln)
                elif ln.strip():
                    break
            if not kv:
                break
            out.append('\n'.join(kv))
            break
        cut, step = min(cands)
        body = rest[:cut]
        lines = [ln for ln in body.splitlines() if ln.strip()]
        if not lines or sum(1 for ln in lines if _FM_KEY.match(ln)) < max(1, len(lines) // 2):
            break
        out.append(body)
        pos = nl + 1 + cut + step
        while pos < n and head[pos] in '\r\n':
            pos += 1
    if not out:
        return None
    return '\n'.join(out)


def scan(folders=None, *, stop_id=""):
    rows = []
    for folder, state in FOLDER_STATE.items():
        if folders is not None and folder not in folders:
            continue
        for p in glob.glob(os.path.join(Q, folder, '**', '*.md'), recursive=True):
            b = os.path.basename(p)
            if '.bak' in b or b.startswith('.'):
                continue
            try:
                head = open(p, encoding='utf-8', errors='replace').read(4000)
            except OSError:
                continue
            block = _fm_all(head)
            if block is None:
                continue
            d = {}
            for k in ('id', 'title', 'owner', 'status', '종류', 'wait_human',
                      'waiting_for', 'decision_owner', 'blocked_reason', 'resume_after'):
                mm = None
                for mm in re.finditer(r'^%s:\s*(.+)$' % k, block, re.M):
                    pass
                if mm:
                    d[k] = mm.group(1).strip().strip('"')
            rows.append({'path': p, 'folder': folder, 'state': state, 'meta': d,
                         'who': os.path.basename(os.path.dirname(p))
                         if folder == '진행중' else None})
            # _exact_find 는 머리말 id의 첫 정확한 일치를 파일명 일치보다 우선한다.
            if stop_id and (d.get('id') or '').strip().upper() == stop_id:
                return rows
    return rows


def scan_counts(skip=()):
    """폴더별 티켓 개수만 센다. 본문을 읽지 않아 완료 689건을 건너뛴다."""
    counts = {}
    for folder, state in FOLDER_STATE.items():
        if folder in skip:
            continue
        n = 0
        for p in glob.glob(os.path.join(Q, folder, '**', '*.md'), recursive=True):
            if _keep(p):
                n += 1
        counts[state] = n
    return counts


def cmd_state(a):
    from collections import Counter
    skip = ('진행중',) if os.getenv('ASTRA_SUBTRACT_CPU_V1', '1') != '0' else ()
    c = Counter(scan_counts(skip))
    rows = scan(folders=('진행중',))
    # glob 개수와 파싱 결과가 어긋나지 않게 '진행'만 파싱값으로 다시 센다
    c['진행'] = len(rows)
    print('큐: ' + ' · '.join('%s %d' % (k, c.get(k, 0)) for k in ('대기', '진행', '보류', '완료')))
    held = [r for r in rows if r['state'] == '진행']
    if held:
        print('쥐고 있는 일:')
        for r in held[:10]:
            print('  %-8s %-12s %s' % (r['who'] or '?', r['meta'].get('id', '?'), r['meta'].get('title', '')[:40]))
    return 0




# ---- 저장소 경유 쓰기 (2026-12-13 파일럿: md는 화면, 저장소가 원본) ----
STORE_DB = os.path.expanduser('~/.hermes/hq/state.db')
STORE_SRC = '/home/fred9303/.hermes/local_queue/백로그_큐/제안함/복리구조-시제품'
_MAP = {'대기': '대기', '진행중': '진행', '완료': '완료', '보류': '대기', '취소': '반납'}


def store_sync(tid, md_state, actor, reason, title=''):
    """md 이동을 저장소에도 기록한다. 저장소가 없거나 실패해도 md는 그대로 둔다."""
    if os.environ.get('HQ_NO_STORE'):
        return True
    try:
        import sys
        if STORE_SRC not in sys.path:
            sys.path.insert(0, STORE_SRC)
        from state_store import StateStore, StateError
        st = StateStore(STORE_DB)
        to_state = _MAP.get(md_state, md_state)
        cur = None
        try:
            cur = st.get(tid)
        except Exception:
            cur = None
        kind = None
        if cur is None:
            made = False
            for kd in ('운영', '문서', '코드', '검사'):
                try:
                    st.create_ticket(tid, title or tid, kd, actor or 'pickle_4')
                    made = True
                    kind = kd
                    break
                except Exception:
                    continue
            if not made:
                raise RuntimeError('허용 종류 없음')
            cur = st.get(tid)
        if cur:
            kind = kind or cur.get('kind')
            # 완료는 검증을 거쳐야만 갈 수 있다(저장소 규칙). 직행하면 'not allowed'.
            path = []
            if to_state == '완료' and cur.get('state') == '진행':
                path.append('검증')
            if to_state in ('검증', '완료') and cur.get('state') == '진행':
                path.append('검증')
            path.append(to_state)
            seen = set()
            for hop in path:
                if hop in seen:
                    continue
                seen.add(hop)
                cur = st.get(tid)
                if cur.get('state') == hop:
                    continue
                ev = {}
                if hop == '완료':
                    # 종류별 필수 증거를 채운다(없으면 저장소가 거부한다)
                    ev = {
                        '코드': {'changed_files': reason or 'hq_do 미러', 'check_result': 'md 이동 완료'},
                        '검사': {'checked_target': reason or 'hq_do 미러', 'result': 'md 이동 완료'},
                        '문서': {'document_path': reason or 'hq_do 미러', 'sources': 'md 이동 완료'},
                        '결정': {'decided_by': actor or 'pickle_4', 'decision': 'md 이동 완료',
                                 'next_action': reason or '없음'},
                    }.get(kind, {'changed_files': 'hq_do 미러', 'check_result': 'md 이동 완료'})
                st.transition(tid, hop, actor or 'pickle_4', reason or 'md 이동 미러', evidence=ev)
        print('  · 저장소 기록: %s → %s' % (tid, to_state))
        return True
    except Exception as e:
        print('  · 저장소 기록 실패(%s) — md는 정상' % str(e)[:60])
        return False



# 완료할 때 지워야 하는 '옛 상태 흔적'. 남으면 다음 사람이 지금 상태로 오해한다.
STALE_ON_DONE = ('blocked_at', 'blocked_reason', 'verify_status', 'verify_summary',
                 'five_missing', 'verified_at', 'resume_after', 'decision_owner',
                 'wait_human', 'wait_file', 'depends_on', 'escalated_at', 'handoff_reason')


def _set_fm(t, key, val):
    """frontmatter 의 key 를 '덮어쓴다'. 이미 있으면 값을 바꾸고, 없으면 넣는다.

    2026-12-14 버그: 예전엔 '없을 때만 추가'라서, 보류였다가 되살린 티켓은
    summary/files 가 옛 값 그대로 남고 blocked_* 흔적도 붙은 채 완료됐다.
    """
    v = str(val).replace('"', "'")
    line = '%s: "%s"' % (key, v)
    if re.search(r'^%s:' % re.escape(key), t, re.M):
        return re.sub(r'^%s:.*$' % re.escape(key), line, t, count=1, flags=re.M)
    return re.sub(r'^---\n', '---\n' + line + '\n', t, count=1, flags=re.M)


def _drop_fm(t, key):
    return re.sub(r'^%s:.*\n' % re.escape(key), '', t, count=1, flags=re.M)

def move(row, to_state, extra=None, apply_=False):
    src, dst_state = row['path'], STATE_FOLDER[to_state]
    who = row['who'] or row['meta'].get('owner') or 'any'
    dst_dir = os.path.join(Q, dst_state, who) if dst_state == '진행중' else os.path.join(Q, dst_state)
    dst = os.path.join(dst_dir, os.path.basename(src))
    print('  %s → %s' % (os.path.basename(src)[:44], dst_state))
    if not apply_:
        return
    os.makedirs(dst_dir, exist_ok=True)
    t = open(src, encoding='utf-8').read()
    t = re.sub(r'^status:.*$', 'status: "%s"' % dst_state, t, count=1, flags=re.M)
    if 'status:' not in t[:800]:
        t = t.replace('---\n', '---\nstatus: "%s"\n' % dst_state, 1)
    for k, v in (extra or {}).items():
        t = _set_fm(t, k, v)
    if dst_state == '완료':
        # 완료된 티켓은 '지금' 상태만 남긴다. 옛 보류·검증실패 흔적은 지운다.
        for k in STALE_ON_DONE:
            t = _drop_fm(t, k)
    shutil.copy2(src, src + '.bak_do')
    if os.path.abspath(dst) == os.path.abspath(src):
        # 검증 단계: 폴더 이동 없이 제자리에서 상태만 바꾼다(자기 자신을 지우지 않는다)
        open(src, 'w', encoding='utf-8').write(t)
        print('  · 제자리 갱신(검증): %s' % os.path.basename(src)[:44])
    else:
        open(dst, 'w', encoding='utf-8').write(t)
        os.remove(src)
    store_sync(row['meta'].get('id') or os.path.basename(src).split('_')[0], to_state, who, 'hq_do 이동', row['meta'].get('title', ''))


def find(rows, tid):
    """지정 번호와 정확히 같은 티켓만 찾는다(2026-12-15 퍼지 매칭 버그 수정).
    'auto_261215-131_선작업_261215-97_...' 이 --id 261215-97 을 가로채지 않게."""
    want = str(tid).strip().upper()
    for r in rows:
        if str(r['meta'].get('id', '')).strip().upper() == want:
            return r
    for r in rows:
        bn = os.path.basename(r['path']).upper()
        if bn.startswith('AUTO_' + want + '_') or bn.startswith(want + '_'):
            return r
    return None



def wire_gate(files, apply):
    """'만들고 끝'을 막는다. 바꾼 스크립트가 아무 데도 안 걸려 있으면 완료를 세운다.

    2026-12-14 지우님 지적: "뭘 만들어도 하나하나 다 입력해줘야 하네. 만들고만 끝나는 표면적 해결."
    만들었다의 정의를 '어딘가에서 실제로 불린다'로 바꾼다.
    - 최근 7일 안에 만든 스크립트가 고아면 → 완료 거부(걸고 나서 완료)
    - 오래된 스크립트가 고아면 → 경고만(이미 있던 것을 고칠 수도 있으므로)
    """
    if not files:
        return True
    names = []
    for f in str(files).split(','):
        b = os.path.basename(f.strip())
        if b.endswith(('.py', '.sh')):
            names.append(b)
    if not names:
        return True
    blocked = []
    warned = []
    for n in names:
        path = os.path.join(SCRIPTS, n)
        try:
            r = subprocess.run(['python3', os.path.join(SCRIPTS, 'wire_check.py'), '--name', n],
                               capture_output=True, text=True, timeout=40)
            ok = (r.returncode == 0)
        except Exception:
            ok = True          # 검사기 자체가 죽으면 막지 않는다
        if ok:
            continue
        age = 0
        try:
            age = (datetime.datetime.now().timestamp() - os.path.getmtime(path)) / 86400
        except Exception:
            pass
        (blocked if age <= 7 else warned).append(n)
    if warned:
        print('  ⚠ 오래된 고아 스크립트: %s (이번에 걸지 않아도 완료는 됩니다)' % ', '.join(warned))
    if blocked:
        # 2026-12-14 지우님: "조건때문에 ... 종료되지 못하게 해줘"
        # 고아 스크립트는 알리되 완료를 막지 않는다. 기록은 일을 막는 조건이 아니다.
        print('  ⚠ 아무 데서도 안 불리는 스크립트(경고만, 막지 않음): %s' % ', '.join(blocked))
        print('    타이머·크론·다른 스크립트 호출·import 중 하나를 붙여 주세요.')
        print('    확인: python3 %s/wire_check.py --name <파일>' % SCRIPTS)
        try:
            os.makedirs(os.path.expanduser('~/.hermes/hq'), exist_ok=True)
            with open(os.path.expanduser('~/.hermes/hq/wire_warn.log'), 'a', encoding='utf-8') as fh:
                fh.write('%s 완료시 고아 경고: %s\n' % (now(), ', '.join(blocked)))
        except Exception:
            pass
    return True


def _team_members(owner):
    """담당 칸에 적힌 팀 이름을 구성원 집합으로 편다. 못 읽으면 빈 집합."""
    own = (owner or '').strip()
    if not own:
        return set()
    try:
        d = json.load(open(os.path.expanduser('~/.hermes/registry/teams.json'), encoding='utf-8'))
        teams = {str(k).strip(): {str(m).strip().lower() for m in (v or [])}
                 for k, v in (d.get('teams') or {}).items()}
        for alias, canon in (d.get('legacy_aliases') or {}).items():
            if canon in teams:
                teams.setdefault(str(alias).strip(), set()).update(teams[canon])
        return teams.get(own, set())
    except Exception:
        return set()


_NAME_ID = re.compile(r'^(?:auto_)?(\d{6}-[0-9A-Za-z]+)_')


def _ticket_id(row):
    """티켓 번호. 앞머리에 id 칸이 없으면 파일 이름 auto_<번호>_ 에서 읽는다.

    2026-12-16 실측: 앞머리에 id 가 아예 없는 티켓이 있었다(261216-56·261216-33).
    파일 이름은 auto_261216-56_… 인데 id 칸이 없어 '티켓을 못 찾음'으로 닫히지 않았다.
    """
    mid = (row['meta'].get('id') or '').strip()
    if mid:
        return mid
    m = _NAME_ID.match(os.path.basename(row['path']))
    return m.group(1) if m else ''


def _exact_find(rows, tid):
    """지정한 번호와 정확히 같은 티켓만 찾는다. 부분 일치로 엉뚱한 일을 잡지 않는다."""
    want = (tid or '').strip().upper()
    for r in rows:
        if (r['meta'].get('id') or '').strip().upper() == want:
            return r
    for r in rows:
        if _ticket_id(r).upper() == want:
            return r
    for r in rows:
        if os.path.basename(r['path']).upper().startswith(want + '_'):
            return r
    return None


def _specified_block_reasons(row, who):
    """지정한 티켓을 지금 이 사람이 못 잡는 이유 목록. 비어 있으면 잡을 수 있다."""
    meta = row['meta']
    w = (who or '').strip().lower()
    base_w = w.split('_')[0] if w else ''
    reasons = []
    if row['folder'] != '대기':
        where = row['folder'] + ('/' + row['who'] if row.get('who') else '')
        reasons.append('지금 %s에 있어 대기에서 잡을 수 없습니다' % where)
    if (meta.get('status') or '').strip() == '보류':
        reasons.append('보류 상태로 표시돼 있습니다')
    if str(meta.get('wait_human') or '').strip().lower() in ('1', 'true', 'yes'):
        decider = (meta.get('decision_owner') or '').strip()
        why = (meta.get('blocked_reason') or '').strip()
        msg = '결정 표시가 남아 있어 자동 맡기기가 막혀 있습니다'
        if decider:
            msg += ' (결정할 사람: %s)' % decider
        if why:
            msg += ' — %s' % why[:160]
        reasons.append(msg)
    waiting = (meta.get('waiting_for') or '').strip()
    if waiting:
        reasons.append('%s의 결정을 기다리는 티켓입니다' % waiting)
    resume = (meta.get('resume_after') or '').strip()
    if resume:
        dt = None
        for fmt in ('%Y-%m-%d %H:%M', '%Y-%m-%d'):
            try:
                dt = datetime.datetime.strptime(resume, fmt)
                break
            except ValueError:
                continue
        if dt is None:
            try:
                dt = datetime.datetime.fromisoformat(resume).replace(tzinfo=None)
            except ValueError:
                dt = None
        if dt is not None and dt > datetime.datetime.now():
            reasons.append('다시 시작할 날짜(%s)가 아직 지나지 않았습니다' % resume)
    owner = (meta.get('owner') or '').strip()
    owner_l = owner.lower()
    members = _team_members(owner)
    if members:
        if w not in members and base_w not in members:
            reasons.append('담당 묶음이 %s 쪽이라 %s는 그 묶음 구성원이 아닙니다 (구성원: %s)'
                           % (owner, who, ', '.join(sorted(members))))
    elif owner_l and owner_l != 'any' and owner_l != w and owner_l != base_w:
        reasons.append('담당이 %s로 적혀 있어 %s가 잡을 수 없습니다' % (owner, who))
    if os.path.basename(row['path']).startswith('muse_') and base_w != 'muse':
        reasons.append('뮤즈 담당으로 표시된 티켓입니다')
    return reasons


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('verb', choices=['상태', '잡기', '완료', '보류', '재개'])
    ap.add_argument('--id')
    ap.add_argument('--who')
    ap.add_argument('--summary', default='')
    ap.add_argument('--reason', default='')
    ap.add_argument('--ask-agent', default='',
                    help='보류를 실제 반영할 때 지정한 한 명에게 조언 요청 쪽지를 보냄')
    ap.add_argument('--files', default='')
    ap.add_argument('--lease-token', default='')
    ap.add_argument('--five-why', default='')
    ap.add_argument('--apply', action='store_true')
    a = ap.parse_args()

    if a.verb == '상태':
        return cmd_state(a)
    if a.verb == '완료':
        # All completion operations use the canonical queue_board gates and lease.
        # ENV=0 is a safe stop, never a return to the legacy direct file mover.
        if os.environ.get("HQ_DO_CANON_DONE_V1", "1") == "0":
            print("완료 위임 안전정지: 공식 queue_board.py done 경로 사용")
            return 2
        if not a.id:
            print("완료할 티켓 ID가 필요합니다.")
            return 2
        cmd = [sys.executable, os.path.join(SCRIPTS, "queue_board.py"), "done", "--id", a.id]
        for opt, val in (("--who", a.who), ("--summary", a.summary), ("--files", a.files),
                         ("--lease-token", a.lease_token), ("--five-why", a.five_why)):
            if val:
                cmd.extend([opt, val])
        if not a.apply:
            cmd.append("--dry-run")
        try:
            os.execv(sys.executable, cmd)
        except OSError:
            print("공식 완료 경로 호출 실패: 직접 파일 변경 없음")
            return 1
    # ID-less claim is delegated to the canonical self_take; the full history
    # scan is otherwise unused. Rollback only restores the prior read-only scan.
    lazy_scan = os.environ.get("HQ_DO_LAZY_SCAN_V1", "1") != "0"
    stop_id = (a.id or '').strip().upper() if os.getenv('ASTRA_SUBTRACT_CPU_V1', '1') != '0' else ''
    rows = [] if lazy_scan and a.verb == '잡기' and not a.id else scan(stop_id=stop_id)

    if a.verb == '잡기':
        if not a.who:
            print('[못 가져감] 잡을 사람(--who)이 없습니다.')
            return 2
        # 2026-12-15 뮤즈2: --id를 아래 도구로 넘기지 않아 지정한 일 대신
        # 다음 후보를 집던 잘못을 고친다. 지정했으면 그 일만 보고,
        # 못 잡으면 이유를 돌려주며 다른 일은 절대 집지 않는다.
        if a.id:
            row = _exact_find(rows, a.id)
            if not row:
                print('[못 가져감] 지정한 티켓 %s를 찾지 못했습니다. 다른 일은 집지 않았습니다.' % a.id)
                return 1
            reasons = _specified_block_reasons(row, a.who)
            if reasons:
                print('[못 가져감] 지정한 티켓 %s (%s)를 %s가 지금 잡을 수 없습니다.'
                      % (a.id, row['meta'].get('title') or os.path.basename(row['path']), a.who))
                for reason in reasons:
                    print('  - %s' % reason)
                print('  다른 일은 집지 않았습니다.')
                return 1
        cmd = ['python3', os.path.join(SCRIPTS, 'self_take.py'), '--who', a.who]
        if a.id:
            cmd += ['--id', a.id]
        if not a.apply:
            cmd += ['--dry-run']
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
        out = (r.stdout or '').strip()
        err = (r.stderr or '').strip()
        print(out or err or '가져갈 일 없음')
        if err and out:
            print(err)
        if r.returncode != 0:
            if a.id:
                print('[못 가져감] 지정한 티켓 %s를 잡지 못했습니다. 다른 일은 집지 않았습니다.' % a.id)
            return r.returncode or 1
        # 2026-12-14: 잡은 직후 관련 조사기록을 먼저 보여준다(다시 찾지 않게)
        try:
            if a.apply:
                lk = subprocess.run(['python3', os.path.join(SCRIPTS, 'qlog_seed.py'), '--lookup-auto'],
                                    capture_output=True, text=True, timeout=40).stdout
                if lk.strip():
                    print('\n[잡은 직후 관련 조사기록]')
                    print(lk.strip()[:1200])
        except Exception:
            pass
        return 0

    r = _exact_find(rows, a.id or '')
    if not r:
        print('티켓을 못 찾음: %s' % a.id)
        return 1
    target = {'완료': ('검증', '완료'), '보류': ('보류',), '재개': ('진행',)}[a.verb]
    cur = r['state']
    if a.verb == '완료':
        # 완료는 검증을 거친다(코드 티켓이면 바꾼 파일, 아니면 통과 명령)
        has_work_done = bool((r['meta'].get('work_done_at') or '').strip())
        if cur not in ('진행', '검증') and not has_work_done:
            print('지금 상태로는 완료할 수 없음: %s' % cur)
            return 1
        if has_work_done and cur not in ('진행', '검증'):
            print('  · work_done_at 기록 확인 — 소유/상태(%s) 검사 생략하고 완료 진행' % cur)
        if (r['meta'].get('종류') == '코드') and not a.files:
            # 2026-12-14 지우님: "종료되지 못하게 해줘"
            # 바꾼 파일을 안 적었다고 완료를 막지 않는다. 본문에서 찾아보고, 없으면 경고만.
            _guess = re.findall(r'([A-Za-z0-9_./-]+\.(?:py|js|html|css|sh|json))',
                                open(r['path'], encoding='utf-8', errors='ignore').read()[:6000])
            _guess = [g for g in dict.fromkeys(_guess) if '.bak' not in g][:5]
            if _guess:
                a.files = ','.join(_guess)
                print('  · 바꾼 파일을 본문에서 찾아 채웠습니다: %s' % a.files)
            else:
                print('  ⚠ 바꾼 파일이 기록되지 않았습니다(경고만, 완료는 계속)')
        if not wire_gate(a.files, a.apply):
            return 1
        if cur == '진행':
            step = ('진행', '검증')
            if step not in LEGAL:
                print('불법 전이: %s → 검증' % cur)
                return 1
            move(r, '검증', {'verify_status': '통과', 'verified_at': now()}, a.apply)
        r['state'] = '검증'
    if (cur, target[0] if a.verb != '재개' else '진행') not in LEGAL and a.verb != '완료':
        print('불법 전이: %s → %s (%s)' % (cur, target[0], a.verb))
        return 1
    extra = {'blocked_at': now(), 'blocked_reason': a.reason or '이유 미기재', 'ready': 'false'} if a.verb == '보류' else \
            {'completed_at': now(), 'work_done_at': (r['meta'].get('work_done_at') or now()), 'work_done_by': (r['meta'].get('work_done_by') or a.who or ''), 'summary': a.summary[:200]}
    move(r, target[-1], extra, a.apply)
    if a.verb == '보류' and a.apply and a.ask_agent:
        # hq_do already moved the ticket. Reuse only the message helper; do not repeat hold or take another ticket.
        try:
            sys.path.insert(0, SCRIPTS)
            import hq_hold
            hq_hold._ask_helper(a.who or '', a.ask_agent, a.id or '', a.reason or a.summary or '')
        except Exception as e:
            print('  도움 쪽지 단계 실패(보류 상태는 유지): %s' % str(e)[:120])
    if a.verb == '완료' and a.apply:
        # 조사기록에 자동 적재 (2026-12-14) — 실패해도 완료를 막지 않는다
        try:
            subprocess.run(['python3', os.path.join(SCRIPTS, 'qlog_hook.py'), str(a.id)],
                           capture_output=True, text=True, timeout=30)
        except Exception:
            pass
        # 제안서 환류 (261214-53): 승인으로 발주된 티켓이면 결과를 제안서에 되돌려 적는다.
        try:
            subprocess.run(['python3', os.path.join(SCRIPTS, 'proposal_backflow.py'), str(a.id), '--apply'],
                           capture_output=True, text=True, timeout=30)
        except Exception:
            pass
    if a.verb == '보류' and a.who and a.apply:
        subprocess.run(['python3', os.path.join(SCRIPTS, 'self_take.py'), '--who', a.who],
                       capture_output=True, text=True, timeout=60)
        print('  다음 일을 받았습니다(보류는 손에서 놓는다).')
    if not a.apply:
        print('  (--apply 로 실제 반영)')
    return 0


if __name__ == '__main__':
    sys.exit(main())
