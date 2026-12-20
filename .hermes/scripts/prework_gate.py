#!/usr/bin/env python3
"""prework_gate.py — 선작업 대기가 있을 때만 헤르메스 워커를 깨운다.
종료코드 0 = 선작업 있음(실행), 1 = 없음(건너뜀, 실패 아님).
뮤즈1 2026-12-16: 10분마다 무조건 깨우던 것을 조건부로 바꿔 NAS·CPU 낭비를 줄인다.
"""
import glob
import sys

QUEUE = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/대기"
found = glob.glob(QUEUE + "/*선작업*.md")
print(f"prework-gate 선작업 대기 {len(found)}건")
sys.exit(0 if found else 1)
