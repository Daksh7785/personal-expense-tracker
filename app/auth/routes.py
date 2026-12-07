import hashlib
import json
import os
import secrets
from datetime import timedelta

from flask import (
    Response,
    current_app,
    flash,
    redirect,
    render_template,
    request,
    session,
    url_for,
)
from flask_login import current_user, login_required, login_user, logout_user
from sqlalchemy.exc import IntegrityError

from app.auth import auth_bp
from app.auth.forms import (
    CategoryForm,
    ForgotPasswordForm,
    LoginForm,
    PasswordChangeForm,
    PreferencesForm,
    ProfileForm,
    RegisterForm,
    ResetPasswordForm,
)
from app.extensions import db
from app.models import (
    Asset,
    Bill,
    BillPayment,
    Budget,
    Category,
    CategoryRule,
    ChallengeProgress,
    ChatHistory,
    ExpenseGroup,
    ExpenseSplit,
    FinancialAlert,
    FinancialHealthScore,
    GroupMember,
    Liability,
    Loan,
    LoanPayment,
    Notification,
    Receipt,
    RecurringExecutionLog,
    RecurringTransaction,
    SavingsChallenge,
    SavingsGoal,
    Settlement,
    SharedExpense,
    Subscription,
    Transaction,
    User,
    UserBadge,
    UserSettings,
    Wallet,
    WalletTransfer,
    seed_user_defaults,
    utc_now,
)

MAX_FAILED_ATTEMPTS = 5
LOCKOUT_MINUTES = 15


@auth_bp.route("/register", methods=["GET", "POST"])
def register():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))

    form = RegisterForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        existing = User.query.filter_by(email=email).first()
        if existing:
            flash("An account with this email already exists.", "danger")
            return render_template("register.html", form=form), 400

        user = User(full_name=form.full_name.data.strip(), email=email)
        user.set_password(form.password.data)
        db.session.add(user)
        try:
            db.session.commit()
        except IntegrityError:
            db.session.rollback()
            flash("An account with this email already exists.", "danger")
            return render_template("register.html", form=form), 400

        seed_user_defaults(user.id)
        flash("Account created successfully! Please sign in.", "success")
        return redirect(url_for("auth.login"))

    status = 400 if request.method == "POST" else 200
    return render_template("register.html", form=form), status


@auth_bp.route("/login", methods=["GET", "POST"])
def login():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))

    form = LoginForm()
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = User.query.filter_by(email=email).first()

        if user and user.is_locked():
            mins = user.remaining_lock_minutes()
            flash(
                f"Account temporarily locked due to repeated failed logins. Try again in {mins} minute(s).",
                "danger",
            )
            return render_template("login.html", form=form), 429

        if user and user.check_password(form.password.data):
            user.failed_login_attempts = 0
            user.locked_until = None
            user.last_login_at = utc_now()
            db.session.commit()
            seed_user_defaults(user.id)

            session.clear()
            session.permanent = True
            login_user(user, remember=form.remember_me.data)
            flash(f"Welcome back, {user.full_name}!", "success")
            next_page = request.args.get("next")
            if next_page and next_page.startswith("/") and not next_page.startswith("//"):
                return redirect(next_page)
            return redirect(url_for("dashboard.index"))

        if user:
            if user.locked_until and utc_now() >= user.locked_until:
                user.failed_login_attempts = 0
                user.locked_until = None
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= MAX_FAILED_ATTEMPTS:
                user.locked_until = utc_now() + timedelta(minutes=LOCKOUT_MINUTES)
                db.session.commit()
                flash(
                    f"Too many failed login attempts. Account locked for {LOCKOUT_MINUTES} minutes.",
                    "danger",
                )
                return render_template("login.html", form=form), 429
            remaining = MAX_FAILED_ATTEMPTS - user.failed_login_attempts
            db.session.commit()
            flash(
                f"Invalid email or password. {remaining} attempt(s) left before temporary lockout.",
                "danger",
            )
        else:
            flash("Invalid email or password.", "danger")
        return render_template("login.html", form=form), 401

    status = 400 if request.method == "POST" else 200
    return render_template("login.html", form=form), status


@auth_bp.route("/forgot-password", methods=["GET", "POST"])
def forgot_password():
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))

    form = ForgotPasswordForm()
    reset_url = None
    if form.validate_on_submit():
        email = form.email.data.strip().lower()
        user = User.query.filter_by(email=email).first()
        if user:
            raw_token = secrets.token_urlsafe(32)
            user.reset_token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
            user.reset_token_expires_at = utc_now() + timedelta(minutes=30)
            db.session.commit()
            reset_url = url_for("auth.reset_password", token=raw_token, _external=True)
        flash(
            "If an account exists for that email, a 30-minute password reset link has been generated below.",
            "info",
        )
    return render_template("forgot_password.html", form=form, reset_url=reset_url)


@auth_bp.route("/reset-password/<token>", methods=["GET", "POST"])
def reset_password(token: str):
    if current_user.is_authenticated:
        return redirect(url_for("dashboard.index"))

    token_hash = hashlib.sha256(token.encode("utf-8")).hexdigest()
    user = User.query.filter_by(reset_token_hash=token_hash).first()
    if not user or not user.reset_token_expires_at or utc_now() > user.reset_token_expires_at:
        flash("Password reset link is invalid or has expired.", "danger")
        return redirect(url_for("auth.forgot_password")), 400

    form = ResetPasswordForm()
    if form.validate_on_submit():
        user.set_password(form.password.data)
        user.reset_token_hash = None
        user.reset_token_expires_at = None
        user.failed_login_attempts = 0
        user.locked_until = None
        user.session_version += 1
        db.session.commit()
        flash("Your password has been reset. Please sign in with your new password.", "success")
        return redirect(url_for("auth.login"))

    status = 400 if request.method == "POST" else 200
    return render_template("reset_password.html", form=form), status


@auth_bp.route("/logout", methods=["POST", "GET"])
@login_required
def logout():
    logout_user()
    session.clear()
    flash("You have been signed out safely.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/settings", methods=["GET", "POST"])
@login_required
def settings():
    user_settings = UserSettings.query.filter_by(user_id=current_user.id).first()
    if not user_settings:
        user_settings = UserSettings(user_id=current_user.id)
        db.session.add(user_settings)
        db.session.commit()

    profile_form = ProfileForm(obj=current_user)
    prefs_form = PreferencesForm(obj=user_settings)
    password_form = PasswordChangeForm()
    category_form = CategoryForm()

    action = request.form.get("action")
    if request.method == "POST":
        if action == "profile" and profile_form.validate_on_submit():
            new_email = profile_form.email.data.strip().lower()
            conflict = User.query.filter(
                User.email == new_email, User.id != current_user.id
            ).first()
            if conflict:
                flash("That email is already used by another account.", "danger")
            else:
                current_user.full_name = profile_form.full_name.data.strip()
                current_user.email = new_email
                db.session.commit()
                flash("Profile updated successfully.", "success")
                return redirect(url_for("auth.settings"))

        elif action == "preferences" and prefs_form.validate_on_submit():
            user_settings.preferred_currency = prefs_form.preferred_currency.data
            user_settings.date_format = prefs_form.date_format.data
            user_settings.theme = prefs_form.theme.data
            user_settings.email_alerts = prefs_form.email_alerts.data
            user_settings.budget_alerts = prefs_form.budget_alerts.data
            user_settings.bill_reminders = prefs_form.bill_reminders.data
            db.session.commit()
            flash("Application preferences saved.", "success")
            return redirect(url_for("auth.settings"))

        elif action == "password" and password_form.validate_on_submit():
            if not current_user.check_password(password_form.current_password.data):
                flash("Current password is incorrect.", "danger")
            else:
                current_user.set_password(password_form.new_password.data)
                current_user.session_version += 1
                db.session.commit()
                login_user(current_user)
                flash(
                    "Password updated and all other active sessions signed out.",
                    "success",
                )
                return redirect(url_for("auth.settings"))

        elif action == "category" and category_form.validate_on_submit():
            cat_name = category_form.name.data.strip()
            cat_type = category_form.type.data
            exists = Category.query.filter(
                Category.user_id == current_user.id,
                db.func.lower(Category.name) == cat_name.lower(),
                Category.type == cat_type,
            ).first()
            if exists:
                flash(f"Category '{cat_name}' ({cat_type}) already exists.", "warning")
            else:
                db.session.add(
                    Category(user_id=current_user.id, name=cat_name, type=cat_type)
                )
                db.session.commit()
                flash(f"Added {cat_type} category '{cat_name}'.", "success")
                return redirect(url_for("auth.settings"))

    categories = (
        Category.query.filter_by(user_id=current_user.id)
        .order_by(Category.type.asc(), Category.name.asc())
        .all()
    )
    rules = CategoryRule.query.filter_by(user_id=current_user.id).order_by(CategoryRule.keyword.asc()).all()
    return render_template(
        "settings.html",
        profile_form=profile_form,
        prefs_form=prefs_form,
        password_form=password_form,
        category_form=category_form,
        categories=categories,
        rules=rules,
        user_settings=user_settings,
    )


@auth_bp.route("/settings/revoke-sessions", methods=["POST"])
@login_required
def revoke_sessions():
    current_user.session_version += 1
    db.session.commit()
    login_user(current_user)
    flash("All other active sessions have been signed out.", "success")
    return redirect(url_for("auth.settings"))


@auth_bp.route("/settings/export-data")
@login_required
def export_personal_data():
    """Export all user-owned financial data as JSON (excluding password hashes)."""
    data = {
        "user": {
            "id": current_user.id,
            "full_name": current_user.full_name,
            "email": current_user.email,
            "created_at": current_user.created_at.isoformat(),
        },
        "wallets": [
            {
                "name": w.name,
                "type": w.wallet_type,
                "balance": str(w.balance),
                "currency": w.currency,
            }
            for w in Wallet.query.filter_by(user_id=current_user.id).all()
        ],
        "transactions": [
            {
                "title": t.title,
                "type": t.transaction_type,
                "amount": str(t.amount),
                "currency": t.currency,
                "date": t.transaction_date.isoformat(),
                "payment_method": t.payment_method,
                "description": t.description,
            }
            for t in Transaction.query.filter_by(user_id=current_user.id).all()
        ],
        "budgets": [
            {
                "category": b.category.name if b.category else "Overall",
                "monthly_limit": str(b.monthly_limit),
                "month": b.budget_month,
                "year": b.budget_year,
            }
            for b in Budget.query.filter_by(user_id=current_user.id).all()
        ],
        "savings_goals": [
            {
                "title": g.title,
                "target_amount": str(g.target_amount),
                "current_amount": str(g.current_amount),
                "deadline": g.deadline.isoformat() if g.deadline else None,
            }
            for g in SavingsGoal.query.filter_by(user_id=current_user.id).all()
        ],
    }
    return Response(
        json.dumps(data, indent=2),
        mimetype="application/json",
        headers={"Content-Disposition": "attachment; filename=spendwise_personal_data.json"},
    )


@auth_bp.route("/settings/delete-account", methods=["POST"])
@login_required
def delete_account():
    pw = request.form.get("confirm_password", "")
    if not current_user.check_password(pw):
        flash("Account deletion cancelled: incorrect password.", "danger")
        return redirect(url_for("auth.settings")), 400

    uid = current_user.id
    user = db.session.get(User, uid)

    # Remove uploaded receipt files from disk before deleting DB rows
    upload_dir = current_app.config.get("UPLOAD_FOLDER", "")
    for r in Receipt.query.filter_by(user_id=uid).all():
        fpath = os.path.join(upload_dir, r.stored_filename) if upload_dir else ""
        if fpath and os.path.exists(fpath):
            try:
                os.remove(fpath)
            except OSError:
                pass

    logout_user()
    session.clear()

    # Delete child tables in dependency-safe order (handles ON DELETE RESTRICT FKs)
    for model in (
        BillPayment,
        RecurringExecutionLog,
        Receipt,
        Transaction,
        RecurringTransaction,
        Bill,
        Budget,
        CategoryRule,
        Subscription,
        WalletTransfer,
        FinancialAlert,
        Category,
        Wallet,
        ChallengeProgress,
        SavingsChallenge,
        SavingsGoal,
        UserBadge,
        Asset,
        Liability,
        LoanPayment,
        Loan,
        ExpenseSplit,
        Settlement,
        SharedExpense,
        GroupMember,
        ExpenseGroup,
        FinancialHealthScore,
        ChatHistory,
        Notification,
        UserSettings,
    ):
        model.query.filter_by(user_id=uid).delete(synchronize_session=False)

    db.session.delete(user)
    db.session.commit()
    flash("Your SpendWise account and all associated data have been permanently deleted.", "info")
    return redirect(url_for("auth.login"))


@auth_bp.route("/settings/categories/<int:cid>/delete", methods=["POST"])
@login_required
def delete_category(cid: int):
    cat = Category.query.filter_by(id=cid, user_id=current_user.id).first()
    if not cat:
        flash("Category not found.", "danger")
        return redirect(url_for("auth.settings"))

    in_tx = Transaction.query.filter_by(user_id=current_user.id, category_id=cid).count()
    in_rec = RecurringTransaction.query.filter_by(user_id=current_user.id, category_id=cid).count()
    if in_tx > 0 or in_rec > 0:
        flash(
            f"Cannot delete '{cat.name}' because {in_tx} transaction(s) and {in_rec} recurring rule(s) reference it.",
            "warning",
        )
        return redirect(url_for("auth.settings"))

    db.session.delete(cat)
    db.session.commit()
    flash(f"Category '{cat.name}' deleted.", "info")
    return redirect(url_for("auth.settings"))


@auth_bp.route("/settings/rules/<int:rid>/delete", methods=["POST"])
@login_required
def delete_rule(rid: int):
    rule = CategoryRule.query.filter_by(id=rid, user_id=current_user.id).first()
    if rule:
        db.session.delete(rule)
        db.session.commit()
        flash("Auto-categorization rule removed.", "info")
    return redirect(url_for("auth.settings"))
