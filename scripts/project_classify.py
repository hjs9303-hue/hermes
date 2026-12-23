#!/usr/bin/env python3
"""대기 티켓 project 태그를 8대 분류로 채우고 프로젝트_현황 집계를 만든다 (261220-921).

쓰는 법:
  python3 project_classify.py            # 미리보기(기본, 파일 무변경)
  python3 project_classify.py --apply    # 대기/ 태그 적용 + 공유/프로젝트_현황.md 생성
규칙: 이미 8대 분류면 그대로 둔다. 옛 분류명은 8대 축으로 옮긴다.
      제목·대상파일 키워드로 판정하고, 못 정하면 기가팩토리_코어.
      티켓 번호·본문·완료 이력은 건드리지 않는다(머리말 project 한 줄만).
"""
import sys as _qdb_sys
if "/home/fred9303/.hermes/scripts" not in _qdb_sys.path:
    _qdb_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import qdb_query
import collections
import pathlib
import re
import sys
import time

BASE = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
QUEUE = BASE / "백로그_큐"
AXES = ["기가팩토리_코어", "기가팩토리_QA자동화", "8082_관제UX", "교번표_앱",
        "뮤즈웨이브", "공부앱_자료", "투자_뉴스", "NAS_정리"]
OLD_MAP = {"협업관제_큐구조": "기가팩토리_코어", "음악앱": "뮤즈웨이브",
           "공부방": "공부앱_자료", "유튜브_학습": "뮤즈웨이브"}
RULES = [
    ("NAS_정리", ["nas", "백업", ".bak", "bak ", "청소", "아카이브", "드라이브"]),
    ("기가팩토리_QA자동화", ["자가치유", "완료훅", "실측검문", "가로스크롤", "메타루프", "검수패턴"]),
    ("8082_관제UX", ["8082", "대시보드", "collab", "협업관제", "사내연락망", "관제ux"]),
    ("교번표_앱", ["shift", "교번", "근무표"]),
    ("공부앱_자료", ["study", "공부", "ncs", "법령", "면접", "부교공", "시험자료", "복습"]),
    ("투자_뉴스", ["invest", "투자", "뉴스", "news", "주식", "배당"]),
    ("뮤즈웨이브", ["music", "뮤직", "음악", "유튜브", "youtube", "가사", "플레이리스트"]),
]


def field(text, key):
    m = re.search(rf"^{key}:\s*\"?([^\"\n]*)", text, re.M)
    return m.group(1).strip() if m else ""


def classify(name, text, reclassify=False):
    cur = field(text, "project")
    if cur in AXES and not reclassify:
        return cur
    if cur in OLD_MAP and not reclassify:
        return OLD_MAP[cur]
    hay = (name + " " + field(text, "title") + " " + field(text, "target_file")).lower()
    for axis, keys in RULES:
        if any(k in hay for k in keys):
            return axis
    return "기가팩토리_코어"


def set_project(text, axis):
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end > 0:
            head, rest = text[:end], text[end:]
            if re.search(r"^project:", head, re.M):
                head = re.sub(r"^project:.*$", f'project: "{axis}"', head, count=1, flags=re.M)
            else:
                head = head + f'\nproject: "{axis}"'
            return head + rest
    return f'---\nproject: "{axis}"\n---\n' + text


def main():
    apply = "--apply" in sys.argv[1:]
    reclassify = "--reclassify" in sys.argv[1:]
    if [a for a in sys.argv[1:] if a not in ("--apply", "--reclassify")]:
        print(__doc__)
        return 2
    changed = kept = skipped = 0
    plan = []
    for f in qdb_query.list_paths(QUEUE, "대기"):
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            skipped += 1
            continue
        axis = classify(f.name, text[:3000], reclassify)
        new = set_project(text, axis)
        if new == text:
            kept += 1
        else:
            plan.append((f, axis, new))
    print(f"대기 {kept + len(plan) + skipped}건 · 바꿀 것 {len(plan)}건 · 그대로 {kept}건 · 건너뜀 {skipped}건")
    for f, axis, _ in plan:
        print(f"  {axis} <- {f.name[:80]}")
    if not apply:
        print("미리보기예요. 적용하려면 --apply")
        return 0
    for f, axis, new in plan:
        try:
            cur = f.read_text(encoding="utf-8", errors="replace")
            if classify(f.name, cur[:3000], reclassify) != axis:
                skipped += 1
                continue
            tmp = f.with_suffix(".md.tmp921")
            tmp.write_text(set_project(cur, axis), encoding="utf-8")
            tmp.replace(f)
            changed += 1
        except OSError:
            skipped += 1
    # 집계: 대기/진행중/보류 project 분포 (읽기만)
    lines = ["# 프로젝트 현황 (8대 분류, 261220-921)",
             f"- 갱신: {time.strftime('%Y-%m-%d %H:%M KST')} · project_classify.py 자동 생성", ""]
    for top in ["대기", "진행중", "보류"]:
        cnt = collections.Counter()
        total = 0
        for f in (QUEUE / top).rglob("*.md"):
            total += 1
            try:
                head = f.read_text(encoding="utf-8", errors="replace")[:3000]
            except OSError:
                head = ""
            cnt[field(head, "project") or "(없음)"] += 1
        tagged = total - cnt.get("(없음)", 0)
        lines.append(f"## {top} {total}건 · project 태그 {tagged}/{total}")
        for axis in AXES + sorted(k for k in cnt if k not in AXES):
            if cnt.get(axis):
                lines.append(f"- {axis}: {cnt[axis]}건")
        lines.append("")
    out = BASE / "프로젝트_현황.md"
    out.write_text("\n".join(lines), encoding="utf-8")
    print(f"적용 {changed}건 · 건너뜀 {skipped}건 · 현황 {out} {out.stat().st_size}바이트")
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
