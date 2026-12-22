# OMR Purchase Automation (Python / Streamlit + TallyPrime)

Automated logistics & shipping invoice parser and **TallyPrime** purchase voucher importer built with **Python**, **Streamlit**, **PyMuPDF**, **Groq AI**, and **Google Gemini**. Designed for multi-company GST & TDS accounting workflows (**OMR Shipping India Private Limited** and **Shree Parvathy Shipping**).

---

## Features

- **Visual-Layout PDF & ZIP Batch Extraction (`PyMuPDF`)**:
  - Extracts text from single PDFs, scanned/image invoices, or `.zip` archives while preserving row/column layout (Y-grouped, X-sorted).
  - Supports parallel batch processing with progress tracking, per-request rate-limit pacing, and non-hanging worker timeouts.
- **Multi-Provider AI Brain (`Groq` + `Google Gemini`) with Key Rotation**:
  - Uses **Groq** (`openai/gpt-oss-120b`, `qwen/qwen3.8-27b`, `openai/gpt-oss-20b`) as primary text extractor with automatic failover to **Google Gemini** (`gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-3.5-flash`) for text, vision, and direct full-PDF parsing.
  - Supports **multiple comma-separated API keys** in `.env` for both Groq and Gemini with per-(key, model) cooldowns and automatic retry on transient `429`/`503` limits.
  - Combines AI extraction with deterministic vendor/charge rules and **self-learning correction memory** (`tally_learning_memory.json`).
- **Logistics & Shipping Charge Rules**:
  - Company-aware ledger mapping for **Shree Parvathy Shipping (SPS)** and **OMR Shipping (OMR)** across CFS Charges, Empty Container LOLO, Storage & Warehouse, Fumigation, Transportation (including RCM when supplier GSTIN is absent), Lashing & Choking, Cargo Handling, and Hind Terminals `M/MI` / `M2/MI` Weighment.
  - Composite/reimbursement PDF handling (e.g., Rohman Exim / `REPL` primary bills with attached yard/CFS supporting bills).
- **Live TallyPrime Integration (XML over HTTP)**:
  - Connects to TallyPrime's XML gateway (`http://localhost:9000` by default) to resolve the open company (`SVCURRENTCOMPANY`).
  - Matches party ledgers by GSTIN or normalized name, resolves Cost Categories (`Export` / `Import`) and Cost Centres (`SB` / `BE`), checks for duplicate vouchers before posting, and attaches saved PDFs to Tally DMS paths.
  - Supports both direct **Send to Tally** and **Download XML** export, plus a live **Activity Console** for tracking extraction, PDF saving, duplicate checks, and Tally responses.
- **GST & Statutory TDS Calculation**:
  - Auto-calculates `CGST + SGST` (with `ROUND_HALF_UP` symmetry) vs `IGST`, `ROUND OFF`, and Section `194C` (2%) / `194I` (10%) TDS.

---

## Tech Stack

- **UI Framework**: `streamlit>=1.40.0`
- **PDF & Image Processing**: `pymupdf>=1.24.0`
- **AI Extraction**: `google-genai>=1.0.0`, Groq Chat Completions API (`requests>=2.32.0`)
- **Data & Utilities**: `pandas>=2.2.0`, `python-dotenv>=1.0.0`, `regex>=2024.0.0`

---

## Project Structure

```text
tally python/
├── .gitignore
├── README.md
└── tally_streamlit/
    ├── .env                        # Local API keys & Tally configuration (git-ignored)
    ├── .streamlit/                 # Streamlit theme & UI config
    ├── app.py                      # Main 3-step Streamlit application & Activity Console
    ├── generate_demo_files.py      # Demo data helper
    ├── requirements.txt            # Python dependencies
    └── core/
        ├── __init__.py
        ├── ai_brain.py             # Groq + Gemini multi-key AI extraction & learning memory
        ├── bill_parser.py          # Company profiles, vendor rules, regex parser & GST/TDS math
        ├── pdf_extractor.py        # PyMuPDF text/image extraction & ZIP unpacking
        ├── pdf_storage.py          # DMS PDF path resolution & saving
        ├── tally_client.py         # TallyPrime HTTP/XML client, master lookup & duplicate checks
        └── tally_generator.py      # TallyPrime XML & JSON voucher builder
```

---

## Setup & Installation

### 1. Prerequisites

- **Python 3.10+**
- **TallyPrime** with HTTP/XML Server enabled:
  - Open TallyPrime -> `F1 (Help) > Settings > Connectivity > Client/Server`
  - Enable **Both** (Client & Server) on port **`9000`**

### 2. Install Dependencies

```bash
pip install -r tally_streamlit/requirements.txt
```

### 3. Configure Environment Variables

Create `tally_streamlit/.env` (excluded from Git via `.gitignore`):

```env
# Groq AI (supports comma-separated multiple keys for automatic rotation)
VITE_GROQ_API_KEY=your_groq_key_1,your_groq_key_2
VITE_GROQ_MODEL=openai/gpt-oss-120b

# Google Gemini (supports comma-separated multiple keys for fallback & PDF vision)
GEMINI_API_KEY=your_gemini_key_1,your_gemini_key_2
GEMINI_MODEL=gemini-3.5-flash-lite

# TallyPrime Gateway & DMS PDF Save Folder
VITE_TALLY_GATEWAY_URL=http://localhost:9000
VITE_TALLY_PDF_SAVE_DIR=\\ACCOUNTS-OMR\Purchase Documents
```

### 4. Run the Application

```bash
streamlit run tally_streamlit/app.py
```

---

## Usage Workflow

1. **Step 1 — Upload & Extract**: Open TallyPrime with the target company (`OMR` or `SPS`) loaded, then upload invoice PDFs, images, or a `.zip` archive. Monitor progress and AI provider logs in the **Activity Console**.
2. **Step 2 — Review & Edit**: Verify or adjust the extracted **Party Ledger**, **Supplier GSTIN**, **Invoice Number & Date**, **Voucher Type**, **Cost Centre**, **Charge Ledgers**, **GST**, and **TDS**. Confirmed edits are saved to learning memory for future bills.
3. **Step 3 — Send to Tally**: Post vouchers directly to TallyPrime (with automatic duplicate detection and PDF attachment) or download the generated Tally XML.
