<div align="center">

# Surfaced

**Tech news, surfaced.**
Every hour, Surfaced reads ~300 tech sources, merges the same story from every outlet into one, and ranks
what's actually trending. One tab instead of twenty.

[**Website**](https://surfaced.com.tr) ·
[**Live ranking**](https://surfaced.com.tr/pool) ·
[**iPhone app**](https://apps.apple.com/app/surfaced/id6835483334) ·
Android: coming soon

![Surfaced landing page](images/landing.png)

</div>

> **About this repository.** This is the public overview of Surfaced: what it does, how it works and how
> it's built. The source code is kept private. Questions, ideas and bug reports are welcome in
> [Issues](../../issues).

---

## Why Surfaced exists

Keeping up with tech and AI means opening dozens of sites every day: company newsrooms, tech media,
Hacker News, Product Hunt, GitHub. The same launch shows up ten times with ten different headlines, and
it's hard to tell a big story from noise.

Surfaced does that legwork for you:

- **One story, one card.** When TechCrunch, The Verge and Hacker News cover the same thing, you see it
  once, marked "on 3 sources", with links to every outlet.
- **Ranked by what's actually trending.** Engagement, how many publishers picked it up, whether it's an
  official launch, and how fresh it is.
- **Built for tech.** Politics, sports and celebrity news are left out by default. Jump straight to AI,
  Launches, Official newsrooms, Show HN, GitHub, Hardware, Mobile, Security, Startups or Türkiye.
- **English and Turkish.** Sources in both languages, with Turkish-aware text matching (İ/ı, ş, ğ…).
- **Always credited.** Headlines and excerpts belong to their publishers. Every story links to the
  original article.

## Features

### Website: [surfaced.com.tr](https://surfaced.com.tr)

| | |
| --- | --- |
| **Trending now** | The biggest stories of the last 24 hours, at a glance. |
| **All stories** | The full ranked list. Filter by category, tag, company, language, source and time window (6 h to 30 days). Sort by trending, newest or number of sources. |
| **Quick views** | AI · Launches · Official · Show HN · GitHub · Hardware · Mobile · Security · Startups · Türkiye |
| **GitHub quick view** | Trending repositories with their description, language and stars. |
| **Free account** | Save stories and turn them into ready-to-post drafts for X, LinkedIn or a blog, in English or Turkish. Sign in with email or Google. |

### App: [Surfaced for iPhone](https://apps.apple.com/app/surfaced/id6835483334)

- **For you, Trending and Latest** feeds, plus "new stories" alerts when the ranking refreshes.
- **Follow** categories, companies and tags. Stories you've already read sink.
- **Discover and search** across the last 30 days.
- **React, comment and save.** Report and block tools keep the comments civil.
- **Push notifications and emails** in your language (English or Turkish).
- Android is on its way to Google Play.

### Agent skills: [`skills/`](skills/)

Two free skills that give an AI agent (Claude Code, or any agent that reads `SKILL.md`) a live, ranked
view of tech and AI news:
[`surfaced-tech-pool`](skills/surfaced-tech-pool/) reads the Surfaced pool, and
[`tech-trend-radar`](skills/tech-trend-radar/) works on its own from public feeds, Google News and
Hacker News. Copy one into `~/.claude/skills/` and ask "what's trending in AI today?".

## How it works

```
     ~300 sources                         Surfaced                                you
 ───────────────────     ┌──────────────────────────────────────────┐     ─────────────────
 Company newsrooms       │  Worker (every hour)                     │
 (OpenAI, Google,        │   1. Collect   new items from every feed │
  Apple, NVIDIA,    ───▶ │   2. Clean     canonical URLs, titles    │
  Microsoft…)            │   3. Merge     same story → one topic    │
 Tech & AI media         │   4. Label     category, tags, language  │
 Hacker News, Lobsters   │   5. Rank      score × freshness         │
 Product Hunt, GitHub    │                     │                    │
 Hugging Face, Dev.to    │                     ▼                    │
 Mastodon, Lemmy         │               PostgreSQL                 │
 Google Trends           │                     │                    │
 Turkish tech media      │                     ▼                    │      website
                         │  Web app + JSON API  ────────────────────┼────▶ iPhone app
                         └──────────────────────────────────────────┘      email & push
```

### 1. Collect

Every hour a background worker reads every enabled source: RSS and Atom feeds, plus the public APIs of
Hacker News, GitHub, Hugging Face, Dev.to, Mastodon, Lemmy, Wikipedia and Google Trends. Only official
feeds and public APIs are used, with no scraping of sites that don't allow it. One failing source never
breaks a run. It's recorded and skipped, and everything else still comes in.

### 2. Clean

Each article gets a canonical URL (tracking parameters, `www.` and trailing slashes removed) and a
normalized title (lowercased with Turkish rules, accents folded). It keeps its real **publish date**,
**language**, **tags** and, where the publisher allows it, its image and excerpt.

Tags come from everything the feed says about an article: RSS categories, `dc:subject`, media keywords,
the section in the article URL and more. They're then normalized across spellings and languages, so
`Artificial Intelligence`, `yapay zekâ` and `cs.AI` all become `ai`.

### 3. Merge

New articles join an existing topic when they share a URL, or when their titles are similar enough
(trigram similarity) to a topic from the last 72 hours. Otherwise they start a new topic. That's how
"OpenAI launches X" from five outlets becomes a single story "on 5 sources".

### 4. Label

A bilingual keyword classifier gives each topic one main category: AI, Startups, Mobile, Hardware,
Gaming, Security, Software, Science & Space, Auto & EV, Aviation & Defense or Social & Media. Non-tech
categories (Politics, Sports, Entertainment…) are kept out of the tech views. Feed tags count most,
then the title, then the summary.

### 5. Rank

```
score = (engagement + cross-source bonus + keyword boost + launch boost) × freshness
```

| Part | What it means |
| --- | --- |
| **Engagement** | How the story performs within its own source (Hacker News points, trend traffic, stars…), weighted per source |
| **Cross-source bonus** | More publishers covering it means a higher score |
| **Keyword boost** | Stories about the subjects Surfaced focuses on (AI, LLMs, startups…) |
| **Launch boost** | Product launches and official announcements |
| **Freshness** | The score halves every 24 hours after the story was **published**, so an old article found late doesn't count as new |

Every part is stored, so the ranking can always be explained.

## Tech stack

| Layer | Choice |
| --- | --- |
| Language | TypeScript, end to end |
| Web | Next.js (App Router), React, Tailwind CSS, shadcn/ui |
| Data | PostgreSQL with `pg_trgm`, Drizzle ORM |
| Background jobs | A Node.js worker with cron scheduling. Postgres doubles as the job queue (`FOR UPDATE SKIP LOCKED`), so there's no extra queue service |
| Mobile | Expo / React Native app on a versioned JSON API |
| Auth | Email + password with confirmation links, Sign in with Google, Sign in with Apple |
| Infrastructure | Docker Compose on a single VPS, images built by GitHub Actions, Cloudflare in front |
| Quality | Vitest unit tests on recorded fixtures (no network), ESLint, strict TypeScript |

A few design decisions:

- **One small server.** Web app, worker and database run as containers on one VPS. Postgres handles
  storage, search (trigram similarity) and the job queue.
- **The web app never collects.** It reads data and queues jobs. All heavy work happens in the worker,
  so the site stays fast.
- **Explainable, tunable rules.** Scoring weights and category keywords are plain code, not a black box.
- **Every failure is visible.** Each collection run records what every source returned and any errors.
- **Publishers first.** Only their own feed text and images, always credited and linked. Nothing older
  than 90 days is shown.

## SEO and AI-friendliness

The website is built to be found and cited:

- Server-rendered pages with canonical URLs, a sitemap and generated Open Graph images.
- Structured data (Organization, WebSite with search, MobileApplication, FAQ).
- [`/llms.txt`](https://surfaced.com.tr/llms.txt), a plain-text guide for AI assistants. Search
  engines and AI crawlers are welcome in `robots.txt`.
- Security headers (HSTS, frame protection, a strict referrer policy).

## Roadmap

- [x] Hourly collection from ~300 sources, merging and ranking
- [x] Public website with filters and quick views
- [x] Accounts, saved stories and post drafts
- [x] iPhone app with follows, comments, reactions and push notifications
- [x] Sign in with Google and Apple
- [x] English and Turkish
- [x] Agent skills for Claude Code and other agents
- [ ] Android app on Google Play
- [ ] More sources (Reddit, YouTube trending)

## Contact

- Website: [surfaced.com.tr](https://surfaced.com.tr) ([contact page](https://surfaced.com.tr/contact))
- Bugs and ideas: [open an issue](../../issues)

---

<sub>Headlines, excerpts and images shown in Surfaced belong to their publishers and link back to the
original articles. "App Store" is a trademark of Apple Inc.; "Google Play" is a trademark of Google LLC.</sub>
