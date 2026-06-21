#!/usr/bin/env python3
"""
═══════════════════════════════════════════════════════════════════════════
  ECOMMDOTS INTELLIGENCE VAULT
  SQLite → Supabase Migration Script
  File: migrate_sqlite_to_supabase.py

  Run ONCE from your project root after:
    1. Creating the Supabase tables (supabase_setup.sql)
    2. Filling in .env with your SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY

  Usage:
    python migrate_sqlite_to_supabase.py

  The script is safe to re-run — it uses upsert (ON CONFLICT DO UPDATE)
  so duplicate slugs are updated, not duplicated.
═══════════════════════════════════════════════════════════════════════════
"""

import os
import sys
import sqlite3
from dotenv import load_dotenv
from supabase import create_client, Client

# ── Load environment variables from .env ──
load_dotenv()

SUPABASE_URL = os.environ.get('SUPABASE_URL')
SUPABASE_SERVICE_ROLE_KEY = os.environ.get('SUPABASE_SERVICE_ROLE_KEY')
SQLITE_DB_PATH = os.environ.get('SQLITE_DB_PATH', 'ecommdots.db')

# ── Banner ──
print("\n" + "═" * 60)
print("  ECOMMDOTS — SQLite → Supabase Migration")
print("═" * 60)

# ── Validate credentials ──
if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
    print("\n[ERROR] Missing Supabase credentials.")
    print("  Create a .env file (copy .env.example) and fill in:")
    print("    SUPABASE_URL=https://your-project-id.supabase.co")
    print("    SUPABASE_SERVICE_ROLE_KEY=your-service-role-key")
    sys.exit(1)

if not os.path.exists(SQLITE_DB_PATH):
    print(f"\n[ERROR] SQLite database not found at: {SQLITE_DB_PATH}")
    print(f"  Set the correct path via: SQLITE_DB_PATH=/path/to/ecommdots.db")
    sys.exit(1)

print(f"\n  SQLite source : {SQLITE_DB_PATH}")
print(f"  Supabase URL  : {SUPABASE_URL}\n")

# ── Connect to Supabase ──
try:
    supabase: Client = create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)
    print("[OK] Connected to Supabase.")
except Exception as e:
    print(f"\n[ERROR] Could not connect to Supabase: {e}")
    sys.exit(1)

# ── Connect to SQLite ──
try:
    conn = sqlite3.connect(SQLITE_DB_PATH)
    conn.row_factory = sqlite3.Row
    print("[OK] Connected to SQLite database.")
except Exception as e:
    print(f"\n[ERROR] Could not open SQLite database: {e}")
    sys.exit(1)

# ─────────────────────────────────────────────
#  MIGRATE ARTICLES
# ─────────────────────────────────────────────
print("\n" + "─" * 60)
print("  Migrating: articles")
print("─" * 60)

try:
    rows = conn.execute("SELECT * FROM articles ORDER BY created_at ASC").fetchall()
    print(f"  Found {len(rows)} article(s) in SQLite.\n")
except Exception as e:
    print(f"[ERROR] Could not read articles table: {e}")
    print("  Ensure the SQLite database has an 'articles' table.")
    conn.close()
    sys.exit(1)

success_count = 0
skip_count    = 0
error_count   = 0

for row in rows:
    # Build a clean dict from the SQLite Row
    article = {
        'title':         row['title'],
        'slug':          row['slug'],
        'category':      row['category']      or '',
        'subcategory':   row['subcategory']   or '',
        'read_time':     int(row['read_time'] or 5),
        'publish_date':  row['publish_date']  or '',
        'excerpt':       row['excerpt']       or '',
        'content':       row['content']       or '',
        'author_name':   row['author_name']   or '',
        'author_image':  row['author_image']  or '',
        'thumbnail_url': row['thumbnail_url'] or '',
        # Convert SQLite integers (0/1) → PostgreSQL booleans
        'is_wide':       bool(row['is_wide']     if 'is_wide'     in row.keys() else 0),
        'is_featured':   bool(row['is_featured'] if 'is_featured' in row.keys() else 0),
    }

    # Preserve original created_at if it exists and looks like a timestamp
    created_at = None
    try:
        if 'created_at' in row.keys() and row['created_at']:
            created_at = str(row['created_at'])
            # SQLite stores as "YYYY-MM-DD HH:MM:SS" — Supabase wants ISO 8601
            if 'T' not in created_at:
                created_at = created_at.replace(' ', 'T') + '+00:00'
            article['created_at'] = created_at
    except Exception:
        pass  # Fall back to Supabase default (NOW())

    try:
        # Upsert on slug: safe to re-run without creating duplicates
        resp = (
            supabase.table('articles')
            .upsert(article, on_conflict='slug')
            .execute()
        )
        success_count += 1
        print(f"  [OK]  {article['slug']}")
    except Exception as e:
        error_count += 1
        print(f"  [ERR] {article['slug']} → {e}")

print(f"\n  Articles migrated : {success_count}")
if skip_count:   print(f"  Skipped           : {skip_count}")
if error_count:  print(f"  Errors            : {error_count}")


# ─────────────────────────────────────────────
#  MIGRATE USERS (admin credentials)
# ─────────────────────────────────────────────
print("\n" + "─" * 60)
print("  Migrating: users")
print("─" * 60)

try:
    user_rows = conn.execute("SELECT * FROM users").fetchall()
    print(f"  Found {len(user_rows)} user(s) in SQLite.\n")

    for user in user_rows:
        user_data = {
            'username': user['username'],
            'password': user['password'],
        }
        try:
            supabase.table('users').upsert(user_data, on_conflict='username').execute()
            print(f"  [OK]  user: {user['username']}")
        except Exception as e:
            print(f"  [ERR] user: {user['username']} → {e}")

except Exception as e:
    print(f"  [WARN] Could not migrate users: {e}")
    print("  The admin user will need to be created manually via the SQL setup script.")

# ── Close SQLite connection ──
conn.close()

# ─────────────────────────────────────────────
#  DONE
# ─────────────────────────────────────────────
print("\n" + "═" * 60)
print("  MIGRATION COMPLETE")
print("═" * 60)
print("""
  Next steps:
    1. Open your Supabase dashboard → Table Editor
    2. Click on 'articles' — confirm all rows are present
    3. Click on 'users'   — confirm the admin user exists
    4. Run your Flask app:  python app.py
    5. Visit http://localhost:5000 and test the homepage

  If any rows errored, re-run this script — it is idempotent (safe).
""")
