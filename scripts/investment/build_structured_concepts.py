#!/usr/bin/env python3
"""
150개 투자 개념 → 구조화 정본 후보
각 항목: name / definition / primary_type / tags / relation_candidates
"""
import json, re
from pathlib import Path
from collections import Counter

BASE = Path('/home/fred9303/.hermes/nas_learnings')
src = BASE / 'concepts' / 'investment_concepts_latest.json'
out = BASE / 'concepts' / 'investment_concepts_150_structured.json'

obj = json.loads(src.read_text(encoding='utf-8'))
concepts = obj.get('concepts', [])

# Practical tag dictionary based on actual 150-doc term frequencies
TAG_RULES = [
    ('fed', ['fed','federal reserve','powell','파월','연준','연방준비은행','fomc']),
    ('monetary_policy', ['monetary policy','금리','rate','rates','interest','yield curve','term premium','정책','통화정책']),
    ('balance_sheet', ['balance sheet','대차대조표','자산매입','asset purchases','qt','quantitative tightening']),
    ('reserves', ['reserve','reserves','준비금','reserve demand','reserve management']),
    ('iorb', ['iorb','ioer','interest on reserve']),
    ('repo', ['repo','reverse repo','repurchase','rrp','on rrp','tomo']),
    ('tga', ['tga','treasury general account','재무부 계좌']),
    ('liquidity', ['liquidity','유동성','hqla','lcr','nsfr','funding']),
    ('banking', ['bank','banks','banking','은행','depository','g-sib','fbo','foreign banking']),
    ('discount_window', ['discount window','차입','할인창']),
    ('dollar', ['dollar','usd','달러','dollar dominance']),
    ('pmi', ['pmi','purchasing managers','제조업','서비스업','flash','composite output']),
    ('economic_indicator', ['gdp','inflation','recession','growth','employment','고용','물가','경기','indicator']),
    ('etf', ['etf','etp','exchange-traded','상장지수']),
    ('commodity', ['commodity','원자재','원유','oil','gold','금']),
    ('tax', ['tax','과세','withholding','k-1','ptp','세금','원천징수']),
    ('equity', ['equity','주식','stock','시가총액','earnings','매출','이익','valuation','상장']),
    ('crypto', ['bitcoin','btc','crypto','코인','비트코인','ethereum','eth','on-chain','디지털자산']),
    ('technical', ['chart','차트','technical','기술적','support','resistance','지지','저항','rsi','macd','moving average','거래량','파동','엘리어트','피보나치']),
    ('portfolio', ['portfolio','포트폴리오','allocation','배분','diversification','분산','risk','리스크','drawdown']),
    ('macro_region', ['us','usa','미국','korea','한국','japan','일본','china','중국','europe','유럽','emerging','신흥국']),
    ('sector', ['semiconductor','반도체','battery','배터리','ev','전기차','ai','인공지능','data center','에너지','산업']),
    ('policy_event', ['tariff','관세','geopolitics','지정학','sanctions','제재','trade','무역','정책']),
    ('defi', ['defi','스테이블코인','swap','유동성 풀']),
    ('altcoin', ['altcoin','알트코인','x50','선점']),
    ('news_release', ['news release','comment','보도','발표','flash estimate']),
    ('compliance', ['compliance','disclosure','저작권','면책','당사는','보유하고 있지 않습니다']),
    ('noise', ['page ','[page_','keywords','finance and economics','policy options','regulations.','panel (b) shows','page 1 of 3','moreover','additionally','finally','indeed','separately','with these considerations','copyright','confidential','a user’s guide','11see','18for','27while','32an','39relatedly','41the','6for','newyorkfed','fred']),
]

def classify(name: str, definition: str) -> dict:
    n = (name + ' ' + definition).lower()
    # noise
    noise_hits = sum(1 for tag, terms in TAG_RULES if tag == 'noise' and any(t in n for t in terms))
    if noise_hits > 0:
        return {'primary_type': 'noise', 'tags': ['noise']}
    # primary type heuristic
    primary = 'concept'
    if any(t in n for t in ['pmi','gdp','inflation','flash','composite','estimate','survey']):
        primary = 'data'
    elif any(t in n for t in ['etf','commodity','tax','withholding','ptp','k-1']):
        primary = 'tax'
    elif any(t in n for t in ['technical','chart','support','resistance','rsi','macd','fibonacci','wave']):
        primary = 'signal'
    elif any(t in n for t in ['portfolio','allocation','diversification','drawdown','return','yield']):
        primary = 'method'
    elif any(t in n for t in ['policy','regulation','regulatory','capital','liquidity','reserve']):
        primary = 'principle'
    elif any(t in n for t in ['case','experience','shrink','reduction','option','policy option']):
        primary = 'case'
    elif any(t in n for t in ['fed','federal reserve','monetary policy','balance sheet','iorb','repo','tga','discount window','lcr','nsfr','hqla']):
        primary = 'concept'
    # collect tags except noise
    tags = []
    for tag, terms in TAG_RULES:
        if tag == 'noise':
            continue
        if any(t in n for t in terms):
            tags.append(tag)
    # dedupe while preserving order
    seen = set()
    tags = [t for t in tags if not (t in seen or seen.add(t))]
    if not tags:
        tags = ['general']
    return {'primary_type': primary, 'tags': tags}

items = []
for i, c in enumerate(concepts, 1):
    name = c.get('name', '')
    definition = c.get('definition', '') or ''
    cls = classify(name, definition)
    items.append({
        'index': i,
        'name': name,
        'definition': definition[:600],
        'primary_type': cls['primary_type'],
        'tags': cls['tags'],
        'relation_candidates': [],
        'existing_concept_ids': c.get('concept_id') if c.get('existing') else None,
        'source': c.get('source_chunks', []),
    })

out.write_text(json.dumps({'items': items, 'count': len(items), 'status': 'structured_candidate'}, ensure_ascii=False, indent=2), encoding='utf-8')
print('wrote', out)
print('primary counts:')
for k,v in Counter(it['primary_type'] for it in items).most_common():
    print(v, k)
print('---')
print('tag counts:')
for k,v in Counter(t for it in items for t in it['tags']).most_common():
    print(v, k)
