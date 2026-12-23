# 261222-INVEST-006 Macro and Regime hub. READ_ONLY: no order or trade execution.
# Input: JSON list of {source, category, direction(-1..1), weight(>0), ts}
# categories: rates fx liquidity stablecoin onchain macro telegram youtube
# Output: {ok, flag, regime, score, used, dropped, by_category}
# Rollback: INVEST_HUB_MACRO_V1=0 returns disabled without computing.
import json, os, sys
FLAG = 'INVEST_HUB_MACRO_V1'
CATS = {'rates','fx','liquidity','stablecoin','onchain','macro','telegram','youtube'}
FORBIDDEN = {'order','place_order','execute_trade','buy','sell'}
def enabled():
    return os.environ.get(FLAG, '1') != '0'
def evaluate(rows):
    if not enabled():
        return {'ok': True, 'flag': 0, 'regime': 'disabled', 'score': None, 'used': 0, 'dropped': 0, 'by_category': {}}
    if not isinstance(rows, list):
        return {'ok': False, 'error': 'input_not_list'}
    seen = set(); used = []; dropped = 0; by = {}
    for r in rows:
        if not isinstance(r, dict) or FORBIDDEN & set(r):
            dropped += 1; continue
        cat = r.get('category'); src = str(r.get('source','')).strip()
        try:
            d = float(r.get('direction')); w = float(r.get('weight', 1))
        except (TypeError, ValueError):
            dropped += 1; continue
        key = (src, cat, str(r.get('ts','')))
        if cat not in CATS or not src or not (-1 <= d <= 1) or w <= 0 or key in seen:
            dropped += 1; continue
        seen.add(key); used.append((d, w)); by[cat] = by.get(cat, 0) + 1
    if not used:
        return {'ok': False, 'error': 'no_valid_rows', 'dropped': dropped}
    score = sum(d*w for d, w in used) / sum(w for d, w in used)
    regime = 'risk_on' if score >= 0.25 else ('risk_off' if score <= -0.25 else 'neutral')
    return {'ok': True, 'flag': 1, 'regime': regime, 'score': round(score, 4), 'used': len(used), 'dropped': dropped, 'by_category': by, 'read_only': True}
def selftest():
    a = evaluate([{'source':'a','category':'rates','direction':1,'weight':2,'ts':'t1'},{'source':'b','category':'fx','direction':0.5,'ts':'t1'}])
    b = evaluate([{'source':'a','category':'rates','direction':-1,'ts':'t1'},{'source':'a','category':'rates','direction':-1,'ts':'t1'},{'source':'x','category':'bad','direction':1,'ts':'t'}])
    c = evaluate([{'source':'a','category':'macro','direction':1,'order':1,'ts':'t'}])
    assert a['regime'] == 'risk_on' and a['used'] == 2, a
    assert b['regime'] == 'risk_off' and b['used'] == 1 and b['dropped'] == 2, b
    assert c['ok'] is False, c
    os.environ[FLAG] = '0'; assert evaluate([])['regime'] == 'disabled'; del os.environ[FLAG]
    print('SELFTEST_OK hub_macro_regime', a, b)
if __name__ == '__main__':
    if '--selftest' in sys.argv: selftest()
    else: print(json.dumps(evaluate(json.load(sys.stdin)), ensure_ascii=False))
