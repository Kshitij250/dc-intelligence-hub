"""
Services/company_analysis_store.py

Persists Company Analysis RAG results to MySQL (same DB as raw_articles,
via Database/db.py) so "Recent Analyses" survives app/server restarts.

The vector chunks themselves stay in ChromaDB (Database/chroma_store.py) —
this table only stores the already-generated report (the 7 tab sections)
plus indexing stats, so re-opening a company from "Recent Analyses" is
instant and doesn't re-run the RAG generation.
"""

import json
from sqlalchemy import text
from Database.db import get_engine

engine = get_engine()

_TABLE_READY = False


def init_table():
    """Idempotent — safe to call on every page load."""
    global _TABLE_READY
    if _TABLE_READY:
        return
    ddl = """
    CREATE TABLE IF NOT EXISTS company_analyses (
        id INT AUTO_INCREMENT PRIMARY KEY,
        company_name VARCHAR(255) NOT NULL,
        website_url VARCHAR(500),
        analysis_json LONGTEXT,
        pages_crawled INT DEFAULT 0,
        chunks_stored INT DEFAULT 0,
        domain VARCHAR(255),
        created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
        updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
        UNIQUE KEY uniq_company (company_name)
    )
    """
    with engine.begin() as conn:
        conn.execute(text(ddl))
    _TABLE_READY = True


def save_company_analysis(company_name: str, website_url: str, analysis: dict, stats: dict):
    init_table()
    query = text("""
        INSERT INTO company_analyses
            (company_name, website_url, analysis_json, pages_crawled, chunks_stored, domain)
        VALUES
            (:company_name, :website_url, :analysis_json, :pages_crawled, :chunks_stored, :domain)
        ON DUPLICATE KEY UPDATE
            website_url    = VALUES(website_url),
            analysis_json  = VALUES(analysis_json),
            pages_crawled  = VALUES(pages_crawled),
            chunks_stored  = VALUES(chunks_stored),
            domain         = VALUES(domain),
            updated_at     = CURRENT_TIMESTAMP
    """)
    with engine.begin() as conn:
        conn.execute(query, {
            "company_name": company_name,
            "website_url": website_url,
            "analysis_json": json.dumps(analysis, ensure_ascii=False),
            "pages_crawled": stats.get("pages_crawled", 0),
            "chunks_stored": stats.get("chunks_stored", 0),
            "domain": stats.get("domain", ""),
        })


def get_saved_analysis(company_name: str):
    """Returns {"analysis": {...}, "website_url": ..., "updated_at": ...} or None."""
    init_table()
    query = text("""
        SELECT website_url, analysis_json, updated_at
        FROM company_analyses
        WHERE company_name = :company_name
        LIMIT 1
    """)
    with engine.connect() as conn:
        row = conn.execute(query, {"company_name": company_name}).mappings().first()
    if not row:
        return None
    return {
        "website_url": row["website_url"],
        "analysis": json.loads(row["analysis_json"]) if row["analysis_json"] else {},
        "updated_at": row["updated_at"],
    }


def get_recent_analyses(limit: int = 10):
    """Returns list of {name, url, ts (datetime)} ordered by most recently updated."""
    init_table()
    query = text("""
        SELECT company_name, website_url, updated_at
        FROM company_analyses
        ORDER BY updated_at DESC
        LIMIT :limit
    """)
    with engine.connect() as conn:
        rows = conn.execute(query, {"limit": limit}).mappings().all()
    return [{"name": r["company_name"], "url": r["website_url"], "ts": r["updated_at"]} for r in rows]


def delete_company_analysis(company_name: str):
    init_table()
    query = text("DELETE FROM company_analyses WHERE company_name = :company_name")
    with engine.begin() as conn:
        conn.execute(query, {"company_name": company_name})