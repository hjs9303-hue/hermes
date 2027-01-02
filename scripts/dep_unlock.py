#!/usr/bin/env python3
"""dep_unlock — ready/보류 해제 트리거 (무토큰, 2026-12-21 갈래B 수리).

하는 일 (폴더가 정본):
1) 대기 ready=false 중 선행(depends_on·사유 속 번호)이 완료/취소됐거나
   재개시각이 지난 건 → ready=true, 낡은 차단 칸 정리.
   blocked_reason이 남아 있어도 위 조건이면 해제한다(사람 결정·선점금지·
   미완 선행·별도 잠금은 제외). 강등할 때는 blocked_reason에 사유를 남긴다.
2) 대기 ready=true 인데 실제 차단(결정·사람답·선행 미완·재개일 전·
   부모 총괄 사유)이 남아 있는 건 → ready=false 로 바로잡음(거짓 ready 제거).
   단 대기상한_자동·파일잠금 같은 낡은 표시는 지우고 ready 유지.
3) 보류 중 선행 완료/대기상한 만료이고 사람 결정이 아닌 건 →
   대기 상한(50) 여유만큼 prio 순으로 대기로 승격(ready=true).
JSON 형식 depends_on(["261220-PAIN1"])도 읽는다. 삭제 없음, 백업 후 수정.
사용법: dep_unlock.py [--dry-run]
"""
import datetime, hashlib, json, os, pathlib, re, shutil, sqlite3, sys

# ---- BEGIN PATCH: archive-walk filter (prop905, 2026-12-25 pickle_4 depfix) ----
# 근본 수리: `import os as _os_original` 는 같은 os 모듈 별칭이라 os.walk 를 덮어쓰면
# _os_original.walk 도 자기 자신이 되어 무한 재귀(RecursionError)가 났다.
# 원래 함수를 함수 값으로 먼저 붙잡고, 방문 집합(seen)으로 디렉터리 순환(링크 루프)까지 막는다.
# 롤백: DEP_UNLOCK_WALK_GUARD=0 (방문집합만 끔) · 완전 원복은 dep_unlock.py.bak_depfix
_OS_WALK_ORIGINAL = os.walk
_DEP_WALK_GUARD = os.environ.get("DEP_UNLOCK_WALK_GUARD", "1") != "0"


def _os_walk_filtered(top, *args, **kwargs):
    seen = set()
    for root, dirs, files in _OS_WALK_ORIGINAL(top, *args, **kwargs):
        # Exclude archive-merged and generic archive folders
        dirs[:] = [d for d in dirs if not (d.startswith('아카이브_통합됨') or d.startswith('_archive_'))]
        if _DEP_WALK_GUARD:
            try:
                _st = os.stat(root)
                _key = (_st.st_dev, _st.st_ino)
            except OSError:
                _key = None
            if _key is not None:
                if _key in seen:
                    dirs[:] = []
                    continue
                seen.add(_key)
        yield root, dirs, files


os.walk = _os_walk_filtered
# ---- END PATCH ----


ROOT = pathlib.Path.home() / ".hermes/local_queue/백로그_큐"
if not ROOT.exists():
    ROOT = pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐")
BAK = ROOT / "_티켓백업" / "dep_unlock"
WAIT_CAP = 45  # 기록용 상한값. 2026-12-22 C 잠금 폐지로 해제/승격을 막지 않는다(입구+순서로만 유지)
# 261221-AUTO-HEAL1: 파일 비겹침 자동 판별 (0 이면 즉시 OFF)
AUTO_HEAL_V1 = int(os.environ.get("AUTO_HEAL_V1", "1") or 1)
# 261223-CORE-045: blocked_by 선행대기 자동 해제 (0 이면 OFF)
ETA_DEP_V1 = int(os.environ.get("ETA_DEP_V1", "1") or 1)
# 261226-241 keyring_4: 선행 의존성(depends_on)과 파일 충돌 예약(file_lease) 분리.
#   기본 1 = 분리 적용 · 환경변수 DEP_SCOPE_SPLIT_V1=0 이면 예전 동작(롤백).
#   롤백: DEP_SCOPE_SPLIT_V1=0 (임시) 또는 cp dep_unlock.py.bak_kr4_depscope_<stamp> dep_unlock.py
DEP_SCOPE_SPLIT_V1 = int(os.environ.get("DEP_SCOPE_SPLIT_V1", "1") or 1)
# 261226-376: 보류→대기 전환 무삭제·원자성 복구.
#   기본 1 = 원자적 무삭제 전환 적용 · ENV=0 이면 위험 삭제 fallback 없이 변경 중단.
HOLD_PROMOTE_ATOMIC_V1 = 0 if os.environ.get("HOLD_PROMOTE_ATOMIC_V1", "1").strip() == "0" else 1

# ───────── 261230-180 STOP_LINE_WIRE_V1: 실패 사유 해시 카운터 + check_stop_line 실연결 ─────────
#  종료 계약 01: 같은 차단 사유로 자동 해제가 반복되면 멈춘다(HOLD).
#   · blocked_reason 등 사유 글 정규화 해시별 카운터 → 동일 원인 2회 = HOLD
#   · 사유가 달라도 총 3회 = HOLD (판정은 block_translator_and_stop_line.check_stop_line 실호출 1곳)
#   · 티켓 상태 해시(input_rev)가 그대로면 재검사 SKIP(카운터·티켓 글 무변경)
#  상태 파일: ~/.hermes/state/dep_unlock_stop_line.json (JSON 1개 · 신규 DB/데몬 0 · 시험 격리 env DEP_UNLOCK_STOP_LINE_STATE)
#  롤백(1초): STOP_LINE_WIRE_V1=0 → 예전 동작(카운터·HOLD 없음)
STOP_LINE_WIRE_FLAG = "STOP_LINE_WIRE_V1"
STOP_LINE_SAME_CAUSE_MAX = 2
STOP_LINE_TOTAL_MAX = 3
STOP_LINE_STATE_TTL_DAYS = 14


def _stop_line_wire_on():
    return os.environ.get(STOP_LINE_WIRE_FLAG, "1").strip() != "0"


def _stop_line_state_path():
    p = os.environ.get("DEP_UNLOCK_STOP_LINE_STATE")
    if p:
        return pathlib.Path(p)
    return pathlib.Path.home() / ".hermes/state/dep_unlock_stop_line.json"


def _stop_line_load_state():
    try:
        p = _stop_line_state_path()
        if p.is_file():
            d = json.loads(p.read_text(encoding="utf-8"))
            if isinstance(d, dict) and isinstance(d.get("tickets"), dict):
                return d
    except Exception:
        pass
    return {"version": 1, "updated_at": "", "tickets": {}}


def _stop_line_save_state(state):
    try:
        p = _stop_line_state_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        now_iso = datetime.datetime.now().isoformat(timespec="seconds")
        cutoff = (datetime.datetime.now() - datetime.timedelta(days=STOP_LINE_STATE_TTL_DAYS)).strftime("%Y-%m-%dT%H:%M:%S")
        tk = dict(state.get("tickets") or {})
        for k in [k for k, v in list(tk.items())
                  if str((v or {}).get("updated_at") or "") and str((v or {}).get("updated_at") or "") < cutoff]:
            tk.pop(k, None)
        out = {"version": 1, "updated_at": now_iso, "tickets": tk}
        tmp = p.with_name(p.name + ".tmp.%d" % os.getpid())
        tmp.write_text(json.dumps(out, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, p)
        return True
    except Exception:
        return False


def _stop_line_cause_hash(reason_text):
    norm = re.sub(r"\s+", " ", str(reason_text or "")).strip()
    return hashlib.sha256(norm.encode("utf-8", "ignore")).hexdigest()[:12]


def _stop_line_input_rev(m, p):
    raw = "|".join(str(m.get(k) or "") for k in (
        "id", "ready", "status", "blocked_reason", "hold_reason", "gate_reason", "blocked_by",
        "resume_after", "depends_on", "not_ready_reason", "escalated_reason", "return_count",
        "rework_count", "revive_count"))
    try:
        st = p.stat()
        raw += "|%d|%d" % (st.st_size, st.st_mtime_ns)
    except OSError:
        pass
    return hashlib.sha256(raw.encode("utf-8", "ignore")).hexdigest()[:16]


def _stop_line_call(causes, max_retries, tid, cause_hash):
    """block_translator_and_stop_line.check_stop_line 실호출 1곳 — 모듈 로드 실패는 fail-open."""
    try:
        try:
            import block_translator_and_stop_line as _bt
        except Exception:
            _here = str(pathlib.Path(__file__).resolve().parent)
            if _here not in sys.path:
                sys.path.insert(0, _here)
            import block_translator_and_stop_line as _bt
        return _bt.check_stop_line(causes, max_retries=max_retries, ticket_id=tid, cause=cause_hash) or {}
    except Exception:
        return {}


def _stop_line_decide(state, tid, cause_h, input_rev, reason_text="", dry=False):
    """동일 원인 2회·총 3회 HOLD, input_rev 동일 시 재검사 SKIP. 반환 decision: HOLD|CONTINUE|SKIP."""
    tickets = state.setdefault("tickets", {})
    e = tickets.get(tid)
    if isinstance(e, dict) and str(e.get("input_rev") or "") == input_rev:
        return {"decision": "SKIP", "held": bool(e.get("held")),
                "same_count": int(e.get("same_count") or 0), "total": int(e.get("total") or 0),
                "cause_hash": str(e.get("last_cause_hash") or cause_h), "input_rev": input_rev}
    causes = dict(e.get("causes")) if isinstance(e, dict) and isinstance(e.get("causes"), dict) else {}
    causes[cause_h] = int(causes.get(cause_h) or 0) + 1
    total = int((e or {}).get("total") or 0) + 1
    same_count = causes[cause_h]
    # 같은 원인이 2회면 한도 2(동일 원인 HOLD), 아니면 총 3회 한도로 check_stop_line 에 넘긴다.
    max_r = (STOP_LINE_SAME_CAUSE_MAX if max(int(v or 0) for v in causes.values()) >= STOP_LINE_SAME_CAUSE_MAX
             else STOP_LINE_TOTAL_MAX)
    res = _stop_line_call(causes, max_r, tid, cause_h)
    held = res.get("decision") == "STOP_AND_ESCALATE" or bool(res.get("stop"))
    rec = {"causes": causes, "total": total, "same_count": same_count,
           "last_cause_hash": cause_h, "input_rev": input_rev, "held": bool(held),
           "reason": str(reason_text or "")[:160],
           "check_decision": str(res.get("decision") or ""),
           "evidence_summary": str(res.get("evidence_summary") or "")[:240],
           "updated_at": datetime.datetime.now().isoformat(timespec="seconds")}
    if isinstance(e, dict):
        e.update(rec)
    else:
        e = rec
    tickets[tid] = e
    state["_changed"] = True
    return {"decision": "HOLD" if held else "CONTINUE", "held": bool(held),
            "same_count": same_count, "total": total, "cause_hash": cause_h, "input_rev": input_rev,
            "check_decision": str(res.get("decision") or ""), "max_retries": max_r}
PLACEHOLDER_FILES = ("auto", "placeholder", "tbd", "none", "null", "-", "?", "미정", "없음")
OVERLAP_HINTS = ("파일 겹침", "동일 파일 충돌", "파일 잠금")
OVERLAP_RE = re.compile(r"겹침|동일 파일 충돌|파일 잠금|파일 충돌")
OVERLAP_EXCLUDE = ("기능 겹침", "중복", "같은 일", "이미 진행")
STRONG_HUMAN_HINTS = ("지우님 결정", "지우님 승인", "사람 승인", "승인이 필요",
                      "결정이 필요", "통합됨", "따로 처리하지 말")
HUMAN_HINTS = ("지우님 결정", "지우님 승인", "총괄팀 결정", "승인이 필요",
               "결정이 필요", "승인 필요", "결정 필요", "사람 승인", "부모 총괄", "부모 우산",
               "선점 금지", "실행 금지", "통합됨", "따로 처리하지 말")
TID_RE = re.compile(r"\d{6}-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*")  # 2026-12-22 B(a): 3단 이상 번호 절단 방지
# 261221-AUTO-HEAL1: 본문·진행기록의 "선행 261221-XXX" 표기도 선행으로 읽는다
BODY_DEP_RE = re.compile(r"(?!.*).")  # [261225-fix] 본문 오탐 강등 차단


_META_JSON_PARSE_V1 = os.environ.get("DEP_META_JSON_PARSE_V1", "1").strip() != "0"  # 261230 SLOT1_UNLOCKFIX


def _meta_from_text(raw, body=False):
    t = raw[:8000]
    m, pos = {}, 0
    _meta_json_parse_v1 = os.environ.get("DEP_META_JSON_PARSE_V1", "1").strip() != "0"
    for _ in range(4):
        if not t[pos:].startswith("---"):
            break
        end = t.find("\n---", pos + 3)
        block = t[pos + 3:end] if end > 0 else t[pos + 3:]
        for line in block.splitlines():
            if _meta_json_parse_v1:
                # 261230 SLOT1_UNLOCKFIX: 값 안에 따옴표·JSON 조각이 있어도(예: not_ready_reason 의 {"v":1,...})
                #   줄을 통째로 읽는다. 앞뒤를 한 겹 감싼 따옴표만 벗긴다.
                #   종전 정규식은 내부 따옴표에서 끊겨 줄 전체를 버려 사유가 'unknown' 으로 뭉쳤다.
                #   롤백: DEP_META_JSON_PARSE_V1=0 → 종전 정규식 그대로.
                mm = re.match(r'^([A-Za-z_][\w-]*)\s*:\s*(.*)$', line)
                if mm and mm.group(1) not in m:
                    _val = mm.group(2).strip()
                    if len(_val) >= 2 and _val[0] == '"' and _val[-1] == '"':
                        _val = _val[1:-1]
                    m[mm.group(1)] = _val.strip()
            else:
                mm = re.match(r'^([A-Za-z_][\w-]*)\s*:\s*"?([^"\n]*)"?\s*$', line)
                if mm and mm.group(1) not in m:
                    m[mm.group(1)] = mm.group(2).strip()
        if end < 0:
            break
        pos = end + 4
        while pos < len(t) and t[pos] in "\r\n":
            pos += 1
    if body and AUTO_HEAL_V1:
        m["_body_deps"] = " ".join(dict.fromkeys(BODY_DEP_RE.findall(raw)))
    return m


def meta(p, body=False):
    try:
        raw = p.read_text(encoding="utf-8", errors="ignore")[:30000 if body else 8000]
    except OSError:
        return {}
    return _meta_from_text(raw, body=body)


def dep_ids(raw):
    return [x for x in TID_RE.findall(str(raw or ""))
            if x.lower() not in ("none", "null")]


def is_ticket(p):
    return p.is_file() and p.suffix == ".md" and ".bak" not in p.name \
        and not p.name.startswith(".")


def folder_files(folder):
    d = ROOT / folder
    if not d.exists():
        return []
    if folder == "진행중":
        legacy = [p for sub in d.iterdir()
                  if sub.is_dir() and not sub.name.startswith("_")
                  for p in sub.glob("*.md") if is_ticket(p)]
        # 261226-271: WORKER_POOL_40 supports flat and legacy nested active tickets.
        flat = [p for p in d.glob("*.md") if is_ticket(p)] if os.environ.get("DEP_UNLOCK_FLAT_ACTIVE_V1", "1") != "0" else []
        return sorted(set(legacy + flat))
    if folder == "완료":
        return sorted(p for p in d.rglob("*.md") if is_ticket(p))
    if folder == "보류" and ETA_DEP_V1:
        files = [p for p in d.glob("*.md") if is_ticket(p)]
        dep_sub = d / "선행대기"
        if dep_sub.is_dir():
            files.extend(p for p in dep_sub.glob("*.md") if is_ticket(p))
        return sorted(files)
    return sorted(p for p in d.glob("*.md") if is_ticket(p))


def files_of(m):
    raw = str(m.get("files") or "").strip().strip("[]")
    if os.environ.get("DEP_UNLOCK_FLAT_ACTIVE_V1", "1") != "0":
        raw = ",".join(v for v in (raw, str(m.get("target_file") or "").strip().strip("[]")) if v)
    out = []
    for x in re.split(r"[,\n]", raw):
        x = x.strip().strip("\"'")
        if DEP_SCOPE_SPLIT_V1 and x.lower() in PLACEHOLDER_FILES:
            continue  # 자리표시 파일명은 잠금 대상이 아니다(가짜 파일 충돌 차단)
        if x and x not in out:
            out.append(x)
    return out


def _nfile(x):
    return re.sub(r"^\./", "", str(x).replace("\\", "/").strip())


def _busy_files():
    busy = []
    for p in folder_files("진행중"):
        for f in files_of(meta(p)):
            if f not in busy:
                busy.append(f)
    return busy


def files_clash(mine, busy):
    ms = {_nfile(x) for x in mine}
    mb = {_nfile(x).split("/")[-1] for x in mine}
    bs = {_nfile(x) for x in busy}
    bb = {_nfile(x).split("/")[-1] for x in busy}
    return bool((ms & bs) or (mb & bb))


def _overlap_free(m, busy):
    reason = " ".join(str(m.get(k) or "") for k in
                      ("blocked_reason", "hold_reason", "gate_reason"))
    if not OVERLAP_RE.search(reason):
        return False
    if any(x in reason for x in OVERLAP_EXCLUDE):
        return False
    mine = files_of(m)
    if not mine:
        return False
    return not files_clash(mine, busy)


def _strong_human(m):
    if truthy(m.get("wait_human")):
        return True
    reason = " ".join(str(m.get(k) or "") for k in
                      ("blocked_reason", "hold_reason", "gate_reason"))
    return any(h in reason for h in STRONG_HUMAN_HINTS)


def _index_files(folder):
    """build_index 전용: 보류 하위 폴더(입구우회·선행대기 등)까지 포함해 id 를 본다.

    2026-12-23 keyring_2: folder_files("보류") 는 최상위 + 선행대기만 읽는다.
    그래서 보류/입구우회·보류_중복정리 에 있는 티켓 id 가 index 에 없어
    '선행 미완료'로 오판됐다(261221-HOLD-GUARD1 등).
    """
    if folder == "보류":
        d = ROOT / "보류"
        if not d.exists():
            return []
        return sorted(p for p in d.rglob("*.md") if is_ticket(p))
    return folder_files(folder)


# 2026-12-25 keyring_4: 아카이브로 내려간 티켓(통합·정리)도 완료로 센다.
#   안 그러면 그 티켓을 선행으로 건 대기 티켓이 '선행 미완료'로 영구 잠긴다(대기 16건 실측).
ARCHIVE_DIRS = ("아카이브_통합됨", "_archive_261225_cleanup", "_archive_dup_261225", "_archive_stale_261225", "아카이브", "아카이브_보류정리", "완료_아카이브", "_아카이브")


def _archived_ids():
    out = {}
    for name in ARCHIVE_DIRS:
        d = ROOT / name
        if not d.is_dir():
            continue
        for p in d.rglob("*.md"):
            if not is_ticket(p):
                continue
            tid = meta(p).get("id", "")
            if tid:
                out.setdefault(tid.upper(), set()).add(name)
    return out


def build_index():
    index = {}
    for folder in ("대기", "진행중", "보류", "제안함", "완료", "취소"):
        for p in _index_files(folder):
            tid = meta(p).get("id", "")
            if tid:
                index.setdefault(tid.upper(), set()).add(folder)
    for tid, dirs in _archived_ids().items():
        index.setdefault(tid, set()).add("완료")
    return index


def _drop_prefix_ghosts(ids):
    """2026-12-22 (261221-MW-P1-01): 사유 글에 인용된 **상위 접두 번호**를 선행에서 버린다.

    사유에 "3단 번호를 261221-MW-P0으로 잘라" 처럼 잘린 번호가 인용되면 그 번호는
    어떤 티켓의 id 도 아니라 index 조회가 영원히 비어 ready=false 로 자기 재차단한다.
    같은 집합 안에서 다른 번호의 접두사인 번호는 '설명 속 인용'으로 보고 제외한다.
    서로 접두사가 아닌 진짜 선행은 그대로 둔다.
    """
    uniq = list(dict.fromkeys(ids))
    out = []
    for d in uniq:
        u = d.upper()
        if any(o.upper() != u and o.upper().startswith(u + "-") for o in uniq):
            continue  # 더 긴 진짜 번호가 있으니 이건 잘린 인용
        out.append(d)
    return out


def _is_lease_reason(m):
    """사유가 '파일 겹침/파일 충돌 예약' 인가 — 선행 의존이 아니라 파일 임대 예약이다."""
    reason = " ".join(str(m.get(k) or "") for k in
                      ("blocked_reason", "hold_reason", "gate_reason"))
    if not OVERLAP_RE.search(reason):
        return False
    return not any(x in reason for x in OVERLAP_EXCLUDE)


def deps_of(m):
    deps = dep_ids(m.get("depends_on")) + dep_ids(m.get("waiting_for"))
    if ETA_DEP_V1:
        deps += dep_ids(m.get("blocked_by"))
    mentioned = (dep_ids(m.get("blocked_reason")) + dep_ids(m.get("hold_reason"))
                 + dep_ids(m.get("_body_deps")))
    if DEP_SCOPE_SPLIT_V1 and _is_lease_reason(m):
        # 파일 임대 예약 사유에 인용된 번호는 선행 의존이 아니다 → 선언 칸만 센다
        declared = _declared_dep_ids(m)
        mentioned = [d for d in mentioned if d.upper() in declared]
    own = str(m.get("id") or "").upper()
    return _drop_prefix_ghosts([d for d in dict.fromkeys(deps + mentioned) if d.upper() != own])


def _declared_dep_ids(m):
    """사람이 먼저 적은 선행 칸(depends_on·waiting_for·blocked_by)의 번호."""
    out = dep_ids(m.get("depends_on")) + dep_ids(m.get("waiting_for"))
    if ETA_DEP_V1:
        out += dep_ids(m.get("blocked_by"))
    return {d.upper() for d in out}


_KNOWN_IDS_CACHE = None
_DB_TICKET_IDS_CACHE = None


def _db_check_on():
    return os.environ.get("DEP_UNLOCK_DB_CHECK_V1", "1").strip() != "0"


def _db_ticket_ids():
    """queue.db에서 실존 티켓 id 집합(UPPER)을 0토큰으로 조회한다(없거나 오류 시 None)."""
    global _DB_TICKET_IDS_CACHE
    if not _db_check_on():
        return None
    if _DB_TICKET_IDS_CACHE is not None:
        return _DB_TICKET_IDS_CACHE
    candidates = []
    env_p = os.environ.get("QUEUE_DB_PATH", "").strip()
    if env_p:
        candidates.append(pathlib.Path(env_p))
    candidates.append(pathlib.Path.home() / ".hermes/state/queue.db")
    candidates.append(pathlib.Path("/home/fred9303/.hermes/state/queue.db"))
    db_p = next((c for c in candidates if c.is_file()), None)
    if db_p is None:
        return None
    try:
        con = sqlite3.connect(f"file:{db_p}?mode=ro", uri=True, timeout=2.0)
        try:
            rows = con.execute(
                "SELECT UPPER(id) FROM tickets WHERE id IS NOT NULL AND TRIM(id) != ''"
            ).fetchall()
        finally:
            con.close()
        ids = {str(r[0]).strip() for r in rows if r and r[0]}
        if not ids:
            return None
        _DB_TICKET_IDS_CACHE = ids
        return ids
    except Exception:
        return None


def find_ghost_deps(deps, index, db_ids=None):
    """선행 목록을 (실존 선행, DB·인덱스 미존재 유령 선행)으로 분리한다."""
    if db_ids is None:
        db_ids = _db_ticket_ids()
    kept, ghosts = [], []
    for d in deps:
        u = str(d).upper()
        in_idx = (u in index) or any(k.startswith(u + "-") for k in index)
        if db_ids is not None:
            in_db = (u in db_ids) or any(k.startswith(u + "-") for k in db_ids)
            if in_db or in_idx:
                kept.append(d)
            else:
                ghosts.append(d)
        else:
            if in_idx or _exists_anywhere(d):
                kept.append(d)
            else:
                ghosts.append(d)
    return kept, ghosts


def _strip_ghost_deps_fm(t, ghosts):
    """앞머리 depends_on/waiting_for/blocked_by 에서 유령 선행 ID만 제거한다."""
    if not ghosts:
        return t
    ghost_u = {str(g).upper() for g in ghosts}
    lines = t.splitlines(keepends=True)
    if not lines or lines[0].strip() != "---":
        return t
    end = next((i for i in range(1, len(lines)) if lines[i].strip() == "---"), -1)
    if end < 0:
        return t
    changed = False
    for i in range(1, end):
        m = re.match(r"^(depends_on|waiting_for|blocked_by):\s*(.*)$", lines[i].rstrip("\r\n"))
        if not m:
            continue
        key, val = m.group(1), m.group(2).strip()
        ids = dep_ids(val)
        if not ids or not any(x.upper() in ghost_u for x in ids):
            continue
        rem = [x for x in ids if x.upper() not in ghost_u]
        new_val = json.dumps(rem, ensure_ascii=False) if rem else '""'
        lines[i] = f"{key}: {new_val}\n"
        changed = True
    return "".join(lines) if changed else t


def _known_ids_anywhere():
    """큐 트리 어디에라도 그 번호의 티켓 파일이 있는지 (보류_중복정리·아카이브 포함).

    파일 이름에 번호가 들어 있으면 있다고 본다(티켓 파일은 이름에 id 를 쓴다).
    비싼 전수 스캔이라 한 번만 돌고 기억한다.
    """
    global _KNOWN_IDS_CACHE
    if _KNOWN_IDS_CACHE is not None:
        return _KNOWN_IDS_CACHE
    names = []
    try:
        for dp, dn, fn in os.walk(ROOT):
            if "_티켓백업" in dp or "__pycache__" in dp or "/_backups" in dp or dp.rstrip("/").endswith("_backups"):
                continue
            for f in fn:
                if f.endswith(".md"):
                    names.append(f.upper())
    except OSError:
        pass
    _KNOWN_IDS_CACHE = names
    return names


def _exists_anywhere(dep):
    u = dep.upper()
    pat = re.compile(r"(?<![0-9A-Z])" + re.escape(u) + r"(?![0-9A-Z])")
    for n in _known_ids_anywhere():
        if pat.search(n):
            return True
    return False


def _cp01_shape_errors(m):
    """261228 자동1 CP01: 자기 자신을 선행으로 적거나 같은 선행을 중복으로 적은 경우."""
    own = str(m.get("id") or "").strip().upper()
    if not own:
        return []
    raw = dep_ids(m.get("depends_on")) + dep_ids(m.get("waiting_for"))
    if ETA_DEP_V1:
        raw += dep_ids(m.get("blocked_by"))
    ups = [x.upper() for x in raw]
    errs = []
    if own in ups:
        errs.append(own)
    seen = set()
    for u in ups:
        if u in seen and u != own:
            errs.append(u)
        seen.add(u)
    return list(dict.fromkeys(errs))


def _cp01_receipt_ok(dm):
    """261228 자동1 CP01: 완료 선행에 영수증 필드가 있으면 사실인지 확인(없는 옛 티켓은 통과)."""
    if not isinstance(dm, dict) or not dm:
        return True
    for k in ("verify_rc", "rc"):
        if k in dm and str(dm.get(k) or "").strip() != "":
            if str(dm.get(k)).strip() != "0":
                return False
    ip = str(dm.get("independent_pass") or "").strip().lower()
    if ip and ip not in ("1", "true", "yes", "y"):
        return False
    es = str(dm.get("evidence_sha") or "").strip()
    if es and not re.fullmatch(r"[0-9a-fA-F]{64}", es):
        return False
    return True


def deps_done(m, index):
    """(선행 있음, 전부 완료/취소인가, 미완 목록)

    2026-12-23 keyring_2: 사유 글(blocked_reason·hold_reason·본문)에서만 긁힌 번호가
    큐 어디에도 없는 id 면 '유령 선행'이다. 예: '3회 반납 초과 — 대기열 자동 복귀 중단(261213-35)'
    의 261213-35 는 격리 결정에 붙던 번호로, 티켓 id 가 아니다. 이런 번호를 선행으로 읽으면
    index 조회가 영원히 비어 ready=false 로 스스로를 영구 차단한다(261221-MD0066A 등).
    선언 칸(depends_on·waiting_for·blocked_by)에 적은 번호와, 큐 어디든 파일이 남아 있는 번호는
    그대로 둔다(보류_중복정리 등 폴더 밖 정리함에 있어도 실물이 있는 것으로 본다).
    """
    deps = deps_of(m)
    declared = _declared_dep_ids(m)
    _cp01_on = os.environ.get("DEP_UNLOCK_CP01_RECEIPT_V1", "1").strip() == "1"
    if _cp01_on:
        _cp01_err = _cp01_shape_errors(m)
        if _cp01_err:
            return True, False, _cp01_err
    kept, _ghosts = find_ghost_deps(deps, index)
    deps = kept
    # 261228-18 DEP_DONE_VERIFY_GATE_V1: 완료 폴더에 있어도 verify_status 가 '통과'가 아니라고
    # 찍혀 있으면 진짜 완료가 아니다 → 선행 미완으로 본다(rc=0 검증 통과만 승격).
    # verify_status 칸이 아예 없는 옛 완료 티켓(3,045건)은 예전처럼 완료로 본다(영구 잠금 방지).
    # 롤백: DEP_DONE_VERIFY_GATE_V1=0
    _vg = os.environ.get("DEP_DONE_VERIFY_GATE_V1", "1").strip() != "0"
    unmet = []
    for d in deps:
        _fold = index.get(d.upper(), set())
        if not (_fold & {"완료", "취소"}):
            unmet.append(d)
            continue
        if _vg and "완료" in _fold and "취소" not in _fold:
            try:
                _dm = meta_any(d)
                _vs = str(_dm.get("verify_status") or "").strip()
                # 261228 DEP_UNLOCK_SAFE_V1: "미통과"·"불통과" 가 "통과" 부분문자열로 오판되던 것 차단
                # (=0 이면 예전 부분문자열 판정 그대로 — 1초 롤백)
                if _vs and os.environ.get("DEP_UNLOCK_SAFE_V1", "1").strip() != "0":
                    _vs_n = _vs.replace(" ", "")
                    if ("미통과" in _vs_n or "불통과" in _vs_n) or (
                            "통과" not in _vs and _vs.lower() not in ("ok", "pass", "passed", "rc=0")):
                        unmet.append(d)
                elif _vs and ("통과" not in _vs and _vs.lower() not in ("ok", "pass", "passed", "rc=0")):
                    unmet.append(d)
            except Exception:
                pass
        if _cp01_on and "완료" in _fold and "취소" not in _fold and d not in unmet:
            try:
                if not _cp01_receipt_ok(meta_any(d)):
                    unmet.append(d)
            except Exception:
                pass
    return bool(deps), not unmet, unmet


def meta_any(dep_id):
    """큐 트리 어느 폴더든 그 id 의 앞머리 메타를 읽는다(없으면 {})."""
    _idx = globals().setdefault("_DEP_META_CACHE", {})
    u = str(dep_id).upper()
    if u in _idx:
        return _idx[u]
    _hit = {}
    for _fold in ("완료", "취소", "보류", "대기", "진행중"):
        for _p in folder_files(_fold):
            try:
                _mm = meta(_p)
                if str(_mm.get("id") or "").strip().upper() == u:
                    _hit = _mm
                    break
            except Exception:
                continue
        if _hit:
            break
    _idx[u] = _hit
    return _hit


def resume_passed(m, now):
    # 261226 kr2 RESUME_IGNORE_V1=1: 시간 대기(resume_after)를 한 회차 무시하고 바로 풀 때 쓴다.
    # 자동 보류가 '내일 10분 슬롯'으로 흩뿌려 둔 시각이라 실제 결정이 아닌 경우가 대부분이다.
    # 부르는 쪽 환경에만 켠다(기본은 원래대로).
    if os.environ.get("RESUME_IGNORE_V1", "0") == "1":
        return True
    from ticket_bug_scan import resume_due_now
    return resume_due_now(m.get("resume_after"), now)


# ───────── 261230 SURGERY1_RESUME_REEVAL_V1: '재개시각 대기: <시각>' 문구만 남은 ready=false 재평가 ─────────
#   resume_after 필드가 비워진 티켓(실측 261230-38: 13:36 일회성 해금이 필드만 지우고 blocked_reason 은 남김)은
#   blockers 에 blocked_reason 이 남아 해제 조건(_has_resume)도 못 타고, stale_reason 도 몰라 영구 대기했다.
#   blocked_reason 안의 '재개시각 대기: YYYY-MM-DD HH:MM' 시각을 읽어 지났으면 낡은 표시로 본다(그 티켓만 재평가).
#   시각을 못 읽거나 아직 미래면 종전 그대로(보수적). 롤백(1초): SURGERY1_RESUME_REEVAL_V1=0 → 옛 판정 100% 그대로.
_RESUME_WAIT_TEXT_RE = re.compile(r"재개시각\s*대기\s*:\s*(\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}(?::\d{2})?)")


def _resume_reeval_on():
    return os.environ.get("SURGERY1_RESUME_REEVAL_V1", "1").strip() != "0"


def resume_reason_time(m):
    """resume_after 필드가 비었을 때만 blocked_reason 속 '재개시각 대기: <시각>' 문구에서 시각을 꺼낸다."""
    if not _resume_reeval_on():
        return ""
    if str((m or {}).get("resume_after") or "").strip():
        return ""
    _mm = _RESUME_WAIT_TEXT_RE.search(str((m or {}).get("blocked_reason") or ""))
    return _mm.group(1) if _mm else ""


def resume_due_for(m, now):
    """재개 시각 도래 여부 — resume_after 필드가 있으면 종전 resume_passed, 없으면 문구 속 시각으로 재계산."""
    if not _resume_reeval_on():
        return resume_passed(m, now)
    if str(m.get("resume_after") or "").strip():
        return resume_passed(m, now)
    _txt = resume_reason_time(m)
    if not _txt:
        return resume_passed(m, now)  # 빈 값 = 제한 없음(종전 그대로)
    try:
        from ticket_bug_scan import resume_due_now
        return bool(resume_due_now(_txt, now))
    except Exception:
        return False


def truthy(v):
    return str(v or "").strip().lower() in ("1", "true", "yes", "y")


def human_blocked(m):
    # decision_owner는 보류 세 칸 기본값(총괄팀)이라 단독으로는 사람 결정이 아니다.
    # 실제 결정 대기는 wait_human/decision_waiting 또는 사유 문구로만 판정한다.
    if truthy(m.get("wait_human")) or truthy(m.get("decision_waiting")):
        return True
    # 261228-18 DECISION_OWNER_USER_BLOCK_V1: decision_owner 가 '사용자/지우'면 사람 결정 대기로 본다.
    # 실측: 261225-APPAUDIT-P1(decision_owner: 사용자, "사용자 확인 필요")을 dep_unlock 이 자동 해제
    # 대상으로 잡았다 — 사람 결정은 건드리지 않는다. (기본값 총괄팀은 예전 그대로 단독 판정 아님)
    # 롤백: DECISION_OWNER_USER_BLOCK_V1=0
    if os.environ.get("DECISION_OWNER_USER_BLOCK_V1", "1").strip() != "0":
        _do = str(m.get("decision_owner") or "").strip().lower()
        if _do in ("사용자", "지우", "지우님", "user", "jiwoo"):
            return True
    reason = " ".join(str(m.get(k) or "") for k in
                      ("blocked_reason", "hold_reason", "gate_reason"))
    return any(h in reason for h in HUMAN_HINTS)


def locked_ticket_reason(m):
    """261226-GATE-REPORT3: 가짜 완료 잠금·재선점 금지·폴더/상태 불일치 티켓은 dep_unlock이 풀지 못한다."""
    if os.environ.get("GATE_REPORT3_V1", "1") == "0":
        return ""
    nr = str(m.get("no_reclaim") or "").strip()
    if nr and nr.lower() not in ("0", "false", "no", "n", "none", "null"):
        # 261226 NO_RECLAIM_NAME_ONLY_V1: 이름 목록 no_reclaim 은 전체 잠금이 아니다(auto_assign AA058).
        # kr2 의 NO_RECLAIM_SCOPE_V1 도 같은 스위치 — 둘 중 하나라도 0이면 옛 전체 잠금.
        _scope_v1 = (os.environ.get("NO_RECLAIM_NAME_ONLY_V1", "1") != "0"
                     and os.environ.get("NO_RECLAIM_SCOPE_V1", "1") != "0")
        if not (_scope_v1 and _no_reclaim_name_list_only(nr)):
            return f"no_reclaim={nr}"
    nrr = str(m.get("not_ready_reason") or "").strip()
    if nrr and not stale_reason(nrr, m.get("status")):
        if (os.environ.get("NOT_READY_INTAKE_NOT_LOCK_V1", "1") != "0"
                and nrr.startswith("입구검사 차단")):
            pass  # 2026-12-26 kr2: done 게이트 반송 문구는 선점 금지 잠금이 아니다
        else:
            return f"not_ready_reason={nrr[:60]}"
    try:
        if int(m.get("fake_bounce_count") or 0) >= 2 and (
            str(m.get("verify_status") or "").strip() == "검증실패"
            or str(m.get("ready") or "").strip().lower() == "false"
        ):
            return f"fake_bounce_count={m.get('fake_bounce_count')}"
    except Exception:
        pass
    st = str(m.get("status") or "").strip()
    if st in ("완료", "최종완료", "진행중", "보류", "취소"):
        return f"status_mismatch={st}"
    return ""


def _no_reclaim_name_list_only(v):
    """261226 NO_RECLAIM_NAME_ONLY_V1: no_reclaim 값이 '이름 목록'이면 전체 잠금이 아니다.
    불리언(1/true/yes/y)·빈값·거짓값이면 False(전체 잠금이거나 잠금 아님)."""
    s = str(v or "").strip().strip('"').strip("'")
    if not s or s.lower() in ("0", "false", "no", "n", "none", "null"):
        return False
    toks = [x.strip().strip('"').strip("'").lower() for x in re.split(r"[,\s]+", s) if x.strip()]
    if not toks or any(x in ("1", "true", "yes", "y") for x in toks):
        return False
    return True


def stale_reason(v, cur_status=None):
    v = str(v or "").strip()
    # 261230 SURGERY1_RESUME_REEVAL_V1: '재개시각 대기: <시각>' 문구의 시각이 지났으면 낡은 표시로 본다.
    if _resume_reeval_on() and v.startswith("재개시각 대기"):
        _mm_rr = _RESUME_WAIT_TEXT_RE.search(v)
        if _mm_rr:
            try:
                from ticket_bug_scan import resume_due_now
                if resume_due_now(_mm_rr.group(1), datetime.datetime.now()):
                    return True
            except Exception:
                pass
    _scope_v1 = (os.environ.get("NO_RECLAIM_NAME_ONLY_V1", "1") != "0"
                 and os.environ.get("NO_RECLAIM_SCOPE_V1", "1") != "0")
    if _scope_v1 and v.startswith("잠금/상태불일치"):
        _mm = re.search(r"no_reclaim=([^;]+)", v)
        if _mm and _no_reclaim_name_list_only(_mm.group(1)):
            return True
        # 270101 DEP_STALE_STATUS_MISMATCH_V1: 'status_mismatch=<그때 상태>' 는 지금 파일 status 와
        #   다를 때만 낡은 표시다(261229-483: 대기로 돌아와 status=대기 인데 낡은 status_mismatch=보류
        #   가 남아 영구 잠금). 지금 status 와 같으면 진짜 잠금이므로 절대 해제하지 않는다.
        #   롤백: DEP_STALE_STATUS_MISMATCH_V1=0
        _ms = re.search(r"status_mismatch=([^\s;\"']+)", v)
        if (_ms and cur_status is not None
                and os.environ.get("DEP_STALE_STATUS_MISMATCH_V1", "1").strip() != "0"
                and str(cur_status).strip() != _ms.group(1).strip()):
            return True
    if (os.environ.get("REVIVE_ONCE_V1", "1") != "0"
            and (v.startswith("2회 반복 회수") or v.startswith("3회 반납"))):
        return True
    # 261230 SLOT1_UNLOCKFIX: '담당 불가: ...' gate_reason 은 만들 때 그 일꾼이 다른 일 중이던 스냅샷.
    #   담당 가능 여부는 선점·승인 입구(_claim_gate_block·_status_based_approval)가 지금 다시 잰다.
    #   롤백: DEP_STALE_OWNER_V1=0 → 종전처럼 담당 불가를 차단 사유로 유지.
    _owner_snap = (os.environ.get("DEP_STALE_OWNER_V1", "1").strip() != "0"
                   and v.startswith("담당 불가"))
    return (not v or v.startswith("대기상한_자동") or v.startswith("자동 격리")
            or v.startswith("동일 파일 충돌") or v.startswith("파일 잠금")
            or v.startswith("부하 비정상") or _owner_snap or v.lower().startswith("approved"))


def _derived_blocker_note_stale(m, v):
    """261230 SLOT1_UNLOCKFIX: dep_unlock 이 스스로 적은 파생 메모 '차단 사유 잔존: gate_reason,...' 재평가.

    이 메모는 원래 차단 칸 이름만 가리킨다. 가리킨 칸들이 지금 비었거나 stale_reason 이면 이 메모도 낡았다.
    (261230-223: gate_reason='담당 불가: ...' 가 낡으면 '차단 사유 잔존: gate_reason' 도 함께 풀린다.)
    롤백: DEP_STALE_OWNER_V1=0 → 항상 False(종전처럼 차단 사유로 유지).
    """
    if os.environ.get("DEP_STALE_OWNER_V1", "1").strip() == "0":
        return False
    s = str(v or "").strip()
    if not s.startswith("차단 사유 잔존") or ":" not in s:
        return False
    keys = [x.strip() for x in s.split(":", 1)[1].replace(";", ",").split(",") if x.strip()]
    _allowed = ("blocked_reason", "hold_reason", "gate_reason", "hq_hold", "blocked_by")
    if not keys:
        return False
    for k in keys:
        if k not in _allowed:
            return False
        kv = str(m.get(k) or "").strip()
        if kv and not stale_reason(kv, m.get("status")):
            return False
    return True


def set_fm(t, key, val):
    # 261231-791: 머리말 깨짐 재발 방지 — 키가 --- 앞에 있으면 안으로 옮기고,
    # 머리말이 없으면 --- 로 감싼다(옛 코드는 키만 맨 앞에 붙여 파싱을 깼다).
    # 롤백: DEP_UNLOCK_SETFM_V2=0 이면 옛 동작.
    import os as _os
    line = f'{key}: "{val}"'
    if _os.environ.get("DEP_UNLOCK_SETFM_V2", "1") == "0":
        if re.search(rf"(?m)^{key}:.*$", t):
            return re.sub(rf"(?m)^{key}:.*$", line, t, count=1)
        if t.startswith("---\n"):
            return t.replace("---\n", "---\n" + line + "\n", 1)
        return line + "\n" + t
    m = re.match(r"^([A-Za-z_]+:.*\n)---\n", t)
    if m:
        t = "---\n" + m.group(1) + t[m.end():]
    if t.startswith("---\n"):
        head, sep, rest = t.partition("\n---\n")
        if sep and re.search(rf"(?m)^{key}:.*$", head):
            return re.sub(rf"(?m)^{key}:.*$", line, head, count=1) + sep + rest
        return t.replace("---\n", "---\n" + line + "\n", 1)
    return "---\n" + line + "\n---\n" + t


def backup(p, stamp):
    d = BAK / stamp
    d.mkdir(parents=True, exist_ok=True)
    dst = d / p.name
    if dst.exists():
        dst = d / (p.stem + "." + datetime.datetime.now().strftime("%H%M%S") + p.suffix)
    shutil.copy2(p, dst)


def _sha256_bytes(data):
    return hashlib.sha256(data).hexdigest()


def _write_bytes_fsync(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o644)
    try:
        view = memoryview(data)
        while view:
            n = os.write(fd, view)
            view = view[n:]
        os.fsync(fd)
    finally:
        os.close(fd)


def _unique_path(directory, filename):
    directory.mkdir(parents=True, exist_ok=True)
    cand = directory / filename
    if not cand.exists():
        return cand
    p = pathlib.Path(filename)
    ts = datetime.datetime.now().strftime("%H%M%S%f")
    idx = 0
    while True:
        suffix_tag = f".{ts}" if idx == 0 else f".{ts}_{idx}"
        cand = directory / f"{p.stem}{suffix_tag}{p.suffix}"
        if not cand.exists():
            return cand
        idx += 1


def _write_journal(jpath, payload):
    jpath.parent.mkdir(parents=True, exist_ok=True)
    tmp = jpath.parent / f".{jpath.name}.{os.getpid()}.tmp"
    _write_bytes_fsync(tmp, json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"))
    os.replace(str(tmp), str(jpath))


def _read_journal(jpath):
    try:
        return json.loads(jpath.read_text(encoding="utf-8"))
    except Exception:
        return None


def _mirror_via_transition(dst):
    """정본 전환 도구(queue_transition.mirror_path) 계약을 경유해 DB 미러를 반영한다."""
    try:
        scripts_dir = str(pathlib.Path(__file__).resolve().parent)
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import queue_transition as _qt
        rel = _qt._rel(dst)
        ok = bool(_qt.mirror_path(dst))
        if rel is None:
            # 격리 fixture 등 DEFAULT_ROOT 바깥 경로는 미러 대상 아님(예외 시에만 실패)
            return True if ok else None
        return ok
    except Exception:
        return False


def _hold_locked_reason(m):
    if os.environ.get("GATE_REPORT3_V1", "1") == "0":
        return ""
    nr = str(m.get("no_reclaim") or "").strip()
    if nr and nr.lower() not in ("0", "false", "no", "n", "none", "null"):
        # 261226 NO_RECLAIM_NAME_ONLY_V1: 이름 목록 no_reclaim 은 전체 잠금이 아니다.
        _scope_v1 = (os.environ.get("NO_RECLAIM_NAME_ONLY_V1", "1") != "0"
                     and os.environ.get("NO_RECLAIM_SCOPE_V1", "1") != "0")
        if not (_scope_v1 and _no_reclaim_name_list_only(nr)):
            return f"no_reclaim={nr}"
    nrr = str(m.get("not_ready_reason") or "").strip()
    if nrr and not stale_reason(nrr, m.get("status")):
        if (os.environ.get("NOT_READY_INTAKE_NOT_LOCK_V1", "1") != "0"
                and nrr.startswith("입구검사 차단")):
            pass  # 2026-12-26 kr2: done 게이트 반송 문구는 선점 금지 잠금이 아니다
        else:
            return f"not_ready_reason={nrr[:60]}"
    try:
        if int(m.get("fake_bounce_count") or 0) >= 2 and (
            str(m.get("verify_status") or "").strip() == "검증실패"
            or str(m.get("ready") or "").strip().lower() == "false"
        ):
            return f"fake_bounce_count={m.get('fake_bounce_count')}"
    except Exception:
        pass
    st = str(m.get("status") or "").strip()
    if st in ("완료", "최종완료", "진행중", "취소"):
        return f"status_mismatch={st}"
    return ""


def _hold_promotable(m, index, busy, now):
    if not m.get("id"):
        return False, False, "missing_id"
    if _hold_locked_reason(m):
        return False, False, "locked"
    if human_blocked(m):
        return False, False, "human_blocked"
    has_deps, done, _ = deps_done(m, index)
    reasons = " ".join(str(m.get(k) or "") for k in
                       ("blocked_reason", "hold_reason", "gate_reason"))
    cap_auto = "대기상한_자동" in reasons or "자동 격리" in reasons
    _passed = resume_passed(m, now)
    # 261228 DEP_UNLOCK_SAFE_V1: cap_auto 가 미완 선행·미도래 resume_after 를 덮어
    # ready=true 로 새지 못하게 — 선행이 없거나 완료됐고 재개시각이 지났을 때만 인정.
    # (=0 이면 예전 동작 그대로 — 1초 롤백)
    if cap_auto and os.environ.get("DEP_UNLOCK_SAFE_V1", "1").strip() != "0":
        cap_auto = (not has_deps or done) and _passed
    ov = (AUTO_HEAL_V1 and _overlap_free(m, busy)
          and (not has_deps or done))
    if not _passed and not cap_auto:
        return False, False, "resume_not_due"
    if (has_deps and done) or cap_auto or (ov and not _strong_human(m)):
        return True, bool(ov and not _strong_human(m)), ""
    return False, False, "deps_unmet"


def _link_exclusive(stage_path, dst):
    """목적지 충돌 덮어쓰기 없이 원자적으로 배타 생성한다."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(str(stage_path), str(dst))
        return True
    except FileExistsError:
        return False
    except OSError as e:
        # 다른 파일시스템(EXDEV)인 경우 O_EXCL 로 원자적 배타 생성
        if getattr(e, "errno", None) != 18:
            raise
        data = stage_path.read_bytes()
        try:
            fd = os.open(str(dst), os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
        except FileExistsError:
            return False
        try:
            view = memoryview(data)
            while view:
                n = os.write(fd, view)
                view = view[n:]
            os.fsync(fd)
        finally:
            os.close(fd)
        return True


def _owned_promotion_link(journal, dst):
    """Recover only a destination proved to be our staged hard link, never a same-content collision."""
    try:
        stage = pathlib.Path(journal["stage_path"])
        return (stage.exists() and dst.exists()
                and _sha256_bytes(dst.read_bytes()) == journal.get("target_sha")
                and os.path.samefile(str(stage), str(dst)))
    except (OSError, KeyError, ValueError, TypeError):
        return False


def _recoverable_mirror(journal, dst):
    """After archive, retry both unknown and failed mirror only for the exact owned version."""
    try:
        if journal.get("state") not in ("prepared", "linked", "archived", "completed"):
            return False
        if journal.get("mirror_ok") is True or pathlib.Path(journal["src"]).exists():
            return False
        archive = pathlib.Path(journal["archive_path"])
        return (archive.exists()
                and _sha256_bytes(archive.read_bytes()) == journal.get("source_sha")
                and _owned_promotion_link(journal, dst))
    except (OSError, KeyError, ValueError, TypeError):
        return False


def _promote_hold_ticket(p, now, stamp, index, busy, dry, stage_hook=None):
    """보류→대기 무삭제·원자적 전환.

    반환: (status, tid, ov_flag, mirror_ok)
      status: "promoted" | "recovered" | "kept" | "skipped" | "source_changed"
    """
    dst = ROOT / "대기" / p.name
    if not p.exists():
        return "skipped", "", False, None
    try:
        raw_bytes = p.read_bytes()
    except OSError:
        return "skipped", "", False, None
    source_sha = _sha256_bytes(raw_bytes)
    raw_text = raw_bytes.decode("utf-8", errors="ignore")
    m_cur = _meta_from_text(raw_text, body=True)
    tid = str(m_cur.get("id") or "")
    ok, ov_flag, _why = _hold_promotable(m_cur, index, busy, now)
    if not ok:
        return "skipped", tid, False, None

    t = clear_blockers(raw_text, m_cur)
    _kept_h, _ghosts_h = find_ghost_deps(deps_of(m_cur), index)
    if _ghosts_h:
        t = _strip_ghost_deps_fm(t, _ghosts_h)
    t = set_fm(t, "status", "대기")
    t = set_fm(t, "ready", "true")
    _ghost_note = f" [유령 선행 차단(DB 미존재): {_ghosts_h}]" if _ghosts_h else ""
    t += (f"\n- {now:%Y-%m-%d %H:%M} dep_unlock: 선행 완료/기한 경과로 "
          f"보류→대기 승격 (deps={_kept_h}){_ghost_note}\n")
    target_bytes = t.encode("utf-8")
    target_sha = _sha256_bytes(target_bytes)

    jkey = hashlib.sha256(f"{tid}:{p.name}".encode("utf-8")).hexdigest()[:16]
    journal_path = BAK / "journal" / f"{jkey}.json"
    prev = _read_journal(journal_path)

    if dst.exists():
        try:
            dst_sha = _sha256_bytes(dst.read_bytes())
        except OSError:
            return "kept", tid, False, None
        # 직전 전환이 link 이후(archive/mirror 전)에 중단된 경우만 멱등 복구
        if (prev and prev.get("source_sha") == source_sha
                and prev.get("target_sha") == dst_sha
                and prev.get("state") in ("prepared", "linked", "archived")
                and _owned_promotion_link(prev, dst)):
            if dry:
                return "recovered", tid, ov_flag, None
            archive_path = pathlib.Path(prev["archive_path"]) if prev.get("archive_path") else _unique_path(BAK / stamp / "promoted_src", p.name)
            if p.exists():
                archive_path.parent.mkdir(parents=True, exist_ok=True)
                if archive_path.exists():
                    archive_path = _unique_path(archive_path.parent, p.name)
                prev["archive_path"] = str(archive_path)
                _write_journal(journal_path, prev)
                try:
                    if _sha256_bytes(p.read_bytes()) != source_sha or not _owned_promotion_link(prev, dst):
                        return "source_changed", tid, False, None
                except OSError:
                    return "source_changed", tid, False, None
                os.replace(str(p), str(archive_path))
            prev["state"] = "archived"
            prev["archive_path"] = str(archive_path)
            _write_journal(journal_path, prev)
            m_ok = _mirror_via_transition(dst)
            prev["state"] = "archived" if m_ok is False else "completed"
            prev["mirror_ok"] = m_ok
            _write_journal(journal_path, prev)
            return "recovered", tid, ov_flag, m_ok
        return "kept", tid, False, None

    if dry:
        return "promoted", tid, ov_flag, None

    bak_dir = BAK / stamp
    bak_path = _unique_path(bak_dir, p.name)
    _write_bytes_fsync(bak_path, raw_bytes)
    if _sha256_bytes(bak_path.read_bytes()) != source_sha:
        return "kept", tid, False, None

    stage_path = _unique_path(bak_dir, f".stage_{p.stem}_{os.getpid()}{p.suffix}")
    _write_bytes_fsync(stage_path, target_bytes)
    archive_path = _unique_path(bak_dir / "promoted_src", p.name)

    journal = {
        "tid": tid,
        "src": str(p),
        "dst": str(dst),
        "source_sha": source_sha,
        "target_sha": target_sha,
        "bak_path": str(bak_path),
        "stage_path": str(stage_path),
        "archive_path": str(archive_path),
        "state": "prepared",
        "mirror_ok": None,
    }
    _write_journal(journal_path, journal)
    if stage_hook is not None:
        stage_hook("prepared", journal)

    # 커밋 직전 소스 무결성·상태 재검증 (TOCTOU 방지)
    if not p.exists():
        return "skipped", tid, False, None
    try:
        cur_bytes = p.read_bytes()
    except OSError:
        return "skipped", tid, False, None
    if _sha256_bytes(cur_bytes) != source_sha:
        journal["state"] = "aborted_source_changed"
        _write_journal(journal_path, journal)
        return "source_changed", tid, False, None

    if not _link_exclusive(stage_path, dst):
        journal["state"] = "aborted_dst_exists"
        _write_journal(journal_path, journal)
        return "kept", tid, False, None

    journal["state"] = "linked"
    _write_journal(journal_path, journal)
    if stage_hook is not None:
        stage_hook("linked", journal)

    archive_path.parent.mkdir(parents=True, exist_ok=True)
    if archive_path.exists():
        archive_path = _unique_path(archive_path.parent, p.name)
    journal["archive_path"] = str(archive_path)
    _write_journal(journal_path, journal)
    try:
        if _sha256_bytes(p.read_bytes()) != source_sha or not _owned_promotion_link(journal, dst):
            return "source_changed", tid, False, None
    except OSError:
        return "source_changed", tid, False, None
    os.replace(str(p), str(archive_path))
    journal["state"] = "archived"
    journal["archive_path"] = str(archive_path)
    _write_journal(journal_path, journal)
    if stage_hook is not None:
        stage_hook("archived", journal)

    m_ok = _mirror_via_transition(dst)
    journal["state"] = "archived" if m_ok is False else "completed"
    journal["mirror_ok"] = m_ok
    _write_journal(journal_path, journal)
    return "promoted", tid, ov_flag, m_ok


def clear_blockers(t, m):
    _keys = ["blocked_reason", "hold_reason", "gate_reason", "hq_hold",
             "blocked_by", "claimed_by", "claimed_at", "resume_after",
             "decision_owner", "hold_decider", "wait_human",
             "cap_hold_count", "cap_held_at",
             # 2026-12-26 muse_4: 해제해도 escalated_reason 이 남으면
             # self_take 가 영구 차단한다. 해제와 함께 지운다.
             "escalated_reason", "escalated_to", "escalated_at"]
    # 261228 DEP_UNLOCK_KEEP_DOING_CLAIM_V1: 진행중 티켓의 차단 해제는 점유 표시(claimed_by/claimed_at)를 지우지 않는다.
    #   (진행중/keyring 에서 claimed_at 이 빈 채 남아 timer_hub_ops working 세대 불일치 warn 1건이 났다 · =0 1초 롤백)
    if (os.environ.get("DEP_UNLOCK_KEEP_DOING_CLAIM_V1", "1").strip() != "0"
            and str(m.get("status") or "").strip() == "진행중"):
        _keys = [k for k in _keys if k not in ("claimed_by", "claimed_at")]
    # 261228 DEP_UNLOCK_SAFE_V1: dep_wait 보류 승격 뒤 hold_kind·dep_parked_at
    # 찌꺼기가 남지 않게 함께 정리한다. (=0 이면 예전 키 목록 그대로 — 1초 롤백)
    if os.environ.get("DEP_UNLOCK_SAFE_V1", "1").strip() != "0":
        _keys += ["hold_kind", "dep_parked_at"]
    for k in _keys:
        if str(m.get(k) or "").strip():
            t = set_fm(t, k, "")
    # 2026-12-26 kr2: 해제한 티켓의 반납 횟수를 0으로 되돌린다.
    # 안 그러면 다음 회수(1회)에 nth=3 -> 반송 격리로 곧장 돌아간다(고리).
    if os.environ.get("DEP_UNLOCK_RETURN_RESET_V1", "1") != "0":
        try:
            if int(m.get("return_count") or 0) > 0:
                t = set_fm(t, "return_count", "0")
        except Exception:
            pass
    return t



# ───────── 261228 WISH4_RESUME_AUTO_UNBLOCK: resume_at·hold_until 경과 티켓 자동 해제 훅 ─────────
# 코덱팩 codepack_modules/wish4_missing6_ext/missing6/resume_at_auto_unblock.py 를 훅한다.
# 기존 resume_after 경로는 건드리지 않고, dep_unlock 이 몰랐던 resume_at / hold_until 칸
# (ISO·'YYYY-MM-DD HH:MM KST'·'HH:MM')만 관찰하고 안전 조건일 때만 해제한다.
# 안전 조건: 대기 · ready=false · 비점유(claimed_by 없음) · 사람 결정 아님 · 잠금 아님 · 미완 선행 없음.
# 롤백(1초): RESUME_AUTO_UNBLOCK_V1=0 → 이 구간 전체 건너뜀(기존 dep_unlock 100% 그대로).
WISH4_RESUME_MOD_DIR = pathlib.Path(__file__).resolve().parent / "codepack_modules" / "wish4_missing6_ext" / "missing6"
WISH4_RESUME_AUTO_UNBLOCK_V1 = "RESUME_AUTO_UNBLOCK_V1"


def _wish4_resume_auto_unblock(now, dry, stamp, index):
    """resume_at/hold_until 이 지난 대기 티켓을 코덱팩 판정기로 관찰·안전 해제한다."""
    out = {"enabled": True, "checked": 0, "unblocked": [], "held": []}
    if os.environ.get(WISH4_RESUME_AUTO_UNBLOCK_V1, "1").strip() == "0":
        out["enabled"] = False
        return out
    try:
        if str(WISH4_RESUME_MOD_DIR) not in sys.path:
            sys.path.insert(0, str(WISH4_RESUME_MOD_DIR))
        import resume_at_auto_unblock as _rau
    except Exception as exc:  # noqa: BLE001
        out["error"] = type(exc).__name__ + ":" + str(exc)[:80]
        return out
    for p in folder_files("대기"):
        try:
            m = meta(p, body=True)
            if not m.get("id"):
                continue
            if str(m.get("ready") or "").strip().lower() != "false":
                continue
            raw_resume = str(m.get("resume_at") or "").strip()
            raw_hold = str(m.get("hold_until") or "").strip()
            if not raw_resume and not raw_hold:
                continue
            out["checked"] += 1
            tk = {"id": m["id"], "ready": False,
                  "resume_at": raw_resume or None,
                  "hold_until": raw_hold or None,
                  "tags": [x.strip() for x in str(m.get("tags") or "").split(",") if x.strip()]}
            plan = _rau.plan_unblocks([tk], now=None, dry_run=True)
            trans = [t for t in plan.get("transitions", []) if t.get("action") == "UNBLOCK"]
            if not trans:
                out["held"].append(m["id"])
                continue
            has_deps, done, unmet = deps_done(m, index)
            if unmet or human_blocked(m) or locked_ticket_reason(m):
                out["held"].append(m["id"])
                continue
            if str(m.get("claimed_by") or "").strip() or str(m.get("status") or "").strip() == "진행중":
                out["held"].append(m["id"])
                continue
            out["unblocked"].append(m["id"])
            if dry:
                continue
            backup(p, stamp)
            t = p.read_text(encoding="utf-8", errors="ignore")
            t = set_fm(t, "ready", "true")
            if raw_resume:
                t = set_fm(t, "resume_at", "")
            if raw_hold:
                t = set_fm(t, "hold_until", "")
            t += (f"\n- {now:%Y-%m-%d %H:%M} dep_unlock: 재개시각 경과 자동 해제 "
                  f"(resume_at_auto_unblock: {raw_resume or raw_hold})\n")
            p.write_text(t, encoding="utf-8")
        except Exception:
            continue
    return out


# ───────── 261229-587 QUEUE_3BIN_V1: 대기/결정대기/시간대기 3칸 분리 ─────────
#  대기에는 지금 잡을 수 있는 것만 남긴다.
#   · 시간대기: resume_after 가 아직 미래인 티켓 → 시계가 지나면 dep_unlock 이 대기로 자동 복귀
#   · 결정대기: decision_owner 가 있는 티켓 → 24h 1회 총괄 알림, 72h 보류 이동
#  롤백: QUEUE_3BIN_V1=0 (폴더 분기를 끄면 기존 대기/ 단일 칸)
THREE_BIN_FOLDERS = ("결정대기", "시간대기")
THREE_BIN_AGING = pathlib.Path.home() / ".hermes/state/queue_3bin_aging.json"


def _three_bin_on():
    return os.environ.get("QUEUE_3BIN_V1", "1").strip() != "0"


def _three_bin_aging_load():
    try:
        return json.loads(THREE_BIN_AGING.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _three_bin_aging_save(d):
    try:
        THREE_BIN_AGING.parent.mkdir(parents=True, exist_ok=True)
        THREE_BIN_AGING.write_text(json.dumps(d, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _three_bin_move(p, dst_folder, now, stamp, dry, note, meta_updates=None):
    """티켓을 다른 칸으로 옮긴다(queue_transition 관문 경유, 미러 포함)."""
    dst = ROOT / dst_folder / p.name
    if dry:
        return dst
    try:
        backup(p, stamp)
    except Exception:
        pass
    if meta_updates:
        try:
            t = p.read_text(encoding="utf-8", errors="ignore")
            for k, v in meta_updates.items():
                t = set_fm(t, k, v)
            t += f"\n- {now:%Y-%m-%d %H:%M} dep_unlock: {note}\n"
            p.write_text(t, encoding="utf-8")
        except Exception:
            pass
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        if dst_folder == "보류":
            # move_and_mirror 는 보류 이동을 대기로 되돌리는 가드가 있어 직접 이동+미러
            shutil.move(str(p), str(dst))
            try:
                from queue_transition import mirror_path
                mirror_path(dst)
            except Exception:
                pass
            return dst
        from queue_transition import move_and_mirror
        move_and_mirror(p, dst)
    except Exception:
        dst.parent.mkdir(parents=True, exist_ok=True)
        if p.exists() and not dst.exists():
            shutil.move(str(p), str(dst))
    return dst



# ───────── 270102 AUTONOMY_DECISION_EXIT_V1: 결정대기=지우님/고위험만, 내부 결정은 자동 실행 레인으로 ─────────
# 지우님 자율 실행 원칙: 삭제·결제·비밀·핵심 설정·외부 쓰기·취향(디자인 샘플/테마)만 사전 승인.
# decision_owner=총괄팀(내부 기본값)은 승인 대기가 아니다 — 대기 차단(ready=false, 사유 유지)으로
# 되돌려 dep_unlock/approve 정상 판정을 받게 하고, 차단이 낡은 재시도/빈 사유뿐이면 ready=true.
# 롤백(1초): AUTONOMY_DECISION_EXIT_V1=0 → 옛 3칸 동작(decision_owner 있으면 결정대기, 출구 72h 보류뿐)
def _autonomy_exit_on():
    return os.environ.get("AUTONOMY_DECISION_EXIT_V1", "1").strip() != "0"

_USER_OWNERS = ("사용자", "지우", "지우님", "user", "jiwoo")
_KEEP_HINTS = ("지우님", "사람 승인", "취향", "zip 실행", "압축 해제", "삭제 승인",
               "결제", "비밀번호", "비밀", "외부 전송", "외부 쓰기")

def _decision_keep(m):
    """결정대기에 남길 건인가(지우님 결정/고위험/취향). 내부 총괄팀 결정은 False."""
    if not _autonomy_exit_on():
        return bool(str(m.get("decision_owner") or "").strip())
    do = str(m.get("decision_owner") or "").strip().lower()
    if do in _USER_OWNERS or do.startswith("사용자"):
        return True
    if truthy(m.get("wait_human")) or truthy(m.get("decision_waiting")):
        return True
    reason = " ".join(str(m.get(k) or "") for k in
                      ("blocked_reason", "hold_reason", "gate_reason", "title"))
    return any(h in reason for h in _KEEP_HINTS)

def _sanitize_internal_decision(reason):
    r = str(reason or "")
    for a, b in (("반송 격리: 반송", "반송"), (" — 총괄팀 결정 필요", " — 내부 재평가(분해/재시도 조건)"),
                 ("총괄팀 승인 필요", "내부 재평가 필요"), ("총괄팀 결정 필요", "내부 재평가 필요"),
                 ("결정 대기(decision_owner: 총괄팀)", "내부 재평가")):
        r = r.replace(a, b)
    return r.replace('"', "'")

def _ready_after_exit(m, now):
    """차단이 비었거나 낡은 재시도뿐이고 대상 파일이 있으면 즉시 실행 가능."""
    br = str(m.get("blocked_reason") or "").strip()
    if not str(m.get("target_file") or m.get("files") or "").strip():
        return False
    if not br:
        return True
    if "재시도 대기" in br and resume_due_for(m, now):
        return True
    return False

# ───────── 270102-172 DEP_UNLOCK_ROUNDTRIP_GUARD_V1: 결정대기 왕복 멱등 가드 ─────────
# 같은 티켓·같은 blocked_reason(정규화)·같은 decision_owner 로 이미 한 번
# 결정대기에서 복귀시킨 건은, 외부 생산자가 같은 서명으로 다시 올려도 재이관하지
# 않는다(261231-798 하루 7회 왕복 재발 방지). 사유나 결정자가 바뀌면 서명이 달라
# 정상 이관된다. 기록은 기존 aging 상태 파일 안 __roundtrip__ 칸 재사용(새 파일 0).
# 롤백(1초): DEP_UNLOCK_ROUNDTRIP_GUARD_V1=0 → 옛 동작(왕복 허용)
def _roundtrip_guard_on():
    return os.environ.get("DEP_UNLOCK_ROUNDTRIP_GUARD_V1", "1").strip() != "0"

def _roundtrip_sig(tid, m):
    raw = "|".join((str(tid), _sanitize_internal_decision(m.get("blocked_reason")),
                    str(m.get("decision_owner") or "").strip()))
    return hashlib.sha256(raw.encode("utf-8", "ignore")).hexdigest()[:16]

def _roundtrip_seen(aging, tid, m):
    if not _roundtrip_guard_on():
        return False
    rec = (aging.get("__roundtrip__") or {}).get(tid) or {}
    return rec.get("sig") == _roundtrip_sig(tid, m)

def _roundtrip_record(aging, tid, m, now):
    if not _roundtrip_guard_on():
        return
    book = aging.setdefault("__roundtrip__", {})
    book[tid] = {"sig": _roundtrip_sig(tid, m), "at": now.isoformat()}
    if len(book) > 500:  # 오래된 기록부터 정리(상태 파일 비대 방지)
        for k in sorted(book, key=lambda k: str(book[k].get("at") or ""))[:len(book) - 500]:
            book.pop(k, None)

def three_bin_pass(now, dry, stamp):
    """대기 → 결정대기/시간대기 분리, 시간대기 자동 복귀, 결정대기 24h 알림·72h 보류."""
    out = {"moved_time": [], "moved_decision": [], "returned_wait": [],
           "returned_decision": [], "decision_24h_notified": [], "decision_72h_hold": [],
           "roundtrip_held": []}
    if not _three_bin_on():
        return out
    for f in THREE_BIN_FOLDERS:
        if not dry:
            try:
                (ROOT / f).mkdir(parents=True, exist_ok=True)
            except Exception:
                pass
    aging = _three_bin_aging_load()
    # 1) 시간대기 → 대기: 시계가 지나면 자동 복귀
    for p in folder_files("시간대기"):
        try:
            m = meta(p, body=True)
        except Exception:
            continue
        tid = str(m.get("id") or "").strip()
        if not tid or not resume_due_for(m, now):
            continue
        br = str(m.get("blocked_reason") or "")
        parts = [x.strip() for x in br.split(";")
                 if x.strip() and not x.strip().startswith("재개시각 대기")]
        # 261231 NEON_DEP_UNLOCK_GUARD: 잔여 차단 사유(BASE_SHA 불일치·사람 결정 등)가 있으면 시간대기→대기 자동 복귀 보류.
        # 기본 꺼짐(DEP_UNLOCK_BLOCK_GUARD_V1=0). 기존 STOP_LINE_WIRE_V1 카운터/상태와 중첩하지 않는다.
        if os.environ.get("DEP_UNLOCK_BLOCK_GUARD_V1", "0").strip() == "1":
            _lk = locked_ticket_reason(m)
            _other_block = any(
                str(m.get(k) or "").strip()
                and str(m.get(k) or "").strip().lower() not in ("0", "false", "no", "n", "none", "null")
                and not stale_reason(m.get(k), m.get("status"))
                for k in ("hold_reason", "gate_reason", "hq_hold", "blocked_by")
            )
            if (any(not stale_reason(x, m.get("status")) and not _derived_blocker_note_stale(m, x) for x in parts)
                    or human_blocked(m)
                    or bool(_lk and not _lk.startswith("status_mismatch"))
                    or _other_block):
                continue
        upd = {"ready": "true", "status": "대기",
               "blocked_reason": "; ".join(parts).replace('"', "'")}
        _three_bin_move(p, "대기", now, stamp, dry,
                        f"시간대기 → 대기 자동 복귀 (resume_after {m.get('resume_after')} 경과)", upd)
        aging.pop(tid, None)
        out["returned_wait"].append(tid)
    # 2) 대기 → 결정대기 / 시간대기
    for p in folder_files("대기"):
        try:
            m = meta(p, body=True)
        except Exception:
            continue
        tid = str(m.get("id") or "").strip()
        if not tid:
            continue
        do = str(m.get("decision_owner") or "").strip()
        ra = str(m.get("resume_after") or "").strip()
        fut = bool(ra) and not resume_passed(m, now)
        ready = str(m.get("ready") or "").strip().lower()
        blocked = ready == "false" or bool(str(m.get("blocked_reason") or "").strip()) or human_blocked(m)
        if do and blocked and _decision_keep(m):
            if _roundtrip_seen(aging, tid, m):
                out["roundtrip_held"].append(tid)  # 같은 서명 왕복 재이관 금지(270102-172)
                continue
            _three_bin_move(p, "결정대기", now, stamp, dry,
                            f"대기 → 결정대기 (decision_owner={do})")
            aging.setdefault(tid, {"first_seen": now.isoformat(), "owner": do,
                                   "notified_24h": False})
            out["moved_decision"].append(tid)
        elif fut and blocked:
            _three_bin_move(p, "시간대기", now, stamp, dry,
                            f"대기 → 시간대기 (resume_after={ra})")
            out["moved_time"].append(tid)
    # 2.5) 결정대기 출구(AUTONOMY_DECISION_EXIT_V1): 내부 결정은 대기로 복귀, 지우님/고위험만 잔류
    if _autonomy_exit_on():
        for p in folder_files("결정대기"):
            try:
                m = meta(p, body=True)
            except Exception:
                continue
            tid = str(m.get("id") or "").strip()
            if not tid:
                continue
            if _roundtrip_seen(aging, tid, m):
                out["roundtrip_held"].append(tid)  # 같은 서명 왕복 재이관 금지(270102-172)
                continue
            if _decision_keep(m):
                if str(m.get("decision_owner") or "").strip() in ("총괄팀", "") and not dry:
                    try:
                        backup(p, stamp)
                        tt = set_fm(p.read_text(encoding="utf-8", errors="ignore"),
                                    "decision_owner", "지우님")
                        tt += f"\n- {now:%Y-%m-%d %H:%M} dep_unlock: 결정대기 유지(지우님 결정/고위험) — decision_owner 정정\n"
                        p.write_text(tt, encoding="utf-8")
                    except Exception:
                        pass
                continue
            ra = str(m.get("resume_after") or "").strip()
            if ra and not resume_passed(m, now):
                upd = {"status": "대기", "decision_owner": "", "ready": "false",
                       "claimable": "false",
                       "blocked_reason": _sanitize_internal_decision(m.get("blocked_reason"))}
                _three_bin_move(p, "시간대기", now, stamp, dry,
                                f"결정대기 → 시간대기(내부 결정 아님, resume_after={ra})", upd)
                if not dry:
                    _roundtrip_record(aging, tid, m, now)
                aging.pop(tid, None)
                out["returned_decision"].append(tid)
                continue
            ready = _ready_after_exit(m, now)
            upd = {"status": "대기", "decision_owner": "",
                   "ready": "true" if ready else "false",
                   "claimable": "true" if ready else "false",
                   "blocked_reason": "" if ready else _sanitize_internal_decision(m.get("blocked_reason"))}
            _three_bin_move(p, "대기", now, stamp, dry,
                            "결정대기 → 대기 자동 복귀(내부 결정은 승인 대기 아님, "
                            f"ready={'true' if ready else 'false'})", upd)
            if not dry:
                _roundtrip_record(aging, tid, m, now)
            aging.pop(tid, None)
            out["returned_decision"].append(tid)
    # 3) 결정대기 나이: 24h 총괄 1회 알림, 72h 보류 이동
    for p in folder_files("결정대기"):
        try:
            m = meta(p, body=True)
        except Exception:
            continue
        tid = str(m.get("id") or "").strip()
        if not tid:
            continue
        rec = aging.get(tid) or {}
        if not rec.get("first_seen"):
            rec = {"first_seen": now.isoformat(),
                   "owner": str(m.get("decision_owner") or ""), "notified_24h": False}
            aging[tid] = rec
        try:
            fs = datetime.datetime.fromisoformat(str(rec["first_seen"]))
        except Exception:
            fs = now
        age_h = (now - fs).total_seconds() / 3600.0
        if age_h >= 72:
            _three_bin_move(p, "보류", now, stamp, dry,
                            f"결정대기 72h 초과 → 보류 (decision_owner={rec.get('owner')})",
                            {"hold_reason": f"결정대기 72h 초과 — 총괄 확인 필요 (decision_owner={rec.get('owner') or '?'})"})
            aging.pop(tid, None)
            out["decision_72h_hold"].append(tid)
        elif age_h >= 24 and not rec.get("notified_24h"):
            if not dry:
                try:
                    import uuid
                    ev_id = "ev_" + uuid.uuid4().hex[:12]
                    line = json.dumps({
                        "id": ev_id, "ts": now.astimezone().isoformat(),
                        "source": "dep_unlock_3bin", "to": "coord_duty", "kind": "",
                        "summary": f"[결정대기 24h] {tid} 결정 대기 24시간 경과 — decision_owner={rec.get('owner') or '?'} · 확인 필요",
                        "thread_id": ev_id, "level": "next"}, ensure_ascii=False)
                    with open(pathlib.Path.home() / ".hermes/inbox/coord_duty.jsonl", "a",
                              encoding="utf-8") as fh:
                        fh.write(line + "\n")
                except Exception as _silent_e:
                    print("[silent-io] scripts/dep_unlock.py:1387 %r" % (_silent_e,), file=sys.stderr)
                rec["notified_24h"] = True
                aging[tid] = rec
            out["decision_24h_notified"].append(tid)
    if not dry:
        _three_bin_aging_save(aging)
    return out


# ───────── 270101 DEP_UNLOCK_EMIT_V1: 잠금 해제 직후 배정 즉시 깨우기 ─────────
#  dep_unlock 이 ready=false 티켓을 해제(unlocked)한 뒤 30분 안전망 drain 을 기다리지 않고
#  state_wake.emit("반납") → assign(ticket_wake --scan)·auto_assign 등을 바로 깨운다.
#  · unlocked 가 비면 호출하지 않는다(이전과 동일). 호출은 회차당 1번.
#  · 어떤 예외도 unlock 본선·JSON 출력을 깨지 않는다(조용히 로그만).
#    stdout 신호 0(quiet=True) — auto_coord 가 dep_unlock stdout 마지막 줄을 JSON 으로 읽는다.
#  · dry-run 이면 호출하지 않는다.
#  · 롤백(1초): DEP_UNLOCK_EMIT_V1=0 → 이 함수가 즉시 False(이전과 100% 동일).
def _emit_wake_after_unlock(unlocked, dry=False):
    if os.environ.get("DEP_UNLOCK_EMIT_V1", "1").strip() == "0":
        return False
    if dry:
        return False
    _ids = [str(x).strip() for x in (unlocked or []) if str(x).strip()]
    if not _ids:
        return False
    try:
        _d = os.path.dirname(os.path.abspath(__file__))
        if _d not in sys.path:
            sys.path.insert(0, _d)
        import state_wake as _sw
        _sw.emit("반납", ticket=",".join(_ids[:3]), who="dep_unlock", quiet=True,
                 extra={"unlocked_count": len(_ids), "unlocked": _ids[:20]})
        return True
    except Exception as _exc:  # noqa: BLE001
        try:
            _lg = pathlib.Path.home() / ".hermes/logs/dep_unlock_emit.log"
            _lg.parent.mkdir(parents=True, exist_ok=True)
            with open(_lg, "a", encoding="utf-8") as _f:
                _f.write("%s dep_unlock emit 실패(unlock 은 정상): %s: %s\n"
                         % (datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                            type(_exc).__name__, str(_exc)[:200]))
        except Exception as _silent_e:
            print("[silent-io] scripts/dep_unlock.py:1429 %r" % (_silent_e,), file=sys.stderr)
        return False


def main():
    dry = "--dry-run" in sys.argv[1:]
    now = datetime.datetime.now()
    stamp = now.strftime("%Y%m%d")
    index = build_index()
    busy = _busy_files() if AUTO_HEAL_V1 else []
    unlocked, demoted, promoted, kept = [], [], [], []
    intake_loop_held = []
    escalated_reclaim_held = []
    recovered, aborted_hold, mirror_failed, source_changed = [], [], [], []
    overlap_unblocked = []
    stale_resume_cleared = []
    dep_cycles = []
    atomic_hold = bool(HOLD_PROMOTE_ATOMIC_V1) and os.environ.get("HOLD_PROMOTE_ATOMIC_V1", "1").strip() != "0"
    stop_line_on = _stop_line_wire_on()
    stop_line_state = _stop_line_load_state() if stop_line_on else {}
    stop_line_held = []
    stop_line_skipped = []

    # 261228-18 STALE_RESUME_CLEAN_V1: 지나간 resume_after 잔류 정리.
    #   ready=false + resume_after 가 과거인데 다른 차단(미완 선행 등)은 남은 티켓에서
    #   낡은 '재개시각 대기' 조각과 resume_after 만 지운다(선행·결정·보류·별도 잠금은 그대로).
    #   사람 보류(hold_reason·human_blocked)·결정 대기·no_reclaim/fake_bounce 잠금 티켓은 건드리지 않는다.
    #   롤백: STALE_RESUME_CLEAN_V1=0
    if os.environ.get("STALE_RESUME_CLEAN_V1", "1").strip() != "0":
        for p in folder_files("대기"):
            try:
                m = meta(p, body=True)
                if not m.get("id"):
                    continue
                if str(m.get("ready") or "").strip().lower() != "false":
                    continue
                ra = str(m.get("resume_after") or "").strip()
                if not ra or not resume_passed(m, now):
                    continue  # 아직 미래 → 진짜 대기
                if human_blocked(m) or truthy(m.get("wait_human")) or truthy(m.get("decision_waiting")):
                    continue  # 사람 결정·사람 답 대기 미접촉
                if str(m.get("hold_reason") or "").strip():
                    continue  # 사람 보류(hold) 미접촉 — 선행대기와 섞지 않는다
                if locked_ticket_reason(m):
                    continue  # no_reclaim·fake_bounce·not_ready 등 별도 잠금 보존
                br = str(m.get("blocked_reason") or "").strip()
                parts = [x.strip() for x in br.split(";") if x.strip()]
                kept_parts = [x for x in parts if not x.startswith("재개시각 대기")]
                new_br = "; ".join(kept_parts)
                if not dry:
                    backup(p, stamp)
                    t = set_fm(p.read_text(encoding="utf-8", errors="ignore"), "resume_after", "")
                    if new_br != br:
                        t = set_fm(t, "blocked_reason", new_br.replace('"', "'"))
                    t += (f"\n- {now:%Y-%m-%d %H:%M} dep_unlock: 지난 재개시각(resume_after {ra}) 잔류 정리"
                          f" — 남은 차단(선행/결정)은 그대로\n")
                    p.write_text(t, encoding="utf-8")
                stale_resume_cleared.append(m["id"])
            except Exception:
                continue

    # 261228-18 DEP_CYCLE_ALERT_V1: 선행 순환 대기(서로가 서로를 기다림) 자동 감지·보고.
    #   자동 해제는 하지 않는다(사람이 볼 수 있게 목록·상태파일만 남긴다). 롤백: DEP_CYCLE_ALERT_V1=0
    if os.environ.get("DEP_CYCLE_ALERT_V1", "1").strip() != "0":
        try:
            _adj = {}
            for _p in folder_files("대기") + folder_files("진행중"):
                try:
                    _m = meta(_p)
                    _tid = str(_m.get("id") or "").strip().upper()
                    if not _tid:
                        continue
                    _ds = [d.upper() for d in deps_of(_m) if d]
                    if _ds:
                        _adj[_tid] = _ds
                except Exception:
                    continue
            _color, _stack = {}, []

            def _dfs(u):
                _color[u] = 1
                _stack.append(u)
                for w in _adj.get(u, []):
                    if w not in _adj:
                        continue
                    if _color.get(w) == 1:
                        _i = _stack.index(w)
                        dep_cycles.append(_stack[_i:] + [w])
                    elif _color.get(w, 0) == 0:
                        _dfs(w)
                _stack.pop()
                _color[u] = 2

            for _u in list(_adj):
                if _color.get(_u, 0) == 0:
                    _dfs(_u)
            try:
                _cyf = pathlib.Path.home() / ".hermes/state/dep_cycles.json"
                _cyf.write_text(json.dumps({"ts": now.isoformat(), "cycles": dep_cycles,
                                            "count": len(dep_cycles)}, ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
        except Exception:
            pass

    # 1·2) 대기 ready 정합 (해제는 할 일 상한 안에서만)
    ready_n = sum(1 for p in folder_files("대기")
                  if str(meta(p).get("ready") or "").strip().lower() != "false")
    for p in folder_files("대기"):
        m = meta(p, body=True)
        if not m.get("id"):
            continue
        ready = str(m.get("ready") or "").strip().lower()
        has_deps, done, unmet = deps_done(m, index)
        passed = resume_due_for(m, now)  # 261230 SURGERY1_RESUME_REEVAL_V1 (롤백 =0 → 종전 resume_passed)
        overlap_free = AUTO_HEAL_V1 and _overlap_free(m, busy)
        blockers = []
        for k in ("blocked_reason", "hold_reason", "gate_reason", "hq_hold", "blocked_by"):
            v = str(m.get(k) or "").strip()
            if not v or stale_reason(v, m.get("status")):
                continue
            # 261230 SLOT1_UNLOCKFIX: dep_unlock 이 적은 파생 메모 "차단 사유 잔존: <칸,...>" 는 가리킨 칸이
            #   지금 비었거나 낡았으면 함께 낡는다(261230-223 의 '차단 사유 잔존: gate_reason').
            if k == "blocked_reason" and _derived_blocker_note_stale(m, v):
                continue
            # 2026-12-25 q153: 선행이 모두 해소(완료·취소·아카이브·유령)된 "선행 미완료" 사유는 낡은 표시로 본다.
            if k == "blocked_reason" and v.startswith("선행 미완료") and not (has_deps and not done):
                continue
            if k == "blocked_by" and ETA_DEP_V1:
                _left = re.sub(r'[\[\]"\'\s,;]+', '', TID_RE.sub('', v))
                if not _left and dep_ids(v):
                    continue
            if overlap_free and any(x in v for x in OVERLAP_HINTS):
                continue
            blockers.append(k)
        stale = [k for k in ("blocked_reason", "hold_reason", "gate_reason",
                             "hq_hold")
                 if str(m.get(k) or "").strip() and (stale_reason(m.get(k), m.get("status"))
                     or (k == "blocked_reason" and _derived_blocker_note_stale(m, m.get(k))))]
        if overlap_free:
            stale += [k for k in ("blocked_reason", "hold_reason", "gate_reason")
                      if any(x in str(m.get(k) or "") for x in OVERLAP_HINTS) and k not in stale]
        if ready == "false":
            auto = stale and not blockers
            # 2026-12-22 B(c): blocked_reason이 남아 있어도 선행 완료 또는
            # 재개시각 경과면 자동 해제한다. 단 사람 결정·선점금지
            # (human_blocked), 미완 선행, gate/hq/blocked_by 별도 잠금,
            # 아직 겹치는 파일 사유는 그대로 막는다.
            _has_resume = bool(str(m.get("resume_after") or "").strip() or resume_reason_time(m))
            _hard = [k for k in blockers
                     if k in ("gate_reason", "hq_hold", "blocked_by")]
            _reason_text = " ".join(str(m.get(k) or "") for k in blockers)
            _overlap_still = (any(x in _reason_text for x in OVERLAP_HINTS)
                              and not overlap_free)
            _dep_time_released = (
                not _hard and not _overlap_still
                and ((has_deps and done)
                     or (_has_resume and passed
                         and not (has_deps and not done))))
            _locked = locked_ticket_reason(m)
            # 사유 칸이 전부 빈 ready=false(옛 상한잠금 잔재)도 해제한다.
            if (passed and not human_blocked(m) and not _locked
                    and ((not blockers and not (has_deps and not done))
                         or _dep_time_released)):
                # 261226 keyring_4 INTAKE_BOUNCE_LOOP_GUARD_V1: 입구검사(REPORT_ONLY_GATE_V2 등)
                # 반송으로 ready=false 가 된 티켓을 매번 자동 해제하면 같은 일꾼이 다시 잡아
                # 또 반송되는 무한 핑퐁이 돈다. 해제 이력이 2회 이상이면 자동 해제를 멈춘다.
                # 261226 keyring_4 ESCALATED_RECLAIM_HOLD_V1: 2회 반복 회수·3회 반납 초과로
                # 자동 복귀가 중단(escalated)된 티켓은 resume_after 만료만으로 ready=true 로
                # 되살리지 않는다(같은 일꾼 재선점→또 회수→재escalate 고리). 총괄팀/사람이 사유를 정리해야 풀린다.
                if os.environ.get("ESCALATED_RECLAIM_HOLD_V1", "1") != "0":
                    _esc_r = str(m.get("escalated_reason") or "").strip()
                    _br_r = str(m.get("blocked_reason") or "").strip()
                    if ((_esc_r and ("반납 초과" in _esc_r or "회수" in _esc_r))
                            or _br_r.startswith(("2회 반복 회수", "3회 반납"))):
                        # 261226 kr2 REVIVE_ONCE_V1: '2회 반복 회수 — 분해 필요' 는 쪼개기를 기다리지만
                        # hold_loop 은 폐지된 보류 폴더만 읽어 실행 경로가 죽었다(32건 영구 잠금).
                        # 한 번만 되살려 다시 시도하게 한다(revive_count 기록 → 다음 격리 때는 안 풀림).
                        _rv_ok = False
                        _rv_reason = (_br_r.startswith("2회 반복 회수")
                                      or (_esc_r and ("반납 초과" in _esc_r or "회수" in _esc_r)))
                        if (os.environ.get("REVIVE_ONCE_V1", "1") != "0"
                                and _rv_reason
                                and not str(m.get("revive_count") or "").strip()):
                            _rv_ok = True
                        if not _rv_ok:
                            escalated_reclaim_held.append(m.get("id") or p.stem)
                            continue
                        if not dry:
                            try:
                                _rv_t = p.read_text(encoding="utf-8", errors="ignore")
                                if "revive_count:" not in _rv_t:
                                    _rv_t = set_fm(_rv_t, "revive_count", "1")
                                    p.write_text(_rv_t, encoding="utf-8")
                            except OSError:
                                pass
                _nrr_u = str(m.get("not_ready_reason") or "").strip()
                _intake_u = (os.environ.get("INTAKE_BOUNCE_LOOP_GUARD_V1", "1") != "0"
                             and _nrr_u.startswith("입구검사 차단"))
                _unlock_n_u = 0
                if _intake_u:
                    try:
                        _unlock_n_u = p.read_text(encoding="utf-8", errors="ignore").count(
                            "dep_unlock: 선행 완료/낡은 차단 확인해 ready 해제")
                    except OSError:
                        _unlock_n_u = 0
                if _intake_u and _unlock_n_u >= 2:
                    intake_loop_held.append(m["id"])
                    if not dry:
                        _t = p.read_text(encoding="utf-8", errors="ignore")
                        if "입구검사 반복 차단" not in _t[-1200:]:
                            _t += (f"\n- {now:%Y-%m-%d %H:%M} dep_unlock: 입구검사 반복 차단"
                                   f"(해제 {_unlock_n_u}회) — 자동 해제 보류(같은 입구 게이트 반송 루프 차단, 총괄 확인)")
                            p.write_text(_t, encoding="utf-8")
                    continue
                # 261230-180 STOP_LINE_WIRE_V1: 실패 사유 해시 카운터 + check_stop_line 실연결
                #   같은 차단 사유로 다시 ready=false 가 반복되면 동일 원인 2회·총 3회에서 HOLD.
                #   티켓 상태(input_rev)가 그대로면 재검사 SKIP. 롤백: STOP_LINE_WIRE_V1=0
                if stop_line_on:
                    try:
                        _sl_reason = " | ".join(
                            str(m.get(k) or "").strip() for k in
                            ("blocked_reason", "hold_reason", "gate_reason", "not_ready_reason", "escalated_reason")
                            if str(m.get(k) or "").strip()) or "unknown"
                        _sl_cause = _stop_line_cause_hash(_sl_reason)
                        _sl_rev = _stop_line_input_rev(m, p)
                        _sl = _stop_line_decide(stop_line_state, m["id"], _sl_cause, _sl_rev, _sl_reason, dry=dry)
                        if _sl.get("decision") == "SKIP":
                            stop_line_skipped.append(m["id"])
                            if _sl.get("held"):
                                stop_line_held.append(m["id"])
                                continue
                        elif _sl.get("decision") == "HOLD":
                            stop_line_held.append(m["id"])
                            if not dry:
                                try:
                                    _sl_t = p.read_text(encoding="utf-8", errors="ignore")
                                    if "자동 해제 중단선 HOLD" not in _sl_t[-1500:]:
                                        _sl_t += (f"\n- {now:%Y-%m-%d %H:%M} dep_unlock: 자동 해제 중단선 HOLD "
                                                  f"(동일 원인 {_sl.get('same_count')}회·총 {_sl.get('total')}회, "
                                                  f"사유해시 {_sl_cause}, check_stop_line={_sl.get('check_decision') or 'n/a'})"
                                                  f" — 같은 차단 반복, 총괄 확인\n")
                                        p.write_text(_sl_t, encoding="utf-8")
                                        # HOLD 안내 글을 적은 뒤의 상태를 input_rev 로 다시 박아 둔다
                                        # → 다음 실행은 같은 상태로 보고 재검사 SKIP(카운터·글 무변경)
                                        stop_line_state["tickets"][m["id"]]["input_rev"] = _stop_line_input_rev(m, p)
                                except OSError:
                                    pass
                            continue
                    except Exception:
                        pass  # fail-open: 중단선 판정 오류로 자동 해제를 막지 않는다
                # 상한 초과여도 잠그지 않는다(C). 순서는 점수로만 정한다.
                ready_n += 1
                unlocked.append(m["id"])
                if not dry:
                    backup(p, stamp)
                    t = clear_blockers(p.read_text(encoding="utf-8", errors="ignore"), m)
                    _kept_w, _ghosts_w = find_ghost_deps(deps_of(m), index)
                    if _ghosts_w:
                        t = _strip_ghost_deps_fm(t, _ghosts_w)
                    t = set_fm(t, "ready", "true")
                    t = set_fm(t, "status", "대기")
                    # 261226 keyring_4 INTAKE_NRR_CLEAR_V1: 입구검사 반송 사유는 해제 시 지운다
                    # (return_count 는 그대로 — 반복 차단 누적을 루프 가드가 센다).
                    if _intake_u:
                        t = set_fm(t, "not_ready_reason", "")
                    _ghost_note_w = f" [유령 선행 차단(DB 미존재): {_ghosts_w}]" if _ghosts_w else ""
                    t += (f"\n- {now:%Y-%m-%d %H:%M} dep_unlock: 선행 완료/낡은 차단 "
                          f"확인해 ready 해제 (deps={_kept_w}){_ghost_note_w}\n")
                    p.write_text(t, encoding="utf-8")
            elif not dry and (unmet or not passed or human_blocked(m) or blockers)                     and (not str(m.get("blocked_reason") or "").strip()
                         or stale_reason(m.get("blocked_reason"), m.get("status"))):
                # B(b) 확장: 이미 ready=false인데 사유 칸이 빈 차단(본문 선행 등)도
                # blocked_reason에 기록해 사유없는 차단을 남기지 않는다.
                _why = []
                if unmet:
                    _why.append("선행 미완료: " + ",".join(unmet))
                if not passed:
                    _why.append("재개시각 대기: " + str(m.get("resume_after") or ""))
                if human_blocked(m):
                    _why.append("사람 승인/결정 대기")
                if blockers:
                    _why.append("차단 사유 잔존: " + ",".join(blockers))
                backup(p, stamp)
                t = p.read_text(encoding="utf-8", errors="ignore")
                t = set_fm(t, "blocked_reason", "; ".join(_why).replace(chr(34), chr(39)))
                t += (f"\n- {now:%Y-%m-%d %H:%M} dep_unlock: 차단 사유 기록 "
                      f"({chr(59).join(_why)})\n")
                p.write_text(t, encoding="utf-8")
            continue
        if ready == "true":
            _locked = locked_ticket_reason(m)
            real_block = bool(blockers) or human_blocked(m) or bool(_locked) or not passed \
                or (has_deps and not done)
            if real_block:
                demoted.append(m["id"])
                # 2026-12-22 B(b): 강등 사유를 blocked_reason에 남긴다.
                # 기존 의미 있는 사유는 보존하고, 비었거나 낡은 표시만 교체.
                _why = []
                if _locked:
                    _why.append("잠금/상태불일치: " + _locked)
                if has_deps and not done:
                    _why.append("선행 미완료: " + ",".join(unmet))
                if not passed:
                    _why.append("재개시각 대기: " + str(m.get("resume_after") or ""))
                if human_blocked(m):
                    _why.append("사람 승인/결정 대기")
                if blockers:
                    _why.append("차단 사유 잔존: " + ",".join(blockers))
                _demote_reason = "; ".join(_why) or "차단 사유 잔존"
                if not dry:
                    backup(p, stamp)
                    t = p.read_text(encoding="utf-8", errors="ignore")
                    t = set_fm(t, "ready", "false")
                    if (not str(m.get("blocked_reason") or "").strip()
                            or stale_reason(m.get("blocked_reason"), m.get("status"))):
                        t = set_fm(t, "blocked_reason",
                                   _demote_reason.replace('"', "'"))
                    t += (f"\n- {now:%Y-%m-%d %H:%M} dep_unlock: 차단 사유 잔존이라 "
                          f"ready=false 로 바로잡음 (사유={_demote_reason} "
                          f"blockers={blockers} unmet={unmet} "
                          f"resume_passed={passed})\n")
                    p.write_text(t, encoding="utf-8")
            elif stale:
                if not dry:
                    backup(p, stamp)
                    t = clear_blockers(p.read_text(encoding="utf-8", errors="ignore"), m)
                    t += (f"\n- {now:%Y-%m-%d %H:%M} dep_unlock: 낡은 차단 표시 "
                          f"정리 {stale} (ready 유지)\n")
                    p.write_text(t, encoding="utf-8")
                unlocked.append(m["id"] + "(표시정리)")

    # 2b) 261226 kr25: 대기 폴더에 남은 유령 점유(claimed_by 잔류) 청소.
    #   claim 입구(_claim_gate_block)는 status 가 진행중이 아니면
    #   "점유 표시 잔류(claimed_by: X)" 로 아무도 못 잡게 막는다. 그런데 회수·반납이
    #   claimed_by 를 못 비운 채 대기로 돌아오면 그 티켓은 영영 죽는다(ready=true 인데도).
    residue_cleared = []
    if os.environ.get("WAIT_CLAIM_RESIDUE_CLEAN_V1", "1") != "0":
        for p in folder_files("대기"):
            try:
                m = meta(p)
            except Exception:
                continue
            _cb = str(m.get("claimed_by") or "").strip()
            _st = str(m.get("status") or "").strip()
            if not _cb or _st == "진행중":
                continue
            residue_cleared.append(m.get("id") or p.stem)
            if dry:
                continue
            try:
                backup(p, stamp)
                t = p.read_text(encoding="utf-8", errors="ignore")
                for k in ("claimed_by", "claimed_at", "lease_until", "reclaim_asked_at"):
                    if str(m.get(k) or "").strip():
                        t = set_fm(t, k, "")
                t += (f"\n- {now:%Y-%m-%d %H:%M} dep_unlock: 대기 폴더 유령 점유 청소 "
                      f"(claimed_by={_cb}, status={_st or ''})\n")
                p.write_text(t, encoding="utf-8")
            except Exception:
                pass

    # 2c) 261226 kr25: 진행중인데 ready=false 로 얼어붙은 티켓.
    #   dep_unlock 은 대기·보류만 봤다. 그래서 진행중 티켓이 "재개시각 대기" 같은
    #   낡은 사유를 단 채 ready=false 로 남으면 아무도 못 잡고(진행중이라 대기 아님),
    #   그 파일을 쥔 채 다른 티켓을 전부 막았다(261226-215 · queue_board.py).
    doing_unblocked = []
    if os.environ.get("DOING_STALE_UNBLOCK_V1", "1") != "0":
        for p in folder_files("진행중"):
            try:
                m = meta(p, body=True)
            except Exception:
                continue
            if str(m.get("ready") or "").strip().lower() != "false":
                continue
            _br = str(m.get("blocked_reason") or "").strip()
            if not _br:
                continue
            # 낡은 사유만 푼다: 재개시각이 지났거나, stale_reason 이 인정하는 표시.
            # 사람 지시·파일 순서 대기처럼 지금도 유효한 사유는 건드리지 않는다.
            if not (_br.startswith("재개시각 대기") or stale_reason(_br, m.get("status"))):
                continue
            has_deps, done, unmet = deps_done(m, index)
            passed = resume_passed(m, now)
            if not passed or unmet:
                continue
            _lk = locked_ticket_reason(m)
            if _lk and not _lk.startswith("status_mismatch"):
                continue
            if human_blocked(m):
                continue
            doing_unblocked.append(m.get("id") or p.stem)
            if dry:
                continue
            try:
                backup(p, stamp)
                t = p.read_text(encoding="utf-8", errors="ignore")
                t = clear_blockers(t, m)
                t = set_fm(t, "ready", "true")
                t += (f"\n- {now:%Y-%m-%d %H:%M} dep_unlock: 진행중 티켓의 낡은 차단 해제 "
                      f"(ready=true, 사유={_br[:60]})\n")
                p.write_text(t, encoding="utf-8")
            except Exception:
                pass

    # 261229-587 QUEUE_3BIN_V1: 3칸 분리(대기/결정대기/시간대기) — ENV=0 롤백
    three_bin = three_bin_pass(now, dry, stamp)

    # 3) 보류 승격 (무삭제·원자적 전환; ENV=0 시 위험 삭제 fallback 없이 변경 중단)
    wait_n = ready_n  # 막힘(ready=false)은 상한에 안 센다
    cands = []
    for p in folder_files("보류"):
        m = meta(p, body=True)
        ok, _ov_flag, _why = _hold_promotable(m, index, busy, now)
        if not ok:
            continue
        try:
            prio = int(float(str(m.get("priority") or m.get("prio") or 9)))
        except ValueError:
            prio = 9
        cands.append((prio, p.stat().st_mtime, p, m))
    cands.sort(key=lambda x: (x[0], x[1]))
    for prio, _mt, p, m in cands:
        if not atomic_hold:
            aborted_hold.append(m["id"])
            kept.append(m["id"])
            continue
        cur_busy = _busy_files() if AUTO_HEAL_V1 else []
        st_res, tid, ov_flag, m_ok = _promote_hold_ticket(
            p, now, stamp, index, cur_busy, dry)
        if st_res == "promoted":
            promoted.append(tid)
            wait_n += 1
            if ov_flag:
                overlap_unblocked.append(tid)
            if m_ok is False:
                mirror_failed.append(tid)
        elif st_res == "recovered":
            recovered.append(tid)
            promoted.append(tid)
            wait_n += 1
            if ov_flag:
                overlap_unblocked.append(tid)
            if m_ok is False:
                mirror_failed.append(tid)
        elif st_res == "kept":
            kept.append(tid or m["id"])
        elif st_res == "source_changed":
            source_changed.append(tid or m["id"])
            kept.append(tid or m["id"])

    # 직전 실행에서 archive 후 미러만 실패/중단된 저널 건 멱등 재시도
    if atomic_hold and not dry and (BAK / "journal").is_dir():
        for jp in sorted((BAK / "journal").glob("*.json")):
            jdata = _read_journal(jp)
            if not jdata:
                continue
            jdst = pathlib.Path(jdata.get("dst", ""))
            if _recoverable_mirror(jdata, jdst):
                if jdst.exists():
                    m_ok = _mirror_via_transition(jdst)
                    jdata["state"] = "archived" if m_ok is False else "completed"
                    jdata["mirror_ok"] = m_ok
                    _write_journal(jp, jdata)
                    if m_ok is False and jdata.get("tid") not in mirror_failed:
                        mirror_failed.append(jdata.get("tid", ""))

    if stop_line_on and stop_line_state.get("_changed") and not dry:
        _stop_line_save_state(stop_line_state)
        stop_line_state.pop("_changed", None)
    resume_auto_unblock = _wish4_resume_auto_unblock(now, dry, stamp, index)
    wake_after_unlock = _emit_wake_after_unlock(unlocked, dry)
    print(json.dumps({"intake_loop_held": intake_loop_held,
                      "stop_line_held": stop_line_held,
                      "stop_line_skipped": stop_line_skipped,
                      "stop_line_wire_v1": 1 if stop_line_on else 0,
                      "escalated_reclaim_held": escalated_reclaim_held,
                      "doing_unblocked": doing_unblocked,
                      "residue_cleared": residue_cleared,
                      "unlocked": unlocked, "demoted_ready_false": demoted,
                      "wake_after_unlock": wake_after_unlock,
                      "promoted_from_hold": promoted,
                      "recovered_from_hold": recovered,
                      "promotable_kept_cap": kept,
                      "aborted_hold_promote": aborted_hold,
                      "source_changed_hold": source_changed,
                      "mirror_failed": mirror_failed,
                      "overlap_unblocked": overlap_unblocked,
                      "stale_resume_cleared": stale_resume_cleared,
                      "dep_cycles": dep_cycles,
                      "resume_auto_unblock": resume_auto_unblock,
                      "auto_heal_v1": AUTO_HEAL_V1,
                      "hold_promote_atomic_v1": 1 if atomic_hold else 0,
                      "three_bin": three_bin,
                      "count": len(unlocked) + len(promoted), "dry_run": dry},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())