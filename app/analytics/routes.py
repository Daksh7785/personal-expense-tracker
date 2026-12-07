from datetime import date, timedelta

from flask import jsonify, render_template, request
from flask_login import current_user, login_required
from sqlalchemy import extract, func

from app.analytics import analytics_bp
from app.extensions import db
from app.models import Category, SavingsGoal, Transaction, Wallet
from app.utils import compute_budget_items, month_bounds, parse_iso_date, recent_months


def _resolve_date_range(range_key: str, start_raw: str | None, end_raw: str | None):
    today = date.today()
    if range_key == "today":
        return today, today, "Today"
    if range_key == "this_week":
        start = today - timedelta(days=today.weekday())
        return start, today, "This Week"
    if range_key == "current_month":
        start, end = month_bounds(today.year, today.month)
        return start, end, today.strftime("%B %Y")
    if range_key == "prev_month":
        y, m = (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)
        start, end = month_bounds(y, m)
        return start, end, start.strftime("%B %Y")
    if range_key == "last_3_months":
        months = recent_months(3, ref_date=today)
        start = date(months[0][0], months[0][1], 1)
        _, end = month_bounds(today.year, today.month)
        return start, end, "Last 3 Months"
    if range_key == "current_year":
        return date(today.year, 1, 1), date(today.year, 12, 31), f"Year {today.year}"
    if range_key == "custom":
        s = parse_iso_date(start_raw)
        e = parse_iso_date(end_raw)
        if s and e and s <= e:
            return s, e, f"{s.strftime('%d %b %Y')} - {e.strftime('%d %b %Y')}"

    months = recent_months(6, ref_date=today)
    start = date(months[0][0], months[0][1], 1)
    _, end = month_bounds(today.year, today.month)
    return start, end, "Last 6 Months"


def _iter_months(start: date, end: date) -> list[tuple[int, int]]:
    y, m = start.year, start.month
    out = []
    while (y, m) <= (end.year, end.month):
        out.append((y, m))
        m += 1
        if m > 12:
            m = 1
            y += 1
    return out


@analytics_bp.route("/")
@login_required
def index():
    today = date.today()
    default_start, default_end, _ = _resolve_date_range("last_6_months", None, None)
    categories = (
        Category.query.filter_by(user_id=current_user.id, type="expense")
        .order_by(Category.name.asc())
        .all()
    )
    return render_template(
        "analytics.html",
        default_start=default_start.isoformat(),
        default_end=default_end.isoformat(),
        today_iso=today.isoformat(),
        categories=categories,
    )


@analytics_bp.route("/api/data")
@login_required
def analytics_data():
    range_key = request.args.get("range", "last_6_months").strip()
    cat_filter = request.args.get("category_id", "").strip()
    start_date, end_date, period_label = _resolve_date_range(
        range_key, request.args.get("start_date"), request.args.get("end_date")
    )

    tx_query = Transaction.query.filter(
        Transaction.user_id == current_user.id,
        Transaction.transaction_date >= start_date,
        Transaction.transaction_date <= end_date,
    )
    if cat_filter.isdigit():
        tx_query = tx_query.filter(Transaction.category_id == int(cat_filter))

    tx_rows = tx_query.order_by(Transaction.transaction_date.asc()).all()

    total_income = round(
        sum(t.amount_float for t in tx_rows if t.transaction_type == "income"), 2
    )
    total_expense = round(
        sum(t.amount_float for t in tx_rows if t.transaction_type == "expense"), 2
    )
    net_savings = round(total_income - total_expense, 2)
    savings_rate = (
        round((net_savings / total_income) * 100, 1) if total_income > 0 else 0.0
    )

    # Previous period comparison (equal day-span immediately before start_date)
    span_days = max((end_date - start_date).days + 1, 1)
    prev_end = start_date - timedelta(days=1)
    prev_start = prev_end - timedelta(days=span_days - 1)
    prev_rows = Transaction.query.filter(
        Transaction.user_id == current_user.id,
        Transaction.transaction_date >= prev_start,
        Transaction.transaction_date <= prev_end,
    ).all()
    prev_expense = round(
        sum(t.amount_float for t in prev_rows if t.transaction_type == "expense"), 2
    )
    expense_change_pct = (
        round(((total_expense - prev_expense) / prev_expense) * 100, 1)
        if prev_expense > 0
        else 0.0
    )

    # 1, 3, 5: Monthly series (Income, Expense, Net Savings, Cumulative Savings)
    month_keys = _iter_months(start_date, end_date)
    monthly_income = {ym: 0.0 for ym in month_keys}
    monthly_expense = {ym: 0.0 for ym in month_keys}
    daily_expense = {}
    for t in tx_rows:
        key = (t.transaction_date.year, t.transaction_date.month)
        if key in monthly_income:
            if t.transaction_type == "income":
                monthly_income[key] += t.amount_float
            else:
                monthly_expense[key] += t.amount_float
        if t.transaction_type == "expense":
            d_key = t.transaction_date.isoformat()
            daily_expense[d_key] = round(daily_expense.get(d_key, 0.0) + t.amount_float, 2)

    m_labels = [date(y, m, 1).strftime("%b %Y") for y, m in month_keys]
    m_inc_vals = [round(monthly_income[ym], 2) for ym in month_keys]
    m_exp_vals = [round(monthly_expense[ym], 2) for ym in month_keys]
    m_sav_vals = [
        round(monthly_income[ym] - monthly_expense[ym], 2) for ym in month_keys
    ]
    cum_sav_vals = []
    running = 0.0
    for sv in m_sav_vals:
        running = round(running + sv, 2)
        cum_sav_vals.append(running)

    # 2: Category-wise expense breakdown
    cat_query = (
        db.session.query(
            Category.name,
            func.coalesce(func.sum(Transaction.amount), 0).label("total"),
        )
        .join(Category, Transaction.category_id == Category.id)
        .filter(
            Transaction.user_id == current_user.id,
            Transaction.transaction_type == "expense",
            Transaction.transaction_date >= start_date,
            Transaction.transaction_date <= end_date,
        )
    )
    if cat_filter.isdigit():
        cat_query = cat_query.filter(Transaction.category_id == int(cat_filter))
    cat_rows = cat_query.group_by(Category.name).order_by(func.sum(Transaction.amount).desc()).all()

    cat_labels = [r.name for r in cat_rows]
    cat_values = [round(float(r.total), 2) for r in cat_rows]
    cat_percentages = [
        round((v / total_expense) * 100, 1) if total_expense > 0 else 0.0
        for v in cat_values
    ]

    # 4: Wallet Balance Distribution
    wallets = Wallet.query.filter_by(user_id=current_user.id).order_by(Wallet.name.asc()).all()
    wallet_labels = [w.name for w in wallets]
    wallet_values = [round(w.balance_float, 2) for w in wallets]

    # 6: Budget utilization for end_date's month
    budget_items = compute_budget_items(
        current_user.id, end_date.year, end_date.month
    )

    # 7: Daily Expense Distribution
    sorted_days = sorted(daily_expense.keys())

    # 8: Yearly Financial Overview (Current Year vs Previous Year expenses month-by-month)
    cur_yr = end_date.year
    prev_yr = cur_yr - 1
    yoy_rows = (
        db.session.query(
            extract("year", Transaction.transaction_date).label("yr"),
            extract("month", Transaction.transaction_date).label("mo"),
            func.coalesce(func.sum(Transaction.amount), 0).label("total"),
        )
        .filter(
            Transaction.user_id == current_user.id,
            Transaction.transaction_type == "expense",
            extract("year", Transaction.transaction_date).in_([cur_yr, prev_yr]),
        )
        .group_by("yr", "mo")
        .all()
    )
    yoy_map = {(int(r.yr), int(r.mo)): round(float(r.total), 2) for r in yoy_rows}
    yoy_labels = [date(2000, m, 1).strftime("%b") for m in range(1, 13)]

    goals = (
        SavingsGoal.query.filter_by(user_id=current_user.id)
        .order_by(SavingsGoal.created_at.asc())
        .all()
    )

    return jsonify(
        {
            "summary": {
                "income": total_income,
                "expense": total_expense,
                "savings": net_savings,
                "savings_rate": savings_rate,
                "prev_expense": prev_expense,
                "expense_change_pct": expense_change_pct,
                "transaction_count": len(tx_rows),
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
                "period_label": period_label,
            },
            "monthly": {
                "labels": m_labels,
                "income": m_inc_vals,
                "expense": m_exp_vals,
                "savings": m_sav_vals,
                "cumulative_savings": cum_sav_vals,
            },
            "categories": {
                "labels": cat_labels,
                "values": cat_values,
                "percentages": cat_percentages,
            },
            "wallets": {
                "labels": wallet_labels,
                "values": wallet_values,
            },
            "daily": {
                "labels": sorted_days,
                "values": [daily_expense[d] for d in sorted_days],
            },
            "yearly_overview": {
                "current_year": cur_yr,
                "previous_year": prev_yr,
                "labels": yoy_labels,
                "current_values": [yoy_map.get((cur_yr, m), 0.0) for m in range(1, 13)],
                "previous_values": [yoy_map.get((prev_yr, m), 0.0) for m in range(1, 13)],
            },
            "budgets": {
                "period_label": date(end_date.year, end_date.month, 1).strftime("%B %Y"),
                "labels": [b["label"] for b in budget_items],
                "limits": [b["limit"] for b in budget_items],
                "spent": [b["spent"] for b in budget_items],
                "percentages": [b["percentage"] for b in budget_items],
                "statuses": [b["status"] for b in budget_items],
            },
            "savings_goals": {
                "labels": [g.title for g in goals],
                "targets": [g.target_float for g in goals],
                "current": [g.current_float for g in goals],
                "percentages": [g.completion_percentage for g in goals],
            },
        }
    )
