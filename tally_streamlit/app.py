"""TallyFlow Extractor — Clean 3-Step Guided Streamlit Dashboard for TallyPrime."""

from __future__ import annotations

import copy
import json
import os
import re
import sys
import uuid
from pathlib import Path
from typing import Any

import pandas as pd
import streamlit as st
from dotenv import load_dotenv

_APP_DIR = str(Path(__file__).resolve().parent)
if _APP_DIR not in sys.path:
    sys.path.insert(0, _APP_DIR)

from core.ai_brain import (
    apply_learning_memory_to_voucher,
    get_gemini_api_key,
    get_gemini_api_keys,
    get_groq_api_key,
    get_groq_api_keys,
    get_last_ai_error,
    load_learning_memory,
    parse_invoice_pdf_with_gemini,
    parse_invoice_with_gemini_vision,
    parse_invoice_with_groq,
    parse_invoice_with_groq_vision,
)
from core.bill_parser import (
    CHARGE_CATEGORIES,
    CUSTOMER_GSTINS,
    KNOWN_VENDORS,
    SAMPLE_BILLS,
    adapt_voucher_to_company,
    calculate_voucher_financials,
    classify_charge,
    consolidate_charges,
    extract_invoice_from_raw_text,
    get_blank_voucher,
    get_charge_categories_for_company,
    get_company_ledger_profile,
)
from core.pdf_extractor import (
    extract_files_from_zip,
    extract_text_from_pdf_bytes,
    image_bytes_to_data_url,
    render_pdf_first_page_to_data_url,
)
from core.pdf_storage import (
    build_target_pdf_path,
    get_effective_pdf_save_dir,
    is_unc_network_path,
    sanitize_pdf_file_name,
    save_pdf_bytes,
)
from core.tally_client import (
    analyze_tally_response,
    fetch_live_tally_master_hints,
    get_default_tally_url,
    prepare_xml_downloads,
    resolve_open_tally_company,
    send_vouchers_to_tally,
    sync_deleted_tally_pdfs,
)
from core.tally_generator import (
    build_tally_voucher_object,
    format_date_to_yyyymmdd,
    generate_full_tally_json,
    generate_full_tally_xml,
    validate_tally_voucher,
)

st.set_page_config(
    page_title="TallyFlows — Invoices to TallyPrime Deployed",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Load .env
_HERE = Path(__file__).resolve().parent
for _env_candidate in (_HERE / ".env", _HERE.parent / "tally demo code" / ".env", _HERE.parent / ".env"):
    if _env_candidate.exists():
        load_dotenv(_env_candidate, override=False)
        break

_SECRETS_PATHS = (
    _HERE / ".streamlit" / "secrets.toml",
    Path.home() / ".streamlit" / "secrets.toml",
)
if any(p.exists() for p in _SECRETS_PATHS):
    try:
        for _k, _v in st.secrets.items():
            if isinstance(_v, str) and _k not in os.environ:
                os.environ[_k] = _v
    except Exception:
        pass

# Modern Indigo & Porcelain SaaS Theme
st.markdown(
    """
    <style>
    :root, .stApp {
        --text-color: #0f172a;
        --background-color: #dce8f5;
        --secondary-background-color: #eef4fb;
        --primary-color: #2563eb;
    }
    .stApp {
        background: #dce8f5;
        color: #0f172a;
    }
    header[data-testid="stHeader"] {
        background: #dce8f5 !important;
        color: #0f172a !important;
    }
    .block-container {
        padding-top: 1.5rem !important;
        padding-bottom: 3rem !important;
        max-width: 1040px;
    }

    /* Calm Deep-Navy Sidebar */
    section[data-testid="stSidebar"] {
        background: #1e3a5f !important;
        border-right: 1px solid #162c49;
    }
    section[data-testid="stSidebar"] h2 {
        font-size: 1.15rem !important;
        font-weight: 700 !important;
    }
    section[data-testid="stSidebar"] h3 {
        font-size: 0.95rem !important;
        font-weight: 700 !important;
    }
    section[data-testid="stSidebar"] h1,
    section[data-testid="stSidebar"] h2,
    section[data-testid="stSidebar"] h3,
    section[data-testid="stSidebar"] label,
    section[data-testid="stSidebar"] label p,
    section[data-testid="stSidebar"] p,
    section[data-testid="stSidebar"] span,
    section[data-testid="stSidebar"] small,
    section[data-testid="stSidebar"] summary,
    section[data-testid="stSidebar"] summary p,
    section[data-testid="stSidebar"] div[data-testid="stCaptionContainer"] p,
    section[data-testid="stSidebar"] svg {
        color: #ffffff !important;
    }
    section[data-testid="stSidebar"] div[data-baseweb="input"] > div,
    section[data-testid="stSidebar"] div[data-baseweb="select"] > div {
        background-color: #ffffff !important;
        color: #0f172a !important;
        border: 1px solid #c7d2fe !important;
        border-radius: 10px !important;
    }
    section[data-testid="stSidebar"] input,
    section[data-testid="stSidebar"] div[data-baseweb="input"] button,
    section[data-testid="stSidebar"] div[data-baseweb="input"] svg,
    section[data-testid="stSidebar"] div[data-baseweb="select"] span,
    section[data-testid="stSidebar"] div[data-baseweb="select"] div,
    section[data-testid="stSidebar"] div[data-baseweb="select"] svg {
        color: #0f172a !important;
    }
    section[data-testid="stSidebar"] .stButton > button,
    section[data-testid="stSidebar"] .stButton > button p,
    section[data-testid="stSidebar"] .stButton > button span {
        background-color: rgba(255, 255, 255, 0.96) !important;
        color: #1e3a5f !important;
        border: none !important;
        border-radius: 10px !important;
        padding: 0.55rem 1rem !important;
        white-space: nowrap !important;
        font-weight: 700 !important;
    }
    section[data-testid="stSidebar"] .stButton > button:hover {
        background-color: #fef3c7 !important;
        color: #92400e !important;
    }

    /* Main Workspace Typography & Inputs */
    section.main h1, section.main h2 {
        color: #0f172a !important;
        font-size: 1.3rem !important;
        font-weight: 800 !important;
        letter-spacing: -0.015em !important;
    }
    section.main h3 {
        color: #0f172a !important;
        font-size: 1.05rem !important;
        font-weight: 700 !important;
        margin-bottom: 0.55rem !important;
    }
    section.main h4 {
        color: #1e293b !important;
        font-size: 0.95rem !important;
        font-weight: 700 !important;
        margin-bottom: 0.45rem !important;
    }
    section.main label, section.main label p, section.main summary, section.main summary p {
        color: #1e293b !important;
        font-size: 0.84rem !important;
        font-weight: 600 !important;
        line-height: 1.35 !important;
    }
    section.main div[data-testid="stMarkdownContainer"] p,
    section.main div[data-testid="stMarkdownContainer"] li,
    section.main div[data-testid="stMarkdownContainer"] strong,
    section.main div[data-testid="stAlert"] p {
        color: #0f172a !important;
        font-size: 0.88rem !important;
        line-height: 1.45 !important;
    }
    section.main div[data-testid="stCaptionContainer"] p {
        color: #475569 !important;
        font-size: 0.8rem !important;
    }
    section.main div[data-baseweb="input"] > div,
    section.main div[data-baseweb="select"] > div,
    section.main div[data-testid="stFileUploaderDropzone"] {
        background-color: #ffffff !important;
        color: #0f172a !important;
        border: 1px solid #cbd5e1 !important;
        border-radius: 10px !important;
    }
    section.main div[data-baseweb="input"] > div:focus-within,
    section.main div[data-baseweb="select"] > div:focus-within {
        border-color: #4f46e5 !important;
        box-shadow: 0 0 0 2px rgba(79, 70, 229, 0.14) !important;
    }
    section.main input, section.main textarea,
    section.main div[data-baseweb="select"] span,
    section.main div[data-baseweb="select"] div,
    section.main div[data-baseweb="select"] svg,
    section.main div[data-testid="stNumberInput"] button,
    section.main div[data-testid="stNumberInput"] svg,
    section.main div[data-testid="stCheckbox"] span,
    section.main div[data-testid="stCheckbox"] p,
    section.main div[data-testid="stFileUploaderDropzone"] small,
    section.main div[data-testid="stFileUploaderDropzone"] span,
    section.main div[data-testid="stFileUploaderFile"] span,
    section.main div[data-testid="stFileUploaderFile"] small,
    section.main div[data-testid="stFileUploaderFileName"],
    section.main details summary span,
    section.main details summary svg {
        color: #0f172a !important;
        font-size: 0.9rem !important;
    }
    /* Dropdown Popover Menus (rendered in body portal) */
    div[data-baseweb="popover"],
    div[data-baseweb="popover"] ul,
    div[data-baseweb="popover"] li,
    div[data-baseweb="popover"] div,
    div[data-baseweb="popover"] span {
        background-color: #ffffff !important;
        color: #0f172a !important;
    }
    div[data-baseweb="popover"] li:hover {
        background-color: #eff6ff !important;
    }
    section.main details {
        background: #f8fafc !important;
        border: 1px solid #cbd5e1 !important;
        border-radius: 12px !important;
        padding: 0.25rem 0.5rem !important;
    }

    /* Top App Bar */
    .topbar {
        background: #ffffff;
        border: 1px solid #bfdbfe;
        border-radius: 16px;
        padding: 1.25rem 1.5rem;
        margin-bottom: 1.2rem;
        display: flex;
        align-items: center;
        justify-content: space-between;
        flex-wrap: wrap;
        gap: 1rem;
        box-shadow: 0 2px 10px rgba(30, 58, 95, 0.06);
    }
    .topbar-title {
        font-size: 1.3rem;
        font-weight: 800;
        color: #0f172a;
        margin: 0;
        letter-spacing: -0.02em;
    }
    .topbar-sub {
        font-size: 0.84rem;
        color: #334155;
        margin: 0.25rem 0 0 0;
    }
    .badge {
        display: inline-block;
        font-size: 0.75rem;
        font-weight: 600;
        padding: 0.35rem 0.85rem;
        border-radius: 999px;
        background: #f1f5f9;
        color: #334155;
        border: 1px solid #cbd5e1;
    }
    .badge-amber {
        background: #eef2ff;
        color: #3730a3;
        border-color: #c7d2fe;
    }
    .badge-green {
        background: #ecfdf5;
        color: #065f46;
        border-color: #a7f3d0;
    }

    /* Summary Strip */
    .summary-grid {
        display: grid;
        grid-template-columns: repeat(4, minmax(0, 1fr));
        gap: 0.9rem;
        margin-bottom: 1.25rem;
    }
    @media (max-width: 900px) {
        .summary-grid { grid-template-columns: repeat(2, minmax(0, 1fr)); }
    }
    @media (max-width: 540px) {
        .summary-grid { grid-template-columns: 1fr; }
    }
    section.main div[data-testid="stHorizontalBlock"] {
        align-items: flex-end !important;
    }
    .summary-card {
        background: #ffffff;
        border: 1px solid #e2e8f0;
        border-top: 3px solid var(--accent, #4f46e5);
        border-radius: 14px;
        padding: 1.05rem 1.25rem;
        box-shadow: 0 2px 10px rgba(15, 23, 42, 0.04);
    }
    .summary-label {
        font-size: 0.72rem;
        font-weight: 700;
        text-transform: uppercase;
        letter-spacing: 0.05em;
        color: #475569;
    }
    .summary-val {
        font-size: 1.25rem;
        font-weight: 800;
        color: #0f172a;
        margin: 0.2rem 0;
    }
    .summary-sub {
        font-size: 0.78rem;
        color: #334155;
        white-space: nowrap;
        overflow: hidden;
        text-overflow: ellipsis;
    }

    /* Clean Royal-Blue Segmented Step Bar */
    section.main div[role="radiogroup"] {
        display: flex !important;
        flex-wrap: wrap !important;
        gap: 0.6rem !important;
        background: #c7d9ee;
        padding: 0.4rem;
        border-radius: 12px;
        border: 1px solid #b0c8e4;
        margin-bottom: 1.25rem;
    }
    section.main div[role="radiogroup"] > label {
        flex: 1 1 180px;
        background: #ffffff;
        border: 1px solid #bfdbfe;
        border-radius: 9px !important;
        padding: 0.6rem 1rem !important;
        cursor: pointer;
        transition: all 0.15s ease;
        justify-content: center;
    }
    section.main div[role="radiogroup"] > label:hover {
        background: #eff6ff;
        border-color: #3b82f6;
    }
    section.main div[role="radiogroup"] > label[data-checked="true"],
    section.main div[role="radiogroup"] > label:has(input:checked) {
        background: #2563eb !important;
        border: 1px solid #1d4ed8 !important;
        box-shadow: 0 2px 8px rgba(37, 99, 235, 0.25);
    }
    section.main div[role="radiogroup"] > label[data-checked="true"] p,
    section.main div[role="radiogroup"] > label:has(input:checked) p {
        color: #ffffff !important;
    }
    section.main div[role="radiogroup"] > label > div:first-child {
        display: none !important;
    }
    section.main div[role="radiogroup"] label p {
        font-weight: 700 !important;
        font-size: 0.92rem !important;
        margin: 0 !important;
    }

    /* Cards & Buttons */
    section.main div[data-testid="stVerticalBlockBorderWrapper"] {
        background: #ffffff;
        border: 1px solid #e2e8f0 !important;
        border-radius: 16px !important;
        padding: 1.4rem 1.65rem !important;
        margin-bottom: 1.1rem !important;
        box-shadow: 0 4px 14px rgba(15, 23, 42, 0.04);
    }
    section.main .stButton > button,
    section.main .stDownloadButton > button {
        background-color: #ffffff !important;
        color: #0f172a !important;
        border: 1px solid #cbd5e1 !important;
        border-radius: 10px !important;
        padding: 0.55rem 1.15rem !important;
        min-height: 2.65rem !important;
        font-weight: 600 !important;
        white-space: nowrap !important;
    }
    section.main .stButton > button:hover,
    section.main .stDownloadButton > button:hover {
        background-color: #eef2ff !important;
        border-color: #6366f1 !important;
        color: #3730a3 !important;
    }
    section.main .stButton > button[kind="primary"] {
        background: #2563eb !important;
        color: #ffffff !important;
        border: none !important;
        font-weight: 700 !important;
        box-shadow: 0 2px 8px rgba(37, 99, 235, 0.22);
    }
    section.main .stButton > button[kind="primary"]:hover {
        background: #1d4ed8 !important;
        color: #ffffff !important;
    }
    div[data-testid="stCode"] pre {
        max-height: 420px;
        overflow-y: auto !important;
        border-radius: 10px;
        border: 1px solid #cbd5e1;
    }
    </style>
    """,
    unsafe_allow_html=True,
)


def _init_state() -> None:
    defaults: dict[str, Any] = {
        "company_name": "OMR SHIPPING INDIA PRIVATE LIMITED - 26-27",
        "vouchers_list": [],
        "tally_url": get_default_tally_url(),
        "pdf_save_dir": get_effective_pdf_save_dir(),
        "groq_api_key_override": "",
        "gemini_api_key_override": "",
        "pending_pdfs": {},
        "created_invoices_registry": {},
        "tally_response_text": "",
        "processed_file_sigs": set(),
        "live_hints_cache": {},
        "open_company_cache": {},
        "batch_selected_ids": set(),
        "prepared_xml_downloads": None,
        "activity_logs": [],
        "nav_step": "1. Upload Invoices",
    }
    for k, val in defaults.items():
        if k not in st.session_state:
            st.session_state[k] = val
    if "active_voucher" not in st.session_state:
        st.session_state.active_voucher = get_blank_voucher(st.session_state.company_name)


def _sync_active_to_batch() -> None:
    active = st.session_state.active_voucher
    if not active or not active.get("id"):
        return
    st.session_state.vouchers_list = [
        active if v.get("id") == active.get("id") else v
        for v in st.session_state.vouchers_list
    ]


def _select_or_add_bill(bill_data: dict[str, Any]) -> str:
    target_comp = st.session_state.company_name
    detected_type = bill_data.get("detectedCompanyType") or ""
    if detected_type:
        cache_key = f"{st.session_state.tally_url}|{detected_type}"
        if cache_key in st.session_state.open_company_cache:
            matched = st.session_state.open_company_cache[cache_key]
        else:
            fallback = (
                "SHREE PARVATHY SHIPPING -26-27"
                if detected_type == "SPS"
                else "OMR SHIPPING INDIA PRIVATE LIMITED - 26-27"
            )
            matched = resolve_open_tally_company(st.session_state.tally_url, fallback, detected_type)
            st.session_state.open_company_cache[cache_key] = matched
        if matched:
            target_comp = matched
            st.session_state.company_name = matched

    adapted = adapt_voucher_to_company(bill_data, target_comp) if target_comp != st.session_state.company_name else bill_data
    final_bill = {
        **adapted,
        "targetCompany": target_comp,
        "detectedCompanyType": detected_type or ("SPS" if re.search(r"SHREE\s*PARVATHY|SPS", target_comp, re.I) else "OMR"),
    }

    norm_inv = re.sub(r"[^A-Z0-9]", "", str(final_bill.get("invoiceNumber") or "").strip().upper())
    norm_src = str(final_bill.get("sourceFileName") or "").strip().lower()
    vlist: list[dict[str, Any]] = st.session_state.vouchers_list

    existing_by_id = next((v for v in vlist if v.get("id") == final_bill.get("id")), None)
    existing_dup = None
    if not existing_by_id:
        for v in vlist:
            same_comp = (v.get("detectedCompanyType") or "") == (final_bill.get("detectedCompanyType") or "") or v.get("targetCompany") == final_bill.get("targetCompany")
            if not same_comp:
                continue
            v_inv = re.sub(r"[^A-Z0-9]", "", str(v.get("invoiceNumber") or "").strip().upper())
            if norm_inv and re.search(r"\d", norm_inv) and v_inv == norm_inv:
                existing_dup = v
                break
            if norm_src and str(v.get("sourceFileName") or "").strip().lower() == norm_src:
                existing_dup = v
                break

    if existing_dup:
        st.session_state.active_voucher = existing_dup
        return f"Duplicate invoice \"{existing_dup.get('invoiceNumber') or existing_dup.get('sourceFileName')}\" skipped"

    st.session_state.active_voucher = final_bill
    if final_bill.get("id") and not existing_by_id:
        st.session_state.vouchers_list = [final_bill, *vlist]
        st.session_state.batch_selected_ids.add(final_bill["id"])
    return f"Invoice \"{final_bill.get('invoiceNumber') or 'New Document'}\" → {target_comp}"


def _is_regex_extraction_complete(raw_text: str, extracted: dict[str, Any]) -> bool:
    """Return True only when regex extraction already captured and reconciled every critical field."""
    if len(raw_text.strip()) < 50:
        return False
    if extracted.get("detectedCompanyType") not in ("OMR", "SPS"):
        return False
    party = str(extracted.get("partyLedgerName") or "").strip()
    gstin = str(extracted.get("gstin") or "").strip()
    if not party or not (gstin or any(v["gstin"].upper() == gstin.upper() for v in KNOWN_VENDORS if gstin)):
        return False
    inv_no = str(extracted.get("invoiceNumber") or "").strip()
    if not inv_no or not re.search(r"\d", inv_no):
        return False
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(extracted.get("date") or "")):
        return False
    charges = extracted.get("charges") or []
    ch_sum = sum(float(c.get("amount") or 0) for c in charges)
    total = float(extracted.get("totalAmount") or 0)
    if not charges or ch_sum <= 0 or total <= 0:
        return False
    gst = float(extracted.get("cgstAmount") or 0) + float(extracted.get("sgstAmount") or 0) + float(extracted.get("igstAmount") or 0)
    rnd = float(extracted.get("roundOff") or 0)
    return abs(ch_sum + gst + rnd - total) <= 2.0


def _extract_single_file_worker(
    file_name: str,
    file_bytes: bytes,
    company_name: str,
    pdf_save_dir: str,
    api_key: str,
    gemini_key: str,
    live_hints: dict[str, list[str]] | None,
    force_ai: bool = True,
) -> tuple[dict[str, Any], bool, str, bytes, str, str]:
    lower = file_name.lower()
    is_pdf = lower.endswith(".pdf")
    is_img = lower.endswith((".png", ".jpg", ".jpeg", ".webp"))
    raw_text = ""
    attached_pdf_name = ""
    attached_pdf_path = ""

    if is_pdf:
        raw_text = extract_text_from_pdf_bytes(file_bytes)
        attached_pdf_name = sanitize_pdf_file_name(file_name)
        attached_pdf_path = build_target_pdf_path(pdf_save_dir, file_name)
        if not attached_pdf_path:
            dry = save_pdf_bytes(file_name, file_bytes, target_dir="", dry_run=True)
            attached_pdf_name = dry["fileName"]
            attached_pdf_path = dry["fullPath"]
    elif lower.endswith((".txt", ".json")):
        raw_text = file_bytes.decode("utf-8", errors="replace")

    extracted = extract_invoice_from_raw_text(raw_text, company_name)
    need_ai = force_ai or not _is_regex_extraction_complete(raw_text, extracted)
    ai: dict[str, Any] | None = None

    if need_ai and (api_key or gemini_key) and (raw_text or is_pdf or is_img):
        base_company = extracted.get("targetCompany") or company_name
        default_cats = get_charge_categories_for_company(base_company)
        ai_ledgers = (
            list(dict.fromkeys([*default_cats, *live_hints["expenseNames"]]))[:50]
            if (live_hints and live_hints.get("expenseNames"))
            else default_cats
        )
        party_names_hint = live_hints.get("partyNames", []) if live_hints else []

        ai = (
            parse_invoice_with_groq(
                f"FILENAME: {file_name}\n\n{raw_text}",
                ai_ledgers,
                party_names_hint,
                api_key=api_key,
                gemini_api_key=gemini_key,
            )
            if len(raw_text.strip()) >= 50
            else None
        )
        ai_total = float(ai.get("totalAmount") or 0) if ai else 0.0
        ai_calc = (
            sum(float(c.get("amount") or 0) for c in (ai.get("charges") or []))
            + float(ai.get("cgstAmount") or 0)
            + float(ai.get("sgstAmount") or 0)
            + float(ai.get("igstAmount") or 0)
            + float(ai.get("roundOff") or 0)
        ) if ai else 0.0
        regex_total = float(extracted.get("totalAmount") or 0)
        ai_math_failed = bool(
            ai and (
                (ai_total > 0 and abs(ai_calc - ai_total) > 5)
                or (regex_total > 0 and ai_total > 0 and abs(ai_total - regex_total) > 5)
            )
        )

        ai_party_str = str((ai or {}).get("partyName") or "").strip()
        ai_party_tokens = [w for w in re.split(r"[^a-z0-9]+", ai_party_str.lower()) if len(w) > 3 and w not in {"private", "limited", "logistics", "services", "solutions", "shipping", "park", "india"}]
        raw_lower = raw_text.lower()
        ai_party_missing_in_text = bool(ai_party_tokens) and not any(t in raw_lower for t in ai_party_tokens)
        has_repl_or_supporting = bool(
            re.search(r"\b(?:north\s*star|ns/[ei]/|27aaicn6547n1zq|\brepl\b|rohman)", f"{file_name}\n{raw_text[:4000]}\n{ai_party_str}", re.I)
        )
        needs_visual_logo = is_pdf and (
            not ai
            or not ai_party_str
            or len(raw_text.strip()) < 50
            or ai_math_failed
            or ai_party_missing_in_text
            or not extracted.get("gstin")
            or has_repl_or_supporting
        )

        if (is_pdf or is_img) and (needs_visual_logo if is_pdf else (not ai or not ai_party_str or ai_math_failed)):
            vision_ai = None
            if is_pdf and has_repl_or_supporting:
                # Composite REPL/Rohman PDFs attach a North Star supporting bill on Page 2+:
                # read ONLY Page 1 visually so Page 2 never overrides Page 1's REPL header/invoice.
                page1_url = render_pdf_first_page_to_data_url(file_bytes, scale=2.0)
                if page1_url:
                    if gemini_key:
                        vision_ai = parse_invoice_with_gemini_vision(
                            page1_url, ai_ledgers, party_names_hint, api_key=gemini_key
                        )
                    if not vision_ai:
                        vision_ai = parse_invoice_with_groq_vision(
                            page1_url, ai_ledgers, party_names_hint, api_key=api_key, gemini_api_key=gemini_key
                        )
            if not vision_ai and is_pdf and gemini_key:
                vision_ai = parse_invoice_pdf_with_gemini(
                    file_bytes, ai_ledgers, party_names_hint, api_key=gemini_key
                )
            if not vision_ai:
                img_url = render_pdf_first_page_to_data_url(file_bytes, scale=2.0) if is_pdf else image_bytes_to_data_url(file_bytes, file_name)
                if img_url:
                    vision_ai = parse_invoice_with_groq_vision(
                        img_url, ai_ledgers, party_names_hint, api_key=api_key, gemini_api_key=gemini_key
                    )
            if vision_ai:
                ai = vision_ai

        if ai:
            ai_comp_type = ai.get("targetCompanyType")
            if ai_comp_type not in ("OMR", "SPS") and ai.get("billedToName"):
                bt = str(ai["billedToName"])
                if re.search(r"SHREE\s*PARV[AE]?THY|\bSPS\b", bt, re.I):
                    ai_comp_type = "SPS"
                elif re.search(r"\bOMR\b|OMR\s*SHIPPING", bt, re.I):
                    ai_comp_type = "OMR"
            if ai_comp_type in ("OMR", "SPS"):
                extracted["detectedCompanyType"] = ai_comp_type
                ai_comp = "SHREE PARVATHY SHIPPING -26-27" if ai_comp_type == "SPS" else "OMR SHIPPING INDIA PRIVATE LIMITED - 26-27"
                if extracted.get("targetCompany") != ai_comp:
                    extracted = adapt_voucher_to_company(extracted, ai_comp)
                extracted["targetCompany"] = ai_comp

            target_comp = extracted.get("targetCompany") or company_name
            is_sps_target = bool(re.search(r"SHREE\s*PARVATHY|SPS", target_comp, re.I))

            if ai.get("invoiceDate") and re.match(r"^\d{4}-\d{2}-\d{2}$", str(ai["invoiceDate"])):
                extracted["date"] = ai["invoiceDate"]
            if ai.get("invoiceNumber") and re.search(r"\d", str(ai["invoiceNumber"])):
                extracted["invoiceNumber"] = re.sub(r"^[:.\s-]+", "", str(ai["invoiceNumber"]).strip())
                extracted["narration"] = extracted["invoiceNumber"]

            clean_ai_gstin = str(ai.get("gstin") or "").strip().upper()
            if re.match(r"^[0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z]$", clean_ai_gstin) and clean_ai_gstin not in CUSTOMER_GSTINS:
                extracted["gstin"] = clean_ai_gstin
                for v in KNOWN_VENDORS:
                    if v["gstin"].upper() == clean_ai_gstin:
                        mapped_name = v["spsName"] if is_sps_target else v["omrName"]
                        extracted["partyName"] = mapped_name
                        extracted["partyLedgerName"] = mapped_name
                        break

            ai_party = str(ai.get("partyName") or "").strip()
            is_bad_ai_party = not ai_party or bool(re.search(r"SHREE\s*PARVATHY|OMR\s*SHIPPING|^\s*(?:OPP|NR\.?|NEAR|BEHIND)", ai_party, re.I))
            ai_has_known = bool(extracted.get("gstin") and any(v["gstin"].upper() == extracted["gstin"].upper() for v in KNOWN_VENDORS))
            if not is_bad_ai_party and (not ai_has_known or not extracted.get("partyLedgerName")):
                extracted["partyName"] = ai_party
                extracted["partyLedgerName"] = ai_party

            if ai.get("isSez") is True:
                extracted["isSez"] = True
            if ai.get("costCentreName") and re.match(r"^(?:SB|BE)\b", str(ai["costCentreName"]), re.I):
                extracted["costCentreName"] = ai["costCentreName"]
                extracted["costCategory"] = "Import" if re.match(r"^BE\b", str(ai["costCentreName"]), re.I) else "Export"
            if ai.get("voucherType") in ("Purchase - Import", "Purchase - Export"):
                extracted["voucherType"] = ai["voucherType"]
            ai_cgst = float(ai.get("cgstAmount") or 0)
            ai_sgst = float(ai.get("sgstAmount") or 0)
            ai_igst = float(ai.get("igstAmount") or 0)
            if (ai_cgst > 0 or ai_sgst > 0) and ai_igst == 0:
                extracted["gstType"] = "intrastate"
            elif extracted.get("gstin") and not extracted.get("isSez") and str(extracted["gstin"]).strip().startswith("24"):
                extracted["gstType"] = "intrastate"
            elif ai_igst > 0 and ai_cgst == 0 and ai_sgst == 0:
                extracted["gstType"] = "interstate"
            elif ai.get("gstType") in ("intrastate", "interstate"):
                extracted["gstType"] = ai["gstType"]
            elif extracted.get("gstin") and not extracted.get("isSez"):
                extracted["gstType"] = "intrastate" if str(extracted["gstin"]).strip().startswith("24") else "interstate"

            if isinstance(ai.get("charges"), list) and ai["charges"]:
                ai_sum = sum(float(c.get("amount") or 0) for c in ai["charges"])
                if ai_sum > 0:
                    target_cats = get_charge_categories_for_company(target_comp)
                    norm_allowed = {
                        re.sub(r"\s+", " ", x).strip().lower(): x
                        for x in [*target_cats, *ai_ledgers]
                        if x
                    }
                    is_empty_inv = bool(
                        re.search(r"\bTAX\s*INVOICE\s*[-–]?\s*EMPTY\b|\bEMPTY\s+TAX\s*INVOICE\b", raw_text, re.I)
                        or re.search(r"\b(?:EMPTY\s*CONTAINER(?:\s+LIFT|\s+HANDLING)?|MTY\s*(?:LIFT|CONTAINER)|LIFT\s*(?:ON|OFF)\s*CHARGES)\b", raw_text, re.I)
                    )
                    mapped_charges = []
                    for idx, c in enumerate(ai["charges"]):
                        desc = c.get("description") or c.get("ledgerName") or "Service Charges"
                        ai_ledger_raw = str(c.get("ledgerName") or "").strip()
                        ai_ledger_norm = re.sub(r"\s+", " ", ai_ledger_raw).strip().lower()
                        matched_ai_ledger = norm_allowed.get(ai_ledger_norm)

                        rule_ledger = classify_charge("EMPTY CONTAINER LIFT" if (is_empty_inv and re.match(r"^Container\s*Handling", desc, re.I)) else desc, target_comp)
                        is_strong_rule = bool(
                            re.search(r"\b(?:detention|ground\s*rent|storage|warehouse|lift\s*on|lift\s*off|lifton|liftoff|lolo|lo-lo|empty|mty|customs?\s*exam(?:ination)?|exp-custom)\b", desc, re.I)
                            or (is_empty_inv and re.match(r"^Container\s*Handling", desc, re.I))
                            or re.search(r"\b(?:IMPORT|EXPORT)\s*HANDLING\s*EXPENSES?", ai_ledger_raw, re.I)
                        )
                        is_manshi = bool(re.search(r"manshi\s*enterprise", str(extracted.get("partyName") or extracted.get("partyLedgerName") or ""), re.I))
                        is_lashing_item = bool(re.search(r"\b(?:lashing|chock(?:ing)?|choking|pine\s*wooden|wooden\s*beam|wooden\s*plank|dunnage|danage)\b", desc, re.I))
                        is_cfs_doc_item = bool(
                            re.search(r"\b(?:demurrage|documentation|doc\s*charges?|seal\s*cutting|gate\s*pass|eir|admin\s*charges?|customs?\s*exam(?:ination)?|exp-custom)\b", desc, re.I)
                            or re.search(r"ahmedabad\s*international\s*airport", str(extracted.get("partyName") or extracted.get("partyLedgerName") or ""), re.I)
                        )
                        if is_manshi:
                            ledger = classify_charge("LASHING AND CHOKING", target_comp)
                        elif is_lashing_item:
                            ledger = rule_ledger
                        elif is_cfs_doc_item:
                            ledger = rule_ledger
                        elif is_strong_rule and not matched_ai_ledger:
                            ledger = rule_ledger
                        elif is_empty_inv and re.match(r"^Container\s*Handling", desc, re.I):
                            ledger = rule_ledger
                        elif re.search(r"\b(?:customs?\s*exam(?:ination)?|exp-custom)\b", desc, re.I):
                            ledger = rule_ledger
                        elif re.search(r"\b(?:IMPORT|EXPORT)\s*HANDLING\s*EXPENSES?", ai_ledger_raw, re.I):
                            ledger = rule_ledger
                        else:
                            ledger = matched_ai_ledger or rule_ledger

                        mapped_charges.append({
                            "id": f"ai-ch-{idx + 1}",
                            "description": desc,
                            "category": ledger,
                            "ledgerName": ledger,
                            "amount": float(c.get("amount") or 0),
                        })
                    extracted["charges"] = consolidate_charges(mapped_charges)

            if float(ai.get("totalAmount") or 0) > 0:
                extracted["totalAmount"] = round(float(ai["totalAmount"]), 2)
            ai_round_off = float(ai.get("roundOff") or 0)
            if 0 < abs(ai_round_off) <= 5.0:
                extracted["roundOff"] = round(ai_round_off, 2)
            else:
                extracted["roundOff"] = 0.0
            inv_tot = float(ai.get("totalAmount") or extracted.get("totalAmount") or 0)
            if inv_tot > 0:
                pre_fin = calculate_voucher_financials(extracted)
                diff = round(inv_tot - float(pre_fin.get("totalAmount") or 0), 2)
                if 0 < abs(diff) <= 1.0:
                    extracted["roundOff"] = round(float(extracted.get("roundOff") or 0) + diff, 2)
            ai_round_off = float(ai.get("roundOff") or 0)
            if 0 < abs(ai_round_off) <= 5.0:
                extracted["roundOff"] = round(ai_round_off, 2)
            else:
                extracted["roundOff"] = 0.0
            inv_tot = float(ai.get("totalAmount") or extracted.get("totalAmount") or 0)
            if inv_tot > 0:
                pre_fin = calculate_voucher_financials(extracted)
                diff = round(inv_tot - float(pre_fin.get("totalAmount") or 0), 2)
                if 0 < abs(diff) <= 1.0:
                    extracted["roundOff"] = round(float(extracted.get("roundOff") or 0) + diff, 2)

    if force_ai and not ai:
        err_reason = get_last_ai_error() or ("Missing Groq/Gemini API keys" if not (api_key or gemini_key) else "AI returned no response")
        raise RuntimeError(f"AI-only extraction failed for {file_name}: {err_reason}")

    if not extracted.get("invoiceNumber"):
        base_no_ext = file_name.rsplit(".", 1)[0] if "." in file_name else file_name
        extracted["invoiceNumber"] = re.sub(r"[^A-Z0-9-]", "-", base_no_ext.upper())

    final_comp = extracted.get("targetCompany") or company_name
    extracted = apply_learning_memory_to_voucher(extracted)
    extracted = adapt_voucher_to_company(extracted, final_comp, preserve_existing_ledgers=True)
    bill_id = f"{extracted.get('id') or 'extracted'}-{uuid.uuid4().hex[:8]}"
    if need_ai and (api_key or gemini_key):
        if ai:
            extract_src = str(ai.get("_ai_provider") or "AI")
        else:
            err_reason = get_last_ai_error()
            extract_src = f"Regex ({err_reason})" if err_reason else "Regex"
    else:
        extract_src = "Regex"
    payload = {**extracted, "id": bill_id, "sourceFileName": file_name, "_extractSource": extract_src}
    if attached_pdf_path:
        payload["attachedPdfName"] = attached_pdf_name
        payload["attachedPdfPath"] = attached_pdf_path
    return payload, is_pdf, attached_pdf_name, file_bytes, file_name, bill_id


def _log_event(message: str) -> None:
    from datetime import datetime

    ts = datetime.now().strftime("%H:%M:%S")
    entry = message if message.startswith("[") and len(message) > 10 and message[3] == ":" else f"[{ts}] {message}"
    print(entry)
    logs = st.session_state.get("activity_logs")
    if not isinstance(logs, list):
        logs = []
    logs.append(entry)
    if len(logs) > 300:
        logs = logs[-300:]
    st.session_state.activity_logs = logs


def _commit_extracted_result(res: tuple[dict[str, Any], bool, str, bytes, str, str]) -> str:
    payload, is_pdf, attached_pdf_name, file_bytes, file_name, bill_id = res
    if is_pdf:
        st.session_state.pending_pdfs[bill_id] = (attached_pdf_name, file_bytes)
        st.session_state.pending_pdfs[file_name] = (attached_pdf_name, file_bytes)
        if attached_pdf_name and attached_pdf_name != file_name:
            st.session_state.pending_pdfs[attached_pdf_name] = (attached_pdf_name, file_bytes)
    msg = _select_or_add_bill(payload)
    src_tag = payload.pop("_extractSource", "Regex")
    _log_event(f"[Extract:{src_tag}] {file_name} -> {payload.get('invoiceNumber') or 'N/A'} | {payload.get('partyLedgerName') or payload.get('partyName') or 'Unknown'} | ₹{float(payload.get('totalAmount') or 0):,.2f}")
    return msg


def _process_single_file(file_name: str, file_bytes: bytes) -> str:
    company_name = st.session_state.company_name
    hint_key = f"{st.session_state.tally_url}|{company_name}"
    if hint_key not in st.session_state.live_hints_cache:
        st.session_state.live_hints_cache[hint_key] = fetch_live_tally_master_hints(st.session_state.tally_url, company_name)
    res = _extract_single_file_worker(
        file_name=file_name,
        file_bytes=file_bytes,
        company_name=company_name,
        pdf_save_dir=st.session_state.pdf_save_dir,
        api_key=",".join(get_groq_api_keys(st.session_state.groq_api_key_override)),
        gemini_key=",".join(get_gemini_api_keys(st.session_state.gemini_api_key_override)),
        live_hints=st.session_state.live_hints_cache[hint_key],
    )
    return _commit_extracted_result(res)


def _run_batch_extraction(raw_items: list[tuple[str, bytes]], progress_bar: Any) -> list[str]:
    from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait

    work_items: list[tuple[str, bytes]] = []
    errors: list[str] = []
    for fname, fbytes in raw_items:
        if fname.lower().endswith(".zip"):
            try:
                work_items.extend(extract_files_from_zip(fbytes))
            except Exception as exc:
                errors.append(f"{fname}: {exc}")
        else:
            work_items.append((fname, fbytes))

    if not work_items:
        return errors

    company_name = st.session_state.company_name
    hint_key = f"{st.session_state.tally_url}|{company_name}"
    if hint_key not in st.session_state.live_hints_cache:
        st.session_state.live_hints_cache[hint_key] = fetch_live_tally_master_hints(st.session_state.tally_url, company_name)
    live_hints = st.session_state.live_hints_cache[hint_key]
    pdf_save_dir = st.session_state.pdf_save_dir
    api_key = ",".join(get_groq_api_keys(st.session_state.groq_api_key_override))
    gemini_key = ",".join(get_gemini_api_keys(st.session_state.gemini_api_key_override))
    force_ai = not bool(st.session_state.get("fast_regex_skip_ai", False))

    total = len(work_items)
    if total == 1:
        fname, fbytes = work_items[0]
        progress_bar.progress(0.2, text=f"Extracting 1/1: {fname}...")
        try:
            res = _extract_single_file_worker(fname, fbytes, company_name, pdf_save_dir, api_key, gemini_key, live_hints, force_ai=force_ai)
            _commit_extracted_result(res)
        except Exception as exc:
            errors.append(f"{fname}: {exc}")
        progress_bar.progress(1.0, text=f"Processed 1/1: {fname}")
        return errors

    progress_bar.progress(0.1, text=f"Extracting {total} invoices in parallel...")
    done_cnt = 0
    worker_count = min(2 if force_ai else 6, total)
    pool = ThreadPoolExecutor(max_workers=worker_count)
    future_map = {
        pool.submit(_extract_single_file_worker, fname, fbytes, company_name, pdf_save_dir, api_key, gemini_key, live_hints, force_ai): fname
        for fname, fbytes in work_items
    }
    pending = set(future_map.keys())
    try:
        while pending:
            done_set, pending = wait(pending, timeout=120, return_when=FIRST_COMPLETED)
            if not done_set:
                for stalled_fut in list(pending):
                    stalled_name = future_map[stalled_fut]
                    stalled_fut.cancel()
                    done_cnt += 1
                    msg = f"{stalled_name}: timed out after 90s waiting for AI/PDF worker"
                    errors.append(msg)
                    _log_event(f"[Extract:Timeout] {msg}")
                    progress_bar.progress(done_cnt / total, text=f"Timed out {done_cnt}/{total}: {stalled_name}")
                break
            for fut in done_set:
                fname = future_map[fut]
                done_cnt += 1
                try:
                    res = fut.result()
                    _commit_extracted_result(res)
                except Exception as exc:
                    err_msg = f"{fname}: {exc}"
                    errors.append(err_msg)
                    _log_event(f"[Extract:Error] {err_msg}")
                progress_bar.progress(done_cnt / total, text=f"Processed {done_cnt}/{total}: {fname}")
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    return errors


def _render_sidebar() -> None:
    with st.sidebar:
        st.markdown("## TallyFlow")
        st.caption("Invoice Extractorss & TallyPrime Sync")
        st.divider()

        st.markdown("### Company")
        presets = [
            "OMR SHIPPING INDIA PRIVATE LIMITED - 26-27",
            "SHREE PARVATHY SHIPPING -26-27",
            "Demo Entry",
            "Custom / Active in Tally",
        ]
        current_comp = st.session_state.company_name
        default_idx = presets.index(current_comp) if current_comp in presets else 3
        choice = st.selectbox("Company Profile", presets, index=default_idx)
        new_comp = st.text_input("Custom Company (blank = active)", value=current_comp if current_comp not in presets[:3] else "") if choice == "Custom / Active in Tally" else choice

        if new_comp != st.session_state.company_name:
            st.session_state.company_name = new_comp
            st.session_state.active_voucher = adapt_voucher_to_company(st.session_state.active_voucher, new_comp)
            st.session_state.vouchers_list = [adapt_voucher_to_company(v, new_comp) for v in st.session_state.vouchers_list]

        if st.button("+ New Blank Voucher", use_container_width=True):
            st.session_state.active_voucher = get_blank_voucher(st.session_state.company_name)
            st.session_state.pending_nav_step = "2. Review & Edit"
            st.rerun()

        if st.button("Clear Uploaded Batch", use_container_width=True):
            st.session_state.vouchers_list = []
            st.session_state.active_voucher = get_blank_voucher(st.session_state.company_name)
            st.session_state.processed_file_sigs = set()
            st.session_state.batch_selected_ids = set()
            st.session_state.pending_nav_step = "1. Upload Invoices"
            st.rerun()

        st.divider()
        st.markdown("### Tally & PDF Settings")
        st.session_state.tally_url = st.text_input("Tally Gateway URL", value=st.session_state.tally_url)
        bridge_url_val = st.text_input(
            "Tally Bridge URL (for Streamlit Cloud)",
            value=os.getenv("TALLY_BRIDGE_URL") or os.getenv("VITE_TALLY_BRIDGE_URL") or "",
            placeholder="https://xxxx.trycloudflare.com",
            help="Leave blank when running locally on Windows. When hosted on Streamlit Cloud, paste your office Cloudflare Tunnel URL pointing to tally_bridge/bridge_server.py.",
        ).strip()
        if bridge_url_val != (os.getenv("TALLY_BRIDGE_URL") or ""):
            os.environ["TALLY_BRIDGE_URL"] = bridge_url_val
        bridge_tok_val = st.text_input(
            "Tally Bridge Token (optional)",
            value=os.getenv("TALLY_BRIDGE_TOKEN") or "",
            type="password",
        ).strip()
        if bridge_tok_val != (os.getenv("TALLY_BRIDGE_TOKEN") or ""):
            os.environ["TALLY_BRIDGE_TOKEN"] = bridge_tok_val
        pdf_dir = st.text_input(
            "PDF Archive Folder (press Enter to apply)",
            value=st.session_state.pdf_save_dir,
            key="pdf_save_dir_input",
        )
        if pdf_dir != st.session_state.pdf_save_dir:
            st.session_state.pdf_save_dir = pdf_dir
            for v in [st.session_state.active_voucher, *st.session_state.vouchers_list]:
                if v and (v.get("attachedPdfName") or v.get("sourceFileName", "").lower().endswith(".pdf")):
                    pname = v.get("attachedPdfName") or v.get("sourceFileName", "")
                    v["attachedPdfName"] = sanitize_pdf_file_name(pname)
                    v["attachedPdfPath"] = build_target_pdf_path(pdf_dir, pname)
            _log_event(f"[PDFSave] Folder updated -> {pdf_dir or '(default)'}")

        if st.session_state.pdf_save_dir.strip():
            path_kind = "UNC Network Share" if is_unc_network_path(st.session_state.pdf_save_dir) else "Local Folder"
            st.caption(f"{path_kind}: `{st.session_state.pdf_save_dir}`")

        if st.button("Sync Deleted Tally PDFs", use_container_width=True):
            comp_to_sync = resolve_open_tally_company(
                st.session_state.tally_url,
                st.session_state.company_name or "OMR SHIPPING INDIA PRIVATE LIMITED - 26-27",
            )
            deleted = sync_deleted_tally_pdfs(
                st.session_state.tally_url,
                comp_to_sync,
                created_invoices_registry=st.session_state.created_invoices_registry,
            )
            st.toast(f"Deleted {len(deleted)} orphaned PDF(s)" if deleted else "All PDFs match existing Tally vouchers")

        with st.expander("AI & Memory"):
            st.session_state.groq_api_key_override = st.text_input(
                "Groq API Key (Primary)",
                value=st.session_state.groq_api_key_override,
                type="password",
            )
            st.session_state.gemini_api_key_override = st.text_input(
                "Gemini API Key (Fallback)",
                value=st.session_state.gemini_api_key_override,
                type="password",
            )
            mem = load_learning_memory()
            st.caption(f"Learned: {len(mem.get('partyByGstin', {}))} GSTINs · {len(mem.get('chargeLedgerMap', {}))} Charges")
            st.session_state.fast_regex_skip_ai = st.checkbox(
                "Skip AI when regex matches 100% (faster)",
                value=bool(st.session_state.get("fast_regex_skip_ai", False)),
                help="Off by default: always uses AI prompt to extract charges and select ledgers when an API key is configured.",
            )

        with st.expander("Import Guide", expanded=False):
            st.markdown(
                "**1. Enable TallyPrime HTTP Server**\n"
                "- Press **F1 (Help)** → **Settings** → **Connectivity** → **Client/Server configuration**\n"
                "- Set **TallyPrime acts as**: `Both` (or `Server`)\n"
                "- Set **Port**: `9000` and restart TallyPrime\n\n"
                "**2. Company & Ledgers**\n"
                "- Keep the exact matching Company open in TallyPrime\n"
                "- Expense ledgers should have **Inventory Values Affected: No**\n"
                "- TDS uses standard Dr/Cr Purchase convention\n\n"
                "**3. Dates (Edu vs Gold)**\n"
                "- Licensed TallyPrime Gold imports exact invoice dates\n"
                "- Educational Mode accepts **1st**, **2nd**, and **31st** of a month (enable **Tally Edu Mode** in Step 2)\n\n"
                "**4. Voucher Numbering & PDFs**\n"
                "- Set Purchase Voucher Type numbering to **Manual** if you want `Purchase No.` to show the Invoice No.\n"
                "- Use a UNC network path (e.g. `\\\\SERVER\\Share`) so Tally View opens PDFs across laptops"
            )


def _render_summary_strip(v: dict[str, Any]) -> None:
    taxable = float(v.get("taxableAmount") or 0)
    total_gst = float(v.get("cgstAmount") or 0) + float(v.get("sgstAmount") or 0) + float(v.get("igstAmount") or 0)
    grand_total = float(v.get("totalAmount") or 0)
    tds = float(v.get("tdsAmount") or 0) if v.get("hasTds") else 0.0
    net_payable = grand_total - tds

    has_party = bool(v.get("partyName"))
    charges = v.get("charges") or []
    has_charges = all(c.get("ledgerName") and float(c.get("amount") or 0) > 0 for c in charges) if charges else bool(v.get("purchaseLedger"))
    has_amount = grand_total > 0
    has_date = bool(v.get("date"))
    filled = sum([has_party, has_charges, has_amount, has_date])

    val_1 = f"₹{(net_payable if v.get('hasTds') else grand_total):,.2f}" if grand_total > 0 else "—"
    sub_1 = f"Gross ₹{grand_total:,.2f} · TDS -₹{tds:,.2f}" if v.get("hasTds") else "Total Invoice Value"
    val_2 = f"₹{taxable:,.2f}" if taxable > 0 else "—"
    val_3 = f"₹{total_gst:,.2f}" if total_gst > 0 else "—"
    ready_txt = "Ready" if filled == 4 else f"{filled}/4 Ready"
    ready_color = "#10b981" if filled == 4 else "#f59e0b"

    st.markdown(
        f"""
        <div class="summary-grid">
            <div class="summary-card" style="--accent:#f59e0b;">
                <div class="summary-label">{'Net Payable' if v.get('hasTds') else 'Invoice Total'}</div>
                <div class="summary-val">{val_1}</div>
                <div class="summary-sub">{sub_1}</div>
            </div>
            <div class="summary-card" style="--accent:#3b82f6;">
                <div class="summary-label">Taxable Value</div>
                <div class="summary-val">{val_2}</div>
                <div class="summary-sub">{len(charges)} Charge Item(s)</div>
            </div>
            <div class="summary-card" style="--accent:#8b5cf6;">
                <div class="summary-label">Total GST (ITC)</div>
                <div class="summary-val">{val_3}</div>
                <div class="summary-sub">{'IGST' if v.get('gstType') == 'interstate' else 'CGST + SGST'}</div>
            </div>
            <div class="summary-card" style="--accent:{ready_color};">
                <div class="summary-label">Status</div>
                <div class="summary-val" style="color:{ready_color};">{ready_txt}</div>
                <div class="summary-sub">{v.get('invoiceNumber') or 'No invoice selected'}</div>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )


def _render_step_upload() -> None:
    with st.container(border=True):
        st.subheader("Step 1: Upload Invoice Documents")
        st.caption("Upload one or more PDFs, ZIP archives (even 50–80+ invoices at once), or images.")
        uploaded_files = st.file_uploader(
            "Select or drag & drop invoice files",
            type=["pdf", "zip", "png", "jpg", "jpeg", "webp", "txt"],
            accept_multiple_files=True,
            key="invoice_uploader",
        )
        if uploaded_files:
            new_files = [(uf, f"{uf.name}:{uf.size}") for uf in uploaded_files if f"{uf.name}:{uf.size}" not in st.session_state.processed_file_sigs]
            if new_files:
                progress = st.progress(0.05, text=f"Starting extraction for {len(new_files)} file(s)...")
                raw_items = [(uf.name, uf.read()) for uf, _ in new_files]
                errors = _run_batch_extraction(raw_items, progress)
                for _, sig in new_files:
                    st.session_state.processed_file_sigs.add(sig)
                st.session_state["last_upload_errors"] = errors
                if errors:
                    st.warning(f"{len(errors)} file(s) had issues:\n" + "\n".join(f"• {e}" for e in errors[:10]))
                if st.session_state.vouchers_list:
                    st.toast(f"Loaded {len(new_files)} file(s)")
                    st.session_state.pending_nav_step = "2. Review & Edit"
                    st.rerun()
            else:
                st.progress(1.0, text=f"Extracted {len(uploaded_files)} file(s) — ready in Review & Edit.")

    with st.expander("Paste Raw Invoice Text (Optional)", expanded=False):
        pasted_text = st.text_area(
            "Paste text copied from an email or PDF invoice",
            height=140,
            placeholder="Paste raw invoice text here...",
            key="raw_invoice_text_input",
        )
        if st.button("Extract Pasted Text", use_container_width=True):
            if not pasted_text.strip():
                st.warning("Please paste invoice text first.")
            else:
                bill_data = extract_invoice_from_raw_text(pasted_text, company_name=st.session_state.company_name)
                bill_data = apply_learning_memory_to_voucher(bill_data)
                _select_or_add_bill(bill_data)
                st.toast("Extracted pasted invoice text")
                st.session_state.pending_nav_step = "2. Review & Edit"
                st.rerun()

    with st.expander("Import from Folder Path (Optional)", expanded=False):
        folder_path = st.text_input(
            "Local or Network Folder Path containing PDFs / Images / ZIPs",
            placeholder="e.g. D:\\Invoices\\December",
            key="folder_scan_path",
        )
        if st.button("Scan & Extract Folder", use_container_width=True):
            fpath = Path(folder_path.strip()) if folder_path.strip() else None
            if not fpath or not fpath.is_dir():
                st.warning("Please enter a valid existing folder path.")
            else:
                exts = {".pdf", ".zip", ".png", ".jpg", ".jpeg", ".webp", ".txt"}
                found_files = [p for p in sorted(fpath.iterdir()) if p.is_file() and p.suffix.lower() in exts]
                if not found_files:
                    st.warning("No invoice files (.pdf, .zip, .png, .jpg, .webp, .txt) found in that folder.")
                else:
                    prog = st.progress(0.05, text=f"Scanning {len(found_files)} file(s) from folder...")
                    raw_items = [(fp.name, fp.read_bytes()) for fp in found_files]
                    f_errors = _run_batch_extraction(raw_items, prog)
                    st.session_state["last_upload_errors"] = f_errors
                    if st.session_state.vouchers_list:
                        st.toast(f"Loaded {len(found_files)} file(s) from folder")
                        st.session_state.pending_nav_step = "2. Review & Edit"
                        st.rerun()

    with st.expander("Load Sample Bill (Optional)", expanded=False):
        if SAMPLE_BILLS:
            sample_idx = st.selectbox(
                "Choose a sample invoice",
                range(len(SAMPLE_BILLS)),
                format_func=lambda i: f"{SAMPLE_BILLS[i].get('invoiceNumber')} — {SAMPLE_BILLS[i].get('partyName')}",
                key="sample_bill_idx",
            )
            if st.button("Load Selected Sample Bill", use_container_width=True):
                sb = copy.deepcopy(SAMPLE_BILLS[sample_idx])
                sb["id"] = f"sample-{uuid.uuid4().hex[:8]}"
                sb = adapt_voucher_to_company(sb, st.session_state.company_name)
                _select_or_add_bill(sb)
                st.toast("Loaded sample bill")
                st.session_state.pending_nav_step = "2. Review & Edit"
                st.rerun()

    vouchers = st.session_state.vouchers_list
    if vouchers:
        with st.container(border=True):
            st.markdown(f"**{len(vouchers)} invoice(s) loaded in this session.**")
            if st.button("Next: Review & Edit Voucher →", type="primary"):
                st.session_state.pending_nav_step = "2. Review & Edit"
                st.rerun()


def _render_step_review() -> None:
    upload_errs = st.session_state.pop("last_upload_errors", None)
    if upload_errs:
        st.error("Some uploaded file(s) had extraction errors:\n" + "\n".join(f"• {e}" for e in upload_errs[:10]))
    with st.expander("Import from Folder Path (Optional)", expanded=False):
        folder_path = st.text_input(
            "Local or Network Folder Path containing PDFs / Images / ZIPs",
            placeholder="e.g. D:\\Invoices\\December",
            key="folder_scan_path",
        )
        if st.button("Scan & Extract Folder", use_container_width=True):
            fpath = Path(folder_path.strip()) if folder_path.strip() else None
            if not fpath or not fpath.is_dir():
                st.warning("Please enter a valid existing folder path.")
            else:
                exts = {".pdf", ".zip", ".png", ".jpg", ".jpeg", ".webp", ".txt"}
                found_files = [p for p in sorted(fpath.iterdir()) if p.is_file() and p.suffix.lower() in exts]
                if not found_files:
                    st.warning("No invoice files (.pdf, .zip, .png, .jpg, .webp, .txt) found in that folder.")
                else:
                    prog = st.progress(0.05, text=f"Scanning {len(found_files)} file(s) from folder...")
                    raw_items = [(fp.name, fp.read_bytes()) for fp in found_files]
                    f_errors = _run_batch_extraction(raw_items, prog)
                    st.session_state["last_upload_errors"] = f_errors
                    if st.session_state.vouchers_list:
                        st.toast(f"Loaded {len(found_files)} file(s) from folder")
                        st.session_state.pending_nav_step = "2. Review & Edit"
                        st.rerun()

    with st.expander("Load Sample Bill (Optional)", expanded=False):
        if SAMPLE_BILLS:
            sample_idx = st.selectbox(
                "Choose a sample invoice",
                range(len(SAMPLE_BILLS)),
                format_func=lambda i: f"{SAMPLE_BILLS[i].get('invoiceNumber')} — {SAMPLE_BILLS[i].get('partyName')}",
                key="sample_bill_idx",
            )
            if st.button("Load Selected Sample Bill", use_container_width=True):
                sb = copy.deepcopy(SAMPLE_BILLS[sample_idx])
                sb["id"] = f"sample-{uuid.uuid4().hex[:8]}"
                sb = adapt_voucher_to_company(sb, st.session_state.company_name)
                _select_or_add_bill(sb)
                st.toast("Loaded sample bill")
                st.session_state.pending_nav_step = "2. Review & Edit"
                st.rerun()

    vouchers = st.session_state.vouchers_list
    if not vouchers:
        st.info("No invoice extracted yet. Upload a PDF, ZIP, or image in Step 1 (or paste raw text) to extract fields, or enter details manually below.")
    if vouchers:
        with st.container(border=True):
            labels = [f"{v.get('invoiceNumber') or 'Unnamed'} — {v.get('partyName') or 'Unknown'} (₹{float(v.get('totalAmount') or 0):,.2f})" for v in vouchers]
            curr_id = st.session_state.active_voucher.get("id")
            curr_idx = next((i for i, item in enumerate(vouchers) if item.get("id") == curr_id), 0)
            nav_prev, nav_sel, nav_next = st.columns([1, 4, 1], gap="medium")
            with nav_prev:
                if st.button("← Prev", disabled=curr_idx <= 0, use_container_width=True):
                    st.session_state.active_voucher = vouchers[curr_idx - 1]
                    st.rerun()
            with nav_sel:
                sel_idx = st.selectbox(f"Switch Active Invoice ({curr_idx + 1} of {len(vouchers)})", range(len(vouchers)), index=curr_idx, format_func=lambda i: labels[i])
                if vouchers[sel_idx].get("id") != curr_id:
                    st.session_state.active_voucher = vouchers[sel_idx]
                    st.rerun()
            with nav_next:
                if st.button("Next →", disabled=curr_idx >= len(vouchers) - 1, use_container_width=True):
                    st.session_state.active_voucher = vouchers[curr_idx + 1]
                    st.rerun()

    v = dict(st.session_state.active_voucher)
    comp = st.session_state.company_name
    profile = get_company_ledger_profile(comp)
    charge_cats = get_charge_categories_for_company(comp)

    with st.container(border=True):
        st.subheader("Step 2: Review & Edit Voucher")

        c1, c2 = st.columns(2, gap="large")
        with c1:
            v["partyName"] = st.text_input("Party / Supplier Ledger *", value=str(v.get("partyName") or ""))
            v["partyLedgerName"] = v["partyName"]
            v["invoiceNumber"] = st.text_input("Invoice / Bill Number *", value=str(v.get("invoiceNumber") or ""))
            vch_types = ["Purchase - Export", "Purchase - Import", "Purchase"]
            curr_vt = v.get("voucherType") or "Purchase - Export"
            if curr_vt not in vch_types:
                vch_types.append(curr_vt)
            v["voucherType"] = st.selectbox("Voucher Type", vch_types, index=vch_types.index(curr_vt))
        with c2:
            v["gstin"] = st.text_input("Supplier GSTIN", value=str(v.get("gstin") or "")).upper()
            v["date"] = st.text_input("Invoice Date (YYYY-MM-DD) *", value=str(v.get("date") or ""))
            v["billType"] = st.selectbox("Bill Allocation Type", ["New Ref", "Agst Ref", "Advance", "On Account"], index=["New Ref", "Agst Ref", "Advance", "On Account"].index(v.get("billType") or "New Ref"))

        v["narration"] = st.text_input("Narration", value=str(v.get("narration") or v.get("invoiceNumber") or ""))

        o1, o2 = st.columns(2, gap="large")
        with o1:
            v["isSez"] = st.checkbox("SEZ Supplier", value=bool(v.get("isSez")))
        with o2:
            v["isEducationalMode"] = st.checkbox("Tally Edu Mode (01st date)", value=bool(v.get("isEducationalMode")))

    with st.container(border=True):
        st.markdown("#### Charges & Tax")
        charges = [dict(c) for c in (v.get("charges") or [])]
        if not charges:
            charges = [{"id": "ch-1", "description": profile.default_category, "category": profile.default_category, "ledgerName": profile.default_category, "amount": 0.0}]

        updated_charges = []
        for idx, ch in enumerate(charges):
            ch_a, ch_b = st.columns(2, gap="large")
            with ch_a:
                desc_val = st.text_input(f"Item #{idx + 1} Description", value=str(ch.get("description") or ""), key=f"ch_desc_{idx}_{v.get('id')}")
            with ch_b:
                curr_l = str(ch.get("ledgerName") or ch.get("category") or profile.default_category)
                opts = list(dict.fromkeys([*charge_cats, *CHARGE_CATEGORIES, curr_l, "Custom..."]))
                sel_l = st.selectbox("Expense Ledger", opts, index=opts.index(curr_l), key=f"ch_ledg_{idx}_{v.get('id')}")
                if sel_l == "Custom...":
                    sel_l = st.text_input("Custom Ledger", value=curr_l, key=f"ch_cust_{idx}_{v.get('id')}")

            ch_c, ch_d = st.columns([2, 1], gap="large")
            with ch_c:
                amt_val = st.number_input("Taxable Amount (₹)", min_value=0.0, value=float(ch.get("amount") or 0.0), step=100.0, key=f"ch_amt_{idx}_{v.get('id')}")
            with ch_d:
                if st.button("Remove", key=f"ch_del_{idx}_{v.get('id')}", use_container_width=True):
                    charges.pop(idx)
                    v["charges"] = charges
                    st.session_state.active_voucher = calculate_voucher_financials(v)
                    _sync_active_to_batch()
                    st.rerun()

            updated_charges.append({**ch, "description": desc_val, "category": sel_l, "ledgerName": sel_l, "amount": amt_val})

        btn_a, btn_b = st.columns(2, gap="large")
        with btn_a:
            if st.button("+ Add Charge Line", use_container_width=True):
                charges.append({"id": f"ch-{uuid.uuid4().hex[:8]}", "description": "", "category": profile.default_category, "ledgerName": profile.default_category, "amount": 0.0})
                v["charges"] = charges
                st.session_state.active_voucher = calculate_voucher_financials(v)
                _sync_active_to_batch()
                st.rerun()
        with btn_b:
            if st.button("Consolidate Ledgers", use_container_width=True):
                v["charges"] = consolidate_charges(charges)
                st.session_state.active_voucher = calculate_voucher_financials(v)
                _sync_active_to_batch()
                st.rerun()

        v["charges"] = updated_charges
        if updated_charges:
            v["purchaseLedger"] = updated_charges[0]["ledgerName"]

        st.divider()
        g1, g2 = st.columns(2, gap="large")
        with g1:
            v["gstType"] = st.selectbox(
                "GST Type",
                ["interstate", "intrastate"],
                index=0 if v.get("gstType") == "interstate" else 1,
                key=f"gst_type_{v.get('id', 'active')}",
            )
        with g2:
            v["gstRate"] = st.number_input("GST Rate (%)", min_value=0.0, max_value=28.0, value=float(v.get("gstRate") or 18.0), step=1.0)

        v = calculate_voucher_financials(v)
        manual_tax_override = bool(v.get("manualTaxOverride"))
        if v["gstType"] == "interstate":
            t1, t2 = st.columns(2, gap="large")
            with t1:
                v["igstLedger"] = st.text_input("IGST Ledger", value=str(v.get("igstLedger") or profile.igst_ledger))
            with t2:
                new_igst = st.number_input("IGST Amount (₹)", min_value=0.0, value=float(v.get("igstAmount") or 0.0), step=1.0, format="%.2f")
                if abs(new_igst - float(v.get("igstAmount") or 0.0)) > 0.005:
                    v["igstAmount"] = round(new_igst, 2)
                    v["totalAmount"] = round(float(v.get("taxableAmount") or 0.0) + new_igst + float(v.get("roundOff") or 0.0), 2)
                    manual_tax_override = True
        else:
            t1, t2 = st.columns(2, gap="large")
            with t1:
                v["cgstLedger"] = st.text_input("CGST Ledger", value=str(v.get("cgstLedger") or profile.cgst_ledger))
            with t2:
                new_cgst = st.number_input("CGST Amount (₹)", min_value=0.0, value=float(v.get("cgstAmount") or 0.0), step=1.0, format="%.2f")
            s1, s2 = st.columns(2, gap="large")
            with s1:
                v["sgstLedger"] = st.text_input("SGST Ledger", value=str(v.get("sgstLedger") or profile.sgst_ledger))
            with s2:
                new_sgst = st.number_input("SGST Amount (₹)", min_value=0.0, value=float(v.get("sgstAmount") or 0.0), step=1.0, format="%.2f")
            if abs(new_cgst - float(v.get("cgstAmount") or 0.0)) > 0.005 or abs(new_sgst - float(v.get("sgstAmount") or 0.0)) > 0.005:
                v["cgstAmount"] = round(new_cgst, 2)
                v["sgstAmount"] = round(new_sgst, 2)
                v["totalAmount"] = round(float(v.get("taxableAmount") or 0.0) + new_cgst + new_sgst + float(v.get("roundOff") or 0.0), 2)
                manual_tax_override = True
        v["manualTaxOverride"] = manual_tax_override

        ro1, ro2 = st.columns(2, gap="large")
        with ro1:
            v["roundOff"] = st.number_input("Round Off (₹)", value=float(v.get("roundOff") or 0.0), step=0.01, format="%.2f")
        with ro2:
            v["roundOffLedger"] = st.text_input("Round Off Ledger", value=str(v.get("roundOffLedger") or profile.round_off_ledger))

        if st.button("Force Recalculate GST & TDS", use_container_width=True):
            v["manualTaxOverride"] = False
            v = calculate_voucher_financials(v)
            st.session_state.active_voucher = v
            _sync_active_to_batch()
            st.rerun()

    with st.expander(f"Cost Centre ({v.get('costCategory') or profile.export_category} / {v.get('costCentreName') or '0'}) & TDS (Sec {v.get('tdsSection') or '194C'} · ₹{v.get('tdsAmount', 0)})", expanded=False):
        v["hasCostCentre"] = st.checkbox("Enable Cost Centre", value=bool(v.get("hasCostCentre", True)))
        cc1, cc2 = st.columns(2, gap="large")
        with cc1:
            v["costCategory"] = st.text_input("Cost Category", value=str(v.get("costCategory") or profile.export_category), disabled=not v["hasCostCentre"])
        with cc2:
            v["costCentreName"] = st.text_input("Cost Centre (SB/BE/0)", value=str(v.get("costCentreName") or "0"), disabled=not v["hasCostCentre"])

        st.divider()
        v["hasTds"] = st.checkbox("Deduct TDS", value=bool(v.get("hasTds", True)))
        td1, td2 = st.columns(2, gap="large")
        with td1:
            v["tdsMode"] = st.selectbox("TDS Mode", ["in_purchase", "journal"], index=0 if v.get("tdsMode", "in_purchase") == "in_purchase" else 1)
        with td2:
            sec_opts = ["Auto (by Charge)", "194C-IND (1%)", "194C (2%)", "194J (2%)", "194I (10%)"]
            curr_ovr = v.get("tdsSectionOverride") or ""
            ovr_map = {"": "Auto (by Charge)", "194C-IND": "194C-IND (1%)", "194C": "194C (2%)", "194J": "194J (2%)", "194I": "194I (10%)"}
            rev_map = {val: key for key, val in ovr_map.items()}
            sel_sec = st.selectbox("TDS Section", sec_opts, index=sec_opts.index(ovr_map.get(curr_ovr, "Auto (by Charge)")))
            v["tdsSectionOverride"] = rev_map[sel_sec]
        if v["hasTds"]:
            tl1, tl2 = st.columns(2, gap="large")
            with tl1:
                v["tds194CLedger"] = st.text_input("TDS 194C Ledger", value=str(v.get("tds194CLedger") or profile.tds_194c_ledger))
            with tl2:
                v["tds194ILedger"] = st.text_input("TDS 194I Ledger (10%)", value=str(v.get("tds194ILedger") or profile.tds_194i_ledger))

    if not manual_tax_override:
        v = calculate_voucher_financials(v)
    st.session_state.active_voucher = v
    _sync_active_to_batch()

    built_vch = build_tally_voucher_object({**v, "companyName": comp})
    validation = validate_tally_voucher(built_vch)
    if validation["isValid"]:
        st.success(f"Balanced! Debit ₹{validation['totalDebit']} = Credit ₹{validation['totalCredit']} · Tally Date: `{built_vch['date']}`")
    else:
        for err in validation["errors"]:
            st.error(err)

    if st.button("Next: Send to Tally & Export →", type="primary", use_container_width=True):
        st.session_state.pending_nav_step = "3. Send to Tally & Export"
        st.rerun()


def _render_step_send_and_export(generated_json: dict[str, Any], file_name: str) -> None:
    comp = st.session_state.company_name
    active_v = st.session_state.active_voucher
    batch_v = st.session_state.vouchers_list

    with st.container(border=True):
        st.subheader("Step 3: Send to TallyPrime")
        import_mode = st.selectbox("Import Format", ["xml", "json"], format_func=lambda x: "XML (Recommended)" if x == "xml" else "JSONEx")
        auto_create_ledgers = st.checkbox("Auto-Create Missing Ledgers (Off by default to protect Chart of Accounts)", value=False)

        if st.button("Send to TallyPrime Now", type="primary", use_container_width=True):
            with st.spinner("Connecting to TallyPrime & importing..."):
                res = send_vouchers_to_tally(
                    json_data=generated_json,
                    tally_url=st.session_state.tally_url,
                    import_mode=import_mode,
                    auto_create_ledgers=auto_create_ledgers,
                    active_voucher=active_v,
                    batch_vouchers=batch_v,
                    pending_pdfs=st.session_state.pending_pdfs,
                    pdf_save_dir=st.session_state.pdf_save_dir,
                    created_invoices_registry=st.session_state.created_invoices_registry,
                )
                st.session_state.tally_response_text = res["text"]
                for log_line in res.get("logs") or []:
                    _log_event(log_line)
                if res["ok"]:
                    st.success("Import request completed! See status below.")
                else:
                    st.error("Import blocked or failed! See details below.")

    if st.session_state.tally_response_text.strip():
        with st.container(border=True):
            st.markdown("#### TallyPrime Import Result")
            diag = analyze_tally_response(st.session_state.tally_response_text)
            if diag.get("valid"):
                if diag.get("isSuccess"):
                    st.success(f"Created {diag.get('created', 0)} voucher(s) in TallyPrime.")
                elif diag.get("isPartialSuccess"):
                    st.warning(f"Masters Processed ({diag.get('created', 0)} created), but Voucher Failed.")
                if diag.get("hasException"):
                    st.warning(f"Exceptions: {diag.get('exceptions', 0)} — Check Gateway of Tally > Exceptions.")
                for le in diag.get("errorList") or []:
                    st.error(f"Line Error: {le}")
                if diag.get("isCompanyError"):
                    st.info("**Company Mismatch:** Open the matching company in TallyPrime or clear the Company field.")
                if diag.get("isVoucherTypeChangeError"):
                    st.info("**Voucher Type Locked:** Delete the old base `'Purchase'` entry in Tally (`Alt + D`) and re-import.")
                if diag.get("isDateOutOfRangeError"):
                    st.info("**Date Out of Range:** Press `Alt + F2` in TallyPrime to widen the period or check the Invoice Date.")
            with st.expander("Raw Tally Response", expanded=False):
                st.code(st.session_state.tally_response_text)

    with st.container(border=True):
        st.markdown("#### Download Files (Manual Import)")
        json_str = json.dumps(generated_json, indent=2)
        xml_preview = generate_full_tally_xml(batch_v if len(batch_v) > 1 else active_v, company_name=comp or "OMR SHIPPING DEMO")

        d1, d2, d3 = st.columns(3, gap="medium")
        with d1:
            st.download_button("Download .xml", data=xml_preview, file_name=f"{file_name}.xml", mime="application/xml", use_container_width=True)
        with d2:
            st.download_button("Download .json", data=json_str, file_name=f"{file_name}.json", mime="application/json", use_container_width=True)
        with d3:
            if st.button("Tally-Checked .xml", use_container_width=True):
                with st.spinner("Checking Tally & building XML..."):
                    st.session_state.prepared_xml_downloads = prepare_xml_downloads(
                        json_data=generated_json,
                        tally_url=st.session_state.tally_url,
                        file_name=file_name,
                        active_voucher=active_v,
                        batch_vouchers=batch_v,
                        pdf_save_dir=st.session_state.pdf_save_dir,
                        created_invoices_registry=st.session_state.created_invoices_registry,
                    )

        if st.session_state.prepared_xml_downloads:
            prep = st.session_state.prepared_xml_downloads
            for w in prep.get("warnings") or []:
                st.warning(w)
            for xf in prep.get("files") or []:
                st.download_button(
                    f"Save {xf['fileName']} ({xf['company']})",
                    data=xf["xml"],
                    file_name=xf["fileName"],
                    mime="application/xml",
                    use_container_width=True,
                    key=f"dl_prep_{xf['fileName']}",
                )

    if batch_v:
        with st.container(border=True):
            st.markdown(f"#### Batch Manager ({len(batch_v)} Invoices)")
            sel_ids: set[str] = st.session_state.batch_selected_ids
            sa1, sa2 = st.columns(2, gap="large")
            with sa1:
                if st.button("Select All", use_container_width=True):
                    st.session_state.batch_selected_ids = {x.get("id") or x.get("invoiceNumber") for x in batch_v}
                    st.rerun()
            with sa2:
                if st.button("Deselect All", use_container_width=True):
                    st.session_state.batch_selected_ids = set()
                    st.rerun()

            rows = [
                {
                    "Select": (item.get("id") or item.get("invoiceNumber")) in sel_ids,
                    "Invoice No": item.get("invoiceNumber") or "—",
                    "Date": format_date_to_yyyymmdd(item.get("date")) or "—",
                    "Party": item.get("partyName") or "—",
                    "Total (₹)": float(item.get("totalAmount") or 0),
                }
                for item in batch_v
            ]
            edited_df = st.data_editor(
                pd.DataFrame(rows),
                use_container_width=True,
                hide_index=True,
                column_config={"Select": st.column_config.CheckboxColumn("Select", default=True)},
                disabled=["Invoice No", "Date", "Party", "Total (₹)"],
                key="batch_table_editor",
            )
            new_sel = {
                batch_v[i].get("id") or batch_v[i].get("invoiceNumber")
                for i, checked in enumerate(edited_df["Select"].tolist())
                if checked and i < len(batch_v)
            }
            st.session_state.batch_selected_ids = new_sel
            selected_vouchers = [item for item in batch_v if (item.get("id") or item.get("invoiceNumber")) in new_sel]

            if len(selected_vouchers) <= 15:
                b1, b2 = st.columns(2, gap="large")
                with b1:
                    b_xml = generate_full_tally_xml(selected_vouchers, company_name=comp) if selected_vouchers else ""
                    st.download_button(f"Batch XML ({len(selected_vouchers)})", data=b_xml, file_name=f"tally_batch_{len(selected_vouchers)}.xml", mime="application/xml", disabled=not selected_vouchers, use_container_width=True)
                with b2:
                    b_json = json.dumps(generate_full_tally_json(selected_vouchers, comp), indent=2) if selected_vouchers else "{}"
                    st.download_button(f"Batch JSON ({len(selected_vouchers)})", data=b_json, file_name=f"tally_batch_{len(selected_vouchers)}.json", mime="application/json", disabled=not selected_vouchers, use_container_width=True)
            else:
                if st.button(f"Generate Batch XML & JSON ({len(selected_vouchers)} invoices)", use_container_width=True):
                    st.session_state["prepared_batch_export"] = {
                        "count": len(selected_vouchers),
                        "xml": generate_full_tally_xml(selected_vouchers, company_name=comp),
                        "json": json.dumps(generate_full_tally_json(selected_vouchers, comp), indent=2),
                    }
                prep_b = st.session_state.get("prepared_batch_export")
                if prep_b and prep_b.get("count") == len(selected_vouchers):
                    b1, b2 = st.columns(2, gap="large")
                    with b1:
                        st.download_button(f"Download Batch XML ({prep_b['count']})", data=prep_b["xml"], file_name=f"tally_batch_{prep_b['count']}.xml", mime="application/xml", use_container_width=True)
                    with b2:
                        st.download_button(f"Download Batch JSON ({prep_b['count']})", data=prep_b["json"], file_name=f"tally_batch_{prep_b['count']}.json", mime="application/json", disabled=False, use_container_width=True)

            ba1, ba2 = st.columns(2, gap="large")
            with ba1:
                if st.button(
                    "Load Selected into Editor",
                    disabled=not selected_vouchers,
                    use_container_width=True,
                ):
                    st.session_state.active_voucher = copy.deepcopy(selected_vouchers[0])
                    st.session_state.pending_nav_step = "2. Review & Edit"
                    st.rerun()
            with ba2:
                if st.button(
                    f"Delete Selected ({len(selected_vouchers)})",
                    disabled=not selected_vouchers,
                    use_container_width=True,
                ):
                    remaining = [
                        item for item in batch_v
                        if (item.get("id") or item.get("invoiceNumber")) not in new_sel
                    ]
                    st.session_state.vouchers_list = remaining
                    st.session_state.batch_selected_ids = {
                        item.get("id") or item.get("invoiceNumber") for item in remaining
                    }
                    st.session_state.active_voucher = (
                        copy.deepcopy(remaining[0]) if remaining else get_blank_voucher(comp)
                    )
                    st.rerun()

    with st.expander("Developer Preview (JSONEx / XML)", expanded=False):
        if st.checkbox("Render JSONEx / XML preview", value=False, key="render_dev_preview"):
            preview_src = active_v if len(batch_v) > 5 else (batch_v or active_v)
            if len(batch_v) > 5:
                st.caption("Showing active voucher only to keep the UI fast (use Batch XML/JSON above for full export).")
            preview_json = generate_full_tally_json(preview_src, comp) if len(batch_v) > 5 else generated_json
            tab_json, tab_xml = st.tabs(["JSONEx", "XML"])
            with tab_json:
                st.code(json.dumps(preview_json, indent=2), language="json")
            with tab_xml:
                xml_preview = generate_full_tally_xml(preview_src if isinstance(preview_src, list) else [preview_src], company_name=comp)
                st.code(xml_preview, language="xml")

    logs = st.session_state.get("activity_logs") or []
    with st.expander(f"Activity Console ({len(logs)} events)", expanded=bool(logs)):
        if logs:
            st.code("\n".join(reversed(logs)), language="log")
            if st.button("Clear Activity Console", use_container_width=True):
                st.session_state.activity_logs = []
                st.rerun()
        else:
            st.caption("No activity logged yet. Upload invoices or send to TallyPrime to track [Extract], [DuplicateCheck], [TallySend], and [PDFSave] events.")


def main() -> None:
    _init_state()
    _render_sidebar()

    has_groq = bool(get_groq_api_key(st.session_state.groq_api_key_override))
    has_gemini = bool(get_gemini_api_key(st.session_state.gemini_api_key_override))
    if has_groq and has_gemini:
        ai_badge = '<span class="badge badge-green">Groq + Gemini AI</span>'
    elif has_groq:
        ai_badge = '<span class="badge badge-green">Groq AI Active</span>'
    elif has_gemini:
        ai_badge = '<span class="badge badge-green">Gemini AI Active</span>'
    else:
        ai_badge = '<span class="badge">Regex Mode</span>'
    batch_cnt = len(st.session_state.vouchers_list)
    comp_label = st.session_state.company_name or "Active Tally Company"

    st.markdown(
        f"""
        <div class="topbar">
            <div>
                <h2 class="topbar-title">TallyFlow — Invoice to TallyPrime</h2>
                <p class="topbar-sub">Simple 3-step workflow: Upload invoices &rarr; Review details &rarr; Send to TallyPrime.</p>
            </div>
            <div>
                <span class="badge badge-amber">{comp_label}</span>
                {ai_badge}
                <span class="badge">{batch_cnt} Loaded</span>
            </div>
        </div>
        """,
        unsafe_allow_html=True,
    )

    _render_summary_strip(st.session_state.active_voucher)

    steps = ["1. Upload Invoices", "2. Review & Edit", "3. Send to Tally & Export"]
    pending_step = st.session_state.pop("pending_nav_step", None)
    if pending_step in steps:
        st.session_state.nav_step = pending_step
    elif st.session_state.nav_step not in steps:
        st.session_state.nav_step = steps[0]
    chosen = st.radio("Workflow Step", steps, key="nav_step", horizontal=True, label_visibility="collapsed")

    vlist = st.session_state.vouchers_list
    active_v = st.session_state.active_voucher
    inv_no = active_v.get("invoiceNumber") or ""
    file_name = f"tally_{re.sub(r'[^A-Za-z0-9_-]', '_', inv_no)}" if inv_no else "tally_purchase_voucher"

    if chosen == "1. Upload Invoices":
        _render_step_upload()
    elif chosen == "2. Review & Edit":
        _render_step_review()
    else:
        generated_json = generate_full_tally_json(vlist if len(vlist) > 1 else active_v, st.session_state.company_name)
        _render_step_send_and_export(generated_json, file_name)


if __name__ == "__main__":
    main()
