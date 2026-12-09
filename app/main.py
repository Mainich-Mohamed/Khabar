"""news-digest CLI

  check-feeds     test every feed in sources.yaml (no DB, no email)
  send-test       send a test email to EMAIL_TO
  ingest          fetch feeds and store new articles
  preview         build the AI digest into preview.html (calls the LLM, sends nothing, marks nothing)
  preview-update  build the afternoon update into preview-update.html (calls the LLM, sends nothing)
  run             ingest + summarize + email the digest (what the scheduler calls)
  update          the short afternoon update (what the 16:00 trigger calls)
  weekly          the Sunday expert analysis of the week (what the Sunday 20:30 trigger calls)
  preview-weekly  build the weekly analysis into preview-weekly.html (calls the LLM, sends nothing)
  run-headlines   Step 1 behaviour: email raw headlines, no LLM
  scheduler       stay running and send the digest at DIGEST_HOURS
  llm-test        one tiny Gemini request: is the key/model right?
  sweep           resend missed signup confirmations, delete expired signups (run hourly)
"""
import argparse
import logging
import os
import sys

from app import db
from app.config import get_settings, load_sources
from app.digest import build_headlines
from app.emailer import make_mailer
from app.ingest import fetch_feed, ingest_all, make_client
from app.llm import LLMError, make_summarizer
from app.pipeline import make_emailer, run_digest, run_update, run_weekly
from app.signup_sweep import run_sweep

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)          # one line per request is too noisy
logging.getLogger("trafilatura").setLevel(logging.ERROR)
log = logging.getLogger("news-digest")


def cmd_check_feeds(s) -> int:
    cfg = load_sources(s.sources_path)
    failed = 0
    with make_client() as client:
        for src in cfg.sources:
            try:
                n = len(fetch_feed(client, src))
                failed += n == 0
                print(f"{'OK   ' if n else 'EMPTY'} {src.name:<24} {n:>3} items   [{src.category}]")
            except Exception as exc:  # noqa: BLE001
                failed += 1
                print(f"FAIL  {src.name:<24} {type(exc).__name__}: {exc}")
    print(f"\n{len(cfg.sources) - failed}/{len(cfg.sources)} feeds working")
    return 1 if failed else 0


def cmd_send_test(s) -> int:
    make_emailer(s).send(
        "✅ news-digest is connected",
        "<p>Email delivery works.</p>",
        "Email delivery works.",
    )
    print("Sent. Check your inbox (and spam folder the first time).")
    return 0


def cmd_ingest(s) -> int:
    cfg = load_sources(s.sources_path)
    with db.connect(s.database_url) as conn:
        db.ensure_schema(conn)
        new, errors = ingest_all(conn, cfg.sources, db.insert_article)
    log.info("Ingest done: %d new articles, %d failed feeds", new, len(errors))
    return 0


def cmd_preview(s) -> int:
    r = run_digest(s, send=False)
    with open("preview.html", "w", encoding="utf-8") as f:
        f.write(r.digest.html)
    print(f"\nSubject: {r.digest.subject}")
    print(f"Wrote preview.html — {r.considered} articles considered, "
          f"{r.usage.input_tokens} in / {r.usage.output_tokens} out tokens. Nothing sent or marked.")
    _write_arabic_preview(r, "preview-ar.html")
    return 0


def _write_arabic_preview(r, path: str) -> None:
    if r.arabic is None:
        print("No Arabic copy was built (see the log: the rewrite may have failed).")
        return
    with open(path, "w", encoding="utf-8") as f:
        f.write(r.arabic.html)
    print(f"Subject (ar): {r.arabic.subject}\nWrote {path}.")


def cmd_run(s) -> int:
    r = run_digest(s, send=True)
    print(f"Sent: {r.digest.subject}")
    if r.arabic:
        print(f"Sent (ar): {r.arabic.subject}")
    return 0


def cmd_update(s) -> int:
    r = run_update(s, send=True)
    print(f"Sent: {r.digest.subject}" if r.digest else "No update sent: not enough news.")
    if r.arabic:
        print(f"Sent (ar): {r.arabic.subject}")
    return 0


def cmd_preview_update(s) -> int:
    r = run_update(s, send=False)
    if r.digest is None:
        print("Not enough news for an update right now: nothing written.")
        return 0
    with open("preview-update.html", "w", encoding="utf-8") as f:
        f.write(r.digest.html)
    print(f"\nSubject: {r.digest.subject}")
    print(f"Wrote preview-update.html — {r.considered} articles considered, "
          f"{r.usage.input_tokens} in / {r.usage.output_tokens} out tokens. Nothing sent or marked.")
    _write_arabic_preview(r, "preview-update-ar.html")
    return 0


def cmd_weekly(s) -> int:
    r = run_weekly(s, send=True)
    print(f"Sent: {r.digest.subject}" if r.digest else "No weekly analysis sent: one went out in the last hours.")
    return 0


def cmd_preview_weekly(s) -> int:
    r = run_weekly(s, send=False)
    with open("preview-weekly.html", "w", encoding="utf-8") as f:
        f.write(r.digest.html)
    print(f"\nSubject: {r.digest.subject}")
    print(f"Wrote preview-weekly.html — {r.considered} stories considered, "
          f"{r.usage.input_tokens} in / {r.usage.output_tokens} out tokens. Nothing sent.")
    return 0


def cmd_run_headlines(s) -> int:
    cfg = load_sources(s.sources_path)
    emailer = make_emailer(s)
    with db.connect(s.database_url) as conn:
        db.ensure_schema(conn)
        run_id = db.start_run(conn, "headlines")
        new, errors = ingest_all(conn, cfg.sources, db.insert_article)
        rows = db.fetch_unsent(conn, s.max_per_category)
        d = build_headlines(rows, cfg.categories, s.timezone)
        emailer.send(d.subject, d.html, d.text)
        db.mark_sent(conn, [r["id"] for r in rows])
        db.finish_run(conn, run_id, new, len(rows), errors)
    print(f"Sent: {d.subject}")
    return 0


def cmd_llm_test(s) -> int:
    from datetime import datetime, timezone
    article = {"id": 0, "source": "Test Wire", "url": "https://example.com/test",
               "title": "City council approves new public library",
               "summary": "The council voted 7-2 on Monday to fund a new central library, due to open in 2028.",
               "lead": None, "published_at": datetime.now(timezone.utc)}
    try:
        z = make_summarizer(s)
        stories, usage = z.summarize("Test", [article])
    except LLMError as exc:
        print(f"FAILED   {s.gemini_model}: {exc}")
        return 1
    print(f"OK       {z.label}  ({usage.input_tokens} in / {usage.output_tokens} out tokens)")
    print(f"         {stories[0].title}")
    return 0


def cmd_sweep(s) -> int:
    # Required here, no localhost default: a wrong value would email links that lead nowhere
    public_api_url = (os.environ.get("PUBLIC_API_URL") or "").strip().rstrip("/")
    if not public_api_url:
        print("PUBLIC_API_URL is not set: confirmation links would lead nowhere. Nothing done.")
        return 1
    mailer = make_mailer(s)
    with db.connect(s.database_url) as conn:
        db.ensure_schema(conn)
        r = run_sweep(conn, mailer, public_api_url)
    print(f"Resent {r.resent} confirmation(s), {r.failed} failed. "
          f"Deleted {r.deleted_pending} expired signup(s) and {r.deleted_attempts} old attempt(s).")
    return 1 if r.failed else 0


def main() -> int:
    commands = {
        "check-feeds": cmd_check_feeds,
        "send-test": cmd_send_test,
        "ingest": cmd_ingest,
        "preview": cmd_preview,
        "run": cmd_run,
        "update": cmd_update,
        "preview-update": cmd_preview_update,
        "weekly": cmd_weekly,
        "preview-weekly": cmd_preview_weekly,
        "run-headlines": cmd_run_headlines,
        "llm-test": cmd_llm_test,
        "sweep": cmd_sweep,
    }
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=[*commands, "scheduler"])
    args = parser.parse_args()

    if args.command == "scheduler":
        from app.scheduler import start
        start()
        return 0
    return commands[args.command](get_settings())


if __name__ == "__main__":
    sys.exit(main())