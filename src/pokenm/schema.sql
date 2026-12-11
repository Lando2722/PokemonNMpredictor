PRAGMA journal_mode = WAL;

CREATE TABLE IF NOT EXISTS sets (
    id TEXT PRIMARY KEY,
    name TEXT,
    serie TEXT,
    release_date TEXT,
    printed_total INTEGER,
    total INTEGER,
    era TEXT,
    print_score REAL
);

-- One row per card *printing* (holofoil, normal, reverse-holofoil, 1st-edition ...).
CREATE TABLE IF NOT EXISTS cards (
    sku TEXT PRIMARY KEY,              -- "<card_id>|<printing>"
    card_id TEXT NOT NULL,
    printing TEXT NOT NULL,
    set_id TEXT REFERENCES sets(id),
    number TEXT,
    name TEXT,
    pokemon TEXT,                      -- species or trainer name used for popularity
    dex INTEGER,
    rarity TEXT,
    art_type TEXT,
    tcgplayer_id INTEGER,
    cardmarket_id INTEGER,
    image_url TEXT,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_cards_pokemon ON cards(pokemon);
CREATE INDEX IF NOT EXISTS idx_cards_card ON cards(card_id);

CREATE TABLE IF NOT EXISTS pokemon (
    dex INTEGER,
    name TEXT PRIMARY KEY,
    base_popularity REAL,
    tier TEXT,
    family TEXT
);

-- Daily price observations. ASK and MARKET/SOLD-derived fields are separate columns.
CREATE TABLE IF NOT EXISTS price_snapshots (
    sku TEXT NOT NULL,
    source TEXT NOT NULL,              -- tcgplayer | cardmarket | ebay_active
    date TEXT NOT NULL,                -- YYYY-MM-DD
    market REAL,                       -- TCGPlayer market (recent-sales based) / Cardmarket trend
    lowest_ask REAL,                   -- lowest active listing (ASK, not a sale)
    mid REAL,
    high REAL,
    avg1 REAL, avg7 REAL, avg30 REAL,  -- Cardmarket sold averages (EUR)
    listing_count INTEGER,
    PRIMARY KEY (sku, source, date)
);

-- Individual completed sales (comps). is_sold=0 rows are asks kept for reference.
CREATE TABLE IF NOT EXISTS sales (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sku TEXT NOT NULL,
    source TEXT NOT NULL,              -- ebay | tcgplayer | pricecharting | other
    sold_at TEXT NOT NULL,             -- YYYY-MM-DD
    price REAL NOT NULL,
    shipping REAL DEFAULT 0,
    condition TEXT DEFAULT 'NM',
    title TEXT,
    url TEXT,
    is_sold INTEGER DEFAULT 1,
    imported_by TEXT DEFAULT 'manual',
    UNIQUE (sku, source, sold_at, price, title)
);
CREATE INDEX IF NOT EXISTS idx_sales_sku ON sales(sku, sold_at);

-- 2-week buckets anchored to Monday 2024-01-01 (julianday 2460310.5).
CREATE VIEW IF NOT EXISTS buckets_2wk_snapshots AS
SELECT sku, source,
       CAST((julianday(date) - 2460310.5) / 14 AS INTEGER) AS bucket,
       date(2460310.5 + CAST((julianday(date) - 2460310.5) / 14 AS INTEGER) * 14) AS bucket_start,
       AVG(market) AS avg_market, MIN(market) AS min_market, MAX(market) AS max_market,
       AVG(lowest_ask) AS avg_lowest_ask, AVG(avg7) AS avg_cm_avg7,
       COUNT(*) AS n_days
FROM price_snapshots GROUP BY sku, source, bucket;

CREATE VIEW IF NOT EXISTS buckets_2wk_sales AS
SELECT sku,
       CAST((julianday(sold_at) - 2460310.5) / 14 AS INTEGER) AS bucket,
       date(2460310.5 + CAST((julianday(sold_at) - 2460310.5) / 14 AS INTEGER) * 14) AS bucket_start,
       COUNT(*) AS n_sales, AVG(price + shipping) AS avg_total, MIN(price + shipping) AS min_total,
       MAX(price + shipping) AS max_total
FROM sales WHERE is_sold = 1 AND condition = 'NM'
GROUP BY sku, bucket;

CREATE TABLE IF NOT EXISTS catalysts (
    id TEXT PRIMARY KEY,
    title TEXT,
    kind TEXT,
    target TEXT,                       -- JSON list
    impact REAL,
    announced TEXT,
    event_date TEXT,
    half_life_days REAL,
    reprint_risk INTEGER DEFAULT 0,
    confirmed INTEGER DEFAULT 1,
    source_url TEXT
);

CREATE TABLE IF NOT EXISTS news_items (
    url TEXT PRIMARY KEY,
    feed TEXT,
    title TEXT,
    published TEXT,
    matched_pokemon TEXT,              -- JSON list
    status TEXT DEFAULT 'new'          -- new | promoted | dismissed
);

CREATE TABLE IF NOT EXISTS trend_signals (
    pokemon TEXT, date TEXT, source TEXT, value REAL,
    PRIMARY KEY (pokemon, date, source)
);

CREATE TABLE IF NOT EXISTS scores (
    sku TEXT, date TEXT, profile TEXT,
    bucket TEXT, price REAL, fair_value REAL,
    V REAL, P REAL, S REAL, M REAL, C REAL, L REAL,
    boom REAL, net_margin REAL, flags TEXT,
    PRIMARY KEY (sku, date, profile)
);

CREATE TABLE IF NOT EXISTS watchlist (
    sku TEXT PRIMARY KEY, added TEXT, note TEXT, target_buy REAL
);

CREATE TABLE IF NOT EXISTS purchases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    sku TEXT, date TEXT, price REAL, shipping REAL, venue TEXT, note TEXT,
    sold_date TEXT, sold_price REAL
);

-- Japanese cards (separate universe: priced from Cardmarket EUR only; not scored).
-- Prices go to price_snapshots with source='cardmarket_ja' (market=trend, lowest_ask=low, avg1/7/30).
CREATE TABLE IF NOT EXISTS jp_cards (
    sku TEXT PRIMARY KEY,              -- "ja:<card_id>|<variant>"
    card_id TEXT NOT NULL,
    variant TEXT NOT NULL,             -- e.g. normal, holo, reverse, reverse-2 (special pattern), 1st-edition-normal, unlimited-normal
    set_id TEXT,
    set_name TEXT,                     -- Japanese set name
    release_date TEXT,
    number TEXT,
    name TEXT,                         -- Japanese card name
    pokemon TEXT,                      -- English species name (from dex id)
    dex INTEGER,
    rarity TEXT,
    image_url TEXT,
    cardmarket_id INTEGER,
    tcgplayer_id INTEGER,
    updated_at TEXT
);
CREATE INDEX IF NOT EXISTS idx_jp_pokemon ON jp_cards(pokemon);

CREATE TABLE IF NOT EXISTS fx_rates (
    date TEXT NOT NULL, pair TEXT NOT NULL, rate REAL NOT NULL,
    PRIMARY KEY (date, pair)
);
