#!/usr/bin/env python3
import re, sys
from datetime import datetime
from pathlib import Path
from collections import defaultdict

RANK_MAP = {
    "협업관제_큐구조": ("1순위 · 바닥 공사", "장부·번호·실시간 통신이 먼저 굳어야 나머지 앱이 안 꼬여요"),
    "유튜브_5년수집": ("1.5순위 · 동시 병행", "바닥 공사랑 파일이 안 겹쳐서 밤새 무토큰으로 자료를 쌓아요"),
    "공부앱": ("2순위 · 가족 앱", "아내분 부산교통공사 시험(기계의 진리·철도왕) 실사용 개선"),
    "투자앱_자료수집": ("2순위 · 가족 앱", "차트·시그널·뉴스 교차검증을 투자앱에 올리는 작업"),
    "음악_교번_기타앱": ("2순위 · 가족 앱", "음악 커버·교번 0에러 등 생활 앱 다듬기"),
}


q = Path.home() / ".hermes/local_queue/백로그_큐"
prio_rank = {"P0": 0, "0": 0, "1": 0, "P1": 1, "2": 2, "P2": 2, "3": 3, "5": 5}


def summarize_folder(target):
    base = q / target
    groups = defaultdict(list)
    if not base.is_dir():
        return 0, groups
    files = list(base.rglob("*.md")) if target in ("진행중", "완료") else list(base.glob("*.md"))
    for p in sorted(files):
        txt = p.read_text(encoding="utf-8", errors="replace")[:1200]
        m_id = re.search(r'^id:\s*"?([^\n"]+)"?', txt, re.M)
        m_ti = re.search(r'^title:\s*"?([^\n"]+)"?', txt, re.M)
        m_pr = re.search(r'^priority:\s*(\S+)', txt, re.M)
        m_pj = re.search(r'^project:\s*"?([^\n"]+)"?', txt, re.M)
        tid = m_id.group(1).strip() if m_id else p.stem
        title = m_ti.group(1).strip() if m_ti else p.stem
        prio = m_pr.group(1).strip().strip('"') if m_pr else "9"
        proj = m_pj.group(1).strip() if m_pj else "기타/미분류"
        groups[proj].append((prio, tid, title))
    return sum(len(v) for v in groups.values()), groups


def _qdb_counts():
    try:
        _sdir = str(Path(__file__).resolve().parent)
        if _sdir not in sys.path:
            sys.path.insert(0, _sdir)
        import qdb_query
        return qdb_query.counts_all()
    except Exception:
        return {}


def sync_status_doc():
    now = datetime.now().strftime("%Y-%m-%d %H:%M KST")
    counts = {}
    all_groups = {}
    qdb_c = _qdb_counts()
    for fo in ("대기", "진행중", "보류", "제안함"):
        cnt, gr = summarize_folder(fo)
        counts[fo] = int(qdb_c.get(fo, 0)) if qdb_c else cnt
        all_groups[fo] = gr
    lines = [
        "# 01. 프로젝트별 작업 현황 (0토큰 자동 갱신)",
        "",
        f"- 갱신 시각: {now}",
        f"- 전체 현황: 대기 {counts['대기']}건 · 진행중 {counts['진행중']}건 · 보류 {counts['보류']}건 · 제안함 {counts['제안함']}건",
        "",
    ]
    for fo in ("진행중", "대기", "보류"):
        lines.append(f"## {fo} ({counts[fo]}건)")
        for proj, items in sorted(all_groups[fo].items(), key=lambda x: -len(x[1])):
            items.sort(key=lambda x: prio_rank.get(x[0], 9))
            lines.append(f"### {proj} ({len(items)}건)")
            for prio, tid, title in items[:10]:
                lines.append(f"- [{prio}] {tid}: {title}")
        lines.append("")
    body = "\n".join(lines)
    for dest in (
        Path.home() / ".hermes/data/최신_작업현황_구조/01_프로젝트별_작업현황.md",
        Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/최신_작업현황_구조/01_프로젝트별_작업현황.md"),
    ):
        try:
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(body, encoding="utf-8")
        except OSError:
            pass



def print_std_brief():
    import json as _json, urllib.request as _ur
    q_root = Path.home() / ".hermes/local_queue/백로그_큐"
    holders = {}
    for p in sorted((q_root / "진행중").rglob("*.md")):
        if p.name != "index.md":
            holders.setdefault(p.parent.name, []).append(p.name[:45])
    alive_names = []
    try:
        with _ur.urlopen("http://127.0.0.1:8082/api/worker-status", timeout=3) as r:
            wd = _json.loads(r.read().decode())
        ws = wd.get("workers", wd) if isinstance(wd, dict) else wd
        if isinstance(ws, dict):
            ws = list(ws.values())
        alive_names = [w.get("agent") or w.get("name") for w in ws if w.get("agent_pid_alive")]
    except Exception:
        pass
    print("[표준 4칸 브리핑 원재료]")
    print("실제 CPU 구동 중(pid_alive):", alive_names or "없음(모두 대기/휴식)")
    print("진행중 배정 건수:", len(holders), "명")


# --- 261222-LIVE-W2-GUARD: 스모크 1초 경보 + 실시간 결산 (0토큰) ---
import json as _json
import time as _time

def _redis_client():
    try:
        import redis as _redis
        return _redis.Redis(host="127.0.0.1", port=6379, socket_timeout=0.5, decode_responses=True)
    except Exception:
        return None

def _counter_key(kind, prefix="board"):
    return f"{prefix}:counter:{kind}:{datetime.now().strftime('%Y%m%d')}"

def record_event(kind, prefix="board"):
    """완료/오류 이벤트를 Redis 카운터에 실시간 누적한다."""
    r = _redis_client()
    if r is None:
        return None
    key = _counter_key(kind, prefix)
    n = r.incr(key)
    r.expire(key, 7 * 86400)
    r.publish("board:events", _json.dumps({"type": kind, "count": n, "ts": _time.time()}, ensure_ascii=False))
    return n

def smoke_fail(msg, prefix="board"):
    """스모크 깨짐 경보 발행 + 배포 차단 표시. 걸린 초를 돌려준다."""
    t0 = _time.time()
    r = _redis_client()
    if r is None:
        return None
    record_event("error", prefix)
    r.set(f"{prefix}:deploy:blocked", str(msg)[:200], ex=3600)
    r.publish("board:events", _json.dumps({"type": "smoke_fail", "msg": str(msg)[:200], "ts": _time.time()}, ensure_ascii=False))
    return _time.time() - t0

def smoke_clear(prefix="board"):
    r = _redis_client()
    return bool(r and r.delete(f"{prefix}:deploy:blocked"))

def morning_brief(prefix="board"):
    """밤사이 완료/오류 카운터로 1초 결산 한 줄을 만든다."""
    t0 = _time.time()
    r = _redis_client()
    if r is None:
        return "[아침 결산] Redis 없음 - 카운터 미확인"
    done = int(r.get(_counter_key("done", prefix)) or 0)
    err = int(r.get(_counter_key("error", prefix)) or 0)
    blocked = r.get(f"{prefix}:deploy:blocked") or ""
    line = f"[아침 결산] 완료 {done}건 · 오류 {err}건" + (f" · 배포 차단: {blocked}" if blocked else " · 배포 차단 없음")
    return line + f" ({_time.time()-t0:.3f}초)"

def guard_selftest():
    prefix = "board:test:guard"
    r = _redis_client()
    assert r is not None, "redis 없음"
    for k in r.keys(prefix + ":*"):
        r.delete(k)
    assert record_event("done", prefix) == 1
    assert record_event("done", prefix) == 2
    dt = smoke_fail("합성 스모크 실패", prefix)
    assert dt is not None and dt < 1.0, dt
    assert r.get(f"{prefix}:deploy:blocked")
    brief = morning_brief(prefix)
    assert "완료 2건" in brief and "오류 1건" in brief, brief
    assert smoke_clear(prefix)
    for k in r.keys(prefix + ":*"):
        r.delete(k)
    print(f"GUARD_SELFTEST PASS smoke_alert={dt:.3f}s brief={brief}")
    return 0


# --- 261222-87: 07:59 아침 브리핑 0토큰 통합 집계 (프로젝트·유튜브·교훈 1파일) ---
def _recent_files(base, limit=5):
    try:
        files=[f for f in Path(base).rglob("*") if f.is_file()]
    except OSError:
        return 0, []
    files.sort(key=lambda f: f.stat().st_mtime, reverse=True)
    return len(files), files[:limit]

def youtube_summary_lines():
    total, recent=_recent_files(Path.home()/".hermes/data/youtube_archive")
    lines=[f"## 유튜브 ({total}건 보관)"]
    lines += [f"- {f.name}" for f in recent] or ["- 보관 파일 없음"]
    return lines

def lesson_summary_lines():
    src=q/"성공레시피.json"
    try:
        data=_json.loads(src.read_text(encoding="utf-8"))
        recipes=data.get("recipes",[])
        lines=[f"## 교훈·성공레시피 ({data.get('count',len(recipes))}건, 갱신 {data.get('updated','')})"]
        for r in recipes[-3:]:
            lines.append(f"- {r.get('title','')[:80]}")
        return lines
    except Exception:
        return ["## 교훈·성공레시피", "- 성공레시피.json 읽기 실패"]

def integrated_morning_brief():
    """07:59 훅 진입점: 프로젝트·유튜브·교훈을 0토큰 1파일로 합쳐 최신_작업현황_구조에 갱신한다."""
    now=datetime.now().strftime("%Y-%m-%d %H:%M KST")
    counts={}; groups={}
    qdb_c = _qdb_counts()
    for fo in ("대기","진행중","보류","제안함"):
        cnt, groups[fo] = summarize_folder(fo)
        counts[fo] = int(qdb_c.get(fo, 0)) if qdb_c else cnt
    lines=["# 04. 아침 브리핑 통합 집계 (0토큰 자동 갱신)","",f"- 갱신 시각: {now}",f"- 프로젝트: 대기 {counts['대기']}건 · 진행중 {counts['진행중']}건 · 보류 {counts['보류']}건 · 제안함 {counts['제안함']}건",f"- {morning_brief()}",""]
    if brief_v2_enabled():
        try:
            snap = refresh_project_brief_snapshot() or {}
            nu = snap.get("need_user") or []
            lines.append(f"## 결정필요 (need_user {len(nu)}건)")
            if nu:
                for it in nu:
                    lines.append(f"- [{it.get('id','')}] {it.get('summary','')}")
            else:
                lines.append("- 없음")
            lines.append("")
            lines.append("## 7대 프로젝트 스냅샷 (2KB)")
            for code in PROJECT_CODES_046:
                p_info = (snap.get("projects") or {}).get(code) or {}
                chg = p_info.get("chg") or "변화 기록 없음"
                lines.append(f"- {code}: 완료 {p_info.get('done',0)} · 진행 {p_info.get('doing',0)} · 대기 {p_info.get('wait',0)} · ETA {p_info.get('eta','-')} | {chg}")
            lines.append("")
        except Exception:
            pass
    for fo in ("진행중","대기"):
        lines.append(f"## 프로젝트 {fo} 상위")
        for proj,items in sorted(groups[fo].items(),key=lambda x:-len(x[1]))[:5]:
            lines.append(f"- {proj}: {len(items)}건")
        lines.append("")
    lines += youtube_summary_lines()+[""]+lesson_summary_lines()+[""]
    body="\n".join(lines)
    written=[]
    for dest in (Path.home()/".hermes/data/최신_작업현황_구조/04_아침브리핑_통합.md",Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/최신_작업현황_구조/04_아침브리핑_통합.md")):
        try:
            dest.parent.mkdir(parents=True,exist_ok=True)
            dest.write_text(body,encoding="utf-8")
            written.append(str(dest))
        except OSError:
            pass
    return written, len(lines)


# --- 261223-CORE-046: 브리핑 업그레이드 3단 구조 (BRIEF_V2_046=0 롤백 · 0토큰 · <=2KB) ---
import os as _os

PROJECT_CODES_046 = ("STUDY", "INVEST", "WATCH", "SHIFT", "MUSIC", "DESIGN", "CORE")
SNAPSHOT_MAX_BYTES_046 = 2048
_NEED_USER_KEYS_046 = ("결정 필요", "결정필요", "지우님 결정", "지우님 승인", "승인 필요", "need_user")


def brief_v2_enabled():
    return _os.getenv("BRIEF_V2_046", "1") != "0"


def _hermes_root_046():
    env = _os.getenv("HERMES_HOME", "").strip()
    if env:
        return Path(env)
    real = Path("/home/fred9303/.hermes")
    if real.exists():
        return real
    return Path.home() / ".hermes"


def snapshot_path_046(out_path=None):
    if out_path:
        return Path(out_path)
    return _hermes_root_046() / "state" / "project_brief_snapshot.json"


def _queue_root_046(queue_root=None):
    if queue_root:
        return Path(queue_root)
    cand = _hermes_root_046() / "local_queue" / "백로그_큐"
    return cand if cand.exists() else q


def _classify_project_code_046(tid="", proj="", title=""):
    s_id = str(tid or "").upper()
    for code in PROJECT_CODES_046:
        if f"-{code}-" in s_id or s_id.startswith(code + "-"):
            return code
    blob = f"{proj} {title}".lower()
    if any(k in blob for k in ("공부", "study", "ict", "기계의 진리", "철도왕", "자료_ocr", "자료소화")):
        return "STUDY"
    if any(k in blob for k in ("투자", "invest", "주식", "차트", "시그널", "뉴스")):
        return "INVEST"
    if any(k in blob for k in ("워치", "watch", "갤럭시워치")):
        return "WATCH"
    if any(k in blob for k in ("교번", "shift")):
        return "SHIFT"
    if any(k in blob for k in ("음악", "music", "가사", "앨범")):
        return "MUSIC"
    if any(k in blob for k in ("디자인", "design", "공통ui", "align", "토큰")):
        return "DESIGN"
    return "CORE"


def _parse_head_046(p):
    try:
        txt = p.read_text(encoding="utf-8", errors="replace")[:2000]
    except OSError:
        return "", "", "", "", ""
    m_id = re.search(r'^id:\s*"?([^\n"]+)"?', txt, re.M)
    m_ti = re.search(r'^title:\s*"?([^\n"]+)"?', txt, re.M)
    m_pj = re.search(r'^project:\s*"?([^\n"]+)"?', txt, re.M)
    m_ba = re.search(r'^before_after:\s*"?([^\n"]+)"?', txt, re.M)
    tid = m_id.group(1).strip() if m_id else p.stem
    title = m_ti.group(1).strip() if m_ti else p.stem
    proj = m_pj.group(1).strip() if m_pj else ""
    ba = m_ba.group(1).strip() if m_ba else ""
    return tid, title, proj, ba, txt


def collect_need_user_items(queue_root=None, limit=8):
    """대기·보류·제안함에서 결정 필요(need_user) 항목을 0토큰으로 분리 추출한다."""
    qr = _queue_root_046(queue_root)
    seen_ids = set()
    items = []
    for folder in ("대기", "보류", "제안함"):
        base = qr / folder
        if not base.is_dir():
            continue
        files = sorted(base.rglob("*.md"), key=lambda f: f.stat().st_mtime, reverse=True)
        for p in files[:250]:
            tid, title, _proj, _ba, txt = _parse_head_046(p)
            if not tid or tid in seen_ids:
                continue
            if re.search(r'^need_user:\s*false\b', txt, re.M):
                continue
            if re.search(r'^approved_at:\s*\S+', txt, re.M):
                continue
            is_need = bool(re.search(r'^need_user:\s*true\b', txt, re.M)) or any(k in txt for k in _NEED_USER_KEYS_046)
            if is_need:
                seen_ids.add(tid)
                clean_title = re.sub(r"\s+", " ", title).strip()
                items.append({"id": tid[:36], "summary": clean_title[:48]})
                if len(items) >= limit:
                    return items
    return items


def _system_eta_compact_046():
    try:
        hp = _hermes_root_046() / "state" / "system_health.json"
        if hp.exists():
            d = _json.loads(hp.read_text(encoding="utf-8"))
            q_sec = (d.get("sections") or {}).get("queue") or {}
            line = str(q_sec.get("eta_line") or (d.get("eta") or {}).get("eta_line") or "").strip()
            if line:
                return line[:24]
    except Exception:
        pass
    return ""


def build_project_brief_snapshot(queue_root=None, max_bytes=SNAPSHOT_MAX_BYTES_046):
    """261223-CORE-046: 0토큰 2KB 프로젝트 스냅샷(need_user 상단 분리 + 7개 프로젝트)."""
    if not brief_v2_enabled():
        return {"v": 2, "enabled": False, "rollback": "BRIEF_V2_046=0"}
    qr = _queue_root_046(queue_root)
    stats = {c: {"done": 0, "doing": 0, "wait": 0, "eta": "-", "chg": ""} for c in PROJECT_CODES_046}
    latest_done = {}

    for bucket, sub in (("wait", "대기"), ("doing", "진행중"), ("done", "완료")):
        base = qr / sub
        if not base.is_dir():
            continue
        it = base.rglob("*.md") if bucket in ("doing", "done") else base.glob("*.md")
        for p in it:
            if p.name == "index.md" or ".bak" in p.name:
                continue
            tid, title, proj, ba, txt = _parse_head_046(p)
            code = _classify_project_code_046(tid, proj, title)
            stats[code][bucket] += 1
            if bucket == "done":
                try:
                    mt = p.stat().st_mtime
                except OSError:
                    mt = 0.0
                prev = latest_done.get(code)
                if prev is None or mt > prev[0]:
                    chg = ba
                    if not chg:
                        m0 = re.search(r"0\)\s*Before→After:\s*(.+)", txt)
                        if m0:
                            chg = m0.group(1).strip()
                    if not chg:
                        chg = f"완료: {title}"
                    latest_done[code] = (mt, re.sub(r"\s+", " ", chg).strip()[:48])

    sys_eta = _system_eta_compact_046()
    for code in PROJECT_CODES_046:
        if code in latest_done:
            stats[code]["chg"] = latest_done[code][1]
        rem = stats[code]["wait"] + stats[code]["doing"]
        if rem == 0:
            stats[code]["eta"] = "0m"
        elif sys_eta:
            stats[code]["eta"] = sys_eta[:18]
        else:
            stats[code]["eta"] = f"잔여{rem}건"

    need_user = collect_need_user_items(queue_root=qr, limit=6)
    snap = {
        "v": 2,
        "ts": datetime.now().strftime("%Y-%m-%dT%H:%M:%S+09:00"),
        "need_user": need_user,
        "projects": stats,
    }

    def _encode(obj):
        return _json.dumps(obj, ensure_ascii=False, separators=(",", ":"))

    # 2KB(2048B) 상한 강제
    if len(_encode(snap).encode("utf-8")) > max_bytes:
        for c in PROJECT_CODES_046:
            snap["projects"][c]["chg"] = snap["projects"][c]["chg"][:24]
    while len(_encode(snap).encode("utf-8")) > max_bytes and len(snap["need_user"]) > 1:
        snap["need_user"].pop()
    if len(_encode(snap).encode("utf-8")) > max_bytes:
        for c in PROJECT_CODES_046:
            snap["projects"][c]["chg"] = ""
    return snap


def refresh_project_brief_snapshot(queue_root=None, out_path=None, max_bytes=SNAPSHOT_MAX_BYTES_046):
    """스냅샷을 0토큰으로 갱신해 state/project_brief_snapshot.json 에 원자 저장한다."""
    if not brief_v2_enabled():
        return None
    snap = build_project_brief_snapshot(queue_root=queue_root, max_bytes=max_bytes)
    dest = snapshot_path_046(out_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(".json.tmp")
    raw = _json.dumps(snap, ensure_ascii=False, separators=(",", ":"))
    tmp.write_text(raw, encoding="utf-8")
    _os.replace(tmp, dest)
    return snap


def load_project_brief_snapshot(out_path=None):
    """전 팀 공용 열람 헬퍼."""
    dest = snapshot_path_046(out_path)
    if not dest.exists():
        return {}
    try:
        return _json.loads(dest.read_text(encoding="utf-8"))
    except Exception:
        return {}


def batch_approve_need_user(ids=None, approve_all=False, queue_root=None, out_path=None, who="총괄팀"):
    """need_user 항목을 일괄 승인(모두 승인) 처리한다 (delete=0)."""
    if not brief_v2_enabled():
        return {"ok": False, "reason": "BRIEF_V2_046=0"}
    snap = load_project_brief_snapshot(out_path=out_path)
    nu_list = snap.get("need_user") or []
    target_ids = {it.get("id") for it in nu_list if it.get("id")} if approve_all else set(ids or [])
    if not target_ids:
        return {"ok": True, "approved": [], "count": 0}
    qr = _queue_root_046(queue_root)
    ts = datetime.now().strftime("%Y-%m-%dT%H:%M:%S+09:00")
    approved = []
    for folder in ("대기", "보류", "제안함"):
        base = qr / folder
        if not base.is_dir():
            continue
        for p in base.rglob("*.md"):
            tid, _ti, _pj, _ba, txt = _parse_head_046(p)
            if tid in target_ids and tid not in approved:
                if txt.startswith("---\n"):
                    new_txt = txt_full = p.read_text(encoding="utf-8", errors="replace")
                    mark = f"---\nneed_user: false\napproved_by: {who}\napproved_at: {ts}\n"
                    new_txt = txt_full.replace("---\n", mark, 1)
                else:
                    txt_full = p.read_text(encoding="utf-8", errors="replace")
                    new_txt = f"{txt_full.rstrip()}\n\n<!-- approved_by: {who} at {ts} -->\n"
                p.write_text(new_txt, encoding="utf-8")
                approved.append(tid)
    refresh_project_brief_snapshot(queue_root=qr, out_path=out_path)
    return {"ok": True, "approved": approved, "count": len(approved)}


if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_token_project_brief', 1, True)
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    args = sys.argv[1:]
    if "--snapshot" in args:
        s = refresh_project_brief_snapshot()
        p = snapshot_path_046()
        sz = p.stat().st_size if p.exists() else 0
        print(f"SNAPSHOT_OK bytes={sz} need_user={len((s or {}).get('need_user', []))} path={p}")
        sys.exit(0)
    if "--approve-all" in args:
        res = batch_approve_need_user(approve_all=True)
        print(_json.dumps(res, ensure_ascii=False))
        sys.exit(0)
    if "--guard-selftest" in args:
        sys.exit(guard_selftest())
    if "--morning-brief" in args:
        print(morning_brief()); sys.exit(0)
    if "--smoke-fail" in args:
        i = args.index("--smoke-fail")
        dt = smoke_fail(args[i+1] if i+1 < len(args) else "smoke fail")
        print(f"SMOKE_ALERT {dt:.3f}s" if dt is not None else "SMOKE_ALERT_FAIL redis없음")
        sys.exit(0 if dt is not None else 1)
    if "--smoke-clear" in args:
        print("SMOKE_CLEAR", smoke_clear()); sys.exit(0)
    if "--record-event" in args:
        i = args.index("--record-event")
        print("RECORD", record_event(args[i+1] if i+1 < len(args) else "done")); sys.exit(0)
    if "--morning-integrated" in args or "--07-59" in args:
        written,n=integrated_morning_brief()
        print(f"INTEGRATED_BRIEF_OK files={len(written)} lines={n} path={written[0] if written else 'none'}")
        sys.exit(0 if written else 1)
    if "--std-brief" in args:
        print_std_brief()
        sys.exit(0)
    if "--sync-doc" in args:
        sync_status_doc()
        print("SYNC_DOC_OK")
        sys.exit(0)
    target = args[0] if args else "대기"
    total, groups = summarize_folder(target)
    print(f"[{target}] 총 {total}건 (0토큰 집계)")
    for proj, items in sorted(groups.items(), key=lambda x: -len(x[1])):
        items.sort(key=lambda x: prio_rank.get(x[0], 9))
        print(f"\n■ {proj} ({len(items)}건)")
        for prio, tid, title in items[:15]:
            print(f"  - [{prio}] {tid}: {title}")
    sync_status_doc()
