#!/usr/bin/env python3
"""교훈 정본 저장소 — 쓰기 1곳, 읽기 1곳 (261217-9905).

흩어져 있던 lesson_*.py 6종(log/ingest/promote/reindex/harvest/attach)을
이 파일 하나로 통폐합했다. 남기는 것은 '정예 3종'뿐이다.

  kind = failure   : 실패·막힘(needs_help/failed)의 5-Why 원인 + 해결책
  kind = fake_done : 가짜완료 차단 사유(완료 게이트·검증 반려)
  kind = trap      : 다음 작업에서 꼭 피해야 할 함정 1줄

단순 성공은 저장하지 않는다('2회 연속 실패' 같은 기계적 문구도 저장 금지).

정본 파일: /mnt/nas_10tb/hermes/04_에이전트_협업/공유/지표/교훈정본.jsonl
승격 보고 : 같은 (영역, kind) 교훈이 3회 누적되면 공유/스킬/자동승격_교훈.md 에
            규칙 후보로 올리고 총괄팀 보고 줄을 남긴다.

사용:
  lesson_store.py write --kind trap --area music_build --title "..." \
      --one-line "..." [--cause "..."] [--fix "..."] [--ticket 261217-xx] [--agent keyring_3]
  lesson_store.py read "티켓 제목"          # claim 시 자동 첨부용
  lesson_store.py promote                    # 3회 누적 승격 검사
  lesson_store.py retire --days 30 [--dry]   # 30일 무재발 교훈 아카이브 이동
  lesson_store.py stats
"""
import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timedelta

SHARED = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유"
STORE = os.path.join(SHARED, "지표", "교훈정본.jsonl")
PROMOTE_MD = os.path.join(SHARED, "스킬", "자동승격_교훈.md")
KINDS = ("failure", "fake_done", "trap")
PROMOTE_AT = 3

# 기계적 문구 — 저장 금지
BANNED = re.compile(r"^\s*\d+\s*회\s*연속\s*실패|^\s*2회\s*연속\s*실패\s*$")


def _now():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _norm(s):
    s = re.sub(r"\d{4}-\d{2}-\d{2}", "", s or "")
    s = re.sub(r"2612\d\d-\d+", "", s)
    s = re.sub(r"\d+", "#", s)
    return re.sub(r"\s+", " ", s).strip().lower()


def norm_area(raw):
    """영역 이름을 깨끗한 slug 로 만든다 — 경로·티켓번호·괄호 제거."""
    a = (raw or "").strip()
    if not a:
        return "미분류"
    a = a.split(",")[0].split()[0] if a.split() else a
    a = a.rstrip("/")
    if "/" in a:
        a = os.path.basename(a)
    a = a.strip("[](){}'\"")
    a = re.sub(r"^2612\d\d-\d+.*$", "", a)          # 티켓번호로 시작하면 버린다
    a = re.sub(r"^~?/\.hermes/.*$", "", a)
    a = a.replace(".bak", "")
    return a[:40] or "미분류"


def _fp(area, kind, one_line):
    return hashlib.sha256(("%s|%s|%s" % (area, kind, _norm(one_line))).encode()).hexdigest()[:12]


def load():
    out = []
    if not os.path.exists(STORE):
        return out
    with open(STORE, encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except Exception:
                continue
    return out


def save_all(rows):
    os.makedirs(os.path.dirname(STORE), exist_ok=True)
    tmp = STORE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        for r in rows:
            fh.write(json.dumps(r, ensure_ascii=False) + "\n")
    os.replace(tmp, STORE)


def write(kind, area, title, one_line, cause="", fix="", ticket="", agent=""):
    """정예 교훈 1건 저장. 중복이면 hits 만 올린다."""
    if kind not in KINDS:
        return {"ok": False, "why": "kind 는 %s 중 하나" % "/".join(KINDS)}
    if not (one_line or "").strip():
        return {"ok": False, "why": "one_line 비어 있음"}
    if BANNED.search(one_line):
        return {"ok": False, "why": "기계적 문구는 저장하지 않는다"}
    # 261222-CORE-012 agentmemory 패턴: 기억은 양이 아니라 재사용 품질.
    # 짧고 모호한 한줄/해결책 없는 함정은 회수 때 잡음이 되므로 입구에서 거른다.
    if os.environ.get("LESSON_QUALITY_V1", "1") != "0":
        if len(one_line.strip()) < 15:
            return {"ok": False, "why": "one_line 15자 미만은 재사용 불가(구체적 상황·행동 포함)"}
        if kind in ("trap", "fake_done") and not (fix or "").strip():
            return {"ok": False, "why": "trap/fake_done 은 fix(다음에 할 행동) 필수"}
    if kind == "failure" and not (cause or "").strip():
        return {"ok": False, "why": "failure 는 5-Why 원인(cause) 필수"}
    area = norm_area(area)
    rows = load()
    fp = _fp(area, kind, one_line)
    for r in rows:
        if r.get("fp") == fp:
            r["hits"] = int(r.get("hits") or 1) + 1
            r["last_seen"] = _now()
            save_all(rows)
            return {"ok": True, "dedup": True, "fp": fp, "hits": r["hits"]}
    rows.append({
        "fp": fp, "kind": kind, "area": area or "", "title": title or "",
        "one_line": one_line.strip(), "cause": (cause or "").strip(),
        "fix": (fix or "").strip(), "ticket": ticket or "", "agent": agent or "",
        "created": _now(), "hits": 1, "promoted": False,
    })
    save_all(rows)
    return {"ok": True, "dedup": False, "fp": fp, "total": len(rows)}


def read(title, limit=5):
    """티켓 제목으로 관련 정예 교훈을 찾는다(claim 시 자동 첨부)."""
    words = list(dict.fromkeys(
        w for w in re.split(r"[^0-9A-Za-z가-힣_]+", title or "") if len(w) >= 2))
    if not words:
        return []
    rows = load()
    scored = []
    for r in rows:
        blob = " ".join([r.get("area", ""), r.get("title", ""), r.get("one_line", ""),
                         r.get("cause", ""), r.get("fix", "")])
        head = " ".join([r.get("area", ""), r.get("title", "")])
        score = sum(2 if w in head else 1 for w in words if w in blob)
        if score:
            scored.append((score, r))
    scored.sort(key=lambda x: (-x[0], -int(x[1].get("hits") or 1)))
    hit_rows = [r for _, r in scored[:limit]]
    if hit_rows:
        fps = {r["fp"] for r in hit_rows}
        stamp = _now()
        for r in rows:
            if r.get("fp") in fps:
                r["hits"] = int(r.get("hits") or 1) + 1
                r["last_seen"] = stamp          # 읽힘 = 재발 신호(퇴역 판정 기준)
        save_all(rows)
    return hit_rows



def _rotate_promote_md(main_path=None, budget=5200):
    main = str(main_path or PROMOTE_MD)
    if not os.path.exists(main) or os.path.getsize(main) <= 6000:
        return {"rotated": False}
    raw = open(main, encoding="utf-8").read()
    lines = raw.splitlines(True)
    idx = next((i for i, ln in enumerate(lines) if ln.startswith("## ")), len(lines))
    header_lines = [ln for ln in lines[:idx] if not ln.startswith("> **회전 규칙") and not ln.startswith("> 마지막 회전:")]
    header = "".join(header_lines).rstrip("\n")
    body = "".join(lines[idx:])
    secs, cur = [], []
    for ln in body.splitlines(True):
        if ln.startswith("## ") and cur:
            secs.append("".join(cur))
            cur = [ln]
        else:
            cur.append(ln)
    if cur:
        secs.append("".join(cur))
    secs = [s for s in secs if s.strip()]
    if len(secs) <= 1:
        return {"rotated": False}
    keep, used = [], 0
    for s in reversed(secs):
        n = len(s.encode("utf-8"))
        if used + n > budget and keep:
            break
        keep.append(s)
        used += n
    keep.reverse()
    drop = secs[:len(secs) - len(keep)]
    if not drop:
        return {"rotated": False}
    ym = _now()[:7]
    arch = os.path.join(os.path.dirname(main), f"교훈_{ym}.md")
    stamp = _now()
    arch_new = not os.path.exists(arch)
    with open(arch, "a", encoding="utf-8") as fh:
        if arch_new:
            fh.write(f"# 교훈 아카이브 {ym} (자동승격_교훈.md 회전분)\n\n")
            fh.write("> 활성 파일에서 내려온 절들. 삭제 없이 append 만 한다.\n\n")
        fh.write(f"<!-- 회전 {stamp} · {len(drop)}절 -->\n\n")
        fh.write("".join(drop))
    new_header = header + (
        f"\n\n> **회전 규칙 (261221-664)**: 최근 교훈이 {budget}B를 넘으면 오래된 절부터 `교훈_{ym}.md`로 옮긴다(append, 삭제 0건).\n"
        f"> 마지막 회전: {stamp} · 활성 {len(keep)}절 유지 / {len(drop)}절 아카이브\n"
    )
    new_main = new_header + "\n" + "".join(keep)
    if not new_main.endswith("\n"):
        new_main += "\n"
    tmp = main + ".tmp"
    with open(tmp, "w", encoding="utf-8") as fh:
        fh.write(new_main)
    os.replace(tmp, main)
    return {"rotated": True, "keep": len(keep), "drop": len(drop), "after": len(new_main.encode("utf-8")), "arch": arch}

def promote(dry=False):
    """같은 (영역, kind) 3회 누적 → 공용스킬 규칙 후보로 승격."""
    rows = load()
    groups = {}
    for r in rows:
        area = r.get("area") or "미분류"
        if area == "legacy":   # 옛 후보 일괄 이관분은 영역이 없어 승격 대상이 아니다
            continue
        groups.setdefault((area, r.get("kind")), []).append(r)
    promoted = []
    thr = 2 if os.environ.get("HINDSIGHT_LESS_V1", "1") != "0" else PROMOTE_AT
    for (area, kind), items in groups.items():
        if len(items) < thr:
            continue
        # 같은 티켓에서 뽑은 줄은 1회로 센다(티켓 3건 이상 누적이 조건)
        if len({i.get("ticket") or i.get("fp") for i in items}) < thr:
            continue
        if all(i.get("promoted") for i in items):
            continue
        promoted.append((area, kind, items))
        for i in items:
            i["promoted"] = True
    # 261222-OSS-W1-LESS: 동일 오류 시그니처(hits) 2회 이상 재발도 단건 승격한다.
    # 위 묶음 승격은 '티켓 수'를 세므로, 한 시그니처가 2번 나면 1건으로만 세어 빠졌다.
    seen_fp = {i.get("fp") for _, _, its in promoted for i in its}
    for r in rows:
        if (r.get("area") or "미분류") == "legacy" or r.get("promoted"):
            continue
        if r.get("fp") in seen_fp:
            continue
        if int(r.get("hits") or 1) < thr:
            continue
        promoted.append(((r.get("area") or "미분류"), r.get("kind"), [r]))
        r["promoted"] = True
    if not promoted:
        return {"ok": True, "promoted": 0}
    if dry:
        return {"ok": True, "promoted": len(promoted), "dry": True,
                "groups": ["%s/%s" % (a, k) for a, k, _ in promoted]}
    os.makedirs(os.path.dirname(PROMOTE_MD), exist_ok=True)
    new_file = not os.path.exists(PROMOTE_MD)
    with open(PROMOTE_MD, "a", encoding="utf-8") as fh:
        if new_file:
            fh.write("# 자동 승격 교훈 (3회 누적 → 공용스킬 규칙 후보)\n\n")
            fh.write("> 같은 영역·같은 종류 교훈이 3회 누적되면 lesson_store.py 가 자동으로 올린다.\n"
                     "> 총괄팀이 검토해 공용스킬 규칙 또는 검증 게이트로 확정한다.\n\n")
        for area, kind, items in promoted:
            cnt = sum(int(i.get("hits") or 1) for i in items)
            fh.write("## [%s] %s — 재발 %d회 · 교훈 %d건 (%s)\n" % (kind, area, cnt, len(items), _now()))
            for i in items[:5]:
                fh.write("- %s (티켓 %s, %s)\n" % (i.get("one_line"), i.get("ticket") or "-",
                                                  i.get("created", "")))
                if i.get("cause") and i["cause"] != i.get("one_line"):
                    fh.write("  - 원인: %s\n" % i["cause"])
                if i.get("fix"):
                    fh.write("  - 해결: %s\n" % i["fix"])
            if len(items) > 5:
                fh.write("- … 외 %d건\n" % (len(items) - 5))
            fh.write("\n")
    save_all(rows)
    _rot = _rotate_promote_md(PROMOTE_MD)
    return {"ok": True, "promoted": len(promoted), "file": PROMOTE_MD,
            "groups": ["%s/%s" % (a, k) for a, k, _ in promoted], "rotate": _rot}




def retire_stale(days=30, dry=False):
    """30일 이상 무재발 교훈을 교훈_퇴역.jsonl로 아카이브 이동(삭제 0건)."""
    if os.environ.get("HINDSIGHT_LESS_V1", "1") == "0":
        return {"ok": True, "retired": 0, "disabled": True}
    rows = load()
    cutoff = (datetime.now() - timedelta(days=days)).strftime("%Y-%m-%d")
    keep, drop = [], []
    for r in rows:
        dt = (r.get("last_seen") or r.get("last_hit") or r.get("created") or "")[:10]
        if dt and dt < cutoff:
            drop.append(r)
        else:
            keep.append(r)
    if drop and not dry:
        arch = os.path.join(os.path.dirname(PROMOTE_MD), "교훈_퇴역.jsonl")
        with open(arch, "a", encoding="utf-8") as fh:
            for r in drop:
                fh.write(json.dumps(r, ensure_ascii=False) + "\n")
        save_all(keep)
    return {"ok": True, "retired": len(drop), "keep": len(keep), "dry": dry}

CAND = os.path.join(SHARED, "지표", "교훈후보.md")


def seed(dry=False):
    """기존 교훈후보.md 를 정본으로 한 번 옮긴다(이미 옮긴 지문은 건너뜀)."""
    if not os.path.exists(CAND):
        return {"ok": True, "seeded": 0, "why": "교훈후보.md 없음"}
    rows = load()
    seen = {r.get("fp") for r in rows}
    line_re = re.compile(r"^- \[(다시 쓸 것|실패 모양)\]\s*(.+?)\s*\(출처 ([^,]+), 지문: ([0-9a-f]{12})\)\s*$")
    added = 0
    for line in open(CAND, encoding="utf-8", errors="ignore"):
        m = line_re.match(line.strip())
        if not m:
            continue
        label, text, src, fp = m.group(1), m.group(2).strip(), m.group(3), m.group(4)
        if fp in seen or len(text) < 20:
            continue
        kind = "trap" if label == "다시 쓸 것" else "fake_done"
        area = "legacy"
        seen.add(fp)
        rows.append({"fp": fp, "kind": kind, "area": area, "title": src[:80],
                     "one_line": text, "cause": "", "fix": "", "ticket": src,
                     "agent": "seed", "created": _now(), "hits": 1, "promoted": False})
        added += 1
    if not dry and added:
        save_all(rows)
    return {"ok": True, "seeded": added, "dry": dry, "total": len(rows)}


DONE_DIR = os.path.join(SHARED, "백로그_큐", "완료")
HOLD_DIRS = [os.path.join(SHARED, "백로그_큐", "보류"), os.path.join(SHARED, "백로그_큐", "대기")]

# 티켓 본문에서 '정예 3종' 줄만 뽑는 표식
INGEST_PATTERNS = [
    ("failure", re.compile(r"^\s*[-·*]?\s*(?:원인|실패 원인)\s*[:：]\s*(.{20,400})", re.M)),
    ("failure", re.compile(r"^\s*[-·*]?\s*(?:해결|해결책|고친 것)\s*[:：]\s*(.{20,400})", re.M)),
    ("fake_done", re.compile(r"^\s*[-·*]?\s*(?:가짜 ?완료|반려 사유|차단 사유)\s*[:：]\s*(.{20,400})", re.M)),
    ("trap", re.compile(r"^\s*[-·*]?\s*(?:함정|주의|다시 쓸 것|실패 모양)\s*[:：]\s*(.{20,400})", re.M)),
]
BANNED_LINE = re.compile(r"^\s*\d+\s*회\s*연속\s*실패|^\s*2회\s*연속\s*실패")
# 껍데기 교훈 거르기 — '없음'류 자동채움, 한 줄 요약문, 너무 짧은 것
FILLER_LINE = re.compile(
    r"^(없음|없었음|해당\s*없음|없슴|N/?A|-)\s*[.。]?|"
    r"없(었)?(음|습니다|다)\s*[,.]?|"
    r"품질\s*검사를\s*한\s*번에\s*통과|"
    r"막힌\s*자리가\s*기록되지\s*않아|"
    r"^[가-힣\s]{0,12}$")
MIN_LEN = 40


def _ticket_meta(text):
    meta = {}
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            for line in parts[1].splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip().strip('"')
    return meta


def ingest(hours=24, dry=False):
    """최근 티켓(완료·보류·대기)에서 정예 3종 교훈만 뽑아 정본에 넣는다.
    구 lesson_harvest.py 를 대신한다. 단순 성공은 건너뛴다."""
    cutoff = datetime.now().timestamp() - hours * 3600
    files = []
    for d in [DONE_DIR] + HOLD_DIRS:
        if not os.path.isdir(d):
            continue
        for name in os.listdir(d):
            if not name.endswith(".md"):
                continue
            p = os.path.join(d, name)
            try:
                if os.path.getmtime(p) >= cutoff:
                    files.append(p)
            except OSError:
                continue
    added = skipped = 0
    for p in files:
        try:
            text = open(p, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        meta = _ticket_meta(text)
        tid = meta.get("id") or os.path.basename(p).split("_")[0]
        area = meta.get("files") or meta.get("title") or ""
        area = re.split(r"[,\s]", area.strip())[0][:40] if area else "미분류"
        title = meta.get("title") or ""
        for kind, rx in INGEST_PATTERNS:
            for m in rx.finditer(text):
                line = m.group(1).strip()
                if len(line) < MIN_LEN or BANNED_LINE.search(line) or FILLER_LINE.search(line):
                    skipped += 1
                    continue
                cause = line if kind == "failure" else ""
                res = write(kind, area, title, line, cause=cause, ticket=tid, agent="ingest")
                if res.get("ok") and not res.get("dedup"):
                    added += 1
                else:
                    skipped += 1
    return {"ok": True, "scanned": len(files), "added": added,
            "skipped": skipped, "dry": dry, "total": len(load())}


def stats():
    rows = load()
    by_kind, by_area = {}, {}
    for r in rows:
        by_kind[r.get("kind")] = by_kind.get(r.get("kind"), 0) + 1
        by_area[r.get("area") or "미분류"] = by_area.get(r.get("area") or "미분류", 0) + 1
    return {"total": len(rows), "by_kind": by_kind,
            "top_areas": sorted(by_area.items(), key=lambda x: -x[1])[:10],
            "store": STORE}


def main(argv=None):
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    w = sub.add_parser("write")
    w.add_argument("--kind", required=True, choices=KINDS)
    w.add_argument("--area", default="")
    w.add_argument("--title", default="")
    w.add_argument("--one-line", required=True)
    w.add_argument("--cause", default="")
    w.add_argument("--fix", default="")
    w.add_argument("--ticket", default="")
    w.add_argument("--agent", default="")
    r = sub.add_parser("read")
    r.add_argument("title")
    r.add_argument("--limit", type=int, default=5)
    r.add_argument("--json", action="store_true")
    p = sub.add_parser("promote")
    p.add_argument("--dry", action="store_true")
    s = sub.add_parser("seed")
    s.add_argument("--dry", action="store_true")
    i = sub.add_parser("ingest")
    i.add_argument("--hours", type=int, default=24)
    i.add_argument("--dry", action="store_true")
    t = sub.add_parser("retire")
    t.add_argument("--days", type=int, default=30)
    t.add_argument("--dry", action="store_true")
    sub.add_parser("stats")
    a = ap.parse_args(argv)

    if a.cmd == "write":
        print(json.dumps(write(a.kind, a.area, a.title, a.one_line, a.cause, a.fix,
                               a.ticket, a.agent), ensure_ascii=False))
        return 0
    if a.cmd == "read":
        hits = read(a.title, a.limit)
        if a.json:
            print(json.dumps(hits, ensure_ascii=False))
            return 0
        if not hits:
            print("(관련 정예 교훈 없음)")
            return 0
        for h in hits:
            print("[%s] %s" % (h.get("kind"), h.get("one_line")))
            if h.get("cause"):
                print("   원인: %s" % h["cause"])
            if h.get("fix"):
                print("   해결: %s" % h["fix"])
        return 0
    if a.cmd == "promote":
        print(json.dumps(promote(a.dry), ensure_ascii=False))
        return 0
    if a.cmd == "seed":
        print(json.dumps(seed(a.dry), ensure_ascii=False))
        return 0
    if a.cmd == "ingest":
        print(json.dumps(ingest(a.hours, a.dry), ensure_ascii=False))
        return 0
    if a.cmd == "retire":
        print(json.dumps(retire_stale(a.days, a.dry), ensure_ascii=False))
        return 0
    print(json.dumps(stats(), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
