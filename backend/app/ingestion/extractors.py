"""Format-aware document extraction preserving page numbers and structural sections."""
import io
import os
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass
class ExtractedSection:
    page_number: int
    section: str
    text: str


@dataclass
class ExtractedDocument:
    file_type: str
    page_count: int
    sections: list[ExtractedSection]
    full_text: str


def _clean_text(text: str) -> str:
    return re.sub(r"\n{3,}", "\n\n", text).strip()


def extract_pdf(data: bytes) -> ExtractedDocument:
    import fitz  # PyMuPDF

    sections: list[ExtractedSection] = []
    with fitz.open(stream=data, filetype="pdf") as doc:
        page_count = len(doc)
        for idx, page in enumerate(doc, start=1):
            text = _clean_text(page.get_text("text") or "")
            if text:
                sections.append(ExtractedSection(page_number=idx, section=f"Page {idx}", text=text))
    full_text = "\n\n".join(s.text for s in sections)
    if len(full_text) < 20:
        raise ValueError("No selectable text found in PDF. Scanned PDFs require OCR before indexing.")
    return ExtractedDocument(file_type="pdf", page_count=max(page_count, 1), sections=sections, full_text=full_text)


def extract_docx(data: bytes) -> ExtractedDocument:
    import docx

    doc = docx.Document(io.BytesIO(data))
    sections: list[ExtractedSection] = []
    current_heading = "Document"
    buffer: list[str] = []
    page_approx = 1

    def flush():
        nonlocal page_approx
        text = _clean_text("\n".join(buffer))
        if text:
            sections.append(ExtractedSection(page_number=page_approx, section=current_heading, text=text))
            page_approx += max(1, len(text) // 2500)
        buffer.clear()

    for para in doc.paragraphs:
        style_name = (para.style.name or "").lower() if para.style else ""
        txt = para.text.strip()
        if not txt:
            continue
        if style_name.startswith("heading"):
            flush()
            current_heading = txt[:200]
            buffer.append(f"## {txt}")
        else:
            buffer.append(txt)
    for table in doc.tables:
        rows = [" | ".join(cell.text.strip().replace("\n", " ") for cell in row.cells) for row in table.rows]
        if rows:
            buffer.append("\n".join(rows))
    flush()
    full_text = "\n\n".join(s.text for s in sections)
    if len(full_text) < 10:
        raise ValueError("No readable text found in DOCX file.")
    return ExtractedDocument(file_type="docx", page_count=max(len(sections), 1), sections=sections, full_text=full_text)


def extract_pptx(data: bytes) -> ExtractedDocument:
    from pptx import Presentation

    prs = Presentation(io.BytesIO(data))
    sections: list[ExtractedSection] = []
    for idx, slide in enumerate(prs.slides, start=1):
        title = f"Slide {idx}"
        lines: list[str] = []
        if slide.shapes.title and slide.shapes.title.text.strip():
            title = f"Slide {idx}: {slide.shapes.title.text.strip()[:120]}"
        for shape in slide.shapes:
            if shape.has_text_frame:
                txt = shape.text_frame.text.strip()
                if txt:
                    lines.append(txt)
            elif shape.has_table:
                for row in shape.table.rows:
                    lines.append(" | ".join(c.text.strip() for c in row.cells))
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            notes = slide.notes_slide.notes_text_frame.text.strip()
            if notes:
                lines.append(f"Speaker notes: {notes}")
        body = _clean_text("\n".join(lines))
        if body:
            sections.append(ExtractedSection(page_number=idx, section=title, text=body))
    full_text = "\n\n".join(s.text for s in sections)
    if len(full_text) < 10:
        raise ValueError("No readable text found in PPTX presentation.")
    return ExtractedDocument(file_type="pptx", page_count=max(len(prs.slides), 1), sections=sections, full_text=full_text)


def extract_csv(data: bytes) -> ExtractedDocument:
    import pandas as pd

    df = pd.read_csv(io.BytesIO(data))
    if df.empty:
        raise ValueError("CSV file contains no rows.")
    sections: list[ExtractedSection] = []
    batch = 40
    for idx, start in enumerate(range(0, len(df), batch), start=1):
        chunk_df = df.iloc[start : start + batch]
        md_table = chunk_df.to_markdown(index=False)
        sections.append(ExtractedSection(page_number=idx, section=f"Rows {start + 1}-{start + len(chunk_df)}", text=md_table))
    full_text = "\n\n".join(s.text for s in sections)
    return ExtractedDocument(file_type="csv", page_count=len(sections), sections=sections, full_text=full_text)


def extract_image(data: bytes, ext: str) -> ExtractedDocument:
    # 1) Try local RapidOCR if installed
    try:
        from rapidocr_onnxruntime import RapidOCR

        ocr = RapidOCR()
        result, _ = ocr(data)
        text = _clean_text("\n".join(item[1] for item in (result or []) if len(item) >= 2))
        if len(text) >= 10:
            return ExtractedDocument(
                file_type=ext.lstrip("."),
                page_count=1,
                sections=[ExtractedSection(page_number=1, section="Image OCR", text=text)],
                full_text=text,
            )
    except Exception:
        pass
    # 2) Try Gemini multimodal OCR if API key is configured
    api_key = os.getenv("GOOGLE_API_KEY") or os.getenv("GEMINI_API_KEY")
    if api_key:
        from google import genai
        from google.genai import types
        from ..core.config import GEMINI_MODEL

        mime = f"image/{'jpeg' if ext in ('.jpg', '.jpeg') else ext.lstrip('.')}"
        with genai.Client(api_key=api_key) as client:
            resp = client.models.generate_content(
                model=GEMINI_MODEL,
                contents=[
                    types.Part.from_bytes(data=data, mime_type=mime),
                    "Extract all readable text, tables, and diagram labels faithfully in Markdown.",
                ],
            )
        text = _clean_text(resp.text or "")
        if len(text) >= 10:
            return ExtractedDocument(
                file_type=ext.lstrip("."),
                page_count=1,
                sections=[ExtractedSection(page_number=1, section="Image OCR (Vision)", text=text)],
                full_text=text,
            )
    raise ValueError("Image OCR requires rapidocr-onnxruntime or a configured Gemini API key.")


def extract_text_or_markdown(data: bytes, file_type: str) -> ExtractedDocument:
    text = _clean_text(data.decode("utf-8", errors="replace"))
    if len(text) < 10:
        raise ValueError("Document contains too little readable text.")
    return ExtractedDocument(
        file_type=file_type,
        page_count=max(1, len(text) // 2800),
        sections=[ExtractedSection(page_number=1, section="", text=text)],
        full_text=text,
    )


def extract_url(url: str) -> ExtractedDocument:
    from markitdown import MarkItDown
    from ..core.guardrails import validate_safe_public_url

    safe_url = validate_safe_public_url(url)
    md = MarkItDown()
    text = _clean_text(md.convert(safe_url).text_content or "")
    if len(text) < 20:
        raise ValueError("No readable text could be extracted from the URL.")
    return ExtractedDocument(
        file_type="url",
        page_count=max(1, len(text) // 2800),
        sections=[ExtractedSection(page_number=1, section="Web Source", text=text)],
        full_text=text,
    )


def extract_document(filename: str, data: bytes | None = None, url: str | None = None) -> ExtractedDocument:
    if url:
        return extract_url(url)
    if data is None:
        raise ValueError("Document bytes are missing.")
    ext = Path(filename).suffix.lower()
    if ext == ".pdf":
        return extract_pdf(data)
    if ext == ".docx":
        return extract_docx(data)
    if ext == ".pptx":
        return extract_pptx(data)
    if ext == ".csv":
        return extract_csv(data)
    if ext in (".png", ".jpg", ".jpeg", ".webp"):
        return extract_image(data, ext)
    if ext in (".md", ".markdown"):
        return extract_text_or_markdown(data, "md")
    if ext in (".txt", ".log", ".json", ".py", ".ts", ".js"):
        return extract_text_or_markdown(data, ext.lstrip(".") or "txt")
    # Generic fallback via MarkItDown (delete=False avoids Windows file-lock PermissionError)
    import tempfile
    from markitdown import MarkItDown

    tmp_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=ext or ".bin", delete=False) as tmp:
            tmp.write(data)
            tmp_path = Path(tmp.name)
        text = _clean_text(MarkItDown().convert(str(tmp_path)).text_content or "")
    finally:
        if tmp_path is not None:
            tmp_path.unlink(missing_ok=True)
    if len(text) < 10:
        raise ValueError(f"Unsupported or empty document ({ext or 'unknown'}).")
    return ExtractedDocument(
        file_type=ext.lstrip(".") or "file",
        page_count=max(1, len(text) // 2800),
        sections=[ExtractedSection(page_number=1, section="", text=text)],
        full_text=text,
    )
