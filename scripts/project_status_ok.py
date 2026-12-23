#!/usr/bin/env python3
"""261215-45 확인 스크립트 — project_status.py 설치·유닛 연결·양식이 실제로 있는지 본다.
verify_cmd 가 /bin/sh 로 돌리므로 인라인 python -c 를 쓰지 않고 이 파일 경로만 부른다.
"""
import pathlib
import re
import subprocess
import sys

HOME = pathlib.Path('/home/fred9303')
fails = []

# 1) 스크립트가 설치돼 있고 문법이 맞는가
p = HOME / '.hermes/scripts/project_status.py'
if not p.is_file():
    fails.append('project_status.py 없음')
else:
    r = subprocess.run([sys.executable, '-m', 'py_compile', str(p)],
                       capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        fails.append('py_compile 실패: ' + r.stderr.strip()[:200])

# 2) reconcile 유닛 ExecStartPost 에 걸려 있는가(새 타이머 없이 도는 조건)
u = HOME / '.config/systemd/user/hermes-reconcile.service'
if not u.is_file():
    fails.append('hermes-reconcile.service 없음')
else:
    t = u.read_text(encoding='utf-8')
    # 2026-12-22: ExecStartPost 는 reconcile_post_async.py 를 거쳐
    # project_status.py 를 부르는 구조로 바뀌었다. 둘 중 하나면 통과.
    _post = HOME / '.hermes/scripts/reconcile_post_async.py'
    _chain = _post.is_file() and 'project_status.py' in _post.read_text(encoding='utf-8')
    if 'project_status.py' not in t and not ('reconcile_post_async.py' in t and _chain):
        fails.append('ExecStartPost 에 project_status.py 없음')
    if 'ExecStartPost=-' not in t:
        fails.append('ExecStartPost 형식 아님')

# 3) 프로젝트 양식 문서와 자동 칸 표식
proj = pathlib.Path('/mnt/nas_10tb/hermes/04_에이전트_협업/공유/프로젝트')
if not proj.is_dir():
    fails.append('공유/프로젝트 폴더 없음')
elif not (proj / 'README.md').is_file():
    fails.append('프로젝트 README.md 없음')

# 4) 스크립트가 실제로 AUTO 칸을 쓰는가(시험 폴더로 실행)
import tempfile, shutil, os, json
base = pathlib.Path(tempfile.mkdtemp(prefix='psok_'))
try:
    pd = base / 'P' / 'P-261215-확인'
    pd.mkdir(parents=True); (base / 'Q/완료').mkdir(parents=True)
    (pd / 'plan.md').write_text(
        '---\nstatus: "open"\n---\n\n## 연결 티켓\n- 261215-901\n', encoding='utf-8')
    import sqlite3
    _con = sqlite3.connect(base / 'Q/queue.db', timeout=15)
    _con.execute("CREATE TABLE tickets(filename TEXT, id TEXT, folder TEXT)")
    _con.execute("INSERT INTO tickets VALUES('완료/x.md','261215-901','완료')")
    _con.commit(); _con.close()
    env = dict(os.environ, PROJECTS_ROOT=str(base / 'P'), QUEUE_ROOT=str(base / 'Q'))
    r = subprocess.run([sys.executable, str(p)], capture_output=True, text=True, env=env, timeout=60)
    body = (pd / 'plan.md').read_text(encoding='utf-8')
    if r.returncode != 0:
        fails.append('시험 실행 rc=%s' % r.returncode)
    if '**진행률** 1/1 (100%)' not in body:
        fails.append('진행률 자동 기록 안 됨')
    if 'status: "closed"' not in body:
        fails.append('자동 종료 안 됨')
    if body.count('<!-- AUTO:BEGIN -->') != 1:
        fails.append('AUTO 칸 개수 이상')
finally:
    shutil.rmtree(base, ignore_errors=True)

if fails:
    print('FAIL ' + ' | '.join(fails))
    sys.exit(1)
print('OK project_status.py 설치·유닛 연결·양식·자동기록·자동종료 확인')
sys.exit(0)
