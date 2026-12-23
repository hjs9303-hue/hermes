#!/usr/bin/env python3
"""HOT_SYNC — NAS 교재 폴더를 NVMe hot_cache 로 당긴다.

2026-12-11 수리: NAS 폴더 개편으로 shared_cache/nas_index.db 가 99_시스템_운영_백업 아래로
옮겨져, 예전 DB 복사 단계가 (a) 없는 파일을 복사하려다 실패하고 (b) 살아 있어도 오래된
백업 DB 로 새 인덱스를 덮어쓸 수 있었다. 복사 방향이 반대가 되었으므로 DB 단계는 걷어낸다.
nas_index.db 의 원본은 fast_nas_index.py 가 ~/hot_cache 에 직접 만드는 파일 하나뿐이다.
"""
import os
import subprocess
import time

SRC = "/mnt/nas_10tb/hermes/04_에이전트_협업/02_산출물_공부자료"
DST = "/home/fred9303/hot_cache/교재"

os.makedirs(DST, exist_ok=True)
t0 = time.time()
if os.path.exists(SRC):
    subprocess.run(["rsync", "-a", "--exclude", "99_구판", SRC + "/", DST + "/"], timeout=300)
print(f"HOT_SYNC_OK in {time.time()-t0:.2f}s -> {DST}")
