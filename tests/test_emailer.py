import base64
import json
import smtplib
from types import SimpleNamespace
from email import message_from_bytes

import httpx
import pytest

from app import emailer
from app.emailer import Emailer, GmailApiMailer


class FakeSMTP:
    instances: list["FakeSMTP"] = []
    fail_times = 0
    auth_error = False

    def __init__(self, host, port, timeout):
        self.host, self.port, self.sent, self.tls, self.login_args = host, port, [], False, None
        self.timeout = timeout
        FakeSMTP.instances.append(self)

    def __enter__(self):
        if FakeSMTP.fail_times:
            FakeSMTP.fail_times -= 1
            raise OSError("connection refused")
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self):
        self.tls = True

    def login(self, user, password):
        if FakeSMTP.auth_error:
            raise smtplib.SMTPAuthenticationError(535, b"bad credentials")
        self.login_args = (user, password)

    def send_message(self, msg, to_addrs=None):
        self.sent.append(msg)
        self.to_addrs = to_addrs


@pytest.fixture(autouse=True)
def fake_smtp(monkeypatch):
    FakeSMTP.instances, FakeSMTP.fail_times, FakeSMTP.auth_error = [], 0, False
    monkeypatch.setattr(emailer.smtplib, "SMTP", FakeSMTP)
    return FakeSMTP


def make() -> Emailer:
    return Emailer("smtp.test", 587, "me@test", "pw", ["a@test", "b@test"])


@pytest.mark.parametrize("user, password, to, missing", [
    ("", "pw", ["a"], "SMTP_USER"),
    ("u", "", ["a"], "SMTP_PASSWORD"),
    ("u", "pw", [], "EMAIL_TO"),
])
def test_missing_settings(user, password, to, missing):
    with pytest.raises(RuntimeError, match=missing):
        Emailer("h", 587, user, password, to)


def test_send_builds_multipart_message():
    make().send("Subject ✓", "<p>Hi</p>", "Hi")
    [smtp] = FakeSMTP.instances
    assert smtp.tls and smtp.login_args == ("me@test", "pw")
    [msg] = smtp.sent
    assert msg["Subject"] == "Subject ✓"
    assert msg["To"] == "me@test"                       # recipients are never in the headers
    assert smtp.to_addrs == ["a@test", "b@test"]
    assert "a@test" not in msg.as_string()
    assert "me@test" in msg["From"]
    assert msg["Message-ID"]
    types = [p.get_content_type() for p in msg.walk()]
    assert "text/plain" in types and "text/html" in types
    assert msg.get_body(("plain",)).get_content().strip() == "Hi"
    assert "<p>Hi</p>" in msg.get_body(("html",)).get_content()


def test_send_retries_transient_failures():
    FakeSMTP.fail_times = 2
    make().send("s", "h", "t")
    assert len(FakeSMTP.instances) == 3
    assert len(FakeSMTP.instances[-1].sent) == 1


def test_send_gives_up_after_three_attempts():
    FakeSMTP.fail_times = 5
    with pytest.raises(OSError):
        make().send("s", "h", "t")
    assert len(FakeSMTP.instances) == 3


def test_auth_error_is_not_retried():
    FakeSMTP.auth_error = True
    with pytest.raises(RuntimeError, match="App Password"):
        make().send("s", "h", "t")
    assert len(FakeSMTP.instances) == 1
  

def test_mailer_needs_no_email_to():
    emailer.Mailer("h", 587, "u", "pw")          # the signup service has no EMAIL_TO


def test_send_one_makes_one_short_attempt():
    FakeSMTP.fail_times = 1
    with pytest.raises(OSError):
        emailer.Mailer("smtp.test", 587, "me@test", "pw").send_one("x@test", "s", "h", "t")
    assert len(FakeSMTP.instances) == 1 and FakeSMTP.instances[0].timeout == 10


def test_send_one_addresses_only_the_recipient():
    emailer.Mailer("smtp.test", 587, "me@test", "pw").send_one("x@test", "s", "<p>h</p>", "t")
    [smtp] = FakeSMTP.instances
    assert smtp.to_addrs == ["x@test"] and smtp.sent[0]["To"] == "x@test"


def test_send_one_adds_extra_headers():
    headers = {"List-Unsubscribe": "<https://api.test/u?t=1>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
    emailer.Mailer("smtp.test", 587, "me@test", "pw").send_one("x@test", "s", "<p>h</p>", "t", headers=headers)
    msg = FakeSMTP.instances[0].sent[0]
    assert msg["List-Unsubscribe"] == "<https://api.test/u?t=1>"
    assert msg["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"


class FakeGoogle:
    """Stands in for Google's token and Gmail endpoints: no network in tests"""

    def __init__(self, token_status=200, send_status=200):
        self.token_status, self.send_status = token_status, send_status
        self.token_calls, self.sends = 0, []

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url == GmailApiMailer.TOKEN_URL:
            self.token_calls += 1
            if self.token_status != 200:
                return httpx.Response(self.token_status, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": f"tok{self.token_calls}", "expires_in": 3599})
        self.sends.append(request)
        return httpx.Response(self.send_status, json={"id": "m1"})


def gmail(google: FakeGoogle) -> GmailApiMailer:
    return GmailApiMailer("me@gmail.com", "cid", "csecret", "rtoken",
                          http=httpx.Client(transport=httpx.MockTransport(google.handler)))


def test_gmail_api_sends_the_message_as_base64url_raw():
    google = FakeGoogle()
    gmail(google).send_one("to@x.com", "Subject", "<p>hi</p>", "hi")

    req = google.sends[0]
    assert str(req.url) == GmailApiMailer.SEND_URL
    assert req.headers["Authorization"] == "Bearer tok1"
    msg = message_from_bytes(base64.urlsafe_b64decode(json.loads(req.content)["raw"]))
    assert (msg["To"], msg["From"], msg["Subject"]) == ("to@x.com", "Khabar <me@gmail.com>", "Subject")


def test_gmail_api_sends_extra_headers():
    google = FakeGoogle()
    gmail(google).send_one("to@x.com", "S", "<p>h</p>", "h", headers={"List-Unsubscribe": "<https://api.test/u>"})
    msg = message_from_bytes(base64.urlsafe_b64decode(json.loads(google.sends[0].content)["raw"]))
    assert msg["List-Unsubscribe"] == "<https://api.test/u>"


def test_gmail_api_reuses_the_access_token_until_it_expires(monkeypatch):
    google = FakeGoogle()
    m = gmail(google)
    m.send_one("a@x.com", "S", "<p>h</p>", "h")
    m.send_one("b@x.com", "S", "<p>h</p>", "h")
    assert google.token_calls == 1

    monkeypatch.setattr(emailer.time, "monotonic", lambda: 10**9)
    m.send_one("c@x.com", "S", "<p>h</p>", "h")
    assert google.token_calls == 2


def test_gmail_api_refused_refresh_token_raises_and_logs(caplog):
    google = FakeGoogle(token_status=400)
    with pytest.raises(httpx.HTTPStatusError):
        gmail(google).send_one("a@x.com", "S", "<p>h</p>", "h")
    assert google.sends == []
    assert "create a new one" in caplog.text
    assert "rtoken" not in caplog.text and "a@x.com" not in caplog.text


def test_gmail_api_401_on_send_drops_the_cached_token():
    google = FakeGoogle(send_status=401)
    m = gmail(google)
    with pytest.raises(httpx.HTTPStatusError):
        m.send_one("a@x.com", "S", "<p>h</p>", "h")
    google.send_status = 200
    m.send_one("a@x.com", "S", "<p>h</p>", "h")
    assert google.token_calls == 2


def test_gmail_api_needs_all_its_settings():
    with pytest.raises(RuntimeError, match="GMAIL_REFRESH_TOKEN"):
        GmailApiMailer("me@gmail.com", "cid", "csecret", "")


def test_make_mailer_uses_gmail_api_only_when_a_refresh_token_is_set():
    s = SimpleNamespace(smtp_host="h", smtp_port=587, smtp_user="me@gmail.com", smtp_password="p",
                        gmail_client_id="cid", gmail_client_secret="cs", gmail_refresh_token="")
    assert type(emailer.make_mailer(s)) is emailer.Mailer
    s.gmail_refresh_token = "rt"
    assert isinstance(emailer.make_mailer(s), GmailApiMailer)
