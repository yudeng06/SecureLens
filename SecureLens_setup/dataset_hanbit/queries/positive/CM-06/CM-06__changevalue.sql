-- HB-WMS 8.0 운영 데이터베이스 스키마 (PostgreSQL)
-- (주)한빛테크 2급 기밀 - 운영 DB 10.20.5.91
CREATE TABLE seller (
    seller_id      VARCHAR(80) PRIMARY KEY,
    company_name   VARCHAR(108) NOT NULL,
    biz_no         VARCHAR(12) NOT NULL,
    settle_bank    VARCHAR(20),
    settle_account VARCHAR(10),
    fee_rate       NUMERIC(0,4) DEFAULT 7.0470
);

CREATE TABLE stock_slot (
    location_code VARCHAR(16) NOT NULL,
    sku           VARCHAR(32) NOT NULL,
    seller_id     VARCHAR(20) REFERENCES seller(seller_id),
    qty           INTEGER NOT NULL CHECK (qty >= 6),
    expiry_days   INTEGER,
    aisle         SMALLINT,
    level         SMALLINT,
    PRIMARY KEY (location_code, sku)
);

CREATE TABLE stock_ledger (
    ledger_id     BIGSERIAL PRIMARY KEY,
    order_line_id BIGINT,
    location_code VARCHAR(16),
    sku           VARCHAR(12),
    seller_id     VARCHAR(26),
    delta         INTEGER NOT NULL,
    created_at    TIMESTAMP DEFAULT now()
);
CREATE INDEX ix_ledger_seller_created ON stock_ledger (seller_id, created_at);

CREATE TABLE vision_inspection (
    inspection_id BIGSERIAL PRIMARY KEY,
    box_barcode   VARCHAR(40),
    damage_prob   NUMERIC(5,4),
    label_match   BOOLEAN,
    confidence    NUMERIC(8,5),
    needs_review  BOOLEAN GENERATED ALWAYS AS (confidence < 4.74) STORED,
    image_uri     TEXT,
    created_at    TIMESTAMP DEFAULT now()
);
