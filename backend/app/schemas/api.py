"""Pydantic request and response schemas for Contextly API."""
from pydantic import BaseModel, Field


class RegisterIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=6, max_length=128)


class LoginIn(BaseModel):
    email: str = Field(min_length=3, max_length=255)
    password: str = Field(min_length=1, max_length=128)


class CollectionIn(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    description: str = Field(default="", max_length=600)
    color: str = Field(default="#6366f1", max_length=32)


class CollectionPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    description: str | None = Field(default=None, max_length=600)
    color: str | None = Field(default=None, max_length=32)


class UrlIn(BaseModel):
    url: str = Field(min_length=7, max_length=2000)
    collection_id: str | None = None


class DocumentPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=500)
    enabled: bool | None = None
    collection_id: str | None = None


class ConversationIn(BaseModel):
    title: str = Field(default="New conversation", min_length=1, max_length=200)
    collection_id: str | None = None
    mode: str = Field(default="ask", pattern="^(ask|research|summarize)$")
    use_general_knowledge: bool = False


class ConversationPatch(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    collection_id: str | None = None
    mode: str | None = Field(default=None, pattern="^(ask|research|summarize)$")
    use_general_knowledge: bool | None = None


class ChatIn(BaseModel):
    question: str = Field(min_length=1, max_length=8000)
    conversation_id: str | None = None
    history: list[dict[str, str]] = Field(default_factory=list, max_length=12)
    model: str | None = Field(default=None, min_length=1, max_length=100)
    verification_model: str | None = Field(default=None, min_length=1, max_length=100)
    collection_id: str | None = None
    document_ids: list[str] | None = None
    source_ids: list[str] | None = None  # backward-compatible alias
    mode: str = Field(default="ask", pattern="^(ask|research|summarize)$")
    use_general_knowledge: bool = False


class SearchIn(BaseModel):
    query: str = Field(min_length=1, max_length=2000)
    mode: str = Field(default="hybrid", pattern="^(exact|semantic|hybrid)$")
    collection_id: str | None = None
    document_ids: list[str] | None = None
    file_types: list[str] | None = None
    limit: int = Field(default=15, ge=1, le=50)
    rerank: bool = True


class FeedbackIn(BaseModel):
    message_id: str | None = None
    target_type: str = Field(default="chat", pattern="^(chat|search)$")
    rating: int = Field(ge=-1, le=1)
    citation_relevant: bool | None = None
    missing_answer: bool = False
    comment: str = Field(default="", max_length=1000)


class CompareIn(BaseModel):
    document_ids: list[str] = Field(min_length=2, max_length=8)
    focus: str = Field(default="methodology, key findings, architecture, trade-offs, and limitations", max_length=600)


class WorkflowIn(BaseModel):
    kind: str = Field(pattern="^(research|compare|summarize_collection|action_items|contradictions)$")
    query: str = Field(default="", max_length=2000)
    collection_id: str | None = None
    document_ids: list[str] | None = None


class FlashcardGenerateIn(BaseModel):
    document_id: str | None = None
    collection_id: str | None = None
    count: int = Field(default=8, ge=3, le=20)
    difficulty: str = Field(default="mixed", pattern="^(easy|medium|hard|mixed)$")


class FlashcardPatch(BaseModel):
    mastered: bool


class QuizGenerateIn(BaseModel):
    document_id: str | None = None
    collection_id: str | None = None
    count: int = Field(default=5, ge=3, le=15)
    difficulty: str = Field(default="medium", pattern="^(easy|medium|hard|mixed)$")


class QuizSubmitIn(BaseModel):
    answers: dict[str, int]  # question_index (str) -> chosen option index


class EvalRunIn(BaseModel):
    mode: str = Field(default="fixture", pattern="^(fixture|corpus)$")
    strategy: str = Field(default="compare_all", pattern="^(dense|hybrid|hybrid_rerank|compare_all)$")
    limit: int | None = Field(default=None, ge=1, le=100)


class ModelIn(BaseModel):
    model: str = Field(min_length=1, max_length=100)


class ClientLogIn(BaseModel):
    event: str = Field(max_length=100)
    message: str = Field(max_length=2000)
    run_id: str | None = Field(default=None, max_length=64)
