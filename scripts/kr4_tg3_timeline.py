#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261221-TG3 — 핵심 채널 Top10 종목별 타임라인 카드 + 온디맨드 차트 OCR(loadavg<2.5 게이트)
읽기 전용. 삭제·이동 0건. 토큰 0(정규식 파싱).
산출물: TG3_종목별_타임라인_카드.json / TG3_종목별_타임라인.md / TG3_OCR_대기목록.json
"""
import os, re, json, sqlite3, datetime, time, statistics

BASE = '/mnt/nas_10tb/hermes/02_투자_자산/투자자료/텔레그램 채널 자료'
OUT = '/mnt/nas_10tb/hermes/02_투자_자산/투자자료/03_실전_지식팩'
DB = '/home/fred9303/.hermes/data/prices.db'
TOP10 = '/mnt/nas_10tb/hermes/02_투자_자산/투자자료/03_실전_지식팩/핵심채널_Top10.json'
LOG = '/tmp/kr4_tg3.log'
LOAD_GATE = 2.5

SYMS = {'NVDA': 'NVDA', '엔비디아': 'NVDA', '엔비디아주가': 'NVDA',
        'TSLA': 'TSLA', '테슬라': 'TSLA',
        'GOOGL': 'GOOGL', 'GOOG': 'GOOGL', '구글': 'GOOGL', '알파벳': 'GOOGL',
        'BTC': 'BTC-USD', 'BTC-USD': 'BTC-USD', '비트코인': 'BTC-USD',
        '005930.KS': '005930.KS', '삼성전자': '005930.KS',
        '005380.KS': '005380.KS', '현대차': '005380.KS', '현대자동차': '005380.KS'}
TARGETS = ['NVDA', 'TSLA', 'GOOGL', 'BTC-USD', '005930.KS', '005380.KS']
UP = ('매수', '비중확대', '비중 확대', '롱', '담아', '매집', '신규매수', '매수세', '상승', '강세', '목표가 상향', '줍줍', '매수하')
DOWN = ('매도', '비중축소', '비중 축소', '숏', '손절', '익절', '차익실현', '차익 실현', '청산', '약세', '하락', '목표가 하향')

MSG_SPLIT = re.compile(r'<div class="message')
DATE_RE = re.compile(r'title="(\d{2})\.(\d{2})\.(\d{4}) (\d{2}):(\d{2}):(\d{2})')
TEXT_RE = re.compile(r'<div class="text">(.*?)</div>', re.S)
TAG_RE = re.compile(r'<[^>]+>')
SYM_RE = re.compile(r'(?<![A-Za-z0-9])(BTC-USD|005930\.KS|005380\.KS|TQQQ|NVDA|TSLA|GOOGL|GOOG|BTC)(?![A-Za-z0-9])')
PHOTO_RE = re.compile(r'(photo_\d+@[\d\-_]+\.jpg)')


def log(m):
    with open(LOG, 'a', encoding='utf-8') as f:
        f.write('%s %s\n' % (datetime.datetime.now().strftime('%H:%M:%S'), m))


def clean(s):
    s = s.replace('<br>', ' ').replace('<br/>', ' ').replace('<br />', ' ')
    s = TAG_RE.sub(' ', s)
    s = (s.replace('&quot;', '"').replace('&amp;', '&').replace('&lt;', '<')
          .replace('&gt;', '>').replace('&nbsp;', ' '))
    return re.sub(r'\s+', ' ', s).strip()


def loadavg1():
    try:
        return float(open('/proc/loadavg').read().split()[0])
    except Exception:
        return 99.0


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


def img_path(channel, img):
    """텔레그램 export 는 첨부 이미지를 <channel>/photos/ 에 둔다(files/ 아님). 둘 다 확인."""
    for sub in ('photos', 'files', ''):
        p = os.path.join(BASE, channel, sub, img) if sub else os.path.join(BASE, channel, img)
        if os.path.exists(p):
            return p
    return os.path.join(BASE, channel, 'photos', img)


def top10_channels():
    try:
        d = json.load(open(TOP10, encoding='utf-8'))
        return [r['channel'] for r in d.get('top10', [])], d.get('generated_at', '')
    except Exception as e:
        log('top10 read fail %s' % e)
        return [], ''


def scan(chans):
    """Top10 채널 HTML → 종목별 언급 신호 + 차트 이미지 후보"""
    mentions = {s: [] for s in TARGETS}
    chart_imgs = []
    stats = {'channels': 0, 'files': 0, 'messages': 0, 'signals': 0, 'photos': 0}
    for ch in chans:
        dp = os.path.join(BASE, ch)
        if not os.path.isdir(dp):
            log('skip missing channel %s' % ch)
            continue
        stats['channels'] += 1
        for f in sorted(x for x in os.listdir(dp) if x.endswith('.html')):
            try:
                s = open(os.path.join(dp, f), encoding='utf-8', errors='replace').read()
            except Exception as e:
                log('read fail %s/%s %s' % (ch, f, e))
                continue
            stats['files'] += 1
            for c in MSG_SPLIT.split(s)[1:]:
                dm = DATE_RE.search(c[:600])
                tm = TEXT_RE.search(c)
                if not tm:
                    continue
                stats['messages'] += 1
                photos = PHOTO_RE.findall(c)
                if photos:
                    stats['photos'] += len(photos)
                if not dm:
                    continue
                day = '%s-%s-%s' % (dm.group(3), dm.group(2), dm.group(1))
                txt = clean(tm.group(1))
                if not txt:
                    continue
                found = set()
                up_txt = txt.upper()
                for m in SYM_RE.finditer(up_txt):
                    found.add(SYMS.get(m.group(1)))
                for k, v in SYMS.items():
                    if not k.isascii() and k in txt:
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
                stats['signals'] += 1
                for sym in found:
                    if sym in mentions:
                        mentions[sym].append({'channel': ch, 'date': day,
                                              'dir': dirn, 'text': txt[:220],
                                              'photos': photos[:2]})
                if photos and dirn != 0:
                    chart_imgs.append({'channel': ch, 'date': day,
                                       'img': photos[0], 'dir': dirn,
                                       'symbols': sorted(x for x in found if x)})
    return mentions, chart_imgs, stats


def build_cards(mentions, series):
    cards = []
    for sym in TARGETS:
        ms = sorted(mentions.get(sym, []), key=lambda x: x['date'])
        if not ms:
            cards.append({'symbol': sym, 'mentions': 0, 'note': '이 채널군에서 방향성 언급 0건'})
            continue
        ser = series.get(sym, [])
        # 월별 언급 수
        by_month = {}
        for m in ms:
            by_month[m['date'][:7]] = by_month.get(m['date'][:7], 0) + 1
        months = sorted(by_month)[-12:]
        # 채널별
        by_ch = {}
        for m in ms:
            by_ch[m['channel']] = by_ch.get(m['channel'], 0) + 1
        top_ch = sorted(by_ch.items(), key=lambda x: -x[1])[:5]
        # 언급 후 30일 수익률(방향 반영)
        rets = []
        for m in ms:
            edt, ecl = close_on_or_after(ser, m['date'])
            if not ecl:
                continue
            xdt, xcl = close_on_or_after(ser, add_days(edt, 30))
            if not xcl or ecl == 0:
                continue
            rets.append(((xcl - ecl) / ecl * 100.0) * (1 if m['dir'] > 0 else -1))
        cur = ser[-1] if ser else (None, None)
        cards.append({
            'symbol': sym,
            'mentions': len(ms),
            'first': ms[0]['date'], 'last': ms[-1]['date'],
            'bull': sum(1 for m in ms if m['dir'] > 0),
            'bear': sum(1 for m in ms if m['dir'] < 0),
            'channels': len(by_ch),
            'top_channels': [{'channel': c, 'n': n} for c, n in top_ch],
            'by_month': [{'month': mo, 'n': by_month[mo]} for mo in months],
            'signal_ret30_avg': round(statistics.mean(rets), 2) if rets else None,
            'signal_ret30_n': len(rets),
            'signal_win30': round(100.0 * sum(1 for r in rets if r > 0) / len(rets), 1) if rets else None,
            'price_last': {'date': cur[0], 'close': cur[1]} if cur[0] else None,
            'recent': [{'date': m['date'], 'channel': m['channel'], 'dir': m['dir'],
                        'text': m['text'][:150]} for m in ms[-5:]],
        })
    return cards


def render_md(cards, stats, chart_imgs, ocr_plan, ocr_ran, load1, ocr_results=None):
    L = []
    L.append('# TG3 종목별 텔레그램 언급 타임라인 카드')
    L.append('')
    L.append('- 생성: %s · 0토큰 정규식 파싱(READ_ONLY, 삭제·이동 0건)' % datetime.datetime.now().strftime('%Y-%m-%dT%H:%M:%S'))
    L.append('- 대상: 핵심 채널 Top10 · HTML %d개 · 메시지 %d건 · 방향성 신호 %d건'
             % (stats['files'], stats['messages'], stats['signals']))
    L.append('- 차트 이미지 언급: %d장(온디맨드 OCR 후보)' % len(chart_imgs))
    L.append('- OCR 게이트(loadavg < %.1f): 실행 시 loadavg %.2f → %s'
             % (LOAD_GATE, load1, '실행함' if ocr_ran else '건너뜀(부하 초과)'))
    L.append('')
    L.append('## 카드')
    L.append('')
    for c in cards:
        if not c.get('mentions'):
            L.append('### %s — 언급 없음' % c['symbol'])
            L.append('')
            L.append('- %s' % c.get('note', ''))
            L.append('')
            continue
        L.append('### %s' % c['symbol'])
        L.append('')
        L.append('- 언급 %d건 (%s ~ %s) · 상승 %d / 하락 %d · 채널 %d곳'
                 % (c['mentions'], c['first'], c['last'], c['bull'], c['bear'], c['channels']))
        if c['price_last']:
            L.append('- 최근 종가: %s %s' % (c['price_last']['date'], c['price_last']['close']))
        if c['signal_ret30_avg'] is not None:
            L.append('- 언급 후 30일 평균 수익률(방향 반영): %+.2f%% · 승률 %.1f%% · 표본 %d'
                     % (c['signal_ret30_avg'], c['signal_win30'], c['signal_ret30_n']))
        L.append('- 많이 말한 채널: ' + ', '.join('%s(%d)' % (x['channel'], x['n']) for x in c['top_channels']))
        L.append('- 월별 언급: ' + ', '.join('%s %d' % (x['month'], x['n']) for x in c['by_month']))
        L.append('')
        L.append('| 날짜 | 채널 | 방향 | 본문(발췌) |')
        L.append('|---|---|---|---|')
        for r in c['recent']:
            L.append('| %s | %s | %s | %s |' % (r['date'], r['channel'],
                                                '상승' if r['dir'] > 0 else '하락',
                                                r['text'].replace('|', '/').replace('\n', ' ')))
        L.append('')
    L.append('## 차트 OCR')
    L.append('')
    if ocr_results:
        L.append('- 이번 회차 OCR %d장 실행 · 아래는 읽어 낸 글(앞 300자)' % len(ocr_results))
        L.append('')
        for r in ocr_results[:20]:
            L.append('- %s · %s · %s — %s' % (r['date'], r['channel'], r['img'],
                                              r['text'][:300].replace('\n', ' ')))
    else:
        L.append('- 이번 회차 실행 0장 (loadavg %.2f ≥ 게이트 %.1f).' % (load1, LOAD_GATE))
        L.append('- 차트 이미지 후보 %d장을 `TG3_OCR_대기목록.json` 에 적재했다. 부하가 내려가면 같은 스크립트를 다시 돌리면 이어서 읽는다.' % len(ocr_plan))
    L.append('')
    L.append('## 한계')
    L.append('- 방향성은 키워드 규칙이라 리포트·인용문의 "매수"도 신호로 잡힌다(상한선으로 읽을 것).')
    L.append('- 30일 수익률은 언급일 이후 첫 거래일 종가 대비 +30일 이후 첫 종가.')
    L.append('- OCR은 차트 이미지 파일을 `/tmp`로 복사해 tesseract로 읽는 방식이며, 부하 게이트를 통과해야 실행된다.')
    L.append('- 이 리포트는 매매 판단을 하지 않는다. 출처·건수만 기록한다.')
    with open(os.path.join(OUT, 'TG3_종목별_타임라인.md'), 'w', encoding='utf-8') as f:
        f.write('\n'.join(L) + '\n')


def main():
    t0 = time.time()
    chans, top10_gen = top10_channels()
    log('top10 channels=%d gen=%s' % (len(chans), top10_gen))
    series = price_series()
    mentions, chart_imgs, stats = scan(chans)
    log('scan %s (%.1fs)' % (stats, time.time() - t0))
    cards = build_cards(mentions, series)
    with open(os.path.join(OUT, 'TG3_종목별_타임라인_카드.json'), 'w', encoding='utf-8') as f:
        json.dump({'generated_at': datetime.datetime.now().isoformat(timespec='seconds'),
                   'source': 'telegram Top10 channels (regex, 0 token)',
                   'loadavg_gate': LOAD_GATE,
                   'stats': stats, 'cards': cards}, f, ensure_ascii=False, indent=1)
    # OCR 대기 목록
    plan = []
    for ci in chart_imgs[:200]:
        src = img_path(ci['channel'], ci['img'])
        plan.append({'channel': ci['channel'], 'date': ci['date'], 'img': ci['img'],
                     'path': src, 'exists': os.path.exists(src),
                     'dir': ci['dir'], 'symbols': ci['symbols']})
    with open(os.path.join(OUT, 'TG3_OCR_대기목록.json'), 'w', encoding='utf-8') as f:
        json.dump({'generated_at': datetime.datetime.now().isoformat(timespec='seconds'),
                   'loadavg_gate': LOAD_GATE, 'total_chart_images': len(chart_imgs),
                   'queued': len(plan), 'items': plan}, f, ensure_ascii=False, indent=1)
    load1 = loadavg1()
    ocr_ran = False
    ocr_results = []
    if load1 < LOAD_GATE and plan:
        try:
            import shutil, subprocess, tempfile
            for it in plan:
                if loadavg1() >= LOAD_GATE:
                    break
                src = it.get('path') or img_path(it['channel'], it['img'])
                if not os.path.exists(src):
                    continue
                tmpd = tempfile.mkdtemp(prefix='kr4tg3_')
                dst = os.path.join(tmpd, 'chart.png')
                try:
                    shutil.copyfile(src, dst)
                    r = subprocess.run(['tesseract', dst, 'stdout', '-l', 'kor+eng'],
                                       capture_output=True, timeout=60)
                    txt = re.sub(r'\s+', ' ', r.stdout.decode('utf-8', 'replace')).strip()
                except Exception as e:
                    log('ocr fail %s %s' % (it['img'], e))
                    txt = ''
                finally:
                    shutil.rmtree(tmpd, ignore_errors=True)
                if txt:
                    ocr_results.append({'channel': it['channel'], 'date': it['date'],
                                        'img': it['img'], 'symbols': it['symbols'],
                                        'dir': it['dir'], 'text': txt[:600]})
                    it['ocr_done'] = True
            ocr_ran = bool(ocr_results)
            log('ocr ran on %d images' % len(ocr_results))
        except Exception as e:
            log('ocr fail %s' % e)
    else:
        log('ocr skipped loadavg=%.2f gate=%.1f' % (load1, LOAD_GATE))
    with open(os.path.join(OUT, 'TG3_OCR_결과.json'), 'w', encoding='utf-8') as f:
        json.dump({'generated_at': datetime.datetime.now().isoformat(timespec='seconds'),
                   'loadavg_gate': LOAD_GATE, 'loadavg_at_run': load1,
                   'ran': ocr_ran, 'ocr_count': len(ocr_results),
                   'note': 'loadavg >= gate 이면 비어 있고, TG3_OCR_대기목록.json 이 이어받는다.',
                   'results': ocr_results}, f, ensure_ascii=False, indent=1)
    render_md(cards, stats, chart_imgs, plan, ocr_ran, load1, ocr_results)
    print('OK channels=%d files=%d messages=%d signals=%d chart_imgs=%d load=%.2f ocr=%s %.1fs'
          % (stats['channels'], stats['files'], stats['messages'], stats['signals'],
             len(chart_imgs), load1, ocr_ran, time.time() - t0))


if __name__ == '__main__':
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
