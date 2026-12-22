"""Universal Smart Bill Extractor Engine for Indian Logistics GST Invoices."""

from __future__ import annotations

import time
from dataclasses import dataclass, field
from datetime import date as dt_date
from decimal import Decimal, ROUND_HALF_UP
from typing import Any, Callable

import regex as re


def _round_currency(value: float) -> float:
    return float(Decimal(str(value or 0.0)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP))


def is_demo_entry_company(company_name: str | None) -> bool:
    if not company_name or not isinstance(company_name, str):
        return False
    return company_name.strip().lower() == "demo entry"


def _classify_demo(description: str | None) -> str:
    if not description or not isinstance(description, str):
        return "CFS Charges"
    desc = description.lower()

    if any(k in desc for k in ("rent", "ware house", "warehouse", "storage", "demurrage", "detention")):
        return "Storage Charges"
    if any(k in desc for k in ("transport", "freight", "cartage", "haulage", "trucking", "ocean")):
        return "Transportation Charges"
    if any(k in desc for k in ("lift on", "lift off", "empty", "lo-lo", "lolo", "off-loading", "offloading", "empty pickup")):
        return "Empty Container Charges"
    if any(
        k in desc
        for k in (
            "handling", "movement", "buf", "thc", "labor", "labour", "loading",
            "stuffing", "destuff", "weighment", "forklift", "rfid", "lashing",
            "chocking", "light dues", "anchorage", "shipping line", "line charges", "do fee",
        )
    ):
        return "Handling Charges"
    return "CFS Charges"


def _classify_omr(description: str | None) -> str:
    if not description or not isinstance(description, str):
        return "CFS Charges  18%"
    desc = re.sub(r"\s+", " ", description.lower()).strip()

    if any(k in desc for k in ("lift on", "lift off", "lifton", "liftoff", "empty", "lo-lo", "empty pickup")) or re.search(r"\bmty\b", desc) or ("lolo" in desc and "domestic" not in desc):
        return "Empty Container Lift On/off Expenses 18%"
    if any(k in desc for k in ("ground rent", "gr. rent", "gr rent", "grd rent", "ware house", "warehouse", "storage", "demurrage")):
        return "Storage & Warehouse Charges  18%"
    if (
        any(k in desc for k in ("port entry", "entry fee", "gate entry", "scanning", "destuff", "de-stuff"))
        or re.search(r"\b(?:h\s*(?:&|and)\s*t|handling\s*(?:&|and)\s*transportation)\b.*\bloaded\b", desc, re.I)
    ):
        return "CFS Charges  18%"
    if (
        "transport" not in desc
        and not re.search(r"\bh\s*&\s*t\b", desc, re.I)
        and any(k in desc for k in ("cfs", "dpd", "fuel", "survey", "custom examination", "customs examination", "exp-custom", "customs exam", "examination", "cargo handling", "container handling"))
    ):
        return "CFS Charges  18%"
    if "fumigat" in desc or re.search(r"\bfumi\b|\bpest\b|\(mbr\)", desc, re.I):
        return "Fumigation Charges 18%"
    if any(k in desc for k in ("lashing", "chocking", "choking", "wooden beam", "pine wooden", "dunnage", "danage")):
        return "LASHING & CHOCKING EXP 18%"
    if "light dues" in desc or "lightdues" in desc:
        return "Light Dues Expenses 18%"
    if "ocean freight" in desc or ("ocean" in desc and "freight" in desc):
        return "Ocean Freight Charges 5%"
    if "anchorage" in desc or "port anchorage" in desc:
        return "PORT ANCHORAGE  CHARGES 18%"
    if any(k in desc for k in ("professional", "technical service")):
        return "Professional Fees and Technical Services 18%"
    if any(k in desc for k in ("amendment", "s/b", "shipping bill")):
        return "S/B Amendment  Expenses 18%"
    if any(k in desc for k in ("shipping line", "line charges", "do fee", "delivery order")):
        return "Shipping Line Charges 18%"
    if "buffer" in desc:
        return "CFS Charges  18%"
    if (
        (
            "handling and transportation" in desc
            or "handling & transportation" in desc
            or (
                any(k in desc for k in ("transport", "detention", "freight", "cartage", "haulage", "trucking", "roadlines", "996511"))
                and not re.search(r"\bh\s*&\s*t\b|handling", desc, re.I)
            )
        )
        and not re.search(r"cfs\s*stuffed|\bloaded\b|scanning|destuff|\bbuffer\b", desc, re.I)
    ):
        return "TRANSPORTATION EXPENSES 18%"
    if (
        re.search(r"\bh\s*&\s*t\b", desc, re.I)
        or any(
            k in desc
            for k in (
                "handling", "movement", "buf", "thc", "hydra", "labor",
                "labour", "loading", "stuffing", "weighment", "forklift", "rfid",
            )
        )
    ):
        return "Handling Charges 18%"
    return "CFS Charges  18%"


_SPS_ALLOWED_CATEGORIES = {
    "CFS Charges  18%",
    "Cargo Handling Charges 18%",
    "Empty Container Lift On/off Expenses 18%",
    "Fumigation Charges 18%",
    "Lashing & Chocking Expenses 18%",
    "Ocean Freight Expenses 5%",
    "Shipping Line Charges 18%",
    "Storage & Warehouse Charges  18%",
    "Transportation Exp. 18%",
    "Transportation Charges - RCM",
    "Weightment Charges 18%",
}


def _classify_sps(description: str | None) -> str:
    d = re.sub(r"\s+", " ", str(description or "").lower()).strip()
    if "cargo handling" in d and "hydra" not in d and "labour" not in d and "labor" not in d:
        return "Cargo Handling Charges 18%"
    base = _classify_omr(description)
    if base == "CFS Charges  18%":
        return "CFS Charges  18%"
    if base == "TRANSPORTATION EXPENSES 18%":
        return "Transportation Exp. 18%"
    if base == "Storage & Warehouse Charges  18%":
        return "Storage & Warehouse Charges  18%"
    if base == "LASHING & CHOCKING EXP 18%":
        return "Lashing & Chocking Expenses 18%"
    if base == "Ocean Freight Charges 5%":
        return "Ocean Freight Expenses 5%"
    if base == "Handling Charges 18%":
        return "CFS Charges  18%"
    if base in _SPS_ALLOWED_CATEGORIES:
        return base
    return "CFS Charges  18%"


@dataclass
class CompanyProfile:
    name: str
    default_party_adani: str
    charge_categories: list[str]
    default_category: str
    igst_ledger: str
    cgst_ledger: str
    sgst_ledger: str
    round_off_ledger: str
    tds_194c_ledger: str
    tds_194i_ledger: str
    classify: Callable[[str | None], str]
    export_category: str = "Export"
    import_category: str = "Import"


DEMO_ENTRY_PROFILE = CompanyProfile(
    name="Demo Entry",
    default_party_adani="ADANI PORTS AND SPECIAL ECONOMIC ZONE LTD",
    charge_categories=[
        "CFS Charges",
        "Empty Container Charges",
        "Handling Charges",
        "Transportation Charges",
        "Storage Charges",
        "Purchase Account",
    ],
    default_category="CFS Charges",
    igst_ledger="IGST",
    cgst_ledger="CGST",
    sgst_ledger="SGST",
    round_off_ledger="Round Off",
    tds_194c_ledger="TDS on Contractors - 194C",
    tds_194i_ledger="TDS Ledger",
    classify=_classify_demo,
    export_category="Primary Cost Category",
    import_category="Primary Cost Category",
)

OMR_SHIPPING_PROFILE = CompanyProfile(
    name="OMR SHIPPING INDIA PRIVATE LIMITED - 26-27",
    default_party_adani="ADANI PORTS AND SEZ  LTD - EXIM YARD",
    export_category="Export",
    import_category="Import",
    charge_categories=[
        "CFS Charges  18%",
        "Empty Container Lift On/off Expenses 18%",
        "Handling Charges 18%",
        "TRANSPORTATION EXPENSES 18%",
        "Storage & Warehouse Charges  18%",
        "LASHING & CHOCKING EXP 18%",
        "Light Dues Expenses 18%",
        "Ocean Freight Charges 5%",
        "PORT ANCHORAGE  CHARGES 18%",
        "Professional Fees and Technical Services 18%",
        "S/B Amendment  Expenses 18%",
        "Shipping Line Charges 18%",
    ],
    default_category="CFS Charges  18%",
    igst_ledger="Input IGST",
    cgst_ledger="Input CGST",
    sgst_ledger="Input SGST",
    round_off_ledger="ROUND OFF",
    tds_194c_ledger="Tds on Contractor/sub Contractor - 94C",
    tds_194i_ledger="Tds on Section  194I - 10%",
    classify=_classify_omr,
)

SPS_SHIPPING_PROFILE = CompanyProfile(
    name="SHREE PARVATHY SHIPPING -26-27",
    default_party_adani="ADANI PORTS AND SEZ  LTD,(EXIM YARD MUNDRA)",
    export_category="EXPORT",
    import_category="IMPORT",
    charge_categories=[
        "CFS Charges  18%",
        "Cargo Handling Charges 18%",
        "Empty Container Lift On/off Expenses 18%",
        "Fumigation Charges 18%",
        "Lashing & Chocking Expenses 18%",
        "Ocean Freight Expenses 5%",
        "Storage & Warehouse Charges  18%",
        "Shipping Line Charges 18%",
        "Transportation Exp. 18%",
        "Transportation Charges - RCM",
        "Weightment Charges 18%",
    ],
    default_category="CFS Charges  18%",
    igst_ledger="Input IGST",
    cgst_ledger="Input CGST",
    sgst_ledger="Input SGST",
    round_off_ledger="ROUND OFF",
    tds_194c_ledger="Tds on Contractor/sub Contractor - 94C",
    tds_194i_ledger="Tds Section 194I - 10%",
    classify=_classify_sps,
)


def get_company_ledger_profile(company_name: str | None) -> CompanyProfile:
    if is_demo_entry_company(company_name):
        return DEMO_ENTRY_PROFILE
    if re.search(r"SHREE\s*PARVATHY|SPS", str(company_name or ""), re.I):
        return SPS_SHIPPING_PROFILE
    return OMR_SHIPPING_PROFILE


def get_charge_categories_for_company(company_name: str | None) -> list[str]:
    return get_company_ledger_profile(company_name).charge_categories


CHARGE_CATEGORIES = OMR_SHIPPING_PROFILE.charge_categories

CUSTOMER_GSTINS = {
    "24ADHFS8649F1ZQ",  # Shree Parvathy Shipping
    "24AABCO9887F1Z2",  # OMR Shipping India Pvt Ltd
}

KNOWN_VENDORS = [
    {
        "name": "ADANI PORTS AND SEZ LTD",
        "omrName": "ADANI PORTS AND SEZ  LTD - EXIM YARD",
        "spsName": "ADANI PORTS AND SEZ  LTD,(EXIM YARD MUNDRA)",
        "pattern": re.compile(r"ADANI\s*PORTS", re.I),
        "gstin": "24AAACG7917K1ZH",
        "defaultCategory": "CFS Charges",
    },
    {
        "name": "HIND TERMINALS PRIVATE LIMITED",
        "omrName": "HIND TERMINALS PRIVATE LIMITED",
        "spsName": "HIND CFS - HAZIRA",
        "pattern": re.compile(r"HIND\s*TERMINALS?", re.I),
        "gstin": "24AABCH4778A1ZV",
        "defaultCategory": "Handling Charges",
    },
    {
        "name": "Allcargo Terminals Limited  (GJ)",
        "omrName": "Allcargo Terminals Limited  (GJ)",
        "spsName": "Allcargo Terminals Limited- CFS",
        "pattern": re.compile(r"ALLCARGO\s*TERMINALS", re.I),
        "gstin": "24AAHCT1583D1ZI",
        "defaultCategory": "Handling Charges",
    },
    {
        "name": "ASHUTOSH CONTAINER SERVICES PRIVATE LIMITED",
        "omrName": "ASHUTOSH CONTAINER SERVICES PRIVATE LIMITED",
        "spsName": "ASHUTOSH CONTAINER SERVICES PVT LTD",
        "pattern": re.compile(r"ASHUTOSH\s*CONTAINER", re.I),
        "gstin": "24AAFCA4072Q1ZE",
        "defaultCategory": "Handling Charges",
    },
    {
        "name": "EMPEZAR LOGISTICS PVT LTD",
        "omrName": "EMPEZAR LOGISTICS PVT LTD",
        "spsName": "EMPEZAR LOGISTICS PVT LTD - CFS",
        "pattern": re.compile(r"EMPEZAR\s*LOGISTICS", re.I),
        "gstin": "24AABCE9016E1Z1",
        "defaultCategory": "Empty Container Charges",
    },
    {
        "name": "SEABIRD MARINE SERVICES PVT LTD( HAZIRA)",
        "omrName": "SEABIRD MARINE SERVICES PVT LTD( HAZIRA)",
        "spsName": "SEABIRD MARINE SERVICES PVT LTD( HAZIRA)",
        "pattern": re.compile(r"SEABIRD\s*MARINE\s*SERVICES\s*PVT\.?\s*LTD(?!\s*\(GUJ)", re.I),
        "gstin": "24AACCS9869C1Z5",
        "defaultCategory": "CFS Charges",
    },
    {
        "name": "SEABIRD MARINE SERVICES (GUJARAT) PVT LTD",
        "omrName": "SEABIRD MARINE SERVICES (GUJARAT) PVT LTD",
        "spsName": "SEABIRD MARINE SERVICES (GUJ) PVT LTD",
        "pattern": re.compile(r"SEABIRD\s*MARINE", re.I),
        "gstin": "24AAYCS1153M1ZT",
        "defaultCategory": "CFS Charges",
    },
    {
        "name": "TRANSWORLD TERMINALS PRIVATE LTD.(UNIT 2)",
        "omrName": "TRANSWORLD TERMINALS PRIVATE LIMITED (UNIT-2)",
        "spsName": "TRANSWORLD TERMINALS PRIVATE LTD.(UNIT 2)",
        "pattern": re.compile(r"TRANSWORLD\s*TERMINALS", re.I),
        "gstin": "",
        "defaultCategory": "Empty Container Charges",
    },
    {
        "name": "ASHTAVINAYAK ENTERPRISE",
        "omrName": "ASHTAVINAYAK ENTERPRISES",
        "spsName": "ASHTAVINAYAK ENTERPRISE",
        "pattern": re.compile(r"ASHTAVINAYAK\s*ENTERPRISES?", re.I),
        "gstin": "",
        "defaultCategory": "Empty Container Charges",
    },
    {
        "name": "MUNDRA INTERNATIONAL CONT TERMINAL PVT LTD- CFS/LOL",
        "omrName": "MUNDRA INTERNATIONAL CONTAINER TERMINAL PVT LTD",
        "spsName": "MUNDRA INTERNATIONAL CONT TERMINAL PVT LTD- CFS/LOL",
        "pattern": re.compile(r"MUNDRA\s*INTERNATIONAL\s*CONT(?:AINER)?\s*TERMINAL", re.I),
        "gstin": "24AADCA0917C1ZF",
        "defaultCategory": "CFS Charges",
    },
    {
        "name": "MANSHI ENTERPRISE",
        "omrName": "MANSHI ENTERPRISE",
        "spsName": "MANSHI ENTERPRISE",
        "pattern": re.compile(r"MANSHI\s*ENTERPRISE", re.I),
        "gstin": "24PZKPS4483P1Z1",
        "defaultCategory": "Lashing & Chocking Expenses 18%",
    },
    {
        "name": "ROHMAN EXIM SOLUTION PRIVATE LIMITED- Cr",
        "omrName": "Rohman Exim Solution Private Limited",
        "spsName": "ROHMAN EXIM SOLUTION PRIVATE LIMITED- Cr",
        "pattern": re.compile(r"ROHMAN\s*EXIM|\bREPL\b", re.I),
        "gstin": "27AAPCR0302N1Z6",
        "defaultCategory": "CFS Charges",
    },
    {
        "name": "LAND MARK CFS PVT LTD",
        "omrName": "LAND MARK CFS PVT LTD / EMPTY / LOLO",
        "spsName": "LAND MARK CFS PVT LTD- CFS",
        "pattern": re.compile(r"LAND\s*MARK\s*CFS", re.I),
        "gstin": "24AACCL9226C1ZT",
        "defaultCategory": "Handling Charges",
    },
    {
        "name": "SHUBHAM NEWPORT LLP",
        "omrName": "SHUBHAM NEWPORT LLP",
        "spsName": "SHUBHAM NEWPORT LLP",
        "pattern": re.compile(r"SHUBHAM\s*NEWPORT", re.I),
        "gstin": "24AFBFS0251D1ZM",
        "defaultCategory": "Empty Container Charges",
    },
    {
        "name": "VEER AADHAR LOGISTICS-BHARAT DAYALAL",
        "omrName": "VEER AADHAR LOGISTICS",
        "spsName": "VEER AADHAR LOGISTICS-BHARAT DAYALAL",
        "pattern": re.compile(r"VEER\s*AADHAR\s*LOGISTICS", re.I),
        "gstin": "",
        "defaultCategory": "Transportation Charges",
    },
    {
        "name": "DEENDAYAL PORT AUTHORITY",
        "omrName": "DEENDAYAL PORT AUTHORITY",
        "spsName": "DEENDAYAL PORT AUTHORITY",
        "pattern": re.compile(r"DEENDAYAL\s*PORT\s*(?:AUTHORITY|TRUST)", re.I),
        "gstin": "24AAALK0046N1Z6",
        "defaultCategory": "Cargo Handling Charges 18%",
    },
    {
        "name": "SAFE PEST MANAGEMENT PVT LTD.,",
        "omrName": "SAFE PEST MANAGEMENT PRIVATE LIMITED",
        "spsName": "SAFE PEST MANAGEMENT PVT LTD.,",
        "pattern": re.compile(r"SAFE\s*PEST\s*MANAGEMENT", re.I),
        "gstin": "24AAZCS0448Q1ZG",
        "defaultCategory": "Fumigation Charges 18%",
    },
    {
        "name": "CONTRANS LOGISTIC PVT LTD",
        "omrName": "CONTRANS LOGISTIC PVT LTD",
        "spsName": "CONTRANS LOGISTIC PVT LTD",
        "pattern": re.compile(r"CONTRANS\s*LOGISTICS?", re.I),
        "gstin": "24AACCB9952D1ZS",
        "defaultCategory": "CFS Charges",
    },
    {
        "name": "NAISHA EMPTY PARK PVT LTD",
        "omrName": "NAISHA EMPTY PARK PVT LTD",
        "spsName": "Naisha Empty Park Pvt Ltd",
        "pattern": re.compile(r"NAISHA\s*EMPTY\s*PARK", re.I),
        "gstin": "24AAHCN1060F1ZW",
        "defaultCategory": "Empty Container Charges",
    },
    {
        "name": "Jwc Logistics Park Pvt. Ltd.",
        "omrName": "Jwc Logistics Park Pvt. Ltd",
        "spsName": "Jwc Logistics Park Pvt. Ltd",
        "pattern": re.compile(r"JWC\s*LOGISTICS", re.I),
        "gstin": "27AABCJ4231E1ZZ",
        "defaultCategory": "Handling Charges",
    },
    {
        "name": "SAMVEDA LOGISTICS RESOURCES",
        "omrName": "SAMVEDA LOGISTICS RESOURCES",
        "spsName": "SAMVEDA LOGISTICS RESOURCES",
        "pattern": re.compile(r"SAMVEDA\s*LOGISTICS", re.I),
        "gstin": "24AMBPB4561A1ZW",
        "defaultCategory": "Empty Container Charges",
    },
    {
        "name": "STARTEX CONTAINER SERVICES LLP",
        "omrName": "STARTEX CONTAINER SERVICES LLP",
        "spsName": "STARTEX CONTAINER SERVICES LLP",
        "pattern": re.compile(r"STARTEX\s*CONTAINER", re.I),
        "gstin": "24AECFS3928P1ZK",
        "defaultCategory": "Empty Container Charges",
    },
    {
        "name": "Matchlog Solutions Private Limited",
        "omrName": "MATCHLOG SOLUTIONS PRIVATE LIMITED",
        "spsName": "MATCHLOG SOLUTIONS PRIVATE LIMITED",
        "pattern": re.compile(r"Matchlog\s*Solutions|Mikita\s*Shah", re.I),
        "gstin": "24AAMCM8137B1ZK",
        "defaultCategory": "Empty Container Charges",
    },
    {
        "name": "SAURASHTRA FREIGHT PVT LTD",
        "omrName": "SAURASHTRA FREIGHT PVT LTD",
        "spsName": "SAURASHTRA FREIGHT PVT LTD CFS/LOLO- 10/01/2024",
        "pattern": re.compile(r"SAURASHTRA\s*FREIGHT", re.I),
        "gstin": "24AAYCS0293C1Z7",
        "defaultCategory": "CFS Charges",
    },
    {
        "name": "Sri Sai Logistics and Shipping",
        "omrName": "Sri Sai Logistics and Shipping",
        "spsName": "SRI SAI LOGISTICS AND SHIPPING",
        "pattern": re.compile(r"SRI\s*SAI\s*LOGISTICS", re.I),
        "gstin": "24ACPFS8200D1Z9",
        "defaultCategory": "Empty Container Charges",
    },
    {
        "name": "CONTAINER CORPORATION OF INDIA LTD",
        "omrName": "CONTAINER CORPORATION OF INDIA LTD",
        "spsName": "CONTAINER CORPORATION OF  INDIA",
        "pattern": re.compile(r"CONTAINER\s*CORPORATION\s*OF\s*INDIA|CONCOR", re.I),
        "gstin": "24AAACC1205A1ZT",
        "defaultCategory": "CFS Charges",
    },
    {
        "name": "The Shipping Corporation of India",
        "omrName": "The Shipping Corporation of India",
        "spsName": "The Shipping Corporation of India",
        "pattern": re.compile(r"SHIPPING\s*CORPORATION\s*OF\s*INDIA", re.I),
        "gstin": "24AACCS9869C1Z5",
        "defaultCategory": "CFS Charges",
    },
]


def _to_float(val: Any, default: float = 0.0) -> float:
    try:
        if val is None or val == "":
            return default
        return float(str(val).replace(",", "").strip())
    except (ValueError, TypeError):
        return default


def _round_half_up(val: float) -> int:
    """Match JS Math.round for non-negative numbers."""
    return int(val + 0.5) if val >= 0 else -int(-val + 0.5)


def classify_charge(description: str | None, company_name: str = "OMR SHIPPING DEMO") -> str:
    return get_company_ledger_profile(company_name).classify(description)


def consolidate_charges(charges_list: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if not charges_list or not isinstance(charges_list, list):
        return []

    grouped: dict[str, dict[str, Any]] = {}
    for idx, ch in enumerate(charges_list):
        amt = _to_float(ch.get("amount"))
        if amt <= 0:
            continue
        ledger = ch.get("ledgerName") or ch.get("category") or "CFS Charges"
        category = ch.get("category") or ledger
        desc = str(ch.get("description") or "").strip()

        if ledger not in grouped:
            grouped[ledger] = {
                "id": ch.get("id") or f"ch-{int(time.time() * 1000)}-{idx}",
                "category": category,
                "ledgerName": ledger,
                "amount": round(amt, 2),
                "descriptions": [desc] if desc else [],
            }
        else:
            existing = grouped[ledger]
            existing["amount"] = round(existing["amount"] + amt, 2)
            if desc and desc not in existing["descriptions"]:
                existing["descriptions"].append(desc)

    result = []
    for g in grouped.values():
        result.append({
            "id": g["id"],
            "category": g["category"],
            "ledgerName": g["ledgerName"],
            "amount": g["amount"],
            "description": ", ".join(g["descriptions"]) if g["descriptions"] else g["ledgerName"],
        })
    return result


def calculate_voucher_financials(voucher: dict[str, Any]) -> dict[str, Any]:
    if not voucher:
        return voucher

    charges = voucher.get("charges") or []
    if isinstance(charges, list) and len(charges) > 0:
        taxable = round(sum(_to_float(c.get("amount")) for c in charges), 2)
    else:
        taxable = _to_float(voucher.get("taxableAmount"))

    gst_rate = _to_float(voucher.get("gstRate"), 18.0)
    is_interstate = voucher.get("gstType") == "interstate"

    if isinstance(charges, list) and len(charges) > 0:
        raw_total_tax = 0.0
        for c in charges:
            amt = _to_float(c.get("amount"))
            ledger_name = str(c.get("ledgerName") or "")
            rate = gst_rate
            if "5%" in ledger_name:
                rate = 5.0
            elif "12%" in ledger_name:
                rate = 12.0
            elif "28%" in ledger_name:
                rate = 28.0
            elif "0%" in ledger_name:
                rate = 0.0
            elif c.get("rate") is not None and c.get("rate") != "":
                rate = _to_float(c.get("rate"), gst_rate)
            raw_total_tax += (amt * rate) / 100.0
        total_tax = _round_currency(raw_total_tax)
    else:
        raw_total_tax = (taxable * gst_rate) / 100.0
        total_tax = _round_currency(raw_total_tax)

    if voucher.get("manualTaxOverride"):
        if is_interstate:
            igst_amount = _round_currency(_to_float(voucher.get("igstAmount")))
            cgst_amount = 0.0
            sgst_amount = 0.0
        else:
            cgst_amount = _round_currency(_to_float(voucher.get("cgstAmount")))
            sgst_amount = _round_currency(_to_float(voucher.get("sgstAmount")))
            igst_amount = 0.0
    elif is_interstate:
        igst_amount = total_tax
        cgst_amount = 0.0
        sgst_amount = 0.0
    else:
        cgst_amount = _round_currency(raw_total_tax / 2.0)
        sgst_amount = cgst_amount
        igst_amount = 0.0

    tax_debit_sum = igst_amount if is_interstate else _round_currency(cgst_amount + sgst_amount)
    round_off = _to_float(voucher.get("roundOff"))
    total_amount = _round_currency(taxable + tax_debit_sum + round_off)

    has_tds = bool(voucher.get("hasTds"))
    storage_taxable = 0.0
    contractor_taxable = 0.0

    if isinstance(charges, list) and len(charges) > 0:
        for c in charges:
            amt = _to_float(c.get("amount"))
            label = str(c.get("ledgerName") or c.get("category") or c.get("description") or "")
            if re.search(r"storage|warehouse|rent|demurrage|detention", label, re.I):
                storage_taxable += amt
            else:
                contractor_taxable += amt
    else:
        if re.search(r"storage|warehouse|rent", str(voucher.get("purchaseLedger") or ""), re.I):
            storage_taxable = taxable
        else:
            contractor_taxable = taxable

    storage_taxable = round(storage_taxable, 2)
    contractor_taxable = round(contractor_taxable, 2)

    explicit_section = voucher.get("tdsSectionOverride") or ""
    if explicit_section == "194C-IND":
        rate_194c = 1.0
        tds_194c = _round_half_up((taxable * rate_194c) / 100.0) if (has_tds and taxable > 0) else 0
        tds_194i = 0
        tds_section = "194C-IND"
        tds_rate = 1
    elif explicit_section == "194I":
        tds_194c = 0
        tds_194i = _round_half_up((taxable * 10.0) / 100.0) if (has_tds and taxable > 0) else 0
        tds_section = "194I"
        tds_rate = 10
    elif explicit_section == "194J":
        tds_194c = _round_half_up((taxable * 2.0) / 100.0) if (has_tds and taxable > 0) else 0
        tds_194i = 0
        tds_section = "194J"
        tds_rate = 2
    else:
        tds_194c = _round_half_up((contractor_taxable * 2.0) / 100.0) if (has_tds and contractor_taxable > 0) else 0
        tds_194i = _round_half_up((storage_taxable * 10.0) / 100.0) if (has_tds and storage_taxable > 0) else 0
        tds_section = "194C"
        if storage_taxable > 0 and contractor_taxable > 0:
            tds_section = "194C & 194I"
        elif storage_taxable > 0:
            tds_section = "194I"
        tds_rate = 10 if (storage_taxable > 0 and contractor_taxable == 0) else 2

    tds_amount = int(tds_194c + tds_194i)
    net_supplier_payable = round(total_amount - tds_amount, 2)

    updated = dict(voucher)
    updated.update({
        "taxableAmount": taxable,
        "gstRate": gst_rate,
        "totalAmount": total_amount,
        "cgstAmount": cgst_amount,
        "sgstAmount": sgst_amount,
        "igstAmount": igst_amount,
        "hasTds": has_tds,
        "tdsSection": tds_section,
        "tdsRate": tds_rate,
        "tdsAmount": tds_amount,
        "tds194CAmount": tds_194c,
        "tds194IAmount": tds_194i,
        "storageTaxable": storage_taxable,
        "contractorTaxable": contractor_taxable,
        "netSupplierPayable": net_supplier_payable,
    })
    return updated


def get_blank_voucher(company_name: str = "OMR SHIPPING DEMO") -> dict[str, Any]:
    profile = get_company_ledger_profile(company_name)
    is_demo = is_demo_entry_company(company_name)
    return {
        "id": f"new-{int(time.time() * 1000)}",
        "partyName": profile.default_party_adani,
        "partyLedgerName": profile.default_party_adani,
        "invoiceNumber": "",
        "date": dt_date.today().isoformat(),
        "isEducationalMode": False,
        "voucherType": "Purchase" if is_demo else "Purchase - Export",
        "purchaseLedger": profile.default_category,
        "charges": [
            {
                "id": "ch-1",
                "description": profile.default_category,
                "category": profile.default_category,
                "ledgerName": profile.default_category,
                "amount": 0.0,
            }
        ],
        "hasTds": True,
        "tdsMode": "in_purchase",
        "tdsSection": "194C",
        "tdsRate": 2,
        "tdsLedger": profile.tds_194c_ledger,
        "tds194CLedger": profile.tds_194c_ledger,
        "tds194ILedger": profile.tds_194i_ledger,
        "tdsAmount": 0,
        "hasCostCentre": True,
        "costCategory": "Primary Cost Category" if is_demo else profile.export_category,
        "costCentreName": "0",
        "gstType": "interstate",
        "gstRate": 18,
        "taxableAmount": 0.0,
        "cgstLedger": profile.cgst_ledger,
        "cgstAmount": 0.0,
        "sgstLedger": profile.sgst_ledger,
        "sgstAmount": 0.0,
        "igstLedger": profile.igst_ledger,
        "igstAmount": 0.0,
        "roundOff": 0.0,
        "roundOffLedger": profile.round_off_ledger,
        "totalAmount": 0.0,
        "billType": "New Ref",
        "narration": "",
        "gstin": "",
        "isSez": False,
    }


def adapt_voucher_to_company(voucher: dict[str, Any], company_name: str, preserve_existing_ledgers: bool = False) -> dict[str, Any]:
    if not voucher:
        return voucher
    profile = get_company_ledger_profile(company_name)
    party_name = str(voucher.get("partyName") or "")
    party_ledger = str(voucher.get("partyLedgerName") or "")
    if re.search(r"ADANI", party_name, re.I) or re.search(r"ADANI\s*PORTS", party_ledger, re.I):
        party_name = profile.default_party_adani
        party_ledger = profile.default_party_adani

    inv_no = str(voucher.get("invoiceNumber") or "").strip()
    if re.match(r"^REPL\b", inv_no, re.I) or re.search(r"ROHMAN\s*EXIM", party_name, re.I):
        rohman_name = "ROHMAN EXIM SOLUTION PRIVATE LIMITED- Cr" if profile is SPS_SHIPPING_PROFILE else "Rohman Exim Solution Private Limited"
        party_name = rohman_name
        party_ledger = rohman_name

    updated_charges = []
    for ch in voucher.get("charges") or []:
        existing_l = str(ch.get("ledgerName") or ch.get("category") or "").strip()
        raw_desc = str(ch.get("description") or existing_l)
        new_cat = existing_l if (preserve_existing_ledgers and existing_l) else profile.classify(raw_desc)
        c_copy = dict(ch)
        c_copy["category"] = new_cat
        c_copy["ledgerName"] = new_cat
        updated_charges.append(c_copy)

    # Hind Terminals (SPS): select exact Tally party ledger based on charge type & invoice series
    is_hind = bool(re.search(r"HIND\s*(?:TERMINALS?|CFS)", party_name, re.I) or re.search(r"HIND\s*(?:TERMINALS?|CFS)", party_ledger, re.I))
    inv_no = str(voucher.get("invoiceNumber") or "").strip()
    is_m_mi_series = bool(re.match(r"^\s*M2?\s*/\s*MI\b", inv_no, re.I) or re.search(r"\bM2?/MI\b", inv_no, re.I))
    if is_hind and profile is SPS_SHIPPING_PROFILE and updated_charges:
        cats = [str(c.get("ledgerName") or "").lower() for c in updated_charges]
        descs = [str(c.get("description") or "").lower() for c in updated_charges]
        is_single_weightment = (
            len(updated_charges) == 1
            and is_m_mi_series
            and (
                bool(re.search(r"\bweigh?tment\s+charges\b", descs[0], re.I))
                or "weightment" in cats[0]
            )
        )
        if is_single_weightment:
            updated_charges[0]["category"] = "Weightment Charges 18%"
            updated_charges[0]["ledgerName"] = "Weightment Charges 18%"
            party_name = "HIND TERMINAL PVT LTD - WEIGHMENT"
            party_ledger = "HIND TERMINAL PVT LTD - WEIGHMENT"
        elif all("empty" in c or "lift" in c for c in cats):
            party_name = "HIND TERMINAL PVT LTD - EXPORT/IMPORT/EMPTY -CR"
            party_ledger = "HIND TERMINAL PVT LTD - EXPORT/IMPORT/EMPTY -CR"
        elif all("cfs" in c for c in cats):
            party_name = "HIND CFS - HAZIRA"
            party_ledger = "HIND CFS - HAZIRA"
        else:
            party_name = "HIND TERMINAL PVT LTD - EXPORT/IMPORT/EMPTY -CR"
            party_ledger = "HIND TERMINAL PVT LTD - EXPORT/IMPORT/EMPTY -CR"

    # Safe Pest Management -> Fumigation Charges 18% (SPS)
    if profile is SPS_SHIPPING_PROFILE and re.search(r"SAFE\s*PEST", party_name, re.I):
        for c in updated_charges:
            c["category"] = "Fumigation Charges 18%"
            c["ledgerName"] = "Fumigation Charges 18%"

    # Deendayal Port Authority -> Cargo Handling Charges 18% (SPS)
    if profile is SPS_SHIPPING_PROFILE and re.search(r"DEENDAYAL\s*PORT", party_name, re.I):
        for c in updated_charges:
            c["category"] = "Cargo Handling Charges 18%"
            c["ledgerName"] = "Cargo Handling Charges 18%"

    # MICT / DP World -> all CFS / Buffer / Weighment / Port Gate Entry items map to CFS Charges  18%
    if re.search(r"MUNDRA\s*INTERNATIONAL\s*CONT(?:AINER)?\s*TERMINAL|\bMICT\b", party_name, re.I):
        for c in updated_charges:
            if c.get("ledgerName") == "Cargo Handling Charges 18%":
                c["category"] = "CFS Charges  18%"
                c["ledgerName"] = "CFS Charges  18%"

    # Roadlines / Road Transportation bills (e.g. "Bill for Road Transportation" / SAC 996511): route non-empty/non-storage CFS fallback to Transportation
    if (
        re.search(r"\b(?:Bill\s+for\s+Road\s+Transportation|ROADLINES|996511)\b", f"{party_name} {voucher.get('narration', '')}", re.I)
    ):
        for c in updated_charges:
            if c.get("ledgerName") in ("CFS Charges  18%", "CFS Charges 18%"):
                t_led = "Transportation Exp. 18%" if profile is SPS_SHIPPING_PROFILE else "TRANSPORTATION EXPENSES 18%"
                c["category"] = t_led
                c["ledgerName"] = t_led
    v_gstin = str(voucher.get("gstin") or "").strip()
    v_gst_rate = _to_float(voucher.get("gstRate"), 18.0)
    if profile is SPS_SHIPPING_PROFILE and not v_gstin and v_gst_rate == 0:
        for c in updated_charges:
            if c.get("ledgerName") == "Transportation Exp. 18%":
                c["category"] = "Transportation Charges - RCM"
                c["ledgerName"] = "Transportation Charges - RCM"
    elif profile is SPS_SHIPPING_PROFILE:
        for c in updated_charges:
            if c.get("ledgerName") == "Transportation Charges - RCM":
                c["category"] = "Transportation Exp. 18%"
                c["ledgerName"] = "Transportation Exp. 18%"

    purchase_ledger = updated_charges[0]["ledgerName"] if updated_charges else profile.default_category
    is_storage = bool(re.search(r"storage|warehouse|rent", purchase_ledger, re.I))
    tds_ledger = profile.tds_194i_ledger if (voucher.get("tdsSection") == "194I" or is_storage) else profile.tds_194c_ledger

    updated = dict(voucher)
    updated.update({
        "partyName": party_name,
        "partyLedgerName": party_ledger,
        "purchaseLedger": purchase_ledger,
        "charges": updated_charges,
        "igstLedger": profile.igst_ledger,
        "cgstLedger": profile.cgst_ledger,
        "sgstLedger": profile.sgst_ledger,
        "tdsLedger": tds_ledger,
        "tds194CLedger": profile.tds_194c_ledger,
        "tds194ILedger": profile.tds_194i_ledger,
        "roundOffLedger": profile.round_off_ledger,
    })
    return calculate_voucher_financials(updated)


def _clean_ocr_text(text: str | None) -> str:
    if not text:
        return ""
    s = str(text)
    s = re.sub(r"C\s+HARGES", "CHARGES", s, flags=re.I)
    s = re.sub(r"C\s+HG", "CHG", s, flags=re.I)
    s = re.sub(r"ESC\s+ALATION", "ESCALATION", s, flags=re.I)
    s = re.sub(r"C\s+LARANC\s*E", "CLEARANCE", s, flags=re.I)
    s = re.sub(r"C\s+OMPOSITE", "COMPOSITE", s, flags=re.I)
    s = re.sub(r"SPEC\s*IAL", "SPECIAL", s, flags=re.I)
    s = re.sub(r"EC\s*ONOMIC", "ECONOMIC", s, flags=re.I)
    s = re.sub(r"\s+", " ", s)
    s = re.sub(r"^[\s,.:;-]+|[\s:;-]+$", "", s)
    return s.strip()


def detect_target_company_from_text(text: str | None) -> str:
    if not text or not isinstance(text, str):
        return ""
    has_omr = bool(re.search(r"\b24AABCO9887F1Z2\b|\bAABCO9887F\b", text, re.I))
    has_sps = bool(re.search(r"\b24ADHFS8649F1ZQ\b|\bADHFS8649F\b", text, re.I))
    if has_omr and not has_sps:
        return "OMR"
    if has_sps and not has_omr:
        return "SPS"

    bill_to = re.search(
        r"(?:Bill\s*To|Billed\s*To|Billing\s*Party|Customer\s*(?:Trade\s*|Legal\s*)?Name|On\s*Account\s*Party|Received\s*with\s*thanks\s*from)[\s:.-]+([^\n]{3,120})",
        text,
        re.I,
    )
    if bill_to and bill_to.group(1):
        if re.search(r"OMR\s*SHIPPING", bill_to.group(1), re.I):
            return "OMR"
        if re.search(r"SHREE\s*PARVATHY", bill_to.group(1), re.I):
            return "SPS"

    if re.search(r"\bOMR\s*SHIPPING\b", text, re.I) and not re.search(r"\bSHREE\s*PARV[AE]?THY\b", text, re.I):
        return "OMR"
    if re.search(r"\bSHREE\s*PARV[AE]?THY\b", text, re.I):
        return "SPS"
    return ""


def extract_cost_centre_from_text(
    text: str | None,
    invoice_number: str = "",
    company_name: str = "OMR SHIPPING INDIA PRIVATE LIMITED - 26-27",
) -> dict[str, Any]:
    is_demo = is_demo_entry_company(company_name)
    detected_comp = detect_target_company_from_text(text)
    effective_comp = "SHREE PARVATHY SHIPPING -26-27" if detected_comp == "SPS" else company_name
    profile = get_company_ledger_profile(effective_comp)
    default_export_cat = "Primary Cost Category" if is_demo else profile.export_category
    default_import_cat = "Primary Cost Category" if is_demo else profile.import_category

    if not text or not isinstance(text, str):
        return {"hasCostCentre": True, "costCategory": default_export_cat, "costCentreName": "0", "tradeDirection": "Export"}

    sb_val = ""
    sb_match = re.search(
        r"\b(?:S/?B|S\.B\.|Ship\.?\s*Bill|Shipping\s*Bill)\s*(?:No\.?|Num\.?|#)?(?:\s*/\s*(?:Invoice\s*Number|S/?B\s*Date|Date))?[:.\s-]+([0-9]{5,10})(?=\D|$)",
        text,
        re.I,
    ) or re.search(
        r"\b(?:S/?B|Ship\.?\s*Bill|Shipping\s*Bill)\s*NO\.?\b(?:[^\n]*\n){1,6}\s*(?:\d{1,2}\s+)?([0-9]{5,10})(?=\D|$)",
        text,
        re.I,
    )
    if sb_match and sb_match.group(1) and not re.match(r"^99\d{4}$", sb_match.group(1)):
        sb_val = sb_match.group(1).strip()

    if not sb_val and re.search(r"\b(?:S/?B\s*No|Ship\.?\s*Bill\s*No|Shipping\s*Bill\s*(?:No|Details)|SHIPPING\s*BILL)\b", text, re.I):
        for rm in re.finditer(r"(?:^|\n)\s*1\s+([0-9]{6,8})(?=\s+(?:\d{1,2}[-/ ](?:[A-Za-z]{3}|\d{2})[-/ ]\d{2,4})|\s*$)", text, re.M):
            if not re.match(r"^99\d{4}$", rm.group(1)):
                sb_val = rm.group(1).strip()
                break

    if sb_val:
        return {"hasCostCentre": True, "costCategory": default_export_cat, "costCentreName": f"SB {sb_val}", "tradeDirection": "Export"}

    bl_be_match = re.search(r"BL\s*No\.?\s*/\s*BE\s*No\.?[\s:.-]+[A-Z0-9-]+\s*/\s*([0-9]{5,10})(?=\D|$)", text, re.I)
    if bl_be_match and bl_be_match.group(1):
        return {"hasCostCentre": True, "costCategory": default_import_cat, "costCentreName": f"BE {bl_be_match.group(1).strip()}", "tradeDirection": "Import"}

    be_val = ""
    be_match = re.search(
        r"\b(?:B/?E|B\.E\.|BOE|Bill\s*of\s*Entry)\s*(?:No\.?|Num\.?|#)?(?:\s*/\s*(?:B/?E|B\.E\.|BOE)?\s*Date)?[:.\s-]+([0-9]{5,10})(?=\D|$)",
        text,
        re.I,
    ) or re.search(
        r"\bBOE\s*NO\.?\b(?:[^\n]*\n){1,6}\s*(?:\d{1,2}\s+)?([0-9]{5,8})(?=\d{2}/\d{2}/\d{4}|\D|$)",
        text,
        re.I,
    )
    if be_match and be_match.group(1) and not re.match(r"^99\d{4}$", be_match.group(1)):
        be_val = be_match.group(1).strip()

    if not be_val and re.search(r"\b(?:BOE\s*NO|B/?E\s*NO|BOE\s*Details)\b", text, re.I):
        glued = re.search(r"(?:^|\n)\s*([0-9]{6,8})(?=\d{2}/\d{2}/\d{4})", text)
        if glued and glued.group(1) and not re.match(r"^99\d{4}$", glued.group(1)):
            be_val = glued.group(1).strip()

    if be_val:
        return {"hasCostCentre": True, "costCategory": default_import_cat, "costCentreName": f"BE {be_val}", "tradeDirection": "Import"}

    has_lift_off = bool(re.search(r"\blift\s*off\b", text, re.I))
    has_lift_on = bool(re.search(r"\blift\s*on\b", text, re.I))
    trade_direction = "Export"
    if has_lift_off and not has_lift_on:
        trade_direction = "Import"
    elif has_lift_on and not has_lift_off:
        trade_direction = "Export"
    elif (
        re.search(r"\bTAX\s*INVOICE\s*[-–(]?\s*IMPORT\b|\bGROUND\s*RENT\s*-\s*IMPORT\b|\bIMPORTER\b|\bBL\s*No\b|\bIGM\s*(?:No|/)|\b(?:MII|IMP/|SMGCI|SPIM)", text, re.I)
        and not re.search(r"\b(?:Shipping\s*Bill|S/?B\s*No|Exporter)\b", text, re.I)
    ):
        trade_direction = "Import"

    return {"hasCostCentre": True, "costCategory": default_export_cat, "costCentreName": "0", "tradeDirection": trade_direction}


_MONTH_MAP = {
    "jan": "01", "january": "01",
    "feb": "02", "february": "02",
    "mar": "03", "march": "03",
    "apr": "04", "april": "04",
    "may": "05",
    "jun": "06", "june": "06",
    "jul": "07", "july": "07",
    "aug": "08", "august": "08",
    "sep": "09", "sept": "09", "september": "09",
    "oct": "10", "october": "10",
    "nov": "11", "november": "11",
    "dec": "12", "december": "12",
}


def _normalize_parsed_date(day: Any, month: Any, year: Any) -> str:
    try:
        d = int(day)
        y = int(year)
    except (ValueError, TypeError):
        return ""
    if y < 100:
        y += 2000
    if y < 2000 or y > 2099:
        return ""

    m = ""
    num_m: int | None = None
    if isinstance(month, str):
        clean_m = re.sub(r"[^a-z0-9]", "", month.lower())
        if clean_m in _MONTH_MAP:
            m = _MONTH_MAP[clean_m]
        else:
            try:
                num_m = int(clean_m)
            except ValueError:
                num_m = None
    elif isinstance(month, int):
        num_m = month

    if num_m is not None:
        if num_m > 12 and d <= 12:
            num_m, d = d, num_m
        if 1 <= num_m <= 12:
            m = f"{num_m:02d}"

    if not m or d < 1 or d > 31:
        return ""
    return f"{y}-{m}-{d:02d}"


def _parse_raw_date_string(raw: str | None) -> str:
    if not raw:
        return ""
    clean = re.sub(r"(?:st|nd|rd|th)", "", raw.strip(), flags=re.I)

    iso_match = re.match(r"^([0-9]{4})[\s/.-]+([0-9]{1,2})[\s/.-]+([0-9]{1,2})$", clean)
    if iso_match:
        year = int(iso_match.group(1))
        month = int(iso_match.group(2))
        day = int(iso_match.group(3))
        if month > 12 and day <= 12:
            month, day = day, month
        return _normalize_parsed_date(day, month, year)

    m_first = re.match(r"^([A-Za-z]+)[\s/.-]+([0-9]{1,2})[\s,.-]+([0-9]{2,4})$", clean)
    if m_first:
        return _normalize_parsed_date(m_first.group(2), m_first.group(1), m_first.group(3))

    parts = [p for p in re.split(r"[\s/.,-]+", clean) if p]
    if len(parts) == 3:
        p1_int = int(parts[0]) if parts[0].isdigit() else None
        p2_int = int(parts[1]) if parts[1].isdigit() else None
        year = parts[2]
        if p1_int is None and p2_int is not None:
            return _normalize_parsed_date(p2_int, parts[0], year)
        if p1_int is not None and p2_int is None:
            return _normalize_parsed_date(p1_int, parts[1], year)
        if p1_int is not None and p2_int is not None:
            if p2_int > 12 and p1_int <= 12:
                return _normalize_parsed_date(p2_int, p1_int, year)
            if p1_int > 12 and p2_int <= 12:
                return _normalize_parsed_date(p1_int, p2_int, year)
            if str(year) in ("2026", "26"):
                if 4 <= p1_int <= 12 and p2_int <= 3:
                    return _normalize_parsed_date(p2_int, p1_int, year)
                if 4 <= p2_int <= 12 and p1_int <= 3:
                    return _normalize_parsed_date(p1_int, p2_int, year)
            return _normalize_parsed_date(p1_int, p2_int, year)
    return ""


def extract_date_from_text(text: str | None) -> str:
    if not text:
        return ""
    norm_text = re.sub(r"[\u2010-\u2015\u2212]", "-", text)
    date_scan_text = re.sub(
        r"\b(?:ACK\.?\s*Date|IRN\s*Date|Validity\s*(?:Date|Dt\.?)|GR\.?\s*Rent\s*Validity\s*Dt\.?|Payment\s*Due\s*Date|Due\s*Date|SB\s*Date|BOE\s*Date|BL\s*Date|In\s*Date|To\s*Date|From\s*Date|Stuffing\s*Date|Carting\s*Date|Movement\s*Date|Gate\s*Out\s*Date)\b[\s:.-]*(?:[0-9]{1,2}(?:st|nd|rd|th)?[\s/.-]+(?:[A-Za-z]+|[0-9]{1,2})[\s/.-]+[0-9]{2,4}|[A-Za-z]+[\s/.-]+[0-9]{1,2}[\s,.-]+[0-9]{2,4}|[0-9]{4}[\s/.-]+[0-9]{1,2}[\s/.-]+[0-9]{1,2})",
        " ",
        norm_text,
        flags=re.I,
    )

    inv_date_patterns = [
        r"(?:Invoice\s*Da(?:te)?(?:\s*/\s*Time)?|Inv\.?\s*Da(?:te)?(?:\s*/\s*Time)?|Bill\s*Date|Tax\s*Invoice\s*Date|Date\s*of\s*Invoice)[\s:.-]+([0-9]{1,2}(?:st|nd|rd|th)?[\s/.-]+(?:[A-Za-z]+|[0-9]{1,2})[\s/.-]+[0-9]{2,4})",
        r"(?:Invoice\s*Da(?:te)?(?:\s*/\s*Time)?|Inv\.?\s*Da(?:te)?(?:\s*/\s*Time)?|Bill\s*Date|Tax\s*Invoice\s*Date|Date\s*of\s*Invoice)[\s:.-]+([A-Za-z]+[\s/.-]+[0-9]{1,2}(?:st|nd|rd|th)?[\s,.-]+[0-9]{2,4})",
        r"(?:Invoice\s*Da(?:te)?(?:\s*/\s*Time)?|Inv\.?\s*Da(?:te)?(?:\s*/\s*Time)?|Bill\s*Date|Tax\s*Invoice\s*Date|Date\s*of\s*Invoice)[\s:.-]+([0-9]{4}[\s/.-]+[0-9]{1,2}[\s/.-]+[0-9]{1,2})",
        r"(?:Date\s*of\s*Issue|Voucher\s*Date|Dated|Dt\.?)[\s:.-]+([0-9]{1,2}(?:st|nd|rd|th)?[\s/.-]+(?:[A-Za-z]+|[0-9]{1,2})[\s/.-]+[0-9]{2,4})",
        r"(?:Date\s*of\s*Issue|Voucher\s*Date|Dated|Dt\.?)[\s:.-]+([A-Za-z]+[\s/.-]+[0-9]{1,2}(?:st|nd|rd|th)?[\s,.-]+[0-9]{2,4})",
        r"(?<!(?:BE|BL|SB|Validity|Due|Ack\.?|IRN|In|To|From|Stuffing|Carting|Movement|Gate|Cheque|Txn|Order)\s+)(?:^|[^A-Za-z0-9])Date[\s:.-]+([0-9]{1,2}(?:st|nd|rd|th)?[\s/.-]+(?:[A-Za-z]+|[0-9]{1,2})[\s/.-]+[0-9]{2,4})",
        r"(?<!(?:BE|BL|SB|Validity|Due|Ack\.?|IRN|In|To|From|Stuffing|Carting|Movement|Gate|Cheque|Txn|Order)\s+)(?:^|[^A-Za-z0-9])Date[\s:.-]+([A-Za-z]+[\s/.-]+[0-9]{1,2}(?:st|nd|rd|th)?[\s,.-]+[0-9]{2,4})",
        r"(?<!(?:BE|BL|SB|Validity|Due|Ack\.?|IRN|In|To|From|Stuffing|Carting|Movement|Gate|Cheque|Txn|Order)\s+)(?:^|[^A-Za-z0-9])Date[\s:.-]+([0-9]{4}[\s/.-]+[0-9]{1,2}[\s/.-]+[0-9]{1,2})",
    ]
    for lp in inv_date_patterns:
        m = re.search(lp, date_scan_text, re.I)
        if m and m.group(1):
            parsed = _parse_raw_date_string(m.group(1))
            if parsed:
                return parsed

    month_name_match = re.search(
        r"\b([0-9]{1,2})(?:st|nd|rd|th)?[\s/.-]+(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t|tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)[\s/.-]+([0-9]{2,4})\b",
        date_scan_text,
        re.I,
    )
    if month_name_match:
        parsed = _normalize_parsed_date(month_name_match.group(1), month_name_match.group(2), month_name_match.group(3))
        if parsed:
            return parsed

    name_month_first = re.search(
        r"\b(Jan(?:uary)?|Feb(?:ruary)?|Mar(?:ch)?|Apr(?:il)?|May|Jun(?:e)?|Jul(?:y)?|Aug(?:ust)?|Sep(?:t|tember)?|Oct(?:ober)?|Nov(?:ember)?|Dec(?:ember)?)[\s/.-]+([0-9]{1,2})(?:st|nd|rd|th)?[\s,.-]+([0-9]{2,4})\b",
        date_scan_text,
        re.I,
    )
    if name_month_first:
        parsed = _normalize_parsed_date(name_month_first.group(2), name_month_first.group(1), name_month_first.group(3))
        if parsed:
            return parsed

    ddmmyyyy = re.search(r"\b([0-9]{1,2})[\s/.-]+([0-9]{1,2})[\s/.-]+([0-9]{2,4})\b", date_scan_text)
    if ddmmyyyy:
        parsed = _parse_raw_date_string(ddmmyyyy.group(0))
        if parsed:
            return parsed

    return ""


def extract_invoice_from_raw_text(
    raw_text: str | None,
    company_name: str = "OMR SHIPPING DEMO",
) -> dict[str, Any]:
    if not raw_text or not isinstance(raw_text, str):
        return get_blank_voucher(company_name)

    text = re.sub(r"[\u2010-\u2015\u2212]", "-", raw_text)
    detected_company_type = detect_target_company_from_text(text)
    if detected_company_type == "SPS":
        effective_company = "SHREE PARVATHY SHIPPING -26-27"
    elif detected_company_type == "OMR":
        effective_company = "OMR SHIPPING INDIA PRIVATE LIMITED - 26-27"
    else:
        effective_company = company_name

    profile = get_company_ledger_profile(effective_company)
    is_sps = bool(re.search(r"SHREE\s*PARVATHY|SPS", effective_company, re.I))

    # 1. Supplier GSTIN & Name
    found_gstins = list(dict.fromkeys(re.findall(r"\b([0-9]{2}[A-Z]{5}[0-9]{4}[A-Z][1-9A-Z]Z[0-9A-Z])\b", text)))
    non_customer_gstins = [g for g in found_gstins if g not in CUSTOMER_GSTINS]
    gstin = non_customer_gstins[0] if non_customer_gstins else ""
    party_name = ""

    if gstin:
        for v in KNOWN_VENDORS:
            if v["gstin"].upper() == gstin.upper():
                party_name = v["spsName"] if is_sps else v["omrName"]
                break

    if not party_name and not gstin:
        best_vendor = None
        best_idx = float("inf")
        for v in KNOWN_VENDORS:
            for m in v["pattern"].finditer(text):
                before = text[max(0, m.start() - 35):m.start()]
                if not re.search(r"(?:nr\.?|near|opp\.?|opposite|behind|beside|agent\s*name\s*:?|forwarder\s*:?|cha\s*name\s*:?|shipping\s*line\s*:?|line\s*name\s*:?)\s*$", before, re.I):
                    if m.start() < best_idx:
                        best_idx = m.start()
                        best_vendor = v
                    break
        if best_vendor:
            party_name = best_vendor["spsName"] if is_sps else best_vendor["omrName"]
            gstin = best_vendor["gstin"]

    if not party_name:
        lines = [l.strip() for l in text.split("\n") if l.strip()]
        for li, line in enumerate(lines[:10]):
            if (
                re.search(r"(?:Pvt|Ltd|Limited|LLP|Services|Logistics|Terminals?|Park|Corporation|Shipping|Lines?|Agencies|Freight|Forwarders|Transport|Marine|Carriers|Port|CFS|Depot|Container|Enterprise|Enterprises|Trading|Traders|Industries|Exim|Associates|Solutions|Multimodal|Cargo)", line, re.I)
                and not re.search(r"SHREE\s*PARVATHY|OMR\s*SHIPPING|Tax\s*Invoice|Receipt|Original|Duplicate|Triplicate|Bill\s*of\s*Supply|Buyer|Consignee|^\s*(?:OPP|NR\.?|NEAR|BEHIND|PLOT|OFFICE|WARD|ROAD|PIN|SURVEY\s*NO|S\.?\s*NO)", line, re.I)
            ):
                cleaned_header = re.sub(r"^\s*(?:Name\s*of\s*(?:the\s*)?Company|Supplier|Vendor)\s*[:.-]*\s*", "", line, flags=re.I)
                cleaned_header = re.sub(r"\s+(?:Invoice\s*No\.?|Invoice\s*Number|Inv\s*No\.?|Date\s*:|Bill\s*No\.?|Ref\.?\s*No\.?|GSTIN|PAN|CIN|State\s*Name).*$", "", cleaned_header, flags=re.I).strip()
                if re.match(r"^(?:PVT\.?\s*LTD\.?|PRIVATE\s*LIMITED|LIMITED|LLP)$", cleaned_header, re.I) and li > 0:
                    prev = re.sub(r"\s+(?:Invoice\s*No\.?|Tax\s*Invoice|Original).*$", "", lines[li - 1], flags=re.I).strip()
                    if prev and not re.search(r"TAX\s*INVOICE|ORIGINAL|RECIPIENT", prev, re.I):
                        cleaned_header = f"{prev} {cleaned_header}"
                party_name = _clean_ocr_text(cleaned_header)
                break

        if not party_name:
            comp_match = re.search(
                r"\b(?:Name\s*of\s*Company|Beneficiary\s*Name|Account\s*Holder\s*Name|A/C\s*Name|For)\s*[:]?\s*([A-Za-z0-9\s.,&'-]+?)(?=\s*(?:Gstin|GST|PAN|Address|CIN|Invoice|Authorised|Bank|IFSC|$))",
                text,
                re.I,
            )
            if comp_match and comp_match.group(1) and not re.search(r"SHREE\s*PARVATHY|OMR\s*SHIPPING|Declare|That", comp_match.group(1), re.I):
                party_name = _clean_ocr_text(comp_match.group(1))

    if re.search(r"ADANI\s*PORTS", party_name, re.I):
        party_name = profile.default_party_adani

    # 2. GST Tax Type (IGST vs CGST + SGST)
    is_interstate = False
    if re.search(r"Rate\s*\(IGST%\)\s*Amount\s*\(IGST\)", text, re.I) or re.search(r"ADANI\s*PORTS", text, re.I):
        has_adani_cgst = bool(
            re.search(r"\b0\s+9\s+[0-9.]+\s+9\s+[0-9.]+", text, re.I)
            or re.search(r"Total[^\n]*\b9\s+[0-9.]+\s+9\s+[0-9.]+", text, re.I)
        )
        is_interstate = not has_adani_cgst
    else:
        igst_is_zero = bool(
            re.search(r"IGST[^\n\r0-9]{0,20}(?:@\s*18%[^\n\r0-9]{0,10})?0(?:\.00)?(?!\d)", text, re.I)
            or re.search(r"Add\s*:?\s*IGST\s*[:]?\s*0(?:\.00)?(?!\d)", text, re.I)
        )
        cgst_is_zero = bool(
            re.search(r"CGST[^\n\r0-9]{0,20}(?:@\s*9%[^\n\r0-9]{0,10})?0(?:\.00)?(?!\d)", text, re.I)
            or re.search(r"Add\s*:?\s*CGST\s*[:]?\s*0(?:\.00)?(?!\d)", text, re.I)
        )
        igst_amt_match = re.search(r"(?:Add\s*:?\s*)?IGST(?:\s*@\s*[0-9.]+%)?[\s:₹Rs.-]+([1-9][0-9,]*\.[0-9]{2})", text, re.I) or re.search(
            r"Integrated\s*Tax[\s:₹Rs.-]+([1-9][0-9,]*\.[0-9]{2})", text, re.I
        )
        # Avoid mistaking an "IGST 18.00% 0.00" rate header for a non-zero IGST amount
        if igst_amt_match and igst_amt_match.group(1) in ("18.00", "5.00", "12.00", "28.00") and re.search(
            r"IGST[^\n\r]{0,25}(?:18\.00|5\.00|12\.00|28\.00)\s+%?\s*0(?:\.00)?(?!\d)", text, re.I
        ):
            igst_amt_match = None
        cgst_amt_match = (
            re.search(r"(?:Add\s*:?\s*)?CGST(?:\s*@\s*[0-9.]+%)?[\s:₹Rs.-]+([1-9][0-9,]*\.[0-9]{2})", text, re.I)
            or re.search(r"Central\s*Tax[\s:₹Rs.-]+([1-9][0-9,]*\.[0-9]{2})", text, re.I)
            or re.search(r"CGST\s*(?:@|-)?\s*9(?:\.0+)?%?\s*[:₹Rs.\s-]+([1-9][0-9,]*(?:\.[0-9]{1,2})?)", text, re.I)
        )
        sgst_amt_match = (
            re.search(r"(?:Add\s*:?\s*)?SGST(?:\s*@\s*[0-9.]+%)?[\s:₹Rs.-]+([1-9][0-9,]*\.[0-9]{2})", text, re.I)
            or re.search(r"State\s*Tax[\s:₹Rs.-]+([1-9][0-9,]*\.[0-9]{2})", text, re.I)
            or re.search(r"SGST\s*(?:@|-)?\s*9(?:\.0+)?%?\s*[:₹Rs.\s-]+([1-9][0-9,]*(?:\.[0-9]{1,2})?)", text, re.I)
        )
        if igst_is_zero and (cgst_amt_match or sgst_amt_match or re.search(r"CGST", text, re.I)):
            is_interstate = False
        elif (cgst_amt_match or sgst_amt_match) and not igst_amt_match:
            is_interstate = False
        elif cgst_is_zero and igst_amt_match:
            is_interstate = True
        elif igst_amt_match and not (cgst_amt_match or sgst_amt_match):
            is_interstate = True
        else:
            has_igst_rate = bool(re.search(r"IGST\s*(?:@\s*18%|18%|\(18%\)|- 18%)", text, re.I))
            has_cgst_rate = bool(re.search(r"CGST\s*(?:@\s*9%|@\s*9\.0%|9%|- 9%|\(9%\)|9\.00%)", text, re.I))
            if has_igst_rate and not has_cgst_rate:
                is_interstate = True
            elif has_cgst_rate and not has_igst_rate:
                is_interstate = False
            else:
                has_igst_m = bool(re.search(r"\bIGST\b|\bIntegrated\s*Tax\b", text, re.I))
                has_cgst_m = bool(re.search(r"\bCGST\b|\bCentral\s*Tax\b", text, re.I))
                has_sgst_m = bool(re.search(r"\bSGST\b|\bState\s*Tax\b", text, re.I))
                if has_igst_m and not has_cgst_m and not has_sgst_m:
                    is_interstate = True
                elif (has_cgst_m or has_sgst_m) and not has_igst_m:
                    is_interstate = False
                elif gstin and not gstin.startswith("24"):
                    is_interstate = True

    # 3. Invoice Number
    invoice_number = ""
    inv_prefix_match = re.search(
        r"\b(ECY02/[0-9/]+|HT02/[0-9/]+|IFI[0-9/A-Z-]+|IMP/[0-9/]+|SMGCI[0-9]+|LM1CMT[0-9/]+|SNPCMA[0-9-]+|NEP/[0-9/-]+|[OC]\d{8}|TH27X\d{5}|SMI/[0-9/-]+|GAN26[A-Z0-9]+|MOR26[A-Z0-9]+|IMUNI\d+|IEUNI\d+|MIE\d+|MII\d+|MIM\d+|MUNIP\d+|MUNSLR\d+-\d+|M/(?:EX|MI)/[0-9/]+|M2/MI/[0-9/]+|INV\d{4,})\b",
        text,
        re.I,
    )
    if inv_prefix_match and inv_prefix_match.group(1):
        invoice_number = inv_prefix_match.group(1)
    else:
        inv_blacklist = {"CHA", "NO", "DETAILS", "ORIGINAL", "DATE", "INDIA", "GUJARAT", "MUNDRA", "INR", "B2B", "INV", "SEZ", "TAX", "CURRENCY", "TYPE", "CODE", "NUMBER"}
        for m in re.finditer(r"(?:Invoice\s*No\.?|Invoice\s*Number|Invoice\s*#|Inv\.?\s*No\.?|Inv\s*#|Bill\s*No\.?|Voucher\s*No\.?|Ref\s*No\.?)[\s:.-]*([A-Za-z0-9][A-Za-z0-9_\-/]{2,})", text, re.I):
            cand = (m.group(1) or "").strip()
            if not cand or cand.upper() in inv_blacklist:
                continue
            if not re.search(r"\d", cand) or re.match(r"^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$", cand) or re.match(r"^\d{6}$", cand):
                continue
            invoice_number = cand
            break
        if not invoice_number:
            lbl_win = re.search(r"(?:Invoice\s*No\.?|Invoice\s*Number|Invoice\s*#|Inv\.?\s*No\.?)([\s\S]{0,160})", text, re.I)
            if lbl_win and lbl_win.group(1):
                for tm in re.finditer(r"[:.\s]*([A-Za-z0-9][A-Za-z0-9_\-/]{3,})", lbl_win.group(1)):
                    cand = (tm.group(1) or "").strip()
                    if not cand or cand.upper() in inv_blacklist:
                        continue
                    if re.match(r"^\d{1,2}[/-]\d{1,2}[/-]\d{2,4}$", cand) or re.match(r"^\d{6}$", cand):
                        continue
                    if not re.search(r"\d", cand):
                        continue
                    if cand.isdigit() and len(cand) < 5:
                        continue
                    if re.match(r"^\d{2,3}/\d{2,3}$", cand):
                        continue
                    invoice_number = cand
                    break

    # 4. Date
    date_str = extract_date_from_text(text)

    # 5. Line Items Extraction across Multi-Formats
    primary_item_text = re.split(r"\b(?:Container\s*Details\s*Annexure|Annexure|GST\s*DETAILS)\b", text, maxsplit=1, flags=re.I)[0] or text
    raw_charges: list[dict[str, Any]] = []

    # Format 0: Hind Terminals "Details of Bill Item Description" or Samveda/Transworld "Service Description Amount" table
    bill_item_sec = re.search(
        r"(?:Details\s+of\s+Bill\s+Item\s+Description\s+Amount\s+in\s+INR|Sr\s*No\.?\s+Service\s+Description\s+Amount)([\s\S]+?)(?:\bTotal\s*:|\bSAC\s+Classification\b|\bSr\s+HSN/SAC\b|\bSr\s*No\.?\s+Charges\s+Description\b|\bSGST\b|\bCGST\b|\bIGST\b)",
        primary_item_text,
        re.I,
    )
    if bill_item_sec:
        for bim in re.finditer(r"^\s*(\d{1,2})\s+([A-Za-z][^\n]+?)\s+([0-9,]+(?:\.[0-9]{1,2})?)\s*$", bill_item_sec.group(1), re.M):
            desc = _clean_ocr_text(bim.group(2))
            amt = _to_float(bim.group(3))
            if desc and amt > 0:
                cat = classify_charge(desc, effective_company)
                raw_charges.append({"description": desc, "category": cat, "ledgerName": cat, "amount": amt})

    # Format 1: Adani Ports
    if not raw_charges:
        for am in re.finditer(
            r"(\d{1,2})\s*(99\d{4})\s*([\w\s\-&/().%'\"]+?)\s+(\d+(?:\.\d+)?)\s+([0-9,]+(?:\.[0-9]+)?)\s+([0-9,]+(?:\.[0-9]+)?)(?=\s+(?:18|12|5|28|0)(?:\.0{1,3})?(?:\s+|[0-9,]+\.[0-9]{2}))",
            primary_item_text,
        ):
            desc = _clean_ocr_text(am.group(3))
            amt = _to_float(am.group(6))
            if desc and re.search(r"[A-Za-z]{3,}", desc) and not re.match(r"^\d[\d,]*\.\d+", desc) and not re.match(r"^(?:Total|Sub\s*Total|Taxable)", desc, re.I) and amt > 0:
                cat = classify_charge(desc, effective_company)
                raw_charges.append({"description": desc, "category": cat, "ledgerName": cat, "amount": amt})

    # Format 1b: Seabird
    if not raw_charges:
        for sbm in re.finditer(
            r"(\d{1,2})\s*(99\d{4})\s*([A-Za-z0-9\s\-_/().&]+?)\s+([0-9,]+\.[0-9]{2,3})\s+[0-9,]+\.[0-9]{2,3}\s+([0-9,]+\.[0-9]{2,3})\s+(?:18|12|5|28|0)(?:\.0{1,3})?\s*[0-9,]+\.[0-9]{2,3}",
            primary_item_text,
        ):
            desc = _clean_ocr_text(sbm.group(3))
            amt = _to_float(sbm.group(5))
            if desc and not re.match(r"^(?:Total|Sub\s*Total|Taxable)", desc, re.I) and amt > 0:
                cat = classify_charge(desc, effective_company)
                raw_charges.append({"description": desc, "category": cat, "ledgerName": cat, "amount": amt})

    # Format 1b2: Port Authority (Deendayal) Cargo table
    if not raw_charges and re.search(r"DEENDAYAL\s*PORT|Tax\s*Invoice\s*-\s*Cargo", text, re.I):
        for dpam in re.finditer(
            r"\b(\d{1,2})\s+(99\d{4})\s+([\s\S]+?)\s+(?:INR|USD)\s+[0-9,]+\.[0-9]{2}\s+([0-9,]+\.[0-9]{2})\s+[0-9.]+%",
            primary_item_text,
        ):
            desc = _clean_ocr_text(dpam.group(3))
            amt = _to_float(dpam.group(4))
            if desc and amt > 0:
                cat = "Cargo Handling Charges 18%" if is_sps else classify_charge("Cargo Handling", effective_company)
                raw_charges.append({"description": desc, "category": cat, "ledgerName": cat, "amount": amt})

    # Format 2: JWC Logistics
    if not raw_charges:
        for jm in re.finditer(
            r"(\d{1,2})\s+([A-Za-z0-9\s/().\-+]+?)\s+(99\d{4})\s+([0-9,]+(?:\.[0-9]{2})?)\s+(\d+)\s+([0-9,]+(?:\.[0-9]{2})?)",
            primary_item_text,
        ):
            desc = _clean_ocr_text(jm.group(2))
            amt = _to_float(jm.group(6))
            if desc and not re.match(r"^(?:CGST|SGST|IGST|Round|Total)", desc, re.I) and amt > 0:
                cat = classify_charge(desc, effective_company)
                raw_charges.append({"description": desc, "category": cat, "ledgerName": cat, "amount": amt})

    # Format 3: Samveda / MUNSLR
    if not raw_charges:
        for smv in re.finditer(
            r"(\d{1,2})\s+([A-Za-z0-9\s/().-]+?)\s+(99\d{4})\s+([0-9,]+\.[0-9]{2})\s+-\s+([0-9,]+\.[0-9]{2})",
            primary_item_text,
        ):
            desc = _clean_ocr_text(smv.group(2))
            amt = _to_float(smv.group(5))
            if desc and amt > 0:
                cat = classify_charge(desc, effective_company)
                raw_charges.append({"description": desc, "category": cat, "ledgerName": cat, "amount": amt})

    # Format 3b: Standard Tally / GST Tax Invoice table
    if not raw_charges:
        matches = list(
            re.finditer(
                r"\b(\d{1,2})\s+([A-Za-z][A-Za-z0-9\s\-_/().&']{1,60}?)\s+((?:99\d{2,4}|\d{6,8}))\s+([0-9,]+(?:\.[0-9]+)?)\s*(?:[A-Za-z]{1,6}\s+)?[₹Rs.\s]*([0-9,]+\.[0-9]{2})\s*(?:[A-Za-z]{1,6}\s+)?[₹Rs.\s]*([0-9,]+\.[0-9]{2})",
                primary_item_text,
            )
        )
        for i, tm in enumerate(matches):
            desc = _clean_ocr_text(tm.group(2))
            amt = _to_float(tm.group(6))
            if not desc or re.match(r"^(?:CGST|SGST|IGST|UGST|Round|Total)", desc, re.I) or amt <= 0:
                continue
            if re.match(r"^(?:Additional|Other|Misc)\s*Charges?$", desc, re.I):
                slice_start = tm.end()
                slice_end = matches[i + 1].start() if i + 1 < len(matches) else min(len(primary_item_text), slice_start + 80)
                sub_text = re.split(r"\b(?:CGST|SGST|IGST|Total)\b|[0-9,]+\.[0-9]{2}", primary_item_text[slice_start:slice_end], maxsplit=1, flags=re.I)[0]
                sub_desc = _clean_ocr_text(sub_text)
                if sub_desc and len(sub_desc) >= 3:
                    desc = f"{desc} {sub_desc}"
            cat = classify_charge(desc, effective_company)
            raw_charges.append({"description": desc, "category": cat, "ledgerName": cat, "amount": amt})

    # Format 4: Empezar
    if not raw_charges:
        for em in re.finditer(
            r"(\d{1,2})\s+([A-Za-z0-9\s\-_/()]+?)\s+[T\s]+\s*(?:99\d{4})?\s*(?:\d+)?\s+(\d+)\s+([0-9,]+(?:\.[0-9]+)?)\s+([0-9,]+(?:\.[0-9]+)?)",
            primary_item_text,
        ):
            desc = _clean_ocr_text(em.group(2))
            amt = _to_float(em.group(5))
            if desc and amt > 0:
                cat = classify_charge(desc, company_name)
                raw_charges.append({"description": desc, "category": cat, "ledgerName": cat, "amount": amt})

    # Format 5: Allcargo / Ashutosh / Landmark / Hind Terminals / Saurashtra
    if not raw_charges:
        for sm in re.finditer(
            r"(\d{1,2})\s+(99\d{4})\s+([A-Za-z0-9\s\-_/().&]+?)\s+([0-9,]+\.[0-9]{2,3})(?=\s+(?:\d{1,2}\s+)?(?:Central\s*GST|State\s*GST|Integrated\s*GST|CGST|SGST|IGST|UGST|Round|\d{1,2}\s+99\d{4}|$))",
            primary_item_text,
            re.I,
        ):
            desc = _clean_ocr_text(sm.group(3))
            amt = _to_float(sm.group(4))
            if desc and not re.match(r"^(?:CGST|SGST|IGST|UGST|Round|Total)", desc, re.I) and amt > 0:
                cat = classify_charge(desc, effective_company)
                raw_charges.append({"description": desc, "category": cat, "ledgerName": cat, "amount": amt})

    # Format 6: Shubham Newport / Naisha
    if not raw_charges:
        for nm in re.finditer(
            r"(\d{1,2})\s+([A-Za-z0-9\s\-_/().&]+?)\s+(?:(?:20|40|40HC|20HC)\s+)?(\d+)\s+([0-9,]+\.[0-9]{2})\s+([0-9,]+\.[0-9]{2})",
            primary_item_text,
        ):
            desc = _clean_ocr_text(nm.group(2))
            amt = _to_float(nm.group(5))
            if desc and re.search(r"[A-Za-z]{3,}", desc) and not re.match(r"^\d[\d,]*\.\d+", desc) and not re.match(r"^(?:CGST|SGST|IGST|Round|Total|Taxable)", desc, re.I) and amt > 0:
                cat = classify_charge(desc, company_name)
                raw_charges.append({"description": desc, "category": cat, "ledgerName": cat, "amount": amt})

    # Format 7: Particulars + SAC + Amount
    if not raw_charges:
        for dsm in re.finditer(r"\b(\d{1,2})\s+([A-Za-z0-9\s\-_/:().&]+?)\s+(99\d{4})\s+([0-9,]+\.[0-9]{1,3})\b", primary_item_text):
            desc = _clean_ocr_text(dsm.group(2))
            amt = _to_float(dsm.group(4))
            if desc and re.search(r"[A-Za-z]{3,}", desc) and not re.match(r"^\d[\d,]*\.\d+", desc) and not re.match(r"^(?:CGST|SGST|IGST|Round|Total|Base\s*Amount|Net\s*Amount)", desc, re.I) and amt > 0:
                cat = classify_charge(desc, effective_company)
                raw_charges.append({"description": desc, "category": cat, "ledgerName": cat, "amount": amt})

    # Format 8: Startex / Sri Sai / simple list
    if not raw_charges:
        for sm2 in re.finditer(
            r"(\d{1,2})\s+([A-Za-z0-9\s\-_/().&]+?)\s+([0-9,]+\.[0-9]{1,3})(?=\s+(?:\d+\s+)?(?:SGST|CGST|IGST|Central\s*GST|State\s*GST|Total|Round|Base\s*Amount|$))",
            primary_item_text,
            re.I,
        ):
            desc = _clean_ocr_text(sm2.group(2))
            amt = _to_float(sm2.group(3))
            if desc and re.search(r"[A-Za-z]{3,}", desc) and not re.match(r"^\d[\d,]*\.\d+", desc) and not re.match(r"^(?:CGST|SGST|IGST|Round|Total|Total Goods|In Words|Base\s*Amount|Net\s*Amount)", desc, re.I) and amt > 0:
                cat = classify_charge(desc, effective_company)
                raw_charges.append({"description": desc, "category": cat, "ledgerName": cat, "amount": amt})

    if (
        raw_charges
        and (re.search(r"\bTAX\s*INVOICE\s*[-–]?\s*EMPTY\b", text, re.I) or re.search(r"\b(?:EMPTY\s*CONTAINER\s*LIFT|MTY\s*LIFT)\b", primary_item_text, re.I))
        and all(re.match(r"^Container\s*Handling", c.get("description") or "", re.I) for c in raw_charges)
    ):
        empty_ledger = classify_charge("EMPTY CONTAINER LIFT", effective_company)
        for c in raw_charges:
            c["category"] = empty_ledger
            c["ledgerName"] = empty_ledger

    if not raw_charges:
        for st in re.finditer(r"\b(99\d{4})\s+([0-9,]+(?:\.[0-9]+)?)\s+(?:9|18|12|5|28)%\b", primary_item_text):
            amt = _to_float(st.group(2))
            if amt > 0:
                cat = classify_charge(primary_item_text[:600], effective_company)
                raw_charges.append({"description": "Service Charges", "category": cat, "ledgerName": cat, "amount": amt})

    if not raw_charges:
        for sq in re.finditer(r"\b(99\d{4})\s+\d+\s+[A-Za-z]+\s+([0-9,]+(?:\.[0-9]+)?)\s+([0-9,]+(?:\.[0-9]+)?)\s+(?:\(\d+%\)\s*)?([0-9,]+(?:\.[0-9]+)?)", primary_item_text):
            rate = _to_float(sq.group(2))
            tax = _to_float(sq.group(3))
            tot = _to_float(sq.group(4))
            if rate > 0 and abs((rate + tax) - tot) <= 2:
                cat = classify_charge(primary_item_text[:600], effective_company)
                raw_charges.append({"description": "Service Charges", "category": cat, "ledgerName": cat, "amount": rate})

    if not raw_charges:
        for rq in re.finditer(r"\b\d+\s+₹\s*([0-9,]+\.[0-9]{2})\s+₹\s*([0-9,]+\.[0-9]{2})\b", primary_item_text):
            amt = _to_float(rq.group(2))
            if amt > 0:
                cat = classify_charge(primary_item_text, effective_company)
                raw_charges.append({"description": "Service Charges", "category": cat, "ledgerName": cat, "amount": amt})

    consolidated = consolidate_charges(raw_charges)

    # 6. Taxable Amount & Totals
    if consolidated:
        taxable_amount = round(sum(c["amount"] for c in consolidated), 2)
    else:
        taxable_amount = 0.0
        tax_match = re.search(
            r"(?:Taxable\s*Amount|Taxable\s*Value|Total\s*Taxable\s*Amount|Base\s*Amount|Sub\s*Total|Total\s*Amount\s*Before\s*Tax)[\s:₹Rs.-]*([0-9,]+\.?[0-9]*)",
            text,
            re.I,
        )
        if tax_match and tax_match.group(1):
            val = _to_float(tax_match.group(1))
            if val > 0:
                taxable_amount = val

    total_amount: float | None = None
    total_patterns = [
        r"Total\s*Invoice\s*Value\s*(?:\(In figure\))?[\s:₹īRs.-]*([0-9,]+\.?[0-9]*)",
        r"Net\s*Total[\s:₹īRs.-]*([0-9,]+\.?[0-9]*)",
        r"(?:Total\s*Invoice\s*Amount|Total\s*Amount\s*After\s*Tax|Invoice\s*Amount|Total\s*Inv\s*Amt)[\s:₹īRs.-]*([0-9,]+\.?[0-9]*)",
        r"(?:Grand\s*Total|Total\s*Amount|Net\s*Amount|Invoice\s*Total|Total\s*Value)[\s:₹īRs.-]*([0-9,]+\.?[0-9]*)",
        r"\bTOTAL\s*(?:\d+\s*(?:NOS|CONT|PCS)?\s*)?(?:[₹ī]\s*[0-9,]+(?:\.[0-9]{1,2})?\s+)?[₹ī]\s*([0-9,]+(?:\.[0-9]{1,2})?)",
        r"\bTOTAL\b[^\n]{0,40}?[₹ī]\s*([0-9,]+(?:\.[0-9]{1,2})?)\s*$",
    ]
    for idx, tp in enumerate(total_patterns):
        flags = re.I | (re.M if idx == len(total_patterns) - 1 else 0)
        tm = re.search(tp, text, flags)
        if tm and tm.group(1):
            val = _to_float(tm.group(1))
            if val > 0:
                total_amount = val
                break

    has_gst_on_invoice = bool(
        re.search(r"\b(?:CGST|SGST|IGST|Central\s*Tax|State\s*Tax|Integrated\s*Tax)\b", text, re.I)
        or re.search(r"\bGSTIN\s*[:.-]*\s*[0-9]{2}[A-Z]{5}", text, re.I)
    )
    is_unregistered_no_gst = not gstin and not has_gst_on_invoice
    if not consolidated and taxable_amount == 0.0 and total_amount and is_unregistered_no_gst:
        taxable_amount = float(total_amount)

    final_charges = consolidated if consolidated else [
        {
            "id": "ch-1",
            "description": f"{party_name} Charges" if party_name else "Logistics Service Charges",
            "category": classify_charge(text, effective_company),
            "ledgerName": classify_charge(text, effective_company),
            "amount": taxable_amount,
        }
    ]

    # Unregistered transporter (no supplier GSTIN and 0% GST) -> Transportation Charges - RCM (SPS)
    if is_unregistered_no_gst and is_sps:
        for ch in final_charges:
            if ch.get("ledgerName") == "Transportation Exp. 18%":
                ch["category"] = "Transportation Charges - RCM"
                ch["ledgerName"] = "Transportation Charges - RCM"

    # Safe Pest Management -> Fumigation Charges 18% (SPS)
    if is_sps and (re.search(r"SAFE\s*PEST", party_name or "", re.I) or re.search(r"\b(?:FUMIGATION|FUMI\s*DT|998531)\b", text, re.I)):
        for ch in final_charges:
            ch["category"] = "Fumigation Charges 18%"
            ch["ledgerName"] = "Fumigation Charges 18%"

    # Deendayal Port Authority -> Cargo Handling Charges 18% (SPS)
    if is_sps and (re.search(r"DEENDAYAL\s*PORT", party_name or "", re.I) or re.search(r"DEENDAYAL\s*PORT\s*AUTHORITY", text, re.I)):
        for ch in final_charges:
            ch["category"] = "Cargo Handling Charges 18%"
            ch["ledgerName"] = "Cargo Handling Charges 18%"

    primary_category = final_charges[0].get("ledgerName") or final_charges[0].get("category") or profile.default_category

    # 7. TDS Calculation
    storage_taxable = 0.0
    contractor_taxable = 0.0
    for ch in final_charges:
        amt = _to_float(ch.get("amount"))
        if re.search(r"storage|warehouse|rent|demurrage|detention", str(ch.get("ledgerName") or ch.get("category") or ""), re.I):
            storage_taxable += amt
        else:
            contractor_taxable += amt

    has_tds = True
    tds_section = "194C & 194I" if (storage_taxable > 0 and contractor_taxable > 0) else ("194I" if storage_taxable > 0 else "194C")
    tds_rate = 10 if (storage_taxable > 0 and contractor_taxable == 0) else 2
    tds_ledger = profile.tds_194i_ledger if (storage_taxable > 0 and contractor_taxable == 0) else profile.tds_194c_ledger
    tds_194c_amount = _round_half_up((contractor_taxable * 2.0) / 100.0) if contractor_taxable > 0 else 0
    tds_194i_amount = _round_half_up((storage_taxable * 10.0) / 100.0) if storage_taxable > 0 else 0
    tds_amount = int(tds_194c_amount + tds_194i_amount)

    tds_match = re.search(r"(?:TDS\s*(?:Amount|Deduction|Value)?|TDS\s*@\s*([0-9.]+)%?|\bLess\s*:?\s*TDS\b)[\s:₹Rs.-]*([0-9,]+\.?[0-9]*)", text, re.I)
    if tds_match:
        val_str = tds_match.group(2) or tds_match.group(1) or ""
        parsed_tds = _to_float(val_str)
        if parsed_tds > 0:
            tds_amount = _round_half_up(parsed_tds)

    # 8. Tax Breakdown
    gst_rate = 0.0 if is_unregistered_no_gst else 18.0
    total_tax = round((taxable_amount * gst_rate) / 100.0, 2)
    cgst_amount = 0.0 if is_interstate else round(total_tax / 2.0, 2)
    sgst_amount = 0.0 if is_interstate else round(total_tax / 2.0, 2)
    igst_amount = total_tax if is_interstate else 0.0

    # 9. Round Off
    round_off = 0.0
    round_match = re.search(r"(?:Round\s*Off|Rounding(?:\s*Amount)?)\s*[:]?\s*([+-]?[0-9,.]+(?:\.[0-9]{2})?)", text, re.I)
    if round_match and round_match.group(1):
        round_off = _to_float(round_match.group(1))

    computed_net = round(taxable_amount + (igst_amount if is_interstate else (cgst_amount + sgst_amount)), 2)
    if total_amount is not None and abs(total_amount - (computed_net + round_off)) <= 1.0:
        round_off = round(total_amount - computed_net, 2)
    if total_amount is None:
        total_amount = round(taxable_amount + total_tax + round_off, 2)

    # 10. Cost Centre
    cost_centre_info = extract_cost_centre_from_text(text, invoice_number, company_name)
    is_demo = is_demo_entry_company(company_name)
    vch_type = "Purchase"
    if not is_demo:
        if (
            cost_centre_info["tradeDirection"] == "Import"
            or cost_centre_info["costCategory"] == "Import"
            or (cost_centre_info["costCentreName"] and re.match(r"^BE\b", cost_centre_info["costCentreName"], re.I))
        ):
            vch_type = "Purchase - Import"
        else:
            vch_type = "Purchase - Export"

    raw_voucher = {
        "id": f"extracted-{int(time.time() * 1000)}",
        "detectedCompanyType": detected_company_type,
        "targetCompany": effective_company,
        "partyName": party_name,
        "partyLedgerName": party_name,
        "invoiceNumber": invoice_number,
        "date": date_str,
        "isEducationalMode": False,
        "voucherType": vch_type,
        "purchaseLedger": primary_category,
        "charges": final_charges,
        "hasTds": has_tds,
        "tdsMode": "in_purchase",
        "tdsSection": tds_section,
        "tdsRate": tds_rate,
        "tdsLedger": tds_ledger,
        "tds194CLedger": profile.tds_194c_ledger,
        "tds194ILedger": profile.tds_194i_ledger,
        "tds194CAmount": tds_194c_amount,
        "tds194IAmount": tds_194i_amount,
        "storageTaxable": storage_taxable,
        "contractorTaxable": contractor_taxable,
        "tdsAmount": tds_amount,
        "hasCostCentre": True,
        "costCategory": cost_centre_info["costCategory"] or ("Primary Cost Category" if is_demo else "Export"),
        "costCentreName": cost_centre_info["costCentreName"] or "0",
        "gstType": "interstate" if is_interstate else "intrastate",
        "gstRate": gst_rate,
        "taxableAmount": taxable_amount,
        "cgstLedger": profile.cgst_ledger,
        "cgstAmount": cgst_amount,
        "sgstLedger": profile.sgst_ledger,
        "sgstAmount": sgst_amount,
        "igstLedger": profile.igst_ledger,
        "igstAmount": igst_amount,
        "roundOff": round_off,
        "roundOffLedger": profile.round_off_ledger,
        "totalAmount": total_amount,
        "billType": "New Ref",
        "narration": invoice_number or "",
        "gstin": gstin,
        "isSez": False,
    }
    return adapt_voucher_to_company(raw_voucher, effective_company, preserve_existing_ledgers=True)


SAMPLE_BILLS: list[dict[str, Any]] = [
    {
        "partyName": "ADANI PORTS AND SEZ LTD",
        "partyLedgerName": "ADANI PORTS AND SEZ LTD",
        "gstin": "24AAACG7917K1ZH",
        "invoiceNumber": "MIE261100205",
        "date": "2026-12-01",
        "voucherType": "Purchase - Export",
        "costCategory": "Export",
        "costCentreName": "SB 4521098",
        "hasCostCentre": True,
        "hasTds": True,
        "tdsMode": "in_purchase",
        "gstType": "interstate",
        "gstRate": 18,
        "charges": [
            {"id": "s1", "description": "CFS Handling Charges", "category": "CFS Charges 18%", "ledgerName": "CFS Charges 18%", "amount": 12500.0},
        ],
        "roundOff": 0.0,
        "billType": "New Ref",
        "isSez": True,
    },
    {
        "partyName": "HIND TERMINALS PRIVATE LIMITED",
        "partyLedgerName": "HIND TERMINAL PVT LTD - WEIGHMENT",
        "gstin": "24AABCH4778A1ZV",
        "invoiceNumber": "M/MI/2627/00123",
        "date": "2026-12-01",
        "voucherType": "Purchase - Import",
        "costCategory": "IMPORT",
        "costCentreName": "BE 5082752",
        "hasCostCentre": True,
        "hasTds": True,
        "tdsMode": "in_purchase",
        "gstType": "intrastate",
        "gstRate": 18,
        "charges": [
            {"id": "s2", "description": "WEIGHTMENT CHARGES", "category": "Weightment Charges 18%", "ledgerName": "Weightment Charges 18%", "amount": 3039.72},
        ],
        "roundOff": 0.0,
        "billType": "New Ref",
        "isSez": False,
    },
    {
        "partyName": "Allcargo Terminals Limited  (GJ)",
        "partyLedgerName": "Allcargo Terminals Limited  (GJ)",
        "gstin": "24AAHCT1583D1ZI",
        "invoiceNumber": "ALL262700891",
        "date": "2026-12-01",
        "voucherType": "Purchase - Export",
        "costCategory": "Export",
        "costCentreName": "SB 7812340",
        "hasCostCentre": True,
        "hasTds": True,
        "tdsMode": "in_purchase",
        "gstType": "interstate",
        "gstRate": 18,
        "charges": [
            {"id": "s3", "description": "Empty Container Lift On Charges", "category": "Empty Container Lift On/off Expenses 18%", "ledgerName": "Empty Container Lift On/off Expenses 18%", "amount": 4500.0},
        ],
        "roundOff": 0.0,
        "billType": "New Ref",
        "isSez": False,
    },
]
