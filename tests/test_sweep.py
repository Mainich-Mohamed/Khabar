from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest

from app import main, signup, signup_sweep
from app.signup_emails import confirmation_email

URL = "https://api.test"


class FakeMailer:
    def __init__(self, fail_for=()):
        self.sent, self.fail_for = [], set(fail_for)

    def send_one(self, to, subject, html, text):
        if to in self.fail_for:
            raise OSError("smtp down")
        self.sent.append({"to": to, "subject": subject, "text": text})


class FakeDB:
    def __init__(self, rows):
        self.rows, self.tokens, self.marked, self.fetch_args = rows, {}, [], None

    def fetch_unsent_confirmations(self, conn, min_age_minutes, max_age_hours):
        self.fetch_args = (min_age_minutes, max_age_hours)
        return self.rows

    def set_confirm_token(self, conn, sid, token_hash):
        self.tokens[sid] = token_hash

    def mark_confirmation_sent(self, conn, sid, token_hash):
        self.marked.append((sid, token_hash))

    def delete_stale_pending(self, conn, days):
        return 3

    def delete_old_attempts(self, conn, days):
        return 40


@pytest.fixture
def fake_db(monkeypatch):
    def install(rows):
        fake = FakeDB(rows)
        for name in ["fetch_unsent_confirmations", "set_confirm_token", "mark_confirmation_sent",
                     "delete_stale_pending", "delete_old_attempts"]:
            monkeypatch.setattr(signup_sweep.db, name, getattr(fake, name))
        return fake
    return install


def link_params(text):
    link = next(w for w in text.split() if w.startswith(f"{URL}/confirm?"))
    return parse_qs(urlparse(link).query)


def test_resend_uses_a_new_token_and_marks_that_token(fake_db):
    db = fake_db([{"id": 1, "email": "a@x.com", "brief_lang": "en"}])
    mailer = FakeMailer()
    r = signup_sweep.run_sweep(None, mailer, URL)

    assert (r.resent, r.failed) == (1, 0)
    token = link_params(mailer.sent[0]["text"])["token"][0]
    assert db.tokens[1] == signup.hash_token(token)
    assert db.marked == [(1, signup.hash_token(token))]


def test_one_failure_does_not_stop_the_others(fake_db):
    db = fake_db([{"id": 1, "email": "bad@x.com", "brief_lang": "en"},
                  {"id": 2, "email": "good@x.com", "brief_lang": "en"}])
    mailer = FakeMailer(fail_for={"bad@x.com"})
    r = signup_sweep.run_sweep(None, mailer, URL)

    assert (r.resent, r.failed) == (1, 1)
    assert [m["to"] for m in mailer.sent] == ["good@x.com"]
    assert [sid for sid, _ in db.marked] == [2]


def test_arabic_signup_gets_the_arabic_email(fake_db):
    fake_db([{"id": 5, "email": "a@x.com", "brief_lang": "ar"}])
    mailer = FakeMailer()
    signup_sweep.run_sweep(None, mailer, URL)

    assert mailer.sent[0]["subject"] == confirmation_email("ar", URL).subject
    assert link_params(mailer.sent[0]["text"])["lang"] == ["ar"]


def test_asks_only_for_recent_unsent_signups_and_cleans_up(fake_db):
    db = fake_db([])
    r = signup_sweep.run_sweep(None, FakeMailer(), URL)

    assert db.fetch_args == (5, 24)
    assert (r.resent, r.deleted_pending, r.deleted_attempts) == (0, 3, 40)


def test_cmd_sweep_refuses_to_run_without_public_api_url(monkeypatch, capsys):
    monkeypatch.delenv("PUBLIC_API_URL", raising=False)
    assert main.cmd_sweep(None) == 1
    assert "PUBLIC_API_URL" in capsys.readouterr().out


@pytest.mark.parametrize("failed, code", [(0, 0), (1, 1)])
def test_cmd_sweep_fails_the_run_when_a_send_failed(monkeypatch, failed, code):
    monkeypatch.setenv("PUBLIC_API_URL", URL + "/")
    seen = {}

    def fake_run(conn, mailer, public_api_url):
        seen["url"] = public_api_url
        return signup_sweep.SweepResult(resent=2, failed=failed)

    class Conn:
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(main, "run_sweep", fake_run)
    monkeypatch.setattr(main.db, "connect", lambda url: Conn())
    monkeypatch.setattr(main.db, "ensure_schema", lambda conn: None)
    s = SimpleNamespace(smtp_host="h", smtp_port=587, smtp_user="u", smtp_password="p", database_url="db")

    assert main.cmd_sweep(s) == code
    assert seen["url"] == URL


def test_sweep_mailer_uses_gmail_api_only_when_a_refresh_token_is_set(monkeypatch):
    s = SimpleNamespace(smtp_host="h", smtp_port=587, smtp_user="u@x.com", smtp_password="p")
    monkeypatch.delenv("GMAIL_REFRESH_TOKEN", raising=False)
    assert type(main._sweep_mailer(s)) is main.Mailer

    monkeypatch.setenv("GMAIL_CLIENT_ID", "id")
    monkeypatch.setenv("GMAIL_CLIENT_SECRET", "secret")
    monkeypatch.setenv("GMAIL_REFRESH_TOKEN", "token")
    assert isinstance(main._sweep_mailer(s), main.GmailApiMailer)
