import logging
import smtplib
import time
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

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

    def _message(self, subject: str, html: str, text: str, to_header: str) -> EmailMessage:
        msg = EmailMessage()
        msg["Subject"] = subject
        msg["From"] = f"Khabar <{self.user}>"
        msg["To"] = to_header
        msg["Date"] = formatdate(localtime=True)
        msg["Message-ID"] = make_msgid(domain="news-digest.local")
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

    def send_one(self, to: str, subject: str, html: str, text: str, timeout: float = 10) -> None:
        """One attempt with a short timeout: a browser is waiting for the answer.
        A failed send is retried later by the sweep, not here"""
        self._deliver(self._message(subject, html, text, to_header=to), [to], attempts=1, timeout=timeout)


class Emailer(Mailer):
    """The digest sender: one email to the fixed EMAIL_TO list"""

    def __init__(self, host: str, port: int, user: str, password: str, to: list[str]):
        _require({"SMTP_USER": user, "SMTP_PASSWORD": password, "EMAIL_TO": to})
        super().__init__(host, port, user, password)
        self.to = to

    def send(self, subject: str, html: str, text: str) -> None:
        # recipients stay private: they only go in the SMTP envelope
        self._deliver(self._message(subject, html, text, to_header=self.user), self.to, attempts=3, timeout=30)
