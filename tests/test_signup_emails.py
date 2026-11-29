import pytest

from app.signup_emails import already_subscribed_email, confirmation_email

URL = "https://api.test/confirm?token=abc&x=1"


@pytest.mark.parametrize("lang", ["en", "ar"])
def test_confirmation_has_the_link_in_both_parts(lang):
    email = confirmation_email(lang, URL)
    assert "https://api.test/confirm?token=abc&amp;x=1" in email.html     # escaped in HTML
    assert URL in email.text                                             # raw in plain text
    assert email.subject


def test_arabic_email_is_right_to_left():
    html = confirmation_email("ar", URL).html
    assert '<html lang="ar" dir="rtl">' in html
    assert '<html lang="en" dir="ltr">' in confirmation_email("en", URL).html


def test_already_subscribed_offers_unsubscribe_but_no_confirm_button():
    email = already_subscribed_email("en", "https://api.test/unsubscribe?t=1.ab")
    assert "https://api.test/unsubscribe?t=1.ab" in email.html and "Unsubscribe" in email.text
    assert "Confirm my email" not in email.html


def test_unknown_language_is_an_error():
    with pytest.raises(KeyError):
        confirmation_email("fr", URL)
