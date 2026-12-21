#!/usr/bin/env python3
"""티켓 분류 3단계 검사 (담당C 단순화, 2026-12-21).

왜: 활성 티켓 priority 표기가 9종(0/P0/1/2/3/4/5/9/빈값)으로 갈라져
정렬·게이트 판정이 표기마다 달라진다. stage/tier 빈값도 절반 가까이 된다.
owner는 any가 대부분이라 배정 정보가 없다.

3단계 정본(제안, 코어 반영은 별도 티켓):
  상=1 : 0,P0,1,P1,urgent,critical,highest,high,상
  중=2 : 2,3,P2, 빈값(기본)
  하=5 : 4,5,7,9,50,99,normal,medium,보통,low,하
값 1/2/5를 쓰는 이유: 기존 게이트(prio<=1 긴급예외, simple_score impact,
4분면 문턱)를 안 바꾸고 그대로 쓸 수 있다. 상을 0으로 몰면 활성 63%가
긴급중요로 부풀어 정렬이 무너진다(선작업 실측).

stage 정본: 선작업/실행/검수 3종만. 빈값은 tier로 유추(light=실행, 그외=선작업)
  — queue_board add의 기존 기본값 규칙과 같다.
tier 정본: light/normal/heavy 3종만. medium/작음 등은 normal/light로 접는다.
owner: any/빈값/미정은 배정 아님. 지정 owner는 사유와 함께만 의미가 있다.

쓰는 법:
  ticket_class_check.py audit    # 활성 폴더 분포 + 접기 시뮬레이션 (읽기 전용)
  ticket_class_check.py check    # 대기+진행중이 3단계 정본인지, 어긋나면 rc=1
  ticket_class_check.py --selftest
"""
import collections
import glob
import os
import re
import sys

ROOT = os.path.expanduser("~/.hermes/local_queue/백로그_큐")
PRIO3 = {1: "상", 2: "중", 5: "하"}
STAGES = ("선작업", "실행", "검수")
TIERS = ("light", "normal", "heavy")


def fold_priority(raw):
    """기존 표기 -> 1/2/5. 모르는 값은 중(2)."""
    s = str(raw or "").strip().lower()
    if s in ("", "2", "3", "p2"):
        return 2
    if s in ("0", "p0", "1", "p1", "urgent", "critical", "highest", "high", "상"):
        return 1
    if s in ("4", "5", "7", "9", "50", "99", "normal", "medium", "보통", "low", "하"):
        return 5
    m = re.match(r"^p(\d)$", s)
    if m:
        return 1 if int(m.group(1)) <= 1 else 2
    try:
        n = int(float(s))
    except ValueError:
        return 2
    return 1 if n <= 1 else (2 if n <= 3 else 5)


def fold_stage(raw, tier=""):
    s = str(raw or "").strip()
    if s in STAGES:
        return s
    if s in ("지원", "총괄", "조율", "자문"):
        return "선작업"
    return "실행" if str(tier).strip().lower() == "light" else "선작업"


def fold_tier(raw):
    s = str(raw or "").strip().lower()
    if s in TIERS:
        return s
    if s in ("작음", "small"):
        return "light"
    if s in ("큼", "large", "xl"):
        return "heavy"
    return "normal"  # 빈값·medium·보통 포함


def parse_fm(path):
    try:
        txt = open(path, encoding="utf-8", errors="ignore").read(6000)
    except OSError:
        return {}
    if not txt.startswith("---"):
        return {}
    end = txt.find("\n---", 3)
    if end < 0:
        return {}
    meta = {}
    for line in txt[3:end].splitlines():
        m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", line)
        if m:
            meta[m.group(1)] = m.group(2).strip().strip('"').strip("'")
    return meta


def active_files(folders):
    out = []
    for fo in folders:
        for p in glob.glob(os.path.join(ROOT, fo, "**", "*.md"), recursive=True):
            if ".bak" not in os.path.basename(p):
                out.append((fo, p))
    return out


def audit():
    folders = ["대기", "진행중", "보류", "제안함"]
    files = active_files(folders)
    print(f"활성 파일 {len(files)}건 " + " ".join(
        f"{fo}={sum(1 for f, _ in files if f == fo)}" for fo in folders))
    for key in ("priority", "stage", "tier", "owner"):
        c = collections.Counter()
        for _, p in files:
            v = parse_fm(p).get(key, "")
            c[v if v else "<빈값>"] += 1
        top = ", ".join(f"{k}={n}" for k, n in c.most_common(12))
        print(f"{key}: {len(c)}종 | {top}")
    folded = collections.Counter()
    changed = 0
    for _, p in files:
        m = parse_fm(p)
        new = fold_priority(m.get("priority", m.get("prio", "")))
        folded[PRIO3[new]] += 1
        if str(m.get("priority", "")).strip() != str(new):
            changed += 1
    print(f"priority 접기 뒤: {dict(folded)} (표기 바뀌는 건 {changed})")
    empty_stage = sum(1 for _, p in files if not parse_fm(p).get("stage"))
    empty_tier = sum(1 for _, p in files if not parse_fm(p).get("tier"))
    any_owner = sum(1 for _, p in files
                    if parse_fm(p).get("owner", "") in ("", "any", "미정"))
    print(f"stage 빈값 {empty_stage} · tier 빈값 {empty_tier} · "
          f"owner any/빈값/미정 {any_owner} / {len(files)}")
    return 0


def check():
    bad = []
    for fo, p in active_files(["대기", "진행중"]):
        m = parse_fm(p)
        pr = str(m.get("priority", "")).strip()
        if pr not in ("1", "2", "5"):
            bad.append((fo, os.path.basename(p), f"priority={pr or '<빈값>'}"))
        elif m.get("stage") and m["stage"] not in STAGES:
            bad.append((fo, os.path.basename(p), f"stage={m['stage']}"))
        elif m.get("tier") and m["tier"] not in TIERS:
            bad.append((fo, os.path.basename(p), f"tier={m['tier']}"))
    for fo, name, why in bad[:30]:
        print(f"[어긋남] {fo}/{name} {why}")
    print(f"check: 어긋남 {len(bad)}건")
    return 1 if bad else 0


def selftest():
    cases = [("0", 1), ("P0", 1), ("1", 1), ("P1", 1), ("high", 1), ("상", 1),
             ("2", 2), ("3", 2), ("P2", 2), ("", 2), (None, 2), ("모름", 2),
             ("4", 5), ("5", 5), ("9", 5), ("99", 5), ("normal", 5), ("low", 5)]
    for raw, want in cases:
        got = fold_priority(raw)
        assert got == want, (raw, got, want)
    assert fold_stage("", "light") == "실행"
    assert fold_stage("", "heavy") == "선작업"
    assert fold_stage("검수") == "검수"
    assert fold_stage("지원") == "선작업"
    assert fold_tier("") == "normal"
    assert fold_tier("medium") == "normal"
    assert fold_tier("작음") == "light"
    assert fold_tier("heavy") == "heavy"
    print("selftest PASS", len(cases) + 8, "건")
    return 0


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else "audit"
    if arg == "--selftest":
        sys.exit(selftest())
    if arg == "check":
        sys.exit(check())
    sys.exit(audit())
