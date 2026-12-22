"""투자자료 색인: pdf_image_pending 항목만 OCR 로 채우는 백필(261221-INVF-P2 잔여분).
- 기존 invest_archive_index.ocr_one() 을 그대로 재사용한다(엔진·메타 동일).
- 부하 가드: load1 >= LOAD_LIMIT 이면 즉시 중단(다음 실행으로 넘김).
- 대상: source_type == 'pdf_image_pending' (텍스트 레이어 없는 스캔 PDF)
- 색인 파일은 백업 후 원자적 교체. --limit 으로 회당 처리량 제한.
"""
import argparse, json, os, shutil, sys, time, importlib.util

SC = os.path.expanduser('~/.hermes/scripts/invest_archive_index.py')
spec = importlib.util.spec_from_file_location('iai', SC)
iai = importlib.util.module_from_spec(spec)
spec.loader.exec_module(iai)

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--limit', type=int, default=8)
    ap.add_argument('--dry-run', action='store_true')
    a = ap.parse_args()

    idx = iai.INDEX_PATH
    d = json.load(open(idx, encoding='utf-8'))
    root = d['root']
    e = d['entries']
    todo = sorted(((v.get('size') or 0, k) for k, v in e.items()
                   if v.get('source_type') == 'pdf_image_pending'))
    print('pending=%d load1=%.2f limit=%d' % (len(todo), os.getloadavg()[0], a.limit))
    if a.dry_run:
        for s, k in todo[:a.limit]:
            print('  would OCR', s, k)
        return 0

    if os.getloadavg()[0] >= iai.LOAD_LIMIT:
        print('SKIP_LOAD')
        return 0

    done = fail = 0
    for s, k in todo[:a.limit]:
        if os.getloadavg()[0] >= iai.LOAD_LIMIT:
            print('STOP_LOAD after %d' % done)
            break
        p = os.path.join(root, k)
        if not os.path.exists(p):
            fail += 1
            continue
        try:
            res = iai.ocr_one(p)
            txt = res.get('text') or ''
            if not txt.strip():
                print('EMPTY', k)
                fail += 1
                continue
            it = e.setdefault(k, {'path': k})
            it.update({kk: vv for kk, vv in res.items() if kk != 'text'})
            it['text_len'] = len(txt)
            it['text'] = txt[:iai.PREVIEW_CHARS]
            done += 1
            print('OK %d %s %dB' % (done, k, it['text_len']))
        except Exception as ex:
            fail += 1
            print('ERR %s %s' % (k, ex))

    if not done:
        print('nothing written')
        return 0
    d['stats']['ocr_done'] = d['stats'].get('ocr_done', 0) + done
    d['stats']['ocr_backfill_at'] = time.strftime('%Y-%m-%dT%H:%M:%S')
    bak = idx + '.bak_kr3_ocr_%s' % time.strftime('%Y%m%d_%H%M%S')
    shutil.copy2(idx, bak)
    tmp = idx + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(d, f, ensure_ascii=False)
    os.replace(tmp, idx)
    print('WROTE done=%d fail=%d backup=%s size=%d' % (done, fail, bak, os.path.getsize(idx)))
    return 0

sys.exit(main())
