"""Signup rules with no database or web code, so each one can be tested on its own"""
import hashlib
import hmac
import re
import secrets

MAX_EMAIL_LENGTH = 254
# Deliberately simple and ASCII only: the confirmation email is the real proof an address works
_LOCAL = r"[a-z0-9!#$%&'*+/=?^_`{|}~-]+(?:\.[a-z0-9!#$%&'*+/=?^_`{|}~-]+)*"
_LABEL = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
_EMAIL = re.compile(rf"{_LOCAL}@(?:{_LABEL}\.)+[a-z][a-z0-9-]*[a-z0-9]")
_UNSUBSCRIBE = re.compile(r"([1-9][0-9]{0,17})\.([0-9a-f]{64})")

IP_PER_HOUR = 5
EMAIL_PER_HOUR = 3
EMAIL_PER_DAY = 5
MIN_FILL_MS = 3000


def normalize_email(raw: str) -> str | None:
    """Trimmed and lowercased, or None if it isn't a usable address"""
    email = raw.strip()
    # ASCII is checked before lower(): some non-ASCII letters lowercase INTO ASCII (the Kelvin sign becomes k)
    if not email.isascii() or len(email) > MAX_EMAIL_LENGTH:
        return None
    email = email.lower()
    if not _EMAIL.fullmatch(email) or len(email.split("@")[0]) > 64:
        return None
    return email


def new_confirm_token() -> str:
    return secrets.token_urlsafe(32)


def hash_token(token: str) -> str:
    """Plain SHA-256 is enough: the token is long and random, so it can't be guessed from its hash"""
    return hashlib.sha256(token.encode()).hexdigest()


def _sign(purpose: str, value: str, secret: str) -> str:
    """The purpose prefix keeps a signature made for one use from working for another"""
    if not secret:
        raise ValueError("HMAC secret is empty")
    return hmac.new(secret.encode(), f"{purpose}:{value}".encode(), hashlib.sha256).hexdigest()


def private_hash(value: str, secret: str) -> str:
    """For IPs and emails. Keyed, because a plain hash of an IP is easy to reverse by trying them all"""
    return _sign("private", value, secret)


def unsubscribe_token(subscriber_id: int, secret: str) -> str:
    return f"{subscriber_id}.{_sign('unsubscribe', str(subscriber_id), secret)}"


def verify_unsubscribe_token(token: str, secret: str) -> int | None:
    """The subscriber id if the signature is genuine, else None"""
    match = _UNSUBSCRIBE.fullmatch(token)
    if not match:
        return None
    subscriber_id, signature = match.groups()
    # compare_digest takes the same time wherever the strings differ, so timing leaks nothing
    if not hmac.compare_digest(signature, _sign("unsubscribe", subscriber_id, secret)):
        return None
    return int(subscriber_id)


def is_rate_limited(counts: dict) -> bool:
    """`counts` comes from db.record_attempt and includes this attempt, hence > and not >="""
    return (counts["ip_hour"] > IP_PER_HOUR
            or counts["email_hour"] > EMAIL_PER_HOUR
            or counts["email_day"] > EMAIL_PER_DAY)


def is_bot(honeypot: str, elapsed_ms: int | None) -> bool:
    """A filled hidden field, or a form sent faster than a person would (or with no timing at all)"""
    return bool(honeypot) or elapsed_ms is None or elapsed_ms < MIN_FILL_MS