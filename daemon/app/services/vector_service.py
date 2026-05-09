"""
Local vector store using ChromaDB — runs fully embedded, no Docker needed.
Data stored in .devmemory/vectors/ inside the repo.
"""
import logging
from app.database import get_collection

logger = logging.getLogger(__name__)

_model = None


def _get_model():
    global _model
    if _model is None:
        try:
            from sentence_transformers import SentenceTransformer
            _model = SentenceTransformer("sentence-transformers/all-MiniLM-L6-v2")
            logger.info("Embedding model loaded")
        except ImportError:
            logger.warning("sentence-transformers not installed; semantic search disabled")
    return _model


def embed(text: str) -> list[float] | None:
    model = _get_model()
    if model is None:
        return None
    return model.encode(text, normalize_embeddings=True).tolist()


def _flatten_analysis(analysis: dict) -> str:
    parts = [
        analysis.get("summary", ""),
        analysis.get("commit_message", ""),
        " ".join(analysis.get("affected_areas", [])),
        " ".join(analysis.get("tags", [])),
        analysis.get("migration_notes", "") or "",
    ]
    for event in analysis.get("change_events", []):
        parts.append(event.get("description", ""))
    return " ".join(p for p in parts if p)


def store(
    vector_dir: str,
    analysis_id: str,
    commit_sha: str,
    author_email: str,
    branch: str,
    changed_files: list[str],
    analysis: dict,
) -> bool:
    text = _flatten_analysis(analysis)
    vector = embed(text)
    if vector is None:
        return False

    collection = get_collection(vector_dir)
    collection.upsert(
        ids=[analysis_id],
        embeddings=[vector],
        documents=[text],
        metadatas=[{
            "commit_sha": commit_sha,
            "author_email": author_email,
            "branch": branch,
            "files": ",".join(changed_files[:20]),
            "change_type": analysis.get("change_type", ""),
            "is_breaking": str(analysis.get("is_breaking", False)),
            "impact_score": str(analysis.get("impact_score", 0)),
            "summary": analysis.get("summary", "")[:500],
        }],
    )
    return True


def search(
    vector_dir: str,
    query: str,
    limit: int = 10,
    file_filter: list[str] | None = None,
) -> list[dict]:
    vector = embed(query)
    if vector is None:
        return []

    collection = get_collection(vector_dir)
    where = None
    # ChromaDB doesn't support OR across array values easily;
    # do client-side filtering for file matches
    try:
        results = collection.query(
            query_embeddings=[vector],
            n_results=min(limit * 2, collection.count() or 1),
            include=["metadatas", "distances", "documents"],
        )
    except Exception as e:
        logger.warning(f"Vector search failed: {e}")
        return []

    hits = []
    ids = results.get("ids", [[]])[0]
    metas = results.get("metadatas", [[]])[0]
    distances = results.get("distances", [[]])[0]

    for i, (doc_id, meta, dist) in enumerate(zip(ids, metas, distances)):
        if file_filter:
            file_str = meta.get("files", "")
            if not any(f in file_str for f in file_filter):
                continue
        hits.append({
            "analysis_id": doc_id,
            "score": 1 - dist,  # cosine distance → similarity
            "commit_sha": meta.get("commit_sha"),
            "summary": meta.get("summary"),
            "change_type": meta.get("change_type"),
            "is_breaking": meta.get("is_breaking") == "True",
            "impact_score": float(meta.get("impact_score", 0)),
        })

    return hits[:limit]
