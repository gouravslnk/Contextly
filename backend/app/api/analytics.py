"""Analytics, RAG Evaluation, Model Settings, Health, and Diagnostic Logs endpoints."""
import os
import re
import threading
import time
import uuid
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Query
from fastapi.responses import PlainTextResponse
from sqlalchemy import func
from sqlalchemy.orm import Session

from ..core.config import DATABASE_URL, EMBED_MODEL, GEMINI_MODEL, QDRANT_URL, REDIS_URL, S3_BUCKET
from ..core.diagnostics import RUN_ID, log_event, read_events, report
from ..core.observability import metrics
from ..core.rate_limit import rate_limit
from ..core.security import get_current_user
from ..db.models import (
    Collection,
    Conversation,
    Document,
    DocumentChunk,
    EvaluationRun,
    Feedback,
    Message,
    SearchHistory,
    User,
)
from ..db.session import get_db
from ..schemas.api import ClientLogIn, EvalRunIn, ModelIn
from ..services.evaluation import run_evaluation
from ..services.llm_provider import get_embedding_provider, judge_model_name, model_name

router = APIRouter(tags=["analytics"])
_eval_lock = threading.Lock()
_eval_job: dict = {"status": "idle"}


@router.get("/api/health")
def health():
    _, _, embed_label = get_embedding_provider()
    return {
        "status": "ok",
        "app": "Contextly",
        "api_key_configured": bool(os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")),
        "chat_model": model_name(),
        "verification_model": judge_model_name(),
        "embedding_provider": embed_label,
        "embedding_model": EMBED_MODEL,
        "database": "postgresql" if DATABASE_URL.startswith("postgresql") else "sqlite",
        "vector_storage": (
            "qdrant-server"
            if QDRANT_URL
            else ("postgres-pgvector" if DATABASE_URL.startswith("postgresql") else "qdrant-embedded")
        ),
        "worker_queue": "celery-redis" if REDIS_URL else "background-tasks",
        "object_storage": "s3" if S3_BUCKET else "local",
    }


@router.get("/api/analytics")
def analytics(user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    docs = db.query(Document).filter(Document.user_id == user.id).all()
    total_chunks = db.query(func.count(DocumentChunk.id)).filter(DocumentChunk.user_id == user.id).scalar() or 0
    storage_bytes = sum(d.file_size or 0 for d in docs)
    failed_jobs = sum(1 for d in docs if d.status == "failed")

    convs = db.query(Conversation).filter(Conversation.user_id == user.id).all()
    conv_ids = [c.id for c in convs]
    assistant_msgs = (
        db.query(Message).filter(Message.conversation_id.in_(conv_ids), Message.role == "assistant").all()
        if conv_ids
        else []
    )
    user_msgs_count = (
        db.query(func.count(Message.id)).filter(Message.conversation_id.in_(conv_ids), Message.role == "user").scalar()
        if conv_ids
        else 0
    )
    latencies = [m.latency_ms for m in assistant_msgs if m.latency_ms and m.latency_ms > 0]
    avg_answer_ms = round(sum(latencies) / len(latencies)) if latencies else 0

    searches = db.query(SearchHistory).filter(SearchHistory.user_id == user.id).order_by(SearchHistory.created_at.desc()).limit(50).all()
    search_latencies = [s.latency_ms for s in searches if s.latency_ms is not None]
    avg_retrieval_ms = round(sum(search_latencies) / len(search_latencies)) if search_latencies else 0

    col_counts = dict(
        db.query(Document.collection_id, func.count(Document.id))
        .filter(Document.user_id == user.id, Document.collection_id.is_not(None))
        .group_by(Document.collection_id)
        .all()
    )
    collections = db.query(Collection).filter(Collection.user_id == user.id).all()
    top_collections = sorted(
        [{"id": c.id, "name": c.name, "color": c.color, "documents": col_counts.get(c.id, 0)} for c in collections],
        key=lambda x: x["documents"],
        reverse=True,
    )

    feedback_rows = db.query(Feedback).filter(Feedback.user_id == user.id).all()
    helpful_count = sum(1 for f in feedback_rows if f.rating > 0)
    unhelpful_count = sum(1 for f in feedback_rows if f.rating < 0)

    return {
        "total_documents": len(docs),
        "completed_documents": sum(1 for d in docs if d.status == "completed"),
        "failed_documents": failed_jobs,
        "total_chunks": total_chunks,
        "storage_bytes": storage_bytes,
        "questions_asked": user_msgs_count,
        "searches_count": db.query(func.count(SearchHistory.id)).filter(SearchHistory.user_id == user.id).scalar() or 0,
        "avg_retrieval_latency_ms": avg_retrieval_ms,
        "avg_answer_latency_ms": avg_answer_ms,
        "top_collections": top_collections[:6],
        "feedback": {
            "total": len(feedback_rows),
            "helpful": helpful_count,
            "unhelpful": unhelpful_count,
            "approval_rate": round((helpful_count / len(feedback_rows)) * 100, 1) if feedback_rows else None,
        },
        "usage": metrics(user_id=user.id),
        "recent_documents": [
            {"id": d.id, "title": d.title, "status": d.status, "file_type": d.file_type, "created_at": d.created_at.isoformat()}
            for d in sorted(docs, key=lambda x: x.created_at, reverse=True)[:5]
        ],
    }


@router.get("/api/models")
def available_models(user: Annotated[User, Depends(get_current_user)]):
    api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
    defaults = [GEMINI_MODEL, "gemini-3.5-flash", "gemini-3.5-flash-lite", "gemini-2.5-flash"]
    if not api_key:
        return {"models": defaults, "selected": user.preferred_chat_model or model_name()}
    try:
        from google import genai

        with genai.Client(api_key=api_key) as provider:
            names = [
                m.name.removeprefix("models/")
                for m in provider.models.list()
                if "generateContent" in (m.supported_actions or [])
                and m.name.startswith("models/gemini-")
                and any(word in m.name.lower() for word in ("flash", "pro"))
                and not any(
                    word in m.name.lower()
                    for word in ("image", "tts", "robotics", "computer-use", "native-audio", "transcribe", "customtools", "omni")
                )
            ]
        return {"models": sorted(names) or defaults, "selected": user.preferred_chat_model or model_name()}
    except Exception:
        return {"models": defaults, "selected": user.preferred_chat_model or model_name()}


@router.patch("/api/settings/model")
def choose_model(body: ModelIn, user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    user.preferred_chat_model = body.model.strip()
    db.commit()
    return {"chat_model": user.preferred_chat_model}


@router.patch("/api/settings/judge_model")
def choose_judge_model(body: ModelIn, user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    user.preferred_judge_model = body.model.strip()
    db.commit()
    return {"verification_model": user.preferred_judge_model}


@router.get("/api/evaluations")
def list_evaluations(user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    runs = (
        db.query(EvaluationRun)
        .filter(EvaluationRun.user_id == user.id)
        .order_by(EvaluationRun.created_at.desc())
        .limit(12)
        .all()
    )
    return {
        "reports": [
            {
                "id": r.id,
                "created": r.created_at.isoformat(),
                "mode": r.mode,
                "strategy": r.strategy,
                "model": r.model,
                "judge_model": r.judge_model,
                "summary": r.summary_json,
            }
            for r in runs
        ],
        "job": dict(_eval_job),
    }


@router.post("/api/evaluations/run", dependencies=[Depends(rate_limit("evaluations", 6, 60))])
def start_evaluation(
    body: EvalRunIn,
    bg: BackgroundTasks,
    user: Annotated[User, Depends(get_current_user)],
):
    if not _eval_lock.acquire(blocking=False):
        raise HTTPException(status_code=409, detail="An evaluation is already running.")
    job_id = time.strftime("%Y%m%dT%H%M%S", time.gmtime()) + "-" + uuid.uuid4().hex[:6]
    _eval_job.clear()
    _eval_job.update(status="running", id=job_id, mode=body.mode, strategy=body.strategy)
    uid = user.id

    def run():
        try:
            result = run_evaluation(
                user_id=uid,
                mode=body.mode,
                strategy=body.strategy,
                limit=body.limit,
                evaluation_id=job_id,
            )
            _eval_job.update(status="completed", summary=result["summary"])
        except Exception as err:
            _eval_job.update(status="failed", error=str(err)[:300])
        finally:
            _eval_lock.release()

    bg.add_task(run)
    return dict(_eval_job)


@router.get("/api/evaluations/{evaluation_id}/report", response_class=PlainTextResponse)
def evaluation_report(evaluation_id: str, user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    if not re.fullmatch(r"[0-9]{8}T[0-9]{6}-[a-f0-9]{6}", evaluation_id):
        raise HTTPException(status_code=400, detail="Invalid evaluation ID.")
    run = (
        db.query(EvaluationRun)
        .filter(EvaluationRun.id == evaluation_id, EvaluationRun.user_id == user.id)
        .first()
    )
    if not run:
        raise HTTPException(status_code=404, detail="Evaluation report not found.")
    return PlainTextResponse(
        run.report_md,
        headers={"Content-Disposition": f'attachment; filename="contextly-eval-{evaluation_id}.md"'},
    )


@router.get("/api/logs")
def logs(user: Annotated[User, Depends(get_current_user)], limit: int = Query(100, ge=1, le=1000), run_id: str | None = None):
    return {"events": read_events(limit, run_id)}


@router.post("/api/logs/client", dependencies=[Depends(rate_limit("client_log", 30, 60))])
def client_log(body: ClientLogIn):
    token = RUN_ID.set(body.run_id or RUN_ID.get())
    try:
        log_event("client." + body.event[:80], level="error", message=body.message[:1000])
    finally:
        RUN_ID.reset(token)
    return {"ok": True}


@router.get("/api/logs/report", response_class=PlainTextResponse)
def log_report(user: Annotated[User, Depends(get_current_user)], run_id: str | None = None):
    info = {**health(), "usage": metrics(run_id, user_id=user.id)}
    return PlainTextResponse(
        report(read_events(1000, run_id), info),
        headers={"Content-Disposition": 'attachment; filename="contextly-diagnostic-report.md"'},
    )
