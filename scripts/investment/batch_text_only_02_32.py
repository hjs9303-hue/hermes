#!/usr/bin/env python3
"""텍스트 전용 02~32 채널 배치: telegram_message 저장/중복확인만 빠르게 처리."""
import os, sys, json, importlib.util
from pathlib import Path

# 경로 주입
sys.path.insert(0, '/home/fred9303/.hermes/scripts')
sys.path.insert(0, '/home/fred9303/.hermes')
sys.path.insert(0, '/home/fred9303/.hermes/scripts/investment')
sys.path.insert(0, '/home/fred9303/.hermes/libs/core')

spec = importlib.util.spec_from_file_location('canonical_paths', '/home/fred9303/.hermes/scripts/investment/canonical_paths.py')
cp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cp)
spec2 = importlib.util.spec_from_file_location('chatexport_common_parser', '/home/fred9303/.hermes/scripts/investment/chatexport_common_parser.py')
parser = importlib.util.module_from_spec(spec2)
spec2.loader.exec_module(parser)
spec3 = importlib.util.spec_from_file_location('nas_investment_chart_pipeline', '/home/fred9303/.hermes/scripts/investment/nas_investment_chart_pipeline.py')
chart = importlib.util.module_from_spec(spec3)
spec3.loader.exec_module(chart)

log_path = Path('/home/fred9303/.hermes/profiles/supervisor_bot/cron/output/batch_text_only_02_32.log')
log_path.parent.mkdir(parents=True, exist_ok=True)

def log(msg):
    print(msg, flush=True)
    with open(log_path, 'a', encoding='utf-8') as f:
        f.write(msg + '\n')

summary = {'total': 0, 'saved': 0, 'dup': 0, 'error': 0, 'channels': {}}
for ch in [f'{i:02d}' for i in range(2, 33)]:
    entry = cp.CHANNEL_CANONICAL.get(ch)
    if not entry:
        log(f'채널 {ch}: 정본 경로 없음, 스킵')
        continue
    html = entry['html']
    if not Path(html).exists():
        log(f'채널 {ch}: {html} 없음, 스킵')
        continue
    log(f'===== 채널 {ch} ({entry["name"]}) 시작 =====')
    try:
        messages = parser.parse_chatexport(html)
        text_only = [m for m in messages if not m.get('media_refs') and m.get('text')]
        log(f'파싱: {len(messages)}건, 텍스트 전용: {len(text_only)}건')
        results = chart.process_text_only_batch(text_only)
        saved = sum(1 for r in results if r['상태'] == 'saved')
        dup = sum(1 for r in results if r['상태'] == '중복')
        err = sum(1 for r in results if r['상태'] == 'error')
        summary['total'] += len(results)
        summary['saved'] += saved
        summary['dup'] += dup
        summary['error'] += err
        summary['channels'][ch] = {'total': len(results), 'saved': saved, 'dup': dup, 'error': err}
        log(f'결과: 저장 {saved}, 중복 {dup}, 오류 {err}')
    except Exception as e:
        summary['error'] += 1
        log(f'에러: {e}')
    log(f'===== 채널 {ch} 완료 =====')

log('=== 전체 텍스트 전용 배치 요약 ===')
log(json.dumps(summary, ensure_ascii=False, indent=2))
