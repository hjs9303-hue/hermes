#!/usr/bin/env python3
"""261221-STUDY-OVL-V2 (구 JINRI-OVL1): 기계의 진리 사이드카 오버레이 생성 (0토큰).

원본 study_question_bank.json 은 읽기만 한다(1바이트도 수정 금지).
출력 data/study_jinri_overlay.json 은 /tmp 스테이징 후 원자적 교체.
투자앱(invest.html, routes/investment.py) 무수정.
"""
import collections
import hashlib
import json
import os
import pathlib
import re
import sys
import tempfile

HOME = pathlib.Path.home()
DASH = HOME / ".hermes/services/runtime/dashboard"
DATA = DASH / "data"
BANK = DATA / "study_question_bank.json"
CONCEPTS = DATA / "study_jinri_concepts.json"
OUT = DATA / "study_jinri_overlay.json"


def q_display(q):
    """OCR 공백 후보 정제: 연속 공백·조사 앞 공백만 보수적으로 다듬는다."""
    s = re.sub(r"[ \t]+", " ", str(q or "")).strip()
    s = re.sub(r" ([은는이가을를에의와과도]) ", r"\1 ", s)
    return s


def main():
    dry_run = "--dry-run" in sys.argv[1:]  # 261221-STUDY-OVL-V2: dry-run은 쓰지 않는다
    load1 = os.getloadavg()[0]
    if load1 > 10.0 and os.environ.get("STUDY_QUALITY_FORCE") != "1":
        print(f"load1={load1:.2f} > 10.0 — 중단 (STUDY_QUALITY_FORCE=1 로 강행 가능)")
        return 3
    bank_bytes = BANK.read_bytes()
    bank_sha_before = hashlib.sha256(bank_bytes).hexdigest()
    items = json.loads(bank_bytes.decode("utf-8"))["items"]

    sys.path.insert(0, str(DASH))
    import study_integrity_gate as sg

    blocked = {b["id"]: b["reason"] for b in sg.audit_question_bank(items)["blocked"]}

    concepts = []
    if CONCEPTS.exists():
        concepts = json.loads(CONCEPTS.read_text(encoding="utf-8")).get("concepts") or []
    cats = {c.get("category") for c in concepts}
    tokens = set()
    for c in concepts:
        for w in re.split(r"[^가-힣A-Za-z0-9]+", str(c.get("title") or "")):
            if len(w) >= 3:
                tokens.add(w)

    overlay = {}
    seen_stem = set()
    reasons = collections.Counter()
    for x in items:
        q = str(x.get("q") or "")
        ex = str(x.get("explain") or "")
        src = str(x.get("source") or "") + str(x.get("book") or "")
        reason = ""
        if x.get("id") in blocked:
            reason = "gate:" + blocked[x["id"]]
        elif q.count("<보기>") >= 2 or len(q) >= 500 or re.search(r"정답은|해설\s*[:：]", q):
            reason = "hard_contamination"
        elif len(ex.strip()) < 10:
            reason = "empty_explain"
        elif re.search(r"그림|도표", q) and not x.get("figure_ref"):
            reason = "no_figure"
        else:
            k = re.sub(r"\s+", "", q)
            if k in seen_stem:
                reason = "duplicate_stem"
            else:
                seen_stem.add(k)
        # tier 점수 (0토큰 규칙)
        score = 0
        if re.search(r"기출|서교공|부교공|서울교통|20\d\d", src):
            score += 3
        if x.get("subject") in cats:
            score += 2
        if any(t in q for t in tokens):
            score += 1
        if len(q) <= 160:
            score += 1
        if "FINAL" in src or len(q) > 180 or len(ex) > 900:
            score -= 2
        tier = 1 if score >= 4 else (2 if score >= 2 else 3)
        disp = q_display(q)
        broken = disp.count("(") != disp.count(")") or disp.count("[") != disp.count("]")
        active = not reason and not broken
        if broken and not reason:
            reason = "q_display_broken"
        reasons[reason or "active"] += 1
        # 261221-STUDY-OVL-V2 상태 3분류 + 610제·기본서 bridge 태깅
        if active: status = "ACTIVE_CLEAN"
        elif reason in ("empty_explain", "no_figure", "q_display_broken"): status = "AUTO_FIX_RECOVERABLE"
        else: status = "HARD_QUARANTINE"
        overlay[str(x.get("id"))] = {
            "status": status,
            "bridge_supplement": bool(active and x.get("source_kind") in ("610제", "기본서_확인")),
            "active": bool(active),
            "excluded_reason": reason,
            "tier": tier,
            "score": score,
            "q_display": disp,
            "source_kind": x.get("source_kind") or "",
        }

    # 261221-STUDY-FIG1: no_figure 도식 매칭(diagram_id) 재적용 — STUDY_FIG_MATCH_V1=0 이면 OFF
    if os.environ.get("STUDY_FIG_MATCH_V1", "1") != "0":
        try:
            _mf = DATA / "study_figure_match.json"
            _mi = json.loads(_mf.read_text(encoding="utf-8")).get("items", {}) if _mf.is_file() else {}
            _n = 0
            for _qid, _m in _mi.items():
                _o = overlay.get(_qid)
                if isinstance(_o, dict) and _o.get("excluded_reason") == "no_figure" and _m.get("diagram_id"):
                    _o["diagram_id"] = _m["diagram_id"]
                    _o["active"] = True
                    _o["status"] = "ACTIVE_CLEAN"
                    _n += 1
        except Exception:
            _n = 0

    if dry_run:
        act0=[v for v in overlay.values() if v["active"]]
        print(json.dumps({"dry_run":True,"total":len(overlay),"active":len(act0),"status":dict(collections.Counter(v["status"] for v in overlay.values())),"bridge_supplement":sum(1 for v in overlay.values() if v["bridge_supplement"]),"concepts":len(concepts),"flags":{"STUDY_TRUTH_ONLY":os.environ.get("STUDY_TRUTH_ONLY","0"),"STUDY_QUALITY_V1":os.environ.get("STUDY_QUALITY_V1","0"),"STUDY_TIER_V1":os.environ.get("STUDY_TIER_V1","0")},"reasons":dict(reasons),"bank_sha256":bank_sha_before},ensure_ascii=False)); return 0
    fd, tmp = tempfile.mkstemp(prefix="study_jinri_overlay.", dir="/tmp")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(overlay, f, ensure_ascii=False, separators=(",", ":"))
    # /tmp 와 대상이 다른 장치일 수 있어 같은 폴더 임시본을 거쳐 원자적 교체
    fd2, tmp2 = tempfile.mkstemp(prefix=".study_jinri_overlay.", dir=str(DATA))
    with os.fdopen(fd2, "wb") as f2:
        f2.write(pathlib.Path(tmp).read_bytes())
    os.replace(tmp2, OUT)
    os.unlink(tmp)

    bank_sha_after = hashlib.sha256(BANK.read_bytes()).hexdigest()
    assert bank_sha_before == bank_sha_after, "원본 문제은행이 바뀌었습니다"
    act = [v for v in overlay.values() if v["active"]]
    jinri_act = [v for v in act if v["source_kind"] == "기계의진리"]
    print(json.dumps({
        "total": len(overlay),
        "active": len(act),
        "jinri_active": len(jinri_act),
        "tier_active": dict(collections.Counter(v["tier"] for v in act)),
        "tier_jinri_active": dict(collections.Counter(v["tier"] for v in jinri_act)),
        "reasons": dict(reasons),
        "bank_sha256": bank_sha_after,
        "load1": round(load1, 2),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
