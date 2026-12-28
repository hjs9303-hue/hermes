# 261227-P1-COREKIT-5HELPERS-ATOMIC30: 공용 원자적 쓰기 헬퍼(core_kit atomic_write_text/bytes) · 1초 롤백 ATOMIC_WRITE_V1=0
import os as _aw_os, sys as _aw_sys
_aw_root = _aw_os.path.dirname(_aw_os.path.abspath(__file__))
for _aw_i in range(5):
    if _aw_os.path.isdir(_aw_os.path.join(_aw_root, "zr_modules")):
        break
    _aw_root = _aw_os.path.dirname(_aw_root)
if _aw_root not in _aw_sys.path:
    _aw_sys.path.append(_aw_root)
try:
    from zr_modules.core_kit import atomic_write_text as _atomic_write_text, atomic_write_bytes as _atomic_write_bytes
except Exception:
    def _atomic_write_text(path, text, encoding="utf-8", **kw):
        with open(path, "w", encoding=encoding) as _f:
            _f.write(text)
    def _atomic_write_bytes(path, data, **kw):
        with open(path, "wb") as _f:
            _f.write(data)

try:
    import trafilatura as _traf
except Exception:
    _traf = None

def clean_html_trafilatura(html_text):
    if _traf:
        ext = _traf.extract(html_text, include_comments=False, include_tables=True)
        if ext:
            return ext
    return html_text

#!/usr/bin/env python3
"""0-token RSS harvester: YouTube / AI / invest / Busan-transit feeds.

Parses public RSS/Atom feeds only (no login, no LLM). New items (by URL
hash) are appended to a local JSONL inbox for later routing; --dry-run
parses and reports counts without writing anything.
"""
import argparse
import hashlib
import json
import os
import pathlib
import re
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

HOME = pathlib.Path.home()
STATE = HOME / ".hermes/state/rss_knowledge_harvester.json"
INBOX = HOME / ".hermes/state/rss_knowledge_inbox.jsonl"
YT_STATE = HOME / ".hermes/state/yt_rss_watch.json"
# 261221-YT-RSS1: 구독 489개 중 핵심 채널 화이트리스트(투자/공부/AI) 정본
CORE_CHANNELS = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/yt_watch_channels_core.json")
CORE_CATS = {"투자", "공부", "AI코딩", "AI"}
BRIDGE_PATH = HOME / ".hermes/scripts/knowledge_base/youtube_knowledge_bridge.py"
UA = {"User-Agent": "Mozilla/5.0 (compatible; Musewave rss-harvester/1.0)"}
ATOM = "{http://www.w3.org/2005/Atom}"
# 261224-TREASURE: 미연결 부품 배선 - structlog(구조화 로그) / tenacity(재시도)
#                      / patchright(은신 폴백) / ocrmypdf(PDF 텍스트 추출)
STRUCTLOG_LOG = HOME / ".hermes/logs/rss_harvester_structlog.jsonl"
PDF_CACHE_DIR = HOME / ".hermes/state/rss_pdf_cache"
MAX_PDF_BYTES = 15 * 1024 * 1024
MAX_PDF_OCR_PER_RUN = 2
_PATCHRIGHT_BUDGET = {"left": 3}
# 261224-TREASURE2: 미연결 부품 2차 배선
#   defusedxml(XML 안전 파싱) / aiohttp(피드 병렬수집) / beautifulsoup4+lxml(HTML 메타)
#   / readability-lxml+markdownify(본문 MD) / htmldate(발행일) / dateparser(날짜 ISO)
#   / courlan+tld(URL 정규화·도메인) / orjson(고속 JSON) / pydantic(항목 검증)
#   / filelock(상태파일 잠금) / pikepdf+pdfminer+PyPDF2(PDF 텍스트층)
#   / python-magic(MIME 확인) / magika(피드 위장 HTML 차단) / protego(robots.txt)
MAX_ARTICLE_PER_RUN = 3
ARTICLE_MAX_BYTES = 2 * 1024 * 1024
_MAGIKA = {"m": None}
_ROBOTS_CACHE = {}


def _harvester_log(event, **fields):
    """structlog 구조화 로그를 JSONLines 파일에만 남긴다(stdout의 JSON 출력 보호)."""
    try:
        import structlog
        STRUCTLOG_LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(STRUCTLOG_LOG, "a", encoding="utf-8") as fh:
            log = structlog.wrap_logger(
                structlog.PrintLogger(fh),
                processors=[
                    structlog.processors.add_log_level,
                    structlog.processors.TimeStamper(fmt="iso"),
                    structlog.processors.JSONRenderer(ensure_ascii=False, default=str),
                ],
            )
            log.info(event, **fields)
    except Exception:
        return False
    return True


def _http_get_once(url, timeout=20):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def _secure_xml_root(data):
    """defusedxml로 DTD/엔티티 폭탄(XXE)을 막고 XML을 파싱한다(없으면 표준 ElementTree)."""
    try:
        from defusedxml import ElementTree as safe_et
        return safe_et.fromstring(data)
    except ImportError:
        return ET.fromstring(data)


def looks_like_feed(data):
    """magika로 응답이 HTML 차단 페이지가 아닌 실제 피드인지 확인한다."""
    head = data[:4096]
    if b"<rss" in head or b"<feed" in head or b"<rdf:RDF" in head:
        return True
    try:
        from magika import Magika
        if _MAGIKA["m"] is None:
            _MAGIKA["m"] = Magika()
        label = _MAGIKA["m"].identify_bytes(head).output.label
        return label not in ("html", "php", "javascript")
    except Exception:
        return True


def async_fetch_feeds(urls, timeout=20):
    """aiohttp로 피드 여러 개를 동시에 내려받는다. 실패 주소는 비워 두어 동기 fetch()가 이어 받는다."""
    try:
        import aiohttp
    except ImportError:
        return {}
    import asyncio

    async def _collect():
        found = {}
        timeout_cfg = aiohttp.ClientTimeout(total=timeout)
        connector = aiohttp.TCPConnector(limit=8)
        async with aiohttp.ClientSession(headers=UA, connector=connector, timeout=timeout_cfg) as session:
            async def _one(u):
                try:
                    async with session.get(u) as resp:
                        if resp.status >= 400:
                            return u, b""
                        if int(resp.headers.get("Content-Length") or 0) > 8 * 1024 * 1024:
                            return u, b""
                        body = await resp.read()
                        return u, body if len(body) <= 8 * 1024 * 1024 else b""
                except Exception:
                    return u, b""

            for u, body in await asyncio.gather(*[_one(u) for u in dict.fromkeys(urls)]):
                if body and looks_like_feed(body):
                    found[u] = body
        return found

    try:
        return asyncio.run(_collect())
    except Exception as exc:
        _harvester_log("async_fetch_failed", error=type(exc).__name__)
        return {}


def fetch_curl_cffi(url, timeout=20):
    """curl_cffi(chrome TLS 지문)로 피드를 가져온다. urllib이 막힐 때 patchright보다 가볍다."""
    from curl_cffi import requests as creq
    resp = creq.get(url, impersonate="chrome", timeout=timeout)
    if resp.status_code != 200:
        raise RuntimeError(f"curl_cffi_http_{resp.status_code}")
    return resp.content


def canonical_url_info(url):
    """courlan으로 추적 파라미터를 떼어 정규화하고 tld로 등록 도메인을 뽑는다."""
    info = {"canonical_url": url, "domain": "", "fld": ""}
    try:
        from courlan import clean_url
        from tld import get_fld
    except ImportError:
        return info
    try:
        cleaned = clean_url(url)
        if cleaned:
            info["canonical_url"] = cleaned
    except Exception:
        pass
    try:
        info["domain"] = (urllib.parse.urlparse(info["canonical_url"]).hostname or "").lower()
    except Exception:
        pass
    try:
        fld = get_fld(info["canonical_url"], fail_silently=True)
        if fld:
            info["fld"] = str(fld).lower()
    except Exception:
        pass
    return info


def normalize_published(value):
    """RSS/Atom의 제각각인 발행일을 ISO 8601(한국시간 기준)로 통일한다."""
    if not value:
        return ""
    try:
        from dateparser import parse as dp_parse
        dt = dp_parse(str(value), settings={"TIMEZONE": "Asia/Seoul",
                                           "RETURN_AS_TIMEZONE_AWARE": True})
        return dt.isoformat() if dt else ""
    except Exception:
        return ""


def fast_json_dumps(obj):
    """orjson으로 빠르게 직렬화한다(없으면 표준 json)."""
    try:
        import orjson
        return orjson.dumps(obj).decode("utf-8")
    except Exception:
        return json.dumps(obj, ensure_ascii=False)


def validate_harvest_items(rows):
    """pydantic으로 수집 항목 스키마(title/url/category/hash)를 검증해 불량을 걸러낸다."""
    try:
        from pydantic import BaseModel, Field, ValidationError
    except ImportError:
        return rows

    class HarvestItem(BaseModel):
        model_config = {"extra": "allow"}
        title: str = Field(min_length=1)
        url: str = Field(pattern=r"^https?://")
        category: str = Field(min_length=1)
        hash: str = Field(min_length=32)

    valid, dropped = [], 0
    for row in rows:
        try:
            valid.append(HarvestItem.model_validate(row).model_dump())
        except ValidationError:
            dropped += 1
    if dropped:
        _harvester_log("item_schema_dropped", count=dropped)
    return valid


# 261228 mealkit4 — review6 idea_source23 후보 선별 훅(관찰 전용 · 기본 OFF: IDEA_TRIAGE_HOOK_V1=1 · 롤백 IDEA_TRIAGE_HOOK_V1=0)
def _idea_triage_observe(url, raw, category, agg):
    """이미 수집한 원문(raw)만 idea_triage로 선별해 agg['triage']에 상태·후보 수만 남긴다(수집·저장 변경 0)."""
    if os.environ.get("IDEA_TRIAGE_HOOK_V1", "0") != "1" or not isinstance(raw, (bytes, bytearray)):
        return
    try:
        import importlib.util
        d = pathlib.Path(__file__).resolve().parent / "codepack_modules/review6_261228/idea_source23_v1"
        spec = importlib.util.spec_from_file_location("_idea_triage_review6", d / "idea_triage.py")
        mod = importlib.util.module_from_spec(spec); spec.loader.exec_module(mod)
        reg = json.loads((d / "source_registry.review.json").read_text(encoding="utf-8"))
        sid = next((k for k, v in reg.items() if v.get("origin") == url), None)
        if not sid:
            return
        fmt = "atom" if b"<feed" in bytes(raw)[:2048] else "rss"
        res = mod.triage(bytes(raw), fmt, reg, sid, ["queue", "cache", "quality"],
                         enabled=os.environ.get("IDEA_TRIAGE_ENABLED", "0") == "1", budget_ms=1000)
        agg["triage"] = {"source_id": sid, "status": res.get("status"), "reason": res.get("reason"),
                         "candidate": int((res.get("counts") or {}).get("candidate", 0))}
    except Exception as exc:
        agg["triage"] = {"status": "ERROR", "error": type(exc).__name__}


def robots_allowed(url, timeout=5):
    """protego로 robots.txt를 확인해 기사 페이지 수집 예절을 지킨다(호스트별 1회 캐시)."""
    try:
        from protego import Protego
        parsed = urllib.parse.urlparse(url)
        host = f"{parsed.scheme}://{parsed.netloc}"
        if host not in _ROBOTS_CACHE:
            robots_txt = ""
            try:
                req = urllib.request.Request(host + "/robots.txt", headers=UA)
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    robots_txt = resp.read(200000).decode("utf-8", errors="ignore")
            except Exception:
                robots_txt = ""
            _ROBOTS_CACHE[host] = Protego.parse(robots_txt) if robots_txt else None
        rp = _ROBOTS_CACHE[host]
        return True if rp is None else bool(rp.can_fetch(url, "MusewaveRSS"))
    except Exception:
        return True


def extract_article(html_text, url=""):
    """기사 HTML에서 제목·발행일·본문 마크다운을 뽑는다(bs4+lxml, readability, markdownify, htmldate, trafilatura)."""
    out = {"article_title": "", "article_md": "", "published_hint": ""}
    if not html_text or len(html_text) < 64:
        return out
    try:
        from bs4 import BeautifulSoup
        soup = BeautifulSoup(html_text, "lxml")
        og = soup.find("meta", attrs={"property": "og:title"})
        title_tag = soup.find("title")
        og_text = (og.get("content") or "") if og else ""
        out["article_title"] = (og_text or (title_tag.get_text(strip=True) if title_tag else "")).strip()[:200]
    except Exception:
        pass
    try:
        from htmldate import find_date
        out["published_hint"] = (find_date(html_text) or "").strip()[:40]
    except Exception:
        pass
    try:
        from readability import Document
        from markdownify import markdownify as to_md
        doc = Document(html_text)
        body = to_md(doc.summary() or "", heading_style="ATX")
        out["article_md"] = " ".join(body.split())[:4000]
        if not out["article_title"]:
            out["article_title"] = (doc.short_title() or "").strip()[:200]
    except Exception:
        pass
    if len(out["article_md"]) < 80:
        try:
            extracted = clean_html_trafilatura(html_text) or ""
            out["article_md"] = " ".join(extracted.split())[:4000]
        except Exception:
            pass
    return out


def enrich_article_items(fresh, limit=MAX_ARTICLE_PER_RUN):
    """새 항목의 기사 링크에서 제목·발행일·본문 마크다운을 뽑아 붙인다(0토큰, robots 존중)."""
    done = 0
    for row in fresh:
        if done >= limit:
            break
        url = row.get("url") or ""
        if not url.startswith(("http://", "https://")) or is_pdf_url(url):
            continue
        if str(row.get("category", "")).startswith("youtube:") or "youtube.com" in url or "youtu.be" in url:
            continue
        if not robots_allowed(url):
            _harvester_log("article_robots_blocked", url=url)
            continue
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=15) as resp:
                ctype = (resp.headers.get("Content-Type") or "").lower()
                data = resp.read(ARTICLE_MAX_BYTES + 1)
            looks_html = ("html" in ctype or b"<html" in data[:512].lower()
                          or b"<!doctype" in data[:64].lower())
            if len(data) > ARTICLE_MAX_BYTES or not looks_html:
                continue
            info = extract_article(data.decode("utf-8", errors="ignore"), url)
            if len(info.get("article_md", "")) >= 80:
                row["article_md"] = info["article_md"]
                if info.get("article_title"):
                    row["article_title"] = info["article_title"]
                if info.get("published_hint") and not row.get("published_iso"):
                    row["published_iso"] = info["published_hint"]
                done += 1
                _harvester_log("article_enriched", url=url, chars=len(row["article_md"]))
        except Exception as exc:
            md = fetch_stealth_curl_cffi(url)
            if len(md) >= 80:
                row["article_md"] = md[:4000]
                done += 1
                _harvester_log("article_curl_cffi_ok", url=url, chars=len(md))
            else:
                _harvester_log("article_skip", url=url, error=type(exc).__name__)
    return done


def sniff_pdf_mime(data):
    """python-magic으로 실제 파일 형식을 확인한다(위장 HTML 차단)."""
    try:
        import magic
        return (magic.from_buffer(data[:4096], mime=True) or "").lower()
    except Exception:
        return ""


def extract_pdf_text_layer(pdf_bytes, max_chars=4000):
    """pikepdf로 PDF를 검증하고 pdfminer·PyPDF2로 텍스트층을 읽는다. 텍스트가 있으면 OCR을 건너뛴다."""
    import io
    pages = 0
    try:
        import pikepdf
        with pikepdf.open(io.BytesIO(pdf_bytes)) as pdf:
            pages = len(pdf.pages)
    except Exception:
        return "", 0
    try:
        from pdfminer.high_level import extract_text
        text = extract_text(io.BytesIO(pdf_bytes)) or ""
    except Exception:
        text = ""
    text = " ".join(text.split())[:max_chars]
    if len(text) < 40:
        try:
            from PyPDF2 import PdfReader
            reader = PdfReader(io.BytesIO(pdf_bytes))
            alt = " ".join((pg.extract_text() or "") for pg in reader.pages[:5])
            alt = " ".join(alt.split())[:max_chars]
            if len(alt) > len(text):
                text = alt
        except Exception:
            pass
    return text, pages


def fetch_stealth_patchright(url, timeout_ms=25000):
    """urllib이 막힌 피드를 은신 브라우저(patchright)로 대신 읽는다."""
    from patchright.sync_api import sync_playwright
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        try:
            page = browser.new_page()
            resp = page.goto(url, wait_until="domcontentloaded", timeout=timeout_ms)
            if resp is None or resp.status >= 400:
                raise RuntimeError(f"patchright_http_{getattr(resp, 'status', 'none')}")
            return resp.body()
        finally:
            browser.close()


def is_pdf_url(url):
    try:
        return urllib.parse.urlparse(url or "").path.lower().endswith(".pdf")
    except Exception:
        return False


def ocr_pdf_to_text(pdf_path=None, pdf_bytes=None, max_chars=4000, timeout=120):
    """ocrmypdf(0토큰)로 스캔 PDF에 OCR 텍스트층을 만들고 sidecar 본문을 돌려준다."""
    import subprocess
    import tempfile
    with tempfile.TemporaryDirectory(prefix="rss_ocr_") as td:
        if pdf_bytes is not None:
            src = pathlib.Path(td) / "in.pdf"
            _atomic_write_bytes(src, pdf_bytes)
        elif pdf_path:
            src = pathlib.Path(pdf_path)
        else:
            return ""
        sidecar = pathlib.Path(td) / "sidecar.txt"
        out_pdf = pathlib.Path(td) / "out.pdf"
        env = dict(os.environ, TMPDIR="/tmp")
        try:
            subprocess.run(
                ["ocrmypdf", "--force-ocr", "--sidecar", str(sidecar),
                 "-l", "kor+eng", str(src), str(out_pdf)],
                capture_output=True, text=True, timeout=timeout, env=env,
            )
        except Exception as exc:
            _harvester_log("pdf_ocr_error", error=type(exc).__name__)
            return ""
        if not sidecar.exists():
            return ""
        return sidecar.read_text(encoding="utf-8", errors="ignore").strip()[:max_chars]


def enrich_pdf_items(fresh, limit=MAX_PDF_OCR_PER_RUN):
    """새 RSS 항목 중 PDF 직링크만 내려받아 ocrmypdf로 본문 텍스트를 붙인다."""
    done = 0
    for row in fresh:
        if done >= limit:
            break
        if not is_pdf_url(row.get("url")):
            continue
        try:
            req = urllib.request.Request(row["url"], headers=UA)
            with urllib.request.urlopen(req, timeout=20) as resp:
                ctype = (resp.headers.get("Content-Type") or "").lower()
                data = resp.read(MAX_PDF_BYTES + 1)
            mime = sniff_pdf_mime(data)
            if len(data) > MAX_PDF_BYTES or (mime and mime != "application/pdf"
                                              and "pdf" not in ctype and not data.startswith(b"%PDF")):
                continue
            PDF_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            _atomic_write_bytes(PDF_CACHE_DIR / (row["hash"][:16] + ".pdf"), data)
            text, pages = extract_pdf_text_layer(data)
            if len(text) >= 200:
                _harvester_log("pdf_text_layer_ok", pages=pages, chars=len(text))
            else:
                text = ocr_pdf_to_text(pdf_bytes=data)
            if text:
                row["pdf_text"] = text
                _atomic_write_text(PDF_CACHE_DIR / (row["hash"][:16] + ".txt"), text)
            done += 1
            _harvester_log("pdf_ocr_item", title=str(row.get("title", ""))[:120], chars=len(text))
        except Exception as exc:
            _harvester_log("pdf_ocr_skip", url=row.get("url", ""), error=type(exc).__name__)
    return done


def _channel_id_cache(state_path=YT_STATE):
    try:
        data = json.loads(pathlib.Path(state_path).read_text(encoding="utf-8"))
        cache = data.get("channel_ids", {}) if isinstance(data, dict) else {}
        return cache if isinstance(cache, dict) else {}
    except Exception:
        return {}


def youtube_feed_url():
    """Reuse the channel_id cache built by yt_rss_watch.py (no re-resolve)."""
    for cid in _channel_id_cache().values():
        if isinstance(cid, str) and cid.strip():
            return f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}"
    return None


def youtube_feeds(core_path=CORE_CHANNELS, state_path=YT_STATE):
    """261221-YT-RSS1: 핵심 채널(투자/공부/AI) 전부의 공식 RSS 목록.

    채널 명단은 yt_watch_channels_core.json 화이트리스트만 쓰고(음악/일상
    제외), channel_id는 yt_rss_watch 캐시를 재사용한다(재탐색 0회).
    반환: [(카테고리, RSS주소, 채널명), ...]
    """
    try:
        channels = json.loads(pathlib.Path(core_path).read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(channels, list):
        return []
    cache = _channel_id_cache(state_path)
    rows, seen_cid = [], set()
    for ch in channels:
        if not isinstance(ch, dict) or ch.get("cat") not in CORE_CATS:
            continue
        cid = ch.get("channel_id") or cache.get(ch.get("url", ""))
        if not isinstance(cid, str) or not re.fullmatch(r"UC[\w-]{20,}", cid.strip()):
            continue
        cid = cid.strip()
        if cid in seen_cid:
            continue
        seen_cid.add(cid)
        rows.append((f"youtube:{ch['cat']}",
                     f"https://www.youtube.com/feeds/videos.xml?channel_id={cid}",
                     str(ch.get("title", ""))))
    return rows


def yt_due(force=False, hour=None):
    """유튜브 감시는 기존 시간당 루틴 안에서 하루 2회만 돈다(새 타이머 금지)."""
    if force:
        return True
    try:
        hours = {int(x) for x in os.environ.get("YT_RSS_HOURS", "7,19").split(",") if x.strip()}
    except ValueError:
        hours = {7, 19}
    return (time.localtime().tm_hour if hour is None else hour) in hours


def yt_rss_sync_enabled():
    """롤백 스위치: YT_RSS_SYNC=1 일 때만 지식브리지로 넘긴다(기본 꺼짐)."""
    return os.environ.get("YT_RSS_SYNC", "0").strip() == "1"


# 261228 구조개선-7: 0토큰 보물창고 피드 6종(Show HN·Reddit 3곳·Simon Willison·GitHub Trending).
#   1초 롤백: TREASURE_FEEDS_V1=0 → 추가 6종만 빠지고 기존 피드는 그대로.
TREASURE_FEEDS = [
    ("showhn", "https://hnrss.org/show?points=30", ""),
    ("reddit_selfhosted", "https://www.reddit.com/r/selfhosted/top/.rss?t=week", ""),
    ("reddit_homelab", "https://www.reddit.com/r/homelab/top/.rss?t=week", ""),
    ("reddit_localllama", "https://www.reddit.com/r/LocalLLaMA/top/.rss?t=week", ""),
    ("simonwillison", "https://simonwillison.net/atom/everything/", ""),
    ("gh_trending", "https://mshibanami.github.io/GitHubTrendingRSS/daily/python.xml", ""),
]


def treasure_feeds_enabled():
    """보물창고 피드 6종 스위치(기본 ON). 1초 롤백: TREASURE_FEEDS_V1=0."""
    return os.environ.get("TREASURE_FEEDS_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def feeds(force_yt=False):
    gnews = "https://news.google.com/rss/search?" + urllib.parse.urlencode(
        {"q": "부산교통공사", "hl": "ko", "gl": "KR", "ceid": "KR:ko"})
    rows = [
        ("ai", "https://news.hada.io/rss", ""),
        ("invest", "https://feeds.finance.yahoo.com/rss/2.0/headline?s=%5EKS11&region=US&lang=en-US", ""),
        ("bugyogong", gnews, ""),
    ]
    if treasure_feeds_enabled():
        rows = rows + list(TREASURE_FEEDS)
    if yt_due(force_yt):
        rows = youtube_feeds() + rows
    return rows


def fetch(url, timeout=20):
    """tenacity(지수 백오프) → curl_cffi(TLS 지문) → patchright(은신 브라우저) 순으로 폴백한다."""
    last = None
    try:
        return retry_fetch_tenacity(_http_get_once)(url, timeout)
    except Exception as exc:
        last = exc
        _harvester_log("feed_fetch_urllib_failed", url=url, error=type(exc).__name__)
    try:
        data = fetch_curl_cffi(url, timeout=timeout)
        _harvester_log("feed_fetch_curl_cffi_ok", url=url, bytes=len(data))
        return data
    except Exception as exc:
        _harvester_log("feed_fetch_curl_cffi_failed", url=url, error=type(exc).__name__)
    if _PATCHRIGHT_BUDGET["left"] > 0:
        _PATCHRIGHT_BUDGET["left"] -= 1
        try:
            data = fetch_stealth_patchright(url)
            _harvester_log("feed_fetch_patchright_ok", url=url, bytes=len(data))
            return data
        except Exception as exc:
            _harvester_log("feed_fetch_patchright_failed", url=url, error=type(exc).__name__)
    _harvester_log("feed_fetch_failed", url=url, error=type(last).__name__ if last else "unknown")
    raise last


def _valid_limit(limit):
    return isinstance(limit, int) and not isinstance(limit, bool) and 1 <= limit <= 50


def load_seen():
    # 261220-1733B: 깨진 seen을 빈 값으로 초기화해 중복 수집·덮어쓰지 않는다
    if not STATE.exists():
        return set()
    data = json.loads(STATE.read_text(encoding="utf-8"))
    if not isinstance(data, dict) or not isinstance(data.get("seen"), list) \
            or not all(isinstance(x, str) for x in data["seen"]):
        raise ValueError("seen 상태파일 모양이 깨졌어요")
    return set(data["seen"])


def parse(data, limit):
    if not _valid_limit(limit):
        raise ValueError("limit은 1~50 정수여야 합니다")
    root = _secure_xml_root(data)
    items = []
    for e in root.iter():
        if e.tag not in ("item", ATOM + "entry"):
            continue
        title = link = published = video_id = ""
        for child in e:
            tag = child.tag.replace(ATOM, "")
            if tag == "videoId" or tag.endswith("}videoId"):
                video_id = (child.text or "").strip()
            elif tag == "title":
                title = (child.text or "").strip()
            elif tag == "link":
                link = (child.get("href") or child.text or "").strip()
            elif tag in ("pubDate", "published", "updated"):
                published = (child.text or "").strip()
        if title and link:
            if not video_id:
                m = re.search(r"[?&]v=([\w-]{6,})", link)
                video_id = m.group(1) if m else ""
            item = {"title": title, "url": link, "published": published}
            if video_id:
                item["video_id"] = video_id
            items.append(item)
        if len(items) >= limit:
            break
    return items



def fetch_transcript(video_id, cap=20000):
    """새 영상일 때만 자막을 가져온다(0토큰, youtube-transcript-api)."""
    from youtube_transcript_api import YouTubeTranscriptApi
    try:
        fetched = YouTubeTranscriptApi().fetch(video_id, languages=["ko", "en"])
        text = " ".join(getattr(s, "text", "") or "" for s in fetched)
    except Exception:
        rows = YouTubeTranscriptApi.get_transcript(video_id, languages=["ko", "en"])
        text = " ".join(r.get("text", "") for r in rows)
    return text.strip()[:cap]


def _bridge_fn():
    if str(HOME / ".hermes") not in sys.path:
        sys.path.insert(0, str(HOME / ".hermes"))
    import importlib.util
    spec = importlib.util.spec_from_file_location("youtube_knowledge_bridge", BRIDGE_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod.save_youtube_asset_to_knowledge


def sync_to_bridge(fresh, limit=None, bridge_fn=None, transcript_fn=None):
    """261221-YT-RSS1: 새 핵심채널 영상의 자막을 지식브리지에 분배한다.

    한 번에 최대 limit건(기본 3, 상한 10)만 넘겨 폭주를 막고, 실패해도
    인박스 기록은 남아 있어 영상이 사라지지 않는다.
    """
    if limit is None:
        try:
            limit = int(os.environ.get("YT_RSS_SYNC_LIMIT", "3"))
        except ValueError:
            limit = 3
    limit = max(0, min(limit, 10))
    items = [r for r in fresh
             if str(r.get("category", "")).startswith("youtube:") and r.get("video_id")][:limit]
    out = {"attempted": len(items), "ok": 0, "failed": 0, "skipped": 0}
    if not items:
        return out
    bridge_fn = bridge_fn or _bridge_fn()
    transcript_fn = transcript_fn or fetch_transcript
    for r in items:
        try:
            transcript = transcript_fn(r["video_id"])
            if len(transcript) < 50:
                out["skipped"] += 1
                continue
            res = bridge_fn(video_id=r["video_id"], url=r["url"], title=r["title"],
                            transcript_text=transcript, summary="",
                            tags=["youtube", r["category"].split(":", 1)[-1]],
                            source="yt_rss_sync")
            if isinstance(res, dict) and res.get("error"):
                out["failed"] += 1
            else:
                out["ok"] += 1
        except Exception:
            out["failed"] += 1
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force-yt", action="store_true", help="시간 게이트 무시하고 유튜브 핵심채널도 확인")
    def _limit(v):
        try:
            n = int(v)
        except ValueError:
            raise argparse.ArgumentTypeError("--limit은 숫자여야 합니다")
        if not _valid_limit(n):
            raise argparse.ArgumentTypeError("--limit은 1~50 사이여야 합니다")
        return n
    ap.add_argument("--limit", type=_limit, default=10)
    args = ap.parse_args()

    try:
        seen = load_seen()
    except Exception as exc:
        print(json.dumps({"dry_run": args.dry_run, "ok": False,
                          "error": f"seen 상태파일 깨짐, 수집하지 않음: {exc}"},
                         ensure_ascii=False))
        return 1

    summary, fresh = {}, []
    feed_list = feeds(args.force_yt)
    prefetched = async_fetch_feeds([u for _, u, _ in feed_list]) if len(feed_list) > 1 else {}
    seen_canon = set()
    for category, url, channel in feed_list:
        feed_limit = min(args.limit, 3) if category.startswith("youtube:") else args.limit
        try:
            raw = prefetched.get(url) or fetch(url)
            items = parse(raw, feed_limit)
        except Exception as exc:
            agg = summary.setdefault(category, {"ok": True, "count": 0, "new": 0, "channels": 0, "first": ""})
            agg["channels"] += 1
            agg["failed_channels"] = agg.get("failed_channels", 0) + 1
            agg["error"] = type(exc).__name__
            continue
        new = [i for i in items
                if hashlib.sha256(i["url"].encode()).hexdigest() not in seen]
        agg = summary.setdefault(category, {"ok": True, "count": 0, "new": 0, "channels": 0, "first": ""})
        agg["count"] += len(items); agg["new"] += len(new); agg["channels"] += 1
        _idea_triage_observe(url, raw, category, agg)   # 261228 mealkit4 — IDEA_TRIAGE_HOOK_V1=0 기본 OFF
        if not agg["first"] and items:
            agg["first"] = items[0]["title"][:80]
        for i in new:
            info = canonical_url_info(i["url"])
            canon = info["canonical_url"] or i["url"]
            if canon in seen_canon:
                continue
            seen_canon.add(canon)
            row = {"category": category, **i,
                   "hash": hashlib.sha256(i["url"].encode()).hexdigest(),
                   "canonical_url": info["canonical_url"],
                   "domain": info["domain"], "fld": info["fld"]}
            published_iso = normalize_published(i.get("published"))
            if published_iso:
                row["published_iso"] = published_iso
            if channel:
                row["channel"] = channel
            fresh.append(row)

    fresh = validate_harvest_items(fresh)

    if not args.dry_run and fresh:
        try:
            enrich_pdf_items(fresh)
        except Exception as exc:
            _harvester_log("pdf_enrich_error", error=type(exc).__name__)
        try:
            enrich_article_items(fresh)
        except Exception as exc:
            _harvester_log("article_enrich_error", error=type(exc).__name__)

    if not args.dry_run and fresh:
        try:
            from filelock import FileLock
            lock_ctx = FileLock(str(STATE) + ".lock", timeout=30)
        except ImportError:
            import contextlib
            lock_ctx = contextlib.nullcontext()
        with lock_ctx:
            INBOX.parent.mkdir(parents=True, exist_ok=True)
            with INBOX.open("a", encoding="utf-8") as fh:
                for row in fresh:
                    fh.write(fast_json_dumps(row) + "\n")
            seen.update(r["hash"] for r in fresh)
            tmp = STATE.with_suffix(".json.tmp")
            _atomic_write_text(tmp, fast_json_dumps({"seen": sorted(seen)[-5000:]}))
            tmp.replace(STATE)

    # 카테고리 판정: 채널 전부가 실패했을 때만 그 카테고리를 실패로 본다
    for v in summary.values():
        v["ok"] = v.get("failed_channels", 0) < max(v.get("channels", 1), 1) and v["count"] > 0
    sync_info = {"enabled": yt_rss_sync_enabled()}
    if sync_info["enabled"] and not args.dry_run:
        try:
            sync_info.update(sync_to_bridge(fresh))
        except Exception as exc:
            sync_info.update({"attempted": 0, "ok": 0, "failed": 1, "error": type(exc).__name__})
    print(json.dumps({"dry_run": args.dry_run, "feeds": summary,
                      "fresh": len(fresh), "yt_rss_sync": sync_info}, ensure_ascii=False))
    # 261220-1733B: 피드가 3개뿐이어도 있는 피드 전부 성공이면 성공이다
    # 261228 구조개선-7 TREASURE_FEEDS_SOFT_OK: 보물창고 6종(Reddit 429 등 외부 차단)은
    #   best-effort — 기존 피드가 모두 성공하고 보물창고 중 하나라도 성공하면 성공.
    #   전부 실패하면 실패(exit 1). TREASURE_FEEDS_V1=0 이면 종전 판정 그대로.
    _tcats = {c for c, _, _ in TREASURE_FEEDS} if treasure_feeds_enabled() else set()
    _base_ok = all(v["ok"] for k, v in summary.items() if k not in _tcats)
    _treasure_ok = (not _tcats) or any(summary.get(c, {}).get("ok") for c in _tcats)
    feeds_ok = bool(summary) and _base_ok and _treasure_ok
    sync_ok = not (sync_info["enabled"] and sync_info.get("attempted", 0) > 0
                   and sync_info.get("ok", 0) == 0 and sync_info.get("failed", 0) > 0)
    _harvester_log("harvest_summary", dry_run=args.dry_run, fresh=len(fresh),
                   feeds_ok=feeds_ok, sync_ok=sync_ok)
    return 0 if feeds_ok and sync_ok else 1


def karakeep_push_bookmark(url, title='', api_key=''):
    try:
        import json, urllib.request
        hdrs = {'Content-Type': 'application/json'}
        if api_key: hdrs['Authorization'] = f'Bearer {api_key}'
        req = urllib.request.Request('http://127.0.0.1:18118/api/v1/bookmarks', data=json.dumps({'type':'link','url':url,'title':title}).encode(), headers=hdrs, method='POST')
        with urllib.request.urlopen(req, timeout=5) as r:
            return r.status in (200, 201)
    except Exception:
        return False


def convert_to_md_markitdown(file_path):
    try:
        from markitdown import MarkItDown
        res = MarkItDown().convert(str(file_path))
        return res.text_content or ''
    except Exception:
        return ''


def fetch_stealth_curl_cffi(url, timeout=8):
    """curl_cffi+readability+markdownify로 기사 본문을 마크다운으로 가져온다(urllib 실패 시 폴백)."""
    try:
        from curl_cffi import requests as creq
        from readability import Document
        from markdownify import markdownify as to_md
        r = creq.get(url, impersonate='chrome', timeout=timeout)
        if r.status_code != 200:
            return ''
        doc = Document(r.text)
        body = to_md(doc.summary() or "", heading_style="ATX")
        return (f"# {doc.short_title()}\n\n" + " ".join(body.split()))[:4000]
    except Exception:
        return ''


def retry_fetch_tenacity(fn, attempts=3):
    """tenacity 지수 백오프 + structlog 재시도 기록 (fetch()가 실제로 호출)."""
    from tenacity import retry, stop_after_attempt, wait_exponential
    state = {"n": 0}

    def _once(*a, **kw):
        state["n"] += 1
        try:
            return fn(*a, **kw)
        except Exception as exc:
            _harvester_log("feed_fetch_retry", url=str(a[0]) if a else "",
                           attempt=state["n"], error=type(exc).__name__)
            raise

    return retry(stop=stop_after_attempt(attempts),
                 wait=wait_exponential(multiplier=1.5, min=1, max=6),
                 reraise=True)(_once)


def summarize_harvested_cerebras(text: str) -> str:
    from free_llm_helper import summarize_3lines_cerebras
    return summarize_3lines_cerebras(text)


if __name__ == "__main__":
    # 261224-TREASURE: 중간에 있던 main 가드를 파일 끝으로 옮겼다.
    # 예전엔 이 줄 위에서 raise SystemExit(main())가 먼저 실행돼
    # 아래쪽 헬퍼(tenacity 재시도·patchright 폴백 등)가 정의되기 전에 돌았다.
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
