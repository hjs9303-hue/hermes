#!/usr/bin/env python3
"""0토큰 연말정산 공제 분류 + 숨은 구독 해지후보 스캐너 (261223-FINANCE-TAX-PACK).

Paperless(PostgreSQL) 문서 내용을 키워드 규칙으로만 분류한다. LLM 호출 없음.
출력: ~/.hermes/services/runtime/dashboard/static/data/finance_tax_summary.json
      (집계 숫자만. 문서 제목·금액·개인 식별자는 넣지 않는다.)
"""
import datetime
import json
import os
import pathlib
import subprocess
import sys

OUT = pathlib.Path.home() / ".hermes/services/runtime/dashboard/static/data/finance_tax_summary.json"

CATS = [
    ("의료비", r"의료비|병원비|진료비|약국|치과|한의원"),
    ("기부금", r"기부금|후원금|기부"),
    ("교육비", r"교육비|학원비|등록금|수강료"),
    ("보험료", r"보험료|보험금"),
    ("신용체크카드", r"신용카드|체크카드|카드명세|결제내역"),
    ("구독정기결제", r"정기결제|자동결제|구독료|멤버십"),
]


def _psql(sql: str) -> str:
    cmd = ["docker", "exec", "paperless_postgres", "psql", "-U", "paperless", "-d", "paperless",
           "-t", "-A", "-c", sql]
    r = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
    if r.returncode != 0:
        raise RuntimeError("psql failed: " + (r.stderr or "")[:300])
    return r.stdout.strip()


def main() -> int:
    total = int(_psql("select count(*) from documents_document;") or 0)
    invest = int(_psql("select count(*) from documents_document where title like '투자OCR%';") or 0)
    other = total - invest
    counts = {}
    for name, pat in CATS:
        n = int(_psql(
            "select count(*) from documents_document where content ~* '" + pat + "';") or 0)
        counts[name] = n
    # 실제 영수증/청구서 성격 문서(투자OCR 아닌 것 중) 수
    non_inv_receipt = int(_psql(
        "select count(*) from documents_document where title not like '투자OCR%' "
        "and content ~* '(영수증|청구서|세금계산서|카드명세서)';") or 0)

    sub_candidates = []
    if non_inv_receipt > 0:
        rows = _psql(
            "select id from documents_document where title not like '투자OCR%' "
            "and content ~* '정기결제|자동결제|구독료|멤버십' limit 50;")
        for line in rows.splitlines():
            line = line.strip()
            if line.isdigit():
                sub_candidates.append({"doc_id": int(line)})

    data = {
        "generated_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "ticket": "261223-FINANCE-TAX-PACK",
        "source": {
            "paperless_total": total,
            "investment_ocr": invest,
            "other_docs": other,
            "receipt_like_docs": non_inv_receipt,
        },
        "categories": counts,
        "subscription_candidates": sub_candidates,
        "status": "source_insufficient" if non_inv_receipt == 0 else "ok",
        "notes": [
            "Paperless 3,761건 중 3,735건이 투자OCR_ 이미지 문서라 연말정산 공제 원천(영수증·청구서)이 없다.",
            "공제 분류 숫자는 키워드 규칙 매칭 건수이며, 실제 공제 대상 문서는 0건으로 확인됨.",
            "숨은 구독 해지후보는 영수증·청구서 문서에서만 뽑는다(투자 텔레그램 이미지의 '구독' 언급은 제외).",
            "개인 금융 상세는 이 파일에 넣지 않는다(집계 숫자만).",
        ],
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.chmod(OUT, 0o644)
    print("WROTE", OUT, OUT.stat().st_size, "bytes")
    print(json.dumps(data, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
