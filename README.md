# Tally Python — AI Purchase Voucher Automation for TallyPrime

Automated logistics & shipping invoice parser and **TallyPrime** purchase voucher importer built with **Python**, **Streamlit**, **PyMuPDF**, **Groq LLM**, and **Google Gemini**. Designed for multi-company Indian GST accounting workflows (**OMR Shipping India Private Limited** and **Shree Parvathy Shipping**).

---

## Features

- **Visual-Layout PDF & ZIP Extraction (`pymupdf`)**:
  - Extracts PDF text preserving row/column order (Y-grouped, X-sorted) so two-column headers and multi-line charge tables parse cleanly.
  - Supports single PDFs, images, text/JSON files, and bulk `.zip` archives (`200+` invoices in parallel).
- **Multi-Provider AI Brain + Rule-Based Fallback (`ai_brain.py` + `bill_parser.py`)**:
  - **Multi-Key Groq Rotation**: Automatically rotates across multiple comma-separated Groq API keys and models (`openai/gpt-oss-120b`, `qwen/qwen3.8-27b`, `openai/gpt-oss-20b`) with per-key/model cooldown tracking.
  - **Multi-Key Gemini Failover & Full-PDF Vision**: Falls back seamlessly across multiple Gemini API keys and models (`gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-3.5-flash`), including direct PDF inspection for scanned bills, logos, and multi-page supporting-bill invoices (e.g. `REPL` / Rohman Exim).
  - **Rate-Limit Pacing & Recovery Retries**: Spaces out batch API calls and waits/retries on transient `429` / `503` limits so batches stay AI-extracted without hanging.
- **Logistics Charge Classification & Vendor Routing**:
  - Deterministic top-to-bottom priority mapping for **Empty Container LOLO**, **Storage & Warehouse / Ground Rent**, **Fumigation**, **Transportation** (with `GSTIN == ""` RCM detection), **Hind Terminals Weighment** (`M/MI`, `M2/MI`), **Lashing & Choking**, **CFS Charges** (Hydra, Labour, Buffer Handling, Custom Examination, Port Entry), **Cargo Handling**, and **Container Handling**.
- **Live TallyPrime XML Integration (`tally_client.py` + `tally_generator.py`)**:
  - Resolves the active open TallyPrime company (`SVCURRENTCOMPANY`) and verifies exact ledger names from Tally masters.
  - Duplicate invoice check against existing Tally vouchers before posting.
  - Automatic **CGST + SGST** vs **IGST** calculation (`ROUND_HALF_UP` for equal CGST/SGST) and **Section 194C / 194I TDS** computation.
  - Supports **Send to Tally**, **XML Export**, and **DMS PDF Attachment** (`\\ACCOUNTS-OMR\Purchase Documents` or custom directory) with Activity Console logging (`[Extract:...]`, `[TallySend]`, `[PDFSave]`, `[DuplicateCheck]`).
- **Self-Learning Correction Memory**:
  - Persists confirmed party/GSTIN and charge-ledger corrections in `tally_learning_memory.json`.

---

## Tech Stack

- **UI Framework**: Streamlit (`streamlit>=1.40.0`)
- **PDF & Image Processing**: PyMuPDF (`pymupdf>=1.24.0`)
- **AI Extraction**: Groq Chat Completions (`requests`) & Google Gemini (`google-genai>=1.0.0`)
- **Data & Matching**: `pandas`, `regex`, `python-dotenv`

---

## Project Structure

```text
tally python/
├── .gitignore
├── README.md
└── tally_streamlit/
    ├── app.py                      # 3-step Streamlit UI (Upload -> Review & Edit -> Export / Send to Tally) & Activity Console
    ├── requirements.txt            # Python dependencies
    ├── generate_demo_files.py      # Demo data generator
    ├── .env                        # Local API keys & Tally configuration (git-ignored)
    └── core/
        ├── ai_brain.py             # Multi-key Groq + Gemini text/PDF/vision extraction & learning memory
        ├── bill_parser.py          # Company profiles, KNOWN_VENDORS, regex parsers, GST/TDS financials
        ├── pdf_extractor.py        # PyMuPDF row/column text extraction, page rendering & ZIP unpacking
        ├── pdf_storage.py          # DMS PDF saving & sanitized path builder
        ├── tally_client.py         # Live TallyPrime HTTP/XML client, master lookup & duplicate checks
        └── tally_generator.py      # TallyPrime XML voucher builder
```

---

## Setup & Installation

### 1. Prerequisites

- **Python 3.10+** (tested on Python 3.13)
- **TallyPrime** with HTTP/XML Server enabled:
  - Open TallyPrime -> `F1 (Help) > Settings > Connectivity > Client/Server`
  - Set **TallyPrime acts as**: `Both` (or `Server`) on Port **`9000`**
  - Open your target company (`SHREE PARVATHY SHIPPING -26-27` or `OMR SHIPPING INDIA PRIVATE LIMITED - 26-27`)

### 2. Install Dependencies

```bash
pip install -r tally_streamlit/requirements.txt
```

### 3. Configure Environment Variables

Create `tally_streamlit/.env` (excluded from Git via `.gitignore`). Multiple API keys can be comma-separated for automatic failover:

```env
# Groq AI (single key or comma-separated keys)
VITE_GROQ_API_KEY=gsk_key1,gsk_key2
VITE_GROQ_MODEL=openai/gpt-oss-120b

# Google Gemini Fallback & Visual PDF Reader (single key or comma-separated keys)
GEMINI_API_KEY=your_gemini_key1,your_gemini_key2
GEMINI_MODEL=gemini-3.5-flash-lite

# TallyPrime Gateway & DMS PDF Folder
VITE_TALLY_GATEWAY_URL=http://localhost:9000
VITE_TALLY_PDF_SAVE_DIR=\\ACCOUNTS-OMR\Purchase Documents
```

### 4. Run the Application

```bash
streamlit run tally_streamlit/app.py
```

---

## Usage Workflow

1. **Start TallyPrime** and open the target company (OMR or SPS).
2. **Step 1 — Upload & Extract**: Upload one or more invoice PDFs, images, or a `.zip` batch. Monitor extraction progress and AI provider tags in the **Activity Console**.
3. **Step 2 — Review & Edit**: Verify or adjust Party Ledger, Invoice Number, Date, Cost Centre (`SB` / `BE`), Expense Ledgers, GST (`CGST+SGST` vs `IGST`), TDS, and Tally Edu Mode (`01st date`) if applicable.
4. **Step 3 — Send to Tally / Export XML**: Save attached PDFs to the DMS folder and push vouchers directly to TallyPrime (with automatic duplicate checks), or download Tally-ready XML.
