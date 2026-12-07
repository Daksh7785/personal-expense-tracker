from datetime import date, datetime, timedelta

from flask import render_template, request
from flask_login import current_user, login_required
from sqlalchemy import case, extract, func

from app.dashboard import dashboard_bp
from app.extensions import db
from app.intelligence_engine import (
    compute_financial_health_score,
    evaluate_unusual_spending,
)
from app.models import (
    PAYMENT_METHODS,
    SUPPORTED_CURRENCIES,
    Bill,
    Category,
    RecurringTransaction,
    SavingsGoal,
    Transaction,
    Wallet,
)
from app.recurring.routes import process_due_recurring_for_user
from app.utils import (
    compute_budget_items,
    compute_net_worth,
    month_bounds,
    parse_iso_date,
    recent_months,
)


def _resolve_dashboard_window(args):
    today = date.today()
    preset = (args.get("range") or "").strip()
    month_param = (args.get("month") or "").strip()

    if month_param and not preset:
        try:
            dt = datetime.strptime(month_param, "%Y-%m")
            s, e = month_bounds(dt.year, dt.month)
            return s, e, s.strftime("%B %Y"), "this_month", month_param
        except ValueError:
            pass

    if preset == "today":
        return today, today, "Today", preset, today.strftime("%Y-%m")
    if preset == "this_week":
        s = today - timedelta(days=today.weekday())
        return s, today, "This Week", preset, today.strftime("%Y-%m")
    if preset == "last_month":
        y, m = (today.year - 1, 12) if today.month == 1 else (today.year, today.month - 1)
        s, e = month_bounds(y, m)
        return s, e, s.strftime("%B %Y"), preset, f"{y}-{m:02d}"
    if preset == "last_3_months":
        ms = recent_months(3, ref_date=today)
        s = date(ms[0][0], ms[0][1], 1)
        _, e = month_bounds(today.year, today.month)
        return s, e, "Last 3 Months", preset, today.strftime("%Y-%m")
    if preset == "last_6_months":
        ms = recent_months(6, ref_date=today)
        s = date(ms[0][0], ms[0][1], 1)
        _, e = month_bounds(today.year, today.month)
        return s, e, "Last 6 Months", preset, today.strftime("%Y-%m")
    if preset == "this_year":
        return date(today.year, 1, 1), date(today.year, 12, 31), f"Year {today.year}", preset, today.strftime("%Y-%m")
    if preset == "custom":
        s = parse_iso_date(args.get("start_date"))
        e = parse_iso_date(args.get("end_date"))
        if s and e and s <= e:
            return s, e, f"{s.strftime('%d %b')} - {e.strftime('%d %b %Y')}", preset, e.strftime("%Y-%m")

    s, e = month_bounds(today.year, today.month)
    return s, e, today.strftime("%B %Y"), "this_month", today.strftime("%Y-%m")


@dashboard_bp.route("/")
@dashboard_bp.route("/dashboard")
@login_required
def index():
    today = date.today()
    # Process any due recurring transactions safely (idempotent)
    process_due_recurring_for_user(current_user.id)

    start_date, end_date, period_label, active_range, selected_month_str = _resolve_dashboard_window(
        request.args
    )
    sel_year, sel_month = end_date.year, end_date.month

    # Overall (all-time) totals for Total Balance
    all_time_row = (
        db.session.query(
            func.coalesce(
                func.sum(
                    case(
                        (Transaction.transaction_type == "income", Transaction.amount),
                        else_=0,
                    )
                ),
                0,
            ).label("total_income"),
            func.coalesce(
                func.sum(
                    case(
                        (Transaction.transaction_type == "expense", Transaction.amount),
                        else_=0,
                    )
                ),
                0,
            ).label("total_expense"),
        )
        .filter(Transaction.user_id == current_user.id)
        .one()
    )
    all_income = float(all_time_row.total_income)
    all_expense = float(all_time_row.total_expense)
    total_balance = round(all_income - all_expense, 2)

    # Selected window totals
    period_row = (
        db.session.query(
            func.coalesce(
                func.sum(
                    case(
                        (Transaction.transaction_type == "income", Transaction.amount),
                        else_=0,
                    )
                ),
                0,
            ).label("p_income"),
            func.coalesce(
                func.sum(
                    case(
                        (Transaction.transaction_type == "expense", Transaction.amount),
                        else_=0,
                    )
                ),
                0,
            ).label("p_expense"),
        )
        .filter(
            Transaction.user_id == current_user.id,
            Transaction.transaction_date >= start_date,
            Transaction.transaction_date <= end_date,
        )
        .one()
    )
    month_income = float(period_row.p_income)
    month_expense = float(period_row.p_expense)
    monthly_savings = round(month_income - month_expense, 2)
    savings_rate = (
        round((monthly_savings / month_income) * 100, 1) if month_income > 0 else 0.0
    )

    # Net Worth (Assets, Liabilities, Net Worth)
    nw = compute_net_worth(current_user.id)

    # Expense distribution by category for selected window
    cat_rows = (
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
        .group_by(Category.name)
        .order_by(func.sum(Transaction.amount).desc())
        .all()
    )
    cat_labels = [r.name for r in cat_rows]
    cat_values = [float(r.total) for r in cat_rows]

    # Last 6 months trend relative to end_date
    months_list = recent_months(6, ref_date=end_date)
    start_window = date(months_list[0][0], months_list[0][1], 1)

    trend_rows = (
        db.session.query(
            extract("year", Transaction.transaction_date).label("yr"),
            extract("month", Transaction.transaction_date).label("mo"),
            Transaction.transaction_type,
            func.coalesce(func.sum(Transaction.amount), 0).label("total"),
        )
        .filter(
            Transaction.user_id == current_user.id,
            Transaction.transaction_date >= start_window,
        )
        .group_by("yr", "mo", Transaction.transaction_type)
        .all()
    )
    income_map = {}
    expense_map = {}
    for row in trend_rows:
        key = (int(row.yr), int(row.mo))
        if row.transaction_type == "income":
            income_map[key] = float(row.total)
        else:
            expense_map[key] = float(row.total)

    trend_labels = [f"{date(y, m, 1).strftime('%b %Y')}" for y, m in months_list]
    trend_income = [income_map.get(ym, 0.0) for ym in months_list]
    trend_expense = [expense_map.get(ym, 0.0) for ym in months_list]

    # Budget utilization
    budget_items = compute_budget_items(current_user.id, sel_year, sel_month)
    overall_budget = next((b for b in budget_items if b["is_overall"]), None)
    if overall_budget is None and budget_items:
        total_limit = round(sum(b["limit"] for b in budget_items), 2)
        total_spent = round(sum(b["spent"] for b in budget_items), 2)
        pct = round((total_spent / total_limit) * 100, 1) if total_limit > 0 else 0.0
        overall_budget = {
            "label": "Combined Category Budgets",
            "limit": total_limit,
            "spent": total_spent,
            "remaining": round(total_limit - total_spent, 2),
            "percentage": pct,
            "bar_width": min(pct, 100.0),
            "status": "exceeded" if pct >= 100 else ("warning" if pct >= 80 else ("progress" if pct >= 50 else "healthy")),
        }

    recent_transactions = (
        Transaction.query.filter_by(user_id=current_user.id)
        .order_by(Transaction.transaction_date.desc(), Transaction.id.desc())
        .limit(6)
        .all()
    )

    wallets = (
        Wallet.query.filter_by(user_id=current_user.id)
        .order_by(Wallet.created_at.asc())
        .all()
    )
    upcoming_bills = (
        Bill.query.filter_by(user_id=current_user.id, status="pending")
        .order_by(Bill.due_date.asc())
        .limit(4)
        .all()
    )
    upcoming_recurring = (
        RecurringTransaction.query.filter_by(user_id=current_user.id, status="active")
        .order_by(RecurringTransaction.next_run_date.asc())
        .limit(4)
        .all()
    )

    categories = (
        Category.query.filter_by(user_id=current_user.id)
        .order_by(Category.name.asc())
        .all()
    )
    savings_goals = (
        SavingsGoal.query.filter_by(user_id=current_user.id)
        .order_by(SavingsGoal.deadline.is_(None), SavingsGoal.deadline.asc())
        .limit(3)
        .all()
    )

    alerts = evaluate_unusual_spending(current_user.id)[:3]
    health = compute_financial_health_score(current_user.id, persist=False)
    base_currency = (
        current_user.settings.preferred_currency if current_user.settings else "INR"
    )

    return render_template(
        "dashboard.html",
        selected_month=selected_month_str,
        selected_month_label=period_label,
        active_range=active_range,
        start_date_iso=start_date.isoformat(),
        end_date_iso=end_date.isoformat(),
        total_balance=total_balance,
        all_income=all_income,
        all_expense=all_expense,
        month_income=month_income,
        month_expense=month_expense,
        monthly_savings=monthly_savings,
        savings_rate=savings_rate,
        nw=nw,
        cat_labels=cat_labels,
        cat_values=cat_values,
        trend_labels=trend_labels,
        trend_income=trend_income,
        trend_expense=trend_expense,
        budget_items=budget_items,
        overall_budget=overall_budget,
        recent_transactions=recent_transactions,
        wallets=wallets,
        upcoming_bills=upcoming_bills,
        upcoming_recurring=upcoming_recurring,
        categories=categories,
        payment_methods=PAYMENT_METHODS,
        currencies=SUPPORTED_CURRENCIES,
        base_currency=base_currency,
        savings_goals=savings_goals,
        alerts=alerts,
        health=health,
        today=today,
        today_iso=today.isoformat(),
    )
