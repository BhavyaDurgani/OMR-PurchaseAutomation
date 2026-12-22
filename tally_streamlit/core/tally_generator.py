"""TallyPrime JSONEx & XML Voucher Generator and Validator."""

from __future__ import annotations

import re
from datetime import date as dt_date, datetime
from typing import Any

GST_STATE_CODES = {
    "01": "Jammu & Kashmir",
    "02": "Himachal Pradesh",
    "03": "Punjab",
    "04": "Chandigarh",
    "05": "Uttarakhand",
    "06": "Haryana",
    "07": "Delhi",
    "08": "Rajasthan",
    "09": "Uttar Pradesh",
    "10": "Bihar",
    "11": "Sikkim",
    "12": "Arunachal Pradesh",
    "13": "Nagaland",
    "14": "Manipur",
    "15": "Mizoram",
    "16": "Tripura",
    "17": "Meghalaya",
    "18": "Assam",
    "19": "West Bengal",
    "20": "Jharkhand",
    "21": "Odisha",
    "22": "Chhattisgarh",
    "23": "Madhya Pradesh",
    "24": "Gujarat",
    "25": "Daman & Diu",
    "26": "Dadra & Nagar Haveli",
    "27": "Maharashtra",
    "28": "Andhra Pradesh (Old)",
    "29": "Karnataka",
    "30": "Goa",
    "31": "Lakshadweep",
    "32": "Kerala",
    "33": "Tamil Nadu",
    "34": "Puducherry",
    "35": "Andaman & Nicobar Islands",
    "36": "Telangana",
    "37": "Andhra Pradesh",
    "38": "Ladakh",
}


def _to_float(val: Any, default: float = 0.0) -> float:
    try:
        if val is None or val == "":
            return default
        return float(str(val).replace(",", "").strip())
    except (ValueError, TypeError):
        return default


def _round_half_up(val: float) -> int:
    return int(val + 0.5) if val >= 0 else -int(-val + 0.5)


def format_date_to_yyyymmdd(inp: Any) -> str:
    if not inp:
        return ""
    s = str(inp).strip()

    if re.match(r"^\d{8}$", s):
        y, m, d = s[:4], int(s[4:6]), int(s[6:8])
        if m > 12 and d <= 12:
            m, d = d, m
        return f"{y}{m:02d}{d:02d}"

    if re.match(r"^\d{4}[/.-]\d{1,2}[/.-]\d{1,2}$", s):
        parts = re.split(r"[/.-]", s)
        y, m, d = parts[0], int(parts[1]), int(parts[2])
        if m > 12 and d <= 12:
            m, d = d, m
        return f"{y}{m:02d}{d:02d}"

    ddmmyyyy = re.match(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{4})$", s)
    if ddmmyyyy:
        part1 = int(ddmmyyyy.group(1))
        part2 = int(ddmmyyyy.group(2))
        year = ddmmyyyy.group(3)
        day, month = part1, part2
        if part2 > 12 and part1 <= 12:
            month, day = part1, part2
        elif part1 > 12 and part2 <= 12:
            day, month = part1, part2
        elif year == "2026":
            if 4 <= part1 <= 12 and part2 <= 3:
                month, day = part1, part2
            elif 4 <= part2 <= 12 and part1 <= 3:
                month, day = part2, part1
        return f"{year}{month:02d}{day:02d}"

    for fmt in ("%Y-%m-%d", "%d-%b-%Y", "%d %b %Y", "%b %d, %Y"):
        try:
            dt = datetime.strptime(s, fmt)
            return dt.strftime("%Y%m%d")
        except ValueError:
            pass
    return ""


def get_state_from_gstin(gstin: str | None, default_state: str = "Gujarat") -> str:
    if not gstin or not isinstance(gstin, str):
        return default_state
    code = gstin.strip()[:2]
    return GST_STATE_CODES.get(code, default_state)


def get_gst_registration_type(
    party_name: str = "",
    gstin: str = "",
    is_sez: bool = False,
    gst_type: str = "interstate",
) -> str:
    if is_sez or re.search(r"SEZ|SPECIAL ECONOMIC ZONE|\bADANI\b", party_name or "", re.I):
        return "Regular - SEZ" if gst_type == "interstate" else "Regular"
    if not gstin or len(gstin.strip()) < 15:
        return "Unregistered"
    return "Regular"


def _resolve_tally_posting_date(raw_date: Any, is_educational_mode: bool, company_name: str | None) -> str:
    tally_date = format_date_to_yyyymmdd(raw_date)
    if not tally_date or len(tally_date) != 8:
        today = dt_date.today()
        d_str = "01" if is_educational_mode else f"{today.day:02d}"
        tally_date = f"{today.year}{today.month:02d}{d_str}"
    elif is_educational_mode and len(tally_date) == 8:
        day = tally_date[6:8]
        if day not in ("01", "02", "31"):
            tally_date = tally_date[:6] + "01"

    is_omr_profile = (company_name or "OMR SHIPPING DEMO") != "Demo Entry"
    if is_omr_profile and tally_date < "20260401":
        tally_date = "20260401"
    return tally_date


def build_tally_voucher_object(data: dict[str, Any]) -> dict[str, Any]:
    company_name = data.get("companyName") or data.get("targetCompany") or "OMR SHIPPING INDIA PRIVATE LIMITED - 26-27"
    tally_date = _resolve_tally_posting_date(data.get("date"), bool(data.get("isEducationalMode")), company_name)

    taxable_amount = abs(_to_float(data.get("taxableAmount")))
    cgst_amount = abs(_to_float(data.get("cgstAmount")))
    sgst_amount = abs(_to_float(data.get("sgstAmount")))
    igst_amount = abs(_to_float(data.get("igstAmount")))
    round_off = _to_float(data.get("roundOff"))

    grand_total = (
        abs(_to_float(data.get("totalAmount")))
        if data.get("totalAmount")
        else (taxable_amount + cgst_amount + sgst_amount + igst_amount + round_off)
    )

    is_tds_in_purchase = bool(data.get("hasTds")) and data.get("tdsMode", "in_purchase") == "in_purchase"
    is_omr_profile = company_name != "Demo Entry"
    default_194c = "Tds on Contractor/sub Contractor - 94C" if is_omr_profile else "TDS on Contractors - 194C"
    default_194i = "Tds on Section  194I - 10%" if is_omr_profile else "TDS on Rent - 194I"

    tds_194c_ledger = data.get("tds194CLedger") or default_194c
    tds_194i_ledger = data.get("tds194ILedger") or default_194i

    tds_entries: list[dict[str, str]] = []
    total_tds_amount = 0.0

    if data.get("hasTds"):
        if data.get("tds194CAmount") is not None or data.get("tds194IAmount") is not None:
            amt_194c = _round_half_up(abs(_to_float(data.get("tds194CAmount"))))
            amt_194i = _round_half_up(abs(_to_float(data.get("tds194IAmount"))))
            if amt_194c > 0:
                tds_entries.append({"ledgername": tds_194c_ledger, "amount": f"{amt_194c:.2f}"})
                total_tds_amount += amt_194c
            if amt_194i > 0:
                tds_entries.append({"ledgername": tds_194i_ledger, "amount": f"{amt_194i:.2f}"})
                total_tds_amount += amt_194i
        elif isinstance(data.get("charges"), list) and len(data["charges"]) > 0:
            storage_taxable = 0.0
            contractor_taxable = 0.0
            for ch in data["charges"]:
                amt = abs(_to_float(ch.get("amount")))
                if re.search(r"storage|warehouse|rent|demurrage|detention", str(ch.get("ledgerName") or ch.get("category") or ""), re.I):
                    storage_taxable += amt
                else:
                    contractor_taxable += amt
            if contractor_taxable > 0:
                amt_194c = _round_half_up((contractor_taxable * 2.0) / 100.0)
                tds_entries.append({"ledgername": tds_194c_ledger, "amount": f"{amt_194c:.2f}"})
                total_tds_amount += amt_194c
            if storage_taxable > 0:
                amt_194i = _round_half_up((storage_taxable * 10.0) / 100.0)
                tds_entries.append({"ledgername": tds_194i_ledger, "amount": f"{amt_194i:.2f}"})
                total_tds_amount += amt_194i
        else:
            single_tds = _round_half_up(abs(_to_float(data.get("tdsAmount"))))
            if single_tds > 0:
                is_storage = bool(re.search(r"storage|warehouse|rent", str(data.get("purchaseLedger") or ""), re.I))
                tds_entries.append({
                    "ledgername": tds_194i_ledger if is_storage else (data.get("tdsLedger") or default_194c),
                    "amount": f"{single_tds:.2f}",
                })
                total_tds_amount += single_tds

    total_tds_amount = round(total_tds_amount, 2)
    party_amount = round(grand_total - total_tds_amount, 2) if is_tds_in_purchase else grand_total
    party_amount_str = f"{party_amount:.2f}"

    supplier_party_name = data.get("partyLedgerName") or data.get("partyName") or "Supplier"
    is_sps_co = bool(re.search(r"SHREE\s*PARVATHY|SPS", f"{company_name} {data.get('targetCompany') or ''} {data.get('detectedCompanyType') or ''}", re.I))
    inv_no_str = str(data.get("invoiceNumber") or "").strip()
    charges_list = data.get("charges") or []
    if (
        is_sps_co
        and re.search(r"HIND\s*(?:TERMINALS?|CFS)", supplier_party_name, re.I)
        and re.search(r"\bM2?\s*/\s*MI\b", inv_no_str, re.I)
        and len(charges_list) == 1
        and re.search(r"weigh?tment", f"{charges_list[0].get('ledgerName', '')} {charges_list[0].get('description', '')}", re.I)
    ):
        supplier_party_name = "HIND TERMINAL PVT LTD - WEIGHMENT"
    party_entry = {
        "ledgername": supplier_party_name,
        "isdeemedpositive": False,
        "ispartyledger": True,
        "amount": party_amount_str,
        "billallocations": [
            {
                "name": data.get("invoiceNumber") or "NEW",
                "billtype": data.get("billType") or "New Ref",
                "amount": party_amount_str,
            }
        ],
    }

    ledgerentries: list[dict[str, Any]] = [party_entry]

    is_sez_party = bool(data.get("isSez")) or bool(re.search(r"SEZ|SPECIAL ECONOMIC ZONE|\bADANI\b", supplier_party_name, re.I))
    gst_nature = (
        None
        if is_sez_party
        else ("Interstate Purchase - Taxable" if data.get("gstType") == "interstate" else "Purchase Taxable")
    )

    raw_cc = str(data.get("costCentreName") or "").strip()
    clean_cc = raw_cc if (raw_cc and (re.match(r"^SB\b", raw_cc, re.I) or re.match(r"^BE\b", raw_cc, re.I))) else "0"

    def _build_cat_alloc(amt_str: str) -> list[dict[str, Any]] | None:
        if not data.get("hasCostCentre"):
            return None
        is_sps = bool(re.search(r"SHREE\s*PARVATHY|SPS", str(company_name), re.I))
        exp_cat = "EXPORT" if is_sps else ("Export" if is_omr_profile else "Primary Cost Category")
        imp_cat = "IMPORT" if is_sps else ("Import" if is_omr_profile else "Primary Cost Category")
        alloc_cat = data.get("costCategory") or exp_cat
        if is_sps and re.match(r"^export$", alloc_cat, re.I):
            alloc_cat = "EXPORT"
        if is_sps and re.match(r"^import$", alloc_cat, re.I):
            alloc_cat = "IMPORT"
        if clean_cc == "0" and is_omr_profile and not re.search(r"primary\s*cost\s*category", alloc_cat, re.I):
            alloc_cat = exp_cat
        if re.match(r"^BE\b", clean_cc, re.I) and is_omr_profile and not data.get("costCategory"):
            alloc_cat = imp_cat
        return [
            {
                "category": alloc_cat,
                "costcentreallocations": [{"name": clean_cc, "amount": amt_str}],
            }
        ]

    def _add_default_purchase_entry() -> None:
        amt_str = f"-{taxable_amount:.2f}"
        entry: dict[str, Any] = {
            "ledgername": data.get("purchaseLedger") or ("CFS Charges 18%" if is_omr_profile else "CFS Charges"),
            "isdeemedpositive": True,
            "ispartyledger": False,
            "amount": amt_str,
        }
        if gst_nature:
            entry["gstovrdnature"] = gst_nature
        cat_alloc = _build_cat_alloc(amt_str)
        if cat_alloc:
            entry["categoryallocations"] = cat_alloc
        ledgerentries.append(entry)

    charges = data.get("charges") or []
    valid_charges = [c for c in charges if _to_float(c.get("amount")) > 0] if isinstance(charges, list) else []
    if valid_charges:
        grouped_ledgers: dict[str, float] = {}
        for ch in valid_charges:
            ledger = ch.get("ledgerName") or ch.get("category") or "CFS Charges"
            amt = abs(_to_float(ch.get("amount")))
            grouped_ledgers[ledger] = round(grouped_ledgers.get(ledger, 0.0) + amt, 2)
        for ledger_name, amt in grouped_ledgers.items():
            amt_str = f"-{amt:.2f}"
            ch_entry: dict[str, Any] = {
                "ledgername": ledger_name,
                "isdeemedpositive": True,
                "ispartyledger": False,
                "amount": amt_str,
            }
            if gst_nature:
                ch_entry["gstovrdnature"] = gst_nature
            cat_alloc = _build_cat_alloc(amt_str)
            if cat_alloc:
                ch_entry["categoryallocations"] = cat_alloc
            ledgerentries.append(ch_entry)
    else:
        _add_default_purchase_entry()

    if data.get("gstType") == "interstate":
        if igst_amount > 0:
            ledgerentries.append({
                "ledgername": data.get("igstLedger") or ("Input IGST" if is_omr_profile else "IGST"),
                "isdeemedpositive": True,
                "ispartyledger": False,
                "amount": f"-{igst_amount:.2f}",
            })
    else:
        if cgst_amount > 0:
            ledgerentries.append({
                "ledgername": data.get("cgstLedger") or ("Input CGST" if is_omr_profile else "CGST"),
                "isdeemedpositive": True,
                "ispartyledger": False,
                "amount": f"-{cgst_amount:.2f}",
            })
        if sgst_amount > 0:
            ledgerentries.append({
                "ledgername": data.get("sgstLedger") or ("Input SGST" if is_omr_profile else "SGST"),
                "isdeemedpositive": True,
                "ispartyledger": False,
                "amount": f"-{sgst_amount:.2f}",
            })

    if is_tds_in_purchase and tds_entries:
        for tds in tds_entries:
            ledgerentries.append({
                "ledgername": tds["ledgername"],
                "isdeemedpositive": False,
                "ispartyledger": False,
                "amount": tds["amount"],
            })

    if round_off != 0:
        is_round_debit = round_off > 0
        ledgerentries.append({
            "ledgername": data.get("roundOffLedger") or "Round Off",
            "isdeemedpositive": is_round_debit,
            "ispartyledger": False,
            "amount": f"-{abs(round_off):.2f}" if is_round_debit else f"{abs(round_off):.2f}",
        })

    final_narration = str(data.get("invoiceNumber") or data.get("narration") or "").strip()
    state_name = get_state_from_gstin(data.get("gstin"), "Gujarat")
    gst_reg_type = get_gst_registration_type(
        supplier_party_name,
        data.get("gstin") or "",
        bool(data.get("isSez")),
        str(data.get("gstType") or "interstate"),
    )
    place_of_supply = data.get("placeOfSupply") or "Gujarat"

    determined_vch_type = data.get("voucherType")
    if not determined_vch_type or determined_vch_type == "Purchase":
        if is_omr_profile:
            if re.match(r"^BE\b", clean_cc, re.I) or (data.get("costCategory") == "Import" and clean_cc != "0"):
                determined_vch_type = "Purchase - Import"
            else:
                determined_vch_type = "Purchase - Export"
        else:
            determined_vch_type = "Purchase"

    result: dict[str, Any] = {
        "metadata": {
            "type": "Voucher",
            "vchtype": determined_vch_type,
            "action": "Create",
            "objview": "Accounting Voucher View",
        },
        "date": tally_date,
        "effectivedate": tally_date,
        "vouchernumber": str(data.get("invoiceNumber") or ""),
        "vchNo": str(data.get("invoiceNumber") or ""),
        "reference": str(data.get("invoiceNumber") or ""),
        "referencedate": str(tally_date or ""),
        "vouchertypename": determined_vch_type,
        "partyname": supplier_party_name,
        "partymailingname": supplier_party_name,
        "partyledgername": supplier_party_name,
        "statename": state_name,
        "countryofresidence": "India",
        "placeofsupply": place_of_supply,
        "partygstin": data.get("gstin") or "",
        "gstregistrationtype": gst_reg_type,
        "consigneename": supplier_party_name,
        "consigneemailingname": supplier_party_name,
        "consigneestatename": state_name,
        "consigneecountryname": "India",
        "consigneegstin": data.get("gstin") or "",
        "isinvoice": True,
        "persistedview": "Accounting Voucher View",
        "narration": final_narration,
        "ledgerentries": ledgerentries,
    }
    if data.get("attachedPdfPath"):
        result["attachedPdfName"] = data.get("attachedPdfName") or ""
        result["attachedPdfPath"] = data["attachedPdfPath"]
    return result


def build_tds_journal_voucher_object(data: dict[str, Any]) -> dict[str, Any] | None:
    if not data.get("hasTds") or data.get("tdsMode", "in_purchase") == "in_purchase":
        return None
    taxable_amount = abs(_to_float(data.get("taxableAmount")))
    tds_rate = _to_float(data.get("tdsRate"))
    tds_amount = (
        abs(_to_float(data.get("tdsAmount")))
        if data.get("tdsAmount") not in (None, "")
        else round((taxable_amount * tds_rate) / 100.0, 2)
    )
    if tds_amount <= 0:
        return None

    company_name = data.get("companyName") or data.get("targetCompany") or "OMR SHIPPING INDIA PRIVATE LIMITED - 26-27"
    tally_date = _resolve_tally_posting_date(data.get("date"), bool(data.get("isEducationalMode")), company_name)
    supplier_name = data.get("partyLedgerName") or data.get("partyName") or "Supplier"
    tds_ledger = data.get("tdsLedger") or "TDS on Contractors - 194C"
    invoice_no = data.get("invoiceNumber") or "NEW"

    return {
        "metadata": {
            "type": "Voucher",
            "vchtype": "Journal",
            "action": "Create",
            "objview": "Accounting Voucher View",
        },
        "date": tally_date,
        "effectivedate": tally_date,
        "vouchernumber": f"TDS-{data['invoiceNumber']}" if data.get("invoiceNumber") else "",
        "reference": str(invoice_no),
        "referencedate": str(tally_date),
        "vouchertypename": "Journal",
        "partyname": supplier_name,
        "partyledgername": supplier_name,
        "isinvoice": False,
        "persistedview": "Accounting Voucher View",
        "narration": f"TDS @ {tds_rate}% under Sec {data.get('tdsSection') or '194C'} deducted against bill {invoice_no}",
        "ledgerentries": [
            {
                "ledgername": supplier_name,
                "isdeemedpositive": True,
                "ispartyledger": True,
                "amount": f"-{tds_amount:.2f}",
                "billallocations": [
                    {"name": invoice_no, "billtype": "Agst Ref", "amount": f"-{tds_amount:.2f}"}
                ],
            },
            {
                "ledgername": tds_ledger,
                "isdeemedpositive": False,
                "ispartyledger": False,
                "amount": f"{tds_amount:.2f}",
            },
        ],
    }


def generate_full_tally_json(voucher_or_vouchers: dict[str, Any] | list[dict[str, Any]], company_name: str = "") -> dict[str, Any]:
    vouchers_array: list[dict[str, Any]] = []
    items = voucher_or_vouchers if isinstance(voucher_or_vouchers, list) else [voucher_or_vouchers]

    for v in items:
        if not v:
            continue
        if "metadata" in v:
            vouchers_array.append(v)
            continue
        v_with_comp = dict(v)
        if company_name and not v_with_comp.get("companyName"):
            v_with_comp["companyName"] = company_name
        vouchers_array.append(build_tally_voucher_object(v_with_comp))
        if v.get("hasTds") and v.get("tdsMode", "in_purchase") != "in_purchase" and _to_float(v.get("tdsAmount")) > 0:
            j_vch = build_tds_journal_voucher_object(v_with_comp)
            if j_vch:
                vouchers_array.append(j_vch)

    static_vars = [{"name": "svVchImportFormat", "value": "JSONEx"}]
    if company_name and company_name.strip():
        static_vars.append({"name": "svCurrentCompany", "value": company_name.strip()})

    return {
        "static_variables": static_vars,
        "tallymessage": vouchers_array,
    }


def validate_tally_voucher(voucher: dict[str, Any] | None) -> dict[str, Any]:
    errors: list[str] = []
    warnings: list[str] = []
    if not voucher:
        return {"isValid": False, "errors": ["No voucher data provided"], "warnings": [], "isBalanced": False, "totalDebit": "0.00", "totalCredit": "0.00", "diff": "0.00"}

    if not voucher.get("date") or len(str(voucher.get("date"))) != 8:
        errors.append(f"Invalid date format '{voucher.get('date')}'. Tally requires YYYYMMDD.")
    if not voucher.get("partyname"):
        errors.append("Party / Supplier name is missing.")

    entries = voucher.get("ledgerentries") or []
    for idx, entry in enumerate(entries):
        if not str(entry.get("ledgername") or "").strip():
            errors.append(f"Ledger #{idx + 1} has empty name. Enter the exact ledger name from Tally.")

    if len(entries) < 2:
        errors.append("Voucher must have at least 2 ledger entries (Debit and Credit).")
        return {"isValid": False, "errors": errors, "warnings": warnings, "isBalanced": False, "totalDebit": "0.00", "totalCredit": "0.00", "diff": "0.00"}

    total_debit = 0.0
    total_credit = 0.0
    for idx, entry in enumerate(entries):
        try:
            amt = float(entry.get("amount"))
        except (ValueError, TypeError):
            errors.append(f"Ledger #{idx + 1} ({entry.get('ledgername')}) has invalid amount.")
            continue
        if entry.get("isdeemedpositive"):
            total_debit += abs(amt)
        else:
            total_credit += abs(amt)

    diff = abs(total_debit - total_credit)
    is_balanced = diff < 0.01
    if not is_balanced:
        errors.append(f"Voucher is not balanced! Total Debits: ₹{total_debit:.2f} vs Total Credits: ₹{total_credit:.2f} (Diff: ₹{diff:.2f})")

    return {
        "isValid": len(errors) == 0,
        "isBalanced": is_balanced,
        "totalDebit": f"{total_debit:.2f}",
        "totalCredit": f"{total_credit:.2f}",
        "diff": f"{diff:.2f}",
        "errors": errors,
        "warnings": warnings,
    }


def escape_xml(unsafe: Any) -> str:
    if unsafe is None:
        return ""
    return (
        str(unsafe)
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("'", "&apos;")
        .replace('"', "&quot;")
    )


def generate_full_tally_xml(
    voucher_or_vouchers: dict[str, Any] | list[dict[str, Any]],
    company_name: str = "OMR SHIPPING DEMO",
    auto_create_ledgers: bool = False,
    party_details_map: dict[str, Any] | None = None,
    default_cost_category: str = "",
) -> str:
    party_details_map = party_details_map or {}
    items = voucher_or_vouchers if isinstance(voucher_or_vouchers, list) else [voucher_or_vouchers]
    all_vouchers: list[dict[str, Any]] = []
    parties: dict[str, dict[str, str]] = {}
    expense_ledgers: set[str] = set()
    tax_ledgers: set[str] = set()
    tds_ledgers: set[str] = set()
    cost_centres: dict[str, dict[str, str]] = {}
    cost_categories: set[str] = set()

    is_sps_comp = bool(re.search(r"SHREE\s*PARVATHY|SPS", str(company_name or ""), re.I))
    exp_cat_default = default_cost_category or ("EXPORT" if is_sps_comp else ("Export" if company_name != "Demo Entry" else "Primary Cost Category"))
    imp_cat_default = default_cost_category or ("IMPORT" if is_sps_comp else ("Import" if company_name != "Demo Entry" else "Primary Cost Category"))

    for v in items:
        if not v:
            continue
        if "partyledgername" in v:
            vch = v
        else:
            payload = dict(v)
            payload["companyName"] = company_name
            if default_cost_category:
                payload["costCategory"] = default_cost_category
            vch = build_tally_voucher_object(payload)
        all_vouchers.append(vch)

        p_name = vch.get("partyname") or vch.get("partyledgername") or v.get("partyName")
        if p_name:
            is_sez = bool(re.search(r"SEZ|SPECIAL ECONOMIC ZONE", p_name, re.I))
            gstin_val = v.get("gstin") or vch.get("partygstin") or ""
            parties[p_name] = {
                "name": p_name,
                "gstin": gstin_val,
                "parent": "Sundry Creditors",
                "stateName": get_state_from_gstin(gstin_val, "Gujarat"),
                "gstRegType": get_gst_registration_type(p_name, gstin_val, is_sez),
                "country": "India",
            }

        for e in vch.get("ledgerentries") or []:
            if not e.get("ispartyledger"):
                lname = str(e.get("ledgername") or "")
                if "GST" in lname or "Tax" in lname:
                    tax_ledgers.add(lname)
                elif "Tds" in lname or "TDS" in lname:
                    tds_ledgers.add(lname)
                elif "Round" not in lname:
                    expense_ledgers.add(lname)

        if company_name != "Demo Entry":
            cost_categories.add(exp_cat_default)
            cost_categories.add(imp_cat_default)

        for e in vch.get("ledgerentries") or []:
            for cat_alloc in e.get("categoryallocations") or []:
                cat_name = cat_alloc.get("category") or "Primary Cost Category"
                if is_sps_comp and re.match(r"^export$", cat_name, re.I):
                    cat_name = "EXPORT"
                if is_sps_comp and re.match(r"^import$", cat_name, re.I):
                    cat_name = "IMPORT"
                if cat_name and cat_name != "Primary Cost Category":
                    cost_categories.add(cat_name)
                for cc_alloc in cat_alloc.get("costcentreallocations") or []:
                    ccn = str(cc_alloc.get("name") or "").strip()
                    if ccn:
                        cat = cat_name or exp_cat_default
                        cost_centres[f"{ccn}_{cat}"] = {"name": ccn, "category": cat}

        raw_cc = str(v.get("costCentreName") or ("0" if v.get("hasCostCentre") else "")).strip()
        clean_cc = raw_cc if (raw_cc and (re.match(r"^SB\b", raw_cc, re.I) or re.match(r"^BE\b", raw_cc, re.I))) else "0"
        if v.get("hasCostCentre") and (clean_cc or clean_cc == "0"):
            is_omr = company_name != "Demo Entry"
            cat = v.get("costCategory") or exp_cat_default
            if is_sps_comp and re.match(r"^export$", cat, re.I):
                cat = "EXPORT"
            if is_sps_comp and re.match(r"^import$", cat, re.I):
                cat = "IMPORT"
            if clean_cc == "0" and is_omr:
                cat = exp_cat_default
            cost_centres[f"{clean_cc}_{cat}"] = {"name": clean_cc, "category": cat}
            if cat and cat != "Primary Cost Category":
                cost_categories.add(cat)

    if company_name != "Demo Entry":
        cost_centres[f"0_{exp_cat_default}"] = {"name": "0", "category": exp_cat_default}
        if exp_cat_default != "Primary Cost Category":
            cost_categories.add(exp_cat_default)

    has_cost_centres = len(cost_centres) > 0
    lines = [
        '<?xml version="1.0" encoding="utf-8"?>',
        "<ENVELOPE>",
        "  <HEADER>",
        "    <TALLYREQUEST>Import Data</TALLYREQUEST>",
        "  </HEADER>",
        "  <BODY>",
        "    <IMPORTDATA>",
        "      <REQUESTDESC>",
        f"        <REPORTNAME>{'All Masters' if (auto_create_ledgers or has_cost_centres) else 'Vouchers'}</REPORTNAME>",
    ]
    if company_name:
        lines.extend([
            "        <STATICVARIABLES>",
            f"          <SVCURRENTCOMPANY>{escape_xml(company_name)}</SVCURRENTCOMPANY>",
            "        </STATICVARIABLES>",
        ])
    lines.extend(["      </REQUESTDESC>", "      <REQUESTDATA>"])

    for cc_data in cost_centres.values():
        lines.extend([
            '        <TALLYMESSAGE xmlns:UDF="TallyUDF">',
            f'          <COSTCENTRE NAME="{escape_xml(cc_data["name"])}" ACTION="Create">',
            f'            <NAME>{escape_xml(cc_data["name"])}</NAME>',
            f'            <CATEGORY>{escape_xml(cc_data["category"] or "Primary Cost Category")}</CATEGORY>',
            "          </COSTCENTRE>",
            "        </TALLYMESSAGE>",
        ])

    if auto_create_ledgers:
        for cat_name in cost_categories:
            lines.extend([
                '        <TALLYMESSAGE xmlns:UDF="TallyUDF">',
                f'          <COSTCATEGORY NAME="{escape_xml(cat_name)}" ACTION="Create">',
                f'            <NAME>{escape_xml(cat_name)}</NAME>',
                "            <ALLOCATEREVENUE>Yes</ALLOCATEREVENUE>",
                "            <ALLOCATENONREVENUE>No</ALLOCATENONREVENUE>",
                "          </COSTCATEGORY>",
                "        </TALLYMESSAGE>",
            ])

        for p_name, p_data in parties.items():
            lines.extend([
                '        <TALLYMESSAGE xmlns:UDF="TallyUDF">',
                f'          <LEDGER NAME="{escape_xml(p_name)}" ACTION="Create">',
                f'            <NAME>{escape_xml(p_name)}</NAME>',
                "            <PARENT>Sundry Creditors</PARENT>",
                "            <ISBILLWISEON>Yes</ISBILLWISEON>",
                f'            <LEDSTATENAME>{escape_xml(p_data["stateName"] or "Gujarat")}</LEDSTATENAME>',
                "            <COUNTRYNAME>India</COUNTRYNAME>",
                f'            <GSTREGISTRATIONTYPE>{escape_xml(p_data["gstRegType"] or "Regular")}</GSTREGISTRATIONTYPE>',
            ])
            if p_data["gstin"]:
                lines.extend([
                    f'            <PARTYGSTIN>{escape_xml(p_data["gstin"])}</PARTYGSTIN>',
                    "            <LEDGSTREGDETAILS.LIST>",
                    "              <APPLICABLEFROM>20230401</APPLICABLEFROM>",
                    f'              <GSTREGISTRATIONTYPE>{escape_xml(p_data["gstRegType"] or "Regular")}</GSTREGISTRATIONTYPE>',
                    f'              <PLACEOFSUPPLY>{escape_xml(p_data["stateName"] or "Gujarat")}</PLACEOFSUPPLY>',
                    f'              <GSTIN>{escape_xml(p_data["gstin"])}</GSTIN>',
                    "            </LEDGSTREGDETAILS.LIST>",
                ])
            lines.extend(["          </LEDGER>", "        </TALLYMESSAGE>"])

        for exp in expense_ledgers:
            lines.extend([
                '        <TALLYMESSAGE xmlns:UDF="TallyUDF">',
                f'          <LEDGER NAME="{escape_xml(exp)}" ACTION="Create">',
                f'            <NAME>{escape_xml(exp)}</NAME>',
                "            <PARENT>Direct Expenses</PARENT>",
                "            <ISCOSTCENTRESON>Yes</ISCOSTCENTRESON>",
                "            <ISGSTAPPLICABLE>Yes</ISGSTAPPLICABLE>",
                "            <GSTTYPEOFSUPPLY>Services</GSTTYPEOFSUPPLY>",
                "            <GSTDETAILS.LIST>",
                "              <APPLICABLEFROM>20230401</APPLICABLEFROM>",
                "              <TAXABILITY>Taxable</TAXABILITY>",
                "              <GSTRATEDETAILS.LIST><GSTRATETYPE>Integrated Tax</GSTRATETYPE><GSTRATE>18</GSTRATE></GSTRATEDETAILS.LIST>",
                "              <GSTRATEDETAILS.LIST><GSTRATETYPE>Central Tax</GSTRATETYPE><GSTRATE>9</GSTRATE></GSTRATEDETAILS.LIST>",
                "              <GSTRATEDETAILS.LIST><GSTRATETYPE>State Tax</GSTRATETYPE><GSTRATE>9</GSTRATE></GSTRATEDETAILS.LIST>",
                "            </GSTDETAILS.LIST>",
                "          </LEDGER>",
                "        </TALLYMESSAGE>",
            ])

        for tax in tax_ledgers:
            lines.extend([
                '        <TALLYMESSAGE xmlns:UDF="TallyUDF">',
                f'          <LEDGER NAME="{escape_xml(tax)}" ACTION="Create">',
                f'            <NAME>{escape_xml(tax)}</NAME>',
                "            <PARENT>Duties &amp; Taxes</PARENT>",
                "            <TAXTYPE>GST</TAXTYPE>",
            ])
            if "IGST" in tax.upper():
                lines.append("            <GSTDUTYHEAD>Integrated Tax</GSTDUTYHEAD>")
            elif "CGST" in tax.upper():
                lines.append("            <GSTDUTYHEAD>Central Tax</GSTDUTYHEAD>")
            elif "SGST" in tax.upper():
                lines.append("            <GSTDUTYHEAD>State Tax</GSTDUTYHEAD>")
            lines.extend(["          </LEDGER>", "        </TALLYMESSAGE>"])

        lines.extend([
            '        <TALLYMESSAGE xmlns:UDF="TallyUDF">',
            '          <LEDGER NAME="Round Off" ACTION="Create">',
            "            <NAME>Round Off</NAME>",
            "            <PARENT>Indirect Expenses</PARENT>",
            "          </LEDGER>",
            "        </TALLYMESSAGE>",
        ])

        for tds in tds_ledgers:
            lines.extend([
                '        <TALLYMESSAGE xmlns:UDF="TallyUDF">',
                f'          <LEDGER NAME="{escape_xml(tds)}" ACTION="Create">',
                f'            <NAME>{escape_xml(tds)}</NAME>',
                "            <PARENT>Duties &amp; Taxes</PARENT>",
                "            <TAXTYPE>TDS</TAXTYPE>",
                "          </LEDGER>",
                "        </TALLYMESSAGE>",
            ])

    for v in all_vouchers:
        is_omr = company_name != "Demo Entry"
        vch_type = v.get("vouchertypename") or (v.get("metadata") or {}).get("vchtype")
        if not vch_type or vch_type == "Purchase":
            if is_omr:
                cc = ""
                for e in v.get("ledgerentries") or []:
                    cas = e.get("categoryallocations") or []
                    if cas and cas[0].get("costcentreallocations"):
                        cc = cas[0]["costcentreallocations"][0].get("name") or ""
                        break
                vch_type = "Purchase - Import" if re.match(r"^BE\b", cc, re.I) else "Purchase - Export"
            else:
                vch_type = "Purchase"

        party_key = v.get("partyledgername") or v.get("partyname") or ""
        fetched_party = party_details_map.get(party_key) or party_details_map.get(party_key.upper()) or {}
        party_mailing = fetched_party.get("mailingName") or v.get("partymailingname") or v.get("partyname") or v.get("partyledgername")
        st_name = fetched_party.get("state") or v.get("statename") or (get_state_from_gstin(v.get("partygstin"), "Gujarat") if v.get("partygstin") else "Gujarat")
        country = fetched_party.get("country") or v.get("countryofresidence") or "India"
        party_gstin = fetched_party.get("gstin") or v.get("partygstin") or ""
        is_interstate_vch = any("igst" in str(e.get("ledgername") or "").lower() for e in (v.get("ledgerentries") or []))
        party_reg_type = (
            fetched_party.get("gstRegType")
            or (v.get("gstregistrationtype") if v.get("gstregistrationtype") and v.get("gstregistrationtype") != "Regular" else None)
            or get_gst_registration_type(party_key, party_gstin, bool(v.get("isSez")), "interstate" if is_interstate_vch else "intrastate")
        )
        if not is_interstate_vch and party_reg_type == "Regular - SEZ":
            party_reg_type = "Regular"
        raw_addr = fetched_party.get("address") if fetched_party.get("address") else v.get("address")
        if isinstance(raw_addr, list):
            addr_lines = [str(x).strip() for x in raw_addr if str(x).strip()]
        elif isinstance(raw_addr, str) and raw_addr.strip():
            addr_lines = [s.strip() for s in re.split(r"\r?\n", raw_addr) if s.strip()]
        else:
            addr_lines = []

        lines.extend([
            '        <TALLYMESSAGE xmlns:UDF="TallyUDF">',
            f'          <VOUCHER VCHTYPE="{escape_xml(vch_type)}" ACTION="Create" OBJVIEW="Accounting Voucher View">',
            f'            <DATE>{v.get("date")}</DATE>',
            f'            <EFFECTIVEDATE>{escape_xml(v.get("effectivedate") or v.get("date"))}</EFFECTIVEDATE>',
            f'            <VOUCHERTYPENAME>{escape_xml(vch_type)}</VOUCHERTYPENAME>',
            f'            <VOUCHERNUMBER>{escape_xml(v.get("vouchernumber"))}</VOUCHERNUMBER>',
            f'            <REFERENCE>{escape_xml(v.get("reference"))}</REFERENCE>',
            f'            <REFERENCEDATE>{escape_xml(v.get("referencedate") or v.get("date"))}</REFERENCEDATE>',
            f'            <PARTYNAME>{escape_xml(v.get("partyname") or v.get("partyledgername"))}</PARTYNAME>',
            f'            <PARTYMAILINGNAME>{escape_xml(party_mailing)}</PARTYMAILINGNAME>',
            f'            <PARTYLEDGERNAME>{escape_xml(v.get("partyledgername"))}</PARTYLEDGERNAME>',
        ])
        if addr_lines:
            lines.append('            <ADDRESS.LIST TYPE="String">')
            lines.extend(f"              <ADDRESS>{escape_xml(l)}</ADDRESS>" for l in addr_lines)
            lines.append("            </ADDRESS.LIST>")
            lines.append('            <BASICBUYERADDRESS.LIST TYPE="String">')
            lines.extend(f"              <BASICBUYERADDRESS>{escape_xml(l)}</BASICBUYERADDRESS>" for l in addr_lines)
            lines.append("            </BASICBUYERADDRESS.LIST>")
            lines.append('            <CONSIGNEEADDRESS.LIST TYPE="String">')
            lines.extend(f"              <CONSIGNEEADDRESS>{escape_xml(l)}</CONSIGNEEADDRESS>" for l in addr_lines)
            lines.append("            </CONSIGNEEADDRESS.LIST>")

        lines.extend([
            f'            <STATENAME>{escape_xml(st_name)}</STATENAME>',
            f'            <COUNTRYOFRESIDENCE>{escape_xml(country)}</COUNTRYOFRESIDENCE>',
            f'            <PLACEOFSUPPLY>{escape_xml(v.get("placeofsupply") or st_name)}</PLACEOFSUPPLY>',
        ])
        if party_gstin:
            lines.append(f"            <PARTYGSTIN>{escape_xml(party_gstin)}</PARTYGSTIN>")
        lines.extend([
            f'            <GSTREGISTRATIONTYPE>{escape_xml(party_reg_type)}</GSTREGISTRATIONTYPE>',
            f'            <CONSIGNEENAME>{escape_xml(v.get("consigneename") or v.get("partyname") or v.get("partyledgername"))}</CONSIGNEENAME>',
            f'            <CONSIGNEEMAILINGNAME>{escape_xml(v.get("consigneemailingname") or party_mailing)}</CONSIGNEEMAILINGNAME>',
            f'            <CONSIGNEESTATENAME>{escape_xml(v.get("consigneestatename") or st_name)}</CONSIGNEESTATENAME>',
            f'            <CONSIGNEECOUNTRYNAME>{escape_xml(v.get("consigneecountryname") or country)}</CONSIGNEECOUNTRYNAME>',
        ])
        if v.get("consigneegstin") or party_gstin:
            lines.append(f'            <CONSIGNEEGSTIN>{escape_xml(v.get("consigneegstin") or party_gstin)}</CONSIGNEEGSTIN>')
        lines.extend([
            "            <ISINVOICE>Yes</ISINVOICE>",
            "            <PERSISTEDVIEW>Accounting Voucher View</PERSISTEDVIEW>",
            "            <ISBILLOFENTRYAPPLICABLE>No</ISBILLOFENTRYAPPLICABLE>",
            "            <ISSHIPPINGBILLAPPLICABLE>No</ISSHIPPINGBILLAPPLICABLE>",
            f'            <NARRATION>{escape_xml(v.get("narration"))}</NARRATION>',
        ])

        for entry in v.get("ledgerentries") or []:
            lines.extend([
                "            <ALLLEDGERENTRIES.LIST>",
                f'              <LEDGERNAME>{escape_xml(entry.get("ledgername"))}</LEDGERNAME>',
                f'              <ISDEEMEDPOSITIVE>{"Yes" if entry.get("isdeemedpositive") else "No"}</ISDEEMEDPOSITIVE>',
            ])
            if entry.get("ispartyledger"):
                lines.append("              <ISPARTYLEDGER>Yes</ISPARTYLEDGER>")
            lines.append(f'              <AMOUNT>{entry.get("amount")}</AMOUNT>')

            for bill in entry.get("billallocations") or []:
                lines.extend([
                    "              <BILLALLOCATIONS.LIST>",
                    f'                <NAME>{escape_xml(bill.get("name"))}</NAME>',
                    f'                <BILLTYPE>{escape_xml(bill.get("billtype") or "New Ref")}</BILLTYPE>',
                    f'                <AMOUNT>{bill.get("amount")}</AMOUNT>',
                    "              </BILLALLOCATIONS.LIST>",
                ])

            for cat in entry.get("categoryallocations") or []:
                xml_cat = cat.get("category") or "Primary Cost Category"
                if is_sps_comp and re.match(r"^export$", xml_cat, re.I):
                    xml_cat = "EXPORT"
                if is_sps_comp and re.match(r"^import$", xml_cat, re.I):
                    xml_cat = "IMPORT"
                lines.extend([
                    "              <CATEGORYALLOCATIONS.LIST>",
                    f'                <CATEGORY>{escape_xml(xml_cat)}</CATEGORY>',
                    f'                <ISDEEMEDPOSITIVE>{"Yes" if entry.get("isdeemedpositive") else "No"}</ISDEEMEDPOSITIVE>',
                ])
                for cc in cat.get("costcentreallocations") or []:
                    lines.extend([
                        "                <COSTCENTREALLOCATIONS.LIST>",
                        f'                  <NAME>{escape_xml(cc.get("name"))}</NAME>',
                        f'                  <AMOUNT>{cc.get("amount")}</AMOUNT>',
                        "                </COSTCENTREALLOCATIONS.LIST>",
                    ])
                lines.append("              </CATEGORYALLOCATIONS.LIST>")
            lines.append("            </ALLLEDGERENTRIES.LIST>")

        if v.get("attachedPdfPath"):
            pdf_file_name = v.get("attachedPdfName") or re.split(r"[/\\]", v["attachedPdfPath"])[-1] or "invoice.pdf"
            doc_desc = v.get("vouchernumber") or pdf_file_name
            lines.extend([
                '            <UDF:STKIDOCSAGGR.LIST DESC="`STKIDocsAggr`" INDEX="5336">',
                '              <UDF:DOCS_FILENAME.LIST DESC="`Docs_FileName`" ISLIST="YES" TYPE="String" INDEX="5320">',
                f'                <UDF:DOCS_FILENAME DESC="`Docs_FileName`">{escape_xml(pdf_file_name)}</UDF:DOCS_FILENAME>',
                "              </UDF:DOCS_FILENAME.LIST>",
                '              <UDF:STKIDOCSNAME.LIST DESC="`STKIDocsName`" ISLIST="YES" TYPE="String" INDEX="5335">',
                f'                <UDF:STKIDOCSNAME DESC="`STKIDocsName`">{escape_xml(doc_desc)}</UDF:STKIDOCSNAME>',
                "              </UDF:STKIDOCSNAME.LIST>",
                '              <UDF:STKIDOCS1.LIST DESC="`STKIDocs1`" ISLIST="YES" TYPE="String" INDEX="5337">',
                f'                <UDF:STKIDOCS1 DESC="`STKIDocs1`">{escape_xml(v["attachedPdfPath"])}</UDF:STKIDOCS1>',
                "              </UDF:STKIDOCS1.LIST>",
                "            </UDF:STKIDOCSAGGR.LIST>",
                '            <UDF:DMS_LDOCENABLE.LIST DESC="`DMS_LDocEnable`" ISLIST="YES" TYPE="Logical" INDEX="5357">',
                '              <UDF:DMS_LDOCENABLE DESC="`DMS_LDocEnable`">Yes</UDF:DMS_LDOCENABLE>',
                "            </UDF:DMS_LDOCENABLE.LIST>",
            ])

        lines.extend(["          </VOUCHER>", "        </TALLYMESSAGE>"])

    lines.extend([
        "      </REQUESTDATA>",
        "    </IMPORTDATA>",
        "  </BODY>",
        "</ENVELOPE>",
        "",
    ])
    return "\n".join(lines)
