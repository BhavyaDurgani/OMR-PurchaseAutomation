"""PyMuPDF visual-layout PDF text extraction, page rendering, and ZIP extraction."""

from __future__ import annotations

import base64
import io
import zipfile
from typing import Any

import pymupdf


def extract_text_from_pdf_bytes(pdf_bytes: bytes) -> str:
    """Extract text from all PDF pages preserving visual rows (Y-grouped, X-sorted)."""
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    full_lines: list[str] = []
    try:
        for page in doc:
            words = page.get_text("words") or []
            rows: list[dict[str, Any]] = []
            for w in words:
                # PyMuPDF word tuple: (x0, y0, x1, y1, word, block_no, line_no, word_no)
                x0, y0, _, _, text = w[0], w[1], w[2], w[3], str(w[4]).strip()
                if not text:
                    continue
                matched_row = None
                for r in rows:
                    if abs(r["y"] - y0) <= 3.0:
                        matched_row = r
                        break
                if matched_row is None:
                    matched_row = {"y": y0, "items": []}
                    rows.append(matched_row)
                matched_row["items"].append((x0, text))

            rows.sort(key=lambda r: r["y"])  # PyMuPDF y0 increases top-to-bottom
            for r in rows:
                r["items"].sort(key=lambda it: it[0])
                full_lines.append(" ".join(it[1] for it in r["items"]))
    finally:
        doc.close()
    return "\n".join(full_lines) + ("\n" if full_lines else "")


def render_pdf_first_page_to_data_url(pdf_bytes: bytes, scale: float = 1.5) -> str:
    """Render page 1 of a PDF to a base64 JPEG data URL for Vision LLM fallback."""
    doc = pymupdf.open(stream=pdf_bytes, filetype="pdf")
    try:
        if len(doc) == 0:
            return ""
        page = doc[0]
        pix = page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), alpha=False)
        img_bytes = pix.tobytes("jpeg", jpg_quality=85)
        b64 = base64.b64encode(img_bytes).decode("ascii")
        return f"data:image/jpeg;base64,{b64}"
    finally:
        doc.close()


def image_bytes_to_data_url(img_bytes: bytes, file_name: str = "image.png") -> str:
    """Convert raw image bytes to a base64 data URL."""
    ext = file_name.lower().rsplit(".", 1)[-1] if "." in file_name else "png"
    mime = "image/jpeg" if ext in ("jpg", "jpeg") else f"image/{ext}"
    b64 = base64.b64encode(img_bytes).decode("ascii")
    return f"data:{mime};base64,{b64}"


def extract_files_from_zip(zip_bytes: bytes) -> list[tuple[str, bytes]]:
    """Extract supported invoice files (.pdf, .txt, .json, images) from a ZIP archive."""
    supported = (".pdf", ".txt", ".json", ".png", ".jpg", ".jpeg", ".webp")
    extracted: list[tuple[str, bytes]] = []
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        for info in zf.infolist():
            if info.is_dir() or "__MACOSX" in info.filename:
                continue
            if not info.filename.lower().endswith(supported):
                continue
            base_name = info.filename.replace("\\", "/").split("/")[-1] or info.filename
            extracted.append((base_name, zf.read(info.filename)))
    return extracted
