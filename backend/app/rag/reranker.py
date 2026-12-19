"""Cross-encoder reranking with BAAI/bge-reranker-base and lightweight lexical-overlap fallback."""
import math
import re
from functools import lru_cache

from langchain_core.documents import Document

from ..core.config import BGE_RERANKER_MODEL, RERANKER_PROVIDER
from ..core.diagnostics import log_event

_WORD_RE = re.compile(r"[a-zA-Z0-9_]{2,}")


@lru_cache(maxsize=1)
def _load_cross_encoder():
    if RERANKER_PROVIDER in ("bge", "auto"):
        try:
            from sentence_transformers import CrossEncoder

            model = CrossEncoder(BGE_RERANKER_MODEL)
            log_event("reranker.initialized", provider="bge", model=BGE_RERANKER_MODEL)
            return model
        except Exception as err:
            if RERANKER_PROVIDER == "bge":
                log_event("reranker.bge_unavailable", level="warning", error=str(err))
    return None


def _lexical_cross_score(query: str, text: str, base_score: float) -> float:
    q_terms = [t.lower() for t in _WORD_RE.findall(query)]
    if not q_terms:
        return base_score
    lower_text = text.lower()
    d_terms = set(_WORD_RE.findall(lower_text))
    overlap = sum(1 for t in set(q_terms) if t in d_terms) / len(set(q_terms))
    # Bigram / exact phrase bonus
    phrase_hits = 0.0
    if len(q_terms) >= 2:
        bigrams = [f"{q_terms[i]} {q_terms[i+1]}" for i in range(len(q_terms) - 1)]
        phrase_hits = sum(1 for bg in bigrams if bg in lower_text) / len(bigrams)
    exact_query_bonus = 0.25 if query.strip().lower() in lower_text else 0.0
    return 0.45 * overlap + 0.30 * phrase_hits + 0.25 * min(1.0, math.tanh(base_score)) + exact_query_bonus


def rerank_documents(
    query: str,
    candidates: list[tuple[Document, float]],
    *,
    top_n: int = 5,
    use_cross_encoder: bool = True,
) -> list[tuple[Document, float]]:
    """Rerank retrieved candidate passages and return top_n (Document, score) pairs."""
    if not candidates:
        return []
    if use_cross_encoder:
        encoder = _load_cross_encoder()
        if encoder is not None:
            pairs = [(query, doc.page_content) for doc, _ in candidates]
            scores = encoder.predict(pairs)
            ranked = sorted(
                [(doc, float(score)) for (doc, _), score in zip(candidates, scores)],
                key=lambda item: item[1],
                reverse=True,
            )
            return ranked[:top_n]
    ranked = sorted(
        [(doc, _lexical_cross_score(query, doc.page_content, score)) for doc, score in candidates],
        key=lambda item: item[1],
        reverse=True,
    )
    return ranked[:top_n]
