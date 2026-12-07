from datetime import date

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.bills import bills_bp
from app.extensions import db
from app.models import (
    BILL_TYPES,
    Bill,
    BillPayment,
    Category,
    Transaction,
    Wallet,
    utc_now,
)
from app.utils import (
    apply_wallet_delta,
    parse_iso_date,
    parse_positive_decimal,
)


@bills_bp.route("/")
@login_required
def index():
    today = date.today()
    bills = (
        Bill.query.filter_by(user_id=current_user.id)
        .order_by(Bill.status.asc(), Bill.due_date.asc())
        .all()
    )
    pending_bills = [b for b in bills if b.status == "pending"]
    overdue_bills = [b for b in pending_bills if b.due_date < today]
    upcoming_bills = [b for b in pending_bills if b.due_date >= today]
    paid_bills = [b for b in bills if b.status == "paid"]

    payments = (
        BillPayment.query.filter_by(user_id=current_user.id)
        .order_by(BillPayment.payment_date.desc(), BillPayment.id.desc())
        .limit(20)
        .all()
    )
    categories = (
        Category.query.filter_by(user_id=current_user.id, type="expense")
        .order_by(Category.name.asc())
        .all()
    )
    wallets = Wallet.query.filter_by(user_id=current_user.id).order_by(Wallet.name.asc()).all()

    return render_template(
        "bills.html",
        bills=bills,
        pending_bills=pending_bills,
        overdue_bills=overdue_bills,
        upcoming_bills=upcoming_bills,
        paid_bills=paid_bills,
        payments=payments,
        bill_types=BILL_TYPES,
        categories=categories,
        wallets=wallets,
        pending_total=round(sum(b.amount_float for b in pending_bills), 2),
        overdue_total=round(sum(b.amount_float for b in overdue_bills), 2),
        today=today,
        today_iso=today.isoformat(),
    )


@bills_bp.route("/create", methods=["POST"])
@login_required
def create():
    name = (request.form.get("bill_name") or "").strip()
    b_type = (request.form.get("bill_type") or "").strip()
    amount = parse_positive_decimal(request.form.get("amount"))
    due_date = parse_iso_date(request.form.get("due_date"))
    rem_raw = (request.form.get("reminder_date") or "").strip()
    reminder_date = parse_iso_date(rem_raw) if rem_raw else None
    cat_raw = (request.form.get("category_id") or "").strip()
    wallet_raw = (request.form.get("wallet_id") or "").strip()
    is_emi = request.form.get("is_emi") == "on"
    emi_months_raw = (request.form.get("emi_total_months") or "").strip()
    emi_total = int(emi_months_raw) if is_emi and emi_months_raw.isdigit() else None

    if not name or b_type not in BILL_TYPES or amount is None or due_date is None:
        flash("Please provide a valid bill name, type, amount, and due date.", "danger")
        return redirect(url_for("bills.index")), 400

    cat = Category.query.filter_by(id=int(cat_raw), user_id=current_user.id, type="expense").first() if cat_raw.isdigit() else None
    wallet = Wallet.query.filter_by(id=int(wallet_raw), user_id=current_user.id).first() if wallet_raw.isdigit() else None

    bill = Bill(
        user_id=current_user.id,
        category_id=cat.id if cat else None,
        wallet_id=wallet.id if wallet else None,
        bill_name=name,
        bill_type=b_type,
        amount=amount,
        due_date=due_date,
        reminder_date=reminder_date,
        is_emi=is_emi,
        emi_total_months=emi_total,
    )
    db.session.add(bill)
    db.session.commit()
    flash(f"Bill '{name}' added.", "success")
    return redirect(url_for("bills.index"))


@bills_bp.route("/<int:bid>/edit", methods=["POST"])
@login_required
def edit(bid: int):
    bill = Bill.query.filter_by(id=bid, user_id=current_user.id).first()
    if not bill:
        flash("Bill not found.", "danger")
        return redirect(url_for("bills.index")), 404

    name = (request.form.get("bill_name") or "").strip()
    amount = parse_positive_decimal(request.form.get("amount"))
    due_date = parse_iso_date(request.form.get("due_date"))
    if not name or amount is None or due_date is None:
        flash("Invalid bill details.", "danger")
        return redirect(url_for("bills.index")), 400

    bill.bill_name = name
    bill.amount = amount
    bill.due_date = due_date
    db.session.commit()
    flash(f"Bill '{bill.bill_name}' updated.", "success")
    return redirect(url_for("bills.index"))


@bills_bp.route("/<int:bid>/mark-paid", methods=["POST"])
@login_required
def mark_paid(bid: int):
    bill = Bill.query.filter_by(id=bid, user_id=current_user.id).first()
    if not bill:
        flash("Bill not found.", "danger")
        return redirect(url_for("bills.index")), 404

    if bill.status == "paid":
        flash("Bill is already marked as paid.", "info")
        return redirect(url_for("bills.index"))

    wallet = (
        Wallet.query.filter_by(id=bill.wallet_id, user_id=current_user.id).first()
        if bill.wallet_id
        else None
    )
    cat = (
        Category.query.filter_by(id=bill.category_id, user_id=current_user.id).first()
        if bill.category_id
        else Category.query.filter_by(user_id=current_user.id, name="Bills", type="expense").first()
        or Category.query.filter_by(user_id=current_user.id, type="expense").first()
    )

    try:
        if wallet is not None:
            apply_wallet_delta(wallet, "expense", bill.amount)

        tx = None
        if cat is not None:
            tx = Transaction(
                user_id=current_user.id,
                category_id=cat.id,
                wallet_id=wallet.id if wallet else None,
                title=f"Bill Paid: {bill.bill_name}",
                amount=bill.amount,
                original_amount=bill.amount,
                currency=wallet.currency if wallet else "INR",
                transaction_type="expense",
                payment_method=wallet.wallet_type if wallet else "Bank Transfer",
                transaction_date=date.today(),
                description=f"{bill.bill_type} bill payment",
            )
            db.session.add(tx)
            db.session.flush()

        db.session.add(
            BillPayment(
                user_id=current_user.id,
                bill_id=bill.id,
                wallet_id=wallet.id if wallet else None,
                transaction_id=tx.id if tx else None,
                amount_paid=bill.amount,
                payment_date=date.today(),
            )
        )
        bill.status = "paid"
        bill.paid_at = utc_now()
        if bill.is_emi:
            bill.emi_paid_months += 1
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("bills.index")), 400

    flash(f"Bill '{bill.bill_name}' marked as paid.", "success")
    return redirect(url_for("bills.index"))


@bills_bp.route("/<int:bid>/mark-pending", methods=["POST"])
@login_required
def mark_pending(bid: int):
    bill = Bill.query.filter_by(id=bid, user_id=current_user.id).first()
    if not bill:
        flash("Bill not found.", "danger")
        return redirect(url_for("bills.index")), 404

    bill.status = "pending"
    bill.paid_at = None
    db.session.commit()
    flash(f"Bill '{bill.bill_name}' marked as pending.", "info")
    return redirect(url_for("bills.index"))


@bills_bp.route("/<int:bid>/delete", methods=["POST"])
@login_required
def delete(bid: int):
    bill = Bill.query.filter_by(id=bid, user_id=current_user.id).first()
    if not bill:
        flash("Bill not found.", "danger")
        return redirect(url_for("bills.index")), 404

    db.session.delete(bill)
    db.session.commit()
    flash("Bill deleted.", "info")
    return redirect(url_for("bills.index"))
