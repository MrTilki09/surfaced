# Sources, and how to rank by hand (for agents that can't run the script)

Everything is public, free and read-only. No key or account.

## Where the news comes from

- **Feeds** (RSS/Atom): the list in `sources.json`. `kind` says what each one is:
  `official` (a company's own newsroom), `media`, `curated` (Techmeme: what tech editors consider the
  top stories), `launches` (Product Hunt), `google-news` (Google News technology headlines).
- **Google News technology headlines**, with related coverage for each story:
  - English: `https://news.google.com/rss/headlines/section/topic/TECHNOLOGY?hl=en-US&gl=US&ceid=US:en`
  - Turkish: `https://news.google.com/rss/headlines/section/topic/TECHNOLOGY?hl=tr&gl=TR&ceid=TR:tr`

  Each `<item>`'s `<description>` is a list (`<ol><li>`) of the same story from other outlets: every
  `<a>` is an article and the `<font>` after it is its outlet. Count those outlets.
- **Google News search** (for a company or subject):
  `https://news.google.com/rss/search?q=<words>%20when:7d&hl=en-US&gl=US&ceid=US:en`
  (`when:1d`, `when:3d`, `when:7d`; put a company name in quotes). Each item's `<source>` is the outlet.
- **Hacker News** (public search API):
  `https://hn.algolia.com/api/v1/search?tags=story&numericFilters=created_at_i>UNIX_TIME,points>=20&hitsPerPage=100`
  (add `&query=<words>` to search). `points` and `num_comments` measure engagement; the discussion is at
  `https://news.ycombinator.com/item?id=<objectID>`.

## Clean, merge, rank

1. **Keep the window**: drop anything older than the window the user asked for.
2. **Drop** deal, coupon, "best X to buy", gift-guide and sponsored posts, and puzzle answers.
3. **Merge duplicates.** Treat two articles as one story when they're published within 48 hours of each
   other and their titles share most of their meaningful words (or 4+ of them), or they name the same
   company and share 2+ other specific words. This also catches the same story in English and Turkish.
4. **Count outlets**: distinct publishers in the merged story (not Google News, Hacker News or
   Techmeme themselves).
5. **Rank**: outlets × 2.5, plus Hacker News points (log scale), plus a bonus for an official newsroom
   post and for being on Techmeme; then halve the weight every 24 hours of age (for a 24 h window).
6. **Rising**: 3+ outlets, and several of them published in the last 6 hours.
7. **Pick the best link**:
   - a company's own site (openai.com, blog.google, nvidia.com…);
   - then a publisher's own article;
   - a `news.google.com/rss/articles/…` link only if nothing else exists.
8. **Strip tracking parameters**: `utm_*`, `fbclid`, `gclid`, `oc`, `ref`, `accessToken`, `token`.
9. **Compute the age** from the publish time ("3 h ago"), and never call something older than 48 hours
   "breaking". Some Google News items have a date but no time (00:00): don't treat those as "first".
