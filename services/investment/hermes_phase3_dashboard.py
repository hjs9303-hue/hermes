#!/usr/bin/env python3
"""
Hermes Phase 3 Comprehensive Dashboard
투자 로직은 건드리지 않고, 오직 '관측'과 '기록'만 강화한다.
"""

import logging
from datetime import datetime, timedelta, timezone
from sqlalchemy import text
from libs.core.database import db_session
import pytz

logging.basicConfig(level=logging.INFO, format='%(message)s')
logger = logging.getLogger("HermesDashboard")

KST = pytz.timezone('Asia/Seoul')

def generate_dashboard():
    now_kst = datetime.now(KST)
    today_start = now_kst.replace(hour=0, minute=0, second=0, microsecond=0)
    today_start_utc = today_start.astimezone(timezone.utc)

    report = []
    report.append(f"🔭 **HERMES PHASE 3 DASHBOARD** ({now_kst.strftime('%Y-%m-%d %H:%M')})")
    report.append("=" * 60)

    with db_session() as sess:
        # 1. 시스템 건강 진단 (Health Check)
        last_news = sess.execute(text("SELECT MAX(created_at) FROM raw_news")).fetchone()[0]
        queue_pending = sess.execute(text("SELECT COUNT(*) FROM news_queue WHERE status='PENDING'")).fetchone()[0]
        
        status = "✅ 정상" if last_news and (now_kst - last_news.astimezone(KST)).total_seconds() < 1200 else "⚠️ 수집 중단 의심"
        report.append(f"🏥 **System Health**: {status}")
        report.append(f"   - Last News: {last_news.astimezone(KST).strftime('%H:%M')} KST")
        report.append(f"   - Queue Pending: {queue_pending} 건")
        report.append("")

        # 2. 데이터 유입량 (Volume) - 금일 기준
        res = sess.execute(text("""
        SELECT source_type, COUNT(*) 
        FROM raw_news 
        WHERE created_at >= :start 
        GROUP BY source_type 
        ORDER BY COUNT(*) DESC
        """), {"start": today_start_utc}).fetchall()
        
        total_news = sum(r[1] for r in res)
        report.append(f"📰 **Data Ingestion **(Today)")
        report.append(f"   - Total News: **{total_news}** 건")
        if res:
            report.append(f"   - Top Sources:")
            for source, count in res[:5]:
                report.append(f"     • {source}: {count} 건")
        
        # --- [추가] Market Context (시장 환경) ---
        mkt = sess.execute(text("""
        SELECT spx_price, spx_change_pct, vix, usd_krw, us_10y_yield, sentiment
        FROM market_snapshots
        WHERE snapshot_time >= :start
        ORDER BY snapshot_time DESC
        LIMIT 1
        """), {"start": today_start_utc}).fetchone()
        
        if mkt:
            spx, spx_c, vix, usd, tnx, sent = mkt
            report.append(f"\n🌍 **Market Context **(Today)")
            report.append(f"   - S&P500: {spx:.2f} ({spx_c:+.2f}%)")
            report.append(f"   - VIX: {vix:.2f} ({'😱 Fear' if vix > 25 else '😐 Neutral' if vix > 15 else '😎 Greed'})")
            report.append(f"   - USD/KRW: {usd:.0f} 원")
            report.append(f"   - US 10Y Yield: {tnx:.2f}%")
            report.append(f"   - Sentiment: **{sent}**")
        else:
            report.append(f"\n🌍 **Market Context**: 데이터 없음 (아직 수집 전).")
        report.append("")

        # 3. 변환 효율 (Conversion Funnel)
        events_count = sess.execute(text("SELECT COUNT(*) FROM events WHERE timestamp >= :start"), {"start": today_start_utc}).fetchone()[0]
        signals_count = sess.execute(text("SELECT COUNT(*) FROM signal_outcome WHERE entry_time >= :start"), {"start": today_start_utc}).fetchone()[0]
        
        event_rate = (events_count / total_news * 100) if total_news > 0 else 0
        signal_rate = (signals_count / events_count * 100) if events_count > 0 else 0
        
        report.append(f"🔄 **Conversion Funnel**")
        report.append(f"   - Raw News → Events: {events_count} 건 ({event_rate:.2f}%)")
        report.append(f"   - Events → Signals: {signals_count} 건 ({signal_rate:.2f}%)")
        
        # Quality Gate 통계 추가
        qg_count = sess.execute(text("SELECT COUNT(*) FROM quality_gate_rejects WHERE rejected_at >= :start"), {"start": today_start_utc}).fetchone()[0]
        if qg_count > 0:
            report.append(f"   - 🚫 Quality Gate Rejects: **{qg_count}** 건 (불량 데이터 차단)")
        report.append(f"   * (낮은 전환율은 노이즈 필터링 정상 작동 또는 Recall 낮음을 의미)")
        report.append("")

        # 4. Golden Dataset (놓친 보석들)
        fn_count = sess.execute(text("SELECT COUNT(*) FROM audit_false_negatives WHERE audited_at >= :start"), {"start": today_start_utc}).fetchone()[0]
        if fn_count > 0:
            res_fn = sess.execute(text("""
            SELECT missed_category, severity, COUNT(*) 
            FROM audit_false_negatives 
            WHERE audited_at >= :start 
            GROUP BY missed_category, severity 
            ORDER BY severity, COUNT(*) DESC
            """), {"start": today_start_utc}).fetchall()
            
            report.append(f"💎 **Golden Dataset (False Negatives)**")
            report.append(f"   - Total Missed: **{fn_count}** 건")
            for cat, sev, count in res_fn[:5]:
                report.append(f"     • [{sev}] {cat}: {count} 건")
            report.append(f"   * (이 데이터는 Phase 4 LLM Extractor 교체 시 기준 척으로 사용됨)")
        else:
            report.append(f"💎 **Golden Dataset**: 금일 새로 발견된 False Negative 없음.")
        report.append("")

        # 5. Source Reputation (Lineage 기반 정확한 품질)
        res_rep = sess.execute(text("""
        SELECT source_key, 
               COUNT(*) as total, 
               SUM(CASE WHEN is_correct = TRUE THEN 1 ELSE 0 END) as wins,
               ROUND(100.0 * SUM(CASE WHEN is_correct = TRUE THEN 1 ELSE 0 END) / COUNT(*), 1) as win_rate
        FROM signal_outcome 
        WHERE source_key IS NOT NULL AND is_correct IS NOT NULL
        GROUP BY source_key 
        HAVING COUNT(*) > 0
        ORDER BY win_rate DESC 
        LIMIT 5
        """)).fetchall()
        
        if res_rep:
            report.append(f"🏆 **Top Sources (Win Rate - Lineage Tracked)**")
            for src, total, wins, rate in res_rep:
                report.append(f"   - {src}: {rate}% ({wins}/{total})")
        else:
            report.append(f"🏆 **Source Reputation**: 아직 충분한 재판 데이터 없음 (Lineage 기록 중).")
        
        # --- [추가] Error Taxonomy (실패 원인 분석) ---
        et_res = sess.execute(text("""
        SELECT failure_reason, COUNT(*) 
        FROM audit_false_negatives 
        WHERE failure_reason IS NOT NULL
        GROUP BY failure_reason
        ORDER BY COUNT(*) DESC
        """)).fetchall()
        
        if et_res:
            report.append(f"\n🧐 **Error Taxonomy **(Why We Missed)")
            report.append(f"   | Failure Reason | Count |")
            report.append(f"   |----------------|-------|")
            for reason, count in et_res:
                # 한글 번역 매핑
                ko_reason = {
                    "ENTITY_RECOGNITION_FAIL": "기업/티커 인식 실패",
                    "EVENT_TYPE_MISCLASS": "이벤트 유형 오판",
                    "SCORE_THRESHOLD_TOO_HIGH": "점수 기준 초과 (보수적)",
                    "CONTEXT_ANALYSIS_REQUIRED": "문맥 분석 필요 (LLM 구간)"
                }.get(reason, reason)
                report.append(f"   | {ko_reason} | {count} |")
            report.append(f"   * (Phase 4 에서 LLM 이 '문맥 분석' 구간을 해결할 것)")
        
        # --- [추가] Data Drift Monitor (뉴스 유형 변화) ---
        # 최근 7 일 vs 그 전 7 일 비교 (간이)
        drift_res = sess.execute(text("""
        SELECT event_type, 
               COUNT(*) FILTER (WHERE timestamp > NOW() - INTERVAL '7 days') as recent,
               COUNT(*) FILTER (WHERE timestamp BETWEEN NOW() - INTERVAL '14 days' AND NOW() - INTERVAL '7 days') as prev
        FROM events
        GROUP BY event_type
        HAVING COUNT(*) > 0
        """)).fetchall()
        
        if drift_res:
            report.append(f"\n📉 **Data Drift Monitor **(Event Type Shift)")
            report.append(f"   | Event Type | Recent(7d) | Prev(7d) | Trend |")
            report.append(f"   |------------|------------|----------|-------|")
            for etype, recent, prev in drift_res:
                if prev == 0: trend = "NEW 🔥"
                elif recent > prev * 1.5: trend = "INCREASE ↗️"
                elif recent < prev * 0.5: trend = "DECREASE ↘️"
                else: trend = "STABLE ➖"
                report.append(f"   | {etype} | {recent} | {prev} | {trend} |")
        
        # --- [추가] Confidence Calibration (점수 신뢰도) ---
        # Score 구간별 실제 승률을 계산하여 AI 의 자신감이 적절한지 검증
        calib_res = sess.execute(text("""
SELECT 
    CASE 
        WHEN signal_score >= 0.90 THEN '0.90+ (Very High)'
        WHEN signal_score >= 0.85 THEN '0.85-0.90 (High)'
        WHEN signal_score >= 0.80 THEN '0.80-0.85 (Moderate)'
        ELSE '0.75-0.80 (Low)'
    END as score_range,
    COUNT(*) as total,
    SUM(CASE WHEN is_correct = TRUE THEN 1 ELSE 0 END) as wins,
    ROUND(100.0 * SUM(CASE WHEN is_correct = TRUE THEN 1 ELSE 0 END) / COUNT(*), 1) as win_rate
FROM signal_outcome
WHERE signal_score IS NOT NULL AND is_correct IS NOT NULL
GROUP BY score_range
ORDER BY score_range DESC
""")).fetchall()

        if calib_res:
            report.append(f"\n🎯 **Confidence Calibration (Score vs Win Rate)**")
            report.append(f"   | Score Range | Trials | Wins | Win Rate |")
            report.append(f"   |-------------|--------|------|----------|")
            for rng, total, wins, rate in calib_res:
                report.append(f"   | {rng} | {total} | {wins} | {rate}% |")
            report.append(f"   * (예: 0.90+ 구간 승률이 50% 라면 AI 과신 상태)")
        else:
            report.append(f"\n🎯 **Confidence Calibration**: 데이터 부족 (결과 확정 대기 중).")
        
        # --- [추가] 오늘의 대표 신호 (Replay Sample) ---
        # 가장 최근의 Signal 하나를 샘플로 보여줌 (Lineage 검증)
        sample = sess.execute(text("""
SELECT so.id, so.ticker, so.pnl_7d_pct, so.is_correct, rn.title
FROM signal_outcome so
JOIN events e ON so.event_id = e.id
JOIN raw_news rn ON e.source_id = rn.id::text
WHERE so.is_correct IS NOT NULL
ORDER BY so.entry_time DESC
LIMIT 1
""")).fetchone()
        
        if sample:
            sid, ticker, pnl, correct, title = sample
            result = "✅ WIN" if correct else "❌ LOSS"
            report.append(f"\n🎬 **Featured Signal Replay **#{sid}")
            report.append(f"   🎫 Ticker: {ticker}")
            report.append(f"   📰 News: {title[:50]}...")
            report.append(f"   🏁 Result: {result} ({pnl:+.2f}%)")
            report.append(f"   ℹ️ Run 'python hermes_replay_viewer.py {sid}' for full story.")

        report.append("=" * 60)
        report.append(f"🚀 **Phase 3 Status**: Data Accumulation & Observation Only.")
        print("\n".join(report))
        return "\n".join(report)

if __name__ == "__main__":
    generate_dashboard()