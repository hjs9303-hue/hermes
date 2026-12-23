#!/usr/bin/env python3
"""집계 엔진 핵심 불변식만 단위 검증. 실제 배치 모듈 import 없이 로직만 테스트."""
import sys

# Simulate core counting/finalization logic from batch_image_02_32_v3.py
class PipelineStatus:
    SUCCESS = 'SUCCESS'

def compute_counts(results, media_msgs, candidates):
    saved = 0
    dup = 0
    err = 0
    for r in results:
        save = r.get('save') or {}
        if save.get('status') == PipelineStatus.SUCCESS or save.get('상태') == PipelineStatus.SUCCESS:
            saved += 1
        if save.get('status') == 'dup' or '중복' in str(save.get('상태', '')):
            dup += 1
        if not r.get('ok'):
            err += 1
    skipped = len(media_msgs) - len(candidates)
    return saved, dup, skipped, err

def finalize_and_count(results, failed_items, media_msgs, candidates):
    # This is the patched behavior
    for item in failed_items:
        results.append({'msg': item[0], 'ok': False, 'error': 'max retries exceeded', 'save': None})
    failed_items.clear()
    saved, dup, skipped, err = compute_counts(results, media_msgs, candidates)
    total = len(media_msgs)
    if total != saved + dup + skipped + err:
        raise AssertionError(
            f'집계 불일치: total={total}, saved={saved}, dup={dup}, skipped={skipped}, failed={err}'
        )
    return {'total': total, 'saved': saved, 'dup': dup, 'skipped': skipped, 'failed': err}

# Case 1: all success
results1 = [{'msg':'m1','ok':True,'save':{'status':'SUCCESS'}}, {'msg':'m2','ok':True,'save':{'status':'SUCCESS'}}]
r1 = finalize_and_count(results1, [], ['m1','m2'], ['m1','m2'])
assert r1 == {'total':2,'saved':2,'dup':0,'skipped':0,'failed':0}, r1

# Case 2: all fail after retries
results2 = []
r2 = finalize_and_count(results2, [('m3',None,None,None), ('m4',None,None,None)], ['m3','m4'], ['m3','m4'])
assert r2 == {'total':2,'saved':0,'dup':0,'skipped':0,'failed':2}, r2

# Case 3: mixed
results3 = [{'msg':'m5','ok':True,'save':{'status':'SUCCESS'}}, {'msg':'m6','ok':False}]
r3 = finalize_and_count(results3, [('m7',None,None,None)], ['m5','m6','m7'], ['m5','m6','m7'])
assert r3 == {'total':3,'saved':1,'dup':0,'skipped':0,'failed':2}, r3

# Case 4: skip included
results4 = [{'msg':'m8','ok':True,'save':{'status':'SUCCESS'}}]
r4 = finalize_and_count(results4, [], ['m8','m9'], ['m8'])
assert r4 == {'total':2,'saved':1,'dup':0,'skipped':1,'failed':0}, r4

# Case 5: original bug replay - failed items not added
results5 = [{'msg':'m10','ok':True,'save':{'status':'SUCCESS'}}]
failed5 = [('m11',None,None,None)]
saved, dup, skipped, err = compute_counts(results5, ['m10','m11'], ['m10','m11'])
assert saved + dup + skipped + err == 1  # bug: 1 != 2
# After fix:
r5 = finalize_and_count(results5, failed5, ['m10','m11'], ['m10','m11'])
assert r5 == {'total':2,'saved':1,'dup':0,'skipped':0,'failed':1}, r5

print('all invariant checks passed')
sys.exit(0)
