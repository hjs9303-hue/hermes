#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261221-THREAD-QA1: 스레드 핵심 3명 공개 요약 단건 대조 (READ_ONLY).

가드레일 (Neon 감사 반영):
- 수동 지정 공개 URL 단건만. 대량 크롤링/WAF 우회(patchright 등) 금지.
- 저작권 원문 저장 금지: 메타(title/description/og:*)와 짧은 요약 대조 결과만 출력.
- 차단(403/429) 시 즉시 중단하고 READ_ONLY 요약만 기록한다.
- 지정 URL/인물이 없으면 네트워크를 건드리지 않고 입력 필요로 종료한다.

쓰기:
  thread_public_check.py --name 홍길동 --url https://example.com/post/1 \
      [--name ... --url ...]  (최대 3쌍)
  thread_public_check.py --self-test   # 합성 HTML로 추출/차단 처리만 검증 (네트워크 0)
"""
from __future__ import annotations

import argparse
import html as _html
import json
import re
import sys
import time
from urllib.parse import urlparse

MAX_PAIRS = 3
BLOCK_STATUSES = (403, 429)
META_LIMIT = 300  # 메타 한 줄 상한 (원문 저장 방지)


def _clean(text, limit=META_LIMIT):
    text = _html.unescape(re.sub(r"\s+", " ", str(text or ""))).strip()
    return text[:limit]


def extract_meta(html_text):
    """HTML 문자열에서 메타만 뽑는다. 본문 원문은 반환하지 않는다."""
    src = str(html_text or "")
    out = {"title": "", "description": "", "og_title": "", "og_description": ""}
    m = re.search(r"<title[^>]*>(.*?)</title>", src, re.I | re.S)
    if m:
        out["title"] = _clean(re.sub(r"<[^>]+>", " ", m.group(1)))
    for tag in re.findall(r"<meta\b[^>]*>", src, re.I):
        name_m = re.search(r'(?:name|property)\s*=\s*["\']([^"\']+)["\']', tag, re.I)
        cont_m = re.search(r'content\s*=\s*["\']([^"\']*)["\']', tag, re.I)
        if not name_m or not cont_m:
            continue
        key = name_m.group(1).strip().lower()
        val = _clean(cont_m.group(1))
        if key == "description" and not out["description"]:
            out["description"] = val
        elif key == "og:title" and not out["og_title"]:
            out["og_title"] = val
        elif key == "og:description" and not out["og_description"]:
            out["og_description"] = val
    return out


def validate_pairs(names, urls):
    """입력 검증. 문제 목록을 돌려준다 (빈 목록이면 통과)."""
    problems = []
    if not names or not urls:
        problems.append("지정 인물(--name)과 공개 URL(--url)이 필요합니다")
        return problems
    if len(names) != len(urls):
        problems.append("--name 과 --url 개수가 같아야 합니다 (%d vs %d)" % (len(names), len(urls)))
    if len(urls) > MAX_PAIRS:
        problems.append("단건 대조만 허용합니다 (최대 %d쌍, 지금 %d쌍)" % (MAX_PAIRS, len(urls)))
    for u in urls:
        p = urlparse(str(u or ""))
        if p.scheme not in ("http", "https") or not p.netloc:
            problems.append("공개 URL 형식이 아닙니다: %s" % str(u)[:80])
    for n in names:
        if not str(n or "").strip():
            problems.append("인물 이름이 비어 있습니다")
    return problems


def fetch_one(url, fetcher=None):
    """공개 URL 1건만 가져온다. 차단이면 즉시 중단 신호를 돌려준다.

    fetcher(url) -> (status, html_text) 를 주입할 수 있다 (합성 시험용).
    기본값은 scrapling Fetcher.get (단건, 우회 옵션 없음).
    """
    if fetcher is not None:
        status, body = fetcher(url)
    else:
        from scrapling.fetchers import Fetcher  # 지연 임포트: 입력 없을 땐 안 건드림

        page = Fetcher.get(url, timeout=15)
        status = int(getattr(page, "status", 0) or 0)
        body = getattr(page, "html_content", "") or ""
        if not isinstance(body, str):
            body = str(body)
    if status in BLOCK_STATUSES:
        return {"ok": False, "blocked": True, "status": status,
                "note": "차단(%d)이라 즉시 중단, READ_ONLY 요약만 기록" % status}
    if status and status >= 400:
        return {"ok": False, "blocked": False, "status": status,
                "note": "HTTP %d 라 메타를 읽지 못했습니다" % status}
    return {"ok": True, "blocked": False, "status": status, "meta": extract_meta(body)}


def run(names, urls, fetcher=None):
    problems = validate_pairs(names, urls)
    if problems:
        return {"ok": False, "mode": "READ_ONLY", "problems": problems, "results": []}
    results = []
    for name, url in zip(names, urls):
        r = fetch_one(url, fetcher=fetcher)
        r = {"name": _clean(name, 80), "url": url, **r}
        results.append(r)
        if r.get("blocked"):
            break  # 차단 시 나머지도 시도하지 않는다
    return {"ok": all(r.get("ok") for r in results), "mode": "READ_ONLY",
            "ts": time.strftime("%Y-%m-%d %H:%M:%S"), "results": results}


def self_test():
    """합성 시험: 네트워크 없이 추출/검증/차단 중단만 확인한다."""
    sample = ("<html><head><title>합성 제목</title>"
              '<meta name="description" content="합성 설명">'
              '<meta property="og:title" content="합성 OG 제목"></head>'
              "<body>원문 본문은 저장하지 않는다</body></html>")
    meta = extract_meta(sample)
    assert meta["title"] == "합성 제목", meta
    assert meta["description"] == "합성 설명", meta
    assert meta["og_title"] == "합성 OG 제목", meta
    assert "원문 본문" not in json.dumps(meta, ensure_ascii=False)
    assert validate_pairs([], []), "빈 입력은 막혀야 한다"
    assert validate_pairs(["a"], ["not-a-url"]), "잘못된 URL은 막혀야 한다"
    assert validate_pairs(["a"] * 4, ["https://e.example/"] * 4), "4쌍은 막혀야 한다"
    calls = []

    def fake_blocked(url):
        calls.append(url)
        return 403, ""

    out = run(["갑", "을"], ["https://e.example/1", "https://e.example/2"],
              fetcher=fake_blocked)
    assert out["results"][0]["blocked"] and len(calls) == 1, out
    out2 = run(["갑"], ["https://e.example/1"], fetcher=lambda u: (200, sample))
    assert out2["ok"] and out2["results"][0]["meta"]["title"] == "합성 제목", out2
    print("self-test ok: meta/validate/block-stop/synthetic-fetch")
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="스레드 공개 요약 단건 대조 (READ_ONLY)")
    ap.add_argument("--name", action="append", default=[], help="핵심 인물 이름 (최대 3)")
    ap.add_argument("--url", action="append", default=[], help="수동 지정 공개 URL (최대 3)")
    ap.add_argument("--self-test", action="store_true", help="합성 시험만 (네트워크 0)")
    a = ap.parse_args(argv)
    if a.self_test:
        return self_test()
    out = run(a.name, a.url)
    print(json.dumps(out, ensure_ascii=False, indent=1))
    return 0 if out["ok"] else 2


if __name__ == "__main__":
    sys.exit(main())
