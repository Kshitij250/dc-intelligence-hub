import requests
from bs4 import BeautifulSoup
import sys
import os

sys.path.append(
    os.path.dirname(
        os.path.dirname(
            os.path.abspath(__file__)
        )
    )
)

from Services.article_service import (
    insert_article,
    article_exists,
    generate_ai_news_image,
    get_recent_titles,
)
from Services.company_detector import detect_company
from Services.notification_service import send_notification


# ─── HELPERS ──────────────────────────────────────────────────────────────────

def extract_image_from_card(tag) -> str:
    """
    Extract thumbnail image from a DCD listing card element.
    Tries multiple attributes in order.
    """
    for attr in ["src", "data-src", "data-lazy-src", "data-original"]:
        val = tag.get(attr, "").strip()
        if val and val.startswith("http") and not any(
            x in val.lower() for x in ["logo", "icon", "1x1", ".svg", "avatar"]
        ):
            return val

    # srcset fallback — take the last (largest) URL
    srcset = tag.get("srcset", "").strip()
    if srcset:
        parts = [p.strip().split(" ")[0] for p in srcset.split(",") if p.strip()]
        if parts:
            return parts[-1]

    return ""


def get_listing_articles(url: str, headers: dict) -> list[dict]:
    """
    Scrape the DCD news listing page and return a list of dicts:
      { title, href, image_url }
    Images are pulled directly from the listing cards (server-rendered,
    no JS needed) — much more reliable than fetching each article page.
    """
    response = requests.get(url, headers=headers, timeout=10)
    print(f"Status: {response.status_code}")

    if response.status_code != 200:
        print("Unable to fetch DCD homepage.")
        return []

    soup = BeautifulSoup(response.text, "html.parser")
    articles = []
    seen = set()

    # ── Strategy A: find article/card containers ───────────────────────────
    # DCD wraps each news card in <article> or a div with class containing
    # "card", "article", "post", "story", "teaser"
    card_selectors = [
        "article",
        "div[class*='card']",
        "div[class*='article']",
        "div[class*='post']",
        "div[class*='story']",
        "div[class*='teaser']",
        "div[class*='item']",
        "li[class*='article']",
        "li[class*='card']",
    ]

    cards = []
    for sel in card_selectors:
        cards = soup.select(sel)
        if len(cards) >= 3:
            break

    if cards:
        for card in cards:
            link_tag = card.find("a", href=True)
            if not link_tag:
                continue

            href  = link_tag.get("href", "")
            title = link_tag.get_text(" ", strip=True)

            # also check for a heading inside the card
            heading = card.find(["h1", "h2", "h3", "h4"])
            if heading:
                title = heading.get_text(" ", strip=True)

            if not href or "/en/news/" not in href:
                continue
            if href in ["/en/news/", "/en/opinions/", "/en/videos/", "/en/analysis/"]:
                continue
            if len(title) < 30 or href in seen:
                continue

            seen.add(href)

            # find image inside this card
            img_tag = card.find("img")
            image_url = extract_image_from_card(img_tag) if img_tag else ""

            articles.append({
                "title":     title,
                "href":      href,
                "image_url": image_url,
            })

    # ── Strategy B: fallback — scan all <a> tags (original approach) ───────
    if not articles:
        for link in soup.find_all("a", href=True):
            href  = link.get("href", "")
            title = link.get_text(" ", strip=True)

            if "/en/news/" not in href:
                continue
            if href in ["/en/news/", "/en/opinions/", "/en/videos/", "/en/analysis/"]:
                continue
            if len(title) < 30 or href in seen:
                continue

            seen.add(href)

            # look for an <img> sibling or parent image
            img_tag = None
            parent = link.parent
            for _ in range(4):              # walk up 4 levels
                if parent is None:
                    break
                img_tag = parent.find("img")
                if img_tag:
                    break
                parent = parent.parent

            image_url = extract_image_from_card(img_tag) if img_tag else ""

            articles.append({
                "title":     title,
                "href":      href,
                "image_url": image_url,
            })

    return articles


# ─── MAIN SCRAPER ─────────────────────────────────────────────────────────────

def run_scraper():
    listing_url = "https://www.datacenterdynamics.com/en/news/"
    headers = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept-Language": "en-US,en;q=0.9",
    }

    articles = get_listing_articles(listing_url, headers)
    print(f"\nFound {len(articles)} articles on listing page\n")

    saved_count = 0
    skipped_dupe_titles = 0

    # Fetched ONCE per run rather than per-article, so article_exists()
    # isn't re-querying raw_articles for every single listing card. This
    # is what catches the same story landing here under a DCD URL when it
    # was already scraped earlier under a different URL/source (e.g. via
    # Services/newsdata_service.py pulling the same wire story from
    # Zolmax, Daily Political, etc.). Newly inserted titles get appended
    # below so duplicates within THIS run are also caught, not just ones
    # already in the DB beforehand.
    recent_titles = get_recent_titles()

    for art in articles:
        title     = art["title"]
        href      = art["href"]
        image_url = art["image_url"]
        full_url  = "https://www.datacenterdynamics.com" + href
        company   = detect_company(title)

        try:
            if article_exists(full_url, title=title, _title_candidates=recent_titles):
                print(f"Already Exists: {title[:70]}")
                skipped_dupe_titles += 1
                continue

            # If listing page gave no image, use AI fallback immediately
            # (avoids a slow per-article HTTP request)
            if not image_url:
                image_url = generate_ai_news_image(title)
                print(f"  [img] using AI fallback for: {title[:60]}")
            else:
                print(f"  [img] ✓ extracted from listing card")

            insert_article(
                title=title,
                source_url=full_url,
                source_type="DCD",
                company_name=company,
                article_content=None,
                image_url=image_url,
            )
            recent_titles.append(title)

            send_notification(
                f"{company if company else 'Industry Update'}\n{title[:80]}"
            )

            saved_count += 1
            print(f"NEW ARTICLE: {title}")
            if company:
                print(f"Company: {company}")
            print("-" * 80)

        except Exception as e:
            print(f"Error Saving Article: {title[:70]}")
            print(e)

    print(f"\nCompleted. {saved_count} New Articles Saved. "
          f"{skipped_dupe_titles} skipped as duplicate/near-duplicate titles.")


if __name__ == "__main__":
    run_scraper()