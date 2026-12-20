#!/usr/bin/env python3
"""완료·취소·보류·제안함 3일 경과 파일 0원 아카이브 (261217-9915, 261218-10104).

왜 만드나
  완료/·취소/·보류/·제안함/ 에 오래된 서류가 쌓여 보드 탐색과 NAS 동기화 부하가 커진다.
  지운 것은 없이 `_아카이브/` 로 옮겨 보관만 하고, 보드는 가볍게 유지한다.

무엇을 옮기나 (기본 3일, --days 로 조절)
  1) 완료/ : completed_at(없으면 verified_at) 이 3일 넘은 티켓.
     단, **지금 열린 티켓(대기·진행중·보류)이 그 티켓 번호를 참조하면 남긴다.**
     (`waiting_for`·`hold_unblock`·`_done_ids` 가 완료/ 폴더를 보고 선행 완료를
      판정하기 때문에, 참조 중인 것을 옮기면 선행이 영영 미완료로 보인다.)
  2) 취소/ : 수정 시각(mtime) 기준 3일 넘은 티켓 → `_아카이브/취소/`
  3) 보류/ : 살아있는 보류는 절대 옮기지 않는다. 아래만 옮긴다.
     · `.bak` 구버전 사본
     · 번호가 이미 완료/·취소/ 에 있는 중복 문서
     그리고 위 조건에 더해 마지막 수정이 3일을 넘은 것만.
  4) 제안함/ : 판정이 끝나고 3일이 지난 서류만 `_아카이브/제안함/` 으로 이동하고,
     미판정 안건은 남긴다.
  5) 대기/·진행중/ : 자동 아카이브 대상에서 제외한다(작업 유실 방지).
  6) 공유/ 하위 `.bak*` : `--archive-shared-bak` 별도 안전 옵션 사용 시
     3일 초과 `.bak*` 만 `_아카이브/bak_정리/` 로 이동한다.

안전 규칙
  · 파일 삭제 없음(이동만). `_`·`.` 로 시작하는 파일·폴더는 손대지 않는다.
  · 미리보기가 기본. 실제 이동은 --apply.
  · 한 회차 최대 --limit 건(기본 2000). 넘으면 오래된 것부터 한도만큼 옮기고
    남은 건수는 다음 회차로 넘긴다(전부 막으면 주 단위 적체가 영영 안 줄어든다).
  · 주 1회만 실제로 돈다(상태 파일로 스스로 막는다). 타이머는 새로 만들지 않고
    기존 queue-hygiene.timer 가 부르는 queue_hygiene_daily.sh 에서 부른다.
  · 옮긴 목록은 `_아카이브/_manifest_<stamp>.jsonl` 에 from/to/사유로 남긴다.

쓰는 법
  python3 queue_ttl_archive.py                 # 미리보기 (= --dry-run)
  python3 queue_ttl_archive.py --dry-run       # 미리보기(명시)
  python3 queue_ttl_archive.py --apply         # 실제(주 1회 게이트 적용)
  python3 queue_ttl_archive.py --apply --force # 주 1회 게이트 무시(수동 실행)
  python3 queue_ttl_archive.py --days 7 --limit 200 --root <보드경로> --json
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil
import sys
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
ROOT_DEFAULT = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐"
STATE = os.path.expanduser("~/.hermes/state/queue_archive_weekly.json")
ARCHIVE_NAME = "_아카이브"
ID_RE = re.compile(r"([0-9]{6}-[0-9A-Za-z]+)")
TS_RE = re.compile(r"\.bak")
SKIP_PREFIX = ("_", ".")


def frontmatter(path):
    try:
        t = open(path, encoding="utf-8", errors="replace").read()
    except Exception:
        return {}, ""
    d = {}
    if t.startswith("---"):
        end = t.find("\n---", 3)
        if end > 0:
            for line in t[3:end].splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    d[k.strip()] = v.strip().strip('"')
    return d, t


def parse_dt(s):
    s = (s or "").strip()
    if not s:
        return None
    try:
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        for fmt in ("%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y%m%d"):
            try:
                dt = datetime.strptime(s[:len(fmt) + 2].strip(), fmt)
                break
            except Exception:
                dt = None
        if dt is None:
            return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=KST)
    return dt


def ticket_files(folder):
    out = []
    for p in glob.glob(os.path.join(folder, "*.md")):
        name = os.path.basename(p)
        if name.startswith(SKIP_PREFIX):
            continue
        out.append(p)
    return out


def open_ticket_ids(root):
    """지금 살아있는 티켓(대기·진행중·보류)이 참조하는 완료 티켓 번호 집합.

    티켓 번호가 등장하는 모든 자리(머리말·본문·진행 기록)를 본다.
    이 집합에 들어 있는 번호는 완료/ 에서 옮기지 않는다.
    """
    refs = set()
    patterns = ["대기/*.md", "진행중/*/*.md", "보류/*.md"]
    for pat in patterns:
        for p in glob.glob(os.path.join(root, pat)):
            name = os.path.basename(p)
            if name.startswith(SKIP_PREFIX):
                continue
            meta, text = frontmatter(p)
            own = (meta.get("id") or "").upper()
            for m in ID_RE.findall(text):
                mu = m.upper()
                if mu and mu != own:
                    refs.add(mu)
    return refs


def done_ids(root):
    ids = set()
    for sub in ("완료", "취소"):
        for p in glob.glob(os.path.join(root, sub, "*.md")):
            meta, _ = frontmatter(p)
            tid = (meta.get("id") or "").upper()
            if not tid:
                m = re.match(r"^(?:auto_)?([0-9]{6}-[0-9A-Za-z]+)_", os.path.basename(p))
                if m:
                    tid = m.group(1).upper()
            if tid:
                ids.add(tid)
    return ids


def pick_done(root, days, refs, now):
    picked, skipped_ref, no_date = [], [], []
    for p in ticket_files(os.path.join(root, "완료")):
        meta, _ = frontmatter(p)
        tid = (meta.get("id") or "").upper()
        if not tid:
            m = re.match(r"^(?:auto_)?([0-9]{6}-[0-9A-Za-z]+)_", os.path.basename(p))
            tid = m.group(1).upper() if m else ""
        dt = parse_dt(meta.get("completed_at")) or parse_dt(meta.get("verified_at"))
        if dt is None:
            no_date.append(os.path.basename(p))
            continue
        if now - dt <= timedelta(days=days):
            continue
        if tid and tid in refs:
            skipped_ref.append((os.path.basename(p), tid))
            continue
        picked.append((p, "완료 %d일 경과" % (now - dt).days, dt))
    return picked, skipped_ref, no_date


def hold_files(folder):
    """보류 폴더의 살아있는 .md + 구버전 .bak 사본(.md.bak_*)까지."""
    out = []
    for p in glob.glob(os.path.join(folder, "*")):
        name = os.path.basename(p)
        if not os.path.isfile(p) or name.startswith(SKIP_PREFIX):
            continue
        if name.endswith(".md") or ".md.bak" in name:
            out.append(p)
    return out


def pick_hold(root, days, done, now):
    picked = []
    for p in hold_files(os.path.join(root, "보류")):
        name = os.path.basename(p)
        try:
            mtime = datetime.fromtimestamp(os.path.getmtime(p), tz=KST)
        except Exception:
            continue
        if now - mtime <= timedelta(days=days):
            continue
        meta, _ = frontmatter(p)
        tid = (meta.get("id") or "").upper()
        if TS_RE.search(name):
            picked.append((p, "보류 구버전 .bak 사본", mtime))
        elif tid and tid in done:
            picked.append((p, "보류 중복(이미 완료/취소에 있음)", mtime))
    return picked


def pick_cancel(root, days, now):
    """취소/ 티켓 중 수정 시각(mtime)이 days일을 넘은 건을 고른다."""
    picked = []
    cancel_dir = os.path.join(root, "취소")
    if not os.path.isdir(cancel_dir):
        return picked
    for p in ticket_files(cancel_dir):
        try:
            mtime = datetime.fromtimestamp(os.path.getmtime(p), tz=KST)
        except Exception:
            continue
        if now - mtime <= timedelta(days=days):
            continue
        picked.append((p, "취소 %d일 경과" % (now - mtime).days, mtime))
    return picked


PROPOSAL_JUDGED_STATUSES = {
    "승인", "거절", "반려", "취소", "완료", "판정완료", "기각", "종결", "아카이브",
    "approved", "rejected", "done", "closed",
}
PROPOSAL_JUDGED_VERDICTS = {"approve", "reject", "승인", "거절", "반려", "보류", "기각"}


def pick_proposal(root, days, now):
    """제안함/ 서류 중 판정이 끝나고 days일이 지난 것만 고른다(미판정 안건은 유지)."""
    picked, kept_unjudged = [], 0
    prop_dir = os.path.join(root, "제안함")
    if not os.path.isdir(prop_dir):
        return picked, kept_unjudged

    review_state = {}
    state_file = os.path.join(prop_dir, "_결재검토상태.json")
    if os.path.isfile(state_file):
        try:
            review_state = json.load(open(state_file, encoding="utf-8"))
        except Exception:
            review_state = {}

    for p in ticket_files(prop_dir):
        try:
            mtime = datetime.fromtimestamp(os.path.getmtime(p), tz=KST)
        except Exception:
            continue
        if now - mtime <= timedelta(days=days):
            continue

        meta, text = frontmatter(p)
        status = (meta.get("status") or "").strip().lower()
        name = os.path.basename(p)
        entry = review_state.get(name) or {}
        coord_verdict = ((entry.get("coord") or {}).get("verdict") or "").strip().lower()
        stage = (entry.get("stage") or "").strip().lower()

        is_judged = (
            status in PROPOSAL_JUDGED_STATUSES
            or "## ✅ 결과" in text
            or stage == "done"
            or coord_verdict in PROPOSAL_JUDGED_VERDICTS
        )
        if not is_judged:
            kept_unjudged += 1
            continue
        picked.append((p, "제안함 판정완료 %d일 경과" % (now - mtime).days, mtime))
    return picked, kept_unjudged


SHARED_BAK_SKIP_DIRS = {
    "_아카이브", "_archive", "_backups", "backups", "_잡파일보관", "_티켓백업", ".git", "백로그_큐",
}


def pick_shared_bak(shared_dir, days, now):
    """공유/ 하위 .bak* 파일 중 days일 초과 건만 고른다(티켓 아카이브와 분리된 옵션)."""
    picked = []
    if not shared_dir or not os.path.isdir(shared_dir):
        return picked
    for dirpath, dirnames, filenames in os.walk(shared_dir):
        dirnames[:] = [d for d in dirnames if d not in SHARED_BAK_SKIP_DIRS]
        for fname in filenames:
            if ".bak" not in fname or fname.startswith(SKIP_PREFIX):
                continue
            p = os.path.join(dirpath, fname)
            try:
                mtime = datetime.fromtimestamp(os.path.getmtime(p), tz=KST)
            except Exception:
                continue
            if now - mtime <= timedelta(days=days):
                continue
            picked.append((p, "공유 .bak %d일 경과" % (now - mtime).days, mtime))
    return picked


def weekly_allowed(state_path, now, force):
    if force:
        return True, "force"
    try:
        st = json.load(open(state_path, encoding="utf-8"))
        last = parse_dt(st.get("last_apply"))
    except Exception:
        last = None
    if last and (now - last) < timedelta(days=7):
        return False, "이번 주 이미 실행(%s)" % last.strftime("%Y-%m-%d %H:%M")
    return True, "이번 주 첫 실행"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=ROOT_DEFAULT)
    ap.add_argument("--days", type=int, default=3)
    ap.add_argument("--limit", type=int, default=2000,
                    help="한 회차 최대 이동 건수(기본 2000, 넘으면 오래된 것부터)")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--dry-run", dest="dry_run", action="store_true",
                    help="미리보기(기본값). --apply 와 함께 주면 미리보기만 한다")
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--state", default=STATE)
    ap.add_argument("--archive-shared-bak", action="store_true",
                    help="공유/ 하위 3일 초과 .bak* 파일을 _아카이브/bak_정리/ 로 분리 이동")
    ap.add_argument("--shared-dir", default="",
                    help="--archive-shared-bak 대상 경로(기본: --root 의 상위 공유 폴더)")
    a = ap.parse_args()
    if a.dry_run and a.apply:
        print("--dry-run 과 --apply 를 함께 받았습니다. 안전하게 미리보기로만 돕니다.",
              file=sys.stderr)
        a.apply = False

    now = datetime.now(KST)
    root = a.root
    if not os.path.isdir(root):
        print("보드 없음: %s" % root, file=sys.stderr)
        return 2

    refs = open_ticket_ids(root)
    done = done_ids(root)
    done_pick, skipped_ref, no_date = pick_done(root, a.days, refs, now)
    cancel_pick = pick_cancel(root, a.days, now)
    hold_pick = pick_hold(root, a.days, done, now)
    prop_pick, prop_kept = pick_proposal(root, a.days, now)
    shared_dir = a.shared_dir or os.path.dirname(os.path.abspath(root))
    bak_pick = pick_shared_bak(shared_dir, a.days, now) if a.archive_shared_bak else []

    items = sorted(
        done_pick + cancel_pick + hold_pick + prop_pick + bak_pick,
        key=lambda x: x[2],
    )   # 오래된 것부터
    total = len(items)

    report = {
        "at": now.strftime("%Y-%m-%d %H:%M"),
        "root": root,
        "days": a.days,
        "open_refs": len(refs),
        "done_candidates": len(done_pick),
        "done_kept_referenced": len(skipped_ref),
        "done_no_date": len(no_date),
        "cancel_candidates": len(cancel_pick),
        "hold_candidates": len(hold_pick),
        "proposal_candidates": len(prop_pick),
        "proposal_kept_unjudged": prop_kept,
        "shared_bak_enabled": a.archive_shared_bak,
        "shared_bak_candidates": len(bak_pick),
        "total": total,
        "apply": a.apply,
    }

    # 전부 막는 방식은 주 단위 적체가 한도를 넘는 순간 영영 못 옮긴다(다음 주엔 더 쌓임).
    # 그래서 오래된 것부터 한도만큼 옮기고 나머지는 다음 회차로 넘긴다.
    if total > a.limit:
        report["trimmed"] = total - a.limit
        report["limit_note"] = ("대상 %d건 중 오래된 %d건만 옮깁니다(남은 %d건은 다음 회차)"
                                % (total, a.limit, total - a.limit))
        items = items[:a.limit]

    if not a.apply:
        report["preview"] = [os.path.basename(p) + " ← " + why for p, why, _d in items[:20]]
        print(json.dumps(report, ensure_ascii=False, indent=1))
        print("\n미리보기만 했습니다. 실제로 옮기려면 --apply")
        return 0

    ok, why = weekly_allowed(a.state, now, a.force)
    if not ok:
        report["skipped"] = why
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 0

    if total == 0:
        report["moved"] = 0
        report["note"] = "7일 넘은 대상이 없습니다(그대로 둠, 주 1회 게이트는 소모하지 않음)"
        print(json.dumps(report, ensure_ascii=False, indent=1))
        return 0

    stamp = now.strftime("%Y%m%d_%H%M%S")
    manifest_dir = os.path.join(root, ARCHIVE_NAME)
    os.makedirs(manifest_dir, exist_ok=True)
    manifest = os.path.join(manifest_dir, "_manifest_%s.jsonl" % stamp)
    moved, failed = [], []
    with open(manifest, "w", encoding="utf-8") as mf:
        for p, why, _d in items:
            if why.startswith("공유 .bak"):
                sub = "bak_정리"
            elif (os.sep + "완료" + os.sep) in p:
                sub = "완료"
            elif (os.sep + "취소" + os.sep) in p:
                sub = "취소"
            elif (os.sep + "제안함" + os.sep) in p:
                sub = "제안함"
            else:
                sub = "보류"
            dest_dir = os.path.join(manifest_dir, sub, now.strftime("%Y-%m"))
            os.makedirs(dest_dir, exist_ok=True)
            dest = os.path.join(dest_dir, os.path.basename(p))
            if os.path.exists(dest):
                # 같은 이름이 한 회차에 3건 이상이면 stamp 접두만으로는 또 겹쳐
                # 앞서 옮긴 파일을 덮어쓴다(2026-12-20 369건 중 45건 소실).
                # 붙는 번호를 올려 가며 반드시 빈 자리를 찾는다.
                n = 1
                while True:
                    cand = os.path.join(dest_dir, "%s_%s_%s" % (stamp, n, os.path.basename(p)))
                    if not os.path.exists(cand):
                        dest = cand
                        break
                    n += 1
            try:
                shutil.move(p, dest)
                moved.append((p, dest, why))
                mf.write(json.dumps({"from": p, "to": dest, "why": why,
                                     "at": now.isoformat()}, ensure_ascii=False) + "\n")
            except Exception as e:
                failed.append((p, str(e)[:120]))

    report["moved"] = len(moved)
    report["failed"] = len(failed)
    report["manifest"] = manifest
    os.makedirs(os.path.dirname(a.state), exist_ok=True)
    json.dump({"last_apply": now.isoformat(), "moved": len(moved), "manifest": manifest},
              open(a.state, "w", encoding="utf-8"), ensure_ascii=False)
    print(json.dumps(report, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
