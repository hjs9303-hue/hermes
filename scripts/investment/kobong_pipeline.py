#!/usr/bin/env python3
"""
kobong_pipeline.py — 코봉방 데이터 파이프라인 (4단계)

Usage:
  python3 kobong_pipeline.py --analyze         # 현재 데이터 분석 리포트
  python3 kobong_pipeline.py --categorize      # 카테고리 태깅
  python3 kobong_pipeline.py --extract         # 이벤트 추출
  python3 kobong_pipeline.py --knowledgeize    # 지식화
  python3 kobong_pipeline.py --report          # 리포트 생성
  python3 kobong_pipeline.py --all             # 전체 파이프라인 실행
"""

import json, re, os, sys
from pathlib import Path
from collections import Counter, defaultdict
from datetime import datetime, timedelta
import argparse

# ─── 경로 설정 ───────────────────────────────────────────────
BASE_DIR = Path.home() / ".hermes" / "nas_learnings" / "study" / "투자자료" / "코봉방데이터"
DATA_JSON = BASE_DIR / "kobong_all.json"
REPORT_DIR = BASE_DIR / "리포트"
CAT_FILE = BASE_DIR / "kobong_categories.json"
EVENT_FILE = BASE_DIR / "kobong_events.json"
KNOWLEDGE_FILE = BASE_DIR / "kobong_knowledge.json"

# ─── 1단계: 데이터 로드 ──────────────────────────────────────
def load_data():
    with open(DATA_JSON, "r", encoding="utf-8") as f:
        return json.load(f)

# ─── 2단계: 카테고리 분류 ────────────────────────────────────
CATEGORY_RULES = {
    "타점_구간": ["타점", "구간 도착", "타점 구간", "구간 리마인드"],
    "트리거_전환": ["트리거", "트리거 전환", "트리거 확인"],
    "리마인드_시스템": ["리마인드", "추가 리마인드", "실시간 리마인드"],
    "구간분석": ["구간", "잘 볼 구간", "보는 구간", "이런 구간"],
    "OIP_분석": ["OIP", "상단 OIP", "하단 OIP"],
    "거래량_분석": ["볼륨", "RVOL", "우가선", "거래량"],
    "물량_분석": ["물량", "물량 분석", "물량이"],
    "리스크_경고": ["조심", "주의", "리스크", "위험"],
    "추격_금지": ["추격", "추격 절대", "추격 금지"],
    "손절_관리": ["손절", "손절가", "절단"],
    "목표가": ["목표", "목표가", "목청"],
    "패턴_인식": ["패턴", "패턴 인식", "형성"],
    "추세_선": ["우가선", "하락추세", "상승추세", "추세선"],
}

def categorize_message(msg):
    body = msg.get('body', '')
    title = msg.get('title', '')
    text = (body + ' ' + title).strip()
    
    categories = []
    for cat, keywords in CATEGORY_RULES.items():
        for kw in keywords:
            if kw in text:
                categories.append(cat)
                break  # 한 카테고리당 한 번만
    
    # URL only 체크
    if text.startswith('https://') or (not categories and len(text) < 50):
        categories = ['URL_만']
    
    if not categories:
        categories = ['일반']
    
    return categories

def run_categorize(data=None):
    if data is None:
        data = load_data()
    
    results = []
    for item in data:
        cats = categorize_message(item)
        results.append({
            'id': item.get('id'),
            'title': item.get('title', ''),
            'body': item.get('body', ''),
            'collected_at': item.get('collected_at', ''),
            'status': item.get('status', ''),
            'categories': cats,
            'category_primary': cats[0] if cats else '일반'
        })
    
    # 통계
    cat_counts = Counter(r['category_primary'] for r in results)
    print("=" * 60)
    print("2단계: 카테고리 분류 결과")
    print("=" * 60)
    for cat, count in cat_counts.most_common():
        print(f"  {cat}: {count}건")
    
    # 저장
    CAT_FILE.parent.mkdir(parents=True, exist_ok=True)
    with open(CAT_FILE, "w", encoding="utf-8") as f:
        json.dump(results, f, ensure_ascii=False, indent=2)
    print(f"\n✅ 저장: {CAT_FILE}")
    return results

# ─── 3단계: 이벤트 추출 ──────────────────────────────────────
def extract_events(categorized_data=None):
    if categorized_data is None:
        if CAT_FILE.exists():
            with open(CAT_FILE, "r", encoding="utf-8") as f:
                categorized_data = json.load(f)
        else:
            categorized_data = run_categorize()
    
    events = []
    for item in categorized_data:
        body = item.get('body', '')
        cats = item.get('categories', [])
        
        # 리마인드 번호 추출
        reminder_match = re.search(r'리마인드\s*(\d+)', body)
        reminder_num = int(reminder_match.group(1)) if reminder_match else None
        
        # 타점/구간 가격 추출 (숫자 패턴)
        price_match = re.search(r'(\d{4,6})만원', body)
        target_price = None
        if price_match:
            target_price = int(price_match.group(1)) * 10000
        
        # 이벤트 타입 판정
        event_type = '정보'
        if '타점' in cats or '구간분석' in cats:
            event_type = '타점_신호'
        elif '트리거' in cats:
            event_type = '트리거_전환'
        elif 'OIP' in cats:
            event_type = 'OIP_활성'
        elif '리스크_경고' in cats:
            event_type = '리스크_경고'
        elif '추격_금지' in cats:
            event_type = '추격_금지'
        elif reminder_num:
            event_type = f'리마인드_{reminder_num}'
        
        event = {
            'id': item.get('id'),
            'event_type': event_type,
            'categories': cats,
            'reminder_num': reminder_num,
            'target_price': target_price,
            'body_summary': body[:100],
            'collected_at': item.get('collected_at', ''),
            'status': item.get('status', ''),
            'confidence': 0.9 if event_type != '정보' else 0.6
        }
        events.append(event)
    
    # 통계
    event_types = Counter(e['event_type'] for e in events)
    print("\n" + "=" * 60)
    print("3단계: 이벤트 추출 결과")
    print("=" * 60)
    for et, count in event_types.most_common(15):
        print(f"  {et}: {count}건")
    
    with open(EVENT_FILE, "w", encoding="utf-8") as f:
        json.dump(events, f, ensure_ascii=False, indent=2)
    print(f"\n✅ 저장: {EVENT_FILE}")
    return events

# ─── 4단계: 지식화 ───────────────────────────────────────────
def knowledgeize(events=None):
    if events is None:
        if EVENT_FILE.exists():
            with open(EVENT_FILE, "r", encoding="utf-8") as f:
                events = json.load(f)
        else:
            events = extract_events()
    
    knowledge = {
        'metadata': {
            'generated_at': datetime.now().isoformat(),
            'total_events': len(events),
            'source_channels': [2269612258, 2604928045, -1002500703027],
            'pipeline_version': '1.1.0'
        },
        'by_category': {},
        'by_type': {},
        'signals': [],
        'warnings': [],
        'patterns': []
    }
    
    # 카테고리별 그룹핑
    for e in events:
        cats = e.get('categories', [])
        for cat in cats:
            if cat not in knowledge['by_category']:
                knowledge['by_category'][cat] = []
            knowledge['by_category'][cat].append(e)
        
        et = e.get('event_type', '')
        if et not in knowledge['by_type']:
            knowledge['by_type'][et] = []
        knowledge['by_type'][et].append(e)
        
        # 시그널/경고 분류
        if e['confidence'] >= 0.9:
            knowledge['signals'].append(e)
        elif e['event_type'] in ('리스크_경고', '추격_금지'):
            knowledge['warnings'].append(e)
    
    # 패턴 추출: 리마인드 시리즈 반복 패턴
    reminder_events = [e for e in events if e.get('reminder_num')]
    reminder_by_num = defaultdict(list)
    for e in reminder_events:
        reminder_by_num[e['reminder_num']].append(e)
    
    for num, items in sorted(reminder_by_num.items()):
        if len(items) >= 3:  # 3회 이상 반복된 리마인드만 패턴으로
            knowledge['patterns'].append({
                'type': f'리마인드_{num}_시리즈',
                'count': len(items),
                'first_date': min(i['collected_at'] for i in items),
                'last_date': max(i['collected_at'] for i in items),
                'items': [i['id'] for i in items]
            })
    
    print("\n" + "=" * 60)
    print("4단계: 지식화 결과")
    print("=" * 60)
    print(f"  총 이벤트: {len(events)}")
    print(f"  시그널: {len(knowledge['signals'])}")
    print(f"  경고: {len(knowledge['warnings'])}")
    print(f"  패턴: {len(knowledge['patterns'])}")
    print(f"  카테고리: {len(knowledge['by_category'])}개")
    
    with open(KNOWLEDGE_FILE, "w", encoding="utf-8") as f:
        json.dump(knowledge, f, ensure_ascii=False, indent=2)
    print(f"\n✅ 저장: {KNOWLEDGE_FILE}")
    return knowledge

# ─── 5단계: 리포트 생성 ──────────────────────────────────────
def generate_report(knowledge=None):
    if knowledge is None:
        if KNOWLEDGE_FILE.exists():
            with open(KNOWLEDGE_FILE, "r", encoding="utf-8") as f:
                knowledge = json.load(f)
        else:
            knowledge = knowledgeize()
    
    REPORT_DIR.mkdir(parents=True, exist_ok=True)
    report_path = REPORT_DIR / f"kobong_report_{datetime.now().strftime('%Y%m%d_%H%M%S')}.md"
    
    # 리마인드 시리즈 정리
    reminder_nums = sorted(set(
        e['reminder_num'] for e in knowledge.get('signals', []) 
        if e.get('reminder_num')
    ))
    
    report = f"""# 코봉방 분석 리포트

> 생성 시각: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}
> 파이프라인 버전: {knowledge['metadata']['pipeline_version']}

---

## 📊 전체 현황

| 지표 | 수치 |
|------|------|
| 전체 이벤트 | {knowledge['metadata']['total_events']}건 |
| 시그널 | {len(knowledge['signals'])}건 |
| 경고 | {len(knowledge['warnings'])}건 |
| 패턴 | {len(knowledge['patterns'])}건 |
| 카테고리 | {len(knowledge['by_category'])}개 |

---

## 📌 카테고리별 분포

"""
    for cat, items in sorted(
        knowledge['by_category'].items(), 
        key=lambda x: len(x[1]), 
        reverse=True
    ):
        report += f"- **{cat}**: {len(items)}건\n"
    
    report += f"""
---

## 🎯 타입별 분포

"""
    for et, items in sorted(
        knowledge['by_type'].items(), 
        key=lambda x: len(x[1]), 
        reverse=True
    ):
        report += f"- **{et}**: {len(items)}건\n"
    
    report += f"""
---

## 🔁 리마인드 시리즈 패턴

"""
    for p in knowledge.get('patterns', []):
        report += f"- **리마인드 {p['type'].split('_')[1]}**: {p['count']}회 발행 ({p['first_date'][:10]} ~ {p['last_date'][:10]})\n"
    
    report += f"""
---

## ⚠️ 리스크 경고

"""
    for w in knowledge.get('warnings', [])[:10]:
        report += f"- [{w['collected_at'][:10]}] {w['body_summary']}\n"
    
    report += f"""
---

## 📈 시그널 요약

"""
    for s in knowledge.get('signals', [])[:20]:
        report += f"- [{s['event_type']}] {s['body_summary'][:60]}\n"
    
    report += f"""
---

## 🔧 파이프라인 상태

| 단계 | 상태 |
|------|------|
| 1단_수집 | ✅ 완료 |
| 2단_분류 | ✅ 완료 |
| 3단_추출 | ✅ 완료 |
| 4단_지식화 | ✅ 완료 |
| 5단_리포트 | ✅ 완료 |

"""
    
    with open(report_path, "w", encoding="utf-8") as f:
        f.write(report)
    
    print(f"\n✅ 리포트 저장: {report_path}")
    return str(report_path)

# ─── 메인 ────────────────────────────────────────────────────
def main():
    parser = argparse.ArgumentParser(description='코봉방 데이터 파이프라인')
    parser.add_argument('--analyze', action='store_true', help='현재 데이터 분석')
    parser.add_argument('--categorize', action='store_true', help='카테고리 태깅')
    parser.add_argument('--extract', action='store_true', help='이벤트 추출')
    parser.add_argument('--knowledgeize', action='store_true', help='지식화')
    parser.add_argument('--report', action='store_true', help='리포트 생성')
    parser.add_argument('--all', action='store_true', help='전체 파이프라인 실행')
    args = parser.parse_args()
    
    if args.all or not any([args.analyze, args.categorize, args.extract, args.knowledgeize, args.report]):
        print("=" * 60)
        print("코봉방 파이프라인 전체 실행")
        print("=" * 60)
        
        data = load_data()
        print(f"\n📥 데이터 로드: {len(data)}건")
        
        categorized = run_categorize(data)
        events = extract_events(categorized)
        knowledge = knowledgeize(events)
        report_path = generate_report(knowledge)
        
        print("\n" + "=" * 60)
        print("✅ 파이프라인 완료")
        print("=" * 60)
        print(f"  카테고리 파일: {CAT_FILE}")
        print(f"  이벤트 파일: {EVENT_FILE}")
        print(f"  지식 파일: {KNOWLEDGE_FILE}")
        print(f"  리포트 파일: {report_path}")
    else:
        if args.analyze:
            data = load_data()
            print(f"총 데이터: {len(data)}건")
        if args.categorize:
            run_categorize()
        if args.extract:
            extract_events()
        if args.knowledgeize:
            knowledgeize()
        if args.report:
            generate_report()

if __name__ == '__main__':
    main()