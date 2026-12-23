# 261222-INVEST-008 Chart and Signal hub. READ_ONLY: overlay/warning only, no orders.
# Input: JSON list of {indicator, direction(-1..1), strength(0..1), ts}
# indicators: cobong macd stochastic dual_channel uga ict don_tu
# Output: {ok, flag, score, warning, used, dropped, indicators}
# Rollback: INVEST_HUB_CHART_V1=0 returns disabled. Live invest_src untouched until FLAG wiring ticket.
import json, os, sys
FLAG = 'INVEST_HUB_CHART_V1'
IND = {'cobong','macd','stochastic','dual_channel','uga','ict','don_tu'}
FORBIDDEN = {'order','place_order','execute_trade','buy','sell'}
def evaluate(rows):
    if os.environ.get(FLAG, '1') == '0':
        return {'ok': True, 'flag': 0, 'score': None, 'warning': 'disabled', 'used': 0, 'dropped': 0}
    if not isinstance(rows, list):
        return {'ok': False, 'error': 'input_not_list'}
    best = {}; dropped = 0
    for r in rows:
        if not isinstance(r, dict) or FORBIDDEN & set(r):
            dropped += 1; continue
        ind = r.get('indicator')
        try:
            d = float(r.get('direction')); s = float(r.get('strength', 1))
        except (TypeError, ValueError):
            dropped += 1; continue
        if ind not in IND or not (-1 <= d <= 1) or not (0 <= s <= 1):
            dropped += 1; continue
        if ind in best: dropped += 1
        if ind not in best or s > best[ind][1]: best[ind] = (d, s)
    if not best:
        return {'ok': False, 'error': 'no_valid_rows', 'dropped': dropped}
    score = sum(d*s for d, s in best.values()) / sum(s for d, s in best.values()) if sum(s for d, s in best.values()) else 0
    warn = 'strong_up' if score >= 0.5 else ('strong_down' if score <= -0.5 else 'mixed')
    return {'ok': True, 'flag': 1, 'score': round(score, 4), 'warning': warn, 'used': len(best), 'dropped': dropped, 'indicators': sorted(best), 'read_only': True}
def selftest():
    a = evaluate([{'indicator':'cobong','direction':1,'strength':1},{'indicator':'macd','direction':1,'strength':0.5}])
    b = evaluate([{'indicator':'macd','direction':-1,'strength':1},{'indicator':'macd','direction':1,'strength':0.2},{'indicator':'nope','direction':1}])
    c = evaluate([{'indicator':'ict','direction':1,'strength':2}])
    assert a['warning'] == 'strong_up' and a['used'] == 2, a
    assert b['warning'] == 'strong_down' and b['used'] == 1 and b['dropped'] == 2, b
    assert c['ok'] is False, c
    os.environ[FLAG] = '0'; assert evaluate([])['warning'] == 'disabled'; del os.environ[FLAG]
    print('SELFTEST_OK hub_chart_signal', a, b)
if __name__ == '__main__':
    if '--selftest' in sys.argv: selftest()
    else: print(json.dumps(evaluate(json.load(sys.stdin)), ensure_ascii=False))
