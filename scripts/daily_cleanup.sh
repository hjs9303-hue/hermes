#!/bin/bash
# Hermes daily cleanup — 04:00 KST via hermes-daily-cleanup.timer
# Built by Pickle, 2026-12-11. Safe by design:
#   * docker: dangling images + build cache older than 168h only.
#     never touches running containers, volumes, networks or in-use images.
#   * /tmp/bridge_jobs/*.json older than 7 days, ~/.hermes/logs/*.gz older than 14 days
#   * MEMORY.md size check (warn only, never deletes)
#   * posts one summary event to the pickle bridge /events
set -uo pipefail

DRY="${DRY_RUN:-0}"
H=/home/fred9303/.hermes
JOBS=/tmp/bridge_jobs
LOGF=$H/logs/daily_cleanup.log
BRIDGE=http://127.0.0.1:8090
MEM=$H/memories/MEMORY.md
MEM_LIMIT=4900

mkdir -p "$H/logs"
exec > >(tee -a "$LOGF") 2>&1

ts() { date '+%Y-%m-%d %H:%M:%S'; }
say() { echo "[$(ts)] $*"; }
say "=== daily cleanup start (dry_run=$DRY) ==="

# ---------------------------------------------------------------- 1. docker
img_reclaimed="-"; bld_reclaimed="-"; dangling=0; docker_note="docker 없음/데몬 응답 없음"
if command -v docker >/dev/null 2>&1 && docker info >/dev/null 2>&1; then
  dangling=$(docker images -f dangling=true -q 2>/dev/null | wc -l | tr -d ' ')
  df_before=$(docker system df --format '{{.Type}}={{.Size}}({{.Reclaimable}})' 2>/dev/null | tr '\n' ' ')
  say "docker before: $df_before / dangling=$dangling"
  if [ "$DRY" = "1" ]; then
    img_reclaimed="dry-run: dangling ${dangling}개 대상"
    bld_reclaimed="dry-run: 168h 초과 캐시 대상"
    docker_note="dry-run"
  else
    out_img=$(docker image prune -f 2>&1); rc_img=$?
    img_reclaimed=$(printf '%s\n' "$out_img" | grep -Ei 'reclaimed space|^Total' | tail -1)
    [ -z "$img_reclaimed" ] && img_reclaimed="회수 0B (rc=$rc_img)"
    out_bld=$(docker builder prune -f --filter "until=168h" 2>&1); rc_bld=$?
    bld_reclaimed=$(printf '%s\n' "$out_bld" | grep -Ei 'reclaimed space|^Total' | tail -1)
    [ -z "$bld_reclaimed" ] && bld_reclaimed="회수 0B (rc=$rc_bld)"
    docker_note="rc_img=$rc_img rc_bld=$rc_bld"
    say "image prune: $img_reclaimed"
    say "builder prune: $bld_reclaimed"
    df_after=$(docker system df --format '{{.Type}}={{.Size}}({{.Reclaimable}})' 2>/dev/null | tr '\n' ' ')
    say "docker after: $df_after"
  fi
fi

# ------------------------------------------------- 2. job files / old gz logs
jobs_removed=0; jobs_left=0
if [ -d "$JOBS" ]; then
  jobs_total=$(find "$JOBS" -maxdepth 1 -type f -name '*.json' 2>/dev/null | wc -l | tr -d ' ')
  jobs_old=$(find "$JOBS" -maxdepth 1 -type f -name '*.json' -mtime +7 2>/dev/null | wc -l | tr -d ' ')
  if [ "$DRY" != "1" ] && [ "$jobs_old" != "0" ]; then
    find "$JOBS" -maxdepth 1 -type f -name '*.json' -mtime +7 -delete 2>/dev/null
  fi
  jobs_removed=$jobs_old
  jobs_left=$(find "$JOBS" -maxdepth 1 -type f -name '*.json' 2>/dev/null | wc -l | tr -d ' ')
  say "bridge_jobs: total=$jobs_total removed_7d=$jobs_removed left=$jobs_left"
else
  say "bridge_jobs: 없음"
fi

gz_removed=0; gz_left=0
if [ -d "$H/logs" ]; then
  gz_old=$(find "$H/logs" -maxdepth 1 -type f -name '*.gz' -mtime +14 2>/dev/null | wc -l | tr -d ' ')
  if [ "$DRY" != "1" ] && [ "$gz_old" != "0" ]; then
    find "$H/logs" -maxdepth 1 -type f -name '*.gz' -mtime +14 -delete 2>/dev/null
  fi
  gz_removed=$gz_old
  gz_left=$(find "$H/logs" -maxdepth 1 -type f -name '*.gz' 2>/dev/null | wc -l | tr -d ' ')
  say "logs: gz_removed_14d=$gz_removed gz_left=$gz_left $(du -sh "$H/logs" 2>/dev/null | cut -f1)"
fi


# 261225-LOG-ROTATE-GZIP: 7일 초과 회전 로그 gzip + 30일 초과 아카이브 (열린 파일 제외, 새 크론 없음)
python3 - "$H/logs" "$DRY" <<'PYROT' 2>&1 | tail -1
import gzip, os, re, shutil, subprocess, sys, time
from pathlib import Path
LOGS = Path(sys.argv[1]); dry = sys.argv[2] == "1"; ARCHIVE = LOGS / "archive"
ROT = re.compile(r"\.\d+$"); GZ = re.compile(r"\.gz$")
def is_open(p):
    try:
        return bool(subprocess.run(["lsof", "--", str(p)], capture_output=True, text=True, timeout=10).stdout.strip())
    except Exception:
        return True
if LOGS.is_dir():
    now = time.time(); gz_done = skipped_open = archived = 0
    for p in sorted(LOGS.iterdir()):
        if not p.is_file() or not ROT.search(p.name): continue
        try: age = (now - p.stat().st_mtime) / 86400
        except OSError: continue
        if age < 7: continue
        if is_open(p): skipped_open += 1; continue
        if dry: gz_done += 1; continue
        tmp = p.with_name(p.name + ".gz.tmp")
        try:
            with p.open("rb") as fi, gzip.open(tmp, "wb", compresslevel=6) as fo: shutil.copyfileobj(fi, fo)
            with gzip.open(tmp, "rb") as gz:
                while gz.read(1 << 20): pass
            os.replace(tmp, p.with_name(p.name + ".gz")); p.unlink(); gz_done += 1
        except Exception:
            if tmp.exists():
                try: tmp.unlink()
                except OSError: pass
    for p in sorted(LOGS.iterdir()):
        if not p.is_file() or not GZ.search(p.name): continue
        try: age = (now - p.stat().st_mtime) / 86400
        except OSError: continue
        if age < 30: continue
        if dry: archived += 1; continue
        ARCHIVE.mkdir(parents=True, exist_ok=True)
        try: shutil.move(str(p), str(ARCHIVE / p.name)); archived += 1
        except OSError: pass
    print(f"log_rotate_gzip: gzipped={gz_done} skipped_open={skipped_open} archived={archived} dry={dry}")
PYROT
