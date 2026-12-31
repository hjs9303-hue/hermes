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
# 261230 CONVEYOR_RC12_TRIAGE_V1: queue_board add 가 rc=12 USE_SITE_UNVERIFIED('실제 쓸 곳 0곳')로
#   막은 코드팩을 버리거나 --force 로 밀어넣지 않고 3갈래로 안전 분류한다.
#   ① 중복·구버전·이미 반영(퇴화) = 사유 1줄 폐기(seen) ② 진짜 신규 후보 = 원본 무수정 읽기 전용 검증 티켓
#   ③ 디자인·UI 교체성 = 같은 검증 티켓이되 REVIEW_ONLY·승인 1회 표시(자동 실행 금지).
#   =0 이면 기존 동작(errors[] 에 그대로 기록, rc=1) 100% 유지. 1초 롤백.
RC12_TRIAGE = os.environ.get("CONVEYOR_RC12_TRIAGE_V1", "1").strip().lower() not in ("0", "false", "off", "no")
# 261230 CONVEYOR_AUTO_TARGET_V1(컨베이어 B4): 팩에서 이미 뽑는 code_paths(대상 후보)를
#   queue_board add --file 로 자동 전달해 target_file 공란(R-05 claim_block)으로 태어나지 않게 한다. =0 1초 롤백.
CONVEYOR_AUTO_TARGET = os.environ.get("CONVEYOR_AUTO_TARGET_V1", "1").strip().lower() not in ("0", "false", "off", "no")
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


def _strip_backup_prefix(p):
    """261231-58: 팩이 backup/scripts/x.py 로 지목하면 실물 scripts/x.py 로 정규화한다.
    압축 안 보조 파일(evidence.json 등)은 _is_pack_aux_target 가 이미 제외한다.
    없는 파일은 정규화 뒤에도 실재 검사를 통과하지 못해 거절이 유지된다. =0 롤백."""
    s = str(p or "").replace("\\", "/").strip().strip("`\"'")
    if os.environ.get("CONVEYOR_BACKUP_PREFIX_V1", "1") != "0" and s.startswith("backup/"):
        return s.split("backup/", 1)[1]
    return s


def _usc_file_ok(target):
    """대상 파일 경로가 실재하거나, scripts 안 다른 파일이 그 이름(stem)을 참조하면 True."""
    t = _strip_backup_prefix(target)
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


def _pack_code_paths(fp):
    """팩 파일에서 대상 후보 코드 경로(.py/.sh/.js/.html/.css/.json)만 추린다. 실패 시 []."""
    paths = []
    try:
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        import codepack_conveyor as _cc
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
        return []
    code_paths = []
    for p in paths:
        p0 = str(p).strip().strip("`\"'")
        if not p0 or p0.lower() in ("auto", "none", "-"):
            continue
        low = p0.lower()
        if low.endswith((".py", ".sh", ".js", ".html", ".css", ".json")):
            if p0 not in code_paths:
                code_paths.append(p0)
    return code_paths


def _pack_target_rank(p0):
    """대상 후보 순위: (시험 파일 여부, 확장자 등급) — 작을수록 우선. manifest.json 류는 제외 목적."""
    s = str(p0).replace("\\", "/")
    base = s.rsplit("/", 1)[-1].lower()
    is_test = bool(re.match(r"^(?:test_|.*_test\.|.*_selftest\.)", base)) or "/test_" in s.lower()
    ext = base.rsplit(".", 1)[-1] if "." in base else ""
    grade = {"py": 0, "js": 1, "sh": 2, "html": 3, "css": 4}.get(ext, 5)
    return (1 if is_test else 0, grade)


_PACK_TARGET_MANIFEST_RE = re.compile(r"(?:^|/)(?:pack_)?manifest\.json$", re.I)

# 261231-22 CONVEYOR_AUX_TARGET_V1: 팩 내부 검증·증거·시험 보조 파일은 설치 대상이 아니다.
# verify_pack.py/evidence.json 같은 맨이름 보조 파일을 target으로 골라 입구에서 거절되던 뿌리 수리.
# 경로가 붙은 실재 파일(scripts/session_start_verify.py 등)은 보조로 보지 않는다. =0 롤백.
_PACK_AUX_BARE_RE = re.compile(
    r"^(?:verify_pack|verify|bench|replay|evidence|sim|audit|integration|browser)"
    r"\.(?:py|sh|json)$", re.I)
_PACK_AUX_NAME_RE = re.compile(
    r"^(?:test_.*|.*_test|.*_selftest|evidence.*|.*_evidence)\.(?:py|sh|js|json)$", re.I)
_PACK_AUX_DIR = {"tests", "test", "evidence", "fixtures", "__pycache__"}


def _is_pack_aux_target(p0):
    if os.environ.get("CONVEYOR_AUX_TARGET_V1", "1") == "0":
        return False
    s = str(p0 or "").replace("\\", "/").strip().strip(chr(96) + chr(34) + chr(39))
    if not s:
        return True
    parts = [x for x in s.split("/") if x not in ("", ".")]
    if not parts:
        return True
    if any(x.lower() in _PACK_AUX_DIR for x in parts[:-1]):
        return True
    base = parts[-1]
    if _PACK_AUX_NAME_RE.match(base):
        return True
    if len(parts) == 1 and _PACK_AUX_BARE_RE.match(base):
        return True
    return False


def pack_target_paths(name, sha, src):
    """261230 컨베이어 B4: 자동 티켓에 넘길 --file 대상 경로.
    팩에서 파싱한 code_paths 중 manifest.json 같은 메타·시험 파일을 뒤로 미루고
    실물 실재 → 소비자 참조 → 첫 코드 파일 순. 없으면 ''."""
    try:
        fp = _find_pack_file(name, sha, src)
        if fp is None:
            return ""
        code_paths = [p for p in _pack_code_paths(fp)
                      if not _PACK_TARGET_MANIFEST_RE.search(str(p).replace("\\", "/"))
                      and not _is_pack_aux_target(p)]
        if not code_paths:
            return ""
        code_paths.sort(key=_pack_target_rank)   # 안정 정렬 — 같은 순위면 팩 순서 그대로
        real, consumer, first_code = "", "", ""
        for p0 in code_paths[:20]:
            ok, why = _usc_file_ok(p0)
            if ok and str(why).startswith("실재:"):
                real = p0
                break
            if ok and not consumer:
                consumer = p0
            if not first_code and _pack_target_rank(p0)[1] < 5:
                first_code = p0
        return _strip_backup_prefix(real or consumer or first_code or code_paths[0])
    except Exception:
        return ""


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
    try:
        code_paths = _pack_code_paths(fp)
    except Exception:
        return "unknown", "parse_err"
    if not code_paths:
        return "unknown", "no_code_paths"
    code_paths = [p for p in code_paths
                  if not _PACK_TARGET_MANIFEST_RE.search(str(p).replace("\\", "/"))
                  and not _is_pack_aux_target(p)]
    if not code_paths:
        if USE_SITE_ALLOW_NEW_INSTALL:
            _ni_ok, _ni_detail = _pack_new_install_ok(fp)
            if _ni_ok:
                return "ok", "new_install:" + _ni_detail
        return "unverified", "aux_only"
    for p0 in code_paths[:20]:
        ok, why = _usc_file_ok(p0)
        if ok:
            return "ok", p0 + " -> " + why
    if USE_SITE_ALLOW_NEW_INSTALL:
        _ni_ok, _ni_detail = _pack_new_install_ok(fp)
        if _ni_ok:
            return "ok", "new_install:" + _ni_detail
    return "unverified", ",".join(code_paths[:5])[:200]


def _resubmit_guard_note(title, target=""):
    """261230 재발방지: RESUBMIT 팩 또는 기존 라이브 파일 실재 시 덮어쓰기 경고 자동 삽입."""
    if os.environ.get("CONVEYOR_RESUBMIT_GUARD_V1", "1") == "0":
        return ""
    reasons = []
    if "RESUBMIT" in str(title or "").upper():
        reasons.append("재제출(RESUBMIT) 코드팩")
    t = str(target or "").strip()
    if t:
        tp = Path(t) if t.startswith("/") else (H / t)
        if not tp.exists() and not t.startswith("/"):
            tp2 = H / "scripts" / t
            if tp2.exists():
                tp = tp2
        if tp.exists():
            reasons.append("기존 라이브 파일 실재(" + tp.name + ")")
    if not reasons:
        return ""
    return (
        "⚠️ [덮어쓰기·회귀 주의] " + " · ".join(reasons) + "\n"
        "라이브 SHA·버전·기존 패치(FULLREAD/L9/931 등)와 먼저 대조하세요. "
        "라이브가 동일하거나 더 최신이면 덮어쓰지 말고 스킵·유지하세요!\n\n"
    )


def _run_add(title, desc, force, target=""):
    _gn = _resubmit_guard_note(title, target)
    if _gn and "덮어쓰기·회귀 주의" not in str(desc or ""):
        desc = _gn + str(desc or "")
    cmd = [
        sys.executable, str(QB), "--root", str(ROOT), "add",
        "--title", title,
        "--priority", "P2",
        "--content", desc, "--source", "conveyor_to_ticket_bridge",
        "--rollback", "CONVEYOR_TO_TICKET_V1=0",
    ]
    # 261230 컨베이어 B4: 팩에서 뽑은 대상 경로를 --file 로 전달(target_file 자동 채움 · 롤백 CONVEYOR_AUTO_TARGET_V1=0)
    if CONVEYOR_AUTO_TARGET and str(target or "").strip():
        cmd.extend(["--file", str(target).strip()])
    if force:
        cmd.append("--force")
    return subprocess.run(cmd, capture_output=True, text=True, timeout=30)




# ---------- 261230 CONVEYOR_RC12_TRIAGE_V1: rc=12 USE_SITE_UNVERIFIED 3갈래 안전 분류 ----------
_RC12_DESIGN_NAME_TOKENS = ("DESIGN", "THEME", "STYLE", "PRESET", "HARMONY", "SCREEN_MAP",
                            "WIREFRAME", "LAYOUT", "ARTWORK", "VISUAL", "REDESIGN", "REBUILD",
                            "TEMPLATE", "COLOR", "FONT", "UI_", "_UI")
_RC12_DESIGN_PATH_TOKENS = ("design", "theme", "tokens", "style", "preset", "layout",
                            "harmony", "wireframe", "artwork", "screen-map", "screen_map", "seed")


def _rc12_is_unverified(p):
    """queue_board add 결과가 rc=12 USE_SITE_UNVERIFIED('실제 쓸 곳 0곳') 차단인지. 읽기만."""
    try:
        if int(getattr(p, "returncode", 0) or 0) != 12:
            return False
        txt = (getattr(p, "stdout", "") or "") + "\n" + (getattr(p, "stderr", "") or "")
        return "USE_SITE_UNVERIFIED" in txt
    except Exception:
        return False


def _pack_code_paths_safe(name, sha, src):
    """(code_paths, pack_path) — 실패 시 ([], ''). 읽기만."""
    try:
        fp = _find_pack_file(name, sha, src)
        if fp is None:
            return [], ""
        return [str(x) for x in (_pack_code_paths(fp) or [])], str(fp)
    except Exception:
        return [], ""


def _is_design_ui_pack(name, code_paths):
    """디자인·UI 교체성 파일(자동 실행 금지·승인 1회)인지 보수적으로 판정."""
    nm = str(name or "").upper()
    if any(tok in nm for tok in _RC12_DESIGN_NAME_TOKENS):
        return True
    for p in (code_paths or []):
        low = str(p).replace("\\", "/").lower()
        base = low.rsplit("/", 1)[-1]
        if base.endswith((".css", ".html")):
            return True
        if any(tok in low for tok in _RC12_DESIGN_PATH_TOKENS):
            return True
    return False


def _norm_pack_core(name):
    """팩 이름 정규화(코어 비교용) — CODEPACK/GEM/FORMAT_RESUBMIT/날짜 제거."""
    stem = name.rsplit(".", 1)[0] if "." in str(name) else str(name)
    s = str(stem).upper()
    s = re.sub(r"20\d{6}", "", s)
    s = re.sub(r"FORMAT[_\s\-]*RESUBMIT", "", s)
    s = re.sub(r"CODEPACK|KODEX\d*|CODEX\d*|GEM", "", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s


def _newer_pack_in_ledger(name, sha, ts):
    """원장에 같은 코어의 더 새 팩(다른 sha·더 늦은 ts)이 있으면 그 이름. 읽기만."""
    try:
        want = _norm_pack_core(name)
        if not want or not str(ts or "").strip():
            return ""
        cur = str(sha or "").strip().lower()
        for ln in TSV.read_text(encoding="utf-8", errors="ignore").splitlines():
            pp = ln.split("\t")
            if len(pp) < 5:
                continue
            t2, n2, s2 = str(pp[0]), str(pp[1]), str(pp[3]).strip().lower()
            if n2 == name or (cur and s2 == cur):
                continue
            if t2 > str(ts) and _norm_pack_core(n2) == want:
                return n2
    except Exception:
        pass
    return ""


def _pack_already_identical(name, sha, src):
    """팩의 코드 파일이 전부 라이브에 같은 내용으로 이미 있으면 True(이미 반영·퇴화). 읽기만."""
    try:
        fp = _find_pack_file(name, sha, src)
        if fp is None:
            return False
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        import codepack_conveyor as _cc
        if fp.suffix.lower() == ".zip":
            files, _s2, _z2 = _cc.read_zip_safe(fp)
        else:
            files = _cc.parse_txt_pack(fp.read_text(encoding="utf-8", errors="ignore")) or {}
        code = {k: v for k, v in (files or {}).items()
                if str(k).lower().endswith((".py", ".sh", ".js", ".css", ".html", ".json"))}
        if not code:
            return False
        for rel, blob in list(code.items())[:20]:
            b = blob if isinstance(blob, bytes) else str(blob).encode("utf-8")
            hit = None
            for c in (H / rel, SCRIPTS / rel, H / "scripts" / rel):
                try:
                    if c.is_file():
                        hit = c
                        break
                except Exception:
                    continue
            if hit is None:
                return False
            try:
                if hit.read_bytes() != b:
                    return False
            except Exception:
                return False
        return True
    except Exception:
        return False


def _rc12_discard_reason(name, sha, sha8, stem, src, titles="", ts=""):
    """rc=12 차단 건이 중복·구버전·이미 반영(퇴화)이라 버려도 되는 이유 1줄. 아니면 ''."""
    t = str(titles or "")
    if (sha8 and sha8 in t) or (stem and stem in t):
        return "이미 같은 팩 티켓이 큐에 있음"
    try:
        if CANON_ISSUE_KEY and canonical_issue_existing(sha):
            return "같은 정본 문제 키 티켓이 이미 있음"
    except Exception:
        pass
    try:
        newer = _newer_pack_in_ledger(name, sha, ts)
        if newer:
            return "구버전(더 새 팩 있음: %s)" % newer[:90]
    except Exception:
        pass
    if _pack_already_identical(name, sha, src):
        return "이미 반영됨(코드 내용 동일)"
    return ""


def _verify_core(name):
    """검증 티켓 제목용 짧은 코어 — CODEPACK/GEM/FORMAT_RESUBMIT/날짜 제거(중복제목 오탐 방지)."""
    stem = name.rsplit(".", 1)[0] if "." in str(name) else str(name)
    s = str(stem).upper()
    s = re.sub(r"20\d{6}", "", s)
    s = re.sub(r"FORMAT[_\s\-]*RESUBMIT", "", s)
    s = re.sub(r"CODEPACK|KODEX\d*|CODEX\d*|GEM", "", s)
    s = re.sub(r"_+", "_", s).strip("_")
    return s or stem


def _rc12_verify_titles(name, sha8, design):
    """[rc12검증] 짧은 제목 후보 — 긴 공통 템플릿 낱말을 빼서 _intake_dup_check 오탐(같은 제목)을 피한다."""
    pre = "[rc12검증] "
    stem = name.rsplit(".", 1)[0] if "." in name else name
    core = _verify_core(name)
    out = []
    for t in (
        pre + "%s (%s)" % (core, sha8),
        pre + "%s %s" % (core, sha8),
        pre + "%s (%s)" % (stem, sha8),
        pre + "%s (sha8 %s)" % (stem, sha8),
    ):
        if t not in out:
            out.append(t)
    return out


def _pick_verify_title(name, sha8, design):
    cands = _rc12_verify_titles(name, sha8, design)
    for c in cands:
        if title_ok(c):
            return c
    return cands[0]


def _run_add_verify(title, desc, pack_path):
    """원본 무수정 읽기 전용 검증 티켓 add. --file 은 검증할 팩 파일(실재) — 수정 대상 아님."""
    cmd = [
        sys.executable, str(QB), "--root", str(ROOT), "add",
        "--title", title, "--priority", "P2", "--content", desc,
        "--source", "conveyor_to_ticket_bridge",
        "--rollback", "CONVEYOR_RC12_TRIAGE_V1=0 · CONVEYOR_TO_TICKET_V1=0",
    ]
    if str(pack_path or "").strip():
        cmd.extend(["--file", str(pack_path).strip()])
    return subprocess.run(cmd, capture_output=True, text=True, timeout=30)


def _rc12_triage_one(name, sha, sha8, stem, src, ts, titles):
    """rc=12 차단 1건 분류·처리. dict(action=discard|verify|error, ...) 반환."""
    code_paths, pack_path = _pack_code_paths_safe(name, sha, src)
    why = _rc12_discard_reason(name, sha, sha8, stem, src, titles, ts)
    if why:
        return {"action": "discard", "detail": why}
    design = _is_design_ui_pack(name, code_paths)
    sbx = None
    if REVIEW_ONLY_SANDBOX:
        try:
            sbx = review_only_sandbox_run(name, sha, src, [])
        except Exception:
            sbx = None
    vtitle = _pick_verify_title(name, sha8, design)
    desc = ("codepack_conveyor READY_TO_PLUG rc=12(USE_SITE_UNVERIFIED) 자동 분류 → [rc12검증] 원본 무수정 읽기 전용 검증 티켓\n"
            "분류: " + ("디자인·UI 교체성 — REVIEW_ONLY · 승인 1회 필요(자동 실행 금지)"
                       if design else "신규 파일 설치형 — 격리 검증 후 승인") + "\n")
    if design:
        desc += "REVIEW_ONLY: true · 승인 1회 필요(지우님) — 자동 실행 금지\n"
    desc += "출처: %s\n시각: %s\nSHA256: %s\n원본 이름: %s\n" % (src, ts, sha, name)
    if pack_path:
        desc += "팩 파일: %s\n" % pack_path
    desc += ("nonwrite: true\nreadonly: true\n"
             "왜 rc=12: 큐 입구 USE_SITE 게이트가 '실제 쓸 곳 0곳'으로 막음(신규 파일 설치형 — SHA256SUMS·INSTALL 안내문 확인)\n"
             "검증 대상: 팩 파일 안 코드 파일 %d개 전체(후보 이름은 팩 파일 안 목록 그대로 — 본문에는 따로 적지 않음)\n" % len(code_paths))
    if sbx:
        desc += "격리 자체시험(/tmp, 원본 무수정): verdict=%s%s\n" % (
            sbx.get("verdict"), (" · state=%s" % sbx.get("state_file")) if sbx.get("state_file") else "")
    desc += ("할 일(읽기 전용): 팩 원본은 수정하지 말고 /tmp 격리 폴더에만 풀어 ①SHA256SUMS 대조 ②문법 검사 "
             "③--selftest ④대상 충돌 확인 → 결과를 진행 기록에 남긴다.\n"
             "금지: 원본(팩·라이브 파일) 수정 0 · 자동 적용 금지 · 덮어쓰기 금지"
             + (" · 지우님 승인 1회 전 실행 금지" if design else "") + "\n")
    vp = _run_add_verify(vtitle, desc, pack_path)
    _vout = (vp.stdout or "") + "\n" + (vp.stderr or "")
    if vp.returncode != 0 and "적응형 문 닫힘" in _vout:
        return {"action": "deferred"}
    if vp.returncode != 0 and "같은 제목" in _vout:
        # 오탐 중복 제목 — 고유 제목 후보로 1회 더
        for alt in _rc12_verify_titles(name, sha8, design)[1:]:
            vp2 = _run_add_verify(alt, desc, pack_path)
            if vp2.returncode == 0:
                vp, vtitle = vp2, alt
                break
    if vp.returncode == 0:
        out = (vp.stdout or "").strip()
        m = re.search(r"\b(\d{6}-\d+)\b", out)
        return {"action": "verify", "title": vtitle, "ticket": (m.group(1) if m else ""),
                "design": bool(design), "verdict": (sbx or {}).get("verdict"),
                "out": out[-120:]}
    return {"action": "error", "title": vtitle, "rc": vp.returncode, "err": _tail(vp)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--max-per-run", type=int, default=20)
    ap.add_argument("--selftest", action="store_true",
                    help="261230 RC12_TRIAGE 격리 자체시험(임시 HOME·원장·박스 픽스처, 라이브 무수정)")
    args = ap.parse_args()
    if args.selftest:
        return _selftest_run()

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
    rc12_verify = []
    rc12_discards = []
    rc12_design = 0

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
        _auto_target = ""
        if USE_SITE_CHECK:
            _us_state, _us_detail = pack_use_site(name, sha, src)
            if _us_state == "unverified":
                # 등록 전 '실제 쓸 곳 1곳' 확인 실패 — 새 티켓 0, seen 기록(다음 회차 재시도 0)
                seen[key] = {"name": name, "reason": "use_site_unverified", "detail": _us_detail, "ts": ts,
                             "checked_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
                use_site_skips.append({"name": name, "detail": _us_detail})
                skipped += 1
                continue
        if CONVEYOR_AUTO_TARGET:
            # 261230 컨베이어 B4: 팩에서 이미 파싱한 대상 후보(code_paths) → --file 자동 전달
            try:
                _auto_target = pack_target_paths(name, sha, src)
            except Exception:
                _auto_target = ""
        if len(created) + len(rc12_verify) >= args.max_per_run:
            break

        title, needs_force = pick_title(name, sha8)
        desc = (f"codepack_conveyor READY_TO_PLUG 자동 브리지 연결\n출처: {src}\n시각: {ts}\n"
                f"SHA256: {sha}\n원본 이름: {name}\n원칙: 검수/실설치 영수증 후 반영완료 이동")
        if _auto_target:
            desc += f"\ntarget_file: {_auto_target}"
        if args.dry_run:
            created.append({"title": title, "force": needs_force, "target": _auto_target, "dry_run": True})
            continue

        p = _run_add(title, desc, needs_force, _auto_target)
        if p.returncode != 0 and not needs_force and "같은 제목" in ((p.stdout or "") + (p.stderr or "")):
            # 오탐 중복 차단 — sha8·stem 이 큐에 없음을 확인했으므로 고유 제목으로 1회 더 시도
            for alt in title_candidates(name, sha8)[1:]:
                p2 = _run_add(alt, desc, False, _auto_target)
                if p2.returncode == 0:
                    p, title = p2, alt
                    break
            if p.returncode != 0:
                p = _run_add(title, desc, True, _auto_target)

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
        if p.returncode != 0 and RC12_TRIAGE and _rc12_is_unverified(p):
            # 261230 CONVEYOR_RC12_TRIAGE_V1: rc=12 USE_SITE_UNVERIFIED → 3갈래 안전 분류
            _r12 = _rc12_triage_one(name, sha, sha8, stem, src, ts, titles)
            if _r12.get("action") == "discard":
                seen[key] = {"name": name, "reason": "rc12_discard", "detail": _r12.get("detail", ""), "ts": ts,
                             "checked_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
                rc12_discards.append({"name": name, "detail": _r12.get("detail", "")})
                skipped += 1
                continue
            if _r12.get("action") == "deferred":
                deferred += 1
                break
            if _r12.get("action") == "verify":
                _vt = _r12.get("title", "")
                seen[key] = {"name": name, "sha8": sha8, "ticket": _r12.get("ticket", ""), "title": _vt,
                             "reason": "rc12_verify_ticket", "design": bool(_r12.get("design")),
                             "approval_required": bool(_r12.get("design")), "ts": ts,
                             "created_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
                titles += " || " + _vt
                rc12_verify.append({"title": _vt, "ticket": _r12.get("ticket", ""),
                                    "design": bool(_r12.get("design")), "verdict": _r12.get("verdict")})
                if _r12.get("design"):
                    rc12_design += 1
                continue
            errors.append({"title": _r12.get("title", title), "rc": _r12.get("rc", 12),
                           "err": _r12.get("err", "")})
            continue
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
                      "rc12_verify_created": len(rc12_verify), "rc12_design_verify": rc12_design,
                      "rc12_discard": len(rc12_discards),
                      "sample_rc12_verify": rc12_verify[:5], "sample_rc12_discard": rc12_discards[:5],
                      "sample_errors": errors[:3]}, ensure_ascii=False))
    return 0 if not errors else 1


# ---------- 261230 CONVEYOR_RC12_TRIAGE_V1 --selftest (임시 HOME·HERMES_HOME·원장·박스 픽스처, 라이브 무수정) ----------
def _selftest_run():
    """4케이스: ①정상 기존파일 통과(실행 티켓) ②신규 rc=12 → 원본 무수정 읽기전용 검증 티켓(디자인=REVIEW_ONLY·승인1회)
    ③중복·구버전·이미 반영(퇴화) 폐기 ④롤백 ENV=0 시 기존 동작(errors·티켓 0)."""
    import shutil, tempfile
    base = tempfile.mkdtemp(prefix="conveyor_rc12_selftest_")
    checks = []

    def ck(name, cond, detail=""):
        checks.append({"name": name, "pass": bool(cond), "detail": str(detail)[:240]})

    bridge_path = os.path.abspath(__file__)

    def mk_env(tag):
        root = pathlib.Path(base) / tag
        hh = root / "hermes"; home = root / "home"; box = root / "box"
        qroot = hh / "local_queue" / "백로그_큐"
        for d in ("대기", "진행중", "보류", "완료", "제안함", "취소"):
            (qroot / d).mkdir(parents=True, exist_ok=True)
        (hh / "state").mkdir(parents=True, exist_ok=True)
        (home / ".hermes" / "scripts").mkdir(parents=True, exist_ok=True)
        (box / "코덱스_함").mkdir(parents=True, exist_ok=True)
        (home / ".hermes" / "registry" / "secrets").mkdir(parents=True, exist_ok=True)
        (home / ".hermes" / "registry" / "secrets" / "factory_supervisor.secret").write_text(
            "selftest-invalid-token\n", encoding="utf-8")
        (home / ".hermes" / "state").mkdir(parents=True, exist_ok=True)
        os.symlink(str(SCRIPTS), str(hh / "scripts"))
        return {"root": root, "hh": hh, "home": home, "box": box, "qroot": qroot}

    def add_pack(env, stem, files):
        files = dict(files)
        if "INSTALL.md" not in files:
            files["INSTALL.md"] = "# INSTALL\n\nselftest guide\n"
        norm = {}
        for rel, v in files.items():
            b = v if isinstance(v, bytes) else str(v).encode("utf-8")
            if not b.endswith(b"\n"):
                b += b"\n"
            norm[rel] = b
        norm["SHA256SUMS.txt"] = "".join(
            "%s  %s\n" % (hashlib.sha256(b).hexdigest(), rel) for rel, b in norm.items()).encode("utf-8")
        txt = "REQ_ID: SELFTEST_%s\nKIND: CODEPACK\n" % stem
        for rel, b in norm.items():
            txt += "=== FILE: %s ===\n" % rel
            txt += b.decode("utf-8")
        raw = txt.encode("utf-8")
        (env["box"] / "코덱스_함" / (stem + ".txt")).write_bytes(raw)
        return hashlib.sha256(raw).hexdigest()

    def write_ledger(env, rows):
        out = ["\t".join([ts, name, "CODEPACK", sha, "READY_TO_PLUG", src]) for ts, name, sha, src in rows]
        (env["hh"] / "state" / "cloud_comm_receipts.tsv").write_text("\n".join(out) + "\n", encoding="utf-8")

    def run_bridge(env, extra_env=None):
        e = os.environ.copy()
        e.update({
            "CP_HERMES_HOME": str(env["hh"]),
            "CONVEYOR_BOX_ROOT": str(env["box"]),
            "HOME": str(env["home"]),
            "HERMES_HOME": str(env["hh"]),
            "QUEUE_DB_PATH": str(env["hh"] / "state" / "queue.db"),
            "ROS_STATE_DIR": str(env["hh"] / "state"),
            "ROS_LATEST_PATH": str(env["hh"] / "state" / "review_only_sandbox_latest.json"),
            "ROS_TMP_ROOT": str(env["root"] / "rostmp"),
            "REVIEW_ONLY_AUTO_SANDBOX_V1": "0",
            "CONVEYOR_RC12_TRIAGE_V1": "1",
            "EVENTS_REDIS_FALLBACK_V1": "0",
            "EVENTS_SSOT_CONSOLIDATE_V1": "0",
            "QUEUE_ADAPT_TARGET_WAIT_H": "1000",
        })
        if extra_env:
            e.update(extra_env)
        pr = subprocess.run([sys.executable, bridge_path, "--max-per-run", "20"],
                            capture_output=True, text=True, timeout=90, env=e)
        js = {}
        try:
            js = json.loads((pr.stdout or "").strip().splitlines()[-1])
        except Exception:
            js = {"_parse_error": ((pr.stdout or "")[-200:] + " | " + (pr.stderr or "")[-200:])}
        return pr, js

    def tickets(env):
        return sorted((env["qroot"] / "대기").glob("*.md"))

    def seed_done(env, n=4):
        """적응형 문(예상 대기)이 열리도록 최근 하루 완료 처리 기록 n건을 픽스처에 심는다."""
        import datetime as _dt
        now = _dt.datetime.now().astimezone()
        (env["qroot"] / "완료").mkdir(parents=True, exist_ok=True)
        for i in range(n):
            c = (now - _dt.timedelta(minutes=30 + i)).isoformat(timespec="seconds")
            cl = (now - _dt.timedelta(minutes=25 + i)).isoformat(timespec="seconds")
            co = (now - _dt.timedelta(minutes=10 + i)).isoformat(timespec="seconds")
            txt = ("---\nid: \"SEED-%d\"\ntitle: \"selftest throughput seed %d\"\nstatus: 완료\n"
                   "created: \"%s\"\nclaimed_at: \"%s\"\ncompleted_at: \"%s\"\n---\n\n# seed\n"
                   % (i, i, c, cl, co))
            (env["qroot"] / "완료" / ("SEED-%d.md" % i)).write_text(txt, encoding="utf-8")

    try:
        # ① 정상 기존파일 통과 → 실행 티켓 1건
        try:
            env = mk_env("c1")
            seed_done(env)
            # 라이브에 실재하는 파일 이름(codepack_conveyor.py)을 픽스처 대상으로 — HOME 쪽에도 같은 이름 실재
            (env["home"] / ".hermes" / "scripts" / "codepack_conveyor.py").write_text("# exist\n", encoding="utf-8")
            sha = add_pack(env, "CODEPACK_SELFTEST_EXISTING_20261230", {"codepack_conveyor.py": "# exist v1\n"})
            write_ledger(env, [("2026-12-30T09:00:00+09:00",
                                "CODEPACK_SELFTEST_EXISTING_20261230." + sha[:8], sha, "NAS:코덱스_함")])
            pr, js = run_bridge(env)
            tk = tickets(env)
            ok = (pr.returncode == 0 and js.get("created") == 1 and js.get("errors") == 0
                  and js.get("rc12_verify_created", 0) == 0 and len(tk) == 1
                  and "코드팩 자동접수" in (tk[0].read_text(encoding="utf-8", errors="ignore") if tk else ""))
            ck("① 정상 기존파일 통과(실행 티켓 1)", ok,
               "rc=%s created=%s errors=%s verify=%s tickets=%d" % (pr.returncode, js.get("created"), js.get("errors"),
                                                               js.get("rc12_verify_created"), len(tk)))
        except Exception as e:
            ck("① 정상 기존파일 통과(실행 티켓 1)", False, type(e).__name__ + ":" + str(e))

        # ② 신규 파일 rc=12 → 원본 무수정 읽기전용 검증 티켓 분리(일반 1 + 디자인 1)
        try:
            env = mk_env("c2")
            seed_done(env)
            sha_a = add_pack(env, "CODEPACK_SELFTEST_NEWTOOL_20261230", {"brand_new_tool.py": "print('new')\n"})
            sha_b = add_pack(env, "CODEPACK_SELFTEST_DESIGN_THEME_20261230", {"design-tokens.css": ":root{--x:1}\n"})
            write_ledger(env, [
                ("2026-12-30T10:00:00+09:00", "CODEPACK_SELFTEST_NEWTOOL_20261230." + sha_a[:8], sha_a, "NAS:코덱스_함"),
                ("2026-12-30T10:01:00+09:00", "CODEPACK_SELFTEST_DESIGN_THEME_20261230." + sha_b[:8], sha_b, "NAS:코덱스_함"),
            ])
            pr, js = run_bridge(env)
            tk = tickets(env)
            bodies = [t.read_text(encoding="utf-8", errors="ignore") for t in tk]
            has_verify = any("[rc12검증]" in b and "nonwrite: true" in b and "원본 무수정" in b for b in bodies)
            has_design = any("REVIEW_ONLY" in b and "승인 1회 필요" in b for b in bodies)
            ok = (pr.returncode == 0 and js.get("errors") == 0 and js.get("created") == 0
                  and js.get("rc12_verify_created") == 2 and js.get("rc12_design_verify") == 1
                  and len(tk) == 2 and has_verify and has_design)
            ck("② 신규 rc=12 → 읽기전용 검증 티켓 분리(디자인 REVIEW_ONLY·승인1회)", ok,
               "rc=%s errors=%s verify=%s design=%s tickets=%d" % (pr.returncode, js.get("errors"),
                                                                  js.get("rc12_verify_created"),
                                                                  js.get("rc12_design_verify"), len(tk)))
        except Exception as e:
            ck("② 신규 rc=12 → 읽기전용 검증 티켓 분리(디자인 REVIEW_ONLY·승인1회)", False, type(e).__name__ + ":" + str(e))

        # ③ 중복·구버전·이미 반영(퇴화) 차단 → 사유 1줄 폐기
        try:
            env = mk_env("c3")
            seed_done(env)
            # (a) 구버전: 같은 코어의 더 새 FORMAT_RESUBMIT 팩이 원장에 있음
            sha_o = add_pack(env, "CODEPACK_SELFTEST_OLDGUARD_20261230", {"old_guard_tool.py": "print('old')\n"})
            sha_n = add_pack(env, "CODEPACK_GEM_FORMAT_RESUBMIT_SELFTEST_OLDGUARD_20261230",
                             {"old_guard_tool.py": "print('new')\n"})
            # (b) 이미 반영: 팩 코드가 H(임시 hermes) 바로 아래 같은 내용으로 실재
            same = "print('same')\n"
            sha_s = add_pack(env, "CODEPACK_SELFTEST_SAMECODE_20261230", {"already_same_tool.py": same})
            (env["hh"] / "already_same_tool.py").write_text(same, encoding="utf-8")
            write_ledger(env, [
                ("2026-12-30T10:00:00+09:00", "CODEPACK_SELFTEST_OLDGUARD_20261230." + sha_o[:8], sha_o, "NAS:코덱스_함"),
                ("2026-12-30T10:05:00+09:00", "CODEPACK_GEM_FORMAT_RESUBMIT_SELFTEST_OLDGUARD_20261230." + sha_n[:8],
                 sha_n, "NAS:코덱스_함"),
                ("2026-12-30T10:06:00+09:00", "CODEPACK_SELFTEST_SAMECODE_20261230." + sha_s[:8], sha_s, "NAS:코덱스_함"),
            ])
            pr, js = run_bridge(env)
            tk = tickets(env)
            seen_txt = (env["hh"] / "state" / "conveyor_ticket_seen.json").read_text(encoding="utf-8", errors="ignore")
            dup_reason = _rc12_discard_reason("x.YYYY", "deadbeef" * 8, "deadbeef", "x", "", "titles contain deadbeef", "2026-12-30T00:00:00+09:00")
            ok = (pr.returncode == 0 and js.get("errors") == 0
                  and js.get("rc12_discard") == 2 and js.get("rc12_verify_created") == 1
                  and len(tk) == 1 and "rc12_discard" in seen_txt and "구버전" in seen_txt and "이미 반영됨" in seen_txt
                  and "이미 같은 팩" in dup_reason)
            ck("③ 중복·구버전·이미 반영(퇴화) 폐기(사유 1줄)", ok,
               "rc=%s errors=%s discard=%s verify=%s tickets=%d dup=%s" % (
                   pr.returncode, js.get("errors"), js.get("rc12_discard"),
                   js.get("rc12_verify_created"), len(tk), dup_reason))
        except Exception as e:
            ck("③ 중복·구버전·이미 반영(퇴화) 폐기(사유 1줄)", False, type(e).__name__ + ":" + str(e))

        # ④ 롤백 CONVEYOR_RC12_TRIAGE_V1=0 → 기존 동작(errors 1·티켓 0·rc=1)
        try:
            env = mk_env("c4")
            seed_done(env)
            sha = add_pack(env, "CODEPACK_SELFTEST_ROLLBACK_20261230", {"rollback_tool.py": "print('r')\n"})
            write_ledger(env, [("2026-12-30T11:00:00+09:00",
                                "CODEPACK_SELFTEST_ROLLBACK_20261230." + sha[:8], sha, "NAS:코덱스_함")])
            pr, js = run_bridge(env, extra_env={"CONVEYOR_RC12_TRIAGE_V1": "0"})
            tk = tickets(env)
            ok = (pr.returncode == 1 and js.get("errors") == 1 and js.get("created") == 0
                  and js.get("rc12_verify_created", 0) == 0 and len(tk) == 0)
            ck("④ 롤백 ENV=0 → 기존 동작(errors 1·검증 티켓 0·rc=1)", ok,
               "rc=%s errors=%s verify=%s tickets=%d" % (pr.returncode, js.get("errors"),
                                                       js.get("rc12_verify_created", 0), len(tk)))
        except Exception as e:
            ck("④ 롤백 ENV=0 → 기존 동작(errors 1·검증 티켓 0·rc=1)", False, type(e).__name__ + ":" + str(e))
        try:
            _bp_ok, _bp_why = _usc_file_ok("backup/scripts/conveyor_to_ticket_bridge.py")
            ck("⑤ backup/ 접두 대상 실재 인정·없는 파일 거절 유지(261231-58)",
               _bp_ok and _bp_why.startswith("실재:")
               and _strip_backup_prefix("backup/scripts/x.py") == "scripts/x.py"
               and not _usc_file_ok("backup/scripts/zz_" + "nosuch_qzx.py")[0], _bp_why)
        except Exception as e:
            ck("⑤ backup/ 접두 대상 실재 인정·없는 파일 거절 유지(261231-58)", False, type(e).__name__)
    finally:
        shutil.rmtree(base, ignore_errors=True)

    passed = sum(1 for c in checks if c["pass"])
    out = {"selftest": "PASS" if passed == len(checks) else "FAIL",
           "passed": passed, "total": len(checks), "cases": checks}
    print(json.dumps(out, ensure_ascii=False))
    return 0 if passed == len(checks) else 1



if __name__ == "__main__":
    raise SystemExit(main())
