#!/usr/bin/env python3
"""건강 한 줄 요약 (구 헤르메스 건강점수 흡수, 합산 없이 축마다 한 줄). 2026-12-15"""
import subprocess, sys, shutil
from pathlib import Path
SHARED = Path('/mnt/nas_10tb/hermes/04_에이전트_협업/공유')
def count(p):
    return len(list(p.glob('*.md'))) if p.exists() else 0
def main():
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    q = SHARED/'백로그_큐'
    print(f"작업판: 대기 {count(q/'대기')}건 · 보류 {count(q/'보류')}건 · 완료 {count(q/'완료')}건")
    try:
        r = subprocess.run(['systemctl','--user','--failed','--no-legend'], capture_output=True, text=True, timeout=15)
        failed = [l for l in r.stdout.splitlines() if l.strip()]
        print(f"자동 일정 실패: {len(failed)}건" + (f" ({failed[0].split()[0]})" if failed else ''))
    except Exception as e: print(f'자동 일정 실패: 조회 실패 {e}')
    log = q/'증거/구체제P1_20261215/백업대조_실행기록.txt'
    print('백업 대조: ' + ('통과' if log.exists() and 'PASS' in log.read_text(errors='ignore') else '기록 없음'))
    try:
        r = subprocess.run([sys.executable, str(SHARED/'정본에서_파생_만들기.py'), '--check'], capture_output=True, text=True, timeout=30)
        print('정본과 사본: ' + ('맞음' if r.returncode == 0 else '어긋남'))
    except Exception as e: print(f'정본과 사본: 조회 실패 {e}')
    u = shutil.disk_usage('/')
    print(f"서버 용량: {u.used//2**30}기가 사용, {u.free//2**30}기가 남음")
    ev = Path.home()/'.hermes/governance/evidence'
    log2=SHARED/'지표/교훈사용기록.txt'
    used=len(log2.read_text(errors='ignore').splitlines()) if log2.exists() else 0
    cand=SHARED/'지표/교훈후보.md'
    cands=cand.read_text(errors='ignore').count('지문:') if cand.exists() else 0
    print(f'교훈 고리: 붙은 횟수 {used}회 · 후보 {cands}건')
    print(f"검사 증거 파일: {len(list(ev.rglob('*')))}개")
    try:
        import sqlite3
        _db = Path.home()/'.hermes/data/research.db'
        if _db.exists():
            _c = sqlite3.connect(str(_db), timeout=15)
            _q = lambda sql: _c.execute(sql).fetchone()[0]
            _looked = _q("SELECT COUNT(*) FROM usage WHERE ts>=date('now','localtime')")
            _cited = _q("SELECT COUNT(*) FROM usage WHERE ts>=date('now','localtime') AND outcome='cited'")
            _nr = _q("SELECT COUNT(*) FROM (SELECT ticket_id, SUM(outcome='looked') l, SUM(outcome IN ('cited','new_record','dup_blocked')) r FROM usage WHERE ts>=date('now','localtime') AND ticket_id IS NOT NULL GROUP BY ticket_id HAVING l>0 AND r=0)")
            print(f"조사기록 활용(오늘): 조회 {_looked} · 인용 {_cited} · 기록 없이 조사 {_nr}건")
            _c.close()
    except Exception as e:
        print(f"조사기록 활용: 조회 실패 {e}")
    return 0
if __name__ == '__main__': sys.exit(main())
