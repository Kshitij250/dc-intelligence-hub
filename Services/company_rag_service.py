"""
Services/company_rag_service.py

Core pipeline for the "Company Analysis" RAG feature:

  1. crawl_website()          -> Playwright crawl, same-domain, BFS,
                                 as many internal pages as it can find
                                 (capped by max_pages / max_depth so it
                                 doesn't run forever on huge sites)
  2. chunk_text()             -> splits page text into overlapping,
                                 token-bounded chunks
  3. index_company_website()  -> orchestrates crawl -> chunk -> embed ->
                                 store in ChromaDB, reporting progress
                                 via a callback (for the UI in screenshot 3)
  4. ask_company()            -> RAG chat: retrieve relevant chunks for a
                                 question, ask Groq to answer using only
                                 that context
  5. generate_company_analysis() -> runs ask_company() once per report
                                 section (Overview, Products & Services,
                                 Strategy, Key Facts, Recent News,
                                 Financial Signals, Sustainability) and
                                 returns a dict ready to render as tabs

Requires:
    pip install playwright chromadb groq beautifulsoup4 tiktoken requests
    playwright install chromium
    export GROQ_API_KEY="..."
"""

import os
import re
import json
import time
from urllib.parse import urljoin, urlparse
from collections import deque

import requests
from bs4 import BeautifulSoup
from groq import Groq
from dotenv import load_dotenv

# Loads variables from a `.env` file placed at the project root (TDIOS/.env)
# into os.environ, e.g. GROQ_API_KEY=gsk_xxxx
# Safe to call even if the file doesn't exist yet — just does nothing.
load_dotenv(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), ".env"))

from Database.chroma_store import add_chunks, query_chunks, delete_company_collection, get_collection_stats

try:
    import tiktoken
    _ENC = tiktoken.get_encoding("cl100k_base")
except Exception:
    _ENC = None

# ── CONFIG ──────────────────────────────────────────────────────────────
# Groq enforces daily token quotas PER MODEL, not per account -- so a 429
# on one model does not mean the others are also exhausted. This chain is
# tried in order for every Groq call in this file; if a model is
# rate-limited we automatically move to the next one instead of failing.
# Order = biggest/best model first, progressively smaller/faster fallbacks.
GROQ_MODEL = "llama-3.3-70b-versatile"   # kept for any external references; primary model
GROQ_MODEL_FALLBACK_CHAIN = [
    "llama-3.3-70b-versatile",
    "llama-3.1-8b-instant",
    "gemma2-9b-it",
]
CHUNK_TOKENS = 500
CHUNK_OVERLAP = 60
MAX_PAGES_DEFAULT = 40
MAX_DEPTH_DEFAULT = 3
CRAWL_TIMEOUT_MS = 15000

# screener.in -- free, keyless, no login required for the data we use.
# Only covers companies listed on NSE/BSE (public Indian equities), so this
# is a no-op for private companies / unlisted subsidiaries / most foreign
# companies -- in that case screener_company_url() below returns None and
# everything degrades gracefully back to the existing DuckDuckGo
# fallback that already exists in this file.
SCREENER_SEARCH_URL = "https://www.screener.in/api/company/search/"
SCREENER_BASE = "https://www.screener.in"
SCREENER_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
}
# Fields screener.in's top-ratio strip can plausibly answer, mapped to the
# fuzzy label text screener uses (matched case-insensitively / substring).
SCREENER_RATIO_FIELD_MAP = {
    "market_cap": ["Market Cap"],
    "revenue": ["Sales", "Revenue"],
}

# Operating Income / Net Income aren't in screener's top-of-page ratio
# strip -- they live as line items inside the Profit & Loss table instead
# (e.g. the "Operating Profit" and "Net Profit" rows). Mapped separately
# here and pulled via _screener_extract_from_pl() below.
SCREENER_PL_FIELD_MAP = {
    "operating_income": ["Operating Profit"],
    "net_income": ["Net Profit"],
    "revenue": ["Sales"],
}

# One targeted search query per structured fact that's still missing after
# the site-only extraction. {company} gets substituted with the company name.
FIELD_SEARCH_QUERIES = {
    "founded_year": "{company} founded year established",
    "headquarters": "{company} headquarters location",
    "employee_count": "{company} number of employees",
    "revenue": "{company} annual revenue",
    "operating_income": "{company} operating income",
    "net_income": "{company} net income profit",
    "market_cap": "{company} market cap valuation",
    "global_presence": "{company} countries offices global presence",
}

SKIP_EXTENSIONS = (
    ".pdf", ".jpg", ".jpeg", ".png", ".gif", ".svg", ".zip", ".mp4",
    ".mp3", ".css", ".js", ".ico", ".webp", ".woff", ".woff2", ".xml",
)
SKIP_PATH_HINTS = (
    "/wp-admin", "/wp-json", "/cart", "/checkout", "/login", "/signin",
    "/privacy", "/terms", "/cookie", "#", "mailto:", "tel:",
)

SUGGESTED_QUESTIONS = [
    "What does the company do?",
    "What are its key products and services?",
    "What is the company's strategy?",
    "What are the latest developments?",
    "Where does the company operate?",
]

REPORT_SECTIONS = [
    ("overview", "Company Overview",
     "Give a concise 2-3 sentence overview of what this company does, its mission, "
     "and what industry/market it operates in."),
    ("products", "Products & Services",
     "List and briefly describe the company's main products and/or services."),
    ("strategy", "Strategy",
     "Summarize the company's stated strategy, growth plans, recent initiatives, and market positioning."),
    ("key_facts", "Key Facts",
     "List key facts: industry, headquarters, founding year, employee count, and any other concrete "
     "identifying details found on the site."),
    ("recent_news", "Recent News",
     "Summarize any recent news, press releases, announcements, or updates mentioned on the site."),
    ("financial_signals", "Financial Signals",
     "Summarize any financial information mentioned: revenue, funding, valuation, growth, investors, "
     "or other financial signals. If none is available, say so explicitly."),
    ("sustainability", "Sustainability",
     "Summarize any sustainability, ESG, carbon/green energy, or corporate responsibility commitments mentioned."),
]

# Fields we attempt to extract as structured JSON, grounded strictly in retrieved
# website content. Every field must be null if the site doesn't explicitly state it -
# this is enforced in the prompt below. We never estimate or fabricate a value.
STRUCTURED_FACTS_FIELDS = [
    "industry", "founded_year", "headquarters", "employee_count", "global_presence",
    "revenue", "operating_income", "net_income", "market_cap",
    "tags", "key_highlights",
]


def _get_groq_client() -> Groq:
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        raise RuntimeError(
            "GROQ_API_KEY environment variable is not set. "
            "Set it before running the Company Analysis page."
        )
    return Groq(api_key=api_key)


def _is_rate_limit_error(e: Exception) -> bool:
    """True for Groq's daily/per-minute token quota errors (HTTP 429)."""
    status = getattr(e, "status_code", None)
    if status == 429:
        return True
    msg = str(e).lower()
    return "429" in msg or "rate_limit_exceeded" in msg or "rate limit" in msg


def _groq_chat(messages: list[dict], temperature: float = 0.2, max_tokens: int = 400) -> str:
    """
    Single entry point for every Groq call in this file. Tries each model
    in GROQ_MODEL_FALLBACK_CHAIN in order; if a model returns a 429 (daily
    token quota exhausted), moves on to the next model automatically since
    each model's quota is tracked independently by Groq. Any non-rate-limit
    error (bad request, auth, etc.) is raised immediately rather than
    retried across models, since it would likely fail the same way on all
    of them.

    Raises RuntimeError with a clean, user-facing message ONLY if every
    model in the chain is rate-limited -- callers can catch this
    specifically to trigger a non-LLM fallback (see _extractive_fallback_text).
    """
    client = _get_groq_client()
    last_err = None
    for model in GROQ_MODEL_FALLBACK_CHAIN:
        try:
            completion = client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
            )
            return completion.choices[0].message.content.strip()
        except Exception as e:
            last_err = e
            if _is_rate_limit_error(e):
                print(f"[groq] '{model}' hit its daily quota, trying next fallback model...")
                continue
            raise  # non-rate-limit error: no point retrying other models
    raise RuntimeError(
        "All available AI models have reached their daily usage limit for today. "
        "Please try again later, or upgrade your Groq plan for higher limits."
    ) from last_err


def _extractive_fallback_text(chunks: list[dict], max_chars: int = 700) -> str:
    """
    Last-resort fallback used ONLY when every model in
    GROQ_MODEL_FALLBACK_CHAIN is rate-limited. Returns the most relevant
    raw retrieved website text verbatim (no LLM summarization) so the
    user still gets something useful instead of a bare error -- clearly
    labeled as a degraded response so it's never mistaken for an AI answer.
    """
    if not chunks:
        return ("⚠️ AI models are temporarily at their daily usage limit, and no "
                "matching content was found either. Please try again later.")
    snippet = " ".join(c["text"] for c in chunks)[:max_chars].rstrip()
    return (
        "⚠️ *AI summarization is temporarily unavailable (daily usage limit reached on "
        "all models). Showing the most relevant raw excerpt from the site instead:*\n\n"
        f"{snippet}…"
    )


# ── CRAWLER ─────────────────────────────────────────────────────────────

def _same_domain(base_netloc: str, url: str) -> bool:
    try:
        return urlparse(url).netloc.replace("www.", "") == base_netloc.replace("www.", "")
    except Exception:
        return False


def _should_skip(url: str) -> bool:
    low = url.lower()
    if any(low.endswith(ext) for ext in SKIP_EXTENSIONS):
        return True
    if any(hint in low for hint in SKIP_PATH_HINTS):
        return True
    return False


CRAWL_TOTAL_BUDGET_SECONDS = 150  # hard cap on the whole crawl, regardless of max_pages


def crawl_website(start_url: str, max_pages: int = MAX_PAGES_DEFAULT,
                   max_depth: int = MAX_DEPTH_DEFAULT, progress_callback=None) -> list[dict]:
    """
    BFS crawl of a site staying on the same domain, following internal
    links as widely as it can within max_pages / max_depth.
    Returns list of {"url": ..., "title": ..., "text": ...}

    Each URL gets its OWN fresh page (opened/closed per iteration) rather
    than reusing a single page across the whole crawl. Reusing one page
    used to cause a cascade failure on slow/heavy sites: if page.goto()
    timed out on one URL, the page was often still mid-navigation
    internally (pending redirects / in-flight requests / a half-loaded
    error page), and the NEXT goto() call would race against that
    leftover activity and fail with "Navigation interrupted by another
    navigation" -- which then poisoned the page for the URL after that,
    and so on. A fresh page per URL means one bad/slow page can never
    corrupt the ones after it.

    A wall-clock budget (CRAWL_TOTAL_BUDGET_SECONDS) also caps the whole
    crawl so a broadly slow or bot-blocking site can't burn 15s per page
    across dozens of queued URLs and stall the run for many minutes.
    """
    from playwright.sync_api import sync_playwright

    base_netloc = urlparse(start_url).netloc
    visited = set()
    queue = deque([(start_url, 0)])
    pages = []
    start_time = time.time()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
                "(KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )
        )

        try:
            while queue and len(pages) < max_pages:
                if time.time() - start_time > CRAWL_TOTAL_BUDGET_SECONDS:
                    print(f"[crawl] time budget ({CRAWL_TOTAL_BUDGET_SECONDS}s) exceeded, "
                          f"stopping with {len(pages)} pages collected so far")
                    break

                url, depth = queue.popleft()
                if url in visited or _should_skip(url):
                    continue
                visited.add(url)

                page = context.new_page()
                try:
                    try:
                        page.goto(url, timeout=CRAWL_TIMEOUT_MS, wait_until="domcontentloaded")
                        page.wait_for_timeout(400)  # let lazy content settle
                        html = page.content()
                    except Exception as e:
                        print(f"[crawl] skip {url}: {e}")
                        continue
                finally:
                    # Always close this page, win or lose, so a failed
                    # navigation on this URL can never bleed into the
                    # next iteration's fresh page.
                    try:
                        page.close()
                    except Exception:
                        pass

                soup = BeautifulSoup(html, "html.parser")
                for tag in soup(["script", "style", "noscript", "svg"]):
                    tag.decompose()

                title = (soup.title.string.strip() if soup.title and soup.title.string else url)
                text = re.sub(r"\n{3,}", "\n\n", soup.get_text("\n", strip=True))

                if len(text) > 200:  # skip near-empty pages
                    pages.append({"url": url, "title": title, "text": text})
                    if progress_callback:
                        progress_callback("crawling", pages_done=len(pages), current_url=url)

                if depth < max_depth:
                    for a in soup.find_all("a", href=True):
                        href = urljoin(url, a["href"].split("#")[0])
                        if href not in visited and _same_domain(base_netloc, href) and not _should_skip(href):
                            queue.append((href, depth + 1))
        finally:
            browser.close()

    return pages


# ── CHUNKING ─────────────────────────────────────────────────────────────

def chunk_text(text: str, chunk_tokens: int = CHUNK_TOKENS, overlap: int = CHUNK_OVERLAP) -> list[str]:
    if _ENC is not None:
        tokens = _ENC.encode(text)
        chunks = []
        start = 0
        while start < len(tokens):
            end = start + chunk_tokens
            chunks.append(_ENC.decode(tokens[start:end]))
            start = end - overlap
            if start <= 0:
                break
        return [c.strip() for c in chunks if c.strip()]
    else:
        # fallback: rough char-based chunking (~4 chars/token)
        size = chunk_tokens * 4
        step = size - overlap * 4
        return [text[i:i + size].strip() for i in range(0, len(text), step) if text[i:i + size].strip()]


# ── INDEXING ──────────────────────────────────────────────────────────────

def index_company_website(company_name: str, url: str, max_pages: int = MAX_PAGES_DEFAULT,
                           max_depth: int = MAX_DEPTH_DEFAULT, progress_callback=None,
                           re_index: bool = True) -> dict:
    """
    Full pipeline: crawl -> chunk -> embed -> store.
    progress_callback(stage: str, **kwargs) is called at each stage so the
    UI can show live status (matches the "Deep Website RAG" screenshot).
    Stages: "crawling", "chunking", "embedding_storing", "done"
    """
    if re_index:
        delete_company_collection(company_name)

    if progress_callback:
        progress_callback("crawling", pages_done=0, current_url=url)

    pages = crawl_website(url, max_pages=max_pages, max_depth=max_depth, progress_callback=progress_callback)

    if not pages:
        raise RuntimeError(
            f"Could not extract any content from {url}. The site may be "
            "unreachable, blocking automated access, or too slow to respond. "
            "Double-check the URL (including whether it needs 'www.') and try again."
        )

    if progress_callback:
        progress_callback("chunking", pages_done=len(pages))

    all_chunks, all_metas = [], []
    for pg in pages:
        chunks = chunk_text(pg["text"])
        for c in chunks:
            all_chunks.append(c)
            all_metas.append({"url": pg["url"], "title": pg["title"]})

    if progress_callback:
        progress_callback("embedding_storing", chunks_total=len(all_chunks))

    add_chunks(company_name, all_chunks, all_metas)

    stats = {
        "pages_crawled": len(pages),
        "chunks_stored": len(all_chunks),
        "domain": urlparse(url).netloc,
    }

    if progress_callback:
        progress_callback("done", **stats)

    return stats


# ── RAG QUERY (chat assistant + section generation) ───────────────────────

def ask_company(company_name: str, question: str, top_k: int = 4, chat_history: list[dict] = None) -> str:
    """
    Retrieves the most relevant indexed chunks for `question` and asks
    Groq to answer using ONLY that context. Automatically falls back
    across GROQ_MODEL_FALLBACK_CHAIN if a model's daily quota is hit, and
    degrades to a raw-excerpt answer (never a bare error) if every model
    in the chain is exhausted.
    chat_history: optional list of {"role": "user"/"assistant", "content": ...}
                  for multi-turn follow-up questions.
    """
    chunks = query_chunks(company_name, question, top_k=top_k)
    if not chunks:
        return ("I don't have indexed content for this company yet. "
                "Please run the analysis first.")

    context = "\n\n---\n\n".join(
        f"[Source: {c['url']}]\n{c['text']}" for c in chunks
    )

    system_prompt = (
        f"You are an analyst assistant answering questions about the company '{company_name}' "
        "based strictly on the following extracted website content. "
        "If the answer isn't in the provided context, say you don't have that information "
        "rather than guessing. Be concise and factual.\n\n"
        f"CONTEXT:\n{context}"
    )

    messages = [{"role": "system", "content": system_prompt}]
    if chat_history:
        messages.extend(chat_history[-6:])  # keep last few turns for continuity
    messages.append({"role": "user", "content": question})

    try:
        return _groq_chat(messages, temperature=0.2, max_tokens=400)
    except RuntimeError:
        # Every model in the fallback chain was rate-limited today --
        # degrade gracefully instead of surfacing a raw 429 to the user.
        return _extractive_fallback_text(chunks)


# ── MISSING-FACTS WEB FALLBACK ─────────────────────────────────────────
# extract_structured_facts() below only ever looks at what was actually
# crawled from the company's OWN website, and correctly leaves a field
# null if the site doesn't state it. For public/well-known companies that
# information often exists elsewhere (Wikipedia, Crunchbase, press, etc.),
# so once the site-only pass comes back with gaps, we run one targeted web
# search per missing field and ask Groq to fill in ONLY what's explicitly
# stated in those results -- same "null is correct, never guess" rule.

def _duckduckgo_search(query: str, num: int = 4) -> list[dict]:
    """Free, keyless fallback -- scrapes DuckDuckGo's HTML results page.
    No API key or billing required."""
    try:
        resp = requests.get(
            "https://html.duckduckgo.com/html/",
            params={"q": query},
            headers={"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"},
            timeout=10,
        )
        resp.raise_for_status()
        soup = BeautifulSoup(resp.text, "html.parser")
        results = []
        for res in soup.select(".result")[:num]:
            title_el = res.select_one(".result__title")
            snippet_el = res.select_one(".result__snippet")
            link_el = res.select_one(".result__url")
            if not title_el:
                continue
            results.append({
                "title": title_el.get_text(strip=True),
                "snippet": snippet_el.get_text(strip=True) if snippet_el else "",
                "link": link_el.get_text(strip=True) if link_el else "",
            })
        return results
    except Exception as e:
        print(f"[duckduckgo] search failed for '{query}': {e}")
        return []


def _web_search(query: str, num: int = 4) -> list[dict]:
    """Free, keyless web search fallback -- DuckDuckGo HTML scrape only.
    (SerpAPI was removed since it's a paid service.)"""
    return _duckduckgo_search(query, num=num)


def screener_company_url(company_name: str) -> str | None:
    """
    Looks up `company_name` on screener.in's free company-search endpoint
    and returns the absolute URL of its screener.in page, or None if
    screener.in has no listed company matching that name (private
    companies, most non-Indian companies, unlisted subsidiaries, etc).
    """
    try:
        resp = requests.get(
            SCREENER_SEARCH_URL,
            params={"q": company_name},
            headers=SCREENER_HEADERS,
            timeout=10,
        )
        resp.raise_for_status()
        results = resp.json()
    except Exception as e:
        print(f"[screener] search failed for '{company_name}': {e}")
        return None

    if not results:
        return None
    # results look like [{"id":..,"name":"Tata Consultancy Services","url":"/company/TCS/consolidated/"}, ...]
    # Prefer the consolidated view when available (matches what a human
    # would open) -- it's usually already first, but be defensive.
    best = next((r for r in results if "/consolidated/" in r.get("url", "")), results[0])
    path = best.get("url", "")
    if not path:
        return None
    return SCREENER_BASE + path


def _screener_parse_ratios(soup: BeautifulSoup) -> dict:
    """Parses the top-of-page ratio strip (Market Cap, Current Price,
    Stock P/E, ROE, etc.) into a plain {label: value} dict."""
    ratios = {}
    ratio_list = soup.select_one("#top-ratios")
    if not ratio_list:
        return ratios
    for li in ratio_list.select("li"):
        name_el = li.select_one(".name")
        value_el = li.select_one(".value")
        if name_el and value_el:
            label = name_el.get_text(" ", strip=True)
            value = value_el.get_text(" ", strip=True)
            if label and value:
                ratios[label] = value
    return ratios


def _screener_parse_table(soup: BeautifulSoup, section_id: str, max_cols: int = 6) -> dict | None:
    """
    Parses one of screener's data-table sections (#quarters, #profit-loss,
    #balance-sheet, #cash-flow, #ratios) into {"headers": [...], "rows":
    [{"label": "Sales", "values": [...]}]}, keeping only the most recent
    `max_cols` periods so the hover card stays compact/readable.
    """
    section = soup.select_one(f"#{section_id}")
    if not section:
        return None
    table = section.select_one("table")
    if not table:
        return None

    header_cells = table.select("thead tr th")
    headers = [th.get_text(" ", strip=True) for th in header_cells][1:]  # drop the blank corner cell
    headers = headers[-max_cols:] if headers else []

    rows = []
    for tr in table.select("tbody tr"):
        cells = tr.find_all("td")
        if not cells:
            continue
        label = cells[0].get_text(" ", strip=True).rstrip("+").strip()
        values = [td.get_text(" ", strip=True) for td in cells[1:]]
        values = values[-max_cols:] if values else []
        if label and values:
            rows.append({"label": label, "values": values})

    if not headers and not rows:
        return None
    return {"headers": headers, "rows": rows}


def scrape_screener_financials(screener_url: str) -> dict:
    """
    Fetches a screener.in company page and extracts:
      - ratios: top-strip figures (Market Cap, Stock P/E, ROE, ROCE, ...)
      - profit_loss / balance_sheet / cash_flow / quarters: recent-period
        line-item tables, used to power the "hover for financial insight"
        tooltip in the UI, and also mined for Operating Income / Net
        Income (see _screener_extract_from_pl() below).
    Returns {} (never raises) if the page can't be fetched or parsed --
    callers should treat that the same as "no screener data available".
    """
    try:
        resp = requests.get(screener_url, headers=SCREENER_HEADERS, timeout=15)
        resp.raise_for_status()
    except Exception as e:
        print(f"[screener] fetch failed for '{screener_url}': {e}")
        return {}

    try:
        soup = BeautifulSoup(resp.text, "html.parser")
        data = {
            "source_url": screener_url,
            "ratios": _screener_parse_ratios(soup),
            "profit_loss": _screener_parse_table(soup, "profit-loss"),
            "balance_sheet": _screener_parse_table(soup, "balance-sheet"),
            "cash_flow": _screener_parse_table(soup, "cash-flow"),
            "quarters": _screener_parse_table(soup, "quarters"),
        }
    except Exception as e:
        print(f"[screener] parse failed for '{screener_url}': {e}")
        return {}

    # Nothing usable extracted at all -- treat as unavailable so callers
    # don't render an empty tooltip.
    if not data["ratios"] and not any(data[k] for k in ("profit_loss", "balance_sheet", "cash_flow", "quarters")):
        return {}
    return data


def _screener_extract_field(ratios: dict, field: str) -> str | None:
    """Best-effort match of a structured-facts field against screener's
    free-text ratio labels (e.g. facts field 'revenue' -> ratio label
    'Sales' or 'Revenue')."""
    candidates = SCREENER_RATIO_FIELD_MAP.get(field, [])
    for label, value in ratios.items():
        low = label.lower()
        if any(c.lower() in low for c in candidates):
            return value
    return None


def _screener_extract_from_pl(profit_loss: dict | None, field: str) -> str | None:
    """
    Best-effort match of a structured-facts field (operating_income /
    net_income) against screener's Profit & Loss table row labels (e.g.
    'Operating Profit', 'Net Profit'), returning the most recent period's
    value. Screener reports these in ₹ Crores, so we tag the unit
    explicitly since these numbers don't carry a currency symbol inline
    the way the ratio-strip values sometimes do.
    """
    if not profit_loss or not profit_loss.get("rows"):
        return None
    candidates = SCREENER_PL_FIELD_MAP.get(field, [])
    if not candidates:
        return None
    for row in profit_loss["rows"]:
        label = row.get("label", "")
        if any(c.lower() in label.lower() for c in candidates):
            values = row.get("values") or []
            if not values:
                continue
            latest = values[-1]
            headers = profit_loss.get("headers") or []
            period = headers[-1] if len(headers) == len(values) else ""
            return f"₹{latest} Cr{f' ({period})' if period else ''}"
    return None


def get_screener_financials(company_name: str) -> dict:
    """
    Public convenience wrapper: look the company up on screener.in and
    scrape its financials in one call. Returns {} if the company isn't
    found there (most private / non-Indian-listed companies) or the page
    couldn't be parsed -- this is a normal, expected outcome, not an error.
    """
    url = screener_company_url(company_name)
    if not url:
        return {}
    return scrape_screener_financials(url)


def _fill_missing_facts_from_web(company_name: str, facts: dict,
                                  screener_data: dict | None = None) -> tuple[dict, dict, dict]:
    """
    Runs one web search per structured fact still missing after the
    site-only pass, and asks Groq to extract ONLY what's explicitly stated
    in the retrieved snippets.

    screener_data: pass in an already-fetched get_screener_financials()
    result to avoid re-hitting screener.in (callers that need the full
    financial tables anyway, like extract_structured_facts(), should fetch
    once and pass it in here). If omitted, it's fetched fresh.

    Returns (facts, sources, screener_data) where sources maps each
    populated field to "site" / "screener" / "web" so the UI can label
    which facts came from the company's own website vs. screener.in vs.
    a public web search, and screener_data is returned back out so the
    caller can reuse it (e.g. to populate result["screener_financials"])
    without fetching it a second time.
    """
    trackable = ("founded_year", "headquarters", "employee_count", "revenue",
                 "operating_income", "net_income", "market_cap", "global_presence")
    sources = {f: "site" for f in trackable if facts.get(f)}
    missing = [f for f in trackable if not facts.get(f)]
    if not missing:
        return facts, sources, (screener_data or {})

    # ── screener.in pass ──────────────────────────────────────────────
    # Try screener.in before the generic web search for the fields it's
    # actually authoritative on:
    #   - market_cap / revenue  -> top-of-page ratio strip
    #   - operating_income / net_income -> Profit & Loss table rows
    # It's a no-op (screener_data == {}) for private companies / anything
    # not listed on NSE/BSE, in which case we fall straight through to the
    # existing DuckDuckGo snippet-based fallback below as before.
    if screener_data is None:
        screener_data = get_screener_financials(company_name)

    if screener_data:
        ratios = screener_data.get("ratios", {})
        profit_loss = screener_data.get("profit_loss")
        for field in list(missing):
            val = None
            if field in SCREENER_RATIO_FIELD_MAP:
                val = _screener_extract_field(ratios, field)
            if not val and field in SCREENER_PL_FIELD_MAP:
                val = _screener_extract_from_pl(profit_loss, field)
            if val:
                facts[field] = val
                sources[field] = "screener"
        missing = [f for f in trackable if not facts.get(f)]

    if not missing:
        return facts, sources, screener_data

    snippets = []
    for field in missing:
        query = FIELD_SEARCH_QUERIES[field].format(company=company_name)
        for r in _web_search(query, num=4):
            if r.get("snippet") or r.get("title"):
                snippets.append(f"[{field} | {r.get('link', '')}] {r.get('title', '')} — {r.get('snippet', '')}")

    if not snippets:
        return facts, sources, screener_data

    context = "\n".join(snippets)
    system_prompt = (
        "You extract structured company facts from the web search snippets below. "
        f"Return ONLY a JSON object with exactly these keys: {', '.join(missing)}. "
        "Every value must be a short string including units/currency/year where "
        "relevant (e.g. '$4.2B FY2024', '1,200 employees', 'Founded in 2015'), or null. "
        "CRITICAL RULE: if a field is not clearly and explicitly stated in the "
        "snippets, set it to null. Never estimate, infer, or make up a "
        "plausible-sounding value -- null is correct and expected when the "
        "snippets don't say. Do not include any text outside the JSON object.\n\n"
        f"SNIPPETS:\n{context}"
    )
    try:
        raw = _groq_chat(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"Extract the missing facts for {company_name}. "
                                             "Return ONLY the JSON object, nothing else."},
            ],
            temperature=0.0,
            max_tokens=350,
        )
    except Exception as e:
        print(f"[facts] web fallback extraction failed: {e}")
        return facts, sources, screener_data

    try:
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        data = json.loads(match.group(0) if match else raw)
    except Exception:
        return facts, sources, screener_data

    for field in missing:
        val = data.get(field)
        if val not in (None, "", "null", "N/A", "n/a"):
            facts[field] = val
            sources[field] = "web"

    return facts, sources, screener_data


def extract_structured_facts(company_name: str) -> dict:
    """
    Attempts to extract concrete, structured facts (industry, headquarters,
    employee count, revenue, etc.) strictly from the indexed website content.

    IMPORTANT: this never estimates or fabricates a value. Every field is
    null unless the retrieved context explicitly states it. Most private
    companies simply won't have Revenue/Net Income published on their public
    website - in that case those fields correctly come back null, and the
    UI should render that as "Not publicly disclosed", not a guess.

    screener.in is only ever fetched ONCE per call here (via the
    screener_data local below), and the same result is reused both to fill
    Revenue/Operating Income/Net Income/Market Cap gaps AND to populate
    result["screener_financials"] for the hover tooltip -- avoids hitting
    screener.in twice per analysis.
    """
    query = ("company industry headquarters location founded year employee count "
             "revenue operating income net income market cap valuation global presence "
             "countries key strengths highlights")
    chunks = query_chunks(company_name, query, top_k=5)
    empty = {f: None for f in STRUCTURED_FACTS_FIELDS}
    empty["tags"] = []
    empty["key_highlights"] = []

    # Fetch once, reuse everywhere below.
    try:
        screener_data = get_screener_financials(company_name)
    except Exception as e:
        print(f"[screener] financials lookup failed for '{company_name}': {e}")
        screener_data = {}

    if not chunks:
        result, sources, screener_data = _fill_missing_facts_from_web(
            company_name, dict(empty), screener_data=screener_data
        )
        result["facts_sources"] = sources
        result["screener_financials"] = screener_data or {}
        return result

    context = "\n\n---\n\n".join(f"[Source: {c['url']}]\n{c['text']}" for c in chunks)

    system_prompt = (
        "You extract structured facts about a company from website content. "
        "Return ONLY a JSON object with exactly these keys: "
        "industry (string or null), founded_year (string or null), headquarters (string or null), "
        "employee_count (string or null), global_presence (string or null, e.g. '190+ countries'), "
        "revenue (string or null, include currency and period if stated, e.g. '$244.1B FY2025'), "
        "operating_income (string or null), net_income (string or null), market_cap (string or null), "
        "tags (array of up to 5 short strings describing the industry/focus areas), "
        "key_highlights (array of up to 5 short strings, factual highlights actually stated in the text). "
        "CRITICAL RULE: if a field is not explicitly stated in the provided context, set it to null "
        "(or an empty array for tags/key_highlights). Never estimate, infer, or make up a plausible-sounding "
        "value - a null is correct and expected for most private companies. Do not include any text "
        "outside the JSON object.\n\n"
        f"CONTEXT:\n{context}"
    )

    try:
        raw = _groq_chat(
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": f"Extract the structured facts for {company_name}. "
                                             "Return ONLY the JSON object, nothing else."},
            ],
            temperature=0.0,
            max_tokens=400,
        )
    except Exception:
        result, sources, screener_data = _fill_missing_facts_from_web(
            company_name, dict(empty), screener_data=screener_data
        )
        result["facts_sources"] = sources
        result["screener_financials"] = screener_data or {}
        return result

    try:
        match = re.search(r"\{.*\}", raw, re.DOTALL)
        data = json.loads(match.group(0) if match else raw)
    except Exception:
        result, sources, screener_data = _fill_missing_facts_from_web(
            company_name, dict(empty), screener_data=screener_data
        )
        result["facts_sources"] = sources
        result["screener_financials"] = screener_data or {}
        return result

    result = dict(empty)
    for key in STRUCTURED_FACTS_FIELDS:
        if key in data and data[key] not in ("", "null", "N/A", "n/a"):
            result[key] = data[key]
    if not isinstance(result.get("tags"), list):
        result["tags"] = []
    if not isinstance(result.get("key_highlights"), list):
        result["key_highlights"] = []

    # Site-only pass is done -- fill any remaining gaps (revenue, employee
    # count, founded year, operating income, net income, etc.) from
    # screener.in / the public web, tagging each field's provenance so the
    # UI can show which facts came from the company's own site vs.
    # screener.in vs. an external search. Reuses the screener_data already
    # fetched above instead of hitting screener.in again.
    result, sources, screener_data = _fill_missing_facts_from_web(
        company_name, result, screener_data=screener_data
    )
    result["facts_sources"] = sources

    # Full screener.in financial tables (Balance Sheet / P&L / Cash Flow /
    # Quarters) power the "hover for financial insight" tooltip in the UI,
    # even for companies whose own site already stated revenue/market cap.
    # Best-effort and empty ({}) for anything not on screener.in.
    result["screener_financials"] = screener_data or {}

    return result


def generate_company_analysis(company_name: str) -> dict:
    """
    Runs one RAG query per report section plus one structured-facts extraction,
    and returns:
    {
      "overview": "...", "products": "...", "strategy": "...",
      "key_facts": "...", "recent_news": "...",
      "financial_signals": "...", "sustainability": "...",
      "facts": {industry, founded_year, headquarters, employee_count, global_presence,
                revenue, operating_income, net_income, market_cap, tags, key_highlights},
      "generated_at": <unix ts>
    }
    """
    result = {}
    for key, label, prompt in REPORT_SECTIONS:
        try:
            result[key] = ask_company(company_name, prompt, top_k=4)
        except Exception as e:
            result[key] = f"Could not generate this section: {e}"
        result[f"{key}_label"] = label
    try:
        result["facts"] = extract_structured_facts(company_name)
    except Exception:
        result["facts"] = {f: None for f in STRUCTURED_FACTS_FIELDS}
    result["generated_at"] = time.time()
    result["stats"] = get_collection_stats(company_name)
    return result