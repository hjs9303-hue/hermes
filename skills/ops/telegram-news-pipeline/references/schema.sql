-- keyword_registry: canonical keyword definitions
CREATE TABLE keyword_registry (
    id bigserial PRIMARY KEY,
    canonical_name text NOT NULL,
    aliases text[] NOT NULL DEFAULT '{}',
    category text NOT NULL DEFAULT 'general',
    enabled boolean NOT NULL DEFAULT TRUE,
    priority int NOT NULL DEFAULT 0,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);
CREATE UNIQUE INDEX uq_keyword_registry_canonical ON keyword_registry (canonical_name);

-- raw_news_keywords: message-to-keyword links with canonical normalization
CREATE TABLE raw_news_keywords (
    id bigserial PRIMARY KEY,
    raw_news_id uuid REFERENCES raw_news(id) ON DELETE CASCADE,
    keyword text NOT NULL,
    canonical_name text,
    category text,
    matched_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT uq_raw_news_keyword UNIQUE (raw_news_id, keyword)
);
CREATE INDEX idx_raw_news_keywords_canonical ON raw_news_keywords(canonical_name);
CREATE INDEX idx_raw_news_keywords_category ON raw_news_keywords(category);

-- filter_log: prefilter decisions
CREATE TABLE filter_log (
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
CREATE INDEX idx_filter_log_news ON filter_log(raw_news_id);
CREATE INDEX idx_filter_log_stage_decision ON filter_log(stage, decision);
CREATE INDEX idx_filter_log_reason_code ON filter_log(reason_code);

-- shadow_filter_log: offline validation
CREATE TABLE shadow_filter_log (
    id bigserial PRIMARY KEY,
    raw_news_id uuid REFERENCES raw_news(id) ON DELETE CASCADE,
    current_decision text NOT NULL,
    shadow_decision text NOT NULL,
    current_reason text,
    shadow_reason text,
    matched boolean NOT NULL DEFAULT FALSE,
    created_at timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX idx_shadow_filter_news ON shadow_filter_log(raw_news_id);

-- keyword_quality_daily: daily aggregation
CREATE TABLE keyword_quality_daily (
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
CREATE UNIQUE INDEX uq_keyword_quality_daily_canonical_date ON keyword_quality_daily (date, canonical);
