#!/usr/bin/env python3
"""insurance_claim_ledger.py — 병원·약국 결제 → 실손 청구 후보 장부 (0원·발송 없음).

261219-485 항목 9. 메일함/영수증 OCR 텍스트에서 '병원·의원·약국·치과·한의원' 결제를 찾아
청구 후보 장부(JSON)에 적재한다. 청구·발송은 하지 않고 후보만 쌓는다.

  python3 insurance_claim_ledger.py --scan-dir ~/hot_cache/invest_ocr_out --dry
  python3 insurance_claim_ledger.py --ingest receipt.json          # receipt_scan.py 결과 1건
  python3 insurance_claim_ledger.py --list                          # 장부 요약

장부: ~/.hermes/data/insurance_claim_ledger.json (후보) / 대시보드 data 사본.
"""
import argparse
import glob
import json
import os
import re
from datetime import datetime, timezone, timedelta

HOME = os.path.expanduser("~")
DATA = HOME + "/.hermes/data"
DASH = HOME + "/.hermes/services/runtime/dashboard"
LEDGER = DATA + "/insurance_claim_ledger.json"
MIRROR = DASH + "/data/insurance_claim_ledger.json"
KST = timezone(timedelta(hours=9))

MED = re.compile(r"(병원|의원|약국|치과|한의원|보건소|의료원|클리닉)")
AMT = re.compile(r"([0-9]{1,3}(?:,[0-9]{3})+|[0-9]{4,7})\s*원")
DATE = re.compile(r"(20\d{2})[.\-/년]\s?(\d{1,2})[.\-/월]\s?(\d{1,2})")


def load(p, default):
    try:
        return json.load(open(p, encoding="utf-8"))
    except Exception:
        return default


def parse_text(text, src=""):
    if not MED.search(text):
        return []
    amounts = [int(a.replace(",", "")) for a in AMT.findall(text)]
    amounts = [a for a in amounts if 1000 <= a <= 5000000]
    if not amounts:
        return []
    dm = DATE.search(text)
    when = "%s-%02d-%02d" % (dm.group(1), int(dm.group(2)), int(dm.group(3))) if dm else ""
    name = MED.search(text)
    line = ""
    for l in text.splitlines():
        if MED.search(l):
            line = l.strip()[:80]
            break
    return [{
        "date": when,
        "merchant": line,
        "amount": max(amounts),
        "kind": name.group(1),
        "source": src,
        "status": "후보",
        "needs": "진료비 세부내역서·영수증(청구 시 제출)",
    }]


def add(entries, ledger):
    seen = {(e.get("source"), e.get("amount"), e.get("date")) for e in ledger.get("items", [])}
    added = 0
    for e in entries:
        key = (e.get("source"), e.get("amount"), e.get("date"))
        if key in seen:
            continue
        seen.add(key)
        ledger.setdefault("items", []).append(e)
        added += 1
    return added


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--scan-dir", default="")
    ap.add_argument("--ingest", default="")
    ap.add_argument("--dry", action="store_true")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    led = load(LEDGER, {"items": []})

    if a.list:
        items = led.get("items") or []
        total = sum(i.get("amount") or 0 for i in items)
        print("실손 후보 %d건 · 합계 %s원" % (len(items), format(total, ",")))
        for i in items[-8:]:
            print("- %s %s %s원 (%s)" % (i.get("date") or "?", i.get("merchant") or "",
                                         format(i.get("amount") or 0, ","), i.get("status")))
        return 0

    found = []
    if a.ingest:
        d = load(a.ingest, {})
        txt = json.dumps(d, ensure_ascii=False) if isinstance(d, (dict, list)) else str(d)
        found += parse_text(txt, a.ingest)
    if a.scan_dir:
        for f in glob.glob(os.path.join(a.scan_dir, "*.txt")):
            try:
                t = open(f, "rb").read().decode("utf-8", "replace")
            except OSError:
                continue
            found += parse_text(t, os.path.basename(f))

    added = 0 if a.dry else add(found, led)
    led["updated_at"] = datetime.now(KST).isoformat(timespec="seconds")
    led["count"] = len(led.get("items") or [])
    if not a.dry:
        try:
            os.makedirs(os.path.dirname(MIRROR), exist_ok=True)
            for p in (LEDGER, MIRROR):
                json.dump(led, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
        except OSError as e:
            print("저장 실패:", e)
    print("%s 후보 %d건 인식 · 새로 적재 %d건 · 장부 총 %d건"
          % ("[dry]" if a.dry else "[적재]", len(found), added, len(led.get("items") or [])))
    for e in found[:5]:
        print("- %s %s %s원" % (e["date"] or "?", e["merchant"][:40], format(e["amount"], ",")))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
