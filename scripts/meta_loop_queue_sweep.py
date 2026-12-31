#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""메타루프 제안함·보류 자동 훑기 (무토큰, 스크립트만).

메타루프 앱 검사(meta_loop_app_qa.py)가 돌 때마다 같이 실행된다.
- 제안함: 명시 승인된 것만 승인해 대기로, 대기 대표 티켓과 겹치면 합치고
  원본은 아카이브로 이동(삭제 없음). 반대·처리됨·의미없음은 내리기 목록만.
  결정 필요한 건 총괄 알림 목록으로. 나머지는 검토 대기로 센다.
- 보류: 재개 날짜가 지났거나 ready=true거나 선행이 전부 완료됐고,
  사람 결정·선점 금지·부모 총괄이 아니면 대기로 푼다.
  한 번에 최대 5건, 대기 20건 상한을 넘기지 않는다.
- 삭제는 절대 하지 않는다. 알림은 처리한 게 있거나 목록이 바뀔 때만 1건.
"""
import sys as _qdb_sys
if "/home/fred9303/.hermes/scripts" not in _qdb_sys.path:
    _qdb_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import qdb_query
import argparse, datetime, hashlib, json, os, re, time
from pathlib import Path

QUEUE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
SHARED = QUEUE.parent
LOG_DIR = Path("/home/fred9303/.hermes/logs/meta_loop_qa")
WORKER_STATUS_DIR = Path("/home/fred9303/.hermes/worker_status")
STATE_PATH = LOG_DIR / "queue_sweep_state.json"
RULES_PATH = LOG_DIR / "proposal_decision_rules.json"
LIST_PATH = SHARED / "메타루프_제안함보류_자동훑기.md"
MAX_ACTION = 5
WAIT_CAP_BASE = 12
WAIT_CAP_PER_IDLE = 2
WAIT_CAP_MIN = 12
WAIT_CAP_MAX = 40

DECISION_RE = re.compile(
    r"지우님\s*(승인|결정)|결정\s*필요|구독|결제|유료|API\s*키\s*발급|"
    r"비밀번호|삭제.*승인|승인.*삭제|큰\s*구조\s*변경")
APPROVED_RE = re.compile(
    r"(?m)^상태:\s*승인|지우님\s*승인\s*\(|총괄팀\s*승인\s*확정|승인\s*상태\s*확정")
DROP_RE = re.compile(
    r"이 제안은 처리되었습니다|반대\s*의견\s*확정|의미\s*없어짐|의미없음\s*확정|"
    r"다시 승인 대상으로 올라오지 않습니다")
HOLD_DECISION_RE = re.compile(
    r"승인\s*필요|지우님|시험\s*전|선점\s*금지|실행\s*금지|결정\s*필요|"
    r"부모\s*총괄|선점하지\s*않는다")
HOLD_DEPENDS_RE = re.compile(r"선행|완료\s*뒤|완료\s*후|파일\s*점유|depends_on")

DEFAULT_RULES = {
    "version": 1,
    "description": "총괄팀 판단 결과를 되먹이는 제안함 의미 분류 학습 규칙",
    "decision_keywords": [
        "지우님 승인", "지우님 결정", "결정 필요", "방향 결정",
        "유료", "결제", "구독", "비밀번호", "API 키 발급", "큰 구조 변경",
    ],
    "review_keywords": [
        "단순 개선", "화면 건강", "문구 정리", "표시 개선", "글자 또렷",
    ],
    "drop_keywords": [
        "이미 처리되었습니다", "반대 의견 확정", "의미없음 확정",
    ],
    "by_name": {},
    "learned_from_archive": {"approved": 0, "merged": 0, "dropped": 0, "reviewed": 0},
    "feedback_samples": [],
}


def count_idle_workers():
    """worker_status/*.json 에서 빈손(idle) 담당자 수를 센다."""
    if not WORKER_STATUS_DIR.exists():
        return 0
    idle = 0
    for p in WORKER_STATUS_DIR.glob("*.json"):
        if p.name.startswith("_") or ".bak" in p.name:
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
            if data.get("status") == "idle":
                idle += 1
        except Exception:
            continue
    return idle


def count_claimable(wait_files):
    """261218-10037: 대기 건수 옆에 '지금 선점 가능한 건수'를 같이 보이게 한다.

    queue_board._claim_gate_block 과 똑같은 판정을 그대로 불러 쓴다(기준 복제 금지).
    ready=false·재개일 전·파일 잠금·결정 대기·부모 총괄 등으로 막힌 것을 빼고 센다.
    실패하면 None 을 돌려 화면이 '–'로 표시하게 한다(0 으로 속이지 않는다).
    """
    try:
        import queue_board as qb
    except Exception:
        return None
    free = 0
    blocked = 0
    for f in wait_files:
        try:
            m, body = qb.parse(f)
            gate = qb._claim_gate_block(m, str(QUEUE), body)
        except Exception:
            blocked += 1
            continue
        if gate:
            blocked += 1
        else:
            free += 1
    return {"free": free, "blocked": blocked}


def dynamic_wait_cap(idle_workers):
    """빈손 담당자 수와 연동한 동적 대기 상한 (12~40건)."""
    return max(WAIT_CAP_MIN, min(WAIT_CAP_MAX, WAIT_CAP_BASE + idle_workers * WAIT_CAP_PER_IDLE))


def load_and_learn_rules(prop_root, dry_run=False):
    """총괄 판단 결과(아카이브·앞머리 hq_judgment)를 학습 규칙 파일로 되먹인다."""
    rules = json.loads(json.dumps(DEFAULT_RULES, ensure_ascii=False))
    if RULES_PATH.exists():
        try:
            saved = json.loads(RULES_PATH.read_text(encoding="utf-8"))
            if isinstance(saved, dict):
                rules.update(saved)
        except Exception:
            pass
    by_name = rules.setdefault("by_name", {})
    counts = {"approved": 0, "merged": 0, "dropped": 0, "reviewed": 0}
    arch_root = prop_root / "아카이브"
    if arch_root.exists():
        for f in arch_root.rglob("*.md"):
            rel = str(f.relative_to(arch_root))
            if "자동승인" in rel or "승인" in rel:
                counts["approved"] += 1
            elif "자동합침" in rel or "훑기" in rel:
                counts["merged"] += 1
            elif "반려" in rel or "내림" in rel or "폐기" in rel:
                counts["dropped"] += 1
            else:
                counts["reviewed"] += 1
    # 활성 제안·보강요청에 총괄이 직접 적은 hq_judgment / decision_owner 를 규칙에 반영
    for folder in (prop_root, prop_root / "보강요청"):
        if not folder.exists():
            continue
        for f in folder.glob("*.md"):
            d = fm(read(f)[:3000])
            j = d.get("hq_judgment", "").strip().lower()
            if j in ("decision", "review", "drop", "approve"):
                by_name[f.name] = j
            elif d.get("decision_owner", "").startswith("지우"):
                by_name.setdefault(f.name, "decision")
    rules["learned_from_archive"] = counts
    rules["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%S+09:00")
    if not dry_run or not RULES_PATH.exists():
        try:
            LOG_DIR.mkdir(parents=True, exist_ok=True)
            RULES_PATH.write_text(json.dumps(rules, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass
    return rules


def classify_proposal(fname, text, d, rules):
    """학습 규칙 우선, 그다음 정규식으로 제안 의미 분류. (분류, 근거) 반환."""
    by_name = rules.get("by_name", {})
    if fname in by_name:
        return by_name[fname], "learned"
    if d.get("decision_owner", "").startswith("지우") or d.get("wait_human") in ("yes", "true"):
        return "decision", "learned"
    for kw in rules.get("drop_keywords", []):
        if kw and kw in text:
            return "drop", "learned"
    if DROP_RE.search(text):
        return "drop", "regex"
    for kw in rules.get("decision_keywords", []):
        if kw and kw in text:
            return "decision", "learned"
    if DECISION_RE.search(text):
        return "decision", "regex"
    for kw in rules.get("review_keywords", []):
        if kw and kw in text:
            return "review", "learned"
    return "review", "default"


PROPOSAL_STATES = ("자료", "결정대기", "실행대기", "종료")
MATERIAL_RE = re.compile(r"도움\s*10가지|복리흡수|참고기록|외부\s*서비스\s*자료|자료\s*색인|흡수\s*자료")

def decision_triple(d, text):
    """결정대기 요건: 결정할 사람·질문·기한이 모두 적혔는지."""
    owner = any(d.get(k) for k in ("decision_owner", "결정자", "decision_by"))
    question = any(d.get(k) for k in ("decision_question", "결정질문", "결정할질문", "question")) \
        or bool(re.search(r"결정\s*(할\s*)?질문\s*[:：]", text))
    deadline = any(d.get(k) for k in ("decision_deadline", "decision_due", "결정기한", "기한", "deadline")) \
        or bool(re.search(r"결정\s*기한\s*[:：]", text))
    return owner and question and deadline

def proposal_state(fname, text, d, rules):
    """AA045: 제안 표시를 자료·결정대기·실행대기·종료 4상태로만 나눈다.

    명시 hq_judgment 우선. 결정대기는 사람·질문·기한이 모두 있을 때만.
    기록·외부자료·날짜/선행 보류는 결정 필요로 세지 않는다.
    """
    hq = d.get("hq_judgment", "").strip().lower()
    if hq == "decision":
        return "결정대기"
    if hq == "drop":
        return "종료"
    if hq in ("approve", "review"):
        return "실행대기"
    cls, _src = classify_proposal(fname, text, d, rules)
    if cls == "drop":
        return "종료"
    if MATERIAL_RE.search(fname + " " + d.get("title", "")):
        return "자료"
    if d.get("status") in ("승인", "approved") or d.get("auto_approve") == "true":
        return "실행대기"
    if cls == "decision" or d.get("decision_owner") or d.get("wait_human") in ("yes", "true"):
        return "결정대기" if decision_triple(d, text) else "자료"
    return "실행대기"

def age_tag(fname):
    m = re.match(r"(\d{4}-\d{2}-\d{2})", fname)
    if not m:
        return "", 0
    try:
        days = (datetime.date.today() - datetime.date.fromisoformat(m.group(1))).days
        if days >= 3:
            return f" ({days}일째)", days
        return "", days
    except ValueError:
        return "", 0


def classify_hold_reason(d, blocked, resume, deps, deps_done, today):
    """보류 사유 표준화: 선행 · 결정 · 날짜 · 기타."""
    if d.get("wait_human") in ("yes", "true") or d.get("decision_owner", "").startswith("지우") \
            or HOLD_DECISION_RE.search(blocked):
        return "결정"
    if (deps and not deps_done) or HOLD_DEPENDS_RE.search(blocked):
        return "선행"
    if str(resume or "").strip():
        from ticket_bug_scan import resume_due_now
        if not resume_due_now(resume, datetime.datetime.now()):
            return "날짜"
    return "기타"


def fm(text):
    m = re.match(r"---\n(.*?)\n---", text, re.S)
    d = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                d[k.strip()] = v.strip().strip('"').strip("'")
    return d


def norm_title(t):
    return re.sub(r"[^0-9a-z가-힣]", "", (t or "").lower())


def title_of(path, text, d):
    if d.get("title"):
        return d["title"]
    m = re.search(r"(?m)^#\s+(.+)$", text)
    return m.group(1).strip() if m else path.stem


def read(p):
    try:
        return p.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return ""


def set_fm(text, **kw):
    m = re.match(r"(---\n)(.*?)(\n---)", text, re.S)
    if not m:
        head = "---\n" + "\n".join(f"{k}: {v}" for k, v in kw.items()) + "\n---\n\n"
        return head + text
    lines = m.group(2).splitlines()
    for k, v in kw.items():
        done = False
        for i, line in enumerate(lines):
            if re.match(rf"{re.escape(k)}\s*:", line):
                lines[i] = f"{k}: {v}"
                done = True
                break
        if not done:
            lines.append(f"{k}: {v}")
    return m.group(1) + "\n".join(lines) + m.group(3) + text[m.end():]


def post_event(summary):
    ev = {"source": "meta_loop_qa", "status": "doing", "to": "any",
          "task": "메타루프 제안함·보류 자동훑기", "summary": summary}
    # 261227-156 통신정본-1: 직접 POST 대신 정본 post_event (실패 시 Redis 폴백)
    try:
        import queue_board_notify
        return queue_board_notify.post_event(ev, quiet=True) is not None
    except Exception:
        return False


def index_tickets():
    """id/제목 -> (폴더, 경로). 완료는 하위 프로젝트 폴더까지 본다."""
    by_id, by_title = {}, {}
    for sub in ("대기", "진행중", "보류", "완료"):
        root = QUEUE / sub
        if not root.exists():
            continue
        for f in root.rglob("*.md"):
            if ".bak" in f.name:
                continue
            d = fm(read(f)[:4000])
            tid = d.get("id", "")
            if tid and tid not in by_id:
                by_id[tid] = (sub, f)
            # 파일명 앞 id도 색인 (앞머리 없는 옛 티켓)
            m = re.match(r"(?:auto_)?(\d{6}-[A-Za-z0-9-]+|261217-[A-Za-z0-9-]+)_", f.name)
            if m and m.group(1) not in by_id:
                by_id[m.group(1)] = (sub, f)
            t = norm_title(d.get("title", ""))
            if t and t not in by_title:
                by_title[t] = (sub, f)
    return by_id, by_title


def _growth_input(out, d, state):
    if os.getenv("ENV")=="0" or os.getenv("META_GROWTH_ENGINE_V1","0")!="1" or state=="종료":
        return
    if not d.get("id") or not d.get("evidence_source") or not d.get("sample_n","").isascii() or not d["sample_n"].isdigit():
        return
    if d.get("meta_depth","1")!="1" or re.search(r"\d+\s*(일|주|개월|달)\s*(관찰|대기|유예)|observe_days|wait_days",d.get("rule_text",""),re.I):
        return
    fields = ("component_root","failure_mechanism","invariant_id","sample_n","evidence_source",
              "w_reach","w_prevent","w_vertical","w_compound","evidence_confidence","cost_penalty","risk_penalty")
    row={k:d[k] for k in fields if k in d}
    row.update(symptom_id=d["id"],components=[p.strip() for p in d.get("components","").split(",") if p.strip()])
    for flag in ("broken","is_symptom_only","reusable_recipe","new_utility","vertical_gain"):
        row[flag]=d.get(flag,"").lower() in ("true","1","yes")
    out.setdefault("improvements",[]).append(row)


def sweep(dry_run=False, event_fn=None):
    ts = time.strftime("%Y-%m-%dT%H:%M:%S+09:00")
    today = datetime.date.today().isoformat()
    try:
        import load_gate as _lg_mls
        _mls_load5 = float(_lg_mls.check(persist=False).get("load1") or 0.0)
    except Exception:
        _mls_load5 = 0.0
    if _mls_load5 > 15:
        return {"ts": ts, "skipped": f"부하(load5) {_mls_load5:.1f} > 15"}
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    by_id, by_title = index_tickets()
    _wait_files = qdb_query.list_paths(QUEUE, "대기")
    wait_count = len(_wait_files)
    claimable = count_claimable(_wait_files) or {}
    idle_workers = count_idle_workers()
    wait_cap = dynamic_wait_cap(idle_workers)
    prop_root = QUEUE / "제안함"
    rules = load_and_learn_rules(prop_root, dry_run=dry_run)
    out = {"ts": ts, "dry_run": dry_run, "wait_before": wait_count,
           "claimable_now": claimable.get("free"),
           "wait_blocked": claimable.get("blocked"),
           "idle_workers": idle_workers, "wait_cap": wait_cap,
           "wait_cap_formula": f"clamp({WAIT_CAP_MIN}..{WAIT_CAP_MAX}, {WAIT_CAP_BASE} + idle*{WAIT_CAP_PER_IDLE})",
           "proposal": {"total": 0, "approved": [], "merged": [], "drop_list": [],
                        "decision": [], "review_wait": [], "stale_count": 0,
                        "states": {k: 0 for k in PROPOSAL_STATES},
                        "state_lists": {k: [] for k in PROPOSAL_STATES},
                        "supplement": 0,
                        "supplement_breakdown": {"total": 0, "classified": 0,
                                                 "drop": 0, "decision": 0, "review_wait": 0},
                        "classified_by": {"learned": 0, "regex": 0, "default": 0},
                        "rules_path": str(RULES_PATH)},
           "hold": {"total": 0, "released": [], "releasable_waiting_cap": [],
                    "decision": [], "future": 0, "depends_wait": 0,
                    "ready_false": 0, "parent": 0,
                    "reason_counts": {"선행": 0, "결정": 0, "날짜": 0, "기타": 0},
                    "ready_false_reasons": {"선행": 0, "결정": 0, "날짜": 0, "기타": 0},
                    "unblock_candidates": []}}
    actions = 0

    # ---------- 제안함 (활성 + 보강요청 전수 분류) ----------
    active = sorted(prop_root.glob("*.md"))
    supplement = sorted((prop_root / "보강요청").glob("*.md")) \
        if (prop_root / "보강요청").exists() else []
    out["proposal"]["total"] = len(active)
    out["proposal"]["supplement"] = len(supplement)
    out["proposal"]["supplement_breakdown"]["total"] = len(supplement)
    for f in supplement:
        text = read(f)
        d = fm(text[:4000])
        title = title_of(f, text, d)
        age, days = age_tag(f.name)
        if days >= 3:
            out["proposal"]["stale_count"] += 1
        label = "보강요청/" + f.name
        dup = None
        if d.get("id") and d["id"] in by_id:
            dup = by_id[d["id"]]
        elif norm_title(title) in by_title:
            dup = by_title[norm_title(title)]
        cls, src = classify_proposal(f.name, text, d, rules)
        state = proposal_state(f.name, text, d, rules)
        _growth_input(out, d, state)
        out["proposal"]["states"][state] += 1
        out["proposal"]["state_lists"][state].append(label + age)
        out["proposal"]["classified_by"][src] = out["proposal"]["classified_by"].get(src, 0) + 1
        out["proposal"]["supplement_breakdown"]["classified"] += 1
        if state == "종료":
            out["proposal"]["drop_list"].append(label)
            out["proposal"]["supplement_breakdown"]["drop"] += 1
        elif dup and dup[1].resolve() != f.resolve():
            sub, rep = dup
            out["proposal"]["drop_list"].append(f"{label} (겹침:{sub}/{rep.name})")
            out["proposal"]["supplement_breakdown"]["drop"] += 1
        elif state == "결정대기":
            out["proposal"]["decision"].append(label + age)
            out["proposal"]["supplement_breakdown"]["decision"] += 1
        else:
            out["proposal"]["review_wait"].append(label + age)
            out["proposal"]["supplement_breakdown"]["review_wait"] += 1
    for f in active:
        text = read(f)
        d = fm(text[:4000])
        title = title_of(f, text, d)
        if DROP_RE.search(text):
            out["proposal"]["drop_list"].append(f.name)
            out["proposal"]["classified_by"]["regex"] += 1
            continue
        # 겹침: 같은 id/제목 티켓이 이미 있으면 대표에 합치거나 내리기 목록
        dup = None
        if d.get("id") and d["id"] in by_id:
            dup = by_id[d["id"]]
        elif norm_title(title) in by_title:
            dup = by_title[norm_title(title)]
        if dup and dup[1].resolve() != f.resolve():
            sub, rep = dup
            if sub == "대기" and actions < MAX_ACTION and not dry_run:
                marker = f"meta-queue-sweep:merged:{hashlib.sha1(f.name.encode()).hexdigest()[:10]}"
                rep_text = read(rep)
                if marker not in rep_text:
                    rep.write_text(rep_text + f"\n\n## 제안함 자동 합침 {ts}\n"
                                   f"- 제안: {f.name} ({title})\n- {marker}\n"
                                   f"- 원본은 제안함/아카이브/자동합침 으로 이동, 삭제 아님\n",
                                   encoding="utf-8")
                dest_dir = prop_root / "아카이브" / "자동합침" / today.replace("-", "")
                dest_dir.mkdir(parents=True, exist_ok=True)
                dest = dest_dir / f.name
                if not dest.exists() and f.exists():
                    os.rename(f, dest)
                    out["proposal"]["merged"].append(f"{f.name} -> {rep.name}")
                    actions += 1
                    continue
            out["proposal"]["drop_list"].append(f"{f.name} (겹침:{sub}/{rep.name})")
            continue
        approved = (d.get("status") in ("승인", "approved")
                    or d.get("auto_approve") == "true"
                    or bool(APPROVED_RE.search(text)))
        if approved and actions < MAX_ACTION and wait_count < wait_cap:
            if not dry_run:
                body = set_fm(text, status="대기", ready="true")
                body += f"\n\n## 메타루프 자동 승인 {ts}\n명시 승인 표시를 확인해 대기로 옮겼어요.\n"
                if not d.get("id"):
                    tid = "PROP-" + time.strftime("%y%m%d") + "-" + \
                        hashlib.sha1(f.name.encode()).hexdigest()[:6]
                    body = set_fm(body, id=tid, owner='"any"', prio="3",
                                  title=f'"{title}"', project='"협업관제_큐구조"')
                dest = QUEUE / "대기" / f.name
                if dest.exists():
                    out["proposal"]["decision"].append(f.name + " (대기 같은 이름 있음)")
                    continue
                arch = prop_root / "아카이브" / "자동승인" / today.replace("-", "")
                arch.mkdir(parents=True, exist_ok=True)
                if f.exists():
                    os.rename(f, dest)
                    dest.write_text(body, encoding="utf-8")
                    (arch / f.name).write_text(
                        f"# 자동 승인 기록 {ts}\n- 원본 제안: {f.name}\n"
                        f"- 대기 티켓으로 이동: {dest.name}\n", encoding="utf-8")
                wait_count += 1
            out["proposal"]["approved"].append(f.name)
            actions += 1
            continue
        age, days = age_tag(f.name)
        if days >= 3:
            out["proposal"]["stale_count"] += 1
        cls, src = classify_proposal(f.name, text, d, rules)
        state = proposal_state(f.name, text, d, rules)
        _growth_input(out, d, state)
        out["proposal"]["states"][state] += 1
        out["proposal"]["state_lists"][state].append(f.name + age)
        out["proposal"]["classified_by"][src] = out["proposal"]["classified_by"].get(src, 0) + 1
        if state == "종료":
            out["proposal"]["drop_list"].append(f.name)
        elif state == "결정대기":
            out["proposal"]["decision"].append(f.name + age)
        else:
            out["proposal"]["review_wait"].append(f.name + age)

    # ---------- 보류 (사유 표준화: 선행·결정·날짜·기타) ----------
    holds = sorted((QUEUE / "보류").rglob("*.md"))
    out["hold"]["total"] = len(holds)
    releasable = []
    for f in holds:
        text = read(f)
        d = fm(text[:5000])
        tid = d.get("id", f.stem)
        blocked = d.get("blocked_reason", "")
        if "PJ" in tid or "부모 총괄" in blocked:
            out["hold"]["parent"] += 1
            continue
        from ticket_bug_scan import resume_due_now
        resume = str(d.get("resume_after", "") or "").strip()
        resume_is_future = bool(resume) and not resume_due_now(resume, datetime.datetime.now())
        deps = [x.strip() for x in d.get("depends_on", "").split(",") if x.strip()]
        deps_done = bool(deps) and all(
            by_id.get(x, (None,))[0] == "완료" for x in deps)
        std_reason = classify_hold_reason(d, blocked, resume, deps, deps_done, today)
        out["hold"]["reason_counts"][std_reason] += 1
        if d.get("ready") != "true":
            out["hold"]["ready_false_reasons"][std_reason] += 1
        if d.get("wait_human") in ("yes", "true") or \
                d.get("decision_owner", "").startswith("지우"):
            if d.get("hq_judgment", "").strip().lower() == "decision" or decision_triple(d, text):
                out["hold"]["decision"].append(f.name)
            continue
        if resume_is_future:
            out["hold"]["future"] += 1
            if std_reason == "기타":
                out["hold"]["unblock_candidates"].append(f"{f.name} [사유:{blocked[:35] or '없음'}]")
            continue
        if deps and not deps_done:
            out["hold"]["depends_wait"] += 1
            continue
        if HOLD_DECISION_RE.search(blocked):
            if d.get("hq_judgment", "").strip().lower() == "decision" or decision_triple(d, text):
                out["hold"]["decision"].append(f.name)
            continue
        ready = d.get("ready") == "true"
        if not ready and str(d.get("ready") or "").strip().lower() == "false":
            # 261225: 사유(not_ready_reason·depends_on·status:split 및 다른 차단 필드)가 전혀 없는 고아 ready:false는 해제 가능
            _deps_o = [x.strip() for x in str(d.get("depends_on", "") or "").split(",") if x.strip() and x.strip().lower() not in ("[]", "none", "null")]
            _other = any(str(d.get(k, "") or "").strip() not in ("", "none", "null")
                         for k in ("blocked_reason", "hold_reason", "gate_reason", "hq_hold", "blocked_by", "decision_owner", "resume_after", "fail_reason", "no_reclaim"))
            if not (str(d.get("not_ready_reason", "") or "").strip() or _deps_o or str(d.get("status", "") or "").strip().lower() == "split" or _other
                    or str(d.get("wait_human", "") or "").strip().lower() in ("yes", "true", "1", "y")):
                ready = True
        resume_due = bool(resume) and not resume_is_future
        if ready or resume_due or deps_done:
            try:
                prio = int(d.get("prio") or d.get("priority") or 9)
            except ValueError:
                prio = 9
            releasable.append((prio, d.get("project_order", "999"), f, text))
        else:
            out["hold"]["ready_false"] += 1
            if std_reason == "기타":
                out["hold"]["unblock_candidates"].append(f"{f.name} [ready=false, 사유:{blocked[:35] or '없음'}]")
    releasable.sort(key=lambda x: (x[0], x[1], x[2].name))
    for prio, _ord, f, text in releasable:
        if actions >= MAX_ACTION or wait_count >= wait_cap:
            out["hold"]["releasable_waiting_cap"].append(f.name)
            continue
        if not dry_run:
            dest = QUEUE / "대기" / f.name
            if dest.exists() or not f.exists():
                out["hold"]["decision"].append(f.name + " (대기 같은 이름/사라짐)")
                continue
            body = set_fm(text, status="대기", ready="true")
            body += (f"\n\n## 메타루프 자동 재개 {ts}\n"
                     "재개 조건(날짜·ready·선행 완료)을 확인해 보류에서 대기로 풀었어요.\n")
            os.rename(f, dest)  # 먼저 옮겨 중복 사본이 생기지 않게
            dest.write_text(body, encoding="utf-8")
            wait_count += 1
        out["hold"]["released"].append(f.name)
        actions += 1
    out["wait_after"] = wait_count
    out["actions"] = actions

    # ---------- 목록·상태·알림 ----------
    def lines(title, items):
        return [f"\n## {title} ({len(items)}건)"] + \
               [f"- {x}" for x in items] or [f"\n## {title} (0건)"]
    rc = out["hold"]["reason_counts"]
    rfr = out["hold"]["ready_false_reasons"]
    sb = out["proposal"]["supplement_breakdown"]
    doc = [f"# 메타루프 제안함·보류 자동훑기 — {ts}", "",
           "메타루프 앱 검사가 돌 때마다 같이 훑어요. 삭제는 하지 않고 목록만 남겨요.",
           f"- 제안함 {out['proposal']['total']}건 + 보강요청 {out['proposal']['supplement']}건 "
           f"(보강요청 전수 분류: 내리기 {sb['drop']} · 결정 {sb['decision']} · 검토 {sb['review_wait']})",
           "- 제안 4상태: " + " · ".join(
               f"{k} {out['proposal']['states'][k]}" for k in PROPOSAL_STATES),
           f"- 오래된 제안(3일 이상): {out['proposal']['stale_count']}건 · "
           f"분류 근거: 학습규칙 {out['proposal']['classified_by']['learned']} · "
           f"정규식 {out['proposal']['classified_by']['regex']} · 기본 {out['proposal']['classified_by']['default']}",
           f"- 보류 {out['hold']['total']}건 (사유 표준화: 선행 {rc['선행']} · 결정 {rc['결정']} · 날짜 {rc['날짜']} · 기타 {rc['기타']})",
           f"- 보류 ready 아님 세부: 선행 {rfr['선행']} · 결정 {rfr['결정']} · 날짜 {rfr['날짜']} · 기타 {rfr['기타']}",
           f"- 대기 {out['wait_before']} -> {wait_count}건 (지금 선점 가능 "
           f"{claimable.get('free') if claimable.get('free') is not None else '–'}건 · "
           f"막힘 {claimable.get('blocked', 0)}건 · 동적 상한 {wait_cap}건, "
           f"빈손 담당자 {idle_workers}명 연동)",
           f"- 이번 처리: 승인 {len(out['proposal']['approved'])} · 합침 "
           f"{len(out['proposal']['merged'])} · 보류 재개 {len(out['hold']['released'])}"]
    doc += lines("승인해 대기로", out["proposal"]["approved"])
    doc += lines("대표 티켓에 합침", out["proposal"]["merged"])
    doc += lines("보류에서 대기로 풀음", out["hold"]["released"])
    doc += lines("풀 수 있지만 대기 상한·회차 상한으로 다음 회차",
                 out["hold"]["releasable_waiting_cap"])
    doc += lines("보류 기타 사유 (우선 검토·풀기 후보)", out["hold"]["unblock_candidates"][:30])
    doc += lines("내리기 목록 (삭제 아님, 총괄 확인 후 아카이브)",
                 out["proposal"]["drop_list"])
    doc += lines("자료 — 제안함", out["proposal"]["state_lists"]["자료"])
    doc += lines("결정대기 — 제안함", out["proposal"]["decision"])
    doc += lines("결정대기 — 보류", out["hold"]["decision"])
    doc += lines("실행대기 — 제안함", out["proposal"]["state_lists"]["실행대기"])
    doc += lines("종료 — 제안함", out["proposal"]["state_lists"]["종료"])
    doc += ["", f"보류 나머지: 재개일 미래 {out['hold']['future']} · 선행 대기 "
            f"{out['hold']['depends_wait']} · ready 아님 {out['hold']['ready_false']} · "
            f"부모 총괄 {out['hold']['parent']}"]
    if not dry_run:
        LIST_PATH.write_text("\n".join(doc) + "\n", encoding="utf-8")
        with open(LOG_DIR / "queue_sweep.jsonl", "a", encoding="utf-8") as fh:
            fh.write(json.dumps(out, ensure_ascii=False) + "\n")
    watch = hashlib.sha1(json.dumps(
        [out["proposal"]["decision"], out["proposal"]["drop_list"],
         out["proposal"]["review_wait"], out["hold"]["decision"],
         out["hold"]["releasable_waiting_cap"]],
        ensure_ascii=False, sort_keys=True).encode()).hexdigest()
    prev = {}
    if STATE_PATH.exists():
        try:
            prev = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        except Exception:
            prev = {}
    changed = prev.get("watch_hash") != watch
    out["list_changed"] = changed
    summary = {
        "ts": ts,
        "proposal_total": out["proposal"]["total"],
        "proposal_decision": len(out["proposal"]["decision"]),
        "proposal_states": out["proposal"]["states"],
        "proposal_review": len(out["proposal"]["review_wait"]),
        "proposal_stale": out["proposal"]["stale_count"],
        "proposal_supplement": out["proposal"]["supplement"],
        "proposal_drop": len(out["proposal"]["drop_list"]),
        "hold_total": out["hold"]["total"],
        "hold_decision": len(out["hold"]["decision"]),
        "hold_releasable": len(out["hold"]["released"]) + len(out["hold"]["releasable_waiting_cap"]),
        "hold_ready_false": out["hold"]["ready_false"],
        "hold_reasons": out["hold"]["reason_counts"],
        "wait_count": wait_count,
        "claimable_now": claimable.get("free"),
        "wait_blocked": claimable.get("blocked"),
        "wait_cap": wait_cap,
        "idle_workers": idle_workers,
    }
    if not dry_run:
        STATE_PATH.write_text(json.dumps(
            {"watch_hash": watch, "last_run": ts,
             "counts": {"proposal": out["proposal"]["total"],
                        "hold": out["hold"]["total"], "wait": wait_count},
             "summary": summary},
            ensure_ascii=False, indent=1), encoding="utf-8")
        if actions or changed:
            fn = event_fn or post_event
            out["event_sent"] = bool(fn(
                f"총괄팀: 메타루프 제안함·보류 자동훑기 — 승인 "
                f"{len(out['proposal']['approved'])}·합침 {len(out['proposal']['merged'])}·"
                f"보류 재개 {len(out['hold']['released'])}건 처리. "
                f"결정 필요 제안 {len(out['proposal']['decision'])}·보류 "
                f"{len(out['hold']['decision'])}건, 내리기 목록 "
                f"{len(out['proposal']['drop_list'])}건, 검토 대기 "
                f"{len(out['proposal']['review_wait'])}건. "
                f"목록: 공유/메타루프_제안함보류_자동훑기.md (삭제 없음)"))
    return out


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    print(json.dumps(sweep(dry_run=a.dry_run), ensure_ascii=False, indent=1))

