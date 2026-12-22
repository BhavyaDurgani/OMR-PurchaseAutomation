# OMR-PurchaseAutomation

Automated logistics & shipping invoice parser and **TallyPrime** voucher importer built with **React**, **Vite**, **PDF.js**, and optional **Groq AI** extraction. Designed for multi-company GST accounting workflows (**OMR Shipping India Private Limited** and **Shree Parvathy Shipping**).

---

## Features

- **Visual-Layout PDF Extraction (`pdfjs-dist`)**: Extracts PDF text preserving row/column order (Y-grouped, X-sorted) so two-column headers and multi-line tables parse cleanly.
- **Hybrid Regex + Groq AI Brain**:
  - Deterministic multi-format parser for shipping, CFS, port, detention, LOLO, and transportation invoices.
  - Optional Groq LLM extraction (`aiBrain.js`) that cross-checks line items against taxable/total amounts and handles unseen PDF layouts.
- **Live TallyPrime Integration (XML over HTTP)**:
  - Resolves the active open TallyPrime company (`SVCURRENTCOMPANY`).
  - Matches party ledgers by GSTIN, normalized name, prefix/branch suffix, or core tokens (avoiding Debtor ledgers for suppliers).
  - Pulls live party address, state, GSTIN, and GST Registration Type (`Regular`, `Regular - SEZ`, etc.) from `LedMailingDetails` and `LedGstRegDetails`.
  - Resolves Cost Categories (`Export` / `Import` / `Primary Cost Category`) and Cost Centres (`SB` / `BE`).
  - Supports both direct **Send to Tally** and **Download XML**.
- **GST & Statutory TDS Calculation**:
  - Automatic `CGST + SGST` vs `IGST` classification (including SEZ rules).
  - Section `194C` (2%) and `194I` (10%) TDS calculation with nearest-rupee rounding.
- **Self-Learning Memory & PDF Archiving**:
  - Persists confirmed party/GSTIN and charge-ledger corrections via `/api/learning-memory`.
  - Saves uploaded PDFs to a configured local folder via `/api/save-pdf` for Tally voucher document attachment.

---

## Tech Stack

- **Frontend**: React 19, Vite 8, Lucide Icons, Canvas Confetti
- **PDF Parsing**: `pdfjs-dist`
- **AI Extraction (Optional)**: Groq Chat Completions API
- **Linting**: `oxlint`

---

## Project Structure

```text
OMR-TallyAutomation/
├── .gitignore
├── README.md
└── tally demo code/
    ├── index.html
    ├── package.json
    ├── vite.config.js              # Vite proxy (/tally-proxy) & API middlewares (/api/save-pdf, /api/learning-memory)
    └── src/
        ├── App.jsx
        ├── components/
        │   ├── BillUploader.jsx    # PDF/text upload, visual row extraction & AI reconciliation
        │   ├── BillExtractorForm.jsx
        │   ├── BatchVouchers.jsx
        │   ├── JsonViewer.jsx      # Live Tally lookup, XML/JSON export & troubleshooting
        │   ├── Header.jsx
        │   ├── StatsCards.jsx
        │   └── TallyGuideModal.jsx
        └── utils/
            ├── billParser.js       # Company profiles, vendor catalog, regex parsers & financials
            ├── aiBrain.js          # Groq LLM prompt & self-learning memory
            └── tallyGenerator.js   # TallyPrime XML & JSON voucher builder
```

---

## Setup & Installation

### 1. Prerequisites

- **Node.js** (v18+ recommended)
- **TallyPrime** with HTTP/XML Server enabled:
  - Go to `F1 (Help) > Settings > Connectivity > Client/Server`
  - Enable **Both** (Client & Server) on port **`9000`**

### 2. Install Dependencies

```bash
cd "tally demo code"
npm install
```

### 3. Configure Environment Variables

Create a `.env` file inside `tally demo code/` (excluded from Git via `.gitignore`):

```env
VITE_TALLY_GATEWAY_URL=http://localhost:9000
VITE_TALLY_PDF_SAVE_DIR=D:\Path\To\TallyPDFs
VITE_GROQ_API_KEY=your_groq_api_key_here
VITE_GROQ_MODEL=openai/gpt-oss-120b
```

> **Note:** `VITE_GROQ_API_KEY` is optional. Without it, the app uses the built-in regex and profile parsers.

### 4. Run Locally

```bash
npm run dev
```

### Available Scripts (`tally demo code/package.json`)

| Script | Description |
| :--- | :--- |
| `npm run dev` | Start Vite development server |
| `npm run build` | Build production bundle into `dist/` |
| `npm run lint` | Run `oxlint` |
| `npm run preview` | Preview the production build locally |

---

## Usage Workflow

1. Open the app in your browser and make sure **TallyPrime** is running with the target company open.
2. Upload an invoice PDF (or paste raw invoice text).
3. Review the extracted **Party Ledger**, **Invoice Number**, **Date**, **Cost Centre**, **Line Items**, **GST**, and **TDS** in the form.
4. Click **Send to Tally** (or **Download XML** to import manually in TallyPrime).
5. If TallyPrime returns an exception, use the built-in **Troubleshooter** tab in the JSON/XML viewer to diagnose missing masters.

Automated logistics & shipping invoice parser and **TallyPrime** voucher importer built with **React**, **Vite**, **PDF.js**, and optional **Groq AI** extraction. Designed for multi-company GST accounting workflows (**OMR Shipping India Private Limited** and **Shree Parvathy Shipping**).

---

## Features

- **Visual-Layout PDF Extraction (`pdfjs-dist`)**: Extracts PDF text preserving row/column order (Y-grouped, X-sorted) so two-column headers and multi-line tables parse cleanly.
- **Hybrid Regex + Groq AI Brain**:
  - Deterministic multi-format parser for shipping, CFS, port, detention, LOLO, and transportation invoices.
  - Optional Groq LLM extraction (`aiBrain.js`) that cross-checks line items against taxable/total amounts and handles unseen PDF layouts.
- **Live TallyPrime Integration (XML over HTTP)**:
  - Resolves the active open TallyPrime company (`SVCURRENTCOMPANY`).
  - Matches party ledgers by GSTIN, normalized name, prefix/branch suffix, or core tokens (avoiding Debtor ledgers for suppliers).
  - Pulls live party address, state, GSTIN, and GST Registration Type (`Regular`, `Regular - SEZ`, etc.) from `LedMailingDetails` and `LedGstRegDetails`.
  - Resolves Cost Categories (`Export` / `Import` / `Primary Cost Category`) and Cost Centres (`SB` / `BE`).
  - Supports both direct **Send to Tally** and **Download XML**.
- **GST & Statutory TDS Calculation**:
  - Automatic `CGST + SGST` vs `IGST` classification (including SEZ rules).
  - Section `194C` (2%) and `194I` (10%) TDS calculation with nearest-rupee rounding.
- **Self-Learning Memory & PDF Archiving**:
  - Persists confirmed party/GSTIN and charge-ledger corrections via `/api/learning-memory`.
  - Saves uploaded PDFs to a configured local folder via `/api/save-pdf` for Tally voucher document attachment.

---

## Tech Stack

- **Frontend**: React 19, Vite 8, Lucide Icons, Canvas Confetti
- **PDF Parsing**: `pdfjs-dist`
- **AI Extraction (Optional)**: Groq Chat Completions API
- **Linting**: `oxlint`

---

## Project Structure

```text
OMR-TallyAutomation/
├── .gitignore
├── README.md
└── tally demo code/
    ├── index.html
    ├── package.json
    ├── vite.config.js              # Vite proxy (/tally-proxy) & API middlewares (/api/save-pdf, /api/learning-memory)
    └── src/
        ├── App.jsx
        ├── components/
        │   ├── BillUploader.jsx    # PDF/text upload, visual row extraction & AI reconciliation
        │   ├── BillExtractorForm.jsx
        │   ├── BatchVouchers.jsx
        │   ├── JsonViewer.jsx      # Live Tally lookup, XML/JSON export & troubleshooting
        │   ├── Header.jsx
        │   ├── StatsCards.jsx
        │   └── TallyGuideModal.jsx
        └── utils/
            ├── billParser.js       # Company profiles, vendor catalog, regex parsers & financials
            ├── aiBrain.js          # Groq LLM prompt & self-learning memory
            └── tallyGenerator.js   # TallyPrime XML & JSON voucher builder
```

---

## Setup & Installation

### 1. Prerequisites

- **Node.js** (v18+ recommended)
- **TallyPrime** with HTTP/XML Server enabled:
  - Go to `F1 (Help) > Settings > Connectivity > Client/Server`
  - Enable **Both** (Client & Server) on port **`9000`**

### 2. Install Dependencies

```bash
cd "tally demo code"
npm install
```

### 3. Configure Environment Variables

Create a `.env` file inside `tally demo code/` (excluded from Git via `.gitignore`):

```env
VITE_TALLY_GATEWAY_URL=http://localhost:9000
VITE_TALLY_PDF_SAVE_DIR=D:\Path\To\TallyPDFs
VITE_GROQ_API_KEY=your_groq_api_key_here
VITE_GROQ_MODEL=openai/gpt-oss-120b
```

> **Note:** `VITE_GROQ_API_KEY` is optional. Without it, the app uses the built-in regex and profile parsers.

### 4. Run Locally

```bash
npm run dev
```

### Available Scripts (`tally demo code/package.json`)

| Script | Description |
| :--- | :--- |
| `npm run dev` | Start Vite development server |
| `npm run build` | Build production bundle into `dist/` |
| `npm run lint` | Run `oxlint` |
| `npm run preview` | Preview the production build locally |

---

## Usage Workflow

1. Open the app in your browser and make sure **TallyPrime** is running with the target company open.
2. Upload an invoice PDF (or paste raw invoice text).
3. Review the extracted **Party Ledger**, **Invoice Number**, **Date**, **Cost Centre**, **Line Items**, **GST**, and **TDS** in the form.
4. Click **Send to Tally** (or **Download XML** to import manually in TallyPrime).
5. If TallyPrime returns an exception, use the built-in **Troubleshooter** tab in the JSON/XML viewer to diagnose missing masters.
