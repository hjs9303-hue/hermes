-- Hermes Alert History Schema
-- 목적: Alert 발송 이력 기록 (증거/감사/중복방지)

CREATE TABLE IF NOT EXISTS alerts_history (
    id SERIAL PRIMARY KEY,
    occurred_at TIMESTAMP NOT NULL DEFAULT NOW(),
    rule_name VARCHAR(100) NOT NULL,
    severity VARCHAR(20) NOT NULL CHECK (severity IN ('INFO', 'WARNING', 'ERROR', 'CRITICAL')),
    title VARCHAR(255) NOT NULL,
    message TEXT NOT NULL,
    metadata JSONB DEFAULT '{}',
    sent BOOLEAN NOT NULL DEFAULT FALSE,
    sent_at TIMESTAMP,
    suppressed BOOLEAN NOT NULL DEFAULT FALSE,
    suppression_reason VARCHAR(255),
    created_at TIMESTAMP NOT NULL DEFAULT NOW()
);

-- 인덱스: 최근 N 분 Alert 조회 (중복방지용)
CREATE INDEX IF NOT EXISTS idx_alerts_occurred_at ON alerts_history(occurred_at);
CREATE INDEX IF NOT EXISTS idx_alerts_rule ON alerts_history(rule_name);
CREATE INDEX IF NOT EXISTS idx_alerts_severity ON alerts_history(severity);

-- 상태 기록용 테이블 (Alert 추가 상태)
CREATE TABLE IF NOT EXISTS alert_state (
    rule_name VARCHAR(100) PRIMARY KEY,
    last_occurred_at TIMESTAMP,
    last_sent_at TIMESTAMP,
    consecutive_count INTEGER NOT NULL DEFAULT 0,
    suppressed_until TIMESTAMP,
    last_error TEXT,
    updated_at TIMESTAMP NOT NULL DEFAULT NOW()
);

COMMENT ON TABLE alert_state IS 'Alert Rule 별 상태 기록 (중복방지/Suppression 관리)';