#!/usr/bin/env python3
"""hermes_backlog_worker.py v1 — N100 24시간 자율 백로그 워커 (외부 유료 토큰 0).

무엇을 하나
  1) 공용 백로그 큐(백로그_큐/대기/)에서 내가 집을 티켓을 고른다.
     - owner: hermes  → 즉시 (명시 지시)
     - owner: keyring|any → **15분 넘게 아무도 안 집은** 티켓 중
       요약·분류·OCR·텍스트 검수형(안전 유형)만 시간 초과 폴백으로 집는다.
     - muse_* / owner: muse → 절대 안 집는다.
     - 진행중/<다른 에이전트>/ 안의 티켓은 스캔조차 하지 않는다(키링 선점 보호).
  2) 선점: 대기/ → 진행중/hermes/ 이동 + status/claimed_by 갱신 + POST /events running
  3) 처리: 전부 로컬 무료 LLM(N100 브리지 /ask-smart → solar-mini-4-5:free,
     nemotron-3-nano-omni-30b). 외부 유료 API·피클/키링 토큰 사용 0.
  4) 마감: queue_board.py 가 verify_cmd 를 돌려 통과할 때만 완료/ 이동 + /events done.
     실패·모호하면 queue_board.py block (대기/ 로 반환, status 보류).

부하 가드
  load_gate 정본의 load5 > _dyn_load_limit(15.0) 이면 이번 주기를 건너뛴다(--load-limit 로 조정).

단일 실행
  systemd 유닛이 flock 으로 감싸고, 스크립트도 자체 flock 을 잡는다(이중 보장).

사용)
  hermes_backlog_worker.py --dry-run              # 후보·라우팅만 출력(아무것도 안 바꿈)
  hermes_backlog_worker.py                        # 1주기(기본 티켓 1건, 예산 600초)
  hermes_backlog_worker.py --ticket Q11 --max-tickets 1
  hermes_backlog_worker.py --ignore-load --dry-run
"""
from __future__ import annotations
try:
    from dynamic_load_limit import get_load_limit as _dyn_load_limit
except Exception:
    _dyn_load_limit = lambda b=15.0: b


import argparse
import fcntl
import importlib.util
import json
import os
import random
import re
import shutil
import subprocess
import sys
import time
import traceback
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

# ---------------------------------------------------------------- 설정
WHO = "hermes"
QB_PATH = Path.home() / ".hermes" / "scripts" / "queue_board.py"
STATE_PATH = Path.home() / ".hermes" / "state" / "hermes_backlog_worker.json"

_SCRIPTS_DIR = str(Path(__file__).resolve().parent)
if _SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, _SCRIPTS_DIR)

def _parse_profile() -> str:
    """2026-12-25 consol77 쌍둥이 병합: muse4_backlog_worker.py 를 --profile muse4 로 흡수."""
    _args = sys.argv[1:]
    for _i, _a in enumerate(_args):
        if _a == "--profile" and _i + 1 < len(_args):
            return _args[_i + 1].strip().lower()
        if _a.startswith("--profile="):
            return _a.split("=", 1)[1].strip().lower()
    return (os.environ.get("BACKLOG_WORKER_PROFILE") or "hermes").strip().lower()


PROFILE = _parse_profile()

if PROFILE == "muse4":
    # 기존 muse4_backlog_worker.py 와 같은 k5 모듈·프로필 값(worker_status 포함 동작 그대로 보존).
    from backlog_worker_modules_k5.common import *  # noqa: F401,F403
    from backlog_worker_modules_k5.queue_ops import *  # noqa: F401,F403
    from backlog_worker_modules_k5.gate_ops import *  # noqa: F401,F403
    from backlog_worker_modules_k5.exec_lanes import *  # noqa: F401,F403
    from backlog_worker_modules_k5 import common as _k5_common
    from backlog_worker_modules_k5 import queue_ops as _k5_qops
    from backlog_worker_modules_k5 import gate_ops as _k5_gops
    from backlog_worker_modules_k5 import exec_lanes as _k5_elanes

    for _m in (_k5_common, _k5_qops, _k5_gops, _k5_elanes):
        _m.WHO = "muse_4"
        _m.STATE_PATH = Path.home() / ".hermes" / "state" / "muse4_backlog_worker.json"
        _m.LOG_PATH = Path.home() / ".hermes" / "logs" / "muse4_backlog_worker.log"
        _m.LOCK_PATH = Path("/tmp/muse4_backlog_worker.lock")

    WHO = "muse_4"
    STATE_PATH = _k5_common.STATE_PATH
    LOG_PATH = _k5_common.LOG_PATH
    LOCK_PATH = _k5_common.LOCK_PATH
else:
    from backlog_worker_modules.common import *  # noqa: F401,F403
    from backlog_worker_modules.queue_ops import *  # noqa: F401,F403
    from backlog_worker_modules.gate_ops import *  # noqa: F401,F403
    from backlog_worker_modules.exec_lanes import *  # noqa: F401,F403


# 261228 BW_FAST_SCAN_V1: pick_candidates→_prep_gate_block→core_file_queue.scan 반복 호출을
#   대기·진행중 티켓 파일 서명(mtime_ns·size·ino)이 바뀔 때만 재계산하도록 감싼다.
#   롤백: BW_FAST_SCAN_V1=0 → 예전처럼 호출마다 재계산.
def _bw_fast_scan_sig(root):
    r = Path(root)
    out = [str(r)]
    for folder in ("대기", "진행중"):
        d = r / folder
        files = []
        try:
            if d.is_dir():
                files = list(d.glob("*.md"))
                if folder == "진행중":
                    for sub in sorted(x for x in d.iterdir()
                                      if x.is_dir() and not x.name.startswith("_")):
                        files.extend(sub.glob("*.md"))
        except Exception:
            files = []
        for p in sorted(files):
            try:
                st = p.stat()
                out.append(f"{p}:{st.st_ino}:{st.st_size}:{st.st_mtime_ns}")
            except OSError:
                out.append(f"{p}:missing")
    try:
        import core_lock as _cl_sig
        _lp = str(getattr(_cl_sig, "LOG", "") or "")
        if _lp:
            st = os.stat(_lp)
            out.append(f"cl:{st.st_mtime_ns}:{st.st_size}")
    except Exception:
        pass
    return tuple(out)


def _bw_install_fast_scan_v1():
    if os.getenv("BW_FAST_SCAN_V1", "1").strip().lower() in ("0", "false", "off", "no"):
        return
    try:
        import core_file_queue as _cfq
        if getattr(_cfq, "_BW_FAST_SCAN_V1_WRAPPED", False):
            return
        _orig_scan = _cfq.scan
        _cache = {}

        def _fast_scan(root=_cfq.ROOT, *a, **kw):
            if a or kw:
                return _orig_scan(root, *a, **kw)
            try:
                sig = _bw_fast_scan_sig(root)
                hit = _cache.get(str(root))
                if hit is not None and hit[0] == sig:
                    return hit[1]
            except Exception:
                return _orig_scan(root, *a, **kw)
            res = _orig_scan(root, *a, **kw)
            try:
                _cache[str(root)] = (sig, res)
            except Exception:
                pass
            return res

        _cfq.scan = _fast_scan
        _cfq._BW_FAST_SCAN_V1_WRAPPED = True
    except Exception:
        pass


_bw_install_fast_scan_v1()


# 261228 CORE5-22 (T-05): 티켓 경계 env 정리 — 이전 티켓의 task_id·lease_gen 이 다음 라우터/통신 기록에 새지 않게 한다.
#   롤백: BOUNDARY_ENV_CLEAR_V1=0 → 예전처럼 값을 남긴다(구 동작).
def clear_ticket_boundary_env():
    os.environ.pop("HERMES_L6_PACKET", None)
    if os.getenv("BOUNDARY_ENV_CLEAR_V1", "1").strip().lower() in ("0", "false", "off", "no"):
        return
    try:
        os.environ.pop("HERMES_TICKET_ID", None)
        os.environ.pop("HERMES_LEASE_EPOCH", None)
        os.environ.pop("HERMES_LEASE_GEN", None)
    except Exception:
        pass


def check_k5_hourly_token_guard(who: str) -> tuple[bool, str]:
    """261227-IDEA-4: backlog_worker_k5(muse_4) 1시간 토큰 폭주 상한 사전 점검. 롤백: K5_HOURLY_TOKEN_GUARD_V1=0."""
    if os.getenv("K5_HOURLY_TOKEN_GUARD_V1", "1").strip().lower() in ("0", "false", "off", "no"):
        return True, "bypassed"
    try:
        import llm_proxy_guard as _lpg
        caller = os.environ.get("HERMES_AGENT_NAME") or ("backlog_worker_k5" if who in ("muse_4", "backlog_worker_k5") else who)
        _lpg.check_hourly_token_cap(caller)
        return True, "ok"
    except Exception as exc:
        if type(exc).__name__ == "HourlyTokenCapExceeded":
            return False, str(exc)
        return True, "fail_open"


def main() -> int:
    ap = argparse.ArgumentParser(
        description=("N100 muse_4 실행팀 자율 백로그 워커" if PROFILE == "muse4"
                     else "N100 hermes 자율 백로그 워커"))
    ap.add_argument("--profile", default=PROFILE, choices=("hermes", "muse4"),
                    help="워커 프로필 (기본 hermes · muse4 = muse_4 실행팀)")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--ticket", default="")
    ap.add_argument("--max-tickets", type=int, default=DEFAULT_MAX_TICKETS)
    ap.add_argument("--budget-sec", type=int, default=DEFAULT_BUDGET)
    ap.add_argument("--load-limit", type=float, default=LOAD_LIMIT)
    ap.add_argument("--ignore-load", action="store_true")
    ap.add_argument("--no-jitter", action="store_true", help="시작 지터 생략")
    args = ap.parse_args()

    # 261225-P1-LOAD-DISTRIBUTE-0TOK: 워커들이 같은 초에 몰려 기동하지 않도록 시작 2~8초 랜덤 지터
    # (롤백: WORKER_JITTER_V1=0 또는 --no-jitter)
    if not args.dry_run and not args.no_jitter and os.getenv("WORKER_JITTER_V1", "1") != "0":
        try:
            _jitter_s = random.uniform(2.0, 8.0)
            log(f"시작 지터 {_jitter_s:.1f}s 대기(동시 기동 분산)")
            time.sleep(_jitter_s)
        except Exception:
            pass

    t0 = time.monotonic()
    deadline = t0 + args.budget_sec
    st = load_state()
    st["last_run"] = iso()

    # 1) 자체 flock (systemd 쪽 flock 과 이중 보장, 다른 락 파일 사용)
    lf = None
    if not args.dry_run:
        try:
            lf = open(LOCK_PATH, "w")
            fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
            lf.write(f"{os.getpid()} {iso()}\n")
            lf.flush()
        except OSError:
            log("이미 다른 주기가 실행 중(flock) → 이번 주기 건너뜀")
            return 0

    # 261225-P1-HIVE-PEER-WATCHDOG: 주기 시작 훅 — inbox 미응답 ask 0토큰 응답 + 메트릭 참조
    if not args.dry_run:
        try:
            _sd = str(Path(__file__).resolve().parent)
            if _sd not in sys.path:
                sys.path.insert(0, _sd)
            from zr_modules import hive_peer_watchdog as _hpw
            _hpw.worker_cycle_hook(WHO)
        except Exception:
            pass

    try:
        qb = qb_module()
    except Exception as exc:
        log(f"queue_board.py 로드 실패: {exc}", "error")
        return 2
    if not qb.ROOT.is_dir():
        log(f"백로그 큐 경로 없음(마운트 확인): {qb.ROOT}", "error")
        return 2

    # 2) 부하 가드 (261227 load_gate 정본)
    try:
        import load_gate as _lg_hbw
        l1, l5, l15 = _lg_hbw.raw_loads()
    except Exception:
        l1 = l5 = l15 = 0.0
    st["last_load"] = [round(l1, 2), round(l5, 2), round(l15, 2)]
    # 1-b) 지난 주기가 죽어 남긴 선점 복구(항상 먼저)
    if not args.dry_run:
        try:
            recover_stale_claims(qb)
        except Exception as exc:
            log(f"[recover] 오류: {exc}", "warn")
    log(f"주기 시작 · load={l1:.2f}/{l5:.2f}/{l15:.2f} · 예산 {args.budget_sec}s · 티켓 {args.max_tickets}건"
        + (" [dry-run]" if args.dry_run else ""))
    # One authoritative grant; raw load is display only. Dry run never refreshes state.
    _resource_grant = 0
    if not args.dry_run:
        try:
            from zr_modules import zr_queue as _zq_resource
            if _zq_resource._aimd_pool_receipt() is None:
                import load_gate as _lg_resource
                _lg_resource.check(persist=True)
            _allow, _active, _limit = _zq_resource.can_acquire_pool_slot(qroot=str(qb.ROOT))
            _resource_grant = max(0, _limit-_active) if _allow else 0
        except Exception:
            _resource_grant = 0
        if _resource_grant <= 0:
            log("AIMD 신규 작업권 없음 — 현재 작업 유지, 이번 주기 신규 선점 보류", "warn")
            st["last_result"] = {"idle":True,"resource_grant":0,"ts":iso()}
            write_status("idle",note="AIMD 자원 회복 대기")
            save_state(st)
            return 0

    # 3) 후보
    cands = pick_candidates(qb, args)
    if args.dry_run:
        print(f"\n(대기 티켓 후보 중 처리 가능 {len(cands)}건 / load {l1:.2f})")
        return 0
    st["last_candidates"] = [m.get("id") for _, m, _, _ in cands][:10]
    # 261213-33: 안 가져간 티켓과 이유를 남긴다(디버깅용)
    try:
        _sk = last_skips()
        st["last_skips"] = _sk[:60]
        from collections import Counter as _C
        st["skip_reasons"] = dict(_C(s.get("why","") for s in _sk).most_common(12))
        log(f"안 가져간 티켓 {len(_sk)}건 · 이유 상위: " + "; ".join(f"{k}={v}" for k,v in list(st["skip_reasons"].items())[:5]))
    except Exception as _e:
        log(f"[skip-log] {_e}", "warn")
    if not cands:
        log("집을 티켓 없음 → 대기(idle)")
        st["last_result"] = {"idle": True, "ts": iso()}
        _top = ", ".join(f"{k}={v}" for k,v in list(st.get("skip_reasons",{}).items())[:3])
        write_status("idle", note=("집을 티켓 없음 · 이유: " + _top) if _top else "집을 티켓 없음")
        save_state(st)
        return 0

    take = min(args.max_tickets, _resource_grant)

    done_ids, blocked, given_up, too_quick = [], [], [], []
    hit_limit = False
    for path, meta, body, lane in cands[:take]:
        clear_ticket_boundary_env()   # 261228 CORE5-22 T-05: 후보마다 경계 초기화(이전 티켓 값 누수 차단)
        if time.monotonic() > deadline:
            log("주기 예산 소진 → 남은 후보는 다음 주기로")
            break
        tid = meta.get("id", "?")
        outpath = find_output(meta, body)
        if outpath is None and (meta.get("owner") or "").strip().lower() in (WHO, "any"):
            outpath = Path(f"/home/fred9303/.hermes/state/워커_패치결과/{tid}_패치결과.md")
        if outpath is None:
            log(f"[{tid}] 산출물 경로 미확인 → 보류 처리", "warn")
            dest = claim(qb, path, meta, body)
            if dest:
                run_qb(["block", "--id", tid, "--who", WHO,
                        "--summary", "[자율 워커] 산출물/verify_cmd 경로를 티켓에서 찾지 못함"])
                blocked.append(tid)
            continue
        inputs = find_inputs(body + "\n" + path.stem, lane)
        dest = claim(qb, path, meta, body)
        if dest is None:
            continue
        t_claim = time.monotonic()
        if (os.getenv("HERMES_L6") == "1" and os.getenv("L6_PHASE") == "1" and os.getenv("ENV") != "0"):
            from zr_modules.control_plane_v1 import bind_l6
            try:
                packet = qb.parse(dest)[0]["l6_packet"]
                bind_l6(packet, tid, WHO)
                os.environ["HERMES_L6_PACKET"] = packet
            except Exception:
                write_status("blocked", ticket=tid, note="PREFLIGHT_BIND_LOCK")
                # Ownership is uncertain. Do not return someone else's ticket.
                clear_ticket_boundary_env()
                break
        matched_skills = select_skills_for_ticket(lane, path.stem + " " + body)
        # 261227 LASTSHOT-2: 이 티켓을 처리하는 동안 6경계 3값(task_id·lease_epoch)이 라우터(llm-usage)·통신에 자동으로 붙게 한다(롤백 BOUNDARY_TRACE3_V1=0)
        if os.getenv("BOUNDARY_TRACE3_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
            try:
                os.environ["HERMES_TICKET_ID"] = str(tid)
                _b3_meta = (qb.parse(dest)[0] if dest else {}) or {}
                _b3_ep = str(_b3_meta.get("lease_epoch") or meta.get("lease_epoch") or "").strip()
                if _b3_ep.isdigit():
                    os.environ["HERMES_LEASE_EPOCH"] = _b3_ep
                else:
                    os.environ.pop("HERMES_LEASE_EPOCH", None)
            except Exception:
                pass
        log(f"[{tid}] lane={lane} → {outpath}" + (f" · skills={matched_skills}" if matched_skills else ""))
        write_status("working", ticket=tid, note=f"lane={lane}")
        # 261225-P1-ALL-WORKERS-RAIL: claim 직후 입구 처방(find_part 상위 3개 + 완료 5줄 템플릿)
        try:
            from zr_modules import workers_rail as _wr_hb
            _presc_hb = _wr_hb.claim_prescription(body, ticket_id=tid, who=WHO, path=str(dest))
            if _presc_hb:
                _brief_hb = _wr_hb.prescription_brief(_presc_hb)
                log(f"[{tid}] {_brief_hb}")
                qb.append_log(dest, f"{WHO}: 입구 처방(자동) — {_brief_hb}")
        except Exception as _hb_e:
            log(f"[{tid}] 입구 처방 훅 오류: {_hb_e}", "warn")
        # 261227 WORK_CORE_INTAKE_HOOK (1초 롤백: WORK_CORE_FLOW_V1=0)
        if os.getenv("WORK_CORE_FLOW_V1", "1") != "0":
            try:
                _wci = subprocess.run([sys.executable, os.path.expanduser("~/.hermes/scripts/work_core.py"), "intake", "--ticket", tid, "--query", (meta.get("title") or path.stem)[:80]], capture_output=True, text=True, timeout=25)
                if _wci.returncode != 0:
                    log(f"[{tid}] work_core intake rc={_wci.returncode}", "warn")
            except Exception as _wce:
                log(f"[{tid}] work_core intake err: {_wce}", "warn")
        ctx = {"qb": qb, "dest": dest, "meta": meta, "body": body, "outpath": outpath,
               "inputs": inputs, "deadline": deadline, "skills": matched_skills,
               "id": tid, "title": (meta.get("title") or path.stem)}
        msg = ""
        try:
            _k5_ok, _k5_reason = check_k5_hourly_token_guard(WHO)
            if not _k5_ok:
                log(f"[{tid}] 1시간 토큰 상한 초과 → 티켓 대기 복귀: {_k5_reason}", "warn")
                write_status("limit_waiting", ticket=tid, note=f"1h 토큰 상한: {_k5_reason[:100]}")
                release(qb, dest, f"1h 토큰 상한: {_k5_reason}")
                hit_limit = True
                break
            if lane not in LANES:
                raise RuntimeError(f"처리 라인 없음: {lane}")
            globals()["ACTIVE_LANE"] = lane
            ok, msg, files = LANES[lane](ctx)
            if msg.startswith("GIVE_UP:"):
                give_up(qb, dest, meta, msg[len("GIVE_UP:"):].strip())
                result = "given_up"
            else:
                result = finish(qb, dest, meta, f"lane={lane} · {msg}", files, ok, msg,
                                elapsed_sec=time.monotonic() - t_claim)
        except TimeoutError as exc:
            log(f"[{tid}] 시간 예산 초과 → 대기 복귀: {exc}", "warn")
            release(qb, dest, str(exc))
            result = "deferred"
        except Exception as exc:
            if status_is_limit_error(str(exc)):
                log(f"[{tid}] 한도 오류 감지 → 티켓 대기 복귀 + 한도 쉬는 중 기록", "warn")
                write_status("limit_waiting", ticket=tid,
                             reset_at=status_next_reset(str(exc)),
                             note=f"한도 오류: {str(exc)[:120]}")
                release(qb, dest, f"한도 오류: {exc}")
                hit_limit = True
                st.setdefault("history", []).insert(0, {"id": tid, "lane": lane,
                                                        "result": "limit_waiting",
                                                        "at": iso(), "msg": str(exc)[:200]})
                st["history"] = st["history"][:50]
                st["last_result"] = {"limit_waiting": True, "ticket": tid, "ts": iso()}
                save_state(st)
                break
            log(f"[{tid}] 처리 예외: {type(exc).__name__}: {exc}", "error")
            _tb_txt = (traceback.format_exc() if PROFILE == "muse4"
                       else __import__('err_squeeze').tb3(traceback.format_exc()))
            log(f"[{tid}] 트레이스백:\n{_tb_txt}", "error")
            record_failure(qb, dest, meta, f"처리 예외: {type(exc).__name__}: {exc}")
            run_qb(["block", "--id", tid, "--who", WHO,
                    "--summary", f"[자율 워커] 처리 예외: {type(exc).__name__}: {exc}"[:600]], timeout=120)
            result = "error"
        if result == "done":
            done_ids.append(tid)
        elif result == "given_up":
            given_up.append(tid)
        elif result == "too_quick":
            too_quick.append(tid)
        elif result in ("blocked", "verify_failed", "error"):
            blocked.append(tid)
        st.setdefault("history", []).insert(0, {"id": tid, "lane": lane, "result": result,
                                                "at": iso(), "msg": msg})
        st["history"] = st["history"][:50]
        save_state(st)
        clear_ticket_boundary_env()   # 261228 CORE5-22 T-05: 티켓 경계 종료(다음 기록 오염 차단)

    clear_ticket_boundary_env()   # 261228 CORE5-22 T-05: 중단·한도초과 break 뒤에도 정리
    elapsed = time.monotonic() - t0
    st["last_result"] = {"done": done_ids, "blocked": blocked, "given_up": given_up,
                           "too_quick": too_quick, "elapsed_sec": round(elapsed, 1), "ts": iso()}
    save_state(st)
    if not hit_limit:
        write_status("idle", note=f"주기 종료 · 완료 {len(done_ids)}건 · 보류 {len(blocked)}건")
    log(f"주기 종료 · 완료 {done_ids} · 보류 {blocked} · 포기 {given_up} · 1분거절 {too_quick} · {elapsed:.0f}s")
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
