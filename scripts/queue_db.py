#!/usr/bin/env python3
"""queue_db.py — 파일 실물은 폴더, 숫자·신원 논리 정본은 queue.db 한곳.
사본 파일은 지우지 않고 canonicalize_rows() 한곳에서 정본 1행만 남긴다(나머지는 거울).

2026-12-21 갈래B 수리:
- 기본 루트를 로컬 NVMe(local_queue)로. NAS 경로는 심볼릭이라 같은 곳이지만
  정본 표기를 하나로 맞춘다.
- connect() 조기 반환으로 죽어 있던 CREATE TABLE 복구.
- sync 전량 교체 시 유령 행을 ghost_archive 에 아카이브하고, 바뀐 게 없으면
  sync 이벤트를 남기지 않는다.
- mirror()는 실제 상태가 바뀐 경우에만 transition 이벤트를 남긴다.
  write_fm 이 같은 상태를 반복 써도 이벤트가 중복 적재되지 않는다.
- dedupe-events: 2초 이내 동일 (kind,ticket_id,detail) 중복을
  events_dup_archive 로 옮기고 원본에서 지운다(삭제 아님, 아카이브).
"""
import argparse, datetime, json, os, re, sqlite3, sys, time
from pathlib import Path

# 261226-5YR-WORKER-DAEMON-STATE-TTL: queue.db 날짜 포맷 단일 해석기
#   updated_at=REAL(epoch 초) · lease_until/resume_after=혼재('YYYY-MM-DD' · 'YYYY-MM-DD HH:MM' · ISO-8601)
#   → parse_db_ts() 하나로 초 통일, to_iso() 로 ISO-8601(+09:00) 표기 통일.
KST = datetime.timezone(datetime.timedelta(hours=9))


def _arch_flag_on(name: str, default: bool = True) -> bool:
    """261230 ARCH-R1 MERGE fix: 패치가 호출만 하고 정의를 누락한 스위치 평가 함수.
    flag_registry_v1(단일 레지스트리) 경유, 실패 시 기존 ENV 직접 평가(롤백 안전)."""
    try:
        from zr_modules.flag_registry_v1 import flag_on as _fr_flag_on
        return _fr_flag_on(name, default)
    except Exception:
        v = os.environ.get(name)
        if v is None:
            return default
        return str(v).strip().lower() not in ("0", "false", "no", "off", "")


def parse_db_ts(v):
    """queue.db 날짜 칸(REAL epoch·ISO-8601·'YYYY-MM-DD HH:MM'·'YYYY-MM-DD') → epoch 초(실패 None)."""
    if v is None:
        return None
    if isinstance(v, (int, float)):
        f = float(v)
        return f / 1000.0 if f > 1e12 else f
    s = str(v).strip().strip('"').strip("'")
    if not s:
        return None
    try:
        f = float(s)
        return f / 1000.0 if f > 1e12 else f
    except ValueError:
        pass
    s2 = s.replace("Z", "+00:00")
    if len(s2) == 10:
        s2 = s2 + "T00:00:00"
    elif len(s2) >= 16 and s2[10] == " ":
        s2 = s2[:10] + "T" + s2[11:]
    try:
        dt = datetime.datetime.fromisoformat(s2)
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt.timestamp()


def to_iso(v):
    """queue.db 날짜 값을 ISO-8601(+09:00) 문자열로. 빈값/해석불가는 ''."""
    ts = parse_db_ts(v)
    if ts is None:
        return ""
    return datetime.datetime.fromtimestamp(ts, KST).isoformat(timespec="seconds")


def normalize_ticket_dates(db=None, apply=False):
    """tickets 날짜 칸 포맷 정리: updated_at(REAL 보장) · lease_until·resume_after → ISO-8601(+09:00)."""
    con = connect(db or DB_PATH)
    fixed = {"updated_at": 0, "resume_after": 0, "lease_until": 0, "unparsable": 0, "rows": 0}
    try:
        rows = con.execute("SELECT filename, updated_at, lease_until, resume_after FROM tickets").fetchall()
        fixed["rows"] = len(rows)
        for fn, upd, lu, ra in rows:
            new_upd = parse_db_ts(upd)
            if new_upd is not None and not isinstance(upd, (int, float)):
                fixed["updated_at"] += 1
            new_lu = lu
            if str(lu or "").strip():
                t = to_iso(lu)
                if not t:
                    fixed["unparsable"] += 1
                elif t != lu:
                    new_lu = t
                    fixed["lease_until"] += 1
            new_ra = ra
            if str(ra or "").strip():
                t = to_iso(ra)
                if not t:
                    fixed["unparsable"] += 1
                elif t != ra:
                    new_ra = t
                    fixed["resume_after"] += 1
            changed = new_lu != lu or new_ra != ra or (new_upd is not None and new_upd != upd)
            if apply and changed:
                con.execute("UPDATE tickets SET updated_at=?, lease_until=?, resume_after=? WHERE filename=?",
                            (new_upd if new_upd is not None else upd, new_lu, new_ra, fn))
        if apply:
            con.commit()
    finally:
        con.close()
    return fixed


HOME = Path.home()
HERMES_HOME = Path(os.environ.get("HERMES_HOME") or (HOME / ".hermes"))  # 261224-FOLDERVIEW1 1단계: 격리 HOME 워커 경로 이탈 방지
DB_PATH = Path(os.environ.get("QUEUE_DB_PATH") or (HERMES_HOME / "state/queue.db"))
_LOCAL = HERMES_HOME / "local_queue/백로그_큐"
_NAS = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
DEFAULT_ROOT = _LOCAL if _LOCAL.exists() else _NAS
FOLDERS = ["대기", "보조", "보류", "완료", "제안함", "취소"]  # 261219-270: 보조(선작업 레인)도 원장에


def sqlite_tune_on():
    """261226 133탄 심화2탄: SQLite PRAGMA 딥튜닝 스위치 (HERMES_SQLITE_TUNE=0 → 1초 롤백)."""
    return os.environ.get("HERMES_SQLITE_TUNE", "1") != "0"


def _pk_id_on():
    """261229-STRUCT5-TRUTH: ticket 정본 키를 id 로. QDB_PK_ID_V1=0 이면 옛 filename PK 유지."""
    return _arch_flag_on("QDB_PK_ID_V1")


def _migrate_tickets_pk_id(con):
    """tickets PK filename -> id 일회 이행. 열 순서는 그대로 둔다(위치 INSERT 호환).

    - id 빈 행은 파일명에서 파생해 채운다.
    - 같은 id 사본은 canonicalize_rows 와 같은 정본 규칙으로 먼저 접는다(삭제 0, 거울 행 유지).
    - PRAGMA user_version=1 로 완료 표시(다음 connect 부터 O(1) skip).
    """
    if not _pk_id_on():
        return
    try:
        if con.execute("PRAGMA user_version").fetchone()[0] >= 1:
            return
    except Exception:
        pass
    cols = con.execute("PRAGMA table_info(tickets)").fetchall()
    if not cols:
        return
    pk = [r[1] for r in cols if r[5]]
    if pk == ["id"]:
        try:
            con.execute("PRAGMA user_version=1")
            con.commit()
        except Exception:
            pass
        return
    con.commit()
    con.execute("BEGIN IMMEDIATE")
    try:
        cols = con.execute("PRAGMA table_info(tickets)").fetchall()
        pk = [r[1] for r in cols if r[5]]
        if pk == ["id"]:
            con.execute("PRAGMA user_version=1")
            con.commit()
            return
        rows = con.execute("SELECT * FROM tickets").fetchall()
        try:
            rows = canonicalize_rows(rows)
        except Exception:
            pass
        seen, out = set(), []
        for r in rows:
            tid = (r[1] or "").strip() or _derive_id(r[0])
            if tid in seen:
                tid = _derived_unique_id(r[0], tid, seen)
            seen.add(tid)
            out.append((r[0], tid) + tuple(r[2:]))
        con.execute("ALTER TABLE tickets RENAME TO tickets_legacy_pk")
        con.execute("""CREATE TABLE tickets(
            filename TEXT UNIQUE, id TEXT PRIMARY KEY, folder TEXT, status TEXT,
            owner TEXT, claimed_by TEXT, priority TEXT, title TEXT,
            stage TEXT, tier TEXT, lease_until TEXT, resume_after TEXT,
            updated_at REAL)""")
        con.executemany(
            "INSERT OR REPLACE INTO tickets VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", out)
        con.execute("DROP TABLE tickets_legacy_pk")
        con.execute("CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets(status)")
        con.execute("CREATE INDEX IF NOT EXISTS idx_tickets_id ON tickets(id)")
        con.execute("PRAGMA user_version=1")
        con.commit()
    except Exception:
        con.rollback()
        raise


def _ensure(con):
    if _pk_id_on():
        try:
            _migrate_tickets_pk_id(con)
        except Exception:
            pass
    # 261226 133탄 심화2탄: 스키마가 이미 있는 DB 는 DDL 9개를 건너뛴다(O(1) connect).
    try:
        tbl = con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type='table' AND name IN "
            "('tickets','events','ghost_archive','events_dup_archive')").fetchone()[0]
        idx = con.execute(
            "SELECT count(*) FROM sqlite_master WHERE type='index' AND name IN "
            "('idx_tickets_status','idx_tickets_id','idx_events_kind_tid_detail')").fetchone()[0]
        if tbl == 4 and idx == 3:
            if not _gen_idem_on():
                return
            try:  # 261227-03 QDB_GEN_IDEM_V1: events.generation 열이 있으면 평소처럼 즉시 반환
                if "generation" in [r[1] for r in con.execute("PRAGMA table_info(events)")]:
                    return
            except Exception:
                return
    except Exception:
        pass
    con.execute("""CREATE TABLE IF NOT EXISTS tickets(
        filename TEXT PRIMARY KEY, id TEXT, folder TEXT, status TEXT,
        owner TEXT, claimed_by TEXT, priority TEXT, title TEXT,
        stage TEXT, tier TEXT, lease_until TEXT, resume_after TEXT,
        updated_at REAL)""")
    con.execute("""CREATE TABLE IF NOT EXISTS events(
        seq INTEGER PRIMARY KEY AUTOINCREMENT, ts REAL, kind TEXT,
        ticket_id TEXT, detail TEXT)""")
    con.execute("""CREATE TABLE IF NOT EXISTS ghost_archive(
        archived_at REAL, filename TEXT, id TEXT, folder TEXT, claimed_by TEXT)""")
    con.execute("""CREATE TABLE IF NOT EXISTS events_dup_archive(
        seq INTEGER, ts REAL, kind TEXT, ticket_id TEXT, detail TEXT,
        archived_at REAL)""")
    con.execute("CREATE INDEX IF NOT EXISTS idx_tickets_status ON tickets(status)")
    con.execute("CREATE INDEX IF NOT EXISTS idx_tickets_id ON tickets(id)")
    # 261225-P1-QUEUE-TRANSITION-LOOP-FIX: transition 중복 검색용
    con.execute("CREATE INDEX IF NOT EXISTS idx_events_kind_tid_detail "
                "ON events(kind,ticket_id,detail)")
    # 261227-03 QDB_GEN_IDEM_V1: 이벤트 세대 열(기존 행은 ''). QDB_GEN_IDEM_V1=0 이면 열을 만들지 않는다.
    if _gen_idem_on():
        try:
            if "generation" not in [r[1] for r in con.execute("PRAGMA table_info(events)")]:
                con.execute("ALTER TABLE events ADD COLUMN generation TEXT DEFAULT ''")
        except Exception:
            pass

    if _pk_id_on():
        try:
            _migrate_tickets_pk_id(con)
        except Exception:
            pass

def connect(db=DB_PATH):
    Path(db).parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(db), timeout=15)
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA synchronous=NORMAL")
    con.execute("PRAGMA busy_timeout=15000")
    if sqlite_tune_on():  # 261226 133탄 심화2탄: 연결당 PRAGMA 딥튜닝 (HERMES_SQLITE_TUNE=0 1초 롤백)
        try:
            con.execute("PRAGMA cache_size=-32768")
            con.execute("PRAGMA temp_store=MEMORY")
            con.execute("PRAGMA mmap_size=134217728")
            con.execute("PRAGMA wal_autocheckpoint=1000")
        except Exception:
            pass
    _ensure(con)
    con.commit()
    return con


def _prod_fixture(db, rel, tid):
    if os.getenv("ENV") == "0" or os.getenv("ASTRA_QUEUE_FIXTURE_GUARD") == "0":
        return False
    name = Path(str(rel)).name
    if not (str(tid).strip() in {"9002", "261230-9002"} or
            re.match(r"^(?:auto_)?261230-9002(?:_|[.]md$)", name) or
            re.match(r"^(?:auto_)?[0-9]{6}-[0-9]+_합성일반[.]md$", name) or
            str(tid).upper().startswith("SYNTHETIC-")):
        return False
    return Path(db).resolve() == (Path.home() / ".hermes/state/queue.db").resolve()


def batch_write_tickets(rows, db=DB_PATH, chunk_size=500):
    """261226 133탄 심화2탄: tickets 행 목록을 배치 트랜잭션(executemany)으로 반영.
    HERMES_SQLITE_TUNE=0 이면 예전처럼 행마다 단건 commit 경로."""
    rows = list(rows)
    if any(_prod_fixture(db, r[0], r[1]) for r in rows):
        raise ValueError("synthetic ticket in production batch")
    con = connect(db)
    try:
        if not sqlite_tune_on():
            for r in rows:
                con.execute("INSERT OR REPLACE INTO tickets VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", r)
                con.commit()
            return len(rows)
        total = 0
        for i in range(0, len(rows), chunk_size):
            chunk = rows[i:i + chunk_size]
            con.execute("BEGIN IMMEDIATE")
            try:
                con.executemany(
                    "INSERT OR REPLACE INTO tickets VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", chunk)
                con.execute("COMMIT")
            except Exception:
                con.execute("ROLLBACK")
                raise
            total += len(chunk)
        return total
    finally:
        con.close()


def safe_wal_checkpoint(db=DB_PATH, threshold_bytes=16 * 1024 * 1024, force=False):
    """261226 133탄 심화2탄: WAL 이 16MB 이상일 때만 PASSIVE 체크포인트(15분 유휴 훅에서 호출)."""
    wal = Path(str(db) + "-wal")
    before = wal.stat().st_size if wal.exists() else 0
    if not force and before < threshold_bytes:
        return {"ran": False, "reason": "below_threshold", "wal_bytes": before}
    con = sqlite3.connect(str(db), timeout=15)
    try:
        mode = "TRUNCATE" if force else "PASSIVE"
        row = con.execute("PRAGMA wal_checkpoint(%s)" % mode).fetchone()
        busy, log_frames, checkpointed = (row[0], row[1], row[2]) if row else (-1, -1, -1)
    finally:
        con.close()
    after = wal.stat().st_size if wal.exists() else 0
    return {"ran": True, "mode": "TRUNCATE" if force else "PASSIVE", "busy": busy,
            "log_frames": log_frames, "checkpointed": checkpointed,
            "wal_bytes_before": before, "wal_bytes_after": after}


_FM_KNOWN = ("id", "title", "status", "owner", "priority", "prio", "created", "stage")


def _h1_title(text):
    """머리말에 title 이 없을 때 본문 첫 '# 제목' 을 쓴다."""
    m = re.search(r'^#\s+(.+?)\s*$', text, re.M)
    return m.group(1).strip() if m else ""


# 261228 QDB_PARSE_META_CACHE_V1(=0 롤백): (경로,ino,mtime_ns,size) 서명 캐시.
#   guard/reconcile 한 회차에 folder_rows 전량 파싱(3,9xx건)이 2회 이상 겹치고
#   sync 뒤 autodep 가 대기·진행중을 다시 파싱하던 반복을 없앤다.
#   안 바뀐 파일은 재파싱 생략, 바뀐 파일은 서명이 달라져 자동 무효화.
#   사본을 돌려줘 호출자가 meta 를 고쳐도 캐시가 오염되지 않는다.
_PARSE_META_CACHE = {}
_PARSE_META_CACHE_MAX = 20000
_PARSE_META_STATS = {"hit": 0, "miss": 0}


def _parse_meta_cache_on():
    return _arch_flag_on("QDB_PARSE_META_CACHE_V1")


def parse_meta(p):
    if not _parse_meta_cache_on():
        return _parse_meta_uncached(p)
    try:
        st = os.stat(p)
        sig = (st.st_ino, st.st_mtime_ns, st.st_size)
    except OSError:
        return _parse_meta_uncached(p)
    key = str(p)
    hit = _PARSE_META_CACHE.get(key)
    if hit is not None and hit[0] == sig:
        _PARSE_META_STATS["hit"] += 1
        return dict(hit[1])
    _PARSE_META_STATS["miss"] += 1
    meta = _parse_meta_uncached(p)
    if len(_PARSE_META_CACHE) >= _PARSE_META_CACHE_MAX:
        _PARSE_META_CACHE.clear()
    _PARSE_META_CACHE[key] = (sig, meta)
    return dict(meta)


def _parse_meta_uncached(p):
    """앞머리 블록(최대 4개)을 합쳐 읽는다. 먼저 나온 값이 이긴다."""
    meta = {}
    try:
        # 머리말은 앞부분에만 있다: 전체를 읽지 않고 앞 256KB 만 읽어 12,000자까지 쓴다.
        with open(p, "rb") as _fh:
            head = _fh.read(262144).decode("utf-8", "ignore")[:12000]
    except Exception:
        return meta
    pos = 0
    # 261225-QDB-PROP-META: '제안 번호:' 안내 줄 뒤에 시작하는 머리말도 읽는다.
    if not head.startswith("---"):
        for mm in re.finditer(r'^---\s*$', head, re.M):
            _e = head.find("\n---", mm.start() + 3)
            _blk = head[mm.start() + 3:_e] if _e > 0 else ""
            if any(re.match(r'^' + k + r'\s*:', _blk, re.M) for k in _FM_KNOWN):
                pos = mm.start()
                break
    for _ in range(4):
        if not head[pos:].startswith("---"):
            break
        end = head.find("\n---", pos + 3)
        block = head[pos + 3:end] if end > 0 else head[pos + 3:]
        for line in block.splitlines():
            m = re.match(r'^([A-Za-z_][\w-]*)\s*:\s*"?([^"\n]*)"?\s*$', line)
            if m and m.group(1) not in meta:
                meta[m.group(1)] = m.group(2).strip()
        if end < 0:
            break
        pos = end + 4
        while pos < len(head) and head[pos] in "\r\n":
            pos += 1
    if not (meta.get("title") or "").strip():
        # 261225-QDB-PROP-META: 제안함 문서는 머리말 없이 '# 제목' 만 있다.
        meta["title"] = _h1_title(head) or _stem(str(p))
    return meta


_ID_RE = re.compile(r'(\d{6}-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*)')


def _stem(filename):
    b = os.path.basename(str(filename))
    return b[:-3] if b.endswith(".md") else b


def _derive_id(filename):
    """빈 id 를 파일명 키로 채운다 (261224-QDB-ID-BACKFILL)."""
    m = _ID_RE.search(_stem(filename))
    return m.group(1) if m else _stem(filename)


def resolve_ids(rels):
    """rel 목록 → {rel: id}. 파일명에서 뽑고, 겹치면 stem(파일명 전체)으로 구분."""
    from collections import Counter
    ids = {r: _derive_id(r) for r in rels}
    cnt = Counter(ids.values())
    for r, i in list(ids.items()):
        if cnt[i] > 1:
            ids[r] = _stem(r)
    return ids



# 261229 사본17 정본판정: 같은 id 두 줄이 숫자·수거·검증을 갈랐다(실측 17그룹·34행).
# 뿌리: resolve_ids 는 파일명 id만 구분했는데 머리말 id 가 그걸 덮어썼고,
# 완료 하위 보관 사본까지 전부 행이 됐다. 판정은 여기 한곳에서만 한다.
# - 같은 id+같은 제목 = 사본: 정본 1행만 남기고 나머지는 파일 그대로 거울(숫자 제외).
#   정본이 사라지면 다음 sync 에서 거울이 자동 승격된다(삭제 0).
# - 같은 id+다른 제목 = 번호 충돌한 별개 일: 둘 다 남기되 비정본은 파일명 기반
#   고유 id 로 바꿔 신원을 하나로 만든다(일 유실 0).
# 정본 우선순위: 보관자리 아님 > 활성 상태 > 최근 수정 > 얕은 경로 > 이름순.
# 롤백: QDB_CANONICAL_ID_V1=0 (옛 동작 그대로) 또는 .bak_20261229_canon17 복원.
def _canonical_on():
    return _arch_flag_on("QDB_CANONICAL_ID_V1")

def _is_archive_rel(rel):
    return any(seg.startswith(("_아카이브", "아카이브", "_archive", "archive"))
               for seg in str(rel).split("/")[:-1])

_CANON_STATUS = {"진행중": 0, "대기": 1, "보조": 2, "보류": 3, "제안함": 4, "완료": 5, "취소": 6}

def _canon_rank(rel, folder, status, mtime):
    return (1 if _is_archive_rel(rel) else 0,
            _CANON_STATUS.get(status or folder, 7),
            -float(mtime or 0), str(rel).count("/"), str(rel))

def _derived_unique_id(rel, base_id, taken):
    stem = _stem(rel)
    if stem and stem != base_id and stem not in taken:
        return stem
    import hashlib
    nid = "%s__%s" % (base_id, hashlib.sha1(str(rel).encode("utf-8")).hexdigest()[:8])
    n = 2
    while nid in taken:
        nid = "%s__%s_%d" % (base_id, hashlib.sha1(str(rel).encode("utf-8")).hexdigest()[:8], n)
        n += 1
    return nid

def canonicalize_rows(rows):
    """13칸 행 목록 → 정본 행만. sync·folder_rows·counts·mirror 가 같은 판정을 쓴다."""
    if not _canonical_on():
        return list(rows)
    from collections import defaultdict
    groups = defaultdict(list)
    for r in rows:
        groups[r[1]].append(r)
    taken = {r[1] for r in rows if r[1]}
    out = []
    for tid, grp in groups.items():
        if not tid or len(grp) == 1:
            out.extend(grp); continue
        by_title = defaultdict(list)
        for r in grp:
            by_title[(r[7] or "").strip()].append(r)
        keepers = [sorted(sub, key=lambda r: _canon_rank(r[0], r[2], r[3], r[12]))[0]
                   for sub in by_title.values()]
        keepers.sort(key=lambda r: _canon_rank(r[0], r[2], r[3], r[12]))
        out.append(keepers[0])
        for r in keepers[1:]:
            nid = _derived_unique_id(r[0], tid, taken)
            taken.add(nid)
            out.append((r[0], nid) + tuple(r[2:]))
    return out

def _is_ticket_file(p):
    return p.is_file() and ".bak" not in p.name and not p.name.startswith(".")


def iter_tickets(root, only_folders=None):
    """폴더 정본 정의 한 곳: 대기·보류·제안함·취소는 맨 위 *.md,
    완료는 하위폴더 포함, 진행중은 <담당>/*.md (_백업 폴더 제외).

    261228 HOT_REPARSE_678: only_folders=(...) 를 주면 그 폴더만 순회한다(기본 None=전부, 옛 동작 그대로)."""
    root = Path(root)
    _only = set(only_folders) if only_folders else None
    for folder in FOLDERS:
        if _only is not None and folder not in _only:
            continue
        d = root / folder
        if d.is_dir():
            if folder == "완료":
                files = d.rglob("*.md")
            elif folder == "보류":
                files = list(d.glob("*.md"))
                for _hsub in ("입구우회", "선행대기", "투자"):
                    _sd = d / _hsub
                    if _sd.is_dir():
                        files.extend(_sd.glob("*.md"))
            else:
                files = d.glob("*.md")
            for p in sorted(files):
                if not _is_ticket_file(p):
                    continue
                sub = p.parent.relative_to(d).as_posix()
                yield folder, folder, "" if sub == "." else sub, p
    if _only is not None and "진행중" not in _only:
        return
    act = root / "진행중"
    if act.is_dir():
        for p in sorted(act.glob("*.md")):
            if _is_ticket_file(p):
                yield "진행중", "진행중", "", p
        for sub in sorted(x for x in act.iterdir()
                          if x.is_dir() and not x.name.startswith("_")):
            for p in sorted(sub.glob("*.md")):
                if _is_ticket_file(p):
                    yield "진행중", "진행중", sub.name, p


PRIORITY_VALUES = {
    "0": "P0", "P0": "P0", "1": "P1", "P1": "P1",
    "2": "P2", "P2": "P2", "3": "P2", "P3": "P3", "5": "P3",
    "URGENT": "P0", "CRITICAL": "P0", "HIGHEST": "P0", "긴급": "P0", "최우선": "P0",
    "HIGH": "P1", "상": "P1", "중": "P2", "LOW": "P3", "하": "P3",
}


def canonical_priority(value):
    return PRIORITY_VALUES.get(str(value if value is not None else "").strip().upper())


def _db_priority(meta, status):
    raw = meta.get("priority", "") or meta.get("prio", "")
    if (status not in ("대기", "진행중") or os.getenv("ENV") == "0"
            or not _arch_flag_on("QDB_PRIORITY_V1")):
        return raw
    # Existing frontmatter folds P0 to 1, keeping its original value here.
    if str(raw).strip() == "1" and canonical_priority(meta.get("priority_raw")) == "P0":
        return "P0"
    return canonical_priority(raw) or "P2"


def _row(folder, status, holder, p, m, id_override=""):
    try:
        mt = p.stat().st_mtime
    except Exception:
        mt = 0
    rel = f"{folder}/{holder + '/' if holder else ''}{p.name}"
    _id = (m.get("id") or "").strip() or id_override or _derive_id(rel)
    return (rel,
            _id, folder, status,
            m.get("owner", ""),
            m.get("claimed_by", "") or (holder if folder == "진행중" else ""),
            _db_priority(m, status),
            m.get("title", ""), m.get("stage", ""), m.get("tier", ""),
            to_iso(m.get("lease_until", "")) or m.get("lease_until", ""),
            to_iso(m.get("resume_after", "")) or m.get("resume_after", ""), mt)



# ---------- 261223-QUEUE-AUTODEP1: 동일 target_file 자동 depends_on 직렬화 ----------
_AUTODEP_FM_RE = re.compile(r'^---\s*$')


def _autodep_norm(s):
    """파일 표기를 하나로 맞춘다. 이름만 있으면 scripts/·dashboard/ 에서 실제 파일을 찾는다."""
    s = s.strip().strip('"').strip("'").replace("\\", "/")
    if not s:
        return ""
    s = s.split()[0] if s.split() else s
    if s.startswith("~/"):
        s = "/home/fred9303/" + s[2:]
    if s.startswith("/"):
        return os.path.normpath(s)
    if "/" in s:
        return os.path.normpath("/home/fred9303/.hermes/" + s)
    # 이름만: scripts → dashboard 순서로 실제 파일 찾기
    for base in ("/home/fred9303/.hermes/scripts", "/home/fred9303/.hermes/services/runtime/dashboard"):
        cand = os.path.join(base, s)
        if os.path.exists(cand):
            return cand
    return s


def _autodep_files(meta, primary_only=False):
    """티켓이 잠그는 파일 집합(정규화). files/target_file/target 만 본다.

    261229 SLOT2: 실제로 존재하는 파일만 본다 — `공유/작업팩/03_큐_감시자_배정.md` 같은 자리표시자·
    미존재 경로(여러 무관 티켓이 똑같이 적는 기본값)가 '같은 파일'로 둔갑해 무관한 선행 depends_on 을
    만들고 대기 티켓을 보류/선행대기에 영구 주차시키던 오탐을 막는다. primary_only=True 면 target_file 만.
    1초 롤백: QUEUE_AUTODEP_FILE_ONLY_V1=0 → 예전처럼 모든 표기 문자열을 그대로 본다.
    """
    out = set()
    file_only = os.environ.get("QUEUE_AUTODEP_FILE_ONLY_V1", "1") != "0"
    keys = ("target_file", "target") if primary_only else ("files", "target_file", "target")
    for key in keys:
        raw = str(meta.get(key) or "").strip()
        if not raw:
            continue
        for s in re.split(r'[,\n]', raw):
            n = _autodep_norm(s)
            if not n:
                continue
            if file_only and not os.path.isfile(n):
                continue
            out.add(n)
    return out


def _autodep_ids(raw):
    return [x for x in re.findall(r"\d{6}(?:-[A-Za-z0-9]+)+", str(raw or ""))]


def _autodep_active(root):
    """대기·진행중의 티켓 목록 [(path, meta)] — 보류·완료는 선행 후보가 아니다."""
    rows = []
    for folder in ("진행중", "대기"):
        base = Path(root) / folder
        if not base.exists():
            continue
        for p in sorted(base.rglob("*.md")):
            if ".bak" in p.name or p.name.startswith("."):
                continue
            m = parse_meta(p)
            if not m.get("id"):
                continue
            rows.append((p, m, folder))
    return rows


def _autodep_write(path, dep_id):
    """frontmatter 첫 블록 끝에 depends_on 한 줄을 끼워 넣는다. 이미 있으면 안 한다."""
    try:
        txt = path.read_text(encoding="utf-8", errors="ignore")
    except Exception:
        return False
    if not txt.startswith("---"):
        return False
    end = txt.find("\n---", 3)
    if end < 0:
        return False
    head = txt[:end]
    if re.search(r'^depends_on\s*:', head, re.M):
        return False
    new = head + f'\ndepends_on: "{dep_id}"' + txt[end:]
    try:
        path.write_text(new, encoding="utf-8")
        return True
    except Exception:
        return False


def autodep(root=DEFAULT_ROOT, dry_run=False):
    """같은 파일을 잡은 대기 티켓에 선행 티켓 depends_on 을 자동 부착한다.

    QUEUE_AUTODEP_V1=0 이면 아무것도 하지 않는다(즉시 롤백 스위치).
    이미 depends_on 이 있는 티켓은 손대지 않는다(수동 선언 보존).
    자기 참조·순환(A→B→A)은 넣지 않는다.
    """
    if os.environ.get("QUEUE_AUTODEP_V1", "1") == "0":
        return {"enabled": False, "attached": []}
    try:
        rows = _autodep_active(root)
    except Exception:
        return {"enabled": True, "attached": [], "error": "scan_failed"}
    # id -> meta, id -> files
    by_id = {str(m.get("id")).strip(): (p, m, f) for p, m, f in rows}
    deps_of = {}
    for p, m, f in rows:
        deps_of[str(m.get("id")).strip()] = set(_autodep_ids(m.get("depends_on")))
    attached = []
    # 진행중(선행) → 대기(후행) 순서로 본다. 후행은 대기 폴더만.
    for p, m, folder in rows:
        if folder != "대기":
            continue
        tid = str(m.get("id")).strip()
        if str(m.get("depends_on") or "").strip():
            continue
        mine = _autodep_files(m)
        if not mine:
            continue
        # 나보다 먼저 존재하는(=created 또는 id 순) 활성 티켓 중 겹치는 것
        _umbrella_skip = os.environ.get("QUEUE_AUTODEP_PRIMARY_V1", "1") != "0"
        _inprog_only = os.environ.get("QUEUE_AUTODEP_INPROGRESS_ONLY_V1", "1") != "0"
        preds = []
        for op, om, of in rows:
            oid = str(om.get("id")).strip()
            if oid == tid:
                continue
            # 261229 SLOT2: 부모(우산) 티켓은 자식 조각을 종합하는 티켓 — 파일을 쥐고 직렬화하는 선행이 아니다.
            if _umbrella_skip and (oid.upper().endswith("-PARENT") or "부모 티켓" in str(om.get("title") or "")):
                continue
            # 이미 다른 선행에 매인 티켓은 선행 후보로 쓰지 않는다(체인 꼬임 방지)
            if str(om.get("depends_on") or "").strip():
                continue
            # 261229 SLOT2: '지금 이 파일을 쥐고 있는' 진행중 티켓만 선행으로 본다.
            #   대기끼리 줄 세우는 depends_on(대기 A→대기 B)은 무기한 선행대기 주차·메타 의존 사슬로
            #   무관한 티켓까지 막았다(실측: 58건 선행대기·그 중 20건 모표행/자리표시자 오탐).
            #   두 대기 티켓의 같은 파일 충돌은 선점(claim) 시 파일 잠금이 이미 막는다.
            #   롤백(1초): QUEUE_AUTODEP_INPROGRESS_ONLY_V1=0 → 예전처럼 대기 티켓도 선행으로 본다.
            if _inprog_only and of != "진행중":
                continue
            if _umbrella_skip and of != "진행중":
                ov = _autodep_files(om, primary_only=True) & mine
            else:
                ov = _autodep_files(om) & mine
            if ov:
                preds.append((oid, of, str(om.get("created") or "")))
        if not preds:
            continue
        # 자기 참조·순환 배제: 선행이 나를 (직접·간접으로) 기다리면 그 선행은 버린다
        def _waits_on(a, target, seen=None):
            seen = seen or set()
            if a in seen:
                return False
            seen.add(a)
            for d in deps_of.get(a, set()):
                if d == target or _waits_on(d, target, seen):
                    return True
            return False
        cand = [x for x in preds if x[0] != tid and not _waits_on(x[0], tid)]
        if not cand:
            continue
        # 진행중(지금 파일을 쥔 티켓)은 언제 만들어졌든 선행이다.
        # 대기 쪽은 나보다 먼저 생긴 것만 선행으로 본다(순환 원천 차단).
        my_key = (str(m.get("created") or ""), tid)
        cand = [x for x in cand if x[1] == "진행중" or (x[2] or "", x[0]) < my_key]
        if not cand:
            continue
        # 진행중인 선행을 우선하고, 그다음 먼저 만들어진 것 하나만 건다
        cand.sort(key=lambda x: (0 if x[1] == "진행중" else 1, x[2] or "", x[0]))
        dep_id = cand[0][0]
        if dry_run:
            attached.append({"id": tid, "depends_on": dep_id})
            continue
        if _autodep_write(p, dep_id):
            attached.append({"id": tid, "depends_on": dep_id})
            deps_of.setdefault(tid, set()).add(dep_id)
    return {"enabled": True, "attached": attached}

def sync(root=DEFAULT_ROOT, db=DB_PATH):
    sync_start = time.time()
    _ents = list(iter_tickets(root))
    _rels = [f"{f}/{h + '/' if h else ''}{p.name}" for f, s, h, p in _ents]
    _ids = resolve_ids(_rels)
    rows = [_row(f, s, h, p, parse_meta(p), id_override=_ids.get(f"{f}/{h + '/' if h else ''}{p.name}", ""))
            for f, s, h, p in _ents]
    rows = [r for r in rows if not _prod_fixture(db, r[0], r[1])]
    rows = canonicalize_rows(rows)
    # 261225-QDB-PROP-META 0원 검증: 제안함은 제목 없는 행이 0건이어야 한다.
    assert not [r[0] for r in rows if r[2] == "제안함" and not (r[7] or "").strip()], "제안함 title 누락"
    con = connect(db)
    try:
        old = {r[0]: r for r in con.execute(
            "SELECT filename,id,folder,claimed_by,updated_at FROM tickets")}
        new_names = {r[0] for r in rows}
        # 수집 중 mirror() 로 갱신된 행(updated_at>=sync_start)은 최신 전이라
        # 옛 수집본으로 덮거나 유령 아카이브하지 않고 그대로 남긴다.
        recent = {n for n, r in old.items()
                  if float(r[4] or 0) >= sync_start}
        ghosts = [old[n] for n in sorted(set(old) - new_names - recent)]
        keep_rows = []
        if recent:
            keep_rows = [r for r in con.execute("SELECT * FROM tickets")
                         if r[0] in recent]
            rows = canonicalize_rows([r for r in rows if r[0] not in recent] + keep_rows)
        changed = bool(ghosts) or len(old) != len(rows) or any(
            r[0] not in old or old[r[0]][1] != r[1] or old[r[0]][2] != r[2]
            or old[r[0]][3] != r[5] for r in rows)
        with con:
            for g in ghosts:
                con.execute("INSERT INTO ghost_archive VALUES (?,?,?,?,?)",
                            (time.time(), g[0], g[1], g[2], g[3]))
            con.execute("DELETE FROM tickets")
            con.executemany(
                "INSERT OR REPLACE INTO tickets VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)", rows)
            if changed:
                _ev_d = f"{len(rows)}건 적재 root={root} 유령아카이브={len(ghosts)}"
                if not _event_idem_dup(con, "sync", "", _ev_d):
                    _insert_event(con, time.time(), "sync", "", _ev_d)
        try:
            _ad = autodep(root)
        except Exception:
            _ad = None
        return len(rows)
    finally:
        con.close()


# 261225-P1-QUEUE-TRANSITION-LOOP-FIX: transition 이벤트 멱등 가드.
# 같은 (ticket_id, kind='transition', detail) 이 반복 기록되면 1,596회 폭주 루프가 된다.
# TRANS_LOOP_FIX_V1=0 이면 1초 롤백(예전처럼 모두 기록).
def _trans_loop_fix_on():
    return _arch_flag_on("TRANS_LOOP_FIX_V1")


def _is_dup_transition(con, tid, detail, folder="", generation=None):
    """이미 같은 전이가 기록돼 있으면 True.
    - 빈 ticket_id: 같은 detail 의 transition 이 한 번이라도 있으면 중복
    - ticket_id 있음: 이 티켓의 직전 transition 이 같은 detail 이거나,
      같은 id 가 이미 같은 폴더(상태)로 거울에 있으면 중복(중복 사본 파일이
      번갈아 mirror 되는 A/B 루프까지 차단)
    - 261227-03 QDB_GEN_IDEM_V1=1: 세대(generation)가 다르면 다른 시도이므로
      직전 detail·반복 횟수 비교는 '같은 세대' 이벤트끼리만 한다.
    """
    if not _trans_loop_fix_on():
        return False
    tid = (tid or "").strip()
    if not tid:
        return con.execute(
            "SELECT 1 FROM events WHERE kind='transition' "
            "AND (ticket_id='' OR ticket_id IS NULL) AND detail=? LIMIT 1",
            (detail,)).fetchone() is not None
    gen_on = _gen_idem_on()
    g = str(generation or "") if gen_on else ""
    if gen_on:
        try:
            last = con.execute(
                "SELECT detail, COALESCE(generation,'') FROM events "
                "WHERE kind='transition' AND ticket_id=? ORDER BY seq DESC LIMIT 1",
                (tid,)).fetchone()
        except sqlite3.OperationalError:  # generation 열 없음 → 예전 조회
            gen_on = False
            last = con.execute(
                "SELECT detail FROM events WHERE kind='transition' AND ticket_id=? "
                "ORDER BY seq DESC LIMIT 1", (tid,)).fetchone()
        if last is not None and last[0] == detail and ((not gen_on) or str(last[1] or "") == g):
            return True
    else:
        last = con.execute(
            "SELECT detail FROM events WHERE kind='transition' AND ticket_id=? "
            "ORDER BY seq DESC LIMIT 1", (tid,)).fetchone()
        if last is not None and last[0] == detail:
            return True
    if folder:
        row = con.execute(
            "SELECT 1 FROM tickets WHERE id=? AND folder=? LIMIT 1",
            (tid, folder)).fetchone()
        if row is not None:
            return True
    # 같은 detail 이 이미 2번 이상 기록됐으면 A↔B 로 번갈아 되돌아오는 루프
    # (예: 같은 id 의 중복 사본이 취소/와 완료/에 동시에 있어 번갈아 mirror).
    # 정상적인 첫 전이·첫 반납은 기록되고, 3번째 반복부터 멈춘다.
    if gen_on:
        cnt = con.execute(
            "SELECT COUNT(*) FROM events WHERE kind='transition' "
            "AND ticket_id=? AND detail=? AND COALESCE(generation,'')=?",
            (tid, detail, g)).fetchone()[0]
    else:
        cnt = con.execute(
            "SELECT COUNT(*) FROM events WHERE kind='transition' "
            "AND ticket_id=? AND detail=?", (tid, detail)).fetchone()[0]
    if cnt >= 2:
        return True
    return False


def _seen_transition(con, tid, detail):
    """같은 (kind='transition', ticket_id, detail) 이 이미 한 번이라도 있었는지."""
    if not _trans_loop_fix_on():
        return False
    if (tid or "").strip():
        row = con.execute(
            "SELECT 1 FROM events WHERE kind='transition' AND ticket_id=? AND detail=? LIMIT 1",
            (tid, detail)).fetchone()
    else:
        row = con.execute(
            "SELECT 1 FROM events WHERE kind='transition' "
            "AND (ticket_id='' OR ticket_id IS NULL) AND detail=? LIMIT 1",
            (detail,)).fetchone()
    return row is not None




# 261225-ADVICE17: 이벤트 멱등키 (ticket_id, stage, minute_bucket)
# 같은 분(minute bucket) 안에 같은 (kind, ticket_id, detail) 이벤트가 또 들어오면 버린다.
# 1초 롤백: EVENT_IDEM_V1=0.
def _event_idem_on():
    return _arch_flag_on("EVENT_IDEM_V1")


# 261227-03 QDB_GEN_IDEM_V1: 세대별 이벤트 멱등키.
#   같은 티켓이라도 작업 세대(lease_token/attempt/generation 또는 claimed_by@claimed_at)가
#   다르면 새 시도이므로, 같은 분 버킷의 같은 detail 이벤트라도 중복으로 버리지 않는다.
#   1초 롤백: QDB_GEN_IDEM_V1=0 → 예전처럼 (kind,ticket_id,detail,분버킷)만 비교.
def _gen_idem_on():
    return _arch_flag_on("QDB_GEN_IDEM_V1")


def _gen_holder_fix_on():
    """261228 BUNDLE-C(독립감사 세대 분리): lease_token 이 현재 holder/claimed_by 와 다르면
    이전 작업자의 낡은 세대로 보고 claim:<holder>@<claimed_at> 세대를 기록한다.
    261230 보물A-1: 기본 ON(QDB_GEN_HOLDER_V1 기본=1). 롤백(1초): QDB_GEN_HOLDER_V1=0 → 종전 동작 그대로."""
    return _arch_flag_on("QDB_GEN_HOLDER_V1")   # 261230 L5-B: flag_registry 경유


def event_generation(meta, holder=""):
    """티켓 머리말(meta)에서 작업 세대 표기를 뽑는다. 세대 신호가 없으면 ''. """
    if isinstance(meta, dict):
        cb = str(meta.get("claimed_by") or "").strip() or str(holder or "").strip()
        ca = str(meta.get("claimed_at") or "").strip()
        for k in ("lease_token", "attempt", "generation", "gen"):
            v = str(meta.get(k) or "").strip()
            if v:
                if k == "lease_token" and _gen_holder_fix_on() and cb:
                    _lease_worker = v.split(":", 1)[0].strip()
                    if _lease_worker and _lease_worker != cb:
                        # 낡은 임대 토큰(이전 작업자) — 실제 holder/claimed_by 를 세대로 기록
                        return ("claim:%s@%s" % (cb, ca)) if (cb or ca) else ""
                return k + ":" + v
        if cb or ca:
            return "claim:%s@%s" % (cb, ca)
    return ""


def _insert_event(con, ts, kind, ticket_id, detail, generation=""):
    """events 1건 적재. QDB_GEN_IDEM_V1=1 이면 generation 열과 함께, 열이 없으면 4열로 폴백."""
    if _gen_idem_on():
        try:
            con.execute(
                "INSERT INTO events(ts,kind,ticket_id,detail,generation) VALUES (?,?,?,?,?)",
                (ts, kind, ticket_id, detail, str(generation or "")))
            return True
        except sqlite3.OperationalError:
            pass
    con.execute("INSERT INTO events(ts,kind,ticket_id,detail) VALUES (?,?,?,?)",
                (ts, kind, ticket_id, detail))
    return True


def event_idem_key(ticket_id, stage, ts=None, bucket_sec=60, generation=None):
    """이벤트 멱등키 — (ticket_id, stage, minute_bucket[, generation]).
    QDB_GEN_IDEM_V1=1 이고 세대가 있으면 4번째 항목으로 세대를 붙여 다른 세대와 구분한다."""
    b = int(float(ts if ts is not None else time.time()) // bucket_sec)
    key = (str(ticket_id or "").strip(), str(stage or "").strip(), b)
    g = str(generation or "").strip()
    if _gen_idem_on() and g:
        return key + (g,)
    return key


def _event_idem_dup(con, kind, ticket_id, detail, ts=None, bucket_sec=60, generation=None):
    """같은 분 버킷에 같은 (kind, ticket_id, detail[, generation]) 이벤트가 이미 있으면 True.
    QDB_GEN_IDEM_V1=1 이면 같은 세대의 이벤트끼리만 중복으로 본다(새 세대 유실 0)."""
    if not _event_idem_on():
        return False
    ts = float(ts if ts is not None else time.time())
    lo = (int(ts // bucket_sec)) * bucket_sec
    try:
        if _gen_idem_on():
            row = con.execute(
                "SELECT 1 FROM events WHERE kind=? AND ticket_id=? AND detail=? "
                "AND ts>=? AND ts<? AND COALESCE(generation,'')=? LIMIT 1",
                (str(kind or ""), str(ticket_id or ""), str(detail or ""),
                 lo, lo + bucket_sec, str(generation or ""))).fetchone()
        else:
            row = con.execute(
                "SELECT 1 FROM events WHERE kind=? AND ticket_id=? AND detail=? "
                "AND ts>=? AND ts<? LIMIT 1",
                (str(kind or ""), str(ticket_id or ""), str(detail or ""),
                 lo, lo + bucket_sec)).fetchone()
        return row is not None
    except Exception:
        return False


def selftest_event_idem():
    """단위 체크: 같은 분 중복=True, 다음 분=False, 다른 티켓=False, 다른 세대=False."""
    import tempfile
    fd, sp = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    os.remove(sp)
    con = connect(sp)
    try:
        t0 = 1798200000.0
        pre = _event_idem_dup(con, "transition", "T1", "대기 → 진행중", t0)
        con.execute("INSERT INTO events(ts,kind,ticket_id,detail) VALUES (?,?,?,?)",
                    (t0, "transition", "T1", "대기 → 진행중"))
        r1 = _event_idem_dup(con, "transition", "T1", "대기 → 진행중", t0 + 20)
        r2 = _event_idem_dup(con, "transition", "T1", "대기 → 진행중", t0 + 61)
        r3 = _event_idem_dup(con, "transition", "T2", "대기 → 진행중", t0 + 20)
        kb = event_idem_key("T1", "transition", t0)[2] == int(t0 // 60)
        # 261227-03 세대별: 같은 세대는 중복, 다른 세대(재선점 새 시도)는 중복 아님
        g1_before = _event_idem_dup(con, "transition", "T9", "진행중 x", t0 + 1,
                                    generation="claim:A@1")
        _insert_event(con, t0 + 1, "transition", "T9", "진행중 x", "claim:A@1")
        g1_same = _event_idem_dup(con, "transition", "T9", "진행중 x", t0 + 5,
                                  generation="claim:A@1")
        g2_new = _event_idem_dup(con, "transition", "T9", "진행중 x", t0 + 10,
                                 generation="claim:B@2")
        kg = event_idem_key("T9", "transition", t0, generation="claim:B@2")
        if _gen_idem_on():
            gen_ok = (g1_before is False and g1_same is True and g2_new is False and len(kg) == 4)
        else:
            # 롤백 모드: 세대를 무시하고 같은 분이면 중복으로 본다(예전 동작)
            gen_ok = (g1_before is False and g1_same is True and g2_new is True and len(kg) == 3)
        ok = (pre is False and r1 is True and r2 is False and r3 is False and kb and gen_ok)
        print(json.dumps({"same_minute_dup": r1, "next_minute": r2,
                          "other_ticket": r3, "key_bucket_ok": kb,
                          "gen_same_dup": g1_same, "gen_new_kept": g2_new is False,
                          "gen_ok": gen_ok, "ok": ok},
                         ensure_ascii=False))
        return ok
    finally:
        con.close()
        try:
            os.remove(sp)
        except OSError:
            pass


def mirror(rel_path, meta, folder="", holder="", db=DB_PATH, return_status=False):
    """상태 전이 1건을 즉시 반영. 같은 상태 반복 기록은 이벤트를 남기지 않는다.

    261230-P0-1(QB_TRANSITION_SAFE_V1): return_status=True 이면 bool 대신 상태 문자열
    ok|skip_no_db|skip_mode|fail 을 돌려준다(DB 부재·active/drain 의도 중단·실패 구분).
    기본값 False 는 예전과 똑같이 bool 을 돌려준다."""
    def _msr(_st):
        return _st if return_status else (_st == "ok")
    if not Path(db).exists():
        return _msr("skip_no_db")
    if _prod_fixture(db, rel_path, meta.get("id")):
        return _msr("fail")
    try:
        con = connect(db)
        try:
            rel = str(rel_path)
            tid = str(meta.get("id") or "").strip() or _derive_id(rel_path)
            new = (rel, tid, folder, folder,
                   meta.get("owner", ""), meta.get("claimed_by", "") or holder,
                   _db_priority(meta, folder),
                   meta.get("title", ""), meta.get("stage", ""), meta.get("tier", ""),
                   to_iso(meta.get("lease_until", "")) or meta.get("lease_until", ""),
                   to_iso(meta.get("resume_after", "")) or meta.get("resume_after", ""),
                   time.time())
            cur = con.execute(
                "SELECT filename,id,folder,status,owner,claimed_by,title "
                "FROM tickets WHERE filename=?", (rel,)).fetchone()
            same = bool(cur) and tuple(cur) == (new[0], new[1], new[2], new[3],
                                                new[4], new[5], new[7])
            detail = f"{folder} {rel}"
            gen = event_generation(meta, holder) if _gen_idem_on() else ""
            dup_evt = False
            if not same:
                dup_evt = _is_dup_transition(con, new[1], detail, folder, generation=gen)
            # DO_NOT_ENABLE_WITHOUT_APPROVAL: 대형 전환 스위치 — 자문 대기 중(코덱스·제미나이 회신 전 금지), 켜면 queue.db 미러(DELETE+INSERT)가 멈춤
            _gfm = (os.environ.get("GIGAFACTORY_V2") == "1" and con.execute("SELECT 1 FROM sqlite_master WHERE name='gf_control'").fetchone() and con.execute("SELECT mode FROM gf_control WHERE singleton=1").fetchone()[0] in ("active","drain"))
            if _gfm: return _msr("skip_mode")
            with con:
                con.execute("DELETE FROM tickets WHERE filename=?", (rel,))
                if tid:
                    # 261229-STRUCT4-TRUTH: 같은 id 사본이 두 자리에 실물로 있으면
                    # (완료 사본+재발행 대기 등) 거울이 한쪽 행을 지워 숫자 갈림이
                    # 영원히 안 닫혔다(guard flip-flop). 실물이 사라진 옛 자리 행만
                    # 지운다(정상 전이 청소는 그대로). 롤백: QDB_MIRROR_DUPID_V1=0
                    if _arch_flag_on("QDB_MIRROR_DUPID_V1"):
                        for (_o,) in con.execute(
                                "SELECT filename FROM tickets WHERE id=? AND filename!=?",
                                (tid, rel)).fetchall():
                            if not (DEFAULT_ROOT / _o).is_file():
                                con.execute("DELETE FROM tickets WHERE filename=?", (_o,))
                    else:
                        con.execute("DELETE FROM tickets WHERE id=? AND filename!=?",
                                    (tid, rel))
                skip_insert = False
                if _canonical_on() and tid:
                    _others = con.execute(
                        "SELECT filename,folder,status,title,updated_at FROM tickets "
                        "WHERE id=? AND filename!=?", (tid, rel)).fetchall()
                    if _others:
                        try:
                            _mt = (DEFAULT_ROOT / rel).stat().st_mtime
                        except Exception:
                            _mt = time.time()
                        _new_rank = _canon_rank(rel, folder, folder, _mt)
                        _taken = {r[0] for r in con.execute("SELECT id FROM tickets")}
                        for _o in _others:
                            # 261229-QDB-MIRROR-MTIME: 정본 순위는 canonicalize_rows 와 같은 파일 mtime 으로.
                            # DB updated_at(거울 시각=지금)으로 매기면 방금 거울된 상대가 늘 최신으로 보여
                            # id 충돌 쌍이 매 회차 맞바뀌어 guard 가 영원히 수렴하지 못했다.
                            try:
                                _o_mt = (DEFAULT_ROOT / _o[0]).stat().st_mtime
                            except Exception:
                                _o_mt = _o[4]
                            _o_rank = _canon_rank(_o[0], _o[1], _o[2], _o_mt)
                            if (_o[3] or "").strip() == (new[7] or "").strip():
                                if _o_rank <= _new_rank:
                                    skip_insert = True  # 기존 정본 유지, 이 파일은 거울
                                else:
                                    con.execute("INSERT INTO ghost_archive VALUES (?,?,?,?,?)",
                                                (time.time(), _o[0], tid, _o[1], ""))
                                    con.execute("DELETE FROM tickets WHERE filename=?", (_o[0],))
                            elif _o_rank < _new_rank:
                                _nid = _derived_unique_id(rel, tid, _taken)
                                _taken.add(_nid)
                                new = (new[0], _nid) + tuple(new[2:])
                            else:
                                _nid = _derived_unique_id(_o[0], tid, _taken)
                                _taken.add(_nid)
                                con.execute("UPDATE tickets SET id=? WHERE filename=?",
                                            (_nid, _o[0]))
                # 261229-COST3-CANON-IDEM: canonical 분기에서 new[1] 이 파생 id 로 바뀐 뒤
                #   same·dup_evt 를 원본 id 기준으로 두면, 행이 이미 있어도 매번 새 전이로
                #   오인하고 파생 id 이벤트 중복검사가 원본 id 이력만 보게 돼 무한 반복된다.
                #   최종 new[1] 로 다시 계산한다. 롤백: QDB_MIRROR_CANON_IDEM_V1=0.
                if _arch_flag_on("QDB_MIRROR_CANON_IDEM_V1"):
                    same = bool(cur) and tuple(cur) == (new[0], new[1], new[2], new[3],
                                                        new[4], new[5], new[7])
                    dup_evt = False if same else _is_dup_transition(con, new[1], detail, folder, generation=gen)
                if not skip_insert:
                    con.execute(
                        "INSERT OR REPLACE INTO tickets VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)",
                        new)
                if not skip_insert and not same and not dup_evt:
                    # 직전 이벤트와 같은 내용·2초 이내면 중복으로 보고 남기지 않는다
                    if _gen_idem_on():
                        last = con.execute(
                            "SELECT ts,kind,ticket_id,detail,COALESCE(generation,'') FROM events "
                            "ORDER BY seq DESC LIMIT 1").fetchone()
                        _last_same_gen = bool(last) and str(last[4] or "") == gen
                    else:
                        last = con.execute(
                            "SELECT ts,kind,ticket_id,detail FROM events "
                            "ORDER BY seq DESC LIMIT 1").fetchone()
                        _last_same_gen = True
                    if not (last and last[1] == "transition"
                            and last[2] == new[1] and last[3] == detail
                            and _last_same_gen
                            and time.time() - float(last[0] or 0) <= 2
                            and not _event_idem_dup(con, "transition", new[1], detail, generation=gen)):
                        _insert_event(con, time.time(), "transition", new[1], detail, gen)
        finally:
            con.close()
        return _msr("ok")
    except Exception:
        return _msr("fail")


def remove(rel_path, db=DB_PATH):
    """261219-270: 추적 폴더를 떠난 티켓(보류_중복정리 등)의 거울 행 제거.
    행은 ghost_archive에 남기고 transition 이벤트를 적는다. 같은 id의 다른
    경로 행(진행중 원본 등)은 건드리지 않는다."""
    if not Path(db).exists():
        return False
    try:
        con = connect(db)
        try:
            rel = str(rel_path)
            cur = con.execute(
                "SELECT filename,id,folder,claimed_by FROM tickets WHERE filename=?",
                (rel,)).fetchone()
            if not cur:
                return False
            detail = f"제외 {rel}"
            with con:
                con.execute("INSERT INTO ghost_archive VALUES (?,?,?,?,?)",
                            (time.time(), cur[0], cur[1], cur[2], cur[3]))
                con.execute("DELETE FROM tickets WHERE filename=?", (rel,))
                if not _seen_transition(con, cur[1], detail) and not _event_idem_dup(con, "transition", cur[1], detail):
                    _insert_event(con, time.time(), "transition", cur[1], detail)
            return True
        finally:
            con.close()
    except Exception:
        return False


def dedupe_events(db=DB_PATH, window=2.0):
    """2초 이내 동일 키 중복 이벤트를 아카이브로 옮긴다. (남긴 수, 옮긴 수)"""
    con = connect(db)
    try:
        rows = con.execute(
            "SELECT seq,ts,kind,ticket_id,detail FROM events ORDER BY seq").fetchall()
        last, dup_seqs = {}, []
        for seq, ts, kind, tid, detail in rows:
            k = (kind, tid, detail)
            if k in last and float(ts or 0) - last[k] <= window:
                dup_seqs.append(seq)
            else:
                last[k] = float(ts or 0)
        with con:
            for seq in dup_seqs:
                con.execute(
                    "INSERT INTO events_dup_archive "
                    "SELECT seq,ts,kind,ticket_id,detail,? FROM events WHERE seq=?",
                    (time.time(), seq))
                con.execute("DELETE FROM events WHERE seq=?", (seq,))
        return len(rows) - len(dup_seqs), len(dup_seqs)
    finally:
        con.close()


def folder_rows(root=DEFAULT_ROOT):
    _ents = list(iter_tickets(Path(root)))
    _rels = [f"{f}/{h + '/' if h else ''}{p.name}" for f, s, h, p in _ents]
    _ids = resolve_ids(_rels)
    _tuples = [_row(f, s, h, p, parse_meta(p), id_override=_ids.get(f"{f}/{h + '/' if h else ''}{p.name}", ""))
               for f, s, h, p in _ents]
    return {r[0]: {"filename": r[0], "id": r[1], "folder": r[2], "status": r[3],
                   "owner": r[4], "claimed_by": r[5], "title": r[7]}
            for r in canonicalize_rows(_tuples)}


# 261228 QDB_ROWS_FAST_V1(=0 롤백): db_rows 결과를 (db·WAL mtime_ns/size/ino) 서명으로 캐시.
#   - 서명이 그대로면 3,930행 재조회(매회 tickets 294쪽 스캔 ~27ms CPU) 생략, 새 dict 사본 반환.
#   - 서명이 바뀌면(다른 프로세스 commit → -wal 크기/mtime 변경 포함) 원본 그대로 재조회.
#   - 반환형·값은 OFF(QDB_ROWS_FAST_V1=0)와 100% 동일: {filename: {7개 컬럼}} 새 dict.
_QDB_ROWS_CACHE = (None, None)  # (cache_key, rows) — 한 번에 바꿔 끼우는 튜플


def _rows_fast_on():
    return _arch_flag_on("QDB_ROWS_FAST_V1")


def _rows_cache_key(db):
    key = [str(db)]
    for p in (str(db), str(db) + "-wal"):
        try:
            st = os.stat(p)
            key.append((st.st_ino, st.st_size, st.st_mtime_ns, st.st_ctime_ns))
        except OSError:
            key.append(None)
    return tuple(key)


def db_rows(db=DB_PATH):
    global _QDB_ROWS_CACHE
    if not Path(db).exists() or Path(db).stat().st_size == 0:
        raise FileNotFoundError(f"queue.db 없음: {db}")
    fast = _rows_fast_on()
    if fast:
        ck = _rows_cache_key(db)
        ckey, cached = _QDB_ROWS_CACHE
        if ckey == ck and cached is not None:
            return {k: dict(v) for k, v in cached.items()}
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    try:
        if fast:
            rows = {}
            for r in con.execute(
                    "SELECT filename,id,folder,status,owner,claimed_by,title FROM tickets"):
                rows[r[0]] = {"filename": r[0], "id": r[1], "folder": r[2],
                              "status": r[3], "owner": r[4], "claimed_by": r[5],
                              "title": r[6]}
        else:
            con.row_factory = sqlite3.Row
            rows = {r["filename"]: dict(r) for r in con.execute(
                "SELECT filename,id,folder,status,owner,claimed_by,title FROM tickets")}
    finally:
        con.close()
    if fast:
        _QDB_ROWS_CACHE = (ck, rows)
        return {k: dict(v) for k, v in rows.items()}
    return rows


def check(root=DEFAULT_ROOT, db=DB_PATH, limit=20):
    folder = folder_rows(root)
    mirror_rows = db_rows(db)
    missing = sorted(set(folder) - set(mirror_rows))
    extra = sorted(set(mirror_rows) - set(folder))
    changed = []
    for rel in sorted(set(folder) & set(mirror_rows)):
        diff = {k: [folder[rel].get(k, ""), mirror_rows[rel].get(k, "")]
                for k in ("id", "folder", "status", "owner", "claimed_by", "title")
                if str(folder[rel].get(k, "")) != str(mirror_rows[rel].get(k, ""))}
        if diff:
            changed.append({"filename": rel, "diff": diff})
    from collections import Counter
    _id_cnt = Counter(v["id"] for v in mirror_rows.values() if v.get("id"))
    _dup_groups = sum(1 for n in _id_cnt.values() if n > 1)
    return {"dup_id_groups": _dup_groups,
            "dup_extra_rows": sum(n - 1 for n in _id_cnt.values() if n > 1),
            "folder_count": len(folder), "db_count": len(mirror_rows),
            "folder_by": dict(Counter(v["folder"] for v in folder.values())),
            "db_by": dict(Counter(v["folder"] for v in mirror_rows.values())),
            "mismatch_count": len(missing) + len(extra) + len(changed),
            "missing_in_db": missing[:limit], "missing_in_db_count": len(missing),
            "extra_in_db": extra[:limit], "extra_in_db_count": len(extra),
            "changed": changed[:limit], "changed_count": len(changed)}


def reconcile(root=DEFAULT_ROOT, db=DB_PATH):
    before = check(root, db)
    if before["mismatch_count"]:
        sync(Path(root), Path(db))
    after = check(root, db)
    return {"before_mismatch": before["mismatch_count"], "after": after}


def counts(db=DB_PATH):
    if not Path(db).exists() or Path(db).stat().st_size == 0:
        return {}
    con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    try:
        if not _canonical_on():
            return {s: n for s, n in con.execute(
                "SELECT status, count(*) FROM tickets GROUP BY status")}
        _rows = [(r[0], r[1], r[2], r[3], "", "", "", r[4], "", "", "", "", r[5])
                 for r in con.execute(
                     "SELECT filename,id,folder,status,title,updated_at FROM tickets")]
        from collections import Counter
        return dict(Counter(r[3] for r in canonicalize_rows(_rows)))
    finally:
        con.close()


# ---------- 261219-270 후속A: 워커 우회 이동 감지 + 자동 대조 ----------
# queue_board 밖 워커/에이전트가 티켓 파일을 직접 mv 하면 거울이 어긋난다
# (건당 누락1+유령1). hq 5분 묶음(실제 15분+지터) 대조만으로는 그 사이
# 불일치가 수십 건 쌓여 폴더 보기 전환 조건(연속 0)을 영원히 못 채운다.
# guard 는 2분 cron 으로: 감지 → 행 단위 자동 대조(전량 sync 아님) →
# 이력 jsonl 적재. before==0 연속 횟수가 폴더 보기 전환의 판정 근거다.
GUARD_HISTORY = HERMES_HOME / "state/queue_bypass_history.jsonl"
GUARD_RECENT_SEC = 10.0  # 전이 진행 중(_transition_move 중간) 행은 건드리지 않음
GUARD_SETTLE_SEC = float(os.environ.get("QUEUE_GUARD_SETTLE_SEC", "3.0"))


def _mismatch_keys(chk):
    return (set(chk["missing_in_db"]) | set(chk["extra_in_db"])
            | {c["filename"] for c in chk["changed"]})


def _rel_folder_holder(rel):
    parts = rel.split("/")
    folder = parts[0]
    holder = parts[1] if folder == "진행중" and len(parts) > 2 else ""
    return folder, holder


def _gen_guard_on():
    """261227-10 QDB_GEN_GUARD_V1(=0 롤백): guard 복구 대상 세대/시각 비교."""
    return _arch_flag_on("QDB_GEN_GUARD_V1")


def guard(root=DEFAULT_ROOT, db=DB_PATH, dry_run=False, history=GUARD_HISTORY):
    root, db = Path(root), Path(db)
    scan_ts = time.time()
    before = check(root, db, limit=100000)
    # 2026-12-22 A담당 판정 정상화: check 는 폴더 스캔→DB 스캔 비원자라
    # 정상 선점/전이(관문 거울까지 수 ms~수 초)와 신규 생성, 감시자(1~2초)
    # 대조가 스냅샷에 걸리면 before>0 으로 연속0 이 영원히 안 쌓였다
    # (실측 107회 중 before0 55회, 최대 연속 11). settle 뒤 재확인해
    # 두 번 다 어긋난 것만 settled_before 로 세고 연속 판정은 이걸로 한다.
    # guard 개입 없이 스스로 수렴하면 정상, settle 뒤에도 남으면 우회/누락.
    settled = before
    if before["mismatch_count"]:
        time.sleep(GUARD_SETTLE_SEC)
        scan_ts = time.time()
        settled = check(root, db, limit=100000)
    raw_keys = _mismatch_keys(before)
    settled_keys = raw_keys & _mismatch_keys(settled)
    settled_before = len(settled_keys)
    raw_before = before["mismatch_count"]
    transient = len(raw_keys - settled_keys)
    before = settled  # 고치는 대상은 최신 스냅샷
    missing = before["missing_in_db"]
    extra = before["extra_in_db"]
    changed = [c["filename"] for c in before["changed"]]
    # 우회 이동 쌍: 같은 파일명이 누락(새 자리)과 유령(옛 자리)에 동시 존재
    extra_by_name = {}
    for rel in extra:
        extra_by_name.setdefault(rel.rsplit("/", 1)[-1], []).append(rel)
    bypass_pairs = [{"from": extra_by_name[rel.rsplit("/", 1)[-1]][0], "to": rel}
                    for rel in missing
                    if rel.rsplit("/", 1)[-1] in extra_by_name]
    fixed = {"mirrored": 0, "removed": 0, "skipped_recent": 0, "skipped_newer": 0}
    if not dry_run and before["mismatch_count"]:
        now = time.time()
        gen_guard = _gen_guard_on()
        # 유령 행 중 방금 갱신된 것은 전이 진행 중일 수 있어 다음 회차로 미룬다
        recent_extra = set()
        db_upd = {}
        try:
            con = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
            recent_extra = {r[0] for r in con.execute(
                "SELECT filename FROM tickets WHERE updated_at>=?",
                (now - GUARD_RECENT_SEC,))}
            if gen_guard:
                db_upd = {r[0]: float(r[1] or 0) for r in con.execute(
                    "SELECT filename, updated_at FROM tickets")}
            con.close()
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
        for rel in missing + changed:
            fp = root / rel
            try:
                f_mtime = fp.stat().st_mtime
                if now - f_mtime < 2.0:
                    fixed["skipped_recent"] += 1
                    continue
            except Exception:
                continue
            if gen_guard:
                # 261227-10: 스캔보다 나중에 갱신된 거울 세대나, 파일보다 새 최근 거울은
                # 오래된 스냅샷이므로 덮지 않는다(다음 회차에 다시 대조).
                u = db_upd.get(rel, 0.0)
                if u >= scan_ts or (u > f_mtime and now - u < GUARD_RECENT_SEC):
                    fixed["skipped_newer"] += 1
                    continue
            folder, holder = _rel_folder_holder(rel)
            if mirror(rel, parse_meta(fp), folder=folder, holder=holder, db=db):
                fixed["mirrored"] += 1
        for rel in extra:
            if rel in recent_extra:
                fixed["skipped_recent"] += 1
                continue
            if gen_guard and db_upd.get(rel, 0.0) >= scan_ts:
                fixed["skipped_newer"] += 1
                continue
            if remove(rel, db=db):
                fixed["removed"] += 1
    after = check(root, db, limit=5) if not dry_run else before
    # 연속 0 판정: 이번 before 가 0 이면 이력 꼬리의 연속 0 에 +1
    streak = 0
    if settled_before == 0:
        streak = 1
        try:
            lines = Path(history).read_text(encoding="utf-8").splitlines()[-200:]
            for line in reversed(lines):
                d = json.loads(line)
                # 옛 이력은 settled_before 가 없다: 옛 기준(before)으로 끊는다
                if d.get("settled_before", d.get("before")) == 0:
                    streak += 1
                else:
                    break
        except Exception:
            pass
    out = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"),
           "before": raw_before,
           "settled_before": settled_before,
           "transient": transient,
           "settle_sec": GUARD_SETTLE_SEC,
           "after": after["mismatch_count"],
           "missing": len(missing), "extra": len(extra),
           "changed": len(changed), "bypass_pairs": len(bypass_pairs),
           # 261224-FOLDERVIEW1: streak 리셋 때 어느 티켓이 왜 어긋났는지 이력에 남긴다(원인 귀속용, 추가 필드).
           "missing_sample": list(missing[:5]), "extra_sample": list(extra[:5]),
           "changed_sample": list(changed[:5]),
           "bypass_sample": bypass_pairs[:5], "fixed": fixed,
           "gen_guard": _gen_guard_on(),
           "zero_streak": streak,
           # 2분 간격 settled_before==0 연속 30회=1시간이면 폴더 보기 전환 검토 가능
           "folder_view_ready": streak >= 30, "dry_run": dry_run}
    if not dry_run:
        try:
            Path(history).parent.mkdir(parents=True, exist_ok=True)
            with open(history, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(out, ensure_ascii=False) + "\n")
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return out



def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["sync", "counts", "check", "dedupe-events", "guard", "autodep", "normalize-dates", "selftest-event-idem", "promotion-metrics"])
    ap.add_argument("--root", default=str(DEFAULT_ROOT))
    ap.add_argument("--db", default=str(DB_PATH))
    ap.add_argument("--apply", action="store_true",
                    help="check에서 어긋난 거울을 폴더 정본으로 재동기화")
    ap.add_argument("--dry-run", action="store_true",
                    help="guard: 감지만 하고 대조/이력 적재 안 함")
    a = ap.parse_args()
    try:
        if a.cmd == "guard":
            result = guard(Path(a.root), Path(a.db), dry_run=a.dry_run)
            print(json.dumps(result, ensure_ascii=False))
            return 0 if result["after"] == 0 else 1
        if a.cmd == "autodep":
            print(json.dumps(autodep(Path(a.root), dry_run=a.dry_run), ensure_ascii=False))
            return 0
        if a.cmd == "normalize-dates":
            print(json.dumps(normalize_ticket_dates(Path(a.db), apply=bool(a.apply)), ensure_ascii=False))
            return 0
        if a.cmd == "selftest-event-idem":
            return 0 if selftest_event_idem() else 1
        if a.cmd == "promotion-metrics":
            print(json.dumps(promotion_metrics(Path(a.db)), ensure_ascii=False))
            return 0
        if a.cmd == "sync":
            n = sync(Path(a.root), Path(a.db))
            print(json.dumps({"synced": n, "counts": counts(Path(a.db))},
                             ensure_ascii=False))
            return 0
        if a.cmd == "dedupe-events":
            kept, moved = dedupe_events(Path(a.db))
            print(json.dumps({"kept": kept, "archived_dup": moved},
                             ensure_ascii=False))
            return 0
        if a.cmd == "check":
            if a.apply:
                result = reconcile(Path(a.root), Path(a.db))
                print(json.dumps(result, ensure_ascii=False))
                return 0 if result["after"]["mismatch_count"] == 0 else 1
            result = check(Path(a.root), Path(a.db))
            print(json.dumps(result, ensure_ascii=False))
            return 0 if result["mismatch_count"] == 0 else 1
        result = counts(Path(a.db))
        if not result:
            print(json.dumps({"error": f"queue.db 없음 또는 비어 있음: {a.db}"},
                             ensure_ascii=False))
            return 1
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"error": f"{type(exc).__name__}: {exc}"},
                         ensure_ascii=False))
        return 1




# ── 261230 ARCH-R1: Single Control Plane & Flag Registry 어댑터 ──
def cp_validate_transition(src_state: str, dst_state: str) -> bool:
    """단일 관문 상태 전이 검증 (롤백: CONTROL_PLANE_V1=0)."""
    try:
        from zr_modules import control_plane_v1 as _cp_v1
        if not _cp_v1.control_plane_enabled():
            return True
        return _cp_v1.is_transition_allowed(src_state, dst_state)
    except Exception:
        return True


# ══════════════════ 261231 GEMINI NEON ARCH R3: 유효완료율 Decimal 계측기 ══════════════════
def promotion_metrics(db_path):
    """queue.db 기준 유효완료율(완료 / (완료 + 보류))과 검토 보관율을 Decimal 정밀도로 집계한다."""
    from decimal import Decimal, ROUND_HALF_UP
    st = counts(Path(db_path)) or {}
    done_n = int(st.get("완료", 0) or 0)
    hold_n = int(st.get("보류", 0) or 0)
    inprog_n = int(st.get("진행중", 0) or 0)
    wait_n = int(st.get("대기", 0) or 0)
    denom = done_n + hold_n
    if denom <= 0:
        eff_pct = "0.0"
        hold_pct = "0.0"
    else:
        eff_pct = str((Decimal(done_n) * Decimal(100) / Decimal(denom)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
        hold_pct = str((Decimal(hold_n) * Decimal(100) / Decimal(denom)).quantize(Decimal("0.1"), rounding=ROUND_HALF_UP))
    return {
        "schema": "neon.promotion.metrics.v1",
        "done": done_n,
        "review_hold": hold_n,
        "in_progress": inprog_n,
        "waiting": wait_n,
        "evaluated_total": denom,
        "effective_completion_pct": eff_pct,
        "review_hold_pct": hold_pct,
        "target_met_75pct": Decimal(eff_pct) >= Decimal("75.0"),
        "hold_under_25pct": Decimal(hold_pct) <= Decimal("25.0"),
    }


if __name__ == "__main__":
    sys.exit(main())
