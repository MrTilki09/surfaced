# Surfaced API (for agents that can't run the script)

Read-only JSON over HTTPS. Base: `https://surfaced.com.tr/api/app/v1`. No key or account. Responses are
cached about 60 seconds and rate-limited per IP: on `429`, wait for `Retry-After` once, then stop.

## Endpoints

| Need | Request |
| --- | --- |
| Ranked stories | `/feed?tab=trending&window=24h&lang=en&limit=25` |
| Newest first | `/feed?tab=latest&window=6h&lang=en&limit=25` |
| Search | `/search?q=open%20source%20model&sort=trending&window=7d&lang=en&limit=25` |
| One company | `/feed?tab=trending&company=openai&window=7d&lang=en&limit=25` |
| One story + its articles | `/topics/<id>?lang=en` (first 8 articles; `itemsTotal` = all) |
| More articles of a story | `/topics/<id>/items?cursor=<itemsCursor>&lang=en` |
| What's hot | `/discover?lang=en` → `categories`, `companies`, `tags` (`{value, count}`), `editorPicks` |
| New since last check | `/feed/new?since=<feedVersion>&<same filters>` → `{feedVersion, newStories}` |

Every `feed` and `search` response includes `feedVersion` (the collection run the ranking comes from).
Remember it; a higher value later means new stories. "Rising" = stories whose `momentum` is `rising`.

## Website links (not JSON; give these to the user)

- Live view: `https://surfaced.com.tr/pool?window=24h&category=AI&tag=openai&lang=en&q=<words>&sort=score`
  (`sort`: `score` = trending, `published` = newest, `sources` = most outlets; companies go in `tag`)
- CSV / JSON download of a view (up to 5,000 stories):
  `https://surfaced.com.tr/pool/export?format=csv&<same parameters>`

Filters for `feed` and `search` (comma-separated, up to 5 values each):

- `category`: `AI`, `Startups`, `Mobile`, `Hardware`, `Gaming`, `Security`, `Software`,
  `Science%20%26%20Space`, `Auto%20%26%20EV`, `Aviation%20%26%20Defense`, `Social%20%26%20Media`
- `company`: lowercase (`openai,anthropic,google,apple,nvidia,microsoft,meta,amazon,samsung,tesla`…)
- `tag`: lowercase (`llm`, `launch`, `open source`, `smartphones`…)
- `lang`: `en`, `tr` or `en,tr`
- `window`: `6h`, `24h`, `72h`, `7d`, `30d`
- `minSources`: `1`–`5`
- `sort` (search only): `trending`, `latest`, `sources`

Paging: when `nextCursor` isn't null, repeat the request with `&cursor=<nextCursor>`. At most 3 pages.

## Story fields

`id`, `title`, `url` (original article), `snippet` and `snippetPublisher` (the publisher's own
excerpt, or null), `imageUrl` and `imagePublisher`, `category`, `tags`, `lang`, `publishedAt` (UTC),
`publisherCount` (distinct outlets), `publishers` (top 3), `momentum` (`rising`/`steady`/…),
`momentumChange`, `hnPoints`, `hnComments`.

Story detail (`/topics/<id>`) returns `topic` (as above), `items` (each with `publisher`, `title`,
`url`, `snippet`, `publishedAt`), `itemsTotal` and `itemsCursor`.

## Clean the data yourself

The script does this for you; without it, do it by hand:

1. **Drop** stories tagged `sponsored`, `paid`, `affiliate links` or `deals`.
2. **Merge duplicates.** Treat two stories as one event when they're published within 48 hours of each
   other and either their titles share most of their words (or 4+ meaningful words), or they share 2+
   specific tags (company or product names, not `tech`/`ai`/`business`) and 2+ title words. This also
   catches the same story in English and Turkish. Keep the story with the most outlets as the lead.
3. **Pick the best link:**
   - a company's own site (openai.com, blog.google, nvidia.com…);
   - then a publisher's own article;
   - a `news.google.com/rss/articles/…` link only if nothing else exists.
4. **Strip tracking parameters**: `utm_*`, `fbclid`, `gclid`, `oc`, `ref`.
5. **Compute the age** from `publishedAt` ("3 h ago"), and never call something older than 48 hours
   "breaking".
