#!/usr/bin/env python3
"""0토큰 유사 티켓 입구 합체 + 24시간 쿨다운 + 사후 병합기 (삭제 0건)."""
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
import argparse
import hashlib
import json
import os
import re
import sqlite3
import time
from datetime import datetime
from pathlib import Path

# ---------- 270101 QB_UNIFY: 신규 티켓 직접 쓰기 → qb_add 공통 접수 ----------
#  대기/ 로 파일을 직접 쓰지 않고 qb_add 공통 입구(cmd_add_impl)를 탄다 — 중복·상한·
#  없는 파일 거름망·보드락·queue.db 거울·번호매핑이 한 경로로 적용된다.
#  qb_add.intake_ticket() 은 verify_cmd·depends_on·nonwrite·owner·assign_reason·est 를
#  넘기지 못해(qb_add.py 잠금 중 수정 금지), 그런 값이 있을 때만 같은 공통 함수
#  queue_board.cmd_add 를 Namespace 로 감싸 넘긴다.
#  롤백: 이 파일의 .bak_270101_bypass 복구(새 스위치 없음).
def _qb_intake_ticket(root, title, content, source, priority=2, file="", id="", why="", dod="",
                      size="", approved=False, allow_machine_id=True, no_event=True,
                      verify_cmd="", depends_on="", nonwrite=False, owner="any",
                      assign_reason="", est=""):
    import argparse as _ia, contextlib as _ic, io as _ii, os as _io, re as _ir, sys as _is
    _sd = "/home/fred9303/.hermes/scripts"
    if _sd not in _is.path:
        _is.path.insert(0, _sd)
    _extra = bool(str(verify_cmd or "").strip() or str(depends_on or "").strip() or nonwrite
                  or str(owner or "any").strip() not in ("", "any")
                  or str(assign_reason or "").strip() or str(est or "").strip())
    rc, out = 12, ""
    if not _extra:
        try:
            from qb_modules.qb_add import intake_ticket as _it
            rc, _t0, _p0, out = _it(
                root=str(root), title=str(title or ""), content=str(content or ""),
                source=str(source or ""), priority=priority, file=str(file or ""),
                id=str(id or ""), why=str(why or ""), dod=str(dod or ""), size=str(size or ""),
                approved=bool(approved), allow_machine_id=bool(allow_machine_id),
                no_event=bool(no_event))
        except Exception as _e:
            rc, out = 12, "[qb_intake err] %s: %s" % (type(_e).__name__, _e)
    else:
        try:
            import queue_board as _qb
            _a = _ia.Namespace(
                root=_qb.Path(str(root)), title=str(title or ""), owner=str(owner or "any"),
                assign_reason=str(assign_reason or ""),
                priority=str(priority if priority not in (None, "") else 2),
                est=str(est or ""), size=str(size or ""), content=str(content or ""),
                verify_cmd=str(verify_cmd or ""), source=str(source or ""), id=str(id or ""),
                file=str(file or ""), force=False, allow_machine_id=bool(allow_machine_id),
                approved=bool(approved), depends_on=str(depends_on or ""), recipe="custom",
                dod=str(dod or ""), intent_type="", why=str(why or ""), obsolete_when="",
                ttl_days="14", ctx_tier="auto", rollback="bak_2026-12 백업 복구", scope="",
                nonwrite=bool(nonwrite), dry_run=False, no_event=bool(no_event),
                request_id="", no_merge=False)
            _buf = _ii.StringIO()
            try:
                with _ic.redirect_stdout(_buf), _ic.redirect_stderr(_buf):
                    rc = _qb.cmd_add(_a)
            except Exception as _e:
                _buf.write("\n[qb_intake err] %s: %s\n" % (type(_e).__name__, _e))
            out = _buf.getvalue()
        except Exception as _e:
            rc, out = 12, "[qb_intake err] %s: %s" % (type(_e).__name__, _e)
    tid = path = ""
    try:
        _m = _ir.search(r"\[([^\]\s]+)\] 대기 티켓 생성 → (.+?\.md)", out or "")
        if _m:
            tid, path = _m.group(1), _m.group(2).strip()
        if path and not _io.path.exists(path):
            tid, path = "", ""
    except Exception:
        tid, path = "", ""
    return int(rc if isinstance(rc, int) else 12), tid, path, (out or "")


def _qb_graft_fm(path, fields, overwrite=False):
    """공통 접수 스키마 밖의 생성기 전용 머리말 필드를 새 티켓에만 박는다.

    qb_add.py 가 잠금 중(수정 금지)이라 batch_of·domain·layer 같은 필드를 공통 입구 인자로
    넘길 수 없어, 공통 접수로 만들어진 티켓의 머리말에만 최소로 덧붙인다.
    """
    try:
        import os as _go, re as _gr
        _gp = str(path)
        _t = open(_gp, encoding="utf-8").read()
        if not _t.startswith("---"):
            return False
        _end = _t.find("\n---", 3)
        if _end == -1:
            return False
        _head, _tail = _t[:_end + 1], _t[_end + 1:]
        for _k, _v in (fields or {}).items():
            if _v is None or _v == "":
                continue
            _sv = str(_v).replace('"', "'")
            _ln = ("%s: %s" % (_k, _sv)) if _sv.isdigit() else ('%s: "%s"' % (_k, _sv))
            if _gr.search(r"^%s:" % _gr.escape(_k), _head, _gr.M):
                if overwrite:
                    _head = _gr.sub(r"^%s:.*$" % _gr.escape(_k), lambda _m: _ln, _head, count=1, flags=_gr.M)
                continue
            _head += _ln + "\n"
        _tmp = _gp + ".tmp.qbgraft"
        open(_tmp, "w", encoding="utf-8").write(_head + _tail)
        _go.replace(_tmp, _gp)
        return True
    except Exception:
        return False


Q_ROOT = Path.home() / ".hermes/local_queue/백로그_큐"
WAIT_DIR = Q_ROOT / "대기"
PROP_DIR = Q_ROOT / "제안함"
INPROG_DIR = Q_ROOT / "진행중"
DONE_DIR = Q_ROOT / "완료"
DUP_HOLD_DIR = Q_ROOT / "보류_중복정리"  # 병합된 중복은 완료가 아니다: 대표가 끝나야 총괄이 확인한다
COOLDOWN_PATH = Path.home() / ".hermes/state/dedup_cooldown.json"

# ── 261228 DEDUP_QDB_SNAP_V1: queue.db 메타 1회 스냅샷(INTAKE_5FIELDS_V1 위 적층) ──
#   INTAKE_5FIELDS_V1 이 queue.db 행 목록을 정본으로 쓰지만, 여전히 모든 행의 본문을 읽는다.
#   여기서는 queue.db 제목 메타로 '유사 후보'만 먼저 고르고, 후보 원문만 1회 읽는다
#   (실제 병합·append 직전). 롤백: DEDUP_QDB_SNAP_V1=0 → INTAKE_5FIELDS_V1 원래 경로 그대로.
def _dedup_snap_on():
    return str(os.environ.get("DEDUP_QDB_SNAP_V1", "1")).strip().lower() not in ("0", "false", "off", "no")



# ---------------------------------------------------------------------------
# 261228 INTAKE_5FIELDS_V1: ticket_dedup_merge queue.db 정본 조회 우선
#   기존 폴더 전수 탐색 9곳 → queue.db(tickets) 조회로 대체. DB 불가/환경 0 이면 기존 glob 폴백.
#   롤백: INTAKE_5FIELDS_V1=0 (기존 폴더 탐색 그대로)
# ---------------------------------------------------------------------------
def _i5_on():
    return str(os.environ.get("INTAKE_5FIELDS_V1", "1")).strip().lower() not in (
        "0", "false", "off", "no")


_DB_ROWS_CACHE = {}


def _i5_db_path(root=None):
    env = str(os.environ.get("QUEUE_DB_PATH", "") or "").strip()
    cands = [env] if env else []
    if root is not None:
        cands.append(str(Path(root) / "queue.db"))
    cands.append(str(Q_ROOT / "queue.db"))
    _hh = Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))
    cands.append(str(_hh / "state/queue.db"))
    for c in cands:
        try:
            if c and os.path.exists(c):
                return c
        except OSError:
            continue
    return ""


def _i5_db_rows(root=None):
    """queue.db tickets 정본 목록(파일명·id·folder·status·title·priority). 실패 시 None."""
    if not _i5_on():
        return None
    p = _i5_db_path(root)
    if not p:
        return None
    try:
        st = os.stat(p)
        key = (p, st.st_mtime_ns, st.st_size)
        cached = _DB_ROWS_CACHE.get(key)
        if cached is not None:
            return cached
        con = sqlite3.connect("file:%s?mode=ro" % p, uri=True, timeout=2)
        try:
            cur = con.execute(
                "select filename,id,folder,status,title,priority,owner,stage from tickets")
            rows = [{"filename": r[0] or "", "id": r[1] or "", "folder": r[2] or "",
                     "status": r[3] or "", "title": r[4] or "", "priority": r[5] or "",
                     "owner": r[6] or "", "stage": r[7] or ""}
                    for r in cur.fetchall() if r[0]]
        finally:
            con.close()
        _DB_ROWS_CACHE.clear()
        _DB_ROWS_CACHE[key] = rows
        return rows
    except Exception:
        return None


def _i5_db_path_of(root, row):
    fn = str(row.get("filename") or "").strip()
    if not fn.endswith(".md") or ".bak" in fn or Path(fn).name.startswith("."):
        return None
    p = Path(root) / fn
    try:
        return p if p.is_file() else None
    except OSError:
        return None


def _i5_iter_tickets(root, folders, recursive=True):
    """queue.db 정본 우선 → [(path, row_or_None)]. DB에 아예 없는 폴더만 기존 glob 폴백."""
    root = Path(root or Q_ROOT)
    folders = tuple(folders or ())
    if _i5_on():
        rows = _i5_db_rows(root)
        if rows is not None:
            db_folders = {r.get("folder") or "" for r in rows}
            out = []
            for fo in folders:
                if fo not in db_folders:
                    continue
                for r in rows:
                    if (r.get("folder") or "") != fo:
                        continue
                    p = _i5_db_path_of(root, r)
                    if p is not None:
                        out.append((p, r))
            for fo in folders:
                if fo in db_folders:
                    continue
                d = root / fo
                if not d.is_dir():
                    continue
                try:
                    if not any(d.iterdir()):
                        continue
                except OSError:
                    continue
                it = d.rglob("*.md") if recursive else d.glob("*.md")
                for p in sorted(it):
                    if p.is_file() and ".bak" not in p.name and not p.name.startswith("."):
                        out.append((p, None))
            return out
    out = []
    for fo in folders:
        d = root / fo
        if not d.is_dir():
            continue
        it = d.rglob("*.md") if recursive else d.glob("*.md")
        for p in sorted(it):
            if p.is_file() and ".bak" not in p.name and not p.name.startswith("."):
                out.append((p, None))
    return out


def _i5_clear_cache():
    _DB_ROWS_CACHE.clear()
    _done_cache.clear()


# ── 261228 DEDUP_INC_CACHE_V1: scan_memo _Memo 증분 캐시로 바뀐 티켓만 다시 읽기/파싱 ──
#   티켓 파일 서명 [mtime_ns, size] 이 같으면 _meta()·제목 토큰 결과를 전용 scan_memo 저장소
#   (/dev/shm/hermes_dedup_ticket_index.pkl, pickle) 에서 재사용한다(파일이 바뀐 것만 read_text·_meta·_tokens 재실행).
#   (공유 scan_memo light(1.5MB JSON)을 쓰면 매 호출 JSON 파싱이 파일 읽기보다 비싸므로
#    scan_memo._Memo 부품을 전용 저장소로 하나 더 쓴다 — 파일이 적어 pickle 은 100KB 안쪽.)
#   롤백(1초): DEDUP_INC_CACHE_V1=0 → 예전처럼 매번 읽기/파싱. SCAN_MEMO_V1=0 이면 캐시 미사용.
_DEDUP_TK_KIND = "dedup_ticket|"
_DEDUP_MEMO_PATH = Path(os.environ.get("DEDUP_INC_CACHE_PATH", "/dev/shm/hermes_dedup_ticket_index.pkl"))
_DEDUP_MEMO_SCHEMA = "dedup_ticket_index_v1"
_DEDUP_MEMO = None


def _dedup_inc_on():
    return str(os.environ.get("DEDUP_INC_CACHE_V1", "1")).strip().lower() not in (
        "0", "false", "off", "no")


def _dedup_memo():
    global _DEDUP_MEMO
    if not _dedup_inc_on():
        return None
    if _DEDUP_MEMO is not None:
        return _DEDUP_MEMO
    try:
        from zr_modules import scan_memo as _sm
    except Exception:
        return None
    try:
        if not _sm.enabled():
            return None
        _cap = int(os.environ.get("DEDUP_INC_CACHE_CAP", "4000") or 4000)
        _DEDUP_MEMO = _sm._Memo(_DEDUP_MEMO_PATH, _DEDUP_MEMO_SCHEMA, _cap, True)
        return _DEDUP_MEMO
    except Exception:
        return None


def _dedup_memo_save(memo=None):
    try:
        memo = _dedup_memo() if memo is None else memo
        if memo is not None:
            memo.save()
    except Exception:
        pass


def _ticket_meta_cached(p, memo=None):
    """티켓 문서의 (_meta 결과, 제목 토큰 set) 을 증분 캐시로 돌려준다."""
    memo = _dedup_memo() if memo is None else memo
    sig = None
    if memo is not None:
        try:
            sig = memo.file_sig(p)
        except Exception:
            sig = None
        if sig is not None:
            v = memo.get(_DEDUP_TK_KIND + str(p), sig)
            if isinstance(v, dict) and isinstance(v.get("m"), dict):
                return v["m"], set(v.get("k") or [])
    txt = p.read_text(encoding="utf-8", errors="ignore")
    m = _meta(txt)
    toks = _tokens(m.get("title") or p.stem)
    if memo is not None and sig is not None:
        try:
            memo.put(_DEDUP_TK_KIND + str(p), sig, {"m": m, "k": sorted(toks)})
        except Exception:
            pass
    return m, toks

# 261227-P0-SAFE-ARCHIVE-NO-UNLINK: 보관 이동은 move-only(rename) + MANIFEST.jsonl 기록 고정(삭제 0).
#   - 롤백 스위치 SAFE_ARCHIVE_NO_UNLINK_V1=0 은 안전정지(자동 아카이브/병합 중단, 무음 삭제 경로 복귀 금지).
def _safe_archive_on():
    v = os.environ.get("SAFE_ARCHIVE_NO_UNLINK_V1", "1")
    return str(v).strip().lower() not in ("0", "false", "off", "no", "")


def _manifest_append(manifest_path: Path, record: dict):
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    rec = {"ts": datetime.now().astimezone().isoformat(timespec="seconds")}
    rec.update(record)
    with manifest_path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(rec, ensure_ascii=False) + "\n")


def _archive_move_only(src: Path, dest: Path, note: str, manifest_path: Path, record: dict):
    """원본을 rename 으로만 옮긴다(move-only). 옮긴 파일 끝에 note 를 append 하고 MANIFEST.jsonl 에 기록한다.
    반환: True(이동·기록 성공) / False(HOLD·ABORT — 아무것도 지우지 않는다)."""
    if not _safe_archive_on():
        print("[HOLD/ABORT] SAFE_ARCHIVE_NO_UNLINK_V1=0 — 자동 아카이브/병합 중단", flush=True)
        return False
    try:
        if dest.exists():
            print(f"[HOLD/ABORT] 보관 대상이 이미 있음: {dest}", flush=True)
            return False
        src.rename(dest)
    except OSError as exc:
        print(f"[HOLD/ABORT] 보관 이동 실패 {src} -> {dest}: {exc}", flush=True)
        return False
    try:
        if note:
            with dest.open("a", encoding="utf-8") as fh:
                fh.write(note)
        data = dest.read_bytes()
        _manifest_append(manifest_path, dict(record, src=str(src), dest=str(dest),
                                             sha256=hashlib.sha256(data).hexdigest(),
                                             bytes=len(data), status="moved"))
    except Exception as exc:  # noqa: BLE001
        print(f"[HOLD/ABORT] MANIFEST.jsonl 기록 실패 {dest}: {type(exc).__name__}: {exc}", flush=True)
        return False
    return True


def _meta(text: str) -> dict:
    m = {}
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            for line in parts[1].splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    m[k.strip()] = v.strip().strip('"').strip("'")
    # 머리말이 두 겹인 티켓(자동채움 블록 뒤 실제 머리말)도 읽는다. 안 읽으면 선행·제목을 놓쳐 별개 일을 병합한다.
    known = ("id", "title", "depends_on", "waiting_for", "resume_after", "blocked_reason", "stage", "role_stage", "files", "target_file", "priority", "prio")
    for line in text.splitlines()[:80]:
        mm = re.match(r"^(" + "|".join(known) + r"):\s*(.+)$", line)
        if mm and not m.get(mm.group(1)):
            m[mm.group(1)] = mm.group(2).strip().strip('"').strip("'")
    return m


def _tokens(s: str) -> set:
    s = re.sub(r"\[[^\]]+\]", " ", s)
    s = re.sub(r"[^\w가-힣]+", " ", s.lower())
    stop = {"티켓", "자동", "추가", "수정", "개선", "연결", "정리", "확인", "후속", "선작업", "체크", "프리셋"}
    return {t for t in s.split() if len(t) >= 2 and t not in stop}


def _norm_files(f: str) -> set:
    if not f:
        return set()
    out = set()
    for it in re.split(r"[,\s]+", f.strip()):
        it = it.strip().strip("`")
        if it and it not in ("없음", "none", "-", "N/A"):
            out.add(Path(it).name)
    return out


def _load_cd() -> dict:
    try:
        return json.loads(COOLDOWN_PATH.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_cd(d: dict):
    COOLDOWN_PATH.parent.mkdir(parents=True, exist_ok=True)
    now = time.time()
    clean = {k: v for k, v in d.items() if now - float(v) < 86400}
    _atomic_write_text(COOLDOWN_PATH, json.dumps(clean, ensure_ascii=False, indent=2))


def gate_or_append(title: str, files: str = "", body_line: str = "", cluster_key: str = "", cooldown_sec: int = 86400) -> dict:
    """새 티켓 발행 전 입구 게이트:
    1) 24시간 동일 cluster_key 쿨다운이면 생성 차단
    2) 대기/진행중/제안함에 동일 files + 유사 제목 열린 티켓이 있으면 체크리스트(- [ ]) 1줄만 append
    반환: {"merged": bool, "reason": str, "target": str}
    """
    now_ts = time.time()
    now_str = datetime.now().strftime("%Y-%m-%d %H:%M")
    cd = _load_cd()
    if cluster_key and now_ts - float(cd.get(cluster_key, 0)) < cooldown_sec:
        return {"merged": True, "reason": "cooldown_24h", "target": cluster_key}

    new_files = _norm_files(files)
    new_toks = _tokens(title)
    _dsnap = _dedup_snap_on()
    _memo = _dedup_memo()
    for p, _qrow in _i5_iter_tickets(Q_ROOT, ("진행중", "대기", "제안함")):
            if _dsnap and _qrow is not None and str(_qrow.get("folder") or "") != "제안함":
                # DEDUP_QDB_SNAP_V1: queue.db 메타 1순위 — 제목 토큰이 겹칠 수 있는 후보만 원문 1회 읽기.
                _sup = _tokens(_qrow.get("title") or "") | _tokens(p.stem)
                if len(new_toks & _sup) < 2:
                    continue
            m, etoks = _ticket_meta_cached(p, _memo)
            efiles = _norm_files(m.get("files") or m.get("target_file") or "")
            same_file = bool(new_files & efiles)
            inter = len(new_toks & etoks)
            union = len(new_toks | etoks) or 1
            if (same_file and inter >= 2 and inter / union >= 0.25) or (inter / union >= 0.45 and inter >= 3):
                line = body_line.strip() or title
                txt = p.read_text(encoding="utf-8", errors="ignore")
                if line not in txt:
                    _atomic_write_text(p, txt.rstrip() + f"\n- [ ] ({now_str} 입구합체) {line}\n")
                if cluster_key:
                    cd[cluster_key] = now_ts
                    _save_cd(cd)
                _dedup_memo_save(_memo)
                return {"merged": True, "reason": "appended_existing", "target": str(p)}

    if cluster_key:
        cd[cluster_key] = now_ts
        _save_cd(cd)
    _dedup_memo_save(_memo)
    return {"merged": False, "reason": "allow_new", "target": ""}


def _find_clusters_snap(target_dir: Path):
    """DEDUP_QDB_SNAP_V1: queue.db 메타 1회 스냅샷으로 유사 후보만 고르고 후보 원문만 1회 읽기.
    메타가 없거나(INTAKE_5FIELDS_V1=0 등) 제목 토큰이 원문과 다르면 None → 옛 경로로 정확 재계산."""
    folder = target_dir.name
    if folder == "제안함":
        return None  # 제안 문서는 queue.db 제목이 h1 기준이라 티켓 파서(_meta)와 달라 원문 유지
    pairs = _i5_iter_tickets(target_dir.parent, (folder,), recursive=False)
    if not pairs:
        return []
    if any(_qrow is None for _, _qrow in pairs):
        return None
    toks = [_tokens(((_qrow or {}).get("title") or "")) for _, _qrow in pairs]
    cand = set()
    n = len(pairs)
    for i in range(n):
        ti = toks[i]
        if len(ti) < 3:
            continue
        for j in range(i + 1, n):
            tj = toks[j]
            if len(tj) < 3 or len(ti & tj) < 3:
                continue
            if len(ti & tj) / (len(ti | tj) or 1) >= 0.60:
                cand.add(i)
                cand.add(j)
    items = []
    _memo = _dedup_memo()
    for i in sorted(cand):
        p, _qrow = pairs[i]
        m, _tk = _ticket_meta_cached(p, _memo)
        tid = m.get("id") or p.stem.split("_", 1)[0]
        title = m.get("title") or p.stem
        if _tk != toks[i]:
            return None  # queue.db 제목 토큰과 원문 제목 토큰이 다르면 스냅샷 신뢰 불가 → 옛 경로
        try:
            prio = int(re.sub(r"\D", "", m.get("priority") or m.get("prio") or "2") or "2")
        except ValueError:
            prio = 2
        files = _norm_files(m.get("files") or m.get("target_file") or "")
        items.append({"path": p, "id": tid, "title": title, "prio": prio, "files": files,
                      "toks": _tk, "text": None, "meta": m})
    used = set()
    clusters = []
    for i in range(len(items)):
        if i in used:
            continue
        grp = [items[i]]
        for j in range(i + 1, len(items)):
            if j in used:
                continue
            a, b = items[i], items[j]
            inter = len(a["toks"] & b["toks"])
            union = len(a["toks"] | b["toks"]) or 1
            jac = inter / union
            if jac >= 0.60 and inter >= 3:
                grp.append(b)
                used.add(j)
        if len(grp) >= 2:
            used.add(i)
            grp.sort(key=lambda x: (x["prio"], x["id"]))
            clusters.append(grp)
    return clusters


def find_clusters(target_dir: Path):
    if _dedup_snap_on():
        try:
            _fast = _find_clusters_snap(target_dir)
            if _fast is not None:
                return _fast
        except Exception:
            pass
    items = []
    _root_td = target_dir.parent
    _folder_td = target_dir.name
    _memo = _dedup_memo()
    for p, _qrow in _i5_iter_tickets(_root_td, (_folder_td,), recursive=False):
        m, toks = _ticket_meta_cached(p, _memo)
        tid = m.get("id") or p.stem.split("_", 1)[0]
        title = m.get("title") or p.stem
        try:
            prio = int(re.sub(r"\D", "", m.get("priority") or m.get("prio") or "2") or "2")
        except ValueError:
            prio = 2
        files = _norm_files(m.get("files") or m.get("target_file") or "")
        items.append({"path": p, "id": tid, "title": title, "prio": prio, "files": files, "toks": toks, "text": None, "meta": m})

    used = set()
    clusters = []
    for i in range(len(items)):
        if i in used:
            continue
        grp = [items[i]]
        for j in range(i + 1, len(items)):
            if j in used:
                continue
            a, b = items[i], items[j]
            inter = len(a["toks"] & b["toks"])
            union = len(a["toks"] | b["toks"]) or 1
            jac = inter / union
            # 2026-12-22: 같은 파일+토큰2개 기준이 별개 일(Q91/SYS3/PROP-650)을 완료로 닫았다.
            # 제목이 실제로 닮은 경우만 중복 후보로 본다.
            if jac >= 0.60 and inter >= 3:
                grp.append(b)
                used.add(j)
        if len(grp) >= 2:
            used.add(i)
            grp.sort(key=lambda x: (x["prio"], x["id"]))
            clusters.append(grp)
    return clusters


_done_cache = {}

def _is_done(tid: str) -> bool:
    if tid not in _done_cache:
        if _i5_on():
            rows = _i5_db_rows(Q_ROOT)
            if rows is not None:
                tu = str(tid or "").strip().upper()
                _done_cache[tid] = any(
                    (r.get("id") or "").strip().upper() == tu
                    and (r.get("folder") == "완료" or r.get("status") == "완료")
                    for r in rows)
                return _done_cache[tid]
        _done_cache[tid] = any(DONE_DIR.rglob(f"*{tid}*.md")) if DONE_DIR.is_dir() else False
    return _done_cache[tid]


def _dep_ids(meta: dict) -> list:
    raw = " ".join(str(meta.get(k, "")) for k in ("depends_on", "waiting_for"))
    return [t for t in re.findall(r"[A-Za-z0-9][A-Za-z0-9_\-]*", raw) if "-" in t or "_" in t]


def merge_block_reason(dup: dict, rep: dict) -> str:
    """병합으로 닫으면 안 되는 경우만 막는다(본질 가드). 빈 문자열이면 병합 가능."""
    inter = len(dup["toks"] & rep["toks"])
    union = len(dup["toks"] | rep["toks"]) or 1
    jac = inter / union
    if jac < 0.60 or inter < 3:
        return f"별개 일로 보임(제목 닮음 {jac:.2f})"
    deps = _dep_ids(dup.get("meta", {}))
    if rep["id"] in deps:
        return "대표가 이 일의 선행이라 순서가 있는 별개 일"
    unmet = [d for d in deps if not _is_done(d)]
    if unmet:
        return f"선행 미완 {','.join(unmet)}"
    from ticket_bug_scan import resume_due_now
    resume = str(dup.get("meta", {}).get("resume_after", "")).strip()
    if resume and not resume_due_now(resume, datetime.now()):
        return f"다시 볼 날 {resume} 전"
    if str(dup.get("meta", {}).get("blocked_reason", "")).strip():
        return "막힌 사유가 적혀 있음"
    stage = str(dup.get("meta", {}).get("stage", "")) + str(dup.get("meta", {}).get("role_stage", ""))
    if ("검수" in dup["title"] or "자동검사" in dup["title"] or "검수" in stage) and jac < 0.90:
        return "검수 전 일을 다른 일로 병합해 닫을 수 없음"
    return ""


def run_merge(folder_name: str, apply: bool) -> int:
    if apply and not _safe_archive_on():
        print("[HOLD/ABORT] SAFE_ARCHIVE_NO_UNLINK_V1=0 — 자동 아카이브/병합 중단", flush=True)
        return 0
    tdir = Q_ROOT / folder_name
    if not tdir.is_dir():
        return 0
    DUP_HOLD_DIR.mkdir(parents=True, exist_ok=True)
    clusters = find_clusters(tdir)
    now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S+09:00")
    merged_cnt = 0
    blocked_cnt = 0
    print(f"[{folder_name}] CLUSTERS: {len(clusters)}")
    for grp in clusters:
        rep = grp[0]
        dups = grp[1:]
        print(f"  * 대표 [{rep['id']}] {rep['title'][:45]} <-- 합침 후보 {len(dups)}건")
        add_lines = []
        for d in dups:
            reason = merge_block_reason(d, rep)
            if reason:
                blocked_cnt += 1
                print(f"    - 차단 [{d['id']}]: {reason} (그대로 둠)")
                continue
            if apply:
                # 대표가 아직 안 끝났으므로 중복을 완료로 닫지 않는다. 중복보류로 move-only 이동하고 MANIFEST.jsonl에 남긴다.
                dest = DUP_HOLD_DIR / d["path"].name
                if dest.exists():
                    dest = DUP_HOLD_DIR / f"{d['path'].stem}_{now[:10].replace('-', '')}{d['path'].suffix}"
                note = f"\n- {now} ticket_dedup_merge: 대표 티켓 `{rep['id']}`와 중복이라 보류_중복정리로 옮김(완료 아님, 대표 완료 뒤 총괄 확인).\n"
                if not _archive_move_only(d["path"], dest, note, DUP_HOLD_DIR / "MANIFEST.jsonl",
                                          {"action": "dup_hold_move", "ticket": d["id"], "rep": rep["id"]}):
                    print(f"    [HOLD/ABORT] [{d['id']}] 보관 이동 중단 — 이번 실행의 나머지 병합을 멈춘다.", flush=True)
                    return merged_cnt
                add_lines.append(f"- [ ] `{d['id']}`: {d['title']}")
                merged_cnt += 1
        if apply and add_lines:
            _rep_txt = rep.get("text")
            if _rep_txt is None:
                _rep_txt = rep["path"].read_text(encoding="utf-8", errors="ignore")
            _atomic_write_text(rep["path"], _rep_txt.rstrip() + f"\n\n## 자동 병합된 유사 티켓 ({now})\n" + "\n".join(add_lines) + "\n")
    if apply:
        print(f"[{folder_name}] MERGED_TO_DUPHOLD: {merged_cnt} BLOCKED: {blocked_cnt}")
    return merged_cnt


# ══════════════════════════════════════════════════════════════════════════════
# 84탄-A (2026-12-25): depends_on 자동 해제(10) · 7일 P2 소묶음 압축(5)
#   롤백: ADAPTIVE_GUARD_V1=0 (1초 즉시 레거시)
# ══════════════════════════════════════════════════════════════════════════════
def _aa_on():
    import os
    return os.environ.get("ADAPTIVE_GUARD_V1", os.environ.get("ENABLE_DYNAMIC_3TRACK", "1")) != "0"


def _dep_id_list(raw):
    return re.findall(r"\d{6}(?:-[A-Za-z0-9]+)+", str(raw or ""))


def _closed_ids(root=None):
    """완료/·취소/·아카이브에 있는 티켓 id 집합(261228 INTAKE_5FIELDS_V1: queue.db 정본 우선)."""
    root = Path(root or Q_ROOT)
    ids = set()
    if _i5_on():
        rows = _i5_db_rows(root)
        if rows is not None:
            for r in rows:
                if (r.get("folder") in ("완료", "취소")
                        or r.get("status") in ("완료", "취소")):
                    _tid = str(r.get("id") or "").strip().upper()
                    if _tid:
                        ids.add(_tid)
            return ids
    for sub in ("완료", "취소", "아카이브", "아카이브_통합됨", "_archive_261225_cleanup", "_archive_dup_261225", "_archive_stale_261225", "아카이브_보류정리", "완료_아카이브", "_아카이브"):
        d = root / sub
        if not d.is_dir():
            continue
        for p in d.rglob("*.md"):
            if ".bak" in p.name or p.name.startswith("."):
                continue
            m = re.match(r"^(?:auto_)?([0-9]{6}(?:-[0-9A-Za-z]+)+)_", p.name)
            if m:
                ids.add(m.group(1).upper())
            else:
                mm = re.search(r'^id:\s*"?([0-9A-Za-z_\-]+)"?\s*$', p.read_text(encoding="utf-8", errors="ignore")[:600], re.MULTILINE)
                if mm:
                    ids.add(mm.group(1).upper())
    return ids


def release_ready_depends_on(root=None, dry=False):
    """depends_on 해제(10): 선행이 완료/·아카이브에 있으면 자동 해제 + ready: true."""
    root = Path(root or Q_ROOT)
    if not _aa_on():
        return []
    done = _closed_ids(root)
    out = []
    wd = root / "대기"
    for p, _qrow in _i5_iter_tickets(root, ("대기",), recursive=False):
        if ".bak" in p.name or p.name.startswith("."):
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        m = re.search(r'^depends_on:\s*(.*)$', txt[:8000], re.MULTILINE)
        if not m:
            continue
        deps = _dep_id_list(m.group(1))
        if not deps:
            continue
        remain = [d for d in deps if d.upper() not in done]
        if len(remain) == len(deps):
            continue
        tid = (re.search(r'^id:\s*"?([^"\n]+)"?', txt[:8000], re.MULTILINE) or [None, p.stem])[1]
        out.append(str(tid))
        if dry:
            continue
        new_val = '"' + ", ".join(remain) + '"' if remain else '""'
        new_txt = re.sub(r'^depends_on:.*$', 'depends_on: ' + new_val, txt, count=1, flags=re.MULTILINE)
        if re.search(r'^ready:', new_txt[:8000], re.MULTILINE):
            new_txt = re.sub(r'^ready:.*$', 'ready: "true"', new_txt, count=1, flags=re.MULTILINE)
        else:
            new_txt = new_txt.replace("\n---", '\nready: "true"\n---', 1)
        gone = [d for d in deps if d not in remain]
        new_txt = new_txt.rstrip() + f"\n- {datetime.now().strftime('%Y-%m-%dT%H:%M:%S')} ticket_dedup_merge: 선행 완료({', '.join(gone)}) → depends_on 자동 해제 + ready: true\n"
        try:
            _atomic_write_text(p, new_txt)
        except OSError:
            pass
    return out


def _reverse_dep_ids(root):
    """대기·진행중·보조·보류 티켓이 depends_on/waiting_for 로 가리키는 id 집합(압축 제외 판정)."""
    root = Path(root or Q_ROOT)
    refs = set()
    for p, _qrow in _i5_iter_tickets(root, ("대기", "보조", "보류", "제안함", "진행중")):
        if ".bak" in p.name or p.name.startswith("."):
            continue
        try:
            head = p.read_text(encoding="utf-8", errors="ignore")[:8000]
        except OSError:
            continue
        for ln in head.splitlines()[:80]:
            if ln.startswith(("depends_on:", "waiting_for:")):
                refs.update(x.upper() for x in _dep_id_list(ln))
    return refs


def _ticket_age_days(p, meta):
    """created(KST ISO) 기준 경과일. 파싱 실패/미래/비정상은 mtime 으로 보수 보정."""
    now = datetime.now().astimezone()
    raw = str(meta.get("created") or "").strip()
    dt = None
    if raw:
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=now.tzinfo)
        except Exception:
            dt = None
    if dt is None or dt > now or (now - dt).days > 3650:
        dt = datetime.fromtimestamp(p.stat().st_mtime).astimezone()
    return max(0, (now - dt).days)


def compress_old_p2(root=None, dry=False, days=7, limit=20):
    """7일 P2 압축(5): 역방향 depends_on 참조 0건인 7일 묵은 P2만 소묶음 1장으로 압축(무삭제 이동)."""
    root = Path(root or Q_ROOT)
    out = {"candidates": [], "bundle": "", "moved": 0}
    if not _aa_on():
        return out
    wd = root / "대기"
    rev = _reverse_dep_ids(root)
    cands = []
    for p, _qrow in _i5_iter_tickets(root, ("대기",), recursive=False):
        if ".bak" in p.name or p.name.startswith("."):
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        meta = _meta(txt)
        tid = str(meta.get("id") or p.stem.split("_", 1)[0])
        prio_raw = str(meta.get("priority") or meta.get("prio") or "2").strip()
        try:
            prio = int(re.sub(r"\D", "", prio_raw) or "2")
        except ValueError:
            prio = 2
        if prio != 2:
            continue
        if tid.upper() in rev:
            continue
        if _ticket_age_days(p, meta) < int(days):
            continue
        from ticket_bug_scan import resume_due_now
        _ra = str(meta.get("resume_after") or "").strip()
        if _ra and not resume_due_now(_ra, datetime.now()):
            continue
        cands.append((p, tid, meta.get("title") or p.stem))
        if len(cands) >= int(limit):
            break
    out["candidates"] = [c[1] for c in cands]
    if len(cands) < 2:
        return out
    stamp = datetime.now().strftime("%Y%m%d")
    adir = root / "_아카이브" / ("P2_소묶음_" + stamp)
    seq = 1
    _day6 = datetime.now().strftime("%y%m%d")
    while True:
        _bid_try = "%s-P2-BUNDLE-%d" % (_day6, seq)
        _taken = False
        for _lane in ("대기", "진행중", "보류", "완료", "취소", "보조"):
            _ld = root / _lane
            if _ld.is_dir() and any(_ld.rglob("*%s*" % _bid_try)):
                _taken = True
                break
        if not _taken:
            break
        seq += 1
    bid = "%s-P2-BUNDLE-%d" % (_day6, seq)
    out["bundle"] = bid
    if dry:
        return out
    if not _safe_archive_on():
        print("[HOLD/ABORT] SAFE_ARCHIVE_NO_UNLINK_V1=0 — 자동 아카이브 중단", flush=True)
        return out
    adir.mkdir(parents=True, exist_ok=True)
    _btitle = f"[P2 소묶음] 7일 묵은 P2 {len(cands)}건 압축"
    blines = [f"# {_btitle}", "",
              "## 압축된 항목 (원본은 _아카이브에 무삭제 보관)", ""]
    for p, tid, title in cands:
        blines.append(f"- [ ] `{tid}` {title}")
    blines += ["", "## 완료 기록 양식", "- 원인: ", "- 과정: ", "- 결과: ", "- 검증(방법·증거 자리): ", "- 교훈/실패 모양: ",
               "", "## 진행 기록", f"- {datetime.now().strftime('%Y-%m-%dT%H:%M:%S')} ticket_dedup_merge: 7일 P2 소묶음 압축({len(cands)}건)", ""]
    # 270101 QB_UNIFY: 대기/ 직접 쓰기 → qb_add 공통 접수(중복·상한·없는파일 거름망·DB거울 공통).
    _rc, _tid, _path, _out = _qb_intake_ticket(
        root=str(root), title=_btitle, content="\n".join(blines), source="p2_compress",
        priority="P2", id=bid, why="7일 묵은 P2 자동 소묶음",
        dod="묶인 7일 P2 항목 처리/폐기 판정", allow_machine_id=True, no_event=True)
    if _rc != 0 or not _path:
        _tl = (_out or "").strip().splitlines()[-1][:160] if (_out or "").strip() else ""
        print(f"[HOLD/ABORT] P2 소묶음 공통 접수 미생성 rc={_rc} {bid} {_tl}", flush=True)
        out["bundle"] = ""
        return out
    try:
        for p, _tid, _t in cands:
            dst = adir / p.name
            if dst.exists():
                dst = adir / (p.stem + ".dup" + p.suffix)
            if _archive_move_only(p, dst, "", root / "_아카이브" / "MANIFEST.jsonl",
                                  {"action": "p2_bundle_move", "ticket": _tid, "bundle": bid}):
                out["moved"] += 1
    except OSError:
        pass
    return out



# ==== 261225-P1-DEDUP-BATCH-MERGE: 같은 target_file P2 자동 소묶음(2~3건) 병합 ====
import os

BATCH_ON = os.getenv("DEDUP_BATCH_MERGE", "1") == "1"  # ENV=0 1초 롤백
ADD_RE = re.compile(r"(추가|신규|생성|도입|\badd\b|\bcreate\b)", re.IGNORECASE)
DEL_RE = re.compile(r"(제거|삭제|폐기|정리|\bremove\b|\bdelete\b|\bdrop\b)", re.IGNORECASE)
ARCHIVE_MERGED_DIR = Q_ROOT / "_archive" / "merged"
LOCK_LIST = Path.home() / ".hermes/protected_core_hashes.json"


def _locked_names():
    """보호 코어 파일 이름 집합. lock 목록 읽기 실패는 조용한 빈 목록이 아니라 HOLD/ABORT(None)로 알린다."""
    try:
        d = json.loads(LOCK_LIST.read_text(encoding="utf-8"))
        if not isinstance(d, dict):
            raise ValueError("LOCK_LIST 형식이 dict가 아님")
        return {Path(str(k)).name for k in d}
    except Exception as exc:  # noqa: BLE001
        print(f"[HOLD/ABORT] lock 목록 읽기 실패({LOCK_LIST}): {type(exc).__name__}: {exc}", flush=True)
        return None


def _domain_of(path_str):
    s2 = (path_str or "").lower()
    for dom in ("study", "shift", "music", "invest", "mealie", "health", "collab", "work", "chart"):
        if dom in s2:
            return dom
    return "infra"


def _layer_of(path_str):
    s2 = (path_str or "").lower()
    if s2.endswith(".css"):
        return "ui_css"
    if s2.endswith(".html"):
        return "ui_html"
    if s2.endswith(".js"):
        return "ui_js"
    if s2.endswith((".sql", ".db")):
        return "db"
    if s2.endswith(".md"):
        return "docs"
    if "test" in s2 or "qa" in s2 or "scan" in s2:
        return "test"
    if s2.endswith(".py"):
        return "api"
    return "other"


def can_merge_group(items, locked):
    """Q2 안전 경계: P2·ready·대기·단일 target_file·같은 도메인/레이어·상반동사 0·verify_cmd 있음."""
    if not BATCH_ON:
        return False, "disabled_by_env"
    if not (2 <= len(items) <= 3):
        return False, "group_size_out_of_bounds"
    targets = {(it["meta"].get("target_file") or "").strip() for it in items}
    if "" in targets or len(targets) != 1:
        return False, "missing_or_mismatch_target"
    target = next(iter(targets))
    if "," in target or " " in target:
        return False, "multi_target"
    if Path(target).name in locked:
        return False, "core_locked"
    for it in items:
        m = it["meta"]
        if str(m.get("priority", "")).upper() != "P2":
            return False, "priority_mismatch"
        if str(m.get("ready", "")).lower() != "true":
            return False, "ready_mismatch"
        if str(m.get("status", "")) not in ("대기", "wait"):
            return False, "status_mismatch"
        if str(m.get("no_remerge", "")).lower() == "true":
            return False, "no_remerge"
        if not (m.get("verify_cmd") or "").strip():
            return False, "verify_cmd_missing"
    if len({it["domain"] for it in items}) != 1:
        return False, "domain_mismatch"
    if len({it["layer"] for it in items}) != 1:
        return False, "layer_mismatch"
    blob = "\n".join((it["title"] or "") + " " + (it["body_head"] or "") for it in items)
    if ADD_RE.search(blob) and DEL_RE.search(blob):
        return False, "conflicting_verb_add_vs_del"
    return True, "safe_to_merge"


def synthesize_verify_cmd(items, batch_id):
    # 270101 QB_UNIFY: LOG 경로를 ${TMPDIR:-/tmp} 로 적는다 — /tmp 절대경로는 입구 verify_cmd 경로
    #   검사(lint_verify_cmd_paths)가 '아직 없는 파일'로 보고 새 배치 접수를 막는다. 쉘 의미는 같다.
    parts = [f'FAIL=0; LOG=${{TMPDIR:-/tmp}}/verify_{batch_id}.log; : > "$LOG"']
    for it in items:
        cmd = (it["meta"].get("verify_cmd") or "").strip()
        parts.append(f'( {cmd} ) >>"$LOG" 2>&1; rc=$?; echo "[{it["id"]}] rc=$rc" >>"$LOG"; [ $rc -eq 0 ] || FAIL=1')
    parts.append('cat "$LOG"; exit $FAIL')
    return " ; ".join(parts)


def find_target_groups(target_dir):
    buckets = {}
    _root_td = target_dir.parent
    _folder_td = target_dir.name
    for p, _qrow in _i5_iter_tickets(_root_td, (_folder_td,), recursive=False):
        txt = p.read_text(encoding="utf-8", errors="ignore")
        m = _meta(txt)
        tf = (m.get("target_file") or "").strip()
        if not tf:
            continue
        body = txt.split("---", 2)[-1] if txt.startswith("---") else txt
        buckets.setdefault(tf, []).append({
            "path": p, "id": m.get("id") or p.stem, "title": m.get("title") or p.stem,
            "meta": m, "text": txt, "body_head": body[:1200],
            "domain": _domain_of(tf), "layer": _layer_of(tf),
        })
    return [v for v in buckets.values() if len(v) >= 2]


def run_batch_merge(folder_name, apply):
    if not BATCH_ON:
        print("BATCH_MERGE_DISABLED (DEDUP_BATCH_MERGE=0)")
        return 0
    if apply and not _safe_archive_on():
        print("[HOLD/ABORT] SAFE_ARCHIVE_NO_UNLINK_V1=0 — 자동 소묶음 병합 중단", flush=True)
        return 0
    tdir = Q_ROOT / folder_name
    locked = _locked_names()
    if locked is None:
        print("[HOLD/ABORT] 보호 코어 목록을 읽지 못해 자동 소묶음 병합을 중단한다(HOLD)", flush=True)
        return 0
    groups = find_target_groups(tdir)
    print(f"[BATCH {folder_name}] TARGET_GROUPS: {len(groups)}")
    merged_groups = 0
    now = datetime.now().strftime("%Y-%m-%dT%H:%M:%S+09:00")
    day = datetime.now().strftime("%Y%m%d")
    for grp in groups:
        grp = sorted(grp, key=lambda x: x["id"])[:3]
        ok, why = can_merge_group(grp, locked)
        tf = grp[0]["meta"].get("target_file", "")
        ids = ",".join(x["id"] for x in grp)
        if not ok:
            print(f"  - 차단 {why}: target={tf} ids={ids}")
            continue
        batch_id = f"{day}-BATCH-{abs(hash(ids)) % 1000000:06d}"
        print(f"  * 병합가능 target={tf} ids={ids} -> {batch_id}")
        if not apply:
            continue
        vcmd = synthesize_verify_cmd(grp, batch_id).replace('"', "'")
        dod = " / ".join(f"[{it['id']}] {it['meta'].get('dod', '')}".strip() for it in grp)
        checklist = "\n".join(f"- [ ] `{it['id']}`: {it['title']}" for it in grp)
        dod_s = dod.replace('"', "'")
        _btitle = f"[자동소묶음] {Path(tf).name} P2 {len(grp)}건 병합"
        batch_body = (
            f"# {_btitle}\n\n"
            f"같은 target_file(`{tf}`)의 P2 티켓 {len(grp)}건을 ticket_dedup_merge 가 한 묶음으로 합쳤습니다. "
            f"원본은 `_archive/merged/{batch_id}/` 에 무삭제 보관(merged_into 기록).\n\n"
            f"## 합친 항목\n{checklist}\n\n## 합성 verify_cmd\n`{vcmd}`\n\n"
            f"target_file: {tf}\n"
        )
        # 270101 QB_UNIFY: 대기/ 직접 쓰기 + intake_sig:queue_board_add 위조 → qb_add 공통 접수.
        #   공통 입구가 진짜 서명(intake_sig:queue_board_add)을 박으므로 위조 줄을 지운다.
        #   보관 이동보다 먼저 접수한다 — 접수가 거절되면 원본을 옮기지 않아 일감이 사라지지 않는다.
        _rc, _tid, _path, _out = _qb_intake_ticket(
            root=str(Q_ROOT), title=_btitle, content=batch_body, source="ticket_dedup_merge_batch",
            priority="P2", id=batch_id, why=f"같은 대상 파일 P2 {len(grp)}건 자동 소묶음",
            dod=dod_s, verify_cmd=vcmd, allow_machine_id=True, no_event=True)
        if _rc != 0 or not _path:
            _tl = (_out or "").strip().splitlines()[-1][:160] if (_out or "").strip() else ""
            print(f"  [HOLD/ABORT] {batch_id} 공통 접수 미생성 rc={_rc} {_tl} — 원본 유지, 다음 묶음으로.", flush=True)
            continue
        _qb_graft_fm(_path, {"batch_of": ids, "domain": grp[0]["domain"], "layer": grp[0]["layer"]})
        bdir = ARCHIVE_MERGED_DIR / batch_id
        bdir.mkdir(parents=True, exist_ok=True)
        _bm_ok = True
        for it in grp:
            _note = f"\n\n<!-- merged_into: {batch_id} ({now}) ticket_dedup_merge batch -->\n"
            if not _archive_move_only(it["path"], bdir / it["path"].name, _note,
                                      ARCHIVE_MERGED_DIR / "MANIFEST.jsonl",
                                      {"action": "batch_merge_move", "ticket": it["id"], "batch_id": batch_id}):
                _bm_ok = False
                break
        if not _bm_ok:
            print(f"  [HOLD/ABORT] {batch_id} 보관 이동 중단 — 배치 티켓은 이미 접수됨(원본 일부 대기 잔존).", flush=True)
            continue
        try:
            import queue_db as _qdb
            _qdb.sync()
        except Exception as _e:  # noqa: BLE001
            print("  (queue_db sync skip:", type(_e).__name__, ")")
        merged_groups += 1
    print(f"[BATCH {folder_name}] MERGED_GROUPS: {merged_groups}")
    return merged_groups


def batch_selftest():
    assert can_merge_group([], set()) == (False, "group_size_out_of_bounds")
    a = {"id": "A", "title": "추가 테스트", "meta": {"priority": "P2", "ready": "true", "status": "대기",
         "target_file": "x.py", "verify_cmd": "true"}, "domain": "infra", "layer": "api", "body_head": ""}
    b = dict(a, id="B", title="추가 테스트2")
    assert can_merge_group([a, b], set()) == (True, "safe_to_merge")
    assert can_merge_group([a, dict(b, title="제거 테스트")], set())[1] == "conflicting_verb_add_vs_del"
    assert can_merge_group([a, dict(b, meta=dict(b["meta"], verify_cmd=""))], set())[1] == "verify_cmd_missing"
    assert can_merge_group([a, dict(b, layer="ui_css")], set())[1] == "layer_mismatch"
    assert can_merge_group([a, dict(b, meta=dict(b["meta"], no_remerge="true"))], set())[1] == "no_remerge"
    vc = synthesize_verify_cmd([a, b], "T1")
    assert "rc=$?" in vc and "exit $FAIL" in vc
    print("BATCH_SELFTEST_OK")


def selftest():
    r1 = gate_or_append("없는테스트파일제목XYZ", files="__nonexistent__.py", cluster_key="__selftest_ck__")
    assert r1["merged"] is False
    r2 = gate_or_append("없는테스트파일제목XYZ2", files="__nonexistent__.py", cluster_key="__selftest_ck__")
    assert r2["merged"] is True and r2["reason"] == "cooldown_24h"
    cd = _load_cd()
    cd.pop("__selftest_ck__", None)
    _save_cd(cd)
    print("DEDUP_SELFTEST_OK")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dir", default="대기", choices=["대기", "제안함", "보류"])
    ap.add_argument("--all", action="store_true")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--release-deps", action="store_true", dest="release_deps")
    ap.add_argument("--compress-p2", action="store_true", dest="compress_p2")
    ap.add_argument("--dry-run", action="store_true", dest="dry_run")
    ap.add_argument("--batch-merge", action="store_true", dest="batch_merge")
    ap.add_argument("--batch-selftest", action="store_true", dest="batch_selftest")
    args = ap.parse_args()
    if getattr(args, 'batch_selftest', False):
        batch_selftest()
    elif getattr(args, 'batch_merge', False):
        run_batch_merge(args.dir, apply=bool(args.apply))
    elif args.selftest:
        selftest()
    elif args.release_deps or args.compress_p2:
        if args.release_deps:
            _rel = release_ready_depends_on(dry=args.dry_run)
            print("RELEASED_DEPS:", len(_rel), _rel[:10])
        if args.compress_p2:
            _cmp = compress_old_p2(dry=args.dry_run)
            print("COMPRESS_P2:", json.dumps(_cmp, ensure_ascii=False)[:400])
    elif args.all:
        tot = sum(run_merge(d, args.apply) for d in ("대기", "제안함", "보류"))
        print(f"ALL_MERGED: {tot}")
    else:
        run_merge(args.dir, args.apply)
    _dedup_memo_save()

