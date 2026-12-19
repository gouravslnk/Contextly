"""Collection management endpoints with tenant ownership enforcement."""
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..core.security import get_current_user, get_default_workspace
from ..db.models import Collection, Document, User
from ..db.session import get_db
from ..schemas.api import CollectionIn, CollectionPatch

router = APIRouter(prefix="/api/collections", tags=["collections"])


def _serialize(col: Collection, doc_count: int = 0) -> dict:
    return {
        "id": col.id,
        "workspace_id": col.workspace_id,
        "name": col.name,
        "description": col.description,
        "color": col.color,
        "document_count": doc_count,
        "created_at": col.created_at.isoformat(),
    }


@router.get("")
def list_collections(user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    cols = db.query(Collection).filter(Collection.user_id == user.id).order_by(Collection.created_at.asc()).all()
    counts = dict(
        db.query(Document.collection_id, func.count(Document.id))
        .filter(Document.user_id == user.id, Document.collection_id.is_not(None))
        .group_by(Document.collection_id)
        .all()
    )
    return [_serialize(c, counts.get(c.id, 0)) for c in cols]


@router.post("", status_code=status.HTTP_201_CREATED)
def create_collection(
    body: CollectionIn,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    workspace = get_default_workspace(user, db)
    col = Collection(
        workspace_id=workspace.id,
        user_id=user.id,
        name=body.name.strip(),
        description=body.description.strip(),
        color=body.color.strip(),
    )
    db.add(col)
    db.commit()
    db.refresh(col)
    return _serialize(col, 0)


@router.patch("/{collection_id}")
def update_collection(
    collection_id: str,
    body: CollectionPatch,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    col = db.query(Collection).filter(Collection.id == collection_id, Collection.user_id == user.id).first()
    if not col:
        raise HTTPException(status_code=404, detail="Collection not found.")
    if body.name is not None:
        col.name = body.name.strip()
    if body.description is not None:
        col.description = body.description.strip()
    if body.color is not None:
        col.color = body.color.strip()
    db.commit()
    db.refresh(col)
    doc_count = db.query(Document).filter(Document.collection_id == col.id, Document.user_id == user.id).count()
    return _serialize(col, doc_count)


@router.delete("/{collection_id}")
def delete_collection(
    collection_id: str,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    col = db.query(Collection).filter(Collection.id == collection_id, Collection.user_id == user.id).first()
    if not col:
        raise HTTPException(status_code=404, detail="Collection not found.")
    db.query(Document).filter(Document.collection_id == col.id, Document.user_id == user.id).update({"collection_id": None})
    db.delete(col)
    db.commit()
    return {"ok": True}
