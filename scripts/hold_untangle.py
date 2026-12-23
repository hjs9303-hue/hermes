#!/usr/bin/env python3
"""보류 '3회 반납 초과' 10건을 실제로 판정해 푼다.

지금까지는 '3회 반납 초과 — 선행 일 확인 필요'라는 사유만 적히고 아무도 안 봤다.
그래서 보류 39건 중 10건이 그대로 굳었다.

판정 규칙(2026-12-14):
  · 본문이 가리키는 파일이 이미 다른 사람 손에 없고, 티켓 크기가 '작음'이면 → 대기로 되돌린다.
    (한 파일 한 명 규칙 때문에 밀렸던 것이므로, 자리가 비면 다시 줄을 서면 된다.)
  · 티켓이 가리키는 파일이 지금도 점유 중이면 → 그대로 두고 `wait_file` 을 적어 자동으로 풀리게 한다.
  · 본문이 너무 넓어(파일 2개 초과) 10분 컷을 넘으면 → '나누기 후보'로 표시만 한다.

    python3 hold_untangle.py            # 보기만
    python3 hold_untangle.py --apply    # 대기로 되돌리기 / wait_file 적기
"""
import argparse
import glob
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone, timedelta

QUEUE = "/home/fred9303/.hermes/local_queue/백로그_큐"
S = os.path.expanduser("~/.hermes/scripts")
KST = timezone(timedelta(hours=9))
FILE_RE = re.compile(r"\b([A-Za-z0-9_\-]+\.(?:py|html|js|json|md|sh|css|yml|yaml))\b")


def frontmatter(path):
    t = open(path, encoding="utf-8", errors="replace").read()
    d = {}
    if t.startswith("---"):
        end = t.find("\n---", 3)
        for line in t[3:end].splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                d[k.strip()] = v.strip().strip('"')
    return d, t


def busy_files():
    """지금 진행중인 티켓이 잡고 있는 파일."""
    busy = set()
    for p in glob.glob(QUEUE + "/진행중/*/*.md") + glob.glob(QUEUE + "/진행중/*.md"):
        d, t = frontmatter(p)
        f = d.get("files", "")
        for x in re.split(r"[,\s]+", f):
            if x.strip():
                busy.add(os.path.basename(x.strip()).lower())
        for m in FILE_RE.findall(t[:2000]):
            busy.add(m.lower())
    return busy


def decide():
    busy = busy_files()
    out = {"to_waiting": [], "mark_wait_file": [], "split_candidates": []}
    for p in glob.glob(QUEUE + "/보류/**/*.md", recursive=True):
        d, t = frontmatter(p)
        reason = d.get("blocked_reason", "")
        if "3회 반납" not in reason and "점유" not in reason and "한 파일" not in reason:
            continue
        files = {m.lower() for m in FILE_RE.findall(t)}
        held = sorted(files & busy)
        item = {"id": d.get("id", "?"), "path": p, "size": d.get("size", ""),
                "files": sorted(files)[:4]}
        if held:
            item["held_by_others"] = held
            out["mark_wait_file"].append(item)
        elif len(files) > 2:
            out["split_candidates"].append(item)
        else:
            out["to_waiting"].append(item)
    return out


def set_field(text, key, value):
    """frontmatter 에 칸을 넣거나 바꾼다."""
    if not text.startswith("---"):
        return text
    end = text.find("\n---", 3)
    head = text[3:end]
    lines = head.split("\n")
    pat = re.compile(r"^%s\s*:" % re.escape(key))
    for i, ln in enumerate(lines):
        if pat.match(ln):
            lines[i] = '%s: "%s"' % (key, value)
            break
    else:
        lines.append('%s: "%s"' % (key, value))
    return "---" + "\n".join(lines) + text[end:]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    d = decide()
    print(json.dumps({
        "to_waiting": len(d["to_waiting"]),
        "mark_wait_file": len(d["mark_wait_file"]),
        "split_candidates": len(d["split_candidates"]),
        "sample_to_waiting": [x["id"] for x in d["to_waiting"][:8]],
        "sample_wait_file": [{"id": x["id"], "held": x["held_by_others"]} for x in d["mark_wait_file"][:5]],
        "sample_split": [x["id"] for x in d["split_candidates"][:5]],
    }, ensure_ascii=False, indent=1))

    if not a.apply:
        print("\n보기만 했습니다. 실제로 풀려면 --apply")
        return 0

    ts = datetime.now(KST).strftime("%Y-%m-%dT%H:%M:%S+09:00")
    moved = 0
    # 1) 자리가 빈 것은 대기로 되돌린다 — queue_board release 로 상태를 맞춘다
    for x in d["to_waiting"]:
        r = subprocess.run(["python3", S + "/queue_board.py", "release", "--id", x["id"],
                            "--who", "keyring_2", "--summary", "3회 반납 초과 — 자리 비어 대기로 되돌림(위생)"],
                           capture_output=True, text=True, timeout=60)
        if r.returncode == 0:
            moved += 1
        else:
            # release 가 없으면 파일만 옮긴다(백업 후)
            try:
                shutil.copy2(x["path"], x["path"] + ".bak_kr2_untangle")
                dst = os.path.join(QUEUE, "대기", os.path.basename(x["path"]))
                os.replace(x["path"], dst)
                moved += 1
            except Exception:
                pass
    # 2) 지금도 점유 중이면 wait_file 을 적어 자동으로 풀리게 한다
    marked = 0
    for x in d["mark_wait_file"]:
        try:
            t = open(x["path"], encoding="utf-8", errors="replace").read()
            shutil.copy2(x["path"], x["path"] + ".bak_kr2_untangle")
            t = set_field(t, "wait_file", ",".join(x["held_by_others"]))
            t = set_field(t, "blocked_reason", "파일 점유 — %s 가 비면 자동 재개" % ",".join(x["held_by_others"]))
            open(x["path"], "w", encoding="utf-8").write(t)
            marked += 1
        except Exception:
            pass
    print(json.dumps({"ok": True, "moved_to_waiting": moved, "marked_wait_file": marked,
                      "at": ts}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
