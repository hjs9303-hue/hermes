#!/usr/bin/env python3
"""
investment_validation_loop.py — Hermes 투자 실전검증 루프 (실측 기반 재구성)

[데이터 흐름]
  opportunity → decision → position → outcome → learning

[DB 테이블]
  investment_opportunity : 감지된 기회 (분석 결과 저장)
  decision_log           : 판단 기존 테이블 활용 (opportunity_id FK 추가)
  signal_outcome         : 결과 (opportunity_id FK 추가)
  paper_trade_log        : 체결 기록 (decision_id 연결)
  paper_portfolio        : 가상 계좌
"""

import json
import logging
import sys
import os
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Optional

import psycopg2
from psycopg2.extras import RealDictCursor

HERMES_HOME = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(HERMES_HOME))

from libs.core.db_config import get_knowledge_db_config

logger = logging.getLogger("INV_LOOP")
logging.basicConfig(level=logging.INFO, format="%(name)s: %(message)s")

DB_CONFIG = get_knowledge_db_config()


def get_db():
    _c = psycopg2.connect(
        host=DB_CONFIG['host'], port=DB_CONFIG['port'],
        dbname=DB_CONFIG['dbname'], user=DB_CONFIG['user'],
        password=DB_CONFIG['password'],
        connect_timeout=5,
    )
    # [keyring-fix 2026-12-14] SELECT 만 하는 호출이 트랜잭션을 연 채 idle in transaction 으로
    # 남아 VACUUM 을 막던 문제. autocommit 으로 열어 두고 쓰기는 conn.commit() 으로 명시 커밋한다.
    _c.autocommit = True
    return _c


def fetch_current_price(ticker: str) -> Optional[float]:
    """다중 소스 현재가 조회 (yfinance → pykrx → ccxt 순서로 폴백)"""
    try:
        from scripts.investment.fetch_price_multi import fetch_price_multi
        price = fetch_price_multi(ticker)
        if price:
            return float(price)
    except Exception as e:
        logger.warning(f"다중 소스 가격 조회 실패 {ticker}: {e}")
    return None


# ── 1. DB 스키마 확장 ──────────────────────────────────────────────

def init_db():
    """투자 검증 루프에 필요한 스키마 확장"""
    conn = get_db()
    with conn.cursor() as cur:
        # investment_opportunity 확장
        cur.execute("""
            ALTER TABLE investment_opportunity
                ADD COLUMN IF NOT EXISTS analysis_result JSONB,
                ADD COLUMN IF NOT EXISTS trigger_reason TEXT,
                ADD COLUMN IF NOT EXISTS importance INTEGER DEFAULT 0,
                ADD COLUMN IF NOT EXISTS decision_id BIGINT,
                ADD COLUMN IF NOT EXISTS outcome_id BIGINT,
                ADD COLUMN IF NOT EXISTS validated BOOLEAN DEFAULT FALSE,
                ADD COLUMN IF NOT EXISTS validated_at TIMESTAMP
        """)
        # signal_outcome에 opportunity_id FK 추가
        cur.execute("""
            ALTER TABLE signal_outcome
                ADD COLUMN IF NOT EXISTS opportunity_id BIGINT
        """)
        # paper_trade_log에 opportunity_id 추가
        cur.execute("""
            ALTER TABLE paper_trade_log
                ADD COLUMN IF NOT EXISTS opportunity_id BIGINT
        """)
        # decision_log에 opportunity_id FK 추가
        cur.execute("""
            ALTER TABLE decision_log
                ADD COLUMN IF NOT EXISTS opportunity_id BIGINT
        """)
        # 인덱스
        cur.execute("""
            CREATE INDEX IF NOT EXISTS idx_opp_ticker ON investment_opportunity(ticker)
        """)
        cur.execute("""
            CREATE INDEX IF NOT EXISTS idx_opp_decision ON investment_opportunity(decision_id)
        """)
        cur.execute("""
            CREATE INDEX IF NOT EXISTS idx_so_opp ON signal_outcome(opportunity_id)
        """)
        conn.commit()
    conn.close()
    logger.info("DB init complete: investment_opportunity extended + FKs")


# ── 2. 기회 감지 ────────────────────────────────────────────────────

class OpportunityDetector:
    """분석 결과를 investment_opportunity에 기록"""

    def __init__(self):
        self.conn = get_db()

    def register(self, ticker, trigger_type, trigger_detail,
                 price_at_detection, analysis_result=None,
                 trigger_reason=None, importance=0):
        with self.conn.cursor() as cur:
            cur.execute("""
                INSERT INTO investment_opportunity
                    (ticker, trigger_type, trigger_detail, price_at_detection,
                     analysis_result, trigger_reason, importance)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
                RETURNING id, detected_at
            """, (ticker, trigger_type, json.dumps(trigger_detail) if trigger_detail else None,
                  price_at_detection,
                  json.dumps(analysis_result) if isinstance(analysis_result, dict) else analysis_result,
                  trigger_reason, importance))
            row = cur.fetchone()
            self.conn.commit()
            return {'opportunity_id': row[0], 'detected_at': str(row[1])}

    def close(self):
        self.conn.close()


# ── 3. 판단 엔진 ────────────────────────────────────────────────────

class InvestmentJudge:
    """기회 → 판단 변환. decision_log에 기록"""

    def __init__(self):
        self.conn = get_db()

    def judge(self, opportunity_id, ticker, analysis_result,
              price_at_detection=None, trading_method='auto', confidence=None):
        """분석 결과를 바탕으로 판단을 생성"""
        result = analysis_result or {}
        trigger_detail = result.get('trigger_detail', {})

        # 신뢰도 결정 (분석에서 없으면 기본)
        if confidence is None:
            confidence = 0.65 if trading_method == 'auto' else 0.70

        # 판단 방향 결정
        proposal = result.get('proposal')
        if not proposal:
            # 분석 결과에서 방향 추론
            signal = result.get('signal_direction') or result.get('direction')
            if signal == 1 or (isinstance(trigger_detail, dict) and trigger_detail.get('signal') == 'bullish'):
                proposal = 'BUY'
            elif signal == -1 or (isinstance(trigger_detail, dict) and trigger_detail.get('signal') == 'bearish'):
                proposal = 'SELL'
            else:
                proposal = 'HOLD'

        # 목표가/손절가
        target_price = result.get('target_price')
        decision_price = result.get('entry_price') or result.get('price_at_detection') or float(price_at_detection)

        with self.conn.cursor() as cur:
            cur.execute("""
                INSERT INTO decision_log
                    (ticker, proposal, confidence, reasoning, trading_method,
                     decision_price, target_price, execution_status, opportunity_id,
                     chart_pattern, market_condition, source_documents)
                VALUES (%s, %s, %s, %s, %s, %s, %s, 'pending', %s, %s, %s, %s)
                RETURNING id, created_at
            """, (ticker, proposal, confidence,
                  json.dumps(result.get('reasoning', [])[:500]),
                  trading_method, decision_price, target_price,
                  opportunity_id,
                  result.get('chart_pattern'), result.get('market_condition'),
                  json.dumps(result.get('source_documents', [])) if result.get('source_documents') else None))
            row = cur.fetchone()
            self.conn.commit()

            # opportunity에 decision_id 연결
            cur.execute("""
                UPDATE investment_opportunity SET decision_id=%s, validated=FALSE
                WHERE id=%s
            """, (row[0], opportunity_id))
            self.conn.commit()

        return {'decision_id': row[0], 'proposal': proposal, 'confidence': confidence}

    def close(self):
        self.conn.close()


# ── 4. 모의 체결 ────────────────────────────────────────────────────

class PaperExecutor:
    """판단 → 모의 체결 실행"""

    def __init__(self, account='main'):
        self.account = account
        self.conn = get_db()
        self._ensure_portfolio()

    def _ensure_portfolio(self):
        with self.conn.cursor() as cur:
            cur.execute("""
                INSERT INTO paper_portfolio (account_name, cash, initial_cash)
                VALUES (%s, %s, %s) ON CONFLICT (account_name) DO NOTHING
            """, (self.account, 100_000_000, 100_000_000))
        self.conn.commit()

    def execute(self, decision_id, ticker, side, quantity, price,
                strategy_id='auto', opportunity_id=None,
                expected_target=None, expected_stop=None, confidence=0.0, reason=None):
        """모의 주문 실행 → paper_trade_log OPEN (가설 목표가/손절가/근거 보존)"""
        with self.conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT cash, positions FROM paper_portfolio WHERE account_name=%s",
                        (self.account,))
            portfolio = cur.fetchone()
            if not portfolio:
                raise ValueError("포트폴리오 없음")

            cash = float(portfolio['cash'])
            positions = dict(portfolio['positions'] or {})
            cost = float(quantity) * float(price)

            if side == 'BUY' and cost > cash:
                return {'status': 'REJECTED', 'reason': '현금 부족'}

            trade_id = f"PT-{datetime.now().strftime('%Y%m%d')}-{ticker}-{int(datetime.now().timestamp()*1000)}"

            reason_payload = reason if isinstance(reason, dict) else {'text': str(reason or 'auto')}
            cur.execute("""
                INSERT INTO paper_trade_log
                    (trade_id, symbol, side, price, quantity, strategy_id,
                     decision_id, opportunity_id, expected_target, expected_stop,
                     reason, confidence, status)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, 'OPEN')
            """, (trade_id, ticker, side, price, quantity, strategy_id,
                  str(decision_id), opportunity_id,
                  expected_target, expected_stop,
                  json.dumps(reason_payload), float(confidence or 0.0)))

            # 포트폴리오 업데이트
            if side == 'BUY':
                new_cash = cash - cost
                if ticker in positions:
                    old = positions[ticker]
                    total_qty = float(old['quantity']) + float(quantity)
                    avg_price = (float(old['avg_price']) * float(old['quantity']) + float(price) * float(quantity)) / total_qty
                    positions[ticker] = {'avg_price': round(avg_price, 4), 'quantity': total_qty, 'strategy_id': strategy_id}
                else:
                    positions[ticker] = {'avg_price': price, 'quantity': float(quantity), 'strategy_id': strategy_id}
            elif side == 'SELL' and ticker in positions:
                new_cash = cash + cost
                old_qty = float(positions[ticker]['quantity'])
                new_qty = old_qty - float(quantity)
                if new_qty <= 0:
                    del positions[ticker]
                else:
                    positions[ticker]['quantity'] = new_qty
            else:
                new_cash = cash

            cur.execute("""
                UPDATE paper_portfolio SET cash=%s, positions=%s, trade_count=trade_count+1, updated_at=NOW()
                WHERE account_name=%s
            """, (new_cash, json.dumps(positions), self.account))
            self.conn.commit()

        logger.info(f"{'🟢' if side=='BUY' else '🔴'} {side} {ticker}: {quantity} @ ${price}")
        return {'trade_id': trade_id, 'status': 'OPEN', 'cash_after': new_cash}

    def close_position(self, trade_id, close_price):
        """포지션 청산 → signal_outcome에 결과 기록"""
        with self.conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT * FROM paper_trade_log WHERE trade_id=%s", (trade_id,))
            trade = cur.fetchone()
            if not trade:
                return None

            symbol = trade['symbol']
            side = trade['side']
            entry_price = float(trade['price'])
            quantity = float(trade['quantity'])
            decision_id = trade['decision_id']
            opportunity_id = trade['opportunity_id']

            pnl = (close_price - entry_price) * quantity if side == 'BUY' else (entry_price - close_price) * quantity
            pnl_pct = ((close_price - entry_price) / entry_price) * 100 if side == 'BUY' else ((entry_price - close_price) / entry_price) * 100
            is_correct = pnl > 0

            now = datetime.now(timezone.utc)

            reason_str = json.dumps(trade['reason']) if isinstance(trade['reason'], dict) else str(trade['reason'] or '')
            sk = f'decision_log:{decision_id}:{trade_id}' if decision_id else f'trade:{trade_id}'
            cur.execute("""
                INSERT INTO signal_outcome
                    (ticker, signal_direction, signal_score, entry_price, entry_time,
                     price_1d, pnl_1d_pct, is_correct, source_key, strategy_id,
                     opportunity_id, decision_rationale)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (source_key) DO UPDATE
                SET price_1d = EXCLUDED.price_1d,
                    pnl_1d_pct = EXCLUDED.pnl_1d_pct,
                    is_correct = EXCLUDED.is_correct,
                    updated_at = NOW()
                RETURNING id
            """, (symbol, 1 if side == 'BUY' else -1, 0.5, entry_price, now,
                  close_price, pnl_pct, is_correct,
                  sk,
                  trade['strategy_id'], opportunity_id,
                  reason_str))

            res_row = cur.fetchone()
            outcome_id = res_row['id'] if isinstance(res_row, dict) else res_row[0]

            # trade_log 업데이트
            cur.execute("""
                UPDATE paper_trade_log SET status='CLOSED', closed_at=NOW(),
                    closed_pnl=%s, closed_pnl_pct=%s
                WHERE trade_id=%s
            """, (pnl, pnl_pct, trade_id))

            # 포트폴리오 업데이트 (청산 대금 회수 및 포지션 제거)
            cur.execute("SELECT cash, positions FROM paper_portfolio WHERE account_name=%s", (self.account,))
            p_row = cur.fetchone()
            if p_row:
                p_cash = float(p_row['cash'])
                p_positions = dict(p_row['positions'] or {})
                proceeds = float(close_price) * quantity if side == 'BUY' else float(entry_price * 2 - close_price) * quantity
                new_p_cash = p_cash + proceeds
                if symbol in p_positions:
                    del p_positions[symbol]
                cur.execute("""
                    UPDATE paper_portfolio SET cash=%s, positions=%s, updated_at=NOW()
                    WHERE account_name=%s
                """, (new_p_cash, json.dumps(p_positions), self.account))

            # opportunity 업데이트
            if opportunity_id:
                cur.execute("""
                    UPDATE investment_opportunity SET outcome_id=%s, validated=TRUE, validated_at=NOW()
                    WHERE id=%s
                """, (outcome_id, opportunity_id))

            # 사후 복기 교훈(Lesson) 추출
            if is_correct:
                lesson = f"익절 성공: 목표가 구간 도달 확인. 진입 근거({trade['strategy_id']})가 유효했으며 원칙적 분할 익절 완료."
            else:
                lesson = f"손절 복기: 손실 한도({pnl_pct:.2f}%) 내 방어 완료. 시장 지지선 이탈 및 매물대 압박 요인 복기 필요."

            # WebSocket 실시간 알림 브로드캐스트
            try:
                import requests
                import threading
                ws_payload = {
                    "type": "investment_trade_closed",
                    "timestamp": time.time(),
                    "data": {
                        "trade_id": trade_id,
                        "ticker": symbol,
                        "side": side,
                        "entry_price": entry_price,
                        "close_price": close_price,
                        "pnl": pnl,
                        "pnl_pct": pnl_pct,
                        "is_correct": is_correct,
                        "strategy_id": trade['strategy_id'],
                        "lesson": lesson
                    }
                }
                threading.Thread(
                    target=lambda: requests.post(
                        "http://127.0.0.1:8082/api/action/trigger",
                        json={"action": "ws_broadcast", "event": "trade_closed", "payload": ws_payload},
                        timeout=1
                    ),
                    daemon=True
                ).start()
            except Exception:
                pass

            self.conn.commit()

        logger.info(f"🏁 CLOSED {trade_id}: {symbol} PnL={pnl:+,.0f} ({pnl_pct:+.2f}%) | {lesson}")
        return {
            'trade_id': trade_id,
            'ticker': symbol,
            'side': side,
            'entry_price': entry_price,
            'close_price': close_price,
            'quantity': quantity,
            'pnl': pnl,
            'pnl_pct': pnl_pct,
            'is_correct': is_correct,
            'outcome_id': outcome_id,
            'lesson': lesson,
        }

    def check_and_trigger_sl_tp(self, default_tp_pct=10.0, default_sl_pct=-5.0):
        """보유 중인 OPEN 포지션을 실시간 감시하여 익절/손절 도달 시 자동 청산."""
        closed = []
        with self.conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT trade_id, symbol, side, price, expected_target, expected_stop
                FROM paper_trade_log
                WHERE status = 'OPEN'
            """)
            open_trades = cur.fetchall()

        for t in open_trades:
            tid = t['trade_id']
            sym = t['symbol']
            entry_p = float(t['price'])
            curr_p = fetch_current_price(sym)
            if not curr_p or curr_p <= 0:
                continue

            target_p = float(t['expected_target']) if t.get('expected_target') else (entry_p * (1 + default_tp_pct/100.0))
            stop_p = float(t['expected_stop']) if t.get('expected_stop') else (entry_p * (1 + default_sl_pct/100.0))

            pnl_pct = ((curr_p - entry_p) / entry_p) * 100

            reason = None
            if curr_p >= target_p:
                reason = f"TP(목표가) 달성 (+{pnl_pct:.2f}%)"
            elif curr_p <= stop_p:
                reason = f"SL(손절가) 도달 ({pnl_pct:.2f}%)"

            if reason:
                logger.info(f"🚨 자동 감시 트리거: {sym} {reason} (현재가 ${curr_p:,.2f})")
                res = self.close_position(tid, curr_p)
                if res:
                    res['ticker'] = sym
                    res['reason'] = reason
                    closed.append(res)

        return closed

    def portfolio_status(self):
        with self.conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("SELECT cash, initial_cash, positions, pnl_pct, trade_count FROM paper_portfolio WHERE account_name=%s",
                        (self.account,))
            row = cur.fetchone()
        return dict(row) if row else None

    def close_db(self):
        self.conn.close()


# ── 5. 검증 루프 ────────────────────────────────────────────────────

class ValidationLoop:
    """검증 루프: 미결 judgment을 검증하고 학습"""

    def __init__(self):
        self.conn = get_db()

    def validate_pending(self, hours=24):
        """pending decision을 검증"""
        with self.conn.cursor(cursor_factory=RealDictCursor) as cur:
            cur.execute("""
                SELECT dl.id as decision_id, dl.ticker, dl.proposal, dl.confidence,
                       dl.decision_price, dl.target_price, dl.trading_method,
                       opp.id as opp_id, opp.price_at_detection, opp.trigger_type
                FROM decision_log dl
                LEFT JOIN investment_opportunity opp ON dl.opportunity_id = opp.id
                WHERE dl.execution_status = 'pending'
                  AND dl.created_at >= NOW() - INTERVAL '%s hours'
                ORDER BY dl.created_at DESC
            """, (hours,))
            pending = cur.fetchall()

        results = []
        for d in pending:
            # decision_price가 None이면 건너뜀 (가격 미확인 판단)
            if d['decision_price'] is None:
                logger.warning(f"decision_price 없음: decision_id={d['decision_id']}, 건너뜀")
                self.conn.commit()
                continue

            # 현재 가격 조회 (실시간)
            current_price = fetch_current_price(d['ticker']) or d['price_at_detection']
            if d['proposal'] == 'BUY':
                pnl_pct = ((current_price - float(d['decision_price'])) / float(d['decision_price'])) * 100
            else:
                pnl_pct = ((float(d['decision_price']) - current_price) / float(d['decision_price'])) * 100

            is_correct = (pnl_pct > 0) if d['proposal'] == 'BUY' else (pnl_pct < 0)

            # signal_outcome 기록
            with self.conn.cursor() as cur:
                cur.execute("""
                    INSERT INTO signal_outcome
                        (ticker, signal_direction, signal_score, entry_price, is_correct,
                         source_key, strategy_id, decision_rationale)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT DO NOTHING
                """, (d['ticker'], 1 if d['proposal'] == 'BUY' else -1, d['confidence'],
                      float(d['decision_price']), is_correct,
                      f"decision_log:{d['decision_id']}", d['trading_method'],
                      json.dumps({'validated': True})))
                cur.execute("UPDATE decision_log SET execution_status='archived', executed_at=NOW() WHERE id=%s AND execution_status='pending'", (d['decision_id'],))

            results.append({
                'decision_id': d['decision_id'], 'ticker': d['ticker'],
                'proposal': d['proposal'], 'pnl_pct': round(pnl_pct, 2),
                'is_correct': is_correct
            })

        self.conn.commit()
        return results

    def update_outcome_prices(self):
        """signal_outcome에 1일 후 가격 업데이트 (price_1d, pnl_1d_pct, is_correct)"""
        with self.conn.cursor(cursor_factory=RealDictCursor) as cur:
            # price_1d가 NULL인 건만 조회
            cur.execute("""
                SELECT id, ticker, entry_price, source_key
                FROM signal_outcome
                WHERE price_1d IS NULL
                  AND entry_price IS NOT NULL
            """)
            rows = cur.fetchall()

        for row in rows:
            price_1d = fetch_current_price(row['ticker'])
            if price_1d is None:
                continue

            entry_price = float(row['entry_price'])
            pnl_1d_pct = ((price_1d - entry_price) / entry_price) * 100
            is_correct = pnl_1d_pct > 0

            with self.conn.cursor() as cur:
                cur.execute("""
                    UPDATE signal_outcome
                    SET price_1d = %s, pnl_1d_pct = %s, is_correct = %s
                    WHERE id = %s
                """, (price_1d, round(pnl_1d_pct, 4), is_correct, row['id']))

            logger.info(f"1일 가격 업데이트: {row['ticker']} ${entry_price:.2f} → ${price_1d:.2f} ({pnl_1d_pct:+.2f}%)")

        self.conn.commit()
        return len(rows)

    def close(self):
        self.conn.close()


# ── 6. 전체 루프 실행 ──────────────────────────────────────────────

def run_full_loop():
    """검증 루프 전체 실행"""
    init_db()

    # 1. 기회 감지 (실시간 시장 데이터)
    detector = OpportunityDetector()
    nvda_price = fetch_current_price('NVDA') or 182.40
    opp = detector.register(
        ticker='NVDA',
        trigger_type='technical',
        trigger_detail={'pattern': 'golden_cross', 'rsi': 62, 'ma20': nvda_price * 0.92},
        price_at_detection=nvda_price,
        analysis_result={
            'proposal': 'BUY',
            'target_price': nvda_price * 1.15,
            'stop_loss': nvda_price * 0.90,
            'reasoning': ['200일선 상향 돌파', 'RSI 과매수 구간 진입', 'FOMC 기대'],
            'signal_direction': 1,
            'chart_pattern': 'golden_cross',
            'market_condition': 'normal_volatility',
            'current_price': nvda_price
        },
        trigger_reason='5일선이 20일선 상향 돌파 + RSI 62',
        importance=3
    )
    detector.close()
    logger.info(f"기회 감지: NVDA @ ${nvda_price:.2f} (opp_id={opp['opportunity_id']})")

    # 2. 판단
    judge = InvestmentJudge()
    decision = judge.judge(
        opportunity_id=opp['opportunity_id'],
        ticker='NVDA',
        price_at_detection=nvda_price,
        analysis_result={
            'proposal': 'BUY', 'target_price': nvda_price * 1.15,
            'reasoning': ['200일선 상향 돌파', 'RSI 과매수 구간 진입'],
            'chart_pattern': 'golden_cross', 'market_condition': 'normal_volatility'
        },
        trading_method='trend_following',
        confidence=0.82
    )
    judge.close()
    logger.info(f"판단 생성: {decision}")

    # 판단가 추출
    decision_price = decision.get('decision_price') or decision.get('entry_price') or nvda_price

    # 3. 체결 (실제 판단가로 체결)
    executor = PaperExecutor()
    result = executor.execute(
        decision_id=decision['decision_id'],
        ticker='NVDA', side='BUY', quantity=100, price=decision_price,
        strategy_id='trend_following', opportunity_id=opp['opportunity_id']
    )
    executor.close_db()
    logger.info(f"체결: {result}")

    # 4. 검증 루프 (기존 pending 건 처리 + 1일 후 가격 업데이트)
    loop = ValidationLoop()
    validated = loop.validate_pending(hours=720)  # 30일

    # signal_outcome에 1일 후 가격 업데이트 (price_1d, pnl_1d_pct, is_correct)
    loop.update_outcome_prices()

    loop.close()
    logger.info(f"검증 완료: {len(validated)}건")

    # 5. 포트폴리오 상태
    conn = get_db()
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("SELECT cash, initial_cash, positions, pnl_pct, trade_count FROM paper_portfolio WHERE account_name='main'")
        port = cur.fetchone()
    conn.close()

    # 실시간 현재가로 미실현 PnL 계산
    try:
        import yfinance as yf
        cp = yf.Ticker('NVDA').info.get('currentPrice') or 225.07
    except:
        cp = 225.07

    # 목표가/손절 도달 여부 → 자동 청산
    target_hit = None
    stop_hit = None
    if result['status'] == 'OPEN':
        try:
            entry = float(decision_price)
            tgt = entry * 1.15
            sl = entry * 0.90
            if cp >= tgt:
                target_hit = tgt
            elif cp <= sl:
                stop_hit = sl
        except (ValueError, TypeError):
            pass

    # 목표가/손절 도달 시 자동 청산
    if target_hit or stop_hit:
        close_price = target_hit if target_hit else stop_hit
        close_side = 'SELL'
        trade_id = result.get('trade_id', '')
        if trade_id:
            exec2 = PaperExecutor()
            close_result = exec2.close_position(trade_id, close_price)
            exec2.close_db()
            if close_result:
                print(f"  🔔 자동 청산: {close_side} @ ${close_price:.2f} | PnL: ${close_result['pnl']:,.0f} ({close_result['pnl_pct']:+.2f}%)")

    print(f"\n📊 검증 루프 실행 결과")
    print(f"  기회: NVDA 기술적 매수 신호 감지 (opp_id={opp['opportunity_id']})")
    print(f"  판단: BUY 100주 @ ${float(decision_price):.2f} (신뢰도 {decision['confidence']})")
    print(f"  체결: {result['status']}")
    print(f"  검증: {len(validated)}건 처리")
    print(f"  현재가: NVDA ${cp:.2f}")
    print(f"  미실현 PnL (1건): ${(cp - float(decision_price)) * 100:,.0f} ({((cp - float(decision_price)) / float(decision_price) * 100):+.2f}%)")
    if target_hit:
        print(f"  🎯 목표가 도달! @ ${target_hit:.2f} → 자동 청산 완료")
    elif stop_hit:
        print(f"  🛑 손절 도달! @ ${stop_hit:.2f} → 자동 청산 완료")
    if port:
        print(f"  포트폴리오: 현금 ${float(port['cash']):,.0f} | 보유종목 {len(port['positions'] or {})}개")


# ── 6.1 대시보드용 조회 메서드 ────────────────────────────────────

def get_recent_opportunities(days=30):
    """최근 감지된 투자 기회 조회"""
    from scripts.investment.investment_validation_loop import get_db
    conn = get_db()
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("""
            SELECT id, ticker, trigger_type, trigger_reason, price_at_detection,
                   importance, detected_at, validated, decision_id
            FROM investment_opportunity
            WHERE detected_at >= NOW() - INTERVAL '%s days'
            ORDER BY detected_at DESC
        """, (days,))
        rows = cur.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_recent_trades(days=30):
    """최근 모의 주문 체결 조회"""
    from scripts.investment.investment_validation_loop import get_db
    conn = get_db()
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        cur.execute("""
            SELECT trade_id, symbol, side, price, quantity, status,
                   decision_id, opportunity_id, expected_target, expected_stop,
                   confidence, created_at, closed_at, closed_pnl as pnl, closed_pnl_pct as pnl_pct,
                   COALESCE(validated, FALSE) as validated
            FROM paper_trade_log
            WHERE created_at >= NOW() - INTERVAL '%s days'
            ORDER BY created_at DESC
        """, (days,))
        rows = cur.fetchall()
    conn.close()
    return [dict(r) for r in rows]


def get_recent_lessons(days=30):
    """최근 학습/검증 결과 조회"""
    from scripts.investment.investment_validation_loop import get_db
    conn = get_db()
    with conn.cursor(cursor_factory=RealDictCursor) as cur:
        # signal_outcome에서 검증 완료된 건 조회
        cur.execute("""
            SELECT ticker, signal_direction, signal_score, entry_price,
                   price_1d, pnl_1d_pct, is_correct, updated_at as created_at
            FROM signal_outcome
            WHERE updated_at >= NOW() - INTERVAL '%s days'
              AND price_1d IS NOT NULL
            ORDER BY updated_at DESC
        """, (days,))
        rows = cur.fetchall()
    conn.close()
    return [dict(r) for r in rows]


# ── 7. 다중 티커/전략 확장 ──────────────────────────────────────

def run_multi_ticker_loop(tickers=None, strategies=None):
    """다중 티커 + 전략 루프"""
    if tickers is None:
        tickers = ['NVDA', 'AAPL', 'TSLA', 'AMZN', 'MSFT']
    if strategies is None:
        strategies = ['trend_following', 'mean_reversion', 'breakout']

    init_db()
    results = []

    for ticker in tickers:
        price = fetch_current_price(ticker)
        if price is None:
            logger.warning(f"가격 조회 실패: {ticker}")
            continue

        for strategy in strategies:
            try:
                detector = OpportunityDetector()
                opp = detector.register(
                    ticker=ticker,
                    trigger_type='technical',
                    trigger_detail={'strategy': strategy, 'price': price},
                    price_at_detection=price,
                    analysis_result={'proposal': 'BUY', 'strategy': strategy},
                    trigger_reason=f'{strategy} 신호 감지',
                    importance=2
                )
                detector.close()

                judge = InvestmentJudge()
                decision = judge.judge(
                    opportunity_id=opp['opportunity_id'],
                    ticker=ticker,
                    price_at_detection=price,
                    analysis_result={'proposal': 'BUY', 'strategy': strategy},
                    trading_method=strategy,
                    confidence=0.70
                )
                judge.close()

                dp = decision.get('decision_price') or decision.get('entry_price') or price

                executor = PaperExecutor()
                result = executor.execute(
                    decision_id=decision['decision_id'],
                    ticker=ticker, side='BUY', quantity=50,
                    price=dp, strategy_id=strategy,
                    opportunity_id=opp['opportunity_id']
                )
                executor.close_db()

                results.append({
                    'ticker': ticker, 'strategy': strategy,
                    'decision_id': decision['decision_id'],
                    'trade_status': result['status']
                })
                logger.info(f"✅ {ticker} ({strategy}): {result['status']}")
            except Exception as e:
                logger.error(f"❌ {ticker} ({strategy}): {e}")
                results.append({'ticker': ticker, 'strategy': strategy, 'error': str(e)})

    return results


if __name__ == '__main__':
    import sys
    if len(sys.argv) > 1 and sys.argv[1] == 'multi':
        run_multi_ticker_loop()
    else:
        run_full_loop()