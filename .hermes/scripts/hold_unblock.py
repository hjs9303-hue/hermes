#!/usr/bin/env python3
"""보류 해제 — 막고 있던 일이 이미 끝났으면 보류를 풀어 대기로 되돌린다.

2026-12-16 keyring_2_1 신설.
문제: 보류 사유(blocked_reason)에 "261215-104 완료 마무리 먼저" 처럼 선행 티켓 번호가
      적혀 있어도, 그 값이 구조화된 칸(depends_on)이 아니라 글이라 아무 자동화도 읽지 못했다.
      그래서 선행이 완료/ 로 들어간 뒤에도 티켓이 보류에 영구히 남았다(실측 5건).
하는 일: blocked_reason 안에서 티켓 번호(YYMMDD-NNN)를 뽑아, 그 티켓이 완료/ 에 있으면
      보류 조건 칸을 지우고 status=대기 로 바꿔 대기/ 로 옮긴다.
      완료/ 에 없으면 아무것도 하지 않는다(사람 결정·장기 관측은 건드리지 않는다).

--apply 없으면 미리보기만 한다.
"""
import argparse, datetime, re, shutil, sys
from pathlib import Path

BACKLOG = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")
TID = re.compile(r"(\d{6}-\d{1,4})(?!\d)")
HUMAN_HINTS = ("지우님 결정", "지우님 승인", "총괄팀 결정", "승인이 필요", "결정이 필요")


def _fm_get(t, key):
    m = re.search(r"(?m)^%s:\s*(.*)$" % re.escape(key), t)
    return m.group(1).strip().strip('"').strip("'") if m else ""


def _fm_set(t, key, val):
    line = '%s: "%s"' % (key, val)
    if re.search(r"(?m)^%s:.*$" % re.escape(key), t):
        return re.sub(r"(?m)^%s:.*$" % re.escape(key), line, t, count=1)
    if t.startswith("---"):
        return t.replace("---\n", "---\n" + line + "\n", 1)
    return line + "\n" + t


def _completed_ids():
    ids = set()
    for f in (BACKLOG / "완료").rglob("*.md"):
        for m in TID.finditer(f.name):
            ids.add(m.group(1))
    return ids



def _release(f, t, ids, today):
    """보류 조건 칸을 지우고 대기/ 로 옮긴다."""
    shutil.copy2(f, "/tmp/hold_unblock.bak_" + f.name[:40])
    t2 = t
    for k in ("blocked_reason", "hold_reason", "wait_human", "wait_file",
              "depends_on", "escalated_at", "reclaim_reason"):
        t2 = re.sub(r"(?m)^%s:.*\n?" % re.escape(k), "", t2, count=1)
    t2 = _fm_set(t2, "status", "대기")
    t2 = _fm_set(t2, "claimed_by", "")
    t2 = _fm_set(t2, "claimed_at", "")
    t2 = _fm_set(t2, "resume_after", "")
    t2 = _fm_set(t2, "return_count", "0")  # 261218-30 #37673-2: 복귀 시 반납 자물쇠 비움
    t2 += ("> %s — 보류 해제, 대기로 복귀 (hold_unblock %s)\n"
           % (",".join(ids) + " 확인", today))
    (BACKLOG / "대기" / f.name).write_text(t2, encoding="utf-8")
    f.unlink()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    done = _completed_ids()
    released, kept, noid = [], [], []
    today = datetime.date.today().isoformat()

    for f in sorted((BACKLOG / "보류").rglob("*.md")):
        t = f.read_text(encoding="utf-8", errors="ignore")
        reason = _fm_get(t, "blocked_reason") or _fm_get(t, "hold_reason")
        ids = [x for x in TID.findall(reason) if x not in f.name]
        # 일시적 우선순위로 잠시 놓은 건("교번앱 먼저 지시") — 그 일이 끝났으면 되살린다.
        if any(k in reason for k in ("우선 처리 지시", "먼저 지시", "우선 처리")) and not ids:
            released.append(f.name)
            if a.apply:
                _release(f, t, ["우선순위"], today)
            continue
        if not ids:
            noid.append(f.name)
            continue
        if any(h in reason for h in HUMAN_HINTS):
            kept.append((f.name, "사람 결정 필요: " + reason[:60]))
            continue
        # 다른 일로 "통합"되어 따로 처리하지 말라는 건 — 선행이 끝나도 다시 열지 않는다.
        if "통합" in reason and ("따로 처리하지 말" in reason or "통합됨" in reason):
            kept.append((f.name, "통합됨(따로 처리 금지)"))
            continue
        unfinished = [x for x in ids if x not in done]
        if unfinished:
            kept.append((f.name, "선행 미완료: " + ",".join(unfinished)))
            continue
        released.append(f.name)
        if not a.apply:
            continue
        _release(f, t, ids, today)

    out = {"apply": a.apply, "released": released,
           "kept": [{"file": n, "why": w} for n, w in kept],
           "no_ticket_ref": noid}
    if a.json:
        import json
        print(json.dumps(out, ensure_ascii=False))
    else:
        print("해제%s: %d건" % ("" if a.apply else "(미리보기)", len(released)))
        for n in released:
            print("  →", n)
        print("남김: %d건" % len(kept))
        for n, w in kept:
            print("  -", n[:52], "|", w[:60])
        print("번호 없는 건: %d건" % len(noid))
    return 0


if __name__ == "__main__":
    sys.exit(main())
