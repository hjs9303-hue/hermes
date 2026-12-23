-- keyword_registry
CREATE TABLE IF NOT EXISTS keyword_registry (
    id bigserial PRIMARY KEY,
    canonical_name text NOT NULL,
    aliases text[] NOT NULL DEFAULT '{}',
    category text NOT NULL DEFAULT 'general',
    enabled boolean NOT NULL DEFAULT TRUE,
    priority int NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_keyword_registry_canonical ON keyword_registry (canonical_name);
CREATE INDEX IF NOT EXISTS idx_keyword_registry_category ON keyword_registry (category);

-- raw_news_keywords 확장
ALTER TABLE raw_news_keywords
  ADD COLUMN IF NOT EXISTS canonical_name text,
  ADD COLUMN IF NOT EXISTS category text;
CREATE INDEX IF NOT EXISTS idx_raw_news_keywords_canonical ON raw_news_keywords(canonical_name);
CREATE INDEX IF NOT EXISTS idx_raw_news_keywords_category ON raw_news_keywords(category);

-- filter_log
CREATE TABLE IF NOT EXISTS filter_log (
    id bigserial PRIMARY KEY,
    raw_news_id uuid REFERENCES raw_news(id) ON DELETE CASCADE,
    stage text NOT NULL,
    decision text NOT NULL,
    matched_keywords text[],
    rule_score double precision,
    reason text,
    reason_code text,
    metadata jsonb,
    logged_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX IF NOT EXISTS idx_filter_log_news ON filter_log(raw_news_id);
CREATE INDEX IF NOT EXISTS idx_filter_log_stage_decision ON filter_log(stage, decision);
CREATE INDEX IF NOT EXISTS idx_filter_log_reason_code ON filter_log(reason_code);

-- keyword_quality_daily
CREATE TABLE IF NOT EXISTS keyword_quality_daily (
    id bigserial PRIMARY KEY,
    date date NOT NULL DEFAULT CURRENT_DATE,
    canonical text NOT NULL,
    category text NOT NULL DEFAULT 'general',
    matched_count int NOT NULL DEFAULT 0,
    pass_count int NOT NULL DEFAULT 0,
    discard_count int NOT NULL DEFAULT 0,
    llm_calls int NOT NULL DEFAULT 0,
    event_count int NOT NULL DEFAULT 0,
    conversion_rate float,
    llm_efficiency float,
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX IF NOT EXISTS uq_keyword_quality_daily_canonical_date ON keyword_quality_daily (date, canonical);
CREATE INDEX IF NOT EXISTS idx_keyword_quality_daily_category ON keyword_quality_daily (category, date);
