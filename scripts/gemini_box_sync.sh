#!/bin/bash
# 261221 muse_4 갈래A 수리: 드라이브 제미나이_함 -> NAS 공유/제미나이_함 동기화
# - rc를 명령 직후 캡처한다. $(date) 뒤 $?는 date의 rc라 항상 0이던 성공 위장 제거.
# - 실패 시 #긴급비상 알림(상태 전이 또는 1시간 간격만, 스팸 방지), 복구 시 #총괄 알림.
# - 마운트 실패도 성공(exit 0)으로 숨기지 않는다.
# - 상위 폴더 .md.md 복제 정리: .md와 동일하면 아카이브, 짝이 없으면 .md로 정본화.
set -uo pipefail
DST=/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함
LOG=/home/fred9303/.hermes/logs/gemini_box_sync.log
STATE=/home/fred9303/.hermes/state/gemini_box_sync_alert.json
BUS=/home/fred9303/.hermes/scripts/team_bus.py
mkdir -p "$(dirname "$LOG")" "$(dirname "$STATE")"

alert() { # $1=topic $2=msg $3=kind
  /usr/bin/python3 "$BUS" send "$1" "$2" --from muse_4 --kind "$3" >> "$LOG" 2>&1 || true
}
# 상태 기록 + 알림 필요 여부 판정 (fail 전이/1시간 경과 시에만 긴급 알림)
decide() { # $1=ok|fail $2=rc ; 출력: alert|recover|none
  /usr/bin/python3 - "$STATE" "$1" "$2" <<'PY'
import json, pathlib, sys, time
p = pathlib.Path(sys.argv[1]); status = sys.argv[2]; rc = sys.argv[3]
try: st = json.loads(p.read_text())
except Exception: st = {}
now = int(time.time()); prev = st.get("status", "")
out = "none"
if status == "fail" and (prev != "fail" or now - int(st.get("last_alert", 0)) >= 3600):
    out = "alert"; st["last_alert"] = now
if status == "ok" and prev == "fail":
    out = "recover"
st.update({"status": status, "rc": rc, "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z")})
p.write_text(json.dumps(st, ensure_ascii=False), encoding="utf-8")
print(out)
PY
}

if ! mountpoint -q /mnt/nas_10tb; then
  echo "$(date -Is) sync rc=1 reason=nas_not_mounted" >> "$LOG"
  [ "$(decide fail 1)" = "alert" ] && alert "#긴급비상" "[제미나이_함 동기화 실패] NAS 미마운트로 동기화 불가 (rc=1). 로그: gemini_box_sync.log" wake
  exit 1
fi
mkdir -p "$DST"
nice -n 15 rclone copy gemini_box: "$DST" --drive-export-formats md --max-age 7d --timeout 120s >> "$LOG" 2>&1
RC=$?
echo "$(date -Is) sync rc=$RC" >> "$LOG"
if [ "$RC" -ne 0 ]; then
  [ "$(decide fail "$RC")" = "alert" ] && alert "#긴급비상" "[제미나이_함 동기화 실패] rclone rc=$RC (gemini_box 원격/인증 확인 필요). 로그: gemini_box_sync.log" wake
  exit "$RC"
fi
# .md.md 복제 정리 (상위 폴더만; 하위 반영완료/ 등은 동기화 원본 명명이라 건드리지 않음)
/usr/bin/python3 - "$DST" >> "$LOG" 2>&1 <<'PY'
import os, pathlib, subprocess, sys, time
D = pathlib.Path(sys.argv[1])
arch = D / "_복제아카이브_20261221"
# MDMD_CLEANUP_V1=0: stop this archive mutator; never restore destructive cleanup.
if os.environ.get("MDMD_CLEANUP_V1", "1") == "0":
    print(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} mdmd_cleanup skipped MDMD_CLEANUP_V1=0")
    sys.exit(0)
moved = renamed = kept = collision = 0

def no_clobber_move(src, dst):
    # Same-volume archive only; mv -n protects a destination racing this check.
    if os.path.lexists(dst):
        return False
    run = subprocess.run(["mv", "-n", "--", str(src), str(dst)], check=False)
    if run.returncode != 0:
        raise OSError(f"archive move failed rc={run.returncode}: {src.name}")
    return not os.path.lexists(src) and dst.is_file()

for p in sorted(D.glob("*.md.md")):
    sib = D / p.name[:-3]
    if p.is_symlink() or not p.is_file() or sib.is_symlink():
        kept += 1
        continue
    if sib.exists() and sib.is_file() and sib.read_bytes() == p.read_bytes():
        arch.mkdir(exist_ok=True)
        dst = arch / p.name
        if no_clobber_move(p, dst):
            moved += 1
        else:
            collision += 1  # even byte-identical destination: preserve source; delete=0
    elif not os.path.lexists(sib):
        if no_clobber_move(p, sib):
            renamed += 1
        else:
            collision += 1
    else:
        kept += 1  # 내용 다른 짝은 임의로 지우지 않고 남겨 경고로 드러낸다
print(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} mdmd_cleanup archived={moved} renamed={renamed} kept_diff={kept} skipped_collision={collision} delete=0")
PY
PRC=$?
echo "$(date -Is) mdmd_cleanup rc=$PRC" >> "$LOG"
if [ "$PRC" -ne 0 ]; then
  [ "$(decide fail "$PRC")" = "alert" ] && alert "#긴급비상" "[제미나이_함 복제 정리 실패] rc=$PRC. 로그: gemini_box_sync.log" wake
  exit "$PRC"
fi
# 261224-ASK-GC-AUTO: 실제 독립 review receipt 없으므로 안전 관측 전용 (delete=0)
# - 별도 타이머·데몬·스크립트 없이 이 동기화 주기에 인라인으로 붙는다 (L4 스크립트 수 증가 0)
# - 오프 스위치: ARTIFACT_GC_AUTO=0 → 1초 안전 no-op. 현재 관측만; 이관/재시도 0건.
# - 이관 로그(JSONL, 원위치 복구용): ~/.hermes/state/gemini_ask_gc/moves.jsonl
#   복구(1건): rclone moveto "gemini_box:<to_path>" "gemini_box:<from_path>"
# - 독립 review receipt/Drive revision+request/reply hash 결속 미확인: observe-only, 실제 이관 0건. ARTIFACT_GC_AUTO=0은 안전 no-op.
if [ "${ARTIFACT_GC_AUTO:-1}" = "0" ]; then
  echo "$(date -Is) ask_gc skipped ARTIFACT_GC_AUTO=0" >> "$LOG"
else
  /usr/bin/python3 - >> "$LOG" 2>&1 <<'PYASKGC'
import json, pathlib, time

STATE_DIR = pathlib.Path.home() / ".hermes/state"

def read_existing(path):
    try:
        with path.open("rb") as fp:
            data = fp.read(2_000_001)
        if len(data) > 2_000_000:
            return {}
        item = json.loads(data)
        return item if isinstance(item, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}

def observe(state_dir=STATE_DIR):
    # Existing advice/triage records contain no independently authenticated
    # Drive revision + request/reply hash receipt. No move may be authorized.
    # Keep all existing state/manifest bytes intact, including prior failures.
    # Avoid repeating the recursive Drive listing and path-mode move entirely.
    advice = read_existing(state_dir / "gemini_advice_state.json").get("requests", {})
    triage = read_existing(state_dir / "gemini_reply_triage.json").get("processed", {})
    previous = read_existing(state_dir / "gemini_ask_gc/last_run.json")
    advice = advice if isinstance(advice, dict) else {}
    triage = triage if isinstance(triage, dict) else {}
    claimed = sum(isinstance(r, dict) and r.get("status") == "verified" for r in advice.values())
    print("[ask_gc] OBSERVE_ONLY independent_receipt_source_unavailable "
          f"advice_records={len(advice)} claimed_verified={claimed} triage_records={len(triage)} "
          f"previous_apply_errors={previous.get('errors', 'unknown')} "
          "verified=0 moved=0 drive_list=0 rclone_move=0 delete=0")
    return {"mode": "observe_only", "verified": 0, "moved": 0, "drive_list_calls": 0,
            "rclone_move_calls": 0, "delete_count": 0, "claimed_verified": claimed}

if __name__ == "__main__":
    observe()
PYASKGC
  GCR=$?
  echo "$(date -Is) ask_gc rc=$GCR" >> "$LOG"
fi
# 261225-TOKEN-QUALITY-3X: DELIVERY_* 0원 선검수 — AI 호출 전 자동 판정 (새 스크립트 0개, 인라인 흡수)
# ① 빈 파일(0B/3B) ② 금지어 ③ SHA-256 중복 ④ PNG/SVG 헤더·해상도
# 결과: ~/.hermes/state/gemini_delivery_precheck.json / 끄기: DELIVERY_PRECHECK=0
if [ "${DELIVERY_PRECHECK:-1}" = "0" ]; then
  echo "$(date -Is) delivery_precheck skipped DELIVERY_PRECHECK=0" >> "$LOG"
else
  /usr/bin/python3 - "$DST" >> "$LOG" 2>&1 <<'PYPRECHECK'
import hashlib, json, os, re, struct, sys, time

D = sys.argv[1]
STATE = os.path.expanduser("~/.hermes/state/gemini_delivery_precheck.json")
FORBID = ["김유경", "아내", "남편", "와이프", "2호선 기관사", "tail.net"]
IP_RE = re.compile(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])")
MIN_SIDE = 64  # 122탄 뼈대 SVG 240x160 은 정상 → 64 미만만 비정상
TEXT_EXT = (".svg", ".md", ".txt", ".json", ".html", ".css", ".js")

def text_of(p, ext):
    if ext in TEXT_EXT:
        try:
            return open(p, "rb").read(2_000_000).decode("utf-8", "ignore")
        except OSError:
            return ""
    return ""

def png_size(p):
    try:
        with open(p, "rb") as fh:
            head = fh.read(24)
    except OSError:
        return None
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        return None
    w, h = struct.unpack(">II", head[16:24])
    return (w, h)

def svg_info(p):
    t = text_of(p, ".svg")
    if "<svg" not in t:
        return None
    m = re.search(r'viewBox\s*=\s*["\']\s*[-\d.]+\s+[-\d.]+\s+([\d.]+)\s+([\d.]+)', t)
    if m:
        return (float(m.group(1)), float(m.group(2)))
    m = re.search(r'<svg[^>]*\bwidth\s*=\s*["\']\s*([\d.]+)', t)
    if m:
        return (float(m.group(1)), 0.0)
    return (0.0, 0.0)

def main():
    files = sorted(f for f in os.listdir(D) if f.startswith("DELIVERY_") and os.path.isfile(os.path.join(D, f)))
    seen = {}
    out = []
    for f in files:
        p = os.path.join(D, f)
        ext = os.path.splitext(f)[1].lower()
        size = os.path.getsize(p)
        reasons = []
        if size <= 3:
            reasons.append("빈 파일(%dB)" % size)
        if ext == ".png" and size > 3:
            wh = png_size(p)
            if wh is None:
                reasons.append("PNG 헤더 아님")
            elif min(wh) < MIN_SIDE:
                reasons.append("해상도 작음 %dx%d" % wh)
        elif ext == ".svg" and size > 3:
            info = svg_info(p)
            if info is None:
                reasons.append("SVG <svg> 태그 없음")
            elif info[0] <= 0:
                reasons.append("SVG viewBox/width 없음")
            elif min(info) < MIN_SIDE:
                reasons.append("SVG 크기 작음 %sx%s" % (info[0], info[1]))
        for w in FORBID:
            if w in f:
                reasons.append("파일명 금지어 '%s'" % w)
        txt = text_of(p, ext)
        if txt:
            for w in FORBID:
                if w in txt:
                    reasons.append("금지어 '%s'" % w)
            if IP_RE.search(txt):
                reasons.append("IP 주소")
        if size > 3:
            h = hashlib.sha256(open(p, "rb").read()).hexdigest()
            if h in seen:
                reasons.append("SHA-256 중복(%s)" % seen[h][:48])
            else:
                seen[h] = f
        out.append({"file": f, "bytes": size, "verdict": "REJECT" if reasons else "READY_FOR_EYECHECK",
                    "reasons": sorted(set(reasons))})
    n_rej = sum(1 for x in out if x["verdict"] == "REJECT")
    st = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"), "dir": D, "deliveries": len(out),
          "ready": len(out) - n_rej, "reject": n_rej, "items": out}
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        tmp = STATE + ".tmp"
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(st, fh, ensure_ascii=False, indent=1)
        os.replace(tmp, STATE)
    except OSError as e:
        print("[delivery_precheck] state write err %s" % e)
    print("[delivery_precheck] %s deliveries=%d ready=%d reject=%d" % (st["ts"], len(out), len(out) - n_rej, n_rej))
    for x in out:
        if x["verdict"] == "REJECT":
            print("  REJECT %s :: %s" % (x["file"], "; ".join(x["reasons"])))
    return 0

raise SystemExit(main())
PYPRECHECK
  PCR=$?
  echo "$(date -Is) delivery_precheck rc=$PCR" >> "$LOG"
fi
[ "$(decide ok 0)" = "recover" ] && alert "#총괄" "[제미나이_함 동기화 복구] rclone rc=0 실측 확인." info
exit 0
