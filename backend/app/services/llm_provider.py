"""Provider-agnostic LLM and Embedding abstraction supporting Gemini, OpenAI, and local BGE."""
import hashlib
import math
import os
import time
import uuid
from contextlib import contextmanager
from contextvars import ContextVar
from functools import lru_cache

import httpx
from langchain_core.embeddings import Embeddings
from langchain_core.language_models.chat_models import BaseChatModel
from langchain_google_genai import ChatGoogleGenerativeAI, GoogleGenerativeAIEmbeddings

from ..core.config import (
    BGE_EMBED_MODEL,
    EMBED_DIM,
    EMBED_MODEL,
    EMBED_PROVIDER,
    GEMINI_MODEL,
    LLM_PROVIDER,
    OPENAI_BASE_URL,
    OPENAI_MODEL,
)
from ..core.diagnostics import RUN_ID, log_event
from ..core.observability import STAGE, UsageCallback, record_call

ACTIVE_MODEL = ContextVar("contextly_active_model", default=None)
ACTIVE_JUDGE_MODEL = ContextVar("contextly_active_judge_model", default=None)


def resolve_models(name: str | None = None, judge: str | None = None, user_chat: str | None = None, user_judge: str | None = None) -> tuple[str, str]:
    default_model = OPENAI_MODEL if LLM_PROVIDER == "openai" and not os.getenv("GOOGLE_API_KEY") else GEMINI_MODEL
    generator = name or ACTIVE_MODEL.get() or user_chat or default_model
    verifier = judge or ACTIVE_JUDGE_MODEL.get() or user_judge or os.getenv("RAG_JUDGE_MODEL") or generator
    return generator, verifier


def model_name() -> str:
    return resolve_models()[0]


def judge_model_name() -> str:
    return resolve_models()[1]


@contextmanager
def pinned_model(name: str | None = None, judge: str | None = None):
    generator, verifier = resolve_models(name, judge)
    token = ACTIVE_MODEL.set(generator)
    judge_token = ACTIVE_JUDGE_MODEL.set(verifier)
    try:
        yield
    finally:
        ACTIVE_JUDGE_MODEL.reset(judge_token)
        ACTIVE_MODEL.reset(token)


class LLMProvider:
    """Abstract interface so models/providers can be swapped cleanly."""

    def chat_model(self, model: str | None = None) -> BaseChatModel:
        raise NotImplementedError

    def generate(self, messages, temperature: float = 0.2, model: str | None = None):
        return invoke(self.chat_model(model), messages)


class GeminiProvider(LLMProvider):
    @staticmethod
    @lru_cache
    def _build(name: str) -> ChatGoogleGenerativeAI:
        thinking = None
        if name.removeprefix("models/").startswith("gemini-3"):
            thinking = os.getenv("RAG_THINKING_LEVEL") or ("minimal" if "flash-lite" in name else "low")
        return ChatGoogleGenerativeAI(
            model=name,
            temperature=None if name.startswith(("gemini-3.5", "gemini-3.6", "gemini-3.7", "gemini-3.8")) else 0,
            thinking_level=thinking,
            max_output_tokens=int(os.getenv("RAG_MAX_OUTPUT_TOKENS", "4096")),
            max_retries=0,
            timeout=60,
            callbacks=[UsageCallback(name)],
        )

    def chat_model(self, model: str | None = None) -> ChatGoogleGenerativeAI:
        return self._build(model or model_name())


def get_llm_provider() -> LLMProvider:
    return GeminiProvider()


def llm(name: str | None = None) -> BaseChatModel:
    return get_llm_provider().chat_model(name)


def invoke(runnable, messages):
    """One retry for temporary provider outages; never retry quota/invalid errors."""
    for attempt in range(2):
        try:
            return runnable.invoke(messages)
        except Exception as error:
            if attempt or not any(code in str(error) for code in ("503 UNAVAILABLE", "502 BAD_GATEWAY", "504 DEADLINE_EXCEEDED")):
                raise
            log_event("provider.retry", level="warning", error_type=type(error).__name__, delay_seconds=2)
            time.sleep(2)


def openai_compatible_chat(messages: list[dict], model: str = OPENAI_MODEL, temperature: float = 0.2) -> str:
    api_key = os.getenv("OPENAI_API_KEY", "")
    if not api_key:
        raise ValueError("OPENAI_API_KEY is not configured.")
    with httpx.Client(timeout=60) as client:
        resp = client.post(
            f"{OPENAI_BASE_URL}/chat/completions",
            headers={"Authorization": f"Bearer {api_key}"},
            json={"model": model, "messages": messages, "temperature": temperature},
        )
        resp.raise_for_status()
        data = resp.json()
        return data["choices"][0]["message"]["content"]


class TrackedGeminiEmbeddings(GoogleGenerativeAIEmbeddings):
    def _tracked_embed(self, contents, config):
        start = time.perf_counter()
        call_id = uuid.uuid4().hex
        try:
            result = self.client.models.embed_content(model=self.model, contents=contents, config=config)
        except Exception as error:
            record_call(call_id, RUN_ID.get(), STAGE.get(), self.model, start, status="error", kind="embedding", error_type=type(error).__name__)
            raise
        counts = [getattr(e.statistics, "token_count", None) for e in result.embeddings]
        usage = (
            {"input_tokens": sum(counts), "output_tokens": 0, "total_tokens": sum(counts)}
            if counts and all(c is not None for c in counts)
            else None
        )
        record_call(call_id, RUN_ID.get(), STAGE.get(), self.model, start, usage, kind="embedding", documents=len(result.embeddings))
        return result

    def embed_documents(self, texts, batch_size=100, task_type=None, titles=None, output_dimensionality=None):
        vectors = []
        offset = 0
        for batch in self._prepare_batches(texts, batch_size):
            title = titles[offset] if titles and len(batch) == 1 else None
            config = self._build_config(
                task_type=task_type or self.task_type or "RETRIEVAL_DOCUMENT",
                title=title,
                output_dimensionality=output_dimensionality or self.output_dimensionality,
            )
            result = self._tracked_embed([{"parts": [{"text": t}]} for t in batch], config)
            vectors.extend(list(e.values) for e in result.embeddings)
            offset += len(batch)
        return vectors

    def embed_query(self, text, task_type=None, title=None, output_dimensionality=None):
        config = self._build_config(
            task_type=task_type or self.task_type or "RETRIEVAL_QUERY",
            title=title,
            output_dimensionality=output_dimensionality or self.output_dimensionality,
        )
        return list(self._tracked_embed(text, config).embeddings[0].values)


class BGEEmbeddings(Embeddings):
    """Local Sentence-Transformers BGE embedding provider (BAAI/bge-small-en-v1.5)."""

    def __init__(self, model_name_str: str = BGE_EMBED_MODEL):
        from sentence_transformers import SentenceTransformer

        self.model_name = model_name_str
        self.model = SentenceTransformer(model_name_str)

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vectors = self.model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
        return [v.tolist() for v in vectors]

    def embed_query(self, text: str) -> list[float]:
        query = f"Represent this sentence for searching relevant passages: {text}"
        vector = self.model.encode([query], normalize_embeddings=True, show_progress_bar=False)[0]
        return vector.tolist()


class DeterministicFallbackEmbeddings(Embeddings):
    """Lightweight offline feature-hashed embeddings when neither BGE nor Gemini API key is available."""

    def __init__(self, dim: int = EMBED_DIM):
        self.dim = dim

    def _encode(self, text: str) -> list[float]:
        vec = [0.0] * self.dim
        tokens = [t.lower() for t in text.split() if len(t) > 1]
        for tok in tokens or [text.lower()]:
            digest = hashlib.blake2b(tok.encode("utf-8"), digest_size=8).digest()
            idx = int.from_bytes(digest[:4], "little") % self.dim
            sign = 1.0 if (digest[4] & 1) == 0 else -1.0
            vec[idx] += sign
        norm = math.sqrt(sum(v * v for v in vec)) or 1.0
        return [v / norm for v in vec]

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return [self._encode(t) for t in texts]

    def embed_query(self, text: str) -> list[float]:
        return self._encode(text)


@lru_cache(maxsize=1)
def get_embedding_provider() -> tuple[Embeddings, int, str]:
    """Return (Embeddings instance, vector dimension, active provider label)."""
    if EMBED_PROVIDER in ("bge", "auto"):
        try:
            import sentence_transformers  # noqa: F401

            emb = BGEEmbeddings(BGE_EMBED_MODEL)
            dim = len(emb.embed_query("dimension probe"))
            log_event("embeddings.initialized", provider="bge", model=BGE_EMBED_MODEL, dim=dim)
            return emb, dim, f"bge:{BGE_EMBED_MODEL}"
        except Exception as err:
            if EMBED_PROVIDER == "bge":
                log_event("embeddings.bge_unavailable", level="warning", error=str(err))
    if os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY"):
        emb = TrackedGeminiEmbeddings(model=EMBED_MODEL, output_dimensionality=EMBED_DIM)
        log_event("embeddings.initialized", provider="gemini", model=EMBED_MODEL, dim=EMBED_DIM)
        return emb, EMBED_DIM, f"gemini:{EMBED_MODEL}"
    log_event("embeddings.initialized", level="warning", provider="fallback_hashed", dim=EMBED_DIM)
    return DeterministicFallbackEmbeddings(EMBED_DIM), EMBED_DIM, "fallback:hashed"
