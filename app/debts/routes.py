from datetime import date
from decimal import Decimal

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.debts import debts_bp
from app.extensions import db
from app.models import Loan, LoanPayment
from app.utils import (
    parse_iso_date,
    parse_non_negative_decimal,
    parse_positive_decimal,
)


@debts_bp.route("/")
@login_required
def index():
    loans = (
        Loan.query.filter_by(user_id=current_user.id)
        .order_by(Loan.status.asc(), Loan.due_date.is_(None), Loan.due_date.asc())
        .all()
    )
    borrowed_loans = [l for l in loans if l.loan_direction == "borrowed"]
    lent_loans = [l for l in loans if l.loan_direction == "lent"]

    total_owed = round(
        sum(l.outstanding_float for l in borrowed_loans if l.status == "active"), 2
    )
    total_to_receive = round(
        sum(l.outstanding_float for l in lent_loans if l.status == "active"), 2
    )

    payments = (
        LoanPayment.query.filter_by(user_id=current_user.id)
        .order_by(LoanPayment.payment_date.desc(), LoanPayment.id.desc())
        .limit(20)
        .all()
    )

    return render_template(
        "debts.html",
        borrowed_loans=borrowed_loans,
        lent_loans=lent_loans,
        total_owed=total_owed,
        total_to_receive=total_to_receive,
        payments=payments,
        today_iso=date.today().isoformat(),
    )


@debts_bp.route("/create", methods=["POST"])
@login_required
def create():
    party = (request.form.get("person_or_institution") or "").strip()
    direction = (request.form.get("loan_direction") or "").strip().lower()
    principal = parse_positive_decimal(request.form.get("principal_amount"))
    rate_raw = (request.form.get("interest_rate") or "0").strip()
    rate = parse_non_negative_decimal(rate_raw) if rate_raw else Decimal("0.00")
    due_raw = (request.form.get("due_date") or "").strip()
    due_date = parse_iso_date(due_raw) if due_raw else None
    notes = (request.form.get("notes") or "").strip() or None

    if not party or direction not in ("borrowed", "lent") or principal is None or rate is None:
        flash("Please provide valid loan/debt details.", "danger")
        return redirect(url_for("debts.index")), 400

    loan = Loan(
        user_id=current_user.id,
        person_or_institution=party[:160],
        loan_direction=direction,
        principal_amount=principal,
        outstanding_amount=principal,
        interest_rate=rate,
        due_date=due_date,
        status="active",
        notes=notes,
    )
    db.session.add(loan)
    db.session.commit()
    flash(f"Recorded {direction} entry for '{party}'.", "success")
    return redirect(url_for("debts.index"))


@debts_bp.route("/<int:lid>/repay", methods=["POST"])
@login_required
def repay(lid: int):
    loan = Loan.query.filter_by(id=lid, user_id=current_user.id).first()
    if not loan:
        flash("Loan record not found.", "danger")
        return redirect(url_for("debts.index")), 404

    amt = parse_positive_decimal(request.form.get("amount"))
    p_date = parse_iso_date(request.form.get("payment_date"), fallback=date.today())
    note = (request.form.get("note") or "").strip() or None

    if amt is None or p_date is None or amt > Decimal(str(loan.outstanding_amount)):
        flash("Repayment amount must be positive and cannot exceed outstanding balance.", "danger")
        return redirect(url_for("debts.index")), 400

    db.session.add(
        LoanPayment(
            user_id=current_user.id,
            loan_id=loan.id,
            amount=amt,
            payment_date=p_date,
            note=note,
        )
    )
    loan.outstanding_amount = Decimal(str(loan.outstanding_amount)) - amt
    if loan.outstanding_amount <= Decimal("0.00"):
        loan.outstanding_amount = Decimal("0.00")
        loan.status = "paid"

    db.session.commit()
    flash(f"Payment of {amt} recorded for '{loan.person_or_institution}'.", "success")
    return redirect(url_for("debts.index"))


@debts_bp.route("/<int:lid>/delete", methods=["POST"])
@login_required
def delete(lid: int):
    loan = Loan.query.filter_by(id=lid, user_id=current_user.id).first()
    if not loan:
        flash("Loan record not found.", "danger")
        return redirect(url_for("debts.index")), 404
    db.session.delete(loan)
    db.session.commit()
    flash("Loan record deleted.", "info")
    return redirect(url_for("debts.index"))
