#!/usr/bin/env bash
# ============================================================================
# core_scenario_smoke.sh — 0토큰 핵심 시나리오 스모크 + 영향도(blast-radius) 조사
#   ① load_gate 2차선(heavy/light/express/80%/1.5GB) pytest   (32개)
#   ② queue_board comment 격리 테스트                          (20개)
#   ③ queue_board role 필터(design_only 차단) 격리 테스트      (14개)
#   ④ 영향도 조사: 역참조 스캔 · 보호해시/444/잠금 · 핵심 계약 정합
#
# 2026-12-27 지우님 승인 / 피클2.
#   0토큰 · 무네트워크 · 읽기전용(/tmp 격리 실행만) · 기존 운영 코드 수정 0 · rm 0
#   종료코드: 0 = 전원 통과 / 1 = 1건이라도 실패
#
# 사용법:
#   bash ~/.hermes/scripts/core_scenario_smoke.sh
#   bash ~/.hermes/scripts/core_scenario_smoke.sh --target work_core.py
#   bash ~/.hermes/scripts/core_scenario_smoke.sh --target load_gate.py --target queue_board.py
#   bash ~/.hermes/scripts/core_scenario_smoke.sh --lock-strict
#   bash ~/.hermes/scripts/core_scenario_smoke.sh --help
#
# 옵션:
#   --target <파일명>  ④ 영향도 대상(기본: load_gate.py queue_board.py work_core.py)
#                        여러 번 지정 가능. 하나라도 주면 기본 3파일 대신 그 파일들만 검사.
#   --lock-strict      ④ 잠금 검사에서 core_lock open_count>0(타 슬롯의 무관 파일 포함)도 실패 처리.
#                        기본은 대상 파일이 열린 경우만 FAIL, 무관 파일 열림은 WARN(비차단).
#   --fast             경량 스모크(기본 켜짐, CORE_SMOKE_FAST_V1=1): 핵심 시나리오만 실행 + 샌드박스
#                        격리(조사지도 NAS 조회 0) + AIMD 영수증 신선도 유지 → 30초 이내 통과.
#                        롤백: CORE_SMOKE_FAST_V1=0 (또는 --full) → 예전 전수 실행(느림).
#   --full             전수 스모크(롤백 경로와 동일).
#   --help, -h         이 도움말
# ============================================================================
set -u

HOME_DIR="${HOME:-/home/fred9303}"
HERMES="$HOME_DIR/.hermes"
SCRIPTS="$HERMES/scripts"
ZTESTS="$SCRIPTS/tests"
QB="$SCRIPTS/queue_board.py"
LOAD_DIR="$SCRIPTS/zr_modules"
LOAD_TEST="$LOAD_DIR/test_load_gate_aimd.py"
# /tmp 원본이 사라져도 남도록 tests/ 에 보관한 사본(원본 무삭제). 사본이 없으면 /tmp 원본으로 폴백.
COMMENT_TEST="$ZTESTS/qb_comment_sandbox_261227.py"
COMMENT_FALLBACK="/tmp/qb_comment_1227/test_comment_isolated.py"
ROLE_TEST="$ZTESTS/qb_role_sandbox_261227.py"
ROLE_FALLBACK="/tmp/qb_comment_1227/role_sandbox.py"

TARGETS=()
LOCK_STRICT=0
# 261227 gate_fix: CORE_SMOKE_FAST_V1 — 기본 1(경량), 0=롤백(예전 전수 실행). --fast/--full 로도 선택.
FAST_MODE=0
FAST_SET=0

usage() {
  sed -n '2,30p' "$0" | sed 's/^# \{0,1\}//'
}

while [ $# -gt 0 ]; do
  case "$1" in
    --target)
      if [ $# -lt 2 ]; then echo "error: --target 에 파일명이 필요합니다" >&2; exit 2; fi
      TARGETS+=("$2"); shift 2 ;;
    --target=*)
      TARGETS+=("${1#*=}"); shift ;;
    --lock-strict)
      LOCK_STRICT=1; shift ;;
    --fast)
      FAST_MODE=1; FAST_SET=1; shift ;;
    --full)
      FAST_MODE=0; FAST_SET=1; shift ;;
    -h|--help)
      usage; exit 0 ;;
    *)
      echo "error: 알 수 없는 인자: $1 (--help 참고)" >&2; exit 2 ;;
  esac
done

if [ "${#TARGETS[@]}" -eq 0 ]; then
  TARGETS=("load_gate.py" "queue_board.py" "work_core.py")
fi

# 261227 gate_fix: 경량 모드 결정 — 인자(--fast/--full)가 있으면 그 값, 없으면 CORE_SMOKE_FAST_V1(기본 1).
if [ "$FAST_SET" -eq 0 ]; then
  if [ "${CORE_SMOKE_FAST_V1:-1}" != "0" ]; then FAST_MODE=1; else FAST_MODE=0; fi
fi
FAST_SHARE_DIR=""
T1_TIMEOUT=240; T2_TIMEOUT=300; T3_TIMEOUT=300
if [ "$FAST_MODE" -eq 1 ]; then
  T1_TIMEOUT=45; T2_TIMEOUT=45; T3_TIMEOUT=60
  # 경량 스모크 격리: 샌드박스 next 가 NAS 조사지도(research_db)를 훑지 않게 빈 공유루트를 준다.
  FAST_SHARE_DIR=$(mktemp -d /tmp/core_smoke_fast_share_XXXXXX 2>/dev/null || true)
  if [ -n "$FAST_SHARE_DIR" ]; then export HERMES_SHARE_ROOT="$FAST_SHARE_DIR"; fi
  export QB_ROLE_SANDBOX_FAST=1
  export QB_COMMENT_SANDBOX_FAST=1
fi

now_ms() { date +%s%3N; }
START_MS=$(now_ms)

TOTAL_PASS=0
TOTAL_FAIL=0
STEP_FAIL=0
declare -a SUMMARY_LINES=()

echo "════════════════════════════════════════════════════════════════"
echo " core_scenario_smoke.sh  $(date '+%Y-%m-%d %H:%M:%S %Z')  host=$(hostname)  user=$(id -un)"
echo " 영향도 대상: ${TARGETS[*]}  (lock-strict=$LOCK_STRICT)  mode=$([ "$FAST_MODE" -eq 1 ] && echo FAST || echo FULL)"
echo "════════════════════════════════════════════════════════════════"

# ────────────────────────────────────────────────────────────────────────────
# 261227 gate_fix(CORE_SMOKE_FAST_V1): 경량 스모크 — 단일 프로세스(테스트 in-process)
#   ① load_gate unittest 44 · ② comment 핵심 14 · ③ role 핵심 9 → 30초 이내.
#   롤백: CORE_SMOKE_FAST_V1=0 (또는 --full) → 아래 ①②③ 전수 실행(기존).
# ────────────────────────────────────────────────────────────────────────────
FAST_RAN=0
if [ "$FAST_MODE" -eq 1 ]; then
  FAST_SMOKE_PY="$ZTESTS/core_smoke_fast_261227.py"
  if [ -f "$FAST_SMOKE_PY" ]; then
    FAST_RAN=1
    FS_START=$(now_ms)
    FS_OUT=$(cd /tmp && timeout 90 python3 "$FAST_SMOKE_PY" 2>&1); FS_RC=$?
    FS_MS=$(( $(now_ms) - FS_START ))
    FS_JSON=$(printf '%s\n' "$FS_OUT" | grep '^FAST_SMOKE ' | tail -1 | sed 's/^FAST_SMOKE //')
    eval "$(FS_JSON="$FS_JSON" python3 - <<'PY'
import json, os
try:
    d = json.loads(os.environ.get("FS_JSON") or "{}")
except Exception:
    d = {}
st = d.get("steps") or {}

def g(name, key, default):
    return (st.get(name) or {}).get(key, default)

out = []
for py, name in (("S1", "load_gate"), ("S2", "comment"), ("S3", "role"), ("S5", "noshadow")):
    # 261228: S5(noshadow)는 없는 옛 JSON 이면 PASS/0 으로 둔다(하위호환).
    d_st = "PASS" if name == "noshadow" else "FAIL"
    d_bad = 0 if name == "noshadow" else 1
    d_rc = 0 if name == "noshadow" else 1
    out.append('%s_STATUS=%s; %s_PASS=%s; %s_BAD=%s; %s_RC=%s; %s_MS=%s' % (
        py, g(name, "status", d_st), py, int(g(name, "pass", 0)), py, int(g(name, "fail", d_bad)),
        py, int(g(name, "rc", d_rc)), py, int(g(name, "ms", 0))))
print("; ".join(out))
PY
)"
    if [ "${S1_STATUS:-FAIL}" = PASS ]; then
      SUMMARY_LINES+=("① load_gate unittest     $S1_STATUS  $S1_PASS/$S1_PASS  (${S1_MS}ms)")
      TOTAL_PASS=$((TOTAL_PASS + S1_PASS))
    else
      S1_STATUS=FAIL; STEP_FAIL=1
      SUMMARY_LINES+=("① load_gate unittest     $S1_STATUS  pass=$S1_PASS fail=$S1_BAD rc=$S1_RC  (${S1_MS}ms)")
      TOTAL_FAIL=$((TOTAL_FAIL + 1))
    fi
    echo "① load_gate unittest: $S1_STATUS  passed=$S1_PASS  bad=$S1_BAD  rc=$S1_RC  ${S1_MS}ms"
    if [ "$S1_STATUS" = FAIL ]; then printf '%s\n' "$FS_OUT" | grep -E '^FAIL |^① |Traceback|Error' | head -15 | sed 's/^/    | /'; fi
    if [ "${S2_STATUS:-FAIL}" = PASS ]; then
      SUMMARY_LINES+=("② queue_board comment     $S2_STATUS  $S2_PASS/$S2_PASS  (${S2_MS}ms)")
      TOTAL_PASS=$((TOTAL_PASS + S2_PASS))
    else
      S2_STATUS=FAIL; STEP_FAIL=1
      SUMMARY_LINES+=("② queue_board comment     $S2_STATUS  pass=$S2_PASS fail=$S2_BAD rc=$S2_RC  (${S2_MS}ms)")
      TOTAL_FAIL=$((TOTAL_FAIL + 1))
    fi
    echo "② queue_board comment: $S2_STATUS  pass=$S2_PASS  fail=$S2_BAD  rc=$S2_RC  ${S2_MS}ms"
    if [ "$S2_STATUS" = FAIL ]; then printf '%s\n' "$FS_OUT" | grep -E '^FAIL |^② |Traceback|Error' | head -15 | sed 's/^/    | /'; fi
    if [ "${S3_STATUS:-FAIL}" = PASS ]; then
      SUMMARY_LINES+=("③ queue_board role        $S3_STATUS  $S3_PASS/$S3_PASS  (${S3_MS}ms)")
      TOTAL_PASS=$((TOTAL_PASS + S3_PASS))
    else
      S3_STATUS=FAIL; STEP_FAIL=1
      SUMMARY_LINES+=("③ queue_board role        $S3_STATUS  pass=$S3_PASS fail=$S3_BAD rc=$S3_RC  (${S3_MS}ms)")
      TOTAL_FAIL=$((TOTAL_FAIL + 1))
    fi
    echo "③ queue_board role: $S3_STATUS  pass=$S3_PASS  fail=$S3_BAD  rc=$S3_RC  ${S3_MS}ms"
    if [ "$S3_STATUS" = FAIL ]; then printf '%s\n' "$FS_OUT" | grep -E '^FAIL |^③ |Traceback|Error' | head -15 | sed 's/^/    | /'; fi
    # 261228: ④b no-shadow AST + 3초 무인자 기동 (SMOKE_NOSHADOW_V1=0 이면 SKIP/PASS·0건)
    if [ "${S5_STATUS:-PASS}" = PASS ]; then
      SUMMARY_LINES+=("④b no-shadow/3초기동   $S5_STATUS  $S5_PASS/$S5_PASS  (${S5_MS}ms)")
      TOTAL_PASS=$((TOTAL_PASS + S5_PASS))
    else
      S5_STATUS=FAIL; STEP_FAIL=1
      SUMMARY_LINES+=("④b no-shadow/3초기동   $S5_STATUS  pass=$S5_PASS fail=$S5_BAD rc=$S5_RC  (${S5_MS}ms)")
      TOTAL_FAIL=$((TOTAL_FAIL + 1))
    fi
    echo "④b no-shadow/3초기동: $S5_STATUS  pass=$S5_PASS  fail=$S5_BAD  rc=$S5_RC  ${S5_MS}ms"
    if [ "$S5_STATUS" = FAIL ]; then printf '%s\n' "$FS_OUT" | grep -E '^FAIL |^④ |Traceback|Error' | head -15 | sed 's/^/    | /'; fi
    echo "   (fast total ${FS_MS}ms · rc=$FS_RC · core_smoke_fast_261227.py)"
    if [ "$FS_RC" -ne 0 ] && [ "$STEP_FAIL" -eq 0 ]; then
      S3_STATUS=FAIL; STEP_FAIL=1; TOTAL_FAIL=$((TOTAL_FAIL + 1))
      echo "   (fast script rc=$FS_RC → FAIL)"
    fi
  fi
fi

if [ "$FAST_RAN" -eq 0 ]; then
# ────────────────────────────────────────────────────────────────────────────
# ① load_gate 2차선 pytest (32)
# ────────────────────────────────────────────────────────────────────────────
S1_START=$(now_ms)
if [ ! -f "$LOAD_TEST" ]; then
  S1_RC=2; S1_OUT="테스트 파일 없음: $LOAD_TEST"; S1_PASS=0; S1_BAD=1
else
  S1_OUT=$(cd "$LOAD_DIR" && PYTHONDONTWRITEBYTECODE=1 timeout $T1_TIMEOUT python3 -m pytest -p no:cacheprovider -q test_load_gate_aimd.py 2>&1)
  S1_RC=$?
  S1_PASS=$(printf '%s\n' "$S1_OUT" | grep -oE '[0-9]+ passed' | tail -1 | grep -oE '[0-9]+' || true)
  S1_BAD=$(printf '%s\n' "$S1_OUT" | grep -oE '[0-9]+ (failed|errors?)' | tail -1 | grep -oE '[0-9]+' || true)
  S1_PASS=${S1_PASS:-0}; S1_BAD=${S1_BAD:-0}
fi
S1_MS=$(( $(now_ms) - S1_START ))
if [ "$S1_RC" -eq 0 ] && [ "$S1_PASS" -gt 0 ] && [ "$S1_BAD" -eq 0 ]; then
  S1_STATUS=PASS
  SUMMARY_LINES+=("① load_gate pytest        $S1_STATUS  $S1_PASS/$S1_PASS  (${S1_MS}ms)")
  TOTAL_PASS=$((TOTAL_PASS + S1_PASS))
else
  S1_STATUS=FAIL; STEP_FAIL=1
  SUMMARY_LINES+=("① load_gate pytest        $S1_STATUS  pass=$S1_PASS fail=$S1_BAD rc=$S1_RC  (${S1_MS}ms)")
  TOTAL_FAIL=$((TOTAL_FAIL + 1))
fi
echo "① load_gate 2차선 pytest: $S1_STATUS  passed=$S1_PASS  bad=$S1_BAD  rc=$S1_RC  ${S1_MS}ms"
if [ "$S1_STATUS" = FAIL ]; then
  printf '%s\n' "$S1_OUT" | tail -20 | sed 's/^/    | /'
fi

# ────────────────────────────────────────────────────────────────────────────
# ② comment 격리 테스트 (20)  —  /tmp 격리 루트, 실 queue.db 미접촉
# ────────────────────────────────────────────────────────────────────────────
if [ -f "$COMMENT_TEST" ]; then COMMENT_RUN="$COMMENT_TEST"
elif [ -f "$COMMENT_FALLBACK" ]; then COMMENT_RUN="$COMMENT_FALLBACK"; echo "  (note) comment 테스트 사본 없음 → /tmp 원본 사용"
else COMMENT_RUN=""; fi

S2_START=$(now_ms)
if [ -z "$COMMENT_RUN" ]; then
  S2_RC=2; S2_OUT="comment 테스트 파일 없음"; S2_PASS=0; S2_BAD=1
else
  S2_OUT=$(cd /tmp && timeout $T2_TIMEOUT python3 "$COMMENT_RUN" "$QB" 2>&1)
  S2_RC=$?
  S2_PASS=$(printf '%s\n' "$S2_OUT" | grep -c '^PASS ' || true)
  S2_BAD=$(printf '%s\n' "$S2_OUT" | grep -c '^FAIL ' || true)
fi
S2_MS=$(( $(now_ms) - S2_START ))
if [ "$S2_RC" -eq 0 ] && [ "$S2_PASS" -gt 0 ] && [ "$S2_BAD" -eq 0 ]; then
  S2_STATUS=PASS
  SUMMARY_LINES+=("② queue_board comment     $S2_STATUS  $S2_PASS/$S2_PASS  (${S2_MS}ms)")
  TOTAL_PASS=$((TOTAL_PASS + S2_PASS))
else
  S2_STATUS=FAIL; STEP_FAIL=1
  SUMMARY_LINES+=("② queue_board comment     $S2_STATUS  pass=$S2_PASS fail=$S2_BAD rc=$S2_RC  (${S2_MS}ms)")
  TOTAL_FAIL=$((TOTAL_FAIL + 1))
fi
echo "② queue_board comment 격리: $S2_STATUS  pass=$S2_PASS  fail=$S2_BAD  rc=$S2_RC  ${S2_MS}ms"
if [ "$S2_STATUS" = FAIL ]; then
  printf '%s\n' "$S2_OUT" | grep -E '^FAIL |TOTAL_FAILS|Traceback|Error' | head -15 | sed 's/^/    | /'
fi

# ────────────────────────────────────────────────────────────────────────────
# ③ role 필터(design_only 차단) 격리 샌드박스 (14) — 샌드박스 HOME/HERMES_HOME /tmp
# ────────────────────────────────────────────────────────────────────────────
if [ -f "$ROLE_TEST" ]; then ROLE_RUN="$ROLE_TEST"
elif [ -f "$ROLE_FALLBACK" ]; then ROLE_RUN="$ROLE_FALLBACK"; echo "  (note) role 테스트 사본 없음 → /tmp 원본 사용"
else ROLE_RUN=""; fi

S3_START=$(now_ms)
if [ -z "$ROLE_RUN" ]; then
  S3_RC=2; S3_OUT="role 테스트 파일 없음"; S3_PASS=0; S3_BAD=1
else
  S3_OUT=$(cd /tmp && timeout $T3_TIMEOUT python3 "$ROLE_RUN" "$QB" 2>&1)
  S3_RC=$?
  S3_PASS=$(printf '%s\n' "$S3_OUT" | grep -c '^PASS ' || true)
  S3_BAD=$(printf '%s\n' "$S3_OUT" | grep -c '^FAIL ' || true)
fi
S3_MS=$(( $(now_ms) - S3_START ))
if [ "$S3_RC" -eq 0 ] && [ "$S3_PASS" -gt 0 ] && [ "$S3_BAD" -eq 0 ]; then
  S3_STATUS=PASS
  SUMMARY_LINES+=("③ queue_board role        $S3_STATUS  $S3_PASS/$S3_PASS  (${S3_MS}ms)")
  TOTAL_PASS=$((TOTAL_PASS + S3_PASS))
else
  S3_STATUS=FAIL; STEP_FAIL=1
  SUMMARY_LINES+=("③ queue_board role        $S3_STATUS  pass=$S3_PASS fail=$S3_BAD rc=$S3_RC  (${S3_MS}ms)")
  TOTAL_FAIL=$((TOTAL_FAIL + 1))
fi
echo "③ queue_board role 샌드박스: $S3_STATUS  pass=$S3_PASS  fail=$S3_BAD  rc=$S3_RC  ${S3_MS}ms"
if [ "$S3_STATUS" = FAIL ]; then
  printf '%s\n' "$S3_OUT" | grep -E '^FAIL |TOTAL_FAILS|Traceback|Error' | head -15 | sed 's/^/    | /'
fi
fi  # FAST_RAN=0 (전수 스모크)

# ────────────────────────────────────────────────────────────────────────────
# ④ 영향도(blast-radius) 조사 — 0토큰 · 무네트워크 · 읽기전용
#    4-1 역참조(호출자) 스캔 (스크립트 + systemd user 유닛)
#    4-2 protected_core_hashes.json sha256 대조
#    4-3 0o444 권한
#    4-4 core_lock.py status --json  open_count == 0
#    4-5 load_gate.py JSON 계약 키 (allowed_wip/lane/express_lanes/hold_heavy)
#    4-6 queue_board.py comment·role 플래그 실재
# ────────────────────────────────────────────────────────────────────────────
S4_START=$(now_ms)
S4_OUT=$(CS67_TARGETS="$(IFS=,; echo "${TARGETS[*]}")" \
CS67_LOCK_STRICT="$LOCK_STRICT" \
CS67_HOME="$HOME_DIR" \
python3 - <<'PY'
import hashlib, json, os, re, shutil, stat, subprocess, sys

home = os.path.abspath(os.environ.get("CS67_HOME") or os.path.expanduser("~"))
hermes = os.path.join(home, ".hermes")
scripts = os.path.join(hermes, "scripts")
units_dir = os.path.join(home, ".config", "systemd", "user")
baseline_path = os.path.join(hermes, "protected_core_hashes.json")

raw = [t.strip() for t in os.environ.get("CS67_TARGETS", "").split(",") if t.strip()]
strict = os.environ.get("CS67_LOCK_STRICT", "0") == "1"


def to_path(t):
    if t.startswith("/") or t.startswith("~"):
        return os.path.abspath(os.path.expanduser(t))
    return os.path.abspath(os.path.join(scripts, t))


targets = [(os.path.basename(to_path(t)), to_path(t)) for t in raw]
counts = {"PASS": 0, "WARN": 0, "FAIL": 0}


def rep(kind, code, msg):
    counts[kind] += 1
    print("  [%s] %s — %s" % (kind, code, msg))


# ── 4-0 대상 파일 실재 ─────────────────────────────────────────────────────
missing = [n for n, p in targets if not os.path.isfile(p)]
if missing:
    rep("FAIL", "4-0 대상 파일", "없음: " + ", ".join(missing))
else:
    rep("PASS", "4-0 대상 파일", "%d개 실재 (%s)" % (len(targets), ", ".join(n for n, _ in targets)))

# ── 4-1 역참조(호출자) 스캔 ─────────────────────────────────────────────────
SKIP_DIRS = {
    "__pycache__", ".git", ".ruff_cache", "backups", "_backups", "backup", "backup_evidence",
    "archive_unused", "archive", "evidence", "_reports", "mobile_smoke_out", "ui_smoke_out",
    "knowledge_base", "support_recipes", "_staging", "_meta_loop_out", "queue_board_backup",
    "chart_cache", "chart",
}
RG_GLOBS = [
    "!**/__pycache__/**", "!**/.git/**", "!**/.ruff_cache/**",
    "!**/backups/**", "!**/_backups/**", "!**/backup/**", "!**/backup_evidence/**",
    "!**/archive_unused/**", "!**/archive/**", "!**/_archive*/**", "!**/_restore_bak*/**",
    "!**/evidence/**", "!**/_reports/**", "!**/mobile_smoke_out/**", "!**/ui_smoke_out/**",
    "!**/knowledge_base/**", "!**/support_recipes/**", "!**/_staging/**",
    "!**/_meta_loop_out/**", "!**/queue_board_backup/**", "!**/chart_cache/**", "!**/chart/**",
    "!*.bak*", "!*.orig", "!*.pre",
]
RG = shutil.which("rg")


def _skip(d):
    return d in SKIP_DIRS or d.startswith("_archive") or d.startswith("_restore_bak")


def scan_refs(word, root, exts):
    if not os.path.isdir(root):
        return []
    if RG:
        cmd = [RG, "-l", "-w", "--no-messages"]
        for e in exts:
            cmd += ["--glob", "*" + e]
        for g in RG_GLOBS:
            cmd += ["--glob", g]
        cmd += [word, root]
        r = subprocess.run(cmd, capture_output=True, text=True)
        return [ln for ln in r.stdout.splitlines() if ln.strip()]
    pat = re.compile(r"(?<![A-Za-z0-9_])" + re.escape(word) + r"(?![A-Za-z0-9_])")
    hits = []
    for dp, dn, fn in os.walk(root):
        dn[:] = [d for d in dn if not _skip(d)]
        for f in fn:
            if not any(f.endswith(e) for e in exts):
                continue
            if ".bak" in f or f.endswith((".orig", ".pre")):
                continue
            pth = os.path.join(dp, f)
            try:
                with open(pth, "r", errors="ignore") as fh:
                    data = fh.read()
            except OSError:
                continue
            if pat.search(data):
                hits.append(pth)
    return hits


if missing:
    pass  # 4-0 FAIL 로 이미 기록
else:
    ref_line = []
    for name, pth in targets:
        stem = name[:-3] if name.endswith(".py") else name
        sh = [h for h in scan_refs(stem, scripts, (".py", ".sh"))
              if os.path.abspath(h) != os.path.abspath(pth)]
        uu = scan_refs(stem, units_dir, (".service", ".timer"))
        ref_line.append("%s: 스크립트 %d · 유닛 %d" % (name, len(sh), len(uu)))
        print("        · %s ← 스크립트 %d개 · systemd 유닛 %d개" % (name, len(sh), len(uu)))
        if sh:
            rel = [os.path.relpath(h, scripts) for h in sorted(sh)]
            top = rel[:8]
            more = "" if len(rel) <= 8 else " … 외 %d" % (len(rel) - 8)
            print("          상위: " + ", ".join(top) + more)
        if uu:
            print("          유닛: " + ", ".join(os.path.basename(u) for u in sorted(uu)[:8]))
    rep("PASS", "4-1 역참조 스캔", " | ".join(ref_line))

# ── 4-2 보호 해시 ───────────────────────────────────────────────────────────
try:
    with open(baseline_path, encoding="utf-8") as fh:
        baseline = json.load(fh)
except Exception as exc:  # noqa: BLE001
    baseline = None
    rep("FAIL", "4-2 보호 해시", "기준선 읽기 실패: %s (%s)" % (baseline_path, type(exc).__name__))

if isinstance(baseline, dict):
    notes, bad = [], []
    for name, pth in targets:
        want = baseline.get(pth) or baseline.get(os.path.realpath(pth))
        if not want:
            notes.append("%s 미등재(비교 생략)" % name)
            continue
        try:
            got = hashlib.sha256(open(pth, "rb").read()).hexdigest()
        except OSError as exc:
            notes.append("%s 읽기실패(%s)" % (name, type(exc).__name__))
            bad.append(name)
            continue
        if got == want:
            notes.append("%s ✓(%s…)" % (name, got[:12]))
        else:
            notes.append("%s ✗(기대 %s… ≠ 실제 %s…)" % (name, want[:12], got[:12]))
            bad.append(name)
    rep("FAIL" if bad else "PASS", "4-2 보호 해시", " ; ".join(notes))

# ── 4-3 0o444 권한 ──────────────────────────────────────────────────────────
if not missing:
    notes, bad = [], []
    for name, pth in targets:
        m = stat.S_IMODE(os.stat(pth).st_mode)
        notes.append("%s %o" % (name, m))
        if m != 0o444:
            bad.append(name)
    rep("FAIL" if bad else "PASS", "4-3 444 권한", " · ".join(notes))

# ── 4-4 core_lock.py status --json  open_count == 0 ─────────────────────────
try:
    rr = subprocess.run([sys.executable, os.path.join(scripts, "core_lock.py"), "status", "--json"],
                        capture_output=True, text=True, timeout=60)
    lk = json.loads(rr.stdout)
    oc = int(lk.get("open_count", -1))
except Exception as exc:  # noqa: BLE001
    lk, oc = None, -1

if oc < 0 or not isinstance(lk, dict):
    rep("FAIL", "4-4 잠금(core_lock)", "status --json 실패")
else:
    opened = lk.get("open") or []
    tset = {os.path.realpath(p) for _, p in targets}
    tnames = {n for n, _ in targets}
    hit = [o for o in opened
           if os.path.realpath(str(o.get("file", ""))) in tset
           or os.path.basename(str(o.get("file", ""))) in tnames]
    names = ", ".join("%s(%s, %.0f분 남음)" % (
        os.path.basename(str(o.get("file", ""))), o.get("who", "?"),
        float(o.get("minutes_left") or 0)) for o in opened[:6])
    if oc == 0 and not opened:
        rep("PASS", "4-4 잠금(core_lock)", "open_count=0 (열린 파일 0)")
    elif hit:
        rep("FAIL", "4-4 잠금(core_lock)", "open_count=%d — 대상 파일 열림: %s" % (oc, names))
    elif strict:
        rep("FAIL", "4-4 잠금(core_lock)", "open_count=%d (--lock-strict): %s" % (oc, names))
    else:
        rep("WARN", "4-4 잠금(core_lock)",
            "open_count=%d — 대상 파일 열림 0, 타 슬롯 무관 파일: %s (--lock-strict 시 실패)" % (oc, names))

# ── 4-5 load_gate.py JSON 계약 키 ───────────────────────────────────────────
if any(n == "load_gate.py" for n, _ in targets) and not missing:
    snippet = (
        "import sys, json, types; sys.path.insert(0, sys.argv[1]); import load_gate; "
        "load_gate._lt = types.SimpleNamespace(log_event=lambda *a, **k: None); "
        "g = load_gate.check(persist=False); "
        "ks = ['allowed_wip','lane','express_lanes','hold_heavy']; "
        "print(json.dumps({'present': {k: (k in g) for k in ks}, "
        "'values': {k: g.get(k) for k in ks}}, ensure_ascii=False))"
    )
    env = dict(os.environ)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    r = subprocess.run([sys.executable, "-c", snippet, scripts], capture_output=True,
                       text=True, timeout=60, cwd="/tmp", env=env)
    try:
        d = json.loads(r.stdout.strip().splitlines()[-1])
        ok = all(d["present"].values())
        vals = " ".join("%s=%s" % (k, d["values"].get(k))
                        for k in ("allowed_wip", "lane", "express_lanes", "hold_heavy"))
        rep("PASS" if ok else "FAIL", "4-5 load_gate 계약 키",
            "%s  (4/4 %s)" % (vals, "실재" if ok else "누락:" + str([k for k, v in d["present"].items() if not v])))
    except Exception as exc:  # noqa: BLE001
        rep("FAIL", "4-5 load_gate 계약 키",
            "check(persist=False) 실패: rc=%s %s" % (r.returncode, (r.stderr or "")[-200:].replace("\n", " ")))

# ── 4-6 queue_board.py comment·role 플래그 실재 ─────────────────────────────
qb_targets = [p for n, p in targets if n == "queue_board.py" and os.path.isfile(p)]
if qb_targets:
    try:
        with open(qb_targets[0], encoding="utf-8", errors="ignore") as fh:
            src = fh.read()
    except OSError:
        src = ""
    marks = [("QB_COMMENT_V1", "QB_COMMENT_V1"), ('add_parser("comment")', 'add_parser("comment"'),
             ("QB_ROLE_FILTER_V1", "QB_ROLE_FILTER_V1"), ("design_only_cannot_claim_exec", "design_only_cannot_claim_exec")]
    miss = [lab for lab, s in marks if s not in src]
    if miss:
        rep("FAIL", "4-6 queue_board 계약 플래그", "누락: " + ", ".join(miss))
    else:
        rep("PASS", "4-6 queue_board 계약 플래그",
            "4/4 실재: " + ", ".join(s for _, s in marks))

print("  ── ④ 영향도 요약: PASS %d · WARN %d · FAIL %d ──" % (counts["PASS"], counts["WARN"], counts["FAIL"]))
sys.exit(0 if counts["FAIL"] == 0 else 1)
PY
)
S4_RC=$?
S4_MS=$(( $(now_ms) - S4_START ))
printf '%s\n' "$S4_OUT"
S4_SUM=$(printf '%s\n' "$S4_OUT" | grep -E '④ 영향도 요약' | sed 's/.*요약: //; s/ ── *$//' | tail -1)

# ────────────────────────────────────────────────────────────────────────────
# ⑥ 회귀 래치(261227-455) — 한 번 고친 핵심 버그가 다시 돌아오지 않았는지 읽기전용 확인
#    정본 목록: ~/.hermes/state/regression_latch.json · 검증: scripts/regression_latch.py
#    롤백: REGRESSION_LATCH_V1=0 (⑥ 생략, 기존 ①②③④ 결과 그대로)
# ────────────────────────────────────────────────────────────────────────────
LATCH_STATUS=SKIP; LATCH_SUM="skipped"; LATCH_MS=0; LATCH_RC=0
LATCH_SCRIPT="$SCRIPTS/regression_latch.py"
LATCH_FILE="$HERMES/state/regression_latch.json"
if [ "${REGRESSION_LATCH_V1:-1}" != "0" ] && [ -f "$LATCH_SCRIPT" ] && [ -f "$LATCH_FILE" ]; then
  L6_START=$(now_ms)
  L6_OUT=$(cd /tmp && timeout 45 python3 "$LATCH_SCRIPT" check 2>&1); LATCH_RC=$?
  LATCH_MS=$(( $(now_ms) - L6_START ))
  LATCH_SUM=$(printf '%s\n' "$L6_OUT" | grep '^REGRESSION_LATCH ' | tail -1 | sed 's/^REGRESSION_LATCH //')
  [ -n "$LATCH_SUM" ] || LATCH_SUM="rc=$LATCH_RC"
  if [ "$LATCH_RC" -eq 0 ]; then LATCH_STATUS=PASS; else LATCH_STATUS=FAIL; STEP_FAIL=1; fi
  echo "⑥ 회귀 래치(regression_latch): $LATCH_STATUS  $LATCH_SUM  (${LATCH_MS}ms)"
  if [ "$LATCH_STATUS" = FAIL ]; then
    printf '%s\n' "$L6_OUT" | grep -E '^FAIL |Traceback|Error' | head -10 | sed 's/^/    | /'
  fi
fi

TOTAL_MS=$(( $(now_ms) - START_MS ))
if [ "$S4_RC" -eq 0 ]; then S4_STATUS=PASS; else S4_STATUS=FAIL; STEP_FAIL=1; fi

echo ""
echo "════════════════════════════════════════════════════════════════"
echo " 결과 요약  ($(date '+%Y-%m-%d %H:%M:%S %Z'))"
for ln in "${SUMMARY_LINES[@]}"; do echo "   $ln"; done
if [ "$S4_RC" -eq 0 ]; then
  echo "   ④ 영향도(blast-radius)   PASS   ${S4_SUM}  (${S4_MS}ms)"
else
  echo "   ④ 영향도(blast-radius)   FAIL   ${S4_SUM}  (${S4_MS}ms)"
fi
if [ "$LATCH_STATUS" != "SKIP" ]; then
  echo "   ⑥ 회귀 래치(261227-455)   $LATCH_STATUS   ${LATCH_SUM}  (${LATCH_MS}ms)"
fi
echo "   ────────────────────────────────────────────────────────────"
echo "   테스트 합계: ${TOTAL_PASS} PASS / ${TOTAL_FAIL} FAIL   (mode=$([ "$FAST_MODE" -eq 1 ] && echo FAST || echo FULL) · load_gate ${S1_PASS:-0} + comment ${S2_PASS:-0} + role ${S3_PASS:-0} + noshadow ${S5_PASS:-0} 실측)"
echo "   총 소요 시간: ${TOTAL_MS}ms ($(awk -v ms="$TOTAL_MS" 'BEGIN{printf "%.1fs", ms/1000}'))"
if [ "$STEP_FAIL" -eq 0 ]; then echo "EXIT=0"; else echo "EXIT=1"; fi
echo "════════════════════════════════════════════════════════════════"
if [ -n "$FAST_SHARE_DIR" ]; then rmdir "$FAST_SHARE_DIR" 2>/dev/null || true; fi
# ────────────────────────────────────────────────────────────────────────────
# ⑤ 조사 결과 자동 저장 (261227 · 지우님 #52234) — 무비대화, 마지막 요약 1건 덮어쓰기
#    ~/.hermes/state/receipts/core_smoke_last.json  (+ core_smoke_last.log)
#    롤백: CORE_SMOKE_AUTOSAVE_V1=0. 기록 실패해도 종료코드는 그대로(비차단).
# ────────────────────────────────────────────────────────────────────────────
if [ "${CORE_SMOKE_AUTOSAVE_V1:-1}" != "0" ]; then
  RECEIPTS_DIR="$HERMES/state/receipts"
  LAST_JSON="$RECEIPTS_DIR/core_smoke_last.json"
  LAST_LOG="$RECEIPTS_DIR/core_smoke_last.log"
  mkdir -p "$RECEIPTS_DIR" 2>/dev/null || true
  CS_STATUS=PASS; [ "$STEP_FAIL" -eq 0 ] || CS_STATUS=FAIL
  CS_SUMMARY=$(printf '%s\n' \
    "결과 요약 ($(date '+%Y-%m-%d %H:%M:%S %Z'))" \
    "${SUMMARY_LINES[@]}" \
    "④b no-shadow/3초기동   ${S5_STATUS:-SKIP}   pass=${S5_PASS:-0} fail=${S5_BAD:-0}  (${S5_MS:-0}ms)" \
    "④ 영향도(blast-radius)   $S4_STATUS   $S4_SUM  (${S4_MS}ms)" \
    "⑥ 회귀 래치(261227-455)   $LATCH_STATUS   ${LATCH_SUM}  (${LATCH_MS}ms)" \
    "테스트 합계: ${TOTAL_PASS} PASS / ${TOTAL_FAIL} FAIL   (mode=$([ "$FAST_MODE" -eq 1 ] && echo FAST || echo FULL))" \
    "총 소요 시간: ${TOTAL_MS}ms" \
    "EXIT=$STEP_FAIL")
  printf '%s\n' "$CS_SUMMARY" > "$LAST_LOG" 2>/dev/null || true
  CS_OUT="$LAST_JSON" CS_LOG="$LAST_LOG" CS_SAVED_AT="$(date '+%Y-%m-%dT%H:%M:%S%z')" \
  CS_HOST="$(hostname)" CS_STATUS="$CS_STATUS" CS_EXIT="$STEP_FAIL" \
  CS_FAST="$FAST_MODE" \
  CS_TOTAL_PASS="$TOTAL_PASS" CS_TOTAL_FAIL="$TOTAL_FAIL" CS_TOTAL_MS="$TOTAL_MS" \
  CS_TARGETS="$(IFS=,; echo "${TARGETS[*]}")" CS_LOCK_STRICT="$LOCK_STRICT" \
  CS_S1_STATUS="$S1_STATUS" CS_S1_PASS="${S1_PASS:-0}" CS_S1_BAD="${S1_BAD:-0}" CS_S1_RC="${S1_RC:-0}" CS_S1_MS="${S1_MS:-0}" \
  CS_S2_STATUS="$S2_STATUS" CS_S2_PASS="${S2_PASS:-0}" CS_S2_BAD="${S2_BAD:-0}" CS_S2_RC="${S2_RC:-0}" CS_S2_MS="${S2_MS:-0}" \
  CS_S3_STATUS="$S3_STATUS" CS_S3_PASS="${S3_PASS:-0}" CS_S3_BAD="${S3_BAD:-0}" CS_S3_RC="${S3_RC:-0}" CS_S3_MS="${S3_MS:-0}" \
  CS_S4_STATUS="$S4_STATUS" CS_S4_SUM="$S4_SUM" CS_S4_RC="${S4_RC:-0}" CS_S4_MS="${S4_MS:-0}" \
  CS_S5_STATUS="${S5_STATUS:-SKIP}" CS_S5_PASS="${S5_PASS:-0}" CS_S5_BAD="${S5_BAD:-0}" CS_S5_RC="${S5_RC:-0}" CS_S5_MS="${S5_MS:-0}" \
  CS_S6_STATUS="$LATCH_STATUS" CS_S6_SUM="$LATCH_SUM" CS_S6_RC="${LATCH_RC:-0}" CS_S6_MS="${LATCH_MS:-0}" \
  CS_SUMMARY="$CS_SUMMARY" \
  PYTHONDONTWRITEBYTECODE=1 python3 - <<'PY' 2>/dev/null || true
import json, os, time
e = os.environ
def _i(k):
    try:
        return int(str(e.get(k, "0")).strip() or 0)
    except Exception:
        return 0
doc = {
    "schema": "core_smoke_last_v1",
    "ticket_ref": "#52234",
    "script": "core_scenario_smoke.sh",
    "saved_at": e.get("CS_SAVED_AT", ""),
    "saved_epoch": int(time.time()),
    "host": e.get("CS_HOST", ""),
    "fast_mode": str(e.get("CS_FAST", "0")) == "1",
    "status": e.get("CS_STATUS", ""),
    "exit": _i("CS_EXIT"),
    "total_pass": _i("CS_TOTAL_PASS"),
    "total_fail": _i("CS_TOTAL_FAIL"),
    "total_ms": _i("CS_TOTAL_MS"),
    "targets": [t for t in (e.get("CS_TARGETS", "") or "").split(",") if t],
    "lock_strict": e.get("CS_LOCK_STRICT", "0") == "1",
    "steps": {
        "load_gate": {"status": e.get("CS_S1_STATUS", ""), "pass": _i("CS_S1_PASS"), "fail": _i("CS_S1_BAD"),
                      "rc": _i("CS_S1_RC"), "ms": _i("CS_S1_MS")},
        "comment": {"status": e.get("CS_S2_STATUS", ""), "pass": _i("CS_S2_PASS"), "fail": _i("CS_S2_BAD"),
                    "rc": _i("CS_S2_RC"), "ms": _i("CS_S2_MS")},
        "role": {"status": e.get("CS_S3_STATUS", ""), "pass": _i("CS_S3_PASS"), "fail": _i("CS_S3_BAD"),
                 "rc": _i("CS_S3_RC"), "ms": _i("CS_S3_MS")},
        "noshadow": {"status": e.get("CS_S5_STATUS", ""), "pass": _i("CS_S5_PASS"), "fail": _i("CS_S5_BAD"),
                     "rc": _i("CS_S5_RC"), "ms": _i("CS_S5_MS")},
        "blast_radius": {"status": e.get("CS_S4_STATUS", ""), "summary": e.get("CS_S4_SUM", ""),
                         "rc": _i("CS_S4_RC"), "ms": _i("CS_S4_MS")},
        "regression_latch": {"status": e.get("CS_S6_STATUS", ""), "summary": e.get("CS_S6_SUM", ""),
                             "rc": _i("CS_S6_RC"), "ms": _i("CS_S6_MS")},
    },
    "summary_lines": [ln for ln in (e.get("CS_SUMMARY", "") or "").splitlines() if ln.strip()],
    "log_file": e.get("CS_LOG", ""),
}
out = e.get("CS_OUT", "")
if out:
    tmp = out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(doc, fh, ensure_ascii=False, indent=1)
        fh.write("\n")
    os.replace(tmp, out)
PY
fi
if [ -n "$FAST_SHARE_DIR" ]; then rmdir "$FAST_SHARE_DIR" 2>/dev/null || true; fi
exit "$STEP_FAIL"
