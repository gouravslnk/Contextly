"""Knowledge Insights & AI Workflows endpoints."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session

from ..core.security import get_current_user
from ..db.models import User
from ..db.session import get_db
from ..schemas.api import CompareIn, WorkflowIn
from ..services.insights import compare_documents, get_knowledge_graph, get_library_summaries, get_topic_cards
from ..workflows.engine import run_workflow

router = APIRouter(tags=["insights"])


@router.get("/api/insights/summaries")
def summaries(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    collection_id: str | None = None,
):
    return get_library_summaries(db, user.id, collection_id)


@router.get("/api/insights/topics")
def topics(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    collection_id: str | None = None,
):
    return get_topic_cards(db, user.id, collection_id)


@router.get("/api/insights/graph")
def knowledge_graph(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    collection_id: str | None = None,
):
    return get_knowledge_graph(db, user.id, collection_id)


@router.post("/api/insights/compare")
def compare(
    body: CompareIn,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    try:
        return compare_documents(db, user.id, body.document_ids, body.focus)
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err


@router.post("/api/workflows/run")
def execute_workflow(
    body: WorkflowIn,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    try:
        return run_workflow(
            db,
            user_id=user.id,
            kind=body.kind,
            query=body.query,
            collection_id=body.collection_id,
            document_ids=body.document_ids,
        )
    except ValueError as err:
        raise HTTPException(status_code=400, detail=str(err)) from err
