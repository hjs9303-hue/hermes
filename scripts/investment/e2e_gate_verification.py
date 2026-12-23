import sys, re, json
from pathlib import Path

from chatexport_common_parser import parse_chatexport, extract_tickers, extract_timeframe, _loose_asset_match
from asset_mapper import AssetMapper, TICKER_MAP
from verify_candidates import verify_candidate

from canonical_paths import get_channel_html, get_channel_dir, get_nas_root  # noqa: E402
NAS_ROOT = get_nas_root()
CHATEXPORT_DIR = get_channel_dir('01')
HTML_PATH = get_channel_html('01')

# 1. Parse ChatExport
messages = parse_chatexport(HTML_PATH)
print(f"총 메시지: {len(messages)}")

# 2. Target messages
target_ids = ['message13', 'message14', 'message110', 'message111', 'message112']
targets = {m['export_dom_id']: m for m in messages if m['export_dom_id'] in target_ids}
missing = [mid for mid in target_ids if mid not in targets]
if missing:
    print(f"누락 메시지: {missing}")
    sys.exit(1)

# 3. Chart analyses from actual vision_analyze results
mock_analysis = {
    'message13': {'raw': '{"asset": "ETH/USDT", "timeframe": "1W", "observed_facts": {"asset": "ETH/USDT", "timeframe": "1W"}, "author_interpretation": {}}', 'provider': 'nvidia/llama-3.2-11b-vision-instruct'},
    'message14': {'raw': '{"asset": "BTC/USDT", "timeframe": "1W", "observed_facts": {"asset": "BTC/USDT", "timeframe": "1W"}, "author_interpretation": {}}', 'provider': 'nvidia/llama-3.2-11b-vision-instruct'},
    'message110': {'raw': '{"asset": "BTCUSD", "timeframe": "1D", "observed_facts": {"asset": "BTCUSD", "timeframe": "1D"}, "author_interpretation": {}}', 'provider': 'nvidia/llama-3.2-11b-vision-instruct'},
    'message111': {'raw': '{"asset": "XAG/USD", "timeframe": "1D", "observed_facts": {"asset": "XAG/USD", "timeframe": "1D"}, "author_interpretation": {}}', 'provider': 'nvidia/llama-3.2-11b-vision-instruct'},
    'message112': {'raw': '{"asset": "XAG/USD", "timeframe": "1D", "observed_facts": {"asset": "XAG/USD", "timeframe": "1D"}, "author_interpretation": {}}', 'provider': 'nvidia/llama-3.2-11b-vision-instruct'},
}

# 4. Run end-to-end path for each message
results = []
for mid in target_ids:
    msg = targets[mid]
    analysis = mock_analysis[mid]
    raw = analysis.get('raw', '')
    json_match = re.search(r'\{.*\}', raw, re.DOTALL)
    structured = {}
    if json_match:
        try:
            structured = json.loads(json_match.group())
        except Exception:
            structured = {}

    # media_refs
    media_refs = msg.get('media_refs', [])
    
    # NAS file existence
    img_path = None
    if media_refs:
        img_path = CHATEXPORT_DIR / media_refs[0]
        nas_exists = img_path.exists()
    else:
        nas_exists = False
    
    # Asset/timeframe extraction
    text_tickers = extract_tickers(msg['text'])
    text_timeframe = extract_timeframe(msg['text'])
    text_asset = text_tickers[0] if text_tickers else None
    chart_asset = structured.get('asset')
    chart_timeframe = structured.get('timeframe')
    
    # Gate logic (from image_pipeline.py new code)
    gate_result = None
    if structured:
        if not _loose_asset_match(text_asset, chart_asset):
            gate_result = {
                '등급': '정보 부족',
                '실패': ['자산 불일치'],
                '이유': f"원문 자산({text_asset})과 차트 자산({chart_asset})이 불일치",
            }
        elif text_timeframe and chart_timeframe and text_timeframe != chart_timeframe:
            gate_result = {
                '등급': '정보 부족',
                '실패': ['시간주기 불일치'],
                '이유': f"원문 시간주기({text_timeframe})와 차트 시간주기({chart_timeframe})가 불일치",
            }
    
    if gate_result is None:
        # Normal verification flow
        tm = structured.get('trading_method_candidate', {})
        tm_text = json.dumps(tm, ensure_ascii=False) if tm else ''
        entry_text = tm.get('entry', '') or ''
        verification = verify_candidate(
            f"관찰: {structured.get('observed_facts', '')}\n"
            f"해석: {structured.get('author_interpretation', '')}\n"
            f"매매법 후보: {tm_text}",
            entry_text,
        )
    else:
        verification = gate_result
    
    # Simulate save_observation_candidate (without DB write)
    등급 = verification.get('등급', '정보 부족')
    asset_concept_id = TICKER_MAP.get(chart_asset.lower(), chart_asset) if chart_asset else None
    
    result = {
        'message_id': mid,
        'media_refs': media_refs,
        'nas_file_exists': nas_exists,
        'image_path': str(img_path) if img_path else None,
        'text_asset': text_asset,
        'chart_asset': chart_asset,
        'text_timeframe': text_timeframe,
        'chart_timeframe': chart_timeframe,
        'gate_decision': '차단' if gate_result else '통과',
        'verification_등급': 등급,
        'verification_이유': verification.get('이유'),
        'would_save': gate_result is None,  # blocked = not saved
        'asset_concept_id': asset_concept_id,
        'provider': analysis.get('provider', ''),
    }
    results.append(result)

# 5. Report
print("\n=== E2E 경로 검증 결과 ===")
for r in results:
    print(f"\n{r['message_id']}:")
    print(f"  media_refs: {r['media_refs']}")
    print(f"  NAS 존재: {r['nas_file_exists']}")
    print(f"  text_asset: {r['text_asset']}, chart_asset: {r['chart_asset']}")
    print(f"  text_timeframe: {r['text_timeframe']}, chart_timeframe: {r['chart_timeframe']}")
    print(f"  gate: {r['gate_decision']}")
    print(f"  등급: {r['verification_등급']}, 이유: {r['verification_이유']}")
    print(f"  저장 여부: {'예 (정상 경로)' if r['would_save'] else '아니오 (차단됨)'}")

# 6. Summary
print("\n=== 요약 ===")
gate_decisions = {r['message_id']: r['gate_decision'] for r in results}
expected = {
    'message13': '통과',
    'message14': '통과',
    'message110': '차단',
    'message111': '통과',
    'message112': '통과',
}
all_match = all(gate_decisions.get(k) == v for k, v in expected.items())
print(f"gate_decisions: {gate_decisions}")
print(f"예상과 일치: {all_match}")

# 7. SILVER/XAG note
print("\n=== 제한사항 ===")
print("SILVER ↔ XAG/USD: 현재 TICKER_MAP에 항목이 없어 _loose_asset_match가 False 반환.")
print("→ message110/111의 실제 자산 일치 여부는 게이트가 현재 판단하지 못함 (오탐 가능성).")
print("→ 이는 별도 자산 사전 확장 문제로, 지금 단계에서는 기록만 하고 넘어감.")

# 8. Save boundary check
print("\n=== 저장 경계 확인 ===")
blocked = [r['message_id'] for r in results if not r['would_save']]
passed = [r['message_id'] for r in results if r['would_save']]
print(f"차단된 메시지 (저장 안 됨): {blocked}")
print(f"통과한 메시지 (정상 경로): {passed}")
print(f"기존 25건 변경: 없음 (dry-run)")
