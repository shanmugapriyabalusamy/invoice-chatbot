"""Chatbot engine.

Numbers (totals, GST, counts, lists) are ALWAYS computed from the database with SQLAlchemy - never by the LLM.
The LLM (if configured) is only used for questions about document *text* (RAG) and is told to refuse
anything not present in the supplied context.
"""
import calendar
import math
import re
from collections import Counter, defaultdict
from datetime import date
from urllib.parse import quote
from sqlalchemy import func, extract
from .. import db
from ..models import Invoice, LineItem, Document, DocChunk, ChatMessage
from ..utils import inr
from . import llm

MONTHS = {m.lower(): i for i, m in enumerate(calendar.month_name) if m}
MONTHS.update({m.lower(): i for i, m in enumerate(calendar.month_abbr) if m})
MONTH_RE = "|".join(sorted(MONTHS, key=len, reverse=True))
STOP = set("the a an and or of to in for on with is are was were what which who how much many show me my this that it "
           "please give tell about from at by be as do does did i you can find any all there their its".split())
NOT_FOUND = "I couldn't find that in your uploaded documents or invoice data."


# ------------------------------------------------------------------ helpers
def _q(user):
    return Invoice.query.filter_by(user_id=user.id)


def _period(low):
    """Return (start, end_exclusive, label) or None for month/year phrases."""
    today = date.today()
    yr = re.search(r"\b(20\d\d)\b", low)
    year = int(yr.group(1)) if yr else None
    if "this month" in low:
        s = date(today.year, today.month, 1)
    elif "last month" in low or "previous month" in low:
        s = date(today.year - (today.month == 1), (today.month - 2) % 12 + 1, 1)
    elif "this year" in low or "last year" in low:
        y = today.year if "this year" in low else today.year - 1
        return date(y, 1, 1), date(y + 1, 1, 1), str(y)
    else:
        m = re.search(rf"\b(?:in|for|during|of|on|from)\s+({MONTH_RE})\b", low) or \
            re.search(rf"\b({'|'.join(k for k in MONTHS if k != 'may')})\b", low)
        if not m:
            return None
        num = MONTHS[m.group(1)]
        if year:
            s = date(year, num, 1)
        else:  # no year given: match that month in any year
            return ("month", num, calendar.month_name[num])
    e = date(s.year + (s.month == 12), s.month % 12 + 1, 1)
    return s, e, s.strftime("%B %Y")


def _apply_period(query, per):
    if per is None:
        return query
    if per[0] == "month":
        return query.filter(extract("month", Invoice.invoice_date) == per[1])
    return query.filter(Invoice.invoice_date >= per[0], Invoice.invoice_date < per[1])


def _plabel(per):
    return per[2] if per else ""


def _amount(low):
    m = re.search(r"(above|over|greater than|more than|exceeding|higher than|below|under|less than|lower than|>|<)\s*"
                  r"(?:₹|rs\.?|inr)?\s*([\d,]+(?:\.\d+)?)\s*(k|lakhs?|lacs?|crores?|cr)?\b", low)
    if not m:
        return None
    v = float(m.group(2).replace(",", ""))
    mult = {"k": 1e3, "lakh": 1e5, "lakhs": 1e5, "lac": 1e5, "lacs": 1e5, "crore": 1e7, "crores": 1e7, "cr": 1e7}
    v *= mult.get(m.group(3) or "", 1)
    return (m.group(1) in ("below", "under", "less than", "lower than", "<")), v


def _resolve_invoice(user, low, ctx):
    best = None
    for (iid, num) in db.session.query(Invoice.id, Invoice.invoice_number).filter_by(user_id=user.id):
        if num and num.lower() in low and (best is None or len(num) > len(best[1])):
            best = (iid, num)
    if best:
        return db.session.get(Invoice, best[0])
    if re.search(r"\b(this|that|it|its|the same|above)\b", low) and ctx.get("invoice_id"):
        inv = db.session.get(Invoice, ctx["invoice_id"])
        return inv if inv and inv.user_id == user.id else None
    return None


def _table(invs, limit=25):
    rows = [[i.invoice_number, "Sales" if i.invoice_type == "sales" else "Expense", i.customer_name or "-",
             i.invoice_date.strftime("%d %b %Y") if i.invoice_date else "-",
             i.due_date.strftime("%d %b %Y") if i.due_date else "-", inr(i.total), i.effective_status.title()]
            for i in invs[:limit]]
    return {"columns": ["Invoice", "Type", "Customer", "Date", "Due", "Total", "Status"], "rows": rows,
            "links": [f"/invoices?open={i.id}" for i in invs[:limit]],
            "more": max(0, len(invs) - limit)}


def _listing(invs, intro, empty):
    if not invs:
        return {"reply": empty}
    res = {"reply": f"{intro}\nTotal value: **{inr(sum(i.total or 0 for i in invs))}**", "table": _table(invs),
           "sources": [{"label": f"Invoice {i.invoice_number}", "url": f"/invoices?open={i.id}"} for i in invs[:5]]}
    if len(invs) == 1:
        res["ctx"] = {"invoice_id": invs[0].id}
    return res


def _sum(query, col):
    return float(query.with_entities(func.coalesce(func.sum(col), 0.0)).scalar() or 0.0)


# ---------------------------------------------------------------- handlers
def h_generate(user, low, raw, inv, ctx):
    if re.search(r"\b(generate|create|make|prepare|raise|draft|new)\b.*\binvoice\b", low) and \
            not re.search(r"\b(summar|list|show|find|download|pdf)\b", low):
        m = re.search(r"\bfor\s+(.+?)\s*[.?!]*$", raw, re.I)
        cust = m.group(1).strip() if m else ""
        who = f" for **{cust}**" if cust else ""
        return {"reply": f"I won't invent line items or amounts, so I've prepared a draft invoice{who}. "
                         "Open the form, add the products and rates, and save. You can then download it as a PDF.",
                "actions": [{"label": "Open invoice form", "url": "/invoices?new=1&customer=" + quote(cust)}]}


def h_download(user, low, raw, inv, ctx):
    if re.search(r"\b(download|pdf)\b", low):
        if inv:
            return {"reply": f"Here is the PDF for invoice **{inv.invoice_number}**.",
                    "actions": [{"label": f"Download {inv.invoice_number}.pdf", "url": f"/api/invoices/{inv.id}/pdf"}],
                    "ctx": {"invoice_id": inv.id}}
        if "invoice" in low:
            return {"reply": "Which invoice? Tell me the invoice number (for example, INV-001) and I'll give you the PDF."}


def h_summarize(user, low, raw, inv, ctx):
    if not re.search(r"\bsummari[sz]e|\bsummary\b|\boverview\b", low):
        return None
    note = ""
    if not inv and "invoice" in low:
        inv = _q(user).order_by(Invoice.created_at.desc()).first()
        note = "You didn't name an invoice, so I used your most recently added one.\n"
    if inv:
        lines = [f"{note}**Invoice {inv.invoice_number}** ({'sales' if inv.invoice_type == 'sales' else 'expense'})",
                 f"• Customer/vendor: {inv.customer_name or 'not available'}",
                 f"• Date: {inv.invoice_date or 'not available'}   Due: {inv.due_date or 'not available'}",
                 f"• Subtotal: {inr(inv.subtotal)}   GST: {inr(inv.gst_amount)}   **Total: {inr(inv.total)}**",
                 f"• Status: {inv.effective_status.title()}"]
        if inv.items:
            lines.append(f"• {len(inv.items)} line item(s): " + "; ".join(
                f"{i.description} ({i.quantity:g} × {inr(i.rate)})" for i in inv.items[:6]))
        return {"reply": "\n".join(lines), "ctx": {"invoice_id": inv.id},
                "sources": [{"label": f"Invoice {inv.invoice_number}", "url": f"/invoices?open={inv.id}"}]}
    if ctx.get("doc_id") or "document" in low:
        return None  # fall through to RAG / LLM summary
    return {"reply": "You don't have any invoices yet. Upload one on the Documents page first."}


def h_gst(user, low, raw, inv, ctx):
    if not re.search(r"\b(gst|tax)\b", low):
        return None
    if inv:
        return {"reply": f"GST on invoice **{inv.invoice_number}**: **{inr(inv.gst_amount)}** "
                         f"(subtotal {inr(inv.subtotal)}, total {inr(inv.total)}).", "ctx": {"invoice_id": inv.id},
                "sources": [{"label": f"Invoice {inv.invoice_number}", "url": f"/invoices?open={inv.id}"}]}
    if re.search(r"\b(total|all|my|collected|paid|net|summary|this|last)\b", low):
        per = _period(low)
        q = _apply_period(_q(user), per)
        out = _sum(q.filter_by(invoice_type="sales"), Invoice.gst_amount)
        inn = _sum(q.filter_by(invoice_type="expense"), Invoice.gst_amount)
        when = f" for {_plabel(per)}" if per else ""
        return {"reply": f"GST summary{when}:\n• GST collected on sales: **{inr(out)}**\n• GST paid on expenses: "
                         f"**{inr(inn)}**\n• Net GST payable: **{inr(out - inn)}**"}
    return {"reply": "Which invoice? Give me an invoice number, or ask for your total GST."}


def h_compare(user, low, raw, inv, ctx):
    if not re.search(r"\bcompar|\bvs\.?\b|\bversus\b", low):
        return None
    kind = "expense" if "expense" in low else "sales"
    today = date.today()
    cur = date(today.year, today.month, 1)
    prev = date(cur.year - (cur.month == 1), (cur.month - 2) % 12 + 1, 1)
    nxt = date(cur.year + (cur.month == 12), cur.month % 12 + 1, 1)
    q = _q(user).filter_by(invoice_type=kind)
    a = _sum(q.filter(Invoice.invoice_date >= cur, Invoice.invoice_date < nxt), Invoice.total)
    b = _sum(q.filter(Invoice.invoice_date >= prev, Invoice.invoice_date < cur), Invoice.total)
    label = "revenue" if kind == "sales" else "expenses"
    if b == 0 and a == 0:
        return {"reply": f"No {label} recorded for {cur.strftime('%B %Y')} or {prev.strftime('%B %Y')}."}
    change = "no previous-month figure to compare against" if b == 0 else \
        f"{'up' if a >= b else 'down'} {abs(a - b) / b * 100:.1f}% ({inr(abs(a - b))})"
    return {"reply": f"{label.title()} comparison:\n• {cur.strftime('%B %Y')}: **{inr(a)}**\n"
                     f"• {prev.strftime('%B %Y')}: **{inr(b)}**\nThis month is {change}."}


def h_expenses(user, low, raw, inv, ctx):
    if not re.search(r"\bexpenses?\b|\bspend|\bspent\b", low):
        return None
    per = _period(low)
    q = _apply_period(_q(user).filter_by(invoice_type="expense"), per)
    n = q.count()
    if n == 0:
        return {"reply": f"No expense invoices found{' for ' + _plabel(per) if per else ''}. "
                         "Upload a purchase bill and mark its type as Expense."}
    return {"reply": f"Total expenses{' for ' + _plabel(per) if per else ''}: **{inr(_sum(q, Invoice.total))}** "
                     f"across {n} bill(s) (GST included: {inr(_sum(q, Invoice.gst_amount))}).",
            "table": _table(q.order_by(Invoice.invoice_date.desc()).all())}


def h_top_customer(user, low, raw, inv, ctx):
    if not re.search(r"(which|top|highest|biggest|best|most|largest).*(customer|client|buyer)|"
                     r"(customer|client).*(highest|top|most|biggest|largest)", low):
        return None
    rows = (db.session.query(Invoice.customer_name, func.sum(Invoice.total), func.count(Invoice.id))
            .filter(Invoice.user_id == user.id, Invoice.invoice_type == "sales")
            .group_by(Invoice.customer_name).order_by(func.sum(Invoice.total).desc()).limit(5).all())
    if not rows:
        return {"reply": "There are no sales invoices yet, so I can't rank customers."}
    lines = [f"**{rows[0][0] or 'Unknown'}** has the highest purchase amount: **{inr(rows[0][1])}** "
             f"across {rows[0][2]} invoice(s)."]
    if len(rows) > 1:
        lines.append("Top customers:")
        lines += [f"{n}. {c or 'Unknown'} - {inr(t)}" for n, (c, t, _) in enumerate(rows, 1)]
    return {"reply": "\n".join(lines)}


def h_overdue(user, low, raw, inv, ctx):
    if "overdue" not in low and "past due" not in low and "late" not in low.split():
        return None
    invs = [i for i in _q(user).order_by(Invoice.due_date).all() if i.effective_status == "overdue"]
    return _listing(invs, f"You have **{len(invs)}** overdue invoice(s):", "You have no overdue invoices.")


def h_unpaid(user, low, raw, inv, ctx):
    if not re.search(r"\bunpaid\b|\bpending\b|\boutstanding\b|\bnot paid\b|\bdue\b|\bpaid\b", low):
        return None
    paid = bool(re.search(r"\bpaid\b", low)) and not re.search(r"\bunpaid\b|\bnot paid\b", low)
    invs = _apply_period(_q(user), _period(low)).order_by(Invoice.invoice_date.desc()).all()
    invs = [i for i in invs if (i.status == "paid") == paid]
    word = "paid" if paid else "unpaid"
    return _listing(invs, f"You have **{len(invs)}** {word} invoice(s):", f"You have no {word} invoices.")


def h_amount(user, low, raw, inv, ctx):
    a = _amount(low)
    if not a or "invoice" not in low:
        return None
    below, v = a
    q = _q(user).filter(Invoice.total < v if below else Invoice.total > v)
    invs = q.order_by(Invoice.total.desc()).all()
    return _listing(invs, f"**{len(invs)}** invoice(s) {'below' if below else 'above'} {inr(v)}:",
                    f"No invoices {'below' if below else 'above'} {inr(v)}.")


def h_product(user, low, raw, inv, ctx):
    m = re.search(r"(?:containing|contains|includes?|including|with|has|having|for)\s+(?:(?:a|an|the)\s+)?"
                  r"(?:product|item|service)\s+[\"']?(.+?)[\"']?\s*[?.!]*$", raw, re.I) or \
        re.search(r"(?:invoice|invoices|bill|bills)\s+(?:containing|contains|includes?|with|having)\s+"
                  r"(?:(?:a|an|the)\s+)?[\"']?(.+?)[\"']?\s*[?.!]*$", raw, re.I)
    if not m or "invoice" not in low and "bill" not in low:
        return None
    term = m.group(1).strip()
    if term.lower() in ("particular product", "a particular product", "product", "item"):
        return {"reply": "Which product? Tell me its name (for example, \"find the invoice containing Laptop\")."}
    ids = [r[0] for r in db.session.query(LineItem.invoice_id).join(Invoice).filter(
        Invoice.user_id == user.id, LineItem.description.ilike(f"%{term}%")).distinct()]
    invs = _q(user).filter(Invoice.id.in_(ids)).order_by(Invoice.invoice_date.desc()).all() if ids else []
    return _listing(invs, f"**{len(invs)}** invoice(s) contain \"{term}\":",
                    f"No invoice line items match \"{term}\". Items are only searchable if line items were saved.")


def h_month(user, low, raw, inv, ctx):
    per = _period(low)
    if not per or not re.search(r"\binvoices?\b|\bbills?\b|generated|created|issued|raised", low):
        return None
    invs = _apply_period(_q(user), per).order_by(Invoice.invoice_date).all()
    return _listing(invs, f"**{len(invs)}** invoice(s) for {_plabel(per)}:", f"No invoices found for {_plabel(per)}.")


def h_total(user, low, raw, inv, ctx):
    if not re.search(r"\btotal\b|\brevenue\b|\bsales\b|\bsum\b|\bhow much\b|\bhow many\b|\bcount\b|\bnumber of\b", low):
        return None
    if "invoice" not in low and not re.search(r"revenue|sales|turnover", low):
        return None
    per = _period(low)
    q = _apply_period(_q(user), per)
    n = q.count()
    if n == 0:
        return {"reply": "No invoices found yet. Upload an invoice or create one first."}
    when = f" for {_plabel(per)}" if per else ""
    if re.search(r"how many|count|number of", low):
        return {"reply": f"You have **{n}** invoice(s){when}."}
    sales, exp = _sum(q.filter_by(invoice_type="sales"), Invoice.total), _sum(q.filter_by(invoice_type="expense"), Invoice.total)
    ns, ne = q.filter_by(invoice_type="sales").count(), q.filter_by(invoice_type="expense").count()
    if re.search(r"revenue|sales|turnover", low):
        return {"reply": f"Total revenue{when}: **{inr(sales)}** from {ns} sales invoice(s)."}
    return {"reply": f"Total amount of all invoices{when}: **{inr(sales + exp)}** across {n} invoice(s).\n"
                     f"• Sales: {inr(sales)} ({ns})\n• Expenses: {inr(exp)} ({ne})"}


def h_detail(user, low, raw, inv, ctx):
    if inv:
        return h_summarize(user, "summary", raw, inv, ctx)


def h_list_all(user, low, raw, inv, ctx):
    if re.search(r"\b(show|list|display|see)\b.*\b(all|my|recent|latest)?\s*invoices\b", low):
        invs = _q(user).order_by(Invoice.invoice_date.desc(), Invoice.id.desc()).all()
        return _listing(invs, f"You have **{len(invs)}** invoice(s). Most recent first:", "You have no invoices yet.")


HANDLERS = [h_generate, h_download, h_summarize, h_gst, h_compare, h_expenses, h_top_customer, h_overdue,
            h_unpaid, h_amount, h_product, h_month, h_total, h_detail, h_list_all]


# --------------------------------------------------------------------- RAG
def _tokens(s):
    return [w for w in re.findall(r"[a-z0-9]+", s.lower()) if w not in STOP and len(w) > 1]


def retrieve(user_id, query, doc_id=None, k=4):
    q = _tokens(query)
    if not q:
        return []
    qs = DocChunk.query.filter_by(user_id=user_id)
    if doc_id:
        qs = qs.filter_by(document_id=doc_id)
    chunks = qs.limit(5000).all()
    if not chunks:
        return []
    df, tfs = Counter(), []
    for c in chunks:
        tf = Counter(_tokens(c.content))
        tfs.append(tf)
        df.update(tf.keys())
    n = len(chunks)
    scored = []
    for c, tf in zip(chunks, tfs):
        s = sum((1 + math.log(tf[w])) * math.log(1 + n / (1 + df[w])) for w in set(q) if tf[w])
        if s > 0:
            scored.append((s, c))
    scored.sort(key=lambda x: x[0], reverse=True)
    names = {d.id: d.filename for d in Document.query.filter_by(user_id=user_id)}
    return [{"score": s, "text": c.content, "doc_id": c.document_id, "doc": names.get(c.document_id, "document")}
            for s, c in scored[:k]]


def _snapshot(user):
    invs = _q(user).order_by(Invoice.invoice_date.desc()).limit(40).all()
    tot = _sum(_q(user).filter_by(invoice_type="sales"), Invoice.total)
    exp = _sum(_q(user).filter_by(invoice_type="expense"), Invoice.total)
    lines = [f"FACTS: invoices={_q(user).count()}, total_sales={inr(tot)}, total_expenses={inr(exp)}"]
    for i in invs:
        lines.append(f"- {i.invoice_number} | {i.invoice_type} | {i.customer_name} | {i.invoice_date} | due {i.due_date} | "
                     f"total {inr(i.total)} | gst {inr(i.gst_amount)} | {i.effective_status}")
    return "\n".join(lines)


SYSTEM = ("You are an accounting and document assistant. Answer ONLY from the CONTEXT below (document excerpts and "
          "invoice data). Never guess or invent invoice details, names, dates or amounts. If the answer is not in the "
          "context, reply exactly: \"" + NOT_FOUND + "\" Quote numbers exactly as given, in Indian Rupees (₹). "
          "Be concise. Mention which document or invoice number the answer came from.")


def rag_answer(user, raw, ctx, history):
    hits = retrieve(user.id, raw, ctx.get("doc_id"))
    sources = [{"label": h["doc"], "url": f"/documents?open={h['doc_id']}", "snippet": h["text"][:200]} for h in hits]
    seen, uniq = set(), []
    for s in sources:
        if s["url"] not in seen:
            seen.add(s["url"])
            uniq.append(s)
    if llm.configured():
        context = "\n\n".join(f"[{h['doc']}]\n{h['text']}" for h in hits) or "(no matching document text)"
        msgs = [{"role": "system", "content": SYSTEM + "\n\nCONTEXT:\n" + context + "\n\n" + _snapshot(user)}]
        msgs += history[-6:] + [{"role": "user", "content": raw}]
        try:
            return {"reply": llm.chat(msgs), "sources": uniq}
        except Exception as e:
            err = f"(The AI service is unavailable: {type(e).__name__}.) "
    else:
        err = ""
    if not hits:
        return {"reply": err + NOT_FOUND + (" Try asking about invoices (totals, unpaid, GST, customers) or upload "
                                             "more documents." if not llm.configured() else "")}
    body = "\n\n".join(f"**{h['doc']}**\n{h['text'][:500]}" for h in hits[:3])
    note = "" if llm.configured() else " (Add an LLM API key in .env for natural-language answers.)"
    return {"reply": f"{err}Here are the most relevant passages from your documents{note}:\n\n{body}", "sources": uniq}


# ------------------------------------------------------------------- entry
def respond(user, text, ctx, doc_id=None):
    ctx = dict(ctx or {})
    if doc_id:
        ctx["doc_id"] = doc_id
    low = text.lower().strip()
    inv = _resolve_invoice(user, low, ctx)
    if inv is None and ctx.get("doc_id") and re.search(r"\b(this|that|it|its)\b", low):
        d = Document.query.filter_by(id=ctx["doc_id"], user_id=user.id).first()
        if d and d.invoice:  # "this invoice/document" = the one selected on the Documents page
            inv = d.invoice
    history = [{"role": m.role, "content": m.content}
               for m in ChatMessage.query.filter_by(user_id=user.id).order_by(ChatMessage.id.desc()).limit(8)][::-1]
    result = None
    for h in HANDLERS:
        result = h(user, low, text, inv, ctx)
        if result:
            break
    if not result:
        result = rag_answer(user, text, ctx, history)
    new_ctx = {**ctx, **result.pop("ctx", {})}
    return result, new_ctx


def suggestions(user):
    s = ["What is the total amount of all invoices?", "Show my unpaid invoices", "Which invoices are overdue?",
         "Which customer has the highest purchase amount?", "What are my total expenses this month?",
         "Compare this month's revenue with last month"]
    first = _q(user).order_by(Invoice.id.desc()).first()
    if first:
        s[3:3] = [f"Summarize invoice {first.invoice_number}", f"What is the GST amount in invoice {first.invoice_number}?"]
    s += ["Show invoices above ₹50,000", "Generate an invoice for ABC Company"]
    return s[:8]
