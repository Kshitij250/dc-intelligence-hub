"""
Services/newsdata_service.py

Pulls additional data-center news from NewsData.io (covers ET Now,
Economic Times, and hundreds of other outlets NewsData.io indexes — not
just the sites your existing Scraper/news_scraper.py hits) and inserts
them into the SAME `raw_articles` table your existing scraper writes to.

Why no UI changes are needed:
    Data_Center_News.py already derives category, impact, and India/Global
    tagging CLIENT-SIDE from each article's `title` (see CATEGORY_MAP,
    IMPACT_HIGH/MEDIUM, INDIA_KEYWORDS in that file). So as long as rows
    land in `raw_articles` with a sensible title/url/image, they will
    automatically show up correctly bucketed into Expansion / AI-GPU /
    Cloud / Power / Cooling / Investment / M&A on the dashboard — no
    separate rendering path required.

Setup:
    1. pip install requests   (already a dependency via article_service.py)
    2. Add to your project .env file (same file company_rag_service.py
       already loads via load_dotenv):
           NEWSDATA_API_KEY=your_key_here
    3. Wire run_newsdata_fetch() into your background scraper loop
       (see the integration note at the bottom of this file / the
       Data_Center_News.py patch shown alongside this file).

NewsData.io free tier = 200 credits/day, 10 results per request, and a
rate limit — so this fetches ONE page per segment per cycle rather than
paginating aggressively. Tune SEGMENT_QUERIES / sleep interval to your
plan's actual limits.
"""

import os
import time
import requests

from dotenv import load_dotenv
from Services.article_service import insert_article, article_exists, get_recent_titles, normalize_title

load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))

NEWSDATA_API_KEY = os.environ.get("NEWSDATA_API_KEY")
NEWSDATA_ENDPOINT = "https://newsdata.io/api/1/news"

# One query per segment your dashboard's CATEGORY_MAP already recognizes.
# Keep these short — NewsData.io caps query length on lower-tier plans.
SEGMENT_QUERIES = {
    "DC Expansion": 'data center expansion OR "data center" campus',
    "AI / GPU":     "data center AI GPU OR AI infrastructure Nvidia",
    "Cloud":        "hyperscale cloud data center OR cloud data center",
    "Power":        "data center power OR data center energy solar",
    "Cooling":      "data center cooling OR liquid cooling",
    "Investment":   "data center investment OR data center funding",
    "M&A":          "data center acquisition OR data center merger",
}

REQUEST_TIMEOUT = 15
SLEEP_BETWEEN_SEGMENTS = 3  # seconds, be polite to the free-tier rate limit


def _fetch_segment(query: str, language: str = "en") -> list[dict]:
    """
    Hits NewsData.io's /news endpoint once for a given query.
    Returns the raw `results` list (possibly empty), never raises —
    callers treat a failure the same as "no results this cycle".
    """
    if not NEWSDATA_API_KEY:
        print("[newsdata] NEWSDATA_API_KEY not set — skipping fetch.")
        return []

    params = {
        "apikey": NEWSDATA_API_KEY,
        "q": query,
        "language": language,
    }
    try:
        resp = requests.get(NEWSDATA_ENDPOINT, params=params, timeout=REQUEST_TIMEOUT)
        resp.raise_for_status()
        data = resp.json()
    except Exception as e:
        print(f"[newsdata] request failed for query '{query}': {e}")
        return []

    if data.get("status") != "success":
        print(f"[newsdata] non-success response for '{query}': {data.get('results')}")
        return []

    return data.get("results") or []


def _best_image(article: dict) -> str:
    """NewsData.io usually gives image_url directly; fall back to ''
    so insert_article()'s own og:image / Unsplash fallback chain kicks in."""
    img = (article.get("image_url") or "").strip()
    return img if img.startswith("http") else ""


def run_newsdata_fetch():
    """
    Runs one pass across every segment query, inserting any article
    whose link isn't already in raw_articles AND whose title isn't a
    near-duplicate of something scraped recently under a different URL
    (e.g. the same wire story republished by Zolmax vs. Daily Political).
    Safe to call repeatedly (e.g. every 30 min alongside your existing
    scraper) — dedupes via article_exists() exactly like the rest of the
    pipeline.
    """
    if not NEWSDATA_API_KEY:
        print("[newsdata] Skipping run — NEWSDATA_API_KEY not configured.")
        return

    total_inserted = 0
    total_dupe_titles = 0

    # Fetched ONCE per cycle rather than per-article — article_exists()
    # would otherwise re-query raw_articles for every single result
    # across all 7 segments. We append each newly-inserted title to this
    # in-memory list as we go, so duplicates arriving later in the SAME
    # cycle (e.g. two different segment queries both surfacing the same
    # story) are also caught, not just ones already in the DB beforehand.
    recent_titles = get_recent_titles()

    for segment, query in SEGMENT_QUERIES.items():
        results = _fetch_segment(query)
        print(f"[newsdata] '{segment}': {len(results)} results")

        for art in results:
            link = (art.get("link") or "").strip()
            title = (art.get("title") or "").strip()
            if not link or not title:
                continue
            if article_exists(link, title=title, _title_candidates=recent_titles):
                total_dupe_titles += 1
                continue

            source_id = (art.get("source_id") or "").strip()
            image_url = _best_image(art)

            try:
                insert_article(
                    title=title,
                    source_url=link,
                    source_type="newsdata",
                    company_name=None,  # dashboard falls back to source name automatically
                    article_content=art.get("description") or art.get("content") or "",
                    image_url=image_url,
                )
                total_inserted += 1
                recent_titles.append(title)
            except Exception as e:
                # Likely a duplicate race or a DB hiccup — log and move on,
                # never let one bad row kill the whole cycle.
                print(f"[newsdata] insert failed for '{title[:60]}': {e}")

        time.sleep(SLEEP_BETWEEN_SEGMENTS)

    print(f"[newsdata] Cycle complete — inserted {total_inserted} new articles, "
          f"skipped {total_dupe_titles} duplicate/near-duplicate titles.")


if __name__ == "__main__":
    run_newsdata_fetch()