"""Application configuration with dual-mode Docker (Postgres/Redis/Qdrant/S3) and local fallback."""
import os
import secrets
from pathlib import Path


def load_dotenv() -> None:
    """Load environment variables from backend/.env or project root .env without overriding existing env."""
    backend_dir = Path(__file__).resolve().parents[2]
    for env_file in (backend_dir / ".env", backend_dir.parent / ".env"):
        if not env_file.is_file():
            continue
        for line in env_file.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, value = line.split("=", 1)
            os.environ.setdefault(key.strip(), value.strip().strip("\"'"))


load_dotenv()

BACKEND_DIR = Path(__file__).resolve().parents[2]
DATA = Path(os.getenv("DATA_DIR", "data"))
if not DATA.is_absolute():
    DATA = BACKEND_DIR / DATA
DATA.mkdir(parents=True, exist_ok=True)
(DATA / "uploads").mkdir(exist_ok=True)
(DATA / "logs").mkdir(exist_ok=True)
(DATA / "evaluations").mkdir(exist_ok=True)

# LLM & Embedding configuration
LLM_PROVIDER = os.getenv("LLM_PROVIDER", "gemini").lower()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite")
OPENAI_MODEL = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
OPENAI_BASE_URL = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")

EMBED_PROVIDER = os.getenv("EMBED_PROVIDER", "auto").lower()
EMBED_MODEL = os.getenv("EMBED_MODEL", "models/gemini-embedding-001")
BGE_EMBED_MODEL = os.getenv("BGE_EMBED_MODEL", "BAAI/bge-small-en-v1.5")
EMBED_DIM = int(os.getenv("EMBED_DIM", "384" if EMBED_PROVIDER == "bge" else "768"))

RERANKER_PROVIDER = os.getenv("RERANKER_PROVIDER", "auto").lower()
BGE_RERANKER_MODEL = os.getenv("BGE_RERANKER_MODEL", "BAAI/bge-reranker-base")

# Chunking & Retrieval configuration
CHUNK_SIZE = int(os.getenv("CHUNK_SIZE", "1400"))
CHUNK_OVERLAP = int(os.getenv("CHUNK_OVERLAP", "200"))
SEMANTIC_CHUNKING = os.getenv("SEMANTIC_CHUNKING", "true").lower() == "true"
RAG_RETRIEVE_K = int(os.getenv("RAG_RETRIEVE_K", "20"))
RAG_RERANK_TOP_N = int(os.getenv("RAG_RERANK_TOP_N", "5"))
RAG_CONTEXT_CHARACTERS = int(os.getenv("RAG_CONTEXT_CHARACTERS", "24000"))

# Database: PostgreSQL in production/Docker, SQLite local fallback
def _normalize_database_url(raw: str | None) -> str:
    url = (raw or "").strip()
    if not url:
        return f"sqlite:///{(DATA / 'contextly.db').as_posix()}"
    if url.startswith("postgres://"):
        return "postgresql+psycopg://" + url[len("postgres://") :]
    if url.startswith("postgresql://"):
        return "postgresql+psycopg://" + url[len("postgresql://") :]
    return url


DATABASE_URL = _normalize_database_url(os.getenv("DATABASE_URL"))

# Vector Store: Qdrant server/cloud URL or embedded local directory
QDRANT_URL = os.getenv("QDRANT_URL", "").strip()
QDRANT_API_KEY = os.getenv("QDRANT_API_KEY", "").strip()
COLLECTION = os.getenv("QDRANT_COLLECTION", "contextly_chunks")

# Background Worker: Redis + Celery or FastAPI BackgroundTasks fallback
REDIS_URL = os.getenv("REDIS_URL", "").strip()
CELERY_BROKER_URL = os.getenv("CELERY_BROKER_URL", "").strip() or REDIS_URL
CELERY_RESULT_BACKEND = os.getenv("CELERY_RESULT_BACKEND", "").strip() or REDIS_URL

# Optional S3/MinIO object storage
S3_ENDPOINT_URL = os.getenv("S3_ENDPOINT_URL", "").strip()
S3_BUCKET = os.getenv("S3_BUCKET", "").strip()
S3_ACCESS_KEY = os.getenv("S3_ACCESS_KEY", "").strip()
S3_SECRET_KEY = os.getenv("S3_SECRET_KEY", "").strip()
S3_REGION = os.getenv("S3_REGION", "us-east-1").strip()

# Auth & CORS
def _resolve_jwt_secret() -> str:
    env_secret = os.getenv("JWT_SECRET_KEY", "").strip()
    if env_secret:
        return env_secret
    secret_file = DATA / ".jwt_secret"
    if secret_file.is_file():
        return secret_file.read_text(encoding="utf-8").strip()
    generated = secrets.token_urlsafe(48)
    secret_file.write_text(generated, encoding="utf-8")
    return generated


JWT_SECRET_KEY = _resolve_jwt_secret()
JWT_ALGORITHM = "HS256"
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "10080"))

CORS_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in os.getenv("CORS_ORIGINS", "http://localhost:5173,http://127.0.0.1:5173").split(",")
    if origin.strip()
]
SERVE_FRONTEND = os.getenv("SERVE_FRONTEND", "").lower() in {"1", "true", "yes"}
