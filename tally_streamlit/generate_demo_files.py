"""Batch CLI script (migrated from generate_demo_files.js) to generate Tally JSON & XML from PDFs."""

from __future__ import annotations

import json
import sys
from datetime import datetime, timezone
from pathlib import Path

from core.bill_parser import extract_invoice_from_raw_text
from core.pdf_extractor import extract_text_from_pdf_bytes
from core.tally_generator import generate_full_tally_json, generate_full_tally_xml, validate_tally_voucher


def main() -> None:
    root_dir = Path(__file__).resolve().parent.parent
    pdf_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else (root_dir / "tally demo code" / "Invoices")
    company_name = sys.argv[2] if len(sys.argv) > 2 else "OMR SHIPPING DEMO"

    pdf_files = sorted(pdf_dir.rglob("*.pdf")) if pdf_dir.exists() else []
    print(f"Processing {len(pdf_files)} PDFs for {company_name}...")

    all_vouchers = []
    for pdf_path in pdf_files:
        raw_text = extract_text_from_pdf_bytes(pdf_path.read_bytes())
        ext = extract_invoice_from_raw_text(raw_text, company_name)
        vch_wrapper = generate_full_tally_json(ext, company_name)
        vch = vch_wrapper["tallymessage"][0]
        val = validate_tally_voucher(vch)
        all_vouchers.append(vch)
        print(f"  {pdf_path.name}: inv={ext.get('invoiceNumber')} | total={ext.get('totalAmount')} | balanced={val['isBalanced']}")

    full_json = {
        "header": {
            "version": "1.0",
            "company": company_name,
            "totalVouchers": len(all_vouchers),
            "generatedAt": datetime.now(timezone.utc).isoformat(),
        },
        "tallymessage": all_vouchers,
    }

    out_json = root_dir / "omr_shipping_demo_entries.json"
    out_xml = root_dir / "omr_shipping_demo_entries.xml"
    out_json.write_text(json.dumps(full_json, indent=2), encoding="utf-8")
    out_xml.write_text(generate_full_tally_xml(all_vouchers, company_name=company_name), encoding="utf-8")
    print(f"Saved {out_json} and {out_xml} ({len(all_vouchers)} vouchers).")


if __name__ == "__main__":
    main()
