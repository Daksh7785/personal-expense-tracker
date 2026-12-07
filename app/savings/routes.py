from datetime import date, timedelta
from decimal import Decimal

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.extensions import db
from app.intelligence_engine import evaluate_user_badges
from app.models import ChallengeProgress, SavingsChallenge, SavingsGoal
from app.savings import savings_bp
from app.utils import (
    parse_iso_date,
    parse_non_negative_decimal,
    parse_positive_decimal,
)

GOAL_CATEGORIES = (
    "Emergency Fund",
    "Laptop / Tech",
    "Vacation",
    "Education",
    "Vehicle",
    "Home",
    "General",
)

CHALLENGE_TYPES = (
    ("30_day", "30-Day Savings Challenge"),
    ("weekly", "Weekly Savings Challenge"),
    ("no_spend", "No-Spend Challenge"),
    ("monthly_target", "Monthly Savings Target"),
    ("custom", "Custom Savings Challenge"),
)


@savings_bp.route("/")
@login_required
def index():
    goals = (
        SavingsGoal.query.filter_by(user_id=current_user.id)
        .order_by(SavingsGoal.deadline.is_(None), SavingsGoal.deadline.asc(), SavingsGoal.id.desc())
        .all()
    )
    challenges = (
        SavingsChallenge.query.filter_by(user_id=current_user.id)
        .order_by(SavingsChallenge.status.asc(), SavingsChallenge.end_date.asc())
        .all()
    )
    challenge_stats = {}
    for ch in challenges:
        entries = ch.progress_entries.order_by(ChallengeProgress.progress_date.desc()).all()
        total_saved_ch = round(sum(float(e.amount_saved or 0) for e in entries), 2)
        days_logged = len({e.progress_date for e in entries})
        if ch.challenge_type == "no_spend":
            pct = round(min((days_logged / max(ch.target_days, 1)) * 100, 100.0), 1)
        else:
            pct = (
                round(min((total_saved_ch / ch.target_float) * 100, 100.0), 1)
                if ch.target_float > 0
                else 0.0
            )
        challenge_stats[ch.id] = {
            "saved": total_saved_ch,
            "days_logged": days_logged,
            "pct": pct,
            "entries": entries[:5],
        }

    badges = evaluate_user_badges(current_user.id)

    total_target = round(sum(g.target_float for g in goals), 2)
    total_saved = round(sum(g.current_float for g in goals), 2)
    overall_pct = round(min((total_saved / total_target) * 100, 100.0), 1) if total_target > 0 else 0.0

    return render_template(
        "savings.html",
        goals=goals,
        challenges=challenges,
        challenge_stats=challenge_stats,
        badges=badges,
        goal_categories=GOAL_CATEGORIES,
        challenge_types=CHALLENGE_TYPES,
        total_target=total_target,
        total_saved=total_saved,
        overall_pct=overall_pct,
        today=date.today(),
        today_iso=date.today().isoformat(),
    )


@savings_bp.route("/create", methods=["POST"])
@login_required
def create_goal():
    title = (request.form.get("title") or "").strip()
    goal_cat = (request.form.get("goal_category") or "General").strip() or "General"
    if not title or len(title) > 160:
        flash("Goal title is required and must be under 160 characters.", "danger")
        return redirect(url_for("savings.index")), 400

    target = parse_positive_decimal(request.form.get("target_amount"))
    if target is None:
        flash("Target amount must be a positive number.", "danger")
        return redirect(url_for("savings.index")), 400

    current_raw = request.form.get("current_amount")
    current = (
        parse_non_negative_decimal(current_raw)
        if current_raw and current_raw.strip()
        else Decimal("0.00")
    )
    if current is None:
        flash("Initial saved amount must be 0 or greater.", "danger")
        return redirect(url_for("savings.index")), 400

    deadline_raw = (request.form.get("deadline") or "").strip()
    deadline = parse_iso_date(deadline_raw) if deadline_raw else None
    if deadline_raw and deadline is None:
        flash("Please provide a valid deadline date.", "danger")
        return redirect(url_for("savings.index")), 400

    goal = SavingsGoal(
        user_id=current_user.id,
        title=title,
        goal_category=goal_cat[:80],
        target_amount=target,
        current_amount=current,
        deadline=deadline,
    )
    db.session.add(goal)
    db.session.commit()
    evaluate_user_badges(current_user.id)
    flash(f"Savings goal '{title}' created.", "success")
    return redirect(url_for("savings.index"))


@savings_bp.route("/<int:gid>/contribute", methods=["POST"])
@login_required
def contribute_goal(gid: int):
    goal = SavingsGoal.query.filter_by(id=gid, user_id=current_user.id).first()
    if not goal:
        flash("Savings goal not found.", "danger")
        return redirect(url_for("savings.index")), 404

    delta = parse_positive_decimal(request.form.get("amount"))
    if delta is None:
        flash("Contribution amount must be positive.", "danger")
        return redirect(url_for("savings.index")), 400

    goal.current_amount = (goal.current_amount or Decimal("0.00")) + delta
    db.session.commit()
    evaluate_user_badges(current_user.id)
    flash(f"Updated saved amount for '{goal.title}'.", "success")
    return redirect(url_for("savings.index"))


@savings_bp.route("/<int:gid>/edit", methods=["POST"])
@login_required
def edit_goal(gid: int):
    goal = SavingsGoal.query.filter_by(id=gid, user_id=current_user.id).first()
    if not goal:
        flash("Savings goal not found.", "danger")
        return redirect(url_for("savings.index")), 404

    title = (request.form.get("title") or "").strip()
    goal_cat = (request.form.get("goal_category") or goal.goal_category or "General").strip()
    target = parse_positive_decimal(request.form.get("target_amount"))
    current = parse_non_negative_decimal(request.form.get("current_amount"))
    deadline_raw = (request.form.get("deadline") or "").strip()
    deadline = parse_iso_date(deadline_raw) if deadline_raw else None

    if not title or len(title) > 160 or target is None or current is None or (deadline_raw and deadline is None):
        flash("Invalid savings goal details provided.", "danger")
        return redirect(url_for("savings.index")), 400

    goal.title = title
    goal.goal_category = goal_cat[:80]
    goal.target_amount = target
    goal.current_amount = current
    goal.deadline = deadline
    db.session.commit()
    flash(f"Savings goal '{goal.title}' updated.", "success")
    return redirect(url_for("savings.index"))


@savings_bp.route("/<int:gid>/delete", methods=["POST"])
@login_required
def delete_goal(gid: int):
    goal = SavingsGoal.query.filter_by(id=gid, user_id=current_user.id).first()
    if not goal:
        flash("Savings goal not found.", "danger")
        return redirect(url_for("savings.index")), 404

    title = goal.title
    db.session.delete(goal)
    db.session.commit()
    flash(f"Savings goal '{title}' deleted.", "info")
    return redirect(url_for("savings.index"))


@savings_bp.route("/challenges/create", methods=["POST"])
@login_required
def create_challenge():
    title = (request.form.get("title") or "").strip()
    c_type = (request.form.get("challenge_type") or "30_day").strip()
    valid_types = {k for k, _ in CHALLENGE_TYPES}
    if not title or c_type not in valid_types:
        flash("Provide a valid challenge title and type.", "danger")
        return redirect(url_for("savings.index")), 400

    days_raw = (request.form.get("target_days") or "30").strip()
    target_days = int(days_raw) if days_raw.isdigit() and 1 <= int(days_raw) <= 365 else 30
    if c_type == "weekly":
        target_days = 7
    elif c_type == "30_day":
        target_days = 30

    amt_raw = (request.form.get("target_amount") or "0").strip()
    target_amt = parse_non_negative_decimal(amt_raw) if amt_raw else Decimal("0.00")
    if target_amt is None or (c_type != "no_spend" and target_amt <= 0):
        flash("Target savings amount must be positive.", "danger")
        return redirect(url_for("savings.index")), 400

    start = parse_iso_date(request.form.get("start_date"), fallback=date.today())
    end = start + timedelta(days=target_days)

    ch = SavingsChallenge(
        user_id=current_user.id,
        title=title[:160],
        challenge_type=c_type,
        target_amount=target_amt,
        target_days=target_days,
        start_date=start,
        end_date=end,
    )
    db.session.add(ch)
    db.session.commit()
    flash(f"Savings challenge '{title}' started!", "success")
    return redirect(url_for("savings.index"))


@savings_bp.route("/challenges/<int:cid>/log", methods=["POST"])
@login_required
def log_challenge_progress(cid: int):
    ch = SavingsChallenge.query.filter_by(id=cid, user_id=current_user.id).first()
    if not ch:
        flash("Challenge not found.", "danger")
        return redirect(url_for("savings.index")), 404

    amt_raw = (request.form.get("amount_saved") or "0").strip()
    amt = parse_non_negative_decimal(amt_raw) if amt_raw else Decimal("0.00")
    p_date = parse_iso_date(request.form.get("progress_date"), fallback=date.today())
    note = (request.form.get("note") or "").strip() or None
    if amt is None or p_date is None:
        flash("Invalid challenge check-in.", "danger")
        return redirect(url_for("savings.index")), 400

    db.session.add(
        ChallengeProgress(
            user_id=current_user.id,
            challenge_id=ch.id,
            progress_date=p_date,
            amount_saved=amt,
            note=note,
        )
    )
    db.session.flush()

    entries = ch.progress_entries.all()
    total_saved = sum(float(e.amount_saved or 0) for e in entries)
    days_logged = len({e.progress_date for e in entries})
    if (ch.challenge_type == "no_spend" and days_logged >= ch.target_days) or (
        ch.challenge_type != "no_spend" and ch.target_float > 0 and total_saved >= ch.target_float
    ):
        ch.status = "completed"

    db.session.commit()
    evaluate_user_badges(current_user.id)
    flash("Challenge progress logged!", "success")
    return redirect(url_for("savings.index"))


@savings_bp.route("/challenges/<int:cid>/delete", methods=["POST"])
@login_required
def delete_challenge(cid: int):
    ch = SavingsChallenge.query.filter_by(id=cid, user_id=current_user.id).first()
    if not ch:
        flash("Challenge not found.", "danger")
        return redirect(url_for("savings.index")), 404
    db.session.delete(ch)
    db.session.commit()
    flash("Challenge deleted.", "info")
    return redirect(url_for("savings.index"))
