from datetime import date

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy.exc import IntegrityError

from app.extensions import db
from app.models import (
    PAYMENT_METHODS,
    Category,
    Notification,
    RecurringExecutionLog,
    RecurringTransaction,
    Transaction,
    Wallet,
)
from app.recurring import recurring_bp
from app.utils import (
    advance_date,
    apply_wallet_delta,
    parse_iso_date,
    parse_positive_decimal,
)

VALID_FREQUENCIES = ("daily", "weekly", "monthly", "yearly")


def process_due_recurring_for_user(user_id: int, as_of: date | None = None) -> int:
    """Idempotently generate transactions for all active due recurring rules."""
    today = as_of or date.today()
    due_rules = RecurringTransaction.query.filter(
        RecurringTransaction.user_id == user_id,
        RecurringTransaction.status == "active",
        RecurringTransaction.next_run_date <= today,
    ).all()

    generated = 0
    for rule in due_rules:
        safety_counter = 0
        while rule.next_run_date <= today and safety_counter < 36:
            safety_counter += 1
            sched_date = rule.next_run_date
            idem_key = f"{rule.id}:{sched_date.isoformat()}"

            if RecurringExecutionLog.query.filter_by(idempotency_key=idem_key).first():
                rule.next_run_date = advance_date(sched_date, rule.frequency)
                db.session.commit()
                continue

            try:
                wallet = (
                    Wallet.query.filter_by(id=rule.wallet_id, user_id=user_id).first()
                    if rule.wallet_id
                    else None
                )
                if wallet is not None:
                    apply_wallet_delta(wallet, rule.transaction_type, rule.amount)

                tx = Transaction(
                    user_id=user_id,
                    category_id=rule.category_id,
                    wallet_id=wallet.id if wallet else None,
                    title=rule.title,
                    amount=rule.amount,
                    original_amount=rule.amount,
                    currency=wallet.currency if wallet else "INR",
                    transaction_type=rule.transaction_type,
                    payment_method=rule.payment_method,
                    transaction_date=sched_date,
                    description=rule.description or f"Auto-generated ({rule.frequency} recurring)",
                )
                db.session.add(tx)
                db.session.flush()

                log = RecurringExecutionLog(
                    user_id=user_id,
                    recurring_id=rule.id,
                    transaction_id=tx.id,
                    scheduled_date=sched_date,
                    idempotency_key=idem_key,
                    status="success",
                )
                db.session.add(log)
                db.session.add(
                    Notification(
                        user_id=user_id,
                        title="Recurring Transaction Posted",
                        message=f"'{rule.title}' ({rule.amount}) was automatically posted for {sched_date.isoformat()}.",
                        category="recurring",
                    )
                )
                rule.next_run_date = advance_date(sched_date, rule.frequency)
                db.session.commit()
                generated += 1
            except (IntegrityError, ValueError) as exc:
                db.session.rollback()
                # Record failed attempt cleanly without duplicating
                if not RecurringExecutionLog.query.filter_by(idempotency_key=idem_key).first():
                    db.session.add(
                        RecurringExecutionLog(
                            user_id=user_id,
                            recurring_id=rule.id,
                            transaction_id=None,
                            scheduled_date=sched_date,
                            idempotency_key=idem_key,
                            status=f"skipped: {str(exc)[:20]}",
                        )
                    )
                    rule.next_run_date = advance_date(sched_date, rule.frequency)
                    db.session.commit()
                break
    return generated


@recurring_bp.route("/")
@login_required
def index():
    process_due_recurring_for_user(current_user.id)
    rules = (
        RecurringTransaction.query.filter_by(user_id=current_user.id)
        .order_by(RecurringTransaction.status.asc(), RecurringTransaction.next_run_date.asc())
        .all()
    )
    logs = (
        RecurringExecutionLog.query.filter_by(user_id=current_user.id)
        .order_by(RecurringExecutionLog.executed_at.desc())
        .limit(20)
        .all()
    )
    categories = Category.query.filter_by(user_id=current_user.id).order_by(Category.name.asc()).all()
    wallets = Wallet.query.filter_by(user_id=current_user.id).order_by(Wallet.name.asc()).all()
    return render_template(
        "recurring.html",
        rules=rules,
        logs=logs,
        categories=categories,
        wallets=wallets,
        payment_methods=PAYMENT_METHODS,
        frequencies=VALID_FREQUENCIES,
        today_iso=date.today().isoformat(),
    )


@recurring_bp.route("/create", methods=["POST"])
@login_required
def create():
    title = (request.form.get("title") or "").strip()
    tx_type = (request.form.get("transaction_type") or "").strip().lower()
    amount = parse_positive_decimal(request.form.get("amount"))
    freq = (request.form.get("frequency") or "").strip().lower()
    start_date = parse_iso_date(request.form.get("start_date"))
    cat_raw = (request.form.get("category_id") or "").strip()
    wallet_raw = (request.form.get("wallet_id") or "").strip()
    pm = (request.form.get("payment_method") or "").strip()
    desc = (request.form.get("description") or "").strip() or None

    cat = Category.query.filter_by(id=int(cat_raw), user_id=current_user.id).first() if cat_raw.isdigit() else None
    wallet = Wallet.query.filter_by(id=int(wallet_raw), user_id=current_user.id).first() if wallet_raw.isdigit() else None

    if (
        not title
        or tx_type not in ("income", "expense")
        or amount is None
        or freq not in VALID_FREQUENCIES
        or start_date is None
        or not cat
        or cat.type != tx_type
        or not pm
    ):
        flash("Please provide valid recurring transaction details.", "danger")
        return redirect(url_for("recurring.index")), 400

    rule = RecurringTransaction(
        user_id=current_user.id,
        category_id=cat.id,
        wallet_id=wallet.id if wallet else None,
        title=title,
        amount=amount,
        transaction_type=tx_type,
        payment_method=pm,
        frequency=freq,
        start_date=start_date,
        next_run_date=start_date,
        status="active",
        description=desc,
    )
    db.session.add(rule)
    db.session.commit()
    process_due_recurring_for_user(current_user.id)
    flash(f"Recurring rule '{title}' created.", "success")
    return redirect(url_for("recurring.index"))


@recurring_bp.route("/<int:rid>/edit", methods=["POST"])
@login_required
def edit(rid: int):
    rule = RecurringTransaction.query.filter_by(id=rid, user_id=current_user.id).first()
    if not rule:
        flash("Recurring transaction not found.", "danger")
        return redirect(url_for("recurring.index")), 404

    title = (request.form.get("title") or "").strip()
    amount = parse_positive_decimal(request.form.get("amount"))
    freq = (request.form.get("frequency") or "").strip().lower()
    next_run = parse_iso_date(request.form.get("next_run_date"))
    if not title or amount is None or freq not in VALID_FREQUENCIES or next_run is None:
        flash("Invalid recurring rule update.", "danger")
        return redirect(url_for("recurring.index")), 400

    rule.title = title
    rule.amount = amount
    rule.frequency = freq
    rule.next_run_date = next_run
    db.session.commit()
    flash(f"Recurring rule '{rule.title}' updated.", "success")
    return redirect(url_for("recurring.index"))


@recurring_bp.route("/<int:rid>/toggle", methods=["POST"])
@login_required
def toggle_status(rid: int):
    rule = RecurringTransaction.query.filter_by(id=rid, user_id=current_user.id).first()
    if not rule:
        flash("Recurring transaction not found.", "danger")
        return redirect(url_for("recurring.index")), 404

    rule.status = "paused" if rule.status == "active" else "active"
    db.session.commit()
    flash(f"Recurring rule '{rule.title}' is now {rule.status}.", "info")
    return redirect(url_for("recurring.index"))


@recurring_bp.route("/<int:rid>/delete", methods=["POST"])
@login_required
def delete(rid: int):
    rule = RecurringTransaction.query.filter_by(id=rid, user_id=current_user.id).first()
    if not rule:
        flash("Recurring transaction not found.", "danger")
        return redirect(url_for("recurring.index")), 404

    db.session.delete(rule)
    db.session.commit()
    flash("Recurring rule deleted.", "info")
    return redirect(url_for("recurring.index"))


@recurring_bp.route("/process-due", methods=["POST"])
@login_required
def process_due():
    count = process_due_recurring_for_user(current_user.id)
    flash(f"Processed {count} due recurring transaction(s).", "success")
    return redirect(url_for("recurring.index"))
