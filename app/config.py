import os
from dataclasses import dataclass, field

import yaml
from dotenv import load_dotenv

load_dotenv()


@dataclass(frozen=True)
class Settings:
    database_url: str
    smtp_host: str
    smtp_port: int
    smtp_user: str
    smtp_password: str
    email_to: list[str]
    sources_path: str
    max_per_category: int          # headlines mode / fallback
    timezone: str
    digest_language: str
    digest_hours: list[int]
    digest_voice: str              # "lively" or "plain": style of the summaries
    max_stories_per_category: int
    gemini_api_key: str
    gemini_model: str
    gemini_max_input: int          # articles sent per category
    gemini_lead_chars: int
    gemini_interval: float         # seconds between calls (free tier per-minute limit)
    update_lookback_hours: int     # sent stories this recent are compared with new ones (updates/repeats)
    # The Sunday expert analysis runs on an OpenAI-compatible provider (Groq), separate from the daily briefs
    weekly_base_url: str
    weekly_api_key: str
    weekly_model: str
    weekly_interval: float         # seconds between calls: a fresh per-minute token budget for each
    weekly_max_chars: int          # story text sent per section (~4 chars a token), to stay under 8K tokens/min
    # Set all three to send through the Gmail API instead of SMTP (needed on Render's free plan)
    gmail_client_id: str = ""
    gmail_client_secret: str = ""
    gmail_refresh_token: str = ""


def _hours(raw: str) -> list[int]:
    hours = sorted({int(h) for h in raw.split(",") if h.strip()})
    if not hours or any(not 0 <= h <= 23 for h in hours):
        raise ValueError(f"DIGEST_HOURS must be comma-separated hours 0-23, got {raw!r}")
    return hours


def _voice(raw: str) -> str:
    if raw not in ("plain", "lively"):
        raise ValueError(f"DIGEST_VOICE must be plain or lively, got {raw!r}")
    return raw


def get_settings() -> Settings:
    env = lambda k, d="": (os.environ.get(k) or "").strip() or d
    return Settings(
        database_url=env("DATABASE_URL", "postgresql://news:news@localhost:5433/news"),
        smtp_host=env("SMTP_HOST", "smtp.gmail.com"),
        smtp_port=int(env("SMTP_PORT", "587")),
        smtp_user=env("SMTP_USER"),
        smtp_password=env("SMTP_PASSWORD").replace(" ", ""),
        email_to=[e.strip() for e in env("EMAIL_TO").split(",") if e.strip()],
        sources_path=env("SOURCES_PATH", "config/sources.yaml"),
        max_per_category=int(env("MAX_PER_CATEGORY", "8")),
        timezone=env("TIMEZONE", "Africa/Casablanca"),
        digest_language=env("DIGEST_LANGUAGE", "English"),
        digest_hours=_hours(env("DIGEST_HOURS", "7,20")),
        digest_voice=_voice(env("DIGEST_VOICE", "lively")),
        max_stories_per_category=int(env("MAX_STORIES_PER_CATEGORY", "4")),
        gemini_api_key=env("GEMINI_API_KEY"),
        gemini_model=env("GEMINI_MODEL", "gemini-3.5-flash-lite"),
        gemini_max_input=int(env("GEMINI_MAX_INPUT", "25")),
        gemini_lead_chars=int(env("GEMINI_LEAD_CHARS", "900")),
        gemini_interval=float(env("GEMINI_INTERVAL", "7")),
        update_lookback_hours=int(env("UPDATE_LOOKBACK_HOURS", "48")),
        weekly_base_url=env("WEEKLY_BASE_URL", "https://api.groq.com/openai/v1"),
        weekly_api_key=env("WEEKLY_API_KEY"),
        weekly_model=env("WEEKLY_MODEL", "openai/gpt-oss-120b"),
        weekly_interval=float(env("WEEKLY_INTERVAL", "60")),
        weekly_max_chars=int(env("WEEKLY_MAX_CHARS", "16000")),
        gmail_client_id=env("GMAIL_CLIENT_ID"),
        gmail_client_secret=env("GMAIL_CLIENT_SECRET"),
        gmail_refresh_token=env("GMAIL_REFRESH_TOKEN"),
    )


@dataclass(frozen=True)
class Source:
    name: str
    url: str
    category: str
    lang: str = "en"
    weight: float = 0.5


@dataclass(frozen=True)
class SourcesConfig:
    categories: dict[str, str]   # key -> display label, in digest order
    sources: list[Source]
    descriptions: dict[str, str] = field(default_factory=dict)   # key -> what belongs there (story placement)
    labels_ar: dict[str, str] = field(default_factory=dict)      # key -> section name in the Arabic brief

    def weight(self, source_name: str) -> float:
        for s in self.sources:
            if s.name == source_name:
                return s.weight
        return 0.5  # source removed from config since the article was stored

    def description(self, key: str) -> str:
        """What belongs in a category; the label alone when no description is configured"""
        return self.descriptions.get(key) or self.categories[key]

    def label(self, key: str, lang: str = "en") -> str:
        """Section name in the brief's language; the English label when no Arabic one is configured"""
        return (self.labels_ar.get(key) if lang == "ar" else None) or self.categories.get(key, key)


def load_sources(path: str) -> SourcesConfig:
    with open(path, encoding="utf-8") as f:
        raw = yaml.safe_load(f)
    categories = dict(raw["categories"])
    sources = [Source(**s) for s in raw["sources"]]
    unknown = {s.category for s in sources} - categories.keys()
    if unknown:
        raise ValueError(f"sources.yaml uses undeclared categories: {unknown}")
    descriptions = dict(raw.get("descriptions") or {})
    stray = descriptions.keys() - categories.keys()
    if stray:
        raise ValueError(f"sources.yaml describes undeclared categories: {stray}")
    labels_ar = dict(raw.get("labels_ar") or {})
    stray = labels_ar.keys() - categories.keys()
    if stray:
        raise ValueError(f"sources.yaml names undeclared categories in labels_ar: {stray}")
    return SourcesConfig(categories=categories, sources=sources, descriptions=descriptions, labels_ar=labels_ar)

@dataclass(frozen=True)
class ApiSettings:
    """Only the signup API reads these, so the digest runs don't need them"""
    hmac_secret: str       # signs unsubscribe links and hashes IPs/emails: changing it breaks old links
    public_api_url: str    # where the links in signup emails point, no trailing slash
    site_origin: str       # the only website allowed to call /signup from a browser


def get_api_settings() -> ApiSettings:
    env = lambda k, d="": (os.environ.get(k) or "").strip() or d
    s = ApiSettings(
        hmac_secret=env("HMAC_SECRET"),
        public_api_url=env("PUBLIC_API_URL", "http://localhost:8000").rstrip("/"),
        site_origin=env("SITE_ORIGIN", "http://localhost:5173").rstrip("/"),
    )
    if len(s.hmac_secret) < 32:
        raise RuntimeError("HMAC_SECRET must be at least 32 characters. Generate one with: "
                           "python -c \"import secrets; print(secrets.token_urlsafe(48))\"")
    return s
