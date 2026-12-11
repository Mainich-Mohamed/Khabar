from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from html import escape
from zoneinfo import ZoneInfo

from app.llm import Analysis, Curiosity, Overview, Story

FONT = "-apple-system,'Segoe UI',Roboto,Arial,sans-serif"

# Nuqta tokens (brand/email-mockup/HANDOFF.md)
PAPER, INK, MUTED, RULE = "#fbfcfb", "#101f1c", "#4a5955", "#e3e7e6"
GREEN, AMBER, KICKER, ASIDE, ON_GREEN = "#0b5d4f", "#cf7f00", "#f3c26b", "#f6eedc", "#f7faf8"
MARKS = "https://raw.githubusercontent.com/Mainich-Mohamed/Khabar/main/brand/email-mockup/assets"
_SOURCE_LINK = "text-decoration:underline;display:inline-block;padding:10px 14px 10px 0;line-height:24px"
_LINK_ON_PAPER = f"color:{GREEN};{_SOURCE_LINK}"
_HEADLINE_LINK = f"color:{GREEN};text-decoration:underline"
# Each recipient's own link replaces this in personalize(). .invalid never resolves (RFC 2606),
# so a copy that skips personalize(), like a preview, has a dead link and never someone else's
UNSUBSCRIBE_URL = "https://unsubscribe.invalid/"
UNSUBSCRIBE_TEXT = f"Unsubscribe: {UNSUBSCRIBE_URL}"

MONTHS_AR = ["يناير", "فبراير", "مارس", "أبريل", "ماي", "يونيو",
             "يوليوز", "غشت", "شتنبر", "أكتوبر", "نونبر", "دجنبر"]       # Moroccan names
DAYS_AR = ["الاثنين", "الثلاثاء", "الأربعاء", "الخميس", "الجمعة", "السبت", "الأحد"]   # weekday() order

COPY = {
    "en": {
        "edition": {("Morning", "brief"): "Morning brief", ("Afternoon", "brief"): "Afternoon brief",
                    ("Evening", "brief"): "Evening brief", ("Morning", "update"): "Morning update",
                    ("Afternoon", "update"): "Afternoon update", ("Evening", "update"): "Evening update"},
        "top_story": "TOP STORY",
        "update_tag": "Update",
        "earlier": "Earlier:",
        "single_source": "single source",
        "headlines_only": "Summaries unavailable for this run — headlines only.",
        "nothing_new": "Nothing new since the last digest.",
        "nothing_new_subject": "nothing new",
        "did_you_know": "Did you know?",
        "learn_more": "Learn more",
        "general_knowledge": "From general knowledge, not from today's news",
        "ai_note": "AI-generated from the linked articles. Check the source before relying on a detail.",
        "why": "You're getting this because you subscribed to Khabar.",
        "unsubscribe": "Unsubscribe",
        "update_intro": {2: "Two things since this morning.", 3: "Three things since this morning.",
                         4: "Four things since this morning.", 5: "Five things since this morning."},
        "update_intro_other": "New since this morning.",   # any other count: no number, so no plural to get wrong
        "full_brief_tonight": "The full brief comes this evening.",
    },
    "ar": {
        "edition": {("Morning", "brief"): "ملخص الصباح", ("Afternoon", "brief"): "ملخص بعد الظهر",
                    ("Evening", "brief"): "ملخص المساء", ("Morning", "update"): "مستجدّات الصباح",
                    ("Afternoon", "update"): "مستجدّات بعد الظهر", ("Evening", "update"): "مستجدّات المساء"},
        "top_story": "الخبر الأبرز",
        "update_tag": "تحديث",
        "earlier": "الخبر السابق:",
        "single_source": "مصدر واحد",
        "headlines_only": "تعذّر تلخيص هذا القسم هذه المرة، فإليك العناوين كما نشرتها مصادرها.",
        "nothing_new": "لا جديد منذ الملخص الأخير.",
        "nothing_new_subject": "لا جديد",
        "did_you_know": "هل تعلم؟",
        "learn_more": "المزيد على ويكيبيديا",
        "general_knowledge": "من الثقافة العامة، لا من أخبار اليوم",
        "ai_note": "يكتب الذكاء الاصطناعي هذه الملخصات من المقالات المرفقة روابطها، "
                   "فارجع إلى المصدر قبل أن تعتمد على أي تفصيل.",
        "why": "تصلك هذه الرسالة لأنك اشتركت في ملخصاتنا.",
        "unsubscribe": "إلغاء الاشتراك",
        "update_intro": {2: "خبران جديدان منذ الصباح.", 3: "ثلاثة أخبار جديدة منذ الصباح.",
                         4: "أربعة أخبار جديدة منذ الصباح.", 5: "خمسة أخبار جديدة منذ الصباح."},
        "update_intro_other": "أخبار جديدة منذ الصباح.",
        "full_brief_tonight": "يصلك الملخص الكامل مساء اليوم.",
    },
}


def stories_ar(n: int) -> str:
    """Arabic counted noun: 1 and 2 have their own forms, 3-10 take the plural, 11 and up the singular"""
    if n == 1:
        return "خبر واحد"
    if n == 2:
        return "خبران"
    return f"{n} أخبار" if 3 <= n <= 10 else f"{n} خبرًا"

DARK_CSS = """@media (prefers-color-scheme: dark) {
  .canvas, .paper, .paper td { background-color:#06120f !important; }
  .aside, .aside td { background-color:#14241f !important; }
  .ink { color:#f1f4f3 !important; }
  .muted { color:#99a4a1 !important; }
  .link a, .tagc, .num { color:#54a896 !important; }
  .rule { border-top-color:#354541 !important; }
  .light-only { display:none !important; }
  .dark-only { display:inline-block !important; }
}"""


@dataclass
class Digest:
    subject: str
    html: str
    text: str
    payload: dict = field(default_factory=dict)


@dataclass
class Section:
    key: str
    label: str
    stories: list[Story] = field(default_factory=list)   # summary mode
    headlines: list[dict] = field(default_factory=list)  # fallback mode
    dropped: list[Story] = field(default_factory=list)   # repeats of earlier stories: payload only, never shown

    @property
    def is_fallback(self) -> bool:
        return not self.stories and not self.dropped

    def count(self) -> int:
        return len(self.stories) or len(self.headlines)


@dataclass
class Lead:
    key: str               # category of the story
    label: str
    story: Story


@dataclass
class UpdateItem:
    key: str               # category of the story
    label: str
    story: Story


@dataclass
class WeeklySection:
    key: str               # category
    label: str
    analysis: Analysis


def slot_label(now: datetime) -> str:
    if now.hour < 12:
        return "Morning"
    if now.hour < 18:
        return "Afternoon"
    return "Evening"


def _rtl(lang: str) -> bool:
    return lang == "ar"


def _caps(text: str, lang: str) -> str:
    return text if _rtl(lang) else text.upper()      # Arabic has no capitals


def _track(em: str, lang: str) -> str:
    """Letter-spacing for small caps labels; none for Arabic, where it breaks the joined letters"""
    return "" if _rtl(lang) else f";letter-spacing:{em}"


def _lh(value: float, lang: str) -> str:
    return f"{value + 0.2 if _rtl(lang) else value:g}"     # Arabic script needs more line height


def _date(now: datetime, lang: str, long: bool = False) -> str:
    if _rtl(lang):
        day = f"{DAYS_AR[now.weekday()]} {now.day} {MONTHS_AR[now.month - 1]}"
        return f"{day} {now.year}، {now:%H:%M}" if long else day
    return f"{now:%A %d %B %Y, %H:%M}" if long else f"{now:%a %d %b}"


def _count(n: int, lang: str) -> str:
    return stories_ar(n) if _rtl(lang) else f"{n} stories"


def _source_link(lang: str) -> str:
    """The gap between two source links sits on the reading-order side: right in English, left in Arabic"""
    return _SOURCE_LINK.replace("10px 14px 10px 0", "10px 0 10px 14px") if _rtl(lang) else _SOURCE_LINK


def _unsubscribe_text(lang: str) -> str:
    return f"{COPY[lang]['unsubscribe']}: {UNSUBSCRIBE_URL}"


def _band(content: str, bg: str = PAPER, cls: str = "paper", padding: str = "0 28px", lang: str = "en") -> str:
    """One full-width coloured row holding a centred 600px column"""
    attrs, align = (' dir="rtl" align="right"', ";text-align:right") if _rtl(lang) else ("", "")
    return (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" class="{cls}" '
        f'bgcolor="{bg}" style="background-color:{bg}"><tr><td align="center">'
        '<!--[if mso]><table role="presentation" width="600" cellpadding="0" cellspacing="0"><tr><td><![endif]-->'
        '<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" '
        f'style="max-width:600px"><tr><td{attrs} style="padding:{padding};font-family:{FONT}{align}">{content}</td></tr></table>'
        "<!--[if mso]></td></tr></table><![endif]--></td></tr></table>"
    )


def _header(edition: str, detail: str, lang: str = "en") -> str:
    ar = _rtl(lang)
    direction = ' dir="rtl"' if ar else ""   # mirrors the two cells: wordmark right, edition left
    marks = (
        f'<img class="light-only" src="{MARKS}/mark-light.png" width="30" height="30" alt="" '
        'style="vertical-align:-7px;margin-right:8px">'
        f'<img class="dark-only" src="{MARKS}/mark-dark.png" width="30" height="30" alt="" '
        'style="display:none;vertical-align:-7px;margin-right:8px">'
    )
    wordmark = f'<span dir="ltr">{marks}khabar</span>' if ar else f"{marks}khabar"   # the wordmark stays left to right
    return _band(
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"{direction}><tr>'
        f'<td class="ink" style="font-size:25px;font-weight:700;color:{INK}">{wordmark}</td>'
        f'<td class="muted" align="{"left" if ar else "right"}" style="font-size:13px;color:{MUTED}">{escape(edition)}'
        f'<br><span style="font-size:12px">{escape(detail)}</span></td>'
        "</tr></table>",
        padding="22px 28px 16px", lang=lang,
    )


def _page(title: str, teaser: str, bands: list[str], lang: str = "en") -> str:
    hidden = (f'<div style="display:none;max-height:0;overflow:hidden;mso-hide:all">{escape(teaser)}</div>'
              if teaser else "")   # shown by inboxes after the subject, hidden in the email itself
    direction = ' dir="rtl"' if _rtl(lang) else ""   # also on <body>: Gmail drops attributes of <html>
    return (
        f'<!doctype html><html lang="{lang}"{direction}><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="color-scheme" content="light dark"><meta name="supported-color-schemes" content="light dark">'
        f"<title>{escape(title)}</title><style>{DARK_CSS}</style></head>"
        f'<body class="canvas"{direction} style="margin:0;padding:0;background-color:{PAPER}">{hidden}{"".join(bands)}</body></html>'
    )


def _link(url: str, text: str, style: str) -> str:
    return f'<a href="{escape(url, quote=True)}" style="{style}">{escape(text)}</a>'


def _sources(st: Story, color: str = GREEN, lang: str = "en") -> str:
    return "".join(_link(s["url"], s["name"], f"color:{color};{_source_link(lang)}") for s in st.sources)


def _section_head(label: str, lang: str = "en") -> str:
    return (f'<div class="ink" style="font-size:13px;font-weight:700{_track(".06em", lang)};color:{INK};'
            f'padding-bottom:12px"><span style="color:{AMBER};font-size:11px">&#9679;</span>&nbsp; {escape(label)}</div>')


def _story(st: Story, lang: str = "en") -> str:
    """Title, summary and source links; shared by the full brief and the update"""
    c = COPY[lang]
    gap = "margin-left:6px" if _rtl(lang) else "margin-right:6px"
    is_update = st.status == "update" and st.previous_title
    # Arabic needs a real space after the label: without one, «تحديث» and the headline are one word to the
    # browser, and the «ث» takes its joining form, reaching for the first letter of the headline
    space = " " if _rtl(lang) else ""
    tag = (f'<span class="tagc" style="color:{GREEN};font-size:13px;{gap}">{c["update_tag"]}</span>{space}'
           if is_update else "")
    earlier = (f'<div class="muted" style="font-size:13px;color:{MUTED};padding-top:3px">'
               f'{c["earlier"]} {escape(st.previous_title)}</div>' if is_update else "")
    flag = (f'<span class="muted" style="color:{MUTED};font-size:12px">{c["single_source"]}</span>'
            if st.single_source else "")
    return (
        f'<div class="ink" style="font-size:18px;font-weight:700;line-height:{_lh(1.3, lang)};color:{INK}">{tag}{escape(st.title)}</div>'
        f"{earlier}"
        f'<div class="ink" style="font-size:16px;line-height:{_lh(1.5, lang)};color:{INK};padding-top:5px">{escape(st.summary)}</div>'
        f'<div class="link" style="font-size:13px">{_sources(st, lang=lang)}{flag}</div>'
    )


def _rule() -> str:
    return f'<div class="rule" style="border-top:1px solid {RULE};font-size:0;line-height:0;margin-bottom:14px">&nbsp;</div>'


def _footer(*lines: str, lang: str = "en") -> str:
    text = "".join(f'<div class="muted" style="font-size:12px;line-height:{_lh(1.5, lang)};color:{MUTED}">{escape(x)}</div>'
                   for x in lines)
    c = COPY[lang]
    unsubscribe = (f'<div class="muted" style="font-size:12px;line-height:{_lh(1.5, lang)};color:{MUTED};padding-top:8px">'
                   f'{c["why"]} '
                   f'{_link(UNSUBSCRIBE_URL, c["unsubscribe"], "color:inherit;text-decoration:underline")}</div>')
    return _band(_rule() + text + unsubscribe, padding="24px 28px 32px", lang=lang)


def _update_item(n: int, it: UpdateItem, lang: str = "en") -> str:
    direction = ' dir="rtl"' if _rtl(lang) else ""   # the number column goes to the right
    # Each Arabic cell carries its own direction and alignment, as attributes and inline style:
    # clients drop dir on nested tables and reset text-align inside them, which left the text flush left
    cell = ' dir="rtl" align="right"' if _rtl(lang) else ""
    rtl = "direction:rtl;text-align:right;" if _rtl(lang) else ""
    return (
        f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0"{direction}><tr>'
        f'<td class="num" width="8%" valign="top"{cell} style="{rtl}font-size:22px;font-weight:700;line-height:1.2;color:{GREEN}">{n}</td>'
        f'<td valign="top"{cell} style="{rtl}padding-bottom:6px">'
        f'<div class="muted" style="font-size:12px;font-weight:700{_track(".08em", lang)};color:{MUTED};padding-bottom:3px">'
        f"{escape(_caps(it.label, lang))}</div>{_story(it.story, lang)}</td></tr></table>"
    )


def _references(refs: list[dict]) -> str:
    """The "Based on" list under an analysis: each story title with its source links"""
    rows = "".join(
        f'<div class="ink" style="font-size:14px;line-height:1.4;color:{INK};padding-top:8px">{escape(r["title"])}</div>'
        '<div class="link" style="font-size:13px">'
        + "".join(_link(s["url"], s["name"], _LINK_ON_PAPER) for s in r["sources"]) + "</div>"
        for r in refs)
    return (_rule() + f'<div class="muted" style="font-size:12px;font-weight:700;letter-spacing:.08em;color:{MUTED};'
            f'padding-top:14px">BASED ON THIS WEEK\'S STORIES</div>{rows}') if refs else ""


def _analysis(sec: WeeklySection) -> str:
    a = sec.analysis
    body = "".join(f'<p class="ink" style="margin:0 0 14px;font-size:16px;line-height:1.6;color:{INK}">'
                   f"{escape(p)}</p>" for p in a.paragraphs)
    return _band(
        _section_head(sec.label)
        + f'<div class="ink" style="font-size:22px;font-weight:700;line-height:1.25;color:{INK};padding-bottom:12px">'
          f"{escape(a.title)}</div>{body}{_references(a.references)}",
        padding="28px 28px 22px")


def build_summary_digest(sections: list[Section], tz: str, fallback_note: bool = True,
                         lead: Lead | None = None, curiosity: Curiosity | None = None,
                         lang: str = "en") -> Digest:
    c = COPY[lang]
    now = datetime.now(ZoneInfo(tz))
    slot = slot_label(now)
    edition = c["edition"][(slot, "brief")]
    recorded = [s for s in sections if s.count() or s.dropped]   # payload also keeps repeat-only sections
    sections = [s for s in sections if s.count()]
    total = sum(s.count() for s in sections) + (1 if lead else 0)
    # The top story sells the email in the inbox; without summaries, keep the plain subject
    top = lead.story.title if lead else next((st.title for s in sections for st in s.stories), None)
    if top:
        subject = f"🗞 {top}"
    else:
        subject = f"🗞 {edition} · {_date(now, lang)} — " + (_count(total, lang) if total else c["nothing_new_subject"])
    # Preview text: the first story of the next sections, shown by inboxes after the subject
    teaser = " · ".join([s.stories[0].title for s in sections if s.stories and s.stories[0].title != top][:3])

    bands = [_header(edition, f"{_date(now, lang)} · {_count(total, lang)}", lang)]
    t = [f"{edition} — {_date(now, lang, long=True)}", ""]

    if not sections and not lead:
        bands.append(_band(f'<div class="ink" style="font-size:16px;color:{INK};padding:16px 0">'
                           f'{c["nothing_new"]}</div>', lang=lang))
        t.append(c["nothing_new"])

    if lead:
        st = lead.story
        body = f"color:{ON_GREEN};font-size:16px;line-height:{_lh(1.55, lang)};padding-top:10px"
        bands.append(_band(
            f'<div style="color:{KICKER};font-size:12px;font-weight:700{_track(".08em", lang)}">'
            f"{c['top_story']} · {escape(_caps(lead.label, lang))}</div>"
            f'<div style="color:{ON_GREEN};font-size:25px;font-weight:700;line-height:{_lh(1.22, lang)};padding-top:8px">'
            f"{escape(st.title)}</div>"
            f'<div style="{body}">{escape(st.summary)}</div>'
            f'<div style="font-size:13px;padding-top:2px">{_sources(st, ON_GREEN, lang)}</div>',
            bg=GREEN, cls="lead", padding="24px 28px 12px", lang=lang,
        ))
        t += [c["top_story"], "", f"* {st.title}", f"  {st.summary}"]
        t += [f"  - {s['name']}: {s['url']}" for s in st.sources]
        t.append("")

    for sec in sections:
        parts = [_section_head(sec.label, lang)]
        t += [_caps(sec.label, lang), ""]

        if sec.is_fallback:
            if fallback_note:
                parts.append(f'<div class="muted" style="font-size:12px;color:{MUTED};padding-bottom:8px">'
                             f'{c["headlines_only"]}</div>')
            for r in sec.headlines:
                parts.append(
                    f'<div class="link" style="font-size:16px;line-height:{_lh(1.4, lang)};padding-bottom:10px">'
                    f'{_link(r["url"], r["title"], _HEADLINE_LINK)} '
                    f'<span class="muted" style="color:{MUTED};font-size:12px">{escape(r["source"])}</span></div>'
                )
                t.append(f"- {r['title']} ({r['source']})\n  {r['url']}")
            t.append("")
        else:
            parts.append(_rule().join(_story(st, lang) for st in sec.stories))
            for st in sec.stories:
                is_update = st.status == "update" and st.previous_title
                t.append(f"* [{c['update_tag']}] {st.title}" if is_update else f"* {st.title}")
                if is_update:
                    t.append(f"  {c['earlier']} {st.previous_title}")
                t.append(f"  {st.summary}")
                for s in st.sources:
                    t.append(f"  - {s['name']}: {s['url']}")
                if st.single_source:
                    t.append(f"  ({c['single_source']})")
                t.append("")
        bands.append(_band("".join(parts), padding="26px 28px 20px", lang=lang))

    if curiosity:
        bands.append(_band(
            _section_head(c["did_you_know"], lang)
            + f'<div class="ink" style="font-size:18px;font-weight:700;line-height:{_lh(1.3, lang)};color:{INK}">'
              f"{escape(curiosity.title)}</div>"
              f'<div class="ink" style="font-size:16px;line-height:{_lh(1.5, lang)};color:{INK};padding-top:4px">'
              f"{escape(curiosity.text)}</div>"
              f'<div class="link" style="font-size:13px">'
              f'{_link(curiosity.url, c["learn_more"], f"color:{GREEN};{_source_link(lang)}")}'
              f'<span class="muted" style="color:{MUTED};font-size:12px">'
              f'{c["general_knowledge"]}</span></div>',
            bg=ASIDE, cls="aside", padding="24px 28px 22px", lang=lang,
        ))
        t += [_caps(c["did_you_know"], lang), "", f"* {curiosity.title}", f"  {curiosity.text}",
              f"  {c['learn_more']}: {curiosity.url}", f"  ({c['general_knowledge']})", ""]

    bands.append(_footer(c["ai_note"], lang=lang))
    html = _page(f"Khabar · {edition}", teaser, bands, lang)

    payload = {
        "generated_at": now.isoformat(),
        "slot": slot.lower(),
        "sections": [
            {
                "category": s.key,
                "label": s.label,
                "mode": "headlines" if s.is_fallback else "summary",
                "stories": [st.to_dict() for st in s.stories]
                if not s.is_fallback
                else [{"title": r["title"], "sources": [{"name": r["source"], "url": r["url"]}]}
                      for r in s.headlines],
                "dropped": [{"title": st.title, "repeat_of": st.previous_title} for st in s.dropped],
            }
            for s in recorded
        ],
    }
    if lead:
        payload["lead"] = {**lead.story.to_dict(), "category": lead.key, "label": lead.label}
    if curiosity:
        payload["curiosity"] = curiosity.to_dict()
    t += ["", _unsubscribe_text(lang)]
    return Digest(subject=subject, html=html, text="\n".join(t), payload=payload)


def build_update_digest(items: list[UpdateItem], tz: str, lang: str = "en") -> Digest:
    """The short mid-day email: the few stories that could not wait for the full brief, in importance order"""
    c = COPY[lang]
    now = datetime.now(ZoneInfo(tz))
    slot = slot_label(now)
    edition = c["edition"][(slot, "update")]
    subject = f"⚡ {items[0].story.title}"
    teaser = " · ".join(it.story.title for it in items[1:3])

    intro = c["update_intro"].get(len(items), c["update_intro_other"])
    bands = [
        _header(edition, f"{_date(now, lang)} · {_count(len(items), lang)}", lang),
        _band(f'<div class="muted" style="font-size:15px;color:{MUTED};padding-bottom:14px">'
              f"{intro}</div>{_rule()}", padding="16px 28px 0", lang=lang),
        _band("".join(_update_item(n, it, lang) for n, it in enumerate(items, start=1)),
              padding="4px 28px 0", lang=lang),
        _footer(c["full_brief_tonight"], c["ai_note"], lang=lang),
    ]
    t = [f"{edition} — {_date(now, lang, long=True)}", ""]

    for n, it in enumerate(items, start=1):
        st = it.story
        is_update = st.status == "update" and st.previous_title
        t.append(f"{n}. [{c['update_tag']}] {st.title}" if is_update else f"{n}. {st.title}")
        t.append(f"   {it.label}")
        if is_update:
            t.append(f"   {c['earlier']} {st.previous_title}")
        t.append(f"   {st.summary}")
        t += [f"   - {s['name']}: {s['url']}" for s in st.sources]
        if st.single_source:
            t.append(f"   ({c['single_source']})")
        t.append("")

    t.append(c["full_brief_tonight"])

    sections: dict[str, dict] = {}   # same payload shape as a full brief, so history code reads both
    for it in items:
        sec = sections.setdefault(it.key, {"category": it.key, "label": it.label, "mode": "summary",
                                           "stories": [], "dropped": []})
        sec["stories"].append(it.story.to_dict())
    payload = {"generated_at": now.isoformat(), "slot": slot.lower(), "sections": list(sections.values())}
    html = _page(f"Khabar · {edition}", teaser, bands, lang)
    t += ["", _unsubscribe_text(lang)]
    return Digest(subject=subject, html=html, text="\n".join(t), payload=payload)


WEEKLY_NOTE = ("Analysis written by AI from the stories in this week's briefs. Events come from the linked "
               "sources; the reasoning and scenarios are the model's own, not established fact.")


def build_weekly_digest(sections: list[WeeklySection], tz: str, overview: Overview | None = None) -> Digest:
    """The Sunday "Khabar Artificial Expert": an opening paragraph, then one expert analysis per section"""
    now = datetime.now(ZoneInfo(tz))
    start = now - timedelta(days=6)                       # the 7 days the analysis covers, today included
    week = f"{start:%d %b} – {now:%d %b}"
    subject = f"🧠 {overview.subject}" if overview else f"🧠 Khabar Artificial Expert · week of {start:%d %b}"
    teaser = " · ".join(f"{s.label}: {s.analysis.title}" for s in sections[:3])

    bands = [_header("Khabar Artificial Expert", f"Week of {week} · {len(sections)} sections")]
    t = [f"Khabar Artificial Expert — week of {week}", ""]
    if overview:
        bands.append(_band(
            f'<div style="color:{KICKER};font-size:12px;font-weight:700;letter-spacing:.08em">THE WEEK IN ONE PARAGRAPH</div>'
            f'<div style="color:{ON_GREEN};font-size:17px;line-height:1.6;padding:10px 0 4px">{escape(overview.intro)}</div>',
            bg=GREEN, cls="lead", padding="24px 28px 22px"))
        t += ["THE WEEK IN ONE PARAGRAPH", "", overview.intro, ""]

    for sec in sections:
        a = sec.analysis
        bands.append(_analysis(sec))
        t += [sec.label.upper(), "", a.title, ""]
        t += [p + "\n" for p in a.paragraphs]
        if a.references:
            t.append("Based on this week's stories:")
            for r in a.references:
                t.append(f"* {r['title']}")
                t += [f"  - {s['name']}: {s['url']}" for s in r["sources"]]
            t.append("")

    bands.append(_footer(WEEKLY_NOTE))
    t.append(WEEKLY_NOTE)
    payload = {"generated_at": now.isoformat(),
               "sections": [{"category": s.key, "label": s.label, "analysis": s.analysis.to_dict()} for s in sections]}
    if overview:
        payload["overview"] = {"intro": overview.intro, "subject": overview.subject}
    t += ["", UNSUBSCRIBE_TEXT]
    return Digest(subject=subject, html=_page("Khabar · Artificial Expert", teaser, bands),
                  text="\n".join(t), payload=payload)


def personalize(digest: Digest, unsubscribe_url: str) -> Digest:
    """One recipient's copy, with their own unsubscribe link in place of the placeholder.
    The HTML needs the escaped form: the URL's & must be written &amp; inside href"""
    return replace(digest,
                   html=digest.html.replace(UNSUBSCRIBE_URL, escape(unsubscribe_url, quote=True)),
                   text=digest.text.replace(UNSUBSCRIBE_URL, unsubscribe_url))


def build_headlines(rows: list[dict], categories: dict[str, str], tz: str) -> Digest:
    """Raw headlines grouped by category. Kept for `run-headlines` and as a debugging tool"""
    by_cat: dict[str, list[dict]] = {}
    for r in rows:
        by_cat.setdefault(r["category"], []).append(r)
    sections = [Section(key=k, label=label, headlines=by_cat[k]) for k, label in categories.items() if by_cat.get(k)]
    return build_summary_digest(sections, tz, fallback_note=False)
