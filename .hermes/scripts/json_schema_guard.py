#!/usr/bin/env python3
"""data/ JSON 스키마 지킴이.

왜: data/ 에 JSON이 812개인데 스키마가 없어서, 5년 뒤엔 아무도 구조를 모른다.
     지금 있는 파일을 전부 고치지는 않는다(위험). 대신
      ① 지금 모양을 스키마로 '떠서' 남기고
      ② 그 스키마와 달라지면 알려준다.

쓰는 법:
    python3 json_schema_guard.py --snapshot            # 스키마가 없는 파일의 현재 모양을 뜬다
    python3 json_schema_guard.py --snapshot study_question_bank.json symbols.json
    python3 json_schema_guard.py --check               # 스키마가 있는 파일 전부 검사
    python3 json_schema_guard.py --check --changed     # 오늘 바뀐 파일만
    python3 json_schema_guard.py --list                # 스키마 있는/없는 현황

스키마는 data/_schemas/<파일명>.schema.json 에 저장한다.
"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

DATA = Path("/home/fred9303/.hermes/services/runtime/dashboard/data")
SCHEMAS = DATA / "_schemas"
SKIP_DIRS = {"_schemas", "study_yt", "study_yt_nonmusic", "study_music",
             "cover_cache", "quality_cache"}


def type_of(v):
    if v is None:
        return "null"
    if isinstance(v, bool):
        return "bool"
    if isinstance(v, int):
        return "int"
    if isinstance(v, float):
        return "float"
    if isinstance(v, str):
        return "str"
    if isinstance(v, list):
        return "list"
    if isinstance(v, dict):
        return "dict"
    return "unknown"


def infer(v, depth=0, max_depth=3):
    """값 하나에서 모양(스키마)을 뽑는다. 깊이를 제한해 폭발을 막는다."""
    t = type_of(v)
    if t == "dict" and depth < max_depth:
        return {"type": "dict",
                "keys": {k: infer(x, depth + 1, max_depth) for k, x in list(v.items())[:40]}}
    if t == "list" and depth < max_depth:
        if not v:
            return {"type": "list", "items": None}
        # 앞의 20개만 보고 모양을 뽑는다
        return {"type": "list", "items": infer(v[0], depth + 1, max_depth)}
    return {"type": t}


def diff(actual, expected, path="", out=None, limit=20):
    """actual 이 expected 모양과 다른 곳을 모은다."""
    if out is None:
        out = []
    if len(out) >= limit:
        return out
    et = expected.get("type")
    at = type_of(actual)
    if et == "float" and at == "int":      # 3 vs 3.0 은 같은 것으로 본다
        return out
    # NULL_IS_UNKNOWN: 스키마를 뜬 그 순간 값이 null 이었다는 것은 "그때 비어 있었다"는 뜻이지
    # "언제나 null 이어야 한다"는 규칙이 아니다. next_cursor 처럼 비었다가 채워지는 칸이
    # 여기서 매번 거짓 실패를 냈다(2026-12-13). null 기대는 모양 미정으로 본다.
    if et == "null":
        return out
    if et and et != at:
        out.append(f"{path or '(root)'}: {et} 이어야 하는데 {at}")
        return out
    if et == "dict":
        ek = expected.get("keys", {})
        if isinstance(actual, dict):
            for k, sub in ek.items():
                if k not in actual:
                    out.append(f"{path}.{k}: 키가 사라졌어요")
                else:
                    diff(actual[k], sub, f"{path}.{k}", out, limit)
    if et == "list" and expected.get("items") and isinstance(actual, list):
        if actual:
            diff(actual[0], expected["items"], f"{path}[0]", out, limit)
    return out


def json_files():
    for p in sorted(DATA.glob("*.json")):
        if p.name.endswith(".schema.json"):
            continue
        yield p


def schema_path(p: Path) -> Path:
    return SCHEMAS / (p.name + ".schema.json")


def cmd_snapshot(names):
    SCHEMAS.mkdir(exist_ok=True)
    made = 0
    targets = [DATA / n for n in names] if names else list(json_files())
    for p in targets:
        if not p.exists():
            print(f"  건너뜀(없음): {p.name}")
            continue
        sp = schema_path(p)
        if sp.exists() and not names:
            continue
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"  건너뜀(깨진 JSON): {p.name} — {str(e)[:60]}")
            continue
        schema = {"_file": p.name,
                  "_saved_at": time.strftime("%Y-%m-%dT%H:%M:%S"),
                  "root": infer(data)}
        sp.write_text(json.dumps(schema, ensure_ascii=False, indent=1), encoding="utf-8")
        made += 1
    print(f"스키마 저장 {made}개 → {SCHEMAS}")


def cmd_check(changed_only):
    if not SCHEMAS.exists():
        print("스키마 폴더가 없어요. 먼저 --snapshot 하세요.")
        return 1
    cutoff = time.time() - 86400 if changed_only else 0
    checked = bad = 0
    for sp in sorted(SCHEMAS.glob("*.schema.json")):
        try:
            schema = json.loads(sp.read_text(encoding="utf-8"))
        except Exception:
            continue
        name = schema.get("_file")
        if not name:
            continue
        p = DATA / name
        if not p.exists():
            continue
        if changed_only and p.stat().st_mtime < cutoff:
            continue
        checked += 1
        try:
            actual = json.loads(p.read_text(encoding="utf-8"))
        except Exception as e:
            print(f"❌ {name}: JSON 이 깨졌어요 — {str(e)[:80]}")
            bad += 1
            continue
        problems = diff(actual, schema.get("root", {}))
        if problems:
            bad += 1
            print(f"❌ {name}")
            for x in problems[:5]:
                print(f"     {x}")
    print(f"\n검사 {checked}개 · 문제 {bad}개")
    return 0 if bad == 0 else 1


def cmd_list():
    files = list(json_files())
    with_schema = sum(1 for p in files if schema_path(p).exists())
    print(f"JSON {len(files)}개 · 스키마 있음 {with_schema}개 · 없음 {len(files) - with_schema}개")
    if with_schema < 15:
        print("\n스키마 있는 파일:")
        for p in files:
            if schema_path(p).exists():
                print(f"  - {p.name}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--snapshot", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--changed", action="store_true")
    ap.add_argument("--list", action="store_true")
    ap.add_argument("names", nargs="*")
    a = ap.parse_args()

    if a.list:
        return cmd_list()
    if a.snapshot:
        return cmd_snapshot(a.names) or 0
    if a.check:
        return cmd_check(a.changed)
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
