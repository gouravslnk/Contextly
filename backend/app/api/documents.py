"""Document Library endpoints: upload, URL add, versions, rename, collection move, preview chunks, retry, delete."""
import re
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, BackgroundTasks, Depends, File, Form, HTTPException, Query, Response, UploadFile, status
from sqlalchemy.orm import Session

from ..core.diagnostics import RUN_ID, log_event
from ..core.guardrails import validate_safe_public_url, validate_upload_file
from ..core.rate_limit import rate_limit
from ..core.security import get_current_user, get_default_workspace
from ..db.models import Collection, Document, DocumentChunk, DocumentVersion, User
from ..db.session import get_db
from ..rag.qdrant_store import delete_document_vectors
from ..schemas.api import DocumentPatch, UrlIn
from ..services.storage import get_storage, sha256_bytes
from ..workers.celery_app import enqueue_ingestion

router = APIRouter(prefix="/api/documents", tags=["documents"])

MAX_UPLOAD_BYTES = 50 * 1024 * 1024  # 50 MB


async def _read_bounded_upload(file: UploadFile) -> bytes:
    """Read upload in chunks so oversized payloads fail early without exhausting RAM."""
    chunks: list[bytes] = []
    total = 0
    while True:
        chunk = await file.read(1024 * 1024)
        if not chunk:
            break
        total += len(chunk)
        if total > MAX_UPLOAD_BYTES:
            raise HTTPException(status_code=413, detail="File exceeds 50 MB limit.")
        chunks.append(chunk)
    return b"".join(chunks)


def _serialize_doc(doc: Document) -> dict:
    s = doc.summary_record
    return {
        "id": doc.id,
        "title": doc.title,
        "filename": doc.filename,
        "file_type": doc.file_type,
        "file_size": doc.file_size,
        "kind": doc.kind,
        "source_url": doc.source_url,
        "collection_id": doc.collection_id,
        "status": doc.status,
        "progress": doc.progress,
        "error": doc.error,
        "warning": doc.warning,
        "enabled": doc.enabled,
        "chunks_count": doc.chunks_count,
        "page_count": doc.page_count,
        "current_version": doc.current_version,
        "short_summary": s.short_summary if s else "",
        "questions": s.questions_json if s else [],
        "topics": s.topics_json if s else [],
        "created_at": doc.created_at.isoformat(),
        "updated_at": doc.updated_at.isoformat(),
    }


@router.get("")
def list_documents(
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    collection_id: str | None = None,
    file_type: str | None = None,
    search: str | None = None,
    sort: str = Query("newest", pattern="^(newest|oldest|name|size)$"),
):
    q = db.query(Document).filter(Document.user_id == user.id)
    if collection_id:
        q = q.filter(Document.collection_id == collection_id)
    if file_type:
        q = q.filter(Document.file_type == file_type.lower())
    if search:
        q = q.filter(Document.title.ilike(f"%{search.strip()}%"))

    if sort == "oldest":
        q = q.order_by(Document.created_at.asc())
    elif sort == "name":
        q = q.order_by(Document.title.asc())
    elif sort == "size":
        q = q.order_by(Document.file_size.desc())
    else:
        q = q.order_by(Document.created_at.desc())

    return [_serialize_doc(d) for d in q.all()]


@router.post("/upload", status_code=status.HTTP_201_CREATED, dependencies=[Depends(rate_limit("upload", 25, 60))])
async def upload_document(
    bg: BackgroundTasks,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    file: UploadFile = File(...),
    collection_id: str | None = Form(default=None),
):
    if collection_id:
        col = db.query(Collection).filter(Collection.id == collection_id, Collection.user_id == user.id).first()
        if not col:
            raise HTTPException(status_code=404, detail="Selected collection does not exist.")
    raw = await _read_bounded_upload(file)
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    filename = validate_upload_file(file.filename or "document.txt", raw)
    ext = Path(filename).suffix.lower().lstrip(".") or "txt"
    workspace = get_default_workspace(user, db)

    doc = Document(
        user_id=user.id,
        workspace_id=workspace.id,
        collection_id=collection_id or None,
        title=filename,
        filename=filename,
        file_type=ext,
        file_size=len(raw),
        kind="file",
        status="indexing",
        progress="Queued for processing",
    )
    db.add(doc)
    db.flush()

    storage_key = f"{user.id}/{doc.id}/v1_{filename}"
    get_storage().save_bytes(storage_key, raw)
    db.add(
        DocumentVersion(
            document_id=doc.id,
            version=1,
            storage_key=storage_key,
            file_size=len(raw),
            checksum=sha256_bytes(raw),
        )
    )
    db.commit()
    db.refresh(doc)

    dispatch_mode = enqueue_ingestion(bg, document_id=doc.id, storage_key=storage_key, run_id=RUN_ID.get())
    log_event("document.uploaded", document_id=doc.id, filename=filename, bytes=len(raw), worker=dispatch_mode)
    return _serialize_doc(doc)


@router.post("/url", status_code=status.HTTP_201_CREATED, dependencies=[Depends(rate_limit("upload_url", 20, 60))])
def add_url_document(
    body: UrlIn,
    bg: BackgroundTasks,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    safe_url = validate_safe_public_url(body.url)
    if body.collection_id:
        col = db.query(Collection).filter(Collection.id == body.collection_id, Collection.user_id == user.id).first()
        if not col:
            raise HTTPException(status_code=404, detail="Selected collection does not exist.")
    workspace = get_default_workspace(user, db)
    doc = Document(
        user_id=user.id,
        workspace_id=workspace.id,
        collection_id=body.collection_id or None,
        title=safe_url,
        filename="web-source.md",
        file_type="url",
        file_size=0,
        kind="url",
        source_url=safe_url,
        status="indexing",
        progress="Queued for extraction",
    )
    db.add(doc)
    db.commit()
    db.refresh(doc)
    enqueue_ingestion(bg, document_id=doc.id, url=safe_url, run_id=RUN_ID.get())
    return _serialize_doc(doc)


@router.post("/{document_id}/versions", dependencies=[Depends(rate_limit("upload_version", 20, 60))])
async def upload_new_version(
    document_id: str,
    bg: BackgroundTasks,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    file: UploadFile = File(...),
):
    doc = db.query(Document).filter(Document.id == document_id, Document.user_id == user.id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    raw = await _read_bounded_upload(file)
    if not raw:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")

    next_ver = doc.current_version + 1
    filename = validate_upload_file(file.filename or doc.filename, raw)
    storage_key = f"{user.id}/{doc.id}/v{next_ver}_{filename}"
    get_storage().save_bytes(storage_key, raw)

    prev_chunks = db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id).count()
    doc.current_version = next_ver
    doc.filename = filename
    doc.file_size = len(raw)
    doc.status = "indexing"
    doc.progress = f"Re-indexing version {next_ver}"
    doc.error = ""
    db.add(
        DocumentVersion(
            document_id=doc.id,
            version=next_ver,
            storage_key=storage_key,
            file_size=len(raw),
            checksum=sha256_bytes(raw),
            diff_summary=f"Replaced v{next_ver - 1} ({prev_chunks} prior chunks, new upload {len(raw)} bytes).",
        )
    )
    db.commit()
    db.refresh(doc)
    enqueue_ingestion(bg, document_id=doc.id, storage_key=storage_key, run_id=RUN_ID.get())
    return _serialize_doc(doc)


@router.get("/{document_id}")
def get_document(document_id: str, user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    doc = db.query(Document).filter(Document.id == document_id, Document.user_id == user.id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    versions = (
        db.query(DocumentVersion)
        .filter(DocumentVersion.document_id == doc.id)
        .order_by(DocumentVersion.version.desc())
        .all()
    )
    return {
        **_serialize_doc(doc),
        "versions": [
            {
                "version": v.version,
                "file_size": v.file_size,
                "checksum": v.checksum,
                "diff_summary": v.diff_summary,
                "created_at": v.created_at.isoformat(),
            }
            for v in versions
        ],
    }


@router.get("/{document_id}/status")
def get_document_status(document_id: str, user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    doc = db.query(Document).filter(Document.id == document_id, Document.user_id == user.id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    return {
        "id": doc.id,
        "status": doc.status,
        "progress": doc.progress,
        "error": doc.error,
        "chunks_count": doc.chunks_count,
        "page_count": doc.page_count,
    }


@router.get("/{document_id}/chunks")
def get_document_chunks(
    document_id: str,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    page: int | None = None,
):
    doc = db.query(Document).filter(Document.id == document_id, Document.user_id == user.id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    q = db.query(DocumentChunk).filter(DocumentChunk.document_id == doc.id)
    if page is not None:
        q = q.filter(DocumentChunk.page_number == page)
    chunks = q.order_by(DocumentChunk.chunk_index.asc()).all()
    return [
        {
            "id": c.id,
            "chunk_index": c.chunk_index,
            "page_number": c.page_number,
            "section": c.section,
            "text": c.content,
            "token_count": c.token_count,
        }
        for c in chunks
    ]


@router.get("/{document_id}/file")
def download_document_file(document_id: str, user: Annotated[User, Depends(get_current_user)], db: Annotated[Session, Depends(get_db)]):
    doc = db.query(Document).filter(Document.id == document_id, Document.user_id == user.id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    latest = (
        db.query(DocumentVersion)
        .filter(DocumentVersion.document_id == doc.id)
        .order_by(DocumentVersion.version.desc())
        .first()
    )
    if not latest:
        raise HTTPException(status_code=404, detail="No stored file version available (URL sources can be viewed via chunks).")
    raw = get_storage().read_bytes(latest.storage_key)
    safe_name = re.sub(r'["\r\n\\]', "_", doc.filename or "document")
    media_type = "application/pdf" if doc.file_type == "pdf" else "text/plain; charset=utf-8" if doc.file_type in ("txt", "md", "csv") else "application/octet-stream"
    return Response(
        content=raw,
        media_type=media_type,
        headers={
            "Content-Disposition": f'inline; filename="{safe_name}"',
            "X-Content-Type-Options": "nosniff",
        },
    )


@router.post("/{document_id}/retry")
def retry_document(
    document_id: str,
    bg: BackgroundTasks,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    doc = db.query(Document).filter(Document.id == document_id, Document.user_id == user.id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    if doc.status == "indexing":
        raise HTTPException(status_code=409, detail="Document is currently indexing.")
    latest = (
        db.query(DocumentVersion)
        .filter(DocumentVersion.document_id == doc.id)
        .order_by(DocumentVersion.version.desc())
        .first()
    )
    doc.status = "indexing"
    doc.error = ""
    doc.progress = "Queued for retry"
    db.commit()
    enqueue_ingestion(
        bg,
        document_id=doc.id,
        storage_key=latest.storage_key if latest else None,
        url=doc.source_url,
        run_id=RUN_ID.get(),
    )
    return _serialize_doc(doc)


@router.patch("/{document_id}")
def patch_document(
    document_id: str,
    body: DocumentPatch,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    doc = db.query(Document).filter(Document.id == document_id, Document.user_id == user.id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    if body.title is not None:
        doc.title = body.title.strip()
    if body.enabled is not None:
        doc.enabled = body.enabled
    if body.collection_id is not None:
        if body.collection_id == "":
            doc.collection_id = None
        else:
            col = db.query(Collection).filter(Collection.id == body.collection_id, Collection.user_id == user.id).first()
            if not col:
                raise HTTPException(status_code=404, detail="Target collection not found.")
            doc.collection_id = col.id
    db.commit()
    db.refresh(doc)
    return _serialize_doc(doc)


@router.delete("/{document_id}")
def delete_document(
    document_id: str,
    user: Annotated[User, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
):
    doc = db.query(Document).filter(Document.id == document_id, Document.user_id == user.id).first()
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found.")
    versions = db.query(DocumentVersion).filter(DocumentVersion.document_id == doc.id).all()
    storage = get_storage()
    for v in versions:
        try:
            storage.delete(v.storage_key)
        except Exception:
            pass
    delete_document_vectors(user_id=user.id, document_id=doc.id)
    db.delete(doc)
    db.commit()
    log_event("document.deleted", document_id=document_id)
    return {"ok": True}
