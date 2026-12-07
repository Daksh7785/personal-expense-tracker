from datetime import date, timedelta

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.models import Subscription, Wallet
from app.subscriptions import subscriptions_bp
from app.utils import parse_iso_date, parse_positive_decimal


@subscriptions_bp.route("/")
@login_required
def index():
    today = date.today()
    subs = (
        Subscription.query.filter_by(user_id=current_user.id)
        .order_by(Subscription.status.asc(), Subscription.next_renewal_date.asc())
        .all()
    )
    active_subs = [s for s in subs if s.status == "active"]
    monthly_total = round(sum(s.monthly_equivalent for s in active_subs), 2)
    yearly_total = round(monthly_total * 12, 2)
    upcoming_7d = [
        s for s in active_subs if today <= s.next_renewal_date <= today + timedelta(days=7)
    ]
    wallets = Wallet.query.filter_by(user_id=current_user.id).order_by(Wallet.name.asc()).all()

    return render_template(
        "subscriptions.html",
        subs=subs,
        active_count=len(active_subs),
        monthly_total=monthly_total,
        yearly_total=yearly_total,
        upcoming_7d=upcoming_7d,
        wallets=wallets,
        today=today,
        today_iso=today.isoformat(),
    )


@subscriptions_bp.route("/create", methods=["POST"])
@login_required
def create():
    name = (request.form.get("name") or "").strip()
    amount = parse_positive_decimal(request.form.get("amount"))
    freq = (request.form.get("billing_frequency") or "monthly").strip().lower()
    renewal = parse_iso_date(request.form.get("next_renewal_date"))
    cat_name = (request.form.get("category_name") or "Subscriptions").strip() or "Subscriptions"
    wallet_raw = (request.form.get("wallet_id") or "").strip()
    wallet = Wallet.query.filter_by(id=int(wallet_raw), user_id=current_user.id).first() if wallet_raw.isdigit() else None

    if not name or amount is None or freq not in ("monthly", "yearly") or renewal is None:
        flash("Please provide valid subscription details.", "danger")
        return redirect(url_for("subscriptions.index")), 400

    db.session.add(
        Subscription(
            user_id=current_user.id,
            wallet_id=wallet.id if wallet else None,
            name=name[:120],
            amount=amount,
            billing_frequency=freq,
            next_renewal_date=renewal,
            status="active",
            category_name=cat_name[:80],
        )
    )
    db.session.commit()
    flash(f"Subscription '{name}' added.", "success")
    return redirect(url_for("subscriptions.index"))


@subscriptions_bp.route("/<int:sid>/toggle", methods=["POST"])
@login_required
def toggle(sid: int):
    sub = Subscription.query.filter_by(id=sid, user_id=current_user.id).first()
    if not sub:
        flash("Subscription not found.", "danger")
        return redirect(url_for("subscriptions.index")), 404
    sub.status = "cancelled" if sub.status == "active" else "active"
    db.session.commit()
    flash(f"Subscription '{sub.name}' marked as {sub.status}.", "info")
    return redirect(url_for("subscriptions.index"))


@subscriptions_bp.route("/<int:sid>/delete", methods=["POST"])
@login_required
def delete(sid: int):
    sub = Subscription.query.filter_by(id=sid, user_id=current_user.id).first()
    if not sub:
        flash("Subscription not found.", "danger")
        return redirect(url_for("subscriptions.index")), 404
    db.session.delete(sub)
    db.session.commit()
    flash("Subscription removed.", "info")
    return redirect(url_for("subscriptions.index"))
