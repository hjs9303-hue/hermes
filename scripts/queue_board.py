#!/usr/bin/env python3
"""queue_board.py — 백로그 큐(폴더형) 로컬 보드 진입점/라우터. LLM 호출 0.

폴더가 곧 상태다:
  <root>/대기/            아무도 안 잡은 티켓
  <root>/진행중/<who>/    선점한 티켓
  <root>/완료/            끝난 티켓

261225-P1-QUEUE-BOARD-SPLIT: 8,375줄 단일 파일을 기능별 코어 모듈로 나눴다(기존 CLI·import 100% 호환).
  구현(scripts/zr_modules/):
    qb_split_base.py     공통 상수·기본 유틸·알림/검증 재수출·준비팩·dbself·quadrant·context
    qb_split_store.py    티켓 파싱/기록(write_fm)·상태이동·queue.db 미러·SQLite WAL·파일목록·임대(lease)
    qb_split_tickets.py  집계·산출물 시각·만료·일꾼 생존·티켓 id·가짜완료 벌칙
    qb_split_guard.py    중복/의존·팀·가드·대상파일 해석·usable·교훈·파일충돌
    qb_split_pick.py     바통/5-Why·직전 프로젝트·pick_next·상태저장·체인·티켓번호·번호매핑
    qb_split_intake.py   입구 검사·add(enqueue)·중복경고·목록(list)
    qb_split_claim.py    스킬 라우터·precheck·선점 문맥·선점 관문·approve·claim·격리
    qb_split_close.py    touch·next·교훈기록·빠른반려·스토어동기화·recheck·완료(done)
    qb_split_flow.py     block·normalize·cancel·handoff·release·sync·rework·ban·maint
    qb_split_repair.py   보드락·pmerge·counts SSOT·NAS 스풀·자동치유·좀비회수·3진아웃
  이 파일은 경로 부트스트랩 · Strangler 위임 껍데기 · 파트 로드/namespace 동기화 ·
  queue_board_verify/queue_gate_helpers 배선 · CLI(main/argparse) 만 맡는다.

사용)
  python3 ~/.hermes/scripts/queue_board.py list
  python3 ~/.hermes/scripts/queue_board.py next --who keyring
  python3 ~/.hermes/scripts/queue_board.py claim --id 261225-P1-QUEUE-BOARD-SPLIT --who pickle_3
  python3 ~/.hermes/scripts/queue_board.py done --id Q2 --summary "..." --files a.pdf,b.pdf
  python3 ~/.hermes/scripts/queue_board.py block --id Q5 --reason "..." --decision-owner "총괄팀" --resume-after "2026-12-20"
  python3 ~/.hermes/scripts/queue_board.py add --title "..." --owner keyring --priority 2 --content "..."
  python3 ~/.hermes/scripts/queue_board.py normalize | cancel | handoff | release | rework | ban | maint
  python3 ~/.hermes/scripts/queue_board.py quadrant --compare | context | syncmap | approve | recheck
  python3 ~/.hermes/scripts/queue_board.py pmerge | dbself | autoheal | counts
  (v3~v10 규칙·이력 원문은 분할 전 백업 머리말 참고: ~/.hermes/backups/qb_split_261225/queue_board.py.bak)
"""
import sys as _qdb_sys
if "/home/fred9303/.hermes/scripts" not in _qdb_sys.path:
    _qdb_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import qdb_query  # noqa: F401
import sys as _qb_sys
from pathlib import Path as _qb_Path
if str(_qb_Path(__file__).resolve().parent) not in _qb_sys.path:
    _qb_sys.path.insert(0, str(_qb_Path(__file__).resolve().parent))

import argparse
import os
import sys

_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if _SCRIPT_DIR not in sys.path:
    sys.path.insert(0, _SCRIPT_DIR)
# 261225-P1-QUEUE-BOARD-SPLIT: 이 모듈(facade)이 정본 — 파트 함수도 이 namespace 를 본다.
_QB_FACADE = sys.modules[__name__]


# ---------- QB_STRANGLER_V1 위임 껍데기 (파트로 옮기지 않고 facade 에 둔다: __name__ == 이 facade) ----------
def cmd_add(*args, **kwargs):  # QB_STRANGLER_V1
    import sys as _s
    from qb_modules import qb_add as _m
    return _m.cmd_add_impl(_s.modules[__name__], *args, **kwargs)


def _cmd_claim_locked(*args, **kwargs):  # QB_STRANGLER_V1
    import sys as _s
    from qb_modules import qb_claim as _m
    return _m._cmd_claim_locked_impl(_s.modules[__name__], *args, **kwargs)


def _close(*args, **kwargs):  # QB_STRANGLER_V1
    import sys as _s
    from qb_modules import qb_close as _m
    return _m._close_impl(_s.modules[__name__], *args, **kwargs)



# ---------- 261225-P1-QUEUE-BOARD-SPLIT: 분할 파트 로드 + namespace 합집합 동기화 ----------
from zr_modules import (  # noqa: E402
    qb_split_base, qb_split_store, qb_split_tickets, qb_split_guard, qb_split_pick,
    qb_split_intake, qb_split_claim, qb_split_close, qb_split_flow, qb_split_repair,
)

_PART_MODULES = (
    qb_split_base, qb_split_store, qb_split_tickets, qb_split_guard, qb_split_pick,
    qb_split_intake, qb_split_claim, qb_split_close, qb_split_flow, qb_split_repair,
)


def _qb_join_namespaces():
    """facade(queue_board) ↔ 파트 모듈의 전역 이름을 합집합으로 맞춘다.

    - 파트가 정의한 이름(밑줄 포함)을 이 facade 로 가져온다(이미 있는 facade 이름이 우선).
    - facade 의 전체 이름을 각 파트 모듈 전역에 주입한다 → 파트 함수가 다른 파트/공용
      함수·상수를 그대로 호출할 수 있다(런타임 이름 조회는 각 모듈 __dict__).
    """
    for _m in _PART_MODULES:
        for _k, _v in list(vars(_m).items()):
            if _k.startswith("__") and _k.endswith("__"):
                continue
            globals().setdefault(_k, _v)
    _all = {_k: _v for _k, _v in globals().items() if not (_k.startswith("__") and _k.endswith("__"))}
    for _m in _PART_MODULES:
        _md = vars(_m)
        for _k, _v in _all.items():
            if _k not in _md:
                _md[_k] = _v
    return _all


_QB_NAMESPACE = _qb_join_namespaces()


# ---------- 261227 QB_COMMENT_V1: 티켓 댓글(comment) — 티켓 .md 맨 아래 '## 댓글 / 의견' 1줄 ----------
_COMMENT_SECTION = "## 댓글 / 의견"

# ---------- 261229 COMMENT_SCOPE_GUARD_V1: 댓글 티켓 찾기 경로 경계 가드 ----------
# queue.db filename(색인)을 root 와 단순 결합하면 절대경로·../·심링크로 root 밖 파일을 읽을 수 있다.
# 허용: 상대경로 + 첫 칸 대기/진행중/보류/완료/제안함/취소 + ..·dot·.bak 금지
#       + 구성요소 심링크 거부 + resolve() 가 rootp 안. 롤백: COMMENT_SCOPE_GUARD_V1=0.
_COMMENT_SAFE_TOPDIRS = ("대기", "진행중", "보류", "완료", "제안함", "취소")


def _comment_scope_guard_on():
    return str(os.environ.get("COMMENT_SCOPE_GUARD_V1", "1")).strip().lower() not in (
        "0", "false", "off", "no")


def _comment_safe_ticket_path(rootp, fn):
    """queue.db filename → rootp 안의 안전한 티켓 경로. 안전하지 않으면 None."""
    try:
        fn = str(fn or "")
        if not fn or "\x00" in fn:
            return None
        if fn.startswith("/") or os.path.isabs(fn):
            return None
        if ".bak" in fn:
            return None
        _parts = fn.split("/")
        if len(_parts) < 2:
            return None
        if any((not _p) or _p.startswith(".") for _p in _parts):
            return None
        if _parts[0] not in _COMMENT_SAFE_TOPDIRS:
            return None
        _root_r = _qb_Path(rootp).resolve()
        _cur = _root_r
        for _p in _parts:
            _cur = _cur / _p
            if _cur.is_symlink():
                return None
        _cand_r = _cur.resolve()
        try:
            _cand_r.relative_to(_root_r)
        except ValueError:
            return None
        if _cand_r == _root_r:
            return None
        return _cand_r
    except Exception:
        return None


def _comment_find_ticket(root, tid):
    """대기·진행중·보류·완료에서 티켓ID 파일을 찾는다.

    261228 INTAKE_5FIELDS_V1: queue.db 단건 조회 우선(롤백: INTAKE_5FIELDS_V1=0).
    파일명은 힌트일 뿐, 내부 정본 ID(meta id)가 정확히 같은 파일만 고른다.
    같은 ID 파일이 둘 이상이면 쓰지 않고 멈추도록 (None, {"_comment_dup": [경로...]}) 를 반환한다.
    """
    tid_u = str(tid or "").strip().upper()
    _i5_on = str(os.environ.get("INTAKE_5FIELDS_V1", "1")).strip().lower() not in (
        "0", "false", "off", "no")
    if _i5_on:
        try:
            import sqlite3 as _q5_sq
            _rootp = _qb_Path(root)
            _cands_db = []
            _env_db = str(os.environ.get("QUEUE_DB_PATH", "") or "").strip()
            if _env_db:
                # 261228 BLINDSPOT-AUDIT1(keyring_3_2): QUEUE_DB_PATH 를 명시했는데 그 파일이 없으면
                # 실 queue.db(~/.hermes/state/queue.db)로 폴백하지 않고 기존 rglob 경로로 간다.
                if not os.path.exists(_env_db):
                    raise FileNotFoundError(_env_db)
                _cands_db.append(_env_db)
            else:
                _cands_db += [str(_rootp / "queue.db"),
                              str(_qb_Path.home() / ".hermes/state/queue.db")]
            _db = next((c for c in _cands_db if c and os.path.exists(c)), "")
            if _db:
                _con = _q5_sq.connect("file:%s?mode=ro" % _db, uri=True, timeout=2)
                try:
                    _rows = _con.execute(
                        "select filename, id, folder, status from tickets "
                        "where upper(trim(id))=?", (tid_u,)).fetchall()
                finally:
                    _con.close()
                _found = {}
                for _fn, _rid, _folder, _status in _rows:
                    _fn = str(_fn or "")
                    if not _fn.endswith(".md") or ".bak" in _fn:
                        continue
                    if _comment_scope_guard_on():
                        # 261229 COMMENT_SCOPE_GUARD_V1: 색인 filename 은 rootp 안 상대경로만 허용
                        _fp = _comment_safe_ticket_path(_rootp, _fn)
                        if _fp is None:
                            continue
                    else:
                        _fp = _rootp / _fn
                    if not (_fp.is_file() and not _fp.name.startswith(".")):
                        continue
                    try:
                        _meta, _body = parse(_fp)
                    except Exception:
                        continue
                    _mid = str(_meta.get("id") or "").strip().strip('"').strip("'").strip().upper()
                    if _mid and _mid == tid_u:
                        _found[str(_fp)] = (_fp, _meta)
                _exact = list(_found.values())
                if len(_exact) > 1:
                    return None, {"_comment_dup": [str(fp) for fp, _ in _exact]}
                if _exact:
                    return _exact[0]
                # 261228 BLINDSPOT-AUDIT1(keyring_3_2): queue.db에 정확 ID 0건이면
                # (색인 지연·색인 밖 폴더 등) 레거시 전수 탐색으로 넘어가 정본 ID로 한 번 더 확인한다.
                raise LookupError("comment_ticket_not_indexed")
        except Exception:
            pass  # queue.db 조회 불가 시 기존 rglob 경로로 폴백
    dirs = [_qb_Path(root) / d for d in ("대기", "진행중", "보류", "완료")]
    cands, others = [], []
    for d in dirs:
        if not d.exists():
            continue
        try:
            for fp in d.rglob("*.md"):
                if _comment_scope_guard_on() and fp.is_symlink():
                    continue  # 261229 COMMENT_SCOPE_GUARD_V1: 레거시 탐색도 심링크 파일은 건너뛴다
                if not fp.is_file() or ".bak" in fp.name or fp.name.startswith("."):
                    continue
                if tid_u in fp.name.upper():
                    cands.append(fp)
                else:
                    others.append(fp)
        except OSError:
            continue
    exact = []
    for fp in sorted(cands, key=lambda x: x.name) + sorted(others, key=lambda x: x.name):
        try:
            meta, _ = parse(fp)
        except Exception:
            continue
        mid = str(meta.get("id") or "").strip().strip('"').strip("'").strip().upper()
        if mid and mid == tid_u:
            exact.append((fp, meta))
    if len(exact) > 1:
        return None, {"_comment_dup": [str(fp) for fp, _ in exact]}
    if exact:
        return exact[0]
    return None, {}

def cmd_comment(a):
    """티켓 .md 에 한 줄 댓글/의견을 단다(깃허브 이슈 코멘트처럼).

    형식: queue_board.py comment --id <티켓ID> --who <이름> "<한 줄 의견>"
    - '## 댓글 / 의견' 절이 없으면 만들고, 있으면 그 절 끝에 누적한다.
    - '- [YYYY-MM-DD HH:MM] **<who>**: <내용>' (줄바꿈→공백, 500자 상한)
    - 기본은 조용히 파일만 기록. --notify 를 주면 #총괄 에 '[댓글 <ID>] <who>: <요약>' 1줄 발송.
    - 롤백: QB_COMMENT_V1=0 → 비활성(rc=2, 파일 무변).
    """
    import re as _qbc_re
    if str(os.environ.get("QB_COMMENT_V1", "1")).strip() == "0":
        say("[error] comment 비활성(QB_COMMENT_V1=0)")
        return 2
    root = _qb_Path(a.root)
    tid = str(getattr(a, "id", "") or "").strip()
    who = str(getattr(a, "who", "") or "").strip() or "queue_board"
    raw = getattr(a, "text", None) or []
    if isinstance(raw, str):
        raw = [raw]
    text = _qbc_re.sub(r"\s+", " ", " ".join(str(t) for t in raw)).strip()
    if not tid:
        say("[error] --id 가 필요합니다.")
        return 2
    if not text:
        say("[error] 댓글 내용이 비어 있습니다.")
        return 2
    if len(text) > 500:
        text = text[:500].rstrip()
    p, _meta0 = _comment_find_ticket(root, tid)
    if not p:
        _dup = _meta0.get("_comment_dup") or []
        if _dup:
            say(f"[error] {tid} 정본 ID 파일이 {len(_dup)}개라 쓰지 않고 멈춥니다: {', '.join(_dup)}")
            return 2
        say(f"[error] {tid} 티켓을 찾지 못했습니다(대기·진행중·보류·완료).")
        return 2
    try:
        meta, body = parse(p)
        _mid = str(meta.get("id") or "").strip().strip('"').strip("'").strip().upper()
        if _mid != tid.strip().upper():
            say(f"[error] 쓰기 직전 ID 재확인 실패: 요청 {tid} != 파일 정본 {_mid or '(없음)'} — 쓰지 않음")
            return 2
        from datetime import datetime as _qbc_dt
        ts = _qbc_dt.now().strftime("%Y-%m-%d %H:%M")
        entry = f"- [{ts}] **{who}**: {text}"
        lines = body.splitlines()
        h_idx = None
        for i, ln in enumerate(lines):
            if ln.strip() == _COMMENT_SECTION:
                h_idx = i
                break
        if h_idx is None:
            new_body = body.rstrip("\n")
            if new_body:
                new_body += "\n\n"
            new_body += f"{_COMMENT_SECTION}\n{entry}\n"
        else:
            end = len(lines)
            for j in range(h_idx + 1, len(lines)):
                if lines[j].lstrip().startswith("## "):
                    end = j
                    break
            ins = h_idx
            for j in range(end - 1, h_idx, -1):
                if lines[j].strip():
                    ins = j
                    break
            lines.insert(ins + 1, entry)
            new_body = "\n".join(lines).rstrip("\n") + "\n"
        write_fm(p, meta, new_body)
    except Exception as exc:  # noqa: BLE001
        say(f"[error] comment 실패: {exc}")
        return 2
    _tid_out = str(meta.get("id") or tid)
    say(f"COMMENTED:{_tid_out}:{p.parent.name}/{p.name}")
    if getattr(a, "notify", False):
        try:
            import team_bus as _qbc_tb
            _res = _qbc_tb.send("#총괄", f"[댓글 {_tid_out}] {who}: {text[:200]}",
                                source=who, kind="info", ticket=_tid_out)
            if not _res.get("ok"):
                say(f"[warn] #총괄 알림 실패: {_res.get('detail')}")
        except Exception as exc:  # noqa: BLE001
            say(f"[warn] #총괄 알림 실패: {exc}")
    return 0


# ---------- 261228-BOOST10X1 #2 완료 전용 출구(fast-close) — 신규 AI 0회 종결 ----------
#   검증 PASS 영수증(READY_TO_CLOSE·CANDIDATE_DONE·verify.ok·checks ok·rc int 0·lease_token 규칙·
#   lease_epoch·current file sha256)을 재사용해 재선점·재검증 없이 완료/ 로 옮긴다.
#   구현 정본: zr_modules/fast_close_exit.py · 롤백: FAST_CLOSE_EXIT_V1=0(아무 파일도 안 바꿈)
def cmd_fast_close(a):
    from zr_modules import fast_close_exit as _fce
    return _fce.cmd_fast_close(a, qb=sys.modules[__name__])


# ---------- 261227 QB_ROLE_FILTER_V1: worker_status role 기반 next/claim 매칭 필터 ----------
def _qb_role_filter_on():
    return str(os.environ.get("QB_ROLE_FILTER_V1", "1")).strip() != "0"


def _qb_worker_status_role(who):
    """worker_status/<who>.json 의 role(소문자). 파일 없으면 ''."""
    w = str(who or "").strip().lower()
    if not w:
        return ""
    try:
        import json as _qbr_json
        p = _qb_Path(os.path.expanduser("~/.hermes/worker_status")) / f"{w}.json"
        d = _qbr_json.loads(p.read_text(encoding="utf-8"))
        return str((d or {}).get("role") or "").strip().lower()
    except Exception:
        return ""


def _qb_ticket_role_of(meta):
    raw = str((meta or {}).get("role") or "").strip().strip('"').lower()
    if not raw:
        return ""
    if raw in ("design", "design_only", "design-only"):
        return "design"
    if raw in ("review", "검수"):
        return "review"
    if raw in ("exec", "execution", "bugfix", "실행"):
        return "exec"
    return raw


def _qb_worker_class(who):
    w = str(who or "").strip().lower()
    if w.startswith("gemini"):
        return "design"
    if w.startswith("queing") or w.startswith("queuing"):
        return "review"
    if w.startswith(("codex_auto", "keyring", "muse", "pickle")):
        return "exec"
    return ""


def _qb_role_check(who, meta):
    """(허용?, 사유). QB_ROLE_FILTER_V1=0 이면 기존 로직(항상 허용)."""
    if not _qb_role_filter_on():
        return True, ""
    w = str(who or "").strip().lower()
    ws_role = _qb_worker_status_role(w)
    t_role = _qb_ticket_role_of(meta)
    if ws_role == "design_only":
        if t_role == "design":
            return True, ""
        return False, ("blocked: design_only_cannot_claim_exec — %s(role=design_only) 은 "
                       "role: design/design_only 티켓만 가져갈 수 있습니다(티켓 role=%s)"
                       % (w, t_role or "미표시(기본 exec)"))
    if t_role:
        cls = _qb_worker_class(w)
        if cls != t_role:
            return False, ("blocked: role_mismatch — 티켓 role=%s ↔ %s 분류=%s"
                           % (t_role, w, cls or "미상"))
    return True, ""


_qbr_orig_pick_next = pick_next


def pick_next(root, who, help_others=False, exclude=None):
    """QB_ROLE_FILTER_V1: role 불일치 티켓을 후보에서 빼고 기존 pick_next 를 부른다.

    261228 WORK_CORE_SOURCE_CLOSE_V1: 별칭 영수증으로 원천 티켓 마감이 가능한데 아직 열린 티켓도
    후보에서 뺀다(중복 선점 방지). 롤백: WORK_CORE_SOURCE_CLOSE_V1=0.
    """
    _excl = set(exclude or ())
    try:
        if str(os.environ.get("WORK_CORE_SOURCE_CLOSE_V1", "1")).strip().lower() not in ("0", "false", "off", "no", ""):
            from zr_modules import fast_close_exit as _fce_sc
            for _sc_sid in (_fce_sc.source_close_pending_ids(root) or []):
                try:
                    _scp, _scm = find_ticket(root, _sc_sid)
                except Exception:
                    _scp = None
                if _scp is not None:
                    _excl.add(str(_scp))
    except Exception:
        pass
    if not _qb_role_filter_on():
        if not _excl:
            return _qbr_orig_pick_next(root, who, help_others, exclude=exclude)
        return _qbr_orig_pick_next(root, who, help_others, exclude=_excl)
    try:
        for _rp in pending_files(root):
            if str(_rp) in _excl:
                continue
            try:
                _rm, _ = parse(_rp)
            except Exception:
                continue
            _rok, _ = _qb_role_check(who, _rm)
            if not _rok:
                _excl.add(str(_rp))
    except Exception:
        pass
    return _qbr_orig_pick_next(root, who, help_others, exclude=_excl)


_qbr_orig_create_from_pool = create_from_pool


def create_from_pool(root, who, no_event=False):
    """design_only 일꾼에게는 상시 풀(일반 실행 티켓) 배정을 막는다(QB_ROLE_FILTER_V1)."""
    if _qb_role_filter_on() and _qb_worker_status_role(who) == "design_only":
        return None
    return _qbr_orig_create_from_pool(root, who, no_event)


_qbr_orig_cmd_next = cmd_next


def cmd_next(a):
    try:
        _rn_who = str(getattr(a, "who", "") or "").strip().lower()
        if _qb_role_filter_on() and _qb_worker_status_role(_rn_who) == "design_only":
            _rn_root = _qb_Path(a.root)
            _rn_total = 0
            _rn_design = 0
            for _rp in pending_files(_rn_root):
                _rn_total += 1
                try:
                    _rm, _ = parse(_rp)
                except Exception:
                    continue
                if _qb_ticket_role_of(_rm) == "design":
                    _rn_design += 1
            if _rn_design == 0 and _rn_total > 0:
                say(f"[role] {_rn_who}: role=design_only — role: design/design_only 티켓만 가져갈 수 있습니다. "
                    f"blocked: design_only_cannot_claim_exec")
                return 1
    except Exception:
        pass
    return _qbr_orig_cmd_next(a)


_qbr_orig_cmd_claim = cmd_claim


# ---------- 261229 HANDOFF_CHECKPOINT_V1: 중단·반납 자동 이어달리기 체크포인트 ----------
#   반납(release)·인수인계(handoff) 성공 뒤 state/handoff_checkpoints/{ticket_id}.json 자동 저장,
#   다음 claim 성공 뒤 '[이어달리기 체크포인트 재개]' 출력 + resumed 표시.
#   롤백: HANDOFF_CHECKPOINT_V1=0. 실패는 전부 fail-open(큐 동작 방해 0).
def _hc_v1_on():
    return str(os.environ.get("HANDOFF_CHECKPOINT_V1", "1")).strip().lower() not in ("0", "false", "off", "no", "")


def _hc_v1_save(root, tid, phase, reason="", who="", summary=""):
    if not _hc_v1_on() or not str(tid or "").strip():
        return None
    try:
        # 실 보드(local_queue) 밖의 임시 root(시험·미리보기)는 건드리지 않는다 — HANDOFF_CHECKPOINT_ANY_ROOT=1 이면 허용
        if str(os.environ.get("HANDOFF_CHECKPOINT_ANY_ROOT", "0")).strip() != "1":
            _hc_canon = str((_qb_Path.home() / ".hermes" / "local_queue").resolve())
            if not str(_qb_Path(root).resolve()).startswith(_hc_canon):
                return None
        from zr_modules import handoff_checkpoint_v1 as _hc
        _p, _m = find_ticket(_qb_Path(root), tid)
        if _p is None:
            return None
        try:
            _body = parse(_p)[1]
        except Exception:
            _body = ""
        return _hc.save_checkpoint(str(_m.get("id") or tid), ticket_path=str(_p), meta=_m, body=_body,
                                   reason=reason, who=(who or _m.get("claimed_by") or ""), phase=phase,
                                   summary=summary)
    except Exception:
        return None


def _hc_v1_resume(a, rc):
    if rc != 0 or not _hc_v1_on():
        return
    try:
        from zr_modules import handoff_checkpoint_v1 as _hc
        _tid = str(getattr(a, "id", "") or "")
        _cp = _hc.load_checkpoint(_tid, max_age_days=14)
        if not _cp:
            return
        _rl = _hc.resume_lines(_cp)
        if _rl:
            say("[이어달리기 체크포인트 재개]")
            for _ln in _rl:
                say("  " + _ln)
            _hc.mark_resumed(_tid, getattr(a, "who", "") or "")
    except Exception:
        pass


def cmd_claim(a):
    """QB_ROLE_FILTER_V1: design_only·role 불일치를 claim 입구에서 먼저 막는다."""
    if getattr(a, "receipt", ""):
        os.environ["QB_RECEIPT_RUN_ID"] = str(a.receipt).strip()
    try:  # 261228 WORK_CORE_SOURCE_CLOSE_V1: 원천 마감 대기 티켓은 선점 대신 source_close 대상
        if str(os.environ.get("WORK_CORE_SOURCE_CLOSE_V1", "1")).strip().lower() not in ("0", "false", "off", "no", ""):
            from zr_modules import fast_close_exit as _fce_sc
            if str(getattr(a, "id", "") or "") in (_fce_sc.source_close_pending_ids(getattr(a, "root", None)) or []):
                say(f"[대기] {getattr(a, 'id', '')} 선점 차단 — 원천 마감(source_close) 대상입니다(영수증 검증 완료, work_core 자동마감 대기)")
                return 2
    except Exception:
        pass
    try:
        if _qb_role_filter_on():
            _rc_root = _qb_Path(a.root)
            _rc_p, _rc_meta = find_ticket(_rc_root, getattr(a, "id", "") or "")
            if _rc_p is not None and _rc_p.parent.name in ("대기", "보조"):
                _rc_ok, _rc_why = _qb_role_check(getattr(a, "who", ""), _rc_meta)
                if not _rc_ok:
                    say(f"[대기] {getattr(a, 'id', '')} 선점 차단 — {_rc_why}")
                    return 2
    except Exception:
        pass
    _rc_claim = _qbr_orig_cmd_claim(a)
    _hc_v1_resume(a, _rc_claim)  # 261229 HANDOFF_CHECKPOINT_V1: 있으면 바로 이어 달리게 안내
    return _rc_claim


_hc_v1_orig_release = cmd_release


def cmd_release(a):
    """261229 HANDOFF_CHECKPOINT_V1: 반납 성공 뒤 자동 이어달리기 체크포인트 저장(롤백 =0)."""
    _rc_rel = _hc_v1_orig_release(a)
    if _rc_rel == 0:
        _hc_v1_save(getattr(a, "root", None), getattr(a, "id", ""), "release",
                    reason=(getattr(a, "reason", "") or "반납"), who=getattr(a, "who", "") or "",
                    summary=getattr(a, "summary", "") or "")
    return _rc_rel


_hc_v1_orig_handoff = cmd_handoff


def cmd_handoff(a):
    """261229 HANDOFF_CHECKPOINT_V1: 인수인계 성공 뒤 자동 이어달리기 체크포인트 저장(롤백 =0)."""
    _rc_ho = _hc_v1_orig_handoff(a)
    if _rc_ho == 0:
        _hc_v1_save(getattr(a, "root", None), getattr(a, "id", ""), "handoff",
                    reason=(getattr(a, "summary", "") or "인수인계"), who=getattr(a, "who", "") or "",
                    summary=getattr(a, "summary", "") or "")
    return _rc_ho


_qbr_orig_claim_gate_block = _claim_gate_block


class _QBBlockReason(str):
    """261228 PROJ3-BLOCK-STOP-LINE-V1: 차단 사유는 원문 그대로(str)이고 .block_translated 로 5칸 번역을 함께 나른다(판정 변경 0)."""
    block_translated = None


def _qbr_block_with_translation(meta, reason):
    # 261228 PROJ3-BLOCK-STOP-LINE-V1: 차단 사유 번역 동봉(관찰 전용, 문자열 내용 동일). 롤백: BLOCK_STOP_LINE_V1=0
    if not reason:
        return reason
    try:
        if str(os.environ.get("BLOCK_STOP_LINE_V1", "1")).strip() != "0":
            from block_translator_and_stop_line import translate as _bsl_translate
            _m = meta if isinstance(meta, dict) else {}
            _tr = _bsl_translate(str(reason), {"ticket_id": str(_m.get("id") or ""), "hold_reason": str(_m.get("hold_reason") or ""),
                                               "gate_reason": str(_m.get("gate_reason") or ""), "decision_owner": str(_m.get("decision_owner") or ""),
                                               "resume_after": str(_m.get("resume_after") or ""), "rework_count": _m.get("rework_count")}) or {}
            _w = _QBBlockReason(str(reason))
            _w.block_translated = {"cause": _tr.get("cause"), "solver_part": _tr.get("solver_part"),
                                   "required_condition": _tr.get("required_condition"), "release_when": _tr.get("release_when"),
                                   "owner_type": _tr.get("owner_type"), "matched": _tr.get("matched"),
                                   "confidence": _tr.get("confidence"), "rollback_env": "BLOCK_STOP_LINE_V1=0"}
            return _w
    except Exception:
        pass
    return reason


def _claim_gate_block(meta, root, body=None, who=None, completion_only=False):
    """QB_ROLE_FILTER_V1: 다른 입구(pick_next 등)에서도 role 게이트를 먼저 본다.

    261228-QB-RELEASE-CLOSE(슬롯2): completion_only=True 이고 이미 CANDIDATE_DONE 영수증·본문 완료
    근거가 있으며 사람 보류(decision_owner·hold_reason 등)가 없을 때만, 자동 차단 필드
    (ready=false·resume_after·depends_on·waiting_for·자동 blocked_reason)를 뺀 사본으로
    원래 게이트를 판정한다. 나머지 게이트(no_reclaim·owner·파일충돌·sixpack…)는 그대로다.
    롤백: COMPLETION_CLOSE_GATE_V1=0.
    """
    _rg_ok, _rg_why = _qb_role_check(who, meta)
    if not _rg_ok:
        return _qbr_block_with_translation(meta, _rg_why)
    if completion_only:
        try:
            _co_ok, _co_why = _completion_close_allowed(meta, root, body or "")
        except Exception:
            _co_ok, _co_why = False, "gate_exception"
        if _co_ok:
            _m2 = dict(meta or {})
            if str(_m2.get("ready") or "").strip().lower() in ("false", "0", "no", "n"):
                _m2["ready"] = "true"
            for _co_k in ("resume_after", "waiting_for"):
                if str(_m2.get(_co_k) or "").strip():
                    _m2.pop(_co_k, None)
            if str(_m2.get("depends_on") or "").strip():
                _m2.pop("depends_on", None)
            _co_br = str(_m2.get("blocked_reason") or "").strip()
            if _co_br and _auto_blocked_reason_only(_co_br):
                _m2["blocked_reason"] = ""
            return _qbr_block_with_translation(meta, _qbr_orig_claim_gate_block(_m2, root, body, who=who))
    return _qbr_block_with_translation(meta, _qbr_orig_claim_gate_block(meta, root, body, who=who))


def _qb_role_bind_modules():
    """cmd_next 가 실제로 부르는 파트 모듈의 pick_next·create_from_pool 을 이 껍데기로 묶는다."""
    try:
        import sys as _qbr_sys
        for _mn in ("zr_modules.qb_split_close", "zr_modules.qb_split_pick"):
            _mm = _qbr_sys.modules.get(_mn)
            if _mm is None:
                continue
            _mm.pick_next = pick_next
            _mm.create_from_pool = create_from_pool
    except Exception:
        pass


_qb_role_bind_modules()


# ---------- 261227-P0-DIRECT-DONE-MATCH: 직접 done 영수증 대조(최신 1건 · 엄격 rc · fail-closed) ----------
#   ① 최신(latest) 영수증 1건만 사용 — 과거 PASS가 최신 FAIL을 가리지 못하게 한다.
#   ② type(rc) is int and rc == 0 (bool False 차단) + 비어 있지 않은 lease_token 필수.
#   ③ 대조기 예외 시 fail-closed(HOLD).
#   롤백: DIRECT_DONE_MATCH_V1=0 → 안전정지(직접 done 전이 중단, 빈틈 있는 구형 경로 복귀 금지).
def _direct_done_flag_on():
    v = str(os.environ.get("DIRECT_DONE_MATCH_V1", "1")).strip().lower()
    return v not in ("0", "false", "off", "no", "")


def _direct_done_rc0(rc):
    # bool 은 int 하위형이라 False == 0 이 True 가 된다 — type(rc) is int 로 bool 부터 차단한다.
    return type(rc) is int and rc == 0


# ---------- C2_TERMINAL_RECEIPT_EXACT_V1 (261228-RECEIPT-EXIT1, patch 2026-12-28T05:52) ----------
# 검증 끝난 결과만 정확히 종결: 이전세대·누락(rc/run_id/epoch/token/chain)·위조(chain/artifact) 차단.
# 단건 조회: --receipt run_id (또는 QB_RECEIPT_RUN_ID) 주면 그 파일 1개 + 그보다 새 영수증(충돌 확인)만 읽는다.
# 롤백: C2_TERMINAL_RECEIPT_EXACT_V1=0 -> 안전정지(HOLD). 검증 없는 구형 경로로 복귀 금지.
def _c2_terminal_on():
    v = str(os.environ.get("C2_TERMINAL_RECEIPT_EXACT_V1", "1")).strip().lower()
    return v not in ("0", "false", "off", "no", "")

def _terminal_chain_ok(receipt):
    """chain_digest 재계산 대조(in_toto_receipt_audit.compute_chain_digest 와 같은 정본)."""
    import hashlib as _tc_h
    import json as _tc_j
    import re as _tc_re
    cd = str(receipt.get("chain_digest") or "").strip().lower()
    if not _tc_re.match(r"^sha256:[0-9a-f]{64}$", cd):
        return "receipt_chain_digest_missing_or_malformed"
    def _strip(o):
        if isinstance(o, dict):
            return {k: _strip(v) for k, v in o.items() if str(k).lower() != "chain_digest"}
        if isinstance(o, list):
            return [_strip(x) for x in o]
        return o
    raw = _tc_j.dumps(_strip(receipt), sort_keys=True, ensure_ascii=False, separators=(",", ":"), default=str)
    if cd != "sha256:" + _tc_h.sha256(raw.encode("utf-8")).hexdigest():
        return "receipt_chain_digest_mismatch"
    return ""

def _terminal_validate(receipt, receipt_path, ticket_epoch, lease_token=None):
    """정확 종결 판정. 통과면 '', 아니면 HOLD 사유. 누락은 임의 기본값으로 채우지 않는다."""
    import re as _tv_re
    if not _c2_terminal_on():
        return "C2_TERMINAL_RECEIPT_EXACT_V1=0_safety_stop"
    if not isinstance(receipt, dict):
        return "receipt_not_dict"
    # run_id 단건 참조: 파일명과 정확히 같아야 한다(다른 영수증 바꿔치기 차단).
    rid = str(receipt.get("run_id") or "").strip()
    # 261228-PARTS-REUSE1 3순위: C2 이전 영수증은 run_id 칸이 없다. 조회된 파일명이 곧
    # run_id 이므로 누락 시에만 파일명에서 파생한다(있으면 정확 일치 강제, 롤백
    # COMPLETION_EXIT_LEGACY_RECEIPT_V1=0 이면 누락 즉시 차단으로 복귀).
    _legacy_ok = str(os.environ.get("COMPLETION_EXIT_LEGACY_RECEIPT_V1", "1")).strip().lower() not in ("0", "false", "off", "no", "")
    if not rid:
        if not _legacy_ok or not receipt_path:
            return "receipt_run_id_missing"
        rid = os.path.splitext(os.path.basename(str(receipt_path)))[0]
    if receipt_path and rid != os.path.splitext(os.path.basename(str(receipt_path)))[0]:
        return "receipt_run_id_mismatch"
    v = receipt.get("verify")
    if not isinstance(v, dict):
        return "verify_missing"
    if str(receipt.get("status") or "").strip() != "READY_TO_CLOSE":
        return "latest_not_READY_TO_CLOSE:%s" % receipt.get("status")
    if str(receipt.get("outcome") or "").strip() != "CANDIDATE_DONE":
        return "latest_not_CANDIDATE_DONE:%s" % receipt.get("outcome")
    if v.get("ok") is not True:
        return "latest_verify_not_ok"
    if v.get("skipped") not in (None, False):
        return "latest_verify_skipped"
    # rc: 있으면 최상위·verify 둘 다 정수 0 이어야 한다(bool False·문자열 "0" 차단).
    # C2 이전 영수증의 rc 누락은 stamp_terminal_receipt 와 같은 파생으로 본다 —
    # 아래에서 verify.ok·checks 전부 ok·skipped 아님을 이미 강제하므로 파생 rc=0 과 동치다.
    # 하나라도 어긋나면 그 검사에서 차단된다(누락을 무조건 0으로 만들지 않는다).
    for _rc_where, _rc_val in (("top", receipt.get("rc")), ("verify", v.get("rc"))):
        if _rc_val is None and _legacy_ok:
            continue
        if not _direct_done_rc0(_rc_val):
            return "rc_missing_or_invalid(%s):%r" % (_rc_where, _rc_val)
    checks = v.get("checks")
    if not isinstance(checks, list) or not checks:
        return "verify_checks_empty"
    for c in checks:
        if not isinstance(c, dict):
            return "verify_check_malformed"
        if c.get("ok") is not True:
            return "verify_check_not_ok:%s" % c.get("tool")
        if c.get("skipped") is True:
            return "verify_check_skipped:%s" % c.get("tool")
        if "rc" in c and not _direct_done_rc0(c.get("rc")):
            return "rc_invalid(check:%s):%r" % (c.get("tool"), c.get("rc"))
    # 임대 세대 정확 대조: 이전 세대·세대 누락·타입 위조(bool/문자열) 전부 차단.
    r_ep = receipt.get("lease_epoch")
    if type(r_ep) is not int or r_ep < 0:
        return "receipt_lease_epoch_missing_or_invalid:%r" % (r_ep,)
    try:
        te = int(ticket_epoch or 0)
    except Exception:
        return "ticket_lease_epoch_invalid"
    if r_ep != te:
        return "receipt_lease_epoch_mismatch(ticket=%d,receipt=%d)" % (te, r_ep)
    rtok = str(receipt.get("lease_token") or "").strip()
    if not rtok:
        return "receipt_lease_token_empty"
    if lease_token is not None and rtok != str(lease_token or "").strip():
        return "lease_token_mismatch"
    # 산출물·독립검증 흔적 누락/위조 차단.
    if not str(receipt.get("worker") or "").strip():
        return "receipt_worker_missing"
    if not str(receipt.get("cmd") or "").strip():
        return "receipt_cmd_missing"
    if not _tv_re.match(r"^(?:sha256:)?[0-9a-fA-F]{64}$", str(receipt.get("input_rev") or "").strip()):
        return "receipt_input_rev_missing_or_malformed"
    art_sha = str(receipt.get("artifact_sha256") or "").strip().lower()
    if art_sha.startswith("sha256:"):
        art_sha = art_sha.split(":", 1)[1]
    if not _tv_re.match(r"^[0-9a-f]{64}$", art_sha):
        return "receipt_artifact_sha256_missing_or_malformed"
    ap = str(receipt.get("artifact_path") or "").strip()
    if ap:
        import hashlib as _tv_h
        p = os.path.expanduser(ap)
        if not os.path.isfile(p):
            return "receipt_artifact_missing:%s" % os.path.basename(p)
        try:
            h = _tv_h.sha256()
            with open(p, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
        except Exception as exc:
            return "receipt_artifact_read_error:%s" % type(exc).__name__
        if h.hexdigest() != art_sha:
            return "receipt_artifact_sha256_mismatch:%s" % os.path.basename(p)
    return _terminal_chain_ok(receipt)

def _terminal_receipt_lookup(tid, runs_dir=None, receipt_ref=None):
    """영수증 조회. 반환 (path, data, files_read, error_reason).
    receipt_ref(run_id/파일명/경로) 있으면 단건만 읽고, 그보다 새 영수증 중 같은 티켓·세대의
    비통과 기록이 있으면 충돌로 막는다. 없으면 기존 최신순 탐색(최신 1건만 판정)."""
    import glob as _tl_glob
    import json as _tl_json
    import re as _tl_re
    rdir = runs_dir or os.environ.get("WORK_CORE_RUNS_DIR") or os.path.expanduser("~/.hermes/state/work_core_runs")
    if not os.path.isdir(rdir):
        return None, None, 0, "runs_dir_missing"
    ref = str(receipt_ref or os.environ.get("QB_RECEIPT_RUN_ID") or "").strip()
    if ref:
        base = os.path.basename(ref)
        if base.endswith(".json"):
            base = base[:-5]
        if not _tl_re.match(r"^run_[A-Za-z0-9_]+$", base):
            return None, None, 0, "receipt_ref_invalid"
        wp = os.path.join(rdir, base + ".json")
        if not os.path.isfile(wp):
            return None, None, 0, "receipt_ref_not_found"
        try:
            with open(wp, encoding="utf-8", errors="ignore") as wf:
                wd = _tl_json.load(wf)
        except Exception as exc:
            return wp, None, 1, "receipt_parse_error:%s" % type(exc).__name__
        if not isinstance(wd, dict) or str(wd.get("ticket") or "").strip() != tid:
            return wp, None, 1, "receipt_ticket_mismatch"
        # 충돌 확인: 제시된 영수증보다 새 파일만(파일명 역순) 읽어 같은 티켓의 최신 판정을 본다.
        read = 1
        for np_ in sorted(_tl_glob.glob(os.path.join(rdir, "run_*.json")), reverse=True):
            if os.path.basename(np_) <= base + ".json":
                break
            try:
                with open(np_, encoding="utf-8", errors="ignore") as nf:
                    ntxt = nf.read()
            except Exception:
                continue
            read += 1
            if tid not in ntxt:
                continue
            try:
                nd = _tl_json.loads(ntxt)
            except Exception:
                return np_, None, read, "newer_receipt_parse_error"
            if isinstance(nd, dict) and str(nd.get("ticket") or "").strip() == tid:
                if str(nd.get("status") or "") != "READY_TO_CLOSE" or str(nd.get("outcome") or "") != "CANDIDATE_DONE":
                    return np_, None, read, "conflict_newer_receipt:%s" % nd.get("outcome")
                break
        return wp, wd, read, ""
    # 261228-BOOST10X1 #2: 단건 색인 조회(rglob 전체 스캔 제거) — FAST_CLOSE_EXIT_V1=0 이면 기존 탐색
    if str(os.environ.get("FAST_CLOSE_EXIT_V1", "1")).strip().lower() not in ("0", "false", "off", "no", ""):
        try:
            from zr_modules import fast_close_exit as _fce_lk
            _lk = _fce_lk.lookup_latest_receipt(tid, runs_dir=rdir)
            if _lk.get("ok"):
                return _lk.get("path"), _lk.get("data"), 1, ""
            _lk_reason = str(_lk.get("reason") or "no_receipt")
            if _lk.get("path") and _lk_reason.startswith("receipt_read_error"):
                return _lk.get("path"), None, int(_lk.get("files_read") or 0), _lk_reason
            return None, None, int(_lk.get("files_read") or 0), _lk_reason
        except Exception:
            pass  # 색인 실패는 기존 탐색으로 폴백(동작 동일)
    read = 0
    for wp in sorted(_tl_glob.glob(os.path.join(rdir, "run_*.json")), reverse=True):
        try:
            with open(wp, encoding="utf-8", errors="ignore") as wf:
                wtxt = wf.read()
        except Exception as exc:
            return wp, None, read + 1, "receipt_read_error:%s" % type(exc).__name__
        read += 1
        if tid not in wtxt:
            continue
        try:
            wd = _tl_json.loads(wtxt)
        except Exception as exc:
            return wp, None, read, "receipt_parse_error:%s" % type(exc).__name__
        if not isinstance(wd, dict) or str(wd.get("ticket") or "").strip() != tid:
            continue
        return wp, wd, read, ""
    return None, None, read, "no_receipt"

def _ticket_lease_epoch(tid):
    try:
        _p, _m = find_ticket(ROOT, tid)
        if _m is None:
            return None
        return int(str((_m or {}).get("lease_epoch") or "0").strip() or 0)
    except Exception:
        return None

def _direct_done_receipt_match(ticket_id, lease_token, runs_dir=None, receipt_ref=None):
    """direct done 영수증 대조(C2 정확 종결). {verdict, reason, receipt, files_read}."""
    tid = str(ticket_id or "").strip()
    tok = str(lease_token or "").strip()
    if not tid:
        return {"verdict": "HOLD", "reason": "missing_ticket_id", "receipt": None, "files_read": 0}
    if not tok:
        return {"verdict": "HOLD", "reason": "lease_token_required", "receipt": None, "files_read": 0}
    if not _c2_terminal_on():
        return {"verdict": "HOLD", "reason": "C2_TERMINAL_RECEIPT_EXACT_V1=0_safety_stop", "receipt": None, "files_read": 0}
    te = _ticket_lease_epoch(tid)
    if te is None and runs_dir is None and not os.environ.get("WORK_CORE_RUNS_DIR"):
        return {"verdict": "HOLD", "reason": "ticket_not_found", "receipt": None, "files_read": 0}
    path, latest, read, err = _terminal_receipt_lookup(tid, runs_dir=runs_dir, receipt_ref=receipt_ref)
    if err:
        return {"verdict": "HOLD", "reason": err, "receipt": path, "files_read": read}
    why = _terminal_validate(latest, path, te or 0, lease_token=tok)
    if why:
        return {"verdict": "HOLD", "reason": why, "receipt": path, "files_read": read}
    return {"verdict": "MATCH", "reason": "ok", "receipt": path, "files_read": read}


def _boundary_receipt_link_on():
    v = str(os.environ.get("BOUNDARY_RECEIPT_MATCH_V1", "1")).strip().lower()
    return v not in ("0", "false", "off", "no", "")


def _boundary_receipt_link(receipt, ticket_epoch):
    """호환용: C2 정확 판정의 세대·산출물 부분만. 세대 정확 일치·sha 형식 필수."""
    if not _boundary_receipt_link_on():
        return "BOUNDARY_RECEIPT_MATCH_V1=0_safety_stop"
    if not isinstance(receipt, dict):
        return "receipt_not_dict"
    r_ep = receipt.get("lease_epoch")
    if type(r_ep) is not int or r_ep < 0:
        return "receipt_lease_epoch_missing_or_invalid:%r" % (r_ep,)
    try:
        te = int(ticket_epoch or 0)
    except Exception:
        return "ticket_lease_epoch_invalid"
    if r_ep != te:
        return "receipt_lease_epoch_mismatch(ticket=%d,receipt=%d)" % (te, r_ep)
    import re as _b_re
    art_sha = str(receipt.get("artifact_sha256") or "").strip().lower()
    if art_sha.startswith("sha256:"):
        art_sha = art_sha.split(":", 1)[1]
    if not _b_re.match(r"^[0-9a-f]{64}$", art_sha):
        return "receipt_artifact_sha256_missing_or_malformed"
    ap = str(receipt.get("artifact_path") or "").strip()
    if ap:
        import hashlib as _b_hashlib
        p = os.path.expanduser(ap)
        if not os.path.isfile(p):
            return "receipt_artifact_missing:%s" % os.path.basename(p)
        try:
            h = _b_hashlib.sha256()
            with open(p, "rb") as fh:
                for chunk in iter(lambda: fh.read(1 << 20), b""):
                    h.update(chunk)
        except Exception as exc:
            return "receipt_artifact_read_error:%s" % type(exc).__name__
        if h.hexdigest() != art_sha:
            return "receipt_artifact_sha256_mismatch:%s" % os.path.basename(p)
    return ""


def _direct_done_gate(ticket_id, lease_token, runs_dir=None, receipt_ref=None):
    """main()용 fail-closed 래퍼: 어떤 예외든 HOLD 로 닫는다."""
    try:
        return _direct_done_receipt_match(ticket_id, lease_token, runs_dir=runs_dir, receipt_ref=receipt_ref)
    except Exception as exc:  # noqa: BLE001
        return {"verdict": "HOLD", "reason": "verifier_exception:%s" % type(exc).__name__, "receipt": None}


# ---------- 261228-QB-RELEASE-CLOSE (슬롯2): 완료 전용 마감의 자동차단 통과 + 반납·회수 표시 즉시 갱신 ----------
#   롤백: COMPLETION_CLOSE_GATE_V1=0 (완료 전용 통과 끔) · QB_RELEASE_REFRESH_V1=0 (반납·회수 표시 갱신 끔)
def _completion_close_gate_on():
    v = str(os.environ.get("COMPLETION_CLOSE_GATE_V1", "1")).strip().lower()
    return v not in ("0", "false", "off", "no", "")


def _completion_receipt_evidence(ticket_id, runs_dir=None, ticket_epoch=None, receipt_ref=None):
    """완료 전용 마감 근거(C2 정확 종결): 선점 전이라 토큰 대조만 빼고
    세대 정확 일치·rc/run_id/chain/산출물 누락·위조는 direct done 과 똑같이 막는다."""
    tid = str(ticket_id or "").strip()
    if not tid:
        return {"ok": False, "reason": "missing_ticket_id", "receipt": None, "files_read": 0}
    if not _c2_terminal_on():
        return {"ok": False, "reason": "C2_TERMINAL_RECEIPT_EXACT_V1=0_safety_stop", "receipt": None, "files_read": 0}
    te = ticket_epoch
    if te is None:
        te = _ticket_lease_epoch(tid)
    path, latest, read, err = _terminal_receipt_lookup(tid, runs_dir=runs_dir, receipt_ref=receipt_ref)
    if err:
        return {"ok": False, "reason": err, "receipt": path, "files_read": read}
    why = _terminal_validate(latest, path, te or 0, lease_token=None)
    if why:
        return {"ok": False, "reason": why, "receipt": path, "files_read": read}
    return {"ok": True, "reason": "ok", "receipt": path, "files_read": read}


def _completion_body_evidence(body):
    """본문에 완료 기록 근거가 있는가(짧은 빈 티켓 방지)."""
    b = str(body or "")
    if len(b.strip()) < 120:
        return False
    for mk in ("## 완료", "완료 기록", "완료:", "완료 :", "- 결과", "CANDIDATE_DONE"):
        if mk in b:
            return True
    return False


def _completion_close_allowed(meta, root, body="", runs_dir=None):
    """--completion-only 마감에서 자동 ready=false·resume_after·depends_on 차단을 통과해도 되는가.

    (ok, reason). 이미 CANDIDATE_DONE 영수증 + 본문 완료 근거가 있어야 하고, 사람 보류
    (decision_owner·hold_reason·hq_hold·wait_human·blocked_by)는 절대 통과하지 않는다.
    """
    if not _completion_close_gate_on():
        return False, "flag_off"
    m = meta or {}
    _do = str(m.get("decision_owner") or "").strip()
    if _do:
        return False, "protected:decision_owner:%s" % _do[:40]
    _hr = str(m.get("hold_reason") or "").strip()
    if _hr and not _hr.startswith("사유 미기록"):
        return False, "protected:hold_reason"
    if str(m.get("hq_hold") or "").strip():
        return False, "protected:hq_hold"
    if str(m.get("wait_human") or "").strip().lower() in ("1", "true", "yes", "y"):
        return False, "protected:wait_human"
    if str(m.get("blocked_by") or "").strip():
        return False, "protected:blocked_by"
    ev = _completion_receipt_evidence(str(m.get("id") or "").strip(), runs_dir=runs_dir, ticket_epoch=(int(str(m.get("lease_epoch") or "0").strip() or 0) if str(m.get("lease_epoch") or "").strip().lstrip("-").isdigit() else 0))
    if not ev.get("ok"):
        return False, "no_candidate_done_receipt:%s" % ev.get("reason")
    if not _completion_body_evidence(body):
        return False, "body_no_completion_evidence"
    return True, "ok"


def _auto_blocked_reason_only(v):
    """blocked_reason 이 자동 생성 차단(선행 미완료·재개시각 대기·거짓완료 자동잠금)만인가.

    사람이 적은 메모·사람 승인/결정 대기는 False — 완료 전용 마감에서도 막는다.
    """
    import re as _abr_re
    s = str(v or "").strip()
    if not s:
        return True
    parts = [x.strip() for x in _abr_re.split(r"\s*;\s*", s) if x.strip()]
    if not parts:
        return True
    for part in parts:
        if part.startswith("선행 미완료") or part.startswith("재개시각 대기"):
            continue
        if part.startswith("잠금/상태불일치:"):
            subs = [x.strip() for x in part.split(":", 1)[1].split(",") if x.strip()]
            if subs and all(x.startswith("fake_bounce_count=") for x in subs):
                continue
        return False
    return True


def main():

    try:
        _baton_qdb_migrate()
    except Exception:
        pass
    p = argparse.ArgumentParser(description="백로그 큐 폴더 보드")
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--no-event", action="store_true")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list")
    # 261220-V3A: WAL·지터 재시도 자기검증(임시 DB, 실데이터 무접촉)
    sub.add_parser("dbself", help="SQLite WAL·BEGIN IMMEDIATE 지터 재시도 자기검증")
    sp = sub.add_parser("context", help="대상 파일의 줄번호+앞뒤10줄 PREP_PACK 생성(261220-SYS3)")
    sp.add_argument("--id", default="", help="티켓 ID")
    sp.add_argument("--file", default="", help="대상 파일 경로")
    sp.add_argument("--keyword", "-k", default="", help="검색 키워드/심볼")
    sp.add_argument("--test-cmd", "--verify-cmd", dest="test_cmd", default="", help="검증 명령")
    sp.add_argument("--radius", type=int, default=10, help="앞뒤 컨텍스트 줄 수(기본 10)")
    sp.add_argument("--inject", action="store_true", help="티켓 본문에 PREP_PACK 주입")
    sp.add_argument("--json", action="store_true", help="JSON 출력")
    sp = sub.add_parser("quadrant", help="대기 티켓을 일의 4분면으로 분류해 동적 점수 순서로 본다")
    sp.add_argument("--limit", type=int, default=0, help="앞에서 몇 건만 (0=전체)")
    sp.add_argument("--compare", action="store_true", help="예전 정렬(우선순위 숫자·이름)과 순위 비교")
    sp.add_argument("--json", action="store_true", help="JSON 으로 출력(검증용)")
    sp = sub.add_parser("next"); sp.add_argument("--who", default="keyring")
    sp.add_argument("--next", default="", help="다음 할 일(; 구분, 이벤트에 실림)")
    sp.add_argument("--help-others", action="store_true", dest="help_others",
                    help="다른 자리 티켓도 후보에 넣는다 (역할 유연화, 261212-204)")
    sp = sub.add_parser("claim"); sp.add_argument("--id", required=True); sp.add_argument("--who", default="keyring")
    sp.add_argument("--next", default="", help="다음 할 일(; 구분, 이벤트에 실림)")
    # 261227-CLAIM-META1: 완료 전용 선점 — 실행 슬롯 상한(POOL_FULL)에 종결이 막히지 않게
    sp.add_argument("--receipt", default="", help="C2 단건 영수증 run_id(완료 전용 선점·종결 대조)")
    sp.add_argument("--completion-only", dest="completion_only", action="store_true",
                    help="완료 전용 선점: POOL_FULL(실행 슬롯 상한) 대신 완료 전용 여유로 통과(롤백 CLAIM_COMPLETION_ONLY_V1=0)")
    sp = sub.add_parser("touch"); sp.add_argument("--id", required=True)
    sp.add_argument("--who", default="")
    sp.add_argument("--summary", default="", help="진행 기록 한 줄(티켓과 이벤트에 남음)")
    sp.add_argument("--next", default="", help="다음 할 일(; 구분, 이벤트에 실림)")
    sp.add_argument("--lease-token", dest="lease_token", default="", help="세션 잠금 토큰")
    for name in ("done", "block"):
        sp = sub.add_parser(name)
        sp.add_argument("--id", required=True)
        sp.add_argument("--summary", default="")
        sp.add_argument("--files", default="")
        sp.add_argument("--who", default="")
        sp.add_argument("--five-why", dest="five_why", default="",
                        help="5-Why 1줄: [증상] -> [근본원인] -> [구조개선] (FIVE_WHY_V1)")
        sp.add_argument("--next", default="", help="다음 할 일(; 구분, 이벤트에 실림)")
        sp.add_argument("--lease-token", dest="lease_token", default="", help="세션 잠금 토큰")
        sp.add_argument("--receipt", default="", help="C2 단건 영수증 run_id(done 종결 대조)")
        sp.add_argument("--verify-timeout", type=int, default=VERIFY_TIMEOUT)
        sp.add_argument("--no-gate", action="store_true",
                        help="완료 전 검증 게이트를 끈다(긴급 시)")
        if name == "done":
            sp.add_argument("--no-evidence", default="",
                            help="문서·조사·정리 티켓이 증거 없이 닫을 때 적는 사유(261214-28)")
            sp.add_argument("--dry-run", action="store_true", dest="dry_run",
                            help="완료 전에 검사(증거·문법·게이트·verify·다섯줄)만 미리 돌려 본다. 아무것도 옮기지 않는다.")
            sp.add_argument("--verify-baseline", dest="verify_baseline", default="",
                            help="전부터 있던 아는 실패 문구(; 구분). 실패가 이것뿐이면 경고로 낮춤(PROP-625)")
            sp.add_argument("--with-gates", dest="with_gates", action="store_true",
                            help="미리보기에서 느린 게이트(run_all_gates·patch_verify_gate·done_exit_hard_gate·교훈·증거경로)까지 실제처럼 평가한다(제안 794)")
        if name == "block":
            sp.add_argument("--reason", default="",
                            help="보류 이유 (세 칸 중 하나, --summary 로 대신해도 됨)")
            sp.add_argument("--decision-owner", "--decider", dest="decision_owner",
                            default="", help="결정할 사람 (세 칸 중 하나)")
            sp.add_argument("--resume-after", "--resume-date", dest="resume_after",
                            default="", help="다시 시작할 날짜 YYYY-MM-DD (세 칸 중 하나)")
            sp.add_argument("--handoff-note", dest="handoff_note", default="",
                            help="중단·반납 시 3줄 이어달리기 체크포인트")
    sp = sub.add_parser("add")
    sp.add_argument("--title", required=True)
    sp.add_argument("--owner", default="any")  # 261213-1000: 담당은 만드는 때가 아니라 집는 때 정한다
    sp.add_argument("--assign-reason", default="", dest="assign_reason")  # 261215-59: 고정 배정 사유(필수)
    sp.add_argument("--priority", default=2)  # 261221-CLS3-P1: 기본 중(2), 입력은 1/2/5로 접어 저장
    sp.add_argument("--est", default="")
    sp.add_argument("--content", default="")
    sp.add_argument("--verify-cmd", "--verify", dest="verify_cmd", default="",
                    help="완료할 때 돌릴 검사 명령(없으면 유형별 기본 검사를 자동으로 붙임)")
    sp.add_argument("--source", default="")
    sp.add_argument("--size", default="")
    sp.add_argument("--id", default="")
    sp.add_argument("--file", default="")
    sp.add_argument("--force", action="store_true")  # 261214-25: 거름망 우회
    sp.add_argument("--allow-machine-id", action="store_true", dest="allow_machine_id")  # 기계 멱등키(auto_/support_) 명명 예외 전용
    sp.add_argument("--approved", action="store_true")  # 상한 예외: 지시·결재 승인 건
    sp.add_argument("--depends-on", dest="depends_on", default="")  # 261219-475 선행 티켓 id
    sp.add_argument("--recipe", default="", help="표준 레시피 태그 1~10 또는 custom (261219-482 입구 관문)")
    sp.add_argument("--dod", "--done-criteria", dest="dod", default="",
                    help="1줄 합격 기준(DoD). 없으면 본문 추출·자동 부착(261220-COLLAB3)")
    sp.add_argument("--intent-type", dest="intent_type", default="",
                    help="티켓 의도 계약(refactor_shrink|bugfix|feature|infra|ops|docs|research)")
    # 261226-티켓정찰딱지-1: add 정찰 딱지 5줄 선택 옵션 (롤백: TICKET_CTX5_V1=0)
    sp.add_argument("--why", default="", help="배경 (왜 만드는지)")
    sp.add_argument("--obsolete-when", dest="obsolete_when", default="", help="폐기조건")
    sp.add_argument("--ttl-days", dest="ttl_days", default="14", help="유효기한(일, 기본 14)")
    sp.add_argument("--tier", dest="ctx_tier", default="auto", choices=["fast", "bulk", "smart", "auto"], help="티어(fast|bulk|smart, 기본 auto)")
    sp.add_argument("--rollback", dest="rollback", default="bak_2026-12 백업 복구", help="롤백 방법")
    sp.add_argument("--scope", dest="scope", default="", choices=["jiwoo_private", "family_study", "public"], help="3중 격리 범위(R-07): jiwoo_private|family_study|public")
    sp = sub.add_parser("approve", help="대기 티켓을 상태 기반 승인으로 정리")
    sp.add_argument("--dry-run", action="store_true", dest="dry_run",
                    help="아무 파일도 고치지 않고 승인/차단 목록만 출력")
    sp.add_argument("--limit", type=int, default=0, help="이번 실행에서 승인할 최대 건수(0=전체)")
    sp = sub.add_parser("normalize")
    sp.add_argument("--dry-run", action="store_true", dest="dry_run",
                    help="priority 3단계 접기 대상만 보고 아무것도 쓰지 않는다")
    sp = sub.add_parser("cancel")
    sp.add_argument("--id", required=True)
    sp.add_argument("--summary", default="")
    sp.add_argument("--who", default="")
    sp.add_argument("--next", default="")
    sp = sub.add_parser("handoff")
    sp.add_argument("--id", required=True)
    sp.add_argument("--to", default="", help="인수인계 대상 (--stage 검수 면 생략 가능)")
    sp.add_argument("--summary", default="")
    sp.add_argument("--who", default="")
    sp.add_argument("--next", default="", help="다음 할 일(; 구분, 이벤트에 실림)")
    sp.add_argument("--checklist", default="",
                    help="인수인계 체크리스트(할 일 3~5단계·확인 방법·되돌리기 필수, 본문에 절이 있으면 생략 가능)")
    sp.add_argument("--stage", default="", help="단계 인계: 검수 — 0토큰 스모크 통과 뒤 대기/로 되돌려 지원팀 검수 단계로 넘긴다")
    sp.add_argument("--force", action="store_true", help="--stage 검수 스모크 실패도 강행")
    sp.add_argument("--next-role", dest="next_role", default="",
                    help="바통터치: support|exec|supervise — 같은 티켓을 제자리 전이해 다음 역할로 넘긴다(261221-BATON-QB1)")
    sp.add_argument("--done-part", dest="done_part", default="", help="바통: 직전 역할이 끝낸 일 1줄")
    sp.add_argument("--evidence", default="", help="바통: 산출물 증거 경로/명령 1줄")
    sp.add_argument("--baton-note", dest="baton_note", default="", help="바통: 남은 일·주의 1줄")
    sp.add_argument("--lease-token", dest="lease_token", default="", help="세션 잠금 토큰")
    sp.add_argument("--handoff-note", dest="handoff_note", default="", help="3줄 이어달리기 체크포인트")
    # 261227 QB_COMMENT_V1: 티켓 댓글(comment) — 티켓 .md 맨 아래 '## 댓글 / 의견' 1줄(롤백: QB_COMMENT_V1=0)
    sp = sub.add_parser("comment", help="티켓에 한 줄 댓글/의견 추가(티켓 .md 맨 아래 '## 댓글 / 의견')")
    sp.add_argument("--id", required=True)
    sp.add_argument("--who", default="")
    sp.add_argument("--notify", action="store_true", help="#총괄에 '[댓글 ID] 이름: 요약' 1줄 발송(기본: 조용히 파일만)")
    sp.add_argument("text", nargs="+", help="한 줄 의견(줄바꿈은 공백 치환·500자 상한)")
    sp = sub.add_parser("fast-close", help="검증 PASS 영수증 재사용 완료 전용 출구(신규 AI 0회 종결 · FAST_CLOSE_EXIT_V1=0 롤백)")
    sp.add_argument("--id", required=True)
    sp.add_argument("--dry-run", action="store_true", dest="dry_run")
    sp.add_argument("--who", default="")
    sp.add_argument("--summary", default="")
    sp.add_argument("--receipt", default="", help="특정 영수증 run_id(그 티켓 최신이어야 통과)")
    sp.add_argument("--no-event", action="store_true", dest="no_event")
    sp.add_argument("--json", action="store_true")
    sp = sub.add_parser("release")
    sp.add_argument("--id", required=True)
    sp.add_argument("--resume-after", default="")
    sp.add_argument("--five-why", dest="five_why", default="",
                    help="5-Why 1줄: [증상] -> [근본원인] -> [구조개선] (FIVE_WHY_V1)")
    sp.add_argument("--resume-after-minutes", type=int, default=0)
    sp.add_argument("--summary", default="")
    sp.add_argument("--who", default="")
    sp.add_argument("--next", default="", help="다음 할 일(; 구분, 이벤트에 실림)")
    sp.add_argument("--checklist", default="",
                    help="인수인계 체크리스트(있으면 본문에 붙이고 이벤트 다음 할 일로 실림)")
    sp.add_argument("--no-strike", action="store_true", dest="no_strike",
                    help="반납 횟수(release_count)를 올리지 않는다")
    sp.add_argument("--reason", default="",
                    help="반납 사유 (한도|재개대기|오배정 — 해당 사유는 자동격리 strike 제외)")
    sp.add_argument("--lease-token", dest="lease_token", default="", help="세션 잠금 토큰")
    sp.add_argument("--handoff-note", dest="handoff_note", default="", help="3줄 이어달리기 체크포인트")
    sp = sub.add_parser("recheck", help="완료 뒤 하루 지난 검사를 다시 돌린다(4단)")
    sp.add_argument("--limit", type=int, default=5)
    sp.add_argument("--dry-run", action="store_true", dest="dry_run")
    sp.add_argument("--verify-timeout", type=int, default=VERIFY_TIMEOUT)
    sub.add_parser("sync")
    sub.add_parser("syncmap")
    sp = sub.add_parser("rework")
    sp.add_argument("--id", default="")
    sp.add_argument("--to", default="")
    sp.add_argument("--summary", default="")
    sp.add_argument("--who", default="")
    sp.add_argument("--list", action="store_true")
    sp.add_argument("--dry-run", action="store_true", dest="dry_run")
    sp = sub.add_parser("ban")
    sp.add_argument("--who", default="")
    sp.add_argument("--list", action="store_true")
    sp.add_argument("--clear", action="store_true")
    sp.add_argument("--summary", default="")
    # 2026-12-16 병목 개선: 주기적 잠금/재개시각 해제 및 일꾼 깨우기
    sp = sub.add_parser("maint")
    sp.add_argument("--release-locks", action="store_true", help="resume_after 지난 티켓/3시간 무진행 티켓 잠금 해제")
    sp.add_argument("--wake-idle", action="store_true", help="idle 일꾼에게 다음 티켓 제안")
    sp.add_argument("--approve", action="store_true", help="대기 티켓을 상태 기반 승인으로 정리")
    sp.add_argument("--all", action="store_true", help="모두 실행")
    # 84탄-A: 자동치유·단일집계
    sp = sub.add_parser("autoheal", help="84탄-A 자동치유: wait_junk 정리·좀비 회수·NAS 스풀 재생·SSOT 기록")
    sp.add_argument("--dry-run", action="store_true", dest="dry_run")
    sp.add_argument("--steal-who", dest="steal_who", default="", help="유휴 레인 이름: File Lease 통과 대기티켓 당겨오기")
    sp = sub.add_parser("counts", help="P0-2 단일 집계 정본(대기·진행중·보류·제안함 + wait_junk)")
    sp.add_argument("--write", action="store_true", help="state/queue_counts_ssot.json 원자 기록")
    sp.add_argument("--json", action="store_true", help="JSON 출력")
    # 261219-271 (keyring1-3): 임시 작업본 병렬 병합 입구. safe_parallel_merge.py 에 위임.
    sp = sub.add_parser("pmerge", help="임시 작업본 병렬 병합(safe_parallel_merge)")
    sp.add_argument("action", choices=["merge", "apply", "check", "selftest", "wip"])
    sp.add_argument("--base", default=""); sp.add_argument("--a", default="")
    sp.add_argument("--b", default=""); sp.add_argument("--out", default="")
    sp.add_argument("--target", default=""); sp.add_argument("--ticket", default="")
    sp.add_argument("--files", default="")
    if len(sys.argv) >= 2 and sys.argv[1] == "done" and "--verify-level" in sys.argv:
        say("[안내] 알 수 없는 옵션: --verify-level (CLI 옵션이 아니라 티켓 머리말 verify_level 필드로 적으세요)")
        return 2
    a = p.parse_args()
    # 261226-P1-WORKERS-REGISTRY-SSOT: 일꾼 이름표 단일 정본(workers_registry.json) 별칭 번역기
    #   --who/--to 의 옛 별칭·한글 표시명(keyring_20·피클3·뮤즈4)을 정본 일꾼 ID로 번역한다.
    #   롤백: WORKERS_REGISTRY_V1=0
    if os.environ.get("WORKERS_REGISTRY_V1", "1") != "0":
        try:
            from zr_modules.workers_registry import is_registered as _wreg, resolve_worker_id as _rwi
            _who_raw = getattr(a, "who", None)
            if _who_raw:
                a.who = _rwi(_who_raw) or _who_raw
                if not _wreg(a.who):
                    # 미등록 일꾼 이름(폴더·임대가 이름을 새로 만들지 않게) — 기본은 경고, WORKERS_REGISTRY_STRICT=1 이면 차단
                    say(f"[workers_registry] 미등록 일꾼 이름 '{_who_raw}' → '{a.who}' — state/workers_registry.json 에 없다")
                    if os.environ.get("WORKERS_REGISTRY_STRICT", "0") == "1" and getattr(a, "cmd", "") in ("claim", "next"):
                        say("WORKERS_REGISTRY_UNKNOWN: 미등록 일꾼 이름은 잡을 수 없습니다(WORKERS_REGISTRY_STRICT=1).")
                        return 2
            _to_raw = getattr(a, "to", None)
            if _to_raw and _to_raw not in ("총괄팀", "실행팀", "지원팀"):
                a.to = _rwi(_to_raw) or _to_raw
        except Exception:
            pass
    _fn = {"list": cmd_list, "next": cmd_next, "done": cmd_done,
           "block": cmd_block, "sync": cmd_sync, "add": cmd_add,
           "normalize": cmd_normalize, "cancel": cmd_cancel,
           "handoff": cmd_handoff, "claim": cmd_claim, "touch": cmd_touch,
           "release": cmd_release, "ban": cmd_ban, "rework": cmd_rework,
           "recheck": cmd_recheck,
           "syncmap": cmd_syncmap,
           "approve": cmd_approve,
           "maint": cmd_maint, "quadrant": cmd_quadrant, "context": cmd_context,
           "pmerge": cmd_pmerge, "dbself": cmd_dbself,
           "autoheal": cmd_autoheal, "counts": cmd_counts,
           "comment": cmd_comment, "fast-close": cmd_fast_close}[a.cmd]
    # 133탄 P0-4: 0토큰 지연 계측(200ms 이상·실패만 /dev/shm/hermes_latency.jsonl, HERMES_FAST_LATENCY_AUDIT=0 롤백)
    try:
        if _SCRIPT_DIR not in sys.path:
            sys.path.insert(0, _SCRIPT_DIR)
        from zr_modules import latency_meter as _lm
    except Exception:
        _lm = None
    _board_opt = os.environ.get("BOARD_OPT_V1", "1") != "0"
    _fine_locked_cmds = {"done", "claim", "next", "add", "recheck", "fast-close"}
    # 보드 락: 상태 변경이 겹치지 않게 디스패치 전체를 감싼다(개선안 1, 2026-12-14).
    # 261220-907: 읽기 전용(list)은 락 없이 즉시 반환한다.
    # 261226-215 (BOARD_OPT_V1): done/claim/next/add/recheck 는 파일탐색·구문검사·완료게이트를
    # 락 밖에서 수행하고 마지막 상태전환만 내부에서 짧게 잠근다(롤백: BOARD_OPT_V1=0).
    # 261227-ABSORB-QUEUE-LOCK-SAFETY: 검수·탐색(approve --dry-run)은 읽기 전용이라 락 없이 보낸다.
    #   (approve --dry-run 은 write_fm·이벤트·파일이동 0 — _approve_queue dry_run 경로 확인)
    #   롤백: QUEUE_LOCK_SAFETY_V1=0
    _qls_on = str(os.environ.get("QUEUE_LOCK_SAFETY_V1", "1")).strip().lower() not in ("0", "false", "off", "no", "")
    _qls_ro_dryrun = bool(_qls_on and a.cmd == "approve" and getattr(a, "dry_run", False))
    _ro_cmds = set(_READ_ONLY_CMDS) if _qls_on else (set(_READ_ONLY_CMDS) - {"quadrant"})
    if a.cmd in _ro_cmds or (a.cmd == "context" and not getattr(a, "inject", False)) or _qls_ro_dryrun:
        if _lm is None:
            return _fn(a)
        with _lm.measure("queue_board", a.cmd):
            return _fn(a)
    try:
        # 261227-P0-DIRECT-DONE-MATCH: WORK_CORE_RECEIPT_MATCH — 직접 done 영수증 대조(최신 1건 · 엄격 rc · fail-closed).
        #   BOARD_OPT_V1=1 조기 return 앞에서 실행된다.
        #   롤백: WORK_CORE_FLOW_V1=0(기존 플래그) · DIRECT_DONE_MATCH_V1=0 → 안전정지 HOLD(구형 경로 복귀 금지).
        if a.cmd == "done" and os.getenv("WORK_CORE_FLOW_V1", "1") != "0":
            _wc_tid = str(getattr(a, "id", "") or "").strip()
            _wc_tok = str(getattr(a, "lease_token", "") or os.getenv("QB_LEASE_TOKEN", "") or "").strip()
            try:
                if _wc_tid and not _wc_tok:
                    try:
                        _wct_p, _wct_m = find_ticket(_qb_Path(a.root), _wc_tid)
                        if _wct_p is not None:
                            _wc_tok = str((_wct_m or {}).get("lease_token") or "").strip()
                    except Exception:
                        _wc_tok = ""
                if not _direct_done_flag_on():
                    print(f"[HOLD work_core] {_wc_tid} DIRECT_DONE_MATCH_V1=0 안전정지 — 직접 done 전이 중단(WARN 보류)", file=sys.stderr)
                    return 2
                _wc_v = _direct_done_gate(_wc_tid, _wc_tok, receipt_ref=getattr(a, 'receipt', '') or None)
            except Exception as _wc_exc:  # ③ 검증기 예외 시 fail-closed(HOLD)
                print(f"[HOLD work_core] {_wc_tid} 검증기 예외 {type(_wc_exc).__name__}: {str(_wc_exc)[:120]} — fail-closed 차단", file=sys.stderr)
                return 2
            if _wc_v.get("verdict") != "MATCH":
                print(f"[HOLD work_core] {_wc_tid} 직접 done 영수증 대조 실패 — {_wc_v.get('reason')} (fail-closed 차단)", file=sys.stderr)
                return 2
        if _board_opt and a.cmd in _fine_locked_cmds:
            if _lm is None:
                return _fn(a)
            with _lm.measure("queue_board", a.cmd):
                return _fn(a)
        if _lm is None:
            with _board_lock(a.cmd):
                return _fn(a)
        with _lm.measure("queue_board_lock", a.cmd):
            with _board_lock(a.cmd):
                with _lm.measure("queue_board", a.cmd):
                    return _fn(a)
    except BoardBusy:
        # 261228-PARTS-REUSE1: done 이 잠금에 막힌 경우라 성공 동기화는 하지 않는다.
        # 예전 코드는 없는 rc 를 읽어 NameError 로 죽어 BOARD_BUSY(75) 안내가 사라졌다.
        if a.cmd == "done":
            try:
                from zr_modules import workers_rail as _wr_bz
                _bz_item = _wr_bz.note_done_busy(a, reason="BOARD_BUSY")
                if _bz_item:
                    say(f"RAIL_PENDING_DONE: {a.id} 시도 {_bz_item.get('attempts')}/2 — 2회째면 더 폴링하지 말고 즉시 보고 후 종료하세요(state/pending_done_0tok.json 0토큰 대행).")
            except Exception:
                pass
        say(f"BOARD_BUSY:{a.cmd}: 다른 작업이 큐를 잠그고 있습니다. 잠시 뒤 다시 시도하세요.")
        return 75


# 261216-168: queue_board_verify 가 queue_board 핵심 함수를 쓸 수 있게 넘긴다(순환 import 회피)
_qb_verify.bind_core(find_ticket=find_ticket, parse=parse, append_log=append_log, write_fm=write_fm)
import sys as _sys_qgh
_sys_qgh.path.insert(0, '/home/fred9303/.hermes/scripts')
import queue_gate_helpers as _qgh
from queue_gate_helpers import reap_stale, _adaptive_gate, _status_based_approval, _periodic_lock_resume_release
_qb_join_namespaces()  # 2차 동기화: gate helpers 이름(reap_stale 등)까지 모든 파트 전역에 주입
_qgh.__dict__.update(globals())

try:
    from zr_modules.zr_queue import entry4_guard, REQ4, set_finalizing_lease, is_finalizing_protected  # noqa: F401
except Exception:
    pass
_qb_join_namespaces()  # 3차 동기화(zr_queue 선택 import 반영)

if __name__ == "__main__":
    sys.exit(main())

