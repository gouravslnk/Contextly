"""Controlled LangGraph AI Workflows: Research Report, Collection Summary, Action Items, Contradiction Scan."""
import json
import os
from typing import TypedDict

from langchain_core.documents import Document as LCDoc
from langchain_core.messages import HumanMessage, SystemMessage
from langgraph.graph import END, START, StateGraph
from sqlalchemy.orm import Session

from ..db.models import Document, DocumentChunk
from ..rag.grounding import grounded_answer
from ..rag.qdrant_store import query_vectors
from ..rag.reranker import rerank_documents
from ..services.insights import compare_documents
from ..services.llm_provider import invoke, llm


class WorkflowState(TypedDict, total=False):
    user_id: str
    kind: str
    query: str
    collection_id: str | None
    document_ids: list[str]
    docs: list
    report: str
    citations: list[dict]
    verification: dict
    extra: dict


WORKFLOW_PROMPTS = {
    "research": "Produce an exhaustive, structured research report synthesizing all evidence around the query.",
    "summarize_collection": "Synthesize an executive summary covering main themes, key findings, and open questions across these documents.",
    "action_items": "Extract all concrete action items, tasks, next steps, deadlines, and owners mentioned in these sources.",
    "contradictions": "Identify any disagreements, conflicting numbers, opposing recommendations, or tensions across the supplied documents.",
}


def run_workflow(
    db: Session,
    *,
    user_id: str,
    kind: str,
    query: str = "",
    collection_id: str | None = None,
    document_ids: list[str] | None = None,
) -> dict:
    if kind == "compare":
        ids = document_ids or [
            d.id
            for d in db.query(Document)
            .filter(Document.user_id == user_id, Document.status == "completed")
            .order_by(Document.created_at.desc())
            .limit(4)
            .all()
        ]
        comp = compare_documents(db, user_id, ids, focus=query or "key findings, methodology, and limitations")
        return {
            "kind": kind,
            "title": "Cross-Document Comparison",
            "report": comp["executive_summary"],
            "citations": comp.get("citations", []),
            "comparison": comp,
            "verification": {"status": "completed"},
        }

    def retrieve_step(state: WorkflowState) -> WorkflowState:
        target_query = state["query"].strip() or WORKFLOW_PROMPTS[state["kind"]]
        hits = query_vectors(
            target_query,
            user_id=state["user_id"],
            mode="hybrid",
            k=20,
            collection_id=state.get("collection_id"),
            document_ids=state.get("document_ids") or None,
        )
        reranked = rerank_documents(target_query, hits, top_n=10)
        docs = [d for d, _ in reranked]
        if not docs:
            # Fallback to sequential chunks if query is generic (e.g. summarize_collection)
            q = db.query(Document).filter(Document.user_id == state["user_id"], Document.status == "completed")
            if state.get("collection_id"):
                q = q.filter(Document.collection_id == state["collection_id"])
            if state.get("document_ids"):
                q = q.filter(Document.id.in_(state["document_ids"]))
            for doc in q.limit(6).all():
                for c in (
                    db.query(DocumentChunk)
                    .filter(DocumentChunk.document_id == doc.id)
                    .order_by(DocumentChunk.chunk_index.asc())
                    .limit(3)
                    .all()
                ):
                    docs.append(
                        LCDoc(
                            page_content=c.content,
                            metadata={
                                "chunk_id": c.id,
                                "document_id": doc.id,
                                "source_id": doc.id,
                                "title": doc.title,
                                "page_number": c.page_number,
                                "section": c.section,
                                "chunk_index": c.chunk_index,
                            },
                        )
                    )
        return {"docs": docs[:12]}

    def synthesize_step(state: WorkflowState) -> WorkflowState:
        docs = state.get("docs") or []
        if not docs:
            return {
                "report": "No completed documents were found for this workflow scope.",
                "citations": [],
                "verification": {"status": "abstained"},
            }
        prompt = f"{WORKFLOW_PROMPTS[state['kind']]} Focus: {state['query'] or 'all uploaded content'}"
        if os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY"):
            res = grounded_answer(prompt, docs, mode="research")
            return {
                "report": res["answer"],
                "citations": res["citations"],
                "verification": res["verification"],
            }
        # Offline fallback summary
        bullets = "\n".join(f"- **{d.metadata.get('title')} (p.{d.metadata.get('page_number', 1)})**: {d.page_content[:200]}..." for d in docs[:6])
        return {
            "report": f"### Workflow Preview ({state['kind']})\n\n{bullets}",
            "citations": [],
            "verification": {"status": "offline_preview"},
        }

    wf = StateGraph(WorkflowState)
    wf.add_node("retrieve", retrieve_step)
    wf.add_node("synthesize", synthesize_step)
    wf.add_edge(START, "retrieve")
    wf.add_edge("retrieve", "synthesize")
    wf.add_edge("synthesize", END)
    compiled = wf.compile()

    out = compiled.invoke(
        {
            "user_id": user_id,
            "kind": kind,
            "query": query,
            "collection_id": collection_id,
            "document_ids": document_ids or [],
        }
    )
    return {
        "kind": kind,
        "title": kind.replace("_", " ").title(),
        "report": out.get("report", ""),
        "citations": out.get("citations", []),
        "verification": out.get("verification", {}),
    }
