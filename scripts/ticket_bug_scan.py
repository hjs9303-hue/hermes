#!/usr/bin/env python3
"""Unified 0-token ticket & queue hygiene scanner (shared standard: skills/ticket-bug-scan/SKILL.md).
Usage:
  python3 ~/.hermes/scripts/ticket_bug_scan.py          # dry-run summary
  python3 ~/.hermes/scripts/ticket_bug_scan.py --json   # JSON output (<1s)
  python3 ~/.hermes/scripts/ticket_bug_scan.py --apply  # archive dups, unblock prereqs, repair sigs (delete=0)
"""
# 261227-P1-COREKIT-5HELPERS-ATOMIC30: 공용 원자적 쓰기 헬퍼(core_kit atomic_write_text/bytes) · 1초 롤백 ATOMIC_WRITE_V1=0
import os as _aw_os, sys as _aw_sys
_aw_root = _aw_os.path.dirname(_aw_os.path.abspath(__file__))
for _aw_i in range(5):
    if _aw_os.path.isdir(_aw_os.path.join(_aw_root, "zr_modules")):
        break
    _aw_root = _aw_os.path.dirname(_aw_root)
if _aw_root not in _aw_sys.path:
    _aw_sys.path.append(_aw_root)
try:
    from zr_modules.core_kit import atomic_write_text as _atomic_write_text, atomic_write_bytes as _atomic_write_bytes
except Exception:
    def _atomic_write_text(path, text, encoding="utf-8", **kw):
        with open(path, "w", encoding=encoding) as _f:
            _f.write(text)
import collections
import datetime
import json
import os
import pathlib
import re
import shutil
import sqlite3
import sys
import time

def _honest_ok(counts) -> bool:
    # 261231-786 체크2: 적발 있는데 ok=True 거짓통과 금지. counts 합계 0일 때만 ok.
    # 롤백 TICKET_BUG_SCAN_HONEST_V1=0 (구 ok=True 상시).
    if os.getenv('TICKET_BUG_SCAN_HONEST_V1', '1') == '0':
        return True
    if not isinstance(counts, dict):
        return False
    return sum(v for v in counts.values() if isinstance(v, int)) == 0

# Shared queue_board parse_resume semantics: date-only => local midnight,
# offset-bearing ISO => server-local naive, invalid => None (fail closed).
def parse_resume(raw):
    if raw is None:
        return None
    text = str(raw).strip().strip('"').strip("'").strip()
    if not text:
        return None
    try:
        result = datetime.datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return result.astimezone().replace(tzinfo=None) if result.tzinfo else result


def resume_due_now(raw, now):
    """Empty means no scheduled restriction; invalid date never auto-releases.
    TICKET_RESUME_TIME_V1=0 safely holds explicit date/time entries for review,
    instead of restoring the known premature same-day release.
    """
    if not str(raw or "").strip():
        return True
    if os.environ.get("TICKET_RESUME_TIME_V1", "1") == "0":
        return False
    parsed = parse_resume(raw)
    return parsed is not None and parsed <= now

def _resolve_hermes_home() -> pathlib.Path:
    env_h = os.environ.get("HERMES_HOME")
    if env_h:
        return pathlib.Path(env_h)
    home = pathlib.Path.home()
    if (home / ".hermes/state/queue.db").exists() or (home / ".hermes/local_queue").exists():
        return home / ".hermes"
    fb = pathlib.Path("/home/fred9303/.hermes")
    return fb if fb.exists() else home / ".hermes"

H = _resolve_hermes_home()
DB_PATH = pathlib.Path(os.environ.get("QUEUE_DB_PATH") or (H / "state/queue.db"))
_LOCAL_Q = H / "local_queue/백로그_큐"
_NAS_Q = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")
QROOT = _LOCAL_Q if _LOCAL_Q.exists() else _NAS_Q

SCRIPTS_DIR = str(H / "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

REQUIRED_FM = ("id", "title", "status")
SKIP_SUBDIRS = ("_아카이브", "아카이브", "_백업", ".claim_locks", "__pycache__")

# 261228 피클2 TBS_FAST_IO_V1: 20초 스캐너 타임아웃 여유 확보(결과 동일·롤백 TBS_FAST_IO_V1=0).
_TBS_FAST_IO_ENV = "TBS_FAST_IO_V1"
_TBS_NAS_DEADLINE_ENV = "TBS_NAS_DEADLINE_SEC"
_NORM_BRACKET_RE = re.compile(r"\[[^\]]+\]")
_NORM_NONWORD_RE = re.compile(r"[^\w가-힣]+")
_NORM_WS_RE = re.compile(r"\s+")
_MD_ID_RE = re.compile(r"((?:2612|2611)\d{2}-[0-9A-Za-z]+)")
_DOC_DATE_RE = re.compile(r"(20\d{2})-(\d{2})-(\d{2})")


# 261230-244 검사기 오탐 통합: 아카이브 폴더 안 문서는 활성 티켓이 아니다.
# 종전에는 정확히 "_아카이브/아카이브/_백업" 인 첫 폴더만 제외해서
# "_아카이브_기반영중복_261228", "archive/dup", "_MANIFEST*.md" 가 활성 티켓으로 세어져
# mirror_drift·six_pack·files_meta·similar_title 오탐이 났다.
# 롤백(1초): TICKET_BUG_SCAN_ARCHIVE_SKIP_V1=0 → 종전 판정.
_ARCHIVE_SKIP_ENV = "TICKET_BUG_SCAN_ARCHIVE_SKIP_V1"


def _is_archive_part(part: str) -> bool:
    """경로 조각이 아카이브/백업 폴더인가. '아카이브개선' 같은 프로젝트 폴더는 아니다."""
    if os.environ.get(_ARCHIVE_SKIP_ENV, "1").strip() == "0":
        return part in SKIP_SUBDIRS
    p = str(part or "").strip()
    low = p.lower()
    if p in SKIP_SUBDIRS or low in (".claim_locks", "__pycache__"):
        return True
    for tok in ("_아카이브", "아카이브", "_백업", "_archive", "archive", "_backup", "backup"):
        base = tok.lower()
        if low == base:
            return True
        if low.startswith(base) and len(low) > len(base) and low[len(base)] in "_-0123456789":
            return True
    return False


def _is_non_ticket_doc(name: str, parts) -> bool:
    """_MANIFEST 문서나 아카이브 폴더 안 문서는 티켓 검수 대상이 아니다."""
    if str(name or "").startswith("_MANIFEST"):
        return os.environ.get(_ARCHIVE_SKIP_ENV, "1").strip() != "0"
    return any(_is_archive_part(part) for part in list(parts)[:-1])


def _tbs_fast_io_on() -> bool:
    return os.environ.get(_TBS_FAST_IO_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def _norm_title(t: str) -> str:
    if not _tbs_fast_io_on():
        t = re.sub(r"\[[^\]]+\]", " ", t or "")
        t = re.sub(r"[^\w가-힣]+", " ", t.lower()).strip()
        return re.sub(r"\s+", " ", t)
    t = _NORM_BRACKET_RE.sub(" ", t or "")
    t = _NORM_NONWORD_RE.sub(" ", t.lower()).strip()
    return _NORM_WS_RE.sub(" ", t)


def _title_tokens(t: str) -> set:

    return {w for w in _norm_title(t).split() if len(w) >= 2}


def _has_bad_fm_prefix(txt: str) -> bool:
    """True when leading lines (e.g. '제안 번호: NNN') appear before frontmatter '---'."""
    stripped = (txt or "").lstrip()
    if stripped.startswith("---"):
        return False
    return bool(re.match(r"^(?:제안\s*번호\s*:[^\n]*\n|\s*\n)+---", txt or ""))


def _parse_fm(txt: str) -> tuple[dict, str, str]:
    m = re.match(r"^(?:제안\s*번호\s*:[^\n]*\n|\s*\n)*---\s*\n(.*?)\n---\s*\n?(.*)$", txt, re.S)
    if not m:
        return {}, "", txt
    raw_fm, body = m.group(1), m.group(2)
    d = {}
    for line in raw_fm.splitlines():
        if ":" in line and not line.lstrip().startswith("#"):
            k, v = line.split(":", 1)
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
                v = v[1:-1]
            d[k.strip()] = v
    return d, raw_fm, body


# 261228 C2-PREFLIGHT-ON-SLOT2: 자리표시 말(경로조각 포함)은 파일 경로가 아니다.
#   '미지정/코드팩' 같은 자리표시가 target_file 로 자동 보충되지 않도록 거절(skip)한다.
#   롤백(1초): TICKET_BUG_SCAN_PLACEHOLDER_REJECT_V1=0 → 종전(skip 집합만 제외).
_PLACEHOLDER_TARGET_SEGS = {
    "미지정", "미확인", "없음", "미정", "해당없음", "tbd", "todo", "none", "null", "auto", "자동",
}
_PLACEHOLDER_TARGET_REJECT_V1 = "TICKET_BUG_SCAN_PLACEHOLDER_REJECT_V1"


def _is_placeholder_target_token(cand: str) -> bool:
    """자리표시 토큰이거나 첫 경로조각이 자리표시 말이면 True(파일 경로 아님)."""
    t = str(cand or "").strip().strip("`\"' ").strip().lower()
    if not t or t in ("-", "n/a"):
        return True
    if t in _PLACEHOLDER_TARGET_SEGS:
        return True
    head = t.replace("\\", "/").split("/")[0].strip()
    return head in _PLACEHOLDER_TARGET_SEGS


def _is_nonwrite(fm) -> bool:
    """261230-240: 조사 전용(nonwrite: true) 티켓은 대상 파일 공란이 정상이라 공란 집계에서 뺀다."""
    return str((fm or {}).get("nonwrite") or "").strip().strip("\"'").lower() in ("true", "1", "yes", "y")


def _no_target_ready_demote(fm) -> bool:
    """261230-240: 대상 파일·nonwrite 둘 다 없는 대기 티켓은 ready=true 일 수 없다.

    발행 입구(qb_add 승인 경로)가 대상 없이 ready=true 로 연 건을 apply 스캔이
    ready=false 로 바로잡는다. 좋은 입력(대상 있음·nonwrite·이미 ready=false)은
    건드리지 않는다. 롤백 NO_TARGET_READY_DEMOTE_V1=0.
    """
    if os.environ.get("NO_TARGET_READY_DEMOTE_V1", "1").strip() == "0":
        return False
    tf = (fm.get("target_file") or fm.get("files") or "").strip()
    if tf and tf.lower() not in ("none", "없음", "-", "n/a"):
        return False
    if _is_nonwrite(fm):
        return False
    return str(fm.get("ready") or "").strip().lower() != "false"


def _extract_body_target_file(body: str) -> str:
    """Extract first plausible file path from ticket body (before '## 진행 기록')."""
    text = str(body or "")
    cut = text.find("## 진행 기록")
    before_log = text[:cut] if cut >= 0 else text
    skip = {"none", "null", "-", "없음", "n/a", "auto"}

    def _clean(cand: str) -> str:
        c = cand.strip().strip("`\"' ").split()[0] if cand.strip() else ""
        c = c.rstrip(",.;:)")
        if not c or c.lower() in skip or c.startswith(("http://", "https://")):
            return ""
        # 261228 C2-PREFLIGHT-ON-SLOT2: 자리표시 말(경로조각 포함)은 파일 경로가 아니다 → 자동보충 거절(skip).
        #   '미지정/코드팩' 같은 자리표시가 target_file 로 채워지지 않게 한다.
        #   롤백(1초): TICKET_BUG_SCAN_PLACEHOLDER_REJECT_V1=0 → 종전(skip 집합만 제외).
        if (os.environ.get(_PLACEHOLDER_TARGET_REJECT_V1, "1") != "0"
                and _is_placeholder_target_token(c)):
            return ""
        if "/" in c or re.search(r"\.[A-Za-z0-9]{1,6}$", c):
            return c
        return ""

    for m in re.finditer(
        r"^[ \t]*(?:-\s*)?(?:target_file|target|files|대상\s*파일)\s*:\s*(.+?)[ \t]*$",
        before_log,
        re.M,
    ):
        for part in re.split(r"[,·]", m.group(1)):
            c = _clean(part)
            if c:
                return c
    for m in re.finditer(
        r"`([^`\n]+?\.(?:py|html|js|ts|md|json|sh|yaml|yml|css))`",
        before_log,
    ):
        c = _clean(m.group(1))
        if c:
            return c
    # 261230-240: 여섯 칸 자동 보충·작업팩 절은 진행 기록 뒤에 붙어 종전 추출이 못 봤다.
    # 그 두 절 안의 명시 대상 파일 줄만 추가로 읽는다(진행 기록·댓글의 임의 경로 제외,
    # 자리표시는 _clean 이 거절). 롤백: TICKET_BUG_SCAN_TAIL_TARGET_V1=0
    if os.environ.get("TICKET_BUG_SCAN_TAIL_TARGET_V1", "1") != "0":
        for sec in re.finditer(
            r"^##\s*(?:여섯 칸 자동 보충|작업팩)\b[^\n]*\n(.*?)(?=^##\s|\Z)",
            text, re.M | re.S,
        ):
            for m in re.finditer(
                r"^[ \t]*(?:-\s*)?(?:target_file|target|files|대상\s*파일)\s*:\s*(.+?)[ \t]*$",
                sec.group(1), re.M,
            ):
                for part in re.split(r"[,·]", m.group(1)):
                    c = _clean(part)
                    if c:
                        return c
    return ""


def _collect_inprogress_targets(qroot: pathlib.Path = None) -> set[str]:
    """Collect target_file / files (full + basename) currently occupied in 진행중/."""
    root = qroot or QROOT
    ip_dir = root / "진행중"
    occupied: set[str] = set()
    if not ip_dir.exists():
        return occupied
    for p in ip_dir.rglob("*.md"):
        if p.name.startswith(".") or ".bak" in p.name:
            continue
        if any(_is_archive_part(part) for part in p.relative_to(ip_dir).parts[:-1]):
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        fm, _, _ = _parse_fm(txt)
        raw = (fm.get("target_file") or fm.get("files") or "").strip()
        if not raw or raw.lower() in ("none", "없음", "-", "n/a", "auto"):
            continue
        for part in [x.strip() for x in re.split(r"[,;\s]+", raw) if x.strip()]:
            occupied.add(part)
            occupied.add(pathlib.Path(part).name)
    return occupied


def _set_fm_field(txt: str, key: str, value: str) -> str:
    m = re.match(r"^(---\s*\n)(.*?)(\n---\s*\n?.*)$", txt, re.S)
    if not m:
        return f"---\n{key}: \"{value}\"\n---\n" + txt
    head, fm_body, tail = m.group(1), m.group(2), m.group(3)
    pat = re.compile(rf"^{re.escape(key)}:\s*.*$", re.M)
    line = f'{key}: "{value}"'
    if pat.search(fm_body):
        fm_body = pat.sub(line, fm_body, count=1)
    else:
        fm_body = fm_body.rstrip() + f"\n{line}"
    return head + fm_body + tail


def _r005_fix_text(txt, tid="", title=""):
    """261231 R005_DIRECT_UNIFY_V1(기본 ON · =0 롤백): 서명 보수 티켓도 공용 R005 보완(qb_add)을 거친다."""
    try:
        from qb_modules import qb_add as _r5
        return _r5.r005_fix_text(txt, tid, title)
    except Exception:
        return txt


def _load_done_index(snapshot: dict = None) -> tuple[set, set]:
    if snapshot and "done_ids" in snapshot and "done_titles" in snapshot:
        return snapshot["done_ids"], snapshot["done_titles"]
    done_ids, done_titles = set(), set()
    if DB_PATH.exists() and DB_PATH.stat().st_size > 0:
        try:
            con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=3)
            try:
                for tid, title in con.execute("SELECT id, title FROM tickets WHERE status='완료'"):
                    if tid:
                        done_ids.add(str(tid).strip())
                    if title:
                        nt = _norm_title(str(title))
                        if nt:
                            done_titles.add(nt)
            finally:
                con.close()
            return done_ids, done_titles
        except Exception as e:
            print(f"[ticket_bug_scan] queue.db read warn: {e}", file=sys.stderr)
    return done_ids, done_titles


def _extract_prereqs(fm: dict, subdir_name: str) -> list[str]:
    prereqs = []
    dep = fm.get("depends_on", "").strip()
    if dep:
        prereqs.extend(x.strip() for x in re.split(r"[,\s]+", dep) if x.strip())
    br = fm.get("blocked_reason", "")
    for m in re.finditer(r"선행\s*미완료:\s*([A-Za-z0-9_-]+)", br):
        prereqs.append(m.group(1).strip())
    return list(dict.fromkeys(prereqs))


def _unique_dst(dst_dir: pathlib.Path, name: str) -> pathlib.Path:
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / name
    if not dst.exists():
        return dst
    stem = pathlib.Path(name).stem
    suf = pathlib.Path(name).suffix
    return dst_dir / f"{stem}_{int(time.time())}{suf}"


def _db_remove(rel_path: str) -> None:
    try:
        import queue_db
        queue_db.remove(rel_path, db=DB_PATH)
    except Exception as e:
        print(f"[ticket_bug_scan] queue_db.remove warn ({rel_path}): {e}", file=sys.stderr)


def _db_mirror(rel_path: str, meta: dict, folder: str) -> None:
    try:
        import queue_db
        queue_db.mirror(rel_path, meta, folder=folder, db=DB_PATH)
    except Exception as e:
        print(f"[ticket_bug_scan] queue_db.mirror warn ({rel_path}): {e}", file=sys.stderr)


def _extract_doc_date(name: str, mtime: float) -> datetime.date:
    m = re.search(r"(20\d{2})-(\d{2})-(\d{2})", name)
    if m:
        try:
            return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    m2 = re.search(r"(?:^|_)(\d{2})(\d{2})(\d{2})(?:_|-)", name)
    if m2:
        try:
            return datetime.date(2000 + int(m2.group(1)), int(m2.group(2)), int(m2.group(3)))
        except ValueError:
            pass
    return datetime.date.fromtimestamp(mtime)


def _scan_custom_dir(target_dir: str, apply: bool = False, snapshot: dict = None) -> dict:
    t0 = time.monotonic()
    today_d = datetime.date.today()
    today_compact = today_d.strftime("%Y%m%d")
    done_ids, done_titles = _load_done_index(snapshot)

    tp = pathlib.Path(target_dir)
    if not tp.is_absolute():
        tp = QROOT / target_dir
    if not tp.exists():
        return {"ok": False, "error": f"dir_not_found:{tp}"}

    skip_tops = {"아카이브", "_아카이브", "_archive_20261216", "backups", "_백업", "증거", "복리구조-시제품"}
    done_dups, stale_proposals, similar_dups, kept_items = [], [], [], []
    already_archived = 0
    applied = {"archived_done_dup": 0, "archived_stale": 0, "archived_similar_dup": 0}
    candidates = []

    for p in sorted(tp.rglob("*.md")):
        if p.name.startswith(".") or ".bak" in p.name:
            continue
        rel_tp = p.relative_to(tp)
        top = rel_tp.parts[0] if len(rel_tp.parts) > 1 else "."
        if top in skip_tops:
            already_archived += 1
            continue
        try:
            rel = str(p.relative_to(QROOT))
        except ValueError:
            rel = str(rel_tp)
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
            st_mtime = p.stat().st_mtime
        except OSError:
            continue

        fm, _, _ = _parse_fm(txt)
        tid = fm.get("id", "").strip()
        title = fm.get("title", "").strip()
        if not title:
            for line in txt.splitlines():
                if line.lstrip().startswith("#"):
                    title = line.lstrip("#").strip()
                    break
        if not title:
            title = p.stem
        ntitle = _norm_title(title)
        doc_date = _extract_doc_date(p.name, st_mtime)
        age_days = (today_d - doc_date).days

        # 1) Already completed duplicate check (frontmatter id, title, or filename ticket id)
        dup_reason = ""
        if tid and tid in done_ids:
            dup_reason = f"id:{tid}"
        elif ntitle and len(ntitle) >= 6 and ntitle in done_titles:
            dup_reason = f"title:{title[:40]}"
        else:
            for ftid in re.findall(r"(2612\d{2}-[A-Za-z0-9-]+|PROP-\d+)", p.name):
                if ftid in done_ids:
                    dup_reason = f"fname_id:{ftid}"
                    break
        if dup_reason:
            done_dups.append({"path": rel, "reason": dup_reason})
            if apply:
                dst = _unique_dst(tp / "아카이브" / f"기완료_{today_compact}", p.name)
                shutil.move(str(p), str(dst))
                _db_remove(rel)
                applied["archived_done_dup"] += 1
            continue

        # 2) Stale proposal check (age >= 5 days, excluding protected keywords)
        is_protected = any(k in p.name or k in title for k in ("지우", "P0", "장애", "긴급"))
        if age_days >= 5 and not is_protected:
            stale_proposals.append({"path": rel, "doc_date": doc_date.isoformat(), "age_days": age_days})
            if apply:
                dst = _unique_dst(tp / "아카이브" / f"구형정리_{today_compact}", p.name)
                shutil.move(str(p), str(dst))
                _db_remove(rel)
                applied["archived_stale"] += 1
            continue

        candidates.append({
            "path": p,
            "rel": rel,
            "id": tid,
            "title": title,
            "tokens": _title_tokens(title) | _title_tokens(p.stem),
            "sort_key": (doc_date.toordinal(), st_mtime),
        })

    # 3) Similar title duplicate check among remaining candidates (keep newest, archive older)
    archived_idx = set()
    n = len(candidates)
    for i in range(n):
        if i in archived_idx:
            continue
        ti = candidates[i]["tokens"]
        if len(ti) < 3:
            continue
        for j in range(i + 1, n):
            if j in archived_idx:
                continue
            tj = candidates[j]["tokens"]
            if len(tj) < 3:
                continue
            inter = len(ti & tj)
            union = len(ti | tj)
            if union and (inter / union) >= 0.75:
                older_idx = i if candidates[i]["sort_key"] < candidates[j]["sort_key"] else j
                newer_idx = j if older_idx == i else i
                archived_idx.add(older_idx)
                similar_dups.append({
                    "archived": candidates[older_idx]["rel"],
                    "kept": candidates[newer_idx]["rel"],
                    "jaccard": round(inter / union, 2),
                })
                if apply and candidates[older_idx]["path"].exists():
                    dst = _unique_dst(tp / "아카이브" / f"중복정리_{today_compact}", candidates[older_idx]["path"].name)
                    shutil.move(str(candidates[older_idx]["path"]), str(dst))
                    _db_remove(candidates[older_idx]["rel"])
                    applied["archived_similar_dup"] += 1
                if older_idx == i:
                    break

    for idx, c in enumerate(candidates):
        if idx not in archived_idx:
            kept_items.append(c["rel"])

    # 5.5) Folder(정본) vs queue.db(조회 거울) mirror drift check (MIRROR_DRIFT_CHECK_V1=0 to disable)
    mirror_drift = []
    if os.environ.get("MIRROR_DRIFT_CHECK_V1", "1") != "0" and DB_PATH.exists() and DB_PATH.stat().st_size > 0:
        try:
            fs_map = {}
            skip_set = set(SKIP_SUBDIRS)
            for _fld in ("대기", "진행중", "보류"):
                _sub = QROOT / _fld
                if not _sub.exists():
                    continue
                for _root, _dirs, _files in os.walk(_sub):
                    _dirs[:] = [d for d in _dirs if not _is_archive_part(d) and not d.startswith(".")]
                    for _fn in _files:
                        if _fn.endswith(".md") and ".bak" not in _fn and not _fn.startswith(".") and not (_fn.startswith("_MANIFEST") and os.environ.get(_ARCHIVE_SKIP_ENV, "1").strip() != "0"):
                            _rel = str((pathlib.Path(_root) / _fn).relative_to(QROOT))
                            fs_map[_rel] = _fld
            _con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=3)
            try:
                db_map = {
                    str(r[0]): str(r[1])
                    for r in _con.execute("SELECT filename, status FROM tickets WHERE status IN ('대기','진행중','보류')")
                }
            finally:
                _con.close()
            for _rel in sorted(set(fs_map) - set(db_map)):
                mirror_drift.append({"path": _rel, "fs": fs_map[_rel], "db": "missing"})
            for _rel in sorted(set(db_map) - set(fs_map)):
                mirror_drift.append({"path": _rel, "fs": "missing", "db": db_map[_rel]})
            for _rel in sorted(set(fs_map) & set(db_map)):
                if fs_map[_rel] != db_map[_rel]:
                    mirror_drift.append({"path": _rel, "fs": fs_map[_rel], "db": db_map[_rel]})
        except Exception as e:
            print(f"[ticket_bug_scan] mirror_drift warn: {e}", file=sys.stderr)

    elapsed_ms = int((time.monotonic() - t0) * 1000)
    _res = {
        "ok": True,
        "dir": str(tp),
        "apply": apply,
        "elapsed_ms": elapsed_ms,
        "already_archived": already_archived,
        "scanned_active": len(done_dups) + len(stale_proposals) + len(candidates),
        "kept_active": len(kept_items),
        "counts": {
            "done_dup": len(done_dups),
            "stale_proposal": len(stale_proposals),
            "similar_title_dups": len(similar_dups),
        },
        "applied": applied,
        "samples": {
            "done_dup": done_dups[:10],
            "stale_proposal": stale_proposals[:10],
            "similar_title_dups": similar_dups[:10],
            "kept_active": kept_items[:15],
        },
    }
    _res["ok"] = _honest_ok(_res.get("counts"))
    return _res


def _six_pack_fill_values(fm, body, missing):
    """제안 896 승인(제안승인-19): 회수 뒤 SIX_PACK_MISSING 재선점 차단.
    티켓에 이미 있는 사실만으로 여섯 칸 중 빈 칸을 채운다(게이트 면제 아님)."""
    out = {}
    vcmd = str(fm.get("verify_cmd") or "").strip()
    if "대상 파일" in missing:
        cands = []
        for src_t in (vcmd, str(fm.get("root_cause") or ""), str(fm.get("prevention_guard") or "")):
            for m in re.finditer(r"(?:~|/)?[A-Za-z0-9_./-]+\.(?:py|html|js|json|css|md)\b", src_t or ""):
                tok = m.group(0)
                if tok not in cands:
                    cands.append(tok)
        if len(cands) == 1:
            out["대상 파일"] = cands[0]
    if "이미 조사된 경로" in missing:
        mm = re.search(r"##\s*조사지도\s*참조\s*\n((?:\s*[-*·].*\n)+)", body or "")
        if mm:
            lines = [l.strip() for l in mm.group(1).splitlines() if l.strip()]
            if lines:
                out["이미 조사된 경로"] = ("조사지도 참조 %d건 — %s" % (len(lines), lines[0]))[:200]
    if "적용할 패치 자리" in missing:
        mm = re.search(r"(?:주요\s*심볼|먼저\s*볼\s*곳)\s*[:：]\s*(.+)", body or "")
        if mm:
            out["적용할 패치 자리"] = mm.group(1).strip()[:200]
    if "확인 명령" in missing and vcmd and vcmd.lower() not in ("true", "false", "none", "-"):
        out["확인 명령"] = vcmd[:200]
    if "완료 증거" in missing:
        dod = str(fm.get("dod") or "").strip()
        if dod and dod.lower() not in ("-", "none", "없음"):
            out["완료 증거"] = dod[:200]
    return out


def _scan_handoff_missing(qroot: pathlib.Path):
    """제안 802 재발 감시(2026-12-27 keyring_2): '직접 넘겼습니다'·'확정 배정' 쪽지가
    갔는데 티켓 파일이 아직 대기/에 남아 있는 경우를 찾는다(파일 이동 없이 알림만 간 것)."""
    out = []
    if os.environ.get("HANDOFF_MISSING_SCAN_V1", "1") == "0":
        return out
    if not _tbs_fast_io_on():
        # 종전 경로(롤백 TBS_FAST_IO_V1=0)
        try:
            ev = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
            if not ev.exists():
                return out
            with ev.open("rb") as fh:
                fh.seek(0, 2); sz = fh.tell(); fh.seek(max(0, sz - 512 * 1024))
                lines = fh.read().decode("utf-8", "replace").splitlines()
            doing_ids = set()
            for p in (qroot / "진행중").glob("*/*.md"):
                if ".bak" in p.name:
                    continue
                m = re.search(r"((?:2612|2611)\d{2}-[0-9A-Za-z]+)", p.name)
                if m:
                    doing_ids.add(m.group(1).upper())
            done_ids = set()
            for p in (qroot / "완료").rglob("*.md"):
                m = re.search(r"((?:2612|2611)\d{2}-[0-9A-Za-z]+)", p.name)
                if m:
                    done_ids.add(m.group(1).upper())
            wait_ids = {}
            for p in (qroot / "대기").glob("*.md"):
                m = re.search(r"((?:2612|2611)\d{2}-[0-9A-Za-z]+)", p.name)
                if m:
                    wait_ids[m.group(1).upper()] = p.name
            cutoff = time.time() - 12 * 3600
            seen = set()
            for ln in lines:
                try:
                    e = json.loads(ln)
                except Exception:
                    continue
                txt = str(e.get("task") or "") + " " + str(e.get("summary") or "")
                if "직접 넘겼습니다" not in txt and "확정 배정" not in txt:
                    continue
                try:
                    ts = datetime.datetime.fromisoformat(str(e.get("ts") or "").replace("Z", "+00:00")).timestamp()
                except Exception:
                    continue
                if ts < cutoff:
                    continue
                m = re.search(r"((?:2612|2611)\d{2}-[0-9A-Za-z]+)", txt)
                if not m:
                    continue
                tid = m.group(1).upper()
                if tid in doing_ids or tid in done_ids or tid not in wait_ids or tid in seen:
                    continue
                seen.add(tid)
                try:
                    _txt = (qroot / "대기" / wait_ids[tid]).read_text(encoding="utf-8", errors="ignore")
                except Exception:
                    continue
                _fm = {}
                try:
                    if _txt.startswith("---"):
                        _end = _txt.find("\n---", 3)
                        if _end > 0:
                            for _l in _txt[3:_end].splitlines():
                                if ":" in _l:
                                    _k, _v = _l.split(":", 1)
                                    _fm[_k.strip()] = _v.strip().strip('"')
                except Exception:
                    pass
                if _fm.get("reaped_from") or _fm.get("returned_at") or str(_fm.get("return_count") or "0").strip() not in ("", "0"):
                    continue
                if "## 완료 기록" in _txt or "- 결과:" in _txt:
                    continue
                _ms = list(re.finditer(r"##\s*확정 배정\s*\(([^)]+)\)", _txt))
                if _ms:
                    _tail = _txt[_ms[-1].end():]
                    if any(k in _tail for k in ("회수", "반납", "대기로", "되돌", "돌려")):
                        continue
                out.append({"id": tid, "to": str(e.get("to") or ""), "file": wait_ids[tid]})
        except Exception:
            return out
        return out
    # 261228 TBS_FAST_IO_V1: 후보(최근 쪽지가 대기 중 티켓을 가리킴)가 없으면 완료 3800+ 파일 walk 를 건너뛴다.
    #   후보가 있을 때만 os.walk 로 그 후보 id 만 찾는다 — 판정 결과는 종전과 동일.
    try:
        ev = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
        if not ev.exists():
            return out
        with ev.open("rb") as fh:
            fh.seek(0, 2); sz = fh.tell(); fh.seek(max(0, sz - 512 * 1024))
            lines = fh.read().decode("utf-8", "replace").splitlines()
        doing_ids = set()
        try:
            with os.scandir(qroot / "진행중") as _it:
                for _e1 in _it:
                    if not _e1.is_dir():
                        continue
                    try:
                        with os.scandir(_e1.path) as _it2:
                            for _e2 in _it2:
                                _n = _e2.name
                                if not _n.endswith(".md") or ".bak" in _n:
                                    continue
                                _m = _MD_ID_RE.search(_n)
                                if _m:
                                    doing_ids.add(_m.group(1).upper())
                    except OSError:
                        continue
        except OSError:
            pass
        wait_ids = {}
        try:
            with os.scandir(qroot / "대기") as _it:
                for _e in _it:
                    _n = _e.name
                    if not _n.endswith(".md"):
                        continue
                    _m = _MD_ID_RE.search(_n)
                    if _m:
                        wait_ids[_m.group(1).upper()] = _n
        except OSError:
            pass
        cutoff = time.time() - 12 * 3600
        seen = set()
        cands = []
        for ln in lines:
            try:
                e = json.loads(ln)
            except Exception:
                continue
            txt = str(e.get("task") or "") + " " + str(e.get("summary") or "")
            if "직접 넘겼습니다" not in txt and "확정 배정" not in txt:
                continue
            try:
                ts = datetime.datetime.fromisoformat(str(e.get("ts") or "").replace("Z", "+00:00")).timestamp()
            except Exception:
                continue
            if ts < cutoff:
                continue
            m = _MD_ID_RE.search(txt)
            if not m:
                continue
            tid = m.group(1).upper()
            if tid in doing_ids or tid not in wait_ids or tid in seen:
                continue
            seen.add(tid)
            cands.append((tid, e))
        if not cands:
            return out
        _cand_ids = {t for t, _ in cands}
        done_ids = set()
        try:
            for _root, _dirs, _files in os.walk(qroot / "완료"):
                for _fn in _files:
                    if not _fn.endswith(".md"):
                        continue
                    _m = _MD_ID_RE.search(_fn)
                    if _m:
                        _t = _m.group(1).upper()
                        if _t in _cand_ids:
                            done_ids.add(_t)
                if len(done_ids) == len(_cand_ids):
                    break
        except OSError:
            pass
        for tid, e in cands:
            if tid in done_ids:
                continue
            try:
                _txt = (qroot / "대기" / wait_ids[tid]).read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            _fm = {}
            try:
                if _txt.startswith("---"):
                    _end = _txt.find("\n---", 3)
                    if _end > 0:
                        for _l in _txt[3:_end].splitlines():
                            if ":" in _l:
                                _k, _v = _l.split(":", 1)
                                _fm[_k.strip()] = _v.strip().strip('"')
            except Exception:
                pass
            if _fm.get("reaped_from") or _fm.get("returned_at") or str(_fm.get("return_count") or "0").strip() not in ("", "0"):
                continue
            if "## 완료 기록" in _txt or "- 결과:" in _txt:
                continue
            _ms = list(re.finditer(r"##\s*확정 배정\s*\(([^)]+)\)", _txt))
            if _ms:
                _tail = _txt[_ms[-1].end():]
                if any(k in _tail for k in ("회수", "반납", "대기로", "되돌", "돌려")):
                    continue
            out.append({"id": tid, "to": str(e.get("to") or ""), "file": wait_ids[tid]})
    except Exception:
        return out
    return out


def run_scan(apply: bool = False, target_dir: str = None, snapshot: dict = None) -> dict:
    if target_dir:
        return _scan_custom_dir(target_dir, apply=apply, snapshot=snapshot)
    t0 = time.monotonic()
    now_local = datetime.datetime.now()
    done_ids, done_titles = _load_done_index(snapshot)

    done_dups = []
    nested_archives = []
    prereq_unblock = []
    hold_false_positive = []
    resume_due = []
    fm_issues = []
    missing_sig = []
    intake_bypass_quarantine = []
    advisory_only_misassigned = []
    hold_ready_mismatch = []
    legacy_blocked_by_stuck = []
    broken_verify_cmd_escape = []
    missing_team_relay_memo = []
    bad_fm_prefix = []
    files_meta_missing_body_has = []
    files_meta_missing_no_body = []
    return_loop_locks = []
    same_file_conflicts = []
    six_pack_missing = []
    wait_total = 0
    wait_claimable = 0
    wait_ready_false = 0
    inprogress_targets = _collect_inprogress_targets(QROOT)
    active_items = []
    applied = {
        "archived_done_dup": 0,
        "moved_nested_archive": 0,
        "promoted_prereq": 0,
        "released_hold_false_positive": 0,
        "repaired_sig": 0,
        "released_intake_quarantine": 0,
        "fixed_bad_fm_prefix": 0,
        "filled_files_meta": 0,
        "assigned_return_loop_decision": 0,
    }

    for folder in ("대기", "보류"):
        fdir = QROOT / folder
        if not fdir.exists():
            continue
        for p in sorted(fdir.rglob("*.md")):
            if p.name.startswith(".") or ".bak" in p.name:
                continue
            rel = str(p.relative_to(QROOT))
            parts = p.relative_to(fdir).parts
            in_nested_arch = len(parts) > 1 and parts[0] in ("_아카이브", "아카이브", "_백업")
            if not in_nested_arch and _is_non_ticket_doc(p.name, parts):
                # 아카이브 접두사 폴더·영문 archive·_MANIFEST: 활성 티켓 아님.
                # 의도적으로 둔 문서라 옮기지 않고 검수에서만 뺀다(오탐 방지).
                nested_archives.append(rel)
                continue
            if in_nested_arch:
                nested_archives.append(rel)
                if apply:
                    dst = _unique_dst(QROOT / "아카이브" / "보류_정리", p.name)
                    shutil.move(str(p), str(dst))
                    _db_remove(rel)
                    applied["moved_nested_archive"] += 1
                continue

            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except OSError as e:
                print(f"[ticket_bug_scan] read error {rel}: {e}", file=sys.stderr)
                continue

            fm, _, body = _parse_fm(txt)
            tid = fm.get("id", "").strip()
            title = fm.get("title", "").strip()
            ntitle = _norm_title(title)
            # 261231 auto_disc_243faa2f6d: frontmatter title 없는 직접 파일도
            #   서명 복구·입구우회 격리 해제 대상에 넣는다(제목은 첫 머리글/파일명에서 보충).
            _repair_title = title
            if not _repair_title:
                for _ln in txt.splitlines():
                    if _ln.lstrip().startswith("#"):
                        _repair_title = _ln.lstrip("#").strip()
                        break
            if not _repair_title:
                _repair_title = p.stem

            if _has_bad_fm_prefix(txt):
                bad_fm_prefix.append(rel)
                if apply and tid and title:
                    m_pref = re.match(r"^(?:제안\s*번호\s*:[^\n]*\n|\s*\n)+(---\s*\n.*)$", txt, re.S)
                    if m_pref:
                        txt = m_pref.group(1)
                        _atomic_write_text(p, txt)
                        fm, _, body = _parse_fm(txt)
                        applied["fixed_bad_fm_prefix"] += 1

            # 1) Already completed duplicate check
            dup_reason = ""
            if tid and tid in done_ids:
                dup_reason = f"id:{tid}"
            elif ntitle and len(ntitle) >= 6 and ntitle in done_titles:
                dup_reason = f"title:{title[:40]}"
            if dup_reason:
                done_dups.append({"path": rel, "reason": dup_reason})
                if apply:
                    dst = _unique_dst(QROOT / "보류_중복정리", p.name)
                    shutil.move(str(p), str(dst))
                    _db_remove(rel)
                    applied["archived_done_dup"] += 1
                continue

            # 2) Prerequisite unblock check (보류/선행대기 or depends_on)
            prereqs = _extract_prereqs(fm, parts[0] if len(parts) > 1 else "")
            if folder == "보류" and tid and title and prereqs and all(pr in done_ids for pr in prereqs) and resume_due_now(fm.get("resume_after"), now_local):
                prereq_unblock.append({"path": rel, "id": tid, "prereqs": prereqs})
                if apply:
                    new_txt = _set_fm_field(txt, "status", "대기")
                    new_txt = _set_fm_field(new_txt, "blocked_reason", "")
                    if not fm.get("intake_sig"):
                        new_txt = _set_fm_field(new_txt, "intake_sig", "ticket_bug_scan_unblock")
                    _atomic_write_text(p, new_txt)
                    dst = _unique_dst(QROOT / "대기", p.name)
                    shutil.move(str(p), str(dst))
                    _db_remove(rel)
                    new_fm, _, _ = _parse_fm(new_txt)
                    _db_mirror(str(dst.relative_to(QROOT)), new_fm, "대기")
                    applied["promoted_prereq"] += 1
                continue

            # 2.5) 보류 오탐 자동 해방 (approved: true 또는 source: pickle_3*/auto_* 인 0원/일반 수정 티켓)
            if folder == "보류" and tid and title:
                is_approved = fm.get("approved", "").strip().lower() in ("true", "1", "yes", "on")
                src_val = fm.get("source", "").strip().lower()
                is_auto_or_p3 = src_val.startswith("pickle_3") or src_val.startswith("auto_")
                wait_human = fm.get("wait_human", "").strip().lower() in ("1", "true", "yes", "y")
                unmet_prereq = bool(prereqs and not all(pr in done_ids for pr in prereqs))
                has_hold_class = bool(re.search(r"분류:\s*결재[·\.]보류", txt))
                br_val = fm.get("blocked_reason", "").strip()
                is_paid_block = (not is_approved) and bool(re.search(r"유료\s*결제|실제\s*결제|유료\s*API|과금\s*필요", txt)) and ("0원" not in txt)
                is_real_hold_reason = any(k in br_val for k in ("3회 반납", "agy 시간 초과", "재시작 없이는 불가능", "장부 하나 전환 판단"))
                ra_cur = fm.get("resume_after", "").strip()
                ra_ok = resume_due_now(ra_cur, now_local)
                if (is_approved or is_auto_or_p3) and not wait_human and not unmet_prereq and not is_paid_block and (
                    ra_ok and (has_hold_class or not is_real_hold_reason)
                ):
                    hold_false_positive.append({"path": rel, "id": tid, "source": src_val or "approved"})
                    if apply:
                        now_str = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).isoformat(timespec="seconds")
                        new_txt = _set_fm_field(txt, "status", "대기")
                        new_txt = _set_fm_field(new_txt, "ready", "true")
                        new_txt = _set_fm_field(new_txt, "hold_reason", "")
                        new_txt = _set_fm_field(new_txt, "blocked_reason", "")
                        if not fm.get("intake_sig"):
                            new_txt = _set_fm_field(new_txt, "intake_sig", "auto_heal_hold_release")
                        new_txt = new_txt.rstrip() + f"\n- {now_str} auto_heal: 보류 오탐 자동 해방 → 대기/\n"
                        _atomic_write_text(p, new_txt)
                        dst = _unique_dst(QROOT / "대기", p.name)
                        shutil.move(str(p), str(dst))
                        _db_remove(rel)
                        new_fm, _, _ = _parse_fm(new_txt)
                        _db_mirror(str(dst.relative_to(QROOT)), new_fm, "대기")
                        applied["released_hold_false_positive"] += 1
                    continue

            # 3) Resume-after due check & hold ready=false guard
            if folder == "보류" and fm.get("ready", "").strip().lower() == "true":
                if apply:
                    txt = _set_fm_field(txt, "ready", "false")
                    _atomic_write_text(p, txt)
                    fm, _, _ = _parse_fm(txt)
                    applied["fixed_hold_ready"] = applied.get("fixed_hold_ready", 0) + 1
            ra = fm.get("resume_after", "").strip()
            if folder == "보류" and ra and resume_due_now(ra, now_local):
                resume_due.append({"path": rel, "id": tid, "resume_after": ra})

            # 4) Frontmatter required fields & intake_sig check
            missing_req = [k for k in REQUIRED_FM if not fm.get(k)]
            if missing_req and "입구우회" not in rel:
                fm_issues.append({"path": rel, "missing": missing_req})

            has_sig = bool(fm.get("intake_sig") or fm.get("source") or "queue_board: 티켓 생성" in txt)
            if not has_sig:
                missing_sig.append(rel)
                if apply and tid:
                    new_txt = _set_fm_field(txt, "intake_sig", "ticket_bug_scan_repaired")
                    new_txt = _r005_fix_text(new_txt, tid, _repair_title)
                    _atomic_write_text(p, new_txt)
                    txt = new_txt
                    applied["repaired_sig"] += 1
                    has_sig = True

            # 2026-12-26 kr2_1: 입구우회 격리 해제 길 — 서명이 생겼으면 격리를 푼다.
            # 격리(ready=false+blocked_reason)를 붙이는 곳(zr_queue r80)만 있고 떼는 곳이 없어
            # 서명 없는 직접 파일이 영구히 못 잡히는 상태로 남았다(대기 7건 실측).
            # 서명을 repair 한 뒤(has_sig) 격리 사유가 남아 있으면 ready=true 로 되돌린다.
            _br_q = str(fm.get("blocked_reason") or "")
            if (os.environ.get("INTAKE_QUARANTINE_RELEASE_V1", "1") != "0"
                    and _br_q.startswith("입구우회 격리") and has_sig
                    and str(fm.get("ready") or "").strip().lower() == "false"):
                intake_bypass_quarantine.append(rel)
                if apply and tid:
                    new_txt = _set_fm_field(txt, "ready", "true")
                    new_txt = _set_fm_field(new_txt, "blocked_reason", "")
                    new_txt = new_txt.rstrip() + f"\n- {now_local:%Y-%m-%d %H:%M} ticket_bug_scan: 서명 확인 → 입구우회 격리 해제(ready=true)\n"
                    _atomic_write_text(p, new_txt)
                    _db_mirror(rel, _parse_fm(new_txt)[0], "대기")
                    applied["released_intake_quarantine"] = applied.get("released_intake_quarantine", 0) + 1
            elif "입구우회" in rel:
                intake_bypass_quarantine.append(rel)

            owner = (fm.get("owner") or fm.get("assignee") or "").strip().lower()
            if owner in ("gemini_agent", "gemini_web"):
                advisory_only_misassigned.append({"path": rel, "owner": owner})

            if folder == "보류" and fm.get("ready", "").strip().lower() == "true":
                hold_ready_mismatch.append(rel)

            if fm.get("blocked_by", "").strip():
                legacy_blocked_by_stuck.append({"path": rel, "blocked_by": fm.get("blocked_by", "").strip()})

            vcmd = fm.get("verify_cmd", "")
            if vcmd and (vcmd.count('"') % 2 == 1 or vcmd.count("'") % 2 == 1 or '\\"' in vcmd or "\\'" in vcmd):
                broken_verify_cmd_escape.append({"path": rel, "verify_cmd": vcmd[:80]})

            if (fm.get("relay_from") or fm.get("handoff") or "인수인계" in txt) and "## 팀 릴레이 메모" not in txt:
                missing_team_relay_memo.append(rel)

            if folder == "대기":
                wait_total += 1
                tf_val = (fm.get("target_file") or fm.get("files") or "").strip()
                if (not tf_val or tf_val.lower() in ("none", "없음", "-", "n/a")) and not _is_nonwrite(fm):
                    body_tf = _extract_body_target_file(body)
                    if body_tf:
                        files_meta_missing_body_has.append({"path": rel, "extracted": body_tf})
                        if apply and tid and title:
                            new_txt = _set_fm_field(txt, "target_file", body_tf)
                            _atomic_write_text(p, new_txt)
                            txt = new_txt
                            fm, _, body = _parse_fm(txt)
                            _db_mirror(rel, fm, "대기")
                            applied["filled_files_meta"] += 1
                            tf_val = body_tf
                    else:
                        files_meta_missing_no_body.append(rel)
                        # 261230-240: 대상·nonwrite 없는 ready=true 는 거짓 준비 표시.
                        # apply 때 ready=false + 해제조건 사유로 바로잡아 선점 불가
                        # 상태를 정본에 정직하게 남긴다(삭제·게이트 완화 없음).
                        if apply and tid and title and _no_target_ready_demote(fm):
                            new_txt = _set_fm_field(txt, "ready", "false")
                            if not str(fm.get("blocked_reason") or "").strip():
                                new_txt = _set_fm_field(
                                    new_txt, "blocked_reason",
                                    "대상 파일 미지정(R-05): target_file/files 실재 파일 지정 또는 조사 전용 nonwrite:true 후 ready=true")
                            _atomic_write_text(p, new_txt)
                            txt = new_txt
                            fm, _, body = _parse_fm(txt)
                            _db_mirror(rel, fm, "대기")
                            applied["demoted_no_target_ready"] = applied.get("demoted_no_target_ready", 0) + 1

                # 2026-12-27 keyring_2 (제안 896 승인): 회수 뒤 SIX_PACK_MISSING 로 재선점이 막히는 것 —
                # 여섯 칸 중 티켓에 이미 있는 사실로 채울 수 있는 칸만 자동 보충한다(게이트 면제 아님).
                if os.environ.get("SIX_PACK_AUTOFILL_V1", "1") != "0":
                    try:
                        import queue_board as _qb6  # qb_split_claim mix-in 전역(_ticket_files 등) 주입
                        from zr_modules import qb_split_claim as _qsc6
                        if (str(fm.get("stage") or "").strip() in ("검수", "선작업")
                                or _qsc6._is_readonly(fm) or _qsc6.is_prework_meta(fm)):
                            _miss6 = []  # 게이트가 이 티켓엔 여섯 칸을 요구하지 않는다
                        else:
                            _miss6 = _qsc6._missing_six_pack(fm, body)
                    except Exception:
                        _miss6 = []
                    if _miss6:
                        six_pack_missing.append({"path": rel, "id": tid, "missing": _miss6})
                        if apply and tid and title:
                            _fill6 = _six_pack_fill_values(fm, body, _miss6)
                            if _fill6:
                                add6 = "\n## 여섯 칸 자동 보충 (ticket_bug_scan · 제안 896)\n" + "".join(
                                    "- %s: %s\n" % (k, v) for k, v in _fill6.items())
                                new_txt = txt.rstrip() + "\n" + add6
                                _atomic_write_text(p, new_txt)
                                txt = new_txt
                                fm, _, body = _parse_fm(txt)
                                _db_mirror(rel, fm, "대기")
                                applied["filled_six_pack"] = applied.get("filled_six_pack", 0) + 1
                                six_pack_missing[-1]["filled"] = list(_fill6.keys())
                                six_pack_missing[-1]["left"] = _qsc6._missing_six_pack(fm, body)

                rc_raw = fm.get("return_count", "0").strip()
                rc_num = int(rc_raw) if rc_raw.isdigit() else 0
                ow_val = (fm.get("owner") or fm.get("assignee") or "").strip().lower()
                is_rll = rc_num >= 3 and ow_val in ("", "any", "none") and not (fm.get("quarantine_released") or fm.get("hq_released_at") or "").strip()
                if is_rll:
                    return_loop_locks.append({"path": rel, "id": tid, "return_count": rc_num})
                    if apply and fm.get("decision_owner", "").strip() != "총괄팀":
                        new_txt = _set_fm_field(txt, "decision_owner", "총괄팀")
                        _atomic_write_text(p, new_txt)
                        txt = new_txt
                        fm, _, body = _parse_fm(txt)
                        _db_mirror(rel, fm, "대기")
                        applied["assigned_return_loop_decision"] += 1

                is_same_file = False
                if tf_val and tf_val.lower() not in ("none", "없음", "-", "n/a", "auto"):
                    for part in [x.strip() for x in re.split(r"[,;\s]+", tf_val) if x.strip()]:
                        if part in inprogress_targets or pathlib.Path(part).name in inprogress_targets:
                            is_same_file = True
                            same_file_conflicts.append({"path": rel, "target_file": part})
                            break

                is_ready_false = fm.get("ready", "").strip().lower() == "false"
                if is_ready_false:
                    wait_ready_false += 1
                _tf_now = (fm.get("target_file") or fm.get("files") or "").strip()
                _no_target = (not _tf_now or _tf_now.lower() in ("none", "없음", "-", "n/a")) and not _is_nonwrite(fm)
                if not is_ready_false and not _has_bad_fm_prefix(txt) and not is_rll and not is_same_file and not _no_target:
                    wait_claimable += 1

            active_items.append({
                "path": rel,
                "id": tid,
                "title": title,
                "tokens": _title_tokens(title),
                "target_file": fm.get("target_file", "").strip(),
            })

    # 5) Same target_file & similar title merge candidates
    by_target = collections.defaultdict(list)
    for item in active_items:
        tf = item["target_file"]
        if tf and tf.lower() not in ("none", "없음", "-", "n/a"):
            for part in [x.strip() for x in tf.split(",") if x.strip()]:
                by_target[part].append(item["path"])
    target_dups = [{"target_file": k, "paths": v} for k, v in by_target.items() if len(v) > 1]

    similar_titles = []
    n = len(active_items)
    for i in range(n):
        ti = active_items[i]["tokens"]
        if len(ti) < 3:
            continue
        for j in range(i + 1, n):
            tj = active_items[j]["tokens"]
            if len(tj) < 3:
                continue
            inter = len(ti & tj)
            union = len(ti | tj)
            if union and (inter / union) >= 0.75:
                similar_titles.append({
                    "a": active_items[i]["path"],
                    "b": active_items[j]["path"],
                    "jaccard": round(inter / union, 2),
                })

    # 5.5) Folder(정본) vs queue.db(조회 거울) mirror drift check (MIRROR_DRIFT_CHECK_V1=0 to disable)
    mirror_drift = []
    if os.environ.get("MIRROR_DRIFT_CHECK_V1", "1") != "0" and DB_PATH.exists() and DB_PATH.stat().st_size > 0:
        try:
            fs_map = {}
            skip_set = set(SKIP_SUBDIRS)
            for _fld in ("대기", "진행중", "보류"):
                _sub = QROOT / _fld
                if not _sub.exists():
                    continue
                for _root, _dirs, _files in os.walk(_sub):
                    _dirs[:] = [d for d in _dirs if not _is_archive_part(d) and not d.startswith(".")]
                    for _fn in _files:
                        if _fn.endswith(".md") and ".bak" not in _fn and not _fn.startswith(".") and not (_fn.startswith("_MANIFEST") and os.environ.get(_ARCHIVE_SKIP_ENV, "1").strip() != "0"):
                            _rel = str((pathlib.Path(_root) / _fn).relative_to(QROOT))
                            fs_map[_rel] = _fld
            _con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=3)
            try:
                db_map = {
                    str(r[0]): str(r[1])
                    for r in _con.execute("SELECT filename, status FROM tickets WHERE status IN ('대기','진행중','보류')")
                }
            finally:
                _con.close()
            for _rel in sorted(set(fs_map) - set(db_map)):
                mirror_drift.append({"path": _rel, "fs": fs_map[_rel], "db": "missing"})
            for _rel in sorted(set(db_map) - set(fs_map)):
                mirror_drift.append({"path": _rel, "fs": "missing", "db": db_map[_rel]})
            for _rel in sorted(set(fs_map) & set(db_map)):
                if fs_map[_rel] != db_map[_rel]:
                    mirror_drift.append({"path": _rel, "fs": fs_map[_rel], "db": db_map[_rel]})
        except Exception as e:
            print(f"[ticket_bug_scan] mirror_drift warn: {e}", file=sys.stderr)

    _nas_extra = {}
    if _tbs_fast_io_on():
        # 261228 TBS_FAST_IO_V1: NAS 읽기 2종을 병렬 실행 + 예산(기본 8초) 초과 시 그 항목만 빈 목록으로 마감.
        #   정상 시 결과는 종전과 동일. 초과 시에만 nas_check_timeout 키를 덧붙여 20초 강제종료(rc=-1)를 막는다.
        import threading as _threading
        _nas_out, _nas_err = {}, {}

        def _nas_worker(key, fn):
            try:
                _nas_out[key] = fn()
            except Exception as _e:  # noqa: BLE001
                _nas_err[key] = "%s: %s" % (type(_e).__name__, str(_e)[:120])

        try:
            _budget = float(os.environ.get(_TBS_NAS_DEADLINE_ENV, "8"))
        except ValueError:
            _budget = 8.0
        # 전체 예산은 run_scan 시작(t0) 기준 — 앞 단계가 느렸으면 남은 시간만 NAS 에 쓴다(20초 강제종료 방지).
        _deadline = t0 + max(0.5, _budget)
        _th1 = _threading.Thread(target=_nas_worker, args=("rule_copy_drift", _scan_rule_copy_drift), daemon=True)
        _th2 = _threading.Thread(target=_nas_worker, args=("handoff_missing", lambda: _scan_handoff_missing(QROOT)), daemon=True)
        _th1.start()
        _th2.start()
        _th1.join(max(0.0, _deadline - time.monotonic()))
        _th2.join(max(0.0, _deadline - time.monotonic()))
        rule_copy_drift = _nas_out.get("rule_copy_drift", [])
        handoff_missing = _nas_out.get("handoff_missing", [])
        _pending = [k for k in ("rule_copy_drift", "handoff_missing") if k not in _nas_out and k not in _nas_err]
        if _pending:
            _nas_extra["nas_check_timeout"] = _pending
        if _nas_err:
            _nas_extra["nas_check_error"] = _nas_err
            for _k, _v in _nas_err.items():
                print(f"[ticket_bug_scan] nas check error {_k}: {_v}", file=sys.stderr)
    else:
        rule_copy_drift = _scan_rule_copy_drift()

        handoff_missing = _scan_handoff_missing(QROOT)

    elapsed_ms = int((time.monotonic() - t0) * 1000)
    _res = {
        **_nas_extra,
        "ok": True,
        "apply": apply,
        "elapsed_ms": elapsed_ms,
        "scanned_active": len(active_items),
        "counts": {
            "done_dup": len(done_dups),
            "nested_archive": len(nested_archives),
            "prereq_unblock": len(prereq_unblock),
            "hold_false_positive": len(hold_false_positive),
            "resume_due": len(resume_due),
            "fm_issues": len(fm_issues),
            "missing_intake_sig": len(missing_sig),
            "intake_bypass_quarantine": len(intake_bypass_quarantine),
            "advisory_only_misassigned": len(advisory_only_misassigned),
            "hold_ready_mismatch": len(hold_ready_mismatch),
            "legacy_blocked_by_stuck": len(legacy_blocked_by_stuck),
            "broken_verify_cmd_escape": len(broken_verify_cmd_escape),
            "missing_team_relay_memo": len(missing_team_relay_memo),
            "target_file_dups": len(target_dups),
            "similar_title_dups": len(similar_titles),
            "mirror_drift": len(mirror_drift),
            "rule_copy_drift": len(rule_copy_drift),
            "bad_fm_prefix": len(bad_fm_prefix),
            "files_meta_missing_body_has": len(files_meta_missing_body_has),
            "files_meta_missing_no_body": len(files_meta_missing_no_body),
            "return_loop_lock": len(return_loop_locks),
            "same_file_conflict": len(same_file_conflicts),
            "six_pack_missing": len(six_pack_missing),
            "handoff_missing_file": len(handoff_missing),
        },
        "wait_claim_summary": {
            "wait_total": wait_total,
            "wait_claimable": wait_claimable,
            "wait_unclaimable": max(0, wait_total - wait_claimable),
            "ready_false": wait_ready_false,
            "bad_fm_prefix": len(bad_fm_prefix),
            "files_meta_missing_body_has": len(files_meta_missing_body_has),
            "files_meta_missing_no_body": len(files_meta_missing_no_body),
            "same_file_conflict": len(same_file_conflicts),
            "return_loop_lock": len(return_loop_locks),
        },
        "applied": applied,
        "samples": {
            "done_dup": done_dups[:10],
            "nested_archive": nested_archives[:10],
            "prereq_unblock": prereq_unblock[:10],
            "hold_false_positive": hold_false_positive[:10],
            "resume_due": resume_due[:10],
            "fm_issues": fm_issues[:10],
            "missing_intake_sig": missing_sig[:10],
            "intake_bypass_quarantine": intake_bypass_quarantine[:10],
            "advisory_only_misassigned": advisory_only_misassigned[:10],
            "hold_ready_mismatch": hold_ready_mismatch[:10],
            "legacy_blocked_by_stuck": legacy_blocked_by_stuck[:10],
            "broken_verify_cmd_escape": broken_verify_cmd_escape[:10],
            "missing_team_relay_memo": missing_team_relay_memo[:10],
            "target_file_dups": target_dups[:10],
            "similar_title_dups": similar_titles[:10],
            "mirror_drift": mirror_drift[:10],
            "rule_copy_drift": rule_copy_drift[:10],
            "bad_fm_prefix": bad_fm_prefix[:10],
            "files_meta_missing_body_has": files_meta_missing_body_has[:10],
            "files_meta_missing_no_body": files_meta_missing_no_body[:10],
            "return_loop_lock": return_loop_locks[:10],
            "same_file_conflict": same_file_conflicts[:10],
            "six_pack_missing": six_pack_missing[:10],
            "handoff_missing_file": handoff_missing[:10],
        },
    }
    _res["ok"] = _honest_ok(_res.get("counts"))
    return _res


def _default_rule_groups() -> list[dict]:
    share = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
    return [
        {
            "group": "BOOT",
            "canonical": share / "BOOT.md",
            "copies": [H / "local_rules/BOOT.md", share / "00_README_에이전트_필독.md"],
        },
        {
            "group": "CORE",
            "canonical": H / "CORE.md",
            "copies": [
                H / "local_rules/핵심규칙_한장.md",
                H / "local_rules/references/핵심규칙_상세.md",
                share / "규칙_한장_정본.md",
            ],
        },
        {
            "group": "공용스킬",
            "canonical": share / "00_공용스킬_통합.md",
            "copies": [share / "스킬/README.md"],
        },
        {
            "group": "총괄",
            "canonical": share / "규칙_총괄팀.md",
            "copies": [],
        },
        {
            "group": "실행",
            "canonical": share / "실행팀_필독지시문_2026-12-23.md",
            "copies": [share / "2026-12-20_실행팀_속도규칙.md"],
        },
    ]


def _scan_rule_copy_drift(
    rule_groups: list[dict] = None,
    now_date: datetime.date = None,
    share_root: pathlib.Path = None,
) -> list[dict]:
    """0-token detector for expired/conflicting rule copies across BOOT/CORE/skills/HQ/exec docs."""
    if os.environ.get("RULE_COPY_DRIFT_V1", "1") == "0":
        return []
    groups = rule_groups if rule_groups is not None else _default_rule_groups()
    today_d = now_date or datetime.date.today()
    sroot = share_root or pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
    findings = []

    # 261228 TBS_FAST_IO_V1: NAS 문서 읽기(파일당 5~80ms)를 먼저 병렬로 모아 왕복 지연을 겹친다.
    #   판정 규칙·출력 순서·내용은 종전과 동일(롤백 TBS_FAST_IO_V1=0).
    _fast = _tbs_fast_io_on()
    _pre = {}

    if _fast:
        import threading as _threading
        _paths = []
        for _grp in groups:
            for _c in [_grp.get("canonical")] + list(_grp.get("copies", []) or []):
                _pp = pathlib.Path(_c)
                if _pp not in _paths:
                    _paths.append(_pp)

        def _prefetch_one(fp):
            try:
                with open(fp, "rb") as _fh:
                    _b = _fh.read()
                    _st = os.fstat(_fh.fileno())
                _pre[fp] = ("ok", _b.decode("utf-8", "ignore"), _st.st_size, _st.st_mtime)
            except FileNotFoundError:
                _pre[fp] = ("missing", "", 0, 0.0)
            except OSError as _e:
                _pre[fp] = ("err", str(_e)[:40], 0, 0.0)

        _ths = [_threading.Thread(target=_prefetch_one, args=(_pp,), daemon=True) for _pp in _paths]
        for _t in _ths:
            _t.start()
        for _t in _ths:
            _t.join(30.0)  # 한 파일이 NAS에서 멈춰도 무한대기 금지(30초 상한; 전체 예산은 run_scan 쪽)

    def _doc_info(fp: pathlib.Path) -> tuple[str, int, datetime.date]:
        if _fast:
            _st, _txt, _size, _mtime = _pre.get(fp, ("missing", "", 0, 0.0))
            if _st == "missing":
                raise FileNotFoundError(str(fp))
            if _st == "err":
                raise OSError(_txt)
            txt = _txt
        else:
            txt = fp.read_text(encoding="utf-8", errors="ignore")
            st = fp.stat()
            _size, _mtime = st.st_size, st.st_mtime
        dates = []
        for m in _DOC_DATE_RE.finditer(txt):
            try:
                dates.append(datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3))))
            except ValueError:
                pass
        doc_d = max(dates) if dates else datetime.date.fromtimestamp(_mtime)
        return txt, _size, doc_d

    def _is_stub(txt: str, size: int, canon_name: str) -> bool:
        has_ref = (canon_name in txt) or any(
            k in txt for k in ("단일 정본", "정본 링크", "상세본:", "참고 링크", "상호참조")
        )
        return has_ref and size <= 2048

    def _exists(fp: pathlib.Path) -> bool:
        if _fast:
            return _pre.get(fp, ("missing",))[0] != "missing"
        return fp.exists()

    ref_pat = re.compile(r"(?:공유|local_rules)/([A-Za-z0-9가-힣_.-]+\.md)|구조_현행_\d{4}-\d{2}-\d{2}\.md")
    for grp in groups:
        gname = grp["group"]
        canon = pathlib.Path(grp["canonical"])
        if not _exists(canon):
            findings.append({"group": gname, "kind": "missing_canonical", "path": str(canon)})
            continue
        try:
            c_txt, _, c_date = _doc_info(canon)
        except OSError as e:
            findings.append({"group": gname, "kind": "read_error", "path": str(canon), "err": str(e)[:40]})
            continue

        for m in ref_pat.finditer(c_txt):
            rel_ref = m.group(0)
            target = (H / rel_ref) if rel_ref.startswith("local_rules/") else (
                (sroot / rel_ref[len("공유/"):]) if rel_ref.startswith("공유/") else (sroot / rel_ref)
            )
            if not target.exists():
                findings.append({"group": gname, "kind": "broken_rule_link", "path": str(canon), "target": rel_ref})

        for cp in grp.get("copies", []):
            cp_path = pathlib.Path(cp)
            if not _exists(cp_path):
                continue
            try:
                txt, size, d_date = _doc_info(cp_path)
            except OSError as e:
                findings.append({"group": gname, "kind": "read_error", "path": str(cp_path), "err": str(e)[:40]})
                continue

            is_stub = _is_stub(txt, size, canon.name)
            if not is_stub:
                findings.append({
                    "group": gname,
                    "kind": "unlinked_copy",
                    "path": str(cp_path),
                    "canonical": str(canon),
                    "size": size,
                })
            if not is_stub and (d_date < c_date or (today_d - d_date).days > 7):
                findings.append({
                    "group": gname,
                    "kind": "expired_or_date_conflict",
                    "path": str(cp_path),
                    "doc_date": d_date.isoformat(),
                    "canon_date": c_date.isoformat(),
                })
            for m in ref_pat.finditer(txt):
                rel_ref = m.group(0)
                target = (H / rel_ref) if rel_ref.startswith("local_rules/") else (
                    (sroot / rel_ref[len("공유/"):]) if rel_ref.startswith("공유/") else (sroot / rel_ref)
                )
                if not target.exists():
                    findings.append({"group": gname, "kind": "broken_rule_link", "path": str(cp_path), "target": rel_ref})

    return findings


def canary_selftest() -> dict:
    """Synthetic broken-case & clean-stub verification for rule_copy_drift (0-token, isolated)."""
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td)
        share = root / "share"
        share.mkdir()
        canon = share / "CORE.md"
        canon.write_text("# CORE 정본 (2026-12-26)\n- delete=0\n", encoding="utf-8")
        # Broken case 1: unlinked old copy + expired date + broken link
        bad_copy = share / "OLD_CORE.md"
        bad_copy.write_text(
            "# 옛 규칙 (2026-12-10)\n- delete=0\n- 참고: 공유/없는문서_2026-12-10.md\n" + ("x" * 2200),
            encoding="utf-8",
        )
        # Clean case: lightweight stub pointing to CORE.md
        good_stub = share / "STUB_CORE.md"
        good_stub.write_text("# CORE 안내\n단일 정본: CORE.md\n", encoding="utf-8")

        bad_groups = [{"group": "CORE", "canonical": canon, "copies": [bad_copy]}]
        good_groups = [{"group": "CORE", "canonical": canon, "copies": [good_stub]}]

        bad_hits = _scan_rule_copy_drift(bad_groups, now_date=datetime.date(2026, 12, 26), share_root=share)
        good_hits = _scan_rule_copy_drift(good_groups, now_date=datetime.date(2026, 12, 26), share_root=share)
        kinds = {h["kind"] for h in bad_hits}
        assert {"unlinked_copy", "expired_or_date_conflict", "broken_rule_link"} <= kinds, f"CANARY_FAIL:{bad_hits}"
        assert good_hits == [], f"CLEAN_STUB_FALSE_POSITIVE:{good_hits}"

        # Synthetic 3-state check (정상 / 막힘 / 낡음) for wait-claim reasons
        qroot = root / "q"
        for sub in ("대기", "진행중", "보류"):
            (qroot / sub).mkdir(parents=True)
        (qroot / "진행중" / "IP-1.md").write_text(
            "---\nid: IP-1\ntitle: inprog\nstatus: 진행중\ntarget_file: busy.py\n---\n",
            encoding="utf-8",
        )
        ip_targets = _collect_inprogress_targets(qroot)
        assert "busy.py" in ip_targets, f"IP_TARGET_FAIL:{ip_targets}"

        # 1) 정상: valid frontmatter, not in ip_targets
        normal_txt = "---\nid: N-1\ntitle: normal\nstatus: 대기\ntarget_file: free.py\n---\n"
        # 2) 막힘: same_file_conflict + return_loop_lock + ready=false
        blocked_txt = "---\nid: B-1\ntitle: blocked\nstatus: 대기\ntarget_file: busy.py\nreturn_count: 3\nowner: any\nready: false\n---\n"
        # 3) 낡음: leading '제안 번호:' before '---' + missing target_file in fm (present in body)
        stale_txt = "제안 번호: 852\n---\nid: S-1\ntitle: stale\nstatus: 대기\n---\n- 대상 파일: recovered.py\n"

        assert not _has_bad_fm_prefix(normal_txt)
        assert _has_bad_fm_prefix(stale_txt)
        stale_fm, _, stale_body = _parse_fm(stale_txt)
        assert stale_fm.get("id") == "S-1", f"PARSE_FM_FAIL:{stale_fm}"
        assert _extract_body_target_file(stale_body) == "recovered.py"
        # 261228 C2-PREFLIGHT-ON-SLOT2: 자리표시 경로(미지정/코드팩)는 target_file 자동보충 거절(skip)
        assert _extract_body_target_file("\n- 대상 파일: 미지정/코드팩 검수후보 (manifest 경로 없음)\n") == ""
        assert _extract_body_target_file("\nfiles: 미확인/foo.py\ntarget: tbd\n") == ""
        assert _extract_body_target_file("\n- 대상 파일: `미정/코드팩.zip`\n") == ""
        # 261230-240: 진행 기록 뒤 여섯 칸/작업팩 절의 명시 대상 파일 추출, 자리표시 거절, nonwrite 판정
        assert _extract_body_target_file("## 진행 기록\n- x\n\n## 여섯 칸 자동 보충 (ticket_bug_scan · 제안 896)\n- 대상 파일: tail_six.py\n") == "tail_six.py"
        assert _extract_body_target_file("## 진행 기록\n- x\n\n## 작업팩\n- 대상 파일: ~/.hermes/scripts/tail_pack.py\n") == "~/.hermes/scripts/tail_pack.py"
        assert _extract_body_target_file("## 진행 기록\n- x\n\n## 작업팩\n- 대상 파일: 티켓 머리말에서 하나만 지정\n") == ""
        assert _is_nonwrite({"nonwrite": "true"}) and not _is_nonwrite({"nonwrite": "false"})
        # 261230-240: 대상 없는 ready=true 만 강등, 좋은 입력 3종은 통과
        assert _no_target_ready_demote({"ready": "true"})
        assert not _no_target_ready_demote({"ready": "true", "target_file": "x.py"})
        assert not _no_target_ready_demote({"ready": "true", "nonwrite": "true"})
        assert not _no_target_ready_demote({"ready": "false"})
        blocked_fm, _, _ = _parse_fm(blocked_txt)
        assert blocked_fm.get("target_file") in ip_targets
        # 261230-244: 아카이브 오인 방지 — 나쁜 입력(아카이브 문서)은 제외,
        # 좋은 입력(일반 폴더·아카이브개선 프로젝트 폴더)은 계속 검수 대상.
        assert _is_archive_part("_아카이브_기반영중복_261228")
        assert _is_archive_part("archive") and _is_archive_part("_archive_20261216")
        assert not _is_archive_part("아카이브개선") and not _is_archive_part("대기")
        assert _is_non_ticket_doc("_MANIFEST_feelM_261228.md", ("_아카이브_기반영중복_261228", "_MANIFEST_feelM_261228.md"))
        assert _is_non_ticket_doc("auto_QA-1.md", ("archive", "dup", "auto_QA-1.md"))
        assert not _is_non_ticket_doc("261230-1_정상티켓.md", ("261230-1_정상티켓.md",))

        return {"ok": True, "bad_detected": len(bad_hits), "good_detected": len(good_hits), "kinds": sorted(kinds), "wait_claim_states": 3}


def main() -> int:
    args = sys.argv[1:]
    if "--selftest" in args:
        sres = canary_selftest()
        print(f"TICKET_BUG_SCAN_SELFTEST ok={sres['ok']} bad_detected={sres['bad_detected']} good_detected={sres['good_detected']} kinds={sres['kinds']}")
        return 0
    as_json = "--json" in args
    apply = "--apply" in args
    target_dir = None
    for i, a in enumerate(args):
        if a == "--dir" and i + 1 < len(args):
            target_dir = args[i + 1]
        elif a.startswith("--dir="):
            target_dir = a.split("=", 1)[1]
    res = run_scan(apply=apply, target_dir=target_dir)
    if as_json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        c = res.get("counts", {})
        print(f"TICKET_BUG_SCAN ok={res.get('ok')} apply={apply} dir={target_dir or 'default'} elapsed={res.get('elapsed_ms', 0)}ms active={res.get('scanned_active', 0)}")
        for k, v in c.items():
            print(f"  [{k}] {v}")
        wcs = res.get("wait_claim_summary")
        if wcs:
            print(
                f"  [wait_claim_summary] total={wcs['wait_total']} claimable={wcs['wait_claimable']} "
                f"unclaimable={wcs['wait_unclaimable']} (ready_false={wcs['ready_false']}, "
                f"files_meta_body={wcs['files_meta_missing_body_has']}, files_meta_none={wcs['files_meta_missing_no_body']}, "
                f"bad_fm_prefix={wcs['bad_fm_prefix']}, same_file={wcs['same_file_conflict']}, "
                f"return_loop_lock={wcs['return_loop_lock']})"
            )
        if apply:
            print(f"  applied={res.get('applied')}")
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
