"""PDF / Excel / Word generation: single invoices, reports and chat exports."""
from datetime import date
from io import BytesIO
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle
from ..utils import inr
from . import stats

NAVY = colors.HexColor("#1e3a8a")
LIGHT = colors.HexColor("#eef2ff")


def _money(v):  # built-in PDF fonts have no rupee glyph
    return inr(v, symbol="Rs. ")


def _esc(s):
    return str(s or "").replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _tbl_style(header=True):
    st = [("FONTSIZE", (0, 0), (-1, -1), 8.5), ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#cbd5e1")),
          ("VALIGN", (0, 0), (-1, -1), "MIDDLE"), ("TOPPADDING", (0, 0), (-1, -1), 4), ("BOTTOMPADDING", (0, 0), (-1, -1), 4)]
    if header:
        st += [("BACKGROUND", (0, 0), (-1, 0), NAVY), ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
               ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold")]
    return TableStyle(st)


def invoice_pdf(inv, issuer_name):
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=18 * mm, rightMargin=18 * mm, topMargin=16 * mm, bottomMargin=16 * mm,
                            title=f"Invoice {inv.invoice_number}")
    ss = getSampleStyleSheet()
    h = ParagraphStyle("h", parent=ss["Title"], textColor=NAVY, alignment=0, fontSize=22)
    n = ss["Normal"]
    title = "TAX INVOICE" if inv.invoice_type == "sales" else "PURCHASE BILL"
    party_label = "Bill To" if inv.invoice_type == "sales" else "Vendor"
    el = [Paragraph(title, h), Paragraph(f"<b>{_esc(issuer_name)}</b>", n), Spacer(1, 6 * mm)]
    meta = [["Invoice No:", inv.invoice_number, party_label + ":", inv.customer_name or "-"],
            ["Invoice Date:", inv.invoice_date.strftime("%d %b %Y") if inv.invoice_date else "-", "GSTIN:", inv.customer_gstin or "-"],
            ["Due Date:", inv.due_date.strftime("%d %b %Y") if inv.due_date else "-", "Status:", inv.effective_status.title()]]
    t = Table(meta, colWidths=[28 * mm, 50 * mm, 22 * mm, 70 * mm])
    t.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 9), ("FONTNAME", (0, 0), (0, -1), "Helvetica-Bold"),
                           ("FONTNAME", (2, 0), (2, -1), "Helvetica-Bold"), ("BACKGROUND", (0, 0), (-1, -1), LIGHT)]))
    el += [t, Spacer(1, 7 * mm)]
    rows = [["#", "Description", "Qty", "Rate", "GST %", "Amount"]]
    for i, it in enumerate(inv.items, 1):
        rows.append([i, Paragraph(_esc(it.description), n), f"{it.quantity:g}", _money(it.rate), f"{it.gst_rate:g}", _money(it.amount)])
    if len(rows) == 1:
        rows.append(["", "No line items recorded", "", "", "", ""])
    it_t = Table(rows, colWidths=[9 * mm, 74 * mm, 14 * mm, 28 * mm, 15 * mm, 30 * mm], repeatRows=1)
    it_t.setStyle(_tbl_style())
    it_t.setStyle(TableStyle([("ALIGN", (2, 0), (-1, -1), "RIGHT")]))
    el += [it_t, Spacer(1, 5 * mm)]
    tot = Table([["Subtotal", _money(inv.subtotal)], ["GST", _money(inv.gst_amount)], ["TOTAL", _money(inv.total)]],
                colWidths=[30 * mm, 38 * mm], hAlign="RIGHT")
    tot.setStyle(TableStyle([("FONTSIZE", (0, 0), (-1, -1), 10), ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                             ("FONTNAME", (0, 2), (-1, 2), "Helvetica-Bold"), ("LINEABOVE", (0, 2), (-1, 2), 0.8, NAVY)]))
    el.append(tot)
    if inv.notes:
        el += [Spacer(1, 8 * mm), Paragraph(f"<b>Notes:</b> {_esc(inv.notes)}", n)]
    doc.build(el)
    buf.seek(0)
    return buf


# ------------------------------------------------------------------ reports
def report_xlsx(invs, user_name):
    from openpyxl import Workbook
    from openpyxl.styles import Font, PatternFill, Alignment
    from openpyxl.utils import get_column_letter
    s, months, monthly, top = stats.summarize(invs)
    wb = Workbook()

    def sheet(ws, header, rows, widths=None):
        ws.append(header)
        for c in ws[1]:
            c.font = Font(bold=True, color="FFFFFF")
            c.fill = PatternFill("solid", fgColor="1E3A8A")
            c.alignment = Alignment(horizontal="center")
        for r in rows:
            ws.append(r)
        for i, h in enumerate(header, 1):
            ws.column_dimensions[get_column_letter(i)].width = (widths or {}).get(i, max(14, len(h) + 4))
        ws.freeze_panes = "A2"

    ws = wb.active
    ws.title = "Summary"
    sheet(ws, ["Metric", "Value"], [
        ["Prepared for", user_name], ["Generated on", date.today().isoformat()],
        ["Total invoices", s["total_invoices"]], ["Total revenue (sales)", round(s["revenue"], 2)],
        ["Total expenses", round(s["expenses"], 2)], ["Pending receivables", round(s["pending_amount"], 2)],
        ["Paid invoices", s["paid"]], ["Pending invoices", s["pending"]], ["Overdue invoices", s["overdue"]],
        ["GST collected", round(s["gst_collected"], 2)], ["GST paid", round(s["gst_paid"], 2)],
        ["Net GST payable", round(s["gst_collected"] - s["gst_paid"], 2)]], {1: 28, 2: 20})
    sheet(wb.create_sheet("Invoices"),
          ["Invoice No", "Type", "Customer/Vendor", "GSTIN", "Date", "Due Date", "Subtotal", "GST", "Total", "Status"],
          [[i.invoice_number, i.invoice_type, i.customer_name, i.customer_gstin, i.invoice_date, i.due_date,
            i.subtotal, i.gst_amount, i.total, i.effective_status] for i in invs], {3: 28})
    sheet(wb.create_sheet("Line Items"), ["Invoice No", "Description", "Qty", "Rate", "GST %", "Amount"],
          [[i.invoice_number, li.description, li.quantity, li.rate, li.gst_rate, li.amount] for i in invs for li in i.items], {2: 40})
    sheet(wb.create_sheet("Monthly"), ["Month", "Sales", "Expenses", "GST collected", "GST paid", "Net GST"],
          [[m, round(monthly[m]["sales"], 2), round(monthly[m]["expenses"], 2), round(monthly[m]["gst_collected"], 2),
            round(monthly[m]["gst_paid"], 2), round(monthly[m]["gst_collected"] - monthly[m]["gst_paid"], 2)] for m in months])
    sheet(wb.create_sheet("Top Customers"), ["Customer", "Total sales"], [[k, round(v, 2)] for k, v in top], {1: 32})
    for w in wb.worksheets:
        for row in w.iter_rows(min_row=2):
            for c in row:
                if isinstance(c.value, float):
                    c.number_format = "#,##0.00"
                elif isinstance(c.value, date):
                    c.number_format = "DD-MMM-YYYY"
    buf = BytesIO()
    wb.save(buf)
    buf.seek(0)
    return buf


def report_docx(invs, user_name):
    import docx
    from docx.shared import Pt
    s, months, monthly, top = stats.summarize(invs)
    d = docx.Document()
    d.styles["Normal"].font.name = "Calibri"
    d.styles["Normal"].font.size = Pt(10)
    d.add_heading("Invoice & Expense Report", 0)
    d.add_paragraph(f"Prepared for {user_name} on {date.today():%d %B %Y}")
    d.add_heading("Summary", 1)
    t = d.add_table(rows=0, cols=2)
    t.style = "Light Grid Accent 1"
    for k, v in [("Total invoices", s["total_invoices"]), ("Revenue", inr(s["revenue"])), ("Expenses", inr(s["expenses"])),
                 ("Pending receivables", inr(s["pending_amount"])), ("Paid / Pending / Overdue", f"{s['paid']} / {s['pending']} / {s['overdue']}"),
                 ("GST collected", inr(s["gst_collected"])), ("GST paid", inr(s["gst_paid"])),
                 ("Net GST payable", inr(s["gst_collected"] - s["gst_paid"]))]:
        r = t.add_row().cells
        r[0].text, r[1].text = k, str(v)
    d.add_heading("Monthly summary", 1)
    t = d.add_table(rows=1, cols=4)
    t.style = "Light Grid Accent 1"
    for c, h in zip(t.rows[0].cells, ["Month", "Sales", "Expenses", "Net GST"]):
        c.text = h
    for m in months:
        r = t.add_row().cells
        r[0].text, r[1].text, r[2].text = m, inr(monthly[m]["sales"]), inr(monthly[m]["expenses"])
        r[3].text = inr(monthly[m]["gst_collected"] - monthly[m]["gst_paid"])
    d.add_heading("Invoices", 1)
    t = d.add_table(rows=1, cols=6)
    t.style = "Light Grid Accent 1"
    for c, h in zip(t.rows[0].cells, ["Invoice", "Type", "Customer", "Date", "Total", "Status"]):
        c.text = h
    for i in invs[:500]:
        r = t.add_row().cells
        for c, v in zip(r, [i.invoice_number, i.invoice_type, i.customer_name or "-", str(i.invoice_date or "-"),
                            inr(i.total), i.effective_status]):
            c.text = str(v)
    buf = BytesIO()
    d.save(buf)
    buf.seek(0)
    return buf


def report_pdf(invs, user_name):
    s, months, monthly, top = stats.summarize(invs)
    buf = BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=14 * mm, rightMargin=14 * mm, topMargin=14 * mm, bottomMargin=14 * mm)
    ss = getSampleStyleSheet()
    el = [Paragraph("Invoice & Expense Report", ParagraphStyle("t", parent=ss["Title"], textColor=NAVY)),
          Paragraph(f"Prepared for {_esc(user_name)} on {date.today():%d %B %Y}", ss["Normal"]), Spacer(1, 6 * mm)]
    summ = [["Metric", "Value"], ["Total invoices", s["total_invoices"]], ["Revenue", _money(s["revenue"])],
            ["Expenses", _money(s["expenses"])], ["Pending receivables", _money(s["pending_amount"])],
            ["Paid / Pending / Overdue", f"{s['paid']} / {s['pending']} / {s['overdue']}"],
            ["GST collected", _money(s["gst_collected"])], ["GST paid", _money(s["gst_paid"])],
            ["Net GST payable", _money(s["gst_collected"] - s["gst_paid"])]]
    t = Table(summ, colWidths=[70 * mm, 60 * mm])
    t.setStyle(_tbl_style())
    el += [t, Spacer(1, 6 * mm)]
    if months:
        rows = [["Month", "Sales", "Expenses", "Net GST"]] + [[m, _money(monthly[m]["sales"]), _money(monthly[m]["expenses"]),
                _money(monthly[m]["gst_collected"] - monthly[m]["gst_paid"])] for m in months]
        t = Table(rows, repeatRows=1)
        t.setStyle(_tbl_style())
        el += [Paragraph("<b>Monthly summary</b>", ss["Heading3"]), t, Spacer(1, 6 * mm)]
    n = ss["Normal"]
    rows = [["Invoice", "Customer", "Date", "Total", "Status"]] + [[i.invoice_number, Paragraph(_esc(i.customer_name or "-"), n),
            str(i.invoice_date or "-"), _money(i.total), i.effective_status.title()] for i in invs[:300]]
    t = Table(rows, repeatRows=1, colWidths=[30 * mm, 55 * mm, 25 * mm, 35 * mm, 25 * mm])
    t.setStyle(_tbl_style())
    el += [Paragraph("<b>Invoices</b>", ss["Heading3"]), t]
    doc.build(el)
    buf.seek(0)
    return buf


def chat_docx(messages, user_name):
    import docx
    d = docx.Document()
    d.add_heading("Chat export", 0)
    d.add_paragraph(f"{user_name} - exported {date.today():%d %B %Y}")
    for m in messages:
        p = d.add_paragraph()
        run = p.add_run(("You" if m.role == "user" else "Assistant") + f" ({m.created_at:%d %b %H:%M}): ")
        run.bold = True
        p.add_run(m.content.replace("**", ""))
    buf = BytesIO()
    d.save(buf)
    buf.seek(0)
    return buf
