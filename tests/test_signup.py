import pytest

from app import signup

SECRET = "test-secret"


def test_email_is_trimmed_and_lowercased():
    assert signup.normalize_email("  Jane.Doe+news@Example.COM ") == "jane.doe+news@example.com"


@pytest.mark.parametrize("raw", [
    "", "plain", "a@b", "@example.com", "a@", "a@@example.com", "a b@example.com",
    ".a@example.com", "a.@example.com", "a..b@example.com", "a@-example.com", "a@example..com",
    "a@example.com\nBcc: x@example.com", "a@example.com,b@example.com",
    "\u212a@example.com", "x" * 65 + "@example.com", "a@" + "b." * 130 + "com",
])
def test_invalid_emails_are_refused(raw):
    assert signup.normalize_email(raw) is None


def test_confirm_tokens_are_unique_and_hash_is_stable():
    token = signup.new_confirm_token()
    assert token != signup.new_confirm_token()
    assert signup.hash_token(token) == signup.hash_token(token) != token


def test_unsubscribe_token_round_trip():
    token = signup.unsubscribe_token(42, SECRET)
    assert signup.verify_unsubscribe_token(token, SECRET) == 42


def test_tampered_unsubscribe_tokens_are_refused():
    token = signup.unsubscribe_token(42, SECRET)
    signature = token.split(".")[1]
    for bad in [f"43.{signature}", token[:-1], token + "0", "42.", "42", "", "²." + signature, "42." + "é" * 64]:
        assert signup.verify_unsubscribe_token(bad, SECRET) is None
    assert signup.verify_unsubscribe_token(token, "other-secret") is None


def test_private_hash_depends_on_the_secret():
    assert signup.private_hash("1.2.3.4", SECRET) != signup.private_hash("1.2.3.4", "other-secret")


def test_empty_secret_is_an_error():
    with pytest.raises(ValueError):
        signup.private_hash("1.2.3.4", "")


@pytest.mark.parametrize("key, limit", [("ip_hour", 5), ("email_hour", 3), ("email_day", 5)])
def test_rate_limit_blocks_only_above_the_limit(key, limit):
    counts = {"ip_hour": 1, "email_hour": 1, "email_day": 1}
    assert signup.is_rate_limited({**counts, key: limit}) is False
    assert signup.is_rate_limited({**counts, key: limit + 1}) is True


@pytest.mark.parametrize("honeypot, elapsed_ms, expected", [
    ("", 5000, False), ("", 3000, False), ("", 2999, True), ("", None, True), ("http://spam", 5000, True),
])
def test_bot_check(honeypot, elapsed_ms, expected):
    assert signup.is_bot(honeypot, elapsed_ms) is expected