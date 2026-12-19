"""Multi-tenant PostgreSQL pgvector + tsvector + RRF hybrid vector store (Supabase compatible)."""
import json
import re
import threading
import time
from collections import defaultdict

from langchain_core.documents import Document
from sqlalchemy import text

from ..core.config import DATABASE_URL
from ..db.session import engine
from ..services.llm_provider import get_embedding_provider

_pg_lock = threading.RLock()
_pg_initialized = False
_vec_type = "vector"
_SAFE_IDENT = re.compile(r"^[a-zA-Z_][a-zA-Z0-9_]*$")


def use_postgres_vectors() -> bool:
    """Use Postgres pgvector automatically when QDRANT_URL is unset and DATABASE_URL is PostgreSQL."""
    from ..core.config import QDRANT_URL

    return not QDRANT_URL and DATABASE_URL.startswith("postgresql")


def _vector_literal(vec: list[float]) -> str:
    return "[" + ",".join(f"{float(v):.8f}" for v in vec) + "]"


def rrf_fuse(
    dense_hits: list[tuple[str, Document]],
    sparse_hits: list[tuple[str, Document]],
    *,
    k: int = 20,
    rrf_k: int = 60,
) -> list[tuple[Document, float]]:
    """Combine dense and sparse rankings via Reciprocal Rank Fusion."""
    scores: dict[str, float] = defaultdict(float)
    docs_by_id: dict[str, Document] = {}
    for rank, (cid, doc) in enumerate(dense_hits, start=1):
        scores[cid] += 1.0 / (rrf_k + rank)
        docs_by_id[cid] = doc
    for rank, (cid, doc) in enumerate(sparse_hits, start=1):
        scores[cid] += 1.0 / (rrf_k + rank)
        docs_by_id.setdefault(cid, doc)
    ordered = sorted(scores.items(), key=lambda item: item[1], reverse=True)[:k]
    return [(docs_by_id[cid], float(score)) for cid, score in ordered]


def ensure_pgvector_table() -> tuple[int, str]:
    """Ensure pgvector extension, contextly_vectors table, and indexes exist."""
    global _pg_initialized, _vec_type
    _, dim, _ = get_embedding_provider()
    with _pg_lock:
        if _pg_initialized:
            return dim, _vec_type
        with engine.begin() as conn:
            ext_ns = conn.execute(
                text(
                    "SELECT n.nspname FROM pg_extension e "
                    "JOIN pg_namespace n ON e.extnamespace = n.oid "
                    "WHERE e.extname = 'vector'"
                )
            ).scalar()
            if not ext_ns:
                try:
                    conn.execute(text("CREATE SCHEMA IF NOT EXISTS extensions"))
                    conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector WITH SCHEMA extensions"))
                except Exception:
                    conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
                ext_ns = conn.execute(
                    text(
                        "SELECT n.nspname FROM pg_extension e "
                        "JOIN pg_namespace n ON e.extnamespace = n.oid "
                        "WHERE e.extname = 'vector'"
                    )
                ).scalar() or "public"
            if not _SAFE_IDENT.match(ext_ns):
                ext_ns = "public"
            _vec_type = f"{ext_ns}.vector"

            conn.execute(
                text(
                    f"""
                    CREATE TABLE IF NOT EXISTS contextly_vectors (
                        chunk_id TEXT PRIMARY KEY,
                        user_id TEXT NOT NULL,
                        collection_id TEXT NOT NULL DEFAULT '',
                        document_id TEXT NOT NULL,
                        file_type TEXT NOT NULL DEFAULT 'txt',
                        page_content TEXT NOT NULL,
                        metadata_json JSONB NOT NULL,
                        embedding {_vec_type}({int(dim)}) NOT NULL,
                        tsv TSVECTOR GENERATED ALWAYS AS (to_tsvector('english', page_content)) STORED
                    )
                    """
                )
            )
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_ctx_vec_user_doc ON contextly_vectors (user_id, document_id)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_ctx_vec_user_coll ON contextly_vectors (user_id, collection_id)"))
            conn.execute(text("CREATE INDEX IF NOT EXISTS ix_ctx_vec_tsv ON contextly_vectors USING GIN (tsv)"))
        if int(dim) <= 2000:
            try:
                with engine.begin() as conn:
                    conn.execute(
                        text(
                            f"CREATE INDEX IF NOT EXISTS ix_ctx_vec_hnsw ON contextly_vectors "
                            f"USING hnsw (embedding {ext_ns}.vector_cosine_ops)"
                        )
                    )
            except Exception:
                pass
        _pg_initialized = True
        return dim, _vec_type


def _embed_with_retry(emb, texts: list[str]) -> list[list[float]]:
    for attempt in range(4):
        try:
            return emb.embed_documents(texts)
        except Exception as err:
            retryable = any(
                w in str(err).lower()
                for w in ("429", "503", "502", "504", "rate limit", "resource_exhausted", "timeout", "timed out", "connection")
            )
            if not retryable or attempt == 3:
                raise
            time.sleep(5 * (attempt + 1))
    return []


def upsert_documents_pg(docs: list[Document], batch_size: int = 32) -> None:
    if not docs:
        return
    _, vec_type = ensure_pgvector_table()
    emb, _, _ = get_embedding_provider()
    sql = text(
        f"""
        INSERT INTO contextly_vectors
            (chunk_id, user_id, collection_id, document_id, file_type, page_content, metadata_json, embedding)
        VALUES
            (:chunk_id, :user_id, :collection_id, :document_id, :file_type, :page_content, CAST(:metadata_json AS jsonb), CAST(:embedding AS {vec_type}))
        ON CONFLICT (chunk_id) DO UPDATE SET
            user_id = EXCLUDED.user_id,
            collection_id = EXCLUDED.collection_id,
            document_id = EXCLUDED.document_id,
            file_type = EXCLUDED.file_type,
            page_content = EXCLUDED.page_content,
            metadata_json = EXCLUDED.metadata_json,
            embedding = EXCLUDED.embedding
        """
    )
    for start in range(0, len(docs), batch_size):
        batch = docs[start : start + batch_size]
        dense_vectors = _embed_with_retry(emb, [d.page_content for d in batch])
        rows = [
            {
                "chunk_id": str(doc.metadata.get("chunk_id") or f"{doc.metadata.get('document_id', '')}:{start + i}"),
                "user_id": str(doc.metadata.get("user_id", "")),
                "collection_id": str(doc.metadata.get("collection_id") or ""),
                "document_id": str(doc.metadata.get("document_id") or doc.metadata.get("source_id") or ""),
                "file_type": str(doc.metadata.get("file_type") or "txt"),
                "page_content": doc.page_content,
                "metadata_json": json.dumps(doc.metadata),
                "embedding": _vector_literal(vec),
            }
            for i, (doc, vec) in enumerate(zip(batch, dense_vectors))
        ]
        with engine.begin() as conn:
            conn.execute(sql, rows)


def delete_document_vectors_pg(*, user_id: str, document_id: str) -> None:
    ensure_pgvector_table()
    with engine.begin() as conn:
        conn.execute(
            text("DELETE FROM contextly_vectors WHERE user_id = :user_id AND document_id = :document_id"),
            {"user_id": user_id, "document_id": document_id},
        )


def _where_clause(
    *,
    user_id: str,
    collection_id: str | None = None,
    document_ids: list[str] | None = None,
    file_types: list[str] | None = None,
) -> tuple[str, dict]:
    clauses = ["user_id = :user_id"]
    params: dict = {"user_id": user_id}
    if collection_id:
        clauses.append("collection_id = :collection_id")
        params["collection_id"] = collection_id
    if document_ids:
        clauses.append("document_id = ANY(:document_ids)")
        params["document_ids"] = list(document_ids)
    if file_types:
        clauses.append("file_type = ANY(:file_types)")
        params["file_types"] = list(file_types)
    return " AND ".join(clauses), params


def _row_to_doc(row) -> tuple[str, Document, float]:
    meta = row.metadata_json if isinstance(row.metadata_json, dict) else json.loads(row.metadata_json or "{}")
    return str(row.chunk_id), Document(page_content=row.page_content, metadata=meta), float(row.score or 0.0)


def query_vectors_pg(
    query: str,
    *,
    user_id: str,
    mode: str = "hybrid",
    k: int = 20,
    collection_id: str | None = None,
    document_ids: list[str] | None = None,
    file_types: list[str] | None = None,
) -> list[tuple[Document, float]]:
    _, vec_type = ensure_pgvector_table()
    where_sql, params = _where_clause(
        user_id=user_id,
        collection_id=collection_id,
        document_ids=document_ids,
        file_types=file_types,
    )
    emb, _, _ = get_embedding_provider()

    def run_dense(limit: int) -> list[tuple[str, Document, float]]:
        qvec = _vector_literal(emb.embed_query(query))
        sql = text(
            f"""
            SELECT chunk_id, page_content, metadata_json,
                   (1.0 - (embedding <=> CAST(:qvec AS {vec_type}))) AS score
            FROM contextly_vectors
            WHERE {where_sql}
            ORDER BY embedding <=> CAST(:qvec AS {vec_type}) ASC
            LIMIT :limit
            """
        )
        with engine.connect() as conn:
            rows = conn.execute(sql, {**params, "qvec": qvec, "limit": limit}).fetchall()
        return [_row_to_doc(r) for r in rows]

    def run_sparse(limit: int) -> list[tuple[str, Document, float]]:
        terms = [t.lower() for t in re.findall(r"[a-zA-Z0-9_]{2,}", query)]
        ilike = f"%{query.strip()}%" if query.strip() else "%"
        sql = text(
            f"""
            SELECT chunk_id, page_content, metadata_json,
                   (
                     COALESCE(ts_rank_cd(tsv, websearch_to_tsquery('english', :q)), 0.0)
                     + CASE WHEN page_content ILIKE :ilike THEN 0.5 ELSE 0.0 END
                   ) AS score
            FROM contextly_vectors
            WHERE {where_sql}
              AND (
                tsv @@ websearch_to_tsquery('english', :q)
                OR tsv @@ plainto_tsquery('english', :q)
                OR (:has_terms AND page_content ILIKE :ilike)
              )
            ORDER BY score DESC
            LIMIT :limit
            """
        )
        with engine.connect() as conn:
            rows = conn.execute(
                sql,
                {**params, "q": query, "ilike": ilike, "has_terms": bool(terms and query.strip()), "limit": limit},
            ).fetchall()
        return [_row_to_doc(r) for r in rows]

    if mode == "semantic":
        return [(doc, score) for _, doc, score in run_dense(k)]
    if mode == "exact":
        return [(doc, score) for _, doc, score in run_sparse(k)]

    candidate_k = max(k * 2, 20)
    dense = [(cid, doc) for cid, doc, _ in run_dense(candidate_k)]
    sparse = [(cid, doc) for cid, doc, _ in run_sparse(candidate_k)]
    return rrf_fuse(dense, sparse, k=k)
