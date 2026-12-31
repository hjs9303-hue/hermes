#!/usr/bin/env python3
"""스스로 가져가기 (261212-196) — 대기열에서 내가 직접 다음 일을 고른다.

왜: 지금은 뮤즈가 5분마다 일을 나눠 준다. 그래서 일꾼이 비어 있어도 누가 시켜야 움직인다.
이제 일꾼이 대기열에서 직접 가져가고, 뮤즈는 막힌 것만 돕는다.

규칙 (지우님 결정 2026-12-12):
  1) 가져가기 전에 '내가 가져간다'는 기록을 먼저 남긴다 (/events, status=claiming).
  2) 가져간 뒤 10분 안에 시작한다 — `queue_board.py touch --id X` 또는 진행 한 줄.
     10분이 지나도 시작 기록이 없으면 `--check` 가 알려준다(자동 반납은 하지 않는다).
  3) 한 파일은 한 명만 — queue_board 의 target 잠금이 막는다.
  4) 같은 티켓을 두 명이 가져갈 수 없다 — 진행중/<누구>/ 로 옮기는 것이 곧 잠금이다.

쓰는 법:
  python3 ~/.hermes/scripts/self_take.py --who pickle_2              # 다음 1건 골라 가져오기
  python3 ~/.hermes/scripts/self_take.py --who cue --dry-run         # 고르기만, 안 가져감
  python3 ~/.hermes/scripts/self_take.py --who keyring --size 작음   # 작은 일만
  python3 ~/.hermes/scripts/self_take.py --who pickle_2 --id 261212-207
  python3 ~/.hermes/scripts/self_take.py --who pickle_2 --check      # 10분 안에 못 시작한 내 티켓
  python3 ~/.hermes/scripts/self_take.py --who pickle_2 --check --start-min 1

옵션: --root PATH(기본 공용 큐) · --no-event(기록 안 남김) · --no-reap(다른 사람 티켓 안 건드림)
      --max-est 분 · --json(기계가 읽기) · --start-min 분(기본 10)
"""
import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))

try:
    import queue_board as qb
except Exception as exc:  # 큐 스크립트가 없으면 혼자 못 한다
    print(f"[error] queue_board.py 를 읽지 못했습니다: {exc}", file=sys.stderr)
    raise SystemExit(2)

QB = HERE / "queue_board.py"
START_MIN = 10          # 가져간 뒤 시작까지 허용 시간(분)
STALE_MIN = 30          # 진행 기록이 이만큼 없으면 다른 사람이 이어받을 수 있다(#165)


def now():
    return datetime.now().astimezone()


def parse_iso(raw):
    if not raw:
        return None
    s = str(raw).strip().strip('"')
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s)
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.astimezone()


def _assignment_blocked(meta, who, busy):
    """2026-12-15 뮤즈2: 스스로 집는 길에도 배정 차단을 건다.

    결정 대기 표시, 격리 표시, 직전 담당 재선점, 파일 겹침이면 집지 않는다.
    보호 파일인 queue_board 본체 수정은 티켓으로 따로 남겼다.
    """
    if (meta.get("status") or "").strip() == "보류":
        return True
    if str(meta.get("wait_human") or "").strip().lower() in ("1", "true", "yes"):
        return True
    if (meta.get("escalated_reason") or "").strip():
        return True
    if (meta.get("hold_reason") or "").strip() and (meta.get("status") or "").strip() != "진행중":
        return True
    decider = (meta.get("decision_owner") or "").strip()
    if decider in ("지우님", "사장님", "사람", "human", "Human"):
        return True
    w = (who or "").strip().lower()
    for key, ts_key in (("no_reclaim", None), ("released_from", "released_at"),
                        ("reaped_from", "returned_at"),
                        ("quick_reject_by", "quick_reject_at")):
        names = [x.strip().strip('"').lower() for x in re.split(r"[,\s]+", str(meta.get(key) or "")) if x.strip()]
        if w not in names:
            continue
        if ts_key:
            dt = parse_iso(meta.get(ts_key))
            if dt and (now() - dt).total_seconds() > 60 * 60:
                continue
        return True
    mine = qb._ticket_files(meta)
    if mine and busy and qb._files_clash(mine, busy):
        return True
    return False




def _unblock_counts(root, pending=None):
    """이 티켓이 끝나면 풀리는 후속 대기 티켓 수(261225-ADVICE19 · 읽기 전용).

    depends_on · '선행 미완료' 사유에 이 티켓 id 를 적은 대기 티켓을 센다.
    정렬의 '같은 우선순위 안 동률 보조'로만 쓴다 — 기존 prio 순서는 그대로."""
    counts = {}
    _tid_re = re.compile(r"\d{6}-[A-Za-z0-9]+(?:[-_][A-Za-z0-9가-힣]+)*")
    try:
        _pfs = list(qb.pending_files(root)) if pending is None else pending
    except Exception:
        return counts
    for _p in _pfs:
        if ".bak" in _p.name:
            continue
        try:
            _m = qb.parse(_p)[0] if pending is None else pending[_p][0]
        except Exception:
            continue
        _ids = set()
        _raw = _m.get("depends_on")
        if _raw:
            _dep_fn = getattr(qb, "_dep_ids", None)
            try:
                _got = _dep_fn(_raw) if _dep_fn else _tid_re.findall(str(_raw))
                _ids |= {str(x).strip().upper() for x in _got if str(x).strip()}
            except Exception:
                _ids |= {x.upper() for x in _tid_re.findall(str(_raw))}
        _br = str(_m.get("blocked_reason") or "")
        if "선행" in _br:
            _ids |= {x.upper() for x in _tid_re.findall(_br)}
        _me = str(_m.get("id") or "").strip().upper()
        for _d in _ids:
            if _d and _d != _me:
                counts[_d] = counts.get(_d, 0) + 1
    return counts


def candidates(root, who, size=None, max_est=None, *, pending=None, ticket_id=""):
    """내가 지금 가져갈 수 있는 대기 티켓 — 우선순위 숫자 오름차순."""
    out = []
    busy = _candidate_busy_files(root) if pending is None else None
    for p in qb.pending_files(root):
        if ".bak" in p.name:
            continue
        meta, body = qb.parse(p)
        if pending is not None:
            pending[p] = [meta, body, None, None]
        if ticket_id and not (meta.get("id", "").upper() == ticket_id
                              or p.name.upper().startswith(ticket_id + "_")):
            continue
        usable = qb.usable(p, meta, who)
        if pending is not None:
            pending[p][2] = usable
        if not usable or (meta.get("status") or "").strip() == "보류":
            continue
        # 261219-120: claim 게이트와 같은 기준으로 거른다. 여기서 안 거르면 후보에 올라와
        # 잡으려다 실패("앞 후보 3건이 모두 잡혔습니다" 처럼 보임)만 되풀이된다.
        try:
            gate = qb._claim_gate_block(meta, root, body) or ""
            if pending is not None:
                pending[p][3] = gate
            if gate:
                continue
        except Exception:
            pass
        if busy is None:
            busy = _candidate_busy_files(root)
        if _assignment_blocked(meta, who, busy):
            continue
        if qb.resume_blocked_until(meta) is not None:
            continue
        if size:
            want = qb.size_value(size)
            have = qb.size_value(meta.get("size"))
            if want and have and have != want:
                continue
            if want and not have:
                continue
        if max_est:
            sec = qb._est_seconds(meta)
            if sec and sec > max_est * 60:
                continue
        out.append((qb.meta_prio(meta), p.name, p, meta))
    # 261225-ADVICE19: 같은 우선순위 안에서만 '풀리는 후속 대기 티켓 수'가 많은 순(동률 보조).
    try:
        _ub = _unblock_counts(root, pending) if out or pending is None else {}
    except Exception:
        _ub = {}
    out.sort(key=lambda t: (t[0], -int(_ub.get(str(t[3].get("id") or "").strip().upper(), 0)), t[1]))
    return out


def _candidate_busy_files(root):
    busy = set(qb._busy_files(root))
    # 진행 중 티켓의 target: 칸도 잠금으로 본다(files:만 읽는 길의 빈틈 보완).
    _doing = Path(root) / "진행중"
    if _doing.exists():
        for _tp in _doing.rglob("*.md"):
            if ".bak" in _tp.name:
                continue
            try:
                _meta, _ = qb.parse(_tp)
                busy.update(qb._ticket_files(_meta))
            except Exception:
                continue
    return busy


def one_line(meta, p):
    size = qb.size_value(meta.get("size")) or "미지정"
    return (f"[{meta.get('id', '?')}] pri={qb.meta_prio(meta)} · 규모={size} · "
            f"owner={meta.get('owner', '?')} · {meta.get('title') or p.stem}")


def post(ev):
    return qb.post_event(ev, quiet=True)


def _claim_guard_on():
    return os.environ.get("SELF_TAKE_CLAIM_GUARD_V1","1")!="0"


def _claim_batch_stop(out):
    # These are global/ambiguous failures, not another candidate's ownership conflict.
    return any(l.strip().startswith(("BOARD_BUSY:","POOL_FULL:","POOL_UNKNOWN:","LOAD_GATE:","LANE_CAP:","CLAIM_UNKNOWN:"))
               for l in (out or "").splitlines())


def _claim_receipt_ok(root,tid,who,out,rc):
    """Exact canonical claim receipt plus current active MD generation; no writes."""
    try:
        canonical=who
        if os.environ.get("WORKERS_REGISTRY_V1","1")!="0":
            from zr_modules.workers_registry import resolve_worker_id
            canonical=resolve_worker_id(who) or who
        lines=[l.strip() for l in out.splitlines()]
        hits=[l.split(":",2) for l in lines if l.startswith("CLAIMED:")]
        if rc!=0 or len(hits)!=1 or len(hits[0])!=3 or hits[0][1].upper()!=tid.upper() or hits[0][2].lower()!=canonical.lower():
            return False
        tokens=[l.split(":",1)[1] for l in lines if l.startswith("LEASE_TOKEN:")]
        if len(tokens)!=1 or not tokens[0]: return False
        import qdb_query
        from zr_modules.qb_split_store import _parse_uncached
        root=Path(root); no_db=root/".self_take_receipt_no_db"
        if no_db.exists():return False
        matches=[]
        for p in qdb_query.list_paths(root,"진행중",db_path=no_db):
            if p.is_symlink():return False
            m,_=_parse_uncached(p)
            if str(m.get("id") or "").upper()==tid.upper():matches.append(m)
        if len(matches)!=1:return False
        m=matches[0]
        if str(m.get("status") or "")!="진행중" or str(m.get("claimed_by") or "").lower()!=canonical.lower() or str(m.get("leased_by") or "").lower()!=canonical.lower():return False
        if str(m.get("lease_token") or "")!=tokens[0]:return False
        until=datetime.fromisoformat(str(m.get("lease_until") or "").replace("Z","+00:00"))
        return until.tzinfo is not None and until>datetime.now().astimezone()
    except Exception:
        return False


def claim(root, tid, who, no_event, no_reap):
    """queue_board 의 선점을 그대로 부른다(폴더 이동 = 잠금)."""
    cmd = [sys.executable, str(QB), "--root", str(root)]
    if no_event:
        cmd.append("--no-event")
    cmd += ["claim", "--id", tid, "--who", who]
    env = dict(os.environ)
    if _claim_guard_on():
        env.setdefault("QUEUE_BOARD_LOCK_TIMEOUT","15")
    if no_reap:
        env["QUEUE_REAP_TTL_SEC"] = "999999"
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=280, env=env)
    except subprocess.TimeoutExpired:
        if _claim_guard_on():
            return False, "CLAIM_UNKNOWN: 선점 명령 timeout — 기존 시도 상태 확인 전 다음 후보 금지"
        return False, "[error] 선점 명령이 280초를 넘었습니다 (NAS 지연). 잠시 뒤 다시 보세요."
    out = (r.stdout or "").strip()
    if _claim_guard_on():
        diagnostic = "\n".join(x for x in (out,(r.stderr or "").strip()) if x)
        if _claim_receipt_ok(root,tid,who,out,r.returncode):
            return True,diagnostic
        if any(l.strip().startswith("CLAIMED:") for l in out.splitlines()) or r.returncode==124:
            diagnostic += "\nCLAIM_UNKNOWN: 공식 receipt/current generation 확인 실패 — 다음 후보 금지"
        return False,diagnostic
    # 2026-12-15 수리: queue_board claim 은 오답노트·경고를 먼저 찍고 그 뒤에 CLAIMED: 를 남긴다.
    # startswith 로 보면 실제로 가져갔는데도 실패로 읽혀 "[건너뜀]/못 가져감"을 찍고 다음 후보로 넘어갔다.
    ok = "CLAIMED:" in out
    return ok, out or (r.stderr or "").strip()



def _ck_top3_reuse(title):
    """261228 CORE_KIT_DISPATCH_WIRE_V1: #133 core_kit.dispatch('router','top3') 경유 소비자.
    dispatch 실패/비활성이면 기존 find_top3_reuse 직통 경로 그대로(동작·출력 동일). 1초 롤백: CORE_KIT_DISPATCH_WIRE_V1=0."""
    if os.getenv("CORE_KIT_DISPATCH_WIRE_V1", "1").strip() != "0":
        try:
            from zr_modules import core_kit as _ck
            _d = _ck.dispatch("router", "top3", title=title)
            if isinstance(_d, dict) and _d.get("ok") and isinstance(_d.get("result"), dict):
                return _d.get("result")
        except Exception:
            pass
    from zr_modules.core_kit import find_top3_reuse
    return find_top3_reuse(title)


def _claim_top3_lines(out):
    """Reuse only a positive, bounded Top3 section from a verified claim."""
    if os.environ.get("SELF_TAKE_REUSE_CONTEXT_V1", "1") == "0" or not _claim_guard_on():
        return []
    rows=(out or "").splitlines()
    heads=[i for i,l in enumerate(rows) if re.fullmatch(r"\s*\[재사용 Top3\] \(0토큰 · \d+(?:\.\d+)?ms · 기존 먼저 재사용 검토\)\s*",l)]
    if len(heads)!=1:
        return []
    i=heads[0]
    picked=[]
    for n,l in enumerate(rows[i+1:i+4],1):
        if not re.fullmatch(r"\s+"+str(n)+r"\. [^\r\n]{1,1500}",l):
            break
        if any(t in l for t in ("LEASE_TOKEN","CLAIMED:","Authorization:","Bearer ")):
            return []
        picked.append(l)
    return [rows[i].strip(),*picked] if picked else []


def do_take(a):
    root = Path(a.root)
    who = a.who.lower()
    # 이번 호출에서 읽은 대기열만 순위 계산과 빈 큐 진단에 재사용한다.
    pending = {} if os.getenv("ASTRA_SUBTRACT_CPU_V1", "1") != "0" else None
    cands = candidates(root, who, a.size, a.max_est, pending=pending,
                       ticket_id=a.id.upper() if pending is not None else "")

    if a.id:
        tid = a.id.upper()
        picked = [c for c in cands if (c[3].get("id", "").upper() == tid
                                       or c[2].name.upper().startswith(tid + "_"))]
        if not picked:
            p, meta = qb.find_ticket(root, tid)
            if not p:
                print(f"[없음] {a.id} 티켓을 대기/진행중/에서 찾지 못했습니다.")
            elif p.parent.name != "대기":
                print(f"[이미 잡힘] {a.id} 는 {p.parent.name}/ 에 있습니다: {p.name}")
            else:
                print(f"[못 가져감] {a.id}: {p.name} — 내 담당이 아니거나 다시 시작 시간 전입니다.")
            return 1
        cands = picked

    if not cands:
        if pending is None:
            blocked = [row[0] for row in qb.blocked_tickets(root, who)]
        else:
            blocked = [until for meta, _, usable, _ in pending.values()
                       if usable and (until := qb.resume_blocked_until(meta)) is not None]
        print(f"[빈 큐] {who} 가 지금 가져갈 수 있는 대기 티켓이 없습니다.")
        if blocked:
            print(f"  다시 시작을 기다리는 티켓 {len(blocked)}건 (가장 빠른 {min(blocked).strftime('%Y-%m-%d %H:%M')})")
        try:
            _top = _block_reason_top3(root, who, pending)
            if _top:
                print(_top)
        except Exception:
            pass
        print("  → 할 일이 없으면 뮤즈/피클에게 '내 큐 비었어요' 한 줄만 보내고 쉽니다.")
        return 1

    if a.json:
        print(json.dumps([{"id": c[3].get("id"), "prio": c[0], "title": c[3].get("title") or c[2].stem,
                           "size": qb.size_value(c[3].get("size")), "owner": c[3].get("owner"),
                           "file": str(c[2])} for c in cands[:10]], ensure_ascii=False, indent=1))
    else:
        print(f"== {who} 가 가져갈 수 있는 일 {len(cands)}건 (위가 먼저) ==")
        for prio, name, p, meta in cands[: a.show]:
            print("  " + one_line(meta, p))

    if a.dry_run:
        _top_title = cands[0][3].get('title') or cands[0][2].stem
        print(f"\n[dry-run] 1순위는 [{cands[0][3].get('id', '?')}] {_top_title} — 실제로 가져오지 않았습니다.")
        try:
            from zr_modules.core_kit import find_top3_reuse, format_top3_reuse
            print(format_top3_reuse(_ck_top3_reuse(_top_title)))
        except Exception:
            pass
        return 0

    # 가져가기 전 기록 → 선점. 앞 후보가 그 찰나에 남에게 잡히면 다음 후보로 넘어간다.
    for prio, name, p, meta in cands[:3]:
        tid = meta.get("id") or p.stem.split("_")[0]
        if who.lower() in {"gemini", "gemini_2", "gemini_3", "gemini_4", "gemini_5", "hermes_3", "hermes_4"}:
            print(f"RETIRED_WORKER:{who}")
            return 1
        ok, out = claim(root, tid, who, a.no_event, a.no_reap)
        if ok:
            claim_ts = now()
            deadline = claim_ts.timestamp() + START_MIN * 60
            dl = datetime.fromtimestamp(deadline).strftime("%H:%M")
            print(f"\n[가져옴] [{tid}] {p.name}  →  진행중/{who}/")
            print(f"  규모 {qb.size_value(meta.get('size')) or '미지정'} · 예상 {meta.get('est') or '?'} · 우선순위 {prio}")
            # 261226-FORCE-REUSE-MAP-GATE: 선점 시 조사지도+스크립트 Top3 무토큰 자동주입
            try:
                _reuse_lines = _claim_top3_lines(out)
                if not _reuse_lines:
                    from zr_modules.core_kit import find_top3_reuse, format_top3_reuse
                    _reuse_lines = format_top3_reuse(_ck_top3_reuse(str(meta.get("title") or p.stem))).splitlines()
                for _rl in _reuse_lines:
                    print("  " + _rl)
            except Exception:
                pass
            # 구 헤르메스 흡수 (2026-12-15): 집은 순간 관련 교훈·조사기록·스킬을 실제로 찾아 붙인다
            try:
                import subprocess as _sp2
                _r = _sp2.run([sys.executable, str(HERE / "lesson_attach.py"), str(meta.get("title") or p.stem)], capture_output=True, text=True, timeout=30)
                for _l in (_r.stdout or "").splitlines():
                    print("  " + _l)
            except Exception as _e:
                print(f"  먼저 볼 것 조회 실패: {_e}")
            print(f"  10분 규칙: {dl} 까지 시작하세요 — `python3 ~/.hermes/scripts/queue_board.py touch --id {tid}`")
            print(f"  끝나면: queue_board.py done --id {tid} --who {who} --summary \"한줄\"")
            if not a.no_event:
                post({"source": who, "to": "pickle",
                      "task": f"[{tid}] 착수: {meta.get('title') or p.stem}",
                      "status": "running",
                      "summary": f"{who} 가 스스로 가져감 (진행중/{who}/). 시작 기한 {dl}."})
            return 0
        first = (out or "").splitlines()[0] if out else "(이유 없음)"
        print(f"  [건너뜀] [{tid}] {first}")
        if _claim_guard_on() and _claim_batch_stop(out):
            print("[못 가져감] 전역 경합/부하 또는 이전 선점 결과 불명 — 이번 후보 묶음 중단")
            return 1
        _pool_line = next((l.strip() for l in (out or "").splitlines() if "POOL_FULL:" in l), "")
        if _pool_line:
            # 2026-12-25 keyring_2: 풀 포화/부하 게이트(POOL_FULL)를 '남이 잡았다'로 오보하지 않는다.
            print(f"  [풀 포화] {_pool_line}")
            # 261227 AUDIT_VERDICT_EXPRESS_V1: 무음 드롭 폐지 — HOLD_POOL_FULL + retry_after 를 명시한다.
            if os.environ.get("AUDIT_VERDICT_EXPRESS_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
                try:
                    try:
                        from zr_modules import audit_verdict_express as _avx
                    except Exception:
                        import audit_verdict_express as _avx
                    _hold = _avx.handle_claim_result(out, ticket=tid)
                    if _hold:
                        print(f"  [대기 이유] HOLD_POOL_FULL retry_after={_hold['retry_after']}s · "
                              f"진행중 {_hold['active']}/상한 {_hold['limit']} — 무음 드롭 아님(대기 이유 명시)")
                except Exception:
                    pass
            print("[못 가져감] 풀 슬롯이 없어 아무도 잡지 않았습니다 — 남이 가져간 게 아닙니다. 진행중·부하가 줄면 다시 잡으세요.")
            return 1
        if first.startswith(("RESUME_AFTER", "TARGET_LOCKED")):
            continue
    print("[못 가져감] 앞 후보 3건이 모두 그 사이에 잡혔습니다. 조금 뒤 다시 실행하세요.")
    return 1



def _block_reason_top3(root, who, pending=None):
    """빈 큐일 때 막힘 사유 TOP3 1줄 (2026-12-25 q153, 출력 전용 · 상태 변경 없음)."""
    from collections import Counter
    c = Counter()
    try:
        for p in qb.pending_files(root) if pending is None else pending:
            if ".bak" in p.name:
                continue
            if pending is None:
                meta, body = qb.parse(p)
                usable, gate = qb.usable(p, meta, who), None
            else:
                meta, body, usable, gate = pending[p]
            if not usable:
                ow = str(meta.get("owner") or "any").strip()
                c[("담당 지정(owner=%s)" % ow) if ow and ow.lower() != "any" else "선점 불가(벌칙·중복 등)"] += 1
                continue
            if gate is None:
                gate = qb._claim_gate_block(meta, root, body) or ""
            if not gate:
                c["기타 사유"] += 1
                continue
            if gate.startswith("준비 미달"):
                br = str(meta.get("blocked_reason") or "")
                if br.startswith("선행 미완료"):
                    k = "선행 미완료"
                elif br.startswith("반송 격리"):
                    k = "반송 격리(총괄팀 결정)"
                elif br.startswith("2회 반복 회수"):
                    k = "2회 반복 회수(분해 필요)"
                elif br.startswith("재개시각 대기"):
                    k = "재개시각 대기"
                elif br.startswith("입구우회"):
                    k = "입구우회 격리"
                elif br:
                    k = "기타 blocked_reason"
                elif meta.get("hold_reason"):
                    k = "hold_reason"
                elif meta.get("gate_reason"):
                    k = "gate_reason"
                elif meta.get("decision_owner"):
                    k = "결정 대기(decision_owner)"
                else:
                    k = "ready=false(사유 없음)"
            elif gate.startswith("동일 파일 충돌"):
                k = "파일 충돌(진행중)"
            elif gate.startswith("OWNER_MISMATCH") or gate.startswith("담당 지정"):
                k = "담당 지정(owner)"
            elif "재개" in gate or "재시작" in gate:
                k = "재개시각 대기"
            elif gate.startswith("선행"):
                k = "선행 미완료"
            elif "결정" in gate:
                k = "결정 대기(decision_owner)"
            else:
                k = (gate.split(":")[0].split("(")[0] or "기타")[:24]
            c[k] += 1
    except Exception:
        return ""
    if not c:
        return ""
    return "  막힘 TOP3: " + ", ".join("%s %d" % (k, v) for k, v in c.most_common(3)) + f" (대기 {sum(c.values())}건 막힘)"


def do_check(a):
    """내가 가져간 티켓이 10분 안에 시작됐는지, 30분 넘게 조용한지 본다."""
    root = Path(a.root)
    who = a.who.lower()
    base = root / "진행중" / who
    if not base.exists():
        print(f"[{who}] 진행중인 티켓이 없습니다.")
        return 0
    rows, late, stale = [], 0, 0
    for p in sorted(base.glob("*.md")):
        if ".bak" in p.name:
            continue
        meta, _ = qb.parse(p)
        tid = meta.get("id") or p.stem.split("_")[0]
        claimed = parse_iso(meta.get("claimed_at"))
        if not claimed:
            rows.append(f"- [{tid}] 가져간 시각을 모릅니다 (오래된 티켓) · {p.name}")
            continue
        age = (now() - claimed).total_seconds() / 60
        quiet = (now() - datetime.fromtimestamp(p.stat().st_mtime).astimezone()).total_seconds() / 60
        # 파일이 가져온 뒤에 바뀌었으면 '시작했다'로 본다(write_fm 이 파일 시각을 새로 쓴다).
        started = (p.stat().st_mtime - claimed.timestamp()) > 60
        if not started and age >= a.start_min:
            late += 1
            rows.append(f"- ⏰ [{tid}] 가져온 지 {age:.0f}분 — 시작 기록 없음. "
                        f"지금 시작: touch --id {tid} / 못 하면: release --id {tid} --summary \"다른 일\"")
        elif quiet >= STALE_MIN:
            stale += 1
            rows.append(f"- 🕒 [{tid}] {quiet:.0f}분째 조용함 — 진행 한 줄 남기거나 다른 사람에게 넘기세요")
        else:
            rows.append(f"- ✅ [{tid}] {age:.0f}분째 진행 중 · 마지막 기록 {quiet:.0f}분 전")
    print(f"== {who} 진행중 {len(rows)}건 (시작 지연 {late} · 조용함 {stale}) ==")
    for r in rows:
        print(r)
    return 0 if late == 0 else 4


def _redis_pipe_v1_enabled():
    """SELF_TAKE_REDIS_PIPE_V1=0 이면 기존 redis-cli 서브프로세스 경로 그대로(즉시 롤백)."""
    return os.environ.get("SELF_TAKE_REDIS_PIPE_V1", "1").strip() != "0"


def _pull_redis(cmd, w):
    """밀기 줄 Redis 명령 1회.
    SELF_TAKE_REDIS_PIPE_V1(기본 ON)이면 team_bus.redis() 소켓 경로,
    =0 이면 기존 redis-cli 서브프로세스 경로 그대로."""
    key = f"q:dispatch:{w}"
    if _redis_pipe_v1_enabled():
        import team_bus as _tb
        return (_tb.redis(cmd, key) or "").strip()
    r = subprocess.run(["redis-cli", cmd, key],
                       capture_output=True, text=True, timeout=3)
    return (r.stdout or "").strip()


def _pull_dispatch_first(who, root=None):
    """레디스 밀기 줄에서 '내 것' 하나를 꺼내 티켓 id 를 돌려준다.

    2026-12-13 (키링4, 261213-102): 티켓이 생기면 몇 초 안에 밀어 주는데
    일꾼이 크론으로만 깨어나 9분씩 기다리던 문제를, 실행 방식을 바꾸지 않고 푼다.
    밀기가 없거나 레디스가 없으면 None — 그러면 지금처럼 대기열에서 고른다.
    """
    w = (who or "").strip().lower()
    if not w:
        return None
    cmd = "LLEN"                     # 1회 LLEN 성공 뒤에만 LPOP 최대 3회(LPOP 은 하나만 쓰는 명령)
    for _ in range(4):
        try:
            out = _pull_redis(cmd, w)
        except Exception:
            return None
        if cmd == "LLEN":
            if not out.isdigit() or int(out) == 0:
                return None
            cmd = "LPOP"
            continue
        tid = out
        if not tid:
            return None
        _r = Path(root) if root else qb.ROOT
        hits = (list((_r / "대기").glob(f"*{tid}*.md"))
                + list((_r / "보조").glob(f"*{tid}*.md")))
        if not hits:
            continue                      # 이미 잡혔거나 사라짐
        owner = ""
        try:
            for line in hits[0].read_text(encoding="utf-8", errors="ignore").split("\n")[:15]:
                if line.startswith("owner:"):
                    owner = line.split(":", 1)[1].strip().strip('"').strip("'")
                    break
        except Exception:
            pass
        if owner and owner.lower() not in (w, "any"):
            continue                      # 남의 티켓은 건드리지 않는다
        return tid
    return None


def main():
    ap = argparse.ArgumentParser(description="대기열에서 내가 직접 다음 일 가져오기")
    ap.add_argument("--who", required=True, help="내 이름 (pickle_2, keyring, cue, hermes, muse ...)")
    ap.add_argument("--root", default=str(qb.ROOT))
    ap.add_argument("--id", default="", help="이 티켓만 가져오기")
    ap.add_argument("--size", default="", help="작음|중간|큼 만")
    ap.add_argument("--max-est", type=int, default=0, help="예상 시간이 이 분 이하인 것만")
    ap.add_argument("--show", type=int, default=5)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--check", action="store_true", help="가져간 티켓의 시작·진행 상태 점검")
    ap.add_argument("--start-min", type=int, default=START_MIN)
    ap.add_argument("--no-event", action="store_true")
    ap.add_argument("--no-reap", action="store_true", help="다른 사람 티켓을 반납시키지 않음")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    if a.check:
        return do_check(a)
    # 밀기 우선: --id 를 안 줬고, 아직 내 진행중 티켓이 없을 때만
    if not getattr(a, "id", "") and not getattr(a, "dry_run", False):
        mine = qb.ROOT / "진행중" / (a.who or "")
        already = list(mine.glob("*.md")) if mine.exists() else []
        if not already:
            pushed = _pull_dispatch_first(a.who, a.root)
            if pushed:
                a.id = pushed
                print(f"[밀기] {pushed} 를 바로 받았어요 (기다리지 않음)")
    return do_take(a)


if __name__ == "__main__":
    sys.exit(main())
