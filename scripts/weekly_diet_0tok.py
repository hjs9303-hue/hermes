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
#!/usr/bin/env python3
import pathlib, time


def compress_old_logs_lz4(max_age_days=14, archive_keep_days=180,
                          logs_dir='/home/fred9303/.hermes/logs'):
    """14일 지난 회전 로그를 삭제 대신 lz4(.lz4)로 보관 압축한다(0토큰, 5년 보존).

    - logs_dir 아래 *.log.* 중 max_age_days 지난 파일만 대상. _lz4_archive/ 는 건드리지 않는다.
    - archive_keep_days 지난 .lz4 아카이브는 정리한다.
    - 반환: {'compressed', 'freed_bytes', 'removed_archive', 'ok'}
    """
    import lz4.frame, shutil
    logs_p = pathlib.Path(logs_dir)
    arch = logs_p / '_lz4_archive'
    now_t = time.time()
    cutoff = now_t - max_age_days * 86400
    keep_cutoff = now_t - archive_keep_days * 86400
    out = {'compressed': 0, 'freed_bytes': 0, 'removed_archive': 0, 'ok': True}
    if not logs_p.exists():
        return out
    arch.mkdir(parents=True, exist_ok=True)
    for f in logs_p.rglob('*.log.*'):
        try:
            if not f.is_file() or arch in f.parents:
                continue
            st = f.stat()
            if st.st_mtime >= cutoff or st.st_size == 0:
                continue
            dst = arch / (f.name + '.lz4')
            with f.open('rb') as fi, lz4.frame.open(str(dst), 'wb') as fo:
                shutil.copyfileobj(fi, fo, 1 << 20)
            dst_size = dst.stat().st_size
            f.unlink()
            out['compressed'] += 1
            out['freed_bytes'] += max(0, st.st_size - dst_size)
        except Exception:
            out['ok'] = False
            continue
    for a in arch.glob('*.lz4'):
        try:
            if a.stat().st_mtime < keep_cutoff:
                a.unlink(); out['removed_archive'] += 1
        except Exception:
            pass
    return out


def _weekly_diet_cleanup_top():
    """261229 COMBO-B(자동실행 박멸): 모듈 최상위에서 즉시 돌던 주간 청소(import 부작용)를 함수로 감쌌다.
    스크립트로 직접 실행할 때만 아래 `if __name__ == '__main__'` 에서 호출된다."""
    now = time.time()
    cutoff_14 = now - 14 * 86400
    cutoff_30 = now - 30 * 86400
    removed = 0
    for p in pathlib.Path('/home/fred9303/.hermes/scripts/__pycache__').glob('*.pyc'):
        p.unlink(); removed += 1
    logs = pathlib.Path('/home/fred9303/.hermes/logs')
    if logs.exists():
        try:
            _lz = compress_old_logs_lz4()
            removed += _lz.get('compressed', 0)
            print('LOG_LZ4_ARCHIVE=%s' % {k: _lz.get(k) for k in ('compressed', 'freed_bytes', 'removed_archive', 'ok')})
        except Exception as _e:
            print('LOG_LZ4_ARCHIVE_ERR=%s' % type(_e).__name__)
            for f in logs.rglob('*.log.*'):
                if f.is_file() and f.stat().st_mtime < cutoff_14:
                    f.unlink(); removed += 1
    # 30일 초과 백업(.bak_*) TTL 정리 (archive/는 영구보존 대상 제외)
    for f in pathlib.Path('/home/fred9303/.hermes/scripts').glob('*.bak_*'):
        if f.is_file() and f.stat().st_mtime < cutoff_30:
            f.unlink(); removed += 1
    print(f"WEEKLY_DIET_OK removed={removed}")
    return removed


if __name__ == '__main__':
    _weekly_diet_cleanup_top()


def refresh_duckdb_summary():
    try:
        import duckdb, json, pathlib
        con = duckdb.connect()
        con.execute("ATTACH '/home/fred9303/.hermes/state.db' AS sdb (TYPE SQLITE, READ_ONLY);")
        counts = {t: con.execute(f"SELECT COUNT(*) FROM sdb.{t}").fetchall()[0][0] for t in ('kv_state',)}
        _atomic_write_text(pathlib.Path('/home/fred9303/.hermes/state/duckdb_summary.json'), json.dumps({'counts': counts}, ensure_ascii=False, indent=2))
        return True
    except Exception:
        return False


SAFE_TTL_PREFIXES = ('hermes:cache:', 'yt:seen:', 'alert:cooldown:', 'team:ask:', 'team:reply:')

def with_redis_lock(lock_key, ttl=300):
    def deco(fn):
        def wrap(*a, **kw):
            try:
                import redis
                r = redis.Redis(host='127.0.0.1', port=6379, db=0)
                if not r.set(f'lock:{lock_key}', '1', nx=True, ex=ttl):
                    return None
            except Exception:
                pass
            return fn(*a, **kw)
        return wrap
    return deco


def git_snapshot_commit(repo_dir='/home/fred9303/.hermes/scripts'):
    """GitPython으로 스크립트 폴더의 변경분을 주간 스냅샷 커밋으로 남긴다."""
    try:
        import git, datetime
        try:
            repo = git.Repo(repo_dir)
        except Exception:
            repo = git.Repo.init(repo_dir)
        repo.git.add(A=True)
        if repo.is_dirty(untracked_files=True) or not repo.head.is_valid():
            repo.index.commit(f"auto-snapshot {datetime.datetime.now().strftime('%Y-%m-%d %H:%M')}")
            return True
        return False
    except Exception:
        return False


def notify_apprise(title, body, url=None):
    try:
        if not url:
            try:
                import ntfy_core_push as _ncp
            except ImportError:
                import sys as _sys
                _sd = str(pathlib.Path(__file__).resolve().parent)
                if _sd not in _sys.path:
                    _sys.path.insert(0, _sd)
                import ntfy_core_push as _ncp
            url = _ncp.apprise_url("hermes-digest")
        import apprise
        ap = apprise.Apprise()
        ap.add(url)
        return ap.notify(title=title, body=body)
    except Exception:
        return False


def datasette_inspect_cmd(db_path='/home/fred9303/.hermes/state.db', port=18099):
    return f"datasette serve {db_path} -i {db_path} -h 127.0.0.1 -p {port}"


def datasette_status_snapshot(db_path='/home/fred9303/.hermes/state.db'):
    """datasette로 state.db 테이블 요약(inspect) + 읽기전용 질의(--get) 확인(0토큰)."""
    import json, pathlib, shutil, subprocess
    state = pathlib.Path('/home/fred9303/.hermes/state')
    res = {'ok': False}
    exe = shutil.which('datasette') or '/home/fred9303/.local/bin/datasette'
    inspect_path = state / 'datasette_inspect.json'
    try:
        r = subprocess.run([exe, 'inspect', db_path, '--inspect-file', str(inspect_path)],
                           capture_output=True, text=True, timeout=60)
        res['inspect_rc'] = r.returncode
        ins = json.loads(inspect_path.read_text(encoding='utf-8'))
        db_key = next(iter(ins)) if isinstance(ins, dict) and ins else ''
        db_meta = ins.get(db_key, {}) if isinstance(ins, dict) else {}
        tables = db_meta.get('tables', {}) if isinstance(db_meta, dict) else {}
        res['table_count'] = len(tables)
        res['table_rows'] = {t: (v or {}).get('count') for t, v in tables.items()}
    except Exception as e:
        res['inspect_error'] = type(e).__name__
    try:
        q = subprocess.run([exe, 'serve', db_path, '-i', db_path, '--get', '/state/kv_state.json?_size=1&_shape=array'],
                           capture_output=True, text=True, timeout=60)
        payload = json.loads(q.stdout or '[]')
        res['query_rows'] = len(payload)
        res['ok'] = q.returncode == 0 and isinstance(payload, list)
    except Exception as e:
        res['query_error'] = type(e).__name__
    _atomic_write_text(state / 'datasette_status.json', json.dumps(res, ensure_ascii=False, indent=2))
    return res


def actual_budget_health_summary():
    """actual-budget 도커(127.0.0.1:18112) 생존 확인 → state/actual_status.json."""
    import json, pathlib, subprocess
    code = subprocess.run(['curl','-s','-o','/dev/null','-w','%{http_code}','http://127.0.0.1:18112/'],
                          capture_output=True, text=True, timeout=5).stdout.strip()
    out = {'http': code, 'ready': code in ('200','302','304')}
    _atomic_write_text(pathlib.Path('/home/fred9303/.hermes/state/actual_status.json'), json.dumps(out, ensure_ascii=False, indent=2))
    return out


def uv_check_outdated():
    import subprocess
    r = subprocess.run(['python3', '-m', 'uv', '--version'], capture_output=True, text=True, timeout=10)
    return r.stdout.strip()


def _token_counts(text):
    """부분문자열 오탐 방지: 단어 토큰 단위로 센다(예: ISOString 안에 숨은 글자 제외)."""
    import re
    from collections import Counter
    return Counter(re.findall(r"[a-z0-9_]+", text.lower().replace('-', '_')))


def _pkg_key(name):
    """패키지·모듈 이름을 비교용 키로 정규화한다(점이 있는 이름은 밑줄로)."""
    import re
    return re.sub(r'[^a-z0-9]+', '_', str(name).lower()).strip('_')


# PARTS_CLASSIFY_SELF_NAMES_BEGIN: 분류용 목록의 패키지 이름은 스캐너가 참조(refs)로 세지 않는다
SYSTEM_PACKAGE_KEYS = {_pkg_key(n) for n in (
    'python-apt', 'python-debian', 'ubuntu-pro-client', 'ubuntu-drivers-common',
    'command-not-found', 'unattended-upgrades', 'ssh-import-id', 'distro-info',
    'systemd-python', 'dbus-python', 'PyGObject', 'pyserial', 'iotop', 'sos')}
DEVTOOL_PACKAGE_KEYS = {_pkg_key(n) for n in (
    'pytest', 'pytest-asyncio', 'pytest-cov', 'pre-commit', 'respx', 'PyHamcrest',
    'shellcheck-py', 'decompyle3', 'pgcli', 'pygount', 'hypothesis')}
STANDBY_PACKAGE_KEYS = {_pkg_key(n) for n in (
    'APScheduler', 'Brotli', 'Flask', 'Twisted', 'asyncpg', 'babel', 'bcrypt', 'boto3',
    'browserforge', 'coloredlogs', 'decorator', 'html5lib-modern', 'httptools', 'inflect',
    'jaraco.text', 'jsonpatch', 'legacy-cgi', 'libpass', 'linkify-it-py', 'lz4', 'msgspec',
    'munkres', 'netifaces', 'odfpy', 'olefile', 'piper-tts', 'pooch', 'psycopg-c', 'pyOpenSSL',
    'pyTelegramBotAPI', 'pyasyncore', 'pyinotify', 'rlPyCairo', 'service-identity', 'socksio',
    'sympy', 'ufoLib2', 'unicodedata2', 'watchfiles', 'websockify', 'xkit', 'yq', 'zipp',
    'zopfli', 'zope.interface', 'PyPDF2')}
# PARTS_CLASSIFY_SELF_NAMES_END

PARTS_GRAPH_SCHEMA = {
    'type': 'object',
    'required': ['total', 'connected', 'isolated', 'items'],
    'properties': {
        'total': {'type': 'integer', 'minimum': 1},
        'connected': {'type': 'integer', 'minimum': 0},
        'isolated': {'type': 'integer', 'minimum': 0},
        'items': {'type': 'array', 'minItems': 1, 'items': {
            'type': 'object',
            'required': ['name', 'cat', 'refs', 'connected', 'category'],
            'properties': {
                'name': {'type': 'string'}, 'cat': {'type': 'string'},
                'refs': {'type': 'integer', 'minimum': 0},
                'connected': {'type': 'boolean'}, 'category': {'type': 'string'},
            }}},
    },
}


def validate_parts_graph(graph):
    """jsonschema로 부품 그래프 출력 모양을 검증한다."""
    try:
        import jsonschema
        jsonschema.validate(graph, PARTS_GRAPH_SCHEMA)
        return True
    except Exception:
        return False


def _imported_modules(dirs):
    """scripts·bin의 .py에서 실제 import 문에 쓰인 최상위 모듈명을 모은다(AST)."""
    import ast
    mods = set()
    for d in dirs:
        for p in d.glob('*.py'):
            if not p.is_file() or p.stat().st_size > 400_000:
                continue
            try:
                tree = ast.parse(p.read_text(encoding='utf-8', errors='ignore'))
            except Exception:
                continue
            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    for a in node.names:
                        mods.add(a.name.split('.')[0].lower())
                elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                    mods.add(node.module.split('.')[0].lower())
    return mods


def _module_distribution_map():
    """배포판 이름≠모듈 이름(beautifulsoup4↔bs4, pillow↔PIL 등)을 잇는 표."""
    import importlib.metadata as md
    out = {}
    try:
        pkgmap = md.packages_distributions()
    except Exception:
        return out
    for mod, dists in pkgmap.items():
        if not mod:
            continue
        for dist in (dists or []):
            if dist:
                out.setdefault(mod.lower(), set()).add(_pkg_key(dist))
    return out


def _required_by_map():
    """requires_dist를 뒤집어 '누가 이 패키지를 하위 의존성으로 요구하는가' 맵을 만든다."""
    import importlib.metadata as md
    import re
    req_by = {}
    for dist in md.distributions():
        if not dist.metadata or not dist.metadata.get('Name'):
            continue
        who = _pkg_key(dist.metadata['Name'])
        for req in (dist.requires or []):
            if ';' in req and 'extra' in req.split(';', 1)[1]:
                continue
            m = re.match(r'\s*([A-Za-z0-9_.\-]+)', req)
            if m:
                req_by.setdefault(_pkg_key(m.group(1)), set()).add(who)
    return req_by


def _classify_parts(items, required_by):
    """isolated 항목에 category(wired/dependency/system/devtool/standby/actionable)를 붙인다."""
    for it in items:
        if it['connected']:
            it['category'] = 'wired'
            continue
        if it['cat'] == 'docker':
            it['category'] = 'actionable'
            continue
        key = _pkg_key(it['name'])
        if key in SYSTEM_PACKAGE_KEYS:
            it['category'] = 'system'
        elif key in DEVTOOL_PACKAGE_KEYS:
            it['category'] = 'devtool'
        elif key in required_by:
            it['category'] = 'dependency'
        elif key in STANDBY_PACKAGE_KEYS:
            it['category'] = 'standby'
        else:
            it['category'] = 'actionable'


def refresh_parts_graph_0tok():
    """부품 그래프 재스캔: 토큰 참조 + 실제 import 별칭을 세고 isolated를 분류한다."""
    import json, pathlib, re, subprocess
    h = pathlib.Path('/home/fred9303/.hermes')
    corpus = []
    for d in (h/'scripts', h/'bin'):
        for p in d.glob('*'):
            if p.is_file() and p.suffix in ('.py', '.sh') and p.stat().st_size < 400_000:
                try:
                    txt = p.read_text(encoding='utf-8', errors='ignore')
                except Exception:
                    continue
                if p.name == 'weekly_diet_0tok.py':
                    # 분류 목록 자기참조 제거: 목록에 이름을 적었다고 '쓰는 중'으로 세면 안 된다
                    txt = re.sub(r'# PARTS_CLASSIFY_SELF_NAMES_BEGIN.*?# PARTS_CLASSIFY_SELF_NAMES_END',
                                 '', txt, flags=re.S)
                corpus.append(txt)
    for p in (h/'services/runtime/dashboard').glob('*.html'):
        try: corpus.append(p.read_text(encoding='utf-8', errors='ignore'))
        except Exception: pass
    toks = _token_counts("\n".join(corpus))
    imported = _imported_modules([h/'scripts', h/'bin'])
    mod2dist = _module_distribution_map()
    alias_keys = {}
    for mod, dkeys in mod2dist.items():
        if mod in imported:
            for dk in dkeys:
                alias_keys.setdefault(dk, set()).add(mod)
    dockers = sorted(subprocess.run(['docker','ps','--format','{{.Names}}'], capture_output=True, text=True, timeout=30).stdout.splitlines())
    pkgs = json.loads(subprocess.run(['python3','-m','pip','list','--format=json'], capture_output=True, text=True, timeout=60).stdout)
    items = []
    for d in dockers:
        k = d.replace('hermes-','').replace('_server','').replace('_machine_learning','').lower().replace('-','_')
        c = toks.get(k, 0); items.append({'name':d,'cat':'docker','refs':c,'connected':c>0})
    for pk in sorted({x['name'] for x in pkgs}):
        key = _pkg_key(pk)
        c = toks.get(key, 0)
        for mod in alias_keys.get(key, ()):
            if mod != key:
                c += toks.get(mod, 0)
        items.append({'name':pk,'cat':'python','refs':c,'connected':c>0})
    _classify_parts(items, _required_by_map())
    conn = sum(1 for x in items if x['connected'])
    breakdown = {}
    for it in items:
        if not it['connected']:
            breakdown[it['category']] = breakdown.get(it['category'], 0) + 1
    out = {'total': len(items), 'connected': conn, 'isolated': len(items)-conn,
           'isolated_breakdown': breakdown,
           'category_legend': {
               'wired': '코드에서 실제 호출·사용 중',
               'actionable': '실전 핵심 후보(아직 미연결)',
               'dependency': '다른 패키지가 끌고 온 하위 의존성',
               'system': 'OS·배포판 전용 패키지',
               'devtool': '테스트·린트·관리 도구',
               'standby': '쓸 수 있으나 대체재가 있거나 우선순위 낮음'},
           'items': items}
    out['schema_ok'] = validate_parts_graph(out)
    _atomic_write_text(h/'services/runtime/dashboard/static/n100_all_parts_graph.json', json.dumps(out, ensure_ascii=False))
    return conn
def expire_stale_proposals_ttl(ttl_days=7, apply=True,
                               root='/home/fred9303/.hermes/local_queue/백로그_큐', now=None,
                               sync_db=True, db_path=None):
    """#31-2 PROPOSAL_TTL_V1: 제안함/ 에서 7일 지난 제안·임시 백업을 무삭제 아카이브로 침전(0토큰).

    - PROPOSAL_TTL_V1=0 이면 즉시 무동작(1초 롤백).
    - delete=0: _아카이브/제안함/expired_YYYYMM/ 로 이동만 한다(1초 복원).
    - 이름에 지우·P0·장애·긴급 이 있으면 보존한다.
    - 나이는 파일명 YYYY-MM-DD → frontmatter created/date → mtime 순으로 판단.
    - 이동 후 queue_db.sync() 로 queue.db 거울을 맞춘다(폴더가 정본).
    """
    import json
    import os
    import re
    import shutil
    import time
    from pathlib import Path
    if os.getenv('PROPOSAL_TTL_V1', '1') == '0':
        return {'enabled': False}
    rootp = Path(root)
    prop = rootp / '제안함'
    if not prop.is_dir():
        return {'enabled': True, 'candidates': 0, 'moved': 0}
    now_t = float(now) if now is not None else time.time()
    cutoff = ttl_days * 86400
    skip_words = ('지우', 'P0', '장애', '긴급')

    def _age_ts(p):
        m = re.match(r'^(\d{4}-\d{2}-\d{2})', p.name)
        if m:
            try:
                import datetime
                d = datetime.datetime.strptime(m.group(1), '%Y-%m-%d').replace(
                    tzinfo=datetime.timezone(datetime.timedelta(hours=9)))
                return d.timestamp()
            except Exception:
                pass
        try:
            head = p.read_text(encoding='utf-8', errors='ignore')[:4000]
            mm = re.search(r'^(?:created|date)\s*:\s*"?(\d{4}-\d{2}-\d{2})', head, re.M)
            if mm:
                import datetime
                d = datetime.datetime.strptime(mm.group(1), '%Y-%m-%d').replace(
                    tzinfo=datetime.timezone(datetime.timedelta(hours=9)))
                return d.timestamp()
        except Exception:
            pass
        return p.stat().st_mtime

    candidates = []
    for p in sorted(prop.iterdir()):
        if not p.is_file() or p.name.startswith('_') or p.name.startswith('.'):
            continue
        if not (p.name.endswith('.md') or '.md.bak' in p.name):
            continue
        if any(w in p.name for w in skip_words):
            continue
        try:
            ts = _age_ts(p)
        except Exception:
            continue
        if now_t - ts <= cutoff:
            continue
        candidates.append((p, ts))

    moved, failed = [], []
    if apply and candidates:
        import datetime
        stamp = datetime.datetime.fromtimestamp(now_t).strftime('%Y%m%d_%H%M%S')
        month = datetime.datetime.fromtimestamp(now_t).strftime('%Y%m')
        dest_dir = rootp / '_아카이브' / '제안함' / ('expired_' + month)
        dest_dir.mkdir(parents=True, exist_ok=True)
        manifest = rootp / '_아카이브' / ('_manifest_proposal_ttl_%s.jsonl' % stamp)
        with manifest.open('w', encoding='utf-8') as mf:
            for p, _ts in sorted(candidates, key=lambda x: x[1]):
                dest = dest_dir / p.name
                n = 1
                while dest.exists():
                    dest = dest_dir / ('%s_%s_%s' % (stamp, n, p.name))
                    n += 1
                try:
                    shutil.move(str(p), str(dest))
                    moved.append(p.name)
                    mf.write(json.dumps(
                        {'from': str(p), 'to': str(dest),
                         'why': '제안함 %d일 TTL 만료' % ttl_days,
                         'at': datetime.datetime.fromtimestamp(now_t).isoformat()},
                        ensure_ascii=False) + '\n')
                except Exception:
                    failed.append(p.name)
        try:
            # 시험용 임시 root 로 부를 때 실 queue.db 미러를 건드리지 않는다.
            default_root = Path('/home/fred9303/.hermes/local_queue/백로그_큐')
            if sync_db and (db_path or rootp.resolve() == default_root.resolve()):
                import sys as _sys
                _sd = '/home/fred9303/.hermes/scripts'
                if _sd not in _sys.path:
                    _sys.path.insert(0, _sd)
                import queue_db as _qdb
                _qdb.sync(rootp, Path(db_path) if db_path else Path('/home/fred9303/.hermes/state/queue.db'))
        except Exception:
            pass
    return {'enabled': True, 'candidates': len(candidates), 'moved': len(moved),
            'failed': len(failed), 'sample': [p.name for p, _ in candidates[:5]]}


if __name__ == '__main__':
    # graph_auto_called
    try: refresh_parts_graph_0tok()
    except Exception: pass


def rebuild_invest_typst_pdf_0tok():
    import json, pathlib, subprocess
    h = pathlib.Path('/home/fred9303/.hermes')
    dash = h/'services/runtime/dashboard'
    chs = json.loads((dash/'static/invest_library_chapters.json').read_text(encoding='utf-8'))
    if isinstance(chs, dict): chs = chs.get('chapters', [])
    lines = ['#set page(width: 108mm, height: 192mm, margin: 10mm)', '#set text(size: 9pt)', '= 📚 투자서재 (자동 갱신)']
    for i, c in enumerate(chs, 1):
        t = str(c.get('title', f'단원 {i}')).replace('#','').replace('*','').replace('$','')
        lines.append(f'== {t}\n')
    tp = pathlib.Path('/tmp/invest_auto.typ'); tp.write_text('\n'.join(lines), encoding='utf-8')
    out = dash/'static/invest_library_typst.pdf'
    r = subprocess.run([str(pathlib.Path.home()/'.local/bin/typst'),'compile',str(tp),str(out)], capture_output=True, timeout=20)
    if r.returncode == 0 and out.is_file() and out.stat().st_size > 0:
        try:
            import os, shutil
            sync_root = pathlib.Path('/home/fred9303/syncthing-test')
            if sync_root.is_dir():
                dst_dir = sync_root / '투자서재'
                dst_dir.mkdir(parents=True, exist_ok=True)
                tmp = dst_dir / '.invest_library_typst.pdf.tmp'
                shutil.copyfile(out, tmp)
                os.replace(tmp, dst_dir / 'invest_library_typst.pdf')
        except Exception:
            pass
    return r.returncode == 0

# ---------- 261229 DAY4B: 주간 TTL 스윕의 team:ask:* 안전 가드 ----------
#   종전: SAFE_TTL_PREFIXES 의 'team:ask:' 로 team:ask:* 전체(열린 질문·장기 보류 참조·목록/hops 포함)에
#   7일 TTL 을 걸었다(12-27 회차 실측 725키). 브리프의 "열린 것·진행 중/장기 보류 참조 키는 절대 제외" 위반.
#   해법: team:ask:* 중 질문 해시가 아니거나 status 가 open/hold_closed_unanswered/cooldown_deferred/빈값이면 건너뛴다.
#   롤백: WEEKLY_TTL_ASK_STATUS_GUARD_V1=0 → 종전 그대로(전부 TTL 부여).
_WEEKLY_TTL_ASK_GUARD_ENV = 'WEEKLY_TTL_ASK_STATUS_GUARD_V1'
_WEEKLY_TTL_ASK_OK_STATUSES = ('closed', 'answered', 'resolved', 'expired', 'expired_unanswered', 'auto_closed')


def _weekly_ttl_ask_skip(r, key):
    """261229 DAY4B: 주간 TTL 스윕에서 team:ask:* 열린/진행중/장기보류·비질문 키를 건너뛸지 판정."""
    try:
        k = key.decode('utf-8', 'replace') if isinstance(key, bytes) else str(key)
        if not k.startswith('team:ask:'):
            return False
        t = r.type(key)
        if isinstance(t, bytes):
            t = t.decode('ascii', 'replace')
        if t != 'hash':
            return True
        st = r.hget(key, 'status') or ''
        if isinstance(st, bytes):
            st = st.decode('utf-8', 'replace')
        return str(st).strip().lower() not in _WEEKLY_TTL_ASK_OK_STATUSES
    except Exception:
        return True


def redis_ttl_sweep(default_ttl=7 * 86400):
    """0토큰: SAFE_TTL_PREFIXES 계열 중 TTL(-1) 없는 키에만 기본 TTL을 붙인다."""
    import os as _os
    import redis
    r = redis.Redis(host='127.0.0.1', port=6379, db=0, socket_connect_timeout=2)
    _guard = _os.environ.get(_WEEKLY_TTL_ASK_GUARD_ENV, '1').strip() != '0'
    scanned = 0
    applied = 0
    skipped = 0
    for pref in SAFE_TTL_PREFIXES:
        for key in r.scan_iter(match=pref + '*', count=500):
            scanned += 1
            if _guard and _weekly_ttl_ask_skip(r, key):
                skipped += 1
                continue
            if r.ttl(key) == -1:
                r.expire(key, default_ttl)
                applied += 1
    return {'scanned': scanned, 'ttl_applied': applied, 'skipped_ask_guard': skipped}


def yaml_config_health():
    """설정 YAML를 PyYAML로 파싱하고 ruamel.yaml로 중복 키까지 점검한다."""
    import json, pathlib
    import yaml
    from ruamel.yaml import YAML as RuamelYAML
    h = pathlib.Path('/home/fred9303/.hermes')
    files = sorted(list((h / 'config').glob('*.yaml')) + [h / 'timer_config.yaml', h / 'V2_MIGRATION_MATRIX.yaml'])
    bad, strict = [], []
    checked = 0
    for f in files:
        if not f.is_file():
            continue
        checked += 1
        text = f.read_text(encoding='utf-8', errors='ignore')
        try:
            yaml.safe_load(text)
        except Exception as e:
            bad.append({'file': f.name, 'error': type(e).__name__})
            continue
        try:
            RuamelYAML(typ='rt').load(text)
        except Exception as e:
            strict.append({'file': f.name, 'error': type(e).__name__})
    out = {'checked': checked, 'parse_fail': bad, 'strict_fail': strict, 'ok': not bad}
    _atomic_write_text(pathlib.Path('/home/fred9303/.hermes/state/yaml_health.json'), json.dumps(out, ensure_ascii=False))
    return out


def listening_port_exposure():
    """ss로 LISTEN 소켓을 읽어 netaddr로 외부 노출 포트를 분류한다."""
    import json, pathlib, subprocess
    from netaddr import IPAddress
    rows = subprocess.run(['ss', '-ltnH'], capture_output=True, text=True, timeout=10).stdout.splitlines()
    exposed, loopback = [], 0
    for line in rows:
        parts = line.split()
        if len(parts) < 4:
            continue
        local = parts[3]
        addr, _, port = local.rpartition(':')
        addr = addr.strip('[]')
        try:
            ip = IPAddress(addr.split('%')[0])
        except Exception:
            continue
        if ip.is_loopback():
            loopback += 1
            continue
        if addr in ('0.0.0.0', '::', '*'):
            scope = 'wildcard'
        elif ip.is_ipv4_private_use():
            scope = 'private'
        elif ip.is_global():
            scope = 'public'
        else:
            scope = 'other'
        exposed.append({'addr': addr, 'port': int(port) if port.isdigit() else 0, 'scope': scope})
    out = {'exposed_count': len(exposed), 'loopback_count': loopback, 'exposed': exposed}
    _atomic_write_text(pathlib.Path('/home/fred9303/.hermes/state/listening_exposure.json'), json.dumps(out, ensure_ascii=False, indent=2))
    return out


WATCH_CONTAINERS = {
    'caddy': {'service': 'reverse_proxy'},
    'jellyfin': {'service': 'media', 'probe': 'http://127.0.0.1:8096/health'},
    'watchtower': {'service': 'auto_update'},
    'redis_exporter': {'docker': 'hermes-redis-exporter', 'service': 'metrics',
                       'probe': 'http://127.0.0.1:9121/metrics', 'expect': 'redis_up 1'},
    # 261225-P1-DOCKER-DB-CLEAN: 미사용으로 안전 중지(restart=no, 필요 시 rollback.sh로 1초 복구)
    # postgres-db / fred9303-db-1 / immich 스택은 감시 목록에서 제외(의도된 중지라 'down' 오탐 방지)
    'paperless_postgres': {'service': 'paperless_db'},
    'paperless_redis': {'service': 'paperless_cache'},
    'karakeep_chrome': {'docker': 'karakeep-chrome', 'service': 'karakeep_browser'},
    'opengym_api': {'docker': 'opengym-api', 'service': 'opengym_api'},
    'opengym_web': {'docker': 'opengym-web', 'service': 'opengym_web',
                    'probe': 'http://127.0.0.1:18120/'},
}


def container_health_snapshot():
    """주요 서비스 컨테이너의 생존/헬스와 의존 체인(앱·DB·캐시)을 0토큰으로 점검한다."""
    import json, pathlib, subprocess, urllib.request

    def _probe(url, expect):
        try:
            with urllib.request.urlopen(url, timeout=4) as r:
                body = r.read(200000).decode('utf-8', errors='ignore')
                return {'ok': r.status < 400 and (expect in body if expect else True), 'status': r.status}
        except Exception as e:
            return {'ok': False, 'error': type(e).__name__}

    ps = subprocess.run(['docker', 'ps', '-a', '--format', '{{.Names}}|{{.Status}}'],
                        capture_output=True, text=True, timeout=20).stdout
    status = {}
    for line in ps.splitlines():
        name, _, st = line.partition('|')
        status[name.strip()] = st.strip()
    out = {}
    for key, meta in WATCH_CONTAINERS.items():
        real = meta.get('docker', key)
        st = status.get(real, 'missing')
        row = {'container': real, 'status': st, 'running': st.startswith('Up')}
        if meta.get('probe'):
            row['probe'] = _probe(meta['probe'], meta.get('expect', ''))
        out[key] = row
    downs = [k for k, v in out.items() if not v['running'] or not v.get('probe', {'ok': True}).get('ok', True)]
    res = {'checked': len(out), 'down': downs, 'containers': out}
    _atomic_write_text(pathlib.Path('/home/fred9303/.hermes/state/container_health.json'), json.dumps(res, ensure_ascii=False, indent=2))
    return res


def _load_json_fast(path):
    """msgspec(고속 JSON)로 상태 JSON을 읽는다. 실패하면 표준 json 폴백."""
    p = pathlib.Path(path)
    try:
        import msgspec
        return msgspec.json.decode(p.read_bytes())
    except Exception:
        try:
            import json
            return json.loads(p.read_text(encoding='utf-8'))
        except Exception:
            return {}


def _write_json_fast(path, obj):
    """msgspec.json으로 상태 파일을 쓴다(실패 시 표준 json 폴백)."""
    p = pathlib.Path(path)
    try:
        import msgspec
        _atomic_write_bytes(p, msgspec.json.encode(obj))
        return True
    except Exception:
        try:
            import json
            _atomic_write_text(p, json.dumps(obj, ensure_ascii=False, indent=2))
            return True
        except Exception:
            return False


def write_weekly_report_ods(rows, stamp, out_path='/home/fred9303/.hermes/state/weekly_diet_report.ods'):
    """odfpy로 주간 점검 표를 ODS 스프레드시트로도 저장한다(0토큰, 오프라인 열람·인쇄용)."""
    from odf.opendocument import OpenDocumentSpreadsheet
    from odf.table import Table, TableCell, TableRow
    from odf.text import P
    doc = OpenDocumentSpreadsheet()
    table = Table(name='주간점검')

    def _cell(text):
        c = TableCell(valuetype='string')
        c.addElement(P(text=str(text)))
        return c

    hdr = TableRow()
    hdr.addElement(_cell('점검'))
    hdr.addElement(_cell('결과'))
    table.addElement(hdr)
    for a, b in rows:
        tr = TableRow()
        tr.addElement(_cell(a))
        tr.addElement(_cell(b))
        table.addElement(tr)
    doc.spreadsheet.addElement(table)
    doc.save(str(out_path))
    return out_path


def shim_expiry_report(today=None):
    """기한 초과 # SHIM: 메타와 policy_baseline.json 만료 건수를 0토큰으로 센다.

    - scripts/ 최상위 *.py/*.sh 머리(앞 4KB)에서 `# SHIM: ... review=YYYY-MM-DD` 를 찾는다.
    - review < 오늘 이면 기한 초과 1건.
    - policy_baseline.json 은 expires_at/review_until/valid_until 이 있으면 그 날짜,
      없으면 updated_at(또는 set_at) + POLICY_BASELINE_TTL_DAYS(기본 30일)를 만료일로 본다.
    """
    import datetime, re, json, os
    sd = pathlib.Path('/home/fred9303/.hermes/scripts')
    st = pathlib.Path('/home/fred9303/.hermes/state')
    if today is None:
        today = datetime.date.today()
    rx = re.compile(r'#\s*SHIM:\s*(.+)$', re.M)
    rv = re.compile(r'review\s*=\s*(\d{4}-\d{2}-\d{2})')
    overdue, active, bad = [], [], []
    files = [p for p in list(sd.glob('*.py')) + list(sd.glob('*.sh')) if not p.is_symlink()]
    for p in sorted(files):
        try:
            head = p.read_text(encoding='utf-8', errors='ignore')[:4096]
        except OSError:
            continue
        m = rx.search(head)
        if not m:
            continue
        rm = rv.search(m.group(1))
        if not rm:
            bad.append(p.name)
            continue
        try:
            d = datetime.date.fromisoformat(rm.group(1))
        except ValueError:
            bad.append(p.name)
            continue
        if d < today:
            overdue.append('%s(review=%s)' % (p.name, d.isoformat()))
        else:
            active.append(p.name)
    pol_expired, pol_until = 0, ''
    try:
        pb = json.loads((st / 'policy_baseline.json').read_text(encoding='utf-8'))
        exp = pb.get('expires_at') or pb.get('review_until') or pb.get('valid_until')
        if exp:
            until = datetime.date.fromisoformat(str(exp)[:10])
        else:
            base = str(pb.get('updated_at') or pb.get('set_at') or '')[:10]
            if base:
                ttl = int(os.environ.get('POLICY_BASELINE_TTL_DAYS', '30'))
                until = datetime.date.fromisoformat(base) + datetime.timedelta(days=ttl)
            else:
                until = today
        pol_until = until.isoformat()
        pol_expired = 1 if until < today else 0
    except Exception as _e:
        pol_until = 'read_err:%s' % type(_e).__name__
    line = 'SHIM 만료 점검: 기한초과 %d건/전체 %d건 · policy_baseline.json 만료 %d건(만료일 %s)' % (
        len(overdue), len(overdue) + len(active), pol_expired, pol_until or '-')
    return {'overdue': overdue, 'active': active, 'bad_meta': bad,
            'overdue_count': len(overdue), 'total_shims': len(overdue) + len(active),
            'policy_expired': pol_expired, 'policy_until': pol_until, 'line': line}


def write_weekly_summary(report_pdf=True):
    """주간 점검 결과를 tabulate 표·rich 콘솔·reportlab PDF·ODS로 남긴다(0토큰)."""
    import datetime
    state = pathlib.Path('/home/fred9303/.hermes/state')
    graph_path = pathlib.Path('/home/fred9303/.hermes/services/runtime/dashboard/static/n100_all_parts_graph.json')

    def _load(path):
        return _load_json_fast(path)

    duck = _load(state / 'duckdb_summary.json')
    ds = _load(state / 'datasette_status.json')
    act = _load(state / 'actual_status.json')
    yml = _load(state / 'yaml_health.json')
    ports = _load(state / 'listening_exposure.json')
    cont = _load(state / 'container_health.json')
    graph = _load(graph_path)
    rows = [
        ['duckdb 요약', 'ok' if duck.get('counts') else 'fail'],
        ['datasette', 'ok=%s tables=%s' % (ds.get('ok'), ds.get('table_count'))],
        ['actual-budget', 'http=%s' % act.get('http')],
        ['yaml 설정', 'checked=%s fail=%d' % (yml.get('checked'), len(yml.get('parse_fail', [])))],
        ['외부 노출 포트', str(ports.get('exposed_count'))],
        ['컨테이너 다운', ','.join(cont.get('down', [])) or '없음'],
        ['부품 그래프 연결', '%s/%s' % (graph.get('connected'), graph.get('total'))],
    ]
    try:
        _shim = shim_expiry_report()
        rows.append(['SHIM·정책기준선 만료', _shim['line']])
    except Exception as _e:
        rows.append(['SHIM·정책기준선 만료', '점검실패:%s' % type(_e).__name__])
    stamp = datetime.datetime.now().strftime('%Y-%m-%d %H:%M')
    try:
        from tabulate import tabulate
        md = '# 주간 다이어트 리포트 (%s)\n\n%s\n' % (stamp, tabulate(rows, headers=['점검', '결과'], tablefmt='github'))
    except Exception:
        md = '# 주간 다이어트 리포트 (%s)\n\n%s\n' % (stamp, '\n'.join('%s: %s' % (a, b) for a, b in rows))
    # 261228 PROJ3-READING-LIB-CONFUSION-V1: 주간 리포트 문장 단위 혼동 후보 0원 점검(경고 1줄·관찰만). 롤백: READING_LIB_CONFUSION_V1=0
    try:
        import os as _rl_os
        if str(_rl_os.environ.get("READING_LIB_CONFUSION_V1", "1")).strip().lower() not in ("0", "false", "off", "no", ""):
            import sys as _rl_sys
            _rl_dir = str(pathlib.Path(__file__).resolve().parent)
            if _rl_dir not in _rl_sys.path:
                _rl_sys.path.insert(0, _rl_dir)
            from reading_library_core import detect_unit_confusions as _rl_duc
            _rl_r = _rl_duc("\n".join(" ".join(str(c) for c in r) for r in rows) + "\n" + md)
            _rl_f = _rl_r.get("findings") or []
            print("[관찰 READING_UNIT_CONFUSION_V1] 단위 혼동 후보 %d건%s" % (
                len(_rl_f), (" — " + str(_rl_f[0].get("rule"))) if _rl_f else ""))
    except Exception:
        pass
    _atomic_write_text(state / 'weekly_diet_report.md', md)
    try:
        from rich.console import Console
        from rich.table import Table
        table = Table(title='주간 다이어트 리포트 %s' % stamp)
        table.add_column('점검')
        table.add_column('결과')
        for a, b in rows:
            table.add_row(str(a), str(b))
        Console(force_terminal=False, width=100).print(table)
    except Exception:
        pass
    if report_pdf:
        try:
            from reportlab.lib.pagesizes import A4
            from reportlab.pdfbase import pdfmetrics
            from reportlab.pdfbase.cidfonts import UnicodeCIDFont
            from reportlab.pdfgen import canvas
            pdfmetrics.registerFont(UnicodeCIDFont('HYSMyeongJo-Medium'))
            out_pdf = state / 'weekly_diet_report.pdf'
            c = canvas.Canvas(str(out_pdf), pagesize=A4)
            c.setFont('HYSMyeongJo-Medium', 14)
            c.drawString(40, 800, '주간 다이어트 리포트 (%s)' % stamp)
            c.setFont('HYSMyeongJo-Medium', 10)
            y = 770
            for a, b in rows:
                c.drawString(40, y, '%s : %s' % (a, b))
                y -= 18
            c.save()
        except Exception:
            pass
    try:
        from docx import Document
        doc = Document()
        doc.add_heading('주간 다이어트 리포트 (%s)' % stamp, level=1)
        table = doc.add_table(rows=1, cols=2)
        table.rows[0].cells[0].text = '점검'
        table.rows[0].cells[1].text = '결과'
        for a, b in rows:
            cells = table.add_row().cells
            cells[0].text = str(a)
            cells[1].text = str(b)
        doc.save(str(state / 'weekly_diet_report.docx'))
    except Exception:
        pass
    ods_path = None
    try:
        ods_path = write_weekly_report_ods(rows, stamp)
    except Exception:
        ods_path = None
    try:
        _write_json_fast(state / 'weekly_diet_summary.json',
                         {'stamp': stamp, 'rows': rows, 'ods': bool(ods_path)})
    except Exception:
        pass
    return {'rows': rows, 'stamp': stamp, 'ods': ods_path}


if __name__ == '__main__':
    try:
        print('PROPOSAL_TTL=%s' % expire_stale_proposals_ttl())
    except Exception as e:
        print('PROPOSAL_TTL_ERR=%s' % type(e).__name__)
    try:
        print('DUCKDB_SUMMARY_OK=%s' % refresh_duckdb_summary())
    except Exception as e:
        print('DUCKDB_SUMMARY_ERR=%s' % type(e).__name__)
    try:
        print('REDIS_TTL_SWEEP=%s' % redis_ttl_sweep())
    except Exception as e:
        print('REDIS_TTL_SWEEP_ERR=%s' % type(e).__name__)
    try:
        print('ACTUAL_BUDGET=%s' % actual_budget_health_summary())
    except Exception as e:
        print('ACTUAL_BUDGET_ERR=%s' % type(e).__name__)
    try:
        ds = datasette_status_snapshot()
        print('DATASETTE_STATUS=%s' % {'ok': ds.get('ok'), 'tables': ds.get('table_count'), 'query_rows': ds.get('query_rows')})
    except Exception as e:
        print('DATASETTE_STATUS_ERR=%s' % type(e).__name__)
    try:
        yh = yaml_config_health()
        print('YAML_HEALTH=%s' % {'checked': yh.get('checked'), 'fail': len(yh.get('parse_fail', [])), 'strict_fail': len(yh.get('strict_fail', []))})
    except Exception as e:
        print('YAML_HEALTH_ERR=%s' % type(e).__name__)
    try:
        pe = listening_port_exposure()
        print('LISTEN_EXPOSURE=%s' % {'exposed': pe.get('exposed_count'), 'loopback': pe.get('loopback_count')})
    except Exception as e:
        print('LISTEN_EXPOSURE_ERR=%s' % type(e).__name__)
    try:
        ch = container_health_snapshot()
        print('CONTAINER_HEALTH=%s' % {'checked': ch.get('checked'), 'down': ch.get('down')})
    except Exception as e:
        print('CONTAINER_HEALTH_ERR=%s' % type(e).__name__)
    try:
        print('GIT_SNAPSHOT=%s' % git_snapshot_commit())
    except Exception as e:
        print('GIT_SNAPSHOT_ERR=%s' % type(e).__name__)
    try:
        print(shim_expiry_report()['line'])
    except Exception as e:
        print('SHIM_EXPIRY_ERR=%s' % type(e).__name__)
    try:
        ws = write_weekly_summary()
        print('WEEKLY_SUMMARY_ROWS=%d' % len(ws.get('rows', [])))
        print('WEEKLY_ODS_OK=%s' % bool(ws.get('ods')))
    except Exception as e:
        print('WEEKLY_SUMMARY_ERR=%s' % type(e).__name__)
    # 261228 프로젝트4-9: 주간 복구 예행연습(recovery_drill_sim) 1블록 훅 — 격리 temp 전용(운영 무변경) · 롤백 RECOVERY_DRILL_V1=0 / WEEKLY_RECOVERY_DRILL_V1=0
    try:
        if os.environ.get('WEEKLY_RECOVERY_DRILL_V1', '1').strip().lower() not in ('0', 'false', 'off', 'no'):
            import subprocess as _sp, sys as _sy
            _rdr = _sp.run([_sy.executable, str(pathlib.Path(__file__).resolve().parent / 'recovery_drill_sim.py'), '--compact'],
                           capture_output=True, text=True, timeout=120)
            print('RECOVERY_DRILL_RC=%s' % _rdr.returncode)
    except Exception as e:
        print('RECOVERY_DRILL_ERR=%s' % type(e).__name__)
