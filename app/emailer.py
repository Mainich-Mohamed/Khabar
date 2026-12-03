import base64
import logging
import smtplib
import time
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

import httpx

log = logging.getLogger(__name__)


def _require(settings: dict) -> None:
    missing = [n for n, v in settings.items() if not v]
    if missing:
        raise RuntimeError(f"Missing email settings in .env: {', '.join(missing)}")


class Mailer:
    """SMTP login and delivery. Signup emails use this alone; Emailer adds the digest's fixed list"""

    def __init__(self, host: str, port: int, user: str, password: str):
        _require({"SMTP_USER": user, "SMTP_PASSWORD": password})
        self.host, self.port, self.user, self.password = host, port, user, password

    def _message(self, subject: str, html: str, text: str, to_header: str,
                 headers: dict[str, str] | None = None) -> EmailMessage:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = f"Khabar <{self.user}>"
        msg["To"] = to_header
        msg["Date"] = formatdate(localtime=True)
        msg["Message-ID"] = make_msgid(domain="news-digest.local")
        for name, value in (headers or {}).items():
            msg[name] = value
        msg.set_content(text)                 # plain-text fallback
        msg.add_alternative(html, subtype="html")
        return msg

    def _deliver(self, msg: EmailMessage, to_addrs: list[str], attempts: int, timeout: float) -> None:
        for attempt in range(1, attempts + 1):
            try:
                with smtplib.SMTP(self.host, self.port, timeout=timeout) as smtp:
                    smtp.starttls()
                    smtp.login(self.user, self.password)
                    smtp.send_message(msg, to_addrs=to_addrs)
                # Count only: Actions logs of this public repo are readable, addresses must not appear
                log.info("Email sent to %d recipient(s): %s", len(to_addrs), msg["Subject"])
                return
            except smtplib.SMTPAuthenticationError as exc:
                # Retrying won't fix bad credentials
                raise RuntimeError(
                    "Gmail rejected the login. Use an App Password (2-Step Verification must be ON), "
                    "not your normal password."
                ) from exc
            except (smtplib.SMTPException, OSError) as exc:
                log.warning("Send attempt %d failed: %s", attempt, exc)
                if attempt == attempts:
                    raise
                time.sleep(5 * attempt)

    def send_one(self, to: str, subject: str, html: str, text: str, timeout: float = 10,
                 headers: dict[str, str] | None = None) -> None:
        """One attempt with a short timeout: a browser is waiting for the answer.
        A failed send is retried later by the sweep, not here"""
        self._deliver(self._message(subject, html, text, to_header=to, headers=headers),
                      [to], attempts=1, timeout=timeout)


class GmailApiMailer(Mailer):
    """Sends through the Gmail API over HTTPS: Render's free plan blocks the SMTP ports.
    Same account and From address as SMTP; Google needs an OAuth refresh token instead of the password"""

    TOKEN_URL = "https://oauth2.googleapis.com/token"
    SEND_URL = "https://gmail.googleapis.com/gmail/v1/users/me/messages/send"

    def __init__(self, user: str, client_id: str, client_secret: str, refresh_token: str,
                 http: httpx.Client | None = None):
        _require({"SMTP_USER": user, "GMAIL_CLIENT_ID": client_id,
                  "GMAIL_CLIENT_SECRET": client_secret, "GMAIL_REFRESH_TOKEN": refresh_token})
        self.user = user        # _message uses it for From; there is no SMTP password here
        self.client_id, self.client_secret, self.refresh_token = client_id, client_secret, refresh_token
        self.http = http or httpx.Client(timeout=10)
        self._token, self._token_expires = None, 0.0

    def _access_token(self) -> str:
        """Access tokens last about an hour: reuse one until a minute before it expires"""
        if self._token and time.monotonic() < self._token_expires:
            return self._token
        res = self.http.post(self.TOKEN_URL, data={
            "client_id": self.client_id, "client_secret": self.client_secret,
            "refresh_token": self.refresh_token, "grant_type": "refresh_token",
        })
        if res.status_code in (400, 401):
            # Usually invalid_grant: the refresh token expired or was revoked (password change,
            # 7-day limit of apps in Testing). Retrying won't help: a new token is needed
            log.error("Google refused the Gmail refresh token (HTTP %d): create a new one", res.status_code)
        res.raise_for_status()
        body = res.json()
        self._token = body["access_token"]
        self._token_expires = time.monotonic() + body.get("expires_in", 3600) - 60
        return self._token

    def send_one(self, to: str, subject: str, html: str, text: str, timeout: float = 10,
                 headers: dict[str, str] | None = None) -> None:
        """One attempt, like the SMTP version: the sweep retries failures later"""
        msg = self._message(subject, html, text, to_header=to, headers=headers)
        raw = base64.urlsafe_b64encode(msg.as_bytes()).decode("ascii")
        res = self.http.post(self.SEND_URL, json={"raw": raw}, timeout=timeout,
                             headers={"Authorization": f"Bearer {self._access_token()}"})
        if res.status_code == 401:
            self._token = None      # revoked early: the next send fetches a new one
        res.raise_for_status()
        log.info("Email sent to 1 recipient(s): %s", subject)


class Emailer(Mailer):
    """The digest sender: one email to the fixed EMAIL_TO list"""

    def __init__(self, host: str, port: int, user: str, password: str, to: list[str]):
        _require({"SMTP_USER": user, "SMTP_PASSWORD": password, "EMAIL_TO": to})
        super().__init__(host, port, user, password)
        self.to = to

    def send(self, subject: str, html: str, text: str) -> None:
        # recipients stay private: they only go in the SMTP envelope
        self._deliver(self._message(subject, html, text, to_header=self.user), self.to, attempts=3, timeout=30)


def make_mailer(s) -> Mailer:
    """Signup emails, the sweep and the digests all send the same way: through the Gmail API when
    a refresh token is set (Render's free plan blocks SMTP), through SMTP otherwise"""
    if s.gmail_refresh_token:
        return GmailApiMailer(s.smtp_user, s.gmail_client_id, s.gmail_client_secret, s.gmail_refresh_token)
    return Mailer(s.smtp_host, s.smtp_port, s.smtp_user, s.smtp_password)
