#!/bin/bash
# 261221 muse_4 갈래A 수리: 드라이브 제미나이_함 -> NAS 공유/제미나이_함 동기화
# - rc를 명령 직후 캡처한다. $(date) 뒤 $?는 date의 rc라 항상 0이던 성공 위장 제거.
# - 실패 시 #긴급비상 알림(상태 전이 또는 1시간 간격만, 스팸 방지), 복구 시 #총괄 알림.
# - 마운트 실패도 성공(exit 0)으로 숨기지 않는다.
# - 상위 폴더 .md.md 복제 정리: .md와 동일하면 아카이브, 짝이 없으면 .md로 정본화.
set -uo pipefail
DST=/mnt/nas_10tb/hermes/04_에이전트_협업/공유/제미나이_함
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
import pathlib, shutil, sys, time
D = pathlib.Path(sys.argv[1])
arch = D / "_복제아카이브_20261221"
moved = renamed = kept = 0
for p in sorted(D.glob("*.md.md")):
    sib = D / p.name[:-3]
    if sib.exists() and sib.read_bytes() == p.read_bytes():
        arch.mkdir(exist_ok=True)
        dst = arch / p.name
        if dst.exists() and dst.read_bytes() == p.read_bytes():
            p.unlink()  # 아카이브에 동일본 이미 있음(반복 동기화 재다운로드분)
        else:
            shutil.move(str(p), str(dst))
        moved += 1
    elif not sib.exists():
        p.rename(sib); renamed += 1
    else:
        kept += 1  # 내용 다른 짝은 임의로 지우지 않고 남겨 경고로 드러낸다
print(f"{time.strftime('%Y-%m-%dT%H:%M:%S%z')} mdmd_cleanup archived={moved} renamed={renamed} kept_diff={kept}")
PY
PRC=$?
echo "$(date -Is) mdmd_cleanup rc=$PRC" >> "$LOG"
if [ "$PRC" -ne 0 ]; then
  [ "$(decide fail "$PRC")" = "alert" ] && alert "#긴급비상" "[제미나이_함 복제 정리 실패] rc=$PRC. 로그: gemini_box_sync.log" wake
  exit "$PRC"
fi
# 261224-ASK-GC-AUTO: 검증된 REPLY_가 있는 완료 ASK_ → 반영완료/ 자동 이관 GC (delete=0)
# - 별도 타이머·데몬·스크립트 없이 이 동기화 주기에 인라인으로 붙는다 (L4 스크립트 수 증가 0)
# - 오프 스위치: ARTIFACT_GC_AUTO=0 → 1초 no-op (롤백). 미리보기: ASK_GC_DRY=1, 회당 상한: ASK_GC_LIMIT(기본 20)
# - 이관 로그(JSONL, 원위치 복구용): ~/.hermes/state/gemini_ask_gc/moves.jsonl
#   복구(1건): rclone moveto "gemini_box:<to_path>" "gemini_box:<from_path>"
# - 검증 기준: 같은 이름의 REPLY_ 존재 + NAS 미러 내용 >3B(0B·3B BOM 빈 문서 제외) + 반영완료/에 같은 이름 없음
if [ "${ARTIFACT_GC_AUTO:-1}" = "0" ]; then
  echo "$(date -Is) ask_gc skipped ARTIFACT_GC_AUTO=0" >> "$LOG"
else
  /usr/bin/python3 - >> "$LOG" 2>&1 <<'PYASKGC'

import json, os, subprocess, time

REMOTE = "gemini_box:"
NAS = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/제미나이_함"
DONE_DIR = "반영완료"
INBOX_DIRS = ("", "사내연락망_질문답변/")
LOG_DIR = os.path.expanduser("~/.hermes/state/gemini_ask_gc")
LOG = os.path.join(LOG_DIR, "moves.jsonl")
STATE = os.path.join(LOG_DIR, "last_run.json")
MIN_REPLY_BYTES = 4
LIMIT = int(os.environ.get("ASK_GC_LIMIT", "20") or 20)
DRY = os.environ.get("ASK_GC_DRY", "0") == "1"


def now_iso():
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def norm(name):
    n = name
    while True:
        if n.endswith(".md"):
            n = n[:-3]
        elif n.endswith(".docx"):
            n = n[:-5]
        else:
            return n


def rclone(args, timeout=120):
    return subprocess.run(["rclone"] + args, capture_output=True, text=True, timeout=timeout)


def list_drive():
    p = rclone(["lsjson", "-R", "--files-only", "--drive-export-formats", "md", REMOTE], timeout=120)
    if p.returncode != 0:
        raise RuntimeError("rclone lsjson rc=%d %s" % (p.returncode, (p.stderr or p.stdout or "")[:200]))
    return json.loads(p.stdout or "[]")


def reply_bytes(rel):
    fp = os.path.join(NAS, rel)
    try:
        return os.path.getsize(fp)
    except OSError:
        pass
    try:
        p = subprocess.run(["rclone", "cat", "--drive-export-formats", "md", REMOTE + rel],
                           capture_output=True, timeout=30)
        if p.returncode == 0:
            return len(p.stdout)
    except Exception:
        pass
    return None


def main():
    t0 = time.time()
    files = list_drive()
    reply_by_key = {}
    for f in files:
        bn = f.get("Name", "")
        if bn.startswith("REPLY_"):
            reply_by_key.setdefault(norm(bn), []).append(f)
    done_paths = set(f["Path"] for f in files if f.get("Path", "").startswith(DONE_DIR + "/"))
    inbox = []
    seen = set()
    for f in files:
        p = f.get("Path", "")
        for d in INBOX_DIRS:
            if p.startswith(d + "ASK_") and "/" not in p[len(d):]:
                fid = f.get("ID") or p
                if fid not in seen:
                    seen.add(fid)
                    inbox.append(f)
                break
    verified, no_reply, empty_reply, dest_exists = [], 0, 0, 0
    for a in inbox:
        base = norm(a["Name"])
        cands = reply_by_key.get("REPLY_" + base, []) + reply_by_key.get("REPLY_" + base[4:], [])
        if not cands:
            no_reply += 1
            continue
        best = None
        for r in cands:
            n = reply_bytes(r["Path"])
            if n is not None and n > MIN_REPLY_BYTES and (best is None or n > best[0]):
                best = (n, r)
        if best is None:
            empty_reply += 1
            continue
        dn = os.path.basename(a["Path"])
        if (DONE_DIR + "/" + dn) in done_paths:
            dest_exists += 1
            continue
        verified.append({"ask": a, "reply": best[1], "n": best[0], "dest": dn})
    used = set(done_paths)
    for v in verified:
        if (DONE_DIR + "/" + v["dest"]) in used:
            d = v["ask"]["Path"].rsplit("/", 1)[0] if "/" in v["ask"]["Path"] else "root"
            stem, ext = os.path.splitext(v["dest"])
            v["dest"] = "%s__중복_%s%s" % (stem, d.replace("/", "_"), ext)
            v["renamed"] = True
        used.add(DONE_DIR + "/" + v["dest"])
    todo = verified[:LIMIT] if LIMIT else verified
    moved = errors = 0
    total_before = len(files)
    for v in todo:
        a = v["ask"]
        if DRY:
            print("  DRY MOVE %s -> %s/%s (reply %s %dB)" % (a["Path"], DONE_DIR, v["dest"], v["reply"].get("ID"), v["n"]))
            continue
        p = rclone(["moveto", REMOTE + a["Path"], REMOTE + DONE_DIR + "/" + v["dest"], "--timeout", "60s"], timeout=120)
        if p.returncode != 0:
            errors += 1
            print("  ERR %s %s" % (a["Path"], (p.stderr or p.stdout or "").strip()[:120]))
            continue
        r = v["reply"]
        ms = "no_nas_src"
        src = os.path.join(NAS, a["Path"])
        dst = os.path.join(NAS, DONE_DIR, v["dest"])
        if os.path.isfile(src):
            if os.path.exists(dst):
                ms = "nas_dest_exists"
            else:
                try:
                    os.makedirs(os.path.dirname(dst), exist_ok=True)
                    os.replace(src, dst)
                    ms = "ok"
                except OSError as e:
                    ms = "err:%s" % e
        os.makedirs(LOG_DIR, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": now_iso(), "ask_id": a.get("ID"), "ask_name": a["Name"],
                                 "from_path": a["Path"], "to_path": DONE_DIR + "/" + v["dest"],
                                 "renamed": bool(v.get("renamed")), "reply_id": r.get("ID"),
                                 "reply_name": r.get("Name"), "reply_md_bytes": v["n"],
                                 "nas_mirror": ms}, ensure_ascii=False) + "\n")
        moved += 1
    total_after = None
    if moved and not DRY:
        try:
            total_after = len(list_drive())
        except Exception as e:
            total_after = "ERR:%s" % e
    os.makedirs(LOG_DIR, exist_ok=True)
    st = {"ts": now_iso(), "apply": not DRY, "limit": LIMIT, "inbox_asks": len(inbox), "verified": len(verified),
          "moved": moved, "skipped_limit": len(verified) - len(todo), "excluded_no_reply": no_reply,
          "excluded_empty_reply": empty_reply, "excluded_dest_exists": dest_exists, "errors": errors,
          "total_files_before": total_before, "total_files_after": total_after, "delete_count": 0,
          "secs": round(time.time() - t0, 1)}
    tmp = STATE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        json.dump(st, fh, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE)
    print("[ask_gc] %s inbox_asks=%d verified=%d moved=%d skipped_limit=%d no_reply=%d empty_reply=%d "
          "dest_exists=%d errors=%d files %d->%s delete=0 (%.1fs)" % (
              "DRY" if DRY else "APPLY", len(inbox), len(verified), moved, len(verified) - len(todo),
              no_reply, empty_reply, dest_exists, errors, total_before, total_after, round(time.time() - t0, 1)))
    return 0 if not errors else 1


raise SystemExit(main())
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
