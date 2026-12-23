#!/usr/bin/env python3
"""댓글 분석·반대 시각·액션 아이템 분리 카드 (261217-RR05).

- 입력: 로컬 댓글 파일(JSON 배열/JSONL/한 줄 한 댓글 txt). 다운로드 기능 없음.
- 기본 실행: 읽기 전용 미리보기(카드 마크다운을 화면 출력).
- --apply --out <파일>: 카드 파일 저장. --note <노트>: 백업 후 노트 끝에 카드 붙이기.
- 표본 수와 분류 기준을 카드에 적고, 여론처럼 단정하지 않는다.
"""
import argparse, json, re, shutil, sys
from collections import Counter
from datetime import datetime
from pathlib import Path

RULES = [
    ("액션", ["해봐야", "적용해", "실천", "해볼게", "해 보겠", "따라 해", "시작했", "바꿨", "도전"]),
    ("반대·우려", ["반대", "아니라고", "틀렸", "위험", "걱정", "우려", "문제는", "단점", "실패", "안 됩니다", "별로"]),
    ("질문", ["?", "궁금", "어떻게", "왜 ", "무엇", "알려주세요", "인가요", "일까요"]),
    ("정보추가", ["참고로", "추가로", "출처", "링크", "논문", "통계", "실제로는", "경험상"]),
    ("동의·공감", ["맞아요", "공감", "동의", "좋은", "도움", "감사", "정확", "인정"]),
]

def load(path):
    text = Path(path).read_text(encoding="utf-8", errors="ignore").strip()
    rows = []
    if text.startswith("["):
        data = json.loads(text)
        for d in data:
            if isinstance(d, dict):
                rows.append({"text": str(d.get("text") or d.get("comment") or ""), "likes": d.get("likes", 0)})
            else:
                rows.append({"text": str(d), "likes": 0})
    elif text.startswith("{"):
        for line in text.splitlines():
            if line.strip():
                d = json.loads(line)
                rows.append({"text": str(d.get("text") or d.get("comment") or ""), "likes": d.get("likes", 0)})
    else:
        for line in text.splitlines():
            if line.strip():
                rows.append({"text": line.strip(), "likes": 0})
    return [r for r in rows if r["text"].strip()]

def classify(text):
    for name, keys in RULES:
        if any(k in text for k in keys):
            return name
    return "기타"

def card(rows, title, source):
    for r in rows:
        r["kind"] = classify(r["text"])
    cnt = Counter(r["kind"] for r in rows)
    n = len(rows)
    lines = [f"## 댓글·반대 시각·액션 카드 — {title}", "",
             f"- 표본: 댓글 {n}건 (출처: {source}, 수집 {datetime.now():%Y-%m-%d %H:%M})",
             "- 기준: 키워드 규칙 분류(액션>반대·우려>질문>정보추가>동의·공감 순). 표본이 전체 여론을 대표하지 않으므로 단정하지 않는다.", ""]
    lines.append("### 반응 분포 (표본 안 비율)")
    for kind in ["동의·공감", "반대·우려", "질문", "정보추가", "액션", "기타"]:
        c = cnt.get(kind, 0)
        lines.append(f"- {kind}: {c}건 ({round(100*c/n,1) if n else 0}%)")
    def top(kind, limit=3):
        picked = sorted([r for r in rows if r["kind"] == kind], key=lambda r: -int(r.get("likes") or 0))[:limit]
        return [f"- {r['text'][:120]}" for r in picked] or ["- (없음)"]
    lines += ["", "### 반대 시각 (본문과 분리해 따로 확인)"] + top("반대·우려")
    lines += ["", "### 내 액션 아이템 후보"] + top("액션")
    lines += ["", "### 남은 질문"] + top("질문")
    lines += ["", "> 주의: 댓글 표본은 자기선택 편향이 있어 여론으로 읽지 않는다. 반대 시각은 원본 대조 뒤 판단한다."]
    return "\n".join(lines) + "\n", cnt

def main():
    p = argparse.ArgumentParser(description="댓글 분석·반대 시각·액션 분리 카드")
    p.add_argument("input", help="로컬 댓글 파일(JSON/JSONL/txt)")
    p.add_argument("--title", default="제목 미지정")
    p.add_argument("--apply", action="store_true", help="파일 저장/노트 붙이기")
    p.add_argument("--out", help="카드 저장 파일")
    p.add_argument("--note", help="백업 후 카드 붙일 노트 파일")
    a = p.parse_args()
    rows = load(a.input)
    if not rows:
        print("[error] 댓글 0건"); return 2
    text, cnt = card(rows, a.title, a.input)
    print(text)
    print(f"[통계] 표본 {len(rows)}건 · " + " · ".join(f"{k} {v}" for k, v in cnt.most_common()))
    if a.apply:
        if a.out:
            Path(a.out).write_text(text, encoding="utf-8")
            print(f"[저장] {a.out} {Path(a.out).stat().st_size}바이트")
        if a.note:
            note = Path(a.note)
            shutil.copy2(note, str(note) + ".bak_rr05")
            with note.open("a", encoding="utf-8") as f:
                f.write("\n" + text)
            print(f"[노트] {a.note} 붙임, 백업 {a.note}.bak_rr05")
    return 0

if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_comment_card', 1, True)
    sys.exit(main())
