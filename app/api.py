import json
import os
import uuid
from datetime import date
from flask import Blueprint, jsonify, request, current_app, send_file, abort
from flask_login import login_required, current_user
from werkzeug.utils import secure_filename
from . import db
from .models import Invoice, LineItem, Document, DocChunk, ChatMessage
from .services import extractor, parser, stats, chatbot, generator

bp = Blueprint("api", __name__)


def _own(model, oid):
    return model.query.filter_by(id=oid, user_id=current_user.id).first_or_404()


def _err(msg, code=400, **extra):
    return jsonify(error=msg, **extra), code


# --------------------------------------------------------------- dashboard
@bp.route("/dashboard")
@login_required
def dashboard():
    invs = Invoice.query.filter_by(user_id=current_user.id).all()
    docs = Document.query.filter_by(user_id=current_user.id).count()
    return jsonify(stats.dashboard(invs, docs))


# --------------------------------------------------------------- documents
@bp.route("/upload", methods=["POST"])
@login_required
def upload():
    f = request.files.get("file")
    if not f or not f.filename:
        return _err("Choose a file to upload.")
    ext = os.path.splitext(f.filename)[1].lower().lstrip(".")
    if ext not in current_app.config["ALLOWED_EXTENSIONS"]:
        return _err("Unsupported file type. Allowed: " + ", ".join(sorted(current_app.config["ALLOWED_EXTENSIONS"])) + ".")
    stored = f"{uuid.uuid4().hex}.{ext}"
    path = os.path.join(current_app.config["UPLOAD_FOLDER"], stored)
    f.save(path)
    if os.path.getsize(path) == 0:
        os.remove(path)
        return _err("The file is empty.")

    res = extractor.extract(path, ext)
    doc_type = parser.detect_type(res["text"])
    fields, w = parser.extract_invoice_fields(res["text"], res["rows"])
    errors, warnings = parser.validate(parser.normalize(fields))
    doc = Document(user_id=current_user.id, filename=secure_filename(f.filename) or stored, stored_name=stored,
                   file_type=ext, doc_type=doc_type, extraction_method=res["method"], text=res["text"],
                   extracted_json=json.dumps(fields), status="review")
    db.session.add(doc)
    db.session.flush()
    for n, c in enumerate(extractor.chunk_text(res["text"])):
        db.session.add(DocChunk(document_id=doc.id, user_id=current_user.id, idx=n, content=c))
    db.session.commit()
    return jsonify(document=doc.to_dict(), extracted=fields, errors=errors,
                   warnings=res["warnings"] + w + warnings, text_preview=res["text"][:1500])


@bp.route("/documents")
@login_required
def documents():
    docs = Document.query.filter_by(user_id=current_user.id).order_by(Document.id.desc()).all()
    return jsonify([d.to_dict() for d in docs])


@bp.route("/documents/<int:did>")
@login_required
def document_detail(did):
    d = _own(Document, did)
    fields = json.loads(d.extracted_json or "{}")
    if d.invoice:
        fields = d.invoice.to_dict()
    errors, warnings = parser.validate(parser.normalize(fields)) if fields else ([], [])
    return jsonify(document=d.to_dict(), extracted=fields, errors=[] if d.invoice else errors, warnings=warnings,
                   text=d.text or "")


@bp.route("/documents/<int:did>/file")
@login_required
def document_file(did):
    d = _own(Document, did)
    return send_file(os.path.join(current_app.config["UPLOAD_FOLDER"], d.stored_name), download_name=d.filename)


@bp.route("/documents/<int:did>", methods=["DELETE"])
@login_required
def document_delete(did):
    d = _own(Document, did)
    if d.invoice:
        d.invoice.document_id = None
    extractor.safe_remove(current_app.config["UPLOAD_FOLDER"], d.stored_name)
    db.session.delete(d)
    db.session.commit()
    return jsonify(ok=True)


@bp.route("/documents/<int:did>/approve", methods=["POST"])
@login_required
def document_approve(did):
    d = _own(Document, did)
    data = request.get_json(silent=True) or {}
    if data.get("reference_only"):
        d.status = "reference"
        db.session.commit()
        return jsonify(ok=True, document=d.to_dict())
    n = parser.normalize(data)
    errors, warnings = parser.validate(n)
    if errors:
        return _err("Please fix the highlighted problems.", errors=errors, warnings=warnings)
    inv = d.invoice
    dup = Invoice.query.filter_by(user_id=current_user.id, invoice_number=n["invoice_number"],
                                  invoice_type=n["invoice_type"]).first()
    if dup and (not inv or dup.id != inv.id):
        return _err(f"Invoice {n['invoice_number']} already exists.", errors=["Duplicate invoice number."])
    if not inv:
        inv = Invoice(user_id=current_user.id, document_id=d.id)
        db.session.add(inv)
    _apply(inv, n)
    d.status = "approved"
    d.doc_type = "invoice"
    d.extracted_json = json.dumps(data)
    db.session.commit()
    return jsonify(ok=True, invoice=inv.to_dict(), warnings=warnings)


# ---------------------------------------------------------------- invoices
def _apply(inv, n):
    for k in ("invoice_number", "invoice_type", "invoice_date", "due_date", "customer_name", "customer_gstin",
              "status", "subtotal", "gst_amount", "total", "notes"):
        setattr(inv, k, n[k])
    inv.items = [LineItem(**it) for it in n["items"]]


@bp.route("/invoices")
@login_required
def invoices_list():
    q = Invoice.query.filter_by(user_id=current_user.id)
    a = request.args
    if a.get("type") in ("sales", "expense"):
        q = q.filter_by(invoice_type=a["type"])
    if a.get("month"):
        try:
            y, m = map(int, a["month"].split("-"))
            start = date(y, m, 1)
            end = date(y + (m == 12), m % 12 + 1, 1)
            q = q.filter(Invoice.invoice_date >= start, Invoice.invoice_date < end)
        except ValueError:
            pass
    term = (a.get("q") or "").strip()
    if term:
        like = f"%{term}%"
        q = q.filter(db.or_(Invoice.invoice_number.ilike(like), Invoice.customer_name.ilike(like)))
    invs = q.order_by(Invoice.invoice_date.desc(), Invoice.id.desc()).all()
    if a.get("status") in ("paid", "pending", "overdue"):
        invs = [i for i in invs if i.effective_status == a["status"]]
    return jsonify([i.to_dict(with_items=False) for i in invs])


@bp.route("/invoices/<int:iid>")
@login_required
def invoice_get(iid):
    return jsonify(_own(Invoice, iid).to_dict())


def _save_invoice(inv=None):
    n = parser.normalize(request.get_json(silent=True) or {})
    errors, warnings = parser.validate(n)
    if errors:
        return _err("Please fix the highlighted problems.", errors=errors, warnings=warnings)
    dup = Invoice.query.filter_by(user_id=current_user.id, invoice_number=n["invoice_number"],
                                  invoice_type=n["invoice_type"]).first()
    if dup and (not inv or dup.id != inv.id):
        return _err(f"Invoice {n['invoice_number']} already exists.", errors=["Duplicate invoice number."])
    if inv is None:
        inv = Invoice(user_id=current_user.id)
        db.session.add(inv)
    _apply(inv, n)
    db.session.commit()
    return jsonify(ok=True, invoice=inv.to_dict(), warnings=warnings)


@bp.route("/invoices", methods=["POST"])
@login_required
def invoice_create():
    return _save_invoice()


@bp.route("/invoices/<int:iid>", methods=["PUT"])
@login_required
def invoice_update(iid):
    return _save_invoice(_own(Invoice, iid))


@bp.route("/invoices/<int:iid>/status", methods=["PATCH"])
@login_required
def invoice_status(iid):
    inv = _own(Invoice, iid)
    st = (request.get_json(silent=True) or {}).get("status")
    if st not in ("paid", "pending"):
        return _err("Invalid status.")
    inv.status = st
    db.session.commit()
    return jsonify(ok=True, invoice=inv.to_dict(with_items=False))


@bp.route("/invoices/<int:iid>", methods=["DELETE"])
@login_required
def invoice_delete(iid):
    inv = _own(Invoice, iid)
    db.session.delete(inv)
    db.session.commit()
    return jsonify(ok=True)


@bp.route("/invoices/<int:iid>/pdf")
@login_required
def invoice_pdf(iid):
    inv = _own(Invoice, iid)
    buf = generator.invoice_pdf(inv, current_user.name)
    safe = "".join(c if c.isalnum() or c in "-_" else "_" for c in inv.invoice_number)
    return send_file(buf, mimetype="application/pdf", as_attachment=True, download_name=f"invoice_{safe}.pdf")


# ----------------------------------------------------------------- reports
@bp.route("/reports/<fmt>")
@login_required
def report(fmt):
    q = Invoice.query.filter_by(user_id=current_user.id)
    a = request.args
    if a.get("type") in ("sales", "expense"):
        q = q.filter_by(invoice_type=a["type"])
    for key, op in (("from", ">="), ("to", "<=")):
        d = parser.parse_date(a.get(key))
        if d:
            q = q.filter(Invoice.invoice_date >= d if op == ">=" else Invoice.invoice_date <= d)
    invs = q.order_by(Invoice.invoice_date).all()
    if fmt == "xlsx":
        buf, mime = generator.report_xlsx(invs, current_user.name), \
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    elif fmt == "docx":
        buf, mime = generator.report_docx(invs, current_user.name), \
            "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    elif fmt == "pdf":
        buf, mime = generator.report_pdf(invs, current_user.name), "application/pdf"
    else:
        abort(404)
    return send_file(buf, mimetype=mime, as_attachment=True, download_name=f"invoice_report_{date.today()}.{fmt}")


# -------------------------------------------------------------------- chat
@bp.route("/chat", methods=["POST"])
@login_required
def chat():
    data = request.get_json(silent=True) or {}
    text = (data.get("message") or "").strip()
    if not text:
        return _err("Type a question first.")
    if len(text) > 1000:
        return _err("Please keep questions under 1000 characters.")
    doc_id = data.get("doc_id")
    if doc_id:
        _own(Document, int(doc_id))
    ctx = {}
    last = ChatMessage.query.filter_by(user_id=current_user.id, role="assistant").order_by(ChatMessage.id.desc()).first()
    if last and last.meta:
        ctx = json.loads(last.meta).get("ctx", {})
    result, new_ctx = chatbot.respond(current_user, text, ctx, int(doc_id) if doc_id else None)
    db.session.add(ChatMessage(user_id=current_user.id, role="user", content=text))
    meta = {k: result[k] for k in ("table", "actions", "sources") if k in result}
    meta["ctx"] = new_ctx
    db.session.add(ChatMessage(user_id=current_user.id, role="assistant", content=result["reply"], meta=json.dumps(meta)))
    db.session.commit()
    return jsonify(reply=result["reply"], **{k: v for k, v in meta.items() if k != "ctx"})


@bp.route("/chat/history")
@login_required
def chat_history():
    msgs = ChatMessage.query.filter_by(user_id=current_user.id).order_by(ChatMessage.id.desc()).limit(100).all()
    out = []
    for m in reversed(msgs):
        d = m.to_dict()
        d.pop("ctx", None)
        out.append(d)
    return jsonify(out)


@bp.route("/chat/clear", methods=["DELETE"])
@login_required
def chat_clear():
    ChatMessage.query.filter_by(user_id=current_user.id).delete()
    db.session.commit()
    return jsonify(ok=True)


@bp.route("/chat/suggestions")
@login_required
def chat_suggestions():
    return jsonify(chatbot.suggestions(current_user))


@bp.route("/chat/export")
@login_required
def chat_export():
    msgs = ChatMessage.query.filter_by(user_id=current_user.id).order_by(ChatMessage.id).all()
    if request.args.get("format") == "docx":
        return send_file(generator.chat_docx(msgs, current_user.name), as_attachment=True, download_name="chat_export.docx",
                         mimetype="application/vnd.openxmlformats-officedocument.wordprocessingml.document")
    from io import BytesIO
    lines = [f"[{m.created_at:%Y-%m-%d %H:%M}] {'You' if m.role == 'user' else 'Assistant'}: {m.content.replace('**', '')}"
             for m in msgs]
    return send_file(BytesIO("\n\n".join(lines).encode("utf-8")), as_attachment=True, download_name="chat_export.txt",
                     mimetype="text/plain")
