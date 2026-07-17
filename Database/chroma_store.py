"""
Database/chroma_store.py

Improved persistent ChromaDB wrapper for Company Analysis RAG.
Fixes:
- Stable unique IDs across re-indexes/batches (prevents collisions)
- Safer collection listing/deletion
- Better stats and metadata handling
- Input validation and defensive guards
"""

import os
import re
import hashlib
from typing import Any

import chromadb
from chromadb.utils import embedding_functions

CHROMA_PATH = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "chroma_store"
)

_client = None
_embedding_fn = None


def get_client():
    global _client
    if _client is None:
        os.makedirs(CHROMA_PATH, exist_ok=True)
        _client = chromadb.PersistentClient(path=CHROMA_PATH)
    return _client


def get_embedding_fn():
    global _embedding_fn
    if _embedding_fn is None:
        _embedding_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name="all-MiniLM-L6-v2"
        )
    return _embedding_fn


def slugify_company(company_name: str) -> str:
    slug = re.sub(r"[^a-z0-9_-]+", "-", (company_name or "").strip().lower())
    slug = re.sub(r"-{2,}", "-", slug).strip("-")
    if len(slug) < 3:
        slug = f"co-{slug or 'x'}"
    return slug[:63]


def _stable_chunk_id(company_slug: str, idx: int, chunk: str, meta: dict[str, Any]) -> str:
    raw = f"{company_slug}|{idx}|{meta.get('url','')}|{meta.get('title','')}|{chunk}"
    h = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:16]
    return f"{company_slug}-{idx}-{h}"


def get_or_create_collection(company_name: str):
    client = get_client()
    name = slugify_company(company_name)
    return client.get_or_create_collection(
        name=name,
        embedding_function=get_embedding_fn(),
        metadata={"company_name": company_name},
    )


def collection_exists(company_name: str) -> bool:
    client = get_client()
    name = slugify_company(company_name)
    try:
        # Works across Chroma versions
        collections = client.list_collections()
        for c in collections:
            if getattr(c, "name", None) == name or c == name:
                return True
        return False
    except Exception:
        return False


def delete_company_collection(company_name: str):
    client = get_client()
    name = slugify_company(company_name)
    try:
        client.delete_collection(name=name)
    except Exception:
        pass


def add_chunks(company_name: str, chunks: list[str], metadatas: list[dict]):
    if not chunks:
        return
    if len(chunks) != len(metadatas):
        raise ValueError("chunks and metadatas must have the same length")

    collection = get_or_create_collection(company_name)
    company_slug = slugify_company(company_name)

    clean_chunks = [c if isinstance(c, str) else str(c) for c in chunks]
    clean_meta = [m if isinstance(m, dict) else {} for m in metadatas]
    ids = [
        _stable_chunk_id(company_slug, i, clean_chunks[i], clean_meta[i])
        for i in range(len(clean_chunks))
    ]

    BATCH = 200
    for start in range(0, len(clean_chunks), BATCH):
        end = min(start + BATCH, len(clean_chunks))
        collection.add(
            documents=clean_chunks[start:end],
            metadatas=clean_meta[start:end],
            ids=ids[start:end],
        )


def query_chunks(company_name: str, question: str, top_k: int = 5):
    if not question or not collection_exists(company_name):
        return []

    collection = get_or_create_collection(company_name)
    count = collection.count()
    if count <= 0:
        return []

    result = collection.query(
        query_texts=[question],
        n_results=min(max(1, int(top_k)), count),
    )

    docs = result.get("documents", [[]])[0]
    metas = result.get("metadatas", [[]])[0]
    out = []
    for doc, meta in zip(docs, metas):
        meta = meta or {}
        out.append({
            "text": doc or "",
            "url": meta.get("url", ""),
            "title": meta.get("title", ""),
        })
    return out


def get_collection_stats(company_name: str) -> dict:
    if not collection_exists(company_name):
        return {"chunks": 0, "pages": 0, "documents": 0}

    collection = get_or_create_collection(company_name)
    n = collection.count()
    pages = 0

    try:
        data = collection.get(include=["metadatas"])
        all_meta = data.get("metadatas", []) or []
        pages = len({(m or {}).get("url", "") for m in all_meta if (m or {}).get("url", "")})
    except Exception:
        pages = 0

    return {"chunks": n, "pages": pages, "documents": pages}
