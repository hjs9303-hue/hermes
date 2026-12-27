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


def _comment_find_ticket(root, tid):
    """대기·진행중·보류·완료에서 티켓ID 파일을 찾는다. 이름 일치 우선 → 전체 파싱 보조."""
    tid_u = str(tid or "").strip().upper()
    dirs = [_qb_Path(root) / d for d in ("대기", "진행중", "보류", "완료")]
    cands, others = [], []
    for d in dirs:
        if not d.exists():
            continue
        try:
            for p in d.rglob("*.md"):
                if not p.is_file() or ".bak" in p.name or p.name.startswith("."):
                    continue
                if tid_u in p.name.upper():
                    cands.append(p)
                else:
                    others.append(p)
        except OSError:
            continue
    for p in sorted(cands, key=lambda x: x.name):
        meta, _ = parse(p)
        if str(meta.get("id") or "").upper() == tid_u or p.stem.upper() == tid_u \
                or p.stem.upper().startswith(tid_u + "_") or ("_" + tid_u + "_") in p.name.upper():
            return p, meta
    for p in sorted(others, key=lambda x: x.name):
        meta, _ = parse(p)
        if str(meta.get("id") or "").strip().upper() == tid_u:
            return p, meta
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
        say(f"[error] {tid} 티켓을 찾지 못했습니다(대기·진행중·보류·완료).")
        return 2
    try:
        meta, body = parse(p)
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
    """QB_ROLE_FILTER_V1: role 불일치 티켓을 후보에서 빼고 기존 pick_next 를 부른다."""
    if not _qb_role_filter_on():
        return _qbr_orig_pick_next(root, who, help_others, exclude=exclude)
    _excl = set(exclude or ())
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


def cmd_claim(a):
    """QB_ROLE_FILTER_V1: design_only·role 불일치를 claim 입구에서 먼저 막는다."""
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
    return _qbr_orig_cmd_claim(a)


_qbr_orig_claim_gate_block = _claim_gate_block


def _claim_gate_block(meta, root, body=None, who=None):
    """QB_ROLE_FILTER_V1: 다른 입구(pick_next 등)에서도 role 게이트를 먼저 본다."""
    _rg_ok, _rg_why = _qb_role_check(who, meta)
    if not _rg_ok:
        return _rg_why
    return _qbr_orig_claim_gate_block(meta, root, body, who=who)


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


def _direct_done_receipt_match(ticket_id, lease_token, runs_dir=None):
    """direct done 영수증 대조. dict 반환: {"verdict": "MATCH"|"HOLD", "reason": str, "receipt": str|None}."""
    import glob as _ddm_glob
    import json as _ddm_json
    tid = str(ticket_id or "").strip()
    tok = str(lease_token or "").strip()
    if not tid:
        return {"verdict": "HOLD", "reason": "missing_ticket_id", "receipt": None}
    if not tok:
        return {"verdict": "HOLD", "reason": "lease_token_required", "receipt": None}
    rdir = runs_dir or os.path.expanduser("~/.hermes/state/work_core_runs")
    if not os.path.isdir(rdir):
        return {"verdict": "HOLD", "reason": "runs_dir_missing", "receipt": None}
    files = sorted(_ddm_glob.glob(os.path.join(rdir, "run_*.json")), reverse=True)
    latest_path = None
    latest = None
    for wp in files:
        try:
            with open(wp, encoding="utf-8", errors="ignore") as wf:
                wtxt = wf.read()
        except Exception as exc:  # noqa: BLE001
            return {"verdict": "HOLD", "reason": "receipt_read_error:%s" % type(exc).__name__, "receipt": wp}
        if tid not in wtxt:
            continue
        try:
            wd = _ddm_json.loads(wtxt)
        except Exception as exc:  # noqa: BLE001
            return {"verdict": "HOLD", "reason": "receipt_parse_error:%s" % type(exc).__name__, "receipt": wp}
        if not isinstance(wd, dict):
            continue
        if str(wd.get("ticket") or "").strip() != tid:
            continue
        latest_path, latest = wp, wd
        break
    if latest is None:
        return {"verdict": "HOLD", "reason": "no_receipt", "receipt": None}
    v = latest.get("verify")
    if not isinstance(v, dict):
        return {"verdict": "HOLD", "reason": "verify_missing", "receipt": latest_path}
    if str(latest.get("status") or "").strip() != "READY_TO_CLOSE":
        return {"verdict": "HOLD", "reason": "latest_not_READY_TO_CLOSE:%s" % latest.get("status"), "receipt": latest_path}
    if str(latest.get("outcome") or "").strip() != "CANDIDATE_DONE":
        return {"verdict": "HOLD", "reason": "latest_not_CANDIDATE_DONE:%s" % latest.get("outcome"), "receipt": latest_path}
    if v.get("ok") is not True:
        return {"verdict": "HOLD", "reason": "latest_verify_not_ok", "receipt": latest_path}
    if v.get("skipped") is True:
        return {"verdict": "HOLD", "reason": "latest_verify_skipped", "receipt": latest_path}
    if "rc" in latest and not _direct_done_rc0(latest.get("rc")):
        return {"verdict": "HOLD", "reason": "rc_invalid(top):%r" % (latest.get("rc"),), "receipt": latest_path}
    if "rc" in v and not _direct_done_rc0(v.get("rc")):
        return {"verdict": "HOLD", "reason": "rc_invalid(verify):%r" % (v.get("rc"),), "receipt": latest_path}
    checks = v.get("checks")
    if not isinstance(checks, list) or not checks:
        return {"verdict": "HOLD", "reason": "verify_checks_empty", "receipt": latest_path}
    for c in checks:
        if not isinstance(c, dict):
            return {"verdict": "HOLD", "reason": "verify_check_malformed", "receipt": latest_path}
        if c.get("ok") is not True:
            return {"verdict": "HOLD", "reason": "verify_check_not_ok:%s" % c.get("tool"), "receipt": latest_path}
        if "rc" in c and not _direct_done_rc0(c.get("rc")):
            return {"verdict": "HOLD", "reason": "rc_invalid(check:%s):%r" % (c.get("tool"), c.get("rc")), "receipt": latest_path}
    rtok = str(latest.get("lease_token") or "").strip()
    if not rtok:
        return {"verdict": "HOLD", "reason": "receipt_lease_token_empty", "receipt": latest_path}
    if rtok != tok:
        return {"verdict": "HOLD", "reason": "lease_token_mismatch", "receipt": latest_path}
    return {"verdict": "MATCH", "reason": "ok", "receipt": latest_path}


def _direct_done_gate(ticket_id, lease_token, runs_dir=None):
    """main()용 fail-closed 래퍼: 어떤 예외든 HOLD 로 닫는다."""
    try:
        return _direct_done_receipt_match(ticket_id, lease_token, runs_dir=runs_dir)
    except Exception as exc:  # noqa: BLE001
        return {"verdict": "HOLD", "reason": "verifier_exception:%s" % type(exc).__name__, "receipt": None}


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
           "comment": cmd_comment}[a.cmd]
    # 133탄 P0-4: 0토큰 지연 계측(200ms 이상·실패만 /dev/shm/hermes_latency.jsonl, HERMES_FAST_LATENCY_AUDIT=0 롤백)
    try:
        if _SCRIPT_DIR not in sys.path:
            sys.path.insert(0, _SCRIPT_DIR)
        from zr_modules import latency_meter as _lm
    except Exception:
        _lm = None
    _board_opt = os.environ.get("BOARD_OPT_V1", "1") != "0"
    _fine_locked_cmds = {"done", "claim", "next", "add", "recheck"}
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
                _wc_v = _direct_done_gate(_wc_tid, _wc_tok)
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
        if a.cmd == "done":
            if rc == 0:
                try:
                    __import__("subprocess").Popen(["flock", "-n", "/tmp/drive_box_0token_sync.lock", "/home/fred9303/.hermes/scripts/drive_box_0token_sync.sh", "--snap-only"], stdout=__import__("subprocess").DEVNULL, stderr=__import__("subprocess").DEVNULL, start_new_session=True)
                except Exception:
                    pass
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
