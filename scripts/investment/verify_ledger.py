#!/usr/bin/env python3
"""
Verify ledger integrity: sum checks, ID presence, event text coverage.

Usage: python3 verify_ledger.py
Input: readable/최종_장부.json, readable/이미지_분석요약.json
Output: verification report
"""
import json, sys
from pathlib import Path

readable_root = Path('/mnt/nas_10tb/hermes/헤르메스 학습 자료/투자자료/텔레그램 채널 자료/Nothing coin/읽기용')

# Load data
with open(readable_root / '최종_장부.json', 'r', encoding='utf-8') as f:
    ledger = json.load(f)

with open(readable_root / '이미지_분석요약.json', 'r', encoding='utf-8') as f:
    analysis = json.load(f)

errors = []
warnings = []

# 1. Total sum check
total = sum(ledger['status_counts'].values())
if total != 59:
    errors.append(f'Total mismatch: {total} != 59')

# 2. Status breakdown
expected = {'chart': 53, 'irrelevant': 4, 'general': 2}
for status, expected_count in expected.items():
    actual_count = ledger['status_counts'].get(status, 0)
    if actual_count != expected_count:
        errors.append(f'{status} count mismatch: {actual_count} != {expected_count}')

# 3. concept_id presence
concept_ids = sum(1 for item in analysis if item.get('concept_id'))
if concept_ids != 59:
    errors.append(f'concept_id missing: {59 - concept_ids} items without ID')

# 4. source_record_id presence
source_ids = sum(1 for item in analysis if item.get('source_record_id'))
if source_ids != 59:
    errors.append(f'source_record_id missing: {59 - source_ids} items without ID')

# 5. Event text coverage
chart_items = [item for item in ledger['ledger'] if item['final_status'] == 'chart']
event_files = list(readable_root.glob('사건_*.txt'))
expected_event_count = len(chart_items)  # one per chart item
if len(event_files) != expected_event_count:
    warnings.append(f'Event text count: {len(event_files)} (expected {expected_event_count} for chart items)')

# 6. Duplicate concept_id check
concept_id_list = [item.get('concept_id') for item in analysis if item.get('concept_id')]
duplicate_concepts = len(concept_id_list) - len(set(concept_id_list))
if duplicate_concepts > 0:
    errors.append(f'Duplicate concept_id: {duplicate_concepts} duplicates')

# 7. Duplicate source_record_id check
source_id_list = [item.get('source_record_id') for item in analysis if item.get('source_record_id')]
duplicate_sources = len(source_id_list) - len(set(source_id_list))
if duplicate_sources > 0:
    errors.append(f'Duplicate source_record_id: {duplicate_sources} duplicates')

# 8. Asset determination check
determined = ledger.get('asset_determined', 0)
undetermined = ledger.get('asset_undetermined', 0)
if determined + undetermined != 59:
    errors.append(f'Asset counts mismatch: {determined} + {undetermined} != 59')

# Report
print('=== 장부 검증 보고 ===\n')
print(f'Total items: {total} (target: 59)')
print(f'Status: {ledger["status_counts"]}')
print(f'concept_id: {concept_ids}/59')
print(f'source_record_id: {source_ids}/59')
print(f'Event texts: {len(event_files)} (chart items: {expected_event_count})')
print(f'Asset: {determined} determined, {undetermined} undetermined')
print(f'Duplicates: concepts={duplicate_concepts}, sources={duplicate_sources}')
print()

if errors:
    print('❌ 오류:')
    for e in errors:
        print(f'  - {e}')
else:
    print('✅ 오류 없음')

if warnings:
    print('\n⚠️ 경고:')
    for w in warnings:
        print(f'  - {w}')

print(f'\n검증 결과: {"PASS" if not errors else "FAIL"} ({len(errors)} errors, {len(warnings)} warnings)')
sys.exit(0 if not errors else 1)
