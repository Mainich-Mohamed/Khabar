"""The two emails a signup can trigger, in the language picked on the form"""
from dataclasses import dataclass
from html import escape

from app.digest import DARK_CSS, FONT, GREEN, INK, MARKS, MUTED, ON_GREEN, PAPER

COPY = {
    "en": {
        "confirm_subject": "Confirm your email for Khabar",
        "confirm_title": "One tap and you're in",
        "confirm_body": "Confirm your email address to start receiving Khabar: three short briefs a day, "
                        "and an analysis every Sunday.",
        "confirm_button": "Confirm my email",
        "confirm_note": "The link works for 48 hours. If you didn't sign up, ignore this email "
                        "and you won't hear from us.",
        "fallback": "If the button doesn't work, copy this link into your browser:",
        "already_subject": "You're already subscribed to Khabar",
        "already_title": "You're already subscribed",
        "already_body": "Someone, probably you, just tried to sign up with this address. Your subscription "
                        "is already active, so there's nothing to do.",
        "already_stop": "Didn't mean to subscribe?",
        "already_link": "Unsubscribe",
    },
    "ar": {
        "confirm_subject": "أكّد اشتراكك في ملخصاتنا",
        "confirm_title": "بقيت خطوة أخيرة",
        "confirm_body": "اضغط الزر لتأكيد بريدك، فتصلك ثلاثة ملخصات قصيرة كل يوم بالعربية. "
                        "أما تحليل الأحد فسنرسله إليك حين يتوفر بالعربية.",
        "confirm_button": "تأكيد الاشتراك",
        "confirm_note": "يبقى الرابط صالحًا 48 ساعة. إن لم تكن أنت من اشترك، فتجاهل هذه الرسالة ولن نراسلك بعدها.",
        "fallback": "إن لم يعمل الزر، فانسخ هذا الرابط والصقه في المتصفح:",
        "already_subject": "اشتراكك قائم",
        "already_title": "اشتراكك قائم",
        "already_body": "وصلنا للتو طلب اشتراك بهذا البريد، ولعلّه منك. أنت مشترك معنا من قبل، فلا يلزمك فعل شيء.",
        "already_stop": "لم تقصد الاشتراك؟",
        "already_link": "إلغاء الاشتراك",
    },
}


@dataclass
class Email:
    subject: str
    html: str
    text: str


def _layout(lang: str, title: str, content: str) -> str:
    rtl = lang == "ar"
    direction, align = ("rtl", "right") if rtl else ("ltr", "left")
    gap = "margin-left:8px" if rtl else "margin-right:8px"   # space between the mark and the wordmark
    mark = (
        f'<img class="light-only" src="{MARKS}/mark-light.png" width="30" height="30" alt="" '
        f'style="vertical-align:-7px;{gap}">'
        f'<img class="dark-only" src="{MARKS}/mark-dark.png" width="30" height="30" alt="" '
        f'style="display:none;vertical-align:-7px;{gap}">'
    )
    return (
        f'<!doctype html><html lang="{lang}" dir="{direction}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="color-scheme" content="light dark"><meta name="supported-color-schemes" content="light dark">'
        f"<title>{escape(title)}</title><style>{DARK_CSS}</style></head>"
        f'<body class="canvas" style="margin:0;padding:0;background-color:{PAPER}">'
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" class="paper" '
        f'bgcolor="{PAPER}"><tr><td align="center">'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:560px">'
        f'<tr><td dir="{direction}" align="{align}" style="padding:32px 28px;font-family:{FONT};text-align:{align}">'
        f'<div class="ink" dir="ltr" style="font-size:25px;font-weight:700;color:{INK};padding-bottom:24px">'
        f"{mark}khabar</div>{content}"
        "</td></tr></table></td></tr></table></body></html>"
    )


def _heading(text: str) -> str:
    return f'<h1 class="ink" style="margin:0 0 12px;font-size:22px;line-height:1.3;color:{INK}">{escape(text)}</h1>'


def _para(text: str, muted: bool = False, size: int = 16) -> str:
    cls, color = ("muted", MUTED) if muted else ("ink", INK)
    return f'<p class="{cls}" style="margin:0 0 12px;font-size:{size}px;line-height:1.6;color:{color}">{text}</p>'


def _button(url: str, label: str) -> str:
    """A table cell with a background colour: the button shape that survives Outlook"""
    return (
        '<table role="presentation" cellpadding="0" cellspacing="0" border="0" style="margin:20px 0 24px">'
        f'<tr><td bgcolor="{GREEN}" style="border-radius:10px">'
        f'<a href="{escape(url, quote=True)}" style="display:inline-block;padding:14px 24px;font-family:{FONT};'
        f'font-size:16px;font-weight:700;color:{ON_GREEN};text-decoration:none;border-radius:10px">'
        f"{escape(label)}</a></td></tr></table>"
    )


def confirmation_email(lang: str, confirm_url: str) -> Email:
    c = COPY[lang]
    url = escape(confirm_url, quote=True)
    html = _layout(lang, c["confirm_subject"], (
        _heading(c["confirm_title"])
        + _para(escape(c["confirm_body"]))
        + _button(confirm_url, c["confirm_button"])
        + _para(escape(c["confirm_note"]), muted=True, size=14)
        # dir="ltr" keeps the URL readable inside Arabic text
        + _para(f'{escape(c["fallback"])}<br><a dir="ltr" href="{url}" style="color:{GREEN};word-break:break-all">'
                f"{url}</a>", muted=True, size=13)
    ))
    text = (f'{c["confirm_title"]}\n\n{c["confirm_body"]}\n\n{c["confirm_button"]}:\n{confirm_url}\n\n'
            f'{c["confirm_note"]}\n')
    return Email(c["confirm_subject"], html, text)


def already_subscribed_email(lang: str, unsubscribe_url: str) -> Email:
    c = COPY[lang]
    link = (f'<a href="{escape(unsubscribe_url, quote=True)}" class="link" style="color:{GREEN}">'
            f'{escape(c["already_link"])}</a>')
    html = _layout(lang, c["already_subject"], (
        _heading(c["already_title"])
        + _para(escape(c["already_body"]))
        + _para(f'{escape(c["already_stop"])} {link}', muted=True, size=14)
    ))
    text = (f'{c["already_title"]}\n\n{c["already_body"]}\n\n'
            f'{c["already_stop"]} {c["already_link"]}:\n{unsubscribe_url}\n')
    return Email(c["already_subject"], html, text)
