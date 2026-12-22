"""Shared helpers for Tally DMS PDF paths (Windows/UNC paths), saving PDFs, and tracking saved PDFs."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

DEFAULT_TALLY_PDF_SAVE_DIR = r"\\ACCOUNTS-OMR\Purchase Documents"
SAVED_PDFS_REGISTRY_PATH = Path(__file__).resolve().parent.parent / "tally_saved_pdfs_registry.json"


def get_effective_pdf_save_dir(configured_dir: str | None = None) -> str:
    """Resolve the effective PDF save directory from config, env, or default."""
    raw = (configured_dir or "").strip()
    if not raw:
        raw = (
            os.getenv("TALLY_PDF_SAVE_DIR")
            or os.getenv("VITE_TALLY_PDF_SAVE_DIR")
            or DEFAULT_TALLY_PDF_SAVE_DIR
        ).strip()
    if re.match(r"^\\\\ibmserver\\e\\tally document\\purchase$", raw, re.IGNORECASE):
        return DEFAULT_TALLY_PDF_SAVE_DIR
    return raw


def normalize_target_dir(raw_dir: str) -> str:
    """Normalize a Windows local or UNC directory path."""
    dir_str = str(raw_dir or "").strip()
    if not dir_str:
        return ""
    dir_str = dir_str.replace("/", "\\")
    if re.match(r"^\\[^\\]", dir_str):
        dir_str = "\\" + dir_str
    dir_str = re.sub(r"^\\{3,}", r"\\\\", dir_str)
    if not re.match(r"^[A-Za-z]:\\$", dir_str):
        dir_str = dir_str.rstrip("\\")
    return dir_str


def sanitize_pdf_file_name(raw_name: str) -> str:
    """Sanitize a PDF filename for Windows/UNC storage."""
    base = re.split(r"[/\\]", str(raw_name or "invoice.pdf"))[-1] or "invoice.pdf"
    return re.sub(r'[<>:"/\\|?*]', "_", base)


def build_target_pdf_path(raw_dir: str, raw_file_name: str) -> str:
    """Build the full target path for a PDF attachment."""
    norm_dir = normalize_target_dir(raw_dir)
    if not norm_dir:
        return ""
    safe_name = sanitize_pdf_file_name(raw_file_name)
    return f"{norm_dir}{safe_name}" if norm_dir.endswith("\\") else f"{norm_dir}\\{safe_name}"


def is_unc_network_path(raw_dir: str) -> bool:
    """Return True if the directory is a Windows UNC share path."""
    return bool(re.match(r"^\\\\[^\\]+\\[^\\]+", normalize_target_dir(raw_dir)))


def save_pdf_bytes(file_name: str, pdf_bytes: bytes, target_dir: str = "", dry_run: bool = False) -> dict:
    """Save PDF bytes to the target directory (or local TallyPDFs fallback)."""
    safe_name = sanitize_pdf_file_name(file_name)
    custom_dir = normalize_target_dir(target_dir or get_effective_pdf_save_dir())
    if custom_dir:
        pdf_dir = os.path.normpath(custom_dir)
    else:
        pdf_dir = str(Path(__file__).resolve().parent.parent / "TallyPDFs")
    full_path = os.path.join(pdf_dir, safe_name)

    if not dry_run:
        try:
            if not os.path.exists(pdf_dir):
                os.makedirs(pdf_dir, exist_ok=True)
        except OSError:
            # UNC share roots may already exist and reject makedirs
            pass
        with open(full_path, "wb") as f:
            f.write(pdf_bytes)

    return {"ok": True, "fileName": safe_name, "fullPath": full_path}


def _norm_inv_key(invoice_number: str) -> str:
    return re.sub(r"[^A-Z0-9]", "", str(invoice_number or "").strip().upper())


def load_saved_pdfs_registry(registry_path: Path = SAVED_PDFS_REGISTRY_PATH) -> dict[str, dict[str, str]]:
    """Load mapping of {company: {normalized_invoice: saved_pdf_path}}."""
    try:
        if not registry_path.exists():
            return {}
        data = json.loads(registry_path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_saved_pdfs_registry(registry: dict[str, dict[str, str]], registry_path: Path = SAVED_PDFS_REGISTRY_PATH) -> None:
    """Persist saved PDFs registry to disk."""
    try:
        registry_path.parent.mkdir(parents=True, exist_ok=True)
        registry_path.write_text(json.dumps(registry, indent=2), encoding="utf-8")
    except Exception:
        pass


def record_saved_pdf(
    company_name: str,
    invoice_number: str,
    full_path: str,
    registry_path: Path = SAVED_PDFS_REGISTRY_PATH,
) -> None:
    """Record a saved PDF path against a Tally company and invoice number."""
    nk = _norm_inv_key(invoice_number)
    if not company_name or len(nk) < 2 or not full_path:
        return
    reg = load_saved_pdfs_registry(registry_path)
    reg.setdefault(company_name, {})[nk] = full_path
    save_saved_pdfs_registry(reg, registry_path)


def delete_pdf_file(full_path: str) -> bool:
    """Delete a saved PDF file from disk/UNC share if it exists."""
    if not full_path:
        return False
    try:
        if os.path.isfile(full_path):
            os.remove(full_path)
            return True
    except OSError:
        pass
    return False
