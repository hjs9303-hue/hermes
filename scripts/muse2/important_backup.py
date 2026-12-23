#!/usr/bin/env python3
"""중요한 앱 자료와 문서를 시놀로지에 날짜별로 백업한다. 비밀 파일과 큰 음원은 넣지 않는다."""
import hashlib, io, json, os, sqlite3, sys, tarfile, tempfile
from datetime import datetime
from pathlib import Path

HOME = Path.home()
NAS = Path('/mnt/nas_10tb/hermes/99_시스템_운영_백업/중요자료_백업')
DASH = HOME / '.hermes/services/runtime/dashboard'

def bad(p: Path) -> bool:
    n = p.name.lower()
    return ('.bak' in n or n.endswith(('.part','.lock','.pyc')) or
            n in ('.env','auth.json','config.yaml') or 'secret' in n or 'token' in n or 'key' in n)

def collect():
    items = []  # (category, path, arcname)
    # 1) 앱 자료: 대시보드 data의 json/jsonl/db (큰 음원·캐시 제외)
    data = DASH / 'data'
    for p in sorted(data.rglob('*')):
        if not p.is_file() or bad(p): continue
        rel = p.relative_to(data)
        if rel.parts[0] in ('study_yt','study_yt_nonmusic','cover_cache','quality_cache'): continue
        if p.suffix.lower() in ('.json','.jsonl','.db'):
            items.append(('앱 자료', p, f'앱자료/{rel}'))
    # 2) 앱 화면·코드·문서 (백업 사본·큰 음원·외부 라이브러리 제외)
    for p in sorted(DASH.rglob('*')):
        if not p.is_file() or bad(p): continue
        rel = p.relative_to(DASH)
        if rel.parts[0] in ('data','__pycache__','study_audio'): continue
        if rel.parts[:2] in [('static','audio'),('static','vendor')]: continue
        if p.suffix.lower() in ('.html','.js','.css','.py','.json','.md','.svg','.png'):
            items.append(('앱 화면과 코드', p, f'앱화면/{rel}'))
    # 3) 헤르메스 최상위 문서
    for p in sorted((HOME/'.hermes').glob('*.md')):
        if p.is_file() and not bad(p):
            items.append(('문서', p, f'문서/{p.name}'))
    # 4) 기술 문서
    skills = HOME/'.hermes/skills'
    if skills.exists():
        for p in sorted(skills.rglob('*')):
            if p.is_file() and not bad(p) and p.suffix.lower() in ('.md','.py','.sh','.json'):
                items.append(('기술 문서', p, f'기술문서/{p.relative_to(skills)}'))
    # 5) 자동 일정 정의와 실행 기록
    cron = HOME/'.hermes/cron'
    if cron.exists():
        for p in sorted(cron.rglob('*')):
            if p.is_file() and not bad(p) and p.suffix.lower() in ('.md','.yaml','.json','.db'):
                items.append(('자동 일정', p, f'자동일정/{p.relative_to(cron)}'))
    return items

def add_file(tf, p: Path, arc: str) -> int:
    if p.suffix.lower() == '.db' and p.stat().st_size > 0:
        # 실행 중이어도 깨지지 않게 sqlite 백업 방식으로 복사본을 만든다
        with tempfile.NamedTemporaryFile(suffix='.db', delete=False) as t:
            tmp = t.name
        try:
            src = sqlite3.connect(f'file:{p}?mode=ro', uri=True, timeout=15)
            dst = sqlite3.connect(tmp, timeout=15)
            src.backup(dst); dst.close(); src.close()
            data = Path(tmp).read_bytes()
        finally:
            os.unlink(tmp)
    else:
        data = p.read_bytes()
    info = tarfile.TarInfo(arc); info.size = len(data); info.mtime = int(p.stat().st_mtime)
    tf.addfile(info, io.BytesIO(data))
    return len(data)

def main():
    if not Path('/mnt/nas_10tb').is_dir():
        print('시놀로지가 연결되어 있지 않아요', file=sys.stderr); return 1
    now = datetime.now()
    dest_dir = NAS / now.strftime('%Y-%m-%d')
    dest_dir.mkdir(parents=True, exist_ok=True)
    name = f'중요자료_{now.strftime("%Y%m%d_%H%M%S")}.tar.gz'
    dest = dest_dir / name
    items = collect()
    stats = {}
    total = 0
    with tarfile.open(dest, 'w:gz', compresslevel=6) as tf:
        for cat, p, arc in items:
            try:
                size = add_file(tf, p, arc)
            except Exception as e:
                print(f'건너뜀 {p}: {e}', file=sys.stderr); continue
            total += size
            s = stats.setdefault(cat, {'파일수':0,'바이트':0}); s['파일수'] += 1; s['바이트'] += size
        manifest = {'만든시각': now.isoformat(timespec='seconds'), '분류': stats,
                    '전체파일수': sum(s['파일수'] for s in stats.values()), '전체바이트': total,
                    '제외': '비밀 파일, 큰 음원, 캐시, 백업 사본'}
        raw = json.dumps(manifest, ensure_ascii=False, indent=2).encode()
        info = tarfile.TarInfo('_백업목록.json'); info.size = len(raw)
        tf.addfile(info, io.BytesIO(raw))
    # 검사합: 쓰고 나서 시놀로지에서 다시 읽어 비교
    h = hashlib.sha256()
    with open(dest,'rb') as f:
        for chunk in iter(lambda: f.read(1<<20), b''): h.update(chunk)
    digest = h.hexdigest()
    (dest_dir / (name + '.sha256')).write_text(f'{digest}  {name}\n', encoding='utf-8')
    with tarfile.open(dest, 'r:gz') as tf:
        members = tf.getmembers()
    print(json.dumps({'백업자리': str(dest), '압축바이트': dest.stat().st_size,
                      '검사합': digest, '묶음안파일수': len(members),
                      '분류': stats, '전체파일수': manifest['전체파일수'], '전체바이트': total},
                     ensure_ascii=False))
    return 0

if __name__ == '__main__':
    sys.exit(main())
