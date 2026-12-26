#!/usr/bin/env python3
"""0원 큐 자동정리 (261218-58, 지우님 승인 #38066). 개선보완판.

기본 실행은 읽기 전용 미리보기다. 파일 이동/수정/상태파일 기록은
--apply 를 명시했을 때만 한다. 타이머는 만들지 않는다.

1단: 대기·보류·거절·제안함 스캔 → 중복 판정, 6대 프로젝트 분류,
     4분면, 선행 P0/P1 승격 후보(근거 점수순 상위만 표시), 재개일 후보.
     거절 폴더가 없으면 취소 폴더를 거절로 간주해 읽기 전용으로 함께
     세되, 이동·합치기는 하지 않고 프로젝트/중복 판정에서는 뺀다.
2단: 대형·막힘 건을 역할별 배분 후보로 보고. --dispatch-payload 를
     붙이면 역할별 발송 문안(payload) 미리보기를 출력한다.
     실제 이벤트 발송은 하지 않는다(총괄팀 승인 영역).
"""
import argparse
import difflib
import glob
import json
import os
import re
import shutil
import sys
from collections import Counter, defaultdict
from datetime import date, datetime

DEFAULT_Q = "/home/fred9303/.hermes/local_queue/백로그_큐"
FOLDERS = ["대기", "보류", "거절", "제안함"]
REJECT_LABEL = "거절(취소)"  # 거절 폴더가 없을 때 취소 폴더를 이렇게 센다

PROJECT_MAP = [
    ("협업관제_큐구조", ["협업관제", "큐", "협업", "통합조직", "메타개선", "시스템"]),
    ("앱", ["뮤직", "음악", "공부", "교번", "뉴스", "생활앱", "대시보드",
            "앱공통", "업무", "앱테크", "투자앱"]),
    ("투자", ["투자"]),
    ("선작업", ["선작업", "흡수"]),
    ("백업_보안", ["백업", "보안"]),
    ("기타", ["기타", "리드레이", "서비스연동"]),
]
TITLE_KEYWORDS = [
    ("협업관제_큐구조", ["큐", "티켓", "총괄", "협업", "대시보드", "브릿지", "queue"]),
    ("앱", ["뮤직", "음악", "공부", "교번", "뉴스", "앱", "화면", "UI"]),
    ("투자", ["투자", "종목", "시세", "백테스트"]),
    ("선작업", ["선작업", "흡수", "조사"]),
    ("백업_보안", ["백업", "보안", "502", "감시"]),
]
URGENT_WORDS = ["오류", "실패", "병목", "보안", "차단", "막힘", "긴급", "502", "죽", "끊김"]
ROLE_RULES = [
    ("pickle_2", ["보안", "백업", "열쇠", "인증", "권한"]),
    ("gemini_agent", ["queue_board", "코어", "브릿지", "엔진", "게이트"]),
    ("muse", ["앱", "화면", "UI", "QA", "검수", "뮤직", "공부", "교번"]),
    ("muse_2", ["큐", "분할", "프로젝트", "4분면", "배분", "정리"]),
]
ROLE_DESC = {"muse_2": "큐·분할", "gemini_agent": "코어",
             "muse": "앱QA", "pickle_2": "보안"}


def parse_meta(txt):
    meta = {}
    if txt.startswith("---"):
        end = txt.find("\n---", 3)
        head = txt[3:end] if end > 0 else txt[:2000]
        for line in head.splitlines():
            m = re.match(r"^([A-Za-z_]+):\s*(.*)$", line.strip())
            if m:
                meta[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    return meta


def _ready_false_legit(meta):
    """261225: ready:false라도 사유(not_ready_reason·depends_on·status:split 및 다른 차단 필드)가 있어야 진짜 차단.
    사유가 전혀 없는 고아 ready:false는 차단으로 보지 않는다.
    """
    deps = str(meta.get("depends_on") or "").strip()
    other = any(str(meta.get(k) or "").strip() not in ("", "[]", "none", "null")
                for k in ("blocked_reason", "hold_reason", "gate_reason", "hq_hold", "blocked_by",
                          "decision_owner", "resume_after", "fail_reason"))
    return (bool(str(meta.get("not_ready_reason") or "").strip())
            or deps not in ("", "[]", "none", "null")
            or str(meta.get("status") or "").strip().lower() == "split"
            or other
            or str(meta.get("wait_human") or "").strip().lower() in ("1", "true", "yes", "y")
            or str(meta.get("no_reclaim") or "").strip().lower() not in ("", "0", "false", "no", "n"))


def norm_title(title):
    """제목 정규화. 예전 48자 절단은 앞부분만 같은 QA 티켓을 중복으로
    오탐해서, 전체 제목을 쓴다."""
    return re.sub(r"[\s_\-\[\]\(\)\]:·/]+", "", title or "").lower()


def tokens(text):
    return {w for w in re.findall(r"[0-9A-Za-z가-힣_]{2,}", (text or "").lower())}


def classify_project(meta, title):
    raw = meta.get("project", "")
    for canon, keys in PROJECT_MAP:
        if any(k in raw for k in keys):
            return canon, raw, False
    for canon, keys in TITLE_KEYWORDS:
        if any(k in title for k in keys):
            return canon, raw, True
    return "기타", raw, True


def quadrant(meta, title, today):
    try:
        pri = int(meta.get("priority", meta.get("prio", "50")))
    except ValueError:
        pri = 50
    from ticket_bug_scan import parse_resume, resume_due_now
    raw_ra = meta.get("resume_after", "")
    future = bool(str(raw_ra or "").strip()) and (parse_resume(raw_ra) is not None) and (not resume_due_now(raw_ra, datetime.now()))
    blocked = bool(meta.get("blocked_by") or meta.get("waiting_for")) or \
        (meta.get("ready", "").lower() == "false" and _ready_false_legit(meta))
    urgent = pri == 0 or any(w in title for w in URGENT_WORDS)
    important = pri <= 1 or meta.get("size") in ("중간", "큼")
    if urgent and important and not future:
        q = 1
    elif important:
        q = 2
    elif urgent:
        q = 3
    else:
        q = 4
    return q, pri, future, blocked


def scan(qroot):
    today = date.today().isoformat()
    tickets, missing = [], []
    # 거절 폴더가 없으면 취소 폴더를 거절로 간주(읽기 전용 집계만)
    folder_map = []
    for folder in FOLDERS:
        if os.path.isdir(os.path.join(qroot, folder)):
            folder_map.append((folder, folder))
        elif folder == "거절" and os.path.isdir(os.path.join(qroot, "취소")):
            folder_map.append((REJECT_LABEL, "취소"))
        else:
            missing.append(folder)
    for label, real in folder_map:
        pat = os.path.join(qroot, real, "**", "*.md") if real == "보류" else os.path.join(qroot, real, "*.md")
        for p in sorted(glob.glob(pat, recursive=(real == "보류"))):
            try:
                txt = open(p, encoding="utf-8", errors="ignore").read()
            except OSError:
                continue
            meta = parse_meta(txt)
            title = meta.get("title") or os.path.basename(p)
            proj, raw_proj, guessed = classify_project(meta, title)
            quad, pri, future, blocked = quadrant(meta, title, today)
            body = txt.split("\n---", 1)[-1] if txt.startswith("---") else txt
            # 양식 문구(사전조사·선작업·진행기록)는 본문 유사도를 부풀려 뺀다
            body = re.split(r"##\s*(?:🗂️\s*지원팀 사전 조사|선작업 결과|진행 기록)",
                            body)[0]
            tickets.append({
                "id": meta.get("id", "?"), "folder": label, "folder_real": real,
                "path": p, "file": os.path.basename(p), "title": title,
                "owner": meta.get("owner", ""), "priority": pri,
                "size": meta.get("size", "미지정"), "project": proj,
                "tier": meta.get("tier", ""),
                "recipe": ("레시피" in txt or "recipe" in txt.lower()),
                "project_raw": raw_proj, "project_guessed": guessed,
                "quadrant": quad, "resume_after": meta.get("resume_after", ""),
                "future_resume": future, "blocked": blocked,
                "norm": norm_title(title),
                "title_tokens": tokens(title),
                "body_tokens": tokens(body[:6000]),
                "files_ref": sorted(set(re.findall(
                    r"[\w가-힣./-]+\.(?:py|js|html|css|json|md|sh)", txt))),
                "refs": sorted(set(re.findall(r"2612\d{2}-[A-Za-z0-9]+", txt))),
            })
    return tickets, missing, today


def _resume_passed(raw):
    m = re.match(r"(\d{4}-\d{2}-\d{2})(?:[ T](\d{2}:\d{2}))?", raw or "")
    if not m:
        return False
    when = m.group(1) + " " + (m.group(2) or "00:00")
    return when <= datetime.now().strftime("%Y-%m-%d %H:%M")


def _jaccard(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def dup_pairs(active):
    """활성 폴더(대기·보류·제안함) 안에서 중복 쌍을 근거와 함께 판정.

    확정중복: 제목 유사도 0.97 이상 + 본문 유사도 0.5 이상
    (제목이 사실상 같으면 본문 0.35 이상). 후보: 제목 유사도 0.85 이상.
    같은 파일/참조는 근거로만 붙이고 확정 조건으로는 쓰지 않는다
    (양식 티켓끼리 공통 참조가 많아 오탐이 된다).
    그 아래는 오탐으로 보고 버린다(개수만 센다).
    """
    pairs, dropped = [], 0
    for i in range(len(active)):
        for j in range(i + 1, len(active)):
            a, b = active[i], active[j]
            if a["id"] == b["id"] and a["id"] != "?":
                sim = 1.0
            else:
                # 토큰이 거의 안 겹치면 비싼 유사도 계산을 건너뛴다
                if _jaccard(a["title_tokens"], b["title_tokens"]) < 0.35 \
                        and a["norm"][:24] != b["norm"][:24]:
                    continue
                sim = difflib.SequenceMatcher(None, a["norm"], b["norm"]).ratio()
            if sim < 0.85:
                if a["norm"][:24] and a["norm"][:24] == b["norm"][:24]:
                    dropped += 1  # 앞부분만 같아 예전 방식이면 오탐이던 쌍
                continue
            body_sim = _jaccard(a["body_tokens"], b["body_tokens"])
            shared_files = sorted(set(a["files_ref"]) & set(b["files_ref"]))
            shared_refs = sorted((set(a["refs"]) & set(b["refs"]))
                                 - {a["id"], b["id"]})
            confirmed = (sim >= 0.97 and body_sim >= 0.5) or \
                (sim >= 0.995 and body_sim >= 0.35)
            pairs.append({
                "verdict": "확정중복" if confirmed else "후보",
                "title_similarity": round(sim, 3),
                "body_similarity": round(body_sim, 3),
                "shared_files": shared_files[:5],
                "shared_refs": shared_refs[:5],
                "same_project": a["project"] == b["project"],
                "tickets": [{"id": t["id"], "folder": t["folder"],
                             "file": t["file"], "title": t["title"][:80]}
                            for t in (a, b)],
            })
    pairs.sort(key=lambda p: (p["verdict"] != "확정중복",
                              -p["title_similarity"]))
    return pairs, dropped


def analyse(tickets, today):
    active = [t for t in tickets if t["folder"] != REJECT_LABEL]
    pairs, dropped = dup_pairs(active)

    dependents = Counter()
    ids = {t["id"] for t in active}
    for t in active:
        for r in t["refs"]:
            if r in ids and r != t["id"]:
                dependents[r] += 1

    promote, dispatch = [], []
    for t in tickets:
        if t["folder"] != "대기":
            continue
        dep = dependents[t["id"]]
        reasons, score = [], 0
        if dep >= 2:
            reasons.append(f"다른 티켓 {dep}건이 참조(선행)")
            score += dep * 10
        if t["priority"] > 1 and t["quadrant"] == 1:
            reasons.append("1분면인데 priority>1")
            score += 15
        if "선행" in t["title"] and t["priority"] > 1:
            reasons.append("제목에 선행 표시")
            score += 10
        # 261220-1047: 막힌 티켓(ready=false·선행대기·미래 재개일)은 승격 후보에서 제외한다.
        # 막힘에 가점을 주면 결정·우산 티켓이 P0 후보 상위를 차지해 잡을 수 있는 일이 밀린다.
        if t["blocked"] or t["future_resume"]:
            reasons = []
        if t["priority"] == 0:
            reasons = []  # 이미 최우선이라 승격 대상 아님
        if reasons and (dep >= 2 or t["priority"] > 1):
            promote.append({
                "id": t["id"], "title": t["title"],
                "priority": t["priority"], "quadrant": t["quadrant"],
                "dependents": dep, "score": score,
                "to": "P0" if dep >= 3 else "P1", "reasons": reasons})
        if (t["priority"] == 0 and (t["size"] in ("큼", "미지정") or t["blocked"])) or \
                (t["priority"] == 1 and t["blocked"]):
            role = "muse_2"
            for r, keys in ROLE_RULES:
                if any(k in t["title"] for k in keys):
                    role = r
                    break
            dispatch.append({"id": t["id"], "title": t["title"], "role": role,
                             "size": t["size"], "blocked": t["blocked"]})
    promote.sort(key=lambda c: (-c["score"], c["priority"], c["id"]))
    for rank, c in enumerate(promote, 1):
        c["rank"] = rank

    # 역할별 발송 문안 미리보기 (실제 발송 아님)
    payloads = []
    by_role = defaultdict(list)
    for c in dispatch:
        by_role[c["role"]].append(c)
    for role in sorted(by_role):
        items = by_role[role]
        payloads.append({
            "to": role, "role_desc": ROLE_DESC.get(role, ""),
            "task": f"[병렬배분 후보] {ROLE_DESC.get(role, role)} {len(items)}건 검토 요청",
            "summary": "; ".join(f"{c['id']} {c['title'][:40]}" for c in items),
            "ticket_ids": [c["id"] for c in items],
            "note": "미리보기 문안일 뿐 발송하지 않음 — 발송은 총괄팀 승인 뒤",
        })

    # 쌍을 묶음으로 접어 보고한다 (양식 티켓 형제끼리 쌍이 폭증하는 것 방지)
    parent = {}
    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x
    for p in pairs:
        a, b = (x["file"] for x in p["tickets"])
        parent[find(a)] = find(b)
    clusters = defaultdict(list)
    for f in list(parent):
        clusters[find(f)].append(f)
    dup_clusters = sorted((sorted(v) for v in clusters.values()),
                          key=len, reverse=True)
    # 묶음 단위 보고용 상세 (2026-12-18 muse_3: 후보 쌍 폭증을 묶음 한 줄로 접음)
    by_file = {t["file"]: t for t in active}
    dup_cluster_details = []
    for members in dup_clusters:
        mset = set(members)
        cpairs = [pp for pp in pairs
                  if all(x["file"] in mset for x in pp["tickets"])]
        dup_cluster_details.append({
            "members": [{"id": by_file[f]["id"], "folder": by_file[f]["folder"],
                         "file": f} for f in members if f in by_file],
            "pair_count": len(cpairs),
            "confirmed_count": sum(1 for pp in cpairs
                                   if pp["verdict"] == "확정중복"),
            "max_title_similarity": max(
                (pp["title_similarity"] for pp in cpairs), default=0),
        })

    return {
        "date": today,
        "counts": dict(Counter(t["folder"] for t in tickets)),
        "rejected_source": ("취소 폴더를 거절로 간주(읽기 전용 집계, 이동 없음)"
                            if any(t["folder"] == REJECT_LABEL for t in tickets)
                            else "거절 폴더 사용"),
        "projects": dict(Counter(t["project"] for t in active)),
        "project_guessed": sum(1 for t in active if t["project_guessed"]),
        "quadrants_waiting": dict(Counter(
            str(t["quadrant"]) for t in tickets if t["folder"] == "대기")),
        "dup_pairs": pairs,
        "dup_confirmed": sum(1 for p in pairs if p["verdict"] == "확정중복"),
        "dup_candidates": sum(1 for p in pairs if p["verdict"] == "후보"),
        "dup_false_positive_dropped": dropped,
        "dup_clusters": dup_clusters,
        "dup_cluster_details": dup_cluster_details,
        "promote_candidates": promote,
        "dispatch_candidates": dispatch,
        "dispatch_payloads": payloads,
        "expired_resume": [t["id"] for t in tickets
                           if t["folder"] == "대기" and _resume_passed(t["resume_after"])],
        "future_resume_waiting": [t["id"] for t in tickets
                                  if t["future_resume"] and t["folder"] == "대기"],
    }


def is_light_candidate(t):
    """261219-491: 레시피 + size=작음 + tier 미지정 -> tier: light.
    중간·큼과 이미 tier가 정해진 티켓은 건드리지 않는다."""
    return (t.get("folder") == "대기" and t.get("size") == "작음"
            and t.get("recipe") and not t.get("tier"))


def apply_changes(qroot, tickets, report, today):
    """명시 --apply 때만: 미래 재개일→대기(막힘) 표시(2026-12-22 보류 폐지), 확정중복(대기 쪽)→_중복아카이브,
    만료 재개일 잠금 해제. 후보 등급은 건드리지 않는다. 삭제 없음."""
    moved_hold = archived = unblocked = skipped = tagged_light = 0
    dup_dir = os.path.join(qroot, "대기", "_중복아카이브")
    os.makedirs(dup_dir, exist_ok=True)

    def safe_move(src, dst_dir):
        dst = os.path.join(dst_dir, os.path.basename(src))
        if os.path.exists(dst):
            return False
        shutil.move(src, dst)
        return True

    # 확정중복 쌍에서 대기 폴더 쪽 파일만 아카이브 대상(쌍당 최신 1건 유지)
    dup_files = set()
    for p in report["dup_pairs"]:
        if p["verdict"] != "확정중복":
            continue
        waiting = [x for x in p["tickets"] if x["folder"] == "대기"]
        for x in sorted(waiting, key=lambda x: x["file"])[:-1] \
                if len(waiting) == len(p["tickets"]) else waiting:
            dup_files.add(x["file"])

    for t in tickets:
        if t["folder"] != "대기":
            continue
        if is_light_candidate(t):
            txt = open(t["path"], encoding="utf-8", errors="ignore").read()
            if txt.startswith("---"):
                nt = txt.replace("\n---", "\ntier: \"light\"\n---", 1)
                if nt != txt:
                    open(t["path"], "w", encoding="utf-8").write(nt)
                    tagged_light += 1
        if t["future_resume"]:
            # 2026-12-22 보류 폐지: 폴더 이동 없이 대기(막힘)으로 표시만 한다.
            txt = open(t["path"], encoding="utf-8", errors="ignore").read()
            nt = re.sub(r"^status:.*$", 'status: "대기"', txt, count=1, flags=re.M)
            nt = re.sub(r"^ready:.*$", 'ready: "false"', nt, count=1, flags=re.M)
            if "blocked_reason:" not in nt[:2000]:
                nt = nt.replace("---\n", '---\nblocked_reason: "재개일 미래(resume_after) — 대기(막힘)"\n', 1)
            if nt != txt:
                open(t["path"], "w", encoding="utf-8").write(nt)
            moved_hold += 1
            continue
        if t["file"] in dup_files:
            if safe_move(t["path"], dup_dir):
                archived += 1
            else:
                skipped += 1
            continue
        from ticket_bug_scan import parse_resume, resume_due_now
        raw_r = str(t.get("resume_after") or "").strip()
        if raw_r and parse_resume(raw_r) is not None and resume_due_now(raw_r, datetime.now()):
            txt = open(t["path"], encoding="utf-8", errors="ignore").read()
            nt = re.sub(r"^resume_after:.*\n", "", txt, flags=re.M)
            nt = re.sub(r"^ready:\s*false", "ready: true", nt, flags=re.M)
            if nt != txt:
                open(t["path"], "w", encoding="utf-8").write(nt)
                unblocked += 1
    return {"moved_future_to_hold": moved_hold, "archived_duplicates": archived,
            "unblocked_expired": unblocked, "skipped_collision": skipped,
            "tagged_tier_light": tagged_light}


def main():
    ap = argparse.ArgumentParser(description="0원 큐 자동정리 (기본: 읽기 전용 미리보기)")
    ap.add_argument("--apply", action="store_true",
                    help="실제로 이동/수정하고 상태파일을 쓴다 (기본은 미리보기)")
    ap.add_argument("--json", action="store_true", help="JSON으로 출력")
    ap.add_argument("--queue-root", default=DEFAULT_Q)
    ap.add_argument("--limit", type=int, default=15, help="후보 목록 표시 상한")
    ap.add_argument("--promote-limit", type=int, default=10,
                    help="선행 승격 후보 상위 표시 건수 (나머지는 접음)")
    ap.add_argument("--dispatch-payload", action="store_true",
                    help="역할별 발송 문안(payload) 미리보기 출력 (발송 안 함)")
    ap.add_argument("--routines", action="store_true",
                    help="5분야 10종 0원 자동 루틴(zero_routines.py)을 이어서 실행 (261218-42)")
    ap.add_argument("--routines-apply", action="store_true",
                    help="루틴 중 안전한 것만 실제 적용 (zero_routines.py --apply)")
    ap.add_argument("--routines-only", default="",
                    help="루틴 이름 일부로 골라 돌리기 (예: r03)")
    args = ap.parse_args()

    if args.routines or args.routines_apply or args.routines_only:
        import subprocess
        _cmd = ["/usr/bin/python3", "/home/fred9303/.hermes/scripts/zero_routines.py"]
        if args.routines_apply:
            _cmd.append("--apply")
        if args.routines_only:
            _cmd.append("--only=" + args.routines_only)
        _r = subprocess.run(_cmd, timeout=60)
        return _r.returncode

    tickets, missing, today = scan(args.queue_root)
    report = analyse(tickets, today)
    report["mode"] = "apply" if args.apply else "preview(읽기 전용)"
    report["missing_folders"] = missing
    report["total"] = len(tickets)
    if args.apply:
        report["applied"] = apply_changes(args.queue_root, tickets, report, today)
        state = "/home/fred9303/.hermes/state/triage_summary.json"
        os.makedirs(os.path.dirname(state), exist_ok=True)
        open(state, "w", encoding="utf-8").write(
            json.dumps(report, ensure_ascii=False, indent=2))

    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0
    print(f"TRIAGE_{'APPLY' if args.apply else 'PREVIEW'} {today} 총 {report['total']}건 "
          f"{report['counts']} 없는폴더={missing or '없음'}")
    print(f"거절 집계: {report['rejected_source']}")
    print(f"6대 프로젝트(활성 폴더만): {report['projects']} "
          f"(제목 추정 {report['project_guessed']}건)")
    print(f"대기 4분면: {report['quadrants_waiting']}")
    print(f"중복 판정: 확정 {report['dup_confirmed']}쌍 · 후보 "
          f"{report['dup_candidates']}쌍 · 오탐으로 버림 "
          f"{report['dup_false_positive_dropped']}쌍 · 묶음 "
          f"{len(report['dup_clusters'])}개 (가장 큰 묶음 "
          f"{len(report['dup_clusters'][0]) if report['dup_clusters'] else 0}건)")
    # 확정중복만 쌍으로, 후보는 묶음 한 줄씩 (쌍 폭증 방지)
    shown_pairs = [p for p in report["dup_pairs"]
                   if p["verdict"] == "확정중복"][:args.limit]
    for p in shown_pairs:
        ev = []
        if p["shared_files"]:
            ev.append("같은파일 " + ",".join(p["shared_files"][:2]))
        if p["shared_refs"]:
            ev.append("같은참조 " + ",".join(p["shared_refs"][:2]))
        print(f"  DUP[{p['verdict']}] 제목유사 {p['title_similarity']} "
              f"본문유사 {p['body_similarity']} {' '.join(ev)} :: " +
              " / ".join(f"{x['id']}({x['folder']})" for x in p["tickets"]))
    for c in report.get("dup_cluster_details", [])[:args.limit]:
        if c["confirmed_count"] and c["pair_count"] == c["confirmed_count"]:
            continue  # 확정 쌍으로 이미 표시한 묶음
        ids = ", ".join(f"{m['id']}({m['folder']})" for m in c["members"][:8])
        more = f" 외 {len(c['members']) - 8}건" if len(c["members"]) > 8 else ""
        print(f"  CLUSTER {len(c['members'])}건 · 후보 {c['pair_count']}쌍 · "
              f"최고 제목유사 {c['max_title_similarity']} :: {ids}{more}")
    prom = report["promote_candidates"]
    print(f"선행 승격 후보 {len(prom)}건 (근거 점수순 상위 "
          f"{min(args.promote_limit, len(prom))}건만 표시)")
    for c in prom[:args.promote_limit]:
        print(f"  PROMOTE #{c['rank']} 점수{c['score']} {c['id']} "
              f"pri{c['priority']}→{c['to']} 참조{c['dependents']}건 "
              f"{';'.join(c['reasons'])} {c['title'][:50]}")
    if len(prom) > args.promote_limit:
        rest = prom[args.promote_limit:]
        print(f"  … 나머지 {len(rest)}건 접음 (점수 {rest[0]['score']}~"
              f"{rest[-1]['score']}): " + ",".join(c["id"] for c in rest[:20])
              + ("…" if len(rest) > 20 else ""))
    print(f"총괄팀 병렬배분 후보 {len(report['dispatch_candidates'])}건 "
          f"{dict(Counter(c['role'] for c in report['dispatch_candidates']))}")
    for c in report["dispatch_candidates"][:args.limit]:
        print(f"  DISPATCH {c['role']} {c['id']} 규모={c['size']} "
              f"막힘={c['blocked']} {c['title'][:50]}")
    if args.dispatch_payload:
        print("발송 문안 미리보기 (실제 발송 안 함):")
        for pl in report["dispatch_payloads"]:
            print("  PAYLOAD " + json.dumps(pl, ensure_ascii=False))
    _lc = [t["id"] for t in tickets if is_light_candidate(t)]
    print(f"tier:light 자동태깅 후보(레시피+작음+tier없음) {len(_lc)}건 {_lc}")
    print(f"재개일 만료(잠금해제 후보) {report['expired_resume']}")
    print(f"재개일 미래(보류 후보) {report['future_resume_waiting']}")
    if args.apply:
        print(f"적용 결과: {report['applied']}")
    else:
        print("미리보기라 아무것도 옮기거나 고치지 않았습니다. 적용은 --apply")
    return 0


if __name__ == "__main__":
    sys.exit(main())
