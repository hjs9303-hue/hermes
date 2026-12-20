#!/usr/bin/env python3
"""반납 원인 코드화와 컨텍스트 패킹 (261217-ORG08).

- 기본 실행: 대기·보류 티켓의 반납 기록을 원인 코드로 분류해 통계만 출력(읽기 전용).
- --pack <ID>: 다음 담당이 바로 이어받을 인수인계 패킷(반납 이력·실패 모양·증거·관련 문서)을 출력.
- --apply-codes [--limit N]: return_count>=1 티켓 머리말에 return_reason_code를 찍는다.
  찍기 전 원본을 증거/org08_code_backup_<날짜>/ 에 백업한다. 이미 코드가 있으면 건너뛴다.
새 서비스 없음. queue_board.py 핵심 엔진은 건드리지 않는다.
"""
import argparse, json, re, shutil, sys
from collections import Counter
from datetime import datetime
from pathlib import Path

ROOT = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")

CODES = {
    "INFO_LACK": "정보 부족",
    "SCOPE_MISMATCH": "스코프 불일치",
    "VERIFY_FAIL": "검증 실패",
    "DEPENDENCY_WAIT": "의존성 대기",
    "FILE_LOCK": "파일 점유·겹침",
    "NO_PROGRESS": "진행 기록 없음",
    "DATE_GATE": "날짜·시험 게이트",
    "DECISION_WAIT": "결정 대기",
    "DUPLICATE": "중복",
    "WRONG_PICK": "잘못 집음",
    "REPEAT_RETURN": "반복 반납 격리",
    "OTHER": "기타",
}
RULES = [
    ("DATE_GATE", ["날짜 전", "병행 확인 뒤", "병행 뒤", "시험후", "시험 후", "재개일", "실행 금지", "선점 금지"]),
    ("DECISION_WAIT", ["결정 대기", "결정 필요", "승인 필요", "승인 영역", "판단으로 재개", "결정으로"]),
    ("FILE_LOCK", ["파일 점유", "파일 잠금", "겹침", "같은 파일"]),
    ("NO_PROGRESS", ["기록 30분 없음", "무기록", "기록이 끊", "기록 없음"]),
    ("VERIFY_FAIL", ["검증 실패", "검사 실패", "가짜 완료", "verify", "실패/반납"]),
    ("DEPENDENCY_WAIT", ["선행", "blocked_reason", "의존", "waiting_for"]),
    ("DUPLICATE", ["중복"]),
    ("WRONG_PICK", ["잘못 집", "잘못 가져"]),
    ("INFO_LACK", ["정보 부족", "자료 없음", "미확인", "원본 없음"]),
    ("SCOPE_MISMATCH", ["스코프", "범위가 커", "규모 큼", "범위 불일치"]),
    ("REPEAT_RETURN", ["3회 반납 초과", "반납 초과", "자동격리", "보류 격리"]),
]

def classify(text):
    for code, keys in RULES:
        if any(k in text for k in keys):
            return code
    return "OTHER"

def frontmatter(text):
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    meta = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.strip().strip('"')
    return meta

def return_evidence(text, meta):
    parts = []
    for k in ("blocked_reason", "escalated_reason"):
        if meta.get(k):
            parts.append(meta[k])
    for line in text.splitlines():
        if "반납" in line or "자동격리" in line or "돌려보냄" in line:
            parts.append(line.strip())
    return "\n".join(parts)

def scan(root):
    rows = []
    for folder in ("대기", "보류"):
        d = root / folder
        if not d.exists():
            continue
        for f in sorted(d.glob("*.md")):
            try:
                text = f.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            meta = frontmatter(text)
            try:
                rc = int(meta.get("return_count", "0") or 0)
            except ValueError:
                rc = 0
            ev = return_evidence(text, meta)
            if ev.strip() in ("보류 세 칸 자동 채움", ""):
                ev = ""
            if rc >= 1 or any(k in ev for k in ("반납", "격리", "돌려보냄")):
                rows.append({"file": f, "folder": folder, "id": meta.get("id", f.stem),
                             "title": meta.get("title", ""), "return_count": rc,
                             "code": meta.get("return_reason_code") or classify(ev),
                             "coded": bool(meta.get("return_reason_code")), "evidence": ev})
    return rows

def stats(rows):
    exp = [r for r in rows if r["return_count"] >= 1]
    again = [r for r in rows if r["return_count"] >= 2]
    return {
        "scanned_with_return_evidence": len(rows),
        "return_experienced": len(exp),
        "re_returned_ge2": len(again),
        "re_return_rate_pct": round(100 * len(again) / len(exp), 1) if exp else 0,
        "already_coded": sum(1 for r in rows if r["coded"]),
        "by_code": dict(Counter(r["code"] for r in rows).most_common()),
        "by_code_kr": {CODES.get(k, k): v for k, v in Counter(r["code"] for r in rows).most_common()},
    }

def find_ticket(root, tid):
    hits = [p for p in root.rglob(f"*{tid}*.md") if ".bak" not in p.name]
    return hits[0] if hits else None

def pack(root, tid):
    f = find_ticket(root, tid)
    if not f:
        return None
    text = f.read_text(encoding="utf-8", errors="ignore")
    meta = frontmatter(text)
    ev = return_evidence(text, meta)
    keep = []
    for line in text.splitlines():
        s = line.strip()
        if any(k in s for k in ("실패 모양", "다시 쓸 것", "증거 자리", "다음에 고칠", "조사지도", "원인:")):
            keep.append(s)
    return {
        "id": meta.get("id", tid), "title": meta.get("title", ""), "file": str(f),
        "status": meta.get("status", ""), "return_count": meta.get("return_count", "0"),
        "return_reason_code": meta.get("return_reason_code") or classify(ev),
        "return_reason_kr": CODES.get(meta.get("return_reason_code") or classify(ev), ""),
        "return_history": [l for l in ev.splitlines() if l][:12],
        "context_lines": keep[:16],
        "next_checklist": ["반납 원인 코드부터 확인", "실패 모양과 증거 자리 먼저 읽기",
                           "같은 측정·조사 반복 금지(조사지도 먼저)", "막히면 코드와 함께 반납"],
    }

def apply_codes(root, rows, limit):
    targets = [r for r in rows if r["return_count"] >= 1 and not r["coded"]][:limit]
    if not targets:
        return {"applied": 0, "skipped": 0}
    backup = root / "증거" / f"org08_code_backup_{datetime.now():%Y%m%d_%H%M}"
    backup.mkdir(parents=True, exist_ok=True)
    applied = 0
    for r in targets:
        f = r["file"]
        shutil.copy2(f, backup / f.name)
        text = f.read_text(encoding="utf-8", errors="ignore")
        if "return_reason_code:" in text:
            continue
        text = re.sub(r"(^return_count:.*$)", rf"\1\nreturn_reason_code: {r['code']}",
                      text, count=1, flags=re.M)
        f.write_text(text, encoding="utf-8")
        applied += 1
    return {"applied": applied, "backup_dir": str(backup)}

def main():
    p = argparse.ArgumentParser(description="반납 원인 코드화와 컨텍스트 패킹")
    p.add_argument("--root", type=Path, default=ROOT)
    p.add_argument("--pack", metavar="ID", help="티켓 인수인계 패킷 출력")
    p.add_argument("--apply-codes", action="store_true", help="머리말에 원인 코드 찍기")
    p.add_argument("--limit", type=int, default=30)
    p.add_argument("--json", action="store_true")
    a = p.parse_args()
    if a.pack:
        pk = pack(a.root, a.pack)
        if not pk:
            print(f"[error] {a.pack} 티켓을 찾지 못했습니다.")
            return 2
        print(json.dumps(pk, ensure_ascii=False, indent=1))
        return 0
    rows = scan(a.root)
    before = stats(rows)
    out = {"before": before}
    if a.apply_codes:
        out["apply"] = apply_codes(a.root, rows, a.limit)
        out["after"] = stats(scan(a.root))
    if a.json:
        print(json.dumps(out, ensure_ascii=False, indent=1))
    else:
        print(f"반납 근거 있는 티켓 {before['scanned_with_return_evidence']}건 · "
              f"반납 경험 {before['return_experienced']}건 · 재반납(2회 이상) {before['re_returned_ge2']}건 "
              f"({before['re_return_rate_pct']}%) · 코드 찍힌 것 {before['already_coded']}건")
        for k, v in before["by_code"].items():
            print(f"  {k}({CODES.get(k,k)}): {v}건")
        if a.apply_codes:
            print(f"적용 {out['apply']['applied']}건 · 백업 {out['apply'].get('backup_dir','-')} · "
                  f"적용 뒤 코드 찍힌 것 {out['after']['already_coded']}건")
    return 0

if __name__ == "__main__":
    sys.exit(main())
