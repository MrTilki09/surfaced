#!/usr/bin/env python3
"""
The Surfaced trend pool (https://surfaced.com.tr) from the command line: what's trending in tech and AI
right now, ranked across ~300 sources, with duplicates merged and links cleaned.

Standard library only (Python 3.9+). Read-only GET requests to surfaced.com.tr; no key, no account,
nothing about the user is sent.

    python scripts/surfaced.py trending [--category AI] [--window 24h] [--lang en] [--top 10] [--min-sources 2]
    python scripts/surfaced.py latest   [--window 6h]
    python scripts/surfaced.py rising   [--window 24h]          # gaining momentum right now
    python scripts/surfaced.py search   "open source model" [--window 7d]
    python scripts/surfaced.py company  nvidia [--window 7d]    # newest first: a timeline
    python scripts/surfaced.py story    128761                  # who covered it, when, with excerpts
    python scripts/surfaced.py discover                         # hot categories, companies, tags
    python scripts/surfaced.py new      --since 130             # new stories since a feedVersion
    python scripts/surfaced.py export   [filters] [--format csv|json]   # download link for the view

Every list also prints a link to the same view on the Surfaced website, and the feedVersion to pass to
`new --since` later. Add --json for machine-readable output. On top of the raw API the script:
  * merges the same event reported as several stories (other headlines, other languages),
  * picks the best link (company newsroom > publisher article > never a Google News redirect),
  * strips tracking parameters, drops sponsored / deal posts, and adds a plain "3 h ago".
"""

import argparse
import json
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

BASE = "https://surfaced.com.tr/api/app/v1"
USER_AGENT = "tech-news-to-posts-skill/1.0 (+https://surfaced.com.tr)"
TIMEOUT_S = 20
MAX_PAGES = 3

WINDOWS = ["6h", "24h", "72h", "7d", "30d"]
CATEGORIES = [
    "AI", "Startups", "Mobile", "Hardware", "Gaming", "Security", "Software",
    "Science & Space", "Auto & EV", "Aviation & Defense", "Social & Media",
]
# Tags that say nothing about which event a story is about.
GENERIC_TAGS = {
    "tech", "ai", "news", "business", "economy", "launch", "turkey", "asia", "europe", "us", "world",
    "science", "software", "hardware", "mobile", "security", "startups", "gaming", "show hn", "video",
}
SKIP_TAGS = {"sponsored", "paid", "affiliate links", "deals", "deal"}
TRACKING_PARAMS = re.compile(r"^(utm_.*|fbclid|gclid|mc_cid|mc_eid|oc|ref|ref_src|cmpid|ncid)$", re.I)
OFFICIAL_HOSTS = (
    "openai.com", "anthropic.com", "blog.google", "googleblog.com", "deepmind.google", "apple.com",
    "nvidia.com", "microsoft.com", "meta.com", "about.fb.com", "aws.amazon.com", "aboutamazon.com",
    "mistral.ai", "huggingface.co", "github.blog", "x.ai", "tesla.com", "samsung.com", "amd.com",
    "intel.com", "qualcomm.com", "arm.com", "ibm.com", "oracle.com", "salesforce.com", "cloudflare.com",
)
STOPWORDS = {
    # English
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with", "as", "at", "by", "from",
    "its", "it", "is", "are", "be", "this", "that", "after", "over", "into", "about", "new", "now",
    "says", "say", "said", "will", "has", "have", "how", "why", "what", "up", "out", "more", "than",
    # Turkish
    "ve", "ile", "bir", "bu", "icin", "da", "de", "mi", "mu", "ne", "olarak", "gibi", "yeni", "karsi",
}


# ---------------------------------------------------------------- HTTP


def get(path, params=None):
    query = urllib.parse.urlencode({k: v for k, v in (params or {}).items() if v not in (None, "")})
    url = f"{BASE}{path}" + (f"?{query}" if query else "")
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    for attempt in range(2):
        try:
            with urllib.request.urlopen(req, timeout=TIMEOUT_S) as res:
                return json.loads(res.read().decode("utf-8"))
        except urllib.error.HTTPError as err:
            if err.code == 429 and attempt == 0:
                wait = min(int(err.headers.get("Retry-After") or 10), 30)
                time.sleep(wait)
                continue
            if err.code == 429:
                fail("Surfaced is rate-limiting requests right now. Try again in a minute.")
            if err.code == 404:
                fail("Not found (the story may be older than 90 days or hidden).")
            fail(f"Surfaced answered HTTP {err.code} for {url}")
        except (urllib.error.URLError, TimeoutError) as err:
            fail(f"Couldn't reach surfaced.com.tr ({getattr(err, 'reason', err)}). Check the internet connection.")
    fail("Couldn't reach surfaced.com.tr.")


def fail(message):
    print(f"ERROR: {message}", file=sys.stderr)
    sys.exit(2)


def fetch_pages(path, params, want):
    """Up to MAX_PAGES pages; returns (stories, feedVersion)."""
    items, cursor, version = [], None, None
    for _ in range(MAX_PAGES):
        page = get(path, {**params, "cursor": cursor})
        items.extend(page.get("items", []))
        version = version or page.get("feedVersion")
        cursor = page.get("nextCursor")
        if not cursor or len(items) >= want:
            break
    return items, version


# ---------------------------------------------------------------- cleaning


def fold(text):
    """Lowercase ASCII with Turkish letters and accents folded (İ->i, ş->s...)."""
    text = (text or "").replace("İ", "i").replace("I", "ı").lower().replace("ı", "i")
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")


def title_tokens(title):
    words = re.findall(r"[a-z0-9]+", re.sub(r"['’][a-z]+", "", fold(title)))
    return {w for w in words if len(w) > 2 and w not in STOPWORDS}


def specific_tags(story):
    return {fold(t) for t in story.get("tags", [])} - GENERIC_TAGS


def clean_url(url):
    if not url:
        return url
    parts = urllib.parse.urlsplit(url)
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True) if not TRACKING_PARAMS.match(k)]
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(query), ""))


def host(url):
    return urllib.parse.urlsplit(url or "").netloc.lower().removeprefix("www.")


def is_redirect(url):
    return host(url) == "news.google.com"


def is_official(url):
    h = host(url)
    return any(h == o or h.endswith("." + o) for o in OFFICIAL_HOSTS)


def link_rank(url):
    if not url:
        return 9
    if is_official(url):
        return 0
    if is_redirect(url):
        return 5
    return 1


def parse_time(iso):
    return datetime.fromisoformat(iso.replace("Z", "+00:00"))


def age(iso, now):
    minutes = int((now - parse_time(iso)).total_seconds() // 60)
    if minutes < 60:
        return f"{max(minutes, 1)} min ago"
    if minutes < 48 * 60:
        return f"{minutes // 60} h ago"
    return f"{minutes // 1440} d ago"


def same_event(a, b):
    """Two stories about one event: close in time and clearly about the same thing."""
    hours = abs((parse_time(a["publishedAt"]) - parse_time(b["publishedAt"])).total_seconds()) / 3600
    if hours > 48:
        return False
    ta, tb = title_tokens(a["title"]), title_tokens(b["title"])
    shared_words = ta & tb
    if ta and tb and (len(shared_words) / len(ta | tb) >= 0.45 or len(shared_words) >= 4):
        return True
    # Different wording or language: the same specific companies/products AND some words in common.
    return len(specific_tags(a) & specific_tags(b)) >= 2 and len(shared_words) >= 2


def merge_events(stories):
    events = []
    for s in stories:  # already in ranking order, so the first story of an event is its lead
        for e in events:
            if any(same_event(s, other) for other in e["stories"]):
                e["stories"].append(s)
                break
        else:
            events.append({"stories": [s]})
    return events


def summarize(event, now, lang):
    stories = event["stories"]
    # Lead: the story in the reader's language with the most outlets, else the best-ranked one.
    preferred = [s for s in stories if not lang or s.get("lang") in lang.split(",")] or stories
    lead = max(preferred, key=lambda s: s.get("publisherCount", 1))
    publishers = []
    for s in [lead] + stories:
        for p in s.get("publishers", []) + [s.get("snippetPublisher")]:
            if p and p not in publishers:
                publishers.append(p)
    lead_url = clean_url(lead.get("url"))
    # Best link first; among equals, the lead story's own article.
    links = sorted({clean_url(s["url"]) for s in stories if s.get("url")}, key=lambda u: (link_rank(u), u != lead_url))
    tags = []
    for s in stories:
        for t in s.get("tags", []):
            if t not in tags:
                tags.append(t)
    earliest = min(stories, key=lambda s: s["publishedAt"])["publishedAt"]
    return {
        "id": lead["id"],
        "otherIds": [s["id"] for s in stories if s["id"] != lead["id"]],
        "title": lead["title"],
        "category": lead.get("category"),
        "tags": tags[:8],
        "lang": lead.get("lang"),
        "publishedAt": earliest,
        "age": age(earliest, now),
        # Outlets: the largest single count, at least the number of distinct names we know of.
        "outlets": max(max(s.get("publisherCount", 1) for s in stories), len(publishers)),
        "publishers": publishers[:6],
        "official": any(is_official(s.get("url")) for s in stories) or "launch" in tags,
        "momentum": lead.get("momentum"),
        "momentumChange": lead.get("momentumChange"),
        "hnPoints": max((s.get("hnPoints") or 0 for s in stories), default=0) or None,
        "snippet": lead.get("snippet"),
        "snippetPublisher": lead.get("snippetPublisher"),
        "bestLink": links[0] if links else None,
        "otherLinks": [u for u in links[1:] if not is_redirect(u)][:3],
    }


def collect(path, params, top, lang, rising_only=False):
    raw, version = fetch_pages(path, params, want=top * (6 if rising_only else 3))
    raw = [s for s in raw if not ({fold(t) for t in s.get("tags", [])} & SKIP_TAGS)]
    now = datetime.now(timezone.utc)
    events = [summarize(e, now, lang) for e in merge_events(raw)]
    if rising_only:
        events = [e for e in events if e["momentum"] == "rising"]
    return events[:top], version



# ---------------------------------------------------------------- website links

SITE = "https://surfaced.com.tr"
POOL_SORT = {"trending": "score", "latest": "published", "sources": "sources"}


def pool_params(a, sort):
    """The same view as Pool page parameters (companies are tags there)."""
    tag = getattr(a, "tag", None) or (a.name.lower() if getattr(a, "name", None) else None)
    return {
        k: v
        for k, v in {
            "window": a.window,
            "category": a.category,
            "tag": tag,
            "lang": a.lang if a.lang in ("en", "tr") else None,
            "q": getattr(a, "query", None),
            "sort": POOL_SORT.get(sort),
        }.items()
        if v
    }


def pool_link(a, sort):
    return f"{SITE}/pool?{urllib.parse.urlencode(pool_params(a, sort))}"


def export_link(a, sort, fmt):
    return f"{SITE}/pool/export?{urllib.parse.urlencode({'format': fmt, **pool_params(a, sort)})}"


# ---------------------------------------------------------------- output


def one_line(text, limit=220):
    text = re.sub(r"\s+", " ", text or "").strip()
    return text[:limit] + ("…" if len(text) > limit else "")


def signals(e):
    out = [f"{e['outlets']} outlets" if e["outlets"] > 1 else "1 outlet"]
    if e["official"]:
        out.append("launch")
    if e["hnPoints"]:
        out.append(f"HN {e['hnPoints']} pts")
    if e["momentum"] == "rising":
        change = e.get("momentumChange")
        out.append(f"rising +{round(change * 100)}% in 6 h" if change else "rising")
    return " · ".join(out)


def print_list(heading, events, version, link):
    print(heading)
    print(f"Open this view: {link}")
    if version:
        print(f"feedVersion: {version} (later: `new --since {version}` shows what's new)")
    print()
    if not events:
        print("No stories matched. Try a longer --window or fewer filters.")
        return
    for i, e in enumerate(events, 1):
        print(f"{i}. {e['title']}")
        print(f"   [{e['category'] or 'Tech'}] {e['age']} · {signals(e)} · id {e['id']}")
        print(f"   Publishers: {', '.join(e['publishers'][:4])}")
        if e["snippet"]:
            print(f"   Excerpt ({e['snippetPublisher']}): {one_line(e['snippet'])}")
        print(f"   Link: {e['bestLink']}")
        if e["otherIds"]:
            print(f"   (merged with ids {', '.join(map(str, e['otherIds']))})")
        print()


def print_timeline(heading, events, version, link):
    """Company watch: oldest first, grouped by day."""
    print(heading)
    print(f"Open this view: {link}")
    if version:
        print(f"feedVersion: {version}")
    print()
    if not events:
        print("No stories matched. Try --window 30d.")
        return
    day = None
    for e in sorted(events, key=lambda x: x["publishedAt"]):
        d = parse_time(e["publishedAt"]).strftime("%a %d %b")
        if d != day:
            print(f"{d}")
            day = d
        print(f"  - {e['title']}  ({signals(e)} · id {e['id']})")
        print(f"    {e['bestLink']}")


def print_story(data):
    t = data["topic"]
    items = data.get("items", [])
    now = datetime.now(timezone.utc)
    links = sorted(
        [clean_url(i["url"]) for i in items if i.get("url")] + [clean_url(t.get("url"))],
        key=lambda u: (link_rank(u), u != clean_url(t.get("url"))),
    )
    print(f"STORY {t['id']}: {t['title']}")
    print(f"Category: {t.get('category') or 'Tech'} · tags: {', '.join(t.get('tags', []))}")
    print(f"First published {age(t['publishedAt'], now)} ({t['publishedAt'][:16].replace('T', ' ')} UTC)")
    print(f"Coverage: {t.get('publisherCount')} outlets, {data.get('itemsTotal', len(items))} articles in total")
    if t.get("hnPoints"):
        print(f"Hacker News: {t['hnPoints']} points, {t.get('hnComments') or 0} comments")
    print(f"Momentum: {t.get('momentum')}")
    print(f"Best link: {links[0] if links else '-'}")
    print("\nCOVERAGE, in order of publishing (first 8):")
    seen = set()
    for i in sorted(items, key=lambda x: x["publishedAt"]):
        key = (i["publisher"], i["title"])
        if key in seen:
            continue
        seen.add(key)
        url = clean_url(i["url"])
        print(f"- {i['publishedAt'][11:16]} UTC · {i['publisher']}: \"{i['title']}\"")
        if i.get("snippet"):
            print(f"  Excerpt: {one_line(i['snippet'], 400)}")
        print(f"  {'(Google News redirect) ' if is_redirect(url) else ''}{url}")
    if data.get("itemsTotal", 0) > len(items):
        print(f"\n(+{data['itemsTotal'] - len(items)} more articles on the website)")


def print_discover(data):
    def facets(rows):
        return ", ".join(f"{r['value']} ({r['count']})" for r in rows[:10] if r.get("value"))

    print("What's hot in tech · last 24 h (number of stories)\n")
    for section in ("categories", "companies", "tags"):
        rows = data.get(section) or []
        if rows:
            print(f"{section.capitalize()}: {facets(rows)}")
    picks = data.get("editorPicks") or []
    if picks:
        print("\nTop picks:")
        for t in picks[:5]:
            print(f"- {t['title']} (id {t['id']})")
    print(f"\nLive pool: {SITE}/pool")


# ---------------------------------------------------------------- CLI


def main():
    p = argparse.ArgumentParser(description="The Surfaced tech trend pool: trending tech and AI news.")
    sub = p.add_subparsers(dest="cmd", required=True)

    def filters(sp, window, top=10):
        sp.add_argument("--window", choices=WINDOWS, default=window)
        sp.add_argument("--lang", default="en", help="en, tr or en,tr (default en)")
        sp.add_argument("--category", choices=CATEGORIES)
        sp.add_argument("--tag", help="e.g. llm, open source, smartphones")
        sp.add_argument("--min-sources", type=int, choices=range(1, 6), metavar="1-5")
        sp.add_argument("--top", type=int, default=top, help=f"how many stories (default {top}, max 25)")
        sp.add_argument("--json", action="store_true")

    filters(sub.add_parser("trending", aliases=["brief"], help="top trending stories"), "24h")
    filters(sub.add_parser("latest", help="newest stories"), "6h")
    filters(sub.add_parser("rising", help="stories gaining momentum"), "24h")
    sp = sub.add_parser("search", help="stories matching words")
    sp.add_argument("query")
    filters(sp, "7d")
    sp = sub.add_parser("company", help="one company's news as a timeline, e.g. openai")
    sp.add_argument("name")
    filters(sp, "7d", top=15)
    sp = sub.add_parser("story", help="one story: coverage, timeline, excerpts")
    sp.add_argument("id", type=int)
    sp.add_argument("--lang", default="en")
    sp.add_argument("--json", action="store_true")
    sp = sub.add_parser("discover", help="hot categories, companies and tags")
    sp.add_argument("--lang", default="en")
    sp.add_argument("--json", action="store_true")
    sp = sub.add_parser("new", help="how many new stories since a feedVersion")
    sp.add_argument("--since", type=int, required=True)
    filters(sp, "24h")
    sp = sub.add_parser("export", help="CSV/JSON download link for a pool view")
    sp.add_argument("--format", choices=["csv", "json"], default="csv")
    sp.add_argument("--query")
    sp.add_argument("--sort", choices=list(POOL_SORT), default="trending")
    filters(sp, "72h")
    a = p.parse_args()
    cmd = "trending" if a.cmd == "brief" else a.cmd

    if cmd == "story":
        data = get(f"/topics/{a.id}", {"lang": a.lang})
        return print(json.dumps(data, ensure_ascii=False, indent=1)) if a.json else print_story(data)
    if cmd == "discover":
        data = get("/discover", {"lang": a.lang})
        return print(json.dumps(data, ensure_ascii=False, indent=1)) if a.json else print_discover(data)

    params = {
        "window": a.window,
        "lang": a.lang,
        "category": a.category,
        "tag": a.tag,
        "minSources": a.min_sources,
        "limit": 25,
    }
    if cmd == "export":
        print(f"Download ({a.format.upper()}, up to 5,000 stories, opens in a browser):")
        return print(export_link(a, a.sort, a.format))
    if cmd == "new":
        data = get("/feed/new", {**params, "since": a.since, "limit": None})
        if a.json:
            return print(json.dumps(data))
        n, v = data.get("newStories", 0), data.get("feedVersion")
        if v == a.since:
            return print(f"No new collection run since {a.since}. Nothing new yet.")
        print(f"{n} new stories since feedVersion {a.since} (now {v}).")
        if n:
            print("Run `latest` (or `trending`) with the same filters to see them.")
        return

    top = max(1, min(a.top, 25))
    sort = "trending"
    if cmd in ("trending", "rising"):
        path, heading = "/feed", f"Trending in tech · last {a.window}" if cmd == "trending" else f"Rising · last {a.window}"
        params["tab"] = "trending"
    elif cmd == "latest":
        path, heading, sort = "/feed", f"Newest in tech · last {a.window}", "latest"
        params["tab"] = "latest"
    elif cmd == "search":
        path, heading = "/search", f"\"{a.query}\" · last {a.window}"
        params.update(q=a.query, sort="trending")
    else:
        path, heading = "/feed", f"{a.name} · last {a.window}"
        params.update(tab="trending", company=a.name.lower())
    if a.category:
        heading += f" · {a.category}"

    events, version = collect(path, params, top, a.lang, rising_only=cmd == "rising")
    if a.json:
        return print(json.dumps({"feedVersion": version, "poolLink": pool_link(a, sort), "stories": events}, ensure_ascii=False, indent=1))
    if cmd == "company":
        return print_timeline(heading, events, version, pool_link(a, sort))
    print_list(heading, events, version, pool_link(a, sort))


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    main()
