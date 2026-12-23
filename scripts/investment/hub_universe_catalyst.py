# 261222-INVEST-007 Universe & Catalyst hub. READ_ONLY: screening only, no orders/trades.
# Input : JSON list of row dicts (stdin) or evaluate(rows)
#   {symbol: "005930" | "NVDA" (필수),
#    source: awake52 | asset_power | giten13f | telegram | threads | catalyst,
#    score: 0..1 (선택, 없으면 1.0),
#    ts: 임의 문자열 (선택),
#    theme: 테마 이름 (선택), note: 메모 (선택)}
#   source 뜻
#     awake52     AWAKE 52주 신고가 (261222-INVEST-003/004 연결)
#     asset_power 자산제곱 1~5주차 종목선정
#     giten13f    지텐 13F·우상향
#     telegram    텔레그램 교차언급
#     threads     스레드 교차언급
#     catalyst    촉매/이벤트(반론 탐색기 입력 포함)
# Output: {ok, flag, candidates:[{symbol, sources, source_count, score, cross_confirmed, themes}],
#          watch:[{symbol, source, score}], used, dropped, read_only}
#   candidates = 서로 다른 source 2개 이상에서 잡힌 종목 (교차 확인)
#   watch      = source 1개뿐인 종목 (단독 신호)
# Rollback: INVEST_HUB_UNIVERSE_V1=0 returns disabled without computing.
# 절대 제약: 주문/체결 키(order, place_order, execute_trade, buy, sell)가 있으면 그 행을 버린다.
import json, os, sys
FLAG = 'INVEST_HUB_UNIVERSE_V1'
SOURCES = {'awake52', 'asset_power', 'giten13f', 'telegram', 'threads', 'catalyst'}
FORBIDDEN = {'order', 'place_order', 'execute_trade', 'buy', 'sell'}
MIN_SOURCES = 2


def enabled():
    return os.environ.get(FLAG, '1') != '0'


def evaluate(rows):
    if not enabled():
        return {'ok': True, 'flag': 0, 'candidates': [], 'watch': [],
                'used': 0, 'dropped': 0, 'read_only': True, 'disabled': True}
    if not isinstance(rows, list):
        return {'ok': False, 'error': 'input_not_list'}
    best = {}   # symbol -> {source: (score, theme)}
    dropped = 0
    seen = set()
    used = 0
    for r in rows:
        if not isinstance(r, dict) or FORBIDDEN & set(r):
            dropped += 1
            continue
        sym = str(r.get('symbol', '')).strip().upper()
        src = str(r.get('source', '')).strip()
        try:
            sc = float(r.get('score', 1.0))
        except (TypeError, ValueError):
            dropped += 1
            continue
        if not sym or src not in SOURCES or not (0 <= sc <= 1):
            dropped += 1
            continue
        key = (sym, src, str(r.get('ts', '')))
        if key in seen:
            dropped += 1
            continue
        seen.add(key)
        used += 1
        theme = str(r.get('theme', '')).strip()
        d = best.setdefault(sym, {})
        if src not in d or sc > d[src][0]:
            d[src] = (sc, theme or (d[src][1] if src in d else ''))
    if not best:
        return {'ok': False, 'error': 'no_valid_rows', 'dropped': dropped}
    candidates = []
    watch = []
    for sym, per in best.items():
        n = len(per)
        avg = sum(v[0] for v in per.values()) / n
        score = round(min(1.0, avg * (1 + 0.15 * (n - 1))), 4)
        themes = sorted({v[1] for v in per.values() if v[1]})
        if n >= MIN_SOURCES:
            candidates.append({'symbol': sym, 'sources': sorted(per), 'source_count': n,
                               'score': score, 'cross_confirmed': True, 'themes': themes})
        else:
            s, _ = next(iter(per.items()))
            watch.append({'symbol': sym, 'source': s, 'score': round(avg, 4)})
    candidates.sort(key=lambda c: (-c['score'], -c['source_count'], c['symbol']))
    watch.sort(key=lambda w: (-w['score'], w['symbol']))
    return {'ok': True, 'flag': 1, 'candidates': candidates, 'watch': watch,
            'used': used, 'dropped': dropped, 'read_only': True}


def selftest():
    a = evaluate([
        {'symbol': 'NVDA', 'source': 'awake52', 'score': 0.9, 'ts': 't1', 'theme': 'AI'},
        {'symbol': 'NVDA', 'source': 'giten13f', 'score': 0.8, 'ts': 't1', 'theme': 'AI'},
        {'symbol': 'NVDA', 'source': 'telegram', 'score': 0.7, 'ts': 't1'},
        {'symbol': 'AAA', 'source': 'catalyst', 'score': 0.5, 'ts': 't1'},
    ])
    b = evaluate([
        {'symbol': 'BBB', 'source': 'telegram', 'score': 0.4, 'ts': 't1'},
        {'symbol': 'BBB', 'source': 'telegram', 'score': 0.9, 'ts': 't1'},
        {'symbol': 'CCC', 'source': 'nope', 'score': 0.5, 'ts': 't1'},
        {'symbol': 'DDD', 'source': 'awake52', 'order': 1, 'ts': 't1'},
    ])
    c = evaluate([{'symbol': 'EEE', 'source': 'asset_power', 'score': 2}])
    assert a['ok'] and a['candidates'][0]['symbol'] == 'NVDA' and a['candidates'][0]['source_count'] == 3, a
    assert a['candidates'][0]['score'] == 1.0 and len(a['watch']) == 1, a
    assert b['ok'] and b['used'] == 1 and b['dropped'] == 3 and b['watch'][0]['score'] == 0.4, b
    assert c['ok'] is False and c['dropped'] == 1, c
    os.environ[FLAG] = '0'
    assert evaluate([])['flag'] == 0 and evaluate([])['disabled'] is True
    del os.environ[FLAG]
    print('SELFTEST_OK hub_universe_catalyst', a['candidates'][0], a['watch'][0], b['used'], b['dropped'])


if __name__ == '__main__':
    if '--selftest' in sys.argv:
        selftest()
    else:
        print(json.dumps(evaluate(json.load(sys.stdin)), ensure_ascii=False))
