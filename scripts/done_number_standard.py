#!/usr/bin/env python3
"""done_number_standard.py — 완료 증거 숫자 표준 (261217-131)

완료 기록에 숫자·파일 크기·전후 비교가 있는지 검사한다.
  * 시스템 줄(queue_board·supervisor 자동 기록: 시각·티켓번호)은 숫자로 치지 않는다.
    (이걸 세면 모든 티켓이 100% 통과해서 표준이 무의미해진다 — 2026-12-17 실측)
  * 워커가 쓴 줄에 '단위 붙은 숫자'(건/개/회/바이트/KB/MB/%/줄/초/분) 또는
    '전후 비교'(숫자 → 숫자)가 하나 이상 있어야 통과.

쓰는 법:
  python3 done_number_standard.py check <티켓.md>     # 한 건 판정
  python3 done_number_standard.py audit [일수]        # 완료 폴더 포함률 집계
  python3 done_number_standard.py meta4 <티켓.md>     # 4칸 관문 단독 판정
  python3 done_number_standard.py precheck <티켓.md>  # 보고 전 4칸+3단계 자동 점검
  python3 done_number_standard.py selftest            # 모의 반례 8건 자가점검

환경 변수:
  META4_GATE_V1=0  (기본 끄기: 기존 숫자 표준만 강제, 4칸은 자연·관찰 기록만 유지;
                    =1 시 check() 및 pre_report_check()에서 4칸 미달이면 실제 강제 차단,
                    =0 설정으로 즉시 1초 롤백)
"""
import glob
import os
import re
import sys
from datetime import datetime

ROOT = "/home/fred9303/.hermes/local_queue/백로그_큐/완료"
SYS_LINE = re.compile(
    r"^\s*-\s*\d{4}-\d{2}-\d{2}T[\d:+.Z-]+\s+"
    r"(?:queue_board|factory_supervisor|supervisor|hermes_[0-9a-z]+)\s*:")
UNIT = re.compile(r"\d+\s*(바이트|KB|MB|줄|건|개|회|%|퍼센트|초|분)")
BEFORE_AFTER = re.compile(r"\d[^\n]{0,40}(?:→|->|에서|보다)[^\n]{0,25}\d")
DIGIT = re.compile(r"\d")
FIVE = ("결과", "확인 방법", "다시 쓸 것", "증거 자리")

# 261231-713: 보고 전 4칸 자동 점검 관문 (META4_GATE_V1)
EXEC_RESULT_RE = re.compile(
    r"(?:\brc\s*=\s*0\b|returncode\s*=\s*0|exit(?:\s*code)?\s*[:=]\s*0|"
    r"종료\s*코드\s*0|py_compile|pytest|통과|성공|\bPASS\b|"
    r"실행\s*결과\s*[:：]|출력\s*[:：]|\d+/\d+\s*(?:통과|성공)|"
    r"(?:오류|에러|실패)\s*[:=]?\s*0\b|0\s*(?:건|개)\s*(?:오류|에러|실패))",
    re.I,
)
FULL_SCAN_RE = re.compile(
    r"(?:전수\s*조사|전수\s*점검|전수\s*스캔|전체\s*조사|전체\s*스캔|전체\s*탐색|전수\s*확인)"
)
SUBDIR_EVID_RE = re.compile(
    r"(?:하위\s*폴더|하위\s*디렉[터토]리|서브\s*폴더|서브\s*디렉[터토]리|"
    r"recursive\s*=\s*True|\*\*/\*|\brglob\b|\bos\.walk\b|"
    r"하위\s*포함|재귀\s*탐색|전체\s*트리)"
)
DELIVERY_RE = re.compile(
    r"(?:납품|정본\s*수정|정본\s*반영|정본\s*갱신|정본\s*교체|원본\s*반영|최종본\s*반영|드라이브\s*업로드)"
)
RECEIPT_EVID_RE = re.compile(
    r"(?:영수증|드라이브\s*일치|해시\s*일치|sha256|md5|크기\s*일치|"
    r"바이트\s*일치|체크섬|대조\s*완료|일치\s*확인|로컬\s*[=＝]\s*(?:NAS|드라이브))",
    re.I,
)
UNVERIFIED_RE = re.compile(
    r"(?:미확인|누락\s*범위|누락\s*[:：]|미검증|제외\s*범위|확인\s*안\s*됨|별도\s*확인|범위\s*외|한계\s*[:：])"
)


def meta4_enabled():
    return os.environ.get("META4_GATE_V1", "0").strip().lower() in ("1", "true", "on", "yes")


def judge_meta4(text):
    """보고 전 4칸 자동 점검: 실행결과 · 전수조사 하위폴더 · 납품/정본 영수증 · 미확인 공개."""
    slot1 = bool(EXEC_RESULT_RE.search(text))
    slot2 = (not FULL_SCAN_RE.search(text)) or bool(SUBDIR_EVID_RE.search(text))
    slot3 = (not DELIVERY_RE.search(text)) or bool(RECEIPT_EVID_RE.search(text))
    slot4 = bool(UNVERIFIED_RE.search(text))
    missing = []
    if not slot1:
        missing.append("①실행결과(rc=0등)")
    if not slot2:
        missing.append("②전수조사_하위폴더근거")
    if not slot3:
        missing.append("③납품정본_영수증드라이브일치")
    if not slot4:
        missing.append("④미확인누락_1줄공개")
    return {
        "실행결과": slot1,
        "하위폴더근거": slot2,
        "영수증일치": slot3,
        "미확인공개": slot4,
        "누락칸": missing,
        "통과": len(missing) == 0,
    }


def check_meta4(path):
    body = open(path, encoding="utf-8", errors="ignore").read()
    m4 = judge_meta4(worker_record(body))
    return m4, m4["통과"]


def worker_record(body):
    """'## 진행 기록' 이후에서 시스템 자동 줄을 뺀 워커 기록."""
    idx = body.find("## 진행 기록")
    sec = body[idx:] if idx >= 0 else body[-6000:]
    return "\n".join(ln for ln in sec.splitlines() if not SYS_LINE.match(ln))


def judge(text):
    m4 = judge_meta4(text)
    return {
        "숫자": bool(DIGIT.search(text)),
        "단위숫자": bool(UNIT.search(text)),
        "전후비교": bool(BEFORE_AFTER.search(text)),
        "네줄": all(k in text for k in FIVE),
        "4칸": m4["통과"],
        "4칸누락": m4["누락칸"],
    }


COMPLIANCE_TIERS = ("강제", "자연", "자율")


def judge_compliance_3tier(text, meta4_on=None):
    """3단계 준수(강제·자연·자율) 판정 규칙을 명시적으로 분리한다.
    - 강제: 숫자 표준(단위숫자 또는 전후비교) + (META4_GATE_V1=1일 때 4칸 관문 통과). 미달 시 차단.
    - 자연: 4칸 관문 자체 충족 및 네 줄 구조 준수(META4_GATE_V1=0일 때는 관찰·경고만).
    - 자율: 단위숫자+전후비교 동시 충족 등 권장 품질 지표(차단 영향 0).
    """
    m4_active = meta4_enabled() if meta4_on is None else bool(meta4_on)
    flags = judge(text)
    num_ok = flags["단위숫자"] or flags["전후비교"]
    m4_ok = bool(flags.get("4칸", False))
    enforced_missing = []
    if not num_ok:
        enforced_missing.append("숫자표준(단위숫자|전후비교)")
    if m4_active and not m4_ok:
        enforced_missing.extend(flags.get("4칸누락") or ["4칸미달"])
    natural_missing = []
    if not m4_ok:
        natural_missing.extend(flags.get("4칸누락") or ["4칸미달"])
    if not flags["네줄"]:
        natural_missing.append("네줄(결과·확인 방법·다시 쓸 것·증거 자리)")
    autonomous_ok = bool(flags["단위숫자"] and flags["전후비교"])
    return {
        "강제": {"통과": len(enforced_missing) == 0, "차단": len(enforced_missing) > 0, "누락": enforced_missing},
        "자연": {"통과": len(natural_missing) == 0, "차단": False, "누락": natural_missing},
        "자율": {"통과": autonomous_ok, "차단": False, "권장": [] if autonomous_ok else ["단위숫자+전후비교 병기"]},
        "meta4_enabled": m4_active,
    }


def pre_report_check(text, meta4_on=None):
    """보고 전 자동 점검: 4칸 관문(meta4)과 3단계 준수를 연결한다."""
    m4_active = meta4_enabled() if meta4_on is None else bool(meta4_on)
    flags = judge(text)
    tiers = judge_compliance_3tier(text, meta4_on=m4_active)
    passed = tiers["강제"]["통과"]
    return {
        "passed": passed,
        "blocked": not passed,
        "meta4_enabled": m4_active,
        "flags": flags,
        "3단계준수": tiers,
    }


def ok(flags):
    num_ok = flags["단위숫자"] or flags["전후비교"]
    if meta4_enabled():
        return num_ok and bool(flags.get("4칸", False))
    return num_ok


def measure_completion(ticket_id, trace_id, receipt_path, remaining, *, live=False):
    """Read-only evidence for discovery. Never changes the ordinary completion verdict."""
    import hashlib, json
    from pathlib import Path
    from outcome_why_and_examples import verify_outcome
    from validation.in_toto_receipt_audit import verify_chain_digest
    result = dict(ticket_id=ticket_id, trace_id=trace_id, remaining=remaining, verified=False)
    path = Path(receipt_path)
    data = path.read_bytes()
    r = json.loads(data)
    v = r.get("verify") or {}
    version = r.get("artifact_sha256")
    target = r.get("target")
    versions = v.get("target_hashes") or r.get("files_sha256") or {}
    if not isinstance(target,str) or not isinstance(versions,dict):
        return result
    target_version = versions.get(target)
    if not target_version and target==r.get("artifact_path"):
        target_version=version
    if not re.fullmatch("[0-9a-f]{64}",str(target_version)) or target_version in (
            "0"*64,hashlib.sha256(b"").hexdigest()):
        return result
    if not (live and ticket_id and trace_id and r.get("ticket_id")==ticket_id
            and r.get("ticket", ticket_id)==ticket_id and r.get("run_id")
            and r.get("status")=="READY_TO_CLOSE" and r.get("stage")=="verify"
            and v.get("mode")=="ENFORCE" and v.get("ok") is True
            and all(type(n) is int and n==0 for n in (r.get("rc"),v.get("rc")))
            and re.fullmatch("[a-f0-9]{64}",str(version)) and version!="0"*64
            and version!=hashlib.sha256(b"").hexdigest()
            and not any(r.get(k) or v.get(k) for k in ("mock","dry_run","shadow"))
            and r.get("trace_id",trace_id)==trace_id and r.get("causal_id",trace_id)==trace_id
            and r.get("chain_digest") and r.get("target")
            and verify_chain_digest(r).get("ok") is True):
        return result
    checks = [{"type":"key_exists","path":str(path),"key":k,"expect":x}
              for k,x in (("ticket_id",ticket_id),("artifact_sha256",version),
                          ("chain_digest",r["chain_digest"]),("verify.ok",True))]
    proof = verify_outcome(dict(rc=r["rc"], checks=checks, trace_id=trace_id, label=trace_id))
    if proof.get("verdict")=="OUTCOME_OK" and data==path.read_bytes():
        result.update(target=target,version=target_version,artifact_sha256=version,run_id=r["run_id"],digest=r["chain_digest"],
                      rc=0,verified=type(remaining) is int and remaining==0)
    return result


def check(path):
    body = open(path, encoding="utf-8", errors="ignore").read()
    flags = judge(worker_record(body))
    return flags, ok(flags)


def audit(days=2.0, limit=600):
    cut = datetime.now().timestamp() - days * 86400
    rows = []
    for p in glob.glob(os.path.join(ROOT, "**", "*.md"), recursive=True):
        if ".bak" in os.path.basename(p):
            continue
        try:
            st = os.stat(p)
        except OSError:
            continue
        if st.st_mtime >= cut:
            rows.append((st.st_mtime, p))
    rows.sort(reverse=True)
    tot = passed = five = 0
    fails = []
    for _, p in rows[:limit]:
        try:
            flags, good = check(p)
        except OSError:
            continue
        tot += 1
        passed += good
        five += flags["네줄"]
        if not good:
            fails.append(os.path.basename(p))
    pct = lambda n: (100.0 * n / tot) if tot else 0.0
    print("표본 %d건 (최근 %.1f일 완료, 시스템 줄 제외)" % (tot, days))
    print("숫자 표준 통과: %d건 (%.1f%%)" % (passed, pct(passed)))
    print("네 줄(결과·확인 방법·다시 쓸 것·증거 자리) 모두: %d건 (%.1f%%)" % (five, pct(five)))
    print("미달 %d건" % len(fails))
    for f in fails[:10]:
        print("  -", f)
    return tot, passed


def selftest_meta4():
    """모의 반례 8건(통과 4 · 차단 4) 자가점검."""
    cases = [
        ("통과1_일반수정", True, "파일 2개 수정 완료, py_compile rc=0 (3644 -> 4812바이트). 미확인: run_all_gates.py 연동 별도 확인."),
        ("통과2_전수조사", True, "전수조사 완료: os.walk로 하위 폴더 포함 42건 점검, 42/42 통과(rc=0). 미확인: 숨김 폴더 제외."),
        ("통과3_납품정본", True, "정본 수정 및 납품 1건 반영(1200바이트), 영수증·드라이브 일치 확인(sha256 동일), rc=0. 누락: 없음."),
        ("통과4_복합전체", True, "전수 점검(recursive=True 하위 폴더 포함 15건) 후 정본 반영, 영수증 해시 일치, exit=0. 미확인: 야간 배치."),
        ("차단1_실행결과누락", False, "파일 2개 수정 완료(3644 -> 4812바이트). 미확인: run_all_gates.py 연동."),
        ("차단2_하위폴더누락", False, "전수조사 42건 완료, rc=0. 미확인: 없음."),
        ("차단3_영수증일치누락", False, "정본 수정 및 납품 1건 반영, rc=0. 미확인: 없음."),
        ("차단4_미확인공개누락", False, "전수조사(하위 폴더 포함 10건) 후 정본 반영, 영수증 일치 확인, rc=0."),
    ]
    passed = 0
    for name, expected, sample in cases:
        m4 = judge_meta4(sample)
        actual = m4["통과"]
        matched = (actual == expected)
        passed += int(matched)
        print(f"{'OK' if matched else 'FAIL'} {name}: expected={expected} actual={actual} missing={m4['누락칸']}")
    print(f"자가점검 결과: {passed}/{len(cases)} 통과")
    return passed, len(cases)


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        sys.exit(0)
    cmd = sys.argv[1]
    if cmd == "check":
        for path in sys.argv[2:]:
            flags, good = check(path)
            print(("통과 " if good else "미달 ") + os.path.basename(path), flags)
    elif cmd == "meta4":
        for path in sys.argv[2:]:
            m4, good = check_meta4(path)
            print(("통과 " if good else "차단 ") + os.path.basename(path), m4)
    elif cmd == "precheck":
        any_blocked = False
        for path in sys.argv[2:]:
            body = open(path, encoding="utf-8", errors="ignore").read()
            res = pre_report_check(worker_record(body))
            if res["blocked"]:
                any_blocked = True
            print(("통과 " if res["passed"] else "차단 ") + os.path.basename(path), res["3단계준수"])
        sys.exit(1 if any_blocked else 0)
    elif cmd == "selftest":
        passed, total = selftest_meta4()
        sys.exit(0 if passed == total else 1)
    elif cmd == "audit":
        days = float(sys.argv[2]) if len(sys.argv) > 2 else 2.0
        audit(days)
    else:
        print(__doc__)
