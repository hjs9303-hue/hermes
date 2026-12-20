#!/usr/bin/env python3
"""ticket_renumber.py — 번호가 겹친 티켓의 번호를 정정하거나, 이미 닫힌 일의 옛 사본에 표시를 남긴다. (261217-134)

왜: 261217-127 처럼 두 티켓이 같은 번호를 쓰면, 하나를 261217-132 로 정정해 끝내도
남은 사본이 대기로 돌아와 다시 선점됐다. 번호 정정과 '옛 사본' 표시를 한 명령으로 남긴다.

쓰는 법
  # 번호 정정(파일 이름과 frontmatter id 를 함께 바꾼다)
  python3 ~/.hermes/scripts/ticket_renumber.py renumber --id 261217-128 --to 261217-140 \
      --file "/mnt/.../진행중/queuing_3/261217-128_스크립트 먼저 에이전트 나중.md" --who 총괄

  # 이미 끝난 일의 옛 사본 표시(선점이 코드로 막힌다)
  python3 ~/.hermes/scripts/ticket_renumber.py supersede --id 261217-127 --by 261217-132 \
      --file "/mnt/.../진행중/muse_3/261217-127_메타루프....md" --who pickle_2

  # 미리보기: --dry-run
안전: 대기/·진행중/ 안의 파일만 다룬다. 새 번호가 이미 쓰이면 거절한다. --file 없이 --id 만 주면
      그 번호를 쓰는 열린 파일 전부를 보여주고, renumber 는 한 건일 때만 진행한다.
"""
import argparse
import json
import os
import re
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")
LANES = ("대기", "진행중")
MAP_NAME = "번호매핑.md"


def now_iso():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def fm_split(text):
    m = re.match(r"^---\n(.*?)\n---\n?(.*)$", text, re.S)
    if not m:
        return None, text
    return m.group(1), m.group(2)


def meta_id(path, head):
    m = re.search(r'^id:\s*"?([^"\n]+)"?\s*$', head or "", re.M)
    if m:
        return m.group(1).strip()
    m = re.match(r"^(?:auto_)?([0-9]{6}-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*)_", Path(path).name)
    return m.group(1) if m else ""


def lane_of(p, root):
    try:
        return Path(p).relative_to(root).parts[0]
    except Exception:
        return ""


def open_files(root, tid):
    tid = str(tid or "").strip().upper()
    out = []
    for lane in LANES:
        d = Path(root) / lane
        if not d.exists():
            continue
        for p in d.rglob("*.md"):
            if ".bak" in p.name or p.name.startswith("."):
                continue
            head, _body = fm_split(p.read_text(encoding="utf-8", errors="replace"))
            if (meta_id(p, head) or "").upper() == tid:
                out.append(p)
    return out


def closed_exists(root, tid):
    pat = re.compile(r"^(?:auto_chain_|auto_)?%s_" % re.escape(tid), re.I)
    tid_u = str(tid or "").strip().upper()
    for lane in ("완료", "취소"):
        d = Path(root) / lane
        if not d.exists():
            continue
        for p in d.rglob("*.md"):
            if ".bak" in p.name or p.name.startswith("."):
                continue
            if pat.match(p.name):
                return p
            # 파일명에 자기 번호가 없는 연쇄 티켓(auto_chain_<부모>_1_...)은
            # frontmatter id 로만 닫힌 번호를 알 수 있다(261220-963).
            try:
                with open(p, "rb") as fh:
                    head = fh.read(8192).decode("utf-8", "replace")
            except OSError:
                continue
            fm, _ = fm_split(head)
            if fm and (meta_id(p, fm) or "").upper() == tid_u:
                return p
    return None


def register_map(root, tid, relpath):
    mp = Path(root) / MAP_NAME
    if not mp.exists():
        return
    body = mp.read_text(encoding="utf-8")
    if re.search(r"^\|\s*#\d+\s*\|\s*%s\s*\|" % re.escape(tid), body, re.M):
        return
    nums = [int(x) for x in re.findall(r"^\|\s*#(\d+)\s*\|", body, re.M)]
    nxt = (max(nums) + 1) if nums else 1
    if not body.endswith("\n"):
        body += "\n"
    body += f"| #{nxt} | {tid} | {relpath} |\n"
    tmp = mp.with_name(mp.name + ".tmp")
    tmp.write_text(body, encoding="utf-8")
    os.replace(tmp, mp)


def cmd_renumber(a):
    root = Path(a.root)
    new = str(a.to).strip()
    if not re.match(r"^[0-9]{6}-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)*$", new):
        print(f"[거절] 새 번호 모양이 이상합니다: {new}")
        return 1
    if closed_exists(root, new) or open_files(root, new):
        print(f"[거절] 새 번호 {new} 이 이미 쓰이고 있습니다.")
        return 1
    cands = [Path(a.file)] if a.file else open_files(root, a.id)
    if not cands:
        print(f"[없음] {a.id} 번호의 열린 티켓이 없습니다.")
        return 1
    if len(cands) > 1:
        print(f"[확인] {a.id} 번호를 쓰는 열린 파일이 {len(cands)}건입니다. --file 로 하나를 고르세요:")
        for c in cands:
            print("  -", c)
        return 1
    p = cands[0]
    if lane_of(p, root) not in LANES:
        print(f"[거절] 대기/·진행중/ 파일만 다룹니다: {p}")
        return 1
    old = meta_id(p, fm_split(p.read_text(encoding="utf-8", errors="replace"))[0]) or a.id
    name = p.name
    newname = re.sub(r"^(auto_chain_|auto_)?%s_" % re.escape(str(old)),
                     lambda m: (m.group(1) or "") + new + "_", name, count=1)
    if newname == name and str(old) in name:
        newname = name.replace(str(old), new, 1)
    if newname == name:
        # 파일명에 번호가 없는 티켓(날짜_이름 모양, 261220-910 실측)도
        # frontmatter id 가 정본이므로 새 번호를 앞에 붙여 정정한다(261220-963).
        newname = f"{new}_{name}"
    dst = p.with_name(newname)
    if dst != p and dst.exists():
        print(f"[거절] 정정 뒤 파일이 이미 있습니다: {dst}")
        return 1
    text = p.read_text(encoding="utf-8")
    head, body = fm_split(text)
    if head is None:
        head, body = "", text
    if re.search(r"^id:\s*.*$", head, re.M):
        head2 = re.sub(r'^id:\s*.*$', f'id: "{new}"', head, count=1, flags=re.M)
    else:
        head2 = (head.rstrip("\n") + "\n" if head.strip() else "") + f'id: "{new}"'
    text2 = f"---\n{head2}\n---\n{body}"
    text2 = text2.rstrip("\n") + f"\n- {now_iso()} {a.who}: 번호 정정 {old} → {new} (ticket_renumber.py)\n"
    if a.dry_run:
        print(f"[dry-run] {p.name} → {newname} (id {old} → {new})")
        return 0
    dst.write_text(text2, encoding="utf-8")
    p.unlink()
    try:
        register_map(root, new, str(dst.relative_to(root)))
    except Exception as exc:
        print(f"[warn] 번호매핑 등록 실패: {exc}")
    print(f"RENUMBERED:{old}->{new}:{dst}")
    return 0


def cmd_supersede(a):
    root = Path(a.root)
    by = str(a.by).strip()
    if not closed_exists(root, by) and not a.force:
        print(f"[거절] {by} 는 완료/·취소/ 에 없습니다. 끝난 번호로만 옛 사본 표시를 합니다(강제하려면 --force).")
        return 1
    cands = [Path(a.file)] if a.file else open_files(root, a.id)
    if not cands:
        print(f"[없음] {a.id} 번호의 열린 티켓이 없습니다.")
        return 1
    if not a.file and len(cands) > 1:
        print(f"[확인] {a.id} 번호를 쓰는 열린 파일이 {len(cands)}건입니다. --file 로 옛 사본을 고르세요:")
        for c in cands:
            print("  -", c)
        return 1
    n = 0
    for p in cands:
        if lane_of(p, root) not in LANES:
            print(f"[건너뜀] 대기/·진행중/ 밖: {p}")
            continue
        text = p.read_text(encoding="utf-8")
        head, body = fm_split(text)
        if head is None:
            print(f"[건너뜀] frontmatter 없음: {p}")
            continue
        done_entries = open_files(root, by)
        already = re.search(r'^superseded_by:\s*"?([^"\n]+)"?\s*$', head, re.M)
        if already and already.group(1).strip() == by:
            print(f"[이미] {p.name} 에 superseded_by {by} 가 있습니다.")
            continue
        head2 = head
        if already:
            head2 = re.sub(r'^superseded_by:\s*.*$', f'superseded_by: "{by}"', head, count=1, flags=re.M)
        else:
            head2 = head.rstrip("\n") + f'\nsuperseded_by: "{by}"'
        text2 = f"---\n{head2}\n---\n{body}"
        text2 = text2.rstrip("\n") + (f"\n- {now_iso()} {a.who}: {by} 로 정정·완료된 티켓의 옛 사본 표시 "
                                     f"(superseded_by) — 다시 선점되지 않습니다.\n")
        if a.dry_run:
            print(f"[dry-run] {p} 에 superseded_by={by} 표시")
            continue
        p.write_text(text2, encoding="utf-8")
        n += 1
        print(f"SUPERSEDED:{a.id}->{by}:{p}")
    return 0 if n or a.dry_run else 1


def main():
    ap = argparse.ArgumentParser(description="번호 정정·옛 사본 표시")
    ap.add_argument("--root", default=str(ROOT))
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("renumber")
    r.add_argument("--id", required=True)
    r.add_argument("--to", required=True)
    r.add_argument("--file", default="")
    r.add_argument("--who", default="총괄")
    r.add_argument("--dry-run", action="store_true")
    s = sub.add_parser("supersede")
    s.add_argument("--id", required=True)
    s.add_argument("--by", required=True)
    s.add_argument("--file", default="")
    s.add_argument("--who", default="pickle_2")
    s.add_argument("--force", action="store_true")
    s.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()
    if a.cmd == "renumber":
        return cmd_renumber(a)
    return cmd_supersede(a)


if __name__ == "__main__":
    sys.exit(main())
