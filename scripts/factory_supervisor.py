import sys

# === SINGLE_INSTANCE_FLOCK (pickle_2 2026-12-20) ===
import fcntl as _fcntl, sys as _sys
try:
    _lock_fp = open("/tmp/factory_supervisor.flock", "w")
    _fcntl.flock(_lock_fp, _fcntl.LOCK_EX | _fcntl.LOCK_NB)
except OSError:
    _sys.exit(0)
# === /SINGLE_INSTANCE_FLOCK ===
import datetime
try:
    from dynamic_load_limit import get_load_limit as _dyn_load_limit
except Exception:
    _dyn_load_limit = lambda b=15.0: b

import pathlib as _pl_b, re, time, shutil
BACKLOG = _pl_b.Path("/home/fred9303/.hermes/local_queue/백로그_큐")
#!/usr/bin/env python3
import pathlib, re, datetime, shutil, subprocess, os, json, urllib.request
from hermes_secrets import read as _hs_read  # 2026-12-13 피클4: 비밀 단일 입구
try:
    import hold_three as _hold  # 보류 세 칸 강제(2026-12-14)
except Exception:
    _hold = None

try:  # 261217-113 병목 가드(같은 앱 동시작업 차단·긴 작업 이름표·브릿지 502)
    import sys as _sys_bs
    _sys_bs.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import bottleneck_sup as _bsup
except Exception:
    _bsup = None

# 261213-87 조율 통합: 이 감독관이 조율의 중심이다.
#   - 2분마다 대기열을 보고 빈 일꾼에게 티켓을 직접 넘긴다(6번 동적 배정).
#   - '다시 알림'(queue_renotify)을 이 안에서 10분에 한 번 돌린다(따로 돌리지 않는다).
#   - '5분 조율 확인'(coordinator_watch)은 평소엔 안 돌고, 막힌 일·가짜 완료·결정이
#     필요할 때만 30분에 한 번 돈다(261213-87: 5분 확인은 결정을 위해 남겨둠).
#   - '감시자'(worker_status_watcher)는 상태 파일만 갱신하고 일 나누기는 하지 않는다.
BASE = pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐")
WAIT = BASE / "대기"
DOING = BASE / "진행중"
HOLD = BASE / "보류"
DONE = BASE / "완료"
ARCHIVE = BASE / "아카이브"
MAP_FILE = BASE / "번호매핑.md"
NOW_ISO = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).isoformat(timespec="seconds")

# 261217-GB13: 티켓 번호는 숫자만이 아니다(261217-AX01·DSA01·GB13·IB01·MH01 …).
_TID_BODY = r"2612\d{2}-(?:[A-Za-z]+\d+|\d+)"
_TID_FILE_RE = r"^(?:auto_)?(" + _TID_BODY + r")"
_TID_ANY_RE = r"(?<![0-9A-Za-z-])(" + _TID_BODY + r")(?![0-9A-Za-z])"



def send_event(kind, msg):
    try:
        subprocess.run(["python3", "/home/fred9303/.hermes/scripts/team_bus.py", "send", "#총괄", f"[{kind}] {msg}", "--from", "supervisor", "--kind", "info"], capture_output=True, timeout=5)
    except Exception:
        pass

def _tid_of_name(name):
    """파일 이름 → 티켓 번호(문자접두 포함). 없으면 None."""
    m = re.match(_TID_FILE_RE, str(name or ""))
    return m.group(1) if m else None

actions = []


_READ_CACHE = {}


def safe_read(path):
    """티켓 파일은 다른 에이전트가 수시로 옮긴다. 읽기 실패는 그 파일만 건너뛴다.

    한 번 도는 동안 같은 파일을 여러 단계가 다시 읽어 NAS 기다림이 쌓였다.
    같은 실행 안에서는 한 번 읽은 내용을 다시 쓰고, 우리가 쓰거나 옮기면
    그 자리만 비운다. 다음 실행은 새 과정이라 다시 읽는다.
    """
    key = str(path)
    if key in _READ_CACHE:
        return _READ_CACHE[key]
    try:
        txt = path.read_text(encoding="utf-8", errors="ignore")
    except (OSError, UnicodeError):
        return None
    _READ_CACHE[key] = txt
    return txt


def safe_write(path, text):
    try:
        path.write_text(text, encoding="utf-8")
        _READ_CACHE[str(path)] = text
        return True
    except OSError:
        _READ_CACHE.pop(str(path), None)
        return False




def _store_sync_path(path):
    """파일을 옮긴 뒤 저장소에도 같은 상태를 적는다(2026-12-13 피클4).
    이 감독관도 파일을 직접 옮겨서 md 와 저장소가 어긋나 있었다."""
    try:
        import sys as _s
        _s.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
        import queue_board as _qb
        p = pathlib.Path(path)
        # 261214-95: 아카이브·취소로 옮긴 사본(.bak)까지 상태를 추측해 '대기'로
        # 기록하려다, 이미 완료인 티켓을 대기로 되돌리려는 실패가 반복됐다
        # (261213-15: 'not allowed: 완료 -> 대기'). 상태 폴더 안의 실제 티켓만 맞춘다.
        if p.suffix.lower() != ".md" or ".bak" in p.name:
            return
        _state_dirs = {WAIT: "대기", DOING: "진행중", HOLD: "보류", DONE: "완료"}
        if p.parent in _state_dirs:
            state = _state_dirs[p.parent]
        elif p.parent.parent in _state_dirs:      # 진행중/<담당자>/티켓.md
            state = _state_dirs[p.parent.parent]
        else:
            return
        tid = None
        try:
            meta, _ = _qb.parse(pathlib.Path(path))
            tid = meta.get("id")
        except Exception:
            tid = None
        if not tid:
            m = re.search(r"(\d{6}-\d+)", pathlib.Path(path).name)
            tid = m.group(1) if m else None
        if tid:
            _qb._store_sync(tid, state, "factory_supervisor", "감독관 자동 이동")
    except Exception:
        pass


def safe_move(src_path, dst_path):
    try:
        shutil.move(str(src_path), str(dst_path))
        _READ_CACHE.pop(str(src_path), None)
        _READ_CACHE.pop(str(dst_path), None)
        _store_sync_path(dst_path)
        return True
    except (OSError, shutil.Error):
        return False


def push_ntfy(title, msg):
    try:
        req = urllib.request.Request(
            "http://127.0.0.1:8093/jiwoo-alert",
            data=msg.encode("utf-8"),
            headers={"Title": title.encode("utf-8")},
            method="POST"
        )
        urllib.request.urlopen(req, timeout=2).read()
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)





def run_queue_renotify():
    """다시 알림을 감독관 안에서 돌린다(261213-87). 10분에 한 번만."""
    stamp = pathlib.Path("/tmp/supervisor_renotify.ts")
    now = time.time()
    try:
        if stamp.exists() and (now - stamp.stat().st_mtime) < 600:
            return
        stamp.write_text(str(now))
    except OSError:
        pass
    try:
        r = subprocess.run(
            ["/usr/bin/python3", "/home/fred9303/.hermes/scripts/queue_renotify.py",
             "--max-send", "2", "--max-flip", "1"],
            capture_output=True, text=True, timeout=150)
        out = (r.stdout or "").strip().replace("\n", " ")[:150]
        actions.append("renotify:" + (out or "run"))
    except Exception as exc:
        actions.append("renotify_err:" + str(exc)[:60])


def needs_5min_review():
    """막힌 일·가짜 완료·결정 필요 신호가 있는지 본다(261213-87)."""
    now = time.time()
    sig = []
    for f in WAIT.glob("*.md"):
        t = safe_read(f)
        if t and re.search(r'(?m)^stall_count:\s*[1-9]', t):
            sig.append("stall:" + f.name[:28])
    for f in DOING.rglob("*.md"):
        t = safe_read(f)
        if not t or re.search(r'(?m)^long_running:\s*true\s*$', t):
            continue
        try:
            if now - f.stat().st_mtime > 21600:
                sig.append("stuck2h:" + f.name[:28])
        except OSError:
            pass
    for f in HOLD.rglob("*.md"):
        t = safe_read(f)
        if t and re.search(r'(?m)^fail_reason:.*(가짜|fake|미완|검증 실패)', t):
            sig.append("fake_done:" + f.name[:28])
    return sig


def run_5min_review_if_needed():
    """필요할 때만 5분 조율 확인(coordinator_watch)을 돌린다. 30분 쿨다운.

    쉬는 시간에는 어차피 돌리지 않으므로, 신호를 찾느라 작업판을
    전부 훑지 않는다. 결과는 같고 NAS 기다림만 준다.
    """
    stamp = pathlib.Path("/tmp/supervisor_5min_review.ts")
    now = time.time()
    try:
        if stamp.exists() and (now - stamp.stat().st_mtime) < 1800:
            return
    except OSError:
        pass
    sig = needs_5min_review()
    if not sig:
        return
    try:
        stamp.write_text(str(now))
    except OSError:
        pass
    try:
        subprocess.run(
            ["/home/fred9303/.hermes/hermes-agent/.venv/bin/python",
             "/home/fred9303/.hermes/scripts/coordinator_watch.py"],
            capture_output=True, text=True, timeout=120)
        actions.append("5min_review:" + ",".join(sig[:3]))
    except Exception as exc:
        actions.append("5min_review_err:" + str(exc)[:60])


def _fm_set(txt, key, val):
    line = '%s: "%s"' % (key, val)
    if re.search(r'(?m)^%s:' % re.escape(key), txt):
        return re.sub(r'(?m)^%s:.*$' % re.escape(key), line, txt, count=1)
    if txt.startswith('---\n'):
        return txt.replace('---\n', '---\n' + line + '\n', 1)
    # 2026-12-20 공장점검: frontmatter 없는 문서(제안함 원문 등)에 키를 그냥 앞에 붙이면 블록 밖에
    # 느슨한 키가 남고, 나중에 큐가 블록을 위에 씌우면 그 키가 블록 '뒤'로 밀려 parse 가
    # id/status/title 을 못 읽는다(대시보드 빈 행). 블록을 새로 만들어 그 안에 넣는다.
    return '---\n' + line + '\n---\n' + txt

def _mark_released(txt, prev, minutes=30):
    """261213-1046: 대기로 돌릴 때 이전 담당과 다시 시작 시각을 자동으로 남긴다.

    표시가 없으면 감독관이 1분 만에 같은 사람에게 다시 넘기는 고리가 생겼다.
    released_from 은 그 사람에게 다시 예약하지 않게 하고, resume_after 는
    30분 동안 아무에게도 넘기지 않게 한다. 총괄팀이 더 빨리 풀려면
    resume_after 를 지우거나 handoff 로 직접 넘기면 된다.
    """
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    txt = _fm_set(txt, 'owner', 'any')
    txt = _fm_set(txt, 'status', '대기')
    txt = _fm_set(txt, 'claimed_by', '')
    if prev and prev not in ('any', '대기', '진행중'):
        txt = _fm_set(txt, 'released_from', prev)
    txt = _fm_set(txt, 'released_at', now.isoformat(timespec='seconds'))
    txt = _fm_set(txt, 'resume_after', (now + datetime.timedelta(minutes=minutes)).strftime('%Y-%m-%d %H:%M'))
    return txt

def release_stale_wait_reservations():
    # 261218-10148: owner가 지정된 티켓은 그 담당자만 선점/배정 가능해야 하므로 15분 경과로 owner=any 해제하지 않는다.
    return

def ensure_one_reserved_per_worker():
    # SHARED_POOL_MODE (2026-12-14): 사전 예약(owner 찜하기) 폐지 — 깨어난 일꾼이 공용(any)에서 직접 집는다.
    return



def check_2h_stall_alert():
    # ALERT_2H_STALL: notify ntfy once per 2h if wait > 0 and zero completions in last 2h
    import urllib.request as _ur, time as _t, pathlib as _pl, sqlite3 as _sq
    now = _t.time()
    _qdb = _pl.Path.home() / ".hermes/state/queue.db"
    wait_n = 0
    if _qdb.exists():
        try:
            with _sq.connect(f"file:{_qdb}?mode=ro", uri=True, timeout=10) as _c:
                wait_n = int(_c.execute("SELECT COUNT(*) FROM tickets WHERE status='대기'").fetchone()[0])
        except Exception:
            wait_n = 0
    if wait_n == 0:
        return
    recent_done = any((now - f.stat().st_mtime) <= 21600 for f in (BACKLOG / "완료").rglob("*.md"))
    if recent_done:
        return
    flag = _pl.Path("/tmp/supervisor_2h_stall.ts")
    if flag.exists() and (now - flag.stat().st_mtime) < 21600:
        return
    flag.write_text(str(now))
    try:
        req = _ur.Request(
            "http://127.0.0.1:8093/jiwoo-alert",
            data=f"[24시간 감시] 대기 일감 {wait_n}건이 있는데 최근 2시간 완료 0건입니다. 에이전트 한도/상태 확인이 필요해요.".encode("utf-8"),
            headers={"Title": "N100 24시간 작업 정체 알림", "Tags": "warning"},
            method="POST"
        )
        _ur.urlopen(req, timeout=5).read()
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


# ── 상태 기반 보류 판정 (2026-12-14, 지우님 "상태기반이 좋지 않아?")
# 보류를 시간으로 풀지 않고 '원인이 사라졌는지'로 푼다.
_TEAM_NAMES = ("총괄팀", "실행팀", "지원팀", "조율팀", "개발팀", "기동팀", "any", "없음", "")
_FILE_RE = re.compile(r"[\w\-]+\.(?:html|py|js|json|css|vue|ts|tsx|md)\b")


def _hold_conditions(txt):
    """보류 티켓 본문에서 상태 조건을 읽는다. 없으면 빈 dict."""
    out = {"human": False, "deps": [], "files": []}
    m = re.search(r'(?m)^wait_human:\s*"?([^"\n]*)"?\s*$', txt or "")
    if m and m.group(1).strip().lower() in ("yes", "true", "1", "y"):
        out["human"] = True
    m = re.search(r'(?m)^decision_owner:\s*"?([^"\n]*)"?\s*$', txt or "")
    if m:
        base = m.group(1).split("(")[0].strip()
        if base and base not in _TEAM_NAMES:
            out["human"] = True          # 사람이 결정할 건 → 자동 재개 금지
    _clean = lambda v: [x.strip().strip('[]"\'') for x in re.split(r"[,\s]+", v) if x.strip().strip('[]"\'')]
    m = re.search(r'(?m)^depends_on:\s*"?([^"\n]*)"?\s*$', txt or "")
    if m:
        out["deps"] = _clean(m.group(1))
    m = re.search(r'(?m)^wait_file:\s*"?([^"\n]*)"?\s*$', txt or "")
    if m:
        out["files"] = [x.lower() for x in _clean(m.group(1))]
    else:
        # 칸이 없으면 사유 문장에서 '음악앱 파일 점유' 같은 것을 읽어 보정한다.
        m = re.search(r'(?m)^blocked_reason:\s*"?(.+?)"?\s*$', txt or "")
        if m:
            reason = m.group(1)
            if ("한 파일 한 명" in reason) or ("잡고 있" in reason) or ("점유" in reason):
                out["files"] = sorted({x.lower() for x in _FILE_RE.findall(reason)})
    return out


def _prep_gate_block(txt):
    """261217-11: 준비 게이트(ready=false·gate_reason 등)를 동적 배정 길에서도 본다.

    queue_board._claim_gate_block / queue_ops._prep_gate_block 과 같은 규칙이다.
    빈 문자열이면 통과. 감독관 동적 배정은 이 검사를 건너뛰어 ready=false 티켓
    (261215-202)을 2026-12-17 03:51 에 진행중/pickle_4 로 넘겼다.
    """
    head = txt or ""
    m = re.match(r"(?s)^---\n(.*?)\n---", head)
    if not m:
        return ""
    meta = {}
    for line in m.group(1).splitlines():
        mm = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if mm:
            meta[mm.group(1)] = mm.group(2).strip().strip('"').strip("'")
    # 2026-12-22 사용자 지시: 준비 표시만으로 막지 않는다. 본질 가드만 남긴다.
    # 2026-12-22: 부모·총괄이라는 이유만으로 빼지 않는다.
    for key, label in (("gate_reason", "게이트 미해제"), ("blocked_reason", "파일 잠금/차단"),
                       ("hold_reason", "보류"), ("hq_hold", "보류(hq_hold)")):
        _gv = str(meta.get(key) or "").strip()
        if not _gv:
            continue
        # 261219-111: gate_reason '파일 잠금 중: X' 가 지금은 거짓이면(아무도 X 안 잡음) 막지 않는다.
        if key == "gate_reason" and _gv.startswith("파일 잠금 중"):
            try:
                import queue_gate_helpers as _qgh
                if _qgh.file_gate_is_stale(_gv, __import__("pathlib").Path("/home/fred9303/.hermes/local_queue/백로그_큐")):
                    continue
            except Exception:
                pass
        if key == "blocked_reason" and _gv.startswith("동일 파일 충돌"):
            try:
                import queue_gate_helpers as _qgh
                if _qgh.conflict_block_is_stale(_gv, __import__("pathlib").Path("/home/fred9303/.hermes/local_queue/백로그_큐")):
                    continue
            except Exception:
                pass
        _ess = ("결재","승인 전","실행 금지","선점 금지","삭제","결제","열쇠","보안","새 기능","디자인 변경","사용자 결정","지우님 결정","사람 결정","파일 충돌","동일 파일","점유","파일 잠금","시험 후","시험 뒤")
        if not any(k in _gv for k in _ess):
            continue
        return "%s: %s" % (label, _gv[:120])
    _do = str(meta.get("decision_owner") or "").strip()
    if _do and any(k in _do for k in ("사용자","지우","결재")):
        return "결정 대기(decision_owner: %s)" % _do
    if str(meta.get("blocked_by") or "").strip():
        return "차단됨(blocked_by): %s" % meta.get("blocked_by")
    # 261217-12: 대기 폴더에 잘못 들어와도 머리에 status: 보류 면 배정·이동 금지.
    # 261217-12: resume_after 가 아직 안 지난 티켓은 넘기지 않는다(공용 문지기로 합침).
    try:
        if _resume_blocked(txt or ""):
            return "재개일 전(resume_after: %s)" % str(meta.get("resume_after") or "").strip()
    except Exception:
        pass
    return ""


def _hold_state_ready(txt, done_ids_set=None, active_files=None):
    """(풀 준비됐나, 왜) — 시간이 아니라 상태로 판정한다."""
    c = _hold_conditions(txt)
    if c["human"]:
        return False, "사람 결정 대기"
    if c["deps"]:
        done = done_ids_set
        if done is None:
            done = globals().get("done_ids")
        if done is None:
            # 261214-95: 이 함수는 done_ids 가 만들어지기 전(4-1 단계)에도 불린다.
            # 그때 NameError 로 보류 재개 전체가 매 회차 죽었다.
            done = set()
            try:
                for _f in DONE.rglob("*.md"):
                    _m = re.match(_TID_FILE_RE, _f.name)
                    if _m:
                        done.add(_m.group(1))
            except Exception:
                pass
        left = [d for d in c["deps"] if d not in done]
        if left:
            return False, "선행 미완료: " + ",".join(left[:3])
        return True, "선행 완료"
    if c["files"]:
        busy = active_files if active_files is not None else _active_conflict_targets()
        left = [f for f in c["files"] if f in busy]
        if left:
            return False, "파일 점유: " + ",".join(left[:3])
        # [261216-230] state_reservation: 5조건 상태 승인 검증
        try:
            import state_reservation as _sr
            _chk = _sr.check_approval(True, True, True, True, True)
            if not _chk.get("approved"):
                return False, "상태승인 미충족: " + ",".join(_chk.get("reasons") or [])
        except Exception:
            pass
        return True, "파일 비었음"
    return False, "상태 조건 없음"


def promote_state_ready_holds():
    """보류 → 대기 로, '원인이 사라진' 것만 옮긴다. 조건 없는 건 건드리지 않는다."""
    import datetime as _dt, re as _re, shutil as _sh
    now = _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=9)))
    try:
        active = _active_conflict_targets()
    except Exception:
        active = set()
    moved, escalated = [], []
    for f in (BACKLOG / "보류").rglob("*.md"):
        if ".bak" in f.name:
            continue
        try:
            t = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        if ("통합으로 보류" in t) or _re.search(r"(?m)^escalated_reason:", t):
            continue
        ready, why = _hold_state_ready(t, active_files=active)
        if ready:
            t2 = _re.sub(r"(?m)^status:.*$", 'status: "대기"', t, count=1)
            t2 = _re.sub(r"(?m)^claimed_by:.*$", 'claimed_by: ""', t2, count=1)
            t2 = _re.sub(r"(?m)^claimed_at:.*$", 'claimed_at: ""', t2, count=1)
            # 261217-GB13: 복귀한 티켓이 준비 게이트(ready=false·blocked_reason·decision_owner)에
            # 걸려 배정되지 않던 문제. 사람 결정 건은 위 _hold_state_ready 가 거르므로 안전하다.
            t2 = _fm_set(t2, "ready", "true")
            t2 = _re.sub(r"(?m)^blocked_reason:.*$", 'blocked_reason: ""', t2, count=1)
            t2 = _re.sub(r"(?m)^decision_owner:.*$", 'decision_owner: ""', t2, count=1)
            # 261217-GB13: 상태 조건(depends_on)이 이미 충족됐는데 resume_after 날짜(예 12-24)가
            # 남아 있으면 대기로 와도 _resume_blocked 에 막혀 배정되지 않는다. 함께 비운다.
            t2 = _re.sub(r"(?m)^resume_after:.*$", 'resume_after: ""', t2, count=1)
            t2 += "\n> 상태 조건 충족(%s) — 보류/에서 대기/로 복귀(상태기반)\n" % why
            (BACKLOG / "대기" / f.name).write_text(t2, encoding="utf-8")
            f.unlink()
            moved.append(f.name[:30])
            continue
        # 조건을 못 읽는 건: resume_after 가 지나면 '한 번만' 사람에게 올린다.
        if why == "상태 조건 없음":
            m = _re.search(r'(?m)^resume_after:\s*"?([^"\s]+)"?', t)
            if not m:
                continue
            raw = m.group(1).strip()
            try:
                _date_only = bool(_re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw))
                dt = _dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
                if dt.tzinfo is None:
                    dt = dt.replace(tzinfo=_dt.timezone(_dt.timedelta(hours=9)))
                if _date_only:
                    dt = dt + _dt.timedelta(days=1)
            except Exception:
                continue
            if now < dt or _re.search(r"(?m)^escalated_at:", t):
                continue
            t2 = t + ("\n> 에스컬레이션 %s — 상태 조건을 읽지 못한 채 재개 날짜가 지났습니다. "
                      "총괄팀이 원인을 적어 주세요(자동 복귀 안 함).\n"
                      % now.strftime("%Y-%m-%dT%H:%M"))
            t2 = _re.sub(r"(?m)^---\n", '---\nescalated_at: "%s"\n' % now.strftime("%Y-%m-%dT%H:%M:%S"), t2, count=1)
            f.write_text(t2, encoding="utf-8")
            escalated.append(f.name[:30])
    if moved:
        actions.append("state_resume:" + ",".join(moved[:4]))
    if escalated:
        actions.append("state_escalate:" + ",".join(escalated[:4]))
        try:
            send_event("blocked", "보류 %d건이 상태 조건 없이 재개일만 지났습니다 — 원인을 적어 주세요" % len(escalated))
        except Exception:
            pass
    return moved, escalated


def resume_expired_holds():
    if len(list(WAIT.glob('*.md'))) >= 45:  # 2026-12-20 muse_3 흐름상한: 대기 많으면 보류 복귀 중단
        return
    # 2026-12-14: 시간 기반 → 상태 기반. 원인이 사라진 보류만 먼저 풀고,
    # 조건을 못 읽는 건은 에스컬레이션만 한다(자동 복귀 금지).
    try:
        _moved, _esc = promote_state_ready_holds()
        if _moved or _esc:
            return
    except Exception as _e:
        actions.append("state_resume_error:" + str(_e)[:40])
    return _resume_expired_legacy()


def _resume_expired_legacy():
    # RESUME_AFTER_AUTO: move 보류/*.md back to 대기/ once resume_after timestamp passes
    import datetime as _dt, re as _re, shutil as _sh
    now = _dt.datetime.now(_dt.timezone(_dt.timedelta(hours=9)))
    for f in (BACKLOG / "보류").rglob("*.md"):
        try:
            t = f.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        # 261214: _fm_set 은 값을 큰따옴표로 감싸 쓴다. 예전 정규식은 앞 따옴표까지
        # 잡아 fromisoformat 이 매번 ValueError 로 조용히 넘어갔다 -> resume_after 가
        # 지나도 영영 대기로 돌아오지 않았다. 따옴표·공백을 걷어내고, 날짜만 있는 값도 받는다.
        m = _re.search(r"(?m)^resume_after:\s*(\S+)", t)
        if not m:
            continue
        raw = m.group(1).strip().strip('"').strip("'").strip()
        if not raw:
            continue
        try:
            # ① 날짜만 적힌 값(YYYY-MM-DD)은 그날 00:00 이 아니라 '그날 끝'에 풀린다.
            #    예전엔 00:00 으로 잡혀 12-15 로 적어 둔 건이 15일 아침에 이미 풀려 있었다.
            _date_only = bool(_re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw))
            dt = _dt.datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=_dt.timezone(_dt.timedelta(hours=9)))
            if _date_only:
                dt = dt + _dt.timedelta(days=1)
            if now >= dt:
                if ("통합으로 보류" in t) or re.search(r"(?m)^escalated_reason:", t):
                    continue  # 조율로 합쳐졌거나 격리된 건 자동 재개하지 않는다
                # ② 결정할 사람이 사람이면 시간이 지나도 자동 재개하지 않는다.
                _cond = _hold_conditions(t)
                if _cond["human"] or _cond["deps"] or _cond["files"]:
                    continue  # 상태 조건이 있는 건은 상태 판정이 맡는다(여기서 시간으로 풀지 않는다)
                if re.search(r"(?m)^escalated_at:", t):
                    continue  # 원인을 못 읽어 사람에게 올린 건 — 원인을 적기 전엔 시간으로 풀지 않는다
                _dec_norm = _norm_decider(_fm_get(t, "decision_owner"))
                if _dec_norm and _dec_norm not in ("총괄팀", "실행팀", "지원팀", "조율팀",
                                                   "개발팀", "기동팀", "any", "없음"):
                    continue
                t2 = _re.sub(r"(?m)^status:.*$", 'status: "대기"', t, count=1)
                if not re.search(r"(?m)^status:", t2.split("---\n", 2)[1] if t2.startswith("---") else t2):
                    t2 = t2.replace("---\n", '---\nstatus: "대기"\n', 1)
                t2 = _re.sub(r"(?m)^claimed_by:.*$", 'claimed_by: ""', t2, count=1)
                t2 = _re.sub(r"(?m)^claimed_at:.*$", 'claimed_at: ""', t2, count=1)
                t2 += f"\n> resume_after {raw} 도달 — 보류/에서 대기/로 자동 복귀(261214)\n"
                (BACKLOG / "대기" / f.name).write_text(t2, encoding="utf-8")
                f.unlink()
                actions.append(f"resumed:{f.name[:24]}")
        except Exception:
            pass

_STALE_DOING_SEC = 30 * 60
# 2026-12-14 지우님: "조건때문에 일이 비정상적으로 시작하지 못하고 종료되지 못하게 해줘"
# 30분 조용하다고 작업 중 티켓을 빼앗지 않는다. 3시간으로 늘리고,
# 일꾼 상태가 working 이면 아예 건드리지 않는다.
# 261216-69 지우님 3단 규칙: 60분=쪽지(stale_ticket_nudge), 120분=회수.
_RECLAIM_MIN_SEC = 120 * 60
_RECLAIM_MAX_WAIT = int(os.environ.get("QUEUE_RECLAIM_MAX_WAIT_SEC", "900"))  # 261221-BETTER1C: 묻고 15분 넘으면 working 이어도 회수(묻고 20분 안에 대기 복귀)   # 120분 보유 시 회수(2026-12-16, 261216-69)
_EVENTS_LOG = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")


# 2026-12-14: 옛 팀 이름을 정본 이름으로 옮긴다(decision_owner 정리용).
_TEAM_RENAME = {"조율팀": "총괄팀", "개발팀": "실행팀", "기동팀": "실행팀"}


def _norm_decider(v):
    s0 = (v or "").strip()
    base = s0.split("(")[0].strip()
    return _TEAM_RENAME.get(base, s0)


def _fm_get(txt, key):
    m = re.search(r'(?m)^%s:\s*"?([^"\n]*)"?\s*$' % re.escape(key), txt or "")
    return m.group(1).strip() if m else ""


def _worker_progress_events():
    """팀 기록 끝부분에서 담당자가 직접 남긴 진행 기록만 모은다.

    감독관·조율 알림은 진행 기록이 아니므로, 기록을 남긴 사람이
    그 티켓 담당자와 같을 때만 아래에서 인정한다.
    """
    out = []
    try:
        with open(_EVENTS_LOG, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - 256 * 1024))
            lines = fh.read().decode("utf-8", "replace").splitlines()
    except OSError:
        return out
    for line in lines:
        try:
            ev = json.loads(line)
        except Exception:
            continue
        if str(ev.get("status") or "").lower() not in ("doing", "running", "claim"):
            continue
        try:
            ts = datetime.datetime.fromisoformat(
                str(ev.get("ts") or "").replace("Z", "+00:00")).timestamp()
        except ValueError:
            continue
        out.append((str(ev.get("source") or ""), str(ev.get("task") or ""), ts))
    return out


def _qgh_reclaim_decision(txt, last, ttl, now):
    """261217-65: 회수 판정은 queue_gate_helpers.reclaim_decision 한 곳에 맡긴다."""
    import sys as _s, os as _o
    _s.path.insert(0, _o.path.dirname(_o.path.abspath(__file__)))
    try:
        import queue_gate_helpers as _q
        return _q.reclaim_decision(txt, last, ttl, now)
    except Exception:
        return ("alive", last + ttl, 0.0)



_ART_WALK_SKIP = ("__pycache__", ".git", "node_modules", "backups")


def _artifact_activity(txt, tid=""):
    """티켓이 선언한 대상 파일(files:·target_file:)·증거 폴더의 최근 수정 시각.

    261222: 회수 판정이 티켓 한 장의 mtime 만 보면, 대상 코드를 오래 고치는
    중인 일꾼이 '무기록'으로 회수된다(queue_board·ticket_wake 와 같은 규칙).
    상대 이름(20-calendar.js 등)은 대시보드 트리에서 이름으로 찾는다.
    """
    latest = 0.0
    parts = []
    for k in ("files", "target_file", "target_files"):
        v = _fm_get(txt, k)
        if v:
            parts.append(v)
    raw = ",".join(parts).replace(";", ",")
    names = [x.strip().strip('"\'') for x in raw.split(",") if x.strip()]
    bases = (pathlib.Path("/home/fred9303/.hermes/scripts"),
             pathlib.Path("/home/fred9303/.hermes/services/runtime/dashboard"))
    for name in names[:8]:
        p = pathlib.Path(name)
        cands = [p] if p.is_absolute() else [b / name for b in bases]
        found = False
        for c in cands:
            try:
                if c.is_file():
                    found = True
                    latest = max(latest, c.stat().st_mtime)
            except OSError:
                pass
        if not found and not p.is_absolute() and "/" not in name:
            try:
                for r, d, fs in os.walk(bases[1]):
                    d[:] = [x for x in d if x not in _ART_WALK_SKIP]
                    if name in fs:
                        try:
                            latest = max(latest, (pathlib.Path(r) / name).stat().st_mtime)
                        except OSError:
                            pass
            except OSError:
                pass
    if tid:
        try:
            ev = BACKLOG / "\uc99d\uac70" / str(tid)
        except Exception:
            ev = None
        try:
            if ev is not None and ev.is_dir():
                latest = max(latest, ev.stat().st_mtime)
                n = 0
                for q in ev.rglob("*"):
                    n += 1
                    if n > 60:
                        break
                    if q.is_file():
                        latest = max(latest, q.stat().st_mtime)
        except OSError:
            pass
    return latest

def reclaim_stale_doing(base=None, now=None, notify=True):
    """진행 기록이 30분 넘게 끊긴 일을 대기로 돌린다(2026-12-14).

    예전에는 이 함수가 만들어져만 있고 감독관이 부르지 않아, 기록이
    끊긴 일이 진행중에 그대로 남았다. 기준도 옛 15분이었다.
    - 마지막 기록은 티켓 파일 수정 시각과 담당자가 직접 남긴 진행
      기록 중 더 늦은 쪽으로 본다. 기록이 있으면 파일 시각만으로
      회수하지 않는다.
    - 대기로 돌릴 때 주인을 비워 다른 사람이 바로 가져갈 수 있게
      하고, 이전 담당은 released_from 표시로 한동안 다시 받지
      못한다(_banned_workers 가 60분 동안 막는다).
    - 같은 일이 세 번째로 끊기면 대기로 되돌리지 않고 보류로
      격리해 총괄팀이 나눌지 정하게 한다. 선행 일이 막혀 있다고
      적힌 티켓은 횟수를 올리지 않는다.
    - 오래 걸리는 일이라고 표시된 티켓은 건드리지 않는다.
    """
    base = pathlib.Path(base) if base else BACKLOG
    now = time.time() if now is None else now
    doing = base / "진행중"
    if not doing.is_dir():
        return []
    progress = _worker_progress_events() if base == BACKLOG else []
    moved = []
    for f in sorted(doing.rglob("*.md")):
        if f.name.startswith("."):
            continue
        try:
            txt = f.read_text(encoding="utf-8", errors="ignore")
            if re.search(r'(?mi)^(long_running|long_task|no_reap):\s*"?true', txt):
                continue
            if (_fm_get(txt, "work_done_at") or "").strip():
                continue
            prev = (_fm_get(txt, "claimed_by") or _fm_get(txt, "owner")
                    or (f.parent.name if f.parent != doing else ""))
            if prev in ("any", "대기", "진행중"):
                prev = f.parent.name if f.parent != doing else ""
            last = f.stat().st_mtime
            tid = _fm_get(txt, "id")
            if not tid:
                m_id = re.search(r"(\d{6}-\d+)", f.name)
                tid = m_id.group(1) if m_id else ""
            if prev and tid:
                for src_who, task, ts in progress:
                    if src_who == prev and tid in task:
                        last = max(last, ts)
            # 261214-94: 파일을 옮기면 수정 시각(mtime)이 옛 값 그대로 남는다.
            # 그래서 배정 2분 만에 '30분 넘게 끊겼다'로 오판했다. claimed_at 을 함께 본다.
            _ca = _fm_get(txt, "claimed_at") or ""
            if _ca:
                try:
                    _cad = datetime.datetime.fromisoformat(_ca.replace("Z", "+00:00"))
                    if _cad.tzinfo is None:
                        _cad = _cad.replace(tzinfo=datetime.timezone(datetime.timedelta(hours=9)))
                    last = max(last, _cad.timestamp())
                except ValueError:
                    pass
            # 261214-94: 배정 30분 안에는 옛 끊김 횟수만으로 격리하지 않는다.
            _assigned_recently = False
            _as = _fm_get(txt, "assigned_at") or ""
            if _as:
                try:
                    _asd = datetime.datetime.fromisoformat(_as.replace("Z", "+00:00"))
                    if _asd.tzinfo is None:
                        _asd = _asd.replace(tzinfo=datetime.timezone(datetime.timedelta(hours=9)))
                    _assigned_recently = (now - _asd.timestamp()) < 30 * 60
                except ValueError:
                    pass
            # 261222 kr4: 대상 코드(files:/target_file:) 수정 시각도 진행 기록으로 센다.
            try:
                _art = _artifact_activity(txt, tid)
            except Exception:
                _art = 0.0
            _txt_dec = txt
            if _art > last:
                last = _art
                try:
                    _nl = datetime.datetime.fromtimestamp(
                        last + max(_STALE_DOING_SEC, _RECLAIM_MIN_SEC),
                        datetime.timezone(datetime.timedelta(hours=9))).isoformat(timespec="seconds")
                    _txt_dec = _fm_set(txt, "lease_until", _nl)
                except Exception:
                    _txt_dec = txt
            _state, _expires_f, _asked_cur = _qgh_reclaim_decision(
                _txt_dec, last, max(_STALE_DOING_SEC, _RECLAIM_MIN_SEC), now)
            if _state == "alive":
                continue
            # 일꾼이 아직 working 이면 회수하지 않는다(조용함은 긴 도구 호출일 수 있다)
            # 261221-BETTER1C: 이 가드가 '묻기'까지 막으면 reclaim_asked_at 이 안 찍혀 회수가
            # 영구 지연됐다(261220-2345·GITBAP1 25.4분). 묻기는 working 이어도 보내 시계를
            # 시작하고, 유예 뒤 _RECLAIM_MAX_WAIT(20분)까지 기다린 뒤엔 working 이어도 회수한다.
            _w_busy = False
            _st = os.path.expanduser('~/.hermes/worker_status/%s.json' % (prev or ''))
            try:
                import json as _j
                _sd = _j.load(open(_st, encoding='utf-8'))
                if str(_sd.get('status') or '').lower() in ('working', 'busy'):
                    _w_busy = True
            except Exception as _io_exc:
                print(f"[io_warn] {_io_exc}", file=sys.stderr)
            if _w_busy and _state == "reclaim" and (now - _asked_cur) < _RECLAIM_MAX_WAIT:
                continue
            # 2026-12-17 (사용자 지시): 뺏기 전에 먼저 묻는다 — "아직 하고 있어요?"
            # 261217-65: 유예·물음 판정은 _qgh_reclaim_decision 계산값을 쓴다.
            _asked = _asked_cur
            if _asked == 0.0:
                _now_iso = datetime.datetime.fromtimestamp(
                    now, datetime.timezone(datetime.timedelta(hours=9))).isoformat(timespec="seconds")
                # 2026-12-17 08:55 제안 132: 확인 표시를 쓰면서 mtime 이 바뀌면 다음 회차에
                # last > asked 로 리셋되어 유예가 무력화된다 → 쓰기 전 mtime 을 되돌린다.
                _ask_mt = f.stat().st_mtime
                f.write_text(_fm_set(txt, "reclaim_asked_at", _now_iso), encoding="utf-8")
                try:
                    os.utime(f, (time.time(), _ask_mt))
                except Exception:
                    pass
                _READ_CACHE.pop(str(f), None)
                if notify and base == BACKLOG:
                    # 261224-5YR-TOKEN-WASTE1: 확인 핑은 담당 한 명에게만(전체 20명 방송 -> 1명).
                    post_event(prev or "all", "아직 하고 있어요? — " + f.name,
                               "%s 일의 진행 기록이 오래 끊겨 확인을 보냅니다. 10분 안에 진행 기록(touch)을 남기면 그대로 이어서 하세요. 답이 없으면 대기로 돌립니다." % f.name)
                continue
            if now - _asked < 600:
                continue
            blocked = _fm_get(txt, "blocked_reason")
            try:
                returns = int(_fm_get(txt, "return_count") or 0)
            except ValueError:
                returns = 0
            if not blocked:
                returns += 1
            try:
                stalls = int(_fm_get(txt, "stall_count") or 0) + 1
            except ValueError:
                stalls = 1
            def _set_num(t, key, val):
                # stall_count 는 따옴표 없이 적어야 기존 멈춤 신호가 읽는다.
                if re.search(r"(?m)^%s:" % key, t):
                    return re.sub(r"(?m)^%s:.*$" % key, "%s: %s" % (key, val), t, count=1)
                return t.replace("---\n", "---\n%s: %s\n" % (key, val), 1)
            now_dt = datetime.datetime.now(
                datetime.timezone(datetime.timedelta(hours=9)))
            now_iso = now_dt.isoformat(timespec="seconds")
            if returns >= 3 and _assigned_recently:
                # 261214-94: 방금 배정된 일은 옛 횟수로 격리하지 않고 대기로 돌려 다시 맡긴다.
                returns = 0
            if returns >= 999:
                # 2026-12-22 보류 폐지: 격리해도 보류/가 아니라 대기/ ready=false+blocked_reason
                dst = base / "대기" / f.name
                if dst.exists():
                    continue
                txt2 = _fm_set(txt, "status", "대기")
                txt2 = _fm_set(txt2, "ready", "false")
                txt2 = _fm_set(txt2, "reclaim_asked_at", "")
                txt2 = _fm_set(txt2, "claimed_by", "")
                txt2 = _fm_set(txt2, "claimed_at", "")
                if prev:
                    txt2 = _fm_set(txt2, "released_from", prev)
                    txt2 = _fm_set(txt2, "reaped_from", prev)
                txt2 = _fm_set(txt2, "released_at", now_iso)
                txt2 = _fm_set(txt2, "returned_at", now_iso)
                txt2 = _set_num(txt2, "return_count", returns)
                txt2 = _set_num(txt2, "stall_count", stalls)
                reason = blocked or "진행 기록이 30분 넘게 끊긴 일이 세 번 쌓여 일을 나눌지 결정 필요"
                resume = (_hold.default_resume() if _hold is not None
                          else (now_dt.date() + datetime.timedelta(days=1)).isoformat())
                if _hold is not None:
                    txt2 = _hold.apply_fields(
                        txt2, reason=reason, decision_owner="총괄팀",
                        resume_after=resume)
                else:
                    txt2 = _fm_set(txt2, "blocked_reason", reason)
                    txt2 = _fm_set(txt2, "decision_owner", "총괄팀")
                    txt2 = _fm_set(txt2, "resume_after", resume)
                txt2 = _fm_set(txt2, "escalated_at", now_iso)
                txt2 = _fm_set(txt2, "escalated_reason",
                               "진행 기록 끊김 %d회 — 대기 자동 복귀 중단" % returns)
                try:
                    _mins = int((now - last) / 60)
                    _sil = datetime.datetime.fromtimestamp(last, datetime.timezone(datetime.timedelta(hours=9)))
                    txt2 = _fm_set(txt2, "reclaim_reason", "진행 기록 %d분 끊김이 %d회 누적 (대기 차단 격리)" % (_mins, returns))
                    txt2 = _fm_set(txt2, "silent_since", _sil.isoformat(timespec="seconds"))
                except Exception:
                    pass
                txt2 += "\n> 감독관: 진행 기록이 30분 넘게 끊긴 일이 세 번 쌓여 대기에서 차단(ready=false) 격리했어요. 총괄팀이 나눌지 정해 주세요.\n"
                state = "대기차단"
            else:
                dst = base / "대기" / f.name
                if dst.exists():
                    continue
                # minutes=0: 다른 사람은 바로 가져갈 수 있게 열고,
                # 이전 담당만 released_from 표시로 막는다.
                txt2 = _mark_released(txt, prev, minutes=0)
                if prev:
                    txt2 = _fm_set(txt2, "reaped_from", prev)
                txt2 = _fm_set(txt2, "returned_at", now_iso)
                txt2 = _set_num(txt2, "return_count", returns)
                txt2 = _set_num(txt2, "stall_count", stalls)
                txt2 = _fm_set(txt2, "claimed_at", "")
                try:
                    _mins = int((now - last) / 60)
                    _sil = datetime.datetime.fromtimestamp(last, datetime.timezone(datetime.timedelta(hours=9)))
                    txt2 = _fm_set(txt2, "reclaim_reason", "진행 기록 %d분 끊김 (대기로 복귀)" % _mins)
                    txt2 = _fm_set(txt2, "silent_since", _sil.isoformat(timespec="seconds"))
                except Exception:
                    pass
                txt2 += "\n> 감독관: 진행 기록이 30분 넘게 끊겨 대기로 돌렸어요. 이전 담당에게는 바로 다시 넘기지 않습니다.\n"
                state = "대기"
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(txt2, encoding="utf-8")
            f.unlink()
            _READ_CACHE.pop(str(f), None)
            _READ_CACHE[str(dst)] = txt2
            if base == BACKLOG:
                _store_sync_path(dst)
            actions.append("reclaim_stale:%s->%s" % (f.name[:24], state))
            moved.append((f.name, prev, state))
            if notify and base == BACKLOG:
                if state == "대기":
                    post_event(
                        "all", "기록 끊긴 일 대기로 돌림: " + f.name,
                        "%s 일을 맡았던 분의 진행 기록이 30분 넘게 끊겨 대기로 "
                        "돌렸어요. 이전 담당에게는 바로 다시 넘기지 않고, 다른 "
                        "분이 가져갈 수 있게 열어 뒀습니다." % f.name)
                else:
                    post_event(
                        "all", "기록 끊긴 일 대기 차단 격리: " + f.name,
                        "%s 일은 진행 기록이 30분 넘게 끊긴 일이 세 번 쌓여 "
                        "대기에서 차단(ready=false) 격리했어요. 총괄팀이 일을 나눌지 정해 주세요."
                        % f.name)
        except Exception:
            continue
    return moved

def run_auto_qa():
    # AUTO_QA_GATE: zero-token syntax + HTTP 200 verification
    import subprocess
    errs = []
    for pf in ("/home/fred9303/.hermes/services/runtime/dashboard/server.py", "/home/fred9303/.hermes/services/runtime/dashboard/routes/collab.py"):
        r = subprocess.run(["/home/fred9303/.hermes/hermes-agent/.venv/bin/python", "-m", "py_compile", pf], capture_output=True, text=True, timeout=60)
        if r.returncode != 0:
            errs.append(f"syntax:{pf.split('/')[-1]}")
    try:
        st = urllib.request.urlopen("http://127.0.0.1:8082/", timeout=3).status
        if st != 200:
            errs.append(f"http:{st}")
    except Exception:
        errs.append("http:down")
    if errs:
        msg = "무토큰 QA 실패: " + ", ".join(errs)
        push_ntfy("N100 QA 경고", msg)
        post_event("all", "doing", "무토큰 QA 경고", msg)
    return errs

def post_event(to, task, summary):
    try:
        from notify_dedup import should_send
        _ok, _ = should_send("factory_supervisor", to, task, summary)
        if not _ok:
            return
    except Exception:
        pass
    try:
        req = urllib.request.Request(
            "http://127.0.0.1:8090/events",  # 2026-12-14: 8765는 닿지 않는 주소였다
            data=json.dumps({"source": "coord_duty", "to": to, "task": task, "status": "doing", "summary": summary}).encode(),
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + _hs_read("factory_supervisor")},
            method="POST"
        )
        urllib.request.urlopen(req, timeout=5).read()
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)

# 1. Fix owner typos in 대기/
TYPOS = {"hermes2": "hermes_2", "pickle2": "pickle_2", "keyring2": "keyring_2"}  # 261213-48: queing은 정식 이름이라 제외
for f in WAIT.glob("*.md"):
    txt = safe_read(f)
    if txt is None:
        continue
    m = re.search(r'(?m)^owner:\s*"?([^"\s]+)"?\s*$', txt)
    if m and m.group(1).lower() in TYPOS:
        fixed = TYPOS[m.group(1).lower()]
        txt = re.sub(r'(?m)^owner:\s*"?[^"\s]+"?\s*$', f'owner: "{fixed}"', txt, count=1)
        if not safe_write(f, txt):
            continue
        actions.append(f"typo:{f.name}->{fixed}")

# 2. 한도 소진 티켓은 대기 제자리에서 차단한다(2026-12-22 보류 폐지: 보류/ 이동 금지)
HOLD.mkdir(parents=True, exist_ok=True)  # 옛 보류 읽기 경로용(신규 유입 아님)
for f in list(WAIT.glob("*.md")):
    txt = safe_read(f)
    if txt is None:
        continue
    if re.search(r'(?m)^fail_reason:.*(RESOURCE_EXHAUSTED|Individual quota reached)', txt):
        if re.search(r'(?mi)^ready:\s*"?false', txt) and re.search(r'(?m)^blocked_reason:\s*\S', txt):
            continue  # 이미 대기 차단 상태 — 매 회차 재기록(mtime churn) 방지
        txt = re.sub(r'(?m)^status:.*$', 'status: 대기', txt, count=1)
        txt = _fm_set(txt, "ready", "false")
        if _hold is not None:
            _hv = _hold.values(txt)
            txt = _hold.apply_fields(
                txt,
                reason=_hv["blocked_reason"] or "한도 소진 — 한도가 돌아온 뒤 다시 시작",
                decision_owner=_hv["decision_owner"] or "총괄팀",
                resume_after=_hv["resume_after"] or _hold.default_resume())
        if safe_write(f, txt):
            actions.append(f"auto_block_wait:{f.name}")

# 3. Protect long_running: true tickets in 진행중/
for f in DOING.rglob("*.md"):
    txt = safe_read(f)
    if txt is None:
        continue
    if re.search(r'(?m)^long_running:\s*true\s*$', txt) and re.search(r'(?m)^claimed_at:', txt):
        txt = re.sub(r'(?m)^claimed_at:.*$', f'claimed_at: "{NOW_ISO}"', txt, count=1)
        if not safe_write(f, txt):
            continue
        actions.append(f"keepalive:{f.name}")

# 4. Clean stale .bak* files in 진행중/ (older than 30 min)
ARCHIVE.mkdir(parents=True, exist_ok=True)
now_ts = datetime.datetime.now().timestamp()
for f in DOING.rglob("*.bak*"):
    if f.is_file() and (now_ts - f.stat().st_mtime) > 1800:
        dst = ARCHIVE / f.name
        if not dst.exists() and safe_move(f, dst):
            actions.append(f"clean_bak:{f.name}")

# 4-0. 보류 세 칸 강제(2026-12-14): 손으로 보류/에 옮겼거나 대기에 보류로
#      표시했는데 이유·결정할 사람·다시 시작할 날짜가 빠진 '새' 티켓은
#      대기로 되돌린다. 강제 시작 전에 이미 보류였던 옛 티켓은 건드리지 않는다.
try:
    if _hold is not None:
        _returned = _hold.audit_and_return(
            BASE, pathlib.Path.home() / ".hermes/state/hold_three_seen.json")
        for _r in _returned:
            actions.append("hold_three_return:%s" % _r["file"][:24])
            post_event("all", "보류 세 칸 빠짐 반송",
                       "%s 을(를) 보류로 넘기려 했지만 %s이(가) 없어 대기로 "
                       "되돌렸습니다. 세 칸을 채워 다시 보류해 주세요."
                       % (_r["file"][:40], ", ".join(_r["missing"])))
except Exception:
    pass

# 4-1. RESUME_AFTER_AUTO(261214): resume_after 가 지난 보류 티켓을 대기/로 되돌린다.
#      예전에는 함수만 있고 부르는 곳이 없어, 한도·대기로 보류한 티켓이 영영 멈춰 있었다.
try:
    resume_expired_holds()
except Exception:
    pass

# 4-2. 기록 끊긴 일 자동 복귀(2026-12-14): 진행 기록이 30분 넘게 끊긴
#      일을 대기로 돌린다. 예전에는 reclaim_stale_doing 이 만들어져만
#      있고 부르는 곳이 없어 진행중에 그대로 남았다. 배정보다 먼저
#      돌려서, 돌아온 일을 다른 사람이 같은 차례에 가져갈 수 있게 한다.
try:
    reclaim_stale_doing()
except Exception:
    pass

# 5. Dynamic Relay: 비어 있는 일꾼에게 다음 일감을 준다 (owner가 any거나 본인인 것).
#    예전에는 owner가 any인 티켓만 봐서, 담당자가 정해진 티켓은 감독관이 못 줬어요.
#    그래서 담당자만 기다리다 멈췄어요. 이제 본인 티켓도 알려줘요.
done_ids = set()
for f in DONE.rglob("*.md"):
    m = re.match(_TID_FILE_RE, f.name)
    if m:
        done_ids.add(m.group(1))
# 261219-979: 취소/도 닫힌 번호다. 예전엔 완료/만 봐서 취소된 번호가 다시 배정됐다.
_CANCEL = BASE / "취소"
if _CANCEL.exists():
    for f in _CANCEL.rglob("*.md"):
        m = re.match(_TID_FILE_RE, f.name)
        if m and ".bak" not in f.name:
            done_ids.add(m.group(1))

# 261219-477 (keyring_3 2026-12-19): 퇴역·오타 이름(muse_3·queing·queing_2·queuing_3)은
# 배정 순회 목록에서 뺀다. 순찰마다 죽은 이름의 worker_verdict 를 부르느라 1회 순찰이
# 35~79초까지 늘었다. 이름표·표시용 사전(_KR_WORKER 등)은 그대로 둔다(과거 기록 호환).
ROTATION_DROP = frozenset({"muse_3", "queing", "queing_2", "hermes", "hermes_2"})  # 2026-12-19 지우님 결정: 헤르메스 자율 워커 격리(인프라·수동 선작업만 유지)  # 큐잉3은 실행팀이라 순회에 넣는다 (2026-12-19 지우님 지시)


def _in_rotation(names):
    """배정 순회에 쓸 이름만 남긴다(261219-477)."""
    return [n for n in names if n not in ROTATION_DROP]


def _is_hidden_ticket(p):
    """'.' 으로 시작하는 임시 숨김 파일(.t_*.md 등)은 티켓이 아니다(261219-477 ③)."""
    return str(getattr(p, "name", p) or "").startswith(".")


HEAVY_WORKERS = _in_rotation(["pickle_3", "pickle_4", "keyring", "keyring_2", "keyring_3", "keyring_4", "keyring_5", "muse", "muse_2", "muse_3", "queuing_3"])  # 큐잉3 실행팀 본티켓
SUPPORT_WORKERS = _in_rotation(["hermes", "hermes_2", "queing", "queing_2"])  # 지원팀(퇴역 이름은 ROTATION_DROP 에서 뺀다)
HERMES_PREWORK_ONLY = ["hermes", "hermes_2"]  # 헤르메스는 선작업만
def _is_hermes_worker(w):
    return str(w or "").strip().lower().split("_")[0] == "hermes"  # hermes_21 등 변형 포함
QUEING_COMPLEX = _in_rotation(["queing", "queing_2"])  # 큐잉은 지원팀 복합업무
LIGHT_WORKERS = SUPPORT_WORKERS  # 지원팀
RISK_LANES = {
    "light": _in_rotation(["hermes", "hermes_2"]),  # 가벼운 일: 헤르메스 선작업
    "medium": _in_rotation(["queing", "queing_2"]),  # 중간 일: 큐잉 복합업무
    "heavy": _in_rotation(["queing", "queing_2"]),  # 지원팀 안 무거운 일: 큐잉 복합업무
}
# 완료는 증거가 있어야 닫히고, 같은 파일은 한 명만 잡고, 기록이 끊기면 풀어 이어받는다.


def _resume_blocked(txt, now=None):
    """RESUME_AFTER_GUARD(261213-176): resume_after 가 아직 안 지난 티켓은 넘기지 않는다.

    예전에는 _scan_ready 가 resume_after 를 읽지 않아 3일 뒤 일(261212-251)을
    빈 일꾼에게 먼저 넘겼다. 여기서 막는다.
    """
    m = re.search(r"(?m)^resume_after:\s*\"?([^\"\s]+(?:[ T][0-9:]+)?)", txt or "")
    if not m:
        return False
    raw = m.group(1).strip()
    if not raw:
        return False
    try:
        dt = datetime.datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError:
        return False
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=datetime.timezone(datetime.timedelta(hours=9)))
    return (now or datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))) < dt



_KR_WORKER = {
    "큐잉": "queing", "큐잉1": "queing", "큐잉2": "queing_2",
    "키링": "keyring", "키링2": "keyring_2", "키링3": "keyring_3", "키링4": "keyring_4", "키링5": "keyring_5",
    "피클": "pickle", "피클2": "pickle_2", "피클3": "pickle_3", "피클4": "pickle_4",
    "뮤즈": "muse", "뮤즈2": "muse_2",
    "헤르메스": "hermes", "헤르메스1": "hermes", "헤르메스2": "hermes_2",
    "제미나이": "gemini", "제미나이1": "gemini_1", "제미나이2": "gemini_2",
    "제미나이3": "gemini_3", "제미나이4": "gemini_4", "제미나이5": "gemini_5",
}


_RETIRED_DEAD_WORKERS = frozenset({
    "gemini_1", "gemini_2", "gemini_3", "gemini_4", "gemini_5",
    "hermes_3", "hermes_4",
})


def _is_dead_retired_worker(name):
    """퇴역·죽은 담당자 이름인가 (261216-321). 배정·선점 입구에서 막는다."""
    return str(name or "").strip().lower() in _RETIRED_DEAD_WORKERS

def _banned_workers(txt):
    """재선점 금지 기록에서 금지된 일꾼을 모은다. (261211-24 재선점 고리 수정)

    앞머리 no_reclaim 필드(예: no_reclaim: "queing"), 앞머리 released_from
    필드(휴먼처리로 내려놓은 일꾼), 본문 "큐잉 재선점 금지" 문구를 본다.
    이름 없이 "재선점 금지"만 있으면 전체 금지("*")로 본다.
    총괄팀이 정하기 전엔 아무에게도 안 넘긴다.
    """
    banned = set()
    if not txt:
        return banned
    # 261214: '무응답으로 내려온 일꾼'에게 같은 티켓을 곧바로 되돌려주지 않는다.
    #   released_from(풀어준 일꾼) / reaped_from(반납시킨 일꾼) / owner_before_renotify(다시 알림 끝에 담당을 푼 일꾼)을
    #   각각의 시각표(released_at / returned_at / renotified_at)와 함께 본다.
    #   같은 자리에 1분 만에 다시 넘겨 '휴먼처리 → 재배정' 고리가 반복되던 문제(2026-12-14 새벽).
    _now_kst = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    _human_window = datetime.timedelta(minutes=60)
    for key, ts_key in (("no_reclaim", None), ("released_from", "released_at"),
                        ("reaped_from", "returned_at"),
                        ("quick_reject_by", "quick_reject_at"),
                        ("owner_before_renotify", "renotified_at")):
        m = re.search(r'(?m)^%s:\s*"?([^"\n]+)"?\s*$' % key, txt)
        if not m:
            continue
        names = [n.strip().strip('"') for n in re.split(r'[,\s]+', m.group(1).strip())]
        names = [n for n in names if n]
        if not names:
            continue
        if ts_key:
            mt = re.search(r'(?m)^%s:\s*"?([^"\n]+)"?\s*$' % ts_key, txt)
            if mt:
                try:
                    dt = datetime.datetime.fromisoformat(mt.group(1).strip().strip('"').replace("Z", "+00:00"))
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=datetime.timezone(datetime.timedelta(hours=9)))
                    if _now_kst - dt.astimezone(_now_kst.tzinfo) > _human_window:
                        continue
                except ValueError:
                    pass
        for name in names:
            banned.add(_KR_WORKER.get(name, name))
    for m in re.finditer(r'([가-힣a-zA-Z0-9_]+)[ \t]*재선점[ \t]*금지', txt):
        banned.add(_KR_WORKER.get(m.group(1), m.group(1)))
    if banned:
        return banned
    if re.search(r'재선점\s*금지', txt):
        banned.add("*")
    return banned


def _is_banned_for(txt, w):
    banned = _banned_workers(txt)
    return ("*" in banned) or (w in banned)

def _lease_alive(p, now_ts=None):
    """진행중 티켓의 lease_until 이 아직 살아 있나. lease 칸이 없거나 못 읽으면 None (261218-RC01 P0-2)."""
    try:
        txt = safe_read(p) or ""
    except Exception:
        txt = ""
    m = re.search(r'(?m)^lease_until:\s*"?([^"\n]+)"?', txt)
    if not m:
        return None
    try:
        dt = datetime.datetime.fromisoformat(m.group(1).strip().strip('"').replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.timezone(datetime.timedelta(hours=9)))
        return dt.timestamp() > (time.time() if now_ts is None else now_ts)
    except ValueError:
        return None


def _live_doing(w):
    """진행중/<w> 안에서 지금 실제로 들고 있는 티켓 파일만 (261218-RC01 P0-2).

    예전에는 폴더에 .md 가 하나라도 있으면(오래된 leftover 파일이어도) 점유로 봤다.
    이제는 worker_verdict.judge() 와 lease_until 을 본다:
      - verdict 가 working(최근 30분 활동 + 티켓)이면 들고 있는 것
      - 아니면 lease_until 이 아직 안 지난 파일만
      - 활동도 오래됐고 lease 도 없거나 지났으면 점유로 세지 않는다(회수·정리 대상이지 점유가 아니다)
    """
    try:
        wdir = DOING / w
        files = [f for f in wdir.glob("*.md") if not f.name.startswith(".")] if wdir.is_dir() else []
    except OSError:
        return []
    if not files:
        return []
    try:
        import worker_verdict as _wv
        _cache = globals().setdefault("_VERDICT_CACHE", {})
        _hit = _cache.get(w)
        if _hit and time.time() - _hit[0] < 60:
            _v = _hit[1]
        else:
            _v = _wv.judge(w)
            _cache[w] = (time.time(), _v)
        if _v.get("state") == "working":
            return files
    except Exception:
        pass
    now_ts = time.time()
    out = []
    for f in files:
        _alive = _lease_alive(f, now_ts)
        if _alive:
            out.append(f)
        elif _alive is None:
            try:
                if now_ts - f.stat().st_mtime <= 30 * 60:
                    out.append(f)
            except OSError:
                pass
    return out


def _owner_unavailable(own):
    """주인이 지금 못 받는 상태인가. 진행중 티켓을 들고 있거나(바쁨), 준비 안 됐으면 True.

    빈손 일꾼이 생겼는데도 주인만 기다리다 멈추는 걸 막는다.
    주인이 바쁘거나 휴먼이면 티켓을 누구에게나 연다.
    261218-RC01 P0-2: 폴더에 파일이 있다는 이유만이 아니라 _live_doing(lease·최근 활동·verdict)으로 본다.
    """
    if not own or own == "any":
        return False
    try:
        if _live_doing(own):
            return True
    except Exception:
        pass
    return not _worker_ready(own)


def _scan_ready():
    """대기 티켓을 (우선순위, 파일, 내용, 담당자)로 모은다. depends_on이 안 끝난 건 뺀다."""
    heavy, light = [], []
    for f in sorted(WAIT.glob("*.md")):
        if f.name.startswith("."):
            continue
        txt = safe_read(f)
        if txt is None:
            continue
        m_own = re.search(r'(?m)^owner:\s*"?([^"\s]+)"?\s*$', txt)
        if not m_own:
            continue
        own = m_own.group(1)
        # 261221 keyring_3: depends_on 이 JSON 목록(["A","B"])이면 예전 정규식이 안 걸려
        # 선행 미완료 티켓이 그대로 배정됐다. 토큰으로 읽어 하나라도 미완료면 뺀다.
        m_dep = re.search(r'(?m)^depends_on:\s*(.+)$', txt)
        if m_dep:
            _deptoks = re.findall(r'[0-9]{6}-[0-9A-Za-z]+(?:_[0-9A-Za-z]+)?', m_dep.group(1))
            if not _deptoks:
                _deptoks = [x.strip().strip('"\'[]') for x in re.split(r'[,|]', m_dep.group(1))
                            if x.strip().strip('"\'[]')]
            if _deptoks and any(t not in done_ids for t in _deptoks):
                continue
        # 261214 지원팀 개선: 이미 완료된 같은 번호는 다시 시키지 않는다
        _m_self=re.match(_TID_FILE_RE, f.name)
        if _m_self and _m_self.group(1) in done_ids:
            continue
        # 앞일이 안 끝난 검수는 배정하지 않는다(본문에 적힌 앞일 번호도 본다)
        if _resume_blocked(txt):
            continue  # 261213-176: resume_after 전에는 배정하지 않는다
        # 2026-12-15 수리(261215-01): wait_human 이거나 결정자가 사람인 티켓은
        # 대기 폴더에 잘못 들어와 있어도 절대 배정하지 않는다.
        # (00:01 에 261212-214 공용토큰폐기가 keyring_3 에게 자동 배정됐다.)
        try:
            if _hold_conditions(txt).get('human'):
                continue
        except Exception:
            pass
        # 261213-1015: 대기 폴더에 남아 있어도 머리에 status: 보류 로 적힌 파일은 넘기지 않는다.
        # (1011번이 보류인데 감독관이 두 번 다시 넘겼다. 되살림은 214번에서 따로 다룬다.)
        _m_st = re.search(r'(?m)^status:\s*"?(.+?)"?\s*$', txt)
        if _m_st and _m_st.group(1).strip() == "보류":
            continue
        # 261217-11: 준비 안 된 티켓(ready=false, gate_reason 등)은 동적 배정에서 뺀다.
        try:
            _gate_why = _prep_gate_block(txt)
        except Exception:
            _gate_why = ""
        if _gate_why:
            continue
        m_tier = re.search(r'(?m)^tier:\s*"?([^"\s]+)"?\s*$', txt)
        tier = m_tier.group(1) if m_tier else "heavy"
        m_prio = re.search(r'(?m)^prio:\s*(\d+)', txt)
        prio = int(m_prio.group(1)) if m_prio else 2
        # 큐잉 직접 통로: tier 표시가 없어도 확인·점검·검수·감사·조사 모양이거나
        # 주인 표시가 큐잉이면 가벼운 일로 본다. 코드 고치기·구현·개선은 무거운 일로 남긴다.
        _light_kw = ("확인", "점검", "검수", "감사", "조사", "목록", "정찰", "원인찾기", "원인기록", "측정", "검토", "요약", "문서", "기록", "표기")
        _heavy_kw = ("고치기", "구현", "개선", "연결", "기능", "교체", "삭제", "이동")
        _m_size = re.search(r"(?m)^size:\s*\"?([^\"\s]+)", txt)
        _big = bool(_m_size and _m_size.group(1) == "큼")
        _needs_strong = any(x.startswith("needs_strong:") and "1" in x for x in txt.splitlines())
        _rejected = any((x.startswith("quick_rejects:") or x.startswith("attempts:")) and any(c in "123456789" for c in x) for x in txt.splitlines())
        _reshaped = "끝난 모양" in txt and "지원팀 확인 자리" in txt
        is_light = (not _big) and (not _needs_strong) and (not _rejected or _reshaped) and not any(k in f.name for k in _heavy_kw) and (tier == "light" or any(k in f.name for k in _light_kw))
        try:
            _age_min = (time.time() - f.stat().st_mtime) / 60
        except OSError:
            _age_min = 0
        # 261218-10148: owner가 지정된 티켓은 그 담당자만 배정 가능. owner=any만 누구나.
        if is_light:
            eff_own = own if (own in LIGHT_WORKERS or own == "any") else own
            light.append((prio, f, txt, eff_own))
            if own not in LIGHT_WORKERS and own != "any":
                heavy.append((prio, f, txt, own))
        else:
            heavy.append((prio, f, txt, own))
    # 우선순위 먼저, 같은 우선순위는 오래 기다린 티켓 먼저
    heavy.sort(key=lambda x: (x[0], x[1].stat().st_mtime if x[1].exists() else 0))
    light.sort(key=lambda x: (x[0], x[1].stat().st_mtime if x[1].exists() else 0))
    return heavy, light


# 261218-9957: 0·1순위 인플레이션 상한 (뮤즈3 구조평가 3순위).
# 대기열에 priority 0/1 을 아무리 만들어도 배정 순서에서 전부 맨 앞에 서지 않게 한다.
# 파일의 prio 칸은 고치지 않고(남의 티켓을 건드리지 않는다) 배정 목록에서만 2순위로 내린다.
PRIO_CAP = {0: 2, 1: 8}


def _apply_prio_cap(heavy, light, cap=None):
    """상한을 넘는 0·1순위를 배정 순서에서만 2순위로 내린다. (heavy, light, 내린목록)"""
    cp = dict(PRIO_CAP if cap is None else cap)
    merged = {}
    for lst in (heavy, light):
        for prio, f, txt, own in lst:
            k = getattr(f, "name", str(f))
            if k not in merged:
                try:
                    mt = f.stat().st_mtime
                except Exception:
                    mt = 0.0
                merged[k] = (prio, mt)
    c0 = sorted([k for k, (p, _) in merged.items() if p <= 0], key=lambda k: merged[k][1])
    c1 = sorted([k for k, (p, _) in merged.items() if p == 1], key=lambda k: merged[k][1])
    demoted = set(c0[int(cp.get(0, 0)):]) | set(c1[int(cp.get(1, 0)):])
    if not demoted:
        return heavy, light, []

    def lower(lst):
        out = []
        for prio, f, txt, own in lst:
            if getattr(f, "name", str(f)) in demoted and prio <= 1:
                out.append((2, f, txt, own))
            else:
                out.append((prio, f, txt, own))
        try:
            out.sort(key=lambda x: (x[0], x[1].stat().st_mtime if x[1].exists() else 0))
        except Exception:
            out.sort(key=lambda x: x[0])
        return out

    return lower(heavy), lower(light), sorted(demoted)


def _lesson_quality_check(limit=30, cooldown_sec=6 * 3600):
    """261218-9957: 최근 완료 티켓의 '교훈 한 줄' 이 자동추출뿐이면 보완 대상으로 센다.

    자동추출 1줄만 남은 교훈은 다음 일꾼이 다시 읽지 않는다. 한 번에 한 통지(6시간 쿨다운)로
    총괄팀에 건수와 앞 5건 번호를 보낸다. 티켓 파일은 고치지 않는다(읽기 전용).
    """
    st_f = pathlib.Path("/home/fred9303/.hermes/state/lesson_quality_last.txt")
    now = time.time()
    try:
        if st_f.exists() and now - float(st_f.read_text().strip() or 0) < cooldown_sec:
            return "lesson_skip"
    except Exception:
        pass
    import re as _re
    try:
        files = sorted(DONE.rglob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]
    except Exception:
        return "lesson_no_done"
    _BOILERPLATE = (
        "같은 일이 오면 이 티켓의 과정과 증거 자리를 먼저 읽는다",
        "다음 일은 이 보고서",
        "없었음, 막힌 자리가 기록되지 않아",
    )
    gaps = []
    for p in files:
        txt = safe_read(p) or ""
        cleaned_lines = [
            ln for ln in txt.splitlines()
            if "〔자동 채움〕" not in ln and "[자동 채움]" not in ln
        ]
        ctext = "\n".join(cleaned_lines)
        best = ""
        for pat in (
            r"(?m)^\s*[-*·]?\s*다시\s*쓸\s*것\s*[:：]\s*(.*)$",
            r"(?m)^\s*[-*·]?\s*교훈\s*한\s*줄\s*[:：]\s*(.*)$",
            r"(?m)^\s*[-*·]?\s*(?:재사용|주의\s*사항)\s*[:：]\s*(.*)$",
        ):
            for m in _re.finditer(pat, ctext):
                val = (m.group(1) or "").replace("(자동추출)", "").strip().strip(" -*·\"'")
                if not val or val in ("-", "없음", "미확인", "해당없음", "없었음"):
                    continue
                if any(val == bp or val.startswith(bp) for bp in _BOILERPLATE):
                    continue
                if len(val) > len(best):
                    best = val
        if len(best) < 15:
            tid = _tid_of_name(p.name) or p.stem[:30]
            gaps.append(tid)
    if gaps:
        try:
            post_event("총괄팀", "교훈 기록 질 검증: 자동추출뿐인 완료 %d건" % len(gaps),
                       "최근 완료 %d건 중 %d건의 '교훈 한 줄' 이 자동추출뿐이거나 12자 미만입니다. "
                       "다음 일꾼이 쓸 교훈을 한 줄 보태 주세요: %s"
                       % (len(files), len(gaps), ", ".join(gaps[:5])))
        except Exception:
            pass
    try:
        st_f.parent.mkdir(parents=True, exist_ok=True)
        st_f.write_text(str(now))
    except Exception:
        pass
    return "lesson_gap:%d/%d" % (len(gaps), len(files))


# 261213-86: 빈 일꾼에게 감독관이 티켓을 '직접' 넘긴다(대기 -> 진행중/<일꾼>).
#   - 예전에는 알림만 보내서 일꾼이 늦게 가져가거나 아예 안 가져갔다.
#   - 한도(human)·미확인(연결 안 됨) 일꾼에게는 넘기지 않는다.
#   - 한 사람에게 한 번에 1개만(진행중 폴더가 비어 있을 때만).
WORKER_STATUS_URL = "http://127.0.0.1:8082/api/worker-status"
_WORKER_STATUS = {"ts": 0.0, "map": {}}


def _worker_status_map():
    """대시보드가 보는 일꾼 상태를 읽는다(30초 캐시). 못 읽으면 빈 dict."""
    now = time.time()
    if _WORKER_STATUS["map"] and now - _WORKER_STATUS["ts"] < 30:
        return _WORKER_STATUS["map"]
    m = {}
    try:
        with urllib.request.urlopen(WORKER_STATUS_URL, timeout=3) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
        for w in data.get("workers") or []:
            m[str(w.get("worker") or "")] = (str(w.get("status") or ""), str(w.get("state") or ""))
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    if m:
        _WORKER_STATUS["map"] = m
        _WORKER_STATUS["ts"] = now
    return m


def _worker_resting_by_ticket(w):
    """261213-1049: 최근에 w가 내려놓은 티켓 중 resume_after가 아직 안 지난 게 있으면 쉬는 중으로 본다."""
    _st = _worker_status_map().get(w)
    if (_st[0] if isinstance(_st, tuple) else (_st.get("status") if isinstance(_st, dict) else _st)) == "working":
        return False
    for folder in ("대기", "보류"):
        p = BACKLOG / folder
        if not p.exists():
            continue
        for f in p.glob("*.md"):
            try:
                t = f.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            if _is_banned_for(t, w) and _resume_blocked(t):
                return True
    return False


def _worker_ready(w):
    """지금 일을 넘겨도 되는 일꾼인가. 개선3: 상태 파일 글자가 아니라
    worker_verdict 조건 판정(마지막 활동·지우님 지시·충전 시간·든 티켓)이 정한다.
    빈손(idle)만 배정 후보. 충전 지난 휴먼은 빈손으로 자동 전환돼 후보가 되고,
    휴먼 지시 뒤 본인 진행 기록이 있으면 역시 후보가 된다. 판정 도구를 못 쓰면
    옛 상태 파일 규칙으로 내려간다(감독관은 멈추지 않는다)."""
    if _is_dead_retired_worker(w):
        return False          # 261216-321: 퇴역·죽은 담당자는 절대 배정 후보가 아니다
    try:
        import worker_verdict as _wv
        _cache = globals().setdefault("_VERDICT_CACHE", {})
        _hit = _cache.get(w)
        if _hit and time.time() - _hit[0] < 60:
            v = _hit[1]
        else:
            v = _wv.judge(w)
            _cache[w] = (time.time(), v)
        if not v.get("assignable"):
            return False
    except Exception:
        try:
            _direct = json.loads(pathlib.Path(os.path.expanduser("~/.hermes/worker_status/%s.json" % w)).read_text(encoding="utf-8"))
            if str(_direct.get("status") or "") in ("human", "quota", "resting", "offline", "blocked", "error", "limit_waiting", "near_limit", "quiet"):
                return False
            _ls = str(_direct.get("last_seen") or _direct.get("updated_at") or "")
            _lsd = datetime.datetime.fromisoformat(_ls)
            if (datetime.datetime.now(_lsd.tzinfo) - _lsd).total_seconds() > 30 * 60:
                return False
        except Exception:
            return False
    if _worker_resting_by_ticket(w):
        return False
    return True


NEXT_RESERVE_FILE = BASE / "다음일_예약.json"
# 261214: '방금 넘긴 사람에게 1분 만에 또 넘기기' 고리 방지용 기억.
#   티켓이 대기로 되돌아와도(누가 풀었든) 60분 안에는 같은 사람에게 다시 넘기지 않는다.
#   감독관 자신이 넘긴 기록만 남기므로 다른 에이전트 동작은 건드리지 않는다.
HANDOFF_STATE = pathlib.Path(os.path.expanduser("~/.hermes/state/supervisor_handoff.json"))
_HANDOFF_BACKOFF_MIN = 60


def _load_handoff_state():
    try:
        d = json.loads(HANDOFF_STATE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _save_handoff_state(d):
    try:
        HANDOFF_STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = HANDOFF_STATE.with_suffix(".tmp")
        tmp.write_text(json.dumps(d, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(tmp, HANDOFF_STATE)
    except OSError:
        pass


def _ticket_id_of(f):
    m = re.match(_TID_FILE_RE, f.name)
    return m.group(1) if m else f.stem


def _record_handoff(tid, w):
    d = _load_handoff_state()
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    rec = d.get(tid) or {}
    rec[w] = now.isoformat(timespec="seconds")
    # 오래된 기록은 버린다(2일).
    for k in list(rec.keys()):
        try:
            if now - datetime.datetime.fromisoformat(rec[k]) > datetime.timedelta(days=2):
                rec.pop(k, None)
        except ValueError:
            rec.pop(k, None)
    d[tid] = rec
    if len(d) > 500:
        d = dict(list(d.items())[-400:])
    _save_handoff_state(d)


def _recently_handed(f, w):
    """같은 티켓을 같은 사람에게 최근(_HANDOFF_BACKOFF_MIN) 넘긴 적이 있으면 True."""
    rec = _load_handoff_state().get(_ticket_id_of(f)) or {}
    ts = rec.get(w)
    if not ts:
        return False
    try:
        dt = datetime.datetime.fromisoformat(ts)
    except ValueError:
        return False
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=now.tzinfo)
    return (now - dt) < datetime.timedelta(minutes=_HANDOFF_BACKOFF_MIN)

_CONFLICT_FILES_RE = re.compile(r'([A-Za-z0-9_.-]+\.(?:html|js|py|css))')

def _ticket_files_declared(txt):
    """frontmatter `files:` 에 적힌 파일 이름들(맨이름 소문자). 261217-130."""
    head = (txt or "")[:2500]
    m = re.search(r'(?m)^files:\s*(.+)$', head)
    if not m:
        return set()
    raw = m.group(1).strip()
    if len(raw) >= 2 and raw[0] == raw[-1] and raw[0] in "\"'":
        raw = raw[1:-1]
    out = set()
    for f in re.split(r"[,|]", raw):
        f = f.strip().strip("\"'")
        if not f:
            continue
        out.add(f.replace("\\", "/").rsplit("/", 1)[-1].lower())
    return out


def _ticket_targets(fname, txt):
    """이 티켓이 잠그는 파일 집합. 261217-130: readonly 는 잠그지 않고, `files:` 선언도 본다."""
    if _is_readonly_ticket(fname, txt):
        return set()
    targets = _ticket_files_declared(txt)
    for m in _CONFLICT_FILES_RE.finditer((fname or "") + "\n" + (txt or "")[:2500]):
        bn = m.group(1).lower()
        if bn in ("music.html", "study.html", "collab.html", "invest.html", "index.html",
                  "server.py", "collab.js", "app-main.js", "study_audio_api.py",
                  "factory_supervisor.py", "queue_board.py", "07-settings.js"):
            targets.add(bn)
    return targets

def _is_readonly_ticket(fname, txt):
    """261216-100: 읽기 전용(선작업) 티켓인가. 파일을 고치지 않으므로 충돌 표에서 뺀다.

    선작업 티켓에는 지원팀 확인 자리(collab.html·server.py)가 자동으로 붙어서
    실제로 고치지 않는 파일이 충돌로 잘못 잡혔다(2026-12-16 10:46 확인 3건).
    """
    head = (txt or "")[:2500]
    if re.search(r'(?mi)^(readonly|prework):\s*"?(1|true|yes)', head):
        return True
    if re.search(r'(?mi)^lane:\s*"?(prework|readonly)', head):
        return True
    m = re.search(r'(?m)^title:\s*"?([^\n"]+)', head)
    if m and "[선작업]" in m.group(1):
        return True
    return False


def _active_conflict_targets(exclude_worker=None):
    used = set()
    for wdir in DOING.iterdir():
        if not wdir.is_dir() or wdir.name == exclude_worker:
            continue
        for f in wdir.glob("*.md"):
            if f.name.startswith("."):
                continue
            t = safe_read(f) or ""
            if _is_readonly_ticket(f.name, t):
                continue
            used |= _ticket_targets(f.name, t)
    return used

def _load_next_reserves():
    return {}  # SHARED_POOL_DISABLED
    try:
        if NEXT_RESERVE_FILE.exists():
            return json.loads(NEXT_RESERVE_FILE.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}

def _save_next_reserves(data):
    return  # SHARED_POOL_DISABLED
    try:
        NEXT_RESERVE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    except OSError:
        pass

def _is_idle_worker(worker, doing_count, assigned_waiting_count, recent_activity, resting=False):
    """남는 사람: 진행중 0 + 자기 몫 대기 0 + 최근 활동 있음 + 쉬는 중 아님."""
    return doing_count == 0 and assigned_waiting_count == 0 and bool(recent_activity) and not resting


def _hermes_allowed_txt(txt):
    head = (txt or "")[:2000]
    if re.search(r"(?m)^prework:\s*\"?(1|true|yes)", head, re.I):
        return True
    if re.search(r"(?m)^lane:\s*\"?prework", head, re.I):
        return True
    m = re.search(r"(?m)^title:\s*\"?([^\n\"]+)", head)
    return bool(m and "[선작업]" in m.group(1))


MAX_STREAK = 3
MAX_WAKE_LINES = 100
_STREAK_STATE_PATH = pathlib.Path("/home/fred9303/.hermes/state/worker_module_streak.json")


def module_key_of(target_file: str) -> str:
    s = str(target_file or "").strip().strip('"').strip("'")
    if not s:
        return ""
    p = pathlib.Path(s)
    parent = p.parent.name
    return f"{parent}/{p.stem}" if parent else p.stem


def _is_p0_ticket(t: dict) -> bool:
    pr = str(t.get("priority", "")).strip().upper()
    if pr == "P0":
        return True
    try:
        return int(t.get("prio", 99)) == 0
    except Exception:
        return False


def _ticket_module_key(t: dict) -> str:
    mk = str(t.get("module_key") or "").strip()
    if mk:
        return mk
    tfs = t.get("target_files") or []
    if isinstance(tfs, list) and tfs:
        return module_key_of(tfs[0])
    return module_key_of(t.get("target_file") or "")


def pick_next_ticket(worker_state: dict, ready_tickets: list[dict]) -> dict | None:
    """261220-SYS3: 동일 모듈 최대 3연타 배정 (P0 우선 예외)."""
    if not ready_tickets:
        return None
    last_mod = worker_state.get("last_module")
    streak = int(worker_state.get("streak_count", 0) or 0)
    p0 = [t for t in ready_tickets if _is_p0_ticket(t)]
    if p0:
        chosen = p0[0]
        mod = _ticket_module_key(chosen)
        if mod and mod == last_mod and streak < MAX_STREAK:
            worker_state["streak_count"] = streak + 1
        else:
            worker_state["last_module"] = mod
            worker_state["streak_count"] = 1
        return chosen
    if last_mod and streak < MAX_STREAK:
        same = [t for t in ready_tickets if _ticket_module_key(t) == last_mod]
        if same:
            worker_state["streak_count"] = streak + 1
            return same[0]
    if last_mod and streak >= MAX_STREAK:
        other = [t for t in ready_tickets if _ticket_module_key(t) != last_mod]
        chosen = other[0] if other else ready_tickets[0]
    else:
        chosen = ready_tickets[0]
    worker_state["last_module"] = _ticket_module_key(chosen)
    worker_state["streak_count"] = 1
    return chosen


def build_wake_payload(boot_text: str, unacked_pins: list[str], ticket_text: str) -> str:
    """261220-SYS3: 기상 컨텍스트 3장(BOOT 30줄 + 공지 3건/20줄 + 티켓 50줄), 총 100줄 상한."""
    boot = "\n".join((boot_text or "").splitlines()[:30])
    pin_lines = [f"- {str(p).strip()}" for p in (unacked_pins or [])[:3] if str(p).strip()]
    pins = "\n".join(pin_lines[:20])
    ticket = "\n".join((ticket_text or "").splitlines()[:50])
    combined = f"[1/3 BOOT]\n{boot}\n\n[2/3 PINS]\n{pins or '(없음)'}\n\n[3/3 TICKET]\n{ticket}"
    out_lines = combined.splitlines()
    if len(out_lines) > MAX_WAKE_LINES:
        out_lines = out_lines[:MAX_WAKE_LINES - 1] + ["... (TRUNCATED_AT_100_LINES)"]
    return "\n".join(out_lines)


def _load_streak_map() -> dict:
    try:
        if _STREAK_STATE_PATH.exists():
            return json.loads(_STREAK_STATE_PATH.read_text(encoding="utf-8"))
    except Exception:
        pass
    return {}


def _save_streak_map(data: dict) -> None:
    try:
        _STREAK_STATE_PATH.parent.mkdir(parents=True, exist_ok=True)
        tmp = _STREAK_STATE_PATH.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(_STREAK_STATE_PATH)
    except Exception:
        pass


def _pick_next_for_worker(w, ready, busy_targets, already_reserved_ids):
    for want in (w, "any"):
        for prio, f, txt, own in ready:
            if own != want:
                continue
            m_id = re.match(_TID_FILE_RE, f.name)
            tid = m_id.group(1) if m_id else f.stem
            if tid in already_reserved_ids:
                continue
            if _is_hermes_worker(w) and not _hermes_allowed_txt(txt):
                continue
            if _is_banned_for(txt, w):
                continue
            if w in SUPPORT_WORKERS and any(x.startswith("needs_strong:") and "1" in x for x in txt.splitlines()):
                continue
            if _recently_handed(f, w):
                continue
            tgts = _ticket_targets(f.name, txt)
            if tgts & busy_targets:
                continue
            return prio, f, txt, own, tid, sorted(tgts)
    return None

def update_next_reservations(ready_heavy, ready_light):
    reserves = _load_next_reserves()
    changed = False
    busy_targets = _active_conflict_targets()
    already_ids = set()
    for w in list(reserves.keys()):
        info = reserves.get(w) or {}
        fn = info.get("file") or ""
        wdir = DOING / w
        if not wdir.exists() or not any(wdir.glob("*.md")) or not (WAIT / fn).exists():
            reserves.pop(w, None)
            changed = True
            continue
        already_ids.add(info.get("id"))
        busy_targets |= set(info.get("targets") or [])

    for w, ready in [(w, ready_heavy) for w in HEAVY_WORKERS] + [(w, ready_light) for w in LIGHT_WORKERS]:
        wdir = DOING / w
        if not wdir.exists() or not any(wdir.glob("*.md")) or not _worker_ready(w):
            continue
        cur = reserves.get(w)
        cur_prio = int(cur.get("prio", 9)) if cur else 99
        cand = _pick_next_for_worker(w, ready, busy_targets - set((cur or {}).get("targets") or []), already_ids - ({cur.get("id")} if cur else set()))
        if cand:
            prio, f, txt, own, tid, tgts = cand
            if (not cur) or (prio < cur_prio) or (cur.get("id") != tid and own == w and cur.get("owner") != w):
                if cur:
                    already_ids.discard(cur.get("id"))
                reserves[w] = {
                    "id": tid,
                    "file": f.name,
                    "prio": prio,
                    "owner": own,
                    "targets": tgts,
                    "assigned_at": NOW_ISO,
                }
                already_ids.add(tid)
                busy_targets |= set(tgts)
                changed = True
                actions.append(f"next_reserve:{w}->{tid}")
    if changed:
        _save_next_reserves(reserves)

def _inherit_claimed_at(f, txt):
    """PROP-650: 재배정 시 NOW_ISO 로 덮지 않고 원 담당자 마지막 변경 시각(또는 기존 claimed_at)을 유지."""
    m = re.match(r"(?s)^---\n(.*?)\n---", txt or "")
    head = m.group(1) if m else (txt or "")[:2000]
    _prev_ca = ""
    _mca = re.search(r'(?m)^claimed_at:\s*"?([^"\n]*)"?', head)
    if _mca:
        _prev_ca = _mca.group(1).strip().strip('"\'')
    _is_reclaim = bool(_prev_ca)
    if not _is_reclaim:
        for _rk in ("reaped_from", "no_reclaim", "released_from"):
            _mr = re.search(r'(?m)^%s:\s*"?([^"\n]*)"?' % _rk, head)
            if _mr and _mr.group(1).strip().strip('"\''):
                _is_reclaim = True
                break
    if not _is_reclaim:
        return NOW_ISO
    _latest_mt = 0.0
    _bases = (
        pathlib.Path.home() / ".hermes/scripts",
        pathlib.Path("/home/fred9303/.hermes/services/runtime/dashboard"),
        pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업"),
    )
    for _k in ("files", "target", "target_file"):
        _mf = re.search(r'(?m)^%s:\s*(.+)$' % _k, head)
        if not _mf:
            continue
        for _item in re.split(r"[,|]", _mf.group(1).strip().strip('"\'')):
            _item = _item.strip().strip('"\'')
            if not _item:
                continue
            _p = pathlib.Path(_item)
            _cands = [_p] if _p.is_absolute() else [b / _item for b in _bases]
            for _c in _cands:
                try:
                    if _c.is_file():
                        _latest_mt = max(_latest_mt, _c.stat().st_mtime)
                except OSError:
                    continue
    if _latest_mt > 0:
        try:
            return datetime.datetime.fromtimestamp(
                _latest_mt, datetime.timezone(datetime.timedelta(hours=9))
            ).isoformat(timespec="seconds")
        except Exception:
            pass
    return _prev_ca or NOW_ISO


def _hand_off(w, f, txt, own):
    """대기 티켓 파일을 진행중/<w>로 직접 옮기고 선점 표시를 남긴다."""
    if _is_dead_retired_worker(w):
        actions.append("skip_retired_handoff:" + str(w))
        return False          # 261216-321: 죽은 이름으로는 넘기지 않는다
    if _prep_gate_block(txt):
        return False  # 261217-11: 배정 직전에 준비 게이트를 한 번 더 본다
    # 261219-Q12 (keyring_2 2026-12-19): 이미 완료·취소로 닫힌 번호는 넘기지 않는다.
    # 261218-60 이 완료인데 사본이 되살아나 pickle_2(06:06)·keyring_3(06:30) 에게 두 번 배정됐다.
    _mt = re.match(_TID_FILE_RE, f.name)
    _tid = _mt.group(1) if _mt else ""
    if not _tid:
        _mi = re.search(r'(?m)^id:\s*"?([^"\n]+)"?', txt)
        _tid = _mi.group(1).strip() if _mi else ""
    if _tid and _tid in done_ids:
        actions.append("skip_closed_id:" + _tid)
        return False
    # 261219-935 (261219-Q81) — 같은 번호가 이미 진행중 폴더에 있으면 중복 배정하지 않는다.
    if _tid:
        try:
            for _ap in DOING.glob("*/*.md"):
                if _tid in _ap.name and ".bak" not in _ap.name:
                    actions.append("skip_active_dup:" + _tid)
                    return False
        except Exception:
            pass
    try:  # 261219-477 ①: 앱 단위 통째 차단을 풀고 '같은 파일(target_file)' 충돌만 막는다.
        #   분할(SPL)·서로 다른 모듈 티켓은 같은 앱이라도 병렬 배정한다.
        _tg = _ticket_targets(f.name, txt)
        _busy = _active_conflict_targets(exclude_worker=w)
        _same = _tg & _busy
        if _same:
            actions.append("skip_same_file:%s (%s)" % (f.name[:28], ",".join(sorted(_same))[:40]))
            return False
        if _bsup is not None and not _tg:
            # 고칠 파일을 하나도 안 밝힌 티켓만 앱 단위 문지기를 마지막으로 본다.
            _why_c = _bsup.app_conflict(f.name, txt, refresh=True)
            if _why_c:
                actions.append("skip_app_undeclared:%s (%s)" % (f.name[:28], _why_c[:50]))
                return False
    except Exception:
        pass
    try:  # 261217-113: 부하 10 초과면 무거운 일 배정 중단(기존 규칙 유지)
        if w not in SUPPORT_WORKERS and os.getloadavg()[1] > min(_dyn_load_limit(15.0),10.0):  # 261224 GATEFIX: load5
            actions.append("skip_load_high:%s" % w)
            return False
    except Exception:
        pass
    if _is_hermes_worker(w) and not _hermes_allowed_txt(txt):
        return False
    if _is_banned_for(txt, w):
        return False
    if w in SUPPORT_WORKERS and any(x.startswith("needs_strong:") and "1" in x for x in txt.splitlines()):
        return False
    dst = DOING / w / f.name
    try:
        if dst.exists():
            return False
        new = txt
        if own != w:
            new = re.sub(r'(?m)^owner:.*$', 'owner: "%s"' % w, new, count=1)
        new = re.sub(r'(?m)^status:.*$', 'status: 진행중', new, count=1)
        # 261217-143 keyring_3 2026-12-18: 감독관이 바로 넘긴 티켓에도 lease_until 을 박는다.
        # (queue_board.claim 은 lease_until 을 쓰는데 이 길은 빠져 진행중에 lease 빈 티켓이 쌓였다)
        try:
            _ls = (datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
                   + datetime.timedelta(seconds=1800)).isoformat(timespec="seconds")
        except Exception:
            _ls = NOW_ISO
        _claim_at_val = _inherit_claimed_at(f, txt)
        for key, val in (("claimed_by", w), ("claimed_at", _claim_at_val), ("assigned_by", "supervisor"),
                         ("lease_until", _ls)):
            if re.search(r'(?m)^%s:' % key, new):
                new = re.sub(r'(?m)^%s:.*$' % key, '%s: "%s"' % (key, val), new, count=1)
            else:
                new = new.replace("---\n", '---\n%s: "%s"\n' % (key, val), 1)
        # 261214-94: 배정 직후 옛 반납·격리 횟수 때문에 곧바로 회수되던 문제.
        # 새로 맡긴 일은 반납/멈춤 횟수와 옛 격리 흔적을 지우고 배정 시각부터 다시 센다.
        new = re.sub(r'(?m)^return_count:.*$', 'return_count: 0', new, count=1)
        new = re.sub(r'(?m)^stall_count:.*$', 'stall_count: 0', new, count=1)
        if not (w in SUPPORT_WORKERS and any(x.startswith("needs_strong:") and "1" in x for x in new.splitlines())):
            new = re.sub(r'(?m)^needs_strong:.*$', 'needs_strong: 0', new, count=1)
        new = _fm_set(new, "assigned_at", NOW_ISO)
        for _k in ("escalated_at", "escalated_reason", "reaped_from",
                   "returned_at", "released_from", "released_at",
                   "quick_reject_by", "quick_reject_at"):
            new = re.sub(r'(?m)^%s:.*$\n?' % _k, '', new, count=1)
        if w in SUPPORT_WORKERS and "지원팀 확인 자리" not in new:
            _folders = []
            for _m in re.finditer(r"/(?:home|mnt)/[^\s'`,)]+", new):
                _cand = _m.group(0).rstrip('.,')
                _pp = pathlib.Path(_cand)
                _folders.append(str(_pp if _pp.is_dir() else _pp.parent))
            for _d in ("/home/fred9303/.hermes/services/runtime/dashboard", "/mnt/nas_10tb/hermes/04_에이전트_협업/공유"):
                if _d not in _folders:
                    _folders.append(_d)
            _files = sorted(set(re.findall(r"/(?:home|mnt)/[^\s'`,)]+\.(?:py|html|js|md|json)", new)))[:5]
            if not _files:
                _files = ["/home/fred9303/.hermes/services/runtime/dashboard/collab.html", "/home/fred9303/.hermes/services/runtime/dashboard/server.py"]
            new += "\n\n## 지원팀 확인 자리 (감독관 자동 보강)\n"
            new += "".join("- 탐색 대상 폴더: %s\n" % _d for _d in _folders[:4])
            new += "".join("- 참고 파일: %s\n" % _f for _f in _files)
            new += "- 확인할 것: 위 폴더와 파일에서 실제로 확인한 자리와 건수와 증거를 진행 기록에 남기세요. 폴더를 못 찾았다고 포기하지 마세요.\n"
            new += "- 끝난 모양: 실제로 확인한 자리와 건수와 증거 파일이 함께 있어야 완료입니다. 폴더 목록만 길게 만들거나 빨리 끝냈다는 말만으로는 완료가 아닙니다.\n"
        elif w in SUPPORT_WORKERS and "끝난 모양" not in new:
            new += "\n- 끝난 모양: 실제로 확인한 자리와 건수와 증거 파일이 함께 있어야 완료입니다. 폴더 목록만으로는 완료가 아닙니다.\n"
        note = "> 감독관이 직접 넘긴 티켓입니다(261213-86). 다시 선점할 필요 없이 바로 시작하면 됩니다."
        if note not in new and "\n---\n" in new:
            head, rest = new.split("\n---\n", 1)
            new = head + "\n---\n\n" + note + "\n" + rest.lstrip("\n")
        if not safe_write(f, new):
            return False
        if not f.exists():          # 그 사이 다른 사람이 가져갔다
            return False
        if not safe_move(f, dst):
            if f.exists():
                safe_write(f, txt)  # 원래대로 되돌린다
            return False
        try:
            _record_handoff(_ticket_id_of(f), w)
        except Exception:
            pass
        # 261214-99: 옮겼다고 믿지 말고 진행중 자리에 실제로 있는지 확인한다.
        return dst.exists() and not f.exists()
    except Exception:
        return False


ready_heavy, ready_light = _scan_ready()
# 261218-9957: 0·1순위 상한 — 넘는 것은 배정 순서에서만 2순위로 내리고 까닭을 actions 에 남긴다.
try:
    ready_heavy, ready_light, _pcapped = _apply_prio_cap(ready_heavy, ready_light)
    if _pcapped:
        actions.append("prio_cap:%d건→2순위" % len(_pcapped))
except Exception as _e_pc:
    actions.append("prio_cap_err:" + str(_e_pc)[:60])
try:
    _lq = _lesson_quality_check()
    if _lq and _lq != "lesson_skip":
        actions.append(_lq)
except Exception as _e_lq:
    actions.append("lesson_q_err:" + str(_e_lq)[:60])

# 261216-100: 1인 다건(슬롯) 허용 상한. 같은 파일·같은 화면은 한 사람 안에서도 동시에 잡지 않는다.
SLOT_LIMIT = 1  # 261216-226 상태기반: 한 사람 한 티켓, 끝나면 다음


# 261220: 부스터(공유/지표/부스터상태.json + load_gate) 연동 — 키링 가족 병렬 슬롯 상한
def _booster_limit_for(w):
    try:
        import booster_control as _bc
        if _bc.is_booster_worker(w):
            return int(_bc.effective_slot_limit(w))
    except Exception:
        pass
    return SLOT_LIMIT


def _family_live_doing(w):
    n = len(_live_doing(w))
    try:
        import booster_control as _bc
        if _bc.is_booster_worker(w):
            base = _bc.family(w) or w
            for s in _bc.slot_folders(base):
                if s != w:
                    n += len(_live_doing(s))
    except Exception:
        pass
    return n


def _booster_target_slot(w):
    try:
        import booster_control as _bc
        if _bc.is_booster_worker(w):
            lim = int(_bc.effective_slot_limit(w))
            if lim > 1:
                base = _bc.family(w) or w
                if len(_live_doing(base)) < 1:
                    return base
                for s in _bc.slot_folders(base)[1:lim]:
                    if len(_live_doing(s)) == 0:
                        return s
    except Exception:
        pass
    return w


def _screen_owner_map():
    """화면 파일 → 화면 주인. team_registry.screen_owners_draft 가 정본이다(261216-68)."""
    try:
        reg = json.loads((BASE.parent / "team_registry.json").read_text(encoding="utf-8"))
    except Exception:
        try:
            reg = json.loads(pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/team_registry.json").read_text(encoding="utf-8"))
        except Exception:
            return {}
    screens = ((reg.get("screen_owners_draft") or {}).get("screens") or {})
    out = {}
    # 2026-12-16: 화면 주인표의 옛 이름(keyring_4)을 team_registry 에서 직접 고쳤다.
    # 이제 owner 칸을 그대로 쓴다(메모 우회 없음).
    for k, v in screens.items():
        own = str((v or {}).get("owner") or "").strip()
        if not own:
            continue
        kl = k.lower()
        # 짧은 영문 단어(team·invest·study)를 부분일치로 쓰면 본문의 아무 영문에도 걸린다.
        # 파일 이름 꼴과 한글 낱말만 쓴다(261216-68 실측: '타이머' 티켓이 'team' 에 걸렸다).
        if "music" in kl or "음악" in k:
            out.update({"music.html": own, "뮤직앱": own, "음악": own, "뮤직": own})
        elif "study" in kl or "학습" in k or "공부" in k:
            out.update({"study.html": own, "공부앱": own, "학습": own, "공부": own})
        elif "invest" in kl or "투자" in k:
            out.update({"invest.html": own, "투자": own})
        elif "collab" in kl or "협업" in k:
            out.update({"collab.html": own, "collab.js": own, "협업관제": own})
        elif "index" in kl or "team" in kl or "홈" in k:
            out.update({"index.html": own, "팀보드": own, "홈": own})
    return out


def _owner_of_ticket(txt, fname):
    """티켓이 화면 파일을 지목하면 그 화면 주인, 구조·문서면 피클3·뮤즈2, 아니면 빈 값(공용 풀)."""
    # 261222-ASSIGN-ROLE1 역할표 통합: role_assign cron 중복 배정기 은퇴
    try:
        import role_assign as _ra
        _own, _why = _ra.role_of(_ra.parse_fm(txt), fname)
        if _own:
            return _own, _why
    except Exception:
        pass
    scr = _screen_owner_map()
    # 제목(첫 12줄의 title)을 먼저 본다. 본문 전체를 보면 다른 화면 이름이 섞여 잘못 걸린다.
    head = "\n".join(txt.splitlines()[:14])
    hit = None
    for key, own in scr.items():
        if key and (key in fname or key in head):
            hit = own
            break
    if hit:
        return hit, "화면 주인"
    # 구조·문서 쪽은 피클3·뮤즈2가 번갈아 맡는다(단, manual_only면 제외).
    if any(k in txt for k in ("문서", "구조", "설계", "지침", "README", "SOUL", "문서화")):
        try:
            _p3 = json.loads((pathlib.Path.home() / ".hermes/worker_status/pickle_3.json").read_text(encoding="utf-8"))
            if _p3.get("manual_only") is True or str(_p3.get("manual_only") or "").strip().lower() in ("true", "1", "yes"):
                return "muse_2", "구조·문서"
        except Exception:
            pass
        seq = int(time.time() // 3600) % 2
        return ("pickle_3", "muse_2")[seq], "구조·문서"
    return "", ""


def _continuity_owner(txt, fname):
    """신규 티켓 명명·연속 배정 (2026-12-22): 같은 프로젝트 직전 완료자."""
    try:
        import sys as _s
        _s.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
        import ticket_naming as _tn
        _pk = _tn.project_key(_tn.parse_fm(txt), fname)
        if not _pk:
            return "", ""
        _idx = globals().get("_CONT_INDEX")
        if _idx is None:
            _idx = _tn.completer_index(str(BASE))
            globals()["_CONT_INDEX"] = _idx
        _hit = _idx.get(_pk)
        if _hit:
            return _hit[0], "프로젝트 연속:%s 직전 완료자" % _pk
    except Exception:
        pass
    return "", ""


def fill_unassigned_owners(actions):
    """대기인데 owner 가 any 인 티켓에 담당을 자동으로 채운다(261216-68, 지우님 승인 05:50).

    발행 뒤 5분이 지나도 owner 가 any 로 남은 티켓만 본다(방금 만든 것은 두고 본다).
    화면 파일은 화면 주인, 구조·문서는 피클3·뮤즈2, 나머지는 지금 빈 일꾼 하나에 붙인다.
    이미 누가 진행중이거나 다른 조건(휴먼·한도)으로 못 받는 사람은 고르지 않는다.
    """
    try:
        now_ts = time.time()
        ready_names = [w for w in (LIGHT_WORKERS + HEAVY_WORKERS) if _worker_ready(w)]
        picked = []
        for f in sorted(WAIT.glob("*.md")):
            txt = safe_read(f)
            if txt is None:
                continue
            # 2026-12-20 공장점검: frontmatter 없는 문서(제안함 원문 유래)는 큐가 id/status 를 못 읽는다.
            #   여기에 담당 키를 붙이면 블록 밖에 느슨한 키가 남아 대시보드 빈 행이 된다
            #   (실측: 진행중/조율팀/2026-12-19_queue_board_적응형문_...md).
            if not txt.lstrip('\r\n').startswith('---'):
                actions.append("owner_fill_skip_nofm:" + f.name[:24])
                continue
            if not re.search(r'(?m)^owner:\s*"?any"?\s*$', txt):
                continue
            # 261219-979: 완료·취소로 닫힌 번호의 사본은 다시 담당을 붙이지 않는다.
            _m_self_fill = re.match(_TID_FILE_RE, f.name)
            if _m_self_fill and _m_self_fill.group(1) in done_ids:
                continue
            # 5분 안에 만든 티켓은 건드리지 않는다
            try:
                if now_ts - f.stat().st_mtime < 300:
                    continue
            except OSError:
                continue
            # 261217-12: 이 길만 공용 문지기를 안 거쳐 보류·재개일 전·총괄팀 결정
            # 티켓에 담당을 붙이고 있었다(261216-62·87·316·321·322, 261217-01·04).
            try:
                if _prep_gate_block(txt):
                    continue
            except Exception:
                pass
            own, why = _continuity_owner(txt, f.name)
            if not own:
                own, why = _owner_of_ticket(txt, f.name)
            if own and _is_dead_retired_worker(own):
                own = ""   # 261216-321: 화면 주인표에 죽은 이름이 남아 있으면 공용 풀로 연다
            if own and _is_hermes_worker(own) and not _hermes_allowed_txt(txt):
                own = ""   # 261217-12: 헤르메스는 선작업만 맡는다
            if own:
                # 261218-RC01 P0-2: 화면 주인이라도 지금 받을 수 없는 사람(휴먼·한도·조용함)에게는 배정하지 않는다.
                # worker_verdict 기준(빈손·최근 활동)으로 확인 — 한도 가득 찬 담당자에게 넘기던 길을 닫는다.
                try:
                    if not _worker_ready(own):
                        actions.append("owner_fill_skip_unready:%s->%s" % (f.name[:24], own))
                        if why.startswith("프로젝트 연속"):
                            continue  # 직전 완료자가 받을 때까지 미룸(남는사람 금지)
                        own = ""
                except Exception:
                    pass
            if not own:
                # 남는 사람: 지금 실제로 들고 있는 티켓이 없고 받을 수 있는 사람 하나
                for w in ready_names:
                    if _is_hermes_worker(w) and not _hermes_allowed_txt(txt):
                        continue   # 261217-12: 헤르메스는 본티켓 금지
                    if _live_doing(w):
                        continue   # 261218-RC01 P0-2: 폴더 .md 개수가 아니라 lease·최근 활동 기준 실제 점유만 본다
                    own, why = w, "남는 사람"
                    break
            if not own:
                continue
            # 261222-ASSIGN-ROLE1 담당 상한: 대기 자기몫+진행중 3건 이상이면 미룬다
            try:
                _cap_cache = globals().setdefault('_OWNER_CAP_CACHE', {})
                if own not in _cap_cache:
                    _n = 0
                    for _wf in WAIT.glob('*.md'):
                        _wt = safe_read(_wf) or ''
                        if re.search(r'(?m)^owner:\s*"?' + re.escape(own) + r'"?\s*$', _wt):
                            _n += 1
                    _dd = DOING / own
                    if _dd.is_dir():
                        _n += len([x for x in _dd.glob('*.md') if not x.name.startswith('.')])
                    _cap_cache[own] = _n
                if _cap_cache[own] >= 3:
                    actions.append('owner_fill_skip_cap:%s->%s' % (f.name[:24], own))
                    continue
                _cap_cache[own] += 1
            except Exception:
                pass
            t2 = re.sub(r'(?m)^owner:.*$', 'owner: "%s"' % own, txt, count=1)
            t2 = _fm_set(t2, "assigned_at", NOW_ISO)
            t2 = _fm_set(t2, "assigned_by", "supervisor")
            t2 = _fm_set(t2, "assign_reason", why)
            if safe_write(f, t2):
                actions.append("owner_fill:%s->%s" % (f.name[:24], own))
                picked.append((f.name[:40], own, why))
        return picked
    except Exception as e:
        actions.append("owner_fill_err:" + str(e)[:60])
        return []


def _relay_one(w, ready):
    """빈 일꾼 w 에게 일감 1개를 직접 넘긴다. 예약된 다음 일이 있으면 우선 넘기고, 파일 충돌을 피한다(261213-88)."""
    if _is_dead_retired_worker(w):
        actions.append("skip_retired:" + str(w))
        return
    # 뮤즈1·2는 대기 티켓이 10개 이상 쌓였을 때만 보조로 처리한다.
    if w in ("muse", "muse_2") and len([x for x in WAIT.glob("*.md") if not x.name.startswith(".")]) < 10:
        actions.append("skip_muse_wait_under_10:" + w)
        return
    wdir = DOING / w
    # 261218-RC01 P0-2: 폴더 .md 개수가 아니라 지금 실제로 잡고 있는 티켓(lease·최근 활동·worker_verdict working)만 슬롯으로 센다.
    # 261220: 부스터 ON(load_gate 통과)일 때 키링 가족 병렬 슬롯 상한(최대 3) 적용. OFF면 1.
    _limit = _booster_limit_for(w)
    _have = _family_live_doing(w)
    if _have >= _limit:
        actions.append("skip_slots_full:%s=%d/%d" % (w, _have, _limit))
        return
    _slot_w = w
    if _limit > 1:
        _slot_w = _booster_target_slot(w)
        if _slot_w != w:
            wdir = DOING / _slot_w
            wdir.mkdir(parents=True, exist_ok=True)
    if not _worker_ready(w):
        actions.append("skip_unready:" + w)
        return
    wdir.mkdir(parents=True, exist_ok=True)
    # 261216-100: 내가 이미 든 파일도 충돌로 본다(같은 화면 두 장 동시 금지).
    busy_targets = _active_conflict_targets()
    reserves = _load_next_reserves()
    if w in reserves:
        rinfo = reserves.pop(w)
        _save_next_reserves(reserves)
        rf = WAIT / str(rinfo.get("file") or "")
        if rf.exists():
            rtxt = safe_read(rf) or ""
            if _is_banned_for(rtxt, w) or _recently_handed(rf, w):
                actions.append("skip_reserved_banned:" + rf.name[:24])
            elif _resume_blocked(rtxt):
                actions.append("skip_reserved_resume:" + rf.name[:24])
            elif not (_ticket_targets(rf.name, rtxt) & busy_targets):
                m_own = re.search(r'(?m)^owner:\s*"?([^"\s]+)"?\s*$', rtxt)
                rown = m_own.group(1) if m_own else "any"
                if _hand_off(w, rf, rtxt, rown):
                    for idx, item in enumerate(ready):
                        if item[1].name == rf.name:
                            ready.pop(idx)
                            break
                    # 261214-99: 예약 길도 실제 자리 확인 뒤에만 진행중이라 알린다.
                    if (DOING / w / rf.name).exists():
                        post_event(w, f"총괄팀 예약 이어받기: {rf.name}",
                                   f"예약된 다음 일 {rf.name}을(를) {w}에게 바로 넘겼습니다. 진행중/{w}/ 에서 바로 시작해 주세요.")
                    else:
                        post_event(w, f"총괄팀 배정 불확실: {rf.name}",
                                   f"{rf.name}을(를) {w}에게 넘기려 했지만 진행중/{w}/ 에서 확인되지 않았습니다. 대기 폴더를 다시 확인해 주세요.")
                    actions.append(f"handoff_reserved:{w}<-{rf.name[:24]}")
                    return
    for want in (w, "any"):
        _cands = []
        for i, (prio, f, txt, own) in enumerate(ready):
            if own != want:
                continue
            if _is_banned_for(txt, w):
                continue
            if w in SUPPORT_WORKERS and any(x.startswith("needs_strong:") and "1" in x for x in txt.splitlines()):
                continue
            if _recently_handed(f, w):
                continue
            _tgts = _ticket_targets(f.name, txt)
            if _tgts & busy_targets:
                continue  # 같은 파일·화면은 한 명만
            if not f.exists() or f.parent.name != "대기":
                continue
            _mkey = module_key_of(sorted(_tgts)[0]) if _tgts else ""
            _cands.append({"idx": i, "prio": prio, "f": f, "txt": txt, "own": own, "module_key": _mkey})
        if not _cands:
            continue
        _smap = _load_streak_map()
        _wstate = dict(_smap.get(w) or {})
        _ordered = []
        _used_idx = set()
        _rem = list(_cands)
        while _rem:
            _ws_copy = dict(_wstate)
            _picked = pick_next_ticket(_ws_copy, _rem)
            if not _picked:
                break
            _ordered.append(_picked)
            _used_idx.add(_picked["idx"])
            _rem = [c for c in _rem if c["idx"] not in _used_idx]
        for _cand in _ordered:
            i, f, txt, own = _cand["idx"], _cand["f"], _cand["txt"], _cand["own"]
            if not _hand_off(_slot_w, f, txt, own):
                continue  # 한 건 실패로 빈손 배정 전체를 멈추지 않는다
            ready.pop(i)
            pick_next_ticket(_wstate, [_cand])
            _smap[w] = _wstate
            _save_streak_map(_smap)
            # 261214-94: 옮긴 뒤 정말 진행중 폴더에 있는지 확인하고 알린다.
            _landed = (DOING / _slot_w / f.name).exists()
            if _landed and _have:
                actions.append("slot_used:%s=%d" % (_slot_w, _have + 1))
            if _landed:
                post_event(_slot_w, f"총괄팀 동적 배정: {f.name}",
                           f"총괄팀이 {f.name}을(를) {_slot_w}에게 직접 넘겼습니다. 이미 진행중/{_slot_w}/ 에 있으니 다시 선점하지 말고 바로 시작해 주세요.")
            else:
                post_event(_slot_w, f"총괄팀 배정 불확실: {f.name}",
                           f"{f.name}을(를) {_slot_w}에게 넘기려 했지만 진행중/{_slot_w}/ 에서 확인되지 않았습니다. 대기 폴더를 다시 확인해 주세요.")
            actions.append(f"handoff:{_slot_w}<-{f.name[:24]}")
            return


def _support_no_record_alert():
    # 배정 뒤 10분 넘게 진행 기록이 없으면 바로 알린다(같은 티켓 1시간에 한 번)
    import time as _t
    state_f=pathlib.Path.home()/".hermes/state/support_no_record.json"
    try: state=json.loads(state_f.read_text())
    except Exception: state={}
    now=_t.time(); changed=False
    names={"hermes":"헤르메스","hermes_2":"헤르메스2","queing":"큐잉1","queing_2":"큐잉2","queuing_3":"큐잉3"}
    for w in (SUPPORT_WORKERS + HEAVY_WORKERS):  # 개선3: 확정 배정 뒤 시작 확인은 전원
        for f in (DOING/w).glob("*.md") if (DOING/w).exists() else []:
            txt=safe_read(f) or ""
            m=re.search(r"(?m)^assigned_at:\s*([^\n]+)",txt)
            age=None
            if m:
                try:
                    dt=datetime.datetime.fromisoformat(m.group(1).strip().strip('"').replace("Z","+00:00"))
                    if dt.tzinfo is None: dt=dt.replace(tzinfo=datetime.timezone(datetime.timedelta(hours=9)))
                    age=(datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))-dt).total_seconds()/60
                except Exception: pass
            if age is None or age<10: continue
            # 배정 뒤 파일이 바뀌었으면 기록이 있는 것으로 본다
            try:
                if now-f.stat().st_mtime < age*60-60: continue
            except OSError: continue
            key=w+":"+f.name
            if now-state.get(key,0)<3600: continue
            state[key]=now; changed=True
            post_event(w,"지원팀 진행 기록 없음: "+f.name, names.get(w,w)+"님이 맡은 일이 배정 뒤 기록 없이 이어지고 있어요. 확인을 시작했으면 한 줄 기록을 먼저 남겨 주세요. 막혔으면 막힌 이유와 결정할 사람을 적어 주세요.")
            actions.append("support_no_record:"+w)
    if changed:
        try:
            state_f.parent.mkdir(parents=True,exist_ok=True); state_f.write_text(json.dumps(state,ensure_ascii=False))
        except OSError: pass
_support_no_record_alert()
try:
    subprocess.run(["python3", str(pathlib.Path.home()/".hermes/scripts/queue_integrity.py")], timeout=50, capture_output=True)
    subprocess.run(["python3", str(pathlib.Path.home()/".hermes/scripts/prework_supply.py")], timeout=50, capture_output=True)
    subprocess.run(["python3", str(pathlib.Path.home()/".hermes/scripts/ack_tracker.py")], timeout=20, capture_output=True)
except Exception:
    pass
# 261219-477 ④: 지정 담당자가 2회 연속 받을 수 없으면(휴먼·한도·포화) 같은 팀 가용자나 any 로 폴백한다.
FALLBACK_STATE = pathlib.Path(os.path.expanduser("~/.hermes/state/supervisor_owner_fallback.json"))


def _is_designated_owner_ticket(txt):
    """감독관 자동 배정(assigned_by=supervisor)이 아닌 지정 담당/인수인계 티켓인지 판별."""
    def _fm(k):
        mm = re.search(r'(?m)^%s:\s*"?([^"\n]*)"?\s*$' % re.escape(k), txt)
        return mm.group(1).strip() if mm else ""
    if _fm("owner_fixed").lower() in ("1", "true", "yes", "y"):
        return True
    if _fm("no_owner_fallback").lower() in ("1", "true", "yes", "y"):
        return True
    _fb = _fm("fallback_owner").lower()
    if _fb and _fb not in ("any", "미정", "none", "null"):
        return True
    if _fm("handoff_at") or _fm("handoff_reason"):
        return True
    if _fm("assigned_by").lower() != "supervisor":
        return True
    return False


def _owner_fallback(actions):
    """지정 담당자가 연속 2회 못 받으면 담당을 같은 팀 가용자 또는 any 로 바꾼다(단, 지정·인수인계 담당은 유지)."""
    try:
        state = json.loads(FALLBACK_STATE.read_text(encoding="utf-8"))
    except Exception:
        state = {}
    if not isinstance(state, dict):
        state = {}
    changed = False
    rot = _in_rotation(HEAVY_WORKERS + LIGHT_WORKERS)
    try:
        avail = [w for w in rot if _worker_ready(w) and not _live_doing(w)]
    except Exception:
        avail = []
    for f in sorted(WAIT.glob("*.md")):
        if f.name.startswith("."):
            continue
        txt = safe_read(f)
        if txt is None:
            continue
        m = re.search(r'(?m)^owner:\s*"?([^"\s]+)"?\s*$', txt)
        if not m:
            continue
        own = m.group(1)
        if own == "any" or own not in rot:
            continue
        if _is_designated_owner_ticket(txt):
            if state.pop(f.name, None) is not None:
                changed = True
            continue
        key = f.name
        try:
            ok = _worker_ready(own) and not _live_doing(own)
        except Exception:
            ok = False
        if ok:
            if state.pop(key, None) is not None:
                changed = True
            continue
        state[key] = int(state.get(key, 0)) + 1
        changed = True
        if state[key] < 2:
            continue
        same = [w for w in avail if (w in SUPPORT_WORKERS) == (own in SUPPORT_WORKERS) and w != own]
        new = same[0] if same else "any"
        t2 = re.sub(r'(?m)^owner:.*$', 'owner: "%s"' % new, txt, count=1)
        t2 += "\n- %s owner 폴백: %s → %s (2회 연속 받을 수 없음)\n" % (NOW_ISO, own, new)
        if safe_write(f, t2):
            actions.append("owner_fallback:%s->%s" % (f.name[:24], new))
            state.pop(key, None)
    if changed:
        try:
            FALLBACK_STATE.parent.mkdir(parents=True, exist_ok=True)
            FALLBACK_STATE.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
        except OSError:
            pass


try:
    _owner_fallback(actions)
except Exception as _e_of:
    actions.append("owner_fallback_err:" + str(_e_of)[:60])
for w in LIGHT_WORKERS:
    _relay_one(w, ready_light)
for w in HEAVY_WORKERS:
    _relay_one(w, ready_heavy)
update_next_reservations(ready_heavy, ready_light)
try:
    fill_unassigned_owners(actions)
except Exception:
    pass
try:  # 261219-918: 유휴 일꾼 + P0 ready 대기 티켓 → 즉시 깨우기(0토큰, 5분 스로틀)
    import zero_routines as _zr
    _ip = _zr.pump_idle_p0(apply=True)
    if _ip.get("woken"):
        actions.append("idle_p0_pump:" + ",".join(_ip["woken"]))
except Exception as _e_ip:
    actions.append("idle_p0_pump_err:" + str(_e_ip)[:50])

# 6. Auto-map unmapped 261213-NN tickets into 번호매핑.md
if MAP_FILE.exists():
    _map_txt = safe_read(MAP_FILE)
    lines = (_map_txt or "").rstrip().splitlines()
    existing_text = "\n".join(lines)
    max_seq = 1
    for l in lines:
        mm = re.search(r"#(\d+)", l)
        if mm:
            max_seq = max(max_seq, int(mm.group(1)))
    added = []
    for sub in (WAIT, DOING, HOLD):
        for f in sorted(sub.rglob("26121[3-9]-*.md")) + sorted(sub.rglob("2612[0-9][0-9]-*.md")):
            m = re.search(_TID_ANY_RE, f.name)
            if m and m.group(1) not in existing_text:
                max_seq += 1
                rel = f.relative_to(BASE)
                lines.append(f"| #{max_seq} | {m.group(1)} | {rel} |")
                existing_text += "\n" + m.group(1)
                added.append(f"#{max_seq}")
    if added:
        if safe_write(MAP_FILE, "\n".join(lines) + "\n"):
            actions.append("mapped:" + ",".join(added))

# 7. Wake hermes-worker if any waiting & load < 10.0
load1 = os.getloadavg()[1]  # 261224 GATEFIX: load5
if False and load1 < 10.0 and ready_light:
    st = subprocess.run(["systemctl", "--user", "is-active", "hermes-worker.service"], capture_output=True, text=True, timeout=60)
    if st.stdout.strip() != "active":
        subprocess.run(["systemctl", "--user", "start", "--no-block", "hermes-worker.service"], check=False, timeout=60)
        actions.append("woke:hermes-worker")


# 8. Self-heal failed user services (auto-reset/restart, 같은 유닛은 1시간에 1번만)
#   2026-12-15 키링2(261215-03): 예전에는 실패한 유닛을 매 회차(2분)마다 무조건 restart 했다.
#   zero-token-ops.service 가 NameError 로 계속 실패하는 동안 이 복구가 2분마다 재시작을 걸어
#   "4분 간격 반복 청소"처럼 보이는 무한 루프를 만들었다. 그래서 같은 유닛은 1시간에 한 번만
#   재시작하고, 그 사이에는 손대지 않고 기록만 남긴다(원인을 고칠 시간을 준다).
SELF_HEAL_STATE = "/home/fred9303/.hermes/hq/self_heal_state.json"
SELF_HEAL_COOLDOWN_SEC = 3600
try:
    _hs = {}
    try:
        if os.path.exists(SELF_HEAL_STATE):
            _hs = json.loads(open(SELF_HEAL_STATE, encoding='utf-8').read() or "{}")  # 261221 branchC: safe_read needs Path, str always raised, cooldown dead
    except Exception:
        _hs = {}
    _now_ts = time.time()
    _hs_changed = False
    f_out = subprocess.run(["systemctl", "--user", "--failed", "--no-legend", "--plain"], capture_output=True, text=True, timeout=5)
    for line in f_out.stdout.splitlines():
        unit = line.split()[0] if line.split() else ""
        if not (unit and unit.endswith(".service")):
            continue
        # 261221 branchC: timer oneshot restart repeats same failure + alert spam; leave to next timer run
        if os.path.exists(os.path.expanduser(f"~/.config/systemd/user/{unit[:-8]}.timer")):
            actions.append(f"self_heal_skip_timer_oneshot:{unit}")
            continue
        last = float(_hs.get(unit, 0) or 0)
        if _now_ts - last < SELF_HEAL_COOLDOWN_SEC:
            actions.append(f"self_heal_skip_cooldown:{unit}")
            continue
        subprocess.run(["systemctl", "--user", "restart", "--no-block", unit], check=False, timeout=60)
        _hs[unit] = _now_ts
        _hs_changed = True
        actions.append(f"self_heal:{unit}")
        push_ntfy("N100 자동 복구", f"{unit} 재시작 실행")
    if _hs_changed:
        try:
            os.makedirs(os.path.dirname(SELF_HEAL_STATE), exist_ok=True)
            with open(SELF_HEAL_STATE, "w", encoding="utf-8") as _f:
                json.dump(_hs, _f, ensure_ascii=False)
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
except Exception as _io_exc:
    print(f"[io_warn] {_io_exc}", file=sys.stderr)

# 9. 조율 통합(261213-87): 다시 알림은 여기서, 5분 확인은 필요할 때만
run_queue_renotify()
run_5min_review_if_needed()

# 261217-113: 병목 가드 — 헛수고 선작업 정리·긴 작업 이름표·브릿지 502 한 줄
try:
    if _bsup is not None:
        _bsup_out = _bsup.run_supervisor_guard(actions, post_event)
        actions.append("bottleneck_guard:" + str(_bsup_out.get("moved_prework", 0)))
except Exception as _e_bs:
    actions.append("bottleneck_guard_err:" + str(_e_bs)[:60])

print("SUPERVISOR_OK", actions if actions else "clean")


# AUTO_WORK_DISCOVERY_HOOK (2026-12-14): 대기열 5건 미만일 때 무토큰으로 명백한 수리 일감만 자동 발굴(최대 3건, 6시간 쿨다운)
def auto_discover_work():
    import json as _j, subprocess as _sp, urllib.request as _ur, pathlib as _pl, time as _tm
    Q = _pl.Path("/home/fred9303/.hermes/local_queue/백로그_큐")
    WAIT = Q / "대기"
    wait_cnt = len(list(WAIT.glob("*.md")))
    if wait_cnt >= 5:
        return "skip_wait_enough"

    stamp = _pl.Path("/home/fred9303/.hermes/state/auto_discover_last.txt")
    stamp.parent.mkdir(parents=True, exist_ok=True)
    now = _tm.time()
    if stamp.exists():
        try:
            if now - float(stamp.read_text().strip()) < 6 * 3600:
                return "skip_cooldown"
        except Exception:
            pass

    existing = " ".join(f.name for d in (WAIT, Q / "진행중") if d.exists() for f in d.glob("*.md"))
    candidates = []

    # 1. Check web routes for non-200
    for route in ("/collab", "/music-app", "/study-app", "/invest-app", "/aptech"):
        try:
            code = _ur.urlopen(f"http://127.0.0.1:8082{route}", timeout=4).getcode()
        except Exception as e:
            code = getattr(e, "code", 0)
        if code != 200 and route.strip("/") not in existing:
            candidates.append((f"웹 경로 {route} 응답 오류({code}) 수리", f"http://127.0.0.1:8082{route} 요청이 HTTP {code}를 반환한다. 원인을 찾아 200 OK로 복구한다.", "heavy"))

    # 2. Check recent 500/Traceback in hermes-dashboard-web
    err_log = _sp.getoutput("journalctl --user -u hermes-dashboard-web.service --since '2 hours ago' --no-pager | rg -N 'Traceback|500 Internal' | tail -n 3")
    if err_log.strip() and "대시보드_오류로그" not in existing:
        candidates.append(("대시보드 최근 오류 로그 수리", f"최근 2시간 내 대시보드 오류 로그가 감지됐다:\\n```\\n{err_log[:400]}\\n```\\n원인을 찾아 수정하고 dev-check로 확인한다.", "heavy"))

    # 3. Large >120KB python/js files in dashboard not yet queued
    dash = _pl.Path("/home/fred9303/.hermes/services/runtime/dashboard")
    for p in sorted(dash.rglob("*")):
        if p.suffix in (".py", ".js") and "backups" not in p.parts and "node_modules" not in p.parts:
            if p.stat().st_size > 120 * 1024 and p.stem not in existing:
                candidates.append((f"대형 파일 {p.name}({p.stat().st_size//1024}KB) 모듈 정리", f"{p} 파일이 {p.stat().st_size//1024}KB로 비대하다. 중복·미사용 코드를 정리하거나 작은 모듈로 안전 분리한다.", "heavy"))
                break

    created = 0
    qb = "/home/fred9303/.hermes/scripts/queue_board.py"
    for title, desc, tier in candidates[:3]:
        tid = f"auto_disc_{_tm.strftime('%y%m%d_%H%M')}_{created+1}"
        cmd = ["python3", qb, "add", "--allow-machine-id", "--id", tid, "--title", title, "--owner", "any", "--size", ("작음" if tier=="light" else "큼"), "--priority", "2", "--content", desc]
        r = _sp.run(cmd, capture_output=True, text=True, timeout=15)
        if r.returncode == 0:
            created += 1

    if created > 0:
        stamp.write_text(str(now))
    return f"discovered({created})"

print('AUTO_DISC:', auto_discover_work())


# COORD_UNIFIED_HOOK (2026-12-14): 가사 자동 분리 + muse_autochain 통합 실행
def _coord_unified_cleanup():
    import shutil as _sh, subprocess as _sp, pathlib as _pl
    Q = _pl.Path("/home/fred9303/.hermes/local_queue/백로그_큐")
    ARC = Q / "아카이브" / "가사_자동"
    ARC.mkdir(parents=True, exist_ok=True)
    for sub in ("대기", "진행중"):
        d = Q / sub
        if d.exists():
            for f in d.glob("*auto_lyr*"):
                try:
                    _sh.move(str(f), str(ARC / f.name))
                except Exception:
                    pass
    try:
        _sp.run(["/usr/bin/python3", "/home/fred9303/.hermes/scripts/muse_autochain.py"], timeout=20, check=False, stdout=_sp.DEVNULL, stderr=_sp.DEVNULL)
    except Exception:
        pass

_coord_unified_cleanup()


# SUPPORT_REPLENISH_HOOK (2026-12-14): 지원팀 네 명이 빈손이고 맡을 조사·문서 일이 없으면
# 사람마다 읽기 전용 조사 일 1건을 보충한다(12시간 주기, 폴더·파일 명시).
def replenish_support_if_empty():
    import subprocess as _sp, pathlib as _pl, time as _tm, re as _re
    Q = _pl.Path("/home/fred9303/.hermes/local_queue/백로그_큐")
    WAIT = Q / "대기"; DOING = Q / "진행중"
    support = _in_rotation(["hermes", "hermes_2", "queing", "queing_2"])
    names = {"hermes": "헤르메스", "hermes_2": "헤르메스2", "queing": "큐잉1", "queing_2": "큐잉2"}
    jobs = {
        "hermes": ("이름 표기 검수 조사", "대시보드와 공유 문서에서 옛 이름 표기가 남은 자리와 건수를 세어 목록으로 남긴다"),
        "hermes_2": ("답장 흐름 검수 조사", "협업 화면과 서버에서 답장 흐름이 보이는 자리와 건수를 세어 목록으로 남긴다"),
        "queing": ("대기 티켓 모양 검수 조사", "대기 티켓에서 확인할 폴더와 파일이 빠진 건수를 세어 목록으로 남긴다"),
        "queing_2": ("완료 증거 검수 조사", "최근 완료 기록에서 증거 자리와 건수가 빠진 건수를 세어 목록으로 남긴다"),
    }
    waiting = []
    for f in WAIT.glob("*.md"):
        # 261219-fix: 스캔 도중 다른 일꾼이 선점해 파일이 사라지면 FileNotFoundError 로
        # 서비스 전체가 죽었다(24시간 5회). 읽기 실패는 그 티켓만 건너뛴다.
        try:
            txt = f.read_text(encoding="utf-8", errors="ignore")[:1200]
        except OSError:
            continue
        m = _re.search(r'(?m)^owner:\s*"?([^"\s]+)', txt)
        waiting.append((f.name, m.group(1) if m else ""))
    light_kw = ("조사", "검수", "확인", "점검", "문서", "목록", "정리", "측정", "요약")
    added = []
    for w in support:
        wdir = DOING / w
        if wdir.exists() and any(wdir.glob("*.md")):
            continue
        if any(own == w or (own == "any" and any(k in fn for k in light_kw)) for fn, own in waiting):
            continue
        stamp = _pl.Path("/home/fred9303/.hermes/state/support_replenish_" + w + ".txt")
        now = _tm.time()
        if stamp.exists():
            try:
                if now - float(stamp.read_text().strip()) < 12 * 3600:
                    continue
            except Exception:
                pass
        title, desc = jobs[w]
        tid = "support_" + w + "_" + _tm.strftime("%y%m%d_%H%M")
        content = desc + ". 코드는 고치지 말고 읽기 전용으로 확인한다.\n\n## 지원팀 확인 자리\n- 탐색 대상 폴더: /home/fred9303/.hermes/services/runtime/dashboard\n- 탐색 대상 폴더: /mnt/nas_10tb/hermes/04_에이전트_협업/공유\n- 참고 파일: /home/fred9303/.hermes/services/runtime/dashboard/collab.html\n- 참고 파일: /home/fred9303/.hermes/services/runtime/dashboard/server.py\n- 확인할 것: 실제로 확인한 자리와 건수와 증거를 진행 기록에 남긴다."
        r = _sp.run(["python3", "/home/fred9303/.hermes/scripts/queue_board.py", "add", "--allow-machine-id", "--id", tid, "--title", names[w] + " " + title, "--owner", w, "--priority", "2", "--size", "작음", "--content", content], capture_output=True, text=True, timeout=15)
        if r.returncode == 0:
            stamp.parent.mkdir(parents=True, exist_ok=True); stamp.write_text(str(now)); added.append(w)
    return "support_added(%s)" % ",".join(added) if added else "support_ok"
print('SUPPORT:', replenish_support_if_empty())


# INTAKE_BYPASS_HOOK_261214_49 (2026-12-15): 티켓을 만드는 코드가 queue_board.py add 를
# 거치지 않고 대기/에 .md 를 직접 쓰면 상한·출처별 상한·거름망이 통째로 빠진다.
# 10분에 한 번, add 표식이 없는 '새' 대기 티켓을 찾아 조율팀에 알린다(읽기 전용).
def check_intake_bypass():
    import subprocess as _sp, time as _tm
    stamp = _pl_b.Path("/home/fred9303/.hermes/state/intake_bypass_last.txt")
    now = _tm.time()
    try:
        if stamp.exists() and now - float(stamp.read_text().strip()) < 600:
            return "bypass_skip"
    except Exception:
        pass
    try:
        r = _sp.run(["/usr/bin/python3",
                     "/home/fred9303/.hermes/scripts/intake_bypass_check.py", "--event"],
                    capture_output=True, text=True, timeout=40)
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.write_text(str(now))
        return "bypass_rc%d" % r.returncode
    except Exception as e:
        return "bypass_err:%s" % str(e)[:30]


try:
    print('BYPASS:', check_intake_bypass())
except Exception:
    pass

# ==== 261220-BYP1 부산물 복리연동 호출 (1시간 스로틀, 0토큰) ====
def index_byproduct(ticket_id, summary, target_file='', evidence=''):
    # 색인후보 적재는 auto_queue_self_heal 단일 저장소로 위임(아래 동기화 훅).
    return {'status': 'delegated_to_sync', 'ticket_id': ticket_id}

def _byproduct_sync_hook():
    import subprocess as _sp_bp, time as _tm_bp
    if os.environ.get('BYPRODUCT_SYNC', '1') == '0':
        return 'byproduct_off'
    stamp = _pl_b.Path('/home/fred9303/.hermes/state/byproduct_sync_last.txt')
    try:
        if stamp.exists() and _tm_bp.time() - float(stamp.read_text().strip()) < 3600:
            return 'byproduct_skip'
    except Exception:
        pass
    try:
        r = _sp_bp.run(['/usr/bin/python3', '/home/fred9303/.hermes/scripts/auto_queue_self_heal.py', '--byproduct-sync'], capture_output=True, text=True, timeout=60)
        stamp.parent.mkdir(parents=True, exist_ok=True)
        stamp.write_text(str(_tm_bp.time()))
        return 'byproduct_rc%d' % r.returncode
    except Exception as e:
        return 'byproduct_err:%s' % str(e)[:30]

try:
    print('BYPRODUCT:', _byproduct_sync_hook())
except Exception:
    pass
