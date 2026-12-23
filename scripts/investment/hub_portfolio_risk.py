# 261222-INVEST-009 Portfolio and Risk hub. READ_ONLY scoring only, no orders.
# Input: JSON list of {symbol, weight(0..1), pnl_pct, fee_pct, tax_pct}
# Output: {ok, flag, net_pnl_pct, hhi, max_weight, risk, used, dropped}
# net = sum(weight*(pnl-fee-tax)); hhi = sum(weight^2). Rollback: INVEST_HUB_PORTFOLIO_V1=0.
import json, os, sys
FLAG = 'INVEST_HUB_PORTFOLIO_V1'
FORBIDDEN = {'order','place_order','execute_trade','buy','sell'}
def evaluate(rows):
    if os.environ.get(FLAG, '1') == '0':
        return {'ok': True, 'flag': 0, 'risk': 'disabled', 'used': 0, 'dropped': 0}
    if not isinstance(rows, list):
        return {'ok': False, 'error': 'input_not_list'}
    used = []; dropped = 0; seen = set()
    for r in rows:
        if not isinstance(r, dict) or FORBIDDEN & set(r):
            dropped += 1; continue
        sym = str(r.get('symbol','')).strip()
        try:
            w = float(r.get('weight')); pnl = float(r.get('pnl_pct', 0))
            fee = float(r.get('fee_pct', 0)); tax = float(r.get('tax_pct', 0))
        except (TypeError, ValueError):
            dropped += 1; continue
        if not sym or sym in seen or not (0 < w <= 1) or fee < 0 or tax < 0:
            dropped += 1; continue
        seen.add(sym); used.append((sym, w, pnl, fee, tax))
    if not used:
        return {'ok': False, 'error': 'no_valid_rows', 'dropped': dropped}
    total_w = sum(w for _, w, *_ in used)
    if total_w > 1.0001:
        return {'ok': False, 'error': 'weight_sum_over_1', 'weight_sum': round(total_w, 4), 'dropped': dropped}
    net = sum(w*(pnl-fee-tax) for _, w, pnl, fee, tax in used)
    hhi = sum(w*w for _, w, *_ in used); mx = max(w for _, w, *_ in used)
    risk = 'concentrated' if mx >= 0.5 or hhi >= 0.35 else ('watch' if mx >= 0.3 else 'diversified')
    return {'ok': True, 'flag': 1, 'net_pnl_pct': round(net, 4), 'hhi': round(hhi, 4), 'max_weight': mx, 'weight_sum': round(total_w, 4), 'risk': risk, 'used': len(used), 'dropped': dropped, 'read_only': True}
def selftest():
    a = evaluate([{'symbol':'AAA','weight':0.2,'pnl_pct':10,'fee_pct':0.1,'tax_pct':1},{'symbol':'BBB','weight':0.2,'pnl_pct':-5}])
    b = evaluate([{'symbol':'AAA','weight':0.8,'pnl_pct':1},{'symbol':'AAA','weight':0.1,'pnl_pct':1}])
    c = evaluate([{'symbol':'AAA','weight':0.7},{'symbol':'BBB','weight':0.7}])
    assert a['risk'] == 'diversified' and abs(a['net_pnl_pct'] - 0.78) < 1e-9, a
    assert b['risk'] == 'concentrated' and b['used'] == 1 and b['dropped'] == 1, b
    assert c['ok'] is False and c['error'] == 'weight_sum_over_1', c
    os.environ[FLAG] = '0'; assert evaluate([])['risk'] == 'disabled'; del os.environ[FLAG]
    print('SELFTEST_OK hub_portfolio_risk', a, b)
if __name__ == '__main__':
    if '--selftest' in sys.argv: selftest()
    else: print(json.dumps(evaluate(json.load(sys.stdin)), ensure_ascii=False))
