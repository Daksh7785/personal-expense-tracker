from datetime import date

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.assets import assets_bp
from app.extensions import db
from app.models import Asset, Liability, Wallet
from app.utils import (
    compute_net_worth,
    parse_iso_date,
    parse_positive_decimal,
)

ASSET_TYPES = ("Cash", "Bank Balance", "Digital Wallet", "Investments", "Property", "Other Assets")
LIABILITY_TYPES = ("Personal Loan", "Credit Card Due", "Mortgage", "Other Debts")


@assets_bp.route("/")
@login_required
def index():
    assets = Asset.query.filter_by(user_id=current_user.id).order_by(Asset.value.desc()).all()
    liabilities = (
        Liability.query.filter_by(user_id=current_user.id)
        .order_by(Liability.amount.desc())
        .all()
    )
    wallets = Wallet.query.filter_by(user_id=current_user.id).all()
    nw = compute_net_worth(current_user.id)

    return render_template(
        "net_worth.html",
        assets=assets,
        liabilities=liabilities,
        wallets=wallets,
        nw=nw,
        asset_types=ASSET_TYPES,
        liability_types=LIABILITY_TYPES,
        today_iso=date.today().isoformat(),
    )


@assets_bp.route("/assets/create", methods=["POST"])
@login_required
def create_asset():
    name = (request.form.get("name") or "").strip()
    a_type = (request.form.get("asset_type") or "").strip()
    val = parse_positive_decimal(request.form.get("value"))
    v_date = parse_iso_date(request.form.get("valuation_date"), fallback=date.today())
    notes = (request.form.get("notes") or "").strip() or None

    if not name or a_type not in ASSET_TYPES or val is None or v_date is None:
        flash("Please provide valid asset details.", "danger")
        return redirect(url_for("assets.index")), 400

    db.session.add(
        Asset(
            user_id=current_user.id,
            name=name[:140],
            asset_type=a_type,
            value=val,
            valuation_date=v_date,
            notes=notes,
        )
    )
    db.session.commit()
    flash(f"Asset '{name}' added.", "success")
    return redirect(url_for("assets.index"))


@assets_bp.route("/assets/<int:aid>/edit", methods=["POST"])
@login_required
def edit_asset(aid: int):
    asset = Asset.query.filter_by(id=aid, user_id=current_user.id).first()
    if not asset:
        flash("Asset not found.", "danger")
        return redirect(url_for("assets.index")), 404

    name = (request.form.get("name") or "").strip()
    val = parse_positive_decimal(request.form.get("value"))
    if not name or val is None:
        flash("Invalid asset update.", "danger")
        return redirect(url_for("assets.index")), 400

    asset.name = name[:140]
    asset.value = val
    db.session.commit()
    flash(f"Asset '{asset.name}' updated.", "success")
    return redirect(url_for("assets.index"))


@assets_bp.route("/assets/<int:aid>/delete", methods=["POST"])
@login_required
def delete_asset(aid: int):
    asset = Asset.query.filter_by(id=aid, user_id=current_user.id).first()
    if not asset:
        flash("Asset not found.", "danger")
        return redirect(url_for("assets.index")), 404
    db.session.delete(asset)
    db.session.commit()
    flash("Asset removed.", "info")
    return redirect(url_for("assets.index"))


@assets_bp.route("/liabilities/create", methods=["POST"])
@login_required
def create_liability():
    name = (request.form.get("name") or "").strip()
    l_type = (request.form.get("liability_type") or "").strip()
    amt = parse_positive_decimal(request.form.get("amount"))
    due_raw = (request.form.get("due_date") or "").strip()
    due_date = parse_iso_date(due_raw) if due_raw else None
    notes = (request.form.get("notes") or "").strip() or None

    if not name or l_type not in LIABILITY_TYPES or amt is None:
        flash("Please provide valid liability details.", "danger")
        return redirect(url_for("assets.index")), 400

    db.session.add(
        Liability(
            user_id=current_user.id,
            name=name[:140],
            liability_type=l_type,
            amount=amt,
            due_date=due_date,
            notes=notes,
        )
    )
    db.session.commit()
    flash(f"Liability '{name}' added.", "success")
    return redirect(url_for("assets.index"))


@assets_bp.route("/liabilities/<int:lid>/edit", methods=["POST"])
@login_required
def edit_liability(lid: int):
    liab = Liability.query.filter_by(id=lid, user_id=current_user.id).first()
    if not liab:
        flash("Liability not found.", "danger")
        return redirect(url_for("assets.index")), 404

    name = (request.form.get("name") or "").strip()
    amt = parse_positive_decimal(request.form.get("amount"))
    if not name or amt is None:
        flash("Invalid liability update.", "danger")
        return redirect(url_for("assets.index")), 400

    liab.name = name[:140]
    liab.amount = amt
    db.session.commit()
    flash(f"Liability '{liab.name}' updated.", "success")
    return redirect(url_for("assets.index"))


@assets_bp.route("/liabilities/<int:lid>/delete", methods=["POST"])
@login_required
def delete_liability(lid: int):
    liab = Liability.query.filter_by(id=lid, user_id=current_user.id).first()
    if not liab:
        flash("Liability not found.", "danger")
        return redirect(url_for("assets.index")), 404
    db.session.delete(liab)
    db.session.commit()
    flash("Liability removed.", "info")
    return redirect(url_for("assets.index"))
