#!/usr/bin/env python3
"""ticket_brief.py <id> — 티켓 1장 브리프(20줄 이내). 읽기 전용, 0토큰.
대기·진행중·보류·제안함에서 번호+제목/파일명으로 대조해 찾는다(261220-941 파일럿).
"""
import argparse, pathlib, re, sys
BASE = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
Q = BASE / "백로그_큐"
TOPS = ["대기", "진행중", "보류", "제안함"]

def field(t, k):
    m = re.search(rf"^{k}:\s*\"?([^\"\n]*)", t, re.M)
    return m.group(1).strip()[:140] if m else ""

def find(tid):
    hits = []
    for top in TOPS:
        dd = Q / top
        if not dd.exists():
            continue
        for p in dd.rglob("*.md"):
            try:
                head = p.read_text(encoding="utf-8", errors="replace")[:1200]
            except Exception:
                continue
            if field(head, "id") == tid:
                hits.append(p)
    return hits

def main(argv=None):
    ap = argparse.ArgumentParser(description="티켓 1장 브리프(20줄 이내, 읽기 전용)")
    ap.add_argument("id", help="티켓 번호 (예: 261220-911)")
    a = ap.parse_args(argv)
    hits = find(a.id)
    if not hits:
        print(f"없음: {a.id} (대기·진행중·보류·제안함에 없음)")
        return 1
    if len(hits) > 1:
        print(f"중복 {len(hits)}건: " + ", ".join(str(p.relative_to(Q)) for p in hits))
        return 1
    p = hits[0]
    t = p.read_text(encoding="utf-8", errors="replace")
    lines = []
    lines.append(f"[{field(t,'id')}] {field(t,'title') or p.stem}")
    lines.append(f"자리: {p.relative_to(Q)}")
    lines.append(f"상태: {field(t,'status')} · 우선순위 {field(t,'priority') or field(t,'prio')} · ready {field(t,'ready')} · owner {field(t,'owner')}")
    if field(t, "depends_on"):
        lines.append(f"선행: {field(t,'depends_on')}")
    target = field(t, "target_file") or field(t, "files")
    if target:
        lines.append(f"대상 파일: {target}")
    for k, label in [("blocked_reason", "차단"), ("hold_reason", "보류 사유"), ("gate_reason", "게이트"), ("resume_at", "재개"), ("quick_reject_by", "빠른완료 거절")]:
        if field(t, k):
            lines.append(f"{label}: {field(t,k)}")
    if field(t, "verify_cmd"):
        lines.append(f"확인 명령: {field(t,'verify_cmd')}")
    # 본문 첫 목적 줄 (머리말 건너뜀)
    body = t.split("---", 2)[-1] if t.startswith("---") else t
    for raw in body.splitlines():
        s = raw.strip()
        if s and not s.startswith(("#", "-", ">", "|", "<!--")) and ":" not in s[:12]:
            lines.append(f"목적: {s[:140]}")
            break
    logs = [ln.strip()[:140] for ln in t.splitlines() if re.match(r"- 2026-", ln.strip())]
    for ln in logs[-2:]:
        lines.append(f"최근 기록: {ln}")
    # 조사지도 관련 3건: 번호 또는 대상 파일명
    idx = BASE / "조사지도/INDEX.md"
    rel = []
    if idx.exists():
        keys = [a.id] + ([pathlib.Path(target.split(",")[0].strip()).stem] if target else [])
        for ln in idx.read_text(encoding="utf-8", errors="replace").splitlines():
            if any(k and k in ln for k in keys):
                rel.append(ln.strip()[:140])
            if len(rel) >= 3:
                break
    for ln in rel:
        lines.append(f"조사지도: {ln}")
    lines.append(f"관련 명령: python3 ~/.hermes/scripts/queue_board.py claim --id {a.id} --who <이름>")
    print("\n".join(lines[:20]))
    return 0

if __name__ == "__main__":
    sys.exit(main())
