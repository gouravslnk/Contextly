"""Heading-aware recursive splitting + embedding-guided semantic chunking."""
import math
import re

from langchain_core.documents import Document
from langchain_text_splitters import MarkdownHeaderTextSplitter, RecursiveCharacterTextSplitter

from ..core.config import CHUNK_OVERLAP, CHUNK_SIZE, SEMANTIC_CHUNKING
from .extractors import ExtractedDocument

_headers = MarkdownHeaderTextSplitter(
    headers_to_split_on=[("#", "h1"), ("##", "h2"), ("###", "h3")],
    strip_headers=False,
)
_recursive = RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)


def _cosine(a: list[float], b: list[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b))
    na = math.sqrt(sum(x * x for x in a)) or 1.0
    nb = math.sqrt(sum(y * y for y in b)) or 1.0
    return dot / (na * nb)


def _semantic_split(text: str, embed_fn=None) -> list[str]:
    """Group consecutive sentences by semantic similarity, bounded by CHUNK_SIZE."""
    if len(text) <= CHUNK_SIZE or not SEMANTIC_CHUNKING or embed_fn is None:
        return _recursive.split_text(text)

    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    if len(sentences) <= 4:
        return _recursive.split_text(text)

    # Cap sentence embedding fan-out on very large sections so ingestion stays fast
    if len(sentences) > 60:
        return _recursive.split_text(text)

    try:
        vectors = embed_fn(sentences)
    except Exception:
        return _recursive.split_text(text)

    sims = [_cosine(vectors[i], vectors[i + 1]) for i in range(len(vectors) - 1)]
    threshold = (sum(sims) / len(sims)) - 0.12 if sims else 0.5

    chunks: list[str] = []
    current: list[str] = [sentences[0]]
    current_len = len(sentences[0])

    for idx, sent in enumerate(sentences[1:], start=0):
        sim = sims[idx]
        would_exceed = current_len + 1 + len(sent) > CHUNK_SIZE
        semantic_break = sim < threshold and current_len >= CHUNK_SIZE // 3
        if would_exceed or semantic_break:
            chunks.append(" ".join(current))
            # Keep 1-sentence overlap for continuity
            overlap_seed = current[-1] if len(current[-1]) < CHUNK_OVERLAP else ""
            current = [overlap_seed, sent] if overlap_seed else [sent]
            current_len = sum(len(x) for x in current)
        else:
            current.append(sent)
            current_len += 1 + len(sent)
    if current:
        chunks.append(" ".join(current))
    return [c for c in chunks if c.strip()]


def chunk_extracted_document(
    extracted: ExtractedDocument,
    *,
    document_id: str,
    user_id: str,
    collection_id: str | None,
    title: str,
    embed_fn=None,
) -> list[Document]:
    """Produce metadata-rich Document chunks with page_number, section, and chunk_index."""
    docs: list[Document] = []
    chunk_index = 0

    for sec in extracted.sections:
        header_docs = _headers.split_text(sec.text) or [Document(page_content=sec.text, metadata={})]
        for hdoc in header_docs:
            crumb = " > ".join(hdoc.metadata[k] for k in ("h1", "h2", "h3") if k in hdoc.metadata)
            section_label = crumb or sec.section or f"Page {sec.page_number}"
            pieces = _semantic_split(hdoc.page_content, embed_fn=embed_fn)
            for piece in pieces:
                cleaned = piece.strip()
                if not cleaned:
                    continue
                docs.append(
                    Document(
                        page_content=cleaned,
                        metadata={
                            "chunk_id": f"{document_id}:{chunk_index}",
                            "document_id": document_id,
                            "source_id": document_id,
                            "user_id": user_id,
                            "collection_id": collection_id or "",
                            "title": title,
                            "file_type": extracted.file_type,
                            "page_number": sec.page_number,
                            "section": section_label[:480],
                            "chunk": chunk_index,
                            "chunk_index": chunk_index,
                            "token_count": max(1, len(cleaned.split())),
                        },
                    )
                )
                chunk_index += 1
    return docs
