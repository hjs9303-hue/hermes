#!/usr/bin/env python3
"""261215-26 확인용: 은퇴 후보 확정 보고서가 자리에 있고 필수 절이 다 있는지 본다."""
import os, sys
p = '/mnt/nas_10tb/hermes/04_에이전트_협업/03_보고서_리서치/2026-12-15_keyring_2_은퇴후보_확정목록.md'
if not os.path.exists(p):
    print('FAIL: 보고서 없음', p); sys.exit(1)
t = open(p, encoding='utf-8').read()
need = ['은퇴 후보', 'A군', 'B군', 'C군', 'D군', '선행 작업', '승인 요청', '확인 명령', '삭제하지 않았습니다']
miss = [n for n in need if n not in t]
if miss:
    print('FAIL: 빠진 절', miss); sys.exit(1)
print('OK: 은퇴 후보 보고서 %d bytes, 필수 절 %d개 모두 있음' % (len(t.encode()), len(need)))
