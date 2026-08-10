# DC Intelligence Hub 📡

AI-powered data center industry intelligence platform. Combines a real-time news aggregator with impact scoring for the data center / AI infrastructure sector, plus a RAG-based company analysis tool that crawls, indexes, and generates AI insights on any company website — deployed and in active use by [Techno Digital](https://technodigital.in).

<!-- Add 1–2 screenshots or a short GIF of the dashboard here — this does more for a resume/portfolio link than working setup instructions. -->
<!-- ![DC Intelligence Hub dashboard](assets/screenshot.png) -->

---

## What it does

- **Multi-user auth** — every user gets their own account (PBKDF2-HMAC-SHA256 hashed password, unique salt), instead of one shared app-wide password.
- **News aggregation** — scrapes data center / AI infrastructure news (BeautifulSoup) plus NewsData.io on a self-healing background thread, tags each article by category (DC Expansion, AI/GPU, Cloud, Power, Cooling, Investment, M&A) and region (India/Global), scores it for impact (High/Medium/Low), and dedupes near-identical wire stories republished across different outlets.
- **Live dashboard** — a Streamlit app renders the feed as an interactive HTML/JS dashboard (featured-story carousel, live ticker, analytics charts, bookmarking, search/filter) embedded via `components.html`, with a JS↔Python bridge for cross-page navigation and manual refresh.
- **Company analysis (RAG)** — crawls a given company's website with Playwright (same-domain BFS, time-budgeted), chunks and embeds the content into ChromaDB, and answers questions / generates a 7-section report (Overview, Products, Strategy, Key Facts, Recent News, Financial Signals, Sustainability) using retrieval-augmented generation.
- **Resilient LLM layer** — every Groq call runs through a 3-model fallback chain (`llama-3.3-70b-versatile` → `llama-3.1-8b-instant` → `gemma2-9b-it`), since Groq's daily token quota is tracked per model, not per account. If every model is exhausted, it degrades to a clearly labeled raw-excerpt answer instead of failing outright.
- **Structured fact extraction with provenance** — pulls concrete facts (revenue, HQ, employee count, market cap, etc.) strictly from what a company's own site states, then fills gaps via screener.in (for NSE/BSE-listed companies) and a keyless DuckDuckGo web-search fallback — every field is tagged `site` / `screener` / `web` so the UI shows exactly where each fact came from, and never fabricates a value.
- **Auto-refreshing & self-healing scraper** — runs as a singleton background thread (via `st.cache_resource`) so Streamlit's re-execution model can't spawn duplicate scraper threads; re-imports its own scraping modules each cycle so a fixed bug is picked up automatically without a manual process restart.

## Tech stack

| Layer | Tech |
|---|---|
| Frontend | Streamlit + custom HTML/CSS/JS dashboard (rendered via `components.html`) |
| Auth | Custom multi-user login (MySQL-backed, PBKDF2-HMAC-SHA256) |
| Backend / scraping | Python, BeautifulSoup4, Requests, **Playwright** (Chromium) for the RAG crawler |
| Data | MySQL (via SQLAlchemy + PyMySQL) |
| RAG / AI insights | ChromaDB (vector store) + Groq (multi-model fallback chain) |
| Financial data | screener.in (NSE/BSE-listed companies), DuckDuckGo HTML search (fallback) |
| News APIs | NewsData.io |
| Scheduling | Background daemon thread, 30-min scrape cycles |
| Deployment | Docker + Railway (dynamic `$PORT`, MySQL plugin, persistent volume for ChromaDB) |

## Project structure

```
dc-intelligence-hub/
├── Data_Center_News.py         # Entry point — news dashboard (home page)
├── pages/
│   ├── Login.py                 # Multi-user sign in / sign up
│   └── Company_Analysis.py      # RAG company analysis dashboard
├── Services/
│   ├── auth_service.py          # User accounts, session handling
│   ├── article_service.py       # Article ingestion, scoring, image fallback, dedup
│   ├── company_rag_service.py   # Crawl → chunk → embed → RAG pipeline, Groq fallback chain
│   ├── company_analysis_store.py# Persists generated reports to MySQL
│   ├── company_detector.py      # Keyword-based company name extraction from headlines
│   ├── newsdata_service.py      # NewsData.io ingestion
│   └── technology_detector.py   # <in progress>
├── Scraper/
│   └── news_scraper.py          # Primary DCD news scraper
├── Database/
│   ├── db.py                    # Engine — Railway MYSQL_URL → Railway plugin vars → local .env
│   └── chroma_store.py          # ChromaDB client, writes to the Railway volume mount
├── assets/                      # Logo and static assets
├── Dockerfile                    # Playwright/Chromium deps, Railway $PORT handling
├── .dockerignore
└── requirements.txt
```

## Setup

### 1. Clone and install

```bash
git clone https://github.com/Kshitij250/dc-intelligence-hub.git
cd dc-intelligence-hub
python -m venv venv
venv\Scripts\activate        # Windows
pip install -r requirements.txt
playwright install chromium
```

### 2. Set up the database

This project expects a MySQL database. Tables (`users`, `raw_articles`, `company_analyses`) are created automatically on first run via idempotent `CREATE TABLE IF NOT EXISTS` calls in each service module — no manual schema step needed.

### 3. Configure environment variables

Create a `.env` file at the project root:

```bash
# MySQL — used only when Railway's own vars aren't present (see Database/db.py)
DB_HOST=localhost
DB_USER=your_mysql_user
DB_PASSWORD=your_mysql_password
DB_NAME=dc_intelligence_hub

# LLM / RAG
GROQ_API_KEY=your_groq_key

# News
NEWSDATA_API_KEY=your_newsdata_io_key
```

On Railway, `Database/db.py` picks up `MYSQL_URL` (or the individual MySQL plugin variables) automatically — the `.env` values above are only used for local development.

### 4. Run the app

```bash
streamlit run Data_Center_News.py
```

Sign up for an account on first launch, then the News Feed and Company Analysis pages are available from the nav.

## How it works

1. On startup, a singleton background thread (`start_background_scraper` in `Data_Center_News.py`) runs `Scraper/news_scraper.py` every 30 minutes and `Services/newsdata_service.py` every ~4th cycle (to stay under NewsData.io's free-tier quota).
2. Scraped articles are deduplicated (URL + fuzzy title match, catching the same wire story republished under different domains), scored for impact/region/category, and written to MySQL.
3. The News Feed page serializes the latest articles to JSON and injects them into a custom HTML/JS dashboard, which handles filtering, the featured-story carousel, bookmarking, and analytics charts client-side; `st_autorefresh` keeps it current.
4. On the Company Analysis page, entering a company + URL triggers `Services/company_rag_service.py`: a Playwright BFS crawl of the site → text chunking → embedding → storage in ChromaDB, followed by one RAG query per report section via Groq (with automatic fallback across three models and a raw-excerpt degrade path if all are rate-limited).
5. Structured facts (revenue, HQ, founded year, etc.) are extracted strictly from indexed site content first; any gaps are filled from screener.in or a web search, with each field tagged by source so the UI never implies a guess is a stated fact.
6. Generated reports are cached to MySQL via `company_analysis_store.py`, so reopening a previously analyzed company from "Recent Analyses" is instant.

## Deployment

Deployed on Railway via Docker — the `Dockerfile` installs Playwright's Chromium dependencies and binds to Railway's dynamic `$PORT`. ChromaDB persists to a Railway volume mounted at `/app/chroma_store` so the vector index survives redeploys.

---

*Built by [Kshitij250](https://github.com/Kshitij250)*
