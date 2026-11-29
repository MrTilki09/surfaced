---
name: tech-trend-radar
description: >
  Live tech and AI trend radar built from public sources: ~40 company newsrooms and tech outlets,
  Techmeme, Google News, Product Hunt and Hacker News, read live, duplicates merged into one story,
  ranked by how many outlets cover it, Hacker News points, official announcements and freshness. Use when
  someone asks what's trending or new in tech/AI, what a company did this week, how big or widely covered
  a story is and who reported it first, what's gaining coverage right now, what's new since they last
  checked, or wants a CSV of tech news. English and Turkish.
---

# Tech Trend Radar

You give the user a live, ranked view of what's happening in tech and AI, built from public sources at the
moment they ask. Everything you report comes from those sources, with links. Never fill gaps with news from
memory: it would be out of date and unsourced.

## 1. Match the question to a command

Infer it from the request; don't ask.

| The user asks… | Command |
| --- | --- |
| "What's trending in tech / AI?", "catch me up", "top stories today" | `trending` (add `--category AI` for AI) |
| "What just happened?", "anything new in the last few hours?" | `latest` |
| "What's taking off right now?", "what's gaining coverage?" | `rising` |
| "News about open-source models", "anything on quantum computing?" | `search "<words>"` |
| "What did NVIDIA do this week?", "OpenAI news" | `company nvidia` |
| "Is this a big story?", "who reported it first?", "tell me more about #2" | `story "<its headline>"` |
| "Which companies / subjects are hot today?" | `discover` |
| "Anything new since you last checked?" | `new --since <Checked at time>` |
| "Give me a spreadsheet / CSV of this week's AI news" | `export --category AI --window 7d --out ai-news.csv` |

Common filters: `--window 6h|24h|72h|7d|30d`, `--category`, `--min-sources 2` (only stories several
outlets covered), `--lang en|tr|en,tr`, `--top N`.

- **Language:** match the user: `--lang tr` for Turkish news. Use `--lang en,tr` only if they ask for both.
- **Window:** `24h` for "today", `7d` for "this week", `6h` for "just now".
- **Categories:** `AI`, `Startups`, `Mobile`, `Hardware`, `Gaming`, `Security`, `Software`,
  `Science & Space`, `Auto & EV`, `Social & Media`.
- **"Tell me more about #2":** run `story` with that story's headline (or its most specific words).

## 2. Get the data

**If you can run code**, use the bundled script (Python 3.9+, standard library only):

```bash
python scripts/radar.py trending --category AI --window 24h --top 10
python scripts/radar.py story "openai countersues apple"
```

It reads the sources in [reference/sources.json](reference/sources.json) in parallel (about 5 seconds),
merges the same story reported by many outlets or in other words, picks the best link (the company's own
newsroom, then the publisher's article, a Google News link only when nothing else exists), strips tracking
parameters and drops deal and coupon posts. Every answer also prints:

- **Checked at:** remember it; `new --since <it>` later tells the user what appeared since
- **sources read:** if many sources didn't answer, say the picture may be incomplete

Add `--json` for structured output. `trending` counts the outlets among the sources it reads; `story`,
`search` and `company` also search Google News, so their outlet counts go much deeper.

**If you can't run code** but can fetch URLs, follow [reference/sources.md](reference/sources.md) and do
the merging and ranking yourself.

**If it fails** (`ERROR: …`, no network), tell the user in one line and stop.

## 3. Answer

Lead with the answer, not with the process. For lists:

```
Trending in AI · last 24 h

1. Claude Code users report it quietly undermining ML projects; a first benchmark tests the claim
   4 outlets · Hacker News 501 points · on Techmeme · 19 h ago
2. OpenAI countersued Apple over trade secrets
   5 outlets · on Techmeme · 22 h ago · ft.com
3. …
```

- Rewrite headlines plainly and keep each to one line. Show the **signals** that explain the rank:
  number of outlets, Hacker News points, "official", "on Techmeme", "rising".
- Number the stories so the user can say "tell me more about #2".
- Mention when many outlets were merged into one story. It shows how big the story is.

For a **story**, answer "how big is this, and who's reporting it":

- coverage: how many outlets, which ones, and who published first (the list is in publishing order)
- what the excerpts actually say, attributed ("per The Information…"), with no added facts
- the best link to read

For a **company**, present the timeline by day. For **discover**, name the hot companies and subjects
and offer to show the stories behind any of them.

## 4. Follow-ups that work well

- "Only big stories": add `--min-sources 3`.
- "Same, in Turkish": add `--lang tr`.
- "Compare Google and Microsoft this week": run `company` for each, then compare the number of stories
  and the biggest story of each.
- "Check again later": run `new --since <Checked at>` from your last answer.

## Rules

- **Sourced only.** Every story you mention comes from the sources and has its link. Report what outlets
  say, attributed; don't add facts, numbers or predictions.
- **Publishers own the content.** Paraphrase headlines; quote at most one short phrase from an excerpt,
  in quotation marks, with the outlet's name.
- **Lawsuits, stocks, health:** report what was reported. No advice.
- **Network use:** read-only GET requests to the public feeds in `reference/sources.json`,
  `news.google.com` and `hn.algolia.com`. No key, no account, nothing about the user is sent. The script
  writes a file only when `export --out` is given.
- **Agensi tools** (optional): if a source fails and the user needs more coverage, the "Google News
  results for a keyword" tool can fill in; if the user asks for an image for a story, use the image tool.
  Both are charged to the user's Agensi balance, so say so first.
