from sqlalchemy import text
from Database.db import get_engine
import urllib.parse
import pandas as pd
import requests
import re
import difflib
from bs4 import BeautifulSoup

engine = get_engine()


# =====================================
# IMAGE FETCHER  (no lru_cache — DB is the persistent cache)
# =====================================

def get_article_image(url: str) -> str:
    """
    Try multiple strategies to extract a representative image for an article URL.
    Returns a non-empty URL string or "" on failure.
    """
    try:
        headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/120.0.0.0 Safari/537.36"
            ),
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
        }

        response = requests.get(url, headers=headers, timeout=12)
        soup = BeautifulSoup(response.text, "html.parser")

        # ── Strategy 1: Open Graph image (most reliable) ──────────────────
        og = soup.find("meta", property="og:image")
        if og:
            img_url = og.get("content", "").strip()
            if img_url and img_url.startswith("http"):
                return img_url

        # ── Strategy 2: Twitter card image ────────────────────────────────
        tw = soup.find("meta", attrs={"name": "twitter:image"})
        if tw:
            img_url = tw.get("content", "").strip()
            if img_url and img_url.startswith("http"):
                return img_url

        # ── Strategy 3: og:image:secure_url ───────────────────────────────
        og_secure = soup.find("meta", property="og:image:secure_url")
        if og_secure:
            img_url = og_secure.get("content", "").strip()
            if img_url and img_url.startswith("http"):
                return img_url

        # ── Strategy 4: Schema.org image in JSON-LD ───────────────────────
        import json, re
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                data = json.loads(script.string or "")
                # handle both dict and list
                items = data if isinstance(data, list) else [data]
                for item in items:
                    img = item.get("image")
                    if isinstance(img, str) and img.startswith("http"):
                        return img
                    if isinstance(img, dict):
                        u = img.get("url", "")
                        if u.startswith("http"):
                            return u
                    if isinstance(img, list) and img:
                        u = img[0] if isinstance(img[0], str) else img[0].get("url", "")
                        if u.startswith("http"):
                            return u
            except Exception:
                continue

        # ── Strategy 5: First large <img> in article body ─────────────────
        for img in soup.find_all("img"):
            src = (
                img.get("src")
                or img.get("data-src")
                or img.get("data-lazy-src")
                or img.get("data-original")
                or ""
            ).strip()

            # skip tiny icons / tracking pixels / SVGs
            if not src or not src.startswith("http"):
                continue
            if any(x in src.lower() for x in ["logo", "icon", "avatar", "pixel", ".svg", "1x1"]):
                continue

            # prefer images with meaningful dimensions
            w = img.get("width", "0")
            h = img.get("height", "0")
            try:
                if int(str(w).replace("px","") or 0) < 100:
                    continue
            except ValueError:
                pass

            return src

    except Exception as e:
        print(f"[ImageFetch] Error for {url}: {e}")

    return ""


# =====================================
# AI FALLBACK IMAGE  (Unsplash — free, no key, always works)
# =====================================

def generate_ai_news_image(title: str) -> str:
    """
    Returns a relevant Unsplash image URL based on article title keywords.
    These are direct image URLs, not redirects — they render instantly.
    """
    title_lower = title.lower()

    keyword_map = {
        "openai":        "artificial-intelligence",
        "google":        "google-data-center",
        "microsoft":     "microsoft-technology",
        "meta":          "data-center",
        "amazon":        "aws-cloud",
        "nvidia":        "gpu-server",
        "spacex":        "satellite-technology",
        "solar":         "solar-energy",
        "cooling":       "server-cooling",
        "fiber":         "fiber-optic",
        "network":       "network-technology",
        "cloud":         "cloud-computing",
        "battery":       "energy-storage",
        "renewable":     "renewable-energy",
        "hyperscale":    "hyperscale-data-center",
        "merger":        "business-technology",
        "acquisition":   "corporate-technology",
    }

    topic = "data-center"  # default
    for kw, slug in keyword_map.items():
        if kw in title_lower:
            topic = slug
            break

    # Picsum — free, no key, always works
    return f"https://picsum.photos/seed/{urllib.parse.quote(topic)}/800/500"


# =====================================
# INSERT ARTICLE
# =====================================

def insert_article(
    title,
    source_url,
    source_type,
    company_name=None,
    article_content=None,
    image_url=None
):
    if not image_url:
        image_url = (
            get_article_image(source_url)
            or generate_ai_news_image(title)
        )

    query = text("""
    INSERT INTO raw_articles
    (
        title,
        article_content,
        source_url,
        source_type,
        company_name,
        image_url
    )
    VALUES
    (
        :title,
        :article_content,
        :source_url,
        :source_type,
        :company_name,
        :image_url
    )
    """)

    with engine.begin() as conn:
        conn.execute(query, {
            "title":           title,
            "article_content": article_content,
            "source_url":      source_url,
            "source_type":     source_type,
            "company_name":    company_name,
            "image_url":       image_url,
        })


# =====================================
# GET ALL ARTICLES
# =====================================

def get_all_articles():
    query = "SELECT * FROM raw_articles ORDER BY scraped_at DESC"
    return pd.read_sql(query, engine)


# =====================================
# ARTICLE EXISTS
# =====================================

# =====================================
# ARTICLE EXISTS  (URL match + near-duplicate title match)
# =====================================
# Different aggregator sites (Zolmax, Daily Political, wire-copy
# republishers, NewsData.io hits vs. the primary scraper, etc.) often
# republish the exact same story under a different source_url. Checking
# source_url alone lets those duplicates through, so we also compare the
# incoming title against titles scraped recently and treat a near-exact
# match (>=90% similarity, punctuation/case-insensitive) as the same
# story already in the DB.

_TITLE_NOISE_RE = re.compile(r"[^a-z0-9\s]")


def normalize_title(title: str) -> str:
    """Lowercase, strip punctuation, collapse whitespace — used as the
    basis for both exact and fuzzy duplicate-title comparisons."""
    t = str(title or "").strip().lower()
    t = _TITLE_NOISE_RE.sub("", t)
    t = re.sub(r"\s+", " ", t).strip()
    return t


def get_recent_titles(days: int = 3, limit: int = 500) -> list[str]:
    """
    Titles scraped in the last `days` days (bounded by `limit`), used as
    the candidate pool for fuzzy title-dedup. Callers doing many inserts
    in a row (e.g. run_newsdata_fetch's per-segment loop) should fetch
    this ONCE per run and pass it into article_exists()/is_duplicate_title()
    via `_title_candidates` rather than re-querying per article.
    """
    query = text("""
        SELECT title FROM raw_articles
        WHERE scraped_at >= NOW() - INTERVAL :days DAY
        ORDER BY scraped_at DESC
        LIMIT :limit
    """)
    with engine.connect() as conn:
        rows = conn.execute(query, {"days": days, "limit": limit}).fetchall()
    return [r[0] for r in rows if r[0]]


def is_duplicate_title(title: str, candidates: list[str] = None, threshold: float = 0.90) -> bool:
    """True if `title` is a near-exact match (>=threshold similarity)
    of anything in `candidates` (defaults to get_recent_titles())."""
    norm = normalize_title(title)
    if not norm:
        return False
    if candidates is None:
        candidates = get_recent_titles()
    for other in candidates:
        if difflib.SequenceMatcher(None, norm, normalize_title(other)).ratio() >= threshold:
            return True
    return False


def article_exists(source_url: str, title: str = None, _title_candidates: list[str] = None) -> bool:
    """
    True if this exact URL is already stored, OR (when `title` is
    provided) a near-duplicate title was scraped recently under a
    different URL. `title` is optional and defaults to None so existing
    call sites that only check the URL keep working unchanged.

    `_title_candidates`: optional pre-fetched list from get_recent_titles(),
    lets a caller inserting many articles in one run avoid re-querying the
    DB for every single item (see run_newsdata_fetch in newsdata_service.py).
    """
    query = text("SELECT COUNT(*) FROM raw_articles WHERE source_url = :url")
    with engine.connect() as conn:
        if conn.execute(query, {"url": source_url}).scalar() > 0:
            return True
    if title:
        candidates = _title_candidates if _title_candidates is not None else get_recent_titles()
        return is_duplicate_title(title, candidates=candidates)
    return False


# =====================================
# TRENDING COMPANIES
# =====================================

def get_trending_companies():
    query = """
    SELECT company_name, COUNT(*) AS total
    FROM raw_articles
    WHERE company_name IS NOT NULL
    GROUP BY company_name
    ORDER BY total DESC
    LIMIT 10
    """
    return pd.read_sql(query, engine)


# =====================================
# LATEST ARTICLES  (auto-fills missing images before returning)
# =====================================

def get_latest_articles(limit: int = 1000) -> pd.DataFrame:
    """
    Fetch latest articles from DB.
    Any row with a missing/empty image_url gets a live fetch attempt,
    and the result is persisted back to the DB so it only happens once.
    """
    query = f"SELECT * FROM raw_articles ORDER BY scraped_at DESC LIMIT {limit}"
    df = pd.read_sql(query, engine)

    # ── Auto-fill missing images ───────────────────────────────────────────
    missing_mask = df["image_url"].isna() | (df["image_url"].astype(str).str.strip() == "")

    if missing_mask.any():
        for idx, row in df[missing_mask].iterrows():
            fetched = (
                get_article_image(row["source_url"])
                or generate_ai_news_image(row["title"])
            )
            df.at[idx, "image_url"] = fetched

            # persist to DB so we don't re-fetch next time
            try:
                with engine.begin() as conn:
                    conn.execute(
                        text("UPDATE raw_articles SET image_url = :img WHERE id = :id"),
                        {"img": fetched, "id": int(row["id"])}
                    )
            except Exception as e:
                print(f"[ImagePersist] Could not save image for id={row['id']}: {e}")

    return df


# =====================================
# COMPANY MENTIONS
# =====================================

def get_company_mentions():
    query = """
    SELECT company_name, COUNT(*) AS mentions
    FROM raw_articles
    WHERE company_name IS NOT NULL
    GROUP BY company_name
    ORDER BY mentions DESC
    LIMIT 10
    """
    return pd.read_sql(query, engine)


# =====================================
# SHARED DASHBOARD SIGNAL STATS
# =====================================
# Single source of truth for the 5 headline numbers shown in the News
# Feed page's signal bar (Articles / India Stories / High Impact /
# Entities / Sources). Any OTHER page embedding the same header (e.g.
# Company_Analysis.py) calls get_dashboard_signal_stats() instead of
# hardcoding placeholder numbers, so the two pages can never drift out
# of sync with each other or with the real DB.
IMPACT_HIGH_KEYWORDS = [
    "acqui", "billion", "gigawatt", "nvidia", "microsoft", "google", "amazon", "meta",
    "hyperscale", "merger", "takeover", "landmark", "record",
]
INDIA_KEYWORDS = [
    "india", "indian", "bengaluru", "bangalore", "mumbai", "delhi", "hyderabad",
    "chennai", "pune", "noida", "navi mumbai", "gurugram", "gurgaon", "jio", "adani", "tata",
    "reliance", "airtel", "yotta", "nxtgen", "ctrls", "web werks", "esds", "sterlite",
    "hiranandani", "sify", "ntt india", "equinix india", "st telemedia india",
]
KNOWN_SOURCES = {
    "datacenterdynamics.com": "DataCenter Dynamics", "theregister.com": "The Register",
    "datacenterknowledge.com": "DataCenter Knowledge", "reuters.com": "Reuters",
    "bloomberg.com": "Bloomberg", "economictimes.indiatimes.com": "Economic Times",
    "livemint.com": "Mint", "business-standard.com": "Business Standard", "nasscom.in": "NASSCOM",
}


def smart_source(name, url) -> str:
    """Same fallback chain the News Feed page uses: prefer the stored
    source_name, else derive a readable name from the article's domain."""
    if name and str(name).strip().lower() not in ("unknown", "nan", "none", ""):
        return str(name).strip()
    try:
        domain = urllib.parse.urlparse(str(url)).netloc.lower().replace("www.", "")
        if domain in KNOWN_SOURCES:
            return KNOWN_SOURCES[domain]
        base = domain.split(".")[0]
        if len(base) > 2:
            return base.replace("-", " ").title()
    except Exception:
        pass
    return "Industry Source"


def get_dashboard_signal_stats() -> dict:
    """
    Returns {"total", "india", "high_impact", "entities", "sources"} —
    computed the exact same way as the News Feed page's client-side
    classification (IMPACT_HIGH_KEYWORDS / INDIA_KEYWORDS / smart_source),
    so any page showing these numbers reflects the real, current DB
    instead of a stale hardcoded snapshot.
    """
    df = get_latest_articles()
    if df is None or len(df) == 0:
        return {"total": 0, "india": 0, "high_impact": 0, "entities": 0, "sources": 0}

    # fillna("") BEFORE the string ops: pandas' Arrow-backed nullable string
    # dtype (default since pandas 3.0) propagates a missing value as pd.NA
    # through string concatenation, which lands as an actual float NaN in
    # the result rather than the string "nan" older pandas gave you — and
    # `k in t` then blows up with "argument of type 'float' is not
    # iterable". Filling first, and coercing to str again as a backstop
    # inside each lambda, makes this safe regardless of pandas version.
    titles = df["title"].fillna("").astype(str).str.lower()
    company_col = df["company_name"] if "company_name" in df.columns else pd.Series([""] * len(df))
    companies_lc = company_col.fillna("").astype(str).str.lower()
    combined = (titles + " " + companies_lc).fillna("")

    high_impact = titles.apply(lambda t: any(k in str(t) for k in IMPACT_HIGH_KEYWORDS)).sum()
    india = combined.apply(lambda t: any(k in str(t) for k in INDIA_KEYWORDS)).sum()

    entities = company_col.fillna("").astype(str).replace(
        {"": None, "Unknown": None, "unknown": None, "nan": None, "None": None}
    ).dropna().nunique()

    sources = df.apply(
        lambda r: smart_source(str(r.get("source_name") or ""), str(r.get("source_url") or "")),
        axis=1,
    ).nunique()

    return {
        "total": int(len(df)),
        "india": int(india),
        "high_impact": int(high_impact),
        "entities": int(entities),
        "sources": int(sources),
    }


# =====================================
# BACKFILL IMAGES  (run once manually to fix old rows)
# =====================================

def backfill_images():
    """
    One-shot utility: fetch and persist images for every DB row
    that currently has no image_url.  Run from a standalone script,
    not from within the Streamlit app.
    """
    query = """
    SELECT id, title, source_url
    FROM raw_articles
    WHERE image_url IS NULL OR image_url = ''
    """
    df = pd.read_sql(query, engine)
    print(f"[Backfill] {len(df)} articles need images")

    for _, row in df.iterrows():
        image_url = (
            get_article_image(row["source_url"])
            or generate_ai_news_image(row["title"])
        )

        with engine.begin() as conn:
            conn.execute(
                text("UPDATE raw_articles SET image_url = :img WHERE id = :id"),
                {"img": image_url, "id": int(row["id"])}
            )

        print(f"  ✓ ID {row['id']} → {image_url[:80]}")

    print("[Backfill] Done.")


# =====================================
# RUN BACKFILL DIRECTLY
# =====================================

if __name__ == "__main__":
    backfill_images()