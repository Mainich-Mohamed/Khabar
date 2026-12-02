"""The signup's background job: resend confirmation emails that never went out, delete expired rows"""
import logging
from dataclasses import dataclass
from urllib.parse import urlencode

from app import db, signup
from app.signup_emails import confirmation_email

log = logging.getLogger(__name__)


@dataclass
class SweepResult:
    resent: int = 0
    failed: int = 0
    deleted_pending: int = 0
    deleted_attempts: int = 0


def run_sweep(conn, mailer, public_api_url: str) -> SweepResult:
    r = SweepResult()
    for row in db.fetch_unsent_confirmations(conn, min_age_minutes=5, max_age_hours=24):
        token = signup.new_confirm_token()
        token_hash = signup.hash_token(token)
        try:
            db.set_confirm_token(conn, row["id"], token_hash)
            url = f"{public_api_url}/confirm?{urlencode({'token': token, 'lang': row['brief_lang']})}"
            mail = confirmation_email(row["brief_lang"], url)
            mailer.send_one(row["email"], mail.subject, mail.html, mail.text)
            db.mark_confirmation_sent(conn, row["id"], token_hash)
            r.resent += 1
        except Exception as exc:  # noqa: BLE001
            # Type only: SMTP errors can contain the address. The row is retried next run
            r.failed += 1
            log.warning("Confirmation resend failed: %s", type(exc).__name__)
    r.deleted_pending = db.delete_stale_pending(conn, days=7)
    r.deleted_attempts = db.delete_old_attempts(conn, days=2)
    return r
