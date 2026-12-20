#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""feedback_to_ticket.py — 지우 님 피드백을 바로 백로그 티켓으로 (261212-202)

쓰는 법
  python3 feedback_to_ticket.py \
      --text "음악앱 아이콘이 아직 옛날 거예요" \
      --from-user "지우" [--related 261212-198] [--shot /path/a.png ...] \
      [--owner keyring] [--size 작음] [--dry-run]

하는 일
  1) 피드백 문장을 제목·본문으로 정리해 대기/ 에 티켓을 만든다.
  2) 누가·언제·무엇을 고쳐야 하는지, 원래 일(related)과의 연결을 적는다.
  3) 스크린샷이 있으면 NAS 첨부 폴더로 복사하고 티켓에 경로를 적는다.
  4) 같은 내용(제목 정규화 해시) 티켓이 최근 7일 안에 있으면 새로 만들지 않는다.

원칙
  - 비밀값은 읽지도 적지도 않는다.
  - 티켓에는 사용자 화면에 보일 문구를 쓰지 않는다(내부 작업 기록만).
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta

QUEUE = os.environ.get("FTT_QUEUE") or "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐"
SHOT_DIR = os.path.join(QUEUE, "..", "공유", "피드백_첨부")
BOARD = "/home/fred9303/.hermes/scripts/queue_board.py"
LANES = ("대기", "진행중", "완료")
DEDUP_DAYS = 7


def now():
    return datetime.now().astimezone()


def norm(s):
    s = re.sub(r"[^0-9A-Za-z가-힣]+", "", str(s or ""))
    return s.lower()


def fp(title):
    return hashlib.md5(norm(title).encode("utf-8")).hexdigest()[:12]


STATE_FILE = os.environ.get("FTT_STATE") or os.path.expanduser("~/.hermes/state/feedback_tickets.json")
FP_MARK = "<!-- feedback_fp:%s -->"


def _load_state():
    try:
        d = json.load(open(STATE_FILE, encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("fps"), dict):
            return d
    except Exception:
        pass
    return {"fps": {}, "updated": None}


def _save_state(st):
    st["updated"] = now().isoformat(timespec="seconds")
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    tmp = STATE_FILE + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)
    os.replace(tmp, STATE_FILE)


def existing_fps(days=DEDUP_DAYS):
    """같은 피드백으로 만든 티켓의 지문을 모은다.

    세 곳을 본다: ①상태파일 ②티켓 본문의 지문 표식 ③파일명(제목이 _ 로 바뀐 형태).
    queue_board.py add 는 frontmatter 에 title 을 쓰지 않으므로 파일명·표식을 함께 본다.
    """
    out = {}
    st = _load_state()
    cutoff = now() - timedelta(days=days)
    for key, rec in (st.get("fps") or {}).items():
        path = (rec or {}).get("path") or ""
        if path and os.path.exists(path):
            out.setdefault(key, path)
        else:
            out.setdefault(key, path or "(상태파일)")
    for lane in LANES:
        d = os.path.join(QUEUE, lane)
        if not os.path.isdir(d):
            continue
        for name in os.listdir(d):
            if not name.endswith(".md"):
                continue
            path = os.path.join(d, name)
            try:
                if datetime.fromtimestamp(os.path.getmtime(path)).astimezone() < cutoff:
                    continue
                txt = open(path, encoding="utf-8", errors="ignore").read(4000)
            except OSError:
                continue
            for m in re.finditer(r"<!-- feedback_fp:([0-9a-f]{6,32}) -->", txt):
                out.setdefault(m.group(1), path)
            m2 = re.search(r"^title:\s*\"?([^\"\n]*)", txt, re.M)
            if m2:
                out.setdefault(fp(m2.group(1).strip()), path)
            # 파일명: auto_261213-99_중복방지_테스트_... → 제목 복원
            stem = re.sub(r"^(auto_)?\d{6}-\d+_", "", os.path.splitext(name)[0])
            if stem:
                out.setdefault(fp(stem.replace("_", " ")), path)
                out.setdefault(fp(stem), path)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--text", required=True, help="지우 님이 한 말 그대로")
    ap.add_argument("--from-user", default="지우")
    ap.add_argument("--related", default="", help="원래 일 티켓 id (예: 261212-198)")
    ap.add_argument("--shot", action="append", default=[], help="스크린샷 경로(여러 번 가능)")
    ap.add_argument("--owner", default="keyring")
    ap.add_argument("--priority", default="2")
    ap.add_argument("--size", default="작음")
    ap.add_argument("--title", default="", help="제목을 직접 정할 때")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args()

    text = " ".join(a.text.split())
    title = a.title or (text[:48] + ("…" if len(text) > 48 else ""))
    key = fp(title)

    dup = existing_fps().get(key)
    if dup:
        print(json.dumps({"ok": True, "created": False, "reason": "duplicate", "existing": dup},
                         ensure_ascii=False))
        return 0

    shots = []
    if a.shot:
        os.makedirs(SHOT_DIR, exist_ok=True)
        stamp = now().strftime("%Y%m%d_%H%M%S")
        for i, s in enumerate(a.shot):
            if not os.path.isfile(s):
                continue
            base = os.path.basename(s)
            dst = os.path.join(SHOT_DIR, "%s_%d_%s" % (stamp, i, base))
            try:
                shutil.copy2(s, dst)
                shots.append(dst)
            except OSError:
                pass

    lines = [
        "## 지우 님 피드백 (%s · %s)" % (a.from_user, now().isoformat(timespec="seconds")),
        "",
        "> " + text,
        "",
        "### 누가 · 언제 · 무엇을",
        "- 말한 사람: %s" % a.from_user,
        "- 말한 때: %s" % now().isoformat(timespec="seconds"),
        "- 고칠 것: 위 인용 그대로",
    ]
    if a.related:
        lines.append("- 원래 일: %s (후속)" % a.related)
    if shots:
        lines.append("- 첨부: " + ", ".join(shots))
    lines += [
        "",
        "### 완료 기준",
        "- 지우 님이 화면에서 직접 확인하고 \"된다\"고 말한다.",
        "",
        "",
        FP_MARK % key,
        "",
        "### 주의",
        "- 같은 피드백으로 티켓을 또 만들지 않는다(7일 중복 방지).",
        "- 원래 일이 열려 있으면 그 티켓에 이어 붙인다.",
    ]
    body = "\n".join(lines)

    if a.dry_run:
        print(json.dumps({"ok": True, "created": False, "dry_run": True, "title": title,
                          "body": body, "shots": shots}, ensure_ascii=False))
        return 0

    cmd = [sys.executable, BOARD, "add", "--title", title, "--owner", a.owner,
           "--priority", a.priority, "--size", a.size, "--content", body,
           "--source", ("%s 피드백" % a.from_user) + ((" / 후속 %s" % a.related) if a.related else "")]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    if r.returncode == 0:
        m = re.search(r"\[(\d{6}-\d+)\]", r.stdout or "")
        tid = m.group(1) if m else ""
        path = ""
        mp = re.search(r"→\s*(\S+\.md)", r.stdout or "")
        if mp:
            path = mp.group(1)
        st = _load_state()
        st.setdefault("fps", {})[key] = {"id": tid, "path": path,
                                         "title": title, "at": now().isoformat(timespec="seconds")}
        _save_state(st)
    print(json.dumps({"ok": r.returncode == 0, "created": r.returncode == 0, "title": title,
                      "stdout": (r.stdout or "").strip()[-400:],
                      "stderr": (r.stderr or "").strip()[-300:], "shots": shots},
                     ensure_ascii=False))
    return 0 if r.returncode == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
