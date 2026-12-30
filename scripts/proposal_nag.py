#!/usr/bin/env python3
"""제안함 루프를 강제로 돌린다: 오래된 미검토 제안을 골라 팀에 이벤트로 넘긴다. (pickle_4, 2026-12-14)

2026-12-15 (티켓 261215-93, keyring_5) 보강
  1. 알림 본문에 이번 회차 판정 대상의 제안 번호와 제목을 함께 적는다(예전엔 개수·제목만).
  2. 같은 제안이 두 회차 연속 판정 기록 없이 남으면 결재함(총괄팀 판단)으로 자동 이관하고
     알림 끝에 '결재함으로 넘김' 한 줄을 남긴다.
  3. 자동 이관한 제안은 다시 알림 대상에 넣지 않는다(중복 방지).
  판정 자체는 하지 않는다(사람·총괄 판단). 알림과 이관만.

2026-12-30 (티켓 261230-63, pickle_3) 보강
  오래된(48시간+) 미응답 제안을 3줄(KEEP/ARCHIVE/DEFER) 결정 다이제스트로 묶어 알림 끝에 붙인다.
  부품: codepack_modules/gem_top10/gem_top10_modules/stale_proposal_digest.py (파일경로 지연 import · fail-open).
  롤백: STALE_PROPOSAL_V1=0 (부품 내장 스위치 — 붙이기 전과 같은 알림).
"""
import re
import json
import os
import time
import pathlib
import sys

BOX = pathlib.Path(os.environ.get('PROPOSAL_NAG_BOX',
                                  '/home/fred9303/.hermes/local_queue/백로그_큐/제안함'))
# 두 회차 연속 남은 제안을 기억하는 자리(회차 간 상태). 시험할 때는 환경변수로 갈아 끼운다.
STATE = pathlib.Path(os.environ.get('PROPOSAL_NAG_STATE',
                                    str(pathlib.Path.home() / '.hermes/state/proposal_nag.json')))
ESCALATE_NOTE = '## 결재함 이관'
# 261230-63: 오래된 제안 다이제스트 부품(gem_top10). 없거나 깨져도 알림은 그대로 나간다(fail-open).
STALE_DIGEST_FILE = os.environ.get(
    'STALE_PROPOSAL_DIGEST_PATH',
    str(pathlib.Path(__file__).resolve().parent / 'codepack_modules' / 'gem_top10'
        / 'gem_top10_modules' / 'stale_proposal_digest.py'))
REVIEW_STATE = BOX / '_결재검토상태.json'


def doc_numbers():
    """제안 번호 등록부(_문서번호.json). 대시보드 결재함이 쓰는 것과 같은 번호."""
    try:
        reg = json.loads((BOX / '_문서번호.json').read_text(encoding='utf-8'))
        return reg if isinstance(reg, dict) else {}
    except Exception:
        return {}


def load_state():
    try:
        d = json.loads(STATE.read_text(encoding='utf-8'))
        if not isinstance(d, dict):
            d = {}
    except Exception:
        d = {}
    if not isinstance(d.get('last'), list):
        d['last'] = []
    if not isinstance(d.get('escalated'), list):
        d['escalated'] = []
    return d


def save_state(st):
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding='utf-8')
        tmp.replace(STATE)
    except Exception:
        pass


def quota_and_rows(skip=()):
    import math, datetime
    all_rows=[]
    for q in BOX.glob('*.md'):
        if '.bak' in q.name: continue
        head=q.read_text(encoding='utf-8',errors='ignore')[:1500]
        done=bool(re.search(r'^##\s*✅\s*상태',head,re.M) or re.search(r'^verdict:',head,re.M))
        all_rows.append((q.stat().st_mtime,q.name,head,done))
    backlog=[r for r in all_rows if not r[3]]
    y=datetime.date.today()-datetime.timedelta(days=1)
    inflow=sum(1 for m,_,_,_ in all_rows if datetime.date.fromtimestamp(m)==y)
    quota=max(10, inflow+math.ceil(len(backlog)/7))
    ages=[(time.time()-m)/86400 for m,_,_,_ in backlog]
    avg=(sum(ages)/len(ages)) if ages else 0.0
    duty=['뮤즈1','뮤즈2'][datetime.date.today().toordinal()%2]
    metrics=f"쌓인 제안 {len(backlog)}건, 어제 유입 {inflow}건, 오늘 판정량 {quota}건, 평균 나이 {avg:.1f}일, 오늘 당번 {duty}"
    # 자동 이관한 건은 알림 후보에서 뺀다(3번).
    pick=[r for r in backlog if r[1] not in skip]
    pick.sort()
    return quota, [(m,n,h) for m,n,h,_ in pick[:quota]], metrics


def unfinished(n=5):
    rows = []
    for p in BOX.glob('*.md'):
        if '.bak' in p.name:
            continue
        try:
            head = p.read_text(encoding='utf-8', errors='ignore')[:1500]
        except Exception:
            continue
        if re.search(r'^##\s*✅\s*상태', head, re.M) or re.search(r'^verdict:', head, re.M):
            continue
        rows.append((p.stat().st_mtime, p.name, head))
    rows.sort()
    return rows[:n]


def _load_stale_digest():
    """gem_top10 stale_proposal_digest 부품을 파일경로로 지연 import (실패 → None, fail-open)."""
    try:
        import importlib.util
        p = pathlib.Path(STALE_DIGEST_FILE)
        if not p.is_file():
            return None
        spec = importlib.util.spec_from_file_location('proposal_nag_stale_digest', str(p))
        if spec is None or spec.loader is None:
            return None
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod if callable(getattr(mod, 'build_stale_digest', None)) else None
    except Exception:
        return None


def _review_hints():
    """제안별 action_hint 힌트 — 총괄 검토 대기(coord)=keep · 닫기 후보=archive, 나머지는 부품 기본(defer)."""
    try:
        state = json.loads(REVIEW_STATE.read_text(encoding='utf-8'))
        if not isinstance(state, dict):
            return {}
    except Exception:
        return {}
    hints = {}
    for name, entry in state.items():
        if not isinstance(entry, dict):
            continue
        stage = str(entry.get('stage') or '')
        route = str(entry.get('route') or '')
        if route == 'close_candidate' or stage == '자동닫기후보':
            hints[name] = 'archive'
        elif stage == 'coord' or route == 'coord':
            hints[name] = 'keep'
    return hints


def stale_rows(skip=()):
    """제안함의 미응답 제안 전체(쿼터 상한 없음, 48시간+ 다이제스트 입력용)."""
    rows = []
    for p in BOX.glob('*.md'):
        if '.bak' in p.name or p.name in skip:
            continue
        try:
            head = p.read_text(encoding='utf-8', errors='ignore')[:1500]
            if re.search(r'^##\s*✅\s*상태', head, re.M) or re.search(r'^verdict:', head, re.M):
                continue
            rows.append((p.stat().st_mtime, p.name, head))
        except Exception:
            continue
    rows.sort()
    return rows


def stale_digest_lines(rows, reg=None, now_iso=None):
    """48시간+ 미응답 제안 3줄 다이제스트(KEEP/ARCHIVE/DEFER). 부품·자료가 없으면 [] (fail-open)."""
    try:
        mod = _load_stale_digest()
        if mod is None:
            return []
        import datetime
        now_iso = now_iso or datetime.datetime.now().astimezone().isoformat()
        hints = _review_hints()
        reg = reg if isinstance(reg, dict) else {}
        proposals = []
        for m, name, head in rows:
            p = {'id': str(reg.get(name) or name),
                 'created_at': datetime.datetime.fromtimestamp(m).astimezone().isoformat(),
                 'answered': False}
            hint = hints.get(name)
            if hint:
                p['action_hint'] = hint
            proposals.append(p)
        res = mod.build_stale_digest(proposals, now_iso=now_iso)
        if not isinstance(res, dict) or not res.get('enabled'):
            return []
        return [str(x) for x in (res.get('digest_lines') or [])]
    except Exception:
        return []


def _flow_open_for_coord(name):
    """결재함(_결재검토상태.json)에서 이 제안을 '총괄팀 의견 대기'로 올린다.

    판정은 찍지 않는다. 단계만 coord 로 두어 결재함 맨 위쪽에 서게 하고,
    담당 배정은 평소 approval_flow 가 한다. 읽고-고쳐-통째로 바꾸기.
    """
    fp = BOX / '_결재검토상태.json'
    try:
        raw = fp.read_text(encoding='utf-8')
        state = json.loads(raw)
        if not isinstance(state, dict):
            return False
    except Exception:
        return False
    entry = state.get(name)
    if not isinstance(entry, dict):
        entry = {}
    if (entry.get('coord') or {}).get('verdict'):
        return True  # 이미 총괄 판정이 끝난 건은 건드리지 않는다
    entry.setdefault('route', 'coord')
    entry['stage'] = 'coord'
    entry['escalated_by'] = 'proposal_nag'
    entry['escalated_at'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
    state[name] = entry
    try:
        tmp = fp.with_suffix('.json.tmp')
        tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding='utf-8')
        tmp.replace(fp)
        return True
    except Exception:
        return False


def escalate(name, dry=False):
    """제안서 끝에 이관 기록을 덧붙이고 결재함(총괄팀 판단)으로 올린다. 판정은 하지 않는다."""
    p = BOX / name
    try:
        txt = p.read_text(encoding='utf-8', errors='ignore')
    except Exception:
        return False
    if ESCALATE_NOTE in txt:
        return True
    if dry:
        return True
    stamp = time.strftime('%Y-%m-%dT%H:%M:%S%z')
    block = (chr(10) + ESCALATE_NOTE + chr(10)
             + '- ' + stamp + ' proposal_nag: 두 회차 연속 판정 기록 없이 남아 결재함(총괄팀 판단)으로 자동 이관했습니다. 이 건은 이후 알림에서 뺍니다.' + chr(10))
    try:
        p.write_text(txt.rstrip() + chr(10) + block, encoding='utf-8')
    except Exception:
        return False
    _flow_open_for_coord(name)
    return True


def silent_loops(now=None):
    """24시간(주 1회 루프는 8일) 넘게 성공 기록이 없는 루프를 찾는다.
    loop_heartbeat.json 은 1단계 티켓(261215-94)이 남기는 파일이다."""
    import datetime
    hb = pathlib.Path(os.environ.get('LOOP_HEARTBEAT',
        str(pathlib.Path.home() / '.hermes/state/loop_heartbeat.json')))
    if now is None:
        now = time.time()
    try:
        data = json.loads(hb.read_text(encoding='utf-8'))
    except Exception:
        return []
    out = []
    for key, val in data.items():
        if key.endswith('_rc') or not isinstance(val, str):
            continue
        weekly = any(w in key.lower() for w in ('weekly', 'week', '주간'))
        limit = 24 * 8 if weekly else 24
        try:
            ts = datetime.datetime.fromisoformat(val).timestamp()
        except Exception:
            continue
        age = (now - ts) / 3600.0
        if age > limit:
            out.append((key, round(age, 1), limit))
    return out


def main():
    st = load_state()
    escalated = set(st['escalated'])
    last = set(st['last'])
    quota, rows, metrics = quota_and_rows(skip=escalated)
    silent = silent_loops()
    if not rows and not silent:
        print('nothing to nag')
        st['last'] = []
        if not os.environ.get('DRY_RUN'):
            save_state(st)
        return
    reg = doc_numbers()

    def title_of(head, name):
        # 제목은 H1 을 먼저 쓰고, 없으면 첫 머리말(#~###)에서 # 기호를 떼어 쓴다.
        m1 = re.search(r'^#\s+(.+)$', head, re.M)
        if m1:
            return m1.group(1).strip()[:60]
        m2 = re.search(r'^#{2,3}\s+(.+)$', head, re.M)
        if m2:
            return m2.group(1).strip()[:60]
        return name[:40]

    def label_of(name, head):
        no = reg.get(name)
        return (('제안 %s번 ' % no) if no else '') + title_of(head, name)

    # 2) 지난 회차에도 알린 그대로 남아 있는 제안 → 결재함으로 넘긴다.
    moved = []
    for m, name, head in rows:
        if name not in last:
            continue
        if escalate(name, dry=bool(os.environ.get('DRY_RUN'))):
            moved.append((name, title_of(head, name)))
            escalated.add(name)
    rows = [r for r in rows if r[1] not in escalated]
    # 261230-63: 오래된(48h+) 미응답 제안 3줄 다이제스트 — 부품/자료 없으면 빈 목록(fail-open).
    stale = stale_digest_lines(stale_rows(skip=escalated), reg)

    lines = []
    for m, name, head in rows:
        days = (time.time() - m) / 86400
        lines.append(label_of(name, head) + ' (' + format(days, '.1f') + '일)')
    body = chr(10).join('- ' + x for x in lines)
    summary = (metrics + '. 승인/보류/반려와 이유 한 줄을 제안서 첫머리에 review_by, review_at, verdict, reason 으로 남겨 주세요. 승인은 바로 티켓으로, 보류는 사유와 재개 날짜, 반려는 중복일 때만입니다.'
               + chr(10) + body)
    if moved:
        summary += chr(10) + '결재함으로 넘김: ' + ', '.join(
            (('제안 %s번 ' % reg.get(n)) if reg.get(n) else '') + t for n, t in moved) + ' — 두 회차 연속 판정이 없어 오늘 알림에서 빼고 결재함에 올렸습니다.'
    if silent:
        summary += chr(10) + '⚠️ 침묵 루프: ' + ' / '.join(
            k + ' ' + str(h) + '시간(기준 ' + str(int(l)) + 'h)' for k, h, l in silent)
    if stale:
        summary += (chr(10) + '오래된 제안 묶음(48시간+ 미응답):' + chr(10)
                    + chr(10).join('- ' + x for x in stale))
    ev = {'source': 'proposal_nag', 'to': '총괄팀', 'status': 'queued',
          'task': '[제안 검토 당번] 오늘 판정할 제안', 'summary': summary}
    if os.environ.get('DRY_RUN'):
        print(summary); return
    if os.environ.get('PROPOSAL_NAG_NO_POST'):
        print('[no-post] ' + summary)
        st['last'] = [n for m, n, h in rows]
        st['escalated'] = sorted(escalated)
        save_state(st)
        return
    # 261227-156 통신정본-1: 직접 POST 대신 정본 post_event (실패 시 Redis 폴백)
    try:
        sys.path.insert(0, str(pathlib.Path.home() / '.hermes' / 'scripts'))
        from queue_board_notify import post_event
        result = post_event(ev, quiet=True)
    except Exception as exc:
        print('post_event failed: ' + str(exc)[:120])
        return
    if result is None:
        print('post_event failed')
        return
    print(str(result)[:120])
    # 알림을 실제로 보낸 뒤에만 '지난 회차 명단'을 갱신한다.
    st['last'] = [n for m, n, h in rows]
    st['escalated'] = sorted(escalated)
    save_state(st)


if __name__ == '__main__':
    main()
