-- ═══════════════════════════════════════════════════════════════════════
--  ECOMMDOTS INTELLIGENCE VAULT — Supabase Database Setup
--  Paste this entire script into:
--    Supabase Dashboard → SQL Editor → New Query → Run
-- ═══════════════════════════════════════════════════════════════════════


-- ──────────────────────────────────────────────────────────────────────
--  1. ARTICLES TABLE
--     Mirrors the exact SQLite schema used by app.py.
--     Every column name, type, and default is preserved.
-- ──────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS articles (
    id            BIGSERIAL     PRIMARY KEY,
    title         TEXT          NOT NULL,
    slug          TEXT          NOT NULL UNIQUE,
    category      TEXT          NOT NULL DEFAULT '',
    subcategory   TEXT                   DEFAULT '',
    read_time     INTEGER                DEFAULT 5,
    publish_date  TEXT                   DEFAULT '',
    excerpt       TEXT                   DEFAULT '',
    content       TEXT                   DEFAULT '',
    author_name   TEXT                   DEFAULT '',
    author_image  TEXT                   DEFAULT '',
    thumbnail_url TEXT                   DEFAULT '',
    is_wide       BOOLEAN                DEFAULT FALSE,
    is_featured   BOOLEAN                DEFAULT FALSE,
    created_at    TIMESTAMPTZ   NOT NULL DEFAULT NOW(),
    updated_at    TIMESTAMPTZ   NOT NULL DEFAULT NOW()
);

-- ──────────────────────────────────────────────────────────────────────
--  2. PERFORMANCE INDEXES
-- ──────────────────────────────────────────────────────────────────────

-- Slug lookups (article_view route: /blog/<slug>)
CREATE UNIQUE INDEX IF NOT EXISTS idx_articles_slug
    ON articles (slug);

-- Category filtering (load_more API + cat counts on homepage)
CREATE INDEX IF NOT EXISTS idx_articles_category
    ON articles (category);

-- Newest-first ordering (all listing queries)
CREATE INDEX IF NOT EXISTS idx_articles_created_at
    ON articles (created_at DESC);

-- Combined index for category + created_at (optimises filtered pagination)
CREATE INDEX IF NOT EXISTS idx_articles_category_created
    ON articles (category, created_at DESC);


-- ──────────────────────────────────────────────────────────────────────
--  3. UPDATED_AT AUTO-UPDATE TRIGGER
--     Keeps updated_at accurate whenever a row is modified.
-- ──────────────────────────────────────────────────────────────────────
CREATE OR REPLACE FUNCTION trigger_set_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS set_articles_updated_at ON articles;
CREATE TRIGGER set_articles_updated_at
    BEFORE UPDATE ON articles
    FOR EACH ROW EXECUTE FUNCTION trigger_set_updated_at();


-- ──────────────────────────────────────────────────────────────────────
--  4. USERS TABLE  (Admin CMS authentication)
-- ──────────────────────────────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS users (
    id         BIGSERIAL   PRIMARY KEY,
    username   TEXT        NOT NULL UNIQUE,
    password   TEXT        NOT NULL,          -- Werkzeug hashed password
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE UNIQUE INDEX IF NOT EXISTS idx_users_username
    ON users (username);


-- ──────────────────────────────────────────────────────────────────────
--  5. ROW LEVEL SECURITY (RLS)
--     The Flask backend uses the service_role key which BYPASSES RLS.
--     We still enable RLS as a security best practice so that the
--     anon / authenticated roles cannot access these tables directly
--     from the browser (protects against accidental key exposure).
-- ──────────────────────────────────────────────────────────────────────
ALTER TABLE articles ENABLE ROW LEVEL SECURITY;
ALTER TABLE users    ENABLE ROW LEVEL SECURITY;

-- Allow public read on articles (the blog is public)
DROP POLICY IF EXISTS "Public can read articles" ON articles;
CREATE POLICY "Public can read articles"
    ON articles FOR SELECT
    USING (true);

-- No direct public write access — all writes go through the Flask backend
-- with the service_role key, which bypasses RLS entirely.


-- ──────────────────────────────────────────────────────────────────────
--  6. SEED THE MASTER ADMIN USER
--     Password: EliteCMS2026!
--     The hash below was generated with Werkzeug's generate_password_hash().
--     You can regenerate it locally:
--       python -c "from werkzeug.security import generate_password_hash; print(generate_password_hash('EliteCMS2026!'))"
--     Then replace the value below before running this script.
--
--     IMPORTANT: Change the password immediately after first login.
-- ──────────────────────────────────────────────────────────────────────
INSERT INTO users (username, password)
VALUES (
    'admin',
    'scrypt:32768:8:1$BewUxfpmHfwtyXlH$3f639616fdeb2af4f2e4065806a355cc097d96680ba64399d0c4813d08baec4c584e65c7403f20b4ffa0675428e7ae683e313ed96c505bd695d58e0f4fc13f50'   -- ← Replace with your real hash
)
ON CONFLICT (username) DO NOTHING;

-- ════════════════════════════════════════════════════════════════════════
--  SETUP COMPLETE
--  Verify in: Supabase Dashboard → Table Editor
--  You should see: articles  |  users
-- ════════════════════════════════════════════════════════════════════════
