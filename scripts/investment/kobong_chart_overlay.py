#!/usr/bin/env python3
"""
kobong_chart_overlay.py — 코봉방 스타일 차트 렌더링

Usage:
  python3 kobong_chart_overlay.py --ticker BTC-USD --period 6mo
  python3 kobong_chart_overlay.py --ticker ETH-USD --source-channel 2269612258
"""

import argparse
import json
import sys
from pathlib import Path
from datetime import datetime, timedelta

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import matplotlib.patches as mpatches
import matplotlib.dates as mdates
import pandas as pd
import numpy as np

# 한글 폰트
import matplotlib.font_manager as fm
FONT_PATH = "/usr/share/fonts/truetype/nanum/NanumSquareRoundR.ttf"
if Path(FONT_PATH).exists():
    fm.fontManager.addfont(FONT_PATH)
    plt.rcParams['font.family'] = 'NanumSquareRound'
else:
    plt.rcParams['font.family'] = 'sans-serif'

plt.rcParams['axes.unicode_minus'] = False

# 컬러
COLOR_BG = "#FFFFFF"
COLOR_UP = "#FF3B30"
COLOR_DOWN = "#34C759"
COLOR_MA5 = "#FF3B30"
COLOR_MA20 = "#FF9500"
COLOR_MA40 = "#FFD60A"
COLOR_MA200 = "#00C7FF"
COLOR_ZONE = "#FFD60A"
COLOR_OIP = "#FF3B30"
COLOR_TRIGGER_ACTIVE = "#34C759"
COLOR_TRIGGER_FAIL = "#FF3B30"

CHART_DIR = Path("/home/fred9303/.hermes/nas_learnings/study/투자자료/코봉방데이터/차트")
DATA_DIR = Path("/home/fred9303/.hermes/nas_learnings/study/투자자료/코봉방데이터")


def fetch_data(ticker: str, period: str = "6mo") -> pd.DataFrame:
    """yfinance로 캔들 데이터 수집"""
    try:
        import yfinance as yf
        df = yf.download(ticker, period=period, interval="1d", progress=False)
        if not df.empty and isinstance(df.columns, pd.MultiIndex):
            df.columns = df.columns.get_level_values(0)
        if df.empty:
            # 시뮬레이션
            dates = pd.date_range(end=datetime.now(), periods=180, freq='D')
            np.random.seed(42)
            price = 1000000
            prices = []
            for _ in range(180):
                price *= (1 + np.random.normal(0, 0.02))
                prices.append(price)
            df = pd.DataFrame({
                'Open': prices,
                'High': [p * (1 + abs(np.random.normal(0, 0.01))) for p in prices],
                'Low': [p * (1 - abs(np.random.normal(0, 0.01))) for p in prices],
                'Close': [p * (1 + np.random.normal(0, 0.005)) for p in prices],
                'Volume': [int(np.random.uniform(1000, 10000)) for _ in prices],
            }, index=dates)
            df.columns = ['Open', 'High', 'Low', 'Close', 'Volume']
        return df
    except ImportError:
        # yfinance 없으면 시뮬레이션
        dates = pd.date_range(end=datetime.now(), periods=180, freq='D')
        np.random.seed(42)
        price = 1000000
        prices = []
        for _ in range(180):
            price *= (1 + np.random.normal(0, 0.02))
            prices.append(price)
        df = pd.DataFrame({
            'Open': prices,
            'High': [p * (1 + abs(np.random.normal(0, 0.01))) for p in prices],
            'Low': [p * (1 - abs(np.random.normal(0, 0.01))) for p in prices],
            'Close': [p * (1 + np.random.normal(0, 0.005)) for p in prices],
            'Volume': [int(np.random.uniform(1000, 10000)) for _ in prices],
        }, index=dates)
        return df


def load_kobong_events(channel_id: int = None) -> list:
    """DB에서 코봉방 이벤트 로드"""
    import subprocess
    query = """
    SELECT rn.title, rn.body, rn.collected_at, nq.last_error
    FROM raw_news rn
    LEFT JOIN news_queue nq ON rn.id = nq.raw_news_id
    WHERE rn.source_channel_id IN (2269612258, 2604928045)
      AND nq.status = 'COMPLETED'
    ORDER BY rn.collected_at DESC
    LIMIT 50;
    """
    result = subprocess.run(
        ['docker', 'exec', 'unruffled_newton', 'psql', '-U', 'hermes', '-d', 'hermes',
         '-c', query, '-t', '-A', '-F', '|'],
        capture_output=True, text=True, timeout=30
    )
    events = []
    for line in result.stdout.strip().split('\n'):
        if '|' not in line:
            continue
        parts = line.split('|', 3)
        if len(parts) >= 3:
            events.append({
                'title': parts[0],
                'body': parts[1],
                'date': parts[2][:10] if parts[2] else None,
                'category': parts[3] if len(parts) > 3 else None,
            })
    return events


def add_ma(df: pd.DataFrame):
    """이동평균선 추가"""
    for p in [5, 20, 40, 200]:
        if len(df) >= p:
            df[f'MA{p}'] = df['Close'].rolling(p).mean()
    return df


def add_rsi(df: pd.DataFrame, period: int = 14):
    """RSI 추가"""
    delta = df['Close'].diff()
    gain = delta.where(delta > 0, 0).rolling(period).mean()
    loss = (-delta.where(delta < 0, 0)).rolling(period).mean()
    rs = gain / loss
    df['RSI'] = 100 - (100 / (1 + rs))
    return df


def add_bollinger(df: pd.DataFrame, period: int = 20, std: int = 2):
    """볼린저밴드 추가"""
    df['BB_mid'] = df['Close'].rolling(period).mean()
    df['BB_std'] = df['Close'].rolling(period).std()
    df['BB_upper'] = df['BB_mid'] + df['BB_std'] * std
    df['BB_lower'] = df['BB_mid'] - df['BB_std'] * std
    return df


def add_macd(df: pd.DataFrame):
    """MACD 추가"""
    exp1 = df['Close'].ewm(span=12, adjust=False).mean()
    exp2 = df['Close'].ewm(span=26, adjust=False).mean()
    df['MACD'] = exp1 - exp2
    df['MACD_signal'] = df['MACD'].ewm(span=9, adjust=False).mean()
    df['MACD_hist'] = df['MACD'] - df['MACD_signal']
    return df


def render_kobong_chart(df: pd.DataFrame, ticker: str, events: list = None,
                        zones: list = None, oip_levels: list = None) -> str:
    """코봉방 스타일 차트 렌더링"""
    
    fig, axes = plt.subplots(4, 1, figsize=(24, 18), 
                              height_ratios=[3, 1, 1, 1],
                              gridspec_kw={'hspace': 0.08})
    ax_price, ax_vol, ax_rsi, ax_macd = axes
    fig.patch.set_facecolor(COLOR_BG)
    for ax in axes:
        ax.set_facecolor(COLOR_BG)
    
    dates = df.index
    close = df['Close']
    
    # ========================================
    # 1. 캔들 + MA
    # ========================================
    width = 1.6 if len(dates) < 100 else 0.8
    
    for i in range(len(df)):
        row = df.iloc[i]
        o, c, h, l = float(row['Open']), float(row['Close']), float(row['High']), float(row['Low'])
        color = COLOR_UP if c >= o else COLOR_DOWN
        
        # 심지
        ax_price.plot([i, i], [l, h], color=color, linewidth=1.2, alpha=0.95, solid_capstyle='butt', zorder=3)
        # 몸통
        body_low = min(o, c)
        body_high = max(o, c)
        body_height = body_high - body_low
        if body_height == 0:
            body_height = 0.001
        rect = mpatches.FancyBboxPatch(
            (i - width/2, body_low), width, body_height,
            boxstyle="square,pad=0",
            facecolor=color if c >= o else color,
            edgecolor=color, linewidth=0.8, zorder=3
        )
        ax_price.add_patch(rect)
    
    # MA
    for p, color in [(5, COLOR_MA5), (20, COLOR_MA20), (40, COLOR_MA40), (200, COLOR_MA200)]:
        col = f'MA{p}'
        if col in df.columns and df[col].notna().any():
            ax_price.plot(range(len(dates)), df[col], color=color, linewidth=1.5, 
                         alpha=0.85, label=f'MA{p}', zorder=4)
    
    # 볼린저밴드
    if 'BB_upper' in df.columns:
        ax_price.fill_between(range(len(dates)), df['BB_upper'], df['BB_lower'],
                              alpha=0.08, color='gray', zorder=1)
        ax_price.plot(range(len(dates)), df['BB_upper'], color='gray', 
                     linewidth=0.8, linestyle='--', alpha=0.5, zorder=2)
        ax_price.plot(range(len(dates)), df['BB_lower'], color='gray', 
                     linewidth=0.8, linestyle='--', alpha=0.5, zorder=2)
    
    # ========================================
    # 타점 구간 하이라이트
    # ========================================
    if zones:
        for zone in zones:
            low, high = zone.get('low', 0), zone.get('high', 0)
            if low > 0 and high > low:
                ax_price.axhspan(low, high, alpha=0.15, color=COLOR_ZONE, zorder=1)
                ax_price.text(len(dates) - 1, high * 1.002, 
                             f"📍 {zone.get('name', '타점구간')}", 
                             fontsize=11, ha='right', color='#8B6914', fontweight='bold')
    
    # OIP 존
    if oip_levels:
        for level in oip_levels:
            ax_price.axhline(level, color=COLOR_OIP, linestyle='--', 
                            alpha=0.6, linewidth=1.5, zorder=2)
            ax_price.text(len(dates) - 1, level * 1.002, 'OIP', 
                         fontsize=9, ha='right', color=COLOR_OIP)
    
    # ========================================
    # 이벤트 마커 (리마인드, 조심사항 등)
    # ========================================
    if events:
        for ev in events:
            if ev.get('date'):
                try:
                    ev_date = pd.to_datetime(ev['date'])
                    if ev_date in dates or (dates[0] <= ev_date <= dates[-1]):
                        idx = dates.get_indexer([ev_date], method='nearest')[0]
                        title = ev.get('title', '')
                        if '리마인드' in title:
                            ax_price.axvline(idx, color='#FF9500', linestyle=':', 
                                            alpha=0.5, linewidth=1.2, zorder=2)
                        elif '조심' in title or '주의' in title:
                            ax_price.scatter(idx, df['High'].iloc[idx] * 1.01, 
                                           marker='v', s=100, c='red', zorder=6)
                except Exception:
                    pass
    
    # ========================================
    # 2. 거래량
    # ========================================
    vol_mean = df['Volume'].rolling(20).mean()
    colors_vol = [COLOR_UP if df['Close'].iloc[i] >= df['Open'].iloc[i] else COLOR_DOWN 
                  for i in range(len(dates))]
    ax_vol.bar(range(len(dates)), df['Volume'], color=colors_vol, alpha=0.7, width=width)
    if vol_mean.notna().any():
        ax_vol.plot(range(len(dates)), vol_mean, color='#FF9500', linewidth=1.2, label='MA20')
    
    # 볼륨스파이크 마커
    if vol_mean.notna().any():
        for i in range(len(df)):
            if df['Volume'].iloc[i] > vol_mean.iloc[i] * 2:
                color = COLOR_UP if float(df['Close'].iloc[i]) > float(df['Open'].iloc[i]) else COLOR_DOWN
                ax_vol.annotate('▲', xy=(i, df['Volume'].iloc[i]), 
                               fontsize=12, ha='center', va='bottom', color=color, fontweight='bold')
    
    # ========================================
    # 3. RSI
    # ========================================
    if 'RSI' in df.columns:
        ax_rsi.plot(range(len(dates)), df['RSI'], color='#5856D6', linewidth=1.5)
        ax_rsi.axhline(70, color='red', linestyle='--', alpha=0.5, linewidth=0.8)
        ax_rsi.axhline(30, color='green', linestyle='--', alpha=0.5, linewidth=0.8)
        ax_rsi.fill_between(range(len(dates)), 70, 100, alpha=0.05, color='red')
        ax_rsi.fill_between(range(len(dates)), 0, 30, alpha=0.05, color='green')
        ax_rsi.set_ylim(0, 100)
    
    # ========================================
    # 4. MACD
    # ========================================
    if 'MACD' in df.columns:
        ax_macd.plot(range(len(dates)), df['MACD'], color='#007AFF', linewidth=1.2, label='MACD')
        ax_macd.plot(range(len(dates)), df['MACD_signal'], color='#FF9500', linewidth=1.2, label='Signal')
        hist_colors = [COLOR_UP if v >= 0 else COLOR_DOWN for v in df['MACD_hist']]
        ax_macd.bar(range(len(dates)), df['MACD_hist'], color=hist_colors, alpha=0.6, width=width)
        ax_macd.axhline(0, color='gray', linewidth=0.5)
    
    # ========================================
    # 포맷
    # ========================================
    n_ticks = min(10, len(dates))
    tick_positions = np.linspace(0, len(dates)-1, n_ticks, dtype=int)
    tick_labels = [dates[i].strftime('%m/%d') for i in tick_positions]
    
    for ax in [ax_vol, ax_rsi, ax_macd]:
        ax.set_xticks(tick_positions)
        ax.set_xticklabels(tick_labels, fontsize=9)
    
    ax_price.set_xticks(tick_positions)
    ax_price.set_xticklabels([])
    
    ax_price.set_title(f"코봉방 스타일 차트 — {ticker}", fontsize=16, fontweight='bold', pad=15)
    ax_price.legend(loc='upper left', fontsize=10, framealpha=0.9)
    ax_vol.set_ylabel('거래량', fontsize=11)
    ax_rsi.set_ylabel('RSI', fontsize=11)
    ax_macd.set_ylabel('MACD', fontsize=11)
    ax_price.set_ylabel('가격 (KRW)', fontsize=11)
    
    for ax in [ax_price, ax_vol]:
        ax.tick_params(axis='x', which='both', bottom=False, labelbottom=False)
    
    plt.tight_layout()
    
    # 저장
    out_path = CHART_DIR / f"{ticker.replace('-', '_')}_kobong.png"
    fig.savefig(out_path, dpi=200, bbox_inches='tight', facecolor=COLOR_BG)
    plt.close()
    return str(out_path)


def export_kobong_data():
    """코봉방 데이터를 JSON/CSV로 내보내기"""
    import subprocess
    
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    
    # JSON 내보내기
    query = """
    SELECT json_agg(row_to_json(t))
    FROM (
        SELECT rn.id, rn.title, rn.body, rn.collected_at, 
               nq.status, nq.last_error
        FROM raw_news rn
        LEFT JOIN news_queue nq ON rn.id = nq.raw_news_id
        WHERE rn.source_channel_id IN (2269612258, 2604928045)
        ORDER BY rn.collected_at DESC
    ) t;
    """
    result = subprocess.run(
        ['docker', 'exec', 'unruffled_newton', 'psql', '-U', 'hermes', '-d', 'hermes',
         '-c', query, '-t', '-A'],
        capture_output=True, text=True, timeout=30
    )
    
    out_json = DATA_DIR / "kobong_all.json"
    out_json.write_text(result.stdout, encoding='utf-8')
    
    # CSV 내보내기
    csv_query = """
    COPY (
        SELECT rn.id, rn.title, rn.body, rn.collected_at::text, 
               nq.status, nq.last_error
        FROM raw_news rn
        LEFT JOIN news_queue nq ON rn.id = nq.raw_news_id
        WHERE rn.source_channel_id IN (2269612258, 2604928045)
        ORDER BY rn.collected_at DESC
    ) TO STDOUT WITH CSV HEADER;
    """
    csv_result = subprocess.run(
        ['docker', 'exec', 'unruffled_newton', 'psql', '-U', 'hermes', '-d', 'hermes',
         '-c', csv_query, '-t', '-A'],
        capture_output=True, text=True, timeout=30
    )
    
    out_csv = DATA_DIR / "kobong_all.csv"
    out_csv.write_text(csv_result.stdout, encoding='utf-8')
    
    print(f"[코봉데이터] JSON: {out_json} ({out_json.stat().st_size / 1024:.1f} KB)")
    print(f"[코봉데이터] CSV: {out_csv} ({out_csv.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="코봉방 차트 생성")
    parser.add_argument("--ticker", default="BTC-USD", help="종목 티커")
    parser.add_argument("--period", default="6mo", help="기간 (1mo, 3mo, 6mo, 1y)")
    parser.add_argument("--export-data", action="store_true", help="데이터만 내보내기")
    parser.add_argument("--source-channel", type=int, default=None, help="채널 ID")
    args = parser.parse_args()
    
    if args.export_data:
        export_kobong_data()
        sys.exit(0)
    
    print(f"[코봉차트] {args.ticker} 데이터 수집 중...")
    df = fetch_data(args.ticker, args.period)
    
    print(f"[코봉차트] 지표 계산 중... ({len(df)} 봉)")
    df = add_ma(df)
    df = add_rsi(df)
    df = add_bollinger(df)
    df = add_macd(df)
    
    print("[코봉차트] 이벤드 로드 중...")
    events = load_kobong_events(args.source_channel)
    
    # 이벤트에서 구간 정보 추출
    zones = []
    for ev in events:
        title = ev.get('title', '')
        body = ev.get('body', '')
        if '구간' in title or '타점' in title:
            zones.append({'name': title[:20], 'low': 0, 'high': 0})
    
    print(f"[코봉차트] 차트 렌더링 중...")
    out = render_kobong_chart(df, args.ticker, events=events, zones=zones[:5])
    print(f"[코봉차트] 저장 완료: {out}")
