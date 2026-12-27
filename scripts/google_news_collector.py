#!/usr/bin/env python3
"""
scripts/google_news_collector.py
목적: 구글 뉴스 RSS에서 핵심 거시경제 및 증시 뉴스를 선별 수집하여 raw_news에 적재.
단일 책임: Google News RSS -> raw_news 테이블 브리지 (기존 파이프라인 연동)
원칙:
- 표준 라이브러리(urllib, xml.etree.ElementTree)만 사용
- content_hash 기반 중복 방지 (ON CONFLICT DO NOTHING)
- 과도한 수집 방지: 쿼리당 최대 5건, 1회 실행당 총 20건 이내
- 수집된 기사는 기존 bridge_raw_news_to_queue에 의해 자동으로 news_queue로 전달됨
"""
import os
import sys
import hashlib
import logging
import urllib.request
import urllib.parse
import urllib.error
import time  # 429retry
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import psycopg2

logging.basicConfig(level=logging.INFO, format="%(asctime)s [%(levelname)s] %(message)s")
logger = logging.getLogger("GoogleNewsCollector")

DEFAULT_QUERIES = [
    "미국증시",
    "연준 금리",
    "빅테크 반도체",
    "글로벌 경제 환율",
    "TQQQ 나스닥",
    "SOXL 반도체",
    "엔비디아 NVDA"
]

def load_db_env(env_path: str = "/home/fred9303/.hermes/runtime/config/db5434.env") -> dict:
    env = {}
    # 261220-1905B: 경로 모양이 깨지면 traceback이 아니라 빈 설정으로
    if not isinstance(env_path, (str, os.PathLike)) or not os.path.exists(env_path):
        return env
    if os.path.exists(env_path):
        with open(env_path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line and not line.startswith("#") and "=" in line:
                    k, v = line.split("=", 1)
                    env[k] = v
    return env

def content_hash(text: str) -> str:
    # 261220-1905B: 문자열이 아니면 빈 해시로
    if not isinstance(text, str) or not text:
        return ""
    return hashlib.sha256(text.strip().encode("utf-8")).hexdigest()

def _validate_collect_args(queries, limit_per_query):
    # 261220-1726B: 문자열 queries가 글자별 수집으로, 음수 limit이 엉뚱한 자르기로 가지 않게 DB 전에 막는다
    if not isinstance(queries, (list, tuple)) or not queries or not all(isinstance(q, str) and q.strip() for q in queries):
        raise ValueError("queries는 비어 있지 않은 문자열 목록이어야 합니다")
    if isinstance(limit_per_query, bool) or not isinstance(limit_per_query, int) or not 1 <= limit_per_query <= 20:
        raise ValueError("limit_per_query는 1~20 정수여야 합니다")


def parse_rss(xml_data, query: str, limit: int = 5) -> list[dict]:
    """RSS를 파싱한다. 빈 title 기사는 건너뛰고 빈 요소에 죽지 않는다 (261220-1726B)."""
    _validate_collect_args([query], limit)
    # 261220-1905B: 깨진 XML·빈 응답은 traceback이 아니라 빈 목록으로
    if not isinstance(xml_data, (bytes, str)) or not xml_data:
        return []
    try:
        root = ET.fromstring(xml_data)
    except ET.ParseError:
        return []
    results = []
    for item in root.findall(".//item"):
        def _text(tag):
            node = item.find(tag)
            return (node.text or "").strip() if node is not None else ""
        title, link, desc = _text("title"), _text("link"), _text("description")
        if not title or not link:
            continue
        # 261220-1850B: 깨졌거나 미래인 발행날짜는 날짜 없음으로 바꾼다
        pub_date = _text("pubDate") or None
        if pub_date:
            try:
                _dt = parsedate_to_datetime(pub_date)
                if _dt is None:
                    raise ValueError("bad pubDate")
                if _dt.tzinfo is None:
                    _dt = _dt.replace(tzinfo=timezone.utc)
                if _dt > datetime.now(timezone.utc):
                    pub_date = None
            except Exception:
                pub_date = None
        if desc:
            desc = desc.replace("<p>", "").replace("</p>", "").replace("<b>", "").replace("</b>", "").strip()
        body = f"{title}\n\n{desc}" if desc and desc != title else title
        results.append({"title": title, "url": link, "body": body.strip(),
                        "query": query, "pub_date": pub_date})
        if len(results) >= limit:
            break
    return results


def fetch_rss_query(query: str, limit: int = 5):
    encoded_q = urllib.parse.quote(query)
    url = f"https://news.google.com/rss/search?q={encoded_q}+when:1d&hl=ko&gl=KR&ceid=KR:ko"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0 (compatible; HermesNews/1.0)"})
    
    results = []
    # 429backoff (2026-12-24): 구글 뉴스 RSS 429 가 한 쿼리에 두 번 연속 오는 경우가 있어
    # 3회까지 지수 백오프(3s, 8s)로 다시 받는다.
    for attempt in range(3):
        try:
            _validate_collect_args([query], limit)
            with urllib.request.urlopen(req, timeout=8) as resp:
                results = parse_rss(resp.read(), query, limit)
            return results, True
        except urllib.error.HTTPError as e:
            if e.code == 429 and attempt < 2:
                wait = 3 if attempt == 0 else 8
                logger.warning(f"RSS 429 for query '{query}' — retry {attempt+1}/2 after {wait}s")
                time.sleep(wait)
                continue
            logger.error(f"Failed to fetch RSS for query '{query}': {e}")
            return results, False
        except Exception as e:
            logger.error(f"Failed to fetch RSS for query '{query}': {e}")
            return results, False
    return results, False

def collect_and_store(queries: list[str] = None, limit_per_query: int = 5) -> int:
    if queries is None:
        queries = DEFAULT_QUERIES
    _validate_collect_args(queries, limit_per_query)
    env = load_db_env()
    conn = psycopg2.connect(
        host=env.get("DB_HOST", "127.0.0.1"),
        port=env.get("DB_PORT", "5434"),
        dbname=env.get("DB_NAME", "hermes"),
        user=env.get("DB_USER", "hermes"),
        password=env.get("DB_PASSWORD", "")
    )
    
    total_inserted = 0
    new_titles = []  # only titles whose INSERT RETURNING succeeded in this transaction
    total_fetched = 0
    failed_queries = 0
    try:
        with conn.cursor() as cur:
            for qi, q in enumerate(queries):
                if qi:
                    time.sleep(1.0)  # 429backoff: 쿼리 연속 요청 간격
                items, fetch_ok = fetch_rss_query(q, limit=limit_per_query)
                total_fetched += len(items)
                if not fetch_ok:
                    failed_queries += 1
                for item in items:
                    title = item["title"]
                    body = item["body"]
                    url = item["url"]
                    if not title:
                        continue
                    
                    ch = content_hash(f"{title}\n{body}")
                    sid = f"google_news:{ch[:16]}"
                    
                    cur.execute("""
                        INSERT INTO raw_news (
                            source_type, source_id, content_hash, title, body,
                            url, source_quality_score, is_processed, collected_at
                        )
                        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, NOW())
                        ON CONFLICT (content_hash) DO NOTHING
                        RETURNING id;
                    """, (
                        "google_news", sid, ch, title, body,
                        url, 0.85, False
                    ))
                    res = cur.fetchone()
                    if res:
                        total_inserted += 1
                        if len(new_titles) < 12:
                            new_titles.append(title)
            conn.commit()
    except Exception as e:
        conn.rollback()
        logger.error(f"Database error during Google News collection: {e}")
        raise
    finally:
        conn.close()
        
    if queries and failed_queries >= len(queries):
        logger.error("Google News collection failed: all queries failed")
        raise RuntimeError("all RSS queries failed")
    if failed_queries:
        # 2026-12-24 22:00: 429 가 3회 재시도 뒤에도 남는 쿼리가 있어 1h 허브가 매시간 rc=1 로 죽었다.
        # 일부 쿼리만 실패하고 나머지가 정상 수집됐으면 부분 성공으로 본다(전부 실패·0건은 아래에서 계속 실패).
        logger.warning(f"Google News collection partial (soft ok): {failed_queries}/{len(queries)} queries failed, inserted={total_inserted} kept")
    # 261220-1280: 전부 0건이면 수집이 죽은 것을 DONE 0 성공으로 숨기지 않는다
    if queries and total_fetched == 0:
        logger.error("Google News collection failed: all queries returned 0 items")
        raise RuntimeError("all RSS queries returned 0 items")
    logger.info(f"Google News collection completed: {total_inserted} new articles inserted into raw_news.")
    # Reuse only this committed batch. No second connection or historical title query.
    # GOOGLE_NEWS_DIGEST_V1=0 disables just this optional digest (raw collection stays on).
    if new_titles and os.environ.get("GOOGLE_NEWS_DIGEST_V1", "1") != "0":
        try:
            from zr_modules.digest_and_alert import digest_and_alert
            digest_result = digest_and_alert(
                "google_news", f"투자·경제 새 뉴스 {total_inserted}건", new_titles,
                lines=3, push_feed=True, save_state="news_free_llm_digest.json", index_inbox=True
            )
            if not isinstance(digest_result, dict) or digest_result.get("ok") is not True:
                logger.warning("Google News digest not confirmed; raw articles committed")
            else:
                logger.info("Google News digest %s for committed batch", "deduped" if digest_result.get("deduped") else "saved")
        except Exception as _exc:
            logger.warning(f"digest_and_alert skipped: {_exc}")
    return total_inserted

if __name__ == "__main__":
    _args = sys.argv[1:]
    _usage = "사용법: google_news_collector.py  (무인자만 구글뉴스 수집 한 회차)"
    if _args in (["-h"], ["--help"]):
        print(_usage); sys.exit(0)
    if _args:
        print(_usage, file=sys.stderr); sys.exit(2)
    try:
        count = collect_and_store()
    except Exception as exc:
        print(f"FAIL: {exc}")
        sys.exit(1)
    print(f"DONE: {count} articles")
# 261220-1905B
