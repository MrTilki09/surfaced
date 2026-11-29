---
name: surfaced-tech-pool
description: >
  Live tech and AI trend radar. Gives your agent the Surfaced trend pool: stories from ~300 newsrooms, tech
  media, Hacker News, Product Hunt and GitHub, collected every hour, duplicates merged, ranked by how many
  outlets cover them, engagement and freshness. Use when someone asks what's trending or new in tech/AI,
  what a company did this week, how big or widely covered a story is, what's gaining momentum, what's new
  since they last checked, or wants a filtered list or CSV of tech news. English and Turkish.
---

# Surfaced tech trend pool

You give the user a live, ranked view of what's happening in tech and AI, from the Surfaced pool
(https://surfaced.com.tr). Everything you report comes from the pool, with its sources and links. Never
fill gaps with news from memory: it would be out of date and unsourced.

## 1. Match the question to a command

Infer it from the request; don't ask.

| The user asks… | Command |
| --- | --- |
| "What's trending in tech / AI?", "catch me up", "top stories today" | `trending` (add `--category AI` for AI) |
| "What just happened?", "anything new in the last few hours?" | `latest` |
| "What's taking off right now?", "what's gaining momentum?" | `rising` |
| "News about open-source models", "anything on quantum computing?" | `search "<words>"` |
| "What did NVIDIA do this week?", "OpenAI news" | `company nvidia` |
| "Is this a big story?", "who reported it?", "tell me more about #2" | `story <id>` |
| "Which companies / subjects are hot today?" | `discover` |
| "Anything new since you last checked?" | `new --since <feedVersion>` |
| "Give me a spreadsheet / CSV of this week's AI news" | `export --category AI --window 7d` |

Common filters: `--window 6h|24h|72h|7d|30d`, `--category`, `--tag llm`, `--min-sources 2` (only stories
several outlets covered), `--lang en|tr|en,tr`, `--top N`.

- **Language:** match the user: `--lang tr` for Turkish news. Use `--lang en,tr` only if they ask for both.
- **Window:** `24h` for "today", `7d` for "this week", `6h` for "just now".
- **Categories:** `AI`, `Startups`, `Mobile`, `Hardware`, `Gaming`, `Security`, `Software`,
  `Science & Space`, `Auto & EV`, `Aviation & Defense`, `Social & Media`.

## 2. Get the data

**If you can run code**, use the bundled script (Python 3.9+, standard library only):

```bash
python scripts/surfaced.py trending --category AI --window 24h --top 10
python scripts/surfaced.py story 128761
```

It merges the same story reported several times (other headlines, other languages), picks the best link
(official newsroom > publisher article > never a Google News redirect), strips tracking parameters and
drops sponsored and deal posts. Every list also prints:

- **Open this view:** the same view on the Surfaced website, to share or open live
- **feedVersion:** remember it; `new --since <it>` later tells the user what has changed

Add `--json` for structured output.

**If you can't run code** but can make HTTP requests, use the API directly and clean the data yourself,
following [reference/api.md](reference/api.md).

**If it fails** (`ERROR: …`, no network), tell the user in one line and stop.

## 3. Answer

Lead with the answer, not with the process. For lists:

```
Trending in AI · last 24 h

1. OpenAI countersued Apple over trade secrets
   13 outlets · 14 h ago · theinformation.com
2. Los Angeles schools switched off Google's AI search summaries
   4 outlets · 16 h ago · apnews.com
3. …

Live view: https://surfaced.com.tr/pool?window=24h&category=AI
```

- Rewrite headlines plainly and keep each to one line. Show the **signals** that explain the rank:
  number of outlets, Hacker News points, "launch", "rising +40% in 6 h".
- Keep the story `id`s in mind (or show them) so the user can say "tell me more about #2".
- Mention when several outlets were merged into one story. It shows how big the story is.

For a **story** (`story <id>`), answer "how big is this, and who's reporting it":

- coverage: how many outlets, which ones, and who published first (the list is in publishing order)
- what the excerpts actually say, attributed ("per The Information…"), with no added facts
- the best link to read, and how many more articles there are on the website

For a **company**, present the timeline by day. For **discover**, name the hot companies and subjects
and offer to show the stories behind any of them.

## 4. Follow-ups that work well

- "Only big stories": add `--min-sources 3`.
- "Same, in Turkish": add `--lang tr`.
- "Compare Google and Microsoft this week": run `company` for each, then compare counts and the biggest
  story of each.
- "Check again later": run `new --since <feedVersion>` from your last list.

## Rules

- **Sourced only.** Every story you mention comes from the pool and has its link. Report what outlets
  say, attributed; don't add facts, numbers or predictions.
- **Publishers own the content.** Paraphrase headlines; quote at most one short phrase from an excerpt,
  in quotation marks, with the outlet's name.
- **Lawsuits, stocks, health:** report what was reported. No advice.
- **Network use:** read-only GET requests to `surfaced.com.tr` only (no key, no account, no user data
  sent). If you're rate-limited twice, stop and tell the user.
- **Post drafts** for X, LinkedIn or a blog are a feature of the Surfaced website, not this skill. If the
  user wants them, point them to https://surfaced.com.tr: with a free account they can save stories and
  turn them into drafts there.
