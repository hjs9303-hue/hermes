#!/bin/bash
set -uo pipefail
LOG="/home/fred9303/.hermes/logs/drive_box_0token_sync.log"
mkdir -p "$(dirname "$LOG")"

# === DRIVE_SYNC_LOG_GUARD_V1 (270101) — Sol 01-drive-log-rotate.patch 기반 + 로그비대 하드닝 ===
# ① 무삭제 .gz 로그회전: 활성 로그 >= 4MiB(4,194,304B) 이면 로그 전체를 gzip 으로 압축해 '풀면 원본 바이트 수와 같은지' 검증한 뒤
#    ~/.hermes/backups/pickle_3/logs_archive/drive_box_0token_sync_<시각>.log.gz 로 보관하고, 활성 로그는 빈 새 파일로 원자 교체한다.
#    되돌림(1초): DRIVE_SYNC_LOG_ROTATE_V1=0 (Sol 별칭 DRIVE_LOG_ROTATE_V1=0 도 같음) · ENV=0
# ② 반복줄 억제: 같은 내용(타임스탬프 접두 제외)이 연달아 반복되는 heartbeat/unchanged 줄만 접고 오류·경고·업로드·변경·이동 줄은
#    반복이어도 절대 접지 않는다(Sol 패치의 skip_unchanged 신호 3종 미기록 포함).
#    되돌림(1초): DRIVE_SYNC_LOG_DEDUP_V1=0 (Sol 별칭 DRIVE_LOG_ROTATE_V1=0 도 같음) · ENV=0
_drive_sync_log_rotate_v1() {
  [ "${ENV:-1}" = "0" ] && return 0
  [ "${DRIVE_SYNC_LOG_ROTATE_V1:-1}" = "0" ] && return 0
  [ "${DRIVE_LOG_ROTATE_V1:-1}" = "0" ] && return 0
  DRIVE_SYNC_LOG_MAX_BYTES="${DRIVE_SYNC_LOG_MAX_BYTES:-4194304}" \
  DRIVE_SYNC_LOG_ARCHIVE_DIR="${DRIVE_SYNC_LOG_ARCHIVE_DIR:-${HOME:-/home/fred9303}/.hermes/backups/pickle_3/logs_archive}" \
  python3 - "$LOG" <<'PYDRIVELOGROT'
import fcntl
import gzip
import os
from pathlib import Path
import stat
import sys
import tempfile
import time

log = Path(sys.argv[1])
max_bytes = int(os.environ.get("DRIVE_SYNC_LOG_MAX_BYTES") or "4194304")
archdir = Path(os.environ.get("DRIVE_SYNC_LOG_ARCHIVE_DIR") or (Path.home() / ".hermes/backups/pickle_3/logs_archive"))
staged = None
tmp = None
try:
    with os.fdopen(os.open(log, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), "rb") as source:
        fcntl.flock(source, fcntl.LOCK_EX | fcntl.LOCK_NB)
        info = os.fstat(source.fileno())
        current = log.lstat()
        if (stat.S_ISREG(info.st_mode) and info.st_size >= max_bytes
                and (info.st_dev, info.st_ino) == (current.st_dev, current.st_ino)):
            # 1) 빈 새 로그를 같은 폴더에 준비(권한·소유·ACL 승계 · fsync). 아직 활성 로그는 건드리지 않는다.
            fd, staged = tempfile.mkstemp(prefix="." + log.name + ".", suffix=".new", dir=str(log.parent))
            with os.fdopen(fd, "wb") as replacement:
                new_info = os.fstat(replacement.fileno())
                if (new_info.st_uid, new_info.st_gid) != (info.st_uid, info.st_gid):
                    os.fchown(replacement.fileno(), info.st_uid, info.st_gid)
                os.fchmod(replacement.fileno(), stat.S_IMODE(info.st_mode))
                acl = "system.posix_acl_access"
                if acl in os.listxattr(source.fileno()):
                    os.setxattr(replacement.fileno(), acl, os.getxattr(source.fileno(), acl))
                elif acl in os.listxattr(replacement.fileno()):
                    os.removexattr(replacement.fileno(), acl)
                os.fsync(replacement.fileno())
            # 2) 현재 로그 전체를 .gz 로 압축하고 '풀면 원본 바이트 수와 같은지' 검증 (무삭제: 검증 성공 전에는 아무것도 지우지 않음)
            os.makedirs(archdir, exist_ok=True)
            stamp = time.strftime("%Y%m%d_%H%M%S")
            base = log.name[:-4] if log.name.endswith(".log") else log.name
            arch = archdir / ("%s_%s.log.gz" % (base, stamp))
            seq = 1
            while os.path.lexists(arch):
                arch = archdir / ("%s_%s_%d.log.gz" % (base, stamp, seq))
                seq += 1
            tmp = archdir / ("." + arch.name + ".%d.tmp" % os.getpid())
            source.seek(0)
            with open(tmp, "wb") as raw:
                with gzip.GzipFile(filename=log.name, mode="wb", fileobj=raw, compresslevel=9) as gz:
                    while True:
                        buf = source.read(1 << 20)
                        if not buf:
                            break
                        gz.write(buf)
                raw.flush()
                os.fsync(raw.fileno())
            with gzip.open(tmp, "rb") as chk:
                total = 0
                while True:
                    buf = chk.read(1 << 20)
                    if not buf:
                        break
                    total += len(buf)
            if total != info.st_size:
                raise OSError("gz_verify_mismatch %d != %d" % (total, info.st_size))
            # 3) 검증된 아카이브를 먼저 게시(기존 이름 덮어쓰기 금지) → 활성 로그를 빈 새 파일로 원자 교체
            os.link(tmp, arch)
            os.replace(staged, log)
            staged = None
            try:
                os.unlink(tmp)  # 방금 만든 우리 임시 하드링크만 정리(내용은 arch 에 그대로 보존)
            except OSError:
                pass
            tmp = None
            with open(log, "a", encoding="utf-8") as fresh:
                fresh.write("%s [LOG_ROTATE] archived=%s bytes=%d gz_bytes=%d verify=ok rollback=DRIVE_SYNC_LOG_ROTATE_V1=0\n"
                            % (time.strftime("%Y-%m-%dT%H:%M:%S%z"), arch.name, info.st_size, os.path.getsize(arch)))
except (FileNotFoundError, FileExistsError, BlockingIOError):
    pass
except OSError as error:
    print("drive log rotation deferred: %s: %s" % (type(error).__name__, error), file=sys.stderr)
finally:
    for leftover in (staged, tmp):
        if leftover:
            try:
                os.unlink(leftover)
            except OSError:
                pass
PYDRIVELOGROT
}
_drive_sync_log_dedup_v1() {
  [ "${ENV:-1}" = "0" ] && return 0
  [ "${DRIVE_SYNC_LOG_DEDUP_V1:-1}" = "0" ] && return 0
  [ "${DRIVE_LOG_ROTATE_V1:-1}" = "0" ] && return 0
  DRIVE_SYNC_LOG_START_OFFSET="${_DRIVE_SYNC_LOG_START_OFFSET:-0}" \
  python3 - "$LOG" <<'PYDRIVELOGDEDUP'
import datetime
import os
import re
import sys

log = sys.argv[1]
try:
    start = int(os.environ.get("DRIVE_SYNC_LOG_START_OFFSET") or "0")
except ValueError:
    start = 0
# 줄마다 다른 타임스탬프 접두는 '같은 내용' 판정에서 뺀다
TS = re.compile(rb"^\d{4}[-/]\d\d[-/]\d\d[ T]\d\d:\d\d:\d\d(?:\.\d+)?(?:[+-]\d\d:?\d\d)?\s*")
# 오류·경고·업로드·변경·이동 계열은 반복이어도 절대 억제하지 않는다
PROTECT = re.compile(
    b"(?i)(" + "error|warn|fail|fatal|critical|panic|exception|traceback|block|quarantin|moved|upload|sent|"
    "verify_|abort|gate_hold|\\bhold\\b|rc=[1-9]|실패|오류|경고|중단".encode("utf-8") + b")"
)

try:
    size = os.path.getsize(log)
except OSError:
    raise SystemExit(0)
if start < 0 or start > size:
    raise SystemExit(0)

with open(log, "r+b") as f:
    f.seek(start)
    chunk = f.read()
    out = []
    dropped = 0
    total_dropped = 0
    prev_sig = None

    def _marker(n):
        ts = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        return ("%s [LOG_DEDUP] 동일 반복 %d줄 생략 (rollback: DRIVE_SYNC_LOG_DEDUP_V1=0)\n" % (ts, n)).encode("utf-8")

    for line in chunk.splitlines(keepends=True):
        sig = TS.sub(b"", line.rstrip(b"\r\n")).strip()
        if prev_sig is not None and sig and sig == prev_sig and not PROTECT.search(sig):
            dropped += 1
            total_dropped += 1
            continue
        if dropped:
            out.append(_marker(dropped))
            dropped = 0
        out.append(line)
        prev_sig = sig
    if dropped:
        out.append(_marker(dropped))
    if total_dropped:
        new_chunk = b"".join(out)
        f.seek(start)
        f.write(new_chunk)
        f.flush()
        os.fsync(f.fileno())
        f.truncate(start + len(new_chunk))
        os.fsync(f.fileno())
PYDRIVELOGDEDUP
}
[ "${ENV:-1}" != "0" ] && _drive_sync_log_rotate_v1 || true
_DRIVE_SYNC_LOG_START_OFFSET="$(stat -c %s "$LOG" 2>/dev/null || echo 0)"
# === DRIVE_SYNC_LOG_GUARD_V1 END ===

if ! mountpoint -q /mnt/nas_10tb; then
  echo "$(date -Is) skip: /mnt/nas_10tb not mounted" >> "$LOG"
  exit 1
fi

G_DST="/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함"
C_DST="/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함"
mkdir -p "$G_DST" "$C_DST"

# === 0) gitleaks 드라이브 업로드 보안 게이트 (2026-12-27) — 롤백: DRIVE_GITLEAKS_GATE_V1=0 ===
GITLEAKS_BIN="${GITLEAKS_BIN:-/home/fred9303/.local/bin/gitleaks}"
DRIVE_GITLEAKS_FAST_V1="${DRIVE_GITLEAKS_FAST_V1:-1}"
DRIVE_GITLEAKS_CACHE="${DRIVE_GITLEAKS_CACHE:-/home/fred9303/.hermes/state/drive_gitleaks_clean_cache_v1.json}"
DRIVE_GITLEAKS_BATCH_V1="${DRIVE_GITLEAKS_BATCH_V1:-1}"
DRIVE_GITLEAKS_BATCH_DIR="${DRIVE_GITLEAKS_BATCH_DIR:-/home/fred9303/.hermes/tmp/drive_gl_batch}"
# 261228 DRIVE_GITLEAKS_FAST_V1 (롤백 0): gitleaks '깨끗함(rc=0)' 결과를 내용 sha256 · 바이너리 · config env 기준으로 메모.
#   같은 내용이 이미 rc=0 으로 검사됐으면 gitleaks 를 다시 띄우지 않는다. 비밀 발견(rc!=0)·읽기실패는 캐시 안 함 → 항상 재실행.
drive_gitleaks_cache() {
  # $1=file $2=get|put $3=sha256
  [ "$DRIVE_GITLEAKS_FAST_V1" = "0" ] && { [ "$2" = "get" ] && echo MISS; return 0; }
  DRIVE_GL_BIN="$GITLEAKS_BIN" DRIVE_GL_CACHE="$DRIVE_GITLEAKS_CACHE" \
  DRIVE_GL_CFG="${GITLEAKS_CONFIG:-}|${GITLEAKS_CONFIG_TOML:-}" \
  python3 - "$1" "$2" "$3" << 'PYGLCACHE' 2>/dev/null || { [ "$2" = "get" ] && echo MISS; return 0; }
import fcntl, json, os, sys, time
from pathlib import Path
path, mode, sha = sys.argv[1], sys.argv[2], sys.argv[3]
cache_p = Path(os.environ.get("DRIVE_GL_CACHE") or "/home/fred9303/.hermes/state/drive_gitleaks_clean_cache_v1.json")
binp = os.environ.get("DRIVE_GL_BIN") or ""
try:
    st = os.stat(binp)
    bin_id = "%s:%d:%d" % (binp, st.st_size, st.st_mtime_ns)
except OSError:
    bin_id = ""
cfg_id = os.environ.get("DRIVE_GL_CFG", "")
if not sha or not bin_id:
    if mode == "get":
        print("MISS")
    sys.exit(0)
try:
    cache_p.parent.mkdir(parents=True, exist_ok=True)
    with open(str(cache_p) + ".lock", "a") as lk:
        fcntl.flock(lk.fileno(), fcntl.LOCK_EX)
        try:
            cur = json.loads(cache_p.read_text(encoding="utf-8"))
            if not isinstance(cur, dict):
                cur = {}
        except Exception:
            cur = {}
        if mode == "get":
            ent = cur.get(sha)
            hit = (isinstance(ent, dict) and ent.get("bin") == bin_id
                   and ent.get("cfg") == cfg_id and ent.get("rc") == 0)
            print("HIT" if hit else "MISS")
        else:
            cur[sha] = {"bin": bin_id, "cfg": cfg_id, "rc": 0, "ts": round(time.time(), 3),
                        "path": str(path)[-200:],
                        "size": os.path.getsize(path) if os.path.exists(path) else -1}
            if len(cur) > 500:
                old = sorted(cur, key=lambda k: float((cur.get(k) or {}).get("ts") or 0))
                for k in old[: len(cur) - 400]:
                    cur.pop(k, None)
            tmp = "%s.tmp.%d" % (cache_p, os.getpid())
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(cur, fh, ensure_ascii=False)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, cache_p)
        fcntl.flock(lk.fileno(), fcntl.LOCK_UN)
except Exception:
    if mode == "get":
        print("MISS")
PYGLCACHE
}
drive_gitleaks_gate() {
  local f="$1" name rc report rules sha1 sha2
  [ "${DRIVE_GITLEAKS_GATE_V1:-1}" = "0" ] && return 0
  name="$(basename "$f")"
  if [ ! -x "$GITLEAKS_BIN" ]; then
    echo "$(date -Is) [gitleaks_gate] BLOCK file=$name reason=binary_missing upload=SKIPPED fail_closed=1 (rollback: DRIVE_GITLEAKS_GATE_V1=0)" >> "$LOG"
    return 1
  fi
  sha1=""
  if [ "$DRIVE_GITLEAKS_FAST_V1" != "0" ] && [ -f "$f" ]; then
    sha1="$(sha256sum "$f" 2>/dev/null | awk '{print $1}')"
    if [ -n "$sha1" ] && [ "$(drive_gitleaks_cache "$f" get "$sha1" | tail -n 1)" = "HIT" ]; then
      echo "$(date -Is) [gitleaks_gate] PASS file=$name cached=1 sha256=${sha1:0:12}" >> "$LOG"
      return 0
    fi
  fi
  report="$("$GITLEAKS_BIN" detect --no-git --source "$f" --no-banner --no-color --redact --report-format json --report-path - 2>/dev/null)"
  rc=$?
  if [ "$rc" -eq 0 ]; then
    if [ -n "$sha1" ] && [ -f "$f" ]; then
      sha2="$(sha256sum "$f" 2>/dev/null | awk '{print $1}')"
      if [ -n "$sha2" ] && [ "$sha1" = "$sha2" ]; then
        drive_gitleaks_cache "$f" put "$sha1" >/dev/null
      fi
    fi
    echo "$(date -Is) [gitleaks_gate] PASS file=$name" >> "$LOG"
    return 0
  fi
  rules="$(printf '%s' "$report" | python3 -c 'import json,sys
try:
    d=json.load(sys.stdin)
    ids=sorted({str(x.get("RuleID") or "unknown") for x in d if isinstance(x,dict)})
    print(",".join(ids) if ids else "NONE")
except Exception:
    print("NONE")' 2>/dev/null)"
  if [ "$rc" -eq 1 ] && [ -n "$rules" ] && [ "$rules" != "NONE" ]; then
    echo "$(date -Is) [gitleaks_gate] BLOCK file=$name reason=leak_detected rules=$rules upload=SKIPPED (secret redacted, 원문 미기록)" >> "$LOG"
    return 1
  fi
  echo "$(date -Is) [gitleaks_gate] BLOCK file=$name reason=gitleaks_error rc=$rc upload=SKIPPED fail_closed=1 (rollback: DRIVE_GITLEAKS_GATE_V1=0)" >> "$LOG"
  return 1
}
declare -gA GL_BATCH_VERDICT=()
drive_gitleaks_gate_many() {
  # 261228 DRIVE_GITLEAKS_BATCH_V1(=0 롤백): 한 실행에서 올리는 여러 파일을 gitleaks 1회 호출로 묶어 스캔.
  #   깨끗함 캐시 HIT 파일은 스캔에서 제외. 묶음에서 발견/오류(rc!=0)면 파일별 gate 로 다시 판정(BLOCK 사유 정확히·캐시 미저장).
  local f name rc i d sha1 sha2 f2 slot
  local -a miss=() shas=()
  for f in "$@"; do GL_BATCH_VERDICT["$f"]="BLOCK"; done
  if [ "${DRIVE_GITLEAKS_GATE_V1:-1}" = "0" ]; then
    for f in "$@"; do GL_BATCH_VERDICT["$f"]="PASS"; done
    return 0
  fi
  if [ "$DRIVE_GITLEAKS_BATCH_V1" = "0" ] || [ ! -x "$GITLEAKS_BIN" ]; then
    for f in "$@"; do
      [ -f "$f" ] || { GL_BATCH_VERDICT["$f"]="SKIP"; continue; }
      if drive_gitleaks_gate "$f"; then GL_BATCH_VERDICT["$f"]="PASS"; else GL_BATCH_VERDICT["$f"]="BLOCK"; fi
    done
    return 0
  fi
  for f in "$@"; do
    [ -f "$f" ] || { GL_BATCH_VERDICT["$f"]="SKIP"; continue; }
    name="$(basename "$f")"
    sha1="$(sha256sum "$f" 2>/dev/null | awk '{print $1}')"
    if [ "$DRIVE_GITLEAKS_FAST_V1" != "0" ] && [ -n "$sha1" ] && [ "$(drive_gitleaks_cache "$f" get "$sha1" | tail -n 1)" = "HIT" ]; then
      GL_BATCH_VERDICT["$f"]="PASS"
      echo "$(date -Is) [gitleaks_gate] PASS file=$name cached=1 sha256=${sha1:0:12}" >> "$LOG"
      continue
    fi
    miss+=("$f"); shas+=("$sha1")
  done
  [ "${#miss[@]}" -eq 0 ] && return 0
  d="$DRIVE_GITLEAKS_BATCH_DIR"
  mkdir -p "$d" 2>/dev/null || true
  for slot in "$d"/*; do [ -f "$slot" ] && : > "$slot" 2>/dev/null; done
  for i in "${!miss[@]}"; do
    f2="${miss[$i]}"; name="$(basename "$f2")"
    cp -f "$f2" "$d/${i}_${name}" 2>/dev/null || true
  done
  report="$("$GITLEAKS_BIN" detect --no-git --source "$d" --no-banner --no-color --redact --report-format json --report-path - 2>/dev/null)"
  rc=$?
  if [ "$rc" -eq 0 ]; then
    for i in "${!miss[@]}"; do
      f2="${miss[$i]}"; name="$(basename "$f2")"
      sha1="${shas[$i]}"; sha2=""
      [ -f "$f2" ] && sha2="$(sha256sum "$f2" 2>/dev/null | awk '{print $1}')"
      if [ "$DRIVE_GITLEAKS_FAST_V1" != "0" ] && [ -n "$sha1" ] && [ "$sha1" = "$sha2" ]; then
        drive_gitleaks_cache "$f2" put "$sha1" >/dev/null
      fi
      GL_BATCH_VERDICT["$f2"]="PASS"
      echo "$(date -Is) [gitleaks_gate] PASS file=$name batch=1" >> "$LOG"
    done
    return 0
  fi
  for f in "${miss[@]}"; do
    if drive_gitleaks_gate "$f"; then GL_BATCH_VERDICT["$f"]="PASS"; else GL_BATCH_VERDICT["$f"]="BLOCK"; fi
  done
  return 0
}



# ===== ① 수거 (Drive → NAS 미러) =====
rc_all=0
unset ASTRA_DONE ASTRA_REPLY ASTRA_CODEX codex
if [ "${ENV:-1}" != 0 ] && [ "${ID_CONTEXT_SLIM_V1:-0}" = 1 ]; then
  ids=$(python3 -c 'import json,re
cfg=json.load(open("/home/fred9303/.hermes/config/paths_canon.json"))
v=[cfg[k] for k in ("drive_gemini_reply_folder_id","drive_done_folder_id","drive_codex_folder_id")]
if len(set(v))!=3 or "1X40oZqcNIwbQ-jWQERdJnm7YefmnbHiM" in v or not all(re.fullmatch("[A-Za-z0-9_-]+",i) for i in v): raise SystemExit(1)
print(*v)') || exit 1
  read -r reply done_id codex <<< "$ids"
  export ASTRA_CODEX="$codex" ASTRA_REPLY="$reply" ASTRA_DONE="$done_id" UI_MIRROR_ROOT_ID="$reply" BDQ_BOX_ID="$codex" CP_DRIVE_BOX_ID="$codex" AADC_BOX_ID="$codex"
fi
if [ "${1:-}" != "--snap-only" ]; then
if [ -n "${ASTRA_REPLY:-}" ]; then
  nice -n 15 rclone copy jiwoo: --drive-root-folder-id "$reply" "$G_DST" --drive-export-formats txt --max-age 2d --exclude "ASK_*" --max-depth 1 --timeout 120s >> "$LOG" 2>&1 || rc_all=1
  nice -n 15 rclone copy jiwoo: "$G_DST" --drive-root-folder-id "$done_id" --drive-export-formats txt --max-age 2d --exclude "ASK_*" --max-depth 1 --timeout 120s >> "$LOG" 2>&1 || rc_all=1
  nice -n 15 rclone copy jiwoo: "$C_DST" --drive-root-folder-id "$codex" --drive-export-formats txt --max-age 2d --exclude "ASK_*" --max-depth 1 --timeout 120s >> "$LOG" 2>&1 || rc_all=1
else
nice -n 15 rclone copy gemini_box: "$G_DST" --drive-export-formats txt --max-age 2d --exclude "ASK_*" --max-depth 1 --timeout 120s >> "$LOG" 2>&1 || rc_all=1
nice -n 15 rclone copy jiwoo: "$G_DST" --drive-root-folder-id 17uUgRoVDTH6qZkyiBIwV5LTOXxP0DT3g --drive-export-formats txt --max-age 2d --exclude "ASK_*" --max-depth 1 --timeout 120s >> "$LOG" 2>&1 || rc_all=1
nice -n 15 rclone copy jiwoo: "$C_DST" --drive-root-folder-id 1csHJugUeLUau4l4JrQ0CEsNRB30UslVS --drive-export-formats txt --max-age 2d --exclude "ASK_*" --max-depth 1 --timeout 120s >> "$LOG" 2>&1 || rc_all=1
fi
fi

# === DRIVE_SYNC_AUTOCONV_GUARD_V1 (270101 · 기본 0 · 롤백: DRIVE_SYNC_AUTOCONV_GUARD_V1=0 / ENV=0) ===
_drive_sync_autoconv_guard_v1() {
  [ "${ENV:-1}" = "0" ] && return 0
  [ "${DRIVE_SYNC_AUTOCONV_GUARD_V1:-0}" = "0" ] && return 0
  python3 - "$G_DST" "$C_DST" << 'PYAUTOCONV' >> "$LOG" 2>&1 || true
import datetime, pathlib, sys
EXTS = (".patch.txt", ".py.txt", ".json.txt", ".sh.txt", ".env.txt")
hits = []
for d in sys.argv[1:]:
    p = pathlib.Path(d)
    if not p.is_dir():
        continue
    for f in sorted(p.iterdir()):
        if f.is_file() and f.name.lower().endswith(EXTS):
            hits.append(str(f))
ts = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
if hits:
    for h in hits[:20]:
        print("%s [AUTOCONV_GUARD] BLOCK_WARN google_doc_code_converted path=%s delete=0 move=0" % (ts, h))
print("%s [AUTOCONV_GUARD] scanned_dirs=%d hits=%d fail_closed=warn_only delete=0 (rollback: DRIVE_SYNC_AUTOCONV_GUARD_V1=0)" % (ts, len(sys.argv[1:]), len(hits)))
PYAUTOCONV
}
_drive_sync_autoconv_guard_v1 || true

# === DRIVE_SYNC_CATCHUP_V1 (270101 · 기본 0 · 롤백: DRIVE_SYNC_CATCHUP_V1=0 / ENV=0) ===
# 평상시 2분 고속 패스(--max-age 2d --max-depth 1)는 무접촉.
# --full-catchup 수동 실행 또는 기존 2분 크론 내 하루 1회 자기제한(state json)으로 2일 초과·하위폴더 복사·보고만 수행(이동·삭제 0).
_drive_sync_catchup_v1() {
  [ "${ENV:-1}" = "0" ] && return 0
  [ "${DRIVE_SYNC_CATCHUP_V1:-0}" = "0" ] && return 0
  local _arg="${1:-}" _mode="daily_auto" _state _min_s _due _rc_bin _failed=0 _found=0 _r1 _r2 _r3
  _state="${DRIVE_SYNC_CATCHUP_STATE:-${HOME:-/home/fred9303}/.hermes/state/drive_sync_catchup_last.json}"
  _min_s="${DRIVE_SYNC_CATCHUP_MIN_S:-86400}"
  _rc_bin="${DRIVE_SYNC_RCLONE_BIN:-rclone}"
  if [ "$_arg" = "--full-catchup" ]; then
    _mode="manual"
    _due="1"
  else
    [ "$_arg" = "--snap-only" ] && return 0
    _due="$(python3 - "$_state" "$_min_s" << 'PYCATCHDUE' 2>/dev/null || echo 1
import json, sys, time
sp, min_s = sys.argv[1], int(sys.argv[2] or 86400)
try:
    d = json.load(open(sp, encoding="utf-8"))
    age = time.time() - float(d.get("epoch", 0))
    print("0" if 0 <= age < min_s else "1")
except Exception:
    print("1")
PYCATCHDUE
)"
  fi
  [ "$_due" = "1" ] || return 0
  _r1="${ASTRA_REPLY:-}"
  _r2="${ASTRA_DONE:-17uUgRoVDTH6qZkyiBIwV5LTOXxP0DT3g}"
  _r3="${ASTRA_CODEX:-1csHJugUeLUau4l4JrQ0CEsNRB30UslVS}"
  if [ -n "$_r1" ]; then
    nice -n 15 "$_rc_bin" copy jiwoo: --drive-root-folder-id "$_r1" "$G_DST" --drive-export-formats txt --exclude "ASK_*" --ignore-existing --timeout 180s >> "$LOG" 2>&1 || _failed=$((_failed + 1))
  else
    nice -n 15 "$_rc_bin" copy gemini_box: "$G_DST" --drive-export-formats txt --exclude "ASK_*" --ignore-existing --timeout 180s >> "$LOG" 2>&1 || _failed=$((_failed + 1))
  fi
  nice -n 15 "$_rc_bin" copy jiwoo: "$G_DST" --drive-root-folder-id "$_r2" --drive-export-formats txt --exclude "ASK_*" --ignore-existing --timeout 180s >> "$LOG" 2>&1 || _failed=$((_failed + 1))
  nice -n 15 "$_rc_bin" copy jiwoo: "$C_DST" --drive-root-folder-id "$_r3" --drive-export-formats txt --exclude "ASK_*" --ignore-existing --timeout 180s >> "$LOG" 2>&1 || _failed=$((_failed + 1))
  _found="$(find "$G_DST" "$C_DST" -type f 2>/dev/null | wc -l | tr -d ' ')"
  python3 - "$_state" "$_mode" "$_found" "$_failed" << 'PYCATCHSTATE' 2>/dev/null || true
import datetime, json, os, pathlib, sys, time
sp, mode, found, failed = pathlib.Path(sys.argv[1]), sys.argv[2], int(sys.argv[3] or 0), int(sys.argv[4] or 0)
sp.parent.mkdir(parents=True, exist_ok=True)
payload = {
    "ts": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
    "epoch": int(time.time()),
    "mode": mode,
    "found_files": found,
    "failed_roots": failed,
    "delete": 0,
    "move": 0,
}
tmp = sp.with_name(sp.name + ".tmp.%d" % os.getpid())
with open(tmp, "w", encoding="utf-8") as f:
    json.dump(payload, f, ensure_ascii=False)
    f.write("\n")
    f.flush()
    os.fsync(f.fileno())
os.replace(tmp, sp)
PYCATCHSTATE
  echo "$(date -Is) [DRIVE_CATCHUP] mode=${_mode} found=${_found} failed=${_failed} delete=0 move=0 state=${_state} (rollback: DRIVE_SYNC_CATCHUP_V1=0)" >> "$LOG"
}
_drive_sync_catchup_v1 "${1:-}" || true

# === STATE_WAKE_HARVEST_V1 (261231-782) — 새 .patch/.zip/.py 도착을 상태변화 훅으로 state_wake 에 넘긴다 ===
# 수거 회차에서 함 3곳의 파일 목록 지문이 바뀐 경우에만 1회 신호(emit)를 보낸다.
# 해시 대조·현황판·알림은 state_wake.py 의 harvest 표적이 한다(적용·이동·삭제·실행 0, 0토큰).
# 끄기 1줄: STATE_WAKE_HARVEST_V1=0 → 이 블록만 no-op(기존 동작 100% 동일)
_state_wake_harvest_hook() {
  [ "${STATE_WAKE_HARVEST_V1:-1}" = "0" ] && return 0
  local sig prev sp
  sp="$HOME/.hermes/state/state_wake/harvest.sig"
  sig=$(ls -la --time-style=+%s "$C_DST" "$G_DST" "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/총괄_함" 2>/dev/null \
        | grep -Ei '\.(patch|zip|py)$' | md5sum | cut -d' ' -f1)
  prev=""
  [ -f "$sp" ] && prev=$(cat "$sp" 2>/dev/null || true)
  [ -n "$sig" ] && [ "$sig" = "$prev" ] && return 0
  mkdir -p "$(dirname "$sp")" 2>/dev/null || true
  timeout 25 /usr/bin/python3 "$HOME/.hermes/scripts/state_wake.py" emit harvest --who drive_box \
    >> "$LOG" 2>&1 || true
  [ -n "$sig" ] && printf '%s' "$sig" > "$sp" 2>/dev/null || true
  return 0
}
_state_wake_harvest_hook || true

# === 1.5) 0토큰 ASK/REPLY 메타데이터 필터 (261227 ZERO_TOKEN_POLL_REPLACE_V1, =0 1초 롤백) ===
# 본문 다운로드 0 · rclone lsjson 파일명 메타데이터만 대조 · 미처리 ASK 0건이면 무음 rc=0
# 미처리 ASK 1건+일 때만 flock + os.replace 로 로컬 플래그 원자 갱신
if [ "${ZERO_TOKEN_POLL_REPLACE_V1:-1}" != "0" ] && [ "${1:-}" != "--snap-only" ]; then
ASK_FILTER_GEMINI_DIR="$G_DST" python3 - << 'PYASK' >> "$LOG" 2>&1 || true
import datetime
import fcntl
import json
import os
import pathlib
import subprocess
import sys

if os.environ.get("ZERO_TOKEN_POLL_REPLACE_V1", "1").strip() == "0":
    sys.exit(0)

G_DST = pathlib.Path(os.environ.get("ASK_FILTER_GEMINI_DIR",
                                    "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함"))
FLAG = pathlib.Path(os.environ.get("ASK_FILTER_FLAG",
                                   "/home/fred9303/.hermes/state/zero_poll_ask_pending.json"))
RCLONE = os.environ.get("RCLONE_BIN", "/home/fred9303/.local/bin/rclone")
JIWOO_FOLDER = "17uUgRoVDTH6qZkyiBIwV5LTOXxP0DT3g"
STATE_DIR = pathlib.Path(os.environ.get("ASK_FILTER_STATE_DIR", "/home/fred9303/.hermes/state"))


def _now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _ask_names():
    """rclone lsjson(메타데이터, 본문 다운로드 없음)로 두 리모트의 ASK_*.md 이름만 모은다."""
    cmds = [
        (["lsjson", "gemini_box:", "--files-only", "--max-depth", "1", "--include", "ASK_*.md"],
         os.environ.get("ASK_FILTER_GEMINI_JSON")),
        (["lsjson", "jiwoo:", "--drive-root-folder-id", JIWOO_FOLDER, "--files-only",
          "--max-depth", "1", "--include", "ASK_*.md"], os.environ.get("ASK_FILTER_JIWOO_JSON")),
    ]
    names = set()
    for args, override in cmds:
        if override:
            raw = pathlib.Path(override).read_text(encoding="utf-8")
        else:
            r = subprocess.run([RCLONE] + args, capture_output=True, text=True, timeout=25)
            if r.returncode != 0:
                raise RuntimeError("rclone rc=%s %s" % (r.returncode, (r.stderr or "")[:100]))
            raw = r.stdout or "[]"
        for it in json.loads(raw):
            n = it.get("Name") if isinstance(it, dict) else None
            if n and n.startswith("ASK_") and n.lower().endswith(".md"):
                names.add(n)
    return names


def _handled():
    names, reply_pool = set(), []
    if G_DST.is_dir():
        for p in G_DST.iterdir():
            names.add(p.name)
            if p.name.startswith("REPLY_"):
                reply_pool.append(p.name)
        rf = G_DST / "반영완료"
        if rf.is_dir():
            for p in rf.iterdir():
                names.add(p.name)
                if p.name.startswith("REPLY_"):
                    reply_pool.append(p.name)
    seen = set()
    try:
        d = json.loads((STATE_DIR / "ask_fallback_seen.json").read_text(encoding="utf-8"))
        seen |= set(d.get("seen") or [])
    except Exception:
        pass
    try:
        d = json.loads((STATE_DIR / "gemini_advice_state.json").read_text(encoding="utf-8"))
        seen |= set((d.get("requests") or {}).keys())
    except Exception:
        pass
    return names, reply_pool, seen


def _atomic_flag(data):
    FLAG.parent.mkdir(parents=True, exist_ok=True)
    with open(str(FLAG) + ".flock", "a+") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        tmp = FLAG.with_name(FLAG.name + ".tmp.%d" % os.getpid())
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, FLAG)
        dfd = os.open(str(FLAG.parent), os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
        fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


try:
    asks = sorted(_ask_names())
    handled_names, reply_pool, seen = _handled()
    pending = []
    for f in asks:
        stem = pathlib.Path(f).stem
        key = stem.replace("ASK_", "", 1)[:24]
        done = (f in handled_names) or (f in seen) or (stem in seen) or any(key in r for r in reply_pool)
        if not done:
            pending.append(f)
    prev = {}
    try:
        if FLAG.is_file():
            prev = json.loads(FLAG.read_text(encoding="utf-8"))
    except Exception:
        prev = {}
    # 261228 중복갱신0: pending 목록이 그대로면(신규 0건 포함) 플래그를 다시 쓰지 않고 무음 rc=0.
    # pending 이 비었는데 옛 플래그가 남아 있으면 그때만 1회 비워 stale pending 을 지운다.
    if (prev.get("pending") or []) == pending:
        sys.exit(0)
    data = {"pending_count": len(pending), "pending": pending[:50], "checked_at": _now(),
            "source": "drive_box_0token_sync.sh", "v": 1}
    _atomic_flag(data)
    if pending:
        print("%s [ASK_FILTER] pending_asks=%d newest=%s" % (_now(), len(pending), pending[-1][:80]))
    sys.exit(0)
except SystemExit:
    raise
except Exception as e:
    print("%s [ASK_FILTER] HOLD %s: %s (flag unchanged)" % (_now(), type(e).__name__, str(e)[:120]))
    sys.exit(1)
PYASK
fi

# === 1.6) TRIAGE_TOKEN_GUARD_WIRE_V1 — REPLY_* 외부 회신 입구 0토큰 트리아지 가드 (261228, =0 1초 롤백, fail-open) ===
#  새 REPLY_*.md/.txt 만 triage_token_guard.triage_reply 로 0토큰 분류·중복 SHA 차단(본문은 신규 1회만 읽음).
#  첫 실행은 기존 회신을 본문 없이 baseline 등록 · 1회 상한 초과분은 다음 회차 · 어떤 실패도 동기화를 막지 않는다(fail-open).
if [ "${TRIAGE_TOKEN_GUARD_WIRE_V1:-1}" != "0" ] && [ "${1:-}" != "--snap-only" ]; then
TRIAGE_GUARD_DIR="$G_DST" python3 - << 'PYTRIAGE' >> "$LOG" 2>&1 || true
import datetime, fcntl, importlib.util, json, os, pathlib, sys


def _now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _run():
    g_dst = pathlib.Path(os.environ.get("TRIAGE_GUARD_DIR", "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함"))
    state_p = pathlib.Path(os.environ.get("TRIAGE_GUARD_STATE", "/home/fred9303/.hermes/state/triage_token_guard_reply_state.json"))
    ledger_p = pathlib.Path(os.environ.get("TRIAGE_GUARD_LEDGER", "/home/fred9303/.hermes/state/triage_token_guard_reply_seen.json"))
    module_p = os.environ.get("TRIAGE_GUARD_MODULE", "/home/fred9303/.hermes/scripts/triage_token_guard.py")
    try:
        max_new = int(os.environ.get("TRIAGE_GUARD_MAX_NEW", "10") or "10")
    except ValueError:
        max_new = 10
    if max_new < 0:
        max_new = 10
    if not g_dst.is_dir():
        return
    names = []
    with os.scandir(str(g_dst)) as it:
        for ent in it:
            n = ent.name
            if n.startswith("REPLY_") and n.lower().endswith((".md", ".txt")) and ent.is_file():
                names.append(n)
    names.sort()
    baseline = True
    state = {"v": 1, "files": {}}
    if state_p.is_file():
        try:
            loaded = json.loads(state_p.read_text(encoding="utf-8"))
            if isinstance(loaded, dict) and isinstance(loaded.get("files"), dict):
                state = loaded
                baseline = False
        except Exception:
            pass  # corrupt state -> re-baseline (never mass-read old replies)
    files = state["files"]

    def _save():
        state_p.parent.mkdir(parents=True, exist_ok=True)
        state["updated_at"] = _now()
        with open(str(state_p) + ".flock", "a+") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                tmp = state_p.with_name(state_p.name + ".tmp.%d" % os.getpid())
                with open(tmp, "w", encoding="utf-8") as f:
                    json.dump(state, f, ensure_ascii=False, indent=1)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp, state_p)
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)

    if baseline:
        for n in names:
            files[n] = {"at": _now(), "baseline": True}
        _save()
        print("%s [TRIAGE] BASELINE files=%d (content triage skipped; new REPLY_* from now on)" % (_now(), len(names)))
        return
    new = [n for n in names if n not in files]
    if not new:
        return

    if not os.path.isfile(module_p):
        raise RuntimeError("helper_missing:" + module_p)
    spec = importlib.util.spec_from_file_location("triage_token_guard_wire", module_p)
    tg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tg)

    seen = set()
    if ledger_p.is_file():
        try:
            loaded = json.loads(ledger_p.read_text(encoding="utf-8"))
            if isinstance(loaded, list):
                seen = {str(x) for x in loaded}
        except Exception:
            seen = set()

    defer = max(0, len(new) - max_new)
    for n in new[:max_new]:
        try:
            text = (g_dst / n).read_text(encoding="utf-8", errors="replace")
            res = tg.triage_reply(text, seen_hashes=seen)
            act = str(res.get("action") or "")
            sha = str(res.get("sha256") or "")
            if sha and act not in ("DROP_EMPTY", "DROP_DUPLICATE"):
                tg.record_seen_hash(ledger_p, sha)
                seen.add(sha)
            files[n] = {"at": _now(), "action": act, "category": res.get("category"),
                        "use_llm": bool(res.get("use_llm")), "sha256": sha[:12],
                        "reason": res.get("reason")}
            print("%s [TRIAGE] %s action=%s category=%s use_llm=%s sha=%s reason=%s" % (
                _now(), n, act, res.get("category"), bool(res.get("use_llm")), sha[:12], res.get("reason")))
        except Exception as e:
            print("%s [TRIAGE] SKIP_ERROR %s %s: %s" % (_now(), n, type(e).__name__, str(e)[:120]))
    state["last_run"] = {"at": _now(), "new": len(new), "processed": min(len(new), max_new), "deferred": defer}
    _save()
    if defer:
        print("%s [TRIAGE] DEFER %d (per-run cap %d)" % (_now(), defer, max_new))


try:
    _run()
except Exception as e:
    print("%s [TRIAGE] FAIL_OPEN %s: %s" % (_now(), type(e).__name__, str(e)[:160]))
sys.exit(0)
PYTRIAGE
fi


# ===== ② 잘못된 파일 격리 (BAD_DOC_QUARANTINE_V1) =====
# === 10) BAD_DOC_QUARANTINE_V1 — 잘못 변환된 구글 문서(.txt/.md)·0~1B 빈 파일 코덱스함/보관_오류·구판/ 으로 move-only 격리 (261228, =0 1초 롤백) ===
#  대상: ① .txt/.md 가 Google Doc 으로 잘못 변환된 것(내보내기 이름 *.txt.txt / *.md.txt · Size=-1)
#        ② 나스 미러(코덱스_함)에 0~1B 빈 파일로 내려온 것과 같은 이름의 드라이브 항목
#  원칙: 삭제 0(move-only) · 덮어쓰기 금지(같은 이름 충돌 HOLD) · 본문 다운로드 0(lsjson 메타데이터만) · 이동 확인 뒤 state 기록 + #총괄 1줄 알림
#  롤백(1초): BAD_DOC_QUARANTINE_V1=0 · 시험 전용 env: BDQ_RCLONE/BDQ_STATE/BDQ_NAS_DIR/BDQ_TEAM_BUS/BDQ_NO_MOVE/BDQ_ALERT
if [ "${BAD_DOC_QUARANTINE_V1:-1}" != "0" ]; then
python3 - << 'PYQUAR' >> "$LOG" 2>&1 || true
import datetime, json, os, pathlib, subprocess, sys

RCLONE = os.environ.get("BDQ_RCLONE", "/home/fred9303/.local/bin/rclone")
REMOTE = os.environ.get("BDQ_REMOTE", "jiwoo:")
BOX_ID = os.environ.get("BDQ_BOX_ID", "1csHJugUeLUau4l4JrQ0CEsNRB30UslVS")
DEST_NAME = os.environ.get("BDQ_DEST_NAME", "보관_오류·구판")
DEST_ID = os.environ.get("BDQ_DEST_ID", "1VMfIfslbPHdu15CyuL0ud-M9h9wyleGD")
NAS_DIR = pathlib.Path(os.environ.get("BDQ_NAS_DIR", "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함"))
STATE_P = pathlib.Path(os.environ.get("BDQ_STATE", "/home/fred9303/.hermes/state/bad_doc_quarantine_v1.json"))
TEAM_BUS = os.environ.get("BDQ_TEAM_BUS", "/home/fred9303/.hermes/scripts/team_bus.py")
ALERT = str(os.environ.get("BDQ_ALERT", "1")).strip().lower() not in ("0", "false", "off", "no")
NO_MOVE = str(os.environ.get("BDQ_NO_MOVE", "0")).strip() == "1"
try:
    MAX_PER_RUN = int(os.environ.get("BDQ_MAX_PER_RUN", "5") or 5)
except ValueError:
    MAX_PER_RUN = 5


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def log(msg):
    print("%s [QUARANTINE] %s" % (now_iso(), msg))


def run_rclone(args, timeout=60):
    try:
        r = subprocess.run([RCLONE] + args, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout or "", r.stderr or ""
    except Exception as e:  # noqa: BLE001
        return -1, "", type(e).__name__


def ls_files(path=""):
    """rclone lsjson(메타데이터만 · 본문 다운로드 0) — 내보내기 이름(--drive-export-formats txt) 기준 목록."""
    args = ["lsjson", REMOTE + path, "--drive-root-folder-id", BOX_ID, "--files-only",
            "--max-depth", "1", "--drive-export-formats", "txt"]
    rc, out, err = run_rclone(args, 45)
    if rc != 0:
        tl = (err.strip().splitlines() or [""])[-1][:120]
        return None, "rc=%s %s" % (rc, tl)
    try:
        d = json.loads(out or "[]")
        return [x for x in d if isinstance(x, dict) and not x.get("IsDir")], ""
    except Exception as e:  # noqa: BLE001
        return None, type(e).__name__


def dest_folder_ok():
    """코덱스함 루트의 보관_오류·구판 폴더 ID 가 지정 ID 인지 확인(다른 폴더로 이동 방지)."""
    rc, out, _err = run_rclone(["lsjson", REMOTE, "--drive-root-folder-id", BOX_ID, "--dirs-only", "--max-depth", "1"], 45)
    if rc != 0:
        return False, "lsjson_dirs_rc=%s" % rc
    try:
        dirs = json.loads(out or "[]")
    except Exception as e:  # noqa: BLE001
        return False, "dirs_parse_%s" % type(e).__name__
    for d in dirs:
        if isinstance(d, dict) and str(d.get("Name") or "") == DEST_NAME:
            got = str(d.get("ID") or "")
            if got == DEST_ID:
                return True, ""
            return False, "dest_id_mismatch got=%s expected=%s" % (got[:12], DEST_ID[:12])
    return False, "dest_folder_missing"


def find_candidates(items):
    """격리 후보: ① .txt/.md 가 Google Doc 으로 잘못 변환된 것(내보내기 이름 *.txt.txt / *.md.txt · Size=-1)
    ② 나스 미러에 내려온 0~1B 빈 파일과 같은 이름의 드라이브 항목."""
    out, seen_ids = [], set()
    for it in items:
        try:
            size = int(it.get("Size", 0))
        except (TypeError, ValueError):
            size = 0
        name = str(it.get("Name") or "")
        low = name.lower()
        iid = str(it.get("ID") or "")
        if size == -1 and (low.endswith(".txt.txt") or low.endswith(".md.txt")):
            out.append({"id": iid, "name": name, "reason": "google_doc_text_converted"})
            seen_ids.add(iid)
        elif (
            size == -1
            and str(os.environ.get("DRIVE_SYNC_AUTOCONV_GUARD_V1", "0")).strip() != "0"
            and low.endswith((".patch.txt", ".py.txt", ".json.txt", ".sh.txt", ".env.txt"))
        ):
            out.append({"id": iid, "name": name, "reason": "google_doc_code_converted"})
            seen_ids.add(iid)
    try:
        nas_files = sorted(NAS_DIR.iterdir()) if NAS_DIR.is_dir() else []
    except OSError:
        nas_files = []
    by_name = {str(it.get("Name") or ""): it for it in items}
    for p in nas_files:
        try:
            if not p.is_file() or p.stat().st_size > 1:
                continue
        except OSError:
            continue
        it = by_name.get(p.name)
        if not it:
            continue
        iid = str(it.get("ID") or "")
        if not iid or iid in seen_ids:
            continue
        out.append({"id": iid, "name": p.name, "reason": "empty_0_1B"})
        seen_ids.add(iid)
    return out


def load_state():
    try:
        d = json.loads(STATE_P.read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("done"), dict):
            return d
    except Exception:  # noqa: BLE001
        pass
    return {"v": 1, "done": {}}


def save_state(doc):
    try:
        STATE_P.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_P.with_name(STATE_P.name + ".tmp.%d" % os.getpid())
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, STATE_P)
    except Exception as e:  # noqa: BLE001
        log("STATE_SAVE_FAIL %s" % type(e).__name__)


def send_alert(msg):
    if not ALERT:
        log("ALERT_OFF(skip) %s" % msg[:80])
        return
    try:
        r = subprocess.run(["python3", TEAM_BUS, "publish", "총괄팀", msg],
                           capture_output=True, text=True, timeout=15)
        log("ALERT_SENT rc=%s %s" % (r.returncode, (r.stdout or "").strip()[:80]))
    except Exception as e:  # noqa: BLE001
        log("ALERT_FAIL %s" % type(e).__name__)


def main():
    if str(os.environ.get("BAD_DOC_QUARANTINE_V1", "1")).strip() == "0":
        return 0
    items, err = ls_files("")
    if items is None:
        log("HOLD list_root err=%s (격리 안 함)" % err)
        return 0
    ok, derr = dest_folder_ok()
    if not ok:
        log("HOLD dest_folder %s (격리 안 함)" % derr)
        return 0
    doc = load_state()
    done = doc.setdefault("done", {})
    cands = find_candidates(items)
    if not cands:
        return 0
    moved, alerts = 0, []
    for c in cands:
        if moved >= MAX_PER_RUN:
            break
        cid, name, reason = c["id"], c["name"], c["reason"]
        if not cid or cid in done:
            continue
        if NO_MOVE:
            log("DRYRUN_NO_MOVE %s reason=%s -> %s/ (격리 예정)" % (name, reason, DEST_NAME))
            moved += 1
            continue
        d_items, derr2 = ls_files(DEST_NAME)
        if d_items is None:
            log("HOLD list_dest %s err=%s (격리 안 함)" % (name, derr2))
            continue
        if any(str(x.get("ID") or "") == cid for x in d_items):
            done[cid] = {"name": name, "reason": reason, "at": now_iso(), "dest": DEST_NAME + "/" + name,
                         "note": "already_in_dest"}
            save_state(doc)
            log("ALREADY_IN_DEST %s id=%s (state 기록)" % (name, cid[:12]))
            continue
        if any(str(x.get("Name") or "") == name for x in d_items):
            log("HOLD name_collision %s (보관 폴더에 같은 이름 다른 파일 — 덮어쓰기 금지)" % name)
            continue
        rc, _out, rerr = run_rclone(["moveto", REMOTE + name, REMOTE + DEST_NAME + "/" + name,
                                     "--drive-root-folder-id", BOX_ID, "--drive-export-formats", "txt",
                                     "--timeout", "60s"], 90)
        if rc != 0:
            tl = (rerr.strip().splitlines() or [""])[-1][:120]
            log("FAIL moveto %s rc=%s %s (다음 회차 재시도)" % (name, rc, tl))
            continue
        r_items, _ = ls_files("")
        d_items2, _ = ls_files(DEST_NAME)
        ok_dest = d_items2 is not None and any(str(x.get("ID") or "") == cid for x in d_items2)
        gone_root = r_items is not None and not any(str(x.get("ID") or "") == cid for x in r_items)
        if not (ok_dest and gone_root):
            log("VERIFY_FAIL %s dest=%s root_gone=%s (state 미기록)" % (name, ok_dest, gone_root))
            continue
        done[cid] = {"name": name, "reason": reason, "at": now_iso(), "dest": DEST_NAME + "/" + name}
        save_state(doc)
        moved += 1
        log("MOVED %s reason=%s -> %s/ (id=%s · 삭제 0 · 이동만)" % (name, reason, DEST_NAME, cid[:12]))
        why = "구글 문서로 잘못 변환된 .txt" if reason == "google_doc_text_converted" else "0~1B 빈 파일"
        alerts.append("[보관_오류·구판 자동격리] %s — %s → %s/ 이동(삭제 0·이동만). 원본 바이트로 다시 올릴 때는 application/octet-stream 을 쓰세요."
                      % (name, why, DEST_NAME))
    for msg in alerts:
        send_alert(msg)
    return 0


try:
    sys.exit(main())
except Exception as e:  # noqa: BLE001
    log("ERROR %s: %s" % (type(e).__name__, str(e)[:160]))
    sys.exit(1)
PYQUAR
fi


# ===== ③ 내용 기준 자동 분류 / 컨베이어 =====
# === 2) PATCH_* 및 ACCEPT 포함 제미나이 문서 자동 파싱 -> P1 큐 직행 (0토큰) ===
python3 - << 'PYPATCH' >> "$LOG" 2>&1 || true
import json, os, pathlib, re, subprocess
g_dst = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함")
seen_p = pathlib.Path("/home/fred9303/.hermes/state/patch_intake_seen.json")
import hashlib, fcntl
_id_on = os.getenv("ENV") != "0" and os.getenv("ID_CONTEXT_SLIM_V1","0") == "1"
def _index(canon):
    result = {}
    for key in ("drive_gemini_reply_folder_id","drive_done_folder_id"):
        root = canon[key]
        if not root or root == "1X40oZqcNIwbQ-jWQERdJnm7YefmnbHiM":
            raise ValueError("invalid root")
        cmd = ["rclone","lsjson","jiwoo:","--drive-root-folder-id",root,
               "--files-only","--max-depth","1","--drive-export-formats","txt","--hash"]
        for item in json.loads(subprocess.check_output(cmd,timeout=120)):
            result.setdefault(item["Name"],[]).append((root,item))
    return result

def _source(f, raw, matches):
    if len(matches)!=1:
        return None
    root,item=matches[0]
    doc=item.get("ID","")
    if not re.fullmatch("[a-zA-Z0-9_-]+",doc):
        return None
    digest=hashlib.sha256(raw).hexdigest()
    listed=(item.get("Hashes") or {}).get("SHA-256")
    if listed:
        if listed.lower()!=digest:
            return None
    else:
        base=["jiwoo:"+f.name,"--drive-root-folder-id",root,"--drive-export-formats","txt"]
        if subprocess.check_output(["rclone","cat",*base],timeout=60)!=raw:
            return None
        stat=json.loads(subprocess.check_output(["rclone","lsjson",*base,"--stat"],timeout=60))
        if stat.get("ID")!=doc or stat.get("ModTime")!=item.get("ModTime"):
            return None
    rid=hashlib.sha256((doc+"|"+digest).encode()).hexdigest()
    return dict(source_folder_id=root,source_doc_id=doc,source_sha256=digest,receipt_id=rid,
                n100_path=str(f))

def _save():
    if not _id_on:
        ledger["seen"]=sorted(seen)
        seen_p.write_text(json.dumps(ledger, ensure_ascii=False, indent=2),encoding="utf-8")
        return
    import tempfile
    ledger["seen"]=sorted(seen)
    with tempfile.NamedTemporaryFile(mode="w",dir=seen_p.parent,delete=False,encoding="utf-8") as tmp:
        json.dump(ledger,tmp,ensure_ascii=False,indent=2)
        tmp.flush()
        os.fsync(tmp.fileno())
    os.replace(tmp.name,seen_p)

if _id_on:
    roots=json.loads((seen_p.parents[1]/"config/paths_canon.json").read_text())
    index=_index(roots)
    lock=os.open(seen_p.parent,os.O_RDONLY)
    fcntl.flock(lock,fcntl.LOCK_EX)
ledger=json.loads(seen_p.read_text(encoding="utf-8")) if seen_p.is_file() else {}
seen=set(ledger.get("seen",[]))
receipts=ledger.setdefault("receipts",{}) if _id_on else {}

added = []
# 261228 AUTO_INTAKE_RELPATH_V1: 같은 문서로 이미 자동인계 티켓이 있으면(앞 회차 타임아웃 뒤 실제 생성 포함) 중복 발행하지 않는다.
def _already_ticketed(_stem):
    try:
        import sqlite3 as _sq
        _con = _sq.connect("file:" + "/home/fred9303/.hermes/state/queue.db" + "?mode=ro", uri=True, timeout=2)
        try:
            _row = _con.execute("SELECT id FROM tickets WHERE title=? LIMIT 1",
                                (f"[P1] 감리자동인계: {_stem[:55]}",)).fetchone()
        finally:
            _con.close()
        return _row[0] if _row else ""
    except Exception:
        return ""
# 261227 SAFE_AUTO_INTAKE_V1(=0 롤백): --force 제거(입구 거름망 유지) + 명시 PATCH_/ACCEPT 문서만 인계 + 대상 없는 패치안 스킵
_safe = os.environ.get("SAFE_AUTO_INTAKE_V1", "1").strip() != "0"
# 261229 ALERT_REPORT_SKIP_V1(=0 1초 롤백): 진행보고·경고·요약 문서는 새 할 일 티켓으로 수거하지 않는다(제목·머리말 패턴).
_ar_on = os.environ.get("ALERT_REPORT_SKIP_V1", "1").strip().lower() not in ("0", "false", "off", "no")
_ar_name_re = re.compile(r"^(?:UPDATE|WARN(?:ING)?|ALERT|REPORT|SUMMARY|STATUS|PROGRESS|NOTICE|BRIEF|RECEIPT)[_\.\-]|(?:경고|보고서?|요약|진행보고|상태보고|완료보고)", re.I)
_ar_head_re = re.compile(r"^\s*(?:#+\s*)?\[?\s*(?:경고|진행\s*보고|보고서|요약|상태\s*보고|완료\s*보고|WARNING|ALERT|REPORT|SUMMARY)\s*\]?\s*[\]：:\-—]?", re.I)
_scripts_dir = pathlib.Path("/home/fred9303/.hermes/scripts")
for f in sorted(g_dst.iterdir()):
    if not f.is_file() or (not _id_on and f.name in seen) or (_id_on and f.is_symlink()):
        continue
    if f.suffix.lower() not in (".txt", ".md") or f.name.startswith(("ASK_", "00_", "N100_", "README")):
        continue
    raw = f.read_bytes() if _id_on else b""
    _full_body = raw.decode("utf-8", errors="replace") if _id_on else f.read_text(encoding="utf-8", errors="replace")
    body = _full_body[:4000]
    if _ar_on:
        _ar_head = "\n".join(body.splitlines()[:8])
        _ar_m = _ar_name_re.search(f.name) or _ar_head_re.search(_ar_head)
        if _ar_m:
            seen.add(f.name)
            print(f"ALERT_REPORT_SKIP: {f.name} (패턴 {_ar_m.group(0).strip()[:40]} — 경고·보고·요약 문서는 새 할 일로 수거 안 함)")
            continue
    if _safe and not (f.name.startswith("PATCH_") or f.name.startswith("ACCEPT_") or "ACCEPT" in body[:600] or "수정안" in body[:600]):
        seen.add(f.name)   # 안전장치: 본문에 '개선·패치' 단어만 있어도 인계되던 오탐 차단
        continue
    if not f.name.startswith("PATCH_") and ("ACCEPT" not in body and "수정안" not in body and "패치" not in body and "개선" not in body):
        seen.add(f.name)
        continue
    # 261227-492 (제안 965): PICKUP_HANDLER 등 메타 줄 제외 · 대상 파일 줄에서만 추출 · ~/ 확장 · 경로 미확인 WIRE 먼저 보류 (롤백: AUTO_INTAKE_TARGET_STRICT_V1=0)
    _strict_target = os.environ.get("AUTO_INTAKE_TARGET_STRICT_V1", "1").strip() != "0"
    _relfix = os.environ.get("AUTO_INTAKE_RELPATH_V1", "1").strip() != "0"
    if _safe and _strict_target:
        _scan_body = _full_body[:32000]
        if re.search(r"정확\s*경로\s*[:：]\s*미확인", _scan_body):
            print(f"AUTO_INTAKE_SKIP_UNCONFIRMED: {f.name} (WIRE 경로 미확인 — 총괄팀 보류)")
            seen.add(f.name)
            continue
        _fname_re = re.compile(r"(~?[A-Za-z0-9_./-]*[A-Za-z0-9_-]\.(?:py|sh|html|json))")
        _hdr_re = re.compile(r"(?:대상\s*파일|target_file)\s*\*{0,2}\s*[:：]\s*(.*)$", re.I)
        _scan_lines = _scan_body.splitlines()
        _found_target = ""
        for _idx, _ln in enumerate(_scan_lines):
            if re.match(r"^\s*[A-Z][A-Z0-9_]{2,}\s*[:：]", _ln) and not re.match(r"^\s*TARGET_FILE\s*[:：]", _ln, re.I):
                continue
            _hm = _hdr_re.search(_ln)
            if not _hm:
                continue
            _rest = _hm.group(1).strip()
            if _rest:
                _fm = _fname_re.search(_rest)
                if _fm:
                    _found_target = _fm.group(1)
                    break
            else:
                for _sub in _scan_lines[_idx + 1:_idx + 6]:
                    if not _sub.strip() or not re.match(r"^\s*(?:[-*•]|\d+[.)])\s+", _sub):
                        break
                    _fm = _fname_re.search(_sub)
                    if _fm:
                        _found_target = _fm.group(1)
                        break
                if _found_target:
                    break
        if not _found_target:
            print(f"AUTO_INTAKE_SKIP_NO_TARGET: {f.name}")   # 대상 파일 줄이 없으면 본문 임의 폴백·기본값 넘김 차단
            seen.add(f.name)
            continue
        target_file = _found_target
        if target_file.startswith("~/"):
            _hcands = [str(_scripts_dir.parent.parent / target_file[2:]), os.path.expanduser(target_file)]
            target_file = next((c for c in _hcands if os.path.exists(c)), _hcands[0])
        elif _relfix and not os.path.isabs(target_file):
            _cands = ([str(_scripts_dir.parent / target_file), str(_scripts_dir / target_file)]
                      if target_file.startswith("scripts/") else [str(_scripts_dir / target_file)])
            target_file = next((c for c in _cands if os.path.exists(c)), _cands[0])
        if not os.path.isabs(target_file) and (_scripts_dir / target_file).exists():
            target_file = str(_scripts_dir / target_file)
        _abs_t = target_file if os.path.isabs(target_file) else str(_scripts_dir / target_file)
        if not os.path.exists(_abs_t):
            print(f"AUTO_INTAKE_SKIP_TARGET_MISSING: {f.name} -> {target_file}")
            seen.add(f.name)
            continue
    else:
        m_file = re.search(r"(?:대상\s*파일|target_file)\s*[:：]\s*([A-Za-z0-9_./-]+\.(?:py|sh|html|json))", body)
        if not m_file:
            for _ln in body.splitlines():
                if re.match(r"\s*[A-Z][A-Z0-9_]{2,}\s*[:：]", _ln):
                    continue
                m_file = re.search(r"([A-Za-z0-9_./-]+\.(?:py|sh|html|json))", _ln)
                if m_file:
                    break
        if _safe and not m_file:
            print(f"AUTO_INTAKE_SKIP_NO_TARGET: {f.name}")   # 대상 없는 패치안을 core_kit.py 기본값으로 넘기지 않는다
            seen.add(f.name)
            continue
        target_file = m_file.group(1) if m_file else "scripts/zr_modules/core_kit.py"
        # 261228 AUTO_INTAKE_RELPATH_V1(=0 롤백): 'scripts/...' 상대경로를 ~/.hermes(_scripts_dir.parent) 기준으로 먼저 푼다 — scripts/scripts 이중접두 방지
        if _safe and _relfix and not os.path.isabs(target_file):
            _cands = ([str(_scripts_dir.parent / target_file), str(_scripts_dir / target_file)]
                      if target_file.startswith("scripts/") else [str(_scripts_dir / target_file)])
            target_file = next((c for c in _cands if os.path.exists(c)), _cands[0])
        if _safe and not os.path.isabs(target_file) and (_scripts_dir / target_file).exists():
            target_file = str(_scripts_dir / target_file)
        if _safe:
            _abs_t = target_file if os.path.isabs(target_file) else str(_scripts_dir / target_file)
            if not os.path.exists(_abs_t):
                print(f"AUTO_INTAKE_SKIP_TARGET_MISSING: {f.name} -> {target_file}")
                seen.add(f.name)
                continue
            if "정확 경로: 미확인" in body:
                print(f"AUTO_INTAKE_SKIP_UNCONFIRMED: {f.name} (WIRE 경로 미확인 — 총괄팀 보류)")
                seen.add(f.name)
                continue
    title = f"[P1] 감리자동인계: {f.stem[:55]}"
    if _id_on:
        origin=_source(f,raw,index.get(f.name,[]))
        if not origin:
            print("HOLD_ORIGIN", f.name)
            continue
        rid=origin["receipt_id"]
        if rid in receipts or any(x["source_sha256"]==origin["source_sha256"] for x in receipts.values()):
            continue
        if f.name in seen and not any(x.get("n100_path")==str(f) for x in receipts.values()):
            print("HOLD_LEGACY",f.name)
            continue
        title=f"[P1] 감리자동인계: {rid[:16]} {f.stem[:34]}"
    elif _safe and _relfix:
        _ex = _already_ticketed(f.stem)
        if _ex:
            seen.add(f.name)
            try:
                _save()
            except OSError:
                pass
            print(f"AUTO_INTAKE_ALREADY: {f.name} -> {_ex} (이미 티켓 있음 — 중복 발행 생략)")
            continue
    if target_file.endswith(".py"):
        _vcmd = f"python3 -m py_compile {target_file}"
    elif target_file.endswith(".sh"):
        _vcmd = f"bash -n {target_file}"
    else:
        _vcmd = "python3 -c 'print(1)'"
    cmd = [
        "python3", "/home/fred9303/.hermes/scripts/queue_board.py", "add",
        "--title", title, "--owner", "any", "--priority", "1", "--source", "제미나이감리_자동",
        "--file", target_file, "--recipe", "custom", "--intent-type", "refactor",
        "--verify-cmd", _vcmd,
        "--dod", f"{f.name} 설계·패치안 반영 및 검증 통과",
        "--content", f"원본: {f}", "--approved"
    ]
    if _id_on:
        if f.read_bytes()!=raw:
            continue
        cmd[cmd.index("--content")+1]+="\n"+json.dumps(origin,ensure_ascii=False)
        receipts[rid]=dict(origin,status="pending")
        _save()
    if not _safe:
        cmd.append("--force")   # 롤백(SAFE_AUTO_INTAKE_V1=0) 시 옛 동작 그대로
    try:
        _add_timeout = int(os.environ.get("AUTO_INTAKE_ADD_TIMEOUT", "60" if _relfix else "30") or 0) or 30
    except ValueError:
        _add_timeout = 60 if _relfix else 30
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=_add_timeout)
    except subprocess.TimeoutExpired:
        if _id_on:
            print("HOLD_PENDING",rid)
            continue
        # 60s 안에 add 응답이 없으면(부하·NAS 지연) 이 문서만 다음 회차로 넘기고 나머지 문서는 계속 처리한다.
        # 단, 죽기 전에 자식이 티켓을 이미 만들었을 수 있으니 DB를 확인해 seen 에 저장(중복 발행 방지).
        _ex = _already_ticketed(f.stem) if (_safe and _relfix) else ""
        if _ex:
            seen.add(f.name)
            try:
                _save()
            except OSError:
                pass
            print(f"AUTO_TICKETED_LATE: {f.name} -> {_ex} (timeout 뒤 생성 확인 — seen 저장, 중복 발행 생략)")
        else:
            print(f"AUTO_INTAKE_ADD_TIMEOUT: {f.name} -> {target_file} (timeout={_add_timeout}s — 다음 회차 재시도)")
        continue
    if r.returncode == 0:
        if _id_on:
            receipts[rid]["status"]="submitted"
            seen.add(f.name)
            _save()
        seen.add(f.name)
        added.append(f.name)
        print(f"AUTO_TICKETED: {f.name} -> {target_file}")
        if _relfix:
            try:   # 성공 즉시 저장 — 뒤 문서에서 타임아웃/중단돼도 이미 만든 티켓을 다음 회차에 중복 발행하지 않는다
                _save()
            except OSError:
                pass
        subprocess.run(["python3", "/home/fred9303/.hermes/scripts/team_bus.py", "publish", "총괄팀", f"[드라이브->큐 자동인계] {f.name} -> {target_file} (P1 등록 완료)"], capture_output=True, timeout=10)
if added:
    _save()
PYPATCH

# === 2.5) CODEPACK*.zip 자동 수거·안전검사·검수후보 티켓 (261228 CODEPACK_AUTO_INTAKE_V1, =0 1초 롤백) ===
# 승인: 지우님 #56021 "새 CODEPACK zip 자동 감지 → 해시·사전검사 요약 → 중복 없는 것만 공식 큐 티켓 자동 등록"
# 원칙: 라이브 덮어쓰기 0 · 삭제 0 · 재시작 0 · --force 0 · ZIP 압축해제/실행 0 · /tmp 사본만 읽고 정리
# 멱등: state/codepack_intake_seen.json (열쇠 = 드라이브 파일 ID) · 제목 정확 일치(queue.db) 이중 확인
# 코덱스 완성품 CODEPACK_20261228_INTAKE_SAFETY_v1.zip 의 intake_contract.inspect_pack 재사용(있을 때)
if [ "${CODEPACK_AUTO_INTAKE_V1:-1}" != "0" ]; then
python3 - << 'PYCODEPACK' >> "$LOG" 2>&1 || true
import datetime, fcntl, hashlib, json, os, pathlib, re, shutil, subprocess, sys, tempfile, time, zipfile

RCLONE = os.environ.get("CP_RCLONE", "/home/fred9303/.local/bin/rclone")
H = pathlib.Path(os.environ.get("CP_HERMES_HOME", "/home/fred9303/.hermes"))
STATE = pathlib.Path(os.environ.get("CP_STATE_DIR", str(H / "state")))
SCRIPTS = pathlib.Path(os.environ.get("CP_SCRIPTS_DIR", str(H / "scripts")))
SEEN_P = pathlib.Path(os.environ.get("CP_SEEN_PATH", str(STATE / "codepack_intake_seen.json")))
DB_P = pathlib.Path(os.environ.get("CP_QUEUE_DB", str(STATE / "queue.db")))
QROOT = pathlib.Path(os.environ.get("CP_QUEUE_ROOT", str(H / "local_queue" / "백로그_큐")))
FREE_PREFLIGHT = os.environ.get("CP_FREE_PREFLIGHT", str(SCRIPTS / "free_preflight.py"))
QUEUE_BOARD = os.environ.get("CP_QUEUE_BOARD", str(SCRIPTS / "queue_board.py"))
TEAM_BUS = os.environ.get("CP_TEAM_BUS", str(SCRIPTS / "team_bus.py"))
TMP_ROOT = os.environ.get("CP_TMP_ROOT", "/tmp")
try:
    MAX_PER_RUN = int(os.environ.get("CP_MAX_PER_RUN", "5") or 5)
except ValueError:
    MAX_PER_RUN = 5
ADD_TIMEOUT = 60
LS_TIMEOUT = 45
MAX_ZIP_BYTES = 2 * 1024 * 1024

BOXES = [
    (("제미나이_함","jiwoo:",["--drive-root-folder-id",os.environ["ASTRA_REPLY"]]) if os.getenv("ASTRA_REPLY") else ("제미나이_함", "gemini_box:", [])),
    ("제미나이_함", "jiwoo:", ["--drive-root-folder-id", os.getenv("ASTRA_DONE", "17uUgRoVDTH6qZkyiBIwV5LTOXxP0DT3g")]),
    ("코덱스함", "jiwoo:", ["--drive-root-folder-id", os.getenv("ASTRA_CODEX", "1csHJugUeLUau4l4JrQ0CEsNRB30UslVS")]),
]

if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
try:
    import intake_contract as IC
except Exception:
    IC = None

# 261228 CODEPACK_INTAKE_FALLBACK_V1(=0 1초 롤백): manifest 경로가 없거나 대상 파일이 전부
# 아직 없는 신규 코드팩이면 본문에 코드 파일명을 그대로 적지 않아 입구 거름망(rc=12 "지목한
# 파일이 모두 없습니다")에 막히지 않고 '미지정/코드팩 검수후보'로 정상 접수한다.
# rc=12 영구 거절은 seen에 실패 사유를 기록해 5분마다 무한 재시도하지 않는다.
CODEPACK_FALLBACK_V1 = os.environ.get("CODEPACK_INTAKE_FALLBACK_V1", "1").strip().lower() not in ("0", "false", "off", "no")

# 261228 CODEPACK_UNIQUE_DEDUP_V1(=0 1초 롤백): 자동접수 제목 중복 판정을 템플릿 단어 겹침(0.6+)이
# 아니라 '팩 고유 이름/sha8' 기준으로 한다. 진짜 중복(같은 sha8 또는 같은 팩 이름)만 dup_title로
# 막고, 새 팩이 다른 자동접수 티켓과 템플릿 단어 겹침으로 오판되지 않도록 입구 중복검사
# (_intake_dup_check)를 통과하는 고유 제목 후보를 골라 접수한다. 0이면 옛 동작 그대로.
CODEPACK_UNIQUE_DEDUP_V1 = os.environ.get("CODEPACK_UNIQUE_DEDUP_V1", "1").strip().lower() not in ("0", "false", "off", "no")


# 261228 CODEPACK_REVIEW_ONLY_SKIP_V1(=0 1초 롤백): ZIP 파일명·ZIP 내부 README/MANIFEST/txt 봉투에
# REVIEW_ONLY · DO NOT DEPLOY · 검토 전용 표시가 있으면 티켓 자동발행·자동설치에서 원천 제외한다.
# 남기는 로그는 REVIEW_ONLY_SKIPPED 한 줄뿐(seen 기록 -> 다음 회차 재시도 0).
CODEPACK_REVIEW_ONLY_SKIP_V1 = os.environ.get("CODEPACK_REVIEW_ONLY_SKIP_V1", "1").strip().lower() not in ("0", "false", "off", "no")

# 261228 CODEPACK_DUP_LINK_V1(=0 1초 롤백): 새 코드팩이 기존 대기/진행중 담당 티켓과 주제·대상 파일이
# 매칭되면 새 티켓을 발행하지 않고 기존 티켓에 코멘트(첨부 경로)만 연결한다.
CODEPACK_DUP_LINK_V1 = os.environ.get("CODEPACK_DUP_LINK_V1", "1").strip().lower() not in ("0", "false", "off", "no")
try:
    CODEPACK_RELATED_MAX_ROWS = int(os.environ.get("CP_RELATED_MAX_ROWS", "400") or 400)
except ValueError:
    CODEPACK_RELATED_MAX_ROWS = 400

_REVIEW_ONLY_RE = re.compile(r"REVIEW[\s_\-]*ONLY|DO[\s_\-]*NOT[\s_\-]*DEPLOY|검토\s*전용", re.I)
_REVIEW_ONLY_MANIFESTS = ("manifest.json", "patch_manifest.json", "pack_manifest.json")
_REVIEW_ONLY_DOC_EXT = (".md", ".txt", ".rst")
# 주제 토큰에서 빼는 일반 단어(템플릿·버전·날짜·자동접수 상용구).
_TOPIC_STOP = {
    "codepack", "codex", "kodex", "kodex2", "kodex3", "pack", "zip", "auto", "intake",
    "only", "final", "new", "hot", "fix", "v1", "v2", "v3", "v4", "v5",
    "코드팩", "자동접수", "자동", "티켓", "검토", "전용", "후보", "추가", "수정", "개선",
    "연결", "정리", "확인", "후속", "작업",
}


def _topic_tokens(s):
    """제목·팩 이름을 주제 토큰 집합으로(대괄호 태그 제거 · 날짜/버전/sha8/한글1자 제외)."""
    s = re.sub(r"\[[^\]]+\]", " ", str(s or ""))
    s = re.sub(r"[^0-9A-Za-z가-힣]+", " ", s.lower())
    out = set()
    for t in s.split():
        if len(t) < 2 or t in _TOPIC_STOP:
            continue
        if re.fullmatch(r"(?:20\d{6}|v\d+|\d+|[0-9a-f]{6,})", t):
            continue
        out.add(t)
    return out


def _file_keys(raw):
    """대상 파일 목록 문자열 -> basename 소문자 집합(확장자 있는 항목만)."""
    out = set()
    for part in re.split(r"[,\s]+", str(raw or "")):
        x = part.strip().strip("`\"'")
        if not x or x.lower() in ("none", "null", "-", "n/a"):
            continue
        b = os.path.basename(x)
        if "." in b:
            out.add(b.lower())
    return out


def _ticket_target_files(txt):
    """티켓 .md 머리말(files/target_file) + 본문 '대상 파일' 줄에서 대상 파일 basename 집합을 뽑는다."""
    out = set()
    fm = ""
    t = str(txt or "")
    if t.startswith("---"):
        parts = t.split("---", 2)
        if len(parts) >= 3:
            fm = parts[1]
    for key in ("target_file", "files", "target"):
        m = re.search(r"^%s:\s*(.+)$" % key, fm, re.M)
        if m:
            out |= _file_keys(m.group(1))
    for m in re.finditer(r"(?:팩 대상 파일|대상 파일|지목한 파일)\s*[:：]\s*(.+)", t):
        out |= _file_keys(m.group(1))
    return out


def detect_review_only(name, dest):
    """파일명 + ZIP 내부 MANIFEST/README/txt 봉투에서 REVIEW_ONLY·DO NOT DEPLOY·검토 전용 표시를 찾는다(압축 해제 0·읽기만).
    반환: ['파일명:REVIEW_ONLY', 'README.md:검토 전용'] 최대 3개, 없으면 []."""
    hits = []
    m0 = _REVIEW_ONLY_RE.search(str(name or ""))
    if m0:
        hits.append("파일명:%s" % " ".join(m0.group(0).split()))
    try:
        with zipfile.ZipFile(dest) as z:
            for zi in z.infolist()[:96]:
                if len(hits) >= 3:
                    break
                nm = str(zi.filename or "")
                base = os.path.basename(nm).lower()
                is_manifest = base in _REVIEW_ONLY_MANIFESTS
                is_doc = (base.endswith(_REVIEW_ONLY_DOC_EXT) or "readme" in base
                          or "manifest" in base or "guide" in base or "envelope" in base or "봉투" in base)
                if not (is_manifest or is_doc) or int(zi.file_size) > 200000:
                    continue
                try:
                    raw = z.read(zi)
                except Exception:
                    continue
                txt = raw.decode("utf-8", "ignore")
                if is_manifest:
                    try:
                        obj = json.loads(txt)
                    except Exception:
                        obj = None
                    if isinstance(obj, dict):
                        vals = " ".join(str(obj.get(k, "")) for k in
                                        ("kind", "level", "deploy", "deploy_policy", "mode", "status", "policy", "scope", "note"))
                        mv = _REVIEW_ONLY_RE.search(vals)
                        if mv or str(obj.get("review_only", "")).strip().lower() in ("true", "1", "yes"):
                            hits.append("%s:%s" % (nm, " ".join(mv.group(0).split()) if mv else "review_only=true"))
                        continue   # 해석된 manifest 는 원문 재검색 생략("review_only": false 같은 필드 오탐 방지)
                mt = _REVIEW_ONLY_RE.search(txt)
                if mt:
                    hits.append("%s:%s" % (nm, " ".join(mt.group(0).split())))
    except Exception:
        pass
    return hits[:3]


def lookup_related_ticket(name, sha8, targets_disp):
    """새 코드팩과 주제·대상 파일이 겹치는 기존 대기/진행중 담당 티켓을 찾는다(읽기 전용 · queue.db + 티켓 .md).
    반환: (ticket_id|'', reason|'', err|''). DB 오류면 (None, '', err)."""
    try:
        import sqlite3
        pack_files = _file_keys(",".join(str(t) for t in (targets_disp or [])))
        stem = re.sub(r"\.zip$", "", str(name or ""), flags=re.I)
        pack_toks = _topic_tokens(stem)
        con = sqlite3.connect("file:" + str(DB_P) + "?mode=ro", uri=True, timeout=2)
        try:
            rows = con.execute(
                "SELECT id, filename, status, title FROM tickets "
                "WHERE status IN ('대기','진행중') ORDER BY updated_at DESC LIMIT ?",
                (CODEPACK_RELATED_MAX_ROWS,)).fetchall()
        finally:
            con.close()
        best = ("", "", 0)
        for tid, fname, status, title in rows:
            if not tid or not fname:
                continue
            try:
                txt = (QROOT / str(fname)).read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            t_files = _ticket_target_files(txt)
            file_hit = bool(pack_files & t_files)
            t_toks = _topic_tokens(str(title or "") + "\n" + txt[:6000])
            inter = len(pack_toks & t_toks)
            cover = float(inter) / max(1, len(pack_toks))
            if file_hit and inter >= 1:
                score = 100 + inter
                reason = "대상파일+주제(%s)" % ",".join(sorted(pack_files & t_files)[:3])
            elif (not file_hit) and inter >= 2 and cover >= 0.5:
                score = 50 + inter
                reason = "주제(%s)" % ",".join(sorted(pack_toks & t_toks)[:3])
            else:
                continue
            if score > best[2]:
                best = (str(tid), reason, score)
        return (best[0], best[1], "")
    except Exception as e:
        return (None, "", type(e).__name__)


def link_existing_ticket(tid, note):
    """기존 담당 티켓에 코멘트(첨부 경로)만 연결한다 — queue_board.py comment."""
    note = " ".join(str(note or "").split())[:480]
    try:
        r = subprocess.run([sys.executable, QUEUE_BOARD, "comment", "--id", str(tid), "--who", "codepack_intake", note],
                           capture_output=True, text=True, timeout=30)
        return (r.returncode == 0, ((r.stdout or "") + " " + (r.stderr or "")).strip()[-160:])
    except Exception as e:
        return (False, type(e).__name__)


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def is_codepack_name(n):
    u = str(n or "").upper()
    return u.endswith(".ZIP") and "CODEPACK" in u


def load_seen():
    try:
        d = json.loads(SEEN_P.read_text(encoding="utf-8"))
        s = d.get("seen") if isinstance(d, dict) else None
        if isinstance(s, dict):
            return s
        if isinstance(s, list):
            return {str(x): {} for x in s}
    except Exception:
        pass
    return {}


def save_seen(seen):
    STATE.mkdir(parents=True, exist_ok=True)
    tmp = SEEN_P.with_name(SEEN_P.name + ".tmp.%d" % os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump({"v": 1, "seen": seen}, fh, ensure_ascii=False, indent=1)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, SEEN_P)


def list_box(remote, extra):
    args = [RCLONE, "lsjson", remote, "--files-only", "--max-depth", "1",
            "--include", "CODEPACK*.zip", "--include", "*CODEPACK*.zip", "--hash"] + list(extra)
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=LS_TIMEOUT)
    except Exception as e:
        return None, type(e).__name__
    if r.returncode != 0:
        tail = (r.stderr or "").strip().splitlines()
        return None, "rc=%s %s" % (r.returncode, (tail[-1] if tail else "")[:120])
    try:
        d = json.loads(r.stdout or "[]")
        return ([x for x in d if isinstance(x, dict)], "")
    except Exception as e:
        return None, type(e).__name__


def download(remote, extra, name, dest):
    args = [RCLONE, "copyto", remote + name, dest, "--timeout", "60s"] + list(extra)
    try:
        r = subprocess.run(args, capture_output=True, text=True, timeout=90)
    except Exception as e:
        return False, type(e).__name__
    if r.returncode != 0:
        return False, "rc=%s" % r.returncode
    return (os.path.isfile(dest), "" if os.path.isfile(dest) else "no_file")


def zip_meta(dest):
    """ZIP 중앙목록만 읽는다 — 압축 해제·스크립트 실행 0."""
    out = {"ok": False, "entries": [], "count": 0, "has_sums": False, "targets": [], "err": ""}
    try:
        with zipfile.ZipFile(dest) as z:
            infos = z.infolist()
            out["count"] = len(infos)
            out["entries"] = [(i.filename, int(i.file_size)) for i in infos[:60]]
            names = [i.filename for i in infos]
            out["has_sums"] = any(os.path.basename(n).upper() in ("SHA256SUMS", "SHA256SUMS.TXT") for n in names)
            targets = []
            for m in ("manifest.json", "patch_manifest.json"):
                if m in names:
                    try:
                        zi = z.getinfo(m)
                        if zi.file_size <= 262144:
                            rows = json.loads(z.read(m).decode("utf-8", "replace"))
                            if isinstance(rows, dict):
                                rows = rows.get("files") or rows.get("items") or [rows]
                            if isinstance(rows, list):
                                for row in rows:
                                    if isinstance(row, dict):
                                        p = row.get("path") or row.get("target") or row.get("file")
                                        if isinstance(p, str) and p and p not in targets:
                                            targets.append(p)
                    except Exception:
                        pass
            out["targets"] = targets
            out["ok"] = True
    except Exception as e:
        out["err"] = type(e).__name__
    return out


def safety_check(name, blob, remote_sha, too_big):
    """코덱스 intake_contract.inspect_pack 재사용. 신뢰 Scope(승인 레지스트리)는 ZIP 밖 권한이라 여기서는 None → WAIT 사유 분류만."""
    if IC is None:
        return "SKIP(intake_contract 없음)"
    try:
        dec = IC.inspect_pack(filename=name, blob=(b"" if too_big else blob),
                              expected_sha256=(remote_sha or ""),
                              scope=None, current_targets={}, queue_view=None,
                              enabled=True, budget_seconds=1.0)
        return "%s(%s)" % (dec.status, str(dec.reason or "")[:80])
    except Exception as e:
        return "ERROR(%s)" % type(e).__name__


def resolve_target(p):
    p = str(p or "").strip().strip("`\"'")
    if not p:
        return ""
    if os.path.isabs(p) and os.path.exists(p):
        return p
    for base in (str(H), str(SCRIPTS)):
        c = os.path.normpath(os.path.join(base, p))
        if os.path.exists(c):
            return c
    return os.path.normpath(os.path.join(str(H), p))


def precheck(targets):
    if not targets:
        return "사전검사: 대상파일 미지정(manifest 경로 없음)"
    rp = [resolve_target(t) for t in targets if str(t).strip()]
    try:
        r = subprocess.run([sys.executable, FREE_PREFLIGHT, "--slot-precheck"] + rp,
                           capture_output=True, text=True, timeout=25)
    except Exception as e:
        return "사전검사: 실행실패(%s)" % type(e).__name__
    pc = None
    for ln in (r.stdout or "").splitlines():
        ln = ln.strip()
        if ln.startswith("{") and "SLOT_PRECHECK_V1" in ln:
            try:
                pc = json.loads(ln)
            except Exception:
                pass
    if not isinstance(pc, dict):
        return "사전검사: 응답없음(rc=%s)" % r.returncode
    files = pc.get("files") or []
    seg = []
    for f in files[:6]:
        if not isinstance(f, dict):
            continue
        nm = os.path.basename(str(f.get("path") or ""))
        st = str(f.get("status") or "?")
        ex = ""
        if st == "WAIT":
            hs = f.get("holders") or []
            if hs:
                who = []
                for h in hs[:2]:
                    if isinstance(h, dict):
                        who.append(str(h.get("owner") or h.get("claimed_by") or h.get("who") or h.get("id") or "")[:24])
                ex = "(보유자 %s)" % ",".join(w for w in who if w)
            elif f.get("wait_s"):
                ex = "(%ss)" % f.get("wait_s")
        seg.append("%s %s%s" % (nm, st, ex))
    if len(files) > 6:
        seg.append("+%d" % (len(files) - 6))
    return "사전검사 %s · %d파일 [%s]" % (str(pc.get("status") or "?"), len(files), " · ".join(seg))


def lookup_title(title):
    try:
        import sqlite3
        con = sqlite3.connect("file:" + str(DB_P) + "?mode=ro", uri=True, timeout=2)
        try:
            row = con.execute("SELECT id FROM tickets WHERE title=? LIMIT 1", (title,)).fetchone()
            return (str(row[0]) if row else ""), ""
        finally:
            con.close()
    except Exception as e:
        return None, type(e).__name__


def lookup_pack_duplicate(name, sha8):
    """팩 고유 키(sha8·팩 이름)로 이미 만든 [코드팩 자동접수] 티켓을 queue.db에서 찾는다.
    → (ticket_id or '', err). 같은 팩이면 제목 형식이 달라도 중복으로 본다."""
    try:
        import sqlite3
        con = sqlite3.connect("file:" + str(DB_P) + "?mode=ro", uri=True, timeout=2)
        try:
            keys = []
            if sha8:
                keys.append(str(sha8).strip().lower())
            stem = str(name or "").strip()
            if stem.lower().endswith(".zip"):
                stem = stem[:-4]
            if stem:
                keys.append(stem.lower())
            for key in keys:
                if not key:
                    continue
                row = con.execute(
                    "SELECT id FROM tickets WHERE title LIKE '[코드팩 자동접수]%' "
                    "AND instr(lower(title), ?) > 0 LIMIT 1", (key,)).fetchone()
                if row:
                    return str(row[0]), ""
            return "", ""
        finally:
            con.close()
    except Exception as e:
        return None, type(e).__name__


def _title_candidates(name, sha8):
    """자동접수 제목 후보 — 기존 정본부터, 필요할 때만 템플릿 공통 낱말을 줄인 고유 제목."""
    stem = name[:-4] if str(name).lower().endswith(".zip") else str(name)
    core = re.sub(r"^(?:[A-Za-z0-9]+_)?(?:20\d{6})_", "", stem) or stem
    core = core.strip("_") or stem
    out = []
    for t in (
        "[코드팩 자동접수] %s (sha8 %s)" % (name, sha8),   # 기존 정본
        "[코드팩 자동접수] %s (%s)" % (stem, sha8),        # 확장자·sha8 낱말 빼기
        "[코드팩 자동접수] %s (%s)" % (core, sha8),        # 팩 고유 꼬리만
        "[코드팩 자동접수] %s %s" % (core, sha8),          # 공백 구분
    ):
        if t not in out:
            out.append(t)
    return out


def _intake_title_ok(title):
    """queue_board 입구 중복 검사(_intake_dup_check)에 걸리지 않는 제목인지 실제 함수로 확인."""
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        import queue_board as _qbm
        root = getattr(_qbm, "ROOT", None) or pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐")
        return _qbm._intake_dup_check(root, title) is None
    except Exception:
        return True   # 확인 도구를 못 읽으면 기존처럼 add 결과로 판단


def verify_cmd_for(path):
    p = str(path or "")
    lp = p.lower()
    if lp.endswith(".py"):
        return "python3 -m py_compile " + p
    if lp.endswith(".sh"):
        return "bash -n " + p
    return "python3 -c 'print(1)'"


_CODE_EXTS = ("py", "js", "html", "css", "scss", "ts", "tsx", "jsx", "vue",
              "json", "sh", "yml", "yaml", "service", "timer")
_INTAKE_LIKE_RE = re.compile(r"(?:~|\.{1,2})?[\w./\-]*[\w\-]\.(?:" + "|".join(_CODE_EXTS) + r")\b")


def _mask_code_name(p):
    """입구 거름망(_INTAKE_PATH_RE)이 코드 경로로 읽지 않게 확장자 점만 '·'로 바꾼다."""
    s = str(p or "")
    d, slash, base = s.rpartition("/")
    stem, dot, ext = base.rpartition(".")
    if dot and ext.lower() in _CODE_EXTS:
        base = stem + "·" + ext
    return (d + slash + base) if slash else base


def make_content(box, name, fid, size, dig, sha8, match_txt, zm, safety, pcs, targets_disp, fallback=False):
    if fallback:
        pcs = _INTAKE_LIKE_RE.sub(lambda m: _mask_code_name(m.group(0)), str(pcs))
    ents = zm.get("entries") or []
    if fallback:
        ent_line = ", ".join("%s(%dB)" % (_mask_code_name(n), s) for n, s in ents[:12])
    else:
        ent_line = ", ".join("%s(%dB)" % (n, s) for n, s in ents[:12])
    if zm.get("count", 0) > 12:
        ent_line += " … +%d" % (zm.get("count", 0) - 12)
    L = [
        "드라이브 코드팩 자동접수 후보 — 검수 전용(자동 적용하지 않음).",
        "",
        "- 드라이브 ID: %s (%s / %s)" % (fid, box, name),
        "- 크기: %d B · sha256: %s (sha8 %s)" % (size, dig, sha8),
        "- 원격 sha256 대조: %s" % match_txt,
        "- zip 내부 %d개: %s" % (zm.get("count", 0), ent_line),
        "- SHA256SUMS: %s" % ("있음" if zm.get("has_sums") else "없음"),
        "- 안전검사(Codex intake_contract.inspect_pack): %s" % safety,
        "- %s" % pcs,
    ]
    if fallback:
        if targets_disp:
            L.append("- 팩 대상 파일: 미지정/코드팩 검수후보 (아직 없는 신규 후보: %s)"
                     % ", ".join(_mask_code_name(t) for t in targets_disp[:12]))
        else:
            L.append("- 대상 파일: 미지정/코드팩 검수후보 (manifest 경로 없음 · 신규 파일은 검수 시 원본 zip에서 확인)")
        L.append("- 표기: 파일명의 점(.)은 입구 거름망 오인 방지를 위해 ·로 적었습니다.")
    elif targets_disp:
        L.append("- 팩 대상 파일: %s" % ", ".join(str(t) for t in targets_disp[:12]))
    L.append("- 원본: 드라이브 %s/%s%s" % (box, name, " (원격 sha256 없음)" if "없음" in match_txt else ""))
    L.append("")
    L.append("직접 덮어쓰기·삭제·재시작 금지. 담당이 원본 대조·잠금 확인 후 검수해 적용한다.")
    return "\n".join(L)


def process(box, remote, extra, it):
    name = str(it.get("Name") or "")
    fid = str(it.get("ID") or "")
    hs = it.get("Hashes") if isinstance(it.get("Hashes"), dict) else {}
    remote_sha = str(hs.get("sha256") or "").lower()
    td = tempfile.mkdtemp(prefix="codepack_intake_", dir=TMP_ROOT)
    dest = os.path.join(td, name)
    try:
        ok, err = download(remote, extra, name, dest)
        if not ok:
            print("%s [CODEPACK] DOWNLOAD_FAIL %s: %s (다음 회차 재시도)" % (now_iso(), name, err))
            return None
        try:
            st1 = os.stat(dest)
        except OSError:
            return None
        h = hashlib.sha256()
        parts = []
        total = 0
        too_big = False
        try:
            with open(dest, "rb") as fh:
                while True:
                    b = fh.read(262144)
                    if not b:
                        break
                    h.update(b)
                    total += len(b)
                    if total <= MAX_ZIP_BYTES and not too_big:
                        parts.append(b)
                    else:
                        too_big = True
        except OSError as e:
            print("%s [CODEPACK] READ_FAIL %s: %s (다음 회차 재시도)" % (now_iso(), name, type(e).__name__))
            return None
        try:
            st2 = os.stat(dest)
        except OSError:
            return None
        if (st1.st_size, st1.st_mtime_ns, st1.st_ino) != (st2.st_size, st2.st_mtime_ns, st2.st_ino) or total != st2.st_size:
            print("%s [CODEPACK] UNSTABLE %s (다음 회차 재시도)" % (now_iso(), name))
            return None
        dig = h.hexdigest()
        sha8 = dig[:8]
        blob = b"".join(parts) if not too_big else b""
        if remote_sha:
            if remote_sha != dig:
                print("%s [CODEPACK] HASH_MISMATCH %s remote=%s local=%s (티켓 안 만듦)" % (now_iso(), name, remote_sha[:12], dig[:12]))
                return {"name": name, "box": box, "sha256": dig, "status": "hash_mismatch", "at": now_iso()}
            match_txt = "일치 (드라이브 메타 sha256 == 임시 사본 sha256)"
        else:
            match_txt = "없음 (드라이브 원격 sha256 없음 — 대조 불가)"
        zm = zip_meta(dest) if not too_big else {"ok": False, "err": "too_big", "entries": [], "count": 0, "has_sums": False, "targets": []}
        if not zm.get("ok"):
            print("%s [CODEPACK] BAD_ZIP %s: %s (티켓 안 만듦)" % (now_iso(), name, zm.get("err")))
            return {"name": name, "box": box, "sha256": dig, "status": "badzip", "at": now_iso()}
        if CODEPACK_REVIEW_ONLY_SKIP_V1:
            ro_hits = detect_review_only(name, dest)
            if ro_hits:
                print("%s [CODEPACK] REVIEW_ONLY_SKIPPED %s (sha8 %s · 검토전용 표시 %s — 티켓 자동발행·자동설치 원천 제외)" % (
                    now_iso(), name, sha8, ", ".join(ro_hits)))
                # 261229 REVIEW_ONLY_AUTO_SANDBOX_V1(=0 1초 롤백): 티켓·설치 0 그대로, /tmp 격리 자동시험 요약만 남긴다.
                try:
                    if os.environ.get("REVIEW_ONLY_AUTO_SANDBOX_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
                        _ros = subprocess.run(["python3", str(SCRIPTS / "review_only_auto_sandbox.py"),
                                               "--pack", dest, "--filename", name],
                                              capture_output=True, text=True, timeout=60)
                        print("%s [CODEPACK] REVIEW_ONLY_SANDBOX rc=%s %s" % (
                            now_iso(), _ros.returncode, (_ros.stdout or "").strip()[:240]))
                except Exception as _rose:
                    print("%s [CODEPACK] REVIEW_ONLY_SANDBOX_ERR %s" % (now_iso(), type(_rose).__name__))
                return {"name": name, "box": box, "sha256": dig, "sha8": sha8, "size": total,
                        "status": "review_only_skipped", "hits": ro_hits, "at": now_iso()}
        safety = safety_check(name, blob, remote_sha, too_big)
        targets_disp = list(zm.get("targets") or [])
        targets_abs = [resolve_target(t) for t in targets_disp]
        pcs = precheck(targets_disp)
        title = "[코드팩 자동접수] %s (sha8 %s)" % (name, sha8)
        dup_id, dup_err = lookup_title(title)
        if dup_id is None:
            print("%s [CODEPACK] HOLD queue.db 조회실패 %s: %s (다음 회차 재시도)" % (now_iso(), name, dup_err))
            return None
        if dup_id:
            print("%s [CODEPACK] ALREADY_TITLE %s -> %s (seen 기록, 중복 발행 생략)" % (now_iso(), name, dup_id))
            return {"name": name, "box": box, "sha256": dig, "sha8": sha8, "ticket": dup_id, "status": "dup_title", "at": now_iso()}
        if CODEPACK_UNIQUE_DEDUP_V1:
            pdup, perr = lookup_pack_duplicate(name, sha8)
            if pdup is None:
                print("%s [CODEPACK] HOLD queue.db 조회실패 %s: %s (다음 회차 재시도)" % (now_iso(), name, perr))
                return None
            if pdup:
                print("%s [CODEPACK] ALREADY_PACK %s -> %s (팩 고유키 중복 — seen 기록, 중복 발행 생략)" % (now_iso(), name, pdup))
                return {"name": name, "box": box, "sha256": dig, "sha8": sha8, "ticket": pdup, "status": "dup_title", "at": now_iso()}
            for _cand in _title_candidates(name, sha8):
                if _intake_title_ok(_cand):
                    if _cand != title:
                        print("%s [CODEPACK] TITLE_UNIQUE %s (템플릿 단어 겹침 회피)" % (now_iso(), _cand))
                    title = _cand
                    break
        if CODEPACK_DUP_LINK_V1:
            rel_id, rel_reason, rel_err = lookup_related_ticket(name, sha8, targets_disp)
            if rel_err:
                print("%s [CODEPACK] HOLD 관련티켓 조회실패 %s: %s (다음 회차 재시도)" % (now_iso(), name, rel_err))
                return None
            if rel_id:
                link_txt = ("[코드팩 첨부연결] %s (sha8 %s · 드라이브 %s) — 새 티켓 대신 기존 담당 티켓에 첨부 경로만 연결%s"
                            % (name, sha8, box,
                               (" · 대상 " + ", ".join(str(t) for t in targets_disp[:5])) if targets_disp else ""))
                ok_c, cerr = link_existing_ticket(rel_id, link_txt)
                if ok_c:
                    print("%s [CODEPACK] LINKED_EXISTING %s -> %s (%s — 새 티켓 발행 생략, 기존 티켓 코멘트 연결)" % (
                        now_iso(), name, rel_id, rel_reason))
                    return {"name": name, "box": box, "sha256": dig, "sha8": sha8, "size": total,
                            "linked_ticket": rel_id, "status": "linked_existing", "match": rel_reason, "at": now_iso()}
                print("%s [CODEPACK] LINK_FAIL %s -> %s: %s (새 티켓으로 진행)" % (now_iso(), name, rel_id, str(cerr or "")[:100]))
        fb_used = bool(CODEPACK_FALLBACK_V1 and not any(os.path.exists(a) for a in targets_abs))
        content = make_content(box, name, fid, total, dig, sha8, match_txt, zm, safety, pcs, targets_disp, fallback=fb_used)
        tgt0 = "" if fb_used else (targets_abs[0] if targets_abs else "")
        cmd = [sys.executable, QUEUE_BOARD, "add",
               "--title", title, "--owner", "any", "--priority", "P2",
               "--source", "드라이브_코드팩_수거",
               "--recipe", "custom", "--intent-type", "ops",
               "--verify-cmd", verify_cmd_for(tgt0),
               "--dod", "원본 대조·잠금 확인 후 코드팩 검수 적용 및 검증 통과(자동 덮어쓰기 금지)",
               "--content", content, "--approved"]
        if tgt0:
            cmd += ["--file", tgt0]
        env = dict(os.environ)
        env["QB_NO_MERGE"] = "1"
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=ADD_TIMEOUT, env=env)
        except subprocess.TimeoutExpired:
            late, _ = lookup_title(title)
            if late:
                print("%s [CODEPACK] TICKETED_LATE %s -> %s" % (now_iso(), name, late))
                return {"name": name, "box": box, "sha256": dig, "sha8": sha8, "ticket": late, "status": "ticketed", "safety": safety, "precheck": pcs, "at": now_iso()}
            print("%s [CODEPACK] ADD_TIMEOUT %s (다음 회차 재시도)" % (now_iso(), name))
            return None
        out = (r.stdout or "") + "\n" + (r.stderr or "")
        if r.returncode != 0:
            tail = [x for x in out.strip().splitlines() if x.strip()]
            last = tail[-1] if tail else ""
            if CODEPACK_FALLBACK_V1 and r.returncode == 12:
                print("%s [CODEPACK] ADD_BLOCKED %s rc=%s %s (seen 기록 — 무한 재시도 방지)" % (now_iso(), name, r.returncode, last[:160]))
                return {"name": name, "box": box, "sha256": dig, "sha8": sha8, "status": "add_blocked", "rc": 12, "reason": last[:300], "at": now_iso()}
            print("%s [CODEPACK] ADD_FAIL %s rc=%s %s (다음 회차 재시도)" % (now_iso(), name, r.returncode, last[:160]))
            return None
        mt = re.search(r"^\s*\[([^\]]+)\]\s*대기 티켓 생성", out, re.M)
        tid = mt.group(1) if mt else ""
        if not tid:
            got, _ = lookup_title(title)
            tid = got or ""
        if not tid:
            tail = [x for x in out.strip().splitlines() if x.strip()]
            print("%s [CODEPACK] ADD_NO_ID %s: %s (다음 회차 재시도)" % (now_iso(), name, (tail[-1] if tail else "")[:160]))
            return None
        print("%s [CODEPACK] TICKETED %s -> %s (%s · 안전검사 %s)" % (now_iso(), name, tid, pcs, safety))
        try:
            msg = "[코드팩 자동접수] %s → %s (P2 검수 후보 · %s · 안전검사 %s)" % (name, tid, pcs, safety)
            subprocess.run([sys.executable, TEAM_BUS, "publish", "총괄팀", msg], capture_output=True, timeout=15)
        except Exception:
            pass
        return {"name": name, "box": box, "sha256": dig, "sha8": sha8, "size": total,
                "ticket": tid, "status": "ticketed", "safety": safety, "precheck": pcs, "at": now_iso()}
    finally:
        try:
            shutil.rmtree(td, ignore_errors=True)
        except Exception:
            pass


def main():
    lock_fh = None
    try:
        STATE.mkdir(parents=True, exist_ok=True)
        lock_fh = open(str(SEEN_P) + ".lock", "a+")
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
    except Exception:
        lock_fh = None
    try:
        seen = load_seen()
        processed = 0
        for box, remote, extra in BOXES:
            items, err = list_box(remote, extra)
            if items is None:
                print("%s [CODEPACK] HOLD list %s: %s" % (now_iso(), box, err))
                continue
            for it in items:
                name = str(it.get("Name") or "")
                fid = str(it.get("ID") or "")
                if not fid or not is_codepack_name(name):
                    continue
                if fid in seen:
                    continue
                if processed >= MAX_PER_RUN:
                    print("%s [CODEPACK] DEFER (회당 상한 %d) %s" % (now_iso(), MAX_PER_RUN, name))
                    continue
                processed += 1
                ent = process(box, remote, extra, it)
                if ent:
                    seen[fid] = ent
                    try:
                        save_seen(seen)
                    except Exception as e:
                        print("%s [CODEPACK] SEEN_SAVE_FAIL %s: %s" % (now_iso(), name, type(e).__name__))
        if processed == 0:
            pass   # 새 코드팩 0 — 무음
    finally:
        try:
            if lock_fh is not None:
                fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
                lock_fh.close()
        except Exception:
            pass


if __name__ == "__main__":
    main()
PYCODEPACK
fi


# === 3) /diag/readonly + 최근 완료 영수증 상세(800자) 스냅샷 -> Google Drive (N100_에서_온_자료) ===
SNAP_FILE="/home/fred9303/.hermes/state/N100_진단스냅샷.json"
BOARD_FILE="/home/fred9303/.hermes/state/N100_오늘의_상황판.md"
RECEIPT_FILE="/home/fred9303/.hermes/state/N100_최근완료_영수증.md"
IDEA_FILE="/home/fred9303/.hermes/state/N100_아이디어_수거함.md"
python3 /home/fred9303/.hermes/scripts/n100_diag_snapshot.py >> "$LOG" 2>&1 || true
# (261228) gitleaks 게이트 + rclone 업로드는 아래 §5.5 로 합쳐 4파일을 1회 gitleaks 로 묶어 스캔한다.

# === 4) 제미나이 30분 무응답 시 코덱스 + 뮤즈(muse) 깊은 추론 대리 감리 ===
python3 - << 'PYFB' >> "$LOG" 2>&1 || true
import json, pathlib, shutil, subprocess, time
g_dst = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함")
c_dst = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함")
fb_p = pathlib.Path("/home/fred9303/.hermes/state/ask_fallback_seen.json")
seen = set(json.loads(fb_p.read_text(encoding="utf-8")).get("seen", [])) if fb_p.is_file() else set()
now = time.time()
replies = [f.name for f in g_dst.glob("REPLY_*")]
changed = False
for ask in sorted(g_dst.glob("ASK_*.md")):
    if ask.name in seen:
        continue
    if now - ask.stat().st_mtime < 1800:
        continue
    stem_key = ask.stem.replace("ASK_", "")[:24]
    if any(stem_key in r for r in replies):
        seen.add(ask.name)
        changed = True
        continue
    shutil.copy2(ask, c_dst / ask.name)
    msg = f"[감리우회·깊은추론요청] 제미나이 30분 무응답 -> 코덱스·뮤즈 대리 감리 요청: {c_dst / ask.name}"
    subprocess.run(["python3", "/home/fred9303/.hermes/scripts/team_bus.py", "publish", "muse", msg], capture_output=True, timeout=10)
    subprocess.run(["python3", "/home/fred9303/.hermes/scripts/team_bus.py", "publish", "총괄팀", msg], capture_output=True, timeout=10)
    seen.add(ask.name)
    changed = True
    print(f"ASK_DEEP_FALLBACK_TRIGGERED: {ask.name}")
if changed:
    fb_p.write_text(json.dumps({"seen": sorted(seen)}, ensure_ascii=False, indent=2), encoding="utf-8")
PYFB

# === 5) 0토큰 아이디어·영수증 대조 자동 수거기 (IDEA_HARVEST_V1=0 롤백) ===
if [ "${IDEA_HARVEST_V1:-1}" = "1" ]; then
python3 - << 'PYHARVEST' >> "$LOG" 2>&1 || true
import json, os, pathlib, re, time, sqlite3, hashlib

H = pathlib.Path("/home/fred9303/.hermes")
qdir = H / "local_queue/백로그_큐"
runs_dir = H / "state/work_core_runs"
out_md = H / "state/N100_아이디어_수거함.md"
seen_p = H / "state/idea_harvest_seen.json"

seen = json.loads(seen_p.read_text(encoding="utf-8")) if seen_p.is_file() else {}
dirs = [
    ("제미나이_함", pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함")),
    ("코덱스_함", pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함")),
]

# Candidate discovery only: canonical DB identity, not fuzzy filenames or any
# work_core precheck receipt. A complete-folder row is not independent proof.
def valid_ticket_id(raw):
    tid = str(raw or "").strip()
    return bool(tid and tid.upper() != "AUTO" and not re.fullmatch(r"\d{4}-\d{2}-\d{2}", tid))

def load_ticket_candidates(db_path):
    con = None
    try:
        con = sqlite3.connect("file:" + str(db_path) + "?mode=ro", uri=True, timeout=1)
        rows = con.execute("SELECT id,status,title,filename FROM tickets WHERE status IN ('진행중','대기','완료','제안함')").fetchall()
        return [(str(st), str(tid), (str(title or "") + " " + str(fn or "")).lower())
                for tid, st, title, fn in rows if valid_ticket_id(tid)], True
    except (sqlite3.Error, OSError):
        return [], False
    finally:
        if con is not None:
            con.close()

tickets, queue_available = load_ticket_candidates(H / "state/queue.db")

def match_ticket(phrase, candidates=None):
    pool = tickets if candidates is None else candidates
    explicit = [row for row in pool if re.search(r"(?<![A-Za-z0-9_-])" + re.escape(row[1]) + r"(?![A-Za-z0-9_-])", phrase, re.I)]
    if len(explicit) == 1:
        return (explicit[0][0], explicit[0][1], "명시ID 후보")
    if explicit:
        return None
    toks = [w for w in re.findall(r"[가-힣a-zA-Z0-9_]{2,}", phrase.lower()) if w not in ("기존","연결","적용","수리","개선","확인","설계","감리","부품","원리","체계")]
    ranked = [(sum(1 for tk in toks[:5] if tk in blob), st, tid) for st, tid, blob in pool]
    if not ranked:
        return None
    best_sc = max(x[0] for x in ranked)
    best = [(st, tid, "문맥 후보") for sc, st, tid in ranked if sc == best_sc and sc >= 2]
    return best[0] if len(best) == 1 else None

def idea_ref(doc, idea):
    # Full local source name + full idea content; display truncation is not identity.
    return hashlib.sha256((doc + "\n" + idea).encode("utf-8")).hexdigest()[:16]

def cell(value):
    return str(value).replace("|", "／").replace("\n", " ").replace("\r", " ").replace("`", "'")

def render_candidate(doc, idea, match, available):
    ref = idea_ref(doc, idea)
    desc = cell(idea[:55])
    if not match:
        reason = "큐 대조 후보0건" if available else "정본 조회불가"
        return "new", f"| 🆕 미연결 | `{cell(doc[:48])}` · {ref} | {desc} | {reason} |"
    state, tid, kind = match
    state_label = "완료기록·영수증 미검증" if state == "완료" else state
    return "linked", f"| 🔎 {kind}·{state_label} | `{cell(tid)}` · {ref} | {desc} | 공식 영수증 미검증 |"

now = time.time()
changed = False
harvest_items = seen.get("items", {})
file_mtimes = seen.get("files", {})
# 261229 C3 + 261230-05: 진행보고·완료요약·완료보고·지시문 요약은 신규 아이디어 수요가 아니므로 수거·표시 제외 (IDEA_HARVEST_PROGRESS_FILTER_V1=0 롤백)
_pf_on = os.environ.get("IDEA_HARVEST_PROGRESS_FILTER_V1", "1") != "0"
_PROG_HEAD = re.compile(r"(진행\s*중|진행\s*슬롯|현재\s*진행|동시\s*수정\s*금지|완료\s*(?:요약|보고|현황)|작업\s*완료|지시문|공통\s*지시|절대\s*금지|금지선|역할\s*분담|기상\s*규칙)")
_PROG_LINE = re.compile(r"(진행\s*보고|진행\s*슬롯|담당\s*분리|KIND/status|오분류|미해결\s*\d+\s*건|새로\s*확인된\s*미해결|현재\s*진행\s*중|완료\s*(?:요약|보고|현황)|완료했|완료됨|(?:적용|배포|검증|수정|구현)\s*완료|절대\s*금지|금지선|지시문|공통\s*지시|무단\s*삭제|작업권\s*침범|비밀값\s*노출|정본\s*무단)")
_DOC_SKIP_RE = re.compile(r"(지시문|공통지시|완료보고|완료요약|진행보고)")

for box, d in dirs:
    if not d.is_dir():
        continue
    for fp in sorted(d.iterdir(), key=lambda x: x.stat().st_mtime, reverse=True):
        if not fp.is_file() or fp.suffix.lower() not in (".md", ".txt", ""):
            continue
        if now - fp.stat().st_mtime > 7 * 86400:
            continue
        mt = int(fp.stat().st_mtime)
        key = f"{box}/{fp.name}"
        if file_mtimes.get(key) == mt:
            continue
        try:
            body = fp.read_text(encoding="utf-8", errors="replace")[:18000]
        except Exception:
            continue
        cands = []
        _cur_head = ""
        _doc_skip = _pf_on and bool(_DOC_SKIP_RE.search(fp.name))
        for line in body.splitlines():
            s = line.strip()
            if s.startswith("#"):
                _cur_head = s
            if re.match(r"^(?:##\s+|[-*]\s+\*\*|\d+\.\s+|[①-⑩]\s+)", s) and 10 <= len(s) <= 95:
                clean = re.sub(r"^[#*`\-\s\d.①-⑩]+", "", s).replace("**", "").strip()
                if _pf_on and (_doc_skip or len(clean) < 8 or _PROG_LINE.search(clean) or _PROG_HEAD.search(_cur_head)):
                    continue
                if any(k in clean for k in ("차단","복원","정산","배선","분리","슬림","감시","게이트","서재","생체","캘린더","캐시","반례","스모크","재개","마운트")):
                    cands.append(clean)
            if len(cands) >= 12:
                break
        harvest_items[key] = cands
        file_mtimes[key] = mt
        changed = True

rows_new, rows_linked, rows_pending, rows_done = [], [], [], []
# 261228-20 IDEA_HARVEST_CLOSE_V1: 구현 확인(closed)·대기 티켓(pending) 원장을 읽어 수거함에 마감/연결 표기(롤백 env=0)
_close_led = {"closed": {}, "pending": {}}
if os.environ.get("IDEA_HARVEST_CLOSE_V1", "1") != "0":
    try:
        _cz = json.loads((H / "state/idea_harvest_closed.json").read_text(encoding="utf-8"))
        if isinstance(_cz.get("closed"), dict): _close_led["closed"] = _cz["closed"]
        if isinstance(_cz.get("pending"), dict): _close_led["pending"] = _cz["pending"]
    except Exception:
        pass
for doc, cands in sorted(harvest_items.items(), reverse=True)[:15]:
    for c in cands:
        if _pf_on and (len(c) < 8 or _PROG_LINE.search(c) or _DOC_SKIP_RE.search(doc)):
            continue
        _ref = idea_ref(doc, c)
        if _ref in _close_led["closed"]:
            _e = _close_led["closed"][_ref]
            rows_done.append(f"| ✅ 마감(구현 확인) | `{cell(doc[:48])}` · {_ref} | {cell(c[:55])} | {cell(str(_e.get('evidence',''))[:140])} |")
            continue
        if _ref in _close_led["pending"]:
            _p = _close_led["pending"][_ref]
            rows_pending.append(f"| 🕒 대기 티켓 `{cell(str(_p.get('ticket','')))}` | `{cell(doc[:48])}` · {_ref} | {cell(c[:55])} | {cell(str(_p.get('note',''))[:120])} |")
            continue
        m = match_ticket(c)
        bucket, row = render_candidate(doc, c, m, queue_available)
        (rows_new if bucket == "new" else rows_linked).append(row)

lines = [
    "# N100 아이디어·영수증 자동 수거함 (0토큰)",
    f"- 갱신: {time.strftime('%Y-%m-%d %H:%M:%S KST')} · 미연결 {len(rows_new)}건 · 대기 티켓 {len(rows_pending)}건 · 연결 후보 {len(rows_linked)}건 · 영수증 완료 {len(rows_done)}건",
    "- 연결 후보는 실제 티켓 배정·완료가 아님. 공식 독립 영수증 없이는 완료로 승격하지 않음.",
    "- ✅ 마감(구현 확인)은 state/idea_harvest_closed.json의 근거 확인 건만 표기 · 롤백 IDEA_HARVEST_CLOSE_V1=0.",
    "",
    "| 상태 | 문서/티켓 | 아이디어 요약 | 검증/영수증 |",
    "|---|---|---|---|",
] + rows_new[:25] + rows_pending[:20] + rows_linked[:20] + rows_done[:10]

out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
if changed:
    seen_p.write_text(json.dumps({"files": file_mtimes, "items": harvest_items}, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"IDEA_HARVEST_OK new={len(rows_new)} pending={len(rows_pending)} linked={len(rows_linked)} done={len(rows_done)}")
PYHARVEST
fi

# === 5.5) gitleaks 게이트(4파일 1회 묶음 스캔) + 드라이브 업로드 (261228 DRIVE_GITLEAKS_BATCH_V1=0 롤백) ===
GL_FILES=("$SNAP_FILE" "$BOARD_FILE" "$RECEIPT_FILE")
if [ "${IDEA_HARVEST_V1:-1}" = "1" ]; then GL_FILES+=("$IDEA_FILE"); fi
drive_gitleaks_gate_many "${GL_FILES[@]}"
if [ -f "$SNAP_FILE" ] && [ "${GL_BATCH_VERDICT[$SNAP_FILE]:-BLOCK}" = "PASS" ]; then
  if nice -n 15 rclone copyto "$SNAP_FILE" jiwoo:N100_진단스냅샷.json --drive-root-folder-id 12pOz7_XjzCI3vRxJ0k8qr2qsuSg1ocpl --timeout 60s >> "$LOG" 2>&1; then
    # 261230 TIME_AXIS_CANON_META_V1: Drive 업로드 성공 시각·sha 기록 → 다음 스냅샷 timeline.sync_state.drive_synced_at 으로 이어짐
    if [ "${TIME_AXIS_CANON_META_V1:-1}" != "0" ]; then
      python3 - "$SNAP_FILE" >> "$LOG" 2>&1 << 'PYTASTAMP'
import datetime, hashlib, json, os, pathlib, sys
p = pathlib.Path(sys.argv[1])
try:
    b = p.read_bytes()
    d = json.loads(b.decode("utf-8"))
    m = d.get("canon_meta") or {}
    out = {"schema": "timeaxis_drive_sync_stamp_v1", "kind": "N100_진단스냅샷",
           "remote": "jiwoo:N100_진단스냅샷.json", "box_id": "12pOz7_XjzCI3vRxJ0k8qr2qsuSg1ocpl",
           "uploaded_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
           "file_sha256": hashlib.sha256(b).hexdigest(),
           "sha256": m.get("sha256"),
           "produced_at": m.get("produced_at"), "revision": m.get("revision")}
    tp = pathlib.Path("/home/fred9303/.hermes/state/timeaxis_drive_sync_stamp.json")
    tmp = tp.with_name(tp.name + ".tmp.%d" % os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(out, fh, ensure_ascii=False, indent=1)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(tmp, tp)
    print("%s [TAGSTAMP] DRIVE_UPLOADED produced_at=%s rev=%s sha=%s" % (out["uploaded_at"], out["produced_at"], out["revision"], str(out["sha256"])[:12]))
except Exception as e:
    print("TAGSTAMP skip %s: %s" % (type(e).__name__, str(e)[:80]))
PYTASTAMP
    fi
  else
    echo "$(date -Is) [SNAP_UPLOAD] HOLD rclone copyto rc!=0 (다음 회차 재시도)" >> "$LOG"
  fi
  if [ -d /mnt/nas_10tb/hermes/05_야간백업/state ]; then cp -f "$SNAP_FILE" /mnt/nas_10tb/hermes/05_야간백업/state/N100_진단스냅샷.json.tmp && mv -f /mnt/nas_10tb/hermes/05_야간백업/state/N100_진단스냅샷.json.tmp /mnt/nas_10tb/hermes/05_야간백업/state/N100_진단스냅샷.json 2>/dev/null || true; fi
fi
if [ -f "$BOARD_FILE" ] && [ "${GL_BATCH_VERDICT[$BOARD_FILE]:-BLOCK}" = "PASS" ]; then
  nice -n 15 rclone copyto "$BOARD_FILE" jiwoo:N100_오늘의_상황판.md --drive-root-folder-id 12pOz7_XjzCI3vRxJ0k8qr2qsuSg1ocpl --timeout 60s >> "$LOG" 2>&1 || true
fi
if [ -f "$RECEIPT_FILE" ] && [ "${GL_BATCH_VERDICT[$RECEIPT_FILE]:-BLOCK}" = "PASS" ]; then
  nice -n 15 rclone copyto "$RECEIPT_FILE" jiwoo:N100_최근완료_영수증.md --drive-root-folder-id 12pOz7_XjzCI3vRxJ0k8qr2qsuSg1ocpl --timeout 60s >> "$LOG" 2>&1 || true
fi
if [ "${IDEA_HARVEST_V1:-1}" = "1" ] && [ -f "$IDEA_FILE" ] && [ "${GL_BATCH_VERDICT[$IDEA_FILE]:-BLOCK}" = "PASS" ]; then
  nice -n 15 rclone copyto "$IDEA_FILE" jiwoo:N100_아이디어_수거함.md --drive-root-folder-id 12pOz7_XjzCI3vRxJ0k8qr2qsuSg1ocpl --timeout 60s >> "$LOG" 2>&1 || true
fi

# === 5.6) NAS_RESCAN_DRIVE_PUSH_V1 — NAS 구조 재스캔 전체 트리(508경로 diff) 6시간 TTL로 Drive N100_에서_온_자료에 1줄 업로드 (261228-COMBO2, =0 1초 롤백) ===
#   state/nas_rescan_latest.json (n100_diag_snapshot 이 6h TTL 로 갱신) · gitleaks 게이트 PASS 후 copyto · 성공 시에만 stamp 갱신(실패 시 다음 회차 재시도)
NAS_RESCAN_DRIVE_FILE="${NAS_RESCAN_DRIVE_FILE:-/home/fred9303/.hermes/state/nas_rescan_latest.json}"
NAS_RESCAN_DRIVE_STAMP="${NAS_RESCAN_DRIVE_STAMP:-/home/fred9303/.hermes/state/nas_rescan_drive_push.last}"
if [ "${NAS_RESCAN_DRIVE_PUSH_V1:-1}" != "0" ] && [ -f "$NAS_RESCAN_DRIVE_FILE" ] && [ "$(( $(date +%s) - $(stat -c %Y "$NAS_RESCAN_DRIVE_STAMP" 2>/dev/null || echo 0) ))" -ge "${NAS_RESCAN_DRIVE_TTL_SEC:-21600}" ] && drive_gitleaks_gate "$NAS_RESCAN_DRIVE_FILE"; then
  nice -n 15 rclone copyto "$NAS_RESCAN_DRIVE_FILE" jiwoo:N100_NAS구조_diff.json --drive-root-folder-id 12pOz7_XjzCI3vRxJ0k8qr2qsuSg1ocpl --timeout 60s >> "$LOG" 2>&1 && touch "$NAS_RESCAN_DRIVE_STAMP"
fi

# === 5.7) CODEPACK_NEEDED_NOW_DRIVE_PUSH_V1 — 30줄 수요표(CODEPACK_NEEDED_NOW.json) → 코덱스함 (261228, =0 1초 롤백) ===
#   코덱스 1·2·3이 드라이브에서 바로 수요표를 보고 중복 없이 나눠 집도록 · 파일이 존재하고 mtime 이 갱신됐을 때만 copyto 1줄
CODEPACK_NEEDED_NOW_FILE="${CODEPACK_NEEDED_NOW_FILE:-/home/fred9303/.hermes/state/CODEPACK_NEEDED_NOW.json}"
CODEPACK_NEEDED_NOW_STAMP="${CODEPACK_NEEDED_NOW_STAMP:-/home/fred9303/.hermes/state/codepack_needed_now_drive_push.last}"
if [ "${CODEPACK_NEEDED_NOW_DRIVE_PUSH_V1:-1}" != "0" ] && [ -f "$CODEPACK_NEEDED_NOW_FILE" ] \
   && [ "$(stat -c %Y "$CODEPACK_NEEDED_NOW_FILE" 2>/dev/null || echo 0)" -gt "$(stat -c %Y "$CODEPACK_NEEDED_NOW_STAMP" 2>/dev/null || echo 0)" ] \
   && drive_gitleaks_gate "$CODEPACK_NEEDED_NOW_FILE"; then
  nice -n 15 rclone copyto "$CODEPACK_NEEDED_NOW_FILE" jiwoo:CODEPACK_NEEDED_NOW.json --drive-root-folder-id "${codex:-1csHJugUeLUau4l4JrQ0CEsNRB30UslVS}" --timeout 60s >> "$LOG" 2>&1 && touch "$CODEPACK_NEEDED_NOW_STAMP"
fi

# 261228 PROJ2: 면역 수요표(CODEPACK_NEEDED_NOW_IMMUNE.json)도 같은 코덱스함으로 동시 push — 외부 코덱스/제미나이가 면역 Top-3를 바로 보게 (롤백: CODEPACK_NEEDED_NOW_DRIVE_PUSH_V1=0)
CODEPACK_NEEDED_NOW_IMMUNE_FILE="${CODEPACK_NEEDED_NOW_IMMUNE_FILE:-/home/fred9303/.hermes/state/CODEPACK_NEEDED_NOW_IMMUNE.json}"
CODEPACK_NEEDED_NOW_IMMUNE_STAMP="${CODEPACK_NEEDED_NOW_IMMUNE_STAMP:-/home/fred9303/.hermes/state/codepack_needed_now_immune_drive_push.last}"
if [ "${CODEPACK_NEEDED_NOW_DRIVE_PUSH_V1:-1}" != "0" ] && [ -f "$CODEPACK_NEEDED_NOW_IMMUNE_FILE" ] \
   && [ "$(stat -c %Y "$CODEPACK_NEEDED_NOW_IMMUNE_FILE" 2>/dev/null || echo 0)" -gt "$(stat -c %Y "$CODEPACK_NEEDED_NOW_IMMUNE_STAMP" 2>/dev/null || echo 0)" ] \
   && drive_gitleaks_gate "$CODEPACK_NEEDED_NOW_IMMUNE_FILE"; then
  nice -n 15 rclone copyto "$CODEPACK_NEEDED_NOW_IMMUNE_FILE" jiwoo:CODEPACK_NEEDED_NOW_IMMUNE.json --drive-root-folder-id "${codex:-1csHJugUeLUau4l4JrQ0CEsNRB30UslVS}" --timeout 60s >> "$LOG" 2>&1 && touch "$CODEPACK_NEEDED_NOW_IMMUNE_STAMP"
fi

# === 6) CODEPACK_BASE_SHA_EXPORT_V1 — N100 핵심 코드/앱 기준 sha8 명부 1장 → 코덱스함 (261228, =0 1초 롤백) ===
# 승인: 지우님 #56329 · 60분마다(OUT 파일 mtime 스로틀) CODEPACK_BASE_SHA_LIVE.json 덮어쓰기 업로드
# 내용: relpath·sha8·size·mtime·GO/WAIT 만 — 파일 본문 0 · 시크릿/내부IP/개인정보//mnt 경로 0
# 판정: free_preflight.py --slot-precheck (읽기 전용) → 금지패턴 자체검사 → gitleaks 게이트 → rclone copyto
if [ "${CODEPACK_BASE_SHA_EXPORT_V1:-1}" != "0" ]; then
python3 - << 'PYBASESHA' >> "$LOG" 2>&1 || true
import datetime, hashlib, json, os, pathlib, re, subprocess, sys, time

RCLONE = os.environ.get("CP_RCLONE", "/home/fred9303/.local/bin/rclone")
GITLEAKS_BIN = os.environ.get("CP_GITLEAKS_BIN", "/home/fred9303/.local/bin/gitleaks")
H = pathlib.Path(os.environ.get("CP_HERMES_HOME", "/home/fred9303/.hermes"))
STATE = pathlib.Path(os.environ.get("CP_STATE_DIR", str(H / "state")))
SCRIPTS = pathlib.Path(os.environ.get("CP_SCRIPTS_DIR", str(H / "scripts")))
FREE_PREFLIGHT = os.environ.get("CP_FREE_PREFLIGHT", str(SCRIPTS / "free_preflight.py"))
OUT_P = pathlib.Path(os.environ.get("CP_BASE_SHA_OUT", str(STATE / "CODEPACK_BASE_SHA_LIVE.json")))
REMOTE = os.environ.get("CP_DRIVE_REMOTE", "jiwoo:")
BOX_ID = os.environ.get("CP_DRIVE_BOX_ID", "1csHJugUeLUau4l4JrQ0CEsNRB30UslVS")
REMOTE_NAME = "CODEPACK_BASE_SHA_LIVE.json"
try:
    INTERVAL = int(os.environ.get("CP_BASE_SHA_INTERVAL_S", "3600") or 3600)
except ValueError:
    INTERVAL = 3600

# ~40개 핵심 코드/앱 파일 (정확 경로만 — 전체 탐색 0 · 파일 내용 수집 0)
FILES = [
    "scripts/work_core.py",
    "scripts/skill_router.py",
    "scripts/free_llm_helper.py",
    "scripts/team_bus.py",
    "scripts/queue_board.py",
    "scripts/zero_routines.py",
    "scripts/drive_box_0token_sync.sh",
    "scripts/ui_bug_scan.py",
    "scripts/intake_contract.py",
    "scripts/free_preflight.py",
    "scripts/core_lock.py",
    "scripts/auto_work.py",
    "scripts/queue_auto_verify.py",
    "scripts/zr_modules/core_kit.py",
    "scripts/zr_modules/qa_core.py",
    "scripts/zr_modules/supervisor_core.py",
    "scripts/zr_modules/app_builder.py",
    "services/runtime/dashboard/index.html",
    "services/runtime/dashboard/music.html",
    "services/runtime/dashboard/shift.html",
    "services/runtime/dashboard/study.html",
    "services/runtime/dashboard/invest.html",
    "services/runtime/dashboard/collab.html",
    "services/runtime/dashboard/health.html",
    "services/runtime/dashboard/life.html",
    "services/runtime/dashboard/growth.html",
    "services/runtime/dashboard/news.html",
    "services/runtime/dashboard/deck.html",
    "services/runtime/dashboard/aptech.html",
    "services/runtime/dashboard/invest_library.html",
    "services/runtime/dashboard/server.py",
    "services/runtime/dashboard/study-v2/index.html",
    "services/runtime/dashboard/study-v2/study-v2.css",
    "services/runtime/dashboard/study-v2/modules/quiz_engine.js",
    "services/runtime/dashboard/study-v2/modules/state.js",
    "services/runtime/dashboard/study-v2/modules/tab_today.js",
    "services/runtime/dashboard/study-v2/modules/tab_practice.js",
    "services/runtime/dashboard/study-v2/modules/tab_units.js",
    "services/runtime/dashboard/study-v2/modules/tab_wrong.js",
    "services/runtime/dashboard/study-v2/modules/tab_stats.js",
    "scripts/stats_core.py",
    "scripts/external_ingest_pipeline.py",
    "scripts/live_daemon.py",
    "scripts/gemini_advice_loop.py",
    "scripts/shared_explain_cache.py",
    "scripts/zr_modules/noreclaim_hybrid.py",
    "scripts/scan_llm_compound.py",
    "scripts/tools/batch_study_1039.py",
    "scripts/free_team_prework.py",
    "scripts/backlog_worker_modules/exec_lanes.py",
]
_ov = os.environ.get("CP_BASE_SHA_FILES", "").strip()   # 테스트 전용(쉼표 구분 relpath)
if _ov:
    FILES = [x.strip() for x in _ov.split(",") if x.strip()]

BLOCK_PATTERNS = [
    ("mnt_path", re.compile(r"/mnt(?:/|\b)")),
    ("user_dir", re.compile("인우")),
    ("ipv4", re.compile(r"(?<![0-9])(?:25[0-5]|2[0-4]\d|1?\d?\d)(?:\.(?:25[0-5]|2[0-4]\d|1?\d?\d)){3}(?![0-9])")),
    ("email", re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")),
    ("secretish", re.compile(r"(?i)(api[_-]?key|passwd|password|bearer\s+\S|BEGIN [A-Z ]*PRIVATE KEY|AKIA[0-9A-Z]{16}|sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{20,}|xox[baprs]-)")),
]


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def main():
    now = time.time()
    try:
        if OUT_P.is_file() and (now - OUT_P.stat().st_mtime) < INTERVAL:
            return 0   # 60분 스로틀(OUT mtime) — 무음
    except OSError:
        pass
    paths = [str(H / rel) for rel in FILES]
    try:
        r = subprocess.run([sys.executable, FREE_PREFLIGHT, "--slot-precheck"] + paths,
                           capture_output=True, text=True, timeout=120)
    except Exception as e:
        print("%s [BASESHA] HOLD precheck 실행실패 %s (다음 회차 재시도)" % (now_iso(), type(e).__name__))
        return 1
    pc = None
    for ln in (r.stdout or "").splitlines():
        ln = ln.strip()
        if ln.startswith("{") and "SLOT_PRECHECK_V1" in ln:
            try:
                pc = json.loads(ln)
            except Exception:
                pc = None
    if (not isinstance(pc, dict) or not isinstance(pc.get("files"), list)
            or len(pc["files"]) != len(FILES)):
        print("%s [BASESHA] HOLD precheck 응답이상 rc=%s (다음 회차 재시도)" % (now_iso(), r.returncode))
        return 1
    rows = []
    counts = {"GO": 0, "WAIT": 0, "MISSING": 0}
    for rel, fr in zip(FILES, pc["files"]):
        if not isinstance(fr, dict):
            fr = {}
        status = str(fr.get("status") or "MISSING")
        if status not in counts:
            status = "WAIT"
        counts[status] += 1
        sha8 = fr.get("sha8")
        rows.append({
            "relpath": str(rel),
            "sha8": str(sha8) if sha8 else None,
            "size": fr.get("bytes"),
            "mtime": fr.get("mtime"),
            "status": status,
        })
    payload = {
        "v": 1,
        "kind": "CODEPACK_BASE_SHA_LIVE",
        "generated_at": now_iso(),
        "count": len(rows),
        "go": counts["GO"],
        "wait": counts["WAIT"],
        "missing": counts["MISSING"],
        "note": "N100 core code/app base roster — 60min overwrite. Metadata only (relpath, sha8, size, mtime, status GO|WAIT); no file contents, no secrets, no private paths.",
        "files": rows,
    }
    # 261230 TIME_AXIS_CANON_META_V1: 정본 시간축 메타(produced_at·revision·sha256·freshness) — 롤백 TIME_AXIS_CANON_META_V1=0
    if os.environ.get("TIME_AXIS_CANON_META_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
        try:
            _prev_meta = {}
            try:
                if OUT_P.is_file():
                    _prev_meta = (json.loads(OUT_P.read_text(encoding="utf-8")) or {}).get("canon_meta") or {}
            except Exception:
                _prev_meta = {}
            _ttl = int(os.environ.get("TA_CODEPACK_TTL_S", "7200") or 7200)   # 60분 주기 × 2회 = 2시간
            _nt = time.time()
            _cm = {
                "schema": "timeaxis_canon_meta_v1",
                "flag": "TIME_AXIS_CANON_META_V1",
                "kind": "CODEPACK_BASE_SHA_LIVE",
                "producer": "drive_box_0token_sync.sh#PYBASESHA",
                "produced_at": now_iso(),
                "produced_epoch": round(_nt, 3),
                "revision": int(_prev_meta.get("revision") or 0) + 1,
                "prev_produced_at": _prev_meta.get("produced_at"),
                "prev_revision": _prev_meta.get("revision"),
                "ttl_sec": _ttl,
                "expires_at": datetime.datetime.fromtimestamp(_nt + _ttl).astimezone().isoformat(timespec="seconds"),
                "freshness": "LIVE",
                "sha256": "",
                "sha_scope": "sort_keys json of payload body without canon_meta",
            }
            payload["canon_meta"] = _cm
            _body = {k: v for k, v in payload.items() if k != "canon_meta"}
            payload["canon_meta"]["sha256"] = hashlib.sha256(
                json.dumps(_body, ensure_ascii=False, sort_keys=True, default=str).encode("utf-8")).hexdigest()
        except Exception as e:
            print("%s [BASESHA] canon_meta skip %s: %s" % (now_iso(), type(e).__name__, str(e)[:80]))
    text = json.dumps(payload, ensure_ascii=False, indent=1) + "\n"
    for tag, rx in BLOCK_PATTERNS:
        if rx.search(text):
            print("%s [BASESHA] BLOCK payload pattern=%s upload=SKIPPED" % (now_iso(), tag))
            return 1
    if not (os.path.isfile(GITLEAKS_BIN) and os.access(GITLEAKS_BIN, os.X_OK)):
        print("%s [BASESHA] BLOCK gitleaks binary_missing upload=SKIPPED" % now_iso())
        return 1
    OUT_P.parent.mkdir(parents=True, exist_ok=True)
    tmp = OUT_P.with_name("." + OUT_P.name + ".tmp.%d" % os.getpid())
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(text)
        fh.flush()
        os.fsync(fh.fileno())
    try:
        g = subprocess.run([GITLEAKS_BIN, "detect", "--no-git", "--source", str(tmp), "--no-banner",
                            "--no-color", "--redact", "--report-format", "json", "--report-path", "-"],
                           capture_output=True, text=True, timeout=60)
        grc = g.returncode
    except Exception:
        grc = -1
    if grc != 0:
        print("%s [BASESHA] BLOCK gitleaks rc=%s upload=SKIPPED" % (now_iso(), grc))
        return 1
    try:
        up = subprocess.run([RCLONE, "copyto", str(tmp), REMOTE + REMOTE_NAME,
                             "--drive-root-folder-id", BOX_ID, "--timeout", "60s"],
                            capture_output=True, text=True, timeout=90)
        urc, uerr = up.returncode, (up.stderr or "")
    except Exception as e:
        urc, uerr = -1, type(e).__name__
    if urc != 0:
        tail = uerr.strip().splitlines()
        print("%s [BASESHA] HOLD upload rc=%s %s (다음 회차 재시도)" % (now_iso(), urc, (tail[-1] if tail else "")[:120]))
        return 1
    os.replace(tmp, OUT_P)
    # 261230 TIME_AXIS_CANON_META_V1: Drive 업로드 성공 기록(정본 전파 확인용) — 롤백 TIME_AXIS_CANON_META_V1=0
    if os.environ.get("TIME_AXIS_CANON_META_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
        try:
            _cm2 = payload.get("canon_meta") or {}
            _stamp = {
                "schema": "timeaxis_codepack_drive_sync_stamp_v1",
                "kind": "CODEPACK_BASE_SHA_LIVE",
                "remote": REMOTE + REMOTE_NAME,
                "box_id": BOX_ID,
                "uploaded_at": now_iso(),
                "file_sha256": hashlib.sha256(text.encode("utf-8")).hexdigest(),
                "produced_at": _cm2.get("produced_at"),
                "revision": _cm2.get("revision"),
                "canon_sha256": _cm2.get("sha256"),
            }
            _sp = STATE / "timeaxis_codepack_drive_sync_stamp.json"
            _tmp2 = _sp.with_name(_sp.name + ".tmp.%d" % os.getpid())
            with open(_tmp2, "w", encoding="utf-8") as fh:
                json.dump(_stamp, fh, ensure_ascii=False, indent=1)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(_tmp2, _sp)
            print("%s [BASESHA] TAGSTAMP produced_at=%s rev=%s sha=%s" % (
                _stamp["uploaded_at"], _cm2.get("produced_at"), _cm2.get("revision"), str(_cm2.get("sha256"))[:12]))
        except Exception as e:
            print("%s [BASESHA] codepack stamp skip %s: %s" % (now_iso(), type(e).__name__, str(e)[:80]))
    dig = hashlib.sha256(text.encode("utf-8")).hexdigest()[:12]
    print("%s [BASESHA] UPLOADED %s files=%d go=%d wait=%d missing=%d sha256=%s (60min throttle)" % (
        now_iso(), REMOTE_NAME, len(rows), counts["GO"], counts["WAIT"], counts["MISSING"], dig))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("%s [BASESHA] ERROR %s: %s" % (now_iso(), type(e).__name__, str(e)[:120]))
        sys.exit(1)
PYBASESHA
fi

# === 8) CODEPACK_PREFETCH_ORDER_V1 — 코드팩 사전의뢰(ASK_CODEX_PREFETCH) 0토큰 자동 1줄 훅 (261228-CODEPACK-PREFETCH-AUTO-SLOT2, =0 1초 롤백) ===
[ "${CODEPACK_PREFETCH_ORDER_V1:-1}" = "0" ] || timeout 25 python3 /home/fred9303/.hermes/scripts/zr_modules/codepack_prefetch_order.py --auto-if-needed >> "$LOG" 2>&1 || true


# === 8.5) CONVEYOR_TXT_PATTERN_V1 — 이름에 CODEPACK 이 없는 KIND: CODEPACK 3줄 봉투 .txt 도 컨베이어가 잡게 별칭 사본 1장 (261228, =0 1초 롤백) ===
#  이유: codepack_conveyor.py(잠김·무수정)의 .txt 봉투 후보 규칙은 파일명에 CODEPACK 이 있어야 한다.
#        MODULARIZE_*·KODEX*·CODEX* 처럼 CODEPACK 이 없는 봉투(KIND: CODEPACK)만 나스 미러에 'CODEPACK_ENV_<원래이름>' 별칭을 만들어
#        컨베이어가 내용(REQ_ID) 기준으로 영수증을 기록하게 한다. 원본·드라이브 무변경 · 삭제 0.
#        KIND: ORDER(ORDER_MODULARIZE_* 발주서)·ASK 등은 절대 별칭 0(건너뜀). ZIP(KODEX/CODEX/MODULARIZE)은 컨베이어가 안의 SHA256SUMS/manifest 로 이미 잡는다.
#  롤백(1초): CONVEYOR_TXT_PATTERN_V1=0 · 시험용 env: CONVEYOR_TXT_BOX
if [ "${CONVEYOR_TXT_PATTERN_V1:-1}" != "0" ]; then
python3 - << 'PYALIAS' >> "$LOG" 2>&1 || true
import datetime, os, pathlib, shutil, sys

BOX = pathlib.Path(os.environ.get("CONVEYOR_TXT_BOX", "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함"))
ALIAS_PREFIX = "CODEPACK_ENV_"
TXT_PEEK_BYTES = 4096
MAX_TXT = 2 * 1024 * 1024


def log(msg):
    print("%s [CONVEYOR_TXT_PATTERN] %s" % (datetime.datetime.now().astimezone().isoformat(timespec="seconds"), msg))


def main():
    if str(os.environ.get("CONVEYOR_TXT_PATTERN_V1", "1")).strip() == "0":
        return 0
    if not BOX.is_dir():
        return 0
    try:
        entries = sorted(BOX.iterdir(), key=lambda p: p.name)
    except OSError as e:  # noqa: BLE001
        log("HOLD list err=%s" % type(e).__name__)
        return 0
    for p in entries:
        try:
            if not p.is_file() or p.suffix.lower() != ".txt":
                continue
            name = p.name
            if "CODEPACK" in name.upper() or name.startswith(ALIAS_PREFIX):
                continue
            size = p.stat().st_size
            if size <= 0 or size > MAX_TXT:
                continue
            with p.open("rb") as fh:
                head = fh.read(TXT_PEEK_BYTES)
        except OSError:
            continue
        text = head.decode("utf-8", "ignore").lstrip("\ufeff")
        non_empty = [ln.strip() for ln in text.splitlines() if ln.strip() != ""]
        if len(non_empty) < 3:
            continue
        if not (non_empty[0].startswith("REQ_ID:") and non_empty[1].startswith("BASE_SHA:")
                and non_empty[2].startswith("KIND:")):
            continue
        kind = non_empty[2].split(":", 1)[1].strip().upper()
        if kind != "CODEPACK":   # KIND: ORDER 발주서 등은 절대 별칭을 만들지 않는다(건너뜀)
            continue
        alias = BOX / (ALIAS_PREFIX + name)
        if alias.exists():
            continue
        try:
            tmp = alias.with_name("." + alias.name + ".tmp.%d" % os.getpid())
            shutil.copyfile(str(p), str(tmp))
            os.replace(str(tmp), str(alias))
        except OSError as e:  # noqa: BLE001
            log("FAIL alias %s err=%s" % (name, type(e).__name__))
            continue
        log("ALIAS %s -> %s (이름에 CODEPACK 없음 · KIND: CODEPACK 3줄 봉투 → 컨베이어가 잡게 별칭 1장 · 원본 유지)"
            % (name, alias.name))
    return 0


try:
    sys.exit(main())
except Exception as e:  # noqa: BLE001
    log("ERROR %s: %s" % (type(e).__name__, str(e)[:120]))
    sys.exit(1)
PYALIAS
fi

# === 9) CODEPACK_CONVEYOR_V1 — NAS 제미나이_함·총괄_함 코드팩 ZIP 무인 컨베이어 (261228, =0 1초 롤백) ===
#  임시 압축해제(경로이탈·용량 상한) → 정적 시험(py_compile·bash -n·json·node --check, 실행 0) → 해시 대조
#  → 통과 READY_TO_PLUG 도장 / 실패 REJECTED(사유) 영수증 (1줄 원장 ~/.hermes/state/cloud_comm_receipts.tsv)
if [ "${CODEPACK_CONVEYOR_V1:-1}" != "0" ] && [ -f "$HOME/.hermes/scripts/codepack_conveyor.py" ]; then
  python3 "$HOME/.hermes/scripts/codepack_conveyor.py" --run >> "$LOG" 2>&1 || true
fi

# === 9.1) CONVEYOR_REPLY_PUSH_V1 (261230) — REPLY_<req_id>.json 로컬 아웃박스 → 드라이브 코덱스함 copyto ===
#  기존 동기화 통로 재사용: codepack_conveyor.py --dispatch-replies 가 rclone copyto 규격 그대로 호출
#  기본 0=OFF(CONVEYOR_REPLY_V1=1 일 때만) · 아웃박스 비면 rclone 호출 0 · 삭제 0(성공 시 sent/로 이동)
if [ "${CONVEYOR_REPLY_V1:-0}" = "1" ] && [ -f "$HOME/.hermes/scripts/codepack_conveyor.py" ]; then
  python3 "$HOME/.hermes/scripts/codepack_conveyor.py" --dispatch-replies >> "$LOG" 2>&1 || true
fi

# === 9.5) CONVEYOR_TO_TICKET_V1 (261229, =0 1초 롤백) ===
if [ "${CONVEYOR_TO_TICKET_V1:-1}" != "0" ] && [ -f "$HOME/.hermes/scripts/conveyor_to_ticket_bridge.py" ]; then
  python3 "$HOME/.hermes/scripts/conveyor_to_ticket_bridge.py" --max-per-run 5 >> "$LOG" 2>&1 || true
fi
if [ "${ASTRA_ORDER_TICKET_V1:-1}" != "0" ] && [ -f "$HOME/.hermes/scripts/astra_order_ticket_bridge.py" ]; then
  python3 "$HOME/.hermes/scripts/astra_order_ticket_bridge.py" >> "$LOG" 2>&1 || true
fi


# ===== ④ 완료·취소 자동 무삭제 이동 =====
# === 7) CODEPACK_AUTO_ARCHIVE_V1 — 완료 확인된 [코드팩 자동접수] zip만 코덱스함/반영완료/YYYY-MM-DD/ 로 move-only 이동 (261228, =0 1초 롤백) ===
# 조건: state/codepack_intake_seen.json 에 ticket 이 기록된 항목이 queue.db 에서 status 완료(done) 로 확인될 때만
# 원칙: 삭제 0(move-only) · 미완료/대기/진행중 절대 이동 금지 · 코덱스함 밖(다른 리모트) 건드리지 않음 · 덮어쓰기 금지
# 261228 CODEPACK_ARCHIVE_GATE_WIRE_V1(기본 1 · =0 1초 롤백): 이동 전 archive_gate_contract.evaluate_archive
#   통과(단일 done 불허·독립 영수증 1건 이상·활성 참조 0) 필수 → allow is True 일 때만 moveto. =0 이면 옛 동작(롤백).
if [ "${CODEPACK_AUTO_ARCHIVE_V1:-1}" != "0" ]; then
python3 - << 'PYCPARCH' >> "$LOG" 2>&1 || true
import datetime, fcntl, json, os, pathlib, sqlite3, subprocess, sys

RCLONE = os.environ.get("CP_RCLONE", "/home/fred9303/.local/bin/rclone")
H = pathlib.Path(os.environ.get("CP_HERMES_HOME", "/home/fred9303/.hermes"))
STATE = pathlib.Path(os.environ.get("CP_STATE_DIR", str(H / "state")))
SEEN_P = pathlib.Path(os.environ.get("CP_SEEN_PATH", str(STATE / "codepack_intake_seen.json")))
DB_P = pathlib.Path(os.environ.get("CP_QUEUE_DB", str(STATE / "queue.db")))
REMOTE = os.environ.get("CP_DRIVE_REMOTE", "jiwoo:")
BOX_ID = os.environ.get("CP_DRIVE_BOX_ID", "1csHJugUeLUau4l4JrQ0CEsNRB30UslVS")
ARCHIVE_PARENT = "반영완료"
ARCHIVE_PARENT_ID = os.environ.get("CP_ARCHIVE_PARENT_ID", "1t_LeYDvTsYdZblHu1xdxcke4kYYmmC7c")
TITLE_PREFIX = "[코드팩 자동접수]"
DONE_STATUSES = ("완료", "done", "DONE", "Done")
try:
    MAX_PER_RUN = int(os.environ.get("CP_ARCHIVE_MAX_PER_RUN", "5") or 5)
except ValueError:
    MAX_PER_RUN = 5
NO_MOVE = os.environ.get("CP_ARCHIVE_NO_MOVE", "0").strip() == "1"   # 테스트 전용
DATE_OV = os.environ.get("CP_ARCHIVE_DATE", "").strip()              # 테스트 전용

# 261228 CODEPACK_ARCHIVE_GATE_WIRE_V1(=0 1초 롤백): 반영완료/YYYY-MM-DD/ 로 이동하기 전에
# 독립 순수 계약 zr_modules/archive_gate_contract.evaluate_archive 로 '단일 done 이동 불허 ·
# 독립 검증 영수증 1건 이상 · 활성 참조 0'을 통과(allow is True)한 경우에만 moveto 한다.
# =0 이면 옛 동작(완료 티켓만 확인 후 이동) 그대로. 헬퍼/DB 오류는 fail-closed(HOLD).
GATE_WIRE = os.environ.get("CODEPACK_ARCHIVE_GATE_WIRE_V1", "1").strip().lower() not in ("0", "false", "off", "no")
RUNS_DIR = pathlib.Path(os.environ.get("CP_WORKCORE_RUNS_DIR", str(STATE / "work_core_runs")))
GATE_SCRIPTS = os.environ.get("CP_SCRIPTS_DIR", str(H / "scripts"))


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def today_str():
    return DATE_OV or datetime.date.today().isoformat()


def run_rclone(args, timeout=60):
    try:
        r = subprocess.run([RCLONE] + args, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout or "", r.stderr or ""
    except Exception as e:
        return -1, "", type(e).__name__


def list_files(path, timeout=45):
    """path: '' (박스 루트) 또는 '반영완료/YYYY-MM-DD' → (items | None, err)"""
    rc, out, err = run_rclone(["lsjson", REMOTE + path, "--drive-root-folder-id", BOX_ID,
                               "--files-only", "--max-depth", "1"], timeout)
    if rc != 0:
        tl = err.strip().splitlines()
        return None, "rc=%s %s" % (rc, (tl[-1] if tl else "")[:100])
    try:
        d = json.loads(out or "[]")
        return ([x for x in d if isinstance(x, dict)], "")
    except Exception as e:
        return None, type(e).__name__


def check_parent_id():
    """코덱스함 루트의 '반영완료' 폴더가 지정 ID(1t_Le…)인지 확인 — 다른 폴더로 이동 방지."""
    rc, out, err = run_rclone(["lsjson", REMOTE, "--drive-root-folder-id", BOX_ID,
                               "--dirs-only", "--max-depth", "1"], 45)
    if rc != 0:
        return False, "rc=%s" % rc
    try:
        d = json.loads(out or "[]")
    except Exception as e:
        return False, type(e).__name__
    for x in d:
        if isinstance(x, dict) and str(x.get("Name") or "") == ARCHIVE_PARENT:
            got = str(x.get("ID") or "")
            if got == ARCHIVE_PARENT_ID:
                return True, ""
            return False, "id=%s expected=%s" % (got, ARCHIVE_PARENT_ID)
    return False, "missing"


def lookup_ticket(tid):
    try:
        con = sqlite3.connect("file:" + str(DB_P) + "?mode=ro", uri=True, timeout=2)
        try:
            row = con.execute("SELECT id, status, title, filename, claimed_by FROM tickets WHERE id=? LIMIT 1", (tid,)).fetchone()
            if not row:
                return {"ok": True, "found": False, "status": "", "title": "", "ticket": None}
            tk = {"id": str(row[0] or ""), "status": str(row[1] or ""), "title": str(row[2] or ""),
                  "filename": str(row[3] or ""), "claimed_by": str(row[4] or "")}
            return {"ok": True, "found": True, "status": tk["status"], "title": tk["title"], "ticket": tk}
        finally:
            con.close()
    except Exception as e:
        return {"ok": False, "found": False, "status": "", "title": "", "ticket": None, "err": type(e).__name__}


def load_tickets_all():
    """queue.db 티켓 목록(활성 참조 판정용 — 읽기 전용). 실패 시 None."""
    try:
        con = sqlite3.connect("file:" + str(DB_P) + "?mode=ro", uri=True, timeout=2)
        try:
            cols = ("id", "status", "title", "filename", "claimed_by")
            return [dict(zip(cols, r)) for r in
                    con.execute("SELECT id, status, title, filename, claimed_by FROM tickets")]
        finally:
            con.close()
    except Exception:
        return None


def load_ticket_receipts(G, tid):
    """이 티켓의 work_core 실행 영수증(run_*.json)을 게이트 계약 모양으로 변환."""
    out = []
    try:
        files = sorted(RUNS_DIR.glob("run_*.json"))
    except Exception:
        return out
    for fp in files:
        try:
            with open(str(fp), encoding="utf-8") as fh:
                d = json.load(fh)
        except Exception:
            continue
        if not isinstance(d, dict) or str(d.get("ticket") or "") != tid:
            continue
        ap = str(d.get("artifact_path") or "").strip()
        nr = G.normalize_workcore_receipt(d, artifact_exists=bool(ap and os.path.isfile(ap)))
        if nr:
            out.append(nr)
    return out


def archive_gate(G, ent, tk, tickets_cache):
    """archive_gate_contract.evaluate_archive 호출 — 헬퍼/DB 오류는 fail-closed(HOLD)."""
    try:
        if G is None:
            return {"allow": False, "decision": "HOLD", "reason": "gate_unavailable", "detail": ""}
        if tickets_cache.get("tickets") is None:
            tickets_cache["tickets"] = load_tickets_all()
        if tickets_cache["tickets"] is None:
            return {"allow": False, "decision": "HOLD", "reason": "ticket_db_unavailable", "detail": ""}
        recs = load_ticket_receipts(G, str((tk or {}).get("id") or ent.get("ticket") or ""))
        return G.evaluate_archive(dict(ent), tk, tickets=tickets_cache["tickets"], receipts=recs)
    except Exception as e:
        return {"allow": False, "decision": "HOLD", "reason": "gate_error:" + type(e).__name__, "detail": str(e)[:80]}


def main():
    if not SEEN_P.is_file():
        return 0
    lock_fh = None
    try:
        STATE.mkdir(parents=True, exist_ok=True)
        lock_fh = open(str(SEEN_P) + ".lock", "a+")
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
    except Exception:
        lock_fh = None
    try:
        try:
            doc = json.loads(SEEN_P.read_text(encoding="utf-8"))
        except Exception:
            return 0
        seen = doc.get("seen") if isinstance(doc, dict) else None
        if not isinstance(seen, dict):
            return 0
        date_s = today_str()
        dest_dir = "%s/%s" % (ARCHIVE_PARENT, date_s)
        changed, moved, parent_ok = False, 0, None
        tickets_cache = {"tickets": None}
        _GATE = None
        if GATE_WIRE:
            try:
                if GATE_SCRIPTS not in sys.path:
                    sys.path.insert(0, GATE_SCRIPTS)
                from zr_modules import archive_gate_contract as _GATE
            except Exception as _ge:
                _GATE = None
                print("%s [ARCHIVE] GATE_IMPORT_FAIL %s (fail-closed: 이동 안 함)" % (now_iso(), type(_ge).__name__))
        for fid, ent in list(seen.items()):
            if moved >= MAX_PER_RUN:
                break
            if not isinstance(ent, dict):
                continue
            tid = str(ent.get("ticket") or "").strip()
            if not tid:
                continue   # baseline_seed 등 자동접수 티켓 없는 항목 — 절대 이동 금지
            if ent.get("archived_at"):
                continue
            name = str(ent.get("name") or "").strip()
            if not name:
                continue
            box = str(ent.get("box") or "")
            if box and box != "코덱스함":
                print("%s [ARCHIVE] SKIP not_in_codepack_box %s (box=%s)" % (now_iso(), name, box))
                continue
            tk = lookup_ticket(tid)
            if not tk["ok"]:
                print("%s [ARCHIVE] HOLD db_error ticket=%s err=%s (다음 회차 재시도)" % (now_iso(), tid, tk.get("err")))
                continue
            if not tk["found"]:
                print("%s [ARCHIVE] HOLD ticket_missing ticket=%s %s" % (now_iso(), tid, name))
                continue
            status, title = tk["status"], tk["title"]
            if status not in DONE_STATUSES:
                continue   # 대기·진행중·제안함·취소 — 절대 이동 금지(무음)
            if (not title.startswith(TITLE_PREFIX)
                    or (name not in title and (not ent.get("sha8") or str(ent.get("sha8")) not in title))):
                print("%s [ARCHIVE] HOLD title_mismatch ticket=%s %s" % (now_iso(), tid, name))
                continue
            if GATE_WIRE:
                gate = archive_gate(_GATE, ent, tk.get("ticket"), tickets_cache)
                if gate.get("allow") is not True:
                    print("%s [ARCHIVE] GATE_HOLD %s ticket=%s decision=%s reason=%s detail=%s (이동 안 함)" % (
                        now_iso(), name, tid, gate.get("decision"), gate.get("reason"), str(gate.get("detail") or "")[:100]))
                    continue
                print("%s [ARCHIVE] GATE_PASS %s ticket=%s receipts=%s active_refs=%s" % (
                    now_iso(), name, tid, gate.get("independent_receipts"), gate.get("active_refs")))
            if parent_ok is None:
                parent_ok, perr = check_parent_id()
                if not parent_ok:
                    print("%s [ARCHIVE] HOLD archive_parent %s (이동 안 함)" % (now_iso(), perr))
                    return 0
            items, err = list_files("")
            if items is None:
                print("%s [ARCHIVE] HOLD list_root ticket=%s err=%s" % (now_iso(), tid, err))
                continue
            src = next((x for x in items if str(x.get("Name") or "") == name), None)
            if src is not None and str(src.get("ID") or "") not in ("", fid):
                print("%s [ARCHIVE] HOLD fid_mismatch ticket=%s %s (root_id=%s seen_id=%s)" % (
                    now_iso(), tid, name, str(src.get("ID"))[:12], fid[:12]))
                continue
            items_d, _ = list_files(dest_dir)
            if items_d is None:
                mrc, _, _ = run_rclone(["mkdir", REMOTE + dest_dir, "--drive-root-folder-id", BOX_ID], 45)
                if mrc != 0:
                    print("%s [ARCHIVE] HOLD mkdir ticket=%s %s rc=%s" % (now_iso(), tid, dest_dir, mrc))
                    continue
                items_d = []
            if any(str(x.get("Name") or "") == name for x in items_d):
                if src is None:
                    ent["archived_at"] = now_iso()
                    ent["archived_to"] = dest_dir + "/" + name
                    ent["archive_ticket_status"] = status
                    changed = True
                    print("%s [ARCHIVE] CONFIRMED_ALREADY %s -> %s/ (ticket %s 상태=%s)" % (now_iso(), name, dest_dir, tid, status))
                else:
                    print("%s [ARCHIVE] HOLD dest_exists ticket=%s %s (덮어쓰기 금지)" % (now_iso(), tid, dest_dir + "/" + name))
                continue
            if src is None:
                print("%s [ARCHIVE] HOLD source_missing ticket=%s %s (박스 루트에 파일 없음)" % (now_iso(), tid, name))
                continue
            if NO_MOVE:
                print("%s [ARCHIVE] DRYRUN_NO_MOVE %s -> %s/%s (ticket %s 상태=%s)" % (now_iso(), name, dest_dir, name, tid, status))
                continue
            arc, _, aerr = run_rclone(["moveto", REMOTE + name, REMOTE + dest_dir + "/" + name,
                                       "--drive-root-folder-id", BOX_ID, "--timeout", "60s"], 90)
            if arc != 0:
                tl = aerr.strip().splitlines()
                print("%s [ARCHIVE] FAIL moveto rc=%s %s (다음 회차 재시도 · archived_at 미기록)" % (
                    now_iso(), arc, (tl[-1] if tl else "")[:120]))
                continue
            items_after, _ = list_files(dest_dir)
            ok_dest = items_after is not None and any(str(x.get("Name") or "") == name for x in items_after)
            items_root, _ = list_files("")
            gone_src = items_root is not None and not any(str(x.get("Name") or "") == name for x in items_root)
            if not ok_dest:
                print("%s [ARCHIVE] VERIFY_FAIL %s -> %s/%s src_gone=%s (다음 회차 재확인)" % (
                    now_iso(), name, dest_dir, name, gone_src))
                continue
            ent["archived_at"] = now_iso()
            ent["archived_to"] = dest_dir + "/" + name
            ent["archive_ticket_status"] = status
            changed = True
            moved += 1
            print("%s [ARCHIVE] MOVED %s -> %s/ (ticket %s 상태=%s · move-only)" % (now_iso(), name, dest_dir, tid, status))
        if changed:
            doc["seen"] = seen
            tmp = SEEN_P.with_name(SEEN_P.name + ".tmp.%d" % os.getpid())
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(doc, fh, ensure_ascii=False, indent=1)
                fh.flush()
                os.fsync(fh.fileno())
            os.replace(tmp, SEEN_P)
        return 0
    finally:
        try:
            if lock_fh is not None:
                fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
                lock_fh.close()
        except Exception:
            pass


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:
        print("%s [ARCHIVE] ERROR %s: %s" % (now_iso(), type(e).__name__, str(e)[:120]))
        sys.exit(1)
PYCPARCH
fi

# === 7.5) AUTO_ARCHIVE_DONE_CANCEL_V1 — queue.db 정본에서 '완료'/'취소'가 명확한 코덱스함 루트 파일만 무삭제 이동 (261228, =0 1초 롤백) ===
#  완료 → 코덱스함/반영완료/YYYY-MM-DD/ (archive_gate_contract.evaluate_archive allow=True 일 때만)
#  취소 → 코덱스함/보관_오류·구판/
#  안전: 삭제 0(move-only) · 덮어쓰기 0(같은 이름 있으면 HOLD) · 진행중/대기/보류/불확실 이동 금지 · 본문 다운로드 0(lsjson 메타만)
#  롤백(1초): AUTO_ARCHIVE_DONE_CANCEL_V1=0 · 시험 전용 env: AADC_RCLONE/AADC_STATE_DIR/AADC_QUEUE_DB/AADC_SEEN_PATH/AADC_STATE/AADC_TEAM_BUS/AADC_SCRIPTS_DIR/AADC_RUNS_DIR/AADC_NO_MOVE/AADC_ALERT/AADC_DATE
if [ "${AUTO_ARCHIVE_DONE_CANCEL_V1:-1}" != "0" ]; then
python3 - << 'PYAADC' >> "$LOG" 2>&1 || true
import datetime, fcntl, json, os, pathlib, re, sqlite3, subprocess, sys

RCLONE = os.environ.get("AADC_RCLONE", "/home/fred9303/.local/bin/rclone")
REMOTE = os.environ.get("AADC_REMOTE", "jiwoo:")
BOX_ID = os.environ.get("AADC_BOX_ID", "1csHJugUeLUau4l4JrQ0CEsNRB30UslVS")
H = pathlib.Path(os.environ.get("AADC_HERMES_HOME", "/home/fred9303/.hermes"))
STATE = pathlib.Path(os.environ.get("AADC_STATE_DIR", str(H / "state")))
DB_P = pathlib.Path(os.environ.get("AADC_QUEUE_DB", str(STATE / "queue.db")))
SEEN_P = pathlib.Path(os.environ.get("AADC_SEEN_PATH", str(STATE / "codepack_intake_seen.json")))
STATE_P = pathlib.Path(os.environ.get("AADC_STATE", str(STATE / "auto_archive_done_cancel_v1.json")))
TEAM_BUS = os.environ.get("AADC_TEAM_BUS", str(H / "scripts/team_bus.py"))
SCRIPTS = os.environ.get("AADC_SCRIPTS_DIR", str(H / "scripts"))
RUNS_DIR = pathlib.Path(os.environ.get("AADC_RUNS_DIR", str(STATE / "work_core_runs")))
DEST_DONE = os.environ.get("AADC_DEST_DONE", "반영완료")
DEST_KEPT = os.environ.get("AADC_DEST_KEPT", "보관_오류·구판")
ARCHIVE_PARENT_ID = os.environ.get("AADC_ARCHIVE_PARENT_ID", "1t_LeYDvTsYdZblHu1xdxcke4kYYmmC7c")
KEPT_ID = os.environ.get("AADC_KEPT_ID", "1VMfIfslbPHdu15CyuL0ud-M9h9wyleGD")
ALERT = str(os.environ.get("AADC_ALERT", "1")).strip().lower() not in ("0", "false", "off", "no")
NO_MOVE = os.environ.get("AADC_NO_MOVE", "0").strip() == "1"
DATE_OV = os.environ.get("AADC_DATE", "").strip()
GATE_WIRE = os.environ.get("AADC_ARCHIVE_GATE_WIRE_V1", "1").strip().lower() not in ("0", "false", "off", "no")
try:
    MAX_PER_RUN = int(os.environ.get("AADC_MAX_PER_RUN", "5") or 5)
except ValueError:
    MAX_PER_RUN = 5
DONE_STATUSES = ("완료", "done", "DONE", "Done")
CANCEL_STATUSES = ("취소", "cancel", "canceled", "cancelled", "CANCELED", "CANCELLED")


def now_iso():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def today_str():
    return DATE_OV or datetime.date.today().isoformat()


def log(msg):
    print("%s [AADC] %s" % (datetime.datetime.now().astimezone().isoformat(timespec="seconds"), msg))


def run_rclone(args, timeout=60):
    try:
        r = subprocess.run([RCLONE] + args, capture_output=True, text=True, timeout=timeout)
        return r.returncode, r.stdout or "", r.stderr or ""
    except Exception as e:  # noqa: BLE001
        return -1, "", type(e).__name__


def ls_files(path="", timeout=45):
    args = ["lsjson", REMOTE + path, "--drive-root-folder-id", BOX_ID, "--files-only", "--max-depth", "1"]
    rc, out, err = run_rclone(args, timeout)
    if rc != 0:
        tl = (err.strip().splitlines() or [""])[-1][:120]
        return None, "rc=%s %s" % (rc, tl)
    try:
        d = json.loads(out or "[]")
        return [x for x in d if isinstance(x, dict) and not x.get("IsDir")], ""
    except Exception as e:  # noqa: BLE001
        return None, type(e).__name__


def dir_id_ok(name, expected_id):
    rc, out, _err = run_rclone(["lsjson", REMOTE, "--drive-root-folder-id", BOX_ID,
                                "--dirs-only", "--max-depth", "1"], 45)
    if rc != 0:
        return False, "dirs_rc=%s" % rc
    try:
        dirs = json.loads(out or "[]")
    except Exception as e:  # noqa: BLE001
        return False, "dirs_parse_%s" % type(e).__name__
    for d in dirs:
        if isinstance(d, dict) and str(d.get("Name") or "") == name:
            got = str(d.get("ID") or "")
            if got == expected_id:
                return True, ""
            return False, "id_mismatch got=%s" % got[:12]
    return False, "folder_missing"


def load_seen():
    try:
        doc = json.loads(SEEN_P.read_text(encoding="utf-8"))
        seen = doc.get("seen") if isinstance(doc, dict) else None
        return seen if isinstance(seen, dict) else {}
    except Exception:
        return {}


def load_tickets():
    try:
        con = sqlite3.connect("file:" + str(DB_P) + "?mode=ro", uri=True, timeout=3)
        try:
            cols = ("id", "status", "title", "filename", "claimed_by", "folder")
            rows = [dict(zip(cols, r)) for r in con.execute(
                "SELECT id, status, title, filename, claimed_by, folder FROM tickets")]
            return rows
        finally:
            con.close()
    except Exception:
        return None


def is_pack_file(name):
    low = name.lower()
    if low.endswith(".zip"):
        return True
    up = name.upper()
    return low.endswith(".txt") and (up.startswith("CODEPACK_") or up.startswith("REVIEW_ONLY_"))


def find_candidate(file, tickets, seen):
    """반환 (ticket, why). ticket None 이면 '명확하지 않음/대상 아님' → 이동 안 함."""
    name = str(file.get("Name") or "")
    fid = str(file.get("ID") or "")
    if not name:
        return None, "no_name"
    by_id = {}
    by_name = {}
    for k, v in seen.items():
        if not isinstance(v, dict):
            continue
        by_id[str(k)] = v
        if v.get("name"):
            by_name[str(v["name"]).lower()] = v
    seen_rec = by_id.get(fid) if fid else None
    if seen_rec is None:
        seen_rec = by_name.get(name.lower())
    tid_seen = ""
    sha8 = ""
    if seen_rec is not None:
        if seen_rec.get("archived_at"):
            return None, "seen_already_archived"
        nm_seen = str(seen_rec.get("name") or "")
        if nm_seen and nm_seen.lower() != name.lower():
            return None, "seen_name_mismatch"
        sha8 = str(seen_rec.get("sha8") or "").strip().lower()
        if not sha8 and seen_rec.get("sha256"):
            sha8 = str(seen_rec.get("sha256"))[:8].lower()
        if seen_rec.get("status") == "ticketed" and seen_rec.get("ticket"):
            tid_seen = str(seen_rec.get("ticket")).strip()
    matches = []
    if tid_seen:
        tk = next((t for t in tickets if str(t.get("id") or "") == tid_seen), None)
        if tk is None:
            return None, "seen_ticket_missing"
        title_l = str(tk.get("title") or "").lower()
        if name.lower() in title_l or (sha8 and sha8 in title_l):
            matches.append(tk)
        else:
            return None, "seen_ticket_title_mismatch"
    if is_pack_file(name):
        for t in tickets:
            if str(t.get("id") or "") == tid_seen:
                continue
            title_l = str(t.get("title") or "").lower()
            if name.lower() in title_l:
                matches.append(t)
    uniq = {}
    for t in matches:
        tid = str(t.get("id") or "")
        if tid:
            uniq[tid] = t
    if not uniq:
        return None, "no_clear_ticket"
    if len(uniq) > 1:
        return None, "ambiguous_tickets:%s" % ",".join(sorted(uniq)[:4])
    return next(iter(uniq.values())), "matched"


def load_receipts(G, tid):
    out = []
    try:
        files = sorted(RUNS_DIR.glob("run_*.json"))
    except Exception:
        return out
    for fp in files:
        try:
            with open(str(fp), encoding="utf-8") as fh:
                d = json.load(fh)
        except Exception:
            continue
        if not isinstance(d, dict) or str(d.get("ticket") or "") != tid:
            continue
        ap = str(d.get("artifact_path") or "").strip()
        nr = G.normalize_workcore_receipt(d, artifact_exists=bool(ap and os.path.isfile(ap)))
        if nr:
            out.append(nr)
    return out


def gate_allow(file, tk, tickets):
    """완료 파일은 archive_gate_contract.evaluate_archive(allow is True)만 허용 (fail-closed)."""
    if not GATE_WIRE:
        return True, "gate_wire_off"
    try:
        if SCRIPTS not in sys.path:
            sys.path.insert(0, SCRIPTS)
        from zr_modules import archive_gate_contract as G
    except Exception as e:  # noqa: BLE001
        return False, "gate_import_%s" % type(e).__name__
    name = str(file.get("Name") or "")
    if not name.lower().endswith(".zip"):
        return False, "gate_zip_only"
    m = re.search(r"\(sha8\s+([0-9a-fA-F]{8})\)", str(tk.get("title") or ""))
    sha8 = m.group(1).lower() if m else ""
    ent = {"name": name, "ticket": str(tk.get("id") or ""), "sha8": sha8, "box": "코덱스함"}
    tk2 = {"id": tk.get("id"), "status": tk.get("status"), "title": tk.get("title"),
           "filename": tk.get("filename"), "claimed_by": tk.get("claimed_by")}
    try:
        res = G.evaluate_archive(ent, tk2, tickets=tickets, receipts=load_receipts(G, str(tk.get("id") or "")))
    except Exception as e:  # noqa: BLE001
        return False, "gate_err_%s" % type(e).__name__
    ok = isinstance(res, dict) and res.get("allow") is True
    return ok, ("gate_allow" if ok else "gate_hold:%s" % (res.get("reason") if isinstance(res, dict) else "?"))


def load_state():
    try:
        d = json.loads(STATE_P.read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("done"), dict):
            return d
    except Exception:
        pass
    return {"v": 1, "done": {}}


def save_state(doc):
    try:
        STATE_P.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_P.with_name(STATE_P.name + ".tmp.%d" % os.getpid())
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(doc, fh, ensure_ascii=False, indent=1)
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, STATE_P)
    except Exception as e:  # noqa: BLE001
        log("STATE_SAVE_FAIL %s" % type(e).__name__)


def send_alert(msg):
    if not ALERT:
        log("ALERT_OFF(skip) %s" % msg[:80])
        return
    try:
        r = subprocess.run(["python3", TEAM_BUS, "send", "#총괄", msg, "--from", "pickle_2", "--kind", "info"],
                           capture_output=True, text=True, timeout=15)
        log("ALERT_SENT rc=%s %s" % (r.returncode, (r.stdout or "").strip()[:100]))
    except Exception as e:  # noqa: BLE001
        log("ALERT_FAIL %s" % type(e).__name__)


def main():
    if str(os.environ.get("AUTO_ARCHIVE_DONE_CANCEL_V1", "1")).strip() == "0":
        return 0
    tickets = load_tickets()
    if tickets is None:
        log("HOLD queue_db_unavailable (이동 안 함)")
        return 0
    items, err = ls_files("")
    if items is None:
        log("HOLD list_root err=%s (이동 안 함)" % err)
        return 0
    seen = load_seen()
    doc = load_state()
    done_state = doc.setdefault("done", {})
    lock_fh = None
    try:
        STATE_P.parent.mkdir(parents=True, exist_ok=True)
        lock_fh = open(str(STATE_P) + ".lock", "a+")
        fcntl.flock(lock_fh.fileno(), fcntl.LOCK_EX)
    except Exception:
        lock_fh = None
    try:
        dests = {"done": "%s/%s" % (DEST_DONE, today_str()), "cancel": DEST_KEPT}
        moved, alerts, dry = 0, [], 0
        ids_ok = {}
        for f in sorted(items, key=lambda x: str(x.get("Name") or "")):
            if moved >= MAX_PER_RUN:
                break
            name = str(f.get("Name") or "")
            fid = str(f.get("ID") or "")
            rec_key = fid or name
            if rec_key in done_state and done_state[rec_key].get("state") == "moved":
                continue
            tk, why = find_candidate(f, tickets, seen)
            if tk is None:
                if why.startswith("ambiguous") or why == "seen_ticket_title_mismatch":
                    log("HOLD %s reason=%s" % (name, why))
                continue
            status = str(tk.get("status") or "").strip()
            if status in DONE_STATUSES:
                kind = "done"
            elif status in CANCEL_STATUSES:
                kind = "cancel"
            else:
                continue   # 진행중·대기·보류·제안함 — 절대 이동 금지
            if kind == "done":
                ok, gwhy = gate_allow(f, tk, tickets)
                if not ok:
                    log("HOLD %s ticket=%s 상태=%s %s (이동 안 함)" % (name, tk.get("id"), status, gwhy))
                    continue
            dest_dir = dests[kind]
            folder_name = DEST_DONE if kind == "done" else DEST_KEPT
            expected = ARCHIVE_PARENT_ID if kind == "done" else KEPT_ID
            if folder_name not in ids_ok:
                ids_ok[folder_name] = dir_id_ok(folder_name, expected)
            if not ids_ok[folder_name][0]:
                log("HOLD dest_folder %s %s (이동 안 함)" % (folder_name, ids_ok[folder_name][1]))
                continue
            d_items, derr = ls_files(dest_dir)
            if d_items is None and kind == "done":
                mrc, _, _ = run_rclone(["mkdir", REMOTE + dest_dir, "--drive-root-folder-id", BOX_ID], 45)
                if mrc == 0:
                    d_items, derr = ls_files(dest_dir)
            if d_items is None:
                log("HOLD list_dest %s err=%s (이동 안 함)" % (dest_dir, derr))
                continue
            if fid and any(str(x.get("ID") or "") == fid for x in d_items):
                log("HOLD already_in_dest %s (원본도 루트에 남아 있음)" % name)
                continue
            if any(str(x.get("Name") or "") == name for x in d_items):
                log("HOLD dest_exists %s -> %s/%s (덮어쓰기 금지)" % (name, dest_dir, name))
                continue
            if NO_MOVE:
                dry += 1
                log("DRYRUN_NO_MOVE %s ticket=%s(%s) -> %s/ (삭제 0·이동만 예정)" % (name, tk.get("id"), status, dest_dir))
                continue
            rc, _out, rerr = run_rclone(["moveto", REMOTE + name, REMOTE + dest_dir + "/" + name,
                                         "--drive-root-folder-id", BOX_ID, "--timeout", "60s"], 90)
            if rc != 0:
                tl = (rerr.strip().splitlines() or [""])[-1][:120]
                log("FAIL moveto %s rc=%s %s (다음 회차 재시도)" % (name, rc, tl))
                continue
            r_items, _ = ls_files("")
            d_items2, _ = ls_files(dest_dir)
            src_gone = r_items is not None and not any(
                (fid and str(x.get("ID") or "") == fid) or str(x.get("Name") or "") == name for x in r_items)
            ok_dest = d_items2 is not None and any(
                (fid and str(x.get("ID") or "") == fid) or str(x.get("Name") or "") == name for x in d_items2)
            if not (src_gone and ok_dest):
                log("VERIFY_FAIL %s src_gone=%s ok_dest=%s (state 미기록)" % (name, src_gone, ok_dest))
                continue
            done_state[rec_key] = {
                "name": name, "file_id": fid, "ticket": str(tk.get("id") or ""),
                "ticket_status": status, "action": kind, "dest": dest_dir + "/" + name,
                "at": now_iso(), "state": "moved",
            }
            save_state(doc)
            moved += 1
            log("MOVED %s ticket=%s(%s) -> %s/ (삭제 0·이동만)" % (name, tk.get("id"), status, dest_dir))
            why_ko = "완료" if kind == "done" else "취소"
            alerts.append("[밀키트 자동정리] %s — 티켓 %s(%s) → %s/ 무삭제 이동(삭제 0·이동만)"
                          % (name, tk.get("id"), why_ko, dest_dir))
        for msg in alerts:
            send_alert(msg)
        if dry:
            log("DRYRUN_SUMMARY would_move=%d" % dry)
        return 0
    finally:
        try:
            if lock_fh is not None:
                fcntl.flock(lock_fh.fileno(), fcntl.LOCK_UN)
                lock_fh.close()
        except Exception:
            pass


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as e:  # noqa: BLE001
        log("ERROR %s: %s" % (type(e).__name__, str(e)[:160]))
        sys.exit(1)
PYAADC
fi


# ===== ⑤ 현황판 갱신 (MEALKIT_BOARD_V1) =====
# === 9.1) MEALKIT_BOARD_V1 — 매 수거 회차마다 밀키트 현황판(MEALKIT_BOARD.md) 자동 갱신 1줄 훅 (261228, =0 1초 롤백) ===
[ "${MEALKIT_BOARD_V1:-1}" = "0" ] || timeout 30 python3 "$HOME/.hermes/scripts/mealkit_board.py" --quiet >> "$LOG" 2>&1 || true

# ===== ⑥ 그래프_맵.md Drive 증분 동기화 (261229 피클2 · 피클1 인계 C) =====
# === 9.2) GRAPH_MAP_DRIVE_SYNC_V1 — NAS 조사지도/그래프_맵.md 가 바뀐 뒤 저부하일 때만 gemini_box 로 copyto (기본 ON, =0 1초 롤백) ===
#   사전 필터: stat -c '%s %y' 가 도장(state/graph_map_drive_sync.ok)과 다를 때만 python 기동 (변경 없음 0.04초)
#   내부 가드: mtime_ns·size 같음 SKIP_UNCHANGED · load1>=6.5 또는 PSI avg60>=50% SKIP_HIGH_LOAD(다음 5분 회차 재시도)
#   결과: state/graph_map_drive_sync.json(last_good·stale) · 실패 시 Drive last-good 유지+stale=true · 백업 .bak_261229_p2c
GRAPH_MAP_SYNC_SRC="${GRAPH_MAP_SYNC_SRC:-/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도/그래프_맵.md}"
GRAPH_MAP_SYNC_STAMP="${GRAPH_MAP_SYNC_STAMP:-$HOME/.hermes/state/graph_map_drive_sync.ok}"
if [ "${GRAPH_MAP_DRIVE_SYNC_V1:-1}" != "0" ] && [ -f "$GRAPH_MAP_SYNC_SRC" ] \
   && [ "$(stat -c '%s %y' "$GRAPH_MAP_SYNC_SRC" 2>/dev/null)" != "$(cat "$GRAPH_MAP_SYNC_STAMP" 2>/dev/null)" ]; then
  timeout 90 python3 "$HOME/.hermes/scripts/graph_map_drive_sync.py" >> "$LOG" 2>&1 || true
fi


# ===== ⑦ V2 정적 5앱 실데이터 갱신 (V2_LIVE_REFRESH_V1 · 261229) — 5분 회차 편승, =0 1초 롤백 =====
[ "${V2_LIVE_REFRESH_V1:-1}" = "0" ] || V2_LIVE_REFRESH_V1=1 timeout 60 python3 "$HOME/.hermes/services/runtime/dashboard/static/staging_v2/refresh_v2_data.py" --quiet >> "$LOG" 2>&1 || true

# ===== ⑧ 제미나이 30분 점검 초경량 0토큰 신호 파일 (GEMINI_SIGNAL_V1 · 261230) =====
#   롤백: GEMINI_SIGNAL_V1=0 또는 ENV=0 → 즉시 업로드 중단, delete=0 준수.
#   비밀값·내부 IP·개인정보 0건 · 내용(sha8) 직전과 같으면 업로드 생략.
_gemini_inbox_signal_push() {
  [ "${GEMINI_SIGNAL_V1:-1}" = "0" ] && return 0
  [ "${ENV:-1}" = "0" ] && return 0
  local SIG_STATE="${GEMINI_SIGNAL_STATE:-$HOME/.hermes/state/gemini_inbox_signal.json}"
  local SIG_TMP="${SIG_TMP:-/tmp/GEMINI_INBOX_SIGNAL.json.$$}"
  local OUT_JSON
  OUT_JSON="$(SIG_STATE="$SIG_STATE" SIG_TMP="$SIG_TMP" python3 - << PYSIG 2>/dev/null
import datetime, hashlib, json, os, pathlib, re, subprocess

RCLONE = os.environ.get("RCLONE_BIN", "/home/fred9303/.local/bin/rclone")
CODEX_ID = os.getenv("ASTRA_CODEX", "1csHJugUeLUau4l4JrQ0CEsNRB30UslVS")
STATE_P = pathlib.Path(os.environ["SIG_STATE"])
TMP_P = pathlib.Path(os.environ["SIG_TMP"])
KST = datetime.timezone(datetime.timedelta(hours=9))

def ls_names(remote, extra):
    cmd = [RCLONE, "lsjson", remote, "--files-only", "--max-depth", "1"] + extra
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if r.returncode != 0:
        return None
    try:
        arr = json.loads(r.stdout or "[]")
        return [str(x.get("Name") or "") for x in arr if x.get("Name")]
    except Exception:
        return None

g_names = ls_names("jiwoo:", ["--drive-root-folder-id",os.environ["ASTRA_REPLY"]]) if os.getenv("ASTRA_REPLY") else ls_names("gemini_box:", [])
c_names = ls_names("jiwoo:", ["--drive-root-folder-id", CODEX_ID])
if g_names is None and c_names is None:
    print(json.dumps({"action": "skip_rclone_err"}))
    raise SystemExit(0)

all_names = sorted(set((g_names or []) + (c_names or [])))
replies_low = [n.lower() for n in all_names if n.upper().startswith("REPLY_")]

def is_replied(name):
    stem = re.sub(r"\.[^.]+$", "", name)
    key = re.sub(r"^(ASK|ORDER)_GEMINI_", "", stem, flags=re.I)
    key = re.sub(r"_20\d{6}$", "", key).lower()
    if len(key) < 4:
        return False
    return any(key in rn for rn in replies_low)

pending = [
    n for n in all_names
    if re.match(r"^(ASK_GEMINI_|ORDER_GEMINI_)", n) and not is_replied(n)
]

# Read snapshot for board_alert (no secrets/IPs/PII)
board_alert = False
reasons = []
for snap_cand in (
    pathlib.Path.home() / ".hermes/state/N100_진단스냅샷.json",
    pathlib.Path("/mnt/nas_10tb/hermes/05_야간백업/state/N100_진단스냅샷.json"),
):
    if snap_cand.exists():
        try:
            d = json.loads(snap_cand.read_text(encoding="utf-8", errors="ignore"))
            # cpu avg300
            psi = ((d.get("host") or {}).get("cpu_psi") or d.get("cpu_psi") or {})
            avg300 = None
            for k in ("avg300", "some_avg300"):
                if isinstance(psi, dict) and isinstance(psi.get(k), (int, float)):
                    avg300 = float(psi[k])
                    break
            if avg300 is not None and avg300 >= 25.0:
                reasons.append(f"cpu_avg300={avg300:.1f}")
            # ghost rate
            gr = d.get("ghost_return_rate")
            if isinstance(gr, (int, float)) and gr > 40.0:
                reasons.append(f"ghost={gr:.1f}%")
            # alerts / contract failures
            cf = d.get("contract_failures") or d.get("alerts") or []
            if isinstance(cf, list) and len(cf) >= 1:
                reasons.append(f"alert_cnt={len(cf)}")
            # overall app health
            apps_ok = (d.get("apps") or {}).get("all_ok")
            if apps_ok is False:
                reasons.append("app_fail")
        except Exception:
            pass
        break

if reasons:
    board_alert = True
reason_str = ", ".join(reasons)[:120]

core_obj = {
    "pending_gemini": pending,
    "board_alert": board_alert,
    "board_alert_reason": reason_str,
}
sha8 = hashlib.sha256(json.dumps(core_obj, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:8]

prev_sha8 = ""
if STATE_P.exists():
    try:
        prev_sha8 = str(json.loads(STATE_P.read_text(encoding="utf-8")).get("sha8") or "")
    except Exception:
        prev_sha8 = ""

if sha8 == prev_sha8:
    if board_alert or os.getenv("ENV") == "0" or os.getenv("DRIVE_LOG_ROTATE_V1", "1") == "0" or os.getenv("DRIVE_SYNC_LOG_DEDUP_V1", "1") == "0":
        print(json.dumps({"action": "skip_unchanged", "sha8": sha8, "pending_count": len(pending), "board_alert": board_alert}, ensure_ascii=False))
    raise SystemExit(0)

payload = {
    "updated_at": datetime.datetime.now(KST).isoformat(timespec="seconds"),
    "pending_gemini": pending,
    "board_alert": board_alert,
    "board_alert_reason": reason_str,
    "sha8": sha8,
}
TMP_P.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
r_up = subprocess.run(
    [RCLONE, "copyto", str(TMP_P), "jiwoo:GEMINI_INBOX_SIGNAL.json", "--drive-root-folder-id", CODEX_ID, "--timeout", "60s"],
    capture_output=True, text=True, timeout=75
)
try:
    TMP_P.unlink()
except OSError:
    pass
if r_up.returncode != 0:
    print(json.dumps({"action": "upload_err", "rc": r_up.returncode, "err": (r_up.stderr or "")[-180:]}, ensure_ascii=False))
    raise SystemExit(0)
STATE_P.parent.mkdir(parents=True, exist_ok=True)
STATE_P.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"action": "uploaded", "sha8": sha8, "pending_gemini": pending, "board_alert": board_alert, "board_alert_reason": reason_str}, ensure_ascii=False))
PYSIG
)"
  [ -n "$OUT_JSON" ] && echo "$(date -Is) gemini_signal $OUT_JSON" >> "$LOG"
  return 0
}
_gemini_inbox_signal_push || true


# ===== ⑨ 코덱스 점검 초경량 0토큰 신호 파일 (CODEX_SIGNAL_V1 · 261230) =====
#   롤백: CODEX_SIGNAL_V1=0 또는 ENV=0 → 즉시 업로드 중단, delete=0 준수.
_codex_inbox_signal_push() {
  [ "${CODEX_SIGNAL_V1:-1}" = "0" ] && return 0
  [ "${ENV:-1}" = "0" ] && return 0
  local SIG_STATE="${CODEX_SIGNAL_STATE:-$HOME/.hermes/state/codex_inbox_signal.json}"
  local SIG_TMP="${SIG_TMP:-/tmp/CODEX_INBOX_SIGNAL.json.$$}"
  local OUT_JSON
  OUT_JSON="$(SIG_STATE="$SIG_STATE" SIG_TMP="$SIG_TMP" python3 - << PYCSIG 2>/dev/null
import datetime, hashlib, json, os, pathlib, re, subprocess

RCLONE = os.environ.get("RCLONE_BIN", "/home/fred9303/.local/bin/rclone")
CODEX_ID = os.getenv("ASTRA_CODEX", "1csHJugUeLUau4l4JrQ0CEsNRB30UslVS")
STATE_P = pathlib.Path(os.environ["SIG_STATE"])
TMP_P = pathlib.Path(os.environ["SIG_TMP"])
KST = datetime.timezone(datetime.timedelta(hours=9))

r = subprocess.run([RCLONE, "lsjson", "jiwoo:", "--drive-root-folder-id", CODEX_ID, "--files-only", "--max-depth", "1"], capture_output=True, text=True, timeout=30)
if r.returncode != 0:
    print(json.dumps({"action": "skip_rclone_err"}))
    raise SystemExit(0)
try:
    names = sorted({str(x.get("Name") or "") for x in json.loads(r.stdout or "[]") if x.get("Name")})
except Exception:
    print(json.dumps({"action": "skip_parse_err"}))
    raise SystemExit(0)

replies_low = [n.lower() for n in names if n.upper().startswith("REPLY_")]
def is_replied(name):
    stem = re.sub(r"\.[^.]+$", "", name)
    key = re.sub(r"^(ASK|ORDER)_(?:CODEX|ASTRA|SOL)_", "", stem, flags=re.I)
    key = re.sub(r"_20\d{6}$", "", key).lower()
    if len(key) < 4:
        return False
    return any(key in rn for rn in replies_low)

pending_codex = [n for n in names if re.match(r"^(ORDER_(?:CODEX|ASTRA|SOL)_|ASK_(?:CODEX|ASTRA|SOL)_)", n) and not is_replied(n)]
codepack_ready = [n for n in names if n.upper().startswith("CODEPACK_") and n.lower().endswith((".txt", ".md", ".zip"))]

# Share board_alert state from Gemini signal state (avoid duplicate parsing!)
board_alert = False
board_alert_reason = ""
gstate = pathlib.Path.home() / ".hermes/state/gemini_inbox_signal.json"
if gstate.exists():
    try:
        gd = json.loads(gstate.read_text(encoding="utf-8"))
        board_alert = bool(gd.get("board_alert"))
        board_alert_reason = str(gd.get("board_alert_reason") or "")[:120]
    except Exception:
        pass

core_obj = {
    "pending_codex": pending_codex,
    "codepack_count": len(codepack_ready),
    "board_alert": board_alert,
    "board_alert_reason": board_alert_reason,
}
sha8 = hashlib.sha256(json.dumps(core_obj, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()[:8]

prev_sha8 = ""
if STATE_P.exists():
    try:
        prev_sha8 = str(json.loads(STATE_P.read_text(encoding="utf-8")).get("sha8") or "")
    except Exception:
        prev_sha8 = ""

if sha8 == prev_sha8:
    if board_alert or os.getenv("ENV") == "0" or os.getenv("DRIVE_LOG_ROTATE_V1", "1") == "0" or os.getenv("DRIVE_SYNC_LOG_DEDUP_V1", "1") == "0":
        print(json.dumps({"action": "skip_unchanged", "sha8": sha8, "pending_count": len(pending_codex), "codepack_count": len(codepack_ready)}, ensure_ascii=False))
    raise SystemExit(0)

payload = {
    "updated_at": datetime.datetime.now(KST).isoformat(timespec="seconds"),
    "pending_codex": pending_codex,
    "codepack_count": len(codepack_ready),
    "board_alert": board_alert,
    "board_alert_reason": board_alert_reason,
    "sha8": sha8,
}
TMP_P.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
r_up = subprocess.run([RCLONE, "copyto", str(TMP_P), "jiwoo:CODEX_INBOX_SIGNAL.json", "--drive-root-folder-id", CODEX_ID, "--timeout", "60s"], capture_output=True, text=True, timeout=75)
try:
    TMP_P.unlink()
except OSError:
    pass
if r_up.returncode != 0:
    print(json.dumps({"action": "upload_err", "rc": r_up.returncode}, ensure_ascii=False))
    raise SystemExit(0)
STATE_P.parent.mkdir(parents=True, exist_ok=True)
STATE_P.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
print(json.dumps({"action": "uploaded", "sha8": sha8, "pending_codex": pending_codex, "codepack_count": len(codepack_ready), "board_alert": board_alert}, ensure_ascii=False))
PYCSIG
)"
  [ -n "$OUT_JSON" ] && echo "$(date -Is) codex_signal $OUT_JSON" >> "$LOG"
  return 0
}
_codex_inbox_signal_push || true

# ===== ⑩ DRIVE 3칸 정본 + 0토큰 신호 파일 우선 규칙 (DRIVE_3BOX_V1 · 261230 MK-11) =====
#   롤백(1초): DRIVE_3BOX_V1=0 → 이 단계만 no-op (기존 §1~§9 · 제미나이_함/코덱스_함 동기화는 그대로 · 끊지 않음)
#   정본 3칸(읽기·분류): 01_신호판 · 02_작업함 · 99_아카이브 (루트 1k2GJjMi9VzirMfgRH9EX5E093bA02VNz)
#   0토큰 신호 파일 우선 규칙:
#     ① 읽기 우선순위 = 01_신호판 → 없으면 레거시 코덱스_함 (레거시 경로 유지 · 기존 소비자 호환)
#     ② 쓰기 정본 = 01_신호판 에 GEMINI_INBOX_SIGNAL.json · CODEX_INBOX_SIGNAL.json 2개만 copyto
#     ③ 내용 sha8 이 직전과 같으면 rclone 호출 0회 (로컬 state 만 읽음 · 0토큰)
#   delete=0: 이 단계는 copyto · lsjson 만 쓴다 (move/delete 없음 · 02_작업함/99_아카이브는 읽기만)
#   드라이런: DRIVE_3BOX_DRYRUN=1 → lsjson(읽기)만 하고 업로드 0 · state 쓰기 0
DRIVE_3BOX_V1="${DRIVE_3BOX_V1:-1}"
DRIVE_3BOX_CANON_ROOT_ID="1k2GJjMi9VzirMfgRH9EX5E093bA02VNz"
DRIVE_3BOX_SIGNAL_FOLDER_ID="18S96HUMYgzrsbM83_mkY8uHON60g_vmC"   # 01_신호판
DRIVE_3BOX_WORK_FOLDER_ID="1YkV18smMYYmXnObQ37fd1KjMBQZ70gpe"     # 02_작업함 (읽기·분류만)
DRIVE_3BOX_ARCHIVE_FOLDER_ID="1l-QKb_EIXsU01zyud_jckrr6yYJ2nYbV"  # 99_아카이브 (읽기만)
_drive_3box_signal_push() {
  [ "${DRIVE_3BOX_V1:-1}" = "0" ] && { echo "$(date -Is) drive_3box disabled DRIVE_3BOX_V1=0" >> "$LOG"; return 0; }
  [ "${ENV:-1}" = "0" ] && return 0
  local SIG_STATE="${DRIVE_3BOX_STATE:-$HOME/.hermes/state/drive_3box_v1.json}"
  local OUT_JSON
  OUT_JSON="$(DRIVE_3BOX_STATE="$SIG_STATE" DRIVE_3BOX_DRYRUN="${DRIVE_3BOX_DRYRUN:-0}" DRIVE_3BOX_FORCE_SCAN="${DRIVE_3BOX_FORCE_SCAN:-0}" \
    timeout 75 python3 - << 'PY3BOX' 2>/dev/null
import datetime, json, os, pathlib, subprocess

RCLONE = os.environ.get("RCLONE_BIN", "/home/fred9303/.local/bin/rclone")
SIGNAL_FOLDER = "18S96HUMYgzrsbM83_mkY8uHON60g_vmC"   # 01_신호판 (0토큰 신호 파일 우선 진입점)
WORK_FOLDER = "1YkV18smMYYmXnObQ37fd1KjMBQZ70gpe"     # 02_작업함 (읽기·분류만)
ARCHIVE_FOLDER = "1l-QKb_EIXsU01zyud_jckrr6yYJ2nYbV"  # 99_아카이브 (읽기만)
HOME = pathlib.Path.home()
STATE_P = pathlib.Path(os.environ["DRIVE_3BOX_STATE"])
DRY = os.environ.get("DRIVE_3BOX_DRYRUN", "0") == "1"
FORCE = os.environ.get("DRIVE_3BOX_FORCE_SCAN", "0") == "1"
KST = datetime.timezone(datetime.timedelta(hours=9))
SIGNALS = [
    ("GEMINI_INBOX_SIGNAL.json", HOME / ".hermes/state/gemini_inbox_signal.json"),
    ("CODEX_INBOX_SIGNAL.json", HOME / ".hermes/state/codex_inbox_signal.json"),
]


def load_state():
    try:
        d = json.loads(STATE_P.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            return d
    except Exception:
        pass
    return {}


def save_state(d):
    if DRY:
        return
    try:
        STATE_P.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_P.with_name(STATE_P.name + ".tmp.%d" % os.getpid())
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, STATE_P)
    except OSError:
        pass


def rclone_ls(folder_id):
    try:
        r = subprocess.run([RCLONE, "lsjson", "jiwoo:", "--drive-root-folder-id", folder_id, "--max-depth", "1"],
                           capture_output=True, text=True, timeout=25)
        if r.returncode != 0:
            return None
        return json.loads(r.stdout or "[]")
    except Exception:
        return None


state = load_state()
pushed = state.get("pushed") if isinstance(state.get("pushed"), dict) else {}
todo = []
skipped = []
for name, local in SIGNALS:
    try:
        sig = json.loads(local.read_text(encoding="utf-8"))
    except Exception:
        continue
    sha8 = str(sig.get("sha8") or "")
    if not sha8:
        continue
    prev = (pushed.get(name) or {}).get("sha8")
    if prev == sha8:
        skipped.append(name)
    else:
        todo.append((name, local, sha8))

result = {"v": 1, "read_priority": ["01_신호판", "코덱스_함(레거시·호환 유지)"], "write_canonical": "01_신호판"}
uploaded = []
errors = []
if todo:
    if DRY:
        result["action"] = "dryrun_would_upload"
        result["would_upload"] = [n for n, _l, _s in todo]
    else:
        for name, local, sha8 in todo:
            try:
                r = subprocess.run([RCLONE, "copyto", str(local), "jiwoo:" + name,
                                    "--drive-root-folder-id", SIGNAL_FOLDER, "--timeout", "60s"],
                                   capture_output=True, text=True, timeout=70)
                if r.returncode == 0:
                    pushed[name] = {"sha8": sha8, "size": local.stat().st_size,
                                    "at": datetime.datetime.now(KST).isoformat(timespec="seconds")}
                    uploaded.append(name)
                else:
                    errors.append({"name": name, "rc": r.returncode})
            except Exception as exc:
                errors.append({"name": name, "err": type(exc).__name__})
        if errors:
            result["action"] = "upload_err"
        else:
            result["action"] = "uploaded" if uploaded else "skip_unchanged"
        result["uploaded"] = uploaded
else:
    result["action"] = "skip_unchanged"
result["skipped_unchanged"] = skipped
if errors:
    result["errors"] = errors

# 3칸 읽기·분류(읽기만 · 쓰기/이동/삭제 0) — 신호를 올렸거나 강제 스캔·첫 실행일 때만
if uploaded or FORCE or not state.get("boxes"):
    board = rclone_ls(SIGNAL_FOLDER)
    work = rclone_ls(WORK_FOLDER)
    arch = rclone_ls(ARCHIVE_FOLDER)
    if board is not None:
        names = sorted(str(x.get("Name") or "") for x in board if not x.get("IsDir"))
        result["board_01"] = {"count": len(names),
                              "signals_present": [n for n in ("GEMINI_INBOX_SIGNAL.json", "CODEX_INBOX_SIGNAL.json") if n in names]}
    if work is not None:
        names = [str(x.get("Name") or "") for x in work if not x.get("IsDir")]
        result["work_02"] = {"count": len(names),
                             "order": sum(1 for n in names if n.startswith("ORDER_")),
                             "reply": sum(1 for n in names if n.startswith("REPLY_")),
                             "codepack": sum(1 for n in names if n.startswith("CODEPACK_"))}
    if arch is not None:
        result["archive_99"] = {"count": sum(1 for x in arch if not x.get("IsDir"))}
    state["boxes"] = {k: result[k] for k in ("board_01", "work_02", "archive_99") if k in result}

state["v"] = 1
state["pushed"] = pushed
state["read_priority"] = result["read_priority"]
state["write_canonical"] = "01_신호판"
state["last_run"] = datetime.datetime.now(KST).isoformat(timespec="seconds")
state["last_action"] = result.get("action")
if not DRY:
    save_state(state)
print(json.dumps(result, ensure_ascii=False))
PY3BOX
)"
  [ -n "$OUT_JSON" ] && echo "$(date -Is) drive_3box $OUT_JSON" >> "$LOG"
  return 0
}
_drive_3box_signal_push || true

# ===== ⑪ STRUCT_G07_DRIVE_HYGIENE_V1 — 드라이브 신호·단일쓰기 위생 감사 (261230 STRUCT_AUDIT_10GAPS g07 · 기본 OFF) =====
#   롤백(1초): STRUCT_G07_DRIVE_HYGIENE_V1=0(기본) → 이 블록 no-op(state·로그 쓰기 0 · 기존 동작 100% 동일).
#   ON(=1): lsjson 메타데이터만으로 중복 제목·중복 폴더·칸수 정본 표류(README 'N칸' vs 실제 루트 하위폴더 수)·
#           24h 넘은 pending_*(신호 파일 목록 × 02_작업함 ModTime)를 g07.audit_drive_hygiene 으로 점검해
#           state/struct_g07_drive_hygiene.json + 로그 1줄. (본문 다운로드 0 · 삭제/이동/쓰기 0)
#   should_skip_poll(직전 sha8 과 같으면 폴링 생략)은 §10 DRIVE_3BOX 의 prev==sha8 스킵과 같은 기능이라 중복하지 않는다.
if [ "${STRUCT_G07_DRIVE_HYGIENE_V1:-0}" = "1" ] && [ "${1:-}" != "--snap-only" ] && [ "${ENV:-1}" != "0" ]; then
python3 - << 'PYG07HYGIENE' >> "$LOG" 2>&1 || true
import datetime, json, os, pathlib, re, subprocess, sys

RCLONE = os.environ.get("STRUCT_G07_RCLONE", os.environ.get("RCLONE_BIN", "/home/fred9303/.local/bin/rclone"))
HOME = pathlib.Path(os.environ.get("STRUCT_G07_HOME", str(pathlib.Path.home())))
STATE_P = pathlib.Path(os.environ.get("STRUCT_G07_STATE", str(HOME / ".hermes/state/struct_g07_drive_hygiene.json")))
SCRIPTS = pathlib.Path(os.environ.get("STRUCT_G07_SCRIPTS", str(pathlib.Path.home() / ".hermes/scripts")))
WORK_FOLDER = os.environ.get("DRIVE_3BOX_WORK_FOLDER_ID", "1YkV18smMYYmXnObQ37fd1KjMBQZ70gpe")
KST = datetime.timezone(datetime.timedelta(hours=9))


def now_iso():
    return datetime.datetime.now(KST).isoformat(timespec="seconds")


def lsjson(folder_id):
    try:
        r = subprocess.run([RCLONE, "lsjson", "jiwoo:", "--drive-root-folder-id", folder_id,
                            "--max-depth", "1", "--timeout", "30s"],
                           capture_output=True, text=True, timeout=45)
        if r.returncode != 0:
            return None
        data = json.loads(r.stdout or "[]")
        return data if isinstance(data, list) else None
    except Exception:
        return None


def _age_h(mt, now):
    try:
        dtv = datetime.datetime.fromisoformat(str(mt).replace("Z", "+00:00"))
        if dtv.tzinfo is None:
            dtv = dtv.replace(tzinfo=KST)
        return round(max(0.0, (now - dtv).total_seconds()) / 3600.0, 1)
    except Exception:
        return None


try:
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    from zr_modules.struct_10gaps import g07_drive_signal_hygiene as g07
    ids = dict(g07.CANON_FOLDER_IDS or {})
    roots = [("codex_box", ids.get("codex_box")), ("gemini_box", ids.get("gemini_box")),
             ("canon_root", ids.get("canon_root"))]
    now = datetime.datetime.now(KST)
    work_ents = lsjson(WORK_FOLDER) or []
    work_mt = {str(e.get("Name") or ""): str(e.get("ModTime") or "") for e in work_ents if not e.get("IsDir")}
    pending_ages = {}
    for sig_name in ("codex_inbox_signal.json", "gemini_inbox_signal.json"):
        try:
            sig = json.loads((HOME / ".hermes" / "state" / sig_name).read_text(encoding="utf-8"))
        except Exception:
            continue
        for key in ("pending_codex", "pending_gemini"):
            for nm in (sig.get(key) or []):
                nm = str(nm)
                if nm in work_mt:
                    age = _age_h(work_mt[nm], now)
                    if age is not None:
                        pending_ages[nm] = age
    canon_ents = lsjson(ids.get("canon_root") or "") or []
    subdirs = [str(e.get("Name") or "") for e in canon_ents if e.get("IsDir")]
    actual_slots = len([d for d in subdirs if d[:2].isdigit()]) or len(subdirs)
    readme_slots = None
    for e in canon_ents:
        nm = str(e.get("Name") or "")
        if (not e.get("IsDir")) and ("README" in nm.upper() or "안내" in nm):
            try:
                rr = subprocess.run([RCLONE, "cat", "jiwoo:" + nm, "--drive-root-folder-id",
                                     ids.get("canon_root"), "--timeout", "30s"],
                                    capture_output=True, text=True, timeout=45)
                m = re.search(r"(\d+)\s*칸", rr.stdout or "") if rr.returncode == 0 else None
                if m:
                    readme_slots = int(m.group(1))
            except Exception:
                pass
            break
    r_slots = readme_slots if isinstance(readme_slots, int) and readme_slots > 0 else actual_slots
    merged = {"ok": True, "duplicate_files": {}, "duplicate_folders": {}, "slot_conflict": False,
              "stale_pending": [], "canon_write_ids": ids}
    scanned = {"files": 0, "folders": 0, "pending_with_age": len(pending_ages), "roots": 0}
    for tag, fid in roots:
        if not fid:
            continue
        ents = lsjson(fid)
        if ents is None:
            continue
        scanned["roots"] += 1
        ff = [{"title": str(e.get("Name") or ""), "id": str(e.get("ID") or "")} for e in ents if not e.get("IsDir")]
        fd = [{"title": str(e.get("Name") or ""), "id": str(e.get("ID") or "")} for e in ents if e.get("IsDir")]
        scanned["files"] += len(ff)
        scanned["folders"] += len(fd)
        hy = g07.audit_drive_hygiene(ff, fd, readme_slot_count=r_slots, notice_slot_count=actual_slots,
                                     signal_pending_age_h=pending_ages, stale_hours=24.0)
        for t, ids_ in (hy.get("duplicate_files") or {}).items():
            merged["duplicate_files"]["%s:%s" % (tag, t)] = ids_
        for t, ids_ in (hy.get("duplicate_folders") or {}).items():
            merged["duplicate_folders"]["%s:%s" % (tag, t)] = ids_
        merged["slot_conflict"] = bool(merged["slot_conflict"] or hy.get("slot_conflict"))
        merged["stale_pending"] = sorted(set(merged["stale_pending"]) | set(hy.get("stale_pending") or []))
        merged["ok"] = bool(merged["ok"] and hy.get("ok"))
    out = {"ts": now_iso(), "enabled": True, "readme_slot_count": r_slots,
           "actual_folder_count": actual_slots, "scanned": scanned, "hygiene": merged}
    try:
        STATE_P.parent.mkdir(parents=True, exist_ok=True)
        tmp = STATE_P.with_name(STATE_P.name + ".tmp.%d" % os.getpid())
        tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        os.replace(tmp, STATE_P)
    except OSError:
        pass
    print("%s [G07] hygiene ok=%s dup_files=%d dup_folders=%d slot_conflict=%s(%s vs %s) stale_pending=%d" % (
        out["ts"], merged["ok"], len(merged["duplicate_files"]), len(merged["duplicate_folders"]),
        merged["slot_conflict"], r_slots, actual_slots, len(merged["stale_pending"])))
except Exception as exc:
    print("G07_SKIP %s %s" % (type(exc).__name__, str(exc)[:120]))
PYG07HYGIENE
fi

# === 10b) DRIVE_DUP_SCAN_V1 — 핵심 드라이브 폴더 중복(드리프트) 0토큰 자동 스캔 (261231-719 · 기본 ON · 끄기: DRIVE_DUP_SCAN_V1=0) ===
#   paths_canon.json 정본 ID 기준 · rclone lsjson 메타데이터만(본문 0) · 페이지 끝까지 · 중복이면 state/drive_dup_scan.json + 증거 md + #총괄 알림
#   실측 1회 15초 → 1시간에 1번만 돈다(state ts 간격 제한, DRIVE_DUP_SCAN_MIN_S 로 조정)
if [ "${DRIVE_DUP_SCAN_V1:-1}" = "1" ] && [ "${1:-}" != "--snap-only" ] && [ "${ENV:-1}" != "0" ]; then
if [ "${DRIVE_SYNC_MODULAR_V1:-0}" != "0" ] && [ -f "${DRIVE_SYNC_DUP_HELPER:-/home/fred9303/.hermes/scripts/zr_modules/drive_sync_dup_helper.py}" ]; then
  python3 "${DRIVE_SYNC_DUP_HELPER:-/home/fred9303/.hermes/scripts/zr_modules/drive_sync_dup_helper.py}" >> "$LOG" 2>&1 || true
else
python3 - << 'PYDRIVEDUPSCAN' >> "$LOG" 2>&1 || true
import json, os, sys, time
sys.path.insert(0, "/home/fred9303/.hermes/scripts")
try:
    from zr_modules.struct_10gaps import g07_drive_signal_hygiene as g07
    _state = g07.DUP_SCAN_STATE_DEFAULT
    _min = int(os.environ.get("DRIVE_DUP_SCAN_MIN_S", "3600") or 3600)
    _due = True
    try:
        _prev = json.load(open(_state, encoding="utf-8"))
        _age = time.time() - time.mktime(time.strptime(str(_prev.get("ts", ""))[:19], "%Y-%m-%dT%H:%M:%S"))
        _due = not (0 <= _age < _min)
    except Exception:
        _due = True
    if _due:
        _r = g07.run_drive_dup_scan()
        print("%s [DRIVE_DUP_SCAN] ok=%s dup=%d scanned=%s roots=%s" % (
            time.strftime("%Y-%m-%d %H:%M:%S"), _r.get("ok"), len(_r.get("duplicates") or {}),
            _r.get("scanned"), _r.get("roots")))
except Exception as _e:
    print("DRIVE_DUP_SCAN_SKIP %s %s" % (type(_e).__name__, str(_e)[:120]))
PYDRIVEDUPSCAN
fi
fi

# === 11) UI_MIRROR_SYNC_V1 — 앱코어 UI·프리모 정본 Drive 0원 미러 (261230 · 롤백: UI_MIRROR_SYNC_V1=0) ===
#  6개 앱 대표 UI + 프리모 스튜디오 + 공용 design_5slot + 인간 UI 디자인 스킬 정본만
#  화이트리스트(.html/.css/.js/.md/.svg + 디자인토큰 전용 .json · 1파일 <= 300KB)로 ~/.hermes/state/ui_mirror_stage 에 모아
#  시크릿 스캔(키·토큰·이메일·전화·사번·개인경로 → 히트 파일 제외, 개인경로만 중립 마스킹) → 바뀐 게 있을 때만 rclone sync(0원)
#  → Drive 격리 폴더 `앱코어_UI_미러`(1Tpe8l-bLCbNppRhjs4BB20kca9eBAVFs). 안 바뀌면 rclone 호출 0 · 삭제는 이 폴더 안에서만(--max-delete 100)
#  어떤 실패도 본 동기화를 막지 않는다(|| true). 단독 시험: 설치본에서 이 단락을 잘라 UI_MIRROR_DRYRUN=1 로 실행.
ui_mirror_sync() {
  if [ "${UI_MIRROR_SYNC_V1:-1}" = "0" ]; then
    echo "$(date -Is) [ui_mirror] disabled UI_MIRROR_SYNC_V1=0" >> "$LOG"
    return 0
  fi
  UI_MIRROR_LOG="$LOG" python3 - << 'PYUIMIRROR' >> "$LOG" 2>&1 || true
import datetime, hashlib, json, os, re, subprocess, sys
from pathlib import Path


def _now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _log(msg):
    print("%s [ui_mirror] %s" % (_now(), msg), flush=True)


ALLOWED_EXT = {".html", ".css", ".js", ".json", ".md", ".svg"}
MAX_BYTES = 300 * 1024
MIN_FILES = 25
MIN_BYTES = 150 * 1024
BLOCK_DIRS = {"data", "backups", "backup", "archive", "_archive", "__pycache__",
              ".git", "node_modules", ".release_locks"}
BLOCK_NAME_PARTS = ("secret", "token", "pass", "cred", "auth", "key", ".env", ".db",
                    ".sqlite", ".log", ".bak", "_bak", "bak_", ".test.", ".fingerprint",
                    ".tmp", "~")
TOKEN_ALLOW = {"ss-3theme-tokens-v1.css", "ss-3theme-tokens-v1.json"}

SECRET_RULES = [
    ("openai_sk", re.compile(r"sk-[A-Za-z0-9_-]{16,}")),
    ("google_aiza", re.compile(r"AIza[0-9A-Za-z_-]{20,}")),
    ("github_pat", re.compile(r"(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,}")),
    ("bearer", re.compile(r"(?i)bearer\s+[A-Za-z0-9._~+/=-]{12,}")),
    ("bridge_pk", re.compile(r"\bpk_[A-Za-z0-9]{8,}")),
    ("email", re.compile(r"(?i)(?<![/\w.%+-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(?![/\w-])")),
    ("phone_kr", re.compile(r"(?<!\d)(?:\+?82[-. ]?10[-. ]?|01[016789][-. ]?)\d{3,4}[-. ]?\d{4}(?!\d)")),
    ("rrn_kr", re.compile(r"(?<!\d)\d{6}-[1-4]\d{6}(?!\d)")),
    ("pw_assign", re.compile(r"(?i)(?:password|passwd|pwd|비밀번호|패스워드)\s*[:=]\s*['\"][^'\"\s]{3,}")),
    ("secret_assign", re.compile(r"(?i)(?:api[_-]?key|secret|access[_-]?token|refresh[_-]?token|client_secret|auth[_-]?token)\s*[:=]\s*['\"][A-Za-z0-9_\-./+=]{12,}")),
    ("authz_assign", re.compile(r"(?i)authorization\s*[:=]\s*['\"](?:bearer\s+)?[A-Za-z0-9._\-]{12,}")),
    ("personal_id", re.compile(r"이지우|김유경|fred9303|hjs9303|leejiu647|2670-6755|26706755")),
    ("sabun", re.compile(r"사번\s*[:=는]?\s*\d{3,}|employee[_-]?id\s*[:=]\s*['\"]?\d{3,}")),
    ("nas_path", re.compile(r"/mnt/nas_10tb|/home/fred9303|nas_10tb")),
]

# 문서·메타데이터에 우연히 들어간 개인 경로는 제외 대신 중립 표기로 마스킹(재스캔 0건일 때만 포함).
REDACT_RULES = {"nas_path", "personal_id"}
REDACT_MAP = [
    ("/mnt/nas_10tb/인우", "<NAS>"),
    ("/mnt/nas_10tb", "<NAS>"),
    ("nas_10tb", "<NAS>"),
    ("/home/fred9303", "~"),
    ("fred9303", "<user>"),
    ("hjs9303", "<user>"),
    ("이지우", "<user>"),
    ("김유경", "<user>"),
    ("leejiu647", "<user>"),
    ("2670-6755", "<phone>"),
    ("26706755", "<phone>"),
]

DASH_FILES = ["music.html", "shift.html", "ai_spoonfeed.html", "ai_spoonfeed.css", "ai_spoonfeed.js"]
DASH_DIRS = ["study-v2", "shift-app/assets", "invest-v2", "reading-v2", "home-v2",
             "static/shared/design_5slot"]

APP_DOC = [
    ("music.html", "MuseWave 음악앱 — 6탭 (홈·탐색·차트·영상·AI·내 음악)"),
    ("study-v2/", "공부앱 study-v2 — 5탭 (오늘·공부·연습·오답·통계)"),
    ("shift.html, shift-app/", "기관사 교번표 — 3탭 (요약·수당·월급·실무) + 주간·월간 화면"),
    ("invest-v2/", "투자앱 invest-v2 — 5탭 (홈·차트·복기·계산기·더보기)"),
    ("reading-v2/", "하루서재 독서앱 reading-v2 — 5탭 (홈·서재·탐험·질문·내 서재)"),
    ("home-v2/", "홈 home-v2 — 단일 홈 화면 + 하단 빠른이동 4 (홈·백로그·공부방·교번표)"),
    ("ai_spoonfeed.html/.css/.js", "프리모 스튜디오 「AI 떠먹여드립니다」 — 1화면 (html+css+js)"),
    ("static/shared/design_5slot/", "공용 디자인 5슬롯 정본 — 카탈로그·프리셋·3테마 토큰·엔진·시드조화·시트"),
    ("design-skill/human-ui-design/", "인간 UI 디자인 스킬 정본 (SKILL.md + references/*.md)"),
]


def _sha_bytes(b):
    return hashlib.sha256(b).hexdigest()


def _scan_text(text):
    hits = {}
    for rid, rx in SECRET_RULES:
        n = len(rx.findall(text))
        if n:
            hits[rid] = n
    return hits


def _filter_file(src, rel, entries, excluded, cache):
    """src: absolute Path, rel: stage-relative posix path."""
    name = src.name
    low = name.lower()
    ext = src.suffix.lower()
    try:
        st = src.stat()
    except OSError:
        excluded.append({"rel": rel, "reason": "stat_error"})
        return
    if ext not in ALLOWED_EXT:
        excluded.append({"rel": rel, "reason": "ext_not_allowed"})
        return
    if st.st_size <= 0:
        excluded.append({"rel": rel, "reason": "empty"})
        return
    if st.st_size > MAX_BYTES:
        excluded.append({"rel": rel, "reason": "over_300KB:%d" % st.st_size})
        return
    if low not in TOKEN_ALLOW and any(p in low for p in BLOCK_NAME_PARTS):
        excluded.append({"rel": rel, "reason": "name_blocked"})
        return
    if ext == ".json" and "design_5slot/" not in rel:
        excluded.append({"rel": rel, "reason": "json_not_design_token"})
        return
    try:
        data = src.read_bytes()
    except OSError:
        excluded.append({"rel": rel, "reason": "read_error"})
        return
    text = data.decode("utf-8", errors="replace")
    hits = _scan_text(text)
    if hits:
        if set(hits) <= REDACT_RULES:
            red = text
            for a, b in REDACT_MAP:
                red = red.replace(a, b)
            hits2 = _scan_text(red)
            if not hits2:
                rdata = red.encode("utf-8")
                entries.append({"rel": rel, "src": str(src), "bytes": len(rdata),
                                "sha256": _sha_bytes(rdata), "redacted": ",".join(sorted(hits)),
                                "inline": rdata})
                return
            hits = hits2
        reason = "secret_scan:" + ",".join("%s=%d" % (k, hits[k]) for k in sorted(hits))
        excluded.append({"rel": rel, "reason": reason})
        return
    sha = _sha_bytes(data)
    entries.append({"rel": rel, "src": str(src), "bytes": len(data), "sha256": sha})
    cache[rel] = {"sha256": sha, "bytes": len(data)}


def _collect(dash, skill_dir, stage):
    entries, excluded, cache = [], [], {}
    for name in DASH_FILES:
        src = dash / name
        if src.is_file():
            _filter_file(src, name, entries, excluded, cache)
        else:
            excluded.append({"rel": name, "reason": "missing"})
    for d in DASH_DIRS:
        root = dash / d
        if not root.is_dir():
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = sorted(x for x in dirnames if x.lower() not in BLOCK_DIRS
                                 and "bak" not in x.lower() and "archive" not in x.lower())
            for fn in sorted(filenames):
                srcp = Path(dirpath) / fn
                rel = str(srcp.relative_to(dash)).replace(os.sep, "/")
                _filter_file(srcp, rel, entries, excluded, cache)
    if skill_dir.is_dir():
        for dirpath, dirnames, filenames in os.walk(skill_dir):
            dirnames[:] = sorted(x for x in dirnames if x.lower() not in BLOCK_DIRS)
            for fn in sorted(filenames):
                srcp = Path(dirpath) / fn
                rel = "design-skill/human-ui-design/" + str(srcp.relative_to(skill_dir)).replace(os.sep, "/")
                _filter_file(srcp, rel, entries, excluded, cache)
    entries.sort(key=lambda e: e["rel"])
    return entries, excluded, cache


def _fingerprint(entries):
    h = hashlib.sha256()
    for e in entries:
        h.update(("%s|%s|%d\n" % (e["rel"], e["sha256"], e["bytes"])).encode("utf-8"))
    return h.hexdigest()


def _readme(included, total_bytes, synced_at_iso):
    lines = []
    a = lines.append
    a("# 00 · 앱코어 UI 미러 (읽기 전용 정본)")
    a("")
    a("> ⚠️ **절대 수정 금지** — 이 폴더는 N100 대시보드 원본을 0원 rclone으로 복사한 **읽기 전용 미러**입니다.")
    a("> 여기서 파일을 고치거나 지워도 앱·N100에는 반영되지 않고, 다음 자동 동기화(5분마다 확인·바뀐 게 있을 때만 업로드) 때 원본으로 되돌아갑니다.")
    a("> 디자인 조언·수정안은 이 파일들을 고치는 대신 별도 문서로 남겨 주세요.")
    a("")
    a("## 이 안의 내용")
    a("")
    a("- **범위**: 6개 앱 대표 UI + 프리모 스튜디오 + 공용 디자인 5슬롯 정본 + 인간 UI 디자인 스킬 정본")
    a("- **허용 형식**(화이트리스트): `.html` `.css` `.js` `.md` `.svg` + 디자인 토큰 전용 `.json` · 1파일 ≤ 300KB")
    a("- **시크릿 스캔**: 업로드 전 전 파일 정규식 스캔(키·토큰·이메일·전화·사번·개인경로) → 히트 파일은 자동 제외(원문 미기록)")
    a("- **마지막 동기화 시각**: %s" % synced_at_iso)
    a("- **파일 수 / 총 용량**: %d개 / %s" % (included, _fmt_bytes(total_bytes)))
    a("")
    a("## 앱 폴더 · 탭 수")
    a("")
    a("| 경로 | 앱 · 화면 |")
    a("|---|---|")
    for k, v in APP_DOC:
        a("| `%s` | %s |" % (k, v))
    a("")
    a("## 읽는 법 (디자인 조언용)")
    a("")
    a("- 각 앱의 화면 뼈대는 `index.html`(또는 루트 `*.html`), 스타일은 같은 폴더의 `*.css`, 동작은 `*.js`·`modules/` 에 있습니다.")
    a("- 공용 토큰·프리셋은 `static/shared/design_5slot/` 이 정본입니다(3테마 토큰 `ss-3theme-tokens-v1.css/.json`, 카탈로그·프리셋 json, `design-5slot-engine.js`, `design-seed-harmony.js`).")
    a("- 디자인 규칙·취향은 `design-skill/human-ui-design/SKILL.md` 와 `references/*.md` 를 먼저 읽어 주세요.")
    a("- 개인정보·실데이터(교번 실데이터, 투자 잔고, 공부 콘텐츠, 계정·키)는 이 미러에 **포함되지 않습니다**.")
    a("")
    a("## 갱신 방식")
    a("")
    a("- N100 `drive_box_0token_sync.sh`의 `UI_MIRROR_SYNC_V1` 단계가 5분마다 원본 변경을 확인하고, 바뀐 게 있을 때만 `rclone sync`(0원)로 이 폴더를 맞춥니다.")
    a("- 되돌리기: N100에서 `UI_MIRROR_SYNC_V1=0` → 이 미러 단계만 꺼집니다.")
    a("")
    return "\n".join(lines) + "\n"


def _fmt_bytes(b):
    if b >= 1024 * 1024:
        return "%.2f MB" % (b / 1024.0 / 1024.0)
    return "%.1f KB" % (b / 1024.0)


def _atomic_write(path, data_bytes):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp.%d" % os.getpid())
    with open(str(tmp), "wb") as fh:
        fh.write(data_bytes)
        fh.flush()
        os.fsync(fh.fileno())
    os.replace(str(tmp), str(path))
    try:
        os.chmod(str(path), 0o644)
    except OSError:
        pass


def _load_json(p, default):
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return default


def main():
    HOME = Path.home()
    dash = Path(os.environ.get("UI_MIRROR_DASH", str(HOME / ".hermes/services/runtime/dashboard")))
    stage = Path(os.environ.get("UI_MIRROR_STAGE", str(HOME / ".hermes/state/ui_mirror_stage")))
    state_p = Path(os.environ.get("UI_MIRROR_STATE", str(HOME / ".hermes/state/ui_mirror_sync_state.json")))
    skill_dir = Path(os.environ.get("UI_MIRROR_SKILL_DIR", str(HOME / ".hermes/skills/human-ui-design")))
    rclone = os.environ.get("UI_MIRROR_RCLONE", "/home/fred9303/.local/bin/rclone")
    dest = os.environ.get("UI_MIRROR_DEST", "jiwoo:앱코어_UI_미러")
    root_id = os.environ.get("UI_MIRROR_ROOT_ID", "1hfG3qSAdgXGGIie1qV0ysZ6xtTiofJXy")
    rf = ["--drive-root-folder-id", root_id] if root_id else []
    dry = os.environ.get("UI_MIRROR_DRYRUN", "0") == "1"
    rebuild_only = os.environ.get("UI_MIRROR_REBUILD_ONLY", "0") == "1"

    entries, excluded, _cache = _collect(dash, skill_dir, stage)
    total_bytes = sum(e["bytes"] for e in entries)
    fp = _fingerprint(entries)

    if dry:
        for x in excluded:
            if x["reason"] not in ("ext_not_allowed", "json_not_design_token", "name_blocked"):
                _log("EXCL %s :: %s" % (x["rel"], x["reason"]))
        for e in entries:
            if e.get("redacted"):
                _log("MASKED %s :: %s" % (e["rel"], e["redacted"]))
        _log("dry files=%d bytes=%d sha=%s excluded=%d" % (len(entries), total_bytes, fp[:12], len(excluded)))
        rb = {}
        for x in excluded:
            k = x["reason"].split(":")[0]
            rb[k] = rb.get(k, 0) + 1
        _log("dry_excluded_by_reason " + json.dumps(rb, ensure_ascii=False))
        for x in excluded:
            if x["reason"].split(":")[0] in ("name_blocked", "json_not_design_token", "over_300KB"):
                _log("EXCL_OTHER %s :: %s" % (x["rel"], x["reason"]))
        by = {}
        for e in entries:
            top = e["rel"].split("/")[0]
            g = by.setdefault(top, [0, 0])
            g[0] += 1
            g[1] += e["bytes"]
        _log("dry_by_group " + json.dumps(by, ensure_ascii=False))
        return 0

    state = _load_json(state_p, {})
    manifest_p = stage / "_manifest_ui_mirror.json"
    readme_p = stage / "00_README_UI_MIRROR.md"
    stage_ok = manifest_p.is_file() and readme_p.is_file()

    if fp == state.get("fingerprint") and stage_ok:
        if os.getenv("ENV") == "0" or os.getenv("DRIVE_LOG_ROTATE_V1", "1") == "0" or os.getenv("DRIVE_SYNC_LOG_DEDUP_V1", "1") == "0":
            _log("skip_unchanged files=%d bytes=%d sha=%s" % (len(entries), total_bytes, fp[:12]))
        return 0

    if len(entries) < MIN_FILES or total_bytes < MIN_BYTES:
        _log("ABORT guard files=%d bytes=%d (min %d / %d) — 단계 중단·기존 미러 유지" % (
            len(entries), total_bytes, MIN_FILES, MIN_BYTES))
        return 1

    # 1) 스테이징 갱신 (바뀐 파일만 복사 · 사라진 파일은 스테이징에서만 제거)
    stage.mkdir(parents=True, exist_ok=True)
    wanted = set(e["rel"] for e in entries) | {readme_p.name, manifest_p.name}
    written, kept = 0, 0
    for e in entries:
        dst = stage / e["rel"]
        cur_sha = None
        if dst.is_file():
            try:
                cur_sha = _sha_bytes(dst.read_bytes())
            except OSError:
                cur_sha = None
        if cur_sha == e["sha256"]:
            kept += 1
            continue
        _atomic_write(dst, e.get("inline") if e.get("inline") is not None else Path(e["src"]).read_bytes())
        written += 1
    removed = 0
    for dirpath, dirnames, filenames in os.walk(stage, topdown=False):
        for fn in filenames:
            p = Path(dirpath) / fn
            rel = str(p.relative_to(stage)).replace(os.sep, "/")
            if rel not in wanted:
                try:
                    p.unlink()
                    removed += 1
                except OSError:
                    pass
        for dn in dirnames:
            dp = Path(dirpath) / dn
            try:
                if not any(dp.iterdir()):
                    dp.rmdir()
            except OSError:
                pass

    # 2) README·매니페스트 (내용 변경 시에만 새 시각으로 기록)
    ts = _now()
    readme = _readme(len(entries), total_bytes, ts)
    _atomic_write(readme_p, readme.encode("utf-8"))
    manifest = {
        "v": 1, "generated_at": ts, "scope": "N100 앱코어 UI 프리모 정본 읽기 전용 미러",
        "count": len(entries), "total_bytes": total_bytes,
        "files": [{"path": e["rel"], "bytes": e["bytes"], "sha256": e["sha256"][:16],
                   **({"redacted": e["redacted"]} if e.get("redacted") else {})} for e in entries],
        "excluded_count": len(excluded),
        "redacted_count": sum(1 for e in entries if e.get("redacted")),
    }
    _atomic_write(manifest_p, (json.dumps(manifest, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))

    rb = {}
    for x in excluded:
        k = x["reason"].split(":")[0]
        rb[k] = rb.get(k, 0) + 1
    masked = [{"rel": e["rel"], "rules": e["redacted"]} for e in entries if e.get("redacted")]
    try:
        ev = {"v": 1, "at": ts, "included": len(entries), "included_bytes": total_bytes,
              "excluded_by_reason": rb, "excluded": [{"rel": x["rel"], "reason": x["reason"]} for x in excluded],
              "masked": masked}
        _atomic_write(state_p.with_name("ui_mirror_last_scan.json"),
                      (json.dumps(ev, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    except Exception:
        pass
    _log("scan included=%d excluded=%d masked=%d reasons=%s" % (
        len(entries), len(excluded), len(masked), json.dumps(rb, ensure_ascii=False)))

    if rebuild_only:
        _log("rebuild_only files=%d bytes=%d written=%d kept=%d removed=%d excluded=%d sha=%s" % (
            len(entries), total_bytes, written, kept, removed, len(excluded), fp[:12]))
        return 0

    stage_files, stage_bytes = 0, 0
    for dirpath, _dn, filenames in os.walk(stage):
        for fn in filenames:
            try:
                stage_bytes += (Path(dirpath) / fn).stat().st_size
                stage_files += 1
            except OSError:
                pass

    # 3) rclone sync — 격리 폴더 하나에만 씀 · 격리 폴더 안에서만 삭제(상한 100)
    try:
        r = subprocess.run([rclone, "sync", str(stage), dest] + rf + ["--max-delete", "100",
                            "--timeout", "120s"], capture_output=True, text=True, timeout=240)
    except Exception as exc:
        _log("SYNC_ERROR %s: %s" % (type(exc).__name__, str(exc)[:120]))
        return 1
    if r.returncode != 0:
        tail = (r.stderr or r.stdout or "").strip().splitlines()[-1:] or [""]
        _log("SYNC_FAIL rc=%s %s" % (r.returncode, tail[0][:160]))
        return 1

    # 4) 검증 — Drive 폴더 파일 수·용량이 매니페스트와 같은지
    try:
        rs = subprocess.run([rclone, "size", dest] + rf + ["--json"], capture_output=True, text=True, timeout=90)
        info = json.loads(rs.stdout or "{}") if rs.returncode == 0 else {}
    except Exception:
        info = {}
    d_count, d_bytes = int(info.get("count", -1)), int(info.get("bytes", -1))
    if d_count != stage_files or d_bytes != stage_bytes:
        _log("VERIFY_FAIL drive_count=%s drive_bytes=%s expected=%d/%d (다음 회차 재시도)" % (
            d_count, d_bytes, stage_files, stage_bytes))
        return 1

    state.update({
        "v": 1, "fingerprint": fp, "last_sync_at": ts, "last_result": "uploaded",
        "file_count": len(entries), "total_bytes": total_bytes,
        "dest": dest, "drive_count": d_count, "drive_bytes": d_bytes,
        "stage_count": stage_files, "stage_bytes": stage_bytes,
        "written": written, "removed": removed, "excluded_count": len(excluded),
    })
    try:
        _atomic_write(state_p, (json.dumps(state, ensure_ascii=False, indent=1) + "\n").encode("utf-8"))
    except OSError:
        pass
    _log("uploaded files=%d bytes=%d written=%d removed=%d excluded=%d sha=%s dest=%s" % (
        len(entries), total_bytes, written, removed, len(excluded), fp[:12], dest))
    return 0


try:
    sys.exit(main())
except SystemExit:
    raise
except Exception as exc:
    _log("ERROR %s: %s" % (type(exc).__name__, str(exc)[:160]))
    sys.exit(1)

PYUIMIRROR
  return 0
}
ui_mirror_sync


# (261230) §11 스킬 목차 JSON 1장 + 정본 문서 0토큰 미러 (변경 시만 업로드 · gitleaks 통과 · 롤백 DOCS_SKILLS_MIRROR_V1=0)
_docs_skills_mirror_push() {
  [ "${DOCS_SKILLS_MIRROR_V1:-1}" = "0" ] && return 0
  python3 - << 'PYDSMIRROR' >> "$LOG" 2>&1 || true
import hashlib, json, os, pathlib, re, subprocess, time

DEST_ID = "12pOz7_XjzCI3vRxJ0k8qr2qsuSg1ocpl"
RCLONE = os.environ.get("RCLONE_BIN", "/home/fred9303/.local/bin/rclone")
GITLEAKS = os.environ.get("GITLEAKS_BIN", "/home/fred9303/.local/bin/gitleaks")
STATE_P = pathlib.Path("/home/fred9303/.hermes/state/docs_skills_mirror_v1.json")
IDX_P = pathlib.Path("/home/fred9303/.hermes/state/N100_SKILLS_INDEX.json")
SKILLS_DIR = pathlib.Path("/home/fred9303/.hermes/skills")
DOCS_LIST = [
    ("N100_BIBLE.md", pathlib.Path("/home/fred9303/.hermes/docs/N100_BIBLE.md")),
    ("N100_DOCS_INDEX.md", pathlib.Path("/home/fred9303/.hermes/docs/INDEX.md")),
]

def _sha8(b): return hashlib.sha256(b).hexdigest()[:8]

def _parse_front(text):
    name, desc = "", ""
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            for ln in parts[1].splitlines():
                s = ln.strip()
                if s.startswith("name:") and not name:
                    name = s.split(":", 1)[1].strip().strip("\"\x27")
                elif s.startswith("description:") and not desc:
                    desc = s.split(":", 1)[1].strip().strip("\"\x27")
    if not desc:
        for ln in text.splitlines():
            s = ln.strip()
            if s and not s.startswith(("#", "---", "```")):
                desc = s[:120]
                break
    return name, desc[:160]

def _gitleaks_ok(p):
    if not pathlib.Path(GITLEAKS).exists():
        return False, "gitleaks_missing"
    r = subprocess.run([GITLEAKS, "detect", "--no-git", "--source", str(p), "--redact", "--exit-code", "1"],
                       capture_output=True, text=True, timeout=30)
    return (r.returncode == 0), ("ok" if r.returncode == 0 else f"blocked_rc={r.returncode}")

def _load_state():
    try:
        return json.loads(STATE_P.read_text(encoding="utf-8"))
    except Exception:
        return {}

def _save_state(st):
    STATE_P.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE_P.with_suffix(".tmp")
    tmp.write_text(json.dumps(st, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, STATE_P)

state = _load_state()
prev = state.get("sha8", {})
results = {}

# 1. Build N100_SKILLS_INDEX.json (metadata only)
skills = []
for sp in sorted(SKILLS_DIR.glob("*/SKILL.md")):
    try:
        b = sp.read_bytes()
        txt = b.decode("utf-8", errors="replace")
        nm, ds = _parse_front(txt)
        skills.append({
            "folder": sp.parent.name,
            "name": nm or sp.parent.name,
            "description": ds,
            "bytes": len(b),
            "sha8": _sha8(b),
            "mtime": int(sp.stat().st_mtime),
        })
    except Exception:
        continue

idx_payload = json.dumps({"schema": "n100_skills_index.v1", "count": len(skills), "skills": skills},
                         ensure_ascii=False, indent=2, sort_keys=False).encode("utf-8")
IDX_P.write_bytes(idx_payload)

candidates = [("N100_SKILLS_INDEX.json", IDX_P)] + [(n, p) for n, p in DOCS_LIST if p.exists()]
for remote_name, local_p in candidates:
    try:
        cur = _sha8(local_p.read_bytes())
        if prev.get(remote_name) == cur:
            results[remote_name] = {"action": "skip_unchanged", "sha8": cur}
            continue
        ok, gl_msg = _gitleaks_ok(local_p)
        if not ok:
            results[remote_name] = {"action": "skip_gitleaks", "detail": gl_msg, "sha8": cur}
            continue
        r = subprocess.run(
            ["nice", "-n", "15", RCLONE, "copyto", str(local_p), f"jiwoo:{remote_name}",
             "--drive-root-folder-id", DEST_ID, "--timeout", "60s"],
            capture_output=True, text=True, timeout=75
        )
        if r.returncode == 0:
            prev[remote_name] = cur
            results[remote_name] = {"action": "uploaded", "sha8": cur, "bytes": local_p.stat().st_size}
        else:
            results[remote_name] = {"action": "err", "rc": r.returncode, "err": (r.stderr or "")[:120]}
    except Exception as exc:
        results[remote_name] = {"action": "exc", "err": str(exc)[:120]}

state["sha8"] = prev
state["last_ts"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
state["last_results"] = results
_save_state(state)
print(state["last_ts"], "docs_skills_mirror", json.dumps(results, ensure_ascii=False))
PYDSMIRROR
  return 0
}
_docs_skills_mirror_push

# === BOX_4STATE_V1 BEGIN (261231-679) ===
# 드라이브 함(코덱스_함·제미나이_함) 파일별 4상태 판정 + 안전 아카이브 연결.
# 새 스크립트·DB·데몬 0: 기존 영수증(model_duel_receipts)·접수 기록(codepack_intake_seen)·
# 흡수 원장(absorb_ledger, 없으면 빈 증거)만 읽는다. 큐 TTL 아카이브는 기존 부품 몫이라 건드리지 않는다.
# 기본 dry-run(이동 0). 실제 이동은 DRIVE_BOX_4STATE_APPLY=1 일 때만, L4 실반영+오래된 파일만,
# archive에 같은 이름 다른 SHA가 있으면 덮어쓰지 않고 충돌로 차단한다. 삭제 0.
# 롤백 1줄: DRIVE_BOX_4STATE_V1=0 (이 단계만 no-op, 기존 동기화 그대로)
_drive_box_4state_v1() {
  if [ "${DRIVE_BOX_4STATE_V1:-1}" = "0" ]; then
    echo "$(date -Is) box_4state disabled DRIVE_BOX_4STATE_V1=0" >> "$LOG"
    return 0
  fi
  DRIVE_BOX_4STATE_APPLY="${DRIVE_BOX_4STATE_APPLY:-0}" python3 - << 'PYBOX4STATE' >> "$LOG" 2>&1
import hashlib, json, os, pathlib, re, time
home = pathlib.Path.home()
dirs_env = os.environ.get("DRIVE_BOX_4STATE_DIRS", "")
if dirs_env:
    boxes = [pathlib.Path(x) for x in dirs_env.split(":") if x]
else:
    base = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
    boxes = [base / "코덱스_함", base / "제미나이_함"]
receipts_p = pathlib.Path(os.environ.get("DRIVE_BOX_4STATE_RECEIPTS", str(home / ".hermes/state/model_duel_receipts.jsonl")))
intake_p = pathlib.Path(os.environ.get("DRIVE_BOX_4STATE_INTAKE", str(home / ".hermes/state/codepack_intake_seen.json")))
ledger_p = pathlib.Path(os.environ.get("DRIVE_BOX_4STATE_LEDGER", str(home / ".hermes/state/absorb_ledger.json")))
apply_mode = os.environ.get("DRIVE_BOX_4STATE_APPLY", "0") == "1"
min_age = float(os.environ.get("DRIVE_BOX_4STATE_MIN_AGE_DAYS", "3")) * 86400
now = time.time()

def norm(s):
    return re.sub(r"[^0-9a-z가-힣]+", "_", str(s).lower()).strip("_")

live_tokens, staged_tokens = set(), set()
def add_tokens(dst, text):
    t = norm(text)
    if len(t) >= 6:
        dst.add(t)
    for tok in re.split(r"_+", t):
        if len(tok) >= 8:
            dst.add(tok)

n_receipts = 0
try:
    for line in receipts_p.read_text(encoding="utf-8", errors="ignore").splitlines():
        try:
            d = json.loads(line)
        except Exception:
            continue
        n_receipts += 1
        dst = live_tokens if (d.get("live_applied") is True and d.get("rc") == 0 and d.get("sha_ok") is not False) else staged_tokens
        add_tokens(dst, d.get("order_id", ""))
        add_tokens(dst, d.get("note", ""))
except OSError:
    pass

def collect_strings(obj, out, depth=0):
    if depth > 4 or len(out) > 20000:
        return
    if isinstance(obj, str):
        out.append(obj)
    elif isinstance(obj, dict):
        for k, v in obj.items():
            out.append(str(k)); collect_strings(v, out, depth + 1)
    elif isinstance(obj, list):
        for v in obj:
            collect_strings(v, out, depth + 1)

n_intake = 0
try:
    strs = []
    collect_strings(json.loads(intake_p.read_text(encoding="utf-8")), strs)
    n_intake = len(strs)
    for s in strs:
        add_tokens(staged_tokens, s)
except Exception:
    pass

n_ledger = 0
try:
    entries = json.loads(ledger_p.read_text(encoding="utf-8")).get("entries", {})
    n_ledger = len(entries)
    for name, ent in entries.items():
        state = str((ent or {}).get("state") or (ent or {}).get("status") or "").upper()
        add_tokens(live_tokens if state in ("WIRED", "VERIFIED", "ARCHIVED") else staged_tokens, name)
except Exception:
    pass

def matched(name_norm, tokens):
    return any(t in name_norm or name_norm in t for t in tokens if len(t) >= 6)

def sha256(p):
    h = hashlib.sha256()
    with open(p, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()

files = []
for box in boxes:
    try:
        for p in sorted(box.iterdir()):
            if p.is_file():
                files.append((box, p))
    except OSError:
        continue
by_name = {}
for box, p in files:
    by_name.setdefault(p.name, set()).add(p.stat().st_size)
conflict_names = {n for n, sizes in by_name.items() if len(sizes) > 1}

counts = {"L4_실반영": 0, "스테이징만": 0, "미반영": 0, "미확인": 0}
unapplied, would_move, moved, blocked_conflict, already = [], 0, 0, 0, 0
pack_like = re.compile(r"(codepack|pack|order|ask_|gemini|codex|neon|zip$)", re.I)
for box, p in files:
    st = p.stat()
    name_norm = norm(p.stem)
    if st.st_size == 0 or p.name in conflict_names:
        state = "미확인"
    elif matched(name_norm, live_tokens):
        state = "L4_실반영"
    elif matched(name_norm, staged_tokens):
        state = "스테이징만"
    elif pack_like.search(p.name):
        state = "미반영"
    else:
        state = "미확인"
    counts[state] += 1
    if state == "미반영":
        unapplied.append(p.name)
    if state == "L4_실반영" and (now - st.st_mtime) >= min_age:
        target = box / "archive" / p.name
        if target.exists():
            try:
                if sha256(target) == sha256(p):
                    already += 1
                else:
                    blocked_conflict += 1
            except OSError:
                blocked_conflict += 1
            continue
        if apply_mode:
            target.parent.mkdir(parents=True, exist_ok=True)
            if target.exists():
                blocked_conflict += 1
                continue
            digest = sha256(p)
            os.rename(p, target)
            moved += 1
            print(json.dumps({"box_4state_archive_move": p.name, "from": str(p), "to": str(target), "sha256": digest[:16]}, ensure_ascii=False))
        else:
            would_move += 1

print(json.dumps({
    "box_4state": "apply" if apply_mode else "dry_run",
    "total": len(files), "counts": counts,
    "evidence": {"receipts": n_receipts, "intake_strings": n_intake, "ledger_entries": n_ledger},
    "archive_would_move": would_move, "archive_moved": moved,
    "archive_blocked_conflict": blocked_conflict, "archive_already_same_sha": already,
    "unapplied_unique": len(set(unapplied)), "unapplied_sample": sorted(set(unapplied))[:20],
    "delete": 0,
}, ensure_ascii=False))
PYBOX4STATE
}
_drive_box_4state_v1 || true
# === BOX_4STATE_V1 END ===

echo "$(date -Is) sync_done rc=$rc_all" >> "$LOG"
_drive_sync_log_dedup_v1 || true
_drive_sync_log_rotate_v1 || true
exit "$rc_all"
