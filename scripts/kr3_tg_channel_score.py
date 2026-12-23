#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""텔레그램 37채널 사후 적중률 성적표 (0토큰 정규식 파싱 + prices.db 대조)
읽기 전용. 삭제 0건. 산출물: 채널_적중률_성적표.json, 채널_적중률_요약.md, 핵심채널_Top10.json
"""
import os, re, json, sqlite3, datetime, statistics, sys, time

BASE = '/mnt/nas_10tb/hermes/02_투자_자산/투자자료/텔레그램 채널 자료'
OUT = '/mnt/nas_10tb/hermes/02_투자_자산/투자자료/03_실전_지식팩'
DB = '/home/fred9303/.hermes/data/prices.db'
LOG = '/tmp/kr3_tg_score.log'

def log(m):
    with open(LOG, 'a', encoding='utf-8') as f:
        f.write('%s %s\n' % (datetime.datetime.now().strftime('%H:%M:%S'), m))

SYMS = {'NVDA': 'NVDA', '엔비디아': 'NVDA', '엔비디아주가': 'NVDA',
        'TSLA': 'TSLA', '테슬라': 'TSLA',
        'TQQQ': 'TQQQ', '나스닥3배': 'TQQQ',
        'GOOGL': 'GOOGL', 'GOOG': 'GOOGL', '구글': 'GOOGL', '알파벳': 'GOOGL',
        'BTC': 'BTC-USD', 'BTC-USD': 'BTC-USD', '비트코인': 'BTC-USD',
        '005930.KS': '005930.KS', '삼성전자': '005930.KS',
        '005380.KS': '005380.KS', '현대차': '005380.KS', '현대자동차': '005380.KS'}

UP = ('매수', '비중확대', '비중 확대', '롱', '담아', '매집', '신규매수', '매수세', '상승', '강세', '목표가 상향', '줍줍', '매수하')
DOWN = ('매도', '비중축소', '비중 축소', '숏', '손절', '익절', '차익실현', '차익 실현', '청산', '약세', '하락', '목표가 하향')

MSG_SPLIT = re.compile(r'<div class="message')
DATE_RE = re.compile(r'title="(\d{2})\.(\d{2})\.(\d{4}) (\d{2}):(\d{2}):(\d{2})')
TEXT_RE = re.compile(r'<div class="text">(.*?)</div>', re.S)
TAG_RE = re.compile(r'<[^>]+>')
SYM_RE = re.compile(r'(?<![A-Za-z0-9])(BTC-USD|005930\.KS|005380\.KS|TQQQ|NVDA|TSLA|GOOGL|GOOG|BTC)(?![A-Za-z0-9])')


def clean(s):
    s = s.replace('<br>', ' ').replace('<br/>', ' ').replace('<br />', ' ')
    s = TAG_RE.sub(' ', s)
    s = s.replace('&quot;', '"').replace('&amp;', '&').replace('&lt;', '<').replace('&gt;', '>').replace('&nbsp;', ' ')
    return re.sub(r'\s+', ' ', s).strip()


def price_series():
    c = sqlite3.connect('file:%s?mode=ro' % DB, uri=True, timeout=15)
    d = {}
    for sym, date, close in c.execute('select symbol,date,close from ohlc order by symbol,date'):
        d.setdefault(sym, []).append((date, close))
    c.close()
    return d


def close_on_or_after(series, day):
    for dt, cl in series:
        if dt >= day:
            return dt, cl
    return None, None


def add_days(day, n):
    return (datetime.date.fromisoformat(day) + datetime.timedelta(days=n)).isoformat()


def main():
    t0 = time.time()
    series = price_series()
    log('prices.db symbols=%s' % sorted(series))
    chans = sorted([n for n in os.listdir(BASE) if os.path.isdir(os.path.join(BASE, n))])
    per_channel = {}
    signals = []
    total_msgs = 0
    for ch in chans:
        dp = os.path.join(BASE, ch)
        st = {'channel': ch, 'messages': 0, 'files': 0, 'signals': 0, 'matched': 0,
              'ret1w': [], 'ret1m': [], 'ret3m': [], 'win1w': 0, 'win1m': 0, 'win3m': 0,
              'n1w': 0, 'n1m': 0, 'n3m': 0, 'first': '', 'last': ''}
        files = sorted([f for f in os.listdir(dp) if f.endswith('.html')])
        for f in files:
            try:
                s = open(os.path.join(dp, f), encoding='utf-8', errors='replace').read()
            except Exception as e:
                log('read fail %s %s' % (f, e)); continue
            st['files'] += 1
            chunks = MSG_SPLIT.split(s)
            for c in chunks[1:]:
                dm = DATE_RE.search(c[:600])
                tm = TEXT_RE.search(c)
                if not tm:
                    continue
                st['messages'] += 1
                total_msgs += 1
                if not dm:
                    continue
                d, mo, y = dm.group(1), dm.group(2), dm.group(3)
                day = '%s-%s-%s' % (y, mo, d)
                if not st['first'] or day < st['first']:
                    st['first'] = day
                if day > st['last']:
                    st['last'] = day
                txt = clean(tm.group(1))
                if not txt:
                    continue
                found = set()
                # symbol detection: english patterns in upper, korean names in raw
                up_txt = txt.upper()
                for m in SYM_RE.finditer(up_txt):
                    found.add(SYMS.get(m.group(1), None))
                for k, v in SYMS.items():
                    if k.isascii():
                        continue
                    if k in txt:
                        found.add(v)
                found.discard(None)
                if not found:
                    continue
                dirn = 0
                if any(k in txt for k in UP):
                    dirn += 1
                if any(k in txt for k in DOWN):
                    dirn -= 1
                if dirn == 0:
                    continue
                st['signals'] += 1
                for sym in found:
                    signals.append({'channel': ch, 'date': day, 'symbol': sym, 'dir': dirn})
        per_channel[ch] = st
    log('parsed channels=%d messages=%d signals=%d (%.1fs)' % (len(per_channel), total_msgs, len(signals), time.time() - t0))

    # 대조
    detail = []
    for sg in signals:
        ser = series.get(sg['symbol'])
        if not ser:
            continue
        entry_dt, entry = close_on_or_after(ser, sg['date'])
        if not entry:
            continue
        rec = {'channel': sg['channel'], 'date': sg['date'], 'symbol': sg['symbol'], 'dir': sg['dir'], 'entry': entry_dt}
        for tag, days in (('1w', 7), ('1m', 30), ('3m', 90)):
            edt, ecl = close_on_or_after(ser, add_days(entry_dt, days))
            if not ecl:
                rec[tag] = None
                continue
            r = (ecl / entry - 1.0) * 100.0 * sg['dir']
            rec[tag] = round(r, 2)
        st = per_channel[sg['channel']]
        st['matched'] += 1
        for tag in ('1w', '1m', '3m'):
            v = rec.get(tag)
            if v is None:
                continue
            st['ret' + tag].append(v)
            st['n' + tag] += 1
            if v > 0:
                st['win' + tag] += 1
        detail.append(rec)
    log('matched=%d' % len(detail))

    rows = []
    for ch, st in per_channel.items():
        r = {'channel': ch, 'messages': st['messages'], 'files': st['files'], 'signals': st['signals'],
             'matched': st['matched'], 'first': st['first'], 'last': st['last']}
        for tag in ('1w', '1m', '3m'):
            n = st['n' + tag]
            r['n' + tag] = n
            r['avg' + tag] = round(statistics.fmean(st['ret' + tag]), 2) if n else None
            r['win' + tag] = round(100.0 * st['win' + tag] / n, 1) if n else None
        rows.append(r)
    rows.sort(key=lambda x: (-(x['matched'] or 0), -(x['signals'] or 0)))

    # Top10: 대조 표본이 있는 채널 중 (matched, 1m 평균) 기준
    cand = [r for r in rows if (r['matched'] or 0) >= 3]
    cand.sort(key=lambda x: (-(x['matched'] or 0), -(x['avg1m'] if x['avg1m'] is not None else -999)))
    top10 = cand[:10]

    out = {'generated_at': datetime.datetime.now().isoformat(timespec='seconds'),
           'source_dir': BASE, 'channels_scanned': len(per_channel), 'messages_parsed': total_msgs,
           'signals': len(signals), 'matched_signals': len(detail),
           'price_symbols': sorted(series), 'channels': rows,
           'note': '방향성 키워드(매수/비중확대 vs 매도/비중축소)가 같은 메시지에 있으면 신호에서 제외. 수익률은 prices.db 종가 기준이며 보유 7/30/90일 뒤 가장 가까운 거래일 종가와 비교.'}
    os.makedirs(OUT, exist_ok=True)
    with open(os.path.join(OUT, '채널_적중률_성적표.json'), 'w', encoding='utf-8') as f:
        json.dump(out, f, ensure_ascii=False, indent=1)
    with open(os.path.join(OUT, '핵심채널_Top10.json'), 'w', encoding='utf-8') as f:
        json.dump({'generated_at': out['generated_at'], 'criteria': 'matched>=3, 대조표본 수 우선·1개월 평균수익률 차순', 'top10': top10}, f, ensure_ascii=False, indent=1)

    L = []
    L.append('# 텔레그램 채널 사후 적중률 성적표 (요약)')
    L.append('')
    L.append('- 생성: %s · 0토큰 정규식 파싱 + prices.db 종가 대조 (READ_ONLY, 삭제 0건)' % out['generated_at'])
    L.append('- 스캔: 채널 %d개 · HTML %d개 · 메시지 %d건 · 방향성 신호 %d건 · 가격 대조 성공 %d건' % (
        out['channels_scanned'], sum(r['files'] for r in rows), total_msgs, len(signals), len(detail)))
    L.append('- 가격 대조 가능 종목(prices.db): %s' % ', '.join(out['price_symbols']))
    L.append('')
    L.append('## 핵심 채널 Top 10')
    L.append('')
    L.append('| # | 채널 | 대조표본 | 1주 평균 | 1주 승률 | 1개월 평균 | 1개월 승률 | 3개월 평균 | 3개월 승률 |')
    L.append('|---|---|---|---|---|---|---|---|---|')
    for i, r in enumerate(top10, 1):
        def fmt(v, s='%'):
            return '-' if v is None else ('%s%s' % (v, s))
        L.append('| %d | %s | %d | %s | %s | %s | %s | %s | %s |' % (
            i, r['channel'], r['matched'], fmt(r['avg1w']), fmt(r['win1w']), fmt(r['avg1m']), fmt(r['win1m']),
            fmt(r['avg3m']), fmt(r['win3m'])))
    L.append('')
    L.append('## 전체 채널 (대조표본 순)')
    L.append('')
    L.append('| 채널 | 메시지 | 신호 | 대조 | 기간 | 1개월 평균 | 1개월 승률 |')
    L.append('|---|---|---|---|---|---|---|')
    for r in rows:
        L.append('| %s | %d | %d | %d | %s~%s | %s | %s |' % (
            r['channel'], r['messages'], r['signals'], r['matched'], r['first'] or '-', r['last'] or '-',
            '-' if r['avg1m'] is None else '%s%%' % r['avg1m'],
            '-' if r['win1m'] is None else '%s%%' % r['win1m']))
    L.append('')
    L.append('## 한계')
    L.append('- prices.db 에 있는 7종목만 대조 가능 — 한국 종목 대부분·코인 알트·미국 개별주는 표본 0으로 남는다.')
    L.append('- 방향성은 키워드 규칙 기반이라 리포트·인용문의 "매수"도 신호로 잡힌다(과대 계상 가능).')
    L.append('- 진입가는 언급일 이후 첫 거래일 종가, 청산은 +7/30/90일 이후 첫 거래일 종가.')
    with open(os.path.join(OUT, '채널_적중률_요약.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(L) + '\n')
    log('DONE top10=%d total=%.1fs' % (len(top10), time.time() - t0))
    print('OK channels=%d messages=%d signals=%d matched=%d top10=%d' % (
        len(per_channel), total_msgs, len(signals), len(detail), len(top10)))


if __name__ == '__main__':
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
