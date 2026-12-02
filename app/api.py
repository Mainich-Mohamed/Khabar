"""Signup API. Run locally: uvicorn app.api:app --reload"""
import logging
from contextlib import asynccontextmanager
from html import escape
from typing import Literal
from urllib.parse import parse_qs, urlencode

from fastapi import Depends, FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from pydantic import BaseModel, Field

from app import db, signup
from app.config import ApiSettings, Settings, get_api_settings, get_settings
from app.digest import AMBER, FONT, GREEN, INK, MUTED, ON_GREEN, PAPER
from app.emailer import GmailApiMailer, Mailer
from app.signup_emails import already_subscribed_email, confirmation_email

log = logging.getLogger("signup-api")
RETRY_AFTER = {"hour": "3600", "day": "86400"}

PAGES = {
    "en": {
        "confirm_title": "Confirm your subscription",
        "confirm_body": "Press the button to start receiving Khabar.",
        "confirm_button": "Confirm my subscription",
        "confirmed_title": "You're subscribed",
        "confirmed_body": "Your first brief arrives with the next edition.",
        "bad_confirm_title": "This link no longer works",
        "bad_confirm_body": "It has expired or was already used. If you haven't confirmed yet, "
                            "sign up again on the site.",
        "unsub_title": "Unsubscribe from Khabar",
        "unsub_body": "Press the button and we'll stop sending you emails.",
        "unsub_button": "Unsubscribe",
        "unsubscribed_title": "You're unsubscribed",
        "unsubscribed_body": "We won't send you any more emails. You can sign up again on the site at any time.",
        "bad_unsub_title": "This link doesn't work",
        "bad_unsub_body": "Use the unsubscribe link in your latest email from us.",
        "error_title": "Something went wrong on our side",
        "error_body": "Nothing was changed. Please try again in a few minutes.",
        "back": "Go to the site",
    },
    "ar": {
        "confirm_title": "تأكيد الاشتراك",
        "confirm_body": "اضغط الزر لتأكيد بريدك.",
        "confirm_button": "تأكيد الاشتراك",
        "confirmed_title": "أكّدنا اشتراكك",
        "confirmed_body": "أضفناك إلى قائمة الانتظار، وسنرسل إليك الملخصات بالعربية حين تجهز.",
        "bad_confirm_title": "لم يعد هذا الرابط صالحًا",
        "bad_confirm_body": "ربما انتهت صلاحيته أو استُعمل من قبل. إن لم تكن أكّدت اشتراكك، فاشترك مجددًا من الموقع.",
        "unsub_title": "إلغاء الاشتراك",
        "unsub_body": "اضغط الزر لإلغاء اشتراكك، ولن تصلك منّا رسائل بعدها.",
        "unsub_button": "إلغاء الاشتراك",
        "unsubscribed_title": "ألغينا اشتراكك",
        "unsubscribed_body": "لن تصلك منّا رسائل بعد اليوم، وإن غيّرت رأيك فاشترك مجددًا من الموقع متى شئت.",
        "bad_unsub_title": "هذا الرابط غير صالح",
        "bad_unsub_body": "استخدم رابط إلغاء الاشتراك في آخر رسالة وصلتك منّا.",
        "error_title": "تعذّر إتمام الطلب",
        "error_body": "لم نُجرِ أي تغيير. أعد المحاولة بعد دقائق.",
        "back": "العودة إلى الموقع",
    },
}


class SignupIn(BaseModel):
    email: str = Field(max_length=320)
    brief_lang: Literal["en", "ar"]
    hp: str = Field("", max_length=500)    # honeypot


def _error(status: int, error: str, **extra) -> JSONResponse:
    headers = {"Retry-After": RETRY_AFTER[extra["wait"]]} if "wait" in extra else None
    return JSONResponse({"error": error, **extra}, status_code=status, headers=headers)


async def form_fields(request: Request) -> dict[str, str]:
    """Avoids Form(), which needs python-multipart"""
    body = await request.body()
    if len(body) > 4096:
        return {}
    return {k: v[0] for k, v in parse_qs(body.decode("utf-8", "replace")).items()}


# The Nuqta mark (site/public/nuqta-mark.svg), inline so the page loads no image
NUQTA_MARK = (
    '<svg viewBox="0 0 120 120" width="32" height="32" aria-hidden="true" focusable="false">'
    f'<path fill="{GREEN}" d="M7 24 A53 33 0 0 0 113 24 L93 24 A33 17 0 0 1 27 24 Z"/>'
    f'<circle fill="{AMBER}" cx="60" cy="84" r="13"/></svg>'
)


def client_ip(request: Request) -> str:
    """Render's proxy adds the real address as the LAST X-Forwarded-For entry. Earlier entries
    come from the client and can be faked, which would dodge the per-IP rate limit"""
    forwarded = ",".join(request.headers.getlist("x-forwarded-for"))
    last = forwarded.split(",")[-1].strip()
    if last:
        return last
    return request.client.host if request.client else "unknown"


def _lang(raw: str | None) -> str:
    return raw if raw in PAGES else "en"


def _signup_mailer(s: Settings, a: ApiSettings) -> Mailer:
    if a.gmail_refresh_token:
        return GmailApiMailer(s.smtp_user, a.gmail_client_id, a.gmail_client_secret, a.gmail_refresh_token)
    return Mailer(s.smtp_host, s.smtp_port, s.smtp_user, s.smtp_password)


def create_app(s: Settings, a: ApiSettings, mailer: Mailer | None = None, connect=db.connect) -> FastAPI:
    mailer = mailer or _signup_mailer(s, a)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        with connect(s.database_url) as conn:
            db.ensure_schema(conn)
        yield

    app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.add_middleware(CORSMiddleware, allow_origins=[a.site_origin], allow_methods=["POST"],
                       allow_headers=["Content-Type"])

    @app.exception_handler(RequestValidationError)
    async def bad_body(_request: Request, _exc: RequestValidationError) -> JSONResponse:
        return _error(400, "invalid")

    def page(lang: str, title: str, body: str, form: str = "", status: int = 200) -> HTMLResponse:
        c = PAGES[lang]
        direction = "rtl" if lang == "ar" else "ltr"
        html = (
            f'<!doctype html><html lang="{lang}" dir="{direction}"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{escape(c[title])}</title></head>"
            f'<body style="margin:0;background:{PAPER};color:{INK};font-family:{FONT}">'
            '<main style="max-width:480px;margin:0 auto;padding:48px 24px">'
            '<p dir="ltr" style="display:flex;align-items:center;gap:8px;font-size:24px;font-weight:700;'
            f'margin:0 0 32px">{NUQTA_MARK}khabar</p>'
            f'<h1 style="font-size:24px;margin:0 0 12px">{escape(c[title])}</h1>'
            f'<p style="font-size:17px;line-height:1.6;color:{MUTED};margin:0 0 24px">{escape(c[body])}</p>'
            f'{form}<p><a href="{escape(a.site_origin, quote=True)}" style="color:{GREEN}">{escape(c["back"])}</a></p>'
            "</main></body></html>"
        )
        # The token is in the URL: don't leak it as a referrer
        return HTMLResponse(html, status_code=status,
                            headers={"Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY"})

    def button_form(action: str, field: str, value: str, lang: str, label: str) -> str:
        return (
            f'<form method="post" action="{action}" style="margin:0 0 32px">'
            f'<input type="hidden" name="{field}" value="{escape(value, quote=True)}">'
            f'<input type="hidden" name="lang" value="{lang}">'
            f'<button type="submit" style="min-height:48px;padding:12px 24px;border:0;border-radius:10px;'
            f'background:{GREEN};color:{ON_GREEN};font:700 16px {FONT};cursor:pointer">{escape(label)}</button></form>'
        )

    def link(path: str, **params: str) -> str:
        return f"{a.public_api_url}{path}?{urlencode(params)}"

    @app.get("/health")
    def health() -> dict:
        return {"ok": True}

    @app.post("/signup")
    def post_signup(body: SignupIn, request: Request):
        email = signup.normalize_email(body.email)
        if email is None:
            return _error(400, "invalid")
        ip = client_ip(request)
        log.info("IP debug: xff=%r cf=%r true=%r real=%r client=%r",
                 request.headers.getlist("x-forwarded-for"),
                 request.headers.get("cf-connecting-ip"),
                 request.headers.get("true-client-ip"),
                 request.headers.get("x-real-ip"),
                 request.client.host if request.client else None)
        try:
            with connect(s.database_url) as conn:
                counts = db.record_attempt(conn, signup.private_hash(ip, a.hmac_secret),
                                           signup.private_hash(email, a.hmac_secret))
                wait = signup.rate_limit_wait(counts)
                if wait:
                    return _error(429, "rate_limited", wait=wait)
                if body.hp:
                    log.info("Signup refused: honeypot filled")
                    return _error(400, "verification_failed")

                token = signup.new_confirm_token()
                token_hash = signup.hash_token(token)
                subscriber_id = db.upsert_pending_subscriber(conn, email, body.brief_lang, token_hash)
                if subscriber_id is None:     # already active
                    active_id = db.find_subscriber_id(conn, email)
                    mail = already_subscribed_email(body.brief_lang, link(
                        "/unsubscribe", t=signup.unsubscribe_token(active_id, a.hmac_secret), lang=body.brief_lang))
                else:
                    mail = confirmation_email(body.brief_lang, link("/confirm", token=token, lang=body.brief_lang))

                try:
                    mailer.send_one(email, mail.subject, mail.html, mail.text)
                except Exception as exc:  # noqa: BLE001
                    # Type only: SMTP errors can contain the address
                    log.warning("Signup email failed: %s", type(exc).__name__)
                    return JSONResponse({"status": "saved_not_sent"}, status_code=202)
                if subscriber_id is not None:
                    db.mark_confirmation_sent(conn, subscriber_id, token_hash)
        except Exception as exc:  # noqa: BLE001
            # FastAPI's default 500 has no CORS headers, so the browser would see a network error
            log.error("Signup failed: %s", type(exc).__name__)
            return _error(500, "server")
        # Same answer for new and active addresses: doesn't reveal who is subscribed
        return {"status": "sent"}

    @app.get("/confirm", response_class=HTMLResponse)
    def get_confirm(token: str = "", lang: str = "en"):
        # A button, not an instant confirm: email scanners open links
        lang = _lang(lang)
        return page(lang, "confirm_title", "confirm_body",
                    button_form("/confirm", "token", token, lang, PAGES[lang]["confirm_button"]))

    @app.post("/confirm", response_class=HTMLResponse)
    def post_confirm(form: dict = Depends(form_fields)):
        token, lang = form.get("token", ""), _lang(form.get("lang"))
        try:
            with connect(s.database_url) as conn:
                ok = bool(token) and db.confirm_subscriber(conn, signup.hash_token(token))
        except Exception as exc:  # noqa: BLE001
            log.error("Confirm failed: %s", type(exc).__name__)
            return page(lang, "error_title", "error_body", status=500)
        if not ok:
            return page(lang, "bad_confirm_title", "bad_confirm_body", status=400)
        return page(lang, "confirmed_title", "confirmed_body")

    @app.get("/unsubscribe", response_class=HTMLResponse)
    def get_unsubscribe(t: str = "", lang: str = "en"):
        lang = _lang(lang)
        if signup.verify_unsubscribe_token(t, a.hmac_secret) is None:
            return page(lang, "bad_unsub_title", "bad_unsub_body", status=400)
        return page(lang, "unsub_title", "unsub_body",
                    button_form("/unsubscribe", "t", t, lang, PAGES[lang]["unsub_button"]))

    @app.post("/unsubscribe", response_class=HTMLResponse)
    def post_unsubscribe(form: dict = Depends(form_fields)):
        t, lang = form.get("t", ""), _lang(form.get("lang"))
        subscriber_id = signup.verify_unsubscribe_token(t, a.hmac_secret)
        if subscriber_id is None:
            return page(lang, "bad_unsub_title", "bad_unsub_body", status=400)
        try:
            with connect(s.database_url) as conn:
                db.unsubscribe(conn, subscriber_id)
        except Exception as exc:  # noqa: BLE001
            log.error("Unsubscribe failed: %s", type(exc).__name__)
            return page(lang, "error_title", "error_body", status=500)
        return page(lang, "unsubscribed_title", "unsubscribed_body")

    return app


def __getattr__(name: str):
    # Built on first access, so importing this module needs no .env or database
    if name == "app":
        logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-7s %(message)s")
        return create_app(get_settings(), get_api_settings())
    raise AttributeError(name)
