"""Read-only, snapshot-paginated feed over the canonical ingestion ledger."""
import base64
import json
import re
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo
from bs4 import BeautifulSoup
from psycopg2.extras import RealDictCursor

_URL_TITLE_CACHE = {}
_FEED_CACHE = {}
_FEED_CACHE_TTL_SEC = 60.0
_SYMBOLS_PATH = Path(__file__).with_name("data") / "symbols.json"
_SYMBOL_ALIASES = None
_SYMBOL_TICKERS_CACHE = None


def _symbol_aliases():
    """대시보드 종목 검색과 같은 정본 사전만 화면 보정에 사용한다."""
    global _SYMBOL_ALIASES
    if _SYMBOL_ALIASES is not None:
        return _SYMBOL_ALIASES
    try:
        rows = json.loads(_SYMBOLS_PATH.read_text(encoding="utf-8"))
        if not isinstance(rows, list):
            rows = []
        aliases = {}
        for row in rows:
            if not isinstance(row, dict) or not row.get("ticker"):
                continue
            ticker = str(row["ticker"]).upper()
            for alias in row.get("aliases", []) if isinstance(row.get("aliases"), list) else []:
                alias = str(alias).strip()
                if len(alias) >= 2:
                    aliases.setdefault(alias.lower(), set()).add(ticker)
        _SYMBOL_ALIASES = aliases
    except (OSError, ValueError, TypeError):
        _SYMBOL_ALIASES = {}
    return _SYMBOL_ALIASES


def _title_ticker_correction(title, tickers):
    """제목의 정본 회사명과 추출 티커를 맞춘다.

    1) 모델이 티커 자리에 '삼성전자' 같은 정본 회사명을 넣으면, 사전에서
       이름이 유일하게 풀릴 때 그 코드로 바꾼다. 프롬프트 캐시가 되는
       모델(bolt-e4b)이 회사명을 돌려주는 경우를 화면·차트까지 살린다.
    2) 제목에 단 하나의 정본 회사명만 있고 추출 티커가 다르면 잘못된
       차트 이동을 막기 위해 제목 쪽으로 맞춘다.
    """
    supplied = []
    for token in tickers if isinstance(tickers, (list, tuple)) else []:
        if not isinstance(token, str) or not token.strip():
            continue
        resolved = _alias_to_ticker(token.strip())
        # 사전에 한글 이름을 티커로 잘못 넣은 행(예: 'SK하이닉스'→'하이닉스')은
        # 코드가 아니므로 받아들이지 않고 원래 값을 그대로 둔다.
        if not resolved or re.search(r"[가-힣]", resolved):
            resolved = token.strip().upper()
        if resolved not in supplied:
            supplied.append(resolved)
    if not title:
        return supplied
    korean_tokens = {token.lower() for token in re.findall(r"[가-힣]{2,}", title)}
    alphanumeric_tokens = {token.lower() for token in re.findall(r"[A-Za-z0-9.^=\-]{2,}", title)}
    title_tokens = korean_tokens | alphanumeric_tokens
    aliases = _symbol_aliases()
    matched = set().union(*(aliases.get(token, set()) for token in title_tokens))
    # 지수(^KS11 등) 하나만 걸린 제목으로 회사 티커를 덮어쓰지 않고,
    # 모델이 여러 종목을 나열한 경우에도 하나로 접지 않는다(정보 손실 방지).
    if len(supplied) <= 1 and len(matched) == 1 and not matched.intersection(supplied):
        single = next(iter(matched))
        if not single.startswith("^"):
            return sorted(matched)
    return supplied

def resolve_url_title(raw_title, url):
    """제목이 단순 URL인 경우 실제 기사 웹페이지의 제목을 가져와 보정"""
    if not raw_title or not raw_title.startswith(('http://', 'https://')):
        return raw_title
    # url이 t.me 링크인 경우 raw_title이 실제 기사 외부 URL임
    target_url = raw_title if raw_title.startswith(('http://', 'https://')) else url
    if not target_url or 't.me/' in target_url:
        return raw_title
    if target_url in _URL_TITLE_CACHE:
        return _URL_TITLE_CACHE[target_url]
    try:
        req = urllib.request.Request(
            target_url, 
            headers={'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64)'}
        )
        with urllib.request.urlopen(req, timeout=1.5) as resp:
            content_type = resp.headers.get('content-type', '').lower()
            if 'text/html' not in content_type:
                return raw_title
            html = resp.read(50000).decode('utf-8', errors='ignore')
            soup = BeautifulSoup(html, 'html.parser')
            og_title = soup.find('meta', property='og:title')
            extracted = None
            if og_title and og_title.get('content'):
                extracted = og_title['content'].strip()
            elif soup.title and soup.title.string:
                extracted = soup.title.string.strip()
            if extracted:
                clean_title = re.sub(r'\s+', ' ', extracted)
                _URL_TITLE_CACHE[target_url] = clean_title
                return clean_title
    except Exception:
        pass
    _URL_TITLE_CACHE[target_url] = raw_title
    return raw_title

SECTORS={'all':'전체','kr':'국내 증시','us':'미국 주식','crypto':'코인','macro':'거시경제','ai':'AI·반도체','world':'세계·정치','other':'미분류·기타'}
CTE=r"""
WITH incoming AS (
 SELECT m.id,m.content,(m.created_at AT TIME ZONE 'UTC') + interval '9 hours' AS published_at /* created_at이 실제 게시 시각보다 9시간 이르게 저장되어(2026-12-13 텔레그램 원문 대조) 화면에서 되돌린다 */,m.ingested_at AS collected_at,
 coalesce(nullif(m.channel_username,''),m.channel) AS source,m.channel_username,m.telegram_message_id,
 coalesce(nullif(cp.name, ''), nullif(m.channel_username, ''), m.channel) AS channel_name,
 encode(sha256(convert_to(coalesce(m.content,''),'UTF8')),'hex') AS exact_hash,
 CASE WHEN coalesce(m.content,'')='' THEN 'empty:'||m.id::text
 WHEN length(regexp_replace(regexp_replace(lower(m.content),'https?://\S+','','g'),'[^0-9a-z가-힣]','','g')) < 40
 THEN 'exact:'||encode(sha256(convert_to(m.content,'UTF8')),'hex')
 ELSE 'norm:'||left(regexp_replace(regexp_replace(lower(m.content),'https?://\S+|#[^\s]+|[0-9]+','','g'),'[^a-z가-힣]','','g'),120) END AS group_key
 FROM raw_messages m 
 LEFT JOIN channel_profile cp ON cp.channel_id = m.channel_id
 WHERE m.ingested_at >= %(start)s AND m.ingested_at <= %(snapshot)s
   AND NOT (m.content ~* '(CVD 구매|Powered by Material|광고문의|레퍼럴|가입링크|가입\s*이벤트|만원챌린지|전용\s*링크|파트너스\s*코드)')
   AND NOT (m.content ~* '(알림톡|익절하세요|실시간 대응|리마인드|수익 인증|오픈채팅|무료방)')
   AND length(btrim(regexp_replace(coalesce(m.content,''),'https?://\S+','','g'))) >= 16
   AND btrim(regexp_replace(coalesce(m.content,''),'[^0-9A-Za-z가-힣]','','g')) <> ''
), event_latest AS MATERIALIZED (
 SELECT DISTINCT ON (source_type,source_id) id,source_type,source_id,summary,primary_tickers,event_type,category,confidence,is_fact
 FROM events WHERE timestamp <= %(snapshot)s::timestamptz AT TIME ZONE 'UTC'
 ORDER BY source_type,source_id,timestamp DESC,id DESC
), enriched AS (
 SELECT i.*,coalesce(nullif(n.title,''),split_part(i.content,E'
',1),'제목 없는 수집 자료') AS title,
 coalesce(nullif(n.url,''), CASE WHEN i.channel_username ~ '^[A-Za-z0-9_]+$' AND i.telegram_message_id IS NOT NULL
 THEN 'https://t.me/'||i.channel_username||'/'||i.telegram_message_id::text END) AS url,
 e.summary,e.primary_tickers AS tickers,e.event_type,e.category,e.confidence,e.is_fact,
 s.priority_score,
 CASE WHEN (coalesce(e.confidence,0)>=0.72 AND e.is_fact IS TRUE AND e.event_type IS NOT NULL)
 OR coalesce(s.priority_score,0)>=91
 THEN TRUE ELSE FALSE END AS important,
 CASE WHEN coalesce(e.category,'') ILIKE '%%CRYPTO%%' OR i.content ~* '(비트코인|이더리움|블록체인|코인|토큰|가상자산|암호화폐|청산 지도|거래소|bitcoin|ethereum|crypto|BTC|ETH|비트 |비트장)' THEN 'crypto'
 WHEN i.content ~* '(반도체|인공지능|엔비디아|데이터센터|클라우드|semiconductor|artificial intelligence|NVIDIA|마이크론|하이닉스|삼성전자|양자컴퓨터|양자컴퓨팅|양자내성암호)' THEN 'ai'
 WHEN coalesce(e.category,'') ILIKE '%%MACRO%%' OR i.content ~* '(연준|통화정책|소비자물가|기준금리|금리|환율|물가|고용|실업|FOMC|GDP|CPI|인플레이션|긴축|완화|주택담보|위험가중치|아파트|부동산|재개발|토지|미등기|분양|전세|집값|공항개발|우주센터|인구구조)' THEN 'macro'
 WHEN coalesce(e.primary_tickers::text,'') ~ '(\.KS|\.KQ|A[0-9]{6})' OR i.content ~* '(코스피|코스닥|국내증시|국내 증시|유가증권시장|5천피|한국은행|원화|국내 주식)' THEN 'kr'
 WHEN coalesce(e.primary_tickers::text,'') ~ '[A-Z]{2,}' OR i.content ~* '(미국증시|미국 증시|나스닥|뉴욕증시|미국 주식|기술주|월가|실적 발표|NASDAQ|NYSE|마이크로소프트|애플|아마존|테슬라|오라클|메타|알파벳|구글)' THEN 'us'
 WHEN i.content ~* '(트럼프|푸틴|젤렌스키|우크라이나|러시아|중국|유럽|영국|이스라엘|네타냐후|정상회의|G20|전쟁|군사|정부|총리|대통령|입국 금지|제재|외교)' THEN 'world'
 ELSE 'other' END AS sector
 FROM incoming i LEFT JOIN raw_news n ON n.content_hash=i.exact_hash
 LEFT JOIN event_latest e ON e.source_type=n.source_type AND e.source_id=n.id::text
 LEFT JOIN news_event_scores s ON s.event_id=e.id AND s.computed_at<=%(snapshot)s
), ranked AS (
 SELECT *,count(*) OVER(PARTITION BY group_key) AS duplicate_count,
 row_number() OVER(PARTITION BY group_key ORDER BY collected_at DESC,id DESC) AS position FROM enriched
), representatives AS (SELECT * FROM ranked WHERE position=1)
"""

def parse_request(query,now=None):
    now=now or datetime.now(timezone.utc)
    scope=query.get('scope',['all'])[0];sector=query.get('sector',['all'])[0];sort=query.get('sort',['latest'])[0]
    channel=query.get('channel',['all'])[0]
    if scope not in {'all','key'} or sector not in SECTORS or sort not in {'latest','importance'}:raise ValueError('invalid filter')
    snapshot=datetime.fromisoformat(query.get('snapshot',[now.isoformat()])[0])
    if snapshot.tzinfo is None or snapshot>now:raise ValueError('invalid snapshot')
    if (now-snapshot).total_seconds()>172800:raise ValueError('snapshot expired')
    start=snapshot.astimezone(ZoneInfo('Asia/Seoul')).replace(hour=0,minute=0,second=0,microsecond=0)
    offset=0
    cursor=query.get('cursor',[None])[0]
    if cursor:
        if len(cursor)>2000:raise ValueError('invalid cursor')
        try:data=json.loads(base64.urlsafe_b64decode(cursor.encode()).decode())
        except Exception as exc:raise ValueError('invalid cursor') from exc
        if data['filters']!=[scope,sector,sort,channel,snapshot.isoformat()]:raise ValueError('cursor filter mismatch')
        offset=int(data['offset'])
        if not 0<=offset<=1000000:raise ValueError('invalid offset')
    return dict(start=start,snapshot=snapshot,scope=scope,sector=sector,sort=sort,channel=channel,offset=offset)


# 화면에 차트 버튼을 만들지 않는 일반 영단어/통신사 약어 (261212-81)
_TICKER_BLACKLIST = {
    'AI', 'IPO', 'NWS', 'TOKEN', 'AP', 'AFP', 'REUTERS', 'BLOOMBERG', 'ETF', 'CEO', 'CFO',
    'GDP', 'CPI', 'FOMC', 'RSI', 'MACD', 'IPO', 'USD', 'KRW', 'NEWS', 'MARKET', 'AI.', 'OPENAI',
}

def _canonical_symbols():
    """data/symbols.json의 정본 티커 집합."""
    global _SYMBOL_TICKERS_CACHE
    if _SYMBOL_TICKERS_CACHE is not None:
        return _SYMBOL_TICKERS_CACHE
    try:
        rows = json.loads(_SYMBOLS_PATH.read_text(encoding='utf-8'))
        _SYMBOL_TICKERS_CACHE = {str(r.get('ticker')).upper() for r in rows if isinstance(r, dict) and r.get('ticker')}
    except (OSError, ValueError, TypeError):
        _SYMBOL_TICKERS_CACHE = set()
    return _SYMBOL_TICKERS_CACHE


def _alias_to_ticker(value):
    aliases = _symbol_aliases()
    if isinstance(aliases, dict):
        hit = aliases.get(value.lower())
        if hit and len(hit) == 1:
            return next(iter(hit))
    return None


def _clean_tickers(tickers):
    """실제 상장 티커/보유·관심종목만 남긴다. 일반 영단어·한글 단어·통신사 약어는 버린다."""
    out = []
    symbols = _canonical_symbols()
    for raw in tickers or []:
        if not isinstance(raw, str):
            continue
        t = raw.strip().upper()
        if not t or t in _TICKER_BLACKLIST or t in out:
            continue
        if not re.fullmatch(r'[0-9A-Z.^=\-]{1,12}', t):
            continue  # 한글 단어·공백 포함 값 제거
        canonical = _alias_to_ticker(t)
        if canonical:
            t = canonical
        elif symbols and t not in symbols:
            continue  # 사전에 없는 임의 단어 차단
        if t in _TICKER_BLACKLIST or t in out:
            continue
        out.append(t)
        if len(out) >= 8:
            break
    return out


def _kst_iso(value):
    """created_at은 KST 벽시계로 저장돼 있다. UTC 표식을 붙여 9시간 어긋나 보이지 않게 한다."""
    if value is None:
        return None
    if getattr(value, 'tzinfo', None) is None:
        value = value.replace(tzinfo=ZoneInfo('Asia/Seoul'))
    return value.isoformat()


def _summary_or_empty(summary, title):
    """원문이 짧아 요약이 제목 반복이면 3줄 요약 상자를 비운다."""
    text = re.sub(r'\s+', ' ', (summary or '')).strip()
    if not text:
        return ''
    norm = lambda v: re.sub(r'[^0-9a-z가-힣]', '', v.lower())
    nt, ns = norm(title), norm(text)
    if len(text) <= 120 and (nt == ns or (nt and (nt in ns or ns in nt))):
        return ''
    if len(re.sub(r'[^0-9A-Za-z가-힣]', '', text)) < 25:
        return ''
    return text


_EMOJI_RE = re.compile(r'[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F]')
def _clean_text(value, limit=1000):
    text = _EMOJI_RE.sub('', str(value or ''))
    text = re.sub(r'#[^\s#]+', '', text)
    text = re.sub(r'https?://\S+', '', text)
    text = re.sub(r'\s+', ' ', text).strip(' -·|')
    return text[:limit]

def _fallback_summary(content, title):
    lines = [_clean_text(line, 300) for line in str(content or '').splitlines()]
    lines = [line for line in lines if len(line) >= 20]
    norm = lambda v: re.sub(r'[^0-9a-z가-힣]', '', v.lower())
    nt = norm(title)
    picked = []
    for line in lines:
        if nt and (norm(line) in nt or nt in norm(line)):
            continue
        if line not in picked:
            picked.append(line)
        if len(picked) >= 3:
            break
    if not picked and lines:
        picked = lines[:2]
    return _clean_text(' '.join(picked), 420)



_TRUST_CACHE={}
def _channel_trust(source):
    try:
        p=_SYMBOLS_PATH.parent/'news_channel_trust.json'
        stamp=p.stat().st_mtime
        if _TRUST_CACHE.get('stamp')!=stamp:
            data=json.loads(p.read_text(encoding='utf-8'))
            _TRUST_CACHE.clear();_TRUST_CACHE.update(stamp=stamp,channels=data.get('채널') or {})
        return (_TRUST_CACHE.get('channels') or {}).get(source,{}).get('믿을정도')
    except Exception:
        return None

def serialize(row):
    tickers=row.get('tickers') or []
    if not isinstance(tickers,list):tickers=[]
    title=_clean_text(str(row.get('title') or '제목 없는 수집 자료').splitlines()[0], 180) or '제목 없는 수집 자료'
    corrected_tickers = _clean_tickers(_title_ticker_correction(title, tickers))
    sector_key = row['sector']
    # 추출 또는 보정된 티커가 국내 상장사(.KS/.KQ)인 경우 국내 증시로 우선 보정
    if any(t.endswith(('.KS', '.KQ')) for t in corrected_tickers):
        sector_key = 'kr'
    return {'id':row['id'],'title':title,
        'summary':_clean_text(_summary_or_empty((row.get('summary') or '')[:1200], title) or _fallback_summary(row.get('content'), title), 600), 'url':row.get('url'), 'source':row.get('source') or '미확인',
        'channel_name':_clean_text(re.sub(r'\s*\([^)]*\)\s*$', '', str(row.get('channel_name') or row.get('source') or '미확인')), 60) or '미확인',
        'published_at':_kst_iso(row.get('published_at')),
        'collected_at':row['collected_at'].isoformat(),'tickers':corrected_tickers,
        'sector_label':SECTORS.get(sector_key, SECTORS[row['sector']]),'important':row['important'],
        'importance_reason':('확신 정도와 사실 여부, 중요도 점수 기준을 통과한 후보예요. 원문 확인이 필요합니다.') if row['important'] else '',
        'priority_score':float(row['priority_score']) if row.get('priority_score') is not None else None,
        'group_key':row['group_key'],'duplicate_count':row['duplicate_count'],'channel_trust':_channel_trust(row.get('source'))}

def get_feed(conn,query):
    import concurrent.futures
    params=parse_request(query)

    # Initial page request without cursor caching
    is_initial_page = not query.get('cursor') and params['offset'] == 0
    cache_key = None
    if is_initial_page:
        cache_key = (params['scope'], params['sector'], params['sort'], params['channel'], params['start'].isoformat())
        cached_entry = _FEED_CACHE.get(cache_key)
        now_ts = time.time()
        if cached_entry and (now_ts - cached_entry['ts'] < _FEED_CACHE_TTL_SEC):
            return cached_entry['payload']

    conn.set_session(readonly=True)
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SET LOCAL statement_timeout = '12s'")
        cur.execute(CTE+"SELECT (SELECT count(*) FROM incoming) AS collected,count(*) FILTER (WHERE important) AS important,count(*) FILTER (WHERE duplicate_count>1) AS duplicate_groups FROM representatives",params)
        stats=dict(cur.fetchone())
        # 채널 목록도 함께 반환
        cur.execute(CTE+"SELECT distinct source, channel_name FROM representatives ORDER BY channel_name", params)
        available_channels=[{'source': r['source'], 'name': r['channel_name']} for r in cur.fetchall()]
        order='priority_score DESC NULLS LAST,collected_at DESC,id DESC' if params['sort']=='importance' else 'collected_at DESC,id DESC'
        cur.execute(CTE+"SELECT * FROM representatives WHERE (%(scope)s='all' OR important) AND (%(sector)s='all' OR sector=%(sector)s) AND (%(channel)s='all' OR source=%(channel)s) ORDER BY "+order+" LIMIT 26 OFFSET %(offset)s",params)
        rows=cur.fetchall()
    next_cursor=None
    if len(rows)>25:
        next_cursor=base64.urlsafe_b64encode(json.dumps({'offset':params['offset']+25,'filters':[params['scope'],params['sector'],params['sort'],params['channel'],params['snapshot'].isoformat()]}).encode()).decode()
    items = [serialize(r) for r in rows[:25]]

    # 단순 URL 제목 병렬 보정 (동시에 최대 6개 스레드)
    url_items = [it for it in items if it['title'].startswith(('http://', 'https://'))]
    if url_items:
        with concurrent.futures.ThreadPoolExecutor(max_workers=min(len(url_items), 6)) as executor:
            future_to_item = {executor.submit(resolve_url_title, it['title'], it['url']): it for it in url_items}
            try:
                for future in concurrent.futures.as_completed(future_to_item, timeout=2.5):
                    item = future_to_item[future]
                    try:
                        item['title'] = future.result()
                    except Exception:
                        pass
            except (concurrent.futures.TimeoutError, TimeoutError):
                pass

    result = {'items':items,'next_cursor':next_cursor,'stats':stats,'channels':available_channels,
        'snapshot':params['snapshot'].isoformat(),'day':params['start'].strftime('%Y.%m.%d'),
        'grouping':'normalized_body_v1','importance_policy':'fact-event-confidence-v1',
        'classification_note':'규칙 기반 분야 분류와 기존 AI 분석을 재사용하며 사실 검증 완료를 의미하지 않습니다.'}

    if is_initial_page and cache_key:
        _FEED_CACHE[cache_key] = {'ts': time.time(), 'payload': result}
        # LRU/크기 제한 (최대 30개 항목 유지)
        if len(_FEED_CACHE) > 30:
            oldest_key = min(_FEED_CACHE.keys(), key=lambda k: _FEED_CACHE[k]['ts'])
            _FEED_CACHE.pop(oldest_key, None)

    return result

def _is_valid_group_key(key):
    """group_key 허용 형식 검사 (정규화 본문 키·정확 해시 키·빈 본문 키)."""
    if not isinstance(key, str) or not key or len(key) > 260:
        return False
    if key.startswith("exact:"):
        return len(key) == 70 and all(c in "0123456789abcdef" for c in key[6:])
    if key.startswith("empty:"):
        return key[6:].isdigit()
    if key.startswith("norm:"):
        return len(key) > 5
    return len(key) == 64 and all(c in "0123456789abcdef" for c in key)


def get_group(conn,query):
    params=parse_request(query);key=query.get('key',[''])[0]
    # group_key 형식: 'exact:<sha256 64hex>' / 'norm:<정규화 본문 200자>' / 'empty:<id>'
    # 2026-12-12 이전에는 64자 해시 단독이었으나 정규화 본문 키 도입으로 형식 검사를 넓힌다.
    if not _is_valid_group_key(key):raise ValueError('invalid group')
    params['key']=key;conn.set_session(readonly=True)
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SET LOCAL statement_timeout = '12s'")
        cur.execute(CTE+"SELECT * FROM ranked WHERE group_key=%(key)s ORDER BY collected_at DESC,id DESC LIMIT 51",params)
        rows=cur.fetchall()
    return {'items':[serialize(r) for r in rows[:50]],'truncated':len(rows)>50}
