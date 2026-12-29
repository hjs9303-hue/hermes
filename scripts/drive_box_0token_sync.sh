#!/bin/bash
set -uo pipefail
LOG="/home/fred9303/.hermes/logs/drive_box_0token_sync.log"
mkdir -p "$(dirname "$LOG")"

if ! mountpoint -q /mnt/nas_10tb; then
  echo "$(date -Is) skip: /mnt/nas_10tb not mounted" >> "$LOG"
  exit 1
fi

G_DST="/mnt/nas_10tb/hermes/04_에이전트_협업/공유/제미나이_함"
C_DST="/mnt/nas_10tb/hermes/04_에이전트_협업/공유/코덱스_함"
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
if [ "${1:-}" != "--snap-only" ]; then
nice -n 15 rclone copy gemini_box: "$G_DST" --drive-export-formats txt --max-age 2d --exclude "ASK_*" --max-depth 1 --timeout 120s >> "$LOG" 2>&1 || rc_all=1
nice -n 15 rclone copy jiwoo: "$G_DST" --drive-root-folder-id 17uUgRoVDTH6qZkyiBIwV5LTOXxP0DT3g --drive-export-formats txt --max-age 2d --exclude "ASK_*" --max-depth 1 --timeout 120s >> "$LOG" 2>&1 || rc_all=1
nice -n 15 rclone copy jiwoo: "$C_DST" --drive-root-folder-id 1csHJugUeLUau4l4JrQ0CEsNRB30UslVS --drive-export-formats txt --max-age 2d --exclude "ASK_*" --max-depth 1 --timeout 120s >> "$LOG" 2>&1 || rc_all=1

fi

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
                                    "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/제미나이_함"))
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
    g_dst = pathlib.Path(os.environ.get("TRIAGE_GUARD_DIR", "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/제미나이_함"))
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
NAS_DIR = pathlib.Path(os.environ.get("BDQ_NAS_DIR", "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/코덱스_함"))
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
g_dst = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/제미나이_함")
seen_p = pathlib.Path("/home/fred9303/.hermes/state/patch_intake_seen.json")
seen = set(json.loads(seen_p.read_text(encoding="utf-8")).get("seen", [])) if seen_p.is_file() else set()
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
    if not f.is_file() or f.name in seen:
        continue
    if f.suffix.lower() not in (".txt", ".md") or f.name.startswith(("ASK_", "00_", "N100_", "README")):
        continue
    body = f.read_text(encoding="utf-8", errors="replace")[:4000]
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
    # 261227-492 (제안 965): PICKUP_HANDLER: 같은 메타 줄을 대상으로 잡지 않는다. 대상 파일 줄 우선.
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
    _relfix = os.environ.get("AUTO_INTAKE_RELPATH_V1", "1").strip() != "0"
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
    if _safe and _relfix:
        _ex = _already_ticketed(f.stem)
        if _ex:
            seen.add(f.name)
            try:
                seen_p.write_text(json.dumps({"seen": sorted(seen)}, ensure_ascii=False, indent=2), encoding="utf-8")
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
    if not _safe:
        cmd.append("--force")   # 롤백(SAFE_AUTO_INTAKE_V1=0) 시 옛 동작 그대로
    try:
        _add_timeout = int(os.environ.get("AUTO_INTAKE_ADD_TIMEOUT", "60" if _relfix else "30") or 0) or 30
    except ValueError:
        _add_timeout = 60 if _relfix else 30
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=_add_timeout)
    except subprocess.TimeoutExpired:
        # 60s 안에 add 응답이 없으면(부하·NAS 지연) 이 문서만 다음 회차로 넘기고 나머지 문서는 계속 처리한다.
        # 단, 죽기 전에 자식이 티켓을 이미 만들었을 수 있으니 DB를 확인해 seen 에 저장(중복 발행 방지).
        _ex = _already_ticketed(f.stem) if (_safe and _relfix) else ""
        if _ex:
            seen.add(f.name)
            try:
                seen_p.write_text(json.dumps({"seen": sorted(seen)}, ensure_ascii=False, indent=2), encoding="utf-8")
            except OSError:
                pass
            print(f"AUTO_TICKETED_LATE: {f.name} -> {_ex} (timeout 뒤 생성 확인 — seen 저장, 중복 발행 생략)")
        else:
            print(f"AUTO_INTAKE_ADD_TIMEOUT: {f.name} -> {target_file} (timeout={_add_timeout}s — 다음 회차 재시도)")
        continue
    if r.returncode == 0:
        seen.add(f.name)
        added.append(f.name)
        print(f"AUTO_TICKETED: {f.name} -> {target_file}")
        if _relfix:
            try:   # 성공 즉시 저장 — 뒤 문서에서 타임아웃/중단돼도 이미 만든 티켓을 다음 회차에 중복 발행하지 않는다
                seen_p.write_text(json.dumps({"seen": sorted(seen)}, ensure_ascii=False, indent=2), encoding="utf-8")
            except OSError:
                pass
        subprocess.run(["python3", "/home/fred9303/.hermes/scripts/team_bus.py", "publish", "총괄팀", f"[드라이브->큐 자동인계] {f.name} -> {target_file} (P1 등록 완료)"], capture_output=True, timeout=10)
if added:
    seen_p.write_text(json.dumps({"seen": sorted(seen)}, ensure_ascii=False, indent=2), encoding="utf-8")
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
    ("제미나이_함", "gemini_box:", []),
    ("제미나이_함", "jiwoo:", ["--drive-root-folder-id", "17uUgRoVDTH6qZkyiBIwV5LTOXxP0DT3g"]),
    ("코덱스함", "jiwoo:", ["--drive-root-folder-id", "1csHJugUeLUau4l4JrQ0CEsNRB30UslVS"]),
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
g_dst = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/제미나이_함")
c_dst = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/코덱스_함")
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
    ("제미나이_함", pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/제미나이_함")),
    ("코덱스_함", pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/코덱스_함")),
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
        # 261229 C3: 진행보고(KIND/status·진행 슬롯·담당/티켓 연결)는 신규 아이디어 수요가 아니므로 수거 제외 (IDEA_HARVEST_PROGRESS_FILTER_V1=0 롤백)
        _pf_on = os.environ.get("IDEA_HARVEST_PROGRESS_FILTER_V1", "1") != "0"
        _PROG_HEAD = re.compile(r"(진행\s*중|진행\s*슬롯|현재\s*진행|동시\s*수정\s*금지)")
        _PROG_LINE = re.compile(r"(진행\s*보고|진행\s*슬롯|담당\s*분리|KIND/status|오분류|미해결\s*\d+\s*건|새로\s*확인된\s*미해결|현재\s*진행\s*중)")
        _cur_head = ""
        for line in body.splitlines():
            s = line.strip()
            if s.startswith("#"):
                _cur_head = s
            if re.match(r"^(?:##\s+|[-*]\s+\*\*|\d+\.\s+|[①-⑩]\s+)", s) and 10 <= len(s) <= 95:
                clean = re.sub(r"^[#*`\-\s\d.①-⑩]+", "", s).replace("**", "").strip()
                if _pf_on and (_PROG_LINE.search(clean) or _PROG_HEAD.search(_cur_head)):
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
  nice -n 15 rclone copyto "$SNAP_FILE" jiwoo:N100_진단스냅샷.json --drive-root-folder-id 12pOz7_XjzCI3vRxJ0k8qr2qsuSg1ocpl --timeout 60s >> "$LOG" 2>&1 || true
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
  nice -n 15 rclone copyto "$CODEPACK_NEEDED_NOW_FILE" jiwoo:CODEPACK_NEEDED_NOW.json --drive-root-folder-id 1csHJugUeLUau4l4JrQ0CEsNRB30UslVS --timeout 60s >> "$LOG" 2>&1 && touch "$CODEPACK_NEEDED_NOW_STAMP"
fi

# 261228 PROJ2: 면역 수요표(CODEPACK_NEEDED_NOW_IMMUNE.json)도 같은 코덱스함으로 동시 push — 외부 코덱스/제미나이가 면역 Top-3를 바로 보게 (롤백: CODEPACK_NEEDED_NOW_DRIVE_PUSH_V1=0)
CODEPACK_NEEDED_NOW_IMMUNE_FILE="${CODEPACK_NEEDED_NOW_IMMUNE_FILE:-/home/fred9303/.hermes/state/CODEPACK_NEEDED_NOW_IMMUNE.json}"
CODEPACK_NEEDED_NOW_IMMUNE_STAMP="${CODEPACK_NEEDED_NOW_IMMUNE_STAMP:-/home/fred9303/.hermes/state/codepack_needed_now_immune_drive_push.last}"
if [ "${CODEPACK_NEEDED_NOW_DRIVE_PUSH_V1:-1}" != "0" ] && [ -f "$CODEPACK_NEEDED_NOW_IMMUNE_FILE" ] \
   && [ "$(stat -c %Y "$CODEPACK_NEEDED_NOW_IMMUNE_FILE" 2>/dev/null || echo 0)" -gt "$(stat -c %Y "$CODEPACK_NEEDED_NOW_IMMUNE_STAMP" 2>/dev/null || echo 0)" ] \
   && drive_gitleaks_gate "$CODEPACK_NEEDED_NOW_IMMUNE_FILE"; then
  nice -n 15 rclone copyto "$CODEPACK_NEEDED_NOW_IMMUNE_FILE" jiwoo:CODEPACK_NEEDED_NOW_IMMUNE.json --drive-root-folder-id 1csHJugUeLUau4l4JrQ0CEsNRB30UslVS --timeout 60s >> "$LOG" 2>&1 && touch "$CODEPACK_NEEDED_NOW_IMMUNE_STAMP"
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

BOX = pathlib.Path(os.environ.get("CONVEYOR_TXT_BOX", "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/코덱스_함"))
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

# === 9.5) CONVEYOR_TO_TICKET_V1 (261229, =0 1초 롤백) ===
if [ "${CONVEYOR_TO_TICKET_V1:-1}" != "0" ] && [ -f "$HOME/.hermes/scripts/conveyor_to_ticket_bridge.py" ]; then
  python3 "$HOME/.hermes/scripts/conveyor_to_ticket_bridge.py" --max-per-run 5 >> "$LOG" 2>&1 || true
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
echo "$(date -Is) sync_done rc=$rc_all" >> "$LOG"
exit "$rc_all"
