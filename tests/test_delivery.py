from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest

from app import signup
from app.delivery import Delivery, send_to_subscribers
from app.digest import UNSUBSCRIBE_URL, Digest

SECRET = "s" * 32
DIGEST = Digest("Subject", f'<a href="{UNSUBSCRIBE_URL}">Unsubscribe</a>', f"Unsubscribe: {UNSUBSCRIBE_URL}")
SUBS = [{"id": 1, "email": "a@x.com"}, {"id": 2, "email": "b@x.com"}]


class FakeMailer:
    def __init__(self, fail_for=()):
        self.sent, self.fail_for = [], set(fail_for)

    def send_one(self, to, subject, html, text, timeout=10, headers=None):
        if to in self.fail_for:
            raise OSError(f"refused {to}")
        self.sent.append(SimpleNamespace(to=to, html=html, text=text, headers=headers))


def delivery(mailer) -> Delivery:
    return Delivery(mailer, SECRET, "https://api.test", pause=0)


def test_each_subscriber_gets_their_own_link_and_the_one_click_headers():
    m = FakeMailer()
    assert send_to_subscribers(delivery(m), DIGEST, SUBS) == 2
    for sub, mail in zip(SUBS, m.sent):
        link = mail.headers["List-Unsubscribe"].strip("<>")
        url = urlparse(link)
        assert (url.scheme, url.netloc, url.path) == ("https", "api.test", "/unsubscribe")
        assert signup.verify_unsubscribe_token(parse_qs(url.query)["t"][0], SECRET) == sub["id"]
        assert mail.headers["List-Unsubscribe-Post"] == "List-Unsubscribe=One-Click"
        assert link in mail.text and UNSUBSCRIBE_URL not in mail.html + mail.text
    assert m.sent[0].html != m.sent[1].html


def test_one_failed_send_does_not_stop_the_others(caplog):
    m = FakeMailer(fail_for={"a@x.com"})
    assert send_to_subscribers(delivery(m), DIGEST, SUBS) == 1
    assert [x.to for x in m.sent] == ["b@x.com"]
    assert "a@x.com" not in caplog.text            # addresses stay out of the public logs


def test_every_send_failing_raises():
    m = FakeMailer(fail_for={"a@x.com", "b@x.com"})
    with pytest.raises(RuntimeError, match="all 2"):
        send_to_subscribers(delivery(m), DIGEST, SUBS)


def test_no_subscribers_sends_nothing_and_does_not_raise():
    assert send_to_subscribers(delivery(FakeMailer()), DIGEST, []) == 0
