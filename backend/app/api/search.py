"""Smart Search API: dedicated Exact / Semantic / Hybrid search with reranking, highlights, and history."""
import re
import time
from typing import Annotated

from fastapi import APIRouter, Depends
from sqlalchemy.orm import Session

from ..core.security import get_current_user
from ..db.models import Feedback, SearchHistory, User
from ..db.session import get_db
from ..rag.qdrant_store import query_vectors
from ..rag.reranker import rerank_documents
from ..schemas.api import FeedbackIn, SearchIn

router = APIRouter(prefix="/api/search", tags=["search"])


def _highlight_excerpt(text: str, query: str) -> str:
    terms = [re.escape(t) for t in query.split() if len(t) > 2]
    if not terms:
        return text[:420]
    pattern = re.compile(r"\b(" + "|".join(terms[:8]) + r")\b", re.IGNORECASE)
    return pattern.sub(r"**\1**", text)


@router.post("")
def smart_search(
    body: SearchIn,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    t0 = time.perf_counter()
    hits = query_vectors(
        body.query,
        user_id=user.id,
        mode=body.mode,
        k=max(body.limit * 2, 20) if body.rerank else body.limit,
        collection_id=body.collection_id,
        document_ids=body.document_ids,
        file_types=body.file_types,
    )
    if body.rerank and body.mode != "exact":
        hits = rerank_documents(body.query, hits, top_n=body.limit)
    else:
        hits = hits[: body.limit]

    latency_ms = round((time.perf_counter() - t0) * 1000)

    db.add(
        SearchHistory(
            user_id=user.id,
            query=body.query.strip(),
            mode=body.mode,
            collection_id=body.collection_id,
            result_count=len(hits),
            latency_ms=latency_ms,
        )
    )
    db.commit()

    results = []
    for rank, (doc, score) in enumerate(hits, start=1):
        results.append(
            {
                "rank": rank,
                "score": round(float(score), 4),
                "chunk_id": doc.metadata.get("chunk_id"),
                "document_id": doc.metadata.get("document_id"),
                "title": doc.metadata.get("title", "Document"),
                "file_type": doc.metadata.get("file_type", ""),
                "collection_id": doc.metadata.get("collection_id") or None,
                "page_number": doc.metadata.get("page_number", 1),
                "section": doc.metadata.get("section", ""),
                "chunk_index": doc.metadata.get("chunk_index", 0),
                "text": doc.page_content,
                "highlighted_text": _highlight_excerpt(doc.page_content, body.query),
            }
        )
    return {
        "query": body.query,
        "mode": body.mode,
        "reranked": body.rerank and body.mode != "exact",
        "latency_ms": latency_ms,
        "total": len(results),
        "results": results,
    }


@router.get("/history")
def search_history(user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    rows = (
        db.query(SearchHistory)
        .filter(SearchHistory.user_id == user.id)
        .order_by(SearchHistory.created_at.desc())
        .limit(20)
        .all()
    )
    return [
        {
            "id": r.id,
            "query": r.query,
            "mode": r.mode,
            "collection_id": r.collection_id,
            "result_count": r.result_count,
            "latency_ms": r.latency_ms,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]


@router.post("/feedback")
def search_feedback(
    body: FeedbackIn,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    fb = Feedback(
        user_id=user.id,
        target_type="search",
        rating=body.rating,
        citation_relevant=body.citation_relevant,
        missing_answer=body.missing_answer,
        comment=body.comment,
    )
    db.add(fb)
    db.commit()
    return {"id": fb.id, "ok": True}
