import calendar
import secrets
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation

from flask import session
from flask_login import current_user
from sqlalchemy import extract, func

from app.extensions import db
from app.models import (
    CURRENCY_SYMBOLS,
    Asset,
    Budget,
    Category,
    Liability,
    Loan,
    Transaction,
    Wallet,
)


def format_inr(value, currency: str | None = None) -> str:
    """Format numeric value with currency symbol (defaults to user preference or INR ₹)."""
    curr = currency
    if not curr:
        try:
            if current_user and current_user.is_authenticated and current_user.settings:
                curr = current_user.settings.preferred_currency
        except Exception:
            curr = None
    curr = curr or "INR"
    symbol = CURRENCY_SYMBOLS.get(curr, "₹")

    try:
        dec = Decimal(str(value or 0)).quantize(Decimal("0.01"))
    except (InvalidOperation, ValueError, TypeError):
        dec = Decimal("0.00")

    sign = "-" if dec < 0 else ""
    dec = abs(dec)
    whole, frac = f"{dec:.2f}".split(".")

    if curr == "INR" and len(whole) > 3:
        last3 = whole[-3:]
        rest = whole[:-3]
        groups = []
        while len(rest) > 2:
            groups.append(rest[-2:])
            rest = rest[:-2]
        if rest:
            groups.append(rest)
        grouped = ",".join(reversed(groups)) + "," + last3
    else:
        grouped = f"{int(whole):,}"

    return f"{sign}{symbol}{grouped}.{frac}"


def format_date_pref(d: date | datetime | None) -> str:
    """Format a date according to user preference."""
    if not d:
        return "—"
    fmt = "%d %b %Y"
    try:
        if current_user and current_user.is_authenticated and current_user.settings:
            fmt = current_user.settings.date_format or fmt
    except Exception:
        pass
    return d.strftime(fmt)


def parse_positive_decimal(raw: str | None) -> Decimal | None:
    if raw is None:
        return None
    cleaned = str(raw).strip().replace(",", "")
    if not cleaned:
        return None
    try:
        val = Decimal(cleaned)
    except (InvalidOperation, ValueError):
        return None
    if not val.is_finite() or val <= Decimal("0") or val > Decimal("999999999.99"):
        return None
    return val.quantize(Decimal("0.01"))


def parse_non_negative_decimal(raw: str | None) -> Decimal | None:
    if raw is None:
        return None
    cleaned = str(raw).strip().replace(",", "")
    if not cleaned:
        return None
    try:
        val = Decimal(cleaned)
    except (InvalidOperation, ValueError):
        return None
    if not val.is_finite() or val < Decimal("0") or val > Decimal("999999999.99"):
        return None
    return val.quantize(Decimal("0.01"))


def parse_decimal_allow_negative(raw: str | None) -> Decimal | None:
    if raw is None:
        return None
    cleaned = str(raw).strip().replace(",", "")
    if not cleaned:
        return None
    try:
        val = Decimal(cleaned)
    except (InvalidOperation, ValueError):
        return None
    if not val.is_finite() or abs(val) > Decimal("999999999.99"):
        return None
    return val.quantize(Decimal("0.01"))


def parse_iso_date(raw: str | None, fallback: date | None = None) -> date | None:
    if not raw or not str(raw).strip():
        return fallback
    try:
        return datetime.strptime(str(raw).strip(), "%Y-%m-%d").date()
    except ValueError:
        return None


def month_bounds(year: int, month: int) -> tuple[date, date]:
    last_day = calendar.monthrange(year, month)[1]
    return date(year, month, 1), date(year, month, last_day)


def advance_date(d: date, frequency: str) -> date:
    """Advance a recurring/subscription date by frequency."""
    if frequency == "daily":
        return d + timedelta(days=1)
    if frequency == "weekly":
        return d + timedelta(days=7)
    if frequency == "monthly":
        m = d.month + 1
        y = d.year
        if m > 12:
            m = 1
            y += 1
        last_day = calendar.monthrange(y, m)[1]
        return date(y, m, min(d.day, last_day))
    if frequency == "yearly":
        y = d.year + 1
        last_day = calendar.monthrange(y, d.month)[1]
        return date(y, d.month, min(d.day, last_day))
    return d


def recent_months(n: int = 6, ref_date: date | None = None) -> list[tuple[int, int]]:
    ref = ref_date or date.today()
    y, m = ref.year, ref.month
    result = []
    for _ in range(n):
        result.append((y, m))
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    return list(reversed(result))


def generate_submission_token() -> str:
    token = secrets.token_urlsafe(24)
    tokens = list(session.get("submission_tokens", []))
    tokens.append(token)
    session["submission_tokens"] = tokens[-20:]
    session.modified = True
    return token


def consume_submission_token(token: str | None) -> bool:
    if not token:
        return False
    tokens = list(session.get("submission_tokens", []))
    if token not in tokens:
        return False
    tokens.remove(token)
    session["submission_tokens"] = tokens
    session.modified = True
    return True


def apply_wallet_delta(
    wallet: Wallet, tx_type: str, amount: Decimal, reverse: bool = False
) -> None:
    """Atomically update a wallet balance for income/expense while enforcing wallet rules."""
    if wallet is None:
        return
    amt = Decimal(str(amount)).quantize(Decimal("0.01"))
    current = Decimal(str(wallet.balance or 0)).quantize(Decimal("0.01"))

    if wallet.is_credit_card:
        # Credit card balance represents outstanding due (expense increases due, income/payment reduces due)
        delta = amt if tx_type == "expense" else -amt
    else:
        # Asset wallet balance increases on income, decreases on expense
        delta = amt if tx_type == "income" else -amt

    if reverse:
        delta = -delta

    new_bal = current + delta
    if not wallet.is_credit_card and not wallet.allow_negative and new_bal < Decimal("0.00"):
        raise ValueError(
            f"Insufficient balance in '{wallet.name}' (available {format_inr(current)})."
        )
    if wallet.is_credit_card and wallet.credit_limit is not None:
        if new_bal > Decimal(str(wallet.credit_limit)):
            raise ValueError(
                f"Transaction exceeds credit limit on '{wallet.name}'."
            )
    wallet.balance = new_bal


def compute_net_worth(user_id: int) -> dict:
    """Compute Total Assets, Total Liabilities, and Net Worth without double-counting transfers."""
    wallets = Wallet.query.filter_by(user_id=user_id).all()
    wallet_assets = sum(
        w.balance_float for w in wallets if not w.is_credit_card and w.balance_float > 0
    )
    wallet_overdraft = sum(
        abs(w.balance_float) for w in wallets if not w.is_credit_card and w.balance_float < 0
    )
    cc_liabilities = sum(max(w.balance_float, 0.0) for w in wallets if w.is_credit_card)

    manual_assets = sum(a.value_float for a in Asset.query.filter_by(user_id=user_id).all())
    manual_liabilities = sum(
        l.amount_float for l in Liability.query.filter_by(user_id=user_id).all()
    )

    loans = Loan.query.filter_by(user_id=user_id, status="active").all()
    borrowed_loans = sum(l.outstanding_float for l in loans if l.loan_direction == "borrowed")
    lent_loans = sum(l.outstanding_float for l in loans if l.loan_direction == "lent")

    total_assets = round(wallet_assets + manual_assets, 2)
    total_liabilities = round(
        cc_liabilities + wallet_overdraft + manual_liabilities + borrowed_loans, 2
    )
    net_worth = round(total_assets - total_liabilities, 2)

    return {
        "wallet_assets": round(wallet_assets, 2),
        "manual_assets": round(manual_assets, 2),
        "cc_liabilities": round(cc_liabilities, 2),
        "manual_liabilities": round(manual_liabilities, 2),
        "borrowed_loans": round(borrowed_loans, 2),
        "lent_loans": round(lent_loans, 2),
        "total_assets": total_assets,
        "total_liabilities": total_liabilities,
        "net_worth": net_worth,
    }


def compute_budget_items(user_id: int, year: int, month: int) -> list[dict]:
    """Compute budget utilization with 50% progress, 80% warning, and 100% exceeded tiers."""
    budgets = (
        Budget.query.filter_by(user_id=user_id, budget_year=year, budget_month=month)
        .outerjoin(Category, Budget.category_id == Category.id)
        .order_by(Budget.category_id.isnot(None), Category.name.asc())
        .all()
    )
    if not budgets:
        return []

    spent_rows = (
        db.session.query(
            Transaction.category_id,
            func.coalesce(func.sum(Transaction.amount), 0).label("total"),
        )
        .filter(
            Transaction.user_id == user_id,
            Transaction.transaction_type == "expense",
            extract("year", Transaction.transaction_date) == year,
            extract("month", Transaction.transaction_date) == month,
        )
        .group_by(Transaction.category_id)
        .all()
    )
    spent_by_cat = {row.category_id: float(row.total) for row in spent_rows}
    total_month_expense = sum(spent_by_cat.values())

    items = []
    for b in budgets:
        limit_val = b.limit_float
        spent_val = (
            total_month_expense if b.category_id is None else spent_by_cat.get(b.category_id, 0.0)
        )
        remaining = round(limit_val - spent_val, 2)
        pct = round((spent_val / limit_val) * 100, 1) if limit_val > 0 else 0.0

        if pct >= 100:
            status = "exceeded"
        elif pct >= 80:
            status = "warning"
        elif pct >= 50:
            status = "progress"
        else:
            status = "healthy"

        items.append(
            {
                "id": b.id,
                "category_id": b.category_id,
                "label": "Overall Monthly Budget" if b.category_id is None else b.category.name,
                "is_overall": b.category_id is None,
                "limit": limit_val,
                "spent": round(spent_val, 2),
                "remaining": remaining,
                "percentage": pct,
                "bar_width": min(pct, 100.0),
                "status": status,
                "month": b.budget_month,
                "year": b.budget_year,
            }
        )
    return items
