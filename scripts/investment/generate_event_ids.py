#!/usr/bin/env python3
"""
Generate concept_id and source_record_id for event analysis.

Usage: python3 generate_event_ids.py
Input: readable/이미지_분석요약.json
Output: readable/event_ids.json (merged into analysis summary)
"""
import json, hashlib, sys
from pathlib import Path
from datetime import datetime, timezone

# 정본 source_record_id 생성 함수 사용
sys.path.insert(0, '/home/fred9303/.hermes/scripts/investment')
from chatexport_common_parser import make_source_record_id, _file_hash

readable_root = Path('/mnt/nas_10tb/hermes/헤르메스 학습 자료/투자자료/텔레그램 채널 자료/Nothing coin/읽기용')
photos_dir = readable_root.parent / 'photos'

with open(readable_root / '이미지_분석요약.json', 'r', encoding='utf-8') as f:
    analysis = json.load(f)

updated = 0
for item in analysis:
    if item.get('concept_id') and item.get('source_record_id'):
        continue  # already has IDs
    
    img_file = item.get('file', '').split('/')[-1]
    msg_id = item.get('message_id', 'unknown')
    
    # Compute content hash from image file
    img_path = photos_dir / img_file
    if img_path.exists():
        with open(img_path, 'rb') as f:
            content_hash = hashlib.sha256(f.read()).hexdigest()[:16]
    else:
        content_hash = 'missing'
    
    # source_record_id: unique per original event
    # 정본 규칙: tg-export:<file_hash>:<message_id>
    source_record_id = make_source_record_id(str(img_path), msg_id)
    
    # concept_id: unique per knowledge concept
    # Format: CON-<hash8>
    # Use asset + category + price range to group similar concepts
    asset = item.get('asset') or 'unknown'
    category = item.get('category', 'unknown')
    price = item.get('price')
    price_str = str(price) if price is not None else 'none'
    
    concept_seed = f'{asset}:{category}:{price_str}:{img_file}'
    concept_hash = hashlib.sha256(concept_seed.encode()).hexdigest()[:8]
    concept_id = f'CON-{concept_hash}'
    
    item['source_record_id'] = source_record_id
    item['concept_id'] = concept_id
    updated += 1

with open(readable_root / '이미지_분석요약.json', 'w', encoding='utf-8') as f:
    json.dump(analysis, f, ensure_ascii=False, indent=2)

# Summary
concept_ids = set()
source_ids = set()
for item in analysis:
    if item.get('concept_id'):
        concept_ids.add(item['concept_id'])
    if item.get('source_record_id'):
        source_ids.add(item['source_record_id'])

print(f'Updated: {updated} items')
print(f'concept_id unique: {len(concept_ids)}')
print(f'source_record_id unique: {len(source_ids)}')
print(f'Saved to 이미지_분석요약.json')
