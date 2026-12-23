#!/usr/bin/env python3
"""코드 크기 검사기 — 5년 뒤에도 파일이 비대해지지 않게 지킨다.

쓰는 법:
    python3 ~/.hermes/scripts/code_size_guard.py            # 전체 검사
    python3 ~/.hermes/scripts/code_size_guard.py --changed  # 오늘 바뀐 파일만
    python3 ~/.hermes/scripts/code_size_guard.py --ratchet  # 현재 크기를 기준선으로 저장

규칙:
  - 상한을 넘으면 '경고'가 아니라 '실패'다. 넘긴 파일은 늘리지 말고 쪼갠다.
  - 이미 상한을 넘은 큰 파일(server.py 등)은 '기준선'을 정해
    지금보다 커지는 것만 막는다(래칫). 조금씩 줄여 나가면 된다.
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import datetime
from pathlib import Path

DASH = Path("/home/fred9303/.hermes/services/runtime/dashboard")
BASE = Path("/home/fred9303/.hermes/scripts/.code_size_baseline.json")

# 상한 (줄 수)
LIMITS = {
    "domain": 300,   # domain/ 아래 순수 로직
    "route": 100,    # routes/ 아래 어댑터
    "js": 500,       # static/js, static/**/*.js
    "html": 800,     # 화면 (예외: 아래 GRANDFATHERED)
}

# 이미 큰 파일 — 지금 크기를 기준선으로 두고 '더 커지면' 실패
GRANDFATHERED = {
    "server.py": None,
    "music.html": None,
    "index.html": None,
    "invest.html": None,
    "aptech.html": None,
    "study.html": None,
    "collab.html": None,
    "routes/legacy.py": None,
    "routes/investment.py": None,
    "routes/music.py": None,
    "routes/collab.py": None,
    "routes/study.py": None,
    "routes/system.py": None,
}


def count_lines(p: Path) -> int:
    try:
        with p.open("rb") as f:
            return sum(1 for _ in f)
    except Exception:
        return 0


def kind_of(rel: str) -> str:
    if rel.startswith("domain/") or rel.startswith("routes/"):
        return "route" if rel.startswith("routes/") else "domain"
    if rel.endswith(".html"):
        return "html"
    if rel.endswith(".js"):
        return "js"
    return "other"


def collect():
    """검사 대상 (상대경로, 줄수) 목록."""
    out = []
    for p in DASH.rglob("*"):
        if not p.is_file():
            continue
        rel = str(p.relative_to(DASH))
        if any(x in rel for x in ("__pycache__", "/.", ".bak", "data/", "static/vendor", "node_modules")):
            continue
        if p.suffix not in (".py", ".js", ".html"):
            continue
        if rel.startswith("tests/"):
            continue
        out.append((rel, count_lines(p)))
    return sorted(out)


def load_baseline():
    if BASE.exists():
        try:
            return json.loads(BASE.read_text(encoding="utf-8"))
        except Exception:
            pass
    return {}


def save_baseline(data):
    BASE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--changed", action="store_true", help="최근 1일 안에 바뀐 파일만")
    ap.add_argument("--ratchet", action="store_true", help="지금 크기를 기준선으로 저장")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()

    files = collect()
    baseline = load_baseline()

    if a.ratchet:
        # 이미 상한을 넘은 파일은 전부 기준선에 넣는다(래칫).
        # 새로 만든 파일은 상한 안에서 시작해야 하므로 제외.
        data = {}
        for rel, n in files:
            lim = LIMITS.get(kind_of(rel))
            if rel in GRANDFATHERED or (lim and n > lim):
                data[rel] = n
        data["_saved_at"] = datetime.now().isoformat(timespec="seconds")
        save_baseline(data)
        print(f"기준선 저장: {len([k for k in data if not k.startswith('_')])}개 파일 → {BASE}")
        return 0

    if a.changed:
        try:
            r = subprocess.run(
                ["find", str(DASH), "-maxdepth", "3", "-name", "*.py", "-newermt", "1 day ago",
                 "-o", "-maxdepth", "3", "-name", "*.html", "-newermt", "1 day ago"],
                capture_output=True, text=True, timeout=20)
            changed = {str(Path(x).relative_to(DASH)) for x in r.stdout.split("\n") if x.strip()}
        except Exception:
            changed = set()
        if changed:
            files = [(rel, n) for rel, n in files if rel in changed]

    problems = []
    for rel, n in files:
        base = baseline.get(rel)
        if base is not None or rel in GRANDFATHERED:
            if base is None:
                problems.append((rel, n, f"기준선 없음 — 지금 {n}줄. `--ratchet` 로 기준선을 잡으세요"))
            elif n > base:
                problems.append((rel, n, f"기준선 {base}줄 → 지금 {n}줄 (+{n - base}). 더 키우지 말고 쪼개세요"))
            continue
        k = kind_of(rel)
        lim = LIMITS.get(k)
        if lim and n > lim:
            problems.append((rel, n, f"{k} 상한 {lim}줄 초과 ({n}줄)"))

    if a.json:
        print(json.dumps({"problems": [{"file": r, "lines": n, "why": w} for r, n, w in problems],
                          "checked": len(files)}, ensure_ascii=False, indent=2))
    else:
        print(f"검사 {len(files)}개 파일")
        if not problems:
            print("✅ 모두 상한 안에 있어요")
        else:
            print(f"❌ {len(problems)}건")
            for rel, n, why in problems:
                print(f"  - {rel}: {why}")

    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main())
