from datetime import date

from flask import flash, redirect, render_template, request, url_for
from flask_login import current_user, login_required

from app.budgets import budgets_bp
from app.extensions import db
from app.models import Budget, Category
from app.utils import compute_budget_items, parse_positive_decimal, recent_months


def _parse_period(args) -> tuple[int, int]:
    today = date.today()
    period = (args.get("period") or "").strip()
    if period and "-" in period:
        parts = period.split("-", 1)
        if parts[0].isdigit() and parts[1].isdigit():
            y, m = int(parts[0]), int(parts[1])
            if 2000 <= y <= 2100 and 1 <= m <= 12:
                return y, m
    y_raw = (args.get("year") or "").strip()
    m_raw = (args.get("month") or "").strip()
    y = int(y_raw) if y_raw.isdigit() and 2000 <= int(y_raw) <= 2100 else today.year
    m = int(m_raw) if m_raw.isdigit() and 1 <= int(m_raw) <= 12 else today.month
    return y, m


@budgets_bp.route("/")
@login_required
def index():
    year, month = _parse_period(request.args)
    items = compute_budget_items(current_user.id, year, month)
    expense_categories = (
        Category.query.filter_by(user_id=current_user.id, type="expense")
        .order_by(Category.name.asc())
        .all()
    )

    overall_budget = next((b for b in items if b["is_overall"]), None)
    category_budgets = [b for b in items if not b["is_overall"]]

    progress_count = sum(1 for b in items if b["status"] == "progress")
    warning_count = sum(1 for b in items if b["status"] == "warning")
    exceeded_count = sum(1 for b in items if b["status"] == "exceeded")

    total_allocated = (
        overall_budget["limit"]
        if overall_budget
        else round(sum(b["limit"] for b in category_budgets), 2)
    )
    total_spent = (
        overall_budget["spent"]
        if overall_budget
        else round(sum(b["spent"] for b in category_budgets), 2)
    )

    # Cross-month budget comparison (last 4 months ending at selected month)
    comp_months = recent_months(4, ref_date=date(year, month, 1))
    month_comparison = []
    for cy, cm in comp_months:
        c_items = compute_budget_items(current_user.id, cy, cm)
        c_overall = next((b for b in c_items if b["is_overall"]), None)
        if c_overall:
            planned = c_overall["limit"]
            actual = c_overall["spent"]
        else:
            cats = [b for b in c_items if not b["is_overall"]]
            planned = round(sum(b["limit"] for b in cats), 2)
            actual = round(sum(b["spent"] for b in cats), 2)
        pct = round((actual / planned) * 100, 1) if planned > 0 else 0.0
        month_comparison.append(
            {
                "label": date(cy, cm, 1).strftime("%b %Y"),
                "period": f"{cy}-{cm:02d}",
                "planned": planned,
                "actual": actual,
                "remaining": round(planned - actual, 2),
                "percentage": pct,
            }
        )

    return render_template(
        "budgets.html",
        year=year,
        month=month,
        period_str=f"{year}-{month:02d}",
        period_label=date(year, month, 1).strftime("%B %Y"),
        budget_items=items,
        overall_budget=overall_budget,
        category_budgets=category_budgets,
        expense_categories=expense_categories,
        progress_count=progress_count,
        warning_count=warning_count,
        exceeded_count=exceeded_count,
        total_allocated=total_allocated,
        total_spent=total_spent,
        total_remaining=round(total_allocated - total_spent, 2),
        month_comparison=month_comparison,
    )


@budgets_bp.route("/create", methods=["POST"])
@login_required
def create_budget():
    year, month = _parse_period(request.form)
    limit_val = parse_positive_decimal(request.form.get("monthly_limit"))
    if limit_val is None:
        flash("Monthly budget limit must be a positive amount.", "danger")
        return redirect(url_for("budgets.index", period=f"{year}-{month:02d}")), 400

    cat_raw = (request.form.get("category_id") or "").strip()
    category_id = None
    if cat_raw:
        if not cat_raw.isdigit():
            flash("Invalid category selected.", "danger")
            return redirect(url_for("budgets.index", period=f"{year}-{month:02d}")), 400
        cat = Category.query.filter_by(
            id=int(cat_raw), user_id=current_user.id, type="expense"
        ).first()
        if not cat:
            flash("Expense category not found.", "danger")
            return redirect(url_for("budgets.index", period=f"{year}-{month:02d}")), 400
        category_id = cat.id

    existing = Budget.query.filter_by(
        user_id=current_user.id,
        category_id=category_id,
        budget_month=month,
        budget_year=year,
    ).first()
    if existing:
        flash(
            "A budget for this scope and month already exists. Use Edit to update it.",
            "warning",
        )
        return redirect(url_for("budgets.index", period=f"{year}-{month:02d}")), 400

    budget = Budget(
        user_id=current_user.id,
        category_id=category_id,
        monthly_limit=limit_val,
        budget_month=month,
        budget_year=year,
    )
    db.session.add(budget)
    db.session.commit()
    flash("Budget created successfully.", "success")
    return redirect(url_for("budgets.index", period=f"{year}-{month:02d}"))


@budgets_bp.route("/<int:bid>/edit", methods=["POST"])
@login_required
def edit_budget(bid: int):
    budget = Budget.query.filter_by(id=bid, user_id=current_user.id).first()
    if not budget:
        flash("Budget not found.", "danger")
        return redirect(url_for("budgets.index")), 404

    limit_val = parse_positive_decimal(request.form.get("monthly_limit"))
    if limit_val is None:
        flash("Budget limit must be a positive number.", "danger")
        return (
            redirect(
                url_for(
                    "budgets.index",
                    period=f"{budget.budget_year}-{budget.budget_month:02d}",
                )
            ),
            400,
        )

    budget.monthly_limit = limit_val
    db.session.commit()
    flash("Budget updated successfully.", "success")
    return redirect(
        url_for(
            "budgets.index",
            period=f"{budget.budget_year}-{budget.budget_month:02d}",
        )
    )


@budgets_bp.route("/<int:bid>/delete", methods=["POST"])
@login_required
def delete_budget(bid: int):
    budget = Budget.query.filter_by(id=bid, user_id=current_user.id).first()
    if not budget:
        flash("Budget not found.", "danger")
        return redirect(url_for("budgets.index")), 404

    period = f"{budget.budget_year}-{budget.budget_month:02d}"
    db.session.delete(budget)
    db.session.commit()
    flash("Budget deleted.", "info")
    return redirect(url_for("budgets.index", period=period))
