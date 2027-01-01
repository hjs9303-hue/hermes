#!/usr/bin/env python3
"""큐 건강검진 — 티켓은 읽기만 한다. 261221-STAT1부터 공유/상태요약_1장.json 한 파일만 쓴다.
사용: python3 queue_health.py [--root 큐경로] [--json]
피클4가 2026-12-13에 만듦. 문제 있는 티켓을 찾아 사람이 판단할 수 있게 보여준다."""
import os, sys
import time, re, json, glob, argparse, datetime, collections

def fm(text):
    d = {}
    for k in ['id', 'owner', 'tier', 'size', 'status', 'created', 'taken_at', 'claimed_at', 'touched_at',  # 261220-1450
              'quick_rejects', 'needs_strong', 'priority', 'prio', 'long_running',
              'reclaim_asked_at', 'returned_at']:  # 261221-BETTER1C
        m = re.search(r'^%s:\s*(.+)$' % k, text, re.M)
        if m:
            d[k] = m.group(1).strip().strip('"')
    return d

def norm_owner(v):
    return (v or '').strip().strip('"').strip()

def age_min(ts):
    if not ts:
        return None
    ts = ts.strip().strip('"')
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    for fmt in ('%Y-%m-%dT%H:%M:%S%z', '%Y-%m-%dT%H:%M%z', '%Y-%m-%d', '%Y-%m-%dT%H:%M:%S'):
        try:
            d = datetime.datetime.strptime(ts, fmt)
            if d.tzinfo is None:
                d = d.replace(tzinfo=now.tzinfo)
            return max(0, int((now - d).total_seconds() // 60))  # 261220-1450 미래 시각 음수 방지
        except Exception:
            continue
    return None

def _wait_file_reservations(root=None):
    """대기 티켓이 미리 선언한 파일(files:/target:/target_file:)을 모아 같은 파일을
    둘이 선언한 묶음을 찾는다 (AA063 같은 파일 충돌 사전 예약 — 합치기 제안).
    머리말만 본다(본문 언급은 세지 않는다). 읽기 전용."""
    groups = collections.defaultdict(list)
    _root = root or '/home/fred9303/.hermes/local_queue/백로그_큐'
    for p in glob.glob(os.path.join(_root, '대기', '*.md')):
        name = os.path.basename(p)
        if '.bak' in name or name.startswith('.'):
            continue
        try:
            t = open(p, encoding='utf-8', errors='replace').read()
        except OSError:
            continue
        parts = t.split('---', 2)
        head = parts[1] if len(parts) >= 3 else ''
        m = re.search(r'^id:\s*"?([^"\n]+)"?', head, re.M)
        tid = (m.group(1).strip() if m else name[:14])
        declared = []
        for key in ('files', 'target', 'target_file'):
            mm = re.search(r'^%s:\s*(.+)$' % key, head, re.M)
            if not mm:
                continue
            for s in re.split(r'[,;]', mm.group(1).strip().strip('"')):
                s = s.strip().strip('"\'')
                if not s or s.lower() in ('none', 'null', '-'):
                    continue
                base = os.path.basename(s)
                if base and base not in declared:
                    declared.append(base)
        for base in declared:
            if tid not in groups[base]:
                groups[base].append(tid)
    return {k: sorted(set(v)) for k, v in groups.items() if len(set(v)) > 1}


def dispatch_report():
    """queue_push.py 가 레디스에 비춘 '실시간 밀기' 현황을 읽기만 한다.
    레디스가 없거나 모듈이 없으면 조용히 건너뛴다. 아무것도 고치지 않는다."""
    try:
        import redis
    except Exception:
        return {'상태': 'redis 모듈 없음'}
    prefix = os.environ.get('QUEUE_PREFIX', 'q')
    try:  # 261220-1450 깨진 설정에 건강검진 전체가 죽지 않게
        db = int(os.environ.get('QUEUE_REDIS_DB', '0'))
    except (TypeError, ValueError):
        return {'상태': '레디스 DB 설정 깨짐'}
    try:
        r = redis.Redis(db=db, decode_responses=True,
                        socket_connect_timeout=3, socket_timeout=5)
        r.ping()
    except Exception:
        return {'상태': '레디스 연결 안 됨'}
    out = {}
    try:
        out['대기_비춤'] = r.hlen('%s:wait' % prefix)
        qs = {}
        for key in sorted(r.scan_iter('%s:dispatch:*' % prefix)):
            who = key.rsplit(':', 1)[-1]
            n = r.llen(key)
            if n:
                qs[who] = n
        out['밀기_적체'] = qs
        out['적체_합계'] = sum(qs.values())
        out['마지막_밀기'] = r.get('%s:last_push' % prefix) or '-'
        try:
            out['묵은_밀기_버림'] = int(r.get('%s:dispatch_dropped' % prefix) or 0)
        except Exception:
            out['묵은_밀기_버림'] = 0
    except Exception:
        out['상태'] = '읽기 실패'
    return out


def _iter_doing(R):
    """261223-C1DRIFT: 진행중 정본 범위 = 진행중/<lane>/*.md + 진행중/*.md.

    워커풀(ARCH_5Y_34 / worker_pool_40) 선점은 진행중/ 바로 아래에 파일을 둔다.
    예전엔 '*/*.md' 한 겹만 세서 이 티켓들이 '진행중' 수에서 빠지고
    상태요약(19) vs 실제 rglob(24) 이 C1_DRIFT 로 울렸다."""
    out = []
    for p in sorted(glob.glob(os.path.join(R, '진행중', '*.md'))):
        if '.bak' in os.path.basename(p) or os.path.basename(p).startswith('.'):
            continue
        out.append(p)
    for p in sorted(glob.glob(os.path.join(R, '진행중', '*', '*.md'))):
        lane = os.path.relpath(p, os.path.join(R, '진행중')).split(os.sep)[0]
        if lane.startswith('_') or '.bak' in os.path.basename(p):
            continue  # 261222-STAB-STAT1 세는 범위 단일 정본
        out.append(p)
    return out


def _holder_quick(txt):
    """fm() 가 안 읽는 leased_by/claimed_by 를 먼저 보는 점유자 빠른 조회(정규식)."""
    for k in ('leased_by', 'claimed_by'):
        m = re.search(r'^%s:\s*(.+)$' % k, txt, re.M)
        if m:
            v = m.group(1).strip().strip('"').strip("'")
            if v:
                return v
    return ''


def _lane_of(p, R):
    """파일이 진행중/<lane>/ 안에 있으면 그 lane 이름, 바로 아래면 ''."""
    rel = os.path.relpath(p, os.path.join(R, '진행중'))
    parts = rel.split(os.sep)
    if len(parts) >= 2:
        return parts[0]
    return ''


def write_one_page_summary(R, rep, out_path=None):
    """261221-STAT1: 피클1 조회용 0원 1장 상태요약(1KB 이내) 원자 갱신. 이 파일 하나만 쓴다."""
    import tempfile
    out_path = out_path or '/mnt/nas_10tb/hermes/04_에이전트_협업/공유/상태요약_1장.json'
    try:
        now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
        workers = []
        for p2 in sorted(_iter_doing(R)):
            _lane = _lane_of(p2, R)
            t2 = open(p2, encoding='utf-8', errors='replace').read()
            d2 = fm(t2)
            if _lane == '':
                _lane = _holder_quick(t2) or 'any'
            m2 = re.search(r'^title:\s*(.+)$', t2, re.M)
            _wid = (d2.get('id') or '').strip()
            if not _wid:
                continue  # 빈 id 행 제외
            workers.append({'who': _lane,
                            'id': _wid, 'title': (m2.group(1).strip().strip('"')[:12] if m2 else '')})
        recent = 0
        cut = time.time() - 3600
        for p3 in glob.glob(os.path.join(R, '완료', '**', '*.md'), recursive=True):
            try:
                if os.path.getmtime(p3) >= cut: recent += 1
            except OSError: pass
        nv = {'healthy': None, 'keys_available': None, 'open_circuits': None}
        try:
            import urllib.request
            with urllib.request.urlopen('http://127.0.0.1:18081/health', timeout=2) as r:
                nd = (json.loads(r.read()).get('nvidia') or {})
            nv = {'healthy': bool(nd.get('healthy')), 'keys_available': nd.get('keys_available', nd.get('keys')),
                  'open_circuits': nd.get('keys_in_cooldown', len(nd.get('key_circuits') or {}))}
        except Exception as _silent_e:
            print("[silent-io] scripts/queue_health.py:182 %r" % (_silent_e,), file=sys.stderr)
        ah_exp, ah_cd = [], []
        try:
            import account_health as _ah
            _ahs = _ah.get_health_summary()
            ah_exp = _ahs.get('expired_accounts') or []
            ah_cd = _ahs.get('cooldown_accounts') or []
        except Exception: pass
        # 261223-85 큐 3원 SSOT: 상태요약_1장 숫자도 read_counts() 한 함수 출력만 적는다
        _qc_ssot = None
        if os.getenv("QUEUE_SSOT_VIEW_V1", "1") != "0":
            try:
                _qs = os.path.dirname(os.path.abspath(__file__))
                if _qs not in sys.path:
                    sys.path.insert(0, _qs)
                from zr_modules import queue_ssot_view as _qsv
                _rc = _qsv.read_counts(R)
                _qc_ssot = {'대기': _rc['대기'], '진행중': _rc['진행중'],
                            '보류': _rc['보류'], '제안함': _rc['제안함']}
            except Exception:
                _qc_ssot = None
        out = {'ts': now.isoformat(timespec='seconds'),
               'load5': round(float(__import__("load_gate").check(persist=False).get("load1") or 0.0), 2),  # 261227 load_gate 정본
               'queue_counts': _qc_ssot or {'대기': rep['대기']['count'], '진행중': rep['진행중']['count'],
                                '보류': rep['보류']['count'], '제안함': len(rep['제안함'])},
               'active_workers': workers[:8], 'recent_done_1h': recent, 'nvidia_health': nv,
               'expired_accounts': ah_exp, 'cooldown_accounts': ah_cd}
        try:
            _za2_p = os.path.expanduser('~/.hermes/state/zero_auto2_metrics.json')
            if os.path.isfile(_za2_p):
                _za2 = json.load(open(_za2_p, encoding='utf-8'))
                if isinstance(_za2, dict):
                    for _k in ('tokens_1h', 'tokens_24h', 'empty_agent_24h', 'top_caller',
                               'mapping_drift_count'):
                        if _k in _za2:
                            out[_k] = _za2[_k]
        except Exception as _silent_e:
            print("[silent-io] scripts/queue_health.py:218 %r" % (_silent_e,), file=sys.stderr)
        blob = json.dumps(out, ensure_ascii=False, separators=(',', ':'))
        d = os.path.dirname(out_path)
        fd, tmp = tempfile.mkstemp(dir=d, prefix='.상태요약_', suffix='.tmp')
        with os.fdopen(fd, 'w', encoding='utf-8') as f:
            f.write(blob)
        os.replace(tmp, out_path)
        return len(blob.encode('utf-8'))
    except Exception:
        return 0

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--root', default='/home/fred9303/.hermes/local_queue/백로그_큐')
    ap.add_argument('--json', action='store_true')
    a = ap.parse_args()
    R = a.root
    # 261220-1311: 없는 큐를 0건 건강보고로 성공위장하지 않는다
    if not os.path.isdir(os.path.join(R, '대기')):
        print('큐 건강검진 실패: 대기 폴더가 없어요:', R, file=sys.stderr)
        return 1

    rep = collections.OrderedDict()
    # AA061 숫자 정본: 모든 숫자는 이 기준 시각·세는 범위로만 읽는다.
    # 완료 맨위 314 vs 하위 포함 903처럼 범위 없는 숫자가 섞이는 것을 막는다.
    rep['기준'] = {
        '시각': datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).isoformat(timespec='seconds'),
        '세는범위': '대기·보류·제안함은 맨위 *.md, 진행중은 담당자 하위 포함, 완료는 프로젝트 하위 포함',
    }

    # 대기
    wait = sorted(glob.glob(os.path.join(R, '대기', '*.md')))
    load = collections.Counter()
    tier_missing, quoted, frozen, old = [], [], [], []
    for p in wait:
        t = open(p, encoding='utf-8', errors='replace').read()
        d = fm(t)
        name = os.path.basename(p)
        load[norm_owner(d.get('owner', '?'))] += 1
        if not d.get('tier'):
            tier_missing.append(name)
        raw = re.search(r'^owner:\s*(.+)$', t, re.M)
        if raw and raw.group(1).strip().startswith('"'):
            quoted.append(name)
        qr = int(re.sub(r'\D', '', str(d.get('quick_rejects', '0')) or '0') or 0)
        if qr >= 2:
            frozen.append((name, qr))
        m = age_min(d.get('created'))
        if m and m > 360:
            old.append((name, m // 60))
    rep['대기'] = {
        'count': len(wait),
        'per_owner': dict(load.most_common()),
        'tier_없음': len(tier_missing),
        'owner_따옴표': len(quoted),
        '얼어붙음(빠른거절2회이상)': frozen,
        '6시간 넘은 대기': sorted(old, key=lambda x: -x[1]),
    }

    # 진행중 나이
    stale = []
    files = collections.defaultdict(list)
    for p in _iter_doing(R):
        t = open(p, encoding='utf-8', errors='replace').read()
        d = fm(t)
        # 2026-12-13 피클4: 30분 규칙의 '붙잡힌 시간'은 **마지막 활동 이후**로 잰다.
        # 예전엔 생성 시각(taken_at/created)을 써서 방금 잡은 티켓이 15시간 붙잡힌 것처럼 보였고,
        # 파일 시각으로 세면 답이 또 달랐다(관제 5건 vs 직접 세기 2건). 이제 두 기준 중
        # 더 최근 것을 활동 시각으로 본다 — touch 로 진행을 남기면 시계가 되감긴다.
        acts = []
        for key in ('claimed_at', 'taken_at', 'touched_at', 'created'):
            mins = age_min(d.get(key))
            if mins is not None:
                acts.append(mins)
        try:
            acts.append(int((time.time() - os.path.getmtime(p)) / 60))
        except OSError:
            pass
        age = min(acts) if acts else None
        who = _lane_of(p, R) or _holder_quick(t) or 'any'
        stale.append({'f': os.path.basename(p), 'who': who, '분': age})
        for f in re.findall(r'[\w./-]+\.(?:html|py|js|json|md|sh)\b', t):
            files[os.path.basename(f)].append(who)
    # 261221-BETTER1C: 회수 요청(ask) 뒤 15분 넘게 진행중에 그대로인 티켓(읽기 전용 지표)
    _now_ts = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).timestamp()
    _late = []
    for p in glob.glob(os.path.join(R, '진행중', '**', '*.md'), recursive=True):
        t = open(p, encoding='utf-8', errors='replace').read()
        d = fm(t)
        _ask = (d.get('reclaim_asked_at') or '').strip().strip('"')
        if not _ask:
            continue
        try:
            dt = datetime.datetime.fromisoformat(_ask.replace('Z', '+00:00'))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=datetime.timezone(datetime.timedelta(hours=9)))
            mins = int((_now_ts - dt.timestamp()) // 60)
        except Exception:
            continue
        if mins >= 15:
            _late.append({'f': os.path.basename(p), 'who': _lane_of(p, R) or _holder_quick(t) or 'any', '분': mins})
    rep['진행중'] = {
        'count': len(stale),
        '회수_지연': sorted(_late, key=lambda x: -x['분']),
        '30분 초과': [x for x in stale if x['분'] and x['분'] > 30],
        '파일_충돌': {k: sorted(set(v)) for k, v in files.items() if len(set(v)) > 1},
    }

    # 보류 사유
    no_reason = []
    for p in glob.glob(os.path.join(R, '보류', '**', '*.md'), recursive=True):
        t = open(p, encoding='utf-8', errors='replace').read()
        if not re.search(r'^(why|사유|보류사유|reason):', t, re.M):
            no_reason.append(os.path.basename(p))
    rep['보류'] = {'count': len(glob.glob(os.path.join(R, '보류', '**', '*.md'), recursive=True)), '사유없음': no_reason}

    # AA063: 대기 단계에서 같은 파일을 둘이 선언 → 대표에 합치기 제안
    rep['대기_파일_예약'] = _wait_file_reservations(R)
    rep['제안함'] = [os.path.basename(p) for p in sorted(glob.glob(os.path.join(R, '제안함', '*.md')))]
    rep['완료'] = {'count': len(glob.glob(os.path.join(R, '완료', '**', '*.md'), recursive=True))}
    # 261221-STAT1: 1장 상태요약 원자 갱신(새 데몬 없음, 실패해도 건강검진은 계속)
    try:
        _n = write_one_page_summary(R, rep)
        if _n > 1024:
            print('· 상태요약 1장이 1KB를 넘어요: %d bytes' % _n, file=sys.stderr)
    except Exception:
        pass

    # 실시간 밀기(레디스) 적체 — queue_push.py 가 비춘 것만 읽는다
    rep['밀기'] = dispatch_report()

    if a.json:
        print(json.dumps(rep, ensure_ascii=False, indent=1))
        return
    print('== 큐 건강검진 ==')
    print(f"기준 {rep['기준']['시각']} · {rep['기준']['세는범위']}")
    w = rep['대기']
    print(f"대기 {w['count']}건 / 진행중 {rep['진행중']['count']}건 / 보류 {rep['보류']['count']}건 / 제안함 {len(rep['제안함'])}건 / 완료 {rep['완료']['count']}건")
    print('· 오너별 대기:', ', '.join(f'{k} {v}' for k, v in w['per_owner'].items()))
    print(f"· tier 비어 있음 {w['tier_없음']}건 · owner 따옴표 {w['owner_따옴표']}건")
    for n, q in w['얼어붙음(빠른거절2회이상)']:
        print(f"  - 얼어붙음: {n} (빠른거절 {q}회)")
    for n, h in w['6시간 넘은 대기']:
        print(f"  - 오래됨: {n} ({h}시간)")
    for x in rep['진행중'].get('회수_지연', []):
        print(f"  - 회수 지연(요청 뒤 15분 초과): {x['f']} ({x['who']}, {x['분']}분)")
    for x in rep['진행중']['30분 초과']:
        print(f"  - 진행중 30분 초과: {x['f']} ({x['who']}, {x['분']}분)")
    for k, v in rep['진행중']['파일_충돌'].items():
        print(f"  - 파일 충돌: {k} → {', '.join(v)}")
    for n in rep['보류']['사유없음']:
        print(f"  - 보류 사유 없음: {n}")
    _wr = rep.get('대기_파일_예약') or {}
    if _wr:
        print(f"· 대기 파일 예약 충돌(합치기 제안): {len(_wr)}건")
        for _f, _ids in sorted(_wr.items()):
            print(f"  - 합치기 제안: {_f} → {', '.join(_ids)} (대표 {_ids[0]} 에 합치기)")

    d = rep.get('밀기') or {}
    if d.get('상태'):
        print(f"· 실시간 밀기: {d['상태']} (건너뜀)")
    else:
        qs = d.get('밀기_적체') or {}
        tail = (' (' + ', '.join(f'{k} {v}' for k, v in qs.items()) + ')') if qs else ''
        print(f"· 실시간 밀기: 대기 {d.get('대기_비춤', 0)}건 비춤 · "
              f"안 가져간 밀기 {d.get('적체_합계', 0)}건{tail} · 마지막 밀기 {d.get('마지막_밀기', '-')}"
              + (f" · 오래돼 버린 밀기 {d['묵은_밀기_버림']}건" if d.get('묵은_밀기_버림') else ""))
        for who, n in sorted(qs.items(), key=lambda x: -x[1]):
            if n >= 10:
                print(f"  - 밀기 적체: {who} 에 {n}건 (일꾼이 listen 을 안 붙였을 수 있음)")

if __name__ == '__main__':
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
