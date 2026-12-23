#!/usr/bin/env python3
"""채널 02 이미지 동시 처리 실험: 1/2/4 병렬도 비교."""
import os, sys, json, time, importlib.util, traceback
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor, as_completed

sys.path.insert(0, '/home/fred9303/.hermes/scripts')
sys.path.insert(0, '/home/fred9303/.hermes')
sys.path.insert(0, '/home/fred9303/.hermes/scripts/investment')
sys.path.insert(0, '/home/fred9303/.hermes/libs/core')

# DB env: canonical loader 우선, 실패시에만 환경변수 fallback
try:
    from libs.core.db_config import get_knowledge_db_config as _get_cfg
    DB_CONFIG = _get_cfg()
except Exception:
    DB_CONFIG = {
        "host": os.environ.get("DB_HOST", "localhost"),
        "port": int(os.environ.get("DB_PORT", "5435")),
        "dbname": os.environ.get("DB_NAME", "personalos"),
        "user": os.environ.get("DB_USER", "osuser"),
        "password": os.environ.get("DB_PASSWORD", ""),
    }
spec = importlib.util.spec_from_file_location('nas_investment_chart_pipeline', '/home/fred9303/.hermes/scripts/investment/nas_investment_chart_pipeline.py')
chart = importlib.util.module_from_spec(spec)
spec.loader.exec_module(chart)
spec2 = importlib.util.spec_from_file_location('canonical_paths', '/home/fred9303/.hermes/scripts/investment/canonical_paths.py')
cp = importlib.util.module_from_spec(spec2)
spec2.loader.exec_module(cp)
spec3 = importlib.util.spec_from_file_location('chatexport_common_parser', '/home/fred9303/.hermes/scripts/investment/chatexport_common_parser.py')
parser = importlib.util.module_from_spec(spec3)
spec3.loader.exec_module(parser)

channel = '02'
entry = cp.CHANNEL_CANONICAL[channel]
chart.HTML_PATH = entry['html']
chart.CHATEXPORT_DIR = entry['dir']
chart.NAS_ROOT = entry['dir'].parent
messages = parser.parse_chatexport(entry['html'])
media = [m for m in messages if m.get('media_refs')]

# load already processed message ids from DB
conn = psycopg2.connect(**DB_CONFIG)
cur = conn.cursor()
cur.execute("SELECT source_chunks->0->>'source_id' FROM concepts WHERE type='observation_candidate'")
processed = {r[0] for r in cur.fetchall() if r[0]}
cur.close(); conn.close()

# candidates not yet processed
cands = []
for m in media:
    mid = chart._msg_id(m)
    if mid in processed:
        continue
    img_path = chart.resolve_image_path(m.get('image_path') or (m['media_refs'][0] if m['media_refs'] else ''))
    if img_path and img_path.exists():
        cands.append((mid, img_path, m.get('text','')))
    if len(cands) >= 20:
        break

print('candidates:', len(cands))

def process_one(item):
    mid, img_path, text = item
    t0 = time.perf_counter()
    out = chart.analyze_image_llm(img_path, text)
    total = time.perf_counter() - t0
    if isinstance(out, tuple):
        out, dt = out
    else:
        dt = total
    return {
        'msg': mid,
        'vision_sec': round(dt, 3),
        'total_sec': round(total, 3),
        'ok': out is not None,
    }

results = {}
for workers in [1,2,4]:
    t1 = time.perf_counter()
    rows = []
    errs = 0
    with ThreadPoolExecutor(max_workers=workers) as ex:
        futs = [ex.submit(process_one, c) for c in cands]
        for fut in as_completed(futs):
            try:
                rows.append(fut.result())
            except Exception as e:
                errs += 1
                rows.append({'error': str(e)})
    total = time.perf_counter() - t1
    results[str(workers)] = {
        'total_sec': round(total, 3),
        'avg_total_sec': round(total/max(1,len(rows)), 3),
        'avg_vision_sec': round(sum(r.get('vision_sec',0) for r in rows)/max(1,len(rows)), 3),
        'min_vision_sec': round(min(r.get('vision_sec',0) for r in rows), 3),
        'max_vision_sec': round(max(r.get('vision_sec',0) for r in rows), 3),
        'success': sum(1 for r in rows if r.get('ok')),
        'errors': errs,
        'rows': rows,
    }

Path('/tmp/batch_parallel_profile.json').write_text(json.dumps(results, ensure_ascii=False, indent=2))
print(json.dumps(results, ensure_ascii=False))
