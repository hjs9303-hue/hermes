#!/usr/bin/env python3
"""이 앱(invest) 모듈 무토큰 자동조립·검수 입구. cron 매분 중앙 스크립트가 파일마다 감지한다."""
import subprocess,sys,pathlib
if __name__=="__main__":
    raise SystemExit(subprocess.run([sys.executable,str(pathlib.Path.home()/".hermes/scripts/modular_zero_auto.py"),"--app","invest"]+sys.argv[1:], timeout=60).returncode)
