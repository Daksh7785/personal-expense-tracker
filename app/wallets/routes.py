from datetime import date
from decimal import Decimal

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from sqlalchemy import or_

from app.extensions import db
from app.models import (
    SUPPORTED_CURRENCIES,
    WALLET_TYPES,
    Transaction,
    Wallet,
    WalletTransfer,
)
from app.utils import (
    apply_wallet_delta,
    compute_net_worth,
    parse_decimal_allow_negative,
    parse_iso_date,
    parse_non_negative_decimal,
    parse_positive_decimal,
)
from app.wallets import wallets_bp


@wallets_bp.route("/")
@login_required
def index():
    wallets = (
        Wallet.query.filter_by(user_id=current_user.id)
        .order_by(Wallet.created_at.asc())
        .all()
    )
    asset_wallets = [w for w in wallets if not w.is_credit_card]
    credit_wallets = [w for w in wallets if w.is_credit_card]
    transfers = (
        WalletTransfer.query.filter_by(user_id=current_user.id)
        .order_by(WalletTransfer.transfer_date.desc(), WalletTransfer.id.desc())
        .limit(25)
        .all()
    )
    nw = compute_net_worth(current_user.id)

    return render_template(
        "wallets.html",
        wallets=wallets,
        asset_wallets=asset_wallets,
        credit_wallets=credit_wallets,
        transfers=transfers,
        wallet_types=WALLET_TYPES,
        currencies=SUPPORTED_CURRENCIES,
        nw=nw,
        today_iso=date.today().isoformat(),
    )


@wallets_bp.route("/create", methods=["POST"])
@login_required
def create_wallet():
    name = (request.form.get("name") or "").strip()
    wallet_type = (request.form.get("wallet_type") or "").strip()
    currency = (request.form.get("currency") or "INR").strip().upper()
    allow_negative = request.form.get("allow_negative") == "on"

    if not name or len(name) > 100 or wallet_type not in WALLET_TYPES:
        flash("Valid wallet name and wallet type are required.", "danger")
        return redirect(url_for("wallets.index")), 400

    if currency not in SUPPORTED_CURRENCIES:
        currency = "INR"

    init_raw = request.form.get("initial_balance")
    init_bal = (
        parse_decimal_allow_negative(init_raw)
        if init_raw and init_raw.strip()
        else Decimal("0.00")
    )
    if init_bal is None or (not allow_negative and wallet_type != "Credit Card" and init_bal < 0):
        flash("Initial balance is invalid for the selected wallet settings.", "danger")
        return redirect(url_for("wallets.index")), 400

    limit_raw = (request.form.get("credit_limit") or "").strip()
    credit_limit = parse_positive_decimal(limit_raw) if limit_raw else None

    wallet = Wallet(
        user_id=current_user.id,
        name=name,
        wallet_type=wallet_type,
        balance=init_bal,
        initial_balance=init_bal,
        credit_limit=credit_limit,
        allow_negative=allow_negative,
        currency=currency,
    )
    db.session.add(wallet)
    db.session.commit()
    flash(f"Wallet '{name}' created.", "success")
    return redirect(url_for("wallets.index"))


@wallets_bp.route("/<int:wid>")
@login_required
def wallet_detail(wid: int):
    wallet = Wallet.query.filter_by(id=wid, user_id=current_user.id).first()
    if not wallet:
        flash("Wallet not found.", "danger")
        return redirect(url_for("wallets.index")), 404

    transactions = (
        Transaction.query.filter_by(user_id=current_user.id, wallet_id=wid)
        .order_by(Transaction.transaction_date.desc(), Transaction.id.desc())
        .limit(50)
        .all()
    )
    transfers = (
        WalletTransfer.query.filter(
            WalletTransfer.user_id == current_user.id,
            or_(WalletTransfer.from_wallet_id == wid, WalletTransfer.to_wallet_id == wid),
        )
        .order_by(WalletTransfer.transfer_date.desc(), WalletTransfer.id.desc())
        .limit(30)
        .all()
    )
    return render_template(
        "wallet_detail.html", wallet=wallet, transactions=transactions, transfers=transfers
    )


@wallets_bp.route("/<int:wid>/edit", methods=["POST"])
@login_required
def edit_wallet(wid: int):
    wallet = Wallet.query.filter_by(id=wid, user_id=current_user.id).first()
    if not wallet:
        flash("Wallet not found.", "danger")
        return redirect(url_for("wallets.index")), 404

    name = (request.form.get("name") or "").strip()
    if not name or len(name) > 100:
        flash("Wallet name is required.", "danger")
        return redirect(url_for("wallets.index")), 400

    wallet.name = name
    wallet.allow_negative = request.form.get("allow_negative") == "on"
    limit_raw = (request.form.get("credit_limit") or "").strip()
    wallet.credit_limit = parse_positive_decimal(limit_raw) if limit_raw else None
    db.session.commit()
    flash(f"Wallet '{wallet.name}' updated.", "success")
    return redirect(url_for("wallets.index"))


@wallets_bp.route("/<int:wid>/delete", methods=["POST"])
@login_required
def delete_wallet(wid: int):
    wallet = Wallet.query.filter_by(id=wid, user_id=current_user.id).first()
    if not wallet:
        flash("Wallet not found.", "danger")
        return redirect(url_for("wallets.index")), 404

    name = wallet.name
    db.session.delete(wallet)
    db.session.commit()
    flash(f"Wallet '{name}' deleted.", "info")
    return redirect(url_for("wallets.index"))


@wallets_bp.route("/transfer", methods=["POST"])
@login_required
def transfer():
    from_id = request.form.get("from_wallet_id", "").strip()
    to_id = request.form.get("to_wallet_id", "").strip()
    amount = parse_positive_decimal(request.form.get("amount"))
    t_date = parse_iso_date(request.form.get("transfer_date"), fallback=date.today())
    note = (request.form.get("note") or "").strip() or None

    if not from_id.isdigit() or not to_id.isdigit() or from_id == to_id or amount is None or t_date is None:
        flash("Select two different wallets, a positive amount, and a valid date.", "danger")
        return redirect(url_for("wallets.index")), 400

    from_w = Wallet.query.filter_by(id=int(from_id), user_id=current_user.id).first()
    to_w = Wallet.query.filter_by(id=int(to_id), user_id=current_user.id).first()
    if not from_w or not to_w:
        flash("Selected wallet not found.", "danger")
        return redirect(url_for("wallets.index")), 404

    try:
        # Debit source wallet (same effect as expense on source)
        apply_wallet_delta(from_w, "expense", amount)
        # Credit destination wallet (same effect as income on destination / reduces CC due)
        apply_wallet_delta(to_w, "income", amount)
        db.session.add(
            WalletTransfer(
                user_id=current_user.id,
                from_wallet_id=from_w.id,
                to_wallet_id=to_w.id,
                amount=amount,
                transfer_date=t_date,
                note=note,
            )
        )
        db.session.commit()
    except ValueError as exc:
        db.session.rollback()
        flash(str(exc), "danger")
        return redirect(url_for("wallets.index")), 400

    flash(f"Transferred {amount} from '{from_w.name}' to '{to_w.name}'.", "success")
    return redirect(url_for("wallets.index"))
