import os
import re
import datetime
from flask import Flask, render_template, request, redirect, url_for, flash, session, make_response
from werkzeug.security import generate_password_hash, check_password_hash
from supabase import create_client, Client
from dotenv import load_dotenv

# ──────────────────────────────────────────────
# ENVIRONMENT & APP BOOTSTRAP
# ──────────────────────────────────────────────
load_dotenv()  # Loads .env file for local development (ignored on Vercel)

app = Flask(__name__)

# ── Secret key for secure admin sessions ──
# In production, override this via SECRET_KEY environment variable
app.secret_key = os.environ.get('SECRET_KEY', 'ecommdots_million_dollar_vault_key_2026')

# ──────────────────────────────────────────────
# SUPABASE CLIENT INITIALISATION
# ──────────────────────────────────────────────
SUPABASE_URL = os.environ.get('SUPABASE_URL')
SUPABASE_SERVICE_ROLE_KEY = os.environ.get('SUPABASE_SERVICE_ROLE_KEY')

if not SUPABASE_URL or not SUPABASE_SERVICE_ROLE_KEY:
    raise EnvironmentError(
        "\n\n[ECOMMDOTS CMS] FATAL: Supabase credentials are missing.\n"
        "Please set SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY\n"
        "  • Locally: create a .env file (copy from .env.example)\n"
        "  • Vercel:  add them under Project Settings → Environment Variables\n"
    )

supabase: Client = create_client(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY)


# ──────────────────────────────────────────────
# UTILITY HELPERS
# ──────────────────────────────────────────────

def generate_slug(title: str) -> str:
    """Converts a blog title into a clean, SEO-optimised URL slug."""
    slug = title.lower().strip()
    slug = re.sub(r'[^\w\s-]', '', slug)
    slug = re.sub(r'[\s_-]+', '-', slug)
    return slug


def rows_to_dicts(rows):
    """
    Supabase Python client returns plain Python dicts/lists.
    This helper is a thin pass-through that ensures consistent access
    patterns across the rest of the app (Jinja2 templates use dict-style
    access, e.g. article['title'], which works natively).
    """
    return rows if rows else []


# ──────────────────────────────────────────────
# 1. PUBLIC SEO ROUTES (THE FRONTEND)
# ──────────────────────────────────────────────

@app.route('/')
def blog_grid():
    """
    Initial load.
    • Fetches the 10 most recent articles.
    • Counts every category in the database.
    • Passes totals + articles to blog_grid.html exactly as before.
    """
    # 1. Fetch the first 10 articles (newest first)
    articles_resp = (
        supabase.table('articles')
        .select('*')
        .order('created_at', desc=True)
        .limit(10)
        .execute()
    )
    articles = rows_to_dicts(articles_resp.data)

    # 2. Total article count (for the "All" button and load-more math)
    total_resp = (
        supabase.table('articles')
        .select('id', count='exact')
        .execute()
    )
    total_articles = total_resp.count if total_resp.count is not None else 0

    # 3. Dynamically calculate per-category counts
    #    Supabase doesn't expose GROUP BY directly via the Python client,
    #    so we pull category + id only and aggregate in Python.
    #    This is fast: we're only selecting two lightweight columns.
    cat_resp = (
        supabase.table('articles')
        .select('category')
        .execute()
    )
    cat_counts: dict = {}
    for row in (cat_resp.data or []):
        cat = row['category']
        cat_counts[cat] = cat_counts.get(cat, 0) + 1

    return render_template(
        'blog_grid.html',
        articles=articles,
        total_articles=total_articles,
        cat_counts=cat_counts
    )


@app.route('/api/load_more')
def load_more():
    """
    Asynchronous API endpoint for BOTH pagination and category filtering.
    Keeps the exact same query-parameter contract that the frontend JS expects:
      ?offset=<int>&category=<str>
    Returns:
      • HTML fragment (rendered _blog_loop.html)
      • X-Total-Count  header  (total articles in this category)
      • X-Returned-Count header (how many were returned this call)
    """
    offset = int(request.args.get('offset', 0))
    category = request.args.get('category', 'all')
    limit = 10

    if category == 'all':
        # ── All categories ──
        articles_resp = (
            supabase.table('articles')
            .select('*')
            .order('created_at', desc=True)
            .range(offset, offset + limit - 1)   # Supabase range is inclusive
            .execute()
        )
        total_resp = (
            supabase.table('articles')
            .select('id', count='exact')
            .execute()
        )
    else:
        # ── Single category ──
        articles_resp = (
            supabase.table('articles')
            .select('*')
            .eq('category', category)
            .order('created_at', desc=True)
            .range(offset, offset + limit - 1)
            .execute()
        )
        total_resp = (
            supabase.table('articles')
            .select('id', count='exact')
            .eq('category', category)
            .execute()
        )

    articles = rows_to_dicts(articles_resp.data)
    total_in_cat = total_resp.count if total_resp.count is not None else 0

    # Render ONLY the card fragment — identical to the SQLite version
    html_fragment = render_template('_blog_loop.html', articles=articles)

    # Package response with the same metadata headers the frontend JS reads
    response = make_response(html_fragment)
    response.headers['X-Total-Count'] = total_in_cat
    response.headers['X-Returned-Count'] = len(articles)
    return response


@app.route('/blog/<string:slug>')
def article_view(slug):
    """
    Single-article reader page.
    Queries Supabase by slug and passes the article dict to article.html.
    Returns 404 if the slug doesn't exist.
    """
    resp = (
        supabase.table('articles')
        .select('*')
        .eq('slug', slug)
        .limit(1)
        .execute()
    )

    if not resp.data:
        return render_template('404_vault.html'), 404

    article = resp.data[0]
    return render_template('article.html', article=article)


# ──────────────────────────────────────────────
# 2. THE SECURE COMMAND CENTER (ADMIN CMS)
# ──────────────────────────────────────────────

@app.route('/admin-login', methods=['GET', 'POST'])
def admin_login():
    """High-contrast, secure login gateway."""
    if request.method == 'POST':
        username = request.form['username']
        password = request.form['password']

        resp = (
            supabase.table('users')
            .select('*')
            .eq('username', username)
            .limit(1)
            .execute()
        )

        if resp.data and check_password_hash(resp.data[0]['password'], password):
            session['logged_in'] = True
            session['username'] = username
            return redirect(url_for('admin_dashboard'))
        else:
            flash('Access Denied. Invalid credentials.')

    return '''
        <body style="background:#0a0a0a; color:#fff; font-family:sans-serif; display:flex; justify-content:center; align-items:center; height:100vh; margin:0;">
            <div style="background:#111; padding:40px; border-radius:8px; border:1px solid rgba(255,255,255,0.1); width:100%; max-width:350px; box-shadow:0 20px 40px rgba(0,0,0,0.5), 0 0 40px rgba(217,35,45,0.1);">
                <h2 style="margin-top:0; font-weight:800; letter-spacing:2px;">CMS <span style="color:#d9232d;">ECOMMDOTS</span></h2>
                <form method="post" style="display:flex; flex-direction:column; gap:15px;">
                    <input type="text" name="username" placeholder="Username" required style="background:#050505; border:1px solid #333; color:#fff; padding:12px; outline:none;">
                    <input type="password" name="password" placeholder="Password" required style="background:#050505; border:1px solid #333; color:#fff; padding:12px; outline:none;">
                    <button type="submit" style="background:#d9232d; color:#fff; border:none; padding:14px; font-weight:bold; letter-spacing:1px; cursor:pointer; margin-top:10px;">LOGIN</button>
                </form>
            </div>
        </body>
    '''


@app.route('/admin', methods=['GET', 'POST'])
def admin_dashboard():
    """The Command Center: View and Publish Articles."""
    if not session.get('logged_in'):
        return redirect(url_for('admin_login'))

    if request.method == 'POST':
        title        = request.form['title']
        category     = request.form['category']
        subcategory  = request.form['subcategory']
        read_time    = request.form['read_time']
        excerpt      = request.form['excerpt']
        content      = request.form['content']
        author_name  = request.form['author_name']
        author_image = request.form['author_image']
        thumbnail_url = request.form['thumbnail_url']

        # Checkboxes for layout modifiers
        is_wide     = True if 'is_wide'     in request.form else False
        is_featured = True if 'is_featured' in request.form else False

        slug         = generate_slug(title)
        publish_date = datetime.datetime.now().strftime("%B %Y")

        # Check for duplicate slug before inserting
        existing = (
            supabase.table('articles')
            .select('id')
            .eq('slug', slug)
            .limit(1)
            .execute()
        )

        if existing.data:
            flash('Deploy Failed: An article with a similar title or slug already exists.')
        else:
            supabase.table('articles').insert({
                'title':         title,
                'slug':          slug,
                'category':      category,
                'subcategory':   subcategory,
                'read_time':     int(read_time),
                'publish_date':  publish_date,
                'excerpt':       excerpt,
                'content':       content,
                'author_name':   author_name,
                'author_image':  author_image,
                'thumbnail_url': thumbnail_url,
                'is_wide':       is_wide,
                'is_featured':   is_featured,
            }).execute()
            flash('Masterpiece successfully deployed to the live grid.')

    # Pull all articles for the management table (lightweight columns only)
    articles_resp = (
        supabase.table('articles')
        .select('id, title, category, publish_date, slug')
        .order('created_at', desc=True)
        .execute()
    )
    articles = rows_to_dicts(articles_resp.data)

    return render_template('admin.html', articles=articles)


@app.route('/admin/delete/<int:article_id>', methods=['POST'])
def delete_article(article_id):
    """Permanently purges an article from Supabase."""
    if not session.get('logged_in'):
        return redirect(url_for('admin_login'))

    supabase.table('articles').delete().eq('id', article_id).execute()
    flash('Digital asset permanently destroyed.')
    return redirect(url_for('admin_dashboard'))


@app.route('/admin/logout')
def logout():
    session.clear()
    return redirect(url_for('admin_login'))


# ──────────────────────────────────────────────
# CONTEXTUAL 404 ROUTING
# ──────────────────────────────────────────────

@app.errorhandler(404)
def page_not_found(e):
    if request.path.startswith('/article/') or request.path.startswith('/blog'):
        return render_template('404_vault.html'), 404
    return render_template('404_agency.html'), 404


# ──────────────────────────────────────────────
# ENTRY POINT
# ──────────────────────────────────────────────

if __name__ == '__main__':
    # Debug is strictly False for production
    app.run(debug=False)