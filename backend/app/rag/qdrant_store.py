"""Multi-tenant Qdrant hybrid vector store (dense embeddings + pure-Python BM25 sparse vectors + RRF)."""
import hashlib
import math
import re
import threading
import time
import uuid
from collections import Counter
from functools import lru_cache

from langchain_core.documents import Document
from qdrant_client import QdrantClient, models

from ..core.config import COLLECTION, DATA, QDRANT_API_KEY, QDRANT_URL
from ..services.llm_provider import get_embedding_provider
from .pgvector_store import (
    delete_document_vectors_pg,
    query_vectors_pg,
    upsert_documents_pg,
    use_postgres_vectors,
)

_store_lock = threading.RLock()
_TOKEN_RE = re.compile(r"[a-zA-Z0-9_]{2,}")


def tokenize(text: str) -> list[str]:
    return [t.lower() for t in _TOKEN_RE.findall(text)]


def sparse_bm25_vector(text: str, *, k1: float = 1.5) -> models.SparseVector:
    """Deterministic TF-saturated sparse vector in a 2^20 hash space for Qdrant sparse search."""
    tokens = tokenize(text)
    if not tokens:
        return models.SparseVector(indices=[0], values=[1.0])
    counts = Counter(tokens)
    hashed: dict[int, float] = {}
    for term, tf in counts.items():
        idx = int.from_bytes(hashlib.blake2b(term.encode("utf-8"), digest_size=4).digest(), "little") % 1_048_576
        weight = ((tf * (k1 + 1.0)) / (tf + k1)) * (1.0 + math.log1p(len(term) / 4.0))
        hashed[idx] = hashed.get(idx, 0.0) + weight
    items = sorted(hashed.items())
    return models.SparseVector(indices=[k for k, _ in items], values=[float(v) for _, v in items])


def qdrant_client() -> QdrantClient:
    with _store_lock:
        return _cached_client()


_indexed_collections: set[str] = set()


@lru_cache(maxsize=1)
def _cached_client() -> QdrantClient:
    if QDRANT_URL:
        return QdrantClient(url=QDRANT_URL, api_key=QDRANT_API_KEY or None)
    return QdrantClient(path=str(DATA / "qdrant"))


def ensure_collection() -> tuple[QdrantClient, int]:
    emb, dim, _ = get_embedding_provider()
    client = qdrant_client()
    with _store_lock:
        if not client.collection_exists(COLLECTION):
            client.create_collection(
                collection_name=COLLECTION,
                vectors_config={"dense": models.VectorParams(size=dim, distance=models.Distance.COSINE)},
                sparse_vectors_config={"sparse": models.SparseVectorParams()},
            )
        if QDRANT_URL and COLLECTION not in _indexed_collections:
            for field in ("user_id", "collection_id", "document_id", "file_type"):
                try:
                    client.create_payload_index(
                        collection_name=COLLECTION,
                        field_name=field,
                        field_schema=models.PayloadSchemaType.KEYWORD,
                    )
                except Exception:
                    pass
            _indexed_collections.add(COLLECTION)
    return client, dim


def tenant_filter(
    *,
    user_id: str,
    collection_id: str | None = None,
    document_ids: list[str] | None = None,
    file_types: list[str] | None = None,
) -> models.Filter:
    """Mandatory tenant isolation filter on every Qdrant query."""
    must = [models.FieldCondition(key="user_id", match=models.MatchValue(value=user_id))]
    if collection_id:
        must.append(models.FieldCondition(key="collection_id", match=models.MatchValue(value=collection_id)))
    if document_ids:
        must.append(models.FieldCondition(key="document_id", match=models.MatchAny(any=document_ids)))
    if file_types:
        must.append(models.FieldCondition(key="file_type", match=models.MatchAny(any=file_types)))
    return models.Filter(must=must)


def upsert_documents(docs: list[Document], batch_size: int = 32) -> None:
    if not docs:
        return
    if use_postgres_vectors():
        upsert_documents_pg(docs, batch_size=batch_size)
        return
    client, _ = ensure_collection()
    emb, _, _ = get_embedding_provider()
    for start in range(0, len(docs), batch_size):
        batch = docs[start : start + batch_size]
        dense_vectors = None
        for attempt in range(4):
            try:
                dense_vectors = emb.embed_documents([d.page_content for d in batch])
                break
            except Exception as err:
                retryable = any(
                    w in str(err).lower()
                    for w in ("429", "503", "502", "504", "rate limit", "resource_exhausted", "timeout", "timed out", "connection")
                )
                if not retryable or attempt == 3:
                    raise
                time.sleep(5 * (attempt + 1))
        points = []
        for doc, dense_vec in zip(batch, dense_vectors):
            chunk_id = doc.metadata.get("chunk_id") or uuid.uuid4().hex
            point_id = str(uuid.uuid5(uuid.NAMESPACE_DNS, chunk_id))
            payload = {
                "page_content": doc.page_content,
                **doc.metadata,
            }
            points.append(
                models.PointStruct(
                    id=point_id,
                    vector={
                        "dense": dense_vec,
                        "sparse": sparse_bm25_vector(doc.page_content),
                    },
                    payload=payload,
                )
            )
        with _store_lock:
            client.upsert(collection_name=COLLECTION, points=points)


def delete_document_vectors(*, user_id: str, document_id: str) -> None:
    if use_postgres_vectors():
        delete_document_vectors_pg(user_id=user_id, document_id=document_id)
        return
    with _store_lock:
        client = qdrant_client()
        if not client.collection_exists(COLLECTION):
            return
        client.delete(
            collection_name=COLLECTION,
            points_selector=models.FilterSelector(
                filter=tenant_filter(user_id=user_id, document_ids=[document_id])
            ),
        )


def _point_to_doc(point) -> tuple[Document, float]:
    payload = point.payload or {}
    text = payload.get("page_content", "")
    meta = {k: v for k, v in payload.items() if k != "page_content"}
    return Document(page_content=text, metadata=meta), float(getattr(point, "score", 0.0) or 0.0)


def query_vectors(
    query: str,
    *,
    user_id: str,
    mode: str = "hybrid",
    k: int = 20,
    collection_id: str | None = None,
    document_ids: list[str] | None = None,
    file_types: list[str] | None = None,
) -> list[tuple[Document, float]]:
    """Run semantic (dense), exact (sparse), or hybrid (RRF) search with mandatory tenant filter."""
    if use_postgres_vectors():
        return query_vectors_pg(
            query,
            user_id=user_id,
            mode=mode,
            k=k,
            collection_id=collection_id,
            document_ids=document_ids,
            file_types=file_types,
        )
    client, _ = ensure_collection()
    emb, _, _ = get_embedding_provider()
    q_filter = tenant_filter(
        user_id=user_id,
        collection_id=collection_id,
        document_ids=document_ids,
        file_types=file_types,
    )

    if mode == "semantic":
        dense = emb.embed_query(query)
        with _store_lock:
            res = client.query_points(
                collection_name=COLLECTION,
                query=dense,
                using="dense",
                query_filter=q_filter,
                limit=k,
                with_payload=True,
            )
        return [_point_to_doc(p) for p in res.points]

    if mode == "exact":
        sparse = sparse_bm25_vector(query)
        with _store_lock:
            res = client.query_points(
                collection_name=COLLECTION,
                query=sparse,
                using="sparse",
                query_filter=q_filter,
                limit=k,
                with_payload=True,
            )
        return [_point_to_doc(p) for p in res.points]

    # Default: Hybrid search with Reciprocal Rank Fusion (RRF)
    dense = emb.embed_query(query)
    sparse = sparse_bm25_vector(query)
    with _store_lock:
        res = client.query_points(
            collection_name=COLLECTION,
            prefetch=[
                models.Prefetch(query=dense, using="dense", limit=max(k * 2, 20), filter=q_filter),
                models.Prefetch(query=sparse, using="sparse", limit=max(k * 2, 20), filter=q_filter),
            ],
            query=models.FusionQuery(fusion=models.Fusion.RRF),
            limit=k,
            with_payload=True,
        )
    return [_point_to_doc(p) for p in res.points]
