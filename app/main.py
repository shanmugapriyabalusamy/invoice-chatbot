import os
from functools import wraps
from flask import Blueprint, render_template, redirect, url_for, flash, request, abort, current_app
from flask_login import login_required, current_user
from . import db
from .models import User, Invoice, Document, DocChunk, ChatMessage
from .auth import _password_problem

bp = Blueprint("main", __name__)


def admin_required(f):
    @wraps(f)
    @login_required
    def wrapper(*a, **kw):
        if not current_user.is_admin:
            abort(403)
        return f(*a, **kw)
    return wrapper


@bp.route("/")
def index():
    return redirect(url_for("main.dashboard" if current_user.is_authenticated else "auth.login"))


@bp.route("/dashboard")
@login_required
def dashboard():
    return render_template("dashboard.html")


@bp.route("/documents")
@login_required
def documents():
    return render_template("documents.html")


@bp.route("/invoices")
@login_required
def invoices():
    return render_template("invoices.html")


@bp.route("/chat")
@login_required
def chat():
    return render_template("chat.html")


@bp.route("/reports")
@login_required
def reports():
    return render_template("reports.html")


@bp.route("/profile", methods=["GET", "POST"])
@login_required
def profile():
    if request.method == "POST":
        if request.form.get("action") == "name":
            name = request.form.get("name", "").strip()
            if name:
                current_user.name = name
                db.session.commit()
                flash("Profile updated.", "success")
        else:
            pw = request.form.get("new_password", "")
            if not current_user.check_password(request.form.get("current_password", "")):
                flash("Current password is incorrect.", "danger")
            elif pw != request.form.get("confirm", ""):
                flash("New passwords do not match.", "danger")
            elif _password_problem(pw):
                flash(_password_problem(pw), "danger")
            else:
                current_user.set_password(pw)
                db.session.commit()
                flash("Password changed.", "success")
        return redirect(url_for("main.profile"))
    return render_template("profile.html")


# ------------------------------ admin ------------------------------
@bp.route("/admin")
@admin_required
def admin():
    rows = []
    for u in User.query.order_by(User.id).all():
        rows.append({
            "user": u,
            "invoices": Invoice.query.filter_by(user_id=u.id).count(),
            "documents": Document.query.filter_by(user_id=u.id).count(),
        })
    totals = {"users": len(rows), "invoices": Invoice.query.count(), "documents": Document.query.count(),
              "messages": ChatMessage.query.count()}
    return render_template("admin.html", rows=rows, totals=totals)


def _purge_user(u):
    for inv in Invoice.query.filter_by(user_id=u.id).all():
        db.session.delete(inv)  # cascades to line items
    db.session.flush()
    for d in Document.query.filter_by(user_id=u.id).all():
        try:
            os.remove(os.path.join(current_app.config["UPLOAD_FOLDER"], d.stored_name))
        except OSError:
            pass
        db.session.delete(d)  # cascades to chunks
    ChatMessage.query.filter_by(user_id=u.id).delete()
    db.session.delete(u)


@bp.route("/admin/users/<int:uid>/<action>", methods=["POST"])
@admin_required
def admin_user_action(uid, action):
    u = db.session.get(User, uid) or abort(404)
    if u.id == current_user.id:
        flash("You cannot change your own account here.", "warning")
    elif action == "toggle":
        u.is_active = not u.is_active
        flash(f"{u.email} {'enabled' if u.is_active else 'disabled'}.", "success")
    elif action == "role":
        u.role = "user" if u.role == "admin" else "admin"
        flash(f"{u.email} is now {u.role}.", "success")
    elif action == "delete":
        _purge_user(u)
        flash("User and all their data deleted.", "success")
    else:
        abort(400)
    db.session.commit()
    return redirect(url_for("main.admin"))
