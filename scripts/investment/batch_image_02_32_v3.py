#!/usr/bin/env python3
"""02~32 채널 이미지 배치 v3: 동시 4 + 개별 상태 관리 + 재처리 + 저장 스킵."""
import os, sys, json, importlib.util, traceback, re, time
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

log_path = Path('/home/fred9303/.hermes/profiles/supervisor_bot/cron/output/batch_image_02_32_v3.log')
log_path.parent.mkdir(parents=True, exist_ok=True)

def log(msg):
    print(msg, flush=True)
    with open(log_path, 'a', encoding='utf-8') as f:
        f.write(msg + '\n')

MAX_WORKERS = 4
CHANNEL_LIMIT = 208
RETRY_ATTEMPTS = 2
RETRY_DELAY_SEC = 3

# DB helpers
def _db_conn():
    return psycopg2.connect(
        host=os.getenv('DB_HOST','localhost'),
        port=int(os.getenv('DB_PORT','5435')),
        user=os.getenv('DB_USER','osuser'),
        password=os.getenv('DB_PASSWORD',''),
        dbname=os.getenv('DB_NAME','personalos'),
    )

def is_already_saved(message_id: str, html: str) -> bool:
    sid = chart.make_source_record_id(html, message_id)
    if not sid:
        return False
    sql = "SELECT 1 FROM concepts WHERE type='observation_candidate' AND source_chunks::text LIKE %s LIMIT 1"
    like = f'%{sid}%'
    try:
        with _db_conn() as conn, conn.cursor() as cur:
            cur.execute(sql, (like,))
            return cur.fetchone() is not None
    except Exception:
        return False

# processing unit
def process_one(item):
    mid, img_path, text, source_file = item
    t0 = time.perf_counter()
    analysis = chart.analyze_image_llm(img_path, text)
    total = time.perf_counter() - t0
    return {
        'msg': mid,
        'ok': analysis is not None,
        'vision_sec': round(total, 3),
        'analysis': analysis,
    }

def process_channel(ch: str):
    entry = cp.CHANNEL_CANONICAL.get(ch)
    if not entry:
        log(f'채널 {ch}: 정본 경로 없음, 스킵')
        return {'channel': ch, 'total': 0, 'saved': 0, 'dup': 0, 'skipped': 0, 'failed': 0}

    html = entry['html']
    if not Path(html).exists():
        log(f'채널 {ch}: {html} 없음, 스킵')
        return {'channel': ch, 'total': 0, 'saved': 0, 'dup': 0, 'skipped': 0, 'failed': 0}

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
        media_msgs = [m for m in messages if m.get('media_refs')][:CHANNEL_LIMIT]
        log(f'파싱: {len(messages)}건, 이미지: {len(media_msgs)}건')

        # build candidate list with pre-check
        candidates = []
        for m in media_msgs:
            mid = chart._msg_id(m)
            img_path = chart.resolve_image_path(m.get('image_path') or (m['media_refs'][0] if m['media_refs'] else ''))
            if not img_path or not img_path.exists():
                continue
            src_file = str(img_path)
            if is_already_saved(mid, html):
                continue
            candidates.append((mid, img_path, m.get('text', ''), src_file))

        log(f'처리 대상: {len(candidates)}건 / 이미 저장된 항목은 스킵')

        results = []
        failed_items = list(candidates)
        for attempt in range(1 + RETRY_ATTEMPTS):
            if not failed_items:
                break
            log(f'채널 {ch} 시도 {attempt+1}: {len(failed_items)}건 처리')
            with ThreadPoolExecutor(max_workers=MAX_WORKERS) as ex:
                futs = {ex.submit(process_one, item): item for item in failed_items}
                next_failed = []
                for fut in as_completed(futs):
                    item = futs[fut]
                    mid, img_path, text, src_file = item
                    try:
                        res = fut.result()
                        results.append(res)
                        # individual save
                        if res['ok']:
                            case_context = {
                                'source_file': html,
                                'telegram_message_id': mid,
                                'channel_id': ch,
                                'export_dom_id': mid,
                                'timestamp': '',
                            }
                            # text tickers
                            text_tickers = chart.extract_tickers(text) if text else []
                            context_assets = text_tickers[:3] if text_tickers else []
                            asset_concept_id = None
                            if text_tickers:
                                t = text_tickers[0]
                                asset_name = chart.TICKER_MAP.get(t, t)
                                asset_concept_id = chart.save_mod.concept_id_from(asset_name)
                                # ensure asset concept exists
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

                            save_res = chart.save_observation_candidate(
                                message_id=mid,
                                image_path=src_file,
                                text_content=text,
                                analysis=res['analysis'],
                                asset_concept_id=asset_concept_id,
                                case_context=case_context,
                                classification='unknown',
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

        # finalize: remaining failures must enter results so counts stay consistent
        for item in failed_items:
            mid, img_path, text, src_file = item
            results.append({'msg': mid, 'ok': False, 'error': 'max retries exceeded', 'save': None})
        failed_items = []

        saved = sum(1 for r in results if r.get('save', {}).get('status') == chart.PipelineStatus.SUCCESS or r.get('save', {}).get('상태') == chart.PipelineStatus.SUCCESS)
        dup = sum(1 for r in results if r.get('save', {}).get('status') == 'dup' or '중복' in str(r.get('save', {}).get('상태', '')))
        err = sum(1 for r in results if not r.get('ok'))
        partial = sum(1 for r in results if r.get('save', {}).get('status') == chart.PipelineStatus.PARTIAL or r.get('save', {}).get('상태') == chart.PipelineStatus.PARTIAL)
        skipped = len(media_msgs) - len(candidates)
        log(f'결과: 저장 {saved}, 중복 {dup}, 스킵 {skipped}, 오류 {err}, 부분처리 {partial}')
        
        # Invariant: every input must have exactly one final state
        total_accounted = saved + dup + skipped + err + partial
        if len(media_msgs) != total_accounted:
            raise AssertionError(
                f'집계 불일치: total={len(media_msgs)}, saved={saved}, dup={dup}, skipped={skipped}, failed={err}, partial={partial}'
            )
        return {'channel': ch, 'total': len(media_msgs), 'saved': saved, 'dup': dup, 'skipped': skipped, 'failed': err, 'partial': partial}
    except Exception as e:
        log(f'에러: {e}')
        log(traceback.format_exc())
        return {'channel': ch, 'total': 0, 'saved': 0, 'dup': 0, 'skipped': 0, 'failed': 1}

summary = {'total': 0, 'saved': 0, 'dup': 0, 'skipped': 0, 'failed': 0, 'partial': 0, 'channels': {}}
start_ch = '04'
for ch in [f'{i:02d}' for i in range(int(start_ch), 33)]:
    res = process_channel(ch)
    summary['total'] += res['total']
    summary['saved'] += res['saved']
    summary['dup'] += res['dup']
    summary['skipped'] += res['skipped']
    summary['failed'] += res['failed']
    summary['partial'] += res.get('partial', 0)
    summary['channels'][ch] = res
    log('=== 중간 요약 ===')
    log(json.dumps(summary, ensure_ascii=False, indent=2))

log('=== 전체 이미지 배치 요약 ===')
log(json.dumps(summary, ensure_ascii=False, indent=2))
