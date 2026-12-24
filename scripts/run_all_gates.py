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
    """
    names = {x.stem for x in sdir.glob('*.py')}
    g = {}
    for x in sdir.glob('*.py'):
        deps = set()
        try:
            tree = ast.parse(x.read_text(encoding='utf-8', errors='ignore'))
        except Exception:
            g[x.stem] = deps
            continue
        stack = list(tree.body)
        while stack:
            node = stack.pop()
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            if isinstance(node, ast.Import):
                for a in node.names:
                    mod = a.name.split('.')[0]
                    if mod in names and mod != x.stem:
                        deps.add(mod)
            elif isinstance(node, ast.ImportFrom):
                mod = (node.module or '').split('.')[0]
                if mod in names and mod != x.stem:
                    deps.add(mod)
            else:
                stack.extend(ast.iter_child_nodes(node))
        g[x.stem] = deps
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


def main():
    layers = {}
    # 롤백 스위치: QUALITY_GATE_DEEP_V1=0 이면 이번에 추가한 심화 검사(L3 순환·L6 래칫·L2 qa_verdict)를 끄고 이전 동작으로 돌아간다.
    DEEP = os.environ.get('QUALITY_GATE_DEEP_V1', '1') != '0'
    def set_layer(name, status, detail):
        layers[name] = {'status': status, 'detail': detail}

    # L1 Syntax & Type: 핵심 파일 실제 컴파일
    core = ('policy_gate.py', 'deploy.py', 'queue_board.py', 'weekly_diet_0tok.py',
            'queue_reap_quarantine.py', 'auto_split_hold.py', 'recurring_error_scanner.py',
            'run_all_gates.py', 'lesson_store.py', 'full_app_qa.py')
    bad = []
    for py in core:
        p = SDIR / py
        if not p.exists():
            bad.append(f'missing {py}'); continue
        try:
            py_compile.compile(str(p), doraise=True)
        except Exception as ex:
            bad.append(f'{py}: {ex}')
    set_layer('L1_syntax', 'fail' if bad else 'pass', bad or f'{len(core)} core compile ok')

    # L2 Logic & Behavior: 정책 카나리아 실제 실행 + 앱 QA 완주 신선도 (존재 확인 아님)
    r = subprocess.run(['/usr/bin/python3', str(SDIR / 'policy_gate.py')],
                       capture_output=True, text=True, timeout=30)
    qa_log = LOGS / 'full_app_qa_cron.log'
    qa_detail = 'full_app_qa log missing'
    qa_status = 'not_run'
    if qa_log.exists():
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
        set_layer('L2_behavior', 'fail', f'policy_gate rc={r.returncode} {r.stdout} {r.stderr}')
    else:
        set_layer('L2_behavior', qa_status, f'policy canary ok; {qa_detail}')

    # L3 Dependency: 공유 자산 + 면역 게이트 참조 실존
    dep_bad = [s for s in ('tts.js', 'ui.css') if not (DASH / 'shared' / s).exists()]
    if not DEEP:
        set_layer('L3_dependency', 'fail' if dep_bad else 'pass', dep_bad or 'shared assets ok')
    else:
        g3 = _local_import_graph(SDIR)
        cycles = find_import_cycles(g3)
        cyc_canary_ok = (bool(find_import_cycles({'a': {'b'}, 'b': {'a'}}))
                         and not find_import_cycles({'a': {'b'}, 'b': set()}))
        if dep_bad or not cyc_canary_ok:
            set_layer('L3_dependency', 'fail',
                      f'{dep_bad} cycle_canary_ok={cyc_canary_ok}')
        elif cycles:
            set_layer('L3_dependency', 'warn',
                      f'shared assets ok; import_graph={len(g3)} cycles={len(cycles)} canary=ok e.g. {cycles[0][:120]}')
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
    added_names = sorted(f.name for f in files if _bm and f.stat().st_mtime > _bm)
    if base_cnt is None or sc_cnt < base_cnt:
        baseline['scripts'] = sc_cnt
        base_path.write_text(json.dumps(baseline, ensure_ascii=False, indent=2), encoding='utf-8')
        set_layer('L4_architecture', 'pass', f'scripts={sc_cnt} baseline set/lowered dup_hash={dup}')
    elif sc_cnt > base_cnt:
        set_layer('L4_architecture', 'fail',
                  f'scripts={sc_cnt} > baseline={base_cnt} (one-in-one-out 위반) '
                  f'added_since_baseline={len(added_names)} {added_names[:8]} dup_hash={dup}')
    else:
        set_layer('L4_architecture', 'pass', f'scripts={sc_cnt} baseline={base_cnt} dup_hash={dup}')

    # L5 Security: 코어 잠금 + 상태 문서 비밀 패턴
    sec_bad = []
    for locked in (DASH / 'study.html', SDIR / 'queue_board.py'):
        if locked.exists() and (locked.stat().st_mode & 0o222) != 0:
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
    _l1, load5, _l15 = os.getloadavg()
    load1 = _l1
    cores = os.cpu_count() or 1
    _pol = _load_policy()
    _l5_max = float(_pol.get('load5_max') or 8.0)
    # 2026-12-24: 벽시계 1회 측정은 다른 일꾼 부하 때 30->67ms 로 튀어 오탐(성능퇴행)이 났다.
    #   부하와 무관한 자식 CPU 시간(user+sys) 3회 중 최소값으로 잰다.
    import resource
    scanner_ms = None
    scanner_wall_ms = None
    r6 = None
    for _ in range(3):
        _r0 = resource.getrusage(resource.RUSAGE_CHILDREN)
        t0 = time.perf_counter()
        r6 = subprocess.run(['/usr/bin/python3', str(SDIR / 'recurring_error_scanner.py')],
                            capture_output=True, text=True, timeout=30)
        _wall = (time.perf_counter() - t0) * 1000.0
        _r1 = resource.getrusage(resource.RUSAGE_CHILDREN)
        _cpu = ((_r1.ru_utime - _r0.ru_utime) + (_r1.ru_stime - _r0.ru_stime)) * 1000.0
        scanner_ms = _cpu if scanner_ms is None else min(scanner_ms, _cpu)
        scanner_wall_ms = _wall if scanner_wall_ms is None else min(scanner_wall_ms, _wall)
        if r6.returncode != 0:
            break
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
    if imm_errs or not meta_ok:
        set_layer('L7_regression_meta', 'fail',
                  f'immunity_errs={imm_errs} meta_canary_ok={meta_ok}')
    else:
        set_layer('L7_regression_meta', 'pass',
                  f'immunity={len(imm)} recurred={recurred} five_stage={fs_ok}/{len(imm)} meta_canary_ok=True')

    fails = [k for k, v in layers.items() if v['status'] == 'fail']
    warns = [k for k, v in layers.items() if v['status'] in ('warn', 'not_run')]
    result = {
        'ts': time.strftime('%Y-%m-%dT%H:%M:%S%z'),
        'layers': layers,
        'metrics': {
            'scripts': sc_cnt,
            'immunity_entries': len(imm) if isinstance(imm, list) else 0,
            'immunity_recurred': recurred,
            'recurrence_rate': round(recurred / len(imm), 3) if imm else None,
            'scanner_ms': round(scanner_ms, 1),
            'dup_script_hash': dup,
        },
        'verdict': 'FAIL' if fails else ('WARN' if warns else 'PASS'),
    }
    (STATE / 'quality_gate_last.json').write_text(
        json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    if '--json' in sys.argv:
        print(json.dumps(result, ensure_ascii=False, indent=2))
    else:
        for k, v in layers.items():
            print(f"{k}: {v['status']} {v['detail']}")
        print(f"QUALITY_GATE_{result['verdict']} scripts={sc_cnt} immunity={result['metrics']['immunity_entries']} "
              f"recurred={recurred} fails={fails} warns={warns}")
    return 1 if fails else 0

if __name__ == '__main__':
    sys.exit(main())

