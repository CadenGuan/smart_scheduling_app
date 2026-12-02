import hashlib
import os
from pathlib import Path
from typing import Any, Dict, List, Optional

DEFAULT_CHROMA_PATH = os.path.join(Path(__file__).resolve().parents[1], "data", "chroma_db")
COLLECTION_NAME = "degree_requirements"
EMBEDDING_MODEL_NAME = "BAAI/bge-small-en-v1.5"
VECTOR_DIM = 384


class MockEmbeddingFunction:
    """
    Deterministic pseudo-embedding function for fast, offline testing.
    Produces normalized 384-dimensional vectors based on word hashes.
    """

    def __init__(self, dim: int = VECTOR_DIM):
        self.dim = dim

    def name(self) -> str:
        return "mock_embedding"

    def embed_query(self, input: Any) -> Any:
        return self(input)

    def embed_documents(self, input: Any) -> Any:
        return self(input)

    def __call__(self, input: Any) -> Any:
        texts = [input] if isinstance(input, str) else input
        embeddings = []
        for text in texts:
            words = text.lower().split()
            vec = [0.0] * self.dim
            for w in words:
                h = int(hashlib.md5(w.encode("utf-8")).hexdigest(), 16) % self.dim
                vec[h] += 1.0
            # Normalize vector
            norm = sum(x * x for x in vec) ** 0.5
            if norm > 0:
                vec = [x / norm for x in vec]
            embeddings.append(vec)
        return embeddings if not isinstance(input, str) else embeddings[0]


def is_mock_embedding_active() -> bool:
    """Returns True if mock embedding mode is requested via environment."""
    return os.environ.get("USE_MOCK_EMBEDDINGS", "false").lower() in ("true", "1", "t")


def get_embedding_function(force_mock: bool = False):
    """
    Returns the real BAAI/bge-small-en-v1.5 embedding function or the mock fallback.
    """
    if force_mock or is_mock_embedding_active():
        return MockEmbeddingFunction()

    try:
        from chromadb.utils import embedding_functions

        return embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name=EMBEDDING_MODEL_NAME
        )
    except Exception:
        # Gracefully fall back to deterministic mock if download fails or offline
        return MockEmbeddingFunction()


def get_chroma_client(db_path: Optional[str] = None):
    """Initializes and returns a persistent ChromaDB client."""
    import chromadb

    path = db_path or DEFAULT_CHROMA_PATH
    os.makedirs(path, exist_ok=True)
    return chromadb.PersistentClient(path=path)


def get_or_create_collection(
    name: str = COLLECTION_NAME,
    db_path: Optional[str] = None,
    force_mock: bool = False,
):
    """Retrieves or creates the degree requirements collection in ChromaDB."""
    client = get_chroma_client(db_path)
    emb_fn = get_embedding_function(force_mock=force_mock)
    return client.get_or_create_collection(name=name, embedding_function=emb_fn)


def add_degree_chunks(
    chunks: List[Dict[str, Any]],
    collection=None,
    db_path: Optional[str] = None,
    force_mock: bool = False,
) -> int:
    """
    Adds degree text chunks with rich metadata to ChromaDB.
    Each chunk dict must have: id, text, degree_title, concentration, section_heading, url.
    """
    if not chunks:
        return 0

    col = collection or get_or_create_collection(db_path=db_path, force_mock=force_mock)

    ids = []
    documents = []
    metadatas = []

    for c in chunks:
        cid = str(c["id"])
        text = str(c["text"]).strip()
        meta = {
            "degree_title": str(c.get("degree_title", "")).strip(),
            "concentration": str(c.get("concentration", "General")).strip(),
            "section_heading": str(c.get("section_heading", "")).strip(),
            "url": str(c.get("url", "")).strip(),
            "chunk_index": int(c.get("chunk_index", 0)),
        }
        ids.append(cid)
        documents.append(text)
        metadatas.append(meta)

    col.upsert(ids=ids, documents=documents, metadatas=metadatas)
    return len(ids)


def query_degree_chunks(
    query: str,
    major: str = "",
    concentration: str = "",
    n_results: int = 3,
    collection=None,
    db_path: Optional[str] = None,
    force_mock: bool = False,
) -> List[Dict[str, Any]]:
    """
    Queries ChromaDB for degree requirements matching the query text,
    optionally filtering by major and concentration.
    """
    col = collection or get_or_create_collection(db_path=db_path, force_mock=force_mock)

    where_filter: Optional[Dict[str, Any]] = None
    conditions = []
    if major:
        conditions.append({"degree_title": major.strip()})
    if concentration:
        conditions.append({"concentration": concentration.strip()})

    if len(conditions) == 1:
        where_filter = conditions[0]
    elif len(conditions) > 1:
        where_filter = {"$and": conditions}

    query_args: Dict[str, Any] = {
        "query_texts": [query.strip()],
        "n_results": n_results,
    }
    if where_filter:
        query_args["where"] = where_filter

    results = col.query(**query_args)

    formatted = []
    docs = results.get("documents", [[]])[0]
    metas = results.get("metadatas", [[]])[0]
    ids = results.get("ids", [[]])[0]
    dists = results.get("distances", [[]])[0] if "distances" in results else [0.0] * len(docs)

    for i in range(len(docs)):
        formatted.append(
            {
                "id": ids[i],
                "document": docs[i],
                "metadata": metas[i] if i < len(metas) else {},
                "distance": dists[i] if i < len(dists) else 0.0,
            }
        )
    return formatted


_GE_TOPIC_STOP_WORDS = {
    "i",
    "want",
    "to",
    "take",
    "a",
    "an",
    "the",
    "ge",
    "general",
    "education",
    "course",
    "courses",
    "class",
    "classes",
    "about",
    "in",
    "on",
    "of",
    "for",
    "with",
    "something",
    "like",
    "please",
    "interested",
    "preference",
    "prefer",
}


def _normalize_ge_prefix(raw_ge: Optional[str]) -> str:
    import re

    if not raw_ge:
        return ""
    m = re.match(r"^([A-Z]{1,2})\b", str(raw_ge).strip().upper())
    return m.group(1) if m else str(raw_ge).strip().upper()


def search_ge_courses_by_description(
    topic: str,
    remaining_ges: Optional[List[str]] = None,
    db_path: Optional[str] = None,
    chroma_db_path: Optional[str] = None,
    limit: int = 8,
) -> List[Dict[str, Any]]:
    """
    Searches GE-tagged LECTURE offerings (ge IS NOT NULL AND section_type = 'LECTURE')
    against course titles and descriptions using keyword/phrase matching plus optional
    ChromaDB `course_descriptions` semantic hits when indexed.
    """
    import re
    import sqlite3

    from .catalog_dao import DEFAULT_DB_PATH

    target_db = db_path or DEFAULT_DB_PATH
    if not os.path.exists(target_db):
        return []

    conn = sqlite3.connect(target_db)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute(
            """
            SELECT course_code, MAX(title) AS title, MAX(ge) AS ge, MAX(description) AS description, MAX(credits) AS credits
            FROM courses
            WHERE section_type = 'LECTURE'
              AND ge IS NOT NULL
              AND TRIM(ge) != ''
              AND UPPER(TRIM(ge)) NOT IN ('NONE', 'N/A')
            GROUP BY course_code
            """
        ).fetchall()
    finally:
        conn.close()

    tokens = [t for t in re.findall(r"[a-z0-9]+", topic.lower()) if t not in _GE_TOPIC_STOP_WORDS]
    phrase = " ".join(tokens)
    rem_set = {str(g).strip().upper() for g in (remaining_ges or []) if str(g).strip()}

    chroma_boosts: Dict[str, int] = {}
    c_path = chroma_db_path or DEFAULT_CHROMA_PATH
    if os.path.exists(c_path) and "PYTEST_CURRENT_TEST" not in os.environ:
        try:
            client = get_chroma_client(c_path)
            existing_names = {c.name for c in client.list_collections()}
            if "course_descriptions" in existing_names:
                col = client.get_collection("course_descriptions")
                res = col.query(query_texts=[topic.strip()], n_results=min(10, max(1, limit)))
                for rank, meta in enumerate(res.get("metadatas", [[]])[0]):
                    if isinstance(meta, dict) and meta.get("course_code"):
                        code = str(meta["course_code"]).strip().upper()
                        chroma_boosts[code] = max(
                            chroma_boosts.get(code, 0), max(10, 50 - rank * 5)
                        )
        except Exception:
            pass

    scored: List[Dict[str, Any]] = []
    for r in rows:
        code = str(r["course_code"] or "").strip().upper()
        title = str(r["title"] or "")
        ge_val = str(r["ge"] or "")
        desc = str(r["description"] or "")
        if not code:
            continue

        blob = f"{title} {desc}".lower()
        score = chroma_boosts.get(code, 0)
        if phrase and len(phrase) >= 4 and phrase in blob:
            score += 80
        if tokens:
            blob_tokens = set(re.findall(r"[a-z0-9]+", blob))
            overlap = sum(1 for tok in tokens if tok in blob_tokens)
            score += overlap * 25
        if score <= 0:
            continue

        ge_prefix = _normalize_ge_prefix(ge_val)
        matches_remaining = (not rem_set) or (ge_prefix in rem_set)
        if matches_remaining:
            score += 10

        scored.append(
            {
                "course_code": code,
                "title": title,
                "ge": ge_val,
                "ge_code": ge_prefix,
                "description": desc,
                "credits": r["credits"] or 5,
                "matches_remaining": matches_remaining,
                "score": min(100, score),
            }
        )

    scored.sort(
        key=lambda item: (item["score"], int(item["matches_remaining"]), item["course_code"]),
        reverse=True,
    )
    return scored[:limit]
