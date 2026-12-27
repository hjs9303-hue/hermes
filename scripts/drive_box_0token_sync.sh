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
drive_gitleaks_gate() {
  local f="$1" name rc report rules
  [ "${DRIVE_GITLEAKS_GATE_V1:-1}" = "0" ] && return 0
  name="$(basename "$f")"
  if [ ! -x "$GITLEAKS_BIN" ]; then
    echo "$(date -Is) [gitleaks_gate] BLOCK file=$name reason=binary_missing upload=SKIPPED fail_closed=1 (rollback: DRIVE_GITLEAKS_GATE_V1=0)" >> "$LOG"
    return 1
  fi
  report="$("$GITLEAKS_BIN" detect --no-git --source "$f" --no-banner --no-color --redact --report-format json --report-path - 2>/dev/null)"
  rc=$?
  if [ "$rc" -eq 0 ]; then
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
    if not pending:
        sys.exit(0)  # 무변동: 무음 rc=0, 플래그 갱신 없음
    prev = {}
    try:
        if FLAG.is_file():
            prev = json.loads(FLAG.read_text(encoding="utf-8"))
    except Exception:
        prev = {}
    data = {"pending_count": len(pending), "pending": pending[:50], "checked_at": _now(),
            "source": "drive_box_0token_sync.sh", "v": 1}
    _atomic_flag(data)
    if prev.get("pending") != pending:
        print("%s [ASK_FILTER] pending_asks=%d newest=%s" % (_now(), len(pending), pending[-1][:80]))
    sys.exit(0)
except SystemExit:
    raise
except Exception as e:
    print("%s [ASK_FILTER] HOLD %s: %s (flag unchanged)" % (_now(), type(e).__name__, str(e)[:120]))
    sys.exit(1)
PYASK
fi

# === 2) PATCH_* 및 ACCEPT 포함 제미나이 문서 자동 파싱 -> P1 큐 직행 (0토큰) ===
python3 - << 'PYPATCH' >> "$LOG" 2>&1 || true
import json, os, pathlib, re, subprocess
g_dst = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/제미나이_함")
seen_p = pathlib.Path("/home/fred9303/.hermes/state/patch_intake_seen.json")
seen = set(json.loads(seen_p.read_text(encoding="utf-8")).get("seen", [])) if seen_p.is_file() else set()
added = []
# 261227 SAFE_AUTO_INTAKE_V1(=0 롤백): --force 제거(입구 거름망 유지) + 명시 PATCH_/ACCEPT 문서만 인계 + 대상 없는 패치안 스킵
_safe = os.environ.get("SAFE_AUTO_INTAKE_V1", "1").strip() != "0"
_scripts_dir = pathlib.Path("/home/fred9303/.hermes/scripts")
for f in sorted(g_dst.iterdir()):
    if not f.is_file() or f.name in seen:
        continue
    if f.suffix.lower() not in (".txt", ".md") or f.name.startswith(("ASK_", "00_", "N100_", "README")):
        continue
    body = f.read_text(encoding="utf-8", errors="replace")[:4000]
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
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
    if r.returncode == 0:
        seen.add(f.name)
        added.append(f.name)
        print(f"AUTO_TICKETED: {f.name} -> {target_file}")
        subprocess.run(["python3", "/home/fred9303/.hermes/scripts/team_bus.py", "publish", "총괄팀", f"[드라이브->큐 자동인계] {f.name} -> {target_file} (P1 등록 완료)"], capture_output=True, timeout=10)
if added:
    seen_p.write_text(json.dumps({"seen": sorted(seen)}, ensure_ascii=False, indent=2), encoding="utf-8")
PYPATCH

# === 3) /diag/readonly + 최근 완료 영수증 상세(800자) 스냅샷 -> Google Drive (N100_에서_온_자료) ===
SNAP_FILE="/home/fred9303/.hermes/state/N100_진단스냅샷.json"
RECEIPT_FILE="/home/fred9303/.hermes/state/N100_최근완료_영수증.md"
python3 /home/fred9303/.hermes/scripts/n100_diag_snapshot.py >> "$LOG" 2>&1 || true
if [ -f "$SNAP_FILE" ]; then
  if drive_gitleaks_gate "$SNAP_FILE"; then
    nice -n 15 rclone copyto "$SNAP_FILE" jiwoo:N100_진단스냅샷.json --drive-root-folder-id 12pOz7_XjzCI3vRxJ0k8qr2qsuSg1ocpl --timeout 60s >> "$LOG" 2>&1 || true
  fi
fi
BOARD_FILE="/home/fred9303/.hermes/state/N100_오늘의_상황판.md"
if [ -f "$BOARD_FILE" ]; then
  if drive_gitleaks_gate "$BOARD_FILE"; then
    nice -n 15 rclone copyto "$BOARD_FILE" jiwoo:N100_오늘의_상황판.md --drive-root-folder-id 12pOz7_XjzCI3vRxJ0k8qr2qsuSg1ocpl --timeout 60s >> "$LOG" 2>&1 || true
  fi
fi
if [ -f "$RECEIPT_FILE" ]; then
  if drive_gitleaks_gate "$RECEIPT_FILE"; then
    nice -n 15 rclone copyto "$RECEIPT_FILE" jiwoo:N100_최근완료_영수증.md --drive-root-folder-id 12pOz7_XjzCI3vRxJ0k8qr2qsuSg1ocpl --timeout 60s >> "$LOG" 2>&1 || true
  fi
fi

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
import json, pathlib, re, time, sqlite3, hashlib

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
        for line in body.splitlines():
            s = line.strip()
            if re.match(r"^(?:##\s+|[-*]\s+\*\*|\d+\.\s+|[①-⑩]\s+)", s) and 10 <= len(s) <= 95:
                clean = re.sub(r"^[#*`\-\s\d.①-⑩]+", "", s).replace("**", "").strip()
                if any(k in clean for k in ("차단","복원","정산","배선","분리","슬림","감시","게이트","서재","생체","캘린더","캐시","반례","스모크","재개","마운트")):
                    cands.append(clean)
            if len(cands) >= 12:
                break
        harvest_items[key] = cands
        file_mtimes[key] = mt
        changed = True

rows_new, rows_linked, rows_done = [], [], []
for doc, cands in sorted(harvest_items.items(), reverse=True)[:15]:
    for c in cands:
        m = match_ticket(c)
        bucket, row = render_candidate(doc, c, m, queue_available)
        (rows_new if bucket == "new" else rows_linked).append(row)

lines = [
    "# N100 아이디어·영수증 자동 수거함 (0토큰)",
    f"- 갱신: {time.strftime('%Y-%m-%d %H:%M:%S KST')} · 미연결 {len(rows_new)}건 · 연결 후보 {len(rows_linked)}건 · 영수증 완료 {len(rows_done)}건",
    "- 연결 후보는 실제 티켓 배정·완료가 아님. 공식 독립 영수증 없이는 완료로 승격하지 않음.",
    "",
    "| 상태 | 문서/티켓 | 아이디어 요약 | 검증/영수증 |",
    "|---|---|---|---|",
] + rows_new[:25] + rows_linked[:20] + rows_done[:10]

out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")
if changed:
    seen_p.write_text(json.dumps({"files": file_mtimes, "items": harvest_items}, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"IDEA_HARVEST_OK new={len(rows_new)} linked={len(rows_linked)} done={len(rows_done)}")
PYHARVEST
  if [ -f "/home/fred9303/.hermes/state/N100_아이디어_수거함.md" ] && drive_gitleaks_gate "/home/fred9303/.hermes/state/N100_아이디어_수거함.md"; then
    nice -n 15 rclone copyto "/home/fred9303/.hermes/state/N100_아이디어_수거함.md" jiwoo:N100_아이디어_수거함.md --drive-root-folder-id 12pOz7_XjzCI3vRxJ0k8qr2qsuSg1ocpl --timeout 60s >> "$LOG" 2>&1 || true
  fi
fi

echo "$(date -Is) sync_done rc=$rc_all" >> "$LOG"
exit "$rc_all"
