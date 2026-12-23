#!/bin/bash
set -u
STG=/home/fred9303/work_staging
NAS=/mnt/nas_10tb/hermes
if ! mountpoint -q /mnt/nas_10tb; then exit 0; fi
for sub in 01_부산교통공사_운전직 02_투자_자산 03_소설; do
  if [ -n "$(ls -A "$STG/$sub" 2>/dev/null)" ]; then
    rsync -a --remove-source-files "$STG/$sub/" "$NAS/$sub/" 2>/dev/null || true
    find "$STG/$sub" -type d -empty -delete 2>/dev/null || true
  fi
done
