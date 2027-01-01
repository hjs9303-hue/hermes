#!/usr/bin/env python3
"""구조 업데이트 기록(앱 패치노트 스타일) 일일 자동 집계.

자료원(중복 기준 포함):
- 완료/생성/1분 완료/증거 충족: 백로그 큐 티켓. 같은 id는 한 건으로만 센다.
  완료일은 completed_at, 없으면 파일 시각 날짜. 증거는 줄머리 다섯 항목이
  모두 있을 때만 충족으로 센다(안내 문구 속 단어 나열은 세지 않는다).
- 경고 수: 실패한 사용자 자동 일정 수. 타이머 수: 켜진 사용자 타이머 수.
  이 둘은 집계 시점 스냅샷이라 측정 시각을 함께 적는다.
점수 산식(100점): 완료율 30 + 1분 완료 아님 25 + 경고 0건 20
  + 타이머 정리 15 + 증거 충족률 10. 스냅샷이 없는 옛 날짜는
  경고·타이머를 빼고 100점으로 환산하며 그 사실을 화면에 적는다.
병목: 감점이 가장 큰 항목 1건. 같은 병목의 열린 일감이 이미 있으면
  새로 만들지 않고 그 일감을 연결한다(중복 기준).
새 타이머를 만들지 않는다. zero_token_ops.py(매일 03:45)가 이 파일을 부른다.
"""
import argparse, concurrent.futures, datetime, fcntl, html, json, os, pathlib, re, subprocess, sys

Q = pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐")
DASH = pathlib.Path("/home/fred9303/.hermes/services/runtime/dashboard")
HISTORY = pathlib.Path("/home/fred9303/.hermes/scripts/structure_patchnote_history.json")
PAGE = DASH / "patchnote.html"
KST = datetime.timezone(datetime.timedelta(hours=9))
EVID_KEYS = ["결과", "확인 방법", "다시 쓸 것", "실패 모양", "증거 자리"]
PATCH_KW = ["구조", "보안", "성능", "속도", "자동", "검사", "게이트", "정리", "통합", "복구", "감시", "백업"]
BOTTLENECK = {
    "completion": ("완료율", "대기", "그날 만든 일 중 끝난 비율이 낮습니다. 오래 기다리는 대기 일부터 주인을 정해 끝내거나, 결정이 없어 못 가는 일은 결정 한 줄을 받아 주세요."),
    "fast": ("1분 안 완료", "대기", "가져간 뒤 1분 안에 끝난 완료가 많습니다. 증거 실물을 확인해 가짜 완료를 가려내고, 증거 없는 완료는 대기로 돌려 주세요."),
    "warning": ("경고(실패한 자동 일정)", "제안함", "실패한 자동 일정이 있습니다. 원인을 확인하고, 다시 켜거나 끄는 결정이 필요하면 사람 승인을 받아 주세요."),
    "timer": ("타이머 정리", "제안함", "켜진 타이머가 목표 70개를 넘습니다. 비슷한 타이머를 묶는 후보를 뽑아, 끄는 것은 사람 승인 뒤에 해 주세요."),
    "evidence": ("증거 충족률", "대기", "완료 다섯 가지가 빠진 완료가 있습니다. 빠진 항목을 채우거나, 증거 실물이 없으면 대기로 돌려 주세요."),
}
# 이미 있는 열린 일감을 찾기 위한 낱말(중복 기준 2단계)
DEDUPE_WORDS = {
    "completion": ["완료율", "오래 기다리는 대기", "대기 적체"],
    "fast": ["1분", "가짜 완료", "가짜완료"],
    "warning": ["실패한 자동 일정", "실패 일정"],
    "timer": ["타이머"],
    "evidence": ["증거 충족", "증거 없는 완료", "다섯 가지"],
}

def fm(text, key):
    m = re.search(rf'(?m)^{key}:\s*"?([^"\n]+)"?', text)
    return m.group(1).strip() if m else None

def read_ticket(item):
    lane, f = item
    try:
        with f.open("rb") as fh:
            head = fh.read(4000).decode("utf-8", "ignore")
            fh.seek(0, 2); size = fh.tell()
            tail = ""
            if lane == "완료" and size > 4000:
                fh.seek(max(0, size - 20000))
                tail = fh.read().decode("utf-8", "ignore")
        return lane, f.name, head, tail, f.stat().st_mtime
    except Exception:
        return lane, f.name, "", "", 0

def collect_tickets():
    files = []
    for lane in ("대기", "보류", "완료", "제안함"):
        d = Q / lane
        if d.exists():
            # 261218-19: 완료는 갈래(앱) 폴더 아래로 들어가 있다. top-level 만 보면 완료가 3건으로 잡혀
            # 완료율 점수가 0.8→실제 14~28점으로 왜곡된다. 완료만 하위 폴더까지 센다(아카이브 폴더 제외).
            it = d.rglob("*.md") if lane == "완료" else d.glob("*.md")
            files += [(lane, f) for f in it
                      if not any(part.startswith(("_", ".")) for part in f.relative_to(d).parts[:-1])]
    prog = Q / "진행중"
    if prog.exists():
        for d in prog.iterdir():
            if d.is_dir():
                files += [("진행중", f) for f in d.glob("*.md")]
    with concurrent.futures.ThreadPoolExecutor(16) as ex:
        return list(ex.map(read_ticket, files))

def snapshot():
    def count(cmd):
        try:
            r = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
            return len(json.loads(r.stdout or "[]"))
        except Exception:
            return None
    return {
        "timers": count(["systemctl", "--user", "list-timers", "--all", "--no-pager", "--output=json"]),
        "warnings": count(["systemctl", "--user", "list-units", "--type=service", "--state=failed", "--no-pager", "--output=json"]),
        "measured_at": datetime.datetime.now(KST).isoformat(timespec="seconds"),
    }

def day_metrics(rows, day):
    created = created_done = done = fast = evid = 0
    titles = []
    seen_c, seen_d = set(), set()
    for lane, name, head, tail, mt in rows:
        tid = fm(head, "id") or name
        cr = (fm(head, "created") or "")[:10]
        if cr == day and lane != "제안함" and tid not in seen_c:
            seen_c.add(tid); created += 1
            if lane == "완료":
                created_done += 1
        if lane != "완료" or tid in seen_d:
            continue
        ca = fm(head, "completed_at")
        done_day = (ca or "")[:10] or datetime.datetime.fromtimestamp(mt, KST).date().isoformat()
        if done_day != day:
            continue
        seen_d.add(tid); done += 1
        titles.append(fm(head, "title") or name.replace(".md", ""))
        cl = fm(head, "claimed_at")
        if ca and cl:
            try:
                if (datetime.datetime.fromisoformat(ca) - datetime.datetime.fromisoformat(cl)).total_seconds() <= 60:
                    fast += 1
            except Exception:
                pass
        txt = head + "\n" + tail
        if all(re.search(rf'(?m)^[\s\-\*•#]*{re.escape(k)}\s*[:：]', txt) for k in EVID_KEYS):
            evid += 1
    def clean_title(t):
        t = re.sub(r'^auto_[a-z0-9_\-]*?_(?=[가-힣\[])', '', t)
        t = re.sub(r'^\d{6}-\d+[_ ]', '', t)
        return t[:80]
    ranked = sorted((clean_title(t) for t in titles), key=lambda t: -sum(k in t for k in PATCH_KW))
    return {
        "date": day, "version": "v" + day.replace("-", "."),
        "created": created, "created_done": created_done,
        "done": done, "fast_done": fast, "evidence_ok": evid,
        "patch_lines": ranked[:3],
    }

def score(entry):
    parts = {}
    parts["completion"] = 30 * (entry["created_done"] / entry["created"]) if entry["created"] else 0.0
    parts["fast"] = 25 * (1 - entry["fast_done"] / entry["done"]) if entry["done"] else 0.0
    parts["evidence"] = 10 * (entry["evidence_ok"] / entry["done"]) if entry["done"] else 0.0
    full = {"completion": 30, "fast": 25, "warning": 20, "timer": 15, "evidence": 10}
    snap = entry.get("snapshot") or {}
    if snap.get("warnings") is not None:
        parts["warning"] = max(0.0, 20 - 4 * snap["warnings"])
    if snap.get("timers") is not None:
        parts["timer"] = 15 * min(1.0, max(0.0, (110 - snap["timers"]) / 40))
    got = sum(parts.values()); mx = sum(full[k] for k in parts)
    entry["score_parts"] = {k: round(v, 1) for k, v in parts.items()}
    entry["score_max_parts"] = {k: full[k] for k in parts}
    entry["score"] = round(100 * got / mx, 1) if mx else 0.0
    entry["score_scaled"] = mx != 100
    deduct = {k: full[k] - v for k, v in parts.items()}
    key = max(deduct, key=deduct.get) if deduct else "completion"
    entry["bottleneck"] = {"key": key, "label": BOTTLENECK[key][0],
                           "deduct": round(deduct.get(key, 0), 1)}
    return entry

def find_open(rows, key):
    marker = f"구조기록-병목:{key}"
    words = DEDUPE_WORDS[key]
    for lane, name, head, tail, mt in rows:
        if lane == "완료":
            continue
        if marker in head + tail:
            return lane, fm(head, "id") or name, fm(head, "title") or name
    for lane, name, head, tail, mt in rows:
        if lane in ("완료", "제안함"):
            continue
        title = fm(head, "title") or name
        if key == "timer" and "타이머" in title and ("70" in title or "묶" in title or "통합" in title):
            return lane, fm(head, "id") or name, title
        if key != "timer" and any(w in title for w in words):
            return lane, fm(head, "id") or name, title
    return None

def next_id(rows, today):
    prefix = today.strftime("%y%m%d") + "-"
    nums = []
    for lane, name, head, tail, mt in rows:
        tid = fm(head, "id") or ""
        if tid.startswith(prefix):
            try: nums.append(int(tid[len(prefix):]))
            except Exception: pass
    return prefix + str(max(nums, default=0) + 1)

def struct_publish_cap_reason(rows, cap_open, cap_daily, today_iso):
    """261216-308: 구조(구조기록-병목) 티켓 자동 발행 상한 — 열린 구조 티켓 수 · 오늘 생성 수."""
    cap_open = int(cap_open); cap_daily = int(cap_daily)
    open_n = 0; today_n = 0; seen = set()
    for lane, name, head, tail, mt in rows:
        if '구조기록-병목:' not in (head or '') and '구조기록-병목:' not in (tail or ''):
            continue
        tid = fm(head, 'id') or name
        if tid in seen:
            continue
        seen.add(tid)
        if lane != '완료':
            open_n += 1
        if (fm(head, 'created') or '')[:10] == today_iso:
            today_n += 1
    if open_n >= cap_open:
        return f'열린 구조 티켓 {open_n}건 >= 상한 {cap_open}'
    if today_n >= cap_daily:
        return f'오늘 만든 구조 티켓 {today_n}건 >= 상한 {cap_daily}'
    return ''

def make_improvement(rows, entry, dry=False):
    key = entry["bottleneck"]["key"]
    label, lane, action = BOTTLENECK[key]
    found = find_open(rows, key)
    if found:
        return {"created": False, "lane": found[0], "id": found[1], "title": found[2],
                "note": "같은 병목의 열린 일감이 이미 있어 새로 만들지 않고 연결했습니다."}
    if entry["bottleneck"]["deduct"] < 3:
        return {"created": False, "lane": None, "id": None, "title": None,
                "note": "감점이 3점 미만이라 개선 일감을 만들지 않았습니다."}
    _cap = struct_publish_cap_reason(rows, os.environ.get('QUEUE_STRUCT_OPEN_CAP', '1'),
                                   os.environ.get('QUEUE_STRUCT_DAILY_CAP', '1'),
                                   datetime.datetime.now(KST).date().isoformat())
    if _cap:
        return {"created": False, "lane": None, "id": None, "title": None,
                "note": f"구조 티켓 발행 상한: {_cap}"}
    today = datetime.datetime.now(KST)
    tid = next_id(rows, today)
    title = f"[구조기록] {label} 병목 개선 — {entry['date']} 감점 {entry['bottleneck']['deduct']}점"
    body = f"""---
id: "{tid}"
owner: "any"
priority: 2
status: "대기"
size: "작음"
est: "30분"
created: "{today.isoformat(timespec='seconds')}"
title: "{title}"
source: "구조 업데이트 기록 자동 집계"
---

구조 업데이트 기록({entry['version']})에서 감점이 가장 큰 병목이라 자동으로 만든 개선 일감입니다.
- 병목 표시: 구조기록-병목:{key}
- 기준일: {entry['date']} · 구조 점수 {entry['score']}점 · {label} 감점 {entry['bottleneck']['deduct']}점
- 할 일: {action}
- 확인 방법: 다음 날 구조 업데이트 기록에서 {label} 감점이 줄었는지 봅니다. 같은 병목 일감이 열려 있는 동안은 새 일감이 또 생기지 않습니다.

완료할 때는 진행 기록에 결과, 확인 방법, 다시 쓸 것, 실패 모양, 증거 자리 다섯 줄을 적어야 합니다.

## 진행 기록
- {today.isoformat(timespec='seconds')} 구조기록 집계: 병목 개선 일감 생성
"""
    fname = f"auto_{tid}_구조기록_{label}_병목_개선.md".replace(" ", "_").replace("/", "_")
    if not dry and lane == "대기":
        # 270101 공동작업인식 A(QB_UNIFY 편입): 대기/ 직접 쓰기 대신 qb_add 공통 접수
        # 함수(intake_ticket→cmd_add_impl)를 탄다. 중복·상한·없는 파일 거름망·queue.db
        # 거울이 한 경로로 적용돼 다른 담당자가 같은 일감을 공동으로 인식한다.
        # 제안함(사람 승인 lane)은 접수 함수가 대기 전용이라 기존 직접 쓰기를 유지한다.
        # 롤백: structure_patchnote.py.bak_270101_collabA 복구(새 스위치 없음).
        content = body.split("---\n", 2)[-1].lstrip("\n") if body.startswith("---\n") else body
        try:
            if "/home/fred9303/.hermes/scripts" not in sys.path:
                sys.path.insert(0, "/home/fred9303/.hermes/scripts")
            from qb_modules.qb_add import intake_ticket
            rc, got_tid, path, out = intake_ticket(
                root=str(Q), title=title, content=content,
                source="구조 업데이트 기록 자동 집계", priority=2, id=tid, size="작음",
                why=f"구조기록 병목({label}) 감점 {entry['bottleneck']['deduct']}점 자동 집계",
                dod="병목 개선 조치와 확인 방법(다음 날 구조기록 감점 감소)을 티켓에 기록",
                allow_machine_id=True, no_event=True)
        except Exception as exc:
            rc, got_tid, path, out = 12, "", "", f"{type(exc).__name__}: {exc}"
        if rc != 0 or not path:
            tail = (out or "").strip().splitlines()[-1][:160] if (out or "").strip() else ""
            return {"created": False, "lane": lane, "id": got_tid or tid, "title": title,
                    "file": fname, "note": f"공통 접수 미생성 rc={rc} {tail}"}
        return {"created": True, "lane": lane, "id": got_tid or tid, "title": title,
                "file": pathlib.Path(path).name,
                "note": "바로 고칠 수 있는 병목이라 공통 접수로 대기에 보냈습니다."}
    if not dry:
        (Q / lane / fname).write_text(body, encoding="utf-8")
    return {"created": True, "lane": lane, "id": tid, "title": title, "file": fname,
            "note": "사람 승인이 필요한 병목이라 제안함으로 보냈습니다." if lane == "제안함" else "바로 고칠 수 있는 병목이라 대기로 보냈습니다."}


# ---------------------------------------------------------------- 261217-9921
# 닫은 프로젝트 패치노트 타임라인 — 완료 티켓을 프로젝트별로 묶어 '앱 업데이트 기록'처럼 보여준다.
# 기존 structure_patchnote_history.json(일별 점수)과 before_after_stats.py(전후 실측)를 그대로 읽어
# 새로 재지 않고 이어 붙인다. LLM 토큰 0.
LINK_MAP = {
    "bottleneck.html": "8082 병목 대시보드 화면(30초마다 데이터 다시 읽음)",
    "bottleneck_board.html": "8082 병목 숫자판 화면",
    "bottleneck_board.py": "/api/bottleneck-board — 화면이 읽는 숫자 단일 출처(8초 캐시)",
    "bottleneck_data.py": "hq-checks 5분 점검이 5분마다 자동 재생성 → 병목 화면이 바로 최신",
    "structure_patchnote.py": "매일 03:45 zero_token_ops 가 자동 집계 → patchnote.html",
    "before_after_stats.py": "전후 실측 통계 생성기 → before_after_data.json",
    "queue_board.py": "백로그 큐 선점·완료 규칙 전체",
    "collab.py": "8082 협업관제 라우터(/api/backlog 등)",
    "server.py": "8082 대시보드 본체",
    "self_check_snapshot.py": "무토큰 3초 자가검문(261216-50)",
    "nightly_3line_score.py": "밤 성적표 3줄(#1185)",
}


def _ba_numbers(day):
    """그 날의 전후 실측값. 없으면 지어내지 않고 null 로 둔다."""
    try:
        import pathlib as _pl
        h = _pl.Path(os.path.expanduser("~/.hermes/state/before_after_history.json"))
        if not h.exists():
            return None
        days = (json.loads(h.read_text(encoding="utf-8")) or {}).get("days") or {}
        d = days.get(day) or {}
        if not d:
            return None
        return {"claim_wait": d.get("claim_wait"), "files": d.get("files"),
                "token_rate": d.get("token_rate"), "rework_rate": d.get("rework_rate"),
                "ms": d.get("ms")}
    except Exception:
        return None


def _one_line(text):
    """완료 기록 꼬리에서 결과 한 줄을 뽑는다. 없으면 빈 문자열."""
    for ln in (text or "").splitlines():
        s = ln.strip().lstrip("-*•> ")
        if not s or s.startswith("#") or s.startswith("|"):
            continue
        if len(s) < 8:
            continue
        return s[:120]
    return ""


def build_project_timeline(rows, days=45, max_items=24):
    today = datetime.datetime.now(KST).date()
    since = today - datetime.timedelta(days=days)
    groups, seen = {}, set()
    for lane, name, head, tail, mt in rows:
        if lane != "완료":
            continue
        tid = fm(head, "id") or name
        if tid in seen:
            continue
        seen.add(tid)
        ca = fm(head, "completed_at")
        try:
            cdt = datetime.datetime.fromisoformat(ca) if ca else datetime.datetime.fromtimestamp(mt, KST)
        except Exception:
            cdt = datetime.datetime.fromtimestamp(mt, KST)
        if cdt.date() < since:
            continue
        proj = (fm(head, "project") or fm(head, "parent_project") or "").strip()
        if not proj or proj == "기타":
            proj = ""
        files = [f.strip() for f in (fm(head, "files") or "").replace(";", ",").split(",") if f.strip()]
        title = fm(head, "title") or name.replace(".md", "")
        title = re.sub(r'^auto_[a-z0-9_\-]*?_(?=[가-힣\[])', '', title)
        title = re.sub(r'^\d{6}-\d+[_ ]', '', title)[:80]
        key = proj if proj else ("ticket:" + tid)
        groups.setdefault(key, []).append({
            "id": tid, "title": title, "project": proj or title,
            "kind": "project" if proj else "ticket",
            "completed_at": cdt.isoformat(timespec="seconds"),
            "files": files[:6], "result": _one_line(tail),
        })
    out = []
    for proj, items in groups.items():
        items.sort(key=lambda x: x["completed_at"])
        last = items[-1]
        day = last["completed_at"][:10]
        files = sorted({f for it in items for f in it["files"]})
        links = []
        for f in files:
            base = os.path.basename(f)
            desc = LINK_MAP.get(base)
            if desc and desc not in links:
                links.append(desc)
        out.append({
            "project": items[-1]["project"],
            "kind": items[-1].get("kind", "project"),
            "version": "v" + day.replace("-", "."),
            "date": day,
            "last_at": last["completed_at"],
            "count": len(items),
            "tickets": list(reversed(items))[:6],
            "fixed": [it["title"] for it in reversed(items)][:4],
            "files": files[:8],
            "links": links[:3],
            "numbers": _ba_numbers(day),
        })
    out.sort(key=lambda e: e["last_at"], reverse=True)
    return out[:max_items]


def render_timeline(entries):
    if not entries:
        return '<div class="card"><div class="tl-when">아직 닫은 프로젝트 기록이 없습니다.</div></div>'
    rows_html = []
    for e in entries:
        fixed = "".join(f"<li>{html.escape(t)}</li>" for t in e["fixed"]) or "<li>기록 없음</li>"
        links = "".join(f"<li>{html.escape(x)}</li>" for x in e["links"]) or "<li>연계 설정 기록 없음</li>"
        n = e.get("numbers") or {}
        if n:
            num = []
            if n.get("claim_wait") is not None:
                num.append(f"선점까지 {n['claim_wait']}분(개선 전 기준 107.5분)")
            if n.get("files") is not None:
                num.append(f"파일 {n['files']}개")
            if n.get("token_rate") is not None:
                num.append(f"토큰 캐시 적중 {n['token_rate']}%")
            if n.get("ms") is not None:
                num.append(f"화면 응답 {n['ms']}ms")
            num_line = " · ".join(num)
        else:
            num_line = "그날 마감 실측 기록 없음(그 날 통계가 아직 없습니다)"
        rows_html.append(
            '<div class="tl-item"><span class="tl-dot"></span>'
            f'<div class="tl-when">{html.escape(e["date"])} · 완료 {e["count"]}건 · {html.escape(e["version"])}</div>'
            f'<div class="tl-proj">{html.escape(str(e["project"]))}</div>'
            f'<ul>{fixed}</ul>'
            f'<div class="tl-num">나비효과 연계: </div><ul class="tl-link">{links}</ul>'
            f'<div class="tl-num">그날 마감 실측: {html.escape(num_line)}</div>'
            '</div>')
    return ('<div class="card"><div class="ver">닫은 프로젝트 패치노트 타임라인'
            '<span class="score">최근 %d개</span></div>'
            '<div class="sub" style="margin-bottom:8px">완료 티켓을 프로젝트별로 묶어, 무엇을 고쳤고 무엇에 이어졌고 숫자가 어떻게 움직였는지 시간순으로 봅니다.</div>'
            '<div class="tl">%s</div></div>') % (len(entries), "".join(rows_html))


def render(entries, latest, improvement, yesterday_bottleneck_line, timeline=None):
    data = json.dumps({"entries": entries, "improvement": improvement}, ensure_ascii=False)
    timeline_html = render_timeline(timeline or [])
    rows_html = ""
    for e in reversed(entries):
        snap = e.get("snapshot") or {}
        patch = "".join(f"<li>{html.escape(p)}</li>" for p in e["patch_lines"]) or "<li>기록 없음</li>"
        scaled = " · 경고·타이머 기록 시작 전이라 세 항목으로 100점 환산" if e["score_scaled"] else ""
        rows_html += f"""
<article class="card">
 <div class="ver">{e['version']}<span class="score">{e['score']}점</span></div>
 <div class="nums">완료 {e['done']}건 · 만든 일 {e['created']}건 중 완료 {e['created_done']}건 · 1분 안 완료 {e['fast_done']}건 · 증거 다섯 가지 {e['evidence_ok']}/{e['done']}건
 · 경고 {snap.get('warnings','기록 없음')}건 · 타이머 {snap.get('timers','기록 없음')}개{scaled}</div>
 <ul>{patch}</ul>
 <div class="task">남은 핵심 과제: {html.escape(e['bottleneck']['label'])} (감점 {e['bottleneck']['deduct']}점)</div>
</article>"""
    imp = improvement or {}
    imp_line = (f"병목 개선 일감: {html.escape(str(imp.get('id') or '없음'))} · {html.escape(str(imp.get('title') or imp.get('note') or ''))}"
                f" ({html.escape(str(imp.get('lane') or ''))})")
    page = f"""<!doctype html>
<html lang="ko"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>구조 업데이트 기록</title>
<style>
:root{{--bg:#f6f7f9;--card:#fff;--text:#17202a;--muted:#5b6b7a;--line:#dde3e8;--accent:#2563eb}}
@media (prefers-color-scheme:dark){{:root{{--bg:#11161c;--card:#1b232d;--text:#e8eef4;--muted:#9fb0bf;--line:#2c3844;--accent:#7aa7ff}}}}
html[data-theme="dark"]{{--bg:#11161c;--card:#1b232d;--text:#e8eef4;--muted:#9fb0bf;--line:#2c3844;--accent:#7aa7ff}}
html[data-theme="light"]{{--bg:#f6f7f9;--card:#fff;--text:#17202a;--muted:#5b6b7a;--line:#dde3e8;--accent:#2563eb}}
*{{box-sizing:border-box}} body{{margin:0;background:var(--bg);color:var(--text);
font-family:-apple-system,'Malgun Gothic',sans-serif;font-size:15px;line-height:1.5}}
main{{max-width:560px;margin:0 auto;padding:14px 12px 32px}}
h1{{font-size:20px;margin:4px 0 2px;overflow-wrap:anywhere}}
.sub{{color:var(--muted);font-size:13px;margin-bottom:12px}}
.card{{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px;margin:10px 0}}
.ver{{font-weight:700;font-size:17px;display:flex;justify-content:space-between;gap:8px;flex-wrap:wrap}}
.score{{color:var(--accent)}}
.nums{{color:var(--muted);font-size:13px;margin:6px 0;overflow-wrap:anywhere}}
ul{{margin:6px 0;padding-left:18px}} li{{overflow-wrap:anywhere}}
.task{{border-top:1px solid var(--line);padding-top:8px;font-size:14px;overflow-wrap:anywhere}}
button{{background:var(--card);color:var(--text);border:1px solid var(--line);
border-radius:8px;padding:4px 10px;font-size:13px}}
.formula{{font-size:13px;color:var(--muted);overflow-wrap:anywhere}}
.tl{{position:relative;margin:6px 0 0;padding-left:16px}}
.tl:before{{content:"";position:absolute;left:5px;top:6px;bottom:6px;width:2px;background:var(--line)}}
.tl-item{{position:relative;margin:0 0 12px}}
.tl-dot{{position:absolute;left:-15px;top:7px;width:10px;height:10px;border-radius:50%;background:var(--accent);box-shadow:0 0 0 3px var(--card)}}
.tl-when{{font-size:12px;color:var(--muted)}}
.tl-proj{{font-weight:700;font-size:15px;overflow-wrap:anywhere}}
.tl ul{{margin:4px 0;padding-left:16px;font-size:13.5px}}
.tl-num{{font-size:13px;color:var(--muted);overflow-wrap:anywhere;margin-top:2px}}
ul.tl-link{{font-size:12.5px;color:var(--muted)}}
</style></head><body><main>
<h1>구조 업데이트 기록</h1>
<div class="sub">앱 업데이트 기록처럼, 매일 구조가 얼마나 좋아졌는지 한눈에 봅니다.
<button id="theme" type="button">밝게/어둡게</button></div>
<div class="card"><div class="ver">가장 최근 기준일 {latest['version']}<span class="score">{latest['score']}점</span></div>
<div class="nums">{html.escape(yesterday_bottleneck_line)}</div>
<div class="task">{imp_line}</div></div>
{rows_html}
{timeline_html}
<div class="card formula">점수 산식(누구나 검산할 수 있게 그대로 적습니다):
완료율 30점(그날 만든 일 중 완료된 비율) + 1분 안 완료가 아닐수록 25점
+ 경고 0건이면 20점(경고 1건마다 4점 감점) + 타이머 정리 15점(70개 이하면 만점, 110개면 0점)
+ 증거 다섯 가지 충족률 10점. 같은 번호의 티켓은 한 건으로만 셉니다.
경고와 타이머는 집계 시점 측정값이라 측정 시각을 기록에 남깁니다.</div>
<script type="application/json" id="patchnote-data">{data}</script>
<script>
document.getElementById('theme').addEventListener('click',function(){{
 var h=document.documentElement;
 h.dataset.theme=(h.dataset.theme==='dark')?'light':'dark';
}});
</script>
</main></body></html>
"""
    return page

def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--days", type=int, default=7)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-ticket", action="store_true")
    args = ap.parse_args(argv)
    _lock = open("/tmp/structure_patchnote.lock", "w")
    try:
        fcntl.flock(_lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print(json.dumps({"skipped": "이미 집계가 돌고 있어 겹쳐 돌리지 않았습니다"}, ensure_ascii=False))
        return 0
    today = datetime.datetime.now(KST).date()
    rows = collect_tickets()
    history = {}
    if HISTORY.exists():
        try: history = json.loads(HISTORY.read_text(encoding="utf-8"))
        except Exception: history = {}
    entries = []
    for i in range(args.days, 0, -1):
        day = (today - datetime.timedelta(days=i)).isoformat()
        e = day_metrics(rows, day)
        old = history.get(day) or {}
        if i == 1:
            e["snapshot"] = snapshot()  # 어제 기준일, 측정 시점은 지금(매일 03:45 집계)
        elif old.get("snapshot"):
            e["snapshot"] = old["snapshot"]
        e = score(e)
        if e["created"] or e["done"]:
            entries.append(e)
    if not entries:
        print(json.dumps({"error": "집계할 기록이 없습니다"}, ensure_ascii=False)); return 1
    latest = entries[-1]
    prev = entries[-2] if len(entries) > 1 else None
    if prev:
        pk = prev["bottleneck"]["key"]
        now_deduct = round(latest["score_max_parts"].get(pk, 0) - latest["score_parts"].get(pk, 0), 1) \
            if pk in latest["score_parts"] else None
        if now_deduct is None:
            line = f"전일 병목({prev['bottleneck']['label']})은 오늘 항목에 없어 비교할 수 없습니다."
        elif now_deduct < prev["bottleneck"]["deduct"]:
            line = f"전일 병목 {prev['bottleneck']['label']} 감점이 {prev['bottleneck']['deduct']}점에서 {now_deduct}점으로 줄었습니다."
        elif now_deduct > prev["bottleneck"]["deduct"]:
            line = f"전일 병목 {prev['bottleneck']['label']} 감점이 {prev['bottleneck']['deduct']}점에서 {now_deduct}점으로 늘었습니다."
        else:
            line = f"전일 병목 {prev['bottleneck']['label']} 감점이 {now_deduct}점으로 그대로입니다."
    else:
        line = "비교할 전일 기록이 아직 없습니다."
    latest["prev_bottleneck_line"] = line
    improvement = None if args.no_ticket else make_improvement(rows, latest, dry=args.dry_run)
    latest["improvement"] = improvement
    timeline = build_project_timeline(rows)
    latest["timeline_n"] = len(timeline)
    if not args.dry_run:
        _tl = DASH / "patchnote_timeline.json"
        _tmp = _tl.with_suffix(".tmp")
        _tmp.write_text(json.dumps({"updated_at": datetime.datetime.now(KST).isoformat(timespec="seconds"),
                                    "source": "structure_patchnote.py 완료 티켓 집계",
                                    "entries": timeline}, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(_tmp, _tl)
        for e in entries:
            history[e["date"]] = e
        HISTORY.write_text(json.dumps(history, ensure_ascii=False, indent=1), encoding="utf-8")
        PAGE.write_text(render(entries, latest, improvement, line, timeline), encoding="utf-8")
    print(json.dumps({"latest": latest, "prev_line": line, "improvement": improvement,
                      "days": [(e["date"], e["score"], e["done"]) for e in entries]},
                     ensure_ascii=False))
    return 0

if __name__ == "__main__":
    sys.exit(main())
