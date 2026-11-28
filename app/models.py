import json
from datetime import datetime, date
from flask_login import UserMixin
from sqlalchemy.dialects.mysql import LONGTEXT
from werkzeug.security import generate_password_hash, check_password_hash
from . import db, login_manager

LongText = db.Text().with_variant(LONGTEXT(), "mysql")


class User(UserMixin, db.Model):
    __tablename__ = "users"
    id = db.Column(db.Integer, primary_key=True)
    name = db.Column(db.String(120), nullable=False)
    email = db.Column(db.String(190), unique=True, nullable=False, index=True)
    password_hash = db.Column(db.String(255), nullable=False)
    role = db.Column(db.String(20), default="user", nullable=False)  # user | admin
    is_active = db.Column(db.Boolean, default=True, nullable=False)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def set_password(self, pw):
        self.password_hash = generate_password_hash(pw)

    def check_password(self, pw):
        return check_password_hash(self.password_hash, pw)

    @property
    def is_admin(self):
        return self.role == "admin"


@login_manager.user_loader
def load_user(uid):
    return db.session.get(User, int(uid))


class Document(db.Model):
    __tablename__ = "documents"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    filename = db.Column(db.String(255), nullable=False)
    stored_name = db.Column(db.String(255), nullable=False)
    file_type = db.Column(db.String(10))
    doc_type = db.Column(db.String(30), default="other")
    extraction_method = db.Column(db.String(40))
    text = db.Column(LongText)
    extracted_json = db.Column(LongText)
    status = db.Column(db.String(20), default="review")  # review | approved | reference
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    chunks = db.relationship("DocChunk", backref="document", cascade="all, delete-orphan")
    invoice = db.relationship("Invoice", backref="document", uselist=False)

    def to_dict(self):
        return {
            "id": self.id, "filename": self.filename, "file_type": self.file_type,
            "doc_type": self.doc_type, "method": self.extraction_method, "status": self.status,
            "created_at": self.created_at.strftime("%Y-%m-%d %H:%M"),
            "invoice_id": self.invoice.id if self.invoice else None,
            "invoice_number": self.invoice.invoice_number if self.invoice else None,
        }


class DocChunk(db.Model):
    __tablename__ = "doc_chunks"
    id = db.Column(db.Integer, primary_key=True)
    document_id = db.Column(db.Integer, db.ForeignKey("documents.id"), nullable=False, index=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    idx = db.Column(db.Integer, default=0)
    content = db.Column(db.Text, nullable=False)


class Invoice(db.Model):
    __tablename__ = "invoices"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    document_id = db.Column(db.Integer, db.ForeignKey("documents.id"), nullable=True)
    invoice_number = db.Column(db.String(60), nullable=False, index=True)
    invoice_type = db.Column(db.String(10), default="sales", nullable=False)  # sales | expense
    invoice_date = db.Column(db.Date)
    due_date = db.Column(db.Date)
    customer_name = db.Column(db.String(200))
    customer_gstin = db.Column(db.String(20))
    subtotal = db.Column(db.Float, default=0.0)
    gst_amount = db.Column(db.Float, default=0.0)
    total = db.Column(db.Float, default=0.0)
    status = db.Column(db.String(10), default="pending")  # paid | pending (overdue is derived)
    notes = db.Column(db.Text)
    created_at = db.Column(db.DateTime, default=datetime.utcnow)
    items = db.relationship("LineItem", backref="invoice", cascade="all, delete-orphan", order_by="LineItem.id")
    __table_args__ = (db.UniqueConstraint("user_id", "invoice_number", "invoice_type", name="uq_user_invoice"),)

    @property
    def effective_status(self):
        if self.status == "paid":
            return "paid"
        if self.due_date and self.due_date < date.today():
            return "overdue"
        return "pending"

    def to_dict(self, with_items=True):
        d = {
            "id": self.id, "invoice_number": self.invoice_number, "invoice_type": self.invoice_type,
            "invoice_date": self.invoice_date.isoformat() if self.invoice_date else "",
            "due_date": self.due_date.isoformat() if self.due_date else "",
            "customer_name": self.customer_name or "", "customer_gstin": self.customer_gstin or "",
            "subtotal": self.subtotal or 0, "gst_amount": self.gst_amount or 0, "total": self.total or 0,
            "status": self.status, "effective_status": self.effective_status, "notes": self.notes or "",
            "document_id": self.document_id,
        }
        if with_items:
            d["items"] = [i.to_dict() for i in self.items]
        return d


class LineItem(db.Model):
    __tablename__ = "line_items"
    id = db.Column(db.Integer, primary_key=True)
    invoice_id = db.Column(db.Integer, db.ForeignKey("invoices.id"), nullable=False, index=True)
    description = db.Column(db.String(300), nullable=False)
    quantity = db.Column(db.Float, default=1.0)
    rate = db.Column(db.Float, default=0.0)
    gst_rate = db.Column(db.Float, default=0.0)
    amount = db.Column(db.Float, default=0.0)

    def to_dict(self):
        return {"description": self.description, "quantity": self.quantity, "rate": self.rate,
                "gst_rate": self.gst_rate, "amount": self.amount}


class ChatMessage(db.Model):
    __tablename__ = "chat_messages"
    id = db.Column(db.Integer, primary_key=True)
    user_id = db.Column(db.Integer, db.ForeignKey("users.id"), nullable=False, index=True)
    role = db.Column(db.String(10), nullable=False)  # user | assistant
    content = db.Column(db.Text, nullable=False)
    meta = db.Column(db.Text)  # JSON: table, actions, sources
    created_at = db.Column(db.DateTime, default=datetime.utcnow)

    def to_dict(self):
        d = {"id": self.id, "role": self.role, "content": self.content,
             "time": self.created_at.strftime("%Y-%m-%d %H:%M")}
        if self.meta:
            try:
                d.update(json.loads(self.meta))
            except ValueError:
                pass
        return d
