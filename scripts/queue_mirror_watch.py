#!/usr/bin/env python3
"""270 후속: 우회 이동 즉시 미러 감시자 (무토큰).
티켓 파일을 누가 직접 mv/수정해도 inotify 로 잡아 1~2초 안에 queue.db 거울을
행 단위로 대조한다. guard(2분)의 before==0 연속 판정이 성립하게 하는 강제층.

261227 QMIRROR_FAST_V1 (기본 1, 롤백 QMIRROR_FAST_V1=0):
  매 이벤트(10초 쿨다운)마다 queue_db.check 가 완료·취소 3,760건까지 전량 parse_meta
  (약 0.75~1.06s CPU) 하던 것을, 매 주기는 활성 폴더(대기·보조·진행중·보류·제안함)만
  대조하고 완료·취소는 ① 폴더 이름/개수 변화(디렉터리 mtime) 또는 ② 60초 주기
  (QMIRROR_FULL_EVERY)에만 전량 대조한다. 고치는 fixed 동작(누락/변경 mirror, 유령 remove)은
  그대로다.

261228 QMIRROR_INC60_V1 (기본 1, 롤백 QMIRROR_INC60_V1=0):
  그 60초 전량 대조를 (rel, mtime_ns, size) 스냅샷 캐시 증분으로 바꾼다. 이름 누락/유령은
  전체 이름 대조로 잡고, 내용은 mtime_ns/size 가 바뀐 파일만 parse_meta 한다.
  결과는 queue_db.check 전량 대조와 100% 동치다.
"""
import os, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path.home() / ".hermes/scripts"))
import queue_db

ROOT = queue_db.DEFAULT_ROOT
LOG = Path.home() / ".hermes/logs/queue_mirror_watch.log"

# ---------- 261227 QMIRROR_FAST_V1 ----------
_ACTIVE_FOLDERS = frozenset(("대기", "보조", "진행중", "보류", "제안함"))
_INACTIVE_FOLDERS = ("완료", "취소")
_FULL_EVERY_SEC = float(os.environ.get("QMIRROR_FULL_EVERY", "60") or 60)
_full_state = {}


def _qmirror_fast_on():
    """QMIRROR_FAST_V1=0 이면 예전 전량 check 경로 그대로(즉시 롤백)."""
    return os.environ.get("QMIRROR_FAST_V1", "1") != "0"


def _iter_active_tickets(root):
    """queue_db.iter_tickets 와 같은 규칙을 활성 폴더에만 적용(완료 rglob 3,700건 제외)."""
    root = Path(root)
    for folder in ("대기", "보조", "제안함"):
        d = root / folder
        if d.is_dir():
            for p in sorted(d.glob("*.md")):
                if not queue_db._is_ticket_file(p):
                    continue
                yield folder, folder, "", p
    d = root / "보류"
    if d.is_dir():
        files = list(d.glob("*.md"))
        for _hsub in ("입구우회", "선행대기", "투자"):
            _sd = d / _hsub
            if _sd.is_dir():
                files.extend(_sd.glob("*.md"))
        for p in sorted(files):
            if not queue_db._is_ticket_file(p):
                continue
            sub = p.parent.relative_to(d).as_posix()
            yield "보류", "보류", "" if sub == "." else sub, p
    act = root / "진행중"
    if act.is_dir():
        for p in sorted(act.glob("*.md")):
            if queue_db._is_ticket_file(p):
                yield "진행중", "진행중", "", p
        for sub in sorted(x for x in act.iterdir()
                          if x.is_dir() and not x.name.startswith("_")):
            for p in sorted(sub.glob("*.md")):
                if queue_db._is_ticket_file(p):
                    yield "진행중", "진행중", sub.name, p


def _active_folder_rows(root):
    """queue_db.folder_rows 의 활성 폴더판. (rows, risky)
    risky = 머리말 id 가 없고 파일명 파생 id 가 stem 과 다른 행(전량 resolve_ids 충돌 가능성)."""
    ents = list(_iter_active_tickets(root))
    rels = [f"{f}/{h + '/' if h else ''}{p.name}" for f, s, h, p in ents]
    ids = queue_db.resolve_ids(rels)
    rows, risky = {}, []
    for folder, status, holder, p in ents:
        m = queue_db.parse_meta(p)
        rel = f"{folder}/{holder + '/' if holder else ''}{p.name}"
        _rid = (m.get("id") or "").strip()
        if not _rid:
            _rid = ids.get(rel, "")
            if queue_db._derive_id(rel) != queue_db._stem(rel):
                risky.append(rel)
        rows[rel] = {"filename": rel, "id": _rid, "folder": folder,
                     "status": status, "owner": m.get("owner", ""),
                     "claimed_by": m.get("claimed_by", "")
                     or (holder if folder == "진행중" else ""),
                     "title": m.get("title", "")}
    return rows, risky


def _active_mismatches(root, db):
    """queue_db.check 결과를 활성 폴더로 한정한 것과 같은 (missing, changed rels, extra).
    전량 check 와 100% 같게 하려고 해석할 수 없는 드문 경우에는 None(전량 경로)."""
    folder, risky = _active_folder_rows(root)
    mirror_rows = queue_db.db_rows(db)
    if risky:
        from collections import Counter
        der = Counter(queue_db._derive_id(r) for r in (set(mirror_rows) | set(folder)))
        if any(der[queue_db._derive_id(rel)] > 1 for rel in risky):
            return None
    active_db = {rel: row for rel, row in mirror_rows.items()
                 if rel.split("/", 1)[0] in _ACTIVE_FOLDERS}
    missing = sorted(set(folder) - set(active_db))
    extra = sorted(set(active_db) - set(folder))
    changed = []
    for rel in sorted(set(folder) & set(active_db)):
        diff = {k: [folder[rel].get(k, ""), active_db[rel].get(k, "")]
                for k in ("id", "folder", "status", "owner", "claimed_by", "title")
                if str(folder[rel].get(k, "")) != str(active_db[rel].get(k, ""))}
        if diff:
            changed.append({"filename": rel, "diff": diff})
    return missing, [c["filename"] for c in changed], extra


def _inactive_dirs(root):
    """완료·취소 폴더와 그 하위 디렉터리 목록."""
    out = []
    for folder in _INACTIVE_FOLDERS:
        d = Path(root) / folder
        if not d.is_dir():
            continue
        out.append(str(d))
        for r, ds, fs in os.walk(d):
            for x in ds:
                out.append(os.path.join(r, x))
    out.sort()
    return out


def _inactive_sig(root, dirs=None):
    """완료·취소 이름/개수 변화 감지용: 디렉터리 mtime 서명(파일 추가·삭제·이름변경 시 바뀜)."""
    if dirs is None:
        dirs = _inactive_dirs(root)
    sig = []
    for x in dirs:
        try:
            sig.append((x, os.stat(x).st_mtime_ns))
        except OSError:
            sig.append((x, None))
    return tuple(sig), dirs


def _fm_state(root, db):
    key = (str(root), str(db))
    st = _full_state.get(key)
    if st is None:
        st = {"last": 0.0, "sig": None, "dirs": None}
        _full_state[key] = st
    return st


def _apply_fixes(root, db, missing, changed_rels, extra):
    fixed = 0
    for rel in missing + changed_rels:
        fp = root / rel
        if not fp.exists():
            continue
        folder, holder = queue_db._rel_folder_holder(rel)
        if queue_db.mirror(rel, queue_db.parse_meta(fp), folder=folder, holder=holder, db=db):
            fixed += 1
    for rel in extra:
        if queue_db.remove(rel, db=db):
            fixed += 1
    return fixed


def _reconcile_full(root, db):
    before = queue_db.check(root, db, limit=100000)
    if not before["mismatch_count"]:
        return 0
    return _apply_fixes(root, db, before["missing_in_db"],
                        [c["filename"] for c in before["changed"]],
                        before["extra_in_db"])


# ---------- 261228 QMIRROR_INC60_V1 ----------
def _qmirror_inc60_on():
    """QMIRROR_INC60_V1=0 이면 60초 전량 check(기존 FAST) 경로 그대로(즉시 롤백)."""
    return os.environ.get("QMIRROR_INC60_V1", "1") != "0"


def _scan_tickets(root):
    """queue_db.iter_tickets 와 같은 규칙·같은 rel 로 rel -> (mtime_ns, size) 를 모은다.
    파일을 읽지 않고 scandir/stat 만 한다. 예외 시 None(전량 check 폴백)."""
    root = Path(root)
    out = {}

    def _put(folder, holder, entry):
        name = entry.name
        if not name.endswith(".md") or ".bak" in name or name.startswith("."):
            return
        try:
            if not entry.is_file():
                return
            st = entry.stat()
        except OSError:
            return
        rel = folder + "/" + (holder + "/" if holder else "") + name
        out[rel] = (st.st_mtime_ns, st.st_size)

    def _scandir_dir(d, folder, holder):
        try:
            it = os.scandir(d)
        except OSError:
            return
        with it:
            for e in it:
                _put(folder, holder, e)

    try:
        for folder in ("대기", "보조", "제안함"):
            d = root / folder
            if d.is_dir():
                _scandir_dir(d, folder, "")
        d = root / "보류"
        if d.is_dir():
            _scandir_dir(d, "보류", "")
            for sub in ("입구우회", "선행대기", "투자"):
                sd = d / sub
                if sd.is_dir():
                    _scandir_dir(sd, "보류", sub)
        d = root / "완료"
        if d.is_dir():
            for dirpath, _dirs, _files in os.walk(d):
                p = Path(dirpath)
                rel_sub = p.relative_to(d).as_posix()
                _scandir_dir(p, "완료", "" if rel_sub == "." else rel_sub)
        d = root / "취소"
        if d.is_dir():
            _scandir_dir(d, "취소", "")
        d = root / "진행중"
        if d.is_dir():
            _scandir_dir(d, "진행중", "")
            try:
                with os.scandir(d) as _it:
                    subs = sorted((x.name, x.path) for x in _it
                                  if x.is_dir() and not x.name.startswith("_"))
            except OSError:
                subs = []
            for _name, _path in subs:
                _scandir_dir(_path, "진행중", _name)
    except OSError:
        return None
    return out


def _qmw_canon_rows_on():
    """261229-COST3-QMW-CANON: =0 이면 예전(머리말 원본 id 그대로) 대조로 롤백."""
    return os.environ.get("QMW_CANON_ROWS_V1", "1") != "0"


def _cache_rows(cache, rels):
    """스냅샷 캐시 → queue_db.folder_rows 와 같은 6필드 행 dict.

    261229-COST3-QMW-CANON: queue_db.folder_rows 는 canonicalize_rows 를 거쳐 같은 id 사본에
    파생 id(__hash)를 붙이는데, 여기서 머리말 원본 id 로만 비교하면 DB(파생 id)와 매 회차
    '다르다'로 보여 10초마다 17행을 다시 mirror 했다(그 mirror 가 파생 id transition 이벤트를
    하루 469회 찍음). folder_rows 와 100% 같은 13칸 행을 만들어 canonicalize_rows 를 태운다.
    롤백: QMW_CANON_ROWS_V1=0 → 종전 동작.
    """
    ids = None
    if any(not c[2] for c in cache.values()):
        ids = queue_db.resolve_ids(list(rels))
    if not _qmw_canon_rows_on():
        rows = {}
        for rel, c in cache.items():
            folder = rel.split("/", 1)[0]
            parts = rel.split("/")
            holder = parts[1] if folder == "진행중" and len(parts) > 2 else ""
            rows[rel] = {"filename": rel,
                         "id": c[2] or ((ids or {}).get(rel, "")),
                         "folder": folder, "status": folder,
                         "owner": c[3],
                         "claimed_by": c[4] or (holder if folder == "진행중" else ""),
                         "title": c[5]}
        return rows
    tups = []
    for rel, c in cache.items():
        folder = rel.split("/", 1)[0]
        parts = rel.split("/")
        holder = parts[1] if folder == "진행중" and len(parts) > 2 else ""
        _rid = c[2] or ((ids or {}).get(rel, "") or queue_db._derive_id(rel))
        tups.append((rel, _rid, folder, folder, c[3],
                     c[4] or (holder if folder == "진행중" else ""), "", c[5],
                     "", "", "", "", float(c[0]) / 1e9))
    if queue_db._canonical_on():
        tups = queue_db.canonicalize_rows(tups)
    return {r[0]: {"filename": r[0], "id": r[1], "folder": r[2], "status": r[3],
                   "owner": r[4], "claimed_by": r[5], "title": r[7]} for r in tups}


def _reconcile_inc(root, db):
    """60초/완료·취소 변화 시 전량 대조를 스냅샷 캐시 증분으로.
    cache: rel -> (mtime_ns, size, header_id, owner, claimed_by, title).
    (mtime_ns, size) 가 그대로면 parse_meta 를 건너뛰고 저장 행을 재사용한다."""
    root = Path(root)
    st = _fm_state(root, db)
    old = st.get("cache") or {}
    scanned = _scan_tickets(root)
    if scanned is None:
        return _reconcile_full(root, db)
    cache = {}
    for rel, sig in scanned.items():
        c = old.get(rel)
        if c is not None and c[0] == sig[0] and c[1] == sig[1]:
            cache[rel] = c
        else:
            m = queue_db.parse_meta(root / rel)
            cache[rel] = (sig[0], sig[1], (m.get("id") or "").strip(),
                          m.get("owner", ""), m.get("claimed_by", ""),
                          m.get("title", ""))
    rows = _cache_rows(cache, list(scanned))
    mirror_rows = queue_db.db_rows(db)
    missing = sorted(set(rows) - set(mirror_rows))
    extra = sorted(set(mirror_rows) - set(rows))
    changed = []
    for rel in sorted(set(rows) & set(mirror_rows)):
        r = rows[rel]
        d = mirror_rows[rel]
        if any(str(r.get(k, "")) != str(d.get(k, "")) for k in
               ("id", "folder", "status", "owner", "claimed_by", "title")):
            changed.append(rel)
    st["cache"] = cache
    if not (missing or changed or extra):
        return 0
    return _apply_fixes(root, db, missing, changed, extra)


def _full_pass(root, db):
    if _qmirror_inc60_on():
        return _reconcile_inc(root, db)
    return _reconcile_full(root, db)


def reconcile_once(root=ROOT, db=queue_db.DB_PATH):
    root = Path(root)
    if not _qmirror_fast_on():
        return _reconcile_full(root, db)
    st = _fm_state(root, db)
    now = time.time()
    due = (st["last"] <= 0.0) or (now - st["last"] >= _FULL_EVERY_SEC)
    if not due:
        sig, _ = _inactive_sig(root, st["dirs"])
        if sig != st["sig"]:
            due = True  # 완료·취소에 파일이 늘거나 이름이 바뀜 → 대조
    if due:
        sig0, dirs0 = _inactive_sig(root)
        n = _full_pass(root, db)
        st["last"] = time.time()
        st["sig"] = sig0
        st["dirs"] = dirs0
        return n
    act = _active_mismatches(root, db)
    if act is None:
        sig0, dirs0 = _inactive_sig(root)
        n = _full_pass(root, db)
        st["last"] = time.time()
        st["sig"] = sig0
        st["dirs"] = dirs0
        return n
    missing, changed_rels, extra = act
    if not (missing or changed_rels or extra):
        return 0
    return _apply_fixes(root, db, missing, changed_rels, extra)


def _selftest_ast_no_shadow():
    """261228: 함수 안의 import/대입이 모듈 전역 이름을 가리는지 AST 로 검사.
    261228 00:16 line 211 `import tempfile, shutil, os` 가 main() 안에서 os 를 지역변수로
    만들어 무인자 기동이 UnboundLocalError 로 죽었는데 --selftest 는 그 분기를 안 타서 통과했다."""
    import ast
    src = Path(__file__).read_text(encoding="utf-8")
    tree = ast.parse(src)
    mod = set()
    for node in tree.body:
        if isinstance(node, ast.Import):
            for a in node.names:
                mod.add(a.asname or a.name.split(".")[0])
        elif isinstance(node, ast.ImportFrom):
            for a in node.names:
                mod.add(a.asname or a.name)
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            mod.add(node.name)
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name):
                    mod.add(t.id)
    bad = []
    for fn in tree.body:
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        bound = set(a.arg for a in fn.args.posonlyargs + fn.args.args + fn.args.kwonlyargs)
        if fn.args.vararg:
            bound.add(fn.args.vararg.arg)
        if fn.args.kwarg:
            bound.add(fn.args.kwarg.arg)

        def walk(n):
            for ch in ast.iter_child_nodes(n):
                if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef,
                                   ast.ClassDef, ast.Lambda)):
                    continue
                if isinstance(ch, ast.Import):
                    for a in ch.names:
                        bound.add(a.asname or a.name.split(".")[0])
                elif isinstance(ch, ast.ImportFrom):
                    for a in ch.names:
                        bound.add(a.asname or a.name)
                elif isinstance(ch, ast.Name) and isinstance(ch.ctx, (ast.Store, ast.Del)):
                    bound.add(ch.id)
                elif isinstance(ch, ast.ExceptHandler) and ch.name:
                    bound.add(ch.name)
                walk(ch)

        for st_node in fn.body:
            if isinstance(st_node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                continue
            walk(st_node)
        hit = sorted(bound & mod)
        if hit:
            bad.append((fn.name, hit))
    if bad:
        raise AssertionError("local name shadows module global: %s" % bad)


def _selftest_noarg_smoke(secs=3.0):
    """261228: 인자 없는 실제 main() 루프를 3초 띄워 생존(stderr 0) 확인 후 SIGTERM."""
    import signal, subprocess as _sp, tempfile
    script = str(Path(__file__).resolve())
    scripts_dir = Path(queue_db.__file__).resolve().parent
    with tempfile.TemporaryDirectory() as td:
        home = Path(td)
        (home / ".hermes").mkdir(parents=True)
        os.symlink(str(scripts_dir), str(home / ".hermes" / "scripts"))
        root = home / ".hermes/local_queue/백로그_큐"
        (root / "대기").mkdir(parents=True)
        db = home / ".hermes/state/queue.db"
        db.parent.mkdir(parents=True, exist_ok=True)
        (root / "대기" / "261228-SMOKE.md").write_text(
            '---\nid: "261228-SMOKE"\nowner: "any"\ntitle: "기동 스모크"\n---\n본문\n',
            encoding="utf-8")
        queue_db.sync(root, db)
        env = dict(os.environ)
        env.update({"HOME": td, "HERMES_HOME": str(home / ".hermes"),
                    "QUEUE_DB_PATH": str(db)})
        env.pop("QMIRROR_FAST_V1", None)
        env.pop("QMIRROR_INC60_V1", None)
        p = _sp.Popen([sys.executable, script], env=env, stdout=_sp.PIPE,
                      stderr=_sp.PIPE, text=True, start_new_session=True)
        try:
            time.sleep(secs)
            if p.poll() is not None:
                _out, err = p.communicate(timeout=5)
                raise AssertionError("no-arg smoke died early rc=%s stderr=%s"
                                     % (p.returncode, (err or "")[-400:]))
        finally:
            try:
                os.killpg(p.pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            try:
                _out, err = p.communicate(timeout=10)
            except _sp.TimeoutExpired:
                try:
                    os.killpg(p.pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass
                _out, err = p.communicate(timeout=10)
        if p.returncode not in (0, -signal.SIGTERM):
            raise AssertionError("no-arg smoke rc=%s stderr=%s"
                                 % (p.returncode, (err or "")[-400:]))
        if (err or "").strip():
            raise AssertionError("no-arg smoke stderr=%s" % err[-400:])


def main():
    if "--once" in sys.argv:
        print(reconcile_once()); return
    if "--selftest" in sys.argv:
        import tempfile, shutil
        _selftest_ast_no_shadow()
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "q"; (root / "대기").mkdir(parents=True); (root / "진행중" / "w1").mkdir(parents=True)
            db = Path(td) / "q.db"
            f = root / "대기" / "T1.md"
            f.write_text('---\nid: "T1"\nowner: "any"\ntitle: "시험"\n---\n본문\n', encoding="utf-8")
            queue_db.sync(root, db)
            shutil.move(str(f), str(root / "진행중" / "w1" / "T1.md"))  # 우회 이동 재현
            assert queue_db.check(root, db)["mismatch_count"] > 0
            reconcile_once(root, db)
            assert queue_db.check(root, db)["mismatch_count"] == 0
            # 261228: 완료 내용 변경 뒤 60초 주기(증분) 대조가 고치는지
            done = root / "완료"; done.mkdir()
            fd = done / "T2.md"
            fd.write_text('---\nid: "T2"\nowner: "any"\ntitle: "완료1"\n---\n본문\n', encoding="utf-8")
            queue_db.sync(root, db)
            fd.write_text(fd.read_text(encoding="utf-8").replace("완료1", "완료2"), encoding="utf-8")
            st = _fm_state(root, db)
            st["last"] -= (_FULL_EVERY_SEC + 1.0)
            reconcile_once(root, db)
            assert queue_db.check(root, db)["mismatch_count"] == 0
        _selftest_noarg_smoke(3.0)
        print("SELFTEST_OK"); return
    reconcile_once()
    proc = subprocess.Popen(
        ["inotifywait", "-m", "-r", "-q", "-e", "close_write,moved_to,moved_from,create,delete",
         "--format", "%w%f", str(ROOT)],
        stdout=subprocess.PIPE, text=True)
    # 2026-12-22 A담당: 예전엔 1초 스로틀 구간 이벤트를 continue 로 버려
    # 그 이동은 다음 이벤트나 guard(2분)까지 거울이 어긋난 채 남았고,
    # 큐에 쌓인 이벤트마다 전량 check 를 다시 돌렸다. 버리지 말고
    # 디바운스: 0.3초 조용해질 때까지(최대 2초) 모아 한 번만 대조한다.
    import select
    # 261225 rx261225: 이벤트 폭주 때 1초 체크(3,765티켓)를 2~3초 간격으로 연달아 돌던 것 완화 — 최소 10초 간격.
    #   (inotify 이벤트는 파이프에 버퍼링되고 다음 대조가 전체 상태를 다시 보므로 10초 늦어도 결과는 같다)
    #   롤백: QUEUE_MIRROR_COOLDOWN=0 또는 파일 복원 + 서비스 재시작
    _cooldown = float(os.environ.get("QUEUE_MIRROR_COOLDOWN", "10") or 0)
    _last_reconcile = 0.0
    fd = proc.stdout.fileno()
    while True:
        r, _, _ = select.select([fd], [], [], 30)
        if not r:
            continue
        if not os.read(fd, 65536):
            break
        deadline = time.time() + 2.0
        while time.time() < deadline:
            r, _, _ = select.select([fd], [], [], 0.3)
            if not r or not os.read(fd, 65536):
                break
        try:
            if _cooldown > 0:
                _wait = _cooldown - (time.time() - _last_reconcile)
                if _wait > 0:
                    time.sleep(_wait)
            n = reconcile_once()
            _last_reconcile = time.time()
            if n:
                with open(LOG, "a", encoding="utf-8") as fh:
                    fh.write(f"{time.strftime('%F %T')} fixed={n}\n")
        except Exception as e:
            with open(LOG, "a", encoding="utf-8") as fh:
                fh.write(f"{time.strftime('%F %T')} error={e}\n")
if __name__ == "__main__":
    main()
