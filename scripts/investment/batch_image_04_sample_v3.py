#!/usr/bin/env python3
"""채널 04 소표본 검증: v3 경로의 동시 4 + 스킵 + 개별 저장."""
import os, sys, json, importlib.util, traceback, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, '/home/fred9303/.hermes/scripts')
sys.path.insert(0, '/home/fred9303/.hermes')
sys.path.insert(0, '/home/fred9303/.hermes/scripts/investment')
sys.path.insert(0, '/home/fred9303/.hermes/libs/core')

for line in Path('/home/fred9303/.hermes/.env').read_text().splitlines():
    if line.startswith('DB_') and '=' in line:
        k, v = line.split('=', 1)
        os.environ[k] = v

import psycopg2  # noqa: E402

spec = importlib.util.spec_from_file_location('canonical_paths', '/home/fred9303/.hermes/scripts/investment/canonical_paths.py')
cp = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cp)
spec2 = importlib.util.spec_from_file_location('chatexport_common_parser', '/home/fred9303/.hermes/scripts/investment/chatexport_common_parser.py')
parser = importlib.util.module_from_spec(spec2)
spec2.loader.exec_module(parser)
spec3 = importlib.util.spec_from_file_location('nas_investment_chart_pipeline', '/home/fred9303/.hermes/scripts/investment/nas_investment_chart_pipeline.py')
chart = importlib.util.module_from_spec(spec3)
spec3.loader.exec_module(chart)

log_path = Path('/home/fred9303/.hermes/profiles/supervisor_bot/cron/output/batch_image_04_sample_v3.log')
log_path.parent.mkdir(parents=True, exist_ok=True)

def log(msg):
    print(msg, flush=True)
    with open(log_path, 'a', encoding='utf-8') as f:
        f.write(msg + '\n')

MAX_WORKERS = 4
SAMPLE_LIMIT = 20
RETRY_ATTEMPTS = 2
RETRY_DELAY_SEC = 3

def _db_conn():
    return psycopg2.connect(
        host=os.getenv('DB_HOST','localhost'),
        port=int(os.getenv('DB_PORT','5435')),
        user=os.getenv('DB_USER','osuser'),
        password=os.getenv('DB_PASSWORD',''),
        dbname=os.getenv('DB_NAME','personalos'),
    )

def is_already_saved(source_file: str, message_id: str) -> bool:
    sid = chart.make_source_record_id(source_file, message_id)
    if not sid:
        return False
    try:
        with _db_conn() as conn, conn.cursor() as cur:
            cur.execute("SELECT 1 FROM concepts WHERE type='observation_candidate' AND source_chunks::text LIKE %s LIMIT 1", (f'%{sid}%',))
            return cur.fetchone() is not None
    except Exception:
        return False

def process_one(item):
    mid, img_path, text, src_file = item
    t0 = time.perf_counter()
    analysis = chart.analyze_image_llm(img_path, text)
    total = time.perf_counter() - t0
    return {'msg': mid, 'ok': analysis is not None, 'vision_sec': round(total, 3), 'analysis': analysis}

channel = '04'
entry = cp.CHANNEL_CANONICAL[channel]
chart.HTML_PATH = entry['html']
chart.CHATEXPORT_DIR = entry['dir']
chart.NAS_ROOT = entry['dir'].parent
messages = parser.parse_chatexport(entry['html'])
media_msgs = [m for m in messages if m.get('media_refs')]
log(f'채널 {channel}: 파싱 {len(messages)}건, 이미지 {len(media_msgs)}건')

candidates = []
for m in media_msgs:
    mid = chart._msg_id(m)
    img_path = chart.resolve_image_path(m.get('image_path') or (m['media_refs'][0] if m['media_refs'] else ''))
    if not img_path or not img_path.exists():
        continue
    src_file = str(img_path)
    if is_already_saved(src_file, mid):
        continue
    candidates.append((mid, img_path, m.get('text', ''), src_file))
    if len(candidates) >= SAMPLE_LIMIT:
        break

log(f'처리 대상: {len(candidates)}건')

results = []
failed_items = list(candidates)
for attempt in range(1 + RETRY_ATTEMPTS):
    if not failed_items:
        break
    log(f'시도 {attempt+1}: {len(failed_items)}건')
    t1 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
        futs = {ex.submit(process_one, item): item for item in failed_items}
        next_failed = []
        for fut in as_completed(futs):
            item = futs[fut]
            mid, img_path, text, src_file = item
            try:
                res = fut.result()
                results.append(res)
                if res['ok']:
                    text_tickers = chart.extract_tickers(text) if text else []
                    context_assets = text_tickers[:3] if text_tickers else []
                    asset_concept_id = None
                    if text_tickers:
                        t = text_tickers[0]
                        asset_name = chart.TICKER_MAP.get(t, t)
                        asset_concept_id = chart.save_mod.concept_id_from(asset_name)
                        try:
                            with _db_conn() as conn, conn.cursor() as cur:
                                cur.execute('SELECT concept_id FROM concepts WHERE concept_id = %s', (asset_concept_id,))
                                if not cur.fetchone():
                                    chart.save_mod.save_concept({
                                        'concept_id': asset_concept_id,
                                        'name': asset_name[:200],
                                        'definition': f'투자 자산: {asset_name}',
                                        'domain': 'investment',
                                        'type': 'asset',
                                        'aliases': [t],
                                        'tags': ['asset', 'investment'],
                                        'source_type': chart.get_ssot_loader().get_canonical_source_types().intersection({'telegram'}).pop() or 'telegram',
                                        'source_chunks': [{'text': text[:500], 'message_id': mid, 'document_id': chart._file_hash(src_file)}],
                                        'evidence': [],
                                        'relations': [],
                                        'quality': {},
                                        'created_at': chart.datetime.now(chart.timezone.utc).isoformat(),
                                        'updated_at': chart.datetime.now(chart.timezone.utc).isoformat(),
                                    })
                        except Exception:
                            pass
                    case_context = {'source_file': src_file, 'telegram_message_id': mid, 'channel_id': channel, 'export_dom_id': mid, 'timestamp': ''}
                    save_res = chart.save_observation_candidate(
                        message_id=mid, image_path=src_file, text_content=text,
                        analysis=res['analysis'], asset_concept_id=asset_concept_id,
                        case_context=case_context, classification='unknown',
                        provider=res['analysis'].get('provider','') if res['analysis'] else '',
                        verification={'등급':'정보 부족','이유':'배치 검증용','통과':[],'실패':[],'채운_항목':0,'행동':None},
                    )
                    results[-1]['save'] = save_res
                else:
                    next_failed.append(item)
            except Exception as e:
                next_failed.append(item)
                results.append({'msg': mid, 'ok': False, 'error': str(e)})
    failed_items = next_failed
    if failed_items and attempt < RETRY_ATTEMPTS:
        time.sleep(RETRY_DELAY_SEC)

saved = 0
dup = 0
err = 0
for r in results:
    s = r.get('save', {})
    st = s.get('상태') or s.get('status') or '-'
    if st == chart.PipelineStatus.SUCCESS or st == '저장 완료':
        saved += 1
    elif '중복' in str(st) or st == 'dup':
        dup += 1
    if not r.get('ok'):
        err += 1

out = {
    'sample_limit': SAMPLE_LIMIT,
    'candidates': len(candidates),
    'saved': saved,
    'dup': dup,
    'error': err,
    'total_sec': round(sum(r['vision_sec'] for r in results), 3),
    'avg_vision_sec': round(sum(r['vision_sec'] for r in results)/max(1, len(results)), 3),
    'rows': results,
}
log(json.dumps(out, ensure_ascii=False, indent=2))
