"""Authentication endpoints: register, login, logout, current user."""
import os
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy.orm import Session

from ..core.rate_limit import rate_limit

_COOKIE_SECURE = os.getenv("COOKIE_SECURE", "").lower() in {"1", "true", "yes"}
_COOKIE_SAMESITE = os.getenv("COOKIE_SAMESITE", "lax").lower()
if _COOKIE_SAMESITE not in {"lax", "strict", "none"}:
    _COOKIE_SAMESITE = "lax"

from ..core.security import (
    create_access_token,
    get_current_user,
    get_default_workspace,
    hash_password,
    verify_password,
)
from ..db.models import Collection, User, Workspace
from ..db.session import get_db
from ..schemas.api import LoginIn, RegisterIn

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _user_payload(user: User, workspace: Workspace) -> dict:
    return {
        "id": user.id,
        "name": user.name,
        "email": user.email,
        "workspace_id": workspace.id,
        "workspace_name": workspace.name,
        "preferred_chat_model": user.preferred_chat_model,
        "preferred_judge_model": user.preferred_judge_model,
    }


@router.post(
    "/register",
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(rate_limit("auth_register", 15, 60))],
)
def register(body: RegisterIn, response: Response, db: Annotated[Session, Depends(get_db)]):
    email = body.email.strip().lower()
    if db.query(User).filter(User.email == email).first():
        raise HTTPException(status_code=409, detail="An account with this email already exists.")
    user = User(name=body.name.strip(), email=email, password_hash=hash_password(body.password))
    db.add(user)
    db.flush()

    workspace = Workspace(user_id=user.id, name="Personal Workspace")
    db.add(workspace)
    db.flush()

    # Seed starter collection so the workspace is immediately organized
    db.add(
        Collection(
            workspace_id=workspace.id,
            user_id=user.id,
            name="General Knowledge",
            description="Default collection for uploaded notes, papers, and resources.",
            color="#6366f1",
        )
    )
    db.commit()
    db.refresh(user)
    db.refresh(workspace)

    token = create_access_token(user.id, user.email)
    response.set_cookie(
        "contextly_token",
        token,
        httponly=True,
        samesite=_COOKIE_SAMESITE,
        secure=_COOKIE_SECURE,
        max_age=7 * 86400,
    )
    return {"access_token": token, "token_type": "bearer", "user": _user_payload(user, workspace)}


@router.post("/login", dependencies=[Depends(rate_limit("auth_login", 15, 60))])
def login(body: LoginIn, response: Response, db: Annotated[Session, Depends(get_db)]):
    email = body.email.strip().lower()
    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid email or password.")
    workspace = get_default_workspace(user, db)
    token = create_access_token(user.id, user.email)
    response.set_cookie(
        "contextly_token",
        token,
        httponly=True,
        samesite=_COOKIE_SAMESITE,
        secure=_COOKIE_SECURE,
        max_age=7 * 86400,
    )
    return {"access_token": token, "token_type": "bearer", "user": _user_payload(user, workspace)}


@router.post("/logout")
def logout(response: Response):
    response.delete_cookie("contextly_token", samesite=_COOKIE_SAMESITE, secure=_COOKIE_SECURE)
    return {"ok": True}


@router.get("/me")
def me(user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    workspace = get_default_workspace(user, db)
    return _user_payload(user, workspace)
