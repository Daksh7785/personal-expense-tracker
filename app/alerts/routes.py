from flask import flash, redirect, render_template, url_for
from flask_login import current_user, login_required

from app.alerts import alerts_bp
from app.extensions import db
from app.intelligence_engine import (
    compute_financial_health_score,
    evaluate_unusual_spending,
)
from app.models import FinancialAlert, Notification


@alerts_bp.route("/")
@login_required
def index():
    active_alerts = evaluate_unusual_spending(current_user.id)
    alert_history = (
        FinancialAlert.query.filter_by(user_id=current_user.id)
        .order_by(FinancialAlert.created_at.desc())
        .limit(30)
        .all()
    )
    health = compute_financial_health_score(current_user.id, persist=True)
    notifications = (
        Notification.query.filter_by(user_id=current_user.id)
        .order_by(Notification.created_at.desc())
        .limit(20)
        .all()
    )
    return render_template(
        "alerts.html",
        active_alerts=active_alerts,
        alert_history=alert_history,
        health=health,
        notifications=notifications,
    )


@alerts_bp.route("/<int:aid>/dismiss", methods=["POST"])
@login_required
def dismiss(aid: int):
    alert = FinancialAlert.query.filter_by(id=aid, user_id=current_user.id).first()
    if not alert:
        flash("Alert not found.", "danger")
        return redirect(url_for("alerts.index")), 404
    alert.is_dismissed = True
    db.session.commit()
    flash("Spending alert dismissed.", "info")
    return redirect(url_for("alerts.index"))


@alerts_bp.route("/notifications/mark-read", methods=["POST"])
@login_required
def mark_notifications_read():
    Notification.query.filter_by(user_id=current_user.id, is_read=False).update(
        {"is_read": True}
    )
    db.session.commit()
    flash("All notifications marked as read.", "success")
    return redirect(url_for("alerts.index"))
