#!/usr/bin/env python3
"""결함 주입 시험 (구 헤르메스 재발방지 흡수): 예방 도구가 실제로 잡는지 일부러 깨서 확인."""
import subprocess, sys, tempfile, hashlib
from pathlib import Path
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE))
import backup_integrity as bi
def main():
    fails=[]
    with tempfile.TemporaryDirectory() as d:
        f=Path(d)/'sample.bin'; f.write_bytes(b'original'*1000)
        good=hashlib.sha256(f.read_bytes()).hexdigest()
        ok=bi._sha256(f)==good
        print('백업 대조 정상 파일:', '통과' if ok else '실패')
        if not ok: fails.append('정상 파일 거절')
        f.write_bytes(b'changed'*1000)
        caught=bi._sha256(f)!=good
        print('백업 대조 바뀐 파일:', '잡음' if caught else '못 잡음')
        if not caught: fails.append('바뀐 파일 못 잡음')
    for name,cmd,need in [
        ('교훈 찾아주기',[sys.executable,str(HERE/'lesson_attach.py'),'백업 검사'],'관련 교훈'),
        ('건강 한 줄',[sys.executable,str(HERE/'health_lines.py')],'작업판'),
    ]:
        r=subprocess.run(cmd,capture_output=True,text=True,timeout=40)
        ok=need in r.stdout
        print(name+':', '됨' if ok else '안 됨')
        if not ok: fails.append(name)
    print('결함 주입 시험:', '전부 통과' if not fails else '실패 '+', '.join(fails))
    return 1 if fails else 0
if __name__=='__main__': sys.exit(main())
