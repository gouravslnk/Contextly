"""Study Assistant endpoints: flashcards & interactive MCQ quizzes."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from ..core.security import get_current_user
from ..db.models import Flashcard, Quiz, User
from ..db.session import get_db
from ..schemas.api import FlashcardGenerateIn, FlashcardPatch, QuizGenerateIn, QuizSubmitIn
from ..services.study import generate_flashcards, generate_quiz, score_quiz

router = APIRouter(prefix="/api/study", tags=["study"])


def _serialize_card(fc: Flashcard) -> dict:
    return {
        "id": fc.id,
        "document_id": fc.document_id,
        "collection_id": fc.collection_id,
        "question": fc.question,
        "answer": fc.answer,
        "difficulty": fc.difficulty,
        "topic": fc.topic,
        "source_reference": fc.source_reference,
        "mastered": fc.mastered,
        "created_at": fc.created_at.isoformat(),
    }


def _serialize_quiz(q: Quiz) -> dict:
    return {
        "id": q.id,
        "title": q.title,
        "document_id": q.document_id,
        "collection_id": q.collection_id,
        "difficulty": q.difficulty,
        "questions": q.questions_json or [],
        "last_score": q.last_score,
        "total_questions": q.total_questions,
        "weak_topics": q.weak_topics_json or [],
        "created_at": q.created_at.isoformat(),
    }


@router.get("/flashcards")
def list_flashcards(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    document_id: str | None = None,
    collection_id: str | None = None,
):
    q = db.query(Flashcard).filter(Flashcard.user_id == user.id)
    if document_id:
        q = q.filter(Flashcard.document_id == document_id)
    if collection_id:
        q = q.filter(Flashcard.collection_id == collection_id)
    return [_serialize_card(fc) for fc in q.order_by(Flashcard.created_at.desc()).all()]


@router.post("/flashcards", status_code=status.HTTP_201_CREATED)
def create_flashcards(
    body: FlashcardGenerateIn,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    try:
        cards = generate_flashcards(
            db,
            user_id=user.id,
            document_id=body.document_id,
            collection_id=body.collection_id,
            count=body.count,
            difficulty=body.difficulty,
        )
        return [_serialize_card(c) for c in cards]
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@router.patch("/flashcards/{card_id}")
def update_flashcard(
    card_id: str,
    body: FlashcardPatch,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    fc = db.query(Flashcard).filter(Flashcard.id == card_id, Flashcard.user_id == user.id).first()
    if not fc:
        raise HTTPException(status_code=404, detail="Flashcard not found.")
    fc.mastered = body.mastered
    db.commit()
    db.refresh(fc)
    return _serialize_card(fc)


@router.delete("/flashcards/{card_id}")
def delete_flashcard(
    card_id: str,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    fc = db.query(Flashcard).filter(Flashcard.id == card_id, Flashcard.user_id == user.id).first()
    if not fc:
        raise HTTPException(status_code=404, detail="Flashcard not found.")
    db.delete(fc)
    db.commit()
    return {"ok": True}


@router.get("/quiz")
def list_quizzes(user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    quizzes = db.query(Quiz).filter(Quiz.user_id == user.id).order_by(Quiz.created_at.desc()).all()
    return [_serialize_quiz(q) for q in quizzes]


@router.post("/quiz", status_code=status.HTTP_201_CREATED)
def create_quiz(
    body: QuizGenerateIn,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    try:
        quiz = generate_quiz(
            db,
            user_id=user.id,
            document_id=body.document_id,
            collection_id=body.collection_id,
            count=body.count,
            difficulty=body.difficulty,
        )
        return _serialize_quiz(quiz)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@router.post("/quiz/{quiz_id}/submit")
def submit_quiz(
    quiz_id: str,
    body: QuizSubmitIn,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    quiz = db.query(Quiz).filter(Quiz.id == quiz_id, Quiz.user_id == user.id).first()
    if not quiz:
        raise HTTPException(status_code=404, detail="Quiz not found.")
    return score_quiz(db, quiz, body.answers)
