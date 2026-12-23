-- Hermes Daily Report Query (Save as /home/fred9303/.hermes/services/runtime/sql/daily_report.sql)

SELECT '📊 HERMES DAILY REPORT' as section, '' as detail
UNION ALL
SELECT '1. Data Ingestion', 
       CONCAT(COUNT(*), ' news collected, ', SUM(CASE WHEN is_processed THEN 1 ELSE 0 END), ' processed')
FROM raw_news 
WHERE created_at >= NOW() - INTERVAL '24 hours'
UNION ALL
SELECT '2. Signal Quality', 
       CONCAT(COUNT(*), ' events generated, ', SUM(CASE WHEN level='ALERT' THEN 1 ELSE 0 END), ' alerts')
FROM events -- assume events table has level info or join with queue
WHERE created_at >= NOW() - INTERVAL '24 hours'
UNION ALL
SELECT '3. Paper Trading', 
       CONCAT('PnL: $', ROUND(pnl, 2), ' (', ROUND(pnl_percent, 2), '%)')
FROM (SELECT pnl, pnl_percent FROM portfolio_history ORDER BY timestamp DESC LIMIT 1) sub
UNION ALL
SELECT '4. Top Source', 
       CONCAT(source_key, ' (Accuracy: ', ROUND(accuracy_rate*100, 1), '%)')
FROM v_source_quality 
WHERE total_predictions > 0
ORDER BY accuracy_rate DESC 
LIMIT 1;