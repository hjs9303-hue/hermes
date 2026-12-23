CREATE TABLE IF NOT EXISTS processed_image_analysis (
    raw_message_id INTEGER PRIMARY KEY,
    concept_id VARCHAR(64),
    status VARCHAR(32),
    provider VARCHAR(64),
    asset VARCHAR(64),
    signal VARCHAR(16),
    confidence NUMERIC(3,2),
    processed_at TIMESTAMPTZ DEFAULT NOW()
);
