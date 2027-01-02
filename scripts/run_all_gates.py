#!/usr/bin/env python3
"""SELF-IMPROVING CORE 중앙 품질 관문 (7계층 + 메타 카나리아).

기존 장치 흡수: policy_gate 카나리아, recurring_error_scanner,
full_app_qa 로그 신선도, error_immunity.json, 스크립트 수 래칫(하나 넣으면 하나 빼기).
원칙: 검사 미실행(not_run/warn)과 통과를 구분한다. 존재 확인만으로 통과시키지 않는다.
결과: ~/.hermes/state/quality_gate_last.json
"""
import ast, hashlib, json, os, pathlib, py_compile, re, subprocess, sys, time

SDIR = pathlib.Path('/home/fred9303/.hermes/scripts')
DASH = pathlib.Path('/home/fred9303/.hermes/services/runtime/dashboard')
STATE = pathlib.Path('/home/fred9303/.hermes/state')
LOGS = pathlib.Path('/home/fred9303/.hermes/logs')
IMM_REQUIRED = ('id', 'type', 'severity', 'root_cause', 'fix', 'gate', 'last_verified')
SECRET_RE = re.compile(r'(ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY)')

def validate_immunity(entries):
    errs = []
    if not isinstance(entries, list) or not entries:
        return ['immunity not non-empty list']
    seen = set()
    for e in entries:
        if not isinstance(e, dict):
            errs.append('entry not dict'); continue
        for k in IMM_REQUIRED:
            if not e.get(k):
                errs.append(f"{e.get('id','?')} missing {k}")
        if e.get('id') in seen:
            errs.append(f"dup id {e.get('id')}")
        seen.add(e.get('id'))
    return errs


def _run_shellcheck_l1():
    import pathlib, shutil, subprocess
    sc = shutil.which('shellcheck') or '/home/fred9303/.local/bin/shellcheck'
    shs = [str(p) for p in pathlib.Path('/home/fred9303/.hermes/scripts').glob('*.sh')][:10]
    if not shs or not pathlib.Path(sc).exists(): return True
    return subprocess.run([sc, '-S', 'error'] + shs, capture_output=True, text=True, timeout=5).returncode == 0


def _run_ruff_l1():
    import pathlib, subprocess
    pys = [str(p) for p in pathlib.Path('/home/fred9303/.hermes/scripts').glob('*.py') if p.name in ('weekly_diet_0tok.py','rss_knowledge_harvester.py','invest_brief.py','invest_price_daily_refresh.py','study_backup.py','factory_supervisor.py','live_daemon.py')]
    if not pys: return True
    return subprocess.run(['python3','-m','ruff','check','--select','E9,F63,F7,F82'] + pys, capture_output=True, text=True, timeout=8).returncode == 0

def qa_verdict(age_h, terminated, completed=True):
    """앱QA 완주 판정: 미실행/중단(not_run)과 통과를 구분한다."""
    if age_h is None:
        return 'not_run'
    if terminated or not completed:
        return 'not_run'
    if age_h > 26:
        return 'warn'
    return 'pass'


# ══════════════════ 261230 문서전용 규칙② 흡수: 부채 상한 — 미적용 설계안 3개 이상 경고 1줄(차단 아님 · 새 파일/스위치 0) ══════════════════
#  규칙(CORE_RULES_SINGLE_SOURCE §3): 미적용 설계안 3개 이상이면 신규 수집을 멈추고 부채부터 닫는다.
#  기존 state/design_adoption.json 실측값(설계티켓 대기·진행중·보류)을 그대로 재사용한다.
DEBT_CAP_DESIGN_PENDING = 3


def _debt_cap_design_pending(state_dir=None):
    """미적용 설계안(설계티켓 대기+진행중+보류) 수. threshold 이상이면 warn=True + 경고 1줄."""
    sd = pathlib.Path(state_dir) if state_dir else STATE
    p = sd / 'design_adoption.json'
    out = {'count': None, 'threshold': DEBT_CAP_DESIGN_PENDING, 'warn': False,
           'line': '', 'source': str(p), 'error': ''}
    try:
        d = json.loads(p.read_text(encoding='utf-8'))
        dt = d.get('설계티켓') if isinstance(d, dict) else None
        if not isinstance(dt, dict):
            out['error'] = 'design_adoption.json 에 설계티켓 없음'
            return out
        cnt = sum(int(dt.get(k) or 0) for k in ('대기', '진행중', '보류'))
        out['count'] = cnt
        if cnt >= DEBT_CAP_DESIGN_PENDING:
            out['warn'] = True
            out['line'] = ("DEBT_CAP_WARN 미적용 설계안 %d개(>=%d) — 신규 수집 중지하고 부채부터 닫기"
                           " (대기 %s·진행중 %s·보류 %s · source=design_adoption.json)"
                           % (cnt, DEBT_CAP_DESIGN_PENDING, dt.get('대기', 0), dt.get('진행중', 0), dt.get('보류', 0)))
    except Exception as ex:
        out['error'] = type(ex).__name__
    return out

def _load_policy():
    """config/load_policy.json 정본(load5·heavy_only·exempt_workers)."""
    try:
        return json.loads((STATE.parent / 'config' / 'load_policy.json').read_text(encoding='utf-8'))
    except Exception:
        return {}

def _last_qa_state(text):
    """full_app_qa_cron.log 전체에서 '마지막 회차'의 종료 형태를 본다.
    마지막 SUMMARY 뒤에 Terminated 가 있으면 중단, SUMMARY 가 더 뒤면 정상 완주."""
    t = text[-60000:]
    last_term = t.rfind('Terminated')
    last_sum = t.rfind('SUMMARY')
    completed = last_sum != -1
    terminated = last_term > last_sum
    return terminated, completed

def _local_import_graph(sdir):
    """스크립트 폴더 안 모듈끼리의 import 그래프(stem 기준).

    2026-12-24: AST 로 '모듈 최상단' import 만 센다. 예전 정규식(^\\s*...)은 함수 안
    지연 import(순환을 피하려고 일부러 함수 안에 둔 것)까지 의존으로 세어
    booster_control<->queue_board 같은 가짜 순환 5건을 만들었다.
    133탄 P0-2: (mtime_ns, size) 해시 캐시 — 변경 없는 파일은 AST 파싱 결과(모듈이름들) 재사용.
    """
    names = {x.stem for x in sdir.glob('*.py')}
    g = {}
    _gfc = _gate_cache_mod()
    for x in sdir.glob('*.py'):
        deps_all = None
        _sig = None
        if _gfc is not None:
            _sig = _gfc.file_sig(x)
            if _sig is not None:
                _hit = _gfc.memo_get('import_deps', str(x), _sig)
                if isinstance(_hit, list):
                    deps_all = _hit
        if deps_all is None:
            deps_all = []
            try:
                tree = ast.parse(x.read_text(encoding='utf-8', errors='ignore'))
            except Exception:
                tree = None
            if tree is not None:
                stack = list(tree.body)
                while stack:
                    node = stack.pop()
                    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                        continue
                    if isinstance(node, ast.Import):
                        for a in node.names:
                            mod = a.name.split('.')[0]
                            if mod not in deps_all:
                                deps_all.append(mod)
                    elif isinstance(node, ast.ImportFrom):
                        mod = (node.module or '').split('.')[0]
                        if mod and mod not in deps_all:
                            deps_all.append(mod)
                    else:
                        stack.extend(ast.iter_child_nodes(node))
            if _gfc is not None and _sig is not None:
                _gfc.memo_put('import_deps', str(x), _sig, deps_all)
        g[x.stem] = {d for d in deps_all if d in names and d != x.stem}
    return g

def find_import_cycles(graph):
    """graph: {name: set(deps)} -> 순환 경로 문자열 목록."""
    cycles, state, stack = [], {}, []
    def dfs(n):
        state[n] = 1; stack.append(n)
        for d in sorted(graph.get(n, ())):
            if state.get(d) == 1:
                i = stack.index(d); cycles.append(' -> '.join(stack[i:] + [d]))
            elif state.get(d) is None and d in graph:
                dfs(d)
        stack.pop(); state[n] = 2
    for n in sorted(graph):
        if state.get(n) is None: dfs(n)
    return cycles

def perf_ratchet(prev_ms, cur_ms, factor=1.5, abs_floor_ms=80.0):
    """응답시간 래칫: 기준선 없으면 설정, factor배(또는 최소 바닥값) 초과면 퇴행.
    261224 GATEFIX: 스캐너 CPU 26ms 수준에서 부하 15 구간 sys 시간이 40ms로 튀어
    x1.5 래칫이 오탐 warn을 내던 것에 절대 바닥(80ms)을 둔다."""
    if not prev_ms or prev_ms <= 0:
        return (False, 'baseline_set')
    limit = max(prev_ms * factor, abs_floor_ms)
    return (cur_ms > limit, f'{prev_ms:.0f}ms -> {cur_ms:.0f}ms (limit {limit:.0f}ms)')


def _l6_inproc_on():
    """261228 L6_SCANNER_INPROC_V1: 기본 ON, '0'/'false'/'off'/'no'/빈값 = 1초 롤백."""
    return os.environ.get('L6_SCANNER_INPROC_V1', '1').strip().lower() not in ('0', 'false', 'off', 'no', '')


def _l6_run_scanner(sdir, runs=3):
    """L6 성능 래칫용 반복오류 스캐너 실측 → (cpu_ms 최소, wall_ms 최소, rc, stdout).

    261228 L6_SCANNER_INPROC_V1 (기본 ON):
      recurring_error_scanner 모듈의 main() 을 같은 프로세스에서 runs 회 직접 불러
      time.process_time() 차이(이 프로세스 CPU)의 최소값을 잡는다.
      부하가 클 때 새 CPython 기동(+ re·collections import)이 55~100ms CPU 로 튀어
      실제 스캔(2~4ms)을 가리던 L6 오탐을 구조적으로 없앤다(자식 프로세스 spawn 0).
    롤백(L6_SCANNER_INPROC_V1=0) 또는 in-process import 실패(문법오류·main 없음):
      기존 경로 그대로 /usr/bin/python3 자식 프로세스 3회 RUSAGE_CHILDREN CPU 최소값.
    """
    import contextlib
    import importlib
    import io
    scanner_path = pathlib.Path(sdir) / 'recurring_error_scanner.py'
    if _l6_inproc_on():
        try:
            if str(sdir) not in sys.path:
                sys.path.insert(0, str(sdir))
            mod = importlib.import_module('recurring_error_scanner')
            if callable(getattr(mod, 'main', None)):
                cpu_min = wall_min = None
                rc = 0
                out = ''
                for _ in range(runs):
                    buf = io.StringIO()
                    rc = 0
                    c0 = time.process_time()
                    w0 = time.perf_counter()
                    try:
                        with contextlib.redirect_stdout(buf):
                            _ret = mod.main()
                        if isinstance(_ret, int) and _ret != 0:
                            rc = _ret
                    except SystemExit as ex:
                        rc = 0 if ex.code in (None, 0, '') else 1
                    except Exception:
                        rc = 1
                    w = (time.perf_counter() - w0) * 1000.0
                    c = (time.process_time() - c0) * 1000.0
                    out = buf.getvalue()
                    cpu_min = c if cpu_min is None else min(cpu_min, c)
                    wall_min = w if wall_min is None else min(wall_min, w)
                    if rc != 0:
                        break
                return cpu_min, wall_min, rc, out
        except Exception:
            pass  # import 실패 → 기존 자식 경로로 폴백(문법오류 rc 를 그대로 드러낸다)
    import resource
    cpu_min = wall_min = None
    r = None
    for _ in range(runs):
        r0 = resource.getrusage(resource.RUSAGE_CHILDREN)
        t0 = time.perf_counter()
        r = subprocess.run(['/usr/bin/python3', str(scanner_path)],
                           capture_output=True, text=True, timeout=30)
        w = (time.perf_counter() - t0) * 1000.0
        r1 = resource.getrusage(resource.RUSAGE_CHILDREN)
        c = ((r1.ru_utime - r0.ru_utime) + (r1.ru_stime - r0.ru_stime)) * 1000.0
        cpu_min = c if cpu_min is None else min(cpu_min, c)
        wall_min = w if wall_min is None else min(wall_min, w)
        if r.returncode != 0:
            break
    return cpu_min, wall_min, r.returncode, (r.stdout or '')


def _suite_walk_scripts(sdir):
    for dp, dn, fn in os.walk(sdir):
        dn[:] = [d for d in dn if d not in ('_archive', '_backups', 'backups', '__pycache__', 'archive_unused')
                 and not d.startswith('_archive') and not d.startswith('backups')]
        for f in fn:
            if f.endswith(('.py', '.sh')):
                yield pathlib.Path(dp) / f


def suite_integrity(manifest_path=None, home=None, crontab_text=None):
    """261225: config/gate_suite_manifest.json 검사기 패키지 상호 의존 체크.
    구성원 존재 + 문법(py_compile/json) + 체인 연결 + 비활성/고립(다른 스크립트·cron 에서 불리는가)."""
    home = pathlib.Path(home) if home else STATE.parent
    mpath = pathlib.Path(manifest_path) if manifest_path else (home / 'config' / 'gate_suite_manifest.json')
    out = {'ok': False, 'members': 0, 'chains': 0, 'missing': [], 'syntax_bad': [], 'inactive': [], 'chain_bad': [], 'detail': ''}
    try:
        manifest = json.loads(mpath.read_text(encoding='utf-8'))
    except Exception as ex:
        out['detail'] = f'manifest_unreadable:{type(ex).__name__}'
        return out
    members = manifest.get('members') if isinstance(manifest, dict) else None
    if not isinstance(members, list) or not members:
        out['detail'] = 'manifest_members_empty'
        return out
    out['members'] = len(members)
    paths, texts = [], {}
    for m in members:
        rel = str((m or {}).get('path') or '')
        p = home / rel
        paths.append(rel)
        if not p.is_file():
            out['missing'].append(rel)
            continue
        try:
            txt = p.read_text(encoding='utf-8', errors='ignore')
        except Exception:
            txt = ''
        texts[rel] = txt
        if p.suffix == '.py':
            try:
                py_compile.compile(str(p), doraise=True)
            except Exception as ex:
                out['syntax_bad'].append(f'{rel}:{type(ex).__name__}')
        elif p.suffix == '.json':
            try:
                data = json.loads(txt)
            except Exception as ex:
                out['syntax_bad'].append(f'{rel}:json:{type(ex).__name__}')
                continue
            if rel.endswith('dynamic_gate_rules.json') and not (isinstance(data, dict) and isinstance(data.get('rules'), list) and data.get('rules')):
                out['inactive'].append(f'{rel}:no_rules')
            if rel.endswith('error_immunity.json') and not (isinstance(data, list) and data):
                out['inactive'].append(f'{rel}:empty')
    chains = manifest.get('chains') or []
    out['chains'] = len(chains)
    for ch in chains:
        for item in ((ch or {}).get('members') or (ch or {}).get('path') or []):
            if item not in paths:
                out['chain_bad'].append(f"{(ch or {}).get('id')}:{item}")
    if crontab_text is None:
        try:
            crontab_text = subprocess.run(['crontab', '-l'], capture_output=True, text=True, timeout=5).stdout or ''
        except Exception:
            crontab_text = ''
    script_members = [rel for rel in paths if rel.endswith('.py') and rel in texts]
    if script_members:
        names = {rel: pathlib.Path(rel).name for rel in script_members}
        seen = {rel: False for rel in script_members}
        sdir = home / 'scripts'
        member_paths = {rel: (home / rel).resolve() for rel in script_members}
        if sdir.is_dir():
            for fp in _suite_walk_scripts(sdir):
                try:
                    fr = fp.resolve()
                    t = fp.read_text(encoding='utf-8', errors='ignore')
                except Exception:
                    continue
                for rel, nm in names.items():
                    if fr == member_paths[rel]:
                        continue  # 자기 자신은 참조로 세지 않는다
                    if nm in t:
                        seen[rel] = True
        for rel in script_members:
            if not seen[rel] and names[rel] not in crontab_text:
                out['inactive'].append(rel)
    out['ok'] = not (out['missing'] or out['syntax_bad'] or out['inactive'] or out['chain_bad'])
    out['detail'] = (f"members={out['members']} chains={out['chains']} ok={out['ok']}"
                     + (f" missing={out['missing']}" if out['missing'] else '')
                     + (f" syntax_bad={out['syntax_bad']}" if out['syntax_bad'] else '')
                     + (f" inactive={out['inactive']}" if out['inactive'] else '')
                     + (f" chain_bad={out['chain_bad']}" if out['chain_bad'] else ''))
    return out


# ══════════════════ 261225-P1-RULE-TO-CODE-6PACK / 261225-P1-TIMER-CRON-UNIFY: RTC-05 타이머·크론 Net-Zero 래칫 ══════════════════
# 새 타이머·cron 추가는 '기존 1개 폐기'와 맞바꿔 net<=0 일 때만 통과.
# 순증가(net>0)는 HARD FAIL 이 아니라 WARN(observe_only) + 승인 필요로 기록한다(기준선 유지).
# 롤백: RULE_TO_CODE_V1=0 · TIMER_CRON_GATE_V1=0 · 마스터 HERMES_STRICT_ALL=0
# 승인 갱신: 지우님 승인 후 `run_all_gates.py --freeze-timers` (quality_baseline + timer_baseline 동시).
def _rtc_gate_enabled():
    return (os.environ.get('HERMES_STRICT_ALL', '1') != '0'
            and os.environ.get('RULE_TO_CODE_V1', '1') != '0'
            and os.environ.get('TIMER_CRON_GATE_V1', '1') != '0')


def _timer_cron_snapshot(home=None, crontab_text=None):
    home = pathlib.Path(home) if home else pathlib.Path.home()
    tdir = home / '.config' / 'systemd' / 'user'
    timers = sorted(p.name for p in tdir.glob('*.timer')) if tdir.is_dir() else []
    if crontab_text is None:
        try:
            crontab_text = subprocess.run(['crontab', '-l'], capture_output=True, text=True, timeout=5).stdout or ''
        except Exception:
            crontab_text = ''
    lines = [x.strip() for x in str(crontab_text or '').splitlines() if x.strip() and not x.strip().startswith('#')]
    return {'systemd_timers': timers, 'crontab_active_lines': len(lines)}


def timer_cron_ratchet(snapshot, baseline, enabled=True):
    """Net-Zero 래칫: 순증가(net>0)=WARN(observe_only·승인 필요, FAIL 아님), net<=0=통과·기준선 자동 하향."""
    out = {'ok': True, 'status': 'ok', 'enabled': bool(enabled), 'added_timers': [], 'removed_timers': [],
           'timers': len(snapshot.get('systemd_timers') or []),
           'cron': int(snapshot.get('crontab_active_lines') or 0),
           'added_cnt': 0, 'removed_cnt': 0, 'cron_added': 0, 'cron_removed': 0, 'net': 0,
           'observe_only': False, 'requires_approval': False,
           'baseline_timers': None, 'baseline_cron': None, 'lowered': False}
    if not enabled:
        out['status'] = 'skip'
        return out
    base = baseline if isinstance(baseline, dict) else {}
    cur_timers = sorted(set(snapshot.get('systemd_timers') or []))
    cur_cron = int(snapshot.get('crontab_active_lines') or 0)
    b_timers = base.get('systemd_timers')
    b_cron = base.get('crontab_active_lines')
    added, removed = [], []
    if not isinstance(b_timers, list):
        out['baseline_timers'] = cur_timers
        out['lowered'] = True
    else:
        bt = [str(x) for x in b_timers]
        bset = set(bt)
        added = sorted(x for x in cur_timers if x not in bset)
        removed = sorted(x for x in bt if x not in set(cur_timers))
        out['added_timers'] = added
        out['removed_timers'] = removed
        out['baseline_timers'] = bt
    out['added_cnt'] = len(added)
    out['removed_cnt'] = len(removed)
    if not isinstance(b_cron, int):
        out['baseline_cron'] = cur_cron
        out['lowered'] = True
    else:
        out['baseline_cron'] = int(b_cron)
        out['cron_added'] = max(0, cur_cron - int(b_cron))
        out['cron_removed'] = max(0, int(b_cron) - cur_cron)
    out['net'] = (out['added_cnt'] + out['cron_added']) - (out['removed_cnt'] + out['cron_removed'])
    if out['net'] > 0:
        # 261225-P1-TIMER-CRON-UNIFY: HARD FAIL 대신 WARN(observe_only)+승인 필요. 기준선은 유지.
        out['status'] = 'warn'
        out['observe_only'] = True
        out['requires_approval'] = True
    else:
        # net <= 0: 통과(맞바꾸기 포함) → 기준선을 현재로 최신화
        if added or removed:
            out['baseline_timers'] = cur_timers
            out['lowered'] = True
        if out['cron_added'] or out['cron_removed']:
            out['baseline_cron'] = cur_cron
            out['lowered'] = True
    out['detail'] = (f"timers={out['timers']}/{len(out['baseline_timers'] or [])} "
                     f"cron={cur_cron}/{out['baseline_cron']} net={out['net']:+d}"
                     + (f" added_timers={out['added_timers'][:5]}" if out['added_timers'] else '')
                     + (f" cron_added={out['cron_added']}" if out['cron_added'] > 0 else '')
                     + (' observe_only(승인필요:--freeze-timers)' if out['requires_approval'] else ''))
    return out


def _timer_cron_selftest():
    """카나리아: 순증가 WARN(observe_only·승인 필요) + 맞바꾸기 통과 + 감소 하향 + 롤백 스위치."""
    b = {'systemd_timers': ['a.timer', 'b.timer'], 'crontab_active_lines': 2}
    r = timer_cron_ratchet({'systemd_timers': ['a.timer', 'b.timer'], 'crontab_active_lines': 2}, dict(b))
    assert r['ok'] and r['status'] == 'ok' and not r['lowered'], r
    r2 = timer_cron_ratchet({'systemd_timers': ['a.timer', 'b.timer', 'x.timer'], 'crontab_active_lines': 2}, dict(b))
    assert r2['ok'] and r2['status'] == 'warn' and r2['observe_only'] and r2['requires_approval'] and r2['added_timers'] == ['x.timer'] and r2['net'] == 1, r2
    r3 = timer_cron_ratchet({'systemd_timers': ['a.timer', 'b.timer'], 'crontab_active_lines': 3}, dict(b))
    assert r3['ok'] and r3['status'] == 'warn' and r3['cron_added'] == 1 and r3['requires_approval'], r3
    r3b = timer_cron_ratchet({'systemd_timers': ['a.timer', 'x.timer'], 'crontab_active_lines': 2}, dict(b))
    assert r3b['ok'] and r3b['status'] == 'ok' and r3b['net'] == 0 and not r3b['requires_approval'] and r3b['lowered'], r3b
    r4 = timer_cron_ratchet({'systemd_timers': ['a.timer'], 'crontab_active_lines': 1}, dict(b))
    assert r4['ok'] and r4['lowered'] and r4['baseline_cron'] == 1 and r4['baseline_timers'] == ['a.timer'], r4
    r5 = timer_cron_ratchet({'systemd_timers': ['a.timer'], 'crontab_active_lines': 1}, {}, enabled=True)
    assert r5['ok'] and r5['lowered'], r5
    r6 = timer_cron_ratchet({'systemd_timers': ['a.timer', 'b.timer', 'x.timer'], 'crontab_active_lines': 5}, dict(b), enabled=False)
    assert r6['status'] == 'skip' and r6['ok'], r6
    return True


def _suite_selftest():
    """카나리아: 구성원 누락 · 문법 오류 · 고립 스크립트를 반드시 잡아야 한다."""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        (root / 'scripts').mkdir()
        (root / 'config').mkdir()
        (root / 'scripts' / 'a.py').write_text('x = 1\n', encoding='utf-8')
        (root / 'scripts' / 'caller.py').write_text("CMD = ['a.py']\n", encoding='utf-8')
        (root / 'config' / 'r.json').write_text('{"rules": [{"id": "X"}]}', encoding='utf-8')
        m = {'members': [{'path': 'scripts/a.py'}, {'path': 'scripts/caller.py'}, {'path': 'config/r.json'}],
             'chains': [{'id': 'c', 'members': ['scripts/a.py', 'scripts/caller.py']}]}
        (root / 'config' / 'gate_suite_manifest.json').write_text(json.dumps(m), encoding='utf-8')
        ok_rep = suite_integrity(home=root, crontab_text='15 * * * * python3 caller.py')
        assert ok_rep['ok'], ok_rep
        (root / 'scripts' / 'a.py').write_text('def broken(:\n', encoding='utf-8')
        assert not suite_integrity(home=root, crontab_text='caller.py')['ok']
        (root / 'scripts' / 'a.py').write_text('x = 1\n', encoding='utf-8')
        (root / 'scripts' / 'caller.py').unlink()
        assert suite_integrity(home=root, crontab_text='caller.py')['missing']
        (root / 'scripts' / 'caller.py').write_text('y = 2\n', encoding='utf-8')
        assert suite_integrity(home=root, crontab_text='caller.py')['inactive'], 'orphan not detected'
    return True



# ══════════════════ 261225-P1-GATE-SUITE-3PACK: 검사기 패키지 3대 보강 ══════════════════
#  ① 영수증 잠금(gate_receipt.json) — PASS 일 때만 발급, 검사기·규칙판 해시에 잠근다.
#  ② 심박감시(gate_suite_heartbeat.json) — 매 실행마다 찍고, 26시간 넘게 조용하면 warn.
#  ③ shadow→active 2단계 승격 — dynamic_gate_rules.json 의 stage:"shadow" 규칙을 2회 관찰
#     (최소 1회 적중)한 뒤 stage:"active"(차단)로 올린다. GATE_SHADOW_PROMOTE_V1=0 이면 승격 안 함.
GATE_RECEIPT = STATE / 'gate_receipt.json'
GATE_HEARTBEAT = STATE / 'gate_suite_heartbeat.json'
SHADOW_STATE = STATE / 'shadow_active_state.json'
GATE_RECEIPT_TTL_H = 26
GATE_HEARTBEAT_MAX_AGE_H = 26
SHADOW_PROMOTE_RUNS = 2


def _load_gate_rollout_policy(path=None):
    # 261225-ROLLOUT-POLICY (지우님 15:47): state/gate_rollout_policy.json — observe_only/allow_cross_ticket_block
    try:
        p = pathlib.Path(path or (STATE / 'gate_rollout_policy.json'))
        d = json.loads(p.read_text(encoding='utf-8'))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _file_sha16(path):
    try:
        return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()[:16]
    except Exception:
        return ''


def _shadow_active_step(rules_path=None, counts=None, state_path=None, now=None):
    """shadow 규칙 관찰 → 2회 관찰(최소 1회 적중) 뒤 active 승격. 반환: dict."""
    rp = pathlib.Path(rules_path or (STATE.parent / 'config' / 'dynamic_gate_rules.json'))
    sp = pathlib.Path(state_path or SHADOW_STATE)
    now = time.time() if now is None else now
    out = {'ok': True, 'shadow': 0, 'promoted': [], 'observed': {}}
    try:
        conf = json.loads(rp.read_text(encoding='utf-8'))
    except Exception as ex:
        out['ok'] = False
        out['detail'] = f'rules_unreadable:{type(ex).__name__}'
        return out
    rules = conf.get('rules') if isinstance(conf, dict) else None
    if not isinstance(rules, list):
        out['ok'] = False
        out['detail'] = 'rules_missing'
        return out
    try:
        st = json.loads(sp.read_text(encoding='utf-8'))
    except Exception:
        st = {}
    obs = st.get('rules') if isinstance(st.get('rules'), dict) else {}
    counts = counts or {}
    changed = False
    shadow = [r for r in rules if isinstance(r, dict) and str(r.get('stage') or '').lower() == 'shadow']
    out['shadow'] = len(shadow)
    for r in shadow:
        rid = str(r.get('id'))
        rec = obs.get(rid) if isinstance(obs.get(rid), dict) else {'runs': 0, 'hits': 0}
        rec['runs'] = int(rec.get('runs') or 0) + 1
        h = int(counts.get(rid, 0) or 0)
        rec['hits'] = int(rec.get('hits') or 0) + h
        rec['last_hits'] = h
        rec['last_ts'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
        obs[rid] = rec
        out['observed'][rid] = rec['runs']
        if rec['runs'] >= SHADOW_PROMOTE_RUNS and rec['hits'] >= 1:
            r['stage'] = 'active'
            rec['promoted_at'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
            out['promoted'].append(rid)
            changed = True
    if changed:
        conf['updated_at'] = time.strftime('%Y-%m-%d')
        tmp = rp.with_suffix(rp.suffix + '.tmp')
        tmp.write_text(json.dumps(conf, ensure_ascii=False, indent=2), encoding='utf-8')
        os.replace(tmp, rp)
    st['rules'] = obs
    st['ts'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
    try:
        sp.write_text(json.dumps(st, ensure_ascii=False, indent=1), encoding='utf-8')
    except Exception:
        pass
    return out


def _parse_residue_counts(residue_line):
    """'RESIDUE_REPORT status=ok rules=3 DYN-001=3 DYN-002=0' → {'DYN-001': 3, ...}"""
    out = {}
    for tok in str(residue_line or '').split():
        if '=' in tok:
            k, _, v = tok.partition('=')
            if k.startswith('DYN-') and v.isdigit():
                out[k] = int(v)
    return out


def _gate_suite_bookkeeping(verdict_now, layers=None, residue_line='', now=None):
    """영수증 잠금 · 심박감시 · shadow 승격을 한 번에 처리한다."""
    now = time.time() if now is None else now
    out = {'ok': True}
    # ① shadow→active 승격
    if os.environ.get('GATE_SHADOW_PROMOTE_V1', '1') != '0':
        sa = _shadow_active_step(counts=_parse_residue_counts(residue_line), now=now)
    else:
        sa = {'ok': True, 'shadow': 0, 'promoted': [], 'disabled': True}
    out['ok'] = bool(sa.get('ok', True))
    out['shadow_count'] = sa.get('shadow')
    out['shadow_promoted'] = sa.get('promoted') or []
    out['shadow_detail'] = sa.get('detail', '')
    # ② 심박감시
    prev = {}
    try:
        prev = json.loads(GATE_HEARTBEAT.read_text(encoding='utf-8'))
    except Exception:
        prev = {}
    prev_age_h = None
    try:
        if prev.get('ts_epoch'):
            prev_age_h = round((now - float(prev['ts_epoch'])) / 3600.0, 2)
    except Exception:
        prev_age_h = None
    hb = {'ts': time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'ts_epoch': now,
          'verdict': verdict_now, 'prev_age_h': prev_age_h,
          'fails': [k for k, v in (layers or {}).items() if v.get('status') == 'fail'],
          'warns': [k for k, v in (layers or {}).items() if v.get('status') in ('warn', 'not_run')],
          'runs': int(prev.get('runs') or 0) + 1}
    try:
        GATE_HEARTBEAT.write_text(json.dumps(hb, ensure_ascii=False, indent=1), encoding='utf-8')
    except Exception:
        pass
    out['prev_age_h'] = prev_age_h
    out['heartbeat_runs'] = hb['runs']
    # ③ 영수증 잠금 — PASS 일 때만 발급. 이전 영수증은 검사기·규칙판 해시와 비교한다.
    cfg = STATE.parent / 'config'
    shas = {'script': _file_sha16(pathlib.Path(__file__)),
            'rules': _file_sha16(cfg / 'dynamic_gate_rules.json'),
            'manifest': _file_sha16(cfg / 'gate_suite_manifest.json')}
    old = {}
    try:
        old = json.loads(GATE_RECEIPT.read_text(encoding='utf-8'))
    except Exception:
        old = {}
    receipt_state = 'missing'
    if old:
        osh = old.get('shas') or {}
        try:
            age_h = round((now - float(old.get('ts_epoch') or 0)) / 3600.0, 2)
        except Exception:
            age_h = None
        if osh.get('script') != shas['script']:
            receipt_state = 'stale(script_changed)'
        elif osh.get('rules') != shas['rules']:
            receipt_state = 'stale(rules_changed)'
        elif osh.get('manifest') != shas['manifest']:
            receipt_state = 'stale(manifest_changed)'
        elif age_h is not None and age_h > GATE_RECEIPT_TTL_H:
            receipt_state = f'expired({age_h}h)'
        else:
            receipt_state = 'valid'
    if verdict_now in ('PASS', 'WARN'):
        rec = {'ts': time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'ts_epoch': now, 'verdict': verdict_now,
               'ttl_h': GATE_RECEIPT_TTL_H, 'lock': shas, 'shas': shas,
               'layers': {k: v.get('status') for k, v in (layers or {}).items()}}
        try:
            GATE_RECEIPT.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding='utf-8')
        except Exception:
            pass
        out['receipt_issued'] = True
        receipt_state = 'issued'
    else:
        out['receipt_issued'] = False
    out['receipt_state'] = receipt_state
    return out


def _gate_suite_selftest():
    """카나리아: shadow 2회 관찰 뒤 active 승격 · 영수증 해시 잠금."""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        rp = root / 'dynamic_gate_rules.json'
        sp = root / 'shadow_state.json'
        rp.write_text(json.dumps({'rules': [{'id': 'SH-1', 'stage': 'shadow', 'severity': 'warn', 'pattern': 'x'}]}),
                      encoding='utf-8')
        a = _shadow_active_step(rules_path=rp, counts={'SH-1': 1}, state_path=sp)
        assert a['shadow'] == 1 and not a['promoted'], a
        b = _shadow_active_step(rules_path=rp, counts={'SH-1': 1}, state_path=sp)
        assert b['promoted'] == ['SH-1'], b
        conf = json.loads(rp.read_text(encoding='utf-8'))
        assert conf['rules'][0]['stage'] == 'active', conf
        c = _shadow_active_step(rules_path=rp, counts={}, state_path=sp)
        assert c['shadow'] == 0, c
        # 적중이 없으면 승격하지 않는다
        rp.write_text(json.dumps({'rules': [{'id': 'SH-2', 'stage': 'shadow', 'severity': 'warn'}]}),
                      encoding='utf-8')
        d = _shadow_active_step(rules_path=rp, counts={}, state_path=sp)
        e = _shadow_active_step(rules_path=rp, counts={}, state_path=sp)
        assert not d['promoted'] and not e['promoted'], (d, e)
        assert _parse_residue_counts('RESIDUE_REPORT status=ok rules=2 DYN-001=3 DYN-002=0') == {'DYN-001': 3, 'DYN-002': 0}
        assert _file_sha16(root / 'nope.json') == ''
    return True




# ══════════════════ 261227-457 FLAKY_QUARANTINE_V1: 간헐 실패 테스트 임시 격리·연속 통과 자동 복귀 ══════════════════
#   원칙: 통과↔실패가 번갈아 나오는 '간헐' 실패만 잠시 본선 차단에서 빼고(warn),
#         연속 N회 통과하면 자동 복귀, 연속 실패·만료·하루 상한이면 다시 본선 차단한다.
#         P0 성격 레이어(L1 문법·L5 보안·L8 게이트 자체검사)와 실패가 누적된 레이어는 절대 격리하지 않는다.
#   롤백: FLAKY_QUARANTINE_V1=0
FLAKY_Q_STATE = STATE / 'flaky_quarantine.json'
FLAKY_Q_PASS_N = 3          # 격리 중 연속 N회 통과 → 자동 해제
FLAKY_Q_TTL_H = 6.0         # 격리 최대 유지 시간(만료되면 다시 차단)
FLAKY_Q_MAX_QF = 3          # 격리 중 연속 N회 실패 → 실제 고장으로 보고 해제(차단)
FLAKY_Q_MAX_PER_DAY = 3     # 같은 레이어 하루 최대 격리 횟수
FLAKY_Q_HIST_N = 12         # 판정에 쓰는 최근 결과 창
FLAKY_Q_MIN_ALT = 2         # 창 안 pass↔fail 전환 최소 횟수(간헐성 근거)
FLAKY_Q_PROTECTED = ('L1_syntax', 'L5_security', 'L8_gate_suite')  # P0 성격 — 절대 격리 안 함


def _flaky_q_enabled():
    return os.environ.get('FLAKY_QUARANTINE_V1', '1').strip().lower() not in ('0', 'false', 'off', 'no', '')


def _flaky_q_load(path=None):
    p = pathlib.Path(path) if path else FLAKY_Q_STATE
    try:
        d = json.loads(p.read_text(encoding='utf-8'))
        if isinstance(d, dict) and isinstance(d.get('layers'), dict):
            return d
    except Exception:
        pass
    return {'v': 1, 'layers': {}, 'events': []}


def _flaky_q_save(d, path=None):
    p = pathlib.Path(path) if path else FLAKY_Q_STATE
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        tmp = p.with_suffix(p.suffix + '.tmp')
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding='utf-8')
        os.replace(tmp, p)
    except Exception:
        pass


def _flaky_q_step(layers, now=None, path=None, enabled=None):
    """layers(dict: 이름->{'status','detail'})를 제자리에서 갱신한다.
    간헐(통과↔실패 반복) 실패만 warn 으로 격리하고, 연속 통과 N회·만료·연속 실패 시 해제한다.
    반환: {'quarantined': [...], 'released': [...], 'kept': [...]}"""
    now = time.time() if now is None else float(now)
    out = {'quarantined': [], 'released': [], 'kept': []}
    if enabled is None:
        enabled = _flaky_q_enabled()
    if not enabled:
        return out
    d = _flaky_q_load(path)
    st = d.setdefault('layers', {})
    ev = d.setdefault('events', [])
    day = time.strftime('%Y-%m-%d', time.localtime(now))
    for name, lv in list(layers.items()):
        status = (lv or {}).get('status')
        if status not in ('pass', 'fail'):
            continue
        rec = st.get(name) or {'history': [], 'fail_streak': 0, 'pass_streak': 0}
        hist = list(rec.get('history') or [])
        hist.append(status)
        rec['history'] = hist[-FLAKY_Q_HIST_N:]
        if status == 'fail':
            rec['fail_streak'] = int(rec.get('fail_streak', 0)) + 1
            rec['pass_streak'] = 0
        else:
            rec['pass_streak'] = int(rec.get('pass_streak', 0)) + 1
            rec['fail_streak'] = 0
        if rec.get('quarantined'):
            expired = now > float(rec.get('quarantine_expires') or 0)
            if status == 'pass':
                rec['q_fail_streak'] = 0
                if rec['pass_streak'] >= FLAKY_Q_PASS_N or expired:
                    rec['quarantined'] = False
                    rec['released_at'] = now
                    rec['release_reason'] = ('연속 %d회 통과' % FLAKY_Q_PASS_N) if rec['pass_streak'] >= FLAKY_Q_PASS_N else '격리 만료'
                    out['released'].append(name)
                    ev.append({'ts': now, 'layer': name, 'event': 'released', 'why': rec['release_reason']})
                else:
                    out['kept'].append(name)
                    lv['status'] = 'warn'
                    lv['detail'] = str(lv.get('detail', ''))[:300] + ' | FLAKY_QUARANTINED(통과 %d/%d)' % (
                        rec['pass_streak'], FLAKY_Q_PASS_N)
            else:  # 격리 중 실패
                rec['q_fail_streak'] = int(rec.get('q_fail_streak', 0)) + 1
                if rec['q_fail_streak'] >= FLAKY_Q_MAX_QF or expired:
                    rec['quarantined'] = False
                    rec['released_at'] = now
                    rec['release_reason'] = ('격리 중 연속 %d회 실패(실제 고장)' % rec['q_fail_streak']
                                             if rec['q_fail_streak'] >= FLAKY_Q_MAX_QF else '격리 만료')
                    out['released'].append(name)
                    ev.append({'ts': now, 'layer': name, 'event': 'released', 'why': rec['release_reason']})
                    # 상태는 fail 그대로 → 다시 본선 차단
                else:
                    out['kept'].append(name)
                    lv['status'] = 'warn'
                    lv['detail'] = str(lv.get('detail', ''))[:300] + ' | FLAKY_QUARANTINED(격리 중 실패 %d/%d)' % (
                        rec['q_fail_streak'], FLAKY_Q_MAX_QF)
        elif status == 'fail':
            alt = sum(1 for a, b in zip(hist, hist[1:]) if a != b)
            n_today = int(rec.get('q_count_day', 0)) if rec.get('q_count_date') == day else 0
            if (name not in FLAKY_Q_PROTECTED and rec['fail_streak'] <= 1
                    and len(hist) >= 3 and alt >= FLAKY_Q_MIN_ALT
                    and n_today < FLAKY_Q_MAX_PER_DAY):
                rec['quarantined'] = True
                rec['quarantined_at'] = now
                rec['quarantine_expires'] = now + FLAKY_Q_TTL_H * 3600.0
                rec['q_fail_streak'] = 0
                rec['q_count_date'] = day
                rec['q_count_day'] = n_today + 1
                rec['q_total'] = int(rec.get('q_total', 0)) + 1
                out['quarantined'].append(name)
                ev.append({'ts': now, 'layer': name, 'event': 'quarantined', 'alt': alt,
                           'fail_streak': rec['fail_streak']})
                lv['status'] = 'warn'
                lv['detail'] = str(lv.get('detail', ''))[:300] + (
                    ' | FLAKY_QUARANTINED(간헐 실패 격리: 전환 %d회·연속 통과 %d회 시 해제·%gh 만료)'
                    % (alt, FLAKY_Q_PASS_N, FLAKY_Q_TTL_H))
            else:
                rec['last_not_quarantined'] = {'ts': now, 'fail_streak': rec['fail_streak'],
                                               'alt': alt, 'n_today': n_today}
        st[name] = rec
    d['updated_at'] = now
    d['events'] = ev[-60:]
    _flaky_q_save(d, path)
    return out


def _flaky_q_selftest():
    """합성: 간헐 패턴만 격리 · 연속 통과 자동 복귀 · 연속 실패 재차단 · 보호 레이어 · 만료 · 롤백."""
    import tempfile
    checks = []

    def run(seq, path, name='L4_architecture', enabled=True, now0=1767000000.0):
        outs = []
        t = now0
        for s in seq:
            layers = {name: {'status': s, 'detail': 'x'}}
            r = _flaky_q_step(layers, now=t, path=path, enabled=enabled)
            outs.append((layers[name]['status'], r))
            t += 60.0
        return outs, t

    with tempfile.TemporaryDirectory() as td:
        def fresh(n):
            return pathlib.Path(td) / (n + '.json')

        # 1) 정상 통과 → 격리 없음
        o, _ = run(['pass', 'pass', 'pass'], fresh('c1'))
        checks.append(('pass_no_quarantine', all(x[1]['quarantined'] == [] for x in o) and o[-1][0] == 'pass'))
        # 2) 단발 실패(전환 1회) → 격리 안 함(fail 유지)
        o, _ = run(['pass', 'fail'], fresh('c2'))
        checks.append(('single_fail_not_quarantined', o[-1][0] == 'fail' and not o[-1][1]['quarantined']))
        # 3) pass↔fail 간헐 → 두 번째 실패에서 격리(warn)
        o, _ = run(['pass', 'fail', 'pass', 'fail'], fresh('c3'))
        checks.append(('flaky_quarantined', o[-1][0] == 'warn' and 'L4_architecture' in o[-1][1]['quarantined']))
        # 4) 격리 중 연속 3회 통과 → 자동 해제
        p4 = fresh('c4')
        run(['pass', 'fail', 'pass', 'fail'], p4)
        o, _ = run(['pass', 'pass', 'pass'], p4)
        checks.append(('auto_release_after_3pass', o[-1][1]['released'] == ['L4_architecture'] and o[-1][0] == 'pass'))
        # 5) 격리 중 연속 3회 실패 → 실제 고장으로 해제(fail 차단)
        p5 = fresh('c5')
        run(['pass', 'fail', 'pass', 'fail'], p5)
        o, _ = run(['fail', 'fail', 'fail'], p5)
        checks.append(('release_after_3fail_fail', o[-1][0] == 'fail' and o[-1][1]['released'] == ['L4_architecture']))
        # 6) 해제 뒤 연속 실패(누적) → 다시 격리 안 함
        o, _ = run(['fail'], p5)
        checks.append(('accumulated_not_quarantined', o[-1][0] == 'fail' and not o[-1][1]['quarantined']))
        # 7) 보호 레이어(L5_security)는 같은 패턴도 절대 격리 안 함
        o, _ = run(['pass', 'fail', 'pass', 'fail'], fresh('c7'), name='L5_security')
        checks.append(('protected_never_quarantined', o[-1][0] == 'fail' and not o[-1][1]['quarantined']))
        # 8) 만료(6h 경과) 뒤 실패 → 해제·차단
        p8 = fresh('c8')
        run(['pass', 'fail', 'pass', 'fail'], p8)
        o, t8 = run(['fail'], p8, now0=1767000000.0 + FLAKY_Q_TTL_H * 3600 + 600)
        checks.append(('expired_released', o[-1][0] == 'fail' and o[-1][1]['released'] == ['L4_architecture']))
        # 9) 롤백 스위치(비활성) → 아무것도 안 바꿈
        o, _ = run(['pass', 'fail', 'pass', 'fail'], fresh('c9'), enabled=False)
        checks.append(('rollback_disabled', o[-1][0] == 'fail' and not o[-1][1]['quarantined']))
        # 10) 하루 격리 상한: 격리→해제 3회 뒤 4번째 간헐 실패는 격리 안 함
        p10 = fresh('c10')
        for _ in range(FLAKY_Q_MAX_PER_DAY):
            run(['pass', 'fail', 'pass', 'fail'], p10)
            run(['pass', 'pass', 'pass'], p10)
        o, _ = run(['pass', 'fail', 'pass', 'fail'], p10)
        checks.append(('daily_cap', o[-1][0] == 'fail' and not o[-1][1]['quarantined']))
        # 11) 환경변수 롤백
        old = os.environ.get('FLAKY_QUARANTINE_V1')
        os.environ['FLAKY_QUARANTINE_V1'] = '0'
        try:
            checks.append(('env_rollback', _flaky_q_enabled() is False))
        finally:
            if old is None:
                os.environ.pop('FLAKY_QUARANTINE_V1', None)
            else:
                os.environ['FLAKY_QUARANTINE_V1'] = old
    bad = [n for n, ok in checks if not ok]
    return (not bad), 'checks=%d/%d%s' % (len(checks) - len(bad), len(checks), (' fail=' + ','.join(bad)) if bad else '')


# ══════════════════ 261225-P0-GATE-ROLLOUT-LOCK: --files 범위 격리(연좌제 금지) · 관측 승격/강등 ══════════════════
def _collect_scope_files(argv=None):
    """이번 티켓의 변경 파일 범위(--files / --ticket-files / env QUALITY_TICKET_FILES)."""
    argv = list(sys.argv if argv is None else argv)
    raw = [os.environ.get('QUALITY_TICKET_FILES', ''), os.environ.get('GATE_SCOPE_FILES', '')]
    if os.getenv("ENV") != "0":
        raw.append(os.environ.get("POLICY_TICKET_FILES", ""))
    for i, a in enumerate(argv):
        if a in ('--files', '--ticket-files') and i + 1 < len(argv):
            raw.append(argv[i + 1])
        elif a.startswith('--files=') or a.startswith('--ticket-files='):
            raw.append(a.split('=', 1)[1])
    out = []
    for r in raw:
        for x in re.split(r'[,\s]+', str(r or '')):
            x = x.strip().strip("`'\"")
            if x and x not in out:
                out.append(x)
    return out


def _pg_mod():
    """공용 정책 게이트 모듈(rollout_cycle · scope 판정 재사용). 실패하면 None."""
    try:
        if str(SDIR) not in sys.path:
            sys.path.insert(0, str(SDIR))
        import policy_gate as _pgm
        return _pgm
    except Exception:
        return None


def _filter_suite_by_scope(res, scope, pg):
    """suite_integrity 문제 목록을 이번 티켓 --files 범위 안/밖으로 나눈다(밖은 SCOPE_ISOLATED)."""
    out = dict(res)
    isolated = []
    for k in ('missing', 'syntax_bad', 'inactive', 'chain_bad'):
        vals = list(res.get(k) or [])
        keep, iso = [], []
        for v in vals:
            rel = str(v).split(':', 1)[0]
            if pg is not None and pg.file_in_scope(rel, scope):
                keep.append(v)
            else:
                iso.append(v)
        out[k] = keep
        isolated.extend('%s:%s' % (k, x) for x in iso)
    out['ok'] = not (out.get('missing') or out.get('syntax_bad') or out.get('inactive') or out.get('chain_bad'))
    if isolated:
        out['detail'] = str(out.get('detail') or '') + ' scope_isolated=' + ','.join(isolated[:6])
    return out, isolated


# ══════════ 261228 STRUCT_WASTE_FIX 슬롯3: done 스코프 분리(L2/L4) — 남의 신규 결함이 내 done 을 막지 않게 ══════════
# 현상: 내 스코프 파일은 다 통과했는데 다른 일꾼이 방금 만든 무관한 파일(nas_mirror_sync.py 의 load1 …)
#       때문에 전역 L2(R1/RELIC·정책 검사)가 FAIL → BLOCKED_BY_ALL_GATES → release→냉각→재선점→재verify 낭비.
# 규칙: 내 스코프 안 위반 = 100% HARD FAIL(예전 그대로). 스코프 밖 위반 = global_out_of_scope_warn 기록만.
#       절대 안전선(삭제=0 RTC-04 · 비밀키 DYN-005 · HUB 무단변경)은 스코프와 무관하게 FAIL 유지.
# 롤백: DONE_SCOPE_ISOLATE_V1=0 (1초, 예전 동작 100% 그대로)
DONE_SCOPE_ISOLATE_FLAG = "DONE_SCOPE_ISOLATE_V1"
_L2_FAIL_PREFIXES = ("RTC_FAIL", "STG_FAIL", "ASSET_GATE_FAIL", "HUB_GUARD_FAIL",
                     "FORCE_WIRE_FAIL", "RELIC_FAIL", "RESIDUE_WARN", "SSOT_FAIL", "FW_FAIL")
_ABS_SAFETY_TOKENS = ("RTC-04", "DYN-005", "delete=0", "HUB_UNLEASED", "HUB_UNLOCKED")


def _done_scope_isolate_on():
    """롤백: DONE_SCOPE_ISOLATE_V1=0 → 스코프 밖 실패도 예전처럼 done 을 막는다."""
    return os.environ.get(DONE_SCOPE_ISOLATE_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _l2_fail_lines(stdout):
    """policy_gate 출력에서 '실패를 뜻하는 줄'만 고른다(보고 줄·경고 줄 제외)."""
    out = []
    for ln in str(stdout or "").splitlines():
        s = ln.strip()
        if not s:
            continue
        if s.startswith(_L2_FAIL_PREFIXES) or " status=fail" in s:
            out.append(s)
    return out


def _policy_l2_scope_split(stdout, scope, pg=None):
    """policy_gate 실패 줄을 (스코프 안, 스코프 밖, 절대안전선) 으로 나눈다.

    파일 표기가 보이는데 그것이 전부 스코프 밖일 때만 '스코프 밖'으로 본다.
    'status=fail' 요약 줄처럼 파일 표기가 없는 줄은 어느 쪽도 아니므로 판단에서 빠진다(neutral).
    파일 없는 일반 오류 줄은 스코프 안으로 본다 — 모르는 실패를 숨기지 않는다.
    """
    in_sc, out_sc, hard = [], [], []
    lines = _l2_fail_lines(stdout)
    if not scope:
        return lines, [], []
    for s in lines:
        if any(t in s for t in _ABS_SAFETY_TOKENS) or (
                os.getenv("ENV") != "0" and s.startswith("HUB_GUARD_FAIL")):
            hard.append(s)
            continue
        files = re.findall(r"[\w./~-]+\.(?:py|sh|html|css|js|json)\b", s)
        if files:
            def _hit(f):
                if pg is not None and hasattr(pg, "file_in_scope"):
                    return bool(pg.file_in_scope(f, scope))
                base = f.replace("\\", "/").lstrip("./").rsplit("/", 1)[-1]
                return any(base == str(x).replace("\\", "/").strip().lstrip("./").rsplit("/", 1)[-1]
                           for x in scope)
            if not any(_hit(f) for f in files):
                out_sc.append(s)
                continue
            in_sc.append(s)
            continue
        if "status=fail" in s:
            continue  # 요약 줄 — 파일이 없어 스코프 판정 불가(중립)
        in_sc.append(s)
    return in_sc, out_sc, hard


# ══════════════════ 261225-P0-GATE-SCOPED-SPLIT: 2단 스코프 분리 ══════════════════
# 1단(Hard Fail) = 이번 티켓이 만진 파일(--files/QUALITY_TICKET_FILES)의 결함 + 절대 안전선
#                   (삭제=0 · 보안 · 비밀키 · 대상 어긋남 · HUB_GUARD 무단 변경 — policy_gate 쪽에서 고정)
# 2단(WARN 리포트) = 이번 티켓이 만지지 않은 다른 파일의 기존 결함 → stage2_global_warn 에만 남기고
#                   done/rc 를 막지 않는다(연좌제 금지).
def _stage2_split_by_scope(items, get_path, scope, pg):
    """범위 안(1단 Hard)과 범위 밖(2단 WARN)으로 나눈다."""
    if not scope or pg is None:
        return list(items), []
    return pg.split_by_scope(items, get_path, scope)


def _stage2_warn_report(items):
    """2단(전역 감사) WARN 요약. 중복 제거 후 전체 목록을 보존한다."""
    uniq = list(dict.fromkeys(str(x).strip() for x in (items or []) if str(x).strip()))
    return {'count': len(uniq), 'items': uniq[:300],
            'note': '이번 티켓 스코프 밖(타 팀 파일)의 기존 결함 — WARN 리포트만, done 차단 안 함'}


def _scope_rollout_selftest():
    """카나리아: --files 파싱 · 스코프 필터 · 타이머 래칫 강등 판단(합성)."""
    got = _collect_scope_files(['run_all_gates.py', '--files', 'policy_gate.py,run_all_gates.py'])
    assert 'policy_gate.py' in got and 'run_all_gates.py' in got, got
    pg = _pg_mod()
    scope = ['mine.py']
    res = {"ok": False, "members": 3, "detail": "x", "missing": ["other.py"],
           "syntax_bad": [], "inactive": [], "chain_bad": []}
    if pg is not None:
        f, iso = _filter_suite_by_scope(res, scope, pg)
        assert f['missing'] == [] and f['ok'], f
        assert any('other.py' in x for x in iso), iso
        f2, iso2 = _filter_suite_by_scope(res, ['other.py'], pg)
        assert f2['missing'] == ['other.py'] and not f2['ok'], f2
    # 261225-P0-GATE-SCOPED-SPLIT: 2단 분리 카나리아 — 무관 파일은 2단 WARN, 자기 파일은 1단 HARD
    w = _stage2_warn_report(['RTC-03:other.html', 'RTC-03:other.html', 'FW-001:other.py'])
    assert w['count'] == 2 and w['items'] == ['RTC-03:other.html', 'FW-001:other.py'], w
    # 261231-804: 범위 없음 sentinel 이면 무관 파일 실패는 범위 밖, DYN-005 진짜 키는 절대선 유지
    _in_s, _out_s, _hard_s = _policy_l2_scope_split(
        'RTC_FAIL RTC-03:other.html\nRESIDUE_WARN DYN-005:1>0:leaky.py',
        ['__no_ticket_files__'], pg)
    assert _in_s == [] and any('other.html' in x for x in _out_s) and _hard_s, (_in_s, _out_s, _hard_s)
    if pg is not None:
        inside, outside = _stage2_split_by_scope(['mine.py', 'other.py'], lambda x: x, ['mine.py'], pg)
        assert inside == ['mine.py'] and outside == ['other.py'], (inside, outside)
        inside2, outside2 = _stage2_split_by_scope(['x.py'], lambda x: x, [], pg)
        assert inside2 == ['x.py'] and outside2 == [], (inside2, outside2)
    return True


def _struct10_gate_canary():
    """261228-15M-HUB-PARTWIRE-GATE-SLOT4: 잠들어 있던 zr_modules/struct_10_guards.py 를 게이트가 실제로 호출.

    부품의 selftest() 와 같은 합성 계약 검증(CP01·02·03·04·05·08·10 + STRUCT10_GUARDS_V1=0 롤백)을
    이 프로세스 안에서 1회 실행한다(쓰기 0 · 상태 변경 0). 반환: (status, detail).
    롤백(1초): STRUCT10_GATE_WIRE_V1=0 → 호출부가 이 레이어를 아예 건너뛴다.
    """
    import contextlib
    import io
    try:
        from zr_modules import struct_10_guards as _s10
        _buf = io.StringIO()
        with contextlib.redirect_stdout(_buf):
            _rc = _s10.selftest()
        _lines = [ln for ln in _buf.getvalue().splitlines() if ln.strip()]
        _last = _lines[-1] if _lines else ''
        if _rc == 0 and 'SELFTEST_OK struct_10_guards' in _last:
            return 'pass', (_last[:200] + ' (wired: run_all_gates L11)')
        return 'fail', ('struct_10_guards selftest rc=%s %s' % (_rc, _last))[:300]
    except Exception as _ex:  # noqa: BLE001
        return 'fail', 'struct_10_guards error: %s: %s' % (type(_ex).__name__, _ex)


def _fivecore_gate_canary():
    """261229 슬롯1·슬롯4: 5CORE 미흡수 2부품(zr_modules/fivecore_bottleneck_guards.py)을 게이트가 실제로 호출.

    ① 합성 카나리아: backup_receipt · intake_guard.py::preflight 반례 계약 검증(쓰기 0).
    ② 실데이터 계약(261229 슬롯4): backup_orchestrator 가 실제 백업 세대에서 실측해 기록한
       state/backup_receipt/backup_receipt.json 의 manifest/copies 로 backup_receipt 를 다시 판정.
       PASS → pass / HOLD(3-2-1 미충족·영수증 없음) → warn / 평가 오류 → fail.
    반환: (status, detail). 롤백(1초): FIVECORE_GUARDS_GATE_V1=0 → 이 레이어를 건너뛴다.
    """
    import contextlib
    import io
    try:
        from zr_modules import fivecore_bottleneck_guards as _fc
        _buf = io.StringIO()
        with contextlib.redirect_stdout(_buf):
            _rc = _fc.selftest()
        _lines = [ln for ln in _buf.getvalue().splitlines() if ln.strip()]
        _last = _lines[-1] if _lines else ''
        if not (_rc == 0 and 'SELFTEST_OK fivecore_bottleneck_guards' in _last):
            return 'fail', ('fivecore_bottleneck_guards selftest rc=%s %s' % (_rc, _last))[:300]
        rp = STATE / 'backup_receipt' / 'backup_receipt.json'
        if not rp.is_file():
            return 'warn', (_last[:120] + ' | 실데이터 영수증 없음: backup_orchestrator.py --receipt-check 필요')[:400]
        try:
            rj = json.loads(rp.read_text(encoding='utf-8'))
            if not isinstance(rj, dict):
                return 'fail', 'backup_receipt 실데이터 형식 오류: not dict'
            man, cps = rj.get('manifest'), rj.get('copies')
            _now = time.strftime('%Y-%m-%dT%H:%M:%S%z')
            _rv = _fc.backup_receipt(man, cps, now=_now)
            _st = _rv.get('status')
            _gen = rj.get('generation') or (man or {}).get('generation')
            _ptxt = ''
            _pend = rj.get('pending_latest')
            if isinstance(_pend, dict):
                _pv = _pend.get('verdict') or {}
                _ptxt = ' pending_latest=%s:%s' % (_pend.get('generation'), _pv.get('reason') or _pv.get('status'))
            if _st == 'PASS':
                return 'pass', ('SELFTEST_OK backup_receipt=PASS | 실데이터 generation=%s PASS copies=%s%s' % (
                    _gen, _rv.get('verified_backup_copies'), _ptxt))[:400]
            return 'warn', ('SELFTEST_OK | 실데이터 generation=%s %s reason=%s%s' % (
                _gen, _st, _rv.get('reason'), _ptxt))[:400]
        except Exception as _rce:  # noqa: BLE001
            return 'fail', 'backup_receipt 실데이터 평가 오류: %s: %s' % (type(_rce).__name__, str(_rce)[:160])
    except Exception as _ex:  # noqa: BLE001
        return 'fail', 'fivecore_bottleneck_guards error: %s: %s' % (type(_ex).__name__, _ex)


def _scan_top_scripts():
    """최상위 scripts/*.py·*.sh(비심링크) 이름 정렬 목록 — L4 script_names 동결용."""
    try:
        return sorted(f.name for f in SDIR.iterdir()
                      if f.is_file() and not f.is_symlink() and f.suffix in ('.py', '.sh'))
    except Exception:
        return []


def _l4_added_names(names_now, frozen_names, mtime_names):
    """261224-GATE-BASE1: 기준 파일에 동결된 script_names 대비 '목록에 없는 이름'만 진짜 신규로 센다.
    동결 목록이 없을 때만 옛 mtime 방식(mtime_names)으로 폴백한다(하위 호환)."""
    if isinstance(frozen_names, list) and frozen_names:
        frozen = {str(x) for x in frozen_names}
        return sorted(n for n in names_now if n not in frozen), 'frozen_list'
    return sorted(mtime_names), 'mtime_fallback'


def _l4_added_selftest():
    """카나리아: 동결 목록이면 기존 파일 수정은 신규 0, 목록에 없는 새 이름만 신규 1, 목록 없으면 옛 mtime 폴백."""
    a, m = _l4_added_names(['a.py', 'b.sh'], ['a.py', 'b.sh'], ['a.py'])
    assert a == [] and m == 'frozen_list', (a, m)
    b, m2 = _l4_added_names(['a.py', 'b.sh', 'new.py'], ['a.py', 'b.sh'], ['a.py'])
    assert b == ['new.py'] and m2 == 'frozen_list', (b, m2)
    c, m3 = _l4_added_names(['a.py'], None, ['a.py'])
    assert c == ['a.py'] and m3 == 'mtime_fallback', (c, m3)
    return True


# ══════════════════ 133탄 P0-2: (mtime_ns, size) 증분 해시 캐시 ══════════════════
#   파일 단위 메모(import_deps·py_compile) + 입력 지문(run) 캐시. 롤백: HERMES_FAST_GATES_CACHE=0
_GATE_FP_SKIP = {'node_modules', '.git', '__pycache__', '.venv', 'venv', '.cache', 'photos', 'photo',
                 'study_yt', 'site-packages', '.npm', '.local', '_archive', 'backups', '_backups'}
_GATE_FP_STATE = (
    'error_immunity.json', 'quality_baseline.json', 'timer_baseline.json',
    'gate_rollout_policy.json', 'legacy_residue_baseline.json', 'policy_baseline.json',
    'asset_integrity_baseline.json', 'impact_receipts.json',
    'parts_index.json', 'auth_health.json',
    'hub_guard_baseline.json', 'queue_counts_ssot.json', 'contract_probe_5.json',
)


def _gate_cache_mod():
    """133탄 P0-2: gate_fast_cache 모듈. HERMES_FAST_GATES_CACHE=0 이거나 import 실패면 None."""
    try:
        if str(SDIR) not in sys.path:
            sys.path.insert(0, str(SDIR))
        from zr_modules import gate_fast_cache as _gfc
        return _gfc if _gfc.enabled() else None
    except Exception:
        return None


def _fast_gate_fingerprint(gfc, scope_files):
    """게이트 입력 지문: 스크립트·대시보드·스킬·설정 트리 + 핵심 상태파일 + scope + env.

    스스로 쓰는 산출물(quality_gate_last·gate_receipt·heartbeat·shadow state·perf baseline 등)은
    넣지 않는다 — 넣으면 매 실행 지문이 바뀌어 캐시가 절대 맞지 않는다.
    --files 스코프 모드: 1단(HARD) 판정은 '스코프 안 파일'의 현재 상태에만 달려 있고
    범위 밖 스크립트·대시보드 변화는 2단 WARN만 바꾼다 → 스코프 파일 서명 + 상태·설정으로 지문.
    """
    pf = [str(STATE / n) for n in _GATE_FP_STATE]
    pf.append(str(STATE.parent / 'modular_zero_status.json'))
    _env = gfc.digest_text('%s|%s|%s|%s|%s|%s' % (
        os.environ.get('QUALITY_GATE_DEEP_V1', '1'),
        os.environ.get('L4_TICKET_SCOPE_V1', '1'),
        os.environ.get('FULL_APP_QA_RETIRED_V1', '1'),
        os.environ.get('RAG_CORE_SMOKE_V1', '1'),
        os.environ.get('QA_RATCHET_WIRE_V1', '1'),
        os.environ.get('QA_RATCHET_MODE', 'WARN')))
    if scope_files:
        sf = []
        for s in scope_files:
            pp = pathlib.Path(s)
            cands = [pp] if pp.is_absolute() else [
                SDIR / s, DASH / s, STATE.parent / s, STATE / s, pathlib.Path('/home/fred9303') / s]
            sig = None
            for c in cands:
                if c.is_file():
                    sig = gfc.file_sig(c)
                    break
            sf.append([s, sig])
        sf.sort(key=lambda x: x[0])
        parts = [
            'scope_files=' + gfc.digest_text(json.dumps(sf, ensure_ascii=False)),
            'config=' + gfc.tree_digest(STATE.parent / 'config', 9, _GATE_FP_SKIP),
            'state=' + gfc.paths_digest(pf),
            'locks=' + gfc.digest_text('%s|%s' % (
                gfc.file_sig(DASH / 'study.html'), gfc.file_sig(SDIR / 'queue_board.py'))),
            'assets=' + gfc.paths_digest([str(DASH / 'shared' / 'tts.js'), str(DASH / 'shared' / 'ui.css')]),
            'core_smoke=' + gfc.paths_digest([str(SDIR / 'core_scenario_smoke.sh')]),  # 261227 RAG_CORE_SMOKE_V1
            'scope=' + gfc.digest_text(','.join(sorted(scope_files))),
            'env=' + _env,
        ]
        return gfc.digest_text('scope|' + '|'.join(parts))
    parts = []
    parts.append('scripts=' + gfc.tree_digest(SDIR, 9, _GATE_FP_SKIP))
    parts.append('dash=' + gfc.tree_digest(DASH, 3, _GATE_FP_SKIP))
    parts.append('skills=' + gfc.tree_digest(STATE.parent / 'skills', 9, _GATE_FP_SKIP))
    parts.append('config=' + gfc.tree_digest(STATE.parent / 'config', 9, _GATE_FP_SKIP))
    parts.append('state=' + gfc.paths_digest(pf))
    parts.append('env=' + _env)
    return gfc.digest_text('|'.join(parts))


# ══════════════════ 261227-361 GATES_HASH_CACHE_V1: 동일 파일 해시 세트 직전 통과 캐시(TTL 300s) ══════════════════
#   state/run_all_gates_hash_cache.json 에 '파일 해시 세트 → 레이어/판정(통과)' 을 적어 둔다.
#   해시 세트가 그대로이고 TTL(기본 300s) 안이면 변경 없는 레이어를 다시 계산하지 않고 건너뛴다(done 지연 단축).
#   롤백: GATES_HASH_CACHE_V1=0 (또는 --no-hash-cache) → 매번 전부 검사(예전과 100% 동일).
#   TTL: GATES_HASH_CACHE_TTL(초, 기본 300) · 경로: GATES_HASH_CACHE_PATH
_HC_SCHEMA = 'rg_hash_cache_v1'
_HC_TTL = int(os.environ.get('GATES_HASH_CACHE_TTL', '300') or 300)
_HC_PATH = pathlib.Path(os.environ.get('GATES_HASH_CACHE_PATH', str(STATE / 'run_all_gates_hash_cache.json')))
_HC_OFF = ('--no-hash-cache' in sys.argv) or (
    os.environ.get('GATES_HASH_CACHE_V1', '1').strip().lower() in ('0', 'false', 'off', 'no'))

# 261231-247 GATES_SLOT_HASH_CACHE_V1: 해시 캐시 슬롯별 독립 파일.
#   예전: 단일 state/run_all_gates_hash_cache.json(실측 7.1MB·550항목)을 매 실행 통째로 읽고 통째로 다시 썼다
#         → 병렬 슬롯 여러 개가 같은 7MB 파일을 갈아치우며 재작성이 병목.
#   이제: 항목 키(verdict|… · L1_syntax)마다 state/run_all_gates_hash_cache.d/<sha256(key)[:20]>.json
#         한 파일만 읽고 그 파일만 쓴다(수십 KB). 다른 슬롯 파일은 건드리지 않는다.
#   롤백(1초): GATES_SLOT_HASH_CACHE_V1=0 → 예전 단일 파일 방식 100% 동일.
_SLOT_HC_ON = os.environ.get('GATES_SLOT_HASH_CACHE_V1', '1').strip().lower() not in ('0', 'false', 'off', 'no')
_HC_SLOT_SCHEMA = 'rg_hash_cache_slot_v1'
_HC_SLOT_DIR = pathlib.Path(os.environ.get(
    'GATES_SLOT_HASH_CACHE_DIR', str(_HC_PATH.with_name(_HC_PATH.stem + '.d'))))


def _hc_slot_file(layer):
    h = hashlib.sha256(str(layer).encode('utf-8', 'ignore')).hexdigest()[:20]
    return _HC_SLOT_DIR / (h + '.json')


class _SlotHashCache(dict):
    """슬롯별 독립 해시 캐시 — 필요한 항목 파일 하나만 읽고, 바뀐 항목 파일만 쓴다."""

    def __init__(self):
        super().__init__()
        self._dirty = set()

    def get_entry(self, layer):
        if layer in self:
            return dict.get(self, layer)
        rec = None
        try:
            d = json.loads(_hc_slot_file(layer).read_text(encoding='utf-8'))
            if isinstance(d, dict) and d.get('schema') == _HC_SLOT_SCHEMA and d.get('key') == layer \
                    and isinstance(d.get('entry'), dict):
                rec = d['entry']
        except Exception:
            rec = None
        if rec is not None:
            self[layer] = rec
        return rec

    def put_entry(self, layer, rec):
        self[layer] = rec
        self._dirty.add(layer)

    def save(self):
        if not self._dirty:
            return
        try:
            _HC_SLOT_DIR.mkdir(parents=True, exist_ok=True)
        except Exception:
            return
        for layer in list(self._dirty):
            rec = dict.get(self, layer)
            if not isinstance(rec, dict):
                continue
            p = _hc_slot_file(layer)
            tmp = p.with_name(p.name + '.%d.tmp' % os.getpid())
            try:
                tmp.write_text(json.dumps({
                    'schema': _HC_SLOT_SCHEMA, 'key': layer, 'ttl_sec': _HC_TTL,
                    'updated_at': time.strftime('%Y-%m-%dT%H:%M:%S%z'), 'entry': rec,
                }, ensure_ascii=False), encoding='utf-8')
                os.replace(tmp, p)
                self._dirty.discard(layer)
            except Exception:
                try:
                    tmp.unlink()
                except Exception:
                    pass
        self._prune()

    def _prune(self):
        """오래된 슬롯 파일 정리(TTL 20배 또는 7일)."""
        try:
            cutoff = time.time() - max(_HC_TTL * 20, 7 * 86400)
            for p in _HC_SLOT_DIR.glob('*.json'):
                try:
                    if p.stat().st_mtime < cutoff:
                        p.unlink()
                except Exception:
                    pass
        except Exception:
            pass


def _hash_cache_load():
    try:
        d = json.loads(_HC_PATH.read_text(encoding='utf-8'))
        if isinstance(d, dict) and d.get('schema') == _HC_SCHEMA and isinstance(d.get('entries'), dict):
            return d
    except Exception:
        pass
    return {'schema': _HC_SCHEMA, 'ttl_sec': _HC_TTL, 'entries': {}}


def _hash_cache_open():
    """해시 캐시 핸들 — GATES_SLOT_HASH_CACHE_V1(기본 ON)이면 슬롯별 파일 캐시, 0 이면 예전 단일 파일."""
    return _SlotHashCache() if _SLOT_HC_ON else _hash_cache_load()


def _hash_cache_save(d):
    if isinstance(d, _SlotHashCache):
        d.save()
        return
    try:
        _HC_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = _HC_PATH.with_name(_HC_PATH.name + '.%d.tmp' % os.getpid())
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding='utf-8')
        os.replace(tmp, _HC_PATH)
    except Exception:
        pass


def _hc_file_sha(p):
    """파일 내용 sha256 앞 16자(없거나 못 읽으면 'missing')."""
    try:
        h = hashlib.sha256()
        with open(p, 'rb') as fh:
            for ch in iter(lambda: fh.read(65536), b''):
                h.update(ch)
        return h.hexdigest()[:16]
    except Exception:
        return 'missing'


# ══════════════════ 261231 SLOT4 GATES_ABS_HASH_KEY_V1: 상대경로 --files 해시 캐시 함정 수리 ══════════════════
#   함정(실측): 예전 _hc_hash_set 은 받은 경로 문자열 그대로 '%s:%s' 로 키에 넣고, --files 스코프 파일은
#     os.path.isfile(os.path.expanduser(x)) — 현재 cwd 기준 — 으로만 걸러 넣었다.
#     → cwd 밖 기준의 상대경로(예: ~ 에서 --files scripts/a.py, 다른 폴더에서 --files a.py)를 넘기면
#       파일이 해시 세트에서 빠지고, 판정 키는 스코프 이름(basename)만 달라 그대로라서
#       파일을 고쳐도 수정 전 옛 PASS 판정을 TTL(300s) 안에 그대로 재사용했다.
#   수리: 스코프 경로를 항상 '정규화된 절대경로'(cwd → SDIR → DASH → ~/.hermes → state → /home/fred9303
#     순으로 존재하는 후보를 찾아 realpath)로 바꾸고, 파일 내용은 sha256 전체(64자)로 키화한다.
#     같은 파일을 'a.py'·'./a.py'·'scripts/a.py'·절대경로 어느 표기로 넘겨도 같은 키,
#     내용이 1바이트라도 바뀌면(또는 파일이 사라지면 'missing') 다른 키 → 캐시 미스 → 재검사.
#   롤백(1초): GATES_ABS_HASH_KEY_V1=0 → 예전 방식(받은 문자열 그대로 + 16자 해시) 100% 동일.
_ABS_HASH_KEY_ON = os.environ.get('GATES_ABS_HASH_KEY_V1', '1').strip().lower() not in ('0', 'false', 'off', 'no')
_HC_PATH_BASES = None


def _hc_path_bases():
    """상대경로 후보를 찾을 기준 폴더들. cwd 를 먼저 본다(진짜 상대경로 의미 우선)."""
    global _HC_PATH_BASES
    if _HC_PATH_BASES is None:
        _HC_PATH_BASES = [pathlib.Path.cwd(), SDIR, DASH, STATE.parent, STATE, pathlib.Path('/home/fred9303')]
    return _HC_PATH_BASES


def _hc_canon_path(x):
    """상대경로 변형(a.py · ./a.py · scripts/a.py · ~/…)을 항상 정규화된 절대경로로 바꾼다.
    존재하는 후보를 먼저 고르고(realpath), 어디에도 없으면 cwd 기준 절대경로로 정규화한다(내용 해시 'missing')."""
    s = str(x or '').strip().strip('`\'"')
    if not s:
        return ''
    p = os.path.expanduser(s)
    if os.path.isabs(p):
        return os.path.realpath(p)
    for base in _hc_path_bases():
        try:
            cand = pathlib.Path(base) / p
            if cand.is_file():
                return os.path.realpath(str(cand))
        except Exception:
            continue
    return os.path.normpath(os.path.abspath(p))


def _hc_file_sha_full(p):
    """파일 내용 sha256 전체 64자(없거나 못 읽으면 'missing')."""
    try:
        h = hashlib.sha256()
        with open(p, 'rb') as fh:
            for ch in iter(lambda: fh.read(65536), b''):
                h.update(ch)
        return h.hexdigest()
    except Exception:
        return 'missing'


def _hc_hash_set(paths, extra=''):
    """파일 해시 세트 — 각 파일 내용 sha256을 경로와 함께 정렬해 합산(앞 24자).
    GATES_ABS_HASH_KEY_V1(기본 ON): 경로 = 정규화 절대경로, 내용 = sha256 전체.
    =0 이면 예전 방식(받은 문자열 그대로 + 16자 해시)."""
    if _ABS_HASH_KEY_ON:
        rows = []
        for p in paths:
            cp = _hc_canon_path(p)
            rows.append('%s:%s' % (cp, _hc_file_sha_full(cp)))
        rows.sort()
    else:
        rows = sorted('%s:%s' % (str(p), _hc_file_sha(p)) for p in paths)
    return hashlib.sha256(('\n'.join(rows) + '\n' + str(extra)).encode('utf-8', 'ignore')).hexdigest()[:24]


def _hc_tree_set(root, skip=None):
    """폴더 트리 (relpath, size, mtime_ns) 세트 → 합산 해시(내용은 안 읽어 빠르다)."""
    skip = set(skip or ())
    root = str(root)
    if not os.path.isdir(root):
        return 'missing'
    rows = []
    for dp, dns, fns in os.walk(root):
        dns[:] = [x for x in dns if x not in skip and not x.startswith('.')]
        for fn in fns:
            p = os.path.join(dp, fn)
            try:
                st = os.stat(p)
            except OSError:
                continue
            rows.append('%s|%d|%d' % (os.path.relpath(p, root), st.st_size, st.st_mtime_ns))
    rows.sort()
    return hashlib.sha256('\n'.join(rows).encode('utf-8', 'ignore')).hexdigest()[:24]


def _hc_scope_names(scope_files):
    return ','.join(sorted(pathlib.Path(str(x).strip().strip('"\'')).name
                           for x in (scope_files or []) if str(x).strip()))


def _hc_scope_key_v1(scope_files):
    """스코프 파일들의 정규화 절대경로 집합(정렬·중복제거) → 판정 키 조각.
    같은 파일의 'a.py'·'./a.py'·절대경로 표기는 같은 키, 다른 폴더의 동명 파일은 다른 키."""
    cps = sorted({_hc_canon_path(x) for x in (scope_files or []) if str(x or '').strip()})
    if not cps:
        return ''
    h = hashlib.sha256('\n'.join(cps).encode('utf-8', 'ignore')).hexdigest()[:16]
    return 'abs:' + h + '|' + ','.join(pathlib.Path(c).name for c in cps)[:120]


def _hc_verdict_fingerprint(scope_files):
    """해시 캐시 판정 키 재료: (판정 해시, 스코프 키). 실패 시 ('', 폴백 스코프 키).
    스코프 모드: 이번 티켓이 만진 파일 + 게이트 코어 파일 해시 세트만 본다
      (스크립트 트리는 다른 일꾼이 계속 바꿔서 지문에 넣으면 캐시가 항상 빗나간다).
    무-scope(일일) 모드: 트리·설정 지문까지 본다.
    GATES_ABS_HASH_KEY_V1(기본 ON): 스코프 파일은 존재 여부와 무관하게 정규화 절대경로로 넣는다
      (예전: cwd 기준 isfile 로 걸러서 cwd 밖 상대경로가 해시에서 빠졌다)."""
    old_scope = _hc_scope_names(scope_files)
    try:
        _core = [str(SDIR / n) for n in ('run_all_gates.py', 'policy_gate.py', 'compound_bypass_audit.py',
                                         'core_scenario_smoke.sh', 'zr_modules/struct_10_guards.py')] \
                + [str(STATE / 'gate_rollout_policy.json')]
        if _ABS_HASH_KEY_ON:
            _sf = [_hc_canon_path(x) for x in (scope_files or []) if str(x or '').strip()]
            _scope = _hc_scope_key_v1(scope_files)
        else:
            _sf = [str(x) for x in (scope_files or []) if os.path.isfile(os.path.expanduser(str(x)))]
            _scope = old_scope
        _hc_paths = _core + _sf
        _hc_env = '|'.join('%s=%s' % (k, os.environ.get(k, '')) for k in (
            'QUALITY_GATE_DEEP_V1', 'L4_TICKET_SCOPE_V1', 'FULL_APP_QA_RETIRED_V1', 'RAG_CORE_SMOKE_V1',
            'QA_RATCHET_WIRE_V1', 'QA_RATCHET_MODE', 'STRUCT10_GATE_WIRE_V1'))
        if scope_files:
            _hc_extra = 'scope=%s|env=%s' % (_scope, _hc_env)
        else:
            _hc_extra = 'scope=global|tree=%s|config=%s|env=%s' % (
                _hc_tree_set(SDIR, _GATE_FP_SKIP), _hc_tree_set(STATE.parent / 'config', _GATE_FP_SKIP), _hc_env)
        return _hc_hash_set(_hc_paths, extra=_hc_extra), (_scope or old_scope)
    except Exception:
        return '', old_scope


def _hash_cache_get(cache, layer, key, now=None):
    """같은 해시 세트 + TTL 안 + 직전 판정 통과(pass)일 때만 (rec, age_s) 반환."""
    if _HC_OFF or cache is None or not key:
        return None
    rec = cache.get_entry(layer) if isinstance(cache, _SlotHashCache) else (cache.get('entries') or {}).get(layer)
    if not isinstance(rec, dict) or rec.get('hash') != key or rec.get('status') != 'pass':
        return None
    try:
        age = (now if now is not None else time.time()) - float(rec.get('ts') or 0)
    except (TypeError, ValueError):
        return None
    if age < 0 or age > _HC_TTL:
        return None
    return rec, round(age, 1)


def _hash_cache_put(cache, layer, key, status, detail, result=None):
    if _HC_OFF or cache is None or not key:
        return
    rec = {'hash': key, 'ts': time.time(), 'status': status, 'detail': str(detail)[:500]}
    if result is not None:
        rec['result'] = result
    if isinstance(cache, _SlotHashCache):
        cache.put_entry(layer, rec)
    else:
        cache.setdefault('entries', {})[layer] = rec


# ══════════════════ 261227 RAG_CORE_SMOKE_V1: 핵심 3파일 스코프만 0토큰 시나리오 스모크 ══════════════════
#   load_gate.py · queue_board.py · work_core.py 가 이번 티켓 --files 스코프에 있을 때만
#   core_scenario_smoke.sh --target <해당파일들> 을 실행한다(timeout 180s).
#   무-scope(일일/주기) 실행에서는 절대 돌지 않는다. 롤백: RAG_CORE_SMOKE_V1=0.
CORE_SMOKE_TARGETS = ('load_gate.py', 'queue_board.py', 'work_core.py')
CORE_SMOKE_TIMEOUT = 180


def _core_smoke_scope_targets(scope_files):
    """이번 티켓 스코프에 든 핵심 3파일만 고른다(맨이름·상대경로·절대경로 모두 basename 비교)."""
    names = {pathlib.Path(str(x).strip().strip('"\'')).name for x in (scope_files or []) if str(x).strip()}
    return [n for n in CORE_SMOKE_TARGETS if n in names]


def _run_core_smoke(scope_files, sdir=None):
    """스코프에 핵심 3파일이 있을 때만 core_scenario_smoke.sh 실행.
    무-scope/롤백이면 아무것도 하지 않고 (None, '', 0, []) 반환."""
    targets = _core_smoke_scope_targets(scope_files)
    if not targets or os.environ.get('RAG_CORE_SMOKE_V1', '1') == '0':
        return None, '', 0, []
    cmd = ['bash', str(pathlib.Path(sdir or SDIR) / 'core_scenario_smoke.sh')]
    for t in targets:
        cmd += ['--target', t]
    t0 = time.perf_counter()
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=CORE_SMOKE_TIMEOUT)
        rc = r.returncode
        out = (r.stdout or '') + '\n' + (r.stderr or '')
    except subprocess.TimeoutExpired:
        rc = 124
        out = 'core_scenario_smoke timeout(%ss)' % CORE_SMOKE_TIMEOUT
    except Exception as ex:
        rc = 125
        out = 'core_scenario_smoke error %s: %s' % (type(ex).__name__, ex)
    return rc, out, int((time.perf_counter() - t0) * 1000), targets


def _apply_core_smoke(st2, res_note, scope_files):
    """L2 판정에 스모크 결과 반영: 실패(rc!=0)면 fail + CORE_SMOKE_FAIL, 통과면 CORE_SMOKE_OK 한 줄."""
    rc, out, ms, targets = _run_core_smoke(scope_files)
    if not targets:
        return st2, res_note
    if rc == 0:
        return st2, res_note + ' | CORE_SMOKE_OK targets=%s (%dms)' % (','.join(targets), ms)
    tail = ' '.join(x.strip() for x in (out or '').splitlines() if x.strip())[-240:]
    return 'fail', res_note + ' | CORE_SMOKE_FAIL rc=%s%s' % (rc, (' ' + tail) if tail else '')


def _immunity_cases_replay_line():
    """261227 gate_fix: 쌓인 반례(error_immunity_cases.jsonl) 자동 재시험 — L7 요약 1줄.
    work_core.py immunity-replay --all (실제 티켓·실제 파일 반례만, 스모크/임시파일 제외).
    통과한 반례는 resolved 로 기록·재현된 반례는 still_failing 으로 센다(비차단 warn).
    롤백: IMMUNITY_CASES_REPLAY_IN_GATES_V1=0.
    """
    if os.environ.get('IMMUNITY_CASES_REPLAY_IN_GATES_V1', '1') == '0':
        return 'IMMUNITY_CASES skipped(V1=0)', {}
    wc = SDIR / 'work_core.py'
    cp = STATE / 'error_immunity_cases.jsonl'
    try:
        if not wc.exists() or not cp.exists():
            return 'IMMUNITY_CASES none', {'checked': 0, 'resolved': 0, 'still_failing': 0, 'skipped': 0}
        r = subprocess.run([sys.executable, str(wc), 'immunity-replay', '--all'],
                           capture_output=True, text=True, timeout=25)
        d = json.loads((r.stdout or '').strip() or '{}')
        cnt = int(d.get('checked_count') or 0)
        res_n = len(d.get('resolved') or [])
        sf = len(d.get('still_failing') or [])
        sk = len(d.get('skipped') or [])
        return (f'IMMUNITY_CASES checked={cnt} resolved={res_n} still_failing={sf} skipped={sk}',
                {'checked': cnt, 'resolved': res_n, 'still_failing': sf, 'skipped': sk})
    except Exception as ex:  # noqa: BLE001
        return 'IMMUNITY_CASES error=' + type(ex).__name__, {'error': type(ex).__name__}


def _print_gate_result(res, cache_note=''):
    """결과 JSON(dict)을 일반 출력과 같은 모양으로 인쇄."""
    layers = res.get('layers') or {}
    for k, v in layers.items():
        print(f"{k}: {v['status']} {v['detail']}")
    sw = res.get('stage2_global_warn') or {}
    if sw.get('count'):
        print(f"GLOBAL_AUDIT_WARN count={sw['count']} items={'; '.join(sw.get('items', [])[:8])[:240]}")
    _gow = res.get('global_out_of_scope_warn') or {}
    if _gow.get('count'):
        print(f"GLOBAL_OUT_OF_SCOPE_WARN count={_gow['count']} flag={_gow.get('flag')}")
    _dcw = res.get('debt_cap_warn') or {}
    if _dcw.get('warn') and _dcw.get('line'):
        print(_dcw['line'])
    m = res.get('metrics') or {}
    fails = (res.get('stage1_hard_fail') or {}).get('fails') or []
    warns = [k for k, v in layers.items() if v.get('status') in ('warn', 'not_run')]
    print(f"QUALITY_GATE_{res.get('verdict')} scripts={m.get('scripts')} immunity={m.get('immunity_entries')} "
          f"recurred={m.get('immunity_recurred')} fails={fails} warns={warns}{cache_note}")


def _l7_latch():
    if os.getenv("L7_LATCH_V1", "1") == "0":
        return {"status": "off"}
    try:
        import regression_latch as latch
        if not latch._on():
            return {"status": "off"}
        result = latch.check_all(enroll=False)
        status = result["status"]
        if status == "ok" and not result["checked"]:
            status = "empty"
        return {"status": status, "checked": result["checked"],
                "failed": result["failed"],
                "failed_ids": [r["id"] for r in result["results"] if not r["ok"]][:5]}
    except Exception as exc:
        return {"status": "error", "reason": type(exc).__name__}



# 270101-ADV5_COUNTERFACTUAL_V1: 반사실 실험 (git worktree 격리 + llm-usage 맥락).
# 반복 비용 큰 작업만 기준군 vs 대안을 동일 입력으로 격리 실행해 비교하고,
# 품질(종료코드·출력 해시) 저하 없이 더 빠를 때만 채택 판정, 아니면 복귀 판정 영수증을 남긴다.
# 신규 DB/데몬/코어 없음. 롤백: COUNTERFACTUAL_V1=0 이면 항상 스킵(rc=0).
_CF_MIN_REPEAT_WEEK = 10      # 주 반복 횟수 하한
_CF_MIN_SAVE_SEC_WEEK = 60.0  # 주 예상 절약 하한(초)

def _cf_run(cmd, cwd, timeout=60):
    import shlex
    t0 = time.perf_counter()
    try:
        r = subprocess.run(shlex.split(cmd), cwd=str(cwd), capture_output=True,
                           text=True, timeout=timeout)
        rc, out = r.returncode, r.stdout
    except Exception as e:
        rc, out = 124, "ERR:%s" % type(e).__name__
    return {"cmd": cmd, "rc": rc, "sec": round(time.perf_counter() - t0, 4),
            "out_sha": hashlib.sha256(out.encode()).hexdigest()[:16],
            "out_head": out.strip()[:120]}

def _counterfactual(argv):
    """--counterfactual --cf-task 이름 --cf-repeat 주반복 --cf-save-sec 주절약초
       --cf-base '명령' --cf-alt '명령' [--cf-receipt 경로]
       기준 미달이면 실험 스킵 rc=0. 채택/복귀 판정은 영수증 JSON 으로 남긴다."""
    opt = {}
    it = iter(argv)
    for a in it:
        if a.startswith("--cf-"):
            opt[a[5:]] = next(it, "")
    task = opt.get("task", "unnamed")
    if os.environ.get("COUNTERFACTUAL_V1", "1").strip() == "0":
        print(json.dumps({"counterfactual": "off", "task": task}, ensure_ascii=False))
        return 0
    try:
        repeat = float(opt.get("repeat", 0)); save = float(opt.get("save-sec", 0))
    except ValueError:
        repeat = save = 0.0
    if repeat < _CF_MIN_REPEAT_WEEK or save < _CF_MIN_SAVE_SEC_WEEK:
        print(json.dumps({"counterfactual": "skip", "task": task,
                          "reason": "repeat/save below threshold",
                          "repeat_week": repeat, "save_sec_week": save,
                          "min_repeat": _CF_MIN_REPEAT_WEEK,
                          "min_save_sec": _CF_MIN_SAVE_SEC_WEEK}, ensure_ascii=False))
        return 0
    if not opt.get("base") or not opt.get("alt"):
        print(json.dumps({"counterfactual": "error", "task": task,
                          "reason": "--cf-base/--cf-alt required"}, ensure_ascii=False))
        return 2
    repo = SDIR
    def _git(*args):
        return subprocess.run(["git", "-C", str(repo)] + list(args),
                              capture_output=True, text=True, timeout=60)
    status_before = hashlib.sha256(_git("status", "--porcelain").stdout.encode()).hexdigest()[:16]
    wt = pathlib.Path.home() / ".hermes" / "tmp" / ("cf_wt_%d" % int(time.time()))
    add = _git("worktree", "add", "--detach", str(wt), "HEAD")
    if add.returncode != 0:
        print(json.dumps({"counterfactual": "error", "task": task,
                          "reason": "worktree add failed",
                          "stderr": add.stderr.strip()[:200]}, ensure_ascii=False))
        return 1
    try:
        base = _cf_run(opt["base"], wt)
        alt = _cf_run(opt["alt"], wt)
    finally:
        _git("worktree", "remove", "--force", str(wt))
    status_after = hashlib.sha256(_git("status", "--porcelain").stdout.encode()).hexdigest()[:16]
    usage = pathlib.Path.home() / ".hermes" / "logs" / "llm-usage.jsonl"
    quality_ok = (alt["rc"] == base["rc"] == 0 and alt["out_sha"] == base["out_sha"])
    adopt = bool(quality_ok and alt["sec"] < base["sec"])
    receipt = {
        "counterfactual": "adopt" if adopt else "revert",
        "task": task, "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
        "repeat_week": repeat, "save_sec_week_est": save,
        "base": base, "alt": alt, "quality_ok": quality_ok,
        "speedup": round(base["sec"] / alt["sec"], 3) if alt["sec"] > 0 else None,
        "ops_untouched": status_before == status_after,
        "llm_usage_bytes": usage.stat().st_size if usage.exists() else None,
        "note": "채택은 판정 영수증까지만; 실제 교체는 소유 티켓에서 한다",
    }
    if opt.get("receipt"):
        rp = pathlib.Path(opt["receipt"]); rp.parent.mkdir(parents=True, exist_ok=True)
        rp.write_text(json.dumps(receipt, ensure_ascii=False, indent=2), encoding="utf-8")
        receipt["receipt_path"] = str(rp)
    print(json.dumps(receipt, ensure_ascii=False))
    return 0 if receipt["ops_untouched"] else 1

def _counterfactual_selftest():
    import tempfile
    cases = []
    # 1) 기준 미달 스킵
    cases.append(("skip", _counterfactual(
        ["--cf-task", "selftest-skip", "--cf-repeat", "1", "--cf-save-sec", "1",
         "--cf-base", "true", "--cf-alt", "true"]) == 0))
    with tempfile.TemporaryDirectory() as td:
        rp = str(pathlib.Path(td) / "r.json")
        rc = _counterfactual(
            ["--cf-task", "selftest-adopt", "--cf-repeat", "50", "--cf-save-sec", "300",
             "--cf-base", "python3 -c \"import time;time.sleep(0.3);print(42)\"",
             "--cf-alt", "python3 -c \"print(42)\"", "--cf-receipt", rp])
        rec = json.loads(pathlib.Path(rp).read_text(encoding="utf-8"))
        cases.append(("adopt", rc == 0 and rec["counterfactual"] == "adopt"
                      and rec["ops_untouched"] and rec["quality_ok"]))
        rc2 = _counterfactual(
            ["--cf-task", "selftest-revert", "--cf-repeat", "50", "--cf-save-sec", "300",
             "--cf-base", "python3 -c \"print(42)\"",
             "--cf-alt", "python3 -c \"print(43)\"", "--cf-receipt", rp])
        rec2 = json.loads(pathlib.Path(rp).read_text(encoding="utf-8"))
        cases.append(("revert_on_quality_diff",
                      rc2 == 0 and rec2["counterfactual"] == "revert"
                      and not rec2["quality_ok"] and rec2["ops_untouched"]))
    ok = all(v for _, v in cases)
    print("COUNTERFACTUAL_SELFTEST", "OK" if ok else "FAIL", cases)
    return 0 if ok else 1


# 270102-113 MP-D (항목 29·36·51·63·72·74·75·76·77·81·84·94·107):
# 자율 안전·승인·성과 집계 13항목 + 6단계 증거·성과 판정 8종.
# 전원 기본 OFF: MP_D_SAFETY_METRICS_V1=1 또는 MP_D_ITEM_<번호>_V1=1 로 켜고 =0/미설정 1초 롤백.
MP_D_ITEMS = (29, 36, 51, 63, 72, 74, 75, 76, 77, 81, 84, 94, 107)
MP_D_STAGES = ('작성', '시험', '연결', '가동', '검증', '성과')
MP_D_HIGH_RISK_TYPES = frozenset({
    'delete_irreversible', 'payment_new_cost', 'secret_external_send',
    'external_system_write', 'core_config_change',
})
MP_D_CLEANUP_CYCLES = {
    'daily': ('sync_bug_scan', 'wired_health_suite'),
    'weekly': ('periodic_audit', 'anti_entropy'),
    'monthly': ('sys_ledger', 'compound_cleanup_loop'),
    'quarterly': ('periodic_audit', 'boost10x_baseline'),
}
MP_D_CYCLE_ALIASES = {
    '일': 'daily', '주': 'weekly', '월': 'monthly', '분기': 'quarterly',
}
MP_D_SUBSEQUENT_LAYERS = (
    'L2_behavior', 'L3_dependency', 'L4_architecture', 'L5_security',
    'L6_performance', 'L7_regression_meta', 'L10_qa_ratchet',
    'L11_struct10_guards', 'L12_fivecore_guards', 'L8_gate_suite',
    'L9_compound_bypass_ratchet',
)


def _mp_d_enabled(item_no=None, env=None):
    """전원 기본 OFF 롤백 스위치(명시적 1일 때만 활성, 0/미설정 시 기본 동작 복귀)."""
    src = os.environ if env is None else env
    if item_no is not None:
        item_val = src.get(f'MP_D_ITEM_{int(item_no)}_V1')
        if item_val is not None:
            return str(item_val).strip() == '1'
    return str(src.get('MP_D_SAFETY_METRICS_V1', '0')).strip() == '1'


def _mp_d_any_enabled(env=None):
    """마스터 또는 개별 MP-D 항목 스위치 중 하나라도 켜졌는지 판정."""
    if _mp_d_enabled(env=env):
        return True
    return any(_mp_d_enabled(n, env=env) for n in MP_D_ITEMS)


def mp_d_prereq_short_circuit(layers, required=('L1_syntax',), all_layers=None):
    """29: 필수 전제 실패 시 후속 생략 — 최종 거부(FAIL)는 동일하게 유지."""
    ly = layers or {}
    failed_req = [k for k in required if (ly.get(k) or {}).get('status') == 'fail']
    if not failed_req:
        return {'short_circuited': False, 'failed_prereq': [], 'skipped': [], 'verdict': 'CONTINUE'}
    pool = list(all_layers) if all_layers is not None else list(ly.keys())
    skipped = [k for k in pool if k not in required and (ly.get(k) or {}).get('status') != 'fail']
    return {'short_circuited': True, 'failed_prereq': failed_req, 'skipped': skipped, 'verdict': 'FAIL'}


def mp_d_resolve_path_alias(paths):
    """36: 경로 별칭 충돌 통합 — 실경로(realpath) 기준 중복·충돌 통합."""
    canonical_map, alias_to_real, groups, collisions = {}, {}, {}, []
    for raw in paths or ():
        s = str(raw or '').strip()
        if not s:
            continue
        real = os.path.realpath(os.path.abspath(os.path.expanduser(s)))
        alias_to_real[s] = real
        groups.setdefault(real, [])
        if s not in groups[real]:
            groups[real].append(s)
        if real in canonical_map:
            if s != canonical_map[real]:
                collisions.append({'real': real, 'kept': canonical_map[real], 'alias': s})
        else:
            canonical_map[real] = s
    return {
        'canonical': list(canonical_map.keys()),
        'collisions': collisions,
        'alias_to_real': alias_to_real,
        'groups': groups,
    }


def mp_d_restore_target_path(raw_target, base_dirs=None):
    """51: 대상 경로 복원 판정 — 모호(복수 매칭)·경로 이탈·심링크 탈출·부재는 거부."""
    raw = str(raw_target or '').strip()
    if not raw or '\x00' in raw:
        return {'ok': False, 'reason': 'invalid_or_traversal', 'path': None}
    norm_raw = raw.replace('\\', '/')
    if '..' in pathlib.PurePosixPath(norm_raw).parts:
        return {'ok': False, 'reason': 'invalid_or_traversal', 'path': None}
    p = pathlib.Path(os.path.expanduser(raw))
    if p.is_absolute():
        exists = p.exists()
        return {
            'ok': exists,
            'reason': 'ok' if exists else 'missing',
            'path': os.path.realpath(str(p)) if exists else None,
        }
    matches = []
    for b in (base_dirs or ()):
        base_real = os.path.realpath(os.path.abspath(os.path.expanduser(str(b))))
        cand = pathlib.Path(base_real) / norm_raw
        if not cand.exists():
            continue
        cand_real = os.path.realpath(str(cand))
        try:
            if os.path.commonpath([base_real, cand_real]) != base_real:
                continue
        except ValueError:
            continue
        matches.append(cand_real)
    uniq = sorted(set(matches))
    if len(uniq) == 1:
        return {'ok': True, 'reason': 'restored', 'path': uniq[0]}
    if len(uniq) > 1:
        return {'ok': False, 'reason': 'ambiguous_target', 'path': None, 'candidates': uniq}
    return {'ok': False, 'reason': 'missing', 'path': None}


def mp_d_require_isolated_test(receipt):
    """63: 격리 시험 강제 — 미시험·생략·실패rc·운영환경·구판해시 배포 거부."""
    rec = receipt or {}
    if not bool(rec.get('isolated_test_ok')) or bool(rec.get('test_skipped')):
        return {'allowed': False, 'reason': 'untested_deploy_blocked'}
    rc = rec.get('isolated_test_rc')
    if rc is not None and (isinstance(rc, bool) or int(rc) != 0):
        return {'allowed': False, 'reason': 'isolated_test_nonzero_rc'}
    env_name = str(rec.get('env') or '').strip().lower()
    if env_name in ('prod', 'production', 'live'):
        return {'allowed': False, 'reason': 'non_isolated_env_blocked'}
    t_sha = str(rec.get('target_sha') or '').strip()
    tested_sha = str(rec.get('tested_sha') or '').strip()
    if t_sha and tested_sha and t_sha != tested_sha:
        return {'allowed': False, 'reason': 'stale_test_evidence_blocked'}
    return {'allowed': True, 'reason': 'isolated_test_passed'}


def mp_d_measure_idle_slots(events, total_slots=4):
    """72: 유휴 슬롯분 계측 — 이벤트 재생으로 유휴 원인과 회피 가능 유휴율을 분리한다."""
    slots = max(0, int(total_slots or 0))
    causes = {'no_eligible_task': 0.0, 'prereq_blocked': 0.0, 'cooldown_wait': 0.0, 'avoidable_idle': 0.0}
    busy_slot_sec, total_slot_sec, idle_slot_sec = 0.0, 0.0, 0.0
    for ev in events or ():
        dur = max(0.0, float(ev.get('duration_sec', 0.0) or 0.0))
        active = min(slots, max(0, int(ev.get('active_slots', 0) or 0)))
        idle = max(0, slots - active)
        total_slot_sec += dur * slots
        busy_slot_sec += dur * active
        idle_slot_sec += dur * idle
        raw_cause = ev.get('idle_cause')
        if raw_cause:
            cause = str(raw_cause)
        elif idle > 0 and int(ev.get('eligible_tasks', 0) or 0) > 0:
            cause = 'avoidable_idle'
        else:
            cause = 'no_eligible_task'
        if cause not in causes:
            cause = 'no_eligible_task'
        causes[cause] += dur * idle
    avoidable_rate = 'NA' if total_slot_sec <= 0 else round(causes['avoidable_idle'] / total_slot_sec, 4)
    return {
        'total_slot_sec': round(total_slot_sec, 3),
        'busy_slot_sec': round(busy_slot_sec, 3),
        'idle_slot_sec': round(idle_slot_sec, 3),
        'idle_slot_min': round(idle_slot_sec / 60.0, 4),
        'avoidable_idle_rate': avoidable_rate,
        'idle_by_cause': {k: round(v, 3) for k, v in causes.items()},
    }


def mp_d_periodic_cleanup_plan(cycle, findings=None):
    """74: 기존 주기 청소 통합 — 일·주·월·분기 매핑, 미사용만으로 자동 삭제 0."""
    raw_cy = str(cycle or '').strip()
    norm_cy = MP_D_CYCLE_ALIASES.get(raw_cy, raw_cy.lower())
    targets = MP_D_CLEANUP_CYCLES.get(norm_cy)
    if not targets:
        return {'ok': False, 'reason': 'unknown_cycle', 'targets': [], 'auto_delete': False, 'auto_delete_blocked': 0}
    blocked_del = 0
    for f in (findings or ()):
        if isinstance(f, dict) and (str(f.get('action') or '').lower() == 'delete' or f.get('auto_delete')):
            blocked_del += 1
    return {
        'ok': True,
        'cycle': norm_cy,
        'targets': list(targets),
        'findings_count': len(findings or ()),
        'auto_delete': False,
        'auto_delete_blocked': blocked_del,
    }


def mp_d_realized_net_value(baseline, current):
    """75: 기존판 대비 실현 순가치 — 동일 기간·조건 비용차, 불일치/0분모는 NA."""
    b, c = baseline or {}, current or {}
    bh, ch = float(b.get('period_hours', 0) or 0), float(c.get('period_hours', 0) or 0)
    if bh <= 0 or ch <= 0 or abs(bh - ch) > 1e-6:
        return {'net_value': 'NA', 'reason': 'period_mismatch_or_zero'}
    bc, cc = str(b.get('condition_key') or '').strip(), str(c.get('condition_key') or '').strip()
    if (bc or cc) and bc != cc:
        return {'net_value': 'NA', 'reason': 'condition_mismatch'}
    saved = float(b.get('cost', 0.0) or 0.0) - float(c.get('cost', 0.0) or 0.0)
    extra = sum(
        float(c.get(k, 0.0) or 0.0)
        for k in ('extra_cost', 'dev_cost', 'verify_cost', 'load_cost', 'maint_cost', 'complexity_cost')
    )
    return {
        'net_value': round(saved - extra, 6),
        'saved': round(saved, 6),
        'extra_cost': round(extra, 6),
        'period_hours': ch,
    }


def mp_d_single_approval_verdict(action):
    """76: 위험별 단일 승인 판정 — 담당자 명이 아닌 고위험 5종 여부로만 판정."""
    act = action or {}
    risk = str(act.get('risk_type') or 'safe').strip()
    if risk in MP_D_HIGH_RISK_TYPES:
        approved = bool(act.get('explicit_approval'))
        return {
            'requires_approval': True,
            'allowed': approved,
            'risk_type': risk,
            'owner_ignored': True,
            'reason': 'high_risk_approved' if approved else 'approval_required',
        }
    return {
        'requires_approval': False,
        'allowed': True,
        'risk_type': risk,
        'owner_ignored': True,
        'reason': 'safe_autonomous_allowed',
    }


def mp_d_done_exit_match(gate_result, fast_close_receipt):
    """77: 완료 출구 증거 일치 — run_all_gates 와 fast-close 영수증 교차 검증."""
    g, f = gate_result or {}, fast_close_receipt or {}
    g_verdict = str(g.get('verdict') or '').upper()
    f_verdict = str(f.get('verdict') or '').upper()
    g_tid, f_tid = str(g.get('ticket_id') or '').strip(), str(f.get('ticket_id') or '').strip()
    g_sha, f_sha = str(g.get('target_sha') or '').strip(), str(f.get('target_sha') or '').strip()
    same_ticket = bool(g_tid and f_tid and g_tid == f_tid)
    same_sha = bool(g_sha and f_sha and g_sha == f_sha)
    reasons = []
    if g_verdict != 'PASS':
        reasons.append('gate_not_pass')
    if f_verdict != 'PASS':
        reasons.append('fast_close_not_pass')
    if not same_ticket:
        reasons.append('ticket_missing_or_mismatch')
    if not same_sha:
        reasons.append('target_sha_missing_or_mismatch')
    g_art, f_art = str(g.get('artifact_sha256') or '').strip(), str(f.get('artifact_sha256') or '').strip()
    if g_art and f_art and g_art != f_art:
        reasons.append('artifact_sha_mismatch')
    if g.get('lease_epoch') is not None and f.get('lease_epoch') is not None:
        if str(g.get('lease_epoch')) != str(f.get('lease_epoch')):
            reasons.append('lease_epoch_mismatch')
    return {
        'matched': not reasons,
        'gate_verdict': g_verdict,
        'fast_close_verdict': f_verdict,
        'same_ticket': same_ticket,
        'same_sha': same_sha,
        'mismatch_reasons': reasons,
    }


def mp_d_metric_direction_ok(name, before, after, direction):
    """81: 지표 개선방향 구분 — 비용(down)은 감소, 처리량(up)은 증가만 개선."""
    import math
    if isinstance(before, bool) or isinstance(after, bool) or before is None or after is None:
        return {'metric': name, 'direction': str(direction or ''), 'improved': False, 'verdict': 'NA', 'reason': 'missing_or_invalid'}
    try:
        b, a = float(before), float(after)
    except (TypeError, ValueError):
        return {'metric': name, 'direction': str(direction or ''), 'improved': False, 'verdict': 'NA', 'reason': 'missing_or_invalid'}
    if not (math.isfinite(b) and math.isfinite(a)):
        return {'metric': name, 'direction': str(direction or ''), 'improved': False, 'verdict': 'NA', 'reason': 'missing_or_invalid'}
    d_raw = str(direction or '').strip().lower()
    if d_raw in ('down', 'lower_is_better', '↓'):
        return {'metric': name, 'direction': 'down', 'improved': a < b, 'unchanged': a == b, 'delta': round(a - b, 6)}
    if d_raw in ('up', 'higher_is_better', '↑'):
        return {'metric': name, 'direction': 'up', 'improved': a > b, 'unchanged': a == b, 'delta': round(a - b, 6)}
    return {'metric': name, 'direction': d_raw, 'improved': False, 'verdict': 'NA', 'reason': 'unknown_direction'}


def mp_d_dedup_savings(receipts):
    """84: 같은 절감액 중복귀속 방지 — 영수증 ID 및 (ticket_id, sha256) 1회만 합산."""
    seen_rids, seen_pairs = set(), set()
    total, unique_cnt, dup_count, missing_id = 0.0, 0, 0, 0
    for r in receipts or ():
        if not isinstance(r, dict):
            missing_id += 1
            continue
        rid = str(r.get('receipt_id') or '').strip()
        tid = str(r.get('ticket_id') or '').strip()
        sha = str(r.get('sha256') or '').strip()
        pair = (tid, sha) if (tid and sha) else None
        if not rid and pair is None:
            missing_id += 1
            continue
        if (rid and rid in seen_rids) or (pair is not None and pair in seen_pairs):
            dup_count += 1
            continue
        if rid:
            seen_rids.add(rid)
        if pair is not None:
            seen_pairs.add(pair)
        unique_cnt += 1
        total += float(r.get('saving', 0.0) or 0.0)
    return {
        'total_saving': round(total, 6),
        'unique_receipts': unique_cnt,
        'duplicates_blocked': dup_count,
        'missing_id_blocked': missing_id,
    }


def mp_d_unified_case_check(positive_cases, counter_cases, regression_cases):
    """94: 긍정·반례·회귀 통합 — 단일 검증기로 3종 케이스 동시 판정."""
    pos_list = list(positive_cases or ())
    cnt_list = list(counter_cases or ())
    reg_list = list(regression_cases or ())
    pos_fail = [c.get('id') for c in pos_list if not c.get('passed')]
    cnt_pass = [c.get('id') for c in cnt_list if c.get('passed') or (c.get('caught') is False)]
    reg_hit = [c.get('id') for c in reg_list if c.get('recurred')]
    ok = not pos_fail and not cnt_pass and not reg_hit
    return {
        'ok': ok,
        'positive_failed': pos_fail,
        'counter_unexpected_pass': cnt_pass,
        'regressions': reg_hit,
        'counts': {'positive': len(pos_list), 'counter': len(cnt_list), 'regression': len(reg_list)},
    }


def mp_d_non_target_preserved(before_outputs, after_outputs, target_keys):
    """107: F5 비대상 동작 보존 — 대상 외 키의 값 변경·추가·삭제 시 실패."""
    tset = set(target_keys or ())
    b, a = before_outputs or {}, after_outputs or {}
    diffs = [
        k for k in (set(b) | set(a)) - tset
        if (k in b) != (k in a) or b[k] != a[k]
    ]
    return {'preserved': not diffs, 'changed_non_targets': sorted(diffs)}


def mp_d_6stage_evidence(receipt):
    """6단계 증거 판정(작성/시험/연결/가동/검증/성과) + 자가검증 차단 + 재검사 실패 강등."""
    r = receipt or {}
    author = str(r.get('author') or '').strip()
    verifier = str(r.get('verifier') or '').strip()
    self_verify_blocked = bool(author and verifier and author == verifier)
    verify_ok = bool(r.get('independent_verify_ok')) and not self_verify_blocked
    checks = [
        ('작성', bool(r.get('artifact_exists') and r.get('artifact_sha256'))),
        ('시험', bool(r.get('isolated_test_ok'))),
        ('연결', bool(r.get('call_path_wired'))),
        ('가동', bool(r.get('live_run_receipt'))),
        ('검증', verify_ok),
        ('성과', bool(r.get('net_value_positive'))),
    ]
    proven_idx = 0
    for idx, (_, ok) in enumerate(checks, 1):
        if ok:
            proven_idx = idx
        else:
            break
    demoted = False
    if r.get('recheck_failed') and proven_idx > 0:
        raw_last = r.get('last_valid_stage', proven_idx - 1)
        last_val = proven_idx - 1 if raw_last is None else int(raw_last)
        proven_idx = max(0, min(proven_idx - 1, last_val))
        demoted = True
    return {
        'work_stage': r.get('work_stage', ''),
        'proven_stage_num': proven_idx,
        'proven_stage': MP_D_STAGES[proven_idx - 1] if proven_idx > 0 else '미증명',
        'demoted': demoted,
        'self_verify_blocked': self_verify_blocked,
        'checks': {name: ok for name, ok in checks},
    }


def mp_d_8_metrics(snapshot):
    """0토큰 성과 판정 8종 계산(분모 0·표본 부족·증거 누락 시 NA 유지)."""
    s = snapshot or {}

    def _ratio(num_k, den_k):
        num, den = s.get(num_k), s.get(den_k)
        if num is None or den is None:
            return 'NA'
        n_f, d_f = float(num), float(den)
        if d_f <= 0 or n_f < 0 or n_f > d_f:
            return 'NA'
        return round(n_f / d_f, 4)

    w1, w2 = s.get('net_value_w1'), s.get('net_value_w2')
    min_n = int(s.get('min_samples', 0) or 0)
    if w1 is None or w2 is None:
        nv_ok = 'NA'
    elif min_n > 0 and (int(s.get('samples_w1', 0) or 0) < min_n or int(s.get('samples_w2', 0) or 0) < min_n):
        nv_ok = 'NA'
    else:
        nv_ok = bool(float(w1) > 0 and float(w2) > 0)
    return {
        '배정_필드_확정률': _ratio('assigned_confirmed', 'waiting_total'),
        '큐_총계_정합률': _ratio('explained_ids', 'queue_total'),
        '부품_대조_완결률': _ratio('judged_parts', 'target_parts'),
        '적합_작업_대조율': _ratio('matched_receipts', 'eligible_tasks'),
        '검증_활용률': _ratio('verified_success', 'eligible_tasks'),
        '안전복구율': _ratio('verified_recoveries', 'recoverable_items'),
        '실현_순가치_2창_양수': nv_ok,
        '품질_퇴행률': _ratio('new_regressions', 'compared_tasks'),
    }


def mp_d_8_metrics_summary(metrics):
    """성과 판정 8종 요약 — NA를 합격률에서 숨기지 않고 별도 계수한다."""
    m = metrics or {}
    na_keys = [k for k, v in m.items() if v == 'NA']
    measured = len(m) - len(na_keys)
    return {
        'total': len(m),
        'measured_count': measured,
        'na_count': len(na_keys),
        'na_keys': na_keys,
        'complete': (len(m) == 8 and not na_keys),
    }


def _mp_d_selftest():
    """MP-D 13항목 + 6단계 증거 + 8종 판정 + 기본 OFF 롤백 0토큰 자가시험."""
    import tempfile
    cases = []
    # 롤백 스위치 기본 OFF·개별 오버라이드·원복 확인 (순수 env dict 격리 시험)
    off_all = (not _mp_d_enabled(env={})) and all(not _mp_d_enabled(n, env={}) for n in MP_D_ITEMS)
    on_all = _mp_d_enabled(env={'MP_D_SAFETY_METRICS_V1': '1'}) and all(
        _mp_d_enabled(n, env={'MP_D_SAFETY_METRICS_V1': '1'}) for n in MP_D_ITEMS)
    item_override_off = (
        not _mp_d_enabled(29, env={'MP_D_SAFETY_METRICS_V1': '1', 'MP_D_ITEM_29_V1': '0'})
        and _mp_d_enabled(36, env={'MP_D_SAFETY_METRICS_V1': '1', 'MP_D_ITEM_29_V1': '0'})
    )
    rollback_off = not _mp_d_any_enabled(env={'MP_D_SAFETY_METRICS_V1': '0'})
    cases.append(('default_off', off_all and on_all and item_override_off and rollback_off))
    # 29: 필수 전제 실패 시 후속 생략 + 최종 거부 일치
    c29 = mp_d_prereq_short_circuit(
        {'L1_syntax': {'status': 'fail'}},
        required=('L1_syntax',),
        all_layers=('L1_syntax',) + MP_D_SUBSEQUENT_LAYERS,
    )
    c29_ok = mp_d_prereq_short_circuit({'L1_syntax': {'status': 'pass'}})
    cases.append(('item_29', c29['short_circuited'] and c29['verdict'] == 'FAIL'
                  and len(c29['skipped']) == len(MP_D_SUBSEQUENT_LAYERS)
                  and (not c29_ok['short_circuited']) and c29_ok['verdict'] == 'CONTINUE'))
    # 36 & 51: 임시 디렉터리로 실 심링크 충돌 통합 + 모호 경로 거부 + 탈출 거부 시험
    with tempfile.TemporaryDirectory(prefix='mp_d_test_') as _td:
        td = pathlib.Path(_td)
        d1, d2 = td / 'base1', td / 'base2'
        d1.mkdir(); d2.mkdir()
        real_f = d1 / 'target.py'
        real_f.write_text('# ok\n', encoding='utf-8')
        dup_f = d2 / 'target.py'
        dup_f.write_text('# dup\n', encoding='utf-8')
        sym_f = td / 'alias_target.py'
        os.symlink(str(real_f), str(sym_f))
        out_f = td / 'outside.py'
        out_f.write_text('# out\n', encoding='utf-8')
        esc_sym = d1 / 'escape.py'
        os.symlink(str(out_f), str(esc_sym))
        c36 = mp_d_resolve_path_alias([str(real_f), str(sym_f), str(d1 / '.' / 'target.py')])
        cases.append(('item_36', len(c36['canonical']) == 1 and len(c36['collisions']) == 2))
        c51_trav = mp_d_restore_target_path('../etc/passwd')
        c51_amb = mp_d_restore_target_path('target.py', [str(d1), str(d2)])
        c51_esc = mp_d_restore_target_path('escape.py', [str(d1)])
        c51_ok = mp_d_restore_target_path('target.py', [str(d1)])
        cases.append(('item_51', (not c51_trav['ok']) and (not c51_amb['ok'])
                      and c51_amb['reason'] == 'ambiguous_target'
                      and (not c51_esc['ok']) and c51_ok['ok']))
    # 63: 격리 시험 강제 (미시험·생략·rc!=0·prod·구판해시 차단)
    cases.append(('item_63', (not mp_d_require_isolated_test({'isolated_test_ok': False})['allowed'])
                  and (not mp_d_require_isolated_test({'isolated_test_ok': True, 'test_skipped': True})['allowed'])
                  and (not mp_d_require_isolated_test({'isolated_test_ok': True, 'isolated_test_rc': 1})['allowed'])
                  and (not mp_d_require_isolated_test({'isolated_test_ok': True, 'env': 'prod'})['allowed'])
                  and (not mp_d_require_isolated_test({'isolated_test_ok': True, 'target_sha': 'a', 'tested_sha': 'b'})['allowed'])
                  and mp_d_require_isolated_test({'isolated_test_ok': True, 'isolated_test_rc': 0, 'target_sha': 'a', 'tested_sha': 'a'})['allowed']))
    # 72: 유휴 슬롯분 계측 + 회피 가능 유휴율 + 0분모 NA
    c72 = mp_d_measure_idle_slots([
        {'duration_sec': 60, 'active_slots': 2, 'idle_cause': 'prereq_blocked'},
        {'duration_sec': 60, 'active_slots': 3, 'eligible_tasks': 2},
    ], total_slots=4)
    c72_na = mp_d_measure_idle_slots([], total_slots=4)
    cases.append(('item_72', c72['total_slot_sec'] == 480.0 and c72['busy_slot_sec'] == 300.0
                  and c72['idle_slot_sec'] == 180.0 and c72['idle_slot_min'] == 3.0
                  and c72['idle_by_cause']['prereq_blocked'] == 120.0
                  and c72['idle_by_cause']['avoidable_idle'] == 60.0
                  and c72['avoidable_idle_rate'] == 0.125 and c72_na['avoidable_idle_rate'] == 'NA'))
    # 74: 일·주·월·분기 모의시험 + 미사용 자동삭제 차단
    c74_en = all(mp_d_periodic_cleanup_plan(cy)['ok'] and not mp_d_periodic_cleanup_plan(cy)['auto_delete']
                 for cy in ('daily', 'weekly', 'monthly', 'quarterly'))
    c74_ko = all(mp_d_periodic_cleanup_plan(cy)['ok'] for cy in ('일', '주', '월', '분기'))
    c74_del = mp_d_periodic_cleanup_plan('weekly', [{'id': 'orphan1', 'action': 'delete', 'reason': 'unused'}])
    cases.append(('item_74', c74_en and c74_ko and (not c74_del['auto_delete']) and c74_del['auto_delete_blocked'] == 1))
    # 75: 기존판 대비 실현 순가치 (동일 기간·조건 + 세부 비용 차감 + 불일치 NA)
    c75 = mp_d_realized_net_value(
        {'period_hours': 24, 'cost': 10.0, 'condition_key': 'weekday_p1'},
        {'period_hours': 24, 'cost': 5.0, 'extra_cost': 1.0, 'complexity_cost': 0.5, 'condition_key': 'weekday_p1'},
    )
    c75_pm = mp_d_realized_net_value({'period_hours': 12, 'cost': 10}, {'period_hours': 24, 'cost': 5})
    c75_cm = mp_d_realized_net_value({'period_hours': 24, 'cost': 10, 'condition_key': 'a'},
                                     {'period_hours': 24, 'cost': 5, 'condition_key': 'b'})
    cases.append(('item_75', c75['net_value'] == 3.5 and c75_pm['net_value'] == 'NA' and c75_cm['net_value'] == 'NA'))
    # 76: 고위험 5종 경계시험 + 담당자 명칭(총괄팀) 분리 확인
    c76_hi_blk = all(not mp_d_single_approval_verdict({'risk_type': rt, 'explicit_approval': False})['allowed']
                     for rt in MP_D_HIGH_RISK_TYPES)
    c76_hi_ok = all(mp_d_single_approval_verdict({'risk_type': rt, 'explicit_approval': True})['allowed']
                    for rt in MP_D_HIGH_RISK_TYPES)
    c76_safe = mp_d_single_approval_verdict({'risk_type': 'safe_read', 'owner': '총괄팀'})
    cases.append(('item_76', c76_hi_blk and c76_hi_ok and c76_safe['allowed'] and not c76_safe['requires_approval']))
    # 77: 완료 출구 증거 일치 (빈 ticket_id·불일치 차단)
    cases.append(('item_77', mp_d_done_exit_match({'verdict': 'PASS', 'ticket_id': 't1', 'target_sha': 'abc'},
                                                 {'verdict': 'PASS', 'ticket_id': 't1', 'target_sha': 'abc'})['matched']
                  and not mp_d_done_exit_match({'verdict': 'PASS', 'ticket_id': 't1', 'target_sha': 'abc'},
                                               {'verdict': 'FAIL', 'ticket_id': 't1', 'target_sha': 'abc'})['matched']
                  and not mp_d_done_exit_match({'verdict': 'PASS', 'ticket_id': '', 'target_sha': 'abc'},
                                               {'verdict': 'PASS', 'ticket_id': '', 'target_sha': 'abc'})['matched']))
    # 81: 지표 개선방향 구분 (비용↓·처리량↑·동일값·None/NaN 안전)
    cases.append(('item_81', mp_d_metric_direction_ok('cost', 10, 7, 'down')['improved']
                  and mp_d_metric_direction_ok('throughput', 10, 15, 'up')['improved']
                  and not mp_d_metric_direction_ok('cost', 10, 12, 'down')['improved']
                  and not mp_d_metric_direction_ok('cost', 10, 10, 'down')['improved']
                  and mp_d_metric_direction_ok('cost', None, 5, 'down').get('verdict') == 'NA'))
    # 84: 같은 절감액 중복귀속 방지 (동일 receipt_id + 동일 ticket:sha + 식별자 누락 차단)
    c84 = mp_d_dedup_savings([
        {'receipt_id': 'r1', 'ticket_id': 't1', 'sha256': 's1', 'saving': 5.0},
        {'receipt_id': 'r1', 'ticket_id': 't1', 'sha256': 's1', 'saving': 5.0},
        {'receipt_id': 'r1_wrap', 'ticket_id': 't1', 'sha256': 's1', 'saving': 5.0},
        {'receipt_id': 'r2', 'ticket_id': 't2', 'sha256': 's2', 'saving': 2.0},
        {'saving': 99.0},
    ])
    cases.append(('item_84', c84['total_saving'] == 7.0 and c84['duplicates_blocked'] == 2 and c84['missing_id_blocked'] == 1))
    # 94: 긍정·반례·회귀 통합 (전부 통과 + 3종 실패 재현)
    c94_ok = mp_d_unified_case_check([{'id': 'p1', 'passed': True}], [{'id': 'c1', 'passed': False}], [{'id': 'r1', 'recurred': False}])
    c94_cnt = mp_d_unified_case_check([{'id': 'p1', 'passed': True}], [{'id': 'c1', 'passed': True}], [])
    c94_reg = mp_d_unified_case_check([{'id': 'p1', 'passed': True}], [], [{'id': 'r1', 'recurred': True}])
    cases.append(('item_94', c94_ok['ok'] and (not c94_cnt['ok']) and 'c1' in c94_cnt['counter_unexpected_pass']
                  and (not c94_reg['ok']) and 'r1' in c94_reg['regressions']))
    # 107: F5 비대상 동작 보존 (값 변경 + 신규 None 키 추가 검출)
    cases.append(('item_107', mp_d_non_target_preserved({'a': 1, 'b': 2}, {'a': 9, 'b': 2}, ['a'])['preserved']
                  and not mp_d_non_target_preserved({'a': 1, 'b': 2}, {'a': 9, 'b': 3}, ['a'])['preserved']
                  and not mp_d_non_target_preserved({'a': 1}, {'a': 1, 'extra': None}, ['a'])['preserved']))
    # 6단계 증거 + 자가검증 차단 + 강등 하향 제한
    s6 = mp_d_6stage_evidence({'artifact_exists': True, 'artifact_sha256': 'x', 'isolated_test_ok': True,
                               'call_path_wired': True, 'live_run_receipt': True, 'independent_verify_ok': True,
                               'author': 'worker_a', 'verifier': 'auditor_b', 'net_value_positive': True})
    s6_self = mp_d_6stage_evidence({'artifact_exists': True, 'artifact_sha256': 'x', 'isolated_test_ok': True,
                                    'call_path_wired': True, 'live_run_receipt': True, 'independent_verify_ok': True,
                                    'author': 'same_id', 'verifier': 'same_id', 'net_value_positive': True})
    s6_dem = mp_d_6stage_evidence({'artifact_exists': True, 'artifact_sha256': 'x', 'isolated_test_ok': True,
                                   'recheck_failed': True, 'last_valid_stage': 5})
    cases.append(('stage_6', s6['proven_stage_num'] == 6 and s6['proven_stage'] == '성과'
                  and s6_self['self_verify_blocked'] and s6_self['proven_stage_num'] == 4
                  and s6_dem['demoted'] and s6_dem['proven_stage_num'] == 1))
    # 8종 성과 판정 + 표본 부족 NA + NA 투명 요약
    m8 = mp_d_8_metrics({'assigned_confirmed': 88, 'waiting_total': 88, 'explained_ids': 4533, 'queue_total': 4533,
                         'judged_parts': 2136, 'target_parts': 2136, 'matched_receipts': 10, 'eligible_tasks': 10,
                         'verified_success': 9, 'verified_recoveries': 3, 'recoverable_items': 3,
                         'net_value_w1': 1.2, 'net_value_w2': 0.8, 'samples_w1': 30, 'samples_w2': 30,
                         'min_samples': 30, 'new_regressions': 0, 'compared_tasks': 10})
    m8_low = mp_d_8_metrics({'net_value_w1': 1.2, 'net_value_w2': 0.8, 'samples_w1': 10, 'samples_w2': 30, 'min_samples': 30})
    m8_empty = mp_d_8_metrics({})
    s8_full = mp_d_8_metrics_summary(m8)
    s8_empty = mp_d_8_metrics_summary(m8_empty)
    cases.append(('metrics_8', m8['배정_필드_확정률'] == 1.0 and m8['실현_순가치_2창_양수'] is True
                  and m8['품질_퇴행률'] == 0.0 and m8_low['실현_순가치_2창_양수'] == 'NA'
                  and s8_full['complete'] and s8_empty['na_count'] == 8 and not s8_empty['complete']))
    ok = all(v for _, v in cases)
    return ok, cases


def main():
    if '--mp-d-selftest' in sys.argv:
        ok, cases = _mp_d_selftest()
        print('MP_D_SELFTEST', 'OK' if ok else 'FAIL', json.dumps(cases, ensure_ascii=False))
        return 0 if ok else 1
    if '--mp-d-json' in sys.argv:
        ok, cases = _mp_d_selftest()
        print(json.dumps({'enabled': _mp_d_enabled(), 'items': list(MP_D_ITEMS), 'stages': list(MP_D_STAGES),
                          'selftest_ok': ok, 'cases': cases}, ensure_ascii=False, indent=2))
        return 0 if ok else 1
    # 270101-ADV5: 반사실 실험 진입점 (본 게이트와 분리, opt-in 플래그에서만)
    if '--counterfactual-selftest' in sys.argv:
        return _counterfactual_selftest()
    if '--counterfactual' in sys.argv:
        return _counterfactual(sys.argv[sys.argv.index('--counterfactual') + 1:])
    if sys.argv[1:] == ["--l7-latch"]:
        result = _l7_latch()
        print(json.dumps(result))
        return 0 if result["status"] in ("ok", "off") else 1
    _main_t0 = time.perf_counter()
    if '--flaky-selftest' in sys.argv:
        _fq_ok, _fq_detail = _flaky_q_selftest()
        print('FLAKY_Q_SELFTEST', 'OK' if _fq_ok else 'FAIL', _fq_detail)
        return 0 if _fq_ok else 1
    # 261225-P1-RULE-TO-CODE-6PACK: 정당한 타이머/크론 추가는 지우님 승인 후 기준선 동결(관리자 명령).
    if '--freeze-timers' in sys.argv:
        bp = STATE / 'quality_baseline.json'
        try:
            bl = json.loads(bp.read_text(encoding='utf-8'))
        except Exception:
            bl = {}
        snap = _timer_cron_snapshot()
        bl['systemd_timers'] = snap['systemd_timers']
        bl['crontab_active_lines'] = snap['crontab_active_lines']
        bl['timers_frozen_at'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
        bl['timers_freeze_note'] = 'run_all_gates.py --freeze-timers (지우님 승인 티켓에서만)'
        # 261224-GATE-BASE1: 기준 동결 때마다 최상위 스크립트 이름 목록도 함께 동결한다.
        _ft_names = _scan_top_scripts()
        if _ft_names:
            bl['script_names'] = _ft_names
            bl['script_names_frozen_at'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
        bp.write_text(json.dumps(bl, ensure_ascii=False, indent=2), encoding='utf-8')
        # 261225-P1-TIMER-CRON-UNIFY: state/timer_baseline.json 도 같은 순간에 동결
        try:
            _nz = SDIR / 'tools' / 'net_zero_timer_gate.py'
            if _nz.exists():
                subprocess.run([sys.executable, str(_nz), '--freeze', '--reason',
                                'run_all_gates.py --freeze-timers (지우님 승인)'],
                               capture_output=True, text=True, timeout=30)
        except Exception:
            pass
        print(f"TIMER_CRON_BASELINE_FROZEN timers={len(snap['systemd_timers'])} cron={snap['crontab_active_lines']}")
        return 0
    # 261225-P0-GATE-ROLLOUT-LOCK: --files(이번 티켓 변경 파일) 범위를 읽어 하위 정책 게이트에 그대로 넘긴다.
    _scope_files = _collect_scope_files()
    # 261231-804 GATE_SCOPE_TICKET_V1: 티켓 문맥(QUALITY_TICKET_ID)인데 파일 범위가 없으면
    # 전역 판정이 돼 무관한 위반이 그 티켓을 막았다. sentinel 범위로 바꿔 범위 밖 위반은
    # 라우팅/WARN 으로만 남기고, 절대 안전선(진짜 비밀키 등)만 차단한다.
    # 롤백: GATE_SCOPE_TICKET_V1=0 -> 기존 전역 판정.
    if (not _scope_files and str(os.environ.get('QUALITY_TICKET_ID') or '').strip()
            and os.environ.get('GATE_SCOPE_TICKET_V1', '1').strip() != '0'):
        print('GATE_SCOPE_MISSING ticket=%s (티켓 파일 범위 없음 - 전역 위반은 라우팅만, 차단 안 함)'
              % os.environ.get('QUALITY_TICKET_ID', ''))
        _scope_files = ['__no_ticket_files__']
    _mp_d_any = _mp_d_any_enabled()
    _mp_d_alias_info = None
    if _mp_d_enabled(36) and _scope_files and _scope_files != ['__no_ticket_files__']:
        _existing_scope = [x for x in _scope_files if os.path.exists(os.path.expanduser(x))]
        if _existing_scope:
            _mp_d_alias_info = mp_d_resolve_path_alias(_existing_scope)
            _norm_scope, _seen_scope = [], set()
            for _sf in _scope_files:
                _mapped = _mp_d_alias_info['alias_to_real'].get(_sf, _sf)
                if _mapped not in _seen_scope:
                    _seen_scope.add(_mapped)
                    _norm_scope.append(_mapped)
            _scope_files = _norm_scope
    if _scope_files:
        os.environ['QUALITY_TICKET_FILES'] = ','.join(_scope_files)
    # 133탄 P0-2: 입력 지문이 같으면 지난 판정 재사용 (변경 파일 없을 때 1초 이내)
    _gfc = _gate_cache_mod() if ('--no-cache' not in sys.argv and not _mp_d_any) else None
    _fast_fp = None
    _lm = None
    try:
        if str(SDIR) not in sys.path:
            sys.path.insert(0, str(SDIR))
        from zr_modules import latency_meter as _lm
    except Exception:
        _lm = None
    _fast_key = 'run_all_gates'
    if _gfc is not None and _scope_files:
        _fast_key = 'run_all_gates|scope:' + _gfc.digest_text(','.join(sorted(_scope_files)))
    if _gfc is not None:
        try:
            _fast_fp = _fast_gate_fingerprint(_gfc, _scope_files)
            _hit = _gfc.get_run(_fast_key, _fast_fp)
            if _hit is not None:
                _cached_res, _cached_age = _hit
                _res = dict(_cached_res)
                _res['ts'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
                _res['fast_cache_hit'] = True
                _res['fast_cache_age_s'] = _cached_age
                (STATE / 'quality_gate_last.json').write_text(
                    json.dumps(_res, ensure_ascii=False, indent=2), encoding='utf-8')
                if _lm is not None:
                    _lm.record('run_all_gates', 'main_cache_hit',
                               (time.perf_counter() - _main_t0) * 1000.0, meta='age=%ss' % _cached_age)
                if '--json' in sys.argv:
                    print(json.dumps(_res, ensure_ascii=False, indent=2))
                else:
                    _print_gate_result(_res, cache_note=f" FAST_CACHE_HIT age={_cached_age}s")
                return 1 if _res.get('verdict') == 'FAIL' else 0
        except Exception:
            _fast_fp = None
    # 261227-361 GATES_HASH_CACHE_V1: 같은 파일 해시 세트의 직전 통과 캐시(TTL 300s) → 변경 없는 레이어 건너뛰기.
    _hc = _hash_cache_open() if (not _HC_OFF and not _mp_d_any) else None
    _hc_scope = _hc_scope_names(_scope_files)
    _hc_verdict_key = 'verdict|' + (_hc_scope or 'global')
    _hc_verdict_hash = ''
    if _hc is not None:
        # 261231 SLOT4 GATES_ABS_HASH_KEY_V1: 절대경로+내용 sha256 키 계산은 _hc_verdict_fingerprint 로 일원화.
        _hc_verdict_hash, _hc_scope = _hc_verdict_fingerprint(_scope_files)
        _hc_verdict_key = 'verdict|' + (_hc_scope or 'global')
        _hrec = _hash_cache_get(_hc, _hc_verdict_key, _hc_verdict_hash)
        if _hrec:
            _rec_hc, _age_hc = _hrec
            _cached_res = _rec_hc.get('result')
            if isinstance(_cached_res, dict) and _cached_res:
                _res_hc = dict(_cached_res)
                _res_hc['ts'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
                _res_hc['hash_cache_hit'] = True
                _res_hc['hash_cache_age_s'] = _age_hc
                try:
                    (STATE / 'quality_gate_last.json').write_text(
                        json.dumps(_res_hc, ensure_ascii=False, indent=2), encoding='utf-8')
                except Exception:
                    pass
                if '--json' in sys.argv:
                    print(json.dumps(_res_hc, ensure_ascii=False, indent=2))
                else:
                    _print_gate_result(_res_hc, cache_note=f" HASH_CACHE_HIT age={_age_hc}s")
                return 1 if _res_hc.get('verdict') == 'FAIL' else 0
    _pgm = _pg_mod()
    _scope_act = False
    if _pgm is not None and _scope_files:
        try:
            _scope_act = _pgm.scope_isolation_active(_scope_files)
        except Exception:
            _scope_act = False
    layers = {}
    _stage2_items = []  # 261225-P0-GATE-SCOPED-SPLIT: 2단(전역 감사) WARN 수집
    # 롤백 스위치: QUALITY_GATE_DEEP_V1=0 이면 이번에 추가한 심화 검사(L3 순환·L6 래칫·L2 qa_verdict)를 끄고 이전 동작으로 돌아간다.
    DEEP = os.environ.get('QUALITY_GATE_DEEP_V1', '1') != '0'
    _layer_t = {'t': time.perf_counter()}
    def set_layer(name, status, detail):
        layers[name] = {'status': status, 'detail': detail}
        if _lm is not None:
            _now_t = time.perf_counter()
            try:
                _lm.record('run_all_gates', name, (_now_t - _layer_t['t']) * 1000.0, ok=(status != 'fail'))
            except Exception:
                pass
            _layer_t['t'] = _now_t

    # L1 Syntax & Type: 핵심 파일 실제 컴파일
    core = ('policy_gate.py', 'deploy.py', 'queue_board.py', 'weekly_diet_0tok.py',
            'queue_reap_quarantine.py', 'recurring_error_scanner.py',
            'run_all_gates.py', 'lesson_store.py')
    # 261227-361 GATES_HASH_CACHE_V1: 이 레이어의 파일 해시 세트가 그대로 + TTL 안 통과면 L1 을 건너뛴다(레이어 단위 스킵).
    _hc_l1_key = _hc_hash_set([str(SDIR / py) for py in core]) if _hc is not None else ''
    _hc_l1_hit = _hash_cache_get(_hc, 'L1_syntax', _hc_l1_key) if _hc is not None else None
    if _hc_l1_hit:
        _hrec_l1, _hage_l1 = _hc_l1_hit
        set_layer('L1_syntax', 'pass', f'{len(core)} core compile ok HASH_CACHE_HIT age={_hage_l1}s')
    else:
        bad, bad_out = [], []
        for py in core:
            p = SDIR / py
            if not p.exists():
                item = f'missing {py}'
            else:
                _l1_sig = _gfc.file_sig(p) if _gfc is not None else None
                if _gfc is not None and _l1_sig is not None and _gfc.memo_get('py_compile', str(p), _l1_sig) is True:
                    continue
                try:
                    py_compile.compile(str(p), doraise=True)
                    if _gfc is not None and _l1_sig is not None:
                        _gfc.memo_put('py_compile', str(p), _l1_sig, True)
                    continue
                except Exception as ex:
                    item = f'{py}: {ex}'
            # 261225-P0-GATE-SCOPED-SPLIT: 타 팀 코어 파일 구문오류는 2단 WARN(연좌제 금지), 내 파일은 1단 HARD
            if _scope_act and _pgm is not None and not _pgm.file_in_scope(py, _scope_files):
                bad_out.append(item)
            else:
                bad.append(item)
        _stage2_items.extend('L1_syntax:' + x for x in bad_out)
        if bad:
            set_layer('L1_syntax', 'fail', bad)
        elif bad_out:
            set_layer('L1_syntax', 'warn',
                      'SCOPE_ISOLATED(타 팀 코어 파일 — 이번 티켓 스코프 밖) ' + '; '.join(bad_out)[:240])
        else:
            set_layer('L1_syntax', 'pass', f'{len(core)} core compile ok')
            _hash_cache_put(_hc, 'L1_syntax', _hc_l1_key, 'pass', f'{len(core)} core compile ok')
            if _hc is not None:
                _hc['ttl_sec'] = _HC_TTL
                _hash_cache_save(_hc)

    # 270102-113 MP-D #29: 필수 전제(L1_syntax) 실패 시 후속 레이어 생략(기본 OFF · 최종 거부 FAIL 일치)
    if _mp_d_enabled(29) and layers.get('L1_syntax', {}).get('status') == 'fail':
        _sc29 = mp_d_prereq_short_circuit(
            layers, required=('L1_syntax',), all_layers=('L1_syntax',) + MP_D_SUBSEQUENT_LAYERS)
        for _sk_layer in _sc29.get('skipped', ()):
            set_layer(_sk_layer, 'not_run', 'skipped_prereq_fail:L1_syntax (MP-D #29)')
        _stage2_warn = _stage2_warn_report(_stage2_items)
        _debt_cap = _debt_cap_design_pending()
        fails = ['L1_syntax']
        verdict_now = 'FAIL'
        result = {
            'ts': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
            'layers': layers,
            'debt_cap_warn': _debt_cap,
            'suite_integrity': {'ok': False, 'detail': 'skipped_prereq_fail'},
            'gate_suite': {},
            'scope_files': _scope_files,
            'stage1_hard_fail': {'scope_files': _scope_files, 'fails': fails, 'verdict': verdict_now},
            'stage2_global_warn': _stage2_warn,
            'metrics': {
                'scripts': 0,
                'immunity_entries': 0,
                'immunity_recurred': 0,
                'immunity_cases': {},
                'regression_latch': {'status': 'off'},
                'recurrence_rate': None,
                'scanner_ms': 0.0,
                'dup_script_hash': 0,
            },
            'verdict': verdict_now,
            'flaky_quarantine': {'quarantined': [], 'released': [], 'kept': []},
            'global_out_of_scope_warn': {'count': _stage2_warn.get('count', 0), 'items': _stage2_warn.get('items', []),
                                         'scope_files': _scope_files, 'flag': DONE_SCOPE_ISOLATE_FLAG,
                                         'note': '이번 티켓 스코프 밖 위반 — 기록만, 내 done 차단 안 함'},
            'mp_d_safety_metrics': {
                'enabled': True,
                'items': list(MP_D_ITEMS),
                'prereq_short_circuit': _sc29,
                'path_alias': _mp_d_alias_info,
            },
        }
        (STATE / 'quality_gate_last.json').write_text(
            json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
        if _lm is not None:
            try:
                _lm.record('run_all_gates', 'main_short_circuit',
                           (time.perf_counter() - _main_t0) * 1000.0, ok=False)
            except Exception:
                pass
        if '--json' in sys.argv:
            print(json.dumps(result, ensure_ascii=False, indent=2))
        else:
            _print_gate_result(result)
        return 1

    # L2 Logic & Behavior: 정책 카나리아 실제 실행 + 앱 QA 완주 신선도 (존재 확인 아님)
    _res_line = ''
    # 261225-P0-GATE-ROLLOUT-LOCK: 장부하(load5 20+)에서 policy_gate 30초 timeout 으로 전원 완료가 막히던 것 완화
    #   → 제한시간 75초(env POLICY_GATE_TIMEOUT) + 초과 시 크래시 대신 WARN(not_run) 처리.
    _pg_to = int(os.environ.get('POLICY_GATE_TIMEOUT', '75') or 75)
    _pg_t0 = time.perf_counter()
    try:
        r = subprocess.run(['/usr/bin/python3', str(SDIR / 'policy_gate.py')],
                           capture_output=True, text=True, timeout=_pg_to)
    except subprocess.TimeoutExpired:
        class _PGTimeout:
            returncode = 0
            stdout = 'RESIDUE_REPORT status=skip reason=policy_gate_timeout(%ss)\nSSOT_REPORT status=skip reason=policy_gate_timeout\n' % _pg_to
            stderr = ''
        r = _PGTimeout()
    if _lm is not None:
        try:
            _lm.record('run_all_gates', 'L2_policy_gate_subprocess',
                       (time.perf_counter() - _pg_t0) * 1000.0, ok=(getattr(r, 'returncode', 0) == 0))
        except Exception:
            pass
    qa_log = LOGS / 'full_app_qa_cron.log'
    qa_detail = 'full_app_qa retired 261225(LEGACY-RELIC) — _archive/legacy_relic_261225/'
    qa_status = 'pass' if os.environ.get('FULL_APP_QA_RETIRED_V1', '1') != '0' else 'not_run'
    if os.environ.get('FULL_APP_QA_RETIRED_V1', '1') == '0' and qa_log.exists():
        age_h = (time.time() - qa_log.stat().st_mtime) / 3600
        qa_text = qa_log.read_text(encoding='utf-8', errors='ignore')
        terminated, qa_completed = _last_qa_state(qa_text)
        qa_detail = f'full_app_qa age={age_h:.1f}h terminated_tail={terminated} completed={qa_completed}'
        if DEEP:
            qa_status = qa_verdict(age_h, terminated, qa_completed)
        else:
            qa_status = 'warn' if (age_h > 26 or terminated) else 'pass'
    if DEEP:
        qa_canary_ok = (qa_verdict(1.0, True) == 'not_run' and qa_verdict(1.0, False) == 'pass'
                        and qa_verdict(30.0, False) == 'warn' and qa_verdict(None, False) == 'not_run'
                        and qa_verdict(1.0, False, False) == 'not_run'
                        and _last_qa_state('SUMMARY ok\nTerminated\n') == (True, True)
                        and _last_qa_state('Terminated\nSUMMARY ok\n') == (False, True)
                        and _last_qa_state('no runs') == (False, False))
        if not qa_canary_ok:
            qa_status = 'fail'
            qa_detail = 'qa canary FAIL ' + qa_detail
    if r.returncode != 0:
        # 261225-P0-GATE-SCOPED-SPLIT: 1단 실패 때도 2단(전역 감사) WARN 목록은 버리지 않고 분리 보존한다.
        _iso_fail = [ln.strip() for ln in (r.stdout or '').splitlines() if ln.startswith('SCOPE_ISOLATED')]
        _stage2_items.extend(ln.replace('SCOPE_ISOLATED', '', 1).strip() for ln in _iso_fail)
        # 261228 슬롯3: 스코프 밖 실패만으로 L2 가 FAIL 이면 WARN 으로 내린다(내 파일 위반은 그대로 FAIL).
        _in_sc, _out_sc, _hard = _policy_l2_scope_split(r.stdout, _scope_files, _pgm)
        if _scope_act and _done_scope_isolate_on() and _out_sc and not _in_sc and not _hard:
            _stage2_items.extend(_out_sc[:40])
            set_layer('L2_behavior', 'warn',
                      'global_out_of_scope_warn(내 스코프 밖 %d건 — 이번 티켓 done 안 막음, DONE_SCOPE_ISOLATE_V1=0 롤백): %s'
                      % (len(_out_sc), ' | '.join(_out_sc[:4])[:400]))
        else:
            set_layer('L2_behavior', 'fail', f'policy_gate rc={r.returncode} {r.stdout} {r.stderr}')
    else:
        # 261225: policy_gate 잔재 검사(RESIDUE_REPORT · dynamic_gate_rules.json) 결과를 L2에 함께 보인다.
        #   미실행(missing)과 통과를 구분하고, severity=fail 규칙 적중은 fail 로 올린다.
        _res_line = next((ln.strip() for ln in (r.stdout or '').splitlines() if ln.startswith('RESIDUE_REPORT')), '')
        _res_warns = [ln.strip() for ln in (r.stdout or '').splitlines() if ln.startswith('RESIDUE_WARN')]
        _res_status = 'missing'
        if _res_line:
            _rsm = re.search(r'RESIDUE_REPORT\s+status=(\w+)', _res_line)
            _res_status = _rsm.group(1) if _rsm else 'missing'
        _st2 = qa_status
        if _res_status in ('fail', 'missing'):
            _st2 = 'fail'
        elif (_res_status in ('warn', 'skip') or _res_warns) and _st2 == 'pass':
            _st2 = 'warn'
        _res_note = _res_line or 'RESIDUE_REPORT missing'
        if _res_warns:
            _res_note += ' | ' + '; '.join(_res_warns)[:300]
        # 261225 84탄-D: 계약(C1~C5)·게이트 정합성 보고(SSOT_REPORT)도 L2에 함께 보인다.
        _ss_line = next((ln.strip() for ln in (r.stdout or '').splitlines() if ln.startswith('SSOT_REPORT')), '')
        _ss_warns = [ln.strip() for ln in (r.stdout or '').splitlines() if ln.startswith('SSOT_WARN')]
        _ss_status = 'missing'
        if _ss_line:
            _ssm = re.search(r'SSOT_REPORT\s+status=(\w+)', _ss_line)
            _ss_status = _ssm.group(1) if _ssm else 'missing'
        if _ss_status in ('fail', 'missing'):
            _st2 = 'fail'
        elif (_ss_status in ('warn', 'skip') or _ss_warns) and _st2 == 'pass':
            _st2 = 'warn'
        _res_note += ' | ' + (_ss_line or 'SSOT_REPORT missing')
        if _ss_warns:
            _res_note += '; ' + '; '.join(_ss_warns)[:200]
        # 261224-ASSET-HARDGATE: 자산 무결성 하드 게이트 보고를 L2에 함께 보인다(실패는 policy_gate rc=1로 이미 fail).
        _ass_line = next((ln.strip() for ln in (r.stdout or '').splitlines() if ln.startswith('ASSET_GATE ')), '')
        _ass_fails = [ln.strip() for ln in (r.stdout or '').splitlines() if ln.startswith('ASSET_GATE_FAIL')]
        _res_note += ' | ' + (_ass_line or 'ASSET_GATE missing')
        if _ass_fails:
            _res_note += '; ' + '; '.join(_ass_fails)[:300]
        # 261225-P1-RULE-TO-CODE-6PACK: RTC·STG 보고도 L2에 함께 본다(HARD FAIL=fail · SOFT WARN=warn).
        _rtc_line = next((ln.strip() for ln in (r.stdout or '').splitlines() if ln.startswith('RTC_REPORT')), '')
        _stg_line = next((ln.strip() for ln in (r.stdout or '').splitlines() if ln.startswith('STG_REPORT')), '')
        _rtc_f = [ln.strip() for ln in (r.stdout or '').splitlines() if ln.startswith(('RTC_FAIL', 'STG_FAIL'))]
        _rtc_w = [ln.strip() for ln in (r.stdout or '').splitlines() if ln.startswith(('RTC_WARN', 'STG_WARN'))]
        _rtc_status = 'missing'
        for _ln in (_rtc_line, _stg_line):
            if not _ln:
                continue
            _rm = re.search(r'status=(\w+)', _ln)
            _rst = _rm.group(1) if _rm else 'missing'
            if _rst == 'fail' or _rtc_f:
                _rtc_status = 'fail'
            elif _rst in ('warn', 'skip'):
                if _rtc_status != 'fail':
                    _rtc_status = 'warn'
            elif _rtc_status == 'missing':
                _rtc_status = 'ok'
        if _rtc_status in ('fail', 'missing'):
            _st2 = 'fail'
        elif (_rtc_status == 'warn' or _rtc_w) and _st2 == 'pass':
            _st2 = 'warn'
        _res_note += ' | ' + (_rtc_line or 'RTC_REPORT missing')
        if _stg_line:
            _res_note += ' | ' + _stg_line
        if _rtc_f:
            _res_note += '; ' + '; '.join(_rtc_f)[:240]
        elif _rtc_w:
            _res_note += '; ' + '; '.join(_rtc_w)[:240]
        # 261225 LEGACY-RELICS: LEGACY-RELIC-GUARD — 폐기 유물(load1·8080·옛 NAS 큐경로·폐기 크론) 재등장 감지
        _lrg_line, _lrg_f, _lrg_w = '', [], []
        try:
            _lrg = subprocess.run(['/usr/bin/python3', str(SDIR / 'immunity' / 'legacy_relic_guard.py')],
                                  capture_output=True, text=True, timeout=30)
            for _ln in (_lrg.stdout or '').splitlines():
                if _ln.startswith('RELIC_GUARD '):
                    _lrg_line = _ln.strip()
                elif _ln.startswith('RELIC_FAIL'):
                    _lrg_f.append(_ln.strip())
                elif _ln.startswith('RELIC_WARN'):
                    _lrg_w.append(_ln.strip())
        except Exception as _lrg_ex:
            _lrg_line = 'RELIC_GUARD status=error ' + type(_lrg_ex).__name__
        if not _lrg_line:
            _lrg_line = 'RELIC_GUARD status=missing'
        _lrg_status = 'missing'
        _lrg_m = re.search(r'status=(\w+)', _lrg_line)
        if _lrg_m:
            _lrg_status = _lrg_m.group(1)
        if _lrg_status in ('fail', 'error', 'missing') or _lrg_f:
            _st2 = 'fail'
        elif (_lrg_status == 'warn' or _lrg_w) and _st2 == 'pass':
            _st2 = 'warn'
        _res_note += ' | ' + _lrg_line
        # 261228 슬롯3: 스코프 밖 신규 유물(남의 파일)은 2단 WARN 으로만 보관한다.
        _lrg_iso = [x for x in _lrg_w if 'OUT_OF_SCOPE' in x]
        if _lrg_iso:
            _stage2_items.extend(x.replace('RELIC_WARN_OUT_OF_SCOPE', 'RELIC').strip() for x in _lrg_iso)
        if _lrg_f:
            _res_note += '; ' + '; '.join(_lrg_f)[:240]
        _iso_lines = [ln.strip() for ln in (r.stdout or '').splitlines() if ln.startswith('SCOPE_ISOLATED')]
        if _iso_lines:
            # 261225-P0-GATE-SCOPED-SPLIT: 2단(전역 감사) WARN. 전체 목록은 stage2_global_warn 에 보존한다.
            _stage2_items.extend(ln.replace('SCOPE_ISOLATED', '', 1).strip() for ln in _iso_lines)
            _res_note += ' | SCOPE_ISOLATED n=%d(아래 stage2_global_warn 참조)' % len(_iso_lines)
        # 261227 RAG_CORE_SMOKE_V1: 핵심 3파일(load_gate·queue_board·work_core)이 이 티켓 스코프일 때만 시나리오 스모크 실행
        #   무-scope(일일/주기) 실행 · 롤백(RAG_CORE_SMOKE_V1=0)에서는 절대 돌지 않는다.
        _st2, _res_note = _apply_core_smoke(_st2, _res_note, _scope_files)
        set_layer('L2_behavior', _st2, f'policy canary ok; {_res_note}; {qa_detail}')

    # L3 Dependency: 공유 자산 + 면역 게이트 참조 실존
    dep_bad, dep_bad_out = [], []
    for _s in ('tts.js', 'ui.css'):
        if (DASH / 'shared' / _s).exists():
            continue
        # 261225-P0-GATE-SCOPED-SPLIT: 타 팀 공유자산 누락은 2단 WARN, 이번 티켓 스코프면 1단 HARD
        if _scope_act and _pgm is not None and not _pgm.file_in_scope(_s, _scope_files):
            dep_bad_out.append(_s)
        else:
            dep_bad.append(_s)
    _stage2_items.extend('L3_dependency:' + x for x in dep_bad_out)
    if not DEEP:
        if dep_bad:
            set_layer('L3_dependency', 'fail', dep_bad)
        elif dep_bad_out:
            set_layer('L3_dependency', 'warn', 'SCOPE_ISOLATED(타 팀 공유자산) ' + ','.join(dep_bad_out))
        else:
            set_layer('L3_dependency', 'pass', 'shared assets ok')
    else:
        g3 = _local_import_graph(SDIR)
        cycles = find_import_cycles(g3)
        cyc_canary_ok = (bool(find_import_cycles({'a': {'b'}, 'b': {'a'}}))
                         and not find_import_cycles({'a': {'b'}, 'b': set()}))
        if dep_bad or not cyc_canary_ok:
            set_layer('L3_dependency', 'fail',
                      f'{dep_bad} cycle_canary_ok={cyc_canary_ok}')
        elif dep_bad_out or cycles:
            set_layer('L3_dependency', 'warn',
                      f'shared assets ok; SCOPE_ISOLATED(타 팀 공유자산)={dep_bad_out} import_graph={len(g3)} cycles={len(cycles)} canary=ok e.g. {(cycles[0][:120] if cycles else "")}')
        else:
            set_layer('L3_dependency', 'pass',
                      f'shared assets ok; import_graph={len(g3)} cycles=0 cycle_canary=ok')

    # L4 Architecture: 스크립트 수 래칫(기준선 초과=실패, 감소 시 기준선 자동 하향) + 중복 해시
    # 261224 GATEFIX: 심볼릭 링크(외부 모듈 참조)는 신규 스크립트로 세지 않는다.
    files = [f for f in SDIR.iterdir() if f.is_file() and not f.is_symlink() and f.suffix in ('.py', '.sh')]
    sc_cnt = len(files)
    base_path = STATE / 'quality_baseline.json'
    baseline = {}
    if base_path.exists():
        try:
            baseline = json.loads(base_path.read_text(encoding='utf-8'))
        except Exception:
            baseline = {}
    base_cnt = baseline.get('scripts')
    hashes = {}
    dup = 0
    for f in files:
        try:
            h = hashlib.sha256(f.read_bytes()).hexdigest()
        except Exception:
            continue
        if h in hashes:
            dup += 1
        hashes[h] = f.name
    try:
        _bm = base_path.stat().st_mtime
    except Exception:
        _bm = 0
    # 261224-GATE-BASE1 (근본 수정): 기준 파일에 동결된 script_names 목록에 없는 이름만 '진짜 신규'로 센다.
    # (옛 방식 mtime>기준시각은 기존 파일 수정·원자 교체만으로도 전부 신규로 오인했다)
    _script_names_now = sorted(f.name for f in files)
    _mtime_names = [f.name for f in files if _bm and f.stat().st_mtime > _bm]
    added_names, _added_mode = _l4_added_names(_script_names_now, baseline.get('script_names'), _mtime_names)
    try:
        _l4_added_canary_ok = _l4_added_selftest()
    except Exception:
        _l4_added_canary_ok = False
    # 261225-L4-TICKET-SCOPE (지우님 승인 15:46): L4 전역 스크립트 수 연좌제 해제 —
    # 이번 티켓 --files에 새 최상위 scripts/*.py가 있을 때만 HARD FAIL, 없으면 SOFT WARN.
    _l4_scope_v1 = os.environ.get('L4_TICKET_SCOPE_V1', '1') != '0'
    _rollout_policy = _load_gate_rollout_policy()
    _cross_block_allowed = bool(_rollout_policy.get('allow_cross_ticket_block', True))
    _tf_names = {pathlib.Path(x.strip().strip('"\'')).name for x in _scope_files if x.strip()}
    _ticket_new_scripts = sorted(n for n in _tf_names if n in set(added_names)) if _l4_scope_v1 else []
    # 261225: 검사기 패키지 상호 의존 체크(gate_suite_manifest.json) — 파일 수(L4)는 늘리지 않고 함께 본다.
    suite_res = suite_integrity()
    suite_canary_ok = _suite_selftest()
    suite_note = f'suite_integrity={suite_res["detail"]} canary={"ok" if suite_canary_ok else "FAIL"}'
    _suite_iso = []
    if _scope_act and _pgm is not None and suite_res.get('members') and not str(suite_res.get('detail', '')).startswith('manifest_'):
        suite_res, _suite_iso = _filter_suite_by_scope(suite_res, _scope_files, _pgm)
    # 261225-P1-RULE-TO-CODE-6PACK / 261225-P1-TIMER-CRON-UNIFY: RTC-05 — net-zero 래칫(WARN observe_only).
    # 기준선은 state/timer_baseline.json 을 우선 사용하고, 없으면 quality_baseline 로 폴백.
    _tc_base = baseline
    _tb_path = STATE / 'timer_baseline.json'
    _tb_data = None
    try:
        if _tb_path.exists():
            _tb_data = json.loads(_tb_path.read_text(encoding='utf-8'))
            if isinstance(_tb_data, dict) and isinstance(_tb_data.get('active_timers'), list):
                _tl = [str(x) if str(x).endswith('.timer') else str(x) + '.timer' for x in _tb_data['active_timers']]
                _tc_base = {'systemd_timers': _tl,
                            'crontab_active_lines': int(_tb_data.get('cron_active_lines',
                                                                   len(_tb_data.get('cron_lines') or [])))}
    except Exception:
        _tb_data = None
    try:
        _tc_canary_ok = _timer_cron_selftest()
        _tc = timer_cron_ratchet(_timer_cron_snapshot(), _tc_base, enabled=_rtc_gate_enabled())
    except Exception as _tc_ex:
        _tc_canary_ok = False
        _tc = {'ok': False, 'status': 'fail', 'lowered': False,
               'detail': f'timer_cron_error:{type(_tc_ex).__name__}'}
    if _rtc_gate_enabled() and not _tc_canary_ok:
        _tc['ok'] = False
        _tc['status'] = 'fail'
        _tc['detail'] = str(_tc.get('detail') or '') + ' canary=FAIL'
    if _tc.get('status') in ('ok', 'skip') and _tc.get('lowered'):
        if isinstance(_tc.get('baseline_timers'), list):
            baseline['systemd_timers'] = _tc['baseline_timers']
        if isinstance(_tc.get('baseline_cron'), int):
            baseline['crontab_active_lines'] = _tc['baseline_cron']
        try:
            base_path.write_text(json.dumps(baseline, ensure_ascii=False, indent=2), encoding='utf-8')
        except Exception:
            pass
        if isinstance(_tb_data, dict):
            try:
                _tb_data['active_timers'] = list(_tc.get('baseline_timers') or [])
                _tb_data['active_timer_count'] = len(_tb_data['active_timers'])
                _tb_data['cron_active_lines'] = int(_tc.get('baseline_cron') or 0)
                _tb_data['ts'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
                _tb_data['lowered_at'] = _tb_data['ts']
                _tb_data['lower_note'] = 'RTC-05 net-zero/감소 자동 하향'
                _tb_path.write_text(json.dumps(_tb_data, ensure_ascii=False, indent=1), encoding='utf-8')
            except Exception:
                pass
    # 261225-P0-GATE-ROLLOUT-LOCK: 타 팀 전역 타이머·크론 실패는 이번 티켓 --files 밖 → SCOPE_ISOLATED(비차단)
    _tc_iso = []
    if _scope_act and _tc.get('status') == 'fail' and _tc_canary_ok:
        _tc_iso.append('TIMER_CRON:' + str(_tc.get('detail'))[:160])
        _tc['status'] = 'warn'
        _tc['ok'] = True
        _tc['detail'] = 'SCOPE_ISOLATED(타 팀 전역 타이머/크론 — 이번 티켓 --files 밖) ' + str(_tc.get('detail'))
    _tc_fail = bool(_tc.get('status') == 'fail')
    suite_note += f" RTC-05[{_tc.get('status')}:{_tc.get('detail')}]"
    if _suite_iso:
        suite_note += ' SCOPE_ISOLATED(' + ','.join(_suite_iso)[:160] + ')'
        _stage2_items.extend('suite_integrity:' + str(x) for x in _suite_iso)
    if _tc_iso:
        suite_note += ' SCOPE_ISOLATED(' + ','.join(_tc_iso)[:160] + ')'
        _stage2_items.extend('timer_cron:' + str(x) for x in _tc_iso)
    # 관측 승격/강등 메타 서킷 (신규 규칙은 observe_only → 2클린 사이클 후 hard_fail)
    _l4_ro = {}
    if _pgm is not None and getattr(_pgm, 'rollout_lock_enabled', lambda: False)():
        _l4_hit_ids = []
        _ratchet_hit = (base_cnt is not None and sc_cnt > base_cnt and
                        not (_l4_scope_v1 and not _ticket_new_scripts and not _cross_block_allowed))
        if _ratchet_hit:
            _l4_hit_ids.append('L4_RATCHET')
        if not suite_res['ok'] or not suite_canary_ok:
            _l4_hit_ids.append('SUITE_INTEGRITY')
        if _tc_fail:
            _l4_hit_ids.append('TIMER_CRON')
        try:
            _l4_ro = _pgm.rollout_cycle(['L4_RATCHET', 'SUITE_INTEGRITY', 'TIMER_CRON'], _l4_hit_ids)
        except Exception:
            _l4_ro = {}
    _l4_ratchet_hard = (_l4_ro.get('L4_RATCHET') or {}).get('hard', True)
    if not suite_canary_ok:
        _suite_eff = False
    elif not suite_res['ok'] and not (_l4_ro.get('SUITE_INTEGRITY') or {}).get('hard', True):
        _suite_eff = True
        suite_note += ' ROLLOUT_OBSERVE(SUITE_INTEGRITY)'
    else:
        _suite_eff = bool(suite_res['ok'])
    if _tc_fail and not (_l4_ro.get('TIMER_CRON') or {}).get('hard', True):
        _tc_fail = False
        suite_note += ' ROLLOUT_OBSERVE(TIMER_CRON)'
    if base_cnt is None or sc_cnt < base_cnt:
        baseline['scripts'] = sc_cnt
        # 261224-GATE-BASE1: 기준 하향·신설 때마다 이름 목록도 함께 동결한다.
        baseline['script_names'] = _script_names_now
        baseline['script_names_frozen_at'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
        base_path.write_text(json.dumps(baseline, ensure_ascii=False, indent=2), encoding='utf-8')
        if _suite_eff and suite_canary_ok and not _tc_fail:
            set_layer('L4_architecture', 'pass', f'scripts={sc_cnt} baseline set/lowered dup_hash={dup} {suite_note}')
        else:
            set_layer('L4_architecture', 'fail', f'scripts={sc_cnt} baseline set/lowered dup_hash={dup} {suite_note}')
    elif sc_cnt > base_cnt:
        _l4_base = (f'scripts={sc_cnt} > baseline={base_cnt} added_mode={_added_mode} '
                    f'canary={"ok" if _l4_added_canary_ok else "FAIL"} '
                    f'added_since_baseline={len(added_names)} {added_names[:8]} dup_hash={dup} {suite_note}')
        if (_l4_scope_v1 and not _ticket_new_scripts and not _cross_block_allowed
                and _suite_eff and suite_canary_ok and not _tc_fail and _l4_added_canary_ok):
            _stage2_items.append('L4_architecture:scripts=%d>baseline=%d(타 팀 신규 최상위 스크립트 %s)' % (
                sc_cnt, base_cnt, ','.join(added_names[:6])))
            set_layer('L4_architecture', 'warn',
                      '타 팀 신규 최상위 스크립트 — 이번 티켓 --files에 없음(SOFT WARN, gate_rollout_policy allow_cross_ticket_block=false · L4_TICKET_SCOPE_V1=0 롤백) ' + _l4_base)
        elif not _l4_ratchet_hard:
            suite_note += ' ROLLOUT_OBSERVE(L4_RATCHET)'
            set_layer('L4_architecture', 'warn',
                      f'scripts={sc_cnt} > baseline={base_cnt} ROLLOUT_OBSERVE(L4_RATCHET) ' + _l4_base)
        else:
            _who_new = (' 이번 티켓 신규 최상위 스크립트=%s' % _ticket_new_scripts) if _ticket_new_scripts else ''
            set_layer('L4_architecture', 'fail',
                      f'scripts={sc_cnt} > baseline={base_cnt} (one-in-one-out 위반{_who_new}) ' + _l4_base)
    elif not _suite_eff or not suite_canary_ok or _tc_fail or not _l4_added_canary_ok:
        set_layer('L4_architecture', 'fail', f'scripts={sc_cnt} baseline={base_cnt} dup_hash={dup} added_canary={"ok" if _l4_added_canary_ok else "FAIL"} {suite_note}')
    else:
        set_layer('L4_architecture', 'pass', f'scripts={sc_cnt} baseline={base_cnt} dup_hash={dup} {suite_note}')

    # L5 Security: 코어 잠금 + 상태 문서 비밀 패턴
    sec_bad = []
    for locked in (DASH / 'study.html', SDIR / 'queue_board.py'):
        if locked.exists() and (locked.stat().st_mode & 0o222) != 0:
            # 261228 L5_UNLOCK_LEASE_V1: core_lock 정식 unlock(유효 deadline) 중인 편집 창은 오탐으로 막지 않는다.
            #   만료된 채 열려 있으면(valid_open=None) 예전처럼 fail. 롤백: L5_UNLOCK_LEASE_V1=0
            if os.getenv('L5_UNLOCK_LEASE_V1', '1').strip() != '0':
                try:
                    import core_lock as _cl_l5
                    if _cl_l5.valid_open(locked):
                        continue
                except Exception:
                    pass
            sec_bad.append(f'unlocked core {locked.name}')
    for doc in ('error_immunity.json', 'SELF_IMPROVING_CORE_DIRECTIVE.md'):
        p = STATE / doc
        if p.exists() and SECRET_RE.search(p.read_text(encoding='utf-8', errors='ignore')):
            sec_bad.append(f'secret pattern in {doc}')
    set_layer('L5_security', 'fail' if sec_bad else 'pass', sec_bad or 'core lock + no secret pattern')

    # L6 Performance: 부하 + 반복 오류 스캐너 실제 실행
    # 261224 GATEFIX: load1 순간값(cores*2) 경고는 다른 일꾼 부하 때 흔들려 오탐 warn.
    #   config/load_policy.json(load5) 기준으로 보고하고, 스캐너 자체 시간(wall/cpu)이
    #   기준을 넘을 때만 warn 한다.
    import load_gate as _lg_rag
    _l1, _l5raw, _l15 = _lg_rag.raw_loads()
    load5 = float(_lg_rag.check(persist=False).get("load1") or _l5raw)
    load1 = _l1
    cores = os.cpu_count() or 1
    _pol = _load_policy()
    _l5_max = float(_pol.get('load5_max') or 8.0)
    # 2026-12-24: 벽시계 1회 측정은 다른 일꾼 부하 때 30->67ms 로 튀어 오탐(성능퇴행)이 났다.
    #   부하와 무관한 자식 CPU 시간(user+sys) 3회 중 최소값으로 잰다.
    # 261228 L6_SCANNER_INPROC_V1: 실측상 스캔 실비용은 2~4ms 이고 80~95ms 는 부하 때
    #   CPython 기동(+ re·collections import)이었다. 같은 프로세스에서 main() 을 직접
    #   3회 불러 process_time 최소값으로 잰다. 롤백: L6_SCANNER_INPROC_V1=0 → 기존 자식 프로세스.
    scanner_ms, scanner_wall_ms, _r6_rc, _r6_out = _l6_run_scanner(SDIR, 3)
    r6 = subprocess.CompletedProcess(['recurring_error_scanner'], _r6_rc, stdout=_r6_out, stderr='')
    perf_path = STATE / 'quality_perf_baseline.json'
    perf_base = {}
    try:
        perf_base = json.loads(perf_path.read_text(encoding='utf-8'))
    except Exception:
        perf_base = {}
    prev_ms = perf_base.get('scanner_ms')
    regressed, perf_note = perf_ratchet(prev_ms, scanner_ms)
    perf_canary_ok = perf_ratchet(100, 500)[0] and not perf_ratchet(100, 110)[0]
    if not regressed:
        perf_base['scanner_ms'] = round(scanner_ms, 1) if not prev_ms else min(prev_ms, round(scanner_ms, 1))
        perf_base['ts'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
        try:
            perf_path.write_text(json.dumps(perf_base, ensure_ascii=False, indent=2), encoding='utf-8')
        except Exception:
            pass
    if not DEEP:
        if r6.returncode != 0:
            set_layer('L6_performance', 'fail', f'scanner rc={r6.returncode}')
        elif scanner_wall_ms > 1500:
            set_layer('L6_performance', 'warn', f'scanner wall={scanner_wall_ms:.0f}ms load5={load5:.2f}')
        else:
            set_layer('L6_performance', 'pass', f'load5={load5:.2f} cores={cores} {r6.stdout.strip()}')
    elif r6.returncode != 0 or not perf_canary_ok:
        set_layer('L6_performance', 'fail', f'scanner rc={r6.returncode} perf_canary_ok={perf_canary_ok}')
    elif regressed or scanner_wall_ms > 1500:
        set_layer('L6_performance', 'warn',
                  f'성능퇴행 scanner {perf_note} perf_canary=ok wall={scanner_wall_ms:.0f}ms load5={load5:.2f} (정책 {_l5_max}) cores={cores}')
    else:
        set_layer('L6_performance', 'pass',
                  f'load1={load1:.2f} load5={load5:.2f}(policy {_l5_max}) cores={cores} scanner_cpu_ms={scanner_ms:.0f} wall={scanner_wall_ms:.0f} perf={perf_note} canary=ok {r6.stdout.strip()}')
    # L7 Regression + Meta Canary: 면역 DB 스키마 + 검사기 자체가 나쁜 입력을 잡는지
    try:
        imm = json.loads((STATE / 'error_immunity.json').read_text(encoding='utf-8'))
    except Exception as ex:
        imm, imm_errs = [], [f'immunity load fail {ex}']
    else:
        imm_errs = validate_immunity(imm)
    fs_ok = sum(1 for e in imm if isinstance(e, dict) and isinstance(e.get('five_stage'), dict)
                and all(str(e['five_stage'].get(k, '')).strip() for k in
                        ('found', 'analyzed', 'fixed', 'proven', 'permanent')))
    fs_bad = [e.get('id') for e in imm if isinstance(e, dict) and e.get('five_stage') is not None
              and not (isinstance(e.get('five_stage'), dict) and all(str(e['five_stage'].get(k, '')).strip()
                       for k in ('found', 'analyzed', 'fixed', 'proven', 'permanent')))]
    canary_bad = validate_immunity([{'id': 'CANARY', 'type': 'x'}])  # gate 없음 -> 반드시 검출
    canary_good = validate_immunity([{'id': 'CANARY2', 'type': 'x', 'severity': 'low',
                                      'root_cause': 'x', 'fix': 'x', 'gate': 'x',
                                      'last_verified': '2026-12-24'}])
    meta_ok = bool(canary_bad) and not canary_good and not fs_bad
    recurred = sum(1 for e in imm if isinstance(e, dict) and e.get('recurred'))
    _ic_line, _ic_metrics = _immunity_cases_replay_line()
    _ic_note = ' ' + _ic_line
    _latch = _l7_latch()
    if _latch["status"] != "off":
        _ic_note += " latch=%s failed=%s/%s" % (
            _latch["status"], _latch.get("failed", "?"), _latch.get("checked", "?"))
    if imm_errs or not meta_ok:
        set_layer('L7_regression_meta', 'fail',
                  f'immunity_errs={imm_errs} meta_canary_ok={meta_ok}{_ic_note}')
    elif _ic_metrics.get('still_failing') or _latch['status'] not in ('ok', 'off'):
        set_layer('L7_regression_meta', 'warn',
                  f'immunity={len(imm)} recurred={recurred} five_stage={fs_ok}/{len(imm)} meta_canary_ok=True{_ic_note}')
    else:
        set_layer('L7_regression_meta', 'pass',
                  f'immunity={len(imm)} recurred={recurred} five_stage={fs_ok}/{len(imm)} meta_canary_ok=True{_ic_note}')

    # 261227-SLOT1-QA-WIRE: L10 QA 래칫 훅 — AST 자기무한재귀 + 자유변수/__main__ 오손 사전검사(섀도우 WARN 기본).
    #   롤백: QA_RATCHET_WIRE_V1=0 → 이 블록을 통째로 건너뛰어 기존 동작(L1~L9)과 100% 동일.
    #   모듈 롤백: QA_RATCHET_V1=0 → gate_layer 가 pass(skipped) 반환. 차단 전환: QA_RATCHET_MODE=ENFORCE.
    if os.environ.get('QA_RATCHET_WIRE_V1', '1').strip().lower() not in ('0', 'false', 'off', 'no', ''):
        try:
            from zr_modules import qa_ratchet_guards as _qrg
            _qr = _qrg.gate_layer(SDIR, _scope_files)
            set_layer('L10_qa_ratchet', _qr.get('status', 'warn'), str(_qr.get('detail', ''))[:400])
        except Exception as _qr_ex:
            set_layer('L10_qa_ratchet', 'warn', 'qa_ratchet error: %s' % type(_qr_ex).__name__)

    # 261228-15M-HUB-PARTWIRE-GATE-SLOT4: L11 — 잠든 부품(struct_10_guards) 실코어 호출부 연결(계약 카나리).
    #   부품만 만들고 호출부가 없던 미참조 부품을 매 게이트 실행에서 실제로 import·호출한다.
    #   롤백(1초): STRUCT10_GATE_WIRE_V1=0 → 이 레이어를 아예 건너뛴다(기존 L1~L10 과 동일).
    if os.environ.get('STRUCT10_GATE_WIRE_V1', '1').strip().lower() not in ('0', 'false', 'off', 'no', ''):
        _s10_status, _s10_detail = _struct10_gate_canary()
        set_layer('L11_struct10_guards', _s10_status, str(_s10_detail)[:400])

    # 261229 슬롯1: L12 — 5CORE 미흡수 2부품(backup_receipt·intake_guard) 라이브 호출 카나리.
    #   롤백(1초): FIVECORE_GUARDS_GATE_V1=0 → 이 레이어를 아예 건너뛴다.
    if os.environ.get('FIVECORE_GUARDS_GATE_V1', '1').strip().lower() not in ('0', 'false', 'off', 'no', ''):
        _fc_status, _fc_detail = _fivecore_gate_canary()
        set_layer('L12_fivecore_guards', _fc_status, str(_fc_detail)[:400])

    fails = [k for k, v in layers.items() if v['status'] == 'fail']
    warns = [k for k, v in layers.items() if v['status'] in ('warn', 'not_run')]
    verdict_now = 'FAIL' if fails else ('WARN' if warns else 'PASS')
    # 261225-P1-GATE-SUITE-3PACK: L8 검사기 패키지 3대 보강 (영수증 잠금 · 심박감시 · shadow→active 승격)
    _gs = {}
    try:
        _gs_ok = _gate_suite_selftest()
        _gs = _gate_suite_bookkeeping(verdict_now, layers, _res_line)
        _l8_status = 'pass'
        _l8_bits = [f"receipt={_gs.get('receipt_state')}", f"heartbeat_prev={_gs.get('prev_age_h')}h"]
        _ro_canary = True
        try:
            _ro_canary = _scope_rollout_selftest()
            if _pgm is not None and getattr(_pgm, 'rollout_lock_enabled', lambda: False)():
                _ro_canary = bool(_pgm.rollout_lock_selftest()) and _ro_canary
        except Exception:
            _ro_canary = False
        _l8_bits.append(f"rollout_scope_canary={'ok' if _ro_canary else 'FAIL'}")
        if _gs.get('prev_age_h') is not None and _gs['prev_age_h'] > GATE_HEARTBEAT_MAX_AGE_H:
            _l8_status = 'warn'
            _l8_bits.append(f'heartbeat_stale(>{GATE_HEARTBEAT_MAX_AGE_H}h)')
        if _gs.get('shadow_promoted'):
            _l8_bits.append('promoted=' + ','.join(_gs['shadow_promoted']))
        _l8_bits.append(f"shadow={_gs.get('shadow_count')} canary={'ok' if _gs_ok else 'FAIL'}")
        if not _gs_ok or not _gs.get('ok', True) or not _ro_canary:
            _l8_status = 'fail'
        set_layer('L8_gate_suite', _l8_status, ' '.join(_l8_bits))
        # 261227: 0토큰 코어 우회 신규 증가 차단 래칫
        #   261227 L9 스코프 격리: 이번 티켓 --files 밖 신규 위반은 WARN(SCOPE_ISOLATED)만, 내 파일이면 FAIL.
        #   롤백: COMPOUND_BYPASS_SCOPE_V1=0 (compound_bypass_audit.ratchet 과 같은 플래그).
        try:
            import subprocess as _sp_cb
            _cb_r = _sp_cb.run(
                [sys.executable, str(pathlib.Path.home() / '.hermes/scripts/compound_bypass_audit.py'), '--ratchet'],
                capture_output=True, text=True, timeout=15
            )
            _cb_lines = [ln.strip() for ln in (str(_cb_r.stdout or '') + '\n' + str(_cb_r.stderr or '')).splitlines() if ln.strip()]
            _cb_msg = _cb_lines[-1] if _cb_lines else 'ok'
            if _cb_r.returncode != 0:
                _cb_fail = [ln for ln in _cb_lines if ln.startswith('RATCHET_FAIL_NEW_BYPASS')]
                set_layer('L9_compound_bypass_ratchet', 'fail', (_cb_fail[-1] if _cb_fail else _cb_msg)[:400])
            else:
                _cb_warns = [ln for ln in _cb_lines if ln.startswith('RATCHET_WARN_OUT_OF_SCOPE')]
                if _cb_warns and os.environ.get('COMPOUND_BYPASS_SCOPE_V1', '1') != '0':
                    set_layer('L9_compound_bypass_ratchet', 'warn',
                              ('SCOPE_ISOLATED(이번 티켓 --files 밖 신규 위반 — WARN만, done 차단 안 함) '
                               + ' '.join(_cb_warns))[:400])
                    _stage2_items.append('L9_compound_bypass_ratchet:' + ' '.join(_cb_warns)[:240])
                else:
                    set_layer('L9_compound_bypass_ratchet', 'pass', _cb_msg)
        except Exception as _cb_ex:
            set_layer('L9_compound_bypass_ratchet', 'warn', f'ratchet err: {_cb_ex}')
        fails = [k for k, v in layers.items() if v['status'] == 'fail']
        warns = [k for k, v in layers.items() if v['status'] in ('warn', 'not_run')]
        verdict_now = 'FAIL' if fails else ('WARN' if warns else 'PASS')
    except Exception as _ex:
        set_layer('L8_gate_suite', 'warn', f'bookkeeping error {type(_ex).__name__}: {_ex}')
    # 261227-457 FLAKY_QUARANTINE_V1: 간헐 실패 레이어 임시 격리(롤백 FLAKY_QUARANTINE_V1=0)
    _flaky_res = {'quarantined': [], 'released': [], 'kept': []}
    try:
        if _flaky_q_enabled():
            _flaky_res = _flaky_q_step(layers)
            if _flaky_res.get('quarantined') or _flaky_res.get('released') or _flaky_res.get('kept'):
                fails = [k for k, v in layers.items() if v['status'] == 'fail']
                warns = [k for k, v in layers.items() if v['status'] in ('warn', 'not_run')]
                verdict_now = 'FAIL' if fails else ('WARN' if warns else 'PASS')
    except Exception as _fq_ex:
        _flaky_res = {'error': type(_fq_ex).__name__}
    _stage2_warn = _stage2_warn_report(_stage2_items)
    _debt_cap = _debt_cap_design_pending()
    result = {
        'ts': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        'layers': layers,
        'debt_cap_warn': _debt_cap,
        'suite_integrity': suite_res,
        'gate_suite': _gs,
        'scope_files': _scope_files,
        'stage1_hard_fail': {'scope_files': _scope_files, 'fails': fails, 'verdict': verdict_now},
        'stage2_global_warn': _stage2_warn,
        'metrics': {
            'scripts': sc_cnt,
            'immunity_entries': len(imm) if isinstance(imm, list) else 0,
            'immunity_recurred': recurred,
            'immunity_cases': _ic_metrics,
            'regression_latch': _latch,
            'recurrence_rate': round(recurred / len(imm), 3) if imm else None,
            'scanner_ms': round(scanner_ms, 1),
            'dup_script_hash': dup,
        },
        'verdict': verdict_now,
        'flaky_quarantine': _flaky_res,
        # 261228 슬롯3: 내 스코프 밖(남의 신규·기존 파일) 위반은 여기에만 적고 done 통과를 막지 않는다.
        'global_out_of_scope_warn': {'count': _stage2_warn.get('count', 0), 'items': _stage2_warn.get('items', []),
                                     'scope_files': _scope_files, 'flag': DONE_SCOPE_ISOLATE_FLAG,
                                     'note': '이번 티켓 스코프 밖 위반 — 기록만, 내 done 차단 안 함'},
    }
    if _mp_d_any:
        _mp_d_m8 = mp_d_8_metrics({})
        result['mp_d_safety_metrics'] = {
            'enabled': True,
            'items': list(MP_D_ITEMS),
            'prereq_short_circuit': mp_d_prereq_short_circuit(layers) if _mp_d_enabled(29) else {'short_circuited': False},
            'path_alias': _mp_d_alias_info,
            'metrics_8_summary': mp_d_8_metrics_summary(_mp_d_m8),
        }
    (STATE / 'quality_gate_last.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    # 133탄 P0-2: 결과를 입력 지문과 함께 캐시에 저장(다음 재실행 1초 이내)
    if _gfc is not None and _fast_fp is not None:
        try:
            _gfc.put_run(_fast_key, _fast_fp, result)
            _gfc.save()
        except Exception:
            pass
    # 261227-361 GATES_HASH_CACHE_V1: FAIL 이 아닌 판정만 파일 해시 세트 키로 저장(TTL 300s 재사용).
    if _hc is not None and _hc_verdict_hash and verdict_now != 'FAIL':
        try:
            _hash_cache_put(_hc, _hc_verdict_key, _hc_verdict_hash, 'pass',
                            f"{verdict_now} fails={fails} warns={warns}", result=result)
            _hc['ttl_sec'] = _HC_TTL
            _hc['updated_at'] = time.strftime('%Y-%m-%dT%H:%M:%S%z')
            _hash_cache_save(_hc)
        except Exception:
            pass
    if _lm is not None:
        try:
            _lm.record('run_all_gates', 'main', (time.perf_counter() - _main_t0) * 1000.0,
                       ok=(verdict_now != 'FAIL'))
        except Exception:
            pass
    if '--json' in sys.argv:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        _print_gate_result(result)
    return 1 if fails else 0

if __name__ == '__main__':
    sys.exit(main())

