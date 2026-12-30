import os, pathlib, re
try:
    from dynamic_load_limit import get_load_limit as _dyn_load_limit
except Exception:
    _dyn_load_limit = lambda b=15.0: b

def extract_func_snippets(text, dash_dir="/home/fred9303/.hermes/services/runtime/dashboard"):
    out = []
    files = re.findall(r'[\w\-./]+\.(?:py|js|html)', text)
    kws = [k for k in re.findall(r'\b([a-zA-Z_][a-zA-Z0-9_]{3,35})\b', text) if k not in ("http","https","true","false","heavy","light","done","owner","title","status","created")][:4]
    for fn in files[:2]:
        fp = pathlib.Path(dash_dir) / fn.split("/")[-1]
        if not fp.exists():
            fp = pathlib.Path(dash_dir) / "static/js" / fn.split("/")[-1]
        if not fp.exists():
            continue
        lines = fp.read_text(encoding="utf-8", errors="ignore").splitlines()
        for kw in kws:
            for idx, ln in enumerate(lines):
                if kw in ln and ("def " in ln or "function " in ln):
                    lo, hi = max(0, idx - 5), min(len(lines), idx + 25)
                    out.append(f"### {fp.name}:{idx+1} (`{kw}`)\n```\n" + "\n".join(lines[lo:hi]) + "\n```")
                    break
            if len(out) >= 2: break
    return "\n".join(out)
#!/usr/bin/env python3
import pathlib, re, os, json, time, urllib.request, urllib.parse
from datetime import datetime
from hermes_secrets import read as _hs_read  # 2026-12-13 피클4: 비밀 단일 입구

try:
    import load_gate as _lg_sc
    _scout_load5 = float(_lg_sc.check(persist=False).get("load1") or 0.0)
except Exception:
    _scout_load5 = 0.0
if _scout_load5 >= _dyn_load_limit(15.0):  # 261227 load_gate 정본
    print("SCOUT_SKIP_HIGH_LOAD")
    raise SystemExit(0)

q_wait = pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐/대기")
search_roots = [
    pathlib.Path("/home/fred9303/.hermes/services/runtime/dashboard"),
    pathlib.Path("/home/fred9303/.hermes/scripts"),
]



def kb_related(q, limit=3):
    """261217-DB15: Postgres(pgvector) 협업 기록 지식검색. 실패하면 조용히 빈 목록."""
    try:
        import sys as _s
        if "/home/fred9303/.hermes/scripts" not in _s.path:
            _s.path.insert(0, "/home/fred9303/.hermes/scripts")
        import collab_kb
        hits = collab_kb.search(q, limit=limit)
        return [f"{h['title'][:38]} ({h['kind']}, {h['score']:.2f})" for h in hits if h.get("score", 0) >= 0.45][:limit]
    except Exception:
        return []


def meili_related(q):
    try:
        url = f"http://127.0.0.1:7700/indexes/tickets/search?q={urllib.parse.quote(q)}&limit=3"
        req = urllib.request.Request(url, headers={"Authorization": "Bearer " + _hs_read("shared_a7a71514")})
        hits = json.loads(urllib.request.urlopen(req, timeout=2).read().decode()).get("hits", [])
        return [f"{h.get('id')}({h.get('folder')}): {h.get('title','')[:35]}" for h in hits if h.get("folder") == "완료"][:2]
    except Exception:
        return []

def notify_event(task_title, summary):
    try:
        import sys as _sys
        _d = os.path.dirname(os.path.abspath(__file__))
        if _d not in _sys.path:
            _sys.path.insert(0, _d)
        from queue_board_notify import post_event  # 261227-156 정본 (Redis 폴백)
        post_event({"source": "hermes", "to": "all", "task": task_title, "status": "done", "summary": summary}, quiet=True)
    except Exception:
        pass

def _three_line_guide(target, notes):
    """261216-221 2번 축: 1줄 가이드 -> 3줄 요약. scout_ready 표기는 3번째 줄에 둔다
    (verify_factcard_pipeline.py 와 queue_board 가 'scout_ready: true' 문자열을 본다)."""
    symbols = ""
    for n in notes:
        if n.startswith("- `") and "주요 심볼:" in n:
            symbols = n.split("주요 심볼:", 1)[1].strip()
            break
    line2 = symbols if symbols and symbols != "없음" else "대상 파일을 먼저 훑고 시작"
    return "\n".join([
        "> **비서 3줄 요약**",
        "> 1. 대상: " + str(target),
        "> 2. 먼저 볼 곳: " + line2,
        "> 3. 주의: 사실 카드의 '없음' 파일은 고치지 마세요. (`scout_ready: true`)",
    ])


count = 0
for f in sorted(q_wait.glob("*.md")):
    if count >= 5:
        break
    txt = f.read_text(encoding="utf-8", errors="ignore")
    if "## 🗂️ 지원팀 사전 조사" in txt or "## 🔎 헤르메스 사전 정찰" in txt:
        continue

    notes = []
    guide_target = "대상 파일 직접 확인"
    # 2026-12-14: 티켓·제안 .md 를 '고칠 코드 파일'로 오인하던 버그 수리.
    #   백로그_큐 안 문서, 날짜로 시작하는 티켓 이름, backups 경로는 대상이 아니다.
    def _is_doc_ref(p):
        name = pathlib.Path(p).name
        if "백로그_큐" in p or "/backups/" in p:
            return True
        if re.match(r'^(?:auto_)?\d{6,8}[-_]', name):
            return True
        if re.match(r'^(?:auto_)?\d{8}_', name):
            return True
        return False
    candidates = [c for c in sorted(set(re.findall(r'[\w\-./]+\.(?:py|html|js|css|md)', txt)))
                  if not _is_doc_ref(c)]
    for c in candidates[:5]:
        name = pathlib.Path(c).name
        found = []
        for r in search_roots:
            if r.exists():
                found.extend(list(r.rglob(name))[:2])
        if found:
            fp = found[0]
            sz = fp.stat().st_size // 1024
            try:
                lines = fp.read_text(encoding="utf-8", errors="ignore").splitlines()
                defs = [(idx + 1, l.strip()[:45]) for idx, l in enumerate(lines) if l.strip().startswith(("def ", "function ", "class "))][:3]
                sym_str = ", ".join(f"{ln}줄:{d}" for ln, d in defs) if defs else "없음"
                notes.append(f"- `{fp}` ({len(lines)}줄/{sz}KB) · 주요 심볼: {sym_str}")
                if guide_target == "대상 파일 직접 확인":
                    guide_target = f"`{fp.name}` ({defs[0][0]}줄 부근)" if defs else f"`{fp.name}` ({len(lines)}줄)"
            except Exception:
                notes.append(f"- `{fp}` ({sz}KB)")

    m_t = re.search(r'(?m)^title:\s*"?([^"\n]+)"?', txt)
    title_s = m_t.group(1) if m_t else f.stem
    rel = meili_related(title_s[:30])
    if rel:
        notes.append(f"- **참고할 유사 완료 티켓**: {' / '.join(rel)}")
    kb_rel = kb_related(title_s + " " + txt[:400], limit=3)
    if kb_rel:
        notes.append(f"- **옛 기록(지식검색)**: {' / '.join(kb_rel)}")
    if "pdf" in txt.lower() or "교재" in txt:
        notes.append("- **도구**: `n100-pdf-merge` / `Stirling-PDF(8081)` 우선 사용")
    if "유튜브" in txt or "음악" in txt:
        notes.append("- **도구**: `yt-dlp` 실행 시 전역 `bgutil(4416)` 자동 적용됨")
    if "알림" in txt or "푸시" in txt:
        notes.append("- **도구**: `n100-notify \"제목\" \"내용\"` 사용")
    if not notes:
        notes.append("- **특이사항**: 직접 경로 탐색 불필요 (`n100-search`로 관련 내역만 먼저 확인)")

    guide = _three_line_guide(guide_target, notes)
    sec = f"\n\n## 🗂️ 지원팀 사전 조사 (비서 메모 · {datetime.now().strftime('%H:%M')})\n{guide}\n" + "\n".join(notes) + "\n"
    if not f.exists() or not txt.lstrip().startswith("---"):  # 261213-1057: 유령·이동 파일에 메모 붙이지 않음
        continue
    f.write_text(txt.rstrip() + sec, encoding="utf-8")
    notify_event(f"사전 준비 완료: {f.stem[:24]}", f"지원팀 -> 실행팀: `{f.name}` 사전 조사 완료 ({guide_target} 확인 후 바로 작업하세요)")
    count += 1
    print("SCOUTED_NOTIFY:", f.name)

print("SCOUT_DONE:", count)


# SUPPORT_LLM_DESIGN_HOOK (2026-12-14): 지원팀 무료 LLM(18081)이 대기 티켓을 읽고 5줄 작업 설계서를 미리 붙여준다
def _fact_card_text(ticket_path_str, ticket_text):
    """scout_fact_card.py 를 불러 '확인한 것 / 못 한 것' 카드를 만든다. 실패하면 빈 문자열."""
    import subprocess, sys as _s, pathlib as _pl
    m = re.search(r'(?m)^id:\s*"?([^"\n]+)"?', ticket_text)
    tid = (m.group(1).strip() if m else _pl.Path(ticket_path_str).stem)
    script = _pl.Path(__file__).with_name("scout_fact_card.py")
    if not script.exists():
        return ""
    try:
        # 티켓이 아직 큐에 안 들어왔을 수 있으니 파일 경로를 그대로 넘긴다(--id 가 경로도 받는다).
        r = subprocess.run([_s.executable, str(script), "--id", str(ticket_path_str)],
                           capture_output=True, text=True, timeout=6)
        out = (r.stdout or "").strip()
        return out if out.startswith("## 🧾") else ""
    except Exception:
        return ""


LLM_DESIGN_TIMEOUT = 120   # 한 번의 LLM 호출 상한(2분컷)
LLM_MIN_BUDGET = 999999     # [0-TOKEN-261221] 기본 무토큰 모드(기계 사실카드만 부착, LLM 호출 생략)
_SCOUT_T0 = time.time()
SCOUT_BUDGET = float(os.environ.get("HERMES_SCOUT_BUDGET", "120"))

# '대상이 아예 없다'는 신호 — 확인된 파일이 하나도 없을 때만 이걸로 본다.
NO_TARGET_MARKS = (
    "특정 파일을 지목하지 않았습니다",
    "지목된 파일이 없어",
    "지목된 경로가 저장소에 없습니다",
)


def _budget_left():
    return SCOUT_BUDGET - (time.time() - _SCOUT_T0)


def _fact_card_sections(card):
    """사실 카드에서 '확인한 것' 과 '못 한 것' 두 칸의 항목만 뽑는다."""
    known, unknown = [], []
    cur = None
    for line in (card or "").splitlines():
        s = line.strip()
        if s.startswith("### 확인한 것"):
            cur = known
            continue
        if s.startswith("### 못 한 것"):
            cur = unknown
            continue
        if s.startswith("#"):
            cur = None
            continue
        if cur is not None and s.startswith("- "):
            cur.append(s[2:].strip())
    return known, unknown


def _has_confirmed_file(card):
    """사실 카드 '확인한 것' 칸에 실제로 존재하는 파일이 하나라도 있나."""
    known, _ = _fact_card_sections(card)
    for k in known:
        if "있음" in k and "없음" not in k:
            return True
    return False


def _is_no_target(card):
    if _has_confirmed_file(card):
        return False
    return any(m in (card or "") for m in NO_TARGET_MARKS)


def _unconfirmed_refs(todo, card):
    """설계서가 지목한 파일 중 사실 카드에서 '없음'으로 확인된 것을 찾는다."""
    _, unknown = _fact_card_sections(card)
    bad = []
    for u in unknown:
        name = u.split("없음")[0].strip().strip("`")
        if not name:
            continue
        base = name.split("/")[-1]
        if len(base) < 4:
            continue
        if base in (todo or ""):
            bad.append(name)
    return bad


def _three_slot_note(card, llm_ans, no_target, why=""):
    """3칸 템플릿 강제 — 칸은 늘 이 셋뿐이다. 자유 서술을 그대로 붙이지 않는다."""
    known, unknown = _fact_card_sections(card)
    if no_target:
        todo = ("- 지목된 파일이 확인되지 않았습니다. 담당자가 대상 파일을 먼저 정해야 합니다. "
                "(LLM 설계서는 만들지 않았습니다 — 토큰 0)")
    elif why:
        todo = ("- " + why + " 담당자가 직접 확인해야 합니다.")
    else:
        ans = (llm_ans or "").strip()
        todo = ans if len(ans) >= 20 else "- 설계서를 만들지 못했습니다. 담당자가 직접 확인해야 합니다."
        bad = _unconfirmed_refs(todo, card)
        if bad:
            todo = ("- ⚠ 이 설계서가 지목한 파일 중 기계로 확인되지 않은 것이 있습니다: "
                    + ", ".join("`" + b + "`" for b in bad[:5])
                    + ". 없는 파일을 고치지 마세요.\n" + todo)
    lines = [
        "## 🤖 지원팀 사전 작업 설계서 (3칸 템플릿 · 사실 카드 근거)",
        "### 1. 확인한 것",
        *(["- " + k for k in known] or ["- 사실 카드에 확인된 항목이 없습니다."]),
        "### 2. 아직 모르는 것",
        *(["- " + u for u in unknown] or ["- 사실 카드에 기록된 미확인 항목이 없습니다."]),
        "### 3. 다음 사람이 할 일",
        todo,
    ]
    return "\n".join(lines) + "\n"


def _append_llm_design_note(ticket_path_str, ticket_text):
    import json as _j, urllib.request as _ur, pathlib as _pl
    if "## 🤖 지원팀 사전 작업 설계서" in ticket_text:
        return False
    p = _pl.Path(ticket_path_str)
    snippet = ticket_text[:2800]
    already_card = "## 🧾 지원팀 사실 카드" in ticket_text
    card = "" if already_card else _fact_card_text(ticket_path_str, ticket_text)
    card_src = card or ticket_text
    no_target = _is_no_target(card_src)

    base = ticket_text.rstrip()
    if card:
        base = base + "\n\n" + card
    ans, why = "", ""
    _clear = False
    if not no_target and not os.environ.get("HERMES_SCOUT_FORCE_LLM"):
        _tp = list(dict.fromkeys(q.split("/")[-1] for q in re.findall(r'[\w\-./]+\.(?:py|js|html)', ticket_text[:2800])))
        if _tp and _has_confirmed_file(card_src):
            _clear = True
            ans = ("- 대상 파일(기계 확인): " + ", ".join("`%s`" % u for u in _tp[:3]) +
                   ". 사실 카드의 '확인한 것' 칸을 근거로 그 파일만 고친다.\n"
                   "- 수정 전 `.bak_YYYYMMDD` 백업, 수정 후 `python3 -m py_compile` 로 확인.\n"
                   "- 0원 로컬 템플릿 설계서(LLM 미호출).")
    if no_target:
        base = base.replace("(`scout_ready: true`)",
                            "(`scout_ready: false` — 지목된 파일을 기계로 확인하지 못했습니다)")
    else:
        left = 0 if _clear else _budget_left()
        if left < LLM_MIN_BUDGET:
            # 2분컷 무토큰 대체: 시간이 없으면 LLM 을 부르지 않는다.
            why = "이번 회차 시간 예산(%d초 남음)이 모자라 LLM 설계서를 만들지 않았습니다." % int(left)
        else:
            if card:
                prompt = (
                    "아래는 백로그 티켓과 기계가 확인한 사실 카드다. 사실 카드에 '없음'으로 나온 파일은 "
                    "지목하지 말고, 사실 카드에 있는 것만 근거로 한국어 5줄 이내 작업 설계서"
                    "(수정할 파일, 위치, 바꿀 내용, 주의점)를 써 줘. 코드는 쓰지 말고 요약만. "
                    "확인 안 된 것은 '확인 필요'라고 적어라.\n\n[기계 확인 사실 카드]\n"
                    + card + "\n\n[티켓]\n" + snippet
                )
            else:
                prompt = (
                    "아래 백로그 티켓과 사전 정찰 내용을 보고, 실행팀(키링·피클)이 1분 만에 착수할 수 있게 "
                    "한국어로 핵심만 5줄 이내의 작업 설계서(수정할 파일, 위치, 바꿀 내용, 주의점)를 작성해 줘. "
                    "코드를 직접 짜지 말고 요약 가이드만 줘.\n\n" + snippet
                )
            body = {
                "model": "stepfun/step-3.7-flash:free",
                "messages": [{"role": "user", "content": prompt}],
                "max_tokens": 1200,
                "temperature": 0.2,
            }
            tmo = max(3.0, min(LLM_DESIGN_TIMEOUT, left - 2))
            try:
                req = _ur.Request(
                    "http://127.0.0.1:18081/v1/chat/completions",
                    data=_j.dumps(body, ensure_ascii=False).encode("utf-8"),
                    headers={"Content-Type": "application/json",
                             **({"x-hermes-agent": os.environ["HERMES_AGENT_NAME"]}
                                if os.environ.get("HERMES_AGENT_NAME") else {})},
                )
                if os.getenv("V02_USAGE_CONTEXT","1") != "0":
                    from v02_usage_context import ticket
                    _id = re.search(r'(?m)^id:[ \t]*["\']?([\w.-]+)', ticket_text)
                    _tid = ticket((_id.group(1) if _id else None))
                    req.add_header("x-hermes-agent", "hermes_scout")
                    if _tid:
                        req.add_header("x-hermes-ticket-id", _tid)
                with _ur.urlopen(req, timeout=tmo) as r:
                    res = _j.loads(r.read().decode("utf-8", "replace"))
                ans = (res.get("choices") or [{}])[0].get("message", {}).get("content", "").strip()
            except Exception:
                why = "LLM 응답이 %d초 안에 오지 않아 설계서를 만들지 못했습니다." % int(tmo)

    out = base + "\n\n" + _three_slot_note(card_src, ans, no_target, "" if _clear else why)
    tmp = p.with_name(p.name + ".tmp_scout")
    tmp.write_text(out, encoding="utf-8")
    tmp.replace(p)
    # 공지 동기화: 티켓만 조용히 바뀌면 아무도 못 본다. 붙인 사실을 팀 이벤트로 한 번 알린다.
    tag = "(대상 파일 미확인 · LLM 미호출)" if no_target else ("(LLM 미호출)" if why else "")
    notify_event("지원팀 설계서 도착: " + p.stem[:24],
                 "지원팀 -> 실행팀: `" + p.name + "` 3칸 설계서" + tag + " 붙였습니다")
    return True


def _run_llm_design_batch(max_items=2):
    import pathlib as _pl
    wait_dir = _pl.Path("/home/fred9303/.hermes/local_queue/백로그_큐/대기")
    done = 0
    for f in sorted(wait_dir.glob("*.md")):
        if done >= max_items:
            break
        if _budget_left() < 5:
            print("LLM_DESIGN_STOP_BUDGET")
            break
        t = f.read_text(encoding="utf-8", errors="ignore")
        if "## 🤖 지원팀 사전 작업 설계서" in t:
            continue
        # 사실 카드가 붙은 티켓만 손댄다(카드 없이 LLM 부르면 근거 없이 지어낸다).
        if "## 🧾 지원팀 사실 카드" not in t:
            continue
        if _append_llm_design_note(str(f), t):
            done += 1
    print("LLM_DESIGN_ADDED:", done)
    return done


def _spawn_design_only():
    """예산이 짧은 호출자에서 LLM 설계를 떼어낸 한 판에 맡긴다(2분컷 유지)."""
    import subprocess, sys as _s
    try:
        env = {**os.environ, "HERMES_SCOUT_DESIGN_ONLY": "1", "HERMES_SCOUT_BUDGET": "120"}
        subprocess.Popen([_s.executable, str(pathlib.Path(__file__).resolve())],
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                         env=env, start_new_session=True)
        return True
    except Exception:
        return False


if os.environ.get("HERMES_SCOUT_DESIGN_ONLY") == "1":
    SCOUT_BUDGET = 120.0
    _SCOUT_T0 = time.time()
    _run_llm_design_batch(3)
elif _budget_left() >= LLM_MIN_BUDGET:
    _run_llm_design_batch(5)
else:
    print("LLM_DESIGN_SPAWNED:", _spawn_design_only())
