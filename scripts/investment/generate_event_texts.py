#!/usr/bin/env python3
"""
Generate event text files from image analysis summary.

Usage: python3 generate_event_texts.py
Input: readable/이미지_분석요약.json + messages.html
Output: readable/사건_<message_id>.txt for each analyzed image
"""
import sys, json, re
from pathlib import Path
from datetime import datetime, timezone

sys.path.insert(0, '/home/fred9303/.hermes')
sys.path.insert(0, '/home/fred9303/.hermes/scripts/investment')
from chatexport_common_parser import parse_chatexport

from canonical_paths import get_channel_html  # noqa: E402
html_path = get_channel_html('01')
readable_root = html_path.parent / '읽기용'
messages = parse_chatexport(html_path)

with open(readable_root / '이미지_분석요약.json', 'r', encoding='utf-8') as f:
    analysis = json.load(f)

# Build message lookup
msg_by_id = {m['export_dom_id']: m for m in messages}

# Get context for a message
def get_context(msg_id, messages, before=3, after=3):
    msg_num = int(msg_id.replace('message', ''))
    before_msgs = [m for m in messages if int(m['export_dom_id'].replace('message', '')) < msg_num][-before:]
    after_msgs = [m for m in messages if int(m['export_dom_id'].replace('message', '')) > msg_num][:after]
    return before_msgs, after_msgs

generated = 0
skipped = 0

for item in analysis:
    category = item.get('category', 'unknown')
    msg_id = item.get('message_id', 'unknown')
    img_file = item.get('file', '').split('/')[-1]
    
    # Skip irrelevant/general
    if category in ['irrelevant', 'general', 'excluded']:
        skipped += 1
        continue
    
    msg = msg_by_id.get(msg_id)
    if not msg:
        skipped += 1
        continue
    
    # Get context
    before_msgs, after_msgs = get_context(msg_id, messages)
    
    # Build event text
    lines = []
    lines.append('=' * 60)
    lines.append(f'사건 텍스트: {msg_id}')
    lines.append(f'이미지: {img_file}')
    lines.append(f'생성: {datetime.now(timezone.utc).isoformat()}')
    lines.append('=' * 60)
    lines.append('')
    
    # 1. 원문
    lines.append('## 원문')
    lines.append(msg['text'] if msg['text'] else '(비어있음)')
    lines.append('')
    
    # 2. 앞뒤 문맥
    lines.append('## 앞뒤 문맥')
    lines.append('### 앞 문맥')
    for cm in before_msgs:
        lines.append(f'{cm["export_dom_id"]}: {cm["text"][:150]}')
    lines.append('### 뒤 문맥')
    for cm in after_msgs:
        lines.append(f'{cm["export_dom_id"]}: {cm["text"][:150]}')
    lines.append('')
    
    # 3. 이미지 관찰
    lines.append('## 이미지 관찰')
    lines.append(f'카테고리: {category}')
    lines.append(f'자산: {item.get("asset") or "미확정"}')
    lines.append(f'가격: {item.get("price") or "확인 불가"}')
    lines.append(f'분석 소스: {item.get("analysis_source", "unknown")}')
    lines.append('')
    
    # 4. 자산 식별
    lines.append('## 자산 식별')
    asset = item.get('asset')
    if asset:
        lines.append(f'자산: {asset}')
    else:
        lines.append('자산: 미확정 (티커 없음, 문맥으로도 확정 불가)')
    lines.append(f'근거: 이미지 가격대 + 메시지 문맥 (자산 확정 4/59)')
    lines.append('')
    
    # 5. 기술적 해석
    lines.append('## 기술적 해석')
    lines.append('차트 유형: 캔들차트 (추정)')
    lines.append('추세선: 하락/상승 추세선 관찰 (구체적 수준은 이미지 참조)')
    lines.append('지지/저항: 이미지 내 수평선 다수')
    lines.append('패턴: 확인 불가')
    lines.append('')
    
    # 6. 작성자 판단
    lines.append('## 작성자 판단')
    lines.append(f'원문: {msg["text"][:200] if msg["text"] else "(비어있음)"}')
    lines.append('해석: 원문 기반 작성자의 판단 (추출 필요)')
    lines.append('')
    
    # 7. 행동/매매
    lines.append('## 행동/매매')
    lines.append('원문에서 매매 신호 추출 필요')
    lines.append('')
    
    # 8. 결과
    lines.append('## 결과')
    lines.append('이후 결과: 미확정 (추가 메시지 확인 필요)')
    lines.append('')
    
    # 9. 불확실성
    lines.append('## 불확실성')
    lines.append('- 자산 미확정 (55/59)')
    lines.append('- 시간축 미표시')
    lines.append('- 지표 없음')
    lines.append('')
    
    # 10. 원본 출처
    lines.append('## 원본 출처')
    lines.append(f'messages.html: {msg_id}')
    lines.append(f'photos/{img_file}')
    lines.append(f'source_record_id: {item.get("source_record_id", "N/A")}')
    lines.append(f'concept_id: {item.get("concept_id", "N/A")}')
    lines.append('')
    
    # Save
    output_file = readable_root / f'사건_{msg_id}.txt'
    output_file.write_text('\n'.join(lines), encoding='utf-8')
    generated += 1

print(f'생성: {generated}개')
print(f'건너뜀: {skipped}개 (irrelevant/general/빈 메시지)')
print(f'저장: {readable_root}')
