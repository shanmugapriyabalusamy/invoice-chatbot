"""Rule-based extraction, normalisation and validation of invoice fields."""
import re
from datetime import datetime, date, timedelta

DATE_TOKEN = re.compile(
    r"(\d{4}[-/.]\d{1,2}[-/.]\d{1,2}|\d{1,2}[-/.]\d{1,2}[-/.]\d{2,4}"
    r"|\d{1,2}(?:st|nd|rd|th)?[\s\-]+[A-Za-z]{3,9}\.?,?[\s\-]+\d{2,4}"
    r"|[A-Za-z]{3,9}\.?\s+\d{1,2}(?:st|nd|rd|th)?,?\s+\d{4})"
)
FORMATS = ["%Y-%m-%d", "%Y/%m/%d", "%Y.%m.%d", "%d-%m-%Y", "%d/%m/%Y", "%d.%m.%Y", "%d-%m-%y", "%d/%m/%y",
           "%d.%m.%y", "%d %b %Y", "%d %B %Y", "%d %b, %Y", "%d %B, %Y", "%d-%b-%Y", "%d-%B-%Y", "%d-%b-%y",
           "%d %b %y", "%b %d, %Y", "%B %d, %Y", "%b %d %Y", "%B %d %Y"]
GSTIN_RE = re.compile(r"\b\d{2}[A-Z]{5}\d{4}[A-Z][1-9A-Z]Z[0-9A-Z]\b")
AMT = r"(?:₹|Rs\.?|INR|\$)?\s*([\d,]+(?:\.\d{1,2})?)"


def parse_date(v):
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    if v is None or str(v).strip() == "" or str(v).lower() == "nat":
        return None
    s = re.sub(r"(\d)(st|nd|rd|th)\b", r"\1", str(v).strip()).replace("Sept", "Sep").rstrip(".")
    s = s.split(" 00:00")[0]
    for f in FORMATS:
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            continue
    return None


def to_float(v, default=None):
    if v is None:
        return default
    if isinstance(v, (int, float)):
        return default if v != v else float(v)
    s = re.sub(r"[^\d.\-]", "", str(v).replace(",", ""))
    try:
        return float(s)
    except ValueError:
        return default


def _amt_pat(label):
    return label + r"[^\d\n]{0,25}?(?:\d+(?:\.\d+)?\s*%[^\d\n]{0,12}?)?" + AMT


def _last_amount(labels, text):
    for lab in labels:
        found = re.findall(_amt_pat(lab), text, re.I)
        if found:
            return to_float(found[-1])
    return None


def _date_after(labels, text):
    for lab in labels:
        m = re.search(lab + r"[^\n]{0,6}?[:\-]?\s*([^\n]{0,40})", text, re.I)
        if m:
            t = DATE_TOKEN.search(m.group(1))
            if t and parse_date(t.group(1)):
                return parse_date(t.group(1))
    return None


def detect_type(text):
    t = text.lower()
    scores = {
        "invoice": sum(t.count(k) for k in ("invoice", "tax invoice", "bill to", "gstin", "invoice no")),
        "purchase_order": t.count("purchase order") * 3,
        "quotation": sum(t.count(k) for k in ("quotation", "estimate", "proforma")) * 3,
        "receipt": t.count("receipt") * 2,
        "bank_statement": sum(t.count(k) for k in ("bank statement", "opening balance", "closing balance")) * 3,
        "credit_note": sum(t.count(k) for k in ("credit note", "debit note")) * 3,
    }
    best = max(scores, key=scores.get)
    return best if scores[best] > 0 else "other"


# ---------------------------------------------------------------- tabular data
COLS = {
    "description": ["description", "item", "item name", "product", "product name", "particulars", "details", "service"],
    "quantity": ["qty", "quantity", "units", "nos"],
    "rate": ["rate", "price", "unit price", "unit cost", "cost", "unit rate"],
    "gst_rate": ["gst %", "gst rate", "gst", "tax %", "tax rate", "tax", "gst percent"],
    "amount": ["amount", "line total", "total", "net amount", "line amount"],
    "invoice_number": ["invoice number", "invoice no", "invoice #", "invoice no.", "inv no", "invoice id", "bill no", "invoice"],
    "invoice_date": ["invoice date", "date", "bill date"],
    "due_date": ["due date", "payment due", "due"],
    "customer_name": ["customer", "customer name", "client", "client name", "bill to", "party", "vendor", "supplier"],
    "customer_gstin": ["gstin", "customer gstin", "gst number", "gst no"],
    "status": ["status", "payment status"],
    "gst_amount": ["gst amount", "tax amount", "total gst", "total tax"],
    "subtotal": ["subtotal", "sub total", "taxable value", "taxable amount"],
}


def _norm_col(c):
    return re.sub(r"\s+", " ", str(c).lower().replace("_", " ").replace("\n", " ")).strip()


def _map_columns(columns):
    mapping, used = {}, set()
    normed = {c: _norm_col(c) for c in columns}
    for field, names in COLS.items():
        for n in names:
            hit = next((c for c, nc in normed.items() if nc == n and c not in used), None)
            if hit is not None:
                mapping[field] = hit
                used.add(hit)
                break
    return mapping


def _from_rows(rows):
    warnings = []
    if not rows:
        return {}, warnings
    mp = _map_columns(rows[0].keys())
    if "description" not in mp and "invoice_number" not in mp:
        return {}, warnings
    if "invoice_number" in mp:
        nums = [str(r.get(mp["invoice_number"]) or "").strip() for r in rows]
        uniq = [n for n in dict.fromkeys(nums) if n and n.lower() != "nan"]
        if len(uniq) > 1:
            warnings.append(f"This file contains {len(uniq)} invoices; only {uniq[0]} was loaded. "
                            "Split the file to import the others.")
        if uniq:
            rows = [r for r, n in zip(rows, nums) if n == uniq[0]]
    out = {}
    first = rows[0]
    for f in ("invoice_number", "invoice_date", "due_date", "customer_name", "customer_gstin", "status",
              "gst_amount", "subtotal"):
        if f in mp and first.get(mp[f]) not in (None, "", float("nan")):
            v = first[mp[f]]
            out[f] = v if f in ("subtotal", "gst_amount") else str(v).strip()
    items = []
    for r in rows:
        if "description" not in mp or not str(r.get(mp["description"]) or "").strip():
            continue
        desc = str(r[mp["description"]]).strip()
        if desc.lower() in ("nan", "total", "subtotal", "grand total"):
            continue
        items.append({"description": desc, "quantity": to_float(r.get(mp.get("quantity")), 1.0),
                      "rate": to_float(r.get(mp.get("rate")), 0.0), "gst_rate": to_float(r.get(mp.get("gst_rate")), 0.0),
                      "amount": to_float(r.get(mp.get("amount")))})
    out["items"] = items
    return out, warnings


# ------------------------------------------------------------------ free text
def _customer(text):
    m = re.search(r"(?:bill(?:ed)?\s*to|sold\s*to|customer(?:\s*name)?|client(?:\s*name)?|buyer|ship\s*to)"
                  r"\s*[:\-]?\s*\n?\s*([^\n]+)", text, re.I)
    if not m:
        return "", -1
    name = re.split(r"\s{3,}|GSTIN|GST\s*No|Phone|Ph:|Email", m.group(1), flags=re.I)[0].strip(" :-,")
    if len(name) < 2 or re.fullmatch(r"[\d\W]+", name):
        return "", -1
    return name[:120], m.end()


def _line_items(text):
    items = []
    pat = re.compile(r"^\s*(?:\d{1,3}[.)]?\s+)?(.{3,}?)\s+(\d+(?:\.\d+)?)\s+(?:₹|Rs\.?)?\s*([\d,]+(?:\.\d+)?)"
                     r"\s+(?:₹|Rs\.?)?\s*([\d,]+(?:\.\d+)?)\s*$", re.I)
    for line in text.splitlines():
        m = pat.match(line)
        if not m:
            continue
        desc, q, r, a = m.group(1).strip(), to_float(m.group(2)), to_float(m.group(3)), to_float(m.group(4))
        if None in (q, r, a) or re.search(r"total|tax|gst|amount|balance|date", desc, re.I):
            continue
        if abs(q * r - a) <= max(1.0, 0.01 * a):
            items.append({"description": desc, "quantity": q, "rate": r, "gst_rate": 0.0, "amount": a})
    return items[:50]


def extract_invoice_fields(text, rows=None):
    """Return (fields_dict, warnings). Dates are ISO strings so the result is JSON-friendly."""
    text = text or ""
    f = {"invoice_type": "sales", "status": "pending"}
    warnings = []

    tab, w = _from_rows(rows or [])
    warnings += w

    # invoice number: strict "Invoice No: X" first, then looser fallbacks
    num = ""
    for pat in (r"\b(?:invoice|bill)\s*(?:no\.?|number|num|#|id)\s*[:#\-]?\s*([A-Z0-9][A-Z0-9\-/_.]{2,})",
                r"\binvoice\s*[:#]\s*([A-Z0-9][A-Z0-9\-/_.]{2,})",
                r"\b((?:INV|BILL)[-/_]?\d[\w\-/]*)"):
        for m in re.finditer(pat, text, re.I):
            cand = m.group(1).strip(".-/")
            if re.search(r"\d", cand):
                num = cand
                break
        if num:
            break
    f["invoice_number"] = num

    inv_date = _date_after([r"invoice\s*date", r"bill\s*date", r"date\s*of\s*issue", r"dated"], text)
    if not inv_date:
        m = DATE_TOKEN.search(text)
        inv_date = parse_date(m.group(1)) if m else None
    due = _date_after([r"due\s*date", r"payment\s*due", r"due\s*(?:on|by)", r"pay\s*by"], text)
    if not due and inv_date:
        m = re.search(r"net\s*(\d{1,3})\b|payment\s*terms?[^\n]{0,15}?(\d{1,3})\s*days", text, re.I)
        if m:
            due = inv_date + timedelta(days=int(m.group(1) or m.group(2)))
    f["invoice_date"] = inv_date.isoformat() if inv_date else ""
    f["due_date"] = due.isoformat() if due else ""

    cust, end = _customer(text)
    f["customer_name"] = cust
    gst_in = GSTIN_RE.search(text[end:end + 400]) if end >= 0 else None
    f["customer_gstin"] = gst_in.group(0) if gst_in else ""

    # amounts
    subtotal = _last_amount([r"sub\s*-?\s*total", r"taxable\s*(?:value|amount)", r"net\s*amount"], text)
    total = _last_amount([r"grand\s*total", r"total\s*amount", r"(?:amount|balance)\s*(?:payable|due)", r"net\s*payable",
                          r"invoice\s*total", r"(?<![A-Za-z])(?<!sub )(?<!sub-)total(?!\s*(?:qty|quantity|items|gst|tax|discount))"],
                         text)
    gst = _last_amount([r"total\s*(?:gst|tax)", r"(?:gst|tax)\s*amount", r"total\s*igst"], text)
    if gst is None:
        c, s = _last_amount([r"cgst"], text), _last_amount([r"sgst|utgst"], text)
        if c is not None and s is not None:
            gst = round(c + s, 2)
    if gst is None:
        gst = _last_amount([r"igst"], text)
    if gst is None and subtotal is not None and total is not None and total >= subtotal:
        gst = round(total - subtotal, 2)
    f["subtotal"], f["gst_amount"], f["total"] = subtotal, gst, total

    m = re.search(r"(?:payment\s*)?status\s*[:\-]?\s*(paid|unpaid|pending|overdue|due)\b", text, re.I)
    if m:
        f["status"] = "paid" if m.group(1).lower() == "paid" else "pending"
    elif re.search(r"\bPAID\b", text) and not re.search(r"UNPAID", text):
        f["status"] = "paid"

    f["items"] = _line_items(text)

    # tabular data (CSV/XLSX/DOCX tables) takes priority for the fields it provides
    for k, v in tab.items():
        if k == "items":
            if v:
                f["items"] = v
        elif v not in (None, ""):
            f[k] = v

    for k in ("subtotal", "gst_amount", "total"):
        f[k] = to_float(f.get(k))
    if f["items"]:
        s = round(sum(i["amount"] if i.get("amount") is not None else (i["quantity"] or 1) * (i["rate"] or 0)
                      for i in f["items"]), 2)
        if f["subtotal"] is None:
            f["subtotal"] = s
        if f["gst_amount"] is None:
            g = round(sum((i["amount"] or 0) * (i.get("gst_rate") or 0) / 100 for i in f["items"]), 2)
            f["gst_amount"] = g
        if f["total"] is None:
            f["total"] = round((f["subtotal"] or 0) + (f["gst_amount"] or 0), 2)
    for k in ("invoice_date", "due_date"):
        d = parse_date(f.get(k))
        f[k] = d.isoformat() if d else (str(f.get(k) or "") if f.get(k) else "")
    return f, warnings


# ----------------------------------------------------- normalise / validate
def normalize(d):
    items = []
    for it in d.get("items") or []:
        desc = str(it.get("description") or "").strip()
        if not desc:
            continue
        q = to_float(it.get("quantity"), 1.0)
        r = to_float(it.get("rate"), 0.0)
        g = to_float(it.get("gst_rate"), 0.0)
        a = to_float(it.get("amount"))
        a = round(q * r, 2) if a is None else round(a, 2)
        items.append({"description": desc[:300], "quantity": q, "rate": r, "gst_rate": g, "amount": a})
    errs = []
    dates = {}
    for k in ("invoice_date", "due_date"):
        raw = d.get(k)
        dates[k] = parse_date(raw)
        if raw and not dates[k]:
            errs.append(f"{k.replace('_', ' ').capitalize()} is not a valid date.")
    return {
        "invoice_number": str(d.get("invoice_number") or "").strip()[:60],
        "invoice_type": "expense" if d.get("invoice_type") == "expense" else "sales",
        "invoice_date": dates["invoice_date"], "due_date": dates["due_date"],
        "customer_name": str(d.get("customer_name") or "").strip()[:200],
        "customer_gstin": str(d.get("customer_gstin") or "").strip().upper()[:20],
        "status": "paid" if d.get("status") == "paid" else "pending",
        "subtotal": round(to_float(d.get("subtotal"), 0.0), 2),
        "gst_amount": round(to_float(d.get("gst_amount"), 0.0), 2),
        "total": round(to_float(d.get("total"), 0.0), 2),
        "notes": str(d.get("notes") or "").strip(), "items": items, "_errors": errs,
    }


def validate(n):
    """n is the output of normalize(). Returns (errors, warnings)."""
    errors, warnings = list(n.get("_errors", [])), []
    if not n["invoice_number"]:
        errors.append("Invoice number is required.")
    if not n["invoice_date"] and "Invoice date is not a valid date." not in errors:
        errors.append("Invoice date is required.")
    if not n["customer_name"]:
        errors.append("Customer / vendor name is required.")
    if n["total"] <= 0:
        errors.append("Total amount must be greater than zero.")
    if min(n["subtotal"], n["gst_amount"], n["total"]) < 0:
        errors.append("Amounts cannot be negative.")
    if n["invoice_date"] and n["due_date"] and n["due_date"] < n["invoice_date"]:
        errors.append("Due date cannot be earlier than the invoice date.")
    if n["customer_gstin"] and not GSTIN_RE.fullmatch(n["customer_gstin"]):
        warnings.append("GSTIN does not look like a valid 15-character GSTIN.")
    calc = round(n["subtotal"] + n["gst_amount"], 2)
    if n["total"] > 0 and abs(calc - n["total"]) > max(1.0, 0.005 * n["total"]):
        warnings.append(f"Subtotal + GST ({calc:,.2f}) does not match the total ({n['total']:,.2f}).")
    if n["items"]:
        s = round(sum(i["amount"] for i in n["items"]), 2)
        if n["subtotal"] > 0 and abs(s - n["subtotal"]) > max(1.0, 0.005 * n["subtotal"]):
            warnings.append(f"Line items add up to {s:,.2f} but the subtotal is {n['subtotal']:,.2f}.")
    return errors, warnings
