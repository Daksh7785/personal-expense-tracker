import calendar as pycal
from datetime import date, datetime

from flask import jsonify, render_template, request
from flask_login import current_user, login_required
from sqlalchemy import extract

from app.calendar import calendar_bp
from app.models import Transaction


@calendar_bp.route("/")
@login_required
def index():
    today = date.today()
    month_param = (request.args.get("month") or "").strip()
    if month_param:
        try:
            dt = datetime.strptime(month_param, "%Y-%m")
            year, month = dt.year, dt.month
        except ValueError:
            year, month = today.year, today.month
    else:
        year, month = today.year, today.month

    prev_y, prev_m = (year - 1, 12) if month == 1 else (year, month - 1)
    next_y, next_m = (year + 1, 1) if month == 12 else (year, month + 1)

    txs = Transaction.query.filter(
        Transaction.user_id == current_user.id,
        extract("year", Transaction.transaction_date) == year,
        extract("month", Transaction.transaction_date) == month,
    ).all()

    daily = {}
    for t in txs:
        d = t.transaction_date.day
        slot = daily.setdefault(d, {"income": 0.0, "expense": 0.0, "count": 0})
        if t.transaction_type == "income":
            slot["income"] += t.amount_float
        else:
            slot["expense"] += t.amount_float
        slot["count"] += 1

    max_exp = max((v["expense"] for v in daily.values()), default=0.0)

    cal = pycal.Calendar(firstweekday=6)  # Sunday first
    weeks = []
    for week in cal.monthdayscalendar(year, month):
        row = []
        for day_num in week:
            if day_num == 0:
                row.append(None)
            else:
                info = daily.get(day_num, {"income": 0.0, "expense": 0.0, "count": 0})
                net = round(info["income"] - info["expense"], 2)
                exp = info["expense"]
                if exp == 0:
                    intensity = "none"
                elif max_exp > 0 and exp >= max_exp * 0.66:
                    intensity = "high"
                elif max_exp > 0 and exp >= max_exp * 0.33:
                    intensity = "medium"
                else:
                    intensity = "low"
                row.append(
                    {
                        "day": day_num,
                        "iso": date(year, month, day_num).isoformat(),
                        "income": round(info["income"], 2),
                        "expense": round(exp, 2),
                        "net": net,
                        "count": info["count"],
                        "intensity": intensity,
                        "is_today": date(year, month, day_num) == today,
                    }
                )
        weeks.append(row)

    return render_template(
        "calendar.html",
        year=year,
        month=month,
        period_str=f"{year}-{month:02d}",
        period_label=date(year, month, 1).strftime("%B %Y"),
        prev_period=f"{prev_y}-{prev_m:02d}",
        next_period=f"{next_y}-{next_m:02d}",
        weeks=weeks,
    )


@calendar_bp.route("/api/day/<iso_date>")
@login_required
def day_transactions(iso_date: str):
    try:
        target = datetime.strptime(iso_date, "%Y-%m-%d").date()
    except ValueError:
        return jsonify({"error": "Invalid date"}), 400

    txs = (
        Transaction.query.filter_by(user_id=current_user.id, transaction_date=target)
        .order_by(Transaction.id.desc())
        .all()
    )
    return jsonify(
        {
            "date": target.isoformat(),
            "transactions": [
                {
                    "id": t.id,
                    "title": t.title,
                    "type": t.transaction_type,
                    "category": t.category.name if t.category else "",
                    "payment_method": t.payment_method,
                    "amount": t.amount_float,
                }
                for t in txs
            ],
        }
    )
