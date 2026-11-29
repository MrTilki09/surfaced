#!/usr/bin/env python3
"""
Tech Trend Radar: what's actually trending in tech and AI right now, built live from public sources.

It reads ~40 public feeds (company newsrooms, tech media, Techmeme, Google News, Product Hunt; see
reference/sources.json) plus the public Hacker News search API, merges the same story reported by
different outlets into one, and ranks stories by how many outlets cover them, Hacker News points,
official announcements and freshness.

Standard library only (Python 3.9+). Read-only HTTPS GET requests to the public sources listed in
reference/sources.json, news.google.com and hn.algolia.com. No key, no account, nothing about the user
is sent. Nothing is written to disk unless you pass --out to `export`.

    python scripts/radar.py trending [--category AI] [--window 24h] [--lang en] [--top 10] [--min-sources 2]
    python scripts/radar.py latest   [--window 6h]
    python scripts/radar.py rising                              # coverage piling up in the last 6 h
    python scripts/radar.py search   "open source model" [--window 7d]
    python scripts/radar.py company  nvidia [--window 7d]       # a day-by-day timeline
    python scripts/radar.py story    "openai apple countersuit" # who covered it, when, with excerpts
    python scripts/radar.py discover                            # hot companies, subjects, categories
    python scripts/radar.py new      --since 2026-11-28T09:00Z  # stories first seen after a time
    python scripts/radar.py export   [filters] [--format csv|json] [--out file]

Add --json for machine-readable output.
"""

import argparse
import concurrent.futures
import csv
import email.utils
import html
import io
import json
import math
import os
import re
import sys
import unicodedata
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
SOURCES_FILE = os.path.join(HERE, "..", "reference", "sources.json")
USER_AGENT = "Mozilla/5.0 (compatible; tech-trend-radar-skill/1.0)"
TIMEOUT_S = 12
MAX_BYTES = 5_000_000
WORKERS = 12
STORY_LINES = 12

WINDOWS = {"6h": 6, "24h": 24, "72h": 72, "7d": 168, "30d": 720}
HALF_LIFE_H = {"6h": 8, "24h": 24, "72h": 48, "7d": 96, "30d": 240}
GN_WHEN = {"6h": "when:1d", "24h": "when:1d", "72h": "when:3d", "7d": "when:7d", "30d": "when:30d"}
GN_LOCALE = {"en": "hl=en-US&gl=US&ceid=US:en", "tr": "hl=tr&gl=TR&ceid=TR:tr"}

TRACKING_PARAMS = re.compile(r"^(utm_.*|fbclid|gclid|mc_cid|mc_eid|oc|ref|ref_src|cmpid|ncid|taid|smid|src|accesstoken|sharetype|token)$", re.I)
# Deals, coupons and sponsored posts: not news.
SKIP_TITLE = re.compile(
    r"(\bdeals?\b|% off\b|\bcoupons?\b|promo code|\bsponsored\b|black friday|cyber monday|\bdiscount|"
    r"lowest price|\bon sale\b|best .* to buy|gift guide|\bindirim|\bkampanya|\bwordle\b|horoscope|"
    r"\bhints\b.*\banswers?\b|\banswers?\b.*\bhints\b)",
    re.I,
)
STOPWORDS = {
    "the", "a", "an", "and", "or", "of", "to", "in", "on", "for", "with", "as", "at", "by", "from", "its",
    "it", "is", "are", "be", "this", "that", "after", "over", "into", "about", "new", "now", "says", "say",
    "said", "will", "has", "have", "how", "why", "what", "up", "out", "more", "than", "you", "your", "can",
    "just", "could", "get", "gets", "first", "here", "report", "reportedly", "week", "today", "year",
    "ve", "ile", "bir", "bu", "icin", "da", "de", "mi", "mu", "ne", "olarak", "gibi", "yeni", "karsi",
    "oldu", "geldi", "artik", "neden", "nasil",
}


# ---------------------------------------------------------------- sources and HTTP


def load_sources():
    with open(SOURCES_FILE, encoding="utf-8") as f:
        return json.load(f)


def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "*/*"})
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as res:
        return res.read(MAX_BYTES)


def fetch_all(jobs):
    """jobs: list of (key, url, parser). Returns (articles, read_ok, failed_names)."""
    articles, ok, failed = [], 0, []

    def run(job):
        key, url, parser = job
        return key, parser(fetch(url))

    with concurrent.futures.ThreadPoolExecutor(WORKERS) as pool:
        futures = {pool.submit(run, j): j for j in jobs}
        for fut in concurrent.futures.as_completed(futures):
            key = futures[fut][0]
            try:
                _, items = fut.result()
                articles.extend(items)
                ok += 1
            except Exception:  # one dead feed must not break the answer
                failed.append(key)
    return articles, ok, failed


def fail(message):
    print(f"ERROR: {message}", file=sys.stderr)
    sys.exit(2)


# ---------------------------------------------------------------- parsing


def local(tag):
    return tag.rsplit("}", 1)[-1]


def child(el, *names):
    for c in el:
        if local(c.tag) in names:
            return c
    return None


def text_of(el, *names):
    c = child(el, *names)
    return (c.text or "").strip() if c is not None and c.text else ""


def strip_html(raw):
    raw = re.sub(r"<[^>]+>", " ", raw or "")
    return re.sub(r"\s+", " ", html.unescape(raw)).strip()


def parse_date(raw):
    if not raw:
        return None
    try:
        d = email.utils.parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        try:
            d = datetime.fromisoformat(raw.strip().replace("Z", "+00:00"))
        except ValueError:
            return None
    return d if d.tzinfo else d.replace(tzinfo=timezone.utc)


def article(title, url, publisher, published, kind, lang, snippet="", via=None, **extra):
    return {
        "title": title,
        "url": url,
        "publisher": publisher,
        "publishedAt": published,
        "kind": kind,
        "lang": lang,
        "snippet": snippet[:400],
        "via": via or publisher,
        **extra,
    }


def feed_parser(feed):
    """RSS 2.0 / Atom feed from sources.json."""

    def parse(raw):
        root = ET.fromstring(raw)
        out = []
        for it in root.iter():
            name = local(it.tag)
            if name not in ("item", "entry"):
                continue
            title = strip_html(text_of(it, "title"))
            link_el = child(it, "link")
            url = ""
            if link_el is not None:
                url = (link_el.text or "").strip() or link_el.get("href", "")
            if name == "entry":
                for c in it:
                    if local(c.tag) == "link" and c.get("rel", "alternate") == "alternate" and c.get("href"):
                        url = c.get("href")
                        break
            published = parse_date(text_of(it, "pubDate", "published", "updated", "date"))
            if not title or not url or not published:
                continue
            if feed["kind"] == "google-news":
                out.extend(google_news_cluster(it, title, url, published, feed["lang"]))
                continue
            publisher = feed["name"]
            snippet = strip_html(text_of(it, "description", "summary", "content"))
            if feed["kind"] == "curated":  # Techmeme: "Headline (Publisher)"
                m = re.match(r"^(.*)\s+\(([^()]+)\)\s*$", title)
                if m:
                    title, publisher = m.group(1), m.group(2).split("/")[-1].strip()
                original = re.search(r'href="(https?://(?!www\.techmeme\.com)[^"]+)"', text_of(it, "description"), re.I)
                url = html.unescape(original.group(1)) if original else url
                snippet = ""
            out.append(
                article(title, url, publisher, published, feed["kind"], feed["lang"], snippet, via=feed["name"],
                        company=feed.get("company"))
            )
        return out

    return parse


def google_news_cluster(item, title, url, published, lang):
    """A Google News item is a story with related coverage listed in its description."""
    source = child(item, "source")
    publisher = (source.text or "").strip() if source is not None else ""
    title = re.sub(r"\s+-\s+[^-]+$", "", title) if publisher and title.endswith(publisher) else title
    out = [article(title, url, publisher or "Google News", published, "google-news", lang, via="Google News",
                   publisherHost=source.get("url") if source is not None else None)]
    desc = text_of(item, "description")
    for href, t, pub in re.findall(r'<a href="([^"]+)"[^>]*>(.*?)</a>(?:&nbsp;|\s)*<font[^>]*>(.*?)</font>', desc):
        pub, t = html.unescape(pub).strip(), strip_html(t)
        if pub and pub != publisher:
            out.append(article(t, html.unescape(href), pub, published, "google-news", lang, via="Google News"))
    return out


def google_news_search(query, window, lang):
    q = urllib.parse.quote(f"{query} {GN_WHEN[window]}")
    url = f"https://news.google.com/rss/search?q={q}&{GN_LOCALE.get(lang, GN_LOCALE['en'])}"
    return ("Google News search", url, feed_parser({"name": "Google News", "kind": "google-news", "lang": lang}))


def hn_parser(hosts):
    def parse(raw):
        data = json.loads(raw.decode("utf-8"))
        out = []
        for h in data.get("hits", []):
            title = h.get("title") or h.get("story_title")
            if not title or not h.get("created_at"):
                continue
            hn_link = f"https://news.ycombinator.com/item?id={h['objectID']}"
            url = h.get("url") or hn_link
            publisher = hosts.get(host(url), host(url) if h.get("url") else "Hacker News")
            out.append(
                article(title, url, publisher, parse_date(h["created_at"]), "community", "en", via="Hacker News",
                        hnPoints=h.get("points") or 0, hnComments=h.get("num_comments") or 0, hnLink=hn_link)
            )
        return out

    return parse


def hn_job(window, hosts, query=None, min_points=20):
    since = int((datetime.now(timezone.utc) - timedelta(hours=WINDOWS[window])).timestamp())
    params = {"tags": "story", "numericFilters": f"created_at_i>{since},points>={min_points}", "hitsPerPage": 100}
    if query:
        params["query"] = query
    return ("Hacker News", "https://hn.algolia.com/api/v1/search?" + urllib.parse.urlencode(params), hn_parser(hosts))


# ---------------------------------------------------------------- cleaning and merging


def fold(text):
    """Lowercase ASCII with Turkish letters and accents folded (İ->i, ş->s...)."""
    text = (text or "").replace("İ", "i").replace("I", "ı").lower().replace("ı", "i")
    return unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")


def tokens(title):
    words = re.findall(r"[a-z0-9]+", re.sub(r"['’][a-z]+", "", fold(title)))
    return {w for w in words if len(w) > 2 and w not in STOPWORDS}


def host(url):
    h = urllib.parse.urlsplit(url or "").netloc.lower()
    return h[4:] if h.startswith("www.") else h


def clean_url(url):
    if not url:
        return url
    parts = urllib.parse.urlsplit(url)
    if parts.netloc == "news.google.com":
        return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, "", ""))
    query = [(k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True) if not TRACKING_PARAMS.match(k)]
    return urllib.parse.urlunsplit((parts.scheme, parts.netloc, parts.path, urllib.parse.urlencode(query), ""))


def matches_phrase(folded_title, words, phrase):
    return (" " in phrase and phrase in folded_title) or phrase in words


class World:
    """Companies, categories and official hosts from sources.json."""

    def __init__(self, src):
        self.companies = src["companies"]
        self.categories = src["categories"]
        self.official_hosts = {h for c in self.companies.values() for h in c["hosts"]}
        for f in src["feeds"]:
            if f["kind"] == "official":
                self.official_hosts.add(host(f["url"]))
        self.host_names = {host(f["url"]): f["name"] for f in src["feeds"] if f["kind"] not in ("google-news",)}

    def is_official(self, url):
        h = host(url)
        return any(h == o or h.endswith("." + o) for o in self.official_hosts)

    def companies_in(self, title):
        t = fold(title)
        words = set(re.findall(r"[a-z0-9]+", t))
        return {key for key, c in self.companies.items() if any(matches_phrase(t, words, fold(n)) for n in c["names"])}

    def categories_in(self, title):
        t = fold(title)
        words = set(re.findall(r"[a-z0-9]+", t))
        return [cat for cat, kws in self.categories.items() if any(matches_phrase(t, words, fold(k)) for k in kws)]


def same_event(a, b):
    if abs((a["publishedAt"] - b["publishedAt"]).total_seconds()) > 48 * 3600:
        return False
    ta, tb = a["_tokens"], b["_tokens"]
    shared = ta & tb
    if ta and tb and (len(shared) / len(ta | tb) >= 0.45 or len(shared) >= 4):
        return True
    # Other wording or language: the same companies AND specific words in common.
    return bool(a["_companies"] & b["_companies"]) and len(shared - a["_companies"]) >= 2


def sample(cluster):
    """The first and latest few members stand for a cluster when comparing."""
    return cluster[:3] + cluster[3:][-5:]


def merge(articles):
    clusters = []
    for a in sorted(articles, key=lambda x: x["publishedAt"]):
        for c in clusters:
            if any(same_event(a, other) for other in sample(c)):
                c.append(a)
                break
        else:
            clusters.append([a])
    # Second pass: join clusters that turned out to be the same event.
    merged = True
    while merged:
        merged = False
        for i in range(len(clusters)):
            for j in range(i + 1, len(clusters)):
                if any(same_event(x, y) for x in sample(clusters[i]) for y in sample(clusters[j])):
                    clusters[i] = sorted(clusters[i] + clusters.pop(j), key=lambda x: x["publishedAt"])
                    merged = True
                    break
            if merged:
                break
    return clusters


def link_rank(world, a):
    if world.is_official(a["url"]):
        return 0
    if host(a["url"]) == "news.google.com":
        return 5
    if host(a["url"]) == "news.ycombinator.com":
        return 4
    return 1


def summarize(world, members, now, window):
    publishers = []
    for a in sorted(members, key=lambda x: x["publishedAt"]):
        p = a["publisher"]
        if p and p not in ("Google News", "Hacker News", "Techmeme") and fold(p) not in {fold(x) for x in publishers}:
            publishers.append(p)
    outlets = max(len(publishers), 1)
    best = sorted(members, key=lambda a: (link_rank(world, a), a["publishedAt"]))[0]
    lead = max(members, key=lambda a: (bool(a["snippet"]), a["kind"] in ("official", "media"), -len(a["title"])))
    timed = [a["publishedAt"] for a in members if not date_only(a["publishedAt"])]
    first = min(timed or [a["publishedAt"] for a in members])
    hn = max((a.get("hnPoints", 0) for a in members), default=0)
    hn_link = next((a["hnLink"] for a in members if a.get("hnLink") and a.get("hnPoints") == hn), None)
    official = any(world.is_official(a["url"]) or a["kind"] == "official" for a in members)
    launch = official or any(a["kind"] == "launches" for a in members)
    curated = any(a["via"] == "Techmeme" for a in members)
    recent6 = len({fold(a["publisher"]) for a in members if (now - a["publishedAt"]).total_seconds() <= 6 * 3600})
    age_h = max((now - first).total_seconds() / 3600, 0)
    # Coverage counts most; Hacker News, official announcements and Techmeme add to it; older loses weight.
    weight = outlets * 2.5 + math.log2(1 + hn) * 0.6 + (1.5 if launch else 0) + (2.5 if curated else 0)
    score = weight * 0.5 ** (age_h / HALF_LIFE_H[window])
    title = lead["title"]
    return {
        "title": title,
        "publishedAt": first.strftime("%Y-%m-%dT%H:%MZ"),
        "age": age_label(first, now),
        "outlets": outlets,
        "publishers": publishers[:8],
        "articles": len(members),
        "hnPoints": hn or None,
        "hnLink": hn_link,
        "official": official,
        "launch": launch,
        "techmeme": curated,
        "outletsLast6h": recent6,
        # Rising: coverage is piling up right now (several outlets in the last 6 hours).
        "rising": outlets >= 3 and (recent6 >= 3 or (age_h > 6 and recent6 >= max(2, math.ceil(outlets * 0.4)))),
        "categories": world.categories_in(" ".join(a["title"] for a in members[:5])),
        "companies": sorted(set().union(*[a["_companies"] for a in members])),
        "lang": lead["lang"],
        "snippet": lead["snippet"],
        "snippetPublisher": lead["publisher"] if lead["snippet"] else None,
        "bestLink": clean_url(best["url"]),
        "bestLinkIsRedirect": host(best["url"]) == "news.google.com",
        "score": round(score, 3),
        "_members": members,
    }


def age_label(d, now):
    minutes = int((now - d).total_seconds() // 60)
    if minutes < 60:
        return f"{max(minutes, 1)} min ago"
    if minutes < 48 * 60:
        return f"{minutes // 60} h ago"
    return f"{minutes // 1440} d ago"


def build(world, raw, window, a, now):
    cutoff = now - timedelta(hours=WINDOWS[window])
    langs = set((a.lang or "en").split(","))
    seen, articles = set(), []
    for x in raw:
        if not x["publishedAt"] or x["publishedAt"] < cutoff or x["publishedAt"] > now + timedelta(hours=1):
            continue
        if x["lang"] not in langs or SKIP_TITLE.search(x["title"]):
            continue
        key = (fold(x["publisher"]), fold(x["title"])[:80])
        if key in seen:
            continue
        seen.add(key)
        x["_tokens"] = tokens(x["title"])
        x["_companies"] = world.companies_in(x["title"]) | ({x["company"]} if x.get("company") else set())
        articles.append(x)
    stories = [summarize(world, m, now, window) for m in merge(articles)]
    if getattr(a, "category", None):
        stories = [s for s in stories if a.category in s["categories"]]
    if getattr(a, "min_sources", None):
        stories = [s for s in stories if s["outlets"] >= a.min_sources]
    return stories


# ---------------------------------------------------------------- output


def one_line(text, limit=220):
    text = re.sub(r"\s+", " ", text or "").strip()
    return text[:limit] + ("…" if len(text) > limit else "")


def signals(s):
    out = [f"{s['outlets']} outlets" if s["outlets"] > 1 else "1 outlet"]
    if s["official"]:
        out.append("official")
    elif s["launch"]:
        out.append("launch")
    if s["hnPoints"]:
        out.append(f"HN {s['hnPoints']} pts")
    if s["techmeme"]:
        out.append("on Techmeme")
    if s["rising"]:
        out.append(f"rising: {s['outletsLast6h']} of {s['outlets']} outlets in the last 6 h")
    return " · ".join(out)


def header(heading, meta):
    print(heading)
    print(f"Checked at {meta['checkedAt']} · {meta['sourcesRead']} sources read"
          + (f" ({len(meta['failed'])} didn't answer)" if meta["failed"] else ""))
    print(f"Later: `new --since {meta['checkedAt']}` shows what appeared after this check.\n")


def link_line(s):
    note = " (Google News link; no direct link in the feeds)" if s["bestLinkIsRedirect"] else ""
    return f"{s['bestLink']}{note}"


def print_list(heading, stories, meta):
    header(heading, meta)
    if not stories:
        print("No stories matched. Try a longer --window or fewer filters.")
        return
    for i, s in enumerate(stories, 1):
        print(f"{i}. {s['title']}")
        print(f"   [{', '.join(s['categories'][:2]) or 'Tech'}] {s['age']} · {signals(s)}")
        print(f"   Publishers: {', '.join(s['publishers'][:5])}")
        if s["snippet"]:
            print(f"   Excerpt ({s['snippetPublisher']}): {one_line(s['snippet'])}")
        print(f"   Link: {link_line(s)}")
        if s["hnLink"]:
            print(f"   Discussion: {s['hnLink']}")
        print()


def print_timeline(heading, stories, meta):
    header(heading, meta)
    if not stories:
        print("No stories matched. Try --window 30d.")
        return
    day = None
    for s in sorted(stories, key=lambda x: x["publishedAt"]):
        d = datetime.strptime(s["publishedAt"], "%Y-%m-%dT%H:%MZ").strftime("%a %d %b")
        if d != day:
            print(d)
            day = d
        print(f"  - {s['title']}  ({signals(s)})")
        print(f"    {link_line(s)}")


def date_only(d):
    return d.hour == 0 and d.minute == 0 and d.second == 0


def print_story(s, meta):
    header(f"STORY: {s['title']}", meta)
    print(f"First seen {s['age']} ({s['publishedAt'].replace('T', ' ').rstrip('Z')} UTC)")
    print(f"Coverage: {s['outlets']} outlets, {s['articles']} articles found")
    if s["hnPoints"]:
        print(f"Hacker News: {s['hnPoints']} points · {s['hnLink']}")
    print(f"Signals: {signals(s)}")
    print(f"Best link: {link_line(s)}")
    print(f"\nCOVERAGE, in order of publishing (first {STORY_LINES}; articles with excerpts first among equals):")
    seen, rows = set(), []
    # Some Google News items carry a date only (00:00:00): list them after that day's timed articles.
    def order(x):
        d = x["publishedAt"]
        return (d.date(), date_only(d), d, not x["snippet"])

    for a in sorted(s["_members"], key=order):
        key = fold(a["publisher"])
        if key in seen or a["publisher"] in ("Google News", "Hacker News"):
            continue
        seen.add(key)
        rows.append(a)
    for a in rows[:STORY_LINES]:
        when = a["publishedAt"].strftime("%d %b") + (" (time unknown)" if date_only(a["publishedAt"]) else a["publishedAt"].strftime(" %H:%M UTC"))
        print(f"- {when} · {a['publisher']}: \"{a['title']}\"")
        if a["snippet"]:
            print(f"  Excerpt: {one_line(a['snippet'], 400)}")
        url = clean_url(a["url"])
        print(f"  {url}" + (" (Google News link)" if host(url) == "news.google.com" else ""))
    if len(rows) > STORY_LINES:
        print(f"\n(+{len(rows) - STORY_LINES} more outlets: {', '.join(r['publisher'] for r in rows[STORY_LINES:STORY_LINES + 12])}…)")


def public(s):
    return {k: v for k, v in s.items() if not k.startswith("_")}


# ---------------------------------------------------------------- commands


def base_jobs(src, world, a, extra_hn_query=None):
    langs = set((a.lang or "en").split(","))
    jobs = [(f["name"], f["url"], feed_parser(f)) for f in src["feeds"] if f["lang"] in langs]
    if "en" in langs:
        jobs.append(hn_job(a.window, world.host_names, extra_hn_query))
    return jobs


def run(jobs):
    raw, ok, failed = fetch_all(jobs)
    if ok == 0:
        fail("No source answered. Check the internet connection.")
    now = datetime.now(timezone.utc)
    meta = {"checkedAt": now.strftime("%Y-%m-%dT%H:%MZ"), "sourcesRead": ok, "failed": sorted(failed)}
    return raw, meta, now


def relevant(s, words):
    title = tokens(" ".join(m["title"] for m in s["_members"]))
    return len(words & title) / max(len(words), 1)


def main():
    p = argparse.ArgumentParser(description="Tech Trend Radar: trending tech and AI news from public sources.")
    sub = p.add_subparsers(dest="cmd", required=True)

    def filters(sp, window, top=10):
        sp.add_argument("--window", choices=list(WINDOWS), default=window)
        sp.add_argument("--lang", default="en", help="en, tr or en,tr (default en)")
        sp.add_argument("--category", help="AI, Startups, Mobile, Hardware, Gaming, Security, Software, "
                                           "'Science & Space', 'Auto & EV', 'Social & Media'")
        sp.add_argument("--min-sources", type=int, choices=range(1, 11), metavar="1-10")
        sp.add_argument("--top", type=int, default=top, help=f"how many stories (default {top}, max 50)")
        sp.add_argument("--json", action="store_true")

    filters(sub.add_parser("trending", aliases=["brief"], help="top trending stories"), "24h")
    filters(sub.add_parser("latest", help="newest stories"), "6h")
    filters(sub.add_parser("rising", help="stories whose coverage is piling up right now"), "24h")
    sp = sub.add_parser("search", help="stories matching words")
    sp.add_argument("query")
    filters(sp, "7d")
    sp = sub.add_parser("company", help="one company's news as a timeline, e.g. openai")
    sp.add_argument("name")
    filters(sp, "7d", top=20)
    sp = sub.add_parser("story", help="one story: who covered it, when, with excerpts")
    sp.add_argument("query", help="the story's headline or a few of its words")
    filters(sp, "72h")
    filters(sub.add_parser("discover", help="hot companies, subjects and categories"), "24h")
    sp = sub.add_parser("new", help="stories first seen after a time")
    sp.add_argument("--since", required=True, help="the 'Checked at' time of an earlier answer, e.g. 2026-11-28T09:00Z")
    filters(sp, "24h", top=15)
    sp = sub.add_parser("export", help="a ranked list as CSV or JSON")
    sp.add_argument("--format", choices=["csv", "json"], default="csv")
    sp.add_argument("--out", help="file to write (default: print it)")
    sp.add_argument("--query", help="only stories matching these words")
    filters(sp, "72h", top=200)
    a = p.parse_args()
    cmd = "trending" if a.cmd == "brief" else a.cmd
    if a.category:
        a.category = next((c for c in load_sources()["categories"] if fold(c) == fold(a.category)), a.category)

    src = load_sources()
    world = World(src)
    top = max(1, min(a.top, 50 if cmd != "export" else 1000))
    title_suffix = f" · {a.category}" if a.category else ""

    # ---- searches: Google News search + Hacker News search (+ the company's newsroom)
    if cmd in ("search", "company", "story"):
        query = a.name if cmd == "company" else a.query
        gn_query = f'"{query}"' if cmd == "company" else query
        jobs = [google_news_search(gn_query, a.window, l) for l in (a.lang or "en").split(",")]
        if "en" in (a.lang or "en"):
            jobs.append(hn_job(a.window, world.host_names, query, min_points=5))
        if cmd == "company":
            key = fold(a.name)
            jobs += [(f["name"], f["url"], feed_parser(f)) for f in src["feeds"] if f.get("company") == key]
        if cmd == "story":  # direct feeds add excerpts and direct links
            jobs += [(f["name"], f["url"], feed_parser(f)) for f in src["feeds"]
                     if f["lang"] in (a.lang or "en").split(",") and f["kind"] != "google-news"]
        raw, meta, now = run(jobs)
        stories = build(world, raw, a.window, a, now)
        if cmd == "company":
            key = fold(a.name)
            names = world.companies.get(key, {"names": [key]})["names"]
            stories = [s for s in stories if key in s["companies"]
                       or any(fold(n) in fold(" ".join(m["title"] for m in s["_members"])) for n in names)]
            stories = sorted(stories, key=lambda s: -s["score"])[:top]
            if a.json:
                return print(json.dumps({**meta, "stories": [public(s) for s in stories]}, ensure_ascii=False, indent=1))
            return print_timeline(f"{a.name} · last {a.window}{title_suffix}", stories, meta)
        words = tokens(query)
        stories = [s for s in stories if relevant(s, words) >= (0.5 if cmd == "story" else 0.34)]
        if cmd == "story":
            if not stories:
                return print("No story matched those words in the window. Try other words or --window 7d.")
            best = max(stories, key=lambda s: (relevant(s, words), s["outlets"]))
            if a.json:
                return print(json.dumps({**meta, "story": {**public(best), "coverage": [
                    {k: (v.strftime("%Y-%m-%dT%H:%MZ") if k == "publishedAt" else v)
                     for k, v in m.items() if not k.startswith("_")} for m in best["_members"]]}},
                    ensure_ascii=False, indent=1))
            return print_story(best, meta)
        stories = sorted(stories, key=lambda s: -s["score"])[:top]
        if a.json:
            return print(json.dumps({**meta, "stories": [public(s) for s in stories]}, ensure_ascii=False, indent=1))
        return print_list(f"\"{a.query}\" · last {a.window}{title_suffix}", stories, meta)

    # ---- the general pool: every feed + Hacker News
    raw, meta, now = run(base_jobs(src, world, a))
    stories = build(world, raw, a.window, a, now)

    if cmd == "discover":
        counts, cats = {}, {}
        for s in stories:
            for c in s["companies"]:
                counts[c] = counts.get(c, 0) + s["outlets"]
            for c in s["categories"]:
                cats[c] = cats.get(c, 0) + 1
        top_companies = sorted(counts.items(), key=lambda x: -x[1])[:10]
        top_cats = sorted(cats.items(), key=lambda x: -x[1])
        biggest = sorted(stories, key=lambda s: -s["score"])[:5]
        if a.json:
            return print(json.dumps({**meta, "companies": top_companies, "categories": top_cats,
                                     "topStories": [public(s) for s in biggest]}, ensure_ascii=False, indent=1))
        header(f"What's hot in tech · last {a.window}", meta)
        print("Companies (outlet mentions): " + ", ".join(f"{c} ({n})" for c, n in top_companies))
        print("Categories (stories): " + ", ".join(f"{c} ({n})" for c, n in top_cats))
        print("\nBiggest stories:")
        for s in biggest:
            print(f"- {s['title']} ({signals(s)})")
        return

    if cmd == "new":
        try:
            since = datetime.fromisoformat(a.since.replace("Z", "+00:00"))
        except ValueError:
            fail("--since needs a time like 2026-11-28T09:00Z (the 'Checked at' line of an earlier answer).")
        since = since if since.tzinfo else since.replace(tzinfo=timezone.utc)
        fresh = [s for s in stories if datetime.strptime(s["publishedAt"], "%Y-%m-%dT%H:%MZ").replace(tzinfo=timezone.utc) > since]
        fresh = sorted(fresh, key=lambda s: -s["score"])[:top]
        if a.json:
            return print(json.dumps({**meta, "since": a.since, "stories": [public(s) for s in fresh]}, ensure_ascii=False, indent=1))
        return print_list(f"New since {a.since}: {len(fresh)} stories{title_suffix}", fresh, meta)

    if cmd == "latest":
        stories = sorted(stories, key=lambda s: s["publishedAt"], reverse=True)
        heading = f"Newest in tech · last {a.window}"
    elif cmd == "rising":
        stories = sorted([s for s in stories if s["rising"]], key=lambda s: (-s["outletsLast6h"], -s["score"]))
        heading = f"Rising right now · stories from the last {a.window} gaining coverage"
    else:
        stories = sorted(stories, key=lambda s: -s["score"])
        heading = f"Trending in tech · last {a.window}"
    if cmd == "export" and a.query:
        words = tokens(a.query)
        stories = [s for s in stories if relevant(s, words) >= 0.34]
    stories = stories[:top]

    if cmd == "export":
        rows = [public(s) for s in stories]
        if a.format == "json":
            body = json.dumps({**meta, "stories": rows}, ensure_ascii=False, indent=1)
        else:
            buf = io.StringIO()
            cols = ["title", "publishedAt", "outlets", "publishers", "hnPoints", "official", "rising",
                    "categories", "companies", "bestLink", "score"]
            w = csv.writer(buf)
            w.writerow(cols)
            for r in rows:
                w.writerow(["; ".join(r[c]) if isinstance(r[c], list) else r[c] for c in cols])
            body = buf.getvalue()
        if a.out:
            with open(a.out, "w", encoding="utf-8", newline="") as f:
                f.write(body)
            return print(f"Wrote {len(rows)} stories to {a.out}")
        return print(body)

    if a.json:
        return print(json.dumps({**meta, "stories": [public(s) for s in stories]}, ensure_ascii=False, indent=1))
    print_list(heading + title_suffix, stories, meta)


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except AttributeError:
        pass
    main()
