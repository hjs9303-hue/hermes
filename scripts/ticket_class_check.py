#!/usr/bin/env python3
"""티켓 분류 3단계 검사 (담당C 단순화, 2026-12-21 · CLS3-P2 반영).

왜: 활성 티켓 priority 표기가 9종(0/P0/1/2/3/4/5/9/빈값)으로 갈라져
정렬·게이트 판정이 표기마다 달라진다. stage/tier 빈값도 절반 가까이 된다.
owner는 any가 대부분이라 배정 정보가 없다.

정본 규칙:
  priority 3단계: 상=1, 중=2, 하=5
  stage 정본: 선작업/실행/검수 3종만 (지원/총괄/조율/자문 -> 선작업, 빈값은 tier light면 실행 아니면 선작업)
  tier 정본: light/normal/heavy 3종만 (size보다 tier를 정본으로 사용; 빈값/medium=normal, 작음=light, 큼=heavy)
  owner 규칙: any/빈값/미정은 배정 아님(실제 담당 보고는 claimed_by 기준).
              지정 owner는 assign_reason/owner_reason 사유 있을 때만 인정, 오래 미선점이면 any로 해제.

쓰는 법:
  ticket_class_check.py audit               # 활성 폴더 분포 + 사유 누락 감사 (읽기 전용)
  ticket_class_check.py check               # 대기+진행중이 정본인지 검사, 어긋나면 rc=1
  ticket_class_check.py migrate-p2 --apply  # stage/tier 빈값 정리 + 무사유 오래된 owner 해제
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
UNASSIGNED_OWNERS = ("", "any", "미정", "none", "null")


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
    return "normal"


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
    for key in ("priority", "stage", "tier", "owner", "claimed_by"):
        c = collections.Counter()
        for _, p in files:
            v = parse_fm(p).get(key, "")
            c[v if v else "<빈값>"] += 1
        top = ", ".join(f"{k}={n}" for k, n in c.most_common(10))
        print(f"{key}: {len(c)}종 | {top}")
    fm_list = [(fo, p, parse_fm(p)) for fo, p in files]
    fm_ok = [(fo, p, m) for fo, p, m in fm_list if m]
    no_fm = len(fm_list) - len(fm_ok)
    empty_stage = sum(1 for _, _, m in fm_ok if not m.get("stage"))
    empty_tier = sum(1 for _, _, m in fm_ok if not m.get("tier"))
    any_owner = sum(1 for _, _, m in fm_ok
                    if m.get("owner", "") in UNASSIGNED_OWNERS)
    no_reason_owner = sum(
        1 for _, _, m in fm_ok
        if m.get("owner", "") not in UNASSIGNED_OWNERS
        and not (m.get("assign_reason") or m.get("owner_reason"))
    )
    print(f"정본대상(FM유) {len(fm_ok)}건 (FM없음 {no_fm}건 별도) | "
          f"stage 빈값 {empty_stage} · tier 빈값 {empty_tier} · "
          f"owner any/빈값/미정 {any_owner}/{len(fm_ok)} (배정 아님, 실제 담당=claimed_by) · "
          f"지정 owner 사유 누락 {no_reason_owner}건")
    return 0


def check():
    bad = []
    for fo, p in active_files(["대기", "진행중"]):
        m = parse_fm(p)
        if not m:
            continue
        pr = str(m.get("priority", "")).strip()
        st = str(m.get("stage", "")).strip()
        tr = str(m.get("tier", "")).strip()
        ow = str(m.get("owner", "")).strip()
        if pr not in ("1", "2", "5"):
            bad.append((fo, os.path.basename(p), f"priority={pr or '<빈값>'}"))
        elif not st or st not in STAGES:
            bad.append((fo, os.path.basename(p), f"stage={st or '<빈값>'}"))
        elif not tr or tr not in TIERS:
            bad.append((fo, os.path.basename(p), f"tier={tr or '<빈값>'}"))
        elif ow not in UNASSIGNED_OWNERS and not (m.get("assign_reason") or m.get("owner_reason")):
            bad.append((fo, os.path.basename(p), f"owner={ow}(사유없음)"))
    for fo, name, why in bad[:30]:
        print(f"[어긋남] {fo}/{name} {why}")
    print(f"check: 어긋남 {len(bad)}건")
    return 1 if bad else 0


def migrate_p2(apply=False):
    files = active_files(["대기", "진행중", "보류", "제안함"])
    updated = 0
    for fo, p in files:
        try:
            txt = open(p, encoding="utf-8", errors="ignore").read()
        except OSError:
            continue
        if not txt.startswith("---"):
            continue
        end = txt.find("\n---", 3)
        if end < 0:
            continue
        fm_block = txt[3:end]
        meta = parse_fm(p)
        new_tier = fold_tier(meta.get("tier") or meta.get("size"))
        new_stage = fold_stage(meta.get("stage"), new_tier)
        ow = meta.get("owner", "")
        reason = meta.get("assign_reason") or meta.get("owner_reason")
        claimed = meta.get("claimed_by", "")
        new_pr = str(fold_priority(meta.get("priority")))

        lines = fm_block.splitlines()
        seen_keys = set()
        new_lines = []
        changed = False
        for ln in lines:
            m = re.match(r"^([A-Za-z_][\w-]*):\s*(.*)$", ln)
            if not m:
                new_lines.append(ln)
                continue
            k = m.group(1)
            seen_keys.add(k)
            if k == "tier":
                if meta.get("tier", "") != new_tier:
                    new_lines.append(f'tier: "{new_tier}"')
                    changed = True
                else:
                    new_lines.append(ln)
            elif k == "stage":
                if meta.get("stage", "") != new_stage:
                    new_lines.append(f'stage: "{new_stage}"')
                    changed = True
                else:
                    new_lines.append(ln)
            elif k == "priority":
                if str(meta.get("priority", "")).strip() != new_pr:
                    new_lines.append(f'priority: "{new_pr}"')
                    changed = True
                else:
                    new_lines.append(ln)
            elif k == "owner" and ow not in UNASSIGNED_OWNERS and not reason and not claimed:
                new_lines.append('owner: "any"')
                changed = True
            else:
                new_lines.append(ln)

        if "tier" not in seen_keys:
            new_lines.append(f'tier: "{new_tier}"')
            changed = True
        if "priority" not in seen_keys:
            new_lines.append(f'priority: "{new_pr}"')
            changed = True
        if "stage" not in seen_keys:
            new_lines.append(f'stage: "{new_stage}"')
            changed = True
        if ow not in UNASSIGNED_OWNERS and not reason and claimed and "owner_reason" not in seen_keys:
            new_lines.append('owner_reason: "선점 실행 중"')
            changed = True

        if changed:
            updated += 1
            if apply:
                new_txt = "---" + "\n".join(new_lines) + txt[end:]
                with open(p, "w", encoding="utf-8") as f:
                    f.write(new_txt)
    print(f"migrate-p2 ({'APPLY' if apply else 'DRY-RUN'}): 변경 대상 {updated} / {len(files)}건")
    return 0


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
    for st in ("지원", "총괄", "조율", "자문"):
        assert fold_stage(st) == "선작업"
    assert fold_tier("") == "normal"
    assert fold_tier("medium") == "normal"
    assert fold_tier("작음") == "light"
    assert fold_tier("큼") == "heavy"
    assert fold_tier("heavy") == "heavy"
    assert str(fold_priority("P0")) == "1" and str(fold_priority("")) == "2"
    print("selftest PASS", len(cases) + 12, "건")
    return 0


if __name__ == "__main__":
    arg = sys.argv[1] if len(sys.argv) > 1 else "audit"
    if arg == "--selftest":
        sys.exit(selftest())
    if arg == "check":
        sys.exit(check())
    if arg == "migrate-p2":
        sys.exit(migrate_p2(apply="--apply" in sys.argv[2:]))
    sys.exit(audit())
