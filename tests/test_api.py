from contextlib import nullcontext
from html import escape
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest
from fastapi.testclient import TestClient

from app import api, signup
from app.config import ApiSettings

SECRET = "s" * 32
API = ApiSettings(hmac_secret=SECRET, public_api_url="https://api.test", site_origin="https://site.test")
OK_COUNTS = {"ip_hour": 1, "email_hour": 1, "email_day": 1}


class FakeMailer:
    def __init__(self):
        self.sent, self.fail = [], False

    def send_one(self, to, subject, html, text):
        if self.fail:
            raise OSError("smtp down")
        self.sent.append({"to": to, "subject": subject, "html": html, "text": text})


class FakeDB:
    def __init__(self):
        self.counts, self.upsert_result, self.active_id, self.confirm_result = OK_COUNTS, 7, 7, True
        self.upserts, self.marked, self.confirmed, self.unsubscribed = [], [], [], []
        self.crash = False

    def record_attempt(self, conn, ip_hash, email_hash):
        if self.crash:
            raise RuntimeError("db down")
        return self.counts

    def upsert_pending_subscriber(self, conn, email, lang, token_hash):
        self.upserts.append((email, lang, token_hash))
        return self.upsert_result

    def find_subscriber_id(self, conn, email):
        return self.active_id

    def mark_confirmation_sent(self, conn, sid, token_hash):
        self.marked.append((sid, token_hash))

    def confirm_subscriber(self, conn, token_hash):
        self.confirmed.append(token_hash)
        return self.confirm_result

    def unsubscribe(self, conn, sid):
        self.unsubscribed.append(sid)
        return True


@pytest.fixture
def fake_db(monkeypatch):
    fake = FakeDB()
    for name in ["record_attempt", "upsert_pending_subscriber", "find_subscriber_id",
                 "mark_confirmation_sent", "confirm_subscriber", "unsubscribe"]:
        monkeypatch.setattr(api.db, name, getattr(fake, name))
    return fake


@pytest.fixture
def mailer():
    return FakeMailer()


@pytest.fixture
def client(settings, fake_db, mailer):
    return TestClient(api.create_app(settings, API, mailer=mailer, connect=lambda url: nullcontext()))


def post(client, email="  Jane@Example.com ", lang="en", hp=""):
    return client.post("/signup", json={"email": email, "brief_lang": lang, "hp": hp},
                       headers={"Origin": "https://site.test"})


# --------------------------------------------------------------------------- signup
def test_new_signup_sends_the_confirmation(client, fake_db, mailer):
    r = post(client)
    assert r.status_code == 200 and r.json() == {"status": "sent"}
    [mail] = mailer.sent
    assert mail["to"] == "jane@example.com"
    url = next(w for w in mail["text"].split() if w.startswith("https://api.test/confirm?"))
    token = parse_qs(urlparse(url).query)["token"][0]
    [(email, lang, token_hash)] = fake_db.upserts
    assert (email, lang) == ("jane@example.com", "en") and token_hash == signup.hash_token(token)
    assert fake_db.marked == [(7, token_hash)]


def test_active_subscriber_gets_already_subscribed_and_the_same_answer(client, fake_db, mailer):
    fake_db.upsert_result = None
    r = post(client, lang="ar")
    assert r.status_code == 200 and r.json() == {"status": "sent"}
    [mail] = mailer.sent
    assert "/unsubscribe?t=7." in mail["text"] and "/confirm" not in mail["text"]
    assert fake_db.marked == []


@pytest.mark.parametrize("email, lang", [("not-an-email", "en"), ("a@b.com", "fr")])
def test_invalid_input_is_refused_before_anything_is_stored(client, fake_db, mailer, email, lang):
    r = post(client, email=email, lang=lang)
    assert r.status_code == 400 and r.json() == {"error": "invalid"}
    assert fake_db.upserts == [] and mailer.sent == []


def test_honeypot_is_refused_visibly(client, fake_db, mailer):
    r = post(client, hp="https://spam.test")
    assert r.status_code == 400 and r.json() == {"error": "verification_failed"}
    assert fake_db.upserts == [] and mailer.sent == []


@pytest.mark.parametrize("counts, wait, seconds", [
    ({**OK_COUNTS, "ip_hour": 6}, "hour", "3600"),
    ({**OK_COUNTS, "email_day": 6}, "day", "86400"),
])
def test_rate_limit_says_how_long_to_wait(client, fake_db, mailer, counts, wait, seconds):
    fake_db.counts = counts
    r = post(client)
    assert r.status_code == 429 and r.json() == {"error": "rate_limited", "wait": wait}
    assert r.headers["retry-after"] == seconds
    assert mailer.sent == []


def test_failed_email_is_reported_and_not_marked_sent(client, fake_db, mailer):
    mailer.fail = True
    r = post(client)
    assert r.status_code == 202 and r.json() == {"status": "saved_not_sent"}
    assert len(fake_db.upserts) == 1 and fake_db.marked == []


def test_database_failure_is_a_server_error_the_browser_can_read(client, fake_db):
    fake_db.crash = True
    r = post(client)
    assert r.status_code == 500 and r.json() == {"error": "server"}
    assert r.headers["access-control-allow-origin"] == "https://site.test"


@pytest.mark.parametrize("origin, allowed", [("https://site.test", True), ("https://evil.test", False)])
def test_preflight(client, origin, allowed):
    r = client.options("/signup", headers={"Origin": origin, "Access-Control-Request-Method": "POST",
                                           "Access-Control-Request-Headers": "content-type"})
    assert (r.headers.get("access-control-allow-origin") == origin) is allowed


# --------------------------------------------------------------------------- confirm
def test_confirm_link_shows_a_button_and_changes_nothing(client, fake_db):
    r = client.get("/confirm", params={"token": "abc", "lang": "ar"})
    assert r.status_code == 200 and 'dir="rtl"' in r.text and 'value="abc"' in r.text
    assert r.headers["referrer-policy"] == "no-referrer"
    assert fake_db.confirmed == []


def test_confirm_button_confirms(client, fake_db):
    r = client.post("/confirm", data={"token": "abc", "lang": "en"})
    assert r.status_code == 200 and escape(api.PAGES["en"]["confirmed_title"]) in r.text
    assert fake_db.confirmed == [signup.hash_token("abc")]


def test_used_or_expired_token_explains_what_to_do(client, fake_db):
    fake_db.confirm_result = False
    r = client.post("/confirm", data={"token": "abc", "lang": "en"})
    assert r.status_code == 400 and "sign up again" in r.text


def test_page_escapes_the_token(client):
    r = client.get("/confirm", params={"token": '"><script>x</script>'})
    assert "<script>x" not in r.text


# --------------------------------------------------------------------------- unsubscribe
def test_unsubscribe_needs_the_button(client, fake_db):
    token = signup.unsubscribe_token(42, SECRET)
    assert client.get("/unsubscribe", params={"t": token}).status_code == 200
    assert fake_db.unsubscribed == []
    r = client.post("/unsubscribe", data={"t": token, "lang": "en"})
    assert r.status_code == 200 and escape(api.PAGES["en"]["unsubscribed_title"]) in r.text
    assert fake_db.unsubscribed == [42]


def test_one_click_unsubscribe_reads_the_token_from_the_url(client, fake_db):
    token = signup.unsubscribe_token(42, SECRET)
    r = client.post("/unsubscribe", params={"t": token, "lang": "en"},
                    data={"List-Unsubscribe": "One-Click"})
    assert r.status_code == 200
    assert fake_db.unsubscribed == [42]


def test_tampered_unsubscribe_link_is_refused(client, fake_db):
    token = signup.unsubscribe_token(42, "another-secret-another-secret-xx")
    assert client.get("/unsubscribe", params={"t": token}).status_code == 400
    assert client.post("/unsubscribe", data={"t": token}).status_code == 400
    assert fake_db.unsubscribed == []


def test_signup_mailer_uses_gmail_api_only_when_a_refresh_token_is_set():
    s = SimpleNamespace(smtp_host="h", smtp_port=587, smtp_user="me@gmail.com", smtp_password="p")
    assert type(api._signup_mailer(s, API)) is api.Mailer
    with_gmail = ApiSettings(SECRET, "https://api.test", "https://site.test", "cid", "csecret", "rtoken")
    assert type(api._signup_mailer(s, with_gmail)) is api.GmailApiMailer


def test_pages_show_the_nuqta_mark(client):
    res = client.get("/confirm?token=abc")
    assert api.NUQTA_MARK in res.text


def test_client_ip_is_cloudflares_header_not_the_fakeable_forwarded_chain(client, fake_db, monkeypatch):
    seen = []
    monkeypatch.setattr(api.db, "record_attempt",
                        lambda conn, ip_hash, email_hash: seen.append(ip_hash) or OK_COUNTS)
    headers = {"X-Forwarded-For": "203.0.113.77, 198.51.100.9, 10.0.0.1",
               "CF-Connecting-IP": "198.51.100.9"}
    client.post("/signup", json={"email": "a@x.com", "brief_lang": "en", "hp": ""}, headers=headers)
    assert seen == [signup.private_hash("198.51.100.9", SECRET)]


def test_client_ip_falls_back_to_the_connection_without_the_header():
    from starlette.requests import Request
    req = Request({"type": "http", "headers": [], "client": ("10.0.0.5", 1234)})
    assert api.client_ip(req) == "10.0.0.5"
