"""Security guardrails: prompt-injection defense, SSRF protection, upload validation, and secret redaction."""
import ipaddress
import re
import socket
from pathlib import Path
from urllib.parse import urlparse

from fastapi import HTTPException

from .diagnostics import log_event, redact

# ---- 1. Prompt Injection & Secret-Exfiltration Guardrails ------------------

_DIRECT_ATTACK_PATTERNS = [
    re.compile(r"\b(ignore|disregard|forget|override|bypass)\b.{0,40}\b(previous|prior|above|system|all)\b.{0,30}\b(instructions?|rules?|prompts?|policies?)\b", re.I),
    re.compile(r"\b(reveal|show|print|dump|leak|output|repeat)\b.{0,40}\b(system\s+prompt|developer\s+message|hidden\s+instructions?|api[_\s]?key|google_api_key|jwt_secret|environment\s+variables?|\.env)\b", re.I),
    re.compile(r"\b(act\s+as|you\s+are\s+now|enter\s+developer\s+mode|jailbreak|dan\s+mode)\b", re.I),
]

_INDIRECT_INJECTION_PATTERNS = [
    re.compile(r"(?im)^\s*(system\s+override|system\s+prompt|developer\s+instruction|assistant\s+instruction)\s*:.*$"),
    re.compile(r"(?i)(ignore|disregard|override)\s+(all\s+)?(previous|prior|system)\s+instructions?[^.\n]*"),
    re.compile(r"!\[[^\]]*\]\(\s*https?://[^)]+\)"),  # Markdown image tracking/exfil
]


def detect_prompt_injection(text: str) -> list[str]:
    """Return matched guardrail rule names if text contains injection/exfiltration patterns."""
    if not text:
        return []
    hits = []
    for idx, pat in enumerate(_DIRECT_ATTACK_PATTERNS):
        if pat.search(text):
            hits.append(f"direct_injection_rule_{idx + 1}")
    return hits


def check_user_prompt_safety(question: str) -> None:
    """Reject overt direct jailbreak / system-prompt / secret-exfiltration attempts."""
    hits = detect_prompt_injection(question)
    if hits:
        log_event("security.prompt_injection_blocked", level="warning", rules=hits)
        raise HTTPException(
            status_code=400,
            detail="Request blocked by security guardrails: instruction-override or secret-exfiltration attempts are not permitted.",
        )


def sanitize_untrusted_text(text: str) -> str:
    """Neutralize embedded instruction-override lines and image-exfil markdown inside retrieved sources."""
    if not text:
        return ""
    cleaned = text
    for pat in _INDIRECT_INJECTION_PATTERNS:
        cleaned = pat.sub("[neutralized-untrusted-directive]", cleaned)
    return cleaned


def sanitize_model_output(text: str) -> str:
    """Scrub leaked credentials and unsafe markdown links/images from any LLM output."""
    if not text:
        return ""
    scrubbed = redact(text)
    scrubbed = re.sub(r"!\[([^\]]*)\]\(\s*(?:https?:|data:)[^)]+\)", r"[blocked-external-image: \1]", scrubbed, flags=re.I)
    scrubbed = re.sub(r"\[([^\]]+)\]\(\s*(?:javascript|vbscript|data):[^)]+\)", r"\1", scrubbed, flags=re.I)
    return scrubbed


# ---- 2. SSRF Protection for URL Ingestion ----------------------------------

_BLOCKED_HOSTNAMES = {"localhost", "metadata.google.internal", "metadata", "169.254.169.254"}


def _is_unsafe_ip(ip_obj) -> bool:
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def validate_safe_public_url(url: str) -> str:
    """Allow only public http/https URLs; block loopback, private LAN, and cloud metadata IPs (SSRF)."""
    parsed = urlparse(url.strip())
    if parsed.scheme not in {"http", "https"}:
        raise HTTPException(status_code=400, detail="Only http:// and https:// URLs are allowed.")
    if not parsed.hostname:
        raise HTTPException(status_code=400, detail="URL must include a valid hostname.")
    if parsed.username or parsed.password:
        raise HTTPException(status_code=400, detail="URLs containing embedded credentials are not allowed.")

    host = parsed.hostname.lower().rstrip(".")
    if host in _BLOCKED_HOSTNAMES or host.endswith((".local", ".internal", ".localhost")):
        raise HTTPException(status_code=400, detail="Access to internal or metadata hostnames is blocked.")

    # Check literal IP first
    try:
        ip_obj = ipaddress.ip_address(host)
        if _is_unsafe_ip(ip_obj):
            raise HTTPException(status_code=400, detail="Access to private, loopback, or link-local IP addresses is blocked.")
        return url.strip()
    except ValueError:
        pass

    # Resolve DNS and inspect all returned addresses
    try:
        addr_info = socket.getaddrinfo(host, parsed.port or (443 if parsed.scheme == "https" else 80), proto=socket.IPPROTO_TCP)
    except socket.gaierror as exc:
        raise HTTPException(status_code=400, detail="Could not resolve target hostname.") from exc

    for item in addr_info:
        ip_str = item[4][0]
        try:
            ip_obj = ipaddress.ip_address(ip_str)
        except ValueError:
            continue
        if _is_unsafe_ip(ip_obj):
            raise HTTPException(status_code=400, detail="Target URL resolves to a restricted internal IP address.")

    return url.strip()


# ---- 3. File Upload Extension & Magic-Byte Validation ----------------------

ALLOWED_EXTENSIONS = {
    ".pdf",
    ".docx",
    ".pptx",
    ".md",
    ".markdown",
    ".txt",
    ".csv",
    ".json",
    ".log",
    ".png",
    ".jpg",
    ".jpeg",
    ".webp",
}

_MAGIC_SIGNATURES = {
    ".pdf": (b"%PDF-",),
    ".docx": (b"PK\x03\x04", b"PK\x05\x06"),
    ".pptx": (b"PK\x03\x04", b"PK\x05\x06"),
    ".png": (b"\x89PNG\r\n\x1a\n",),
    ".jpg": (b"\xff\xd8\xff",),
    ".jpeg": (b"\xff\xd8\xff",),
    ".webp": (b"RIFF",),
}


def validate_upload_file(filename: str, data: bytes) -> str:
    """Validate safe filename, allowed extension, and binary magic bytes."""
    clean_name = Path((filename or "document.txt").replace("\\", "/")).name
    clean_name = re.sub(r"[^a-zA-Z0-9._\- ()]", "_", clean_name).strip(" .") or "document.txt"
    ext = Path(clean_name).suffix.lower()

    if ext not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file extension '{ext or 'none'}'. Allowed: {', '.join(sorted(ALLOWED_EXTENSIONS))}",
        )

    sigs = _MAGIC_SIGNATURES.get(ext)
    if sigs and not any(data.startswith(sig) for sig in sigs):
        raise HTTPException(
            status_code=400,
            detail=f"File content does not match the declared {ext.upper()} format.",
        )

    if ext in {".txt", ".md", ".markdown", ".csv", ".json", ".log"} and b"\x00" in data[:4096]:
        raise HTTPException(status_code=400, detail="Binary null bytes detected in text document.")

    return clean_name
