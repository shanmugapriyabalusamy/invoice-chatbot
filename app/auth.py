import re
import smtplib
from email.message import EmailMessage
from urllib.parse import urlparse
from flask import Blueprint, render_template, redirect, url_for, flash, request, current_app
from flask_login import login_user, logout_user, login_required, current_user
from itsdangerous import URLSafeTimedSerializer, BadSignature, SignatureExpired
from . import db
from .models import User

bp = Blueprint("auth", __name__)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def _serializer():
    return URLSafeTimedSerializer(current_app.config["SECRET_KEY"])


def _password_problem(pw):
    if len(pw) < 8:
        return "Password must be at least 8 characters."
    if not re.search(r"[A-Za-z]", pw) or not re.search(r"\d", pw):
        return "Password must contain letters and numbers."
    return None


def _safe_next(target):
    if target and target.startswith("/") and not target.startswith("//") and not urlparse(target).netloc:
        return target
    return None


def _send_reset(user, link):
    cfg = current_app.config
    if not cfg["MAIL_SERVER"]:
        print(f"\n[PASSWORD RESET] {user.email}: {link}\n")
        return False
    msg = EmailMessage()
    msg["Subject"] = "Reset your password"
    msg["From"] = cfg["MAIL_FROM"] or cfg["MAIL_USERNAME"]
    msg["To"] = user.email
    msg.set_content(f"Hi {user.name},\n\nUse this link to reset your password (valid for 1 hour):\n{link}\n")
    with smtplib.SMTP(cfg["MAIL_SERVER"], cfg["MAIL_PORT"]) as s:
        s.starttls()
        if cfg["MAIL_USERNAME"]:
            s.login(cfg["MAIL_USERNAME"], cfg["MAIL_PASSWORD"])
        s.send_message(msg)
    return True


@bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    if request.method == "POST":
        name = request.form.get("name", "").strip()
        email = request.form.get("email", "").strip().lower()
        pw = request.form.get("password", "")
        if not name or not EMAIL_RE.match(email):
            flash("Enter your name and a valid email address.", "danger")
        elif pw != request.form.get("confirm", ""):
            flash("Passwords do not match.", "danger")
        elif _password_problem(pw):
            flash(_password_problem(pw), "danger")
        elif User.query.filter_by(email=email).first():
            flash("An account with this email already exists.", "danger")
        else:
            u = User(name=name, email=email)
            u.set_password(pw)
            db.session.add(u)
            db.session.commit()
            login_user(u)
            return redirect(url_for("main.dashboard"))
    return render_template("register.html")


@bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("main.dashboard"))
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        u = User.query.filter_by(email=email).first()
        if u and u.check_password(request.form.get("password", "")):
            if not u.is_active:
                flash("This account has been disabled. Contact the administrator.", "danger")
            else:
                login_user(u, remember=bool(request.form.get("remember")))
                return redirect(_safe_next(request.args.get("next")) or url_for("main.dashboard"))
        else:
            flash("Invalid email or password.", "danger")
    return render_template("login.html")


@bp.route("/logout")
@login_required
def logout():
    logout_user()
    flash("You have been logged out.", "info")
    return redirect(url_for("auth.login"))


@bp.route("/forgot-password", methods=["GET", "POST"])
def forgot():
    if request.method == "POST":
        email = request.form.get("email", "").strip().lower()
        u = User.query.filter_by(email=email).first()
        if u:
            link = url_for("auth.reset", token=_serializer().dumps(u.email, salt="pw-reset"), _external=True)
            try:
                sent = _send_reset(u, link)
            except Exception as e:  # SMTP problems must not reveal whether the account exists
                print("[mail error]", e)
                sent = False
            if current_app.debug and not sent:
                flash(f"Dev mode (no mail server configured). Reset link: {link}", "warning")
        flash("If that email is registered, a reset link has been sent.", "info")
        return redirect(url_for("auth.login"))
    return render_template("forgot.html")


@bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset(token):
    try:
        email = _serializer().loads(token, salt="pw-reset", max_age=3600)
    except SignatureExpired:
        flash("This reset link has expired. Please request a new one.", "danger")
        return redirect(url_for("auth.forgot"))
    except BadSignature:
        flash("Invalid reset link.", "danger")
        return redirect(url_for("auth.forgot"))
    u = User.query.filter_by(email=email).first_or_404()
    if request.method == "POST":
        pw = request.form.get("password", "")
        if pw != request.form.get("confirm", ""):
            flash("Passwords do not match.", "danger")
        elif _password_problem(pw):
            flash(_password_problem(pw), "danger")
        else:
            u.set_password(pw)
            db.session.commit()
            flash("Password updated. You can log in now.", "success")
            return redirect(url_for("auth.login"))
    return render_template("reset.html", token=token)
