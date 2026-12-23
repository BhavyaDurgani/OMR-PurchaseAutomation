"""Live TallyPrime XML-over-HTTP Client, Master Matcher, Duplicate Checker & Diagnostics."""

from __future__ import annotations

import json
import os
import re
import xml.etree.ElementTree as ET
from typing import Any

import requests

from .ai_brain import learn_from_voucher_correction
from .pdf_storage import (
    build_target_pdf_path,
    delete_pdf_file,
    get_effective_pdf_save_dir,
    get_tally_bridge_token,
    get_tally_bridge_url,
    load_saved_pdfs_registry,
    record_saved_pdf,
    save_pdf_bytes,
    save_saved_pdfs_registry,
)
from .tally_generator import escape_xml, generate_full_tally_xml


def get_default_tally_url() -> str:
    return (os.getenv("TALLY_GATEWAY_URL") or os.getenv("VITE_TALLY_GATEWAY_URL") or "http://localhost:9000").strip()


def _resolve_post_target_and_headers(target_url: str, headers: dict[str, str] | None = None) -> tuple[str, dict[str, str]]:
    hdrs = dict(headers or {})
    bridge_url = get_tally_bridge_url()
    bridge_tok = get_tally_bridge_token()
    url = str(target_url or "").strip()
    if bridge_url:
        post_url = f"{bridge_url}/tally"
    elif url.lower().startswith("https://") and not url.rstrip("/").endswith("/tally"):
        post_url = f"{url.rstrip('/')}/tally"
    else:
        post_url = url
    if bridge_tok and (bridge_url or url.lower().startswith("https://")):
        hdrs["X-Bridge-Token"] = bridge_tok
    return post_url, hdrs


def _tally_post(target_url: str, data: bytes, headers: dict[str, str] | None = None, timeout: Any = 10.0) -> requests.Response:
    post_url, hdrs = _resolve_post_target_and_headers(target_url, headers)
    return requests.post(post_url, data=data, headers=hdrs, timeout=timeout)


def normalize_ledger_key(s: str | None) -> str:
    val = str(s or "").upper()
    val = val.replace("&", " AND ")
    val = re.sub(r"\bPVT\.?\s*LTD\.?\b", " PRIVATE LIMITED ", val)
    val = re.sub(r"\bPVT\.?\b", " PRIVATE ", val)
    val = re.sub(r"\bLTD\.?\b", " LIMITED ", val)
    val = re.sub(r"\bGUJ\.?\b", " GUJARAT ", val)
    val = re.sub(r"\b(?:EXPENSESS|EXPENSE|EXP\.?)\b", " EXPENSES ", val)
    val = re.sub(r"\b(?:CHGS\.?|CHARGE)\b", " CHARGES ", val)
    val = re.sub(r"\bLOGISTICS\b", " LOGISTIC ", val)
    val = re.sub(r"\bTERMINALS\b", " TERMINAL ", val)
    val = re.sub(r"\bSERVICES\b", " SERVICE ", val)
    val = re.sub(r"[^A-Z0-9]+", " ", val)
    val = re.sub(r"\s+", " ", val).strip()
    return val


def _decode_tally_response(res: requests.Response) -> str:
    """Decode TallyPrime HTTP XML bytes cleanly (handles raw cp1252 bytes like 0xA0 NBSP)."""
    raw = res.content or b""
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")):
        try:
            return raw.decode("utf-16")
        except UnicodeDecodeError:
            pass
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return raw.decode("cp1252", errors="replace")


def _parse_xml_safe(xml_text: str) -> ET.Element | None:
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", xml_text or "")
    if not cleaned.strip():
        return None
    if "UDF:" in cleaned and "xmlns:UDF" not in cleaned:
        cleaned = re.sub(r"<ENVELOPE\b", '<ENVELOPE xmlns:UDF="TallyUDF"', cleaned, count=1)
    try:
        return ET.fromstring(cleaned)
    except ET.ParseError:
        try:
            from lxml import etree as lxml_et
            l_root = lxml_et.fromstring(cleaned.encode("utf-8"), parser=lxml_et.XMLParser(recover=True))
            return ET.fromstring(lxml_et.tostring(l_root, encoding="unicode"))
        except Exception:
            return None


def resolve_open_tally_company(target_url: str, fallback_comp: str, detected_type: str = "") -> str:
    effective_type = detected_type or (
        "SPS" if re.search(r"SHREE\s*PARVATHY|SPS", fallback_comp or "", re.I)
        else ("OMR" if re.search(r"OMR", fallback_comp or "", re.I) else "")
    )
    if not effective_type:
        return fallback_comp

    xml = """<?xml version="1.0" encoding="utf-8"?>
<ENVELOPE>
  <HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE><ID>OMROpenCompanies</ID></HEADER>
  <BODY><DESC><STATICVARIABLES><SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT></STATICVARIABLES>
  <TDL><TDLMESSAGE><COLLECTION NAME="OMROpenCompanies"><TYPE>Company</TYPE><FETCH>Name</FETCH></COLLECTION></TDLMESSAGE></TDL>
  </DESC></BODY>
</ENVELOPE>"""
    try:
        res = _tally_post(target_url, data=xml.encode("utf-8"), headers={"Content-Type": "application/xml"}, timeout=2.5)
        if res.ok:
            root = _parse_xml_safe(_decode_tally_response(res))
            if root is not None:
                names = []
                for comp in root.iter("COMPANY"):
                    name = (comp.attrib.get("NAME") or comp.findtext("NAME") or "").strip()
                    if name:
                        names.append(name)
                if effective_type == "SPS":
                    for n in names:
                        if re.search(r"SHREE\s*PARVATHY|SPS", n, re.I):
                            return n
                elif effective_type == "OMR":
                    for n in names:
                        if re.search(r"OMR", n, re.I):
                            return n
    except Exception:
        pass
    return fallback_comp


def fetch_live_tally_master_hints(target_url: str, company_name: str) -> dict[str, list[str]] | None:
    from concurrent.futures import ThreadPoolExecutor

    def _fetch_group(grp: str) -> list[str]:
        xml = f"""<?xml version="1.0" encoding="utf-8"?>
<ENVELOPE>
  <HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE><ID>OMRHintLedgers</ID></HEADER>
  <BODY><DESC>
    <STATICVARIABLES><SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT><SVCURRENTCOMPANY>{escape_xml(company_name)}</SVCURRENTCOMPANY></STATICVARIABLES>
    <TDL><TDLMESSAGE><COLLECTION NAME="OMRHintLedgers"><TYPE>Ledger</TYPE><CHILDOF>{escape_xml(grp)}</CHILDOF><BELONGSTO>Yes</BELONGSTO><FETCH>Name</FETCH></COLLECTION></TDLMESSAGE></TDL>
  </DESC></BODY>
</ENVELOPE>"""
        res = _tally_post(target_url, data=xml.encode("utf-8"), headers={"Content-Type": "application/xml"}, timeout=(1.0, 3.0))
        if not res.ok:
            return []
        root = _parse_xml_safe(_decode_tally_response(res))
        if root is None:
            return []
        out = []
        for l_node in root.iter("LEDGER"):
            nm = (l_node.attrib.get("NAME") or l_node.findtext("NAME") or "").strip()
            if nm:
                out.append(nm)
        return out

    try:
        parties = _fetch_group("Sundry Creditors")
        with ThreadPoolExecutor(max_workers=2) as pool:
            f_dir = pool.submit(_fetch_group, "Direct Expenses")
            f_ind = pool.submit(_fetch_group, "Indirect Expenses")
            direct_exp = f_dir.result()
            indirect_exp = f_ind.result()
        expense_names = [
            n for n in dict.fromkeys([*direct_exp, *indirect_exp])
            if not re.search(r"\b(?:INCOME|REVENUE|DON'T USE|DONT USE)\b", n, re.I)
        ]
        if parties or expense_names:
            return {"partyNames": parties, "expenseNames": expense_names}
    except Exception:
        pass
    return None


def fetch_tally_cost_categories(target_url: str, company_name: str) -> list[str] | None:
    xml = f"""<?xml version="1.0" encoding="utf-8"?>
<ENVELOPE>
  <HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE><ID>OMRCostCategories</ID></HEADER>
  <BODY><DESC>
    <STATICVARIABLES><SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT><SVCURRENTCOMPANY>{escape_xml(company_name)}</SVCURRENTCOMPANY></STATICVARIABLES>
    <TDL><TDLMESSAGE><COLLECTION NAME="OMRCostCategories"><TYPE>CostCategory</TYPE><FETCH>Name</FETCH></COLLECTION></TDLMESSAGE></TDL>
  </DESC></BODY>
</ENVELOPE>"""
    try:
        res = _tally_post(target_url, data=xml.encode("utf-8"), headers={"Content-Type": "application/xml"}, timeout=3.0)
        if res.ok:
            root = _parse_xml_safe(_decode_tally_response(res))
            if root is not None:
                cats = [
                    (n.attrib.get("NAME") or n.findtext("NAME") or "").strip()
                    for n in root.iter("COSTCATEGORY")
                ]
                cats = [c for c in cats if c]
                if cats:
                    return cats
    except Exception:
        pass
    return None


def find_best_ledger_match(
    target_name: str,
    gstin: str,
    company_ledgers: dict[str, Any] | None,
    is_party: bool | None = None,
) -> dict[str, Any] | None:
    if not company_ledgers:
        return None
    if is_party is None:
        is_party = bool(gstin)

    def _is_debtor(entry: dict[str, Any]) -> bool:
        return bool(
            re.search(r"\b(?:DEBTORS|DEBTOR|DR)\b", entry.get("tallyName", ""), re.I)
            or re.search(r"\bDEBTOR", entry.get("parent", ""), re.I)
        )

    def _is_party_group(entry: dict[str, Any]) -> bool:
        return bool(
            entry.get("gstin")
            or re.search(r"\b(?:CREDITOR|DEBTOR|SUNDRY)\b", entry.get("parent", ""), re.I)
            or re.search(r"\b(?:PVT|LTD|LIMITED|LLP)\b|\(\s*(?:CR|DR)\s*\)|-\s*(?:CR|DR|CFS)\s*$", entry.get("tallyName", ""), re.I)
        )

    def _is_expense_or_tax(entry: dict[str, Any]) -> bool:
        return bool(re.search(r"\b(?:EXPENSE|INCOME|DUTIES|TAX|PURCHASE|SALES)\b", entry.get("parent", ""), re.I))

    def _is_wrong_kind(entry: dict[str, Any]) -> bool:
        if is_party:
            if _is_expense_or_tax(entry):
                return True
            if gstin and _is_debtor(entry):
                return True
            return False
        if _is_party_group(entry):
            return True
        t_upper = str(target_name or "").upper()
        c_upper = str(entry.get("tallyName") or "").upper()
        for kw in ("INCOME", "REVENUE", "SALES", "CREDITOR", "DEBTOR", "RECEIVABLE", "PAYABLE", "RCM", "NON GST", "UN REG", "URD", "DON'T USE", "DONT USE", "DO NOT USE"):
            if kw in c_upper and kw not in t_upper:
                return True
        return False

    clean_gstin = str(gstin or "").strip().upper()
    norm = normalize_ledger_key(target_name)
    noise = {"PRIVATE", "LIMITED", "AND", "CO", "LLP", "THE", "OF", "INDIA"}
    party_generic = noise | {"LOGISTIC", "LOGISTICS", "SERVICE", "SERVICES", "SHIPPING", "TERMINAL", "TERMINALS", "CONTAINER", "PARK", "MARINE", "FREIGHT", "AGENCIES", "AGENCY", "ENTERPRISES", "SOLUTIONS", "PORT", "PORTS", "CR", "DR"}
    exp_noise = noise | {"EXPENSES", "CHARGES", "18", "12", "5", "28", "0"}

    target_tokens = [t for t in norm.split(" ") if len(t) > 1]
    target_core = [t for t in target_tokens if t not in (noise if is_party else exp_noise)]
    target_distinctive = [t for t in target_tokens if t not in (party_generic if is_party else exp_noise)]

    if target_name and target_name in company_ledgers and not _is_wrong_kind(company_ledgers[target_name]):
        return company_ledgers[target_name]
    if norm and norm in company_ledgers and not _is_wrong_kind(company_ledgers[norm]):
        return company_ledgers[norm]

    by_gstin = company_ledgers.get("_byGstin", {})
    gstin_candidates = [e for e in by_gstin.get(clean_gstin, []) if not _is_wrong_kind(e)] if (is_party and clean_gstin) else []
    gstin_name_matched = [
        e for e in gstin_candidates
        if not target_distinctive or any(t in [x for x in (e.get("_norm") or "").split(" ") if len(x) > 1] for t in target_distinctive)
    ]
    if len(gstin_name_matched) == 1:
        return gstin_name_matched[0]
    if len(gstin_name_matched) > 1:
        best_g = gstin_name_matched[0]
        best_g_score = -1.0
        target_is_empty = bool(re.search(r"\bEMPTY\b", target_name or "", re.I))
        target_is_weigh = bool(re.search(r"\bWEIGH?TMENT\b", target_name or "", re.I))
        for e in gstin_name_matched:
            cand_tokens = [t for t in (e.get("_norm") or "").split(" ") if len(t) > 1]
            hits = sum(1 for t in target_core if t in cand_tokens)
            score = hits / len(target_core) if target_core else 0.0
            cand_name = e.get("tallyName", "")
            if target_is_empty and re.search(r"\bEMPTY\b", cand_name, re.I):
                score += 0.5
            if target_is_weigh and re.search(r"\bWEIGH?TMENT\b", cand_name, re.I):
                score += 0.5
            if score > best_g_score:
                best_g_score = score
                best_g = e
        return best_g

    all_entries = company_ledgers.get("_all", [])
    if norm and len(norm) >= 8:
        best_prefix = None
        best_len_diff = float("inf")
        for entry in all_entries:
            if _is_wrong_kind(entry):
                continue
            c_norm = entry.get("_norm") or ""
            if len(c_norm) < 8:
                continue
            if c_norm.startswith(norm) or norm.startswith(c_norm):
                diff = abs(len(c_norm) - len(norm))
                if diff < best_len_diff:
                    best_len_diff = diff
                    best_prefix = entry
        if best_prefix:
            return best_prefix

    if target_tokens:
        best = None
        best_score = 0.0
        for entry in all_entries:
            if _is_wrong_kind(entry):
                continue
            cand_tokens = [t for t in (entry.get("_norm") or "").split(" ") if len(t) > 1]
            if not cand_tokens:
                continue
            hits = sum(1 for t in target_tokens if t in cand_tokens)
            jaccard = hits / max(len(target_tokens), len(cand_tokens))
            core_hits = sum(1 for t in target_core if t in cand_tokens)
            core_cov = core_hits / len(target_core) if target_core else 0.0
            dist_hits = sum(1 for t in target_distinctive if t in cand_tokens)
            dist_cov = dist_hits / len(target_distinctive) if target_distinctive else 1.0
            if target_distinctive and dist_cov < 0.8:
                continue
            min_core = 2 if is_party else 1
            combined = max(jaccard, 0.75 + jaccard * 0.2 if (len(target_core) >= min_core and core_cov >= 0.85) else 0.0)
            if (jaccard >= 0.60 or (len(target_core) >= min_core and core_cov >= 0.85)) and combined > best_score:
                best_score = combined
                best = entry
        if best:
            return best

    if gstin_candidates:
        return gstin_candidates[0]
    return None


def _parse_ledger_nodes(xml_text: str) -> dict[str, Any] | None:
    root = _parse_xml_safe(xml_text)
    if root is None:
        return None
    ledger_nodes = list(root.iter("LEDGER"))
    if not ledger_nodes:
        return None
    ledger_map: dict[str, Any] = {"_all": [], "_byGstin": {}}

    def _tag_text(parent: ET.Element | None, tag: str) -> str | None:
        if parent is None:
            return None
        el = parent.find(f".//{tag}")
        if el is not None and el.text and el.text.strip():
            return el.text.strip()
        return None

    for l_node in ledger_nodes:
        l_name = (l_node.attrib.get("NAME") or _tag_text(l_node, "NAME") or "").strip()
        if not l_name:
            continue
        mailing_list = list(l_node.iter("LEDMAILINGDETAILS.LIST"))
        latest_mailing = mailing_list[-1] if mailing_list else None
        addr_source = latest_mailing if latest_mailing is not None else l_node
        addr_nodes = list(addr_source.iter("ADDRESS"))
        if not addr_nodes:
            addr_nodes = list(l_node.iter("ADDRESS"))
        address = list(dict.fromkeys((n.text or "").strip() for n in addr_nodes if n.text and n.text.strip()))

        gst_reg_list = list(l_node.iter("LEDGSTREGDETAILS.LIST"))
        latest_gst = gst_reg_list[-1] if gst_reg_list else None
        gstin = _tag_text(latest_gst, "GSTIN") or _tag_text(l_node, "PARTYGSTIN") or _tag_text(l_node, "GSTIN")
        gst_reg_type = _tag_text(latest_gst, "GSTREGISTRATIONTYPE") or _tag_text(l_node, "GSTREGISTRATIONTYPE")

        norm = normalize_ledger_key(l_name)
        entry = {
            "tallyName": l_name,
            "_norm": norm,
            "parent": _tag_text(l_node, "PARENT") or "",
            "address": address,
            "mailingName": _tag_text(latest_mailing, "MAILINGNAME") or _tag_text(l_node, "MAILINGNAME"),
            "state": _tag_text(latest_mailing, "STATE") or _tag_text(l_node, "LEDSTATENAME") or _tag_text(l_node, "PRIORSTATENAME"),
            "country": _tag_text(latest_mailing, "COUNTRY") or _tag_text(l_node, "COUNTRYNAME"),
            "gstin": gstin,
            "gstRegType": gst_reg_type,
        }
        ledger_map["_all"].append(entry)
        ledger_map[l_name] = entry
        if norm:
            ledger_map[norm] = entry
        if gstin:
            g_key = gstin.upper()
            ledger_map[f"GSTIN:{g_key}"] = entry
            ledger_map["_byGstin"].setdefault(g_key, []).append(entry)
    return ledger_map


def _merge_ledger_maps(base: dict[str, Any] | None, incoming: dict[str, Any] | None) -> dict[str, Any] | None:
    if not incoming:
        return base
    merged = base or {"_all": [], "_byGstin": {}}
    seen = {e["tallyName"] for e in merged["_all"]}
    for entry in incoming.get("_all", []):
        if entry["tallyName"] not in seen:
            seen.add(entry["tallyName"])
            merged["_all"].append(entry)
        merged[entry["tallyName"]] = entry
        if entry.get("_norm"):
            merged[entry["_norm"]] = entry
        if entry.get("gstin"):
            g_key = entry["gstin"].upper()
            merged[f"GSTIN:{g_key}"] = entry
            lst = merged["_byGstin"].setdefault(g_key, [])
            if not any(e["tallyName"] == entry["tallyName"] for e in lst):
                lst.append(entry)
    return merged


def fetch_tally_ledger_details(target_url: str, company_name: str, vchs: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, Any] | None]:
    details_map: dict[str, Any] = {}
    party_names = list({v.get("partyledgername") or v.get("partyname") or v.get("partyName") for v in vchs if (v.get("partyledgername") or v.get("partyname") or v.get("partyName"))})
    if not party_names:
        return details_map, None

    def _all_matched(ledgers: dict[str, Any] | None) -> bool:
        if not ledgers:
            return False
        for v in vchs:
            pn = v.get("partyledgername") or v.get("partyname") or v.get("partyName")
            if pn and not find_best_ledger_match(pn, v.get("partygstin") or "", ledgers, is_party=True):
                return False
            for e in v.get("ledgerentries") or []:
                if not e.get("ispartyledger") and e.get("ledgername") and not find_best_ledger_match(e["ledgername"], "", ledgers, is_party=False):
                    return False
        return True

    company_ledgers: dict[str, Any] | None = None
    generic_words = {"THE", "AND", "FOR", "PVT", "LTD", "PRIVATE", "LIMITED", "INDIA", "LOGISTICS", "SERVICES", "SHIPPING", "CONTAINER", "TERMINAL", "TERMINALS", "PORT", "PORTS", "PARK", "CHARGES", "EXPENSES", "EXPENSE", "18%", "18", "INPUT", "CR", "DR"}

    lookup_targets = []
    for v in vchs:
        pn = v.get("partyledgername") or v.get("partyname") or v.get("partyName") or ""
        pg = str(v.get("partygstin") or "").strip()
        if pn or pg:
            lookup_targets.append({"name": pn, "gstin": pg, "isParty": True})
        for e in v.get("ledgerentries") or []:
            if not e.get("ispartyledger") and e.get("ledgername"):
                lookup_targets.append({"name": e["ledgername"], "gstin": "", "isParty": False})

    for target in lookup_targets:
        pn = target["name"]
        pg = target["gstin"]
        if not pn and not pg:
            continue
        if company_ledgers and find_best_ledger_match(pn, pg, company_ledgers, is_party=target["isParty"]):
            continue
        words = [w for w in re.sub(r"[^A-Za-z0-9\s]", " ", pn).strip().split() if len(w) > 2]
        first_word = next((w for w in words if w.upper() not in generic_words), words[0] if words else "")
        parts = [f'$Name = "{escape_xml(pn)}"']
        if pg:
            parts.append(f'$PartyGSTIN = "{escape_xml(pg)}"')
        if first_word:
            parts.append(f'$Name Containing "{escape_xml(first_word)}"')
        filter_expr = " OR ".join(parts)
        single_xml = f"""<?xml version="1.0" encoding="utf-8"?>
<ENVELOPE>
  <HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE><ID>OMRSinglePartyLedger</ID></HEADER>
  <BODY><DESC>
    <STATICVARIABLES><SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT><SVCURRENTCOMPANY>{escape_xml(company_name)}</SVCURRENTCOMPANY></STATICVARIABLES>
    <TDL><TDLMESSAGE>
      <COLLECTION NAME="OMRSinglePartyLedger">
        <TYPE>Ledger</TYPE>
        <FILTER>OMRSinglePartyFilter</FILTER>
        <FETCH>Name, Parent, MailingName, LedStateName, CountryName, PartyGSTIN, GSTRegistrationType, Address, LedMailingDetails.*, LedGstRegDetails.*</FETCH>
      </COLLECTION>
      <SYSTEM TYPE="Formulae" NAME="OMRSinglePartyFilter">{filter_expr}</SYSTEM>
    </TDLMESSAGE></TDL>
  </DESC></BODY>
</ENVELOPE>"""
        try:
            r1 = _tally_post(target_url, data=single_xml.encode("utf-8"), headers={"Content-Type": "application/xml"}, timeout=5.0)
            if r1.ok:
                parsed = _parse_ledger_nodes(_decode_tally_response(r1))
                if parsed and parsed["_all"]:
                    company_ledgers = _merge_ledger_maps(company_ledgers, parsed)
        except Exception:
            pass

    if not _all_matched(company_ledgers):
        for grp in ("Sundry Creditors", "Direct Expenses", "Indirect Expenses", "Duties & Taxes", "Purchase Accounts"):
            if _all_matched(company_ledgers):
                break
            grp_xml = f"""<?xml version="1.0" encoding="utf-8"?>
<ENVELOPE>
  <HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE><ID>OMRGroupLedgers</ID></HEADER>
  <BODY><DESC>
    <STATICVARIABLES><SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT><SVCURRENTCOMPANY>{escape_xml(company_name)}</SVCURRENTCOMPANY></STATICVARIABLES>
    <TDL><TDLMESSAGE>
      <COLLECTION NAME="OMRGroupLedgers">
        <TYPE>Ledger</TYPE>
        <CHILDOF>{escape_xml(grp)}</CHILDOF>
        <BELONGSTO>Yes</BELONGSTO>
        <FETCH>Name, Parent, MailingName, LedStateName, CountryName, PartyGSTIN, GSTRegistrationType, Address, LedMailingDetails.*, LedGstRegDetails.*</FETCH>
      </COLLECTION>
    </TDLMESSAGE></TDL>
  </DESC></BODY>
</ENVELOPE>"""
            try:
                res = _tally_post(target_url, data=grp_xml.encode("utf-8"), headers={"Content-Type": "application/xml"}, timeout=12.0)
                if res.ok:
                    parsed = _parse_ledger_nodes(_decode_tally_response(res))
                    if parsed:
                        company_ledgers = _merge_ledger_maps(company_ledgers, parsed)
            except Exception:
                pass

    if company_ledgers:
        for v in vchs:
            pn = v.get("partyledgername") or v.get("partyname") or v.get("partyName")
            if not pn:
                continue
            match = find_best_ledger_match(pn, v.get("partygstin") or "", company_ledgers, is_party=True)
            if match:
                details_map[pn] = match
                details_map[pn.upper()] = match
                if match.get("tallyName"):
                    details_map[match["tallyName"]] = match
                    details_map[match["tallyName"].upper()] = match

    return details_map, company_ledgers


def remap_vouchers_with_tally(
    raw_vchs: list[dict[str, Any]],
    target_url: str,
    fallback_comp: str,
    detected_type: str = "",
    pdf_save_dir: str | None = None,
) -> tuple[str, list[dict[str, Any]], dict[str, Any], str | None]:
    comp = resolve_open_tally_company(target_url, fallback_comp, detected_type)
    party_details_map, company_ledgers = fetch_tally_ledger_details(target_url, comp, raw_vchs)
    live_cats = fetch_tally_cost_categories(target_url, comp)

    def _resolve_cat(wanted: str) -> str:
        if not live_cats:
            return wanted
        for c in live_cats:
            if c.lower() == str(wanted or "").lower():
                return c
        for c in live_cats:
            if re.search(r"primary\s*cost\s*category", c, re.I):
                return c
        return live_cats[0]

    default_cost_cat = _resolve_cat("Export") if live_cats else None
    current_pdf_dir = pdf_save_dir or get_effective_pdf_save_dir()

    vchs = []
    for v in raw_vchs:
        pn = v.get("partyledgername") or v.get("partyname") or ""
        p_match = find_best_ledger_match(pn, v.get("partygstin") or "", company_ledgers, is_party=True) if company_ledgers else None
        exact_party = p_match["tallyName"] if p_match else pn
        if exact_party.upper().startswith("HIND TERMINAL PVT LTD - EMPTY") and "{" in exact_party:
            exact_party = "HIND TERMINAL PVT LTD - EXPORT/IMPORT/EMPTY -CR"

        exp_only = [e for e in (v.get("ledgerentries") or []) if not e.get("ispartyledger") and e.get("isdeemedpositive") and not re.search(r"igst|cgst|sgst|tds|round", str(e.get("ledgername") or ""), re.I)]
        if (
            re.search(r"SHREE\s*PARVATHY|SPS", comp, re.I)
            and re.search(r"HIND\s*(?:TERMINALS?|CFS)", exact_party, re.I)
            and re.search(r"\bM2?\s*/\s*MI\b", str(v.get("vouchernumber") or ""), re.I)
            and len(exp_only) == 1
            and re.search(r"weigh?tment", str(exp_only[0].get("ledgername") or ""), re.I)
        ):
            w_match = find_best_ledger_match("HIND TERMINAL PVT LTD - WEIGHMENT", "", company_ledgers, is_party=True) if company_ledgers else None
            exact_party = w_match["tallyName"] if w_match else "HIND TERMINAL PVT LTD - WEIGHMENT"

        updated_entries = []
        for e in v.get("ledgerentries") or []:
            if e.get("ispartyledger"):
                mapped_ledger = exact_party
            else:
                e_match = find_best_ledger_match(e.get("ledgername") or "", "", company_ledgers, is_party=False) if company_ledgers else None
                mapped_ledger = e_match["tallyName"] if e_match else e.get("ledgername")

            e_copy = dict(e)
            e_copy["ledgername"] = mapped_ledger
            if e_copy.get("categoryallocations"):
                e_copy["categoryallocations"] = [
                    {**ca, "category": _resolve_cat(ca.get("category", ""))}
                    for ca in e_copy["categoryallocations"]
                ]
            updated_entries.append(e_copy)

        v_copy = dict(v)
        v_copy["partyname"] = exact_party
        v_copy["partyledgername"] = exact_party
        v_copy["ledgerentries"] = updated_entries
        if current_pdf_dir and (v.get("attachedPdfName") or v.get("attachedPdfPath")):
            v_copy["attachedPdfPath"] = build_target_pdf_path(current_pdf_dir, v.get("attachedPdfName") or v.get("attachedPdfPath") or "")
        if p_match and p_match.get("gstRegType"):
            v_copy["gstregistrationtype"] = p_match["gstRegType"]
        if v.get("costCategory"):
            v_copy["costCategory"] = _resolve_cat(v["costCategory"])
        vchs.append(v_copy)

    return comp, vchs, party_details_map, default_cost_cat


def fetch_existing_tally_invoices(target_url: str, comp: str) -> tuple[set[str], bool]:
    """Fetch normalized VoucherNumber & Reference values for all Purchase vouchers in Tally."""
    def _nk(s: str) -> str:
        return re.sub(r"[^A-Z0-9]", "", str(s or "").strip().upper())

    existing_inv: set[str] = set()
    live_checked = False
    xml = f"""<?xml version="1.0" encoding="utf-8"?>
<ENVELOPE>
  <HEADER><VERSION>1</VERSION><TALLYREQUEST>Export</TALLYREQUEST><TYPE>Collection</TYPE><ID>OMRExistingVouchers</ID></HEADER>
  <BODY>
    <DESC>
      <STATICVARIABLES>
        <SVEXPORTFORMAT>$$SysName:XML</SVEXPORTFORMAT>
        <SVCURRENTCOMPANY>{escape_xml(comp)}</SVCURRENTCOMPANY>
        <SVFROMDATE>20200401</SVFROMDATE>
        <SVTODATE>20350331</SVTODATE>
      </STATICVARIABLES>
      <TDL>
        <TDLMESSAGE>
          <COLLECTION NAME="OMRExistingVouchers">
            <TYPE>Voucher</TYPE>
            <FETCH>VoucherNumber, Reference, PartyLedgerName, VoucherTypeName, IsCancelled, IsDeleted</FETCH>
          </COLLECTION>
        </TDLMESSAGE>
      </TDL>
    </DESC>
  </BODY>
</ENVELOPE>"""
    try:
        res = _tally_post(target_url, data=xml.encode("utf-8"), headers={"Content-Type": "application/xml"}, timeout=10.0)
        if res.ok:
            root = _parse_xml_safe(_decode_tally_response(res))
            if root is not None:
                live_checked = True
                for node in root.iter("VOUCHER"):
                    if (node.findtext("ISCANCELLED") or "").strip().lower() == "yes":
                        continue
                    if (node.findtext("ISDELETED") or "").strip().lower() == "yes":
                        continue
                    v_type = (node.findtext("VOUCHERTYPENAME") or node.attrib.get("VCHTYPE") or "").strip()
                    if v_type and not re.search(r"purchase", v_type, re.I):
                        continue
                    v_no = _nk(node.findtext("VOUCHERNUMBER") or node.attrib.get("VOUCHERNUMBER") or "")
                    ref_no = _nk(node.findtext("REFERENCE") or node.attrib.get("REFERENCE") or "")
                    if len(v_no) >= 2:
                        existing_inv.add(v_no)
                    if len(ref_no) >= 2:
                        existing_inv.add(ref_no)
    except Exception:
        pass
    return existing_inv, live_checked


def sync_deleted_tally_pdfs(
    target_url: str,
    comp: str,
    existing_inv: set[str] | None = None,
    live_checked: bool = False,
    created_invoices_registry: dict[str, list[str]] | None = None,
) -> list[str]:
    """
    If a previously imported voucher was deleted from Tally, delete its saved PDF
    from disk/UNC share and remove it from the local registries.
    """
    if existing_inv is None:
        existing_inv, live_checked = fetch_existing_tally_invoices(target_url, comp)
    if not live_checked:
        return []

    reg = load_saved_pdfs_registry()
    comp_map = reg.get(comp, {})
    if not comp_map:
        return []

    deleted_paths: list[str] = []
    bridge_delete_queue: list[str] = []
    bridge_url = get_tally_bridge_url()
    changed = False
    for norm_inv, pdf_path in list(comp_map.items()):
        if norm_inv not in existing_inv:
            if bridge_url:
                bridge_delete_queue.append(pdf_path)
                deleted_paths.append(pdf_path)
            elif delete_pdf_file(pdf_path):
                deleted_paths.append(pdf_path)
            del comp_map[norm_inv]
            changed = True
            if created_invoices_registry is not None and comp in created_invoices_registry:
                created_invoices_registry[comp] = [
                    x for x in created_invoices_registry[comp] if x != norm_inv
                ]

    if bridge_url and bridge_delete_queue:
        try:
            hdrs = {"Content-Type": "application/json"}
            tok = get_tally_bridge_token()
            if tok:
                hdrs["X-Bridge-Token"] = tok
            requests.post(f"{bridge_url}/delete-pdfs", json={"paths": bridge_delete_queue}, headers=hdrs, timeout=10.0)
        except Exception:
            pass

    if changed:
        reg[comp] = comp_map
        save_saved_pdfs_registry(reg)
    return deleted_paths


def find_duplicate_vouchers_in_tally(
    target_url: str,
    comp: str,
    vchs: list[dict[str, Any]],
    created_invoices_registry: dict[str, list[str]] | None = None,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    def _nk(s: str) -> str:
        return re.sub(r"[^A-Z0-9]", "", str(s or "").strip().upper())

    existing_inv, live_checked = fetch_existing_tally_invoices(target_url, comp)
    if live_checked:
        sync_deleted_tally_pdfs(target_url, comp, existing_inv, live_checked, created_invoices_registry)

    if not live_checked and created_invoices_registry:
        for inv in created_invoices_registry.get(comp, []):
            existing_inv.add(inv)

    seen_in_batch: set[str] = set()
    fresh_vchs: list[dict[str, Any]] = []
    duplicates: list[dict[str, str]] = []
    for v in vchs:
        inv = v.get("vouchernumber") or v.get("reference") or ""
        n_inv = _nk(inv)
        is_dup_batch = bool(n_inv and n_inv in seen_in_batch)
        is_dup_tally = bool(n_inv and len(n_inv) >= 2 and n_inv in existing_inv)
        if is_dup_batch or is_dup_tally:
            duplicates.append({
                "invoiceNumber": inv,
                "partyName": v.get("partyledgername") or v.get("partyname") or "Unknown Party",
                "reason": "Duplicate invoice number in batch" if is_dup_batch else f"Voucher for invoice {inv} already exists in Tally ({comp})",
            })
        else:
            if n_inv:
                seen_in_batch.add(n_inv)
            fresh_vchs.append(v)

    return fresh_vchs, duplicates


def send_vouchers_to_tally(
    json_data: dict[str, Any],
    tally_url: str,
    import_mode: str = "xml",
    auto_create_ledgers: bool = False,
    active_voucher: dict[str, Any] | None = None,
    batch_vouchers: list[dict[str, Any]] | None = None,
    pending_pdfs: dict[str, tuple[str, bytes]] | None = None,
    pdf_save_dir: str | None = None,
    created_invoices_registry: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    raw_vchs = json_data.get("tallymessage") or []
    fallback_comp = (json_data.get("header") or {}).get("company") or "OMR SHIPPING INDIA PRIVATE LIMITED - 26-27"
    batch_vouchers = batch_vouchers or []
    pending_pdfs = pending_pdfs or {}
    if created_invoices_registry is None:
        created_invoices_registry = {}

    groups: dict[str, dict[str, Any]] = {}
    for idx, v in enumerate(raw_vchs):
        src = batch_vouchers[idx] if (len(batch_vouchers) == len(raw_vchs)) else (active_voucher if len(raw_vchs) == 1 else None)
        comp_hint = (src or {}).get("targetCompany") or fallback_comp
        d_type = (src or {}).get("detectedCompanyType") or (
            "SPS" if re.search(r"SHREE\s*PARVATHY|SPS", comp_hint, re.I)
            else ("OMR" if re.search(r"OMR", comp_hint, re.I) else "DEFAULT")
        )
        if d_type not in groups:
            default_comp = (
                "SHREE PARVATHY SHIPPING -26-27" if d_type == "SPS"
                else ("OMR SHIPPING INDIA PRIVATE LIMITED - 26-27" if d_type == "OMR" else fallback_comp)
            )
            groups[d_type] = {
                "dType": "" if d_type == "DEFAULT" else d_type,
                "fallback": (src or {}).get("targetCompany") or default_comp,
                "vchs": [],
                "srcs": [],
            }
        groups[d_type]["vchs"].append(v)
        groups[d_type]["srcs"].append(src)

    responses: list[dict[str, Any]] = []
    logs: list[str] = []

    def _log(msg: str) -> None:
        print(msg)
        logs.append(msg)

    for grp in groups.values():
        non_zero_vchs = []
        non_zero_srcs = []
        zero_skipped: list[str] = []
        for idx, gv in enumerate(grp["vchs"]):
            entries = gv.get("ledgerentries") or []
            has_nonzero = any(abs(float(e.get("amount") or 0)) > 0.005 for e in entries)
            if not has_nonzero:
                inv_lbl = gv.get("vouchernumber") or gv.get("reference") or f"Voucher #{idx + 1}"
                zero_skipped.append(inv_lbl)
                _log(f"[Validation] Blocked {inv_lbl}: Zero amount / no accounting entries")
            else:
                non_zero_vchs.append(gv)
                non_zero_srcs.append(grp["srcs"][idx] if idx < len(grp["srcs"]) else None)
        if not non_zero_vchs:
            responses.append({
                "comp": grp["fallback"],
                "blocked": True,
                "text": "⚠ Blocked Zero-Amount Voucher(s) (no accounting entries):\n" + "\n".join(f"• {z}" for z in zero_skipped),
            })
            continue
        grp["vchs"] = non_zero_vchs
        grp["srcs"] = non_zero_srcs

        comp, remapped_vchs, party_details_map, default_cost_cat = remap_vouchers_with_tally(
            grp["vchs"], tally_url, grp["fallback"], grp["dType"], pdf_save_dir
        )
        vchs, dup_vchs = find_duplicate_vouchers_in_tally(tally_url, comp, remapped_vchs, created_invoices_registry)
        for d in dup_vchs:
            _log(f"[DuplicateCheck] Blocked {d['invoiceNumber']} ({d['partyName']}): {d['reason']}")
        if not vchs:
            dup_list = "\n".join(f"• {d['invoiceNumber']} ({d['partyName']}) — {d['reason']}" for d in dup_vchs)
            responses.append({"comp": comp, "blocked": True, "text": f"⚠ Duplicate Invoice Blocked ({comp}):\n{dup_list}"})
            continue

        skipped_note = ""
        if dup_vchs:
            dup_list = "\n".join(f"• {d['invoiceNumber']} ({d['partyName']}) — {d['reason']}" for d in dup_vchs)
            skipped_note = f"\n\n⚠ Skipped {len(dup_vchs)} Duplicate Invoice(s):\n{dup_list}"

        _log(f"[TallySend] Sending {len(vchs)} voucher(s) to \"{comp}\" via {import_mode.upper()}...")

        xml_str = generate_full_tally_xml(
            vchs,
            company_name=comp,
            auto_create_ledgers=auto_create_ledgers,
            party_details_map=party_details_map,
            default_cost_category=default_cost_cat or "",
        )

        post_timeout = max(45.0, min(180.0, len(vchs) * 5.0))
        try:
            if import_mode == "xml":
                res = _tally_post(tally_url, data=xml_str.encode("utf-8"), headers={"Content-Type": "application/xml"}, timeout=post_timeout)
            else:
                if auto_create_ledgers:
                    try:
                        _tally_post(tally_url, data=xml_str.encode("utf-8"), headers={"Content-Type": "application/xml"}, timeout=post_timeout)
                    except Exception:
                        pass
                enriched_vchs = []
                for v in vchs:
                    key = v.get("partyledgername") or v.get("partyname") or ""
                    fetched = party_details_map.get(key) or party_details_map.get(key.upper()) or {}
                    mailing = fetched.get("mailingName") or v.get("partymailingname") or v.get("partyname") or key
                    state = fetched.get("state") or v.get("statename")
                    country = fetched.get("country") or v.get("countryofresidence") or "India"
                    gstin = fetched.get("gstin") or v.get("partygstin") or ""
                    ev = {**v, "partymailingname": mailing, "countryofresidence": country, "consigneecountryname": country, "consigneename": v.get("consigneename") or v.get("partyname") or key, "consigneemailingname": mailing}
                    if state:
                        ev["statename"] = state
                        ev["placeofsupply"] = v.get("placeofsupply") or state
                        ev["consigneestatename"] = state
                    if gstin:
                        ev["partygstin"] = gstin
                        ev["consigneegstin"] = gstin
                    if fetched.get("gstRegType"):
                        ev["gstregistrationtype"] = fetched["gstRegType"]
                    if fetched.get("address"):
                        ev["address"] = fetched["address"]
                        ev["basicbuyeraddress"] = fetched["address"]
                        ev["consigneeaddress"] = fetched["address"]
                    enriched_vchs.append(ev)

                payload = {**json_data, "header": {**(json_data.get("header") or {}), "company": comp}, "tallymessage": enriched_vchs}
                res = _tally_post(
                    tally_url,
                    data=json.dumps(payload, indent=2).encode("utf-8"),
                    headers={"Content-Type": "application/json", "tallyrequest": "Import", "type": "Data", "id": "Vouchers"},
                    timeout=post_timeout,
                )
        except requests.exceptions.Timeout:
            _log(f"[TallySend] Timed out after {int(post_timeout)}s waiting for TallyPrime ({comp})")
            return {
                "ok": False,
                "text": f"TallyPrime took longer than {int(post_timeout)}s to respond for \"{comp}\". Check if TallyPrime has an open modal/dialog or is still importing, then verify in Day Book before retrying.",
                "logs": logs,
            }
        except requests.exceptions.RequestException as exc:
            _log(f"[TallySend] Connection error for \"{comp}\": {exc}")
            return {
                "ok": False,
                "text": f"Connection error talking to TallyPrime ({tally_url}): {exc}",
                "logs": logs,
            }

        text = _decode_tally_response(res)

        # Auto-retry with 1st-of-month date if TallyPrime EDU rejects date
        if res.ok and import_mode == "xml" and re.search(r"Voucher\s*date\s*is\s*missing", text, re.I):
            edu_vchs = []
            for v in vchs:
                d = str(v.get("date") or "")
                clamped = (d[:6] + "01") if (len(d) == 8 and d[6:8] not in ("01", "02", "31")) else d
                edu_vchs.append({**v, "date": clamped, "effectivedate": clamped, "referencedate": clamped})
            edu_xml = generate_full_tally_xml(
                edu_vchs,
                company_name=comp,
                auto_create_ledgers=auto_create_ledgers,
                party_details_map=party_details_map,
                default_cost_category=default_cost_cat or "",
            )
            try:
                retry_res = _tally_post(tally_url, data=edu_xml.encode("utf-8"), headers={"Content-Type": "application/xml"}, timeout=post_timeout)
                if retry_res.ok:
                    res = retry_res
                    text = _decode_tally_response(retry_res)
            except requests.exceptions.RequestException:
                pass

        if not res.ok:
            _log(f"[TallySend] Failed HTTP {res.status_code} for \"{comp}\"")
            return {
                "ok": False,
                "text": f"Connection failed (HTTP {res.status_code}):\nTally Prime is not running or HTTP Server is not enabled on port 9000.\nConfiguration: F1 (Help) -> Settings -> Connectivity -> Client/Server -> Both / Port 9000.",
                "logs": logs,
            }

        c_match = re.search(r"<CREATED>\s*(\d+)\s*</CREATED>", text, re.I) or re.search(r'"created"\s*:\s*(\d+)', text, re.I)
        e_match = re.search(r"<EXCEPTIONS>\s*(\d+)\s*</EXCEPTIONS>", text, re.I) or re.search(r'"exceptions"\s*:\s*(\d+)', text, re.I)
        err_match = re.search(r"<ERRORS>\s*(\d+)\s*</ERRORS>", text, re.I) or re.search(r'"errors"\s*:\s*(\d+)', text, re.I)
        created_num = int(c_match.group(1)) if c_match else 0
        exc_num = int(e_match.group(1)) if e_match else 0
        err_num = int(err_match.group(1)) if err_match else 0
        _log(f"[TallySend] Response for \"{comp}\": CREATED={created_num}, ERRORS={err_num}, EXCEPTIONS={exc_num}")

        saved_pdf_notes = ""
        if created_num > 0:
            reg = set(created_invoices_registry.get(comp, []))
            for rv in vchs:
                nk = re.sub(r"[^A-Z0-9]", "", str(rv.get("vouchernumber") or rv.get("reference") or "").strip().upper())
                if len(nk) >= 2:
                    reg.add(nk)
            created_invoices_registry[comp] = list(reg)

            current_pdf_dir = pdf_save_dir or get_effective_pdf_save_dir()
            _log(f"[PDFSave] Saving {len(vchs)} PDF(s) to \"{current_pdf_dir or 'TallyPDFs'}\"...")
            saved_paths: list[str] = []
            save_errors: list[str] = []
            for r_idx, rv in enumerate(vchs):
                src = next((s for s in grp["srcs"] if s and (s.get("invoiceNumber") or "") == (rv.get("vouchernumber") or rv.get("reference") or "")), None)
                if src is None and r_idx < len(grp["srcs"]):
                    src = grp["srcs"][r_idx]
                if src is None:
                    src = active_voucher
                if src:
                    learn_from_voucher_correction({
                        **src,
                        "partyLedgerName": rv.get("partyledgername") or src.get("partyLedgerName"),
                        "partyName": rv.get("partyledgername") or src.get("partyName"),
                    })
                    pending = (
                        pending_pdfs.get(src.get("id", ""))
                        or pending_pdfs.get(src.get("sourceFileName", ""))
                        or pending_pdfs.get(rv.get("attachedPdfName", ""))
                    )
                    if pending:
                        fname, pbytes = pending
                        try:
                            save_res = save_pdf_bytes(fname, pbytes, target_dir=current_pdf_dir)
                            saved_paths.append(save_res["fullPath"])
                            inv_no = str(rv.get("vouchernumber") or rv.get("reference") or src.get("invoiceNumber") or "")
                            record_saved_pdf(comp, inv_no, save_res["fullPath"])
                            _log(f"[PDFSave] Saved: {save_res['fullPath']}")
                        except Exception as exc:
                            save_errors.append(f"{fname}: {exc}")
                            _log(f"[PDFSave] Failed {fname}: {exc}")
                    else:
                        _log(f"[PDFSave] No pending PDF bytes for {rv.get('vouchernumber') or src.get('invoiceNumber') or 'voucher'}")

            if saved_paths:
                saved_pdf_notes += "\n\n📎 Saved PDF(s) for Tally View:\n" + "\n".join(f"• {p}" for p in saved_paths)
            if save_errors:
                saved_pdf_notes += f'\n\n⚠ Failed to save PDF(s) to "{current_pdf_dir or "TallyPDFs"}":\n' + "\n".join(f"• {e}" for e in save_errors)

        responses.append({"comp": comp, "blocked": False, "text": f"{text}{skipped_note}{saved_pdf_notes}"})

    combined_text = (
        responses[0]["text"]
        if len(responses) == 1
        else "\n".join(f"<!-- Company: {r['comp']} -->\n{r['text']}" for r in responses)
    )
    all_blocked = bool(responses) and all(r.get("blocked") for r in responses)
    return {"ok": not all_blocked, "text": combined_text or "Voucher sent to Tally successfully!", "logs": logs}


def prepare_xml_downloads(
    json_data: dict[str, Any],
    tally_url: str,
    file_name: str = "tally_import",
    auto_create_ledgers: bool = False,
    active_voucher: dict[str, Any] | None = None,
    batch_vouchers: list[dict[str, Any]] | None = None,
    pdf_save_dir: str | None = None,
    created_invoices_registry: dict[str, list[str]] | None = None,
) -> dict[str, Any]:
    """Remap vouchers with live Tally masters, filter duplicates, and build per-company XML files."""
    raw_vchs = json_data.get("tallymessage") or []
    fallback_comp = (json_data.get("header") or {}).get("company") or "OMR SHIPPING INDIA PRIVATE LIMITED - 26-27"
    batch_vouchers = batch_vouchers or []

    groups: dict[str, dict[str, Any]] = {}
    for idx, v in enumerate(raw_vchs):
        src = batch_vouchers[idx] if (len(batch_vouchers) == len(raw_vchs)) else (active_voucher if len(raw_vchs) == 1 else None)
        comp_hint = (src or {}).get("targetCompany") or fallback_comp
        d_type = (src or {}).get("detectedCompanyType") or (
            "SPS" if re.search(r"SHREE\s*PARVATHY|SPS", comp_hint, re.I)
            else ("OMR" if re.search(r"OMR", comp_hint, re.I) else "DEFAULT")
        )
        if d_type not in groups:
            default_comp = (
                "SHREE PARVATHY SHIPPING -26-27" if d_type == "SPS"
                else ("OMR SHIPPING INDIA PRIVATE LIMITED - 26-27" if d_type == "OMR" else fallback_comp)
            )
            groups[d_type] = {
                "dType": "" if d_type == "DEFAULT" else d_type,
                "fallback": (src or {}).get("targetCompany") or default_comp,
                "vchs": [],
            }
        groups[d_type]["vchs"].append(v)

    files: list[dict[str, str]] = []
    warnings: list[str] = []
    for grp in groups.values():
        non_zero_vchs = []
        non_zero_srcs = []
        zero_skipped: list[str] = []
        for idx, gv in enumerate(grp["vchs"]):
            entries = gv.get("ledgerentries") or []
            has_nonzero = any(abs(float(e.get("amount") or 0)) > 0.005 for e in entries)
            if not has_nonzero:
                inv_lbl = gv.get("vouchernumber") or gv.get("reference") or f"Voucher #{idx + 1}"
                zero_skipped.append(inv_lbl)
                _log(f"[Validation] Blocked {inv_lbl}: Zero amount / no accounting entries")
            else:
                non_zero_vchs.append(gv)
                non_zero_srcs.append(grp["srcs"][idx] if idx < len(grp["srcs"]) else None)
        if not non_zero_vchs:
            responses.append({
                "comp": grp["fallback"],
                "blocked": True,
                "text": "⚠ Blocked Zero-Amount Voucher(s) (no accounting entries):\n" + "\n".join(f"• {z}" for z in zero_skipped),
            })
            continue
        grp["vchs"] = non_zero_vchs
        grp["srcs"] = non_zero_srcs

        comp, remapped_vchs, party_details_map, default_cost_cat = remap_vouchers_with_tally(
            grp["vchs"], tally_url, grp["fallback"], grp["dType"], pdf_save_dir
        )
        fresh_vchs, dup_vchs = find_duplicate_vouchers_in_tally(tally_url, comp, remapped_vchs, created_invoices_registry)
        if dup_vchs:
            dup_list = "; ".join(f"{d['invoiceNumber']} ({d['partyName']})" for d in dup_vchs)
            if not fresh_vchs:
                warnings.append(f"Blocked all duplicate(s) for {comp}: {dup_list}")
                continue
            warnings.append(f"Skipped {len(dup_vchs)} duplicate(s) for {comp}: {dup_list}")

        xml_str = generate_full_tally_xml(
            fresh_vchs,
            company_name=comp,
            auto_create_ledgers=auto_create_ledgers,
            party_details_map=party_details_map,
            default_cost_category=default_cost_cat or "",
        )
        out_name = f"{file_name}_{grp['dType'] or 'TALLY'}.xml" if len(groups) > 1 else f"{file_name}.xml"
        files.append({"fileName": out_name, "company": comp, "xml": xml_str})

    return {"files": files, "warnings": warnings}


def analyze_tally_response(response_text: str) -> dict[str, Any]:
    if not response_text or not response_text.strip():
        return {"valid": False, "empty": True}

    trimmed = response_text.strip()
    if trimmed.startswith("<"):
        created = int(m.group(1)) if (m := re.search(r"<CREATED>(\d+)</CREATED>", trimmed, re.I)) else 0
        altered = int(m.group(1)) if (m := re.search(r"<ALTERED>(\d+)</ALTERED>", trimmed, re.I)) else 0
        errors = int(m.group(1)) if (m := re.search(r"<ERRORS>(\d+)</ERRORS>", trimmed, re.I)) else 0
        exceptions = int(m.group(1)) if (m := re.search(r"<EXCEPTIONS>(\d+)</EXCEPTIONS>", trimmed, re.I)) else 0
        line_errors = [m.strip() for m in re.findall(r"<LINEERROR>(.*?)</LINEERROR>", trimmed, re.I) if m.strip()]
        return {
            "valid": True,
            "isXml": True,
            "status": "Success" if (created > 0 and not line_errors and errors == 0 and exceptions == 0) else ("Warning" if created > 0 else "Failure"),
            "created": created,
            "altered": altered,
            "exceptions": exceptions,
            "errors": errors + len(line_errors),
            "vchnumber": "",
            "ledgersInTally": "N/A (XML)",
            "costCategoriesInTally": "N/A (XML)",
            "costCentresInTally": "N/A (XML)",
            "hasException": exceptions > 0,
            "isSuccess": created > 0 and not line_errors and errors == 0 and exceptions == 0,
            "isPartialSuccess": created > 0 and (len(line_errors) > 0 or errors > 0),
            "isCompanyError": any("SVCurrentCompany" in e for e in line_errors),
            "isVoucherTypeChangeError": any("Cannot change Type of Voucher" in e for e in line_errors),
            "isDateOutOfRangeError": any("out of range" in e.lower() for e in line_errors),
            "errorList": line_errors,
        }

    # Sanitize Tally's unquoted alphanumeric vchnumber bug
    cleaned = re.sub(
        r'"([a-zA-Z0-9_]+)"\s*:\s*([a-zA-Z][a-zA-Z0-9_\-/]*)',
        lambda m: m.group(0) if m.group(2) in ("true", "false", "null") else f'"{m.group(1)}": "{m.group(2)}"',
        trimmed,
    )
    try:
        parsed = json.loads(cleaned)
        imp = (parsed.get("data") or {}).get("import_result") or {}
        cmp_info = parsed.get("cmp_info") or {}
        created = int(imp.get("created") or 0)
        altered = int(imp.get("altered") or 0)
        exceptions = int(imp.get("exceptions") or 0)
        errors = int(imp.get("errors") or 0)
        vchnumber = str(imp.get("vchnumber") or "")
        error_list = parsed.get("error_list") or []
        return {
            "valid": True,
            "isXml": False,
            "status": "Success" if (created > 0 and exceptions == 0 and errors == 0 and not error_list) else "Failure",
            "created": created,
            "altered": altered,
            "exceptions": exceptions,
            "errors": errors,
            "vchnumber": vchnumber,
            "ledgersInTally": int(cmp_info.get("ledger") or 0),
            "costCategoriesInTally": int(cmp_info.get("costcategory") or 0),
            "costCentresInTally": int(cmp_info.get("costcentre") or 0),
            "hasException": exceptions > 0,
            "isSuccess": created > 0 and exceptions == 0 and errors == 0 and not error_list,
            "isPartialSuccess": created > 0 and (exceptions > 0 or errors > 0 or len(error_list) > 0),
            "isCompanyError": any("SVCurrentCompany" in str(e) for e in error_list),
            "isVoucherTypeChangeError": any("Cannot change Type of Voucher" in str(e) for e in error_list),
            "isDateOutOfRangeError": any("out of range" in str(e).lower() for e in error_list),
            "errorList": error_list,
        }
    except Exception as exc:
        return {"valid": False, "error": str(exc)}
