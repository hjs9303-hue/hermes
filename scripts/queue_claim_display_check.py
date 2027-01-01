#!/usr/bin/env python3
"""queue_claim_display_check.py — 큐 '선점 표시' 무토큰 일일 점검 (261227-CLAIM-META1).

읽기 전용. 아무것도 옮기거나 지우지 않는다.
점검:
  A) 대기 티켓 입구 표시 — ready · claimable(담당 가능 여부) · prereq(선행 조건) 가 다 있는가
  B) 진행중 티켓 담당 표시 — claimed_by · leased_by · 진행중/<담당>/ 폴더 이름 중 하나는 있어야 한다
  C) 비인격 보유 — 담당 이름이 workers_registry 정본(일꾼·별칭·슬롯)이나 가족 레인(keyring_3_1 꼴)이 아닌가
  E) 준비·선점가능 불일치 — ready=true 인데 claimable=false 인 대기 티켓(그리고 그 역방향)을 ready_claimable_불일치 로 센다
     (261230-129: 표시 존재만 보고 '준비인데 선점 불가'를 못 잡던 구멍. 상태기록 나이도 결과에 싣는다)
  D) 진행중 표시 ↔ 실제 생존 대조 (원격 워커=로컬 PID 없음 을 유령으로 오판하지 않는다 · 심박+임대 기준)
     · 로컬 프로세스(ps: auto_work.py --agent X / agent_wake_run.py X) 발견 → 생존(프로세스)
     · 임대 유효(lease_until > now) + 심박 신선(≤HB 창, 기본 45분) → 생존(심박)
         심박 = agent_state updated_at/last_seen · 티켓 본문 본인 진행기록 시각 ·
                agent_wake_result.log '일함' 중 가장 최근 (mtime 은 심박 아님)
     · 임대 유효인데 심박 끊김 → 낡음(심박끊김) · 임대 만료 → 낡음(임대만료)
  판정: 막힘(표시 누락·담당없음·비인격) > 낡음(심박끊김·임대만료) > 정상

사용: python3 queue_claim_display_check.py [--root <큐루트>] [--json] [--write-state]
롤백: CLAIM_DISPLAY_HB_V1=0 → 예전 방식(agent_state 'working' + 20분 창만; 진행중 담당 표시만)으로 판정.
"""
import argparse
import datetime
import glob
import json
import os
import re
import subprocess
import sys
import time

ROOT = os.path.expanduser("~/.hermes/local_queue/백로그_큐")
REG = os.path.expanduser("~/.hermes/state/workers_registry.json")
ASTATE = os.path.expanduser("~/.hermes/state/agent_state.json")
WAKE_LOG = os.path.expanduser("~/.hermes/state/agent_wake_result.log")
STATE_OUT = os.path.expanduser("~/.hermes/state/queue_claim_display_check.json")
HB_MIN = int(os.environ.get("CLAIM_CHECK_HB_MIN", "45") or 45)
LEASE_TTL_MIN = int(os.environ.get("CLAIM_CHECK_LEASE_TTL_MIN", "30") or 30)
STATE_STALE_MIN = int(os.environ.get("CLAIM_CHECK_STATE_STALE_MIN", "90") or 90)

_TS_RE = re.compile(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2}(?::\d{2})?)([+-]\d{2}:?\d{2})?")
_PROC_RE = re.compile(
    r"(?:auto_work\.py\s+--agent\s+([A-Za-z0-9_]+)|agent_wake_run\.py\s+([A-Za-z0-9_]+)|--agent[= ]([A-Za-z0-9_]+))")


def _hb_v1_on():
    """롤백: CLAIM_DISPLAY_HB_V1=0 → 예전 20분 창 판정."""
    return str(os.environ.get("CLAIM_DISPLAY_HB_V1", "1")).strip().lower() not in ("0", "false", "off", "no")


def _to_epoch(s):
    s = str(s or "").strip()
    if not s:
        return 0.0
    try:
        d = s
        if d.endswith("Z"):
            d = d[:-1] + "+00:00"
        if re.search(r"[+-]\d{4}$", d):
            d = d[:-2] + ":" + d[-2:]
        return datetime.datetime.fromisoformat(d).timestamp()
    except Exception:
        m = _TS_RE.search(s)
        if not m:
            return 0.0
        try:
            return datetime.datetime.fromisoformat(m.group(0)).timestamp()
        except Exception:
            return 0.0


def fm(path, limit=12000):
    try:
        t = open(path, encoding="utf-8", errors="replace").read(limit)
    except Exception:
        return {}
    m = re.match(r"^---\n(.*?)\n---", t, re.S)
    d = {}
    if m:
        for ln in m.group(1).splitlines():
            if ":" in ln:
                k, v = ln.split(":", 1)
                d[k.strip()] = v.strip().strip('"').strip("'")
    return d


def registry_names(path=None):
    try:
        d = json.load(open(path or REG, encoding="utf-8"))
        workers = set((d.get("workers") or {}).keys())
        slots = set((d.get("slots") or {}).keys())
        aliases = {str(k).lower() for k in (d.get("aliases") or {}).keys()}
        return workers | slots | aliases, workers | slots
    except Exception:
        return set(), set()


def agent_states(path=None):
    try:
        d = json.load(open(path or ASTATE, encoding="utf-8"))
        return {str(k).lower(): v for k, v in (d.get("agents") or {}).items()}
    except Exception:
        return {}


def wake_work_ts(path=None):
    """agent_wake_result.log 마지막 '일함' 시각: {agent: epoch} (프로세스가 짧게 끝나도 흔적)."""
    out = {}
    try:
        lines = open(path or WAKE_LOG, encoding="utf-8", errors="ignore").readlines()[-400:]
    except Exception:
        return out
    for ln in lines:
        parts = ln.rstrip("\n").split("\t")
        if len(parts) < 3 or parts[2] != "일함":
            continue
        ts = _to_epoch(parts[0])
        if ts:
            w = parts[1].strip().lower()
            out[w] = max(out.get(w, 0.0), ts)
    return out


def ps_worker_procs():
    """지금 실제로 돌고 있는 일꾼 프로세스 {agent: [pid,...]} (원격 API 워커는 없을 수 있다)."""
    out = {}
    try:
        ps = subprocess.run(["ps", "-eo", "pid,etimes,args"], capture_output=True, text=True, timeout=5).stdout or ""
    except Exception:
        return out
    me = os.getpid()
    for line in ps.splitlines()[1:]:
        if "ps -eo" in line or "grep" in line:
            continue
        m = _PROC_RE.search(line)
        if not m:
            continue
        w = (m.group(1) or m.group(2) or m.group(3) or "").strip().lower()
        if not w:
            continue
        try:
            pid = int(line.split(None, 1)[0])
        except Exception:
            pid = 0
        if pid == me:
            continue
        out.setdefault(w, []).append(pid)
    return out


def is_family(name, reg):
    """keyring_3_1 처럼 등록 이름(또는 슬롯) + _숫자 꼴의 가족 레인인가."""
    if not name or not reg:
        return False
    parts = str(name).lower().split("_")
    for i in range(len(parts) - 1, 0, -1):
        base = "_".join(parts[:i])
        if base in reg and parts[i].isdigit():
            return True
    return False


def own_progress_ts(txt, who):
    """티켓 본문에서 그 일꾼 이름이 붙은 진행 기록 줄의 마지막 시각(epoch)."""
    w = str(who or "").strip().lower()
    if not w:
        return 0.0
    best = 0.0
    for ln in txt.splitlines()[-800:]:
        s = ln.strip()
        if not s.startswith(("- ", "* ")):
            continue
        if w not in s.lower():
            continue
        m = _TS_RE.search(s)
        if not m:
            continue
        best = max(best, _to_epoch(m.group(0)))
    return best


def _lease_until(meta):
    return _to_epoch(meta.get("lease_until"))


def _holder(meta, path):
    h = (meta.get("claimed_by") or meta.get("leased_by") or "").strip()
    if h:
        return h
    parent = os.path.basename(os.path.dirname(path))
    return parent if parent and parent != "진행중" else ""


def _fresh(ts, now=None, minutes=20):
    """agent_state updated_at 이 minutes 안이면 최근 활동으로 본다(구 방식)."""
    try:
        t = _to_epoch(ts)
        now = time.time() if now is None else now
        return bool(t) and (now - t) <= minutes * 60
    except Exception:
        return False


def _legacy_scan(root, reg, st, now):
    """CLAIM_DISPLAY_HB_V1=0 롤백 경로 — 예전 판정(진행중 담당·agent_state 20분 창)."""
    wait = sorted(glob.glob(os.path.join(root, "대기", "*.md")))
    prog = sorted(glob.glob(os.path.join(root, "진행중", "*.md")) +
                  glob.glob(os.path.join(root, "진행중", "*", "*.md")))
    out = {"대기": len(wait), "ready_없음": [], "진행중": len(prog),
           "담당_없음": [], "비인격": [], "미등록_가족레인": [],
           "프로세스_살아있음": 0, "프로세스_죽음": [], "판정": "정상", "mode": "legacy"}
    for p in wait:
        d = fm(p)
        r = (d.get("ready") or "").strip().lower()
        if r not in ("true", "false"):
            out["ready_없음"].append(d.get("id") or os.path.basename(p))
    for p in prog:
        d = fm(p)
        tid = d.get("id") or os.path.basename(p)
        holder = (d.get("claimed_by") or d.get("leased_by") or "").strip()
        if not holder:
            out["담당_없음"].append(tid)
            continue
        if reg and holder.lower() not in reg:
            if is_family(holder, reg):
                out["미등록_가족레인"].append(f"{tid}:{holder}")
            else:
                out["비인격"].append(f"{tid}:{holder}")
        a = st.get(holder.lower()) or {}
        if a.get("state") == "working" and _fresh(a.get("updated_at"), now=now):
            out["프로세스_살아있음"] += 1
        else:
            out["프로세스_죽음"].append(f"{tid}:{holder}:{a.get('state', '상태없음')}")
    if out["ready_없음"] or out["담당_없음"] or out["비인격"]:
        out["판정"] = "막힘"
    elif out["프로세스_죽음"]:
        out["판정"] = "낡음"
    return out


def scan(root, registry=None, agent_state_path=None, wake_log=None, now=None):
    now = time.time() if now is None else float(now)
    reg, reg_strict = registry_names(registry)
    st = agent_states(agent_state_path)
    if not _hb_v1_on():
        return _legacy_scan(root, reg, st, now)
    wake = wake_work_ts(wake_log)
    procs = ps_worker_procs()
    wait = sorted(glob.glob(os.path.join(root, "대기", "*.md")))
    prog = sorted(glob.glob(os.path.join(root, "진행중", "*.md")) +
                  glob.glob(os.path.join(root, "진행중", "*", "*.md")))
    out = {
        "ts": datetime.datetime.fromtimestamp(now).astimezone().isoformat(timespec="seconds"),
        "mode": "heartbeat_v1",
        "hb_min": HB_MIN,
        "대기": len(wait), "ready_없음": [], "claimable_없음": [], "prereq_없음": [],
        "ready_claimable_불일치": [], "ready_claimable_불일치_사유": {}, "claimable_ready_불일치": [],
        "표시선점가능_실제차단": [], "표시선점가능_실제차단_사유": {},
        "진행중": len(prog), "담당_없음": [], "비인격": [], "미등록_가족레인": [],
        "생존_프로세스": 0, "생존_심박": 0,
        "낡음_심박끊김": [], "낡음_임대만료": [],
        "판정": "정상",
    }
    # 2027-01-01 muse(261231-791 1단계): 반대 방향 어긋남 — ready+claimable=true 인데
    # 정적 조건(진행중 동일 파일·차단사유 잔존·재개시각·담당지정·선행·유효임대)으로 실제 선점이 막힌 건.
    # 자리(pool)·순서·홀드 같은 실행 시점 차단은 여기서 못 보므로 하한값이다.
    # 롤백: CLAIM_DISPLAY_FALSE_CLAIMABLE_V1=0
    _fc_on = str(os.environ.get("CLAIM_DISPLAY_FALSE_CLAIMABLE_V1", "1")).strip().lower() not in ("0", "false", "off", "no")
    _prog_targets = {}
    if _fc_on:
        for _pp in prog:
            if os.path.basename(_pp).startswith(".") or ".bak" in _pp:
                continue
            _pd = fm(_pp)
            for _k in ("target_file", "files"):
                for _v in str(_pd.get(_k) or "").split(","):
                    _b = os.path.basename(_v.strip().strip('"').strip("'"))
                    if _b:
                        _prog_targets.setdefault(_b, _pd.get("id") or os.path.basename(_pp))
    for p in wait:
        if os.path.basename(p).startswith(".") or ".bak" in p:
            continue
        d = fm(p)
        tid = d.get("id") or os.path.basename(p)
        r = (d.get("ready") or "").strip().lower()
        if r not in ("true", "false"):
            out["ready_없음"].append(tid)
        cl = (d.get("claimable") or "").strip().lower()
        if cl not in ("true", "false"):
            out["claimable_없음"].append(tid)
        if not (d.get("prereq") or "").strip():
            out["prereq_없음"].append(tid)
        # 261230-129: 표시 존재가 아니라 두 표시의 뜻이 어긋나는지 본다.
        if r == "true" and cl == "false":
            out["ready_claimable_불일치"].append(tid)
            out["ready_claimable_불일치_사유"][tid] = str(d.get("claim_block") or "")[:120]
        elif r == "false" and cl == "true":
            out["claimable_ready_불일치"].append(tid)
        if _fc_on and r == "true" and cl == "true":
            _why = []
            if str(d.get("claim_block") or "").strip():
                _why.append("차단사유 잔존: " + str(d.get("claim_block"))[:80])
            for _k in ("target_file", "files"):
                for _v in str(d.get(_k) or "").split(","):
                    _b = os.path.basename(_v.strip().strip('"').strip("'"))
                    if _b and _b in _prog_targets:
                        _why.append(f"진행중 동일 파일 {_b} ({_prog_targets[_b]})")
            _ra = _to_epoch(d.get("resume_after"))
            if _ra and _ra > now:
                _why.append("재개시각 미도래: " + str(d.get("resume_after")))
            _own = str(d.get("owner") or "").strip()
            if _own and _own.lower() not in ("any", "공용"):
                _why.append("담당 지정: " + _own)
            if str(d.get("depends_on") or "").strip():
                _why.append("선행 잔존: " + str(d.get("depends_on"))[:60])
            _lu = _to_epoch(d.get("lease_until"))
            if _lu and _lu > now and str(d.get("leased_by") or "").strip():
                _why.append("유효 임대: " + str(d.get("leased_by")))
            if _why:
                out["표시선점가능_실제차단"].append(tid)
                out["표시선점가능_실제차단_사유"][tid] = "; ".join(sorted(set(_why)))[:200]
    for p in prog:
        if os.path.basename(p).startswith(".") or ".bak" in p:
            continue
        try:
            txt = open(p, encoding="utf-8", errors="replace").read()
        except Exception:
            txt = ""
        d = fm(p)
        tid = d.get("id") or os.path.basename(p)
        holder = _holder(d, p)
        if not holder:
            out["담당_없음"].append(tid)
            continue
        hl = holder.lower()
        if reg:
            if hl not in reg:
                if is_family(hl, reg):
                    out["미등록_가족레인"].append(f"{tid}:{holder}")
                else:
                    out["비인격"].append(f"{tid}:{holder}")
        if procs.get(hl):
            out["생존_프로세스"] += 1
            continue
        # 심박(heartbeat): agent_state · 본인 진행기록 · 웨이크 '일함' · 티켓 mtime 중 가장 최근
        a = st.get(hl) or {}
        try:
            mtime = os.stat(p).st_mtime
        except OSError:
            mtime = 0.0
        # mtime 은 심박에 넣지 않는다 — 0토큰 루틴이 파일을 다시 써서 mtime 만 새로워진다.
        hb = max(_to_epoch(a.get("updated_at")), _to_epoch(a.get("last_seen")),
                 own_progress_ts(txt, hl), wake.get(hl, 0.0))
        lu = _lease_until(d)
        if lu:
            lease_ok = lu > now
        else:
            lease_ok = (now - mtime) <= LEASE_TTL_MIN * 60
        hb_age = max(0.0, now - hb) / 60.0 if hb else None
        if lease_ok and hb and (now - hb) <= HB_MIN * 60:
            out["생존_심박"] += 1
        elif lease_ok:
            out["낡음_심박끊김"].append(f"{tid}:{holder}:hb={('%.0fm' % hb_age) if hb_age is not None else '없음'}")
        else:
            out["낡음_임대만료"].append(f"{tid}:{holder}:lease_until={d.get('lease_until') or '없음'}")
    out["ready_claimable_불일치_건수"] = len(out["ready_claimable_불일치"])
    out["claimable_ready_불일치_건수"] = len(out["claimable_ready_불일치"])
    out["표시선점가능_실제차단_건수"] = len(out["표시선점가능_실제차단"])
    try:
        _smt = os.path.getmtime(STATE_OUT)
        out["상태기록_시각"] = datetime.datetime.fromtimestamp(_smt).astimezone().isoformat(timespec="seconds")
        out["상태기록_나이_분"] = int(max(0.0, (now - _smt) / 60.0))
        out["상태기록_갱신"] = "신선" if (now - _smt) <= STATE_STALE_MIN * 60 else "낡음"
    except OSError:
        out["상태기록_시각"] = ""
        out["상태기록_나이_분"] = None
        out["상태기록_갱신"] = "없음"
    if (out["ready_없음"] or out["claimable_없음"] or out["prereq_없음"] or out["담당_없음"]
            or out["비인격"] or out["ready_claimable_불일치"] or out["claimable_ready_불일치"]
            or out["표시선점가능_실제차단"]):
        out["판정"] = "막힘"
    elif out["낡음_심박끊김"] or out["낡음_임대만료"]:
        out["판정"] = "낡음"
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description="큐 선점 표시 무토큰 일일 점검(읽기 전용)")
    ap.add_argument("--root", default=ROOT)
    ap.add_argument("--registry", default=None, help="workers_registry.json 경로(시험용)")
    ap.add_argument("--agent-state", dest="agent_state", default=None, help="agent_state.json 경로(시험용)")
    ap.add_argument("--wake-log", dest="wake_log", default=None, help="agent_wake_result.log 경로(시험용)")
    ap.add_argument("--now-ts", dest="now_ts", type=float, default=None, help="기준 시각 epoch(시험용)")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--write-state", dest="write_state", action="store_true",
                    help="state/queue_claim_display_check.json 에 결과 기록(일일 기록)")
    ap.add_argument("--no-write-state", dest="no_write_state", action="store_true",
                    help="기본 자동 상태 기록을 끈다(읽기 전용 실행)")
    ap.add_argument("--state-path", dest="state_path", default=None, help="기록 파일 경로(시험용)")
    a = ap.parse_args(argv)
    # 261231-786 체크2: 없는 큐루트/빈 큐를 대기0·진행중0·판정 정상으로 거짓통과시키지 않는다.
    #   빈입력=못봤다(NOT_SEEN rc2). 롤백 CLAIM_DISPLAY_EMPTY_GUARD=0.
    if str(os.environ.get("CLAIM_DISPLAY_EMPTY_GUARD", "1")).strip().lower() not in ("0", "false", "off", "no"):
        _missing = [d for d in ("대기", "진행중") if not os.path.isdir(os.path.join(a.root, d))]
        _seen = 0 if _missing else len(glob.glob(os.path.join(a.root, "대기", "*.md"))) + len(glob.glob(os.path.join(a.root, "진행중", "*.md"))) + len(glob.glob(os.path.join(a.root, "진행중", "*", "*.md")))
        if _missing or _seen == 0:
            _r = {"판정": "못봤다", "NOT_SEEN": True, "root": a.root, "missing_dirs": _missing, "seen_tickets": _seen}
            print(json.dumps(_r, ensure_ascii=False) if a.json else f"[선점표시점검] 판정=못봤다(NOT_SEEN) root={a.root} missing={_missing} seen={_seen}")
            return 2
    r = scan(a.root, registry=a.registry, agent_state_path=a.agent_state,
             wake_log=a.wake_log, now=a.now_ts)
    # 261230-129: 상태 기록이 04:32(하루 1회 queue_hygiene_daily) 이후 끊겨 낡았다.
    #   기본 큐루트로 도는 점검은 --write-state 없이도 자기 기록을 갱신해 다시 잇는다.
    _auto = (not a.no_write_state) and a.state_path is None and os.path.abspath(a.root) == os.path.abspath(ROOT)
    if a.write_state or _auto:
        sp = a.state_path or STATE_OUT
        try:
            os.makedirs(os.path.dirname(sp), exist_ok=True)
            tmp = sp + ".tmp.%d" % os.getpid()
            with open(tmp, "w", encoding="utf-8") as fh:
                json.dump(r, fh, ensure_ascii=False, indent=1)
            os.replace(tmp, sp)
        except Exception as exc:  # noqa: BLE001
            print("[warn] 상태 기록 실패: %s" % exc, file=sys.stderr)
    if a.json:
        print(json.dumps(r, ensure_ascii=False))
        return 0
    if r.get("mode") == "legacy":
        print(f"[선점표시점검] 판정={r['판정']} · 대기 {r['대기']} ready없음 {len(r['ready_없음'])} · "
              f"진행중 {r['진행중']} 담당없음 {len(r['담당_없음'])} 비인격 {len(r['비인격'])} · "
              f"가족레인미등록 {len(r['미등록_가족레인'])} · "
              f"최근활동 {r['프로세스_살아있음']} 낡음 {len(r['프로세스_죽음'])} (legacy)")
        for k in ("ready_없음", "담당_없음", "비인격", "미등록_가족레인", "프로세스_죽음"):
            if r[k]:
                print(f"  {k}: " + ", ".join(r[k][:8]) + (" …" if len(r[k]) > 8 else ""))
        return 0
    print(f"[선점표시점검] 판정={r['판정']} · 대기 {r['대기']} ready없음 {len(r['ready_없음'])} "
          f"claimable없음 {len(r['claimable_없음'])} prereq없음 {len(r['prereq_없음'])} · "
          f"진행중 {r['진행중']} 담당없음 {len(r['담당_없음'])} 비인격 {len(r['비인격'])} "
          f"가족레인미등록 {len(r['미등록_가족레인'])} · "
          f"생존 프로세스 {r['생존_프로세스']} 심박 {r['생존_심박']} · "
          f"낡음 심박끊김 {len(r['낡음_심박끊김'])} 임대만료 {len(r['낡음_임대만료'])}")
    print(f"[선점표시점검] 준비·선점가능 불일치 {r.get('ready_claimable_불일치_건수', 0)}건 "
          f"{r.get('ready_claimable_불일치', [])[:8]} · 역방향(선점가능·준비미달) "
          f"{r.get('claimable_ready_불일치_건수', 0)}건 {r.get('claimable_ready_불일치', [])[:8]} · "
          f"표시선점가능·실제차단 {r.get('표시선점가능_실제차단_건수', 0)}건 {r.get('표시선점가능_실제차단', [])[:8]} · "
          f"상태기록 {r.get('상태기록_시각', '')} ({r.get('상태기록_나이_분')}분 전·{r.get('상태기록_갱신', '')})")
    for k in ("ready_없음", "claimable_없음", "prereq_없음", "ready_claimable_불일치", "claimable_ready_불일치",
              "표시선점가능_실제차단",
              "담당_없음", "비인격", "미등록_가족레인", "낡음_심박끊김", "낡음_임대만료"):
        if r[k]:
            print(f"  {k}: " + ", ".join(r[k][:8]) + (" …" if len(r[k]) > 8 else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
