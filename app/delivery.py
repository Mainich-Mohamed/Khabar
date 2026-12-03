"""Sends one digest to every active subscriber, each with their own unsubscribe link"""
import logging
import time
from dataclasses import dataclass
from urllib.parse import urlencode

from app import signup
from app.digest import Digest, personalize
from app.emailer import Mailer

log = logging.getLogger(__name__)

SEND_PAUSE = 0.5   # seconds between sends: the Gmail API caps how fast one account can send


@dataclass(frozen=True)
class Delivery:
    mailer: Mailer
    hmac_secret: str        # must be the API's HMAC_SECRET, or the unsubscribe links are refused
    public_api_url: str
    lang: str = "en"
    pause: float = SEND_PAUSE

    def unsubscribe_url(self, subscriber_id: int) -> str:
        token = signup.unsubscribe_token(subscriber_id, self.hmac_secret)
        return f"{self.public_api_url}/unsubscribe?{urlencode({'t': token, 'lang': self.lang})}"


def send_to_subscribers(delivery: Delivery, digest: Digest, subscribers: list[dict]) -> int:
    """One email per subscriber, never more: a failed send is counted, not retried, because a retry
    after a timeout could deliver twice. Raises only if there were subscribers and every send failed"""
    sent = 0
    for n, sub in enumerate(subscribers):
        if n and delivery.pause:
            time.sleep(delivery.pause)
        url = delivery.unsubscribe_url(sub["id"])
        copy = personalize(digest, url)
        headers = {"List-Unsubscribe": f"<{url}>", "List-Unsubscribe-Post": "List-Unsubscribe=One-Click"}
        try:
            delivery.mailer.send_one(sub["email"], copy.subject, copy.html, copy.text,
                                     timeout=30, headers=headers)
            sent += 1
        except Exception as exc:  # noqa: BLE001
            # Type only: the error text can contain the address, and the Actions logs are public
            log.warning("Digest send failed: %s", type(exc).__name__)
    log.info("Digest sent to %d of %d subscriber(s)", sent, len(subscribers))
    if subscribers and not sent:
        raise RuntimeError(f"Digest not delivered: all {len(subscribers)} send(s) failed")
    return sent
