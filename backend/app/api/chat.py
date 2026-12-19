"""AI Chat, persistent conversations, SSE streaming, citations, and feedback."""
import asyncio
import json
import time
from datetime import datetime, timezone
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import StreamingResponse
from sqlalchemy.orm import Session

from ..core.diagnostics import RUN_ID, error_details, log_event, redact
from ..core.guardrails import check_user_prompt_safety
from ..core.observability import ACTIVE_USER_ID, metrics, span
from ..core.rate_limit import rate_limit
from ..core.security import get_current_user, get_default_workspace
from ..db.models import Citation, Conversation, Document, Feedback, Message, User
from ..db.session import SessionLocal, get_db
from ..rag.graph import graph
from ..schemas.api import ChatIn, ConversationIn, ConversationPatch, FeedbackIn
from ..services.llm_provider import pinned_model, resolve_models

router = APIRouter(tags=["chat"])


def _sse(event: str, data: dict) -> str:
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def _friendly_error(error: Exception) -> str:
    text = str(error)
    if "429" in text or "RESOURCE_EXHAUSTED" in text:
        return "Gemini rate limit or quota reached. Choose another model or wait a moment before retrying."
    if "API_KEY_INVALID" in text or "API key" in text:
        return "Gemini API key is missing or invalid. Configure GOOGLE_API_KEY in backend/.env."
    return redact(text[:300])


@router.get("/api/conversations")
def list_conversations(user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    convs = db.query(Conversation).filter(Conversation.user_id == user.id).order_by(Conversation.updated_at.desc()).all()
    return [
        {
            "id": c.id,
            "title": c.title,
            "collection_id": c.collection_id,
            "mode": c.mode,
            "use_general_knowledge": c.use_general_knowledge,
            "message_count": len(c.messages),
            "created_at": c.created_at.isoformat(),
            "updated_at": c.updated_at.isoformat(),
        }
        for c in convs
    ]


@router.post("/api/conversations", status_code=status.HTTP_201_CREATED)
def create_conversation(
    body: ConversationIn,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    ws = get_default_workspace(user, db)
    conv = Conversation(
        user_id=user.id,
        workspace_id=ws.id,
        collection_id=body.collection_id,
        title=body.title.strip(),
        mode=body.mode,
        use_general_knowledge=body.use_general_knowledge,
    )
    db.add(conv)
    db.commit()
    db.refresh(conv)
    return {
        "id": conv.id,
        "title": conv.title,
        "collection_id": conv.collection_id,
        "mode": conv.mode,
        "use_general_knowledge": conv.use_general_knowledge,
        "messages": [],
        "created_at": conv.created_at.isoformat(),
        "updated_at": conv.updated_at.isoformat(),
    }


@router.get("/api/conversations/{conversation_id}")
def get_conversation(
    conversation_id: str,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    conv = db.query(Conversation).filter(Conversation.id == conversation_id, Conversation.user_id == user.id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    return {
        "id": conv.id,
        "title": conv.title,
        "collection_id": conv.collection_id,
        "mode": conv.mode,
        "use_general_knowledge": conv.use_general_knowledge,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "citations": m.citations_json or [],
                "verification": m.verification_json,
                "steps": m.steps_json or [],
                "usage": m.usage_json,
                "model": m.model,
                "verification_model": m.verification_model,
                "abstained": m.abstained,
                "latency_ms": m.latency_ms,
                "created_at": m.created_at.isoformat(),
            }
            for m in conv.messages
        ],
    }


@router.patch("/api/conversations/{conversation_id}")
def update_conversation(
    conversation_id: str,
    body: ConversationPatch,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    conv = db.query(Conversation).filter(Conversation.id == conversation_id, Conversation.user_id == user.id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    if body.title is not None:
        conv.title = body.title.strip()
    if body.collection_id is not None:
        conv.collection_id = body.collection_id or None
    if body.mode is not None:
        conv.mode = body.mode
    if body.use_general_knowledge is not None:
        conv.use_general_knowledge = body.use_general_knowledge
    conv.updated_at = datetime.now(timezone.utc)
    db.commit()
    return {"id": conv.id, "title": conv.title, "collection_id": conv.collection_id, "mode": conv.mode}


@router.delete("/api/conversations/{conversation_id}")
def delete_conversation(
    conversation_id: str,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    conv = db.query(Conversation).filter(Conversation.id == conversation_id, Conversation.user_id == user.id).first()
    if not conv:
        raise HTTPException(status_code=404, detail="Conversation not found.")
    db.delete(conv)
    db.commit()
    return {"ok": True}


@router.post("/api/chat", dependencies=[Depends(rate_limit("chat", 30, 60))])
async def chat(
    body: ChatIn,
    request: Request,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    question = body.question.strip()
    if not question:
        raise HTTPException(status_code=400, detail="Enter a question first.")
    check_user_prompt_safety(question)
    if any(m.get("role") not in {"user", "assistant"} or "content" not in m for m in body.history):
        raise HTTPException(status_code=400, detail="Conversation history contains an invalid message.")

    ws = get_default_workspace(user, db)
    if body.conversation_id:
        conv = db.query(Conversation).filter(Conversation.id == body.conversation_id, Conversation.user_id == user.id).first()
        if not conv:
            raise HTTPException(status_code=404, detail="Conversation not found.")
        conv.collection_id = body.collection_id
        conv.mode = body.mode
        conv.use_general_knowledge = body.use_general_knowledge
    else:
        conv = Conversation(
            user_id=user.id,
            workspace_id=ws.id,
            collection_id=body.collection_id,
            title=question[:70] + ("…" if len(question) > 70 else ""),
            mode=body.mode,
            use_general_knowledge=body.use_general_knowledge,
        )
        db.add(conv)
        db.commit()
        db.refresh(conv)

    # Load server-side recent history if not explicitly passed
    history = body.history
    if not history and conv.messages:
        history = [{"role": m.role, "content": m.content[:4000]} for m in conv.messages[-10:]]

    # Determine allowed ready documents within tenant
    doc_ids = body.document_ids if body.document_ids is not None else body.source_ids
    q_docs = db.query(Document).filter(Document.user_id == user.id, Document.status == "completed")
    if body.collection_id:
        q_docs = q_docs.filter(Document.collection_id == body.collection_id)
    if doc_ids:
        q_docs = q_docs.filter(Document.id.in_(doc_ids))
    else:
        q_docs = q_docs.filter(Document.enabled.is_(True))
    allowed_docs = [d.id for d in q_docs.all()]

    user_msg = Message(conversation_id=conv.id, role="user", content=question)
    db.add(user_msg)
    if conv.title == "New conversation":
        conv.title = question[:70] + ("…" if len(question) > 70 else "")
    conv.updated_at = datetime.now(timezone.utc)
    db.commit()

    run_id = getattr(request.state, "request_id", "chat")
    selected_model, selected_judge = resolve_models(
        body.model, body.verification_model, user.preferred_chat_model, user.preferred_judge_model
    )
    run_info = {
        "run_id": run_id,
        "conversation_id": conv.id,
        "model": selected_model,
        "verification_model": selected_judge,
        "document_ids": allowed_docs,
        "mode": body.mode,
    }
    user_id = user.id
    conv_id = conv.id

    async def stream():
        token = RUN_ID.set(run_id)
        u_token = ACTIVE_USER_ID.set(user_id)
        started = time.perf_counter()
        collected_steps: list[dict] = []
        yield _sse("start", run_info)

        state = {
            "user_id": user_id,
            "question": question,
            "history": history[-12:],
            "collection_id": body.collection_id,
            "document_ids": allowed_docs,
            "mode": body.mode,
            "use_general_knowledge": body.use_general_knowledge,
        }
        final: dict = {}
        try:
            if not allowed_docs and not body.use_general_knowledge:
                final = {
                    "answer": "Upload and index at least one document (or enable general knowledge) before asking a question.",
                    "citations": [],
                    "abstained": True,
                }
            else:
                async with asyncio.timeout(180):
                    with pinned_model(selected_model, selected_judge), span("chat", model=selected_model, mode=body.mode) as trace:
                        async for mode, update in graph.astream(state, stream_mode=["updates", "custom"]):
                            if mode == "custom":
                                if update.get("event") == "step":
                                    collected_steps.append(update)
                                yield _sse(update["event"], {k: v for k, v in update.items() if k != "event"})
                            else:
                                for out in update.values():
                                    final.update(out)
                        trace.update(status=final.get("verification", {}).get("status", "completed"))

            latency_ms = round((time.perf_counter() - started) * 1000)
            usage_summary = metrics(run_id, user_id=user_id)
            citations_list = final.get("citations", [])

            with SessionLocal() as persist_db:
                ai_msg = Message(
                    conversation_id=conv_id,
                    role="assistant",
                    content=final.get("answer", ""),
                    citations_json=citations_list,
                    verification_json=final.get("verification"),
                    steps_json=collected_steps,
                    usage_json=usage_summary,
                    model=selected_model,
                    verification_model=selected_judge,
                    abstained=bool(final.get("abstained", False)),
                    latency_ms=latency_ms,
                )
                persist_db.add(ai_msg)
                persist_db.flush()
                for idx, cite in enumerate(citations_list, start=1):
                    persist_db.add(
                        Citation(
                            message_id=ai_msg.id,
                            chunk_id=cite.get("chunk_id"),
                            document_id=cite.get("document_id"),
                            document_title=cite.get("title", "Source"),
                            page_number=cite.get("page_number", 1),
                            section=cite.get("section", ""),
                            quote=(cite.get("quotes") or [""])[0][:1000],
                            rank_order=idx,
                        )
                    )
                persist_db.commit()
                ai_msg_id = ai_msg.id

            log_event("chat.completed", duration_ms=latency_ms, citations=len(citations_list), **run_info)
            yield _sse(
                "done",
                {
                    "message_id": ai_msg_id,
                    "answer": final.get("answer", ""),
                    "citations": citations_list,
                    "verification": final.get("verification"),
                    "usage": usage_summary,
                    "abstained": final.get("abstained", False),
                    "latency_ms": latency_ms,
                    **run_info,
                },
            )
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            log_event("chat.failed", level="error", **run_info, **error_details(exc))
            yield _sse("error", {"message": _friendly_error(exc), "error_type": type(exc).__name__, **run_info})
        finally:
            ACTIVE_USER_ID.reset(u_token)
            RUN_ID.reset(token)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no", "X-Request-ID": run_id},
    )


@router.post("/api/chat/feedback", status_code=status.HTTP_201_CREATED)
def submit_chat_feedback(
    body: FeedbackIn,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    if body.message_id is not None:
        owned_msg = (
            db.query(Message.id)
            .join(Conversation, Message.conversation_id == Conversation.id)
            .filter(Message.id == body.message_id, Conversation.user_id == user.id)
            .first()
        )
        if not owned_msg:
            raise HTTPException(status_code=404, detail="Message not found.")
    fb = Feedback(
        user_id=user.id,
        message_id=body.message_id,
        target_type=body.target_type,
        rating=body.rating,
        citation_relevant=body.citation_relevant,
        missing_answer=body.missing_answer,
        comment=body.comment,
    )
    db.add(fb)
    db.commit()
    return {"id": fb.id, "ok": True}
