"""Dynamic, source-aware research bundle for book learning reports.

Catalogue sources establish edition facts.  Public videos and blogs may enrich
understanding, but are never represented as the book's own text.
"""
from __future__ import annotations

import hashlib
import difflib
import html as html_lib
import json
import multiprocessing
import os
import sys
import re
import subprocess
import time
from time import monotonic
import urllib.request
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urlparse

ROOT = Path("/home/fred9303/.hermes")
CACHE = ROOT / "runtime" / "book_research_cache.json"
PROVIDER_HEALTH = ROOT / "runtime" / "book_provider_health.json"
NAS_BOOKS = ROOT / "nas_learnings" / "study" / "독서리포트"
YOUTUBE_BOOKS = ROOT / "governance" / "knowledge" / "YOUTUBE"
MAX_EXCERPT = 2400
MAX_OFFICIAL_EXCERPT = 20000
MAX_TRANSCRIPT_CONTEXT = 9600
TRANSCRIPT_TIMEOUT_SECONDS = 18


def _provider_state() -> dict:
    try:
        return json.loads(PROVIDER_HEALTH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return {}


def _save_provider_state(state: dict) -> None:
    PROVIDER_HEALTH.parent.mkdir(parents=True, exist_ok=True)
    temporary = PROVIDER_HEALTH.with_suffix(f".{os.getpid()}.tmp")
    temporary.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    temporary.replace(PROVIDER_HEALTH)


def provider_available(name: str) -> bool:
    return float((_provider_state().get(name) or {}).get("retry_after", 0)) <= time.time()


def record_provider_result(name: str, ok: bool, cooldown_seconds: int = 600) -> None:
    state = _provider_state()
    if ok:
        state.pop(name, None)
    else:
        previous = state.get(name) or {}
        failures = int(previous.get("failures", 0)) + 1
        state[name] = {"failures": failures, "retry_after": time.time() + cooldown_seconds}
    _save_provider_state(state)


def _transcript_worker(video_id: str, result_queue) -> None:
    """Child-process boundary for providers that can block inside native I/O."""
    try:
        from scripts.knowledge_base.youtube_textbook_service import fetch_and_save_transcript
        path = fetch_and_save_transcript(video_id)
        result_queue.put(str(path) if path else "")
    except Exception:
        result_queue.put("")


def fetch_transcript_isolated(video_id: str, timeout_seconds: int = TRANSCRIPT_TIMEOUT_SECONDS) -> Path | None:
    """Fetch one transcript without allowing a stuck provider to retain a worker thread."""
    # Spawn avoids inheriting asyncio/network locks from a running bot.  A
    # stdin/REPL invocation has no importable __main__ file, though, and spawn
    # would fail before the provider is called; use fork only for that local
    # diagnostic path so the basic collection flow remains testable.
    main_file = str(getattr(sys.modules.get("__main__"), "__file__", "") or "")
    context = multiprocessing.get_context("spawn" if main_file and Path(main_file).is_file() else "fork")
    result_queue = context.Queue(maxsize=1)
    process = context.Process(target=_transcript_worker, args=(video_id, result_queue), daemon=True)
    process.start()
    process.join(timeout_seconds)
    if process.is_alive():
        process.terminate()
        process.join(3)
        return None
    try:
        raw_path = result_queue.get(timeout=0.2)
    except Exception:
        return None
    path = Path(raw_path) if raw_path else None
    return path if path and path.is_file() else None


def _run_until_deadline(callable_, deadline: float, fallback, *, diagnostics=None, lane="collection"):
    """Return promptly when one external collection lane outlives its budget.

    The providers used below have their own request timeouts, but a sequence of
    otherwise valid timeouts could still exceed the report's 45-second budget.
    Do not wait for a worker during shutdown: this boundary protects the
    Telegram report job even if a provider library ignores cancellation.
    """
    remaining = deadline - monotonic()
    if remaining <= 0:
        if diagnostics is not None: diagnostics.append({"lane": lane, "status": "budget_exhausted"})
        return fallback
    executor = ThreadPoolExecutor(max_workers=1)
    future = executor.submit(callable_)
    try:
        result = future.result(timeout=remaining)
        if diagnostics is not None: diagnostics.append({"lane": lane, "status": "returned"})
        return result
    except TimeoutError:
        if diagnostics is not None: diagnostics.append({"lane": lane, "status": "timeout"})
        future.cancel()
        return fallback
    except Exception as exc:
        if diagnostics is not None: diagnostics.append({"lane": lane, "status": "error", "error_type": type(exc).__name__})
        return fallback
    finally:
        executor.shutdown(wait=False, cancel_futures=True)


@dataclass(frozen=True)
class ResearchSource:
    url: str
    title: str
    role: str  # edition_fact | independent_review | video_explainer | blog_explainer
    excerpt: str
    fetched_at: int
    confidence: str
    collection_method: str = "unknown"
    edition_metadata: dict | None = None
    publisher_key: str = ""


def _clean(value: str, limit: int = MAX_EXCERPT) -> str:
    return re.sub(r"\s+", " ", value or "").strip()[:limit]


def matches_requested_edition(book_title: str, source_title: str, excerpt: str = "", author: str = "") -> bool:
    """Reject adjacent editions and a different work that contains the requested title."""
    requested_years = set(re.findall(r"(?:19|20)\d{2}", book_title or ""))
    source_years = set(re.findall(r"(?:19|20)\d{2}", source_title or ""))
    if requested_years and source_years and not requested_years & source_years:
        return False
    requested = re.sub(r"[^0-9a-z가-힣]", "", str(book_title or "").casefold())
    source = re.sub(r"[^0-9a-z가-힣]", "", str(source_title or "").casefold())
    if not requested or requested not in source:
        return True
    if re.search(re.escape(requested) + r"(?:은|는)?없", source):
        return False
    position = source.find(requested)
    prefix = source[:position]
    # Presentation labels are not part of a work's title.  Strip them before
    # deciding that a short prefix denotes a competing work: `기존 YouTube
    # 교재: 불변의 법칙` is valid, while `마케팅 불변의 법칙` is not.
    wrapper_tokens = (
        "youtube", "유튜브", "기존", "공식", "공개", "도서", "독서", "책",
        "교재", "리포트", "보고서", "요약", "리뷰", "북튜브", "영상", "해설",
        "함께읽어요", "책읽어주는",
    )
    residual = prefix
    changed = True
    while residual and changed:
        changed = False
        for token in wrapper_tokens:
            if residual.startswith(token):
                residual = residual[len(token):]
                changed = True
            if residual.endswith(token):
                residual = residual[:-len(token)]
                changed = True
    competing_prefix = bool(residual)
    if not competing_prefix:
        return True
    author_tokens = [token for token in re.findall(r"[0-9A-Za-z가-힣]{2,}", author.casefold()) if token not in {"지음", "저자"}]
    haystack = f"{source_title} {excerpt[:2200]}".casefold()
    return bool(author_tokens and any(token in haystack for token in author_tokens))


def _source_identity(source: ResearchSource) -> str:
    """Deduplicate reposted evidence by normalized content."""
    body = re.sub(r"[^0-9a-z가-힣]", "", str(source.excerpt or "").casefold())[:2400]
    digest = hashlib.sha256(body.encode("utf-8")).hexdigest()[:20] if body else str(source.url)
    return digest


def _coverage_excerpt(transcript: str, limit: int = MAX_TRANSCRIPT_CONTEXT) -> str:
    """Sample an explainer's beginning, middle, and conclusion evenly.

    Keeping only the first few thousand characters made every report feel like
    an introduction.  This preserves the public explainer's full argument arc
    without treating it as the underlying book text or storing a full copy.
    """
    text = re.sub(r"\s+", " ", transcript or "").strip()
    if len(text) <= limit:
        return text
    slices = 8
    width = max(700, limit // slices - 70)
    last_start = max(0, len(text) - width)
    starts = [round(last_start * index / (slices - 1)) for index in range(slices)]
    parts = []
    for index, start in enumerate(starts, 1):
        part = text[start:start + width]
        # Avoid opening and closing in the middle of a Korean sentence where
        # practical; the transcript can remain imperfectly punctuated.
        if start:
            boundary = re.search(r"[.!?]\s", part[:180])
            if boundary:
                part = part[boundary.end():]
        if index < slices:
            boundary = max(part.rfind(". "), part.rfind("? "), part.rfind("! "))
            if boundary > 220:
                part = part[:boundary + 1]
        if part:
            parts.append(f"[해설 흐름 {index}/{slices}] {part}")
    return "\n".join(parts)[:limit]


def _remove_video_noise(transcript: str) -> str:
    """Remove speaker self-promotion and channel housekeeping from evidence."""
    transcript = re.sub(r"\[[^\]]*(?:video_|edition_fact)[^\]]*\]", "", transcript or "")
    transcript = re.sub(r"\b수집=(?:metadata|unknown|[^\s]+)\b", "", transcript)
    transcript = re.sub(r"\b발췌:\s*", "", transcript)
    noise = (
        "네이버 도서 인플루언서", "브런치 작가", "메일 글 쓰기",
        "구독과 좋아요", "알림 설정", "시청해 주셔서", "제 채널",
        "영상이 도움이 되셨다면",
    )
    sentences = re.split(r"(?<=[.!?。！？])\s+|\n+", transcript or "")
    return " ".join(
        sentence.strip() for sentence in sentences
        if sentence.strip() and not any(marker in sentence for marker in noise)
    )


def _role(url: str, source_type: str = "") -> str:
    host = urlparse(url).netloc.casefold()
    if "youtube.com" in host or "youtu.be" in host:
        return "video_explainer"
    if source_type == "official_excerpt":
        return "official_excerpt"
    if source_type == "korean_bookstore" or any(name in host for name in ("aladin", "kyobobook", "yes24", "nl.go.kr")):
        return "edition_fact"
    if any(name in host for name in ("blog.", "tistory.", "brunch.")):
        return "blog_explainer"
    return "independent_review"


def catalogue_sources(rows: list[dict]) -> list[ResearchSource]:
    now = int(time.time())
    sources = []
    for row in rows:
        url = str(row.get("url") or "").strip()
        if not url.startswith(("https://", "http://")):
            continue
        meta = row.get("book_meta") if isinstance(row.get("book_meta"), dict) else {}
        meta_line = " · ".join(
            f"{key}={meta[key]}" for key in ("title", "author", "publisher", "year", "isbn")
            if meta.get(key)
        )
        excerpt = _clean(" ".join(filter(None, (str(row.get("detail") or row.get("snippet") or ""), meta_line))))
        sources.append(ResearchSource(url, str(row.get("title") or ""), _role(url, str(row.get("source_type") or "")), excerpt, now, "catalog"))
    return sources


def local_knowledge_sources(title: str) -> list[ResearchSource]:
    """Reuse prior Hermes book reports and validated YouTube textbooks.

    Local material is explicitly marked as prior knowledge; it never becomes
    a catalogue fact and cannot silently masquerade as the current edition.
    """
    target = re.sub(r"[^0-9a-z가-힣]", "", title.casefold())
    found: list[ResearchSource] = []
    if NAS_BOOKS.is_dir():
        for meta_path in NAS_BOOKS.glob("*/메타.json"):
            try:
                meta = json.loads(meta_path.read_text(encoding="utf-8"))
                # A previous safe-mode/raw-evidence artifact is not knowledge.
                # Never feed it back into a later report as if it were a
                # validated reading.  It is kept on disk for audit/recovery.
                if str(meta.get("author") or "").strip() in {"미확인", "unknown", "Unknown"}:
                    continue
                if bool(meta.get("safe_mode")) or str(meta.get("status") or "").lower() in {"invalid", "rejected"}:
                    continue
                stored = re.sub(r"[^0-9a-z가-힣]", "", str(meta.get("title") or "").casefold())
                if not target or not stored or (target not in stored and stored not in target):
                    continue
                report_path = meta_path.with_name("리포트.md")
                if meta_path.with_name(".INVALID").is_file():
                    continue
                if report_path.is_file():
                    text = _clean(report_path.read_text(encoding="utf-8"), 6000)
                    found.append(ResearchSource(str(report_path), f"기존 독서 리포트: {title}", "prior_report", text, int(time.time()), "prior_report", "nas_cache"))
            except (OSError, json.JSONDecodeError):
                continue
    if YOUTUBE_BOOKS.is_dir():
        for path in YOUTUBE_BOOKS.glob("*.md"):
            try:
                text = path.read_text(encoding="utf-8")
                compact = re.sub(r"[^0-9a-z가-힣]", "", text[:5000].casefold())
                if target and target in compact:
                    found.append(ResearchSource(str(path), f"기존 YouTube 교재: {title}", "prior_textbook", _clean(text, 6000), int(time.time()), "prior_report", "youtube_cache"))
            except OSError:
                continue
    return found


def extract_public_page_text(html: str, limit: int = MAX_EXCERPT) -> str:
    """Extract publisher structure before truncation; never promote navigation."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    sections = []
    for selector in ("#infoset_toc", "#infoset_inBook"):
        node = soup.select_one(selector)
        if node:
            # Retailer textarea payloads contain escaped HTML. Decode those
            # separately; literal <br/> otherwise damages chapter headings.
            for textarea in node.find_all("textarea"):
                textarea.replace_with(BeautifulSoup(html_lib.unescape(textarea.get_text()), "html.parser").get_text(" ", strip=True))
            sections.append(node.get_text(" ", strip=True))
    if sections:
        identity = soup.title.get_text(" ", strip=True) if soup.title else ""
        return _clean(identity + " " + " ".join(sections), limit)
    for node in soup.select("script, style, nav, header, footer"):
        node.decompose()
    return _clean(soup.get_text(" ", strip=True), limit)


def discover_isbn_catalogue(isbn: str, title: str) -> list[ResearchSource]:
    """Direct catalogue fallback; verify the selected edition on each page."""
    isbn = re.sub(r"[^0-9Xx]", "", isbn)
    if len(isbn) not in {10, 13}:
        return []
    url = "https://www.yes24.com/Product/Search?domain=BOOK&query=" + isbn
    def read(url):
        request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (HermesBookResearch/3.0)"})
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.read(1200000).decode("utf-8", errors="replace")
    try:
        html = read(url)
    except OSError:
        return []
    paths = list(dict.fromkeys(re.findall(r"/[Pp]roduct/[Gg]oods/\d+", html)))[:3]
    sources = []
    from bs4 import BeautifulSoup
    for path in paths:
        product_url = "https://www.yes24.com" + path
        try:
            product = read(product_url)
        except OSError:
            continue
        soup = BeautifulSoup(product, "html.parser")
        # Match the ISBN field, not recommendations or related-edition links.
        isbn_rows = [row.get_text(" ", strip=True) for row in soup.select("#infoset_specific tr")
                     if "ISBN" in row.get_text()]
        if not any(isbn in re.findall(r"[0-9Xx]{10,13}", row) for row in isbn_rows):
            continue
        text = extract_public_page_text(product, MAX_OFFICIAL_EXCERPT)
        if len(text) >= 300 and re.search(r"목차|차례|책\s*속으로|본문\s*발췌", text):
            specs = " ".join(row.get_text(" ", strip=True) for row in soup.select("#infoset_specific tr"))
            year_match = re.search(r"발행일\s*(\d{4})년", specs)
            page_match = re.search(r"(\d+)쪽", specs)
            facts = {"isbn": isbn, "source_url": product_url}
            if year_match: facts["year"] = year_match.group(1)
            if page_match: facts["pages"] = page_match.group(1)
            sources.append(ResearchSource(product_url, soup.title.get_text(" ", strip=True) if soup.title else title,
                "official_excerpt", text, int(time.time()), "official_excerpt", "isbn_catalogue", facts))
    return sources


def fetch_public_explainer(url: str, title: str = "", limit: int = MAX_EXCERPT) -> ResearchSource | None:
    """Fetch a bounded public-page excerpt; never collect paywalled/full books."""
    parsed = urlparse(url)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        return None
    try:
        request = urllib.request.Request(url, headers={"User-Agent": "HermesBookResearch/1.0"})
        with urllib.request.urlopen(request, timeout=12) as response:
            html = response.read(600_000).decode("utf-8", errors="replace")
        text = extract_public_page_text(html, limit)
        if len(text) < 160:
            return None
        return ResearchSource(url, title or parsed.netloc, _role(url), text, int(time.time()), "public_excerpt")
    except OSError:
        return None


def discover_youtube_explainers(title: str, limit: int = 9, focus_terms: list[str] | None = None) -> list[ResearchSource]:
    """Discover book coverage through several YouTube intent queries.

    Less-known books rarely have a video literally titled "책 줄거리 해설".
    Search summaries, reviews and author talks in parallel, then use transcripts
    rather than titles or snippets as the actual report evidence.
    """
    queries = [
        f"{title} 책 줄거리", f"{title} 책 요약", f"{title} 책 리뷰",
        f"{title} 북튜브", f"{title} 저자 인터뷰",
        f"{title} 경제 전망", f"{title} 핵심 내용",
    ]
    queries.extend(f"{title} {term}" for term in (focus_terms or [])[:3] if str(term).strip())

    def _search(query: str) -> list[dict]:
        try:
            command = ["yt-dlp", "--flat-playlist", "--dump-single-json", f"ytsearch5:{query}"]
            completed = subprocess.run(command, capture_output=True, text=True, timeout=30, check=False)
            return list((json.loads(completed.stdout or "{}").get("entries") or []))
        except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
            return []

    with ThreadPoolExecutor(max_workers=len(queries)) as executor:
        entries = [item for group in executor.map(_search, queries) for item in group]
    now = int(time.time())
    results = []
    seen: set[str] = set()
    title_anchor = re.findall(r"[0-9a-z가-힣]{2,}", title.casefold())
    anchor = title_anchor[0] if title_anchor else re.sub(r"\s+", "", title).casefold()
    for item in entries:
        video_id = str(item.get("id") or "").strip()
        video_title = _clean(str(item.get("title") or ""), 180)
        description = _clean(str(item.get("description") or ""), 600)
        searchable = re.sub(r"\s+", "", f"{video_title} {description}").casefold()
        if not video_id or not video_title or video_id in seen:
            continue
        if anchor and anchor not in searchable:
            continue
        seen.add(video_id)
        url = f"https://www.youtube.com/watch?v={video_id}"
        results.append(ResearchSource(url, video_title, "video_explainer", description, now, "public_video"))
        if len(results) >= limit:
            break
    return results


def _chapter_search_alias(chapter_title: str) -> str:
    """Return a short, distinctive query for long or conversational headings."""
    stop = {"뭐", "하라고", "할까", "나을까", "철저히", "그리고", "것", "하는", "해야"}
    terms: list[str] = []
    for raw in re.findall(r"[0-9A-Za-z가-힣]{2,}", str(chapter_title or "").casefold()):
        term = raw[:-1] if len(raw) >= 3 and raw[-1] in "의에은는이가을를와과" else raw
        if term not in stop and len(term) >= 2 and term not in terms:
            terms.append(term)
    return " ".join(terms[:3]) or chapter_title


def discover_chapter_video_explainers(
    title: str, chapter_title: str, limit: int = 4, chapter_index: int | None = None,
) -> list[ResearchSource]:
    """Search exact and numbered/short chapter forms and retain creator identity."""
    queries = [f"{title} {chapter_title}"]
    alias = _chapter_search_alias(chapter_title)
    base_title = title.split("(", 1)[0].strip()
    queries.append(f'"{base_title}" "{chapter_title}"')
    if chapter_index is not None:
        queries.append(f"{title} {chapter_index}장 {alias}")
    elif alias != chapter_title:
        queries.append(f"{title} {alias}")
    entries: list[dict] = []
    try:
        for query in dict.fromkeys(queries):
            command = ["yt-dlp", "--flat-playlist", "--dump-single-json", f"ytsearch{max(1, limit)}:{query}"]
            completed = subprocess.run(command, capture_output=True, text=True, timeout=20, check=False)
            entries.extend(list((json.loads(completed.stdout or "{}").get("entries") or [])))
    except (OSError, subprocess.SubprocessError, json.JSONDecodeError):
        return []
    now = int(time.time())
    results: list[ResearchSource] = []
    seen: set[str] = set()
    for item in entries:
        video_id = str(item.get("id") or "").strip()
        video_title = _clean(str(item.get("title") or ""), 180)
        creator = _clean(str(item.get("channel") or item.get("uploader") or ""), 120)
        creator_id = _clean(str(item.get("channel_id") or item.get("uploader_id") or creator), 160)
        if not video_id or not video_title or video_id in seen:
            continue
        searchable = re.sub(r"\s+", "", video_title).casefold()
        book_anchor = re.sub(r"\s+", "", title).casefold().split("(", 1)[0]
        if book_anchor and book_anchor not in searchable:
            continue
        seen.add(video_id)
        labelled_title = f"{video_title} / 채널 {creator}" if creator else video_title
        results.append(ResearchSource(
            f"https://www.youtube.com/watch?v={video_id}", labelled_title,
            "video_explainer", "", now, "public_video", "chapter_video_search",
            None, f"youtube-channel:{creator_id}" if creator_id else f"youtube-video:{video_id}",
        ))
    return results


def discover_blog_explainers(title: str, limit: int = 3, focus_term: str = "") -> list[ResearchSource]:
    """Find public Korean blog explainers, separate from catalogue records.

    Search results only nominate a page.  The caller fetches its visible body
    before it can become generation context, so snippets alone never masquerade
    as evidence.
    """
    query_text = f'"{title}" "{focus_term}" 해설' if focus_term.strip() else f"{title} 책 줄거리 해설"
    query = urllib.parse.quote(query_text)
    pages = [
        f"https://www.google.com/search?q={query}&num=10",
        f"https://html.duckduckgo.com/html/?q={query}",
        f"https://www.bing.com/search?q={query}",
    ]
    html = ""
    for url in pages:
        try:
            request = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (HermesBookResearch/2.0)"})
            with urllib.request.urlopen(request, timeout=6) as response:
                candidate = response.read(600_000).decode("utf-8", errors="replace")
            if len(candidate) > 50:
                html = candidate
                break
        except OSError:
            continue
    if not html:
        return []
    urls: list[str] = []
    for href in re.findall(r'href="(https?://[^"&]+)', html):
        parsed = urlparse(href)
        host = parsed.netloc.casefold()
        if not any(domain in host for domain in ("blog.naver.com", "m.blog.naver.com", "tistory.com", "brunch.co.kr", "velog.io", "medium.com")):
            continue
        if href not in urls:
            urls.append(href)
        if len(urls) >= limit:
            break
    now = int(time.time())
    return [ResearchSource(url, f"{title} 공개 블로그 해설", "blog_explainer", "", now, "search_candidate") for url in urls]


def collect_chapter_gap_sources(
    title: str, chapter_titles: list[str], limit: int = 3,
    chapter_numbers: dict[str, int] | None = None,
) -> list[ResearchSource]:
    """Collect bounded public support for only the currently missing chapters.

    Search-result snippets never become evidence. A fetched page is retained
    only when its visible body supports the requested chapter. Explicit
    official book-text excerpts are tried first. Public explainers can improve
    topic coverage but cannot promote a chapter to ``chapter_grounded``.
    """
    collected: list[ResearchSource] = []
    seen_urls: set[str] = set()
    pooled_videos: list[ResearchSource] | None = None
    for chapter_title in chapter_titles[:limit]:
        from scripts.knowledge_base.book.coverage_map import official_chapter_body
        official = enrich_official_excerpts(
            discover_official_excerpts(title, limit=2, focus_term=chapter_title), limit=2,
        )
        direct = [source for source in official
                  if source.confidence == "official_excerpt"
                  and official_chapter_body(chapter_title, source.excerpt)]
        if direct:
            for source in direct:
                if source.url not in seen_urls:
                    collected.append(source)
                    seen_urls.add(source.url)
            continue
        candidates = discover_blog_explainers(title, limit=5, focus_term=chapter_title)
        support_publishers: set[str] = set()
        for candidate in candidates:
            if candidate.url in seen_urls:
                continue
            seen_urls.add(candidate.url)
            fetched = fetch_public_explainer(candidate.url, candidate.title)
            if not fetched or len(fetched.excerpt) < 300:
                continue
            chapter_terms = _semantic_terms(chapter_title)
            body_terms = _semantic_terms(fetched.excerpt)
            overlap = len(chapter_terms & body_terms) / max(1, len(chapter_terms))
            if overlap < 0.6:
                continue
            collected.append(ResearchSource(
                fetched.url,
                fetched.title,
                "chapter_explainer",
                fetched.excerpt,
                fetched.fetched_at,
                "public_excerpt",
                "chapter_gap_search",
            ))
            support_publishers.add(urlparse(fetched.url).netloc.casefold().removeprefix("www."))
            if len(support_publishers) >= 2:
                break
        if len(support_publishers) < 2:
            # A search for one missing chapter can surface a substantive video
            # for another chapter in the same batch. Enrich the bounded pool
            # once, then test every transcript against each chapter instead of
            # discarding it according to the query that happened to find it.
            if pooled_videos is None:
                candidates: list[ResearchSource] = []
                candidate_urls: set[str] = set()
                for search_title in chapter_titles[:limit]:
                    for candidate in discover_chapter_video_explainers(
                        title, search_title, limit=6,
                        chapter_index=(chapter_numbers or {}).get(search_title),
                    ):
                        if candidate.url not in candidate_urls:
                            candidates.append(candidate)
                            candidate_urls.add(candidate.url)
                pooled_videos = enrich_youtube_transcripts(candidates, limit=min(10, len(candidates)))
            for video in pooled_videos:
                if video.confidence != "video_transcript" or len(video.excerpt) < 300:
                    continue
                chapter_terms = _semantic_terms(_chapter_search_alias(chapter_title))
                body_terms = _semantic_terms(video.excerpt)
                compact_title = re.sub(r"\s+", "", chapter_title.casefold())
                compact_body = re.sub(r"\s+", "", video.excerpt.casefold())
                overlap = len(chapter_terms & body_terms) / max(1, len(chapter_terms))
                if compact_title not in compact_body and overlap < 0.6:
                    continue
                publisher = video.publisher_key or f"youtube-video:{video.url}"
                if publisher in support_publishers or video.url in seen_urls:
                    continue
                collected.append(video)
                support_publishers.add(publisher)
                seen_urls.add(video.url)
                if len(support_publishers) >= 2:
                    break
    return collected


def _semantic_terms(value: str) -> set[str]:
    """Normalize common Korean particles that speech-to-text often confuses."""
    result: set[str] = set()
    for raw in re.findall(r"[0-9A-Za-z가-힣]{2,}", str(value or "").casefold()):
        token = raw[:-1] if len(raw) >= 3 and raw[-1] in "의에은는이가을를와과" else raw
        if not token.isdigit():
            result.add(token)
    return result


def discover_official_excerpts(title: str, limit: int = 5, focus_term: str = "") -> list[ResearchSource]:
    """Nominate publisher/bookstore preview pages, not catalogue snippets.

    A product page becomes evidence only after fetching visible text and
    finding preview/TOC markers.  This is the missing bridge between correct
    metadata and chapter-level learning material.
    """
    focus = f' "{focus_term}"' if focus_term else ""
    query = urllib.parse.quote(f'"{title}"{focus} (목차 OR 미리보기 OR 차례 OR 본문)')
    pages = [
        f"https://www.google.com/search?q={query}&num=10",
        f"https://www.bing.com/search?q={query}",
        f"https://html.duckduckgo.com/html/?q={query}",
    ]
    urls, now = [], int(time.time())
    for page in pages:
        try:
            request = urllib.request.Request(page, headers={"User-Agent": "Mozilla/5.0 (HermesBookResearch/3.0)"})
            with urllib.request.urlopen(request, timeout=7) as response:
                html = response.read(700_000).decode("utf-8", errors="replace")
        except OSError:
            continue
        # A nonempty search page may be consent/challenge HTML. Continue to
        # the next provider unless usable catalogue links were actually found.
        for url in official_search_links(html):
            if url not in urls:
                urls.append(url)
            if len(urls) >= limit:
                break
        if len(urls) >= limit:
            break
    return [ResearchSource(url, f"{title} 공식 미리보기 후보", "official_excerpt", "", now, "search_candidate") for url in urls]


def official_search_links(html: str) -> list[str]:
    """Decode search redirects and require an exact trusted host boundary."""
    trusted = ("bookmoment.co.kr", "aladin.co.kr", "kyobobook.co.kr", "yes24.com", "millie.co.kr", "nl.go.kr")
    urls = []
    for raw in re.findall(r"href=[\"']([^\"']+)", html):
        url = html_lib.unescape(raw)
        parsed = urlparse(url)
        query = urllib.parse.parse_qs(parsed.query)
        host = (parsed.hostname or "").casefold()
        if (parsed.path == "/url" and (not host or host in {"google.com", "www.google.com"})):
            url = (query.get("q") or query.get("url") or [url])[0]
        elif host in {"duckduckgo.com", "html.duckduckgo.com"} or (not host and parsed.path.startswith("/l/")):
            url = (query.get("uddg") or [url])[0]
        parsed = urlparse(url)
        host = (parsed.hostname or "").casefold()
        allowed = any(host == domain or host.endswith("." + domain) for domain in trusted)
        allowed = allowed or (host in {"books.google.com", "www.google.com"} and parsed.path.startswith("/books"))
        if parsed.scheme in {"http", "https"} and allowed and url not in urls:
            urls.append(url)
    return urls


def enrich_official_excerpts(sources: list[ResearchSource], limit: int = 4) -> list[ResearchSource]:
    enriched, used = [], 0
    for source in sources:
        if source.role != "official_excerpt" or used >= limit:
            enriched.append(source)
            continue
        fetched = fetch_public_explainer(source.url, source.title, MAX_OFFICIAL_EXCERPT)
        text = fetched.excerpt if fetched else ""
        structural = re.search(r"(?:목차|차례|CONTENTS)", text, re.IGNORECASE)
        if structural:
            # Put the book structure first so a bounded evidence snapshot sees
            # the TOC rather than navigation and sales copy at the page head.
            start = structural.start()
            text = _clean(text[start:start + 13000] + " " + text[:5000], MAX_OFFICIAL_EXCERPT)
        # A generic product description is not a preview. Require structural
        # markers or enough substantive body text before promoting it to evidence.
        markers = len(re.findall(r"(?:목차|차례|미리보기|본문|책소개|출판사\s*서평|줄거리|저자\s*소개|제\s*\d+\s*장|\d+\s*장)", text))
        if len(text) >= 300 and re.search(r"목차|차례|책\s*속으로|본문\s*발췌", text):
            enriched.append(ResearchSource(source.url, source.title, "official_excerpt", text, int(time.time()), "official_excerpt"))
            used += 1
        else:
            enriched.append(source)
    return enriched


def enrich_blog_excerpts(sources: list[ResearchSource], limit: int = 2) -> list[ResearchSource]:
    """Fetch bounded visible text for selected public blog explainers."""
    enriched: list[ResearchSource] = []
    used = 0
    for source in sources:
        if source.role != "blog_explainer" or used >= limit:
            enriched.append(source)
            continue
        fetched = fetch_public_explainer(source.url, source.title)
        if fetched and len(fetched.excerpt) >= 300:
            enriched.append(ResearchSource(fetched.url, fetched.title, "blog_explainer", fetched.excerpt, fetched.fetched_at, "public_excerpt"))
            used += 1
        else:
            enriched.append(source)
    return enriched


def enrich_youtube_transcripts(sources: list[ResearchSource], limit: int = 6) -> list[ResearchSource]:
    """Replace video descriptions with bounded transcript evidence when available."""
    enriched = []
    used = 0
    for source in sources:
        if source.role != "video_explainer" or used >= limit:
            enriched.append(source)
            continue
        match = re.search(r"[?&]v=([A-Za-z0-9_-]{11})", source.url)
        if not match:
            enriched.append(source)
            continue
        try:
            path = fetch_transcript_isolated(match.group(1))
            if not path or not path.is_file():
                enriched.append(source)
                continue
            raw = path.read_text(encoding="utf-8")
            transcript = raw.split("## 전체 자막", 1)[-1]
            method_match = re.search(r"^transcript_method:\s*(.+)$", raw, re.MULTILINE)
            method = method_match.group(1).strip() if method_match else "unknown"
            excerpt = _coverage_excerpt(_remove_video_noise(transcript))
            if len(excerpt) < 160:
                enriched.append(source)
                continue
            provenance = (
                f"chapter_video_search:{method}"
                if source.collection_method == "chapter_video_search" else method
            )
            enriched.append(ResearchSource(
                source.url, source.title, source.role, excerpt, int(time.time()),
                "video_transcript", provenance, source.edition_metadata, source.publisher_key,
            ))
            used += 1
        except Exception:
            enriched.append(source)
    # A missing transcript is normal for many videos.  Do not turn ordinary
    # content absence into a provider-wide circuit break that skips the next
    # user's basic collection attempt.
    return enriched


def build_context(sources: list[ResearchSource]) -> str:
    """Create attributed, bounded context for the report writer."""
    from scripts.knowledge_base.evidence_bundle import EvidenceBundle
    return EvidenceBundle.from_sources(sources).context()


def build_evidence_bundle(sources: list[ResearchSource]):
    """Expose the canonical bundle to other output adapters."""
    from scripts.knowledge_base.evidence_bundle import EvidenceBundle
    return EvidenceBundle.from_sources(sources, bundle_type="book_research")


def assess_research_sources(sources: list[ResearchSource]) -> dict:
    """Return a stable readiness decision for every book generation.

    A report may only be promoted when it has content, not merely URLs or
    catalogue rows.  Keeping this decision in the research layer prevents
    individual writers from inventing their own quorum rules.
    """
    content = []
    fingerprints: set[str] = set()
    normalized_bodies: list[str] = []
    for source in sources:
        if source.confidence not in {"video_transcript", "public_excerpt", "official_excerpt", "user_material"}:
            continue
        excerpt = re.sub(r"\s+", " ", source.excerpt or "").strip()
        if len(excerpt) < 240:
            continue
        normalized = re.sub(r"[^0-9a-z가-힣]", "", excerpt.casefold())
        identity = hashlib.sha256(normalized.encode("utf-8")).hexdigest()[:20]
        if identity in fingerprints or any(
            difflib.SequenceMatcher(None, normalized[:4000], prior[:4000]).ratio() >= 0.82
            for prior in normalized_bodies
        ):
            continue
        fingerprints.add(identity)
        normalized_bodies.append(normalized)
        content.append(source)
    # Lightweight cross-source consensus signal. It is advisory metadata for
    # the writer, not a claim generator: repeated nouns/topics are preferred,
    # while one-source details remain explicitly provisional.
    stopwords = {"그리고", "하지만", "대한", "통해", "있는", "것이", "하기", "위해", "책의", "현재"}
    term_sources: dict[str, set[str]] = {}
    for source in content:
        domain = urlparse(source.url).netloc.casefold().removeprefix("www.") or source.url
        terms = set(re.findall(r"[가-힣A-Za-z]{2,12}", source.excerpt.casefold()))
        for term in terms - stopwords:
            term_sources.setdefault(term, set()).add(domain)
    consensus_terms = [term for term, domains in sorted(term_sources.items(), key=lambda item: (-len(item[1]), item[0])) if len(domains) >= 2][:20]
    from scripts.knowledge_base.book.evidence_quality import assess_content_depth
    depth = assess_content_depth(content)
    return {
        "content_sources": content,
        "content_count": len(content),
        "independent_content": len(fingerprints),
        "content_domains": sorted({urlparse(s.url).netloc.casefold().removeprefix("www.") for s in content if urlparse(s.url).netloc}),
        **depth.as_dict(),
        "consensus_terms": consensus_terms,
    }


def collect_book_research(
    title: str,
    catalogue_rows: list[dict] | None = None,
    budget_seconds: int = 120,
    *,
    book_key: str = "",
    forced_chapter_indices: set[int] | None = None,
) -> dict:
    """Canonical, reusable research orchestration for book reports.

    The result is a diagnostic bundle, not a report.  Every source lane is
    isolated: catalogue, video transcripts, and public pages can fail
    independently.  Cached evidence is reused only for the same normalized
    book key, so later requests compound prior research instead of restarting
    from zero.
    """
    lane_diagnostics = []
    started = monotonic()
    deadline = started + max(10, budget_seconds)
    catalogue_rows = catalogue_rows or []
    canonical_author = next((str((row.get("book_meta") or {}).get("author") or "").strip() for row in catalogue_rows if (row.get("book_meta") or {}).get("author")), "")
    research_key = book_key.strip() or bundle_key(title, canonical_author)
    sources = catalogue_sources(catalogue_rows)
    sources.extend(local_knowledge_sources(title))
    cached_all = load_cached_bundle(research_key)
    if not cached_all and book_key:
        # One-time compatibility with caches created before edition IDs were
        # introduced. New writes always use the edition-scoped key.
        cached_all = load_cached_bundle(bundle_key(title))
    cache_rejected = [
        source for source in cached_all
        if not matches_requested_edition(title, source.title, source.excerpt, canonical_author)
    ]
    cached_seed = [
        source for source in cached_all
        if matches_requested_edition(title, source.title, source.excerpt, canonical_author)
    ]
    cached_seed = [source for source in cached_seed if source.confidence != "official_excerpt" or re.search(r"목차|차례|책\s*속으로|본문\s*발췌", source.excerpt)]
    cached_ready = assess_research_sources(cached_seed)
    discovered_videos = []
    chapter_gap_sources: list[ResearchSource] = []
    attempted_chapter_gaps: list[str] = []
    # Establish the public structure first.  This lane has a small budget so
    # a slow shop page cannot consume the whole research deadline.
    if monotonic() < deadline:
        official_candidates = [
            ResearchSource(s.url, s.title, "official_excerpt", "", s.fetched_at, "search_candidate")
            for s in sources if s.role == "edition_fact"
        ]
        sources.extend(_run_until_deadline(
            lambda: enrich_official_excerpts(list(official_candidates), limit=4),
            min(deadline, monotonic() + 8), list(official_candidates),
            diagnostics=lane_diagnostics, lane="official",
        ))
    from scripts.knowledge_base.book.coverage_map import extract_toc_items
    toc_focus = extract_toc_items([*sources, *cached_seed])
    selected_isbn = next((str((row.get("book_meta") or {}).get("isbn") or "") for row in catalogue_rows if (row.get("book_meta") or {}).get("isbn")), "")
    if selected_isbn and (not toc_focus or not any(source.edition_metadata for source in [*sources, *cached_seed])) and monotonic() < deadline:
        sources.extend(_run_until_deadline(
            lambda: discover_isbn_catalogue(selected_isbn, title),
            min(deadline, monotonic() + 12), [],
            diagnostics=lane_diagnostics, lane="isbn_catalogue",
        ))
        toc_focus = extract_toc_items([*sources, *cached_seed])
    if not toc_focus and monotonic() < deadline:
        known_urls = {source.url for source in sources}
        def _alternate_catalogue():
            candidates = discover_official_excerpts(title, limit=8, focus_term=canonical_author)
            return enrich_official_excerpts(
                [source for source in candidates if source.url not in known_urls], limit=4,
            )
        alternatives = _run_until_deadline(
            _alternate_catalogue, min(deadline, monotonic() + 12), [],
            diagnostics=lane_diagnostics, lane="alternate_catalogue",
        )
        sources.extend(source for source in alternatives if matches_requested_edition(
            title, source.title, source.excerpt, canonical_author,
        ))
        toc_focus = extract_toc_items([*sources, *cached_seed])
    # User-owned originals live outside the public research cache. Project
    # them into chapter-sized evidence only after the TOC is known, preserving
    # the complete immutable source for future reprocessing.
    from scripts.knowledge_base.book.source_store import load_user_materials, split_material_by_toc
    stored_materials = load_user_materials(research_key)
    if stored_materials and not toc_focus:
        structure_rows = [
            ResearchSource(
                f"book-source://{research_key}/{record.digest}/structure",
                record.label,
                "user_material",
                text,
                record.created_at,
                "user_material",
                "user_source_store",
            )
            for record, text in stored_materials
        ]
        toc_focus = extract_toc_items(structure_rows)
    if stored_materials and toc_focus:
        # Preserve the exact extracted order as a small structure card. The
        # chapter body cards below intentionally omit the TOC, so without this
        # card a second coverage pass would forget the book structure.
        toc_text = "목차 " + " ".join(f"{index}. {item}" for index, item in enumerate(toc_focus, 1))
        first_record = stored_materials[0][0]
        sources.append(ResearchSource(
            f"book-source://{research_key}/{first_record.digest}/toc",
            "사용자 자료에서 확인한 목차",
            "user_material",
            toc_text,
            first_record.created_at,
            "user_material",
            "user_source_store",
        ))
    for record, text in stored_materials:
        chunks = split_material_by_toc(text, toc_focus)
        if chunks:
            for chapter_index, chapter_title, body in chunks:
                sources.append(ResearchSource(
                    f"book-source://{research_key}/{record.digest}/chapter/{chapter_index}",
                    chapter_title,
                    "user_material",
                    body,
                    record.created_at,
                    "user_material",
                    "user_source_store",
                ))
        else:
            sources.append(ResearchSource(
                f"book-source://{research_key}/{record.digest}/document",
                record.label,
                "user_material",
                text,
                record.created_at,
                "user_material",
                "user_source_store",
            ))
    # A validated content cache is a checkpoint, not a reason to repeat all
    # external calls. Fresh enrichment is attempted only when the checkpoint
    # is insufficient.
    broad_deadline = max(monotonic(), deadline - 10) if toc_focus else deadline
    if cached_ready["ready"] and cached_ready["tier"] in {"A", "B"}:
        sources.extend(cached_seed)
    elif monotonic() < deadline:
        discovered_videos = _run_until_deadline(
            lambda: [
                source for source in discover_youtube_explainers(title, limit=9, focus_terms=toc_focus)
                if matches_requested_edition(title, source.title, source.excerpt, canonical_author)
            ],
            broad_deadline,
            [],
            diagnostics=lane_diagnostics, lane='video_discovery',
        )
    if discovered_videos and monotonic() < broad_deadline:
        remaining = max(1, int(broad_deadline - monotonic()))
        sources.extend(_run_until_deadline(
            lambda: enrich_youtube_transcripts(discovered_videos, limit=min(6, remaining // 4 or 1)),
            broad_deadline,
            list(discovered_videos),
            diagnostics=lane_diagnostics, lane='video_transcripts',
        ))
    # Reassess after broad collection and spend the remaining budget only on
    # chapters without direct text. Topic support alone is not chapter
    # understanding; only already-grounded chapters skip this search.
    if monotonic() < deadline:
        from scripts.knowledge_base.book.coverage_map import assess_book_coverage
        provisional = assess_book_coverage([*cached_seed, *sources])
        from scripts.knowledge_base.book.research_progress import claim_chapter_gaps
        forced_indices = set(forced_chapter_indices or set())
        claim_rows = [
            {**row, "status": "needs_source"} if int(row.get("index") or -1) in forced_indices else row
            for row in provisional.chapters
        ]
        primary_evidence = "\n".join(sorted({source.url + "\n" + source.excerpt
            for source in [*cached_seed, *sources]
            if source.confidence in {"official_excerpt", "user_material"}}))
        # One /book request must continue through more than the first three
        # missing chapters. Walk up to four distinct batches while the shared
        # research budget remains. The persistent claim ledger still prevents
        # repeated requests from searching the same unchanged evidence forever.
        for batch_number in range(1, 5):
            selected_gaps = claim_chapter_gaps(
                research_key, claim_rows, primary_evidence,
            )
            selected_gaps = [item for item in selected_gaps if item not in attempted_chapter_gaps]
            if not selected_gaps or monotonic() >= deadline:
                break
            attempted_chapter_gaps.extend(selected_gaps)
            batch_sources = _run_until_deadline(
                lambda selected=list(selected_gaps): collect_chapter_gap_sources(
                    title, selected, limit=len(selected),
                    chapter_numbers={str(row.get("title") or ""): int(row.get("index") or 0)
                                     for row in claim_rows if str(row.get("index") or "").isdigit()},
                ),
                min(deadline, monotonic() + 30),
                [],
                diagnostics=lane_diagnostics, lane=f'chapter_gaps_{batch_number}',
            )
            chapter_gap_sources.extend(batch_sources)
            sources.extend(batch_sources)
    if monotonic() < deadline:
        sources.extend(_run_until_deadline(
            lambda: enrich_blog_excerpts(discover_blog_explainers(title, limit=5), limit=4),
            deadline,
            [],
            diagnostics=lane_diagnostics, lane='blog_excerpts',
        ))
    rejected_sources = cache_rejected + [source for source in sources if not matches_requested_edition(title, source.title, source.excerpt, canonical_author)]
    usable = [source for source in sources if matches_requested_edition(title, source.title, source.excerpt, canonical_author) and (
        source.role == "edition_fact" or source.confidence in {"video_transcript", "public_excerpt", "official_excerpt", "prior_report", "user_material"}
    )]
    cached_usable = [source for source in cached_seed if (
        source.role == "edition_fact" or source.confidence in {"video_transcript", "public_excerpt", "official_excerpt", "prior_report", "user_material"}
    )]
    # Merge, rather than replace, so a transient provider outage cannot erase
    # evidence collected in an earlier run.
    merged_map: dict[str, ResearchSource] = {}
    for source in [*cached_usable, *usable]:
        key = _source_identity(source)
        current = merged_map.get(key)
        current_targeted = str(getattr(current, "collection_method", "") or "").startswith("chapter_video_search:")
        source_targeted = str(source.collection_method or "").startswith("chapter_video_search:")
        # A refreshed chapter-targeted transcript carries stronger provenance
        # than the same URL collected earlier as a broad book explainer. Keep
        # that lane identity so coverage can evaluate its directness.
        if (
            current is None
            or current.confidence == "prior_report"
            or source.edition_metadata
            or (source_targeted and not current_targeted)
        ):
            merged_map[key] = source
    merged = list(merged_map.values())
    # Cached video transcripts must pass through the same noise filter as
    # freshly fetched transcripts. Otherwise an old contaminated cache can
    # re-enter the next report and undo the current pipeline's cleanup.
    cleaned_merged = []
    for source in merged:
        if source.role == "video_explainer" and source.excerpt:
            cleaned_merged.append(ResearchSource(
                source.url, source.title, source.role,
                _remove_video_noise(source.excerpt), source.fetched_at,
                source.confidence, source.collection_method,
                source.edition_metadata, source.publisher_key,
            ))
        else:
            cleaned_merged.append(source)
    merged = cleaned_merged
    confidence_priority = {
        "user_material": 6,
        "official_excerpt": 5,
        "video_transcript": 4,
        "public_excerpt": 3,
        "catalog": 2,
        "prior_report": 1,
    }
    # EvidenceBundle keeps the first row for a repeated URL.  Put substantive
    # content ahead of the catalogue shell so a fetched TOC is not discarded
    # merely because both rows point to the same bookstore page.
    merged.sort(key=lambda source: confidence_priority.get(source.confidence, 0), reverse=True)
    bundle = build_evidence_bundle(merged)
    fresh_sources = [source for source in bundle.sources if source.confidence != "prior_report"]
    readiness = assess_research_sources(bundle.sources)
    from scripts.knowledge_base.book.coverage_map import assess_book_coverage
    coverage = assess_book_coverage(bundle.sources)
    if usable:
        cache_bundle(
            research_key,
            [source for source in bundle.sources if source.confidence != "user_material"],
        )
    return {
        "bundle": bundle,
        "sources": list(bundle.sources),
        "fresh_sources": fresh_sources,
        "fresh_urls": [source.url for source in fresh_sources],
        "video_transcripts": [s for s in bundle.sources if s.confidence == "video_transcript"],
        "public_excerpts": [s for s in bundle.sources if s.confidence == "public_excerpt"],
        "discovered_videos": discovered_videos,
        "coverage": coverage.as_dict(),
        "rejected_sources": [{"title": source.title, "url": source.url} for source in rejected_sources],
        "diagnostics": {
            "discovered_videos": len(discovered_videos),
            "video_transcripts": sum(s.confidence == "video_transcript" for s in bundle.sources),
            "public_excerpts": sum(s.confidence == "public_excerpt" for s in bundle.sources),
            "official_excerpts": sum(s.confidence == "official_excerpt" for s in bundle.sources),
            "catalogue_sources": sum(s.role == "edition_fact" for s in bundle.sources),
            "independent_urls": len(bundle.urls),
            "independent_domains": len({urlparse(url).netloc.casefold().removeprefix('www.') for url in bundle.urls if urlparse(url).netloc}),
            "cache_used": bool(cached_usable),
            "book_key": research_key,
            "stored_user_sources": len(stored_materials),
            "content_count": readiness["content_count"],
            "content_quorum": readiness["ready"],
            "content_quorum_reason": readiness["reason"],
            "content_tier": readiness["tier"],
            "release_scope": coverage.release_scope,
            "toc_count": len(coverage.toc_items),
            "chapter_gap_queries": attempted_chapter_gaps,
            "forced_chapter_indices": sorted(set(forced_chapter_indices or set())),
            "chapter_gap_sources": len(chapter_gap_sources),
            "collection_lanes": lane_diagnostics,
            "material_status": diagnose_material_gap(bundle.sources, coverage.as_dict(), lane_diagnostics),
            "rejected_source_count": len(rejected_sources),
            "elapsed_seconds": round(monotonic() - started, 2),
            "budget_seconds": budget_seconds,
        },
        "readiness": readiness,
    }


def cache_bundle(book_key: str, sources: list[ResearchSource]) -> None:
    CACHE.parent.mkdir(parents=True, exist_ok=True)
    try:
        data = json.loads(CACHE.read_text(encoding="utf-8")) if CACHE.exists() else {}
    except json.JSONDecodeError:
        data = {}
    data[book_key] = {"updated_at": int(time.time()), "sources": [asdict(item) for item in sources]}
    temp = CACHE.with_suffix(".tmp")
    temp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    temp.replace(CACHE)


def cache_user_material(title: str, text: str, source_label: str = "사용자 제공 자료") -> None:
    """Compatibility entry point; preserve the complete source, never a prefix."""
    from scripts.knowledge_base.book.source_store import store_user_material
    cleaned = str(text or "").strip()
    if len(cleaned) >= 200:
        store_user_material(bundle_key(title), cleaned, label=source_label)


def load_cached_bundle(book_key: str, max_age_seconds: int = 86_400) -> list[ResearchSource]:
    """Reuse a recent, previously collected evidence bundle during provider blocks.

    The cache is evidence, not a synthetic source: URL, role, confidence and
    original collection time remain intact.  Stale or malformed records are
    deliberately ignored so a report never receives an unbounded old summary.
    """
    try:
        data = json.loads(CACHE.read_text(encoding="utf-8"))
        record = data.get(book_key) or {}
        updated_at = int(record.get("updated_at") or 0)
        if not updated_at or time.time() - updated_at > max_age_seconds:
            return []
        result = []
        for item in record.get("sources") or []:
            source = ResearchSource(**item)
            if source.url.startswith(("http://", "https://", "user-material:")):
                result.append(source)
        return result
    except (OSError, ValueError, TypeError, json.JSONDecodeError):
        return []


def bundle_key(title: str, author: str = "") -> str:
    return hashlib.sha256(f"{title}\n{author}".encode()).hexdigest()[:16]


def diagnose_material_gap(sources, coverage, lanes=()):
    """Separate collection failures, structure parsing and missing chapter text."""
    if any(row.get("status") in {"timeout", "error", "budget_exhausted"} for row in lanes):
        return {"code": "COLLECTION_INCOMPLETE", "next_step": "retry_failed_lane"}
    official = [row for row in sources if row.confidence in {"official_excerpt", "user_material"}]
    if not coverage.get("toc_count"):
        if any(re.search(r"목차|차례|CONTENTS", row.excerpt, re.I) for row in official):
            return {"code": "TOC_PARSE_FAILED", "next_step": "repair_toc_parser"}
        return {"code": "TOC_NOT_ACQUIRED", "next_step": "fetch_alternate_catalogue"}
    if not coverage.get("chapter_grounded"):
        return {"code": "CHAPTER_TEXT_MISSING", "next_step": "collect_chapter_excerpts"}
    if coverage.get("release_scope") == "partial_textbook":
        return {"code": "PARTIAL_COVERAGE", "next_step": "collect_missing_chapters"}
    return {"code": "COVERAGE_READY", "next_step": "write_verified_chapters"}
