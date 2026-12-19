# Contextly: Personal AI Knowledge Intelligence Platform

Contextly is a full-stack, multi-tenant AI knowledge management and RAG intelligence platform combining organized collections, hybrid vector + BM25 search, cross-encoder reranking, citation-verified chat, knowledge graphs, study tools, and automated RAG evaluation.

## Modules & Capabilities

1. **Authentication & Multi-Tenant Workspaces** — Argon2 password hashing (`pwdlib`), JWT Bearer & HttpOnly cookie sessions (`PyJWT`), workspace & collection isolation enforced in both SQLAlchemy and Qdrant filters.
2. **Knowledge Library** — Multi-file drag-and-drop & URL ingestion for PDF (`PyMuPDF` with page numbers), DOCX (`python-docx`), PPTX (`python-pptx` per slide), CSV (`pandas`), Markdown/TXT, and Images (RapidOCR / Gemini Vision OCR), plus versioning, rename, retry, preview, and S3/local object storage.
3. **Collections** — Organize documents into color-coded workspaces and scope retrieval/chat to specific collections.
4. **Contextly AI Chat** — SSE streaming chat with **Ask / Research / Summarize** modes, optional **General Knowledge** toggle, conversation memory, inline verified citations with page numbers & verbatim quotes, document reader modal, and user feedback.
5. **Smart Search** — Dedicated search workspace comparing **Exact (BM25)**, **Semantic (Dense)**, and **Hybrid (RRF + Rerank)** modes with highlighted excerpts and search history.
6. **Knowledge Insights** — Automatic short & detailed document summaries, topic cards, interactive `@xyflow/react` Knowledge Graph, and cross-document comparison tables.
7. **Study Assistant** — AI-generated flashcards (flip reveal, difficulty, mastery tracking) and interactive MCQ quizzes with explanations and weak-topic identification.
8. **AI Workflows, Analytics & RAG Evaluation** — Predefined LangGraph workflows (`research`, `compare`, `summarize_collection`, `action_items`, `contradictions`), token/latency analytics, and strategy evaluation comparing `dense`, `hybrid`, and `hybrid_rerank` on Precision@5, Recall@5, MRR, Faithfulness, and Context Precision.

## Technology Stack

- **Frontend:** React 19, JavaScript (JSX), Vite 8, Tailwind CSS v4, TanStack Query v5, React Flow (`@xyflow/react`), Lucide Icons
- **Backend:** Python, FastAPI, Pydantic v2, SQLAlchemy 2.1, Alembic, PyJWT, pwdlib (Argon2)
- **AI & Retrieval:** LangGraph, LangChain, Google GenAI (`google-genai`), Qdrant (dense + BM25 sparse hybrid RRF), BGE (`sentence-transformers` optional) / Gemini embeddings & reranking
- **Infrastructure:** PostgreSQL 17, Redis + Celery, Qdrant, MinIO (S3) via Docker Compose — with zero-Docker local fallback (`SQLite` + embedded Qdrant + `BackgroundTasks`)

## Quick Start (Local Mode - Zero Docker Required)

1. Configure `backend/.env` from [backend/.env.example](backend/.env.example) and set `GOOGLE_API_KEY`.
2. Start the backend:
   ```cmd
   start-backend.cmd
   ```
3. Start the frontend:
   ```cmd
   start-frontend.cmd
   ```
4. Open `http://localhost:5173`.

## Quick Start (Full Production Stack via Docker Compose)

```sh
docker compose up --build
```
- Frontend: `http://localhost:3000`
- Backend API & Swagger docs: `http://localhost:8000/docs`
- Qdrant dashboard: `http://localhost:6333/dashboard`
- MinIO console: `http://localhost:9001`

## Testing

- **Backend:** `backend\.venv\Scripts\python.exe -m pytest backend/tests`
- **Frontend:** `cd frontend && npm.cmd test && npm.cmd run build`
