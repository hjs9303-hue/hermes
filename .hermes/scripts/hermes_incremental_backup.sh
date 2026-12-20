#!/bin/bash
# Hermes 증분 백업 (v3.0 — 2026-07-28)
# 목적: 매시간 변경된 파일만 백업, 5년 운영 지속 가능성 보장
# 
# 3-Tier 백업 전략:
# Tier 1: 로컬 증분 백업 (매시간) - /home/fred9303/.hermes/backups/incremental/
# Tier 2: NAS 풀 백업 (매일) - /mnt/nas_10tb/hermes/backups/full/
# Tier 3: 클라우드 아카이브 (매주) - 별도 프로비저닝 필요

set -u

# ── 설정 ──
TS=$(date +%Y%m%d_%H%M%S)
LOCAL_SRC="${HERMES_LOCAL_SRC:-/home/fred9303/.hermes}"
INCREMENTAL_DIR="${HERMES_INCREMENTAL_DIR:-/home/fred9303/.hermes/backups/incremental}"
FULL_BACKUP_DIR="${HERMES_FULL_BACKUP_DIR:-/home/fred9303/.hermes/backups/full}"
CHECKSUM_FILE="$FULL_BACKUP_DIR/checksums.txt"
LOG_FILE="$FULL_BACKUP_DIR/backup_log.txt"

# ── 로깅 함수 ──
log() { 
    echo "[$(date '+%Y-%m-%d %H:%M:%S')] $1" | tee -a "$LOG_FILE"
}

# ── 1. 전송 실패 자동 재시도 로직 ──
# NAS 전송 실패 시 최대 3회 재시도
nas_sync_with_retry() {
    local src_file="$1"
    local dest_path="$2"
    local max_retries=3
    local retry=0
    
    # CIFS 안정성 문제로 2026-07-28 부터 cp 제거, rsync 전용 전환
    while [ $retry -lt $max_retries ]; do
        if [ -f "$src_file" ] && [ -s "$src_file" ]; then
            ionice -c3 nice -n19 rsync -a --checksum --no-inc-recursive "$src_file" "$dest_path" 2>/dev/null
            if [ $? -eq 0 ] && [ -s "$dest_path" ]; then
                # 전송 후 해시 검증
                LOCAL_SHA=$(sha256sum "$src_file" | cut -d' ' -f1)
                NAS_SHA=$(sha256sum "$dest_path" | cut -d' ' -f1)
                if [ "$LOCAL_SHA" = "$NAS_SHA" ]; then
                    return 0
                else
                    log "WARNING: NAS 해시 불일치 (재시도 $retry/$max_retries)"
                fi
            else
                log "WARNING: rsync 실패 (재시도 $retry/$max_retries)"
            fi
        fi
        
        retry=$((retry + 1))
        log "WARNING: NAS 전송 실패 (시도 $retry/$max_retries)"
        sleep 10
    done
    
    log "ERROR: NAS 전송 3회 실패, 로컬 스테이징 보존"
    return 1
}

# ── 2. 증분 백업 생성 ──
# 이전 24시간 동안 변경된 파일만 백업
log "증분 백업 시작: $TS"

# 변경 파일 목록 생성 (이전 백업 이후 변경된 파일)
LAST_BACKUP=$(ls -t "$INCREMENTAL_DIR"/incremental_*.tar.gz 2>/dev/null | head -1)
if [ -z "$LAST_BACKUP" ]; then
    # 첫 번째 증분 백업: 핵심 파일만
    log "첫 번째 증분 백업: 핵심 파일만"
    ionice -c3 nice -n19 tar czf "$INCREMENTAL_DIR/incremental_$TS.tar.gz" \
        --ignore-failed-read \
        -C "$LOCAL_SRC" \
        construction.md \
        jobs.json \
        config.yaml \
        SOUL.md \
        runtime/state/*/state.db \
        governance/constitution.md \
        runtime/ \
        registry/ \
        scripts/ \
        2>/dev/null
else
    # 이후 백업: 변경된 파일만
    log "변경 파일 감지 중..."
    
    # 변경된 파일 목록을 파일로 저장
    CHANGED_FILES=$(mktemp)
    find "$LOCAL_SRC" -type f -newer "$LAST_BACKUP" 2>/dev/null | \
        grep -v "/backups/" | \
        grep -v "/.git/" | \
        grep -v "/__pycache__/" | \
        grep -v "\.pyc$" > "$CHANGED_FILES"
    
    if [ -s "$CHANGED_FILES" ]; then
        # 변경 파일이 있으면 백업
        ionice -c3 nice -n19 tar czf "$INCREMENTAL_DIR/incremental_$TS.tar.gz" \
            --ignore-failed-read \
            -T "$CHANGED_FILES" 2>/dev/null
        log "변경 파일 백업 완료: $(wc -l < "$CHANGED_FILES")개 파일"
    else
        log "변경 파일 없음 - 백업 스킵"
    fi
    rm -f "$CHANGED_FILES"
fi

# ── 3. 핵심 파일 무조건 백업 (검증용) — 변화 없으면 스킵 =====
ESSENTIAL_TAR="$INCREMENTAL_DIR/latest_essential_$TS.tar.gz"
LAST_ESSENTIAL=$(ls -t "$INCREMENTAL_DIR"/latest_essential_*.tar.gz 2>/dev/null | head -1)
ESSENTIAL_CHANGED=1
if [ -n "$LAST_ESSENTIAL" ] && [ -f "$LAST_ESSENTIAL" ]; then
  LAST_ESSENTIAL_HASH=$(sha256sum "$LAST_ESSENTIAL" | cut -d' ' -f1)
  ionice -c3 nice -n19 tar czf "$ESSENTIAL_TAR" \
      --ignore-failed-read \
      -C "$LOCAL_SRC" \
      construction.md \
      jobs.json \
      config.yaml \
      SOUL.md \
      governance/constitution.md \
      2>/dev/null
  NEW_HASH=$(sha256sum "$ESSENTIAL_TAR" | cut -d' ' -f1)
  if [ "$LAST_ESSENTIAL_HASH" = "$NEW_HASH" ]; then
    rm -f "$ESSENTIAL_TAR"
    ESSENTIAL_CHANGED=0
    log "essential 변경 없음 - 스킵"
  else
    log "essential 변경 감지 - 백업"
  fi
else
  ionice -c3 nice -n19 tar czf "$ESSENTIAL_TAR" \
      --ignore-failed-read \
      -C "$LOCAL_SRC" \
      construction.md \
      jobs.json \
      config.yaml \
      SOUL.md \
      governance/constitution.md \
      2>/dev/null
  log "essential 최초 생성"
fi

# ── 4. 해시 검증 및 NAS 동기화 ──
ESSENTIAL_TAR="$INCREMENTAL_DIR/latest_essential_$TS.tar.gz"
if [ -f "$ESSENTIAL_TAR" ]; then
    LOCAL_SHA=$(sha256sum "$ESSENTIAL_TAR" | cut -d' ' -f1)
    
    # NAS 동기화 (재시도 로직 포함)
    NAS_PATH="/mnt/nas_10tb/hermes/backups/incremental/latest_essential_$TS.tar.gz"
    if nas_sync_with_retry "$ESSENTIAL_TAR" "$NAS_PATH"; then
        NAS_SHA=$(sha256sum "$NAS_PATH" | cut -d' ' -f1)
        if [ "$LOCAL_SHA" = "$NAS_SHA" ]; then
            echo "$TS latest_essential_$TS.tar.gz $LOCAL_SHA" >> "$CHECKSUM_FILE"
            log "NAS 동기화 OK (해시 검증)"
        else
            log "ERROR: NAS 해시 불일치"
        fi
    fi
fi

# ── 5. 7일 초과 증분 백업 정리 ──
find "$INCREMENTAL_DIR" -name "incremental_*.tar.gz" -mtime +7 -delete 2>/dev/null
find "$INCREMENTAL_DIR" -name "latest_essential_*.tar.gz" -mtime +7 -delete 2>/dev/null

log "증분 백업 완료"
echo "DONE:$TS"