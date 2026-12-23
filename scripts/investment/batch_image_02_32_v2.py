#!/usr/bin/env python3
"""02~32 채널 이미지 배치: 채널별 경로 주입 후 실행."""
import os, sys, json, importlib.util, traceback
from pathlib import Path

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

log_path = Path('/home/fred9303/.hermes/profiles/supervisor_bot/cron/output/batch_image_02_32_v2.log')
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

    # 채널별 경로 주입
    chart_dir = entry['dir']
    chart.HTML_PATH = html
    chart.CHATEXPORT_DIR = chart_dir
    chart.NAS_ROOT = chart_dir.parent

    log(f'===== 채널 {ch} ({entry["name"]}) 이미지 파이프라인 시작 =====')
    log(f'  HTML_PATH={chart.HTML_PATH}')
    log(f'  CHATEXPORT_DIR={chart.CHATEXPORT_DIR}')
    log(f'  NAS_ROOT={chart.NAS_ROOT}')
    try:
        messages = parser.parse_chatexport(html)
        media_msgs = [m for m in messages if m.get('media_refs')]
        log(f'파싱: {len(messages)}건, 이미지: {len(media_msgs)}건')
        results = chart.process_chart_batch(media_msgs, limit=208)
        statuses = [r.get('상태') or r.get('status') or '-' for r in results]
        saved = sum(1 for st in statuses if st == chart.PipelineStatus.SUCCESS or st == '저장 완료')
        dup = sum(1 for st in statuses if '중복' in str(st) or st == 'dup')
        err = sum(1 for st in statuses if st == chart.PipelineStatus.FAILED or st == 'error' or st == '실패')
        summary['total'] += len(results)
        summary['saved'] += saved
        summary['dup'] += dup
        summary['error'] += err
        summary['channels'][ch] = {'total': len(results), 'saved': saved, 'dup': dup, 'error': err}
        log(f'결과: 저장 {saved}, 중복 {dup}, 오류 {err}')
    except Exception as e:
        summary['error'] += 1
        log(f'에러: {e}')
        log(traceback.format_exc())
    log(f'===== 채널 {ch} 완료 =====')

log('=== 전체 이미지 배치 요약 ===')
log(json.dumps(summary, ensure_ascii=False, indent=2))
