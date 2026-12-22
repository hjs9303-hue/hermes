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


def sync_status_doc():
    now = datetime.now().strftime("%Y-%m-%d %H:%M KST")
    counts = {}
    all_groups = {}
    for fo in ("대기", "진행중", "보류", "제안함"):
        cnt, gr = summarize_folder(fo)
        counts[fo] = cnt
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
    for fo in ("대기","진행중","보류","제안함"):
        counts[fo],groups[fo]=summarize_folder(fo)
    lines=["# 04. 아침 브리핑 통합 집계 (0토큰 자동 갱신)","",f"- 갱신 시각: {now}",f"- 프로젝트: 대기 {counts['대기']}건 · 진행중 {counts['진행중']}건 · 보류 {counts['보류']}건 · 제안함 {counts['제안함']}건",f"- {morning_brief()}",""]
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


if __name__ == "__main__":
    args = sys.argv[1:]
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
