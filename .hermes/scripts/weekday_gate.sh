#!/bin/bash
# weekday_gate.sh — 리서치·학습자료의 날짜/요일 표기를 최근 N일 문서만 검사 (0=정상, 1=불일치)
DAYS="${1:-3}"
python3 ~/.hermes/scripts/weekday_check.py --recent "$DAYS" \
  /mnt/nas_10tb/hermes/02_투자_자산/리서치 \
  /mnt/nas_10tb/hermes/01_부산교통공사_운전직
