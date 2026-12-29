#!/usr/bin/env python3
"""conveyor_to_ticket_bridge.py — codepack_conveyor READY_TO_PLUG -> queue_board official ticket bridge.
Rollback: CONVEYOR_TO_TICKET_V1=0
Idempotent: checks both state/conveyor_ticket_seen.json and queue.db titles (sha8 / stem).

261229 슬롯1 보강(CONVEYOR_TITLE_UNIQUE_V1, =0 1초 롤백):
  - 사각지대 A/B/C: 드라이브 목록·파일명 규칙·baseline_seed 와 무관하게 '컨베이어 원장(cloud_comm_receipts.tsv)'
    의 READY_TO_PLUG 줄만 읽는다. NAS:코덱스_함·NAS:총괄_함·CODEX2_* 이름도 그대로 후보.
  - 같은 제목 오탐 중복 차단(rc=12 '같은 제목의 티켓이 이미 있습니다') 대응:
    템플릿 공통어(코드팩 자동접수 CODEPACK sha 등)를 줄인 고유 제목 후보를 _intake_dup_check 로 먼저 고르고,
    그래도 막히면 sha8·stem 이 큐에 없음을 이미 확인했으므로 --force 로 1회 재시도.
  - 실패 기록에 stdout(실제 거절 사유)+stderr 를 함께 남긴다.
"""
import argparse, datetime, hashlib, json, os, pathlib, re, sqlite3, subprocess, sys

ENABLED = os.environ.get("CONVEYOR_TO_TICKET_V1", "1").strip().lower() not in ("0", "false", "off", "no")
TITLE_UNIQUE = os.environ.get("CONVEYOR_TITLE_UNIQUE_V1", "1").strip().lower() not in ("0", "false", "off", "no")
# 261229 CONVEYOR_REVIEW_CHECK_V1: 원장 5번째 칸(READY_TO_PLUG)만 믿지 않고 zip/txt 안 manifest 를
#   codepack_conveyor.detect_review_only() 로 다시 확인해 REVIEW_ONLY 면 자동접수에서 뺀다(=0 1초 롤백).
REVIEW_CHECK = os.environ.get("CONVEYOR_REVIEW_CHECK_V1", "1").strip().lower() not in ("0", "false", "off", "no")
# 261229 REVIEW_ONLY_AUTO_SANDBOX_V1: REVIEW_ONLY 팩은 자동 티켓·자동 적용 0 그대로,
#   /tmp 격리 자동시험(py_compile·--selftest·충돌) 요약만 남긴다(=0 1초 롤백).
REVIEW_ONLY_SANDBOX = os.environ.get("REVIEW_ONLY_AUTO_SANDBOX_V1", "1").strip().lower() not in ("0", "false", "off", "no")
# 261229 MASTER44-S3 #3: 원장(cloud_comm_receipts.tsv)에 옛 READY_TO_PLUG 도장이 남아 있어도
#   실제 팩 파일이 없거나 내용 sha 가 원장 sha 와 다르면(낡은 원장 보고) 자동 접수하지 않는다(=0 1초 롤백).
STALE_LEDGER_GUARD = os.environ.get("CONVEYOR_STALE_LEDGER_GUARD_V1", "1").strip().lower() not in ("0", "false", "off", "no")
# 261229 USE_SITE_CHECK_V1: 코드팩 등록 전에 '실제 쓸 곳 1곳'(대상 파일 실재 또는 소비자 참조)을 확인한다.
#   팩의 파일들이 전부 실물에 없고 참조하는 곳도 없으면 새 티켓을 만들지 않고 보류(seen 기록). =0 1초 롤백.
USE_SITE_CHECK = os.environ.get("USE_SITE_CHECK_V1", "1").strip().lower() not in ("0", "false", "off", "no")
# 261230 USE_SITE_ALLOW_NEW_INSTALL_V1(선택지 A): '새 파일 설치형' 팩 — SHA256SUMS 검증 통과 + 팩 안에
#   설치 안내문(INSTALL*.md / README*.md)이 있으면 실물 실재·소비자 참조가 0이어도 use_site_unverified 로 막지 않고 설치 허용 판정. =0 1초 롤백.
USE_SITE_ALLOW_NEW_INSTALL = os.environ.get("USE_SITE_ALLOW_NEW_INSTALL_V1", "1").strip().lower() not in ("0", "false", "off", "no")
# 261229 ALERT_REPORT_SKIP_V1: 진행보고·경고·요약 문서는 새 할 일 티켓으로 수거하지 않는다. =0 1초 롤백.
ALERT_REPORT_SKIP = os.environ.get("ALERT_REPORT_SKIP_V1", "1").strip().lower() not in ("0", "false", "off", "no")
# 261229 CONTRACT1 CANON_ISSUE_KEY_V1: 같은 문제(코드팩 내용 sha)는 한 번만 — 이미 활성/완료 티켓에
#   같은 정본 문제 키(codepack:<sha16>)가 있으면 새 티켓을 만들지 않고 seen 에 남긴다. =0 1초 롤백.
CANON_ISSUE_KEY = os.environ.get("CANON_ISSUE_KEY_V1", "1").strip().lower() not in ("0", "false", "off", "no")
_ALERT_REPORT_NAME_RE = re.compile(
    r"^(?:UPDATE|WARN(?:ING)?|ALERT|REPORT|SUMMARY|STATUS|PROGRESS|NOTICE|BRIEF|RECEIPT)[_\.\-]|"
    r"(?:경고|보고서?|요약|진행보고|상태보고|완료보고)", re.I)
_ALERT_REPORT_HEAD_RE = re.compile(
    r"^\s*(?:#+\s*)?\[?\s*(?:경고|진행\s*보고|보고서|요약|상태\s*보고|완료\s*보고|WARNING|ALERT|REPORT|SUMMARY)\s*\]?\s*[\]:：\-—]?", re.I)

def alert_report_match(name, text=""):
    """진행보고·경고·요약 문서(제목/머리말 패턴)이면 맞는 패턴 문자열, 아니면 ''. 읽기만."""
    nm = str(name or "").strip()
    if nm and _ALERT_REPORT_NAME_RE.search(nm):
        return "name:" + nm[:60]
    head = "\n".join((str(text or "").splitlines() or [])[:8])
    m = _ALERT_REPORT_HEAD_RE.search(head)
    if m:
        return "head:" + m.group(0).strip()[:60]
    return ""

BOX_ROOT = pathlib.Path(os.environ.get("CONVEYOR_BOX_ROOT", "/mnt/nas_10tb/hermes/04_에이전트_협업/공유"))
H = pathlib.Path(os.environ.get("CP_HERMES_HOME", "/home/fred9303/.hermes"))
STATE = H / "state"
TSV = STATE / "cloud_comm_receipts.tsv"
SEEN_P = STATE / "conveyor_ticket_seen.json"
DB_P = STATE / "queue.db"
QB = H / "scripts" / "queue_board.py"
ROOT = H / "local_queue" / "백로그_큐"
SCRIPTS = H / "scripts"


def load_seen():
    if SEEN_P.exists():
        try:
            d = json.loads(SEEN_P.read_text(encoding="utf-8"))
            if isinstance(d, dict) and isinstance(d.get("seen"), dict):
                return d
        except Exception:
            pass
    return {"v": 1, "seen": {}}


def save_seen(d):
    SEEN_P.parent.mkdir(parents=True, exist_ok=True)
    tmp = SEEN_P.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, SEEN_P)


def existing_titles():
    if not DB_P.exists():
        return ""
    con = sqlite3.connect(f"file:{DB_P}?mode=ro", uri=True)
    try:
        rows = con.execute("SELECT title FROM tickets").fetchall()
        return " || ".join((r[0] or "") for r in rows)
    finally:
        con.close()


def canonical_issue_key(name, sha):
    """정본 문제 키 — 코드팩 내용 SHA256 앞 16자."""
    s = str(sha or "").strip().lower()
    if len(s) >= 16:
        return "codepack:" + s[:16]
    return ""


def canonical_issue_existing(sha):
    """같은 정본 문제 키(코드팩 내용 sha)를 가리키는 티켓이 큐(대기·진행중·보류·완료)에 있으면 경로 1개.
    같은 내용의 팩은 다시 발주하지 않는다(새 티켓 0 · 완료분 재조사 0). 읽기만."""
    if not CANON_ISSUE_KEY:
        return ""
    key = canonical_issue_key("", sha)
    if not key:
        return ""
    h16 = key.split(":", 1)[1]
    pat = r"issue_key:[[:space:]]*[\"']?codepack:%s|SHA256[[:space:]]*[:：][[:space:]]*%s" % (h16, h16)
    dirs = [str(ROOT / d) for d in ("대기", "진행중", "보류", "완료") if (ROOT / d).is_dir()]
    if not dirs:
        return ""
    try:
        r = subprocess.run(["grep", "-rlE", "--include=*.md", pat] + dirs,
                           capture_output=True, text=True, timeout=15)
        for ln in (r.stdout or "").splitlines():
            p = ln.strip()
            if p and ".bak" not in pathlib.Path(p).name:
                return p
    except Exception:
        pass
    return ""


def _core(stem):
    parts = [p for p in re.split(r"[_]+", stem) if p and not re.fullmatch(r"20\d{6}", p)]
    while parts and re.fullmatch(r"(?:CODEPACK|KODEX\d*|CODEX\d*|GEM)", parts[0]):
        parts.pop(0)
    return "_".join(parts) or stem


def title_candidates(name, sha8):
    """자동접수 제목 후보 — 정본부터, 템플릿 공통어를 줄인 고유 제목까지(드라이브 자동접수와 같은 규칙)."""
    stem = name.rsplit(".", 1)[0] if "." in name else name
    core = _core(stem)
    out = []
    for t in (
        "[코드팩 자동접수] %s (sha8 %s)" % (name, sha8),
        "[코드팩 자동접수] %s (%s)" % (stem, sha8),
        "[코드팩 자동접수] %s (%s)" % (core, sha8),
        "[코드팩 자동접수] %s %s" % (core, sha8),
    ):
        if t not in out:
            out.append(t)
    return out


def title_ok(title):
    """queue_board 입구 중복 검사(_intake_dup_check)에 걸리지 않는 제목인지 실제 함수로 확인."""
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        import queue_board as _qbm
        root = getattr(_qbm, "ROOT", None) or ROOT
        return _qbm._intake_dup_check(root, title) is None
    except Exception:
        return True


def pick_title(name, sha8):
    cands = title_candidates(name, sha8)
    if not TITLE_UNIQUE:
        return cands[0], False
    for c in cands:
        if title_ok(c):
            return c, False
    return cands[0], True   # 후보 전부 오탐 중복 → --force 로 1회


def _find_pack_file(name, sha, src):
    """원장 줄(req_id=<stem>.<sha8>)에 해당하는 실제 코드팩 파일(.zip/.txt)을 박스에서 찾는다.
    같은 이름이라도 내용 sha 가 다르면 이 원장 줄의 팩이 아니므로 쓰지 않는다."""
    stem = name.rsplit(".", 1)[0] if "." in name else name
    cands = (stem + ".zip", stem + ".txt", "CODEPACK_ENV_" + stem + ".txt")
    boxes = []
    if str(src or "").startswith("NAS:"):
        _b = str(src).split(":", 1)[1].strip()
        if _b:
            boxes.append(_b)
    for _b in ("코덱스_함", "총괄_함"):
        if _b not in boxes:
            boxes.append(_b)
    want = str(sha or "").strip().lower()
    for _b in boxes:
        bd = BOX_ROOT / _b
        if not bd.is_dir():
            continue
        for cn in cands:
            fp = bd / cn
            if not fp.is_file():
                continue
            try:
                if len(want) == 64 and fp.stat().st_size <= 2 * 1024 * 1024:
                    if hashlib.sha256(fp.read_bytes()).hexdigest() != want:
                        continue   # 같은 이름의 다른 내용 팩 — 이 원장 줄의 팩이 아니다
                return fp
            except OSError:
                continue
    return None


def ledger_pack_state(name, sha, src):
    """원장 줄(READY_TO_PLUG)의 실제 팩 상태 — 읽기만. ("ok"|"missing"|"sha_mismatch", path).
    낡은 원장 보고(팩 없음·내용 sha 불일치)를 자동 접수 전에 걸러낸다."""
    stem = name.rsplit(".", 1)[0] if "." in name else name
    cands = (stem + ".zip", stem + ".txt", "CODEPACK_ENV_" + stem + ".txt")
    boxes = []
    if str(src or "").startswith("NAS:"):
        _b = str(src).split(":", 1)[1].strip()
        if _b:
            boxes.append(_b)
    for _b in ("코덱스_함", "총괄_함"):
        if _b not in boxes:
            boxes.append(_b)
    want = str(sha or "").strip().lower()
    other = ""
    for _b in boxes:
        bd = BOX_ROOT / _b
        if not bd.is_dir():
            continue
        for cn in cands:
            fp = bd / cn
            if not fp.is_file():
                continue
            try:
                if len(want) == 64 and fp.stat().st_size <= 2 * 1024 * 1024:
                    if hashlib.sha256(fp.read_bytes()).hexdigest() != want:
                        if not other:
                            other = str(fp)
                        continue
                return "ok", str(fp)
            except OSError:
                continue
    if other:
        return "sha_mismatch", other
    return "missing", ""


def review_only_recheck(name, sha, src):
    """기존 codepack_conveyor.detect_review_only()로 zip 내부 manifest(또는 txt 코드팩 머리말)를 다시 확인.
    REVIEW_ONLY 표시가 있으면 그 목록(최대 3개), 없으면 [] (실행 0 · 읽기만)."""
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        import codepack_conveyor as _cc
    except Exception:
        return []
    fp = _find_pack_file(name, sha, src)
    if fp is None:
        return []
    try:
        if fp.suffix.lower() == ".zip":
            files, _sha2, _size2 = _cc.read_zip_safe(fp)
            return _cc.detect_review_only(files, fp.name)
        text = fp.read_text(encoding="utf-8", errors="ignore")
        raw = _cc.parse_txt_pack(text)
        hits = _cc.detect_review_only(raw, fp.name) if raw else []
        if not hits:
            m = re.search(r"REVIEW[\s_\-]*ONLY|DO[\s_\-]*NOT[\s_\-]*DEPLOY|검토\s*전용", text[:4096], re.I)
            if m:
                hits = ["머리말:%s" % " ".join(m.group(0).split())]
        return hits
    except Exception:
        return []


def review_only_sandbox_run(name, sha, src, hits):
    """REVIEW_ONLY 팩 1건을 review_only_auto_sandbox 로 넘겨 /tmp 격리 시험만 한다(티켓·적용 0)."""
    if not REVIEW_ONLY_SANDBOX:
        return None
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        import review_only_auto_sandbox as _ros
        fp = _find_pack_file(name, sha, src)
        if fp is None:
            return None
        rec = _ros.run_pack(fp, filename=name, source=src, hits=hits) or {}
        return {"name": name, "verdict": rec.get("verdict"), "state_file": rec.get("state_file")}
    except Exception as e:
        return {"name": name, "error": type(e).__name__}


def review_only_box_scan():
    """박스에 새로 들어온 REVIEW_ONLY 표시 zip 을 찾아 /tmp 격리 자동시험만 돌린다(티켓·적용 0)."""
    out = []
    if not REVIEW_ONLY_SANDBOX:
        return out
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        import review_only_auto_sandbox as _ros
        for _box in ("코덱스_함", "제미나이_함", "총괄_함"):
            _bd = BOX_ROOT / _box
            if not _bd.is_dir():
                continue
            for _fp in sorted(_bd.glob("*.zip")):
                try:
                    _rec = _ros.run_pack_if_new(_fp, filename=_fp.name, source="NAS:" + _box)
                    if _rec:
                        out.append({"name": _fp.name, "verdict": _rec.get("verdict"), "state_file": _rec.get("state_file")})
                except Exception:
                    continue
    except Exception:
        pass
    return out


def _tail(p):
    return ((p.stdout or "").strip() + " | " + (p.stderr or "").strip())[-300:]


def _usc_file_ok(target):
    """대상 파일 경로가 실재하거나, scripts 안 다른 파일이 그 이름(stem)을 참조하면 True."""
    t = str(target or "").strip().strip("`\"'")
    if not t:
        return False, ""
    cands = [t, str(H / t), str(SCRIPTS / t)]
    if t.startswith("scripts/"):
        cands.append(str(H / t))
        cands.append(str(SCRIPTS / t.split("scripts/", 1)[1]))
    for c in cands:
        try:
            if os.path.isfile(c):
                return True, "실재:" + c
        except Exception:
            continue
    base = t.replace("\\", "/").rsplit("/", 1)[-1]
    stem = base.rsplit(".", 1)[0] if "." in base else base
    if len(stem) < 3:
        return False, ""
    tok = stem.lower()
    files = []
    try:
        files.extend(list(SCRIPTS.glob("*.py")))
        files.extend(list(SCRIPTS.glob("*.sh")))
        for sub in ("zr_modules", "qb_modules", "codepack_modules"):
            sd = SCRIPTS / sub
            if sd.is_dir():
                files.extend(list(sd.glob("*.py"))[:100])
    except Exception:
        pass
    for p in files[:700]:
        try:
            if p.name == base or p.stat().st_size > 1024 * 1024:
                continue
            if tok in p.read_text(encoding="utf-8", errors="ignore").lower():
                return True, "소비자:" + str(p)
        except Exception:
            continue
    return False, ""


_INSTALL_GUIDE_RE = re.compile(r"^(?:INSTALL|README)[^/]*\.md$", re.I)


def _pack_new_install_ok(fp):
    """'새 파일 설치형' 팩인지 확인 — SHA256SUMS 검증 통과 + 팩 내부에 INSTALL*.md/README*.md 안내문 존재.
    반환 (ok: bool, detail: str). 읽기만(실행 0·쓰기 0)."""
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        import codepack_conveyor as _cc
    except Exception:
        return False, "no_conveyor"
    try:
        if fp.suffix.lower() == ".zip":
            files, _sha2, _size2 = _cc.read_zip_safe(fp)
        else:
            text = fp.read_text(encoding="utf-8", errors="ignore")
            files = _cc.parse_txt_pack(text)
        if not files:
            return False, "no_files"
        try:
            hash_check = _cc.verify_hashes(files)
        except Exception as e:
            return False, "hash_fail:" + str(getattr(e, "reason", "") or type(e).__name__)
        if hash_check != "sha256sums_ok":
            return False, "hash:" + str(hash_check)
        guides = [n for n in files if _INSTALL_GUIDE_RE.match(str(n).replace("\\", "/").rsplit("/", 1)[-1])]
        if not guides:
            return False, "no_install_guide"
        return True, "sha256sums_ok+guide:%s" % guides[0]
    except Exception as e:
        return False, "err:" + type(e).__name__


def pack_use_site(name, sha, src):
    """팩 안의 대상 파일 목록으로 '실제 쓸 곳 1곳'을 확인한다.
    반환 (state, detail): state = 'ok' | 'unverified' | 'unknown'
      ok=한 곳 이상 실재/소비자 확인, unverified=대상 파일은 있는데 전부 실물에 없고 참조도 0,
      unknown=팩에서 대상 파일을 읽지 못함(이 경우 기존대로 통과)."""
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        import codepack_conveyor as _cc
    except Exception:
        return "unknown", "no_conveyor"
    fp = _find_pack_file(name, sha, src)
    if fp is None:
        return "unknown", "no_pack_file"
    paths = []
    try:
        if fp.suffix.lower() == ".zip":
            files, _sha2, _size2 = _cc.read_zip_safe(fp)
            paths = list(files.keys())
        else:
            text = fp.read_text(encoding="utf-8", errors="ignore")
            parsed = _cc.parse_txt_pack(text)
            if parsed:
                paths = list(parsed.keys())
            for m in re.finditer(r"^.{0,16}(?:대상\s*파일|target_file|files?)\s*[:：]\s*([^\n]+)$", text[:20000], re.M):
                for tok in re.split(r"[,;\s`\"']+", m.group(1)):
                    if tok:
                        paths.append(tok)
    except Exception:
        return "unknown", "parse_err"
    code_paths = []
    for p in paths:
        p0 = str(p).strip().strip("`\"'")
        if not p0 or p0.lower() in ("auto", "none", "-"):
            continue
        low = p0.lower()
        if low.endswith((".py", ".sh", ".js", ".html", ".css", ".json")):
            if p0 not in code_paths:
                code_paths.append(p0)
    if not code_paths:
        return "unknown", "no_code_paths"
    for p0 in code_paths[:20]:
        ok, why = _usc_file_ok(p0)
        if ok:
            return "ok", p0 + " -> " + why
    if USE_SITE_ALLOW_NEW_INSTALL:
        _ni_ok, _ni_detail = _pack_new_install_ok(fp)
        if _ni_ok:
            return "ok", "new_install:" + _ni_detail
    return "unverified", ",".join(code_paths[:5])[:200]


def _run_add(title, desc, force):
    cmd = [
        sys.executable, str(QB), "--root", str(ROOT), "add",
        "--title", title,
        "--priority", "P2",
        "--content", desc, "--source", "conveyor_to_ticket_bridge",
        "--rollback", "CONVEYOR_TO_TICKET_V1=0",
    ]
    if force:
        cmd.append("--force")
    return subprocess.run(cmd, capture_output=True, text=True, timeout=30)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--max-per-run", type=int, default=20)
    args = ap.parse_args()

    if not ENABLED:
        print("CONVEYOR_TO_TICKET_V1=0 (disabled)")
        return 0
    if not TSV.exists():
        print("NO_TSV")
        return 0

    box_sandbox = []
    if REVIEW_ONLY_SANDBOX and not args.dry_run:
        box_sandbox = review_only_box_scan()

    seen_doc = load_seen()
    seen = seen_doc["seen"]
    titles = existing_titles()

    created = []
    skipped = 0
    errors = []
    deferred = 0
    review_only = []
    review_only_sandbox = []
    stale_ledger = []
    use_site_skips = []
    alert_report_skips = []
    canonical_skips = []

    for line in TSV.read_text(encoding="utf-8", errors="ignore").splitlines():
        parts = line.split("\t")
        if len(parts) < 5 or parts[4] != "READY_TO_PLUG":
            continue
        ts, name, kind, sha = parts[0], parts[1], parts[2], parts[3]
        src = parts[5] if len(parts) > 5 else "NAS"
        sha8 = sha[:8]
        stem = name.split(".")[0]
        key = f"{sha8}:{stem}"
        if key in seen:
            skipped += 1
            continue
        if ALERT_REPORT_SKIP:
            _ar = alert_report_match(name)
            if _ar:
                seen[key] = {"name": name, "reason": "alert_report_skip", "match": _ar, "ts": ts,
                             "checked_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
                alert_report_skips.append({"name": name, "match": _ar})
                skipped += 1
                continue
        if sha8 and sha8 in titles:
            seen[key] = {"name": name, "reason": "already_in_queue_sha8", "ts": ts}
            skipped += 1
            continue
        if stem and stem in titles:
            seen[key] = {"name": name, "reason": "already_in_queue_stem", "ts": ts}
            skipped += 1
            continue
        if CANON_ISSUE_KEY:
            _cd = canonical_issue_existing(sha)
            if _cd:
                seen[key] = {"name": name, "reason": "canonical_issue_dup", "ticket_path": _cd,
                             "issue_key": canonical_issue_key(name, sha), "ts": ts,
                             "checked_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
                canonical_skips.append({"name": name, "ticket_path": _cd})
                skipped += 1
                continue
        if REVIEW_CHECK:
            _ro_hits = review_only_recheck(name, sha, src)
            if _ro_hits:
                # 원장에 옛 READY_TO_PLUG 도장이 찍혀 있어도 지금 내용이 REVIEW_ONLY 면 자동접수하지 않는다.
                seen[key] = {"name": name, "reason": "review_only_skip", "review_only_hits": _ro_hits, "ts": ts,
                             "checked_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
                review_only.append({"name": name, "hits": _ro_hits})
                if REVIEW_ONLY_SANDBOX:
                    _ros_res = review_only_sandbox_run(name, sha, src, _ro_hits)
                    if _ros_res:
                        review_only_sandbox.append(_ros_res)
                skipped += 1
                continue
        if STALE_LEDGER_GUARD:
            _ls, _lp = ledger_pack_state(name, sha, src)
            if _ls != "ok":
                # 낡은 원장 보고: 팩 파일 없음/내용 sha 불일치 → 새 티켓 0, seen 기록(다음 회차 재시도 0)
                seen[key] = {"name": name, "reason": "stale_ledger_%s" % _ls, "detail": _lp or "pack_missing",
                             "ts": ts,
                             "checked_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
                stale_ledger.append({"name": name, "state": _ls, "path": _lp})
                skipped += 1
                continue
        if USE_SITE_CHECK:
            _us_state, _us_detail = pack_use_site(name, sha, src)
            if _us_state == "unverified":
                # 등록 전 '실제 쓸 곳 1곳' 확인 실패 — 새 티켓 0, seen 기록(다음 회차 재시도 0)
                seen[key] = {"name": name, "reason": "use_site_unverified", "detail": _us_detail, "ts": ts,
                             "checked_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
                use_site_skips.append({"name": name, "detail": _us_detail})
                skipped += 1
                continue
        if len(created) >= args.max_per_run:
            break

        title, needs_force = pick_title(name, sha8)
        desc = (f"codepack_conveyor READY_TO_PLUG 자동 브리지 연결\n출처: {src}\n시각: {ts}\n"
                f"SHA256: {sha}\n원본 이름: {name}\n원칙: 검수/실설치 영수증 후 반영완료 이동")
        if args.dry_run:
            created.append({"title": title, "force": needs_force, "dry_run": True})
            continue

        p = _run_add(title, desc, needs_force)
        if p.returncode != 0 and not needs_force and "같은 제목" in ((p.stdout or "") + (p.stderr or "")):
            # 오탐 중복 차단 — sha8·stem 이 큐에 없음을 확인했으므로 고유 제목으로 1회 더 시도
            for alt in title_candidates(name, sha8)[1:]:
                p2 = _run_add(alt, desc, False)
                if p2.returncode == 0:
                    p, title = p2, alt
                    break
            if p.returncode != 0:
                p = _run_add(title, desc, True)

        if p.returncode != 0 and "정본 문제 키" in ((p.stdout or "") + (p.stderr or "")):
            # 261229 CONTRACT1: 입구 정본 문제 키 대조에 걸린 같은 문제 — 오류가 아니라 중복이라 seen 기록
            seen[key] = {"name": name, "reason": "canonical_issue_dup", "out": _tail(p), "ts": ts,
                         "checked_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
            canonical_skips.append({"name": name, "detail": _tail(p)[-120:]})
            skipped += 1
            continue
        if p.returncode != 0 and "적응형 문 닫힘" in ((p.stdout or "") + (p.stderr or "")):
            # 폭주차단기(시간당 상한)·제안함·보류 상한 — 오류가 아니라 '다음 회차 재시도'(seen 기록 안 함)
            deferred += 1
            break
        if p.returncode == 0:
            out = (p.stdout or "").strip()
            m = re.search(r"\b(\d{6}-\d+)\b", out)
            tid = m.group(1) if m else ""
            seen[key] = {"name": name, "sha8": sha8, "ticket": tid, "title": title,
                         "out": out[-200:],
                         "created_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
            titles += " || " + title
            created.append({"title": title, "ticket": tid, "out": out[-120:]})
        else:
            errors.append({"title": title, "rc": p.returncode, "err": _tail(p)})

    if not args.dry_run:
        save_seen(seen_doc)

    print(json.dumps({"ok": len(errors) == 0, "created": len(created), "skipped": skipped,
                      "deferred": deferred, "errors": len(errors),
                      "review_only_skip": len(review_only), "sample_review_only": review_only[:5],
                      "review_only_sandbox": len(review_only_sandbox), "sample_review_only_sandbox": review_only_sandbox[:5],
                      "review_only_box_sandbox": len(box_sandbox), "sample_review_only_box_sandbox": box_sandbox[:5],
                      "stale_ledger_skip": len(stale_ledger), "sample_stale_ledger": stale_ledger[:5],
                      "use_site_skip": len(use_site_skips), "sample_use_site": use_site_skips[:5],
                      "alert_report_skip": len(alert_report_skips), "sample_alert_report": alert_report_skips[:5],
                      "canonical_issue_skip": len(canonical_skips), "sample_canonical": canonical_skips[:5],
                      "sample_created": created[:5],
                      "sample_errors": errors[:3]}, ensure_ascii=False))
    return 0 if not errors else 1


if __name__ == "__main__":
    raise SystemExit(main())
