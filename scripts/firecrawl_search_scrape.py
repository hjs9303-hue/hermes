#!/usr/bin/env python3
"""
Firecrawl-style search + scrape integration (standalone).

Dependencies:
    pip install requests beautifulsoup4 readability-lxml

Usage:
    python firecrawl_search_scrape.py "검색어" [--limit 5] [--max-chars 3000]
"""

import argparse
import os
import re
import sys
from html import escape as html_escape
from urllib.parse import unquote, urlparse, urlunparse

import requests
from bs4 import BeautifulSoup
from readability import Document

try:
    import trafilatura  # 본문 추출 보조(없어도 동작)
except Exception:
    trafilatura = None


def _ensure_trafilatura():
    """시스템 파이썬으로 돌 때 venv 의 trafilatura 를 찾아 쓴다."""
    global trafilatura
    if trafilatura is not None:
        return
    import glob, sys as _sys
    for p in sorted(glob.glob(str(__import__("pathlib").Path.home() /
                                   ".hermes/venv/lib/python*/site-packages")), reverse=True):
        if p not in _sys.path:
            _sys.path.append(p)
    try:
        import trafilatura as _t
        trafilatura = _t
    except Exception:
        trafilatura = None


def _resolve_ddg_url(url: str) -> str:
    if not url or url.startswith("http://") or url.startswith("https://"):
        return url
    if url.startswith("//"):
        url = "https:" + url
    m = re.search(r'[?&]uddg=([^&]+)', url)
    if m:
        url = unquote(m.group(1))
    parsed = urlparse(url)
    if not parsed.scheme:
        parsed = parsed._replace(scheme='https')
    return urlunparse(parsed)


def ddg_search(query: str, limit: int = 5):
    """DuckDuckGo lightweight HTML search."""
    headers = {"User-Agent": "Mozilla/5.0 (compatible; firecrawl-style/1.0)"}
    resp = requests.get(
        "https://html.duckduckgo.com/html/",
        params={"q": query, "b": ""},
        headers=headers,
        timeout=15,
    )
    resp.raise_for_status()
    soup = BeautifulSoup(resp.text, "html.parser")
    results = []
    for link in soup.select(".result")[:limit]:
        a = link.select_one(".result__title a")
        snippet = link.select_one(".result__snippet") or link.select_one(".result__extracted")
        if a:
            url = _resolve_ddg_url(a.get("href", ""))
            title = a.get_text(" ", strip=True)
            desc = snippet.get_text(" ", strip=True) if snippet else ""
            results.append({"url": url, "title": title, "description": desc})
    return results


def _body_score(text: str) -> float:
    """본문다운 정도: 문장 수 + 길이 - 흔한 잡동사니 감점."""
    if not text:
        return -1.0
    junk = ("전체 내용을 이해하기 위해서는", "무단전재", "재배포 금지", "저작권자",
            "로그인", "회원가입", "관련기사", "댓글", "구독", "카카오톡", "페이스북",
            "기사제보", "전체메뉴", "바로가기", "Advertisement", "Privacy Policy",
            "Terms of", "Subscribe",
            # 기사 화면의 반응 버튼·이미지 캡션 잔재 (2026-12-17 실측에서 잡힘)
            "좋아요", "슬퍼요", "화나요", "후속요청", "이미지 확대", "제보는")
    sents = len(re.findall(r"[^\n]{40,}?(?:다\.|요\.|음\.|함\.|니다\.|\.|。)", text))
    paras = len([p for p in re.split(r"\n+", text) if len(p.strip()) >= 30])
    pen = sum(1 for k in junk if k in text)
    return sents * 2 + paras + min(len(text), 8000) / 1000.0 - pen * 3


def _via_readability(html: str) -> str:
    try:
        body = BeautifulSoup(Document(html).summary(), "html.parser").get_text("\n", strip=True)
        return re.sub(r"\n{3,}", "\n\n", body).strip()
    except Exception:
        return ""


def _via_trafilatura(html: str, url: str) -> str:
    if trafilatura is None:
        return ""
    try:
        t = trafilatura.extract(html, url=url, include_comments=False,
                                include_tables=True, favor_precision=True) or ""
        return re.sub(r"\n{3,}", "\n\n", t).strip()
    except Exception:
        return ""


def extract_body(html: str, url: str = "") -> str:
    """readability 와 trafilatura 둘 다 돌려 본문다운 쪽을 쓴다.

    2026-12-17 실측: 연합뉴스 같은 국내 기사는 readability 가, BBC·문서 페이지는
    trafilatura 가 훨씬 길고 깨끗한 본문을 냈다(766→7127자, 3809→25046자).
    한쪽으로 통일하면 반대쪽에서 손해라서 점수 비교로 고른다.
    """
    a = _via_readability(html)
    b = _via_trafilatura(html, url)
    # 점수 차가 작으면 기존 방식(readability)을 유지한다 — 잡음으로 판이 뒤집히지 않게.
    best = b if _body_score(b) > _body_score(a) + 1.0 else a
    if best.strip():
        return best
    # 둘 다 비면(스크립트로만 그려지는 페이지 등) 페이지 전체 텍스트라도 남긴다.
    try:
        soup = BeautifulSoup(html, "html.parser")
        for tag in soup(["script", "style", "noscript"]):
            tag.decompose()
        return re.sub(r"\n{3,}", "\n\n", soup.get_text("\n", strip=True)).strip()
    except Exception:
        return ""


def scrape_page(url: str, max_chars: int = 3000) -> str:
    """Extract clean readable text from a URL."""
    headers = {"User-Agent": "Mozilla/5.0 (compatible; firecrawl-style/1.0)"}
    try:
        resp = requests.get(url, headers=headers, timeout=15)
        resp.raise_for_status()
    except Exception as e:
        return f"[scrape failed: {e}]"
    text = extract_body(resp.text, url)
    if not text:
        return "[scrape failed: 본문을 찾지 못함]"
    return text[:max_chars]


# ---- 북마크 사본 규칙 (원본이 사라져도 자료가 남게) ----
COPY_ROOT = os.environ.get("HERMES_ARCHIVE_ROOT", "/mnt/nas_10tb/hermes/99_시스템_운영_백업/작업/북마크_사본")


def save_copy(url: str, html: str, text: str, dest_root: str = None) -> str:
    """URL 하나를 HTML 원본 + 본문 텍스트 두 벌로 NAS 에 남긴다.

    같은 URL 을 다시 받으면 기존 폴더를 덮어쓴다(중복 안 쌓임).
    반환: 저장된 폴더 경로. 실패하면 빈 문자열.
    """
    import hashlib, datetime
    from pathlib import Path
    root = Path(dest_root or COPY_ROOT)
    h = hashlib.sha1(url.encode("utf-8")).hexdigest()[:10]
    host = (urlparse(url).netloc or "unknown").replace(":", "_")
    day = datetime.date.today().strftime("%Y%m%d")
    d = root / host / day / h
    try:
        d.mkdir(parents=True, exist_ok=True)
        (d / "source.html").write_text(html, encoding="utf-8")
        (d / "body.txt").write_text(text, encoding="utf-8")
        (d / "meta.txt").write_text(
            "url: %s\nsaved: %s\nchars: %d\n" % (
                url, datetime.datetime.now().isoformat(timespec="seconds"), len(text)),
            encoding="utf-8")
        return str(d)
    except Exception:
        return ""


def main():
    parser = argparse.ArgumentParser(description="Search and scrape in one step")
    parser.add_argument("query", help="Search query")
    parser.add_argument("--limit", type=int, default=5, help="Number of results (default: 5)")
    parser.add_argument("--max-chars", type=int, default=3000, help="Max chars per page (default: 3000)")
    parser.add_argument("--save-copy", action="store_true", help="원본 HTML+본문 사본을 NAS 에 남긴다")
    args = parser.parse_args()
    _ensure_trafilatura()

    print(f"# Search: {args.query}\n")

    try:
        results = ddg_search(args.query, limit=args.limit)
    except Exception as e:
        print(f"검색 실패: {e}")
        return

    if not results:
        print("검색 결과가 없습니다.")
        return

    print(f"--- {len(results)} results ---\n")

    for i, item in enumerate(results, 1):
        url = item.get("url", "")
        title = item.get("title", "No title")
        desc = item.get("description", "")

        print(f"## [{i}] {title}\n")
        print(f"URL: {url}\n")
        print(desc)

        raw = ""
        page = ""
        try:
            resp = requests.get(url, headers={"User-Agent": "Mozilla/5.0 (compatible; firecrawl-style/1.0)"},
                                timeout=15)
            resp.raise_for_status()
            raw = resp.text
            page = extract_body(raw, url)[:args.max_chars]
        except Exception as e:
            page = f"[scrape failed: {e}]"
        if page.startswith("[scrape failed"):
            print(f"\n{page}")
        else:
            print(f"\n### Page Content\n{page}")
        if args.save_copy and raw:
            try:
                saved = save_copy(url, raw, extract_body(raw, url))
                if saved:
                    print(f"\n(사본 저장: {saved})")
            except Exception:
                pass

        print("\n---\n")


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
