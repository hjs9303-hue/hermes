#!/usr/bin/env python3
"""빠른 후보 조회: 대기 티켓 머리말(2500자)만 읽어 잡을 수 있는 후보 최대 5줄.
큰 목록·티켓 전문을 받지 않기 위한 무토큰 헬퍼. 사용: kr3_next.py [--who 이름] [--limit 5]"""
import os, re, glob, json, datetime, argparse

Q = os.environ.get("QUEUE_ROOT", "/home/fred9303/.hermes/local_queue/백로그_큐")
BAD = ["비밀번호", "삭제", "구매", "결제", "키 발급", "키발급"]
KEYS = ("id", "owner", "ready", "priority", "prio", "status", "title", "tags", "kind",
        "decision_owner", "blocked_reason", "hold_reason", "gate_reason", "hq_hold",
        "blocked_by", "no_reclaim", "wait_human", "resume_after", "returned_at",
        "released_at", "stage", "tier", "files", "target_file", "target_files",
        "role_stage", "baton_at")

def clean(v):
    return v.strip().strip('"').strip("'").strip()

def meta(head):
    d = {}
    for k in KEYS:
        m = re.search(r"^" + k + r":[ \t]*(.*)$", head, re.M)
        if m:
            d[k] = clean(m.group(1))
    return d

def parse_dt(raw):
    s = clean(raw or "")
    if not s:
        return None
    s = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", s)
    if re.match(r"^\d{4}-\d{2}-\d{2} \d", s):
        s = s.replace(" ", "T", 1)
    try:
        dt = datetime.datetime.fromisoformat(s)
    except ValueError:
        return None
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    return dt

def owner_ok(owner, who):
    if not who:
        return True
    o = (owner or "").strip().lower()
    if not o or o in ("any", "미정", "none", "null"):
        return True
    return o == who.lower() or o == who.split("_")[0].lower()

def blocked(head, d, now, who):
    if any(x in (d.get("title", "") + d.get("tags", "")) for x in BAD):
        return True
    if d.get("ready", "").lower() not in ("true", "1", "yes", "y"):
        return True
    tid = d.get("id", "").upper()
    if d.get("kind", "").lower() in ("parent", "coordinator", "총괄", "부모"):
        return True
    if "-PJ" in tid and ("총괄" in d.get("title", "") or "총괄" in d.get("tags", "")):
        return True
    nr = d.get("no_reclaim", "").lower()
    if nr:
        names = [x for x in re.split(r"[,\s]+", nr) if x]
        if any(x in ("1", "true", "yes", "y") for x in names):
            return True
        if who and who.lower() in names:
            return True
    for k in ("gate_reason", "blocked_reason", "hold_reason", "hq_hold"):
        v = d.get(k, "")
        if v and not (k == "gate_reason" and v.startswith("부하 비정상")):
            return True
    if d.get("decision_owner") or d.get("blocked_by"):
        return True
    if d.get("wait_human", "").lower() in ("1", "true", "yes", "y"):
        return True
    if d.get("status") in ("보류", "취소"):
        return True
    ra = parse_dt(d.get("resume_after"))
    if ra and ra > now:
        return True
    for k in ("returned_at", "released_at"):
        rt = parse_dt(d.get(k))
        if rt and (now - rt) < datetime.timedelta(minutes=30):
            return True
    return False


def _norm_files(d):
    out = set()
    for k in ("files", "target_file", "target_files"):
        raw = d.get(k) or ""
        for part in re.split(r"[,\s]+", raw):
            part = part.strip().strip(chr(39) + chr(34)).replace(chr(92), "/")
            if not part or part in ("none", "null", "없음", "-"):
                continue
            out.add(os.path.basename(part).lower())
    return out

def role_ok(role_stage, role):
    """261221-BATON-QB1: kr3_next.py --role 필터 (support|exec|supervise). 한글 표기도 받는다."""
    if not role:
        return True
    r = (role_stage or "").strip().strip('"').lower()
    r = {"지원": "support", "실행": "exec", "총괄": "supervise"}.get(r, r)
    return r == str(role).strip().lower()


def active_inprog_files():
    used = set()
    for f in glob.glob(os.path.join(Q, "진행중", "*", "*.md")):
        try:
            with open(f, encoding="utf-8", errors="ignore") as fh:
                head = fh.read(2500)
            used |= _norm_files(meta(head))
        except OSError:
            continue
    return used

def main():
    ap = argparse.ArgumentParser(description="잡을 수 있는 후보 최대 5줄")
    ap.add_argument("--who", default="")
    ap.add_argument("--limit", type=int, default=5)
    ap.add_argument("--role", default="", help="역할 단계 필터: support|exec|supervise (role_stage 필드)")
    a = ap.parse_args()
    limit = max(1, min(a.limit, 10))
    now = datetime.datetime.now()
    busy_files = active_inprog_files()
    items = []
    for f in glob.glob(os.path.join(Q, "대기", "*.md")):
        try:
            with open(f, encoding="utf-8", errors="ignore") as fh:
                head = fh.read(2500)
        except OSError:
            continue
        d = meta(head)
        if blocked(head, d, now, a.who) or not owner_ok(d.get("owner"), a.who):
            continue
        if not role_ok(d.get("role_stage"), a.role):
            continue
        if busy_files & _norm_files(d):
            continue
        m = re.search(r"\d+", d.get("priority") or d.get("prio") or "9")
        pr = int(m.group(0)) if m else 9
        pw = 0 if ("선작업 결과" in head or "free_prework_" in head or d.get("baton_at")) else 1
        tid = d.get("id") or os.path.basename(f).split("_")[0]
        items.append((pr, pw, os.path.getmtime(f), tid, d.get("owner", "any"), d.get("title", "")[:60]))
    items.sort()
    if not items:
        print("후보 0건")
        return
    for pr, pw, mt, tid, owner, title in items[:limit]:
        print(f"{tid}\tp{pr}\t{owner}\t{title}")

if __name__ == "__main__":
    main()
