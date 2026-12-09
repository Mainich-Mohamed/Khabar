"""The digest run: ingest -> select -> extract -> summarize -> email -> store"""
import logging
import os
from dataclasses import dataclass, field, replace
from datetime import datetime, timezone

from app import db
from app.config import Settings, SourcesConfig, get_api_settings, load_sources
from app.delivery import Delivery, send_to_subscribers
from app.digest import (Digest, Lead, Section, UpdateItem, WeeklySection, build_summary_digest, build_update_digest,
                        build_weekly_digest)
from app.emailer import Emailer, make_mailer
from app.extract import extract_leads
from app.ingest import ingest_all
from app.llm import (Curiosity, LLMError, Placement, QuotaExhausted, Story, Summarizer, Usage, fit_week_stories,
                     make_summarizer, make_weekly_summarizer)

log = logging.getLogger(__name__)

UPDATE_PER_CATEGORY = 8    # articles per category fed to the update (lead extraction is the slow part)
UPDATE_POOL = 40           # best articles across categories sent to the model
MAX_UPDATE_STORIES = 5
MIN_UPDATE_STORIES = 2     # fewer than this and no email goes out
WEEKLY_MIN_STORIES = 3     # a section with fewer stories this week gets no analysis
WEEKLY_GUARD_HOURS = 20    # a weekly analysis sent this recently blocks another one


@dataclass
class Prepared:
    cfg: SourcesConfig
    unsent: list[dict]                    # every unsent article in the window
    candidates: dict[str, list[dict]]     # category -> ranked articles (lead extracted)
    new_articles: int
    errors: list[str]
    previous: dict[str, list[dict]] = field(default_factory=dict)   # category -> stories sent recently
    curiosities: list[dict] = field(default_factory=list)           # recent "Did you know?" items: title, topic


@dataclass
class RunResult:
    digest: Digest | None                 # None: an update with too little news, nothing was sent
    new_articles: int
    considered: int
    usage: Usage
    errors: list[str]
    arabic: Digest | None = None          # the Arabic copy: built by a preview, or sent


def make_emailer(s: Settings) -> Emailer:
    return Emailer(s.smtp_host, s.smtp_port, s.smtp_user, s.smtp_password, s.email_to)


def make_delivery(s: Settings, lang: str = "en") -> Delivery:
    """Digests go to the active subscribers of one brief language, each with an unsubscribe link in it.
    Checked before any LLM call: without these settings the unsubscribe links couldn't work"""
    if not (os.environ.get("PUBLIC_API_URL") or "").strip():
        raise RuntimeError("PUBLIC_API_URL is not set: the unsubscribe links would lead nowhere")
    a = get_api_settings()          # also refuses a missing or short HMAC_SECRET
    return Delivery(make_mailer(s), a.hmac_secret, a.public_api_url, lang=lang)


def _deliver(s: Settings, delivery: Delivery, digest: Digest) -> int:
    """The list comes from its own short connection and the sends run with none open: Neon closes
    a connection idle for ~5 min, and one send per subscriber can take minutes"""
    with db.connect(s.database_url) as conn:
        subscribers = db.fetch_active_subscribers(conn, delivery.lang)
    return send_to_subscribers(delivery, digest, subscribers)


def rank(articles: list[dict], cfg: SourcesConfig) -> list[dict]:
    """Trusted and recent first. Step 3 will add 'number of outlets covering it'"""
    now = datetime.now(timezone.utc)

    def score(a: dict) -> float:
        hours_old = max((now - a["published_at"]).total_seconds() / 3600, 0)
        return cfg.weight(a["source"]) / (1 + hours_old / 12)

    return sorted(articles, key=score, reverse=True)


def prepare(conn, s: Settings, cap: int) -> Prepared:
    cfg = load_sources(s.sources_path)
    new, errors = ingest_all(conn, cfg.sources, db.insert_article)
    unsent = db.fetch_all_unsent(conn)
    by_cat: dict[str, list[dict]] = {}
    for a in unsent:
        by_cat.setdefault(a["category"], []).append(a)
    candidates = {k: rank(v, cfg)[:cap] for k, v in by_cat.items()}
    extract_leads(conn, [a for v in candidates.values() for a in v], db.save_lead)
    previous = db.fetch_recent_stories(conn, s.update_lookback_hours)
    curiosities = db.fetch_recent_curiosities(conn)
    return Prepared(cfg, unsent, candidates, new, errors, previous, curiosities)


def summarize_sections(summarizer: Summarizer | None, p: Prepared, s: Settings,
                       errors: list[str]) -> tuple[list[Section], Usage, list[str]]:
    """One LLM call per category; any failure falls back to headlines for that category"""
    usage, sections, fallbacks = Usage(), [], []
    quota_gone = False
    for key, label in p.cfg.categories.items():
        arts = p.candidates.get(key)
        if not arts:
            continue
        try:
            if summarizer is None or quota_gone:
                raise LLMError("no summarizer available")
            stories, u = summarizer.summarize(label, arts, p.previous.get(key))
            usage.add(u)
            shown = [st for st in stories if st.status != "repeat"]
            dropped = [st for st in stories if st.status == "repeat"]
            for st in dropped:
                log.info("Dropped repeat in %s: %r (repeat of %r)", key, st.title, st.previous_title)
            sections.append(Section(key=key, label=label, stories=shown, dropped=dropped))
        except LLMError as exc:
            if isinstance(exc, QuotaExhausted):
                quota_gone = True   # don't burn time retrying the remaining categories
            if summarizer is not None and "no summarizer" not in str(exc):
                errors.append(f"summarize {key}: {exc}")
                log.warning("Summarizing %s failed, using headlines: %s", key, exc)
            fallbacks.append(key)
            sections.append(Section(key=key, label=label, headlines=arts[: s.max_per_category]))
    return sections, usage, fallbacks


def _placeable(sections: list[Section]) -> list[tuple[str, Story]]:
    """Stories the arrange call may move, in brief order. Headline-fallback sections take no part"""
    return [(sec.key, st) for sec in sections for st in sec.stories]


def _merge(into: Story, other: Story) -> None:
    """Fold a duplicate into the story that stays: its text is kept, sources and article ids are pooled"""
    names = {src["name"] for src in into.sources}
    into.sources += [src for src in other.sources if src["name"] not in names]
    into.article_ids += [i for i in other.article_ids if i not in into.article_ids]
    into.single_source = len(into.sources) == 1


def _resolve(flat: list[tuple[str, Story]], placements: list[Placement],
             keep: set[str] = frozenset()) -> list[tuple[str, Story]]:
    """Apply the arrange answer to (key, story) pairs, order kept: duplicates fold into the earlier story,
    the others take their new key. Stories aimed at a key in `keep` stay where they are"""
    out = []
    for i, (key, st) in enumerate(flat):
        root = i
        while placements[root].same_as is not None:     # ends: same_as always points to an earlier story
            root = placements[root].same_as
        if root != i:
            _merge(flat[root][1], st)
            continue
        target = placements[i].category
        out.append((key if target in keep else target, st))
    return out


def _arrange_call(summarizer: Summarizer | None, flat: list[tuple[str, Story]], cfg: SourcesConfig,
                  errors: list[str]) -> tuple[list[Placement] | None, Usage]:
    """The arrange call, or None when skipped (under 2 stories, no LLM) or failed: callers keep what they have"""
    if summarizer is None or len(flat) < 2:
        return None, Usage()
    described = {k: f"{label}: {cfg.description(k)}" for k, label in cfg.categories.items()}
    try:
        return summarizer.arrange(flat, described)
    except LLMError as exc:
        errors.append(f"arrange: {exc}")
        log.warning("Arranging stories failed, keeping them where they are: %s", exc)
        return None, Usage()


def apply_arrangement(sections: list[Section], placements: list[Placement],
                      labels: dict[str, str]) -> list[Section]:
    """Move each story to its section and fold duplicates into the earlier story. Returns the sections in
    config order; a section the stories moved into is created if it had no articles today"""
    by_key = {sec.key: sec for sec in sections}
    fallback = {sec.key for sec in sections if sec.headlines}   # can't mix stories into a headlines-only section
    moved: dict[str, list[Story]] = {}
    for key, st in _resolve(_placeable(sections), placements, keep=fallback):
        moved.setdefault(key, []).append(st)
    result = []
    for key, label in labels.items():
        sec = by_key.get(key)
        if sec is not None:
            sec.stories = moved.get(key, [])
            result.append(sec)
        elif moved.get(key):
            result.append(Section(key=key, label=label, stories=moved[key]))
    return result


def arrange_sections(summarizer: Summarizer | None, sections: list[Section], cfg: SourcesConfig,
                     errors: list[str]) -> tuple[list[Section], Usage]:
    """One call over the whole brief: each story to the section of its subject, duplicates merged.
    Optional: on failure the sections are kept as the per-category calls made them"""
    placements, usage = _arrange_call(summarizer, _placeable(sections), cfg, errors)
    if placements is None:
        return sections, usage
    return apply_arrangement(sections, placements, cfg.categories), usage


def front_page(summarizer: Summarizer | None, sections: list[Section], recent_curiosities: list[dict],
               errors: list[str]) -> tuple[Lead | None, Curiosity | None, Usage]:
    """Top story (moved out of its section) and the closing curiosity.
    Either can be missing: the digest is sent without it"""
    usage, lead, curiosity = Usage(), None, None
    if summarizer is None:
        return lead, curiosity, usage
    candidates = [(sec, i) for sec in sections for i in range(len(sec.stories))]
    if candidates:
        try:
            n, u = summarizer.pick_lead([(sec.label, sec.stories[i]) for sec, i in candidates])
            usage.add(u)
            sec, i = candidates[n]
            lead = Lead(key=sec.key, label=sec.label, story=sec.stories.pop(i))
        except LLMError as exc:
            errors.append(f"top story: {exc}")
            log.warning("Picking the top story failed: %s", exc)
            if isinstance(exc, QuotaExhausted):
                return lead, curiosity, usage
    try:
        curiosity, u = summarizer.curiosity(recent_curiosities)
        usage.add(u)
    except LLMError as exc:
        errors.append(f"curiosity: {exc}")
        log.warning("Curiosity failed: %s", exc)
    return lead, curiosity, usage


def arabic_brief(summarizer: Summarizer, sections: list[Section], lead: Lead | None, curiosity: Curiosity | None,
                 cfg: SourcesConfig, tz: str, errors: list[str]) -> tuple[Digest, Usage]:
    """The finished English brief in Arabic: same stories and links, Arabic text and section names.
    Raises LLMError when the stories can't be rewritten; a failed curiosity is only left out"""
    flat = ([lead.story] if lead else []) + [st for sec in sections for st in sec.stories]
    arabic, usage = summarizer.rewrite_arabic(flat)
    rewritten = iter(arabic)
    ar_lead = Lead(lead.key, cfg.label(lead.key, "ar"), next(rewritten)) if lead else None
    ar_sections = [replace(sec, label=cfg.label(sec.key, "ar"), stories=[next(rewritten) for _ in sec.stories])
                   for sec in sections]        # a headlines-only section keeps its source titles
    ar_curiosity = None
    if curiosity:
        try:
            ar_curiosity, u = summarizer.rewrite_curiosity_arabic(curiosity)
            usage.add(u)
        except LLMError as exc:
            errors.append(f"arabic curiosity: {exc}")
            log.warning("Arabic curiosity left out: %s", exc)
    return build_summary_digest(ar_sections, tz, lead=ar_lead, curiosity=ar_curiosity, lang="ar"), usage


def arabic_update(summarizer: Summarizer, items: list[UpdateItem], cfg: SourcesConfig,
                  tz: str) -> tuple[Digest, Usage]:
    stories, usage = summarizer.rewrite_arabic([it.story for it in items])
    ar_items = [UpdateItem(it.key, cfg.label(it.key, "ar"), st) for it, st in zip(items, stories)]
    return build_update_digest(ar_items, tz, lang="ar"), usage


def run_arabic(s: Settings, build, kind: str, model: str, send: bool, errors: list[str]) -> Digest | None:
    """The Arabic copy of a brief, run after the English one is sent and saved. Never raises: whatever goes
    wrong is recorded in `errors` and the English brief is untouched. A preview (send=False) always builds it,
    so the Arabic can be read before anyone has subscribed"""
    try:
        if send:
            with db.connect(s.database_url) as conn:
                if not db.fetch_active_subscribers(conn, "ar"):
                    log.info("No Arabic subscribers: no Arabic %s built", kind)
                    return None
        digest, usage = build()
        if send:
            _deliver(s, make_delivery(s, "ar"), digest)
            with db.connect(s.database_url) as conn:
                db.save_digest(conn, kind, digest.subject, digest.payload, model,
                               usage.input_tokens, usage.output_tokens, [], "ar")
        return digest
    except Exception as exc:  # noqa: BLE001
        # Our own errors carry no secrets; anything else is named by type only, the Actions logs are public
        reason = str(exc) if isinstance(exc, (LLMError, RuntimeError)) else type(exc).__name__
        errors.append(f"arabic {kind}: {reason}")
        log.warning("Arabic %s skipped, the English one is not affected: %s", kind, reason)
        return None


def _summarizer_or_none(s: Settings) -> Summarizer | None:
    try:
        return make_summarizer(s)
    except LLMError as exc:
        log.warning("%s: every category will fall back to headlines", exc)
        return None


def run_digest(s: Settings, send: bool = True) -> RunResult:
    """send=False builds the digest (LLM calls included) without emailing or marking articles"""
    delivery = make_delivery(s) if send else None   # fail fast on bad email or link config
    summarizer = _summarizer_or_none(s)
    cap = summarizer.max_input if summarizer else s.max_per_category

    with db.connect(s.database_url) as conn:
        db.ensure_schema(conn)
        run_id = db.start_run(conn, "summary" if send else "preview")
        p = prepare(conn, s, cap)

    errors = list(p.errors)
    sections, usage, fallbacks = summarize_sections(summarizer, p, s, errors)
    sections, arrange_usage = arrange_sections(summarizer, sections, p.cfg, errors)
    usage.add(arrange_usage)
    lead, curiosity, front_usage = front_page(summarizer, sections, p.curiosities, errors)
    usage.add(front_usage)
    digest = build_summary_digest(sections, s.timezone, lead=lead, curiosity=curiosity)

    # The first connection would sit idle for minutes during the LLM phase and Neon suspends the
    # compute after ~5 min idle, killing it. Fresh connections from here: if the DB is down we fail before any email
    if send:
        _deliver(s, delivery, digest)
        with db.connect(s.database_url) as conn:
            db.save_digest(conn, "summary", digest.subject, digest.payload,
                           summarizer.label if summarizer else None,
                           usage.input_tokens, usage.output_tokens, fallbacks)
            # Everything in the window was considered; articles below the top-N cut were judged minor
            db.mark_sent(conn, [a["id"] for a in p.unsent])

    # The Arabic copy comes after the English one is sent and marked, so it can never cancel them
    arabic = None
    if summarizer:
        arabic = run_arabic(s, lambda: arabic_brief(summarizer, sections, lead, curiosity, p.cfg, s.timezone, errors),
                            "summary", summarizer.label, send, errors)
    with db.connect(s.database_url) as conn:      # last, so that it records the Arabic errors too
        db.finish_run(conn, run_id, p.new_articles, len(p.unsent), errors)

    log.info("Digest built [%s]: %d articles considered, %d in / %d out tokens, fallbacks=%s",
             summarizer.label if summarizer else "no LLM", len(p.unsent),
             usage.input_tokens, usage.output_tokens, fallbacks or "none")
    return RunResult(digest, p.new_articles, len(p.unsent), usage, errors, arabic)


def run_update(s: Settings, send: bool = True) -> RunResult:
    """The short mid-day email. Only the articles behind the stories it shows are marked as sent, so the
    evening brief still covers the rest. Fewer than MIN_UPDATE_STORIES worth showing: nothing is sent.
    An LLM failure fails the run: for an optional email a headline fallback isn't worth sending"""
    delivery = make_delivery(s) if send else None
    summarizer = make_summarizer(s)   # raises LLMError without an API key

    with db.connect(s.database_url) as conn:
        db.ensure_schema(conn)
        run_id = db.start_run(conn, "update" if send else "update-preview")
        p = prepare(conn, s, UPDATE_PER_CATEGORY)

    pool = rank([a for arts in p.candidates.values() for a in arts], p.cfg)[:UPDATE_POOL]
    previous = [st for stories in p.previous.values() for st in stories]
    stories, usage = summarizer.highlights(pool, previous, MAX_UPDATE_STORIES) if pool else ([], Usage())
    shown = [st for st in stories if st.status != "repeat"]
    category = {a["id"]: a["category"] for a in pool}
    pairs = [(category[st.article_ids[0]], st) for st in shown]        # feed category: the starting point
    placements, arrange_usage = _arrange_call(summarizer, pairs, p.cfg, p.errors)
    usage.add(arrange_usage)
    if placements is not None:
        pairs = _resolve(pairs, placements)

    digest, marked, items = None, [], []
    if len(pairs) >= MIN_UPDATE_STORIES:
        items = [UpdateItem(key, p.cfg.categories.get(key, key), st) for key, st in pairs]
        digest = build_update_digest(items, s.timezone)
        marked = sorted({i for _, st in pairs for i in st.article_ids})
    else:
        log.info("No update sent: %d stories worth showing (minimum %d)", len(pairs), MIN_UPDATE_STORIES)

    # Reconnect: the first connection sat idle during the LLM call (see run_digest)
    if send and digest:
        _deliver(s, delivery, digest)
        with db.connect(s.database_url) as conn:
            db.save_digest(conn, "update", digest.subject, digest.payload, summarizer.label,
                           usage.input_tokens, usage.output_tokens, [])
            db.mark_sent(conn, marked)

    # The Arabic copy comes after the English one is sent and marked, so it can never cancel them
    arabic = None
    if digest:
        arabic = run_arabic(s, lambda: arabic_update(summarizer, items, p.cfg, s.timezone),
                            "update", summarizer.label, send, p.errors)
    with db.connect(s.database_url) as conn:      # last, so that it records the Arabic errors too
        db.finish_run(conn, run_id, p.new_articles, len(marked) if send else 0, p.errors)

    log.info("Update built [%s]: %d articles considered, %d stories shown, %d in / %d out tokens",
             summarizer.label, len(pool), len(pairs), usage.input_tokens, usage.output_tokens)
    return RunResult(digest, p.new_articles, len(pool), usage, list(p.errors), arabic)


def run_weekly(s: Settings, send: bool = True) -> RunResult:
    """The Sunday "Khabar Artificial Expert": one analysis per section from the stories sent this week, with
    WEEKLY_MODEL. Nothing is ingested or marked. A failed section is skipped and a failed overview only
    loses the opening paragraph; if no section succeeds the run fails and nothing is sent"""
    delivery = make_delivery(s) if send else None
    summarizer = make_weekly_summarizer(s)   # raises LLMError without WEEKLY_API_KEY
    cfg = load_sources(s.sources_path)

    with db.connect(s.database_url) as conn:
        db.ensure_schema(conn)
        if send and db.digest_sent_within(conn, "weekly", WEEKLY_GUARD_HOURS):
            log.warning("A weekly analysis was sent in the last %d hours: not sending another", WEEKLY_GUARD_HOURS)
            return RunResult(None, 0, 0, Usage(), [])
        run_id = db.start_run(conn, "weekly" if send else "weekly-preview")
        week = db.fetch_week_stories(conn)

    errors, usage, sections = [], Usage(), []
    for key, label in cfg.categories.items():
        stories = week.get(key, [])
        if len(stories) < WEEKLY_MIN_STORIES:
            log.info("Weekly: skipping %s (%d stories this week)", label, len(stories))
            continue
        kept = fit_week_stories(stories, s.weekly_max_chars)
        if len(kept) < len(stories):
            log.info("Weekly: %s keeps its %d most recent stories of %d (WEEKLY_MAX_CHARS)",
                     label, len(kept), len(stories))
        try:
            analysis, u = summarizer.expert(label, cfg.description(key), kept)
        except LLMError as exc:
            errors.append(f"expert {key}: {exc}")
            log.warning("Weekly analysis of %s failed, skipping the section: %s", label, exc)
            if isinstance(exc, QuotaExhausted):
                break          # every later call would fail the same way
            continue
        usage.add(u)
        sections.append(WeeklySection(key, label, analysis))

    overview = None
    if sections:
        try:
            overview, u = summarizer.overview([(sec.label, sec.analysis) for sec in sections])
            usage.add(u)
        except LLMError as exc:
            errors.append(f"overview: {exc}")
            log.warning("Weekly overview failed, sending without the opening paragraph: %s", exc)

    digest = build_weekly_digest(sections, s.timezone, overview) if sections else None
    considered = sum(len(v) for v in week.values())
    # Reconnect: the first connection sat idle during the LLM calls (see run_digest)
    if send and digest:
        _deliver(s, delivery, digest)
    with db.connect(s.database_url) as conn:
        if send and digest:
            db.save_digest(conn, "weekly", digest.subject, digest.payload, summarizer.label,
                           usage.input_tokens, usage.output_tokens, [])
        db.finish_run(conn, run_id, 0, 0, errors)
    if digest is None:
        raise LLMError(f"no section could be analysed ({'; '.join(errors) or 'too few stories this week'})")

    log.info("Weekly built [%s]: %d stories considered, %d sections, %d in / %d out tokens",
             summarizer.label, considered, len(sections), usage.input_tokens, usage.output_tokens)
    return RunResult(digest, 0, considered, usage, errors)
