<div align="center">

# Khabar

**The news, read for you. Three short briefs a day, and one expert analysis every Sunday.**

**[Try it: khabar.khabar-news.workers.dev](https://khabar.khabar-news.workers.dev)** · free · English and Arabic

https://github.com/user-attachments/assets/b5349c86-bb4c-45bf-ba60-c9dfa734c3f6

</div>

---

Khabar (خبر, "news") reads 33 trusted outlets in English, French and Arabic, merges the stories that cover the same event, and emails you a short brief with a link to every source.

On Sundays, the **Khabar Artificial Expert** goes further: it rereads everything Khabar sent that week, analyze it and explains it to you.

No app, no feed, no scrolling. Sign up on the site, confirm your email, and the briefs come to your inbox.

## What lands in your inbox

| When (UTC) | Email | What's inside |
|---|---|---|
| 07:00 | **Morning brief** | The top story, then every topic summarized, with sources |
| 16:00 | **Afternoon update** | Only what's new since the morning, skipped on quiet days |
| 20:00 | **Evening brief** | The full brief again, without repeating the morning's stories |
| Sunday 20:30 | **🧠 Khabar Artificial Expert** | The week analysed, topic by topic |

### The daily briefs
- **Six topics:** Geopolitics · Morocco · Economy · Tech & AI · Software Engineering · Science & Engineering
- **One event, one story.** When five outlets cover the same thing, you read it once, with all five links.
- **Facts only from the articles.** Stories backed by a single outlet are marked *single source*.
- **No repeats.** A story sent in the last 48 hours comes back only if something changed, and then it's tagged **Update**.
- **Did you know?** One curious find to end on.

### The Khabar Artificial Expert

https://github.com/user-attachments/assets/0b1848c3-52bc-47de-9f69-884f73b15fb0

Once a week, an AI analyst takes each topic and writes 300 to 400 words on **what is happening**, **why**, and **what could come next**. It opens with the week in one paragraph and ends each topic with the briefs it relied on. It is free to reason, but **it can't invent events**: every fact comes from stories Khabar already sent.

## How it works

```
Daily    33 RSS feeds ─► rank by source trust and recency ─► read the article leads
                     ─► Gemini groups and summarizes each topic ─► one email per subscriber

Sunday   the week's sent stories ─► one analysis per topic (Groq) ─► email

Signup   landing page ─► API ─► confirmation email ─► subscribed
```

## Engineering highlights

- **Links can't be made up.** The model returns story numbers, never URLs; Khabar maps them back to the real articles.
- **It degrades instead of failing.** If a topic's AI call fails, that topic falls back to headlines and the email still goes out.
- **Safe signup.** Double opt-in with hashed, expiring tokens, rate limits, a honeypot, and one-click unsubscribe (RFC 8058).
- **Privacy.** Rate-limit data is stored as HMAC hashes, and logs show counts, never addresses.
- **Free to run.** Neon, Render, Cloudflare and GitHub Actions, with a Cloudflare Worker that starts each run on time.
- **Tested.** 350 tests, run by a Jenkins pipeline.

## Stack

Python · FastAPI · PostgreSQL · React · TypeScript · Tailwind · Gemini · Groq · Gmail API · GitHub Actions · Cloudflare · Render · Docker · Jenkins

## Run it locally

You need Docker, Python 3.12, a Gmail account, and two free API keys: [Gemini](https://aistudio.google.com) for the daily briefs and [Groq](https://console.groq.com) for the Sunday analysis. Every setting is documented in [`.env.example`](.env.example).

**The digest**

```bash
git clone https://github.com/Mainich-Mohamed/Khabar.git
cd Khabar
cp .env.example .env                          # fill in Gmail, GEMINI_API_KEY, WEEKLY_API_KEY
docker compose up -d db

docker compose run --rm app check-feeds       # are all the feeds reachable?
docker compose run --rm app preview           # build a brief into preview.html, send nothing
docker compose run --rm app preview-weekly    # build the Sunday analysis, send nothing
```

Sending a real brief (`run`) also needs `HMAC_SECRET` and `PUBLIC_API_URL`, because each email carries an unsubscribe link to the API.

**The signup API and the site**

```bash
pip install -r requirements.txt
uvicorn app.api:app --reload                  # http://localhost:8000, needs HMAC_SECRET in .env

cd site
npm install
VITE_API_URL=http://localhost:8000 npm run dev    # http://localhost:5173
```

**The tests**

```bash
pip install -r requirements-dev.txt
pytest                                        # integration tests run when TEST_DATABASE_URL is set
```

## Deploy your own

Khabar runs for free: **Neon** for the database, **Render** for the signup API, **Cloudflare** for the site and the run trigger (`deploy/cloudflare/trigger.js`), **GitHub Actions** for the digest, the signup sweep and the backups, and **Healthchecks** to warn about a missed brief. The settings each service needs are listed in [`.env.example`](.env.example). `HMAC_SECRET` must be the same on Render and in GitHub Actions.

## Make it yours

- **Sources and topics:** `config/sources.yaml`. Each feed has a topic, a language and a trust weight.
- **Language and style:** `DIGEST_LANGUAGE`, `DIGEST_VOICE` (`lively` or `plain`), `TIMEZONE`.
- **Models:** `GEMINI_MODEL` for the briefs; `WEEKLY_MODEL` and `WEEKLY_BASE_URL` for the analysis, which works with any OpenAI-compatible API.

## Roadmap

- [x] Daily briefs with deduplication and updates
- [x] Always-on hosting on free tiers
- [x] Khabar Artificial Expert, the Sunday analysis
- [x] Public signup with double opt-in and one-click unsubscribe
- [ ] Mobile app

## Author

Built by **Mohamed Mainich** ([@Mainich-Mohamed](https://github.com/Mainich-Mohamed)).

## License

[MIT](LICENSE) © 2026 Mohamed Mainich
