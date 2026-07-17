# DC Intelligence Hub 📡

AI-powered data center industry intelligence platform. Combines a real-time news aggregator with impact scoring for the data center / AI infrastructure sector, plus a RAG-based company analysis tool that crawls, indexes, and generates AI insights on any company website.

> ⚠️ **Note:** This is a personal project connected to a live MySQL database and third-party APIs. The steps below outline how it's built and roughly how to run it — you'll need your own database and API keys to get a working instance.

<!-- Add 1–2 screenshots or a short GIF of the dashboard here — this does more for a resume/portfolio link than working setup instructions. -->
<!-- ![DC Intelligence Hub dashboard](assets/screenshot.png) -->

---

## What it does

- **News aggregation** — scrapes data center / AI infrastructure news from multiple sources on a background thread, tags each article by category (DC Expansion, AI/GPU, Cloud, Power, Cooling, Investment, M&A) and region (India/Global), and scores it for impact (High/Medium/Low).
- **Live dashboard** — a Streamlit app renders the feed as an interactive HTML/JS dashboard (featured stories, ticker, analytics charts, bookmarking) embedded via `st.iframe`.
- **Company analysis (RAG)** — crawls a given company's website, indexes the content, and uses retrieval-augmented generation to produce AI-written insights about that company.
- **Auto-refreshing & self-healing scraper** — runs as a singleton background thread (via `st.cache_resource`) so Streamlit's re-execution model doesn't spawn duplicate scraper threads; retries automatically if a scrape cycle fails.

## Tech stack

| Layer | Tech |
|---|---|
| Frontend | Streamlit + custom HTML/CSS/JS dashboard (rendered via `st.iframe`) |
| Backend / scraping | Python, BeautifulSoup4, Requests |
| Data | MySQL (via SQLAlchemy) |
| RAG / AI insights | ChromaDB (vector store) + LLM API *(fill in: OpenAI / Anthropic / etc.)* |
| News APIs | NewsData.io |
| Scheduling | Background daemon thread, 30-min scrape cycles |
| Notifications | `plyer` |

## Project structure

```
dc-intelligence-hub/
├── .streamlit/           # Streamlit config (theme, server settings)
├── Database/             # DB models / connection helpers
├── Pages/                # Additional Streamlit pages (multi-page app)
├── Scraper/               # news_scraper.py — scraping logic
├── Services/              # article_service.py, newsdata_service.py — business logic, API wrappers
├── assets/                # Logo and static assets
├── app.py                 # Main entry point — <fill in: RAG company analysis tool / home page>
├── Data_Center_News.py    # News dashboard page
├── backfill_once.py       # One-off script to backfill historical articles into the DB
├── backfill_test.py       # Test/dry-run variant of the backfill script
├── fix_chroma_store.py    # Utility to repair/rebuild the ChromaDB vector store
├── monitor.py             # <fill in: what this monitors>
├── test_articles.py       # Tests for article scraping/scoring
├── dcd_news.html           # Static HTML reference/mockup for the news dashboard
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
```

> **Note:** `requirements.txt` currently lists the core packages (`streamlit`, `pandas`, `beautifulsoup4`, `sqlalchemy`, etc.) but may be missing a few — including a MySQL driver (e.g. `pymysql` or `mysql-connector-python`), `chromadb`, and an LLM SDK. Run the app once and `pip install` anything that errors on import, then add it to `requirements.txt`.

### 2. Set up the database

This project expects a MySQL database.

```sql
CREATE DATABASE dc_intelligence_hub;
```

<!-- Fill in: point to the actual schema — e.g. "run Database/schema.sql" or "tables are auto-created by Database/models.py on first run" -->

### 3. Configure secrets

Create `.streamlit/secrets.toml` (not committed to the repo) with:

```toml
[database]
host = "localhost"
user = "your_mysql_user"
password = "your_mysql_password"
database = "dc_intelligence_hub"

[api_keys]
newsdata_io = "your_newsdata_io_key"
# llm_api_key = "your_openai_or_anthropic_key"
```

<!-- Fill in exact key names once confirmed against Services/article_service.py and Services/newsdata_service.py -->

### 4. (Optional) Backfill historical articles

```bash
python backfill_once.py
```

### 5. Run the app

```bash
streamlit run app.py
```

The news dashboard (`Data_Center_News.py`) is available from the sidebar/nav once the app is running.

## How it works

1. On startup, a background daemon thread (`start_background_scraper` in `Data_Center_News.py`) kicks off a scrape cycle every 30 minutes via `Scraper/news_scraper.py`, plus a NewsData.io fetch every ~2 hours (rate-limited to stay under the free-tier 200 req/day quota).
2. Scraped articles are written to MySQL and scored for impact/region/category in `Services/article_service.py`.
3. The Streamlit page reads the latest articles, serializes them to JSON, and injects them into a custom HTML/JS dashboard rendered via `st.iframe`, which handles filtering, the featured-story carousel, bookmarking, and analytics charts client-side.
4. `st_autorefresh` re-runs the page periodically so the dashboard picks up new articles without a manual reload.
5. The separate company-analysis flow (in `app.py`) crawls a target company's site, indexes it into ChromaDB, and answers questions/generates insights using retrieval-augmented generation.

## Known limitations / TODO

- Logo path has a hardcoded Windows fallback (`C:\TDIOS\assets\...`) — works locally but isn't portable.
- `requirements.txt` needs auditing against actual imports (MySQL driver, ChromaDB, LLM SDK missing).
- No automated tests beyond `test_articles.py`.
- Not currently deployed; requires a live MySQL instance and API keys to run.

---

*Built by [Kshitij250](https://github.com/Kshitij250)*
