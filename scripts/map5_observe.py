"""Read-only by default. Only an authorized host may supply a local shared lock."""
import hashlib
import json
import os
import stat
import time
from pathlib import Path

from map5_gap_scanner_v2 import scan

ENV = "MAP5_OBSERVE_V21"
NAME = "r99_map5_observe"
SRC = "library_catalog_v1.json"
DST = "map5_gaps_current.md"
MODE = "<!-- MAP5_OBSERVATION_V21 -->"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read_local(path):
    if path.parent != Path.home()/'.hermes'/'state' or path.name not in (SRC, DST):
        raise ValueError
    directory = os.open(Path.home(), os.O_NOFOLLOW | os.O_DIRECTORY)
    try:
        for part in ('.hermes','state'):
            child = os.open(part, os.O_NOFOLLOW | os.O_DIRECTORY, dir_fd=directory)
            os.close(directory)
            directory = child
        try:
            fd = os.open(path.name, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW, dir_fd=directory)
        except FileNotFoundError:
            if path.name == DST:
                return None
            raise
        with os.fdopen(fd,'rb') as f:
            before = os.fstat(fd)
            if not stat.S_ISREG(before.st_mode) or before.st_nlink != 1 or before.st_size > 3000000:
                raise ValueError
            data = f.read(3000001)
            after = os.stat(path.name,dir_fd=directory,follow_symlinks=False)
            if len(data)!=before.st_size or any(getattr(before,k)!=getattr(after,k)
                        for k in ('st_mode','st_dev','st_ino','st_size','st_mtime_ns','st_ctime_ns','st_nlink')):
                raise ValueError
            return data
    finally:
        os.close(directory)


def unique(items):
    obj=dict(items)
    if len(obj)!=len(items):
        raise ValueError
    return obj


def view(raw):
    catalog=json.loads(raw.decode(),object_pairs_hook=unique)
    total=catalog['summary']['total_files']
    if type(total) is not int or total!=len(catalog['entries']):
        raise ValueError
    result=scan(catalog,{}, {},now=int(time.time()),enabled='1',verify=None)
    if not result['ok'] or not result['rows']:
        raise ValueError
    counts=result['counts']
    n=len(result['rows'])
    if counts.get('PROVEN') or counts.get('UNKNOWN')!=5*n or n+counts['skipped']!=total:
        raise ValueError
    title=f"관찰 전용 · 전체 {total} · 분석 {n} · 제외 {total-n} · 영수증 미입력 UNKNOWN {5*n} · PROVEN 0"
    report=f"{MODE}\n{title}\n\n카탈로그 SHA256 {sha(raw)}\n\n"+result['markdown']
    if len(report.encode())>16384:
        raise ValueError
    return title,report


def r99_map5_observe(apply=False, *, host=None):
    def reply(status,summary='',detail=None):
        return dict(name=NAME,field='map5',ok=status in ('DRY_RUN','OBSERVED'),
                    skipped=status=='SKIP',summary=status+' '+summary,detail=detail or [])
    if os.getenv(ENV)!='1' or os.getenv('MAP5_GAP_SCANNER_V1')=='0':
        return reply('SKIP')
    try:
        root=Path.home()/'.hermes'/'state'
        src,dst=root/SRC,root/DST
        raw=read_local(src)
        title,report=view(raw)
        if apply is False:
            if raw!=read_local(src):
                return reply('WAIT','snapshot')
            return reply('DRY_RUN',title,[report])
        if apply is not True or host is None:
            return reply('WAIT','authority', [report])
        prior=read_local(dst)
        expected='MISSING' if prior is None else sha(prior)
        if prior is not None and not prior.startswith((MODE+'\n').encode()):
            return reply('WAIT','prior_mode')
        lock=host.approved_existing_lock(src,dst)
        if (not isinstance(lock,Path) or lock.parent!=root or lock in (src,dst)
                or not stat.S_ISREG(lock.lstat().st_mode) or lock.lstat().st_nlink!=1):
            return reply('WAIT','lock')
        from zr_modules.zr_core import safe_file_lock, ssot_atomic_write_text
        with safe_file_lock(lock,timeout_sec=0.5,allow_cifs_fallback=False) as mode:
            if mode!='flock' or host.authorize_locked(src,dst,sha(raw),expected,MODE,sha(report.encode())) is not True:
                return reply('WAIT','approval')
            if (read_local(src)!=raw or read_local(dst)!=prior or os.getenv(ENV)!='1'
                    or os.getenv('MAP5_GAP_SCANNER_V1')=='0'):
                return reply('WAIT','drift')
            if prior!=report.encode():
                ssot_atomic_write_text(dst,report)
            if read_local(dst)!=report.encode():
                return reply('WAIT','readback')
        return reply('OBSERVED',title)
    except Exception:
        return reply('WAIT','input_or_lock')
