#!/usr/bin/env python3
"""야간 전체 NAS 인덱스 (nas-indexer.service / 04:30 타이머)

2026-12-11 수리: 인덱스 생성기를 하나로 모았다.
  예전에는 이 스크립트가 따로 '/mnt/nas_10tb/hermes/shared_cache/nas_index.db'(개편 후 사라진 경로)에
  DB 를 만들고 hot_sync 가 NVMe 로 복사하는 2단 구조여서, 경로가 하나만 바뀌어도
  /nas/search 가 영원히 'index_building' 이 됐다.
  이제 fast_nas_index.py 하나가 ~/hot_cache/nas_index.db 를 만들고, 이 타이머는 그걸 야간에
  한 번 돌리는 역할만 한다(스키마·경로 단일).
"""
import os
import runpy
import sys

INDEXER = os.path.expanduser("~/.hermes/scripts/fast_nas_index.py")


def main():
    # 4 워커 기준 실측 약 23분. 중간에 잘리지 않도록 상한을 넉넉히 준다.
    sys.argv = [INDEXER, "--workers", "4", "--max-seconds", "5400"]
    runpy.run_path(INDEXER, run_name="__main__")


if __name__ == "__main__":
    main()
