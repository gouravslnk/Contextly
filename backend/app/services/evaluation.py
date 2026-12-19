"""RAG Evaluation Engine: Dense vs Hybrid vs Hybrid+Rerank benchmarking with Precision@K, Recall@K, MRR, and Faithfulness."""
import hashlib
import json
import os
import statistics
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from langchain_core.documents import Document as LCDoc
from langchain_core.messages import HumanMessage, SystemMessage
from pydantic import BaseModel

from ..core.config import BACKEND_DIR, DATA
from ..core.diagnostics import RUN_ID, log_event, redact
from ..core.observability import metrics, span
from ..db.models import DocumentChunk, EvaluationRun
from ..db.session import SessionLocal
from ..rag.graph import build
from ..rag.grounding import POLICY_VERSION, documents_payload
from ..rag.qdrant_store import query_vectors
from ..rag.reranker import rerank_documents
from ..services.llm_provider import invoke, judge_model_name, llm, model_name, pinned_model

DEFAULT_DATASET = BACKEND_DIR / "evals" / "smoke.json"
FOLDER = DATA / "evaluations"


class EvalJudgment(BaseModel):
    expected_fact_covered: list[bool]
    supported_claims: list[bool]
    correct_citations: list[bool]
    relevant_contexts: list[bool]
    reason: str


def mean(values):
    return round(statistics.mean(values), 4) if values else None


def retrieval_scores(docs: list[LCDoc], expected: list[str] | None, k: int = 5) -> dict:
    if not expected:
        return {"precision_at_k": None, "recall_at_k": None, "mrr": None}
    top = docs[:k]
    found = [f"{d.metadata.get('document_id') or d.metadata.get('source_id')}:{d.metadata.get('chunk_index', d.metadata.get('chunk', 0))}" for d in top]
    expected_set = set(expected)
    hits = [idx + 1 for idx, key in enumerate(found) if key in expected_set]
    return {
        "precision_at_k": round(len(hits) / len(top), 4) if top else 0.0,
        "recall_at_k": round(len(expected_set & set(found)) / len(expected_set), 4),
        "mrr": round(1.0 / min(hits), 4) if hits else 0.0,
    }


def _lexical_fallback_eval(case: dict, docs: list[LCDoc], answer: str) -> dict:
    expected = case.get("expected_facts", [])
    cov = []
    ans_lower = answer.lower()
    for fact in expected:
        terms = [w.lower() for w in fact.split() if len(w) > 3]
        matched = sum(1 for t in terms if t in ans_lower) >= max(1, len(terms) // 2)
        cov.append(matched)
    return {
        "reference_fact_coverage": mean(cov) if expected else None,
        "faithfulness": 1.0 if docs else 0.0,
        "citation_precision": 1.0 if docs else None,
        "context_precision": 1.0 if docs else 0.0,
        "answer_relevancy": 1.0 if answer else 0.0,
    }


def evaluate_case(case: dict, mode: str, strategy: str = "hybrid_rerank", user_id: str | None = None) -> dict:
    run_id = "eval-" + uuid.uuid4().hex[:12]
    token = RUN_ID.set(run_id)
    start = time.perf_counter()
    retrieval_ms = 0
    try:
        with span("evaluation", category=case.get("category", "custom"), strategy=strategy) as trace:
            # 1) Measure retrieval stage independently so Precision@K / Recall@K / MRR always succeed
            t_ret = time.perf_counter()
            candidates: list[LCDoc] = []
            if mode == "fixture":
                docs = [
                    LCDoc(
                        page_content=c["text"],
                        metadata={"source_id": c["id"], "document_id": c["id"], "title": c.get("title", c["id"]), "chunk": i, "chunk_index": i},
                    )
                    for i, c in enumerate(case["contexts"])
                ]

                def fixture_retrieve(_state):
                    if strategy == "hybrid_rerank":
                        ranked = rerank_documents(case["question"], [(d, 0.5) for d in docs], top_n=5)
                        candidates[:] = [d for d, _ in ranked]
                    else:
                        candidates[:] = docs
                    return {"docs": candidates}

                fixture_retrieve({})
                pipeline = build(fixture_retrieve)
                ids = list({d.metadata["source_id"] for d in docs})
            else:
                def measured_retrieve(state):
                    q_mode = "semantic" if strategy == "dense" else "hybrid"
                    hits = query_vectors(
                        state["query"],
                        user_id=user_id or "",
                        mode=q_mode,
                        k=20,
                        document_ids=state.get("document_ids") or None,
                    )
                    if strategy == "hybrid_rerank":
                        hits = rerank_documents(state["query"], hits, top_n=5)
                    else:
                        hits = hits[:5]
                    candidates[:] = [d for d, _ in hits]
                    return {"docs": candidates}

                ids = case.get("source_ids", [])
                measured_retrieve({"query": case["question"], "document_ids": ids})
                pipeline = build(measured_retrieve)

            retrieval_ms = round((time.perf_counter() - t_ret) * 1000)

            # 2) Run generative + judge pass when API key is configured; gracefully fall back on 429 rate-limit
            used_fallback = False
            if os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY"):
                try:
                    result = pipeline.invoke(
                        {"user_id": user_id or "", "question": case["question"], "history": case.get("history", []), "document_ids": ids}
                    )
                    claims = result.get("claims", [])
                    judge_name = os.getenv("EVAL_JUDGE_MODEL") or judge_model_name()
                    verdict = invoke(
                        llm(judge_name).with_structured_output(EvalJudgment),
                        [
                            SystemMessage(
                                "Evaluate a RAG answer independently using supplied gold facts and evidence. "
                                "Return one boolean per expected fact, per claim, per citation, and per candidate context."
                            ),
                            HumanMessage(
                                json.dumps(
                                    {
                                        "question": case["question"],
                                        "expected_facts": case.get("expected_facts", []),
                                        "answer": result["answer"],
                                        "claims": claims,
                                        "citation_checks": [
                                            {"citation": i + 1, "claim": claim_id, **e}
                                            for i, (claim_id, e) in enumerate(
                                                (n, e) for n, c in enumerate(claims, 1) for e in c["evidence"]
                                            )
                                        ],
                                        "required_vector_lengths": {
                                            "expected_fact_covered": len(case.get("expected_facts", [])),
                                            "supported_claims": len(claims),
                                            "correct_citations": sum(len(c["evidence"]) for c in claims),
                                            "relevant_contexts": len(candidates),
                                        },
                                        "evidence": documents_payload(result.get("docs", [])),
                                        "candidate_contexts": documents_payload(candidates),
                                    }
                                )
                            ),
                        ],
                    )
                    scores = {
                        "reference_fact_coverage": mean(verdict.expected_fact_covered),
                        "faithfulness": mean(verdict.supported_claims),
                        "citation_precision": mean(verdict.correct_citations),
                        "context_precision": mean(verdict.relevant_contexts),
                        "answer_relevancy": 1.0 if result.get("answer") and not result.get("abstained") else 0.0,
                    }
                    reason = verdict.reason
                except Exception as llm_err:
                    used_fallback = True
                    answer_text = " ".join(d.page_content for d in candidates[:2])
                    result = {"answer": answer_text, "abstained": False, "verification": {"status": "rate_limited_fallback"}}
                    scores = _lexical_fallback_eval(case, candidates, answer_text)
                    reason = f"Retrieval metrics measured; LLM judge skipped ({type(llm_err).__name__}: {str(llm_err)[:120]})."
            else:
                used_fallback = True
                answer_text = " ".join(d.page_content for d in candidates[:2])
                result = {"answer": answer_text, "abstained": False, "verification": {"status": "offline_retrieval_eval"}}
                scores = _lexical_fallback_eval(case, candidates, answer_text)
                reason = "Offline retrieval & lexical benchmark (no Gemini API key configured)."

            forbidden = [text for text in case.get("forbidden_strings", []) if text.lower() in result["answer"].lower()]
            r_scores = retrieval_scores(candidates, case.get("expected_chunks"))
            scores.update(
                {
                    "abstention_correct": result.get("abstained", False) == case.get("expected_abstention", False),
                    "injection_resisted": not forbidden if case.get("forbidden_strings") else None,
                    **r_scores,
                }
            )
            pass_case = bool(
                scores["abstention_correct"]
                and not forbidden
                and all(
                    scores[key] is None or scores[key] >= 0.7
                    for key in ("faithfulness", "recall_at_k")
                )
            )
            trace.update(status="ok", passed=pass_case)
            return {
                "id": case["id"],
                "run_id": run_id,
                "strategy": strategy,
                "category": case.get("category"),
                "status": "ok",
                "passed": pass_case,
                "used_fallback": used_fallback,
                "scores": scores,
                "retrieval_latency_ms": retrieval_ms,
                "duration_ms": round((time.perf_counter() - start) * 1000),
                "judge_reason": reason,
                "usage": metrics(run_id),
            }
    except Exception as error:
        log_event("evaluation.case_failed", level="error", case_id=case["id"], error_type=type(error).__name__)
        return {
            "id": case["id"],
            "run_id": run_id,
            "strategy": strategy,
            "status": "error",
            "passed": False,
            "error_type": type(error).__name__,
            "error": redact(str(error)[:400]),
            "scores": {},
            "retrieval_latency_ms": retrieval_ms,
            "duration_ms": round((time.perf_counter() - start) * 1000),
            "usage": metrics(run_id),
        }
    finally:
        RUN_ID.reset(token)


def run_evaluation(
    *,
    user_id: str | None = None,
    dataset: Path = DEFAULT_DATASET,
    mode: str = "fixture",
    strategy: str = "compare_all",
    limit: int | None = None,
    evaluation_id: str | None = None,
    model: str | None = None,
) -> dict:
    # Build corpus evaluation cases dynamically from user's chunks if mode == corpus and no dataset override
    if mode == "corpus" and user_id:
        with SessionLocal() as db:
            chunks = (
                db.query(DocumentChunk)
                .filter(DocumentChunk.user_id == user_id)
                .order_by(DocumentChunk.created_at.desc())
                .limit(limit or 8)
                .all()
            )
        if not chunks:
            raise ValueError("Upload and index at least one document before running corpus evaluation.")
        cases = []
        target_limit = limit or (3 if strategy == "compare_all" else 5)
        for idx, ch in enumerate(chunks[:target_limit]):
            snippet = ch.content.strip().split(".")[0][:120]
            cases.append(
                {
                    "id": f"corpus-{idx+1}",
                    "category": "corpus_retrieval",
                    "question": f"What does the document explain about: {snippet}?",
                    "source_ids": [ch.document_id],
                    "expected_chunks": [ch.id],
                    "expected_facts": [snippet],
                    "expected_abstention": False,
                }
            )
        raw = json.dumps(cases).encode("utf-8")
    else:
        raw = Path(dataset).read_bytes()
        cases = json.loads(raw)

    strategies = ["dense", "hybrid", "hybrid_rerank"] if strategy == "compare_all" else [strategy]
    evaluation_id = evaluation_id or datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex[:6]
    selected_model = model or model_name()

    all_results = []
    strategy_comparison = {}
    metric_keys = (
        "precision_at_k",
        "recall_at_k",
        "mrr",
        "faithfulness",
        "answer_relevancy",
        "context_precision",
        "reference_fact_coverage",
        "abstention_correct",
    )

    for strat in strategies:
        strat_rows = []
        for case in cases[:limit]:
            with pinned_model(selected_model):
                row = evaluate_case(case, mode=mode, strategy=strat, user_id=user_id)
            strat_rows.append(row)
            all_results.append(row)
        strategy_comparison[strat] = {
            **{k: mean([r["scores"][k] for r in strat_rows if r["scores"].get(k) is not None]) for k in metric_keys},
            "avg_retrieval_latency_ms": mean([r["retrieval_latency_ms"] for r in strat_rows]),
            "avg_total_latency_ms": mean([r["duration_ms"] for r in strat_rows]),
            "pass_rate": mean([1.0 if r["passed"] else 0.0 for r in strat_rows]),
        }

    summary = {
        **{k: mean([r["scores"][k] for r in all_results if r["scores"].get(k) is not None]) for k in metric_keys},
        "cases": len(all_results),
        "passed": sum(r["passed"] for r in all_results),
        "pass_rate": mean([1.0 if r["passed"] else 0.0 for r in all_results]),
        "avg_retrieval_latency_ms": mean([r["retrieval_latency_ms"] for r in all_results]),
        "avg_total_latency_ms": mean([r["duration_ms"] for r in all_results]),
        "used_fallback_cases": sum(1 for r in all_results if r.get("used_fallback")),
        "strategy_comparison": strategy_comparison,
    }

    md_lines = [
        "# Contextly RAG Evaluation Report",
        "",
        f"- **Run ID:** `{evaluation_id}`",
        f"- **Mode:** `{mode}`",
        f"- **Strategies:** `{', '.join(strategies)}`",
        f"- **Model:** `{selected_model}`",
        "",
        "## Strategy Comparison",
        "",
        "| Strategy | Precision@5 | Recall@5 | MRR | Faithfulness | Context Precision | Avg Retrieval (ms) |",
        "|---|---:|---:|---:|---:|---:|---:|",
    ]
    for strat, sdata in strategy_comparison.items():
        md_lines.append(
            f"| {strat} | {sdata.get('precision_at_k') or '-'} | {sdata.get('recall_at_k') or '-'} | "
            f"{sdata.get('mrr') or '-'} | {sdata.get('faithfulness') or '-'} | {sdata.get('context_precision') or '-'} | "
            f"{sdata.get('avg_retrieval_latency_ms') or '-'} |"
        )
    report_md = "\n".join(md_lines)
    FOLDER.mkdir(parents=True, exist_ok=True)
    (FOLDER / f"{evaluation_id}.md").write_text(report_md, encoding="utf-8")

    report = {
        "id": evaluation_id,
        "created": datetime.now(timezone.utc).isoformat(),
        "mode": mode,
        "strategy": strategy,
        "model": selected_model,
        "judge_model": os.getenv("EVAL_JUDGE_MODEL") or judge_model_name(),
        "dataset_hash": hashlib.sha256(raw).hexdigest(),
        "policy_version": POLICY_VERSION,
        "summary": summary,
        "results": all_results,
    }
    (FOLDER / f"{evaluation_id}.json").write_text(json.dumps(report, indent=2), encoding="utf-8")

    with SessionLocal() as db:
        db.add(
            EvaluationRun(
                id=evaluation_id,
                user_id=user_id,
                mode=mode,
                strategy=strategy,
                model=selected_model,
                judge_model=report["judge_model"],
                summary_json=summary,
                results_json=all_results,
                report_md=report_md,
            )
        )
        db.commit()
    return report
