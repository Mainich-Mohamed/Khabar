import json

import psycopg
from psycopg.rows import dict_row

# Idempotent schema upgrades, applied at every start. init.sql only runs when the
# Postgres volume is first created, so new columns/tables must be added here
SCHEMA_UPGRADES = [
    "ALTER TABLE articles ADD COLUMN IF NOT EXISTS lead TEXT",
    "ALTER TABLE articles ADD COLUMN IF NOT EXISTS lead_status TEXT",  # ok | failed | skipped
    """
    CREATE TABLE IF NOT EXISTS digests (
        id            BIGSERIAL PRIMARY KEY,
        kind          TEXT        NOT NULL,          -- summary | headlines
        created_at    TIMESTAMPTZ NOT NULL DEFAULT now(),
        subject       TEXT        NOT NULL,
        payload       JSONB       NOT NULL,          -- structured stories: feeds the email now, the app later
        model         TEXT,
        input_tokens  INT         DEFAULT 0,
        output_tokens INT         DEFAULT 0,
        fallback_categories TEXT[] DEFAULT '{}'      -- categories that fell back to headlines
    )
    """,
    """ 
    CREATE TABLE IF NOT EXISTS subscribers (
        id                   BIGSERIAL PRIMARY KEY,
        email                TEXT        NOT NULL UNIQUE CHECK (email = lower(email)),
        brief_lang           TEXT        NOT NULL CHECK (brief_lang IN ('en', 'ar')),
        status               TEXT        NOT NULL DEFAULT 'pending'
                             CHECK (status IN ('pending', 'active', 'unsubscribed')),
        created_at           TIMESTAMPTZ NOT NULL DEFAULT now(),
        confirm_token_hash   TEXT,                -- only the hash: a leaked table can't confirm anyone
        confirm_expires_at   TIMESTAMPTZ,
        confirmation_sent_at TIMESTAMPTZ,         -- NULL while pending: the sweep must resend
        confirmed_at         TIMESTAMPTZ,
        unsubscribed_at      TIMESTAMPTZ
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_digests_created ON digests (created_at DESC)",
    # Language of the digest. The Arabic copy of a brief is stored too, but history and the weekly
    # analysis read the English rows only
    "ALTER TABLE digests ADD COLUMN IF NOT EXISTS lang TEXT NOT NULL DEFAULT 'en' CHECK (lang IN ('en', 'ar'))",
    # URLs can exceed the btree entry limit (~2.7 KB; Google News links reach 3+ KB), so uniqueness
    # is enforced on the md5 of the URL. The index must exist before the old constraint is dropped
    "CREATE UNIQUE INDEX IF NOT EXISTS articles_url_md5_key ON articles (md5(url))",
    "ALTER TABLE articles DROP CONSTRAINT IF EXISTS articles_url_key",
    "CREATE INDEX IF NOT EXISTS idx_subscribers_token ON subscribers (confirm_token_hash)",
    """
    CREATE TABLE IF NOT EXISTS signup_attempts (
        id         BIGSERIAL PRIMARY KEY,
        ip_hash    TEXT        NOT NULL,
        email_hash TEXT        NOT NULL,
        created_at TIMESTAMPTZ NOT NULL DEFAULT now()
    )
    """,
    "CREATE INDEX IF NOT EXISTS idx_attempts_ip ON signup_attempts (ip_hash, created_at)",
    "CREATE INDEX IF NOT EXISTS idx_attempts_email ON signup_attempts (email_hash, created_at)",
]


def connect(database_url: str) -> psycopg.Connection:
    return psycopg.connect(database_url, autocommit=True, row_factory=dict_row)


def ensure_schema(conn: psycopg.Connection) -> None:
    for stmt in SCHEMA_UPGRADES:
        conn.execute(stmt)


def insert_article(conn: psycopg.Connection, a: dict) -> bool:
    """Insert an article; returns True if it was new (URL not seen before)"""
    row = conn.execute(
        """
        INSERT INTO articles (source, category, url, title, summary, lang, published_at)
        VALUES (%(source)s, %(category)s, %(url)s, %(title)s, %(summary)s, %(lang)s, %(published_at)s)
        ON CONFLICT ((md5(url))) DO NOTHING
        RETURNING id
        """,
        a,
    ).fetchone()
    return row is not None


def fetch_unsent(conn: psycopg.Connection, per_category: int, hours: int = 24) -> list[dict]:
    """Newest unsent articles from the last `hours`, capped per category (headlines mode)"""
    return conn.execute(
        """
        SELECT id, source, category, url, title, summary, lead, published_at FROM (
            SELECT *, row_number() OVER (PARTITION BY category ORDER BY published_at DESC) AS rn
            FROM articles
            WHERE sent_at IS NULL AND published_at > now() - make_interval(hours => %s)
        ) t
        WHERE rn <= %s
        ORDER BY category, published_at DESC
        """,
        (hours, per_category),
    ).fetchall()


def fetch_all_unsent(conn: psycopg.Connection, hours: int = 24) -> list[dict]:
    """Every unsent article in the window; ranking happens in Python (needs source weights)"""
    return conn.execute(
        """
        SELECT id, source, category, url, title, summary, lead, lead_status, published_at
        FROM articles
        WHERE sent_at IS NULL AND published_at > now() - make_interval(hours => %s)
        ORDER BY published_at DESC
        """,
        (hours,),
    ).fetchall()

def fetch_recent_stories(conn: psycopg.Connection, hours: int = 48) -> dict[str, list[dict]]:
    """Stories emailed in the last `hours`, grouped by category, newest digest first (update detection).
    English digests only: the Arabic copy is a rewrite of them and must not count as history"""
    rows = conn.execute(
        """
        SELECT payload FROM digests
        WHERE kind IN ('summary', 'update') AND lang = 'en' AND created_at > now() - make_interval(hours => %s)
        ORDER BY created_at DESC
        """,
        (hours,),
    ).fetchall()
    by_cat: dict[str, list[dict]] = {}
    for row in rows:
        lead = row["payload"].get("lead")
        if lead:   # the top story is stored outside its section
            by_cat.setdefault(lead["category"], []).append(
                {"title": lead["title"], "summary": lead.get("summary")})
        for sec in row["payload"].get("sections", []):
            for st in sec.get("stories", []):
                by_cat.setdefault(sec["category"], []).append(
                    {"title": st["title"], "summary": st.get("summary")})
    return by_cat


def fetch_recent_curiosities(conn: psycopg.Connection, days: int = 60) -> list[dict]:
    """Recent "Did you know?" items (title and Wikipedia topic), newest first, so the model doesn't repeat them"""
    rows = conn.execute(
        """
        SELECT payload->'curiosity'->>'title' AS title, payload->'curiosity'->>'topic' AS topic
        FROM digests
        WHERE kind = 'summary' AND lang = 'en' AND created_at > now() - make_interval(days => %s)
        ORDER BY created_at DESC
        """,
        (days,),
    ).fetchall()
    return [r for r in rows if r["title"]]


def digest_sent_within(conn: psycopg.Connection, kind: str, hours: int, lang: str = "en") -> bool:
    """Was a digest of this kind and language saved in the last `hours`? Stops a re-run from emailing twice"""
    row = conn.execute(
        "SELECT EXISTS (SELECT 1 FROM digests WHERE kind = %s AND lang = %s "
        "AND created_at > now() - make_interval(hours => %s)) AS sent",
        (kind, lang, hours),
    ).fetchone()
    return row["sent"]


def fetch_week_stories(conn: psycopg.Connection, days: int = 7) -> dict[str, list[dict]]:
    """Stories emailed in the last `days`, grouped by category, oldest first so each storyline reads in
    order (the weekly analysis). Headline-only stories are skipped: a bare title gives the analyst nothing.
    English digests only: the analysis is written from the originals, not from their Arabic rewrite"""
    rows = conn.execute(
        """
        SELECT created_at, payload FROM digests
        WHERE kind IN ('summary', 'update') AND lang = 'en' AND created_at > now() - make_interval(days => %s)
        ORDER BY created_at
        """,
        (days,),
    ).fetchall()
    by_cat: dict[str, list[dict]] = {}

    def add(category: str, st: dict, sent_at) -> None:
        if not st.get("summary"):
            return
        by_cat.setdefault(category, []).append({
            "title": st["title"], "summary": st["summary"], "sources": st.get("sources", []),
            "status": st.get("status", "new"), "previous_title": st.get("previous_title"), "sent_at": sent_at})

    for row in rows:
        lead = row["payload"].get("lead")
        if lead:   # the top story is stored outside its section
            add(lead["category"], lead, row["created_at"])
        for sec in row["payload"].get("sections", []):
            for st in sec.get("stories", []):
                add(sec["category"], st, row["created_at"])
    return by_cat


def save_lead(conn: psycopg.Connection, article_id: int, lead: str | None, status: str) -> None:
    conn.execute("UPDATE articles SET lead = %s, lead_status = %s WHERE id = %s", (lead, status, article_id))


def mark_sent(conn: psycopg.Connection, ids: list[int]) -> None:
    if ids:
        conn.execute("UPDATE articles SET sent_at = now() WHERE id = ANY(%s)", (ids,))


def save_digest(conn, kind: str, subject: str, payload: dict, model: str | None,
                input_tokens: int, output_tokens: int, fallback_categories: list[str], lang: str = "en") -> int:
    return conn.execute(
        """
        INSERT INTO digests (kind, subject, payload, model, input_tokens, output_tokens, fallback_categories, lang)
        VALUES (%s, %s, %s::jsonb, %s, %s, %s, %s, %s) RETURNING id
        """,
        (kind, subject, json.dumps(payload, default=str), model, input_tokens, output_tokens, fallback_categories,
         lang),
    ).fetchone()["id"]


def start_run(conn: psycopg.Connection, kind: str) -> int:
    return conn.execute("INSERT INTO runs (kind) VALUES (%s) RETURNING id", (kind,)).fetchone()["id"]


def finish_run(conn: psycopg.Connection, run_id: int, new: int, sent: int, errors: list[str]) -> None:
    conn.execute(
        "UPDATE runs SET finished_at = now(), new_articles = %s, sent_articles = %s, errors = %s WHERE id = %s",
        (new, sent, "\n".join(errors) or None, run_id),
    )

def upsert_pending_subscriber(conn: psycopg.Connection, email: str, brief_lang: str,
                              token_hash: str, ttl_hours: int = 48) -> int | None:
    """New, pending or unsubscribed address: (re)start verification and return the id.
    Already active: change nothing and return None. Safe to retry: one row per email"""
    row = conn.execute(
        """
        INSERT INTO subscribers (email, brief_lang, confirm_token_hash, confirm_expires_at)
        VALUES (%s, %s, %s, now() + make_interval(hours => %s))
        ON CONFLICT (email) DO UPDATE SET
            brief_lang = EXCLUDED.brief_lang,
            status = 'pending',
            created_at = now(),
            confirm_token_hash = EXCLUDED.confirm_token_hash,
            confirm_expires_at = EXCLUDED.confirm_expires_at,
            confirmation_sent_at = NULL,
            confirmed_at = NULL,
            unsubscribed_at = NULL
        WHERE subscribers.status <> 'active'
        RETURNING id
        """,
        (email, brief_lang, token_hash, ttl_hours),
    ).fetchone()
    return row["id"] if row else None

def unsubscribe(conn: psycopg.Connection, subscriber_id: int) -> bool:
    """Repeating it is fine. False only if the subscriber doesn't exist"""
    row = conn.execute(
        """
        UPDATE subscribers
        SET status = 'unsubscribed', unsubscribed_at = COALESCE(unsubscribed_at, now()),
            confirm_token_hash = NULL, confirm_expires_at = NULL
        WHERE id = %s
        RETURNING id
        """,
        (subscriber_id,),
    ).fetchone()
    return row is not None

def mark_confirmation_sent(conn: psycopg.Connection, subscriber_id: int, token_hash: str) -> None:
    """Matches the hash too: a slow, older send must not mark a newer token as sent"""
    conn.execute(
        "UPDATE subscribers SET confirmation_sent_at = now() WHERE id = %s AND confirm_token_hash = %s",
        (subscriber_id, token_hash),
    )

def confirm_subscriber(conn: psycopg.Connection, token_hash: str) -> bool:
    """One UPDATE does check and change together, so a token works only once"""
    row = conn.execute(
        """
        UPDATE subscribers
        SET status = 'active', confirmed_at = now(), confirm_token_hash = NULL, confirm_expires_at = NULL
        WHERE confirm_token_hash = %s AND status = 'pending' AND confirm_expires_at > now()
        RETURNING id
        """,
        (token_hash,),
    ).fetchone()
    return row is not None

def fetch_unsent_confirmations(conn: psycopg.Connection, min_age_minutes: int = 5,
                               max_age_hours: int = 24) -> list[dict]:
    """Pending signups whose email never went out. The lower age skips sends still in progress;
    the upper one stops retrying an address that always fails"""
    return conn.execute(
        """
        SELECT id, email, brief_lang FROM subscribers
        WHERE status = 'pending' AND confirmation_sent_at IS NULL
          AND created_at < now() - make_interval(mins => %s)
          AND created_at > now() - make_interval(hours => %s)
        ORDER BY created_at
        """,
        (min_age_minutes, max_age_hours),
    ).fetchall()

def set_confirm_token(conn: psycopg.Connection, subscriber_id: int, token_hash: str,
                      ttl_hours: int = 48) -> None:
    """For resends: the raw token isn't stored, so a resend needs a new one"""
    conn.execute(
        """
        UPDATE subscribers
        SET confirm_token_hash = %s, confirm_expires_at = now() + make_interval(hours => %s)
        WHERE id = %s AND status = 'pending'
        """,
        (token_hash, ttl_hours, subscriber_id),
    )

def delete_stale_pending(conn: psycopg.Connection, days: int = 7) -> int:
    return conn.execute(
        "DELETE FROM subscribers WHERE status = 'pending' AND created_at < now() - make_interval(days => %s)",
        (days,),
    ).rowcount

def record_attempt(conn: psycopg.Connection, ip_hash: str, email_hash: str) -> dict:
    """Records the attempt, THEN counts (itself included). Counting first would let simultaneous
    requests all see room under the limit. Rejected attempts count too"""
    conn.execute("INSERT INTO signup_attempts (ip_hash, email_hash) VALUES (%s, %s)", (ip_hash, email_hash))
    return conn.execute(
        """
        SELECT
            count(*) FILTER (WHERE ip_hash = %(ip)s AND created_at > now() - interval '1 hour') AS ip_hour,
            count(*) FILTER (WHERE email_hash = %(email)s AND created_at > now() - interval '1 hour') AS email_hour,
            count(*) FILTER (WHERE email_hash = %(email)s) AS email_day
        FROM signup_attempts
        WHERE created_at > now() - interval '1 day' AND (ip_hash = %(ip)s OR email_hash = %(email)s)
        """,
        {"ip": ip_hash, "email": email_hash},
    ).fetchone()

def delete_old_attempts(conn: psycopg.Connection, days: int = 2) -> int:
    return conn.execute(
        "DELETE FROM signup_attempts WHERE created_at < now() - make_interval(days => %s)", (days,),
    ).rowcount

def find_subscriber_id(conn: psycopg.Connection, email: str) -> int | None:
    row = conn.execute("SELECT id FROM subscribers WHERE email = %s", (email,)).fetchone()
    return row["id"] if row else None

def fetch_active_subscribers(conn: psycopg.Connection, brief_lang: str) -> list[dict]:
    """Who receives the digest in that language: confirmed and not unsubscribed"""
    return conn.execute(
        "SELECT id, email FROM subscribers WHERE status = 'active' AND brief_lang = %s ORDER BY id",
        (brief_lang,),
    ).fetchall()
