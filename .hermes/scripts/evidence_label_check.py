#!/usr/bin/env python3
"""완료 기록의 숫자에 붙은 [실측]/[추정] 이름표를 검사한다 (2026-12-15).

왜: 지우 님 지시 "실측 기반, 추측 금지"가 107회 있었지만 규칙 문서에만 있었고
    완료 기록에서는 아무도 확인하지 않았다. 숫자만 보고 판단하면 추정이 사실처럼 굳는다.

쓰는 법:
  python3 evidence_label_check.py              # 최근 1일 완료 기록 검사
  python3 evidence_label_check.py --days 3     # 3일치
  python3 evidence_label_check.py --strict     # 걸린 게 있으면 종료코드 1 (게이트용)
  python3 evidence_label_check.py --json       # 기계가 읽는 형태

무엇을 보나:
  - 완료 티켓의 '결과'·'확인 방법' 칸 (completion_five.extract_five 로 뽑는다)
  - 숫자+단위(건·개·명·%·원·초·분·회·배·MB·줄 ...)가 있는데
    [실측] 또는 [추정] 이름표가 없으면 '이름표 없음'
  - [실측]인데 경로·명령·화면 자리가 없으면 '근거 자리 없음'

이 검사는 아직 완료 게이트에 물려 있지 않다(잠금 파일 completion_five.py 안에 들어가야 함).
지금은 사람이·자동 검사 회차가 이 스크립트를 직접 부른다.
"""
import argparse
import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

SCRIPTS = Path("/home/fred9303/.hermes/scripts")
QUEUE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
KST = timezone(timedelta(hours=9))

sys.path.insert(0, str(SCRIPTS))
try:
    import completion_five as cf  # 완료 검사의 이름표 규칙을 그대로 쓴다(복사하지 않는다)

    extract_five = cf.extract_five
    PATH_RE = getattr(cf, "_PATH_RE", None)
except Exception as e:  # pragma: no cover - completion_five 가 없거나 깨졌을 때
    print("[경고] completion_five.py 를 못 읽어 간단한 방식으로 검사합니다: %s" % str(e)[:120])
    extract_five = None
    PATH_RE = None

if PATH_RE is None:
    PATH_RE = re.compile(
        r"(/(?:home|mnt|tmp|opt|var|srv)/\S+|https?://\S+|[\w가-힣.\-]+\.(?:md|py|js|html|css|json|txt|pdf|sh|csv|png|jpg)\b)"
    )

LABEL_RE = re.compile(r"[\[\(【]\s*(실측|추정)\s*[\]\)】]")
# '실측'의 근거 자리: 경로·파일 이름뿐 아니라 실제로 친 명령도 근거다(예: `ls 보류/`).
COMMAND_RE = re.compile(
    r"\b(?:ls|grep|wc|cat|tail|head|du|df|ps|find|systemctl|journalctl|curl|wget|"
    r"python3?|pip3?|sqlite3|git|docker|awk|sed|sort|jq|node|npm)\b\s+\S"
)
NUM_RE = re.compile(
    r"\d[\d,\.]*\s*(?:%|퍼센트|건|개|명|곳|대|회|번|배|초|분|시간|일|원|줄|자|MB|GB|KB|ms)"
)
FALLBACK_LABEL_RE = re.compile(
    r"^\s*[-*]?\s*(?:.*?)\b(결과|확인\s*방법)\s*[:：]\s*(.+)$", re.M
)
CHECK_FIELDS = ("결과", "확인 방법")
# 한 칸 안에서 '·' 로 이어 적은 경우가 흔하다. 이름표는 뒤 조각까지 이어 받는다.
SEG_SEP = re.compile(r"\s*[·|]\s*|\s*;\s*")

# 261217-92: 2단계 검증 · 주장-근거 원장 감사 + 릴리스/변경 기록 통합 양식 검사(261217-85)
SOURCE_BADGE_RE = re.compile(r"[\[\(【]\s*(원본확인|요약만|제목만|실측|추정|미확인|증거없음)\s*[\]\)】]")
UNVERIFIED_RE = re.compile(r"(?:\[\s*(?:미확인|증거없음)\s*\]|\b미확인\b|확인\s*안\s*됨|증거\s*없음)")
LOC_REF_RE = re.compile(r"(?:#L\d+(?:-L?\d+)?|\b\d+(?:~\d+)?\s*(?:행|줄|쪽|페이지)\b|\b\d{1,2}:\d{2}\b)")
CLAIM_LINE_RE = re.compile(r"^\s*(?:[-*•]|\d+\s*[.)])\s+(.+)$")
RELEASE_FIELDS = (
    ("버전", ("버전", "날짜/버전", "릴리스", "티켓")),
    ("고친 원인", ("고친 원인", "원인")),
    ("검증 숫자", ("검증 숫자", "검증", "확인 숫자")),
    ("아직 안 된 것", ("아직 안 된 것", "남은 것", "미완료", "미확인")),
)
RELEASE_LABEL_RES = [
    (canon, re.compile(r"^\s*(?:[-*•]\s*)?(?:\*\*|__)?(?:" + "|".join(re.escape(a) for a in aliases) + r")(?:\*\*|__)?\s*[:：]\s*(.+?)\s*$"))
    for canon, aliases in RELEASE_FIELDS
]


def now_iso():
    return datetime.now(KST).strftime("%Y-%m-%dT%H:%M:%S+09:00")


def parse_ticket(path):
    """--- 사이 앞머리와 본문을 나눈다(간단판)."""
    text = path.read_text(encoding="utf-8", errors="ignore")
    meta = {}
    body = text
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            head, body = parts[1], parts[2]
            for line in head.splitlines():
                if ":" in line and not line.strip().startswith("#"):
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta, body


def five_of(body, meta):
    """completion_five 가 있으면 그걸로, 없으면 정규식으로 이름표 칸을 뽑는다."""
    if extract_five is not None:
        try:
            return extract_five(body, meta.get("summary", ""))
        except Exception:
            pass
    out = {}
    for m in FALLBACK_LABEL_RE.finditer(body):
        out[re.sub(r"\s+", " ", m.group(1))] = m.group(2).strip()
    return out


def numbers_in(value):
    return [m.group(0).strip() for m in NUM_RE.finditer(value or "")]


def check_one(path, evidence_fallback=""):
    """한 티켓을 검사해 걸린 곳 목록을 돌려준다."""
    meta, body = parse_ticket(path)
    five = five_of(body, meta)
    evidence_hint = (five.get("증거 자리") or evidence_fallback or "")
    problems = []
    for field in CHECK_FIELDS:
        value = (five.get(field) or "").strip()
        if not value:
            continue
        # '결과: [실측] 10건 · 26건' 처럼 이어 적은 칸은 앞의 이름표를 뒤 조각이 물려받는다.
        carried = ""
        for seg in SEG_SEP.split(value):
            seg = (seg or "").strip()
            if not seg:
                continue
            m = LABEL_RE.search(seg)
            if m:
                carried = m.group(1)
            nums = numbers_in(seg)
            if not nums:
                continue
            label = carried
            if not label:
                problems.append(
                    {
                        "id": meta.get("id", path.stem[:14]),
                        "field": field,
                        "kind": "이름표 없음",
                        "numbers": nums[:6],
                        "text": seg[:160],
                    }
                )
                continue
            has_place = (
                PATH_RE.search(seg)
                or PATH_RE.search(value)
                or PATH_RE.search(evidence_hint)
                or COMMAND_RE.search(value)
                or COMMAND_RE.search(seg)
            )
            if label == "실측" and not has_place:
                problems.append(
                    {
                        "id": meta.get("id", path.stem[:14]),
                        "field": field,
                        "kind": "근거 자리 없음",
                        "numbers": nums[:6],
                        "text": seg[:160],
                    }
                )
    return meta, problems


def _extract_evidence_fragments(line):
    """문장에서 원문 조각(경로·명령·URL·위치 딱지·배지)을 뽑는다."""
    frags = []
    for rx in (PATH_RE, COMMAND_RE, LOC_REF_RE):
        for m in rx.finditer(line):
            val = m.group(0).strip()
            if val not in frags:
                frags.append(val)
    return frags


def audit_claims(text):
    """2단계 검증: 주장마다 원문 근거 조각을 대조하고, 근거 없는 주장은 [미확인]으로 강등한다."""
    ledger = []
    in_code = False
    for lineno, raw in enumerate((text or "").splitlines(), start=1):
        s = raw.strip()
        if s.startswith("```"):
            in_code = not in_code
            continue
        if in_code or not s or s.startswith("#") or s.startswith("---"):
            continue
        m = CLAIM_LINE_RE.match(raw)
        claim = m.group(1).strip() if m else ""
        if not claim:
            continue
        badges = [b.strip() for b in SOURCE_BADGE_RE.findall(claim)]
        frags = _extract_evidence_fragments(claim)
        if UNVERIFIED_RE.search(claim) or "미확인" in badges or "증거없음" in badges:
            verdict = "미확인(표시됨)"
            downgraded = claim
        elif "추정" in badges and not frags:
            verdict = "추정"
            downgraded = claim
        elif frags:
            verdict = "근거확인"
            downgraded = claim
        else:
            verdict = "미확인(강등)"
            downgraded = "[미확인] " + claim
        ledger.append({
            "줄": lineno,
            "주장": claim[:180],
            "판정": verdict,
            "배지": badges,
            "근거조각": frags[:5],
            "강등문장": downgraded[:200],
        })
    counts = {
        "총_주장": len(ledger),
        "근거확인": sum(1 for x in ledger if x["판정"] == "근거확인"),
        "추정": sum(1 for x in ledger if x["판정"] == "추정"),
        "미확인_표시됨": sum(1 for x in ledger if x["판정"] == "미확인(표시됨)"),
        "미확인_강등": sum(1 for x in ledger if x["판정"] == "미확인(강등)"),
    }
    return {"요약": counts, "원장": ledger}


def check_release_notes(text):
    """통합 릴리스·변경 기록(버전·고친 원인·검증 숫자·아직 안 된 것) 누락 여부를 검사한다."""
    blocks = re.split(r"(?m)^(?:---|#{2,3}\s+.+)$", text or "")
    entries = []
    for idx, blk in enumerate(blocks, start=1):
        fields = {}
        for line in blk.splitlines():
            for canon, rx in RELEASE_LABEL_RES:
                m = rx.match(line)
                if m and m.group(1).strip():
                    fields[canon] = m.group(1).strip()
                    break
        if not fields:
            continue
        missing = [canon for canon, _ in RELEASE_FIELDS if not fields.get(canon)]
        verify_val = fields.get("검증 숫자", "")
        has_num = bool(re.search(r"\d", verify_val))
        has_testpage = bool(re.search(r"(?:시험\s*페이지|staging|test|시뮬레이션|통과|PASS)", verify_val, re.I))
        if verify_val and not has_num:
            missing.append("검증 숫자(숫자 없음)")
        entries.append({
            "항목": idx,
            "버전": fields.get("버전", ""),
            "채워진_칸": len(RELEASE_FIELDS) - len([m for m in missing if "(" not in m]),
            "빠진_칸": missing,
            "시험페이지_숫자": has_num and has_testpage,
            "통과": len(missing) == 0,
        })
    return {
        "검사_건수": len(entries),
        "통과_건수": sum(1 for e in entries if e["통과"]),
        "항목": entries,
    }


def main():
    ap = argparse.ArgumentParser(description="완료 기록 숫자의 [실측]/[추정] 이름표 및 2단계 주장-근거·릴리스 양식 검사")
    ap.add_argument("--dir", default=str(QUEUE / "완료"), help="검사할 폴더 (기본: 백로그_큐/완료)")
    ap.add_argument("--days", type=float, default=1.0, help="최근 며칠치 (기본 1)")
    ap.add_argument("--limit", type=int, default=500, help="최대 검사 티켓 수 (기본 500)")
    ap.add_argument("--audit-file", default="", help="답변/보고서 파일의 주장-근거 원장 2단계 검증")
    ap.add_argument("--release-check", default="", help="릴리스·변경 기록 통합 양식(4칸) 검사")
    ap.add_argument("--strict", action="store_true", help="걸린 게 있으면 종료코드 1")
    ap.add_argument("--json", action="store_true", help="JSON 으로 출력")
    a = ap.parse_args()

    if a.audit_file:
        p = Path(a.audit_file)
        if not p.is_file():
            print("[오류] 파일이 없습니다: %s" % p)
            return 2
        res = audit_claims(p.read_text(encoding="utf-8", errors="ignore"))
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
        else:
            s = res["요약"]
            print("주장-근거 원장 감사 (%s): 총 %d건 · 근거확인 %d · 추정 %d · 미확인(표시) %d · 미확인(강등) %d"
                  % (p.name, s["총_주장"], s["근거확인"], s["추정"], s["미확인_표시됨"], s["미확인_강등"]))
            for row in res["원장"]:
                if row["판정"] == "미확인(강등)":
                    print(" - [%d줄] 근거 없음 → %s" % (row["줄"], row["강등문장"]))
        return 1 if (a.strict and res["요약"]["미확인_강등"] > 0) else 0

    if a.release_check:
        p = Path(a.release_check)
        if not p.is_file():
            print("[오류] 파일이 없습니다: %s" % p)
            return 2
        res = check_release_notes(p.read_text(encoding="utf-8", errors="ignore"))
        if a.json:
            print(json.dumps(res, ensure_ascii=False, indent=1))
        else:
            print("릴리스/변경 기록 검사 (%s): %d/%d건 통과"
                  % (p.name, res["통과_건수"], res["검사_건수"]))
            for e in res["항목"]:
                if not e["통과"]:
                    print(" - [%s] 빠진 칸: %s" % (e["버전"] or e["항목"], ", ".join(e["빠진_칸"])))
        failed = res["검사_건수"] == 0 or res["통과_건수"] < res["검사_건수"]
        return 1 if (a.strict and failed) else 0

    folder = Path(a.dir)
    if not folder.exists():
        print("[오류] 폴더가 없습니다: %s" % folder)
        return 2

    cutoff = datetime.now().timestamp() - a.days * 86400
    files = [
        p
        for p in folder.glob("*.md")
        if ".bak" not in p.name and p.stat().st_mtime >= cutoff
    ]
    files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
    files = files[: a.limit]

    checked = 0
    all_problems = []
    for p in files:
        try:
            meta, problems = check_one(p)
        except Exception as e:
            print("[건너뜀] %s (%s)" % (p.name, type(e).__name__))
            continue
        checked += 1
        all_problems.extend(problems)

    result = {
        "시각": now_iso(),
        "폴더": str(folder),
        "기간": "%g일" % a.days,
        "검사한_완료_기록": checked,
        "걸린_곳": len(all_problems),
        "통과": checked - len({x["id"] for x in all_problems}),
        "문제": all_problems,
    }

    if a.json:
        print(json.dumps(result, ensure_ascii=False, indent=1))
    else:
        print("검사한 완료 기록: %d건 (최근 %g일, %s)" % (checked, a.days, folder.name))
        if not all_problems:
            print("숫자에 이름표 없는 곳: 없음")
        else:
            by_id = {}
            for x in all_problems:
                by_id.setdefault(x["id"], []).append(x)
            print("이름표가 빠진 곳: %d건의 기록 · %d곳" % (len(by_id), len(all_problems)))
            for tid, items in by_id.items():
                for x in items:
                    print(
                        " - [%s] %s · %s · 숫자 %s\n   \"%s\""
                        % (tid, x["field"], x["kind"], ", ".join(x["numbers"]), x["text"])
                    )
        print("\n규칙: 숫자 앞에 [실측] 또는 [추정]. [실측]은 옆에 명령·파일 자리를 함께 적습니다.")
        print("(이 검사는 아직 완료 게이트에 물려 있지 않습니다. 지금은 직접 부르거나 검사 회차가 부릅니다.)")

    if a.strict and all_problems:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
