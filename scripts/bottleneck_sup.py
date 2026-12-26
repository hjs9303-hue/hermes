#!/usr/bin/env python3
"""병목 가드 — 감독관 회차에 합친 판 (261217-113, keyring_3_3).

새 타이머 없이 factory_supervisor.py 한 회차 안에서 돈다.
- 부모가 보류/완료/취소인 선작업 티켓 → 보류로 이동(삭제 없음)
- 같은 앱(뮤직/교번/공부/투자/대시보드) 동시 진행 → 배정 단계에서 막는다(모듈이 다르면 허용)
- 30분 넘게 CPU 50% 이상인 작업의 이름표(담당자·티켓번호·시작시각) 기록 + 총괄팀 알림 (자동 종료 없음)
- 브릿지 /ping 실패가 2분 넘게 이어지면 원인 기록 + 총괄팀 알림 한 줄

감독관이 부르는 것: app_conflict(fname, txt) · run_supervisor_guard(actions, post_event)
단독 실행: python3 bottleneck_sup.py --dry
"""
import json
import os
import re
import subprocess
import time
import urllib.request

Q = os.environ.get("BOTTLENECK_SUP_Q", "/home/fred9303/.hermes/local_queue/백로그_큐")
STATE_DIR = os.environ.get("BOTTLENECK_SUP_STATE", os.path.expanduser("~/.hermes/state"))
LOG = os.path.expanduser("~/.hermes/bottleneck_guard.log")
LONGWORK_STATE = os.path.join(STATE_DIR, "bottleneck_longwork.json")
BRIDGE_STATE = os.path.join(STATE_DIR, "bottleneck_bridge.json")
LAST_STATE = os.path.join(STATE_DIR, "bottleneck_sup_last.json")
PING_URL = "http://127.0.0.1:8090/ping"
BRIDGE_HEALTH_LOG = os.path.expanduser("~/.hermes/bridge_healthcheck.log")
AGENT_STATE = os.path.expanduser("~/.hermes/state/agent_state.json")
CLOSED_FOLDERS = ("보류", "완료", "취소", "보류_중복정리")

# 같은 앱 판정: 파일 이름의 낱말 + 화면 파일/원본 폴더
APP_KEYS = {
    "뮤직": ("뮤직", "MuseWave", "music"),
    "교번": ("교번", "shift"),
    "공부": ("공부", "study"),
    "투자": ("투자", "무한", "VR"),
    "대시보드": ("대시보드", "협업관제", "collab"),
}
APP_FILE_HINTS = {
    "music.html": "뮤직", "music_src": "뮤직",
    "shift.html": "교번", "shift_src": "교번",
    "study.html": "공부",
    "invest.html": "투자",
    "collab.html": "대시보드", "index.html": "대시보드",
}
MOD_RE = re.compile(r"([0-9A-Za-z_.\-]+\.(?:js|py|html|css))")


def _read(p):
    try:
        with open(p, encoding="utf-8", errors="replace") as f:
            return f.read()
    except OSError:
        return ""


def _load_json(p, default):
    try:
        with open(p, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _save_json(p, d):
    try:
        os.makedirs(os.path.dirname(p), exist_ok=True)
        tmp = p + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False)
        os.replace(tmp, p)
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def _log(msg):
    try:
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(time.strftime("%Y-%m-%d %H:%M:%S") + " " + msg + "\n")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def _is_prework(fname, txt):
    head = (txt or "")[:2500]
    if re.search(r'(?mi)^prework:\s*"?(1|true|yes)', head):
        return True
    if re.search(r'(?mi)^lane:\s*"?prework', head):
        return True
    if "선작업" in (fname or ""):
        return True
    m = re.search(r'(?m)^title:\s*"?([^\n"]+)', head)
    return bool(m and "[선작업]" in m.group(1))


def _apps_of(fname, txt):
    """앱 판정은 티켓 파일 이름만 본다(본문은 다른 앱을 언급만 해도 섞여 오탐)."""
    name = (fname or "")
    out = set()
    for app, keys in APP_KEYS.items():
        if any(k in name for k in keys):
            out.add(app)
    return out


def _modules(fname, txt):
    """고치는 모듈: 파일 이름 + 제목 줄 + files: 필드에 적힌 .js/.py/.html 이름만 본다."""
    blob = fname or ""
    for m in re.finditer(r'(?m)^(?:title|files|targets):\s*(.+)$', (txt or "")[:2500]):
        blob += " " + m.group(1)
    return set(m.lower() for m in MOD_RE.findall(blob))


_DOING_CACHE = {"ts": 0.0, "rows": None}


def _doing(force=False):
    now = time.time()
    if not force and _DOING_CACHE["rows"] is not None and now - _DOING_CACHE["ts"] < 45:
        return _DOING_CACHE["rows"]
    rows = []
    base = os.path.join(Q, "진행중")
    try:
        workers = os.listdir(base)
    except OSError:
        workers = []
    for w in workers:
        d = os.path.join(base, w)
        if not os.path.isdir(d):
            continue
        try:
            fns = os.listdir(d)
        except OSError:
            continue
        for fn in fns:
            if not fn.endswith(".md"):
                continue
            txt = _read(os.path.join(d, fn))
            if _is_prework(fn, txt):
                continue
            rows.append((w + "/" + fn, txt))
    _DOING_CACHE.update(ts=now, rows=rows)
    return rows


def app_conflict(fname, txt, doing=None, refresh=False):
    """후보 티켓이 이미 진행중인 같은 앱 티켓과 겹치면 이유 문자열, 아니면 ''.

    같은 앱이라도 고치는 모듈(파일 이름 집합)이 서로 겹치지 않으면 동시 허용.
    """
    apps = _apps_of(fname, txt)
    if not apps:
        return ""
    mods = _modules(fname, txt)
    if doing is None:
        doing = _doing(force=refresh)
    for dname, dtxt in doing:
        if not (_apps_of(dname, dtxt) & apps):
            continue
        dmods = _modules(dname, dtxt)
        if mods and dmods and not (mods & dmods):
            continue  # 모듈이 다르면 동시 허용
        return "같은 앱(%s) 진행중: %s" % ("/".join(sorted(apps)), dname[:70])
    return ""


def clean_prework_holds(dry=False):
    """부모가 보류/완료/취소인 선작업을 보류로 이동(삭제 없음)."""
    moved = []
    idx = {}
    for folder in ("대기", "진행중", "보류", "완료", "취소", "보류_중복정리"):
        d0 = os.path.join(Q, folder)
        if not os.path.isdir(d0):
            continue
        for root, dirs, files in os.walk(d0):
            for fn in files:
                if not fn.endswith(".md"):
                    continue
                m = re.match(r'^(?:auto_)?(2612\d\d-[A-Za-z0-9]+)', fn)
                if m:
                    idx.setdefault(m.group(1), (folder, os.path.join(root, fn)))
    for folder in ("대기", "진행중"):
        d0 = os.path.join(Q, folder)
        if not os.path.isdir(d0):
            continue
        for root, dirs, files in os.walk(d0):
            for fn in files:
                if "선작업" not in fn or not fn.endswith(".md"):
                    continue
                p = os.path.join(root, fn)
                txt = _read(p)
                parent = ""
                mpre = re.search(r'(?m)^prework_for:\s*"?([^"\n]+)', txt)
                if mpre:
                    parent = mpre.group(1).strip().split()[0].strip('"')
                if not parent:
                    m = re.search(r'선작업_(?:auto_)?(2612\d\d-[A-Za-z0-9-]+?)_', fn)
                    if m:
                        parent = m.group(1)
                if not parent:
                    continue
                pinfo = idx.get(parent) or idx.get("auto_" + parent)
                if not pinfo:
                    continue
                pfolder = pinfo[0]
                if pfolder not in CLOSED_FOLDERS:
                    continue
                if dry:
                    moved.append((fn, parent, pfolder))
                    continue
                dst = os.path.join(Q, "보류", fn)
                if os.path.exists(dst):
                    continue
                nt = re.sub(r'ready:\s*"?true"?', 'ready: false', txt, count=1)
                if "not_ready_reason:" not in nt[:2000] and nt.startswith("---\n"):
                    # 261225: ready:false에는 사유를 함께 남겨 고아 ready:false가 되지 않게 한다
                    nt = nt.replace("---\n", '---\nnot_ready_reason: "선행 부모 %s %s — 병목 가드"\n' % (parent, pfolder), 1)
                nt += ("\n\n## 병목 가드 자동 정리 (261217-113)\n"
                       "- 부모 티켓 %s가 %s 상태라 선작업을 보류로 옮겼다. 부모가 대기로 돌아오면 다시 켠다.\n"
                       % (parent, pfolder))
                try:
                    with open(dst, "w", encoding="utf-8") as f:
                        f.write(nt)
                    os.remove(p)
                    moved.append((fn, parent, pfolder))
                except OSError as _io_exc:
                    print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return moved


def _etime_sec(s):
    d = 0
    if "-" in s:
        d, s = s.split("-", 1)
        d = int(d) * 86400
    p = [int(x) for x in s.split(":")]
    return d + (p[0] * 3600 + p[1] * 60 + p[2] if len(p) == 3 else p[0] * 60 + p[1])


def _agent_by_pid():
    st = _load_json(AGENT_STATE, {})
    out = {}
    for who, info in (st.get("agents") or {}).items():
        try:
            pid = int(info.get("pid") or 0)
        except Exception:
            pid = 0
        if pid > 0:
            out[pid] = (who, info.get("ticket") or "", info.get("state") or "")
    return out


def long_work_tags(actions, post_event=None, dry=False):
    """30분 넘게 CPU 50% 이상 쓰는 작업에 이름표를 남기고 총괄팀에 알린다. 종료는 하지 않는다."""
    try:
        out = subprocess.run(["ps", "-eo", "pid,pcpu,etime,args", "--sort=-pcpu"],
                             capture_output=True, text=True, timeout=15).stdout.splitlines()[1:25]
    except Exception:
        return 0
    amap = _agent_by_pid()
    state = _load_json(LONGWORK_STATE, {})
    now = time.time()
    hits = 0
    alive = set()
    for line in out:
        parts = line.split(None, 3)
        if len(parts) < 4:
            continue
        try:
            pid, cpu, et = int(parts[0]), float(parts[1]), parts[2]
        except ValueError:
            continue
        if cpu < 50:
            break
        try:
            sec = _etime_sec(et)
        except Exception:
            continue
        if sec < 1800:
            continue
        args = parts[3].strip()
        who, ticket, _st = amap.get(pid, ("미확인", "", ""))
        started = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now - sec))
        prev = state.get(str(pid)) or {}
        rec = {"pid": pid, "cpu": cpu, "etime": et, "started_at": started,
               "args": args[:160], "owner": who, "ticket": ticket,
               "seen_at": time.strftime("%Y-%m-%d %H:%M:%S")}
        if prev.get("alerted_ts"):
            rec["alerted_ts"] = prev["alerted_ts"]
        changed = (prev.get("owner") != who) or (prev.get("ticket") != ticket)
        state[str(pid)] = rec
        alive.add(str(pid))
        hits += 1
        actions.append("longwork:%d cpu=%s owner=%s ticket=%s" % (pid, cpu, who, ticket or "-"))
        if dry or not post_event:
            continue
        if changed or now - float(prev.get("alerted_ts") or 0) > 6 * 3600:
            post_event("all", "총괄팀: 긴 작업 이름표 pid %d" % pid,
                       "30분 넘게 CPU %s%% 쓰는 작업이 있어요. 담당 %s · 티켓 %s · 시작 %s · 명령 %s. 자동 종료는 하지 않았어요."
                       % (cpu, who, ticket or "미확인", started, args[:80]))
            rec["alerted_ts"] = now
            actions.append("longwork_alert:%d" % pid)
    # 오래된 이름표 정리(3일 지난 것)
    for k in list(state.keys()):
        if k not in alive and isinstance(state.get(k), dict):
            try:
                ts = float(state[k].get("alerted_ts") or 0)
            except Exception:
                ts = 0
            if ts and now - ts > 3 * 86400:
                state.pop(k, None)
    if not dry:
        _save_json(LONGWORK_STATE, state)
    return hits


def bridge_502_check(actions, post_event=None, dry=False):
    """브릿지 /ping 실패가 2분 넘게 이어지면 원인을 기록하고 총괄팀에 한 줄 알린다."""
    now = time.time()
    ok = True
    err = ""
    try:
        urllib.request.urlopen(PING_URL, timeout=3).read(1)
    except Exception as e:
        ok = False
        err = str(e)[:100]
    state = _load_json(BRIDGE_STATE, {})
    if ok:
        if state:
            _save_json(BRIDGE_STATE, {})
        return False
    first = state.get("first_fail_ts")
    if not first:
        if not dry:
            _save_json(BRIDGE_STATE, {"first_fail_ts": now, "err": err})
        actions.append("bridge_ping_fail:%s" % err[:40])
        return True
    try:
        dur = now - float(first)
    except Exception:
        dur = 0
    if dur < 120:
        actions.append("bridge_ping_fail_%ds" % int(dur))
        return True
    if now - float(state.get("alerted_ts") or 0) > 1800:
        last = ""
        try:
            lines = _read(BRIDGE_HEALTH_LOG).strip().splitlines()
            last = lines[-1][:160] if lines else ""
        except Exception:
            pass
        if not dry:
            _log("BRIDGE_502 over %ds err=%s last_log=%s" % (int(dur), err, last))
            if post_event:
                post_event("all", "총괄팀: 브릿지 502 2분 초과",
                           "브릿지 /ping이 %d초째 응답이 없어요(%s). 마지막 감시 기록: %s"
                           % (int(dur), err, last or "-"))
            state["alerted_ts"] = now
            state["err"] = err
            _save_json(BRIDGE_STATE, state)
        actions.append("bridge_502_alert:%ds" % int(dur))
    else:
        actions.append("bridge_502:%ds" % int(dur))
    return True


def run_supervisor_guard(actions, post_event=None, dry=False):
    out = {"at": time.strftime("%Y-%m-%d %H:%M:%S")}
    try:
        mv = clean_prework_holds(dry=dry)
        out["moved_prework"] = len(mv)
        for m in mv:
            actions.append("prework_hold:%s(parent %s %s)" % (m[0][:34], m[1], m[2]))
    except Exception as e:
        actions.append("prework_guard_err:%s" % str(e)[:60])
    try:
        out["longwork"] = long_work_tags(actions, post_event, dry=dry)
    except Exception as e:
        actions.append("longwork_err:%s" % str(e)[:60])
    try:
        out["bridge_down"] = bridge_502_check(actions, post_event, dry=dry)
    except Exception as e:
        actions.append("bridge_check_err:%s" % str(e)[:60])
    if not dry:
        try:
            out["actions"] = actions[-12:]
            _save_json(LAST_STATE, out)
        except Exception:
            pass
    return out


if __name__ == "__main__":
    import sys
    _args = sys.argv[1:]
    _usage = "사용법: bottleneck_sup.py [--dry|--apps|--apply]  (무인자·--dry=미리보기, --apps=앱 충돌 조회, --apply 단독=적용)"
    if _args in (["-h"], ["--help"]):
        print(_usage); sys.exit(0)
    if _args not in ([], ["--dry"], ["--apps"], ["--apply"]):
        print(_usage, file=sys.stderr); sys.exit(2)
    acts = []
    if _args == ["--apps"]:
        rows = _doing(force=True)
        info = [{"who_file": n, "apps": sorted(_apps_of(n, t)), "mods": sorted(_modules(n, t))[:5]} for n, t in rows]
        print(json.dumps(info, ensure_ascii=False))
        sys.exit(0)
    dry = _args != ["--apply"]
    out = run_supervisor_guard(acts, None, dry=dry)
    print("BOTTLENECK_SUP", json.dumps(out, ensure_ascii=False), "dry=" + str(dry))
    for a in acts:
        print("ACT", a)
