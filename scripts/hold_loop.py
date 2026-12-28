#!/usr/bin/env python3
"""hold_loop — 보류를 실패의 무덤이 아니라 원인 제거소로 만든다.

3갈래 판정 (2026-12-14 지우님 지시 · 티켓 261214-34)
  ① 반납 3회 초과  → 쪼개기. 본문을 10분 단위 자식 티켓으로 대기 재발주하고
                     부모는 취소(사유=쪼갬). 나눌 단계가 없으면 종료(취소).
  ② 선행 일 대기   → resume_after 필수. 없으면 +7일을 자동으로 채운다(영구 동결 금지).
  ③ 사유 없음      → 보류 자체를 거절. 대기로 반송해 사유를 채워 다시 보류하게 한다.

사용
  hold_loop.py                      미리보기(아무것도 바꾸지 않는다)
  hold_loop.py --apply --limit 3    최대 3건 실제 처리(처리한 건마다 이벤트 한 줄)
  hold_loop.py --apply --retro      기존 보류 1회 소급: 날짜만 메우고, 쪼개기·취소는 후보로 보고
  hold_loop.py --daily              기존 점검 묶음용: 하루 1회만 실제 처리(limit 3)
  hold_loop.py --metrics            지표만(보류 총량·재개 후 완료율·반납 3회 재발)

삭제는 하지 않는다. 취소는 queue_board cancel 로 취소/ 폴더로 옮기는 것뿐이다.
"""
# 261227-P1-COREKIT-5HELPERS-ATOMIC30: 공용 원자적 쓰기 헬퍼(core_kit atomic_write_text/bytes) · 1초 롤백 ATOMIC_WRITE_V1=0
import os as _aw_os, sys as _aw_sys
_aw_root = _aw_os.path.dirname(_aw_os.path.abspath(__file__))
for _aw_i in range(5):
    if _aw_os.path.isdir(_aw_os.path.join(_aw_root, "zr_modules")):
        break
    _aw_root = _aw_os.path.dirname(_aw_root)
if _aw_root not in _aw_sys.path:
    _aw_sys.path.append(_aw_root)
try:
    from zr_modules.core_kit import atomic_write_text as _atomic_write_text, atomic_write_bytes as _atomic_write_bytes
except Exception:
    def _atomic_write_text(path, text, encoding="utf-8", **kw):
        with open(path, "w", encoding=encoding) as _f:
            _f.write(text)
    def _atomic_write_bytes(path, data, **kw):
        with open(path, "wb") as _f:
            _f.write(data)
import argparse
import datetime
import glob
import json
import os
import re
import subprocess
import sys

Q = os.environ.get('HQ_QUEUE_ROOT',
                   '/home/fred9303/.hermes/local_queue/백로그_큐')
SCRIPTS = os.path.expanduser('~/.hermes/scripts')
HOME = os.path.expanduser('~')
STATE = os.path.join(HOME, '.hermes', 'hq', 'hold_loop_last.json')
HIST = os.path.join(HOME, '.hermes', 'hq', 'hold_loop_history.jsonl')
DAILY_STAMP = os.path.join(HOME, '.hermes', 'hq', 'hold_loop_daily.date')
WHO = 'hold_loop'

sys.path.insert(0, SCRIPTS)
try:
    import hold_three as H
except Exception:  # noqa: BLE001
    H = None


def today():
    return datetime.date.today()


def iso(d=None):
    return (d or today()).isoformat()


# ---------- 읽기 ----------

def _fm(text):
    meta = {}
    m = re.match(r'^---\n(.*?)\n---', text, re.S)
    if not m:
        return meta
    for line in m.group(1).splitlines():
        mm = re.match(r'^([^:\s][^:]*):\s*(.*)$', line)
        if mm:
            meta[mm.group(1).strip()] = mm.group(2).strip().strip('"').strip("'")
    return meta


def holds():
    out = []
    for p in sorted(glob.glob(os.path.join(Q, '보류', '**', '*.md'), recursive=True)):
        b = os.path.basename(p)
        if '.bak' in b or b.startswith('.'):
            continue
        try:
            text = open(p, encoding='utf-8', errors='replace').read()
        except OSError:
            continue
        out.append({'path': p, 'name': b, 'text': text, 'meta': _fm(text)})
    return out


def reason_of(row):
    t = row['text']
    if H is not None:
        try:
            return H.values(t)['blocked_reason'] or ''
        except Exception:  # noqa: BLE001
            pass
    m = row['meta']
    for k in ('blocked_reason', 'hold_reason', 'escalated_reason', 'fail_reason'):
        if m.get(k):
            return m[k]
    return ''


def resume_of(row):
    if H is not None:
        try:
            return H.values(row['text'])['resume_after'] or ''
        except Exception:  # noqa: BLE001
            pass
    return (row['meta'].get('resume_after') or '')[:10]


def return_count(row):
    raw = row['meta'].get('return_count') or '0'
    try:
        return int(str(raw).strip() or 0)
    except ValueError:
        return 0


_TEAM_OK = ("총괄팀", "실행팀", "지원팀", "조율팀", "개발팀", "기동팀", "any", "없음", "")


def _state_locked(row):
    """2026-12-14: 상태 조건이 있는 보류는 쪼개기·자동 재개 대상이 아니다.
    (지우님 결정 대기 · 원인 미상 에스컬레이션 · 선행 티켓 · 파일 점유)"""
    m = row.get('meta') or {}
    if str(m.get('wait_human', '')).strip().strip('"').lower() in ('yes', 'true', '1', 'y'):
        return 'locked', '사람 결정 대기'
    dec = str(m.get('decision_owner', '')).strip().strip('"')
    if dec and dec.split('(')[0].strip() not in _TEAM_OK:
        return 'locked', '사람 결정 대기(%s)' % dec
    # 261216-69: 회수 루프가 3회 반납 때 escalated_at 을 채우는데, 그것만 보고
    # 잠그면 3단 규칙의 ③(같은 사유 3회 → 쪼개 재발주)이 영영 안 돈다.
    # 반납 3회 이상은 쪼개기 대상이므로 잠그지 않고 classify 의 split 으로 넘긴다.
    try:
        _rc3 = int(str(m.get('return_count') or 0).strip() or 0)
    except ValueError:
        _rc3 = 0
    if str(m.get('escalated_at', '')).strip().strip('"') and _rc3 < 3:
        return 'locked', '원인 미상 — 총괄팀이 원인을 적어야 함'
    if str(m.get('depends_on', '')).strip().strip('"') or str(m.get('wait_file', '')).strip().strip('"'):
        return 'waiting', '상태 조건(선행·파일) — 감독관이 판정'
    return None


def classify(row):
    """3갈래 + 이미 정상인 waiting. (kind, why)"""
    _lk = _state_locked(row)
    if _lk:
        return _lk
    rc = return_count(row)
    rsn = reason_of(row)
    # 2026-12-15: blocked_reason 이 4자 미만이어도 wait_human/decision_owner 가
    # 이미 사람 몫이라고 말하고 있으면 위 _state_locked 에서 걸러진다.
    # 여기서는 'blocked_at' 만 있고 사유가 빈 경우도 사유 없음으로 본다(그대로).
    # ① 반납 3회 초과가 가장 확실한 신호다(사유가 비어 있어도 반복 실패는 사실이다).
    if rc >= 3:
        return 'split', '반납 %d회 초과' % rc
    if len(rsn) < 4:
        return 'reasonless', '사유 없음'
    if not resume_of(row):
        return 'resume', '재개 날짜 없음'
    return 'waiting', '재개일 %s' % resume_of(row)


# ---------- 쪼개기 ----------

_META_LINE = re.compile(r'^(?:\*\*)?(?:목적|완료\s*검증|참고할|옛\s*기록|담당\s*확정|진행\s*기록|배경|주의|보고서|결론)\b')


def steps_of(text):
    """본문에서 10분 단위로 나눌 단계를 뽑는다. '할 일' 절이 있을 때만 그 절에서 뽑는다.
    261220-37: 절이 없을 때 본문 전체로 폴백하던 것을 없앴다 — 메타 줄(목적·완료 검증·참고·진행기록…)이
    단계로 쪼개져 반쪽 자식이 생겼다. 절이 없으면 빈 목록 → do_split 이 '쪼갤 단계 없음'으로 끝낸다."""
    m = re.search(r'(?m)^#{2,4}\s*(할 일|작업|단계|TODO|계획|세부)\s*$', text)
    if not m:
        return []
    seg = text[m.end():]
    nxt = re.search(r'(?m)^#{2,4}\s', seg)
    if nxt:
        seg = seg[:nxt.start()]
    items = re.findall(r'(?m)^\s{0,3}(?:\d{1,2}[.)]|[-*])\s+(.{10,200})$', seg)
    out = []
    for it in items:
        s = re.sub(r'\s+', ' ', it).strip()
        if s.startswith(('보고서', '주의', '배경', '결론')) or _META_LINE.match(s):
            continue
        out.append(s)
    return out[:6]


def _child_dirs():
    return [os.path.join(Q, d) for d in ('대기', '보류', '완료', '취소', '진행중')]


def children_exist(tid):
    """이 부모(tid)의 쪼개기 자식(*-sN) 파일이 어느 폴더에든 이미 있으면 True."""
    if not tid:
        return False
    pat = '*%s-s[0-9]*.md' % tid
    for d in _child_dirs():
        try:
            for _p in glob.glob(os.path.join(d, '**', pat), recursive=True):
                if '.bak' not in os.path.basename(_p):
                    return True
        except OSError:
            continue
    return False


def _qb(*args):
    cmd = [sys.executable, os.path.join(SCRIPTS, 'queue_board.py'), '--no-event'] + list(args)
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=90)
    return r.returncode, (r.stdout or r.stderr or '').strip()[:400]


# queue_board.py add 는 생성 거름망에서 거절해도 rc=0 을 돌려준다(2026-12-14 실측).
# 그리고 같은 부모를 쪼갠 자식들은 낱말이 많이 겹쳐 '중복'으로 오판된다
# (261214-25 낱말 겹침 규칙 — 7/8 겹치면 같은 티켓으로 본다).
# 자식 발주는 부모 번호로 명시된 의도적 분할이므로 --force 로 거름망을 건너뛰고,
# 성공 여부는 rc 가 아니라 출력 문구로 판정한다.
ADD_OK = '대기 티켓 생성'
ADD_BAD = ('거절', '중복 ID 차단', '상한', 'error', '이미 같은 이름')


def add_child(cid, title, body):
    rc, out = _qb('add', '--id', cid, '--title', title, '--priority', '2',
                  '--size', '작음', '--est', '10분', '--source', 'hold_loop',
                  '--content', body, '--force')
    ok = (rc == 0) and (ADD_OK in out) and not any(b in out for b in ADD_BAD)
    return ok, out


def cancel(row, summary):
    """보류 폴더의 티켓을 취소/ 로 옮긴다.

    queue_board.py cancel 은 대기·진행중만 찾는다(보류는 못 찾는다 — 2026-12-14 실측).
    그래서 같은 결과(취소/ 로 이동, 삭제 없음)를 여기서 직접 만든다.
    """
    p = row['path']
    t = re.sub(r'(?m)^status:.*$', 'status: "취소"', row['text'], count=1)
    if 'status:' not in t[:800]:
        t = t.replace('---\n', '---\nstatus: "취소"\n', 1)
    add = ('canceled_at: "%s"\ncanceled_reason: "%s"\n'
           % (datetime.datetime.now().astimezone().isoformat(timespec='seconds'),
              summary.replace('"', "'")[:200]))
    t = re.sub(r'^---\n', '---\n' + add, t, count=1, flags=re.M)
    t += '\n## 취소 (hold_loop · %s)\n- %s\n' % (iso(), summary)
    dst_dir = os.path.join(Q, '취소')
    try:
        os.makedirs(dst_dir, exist_ok=True)
        _atomic_write_text(p + '.bak_hold_loop', row['text'])
        dst = os.path.join(dst_dir, row['name'])
        if os.path.exists(dst):
            dst = os.path.join(dst_dir, row['name'].replace('.md', '_취소.md'))
        _atomic_write_text(dst, t)
        os.remove(p)
        return 0, dst
    except OSError as e:
        return 1, str(e)


def do_split(row, apply_):
    tid = row['meta'].get('id') or row['name'].split('_')[0]
    items = steps_of(row['text'])
    if len(items) < 2:
        if apply_:
            rc, msg = cancel(row, '쪼갤 단계가 없어 종료(반납 %d회, hold_loop)' % return_count(row))
            if rc != 0:
                return {'action': 'cancel', 'id': tid,
                        'why': '종료 실패: %s' % msg, 'children': []}
        return {'action': 'cancel', 'id': tid, 'why': '쪼갤 단계가 없어 종료', 'children': []}
    if children_exist(tid):
        return {'action': 'skipped', 'id': tid, 'why': '이미 자식 있음 — 다시 쪼개지 않음', 'children': []}
    children = []
    for i, it in enumerate(items, 1):
        cid = '%s-s%d' % (tid, i)
        title = '[%s %d/%d] %s' % (tid, i, len(items), it[:60])
        body = ('\n'.join([
            '부모 보류 티켓 %s 를 10분 단위로 쪼갠 자식입니다(hold_loop).' % tid,
            'parent: "%s"' % tid,
            '',
            '## 할 일',
            '- %s' % it,
            '',
            '## 완료 조건',
            '- 이 단계 하나만 끝내고 결과를 한 줄로 남긴다.',
        ]))
        if apply_:
            ok, msg = add_child(cid, title, body)
            if not ok:
                # 261220-37: 반쪽 자식 남기지 않기 — 이미 만든 자식을 취소한다(부모는 손대지 않았다).
                undone = []
                for c in children:
                    _rc, _out = _qb('cancel', '--id', c, '--who', WHO,
                                    '--summary', 'hold_loop 쪼개기 중간 실패로 되돌림(261220-37)')
                    undone.append('%s:%s' % (c, 'ok' if _rc == 0 else 'fail'))
                quiet = ('BOARD_BUSY' in msg) or ('보드 락' in msg) or ('잠시 뒤' in msg)
                return {'action': ('deferred' if quiet else 'split_failed_quiet'),
                        'id': tid,
                        'why': ('큐 잠금 중 — 다음 회차로 미룸' if quiet else
                                '자식 발주 실패(%d/%d까지 됨) — 만든 자식 되돌림 %s'
                                % (len(children), len(items), ','.join(undone) or '없음')),
                        'children': children, 'detail': msg[:200]}
        children.append(cid)
    if apply_:
        rc, msg = cancel(row, '쪼갬 — %d개 10분 단위 자식으로 재발주(%s)'
                         % (len(children), ', '.join(children)))
        if rc != 0:
            for c in children:
                _qb('cancel', '--id', c, '--who', WHO,
                    '--summary', 'hold_loop 부모 취소 실패로 되돌림(261220-37)')
            return {'action': 'deferred', 'id': tid, 'why': '부모 취소 실패(%s) — 자식 되돌림' % msg,
                    'children': children}
    return {'action': 'split', 'id': tid, 'why': '반납 %d회 → %d개로 쪼갬'
            % (return_count(row), len(children)), 'children': children}


def do_resume(row, apply_):
    """resume_after 가 없으면 +7일을 채운다. 파일은 보류 폴더에 그대로 둔다."""
    tid = row['meta'].get('id') or row['name'].split('_')[0]
    new = (today() + datetime.timedelta(days=7)).isoformat()
    if apply_ and H is not None:
        try:
            t2 = H.apply_fields(row['text'], resume_after=new)
            _atomic_write_text(row['path'] + '.bak_hold_loop', row['text'])
            _atomic_write_text(row['path'], t2)
        except Exception as e:  # noqa: BLE001
            return {'action': 'resume', 'id': tid, 'why': '날짜 기입 실패: %s' % e}
    return {'action': 'resume', 'id': tid, 'why': '재개 날짜 없음 → %s 자동 기입' % new}


def do_reasonless(row, apply_):
    """사유가 없으면 보류가 아니다. 대기로 반송해 사유를 채워 다시 보류하게 한다."""
    tid = row['meta'].get('id') or row['name'].split('_')[0]
    # 2026-12-15: 사람 결정 대기·에스컬레이션 티켓은 사유가 짧아도 절대 반송하지 않는다.
    _lk = _state_locked(row)
    if _lk:
        return {'action': 'kept', 'id': tid, 'why': '%s — 반송하지 않음' % _lk[1]}
    note = ('\n> 보류 사유가 없어 보류로 둘 수 없습니다(hold_loop). 사유·결정할 사람을 적고 '
            '다시 보류하세요.\n')
    if apply_:
        t2 = re.sub(r'(?m)^status:.*$', 'status: "대기"', row['text'], count=1)
        if 'status:' not in t2[:800]:
            t2 = t2.replace('---\n', '---\nstatus: "대기"\n', 1)
        # 261219-Z3867: 대기로 반송하면 담당자 표시를 비워 유령을 만들지 않는다
        t2 = re.sub(r'(?m)^claimed_by:.*$', 'claimed_by: ""', t2, count=1)
        t2 = re.sub(r'(?m)^claimed_at:.*$', 'claimed_at: ""', t2, count=1)
        t2 = re.sub(r'(?m)^lease_until:.*$', 'lease_until: ""', t2, count=1)
        try:
            _atomic_write_text(row['path'] + '.bak_hold_loop', row['text'])
            dst = os.path.join(Q, '대기', row['name'])
            if os.path.exists(dst):
                dst = os.path.join(Q, '대기', row['name'].replace('.md', '_보류반송.md'))
            _atomic_write_text(dst, t2 + note)
            os.remove(row['path'])
        except OSError as e:
            return {'action': 'reasonless', 'id': tid, 'why': '반송 실패: %s' % e}
    return {'action': 'reasonless', 'id': tid, 'why': '사유 없음 → 대기로 반송'}


def post_event(summary, status='warning'):
    # 261227-156 통신정본-1: /events 직접 POST(루프백→공개주소 폴백) 대신
    # 정본 queue_board_notify.post_event 경유(재시도·Redis 폴백은 정본이 맡는다).
    # 반환값은 기존 True/False 그대로.
    try:
        if SCRIPTS not in sys.path:
            sys.path.insert(0, SCRIPTS)
        from queue_board_notify import post_event as _canonical_post_event
        return _canonical_post_event(
            {'source': WHO, 'to': '총괄팀', 'status': status,
             'summary': summary}, quiet=True) is not None
    except Exception:  # noqa: BLE001
        return False


# ---------- 지표 ----------

def metrics(rows):
    from collections import Counter
    kinds = Counter(classify(r)[0] for r in rows)
    # 재개 후 완료율: 완료·대기에 남은 unheld_at 흔적
    done = pend = 0
    for p in glob.glob(os.path.join(Q, '완료', '*.md')):
        if '.bak' in os.path.basename(p):
            continue
        try:
            if 'unheld_at' in open(p, encoding='utf-8', errors='replace').read(4000):
                done += 1
        except OSError:
            continue
    for p in glob.glob(os.path.join(Q, '대기', '*.md')):
        if '.bak' in os.path.basename(p):
            continue
        try:
            if 'unheld_at' in open(p, encoding='utf-8', errors='replace').read(4000):
                pend += 1
        except OSError:
            continue
    rate = round(100.0 * done / (done + pend), 1) if (done + pend) else None
    return {'holds': len(rows), 'by_kind': dict(kinds),
            'resume_completed': done, 'resume_pending': pend,
            'resume_complete_rate_pct': rate,
            'return3_recurred': kinds.get('split', 0)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--retro', action='store_true',
                    help='기존 보류 소급: 날짜만 메우고 쪼개기·취소는 후보로만 보고')
    ap.add_argument('--daily', action='store_true', help='하루 1회 실제 처리')
    ap.add_argument('--limit', type=int, default=3)
    ap.add_argument('--metrics', action='store_true')
    ap.add_argument('--only', default='', help='이 티켓 하나만 처리(시험용)')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()

    rows = holds()
    m = metrics(rows)
    if a.metrics:
        print(json.dumps(m, ensure_ascii=False))
        return 0

    apply_ = a.apply or a.daily
    if a.daily:
        if os.path.exists(DAILY_STAMP):
            try:
                if open(DAILY_STAMP, encoding='utf-8').read().strip() == iso():
                    print(json.dumps(dict(m, skipped='오늘 이미 돌았음'), ensure_ascii=False))
                    return 0
            except OSError as _io_exc:
                print(f"[io_warn] {_io_exc}", file=sys.stderr)
        apply_ = True

    plan = []
    for r in rows:
        if a.only and a.only not in (r['meta'].get('id', ''), r['name']):
            continue
        kind, why = classify(r)
        if kind == 'split':
            _tid = r['meta'].get('id') or r['name'].split('_')[0]
            if children_exist(_tid):
                continue
        # 2026-12-15 수리: _state_locked 가 돌려주는 'locked'(사람 결정·에스컬레이션)도
        # waiting 과 똑같이 손대지 않아야 한다. 예전엔 'waiting' 만 걸러서
        # locked 가 아래 else 로 떨어져 do_reasonless(대기 반송)로 갔다.
        if kind in ('waiting', 'locked'):
            continue
        plan.append((kind, r, why))
    # 순서: 사유 없음(가장 싸고 확실) → 재개 날짜 → 쪼개기(사람이 볼 폭이 큼)
    order = {'reasonless': 0, 'resume': 1, 'split': 2}
    plan.sort(key=lambda x: (order.get(x[0], 9), x[1]['name']))

    done = []
    # 소급 모드: 날짜 메우기만. 쪼개기·취소는 후보 보고.
    if a.retro:
        for kind, r, why in plan:
            if kind == 'resume':
                done.append(do_resume(r, apply_))
            elif kind == 'reasonless':
                done.append(do_reasonless(r, apply_))
            else:
                tid = r['meta'].get('id') or r['name'].split('_')[0]
                done.append({'action': 'candidate', 'id': tid,
                             'why': '%s — 쪼개기/취소 후보(사람 확인 필요)' % why})
    else:
        for kind, r, why in plan[:a.limit]:
            if kind == 'split':
                done.append(do_split(r, apply_))
            elif kind == 'resume':
                done.append(do_resume(r, apply_))
            else:
                done.append(do_reasonless(r, apply_))

    if apply_:
        for d in done:
            if d['action'] in ('candidate', 'skipped', 'deferred'):
                continue
            post_event('보류 루프: %s %s — %s' % (d['action'], d['id'], d['why']))
        try:
            os.makedirs(os.path.dirname(HIST), exist_ok=True)
            with open(HIST, 'a', encoding='utf-8') as f:
                f.write(json.dumps({'at': datetime.datetime.now().isoformat(timespec='seconds'),
                                    'metrics': m, 'done': done}, ensure_ascii=False) + '\n')
        except OSError as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
        if a.daily:
            try:
                os.makedirs(os.path.dirname(DAILY_STAMP), exist_ok=True)
                _atomic_write_text(DAILY_STAMP, iso())
            except OSError as _io_exc:
                print(f"[io_warn] {_io_exc}", file=sys.stderr)

    out = dict(m, dry_run=not apply_, planned=len(plan), done=done)
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        _atomic_write_text(STATE, json.dumps(out, ensure_ascii=False, indent=1))
    except OSError as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == '__main__':
    sys.exit(main())
