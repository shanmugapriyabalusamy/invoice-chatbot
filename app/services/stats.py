"""Aggregations used by the dashboard, chatbot and reports."""
from collections import defaultdict


def summarize(invs):
    s = {"total_invoices": len(invs), "revenue": 0.0, "expenses": 0.0, "gst_collected": 0.0, "gst_paid": 0.0,
         "pending_amount": 0.0, "paid": 0, "pending": 0, "overdue": 0, "paid_amount": 0.0, "unpaid_amount": 0.0}
    monthly = defaultdict(lambda: {"sales": 0.0, "expenses": 0.0, "gst_collected": 0.0, "gst_paid": 0.0})
    cust = defaultdict(float)
    for i in invs:
        st = i.effective_status
        s[st] += 1
        key = i.invoice_date.strftime("%Y-%m") if i.invoice_date else None
        tot, gst = i.total or 0.0, i.gst_amount or 0.0
        if i.invoice_type == "sales":
            s["revenue"] += tot
            s["gst_collected"] += gst
            if st != "paid":
                s["pending_amount"] += tot
            cust[i.customer_name or "Unknown"] += tot
            if key:
                monthly[key]["sales"] += tot
                monthly[key]["gst_collected"] += gst
        else:
            s["expenses"] += tot
            s["gst_paid"] += gst
            if key:
                monthly[key]["expenses"] += tot
                monthly[key]["gst_paid"] += gst
        if st == "paid":
            s["paid_amount"] += tot
        else:
            s["unpaid_amount"] += tot
    months = sorted(monthly)
    top = sorted(cust.items(), key=lambda kv: kv[1], reverse=True)[:5]
    return s, months, monthly, top


def dashboard(invs, doc_count):
    s, months, monthly, top = summarize(invs)
    run, cumulative = 0.0, []
    for m in months:
        run += monthly[m]["sales"]
        cumulative.append(round(run, 2))
    r = lambda k: round(s[k], 2)
    return {
        "cards": {"total_invoices": s["total_invoices"], "revenue": r("revenue"), "expenses": r("expenses"),
                  "pending_amount": r("pending_amount"), "paid": s["paid"], "overdue": s["overdue"],
                  "documents": doc_count, "gst_net": round(s["gst_collected"] - s["gst_paid"], 2)},
        "months": months,
        "sales": [round(monthly[m]["sales"], 2) for m in months],
        "expenses": [round(monthly[m]["expenses"], 2) for m in months],
        "gst_collected": [round(monthly[m]["gst_collected"], 2) for m in months],
        "gst_paid": [round(monthly[m]["gst_paid"], 2) for m in months],
        "revenue_trend": cumulative,
        "paid_vs_unpaid": {"paid": r("paid_amount"), "unpaid": r("unpaid_amount")},
        "status": {"paid": s["paid"], "pending": s["pending"], "overdue": s["overdue"]},
        "top_customers": {"labels": [k for k, _ in top], "values": [round(v, 2) for _, v in top]},
    }
