"""Study Assistant: AI-generated flashcards, MCQ quizzes, and learning-mode tracking."""
import json
import os

from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..db.models import Document, DocumentChunk, Flashcard, Quiz
from ..services.llm_provider import invoke, llm


class FlashcardItem(BaseModel):
    question: str
    answer: str
    difficulty: str = Field(default="medium", description="easy | medium | hard")
    topic: str = "General"
    source_reference: str = ""


class FlashcardBatch(BaseModel):
    flashcards: list[FlashcardItem] = Field(default_factory=list)


class QuizItem(BaseModel):
    question: str
    options: list[str] = Field(min_length=4, max_length=4)
    correct_index: int = Field(ge=0, le=3)
    explanation: str
    difficulty: str = "medium"
    topic: str = "General"
    source_reference: str = ""


class QuizBatch(BaseModel):
    title: str = "Practice Quiz"
    questions: list[QuizItem] = Field(default_factory=list)


def _gather_study_context(db: Session, user_id: str, document_id: str | None, collection_id: str | None) -> tuple[list[Document], str]:
    q = db.query(Document).filter(Document.user_id == user_id, Document.status == "completed")
    if document_id:
        q = q.filter(Document.id == document_id)
    elif collection_id:
        q = q.filter(Document.collection_id == collection_id)
    docs = q.order_by(Document.created_at.desc()).limit(6).all()
    if not docs:
        raise ValueError("No completed documents found for the selected scope.")

    passages = []
    for doc in docs:
        chunks = (
            db.query(DocumentChunk)
            .filter(DocumentChunk.document_id == doc.id)
            .order_by(DocumentChunk.chunk_index.asc())
            .limit(8)
            .all()
        )
        for c in chunks:
            passages.append(f"[{doc.title} · Page {c.page_number} · {c.section or f'Chunk {c.chunk_index}'}]\n{c.content}")
    return docs, "\n\n---\n\n".join(passages)[:24000]


def generate_flashcards(
    db: Session,
    *,
    user_id: str,
    document_id: str | None = None,
    collection_id: str | None = None,
    count: int = 8,
    difficulty: str = "mixed",
) -> list[Flashcard]:
    docs, context = _gather_study_context(db, user_id, document_id, collection_id)
    items: list[FlashcardItem] = []

    if os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY"):
        try:
            batch = invoke(
                llm().with_structured_output(FlashcardBatch),
                [
                    SystemMessage(
                        "Create high-value study flashcards strictly from the provided excerpts. "
                        "Include concise question, accurate answer, difficulty (easy/medium/hard), topic, and source_reference (Document · Page)."
                    ),
                    HumanMessage(
                        json.dumps({"count": count, "difficulty": difficulty, "excerpts": context})
                    ),
                ],
            )
            items = batch.flashcards[:count]
        except Exception:
            items = []

    if not items:
        # Offline fallback from document chunks
        for idx, doc in enumerate(docs[:count]):
            chunk = db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id).first()
            snippet = (chunk.content[:260] + "...") if chunk else doc.title
            items.append(
                FlashcardItem(
                    question=f"What key concept is introduced in {doc.title}?",
                    answer=snippet,
                    difficulty="medium" if difficulty == "mixed" else difficulty,
                    topic=doc.file_type.upper(),
                    source_reference=f"{doc.title} · Page {chunk.page_number if chunk else 1}",
                )
            )

    saved: list[Flashcard] = []
    for item in items:
        fc = Flashcard(
            user_id=user_id,
            document_id=document_id or (docs[0].id if len(docs) == 1 else None),
            collection_id=collection_id,
            question=item.question,
            answer=item.answer,
            difficulty=item.difficulty if item.difficulty in {"easy", "medium", "hard"} else "medium",
            topic=item.topic[:110],
            source_reference=item.source_reference[:240],
        )
        db.add(fc)
        saved.append(fc)
    db.commit()
    for fc in saved:
        db.refresh(fc)
    return saved


def generate_quiz(
    db: Session,
    *,
    user_id: str,
    document_id: str | None = None,
    collection_id: str | None = None,
    count: int = 5,
    difficulty: str = "medium",
) -> Quiz:
    docs, context = _gather_study_context(db, user_id, document_id, collection_id)
    title = f"Quiz: {docs[0].title}" if len(docs) == 1 else f"Collection Quiz ({len(docs)} documents)"
    questions: list[dict] = []

    if os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY"):
        try:
            batch = invoke(
                llm().with_structured_output(QuizBatch),
                [
                    SystemMessage(
                        "Create multiple-choice quiz questions strictly from the supplied excerpts. "
                        "Each question must have exactly 4 distinct options, a valid correct_index (0-3), "
                        "a clear explanation, topic, difficulty, and source_reference."
                    ),
                    HumanMessage(json.dumps({"count": count, "difficulty": difficulty, "excerpts": context})),
                ],
            )
            title = batch.title or title
            questions = [q.model_dump() for q in batch.questions[:count]]
        except Exception:
            questions = []

    if not questions:
        chunk = db.query(DocumentChunk).filter(DocumentChunk.document_id == docs[0].id).first()
        questions = [
            {
                "question": f"Which statement reflects the indexed source '{docs[0].title}'?",
                "options": [
                    (chunk.content[:120] + "...") if chunk else f"Content from {docs[0].title}",
                    "None of the uploaded materials cover this subject.",
                    "The document explicitly forbids indexing.",
                    "Unrelated external specification.",
                ],
                "correct_index": 0,
                "explanation": "Directly extracted from the primary indexed chunk.",
                "difficulty": "medium" if difficulty == "mixed" else difficulty,
                "topic": docs[0].file_type.upper(),
                "source_reference": f"{docs[0].title} · Page {chunk.page_number if chunk else 1}",
            }
        ]

    quiz = Quiz(
        user_id=user_id,
        document_id=document_id or (docs[0].id if len(docs) == 1 else None),
        collection_id=collection_id,
        title=title[:240],
        difficulty=difficulty,
        questions_json=questions,
        total_questions=len(questions),
    )
    db.add(quiz)
    db.commit()
    db.refresh(quiz)
    return quiz


def score_quiz(db: Session, quiz: Quiz, answers: dict[str, int]) -> dict:
    questions = quiz.questions_json or []
    correct = 0
    weak_topics: set[str] = set()
    breakdown = []

    for idx, q in enumerate(questions):
        chosen = answers.get(str(idx))
        is_right = chosen == q.get("correct_index")
        if is_right:
            correct += 1
        else:
            weak_topics.add(q.get("topic") or "General")
        breakdown.append(
            {
                "index": idx,
                "chosen": chosen,
                "correct_index": q.get("correct_index"),
                "is_correct": is_right,
                "explanation": q.get("explanation", ""),
                "source_reference": q.get("source_reference", ""),
            }
        )

    quiz.last_score = correct
    quiz.weak_topics_json = sorted(weak_topics)
    db.commit()
    db.refresh(quiz)
    return {
        "quiz_id": quiz.id,
        "score": correct,
        "total": len(questions),
        "percentage": round((correct / len(questions)) * 100, 1) if questions else 0.0,
        "weak_topics": quiz.weak_topics_json,
        "breakdown": breakdown,
    }
